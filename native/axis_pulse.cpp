// Normal Move_Forward / Move_Right axis delivery through the game's own delegate thunk.
// One delivery per request, guarded on the game's own thread. Never writes game fields,
// never uses movement-mode setters or desktop input.
#include "macro_cycle.cpp"
#include <cmath>

constexpr std::uint64_t AXIS_MAGIC=0x3149584150494f41ULL;
struct alignas(8) AxisPacket {
    MacroPacket action;
    double value;
    std::uint32_t execute,stop; // stop: deliver through the Canceled (16) delegate; value must be 0
};
static_assert(sizeof(AxisPacket)==848,"Axis packet ABI mismatch");

// Mirrors the layout the handler reads: first double is the axis value (Axis1D).
struct AxisPayload { double x,y,z;std::uint8_t type;std::uint8_t pad[7]; };
static_assert(sizeof(AxisPayload)==32,"Axis payload ABI mismatch");

std::uint32_t validate_axis(AxisPacket& p) {
    if (!p.action.mode || (p.action.mode!=10 && p.action.mode!=11 && p.action.mode!=13 && p.action.mode!=16) || p.execute>1 || p.stop>1 || lease.active) return 60;
    if (!std::isfinite(p.value) || p.value<-1.0 || p.value>1.0) return 61;
    Guard guard{p.action,0,0,0,0,0,0};
    if (!guard.all()) { p.action.failure_stage=guard.stage;return 62; }
    if (p.stop && p.value!=0.0) return 63;
    if (p.execute) {
        AxisPayload payload{p.value,0.0,0.0,1,{}};
        using Callback=void (__fastcall *)(void*,const void*);
        reinterpret_cast<Callback>(guard.base+p.action.callback_rva)(reinterpret_cast<void*>(p.stop ? p.action.stop_delegate : p.action.start_delegate),&payload);
        ++p.action.calls;
    }
    return 0;
}

extern "C" __declspec(dllexport) LRESULT CALLBACK AionAxisProbeHook(int code,WPARAM removed,LPARAM data) {
    if (code>=0 && removed==PM_REMOVE && data) {
        const auto* message=reinterpret_cast<const MSG*>(data);
        const auto identifier=RegisterWindowMessageW(L"AionRebuild.Axis.v1");
        if (identifier && message->message==identifier && message->wParam) {
            const auto nonce=static_cast<std::uint64_t>(message->wParam);
            wchar_t name[96]{};
            const auto length=std::swprintf(name,96,L"Local\\AionRebuildAxis-v1-%08lx-%016llx",
                static_cast<unsigned long>(GetCurrentProcessId()),static_cast<unsigned long long>(nonce));
            if (length>0) {
                const auto mapping=OpenFileMappingW(FILE_MAP_READ|FILE_MAP_WRITE,FALSE,name);
                if (mapping) {
                    auto* p=static_cast<AxisPacket*>(MapViewOfFile(mapping,FILE_MAP_READ|FILE_MAP_WRITE,0,0,sizeof(AxisPacket)));
                    if (p) {
                        auto& header=p->action.header;
                        if (header.magic==AXIS_MAGIC && header.version==1 && header.size==sizeof(AxisPacket)
                            && header.nonce==nonce && InterlockedCompareExchange(&header.state,2,1)==1) {
                            auto result=validate(header);
                            if (!result) result=validate_axis(*p);
                            header.result=result;InterlockedExchange(&header.state,3);
                        }
                        UnmapViewOfFile(p);
                    }
                    CloseHandle(mapping);
                }
            }
        }
    }
    return CallNextHookEx(nullptr,code,removed,data);
}
