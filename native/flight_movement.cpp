// Independent 3D input only while the current character remains in Flying mode.
// No desktop keyboard/mouse, teleportation, path memory writes or focus APIs.
#include "macro_cycle.cpp"
#include "movement_fingerprints.h"
#include <cmath>

constexpr std::uint64_t MOVEMENT_MAGIC=0x31564d464e4f4941ULL;
struct alignas(8) MovementPacket {
    MacroPacket action;
    ObjectRef function,owner_class;
    std::uint64_t thunk_rva,movement_rva;
    double direction[3];
    std::uint32_t duration_ms,execute;
    ObjectRef movement_component;
};
static_assert(sizeof(MovementPacket)==928,"Movement packet ABI mismatch");

template<SIZE_T N,SIZE_T R> bool exact_movement_code(const Guard& guard,std::uint64_t rva,
                                            const std::uint8_t (&expected)[N],const std::uint16_t (&rel)[R]) {
    if (rva>guard.p.header.expected_image_size-N) return false;
    std::uint8_t bytes[N]{};
    if (!read_bytes(guard.base+rva,bytes,N)) return false;
    for (SIZE_T i=0;i<N;++i) {
        bool wildcard=false;
        for (SIZE_T r=0;r<R;++r) if (i>=rel[r] && i<rel[r]+4u) { wildcard=true;break; }
        if (!wildcard && bytes[i]!=expected[i]) return false;
    }
    return true;
}
template<SIZE_T N> bool exact_movement_code(const Guard& guard,std::uint64_t rva,
                                            const std::uint8_t (&expected)[N]) {
    if (rva>guard.p.header.expected_image_size-N) return false;
    std::uint8_t bytes[N]{};
    return read_bytes(guard.base+rva,bytes,N) && std::memcmp(bytes,expected,N)==0;
}

bool movement_guard(MovementPacket& p) {
    if (p.action.mode!=8 || p.execute>3 || p.duration_ms<16 || p.duration_ms>1500) return false;
    double norm=0;
    for (const auto value:p.direction) {
        if (!std::isfinite(value)) return false;
        norm+=value*value;
    }
    if (norm>1.000001 || (p.execute && p.execute!=3 && norm<0.000001)) return false;
    Guard guard{p.action,0,0,0,0,0,0};
    if (!guard.all() || !guard.ref(p.function) || !guard.ref(p.owner_class)
        || !guard.type(p.function.address,"Function") || !guard.named(p.function.address,"AddMovementInput")
        || !guard.named(p.owner_class.address,"Pawn")) return false;
    std::uint8_t mode=0,custom=0;
    if (!guard.ref(p.movement_component) || !guard.type(p.movement_component.address,"AionCharMovementComponent")
        || !guard.member(p.action.pawn.address,968,p.movement_component.address)
        || !read_self(p.movement_component.address+545,mode) || mode!=5
        || !read_self(p.movement_component.address+546,custom) || custom!=0) return false;
    std::uint64_t owner=0,thunk=0,vtable=0,movement=0;
    if (!read_self(p.function.address+32,owner) || owner!=p.owner_class.address
        || !read_self(p.function.address+216,thunk) || thunk!=guard.base+p.thunk_rva
        || !read_self(p.action.pawn.address,vtable) || vtable<guard.base
        || vtable>guard.base+p.action.header.expected_image_size-0x868
        || !read_self(vtable+0x860,movement) || movement!=guard.base+p.movement_rva
        || !exact_movement_code(guard,p.thunk_rva,movement_thunk_bytes,movement_thunk_rel)
        || !exact_movement_code(guard,p.movement_rva,movement_body_bytes)) return false;
    // Confirm this Pawn really inherits the metadata owner of the UFunction.
    std::uint64_t klass=0;if (!read_self(p.action.pawn.address+16,klass)) return false;
    bool inherited=false;
    for (unsigned depth=0;klass && depth<32;++depth) {
        if (!guard.strong(klass)) return false;
        if (klass==owner) { inherited=true;break; }
        if (!read_self(klass+64,klass)) return false;
    }
    ObjectRef source{};std::uint32_t active=0;
    return inherited && guard.macro_source(source) && guard.macro_state(source,active) && active==0;
}

// Renewable input lease: the timer keeps feeding the last validated direction
// while the controller observes the next position. No packet mapping is retained.
struct FlightStream { MovementPacket packet{};UINT_PTR timer=0;ULONGLONG deadline=0;bool active=false; };
FlightStream flight_stream{};
void stop_flight_stream() {
    if (flight_stream.timer) KillTimer(nullptr,flight_stream.timer);
    flight_stream={};
}
bool same_flight_stream(const MovementPacket& p) {
    const auto& prior=flight_stream.packet;
    return !flight_stream.active || (prior.action.header.expected_birth==p.action.header.expected_birth
        && prior.action.header.expected_base==p.action.header.expected_base
        && prior.action.pawn.address==p.action.pawn.address
        && prior.action.pawn.index==p.action.pawn.index && prior.action.pawn.serial==p.action.pawn.serial);
}
void CALLBACK flight_stream_timer(HWND,UINT,UINT_PTR timer,DWORD) {
    if (!flight_stream.active || flight_stream.timer!=timer) return;
    auto& p=flight_stream.packet;
    if (GetTickCount64()>=flight_stream.deadline || validate(p.action.header) || !movement_guard(p)) {
        stop_flight_stream();return;
    }
    struct Vector { double x,y,z; } direction{p.direction[0],p.direction[1],p.direction[2]};
    using AddMovement=void (__fastcall *)(void*,const Vector&,float,bool);
    reinterpret_cast<AddMovement>(p.action.header.expected_base+p.movement_rva)(reinterpret_cast<void*>(p.action.pawn.address),direction,1.0f,false);
}
std::uint32_t update_flight_stream(MovementPacket& p) {
    if (!same_flight_stream(p)) return 43;
    if (p.execute==3) { stop_flight_stream();++p.action.calls;return 0; }
    HMODULE retained=nullptr;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_PIN,
        reinterpret_cast<LPCWSTR>(&flight_stream_timer),&retained)) return 44;
    const auto timer=flight_stream.active ? flight_stream.timer : SetTimer(nullptr,0,16,flight_stream_timer);
    if (!timer) return 44;
    flight_stream.packet=p;flight_stream.timer=timer;
    flight_stream.deadline=GetTickCount64()+p.duration_ms;flight_stream.active=true;
    ++p.action.calls;return 0;
}

struct MovementPulse { MovementPacket* packet;HANDLE mapping;UINT_PTR timer;ULONGLONG deadline; };
MovementPulse movement_pulse{};

void finish_movement(std::uint32_t result) {
    const auto pulse=movement_pulse;
    movement_pulse={};
    if (!pulse.packet) return;
    if (pulse.timer && !KillTimer(nullptr,pulse.timer)) result=45;
    pulse.packet->action.header.result=result;
    InterlockedExchange(&pulse.packet->action.header.state,3);
    UnmapViewOfFile(pulse.packet);CloseHandle(pulse.mapping);
}

void CALLBACK movement_timer(HWND,UINT,UINT_PTR timer,DWORD) {
    if (!movement_pulse.packet || movement_pulse.timer!=timer) return;
    if (GetTickCount64()>=movement_pulse.deadline) { finish_movement(0);return; }
    auto& p=*movement_pulse.packet;
    if (validate(p.action.header) || !movement_guard(p)) { finish_movement(42);return; }
    struct Vector { double x,y,z; } direction{p.direction[0],p.direction[1],p.direction[2]};
    using AddMovement=void (__fastcall *)(void*,const Vector&,float,bool);
    const auto call=reinterpret_cast<AddMovement>(p.action.header.expected_base+p.movement_rva);
    call(reinterpret_cast<void*>(p.action.pawn.address),direction,1.0f,false);++p.action.calls;
}

extern "C" __declspec(dllexport) LRESULT CALLBACK AionFlightMovementProbeHook(int code,WPARAM removed,LPARAM data) {
    if (code>=0 && removed==PM_REMOVE && data) {
        const auto* message=reinterpret_cast<const MSG*>(data);
        const auto identifier=RegisterWindowMessageW(L"AionRebuild.FlightMovement.v1");
        if (identifier && message->message==identifier && message->wParam) {
            const auto nonce=static_cast<std::uint64_t>(message->wParam);
            wchar_t name[96]{};
            const auto length=std::swprintf(name,96,L"Local\\AionRebuildFlightMovement-v1-%08lx-%016llx",
                static_cast<unsigned long>(GetCurrentProcessId()),static_cast<unsigned long long>(nonce));
            if (length>0) {
                const auto mapping=OpenFileMappingW(FILE_MAP_READ|FILE_MAP_WRITE,FALSE,name);
                if (mapping) {
                    auto* p=static_cast<MovementPacket*>(MapViewOfFile(mapping,FILE_MAP_READ|FILE_MAP_WRITE,0,0,sizeof(MovementPacket)));
                    bool asynchronous=false;
                    if (p) {
                        auto& header=p->action.header;
                        if (header.magic==MOVEMENT_MAGIC && header.version==1 && header.size==sizeof(MovementPacket)
                            && header.nonce==nonce && InterlockedCompareExchange(&header.state,2,1)==1) {
                            auto result=validate(header);
                            if (!result && (movement_pulse.packet || lease.active || (flight_stream.active && p->execute==1))) result=43;
                            if (!result && p->execute==3) {
                                Guard guard{p->action,0,0,0,0,0,0};
                                if (!guard.all()) result=41;
                            } else if (!result && !movement_guard(*p)) result=41;
                            if (!result && p->execute>=2) {
                                result=update_flight_stream(*p);
                            } else if (!result && p->execute==1) {
                                HMODULE retained=nullptr;
                                if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_PIN,
                                      reinterpret_cast<LPCWSTR>(&movement_timer),&retained)) result=44;
                                else {
                                    const auto timer=SetTimer(nullptr,0,16,movement_timer);
                                    if (!timer) result=44;
                                    else {
                                        movement_pulse={p,mapping,timer,GetTickCount64()+p->duration_ms};
                                        asynchronous=true;
                                    }
                                }
                            }
                            if (!asynchronous) { header.result=result;InterlockedExchange(&header.state,3); }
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
