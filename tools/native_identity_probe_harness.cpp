#include "native_identity_probe.h"
#include "native_identity_callbacks.h"
#include <cstdio>
#include <cstdlib>
#include <string>
#include <thread>
#include <vector>
#include <new>

static std::atomic<bool> watch_allocations{false};
static std::atomic<unsigned> allocations{0};
void* operator new(std::size_t size) {
    if (watch_allocations.load()) allocations.fetch_add(1);
    if (void* memory = std::malloc(size ? size : 1)) return memory;
    throw std::bad_alloc();
}
void* operator new[](std::size_t size) { return ::operator new(size); }
void operator delete(void* memory) noexcept { std::free(memory); }
void operator delete[](void* memory) noexcept { std::free(memory); }
void operator delete(void* memory, std::size_t) noexcept { std::free(memory); }
void operator delete[](void* memory, std::size_t) noexcept { std::free(memory); }

using namespace dc_identity;
static void check(bool ok, const char* name) {
    if (!ok) { std::fprintf(stderr, "%s\n", name); std::exit(1); }
}
struct FakeInstallBackend {
    bool guards = true, enable_ok = true, cleanup_ok = true;
    bool throw_validate = false, throw_create = false, throw_enable = false, throw_cleanup = false;
    bool active = false, nested_result = true;
    int fail_create = -1;
    unsigned validates = 0, creates = 0, enables = 0, cleanups = 0, resources = 0;
    InstallationModel* nested = nullptr;
    bool validate() {
        ++validates;
        if (nested) nested_result = nested->Start(*this);
        if (throw_validate) throw 1;
        return guards;
    }
    bool create(std::size_t id) {
        ++creates;
        ++resources;
        if (static_cast<int>(id) == fail_create) {
            if (throw_create) throw 2;
            return false;
        }
        return true;
    }
    bool enable() {
        ++enables;
        active = true;
        if (throw_enable) throw 3;
        return enable_ok;
    }
    bool cleanup_pre_enable() {
        check(!active, "cleanup after enable attempt");
        ++cleanups;
        if (throw_cleanup) throw 4;
        if (!cleanup_ok) return false;
        resources = 0;
        return true;
    }
};

int main(int argc, char** argv) {
    check(argc == 2, "case required");
    const std::string test = argv[1];
    if (test == "lifecycle") {
        Trace<> trace;
        Record record{};
        check(!trace.enabled() && !trace.RecordEvent(1, 2, 3, {}), "enabled by default");
        check(trace.count() == 0 && !trace.TryRead(0, record), "uncommitted read");
        check(trace.Enable() && !trace.Enable(), "enable not one-shot");
        check(trace.RecordEvent(1, 2, 3, {}), "enabled record refused");
        trace.Disable(9);
        trace.Disable(10);
        check(!trace.enabled() && trace.reason() == 9, "first stop lost");
        check(!trace.Enable() && !trace.RecordEvent(1, 2, 3, {}), "rearmed after stop");
        check(trace.count() == 1 && trace.dropped() == 0, "disabled calls changed counters");
        check(trace.TryRead(0, record) && !trace.TryRead(400, record), "bounds or retained record");
    } else if (test == "numeric") {
        Trace<> trace;
        trace.Enable();
        const std::array<std::uintptr_t, 6> values{1, 2, 3, 4, 5, 6};
        check(trace.RecordEvent(8, 9, 10, values), "numeric record refused");
        Record record{};
        check(trace.TryRead(0, record), "numeric record absent");
        check(record.sequence == 1 && record.token == 10 && record.kind == 8 && record.thread == 9,
              "metadata changed");
        check(record.values == values, "numeric identities changed");
    } else if (test == "overflow") {
        Trace<2> trace;
        trace.Enable();
        check(trace.RecordEvent(1, 1, 1, {}) && trace.RecordEvent(1, 1, 2, {}), "capacity lost");
        check(!trace.RecordEvent(1, 1, 3, {}), "overflow accepted");
        check(!trace.enabled() && trace.reason() == Overflow && trace.dropped() == 1,
              "overflow not explicit");
        check(trace.count() == 2 && !trace.RecordEvent(1, 1, 4, {}) && !trace.Enable(), "overflow recovered");
        Record record{};
        check(trace.TryRead(0, record) && record.token == 1, "old record overwritten");
    } else if (test == "parallel") {
        Trace<> trace;
        trace.Enable();
        std::atomic<unsigned> done{0};
        std::vector<std::thread> producers;
        for (unsigned t = 0; t < 4; ++t) {
            producers.emplace_back([&trace, &done, t] {
                for (unsigned i = 0; i < 80; ++i) {
                    const std::uintptr_t value = t * 80 + i + 1;
                    check(trace.RecordEvent(7, t, value, {value, value, value, value, value, value}), "parallel drop");
                }
                done.fetch_add(1);
            });
        }
        while (done.load() != 4) {
            for (std::size_t i = 0; i < 400; ++i) {
                Record record{};
                if (trace.TryRead(i, record)) {
                    check(record.sequence == i + 1 && record.kind == 7, "partial metadata");
                    for (const auto value : record.values) check(value == record.token, "partial payload");
                }
            }
        }
        for (auto& thread : producers) thread.join();
        check(trace.count() == 320 && trace.dropped() == 0, "parallel count wrong");
        bool seen[321]{};
        for (std::size_t i = 0; i < 320; ++i) {
            Record record{};
            check(trace.TryRead(i, record), "committed slot absent");
            check(record.token >= 1 && record.token <= 320 && !seen[record.token], "duplicate token");
            seen[record.token] = true;
        }
    } else if (test == "forward") {
        Trace<> trace;
        trace.Enable();
        void* a = reinterpret_cast<void*>(1);
        void* b = reinterpret_cast<void*>(2);
        void* cc = reinterpret_cast<void*>(3);
        void* d = reinterpret_cast<void*>(4);
        const void* e = reinterpret_cast<const void*>(5);
        void* expected_result = reinterpret_cast<void*>(6);
        int calls = 0;
        auto factory = [&](void* aa, void* bb, void* ccc, void* dd, const void* ee) {
            ++calls;
            check(aa == a && bb == b && ccc == cc && dd == d && ee == e, "factory arguments changed");
            return expected_result;
        };
        auto dtor = [&](void* object) { ++calls; check(object == a, "dtor argument changed"); };
        auto buffer = [&](void* object, void* event) {
            ++calls; check(object == b && event == cc, "buffer arguments changed"); return true;
        };
        auto logger = [&](void* object, unsigned flags, const void* file, int line, const void* text) {
            ++calls;
            check(object == a && flags == 17 && file == d && line == -4 && text == e, "logger arguments changed");
        };
        check(Factory(trace, 3, 4, factory, a, b, cc, d, e) == expected_result, "factory return changed");
        Dtor(trace, 3, 5, dtor, a);
        check(Buffer(trace, 3, 6, buffer, b, cc), "buffer return changed");
        Logger(trace, 3, 7, logger, a, 17, d, -4, e);
        check(calls == 4 && trace.count() == 5, "forward counts wrong");
        const std::array<std::array<std::uintptr_t, 6>, 5> expected{{
            {{1, 2, 3, 4, 5, 0}}, {{6, 0, 0, 0, 0, 0}}, {{1, 0, 0, 0, 0, 0}},
            {{2, 3, 0, 0, 0, 0}}, {{1, 17, 0, 0, 0, 0}}
        }};
        for (std::size_t i = 0; i < 5; ++i) {
            Record record{};
            check(trace.TryRead(i, record) && record.values == expected[i], "model event payload wrong");
            check(record.thread == 3 && record.kind == 10 + i, "model event metadata wrong");
        }
        trace.Disable();
        check(Factory(trace, 3, 8, factory, a, b, cc, d, e) == expected_result, "disabled factory return changed");
        Dtor(trace, 3, 9, dtor, a);
        check(Buffer(trace, 3, 10, buffer, b, cc), "disabled buffer return changed");
        Logger(trace, 3, 11, logger, a, 17, d, -4, e);
        check(calls == 8 && trace.count() == 5, "disabled collection blocked original");
    } else if (test == "default-boundary") {
        Trace<> trace;
        trace.Enable();
        for (std::uint64_t i = 1; i <= 400; ++i) check(trace.RecordEvent(1, 1, i, {}), "default capacity too short");
        check(!trace.RecordEvent(1, 1, 401, {}), "401st accepted");
        check(trace.count() == 400 && trace.dropped() == 1 && trace.reason() == Overflow, "default overflow metadata wrong");
        check(!trace.Enable() && !trace.enabled(), "default overflow rearmed");
        Record record{};
        check(trace.TryRead(0, record) && record.token == 1, "first slot changed");
        check(trace.TryRead(399, record) && record.token == 400, "last slot changed");
        check(!trace.TryRead(400, record), "out of bounds accepted");
    } else if (test == "no-allocation") {
        Trace<8> trace;
        trace.Enable();
        void* p = reinterpret_cast<void*>(1);
        auto factory = [](void* a, void*, void*, void*, const void*) { return a; };
        auto dtor = [](void*) {};
        auto buffer = [](void*, void*) { return false; };
        auto logger = [](void*, unsigned, const void*, int, const void*) {};
        allocations.store(0);
        watch_allocations.store(true);
        trace.RecordEvent(1, 1, 1, {});
        Factory(trace, 1, 2, factory, p, p, p, p, p);
        Dtor(trace, 1, 3, dtor, p);
        Buffer(trace, 1, 4, buffer, p, p);
        Logger(trace, 1, 5, logger, p, 0, p, 0, p);
        trace.RecordEvent(1, 1, 6, {});
        trace.RecordEvent(1, 1, 7, {});
        trace.RecordEvent(1, 1, 8, {});
        trace.RecordEvent(1, 1, 9, {});
        Factory(trace, 1, 10, factory, p, p, p, p, p);
        Dtor(trace, 1, 11, dtor, p);
        Buffer(trace, 1, 12, buffer, p, p);
        Logger(trace, 1, 13, logger, p, 0, p, 0, p);
        watch_allocations.store(false);
        check(allocations.load() == 0, "C++ heap allocation in collection/forwarding");
        check(trace.count() == 8 && trace.dropped() == 1 && trace.reason() == Overflow, "allocation fixture missed overflow");
    } else if (test == "exceptions") {
        Trace<> trace;
        trace.Enable();
        int calls = 0;
        const void* identity = reinterpret_cast<const void*>(7);
        volatile bool should_throw = true;
        try {
            Factory(trace, 1, 1, [&](void*, void*, void*, void*, const void*) -> void* {
                ++calls;
                if (should_throw) throw identity;
                return nullptr;
            }, nullptr, nullptr, nullptr, nullptr, nullptr);
            check(false, "factory exception swallowed");
        } catch (const void* value) {
            check(value == identity && calls == 1 && trace.count() == 1, "factory exception retried or changed");
        }
        try {
            Dtor(trace, 1, 2, [&](void*) { ++calls; if (should_throw) throw identity; }, nullptr);
            check(false, "dtor exception swallowed");
        } catch (const void* value) { check(value == identity && calls == 2, "dtor exception changed"); }
        try {
            Buffer(trace, 1, 3, [&](void*, void*) -> bool { ++calls; if (should_throw) throw identity; return false; }, nullptr, nullptr);
            check(false, "buffer exception swallowed");
        } catch (const void* value) { check(value == identity && calls == 3, "buffer exception changed"); }
        try {
            Logger(trace, 1, 4, [&](void*, unsigned, const void*, int, const void*) { ++calls; if (should_throw) throw identity; },
                   nullptr, 0, nullptr, 0, nullptr);
            check(false, "logger exception swallowed");
        } catch (const void* value) { check(value == identity && calls == 4, "logger exception changed"); }
    } else if (test == "callback-generations") {
        CallbackCollector<> collector(7);
        check(collector.Enable(), "collector enable failed");
        auto object = reinterpret_cast<void*>(0x1000);
        unsigned calls = 0;
        auto factory = [&](void* a, void* b, void* c, void* d, const void* e) -> void* {
            check(a == object && b == nullptr && c == nullptr && d == nullptr && e == nullptr, "factory args changed");
            ++calls; return object;
        };
        check(collector.Factory(7, factory, object, nullptr, nullptr, nullptr, nullptr) == object, "factory result changed");
        Record first{}, second{}, observed{};
        check(collector.trace().TryRead(1, first), "first return missing");
        auto event = reinterpret_cast<void*>(0xBAD);
        check(collector.Buffer(7, [&](void* b, void* e) { ++calls; check(b == reinterpret_cast<void*>(0x1080) && e == event, "buffer args changed"); return true; },
                               reinterpret_cast<void*>(0x1080), event), "buffer result changed");
        check(collector.trace().TryRead(2, observed) && observed.values[2] == 0x1000 && observed.values[3] == first.values[1], "buffer generation mismatch");
        collector.Dtor(7, [&](void* p) { ++calls; check(p == object, "dtor argument changed"); }, object);
        collector.Factory(7, factory, object, nullptr, nullptr, nullptr, nullptr);
        check(collector.trace().TryRead(5, second) && second.values[1] > first.values[1] && first.values[1] != 0, "address reuse generation unchanged");
        collector.Logger(7, [&](void* p, unsigned f, const void* file, int line, const void* text) {
            ++calls; check(p == object && f == 17 && file == event && line == -4 && text == event, "logger payload changed");
        }, object, 17, event, -4, event);
        check(calls == 5 && collector.trace().enabled(), "forward count wrong");
    } else if (test == "callback-unknown") {
        for (int mode = 0; mode < 4; ++mode) {
            CallbackCollector<> collector(7);
            check(collector.Enable(), "collector enable failed");
            unsigned calls = 0;
            auto object = reinterpret_cast<void*>(0x1000);
            auto factory = [&](void*, void*, void*, void*, const void*) -> void* { ++calls; return object; };
            if (mode == 0) collector.Dtor(7, [&](void*) { ++calls; }, object);
            if (mode == 1) collector.Buffer(7, [&](void*, void*) { ++calls; return false; }, reinterpret_cast<void*>(0x1080), nullptr);
            if (mode == 2) {
                collector.Factory(7, factory, nullptr, nullptr, nullptr, nullptr, nullptr);
                collector.Factory(7, factory, nullptr, nullptr, nullptr, nullptr, nullptr);
            }
            if (mode == 3) collector.Factory(7, [&](void*, void*, void*, void*, const void*) -> void* { ++calls; return nullptr; }, nullptr, nullptr, nullptr, nullptr, nullptr);
            check(!collector.trace().enabled() && collector.trace().reason() != 0, "ambiguous identity accepted");
            const auto before = collector.trace().count();
            collector.Logger(7, [&](void*, unsigned, const void*, int, const void*) { ++calls; }, nullptr, 0, nullptr, 0, nullptr);
            check(collector.trace().count() == before && calls == (mode == 2 ? 3u : 2u), "disabled forwarding lost or recorded");
        }
    } else if (test == "callback-admission") {
        for (bool foreign : {false, true}) {
            CallbackCollector<> collector(7);
            collector.Enable();
            unsigned calls = 0;
            collector.Factory(7, [&](void*, void*, void*, void*, const void*) -> void* {
                ++calls;
                auto nested = [&] {
                    collector.Logger(foreign ? 8u : 7u, [&](void*, unsigned, const void*, int, const void*) { ++calls; },
                                     nullptr, 0, nullptr, 0, nullptr);
                };
                if (foreign) { std::thread thread(nested); thread.join(); } else nested();
                return reinterpret_cast<void*>(0x1000);
            }, nullptr, nullptr, nullptr, nullptr, nullptr);
            check(calls == 2 && !collector.trace().enabled() && collector.trace().count() == 1, "nested/foreign callback accepted");
        }
        CallbackCollector<> unknown(0);
        check(!unknown.Enable() && !unknown.trace().enabled(), "unknown owner accepted");
    } else if (test == "callback-exception") {
        for (int mode = 0; mode < 4; ++mode) {
            CallbackCollector<> collector(7);
            collector.Enable();
            unsigned calls = 0;
            const void* identity = reinterpret_cast<void*>(0xBAD);
            if (mode == 1 || mode == 2)
                collector.Factory(7, [](void*, void*, void*, void*, const void*) -> void* { return reinterpret_cast<void*>(0x1000); },
                                  nullptr, nullptr, nullptr, nullptr, nullptr);
            try {
                if (mode == 0) collector.Factory(7, [&](void*, void*, void*, void*, const void*) -> void* { ++calls; throw identity; },
                                                 nullptr, nullptr, nullptr, nullptr, nullptr);
                if (mode == 1) collector.Dtor(7, [&](void*) { ++calls; throw identity; }, reinterpret_cast<void*>(0x1000));
                if (mode == 2) collector.Buffer(7, [&](void*, void*) -> bool { ++calls; throw identity; }, reinterpret_cast<void*>(0x1080), nullptr);
                if (mode == 3) collector.Logger(7, [&](void*, unsigned, const void*, int, const void*) { ++calls; throw identity; },
                                                nullptr, 0, nullptr, 0, nullptr);
                check(false, "callback exception swallowed");
            } catch (const void* caught) { check(caught == identity && calls == 1, "callback exception retried/changed"); }
            check(!collector.trace().enabled() && collector.trace().reason() == CallbackException, "exception left collection active");
            const auto before = collector.trace().count();
            collector.Logger(7, [&](void*, unsigned, const void*, int, const void*) { ++calls; }, nullptr, 0, nullptr, 0, nullptr);
            check(calls == 2 && collector.trace().count() == before && !collector.Enable(), "post-exception forwarding/rearm wrong");
        }
    } else if (test == "callback-dead") {
        for (bool repeat_dtor : {false, true}) {
            CallbackCollector<> collector(7);
            collector.Enable();
            collector.Factory(7, [](void*, void*, void*, void*, const void*) -> void* { return reinterpret_cast<void*>(0x1000); },
                              nullptr, nullptr, nullptr, nullptr, nullptr);
            unsigned calls = 0;
            collector.Dtor(7, [&](void*) { ++calls; }, reinterpret_cast<void*>(0x1000));
            if (repeat_dtor) collector.Dtor(7, [&](void*) { ++calls; }, reinterpret_cast<void*>(0x1000));
            else check(!collector.Buffer(7, [&](void*, void*) { ++calls; return false; }, reinterpret_cast<void*>(0x1080), nullptr), "dead buffer result changed");
            check(calls == 2 && collector.trace().reason() == UnknownIdentity && !collector.trace().enabled() && !collector.Enable(),
                  "destroyed identity accepted or forwarding repeated");
        }
    } else if (test == "callback-bounds") {
        CallbackCollector<4, 1> collector(7);
        collector.Enable();
        allocations.store(0);
        unsigned calls = 0;
        watch_allocations.store(true);
        collector.Factory(7, [&](void*, void*, void*, void*, const void*) -> void* { ++calls; return reinterpret_cast<void*>(0x1000); },
                          nullptr, nullptr, nullptr, nullptr, nullptr);
        collector.Dtor(7, [&](void*) { ++calls; }, reinterpret_cast<void*>(0x1000));
        collector.Factory(7, [&](void*, void*, void*, void*, const void*) -> void* { ++calls; return reinterpret_cast<void*>(0x2000); },
                          nullptr, nullptr, nullptr, nullptr, nullptr);
        watch_allocations.store(false);
        check(calls == 3 && allocations.load() == 0 && !collector.trace().enabled(), "collector allocation/bound failure");
        check(collector.trace().reason() == IdentityCapacity, "identity table did not stop at bound");
        CallbackCollector<2> bounded(7);
        bounded.Enable();
        for (unsigned i = 0; i < 3; ++i) bounded.Logger(7, [&](void*, unsigned, const void*, int, const void*) { ++calls; }, nullptr, 0, nullptr, 0, nullptr);
        check(bounded.trace().count() == 2 && bounded.trace().reason() == Overflow && calls == 6, "trace overflow affected forwarding");
    } else if (test == "install-guards") {
        for (bool throws : {false, true}) {
            InstallationModel model;
            FakeInstallBackend backend;
            backend.guards = false;
            backend.throw_validate = throws;
            check(!model.Start(backend), "guard failure accepted");
            check(backend.validates == 1 && backend.creates == 0 && backend.enables == 0 && backend.cleanups == 0,
                  "guard failure reached resource operations");
            check(model.state() == InstallState::StoppedNoResources && !model.resources_retained(), "guard resources invented");
        }
    } else if (test == "install-create") {
        for (bool throws : {false, true}) {
            InstallationModel model;
            FakeInstallBackend backend;
            backend.fail_create = 2;
            backend.throw_create = throws;
            check(!model.Start(backend), "create failure accepted");
            check(backend.creates == 3 && backend.enables == 0 && backend.cleanups == 1 && backend.resources == 0,
                  "pre-enable cleanup wrong");
            check(model.state() == InstallState::StoppedNoResources && !model.enable_attempted(), "create failure state wrong");
        }
    } else if (test == "install-partial") {
        for (bool throws : {false, true}) {
            InstallationModel model;
            FakeInstallBackend backend;
            backend.enable_ok = false;
            backend.throw_enable = throws;
            check(!model.Start(backend), "partial enable accepted");
            check(model.state() == InstallState::RetainedIncomplete && model.enable_attempted(), "partial enable state wrong");
            check(model.resources_retained() && !model.collection_enabled() && backend.cleanups == 0 && backend.resources == 4,
                  "partial enable resources freed");
        }
    } else if (test == "install-success") {
        InstallationModel model;
        FakeInstallBackend backend;
        check(model.Start(backend), "synthetic enable failed");
        check(model.state() == InstallState::EnabledSynthetic && model.collection_enabled(), "synthetic state wrong");
        check(!model.runtime_allowed() && model.resources_retained() && backend.resources == 4 && backend.cleanups == 0,
              "synthetic success became runtime permission");
        model.DisableCollection();
        check(!model.collection_enabled() && model.resources_retained() && backend.cleanups == 0, "stop freed callbacks");
        InstallationModel prestopped;
        FakeInstallBackend prestopped_backend;
        prestopped.DisableCollection();
        check(prestopped.Start(prestopped_backend), "pre-disabled collection blocked synthetic start");
        check(!prestopped.collection_enabled() && prestopped.resources_retained() &&
              !prestopped.runtime_allowed() && prestopped_backend.cleanups == 0,
              "synthetic start rearmed pre-disabled collection");
    } else if (test == "install-repeat") {
        InstallationModel model;
        FakeInstallBackend backend;
        backend.nested = &model;
        check(model.Start(backend) && !backend.nested_result, "reentrant start accepted");
        check(!model.Start(backend) && backend.validates == 1 && backend.creates == 4 && backend.enables == 1,
              "repeated start changed backend");
    } else if (test == "install-cleanup") {
        for (bool throws : {false, true}) {
            InstallationModel model;
            FakeInstallBackend backend;
            backend.fail_create = 1;
            backend.cleanup_ok = false;
            backend.throw_cleanup = throws;
            check(!model.Start(backend), "cleanup failure accepted");
            check(model.state() == InstallState::RetainedIncomplete && model.resources_retained() && backend.resources != 0,
                  "unknown cleanup called resources free");
            check(backend.cleanups == 1 && backend.enables == 0 && !model.Start(backend), "cleanup failure retried");
        }
    } else if (test == "prestop") {
        Trace<> trace;
        trace.Disable(42);
        check(!trace.Enable() && trace.reason() == 42, "prestop rearmed");
    } else {
        check(false, "unknown case");
    }
}
