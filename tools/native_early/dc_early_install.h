// Early-install core for HOI4 1.20.2. See tasks/early-install-1.20.2.md.
// Runs only from DllMain(PROCESS_ATTACH) of a statically imported proxy, before the
// EXE entry point: no game thread executes the patched code, so no thread
// suspension or IP translation is needed. Every step is checked; any failure
// before the last write restores already written targets and leaves zero hooks.
#pragma once
#include <windows.h>
#include <stdint.h>
#include <string.h>

namespace dc_early {

enum Status : uint32_t {
    kNotRun = 0, kInstalled = 1, kDynamicLoad = 2, kWrongImage = 3, kBytesMismatch = 4,
    kNoNearMemory = 5, kProtectFailed = 6, kVerifyFailed = 7, kRolledBack = 8, kRollbackFailed = 9,
};

struct Target {
    const char* name;
    uint32_t rva;
    uint8_t expect[16];   // exact preimage; the first `displaced` bytes are whole instructions
    uint32_t displaced;   // 5..14: whole non-RIP, non-branch instructions, no inbound jumps (checked by the generator)
};

struct Slot {             // one per target, inside an executable page near the EXE
    uint8_t stub[32];     // push rax; mov rax,&counter; lock inc [rax]; pop rax; jmp [tramp]
    uint8_t tramp[32];    // displaced bytes; jmp [target+displaced]
};

constexpr int kMax = 16;
struct State {
    volatile uint32_t status;
    volatile uint32_t failed_index;
    volatile uint32_t installed;
    volatile LONG64 count[kMax];
    void* original[kMax];   // trampoline: call this to run the original function
    Slot* slots;
};

inline void put_abs_jmp(uint8_t* p, const void* to) {   // FF 25 00000000 + imm64
    p[0] = 0xFF; p[1] = 0x25; memset(p + 2, 0, 4);
    uint64_t a = (uint64_t)to; memcpy(p + 6, &a, 8);
}

inline Slot* alloc_near(uint8_t* base, size_t image, size_t bytes) {
    SYSTEM_INFO si; GetSystemInfo(&si);
    const uint64_t gran = si.dwAllocationGranularity;
    const uint64_t lo = (uint64_t)base > 0x7FF00000ull ? (uint64_t)base - 0x7FF00000ull : gran;
    const uint64_t hi = (uint64_t)base + image + 0x7FF00000ull;
    for (uint64_t a = ((uint64_t)base - gran) & ~(gran - 1); a > lo; a -= gran)
        if (void* p = VirtualAlloc((void*)a, bytes, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE)) return (Slot*)p;
    for (uint64_t a = ((uint64_t)base + image + gran) & ~(gran - 1); a < hi; a += gran)
        if (void* p = VirtualAlloc((void*)a, bytes, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE)) return (Slot*)p;
    return nullptr;
}

inline bool in_range(const uint8_t* from, const void* to) {
    int64_t d = (int64_t)((const uint8_t*)to - (from + 5));
    return d >= INT32_MIN && d <= INT32_MAX;
}

inline bool write5(uint8_t* at, const uint8_t* bytes) {
    DWORD old = 0, tmp = 0;
    if (!VirtualProtect(at, 5, PAGE_EXECUTE_READWRITE, &old)) return false;
    memcpy(at, bytes, 5);
    const bool same = memcmp(at, bytes, 5) == 0;
    const bool restored = VirtualProtect(at, 5, old, &tmp) != 0;
    const bool flushed = FlushInstructionCache(GetCurrentProcess(), at, 5) != 0;
    return same && restored && flushed;
}

// image: module whose RVAs the targets use. Caller has already checked identity.
// hooks[i] (optional): after counting, jump there instead of the trampoline; the hook
// receives the original arguments and calls s.original[i] to run the original code.
inline Status install(uint8_t* image, size_t image_size, const Target* t, int n, State& s,
                      void* const* hooks = nullptr) {
    s.installed = 0; s.failed_index = 0xFFFFFFFF;
    if (n <= 0 || n > kMax) return (Status)(s.status = kWrongImage);
    for (int i = 0; i < n; i++) {
        if (t[i].displaced < 5 || t[i].displaced > 14 || t[i].rva + 16 > image_size ||
            memcmp(image + t[i].rva, t[i].expect, 16) != 0) {
            s.failed_index = i; return (Status)(s.status = kBytesMismatch);
        }
    }
    Slot* slots = alloc_near(image, image_size, sizeof(Slot) * n);
    if (!slots) return (Status)(s.status = kNoNearMemory);
    for (int i = 0; i < n; i++) {
        uint8_t* target = image + t[i].rva;
        if (!in_range(target, &slots[i].stub)) { VirtualFree(slots, 0, MEM_RELEASE); s.failed_index = i;
            return (Status)(s.status = kNoNearMemory); }
        uint8_t* st = slots[i].stub; int k = 0;
        st[k++] = 0x50;                                   // push rax
        st[k++] = 0x48; st[k++] = 0xB8;                   // mov rax, imm64
        uint64_t c = (uint64_t)&s.count[i]; memcpy(st + k, &c, 8); k += 8;
        st[k++] = 0xF0; st[k++] = 0x48; st[k++] = 0xFF; st[k++] = 0x00;  // lock inc qword [rax]
        st[k++] = 0x58;                                   // pop rax
        put_abs_jmp(st + k, hooks && hooks[i] ? hooks[i] : (void*)slots[i].tramp);
        memcpy(slots[i].tramp, target, t[i].displaced);
        put_abs_jmp(slots[i].tramp + t[i].displaced, target + t[i].displaced);
        s.original[i] = slots[i].tramp;
    }
    DWORD old = 0;
    if (!VirtualProtect(slots, sizeof(Slot) * n, PAGE_EXECUTE_READ, &old) ||
        !FlushInstructionCache(GetCurrentProcess(), slots, sizeof(Slot) * n)) {
        VirtualFree(slots, 0, MEM_RELEASE); return (Status)(s.status = kProtectFailed);
    }
    int written = 0;
    for (; written < n; written++) {
        uint8_t* target = image + t[written].rva;
        uint8_t jmp[5] = {0xE9};
        int32_t rel = (int32_t)((uint8_t*)slots[written].stub - (target + 5)); memcpy(jmp + 1, &rel, 4);
        if (!write5(target, jmp)) break;
    }
    if (written == n) { s.slots = slots; s.installed = n; return (Status)(s.status = kInstalled); }
    s.failed_index = written;
    bool ok = true;
    for (int i = 0; i <= written && i < n; i++)      // the failed one may be partially written
        ok = write5(image + t[i].rva, t[i].expect) && ok;
    if (ok) VirtualFree(slots, 0, MEM_RELEASE);      // otherwise keep: a stray jump may still target it
    return (Status)(s.status = ok ? kRolledBack : kRollbackFailed);
}

}  // namespace dc_early
