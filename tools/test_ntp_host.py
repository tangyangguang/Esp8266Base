#!/usr/bin/env python3
"""Run the production NTP driver against a controlled clock and UDP socket."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HEADERS = {
    "Arduino.h": """#pragma once
#include <cstdint>
#include <cstring>
#include <sys/time.h>
#define PROGMEM
#define PSTR(s) s
#define pgm_read_ptr(p) (*(p))
#define pgm_read_byte(p) (*(p))
#define strncpy_P std::strncpy
using PGM_P = const char*;
uint32_t millis();
int fakeSetTime(const timeval*, const void*);
#define settimeofday fakeSetTime
""",
    "osapi.h": "unsigned int os_random();",
    "sntp.h": "inline void sntp_servermode_dhcp(int) {}",
    "ESP8266WiFi.h": """#pragma once
#include <Arduino.h>
#include <string>
struct IPAddress {
    uint32_t address = 0;
    operator uint32_t() const { return address; }
    bool isSet() const { return address != 0; }
    std::string toString() const { return std::to_string(address); }
};
struct FakeWiFi {
    int hostByName(const char*, IPAddress&, uint32_t);
};
extern FakeWiFi WiFi;
""",
    "WiFiUdp.h": """#pragma once
#include <ESP8266WiFi.h>
struct WiFiUDP {
    bool begin(uint16_t);
    void stop();
    bool beginPacket(IPAddress, uint16_t);
    size_t write(const uint8_t*, size_t);
    bool endPacket();
    int parsePacket();
    IPAddress remoteIP();
    uint16_t remotePort();
    int read(uint8_t*, size_t);
};
""",
}

CASE = r"""
#include "Esp8266BaseNTP.h"
#include "Esp8266BaseLog.h"
#include <WiFiUdp.h>
#include <cassert>

using Ntp = Esp8266BaseNTP;
constexpr uint32_t epoch = 1767225600;
uint32_t now, tick;
unsigned sent[3], lookups[3], clockWrites, randomCounter, failSecondDns;
timeval wallClock{};
IPAddress peer;
bool open, received;
uint8_t tx[48], rx[48], lastNonce[8];
FakeWiFi WiFi;

uint32_t millis() { const auto current = now; now += tick; return current; }
extern "C" unsigned int os_random() { return ++randomCounter; }
int fakeSetTime(const timeval* value, const void*) {
    wallClock = *value;
    ++clockWrites;
    return 0;
}
void Esp8266BaseLog::setTimeProvider(Esp8266BaseTimeProviderFn) {}
void Esp8266BaseLog::log_P(uint8_t, const char*, PGM_P, ...) {}
int FakeWiFi::hostByName(const char* name, IPAddress& ip, uint32_t timeout) {
    assert(timeout == 3000);
    const uint32_t source = strstr(name, "aliyun") ? 1 : 2;
    assert(strcmp(name, source == 1 ? "ntp.aliyun.com" : "ntp.tencent.com") == 0);
    ++lookups[source];
    if (source == 2 && failSecondDns) { --failSecondDns; return 0; }
    ip = IPAddress{source};
    return 1;
}
bool WiFiUDP::begin(uint16_t port) { assert(port == 2390 && !open); return open = true; }
void WiFiUDP::stop() { open = received = false; }
bool WiFiUDP::beginPacket(IPAddress address, uint16_t port) {
    assert(open && port == 123);
    peer = address;
    return true;
}
size_t WiFiUDP::write(const uint8_t* data, size_t size) {
    assert(size == sizeof(tx));
    memcpy(tx, data, size);
    return size;
}
bool WiFiUDP::endPacket() { ++sent[peer.address]; return true; }
int WiFiUDP::parsePacket() { return received ? sizeof(rx) : 0; }
IPAddress WiFiUDP::remoteIP() { return peer; }
uint16_t WiFiUDP::remotePort() { return 123; }
int WiFiUDP::read(uint8_t* data, size_t size) {
    memcpy(data, rx, size);
    received = false;
    return size;
}

void pollAt(uint32_t ms) { now = ms; Ntp::handle(); }
void respond(bool oldNonce = false, uint8_t version = 3) {
    memset(rx, 0, sizeof(rx));
    rx[0] = (version << 3) | 4;
    rx[1] = 2;
    memcpy(rx + 24, oldNonce ? lastNonce : tx + 40, 8);
    const uint32_t seconds = epoch + now / 1000 + 2208988800U;
    const uint32_t fraction = (uint64_t(now % 1000) << 32) / 1000;
    for (unsigned byte = 0; byte < 4; ++byte) {
        rx[40 + byte] = seconds >> (24 - 8 * byte);
        rx[44 + byte] = fraction >> (24 - 8 * byte);
    }
    received = true;
    Ntp::handle();
}
void checkClock() {
    assert(Ntp::isSynced() && clockWrites == 1 && !open);
    assert(wallClock.tv_sec == epoch + now / 1000);
    assert(Ntp::hasMeasuredUncertainty());
    Ntp::reset();
    Ntp::begin();
    assert(Ntp::isSynced() && clockWrites == 1);
}
int main(int argc, char** argv) {
    assert(argc == 2);
    const char* scenario = argv[1];
    failSecondDns = strcmp(scenario, "dns") == 0;
    Ntp::begin();
    pollAt(1000);
    assert(sent[1] == 1 && sent[2] == 0);
    now = 1100;
    respond();
    assert(!Ntp::isSynced());

    if (strcmp(scenario, "clock") == 0) {
        now = 1170;
        tick = 1;   // handle() begins one millisecond before sample capture.
        respond();
        checkClock();
        return 0;
    }
    if (strcmp(scenario, "missing") == 0) {
        pollAt(4100);
        assert(!open && !Ntp::isSynced());
        assert(strcmp(Ntp::lastFailure(), "response_timeout") == 0);
        assert(Ntp::lastFailureSource() == 2);
        pollAt(5099);
        assert(sent[2] == 1);
        pollAt(6100);
        assert(sent[1] == 1 && sent[2] == 2);
        pollAt(9100);
        assert(!open && !Ntp::isSynced() && clockWrites == 0);
        pollAt(11100);
        assert(sent[1] == 2 && sent[2] == 2);
        return 0;
    }
    if (strcmp(scenario, "pause") == 0) {
        pollAt(4100);
        Ntp::setActivityActive(true);
        pollAt(8000);
        assert(sent[1] == 1 && sent[2] == 1 && !open);
        Ntp::setActivityActive(false);
        pollAt(9000);
        assert(sent[1] == 2 && sent[2] == 1);
        return 0;
    }
    if (strcmp(scenario, "dns") == 0) {
        assert(lookups[2] == 1 && sent[2] == 0 && !open);
        pollAt(2100);
        assert(lookups[2] == 2 && sent[1] == 1 && sent[2] == 1);
        now = 2200;
        respond();
        checkClock();
        return 0;
    }
    if (strcmp(scenario, "slow") == 0) {
        now = 1601; // The second source's first reply is above the RTT gate.
        respond();
        assert(!open && !Ntp::isSynced());
        pollAt(2601);
        assert(sent[1] == 1 && sent[2] == 2);
        now = 2701;
        respond();
        checkClock();
        return 0;
    }
    if (strcmp(scenario, "reply_version") == 0) {
        now = 1200;
        respond(false, 4);
        assert(!Ntp::isSynced());
        pollAt(4100);
        assert(strcmp(Ntp::lastFailure(), "reply_version") == 0);
        assert(Ntp::lastFailureSource() == 2);
        return 0;
    }

    memcpy(lastNonce, tx + 40, sizeof(lastNonce));
    pollAt(4100);
    assert(!open && clockWrites == 0);
    pollAt(5100);
    assert(sent[1] == 1 && sent[2] == 2);
    assert(memcmp(lastNonce, tx + 40, sizeof(lastNonce)) != 0);
    now = 5190;
    respond(true); // A late reply for the old nonce cannot establish trust.
    assert(!Ntp::isSynced());
    now = 5200;
    respond();
    checkClock();
    if (strcmp(scenario, "verify") == 0) {
        pollAt(6200);  // Verify after the reconnect in checkClock().
        now = 6300;
        respond();
        assert(lookups[2] == 2 && sent[2] == 3);
        pollAt(9300);  // VERIFY fails without fast retries.
        assert(Ntp::isSynced() && clockWrites == 1 && !open);
        Ntp::reset();
        Ntp::begin();
        pollAt(10300);
        now = 10400;
        respond();
        assert(lookups[2] == 3 && sent[2] == 4);
        assert(Ntp::isSynced() && clockWrites == 1);
    }
}
"""

with tempfile.TemporaryDirectory() as work:
    directory = Path(work)
    for name, source in HEADERS.items():
        (directory / name).write_text(source)
    case = directory / "case.cpp"
    case.write_text(CASE)
    binary = directory / "ntp_host"
    driver = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "src/Esp8266BaseNTP.cpp"
    subprocess.run(
        ["c++", "-std=c++17", "-DESP8266BASE_USE_NTP=1", "-DESP8266BASE_USE_WATCHDOG=0",
         "-I", work, "-I", str(driver.parent), "-I", str(ROOT / "src"),
         str(driver), str(case), "-o", str(binary)],
        check=True,
    )
    scenarios = sys.argv[2:] or (
        "loss", "dns", "clock", "missing", "pause", "slow", "verify", "reply_version",
    )
    for scenario in scenarios:
        subprocess.run([str(binary), scenario], check=True)
    print("NTP driver passed:", ", ".join(scenarios))
