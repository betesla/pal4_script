#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <tlhelp32.h>

#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

namespace {

struct Options {
    std::wstring exe_path;
    std::wstring dll_path;
    std::wstring request_path;
    std::wstring response_path;
    DWORD timeout_ms = 20000;
    DWORD inject_delay_ms = 1500;
    bool kill_after = true;
    bool session_mode = false;
    bool hide_window = true;
};

bool FileExists(const std::wstring &path) {
    const DWORD attrs = GetFileAttributesW(path.c_str());
    return attrs != INVALID_FILE_ATTRIBUTES && (attrs & FILE_ATTRIBUTE_DIRECTORY) == 0;
}

std::wstring AbsolutePath(const std::wstring &path) {
    std::vector<wchar_t> buffer(MAX_PATH);
    DWORD needed = GetFullPathNameW(path.c_str(), static_cast<DWORD>(buffer.size()), buffer.data(), nullptr);
    if (needed == 0) {
        return path;
    }
    if (needed > buffer.size()) {
        buffer.resize(needed);
        needed = GetFullPathNameW(path.c_str(), static_cast<DWORD>(buffer.size()), buffer.data(), nullptr);
        if (needed == 0) {
            return path;
        }
    }
    return std::wstring(buffer.data(), needed);
}

std::wstring ParentDirectory(const std::wstring &path) {
    const size_t pos = path.find_last_of(L"\\/");
    if (pos == std::wstring::npos) {
        return L".";
    }
    return path.substr(0, pos);
}

UINT ConfigureErrorModeForBatch() {
    const UINT flags = SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX;
    return SetErrorMode(flags);
}

struct HideWindowsContext {
    DWORD pid = 0;
};

BOOL CALLBACK HideWindowsForPidProc(HWND hwnd, LPARAM lparam) {
    auto *context = reinterpret_cast<HideWindowsContext *>(lparam);
    if (context == nullptr || context->pid == 0) {
        return TRUE;
    }
    DWORD window_pid = 0;
    GetWindowThreadProcessId(hwnd, &window_pid);
    if (window_pid != context->pid) {
        return TRUE;
    }
    ShowWindow(hwnd, SW_SHOWMINNOACTIVE);
    ShowWindowAsync(hwnd, SW_FORCEMINIMIZE);
    SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0, SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE);
    return TRUE;
}

void HideProcessWindows(DWORD pid) {
    HideWindowsContext context = {};
    context.pid = pid;
    EnumWindows(HideWindowsForPidProc, reinterpret_cast<LPARAM>(&context));
}

uintptr_t GetRemoteModuleBase(DWORD pid, const wchar_t *module_name) {
    HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid);
    if (snapshot == INVALID_HANDLE_VALUE) {
        return 0;
    }
    MODULEENTRY32W entry = {};
    entry.dwSize = sizeof(entry);
    uintptr_t result = 0;
    if (Module32FirstW(snapshot, &entry)) {
        do {
            if (_wcsicmp(entry.szModule, module_name) == 0) {
                result = reinterpret_cast<uintptr_t>(entry.modBaseAddr);
                break;
            }
        } while (Module32NextW(snapshot, &entry));
    }
    CloseHandle(snapshot);
    return result;
}

uintptr_t WaitForRemoteModuleBase(DWORD pid, const wchar_t *module_name, DWORD timeout_ms) {
    const DWORD start = GetTickCount();
    while (GetTickCount() - start <= timeout_ms) {
        const uintptr_t result = GetRemoteModuleBase(pid, module_name);
        if (result != 0) {
            return result;
        }
        Sleep(100);
    }
    return 0;
}

bool ReadFileUtf8(const std::wstring &path, std::string *out) {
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

struct InjectResult {
    bool ok = false;
    std::wstring step;
    DWORD error = 0;
    uintptr_t remote_kernel32_base = 0;
    uintptr_t remote_load_library = 0;
};

InjectResult InjectDll(HANDLE process, DWORD pid, const std::wstring &dll_path) {
    InjectResult result;
    const HMODULE local_kernel32 = GetModuleHandleW(L"kernel32.dll");
    if (!local_kernel32) {
        result.step = L"GetModuleHandleW(kernel32)";
        result.error = GetLastError();
        return result;
    }
    const uintptr_t local_load_library = reinterpret_cast<uintptr_t>(GetProcAddress(local_kernel32, "LoadLibraryW"));
    if (!local_load_library) {
        result.step = L"GetProcAddress(LoadLibraryW)";
        result.error = GetLastError();
        return result;
    }
    const uintptr_t local_kernel32_base = reinterpret_cast<uintptr_t>(local_kernel32);
    const uintptr_t remote_kernel32_base = WaitForRemoteModuleBase(pid, L"kernel32.dll", 5000);
    if (!remote_kernel32_base) {
        result.step = L"GetRemoteModuleBase(kernel32)";
        result.error = GetLastError();
        return result;
    }
    result.remote_kernel32_base = remote_kernel32_base;
    const uintptr_t load_library_rva = local_load_library - local_kernel32_base;
    const uintptr_t remote_load_library = remote_kernel32_base + load_library_rva;
    result.remote_load_library = remote_load_library;

    const size_t bytes = (dll_path.size() + 1) * sizeof(wchar_t);
    void *remote_buffer = VirtualAllocEx(process, nullptr, bytes, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
    if (!remote_buffer) {
        result.step = L"VirtualAllocEx";
        result.error = GetLastError();
        return result;
    }
    bool ok = WriteProcessMemory(process, remote_buffer, dll_path.c_str(), bytes, nullptr) != FALSE;
    if (!ok) {
        result.step = L"WriteProcessMemory";
        result.error = GetLastError();
        VirtualFreeEx(process, remote_buffer, 0, MEM_RELEASE);
        return result;
    }

    HANDLE thread = CreateRemoteThread(
        process,
        nullptr,
        0,
        reinterpret_cast<LPTHREAD_START_ROUTINE>(remote_load_library),
        remote_buffer,
        0,
        nullptr);
    if (!thread) {
        result.step = L"CreateRemoteThread";
        result.error = GetLastError();
        VirtualFreeEx(process, remote_buffer, 0, MEM_RELEASE);
        return result;
    }

    WaitForSingleObject(thread, 15000);
    DWORD exit_code = 0;
    GetExitCodeThread(thread, &exit_code);
    CloseHandle(thread);
    result.ok = exit_code != 0;
    if (!result.ok) {
        result.step = L"LoadLibraryW(remote)";
        result.error = exit_code;
    }
    VirtualFreeEx(process, remote_buffer, 0, MEM_RELEASE);
    return result;
}

bool ParseArgs(int argc, wchar_t **argv, Options *options) {
    if (argc < 5) {
        return false;
    }
    options->exe_path = argv[1];
    options->dll_path = argv[2];
    options->request_path = argv[3];
    options->response_path = argv[4];
    for (int i = 5; i < argc; ++i) {
        const std::wstring arg = argv[i];
        if (arg == L"--timeout-ms" && i + 1 < argc) {
            options->timeout_ms = static_cast<DWORD>(_wtoi(argv[++i]));
        } else if (arg == L"--inject-delay-ms" && i + 1 < argc) {
            options->inject_delay_ms = static_cast<DWORD>(_wtoi(argv[++i]));
        } else if (arg == L"--keep-process") {
            options->kill_after = false;
        } else if (arg == L"--session") {
            options->session_mode = true;
            options->kill_after = false;
        } else if (arg == L"--show-window") {
            options->hide_window = false;
        }
    }
    options->exe_path = AbsolutePath(options->exe_path);
    options->dll_path = AbsolutePath(options->dll_path);
    options->request_path = AbsolutePath(options->request_path);
    options->response_path = AbsolutePath(options->response_path);
    return true;
}

} // namespace

int wmain(int argc, wchar_t **argv) {
    Options options;
    if (!ParseArgs(argc, argv, &options)) {
        std::wcerr << L"usage: pal4_real_compile_host.exe <launch.exe> <bridge.dll> <request.txt> <response.json> [--timeout-ms N] [--keep-process] [--show-window]\n";
        return 2;
    }
    if (!FileExists(options.exe_path)) {
        std::wcerr << L"launch.exe not found: " << options.exe_path << L"\n";
        return 3;
    }
    if (!FileExists(options.dll_path)) {
        std::wcerr << L"bridge dll not found: " << options.dll_path << L"\n";
        return 4;
    }
    if (!FileExists(options.request_path)) {
        std::wcerr << L"request file not found: " << options.request_path << L"\n";
        return 5;
    }
    DeleteFileW(options.response_path.c_str());

    _wputenv_s(L"PAL4_REAL_COMPILE_REQUEST", options.request_path.c_str());
    _wputenv_s(L"PAL4_REAL_COMPILE_RESPONSE", options.response_path.c_str());
    _wputenv_s(L"PAL4_REAL_COMPILE_SESSION", options.session_mode ? L"1" : L"0");

    const UINT previous_error_mode = ConfigureErrorModeForBatch();

    STARTUPINFOW si = {};
    si.cb = sizeof(si);
    if (options.hide_window) {
        si.dwFlags |= STARTF_USESHOWWINDOW;
        si.wShowWindow = SW_SHOWMINNOACTIVE;
    }
    PROCESS_INFORMATION pi = {};
    std::wstring command_line = L"\"" + options.exe_path + L"\"";
    const std::wstring workdir = ParentDirectory(options.exe_path);
    if (!CreateProcessW(
            options.exe_path.c_str(),
            command_line.data(),
            nullptr,
            nullptr,
            FALSE,
            0,
            nullptr,
            workdir.c_str(),
            &si,
            &pi)) {
        SetErrorMode(previous_error_mode);
        std::wcerr << L"CreateProcessW failed: " << GetLastError() << L"\n";
        return 6;
    }
    if (options.hide_window) {
        WaitForInputIdle(pi.hProcess, 5000);
        HideProcessWindows(pi.dwProcessId);
    }

    int exit_code = 0;
    if (options.inject_delay_ms > 0) {
        Sleep(options.inject_delay_ms);
    }
    if (options.hide_window) {
        HideProcessWindows(pi.dwProcessId);
    }
    const InjectResult inject = InjectDll(pi.hProcess, pi.dwProcessId, options.dll_path);
    if (!inject.ok) {
        std::wcerr << L"DLL injection failed at step: " << inject.step
                   << L", error=" << inject.error
                   << L", remote_kernel32_base=0x" << std::hex << inject.remote_kernel32_base
                   << L", remote_load_library=0x" << inject.remote_load_library << std::dec
                   << L"\n";
        exit_code = 7;
    } else {
        const DWORD start = GetTickCount();
        while (!FileExists(options.response_path)) {
            if (GetTickCount() - start > options.timeout_ms) {
                std::wcerr << L"Timed out waiting for response file: " << options.response_path << L"\n";
                exit_code = 8;
                break;
            }
            if (options.hide_window) {
                HideProcessWindows(pi.dwProcessId);
            }
            Sleep(100);
        }

        if (exit_code == 0) {
            std::string response;
            if (ReadFileUtf8(options.response_path, &response)) {
                std::cout << response;
            } else {
                std::wcerr << L"Failed to read response file: " << options.response_path << L"\n";
                exit_code = 9;
            }
        }
    }

    if (options.kill_after) {
        TerminateProcess(pi.hProcess, 0);
        WaitForSingleObject(pi.hProcess, 5000);
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    SetErrorMode(previous_error_mode);
    return exit_code;
}
