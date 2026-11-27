#pragma once
#include <cstdint>

// Fixed watchdog window. A late heartbeat cannot revive an expired lease.
struct LeaseClock {
    std::uint64_t deadline=0;
    bool active=false;
    bool begin(std::uint64_t now) {
        if (active) return false;
        deadline=now+500;active=true;return true;
    }
    bool expired(std::uint64_t now) const { return active && now>=deadline; }
    bool renew(std::uint64_t now) {
        if (!active || expired(now)) return false;
        deadline=now+500;return true;
    }
    bool request_stop() {
        if (!active) return false;
        deadline=0;return true;
    }
};
