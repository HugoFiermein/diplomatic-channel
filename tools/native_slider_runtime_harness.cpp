#include <cstdint>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>
#include <cmath>
#include <stdexcept>
#define __try try
#define __except(value) catch (...)
#define EXCEPTION_EXECUTE_HANDLER 1
#ifndef _MSC_VER
#define __fastcall
#endif
static unsigned char* g_base = nullptr;
static void* return_address = nullptr;
#define DC_SLIDER_RETURN_ADDRESS() return_address
struct MsvcString { union { const char* ptr; char buf[16]; }; std::size_t size, cap; };
static const char* StrData(const MsvcString* s) { return s->cap > 15 ? s->ptr : s->buf; }
static unsigned fixture_thread = 7;
static unsigned GetCurrentThreadId() { return fixture_thread; }
static constexpr int MH_OK = 0;
static unsigned hooks = 0;
template<class F> static int MH_CreateHook(void*, F, void**) { ++hooks; return MH_OK; }
#include "native_slider_runtime.h"
using namespace dc_slider_runtime;
static void require(bool ok, const char* message) {
    if (!ok) { std::fprintf(stderr, "%s\n", message); std::exit(1); }
}
alignas(16) static unsigned char object[0x1970] = {};
alignas(16) static unsigned char type[0x240] = {};
alignas(16) static unsigned char foreign_object[0x1970] = {};
static float expected_start = 76.0f;
static bool nested_foreign = false;
static void* ptr(unsigned n) { return reinterpret_cast<void*>(std::uintptr_t(n)); }
static unsigned factory_calls = 0, ctor_calls = 0, common_calls = 0, normalizer_calls = 0;
static bool nested = false, destroy_callback = false, bad_return = false, construction_update = false;
static float last_position = -1;
static bool throw_factory = false, throw_common = false, throw_preview = false;
static std::int64_t* __fastcall FakeNormalize(void* range, std::int64_t* output, const std::int64_t* candidate) {
    require(range == object + 0x1790 || range == foreign_object + 0x1790, "range changed");
    ++normalizer_calls;
    auto value = *candidate;
    if (value < 0) value = 0;
    if (value > 10000000) value = 10000000;
    const auto low = value / 100000;
    *output = (low + (value % 100000 > 50000)) * 100000;
    return bad_return ? const_cast<std::int64_t*>(candidate) : output;
}
static std::int64_t normalize_for(void* self, std::uintptr_t gate, std::int64_t candidate) {
    auto* previous = return_address;
    return_address = g_base + gate;
    std::int64_t output = -1;
    Normalize(static_cast<unsigned char*>(self) + 0x1790, &output, &candidate);
    return_address = previous;
    return output;
}
static std::int64_t normalize_at(std::uintptr_t gate, std::int64_t candidate) {
    return normalize_for(object, gate, candidate);
}
static float& current() { return *reinterpret_cast<float*>(object + 0x1784); }
static void __fastcall FakeCommon(void* self, std::int64_t delta, std::uintptr_t opaque, std::uint8_t notify) {
    if (self == foreign_object) {
        auto& scalar = *reinterpret_cast<float*>(foreign_object + 0x1784);
        scalar = static_cast<float>(normalize_for(self, 0x231772c,
            static_cast<std::int64_t>(scalar * 100000) + delta)) / 100000.0f;
        return;
    }
    require(self == object && opaque == 0x1122334455667788ULL && notify == 0x81, "common ABI changed");
    ++common_calls;
    if (throw_common) throw std::runtime_error("fixture common");
    const auto candidate = static_cast<std::int64_t>(current() * 100000) + delta;
    const auto output = normalize_at(0x231772c, candidate);
    current() = static_cast<float>(output) / 100000.0f;
    require(fence.Read().state != dc_slider_candidate::State::Ready, "sample published before callbacks");
    if (nested) {
        nested = false;
        Common(object, 1600000, opaque, notify);
    }
    if (nested_foreign) {
        nested_foreign = false;
        Preview(foreign_object, 75.6f);
        require(fence.Read().state == dc_slider_candidate::State::Unknown,
                "foreign nested update changed outer publication");
    }
    if (destroy_callback) { destroy_callback = false; fence.Destroyed(object); }
}
static void __fastcall FakePreview(void* self, float position) {
    if (self == foreign_object) {
        auto& scalar = *reinterpret_cast<float*>(foreign_object + 0x1784);
        scalar = static_cast<float>(normalize_for(self, 0x2319934,
            static_cast<std::int64_t>(position * 100000))) / 100000.0f;
        Common(self, 0, 0x1122334455667788ULL, 0x81);
        return;
    }
    require(self == object, "preview object changed");
    last_position = position;
    if (throw_preview) throw std::runtime_error("fixture preview");
    const auto result = normalize_at(0x2319934, static_cast<std::int64_t>(position * 100000));
    current() = static_cast<float>(result) / 100000.0f;
    Common(object, 0, 0x1122334455667788ULL, 0x81);
}
static void* __fastcall FakeCtor(void* self, void* t, void* a3, void* a4, void* a5, void* a6,
    void* a7, void* a8, void* a9, std::uint64_t a10, std::uint64_t a11, std::uint64_t a12,
    float maximum, float minimum, float start, float step, void* temp17, std::int32_t horizontal,
    std::uint8_t flag19, std::uint8_t flag20, std::int32_t arg21) {
    require(self == object && t == type && a3 == ptr(3) && a4 == ptr(4) && a5 == type &&
        a6 == ptr(6) && a7 == ptr(7) && a8 == ptr(8) && a9 == ptr(9) &&
        a10 == 0x1020304050607080ULL && a11 == 0x8877665544332211ULL && a12 == 0xff00112233445566ULL &&
        maximum == 100 && minimum == 0 && step == 1 && temp17 == ptr(17) && horizontal == 1 &&
        flag19 == 0x83 && flag20 == 0x92 && arg21 == -123456, "ctor21arg forwarding changed");
    ++ctor_calls;
    require(start == expected_start, "constructor initial scalar not forwarded");
    current() = start;
    if (construction_update) Common(object, 100000, 0x1122334455667788ULL, 0x81);
    return self;
}
static void* __fastcall FakeFactory(void* t, void* a2, void* a3) {
    require(t == type && a2 == ptr(2) && a3 == ptr(3), "factory ABI changed");
    ++factory_calls;
    if (throw_factory) throw std::runtime_error("fixture factory");
    auto* previous = return_address;
    return_address = g_base + 0x23f4ec1;
    void* result = Constructor(object, type, ptr(3), ptr(4), type, ptr(6), ptr(7), ptr(8), ptr(9),
        0x1020304050607080ULL, 0x8877665544332211ULL, 0xff00112233445566ULL,
        100, 0, 50, 1, ptr(17), 1, 0x83, 0x92, -123456);
    return_address = previous;
    return result;
}
static std::uintptr_t __fastcall FakeRange(void* subobject, const void* input) {
    require(subobject == object + 0x80 && input == ptr(42), "range ABI changed");
    require(fence.Read().state == dc_slider_candidate::State::Invalid, "range not invalid before original");
    return 0xfedcba9876543210ULL;
}
static void* __fastcall FakeDtor(void* self, std::uint32_t flags) {
    require(self == object && flags == 0xa5a5a5a5, "dtor ABI changed");
    require(fence.Read().state == dc_slider_candidate::State::Destroyed, "dtor not invalidated before original");
    std::memset(object, 0x55, sizeof object);
    return ptr(99);
}
int main(int argc, char** argv) {
    require(argc == 2, "case required");
    const std::string test = argv[1];
    std::vector<unsigned char> image(0x2bd0200);
    g_base = image.data();
    *reinterpret_cast<void**>(type) = g_base + 0x2bd00c8;
    auto* name = reinterpret_cast<MsvcString*>(type + 0x28);
    name->ptr = "dc_local_config_favorability"; name->size = std::strlen(name->ptr); name->cap = 64;
    *reinterpret_cast<std::int64_t*>(object + 0x1790) = 0;
    *reinterpret_cast<std::int64_t*>(object + 0x1798) = 10000000;
    *reinterpret_cast<std::int64_t*>(object + 0x17a0) = 100000;
    *reinterpret_cast<std::int32_t*>(object + 0x17a8) = 101;
    original_factory = FakeFactory; original_ctor = FakeCtor; original_common = FakeCommon;
    original_preview = FakePreview; original_normalize = FakeNormalize;
    original_range = FakeRange; original_dtor = FakeDtor;
    require(!ConfigureInitial(-1) && !ConfigureInitial(101), "initial bounds wrong");
    if (test == "unconfigured") expected_start = 50.0f;
    else require(ConfigureInitial(76), "valid initial rejected");
    if (test == "throw_factory") {
        throw_factory = true;
        try { Factory(type, ptr(2), ptr(3)); require(false, "exception swallowed"); }
        catch (const std::runtime_error&) {}
        require(factory_frame == nullptr && fence.Read().state == dc_slider_candidate::State::Invalid,
            "exception left factory TLS dangling or state usable");
        return 0;
    }
    if (test == "construction_update") construction_update = true;
    require(Factory(type, ptr(2), ptr(3)) == object && factory_calls == 1 && ctor_calls == 1, "factory result changed");
    if (test == "construction_update" || test == "unconfigured") {
        require(fence.Read().state == dc_slider_candidate::State::Invalid,
            "intervening update or unconfigured initial accepted");
        return 0;
    }
    require(fence.Read().state == dc_slider_candidate::State::Ready && fence.Read().value == 76, "initial not ready");
    if (test == "throw_common" || test == "throw_preview") {
        throw_common = test == "throw_common";
        throw_preview = test == "throw_preview";
        try {
            if (throw_common) Common(object, 0, 0x1122334455667788ULL, 0x81);
            else Preview(object, 76);
            require(false, "exception swallowed");
        } catch (const std::runtime_error&) {}
        require(common_frame == nullptr && preview_frame == nullptr &&
                fence.Read().state == dc_slider_candidate::State::Invalid,
                "exception left callback TLS dangling or state usable");
    } else if (test == "abi_initial") {
        require(factory_frame == nullptr && common_frame == nullptr && preview_frame == nullptr, "TLS leaked");
    } else if (test == "common") {
        Common(object, 1600000, 0x1122334455667788ULL, 0x81);
        require(common_calls == 1 && normalizer_calls == 1 && current() == 92 && fence.Read().value == 92,
            "common snapshot differs from engine current");
    } else if (test == "nested") {
        current() = 60; nested = true;
        Common(object, 1600000, 0x1122334455667788ULL, 0x81);
        require(common_calls == 2 && normalizer_calls == 2 && current() == 92 && fence.Read().value == 92,
            "nested outer End restored stale sample");
    } else if (test == "preview") {
        Preview(object, 75.6f);
        require(last_position == 75.6f && current() == 75 && fence.Read().value == 75,
            "preview did not soft snap before quantization");
        Preview(object, 76); require(fence.Read().value == 76, "76 snapped away");
        Preview(object, 92); require(fence.Read().value == 92, "92 snapped away");
    } else if (test == "foreign") {
        const auto before = fence.Read();
        Preview(foreign_object, 75.6f);
        require(*reinterpret_cast<float*>(foreign_object + 0x1784) == 76 &&
                fence.Read().sequence == before.sequence, "unowned preview snapped or changed snapshot");
        nested_foreign = true;
        Common(object, 0, 0x1122334455667788ULL, 0x81);
        require(current() == 76 && fence.Read().value == 76 && common_frame == nullptr && preview_frame == nullptr,
            "foreign nested frame leaked or changed owned value");
    } else if (test == "gate") {
        const auto before = fence.Read();
        const auto value = normalize_at(0x123456, 7560000);
        require(value == 7600000 && fence.Read().sequence == before.sequence, "foreign caller snapped/published");
    } else if (test == "bad_output") {
        bad_return = true;
        Common(object, 1600000, 0x1122334455667788ULL, 0x81);
        require(fence.Read().state == dc_slider_candidate::State::Invalid, "mismatched output published");
    } else if (test == "range") {
        require(Range(object + 0x80, ptr(42)) == 0xfedcba9876543210ULL, "range opaque return changed");
    } else if (test == "dtor") {
        require(Destructor(object, 0xa5a5a5a5) == ptr(99), "dtor return changed");
        for (auto byte : object) require(byte == 0x55, "object accessed after dtor");
    } else if (test == "destroy_callback") {
        destroy_callback = true;
        Common(object, 1600000, 0x1122334455667788ULL, 0x81);
        require(fence.Read().state == dc_slider_candidate::State::Invalid, "destroy callback recovered Ready");
    } else if (test == "pin") {
        require(!Prepare() && hooks == 0, "unverified image hooked");
    } else { require(false, "unknown case"); }
    return 0;
}
