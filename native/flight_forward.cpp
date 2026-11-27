// Bounded normal Move_Forward input while Flying. No AddMovementInput or field writes.
#include "macro_cycle.cpp"
constexpr std::uint64_t FORWARD_MAGIC=0x315746464e4f4941ULL;
struct alignas(8) FlightForwardPacket {
    MacroPacket action;
    ObjectRef movement_component;
    std::uint32_t execute,hold_ms,stage,reserved;
};
static_assert(sizeof(FlightForwardPacket)==864,"Forward flight ABI mismatch");
struct ForwardValue { double x,y,z;std::uint8_t type,pad[7]; };
static_assert(sizeof(ForwardValue)==32,"Axis value ABI mismatch");
std::uint32_t forward_guard(FlightForwardPacket& p) {
    p.stage=1;
    if (p.action.mode!=10 || p.execute>1 || p.hold_ms<50 || p.hold_ms>1500 || lease.active) return 70;
    Guard guard{p.action,0,0,0,0,0,0};
    if (!guard.all()) { p.action.failure_stage=guard.stage;return 71; }
    std::uint8_t mode=0,custom=0;
    if (!guard.ref(p.movement_component) || !guard.type(p.movement_component.address,"AionCharMovementComponent")
        || !guard.member(p.action.pawn.address,968,p.movement_component.address)
        || !read_self(p.movement_component.address+545,mode) || mode!=5
        || !read_self(p.movement_component.address+546,custom) || custom!=0) return 72;
    ObjectRef source{};std::uint32_t active=0;
    if (!guard.macro_source(source) || !guard.macro_state(source,active) || active) return 73;
    p.stage=2;return 0;
}
void forward_value(FlightForwardPacket& p,double value,bool cancel) {
    ForwardValue payload{value,0,0,1,{}};
    using Callback=void (__fastcall *)(void*,const void*);
    reinterpret_cast<Callback>(p.action.header.expected_base+p.action.callback_rva)(
        reinterpret_cast<void*>(cancel ? p.action.stop_delegate : p.action.start_delegate),&payload);
    ++p.action.calls;
}
struct ForwardHold { FlightForwardPacket* packet;HANDLE mapping;UINT_PTR timer;ULONGLONG deadline; };
ForwardHold forward_hold{};
void finish_forward(std::uint32_t result) {
    auto hold=forward_hold;forward_hold={};
    if (!hold.packet) return;
    if (hold.timer) KillTimer(nullptr,hold.timer);
    Guard guard{hold.packet->action,0,0,0,0,0,0};
    if (guard.all()) {
        forward_value(*hold.packet,0.0,false);
        forward_value(*hold.packet,0.0,true);
        hold.packet->stage=3;
    } else { result=74;hold.packet->stage=4; }
    hold.packet->action.header.result=result;
    InterlockedExchange(&hold.packet->action.header.state,3);
    UnmapViewOfFile(hold.packet);CloseHandle(hold.mapping);
}
void CALLBACK forward_timer(HWND,UINT,UINT_PTR timer,DWORD) {
    if (!forward_hold.packet || forward_hold.timer!=timer) return;
    if (GetTickCount64()>=forward_hold.deadline) { finish_forward(0);return; }
    auto& p=*forward_hold.packet;
    auto error=validate(p.action.header);
    if (!error) error=forward_guard(p);
    if (error) { finish_forward(error);return; }
    forward_value(p,1.0,false);
}
extern "C" __declspec(dllexport) LRESULT CALLBACK AionFlightForwardProbeHook(int code,WPARAM removed,LPARAM data) {
    if (code>=0 && removed==PM_REMOVE && data) {
        const auto* message=reinterpret_cast<const MSG*>(data);
        const auto id=RegisterWindowMessageW(L"AionRebuild.FlightForward.v1");
        if (id && message->message==id && message->wParam) {
            const auto nonce=static_cast<std::uint64_t>(message->wParam);
            wchar_t name[96]{};
            if (std::swprintf(name,96,L"Local\\AionRebuildFlightForward-v1-%08lx-%016llx",
                static_cast<unsigned long>(GetCurrentProcessId()),static_cast<unsigned long long>(nonce))>0) {
                const auto mapping=OpenFileMappingW(FILE_MAP_READ|FILE_MAP_WRITE,FALSE,name);
                if (mapping) {
                    auto* p=static_cast<FlightForwardPacket*>(MapViewOfFile(mapping,FILE_MAP_READ|FILE_MAP_WRITE,0,0,sizeof(FlightForwardPacket)));
                    bool asynchronous=false;
                    if (p) {
                        auto& header=p->action.header;
                        if (header.magic==FORWARD_MAGIC && header.version==1 && header.size==sizeof(FlightForwardPacket)
                            && header.nonce==nonce && InterlockedCompareExchange(&header.state,2,1)==1) {
                            auto error=validate(header);
                            if (!error && forward_hold.packet) error=75;
                            if (!error) error=forward_guard(*p);
                            if (!error && p->execute) {
                                HMODULE retained=nullptr;
                                if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_PIN,
                                    reinterpret_cast<LPCWSTR>(&forward_timer),&retained)) error=76;
                                else {
                                    auto timer=SetTimer(nullptr,0,16,forward_timer);
                                    if (!timer) error=76;
                                    else { forward_hold={p,mapping,timer,GetTickCount64()+p->hold_ms};asynchronous=true; }
                                }
                            }
                            if (!asynchronous) { header.result=error;InterlockedExchange(&header.state,3); }
                        }
                        if (!asynchronous) UnmapViewOfFile(p);
                    }
                    if (!asynchronous) CloseHandle(mapping);
                }
            }
        }
    }
    return CallNextHookEx(nullptr,code,removed,data);
}
