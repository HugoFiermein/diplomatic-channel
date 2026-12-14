#pragma once
#include <cstdint>
#include <cstring>

// Include after RawBoxName; requires the full PinnedGame/ScanEditBox checks.
namespace dc_chat_input {
using ObserverFn = bool(__fastcall*)(void* observable, void* buffer, void* key_event);
static ObserverFn original = nullptr;
static constexpr std::uintptr_t kObserverRva = 0x2372f10;
static constexpr std::uintptr_t kVtableRva = 0x2bc4c08;

static bool OwnsKeyboardEvent(void* observable, void* buffer, void* key_event) {
    if (!buffer || observable != buffer || !key_event) return false;
    __try {
        auto* widget = reinterpret_cast<std::uint8_t*>(
            reinterpret_cast<std::uintptr_t>(buffer) - 0x80);
        if ((widget[0x75] & 0x0c) != 0x08 || !(widget[0x281] & 1) ||
            (widget[0x281] & 2)) return false;
        void* context = *reinterpret_cast<void**>(widget + 0x68);
        if (!context || *reinterpret_cast<void**>(
                static_cast<std::uint8_t*>(context) + 0x138) != widget) return false;
        char name[128];
        return RawBoxName(widget, name, sizeof name) && std::strcmp(name, "dc_local_input") == 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}

static bool __fastcall Observer(void* observable, void* buffer, void* key_event) {
    const bool owned = OwnsKeyboardEvent(observable, buffer, key_event);
    const bool result = original(observable, buffer, key_event);
    return result || owned;
}

static bool Matches(std::uintptr_t rva, const unsigned char* expected, std::size_t length) {
    __try {
        return std::memcmp(g_base + rva, expected, length) == 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}

static bool Prepare() {
    static const unsigned char entry[] = {
        0x48, 0x89, 0x5c, 0x24, 0x08, 0x48, 0x89, 0x6c, 0x24, 0x10,
        0x48, 0x89, 0x74, 0x24, 0x18, 0x57, 0x48, 0x83, 0xec, 0x20};
    static const unsigned char call[] = {0xe8, 0x3f, 0x0a, 0x00, 0x00, 0x44, 0x0f, 0xb6, 0xe8};
    static const unsigned char handled_call[] = {0xe8, 0xdb, 0x25, 0x72, 0xff};
    if (!g_base || g_editBoxVt != g_base + kVtableRva ||
        !Matches(kObserverRva, entry, sizeof entry) ||
        !Matches(0x23724cc, call, sizeof call) ||
        !Matches(0x2375580, handled_call, sizeof handled_call)) return false;
    __try {
        if (reinterpret_cast<void**>(g_base + kVtableRva)[2] != g_base + 0x2375340)
            return false;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
    return MH_CreateHook(g_base + kObserverRva, &Observer,
                         reinterpret_cast<void**>(&original)) == MH_OK;
}
} // namespace dc_chat_input
