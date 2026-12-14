#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <thread>
#include <vector>
#include <cstdarg>
#include <cstring>

#define __try try
#define __except(value) catch (...)
#define EXCEPTION_EXECUTE_HANDLER 1
#if !defined(_MSC_VER) && !defined(__fastcall)
#define __fastcall
#endif
static std::uint8_t* g_base = nullptr;
struct MsvcString { union { char buf[16]; char* ptr; }; std::size_t size, cap; };
static const char* StrData(const MsvcString* s) { return s->cap > 15 ? s->ptr : s->buf; }
static std::uint32_t thread_id = 10;
static std::uint32_t GetCurrentThreadId() { return thread_id; }
static std::vector<std::string> diagnostic_logs;
static void Log(const char* format, ...) {
    char text[512];
    va_list args; va_start(args, format);
    std::vsnprintf(text, sizeof text, format, args);
    va_end(args);
    diagnostic_logs.push_back(text);
}
static constexpr int MH_OK = 0;
static int hook_calls = 0, fail_hook = 0;
template<class F> static int MH_CreateHook(void*, F, void**) {
    ++hook_calls;
    return hook_calls == fail_hook ? 1 : MH_OK;
}
#include "native_slider_diagnostic.h"

using namespace dc_slider_observer;
static std::vector<Event> events;
static void Sink(const Event& e) { events.push_back(e); }
static void require(bool ok, const char* message) {
    if (!ok) { std::fprintf(stderr, "%s\n", message); std::exit(1); }
}
static void* address(std::uintptr_t n) { return reinterpret_cast<void*>(n); }
static unsigned count(Kind kind) {
    unsigned n = 0;
    for (const auto& e : events) if (e.kind == kind) ++n;
    return n;
}
static void* factory_type = nullptr;
static void* factory_context = address(2);
static void* factory_manager = address(3);
static unsigned original_calls = 0;
static void* FactoryOriginal(void* type, void* context, void* manager) {
    require(type == factory_type && context == factory_context && manager == factory_manager,
            "factory argument changed");
    ++original_calls;
    *reinterpret_cast<void**>(type) = nullptr;
    return address(1);
}
static void* DtorOriginal(void* object, std::uint32_t flags) {
    require(object == address(1) && flags == 0x12345679, "dtor ABI changed");
    ++original_calls;
    return address(0xbeef);
}
static void DragOriginal(void* object, void* child, std::uint64_t a, std::uint64_t b) {
    require(object == address(1) && child == address(4) && a == 0x123456789abcdef0ULL
            && b == 0xfedcba9876543210ULL, "drag ABI changed");
    ++original_calls;
    dc_slider_diagnostic::observer.Destroyed(object, thread_id);
}
static void ReleaseOriginal(void* object) {
    require(object == address(1), "release ABI changed");
    ++original_calls;
}
static void HookFixture(std::vector<std::uint8_t>& image, std::vector<std::uint8_t>& type,
                        std::string& name) {
    g_base = image.data();
    factory_type = type.data();
    *reinterpret_cast<void**>(type.data()) = g_base + 0x2BD00C8;
    auto* s = reinterpret_cast<MsvcString*>(type.data() + 0x28);
    s->ptr = name.data(); s->size = name.size(); s->cap = name.size();
    dc_slider_diagnostic::original_factory = FactoryOriginal;
    dc_slider_diagnostic::original_dtor = DtorOriginal;
    dc_slider_diagnostic::original_drag = DragOriginal;
    dc_slider_diagnostic::original_release = ReleaseOriginal;
}
int main(int argc, char** argv) {
    require(argc == 2, "case required");
    const std::string test = argv[1];
    Observer o(Sink);
    void* p = address(1);  // Deliberately inaccessible: observer must never dereference it.
    if (test == "unknown") {
        o.Created(nullptr, 7);
        auto t = o.Begin(p, Role::Drag, 7);
        o.End(t, 7);
        o.Destroyed(p, 7);
        require(events.empty(), "unknown/null address generated events");
    } else if (test == "threads") {
        o.Frame(10);
        o.Created(p, 11);
        auto t = o.Begin(p, Role::Drag, 12);
        o.End(t, 12);
        require(events.size() == 4, "wrong event count");
        require(events[2].thread == 12 && events[2].frame_thread == 10,
                "callback/frame thread metadata lost");
        require(events[1].live == 1 && events[1].generation == 1, "creation missing");
    } else if (test == "destroy_during_callback") {
        o.Created(p, 1);
        auto t = o.Begin(p, Role::Drag, 1);
        o.Destroyed(p, 1);
        o.End(t, 1);
        require(events[2].kind == Kind::Destroy && events[2].active == 1,
                "destruction inside callback not observed");
        require(events.back().kind == Kind::StaleEnd, "stale callback end was accepted");
    } else if (test == "reuse") {
        o.Created(p, 1);
        auto old = o.Begin(p, Role::Drag, 1);
        o.Destroyed(p, 1);
        o.Created(p, 1);
        auto fresh = o.Begin(p, Role::Drag, 1);
        o.End(old, 1);
        o.End(fresh, 1);
        require(events[5].kind == Kind::StaleEnd, "reuse accepted old ticket");
        require(events.back().generation == 2 && events.back().active == 0,
                "old end changed new lifetime");
    } else if (test == "capacity") {
        for (unsigned i = 1; i <= Observer::Capacity + 1; ++i) o.Created(address(i), 1);
        require(count(Kind::Create) == Observer::Capacity && count(Kind::Overflow) == 1,
                "capacity overflow not visible");
        require(events[1].live == 2, "simultaneous exact-name instances not visible");
        o.Created(p, 1);
        require(events.back().kind == Kind::Duplicate, "duplicate capture not visible");
    } else if (test == "nested") {
        o.Created(p, 1);
        auto outer = o.Begin(p, Role::Drag, 1);
        auto inner = o.Begin(p, Role::Release, 1);
        require(events.back().active == 2, "nested callback missing");
        o.End(inner, 1);
        o.End(outer, 1);
        require(events.back().active == 0, "callback count did not return to zero");
    } else if (test == "bounded") {
        o.Created(p, 1);
        for (unsigned i = 0; i < Observer::LogLimit; ++i) {
            auto t = o.Begin(p, Role::Drag, 1);
            o.End(t, 1);
        }
        require(events.size() == Observer::LogLimit + 1 && count(Kind::LogLimit) == 1,
                "unbounded log or missing truncation marker");
        o.Destroyed(p, 1);
        o.Created(p, 1);
        require(events.size() == Observer::LogLimit + 1, "logging continued after limit");
    } else if (test == "concurrent") {
        o.Frame(1);
        o.Created(p, 1);
        auto run = [&](unsigned tid) {
            for (int i = 0; i < 20; ++i) {
                auto t = o.Begin(p, Role::Drag, tid);
                o.End(t, tid);
            }
        };
        std::thread a(run, 2), b(run, 3);
        a.join(); b.join();
        o.Destroyed(p, 1);
        require(count(Kind::Begin) == 40 && count(Kind::End) == 40,
                "concurrent observations lost");
        require(events.back().active == 0 && events.back().live == 0,
                "concurrent observation corrupted registry");
    } else if (test == "buffer") {
        using namespace dc_slider_diagnostic;
        Event event{Kind::Begin, Role::Drag, 1, 2, 3, 4, 1, 1};
        for (unsigned i = 0; i < Observer::LogLimit + 3; ++i) Record(event);
        require(diagnostic_logs.empty(), "Record did synchronous logging");
        Flush();
        require(diagnostic_logs.size() == Observer::LogLimit + 2,
                "buffer capacity or overflow record wrong");
        require(diagnostic_logs.back() == "slider_diag queue_dropped=2", "drop count lost");
        const auto size = diagnostic_logs.size();
        Flush();
        require(diagnostic_logs.size() == size, "flush repeated previous records");
    } else if (test == "factory" || test == "hooks" || test == "prepare") {
        using namespace dc_slider_diagnostic;
        std::vector<std::uint8_t> image(0x2BD0200), type(0x50);
        std::string name = "dc_local_diag_favorability";
        HookFixture(image, type, name);
        if (test == "factory") {
            for (const std::string candidate : {name + "_other", std::string("dc_local_config_url"), name}) {
                name = candidate;
                HookFixture(image, type, name);
                require(Factory(factory_type, factory_context, factory_manager) == address(1),
                        "factory return changed");
            }
            require(diagnostic_logs.empty(), "factory wrote a log synchronously");
            Flush();
            require(original_calls == 3 && diagnostic_logs.size() == 1,
                    "factory was repeated or name filter accepted another field");
        } else if (test == "hooks") {
            require(Factory(factory_type, factory_context, factory_manager) == address(1), "factory result");
            Drag(address(1), address(4), 0x123456789abcdef0ULL, 0xfedcba9876543210ULL);
            require(diagnostic_logs.empty(), "input callback performed logging");
            Flush();
            require(diagnostic_logs.back().find("kind=5") != std::string::npos,
                    "destroy-in-callback was not marked stale");
            observer.Created(address(1), thread_id);
            Release(address(1));
            require(Dtor(address(1), 0x12345679) == address(0xbeef), "dtor return changed");
            require(original_calls == 4, "original hook target not called once");
        } else {
            require(!Prepare() && hook_calls == 0, "bad pins installed hooks");
            std::memcpy(g_base + FactoryRva, FactoryBytes, sizeof FactoryBytes);
            std::memcpy(g_base + DtorRva, DtorBytes, sizeof DtorBytes);
            std::memcpy(g_base + DragRva, DragBytes, sizeof DragBytes);
            std::memcpy(g_base + ReleaseRva, ReleaseBytes, sizeof ReleaseBytes);
            *reinterpret_cast<void**>(g_base + 0x2BD00C8 + 0x48) = g_base + 0x667650;
            *reinterpret_cast<void**>(g_base + 0x2BBCED0 + 0xA8) = g_base + 0x2315590;
            *reinterpret_cast<void**>(g_base + 0x2BBCED0 + 0x38) = g_base + DtorRva;
            require(Prepare() && hook_calls == 4, "valid pins did not create all four hooks");
            g_base[DragRva] ^= 1;
            require(!Prepare() && hook_calls == 4, "modified entry passed pins");
            g_base[DragRva] ^= 1;
            fail_hook = hook_calls + 2;
            require(!Prepare() && hook_calls == fail_hook, "hook failure did not fail closed");
        }
    } else require(false, "unknown case");
}
