# CHANGELOG.md

本文件记录从 **2026-05-06** 起 Esp8266Base 的新增能力、行为变化、重要优化和对业务项目有影响的使用建议。

目标读者是使用本基础库开发业务固件的项目。业务项目应优先阅读本文件，了解库最近提供了哪些新能力、默认行为有什么变化、是否需要调整自己的代码。

## 维护规则

- 只记录从 2026-05-06 起发生的变化，不补写早期历史。
- 每次新增功能、修复通用 bug、改变默认行为、调整 API、改变配置 key、影响日志/存储/WiFi/Web/OTA/Sleep/Watchdog 行为时，都必须更新本文件。
- 记录要面向使用者，说明“业务项目需要知道什么”，不要写开发过程流水账。
- 如果变更只影响内部实现且业务项目不需要感知，可以不记录。
- 详细 API 和完整行为仍以 `README.md` 和 `docs/` 为准。

## 记录格式

每条记录使用以下格式：

```markdown
## YYYY-MM-DD

### 新增
- ...

### 优化
- ...

### 修复
- ...

### 行为变化 / 使用建议
- ...
```

没有内容的小节可以省略。

## 2026-11-27

### 新增
- 可选第三独立 NTP 来源。前两源通过一致校验立即设钟；某来源失效、同 IP 或时间不一致时继续第三源，仍需两个合格来源。可单独设置第三源的最小请求间隔。默认继续使用两个来源。

### 修复
- 冷启动对时遇到 DNS、发送失败、响应超时或 RTT 超过门限时，当前源按原域名间隔至少一秒重试一次，保留同轮另一源的样本。重试使用新的请求标识，仍需双源一致才设钟和放行 MQTT/TLS。
- 终端未同步时，`/health` 提供最近一次 NTP 失败类型和对应源序号。
- 设钟和运行期校验使用应答采样之后的单调时间，修复跨毫秒刻度时样本年龄下溢导致的错误设钟或偏差告警。

## 2026-11-20

### 优化
- RecordStore 增加按物理 ID 顺序或逆序遍历，每段只打开一次，保留每条 CRC 和暂停检查。本地分页可直接续读，存储格式不变。
- RecordStore 追加触发轮转时复用同次追加的空间检查，独立检查点和重建仍各自校验余量。

### 修复
- 同步主循环超限先执行安全断开回调，再写 Journal 和日志，重启仍受原预算约束。超限诊断记录本轮未覆盖耗时最大的单段，便于定位。
- Config 读回校验后使用单次原子替换提交，支持 24 字节配置键，忽略未提交的临时文件；延迟写入按队列轮转重试。
- WiFi 凭证整组原子提交，清除失败返回 false。升级可以继续使用已存分文件凭证，其后换网或清除会写组合格式。写入组合格式后，如降级到仍用双文件格式的固件，需要通过恢复门户重新配网。

## 2026-10-31

### 优化
- **固定日志格式串全部 Flash 化，回收约 4.8KB 静态 DRAM**：Web/Config/OTA/Base 主类中剩余的 `ESP8266BASE_LOG_{I,W,E}` 字面量格式串此前驻留 DRAM `.rodata`，统一改用 `_P`（`PSTR`+`vsnprintf_P`），文案、级别、参数与运行行为不变。接入本库的 esp12f-relay 目标实测静态 RAM 54012→约 49.2KB（80KB 占用 66.0%→60.1%），Flash 基本不变；稳态空闲堆随之抬高约 4.7KB，使空闲堆重新越过 TLS 握手准入的 16KB 闸门，MQTT/TLS 在不降低任何准入/缓冲保护的前提下恢复可建连。与 2026-09 已完成的首批 51 处 Flash 化同手段，仅转换字面量调用；经变量传入的格式串不得套用 `_P`。

### 修复
- **弱网合法重连不再被误判为主循环冻结而强制断开输出**：`handle()` 此前只给 NTP/Web/MQTT 段声明了看门狗阻塞预算，WiFi 段（被动掉线 `REATTACH` 的 `stopAll()+WiFi.begin()`、radio reset 的有序停网与 settle delay、恢复键门户回调内的同步结案）零记账。弱信号下这些秒级合法重连会累计成 `uncovered>=2.5s`，触发轮末 `LOOP_STALL` 先 `emergencyStop()` 断开执行器，表现为“请求 N 分钟、实际跑 1～2 分钟被设备安全断开”。现以新常量 `ESP8266BASE_WDT_WIFI_ACCOUNT_MS`（默认 5000ms，可编译覆盖）包裹整个 WiFi 动作段，与 NTP/Web/MQTT 同款 `account()`；预算只覆盖本段阻塞之和（每轮至多消费一个 station action），超出部分仍计 uncovered，永不返回的循环仍由独立的 90s stall os_timer 兜底，不削弱任何冻结/安全保护。

### 优化
- `JNL_STALL` 诊断在原有 `phase`/未覆盖秒数外，新增 `p2=covered`（已声明预算）秒数，并把 `/diag` 行改为 `stall phase=.. uncovered=..s covered=..s`，用于区分“合法重连超出预算”与“完全未记账段冻结”；开机合成的 90s 硬冻结记录仍为 covered=0。

## 2026-10-30（二）

### 新增
- **WiFi 恢复键（GPIO0 长按进入临时配网门户）**：设备保存 WiFi 凭证后若现场更换路由器/修改密码，旧版本只能持续 STA 重试，网页不可达，需重放旧热点或串口擦文件系统。现在正常运行期间长按板载 BOOT/FLASH 键（默认 GPIO0，低电平有效）满 10 秒，即保留全部已存配置、临时打开纯 AP 配网门户（`ESP8266-Config-XXXX` / 192.168.4.1，复用既有 `/wifi` 页）。门户内提交新凭证后切回 STA；进入门户后不保存直接重启，仍连接原 WiFi——触发态是纯 RAM，不写 Config、不写 RTC。按住上电/复位仍是 ROM 下载模式，不冲突；50ms 消抖、一次按住只触发一次。编译期可配：`ESP8266BASE_WIFI_RECOVERY_BUTTON_ENABLED`（默认 1）、`_GPIO`（默认 0，禁止 Flash 引脚 6..11）、`_HOLD_MS`（默认 10000，1000..60000）、`_DEBOUNCE_MS`（默认 50，10..2000，须小于 hold）。新增纯核 `Esp8266BaseRecoveryButtonCore`（零 Arduino 依赖，host 测试 `tools/recovery_button_core_host_test.cpp` 由 `tools/check_logic.py` 编译执行，含回绕用例）。
- 新增业务安全钩子 `Esp8266BaseWiFi::setRecoveryPortalCallback(cb)`（裸函数指针，禁止 `std::function`）：进入门户前一刻、上层网络已有序关闭后、切换 AP 前同步调用，业务可在此强制断开执行器；回调不得阻塞或做网络操作。`Esp8266BaseWiFi::recoveryPortalActive()` 区分“恢复键门户”与“首启无凭证 AP”。

### 行为变化 / 使用建议
- **进/出门户都走 1.14.2 建立的有序停网分层**，不新增任何旁路：长按只登记 `StationAction::ENTER_RECOVERY_PORTAL`（人工动作，优先级可抢占同轮重连/退避），主类先关 mDNS/Web 监听/UDP/TCP PCB 再切 `WIFI_AP`；门户 `/wifi` POST 保存凭证后**不再在 HTTP handler 内直接 `softAPdisconnect/mode`**，改为先在仍存活的 AP 上发完 303、下一轮主循环经 `_teardownUpperNetwork()` 关闭含本次请求在内的全部 PCB 后执行 `EXIT_PORTAL` 切回 STA，消除“在活 AP netif 上切换 opmode”的 use-after-free 窗口。首启无凭证配网同样改走该延迟切回路径，303 现在可靠送达。AP 配网态（首启/恢复门户）下 radio reset 请求一律丢弃（`station_radio_reset_request_discarded reason=ap_config_active`），`WIFI_OFF→STA` 不会再拆掉正在服务的门户。
- full_demo 移除自定义“GPIO0 长按 1 秒 clearAll 重启”：与库恢复键在同一引脚上语义冲突（1s 会先于 10s 触发）。需要“恢复出厂”仍可在业务代码显式调用 `Esp8266BaseConfig::clearAll()` 后重启；GPIO0 现在统一表示“保留凭证的临时配网”。
- WiFi 模块常驻 RAM 增加 16B（消抖纯核 11B + 门户标志 1B + 回调指针 4B），门户瞬时堆与首启 AP 同模式（预算基线 ≥18KB），无新增堆分配/String/缓冲。

## 2026-10-30

### 修复 / 行为变化
- **radio reset 从“约每 2 分钟一次的常规动作”降为低频最后手段，消除错密码/弱信号下反复冷拆电台**。上一版（10-29 三）虽然把 radio reset 的触发面从云端收窄到本地 CONNECTING 失败，但连续失败 6 次即冷拆、无冷却，错密码或路由器长期关机时仍会约每 2 分钟 `WIFI_OFF` 一次（实测 9 分钟 4 次），−80dBm 下反复冷关联可能拖死自愈。现把节奏抽进纯核 `Esp8266BaseLinkRecoveryCore::RadioResetGate`：**本 boot 首次**仍连续 6 败即触发（约 2 分钟，保留 SDK station 软卡死的快速自愈）；其后受 **10 分钟绝对冷却**（`RADIO_RESET_MIN_INTERVAL_MS`）与**每失联窗口最多 3 次**（`RADIO_RESET_WINDOW_BUDGET`）约束，冷却中/预算用完只走普通 10s 慢重试，绝不冷拆。错密码/持续弱信号下 reset 只出现在约失联后 2/12/22 分钟共 3 次。成功关联清零窗口预算与连续失败，但不清绝对冷却（偶发 flap 不解除安全带）。资格判定必须在 `_scheduleRetry()` 内每次失败重评，不合格时走与普通慢重试相同的布臂。
- **radio reset 前确定性停止 mDNS**：新增 `Esp8266BaseMDNS::stop()`（`MDNS.end()`），在主类有序停网时先于 Web/UDP/TCP 调用。mDNS 自持的 Core 内部 `UdpContext` 不在 `WiFiUDP::stopAll()` 链表，是原 netif 拆除 use-after-free 崩溃最疑似的残留 PCB。边界：Core netif 状态回调不会因此注销，已 accept 未读的 backlog TCP 无公开 API 可丢弃，这两类残留仍靠真机长稳证据。
- **连续重启链可由本地链路健康清零**：新增 `Esp8266BaseWatchdog::setLocalLinkHealthy(bool)`，与云端 `setApplicationReady()` 独立。本地 STA 连续健康 30 分钟（非 AP 态）同样只清 `_consecutiveRestarts`，不清可信 UTC 的 24h 预算；修复“不连云的设备连续链只能靠外部复位清”的潜在缺陷，避免纯外网长期不通吃光后续 `LOOP_STALL` 合法重启预算。

### 破坏性 API 变更
- 删除 `Esp8266BaseRadioResetSource` 枚举与 `lastRadioResetSource()`；`requestRadioReset()/consumeRadioResetRequest()` 去掉来源形参（请求降为 bool），`executeRadioReset()` 收窄为 `private` 并 `friend Esp8266Base`，业务不再能绕过主类有序停网直接物理复位。来源唯一（本地状态机），`JNL_RADIO_RESET` 的 flags 字节固定记 0、p1 仍为累计次数。
- 删除 WiFi 头中的 `ESP8266BASE_WIFI_RADIO_RESET_FAILURE_COUNT` 与 `ESP8266BASE_LOCAL_LINK_MCU_*` 宏；节奏常量统一在纯核 `src/Esp8266BaseLinkRecoveryCore.h`（`RADIO_RESET_*` / `LINK_RESTART_*`），新增配套 host 状态机测试 `tools/link_recovery_core_host_test.cpp`（含 millis 跨 2^32 回绕），由 `tools/check_logic.py` 编译执行。

## 2026-10-29（三）

### 修复
- **云端 MQTT 传输失败不再冷拆 WiFi 电台，修复弱信号下局域网长时间不可达与 radio reset 崩溃**。原实现中连续 6 次可恢复的云端传输失败（DNS/TCP/TLS 失败都计为 `TCP_DISCONNECTED`）即调用 `WiFi.mode(WIFI_OFF)` 完整重置电台；但该信号无法区分“云端不通”与“本地 WiFi 假在线”——路由器 WAN 断开、broker 不可达或纯弱信号外网丢包时，STA 本地关联可能仍正常，冷拆电台会砸掉可用的局域网，并在 −80dBm 下冷重连数十分钟。且切 `WIFI_OFF` 前未关闭活跃 PCB（Web :80 监听、mDNS/NTP socket），SDK `netif_remove` 时可能 use-after-free 崩溃（现场 `reset=exception`）。现：
  - MQTT 云端失败**只在 MQTT 层退避重连**，不再请求/执行 radio reset，也不直接升级 MCU 重启。
  - radio reset 改为分层所有权：`Esp8266BaseWiFi` 仅在 CONNECTING 连续失败时 `requestRadioReset()`，由 `Esp8266Base` 主类在同一主循环上下文先有序关闭上层网络（`Web::suspendForRadioReset()` 关监听、`WiFiUDP::stopAll()`、`WiFiClient::stopAll()`），再经唯一入口 `executeRadioReset()` 物理 `WIFI_OFF→STA`，消除活跃 PCB 下的拆除崩溃。
  - 长期失联受控 MCU 重启阶梯从 MQTT 层迁到 `Esp8266Base` 主类，且只认 STA 本地状态：连续本地不可达 30 分钟（`ESP8266BASE_LOCAL_LINK_MCU_RECOVERY_AFTER_MS`）且窗口内本地 radio reset 增量 ≥2（`..._RADIO_RESETS`）才经 Watchdog 申请重启，guard/冷却/预算不变；**WiFi 关联正常但外网断时不 arm、不重启**；AP 配网态不 arm。

### 行为变化 / 使用建议（含破坏性 API 变更）
- **删除公共 API `Esp8266BaseWiFi::recoverStation()`** 及 MQTT 侧 radio/MCU 阶梯宏 `ESP8266BASE_MQTT_WIFI_RECOVERY_FAILURE_COUNT`、`..._COOLDOWN_MS`、`ESP8266BASE_MQTT_MCU_RECOVERY_AFTER_MS`、`..._RADIO_RESETS`。云端失败不再能触发 WiFi 复位；如有业务曾依赖该语义，改为依赖本地链路自愈。
- 新增 `Esp8266BaseWiFi::requestRadioReset/consumeRadioResetRequest/executeRadioReset/lastRadioResetSource` 与 `Esp8266BaseRadioResetSource`；新增 Web `suspendForRadioReset()/resumeAfterRadioReset()`（stop/begin 不删路由，保持 backlog=1）。
- `recoveryReport().radioResetCount` 语义改为“本次云端恢复窗口内本地 radio reset 增量”，仅供诊断动作分类，不再代表 MQTT 触发的复位。
- **`ESP8266BASE_WIFI_RETRY_SLOW` 默认 60000→10000**：掉关联后 3 次 2s 快重试进入 10s 慢重试，弱网恢复从分钟级压到十秒级，仍保留退避避免风暴。库根 `platformio.ini` 不再覆盖该值，旧的显式 60000 覆盖需业务自行评估。
- 不新增 ping/网关假在线探测：SDK beacon 超时会让 `WiFi.status()` 离开 `WL_CONNECTED`，既有 CONNECTED 状态机即重连；deep-sleep 路径的 `WIFI_OFF` 不在本次有序停网范围内。

## 2026-10-29（二）

### 修复
- **已可信后 WiFi 重连不再强制重新解析 NTP 域名，消除弱网下空闲网页卡顿**。原实现 `begin()` 在每次（重）连接时无条件清空两个源的已解析 IP，导致已获可信时间后每次重连的 VERIFY 仍做两次同步 `WiFi.hostByName()`（DNS 缓存未命中时每个最长约 10s，NTP 在主循环中位于 Web 服务之前），弱网反复掉线时会出现秒级到 20s 的局域网无响应窗口。现：未获信时仍每次重连重新解析（双源采集需要）；已获信后默认复用缓存 IP、稳态重连零同步 DNS；仅当上一轮 VERIFY 因网络类原因（`dns_failed`/`send_failed`/`response_timeout`）失败，才在下一次重连刷新一次解析（应对服务器 IP 变更/漫游到异构网络），时间不一致不触发刷新。对齐 1.9.x 后台 SNTP 的稳态零阻塞行为；不改变设钟信任判定与 fail-closed 语义。

## 2026-10-29

### 优化
- **NTP 新增安全关键活动闸门 `Esp8266BaseNTP::setActivityActive(bool)`**：双源采集的同步 `WiFi.hostByName()` 在弱网/反复重连下可能阻塞主循环数秒。驱动安全关键输出（继电器等）的项目应在输出运行期间置 `true`：进入时安静释放在途 UDP 且不发起任何 DNS/UDP，**不清可信闩锁、不计失败退避**；回到 `false` 时安排约 200ms 后重新采集/校验。默认 `false`，旧项目行为不变。本地安全截止必须继续使用单调时钟，不依赖本闸门期间暂停的墙钟校验。

## 2026-10-27

### 修复
- **NTP 可信对时，修复墙钟被不可信源设快导致命令在 TTL 内被误判 expired**。原实现同时启用 lwIP 系统 SNTP（`configTime`）且 `SNTP_CHECK_RESPONSE=0`、默认信任 DHCP option 42 下发的时间源，现场路由器/光猫可把自己 advertised 为 NTP 并把设备钟设快约 10 秒；该错误时间之后不会被纠正。现自研硬化 UDP 客户端成为唯一设钟权威：不再调用 `configTime`/`sntp_init`，并显式 `sntp_servermode_dhcp(0)`；只有两个钉死权威源（ntp.aliyun.com、ntp.tencent.com）解析到**不同 IP**、各自 RTT ≤ 500ms、时间落在 2023..2035 合理年份窗、按单调钟归一到同一时刻后差值在与 RTT 挂钩的一致窗内，才 `settimeofday` 一次。默认源移除质量参差的 `cn.pool.ntp.org`。

### 新增
- **Web 软重启成为两个 profile 的基础能力**。`ESP8266BASE_PROFILE_MQTT_TERMINAL=1` 过去不注册任何重启路由，现与 full profile 一样提供 `GET/POST /reboot`：GET 返回零 JavaScript 的纯 HTML 二次确认页（GET 绝不触发重启），POST 必须同时通过 Basic Auth、每次启动表单令牌和显式 `confirm=1`；终端配网页 `/wifi` 底部增加“重启设备”入口。复位前先调用已注册的 emergency-stop 安全回调**立即断开受控输出**，再回复 Rebooting 页、落盘并重启。full profile 的重启表单同时补齐了原先缺失的 CSRF 令牌。
- `Esp8266BaseWatchdog::invokeEmergencyStop()`：公开静态方法，供需要在复位/维护前无条件断开受控输出的路径复用；未注册回调时为 no-op。
- **部署环境标识 `cloudEnv`**：新增 `Esp8266Base::setDeployEnvLabel(const char*)`（转发 `Esp8266BaseWeb::setDeployEnvLabel`），业务在 `begin()` 前传入部署环境标签（如 `"test"`/`"production"`，建议直接传字符串字面量）；非空时 `/health` 输出 `"cloudEnv"` 字段，用于现场一眼区分正式/测试设备。默认不设置则不输出该字段，旧消费方无需改动；只保存指针（4B 静态），不复制字符串。

### 行为变化 / 使用建议
- **NTP 改为 fail-closed**：两个权威源不可达、解析到同一 IP、高 RTT 或结果不一致时，设备不采信任何时间、`isSynced()` 保持 false，MQTT/TLS 不放行（上云延后并重试）；本地定时与 15 分钟安全上限不依赖墙钟，继续工作。部署现场必须放行到这两个域名的 UDP/123。明文 NTP 不抵御完全受控链路，不同 IP+RTT 门+年份窗为纵深防护。
- `isSynced()` 语义改为“本次启动已获双源可信时间”的**一次性闘锁**：WiFi 掉线重连不清回 false、不重新设钟；运行中周期性双源校验发现本地钟偏差超过 2s 只记录 `ntp_time_suspect` 并置标志，**绝不回拨/前拨墙钟、不自动重启**（回拨会永久冻结命令账本）。需要“运行中错钟受控重启自纠”的项目须另行设计与授权。
- `ESP8266BASE_NTP_SERVER_3` 默认改为空串，当前仅前两个源参与信任判定，宏保留用于编译期覆盖；时区宏支持半小时与负偏移（UTC+8 内部按 POSIX 反号 `UTC-8`）。
- RAM：esp12f-relay 消费端完整 ELF 实测 NTP 加固 + Web 重启合计 53340→53440B（+100B，65.23%，66% 红线与 54067B 静态门禁均通过，余 627B）；NTP 模块自有静态约 170B，仍在 ≤232B 预算内。

## 2026-09-07

### 修复

- Watchdog 增加独立 SDK `os_timer` heartbeat 监护，覆盖主循环卡在持续 `yield()` 的 SDK/lwIP/TLS 调用中、轮末检查永远无法执行的故障；执行器通过无分配安全回调先关闭输出，再按 RTC 预算受控重启。
- MQTT 恢复计数延迟到 application-ready 才清除，并把 CONNACK 后的订阅/readiness 失败纳入恢复周期；连续可恢复失败触发 radio reset，长期失败在业务安全 guard 允许时请求有预算 MCU 重启。永久协议、凭据和 ACL 错误不进入重启阶梯。
- Journal 直接采用不兼容的 JR02 固定记录格式，启动时删除旧实验格式；移除每槽只保留 16 个批偏移造成的历史遗漏，损坏活动槽保留并轮转，读侧可遍历全部完整记录。
- Journal 将 1 分钟采样改为 RAM 中 30 分钟聚合，事件仍在 10 秒内下刷；修复事件下刷时间变量未更新导致趋势近似每分钟写 Flash的问题。
- Journal 的常规趋势/事件下刷在 Web 最近活跃的 3 秒内延期，避免 LittleFS 临时堆与 TLS 在线 Web 响应峰值叠加；同步恢复重启前的 `recordNow()` 仍保持强制持久化，异步 heartbeat 回调仍不访问文件系统。
- Journal 趋势文本不再把 `heap_min` 截断为整数 k；现在按既有 64B 存储精度以两位 `KiB` 近似值输出，并补齐 `samples`、`dBm`、`ms` 语义，不改变 JR02 记录、采样频率或 Flash 写入。
- Web listener 默认 TCP backlog 收紧为 1：ESP8266 Core 在 HTTP 预解析 hook 之前、SDK context 中为每个待处理 peer 动态创建 `ClientContext`，限制 backlog 可阻止 TLS 低堆时并发连接先于堆闸门触发 `operator new` OOM。可用 `ESP8266BASE_WEB_TCP_BACKLOG` 配置为 1～2，扩大前必须完成目标机压测。自定义启动必须先调用 WebServer `close()`，否则不会初始化 Authorization header 收集。
- Web 预解析 hook 对已接收客户端启用 `WiFiClient` sync 写：每次写入等 ACK 且不保留临时 TCP 发送副本，修复 MQTT/TLS 在线、另有 peer 等待时，流式页面仍可能在通过堆闸门后把空闲堆压低并触发 SDK `Exception (29)` 的问题；响应可能略慢，但不改变响应内容、闸门阈值、TLS 缓冲或 lwIP 池。
- MQTT 最近 TLS 错误文本缓冲由 96B 收紧为 80B；仍保留有界诊断文本，不改变 BearSSL 4096/1024 缓冲、恢复分类或 API。
- 修正静态检查中把密码脱敏文案当错误、逻辑检查把 `resetReasonName` 误识别成旧参数名的错误断言。
- `/wifi` GET 不再读取或把已保存密码写回 HTML；重新保存网络时必须重输密码，避免浏览器页面和页面缓存暴露凭据。

### 新增

- MQTT 通过 `recoveryReport()` 暴露带稳定 serial 的最近恢复快照；Watchdog 通过 `restartDecisionReport()` 暴露最近一次 guard/冷却/预算拒绝，业务可用固定结构形成可靠诊断记录。
- 重启预算拆为 60 分钟冷却、application-ready 稳定 30 分钟打断的连续 2 次约束，以及可信 UTC 下独立的 24 小时最多 2 次窗口；未知时间不伪造 24 小时判断。

### 行为变化 / 使用建议

- Watchdog RTC 保留范围由 word 64-66 扩展为 64-70（28B）。业务不得复用；旧 RTC 内容因结构与校验变化直接忽略，不迁移。
- 使用执行器的项目应在 `Esp8266Base::begin()` 前调用 `setSafetyCallbacks()`；普通网络恢复受 restart guard 限制，真正 loop stall 始终先执行 emergency stop。

## 2026-09-06

### 新增

- `Esp8266BaseJournal`：断线现场诊断档案（编译开关 `ESP8266BASE_USE_JOURNAL`，默认在
  Config+MQTT 组合下启用）。事件（WiFi 状态迁移、MQTT 连接尝试/成功/关闭原因、radio 复位、
  停滞）与 1 分钟趋势采样（rssi/heap/loop lag）写入 LittleFS 环形槽
  （默认 8 槽 × 8KB = 64KB，宏 `ESP8266BASE_JOURNAL_SLOT_COUNT/BYTES` 可配），
  满则覆盖最旧；每个 boot 一条会话头（bootNo/reset）；批 CRC、坏批自愈；
  提供只读会话列表/尾部导出/统计与 `diagLevel` 判定。RAM 增量 <= ~1KB。
- `/health`（MQTT terminal 形态）新增 `diagLevel`（ok/attention/error）与 `diagBrief`
  字段；WiFi/MQTT/停滞事件自动入档案。
- `Esp8266BaseWatchdog::cycleStart()/account()`：轮内停滞检测新语义（见修复）。

### 修复

- **应用看门狗接线失效（关键）**：旧实现每个子系统前后都 `feed()`，唯一检查点紧随最后一次
  feed，测量的是微秒级间隔——任何子系统“停顿后返回”或“永不返回”的停滞都无法触发重启，
  主循环一旦卡在内部 yield 的等待里，软狗与应用看门狗同时失效，只能断电恢复。
  现改为：主循环轮首 `cycleStart()`，轮末 `handle()` 测整轮；NTP/Web/MQTT 等合法长操作段
  结束后用 `account(maxMs, startedAtMs)` 把实际耗时计入已覆盖（超上限部分按未覆盖计），
  未覆盖时间超过基础超时（默认 2.5s）即重启。`feed()` 保留为兼容 API。
  `handle()` 检查点在主循环内，只负责返回后的超时；2026-09-07 起“永不返回”的停滞由基础库独立 SDK timer 监护。

### 行为变化 / 使用建议

- WiFi 睡眠策略显式化：`Esp8266BaseWiFi::begin()` 默认显式设置 modem-sleep MIN 级
  （每 DTIM 醒一次收 beacon，稳定优先）；此前依赖 SDK 隐性默认。需要零省电时定义
  `ESP8266BASE_WIFI_NO_SLEEP=1`（弱信号排障/低延迟场景），需要更深度睡眠的项目请自行
  评估 MAX 级/light sleep（弱信号下丢 beacon/deauth 风险上升）。
- 档案写入策略为事件驱动 + 趋势 30 分钟兜底；稳定运行期写入极少；掉电最多丢最近趋势段
  （事件即时入 RAM 环，按批下刷）。
- 高频只读路径（/health、状态页）读 RAM 摘要缓存（cachedSummary，不访问 Flash）；
  页面导出走 dumpTail（每槽单次 open、批间 seek）——避免按批 open/close 造成的堆碎片
  （曾导致 max_block 跌破 Web 堆闸门出现 503）。实测 30 次混合 /switch+/diag 全 200、
  空闲堆 ≥4.75KB、max_block ≥4.1KB、0 重启。
- Journal 引入约 <=1KB 静态 RAM 与少量 LittleFS 占用（默认 64KB 上限），业务构建需复核
  内存预算（`docs/04_memory_budget.md`）。

## 2026-09-01

### 新增

- `Esp8266Base::bootCount()`、`resetReason()` 与 `resetReasonName()` 暴露本次启动的原始复位证据；`power-on-or-external-reset` 仅表示 SDK 类别，业务不得据此直接断言停电。
- `Esp8266BaseWiFi::recoverStation()` 允许上层在 SDK 仍报 `WL_CONNECTED`、但传输持续失败时请求完整 radio 恢复；不重启 MCU、不改凭据、不进入 AP。

### 修复

- MQTT 在连续 6 次 DNS/TCP/TLS 建连失败后、且距上次上层恢复至少 15 分钟时请求一次 WiFi radio 恢复，补齐 `WL_CONNECTED` 假在线绕过原 WiFi 状态机的自愈路径。TLS 缓冲仍为 4096/1024，lwIP、Web 与本地业务行为不变。

## 2026-08-30

### 修复

- WiFi 有凭证但连续连接失败达到 6 次时执行有界 `WIFI_OFF → WIFI_STA` radio 恢复并重新启动 STA/DHCP，修复路由器晚启动或重启后普通 `disconnect + begin` 可能长期停在 ESP8266 SDK station 卡态的问题；不重启 MCU、不清除配置、不进入 AP。
- 主动 UDP NTP 不再丢弃 transmit timestamp 的 32 位小数并把系统时间截断到整秒；现在结合 server receive/transmit 和本地单调 RTT 估算响应到达时 UTC，避免基础库人为引入接近 1 秒的量化误差。
- WiFi 与 Web 认证日志不再输出明文密码，也不再在密码不匹配日志中输出候选值或期望值；保留非敏感的来源、长度和结果字段，密码正文统一为 `[redacted]`。

### 新增

- `Esp8266BaseWiFi::attemptCount()`、`radioResetCount()` 及 `/health` 的 `wifiAttempt`、`wifiRadioReset` 提供本次启动的 WiFi 恢复证据。
- `Esp8266BaseNTP::hasMeasuredUncertainty()`、`lastSyncRttMs()` 和 `estimatedUncertaintyMs()` 暴露主动 NTP 的 RTT/误差估计；系统 SNTP 无测量证据时明确不可用，业务不得伪造亚秒精度。
- `ESP8266BASE_MQTT_MAX_PAYLOAD_BYTES` 的可配置上限从 512B 扩展到 768B；默认仍为 512B。超过 512B 时固定出站槽拆成 512B head 与最多 256B tail 并顺序写出，不新增动态 packet，也不改变 BearSSL 4096/1024 缓冲。

### 优化

- 日志新增 `log_P()` 与 `ESP8266BASE_LOG_{D,I,W,E}_P`；格式串保留在 PROGMEM，供日志较多且 RAM 紧张的 ESP8266 业务模块使用，日志级别、输出 hook 和 128B 栈缓冲行为不变。

### 行为变化 / 使用建议

- 业务只有在封闭协议单包确实超过 512B 且完成静态 RAM 与真机堆验证后才应提高出站上限；每增加 1B 会按 `ESP8266BASE_MQTT_TX_SLOTS` 增加固定 RAM，其他项目的默认构建不受影响。
- `_P` 日志宏的 `fmt` 必须是字符串字面量；运行时格式串继续使用原日志宏。

## 2026-08-28

### 修复

- `/wifi` 保存 SSID 和密码时不再删除合法的首尾空格。
- `/wifi` 和 `/auth` 的内置表单新增每次启动随机请求令牌，无效 POST 返回 `403` 且不修改配置。
- OTA 在 MQTT 未配置、未 begin 或 transport 已完全断开时可直接暂停并继续，修复业务关闭 MQTT 或 Broker 不可达时被错误拒绝；活动或尚未释放的连接仍须完成受控下线。

### 新增

- MQTT 新增通用受控正常下线：业务提供不透明 topic/payload，基础库发布 retained QoS1，精确匹配 PUBACK 后才正常 DISCONNECT，并保持暂停直到显式恢复。
- OTA 复用同一受控下线状态机；活动 transport 的入队失败、PUBACK 超时和正常断开超时均拒绝开始固件写入，不使用 force close。

## 2026-08-26

### 新增

- 新增正式公共模式 `ESP8266BASE_PROFILE_MQTT_TERMINAL`，统一轻量 HTTP 运维面、TLS MQTT 与 OTA 生命周期。
- 新增可选 `Esp8266BaseMQTT`：基于 `bertmelis/espMqttClient 1.7.3`，提供 WiFi/NTP 门控、有界指数退避、QoS 0/1/2 publish/subscribe、LWT、keepalive、连接/断线/分块消息函数指针回调和只读诊断。
- 新增 `examples/mqtt_terminal` 和 `tools/ota_upload.sh`；示例使用 `.invalid` host、占位 clientId 和公开 trust anchor，不含真实凭据。

### 修复

- 修复 `tools/ota_upload.sh` 同时传入互斥的 curl `--fail` / `--fail-with-body` 导致上传无法启动；新版 curl 使用 `--fail-with-body`，旧版由脚本判定非 2xx，均保留设备错误正文并失败退出。
- OTA 在 `Update.end(true)` 前检查 Config 和 FileLog flush 结果；失败时中止 Update、返回明确错误并恢复 Watchdog/业务失败回调，不留下待启动镜像。
- MQTT_TERMINAL 的 `GET /` 在 AP_CONFIG 下 `303 /wifi`、STA 下 `303 /health`，修复无凭据首次访问根路径无法直接进入配网的问题。
- TLS transport 释放前保存 BearSSL code/detail，新增 SUBACK、publish acknowledgement、client error 回调与拒绝日志；新连接会清理陈旧 TLS 错误。
- 拒绝 password 无 username、LWT payload 无 willTopic 的不一致 MQTT 配置。

### 行为变化 / 使用建议

- 默认完整 Web 模式不变。MQTT_TERMINAL 不提供完整首页或 `GET /ota`，但保留相同 Basic Auth 的 `POST /ota`；业务路由容量为 0 时不保留数组。
- OTA prepare 拒绝不影响 MQTT；通过后基础库自动暂停 MQTT/TLS。失败先恢复 Watchdog 与 MQTT 重连许可，成功保持通信关闭并重启。
- MQTT 的 `ota_pause` 日志在 TLS 释放判定后输出原始 `heap` / `max` 字节值，用于验收 `Update.begin()` 前的关键资源窗口，不新增常驻状态。
- MQTT/TLS 通信缓冲未缩小：MQTT 收发使用上游默认值，BearSSL 保持 4096/1024。ESP8266 同步 TLS connect 单次尝试可能阻塞到网络超时，真机堆、故障恢复和长时间运行仍需验收。

## 2026-05-14

### 优化

- `FOOTER_COMPACT` 底部导航在窄屏下切换为两行左对齐面板，避免手机上 `Free heap / Up / RSSI` 状态行换行后靠右。

### 修复

- Web WiFi POST 现在先按原始参数长度校验 SSID 和密码，避免脚本提交超长密码时被截断后静默保存。
- Web WiFi 超长 SSID/password 错误页现在会显示明确的 32/63 字节上限。
- 404 响应现在也要求 Basic Auth，保持除 `/health` 外的内置 Web 边界一致。
- Config `getInt()` / `getBool()` 改为严格解析；损坏值会记录 WARN 并返回默认值。
- `ESP8266BASE_FILELOG_PATH` 增加编译期长度检查，避免长路径被静默截断。

### 文档 / 示例

- 明确 WDT 超时异常路径只写 RTC 标记、不写 LittleFS；正常重启、deep sleep、OTA 成功仍会 flush 配置和文件日志。
- 更新 Web 静态 RAM 预算说明，将库自有静态 RAM 目标拆为核心裁剪、全模块默认和全模块 INFO FileLog 三档，并清理 `full_demo` 中容易被业务项目模仿的整页栈缓冲和局部 String 文件名写法。

## 2026-05-12

### 行为变化 / 使用建议

- 文件日志重构为独立 `Esp8266BaseFileLog` 模块，运行时只支持 `OFF / ERROR / WARN / INFO` 四种模式；当前模式保存到 `eb_filelog_mode`。
- 移除旧的参数拼装式文件日志 API 和旧宏命名；业务项目改用 `Esp8266BaseFileLog::setMode()` 以及 `ESP8266BASE_FILELOG_*` 构建期资源策略宏。
- `Esp8266BaseLog` 拆分 `setRuntimeLevel()` 和 `setSerialLevel()`：FileLog 切到 WARN/INFO 只确保 runtime level 足够，不修改 Serial level。
- Web 低频维护入口统一为 System：外层内置导航只保留 `Status / Logs / System`，WiFi、Auth、OTA、FileLog、清日志和重启入口聚合到 `GET /system`。
- `GET /reboot` 和 `POST /reboot/filelog` 移除；重启动作只保留 `POST /reboot`，FileLog 模式保存改为 `POST /system/filelog`。
- `Esp8266BaseWebBuiltinLabel` 只保留 `HOME / LOGS / SYSTEM`，业务项目应把旧的 `WIFI / OTA / AUTH / REBOOT` 自定义标签删除或改为 `SYSTEM`。
- System 页面包含 FileLog 模式设置；Logs 页面只负责查看日志。`OFF` 不删除已有日志，清空内容仍由 Clear logs 独立负责。
- `full_demo` 使用库默认 ERROR 文件日志，不再在应用代码中配置路径、大小和轮转参数；需要调试时可临时切到 WARN 或 INFO。

## 2026-05-09

### 行为变化 / 使用建议

- Watchdog 移除 `eb_wdt_pending` 配置 key 和对应兼容识别路径；WDT 超时只通过 RTC user memory 标记，下一次正常启动阶段只补写 `eb_wdt_count`。业务项目不要读取、写入或依赖 `eb_wdt_pending`。

## 2026-05-08

### 修复

- 修复 `ESP8266BASE_USE_OTA=1` 且 `ESP8266BASE_USE_WATCHDOG=0` 时 OTA 模块引用 Watchdog pause/resume 导致链接失败的问题。
- 修复 `ESP8266BASE_USE_SLEEP=1` 且 `ESP8266BASE_USE_WATCHDOG=0` 时 deep sleep 路径引用 Watchdog pause 导致链接失败的问题。
- 默认 Web Basic Auth 密码从 `esp8266` 调整为 `admin`，默认凭证统一为 `admin / admin`。
- 明确 WiFi 密码、Web Auth 密码和 Config 审计值明文输出是本项目的调试设计，不做脱敏处理。
- Web 内置导航和系统首页对应用配置的路径、标题、日志路径做更严格的 HTML 输出处理，应用路由路径限制为 `/` 开头且仅包含字母、数字、`/`、`-`、`_`、`.`。
- `Esp8266BaseConfig::flush()` 现在会聚合返回写入结果；任一 pending 写入失败时返回 `false`，并保留失败项，避免重启或 deep sleep 前静默丢失 deferred 配置。
- 修复 NTP `configTime()` 服务器名使用栈上 buffer 的生命周期隐患。
- OTA 上传成功、失败、中止和完成路径都会恢复 Watchdog 状态，避免上传结束后长期 paused。
- `clearAll()` 改为低 RAM 安全删除策略，避免遍历目录时删除当前项导致配置残留。

### 优化

- 精简项目 `AGENTS.md` 到 100 行以内，保留核心规则并将细节继续交给 `README.md` 和 `docs/`。

## 2026-05-07

### 新增

- 新增内置 `/auth` 页面：可在 Web 管理页中修改 Basic Auth 密码。页面要求 Basic Auth，校验当前密码、新密码非空、长度不超过 23、确认一致；保存成功后写入 `eb_web_pass` 并立即使用新密码。
- 新增 `Esp8266BaseWeb::setDefaultAuth(user, pass)`，用于设置业务代码默认认证值。认证优先级为编译期宏默认值、`setDefaultAuth()`、设备持久化 `eb_web_user` / `eb_web_pass`。
- 新增 Web Auth 内置入口，允许通过内置导航标签 API 改名；该低频入口在后续 System 导航重构中并入 System 页面。

### 优化

- 内置页面整体内容容器默认在浏览器中水平居中，正文和日志内容仍保持左对齐。
- 系统首页改为轻量分组展示 Network、Device、Time 信息，新增 SSID、RSSI、MAC、hostname、固件信息、库级 boot count、NTP 状态、当前时间和 Boot time。
- 首页 `Uptime` 改为人性化格式并保留秒级精度；`Boot time` 在 NTP 同步后显示到秒。
- `/logs` 页面改为单文件段展示：默认显示最新 `current-0`，顶部提供 `current-0`、`history-1`、`history-2`、`history-3` 标签切换，避免一次输出全部轮转日志导致页面过大。
- WiFi STA 首连增加 `WL_DISCONNECTED` 卡住恢复策略：默认 7s 无进展会记录 `station_connect_stuck_restarting` 并重启本轮连接，避免每次都白等 20s 连接观察窗口。
- WiFi 前 3 次快速重试间隔从 5s 调整为 2s；如果 stuck restart 后仍然卡在 `WL_DISCONNECTED`，会记录 `station_connect_stuck_retrying` 并直接进入快速重试，不再继续等满 20s。
- `wifi_retry_policy` 增加 `stuck_disconnected` 字段，便于确认当前构建的首连卡住恢复阈值。
- `file_sink_enabled` 启用日志拆成两行，避免 INFO 文件日志配置较长时出现 `buffer_size=` 这类截断字段。
- 启动会话日志拆分为多行，避免单行过长：分割线、`boot_session_start`、`boot_reason`/`boot_desc`、固件信息和 `free_heap` 分别输出。
- 启动原因字段统一为 `boot_reason`，并增加中文说明字段 `boot_desc`：`power-on`、`deep-sleep`、`soft-restart`、`wdt-reset`、`unknown` 都有固定中文解释。
- 启动会话中的 `free_heap` 改为人性化格式，例如 `39.8 KB`。

### 行为变化 / 使用建议

- 删除旧 `Esp8266BaseWeb::setAuth(user, pass)` API。业务项目应改用 `setDefaultAuth(user, pass)`，并理解它只设置默认值，不会覆盖设备上已经保存的 `eb_web_pass`。
- `clearAll()` 后会删除 `eb_web_pass`，Web Auth 恢复为 `setDefaultAuth()` 或编译期默认密码。
- 业务项目如果上电后经常看到第一轮 `station_connect_timeout elapsed=20000ms status=WL_DISCONNECTED`，升级后应观察是否改为约 7s 出现 `station_connect_stuck_restarting`，常见场景下联网时间会缩短。
- 业务项目如果解析启动会话日志，应使用 `boot_reason` 替代旧的 `reset_reason` 字段；本库不输出 ESP32 风格的 `wake_reason`，也不会输出 `undefined`。

## 2026-05-06

### 新增

- 新增 Web 首页与导航模型：`setDeviceName()`、`setHomePath()`、`setHomeMode()`、`setSystemNavMode()`、`setBuiltinLabel()`，业务项目可将 `/` 配置为业务首页，并将基础库能力降级为系统工具入口。
- 新增 `Esp8266BaseWebHomeMode`：默认系统首页、业务首页优先、融合首页。`FUSED_HOME` 下 `/` 返回 `303` 到业务首页，`/esp8266base` 保留为基础库系统首页；`APP_HOME_FIRST` 下 `/` 和 `/esp8266base` 都返回 `303` 到业务首页。
- 新增 `Esp8266BaseWebSystemNavMode`：系统入口可显示在顶部导航、底部导航或 footer 紧凑工具区。`FOOTER_COMPACT` 会把系统入口与 `Free heap` 放在同一 footer 区域，小字号、可换行，适合业务页面作为主界面。
- 新增 `addPage(path, title, handler)` 和 `addNavItem(path, title)`，业务页面可以声明导航标签，不再只能显示路径名。
- 新增必要自动化测试入口 `tools/test_all.sh`，默认执行无硬件依赖的测试：格式检查、静态一致性检查、轻量逻辑检查、根项目和全部 examples 的 `esp12f` 编译。
- 新增 `tools/check_static.sh`，用于检查 ESP8266-only 约束、`eb_*` 保留 key、示例日志等级、文档关键接口引用。
- 新增 `tools/check_logic.py`，用于检查 `formatBytes()`、文件日志缓存宏规则、WiFi 重试策略、日志轮转路径规则。

### 优化

- Config deferred 写入新增 `ESP8266BASE_CFG_DEFERRED_FLUSH_INTERVAL_MS`，默认 5000ms。`setIntDeferred()` / `setBoolDeferred()` 高频更新同一个 key 时只覆盖内存 pending 值，`handle()` 到达间隔后最多刷 1 条，降低业务计数器持续变化对 Flash 寿命的影响；`flush()` 仍会在 deep sleep、重启、OTA 成功前强制落盘。
- 根项目 `esp12f` 烟测配置的 WiFi 快速重试间隔跟随库默认值，避免 full_demo 烧录后首轮联网失败时额外等待。
- STA 连接前新增 `ESP8266BASE_WIFI_STA_SETTLE_MS`，默认 150ms，用于在切换 STA/断开旧状态后等待 ESP8266 WiFi SDK 状态稳定，降低上电后首轮连接停在 `WL_DISCONNECTED` 的概率。
- WiFi 启动时新增 `wifi_retry_policy` 日志，输出当前连接观察窗口、STA 稳定等待、快速重试间隔、快速重试次数和慢速重试间隔，便于业务项目判断是否被构建宏覆盖。
- 简化并中文化 `AGENTS.md`，将其定位为代理工作核心规范，详细说明移到 `README.md` 和 `docs/`。

### 行为变化 / 使用建议

- 业务项目日常验证基础库变更时，优先运行 `tools/test_all.sh`。该脚本不烧录、不访问串口、不要求 ESP12F 在线。
- 如果需要额外验证 `nodemcuv2` 编译环境，运行 `tools/test_all.sh --all-envs`。
- 硬件烧录、WiFi 配网、OTA、deep sleep、GPIO 按钮仍属于人工或单独硬件验收，不纳入默认自动化测试。
- 推荐业务项目在 `Esp8266Base::begin()` 前配置 `setHomePath()` / `setHomeMode()`，在 `begin()` 后用 `addPage(path, title, handler)` 注册业务首页；不要通过 CSS 隐藏基础库导航、手写 `/` 重定向或绕过 `sendHeader()` / `sendFooter()` 输出页面框架。

## 2026-08-29

### 新增

- `Esp8266BaseWiFi::macAddressHex`：输出 12 位小写十六进制 STA MAC，供业务拼设备唯一 ID。
- 默认 hostname 自动追加 MAC 后 4 位十六进制（`<前缀>-<后4位>`），保证同一固件烧到多台设备时
  默认名唯一；用户手动持久化的 hostname 仍优先。

### 修复

- Web 新增预解析堆水位闸门：`ESP8266WebServer::addHook` 在读请求行后、解析请求头前检查
  `ESP8266BASE_WEB_HEAP_GATE_FREE_BYTES`（默认 4608）与 `ESP8266BASE_WEB_HEAP_GATE_BLOCK_BYTES`
  （默认 3072），不足时直接 503 并关闭连接，避免低堆时请求头解析/响应构建引发 OOM 或
  pbuf 损坏重启。替代早前放在业务 handler 内的闸门（测量点过晚、阈值失真）。
- `/favicon.ico` 与 `/apple-touch-icon*` 免鉴权直接 204，避免浏览器每次刷新产生的无谓 401/404 开销。
- MQTT 在"本地 Web 最近 3 秒内服务过请求"时推迟新 DNS/TCP/TLS 连接（已建立连接不受影响），
  避免 TLS 握手瞬时堆峰值与 Web 响应峰值叠加。
