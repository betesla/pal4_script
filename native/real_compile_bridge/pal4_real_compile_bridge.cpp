#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <cstdint>
#include <cstdio>
#include <map>
#include <sstream>
#include <string>
#include <vector>

namespace {

constexpr uintptr_t kExpectedImageBase = 0x400000u;
constexpr uintptr_t kRvaGIsCsbMode = 0x8C27FCu - kExpectedImageBase;
constexpr uintptr_t kRvaPalScriptExeGetInstance = 0x600110u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptInitialize = 0x670000u - kExpectedImageBase;
constexpr uintptr_t kRvaCleanupAllScripts = 0x6700E0u - kExpectedImageBase;
constexpr uintptr_t kRvaCreateScriptInterpreter = 0x7DE4C0u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptObjectInitialize = 0x7DE7D0u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptCompileModuleAddSource = 0x7E5770u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptExecuteModule = 0x7E57E0u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptHandleExecutionException = 0x7DE860u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptGetFunctionName = 0x7DE470u - kExpectedImageBase;
constexpr uintptr_t kRvaExceptionWhat = 0x7DE450u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptReleaseException = 0x7DE5D0u - kExpectedImageBase;
constexpr uintptr_t kScriptContextOffset = 0x54u;
constexpr DWORD kDefaultDelayMs = 1500;

using PalScriptExeGetInstanceFn = void *(__cdecl *)();
using ScriptInitializeFn = int (__cdecl *)();
using CleanupAllScriptsFn = int (__cdecl *)();
using CreateScriptInterpreterFn = void *(__cdecl *)(int, char *, char *, char *, int, int);
using ScriptObjectInitializeFn = int (__thiscall *)(void *, int (__stdcall *)(unsigned int), int);
using ScriptCompileModuleAddSourceFn = int (__thiscall *)(void *, char *, const void *, char *, int, int, char);
using ScriptGetFunctionCountFn = int (__thiscall *)(void *, char *);
using ScriptFindFunctionByNameFn = int (__thiscall *)(void *, char *, char *);
using ScriptHandleExecutionExceptionFn = char (__thiscall *)(void *, void *);
using ScriptGetFunctionNameFn = char *(__thiscall *)(void *);
using ExceptionWhatFn = const char *(__thiscall *)(void *);
using ScriptReleaseExceptionFn = int (__cdecl *)(void *);

struct Request {
    std::string command = "probe";
    DWORD delay_ms = kDefaultDelayMs;
    bool force_cs_mode = false;
    bool call_pal_script_exe_get_instance = true;
    bool call_script_initialize = false;
    bool cleanup_scripts = false;
    std::string file_path;
    std::string module_name;
    std::string script_path;
    std::string script_full_path;
    std::string script_name;
};

std::wstring GetEnvValue(const wchar_t *name) {
    DWORD needed = GetEnvironmentVariableW(name, nullptr, 0);
    if (needed == 0) {
        return std::wstring();
    }
    std::wstring value(needed, L'\0');
    DWORD written = GetEnvironmentVariableW(name, value.data(), needed);
    if (written == 0) {
        return std::wstring();
    }
    value.resize(written);
    return value;
}

std::string WideToUtf8(const std::wstring &input) {
    if (input.empty()) {
        return std::string();
    }
    int needed = WideCharToMultiByte(CP_UTF8, 0, input.c_str(), static_cast<int>(input.size()), nullptr, 0, nullptr, nullptr);
    std::string output(needed, '\0');
    WideCharToMultiByte(CP_UTF8, 0, input.c_str(), static_cast<int>(input.size()), output.data(), needed, nullptr, nullptr);
    return output;
}

std::string Trim(const std::string &value) {
    const auto is_space = [](unsigned char ch) { return ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n'; };
    size_t start = 0;
    while (start < value.size() && is_space(static_cast<unsigned char>(value[start]))) {
        ++start;
    }
    size_t end = value.size();
    while (end > start && is_space(static_cast<unsigned char>(value[end - 1]))) {
        --end;
    }
    return value.substr(start, end - start);
}

bool ParseBool(const std::string &value) {
    std::string lowered = value;
    std::transform(lowered.begin(), lowered.end(), lowered.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return lowered == "1" || lowered == "true" || lowered == "yes" || lowered == "on";
}

std::map<std::string, std::string> ParseKeyValueText(const std::string &text) {
    std::map<std::string, std::string> values;
    std::istringstream stream(text);
    std::string line;
    while (std::getline(stream, line)) {
        const std::string trimmed = Trim(line);
        if (trimmed.empty() || trimmed[0] == '#') {
            continue;
        }
        const size_t eq = trimmed.find('=');
        if (eq == std::string::npos) {
            continue;
        }
        values.emplace(Trim(trimmed.substr(0, eq)), Trim(trimmed.substr(eq + 1)));
    }
    return values;
}

bool ReadFileBytes(const std::wstring &path, std::string *out) {
    HANDLE handle = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (handle == INVALID_HANDLE_VALUE) {
        return false;
    }
    LARGE_INTEGER size = {};
    if (!GetFileSizeEx(handle, &size) || size.QuadPart < 0) {
        CloseHandle(handle);
        return false;
    }
    std::string data(static_cast<size_t>(size.QuadPart), '\0');
    DWORD read = 0;
    bool ok = true;
    if (!data.empty()) {
        ok = ReadFile(handle, data.data(), static_cast<DWORD>(data.size()), &read, nullptr) != FALSE;
        if (ok) {
            data.resize(read);
        }
    }
    CloseHandle(handle);
    if (!ok) {
        return false;
    }
    *out = std::move(data);
    return true;
}

bool WriteUtf8File(const std::wstring &path, const std::string &text) {
    HANDLE handle = CreateFileW(path.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (handle == INVALID_HANDLE_VALUE) {
        return false;
    }
    DWORD written = 0;
    const BOOL ok = WriteFile(handle, text.data(), static_cast<DWORD>(text.size()), &written, nullptr);
    CloseHandle(handle);
    return ok != FALSE && written == text.size();
}

std::string JsonEscape(const std::string &value) {
    std::ostringstream out;
    for (unsigned char ch : value) {
        switch (ch) {
        case '\\':
            out << "\\\\";
            break;
        case '"':
            out << "\\\"";
            break;
        case '\r':
            out << "\\r";
            break;
        case '\n':
            out << "\\n";
            break;
        case '\t':
            out << "\\t";
            break;
        default:
            if (ch < 0x20 || ch >= 0x80) {
                char buffer[7] = {};
                std::snprintf(buffer, sizeof(buffer), "\\u%04X", static_cast<unsigned int>(ch));
                out << buffer;
            } else {
                out << static_cast<char>(ch);
            }
            break;
        }
    }
    return out.str();
}

std::string HexString(uintptr_t value) {
    std::ostringstream out;
    out << "0x" << std::hex << std::uppercase << value;
    return out.str();
}

Request LoadRequest(const std::wstring &request_path) {
    Request request;
    std::string text;
    if (!ReadFileBytes(request_path, &text)) {
        return request;
    }
    const auto values = ParseKeyValueText(text);
    if (const auto it = values.find("command"); it != values.end()) {
        request.command = it->second;
    }
    if (const auto it = values.find("delay_ms"); it != values.end()) {
        request.delay_ms = static_cast<DWORD>(std::strtoul(it->second.c_str(), nullptr, 10));
    }
    if (const auto it = values.find("force_cs_mode"); it != values.end()) {
        request.force_cs_mode = ParseBool(it->second);
    }
    if (const auto it = values.find("call_pal_script_exe_get_instance"); it != values.end()) {
        request.call_pal_script_exe_get_instance = ParseBool(it->second);
    }
    if (const auto it = values.find("call_script_initialize"); it != values.end()) {
        request.call_script_initialize = ParseBool(it->second);
    }
    if (const auto it = values.find("cleanup_scripts"); it != values.end()) {
        request.cleanup_scripts = ParseBool(it->second);
    }
    if (const auto it = values.find("file_path"); it != values.end()) {
        request.file_path = it->second;
    }
    if (const auto it = values.find("module_name"); it != values.end()) {
        request.module_name = it->second;
    }
    if (const auto it = values.find("script_path"); it != values.end()) {
        request.script_path = it->second;
    }
    if (const auto it = values.find("script_full_path"); it != values.end()) {
        request.script_full_path = it->second;
    }
    if (const auto it = values.find("script_name"); it != values.end()) {
        request.script_name = it->second;
    }
    return request;
}

uintptr_t ResolveAddress(HMODULE module, uintptr_t rva) {
    return reinterpret_cast<uintptr_t>(module) + rva;
}

bool TryCallPalScriptExeGetInstance(uintptr_t fn_addr, uintptr_t *result_ptr, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<PalScriptExeGetInstanceFn>(fn_addr);
        *result_ptr = reinterpret_cast<uintptr_t>(fn());
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result_ptr = 0;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryCallScriptInitialize(uintptr_t fn_addr, int *result, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptInitializeFn>(fn_addr);
        *result = fn();
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = 0;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryCallCleanupScripts(uintptr_t fn_addr, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<CleanupAllScriptsFn>(fn_addr);
        fn();
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryCreateScriptInterpreter(
    uintptr_t fn_addr,
    int script_type,
    char *script_path,
    char *script_full_path,
    char *script_name,
    int context_param,
    int callback_func,
    uintptr_t *interpreter_ptr,
    DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<CreateScriptInterpreterFn>(fn_addr);
        *interpreter_ptr = reinterpret_cast<uintptr_t>(
            fn(script_type, script_path, script_full_path, script_name, context_param, callback_func));
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *interpreter_ptr = 0;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryScriptObjectInitialize(uintptr_t fn_addr, uintptr_t script_context_ptr, int *result, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptObjectInitializeFn>(fn_addr);
        *result = fn(reinterpret_cast<void *>(script_context_ptr), nullptr, 0);
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = 0;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryScriptCompileModuleAddSource(
    uintptr_t fn_addr,
    uintptr_t engine_ptr,
    char *module_name,
    const void *source_label,
    char *source_text,
    int source_len,
    int base_line,
    char copy_flag,
    int *result,
    DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptCompileModuleAddSourceFn>(fn_addr);
        *result = fn(reinterpret_cast<void *>(engine_ptr), module_name, source_label, source_text, source_len, base_line, copy_flag);
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = 0;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryScriptGetFunctionCount(uintptr_t fn_addr, uintptr_t engine_ptr, char *module_name, int *result, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptGetFunctionCountFn>(fn_addr);
        *result = fn(reinterpret_cast<void *>(engine_ptr), module_name);
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = 0;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryScriptFindFunctionByName(uintptr_t fn_addr, uintptr_t engine_ptr, char *module_name, char *function_name, int *result, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptFindFunctionByNameFn>(fn_addr);
        *result = fn(reinterpret_cast<void *>(engine_ptr), module_name, function_name);
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = 0;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryScriptExecuteModule(uintptr_t fn_addr, uintptr_t engine_ptr, char *module_name, void *error_mgr, int *result, DWORD *seh_code) {
    __try {
        int local_result = 0;
        __asm {
            push error_mgr
            push module_name
            mov ecx, engine_ptr
            fldz
            call fn_addr
            mov local_result, eax
        }
        *result = local_result;
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = 0;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryHandleExecutionException(uintptr_t fn_addr, uintptr_t script_context_ptr, uintptr_t interpreter_ptr, char *result, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptHandleExecutionExceptionFn>(fn_addr);
        *result = fn(reinterpret_cast<void *>(script_context_ptr), reinterpret_cast<void *>(interpreter_ptr));
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = 0;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryGetFunctionName(uintptr_t fn_addr, uintptr_t interpreter_ptr, const char **result, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptGetFunctionNameFn>(fn_addr);
        *result = fn(reinterpret_cast<void *>(interpreter_ptr));
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryGetExceptionMessage(uintptr_t fn_addr, uintptr_t interpreter_ptr, const char **result, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ExceptionWhatFn>(fn_addr);
        *result = fn(reinterpret_cast<void *>(interpreter_ptr));
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result = nullptr;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryReleaseException(uintptr_t fn_addr, uintptr_t interpreter_ptr, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptReleaseExceptionFn>(fn_addr);
        fn(reinterpret_cast<void *>(interpreter_ptr));
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *seh_code = GetExceptionCode();
        return false;
    }
}

std::string NullToEmpty(const char *value) {
    return value ? std::string(value) : std::string();
}

std::string BuildProbeResponse(const Request &request, HMODULE module_base) {
    const uintptr_t base = reinterpret_cast<uintptr_t>(module_base);
    const uintptr_t g_is_csb_mode_addr = ResolveAddress(module_base, kRvaGIsCsbMode);
    const uintptr_t pal_script_exe_get_instance_addr = ResolveAddress(module_base, kRvaPalScriptExeGetInstance);
    const uintptr_t script_initialize_addr = ResolveAddress(module_base, kRvaScriptInitialize);
    const uintptr_t cleanup_scripts_addr = ResolveAddress(module_base, kRvaCleanupAllScripts);

    const int g_is_csb_mode_before = *reinterpret_cast<volatile int *>(g_is_csb_mode_addr);
    int g_is_csb_mode_after = g_is_csb_mode_before;
    if (request.force_cs_mode) {
        *reinterpret_cast<volatile int *>(g_is_csb_mode_addr) = 0;
        g_is_csb_mode_after = *reinterpret_cast<volatile int *>(g_is_csb_mode_addr);
    }

    bool pal_get_ok = false;
    DWORD pal_get_seh = 0;
    uintptr_t pal_script_exe_ptr = 0;
    uintptr_t script_context_ptr = 0;
    uintptr_t script_context_field1 = 0;
    uintptr_t script_context_field2 = 0;
    if (request.call_pal_script_exe_get_instance) {
        pal_get_ok = TryCallPalScriptExeGetInstance(pal_script_exe_get_instance_addr, &pal_script_exe_ptr, &pal_get_seh);
        if (pal_script_exe_ptr != 0) {
            script_context_ptr = pal_script_exe_ptr + kScriptContextOffset;
            script_context_field1 = *reinterpret_cast<volatile uintptr_t *>(script_context_ptr + 4);
            script_context_field2 = *reinterpret_cast<volatile uintptr_t *>(script_context_ptr + 8);
        }
    }

    bool script_initialize_ok = false;
    DWORD script_initialize_seh = 0;
    int script_initialize_result = 0;
    if (request.call_script_initialize) {
        script_initialize_ok = TryCallScriptInitialize(script_initialize_addr, &script_initialize_result, &script_initialize_seh);
    }

    bool cleanup_ok = false;
    DWORD cleanup_seh = 0;
    if (request.cleanup_scripts) {
        cleanup_ok = TryCallCleanupScripts(cleanup_scripts_addr, &cleanup_seh);
    }

    std::ostringstream out;
    out << "{\n";
    out << "  \"status\": \"ok\",\n";
    out << "  \"command\": \"" << JsonEscape(request.command) << "\",\n";
    out << "  \"pid\": " << GetCurrentProcessId() << ",\n";
    out << "  \"module_base\": \"" << HexString(base) << "\",\n";
    out << "  \"image_base_expected\": \"" << HexString(kExpectedImageBase) << "\",\n";
    out << "  \"g_is_csb_mode_addr\": \"" << HexString(g_is_csb_mode_addr) << "\",\n";
    out << "  \"g_is_csb_mode_before\": " << g_is_csb_mode_before << ",\n";
    out << "  \"g_is_csb_mode_after\": " << g_is_csb_mode_after << ",\n";
    out << "  \"force_cs_mode_applied\": " << (request.force_cs_mode ? "true" : "false") << ",\n";
    out << "  \"pal_script_exe_get_instance_addr\": \"" << HexString(pal_script_exe_get_instance_addr) << "\",\n";
    out << "  \"pal_script_exe_get_instance_called\": " << (request.call_pal_script_exe_get_instance ? "true" : "false") << ",\n";
    out << "  \"pal_script_exe_get_instance_ok\": " << (pal_get_ok ? "true" : "false") << ",\n";
    out << "  \"pal_script_exe_get_instance_seh\": " << pal_get_seh << ",\n";
    out << "  \"pal_script_exe_ptr\": \"" << HexString(pal_script_exe_ptr) << "\",\n";
    out << "  \"script_context_ptr\": \"" << HexString(script_context_ptr) << "\",\n";
    out << "  \"script_context_field1\": \"" << HexString(script_context_field1) << "\",\n";
    out << "  \"script_context_field2\": \"" << HexString(script_context_field2) << "\",\n";
    out << "  \"script_initialize_addr\": \"" << HexString(script_initialize_addr) << "\",\n";
    out << "  \"script_initialize_called\": " << (request.call_script_initialize ? "true" : "false") << ",\n";
    out << "  \"script_initialize_ok\": " << (script_initialize_ok ? "true" : "false") << ",\n";
    out << "  \"script_initialize_result\": " << script_initialize_result << ",\n";
    out << "  \"script_initialize_seh\": " << script_initialize_seh << ",\n";
    out << "  \"cleanup_scripts_addr\": \"" << HexString(cleanup_scripts_addr) << "\",\n";
    out << "  \"cleanup_scripts_called\": " << (request.cleanup_scripts ? "true" : "false") << ",\n";
    out << "  \"cleanup_scripts_ok\": " << (cleanup_ok ? "true" : "false") << ",\n";
    out << "  \"cleanup_scripts_seh\": " << cleanup_seh << "\n";
    out << "}\n";
    return out.str();
}

std::string BuildCompileCsEntryResponse(const Request &request, HMODULE module_base) {
    const uintptr_t base = reinterpret_cast<uintptr_t>(module_base);
    const uintptr_t g_is_csb_mode_addr = ResolveAddress(module_base, kRvaGIsCsbMode);
    const uintptr_t pal_script_exe_get_instance_addr = ResolveAddress(module_base, kRvaPalScriptExeGetInstance);
    const uintptr_t script_initialize_addr = ResolveAddress(module_base, kRvaScriptInitialize);
    const uintptr_t cleanup_scripts_addr = ResolveAddress(module_base, kRvaCleanupAllScripts);
    const uintptr_t create_interpreter_addr = ResolveAddress(module_base, kRvaCreateScriptInterpreter);
    const uintptr_t script_object_initialize_addr = ResolveAddress(module_base, kRvaScriptObjectInitialize);
    const uintptr_t script_get_function_count_addr = ResolveAddress(module_base, 0x7E59C0u - kExpectedImageBase);
    const uintptr_t script_find_function_by_name_addr = ResolveAddress(module_base, 0x7E59F0u - kExpectedImageBase);
    const uintptr_t handle_exception_addr = ResolveAddress(module_base, kRvaScriptHandleExecutionException);
    const uintptr_t get_function_name_addr = ResolveAddress(module_base, kRvaScriptGetFunctionName);
    const uintptr_t exception_what_addr = ResolveAddress(module_base, kRvaExceptionWhat);
    const uintptr_t release_exception_addr = ResolveAddress(module_base, kRvaScriptReleaseException);

    const int g_is_csb_mode_before = *reinterpret_cast<volatile int *>(g_is_csb_mode_addr);
    int g_is_csb_mode_after = g_is_csb_mode_before;
    if (request.force_cs_mode) {
        *reinterpret_cast<volatile int *>(g_is_csb_mode_addr) = 0;
        g_is_csb_mode_after = *reinterpret_cast<volatile int *>(g_is_csb_mode_addr);
    }

    DWORD script_initialize_seh = 0;
    int script_initialize_result = 0;
    const bool script_initialize_ok = TryCallScriptInitialize(script_initialize_addr, &script_initialize_result, &script_initialize_seh);

    DWORD pal_get_seh = 0;
    uintptr_t pal_script_exe_ptr = 0;
    const bool pal_get_ok = TryCallPalScriptExeGetInstance(pal_script_exe_get_instance_addr, &pal_script_exe_ptr, &pal_get_seh);
    const uintptr_t script_context_ptr = pal_script_exe_ptr ? (pal_script_exe_ptr + kScriptContextOffset) : 0;
    const uintptr_t script_context_field1_before = script_context_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_context_ptr + 4) : 0;
    const uintptr_t script_context_field2_before = script_context_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_context_ptr + 8) : 0;

    DWORD script_object_initialize_seh = 0;
    int script_object_initialize_result = 0;
    bool script_object_initialize_ok = false;
    bool script_object_initialize_called = false;
    if (script_context_ptr != 0) {
        if (script_context_field1_before != 0) {
            script_object_initialize_ok = true;
        } else {
            script_object_initialize_called = true;
            script_object_initialize_ok = TryScriptObjectInitialize(
                script_object_initialize_addr,
                script_context_ptr,
                &script_object_initialize_result,
                &script_object_initialize_seh);
        }
    }

    const uintptr_t script_context_field1_after = script_context_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_context_ptr + 4) : 0;
    const uintptr_t script_context_field2_after = script_context_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_context_ptr + 8) : 0;
    const uintptr_t engine_ptr = script_context_field1_after;

    DWORD create_seh = 0;
    uintptr_t interpreter_ptr = 0;
    const bool create_ok = TryCreateScriptInterpreter(
        create_interpreter_addr,
        0,
        const_cast<char *>(request.script_path.c_str()),
        const_cast<char *>(request.script_full_path.c_str()),
        const_cast<char *>(request.script_name.c_str()),
        reinterpret_cast<int>(request.file_path.c_str()),
        0,
        &interpreter_ptr,
        &create_seh);

    DWORD handle_seh = 0;
    char handle_result = 0;
    bool handle_ok = false;
    if (create_ok && interpreter_ptr != 0 && pal_get_ok && script_context_ptr != 0) {
        handle_ok = TryHandleExecutionException(handle_exception_addr, script_context_ptr, interpreter_ptr, &handle_result, &handle_seh);
    }

    DWORD function_name_seh = 0;
    const char *function_name_ptr = nullptr;
    bool function_name_ok = false;
    DWORD exception_message_seh = 0;
    const char *exception_message_ptr = nullptr;
    bool exception_message_ok = false;
    DWORD release_seh = 0;
    bool release_ok = false;

    if (handle_ok && handle_result != 0 && interpreter_ptr != 0) {
        function_name_ok = TryGetFunctionName(get_function_name_addr, interpreter_ptr, &function_name_ptr, &function_name_seh);
        exception_message_ok = TryGetExceptionMessage(exception_what_addr, interpreter_ptr, &exception_message_ptr, &exception_message_seh);
        release_ok = TryReleaseException(release_exception_addr, interpreter_ptr, &release_seh);
    }

    int function_count_script_path = 0;
    DWORD function_count_script_path_seh = 0;
    bool function_count_script_path_ok = false;
    if (engine_ptr != 0 && !request.script_path.empty()) {
        function_count_script_path_ok = TryScriptGetFunctionCount(
            script_get_function_count_addr,
            engine_ptr,
            const_cast<char *>(request.script_path.c_str()),
            &function_count_script_path,
            &function_count_script_path_seh);
    }

    int function_count_full_path = 0;
    DWORD function_count_full_path_seh = 0;
    bool function_count_full_path_ok = false;
    if (engine_ptr != 0 && !request.script_full_path.empty()) {
        function_count_full_path_ok = TryScriptGetFunctionCount(
            script_get_function_count_addr,
            engine_ptr,
            const_cast<char *>(request.script_full_path.c_str()),
            &function_count_full_path,
            &function_count_full_path_seh);
    }

    int find_function_index = 0;
    DWORD find_function_seh = 0;
    bool find_function_ok = false;
    if (engine_ptr != 0 && !request.script_full_path.empty() && !request.script_name.empty()) {
        find_function_ok = TryScriptFindFunctionByName(
            script_find_function_by_name_addr,
            engine_ptr,
            const_cast<char *>(request.script_full_path.c_str()),
            const_cast<char *>(request.script_name.c_str()),
            &find_function_index,
            &find_function_seh);
    }

    DWORD cleanup_seh = 0;
    const bool cleanup_ok = request.cleanup_scripts ? TryCallCleanupScripts(cleanup_scripts_addr, &cleanup_seh) : false;

    const bool compile_success =
        script_initialize_ok &&
        pal_get_ok &&
        script_object_initialize_ok &&
        create_ok &&
        interpreter_ptr != 0 &&
        handle_ok &&
        ((find_function_ok && find_function_index >= 0) || (function_count_full_path_ok && function_count_full_path > 0));

    std::ostringstream out;
    out << "{\n";
    out << "  \"status\": \"" << (compile_success ? "ok" : "error") << "\",\n";
    out << "  \"command\": \"" << JsonEscape(request.command) << "\",\n";
    out << "  \"pid\": " << GetCurrentProcessId() << ",\n";
    out << "  \"module_base\": \"" << HexString(base) << "\",\n";
    out << "  \"g_is_csb_mode_before\": " << g_is_csb_mode_before << ",\n";
    out << "  \"g_is_csb_mode_after\": " << g_is_csb_mode_after << ",\n";
    out << "  \"file_path\": \"" << JsonEscape(request.file_path) << "\",\n";
    out << "  \"script_path\": \"" << JsonEscape(request.script_path) << "\",\n";
    out << "  \"script_full_path\": \"" << JsonEscape(request.script_full_path) << "\",\n";
    out << "  \"script_name\": \"" << JsonEscape(request.script_name) << "\",\n";
    out << "  \"pal_script_exe_ptr\": \"" << HexString(pal_script_exe_ptr) << "\",\n";
    out << "  \"script_context_ptr\": \"" << HexString(script_context_ptr) << "\",\n";
    out << "  \"script_context_field1_before\": \"" << HexString(script_context_field1_before) << "\",\n";
    out << "  \"script_context_field2_before\": \"" << HexString(script_context_field2_before) << "\",\n";
    out << "  \"script_object_initialize_ok\": " << (script_object_initialize_ok ? "true" : "false") << ",\n";
    out << "  \"script_object_initialize_called\": " << (script_object_initialize_called ? "true" : "false") << ",\n";
    out << "  \"script_object_initialize_result\": " << script_object_initialize_result << ",\n";
    out << "  \"script_object_initialize_seh\": " << script_object_initialize_seh << ",\n";
    out << "  \"script_context_field1_after\": \"" << HexString(script_context_field1_after) << "\",\n";
    out << "  \"script_context_field2_after\": \"" << HexString(script_context_field2_after) << "\",\n";
    out << "  \"script_initialize_ok\": " << (script_initialize_ok ? "true" : "false") << ",\n";
    out << "  \"script_initialize_result\": " << script_initialize_result << ",\n";
    out << "  \"script_initialize_seh\": " << script_initialize_seh << ",\n";
    out << "  \"pal_script_exe_get_instance_ok\": " << (pal_get_ok ? "true" : "false") << ",\n";
    out << "  \"pal_script_exe_get_instance_seh\": " << pal_get_seh << ",\n";
    out << "  \"create_interpreter_ok\": " << (create_ok ? "true" : "false") << ",\n";
    out << "  \"create_interpreter_seh\": " << create_seh << ",\n";
    out << "  \"interpreter_ptr\": \"" << HexString(interpreter_ptr) << "\",\n";
    out << "  \"handle_execution_ok\": " << (handle_ok ? "true" : "false") << ",\n";
    out << "  \"handle_execution_result\": " << static_cast<int>(handle_result) << ",\n";
    out << "  \"handle_execution_seh\": " << handle_seh << ",\n";
    out << "  \"exception_function_name_ok\": " << (function_name_ok ? "true" : "false") << ",\n";
    out << "  \"exception_function_name_seh\": " << function_name_seh << ",\n";
    out << "  \"exception_function_name\": \"" << JsonEscape(NullToEmpty(function_name_ptr)) << "\",\n";
    out << "  \"exception_message_ok\": " << (exception_message_ok ? "true" : "false") << ",\n";
    out << "  \"exception_message_seh\": " << exception_message_seh << ",\n";
    out << "  \"exception_message\": \"" << JsonEscape(NullToEmpty(exception_message_ptr)) << "\",\n";
    out << "  \"engine_ptr\": \"" << HexString(engine_ptr) << "\",\n";
    out << "  \"function_count_script_path_ok\": " << (function_count_script_path_ok ? "true" : "false") << ",\n";
    out << "  \"function_count_script_path_seh\": " << function_count_script_path_seh << ",\n";
    out << "  \"function_count_script_path\": " << function_count_script_path << ",\n";
    out << "  \"function_count_full_path_ok\": " << (function_count_full_path_ok ? "true" : "false") << ",\n";
    out << "  \"function_count_full_path_seh\": " << function_count_full_path_seh << ",\n";
    out << "  \"function_count_full_path\": " << function_count_full_path << ",\n";
    out << "  \"find_function_ok\": " << (find_function_ok ? "true" : "false") << ",\n";
    out << "  \"find_function_seh\": " << find_function_seh << ",\n";
    out << "  \"find_function_index\": " << find_function_index << ",\n";
    out << "  \"release_exception_ok\": " << (release_ok ? "true" : "false") << ",\n";
    out << "  \"release_exception_seh\": " << release_seh << ",\n";
    out << "  \"cleanup_scripts_called\": " << (request.cleanup_scripts ? "true" : "false") << ",\n";
    out << "  \"cleanup_scripts_ok\": " << (cleanup_ok ? "true" : "false") << ",\n";
    out << "  \"cleanup_scripts_seh\": " << cleanup_seh << ",\n";
    out << "  \"compile_success\": " << (compile_success ? "true" : "false") << "\n";
    out << "}\n";
    return out.str();
}

std::string BuildCompileCsModuleResponse(const Request &request, HMODULE module_base) {
    const uintptr_t base = reinterpret_cast<uintptr_t>(module_base);
    const uintptr_t g_is_csb_mode_addr = ResolveAddress(module_base, kRvaGIsCsbMode);
    const uintptr_t pal_script_exe_get_instance_addr = ResolveAddress(module_base, kRvaPalScriptExeGetInstance);
    const uintptr_t script_initialize_addr = ResolveAddress(module_base, kRvaScriptInitialize);
    const uintptr_t cleanup_scripts_addr = ResolveAddress(module_base, kRvaCleanupAllScripts);
    const uintptr_t script_object_initialize_addr = ResolveAddress(module_base, kRvaScriptObjectInitialize);
    const uintptr_t script_compile_module_add_source_addr = ResolveAddress(module_base, kRvaScriptCompileModuleAddSource);
    const uintptr_t script_execute_module_addr = ResolveAddress(module_base, kRvaScriptExecuteModule);
    const uintptr_t script_get_function_count_addr = ResolveAddress(module_base, 0x7E59C0u - kExpectedImageBase);
    const uintptr_t script_find_function_by_name_addr = ResolveAddress(module_base, 0x7E59F0u - kExpectedImageBase);

    const int g_is_csb_mode_before = *reinterpret_cast<volatile int *>(g_is_csb_mode_addr);
    int g_is_csb_mode_after = g_is_csb_mode_before;
    if (request.force_cs_mode) {
        *reinterpret_cast<volatile int *>(g_is_csb_mode_addr) = 0;
        g_is_csb_mode_after = *reinterpret_cast<volatile int *>(g_is_csb_mode_addr);
    }

    std::string source_bytes;
    const bool source_loaded = ReadFileBytes(std::wstring(request.file_path.begin(), request.file_path.end()), &source_bytes);
    const int source_len = static_cast<int>(source_bytes.size());
    source_bytes.push_back('\0');

    DWORD script_initialize_seh = 0;
    int script_initialize_result = 0;
    const bool script_initialize_ok = TryCallScriptInitialize(script_initialize_addr, &script_initialize_result, &script_initialize_seh);

    DWORD pal_get_seh = 0;
    uintptr_t pal_script_exe_ptr = 0;
    const bool pal_get_ok = TryCallPalScriptExeGetInstance(pal_script_exe_get_instance_addr, &pal_script_exe_ptr, &pal_get_seh);
    const uintptr_t script_context_ptr = pal_script_exe_ptr ? (pal_script_exe_ptr + kScriptContextOffset) : 0;
    const uintptr_t script_context_field1_before = script_context_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_context_ptr + 4) : 0;
    const uintptr_t script_context_field2_before = script_context_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_context_ptr + 8) : 0;

    DWORD script_object_initialize_seh = 0;
    int script_object_initialize_result = 0;
    bool script_object_initialize_ok = false;
    bool script_object_initialize_called = false;
    if (script_context_ptr != 0) {
        if (script_context_field1_before != 0) {
            script_object_initialize_ok = true;
        } else {
            script_object_initialize_called = true;
            script_object_initialize_ok = TryScriptObjectInitialize(
                script_object_initialize_addr,
                script_context_ptr,
                &script_object_initialize_result,
                &script_object_initialize_seh);
        }
    }

    const uintptr_t engine_ptr = script_context_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_context_ptr + 4) : 0;
    const uintptr_t script_context_field2_after = script_context_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_context_ptr + 8) : 0;

    DWORD add_source_seh = 0;
    int add_source_result = 0;
    bool add_source_ok = false;
    if (source_loaded && engine_ptr != 0 && !request.module_name.empty()) {
        add_source_ok = TryScriptCompileModuleAddSource(
            script_compile_module_add_source_addr,
            engine_ptr,
            const_cast<char *>(request.module_name.c_str()),
            request.file_path.c_str(),
            source_bytes.data(),
            source_len,
            0,
            1,
            &add_source_result,
            &add_source_seh);
    }

    DWORD execute_module_seh = 0;
    int execute_module_result = 0;
    bool execute_module_ok = false;
    if (add_source_ok && engine_ptr != 0 && !request.module_name.empty()) {
        execute_module_ok = TryScriptExecuteModule(
            script_execute_module_addr,
            engine_ptr,
            const_cast<char *>(request.module_name.c_str()),
            nullptr,
            &execute_module_result,
            &execute_module_seh);
    }

    int function_count_module_name = 0;
    DWORD function_count_module_name_seh = 0;
    bool function_count_module_name_ok = false;
    if (engine_ptr != 0 && !request.module_name.empty()) {
        function_count_module_name_ok = TryScriptGetFunctionCount(
            script_get_function_count_addr,
            engine_ptr,
            const_cast<char *>(request.module_name.c_str()),
            &function_count_module_name,
            &function_count_module_name_seh);
    }

    int find_function_index = 0;
    DWORD find_function_seh = 0;
    bool find_function_ok = false;
    if (engine_ptr != 0 && !request.module_name.empty() && !request.script_name.empty()) {
        find_function_ok = TryScriptFindFunctionByName(
            script_find_function_by_name_addr,
            engine_ptr,
            const_cast<char *>(request.module_name.c_str()),
            const_cast<char *>(request.script_name.c_str()),
            &find_function_index,
            &find_function_seh);
    }

    DWORD cleanup_seh = 0;
    const bool cleanup_ok = request.cleanup_scripts ? TryCallCleanupScripts(cleanup_scripts_addr, &cleanup_seh) : false;

    const bool function_lookup_required = !request.script_name.empty();
    const bool compile_success =
        source_loaded &&
        script_initialize_ok &&
        pal_get_ok &&
        script_object_initialize_ok &&
        engine_ptr != 0 &&
        add_source_ok &&
        execute_module_ok &&
        execute_module_result >= 0 &&
        function_count_module_name_ok &&
        function_count_module_name > 0 &&
        (!function_lookup_required || (find_function_ok && find_function_index >= 0));

    std::ostringstream out;
    out << "{\n";
    out << "  \"status\": \"" << (compile_success ? "ok" : "error") << "\",\n";
    out << "  \"command\": \"" << JsonEscape(request.command) << "\",\n";
    out << "  \"pid\": " << GetCurrentProcessId() << ",\n";
    out << "  \"module_base\": \"" << HexString(base) << "\",\n";
    out << "  \"g_is_csb_mode_before\": " << g_is_csb_mode_before << ",\n";
    out << "  \"g_is_csb_mode_after\": " << g_is_csb_mode_after << ",\n";
    out << "  \"file_path\": \"" << JsonEscape(request.file_path) << "\",\n";
    out << "  \"module_name\": \"" << JsonEscape(request.module_name) << "\",\n";
    out << "  \"script_name\": \"" << JsonEscape(request.script_name) << "\",\n";
    out << "  \"source_loaded\": " << (source_loaded ? "true" : "false") << ",\n";
    out << "  \"source_length\": " << source_len << ",\n";
    out << "  \"pal_script_exe_ptr\": \"" << HexString(pal_script_exe_ptr) << "\",\n";
    out << "  \"script_context_ptr\": \"" << HexString(script_context_ptr) << "\",\n";
    out << "  \"script_context_field1_before\": \"" << HexString(script_context_field1_before) << "\",\n";
    out << "  \"script_context_field2_before\": \"" << HexString(script_context_field2_before) << "\",\n";
    out << "  \"script_object_initialize_ok\": " << (script_object_initialize_ok ? "true" : "false") << ",\n";
    out << "  \"script_object_initialize_called\": " << (script_object_initialize_called ? "true" : "false") << ",\n";
    out << "  \"script_object_initialize_result\": " << script_object_initialize_result << ",\n";
    out << "  \"script_object_initialize_seh\": " << script_object_initialize_seh << ",\n";
    out << "  \"engine_ptr\": \"" << HexString(engine_ptr) << "\",\n";
    out << "  \"script_context_field2_after\": \"" << HexString(script_context_field2_after) << "\",\n";
    out << "  \"script_initialize_ok\": " << (script_initialize_ok ? "true" : "false") << ",\n";
    out << "  \"script_initialize_result\": " << script_initialize_result << ",\n";
    out << "  \"script_initialize_seh\": " << script_initialize_seh << ",\n";
    out << "  \"pal_script_exe_get_instance_ok\": " << (pal_get_ok ? "true" : "false") << ",\n";
    out << "  \"pal_script_exe_get_instance_seh\": " << pal_get_seh << ",\n";
    out << "  \"add_source_ok\": " << (add_source_ok ? "true" : "false") << ",\n";
    out << "  \"add_source_result\": " << add_source_result << ",\n";
    out << "  \"add_source_seh\": " << add_source_seh << ",\n";
    out << "  \"execute_module_ok\": " << (execute_module_ok ? "true" : "false") << ",\n";
    out << "  \"execute_module_result\": " << execute_module_result << ",\n";
    out << "  \"execute_module_seh\": " << execute_module_seh << ",\n";
    out << "  \"function_count_module_name_ok\": " << (function_count_module_name_ok ? "true" : "false") << ",\n";
    out << "  \"function_count_module_name_seh\": " << function_count_module_name_seh << ",\n";
    out << "  \"function_count_module_name\": " << function_count_module_name << ",\n";
    out << "  \"find_function_ok\": " << (find_function_ok ? "true" : "false") << ",\n";
    out << "  \"find_function_seh\": " << find_function_seh << ",\n";
    out << "  \"find_function_index\": " << find_function_index << ",\n";
    out << "  \"cleanup_scripts_called\": " << (request.cleanup_scripts ? "true" : "false") << ",\n";
    out << "  \"cleanup_scripts_ok\": " << (cleanup_ok ? "true" : "false") << ",\n";
    out << "  \"cleanup_scripts_seh\": " << cleanup_seh << ",\n";
    out << "  \"compile_success\": " << (compile_success ? "true" : "false") << "\n";
    out << "}\n";
    return out.str();
}

DWORD WINAPI BridgeThread(void *) {
    const std::wstring request_path = GetEnvValue(L"PAL4_REAL_COMPILE_REQUEST");
    const std::wstring response_path = GetEnvValue(L"PAL4_REAL_COMPILE_RESPONSE");
    if (request_path.empty() || response_path.empty()) {
        return 0;
    }

    const Request request = LoadRequest(request_path);
    if (request.delay_ms > 0) {
        Sleep(request.delay_ms);
    }

    std::string response;
    if (request.command == "probe") {
        response = BuildProbeResponse(request, GetModuleHandleW(nullptr));
    } else if (request.command == "compile_cs_entry") {
        response = BuildCompileCsEntryResponse(request, GetModuleHandleW(nullptr));
    } else if (request.command == "compile_cs_module") {
        response = BuildCompileCsModuleResponse(request, GetModuleHandleW(nullptr));
    } else {
        std::ostringstream out;
        out << "{\n";
        out << "  \"status\": \"error\",\n";
        out << "  \"message\": \"unsupported command\",\n";
        out << "  \"command\": \"" << JsonEscape(request.command) << "\"\n";
        out << "}\n";
        response = out.str();
    }

    WriteUtf8File(response_path, response);
    return 0;
}

} // namespace

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(instance);
        HANDLE thread = CreateThread(nullptr, 0, BridgeThread, nullptr, 0, nullptr);
        if (thread) {
            CloseHandle(thread);
        }
    }
    return TRUE;
}
