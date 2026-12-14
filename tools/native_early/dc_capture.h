// Enter capture for the mod message field. Called from the enterNotify hook with the
// CTextBuffer the engine is notifying; reads only, never writes game memory.
// Layout (hoi4 1.20.2, tasks/baseline-editbox-1.20.2-result.md): box = buffer-0x80,
// box vtable CEditBox, type = [box+0x60] (CEditBoxType vtable), name = MSVC string at
// type+0x28, text = UTF-32 string at buffer+0x30 (inline while capacity <= 3).
#pragma once
#include <windows.h>
#include <stdint.h>
#include <string.h>

namespace dc_capture {

constexpr uint32_t kEditBoxVtable = 0x2BCDED8, kEditBoxTypeVtable = 0x2BD57E8;
constexpr char kField[] = "dc_local_input";
constexpr size_t kMaxChars = 2000;

struct State {
    SRWLOCK lock = SRWLOCK_INIT;
    volatile LONG64 owned = 0, rejected = 0, faults = 0;
    uint64_t seq = 0;          // guarded by lock
    uint32_t len = 0;
    bool truncated = false;
    uint32_t text[kMaxChars];
};

struct Copy { uint64_t seq; uint32_t len; bool truncated; uint32_t text[kMaxChars]; };

enum Result { kOwned, kRejected, kFault };

inline Result read_field(uint8_t* exe, void* buffer, uint32_t* out, uint32_t& len, bool& truncated) {
    __try {
        uint8_t* box = (uint8_t*)buffer - 0x80;
        if (*(uint8_t**)box != exe + kEditBoxVtable) return kRejected;
        uint8_t* type = *(uint8_t**)(box + 0x60);
        if (!type || *(uint8_t**)type != exe + kEditBoxTypeVtable) return kRejected;
        uint8_t* name = type + 0x28;
        const size_t nlen = *(size_t*)(name + 0x10), ncap = *(size_t*)(name + 0x18);
        const char* nptr = ncap > 15 ? *(const char**)name : (const char*)name;
        if (nlen != sizeof kField - 1 || memcmp(nptr, kField, nlen) != 0) return kRejected;
        uint8_t* str = (uint8_t*)buffer + 0x30;
        const size_t tlen = *(size_t*)(str + 0x10), tcap = *(size_t*)(str + 0x18);
        if (tlen > tcap) return kFault;
        const uint32_t* tptr = tcap > 3 ? *(const uint32_t**)str : (const uint32_t*)str;
        truncated = tlen > kMaxChars;
        len = (uint32_t)(truncated ? kMaxChars : tlen);
        memcpy(out, tptr, len * sizeof(uint32_t));
        return kOwned;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return kFault;
    }
}

inline void capture(uint8_t* exe, void* buffer, State& s) {
    static uint32_t scratch[kMaxChars];   // only the game thread delivering keys calls this
    uint32_t len = 0; bool truncated = false;
    const Result r = read_field(exe, buffer, scratch, len, truncated);
    if (r == kRejected) { InterlockedIncrement64(&s.rejected); return; }
    if (r == kFault) { InterlockedIncrement64(&s.faults); return; }
    AcquireSRWLockExclusive(&s.lock);
    memcpy(s.text, scratch, len * sizeof(uint32_t));
    s.len = len; s.truncated = truncated; s.seq++;
    ReleaseSRWLockExclusive(&s.lock);
    InterlockedIncrement64(&s.owned);
}

inline void snapshot(State& s, Copy& c) {
    AcquireSRWLockShared(&s.lock);
    c.seq = s.seq; c.len = s.len; c.truncated = s.truncated;
    memcpy(c.text, s.text, s.len * sizeof(uint32_t));
    ReleaseSRWLockShared(&s.lock);
}

// JSON string body (no quotes) as UTF-8; invalid code points become U+FFFD.
inline int json_utf8(const uint32_t* t, uint32_t n, char* out, int cap) {
    int k = 0;
    auto put = [&](char ch) { if (k < cap - 1) out[k++] = ch; };
    for (uint32_t i = 0; i < n; i++) {
        uint32_t c = t[i];
        if (c > 0x10FFFF || (c >= 0xD800 && c <= 0xDFFF)) c = 0xFFFD;
        if (c == '"' || c == '\\') { put('\\'); put((char)c); }
        else if (c < 0x20) { const char* hx = "0123456789abcdef"; put('\\'); put('u'); put('0'); put('0'); put(hx[c >> 4]); put(hx[c & 15]); }
        else if (c < 0x80) put((char)c);
        else if (c < 0x800) { put((char)(0xC0 | c >> 6)); put((char)(0x80 | (c & 0x3F))); }
        else if (c < 0x10000) { put((char)(0xE0 | c >> 12)); put((char)(0x80 | (c >> 6 & 0x3F))); put((char)(0x80 | (c & 0x3F))); }
        else { put((char)(0xF0 | c >> 18)); put((char)(0x80 | (c >> 12 & 0x3F))); put((char)(0x80 | (c >> 6 & 0x3F))); put((char)(0x80 | (c & 0x3F))); }
    }
    out[k] = 0;
    return k;
}

}  // namespace dc_capture
