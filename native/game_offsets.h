// Enderecos do jogo lidos em tempo de execucao de "game_offsets.txt" (mesma pasta da DLL).
// Gerado pelo botao "Sincronizar com a versao do jogo"; sem o arquivo, usa o valor compilado.
// Nunca e confiado sozinho: todo endereco continua conferido pelos bytes mascarados do codigo.
#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdint>
#include <cstring>

inline std::uint64_t game_offset(const char* name, std::uint64_t fallback) {
    HMODULE self = nullptr;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                            reinterpret_cast<LPCWSTR>(&game_offset), &self)) return fallback;
    wchar_t path[MAX_PATH]{};
    const DWORD length = GetModuleFileNameW(self, path, MAX_PATH);
    if (!length || length >= MAX_PATH - 32) return fallback;
    wchar_t* slash = wcsrchr(path, L'\\');
    if (!slash) return fallback;
    const wchar_t file[] = L"game_offsets.txt";
    if (static_cast<SIZE_T>(slash + 1 - path) + sizeof(file) / sizeof(wchar_t) > MAX_PATH) return fallback;
    std::memcpy(slash + 1, file, sizeof(file));
    HANDLE handle = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_EXISTING, 0, nullptr);
    if (handle == INVALID_HANDLE_VALUE) return fallback;
    char text[16384]{}; DWORD got = 0;
    const BOOL ok = ReadFile(handle, text, sizeof(text) - 1, &got, nullptr);
    CloseHandle(handle);
    if (!ok) return fallback;
    const SIZE_T name_length = std::strlen(name);
    for (char* line = text; line && *line;) {
        char* next = std::strchr(line, '\n');
        if (next) *next++ = 0;
        if (std::strncmp(line, name, name_length) == 0 && line[name_length] == '=') {
            std::uint64_t value = 0; bool digits = false;
            for (const char* c = line + name_length + 1; *c >= '0' && *c <= '9'; ++c) { value = value * 10 + static_cast<std::uint64_t>(*c - '0'); digits = true; }
            return digits ? value : fallback;
        }
        line = next;
    }
    return fallback;
}

#define GAME_RVA(n) game_offset(#n "_rva", n##_rva)
