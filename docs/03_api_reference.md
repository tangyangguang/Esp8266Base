# Esp8266Base API 参考

> 版本：1.0.0  
> 平台：ESP8266 Arduino Core（仅限）  
> 前缀：`Esp8266Base` / `ESP8266BASE_`  
> 所有模块均为静态类，无需实例化。

本文件用于查 API 签名和约束。使用流程见 `docs/00_user_guide.md`；能力域细节见 Web/OTA、观测、网络、低功耗等专题文档。

---

## 目录

- [Esp8266Base — 主入口](#1-esp8266base--主入口)
- [Esp8266BaseLog — 日志](#2-esp8266baselog--日志)
- [Esp8266BaseFileLog — 文件日志](#3-esp8266basefilelog--文件日志)
- [Esp8266BaseConfig — 配置存储](#4-esp8266baseconfig--配置存储)
- [Esp8266BaseWiFi — WiFi 管理](#5-esp8266basewifi--wifi-管理)
- [Esp8266BaseWeb — Web 服务](#6-esp8266baseweb--web-服务)
- [Esp8266BaseMQTT — TLS MQTT 传输](#7-esp8266basemqtt--tls-mqtt-传输)
- [Esp8266BaseOTA — OTA 更新](#8-esp8266baseota--ota-更新)
- [Esp8266BaseNTP — 网络对时](#9-esp8266basentp--网络对时)
- [Esp8266BaseMDNS — mDNS 服务](#10-esp8266basemdns--mdns-服务)
- [Esp8266BaseSleep — 睡眠管理](#11-esp8266basesleep--睡眠管理)
- [Esp8266BaseWatchdog — 看门狗](#12-esp8266basewatchdog--看门狗)
- [编译宏](#13-编译宏)

---

## 1. Esp8266Base — 主入口

头文件：`Esp8266Base.h`

### 函数

```cpp
static bool begin();
```
按编译期开关初始化模块，固定顺序：Log → Sleep → Config → FileLog → WiFi → Watchdog → Web → OTA。输出启动诊断日志。返回 `false` 表示 Config 或 FileLog 初始化失败，其余模块仍会继续初始化。

```cpp
static void handle();
```
在 `loop()` 中每轮调用。推进已编译模块的非阻塞状态机，调用顺序：Config → FileLog → WiFi → NTP触发 → mDNS触发 → NTP → mDNS → Web → Watchdog。

```cpp
static void setFirmwareInfo(const char* name, const char* version);
```
设置固件名称和版本号（显示在启动日志和 Web 标题中）。必须在 `begin()` 前调用。

```cpp
static void setDeployEnvLabel(const char* label);
```
可选：设置部署环境人类可读标签（如 `"test"`/`"production"`）。设置后 `/health` 输出 `"cloudEnv"` 字段，现场可一眼区分正式/测试设备，供 OTA 脚本交叉核对。应在 `begin()` 前调用；只保存指针，须传字符串字面量或生命周期覆盖整个运行期的缓冲，不调用时 `/health` 不输出该字段。

```cpp
static const char* hostname();
static uint32_t bootCount();
static Esp8266BaseResetReason resetReason();
static const char* resetReasonName();
static bool isValidHostname(const char* hostname);
```
`hostname()` 查询启动时解析出的最终 hostname。`bootCount()` 返回本次启动已写前比较持久化的累计启动次数（配置不可用时为 0）。`resetReason()`/`resetReasonName()` 直接投影 SDK 原始复位类别为 `power-on-or-external-reset`、`software-restart`、`watchdog-reset`、`exception`、`deep-sleep-wake` 或 `unknown`；上电/外部复位类别不能单独证明停电。默认 hostname 来自 `ESP8266BASE_DEFAULT_HOSTNAME`，合法持久化值 `eb_hostname` 会覆盖默认值。`isValidHostname()` 使用库统一规则校验：1-32 位，只允许小写字母、数字和短横线，不能以短横线开头或结尾，不允许 `.` 或 `.local`。

```cpp
static const char* firmwareName();
static const char* firmwareVersion();
```
查询已设置的固件信息。

### 使用示例

```cpp
#include "Esp8266Base.h"

void setup() {
    Serial.begin(115200);
    Esp8266Base::setFirmwareInfo("fan-ctrl", "1.0.0");
    Esp8266Base::setDeployEnvLabel("production");
    Esp8266Base::begin();

    Esp8266BaseWeb::addPage("/fan", "Fan", handleFanPage);
    Esp8266BaseWeb::addApi("/api/fan", handleFanApi);
}

void loop() {
    Esp8266Base::handle();
}
```

统一调度会先处理已经到达的 Web 请求，再推进 MQTT 状态机，避免本轮本地请求先等待 ESP8266 的同步 DNS/TCP/TLS 建连。

---

## 2. Esp8266BaseLog — 日志

头文件：`Esp8266BaseLog.h`

### 函数

```cpp
static void begin(uint8_t level = ESP8266BASE_LOG_LEVEL);
```
初始化日志模块，设置初始日志等级。

```cpp
static void setRuntimeLevel(uint8_t level);
static uint8_t runtimeLevel();
static void setSerialLevel(uint8_t level);
static uint8_t serialLevel();
```
运行时修改日志等级。`runtimeLevel` 控制日志是否生成并分发给 Serial、output hook 和 FileLog；`serialLevel` 只控制 Serial 输出。等级值：`0`=DEBUG, `1`=INFO, `2`=WARN, `3`=ERROR, `4`=关闭。

```cpp
typedef const char* (*TimeProviderFn)();
static void setTimeProvider(TimeProviderFn fn);
```
注入时间字符串回调。NTP 同步成功后，`Esp8266BaseNTP` 自动调用此函数切换为绝对时间格式。

```cpp
typedef void (*Esp8266BaseLogHookFn)(uint8_t level,
                                     const char* tag,
                                     const char* message,
                                     const char* timestamp,
                                     const char* line);
static void setOutputHook(Esp8266BaseLogHookFn fn);
static void beginBootSession(const char* firmware,
                             const char* version,
                             const char* bootReason,
                             uint32_t bootCount,
                             uint32_t freeHeap);
static void enableConfigAudit(bool enabled);
static void enableConfigReadAudit(bool enabled);
```

默认只输出 Serial。`setOutputHook()` 接收最终格式化日志行和拆分字段。文件日志由 `Esp8266BaseFileLog` 独立负责。`beginBootSession()` 输出多行启动会话摘要，`bootReason` 是 ESP8266 SDK reset info 的归类结果，日志字段为 `boot_reason` 和 `boot_desc`；无法识别时输出 `unknown` / `未知启动原因`，不会输出 `undefined`。配置审计直接输出 key/value，不做任何敏感 key 特殊处理。完整说明见 `docs/07_observability.md`。

### 日志宏

```cpp
ESP8266BASE_LOG_D(tag, fmt, ...)   // DEBUG
ESP8266BASE_LOG_I(tag, fmt, ...)   // INFO
ESP8266BASE_LOG_W(tag, fmt, ...)   // WARN
ESP8266BASE_LOG_E(tag, fmt, ...)   // ERROR

ESP8266BASE_LOG_D_P(tag, fmt, ...) // fmt 字面量保留在 PROGMEM
ESP8266BASE_LOG_I_P(tag, fmt, ...)
ESP8266BASE_LOG_W_P(tag, fmt, ...)
ESP8266BASE_LOG_E_P(tag, fmt, ...)
```

`tag`：最长 12 字符，输出固定 4 字符宽度。  
`fmt`：printf 格式字符串，内部栈缓冲 128B，超长截断。普通宏允许运行时格式串；`_P` 宏的 `fmt` 必须是字符串字面量，并通过 `log_P()` / `vsnprintf_P()` 直接从 Flash 读取，以降低静态 RAM。
低于当前等级的宏在编译期完全消除，零运行时开销。

### 日志格式

NTP 对时前（millis 时间戳）：
```
[1234][I][WiFi] Connected ip=192.168.1.100 rssi=-65
```

NTP 对时后（绝对时间）：
```
[2026-05-02 14:32:01][I][NTP ] log_timestamp_mode=absolute_datetime
```

首次对时成功时会先输出一条仍带 `millis()` 前缀的锚点日志：

```
[5846][I][NTP ] time_synchronized actual_time=2026-05-02 14:32:01 uptime_ms=5846 boot_time=2026-05-02 14:31:56
```

这条日志用于把对时前的相对启动时间换算成实际日期时间。

### 使用示例

```cpp
ESP8266BASE_LOG_I("App ", "Starting fan-ctrl v1.0.0");
ESP8266BASE_LOG_D("Fan ", "Speed=%d rpm", speed);
ESP8266BASE_LOG_W("WiFi", "Signal weak rssi=%d", WiFi.RSSI());
ESP8266BASE_LOG_E("Cfg ", "Failed to save key=%s", key);
```

---

## 3. Esp8266BaseFileLog — 文件日志

头文件：`Esp8266BaseFileLog.h`

```cpp
class Esp8266BaseFileLog {
public:
    enum Mode : uint8_t {
        OFF  = ESP8266BASE_FILELOG_MODE_OFF,
        ERROR = ESP8266BASE_FILELOG_MODE_ERROR,
        WARN = ESP8266BASE_FILELOG_MODE_WARN,
        INFO = ESP8266BASE_FILELOG_MODE_INFO
    };

    static bool begin();
    static bool setMode(Mode mode);
    static Mode mode();
    static const char* modeName();
    static bool isEnabled();
    static bool flush();
    static bool clear();
    static void handle();
    static const char* path();
    static uint32_t maxBytes();
    static uint8_t rotateFiles();
    static uint32_t size();
    static uint32_t segmentSize(uint8_t index);
    static bool bufferEnabled();
    static uint16_t bufferSize();
    static uint16_t bufferUsed();
    static uint32_t flushIntervalMs();
};
```

文件日志运行时只支持 `OFF / ERROR / WARN / INFO`。`OFF` 不写新日志但不删除已有内容；`ERROR` 只写 ERROR；`WARN` 只写 WARN/ERROR；`INFO` 写 INFO/WARN/ERROR。`DEBUG` 和 `VERBOSE` 不能作为文件日志模式。当前模式保存为 `eb_filelog_mode`。

`ESP8266BASE_LOG_LEVEL` 是编译期上限，`ESP8266BASE_FILELOG_DEFAULT_MODE` 和 Web 运行时设置都不能突破。设置 ERROR/WARN/INFO 时会确保 core runtime log level 至少达到对应等级，但不会修改 Serial level。path、单段大小、轮转段数、buffer 和 flush interval 都是构建期资源策略，不在 Web 普通运维界面暴露。

## 4. Esp8266BaseConfig — 配置存储

头文件：`Esp8266BaseConfig.h`

### 函数

```cpp
static bool begin();
```
挂载 LittleFS。默认不会在挂载失败时自动格式化，避免损坏或临时异常时误删配置；若编译时设置 `ESP8266BASE_CFG_FORMAT_ON_FAIL=1`，挂载重试失败后会格式化并再次挂载。返回 `false` 表示文件系统不可用。

```cpp
static bool setStr(const char* key, const char* value);
static bool getStr(const char* key, char* out, size_t len, const char* def = "");
```
字符串 KV。key 最长 24 字符，value 最长 96 字符（超过返回 false）。写入前比较旧值，无变化不写 Flash。`getStr` 失败时将 `def` 写入 `out`。

```cpp
static bool setInt(const char* key, int32_t value);
static int32_t getInt(const char* key, int32_t def = 0);
```
int32 KV（内部以十进制字符串存储）。

```cpp
static bool setBool(const char* key, bool value);
static bool getBool(const char* key, bool def = false);
```
bool KV（存储为 `"1"` / `"0"`）。

```cpp
static bool setIntDeferred(const char* key, int32_t value);
static bool setBoolDeferred(const char* key, bool value);
```
延迟写入。写入进入内存队列（4条），由 `handle()` 逐步刷入 Flash。同一 key 重复写入只保留最新值。队列满时返回 `false`。

```cpp
static void handle();
```
到达 `ESP8266BASE_CFG_DEFERRED_FLUSH_INTERVAL_MS` 间隔后最多刷 1 条 pending 写入。通过 `Esp8266Base::handle()` 自动调用。默认间隔 5000ms；设为 0 表示每轮 `handle()` 最多刷 1 条，不等待时间间隔。

```cpp
static bool flush();
```
强制写完所有 pending 写入。在 deep sleep 或 `ESP.restart()` 前调用。只有全部 pending 写入成功才返回 `true`；任一写入失败时返回 `false`，失败项会保留在 deferred 队列中，等待后续 `handle()` 或下一次 `flush()` 重试。

```cpp
static bool clearAll();
```
删除所有 `/cfg_*` 配置文件，用于恢复出厂配置。配置清理失败时，`clearAll()` 返回 false 并保留 deferred 待写值；目录删除不是事务，部分文件可能已删除，后续 flush 可重新写回待写项。成功清理才取消全部 deferred 项，业务文件不受影响。成功后通常应重启设备。

```cpp
static uint8_t pendingCount();
static bool isReady();
static void enableConfigAudit(bool enabled);
static void enableConfigReadAudit(bool enabled);
```
查询 deferred 队列中待写条数，及文件系统是否已就绪。

配置存储设计见 `docs/05_config_storage.md`。

配置审计默认关闭。启用写审计后，`setStr` / `setInt` / `setBool` / deferred enqueue / flush 会记录 key、old/new、changed/no_change、immediate/deferred、result。启用读审计后，`getStr` / `getInt` / `getBool` 会记录读取结果；读审计默认日志等级是 DEBUG，可用 `ESP8266BASE_CFG_READ_AUDIT_LEVEL` 调整。普通 INFO 构建不会输出大量读审计日志，避免启动和页面/API 高频读取变慢。审计日志不做任何敏感 key 特殊处理，所有值直接输出。

### 约束

- key 最长 24 字符
- string 值最长 96 字符
- deferred 队列 4 条，满则拒绝新写入
- deferred 默认每 5000ms 最多刷 1 条；同 key 高频更新只保留最新 pending 值
- 每次写入后自动 `yield()`
- OTA 期间不触发新的 deferred 写入

### 保留 key

以下 key 由库内部使用，统一使用 `eb_` 前缀，应用代码不得覆盖：

| Key | 用途 |
|-----|------|
| `eb_wifi_ssid` | WiFi STA 组合凭证，由 WiFi 模块管理 |
| `eb_wifi_pass` | 旧版 WiFi STA 密码，仅旧格式读取 |
| `eb_hostname` | 设备持久化 hostname，覆盖 `ESP8266BASE_DEFAULT_HOSTNAME` |
| `eb_web_pass` | Web Auth 持久化密码，`/auth` 修改后写入，覆盖默认密码 |
| `eb_wdt_count` | WDT 重启累计次数 |
| `eb_boot_count` | 重启计数，无符号十进制字符串；不是每次唤醒计数；上电、外部复位、软件重启和 WDT 恢复会递增，deep sleep 唤醒不递增，最大 4,294,967,295，达到上限后饱和 |
| `eb_filelog_mode` | 文件日志运行模式，保存 OFF/ERROR/WARN/INFO 对应整数值 |

### 使用示例

```cpp
// 应用自己的高频计数用 deferred
int32_t cnt = Esp8266BaseConfig::getInt("app_counter", 0) + 1;
Esp8266BaseConfig::setIntDeferred("app_counter", cnt);

// eb_boot_count 是库保留 key，由 Esp8266Base::begin() 自动维护；deep sleep 唤醒不递增

// 低频应用配置立即写
Esp8266BaseConfig::setStr("app_name", "relay");

// 重启前强制刷盘
Esp8266BaseConfig::flush();
ESP.restart();
```

---

## 5. Esp8266BaseWiFi — WiFi 管理

头文件：`Esp8266BaseWiFi.h`

### 枚举

```cpp
enum class Esp8266BaseWiFiState : uint8_t {
    IDLE, CONNECTING, CONNECTED, AP_CONFIG
};
```

### 函数

```cpp
static bool begin();
```
从 Config 读取凭证并缓存到内存，启动 WiFi 状态机（非阻塞）。无凭证时直接进入 AP_CONFIG；有凭证时只按 STA 模式持续退避重连，不自动打开配置 AP。需要进入 AP 配网时，可明确清除 WiFi 凭证后重启，或由运行期恢复键长按（默认 GPIO0 10s）在保留凭证的前提下临时进入门户。

```cpp
static void handle();
```
状态机推进，通过 `Esp8266Base::handle()` 每轮调用。重连时使用内存缓存凭证，不读 Flash。

```cpp
static bool connect(const char* ssid, const char* pass);
```
原子保存整组凭证到 Config，成功后更新内存缓存并安排重连。保存失败返回 `false`，继续使用原凭证。Web `/wifi` POST 时调用。STA 运行期换凭证登记 `RECONNECT` 动作由主类有序停网后执行；AP 配网态（首启或恢复门户）下登记 `EXIT_PORTAL`，由下一轮主循环有序停网后关闭 AP 并重起 STA。

写入 Config 前会校验凭证长度：SSID 必须为 1-32 字节，密码必须为 0-63 字节。超限会拒绝保存并记录 `connect_rejected reason=ssid_too_long` 或 `reason=password_too_long`，避免 Config 中保存的值与实际 `WiFi.begin()` 使用的截断值不一致。
空密码合法，用于连接开放 WiFi；内置 `/wifi` 页面同样允许密码为空。

```cpp
static bool clearCredentials();
```
成功清除后，下次重启进入 AP 配网。存储失败返回 `false` 并保留原凭证。

```cpp
static bool isConnected();
static const char* ip();
static const char* ssid();
static int rssi();
static void macAddressTo(char* out, size_t len);
static Esp8266BaseWiFiState state();
static uint16_t attemptCount();
static uint8_t radioResetCount();
static bool requestRadioReset();
static bool consumeRadioResetRequest();
static const char* apSSID();

typedef void (*RecoveryPortalCallback)();
static void setRecoveryPortalCallback(RecoveryPortalCallback callback);
static bool recoveryPortalActive();
```

`setRecoveryPortalCallback()` 注册一个裸函数指针（不得使用 `std::function`），在恢复键长按触发、主类已有序关闭上层网络但尚未切换到 AP 时同步调用一次。业务在此执行本地安全动作（如强制断开继电器），不得阻塞、不得发起网络/Web/MQTT/Config 操作。`recoveryPortalActive()` 仅在“恢复键打开的临时门户”期间为 true；首启无凭证 AP 为 false。
状态查询。`ip()` 未连接时返回空字符串。`ssid()` 返回当前内存缓存中的 STA SSID。`rssi()` 仅连接后有效，未连接时返回 0。`macAddressTo()` 输出 STA MAC 地址。`attemptCount()` 与 `radioResetCount()` 返回本次启动累计 STA 连接次数和 WiFi radio 完整重置次数，计数饱和后不回绕。radio reset 采用分层所有权：任何模块都不得自行 `WIFI_OFF`；WiFi 状态机在重试调度内由纯核 `Esp8266BaseLinkRecoveryCore::RadioResetGate` 每次失败重评资格（本 boot 首次连续 6 败快触发，其后 10min 绝对冷却 + 每失联窗口 3 次预算），满足才 `requestRadioReset()` 置 bool 请求；`Esp8266Base` 主类在 `WiFi::handle()` 后通过 `consumeRadioResetRequest()` 取出，并在按序关闭上层网络后调用私有入口 `executeRadioReset()`（`friend Esp8266Base`）做唯一物理执行（停 mDNS `UdpContext`/Web 监听/UDP/TCP PCB → `WIFI_OFF→STA`）。云端（MQTT）传输失败不允许请求 radio reset。长期失联的受控 MCU 重启由纯核 `LinkRestartLadder` 决定（连续本地不可达 30min 且窗口内 ≥2 次 radio reset）。`apSSID()` 格式：`ESP8266-Config-XXXX`（后4位为 ChipID）。

### 默认参数

| 参数 | 默认值 |
|------|--------|
| STA 连接观察窗口 | 20000ms（`ESP8266BASE_WIFI_CONNECT_TIMEOUT`） |
| STA 稳定等待 | 150ms（`ESP8266BASE_WIFI_STA_SETTLE_MS`） |
| `WL_DISCONNECTED` 卡住恢复 | 7000ms（`ESP8266BASE_WIFI_STUCK_DISCONNECTED_MS`） |
| 快速重试间隔 | 2000ms（`ESP8266BASE_WIFI_RETRY_FAST`） |
| 快速重试次数 | 3（`ESP8266BASE_WIFI_RETRY_FAST_COUNT`） |
| 慢速重试间隔 | 10000ms（`ESP8266BASE_WIFI_RETRY_SLOW`） |
| Radio reset 连续失败阈值 | 6（`RADIO_RESET_FAILURE_THRESHOLD`，纯核 Esp8266BaseLinkRecoveryCore） |
| Radio reset 最小间隔（首次后） | 600000ms（`RADIO_RESET_MIN_INTERVAL_MS`，10min 绝对冷却） |
| Radio reset 每失联窗口预算 | 3（`RADIO_RESET_WINDOW_BUDGET`） |
| `WIFI_OFF` 稳定等待 | 100ms（`ESP8266BASE_WIFI_RADIO_RESET_SETTLE_MS`） |
| 本地失联受控重启时长 | 1800000ms（`LINK_RESTART_AFTER_MS`，纯核） |
| 本地失联受控重启 radio reset 阈值 | 2（`LINK_RESTART_MIN_RADIO_RESETS`，纯核） |
| AP SSID | `ESP8266-Config-<ChipID后4位>` |
| AP 密码 | 空（开放 AP） |
| 恢复键使能 | 1（`ESP8266BASE_WIFI_RECOVERY_BUTTON_ENABLED`，0/1） |
| 恢复键 GPIO | 0（`ESP8266BASE_WIFI_RECOVERY_BUTTON_GPIO`，允许 0..16，禁止 6..11；0/2/15 strapping、1/3 串口需业务自行评估） |
| 恢复键长按时长 | 10000ms（`ESP8266BASE_WIFI_RECOVERY_BUTTON_HOLD_MS`，允许 1000..60000） |
| 恢复键消抖时长 | 50ms（`ESP8266BASE_WIFI_RECOVERY_BUTTON_DEBOUNCE_MS`，允许 10..2000，须小于长按时长） |

运行期长按恢复键满长按时长（默认 GPIO0、10s，50ms 消抖，低电平有效）保留已存 WiFi 凭证并进入纯 AP 配网门户；只在正常启动后检测，按住上电/复位是 ROM 下载模式不触发。门户内 `/wifi` 保存新凭证后先返回 303，下一轮主循环有序停网再切回 STA；不保存直接重启仍连原 WiFi（触发态纯 RAM）。门户动作经 `StationAction::ENTER_RECOVERY_PORTAL/EXIT_PORTAL` 走与 radio reset 相同的分层所有权，AP 态下 radio reset 请求被丢弃。

连续失败达到 radio reset 阈值时，WiFi 层只置请求，由主类有序停网后重置 radio 并重新进入 STA，不重启 MCU、不清除凭证、不进入 AP。该恢复路径用于路由器晚启动或重启后普通 `disconnect + begin` 无法退出 ESP8266 SDK 卡滞状态的场景。本地 STA 连续不可达 30 分钟且期间至少 2 次 radio reset 时，主类才经 Watchdog 申请受 guard/预算约束的 MCU 重启；WiFi 关联正常但外网断时不触发。

---

## 6. Esp8266BaseWeb — Web 服务

头文件：`Esp8266BaseWeb.h`

### 类型定义

```cpp
typedef void (*Esp8266BaseWebHandler)();

enum class Esp8266BaseWebHomeMode : uint8_t {
    DEFAULT_SYSTEM_HOME,
    APP_HOME_FIRST,
    FUSED_HOME
};

enum class Esp8266BaseWebSystemNavMode : uint8_t {
    TOP_NAV,
    BOTTOM_NAV,
    FOOTER_COMPACT
};

enum class Esp8266BaseWebBuiltinLabel : uint8_t {
    HOME,
    LOGS,
    SYSTEM
};
```

### 函数

```cpp
static bool begin();
```
启动 ESP8266WebServer（端口 80），注册所有内置路由。

```cpp
static void handle();
```
`server.handleClient()`，每轮调用。

```cpp
static bool addPage(const char* path, const char* title, Esp8266BaseWebHandler handler);
static bool addApi (const char* path, Esp8266BaseWebHandler handler);
```
注册应用路由。必须在 `Esp8266Base::begin()` 之后调用。`addPage` 注册 GET 并使用 `title` 作为业务导航标签；`addApi` 同时响应 GET 和 POST。路径必须以 `/` 开头，长度小于 24 字符，只允许字母、数字、`/`、`-`、`_`、`.`；上限分别 4 / 6 个。

```cpp
static void setDeviceName(const char* name);
static void setHomePath(const char* path);
static void setHomeMode(Esp8266BaseWebHomeMode mode);
static void setSystemNavMode(Esp8266BaseWebSystemNavMode mode);
static void setBuiltinLabel(Esp8266BaseWebBuiltinLabel label, const char* title);
```
配置 Web 信息架构，通常在 `Esp8266Base::begin()` 前调用。`setDeviceName` 设置导航品牌显示名。`setHomePath` 设置业务首页路径。`setBuiltinLabel` 可覆盖 `Status/Logs/System` 的外层内置导航标签，便于中文本地化。WiFi、Auth、OTA 是 System 页面内的低频维护入口，不作为外层内置导航标签。

首页模式：

| 模式 | `/` 行为 | `/esp8266base` 行为 |
|------|----------|---------------------|
| `DEFAULT_SYSTEM_HOME` | Esp8266Base 默认系统首页 | Esp8266Base 默认系统首页 |
| `APP_HOME_FIRST` | `303` 跳转到业务首页 | `303` 跳转到业务首页 |
| `FUSED_HOME` | `303` 跳转到业务首页 | 保留为融合/系统首页 |

系统导航位置：

| 模式 | 行为 |
|------|------|
| `TOP_NAV` | 基础功能入口显示在顶部导航，默认行为 |
| `BOTTOM_NAV` | 基础功能入口显示在页面内容下方 |
| `FOOTER_COMPACT` | 基础功能入口以小字号轻量链接显示在 footer，与 `Free heap / Up / RSSI` 同区；窄屏下切换为两行左对齐面板 |

```cpp
static void sendHeader();
static void sendFooter();
static void sendContent_P(PGM_P content);
static void sendChunk(const char* content);
```
页面输出辅助函数。`sendContent_P` 单遍从 PROGMEM 读取，无需预计算长度。
`sendFooter()` 会输出 HTML 尾部并关闭当前连接；调用后不要继续 `sendChunk()` 或直接写 `server().client()`。

```cpp
static bool checkAuth();
```
验证 Basic Auth，失败时自动发送 401 并返回 `false`。在所有自定义 handler 开头调用。

```cpp
static bool verifyAuth();
```
仅验证 Basic Auth，不发送 401 响应。OTA 上传在接收固件前会调用此函数；未通过认证时返回 `401 Unauthorized`。

```cpp
static void setDefaultAuth(const char* user, const char* pass);
static void setSystemInfo(const char* hostname, const char* fw, const char* ver, uint32_t bootCount);
static ESP8266WebServer& server();
static bool isRunning();
```

`setSystemInfo()` 由 `Esp8266Base::begin()` 调用，用于向内置首页传入 hostname、固件名、版本和库级 boot count。业务项目通常不需要直接调用。

`setDefaultAuth()` 只设置 Web Basic Auth 默认值，必须在 `Esp8266Base::begin()` 前调用；Web 已启动后调用会被忽略。Web Auth 密码会明文写入日志和 Config 审计，这是个人项目为了调试观察保留的设计。认证优先级为：

| 优先级 | 来源 | 说明 |
|---:|---|---|
| 1 | `ESP8266BASE_WEB_AUTH_USER/PASS` | 编译期默认值 |
| 2 | `setDefaultAuth(user, pass)` | 业务代码默认值，覆盖编译期默认值 |
| 3 | `eb_web_pass` | 设备持久化密码，覆盖默认密码 |

内置 `/auth` 页面当前只修改 `eb_web_pass`，不修改用户名。保存成功后运行时立即使用新密码；`clearAll()` 删除配置后恢复为 `setDefaultAuth()` 或编译期默认值。

### 内置路由

| 路由 | 方法 | 功能 |
|------|------|------|
| `/` | GET | 首页；可按 `setHomeMode()` 进入业务首页 |
| `/esp8266base` | GET | 基础库系统首页；融合模式下保留为系统入口 |
| `/wifi` | GET | WiFi 设置表单 |
| `/wifi` | POST | 校验 Basic Auth 和每次启动表单令牌，按原值保存凭证并重连；成功或失败后 `303` 跳回 GET 页面 |
| `/auth` | GET | 修改 Web Basic Auth 密码页面（需要 Basic Auth） |
| `/auth` | POST | 校验 Basic Auth、每次启动表单令牌和当前密码，保存 `eb_web_pass`，成功后 `303` 回 `/auth?saved=1` |
| `/ota` | GET | OTA 上传页面（需要 Basic Auth，含上传进度；仅 `ESP8266BASE_USE_OTA=1` 时注册） |
| `/ota` | POST | 接收固件（由 Esp8266BaseOTA 处理，强制 Basic Auth；仅 `ESP8266BASE_USE_OTA=1` 时注册） |
| `/logs` | GET | 查看文件日志状态、模式、大小和内容（需要 Basic Auth） |
| `/system` | GET | System 页面，聚合 WiFi、Auth、OTA、FileLog、清日志和重启入口 |
| `/system/filelog` | POST | 保存 FileLog 模式（需要 Basic Auth，入口在 System 页面） |
| `/system/hostname` | POST | 保存 hostname（需要 Basic Auth，入口在 System 页面，重启生效） |
| `/api/system/hostname` | GET | 查询 hostname JSON（需要 Basic Auth） |
| `/api/system/hostname` | POST | 保存 hostname 表单参数 `hostname`（需要 Basic Auth，重启生效） |
| `/logs/clear` | POST | 清空文件日志（需要 Basic Auth，入口在 System 页面） |
| `/reboot` | GET | 重启二次确认页（需要 Basic Auth；纯 HTML、无 JavaScript；GET 只展示确认表单，绝不触发重启） |
| `/reboot` | POST | 先调用已注册的 emergency-stop 安全回调立即断开受控输出，再 flush Config/日志后重启；需 Basic Auth + 每次启动表单令牌 + 显式 `confirm=1` |
| `/health` | GET | 固定 JSON：firmware/version/cloudEnv(可选)/uptime/heap/maxBlock/wifi/wifiSsid/wifiRssi/ip/ntp/MQTT 状态、attempt、last reason、TLS error code、WDT/OTA（无需认证；`cloudEnv` 仅在调用 `setDeployEnvLabel` 后出现；SSID 用于现场诊断，不含密码、broker、clientId、证书或错误长文本） |

页面式路由和未知路径使用 Basic Auth 挑战；未知路径认证通过后返回 404。`/api/system/hostname` 未认证时返回 JSON 401，不发送 `WWW-Authenticate`，调用方需要显式提供 `Authorization` header。`/health` 保持免认证。

`ESP8266BASE_PROFILE_MQTT_TERMINAL=1` 时只注册极小 `GET /` 引导、`GET/POST /wifi`、`GET/POST /auth`、`GET /health`、`GET/POST /reboot`、`POST /ota` 和显式容量的应用路由。AP_CONFIG 下 `/` 为 `303 /wifi`，STA 下为 `303 ESP8266BASE_TERMINAL_HOME_PATH`（默认 `/health`）。完整系统首页、Logs、System、hostname 与 `GET /ota` 均不注册；`/reboot` 例外，两个 profile 都提供：terminal 在 `/wifi` 页提供“重启设备”入口，`GET /reboot` 返回零 JavaScript 的二次确认页，`POST /reboot` 需 Basic Auth + 启动令牌 + `confirm=1`，且在回复、落盘与复位之前先执行 emergency-stop 安全回调。容量为 0 时不保留对应应用路由数组。

Web 和 OTA 完整行为见 `docs/06_web_ota.md`。

系统首页用 Connection、Runtime、Firmware、Time 四组展示状态。Connection 显示 `Hostname/WiFi/SSID/IP/RSSI(dBm)/STA MAC`；Runtime 显示 `Free heap/Max block/Restart count`，其中 `Restart count` 来自 `eb_boot_count`，deep sleep 唤醒不递增；启用 Watchdog 时显示 `WDT resets`，值为 `N since clear`，表示上次手动清零或恢复出厂后的看门狗重启次数，启用 Sleep 时显示 `Wake reason` 英文状态和简短中文说明；Time 显示 `Uptime/NTP/Now/Boot time`；Firmware 显示 `Firmware/Version/Chip ID/CPU/Flash/Sketch/OTA free`。`Chip ID` 使用 `ESP.getChipId()`，显示为 `ESP8266-XXXXXX`，不尝试识别具体模组型号。`Flash/Sketch/OTA free/Free heap/Max block` 等字节数统一保留两位小数；footer 常驻状态按 `Free heap: 31.42 KB · Up: 3h 12m · RSSI: -63 dBm` 顺序显示，`Up` 不显示秒，未连接 STA 时 `RSSI` 显示 `-`。`FOOTER_COMPACT` 在窄屏下会把入口按钮和状态信息分成两行并左对齐，避免状态行换行后靠右。`OTA free` 来自 `ESP.getFreeSketchSpace()`，表示当前分区和 Arduino Core 规则下允许写入 OTA 镜像的空间，不等同于固件分区总量减去当前 `Sketch`。

`/wifi` GET 只回显已保存 SSID，密码输入始终为空且不会把已保存密码写入 HTML；重新保存时必须重输密码（开放网络保持为空）。WiFi 凭证保留合法的首尾空格。`/wifi` 和 `/auth` 的 GET 表单携带每次启动随机令牌，POST 必须同时通过 Basic Auth 与令牌校验。full profile 内置 WiFi、Reboot、OTA 表单都带 JavaScript 重复提交保护（`once(this)`）；terminal profile 的 Reboot 不使用 JavaScript，依靠独立的 GET 二次确认页加显式 `confirm=1` 参数防误触。
`addPage()` / `addApi()` 必须在 `Esp8266Base::begin()` 后调用；过早调用会返回 `false` 并输出 WARN 日志。

### 使用示例

```cpp
static const char SENSOR_PAGE[] PROGMEM =
    "<h2>Sensor</h2>";

void handleSensorPage() {
    if (!Esp8266BaseWeb::checkAuth()) return;
    Esp8266BaseWeb::sendHeader();
    Esp8266BaseWeb::sendContent_P(SENSOR_PAGE);
    char buf[48];
    snprintf(buf, sizeof(buf), "<p>Temp: %.1f C</p>", getTemperature());
    Esp8266BaseWeb::sendChunk(buf);
    Esp8266BaseWeb::sendFooter();
}
```

---

## 7. Esp8266BaseMQTT — TLS MQTT 传输

头文件：`Esp8266BaseMQTT.h`，仅 `ESP8266BASE_USE_MQTT=1` 时可用。

```cpp
static bool configure(const Esp8266BaseMQTTConfig& config);
static void setCallbacks(Esp8266BaseMQTTConnectedCallback connected,
                         Esp8266BaseMQTTDisconnectedCallback disconnected,
                         Esp8266BaseMQTTMessageCallback message,
                         Esp8266BaseMQTTSubscribeAckCallback subscribeAck = nullptr,
                         Esp8266BaseMQTTPublishAckCallback publishAck = nullptr,
                         Esp8266BaseMQTTClientErrorCallback clientError = nullptr);
static bool begin();
static void handle();
```

`configure()` 必须在 `Esp8266Base::begin()` 前调用。必需字段是 host、非零 port、clientId、非零 keepAliveSeconds 和 `BearSSL::X509List` trust anchor；password 非空但 username 为空、或 LWT payload 非空但 willTopic 为空也会拒绝。短字符串复制到固定缓冲；trust anchor 与可选 LWT payload 由业务持有并须覆盖整个 MQTT 生命周期。

```cpp
static uint16_t publish(const char* topic, uint8_t qos, bool retain,
                        const uint8_t* payload, size_t length);
static uint16_t publish(const char* topic, uint8_t qos, bool retain,
                        const uint8_t* payload, size_t length,
                        Esp8266BaseMQTTPublishPriority priority);
static uint16_t publish(const char* topic, uint8_t qos, bool retain,
                        const char* payload);
static uint16_t subscribe(const char* topic, uint8_t qos);
static bool requestReconnect(bool recoveryFailure = false);
static bool markConnectionReady();
static bool recoveryReport(uint32_t afterSerial,
                           Esp8266BaseMQTTRecoveryReport& report);
static void setConnectAttemptsEnabled(bool enabled);
static bool connectAttemptsEnabled();
static size_t queuedPackets();
static constexpr size_t outboxCapacity();
static constexpr size_t maxTopicBytes();
static constexpr size_t maxPayloadBytes();
static bool beginShutdown(const char* topic, const uint8_t* payload, size_t length,
                          uint32_t timeoutMs = ESP8266BASE_MQTT_SHUTDOWN_TIMEOUT_MS);
static bool beginShutdown(const char* topic, const char* payload,
                          uint32_t timeoutMs = ESP8266BASE_MQTT_SHUTDOWN_TIMEOUT_MS);
static Esp8266BaseMQTTShutdownResult shutdownResult();
static const char* shutdownResultName();
static bool shutdownSucceeded();
static bool shutdownPaused();
static void resumeAfterShutdown();
```

支持 QoS 0/1；未连接、受控下线暂停、空参数、非法 QoS、固定槽耗尽或 topic/payload 越界时返回 0。LWT 通过 `Esp8266BaseMQTTConfig::willTopic/willPayload/willQos/willRetain` 配置。subscribeAck 的 `0x80` 表示拒绝；publishAck 对应 QoS1 PUBACK；clientError 包含 `CAPACITY_EXHAUSTED/PACKET_TOO_LARGE/PROTOCOL_ERROR`。message callback 的 `len/index/total` 由固定接收窗口分块产生。

出站默认两个固定槽位，优先级为 `CRITICAL/EVIDENCE/STATE`，同优先级保持 FIFO；任意时刻只有一个 QoS1 包在途，匹配 PUBACK 后才发送下一包。业务按相同优先级顺序提交 runtime、overview 时，overview 必须等待 runtime 的 PUBACK。默认边界是 128B topic、512B 出站 payload、64B RX分块和768B单个入站payload，均可在允许范围内由构建期宏调整。出站 payload 可配置 64～768B；配置超过 512B 时，每个固定槽位由 512B head 和最多 256B tail 组成，发送时顺序写出，不创建大于 512B 的单个静态数组或额外完整 packet。

`requestReconnect(true)` 用于把应用订阅/readiness 失败计入恢复周期，并在下一轮 `handle()` 释放传输；维护或受控生命周期重连使用默认 `false`。CONNACK 不视为应用 ready，只有 `markConnectionReady()` 清除连续恢复计数并恢复初始 2s 退避，同时生成固定大小的最近恢复快照。业务以已消费 serial 调用 `recoveryReport()`，可只持久化一次 duration/failureCycles/radioResetCount，不需要在基础库中注册动态回调；其中 `radioResetCount` 语义为本次云端恢复窗口内本地链路 radio reset 的增量（由 WiFi 全局计数差值得到），仅供诊断动作分类，**不再由 MQTT 触发 radio reset 或 MCU 重启**。可恢复的云端传输失败只在 MQTT 层退避重连；radio reset 与受 guard/预算约束的本地失联 MCU 恢复由 WiFi 状态机和 `Esp8266Base` 主类本地阶梯负责。协议、身份、凭据、ACL 和 X509 校验错误不进入任何恢复重启阶梯。

`setConnectAttemptsEnabled(false)` 只禁止后续 DNS/TCP/TLS 新建连接，不主动断开已建立会话，也不停止该会话的 MQTT `loop()` 和收发；恢复为 `true` 后按既有退避时间继续。适用于执行器运行期间避免同步建连阻塞本地截止逻辑，不改变 Topic、消息、QoS 或认证契约。`connectAttemptsEnabled()` 返回当前门禁值。

`beginShutdown()` 是正常关闭 MQTT 和 OTA 重启前共用的受控下线入口。业务提供不透明 topic/payload；基础库复制到固定槽并发布 retained QoS1，返回 `true` 只表示成功入队。入队后普通 publish/subscribe、消息分发、重连请求和 readiness 确认均被禁止；只有 packetId 精确匹配的 PUBACK 才发送 MQTT DISCONNECT、flush 并释放 TLS。成功得到 `SUCCESS` 并保持 `PAUSED`，不会自动重连。

`Esp8266BaseMQTTShutdownResult` 包含 `NONE/IN_PROGRESS/SUCCESS/NOT_CONNECTED/INVALID_ARGUMENT/PUBLISH_FAILED/CONNECTION_LOST/PUBACK_TIMEOUT/DISCONNECT_FAILED/DISCONNECT_TIMEOUT`。PUBACK 等待默认 5000ms，使用 wrap-safe `millis()` 比较；同步 DISCONNECT 写失败使用 `DISCONNECT_FAILED`，DISCONNECT排空会使用整个shutdown剩余预算并检查SDK结果，超时或排空未确认返回 `DISCONNECT_TIMEOUT`。单次SDK调用只能返回后检查，因此不承诺硬实时上限。任何失败都不会伪装为成功，状态保持暂停。业务确认可以恢复后显式调用 `resumeAfterShutdown()`；只有 `shutdownSucceeded()` 才证明匹配 PUBACK、DISCONNECT 写入和 TLS 释放都已完成。

OTA 场景中，业务 prepare callback 必须先完成执行器安全停机；存在活动 MQTT 会话时还必须调用 `beginShutdown()`。`pauseForOTA()` 对已完全 disconnected、未配置或未 begin 的 MQTT 直接进入暂停并允许 OTA，但保留 `NOT_CONNECTED` 或既有失败结果，不能用 `shutdownSucceeded()` 描述这条无会话路径。CONNECTED、CONNECTING 或尚未释放的 transport 若没有完成受控下线则返回 false，OTA 报 `MQTT_PAUSE_FAILED`。参考 `examples/mqtt_terminal`。

```cpp
static bool connected();
static bool isConfigured();
static Esp8266BaseMQTTState state();
static const char* stateName();
static uint32_t attemptCount();
static uint32_t nextAttemptAt();
static Esp8266BaseMQTTDisconnectReason lastDisconnectReason();
static const char* lastDisconnectReasonName();
static int lastTlsErrorCode();
static const char* lastTlsErrorText();
```

只读诊断不返回 broker、clientId、用户名、密码或证书。TLS code/detail 在 BearSSL transport 释放前捕获；text 指向内部 96B 固定缓冲，并在下一轮连接前清空，不得长期保存。`/health` 只提供 TLS code。状态包括 `UNCONFIGURED/WAITING_WIFI/WAITING_TIME/BACKOFF/CONNECTING/CONNECTED/SHUTDOWN_WAIT_ACK/SHUTDOWN_DISCONNECTING/PAUSED`。

基础库 MQTT API 和状态只保存固定函数指针、固定数组和 `WiFiClientSecure` 对象；正常 PUBLISH/SUBSCRIBE/PUBACK/SUBACK 不使用通用 heap。BearSSL 缓冲保持 4096/1024，证书解析、TLS 会话及 ESP8266 Core 网络层仍是第三方动态内存边界。

---

## 8. Esp8266BaseOTA — OTA 更新

头文件：`Esp8266BaseOTA.h`

OTA 模块由 `Esp8266Base` 在内部初始化，应用代码通常无需直接调用。

`ESP8266BASE_USE_OTA=0` 时不会注册 `/ota` 页面、System 页面 OTA 入口或上传 POST 路由；如果设备仍显示 OTA 页面但上传最终返回 HTTP 404，说明当前运行固件可能来自旧版本或业务代码自定义页面，需要先通过串口刷入启用 OTA 的固件。

### 函数

```cpp
static bool begin();
static void handle();
```
`begin()` 注册 POST /ota 上传处理，必须在 `Esp8266BaseWeb::begin()` 之后调用；`handle()` 推进两阶段准备租约，由 `Esp8266Base::handle()` 自动调用。

```cpp
static bool isInProgress();
```
OTA 上传是否正在进行。

```cpp
enum class Esp8266BaseOTAFailure : uint8_t;
typedef bool (*Esp8266BaseOTAPrepareCallback)(char* reason, size_t reasonLen);
typedef void (*Esp8266BaseOTAFailureCallback)(Esp8266BaseOTAFailure failure);
typedef void (*Esp8266BaseOTASuccessCallback)();

static void setLifecycleCallbacks(Esp8266BaseOTAPrepareCallback prepare,
                                  Esp8266BaseOTAFailureCallback failure,
                                  Esp8266BaseOTASuccessCallback success = nullptr);
```

回调均为可选固定函数指针。prepare 可由认证后的空 body `POST /ota` 独立触发，也可兼容地在首个固件块通过头检查后运行；可写入最长 63 字符的拒绝原因。独立准备成功后 MQTT/TLS 保持暂停 15 秒，后续 multipart 上传直接进入 `Update.begin()`；租约到期且上传未开始时先恢复 MQTT，再以 `PREPARE_TIMEOUT` 调用 failure。failure 对每个失败或准备超时最多调用一次；Watchdog 与 MQTT 重连许可在 failure 之前恢复。Config/FileLog flush 在 `Update.end(true)` 前执行，失败会中止 Update。success 仅在 Update 成功后调用，MQTT 保持关闭等待重启。

### OTA 行为

1. GET /ota 页面使用 Web Basic Auth；页面内用 XMLHttpRequest 上传并显示进度
2. 推荐先发送空 body `POST /ota`：认证、业务 prepare、retained shutdown/PUBACK 和 TLS 释放全部在无固件 body 的独立连接完成，返回 `READY` 后获得 15 秒上传租约；后续同路径 multipart POST 上传固件，旧客户端可跳过准备
3. 页面提交前：内置 OTA 页用 `FileReader` 读取前 16 字节做 ESP8266 app bin 快速校验，失败时不发起上传并提示 `Invalid firmware: not an ESP8266 app image`
4. 上传开始：强制验证 Basic Auth；启用 `ESP8266BASE_USE_WATCHDOG=1` 时调用 `Esp8266BaseWatchdog::pause()`，日志输出 `upload_started`
5. 首个数据块：服务端做固件头检查；已有准备租约时直接使用已释放的 MQTT/TLS，否则兼容执行原单请求 prepare/pause；随后调用 `Update.begin(ESP.getFreeSketchSpace())`
6. 上传期间：分块写入固件，每块后 `yield()`，按 25% 阶梯输出 `upload_progress`，包含 `bytes`、`request_total`、`speed`、`elapsed`
7. 上传完成：先检查 Config/FileLog flush，再调用 `Update.end(true)`；输出 `upload_finished`，启用 Watchdog 时 `resume()`，执行 success callback；成功响应最多等待 1500ms TCP ACK 后输出含 `response_delivered` 的 `upload_success`，再延迟 500ms 后 `ESP.restart()`
8. 上传失败或中止：启用 Watchdog 时 `resume()`，输出 `upload_failed` 或 `upload_aborted`，包含已上传字节、`elapsed`、`average_speed` 和可读失败原因，返回简短错误信息；未使用的准备租约由 `handle()` 自动恢复 MQTT

OTA 使用 `ESP.getFreeSketchSpace()` 作为写入空间，不使用 `UPDATE_SIZE_UNKNOWN`（该常量仅 ESP32 有效）。当前不计算 SHA256；页面预检和服务端 ESP8266 镜像头快速校验用于提前拒绝明显错误平台、压缩包或明显非 ESP8266 app 镜像，接收是否成功由 `Update.write()` 和 `Update.end(true)` 的写入与镜像校验结果决定。浏览器进度条表示上传进度，不代表服务端已经接受固件。

---

## 9. Esp8266BaseNTP — 网络对时

头文件：`Esp8266BaseNTP.h`

### 函数

```cpp
static bool begin();
```
配置时区（POSIX TZ，UTC+8 内部按反号 `UTC-8`），并显式关闭 lwIP 从 DHCP option 42 获取 NTP；不再启动系统 SNTP（不调用 `configTime`/`sntp_init`），自研硬化 UDP 客户端是唯一设钟权威。由 `Esp8266Base::handle()` 在 WiFi 每次（重）连接时自动调用，幂等；已获可信时间后再次调用不会重新设钟。主动 UDP NTP 只接受当前等待服务器的响应，并校验响应来源 IP、端口、mode、stratum、leap indicator 与请求 nonce；解析 receive/transmit 的秒和 32 位小数，以本地单调 RTT 扣除服务端处理时间后估算单程延迟，不截断到整秒。

```cpp
static void handle();
```
驱动对两个钉死权威源的顺序采集。**未获可信时间时为设钟模式**：两个源必须解析到不同 IP、各自 RTT ≤ 500ms、时间值落在合理年份窗（2023..2035）、并按本地单调钟归一到同一时刻后结果一致（一致窗与实测 RTT 挂钩，下限 250ms），才 `settimeofday` 一次并置位本次启动的已可信闘锁；任一条件不满足就丢弃整批并按 2s→60s 退避重新采集（fail-closed：此时 MQTT/TLS 不放行）。**已获可信时间后为只校验模式**：周期性对双源重新比对，发现双源一致时间与本地墙钟偏差超过 2s 只置可疑标志并记录 `ntp_time_suspect`，绝不回拨或前拨墙钟（回拨会永久冻结命令账本）。首次设钟会切换日志时间格式，并记录实际时间、启动后毫秒数和推算的本次启动时间。WiFi 断开调用 `reset()` 释放 UDP，但**不清除可信闘锁**；重连后不重新设钟，墙钟继续走。

```cpp
static bool isSynced();
static uint32_t timestamp();
static bool hasMeasuredUncertainty();
static uint32_t lastSyncRttMs();
static uint16_t estimatedUncertaintyMs();
```
`isSynced()` 返回本次启动是否已获可信时间，是一次性闘锁，WiFi 掉线重连不会把它清回 false。`timestamp()` 返回当前 Unix 时间戳，未获可信时间时返回 0。双源设钟保留两源平均 RTT 和基于网络往返的保守一致窗估计，`hasMeasuredUncertainty()` 为 true 时另外两个值才有效；业务不得把格式上的毫秒当成已验证的毫秒准确度，该估计也不是硬实时误差保证。明文 NTP 的 nonce 主要防离线伪造；若本地网络把所有 UDP/123 重定向到同一台设备，不同 IP 门会拒绝采令，不同 IP + RTT 门 + 绝对年份窗是纵深防护，不宣称能抵御完全受控链路上的时间篡改。

```cpp
static bool formatTo(char* out, size_t len, const char* fmt);
```
使用 `strftime` 格式化当前时间。返回 `false` 表示未获可信时间或 buf 太小。

### 默认配置

| 参数 | 默认值 |
|------|--------|
| 时区偏移 | 28800（UTC+8，`ESP8266BASE_NTP_TIMEZONE`，支持半小时/负偏移） |
| NTP 权威源 | ntp.aliyun.com、ntp.tencent.com（必须两个、解析到不同 IP 且结果一致；已移除 cn.pool.ntp.org） |
| 第三源 | 默认为空（`ESP8266BASE_NTP_SERVER_3` 空串），当前不参与信任判定，仅保留编译期覆盖 |
| 运行期只校验间隔 | 3600s（`ESP8266BASE_NTP_SYNC_INTERVAL`）；复用启动期解析的 IP，不重新 DNS |
| 双源采集门限 | 单请求等待 3s、RTT ≤ 500ms、一致窗 = (RTTa+RTTb)/4 + 100ms（下限 250ms）、年份 2023..2035 |
| 冷启动源重试 | 每源遇到 DNS、发送失败、应答超时或 RTT 超过门限可重试一次，间隔至少 1s，保留同轮另一源的样本 |

### 使用示例

```cpp
char timeStr[20];
if (Esp8266BaseNTP::formatTo(timeStr, sizeof(timeStr), "%Y-%m-%d %H:%M:%S")) {
    ESP8266BASE_LOG_I("App ", "Time: %s", timeStr);
}
```

---

## 10. Esp8266BaseMDNS — mDNS 服务

头文件：`Esp8266BaseMDNS.h`

### 函数

```cpp
static bool begin(const char* hostname);
```
启动 mDNS，广播 `_http._tcp`（端口 80）。由 `Esp8266Base::handle()` 在 WiFi 连接时自动调用。WiFi 掉线后会重置，重连时自动重新启动。

```cpp
static void handle();
```
`MDNS.update()`，每轮调用。

```cpp
static bool isRunning();
```

### 约束

- hostname 最长 32 字符，来自启动期解析结果：合法 `eb_hostname` > 合法 `ESP8266BASE_DEFAULT_HOSTNAME` > `esp8266base`
- 不支持运行时改名并自动重启
- 不支持复杂 TXT 记录管理

---

## 11. Esp8266BaseSleep — 睡眠管理

头文件：`Esp8266BaseSleep.h`

### 函数

```cpp
static bool begin();
```
读取并记录唤醒原因，在 `Esp8266Base::begin()` 的最早期调用。

```cpp
static void modemSleep();
```
启用 ESP8266 SDK 管理的 `WIFI_MODEM_SLEEP`。CPU 继续运行，STA 连接保持，射频由 SDK 按 DTIM 间隔休眠。

```cpp
static void wakeModem();
```
恢复 `WIFI_NONE_SLEEP`。

```cpp
static void deepSleep(uint32_t sleepSec);
```
进入 deep sleep（单位：秒，最大 3600）。内部自动执行：

1. 启用 `ESP8266BASE_USE_WATCHDOG=1` 时调用 `Esp8266BaseWatchdog::pause()`
2. `Esp8266BaseConfig::flush()`
3. `WiFi.disconnect()` + `WiFi.mode(WIFI_OFF)`
4. 延迟 100ms
5. `ESP.deepSleep(sleepSec * 1000000ULL, WAKE_RF_DEFAULT)`

> **硬件要求**：deep sleep 需要 GPIO16 连接到 RST 引脚。

```cpp
static const char* wakeReason();
static bool isDeepSleepWake();
```

`wakeReason()` 返回值：

| 返回字符串 | 触发原因 |
|-----------|---------|
| `"power-on"` | 上电或外部复位（DEFAULT_RST / EXT_SYS_RST） |
| `"deep-sleep"` | deep sleep 到期唤醒 |
| `"soft-restart"` | 软件调用 ESP.restart() |
| `"wdt-reset"` | Soft WDT 或硬件 WDT 超时重启 |
| `"unknown"` | 其他原因 |

### 使用示例

```cpp
void setup() {
    Esp8266Base::begin();
    if (Esp8266BaseSleep::isDeepSleepWake()) {
        ESP8266BASE_LOG_I("App ", "Woke from deep sleep");
    }
}

// 采集后进入 deep sleep
void collectAndSleep() {
    float temp = readSensor();
    ESP8266BASE_LOG_I("App ", "Temp=%.1f, sleeping 60s", temp);
    Esp8266BaseSleep::deepSleep(60);
}
```

---

## 12. Esp8266BaseWatchdog — 看门狗

头文件：`Esp8266BaseWatchdog.h`

### 函数

```cpp
static void setSafetyCallbacks(Esp8266BaseEmergencyStopCallback emergencyStop,
                               Esp8266BaseRestartGuardCallback restartGuard);
static bool begin(uint32_t timeoutMs = ESP8266BASE_WDT_TIMEOUT_MS);
```
初始化，设置基础超时时间（范围 1000–3000ms，超出自动截断）。读取上次 WDT 重启记录。

```cpp
static void cycleStart();
```
主循环每轮入口调用（`Esp8266Base::handle()` 已自动调用）：从此刻测量本轮耗时。

```cpp
static void account(uint32_t maxBlockMs, uint32_t startedAtMs);
```
在某段“合法但可能较久”的阻塞子系统结束后调用（NTP/Web/MQTT 段已由 `Esp8266Base::handle()`
自动接入）：把该段实际耗时计入本轮已覆盖（超过 maxBlockMs 的部分按未覆盖计）。
业务自有的长阻塞段（如大文件 IO）也应套用：记录段起点并随后调用本函数。

```cpp
static void handle();
static void feed();
```
`handle()` 在主循环轮末检查返回后的“未覆盖”超时；`feed()` 只保留时间证据。基础库另用每秒 SDK timer 检查 heartbeat，默认 90 秒无推进即捕获持续 `yield()` 但不返回的冻结。执行器必须在 `begin()` 前注册无分配 `emergencyStop` 和普通网络重启 `restartGuard`；异步路径先安全关闭、写 RTC，再按预算调用 `system_restart()`。

```cpp
static void pause();
static void resume();
```
暂停/恢复看门狗检查。OTA 上传期间自动调用，长阻塞操作前也应调用。

```cpp
static void setApplicationReady(bool ready);
static void setLocalLinkHealthy(bool healthy);
static Esp8266BaseRestartDecision requestRestart(Esp8266BaseRecoveryCause cause);
static bool restartDecisionReport(uint32_t afterSerial,
                                  Esp8266BaseRestartDecisionReport& report);
static bool wasWatchdogReset();
static uint32_t resetCount();
static void clearResetCount();
static Esp8266BaseRecoveryCause lastRecoveryCause();
static Esp8266BaseWatchdogPhase lastStallPhase();
static bool lastRecoveryWasDenied();
static Esp8266BaseRestartDecision lastRecoveryDecision();
static uint8_t consecutiveRecoveryRestarts();
static uint8_t recoveryRestartsInWindow();
```
WDT 重启累计次数查询与清零。超时路径先写 RTC 标记并重启，下一次正常启动阶段补写 Config key `eb_wdt_count`。`setApplicationReady()` 由 MQTT readiness 自动驱动，稳定 30 分钟后打断连续重启链；可信 UTC 的 24 小时次数独立保留。`setLocalLinkHealthy()` 是与云端独立的本地通道，由主类按 STA 关联（非 AP 态）边沿喂入，本地连续健康 30 分钟同样只清连续重启链（false 边沿清零计时，不跨断开累计），不清 24 小时可信预算。`restartDecisionReport()` 以 serial 暴露最近一次被 guard、冷却或预算拒绝的固定快照，供业务形成持久诊断。

### 默认配置

| 参数 | 默认值 |
|------|--------|
| `ESP8266BASE_WDT_TIMEOUT_MS` | `2500` |
| 最小超时 | 1000ms |
| 最大超时 | 3000ms（不超过 ESP8266 Soft WDT） |

### 使用示例

```cpp
void setup() {
    Esp8266Base::begin();
    if (Esp8266BaseWatchdog::wasWatchdogReset()) {
        ESP8266BASE_LOG_W("WDT ", "WDT reset count=%lu",
                          (unsigned long)Esp8266BaseWatchdog::resetCount());
    }
}

void loop() {
    Esp8266Base::handle();  // 内部自动喂狗

    // 长操作时手动喂狗
    for (int i = 0; i < 500; i++) {
        doSlowWork(i);
        if (i % 50 == 0) {
            Esp8266BaseWatchdog::feed();
            yield();
        }
    }
}
```

---

## 13. 编译宏

在 `platformio.ini` 的 `build_flags` 中设置：

| 宏 | 默认值 | 说明 |
|---|---|---|
| `ESP8266BASE_LOG_LEVEL` | `1` | 日志等级：0=D, 1=I, 2=W, 3=E, 4=关闭 |
| `ESP8266BASE_DEFAULT_HOSTNAME` | `"esp8266base"` | 编译期默认 hostname，合法 `eb_hostname` 优先 |
| `ESP8266BASE_FILELOG_DEFAULT_MODE` | `ESP8266BASE_FILELOG_MODE_ERROR` | 文件日志默认运行模式：OFF/ERROR/WARN/INFO |
| `ESP8266BASE_FILELOG_PATH` | `"/logs/app.log"` | 文件日志路径 |
| `ESP8266BASE_FILELOG_MAX_BYTES` | `16KB` | 文件日志单段最大字节数 |
| `ESP8266BASE_FILELOG_ROTATE_FILES` | `4` | 文件日志轮转段数，1-4 |
| `ESP8266BASE_FILELOG_BUFFER_SIZE` | `INFO 默认 512，否则 0` | INFO 文件日志低优先级缓存；最大 512B |
| `ESP8266BASE_FILELOG_FLUSH_INTERVAL_MS` | `2000` | 低优先级文件日志缓存刷盘间隔 |
| `ESP8266BASE_CFG_READ_AUDIT_LEVEL` | `0` | 配置读审计等级，默认 DEBUG |
| `ESP8266BASE_USE_FILESYSTEM` | `1` | 挂载 LittleFS |
| `ESP8266BASE_USE_CONFIG` | 跟随 Filesystem | 编译 KV 配置与 deferred 队列 |
| `ESP8266BASE_USE_WIFI_CONFIG` | 跟随 Config | 持久化 WiFi 凭据 |
| `ESP8266BASE_USE_WEB_AUTH_CONFIG` | 跟随 Config | 持久化 Web Auth 密码 |
| `ESP8266BASE_USE_FILELOG` | 普通模式跟随 Config；Terminal 为 `0` | 编译 FileLog 与相关路由 |
| `ESP8266BASE_USE_WEB` | `1` | 编译 Web 管理页和 Web 扩展 API |
| `ESP8266BASE_PROFILE_MQTT_TERMINAL` | `0` | 正式 MQTT 智能终端模式；要求 Web/OTA/NTP/WDT/MQTT |
| `ESP8266BASE_TERMINAL_HOME_PATH` | `"/health"` | MQTT_TERMINAL 的 STA 根路径跳转目标；AP 配网仍固定跳转 `/wifi` |
| `ESP8266BASE_USE_MQTT` | 跟随 `MQTT_TERMINAL` | 编译通用 TLS MQTT 模块；要求 NTP |
| `ESP8266BASE_MQTT_RETRY_INITIAL_MS` | `2000` | MQTT 初始退避 ms |
| `ESP8266BASE_MQTT_RETRY_MAX_MS` | `60000` | MQTT 退避上限 ms |
| `ESP8266BASE_MQTT_SHUTDOWN_TIMEOUT_MS` | `5000` | 受控下线 PUBACK/正常断开单阶段超时 ms |
| `ESP8266BASE_MQTT_TX_SLOTS` | `2` | 固定出站槽位，范围 1-4 |
| `ESP8266BASE_MQTT_MAX_TOPIC_BYTES` | `128` | MQTT topic 上限 |
| `ESP8266BASE_MQTT_MAX_PAYLOAD_BYTES` | `512` | 出站 payload 上限；范围 64～768，超过 512 时增加固定 tail RAM |
| `ESP8266BASE_MQTT_RX_CHUNK_BYTES` | `64` | 入站分块窗口；完整入站上限仍为768B |
| `ESP8266BASE_MQTT_MAX_INBOUND_PAYLOAD_BYTES` | `768` | 入站 payload 上限 |
| `ESP8266BASE_USE_OTA` | `0` | 编译 OTA；要求 `ESP8266BASE_USE_WEB=1` |
| `ESP8266BASE_USE_NTP` | `0` | 编译 NTP 对时 |
| `ESP8266BASE_USE_MDNS` | `1` | 编译 mDNS |
| `ESP8266BASE_USE_SLEEP` | `1` | 编译 Sleep |
| `ESP8266BASE_USE_WATCHDOG` | `1` | 编译 Watchdog |
| `ESP8266BASE_WEB_MAX_APP_PAGES` | `4` | 应用页面最大注册数 |
| `ESP8266BASE_WEB_MAX_APP_APIS` | `6` | 应用 API 最大注册数 |
| `ESP8266BASE_WEB_TCP_BACKLOG` | `1` | TCP listener 待处理 peer 上限；范围 1～2，保护 HTTP hook 前的堆 |
| `ESP8266BASE_WEB_AUTH_USER` | `"admin"` | Basic Auth 编译期默认用户名 |
| `ESP8266BASE_WEB_AUTH_PASS` | `"admin"` | Basic Auth 编译期默认密码 |
| `ESP8266BASE_CFG_FORMAT_ON_FAIL` | `0` | LittleFS 挂载失败时是否自动格式化 |
| `ESP8266BASE_NTP_TIMEZONE` | `28800` | 时区偏移秒（UTC+8 = 8×3600） |
| `ESP8266BASE_NTP_SYNC_INTERVAL` | `3600` | NTP 重新同步间隔（秒） |
| `ESP8266BASE_NTP_SERVER_1..2` | ntp.aliyun.com / ntp.tencent.com | 双源一致才设钟，必须解析到不同 IP |
| `ESP8266BASE_NTP_SERVER_1_RETRY` / `ESP8266BASE_NTP_SERVER_2_RETRY` | 空串 | 冷启动重试使用对应服务商的备用域名，空串则重试原域名 |
| `ESP8266BASE_NTP_SERVER_3` | 空串 | 预留，默认不参与信任判定 |
| `ESP8266BASE_WDT_TIMEOUT_MS` | `2500` | 看门狗超时毫秒 |
| `ESP8266BASE_CFG_DEFERRED_SIZE` | `4` | deferred 写入队列长度 |
| `ESP8266BASE_CFG_DEFERRED_FLUSH_INTERVAL_MS` | `5000` | deferred 写入最小刷盘间隔 ms |
| `ESP8266BASE_CFG_KEY_MAX` | `24` | Config key 最大字符数 |
| `ESP8266BASE_CFG_STR_MAX` | `96` | Config string value 最大字节数 |
| `ESP8266BASE_WIFI_CONNECT_TIMEOUT` | `20000` | WiFi STA 单次连接观察窗口 ms |
| `ESP8266BASE_WIFI_STA_SETTLE_MS` | `150` | 切换 STA/断开旧状态后，调用 `WiFi.begin()` 前的稳定等待 ms |
| `ESP8266BASE_WIFI_STUCK_DISCONNECTED_MS` | `7000` | STA 连接中持续 `WL_DISCONNECTED` 无进展时，提前重启本轮连接 |
| `ESP8266BASE_WIFI_RETRY_FAST` | `2000` | WiFi 快速重试间隔 ms |
| `ESP8266BASE_WIFI_RETRY_FAST_COUNT` | `3` | WiFi 快速重试次数 |
| `ESP8266BASE_WIFI_RETRY_SLOW` | `10000` | WiFi 慢速重试间隔 ms |
| `ESP8266BASE_SLEEP_MAX_DEEP_SEC` | `3600` | deepSleep 最大秒数上限 |

> radio reset 节奏（失败阈值/冷却/窗口预算）与本地失联受控重启阶梯常量不是编译宏，统一在纯核 `src/Esp8266BaseLinkRecoveryCore.h` 以 `constexpr` 定义并可 host 单测：`RADIO_RESET_FAILURE_THRESHOLD=6`、`RADIO_RESET_MIN_INTERVAL_MS=600000`、`RADIO_RESET_WINDOW_BUDGET=3`、`LINK_RESTART_AFTER_MS=1800000`、`LINK_RESTART_MIN_RADIO_RESETS=2`、`LINK_RESTART_RETRY_MS=60000`。

## 13. Esp8266BaseJournal — 断线现场诊断档案

头文件：`Esp8266BaseJournal.h`；编译开关 `ESP8266BASE_USE_JOURNAL`
（默认在 Config+MQTT 组合下启用）。

JR02 使用固定 16B CRC 记录写入 LittleFS 环形槽（默认 8 槽 × 8KB = 64KB）。旧实验格式启动时直接删除，不迁移。事件进入 8 条 RAM 环并在 10 秒内下刷；RSSI/heap/loop lag 每分钟只在 RAM 聚合，每 30 分钟形成一条趋势记录。heap 以 64B 单位保存，文本视图用 `heap_min~7.31KiB` 形式保留两位近似精度，`~` 明确表示量化值而非逐字节现场值。每个 boot 和槽轮转写入会话边界。固定记录允许读侧反向 seek 全部保留内容，不再依赖有界批偏移环；活动槽坏尾被保留并轮转到新槽。

### 函数

```cpp
static bool begin();
static void beginBoot(uint32_t bootNo, uint8_t resetCode);
static void handle();
static void record(uint8_t kind, uint8_t flags, int16_t p1, uint16_t p2, uint16_t p3);
static void recordNow(...);            // 记录并立即下刷
static bool getStats(Esp8266BaseJournalStats& stats);
static uint16_t listSessions(Esp8266BaseJournalSession* out, uint16_t maxCount);
static bool dumpTail(uint32_t offsetRecords, uint32_t maxRecords,
                     Esp8266BaseJournalSummary& summary,
                     RecordVisitor visitor, void* ctx);
static uint8_t diagLevel();            // 0=ok 1=attention 2=error
static void formatRecord(...);         // ≤80 字符文本行（页面/raw 共用）
```

- 读取 API 全部有界、无堆分配；翻页用 `offsetRecords` 逐页拉取；
- 高频 `/health`/状态页只读 RAM `cachedSummary`，不访问 Flash；
- `dumpTail` 每槽只 open 一次并对固定记录反向 seek，扫描全部完整记录；
- `kind==0xFF` 是携带 bootNo/reset 的会话边界；
- 事件最多丢最后 10 秒 RAM 队列，趋势最多丢当前 30 分钟聚合；
- 静态增量约 0.3KB；写入、擦除、I/O 错误和队列丢弃见 stats。

### 对时与发送边界

NTP 不再启动 lwIP 系统 SNTP，并显式关闭 DHCP option 42 时间源，自研硬化 UDP 客户端是唯一设钟权威。每个源要求 8 字节随机请求标识匹配、来源 IP/端口匹配、NTP 版本 3、mode=4、leap/stratum 合法，并在接收前执行 3 秒请求超时；只有两个不同 IP 的源在 RTT ≤ 500ms、时间值合理且归一到同一单调时刻后结果一致时才设钟一次（见第 9 节）。设钟后运行期只周期性双源校验，发现偏差只置可疑标志、不改钟；WiFi 重连不清可信闘锁、不重新设钟。`isSynced()` / `timestamp()` 在未获可信时间时返回 false/0；`formatTo()` 格式化失败或缓冲不足返回 false。Web 流式发送补齐部分写入，失败关闭连接；每次 API 调用共用 30 秒发送预算，内置页面的 SDK 单次 write timeout 仍为 1500ms，不宣称整个请求可被抢占。详情见 [网络管理](08_networking.md)。


## MQTT 每次连接前准备 LWT

在 `begin()` 前调用 `bool Esp8266BaseMQTT::setPrepareCallback(Esp8266BaseMQTTPrepareCallback)`，nullptr 禁用；开始运行后注册返回false。回调签名 `bool callback(Esp8266BaseMQTTWill& will)`，视图字段为 topic、payload、length、qos、retain，初值是当前LWT。回调可更新全部视图；topic校验后复制至既有128B上限缓冲，payload由调用者借用至下次准备，不新增副本。保持原topic时不会因自拷贝而清空。

调用时序：WiFi就绪 → 可信时间就绪 → 连接许可/退避和最近Web活动门控通过 → 准备回调一次 → 本次TLS/MQTT连接。包括初次连接和失败后的每次实际重试；建立的会话处理消息不会再次调用。拒绝或非法LWT返回 `PREPARE_REJECTED/prepare_rejected`，不发起传输，沿原退避再试，不增加连接尝试计数或radio失败计数。原先已存在的故障恢复状态不会被拒绝准备伪装为恢复成功。未注册时保持configure提供的LWT。

topic最大128B、payload沿用MQTT原上限，QoS只能0/1，非零payload必须有topic与有效指针。回调在同loop同步执行，禁止递归调用MQTT方法、Flash写入或长阻塞；不得返回局部数组指针。它不提供平台身份算法、消息编码或业务重试策略。示例 `mqtt_terminal` 的attempt计数仅说明变长借用内容，不是平台connectionId。

## 可选可靠 Record Store

通过 `ESP8266BASE_USE_RECORD_STORE=1` 启用，Filesystem挂载后由应用显式begin。固定宽度/容量/世代、正逆序读取、全部API、非事务故障语义、维护暂停、当前磁盘格式及恢复规则见 [通用可靠记录存储](13_record_store.md)。该模块不依赖Config、Journal、MQTT或平台。
