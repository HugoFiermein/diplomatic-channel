#pragma once
#include "native_slider_fence.h"
#include <cmath>
#include <cstring>
#ifndef DC_SLIDER_RETURN_ADDRESS
#include <intrin.h>
#define DC_SLIDER_RETURN_ADDRESS() _ReturnAddress()
#endif

namespace dc_slider_runtime {
using FactoryFn = void*(__fastcall*)(void*, void*, void*);
using CtorFn = void*(__fastcall*)(void*, void*, void*, void*, void*, void*, void*, void*, void*,
    std::uint64_t, std::uint64_t, std::uint64_t, float, float, float, float, void*,
    std::int32_t, std::uint8_t, std::uint8_t, std::int32_t);
using CommonFn = void(__fastcall*)(void*, std::int64_t, std::uintptr_t, std::uint8_t);
using PreviewFn = void(__fastcall*)(void*, float);
using NormalizeFn = std::int64_t*(__fastcall*)(void*, std::int64_t*, const std::int64_t*);
using RangeFn = std::uintptr_t(__fastcall*)(void*, const void*);
using DtorFn = void*(__fastcall*)(void*, std::uint32_t);
static FactoryFn original_factory = nullptr;
static CtorFn original_ctor = nullptr;
static CommonFn original_common = nullptr;
static PreviewFn original_preview = nullptr;
static NormalizeFn original_normalize = nullptr;
static RangeFn original_range = nullptr;
static DtorFn original_dtor = nullptr;
static dc_slider_fence::Fence fence;
static std::mutex initial_mutex;
static int initial_value = -1;

struct FactoryFrame {
    FactoryFrame* parent;
    void* type;
    dc_slider_candidate::FactoryTicket factory;
    dc_slider_fence::Ticket construction{};
    bool entered = false;
};
struct CommonFrame {
    CommonFrame* parent;
    void* identity;
    dc_slider_fence::Ticket ticket;
};
struct PreviewFrame { PreviewFrame* parent; void* identity; bool selected; };
static thread_local FactoryFrame* factory_frame = nullptr;
static thread_local CommonFrame* common_frame = nullptr;
static thread_local PreviewFrame* preview_frame = nullptr;

// The native candidate must use /EHa so SEH also unwinds these metadata guards.
template<class Frame> struct FrameScope {
    Frame*& slot;
    Frame* parent;
    bool selected, completed = false;
    FrameScope(Frame*& target, Frame* current, bool owned)
        : slot(target), parent(target), selected(owned) { slot = current; }
    ~FrameScope() {
        slot = parent;
        if (selected && !completed) fence.Invalidate();
    }
};

static bool ConfigureInitial(int value) {
    if (value < 0 || value > 100) return false;
    std::lock_guard<std::mutex> lock(initial_mutex);
    initial_value = value;
    return true;
}
static int Initial() {
    std::lock_guard<std::mutex> lock(initial_mutex);
    return initial_value;
}
static bool MatchesType(void* type) {
    __try {
        if (!type || *reinterpret_cast<void**>(type) != g_base + 0x2bd00c8) return false;
        const auto* name = reinterpret_cast<const MsvcString*>(static_cast<std::uint8_t*>(type) + 0x28);
        static constexpr char expected[] = "dc_local_config_favorability";
        if (name->size != sizeof(expected) - 1 || name->cap < name->size || name->cap > 256) return false;
        return std::memcmp(StrData(name), expected, sizeof(expected) - 1) == 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static bool RangeMatches(void* range) {
    __try {
        auto* p = static_cast<std::uint8_t*>(range);
        return *reinterpret_cast<std::int64_t*>(p) == 0 &&
            *reinterpret_cast<std::int64_t*>(p + 8) == 10000000 &&
            *reinterpret_cast<std::int64_t*>(p + 16) == 100000 &&
            *reinterpret_cast<std::int32_t*>(p + 24) == 101;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static bool CopyScalar(const std::int64_t* pointer, std::int64_t* value) {
    __try {
        if (!pointer) return false;
        *value = *pointer;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static void* __fastcall Factory(void* type, void* arg2, void* arg3) {
    const bool selected = MatchesType(type);
    FactoryFrame frame{factory_frame, selected ? type : nullptr,
        selected ? fence.FactoryBegin() : dc_slider_candidate::FactoryTicket{}};
    FrameScope<FactoryFrame> scope(factory_frame, &frame, selected);
    void* result = original_factory(type, arg2, arg3);
    scope.completed = true;
    if (selected) fence.Created(frame.construction, result, GetCurrentThreadId());
    return result;
}
static void* __fastcall Constructor(void* self, void* type, void* arg3, void* arg4, void* arg5,
    void* arg6, void* arg7, void* arg8, void* arg9, std::uint64_t arg10, std::uint64_t arg11,
    std::uint64_t arg12, float maximum, float minimum, float start, float step, void* temp17,
    std::int32_t horizontal, std::uint8_t flag19, std::uint8_t flag20, std::int32_t arg21) {
    auto* frame = factory_frame;
    const bool selected = frame && frame->type == type && type && arg5 == type &&
        DC_SLIDER_RETURN_ADDRESS() == g_base + 0x23f4ec1;
    if (selected) {
        const int initial = maximum == 100.0f && minimum == 0.0f && step == 1.0f && horizontal == 1
            ? Initial() : -1;
        frame->construction = fence.Constructing(frame->entered ? dc_slider_candidate::FactoryTicket{} :
            frame->factory, self, initial, GetCurrentThreadId());
        frame->entered = true;
        if (frame->construction.generation) start = static_cast<float>(initial);
    }
    return original_ctor(self, type, arg3, arg4, arg5, arg6, arg7, arg8, arg9,
        arg10, arg11, arg12, maximum, minimum, start, step, temp17, horizontal, flag19, flag20, arg21);
}
static void __fastcall Common(void* object, std::int64_t delta, std::uintptr_t opaque, std::uint8_t notify) {
    CommonFrame frame{common_frame, object, fence.Begin(object, GetCurrentThreadId())};
    FrameScope<CommonFrame> scope(common_frame, &frame, frame.ticket.generation != 0);
    original_common(object, delta, opaque, notify);
    scope.completed = true;
    if (frame.ticket.generation) fence.End(frame.ticket, GetCurrentThreadId());
}
static void __fastcall Preview(void* object, float position) {
    PreviewFrame frame{preview_frame, object, fence.Preview(object, GetCurrentThreadId())};
    FrameScope<PreviewFrame> scope(preview_frame, &frame, frame.selected);
    original_preview(object, position);
    scope.completed = true;
}
static std::int64_t* __fastcall Normalize(void* range, std::int64_t* output, const std::int64_t* candidate) {
    const auto caller = DC_SLIDER_RETURN_ADDRESS();
    auto* frame = common_frame;
    const bool common = caller == g_base + 0x231772c && frame && frame->ticket.generation &&
        range == static_cast<std::uint8_t*>(frame->identity) + 0x1790;
    const bool preview = (caller == g_base + 0x2319934 || caller == g_base + 0x2319835) &&
        preview_frame && preview_frame->selected &&
        range == static_cast<std::uint8_t*>(preview_frame->identity) + 0x1790;
    std::int64_t local = 0;
    const bool valid = (common || preview) && RangeMatches(range) && CopyScalar(candidate, &local);
    if (!valid) {
        auto* result = original_normalize(range, output, candidate);
        if (common) fence.Sample(frame->ticket, -1, GetCurrentThreadId());
        return result;
    }
    local = dc_slider_candidate::SoftSnap(local);
    auto* result = original_normalize(range, output, &local);
    std::int64_t copied = -1;
    if (result != output || !CopyScalar(output, &copied)) copied = -1;
    if (common) fence.Sample(frame->ticket, copied, GetCurrentThreadId());
    return result;
}
static std::uintptr_t __fastcall Range(void* subobject, const void* range32) {
    auto* identity = reinterpret_cast<void*>(reinterpret_cast<std::uintptr_t>(subobject) - 0x80);
    fence.RangeChanging(identity);
    return original_range(subobject, range32);
}
static void* __fastcall Destructor(void* object, std::uint32_t flags) {
    fence.Destroyed(object);
    return original_dtor(object, flags);
}
static bool Pin(std::uintptr_t rva, const unsigned char* bytes, std::size_t length) {
    __try { return g_base && std::memcmp(g_base + rva, bytes, length) == 0; }
    __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}
// Registration only: required-hooks caller must MH_Uninitialize on any failure;
// never enable a partial chain or retry Prepare without that cleanup.
static bool Prepare() {
    static const unsigned char factory[] = {0x48,0x89,0x5c,0x24,0x08,0x48,0x89,0x54,0x24,0x10,
        0x55,0x56,0x57,0x41,0x54,0x41,0x55,0x41,0x56,0x41,0x57,0x48,0x81,0xec,0xe0,0,0,0};
    static const unsigned char ctor[] = {0x48,0x8b,0xc4,0x48,0x89,0x58,0x10,0x48,0x89,0x70,0x18,
        0x48,0x89,0x78,0x20,0x48,0x89,0x48,0x08,0x55,0x41,0x54,0x41,0x55,0x41,0x56,0x41,0x57};
    static const unsigned char common[] = {0x40,0x53,0x56,0x41,0x56,0x48,0x83,0xec,0x40,
        0xf3,0x0f,0x10,0x89,0x84,0x17,0,0,0x45,0x33,0xf6,0x0f,0x29,0x74,0x24,0x30,0x48,0x8b,0xf1};
    static const unsigned char preview[] = {0x48,0x89,0x5c,0x24,0x10,0x48,0x89,0x74,0x24,0x20,
        0x57,0x48,0x83,0xec,0x60,0x83,0xb9,0xb0,0x17,0,0,0,0x48,0x8d,0xb1,0x80,0,0,0};
    static const unsigned char normalize[] = {0x40,0x55,0x56,0x41,0x56,0x41,0x57,0x48,0x83,0xec,0x28,
        0x49,0x8b,0x30,0x49,0x8b,0xe8,0x48,0x8b,0x41,0x08,0x4c,0x8b,0xf2};
    static const unsigned char range[] = {0x48,0x89,0x5c,0x24,0x18,0x57,0x48,0x83,0xec,0x30,
        0x0f,0x10,0x02,0x48,0x8b,0xd9,0x0f,0x11,0x81,0x10,0x17,0,0,0x0f,0x10,0x4a,0x10};
    static const unsigned char dtor[] = {0x48,0x89,0x5c,0x24,0x08,0x48,0x89,0x6c,0x24,0x10,
        0x48,0x89,0x74,0x24,0x18,0x57,0x48,0x83,0xec,0x20,0x48,0x8d,0x05,0x95,0x5a,0x8a,0};
    if (!Pin(0x23f4d50, factory, sizeof factory) || !Pin(0x23162e0, ctor, sizeof ctor) ||
        !Pin(0x2317660, common, sizeof common) || !Pin(0x2319730, preview, sizeof preview) ||
        !Pin(0x2403260, normalize, sizeof normalize) || !Pin(0x2318e90, range, sizeof range) ||
        !Pin(0x2317420, dtor, sizeof dtor)) return false;
    return MH_CreateHook(g_base + 0x23f4d50, &Factory, reinterpret_cast<void**>(&original_factory)) == MH_OK &&
        MH_CreateHook(g_base + 0x23162e0, &Constructor, reinterpret_cast<void**>(&original_ctor)) == MH_OK &&
        MH_CreateHook(g_base + 0x2317660, &Common, reinterpret_cast<void**>(&original_common)) == MH_OK &&
        MH_CreateHook(g_base + 0x2319730, &Preview, reinterpret_cast<void**>(&original_preview)) == MH_OK &&
        MH_CreateHook(g_base + 0x2403260, &Normalize, reinterpret_cast<void**>(&original_normalize)) == MH_OK &&
        MH_CreateHook(g_base + 0x2318e90, &Range, reinterpret_cast<void**>(&original_range)) == MH_OK &&
        MH_CreateHook(g_base + 0x2317420, &Destructor, reinterpret_cast<void**>(&original_dtor)) == MH_OK;
}
} // namespace dc_slider_runtime
