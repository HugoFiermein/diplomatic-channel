#include "native_slider_fence.h"
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <future>
#include <string>
#include <thread>

using dc_slider_candidate::State;
using dc_slider_fence::Fence;
static void require(bool ok, const char* message) {
    if (!ok) { std::fprintf(stderr, "%s\n", message); std::exit(1); }
}
static void* object = reinterpret_cast<void*>(0x1000);
static void* foreign = reinterpret_cast<void*>(0x2000);
static constexpr std::uint32_t owner = 7;
static void create(Fence& f, int initial = 50) {
    const auto factory = f.FactoryBegin();
    const auto ticket = f.Constructing(factory, object, initial, owner);
    f.Created(ticket, object, owner);
    require(f.Read().state == State::Ready && f.Read().value == initial, "initial not ready");
}
static void update(Fence& f, int value) {
    const auto ticket = f.Begin(object, owner);
    f.Sample(ticket, value * dc_slider_candidate::Unit, owner);
    f.End(ticket, owner);
}
static void invalid(Fence& f) {
    require(f.Read().state == State::Invalid && f.Read().value == -1, "not fail-closed");
    update(f, 50);
    require(f.Read().state == State::Invalid, "invalid state recovered");
}
int main(int argc, char** argv) {
    require(argc == 2, "case required");
    const std::string test = argv[1];
    Fence f;
    if (test == "integers") {
        create(f, 76);
        for (int value = 0; value <= 100; ++value) {
            update(f, value);
            require(f.Read().state == State::Ready && f.Read().value == value, "integer changed");
        }
    } else if (test == "nested") {
        create(f);
        int engine_current = 50;
        const auto outer = f.Begin(object, owner);
        f.Sample(outer, 76 * dc_slider_candidate::Unit, owner);
        engine_current = 76;
        require(f.Read().state == State::Unknown, "outer published before engine commit");
        const auto inner = f.Begin(object, owner);
        f.Sample(inner, 92 * dc_slider_candidate::Unit, owner);
        engine_current = 92;
        require(f.Read().state == State::Unknown, "inner callback can save prematurely");
        f.End(inner, owner);
        require(f.Read().state == State::Unknown, "inner End published early");
        f.End(outer, owner);
        require(f.Read().state == State::Ready && f.Read().value == 92 &&
                f.Read().value == engine_current, "outer overwrote latest committed current");
    } else if (test == "missing") {
        for (bool nested_missing : {false, true}) {
            Fence g; create(g);
            const auto outer = g.Begin(object, owner);
            if (nested_missing) {
                g.Sample(outer, 76 * dc_slider_candidate::Unit, owner);
                const auto inner = g.Begin(object, owner);
                g.End(inner, owner);
            } else { g.End(outer, owner); }
            invalid(g);
        }
    } else if (test == "tickets") {
        for (int mode = 0; mode < 7; ++mode) {
            Fence g; create(g);
            auto outer = g.Begin(object, owner);
            if (mode == 5) { g.Begin(object, owner); }
            else {
                g.Sample(outer, 76 * dc_slider_candidate::Unit, owner);
                if (mode == 0) {
                    const auto inner = g.Begin(object, owner);
                    g.Sample(inner, 92 * dc_slider_candidate::Unit, owner);
                    g.End(outer, owner);
                } else if (mode == 1) { ++outer.generation; g.End(outer, owner); }
                else if (mode == 2) { ++outer.serial; g.End(outer, owner); }
                else if (mode == 3) { g.End(outer, owner); g.End(outer, owner); }
                else if (mode == 4) { g.Sample(outer, 92 * dc_slider_candidate::Unit, owner); }
                else { ++outer.epoch; g.End(outer, owner); }
            }
            invalid(g);
        }
        for (auto bad : {-1LL, 10000001LL, 7600001LL}) {
            Fence g; create(g);
            const auto ticket = g.Begin(object, owner);
            g.Sample(ticket, bad, owner);
            invalid(g);
        }
    } else if (test == "threads") {
        for (int mode = 0; mode < 5; ++mode) {
            Fence g; create(g);
            if (mode == 0) { g.Preview(object, owner + 1); }
            else if (mode == 1) { g.Begin(object, owner + 1); }
            else {
                const auto t = g.Begin(object, owner);
                if (mode == 2) { g.Sample(t, 7600000, owner + 1); }
                else if (mode == 3) { g.Sample(t, 7600000, owner); g.End(t, owner + 1); }
                else { g.Preview(object, owner + 1); }
            }
            invalid(g);
        }
    } else if (test == "preview_after_sample") {
        for (bool nested : {false, true}) {
            Fence g; create(g);
            const auto t = g.Begin(object, owner);
            g.Sample(t, 7600000, owner);
            if (nested) {
                const auto u = g.Begin(object, owner);
                g.Sample(u, 9200000, owner); g.End(u, owner);
            }
            g.Preview(object, owner); g.End(t, owner);
            require(g.Read().state != State::Ready, "old sample survived later preview");
        }
    } else if (test == "range") {
        create(f);
        const auto t = f.Begin(object, owner);
        f.Sample(t, 7600000, owner);
        f.RangeChanging(object);
        require(f.Read().state == State::Invalid, "range original would see valid old publication");
        f.End(t, owner); invalid(f);
    } else if (test == "lifecycle") {
        create(f);
        const auto old = f.Read();
        f.Destroyed(object);
        require(f.Read().state == State::Destroyed, "destroy not visible");
        create(f, 92);
        require(f.Read().generation != old.generation, "reuse kept generation");
        const auto duplicate = f.FactoryBegin();
        f.Constructing(duplicate, object, 50, owner);
        invalid(f);
        Fence g; create(g);
        const auto t = g.Begin(object, owner);
        g.Sample(t, 7600000, owner);
        g.Destroyed(object); g.End(t, owner); invalid(g);
        Fence h; create(h);
        const auto u = h.Begin(object, owner);
        h.Sample(u, 7600000, owner);
        h.Destroyed(foreign); h.End(u, owner); invalid(h);
        Fence reused; create(reused);
        const auto stale = reused.Begin(object, owner);
        reused.Sample(stale, 7600000, owner); reused.End(stale, owner);
        reused.Destroyed(object); create(reused, 92);
        reused.End(stale, owner); invalid(reused);
        Fence two; create(two);
        const auto second = two.FactoryBegin();
        two.Constructing(second, foreign, 50, owner); invalid(two);
    } else if (test == "construction") {
        for (int mode = 0; mode < 6; ++mode) {
            Fence g;
            const auto factory = g.FactoryBegin();
            if (mode == 3) { g.Destroyed(foreign); }
            const auto ctor = g.Constructing(factory, object, 76, owner);
            if (mode == 0) { g.Begin(object, owner); }
            if (mode == 1) { g.Preview(object, owner); }
            if (mode == 2) { g.Destroyed(foreign); }
            g.Created(ctor, mode == 4 ? foreign : object, mode == 5 ? owner + 1 : owner);
            invalid(g);
        }
    } else if (test == "overflow") {
        Fence g(3); create(g);
        for (int i = 0; i < 5; ++i) update(g, i);
        invalid(g);
        create(f);
        for (std::size_t i = 0; i <= Fence::DepthLimit; ++i) {
            const auto t = f.Begin(object, owner);
            f.Sample(t, 7600000, owner);
        }
        invalid(f);
    } else if (test == "foreign") {
        create(f);
        const auto old = f.Read();
        f.Begin(foreign, owner + 1); f.Preview(foreign, owner + 1); f.RangeChanging(foreign);
        require(f.Read().state == State::Ready && f.Read().sequence == old.sequence,
                "foreign update changed snapshot");
        f.Preview(object, owner);
        require(f.Read().state == State::Unknown, "preview did not hide old snapshot");
        update(f, 92);
        require(f.Read().value == 92, "common did not complete preview");
    } else if (test == "reader") {
        create(f, 76);
        const auto copy = f.Read();
        const auto pending = f.Begin(object, owner);
        f.Sample(pending, 9200000, owner);
        std::atomic<bool> done{false};
        std::atomic<unsigned> reads{0};
        std::promise<void> observed_pending;
        auto started = observed_pending.get_future();
        std::thread reader([&] {
            require(f.Read().state == State::Unknown, "reader did not observe pending frame");
            ++reads;
            observed_pending.set_value();
            while (!done.load()) {
                const auto s = f.Read();
                require(s.state == State::Ready || s.state == State::Unknown, "invalid concurrent state");
                require(s.state == State::Ready ? (s.value >= 0 && s.value <= 100) : s.value == -1,
                        "torn snapshot");
                ++reads;
            }
        });
        started.get();
        f.End(pending, owner);
        for (int i = 0; i < 1000; ++i) update(f, i % 101);
        done.store(true); reader.join();
        require(reads.load() > 0, "reader never executed");
        require(copy.state == State::Ready && copy.value == 76, "snapshot not value-owned");
    } else { require(false, "unknown case"); }
}
