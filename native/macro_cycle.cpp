// Controlled macro lifecycle probe. No desktop keyboard/mouse/focus APIs.
#include "background_probe.cpp"
#include "internal_action_fingerprints.h"
#include "game_offsets.h"
#include "lease_clock.h"
#include <cstring>

constexpr std::uint64_t MACRO_MAGIC=0x324f5243414d4941ULL;
struct ObjectRef { std::uint64_t address;std::uint32_t index,serial; };
struct Delta { std::uint32_t offset;std::uint8_t before,active,after,reserved; };
struct alignas(8) MacroPacket {
    Packet header;
    std::uint64_t pool_rva,registry_rva,global_rva;
    ObjectRef pawn,controller,component,input,action;
    std::uint64_t start_binding,start_shared,start_delegate,stop_binding,stop_shared,stop_delegate;
    std::uint64_t method_rva,callback_rva;
    std::uint32_t pawn_controller_offset,controller_input_offset,controller_component_offset;
    std::uint32_t capture_size,mode,calls,diff_count,failure_stage;
    Delta differences[64];
    std::uint32_t macro_state_mask,macro_before,macro_active,macro_after;
};
static_assert(sizeof(ObjectRef)==16 && sizeof(Delta)==8 && sizeof(MacroPacket)==832,"Macro packet ABI mismatch");

bool read_bytes(std::uintptr_t address,void* output,SIZE_T size) {
    SIZE_T count=0;return size && ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<LPCVOID>(address),output,size,&count) && count==size;
}

struct Guard {
    const MacroPacket& p;
    std::uintptr_t base,root,pool,chunks;
    std::uint32_t count;
    std::uint32_t stage;
    bool axis_action() const { return p.mode==10 || p.mode==11 || p.mode==13 || p.mode==16; }
    bool single_action() const { return p.mode==2 || p.mode==3 || p.mode==8 || p.mode==9 || p.mode==12 || p.mode==14; }
    const char* action_name() const { return p.mode==19 ? "QuickSlot_Skill" : p.mode==18 ? "Move_FlyDown" : p.mode==17 ? "Move_FlyUp" : p.mode==16 ? "Camera_RotateY" : p.mode==15 ? "Move_Sprint" : p.mode==14 ? "Move_Ride" : p.mode==13 ? "Camera_RotateX" : p.mode==12 ? "Move_AutoForward" : p.mode==10 ? "Move_Forward" : p.mode==11 ? "Move_Right" : p.mode==9 ? "Move_Fly" : (p.mode==8 ? "Action" : (single_action() ? "Combat_NextTarget" : "Macro")); }
    // Mode 12 (Move_AutoForward) is pinned by its reflected InputAction name; 0 = id not pinned.
    std::uint8_t action_id() const { return (p.mode>=12 && p.mode<=19) ? 0 : p.mode==10 ? 1 : p.mode==11 ? 2 : p.mode==9 ? 4 : (p.mode==8 ? 66 : (single_action() ? 67 : 184)); }
    bool initialize() {
        base=static_cast<std::uintptr_t>(p.header.expected_base);
        if (p.header.expected_image_size!=game_offset("expected_game_image_size",expected_game_image_size) || p.registry_rva>p.header.expected_image_size-48
            || p.pool_rva>p.header.expected_image_size-32 || p.global_rva>p.header.expected_image_size-8) return false;
        root=base+p.registry_rva;pool=base+p.pool_rva;
        struct Counts { std::int32_t capacity,count,chunk_capacity,chunks; } values{};
        if (!read_self(root+16,chunks) || !read_self(root+32,values) || values.count<0 || values.count>2000000
            || values.chunks<0 || values.chunk_capacity<values.chunks || values.chunk_capacity>1024
            || values.capacity!=values.chunk_capacity*65536 || values.count>values.chunks*65536) return false;
        count=static_cast<std::uint32_t>(values.count);return name(0,"None");
    }
    bool slot(std::uint32_t index,std::uint64_t& address,std::uint32_t& serial) const {
        if (index>=count) return false;
        std::uint64_t chunk=0;struct Item { std::uint64_t object;std::uint32_t flags,cluster,serial,pad; } item{};
        if (!read_self(chunks+8*(index>>16),chunk) || !read_self(chunk+24*(index&65535),item)
            || !item.object || item.flags&0x30200000U) return false;
        address=item.object;serial=item.serial;return true;
    }
    bool ref(const ObjectRef& expected) const {
        std::uint64_t address=0;std::uint32_t serial=0,index=0;
        return slot(expected.index,address,serial) && address==expected.address && serial==expected.serial
            && read_self(address+12,index) && index==expected.index;
    }
    bool strong(std::uint64_t address) const {
        std::uint32_t index=0,serial=0;std::uint64_t actual=0;
        return read_self(address+12,index) && slot(index,actual,serial) && actual==address;
    }
    bool name(std::uint32_t id,const char* expected) const {
        const auto block=id>>16;const auto offset=(id&65535)*2;
        std::uint32_t current=0,cursor=0;std::uint64_t storage=0;std::uint16_t header=0;
        const auto length=std::strlen(expected);char text[64]{};
        if (length>=64 || !read_self(pool+8,current) || !read_self(pool+12,cursor) || current>=8192
            || cursor>131072 || block>current || !read_self(pool+16+8*block,storage)
            || !read_self(storage+offset,header) || (header&1) || static_cast<SIZE_T>(header>>6)!=length
            || offset+2+length>131072 || (block==current && offset+2+length>cursor)) return false;
        return read_bytes(storage+offset+2,text,length) && std::memcmp(text,expected,length)==0;
    }
    bool named(std::uint64_t object,const char* expected,std::uint32_t number=0) const {
        struct Name { std::uint32_t id,number; } value{};
        return read_self(object+24,value) && value.number==number && name(value.id,expected);
    }
    // QuickSlot_Skill (modo 19): numero do FName do slot vem em macro_before (campo so usado pelo ciclo do macro).
    std::uint32_t action_number() const { return p.mode==19 ? p.macro_before : 0; }
    bool type(std::uint64_t object,const char* expected) const {
        std::uint64_t klass=0;return strong(object) && read_self(object+16,klass) && strong(klass) && named(klass,expected);
    }
    bool weak(std::uint64_t address,std::uint64_t& object) const {
        struct Weak { std::uint32_t index,serial; } value{};std::uint32_t serial=0;
        return read_self(address,value) && value.serial && slot(value.index,object,serial) && serial==value.serial;
    }
    bool member(std::uint64_t object,std::uint32_t offset,std::uint64_t expected) const {
        std::uint64_t klass=0,actual=0;std::uint32_t size=0;
        return read_self(object+16,klass) && read_self(klass+88,size) && size>=48 && size<=2097152
            && offset>=40 && offset<=size-8 && read_self(object+offset,actual) && actual==expected;
    }
    template<SIZE_T N,SIZE_T R> bool code(std::uint64_t rva,const std::uint8_t (&expected)[N],
            const std::uint8_t (&mask)[N],const std::uint16_t (&relative)[R][2]) const {
        if (rva>p.header.expected_image_size-N) return false;
        std::uint8_t bytes[N]{};if (!read_bytes(base+rva,bytes,N)) return false;
        for (SIZE_T i=0;i<N;++i) if (mask[i] && bytes[i]!=expected[i]) return false;
        for (const auto& operand:relative) {
            std::int32_t delta=0;std::memcpy(&delta,bytes+operand[0],4);
            const auto target=static_cast<std::int64_t>(rva)+operand[1]+delta;
            if (target<0 || static_cast<std::uint64_t>(target)>=p.header.expected_image_size) return false;
        }
        return true;
    }
    bool delegate(std::uint64_t binding,std::uint64_t shared,std::uint64_t allocation,std::uint8_t event) const {
        std::uint64_t pointer=0,vtable=0,callback=0,method=0;std::int32_t allocated=0;
        struct Weak { std::uint32_t index,serial; } action{},target{};
        std::uint8_t trigger=0,id=0,delegate_event=0;
        if (!read_self(binding+16,action) || action.index!=p.action.index || action.serial!=p.action.serial
            || !read_self(binding+24,trigger) || trigger!=event || !read_self(binding+32,pointer) || pointer!=shared
            || !read_self(shared,pointer) || pointer!=allocation || !read_self(shared+8,allocated) || allocated!=3
            || !read_self(allocation,vtable) || vtable<base || vtable>base+p.header.expected_image_size-96
            || !read_self(vtable+88,callback) || callback!=base+p.callback_rva
            || !read_self(allocation+8,id) || (action_id()!=0 && id!=action_id()) || !read_self(allocation+9,delegate_event) || delegate_event!=event
            || !read_self(allocation+24,target) || target.index!=p.input.index || target.serial!=p.input.serial
            || !read_self(allocation+32,method) || method!=base+p.method_rva) return false;
        return true;
    }
    bool all() {
        stage=1;if (!initialize()) return false;
        stage=2;if (!ref(p.pawn) || !ref(p.controller) || !ref(p.component) || !ref(p.input) || !ref(p.action)) return false;
        stage=3;if (!type(p.pawn.address,"BPCh_PcBase_C") || !type(p.controller.address,"AionPlayerController")
            || !type(p.component.address,"AionInputComponent") || !type(p.input.address,"AionGamePlayerInput")
            || !type(p.action.address,"InputAction") || !named(p.action.address,action_name(),action_number())) return false;
        std::uint64_t game=0,session=0,manager=0,pawn=0,outer=0,klass=0;std::uint32_t size=0;
        stage=4;if (!weak(base+p.global_rva,game) || !type(game,"AionGameInstance") || !read_self(game+1072,session)
            || !type(session,"AionCharSession") || !read_self(session+56,manager) || !type(manager,"AionObjectManager")
            || !weak(manager+72,pawn) || pawn!=p.pawn.address
            || !member(pawn,p.pawn_controller_offset,p.controller.address)
            || !member(p.controller.address,p.controller_input_offset,p.input.address)
            || !member(p.controller.address,p.controller_component_offset,p.component.address)
            || !read_self(p.input.address+32,outer) || outer!=p.controller.address
            || !read_self(p.component.address+32,outer) || outer!=p.controller.address
            || !read_self(p.component.address+16,klass) || !read_self(klass+88,size) || size!=384
            || !read_self(p.input.address+16,klass) || !read_self(klass+88,size) || size!=p.capture_size
            || size<40 || size>16384) return false;
        struct Array { std::uint64_t storage;std::int32_t count,capacity; } bindings{};
        stage=5;if (!read_self(p.component.address+328,bindings) || bindings.count<0 || bindings.count>bindings.capacity
            || bindings.capacity>1024 || bindings.capacity<0) return false;
        unsigned starts=0,stops=0;
        for (std::int32_t i=0;i<bindings.count;++i) {
            std::uint64_t pointer=0;if (!read_self(bindings.storage+8*static_cast<std::uint64_t>(i),pointer)) return false;
            if (pointer==p.start_binding) ++starts;
            if (pointer==p.stop_binding) ++stops;
        }
        stage=6;if (starts!=1 || stops!=1
            || (!single_action() && (p.start_binding==p.stop_binding || p.start_delegate==p.stop_delegate))
            || (single_action() && (p.start_binding!=p.stop_binding || p.start_shared!=p.stop_shared || p.start_delegate!=p.stop_delegate))
            || !delegate(p.start_binding,p.start_shared,p.start_delegate,single_action() || axis_action() ? 1 : 2)
            || !delegate(p.stop_binding,p.stop_shared,p.stop_delegate,single_action() ? 1 : 16)
            ) return false;
        if (axis_action()
                ? (!code(p.method_rva,axis_method_bytes,axis_method_mask,axis_method_rel)
                    || !code(p.callback_rva,axis_delegate_bytes,axis_delegate_mask,axis_delegate_rel))
                : (!code(p.method_rva,boolean_method_bytes,boolean_method_mask,boolean_method_rel)
                    || !code(p.callback_rva,boolean_delegate_bytes,boolean_delegate_mask,boolean_delegate_rel))) return false;
        stage=7;std::int32_t first=0,second=0;
        const std::int64_t first_at=axis_action() ? 28 : 25,second_at=axis_action() ? 50 : 47;
        return read_self(base+p.callback_rva+first_at,first) && read_self(base+p.callback_rva+second_at,second)
            && static_cast<std::int64_t>(p.callback_rva)+first_at+4+first==static_cast<std::int64_t>(p.registry_rva)+36
            && static_cast<std::int64_t>(p.callback_rva)+second_at+4+second==static_cast<std::int64_t>(p.registry_rva)+16;
    }
    bool macro_source(ObjectRef& source) const {
        const std::uint64_t start_rva=GAME_RVA(macro_start_state),stop_rva=GAME_RVA(macro_stop_state);
        if (!code(start_rva,macro_start_state_bytes,macro_start_state_mask,macro_start_state_rel)
            || !code(stop_rva,macro_stop_state_bytes,macro_stop_state_mask,macro_stop_state_rel)) return false;
        std::int32_t common=0,start=0,stop=0;
        if (!read_self(base+p.method_rva+25,common) || !read_self(base+start_rva+7,start)
            || !read_self(base+stop_rva+5,stop)
            || static_cast<std::int64_t>(p.method_rva)+29+common!=static_cast<std::int64_t>(start_rva)+11+start
            || static_cast<std::int64_t>(start_rva)+11+start!=static_cast<std::int64_t>(stop_rva)+9+stop) return false;
        std::uint64_t game=0,session=0,system=0,klass=0,actual=0;std::uint32_t size=0;
        if (!weak(base+p.global_rva,game) || !type(game,"AionGameInstance")
            || !read_self(game+1072,session) || !type(session,"AionCharSession")
            || !read_self(session+64,system) || !type(system,"PlayerActionSystem")
            || !read_self(system+16,klass) || !read_self(klass+88,size) || size<=1496
            || !read_self(system+12,source.index) || !slot(source.index,actual,source.serial) || actual!=system) return false;
        source.address=system;return ref(source);
    }
    bool macro_state(const ObjectRef& source,std::uint32_t& result) const {
        ObjectRef current{};std::uint8_t value=0;
        if (!macro_source(current) || current.address!=source.address || current.index!=source.index || current.serial!=source.serial
            || !read_self(source.address+1496,value) || value>1) return false;
        result=value;return true;
    }
};

struct Lease {
    MacroPacket* packet;
    HANDLE mapping;
    UINT_PTR timer;
    ObjectRef source;
    bool active;
    LeaseClock clock;
};
Lease lease{};
std::uint32_t last_lease_result=0;

void CALLBACK lease_timer(HWND,UINT,UINT_PTR timer,DWORD) {
    if (!lease.active || lease.timer!=timer || !lease.packet) return;
    if (!lease.clock.expired(GetTickCount64())) return;
    const bool timer_removed=KillTimer(nullptr,timer)!=FALSE;
    auto* packet=lease.packet;const auto mapping=lease.mapping;const auto source=lease.source;
    lease.timer=0; // Keep the command gate closed if Stop pumps nested messages.
    Guard guard{*packet,0,0,0,0,0,0};
    std::uint32_t result=30;
    std::uint32_t current_state=0;
    if (guard.all() && guard.macro_state(source,current_state)) {
        using Callback=void (__fastcall *)(void*);
        const auto callback=reinterpret_cast<Callback>(guard.base+packet->callback_rva);
        callback(reinterpret_cast<void*>(packet->stop_delegate));++packet->calls;
        if (guard.macro_state(source,packet->macro_after)) packet->macro_state_mask|=4;
        result=timer_removed && packet->macro_state_mask==7 && packet->macro_after==0 ? 0 : 31;
    }
    packet->header.result=result;
    last_lease_result=result;
    lease={};
    InterlockedExchange(&packet->header.state,3);
    UnmapViewOfFile(packet);
    CloseHandle(mapping);
}

std::uint32_t macro_cycle(MacroPacket& p,HANDLE mapping,bool& asynchronous) {
    const auto identity=validate(p.header);if (identity) return identity;
    if (p.mode>8) return 20;
    if (lease.active && (p.mode<5 || p.mode==8)) return 28;
    Guard guard{p,0,0,0,0,0,0};if (!guard.all()) { p.failure_stage=guard.stage;return 21; }
    p.macro_state_mask=0;p.macro_before=p.macro_active=p.macro_after=0xffffffffU;
    ObjectRef state_source{};
    if (!guard.single_action() && !guard.macro_source(state_source)) { p.failure_stage=8;return 25; }
    if (p.mode>=5 && p.mode<=7) {
        if (!guard.macro_state(state_source,p.macro_before)) return 26;
        p.macro_state_mask=1;
        if (!lease.active) {
            if (p.mode==7) {
                using Callback=void (__fastcall *)(void*);
                const auto callback=reinterpret_cast<Callback>(guard.base+p.callback_rva);
                callback(reinterpret_cast<void*>(p.stop_delegate));++p.calls;
                if (guard.macro_state(state_source,p.macro_after)) p.macro_state_mask|=4;
                return p.macro_state_mask==5 && p.macro_after==0 ? 0 : 35;
            }
            p.macro_after=p.macro_before;p.macro_state_mask|=4;
            return p.mode==6 && p.macro_after==0 ? 0 : 33;
        }
        const auto& original=lease.packet->input;
        if (p.input.address!=original.address || p.input.index!=original.index || p.input.serial!=original.serial
            || state_source.address!=lease.source.address || state_source.index!=lease.source.index || state_source.serial!=lease.source.serial) return 34;
        if (p.mode==5) {
            if (p.macro_before!=1 || !lease.clock.renew(GetTickCount64())) return 32;
            p.macro_after=p.macro_before;p.macro_state_mask|=4;return 0;
        }
        lease.clock.request_stop();const auto timer=lease.timer;
        lease_timer(nullptr,0,timer,0);++p.calls;
        if (guard.macro_state(state_source,p.macro_after)) p.macro_state_mask|=4;
        return last_lease_result==0 && p.macro_state_mask==5 && p.macro_after==0 ? 0 : 35;
    }
    if (p.mode==0) {
        if (!guard.macro_state(state_source,p.macro_before)) return 26;
        p.macro_state_mask=1;
    }
    if (p.mode==0 || p.mode==2) return 0;
    std::uint8_t before[16384]{},active[16384]{},after[16384]{};
    using Callback=void (__fastcall *)(void*);
    const auto callback=reinterpret_cast<Callback>(guard.base+p.callback_rva);
    if (p.mode==3 || p.mode==8) {
        callback(reinterpret_cast<void*>(p.start_delegate));++p.calls;
        return 0;
    }
    if (p.mode==4) {
        // Keep TimerProc's code mapped even if the host exits before release.
        // This own module stays resident until game exit; no other module is pinned.
        HMODULE retained=nullptr;
        if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_PIN,
                reinterpret_cast<LPCWSTR>(&lease_timer),&retained)) return 29;
    }
    callback(reinterpret_cast<void*>(p.stop_delegate));++p.calls;
    if (!guard.all() || !read_bytes(p.input.address,before,p.capture_size)) return 22;
    if (!guard.macro_state(state_source,p.macro_before)) return 26;
    p.macro_state_mask|=1;
    callback(reinterpret_cast<void*>(p.start_delegate));++p.calls;
    const bool captured=read_bytes(p.input.address,active,p.capture_size);
    if (guard.macro_state(state_source,p.macro_active)) p.macro_state_mask|=2;
    if (!guard.all()) {
        if (guard.ref(p.input) && guard.delegate(p.stop_binding,p.stop_shared,p.stop_delegate,16)
            && guard.code(p.method_rva,boolean_method_bytes,boolean_method_mask,boolean_method_rel)
            && guard.code(p.callback_rva,boolean_delegate_bytes,boolean_delegate_mask,boolean_delegate_rel)) {
            callback(reinterpret_cast<void*>(p.stop_delegate));++p.calls;
        }
        return 23;
    }
    if (p.mode==4 && p.macro_state_mask==3 && p.macro_active==1) {
        lease={&p,mapping,0,state_source,true,{}};
        lease.clock.begin(GetTickCount64());
        lease.timer=SetTimer(nullptr,0,100,lease_timer);
        if (lease.timer) { asynchronous=true;return 0; }
        lease={};
    }
    callback(reinterpret_cast<void*>(p.stop_delegate));++p.calls;
    if (guard.macro_state(state_source,p.macro_after)) p.macro_state_mask|=4;
    if (!captured || !read_bytes(p.input.address,after,p.capture_size)) return 24;
    for (std::uint32_t i=0;i<p.capture_size;++i) if (before[i]!=active[i] || before[i]!=after[i]) {
        if (p.diff_count<64) p.differences[p.diff_count]={i,before[i],active[i],after[i],0};
        ++p.diff_count;
    }
    return p.mode==4 ? 29 : 0;
}

extern "C" __declspec(dllexport) LRESULT CALLBACK AionMacroCycleProbeHook(int code,WPARAM removed,LPARAM data) {
    if (code>=0 && removed==PM_REMOVE && data) {
        const auto* message=reinterpret_cast<const MSG*>(data);
        const UINT identifier=RegisterWindowMessageW(L"AionRebuild.MacroCycle.v2");
        if (identifier && message->message==identifier && message->wParam) {
            const auto nonce=static_cast<std::uint64_t>(message->wParam);wchar_t name[96]{};
            const int length=std::swprintf(name,96,L"Local\\AionRebuildMacroCycle-v2-%08lx-%016llx",
                static_cast<unsigned long>(GetCurrentProcessId()),static_cast<unsigned long long>(nonce));
            if (length>0) {
                HANDLE mapping=OpenFileMappingW(FILE_MAP_READ|FILE_MAP_WRITE,FALSE,name);
                if (mapping) {
                    auto* p=static_cast<MacroPacket*>(MapViewOfFile(mapping,FILE_MAP_READ|FILE_MAP_WRITE,0,0,sizeof(MacroPacket)));
                    if (p) {
                        if (p->header.magic==MACRO_MAGIC && p->header.version==2 && p->header.size==sizeof(MacroPacket)
                            && p->header.nonce==nonce && InterlockedCompareExchange(&p->header.state,2,1)==1) {
                            bool asynchronous=false;
                            const auto result=macro_cycle(*p,mapping,asynchronous);
                            if (asynchronous) { p=nullptr;mapping=nullptr; }
                            else { p->header.result=result;InterlockedExchange(&p->header.state,3); }
                        }
                        if (p) UnmapViewOfFile(p);
                    }
                    if (mapping) CloseHandle(mapping);
                }
            }
        }
    }
    return CallNextHookEx(nullptr,code,removed,data);
}
