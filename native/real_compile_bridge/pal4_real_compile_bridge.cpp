#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include <algorithm>
#include <cctype>
#include <cstring>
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
constexpr uintptr_t kRvaGetRenderSystem = 0x409910u - kExpectedImageBase;
constexpr uintptr_t kRvaInitializeConsole = 0x418EE0u - kExpectedImageBase;
constexpr uintptr_t kRvaPalConsoleAddOutputLine = 0x419340u - kExpectedImageBase;
constexpr uintptr_t kRvaCreateScriptInterpreter = 0x7DE4C0u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptObjectInitialize = 0x7DE7D0u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptCompileModuleAddSource = 0x7E5770u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptExecuteModule = 0x7E57E0u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptGetOrCreateScriptData = 0x7EAA40u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptDataCompileAndExecute = 0x7F1EA0u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptBuilderBuildAndProcess = 0x7F4F90u - kExpectedImageBase;
constexpr uintptr_t kRvaBuildContextDestructor = 0x7F4C90u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptFinalizePreprocessing = 0x7EA5D0u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptDataResetAndCleanup = 0x7F2090u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptDataResetAndCleanupAll = 0x7F2190u - kExpectedImageBase;
constexpr uintptr_t kRvaMemFree = 0x408020u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptHandleExecutionException = 0x7DE860u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptGetFunctionName = 0x7DE470u - kExpectedImageBase;
constexpr uintptr_t kRvaExceptionWhat = 0x7DE450u - kExpectedImageBase;
constexpr uintptr_t kRvaScriptReleaseException = 0x7DE5D0u - kExpectedImageBase;
constexpr uintptr_t kScriptContextOffset = 0x54u;
constexpr DWORD kDefaultDelayMs = 1500;
constexpr uintptr_t kConsoleInputOffset = 44u;
constexpr uintptr_t kConsoleCommandTableOffset = 1644u;
constexpr uintptr_t kConsoleCommandStride = 136u;
constexpr uintptr_t kConsoleCommandNameOffset = 4u;
constexpr uintptr_t kConsoleCommandCountOffset = 19052u;
constexpr size_t kConsoleInputMax = 100u;

using PalScriptExeGetInstanceFn = void *(__cdecl *)();
using ScriptInitializeFn = int (__cdecl *)();
using CleanupAllScriptsFn = int (__cdecl *)();
using GetRenderSystemFn = void *(__cdecl *)();
using InitializeConsoleFn = int (__cdecl *)();
using PalConsoleAddOutputLineFn = int (__cdecl *)(int, const char *, ...);
using CreateScriptInterpreterFn = void *(__cdecl *)(int, char *, char *, char *, int, int);
using ScriptObjectInitializeFn = int (__thiscall *)(void *, int (__stdcall *)(unsigned int), int);
using ScriptCompileModuleAddSourceFn = int (__thiscall *)(void *, char *, const void *, char *, int, int, char);
using ScriptGetFunctionCountFn = int (__thiscall *)(void *, char *);
using ScriptFindFunctionByNameFn = int (__thiscall *)(void *, char *, char *);
using ScriptGetOrCreateScriptDataFn = int (__thiscall *)(void *, char *, char);
using ScriptBuilderBuildAndProcessFn = int (__stdcall *)(void);
using BuildContextDestructorFn = void (__thiscall *)(void *);
using ScriptFinalizePreprocessingFn = void (__thiscall *)(void *);
using ScriptDataResetAndCleanupFn = void (__thiscall *)(void *);
using ScriptDataResetAndCleanupAllFn = void (__thiscall *)(void *);
using MemFreeFn = void (__cdecl *)(int);
using ScriptHandleExecutionExceptionFn = char (__thiscall *)(void *, void *);
using ScriptGetFunctionNameFn = char *(__thiscall *)(void *);
using ExceptionWhatFn = const char *(__thiscall *)(void *);
using ScriptReleaseExceptionFn = int (__cdecl *)(void *);
using RenderInputHandlerFn = int (__cdecl *)(void *);
using RenderCharHandlerFn = int (__cdecl *)(unsigned int);

struct Request {
    int request_id = 0;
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

struct ConsoleHookState {
    bool installed = false;
    HMODULE module_base = nullptr;
    uintptr_t render_system_ptr = 0;
    uintptr_t console_ptr = 0;
    uintptr_t original_slot48 = 0;
    uintptr_t original_slot52 = 0;
    uintptr_t original_slot56 = 0;
};

ConsoleHookState g_console_hook;

const char kUnknownCommandFormat[] = "Unknown command: %s";

uintptr_t ResolveAddress(HMODULE module, uintptr_t rva);

char *GetConsoleInputBuffer(uintptr_t console_ptr) {
    if (!console_ptr) {
        return nullptr;
    }
    return reinterpret_cast<char *>(console_ptr + kConsoleInputOffset);
}

size_t FindConsoleCursor(const char *buffer) {
    if (!buffer) {
        return 0;
    }
    for (size_t i = 0; i + 1 < kConsoleInputMax; ++i) {
        if (buffer[i] == '_' || buffer[i] == '\0') {
            return i;
        }
    }
    return kConsoleInputMax - 2;
}

void ResetConsoleInputBuffer(char *buffer) {
    if (!buffer) {
        return;
    }
    std::memset(buffer, 0, kConsoleInputMax);
    buffer[0] = '_';
}

uintptr_t GetConsolePtrFromState() {
    if (!g_console_hook.module_base) {
        return 0;
    }
    const uintptr_t addr = ResolveAddress(g_console_hook.module_base, 0x8E40E4u - kExpectedImageBase);
    return static_cast<uintptr_t>(*reinterpret_cast<volatile int *>(addr));
}

bool IsConsoleActive() {
    const uintptr_t console_ptr = GetConsolePtrFromState();
    if (!console_ptr) {
        return false;
    }
    return *reinterpret_cast<volatile int *>(console_ptr) != 0;
}

int DispatchConsoleCommand(uintptr_t console_ptr, const char *line) {
    if (!console_ptr || !line || !*line) {
        return 1;
    }

    char command_name[33] = {};
    size_t name_len = 0;
    while (line[name_len] && line[name_len] != ' ' && name_len < 32) {
        command_name[name_len] = line[name_len];
        ++name_len;
    }
    command_name[name_len] = '\0';

    const int command_count = *reinterpret_cast<volatile int *>(console_ptr + kConsoleCommandCountOffset);
    for (int i = 0; i < command_count; ++i) {
        const uintptr_t entry = console_ptr + kConsoleCommandTableOffset + static_cast<uintptr_t>(i) * kConsoleCommandStride;
        const auto handler = reinterpret_cast<int (__cdecl *)(char *)>(*reinterpret_cast<volatile uintptr_t *>(entry));
        const char *registered_name = reinterpret_cast<const char *>(entry + kConsoleCommandNameOffset);
        if (handler && registered_name && _stricmp(command_name, registered_name) == 0) {
            return handler(const_cast<char *>(line));
        }
    }

    if (g_console_hook.module_base) {
        const auto output_fn = reinterpret_cast<PalConsoleAddOutputLineFn>(
            ResolveAddress(g_console_hook.module_base, kRvaPalConsoleAddOutputLine));
        if (output_fn) {
            output_fn(static_cast<int>(console_ptr), kUnknownCommandFormat, line);
        }
    }
    return 1;
}

int __cdecl ConsoleKeyDownHook(void *arg) {
    if (IsConsoleActive()) {
        return 1;
    }
    const auto original = reinterpret_cast<RenderInputHandlerFn>(g_console_hook.original_slot48);
    return original ? original(arg) : 2;
}

int __cdecl ConsoleKeyUpHook(void *arg) {
    if (IsConsoleActive()) {
        return 1;
    }
    const auto original = reinterpret_cast<RenderInputHandlerFn>(g_console_hook.original_slot52);
    return original ? original(arg) : 2;
}

int __cdecl ConsoleCharHook(unsigned int ch) {
    const uintptr_t console_ptr = GetConsolePtrFromState();
    if (!console_ptr || !*reinterpret_cast<volatile int *>(console_ptr)) {
        const auto original = reinterpret_cast<RenderCharHandlerFn>(g_console_hook.original_slot56);
        return original ? original(ch) : 2;
    }

    char *buffer = GetConsoleInputBuffer(console_ptr);
    if (!buffer) {
        return 1;
    }

    const size_t cursor = FindConsoleCursor(buffer);
    if (ch == 13) {
        if (cursor == 0) {
            ResetConsoleInputBuffer(buffer);
            return 1;
        }
        char line[kConsoleInputMax] = {};
        std::memcpy(line, buffer, cursor);
        line[cursor] = '\0';
        DispatchConsoleCommand(console_ptr, line);
        ResetConsoleInputBuffer(buffer);
        return 1;
    }
    if (ch == 8) {
        if (cursor > 0) {
            buffer[cursor - 1] = '_';
            buffer[cursor] = '\0';
        } else {
            ResetConsoleInputBuffer(buffer);
        }
        return 1;
    }
    if (ch >= 32 && ch < 127) {
        if (cursor + 2 < kConsoleInputMax) {
            buffer[cursor] = static_cast<char>(ch);
            buffer[cursor + 1] = '_';
            buffer[cursor + 2] = '\0';
        }
        return 1;
    }
    return 1;
}

bool InstallConsoleInputHook(HMODULE module_base, uintptr_t *render_system_ptr, uintptr_t *console_ptr) {
    const auto get_render_system = reinterpret_cast<GetRenderSystemFn>(ResolveAddress(module_base, kRvaGetRenderSystem));
    const auto init_console = reinterpret_cast<InitializeConsoleFn>(ResolveAddress(module_base, kRvaInitializeConsole));
    if (!get_render_system || !init_console) {
        return false;
    }

    const uintptr_t rs_ptr = reinterpret_cast<uintptr_t>(get_render_system());
    const uintptr_t pc_ptr = static_cast<uintptr_t>(init_console());
    if (!rs_ptr || !pc_ptr) {
        return false;
    }

    *reinterpret_cast<volatile int *>(pc_ptr) = 1;

    auto *slot48 = reinterpret_cast<volatile uintptr_t *>(rs_ptr + 48);
    auto *slot52 = reinterpret_cast<volatile uintptr_t *>(rs_ptr + 52);
    auto *slot56 = reinterpret_cast<volatile uintptr_t *>(rs_ptr + 56);

    if (!g_console_hook.installed) {
        g_console_hook.original_slot48 = *slot48;
        g_console_hook.original_slot52 = *slot52;
        g_console_hook.original_slot56 = *slot56;
    }

    *slot48 = reinterpret_cast<uintptr_t>(&ConsoleKeyDownHook);
    *slot52 = reinterpret_cast<uintptr_t>(&ConsoleKeyUpHook);
    *slot56 = reinterpret_cast<uintptr_t>(&ConsoleCharHook);

    g_console_hook.installed = true;
    g_console_hook.module_base = module_base;
    g_console_hook.render_system_ptr = rs_ptr;
    g_console_hook.console_ptr = pc_ptr;
    if (render_system_ptr) {
        *render_system_ptr = rs_ptr;
    }
    if (console_ptr) {
        *console_ptr = pc_ptr;
    }
    return true;
}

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

bool IsSessionMode() {
    const std::wstring value = GetEnvValue(L"PAL4_REAL_COMPILE_SESSION");
    return !value.empty() && (value == L"1" || value == L"true" || value == L"TRUE");
}

void ConfigureProcessErrorModeForBatch() {
    const UINT flags = SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX;
    SetErrorMode(flags);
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
    if (const auto it = values.find("request_id"); it != values.end()) {
        request.request_id = static_cast<int>(std::strtol(it->second.c_str(), nullptr, 10));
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

bool TryScriptGetOrCreateScriptData(
    uintptr_t fn_addr,
    uintptr_t engine_ptr,
    char *module_name,
    char create_if_missing,
    uintptr_t *result_ptr,
    DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptGetOrCreateScriptDataFn>(fn_addr);
        *result_ptr = static_cast<uintptr_t>(fn(reinterpret_cast<void *>(engine_ptr), module_name, create_if_missing));
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *result_ptr = 0;
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryScriptDataCompileAndExecute(uintptr_t fn_addr, uintptr_t script_data_ptr, void *error_mgr, int *result, DWORD *seh_code) {
    __try {
        int local_result = 0;
        __asm {
            push error_mgr
            mov ecx, script_data_ptr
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

bool TryScriptBuilderBuildAndProcess(uintptr_t fn_addr, uintptr_t build_context_ptr, int *result, DWORD *seh_code) {
    __try {
        int local_result = 0;
        __asm {
            mov ecx, build_context_ptr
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

bool TryBuildContextDestructorAndFree(
    uintptr_t destructor_addr,
    uintptr_t mem_free_addr,
    uintptr_t build_context_ptr,
    DWORD *seh_code) {
    __try {
        auto destructor_fn = reinterpret_cast<BuildContextDestructorFn>(destructor_addr);
        auto mem_free_fn = reinterpret_cast<MemFreeFn>(mem_free_addr);
        destructor_fn(reinterpret_cast<void *>(build_context_ptr));
        mem_free_fn(static_cast<int>(build_context_ptr));
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryScriptFinalizePreprocessing(uintptr_t fn_addr, uintptr_t script_engine_ptr, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptFinalizePreprocessingFn>(fn_addr);
        fn(reinterpret_cast<void *>(script_engine_ptr));
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryScriptDataResetAndCleanup(uintptr_t fn_addr, uintptr_t script_data_ptr, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptDataResetAndCleanupFn>(fn_addr);
        fn(reinterpret_cast<void *>(script_data_ptr));
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        *seh_code = GetExceptionCode();
        return false;
    }
}

bool TryScriptDataResetAndCleanupAll(uintptr_t fn_addr, uintptr_t script_data_ptr, DWORD *seh_code) {
    __try {
        auto fn = reinterpret_cast<ScriptDataResetAndCleanupAllFn>(fn_addr);
        fn(reinterpret_cast<void *>(script_data_ptr));
        *seh_code = 0;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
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
    out << "  \"request_id\": " << request.request_id << ",\n";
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

std::string BuildHookConsoleInputResponse(const Request &request, HMODULE module_base) {
    uintptr_t render_system_ptr = 0;
    uintptr_t console_ptr = 0;
    const bool hook_ok = InstallConsoleInputHook(module_base, &render_system_ptr, &console_ptr);
    const int console_active = console_ptr ? *reinterpret_cast<volatile int *>(console_ptr) : 0;
    const char *buffer = GetConsoleInputBuffer(console_ptr);
    std::string buffer_preview;
    if (buffer) {
        size_t len = 0;
        while (len < 31 && buffer[len] != '\0') {
            ++len;
        }
        buffer_preview.assign(buffer, buffer + len);
    }

    std::ostringstream out;
    out << "{\n";
    out << "  \"status\": \"" << (hook_ok ? "ok" : "error") << "\",\n";
    out << "  \"request_id\": " << request.request_id << ",\n";
    out << "  \"command\": \"" << JsonEscape(request.command) << "\",\n";
    out << "  \"pid\": " << GetCurrentProcessId() << ",\n";
    out << "  \"module_base\": \"" << HexString(reinterpret_cast<uintptr_t>(module_base)) << "\",\n";
    out << "  \"hook_ok\": " << (hook_ok ? "true" : "false") << ",\n";
    out << "  \"render_system_ptr\": \"" << HexString(render_system_ptr) << "\",\n";
    out << "  \"console_ptr\": \"" << HexString(console_ptr) << "\",\n";
    out << "  \"console_active\": " << console_active << ",\n";
    out << "  \"buffer_preview\": \"" << JsonEscape(buffer_preview) << "\",\n";
    out << "  \"original_slot48\": \"" << HexString(g_console_hook.original_slot48) << "\",\n";
    out << "  \"original_slot52\": \"" << HexString(g_console_hook.original_slot52) << "\",\n";
    out << "  \"original_slot56\": \"" << HexString(g_console_hook.original_slot56) << "\",\n";
    out << "  \"current_slot48\": \"" << HexString(render_system_ptr ? *reinterpret_cast<volatile uintptr_t *>(render_system_ptr + 48) : 0) << "\",\n";
    out << "  \"current_slot52\": \"" << HexString(render_system_ptr ? *reinterpret_cast<volatile uintptr_t *>(render_system_ptr + 52) : 0) << "\",\n";
    out << "  \"current_slot56\": \"" << HexString(render_system_ptr ? *reinterpret_cast<volatile uintptr_t *>(render_system_ptr + 56) : 0) << "\"\n";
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
    out << "  \"request_id\": " << request.request_id << ",\n";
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
    const uintptr_t script_get_or_create_script_data_addr = ResolveAddress(module_base, kRvaScriptGetOrCreateScriptData);
    const uintptr_t script_data_compile_and_execute_addr = ResolveAddress(module_base, kRvaScriptDataCompileAndExecute);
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

    uintptr_t script_data_ptr = 0;
    DWORD get_script_data_seh = 0;
    bool get_script_data_ok = false;
    if (engine_ptr != 0 && !request.module_name.empty()) {
        get_script_data_ok = TryScriptGetOrCreateScriptData(
            script_get_or_create_script_data_addr,
            engine_ptr,
            const_cast<char *>(request.module_name.c_str()),
            0,
            &script_data_ptr,
            &get_script_data_seh);
    }

    DWORD direct_compile_seh = 0;
    int direct_compile_result = 0;
    const bool used_direct_compile_fallback = add_source_ok && (!execute_module_ok || execute_module_seh != 0);
    bool direct_compile_ok = false;
    if (used_direct_compile_fallback && script_data_ptr != 0) {
        direct_compile_ok = TryScriptDataCompileAndExecute(
            script_data_compile_and_execute_addr,
            script_data_ptr,
            nullptr,
            &direct_compile_result,
            &direct_compile_seh);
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

    const uintptr_t script_data_engine_ptr_after = script_data_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_data_ptr + 0x10) : 0;
    const uintptr_t script_data_build_context_ptr_after = script_data_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_data_ptr + 0x14) : 0;
    const int script_data_processed_flag_after = script_data_ptr ? *reinterpret_cast<volatile unsigned char *>(script_data_ptr + 0x18) : 0;

    DWORD cleanup_seh = 0;
    const bool cleanup_ok = request.cleanup_scripts ? TryCallCleanupScripts(cleanup_scripts_addr, &cleanup_seh) : false;

    const bool function_lookup_required = !request.script_name.empty();
    const bool execution_succeeded =
        (execute_module_ok && execute_module_result >= 0) ||
        (used_direct_compile_fallback && direct_compile_ok && direct_compile_result >= 0);
    const bool compile_success =
        source_loaded &&
        script_initialize_ok &&
        pal_get_ok &&
        script_object_initialize_ok &&
        engine_ptr != 0 &&
        add_source_ok &&
        execution_succeeded &&
        function_count_module_name_ok &&
        function_count_module_name > 0 &&
        (!function_lookup_required || (find_function_ok && find_function_index >= 0));

    std::ostringstream out;
    out << "{\n";
    out << "  \"status\": \"" << (compile_success ? "ok" : "error") << "\",\n";
    out << "  \"request_id\": " << request.request_id << ",\n";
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
    out << "  \"get_script_data_ok\": " << (get_script_data_ok ? "true" : "false") << ",\n";
    out << "  \"get_script_data_seh\": " << get_script_data_seh << ",\n";
    out << "  \"script_data_ptr\": \"" << HexString(script_data_ptr) << "\",\n";
    out << "  \"script_data_engine_ptr_after\": \"" << HexString(script_data_engine_ptr_after) << "\",\n";
    out << "  \"script_data_build_context_ptr_after\": \"" << HexString(script_data_build_context_ptr_after) << "\",\n";
    out << "  \"script_data_processed_flag_after\": " << script_data_processed_flag_after << ",\n";
    out << "  \"used_direct_compile_fallback\": " << (used_direct_compile_fallback ? "true" : "false") << ",\n";
    out << "  \"direct_compile_ok\": " << (direct_compile_ok ? "true" : "false") << ",\n";
    out << "  \"direct_compile_result\": " << direct_compile_result << ",\n";
    out << "  \"direct_compile_seh\": " << direct_compile_seh << ",\n";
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

std::string BuildDiagnoseCsModuleResponse(const Request &request, HMODULE module_base) {
    const uintptr_t base = reinterpret_cast<uintptr_t>(module_base);
    const uintptr_t g_is_csb_mode_addr = ResolveAddress(module_base, kRvaGIsCsbMode);
    const uintptr_t pal_script_exe_get_instance_addr = ResolveAddress(module_base, kRvaPalScriptExeGetInstance);
    const uintptr_t script_initialize_addr = ResolveAddress(module_base, kRvaScriptInitialize);
    const uintptr_t cleanup_scripts_addr = ResolveAddress(module_base, kRvaCleanupAllScripts);
    const uintptr_t script_object_initialize_addr = ResolveAddress(module_base, kRvaScriptObjectInitialize);
    const uintptr_t script_compile_module_add_source_addr = ResolveAddress(module_base, kRvaScriptCompileModuleAddSource);
    const uintptr_t script_get_or_create_script_data_addr = ResolveAddress(module_base, kRvaScriptGetOrCreateScriptData);
    const uintptr_t script_builder_build_and_process_addr = ResolveAddress(module_base, kRvaScriptBuilderBuildAndProcess);
    const uintptr_t build_context_destructor_addr = ResolveAddress(module_base, kRvaBuildContextDestructor);
    const uintptr_t script_finalize_preprocessing_addr = ResolveAddress(module_base, kRvaScriptFinalizePreprocessing);
    const uintptr_t script_data_reset_and_cleanup_addr = ResolveAddress(module_base, kRvaScriptDataResetAndCleanup);
    const uintptr_t script_data_reset_and_cleanup_all_addr = ResolveAddress(module_base, kRvaScriptDataResetAndCleanupAll);
    const uintptr_t mem_free_addr = ResolveAddress(module_base, kRvaMemFree);
    const uintptr_t script_get_function_count_addr = ResolveAddress(module_base, 0x7E59C0u - kExpectedImageBase);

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

    uintptr_t script_data_ptr = 0;
    DWORD get_script_data_seh = 0;
    bool get_script_data_ok = false;
    if (engine_ptr != 0 && !request.module_name.empty()) {
        get_script_data_ok = TryScriptGetOrCreateScriptData(
            script_get_or_create_script_data_addr,
            engine_ptr,
            const_cast<char *>(request.module_name.c_str()),
            0,
            &script_data_ptr,
            &get_script_data_seh);
    }

    const uintptr_t build_context_ptr_before = script_data_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_data_ptr + 0x14) : 0;
    const uintptr_t script_engine_ptr_before = script_data_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_data_ptr + 0x10) : 0;
    const int processed_flag_before = script_data_ptr ? *reinterpret_cast<volatile unsigned char *>(script_data_ptr + 0x18) : 0;

    DWORD pre_reset_and_cleanup_all_seh = 0;
    bool pre_reset_and_cleanup_all_ok = false;
    if (script_data_ptr != 0) {
        pre_reset_and_cleanup_all_ok = TryScriptDataResetAndCleanupAll(
            script_data_reset_and_cleanup_all_addr,
            script_data_ptr,
            &pre_reset_and_cleanup_all_seh);
    }

    const uintptr_t build_context_ptr_after_pre_reset = script_data_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_data_ptr + 0x14) : 0;
    const uintptr_t script_engine_ptr_after_pre_reset = script_data_ptr ? *reinterpret_cast<volatile uintptr_t *>(script_data_ptr + 0x10) : 0;
    const int processed_flag_after_pre_reset = script_data_ptr ? *reinterpret_cast<volatile unsigned char *>(script_data_ptr + 0x18) : 0;

    DWORD build_and_process_seh = 0;
    int build_and_process_result = 0;
    bool build_and_process_ok = false;
    if (build_context_ptr_after_pre_reset != 0) {
        build_and_process_ok = TryScriptBuilderBuildAndProcess(
            script_builder_build_and_process_addr,
            build_context_ptr_after_pre_reset,
            &build_and_process_result,
            &build_and_process_seh);
    }

    DWORD build_context_free_seh = 0;
    bool build_context_free_ok = false;
    if (build_context_ptr_after_pre_reset != 0) {
        build_context_free_ok = TryBuildContextDestructorAndFree(
            build_context_destructor_addr,
            mem_free_addr,
            build_context_ptr_after_pre_reset,
            &build_context_free_seh);
        if (build_context_free_ok && script_data_ptr != 0) {
            *reinterpret_cast<volatile uintptr_t *>(script_data_ptr + 0x14) = 0;
        }
    }

    DWORD finalize_preprocessing_seh = 0;
    bool finalize_preprocessing_ok = false;
    if (build_and_process_ok && build_and_process_result >= 0 && script_engine_ptr_after_pre_reset != 0) {
        finalize_preprocessing_ok = TryScriptFinalizePreprocessing(
            script_finalize_preprocessing_addr,
            script_engine_ptr_after_pre_reset,
            &finalize_preprocessing_seh);
    }

    DWORD reset_and_cleanup_seh = 0;
    bool reset_and_cleanup_ok = false;
    if (build_and_process_ok && build_and_process_result >= 0 && script_data_ptr != 0) {
        reset_and_cleanup_ok = TryScriptDataResetAndCleanup(
            script_data_reset_and_cleanup_addr,
            script_data_ptr,
            &reset_and_cleanup_seh);
    }

    DWORD reset_and_cleanup_all_seh = 0;
    bool reset_and_cleanup_all_ok = false;
    if (build_and_process_ok && build_and_process_result < 0 && script_data_ptr != 0) {
        reset_and_cleanup_all_ok = TryScriptDataResetAndCleanupAll(
            script_data_reset_and_cleanup_all_addr,
            script_data_ptr,
            &reset_and_cleanup_all_seh);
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

    DWORD cleanup_seh = 0;
    const bool cleanup_ok = request.cleanup_scripts ? TryCallCleanupScripts(cleanup_scripts_addr, &cleanup_seh) : false;

    const bool diagnose_success =
        source_loaded &&
        script_initialize_ok &&
        pal_get_ok &&
        script_object_initialize_ok &&
        add_source_ok &&
        get_script_data_ok &&
        build_context_ptr_before != 0 &&
        build_and_process_ok;

    std::ostringstream out;
    out << "{\n";
    out << "  \"status\": \"" << (diagnose_success ? "ok" : "error") << "\",\n";
    out << "  \"request_id\": " << request.request_id << ",\n";
    out << "  \"command\": \"" << JsonEscape(request.command) << "\",\n";
    out << "  \"pid\": " << GetCurrentProcessId() << ",\n";
    out << "  \"module_base\": \"" << HexString(base) << "\",\n";
    out << "  \"g_is_csb_mode_before\": " << g_is_csb_mode_before << ",\n";
    out << "  \"g_is_csb_mode_after\": " << g_is_csb_mode_after << ",\n";
    out << "  \"file_path\": \"" << JsonEscape(request.file_path) << "\",\n";
    out << "  \"module_name\": \"" << JsonEscape(request.module_name) << "\",\n";
    out << "  \"source_loaded\": " << (source_loaded ? "true" : "false") << ",\n";
    out << "  \"source_length\": " << source_len << ",\n";
    out << "  \"script_initialize_ok\": " << (script_initialize_ok ? "true" : "false") << ",\n";
    out << "  \"script_initialize_result\": " << script_initialize_result << ",\n";
    out << "  \"script_initialize_seh\": " << script_initialize_seh << ",\n";
    out << "  \"pal_script_exe_get_instance_ok\": " << (pal_get_ok ? "true" : "false") << ",\n";
    out << "  \"pal_script_exe_get_instance_seh\": " << pal_get_seh << ",\n";
    out << "  \"pal_script_exe_ptr\": \"" << HexString(pal_script_exe_ptr) << "\",\n";
    out << "  \"script_context_ptr\": \"" << HexString(script_context_ptr) << "\",\n";
    out << "  \"script_context_field1_before\": \"" << HexString(script_context_field1_before) << "\",\n";
    out << "  \"script_object_initialize_ok\": " << (script_object_initialize_ok ? "true" : "false") << ",\n";
    out << "  \"script_object_initialize_called\": " << (script_object_initialize_called ? "true" : "false") << ",\n";
    out << "  \"script_object_initialize_result\": " << script_object_initialize_result << ",\n";
    out << "  \"script_object_initialize_seh\": " << script_object_initialize_seh << ",\n";
    out << "  \"engine_ptr\": \"" << HexString(engine_ptr) << "\",\n";
    out << "  \"add_source_ok\": " << (add_source_ok ? "true" : "false") << ",\n";
    out << "  \"add_source_result\": " << add_source_result << ",\n";
    out << "  \"add_source_seh\": " << add_source_seh << ",\n";
    out << "  \"get_script_data_ok\": " << (get_script_data_ok ? "true" : "false") << ",\n";
    out << "  \"get_script_data_seh\": " << get_script_data_seh << ",\n";
    out << "  \"script_data_ptr\": \"" << HexString(script_data_ptr) << "\",\n";
    out << "  \"build_context_ptr_before\": \"" << HexString(build_context_ptr_before) << "\",\n";
    out << "  \"script_engine_ptr_before\": \"" << HexString(script_engine_ptr_before) << "\",\n";
    out << "  \"processed_flag_before\": " << processed_flag_before << ",\n";
    out << "  \"pre_reset_and_cleanup_all_ok\": " << (pre_reset_and_cleanup_all_ok ? "true" : "false") << ",\n";
    out << "  \"pre_reset_and_cleanup_all_seh\": " << pre_reset_and_cleanup_all_seh << ",\n";
    out << "  \"build_context_ptr_after_pre_reset\": \"" << HexString(build_context_ptr_after_pre_reset) << "\",\n";
    out << "  \"script_engine_ptr_after_pre_reset\": \"" << HexString(script_engine_ptr_after_pre_reset) << "\",\n";
    out << "  \"processed_flag_after_pre_reset\": " << processed_flag_after_pre_reset << ",\n";
    out << "  \"build_and_process_ok\": " << (build_and_process_ok ? "true" : "false") << ",\n";
    out << "  \"build_and_process_result\": " << build_and_process_result << ",\n";
    out << "  \"build_and_process_seh\": " << build_and_process_seh << ",\n";
    out << "  \"build_context_free_ok\": " << (build_context_free_ok ? "true" : "false") << ",\n";
    out << "  \"build_context_free_seh\": " << build_context_free_seh << ",\n";
    out << "  \"finalize_preprocessing_ok\": " << (finalize_preprocessing_ok ? "true" : "false") << ",\n";
    out << "  \"finalize_preprocessing_seh\": " << finalize_preprocessing_seh << ",\n";
    out << "  \"reset_and_cleanup_ok\": " << (reset_and_cleanup_ok ? "true" : "false") << ",\n";
    out << "  \"reset_and_cleanup_seh\": " << reset_and_cleanup_seh << ",\n";
    out << "  \"reset_and_cleanup_all_ok\": " << (reset_and_cleanup_all_ok ? "true" : "false") << ",\n";
    out << "  \"reset_and_cleanup_all_seh\": " << reset_and_cleanup_all_seh << ",\n";
    out << "  \"function_count_module_name_ok\": " << (function_count_module_name_ok ? "true" : "false") << ",\n";
    out << "  \"function_count_module_name_seh\": " << function_count_module_name_seh << ",\n";
    out << "  \"function_count_module_name\": " << function_count_module_name << ",\n";
    out << "  \"cleanup_scripts_called\": " << (request.cleanup_scripts ? "true" : "false") << ",\n";
    out << "  \"cleanup_scripts_ok\": " << (cleanup_ok ? "true" : "false") << ",\n";
    out << "  \"cleanup_scripts_seh\": " << cleanup_seh << "\n";
    out << "}\n";
    return out.str();
}

DWORD WINAPI BridgeThread(void *) {
    ConfigureProcessErrorModeForBatch();

    const std::wstring request_path = GetEnvValue(L"PAL4_REAL_COMPILE_REQUEST");
    const std::wstring response_path = GetEnvValue(L"PAL4_REAL_COMPILE_RESPONSE");
    const bool session_mode = IsSessionMode();
    if (request_path.empty() || response_path.empty()) {
        return 0;
    }

    int last_request_id = -1;
    bool first_request = true;
    for (;;) {
        const Request request = LoadRequest(request_path);
        if (request.request_id == 0 || request.request_id == last_request_id) {
            Sleep(50);
            continue;
        }

        if (first_request && request.delay_ms > 0) {
            Sleep(request.delay_ms);
        }
        first_request = false;
        last_request_id = request.request_id;

        std::string response;
        if (request.command == "probe") {
            response = BuildProbeResponse(request, GetModuleHandleW(nullptr));
        } else if (request.command == "hook_console_input") {
            response = BuildHookConsoleInputResponse(request, GetModuleHandleW(nullptr));
        } else if (request.command == "compile_cs_entry") {
            response = BuildCompileCsEntryResponse(request, GetModuleHandleW(nullptr));
        } else if (request.command == "compile_cs_module") {
            response = BuildCompileCsModuleResponse(request, GetModuleHandleW(nullptr));
        } else if (request.command == "diagnose_cs_module") {
            response = BuildDiagnoseCsModuleResponse(request, GetModuleHandleW(nullptr));
        } else if (request.command == "shutdown") {
            std::ostringstream out;
            out << "{\n";
            out << "  \"status\": \"ok\",\n";
            out << "  \"request_id\": " << request.request_id << ",\n";
            out << "  \"command\": \"shutdown\"\n";
            out << "}\n";
            response = out.str();
            WriteUtf8File(response_path, response);
            break;
        } else {
            std::ostringstream out;
            out << "{\n";
            out << "  \"status\": \"error\",\n";
            out << "  \"request_id\": " << request.request_id << ",\n";
            out << "  \"message\": \"unsupported command\",\n";
            out << "  \"command\": \"" << JsonEscape(request.command) << "\"\n";
            out << "}\n";
            response = out.str();
        }

        WriteUtf8File(response_path, response);
        if (!session_mode) {
            break;
        }
    }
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
