#include <cstdint>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

// Test only: arrays replace game objects; no SEH/OS hooks are installed.
#define __try try
#define __except(value) catch (...)
#define EXCEPTION_EXECUTE_HANDLER 1
#ifndef _MSC_VER
#define __fastcall
#endif
static unsigned char* g_base = nullptr;
static void* g_editBoxVt = reinterpret_cast<void*>(0x1234);
static constexpr int MH_OK = 0;
static int hook_calls = 0;
template<class F> static int MH_CreateHook(void*, F, void**) { ++hook_calls; return MH_OK; }
static const char* box_name = "dc_local_input";
static bool RawBoxName(void* box, char* out, std::size_t cap) {
    if (*reinterpret_cast<void**>(box) != g_editBoxVt || std::strlen(box_name) >= cap) return false;
    std::strcpy(out, box_name);
    return true;
}
#include "native_chat_input.h"

static void require(bool ok, const char* message) {
    if (!ok) { std::fprintf(stderr, "%s\n", message); std::exit(1); }
}
struct Fixture {
    alignas(void*) unsigned char box[0x288] = {};
    alignas(void*) unsigned char context[0x140] = {};
    alignas(void*) unsigned char event[0xa0] = {};
    int calls = 0, edits = 0, hotkeys = 0, observer_calls = 0;
    bool blur_in_original = false, invalidate_in_original = false;
    bool result = false, different_observable = false;
    unsigned event_type = 1, subscribers = 0;
    void* buffer() { return box + 0x80; }
    Fixture() {
        *reinterpret_cast<void**>(box) = g_editBoxVt;
        *reinterpret_cast<void**>(box + 0x68) = context;
        *reinterpret_cast<void**>(context + 0x138) = box;
        box[0x75] = 8;
        box[0x281] = 1;
    }
    void dispatch();
};
static Fixture* current = nullptr;
static bool __fastcall Original(void* observable, void* buffer, void* key_event) {
    require(buffer == current->buffer() && key_event == current->event &&
            observable == (current->different_observable ? current->context : buffer),
            "original observer ABI arguments changed");
    ++current->calls;
    require(current->event[0x80] == 0, "engine event changed before observers");
    current->observer_calls += current->subscribers;
    if (current->blur_in_original) {
        *reinterpret_cast<void**>(current->context + 0x138) = nullptr;
        current->box[0x281] &= ~1;
    }
    if (current->invalidate_in_original) {
        std::memset(current->box, 0x55, sizeof current->box);
        std::memset(current->context, 0x55, sizeof current->context);
        std::memset(current->event, 0x55, sizeof current->event);
    }
    return current->result;
}
void Fixture::dispatch() {
    current = this;
    dc_chat_input::original = Original;
    event[0x80] = 0;
    ++edits;  // The engine handles editing before the observer fallback.
    bool handled = false;
    if (event_type == 1)
        handled = dc_chat_input::Observer(different_observable ? context : buffer(), buffer(), event);
    if (!handled) ++hotkeys;
}

int main(int argc, char** argv) {
    require(argc == 2, "case required");
    const std::string test = argv[1];
    Fixture f;
    if (test == "focused") {
        f.dispatch();
        require(f.calls == 1 && f.edits == 1 && f.hotkeys == 0 && f.event[0x80] == 0,
                "focused fallback leaked or mutated engine event");
    } else if (test == "other_fields") {
        for (const char* name : {"dc_message", "dc_local_config_url", "dc_local_config_model",
                "dc_local_input_extra", "other_mod_input", "DC_LOCAL_INPUT", "dc_local_inpu"}) {
            box_name = name;
            f.dispatch();
        }
        require(f.hotkeys == 7 && f.calls == 7, "unrelated field consumed");
    } else if (test == "blur_close") {
        f.dispatch();
        f.box[0x281] = 0; f.dispatch();
        f.box[0x281] = 1; f.box[0x75] = 0; f.dispatch();
        f.box[0x75] = 0x0c; f.dispatch();
        f.box[0x75] = 8; f.box[0x281] = 3; f.dispatch();
        require(f.hotkeys == 4 && f.calls == 5, "blur/closed/disabled retained suppression");
    } else if (test == "non_keyboard") {
        for (unsigned type : {0u, 2u, 3u, 0xffffffffu}) {
            f.event_type = type; f.dispatch();
        }
        require(f.hotkeys == 4 && f.calls == 0, "non-keyboard path reached keyboard fallback");
    } else if (test == "stale_focus") {
        *reinterpret_cast<void**>(f.context + 0x138) = f.context; f.dispatch();
        *reinterpret_cast<void**>(f.context + 0x138) = nullptr; f.dispatch();
        *reinterpret_cast<void**>(f.box + 0x68) = nullptr; f.dispatch();
        require(f.hotkeys == 3, "cached focus bit overrode actual owner");
    } else if (test == "mid_dispatch_blur") {
        f.blur_in_original = true; f.dispatch();
        require(f.hotkeys == 0, "owned key leaked after original blurred field");
        f.dispatch();
        require(f.hotkeys == 1 && f.calls == 2, "next key suppressed after blur");
    } else if (test == "repeat") {
        for (int i = 0; i < 100; ++i) f.dispatch();
        require(f.hotkeys == 0 && f.edits == 100, "repeat leaked or stopped edits");
        *reinterpret_cast<void**>(f.context + 0x138) = nullptr; f.dispatch();
        require(f.hotkeys == 1, "suppression latched globally");
    } else if (test == "invalid") {
        require(!dc_chat_input::OwnsKeyboardEvent(nullptr, nullptr, f.event), "null buffer accepted");
        require(!dc_chat_input::OwnsKeyboardEvent(f.buffer(), f.buffer(), nullptr), "null event accepted");
        f.different_observable = true; f.dispatch();
        f.different_observable = false; *reinterpret_cast<void**>(f.box) = nullptr; f.dispatch();
        require(f.hotkeys == 2 && f.calls == 2, "wrong observable/vtable consumed");
    } else if (test == "observers") {
        f.subscribers = 3;
        f.dispatch();
        require(f.observer_calls == 3 && f.hotkeys == 0, "nonempty observer list skipped");
        box_name = "dc_local_config_url";
        f.result = true; f.dispatch();
        require(f.observer_calls == 6 && f.hotkeys == 0, "original true result lost");
        f.result = false; f.dispatch();
        require(f.observer_calls == 9 && f.hotkeys == 1, "original false result changed outside message");
    } else if (test == "callback_invalidation") {
        f.invalidate_in_original = true; f.dispatch();
        require(f.hotkeys == 0 && f.calls == 1, "ownership recomputed after callback");
        for (auto byte : f.event) require(byte == 0x55, "event written after callback");
    } else if (test == "prepare") {
        std::vector<unsigned char> image(dc_chat_input::kVtableRva + 0x20);
        g_base = image.data();
        g_editBoxVt = g_base + dc_chat_input::kVtableRva;
        const unsigned char entry[] = {0x48,0x89,0x5c,0x24,0x08,0x48,0x89,0x6c,0x24,0x10,
                                       0x48,0x89,0x74,0x24,0x18,0x57,0x48,0x83,0xec,0x20};
        const unsigned char call[] = {0xe8,0x3f,0x0a,0,0,0x44,0x0f,0xb6,0xe8};
        const unsigned char handled[] = {0xe8,0xdb,0x25,0x72,0xff};
        std::memcpy(g_base + dc_chat_input::kObserverRva, entry, sizeof entry);
        std::memcpy(g_base + 0x23724cc, call, sizeof call);
        std::memcpy(g_base + 0x2375580, handled, sizeof handled);
        reinterpret_cast<void**>(g_editBoxVt)[2] = g_base + 0x2375340;
        require(dc_chat_input::Prepare() && hook_calls == 1, "valid pinned layout rejected");
        for (std::uintptr_t rva : {dc_chat_input::kObserverRva, std::uintptr_t(0x23724cc),
                                   std::uintptr_t(0x2375580)}) {
            g_base[rva] ^= 1;
            require(!dc_chat_input::Prepare() && hook_calls == 1, "unknown code hooked");
            g_base[rva] ^= 1;
        }
        reinterpret_cast<void**>(g_editBoxVt)[2] = nullptr;
        require(!dc_chat_input::Prepare(), "wrong event vtable accepted");
        g_editBoxVt = nullptr;
        require(!dc_chat_input::Prepare(), "unknown vtable accepted");
    } else { require(false, "unknown case"); }
}
