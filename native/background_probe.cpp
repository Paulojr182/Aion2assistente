// Independent Windows game-thread delivery probe. No game calls or input.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdint>
#include <cwchar>

constexpr std::uint64_t MAGIC = 0x3145424f52504941ULL;
constexpr wchar_t MESSAGE_NAME[] = L"AionRebuild.ReadOnlyProbe.v1";
struct alignas(8) Packet {
    std::uint64_t magic;
    std::uint32_t version, size;
    volatile LONG state;
    std::uint32_t expected_pid, expected_tid, result;
    std::uint64_t nonce, expiry, expected_birth, expected_base, expected_image_size;
    std::uint64_t observed_birth, observed_base, observed_image_size;
    std::uint32_t observed_pid, observed_tid;
};
static_assert(sizeof(Packet)==104,"Packet ABI must match Python");

template<class T> bool read_self(std::uintptr_t address,T& value) {
    SIZE_T count=0;
    return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<LPCVOID>(address),&value,sizeof(T),&count)
        && count==sizeof(T);
}

std::uint32_t validate(Packet& packet) {
    packet.observed_pid=GetCurrentProcessId();packet.observed_tid=GetCurrentThreadId();
    if (packet.expected_pid!=packet.observed_pid) return 3;
    if (packet.expected_tid!=packet.observed_tid) return 4;
    const auto now=GetTickCount64();
    if (packet.expiry<now || packet.expiry-now>5000) return 2;
    FILETIME creation{},exit{},kernel{},user{};
    if (!GetProcessTimes(GetCurrentProcess(),&creation,&exit,&kernel,&user)) return 5;
    packet.observed_birth=(static_cast<std::uint64_t>(creation.dwHighDateTime)<<32)|creation.dwLowDateTime;
    if (packet.observed_birth!=packet.expected_birth) return 5;
    const auto base=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    packet.observed_base=base;
    IMAGE_DOS_HEADER dos{};IMAGE_NT_HEADERS64 nt{};
    if (!read_self(base,dos) || dos.e_magic!=IMAGE_DOS_SIGNATURE || dos.e_lfanew<64 || dos.e_lfanew>4096
        || !read_self(base+static_cast<std::uintptr_t>(dos.e_lfanew),nt)
        || nt.Signature!=IMAGE_NT_SIGNATURE || nt.FileHeader.Machine!=IMAGE_FILE_MACHINE_AMD64
        || nt.OptionalHeader.Magic!=IMAGE_NT_OPTIONAL_HDR64_MAGIC) return 6;
    packet.observed_image_size=nt.OptionalHeader.SizeOfImage;
    if (base!=packet.expected_base || packet.observed_image_size!=packet.expected_image_size) return 6;
    return 0;
}

extern "C" __declspec(dllexport) LRESULT CALLBACK AionReadOnlyProbeHook(int code,WPARAM removed,LPARAM data) {
    if (code>=0 && removed==PM_REMOVE && data) {
        const auto* message=reinterpret_cast<const MSG*>(data);
        const UINT identifier=RegisterWindowMessageW(MESSAGE_NAME);
        if (identifier && message->message==identifier && message->wParam) {
            const auto nonce=static_cast<std::uint64_t>(message->wParam);
            wchar_t name[96]{};
            const int length=std::swprintf(name,96,L"Local\\AionRebuildProbe-v1-%08lx-%016llx",
                static_cast<unsigned long>(GetCurrentProcessId()),static_cast<unsigned long long>(nonce));
            if (length>0) {
                HANDLE mapping=OpenFileMappingW(FILE_MAP_READ|FILE_MAP_WRITE,FALSE,name);
                if (mapping) {
                    auto* packet=static_cast<Packet*>(MapViewOfFile(mapping,FILE_MAP_READ|FILE_MAP_WRITE,0,0,sizeof(Packet)));
                    if (packet) {
                        if (packet->magic==MAGIC && packet->version==1 && packet->size==sizeof(Packet)
                            && packet->nonce==nonce && InterlockedCompareExchange(&packet->state,2,1)==1) {
                            packet->result=validate(*packet);
                            InterlockedExchange(&packet->state,3);
                        }
                        UnmapViewOfFile(packet);
                    }
                    CloseHandle(mapping);
                }
            }
        }
    }
    return CallNextHookEx(nullptr,code,removed,data);
}

BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {
    if (reason==DLL_PROCESS_ATTACH) DisableThreadLibraryCalls(module);
    return TRUE;
}
