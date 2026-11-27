// One normal Move_AutoForward (auto-run toggle) binding, guarded on the game's own thread.
// Same delivery as the validated Move_Fly takeoff. Never writes game fields.
#include "macro_cycle.cpp"
constexpr std::uint64_t AUTORUN_MAGIC=0x314e5552544f4941ULL;
struct alignas(8) AutorunPacket {
    MacroPacket action;
    std::uint32_t execute,stage;
    std::uint32_t phase,reserved; // Move_Sprint: 0 = Started (segura), 1 = Canceled (solta)
};
static_assert(sizeof(AutorunPacket)==848,"Autorun packet ABI mismatch");

std::uint32_t run_autorun(AutorunPacket& p) {
    p.stage=1;if ((p.action.mode!=12 && p.action.mode!=14 && p.action.mode!=15 && p.action.mode!=17 && p.action.mode!=18 && p.action.mode!=19) || p.execute>1 || p.phase>1
        || (p.action.mode!=15 && p.action.mode!=17 && p.action.mode!=18 && p.action.mode!=19 && p.phase) || lease.active) return 70;
    Guard guard{p.action,0,0,0,0,0,0};
    p.stage=2;if (!guard.all()) { p.action.failure_stage=guard.stage;return 71; }
    ObjectRef source{};std::uint32_t active=0;
    p.stage=3;if (!guard.macro_source(source) || !guard.macro_state(source,active) || active!=0) return 72;
    p.stage=4;
    if (p.execute) {
        using Callback=void (__fastcall *)(void*);
        reinterpret_cast<Callback>(guard.base+p.action.callback_rva)(reinterpret_cast<void*>(p.phase ? p.action.stop_delegate : p.action.start_delegate));
        ++p.action.calls;
    }
    return 0;
}

extern "C" __declspec(dllexport) LRESULT CALLBACK AionAutorunProbeHook(int code,WPARAM removed,LPARAM data) {
    if (code>=0 && removed==PM_REMOVE && data) {
        const auto* message=reinterpret_cast<const MSG*>(data);
        const auto identifier=RegisterWindowMessageW(L"AionRebuild.Autorun.v1");
        if (identifier && message->message==identifier && message->wParam) {
            const auto nonce=static_cast<std::uint64_t>(message->wParam);
            wchar_t name[96]{};
            const auto length=std::swprintf(name,96,L"Local\\AionRebuildAutorun-v1-%08lx-%016llx",
                static_cast<unsigned long>(GetCurrentProcessId()),static_cast<unsigned long long>(nonce));
            if (length>0) {
                const auto mapping=OpenFileMappingW(FILE_MAP_READ|FILE_MAP_WRITE,FALSE,name);
                if (mapping) {
                    auto* p=static_cast<AutorunPacket*>(MapViewOfFile(mapping,FILE_MAP_READ|FILE_MAP_WRITE,0,0,sizeof(AutorunPacket)));
                    if (p) {
                        auto& header=p->action.header;
                        if (header.magic==AUTORUN_MAGIC && header.version==1 && header.size==sizeof(AutorunPacket)
                            && header.nonce==nonce && InterlockedCompareExchange(&header.state,2,1)==1) {
                            auto result=validate(header);
                            if (!result) result=run_autorun(*p);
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
