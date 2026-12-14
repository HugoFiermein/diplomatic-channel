// Offline harness: dc_early::install on a synthetic function in an executable page.
#include "dc_early_install.h"
#include "dc_capture.h"
#include <stdio.h>

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)

// mov [rsp+8],rbx ; lea rax,[rcx+1] ; ret ; int3 padding
static const uint8_t kFn[16] = {0x48,0x89,0x5C,0x24,0x08, 0x48,0x8D,0x41,0x01, 0xC3, 0xCC,0xCC,0xCC,0xCC,0xCC,0xCC};
// push rbx (REX) ; sub rsp,20h ; lea rax,[rcx+1] ; add rsp,20h ; pop rbx ; ret  -> displaced 6
static const uint8_t kPush[16] = {0x40,0x53, 0x48,0x83,0xEC,0x20, 0x48,0x8D,0x41,0x01, 0x48,0x83,0xC4,0x20, 0x5B, 0xC3};
// cmp rcx,5 ; sete al ; movzx eax,al ; ret  -> displaced 7, flags consumed after the trampoline
static const uint8_t kCmp[16] = {0x48,0x81,0xF9,0x05,0x00,0x00,0x00, 0x0F,0x94,0xC0, 0x0F,0xB6,0xC0, 0xC3, 0xCC,0xCC};
using Fn = long long (*)(long long);

static dc_early::State g_hs{};
static long long g_seen = 0;
static long long hook_fn(long long x) { g_seen = x; return ((Fn)g_hs.original[0])(x); }

static uint8_t* make_image(size_t size) {
    auto p = (uint8_t*)VirtualAlloc(nullptr, size, MEM_RESERVE | MEM_COMMIT, PAGE_EXECUTE_READWRITE);
    memset(p, 0xCC, size); memcpy(p + 0x100, kFn, 16); memcpy(p + 0x200, kFn, 16);
    memcpy(p + 0x300, kPush, 16); memcpy(p + 0x400, kCmp, 16);
    DWORD old; VirtualProtect(p, size, PAGE_EXECUTE_READ, &old);
    return p;
}

static bool same(const uint32_t* a, const char32_t* b, uint32_t n) {
    for (uint32_t i = 0; i < n; i++) if (a[i] != (uint32_t)b[i]) return false;
    return true;
}

struct FakeField {   // CEditBox (0x288) with the buffer at +0x80, and its CEditBoxType
    uint8_t box[0x288] = {};
    uint8_t type[0x60] = {};
    char32_t heap[64] = {};
    char longname[32] = {};
    void init(uint8_t* exe, const char* name, const char32_t* text, size_t n) {
        *(uint8_t**)box = exe + dc_capture::kEditBoxVtable;
        *(uint8_t**)(box + 0x60) = type;
        *(uint8_t**)type = exe + dc_capture::kEditBoxTypeVtable;
        const size_t nl = strlen(name);
        if (nl > 15) { strcpy_s(longname, name); *(char**)(type + 0x28) = longname; *(size_t*)(type + 0x40) = 31; }
        else { memcpy(type + 0x28, name, nl + 1); *(size_t*)(type + 0x40) = 15; }
        *(size_t*)(type + 0x38) = nl;
        uint8_t* str = box + 0x80 + 0x30;
        if (n <= 3) { memcpy(str, text, n * 4); *(size_t*)(str + 0x18) = 3; }
        else { memcpy(heap, text, n * 4); *(char32_t**)str = heap; *(size_t*)(str + 0x18) = 63; }
        *(size_t*)(str + 0x10) = n;
    }
    void* buffer() { return box + 0x80; }
};

static void capture_tests() {
    uint8_t* exe = (uint8_t*)0x140000000ull;   // only compared, never dereferenced
    static dc_capture::State s;
    static FakeField f;
    const char32_t hi[] = U"Hi";
    f.init(exe, "dc_local_input", hi, 2);
    dc_capture::capture(exe, f.buffer(), s);
    CHECK(s.owned == 1 && s.seq == 1 && s.len == 2 && same(s.text, hi, 2));
    const char32_t ru[] = U"Привет, \"мир\"";
    f.init(exe, "dc_local_input", ru, 13);
    dc_capture::capture(exe, f.buffer(), s);
    CHECK(s.owned == 2 && s.seq == 2 && s.len == 13 && same(s.text, ru, 13));
    char js[256];
    dc_capture::json_utf8(s.text, s.len, js, sizeof js);
    CHECK(strcmp(js, "\xD0\x9F\xD1\x80\xD0\xB8\xD0\xB2\xD0\xB5\xD1\x82, \\\"\xD0\xBC\xD0\xB8\xD1\x80\\\"") == 0);
    f.init(exe, "dc_local_config_url", hi, 2);       // other field: long (heap) name
    dc_capture::capture(exe, f.buffer(), s);
    f.init(exe, "dc_local_inpu", hi, 2);             // prefix is not the field
    dc_capture::capture(exe, f.buffer(), s);
    f.init(exe, "dc_local_input", hi, 2); *(uint8_t**)f.box = exe + 8;   // not a CEditBox
    dc_capture::capture(exe, f.buffer(), s);
    f.init(exe, "dc_local_input", hi, 2); *(uint8_t**)(f.box + 0x60) = nullptr;
    dc_capture::capture(exe, f.buffer(), s);
    CHECK(s.rejected == 4 && s.owned == 2 && s.seq == 2 && s.len == 13);
    f.init(exe, "dc_local_input", ru, 13); *(char32_t**)(f.box + 0xB0) = (char32_t*)0x10;   // bad text pointer
    dc_capture::capture(exe, f.buffer(), s);
    f.init(exe, "dc_local_input", ru, 13); *(size_t*)(f.box + 0xC0) = 99;                    // size > capacity
    dc_capture::capture(exe, f.buffer(), s);
    CHECK(s.faults == 2 && s.owned == 2 && s.seq == 2);
    const uint32_t odd[] = {0xD800, 0x110000, 0x1F600, 0x0A};
    dc_capture::json_utf8(odd, 4, js, sizeof js);
    CHECK(strcmp(js, "\xEF\xBF\xBD\xEF\xBF\xBD\xF0\x9F\x98\x80\\u000a") == 0);
}

int main() {
    capture_tests();
    const size_t size = 0x1000;
    {   // success: both hooked, original behaviour kept, counters count
        uint8_t* img = make_image(size);
        dc_early::Target t[2] = {{"a", 0x100, {}, 5}, {"b", 0x200, {}, 5}};
        memcpy(t[0].expect, kFn, 16); memcpy(t[1].expect, kFn, 16);
        static dc_early::State s{};
        CHECK(dc_early::install(img, size, t, 2, s) == dc_early::kInstalled);
        CHECK(s.installed == 2 && img[0x100] == 0xE9 && img[0x200] == 0xE9);
        for (int i = 0; i < 3; i++) CHECK(((Fn)(img + 0x100))(41) == 42);
        CHECK(((Fn)(img + 0x200))(-1) == 0);
        CHECK(s.count[0] == 3 && s.count[1] == 1);
    }
    {   // second target mismatch: zero writes anywhere
        uint8_t* img = make_image(size);
        dc_early::Target t[2] = {{"a", 0x100, {}, 5}, {"b", 0x200, {}, 5}};
        memcpy(t[0].expect, kFn, 16); memcpy(t[1].expect, kFn, 16); t[1].expect[15] ^= 1;
        static dc_early::State s{};
        CHECK(dc_early::install(img, size, t, 2, s) == dc_early::kBytesMismatch);
        CHECK(s.failed_index == 1 && s.installed == 0);
        CHECK(memcmp(img + 0x100, kFn, 16) == 0 && memcmp(img + 0x200, kFn, 16) == 0);
        CHECK(((Fn)(img + 0x100))(1) == 2 && s.count[0] == 0);
    }
    {   // C++ hook: gets the original argument, runs the original via its trampoline
        uint8_t* img = make_image(size);
        dc_early::Target t[2] = {{"push", 0x300, {}, 6}, {"a", 0x100, {}, 5}};
        memcpy(t[0].expect, kPush, 16); memcpy(t[1].expect, kFn, 16);
        void* hooks[2] = {(void*)&hook_fn, nullptr};
        CHECK(dc_early::install(img, size, t, 2, g_hs, hooks) == dc_early::kInstalled);
        CHECK(((Fn)(img + 0x300))(41) == 42 && g_seen == 41);
        CHECK(((Fn)(img + 0x300))(-7) == -6 && g_seen == -7);
        CHECK(((Fn)(img + 0x100))(1) == 2 && g_seen == -7);
        CHECK(g_hs.count[0] == 2 && g_hs.count[1] == 1);
    }
    {   // multi-instruction displacement: push/sub prologue (6) and flag-producing cmp (7)
        uint8_t* img = make_image(size);
        dc_early::Target t[2] = {{"push", 0x300, {}, 6}, {"cmp", 0x400, {}, 7}};
        memcpy(t[0].expect, kPush, 16); memcpy(t[1].expect, kCmp, 16);
        static dc_early::State s{};
        CHECK(dc_early::install(img, size, t, 2, s) == dc_early::kInstalled);
        CHECK(img[0x300] == 0xE9 && img[0x400] == 0xE9 && img[0x305] == kPush[5] && img[0x406] == kCmp[6]);
        CHECK(((Fn)(img + 0x300))(41) == 42 && ((Fn)(img + 0x300))(-1) == 0);
        CHECK(((Fn)(img + 0x400))(5) == 1 && ((Fn)(img + 0x400))(4) == 0 && ((Fn)(img + 0x400))(6) == 0);
        CHECK(s.count[0] == 2 && s.count[1] == 3);
    }
    {   // bad displaced length (4, 15) and out-of-image RVA refused before any write
        uint8_t* img = make_image(size);
        dc_early::Target t[1] = {{"a", 0x100, {}, 4}}; memcpy(t[0].expect, kFn, 16);
        static dc_early::State s{};
        CHECK(dc_early::install(img, size, t, 1, s) == dc_early::kBytesMismatch);
        t[0].displaced = 15;
        CHECK(dc_early::install(img, size, t, 1, s) == dc_early::kBytesMismatch);
        dc_early::Target u[1] = {{"a", 0xFF8, {}, 5}};
        CHECK(dc_early::install(img, size, u, 1, s) == dc_early::kBytesMismatch);
        CHECK(memcmp(img + 0x100, kFn, 16) == 0);
    }
    printf(fails ? "harness: %d FAIL\n" : "harness: PASS\n", fails);
    return fails != 0;
}
