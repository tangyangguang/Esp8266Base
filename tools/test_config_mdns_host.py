#!/usr/bin/env python3
"""Compile production Config, WiFi and mDNS with filesystem and SDK fakes."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HEADERS = {
    'Arduino.h': '''#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
using PGM_P = const char*;
#define PSTR(x) (x)
uint32_t millis();
void yield();
void delay(unsigned long);
struct FakeEsp { unsigned getChipId() { return 0x1234; } };
extern FakeEsp ESP;
''',
    'LittleFS.h': '''#pragma once
#include <map>
#include <string>
#include <vector>
#include <algorithm>
#include <cstring>
extern std::map<std::string,std::string> disk;
extern std::string failedRemove;
extern std::string failedRename;
extern bool damageStaging;
struct File {
    std::string path; bool valid=false; size_t offset=0;
    explicit operator bool() const { return valid; }
    size_t size() const { return disk.at(path).size(); }
    size_t write(const uint8_t* bytes,size_t n) {
        disk[path].assign(reinterpret_cast<const char*>(bytes),n);
        if(damageStaging) disk[path]+="x";
        return n;
    }
    int read(uint8_t* p,size_t n) {
        n=std::min(n,size()-offset); memcpy(p,disk[path].data()+offset,n); offset+=n;
        return static_cast<int>(n);
    }
    void flush() {} void close() {}
};
struct Dir {
    std::vector<std::string> names; size_t index=0;
    bool next() { if(index==names.size()) return false; ++index; return true; }
    std::string fileName() { return names[index-1]; }
};
struct FakeFS {
    bool exists(const char* p) { return disk.count(p); }
    bool remove(const char* p) { return failedRemove==p ? false : disk.erase(p)>0; }
    bool rename(const char* a,const char* b) { if(failedRename==b || !disk.count(a)) return false; disk[b]=disk[a]; disk.erase(a); return true; }
    File open(const char* p,const char* mode) {
        File f; f.path=p; if(strlen(p+1)>=32) return f;
        if(mode[0]=='w') disk[p]="";
        f.valid=disk.count(p); return f;
    }
    Dir openDir(const char*) { Dir d; for(const auto& x:disk) d.names.push_back(x.first); return d; }
};
extern FakeFS LittleFS;
''',
    'ESP8266mDNS.h': '''#pragma once
struct FakeMDNS {
    bool allowed=false; unsigned calls=0,services=0,updates=0;
    bool begin(const char*) { ++calls; return allowed; }
    void addService(const char*,const char*,int) { ++services; }
    void update() { ++updates; }
    void end() {}
};
extern FakeMDNS MDNS;
''',
    'ESP8266WiFi.h': '''#pragma once
#include <string>
struct IPAddress { unsigned operator[](size_t) const { return 0; } };
enum { WIFI_OFF, WIFI_STA, WIFI_AP, WIFI_AP_STA, WIFI_MODEM_SLEEP, WIFI_NONE_SLEEP };
enum { WL_IDLE_STATUS, WL_NO_SSID_AVAIL, WL_SCAN_COMPLETED, WL_CONNECTED,
       WL_CONNECT_FAILED, WL_CONNECTION_LOST, WL_DISCONNECTED };
struct FakeWiFi {
    std::string ssid, password;
    void persistent(bool) {}
    void setAutoConnect(bool) {}
    void setAutoReconnect(bool) {}
    void setSleepMode(int) {}
    void setOutputPower(float) {}
    bool mode(int) { return true; }
    void disconnect(bool, bool=false) {}
    void softAP(const char*, const char*, int, bool) {}
    void softAPdisconnect(bool) {}
    void begin(const char* name, const char* pass) { ssid=name; password=pass ? pass : ""; }
    void macAddress(uint8_t*) {}
    int RSSI() { return 0; }
    int status() { return WL_IDLE_STATUS; }
    IPAddress dnsIP() { return {}; }
    IPAddress gatewayIP() { return {}; }
    IPAddress localIP() { return {}; }
    IPAddress softAPIP() { return {}; }
};
extern FakeWiFi WiFi;
''',
}
MAIN = r'''
#include <cassert>
#include "src/Esp8266BaseConfig.cpp"
#include "src/Esp8266BaseMDNS.cpp"
#include "src/Esp8266BaseWiFi.cpp"
uint32_t nowMs=0;
uint32_t millis() { return nowMs; }
void yield() {}
void delay(unsigned long ms) { nowMs+=ms; }
std::map<std::string,std::string> disk;
std::string failedRemove, failedRename;
bool damageStaging=false;
FakeFS LittleFS;
FakeMDNS MDNS;
FakeEsp ESP;
FakeWiFi WiFi;
bool Esp8266BaseFilesystem::isReady() { return true; }
void Esp8266BaseLog::log(uint8_t,const char*,const char*,...) {}
void Esp8266BaseLog::log_P(uint8_t,const char*,PGM_P,...) {}
int main() {
    assert(Esp8266BaseConfig::begin());
    disk["/cfg_a"]="1"; disk["/cfg_z"]="2"; disk["/app/data"]="keep";
    assert(Esp8266BaseConfig::setIntDeferred("a",3));
    assert(Esp8266BaseConfig::setIntDeferred("z",4));
    failedRemove="/cfg_z";
    assert(!Esp8266BaseConfig::clearAll());
    assert(!disk.count("/cfg_a") && disk.count("/cfg_z"));
    assert(Esp8266BaseConfig::pendingCount()==2);
    assert(Esp8266BaseConfig::flush());
    assert(disk["/cfg_a"]=="3" && disk["/cfg_z"]=="4");
    assert(Esp8266BaseConfig::setIntDeferred("a",5));
    disk["/cfg_"+std::string(24,'k')+".tmp"]="partial";
    disk["/cfg_"+std::string(24,'k')+".bak"]="backup";
    failedRemove.clear(); assert(Esp8266BaseConfig::clearAll());
    assert(Esp8266BaseConfig::pendingCount()==0);
    assert(disk.size()==1 && disk["/app/data"]=="keep");
    assert(Esp8266BaseConfig::clearAll());

    char stored[32];
    disk["/cfg_lost.tmp"]="partial";
    disk["/cfg_"]="also uncommitted";
    disk["/cfg_recover.bak"]="previous";
    assert(!Esp8266BaseConfig::getStr("lost",stored,sizeof(stored)));
    assert(Esp8266BaseConfig::getStr("recover",stored,sizeof(stored)) && !strcmp(stored,"previous"));
    const auto longKey=std::string(24,'k');
    assert(Esp8266BaseConfig::setStr(longKey.c_str(),"saved"));
    failedRename="/cfg_"+longKey;
    assert(!Esp8266BaseConfig::setStr(longKey.c_str(),"new"));
    assert(Esp8266BaseConfig::getStr(longKey.c_str(),stored,sizeof(stored)) && !strcmp(stored,"saved"));
    damageStaging=true;
    assert(!Esp8266BaseConfig::setStr("first","new") && !disk.count("/cfg_first"));
    damageStaging=false;
    failedRename="/cfg_blocked";
    assert(Esp8266BaseConfig::setIntDeferred("blocked",1));
    assert(Esp8266BaseConfig::setBoolDeferred("later",true));
    nowMs=5000; Esp8266BaseConfig::handle();
    assert(Esp8266BaseConfig::pendingCount()==2);
    nowMs=10000; Esp8266BaseConfig::handle();
    assert(Esp8266BaseConfig::pendingCount()==1 && Esp8266BaseConfig::getBool("later"));
    failedRename.clear();
    nowMs=15000; Esp8266BaseConfig::handle();
    assert(Esp8266BaseConfig::pendingCount()==0 && Esp8266BaseConfig::getInt("blocked")==1);

    const char* ssidPath="/cfg_eb_wifi_ssid";
    const char* passPath="/cfg_eb_wifi_pass";
    disk[ssidPath]="existing"; disk[passPath]="old password";
    assert(Esp8266BaseWiFi::begin() && WiFi.ssid=="existing" && WiFi.password=="old password");
    assert(Esp8266BaseWiFi::connect("existing","old password") && disk[ssidPath]=="existing");
    failedRename=ssidPath;
    assert(!Esp8266BaseWiFi::connect("other","new password"));
    assert(!Esp8266BaseWiFi::clearCredentials() && !strcmp(Esp8266BaseWiFi::ssid(),"existing"));
    assert(Esp8266BaseWiFi::begin() && WiFi.ssid=="existing" && WiFi.password=="old password");
    failedRename.clear();
    const std::string longSSID=" vlan\n"+std::string(25,'x')+" ";
    const std::string longPassword=std::string(62,'x')+" ";
    assert(longSSID.size()==32 && longPassword.size()==63);
    assert(Esp8266BaseWiFi::connect(longSSID.c_str(),longPassword.c_str()));
    assert(disk[ssidPath].size()==97 && disk[ssidPath][0]=='\0');
    // The earlier firmware treats the same bytes as a C-string SSID.
    assert(Esp8266BaseConfig::getStr(ESP8266BASE_CFG_KEY_WIFI_SSID,stored,sizeof(stored)) && !*stored);
    assert(Esp8266BaseWiFi::begin() && WiFi.ssid==longSSID && WiFi.password==longPassword);
    assert(Esp8266BaseWiFi::connect("open","") && Esp8266BaseWiFi::begin());
    assert(WiFi.ssid=="open" && WiFi.password.empty());
    assert(Esp8266BaseWiFi::clearCredentials() && Esp8266BaseWiFi::begin());
    assert(Esp8266BaseWiFi::state()==Esp8266BaseWiFiState::AP_CONFIG && !*Esp8266BaseWiFi::ssid());
    disk[ssidPath]=std::string(98,'B');
    assert(Esp8266BaseWiFi::begin() && Esp8266BaseWiFi::state()==Esp8266BaseWiFiState::AP_CONFIG);
    assert(Esp8266BaseConfig::clearAll() && !disk.count(ssidPath) && !disk.count(passPath));

    nowMs=0;
    assert(!Esp8266BaseMDNS::begin(nullptr)); assert(MDNS.calls==0);
    assert(!Esp8266BaseMDNS::begin("device"));
    for(nowMs=1;nowMs<5000;++nowMs) assert(!Esp8266BaseMDNS::begin("device"));
    assert(MDNS.calls==1 && MDNS.services==0 && !Esp8266BaseMDNS::isRunning());
    MDNS.allowed=true; assert(Esp8266BaseMDNS::begin("device"));
    assert(MDNS.calls==2 && MDNS.services==1 && Esp8266BaseMDNS::isRunning());
    Esp8266BaseMDNS::handle(); assert(MDNS.updates==1);
    MDNS.allowed=false; nowMs=UINT32_MAX-2499;
    assert(!Esp8266BaseMDNS::begin("device")); assert(!Esp8266BaseMDNS::isRunning());
    Esp8266BaseMDNS::handle(); assert(MDNS.updates==1);
    nowMs=2499; assert(!Esp8266BaseMDNS::begin("device")); assert(MDNS.calls==3);
    nowMs=2500; MDNS.allowed=true; assert(Esp8266BaseMDNS::begin("device")); assert(MDNS.calls==4);
}
'''
with tempfile.TemporaryDirectory(prefix='esp8266-local-recovery-') as temp:
    root = Path(temp)
    for name, content in HEADERS.items():
        (root/name).write_text(content)
    (root/'test.cpp').write_text(MAIN)
    subprocess.run(['c++','-std=c++11','-Wall','-Wextra','-I',str(root),'-I',str(ROOT),
                    '-DESP8266BASE_LOG_LEVEL=0','-DESP8266BASE_CFG_STR_MAX=64',
                    '-DESP8266BASE_WIFI_RECOVERY_BUTTON_ENABLED=0',
                    str(root/'test.cpp'),'-o',str(root/'test')],check=True)
    subprocess.run([str(root/'test')],check=True)
# The facade must propagate begin failure to allow the tested retry path.
assert '_mdnsWasStarted = Esp8266BaseMDNS::begin(_hostname);' in (ROOT/'src/Esp8266Base.cpp').read_text()
print('Config commit/failure/fair retry, WiFi credential pair/reload/clear, and mDNS retry passed')
