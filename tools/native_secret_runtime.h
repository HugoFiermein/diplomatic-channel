#pragma once
#include <atomic>
#include <array>
#include <sstream>

namespace dc_secret {
using FactoryFn = void*(__fastcall*)(void*, void*, void*, void*, const void*);
static FactoryFn original_factory = nullptr;
static std::atomic<DWORD> owner{0};
struct Field { void* box = nullptr; std::uint64_t generation = 0; };
static std::array<Field, 2> fields{};
static std::uint64_t serial = 0, window_generation = 0;
static std::string window, saved_context, saved_key;
static bool filled = false;
static bool cleared = false, initializing = false, reveal = false, cleanup = false, mask_dirty = true;
static bool Reserved(const std::string& name) {
    return name == "dc_local_api_key" || name == "dc_local_api_key_current";
}
static int Role(const char* name) {
    return std::strcmp(name, "dc_local_api_key") == 0 ? 0 : std::strcmp(name, "dc_local_api_key_current") == 0 ? 1 : -1;
}
static void Wipe(std::string& value) {
    if (!value.empty()) SecureZeroMemory(&value[0], value.size());
    value.clear();
}
static bool OnThread() { return owner.load() == GetCurrentThreadId(); }
static bool Live(unsigned role, Field field) {
    if (!OnThread() || !field.box || fields[role].box != field.box || fields[role].generation != field.generation) return false;
    char name[128];
    return RawBoxName(field.box, name, sizeof name) && Role(name) == static_cast<int>(role);
}
static bool Current() {
    return OnThread() && !window.empty() && window == dc_slider_binding::protocol.WindowContext();
}
static bool Read(unsigned role, std::string& value) {
    const auto field = fields[role];
    if (!Live(role, field) || RawBoxLen(field.box) < 0 || RawBoxLen(field.box) > 4096 || !ReadBoxUtf8(field.box, value) || value.size() > 4096) return false;
    for (const unsigned char c : value) if (c < 33 || c == 127) return false;
    return Live(role, field);
}
static bool Set(unsigned role, const std::string& value) {
    const auto field = fields[role];
    return Live(role, field) && RawBoxSetText(field.box, value.c_str()) && Live(role, field);
}
static bool RawMask(void* box, bool mask) {
    __try {
#ifdef DC_SECRET_MASK
        DC_SECRET_MASK(box, mask);
#else
        reinterpret_cast<void(__fastcall*)(void*, bool)>(g_base + 0x2375800)(box, mask);
#endif
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static bool Mask(unsigned role) {
    const auto field = fields[role];
    if (!Live(role, field) || !RawMask(field.box, !reveal) || !Live(role, field)) return false;
    g_ebRefresh(field.box);
    return Live(role, field);
}
static bool EnsureInit() {
    if (!Current()) return false;
    if (cleared || initializing) return true;
    initializing = true;
    cleared = true;
    const bool result = Set(0, "") && Set(1, "") && Mask(0) && Mask(1) && Current();
    initializing = false;
    if (!result) cleared = false;
    return result;
}
static bool BeforeInsert(const char* name) {
    return !Reserved(name) || EnsureInit();
}
static void Destroyed(void* box) {
    if (!OnThread()) return;
    for (auto& field : fields) if (field.box == box) {
        field = {};
        ++serial;
        window.clear(); cleared = false;
        Wipe(saved_key); saved_context.clear();
    }
}
static int TypeRole(void* type) {
    __try {
        if (!type || *reinterpret_cast<void**>(type) != g_base + 0x2bcc518) return -1;
        const auto* name = reinterpret_cast<const MsvcString*>(static_cast<std::uint8_t*>(type) + 0x28);
        if (name->size > 64 || name->cap < name->size) return -1;
        char copied[65]; std::memcpy(copied, StrData(name), name->size); copied[name->size] = 0;
        return Role(copied);
    } __except (EXCEPTION_EXECUTE_HANDLER) { return -1; }
}
static void* __fastcall Factory(void* type, void* a2, void* a3, void* a4, const void* a5) {
    const int role = TypeRole(type);
    DWORD empty = 0;
    if (role >= 0) owner.compare_exchange_strong(empty, GetCurrentThreadId());
    const auto epoch = OnThread() ? serial : 0;
    void* result = original_factory(type, a2, a3, a4, a5);
    if (role >= 0 && OnThread() && serial == epoch && result) {
        if (fields[role].box || serial == UINT64_MAX) { window.clear(); return result; }
        fields[role] = {result, ++serial};
        Mask(role);
    }
    return result;
}
static void Observe(const std::string& line) {
    if (!OnThread()) return;
    const auto current = dc_slider_binding::protocol.WindowContext();
    dc_slider_protocol::Event event;
    const bool parsed = dc_slider_protocol::Parse(line, event);
    if (current != window && (current.empty() || (parsed && event.op == "config_open"))) {
        cleanup = current.empty();
        window = current; cleared = filled = false; reveal = false; mask_dirty = true;
        window_generation = ++serial;
        Wipe(saved_key); saved_context.clear();
    }
    const bool matches = parsed &&
        event.epoch + " " + event.campaign + " " + event.tag + " " + event.revision == window;
    if (matches && event.op == "key_show") { reveal = true; mask_dirty = true; }
    if (matches && event.op == "key_hide") { reveal = false; mask_dirty = true; }
    if (matches && event.op == "config" && dc_slider_binding::protocol.AcceptedSave(event)) {
        const auto context = dc_slider_binding::protocol.SavedContext();
        if (context == saved_context) return;
        Wipe(saved_key); saved_context.clear();
        if (Current() && cleared && !context.empty() && Read(0, saved_key)) saved_context = context;
        else Wipe(saved_key);
    }
}
static void Tick() {
    if (!OnThread()) return;
    if (!window.empty() && !Current()) { window.clear(); cleanup = true; cleared = false; Wipe(saved_key); saved_context.clear(); }
    if (cleanup) { cleanup = false; reveal = false; Set(0, ""); Set(1, ""); Mask(0); Mask(1); }
    if (Current() && EnsureInit() && mask_dirty) {
        mask_dirty = false;
        Mask(0); Mask(1);
    }
}
static std::string Hex(const std::string& value) {
    if (value.empty()) return "-";
    std::string result; result.reserve(value.size() * 2);
    for (const unsigned char c : value) { result += "0123456789abcdef"[c >> 4]; result += "0123456789abcdef"[c & 15]; }
    return result;
}
static bool Unhex(const std::string& text, std::string& value) {
    if (text == "-") { value.clear(); return true; }
    if (text.empty() || text.size() > 8192 || text.size() % 2) return false;
    const auto digit = [](char c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1; };
    for (std::size_t i = 0; i < text.size(); i += 2) {
        const int a = digit(text[i]), b = digit(text[i + 1]);
        if (a < 0 || b < 0 || (a * 16 + b) < 33 || (a * 16 + b) == 127) return false;
        value += static_cast<char>(a * 16 + b);
    }
    return true;
}
static std::string Command(const std::string& command) {
    if (!Current()) return "FAIL key window unavailable";
    const std::string open = "bridge.key.open ", read = "bridge.key.read_new ", finish = "bridge.key.finish ";
    if (command.rfind(read, 0) == 0) {
        const auto context = command.substr(read.size());
        if (context.empty() || context != saved_context || context != dc_slider_binding::protocol.SavedContext()) return "FAIL key snapshot unavailable";
        return "OK key " + Hex(saved_key);
    }
    const auto split = command.find_last_of(' ');
    if (split == std::string::npos) return "FAIL invalid key request";
    std::string value;
    if (!Unhex(command.substr(split + 1), value)) return "FAIL invalid key data";
    struct Erase { std::string& value; ~Erase() { Wipe(value); } } erase{value};
    if (command.rfind(open, 0) == 0) {
        if (filled || command.substr(open.size(), split - open.size()) != window || !EnsureInit()) return "FAIL key open unavailable";
        filled = true;
        if (!Set(1, value)) return "FAIL key open unavailable";
        return "OK opened " + std::to_string(window_generation);
    }
    if (command.rfind(finish, 0) == 0) {
        const auto mode = command.rfind(' ', split - 1);
        if (mode == std::string::npos || command.substr(finish.size(), mode - finish.size()) != saved_context || saved_context.empty()) return "FAIL key save unavailable";
        const auto operation = command.substr(mode + 1, split - mode - 1);
        if (operation != "commit" && operation != "refresh") return "FAIL invalid key completion";
        filled = true;
        if (!Set(1, value)) return "FAIL key current unavailable";
        std::string draft;
        if (operation == "commit") {
            if (!Read(0, draft)) return "FAIL key new field unavailable";
            if (draft == saved_key && !Set(0, "")) {
                Wipe(draft);
                return "FAIL key new field not cleared";
            }
        }
        Wipe(draft); Wipe(saved_key); saved_context.clear();
        return "OK updated";
    }
    return "FAIL key operation unavailable";
}
static bool Prepare() {
    static const unsigned char factory[] = {0x48,0x89,0x5c,0x24,0x08,0x48,0x89,0x6c,0x24,0x10,0x48,0x89,0x74,0x24,0x18,0x57,0x48,0x83,0xec,0x50,0x49,0x8b,0xf9,0x49,0x8b,0xf0,0x48,0x8b,0xea,0x48,0x8b,0xd9};
    if (!dc_chat_input::Matches(0x23e9d20, factory, sizeof factory)) return false;
    dc_slider_binding::on_event = &Observe;
    return MH_CreateHook(g_base + 0x23e9d20, &Factory, reinterpret_cast<void**>(&original_factory)) == MH_OK;
}
} // namespace dc_secret
