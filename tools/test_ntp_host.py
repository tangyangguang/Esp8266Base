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
unsigned sent[4], lookups[4], clockWrites, randomCounter, failSecondDns;
unsigned verificationLogs;
bool duplicatePrimary;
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
void Esp8266BaseLog::log_P(uint8_t, const char*, PGM_P format, ...) {
    if (strstr(format, "ntp_time_verified") || strstr(format, "ntp_time_suspect"))
        ++verificationLogs;
}
int FakeWiFi::hostByName(const char* name, IPAddress& ip, uint32_t timeout) {
    assert(timeout == 3000);
    const uint32_t source = strcmp(name, ESP8266BASE_NTP_SERVER_1) == 0 ? 1
        : strcmp(name, ESP8266BASE_NTP_SERVER_2) == 0 ? 2 : 3;
    if (source == 3) assert(strcmp(name, ESP8266BASE_NTP_SERVER_3) == 0);
    ++lookups[source];
    if (source == 2 && failSecondDns) { --failSecondDns; return 0; }
    ip = IPAddress{duplicatePrimary && source == 2 ? 1 : source};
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
void respond(bool oldNonce = false, uint8_t version = 3, uint32_t offsetSeconds = 0) {
    assert(open);
    memset(rx, 0, sizeof(rx));
    rx[0] = (version << 3) | 4;
    rx[1] = 2;
    memcpy(rx + 24, oldNonce ? lastNonce : tx + 40, 8);
    const uint32_t seconds = epoch + now / 1000 + offsetSeconds + 2208988800U;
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

void testThreeSources(const char* scenario) {
    duplicatePrimary = strcmp(scenario, "three_duplicate") == 0;
    Ntp::begin();
    pollAt(1000);
    assert(sent[1] == 1 && !Ntp::isSynced());

    if (strcmp(scenario, "three_fail1") == 0 || strcmp(scenario, "three_single") == 0) {
        pollAt(4000);
        assert(!open && sent[2] == 0 && Ntp::lastFailureSource() == 1);
        pollAt(4001);
        assert(sent[2] == 1);
        if (strcmp(scenario, "three_single") == 0) {
            pollAt(7001);
            pollAt(7002);
            assert(sent[3] == 1);
            now = 7100;
            respond();
            assert(!Ntp::isSynced() && clockWrites == 0 && !open);
            Ntp::reset();
            Ntp::begin();
            pollAt(8100);
            now = 8200;
            respond();
            pollAt(11200);
            pollAt(11201);
            assert(sent[3] == 1 && !open && !Ntp::isSynced());
            now = 207000;
            Ntp::reset();
            Ntp::begin();
            pollAt(208000);
            now = 208100;
            respond();
            pollAt(211100);
            pollAt(211101);
            assert(sent[3] == 2 && !Ntp::isSynced());
            now = 211200;
            respond();
            assert(Ntp::trustedSourceMask() == 5);
            checkClock();
            return;
        }
        now = 4100;
        respond();
        assert(sent[3] == 1);
        now = 4200;
        respond();
        assert(Ntp::trustedSourceMask() == 6);
        checkClock();
        // Runtime verification can skip the failed first source as well.
        pollAt(205000);
        pollAt(208000);
        pollAt(208001);
        const unsigned runtimeLookups = lookups[2];
        now = 208100;
        respond();
        assert(sent[3] == 2 && open);
        now = 208200;
        respond();
        assert(Ntp::isSynced() && clockWrites == 1 && !open && verificationLogs == 1);
        assert(lookups[2] == runtimeLookups);
        return;
    }

    now = 1100;
    respond();
    assert(lookups[2] == 1);
    if (strcmp(scenario, "three_fail2") == 0) {
        pollAt(4100);
        assert(Ntp::lastFailureSource() == 2 && sent[3] == 0 && !open);
        pollAt(4101);
        now = 4200;
    } else if (strcmp(scenario, "three_pause") == 0) {
        pollAt(4100);
        Ntp::setActivityActive(true);
        pollAt(4600);
        assert(sent[3] == 0 && !open && !Ntp::isSynced());
        Ntp::setActivityActive(false);
        pollAt(5600);
        assert(sent[1] == 2 && sent[3] == 0);
        return;
    } else {
        now = 1200;
        const bool conflict = strcmp(scenario, "three_conflict") == 0 ||
                              strcmp(scenario, "three_none") == 0;
        respond(false, 3, conflict ? 2 : 0);
        if (strcmp(scenario, "three_fast") == 0) {
            assert(Ntp::trustedSourceMask() == 3 && lookups[3] == 0);
            checkClock();
            return;
        }
        now = 1300;
    }
    assert(sent[3] == 1 && !Ntp::isSynced());
    const bool noPair = strcmp(scenario, "three_none") == 0;
    respond(false, 3, noPair ? 4 : 0);
    if (noPair) {
        assert(!open && !Ntp::isSynced() && clockWrites == 0);
        assert(strcmp(Ntp::lastFailure(), "sources_untrusted") == 0);
        return;
    }
    assert(Ntp::trustedSourceMask() == 5);
    checkClock();
}

int main(int argc, char** argv) {
    assert(argc == 2);
    const char* scenario = argv[1];
    if (strncmp(scenario, "three_", 6) == 0) {
        testThreeSources(scenario);
        return 0;
    }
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
    if len(sys.argv) == 1:
        subprocess.run(
            ["c++", "-std=c++17", "-DESP8266BASE_USE_NTP=1", "-DESP8266BASE_USE_WATCHDOG=0",
             '-DESP8266BASE_NTP_SERVER_2="ntp2.tencent.com"',
             '-DESP8266BASE_NTP_SERVER_3="ntp.nict.jp"',
             "-DESP8266BASE_NTP_SERVER_3_MIN_INTERVAL_MS=200000",
             "-I", work, "-I", str(ROOT / "src"), str(driver), str(case), "-o", str(binary)],
            check=True,
        )
        scenarios = ("three_fast", "three_fail1", "three_fail2", "three_conflict",
                     "three_duplicate", "three_single", "three_pause", "three_none")
        for scenario in scenarios:
            subprocess.run([str(binary), scenario], check=True)
        print("NTP three-source driver passed:", ", ".join(scenarios))
