// A single normal Move_Fly binding, guarded on the game's own thread.
// Never invokes ClientCheatFly or SetMovementMode and never writes game fields.
#include "macro_cycle.cpp"
constexpr std::uint64_t FLIGHT_MAGIC=0x31594c464e4f4941ULL;
struct alignas(8) FlightPacket {
    MacroPacket action;
    ObjectRef movement_component;
    std::uint32_t execute,movement_mode_before;
};
static_assert(sizeof(FlightPacket)==856,"Flight packet ABI mismatch");

std::uint32_t validate_flight(FlightPacket& p) {
    if (p.action.mode!=9 || p.execute>2 || lease.active) return 50;
    Guard guard{p.action,0,0,0,0,0,0};
    if (!guard.all()) { p.action.failure_stage=guard.stage;return 51; }
    if (!guard.ref(p.movement_component) || !guard.type(p.movement_component.address,"AionCharMovementComponent")
        || !guard.member(p.action.pawn.address,968,p.movement_component.address)) return 52;
    std::uint8_t mode=0,custom=0;
    if (!read_self(p.movement_component.address+545,mode) || !read_self(p.movement_component.address+546,custom)
        || (p.execute==2 ? mode!=5 : mode!=1) || custom!=0) return 53;
    ObjectRef source{};std::uint32_t active=0;
    if (!guard.macro_source(source) || !guard.macro_state(source,active) || active!=0) return 54;
    p.movement_mode_before=mode;
    if (p.execute) {
        using Callback=void (__fastcall *)(void*);
        reinterpret_cast<Callback>(guard.base+p.action.callback_rva)(reinterpret_cast<void*>(p.action.start_delegate));
        ++p.action.calls;
    }
    return 0;
}

extern "C" __declspec(dllexport) LRESULT CALLBACK AionFlightProbeHook(int code,WPARAM removed,LPARAM data) {
    if (code>=0 && removed==PM_REMOVE && data) {
        const auto* message=reinterpret_cast<const MSG*>(data);
        const auto identifier=RegisterWindowMessageW(L"AionRebuild.Flight.v1");
        if (identifier && message->message==identifier && message->wParam) {
            const auto nonce=static_cast<std::uint64_t>(message->wParam);
            wchar_t name[96]{};
            const auto length=std::swprintf(name,96,L"Local\\AionRebuildFlight-v1-%08lx-%016llx",
                static_cast<unsigned long>(GetCurrentProcessId()),static_cast<unsigned long long>(nonce));
            if (length>0) {
                const auto mapping=OpenFileMappingW(FILE_MAP_READ|FILE_MAP_WRITE,FALSE,name);
                if (mapping) {
                    auto* p=static_cast<FlightPacket*>(MapViewOfFile(mapping,FILE_MAP_READ|FILE_MAP_WRITE,0,0,sizeof(FlightPacket)));
                    if (p) {
                        auto& header=p->action.header;
                        if (header.magic==FLIGHT_MAGIC && header.version==1 && header.size==sizeof(FlightPacket)
                            && header.nonce==nonce && InterlockedCompareExchange(&header.state,2,1)==1) {
                            auto result=validate(header);
                            if (!result) result=validate_flight(*p);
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
