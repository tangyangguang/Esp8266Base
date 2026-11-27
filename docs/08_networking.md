# Esp8266Base 网络能力

> 版本：1.0.0  
> 模块：`Esp8266BaseWiFi` / `Esp8266BaseNTP` / `Esp8266BaseMDNS` / `Esp8266BaseMQTT`

---

## 一、网络模块职责

- WiFi：STA 连接、AP 配网、保存/清除凭证、持续重连。
- NTP：联网后对时，输出实际时间和 boot time 映射。
- mDNS：广播 `hostname.local` 和 `_http._tcp` 服务。
- MQTT：可选 TLS MQTT 传输、WiFi/NTP 门控、有界退避和连接诊断。

mDNS启动成功后才登记运行状态与HTTP服务；失败后由handle持续恢复，每次失败后至少等待5秒，避免每轮重试。WiFi重连仍重新启动广播，失败不能沿用旧的成功标志。

NTP 和 mDNS 不在 `begin()` 中启动，而是在 `handle()` 中检测到 WiFi STA 已连接后触发。

---

## 二、WiFi 凭证

库保留 key：

| Key | 说明 |
|---|---|
| `eb_wifi_ssid` | STA SSID |
| `eb_wifi_pass` | STA 密码 |

WiFi 密码正文始终脱敏为 `[redacted]`，日志只保留 `password_length` 和非敏感结果字段。

`Esp8266BaseWiFi::connect()` 在保存前校验凭证长度：SSID 必须为 1-32 字节，密码必须为 0-63 字节。超限会拒绝保存并输出 `connect_rejected reason=ssid_too_long` 或 `reason=password_too_long`，避免 Config 保存值与实际连接缓存发生截断不一致。
密码可以为空，用于连接开放 WiFi；内置 `/wifi` 配网页也允许空密码。

---

## 三、首次启动和 AP 配网

没有 `eb_wifi_ssid` 时设备进入 AP 配网：

```text
no_saved_wifi_credentials starting_config_ap ssid=ESP8266-Config-18E7
config_ap_started ssid=ESP8266-Config-18E7 ip=192.168.4.1 channel=6
```

默认 AP：

- SSID：`ESP8266-Config-XXXX`
- IP：`192.168.4.1`
- channel：6
- 密码：空，开放 AP

连接 AP 后访问 `http://192.168.4.1/wifi` 保存 STA 凭证。

### 运行期 WiFi 恢复键（保留凭证的临时配网门户）

设备已保存凭证但现场更换了路由器或修改了密码时，持续 STA 重试期间网页不可达。此时不需要擦除文件系统：正常运行期间**长按板载 BOOT/FLASH 键（默认 GPIO0，低电平有效）满 10 秒**，即进入与首启相同的纯 AP 配网门户：

```text
recovery_button_triggered gpio=0 hold_ms=10000 action=start_config_portal credentials=preserved
station_disconnect_backoff_after_teardown ...   # 若同轮恰有待执行 STA 动作，门户优先
recovery_portal_enter_after_teardown ... credentials=preserved
recovery_portal_started ssid=ESP8266-Config-18E7 ip=192.168.4.1 channel=6 credentials=preserved
```

语义：

- **保留已存凭证**：门户是纯 RAM 临时状态，不删除 `eb_wifi_ssid/eb_wifi_pass`、不写任何触发标记。进入门户后不做任何操作直接重启，设备照常连接原 WiFi。
- 门户内提交 `/wifi` 表单保存新凭证后，设备先在 AP 上发完 303，再在下一轮主循环经有序停网切回 STA 并连接新网络。
- 只有**正常启动后**才开始检测：按住上电或复位仍是 ROM 下载模式，不会触发；50ms 消抖防误触；一次按住只触发一次；门户中按键无效。
- 这是**人工显式物理入口**，不是“失败自动转 AP”，也不常驻 AP+STA；“有凭证连不上持续 STA 重试”的主策略不变。
- 进入门户同样走 `_teardownUpperNetwork()`：mDNS/Web 监听/UDP/TCP PCB 全部有序关闭后才切换 opmode；退出门户保存凭证时也先停网再拆 AP netif，避免活 PCB 下 netif 摘除的 use-after-free。门户期间 radio reset 请求被丢弃（AP 态硬闸门）。
- 编译期配置：`ESP8266BASE_WIFI_RECOVERY_BUTTON_ENABLED`（默认 1）、`_GPIO`（默认 0，禁止 6..11）、`_HOLD_MS`（默认 10000，范围 1000..60000）、`_DEBOUNCE_MS`（默认 50，范围 10..2000，须小于 HOLD）。
- 业务可通过 `Esp8266BaseWiFi::setRecoveryPortalCallback(cb)` 注册裸函数回调，在进入门户前一刻（已停网、未切 AP）执行本地安全动作（如强制断开继电器）；回调不得阻塞、不得做网络操作。`recoveryPortalActive()` 区分恢复键门户与首启无凭证 AP。
- 边界：OTA 上传期间触发恢复键会终止本次上传连接，OTA 走既有失败回调。

---

## 四、有凭证时的连接策略

有 `eb_wifi_ssid` 时设备进入 STA 连接：

```text
station_connecting ssid=IOTHOME password=[redacted] password_length=11 keep_config_ap=no status=WL_DISCONNECTED status_code=6
```

WiFi 密码只记录长度，正文始终输出 `[redacted]`；保存、加载与 Web 配网日志遵循同一规则。

如果连接失败，设备不会自动打开 AP，而是持续重连。这是家庭设备的自恢复策略，不是连接失败兜底缺失：家庭场景更常见的是路由器重启、故障或上游 WiFi 暂时不可用，而不是用户修改了 SSID 或密码。保持 STA 重试后，路由器恢复时设备可以无需人工干预自动回连；如果超时切到 AP，设备会退出正常 STA 恢复路径，路由器恢复后反而不能自动回到原网络。

因此本库不采用“失败若干次后自动进入 AP”或常驻 `AP+STA`。自动 AP 会增加状态、无线暴露面和恢复歧义，也不符合当前个人家庭设备的最小策略。需要修改 SSID 或密码属于显式重新配网操作，应由用户清除凭证或恢复出厂触发，不能把暂时断网误判为配置变更。

连接超时和重试会输出更完整的诊断字段：

```text
station_connect_stuck_restarting ssid=IOTHOME status=WL_DISCONNECTED status_code=7 elapsed=7000ms restart_count=1 rssi=31
station_connect_stuck_retrying ssid=IOTHOME status=WL_DISCONNECTED status_code=7 elapsed=7000ms restart_count=1 rssi=-72
station_connect_timeout ssid=IOTHOME status=WL_NO_SSID_AVAIL status_code=1 elapsed=20000ms rssi=-76
station_reconnect_scheduled attempt=1 retry_in=2s mode=fast status=WL_DISCONNECTED status_code=6 rssi=-76
station_reconnect_after_teardown total_attempts=4 state=1 status=WL_DISCONNECTED status_code=6 rssi=-78
station_stuck_restart_after_teardown total_attempts=5 status=WL_DISCONNECTED status_code=7 rssi=-78
station_disconnect_backoff_after_teardown total_attempts=6 status=WL_DISCONNECTED status_code=7 rssi=-78
web_listener_suspended_for_network_teardown
web_listener_resumed_after_network_teardown backlog=1
station_radio_reset_begin window_resets=1 failures=6 total_attempts=9 status=WL_DISCONNECTED status_code=7
station_radio_reset_complete reset_count=1 off=ok sta=ok action=reconnect
```

`status` 是 `WiFi.status()` 的可读名称，`status_code` 是原始数值。常见值包括 `WL_NO_SSID_AVAIL`、`WL_CONNECT_FAILED`、`WL_CONNECTION_LOST`、`WL_DISCONNECTED`。

重试策略：

| 阶段 | 间隔 |
|---|---|
| 前几次快速重试 | `ESP8266BASE_WIFI_RETRY_FAST`，默认 2s |
| 超过快速次数后 | `ESP8266BASE_WIFI_RETRY_SLOW`，默认 10s |

单次连接观察窗口为 `ESP8266BASE_WIFI_CONNECT_TIMEOUT`，默认 20s。每次切换到 STA 并断开旧状态后，会等待 `ESP8266BASE_WIFI_STA_SETTLE_MS`，默认 150ms，再调用 `WiFi.begin()`；这用于降低 ESP8266 上电后首轮连接停在 `WL_DISCONNECTED` 的概率。

如果连接开始后持续停在 `WL_DISCONNECTED` 且超过 `ESP8266BASE_WIFI_STUCK_DISCONNECTED_MS`，默认 7s，本库会记录 `station_connect_stuck_restarting` 并提前重启本轮 `WiFi.begin()`，避免 ESP8266 WiFi SDK 卡住时白等完整 20s。每个连接 attempt 最多做 1 次 stuck restart；如果重启后仍然卡住，会记录 `station_connect_stuck_retrying` 并进入快速重试，不再继续等满 20s。

#### 弱信号射频选项

- `ESP8266BASE_WIFI_NO_SLEEP=1`：显式 `WIFI_NONE_SLEEP`（电台常开），替代默认的 modem-sleep MIN。常供电的固定设备可借此减少弱信号下丢 beacon/deauth 与下行首包延迟，代价是 modem 常耗电增加（数十 mA 级），CPU 与 `loop()` 不受影响。
- `ESP8266BASE_WIFI_OUTPUT_POWER_X10`（默认 0=不调用、沿用 SDK 默认；1..205=请求 0.0..20.5dBm，core 内按 0.25dBm 就近量化，205 即满功率）：在 `begin()` 调一次 `WiFi.setOutputPower()`，弱信号现场可拉满上行；不改变任何缓冲或状态机。

#### 运行期重连/断开统一先有序停网

WiFi 状态机本身**绝不**在主循环里直接调用 `WiFi.disconnect()`/`WiFi.mode()`/重起 STA，而是只登记一个带类型的动作 `Esp8266BaseWiFi::StationAction`：

| 动作 | 触发 | 物理执行（停网后） |
|---|---|---|
| `REATTACH` | **已连接后被动掉线的第一次重连** | 轻量：仅清已接受的数据 socket（UDP/TCP），保留 STA netif 与 Web :80 监听，只 `WiFi.begin()` 重发关联，不 disconnect/切 opmode |
| `RECONNECT` | CONNECTING 退避到期、Web 运行期更换凭证 | 完整停网后用缓存/新凭证重起 STA |
| `STUCK_RESTART` | 单 attempt 首次卡死 7s | 完整停网后重起 STA，并保留 `_stuckRestarted=true` |
| `DISCONNECT_BACKOFF` | 第二次卡死、20s 超时 | 完整停网断开关联后走 fast/slow + radio reset 阶梯退避 |
| `ENTER_RECOVERY_PORTAL` | 恢复键长按 10s（人工，优先级最高，可抢占同轮其他动作） | 业务门户回调（如断开执行器）→开纯 AP 门户，凭证保留 |
| `EXIT_PORTAL` | 门户 `/wifi` 保存新凭证 | `softAPdisconnect(true)` 后用新凭证重起 STA |

`Esp8266Base` 主类在主循环 WiFi 段之后、NTP/mDNS/Web/MQTT 段之前消费该动作，按动作分两种停网强度：

- **`REATTACH`（轻量）**：只调用 `_teardownDataConnections()`（`WiFiUDP::stopAll()` + `WiFiClient::stopAll()`，关不到 WiFiServer 监听 PCB），随后 `executeStationAction()` 仅以缓存凭证 `WiFi.begin()` 重发关联；**不** disconnect、**不**切 opmode、**不** suspend/resume Web 监听。已在 Arduino core 3.1.2 核实：该路径下 `enableSTA(true)` 因已在 STA 态立即返回、同配置仅 `wifi_station_connect()`，不会 `wifi_station_disconnect`，故不触发 `netif_remove`，弱信号抖动期间局域网 Web :80 持续可 accept。该安全性依赖此 core 行为。
- **其余动作（完整）**：先按 mDNS→Web 监听→全部 UDP→全部 TCP 的顺序关闭上层 PCB（`_teardownUpperNetwork()`），再由 friend-only 的 `executeStationAction()` 做唯一物理执行，随后恢复 Web :80 监听。

`REATTACH` 后状态进入 CONNECTING 并重置本 attempt 计时；若 7s 卡死或 20s 超时仍无进展，下面的 `STUCK_RESTART`/`DISCONNECT_BACKOFF` 升级链照常触发完整有序停网与 radio reset，因此轻量路径不会短路 SDK station 软卡死的自愈。

之所以连普通 `WiFi.disconnect()` 都必须先停 socket：设备崩溃栈（弱网 RSSI≈-78dBm，异常 28 LoadStoreError）实测为 `wifi_station_disconnect→eagle_lwip_if_free→netif_remove→netif_set_down`，即弱网不一致状态下仅断开关联也可能让 SDK 摘除并释放 STA netif；若 MQTT/TLS、Web 的 PCB 仍存活就会 use-after-free，堆损坏还会表现为数秒主循环卡死并触发看门狗安全断开。boot 首连（`begin()` 时尚无上层 socket）与首启无凭证 AP 不走该分层；**门户内保存凭证（`EXIT_PORTAL`）刻意改为延迟到下一轮主循环走该分层**：`/wifi` POST 先在仍存活的 AP 上发完 303，再由主类停掉包括本次 HTTP 连接在内的 PCB 后拆 AP netif，不在 handler 内带着活 PCB 切换 opmode。物理执行日志分别为 `station_reattach_listener_preserved`、`station_reconnect_after_teardown`、`station_stuck_restart_after_teardown`、`station_disconnect_backoff_after_teardown`、`recovery_portal_enter_after_teardown`、`recovery_portal_exit_after_teardown`。AP 配网态（首启与恢复门户）下 radio reset 请求一律丢弃（`station_radio_reset_request_discarded reason=ap_config_active`），防止电台重置拆掉门户。

普通连接 attempt 连续失败达到 `RADIO_RESET_FAILURE_THRESHOLD`（默认 6）时，WiFi 层在重试调度 `_scheduleRetry()` 内每次失败都重新评估资格，满足才**请求**一次 radio reset（`requestRadioReset()`）；不满足则走与普通慢重试完全相同的布臂，绝不提前 return（否则会退化成无间隔重关联）。由 `Esp8266Base` 主类在同一主循环上下文先**按序**关闭上层网络——mDNS 自持 `UdpContext`（`Esp8266BaseMDNS::stop()`→`MDNS.end()`，它不在 `WiFiUDP::stopAll()` 链表里）、Web :80 监听、其余全部 UDP/TCP PCB——再执行唯一物理恢复：断开 STA、`WIFI_OFF`、等待 `RADIO_RESET_SETTLE_MS`（默认 100ms）、恢复 `WIFI_STA` 并重新 `WiFi.begin()`。先停 socket 是为了避免活跃 PCB 在 `WIFI_OFF→netif_remove` 时触发 use-after-free 崩溃（边界：Core 的 netif 状态回调不会因 `MDNS.end()` 注销，WIFI_OFF 仍可能 queue 一次内部 mDNS restart，且已 accept 未读的 backlog TCP 无公开 API 可丢弃，这两类残留面靠真机长稳证据兜底）。

radio reset 是针对“ESP8266 SDK station 软卡死、不再重连”这一本地故障的**低频最后手段**，不是常规重试，节奏由纯核 `Esp8266BaseLinkRecoveryCore::RadioResetGate` 决定：

- **本 boot 首次**：连续 6 败即触发（约 2 分钟），保留历史确证的快速自愈；
- **其后绝对冷却**：距上次 reset 不足 `RADIO_RESET_MIN_INTERVAL_MS`（默认 10min）时，即使失败满 6 次也只做普通 10s 慢重试；冷却一到，下一次失败立即触发，不必再攒满 6 次；
- **每失联窗口预算**：`RADIO_RESET_WINDOW_BUDGET`（默认 3）次，之后本窗口不再冷拆电台，只靠 SDK + 10s 慢重试；任意一次成功关联清零窗口预算与连续失败计数，但**不清绝对冷却**（偶发 flap 不会解除“≤1 次/10min”安全带）。

因此错密码/路由器长期关机/持续弱信号下，reset 只出现在约失联后 **2min / 12min / 22min** 共 3 次然后停止，而不是过去的约每 2 分钟一次（冷关联在 -80dBm 下可能拖死自己）。radio reset 不重启 MCU、不清除 Config、不进入 AP；已有业务仍按本地状态机运行。

**分层原则（设备只负责“设备↔路由器”这一段）**：WiFi radio reset 只由本地链路证据触发（CONNECTING 连续失败），且不区分断连 reason——弱信号也会伪装成鉴权/握手失败，硬分类脆弱。MQTT/TLS/DNS 等**云端传输失败不拆电台**——STA 可能本地关联正常、只是路由器 WAN 或 broker 不可达，冷拆电台只会砸掉可用的局域网并在弱信号下冷重连极慢；云端失败只在 MQTT 层退避重连。

**本地链路长期失联的受控 MCU 重启阶梯**：纯核 `LinkRestartLadder` 按 STA 本地状态（不看云端）维护失联窗口——连续 `!isConnected()`（非 AP 配网态）达到 `LINK_RESTART_AFTER_MS`（默认 30min）且窗口内本地 radio reset 增量达到 `LINK_RESTART_MIN_RADIO_RESETS`（默认 2），才通过 Watchdog 申请一次受 guard/冷却/预算约束的 `NETWORK_UNRECOVERABLE` 重启，拒绝后按 `LINK_RESTART_RETRY_MS`（默认 60s）低率重试。在上述冷却节奏下，第 2 次 radio reset 约在失联 12min 完成，故首次有效 MCU 重启约在失联 30min；重启后因 RTC marker，第二次网络重启最早在新 boot 60min，连续链 2 次后封死。WiFi 关联正常但外网断时不 arm；注册了 restart guard 的业务（如运行中的继电器）会拒绝该重启，停机后 60s 内补发。另：Watchdog 连续重启链除云端 `setApplicationReady()` 外，也可由**本地 STA 连续健康 30min**（`setLocalLinkHealthy()`）清零，避免纯外网长期不通吃光后续 `LOOP_STALL` 合法重启预算；24h 可信窗口预算不受此影响。

`/health` 的 `wifiSsid` / `wifiRssi` 表示当前 STA WiFi 名称和 RSSI(dBm)，`wifiAttempt` 和 `wifiRadioReset` 分别表示本次启动累计 `WiFi.begin()` 次数和 radio reset 次数，可在恢复后确认信号环境及是否走过升级恢复路径。该接口无需认证，因此 SSID 对同一局域网可见。

---

## 五、什么时候重新进入 AP

当前策略：已有凭证但连接不上时不自动进入 AP，并持续保留原凭证等待路由器恢复。维护和业务项目评审不应把这一行为列为缺陷，除非对应产品已经明确改变网络恢复策略。

需要重新配网时：

- **运行期长按 GPIO0 满 10 秒（默认）**：保留全部已存配置，临时进入配网门户，保存新凭证即切回 STA；不保存直接重启仍连原 WiFi。适用于现场换路由器/改密码，是推荐的自救入口。
- 调用 `Esp8266BaseWiFi::clearCredentials()` 后重启（仅清除 WiFi 凭证）。
- 或调用 `Esp8266BaseConfig::clearAll()` 恢复出厂并重启（清除全部 `/cfg_*`）。

full_demo 不再自定义按键行为；GPIO0 长按 10 秒恢复门户由库直接提供。

---

## 六、联网后的 Web 访问

STA 连接成功后日志示例：

```text
station_connected ip=192.168.2.114 gateway=192.168.2.1 dns=192.168.2.1 rssi=-70
```

可以通过：

```text
http://<ip>/
http://<hostname>.local/
```

访问 Web 管理页面。hostname 由基础库启动期统一解析：合法持久化配置 `eb_hostname` 优先，其次使用编译期宏 `ESP8266BASE_DEFAULT_HOSTNAME`，兜底为 `esp8266base`。hostname 必须为 1-32 位小写字母、数字或短横线，不能以短横线开头或结尾，不允许 `.` 或 `.local`。System 页面和 `/api/system/hostname` 可以保存新的 `eb_hostname`，重启后对 mDNS、Web 标题和设备发现生效。

---

## 七、mDNS

mDNS 在 WiFi STA 连接后启动：

```text
mdns_started host=esp8266base-full.local service=http tcp_port=80
```

注意：

- mDNS 依赖局域网和客户端系统支持。
- 路由器隔离、手机热点、部分企业网络可能阻止 mDNS。
- mDNS 失败时仍可用 IP 访问。

---

## 八、NTP（可信双源对时）

设备**不启动 lwIP 系统 SNTP**（不调用 `configTime`/`sntp_init`），并显式 `sntp_servermode_dhcp(0)` 拒绝现场路由器经 DHCP option 42 下发的时间源；自研硬化 UDP 客户端是唯一设钟权威。WiFi STA 每次连接后触发：

```text
ntp_client_started timezone=UTC-8 sources=2 set_clock=dual_source_consensus dhcp_ntp=off trusted=no
ntp_request server=ntp.aliyun.com ip=203.107.1.1 index=0 mode=acquire
ntp_request server=ntp.tencent.com ip=120.132.0.9 index=1 mode=acquire
ntp_trusted source_mask=3 agree=250ms
time_synchronized actual_time=2026-10-27 14:32:10 uptime_ms=5846 boot_time=2026-10-27 14:32:04
log_timestamp_mode=absolute_datetime
```

`time_synchronized` 给出实际时间、启动毫秒和推算的本次启动时间，用于把对时前的 `millis()` 日志换算为实际日期时间。

**设钟门（fail-closed）**：从编译指定的来源中，必须有两个合格来源一致才采信——解析到不同 IPv4、各自 RTT ≤ 500ms、时间值落在 2023..2035 合理年份窗、按本地单调钟归一到同一接收时刻后差值在一致窗 `(RTTa+RTTb)/4 + 100ms`（下限 250ms）内。默认两源；终端可明确配置第三个独立来源。前两源一致立即结束，首对未成立时检查第三源与同轮可用样本。没有合格组合才按 2s→60s 有界退避重新采集，期间 `isSynced()` 为 false、MQTT/TLS 不放行；本地定时与 15 分钟安全上限不依赖墙钟，继续工作。每个源只接受当前等待服务器的响应，校验来源 IP、端口 123、server mode、stratum 和 leap indicator；无关 UDP 包记录 `ntp_packet_rejected` 并丢弃。有效响应解析 receive/transmit 的秒与 32 位小数，结合本地单调 RTT 和服务端处理时间估算单程延迟。

**有界同步 DNS 与冷启动重试**：域名解析统一走 3s 上界的 `hostByName(name,ip,3000)`（`NTP_DNS_TIMEOUT_MS`）。每轮主循环至多发起一次解析，单轮 NTP 段在看门狗 8s 记账内。双源模式的冷启动对单源传输失败或高 RTT 保留一次同名重试。三源模式每轮每个候选最多请求一次，传输失败后在下一轮主循环推进。第三源可用 `ESP8266BASE_NTP_SERVER_3_MIN_INTERVAL_MS` 限制请求频率，WiFi 重连保留此间隔。未同步时，`/health` 公开最近失败类型 `ntpLastFailure` 和源序号 `ntpFailureSource`（1～3，整轮失败为 0）。已同步时，`ntpTrustedSourceMask` 的低三位分别对应设钟所用的来源。

**设钟一次 + 运行只校验**：墙钟每次启动至多设置一次，且在首次 MQTT/TLS 放行前。设钟后每 `ESP8266BASE_NTP_SYNC_INTERVAL`（默认 3600s）按相同规则做一次双源校验，复用已解析的 IP；网络类校验失败后如 WiFi 重连，按原域名刷新 DNS。双源一致但与本地墙钟偏差超过 2s 时只记录 `ntp_time_suspect clock_delta_ms=... (clock left unchanged)`，**绝不回拨或前拨墙钟**（回拨会永久冻结命令账本），也不自动重启。WiFi 断开 `reset()` 释放 UDP 但不清已可信闘锁；重连后不重新设钟，墙钟继续走，MQTT 不因重连等待对时。

`ntp_trusted` 后可读取两源平均 RTT 与保守一致窗（`hasMeasuredUncertainty()`/`lastSyncRttMs()`/`estimatedUncertaintyMs()`）；该估计受链路不对称影响，不是硬实时误差保证。明文 NTP 的 nonce 主要防离线伪造；不同 IP + RTT 门 + 年份窗是纵深防护，不宣称抵御完全受控链路上的时间篡改。

---

## 九、MQTT_TERMINAL 网络生命周期

`ESP8266BASE_PROFILE_MQTT_TERMINAL=1` 要求 Web、OTA、NTP、Watchdog 和 MQTT 同时启用。MQTT 只在 STA 已连接且 NTP 已获双源可信时间后尝试 DNS/TCP/TLS/MQTT 建连；WiFi 掉线释放连接但不清 NTP 可信闘锁，恢复后重连不必再等对时。

**弱信号建连稳定门（默认 `ESP8266BASE_MQTT_LINK_STABLE_MS=5000`）**：除上述门控外，要求 STA 拿到 IP 后至少稳定 5s 才发起昂贵的同步 TLS 建连。弱信号下关联常每几十秒抖动一次，刚关联就做秒级握手会长时间饿死本地 Web；稳定门滤掉大量“秒断”抖动，已建立连接不受影响。拿不到稳定窗口时停留在 backoff 空比较，不发起阻塞调用。

**有界 DNS 预热（`ESP8266BASE_MQTT_DNS_TIMEOUT_MS=3000`）**：建连前先以 3s 上界预解析 broker，命中 lwIP DNS 缓存时立即返回，随后 BearSSL 按主机名建连（仍带 SNI 与证书主机名校验）内部解析不再重复阻塞；3s 内未解析出则按可恢复云端失败走 2s→60s 退避（不拆电台、不忙循环），弱信号/外网丢包时不卡满 core 默认的 10s。

配置由业务在 `Esp8266Base::begin()` 前提供：host/clientId/username/password/LWT topic 复制到固定缓冲；trust anchor `BearSSL::X509List` 和可选 LWT payload 由业务持有且生命周期必须覆盖 MQTT。来源可以是业务私有构建配置或 Config，但仓库示例只含 `.invalid` host、占位 clientId 和公开根证书，不含真实凭据。基础库不新增 broker 配置持久化 key，也不在 `/health` 输出 host、clientId、用户名、密码或证书。

新建TLS前仍保留Web活动后3秒错峰，并检查握手同时分配的工作集：按当前Core的SSL/X509结构、4096/1024缓冲与协议/分配开销计算总heap需求；连续块只按最大单项分配加余量计算，不能要求所有独立分配位于一个块。当前Core需heap≥16384B、最大块≥7168B；不足时BACKOFF并5秒后复查，不计连接尝试或恢复失败，不影响已建立连接。该保护针对Core `make_shared`可能在空指针检查前因OOM直接abort的问题，不降低证书校验或缓冲；仍须实机验证工作负载。

断线重试为 2s、4s、8s、16s、32s、60s，之后保持 60s。日志包含 `connect_attempt`、`connected`、`disconnected reason=`、`reconnect_scheduled` 以及 free heap/max block。TCP_DISCONNECTED 时若 BearSSL 存在错误，还会输出真实 `tls_code/tls_detail`；无 TLS 错误时不伪造。`lastTlsErrorCode()`/`lastTlsErrorText()` 提供只读诊断，`/health` 只含 code；新连接前清除旧值。

当配置 `cleanSession=true`，断线完成后会在业务断线回调前清空两个固定出站槽，避免旧 QoS 证据跨到新连接周期；实际清除时记录 `session_queue_discarded`。`cleanSession=false` 只保留未确认 QoS1 PUBLISH，并在重连后置 DUP 重发；SUBSCRIBE 和 QoS0 不跨连接。

SUBACK return code `0x80` 会记录 `suback_rejected`，业务回调收到固定 `uint8_t` code 数组；publish acknowledgement 回调在 QoS1 PUBACK 后触发。`CAPACITY_EXHAUSTED`、`PACKET_TOO_LARGE`、`MAX_RETRIES`、`PROTOCOL_ERROR` 会记录并交给业务。自动测试覆盖固定队列、匹配 ACK、边界和 wrap-safe 时间比较，但不等于真实 broker ACL、SUBACK/PUBACK 或 TLS 握手验证。

如果业务要求订阅确认后才算 ready，应在 SUBACK 不匹配、拒绝或其他应用握手失败时调用 `requestReconnect(true)`，成功完成订阅和初始证据后调用 `markConnectionReady()`。只有 application-ready 才清除连续恢复计数；CONNACK 本身不能证明业务链路可用。连续握手失败保持 2s→60s 有界指数退避。ready 后退避恢复初始值，之后普通断线从 2s 开始。异步 disconnect callback 与 `handle()` fallback 通过 `BACKOFF` 状态避免重复 schedule。

DNS/TCP/TLS I/O、CONNACK server-unavailable 和应用 readiness 等可恢复失败只在 MQTT 层按 2s→60s 退避重连并累计进恢复窗口（用于 `markConnectionReady()` 生成的 `recoveryReport()` 诊断），**不再请求 WiFi radio reset，也不直接升级 MCU 重启**。本地链路 radio reset 与长期失联受控重启改由上一节的 WiFi 状态机和 `Esp8266Base` 本地阶梯负责。协议、标识、凭据、ACL 和证书指纹等永久错误同样不触发任何恢复重启。

执行器运行期间可调用 `setConnectAttemptsEnabled(false)`，只暂停后续 DNS/TCP/TLS 新建连接；已经建立的 MQTT 会话仍保持并继续收发。运行结束恢复为 `true` 后沿既有退避时间继续。这个门禁用于避免同步建连阻塞本地截止，不修改 MQTT 协议、身份或 ACL。

需要关闭 MQTT 或在 OTA 成功重启前正常下线时，业务调用 `beginShutdown(topic, payload)` 提供最终 availability。基础库复制到固定槽，使用 retained QoS1，并只接受对应 packetId 的 PUBACK；随后写入正常 MQTT DISCONNECT、flush 并释放 TLS，保持暂停且不自动重连。不匹配 PUBACK、入队失败、连接丢失、PUBACK 超时和 DISCONNECT 写失败均有独立结果。只有显式 `resumeAfterShutdown()` 恢复连接许可。

使用库内固定内存的 MQTT 3.1.1 同步安全传输，不依赖 `espMqttClient` 或异步 TCP。两个出站槽按优先级和 FIFO 选择，单个 QoS1 在途；默认 topic 128B、出站 payload 512B、RX分块64B、入站 payload 768B。出站 payload 可按业务封闭协议配置为 64～768B；超过 512B 时固定槽位拆成 512B head 与最多 256B tail 并顺序发送，仍不构造动态 packet或大于 512B 的单个静态数组。容量不足明确拒绝。BearSSL 显式为 4096/1024，证书校验不降低。ESP8266 底层 DNS/TCP/TLS connect 单次尝试仍可能阻塞到连接超时；外围门禁（执行器开关、Web 活跃错峰、弱信号稳定门）、有界 DNS（MQTT/NTP 均 3s 上界）与有界退避避免执行器运行期新建连接、弱信号反复握手和失败忙循环。

---

## 十、常见排查

| 现象 | 重点日志 |
|---|---|
| 进入 AP | `no_saved_wifi_credentials` |
| 有凭证但没连上 | `station_connect_stuck_restarting`、`station_connect_stuck_retrying`、`station_connect_timeout`、`station_reconnect_scheduled` |
| 密码错误 | `WL_CONNECT_FAILED`、路由器认证日志；设备日志不输出密码正文 |
| mDNS 访问慢 | `mdns_started`、改用 IP 验证 |
| NTP 不可信/不上云 | `ntp_trust_pending`、`ntp_acquire_rejected reason=sources_untrusted`、双源是否一致/同源、DHCP option42、UDP 123 |

更多排查见 `docs/10_troubleshooting.md`。

## 主动对时和网络写入边界

主动 UDP 路径为每个源发送 8 字节随机请求标识作为 transmit timestamp，并要求响应的 originate timestamp 原样匹配；同时检查来源 IP/端口、NTP 版本 3、mode、leap 和 stratum。请求超时（3s）先于收包判断，旧响应、错误响应或持续无关流量不能延长本次等待，RTT 也排除 DNS。设钟必须两个不同 IP 源在 RTT 门内、合理年份、同刻归一后一致（见第八节）；设钟成功后关闭主动 UDP socket，之后运行期周期校验复用缓存 IP、只比对不改钟。NTP 秒字段按 1970..2104 范围展开，正确处理 2036 回绕。依据 [RFC 4330 的时间格式与客户端检查](https://www.rfc-editor.org/rfc/rfc4330.html#section-5)。请求匹配不是身份认证，仍不宣称普通 NTP 能抵御链路上的时间篡改。

`isSynced()` 是本次启动获可信时间的一次性闘锁，WiFi 重连不清回 false；`timestamp()` 仅在已可信时返回当前 Unix 时间戳，否则返回 0。运行期发现墙钟与双源时间显著不符只置可疑标志并留证，不改钟、不回退已同步状态。`formatTo()` 缓冲不足返回 false。

MQTT 写入的现有超时预算覆盖持续部分进展，零写和部分写都让出调度；不会通过频繁小写入无限延长本次发送。Web `sendChunk` / `sendContent_P` 补齐部分写入，用 30 秒总预算限制每次 API 调用（内置页面的 SDK 单次 write 仍保留 1500ms timeout），失败关闭连接以防后续正文拼接成残缺响应。PROGMEM 字符串各分块共用本次调用的预算；这不是整个 HTTP 请求的硬上限，也不能抢占 SDK 内部的一次阻塞 write。TLS 缓冲仍为 4096/1024，固定 outbox 和恢复策略不变。

每次实际连接尝试前可以注册LWT准备回调，WiFi/可信时间/退避/Web活动门控通过后执行；拒绝不发起TLS或累积radio失败，按原退避重试。平台每次连接身份应在上层此时生成，不能依赖断连回调猜测失败重试。具体生命周期见API参考。
