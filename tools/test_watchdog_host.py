#!/usr/bin/env python3
"""Exercise production Watchdog with SDK timer, RTC, and Journal fakes."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HEADERS = {
    "Arduino.h": """#pragma once
#include <stdint.h>
#include <stddef.h>
#define PSTR(text) text
using PGM_P = const char*;
uint32_t millis();
void delay(unsigned long);
""",
    "osapi.h": """#pragma once
using os_timer_func_t = void(void*);
struct os_timer_t {};
void os_timer_disarm(os_timer_t*);
void os_timer_setfn(os_timer_t*, os_timer_func_t*, void*);
void os_timer_arm(os_timer_t*, uint32_t, bool);
""",
    "user_interface.h": """#pragma once
bool system_rtc_mem_read(uint32_t, void*, uint32_t);
bool system_rtc_mem_write(uint32_t, const void*, uint32_t);
void system_restart();
""",
}
CASE = r"""
#include <cassert>
#include <cstring>
#include "Esp8266BaseWatchdog.h"
#include "Esp8266BaseJournal.h"
#include "Esp8266BaseLog.h"
#include "osapi.h"

using Watchdog = Esp8266BaseWatchdog;
using Phase = Esp8266BaseWatchdogPhase;
using Cause = Esp8266BaseRecoveryCause;
using Decision = Esp8266BaseRestartDecision;
uint32_t now, rtc[7];
unsigned stops, stalls, restarts, recoveries;
bool guarding, expectStop;
Phase stallPhase;
os_timer_func_t* timerCallback;

uint32_t millis() { return now; }
void delay(unsigned long ms) { now += ms; }
void os_timer_disarm(os_timer_t*) {}
void os_timer_setfn(os_timer_t*, os_timer_func_t* callback, void*) { timerCallback = callback; }
void os_timer_arm(os_timer_t*, uint32_t, bool) {}
bool system_rtc_mem_read(uint32_t, void* bytes, uint32_t size) {
    assert(size == sizeof(rtc)); memcpy(bytes, rtc, size); return true;
}
bool system_rtc_mem_write(uint32_t, const void* bytes, uint32_t size) {
    assert(size == sizeof(rtc)); memcpy(rtc, bytes, size); return true;
}
void system_restart() { assert(stops == 1); ++restarts; }
void Esp8266BaseLog::log_P(uint8_t, const char*, PGM_P, ...) {}
void Esp8266BaseJournal::recordNow(uint8_t kind, uint8_t flags, int16_t, uint16_t, uint16_t) {
    if (expectStop) assert(stops == 1);
    if (kind == JNL_STALL) { ++stalls; stallPhase = static_cast<Phase>(flags); }
    if (kind == JNL_RECOVERY) ++recoveries;
}
void stop() { ++stops; }
bool guard() { return !guarding; }

int main() {
    Watchdog::setSafetyCallbacks(stop, guard);
    Watchdog::begin();
    guarding = true;
    assert(Watchdog::requestRestart(Cause::NETWORK_UNRECOVERABLE) == Decision::BLOCKED_BY_GUARD);
    assert(stops == 0 && recoveries == 1);

    // Covered 5s elapsed WiFi is healthy; a later overrun is attributed to Web
    // despite an even longer total duration in WiFi and the final LOOP marker.
    now = UINT32_MAX - 3000;
    Watchdog::cycleStart();
    Watchdog::setPhase(Phase::WIFI);
    const uint32_t wifi = now;
    now += 5000;
    Watchdog::account(5000, wifi);
    Watchdog::setPhase(Phase::WEB);
    const uint32_t web = now;
    now += 6000;
    Watchdog::account(5000, web);
    Watchdog::setPhase(Phase::LOOP);
    Watchdog::handle();
    assert(stops == 0 && stalls == 0 && restarts == 0);

    Watchdog::cycleStart();
    Watchdog::setPhase(Phase::CONFIG);
    now += 300;
    Watchdog::setPhase(Phase::WEB);
    const uint32_t slowWeb = now;
    now += 7300;
    Watchdog::account(5000, slowWeb);
    Watchdog::setPhase(Phase::LOOP);
    expectStop = true;
    Watchdog::handle();
    assert(stops == 1 && stalls == 1 && restarts == 1 && stallPhase == Phase::WEB);

    // A fresh boot inherits cooldown; it still shuts the output off.
    Watchdog::begin();
    assert(Watchdog::lastStallPhase() == Phase::WEB);
    stops = 0;
    Watchdog::cycleStart();
    Watchdog::setPhase(Phase::CONFIG);
    now += 2500;
    Watchdog::setPhase(Phase::LOOP);
    Watchdog::handle();
    Esp8266BaseRestartDecisionReport report;
    assert(stops == 1 && stalls == 2 && restarts == 1 && stallPhase == Phase::CONFIG);
    assert(Watchdog::restartDecisionReport(0, report));
    assert(report.decision == Decision::BLOCKED_BY_COOLDOWN);
    assert(report.phase == Phase::CONFIG && report.emergencyStopApplied);

    // Asynchronous stall writes no Journal record, and leaves the stopped
    // output and a phase-specific RTC marker even when restart is denied.
    stops = 0;
    Watchdog::cycleStart();
    Watchdog::setPhase(Phase::NTP);
    const unsigned savedRecoveries = recoveries;
    for (unsigned tick = 0; tick < 100; ++tick) { now += 1000; timerCallback(nullptr); }
    assert(stops == 1 && stalls == 2 && recoveries == savedRecoveries && restarts == 1);
    Watchdog::begin();
    assert(Watchdog::lastRecoveryWasDenied() && Watchdog::lastStallPhase() == Phase::NTP);
}
"""

with tempfile.TemporaryDirectory(prefix="esp8266-watchdog-") as temp:
    directory = Path(temp)
    for name, header in HEADERS.items():
        (directory / name).write_text(header)
    (directory / "test.cpp").write_text(CASE)
    subprocess.run([
        "c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
        "-I", temp, "-I", str(ROOT / "src"),
        "-DESP8266BASE_USE_CONFIG=0", "-DESP8266BASE_USE_FILESYSTEM=1",
        "-DESP8266BASE_USE_WEB=0", "-DESP8266BASE_USE_OTA=0",
        "-DESP8266BASE_USE_NTP=0", "-DESP8266BASE_USE_CRASH=0",
        "-DESP8266BASE_USE_JOURNAL=1", str(directory / "test.cpp"),
        str(ROOT / "src/Esp8266BaseWatchdog.cpp"), "-o", str(directory / "test"),
    ], check=True)
    subprocess.run([str(directory / "test")], check=True)
print("Watchdog output ordering, phase attribution, wraparound, cooldown and async RTC passed")
