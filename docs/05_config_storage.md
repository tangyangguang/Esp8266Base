# Esp8266Base 配置存储设计

> 版本：1.0.0  
> 模块：`Esp8266BaseConfig`  
> 文件：`Esp8266BaseConfig.h / .cpp`  
> 依赖：LittleFS

---

## 一、设计目标

- 使用 LittleFS 提供持久化 KV 存储
- 只支持必要类型：string / int32 / bool
- 写入前比较旧值，无变化不写 Flash
- 高频更新使用 deferred 机制延迟写入，分散 Flash 压力

---

## 二、文件系统布局

每个 key 对应 LittleFS 根目录下的一个文件：

```text
/
├── cfg_eb_wifi_ssid    → WiFi 凭证组合值
├── cfg_eb_wifi_pass    → 双文件格式的密码，组合格式忽略
├── cfg_eb_wdt_count    → "5"
└── cfg_<key>        → <value>
```

路径格式：`/cfg_<key>`，key 最大 24 字符，文件名最大 `5 + 24 = 29` 字符（LittleFS 限制 32 字符，安全）。

---

## 三、支持的数据类型

| 类型 | 存储格式 | 最大值长度 |
|------|---------|------------|
| string | UTF-8 文本 | 96 字节 |
| int32 | 十进制字符串，如 `"-12345"` | 11 字节 |
| bool | `"1"` 或 `"0"` | 1 字节 |

**不支持**：float、blob、namespace 枚举、数组。

---

## 四、立即写入 vs Deferred 写入

### 立即写入

`setStr / setInt / setBool` 立即写入 Flash。适用于：
- 低频配置（WiFi 凭证等）
- 重启前需要持久化的状态

调用流程：
```
setStr("key", "value")
  → 用栈上小缓冲读旧值比较
  → 相同：直接返回 true，不写 Flash
  → 不同：写入固定临时路径 /cfg_ → 校验长度和全部内容
  → 用一次 rename 原子替换正式文件 → yield()
```

### Deferred 写入

`setIntDeferred / setBoolDeferred` 先入内存队列，由 `handle()` 分批写入。适用于：
- 高频更新的应用计数器
- 不需要立即持久化的运行状态

队列结构（静态，4 条）：

```cpp
struct DeferredEntry {
    char    key[24];
    int32_t intVal;
    bool    boolVal;
    uint8_t type;   // 1=int32, 2=bool
    bool    used;
};
static DeferredEntry _deferred[ESP8266BASE_CFG_DEFERRED_SIZE];
```

`handle()` 到达 `ESP8266BASE_CFG_DEFERRED_FLUSH_INTERVAL_MS` 间隔后最多写 1 条；同一 key 重复写入只保留最新值（覆盖队列中已有条目）。默认间隔为 5000ms，用于避免业务计数器每轮变化时持续刷写 Flash。

---

## 五、内置配置 Key 约定

以下 key 由库内部使用，统一使用 `eb_` 前缀，应用代码不得覆盖：

| Key | 类型 | 用途 | 写入方式 |
|-----|------|------|----------|
| `eb_wifi_ssid` | 库内部编码 | WiFi STA 整组凭证，兼读旧版单独的 SSID | 立即 |
| `eb_wifi_pass` | string | 旧版单独的密码，组合格式不读取 | 只读 |
| `eb_hostname` | string | 设备持久化 hostname，覆盖 `ESP8266BASE_DEFAULT_HOSTNAME`，重启生效 | 立即 |
| `eb_web_pass` | string | Web Auth 持久化密码，`/auth` 修改后写入，覆盖默认密码 | 立即 |
| `eb_wdt_count` | int32 | WDT 重启累计次数，超时重启后的正常启动阶段补写 | immediate |
| `eb_boot_count` | uint32 string | 重启计数，库自动维护；上电、外部复位、软件重启和 WDT 恢复会递增，deep sleep 唤醒不递增；达到 4,294,967,295 后饱和 | immediate |
| `eb_filelog_mode` | int32 | 文件日志运行模式，保存 OFF/ERROR/WARN/INFO 对应整数值 | immediate |

MQTT broker、port、clientId、username、password 和 trust anchor 不属于库保留 key。`Esp8266BaseMQTT::configure()` 只接受运行时连接配置并复制短字段；password 非空要求 username 非空，LWT payload 非空要求 willTopic 非空。业务可自行从私有构建配置或 Config 读取，但必须自行定义业务 key、控制凭据生命周期，且不得把真实值提交到仓库。PEM trust anchor 通常超过单个 Config string 的 96B 上限，应作为业务固件的 PROGMEM 公开证书资产或其他受控来源，由长期有效的 `BearSSL::X509List` 持有；trust anchor 与 LWT payload 的持有对象必须覆盖整个 MQTT 生命周期。

---

## 六、Flash 写入安全规则

**规则 1：写前比较**  
写入前先读取旧值，完全相同则跳过写 Flash，直接返回 `true`。

**规则 2：写后 yield**  
每次 Flash 写入完成后，立即调用 `yield()`，给 SDK 喂狗和处理 WiFi 事件留出时间。

**规则 3：分散写入和节流**
`handle()` 到达 deferred flush 间隔后最多尝试 1 条 pending，轮转扫描队列。失败项保留并在下一轮轮转重试，其他项仍可提交。同一 key 的新延迟写覆盖内存 pending 值。

**规则 4：深睡/重启前 flush**  
进入 deep sleep 或调用 `ESP.restart()` 前，必须调用 `Esp8266BaseConfig::flush()` 写完所有 pending，并检查返回值。只有全部 pending 写入成功才返回 `true`；失败项会保留在 deferred 队列中，等待后续 `handle()` 或下一次 `flush()` 重试。

**规则 5：提交中断恢复**
正式文件不存在时，可读取此前已提交值的 `.bak` 备份。未提交的 `/cfg_` 和各键的 `.tmp` 均忽略。新写入以临时文件验证后的一次原子替换为提交点。OTA 完成路径在 `Update.end(true)` 前执行 `flush()`；返回 `false` 时会记录 `pre_reboot_config_flush_failed`、中止 Update 并返回失败。

---

## 七、错误处理

| 错误情况 | 处理方式 |
|----------|----------|
| LittleFS 挂载失败 | 默认只重试并报错；`ESP8266BASE_CFG_FORMAT_ON_FAIL=1` 时才会自动 format 后重试 |
| key 超过 24 字符 | 返回 false，输出 WARN 日志 |
| string 值超过 96 字节 | 返回 false，输出 WARN 日志，不写 Flash |
| deferred 队列满 | 返回 false，输出 WARN 日志 |
| Flash 写入失败 | 返回 false，输出 ERROR 日志 |
| getStr 找不到 key | 写入默认值到 out，返回 false |

---

## 八、典型使用场景

### 应用自定义计数（deferred 写入）

```cpp
int32_t cnt = Esp8266BaseConfig::getInt("app_counter", 0) + 1;
Esp8266BaseConfig::setIntDeferred("app_counter", cnt);
// handle() 会在后续 loop() 中自动刷盘
```

`eb_boot_count` 是库保留 key，由 `Esp8266Base::begin()` 自动维护，语义是重启计数而不是每次唤醒计数。上电、外部复位、软件重启和 WDT 恢复会读取、递增并立即写入；deep sleep 唤醒不递增，只沿用当前值，避免周期性休眠设备每次唤醒都写 Flash。内部用无符号十进制字符串保存，避免 `int32_t` 溢出；应用代码不要复用这个 key。

### WiFi 配网保存凭证（立即写入）

```cpp
Esp8266BaseWiFi::connect(ssid, pass);
```

组合格式依次保存 1 字节 NUL 标记、1 字节 SSID 长度、SSID 和密码。普通启动读取已有双文件凭证，不主动改写。`clearCredentials()` 提交零长度标记，旧密码文件随 `clearAll()` 清理。换网或清除后降级到仅支持双文件的固件，组合格式会被读为空 SSID，启动后可在配网门户重新配置。

### Deep sleep 前强制刷盘

```cpp
Esp8266BaseConfig::flush();
Esp8266BaseSleep::deepSleep(60);
```

### 恢复出厂配置

```cpp
Esp8266BaseConfig::clearAll();
ESP.restart();
```

`clearAll()` 删除所有 `/cfg_*` 文件，包括 WiFi 凭证、Web 凭证、看门狗计数和应用自定义配置。适合长按按键恢复出厂配置。仅全部删除成功后才清空deferred队列；删除失败返回false并保留待写值。最长配置key对应的主文件及`.tmp`/`.bak`恢复文件均在清理范围，文件名缓冲不截断合法路径。删除不是事务，失败前部分文件可能已删除，后续flush可能重新写回这些待写项；调用方必须处理失败，不能继续宣称恢复出厂成功。

---

## 九、RAM 预算

| 内容 | 大小 |
|------|------|
| deferred 队列（4条 × 34B） | 136B |
| _ready 标志 | 1B |
| audit 标志 | 2B |
| **小计** | **~139B + padding** |
