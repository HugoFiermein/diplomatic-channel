#pragma once
#include <algorithm>
#include "native_slider_observer.h"

namespace dc_slider_diagnostic {
using FactoryFn = void*(__fastcall*)(void*, void*, void*);
using DtorFn = void*(__fastcall*)(void*, std::uint32_t);
using DragFn = void(__fastcall*)(void*, void*, std::uint64_t, std::uint64_t);
using ReleaseFn = void(__fastcall*)(void*);
static FactoryFn original_factory = nullptr;
static DtorFn original_dtor = nullptr;
static DragFn original_drag = nullptr;
static ReleaseFn original_release = nullptr;

static constexpr std::size_t FactoryRva = 0x23F4D50, DtorRva = 0x2317420;
static constexpr std::size_t DragRva = 0x2319A30, ReleaseRva = 0x2319A60;
static constexpr unsigned char FactoryBytes[] = {
    0x48,0x89,0x5C,0x24,0x08,0x48,0x89,0x54,0x24,0x10,0x55,0x56,0x57,0x41,0x54,0x41,
    0x55,0x41,0x56,0x41,0x57,0x48,0x81,0xEC,0xE0,0x00,0x00,0x00,0x4D,0x8B,0xE8};
static constexpr unsigned char DtorBytes[] = {
    0x48,0x89,0x5C,0x24,0x08,0x48,0x89,0x6C,0x24,0x10,0x48,0x89,0x74,0x24,0x18,0x57,
    0x48,0x83,0xEC,0x20,0x48,0x8D,0x05,0x95,0x5A,0x8A,0x00,0x8B,0xFA,0x48,0x89,0x01};
static constexpr unsigned char DragBytes[] = {
    0x48,0x83,0xEC,0x28,0x44,0x89,0x44,0x24,0x30,0x48,0x8D,0x54,0x24,0x30,0x49,0xC1,
    0xE8,0x20,0x44,0x89,0x44,0x24,0x34,0xC6,0x81,0xBC,0x00,0x00,0x00,0x01};
static constexpr unsigned char ReleaseBytes[] = {
    0x48,0x89,0x5C,0x24,0x08,0x57,0x48,0x83,0xEC,0x20,0x33,0xC0,0xC6,0x81,0xBC,0x00,
    0x00,0x00,0x00,0x48,0x8B,0x99,0x88,0x00,0x00,0x00};

static std::mutex event_mutex;
static std::array<dc_slider_observer::Event, dc_slider_observer::Observer::LogLimit + 1> event_buffer;
static std::size_t event_count = 0;
static unsigned event_dropped = 0;
static void Record(const dc_slider_observer::Event& event) {
    std::lock_guard<std::mutex> lock(event_mutex);
    if (event_count < event_buffer.size()) event_buffer[event_count++] = event;
    else ++event_dropped;
}
static void Flush() {
    std::array<dc_slider_observer::Event, dc_slider_observer::Observer::LogLimit + 1> batch;
    std::size_t count;
    unsigned dropped;
    {
        std::lock_guard<std::mutex> lock(event_mutex);
        count = event_count;
        dropped = event_dropped;
        std::copy_n(event_buffer.begin(), count, batch.begin());
        event_count = 0;
        event_dropped = 0;
    }
    for (std::size_t i = 0; i < count; ++i) {
        const auto& event = batch[i];
        Log("slider_diag kind=%u role=%u gen=%llu frame=%llu thread=%u present_thread=%u live=%u active=%u",
            static_cast<unsigned>(event.kind), static_cast<unsigned>(event.role),
            static_cast<unsigned long long>(event.generation), static_cast<unsigned long long>(event.frame),
            event.thread, event.frame_thread, event.live, event.active);
    }
    if (dropped) Log("slider_diag queue_dropped=%u", dropped);
}
static dc_slider_observer::Observer observer(Record);

// Only the factory-owned Type is inspected, before calling the original factory.
static bool MatchesType(void* type) {
    __try {
        if (!type || *reinterpret_cast<void**>(type) != g_base + 0x2BD00C8) return false;
        const auto* name = reinterpret_cast<const MsvcString*>(static_cast<std::uint8_t*>(type) + 0x28);
        static constexpr char expected[] = "dc_local_diag_favorability";
        if (name->size != sizeof(expected) - 1 || name->cap < name->size || name->cap > 256) return false;
        return std::memcmp(StrData(name), expected, sizeof(expected) - 1) == 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static void* __fastcall Factory(void* type, void* context, void* manager) {
    const bool selected = MatchesType(type);
    void* result = original_factory(type, context, manager);
    if (selected) observer.Created(result, GetCurrentThreadId());
    return result;
}
static void* __fastcall Dtor(void* object, std::uint32_t flags) {
    observer.Destroyed(object, GetCurrentThreadId());
    return original_dtor(object, flags);
}
static void __fastcall Drag(void* object, void* child, std::uint64_t a, std::uint64_t b) {
    const auto ticket = observer.Begin(object, dc_slider_observer::Role::Drag, GetCurrentThreadId());
    original_drag(object, child, a, b);
    observer.End(ticket, GetCurrentThreadId());
}
static void __fastcall Release(void* object) {
    const auto ticket = observer.Begin(object, dc_slider_observer::Role::Release, GetCurrentThreadId());
    original_release(object);
    observer.End(ticket, GetCurrentThreadId());
}
static void Frame() { observer.Frame(GetCurrentThreadId()); }

static bool Prepare() {
    if (!g_base || std::memcmp(g_base + FactoryRva, FactoryBytes, sizeof FactoryBytes) ||
        std::memcmp(g_base + DtorRva, DtorBytes, sizeof DtorBytes) ||
        std::memcmp(g_base + DragRva, DragBytes, sizeof DragBytes) ||
        std::memcmp(g_base + ReleaseRva, ReleaseBytes, sizeof ReleaseBytes)) return false;
    if (*reinterpret_cast<void**>(g_base + 0x2BD00C8 + 0x48) != g_base + 0x667650 ||
        *reinterpret_cast<void**>(g_base + 0x2BBCED0 + 0xA8) != g_base + 0x2315590 ||
        *reinterpret_cast<void**>(g_base + 0x2BBCED0 + 0x38) != g_base + DtorRva) return false;
    return MH_CreateHook(g_base + FactoryRva, &Factory, reinterpret_cast<void**>(&original_factory)) == MH_OK &&
        MH_CreateHook(g_base + DtorRva, &Dtor, reinterpret_cast<void**>(&original_dtor)) == MH_OK &&
        MH_CreateHook(g_base + DragRva, &Drag, reinterpret_cast<void**>(&original_drag)) == MH_OK &&
        MH_CreateHook(g_base + ReleaseRva, &Release, reinterpret_cast<void**>(&original_release)) == MH_OK;
}
}
