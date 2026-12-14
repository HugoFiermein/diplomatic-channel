// Early-install probe: version.dll proxy. Counter hooks plus one read-only hook:
// on the Enter notification of the mod message field, copy its text for the worker.
// Never writes game memory or changes arguments/results.
#include <windows.h>
#include <stdio.h>
#include "dc_early_pins.h"
#include "dc_capture.h"

#define FWD(name) __pragma(comment(linker, "/export:" #name "=C:\\Windows\\System32\\version." #name))
FWD(GetFileVersionInfoA) FWD(GetFileVersionInfoByHandle) FWD(GetFileVersionInfoExA) FWD(GetFileVersionInfoExW)
FWD(GetFileVersionInfoSizeA) FWD(GetFileVersionInfoSizeExA) FWD(GetFileVersionInfoSizeExW) FWD(GetFileVersionInfoSizeW)
FWD(GetFileVersionInfoW) FWD(VerFindFileA) FWD(VerFindFileW) FWD(VerInstallFileA) FWD(VerInstallFileW)
FWD(VerLanguageNameA) FWD(VerLanguageNameW) FWD(VerQueryValueA) FWD(VerQueryValueW)

static dc_early::State g_state;
static dc_capture::State g_capture;
static dc_capture::Copy g_copy;
static uint8_t* g_exe;
static int g_notify = -1;
static wchar_t g_out[MAX_PATH];

extern "C" __declspec(dllexport) const dc_early::State* dc_early_state() { return &g_state; }

using NotifyFn = void (*)(void*);
static void hk_enterNotify(void* buffer) {
    dc_capture::capture(g_exe, buffer, g_capture);
    ((NotifyFn)g_state.original[g_notify])(buffer);
}

static char g_json[20000];
static char g_text[14000];

static DWORD WINAPI Writer(void*) {
    for (unsigned tick = 0;; tick++) {
        char* buf = g_json; const int cap = sizeof g_json;
        int k = sprintf_s(buf, cap, "{\"status\":%u,\"failed\":%d,\"installed\":%u,\"pid\":%lu,\"tick\":%u,\"count\":{",
            g_state.status, (int)g_state.failed_index, g_state.installed, GetCurrentProcessId(), tick);
        for (int i = 0; i < kTargetCount; i++)
            k += sprintf_s(buf + k, cap - k, "%s\"%s\":%lld", i ? "," : "", kTargets[i].name,
                           (long long)g_state.count[i]);
        dc_capture::snapshot(g_capture, g_copy);
        dc_capture::json_utf8(g_copy.text, g_copy.len, g_text, sizeof g_text);
        k += sprintf_s(buf + k, cap - k,
            "},\"capture\":{\"owned\":%lld,\"rejected\":%lld,\"faults\":%lld,\"seq\":%llu,\"len\":%u,\"truncated\":%s,\"text\":\"%s\"}}\n",
            (long long)g_capture.owned, (long long)g_capture.rejected, (long long)g_capture.faults,
            (unsigned long long)g_copy.seq, g_copy.len, g_copy.truncated ? "true" : "false", g_text);
        wchar_t tmp[MAX_PATH]; swprintf_s(tmp, L"%s.tmp", g_out);
        HANDLE f = CreateFileW(tmp, GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, 0, nullptr);
        if (f != INVALID_HANDLE_VALUE) {
            DWORD w = 0; WriteFile(f, buf, (DWORD)k, &w, nullptr); CloseHandle(f);
            MoveFileExW(tmp, g_out, MOVEFILE_REPLACE_EXISTING);
        }
        Sleep(500);
    }
}

static bool ImageMatches(uint8_t* base, size_t& size) {
    auto dos = (IMAGE_DOS_HEADER*)base;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return false;
    auto nt = (IMAGE_NT_HEADERS64*)(base + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE || nt->FileHeader.Machine != IMAGE_FILE_MACHINE_AMD64) return false;
    size = nt->OptionalHeader.SizeOfImage;
    return nt->FileHeader.TimeDateStamp == kStamp && nt->OptionalHeader.SizeOfImage == kSizeOfImage &&
           nt->OptionalHeader.CheckSum == kCheckSum;
}

BOOL WINAPI DllMain(HINSTANCE self, DWORD reason, void* reserved) {
    if (reason != DLL_PROCESS_ATTACH) return TRUE;
    DisableThreadLibraryCalls(self);
    uint8_t* exe = (uint8_t*)GetModuleHandleW(nullptr);
    size_t size = 0;
    if (!ImageMatches(exe, size)) return TRUE;          // not HOI4 1.20.2: stay a plain proxy
    g_exe = exe;
    void* hooks[kTargetCount] = {};
    for (int i = 0; i < kTargetCount; i++)
        if (strcmp(kTargets[i].name, "enterNotify") == 0) { g_notify = i; hooks[i] = (void*)&hk_enterNotify; }
    if (reserved == nullptr) g_state.status = dc_early::kDynamicLoad;   // too late to patch safely
    else if (g_notify < 0) g_state.status = dc_early::kWrongImage;
    else dc_early::install(exe, size, kTargets, kTargetCount, g_state, hooks);
    DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", g_out, MAX_PATH);
    if (n && n < MAX_PATH - 40) {
        wcscat_s(g_out, L"\\HOI4-DC-Test-User\\dc_early.json");
        if (HANDLE h = CreateThread(nullptr, 0, Writer, nullptr, 0, nullptr)) CloseHandle(h);
    }
    return TRUE;
}
