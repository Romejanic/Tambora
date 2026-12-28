#pragma once
#ifdef _WIN32
#include <windows.h>
#include <string>

namespace tb::win {
// Keep renderer paths UTF-8 internally, including when Blender's extension
// directory is outside the system ANSI code page.
inline std::string utf8(const std::wstring& s) {
    const int size = WideCharToMultiByte(CP_UTF8, 0, s.data(), int(s.size()), nullptr, 0, nullptr, nullptr);
    std::string result(size, '\0');
    if (size) WideCharToMultiByte(CP_UTF8, 0, s.data(), int(s.size()), result.data(), size, nullptr, nullptr);
    return result;
}

inline std::wstring wide(const std::string& s) {
    const int size = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s.data(), int(s.size()), nullptr, 0);
    std::wstring result(size, L'\0');
    if (size) MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s.data(), int(s.size()), result.data(), size);
    return result;
}

inline std::string environment(const wchar_t* name) {
    const DWORD size = GetEnvironmentVariableW(name, nullptr, 0);
    if (!size) return {};
    std::wstring value(size, L'\0');
    const DWORD n = GetEnvironmentVariableW(name, value.data(), size);
    if (n >= size) return {};
    value.resize(n);
    return utf8(value);
}

inline std::string moduleDirectory() {
    HMODULE self;
    static const int anchor = 0;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                            reinterpret_cast<LPCWSTR>(&anchor), &self)) return {};
    std::wstring path(32768, L'\0');
    const DWORD n = GetModuleFileNameW(self, path.data(), DWORD(path.size()));
    if (!n || n >= path.size()) return {};
    path.resize(n);
    return utf8(path.substr(0, path.find_last_of(L"\\/") + 1));
}
} // namespace tb::win
#endif
