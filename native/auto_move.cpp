// Legacy route calls plus an opt-in positional request observed from map clicks.
#include "macro_cycle.cpp"
#include "auto_move_fingerprints.h"
#include "map_position_fingerprints.h"
#include <cmath>
constexpr std::uint64_t AUTO_MOVE_MAGIC=0x31564d414e4f4941ULL;
struct alignas(8) AutoMovePacket {
    MacroPacket action;
    double goal[3];
    std::uint32_t execute,stage;
    std::uint32_t map_mode,mode_before;
    // plan=1: compute the game's own route, copy its points and cancel the move in the same call
    // (no frame is simulated in between, so the character never moves).
    std::uint32_t plan,point_count;
    std::uint64_t path_object;
    double points[64][3];
    // Opção de movimento (bit de um campo do AionCharMovementComponent em pawn+968):
    // flag_enable=1 grava o bit (flag_value 0/1); flag_only=1 só grava, sem mover.
    std::uint32_t flag_offset;
    std::uint8_t flag_mask,flag_value,flag_enable,flag_only;
    std::uint8_t flag_before,flag_after,flag_pad[6];
};
static_assert(sizeof(AutoMovePacket)==2440,"Auto-move packet ABI mismatch");

template<SIZE_T N,SIZE_T R> bool masked_code(const Guard& guard,std::uint64_t rva,const std::uint8_t (&expected)[N],const std::uint16_t (&rel)[R]) {
    if (rva>guard.p.header.expected_image_size-N) return false;
    std::uint8_t bytes[N]{};
    if (!read_bytes(guard.base+rva,bytes,N)) return false;
    for (SIZE_T i=0;i<N;++i) {
        bool wildcard=false;
        for (auto r:rel) if (i>=r && i<r+4u) { wildcard=true;break; }
        if (!wildcard && bytes[i]!=expected[i]) return false;
    }
    return true;
}
bool move_to_location_code(const Guard& guard) { return masked_code(guard,GAME_RVA(move_to_location),move_to_location_bytes,move_to_location_rel); }

// map_mode=2 is a separate experimental entry, never the legacy MoveToLocation.
std::uint32_t run_map_position(AutoMovePacket& p,Guard& guard) {
    p.stage=20;
    if (p.plan || p.flag_enable || p.flag_only) return 76;
    for (double value:p.goal) if (!std::isfinite(value) || std::fabs(value)>10000000.0) return 65;
    if (!masked_code(guard,GAME_RVA(map_request_init),map_request_init_bytes,map_request_init_rel)
        || !masked_code(guard,GAME_RVA(map_position_start),map_position_start_bytes,map_position_start_rel)) return 77;
    ObjectRef source{};std::uint32_t active=0;
    if (!guard.macro_source(source) || !guard.macro_state(source,active) || active!=0) return 66;
    std::uint8_t state=0;
    if (!read_self(p.action.pawn.address+0x1760,state)) return 78;
    p.mode_before=state;
    if (p.map_mode!=4 && state!=0) return 78;
    if (p.map_mode==4) {
        std::uint64_t movement=0;std::uint8_t mode=0;
        if (!read_self(p.action.pawn.address+968,movement) || !movement || !guard.strong(movement)
            || !guard.type(movement,"AionCharMovementComponent")
            || !read_self(movement+545,mode) || mode!=5) return 82;
        // The positional initializer applies the replacement through the game's own
        // state transition. Cancelling first can undo takeoff on a following tick.
        if (state>3) return 78;
    }
    p.stage=21;
    if (!p.execute) return 0;
    // Constructor initializes empty owning fields; no pointers/arrays are copied from a capture.
    alignas(16) std::uint8_t request[0x150]{};
    std::uint64_t extra=0;std::uint8_t type=0;
    using Init=void* (__fastcall *)(void*,const void*,const std::uint8_t*);
    reinterpret_cast<Init>(guard.base+GAME_RVA(map_request_init))(request,&extra,&type);
    request[0]=5;
    const float distance=100.0f;
    std::memcpy(request+4,&distance,sizeof(distance));
    std::memcpy(request+0xa8,p.goal,sizeof(p.goal));
    request[0x118]=p.map_mode==4 ? 0 : 1;
    request[0x119]=p.map_mode==4 ? 2 : 1;request[0x11a]=1;
    using Start=bool (__fastcall *)(void*,void*);
    bool accepted=reinterpret_cast<Start>(guard.base+GAME_RVA(map_position_start))(reinterpret_cast<void*>(p.action.pawn.address),request);
    ++p.action.calls;p.stage=22;
    return accepted ? 0 : 79;
}

std::uint32_t run_map_manager(AutoMovePacket& p,Guard& guard) {
    p.stage=26;
    if (p.plan || p.flag_enable || p.flag_only) return 76;
    for (double v:p.goal) if (!std::isfinite(v) || std::fabs(v)>10000000.0) return 65;
    if (!masked_code(guard,GAME_RVA(map_manager_init),map_manager_init_bytes,map_manager_init_rel)
        || !masked_code(guard,GAME_RVA(map_manager_submit),map_manager_submit_bytes,map_manager_submit_rel)) return 77;
    ObjectRef source{};std::uint32_t active=0;
    if (!guard.macro_source(source) || !guard.macro_state(source,active) || active!=0) return 66;
    std::uint64_t movement=0;std::uint8_t mode=0,state=0;
    if (!read_self(p.action.pawn.address+968,movement) || !movement || !guard.strong(movement)
        || !guard.type(movement,"AionCharMovementComponent") || !read_self(movement+545,mode) || mode!=5) return 82;
    if (!read_self(p.action.pawn.address+0x1760,state) || state!=0) return 78;
    p.mode_before=state;
    if (!p.execute) return 0;
    // Base constructor initializes the owning fields; extended callbacks are empty.
    // Submit copies this request into the validated PlayerActionSystem, which owns
    // scheduling and builds its normal continuation objects. No captured pointers.
    alignas(16) std::uint8_t request[0x280]{};
    using Init=void* (__fastcall *)(void*);
    reinterpret_cast<Init>(guard.base+GAME_RVA(map_manager_init))(request);
    request[0]=5;const float distance=100.0f;
    std::memcpy(request+4,&distance,sizeof(distance));
    std::memcpy(request+0xa8,p.goal,sizeof(p.goal));
    // Both successful map captures consistently include these additional fields
    // (25 airborne samples). They are distinct from the traversal preference.
    request[0x9]=1;request[0x30]=4;
    request[0x118]=0;request[0x119]=2;request[0x11a]=1;
    using Submit=bool (__fastcall *)(void*,const void*);
    bool accepted=reinterpret_cast<Submit>(guard.base+GAME_RVA(map_manager_submit))(reinterpret_cast<void*>(source.address),request);
    ++p.action.calls;p.stage=27;
    return accepted ? 0 : 83;
}

std::uint32_t stop_map_position(AutoMovePacket& p,Guard& guard) {
    p.stage=23;
    if (p.plan || p.flag_enable || p.flag_only
        || !masked_code(guard,GAME_RVA(map_position_stop),map_position_stop_bytes,map_position_stop_rel)) return 80;
    std::uint8_t state=0;
    if (!read_self(p.action.pawn.address+0x1760,state) || (state!=0 && state!=1 && state!=2)) return 78;
    ObjectRef source{};std::uint8_t pending=0;
    if (!guard.macro_source(source) || !read_self(source.address+0x5a0,pending) || pending>1) return 80;
    if (pending && !masked_code(guard,GAME_RVA(map_manager_cancel),map_manager_cancel_bytes,map_manager_cancel_rel)) return 80;
    if (!p.execute) return 0;
    if (pending) {
        using Cancel=void (__fastcall *)(void*,std::uint8_t,bool);
        reinterpret_cast<Cancel>(guard.base+GAME_RVA(map_manager_cancel))(reinterpret_cast<void*>(source.address),0,false);
        if (!read_self(source.address+0x5a0,pending) || pending!=0) return 84;
    }
    if (!read_self(p.action.pawn.address+0x1760,state) || (state!=0 && state!=1 && state!=2)) return 78;
    if (state!=0) {
        using Stop=void (__fastcall *)(void*,std::uint8_t,bool,bool,bool);
        reinterpret_cast<Stop>(guard.base+GAME_RVA(map_position_stop))(reinterpret_cast<void*>(p.action.pawn.address),0,false,false,false);
    }
    ++p.action.calls;p.stage=24;
    if (!read_self(p.action.pawn.address+0x1760,state) || state!=0) return 81;
    return 0;
}

std::uint32_t run_auto_move(AutoMovePacket& p) {
    p.stage=1;if (p.action.mode!=8 || p.execute>1 || lease.active) return 60;
    Guard guard{p.action,0,0,0,0,0,0};
    p.stage=2;if (!guard.all()) { p.action.failure_stage=guard.stage;return 61; }
    if (p.map_mode==5) return run_map_manager(p,guard);
    if (p.map_mode==3) return stop_map_position(p,guard);
    if (p.map_mode==2 || p.map_mode==4) return run_map_position(p,guard);
    p.stage=3;if (!move_to_location_code(guard)) return 62;
    // The two helpers the function uses read these cached components of the character.
    std::uint64_t pathfind=0,following=0;
    p.stage=4;if (!read_self(p.action.pawn.address+0xd20,pathfind) || !pathfind || !guard.strong(pathfind)
        || !guard.type(pathfind,"AionPathFindComponent")) return 63;
    p.stage=5;if (!read_self(p.action.pawn.address+0xd28,following) || (following && !guard.type(following,"AionPathFollowingComponent"))) return 64;
    p.stage=6;
    for (double v:p.goal) if (!std::isfinite(v) || std::fabs(v)>10000000.0) return 65;
    ObjectRef source{};std::uint32_t active=0;
    p.stage=7;if (!guard.macro_source(source) || !guard.macro_state(source,active) || active!=0) return 66;
    p.stage=8;
    // Same value the world-map right-click leaves in the character's auto-move mode (+0x1881).
    p.stage=9;if (p.map_mode>1 || p.plan>1 || (p.plan && p.map_mode)) return 67;
    if (p.plan && (!following || !masked_code(guard,GAME_RVA(stop_move),stop_move_bytes,stop_move_rel))) return 70;
    std::uint64_t movement=0;
    if (p.flag_enable) {
        std::uint64_t klass=0;std::uint32_t size=0;std::uint8_t byte=0;
        if (p.flag_enable>1 || p.flag_value>1 || p.flag_only>1 || !p.flag_mask || (p.flag_mask&(p.flag_mask-1))
            || !read_self(p.action.pawn.address+968,movement) || !movement || !guard.strong(movement)
            || !guard.type(movement,"AionCharMovementComponent") || !read_self(movement+16,klass)
            || !read_self(klass+88,size) || p.flag_offset<0x30 || p.flag_offset>=size
            || !read_self(movement+p.flag_offset,byte)) return 74;
        p.flag_before=byte;
    }
    std::uint8_t mode_before=0;
    if (!read_self(p.action.pawn.address+0x1881,mode_before)) return 68;
    p.mode_before=mode_before;
    if (p.execute && p.flag_enable) {
        std::uint8_t byte=p.flag_value ? static_cast<std::uint8_t>(p.flag_before|p.flag_mask) : static_cast<std::uint8_t>(p.flag_before&~p.flag_mask);
        SIZE_T written=0;
        if (!WriteProcessMemory(GetCurrentProcess(),reinterpret_cast<LPVOID>(movement+p.flag_offset),&byte,1,&written) || written!=1) return 75;
        p.flag_after=byte;
        if (p.flag_only) { ++p.action.calls;return 0; }
    }
    if (p.execute) {
        if (p.map_mode) {
            std::uint8_t map_mode=4;SIZE_T written=0;
            if (!WriteProcessMemory(GetCurrentProcess(),reinterpret_cast<LPVOID>(p.action.pawn.address+0x1881),&map_mode,1,&written) || written!=1) return 69;
        }
        struct Vector { double x,y,z; } goal{p.goal[0],p.goal[1],p.goal[2]};
        using MoveToLocation=void (__fastcall *)(void*,const Vector*);
        reinterpret_cast<MoveToLocation>(guard.base+GAME_RVA(move_to_location))(reinterpret_cast<void*>(p.action.pawn.address),&goal);
        ++p.action.calls;
        if (p.plan) {
            // Route object the following component received (data +0x28, count +0x30, 48-byte points).
            std::uint64_t path=0,data=0;std::int32_t count=0;
            std::uint32_t result=0;
            if (!read_self(following+0x118,path) || !path || !read_self(path+0x28,data) || !read_self(path+0x30,count)
                || count<1 || count>4096 || !data) result=71;
            else {
                p.path_object=path;p.point_count=static_cast<std::uint32_t>(count);
                for (std::int32_t i=0;i<count && i<64;++i) {
                    double xyz[3]{};
                    if (!read_bytes(data+48*static_cast<std::uint64_t>(i),xyz,sizeof(xyz))) { result=72;break; }
                    for (int k=0;k<3;++k) p.points[i][k]=xyz[k];
                }
            }
            // Cancel immediately, exactly like the component's own tick does before re-pathing.
            std::uint32_t reason=0;
            if (!GAME_RVA(stop_reason_global) || !read_self(guard.base+GAME_RVA(stop_reason_global),reason)) return 73;   // 0 = nao verificado nesta versao
            using StopMove=bool (__fastcall *)(void*,std::uint16_t,std::uint32_t,bool);
            reinterpret_cast<StopMove>(guard.base+GAME_RVA(stop_move))(reinterpret_cast<void*>(pathfind),0x80,reason,false);
            ++p.action.calls;
            if (result) return result;
        }
    }
    return 0;
}

extern "C" __declspec(dllexport) LRESULT CALLBACK AionAutoMoveProbeHook(int code,WPARAM removed,LPARAM data) {
    if (code>=0 && removed==PM_REMOVE && data) {
        const auto* message=reinterpret_cast<const MSG*>(data);
        const auto identifier=RegisterWindowMessageW(L"AionRebuild.AutoMove.v1");
        if (identifier && message->message==identifier && message->wParam) {
            const auto nonce=static_cast<std::uint64_t>(message->wParam);
            wchar_t name[96]{};
            const auto length=std::swprintf(name,96,L"Local\\AionRebuildAutoMove-v1-%08lx-%016llx",
                static_cast<unsigned long>(GetCurrentProcessId()),static_cast<unsigned long long>(nonce));
            if (length>0) {
                const auto mapping=OpenFileMappingW(FILE_MAP_READ|FILE_MAP_WRITE,FALSE,name);
                if (mapping) {
                    auto* p=static_cast<AutoMovePacket*>(MapViewOfFile(mapping,FILE_MAP_READ|FILE_MAP_WRITE,0,0,sizeof(AutoMovePacket)));
                    if (p) {
                        auto& header=p->action.header;
                        if (header.magic==AUTO_MOVE_MAGIC && header.version==1 && header.size==sizeof(AutoMovePacket)
                            && header.nonce==nonce && InterlockedCompareExchange(&header.state,2,1)==1) {
                            auto result=validate(header);
                            if (!result) result=run_auto_move(*p);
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
