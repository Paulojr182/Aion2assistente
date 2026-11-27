// Hidden, owned test process for the read-only Windows hook roundtrip.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdio>

LRESULT CALLBACK WindowProcedure(HWND window,UINT message,WPARAM wparam,LPARAM lparam) {
    if (message==WM_TIMER) { PostQuitMessage(0);return 0; }
    return DefWindowProcW(window,message,wparam,lparam);
}

int main() {
    const auto module=GetModuleHandleW(nullptr);
    WNDCLASSW klass{};klass.lpfnWndProc=WindowProcedure;klass.hInstance=module;
    klass.lpszClassName=L"AionRebuildReadOnlyProbeTest";
    if (!RegisterClassW(&klass)) return 1;
    HWND window=CreateWindowExW(0,klass.lpszClassName,L"Read-only probe test",0,0,0,0,0,HWND_MESSAGE,nullptr,module,nullptr);
    if (!window) return 2;
    if (!SetTimer(window,1,10000,nullptr)) return 3;
    FILETIME creation{},exit{},kernel{},user{};
    if (!GetProcessTimes(GetCurrentProcess(),&creation,&exit,&kernel,&user)) return 4;
    const auto birth=(static_cast<unsigned long long>(creation.dwHighDateTime)<<32)|creation.dwLowDateTime;
    const auto* dos=reinterpret_cast<const IMAGE_DOS_HEADER*>(module);
    const auto* nt=reinterpret_cast<const IMAGE_NT_HEADERS64*>(reinterpret_cast<const BYTE*>(module)+dos->e_lfanew);
    std::printf("%lu %lu %llu %llu %llu %lu\n",static_cast<unsigned long>(GetCurrentProcessId()),
        static_cast<unsigned long>(GetCurrentThreadId()),static_cast<unsigned long long>(reinterpret_cast<UINT_PTR>(window)),
        birth,static_cast<unsigned long long>(reinterpret_cast<UINT_PTR>(module)),
        static_cast<unsigned long>(nt->OptionalHeader.SizeOfImage));
    std::fflush(stdout);
    MSG message{};
    while (GetMessageW(&message,nullptr,0,0)>0) { TranslateMessage(&message);DispatchMessageW(&message); }
    DestroyWindow(window);UnregisterClassW(klass.lpszClassName,module);return 0;
}
