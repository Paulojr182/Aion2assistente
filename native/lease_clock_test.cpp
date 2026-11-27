#include "lease_clock.h"
#include <cstdio>
int main() {
    LeaseClock clock{};
    if (clock.renew(0) || clock.expired(1000) || clock.request_stop()) return 1;
    if (!clock.begin(1000) || clock.begin(1100) || clock.expired(1499)) return 2;
    if (!clock.renew(1400) || clock.expired(1899) || !clock.expired(1900)) return 3;
    if (clock.renew(1900) || clock.renew(1901)) return 4;
    LeaseClock stop{};
    if (!stop.begin(100) || !stop.request_stop() || !stop.expired(100)) return 5;
    if (stop.renew(100)) return 6;
    std::puts("{\"fixed_deadline\":true,\"renewal\":true,\"late_heartbeat_rejected\":true,\"stop_expires_lease\":true}");
    return 0;
}
