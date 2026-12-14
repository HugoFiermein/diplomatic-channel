#include "native_slider_candidate.h"
#include <atomic>
#include <cassert>
#include <climits>
#include <cstring>
#include <thread>
#include <vector>

using namespace dc_slider_candidate;
Snapshot ReadOther(Core&);
static int identity_a, identity_b;
static void* A = &identity_a;
static void* B = &identity_b;
static void Create(Core& c, void* p) { const auto t = c.FactoryBegin(); c.Created(t, p); }
static void Ready(Core& c, void* p, int value) { c.Publish(c.Begin(p), value * Unit); }

int main(int argc, char** argv) {
    assert(argc == 2);
    const auto is = [&](const char* s) { return std::strcmp(argv[1], s) == 0; };
    if (is("snap")) {
        for (const auto anchor : {0LL, 2500000LL, 5000000LL, 7500000LL, 10000000LL}) {
            for (const auto sign : {-1, 1}) {
                assert(SoftSnap(anchor + sign * 74999) == anchor);
                assert(SoftSnap(anchor + sign * 75000) == anchor);
                assert(SoftSnap(anchor + sign * 75001) == anchor + sign * 75001);
            }
        }
        assert(SoftSnap(LLONG_MIN) == LLONG_MIN);
        assert(SoftSnap(LLONG_MAX) == LLONG_MAX);
    } else if (is("integers")) {
        for (int n = 0; n <= 100; ++n) assert(SoftSnap(n * Unit) == n * Unit);
    } else if (is("forward")) {
        Core c; Create(c, A);
        int range = 0; std::int64_t out = -1, candidate = 7570000;
        unsigned calls = 0;
        const auto original = [&](void* r, std::int64_t* o, const std::int64_t* p) {
            ++calls; assert(r == &range && o == &out && p != &candidate);
            assert(*p == 7500000 && candidate == 7570000);
            *o = 9200000; return o;
        };
        assert(Normalize(c, A, &range, &out, &candidate, original) == &out);
        assert(calls == 1 && c.Read().value == 92);
    } else if (is("snapshot")) {
        Core c; assert(c.Read().state == State::Unavailable);
        Create(c, A); const auto initial = c.Read();
        assert(initial.state == State::Unknown && initial.value == -1);
        Ready(c, A, 76); const auto copy = ReadOther(c);
        Ready(c, A, 92);
        assert(copy.value == 76 && copy.state == State::Ready);
        assert(copy.generation == c.Read().generation && c.Read().value == 92);
    } else if (is("factory_race")) {
        Core c; Create(c, A); const auto t = c.FactoryBegin();
        c.Destroyed(B); c.Created(t, B); Ready(c, A, 76);
        assert(c.Read().state == State::Invalid && c.Read().value == -1);
        c.Destroyed(A); Create(c, A); Ready(c, A, 92);
        assert(c.Read().state == State::Invalid);
    } else if (is("duplicates")) {
        Core c; Create(c, A); Create(c, B); Ready(c, A, 76);
        assert(c.Read().state == State::Ambiguous && c.Read().value == -1);
        c.Destroyed(B); assert(c.Read().state == State::Unknown);
        Ready(c, A, 92); assert(c.Read().value == 92);
        Create(c, A); assert(c.Read().state == State::Invalid);
        Core full; int addresses[Core::Capacity + 1]{};
        for (auto& p : addresses) Create(full, &p);
        assert(full.Read().state == State::Invalid);
    } else if (is("membership")) {
        Core c; Create(c, A); const auto t = c.Begin(A);
        Create(c, B); c.Destroyed(B); c.Publish(t, 7600000);
        assert(c.Read().state == State::Unknown && c.Read().value == -1);
        Ready(c, A, 92); assert(c.Read().value == 92);
    } else if (is("reuse")) {
        Core c; Create(c, A); const auto t = c.Begin(A); const auto g = c.Read().generation;
        c.Destroyed(A); assert(c.Read().state == State::Destroyed);
        Create(c, A); c.Publish(t, 7600000);
        assert(c.Read().generation != g && c.Read().state == State::Unknown);
        const auto fresh = c.Begin(A); c.Publish(fresh, 9200000); c.Publish(fresh, 7600000);
        assert(c.Read().value == 92);
    } else if (is("nested")) {
        Core c; Create(c, A); const auto outer = c.Begin(A);
        c.Publish(c.Begin(A), 7600001); c.Publish(outer, 9200000);
        assert(c.Read().state == State::Invalid && c.Read().value == -1);
        Core newer; Create(newer, A);
        const auto next = newer.Begin(A); Ready(newer, A, 76); newer.Publish(next, 9200000);
        assert(newer.Read().state == State::Invalid && newer.Read().value == -1);
    } else if (is("output")) {
        for (const auto value : {-1LL, 10000001LL, 7600001LL, LLONG_MIN, LLONG_MAX}) {
            Core c; Create(c, A); c.Publish(c.Begin(A), value);
            assert(c.Read().state == State::Invalid && c.Read().value == -1);
        }
        Core c; Create(c, A); Ready(c, A, 0); assert(c.Read().value == 0);
        Ready(c, A, 100); assert(c.Read().value == 100);
    } else if (is("notifications")) {
        Core c; Create(c, A);
        std::int64_t out = 0, candidate = 7600000;
        auto original = [](void*, std::int64_t* o, const std::int64_t* p) { *o = *p; return o; };
        Normalize(c, A, nullptr, &out, &candidate, original);
        const auto copy = c.Read(); out = 9200000; c.Destroyed(A);
        assert(copy.state == State::Ready && copy.value == 76);
        assert(c.Read().state == State::Destroyed && c.Read().value == -1);
        Create(c, A);
        auto destroy = [&](void*, std::int64_t* o, const std::int64_t* p) {
            c.Destroyed(A); *o = *p; return o;
        };
        Normalize(c, A, nullptr, &out, &candidate, destroy);
        assert(c.Read().state == State::Destroyed);
        Create(c, A); unsigned calls = 0;
        auto reentrant = [&](void*, std::int64_t* o, const std::int64_t*) {
            ++calls; Ready(c, A, 92); *o = 7600000; return o;
        };
        Normalize(c, A, nullptr, &out, &candidate, reentrant);
        assert(calls == 1 && c.Read().state == State::Invalid);
    } else if (is("forward_failures")) {
        std::int64_t out = 0, other = 0, candidate = 7570000;
        int range = 0; unsigned calls = 0;
        Core untracked;
        auto untouched = [&](void* r, std::int64_t* o, const std::int64_t* p) {
            ++calls; assert(r == &range && o == &out && p == &candidate); return &other;
        };
        assert(Normalize(untracked, A, &range, &out, &candidate, untouched) == &other);
        assert(calls == 1 && untracked.Read().state == State::Unavailable);
        Core null_candidate; Create(null_candidate, A); calls = 0;
        auto no_candidate = [&](void* r, std::int64_t* o, const std::int64_t* p) {
            ++calls; assert(r == &range && o == &out && !p); return &other;
        };
        assert(Normalize(null_candidate, A, &range, &out, nullptr, no_candidate) == &other);
        assert(calls == 1 && null_candidate.Read().state == State::Invalid);
        for (bool no_output : {false, true}) {
            Core c; Create(c, A); calls = 0;
            auto bad_output = [&](void* r, std::int64_t* o, const std::int64_t* p) {
                ++calls; assert(r == &range && o == (no_output ? nullptr : &out));
                assert(p != &candidate && *p == 7500000); return &other;
            };
            assert(Normalize(c, A, &range, no_output ? nullptr : &out, &candidate, bad_output) == &other);
            assert(calls == 1 && c.Read().state == State::Invalid);
        }
    } else if (is("nested_commit")) {
        for (bool inner_invalid : {false, true}) {
            Core c; Create(c, A);
            std::int64_t outer_output = 0, inner_output = 0;
            std::int64_t candidate = 7600000, inner_candidate = 9200000, fake_current = 0;
            auto inner = [&](void*, std::int64_t* o, const std::int64_t* p) {
                *o = inner_invalid ? 7600001 : *p; return o;
            };
            auto outer = [&](void*, std::int64_t* o, const std::int64_t* p) {
                Normalize(c, A, nullptr, &inner_output, &inner_candidate, inner);
                fake_current = inner_output;
                assert(c.Read().state != State::Ready);
                *o = *p; return o;
            };
            Normalize(c, A, nullptr, &outer_output, &candidate, outer);
            fake_current = outer_output;
            assert(fake_current == 7600000 && c.Read().state == State::Invalid);
            Ready(c, A, 50); assert(c.Read().state == State::Invalid);
        }
    } else if (is("writers")) {
        Core c; Create(c, A); std::atomic<int> stage{0};
        std::thread first([&] {
            const auto t = c.Begin(A); stage = 1;
            while (stage.load() < 2) std::this_thread::yield();
            c.Publish(t, 7600000);
        });
        std::thread second([&] {
            while (stage.load() < 1) std::this_thread::yield();
            const auto t = c.Begin(A); c.Publish(t, 9200000);
            assert(c.Read().state == State::Invalid); stage = 2;
        });
        first.join(); second.join();
        assert(c.Read().state == State::Invalid && c.Read().value == -1);
    } else if (is("exhaustion")) {
        Core c(4); Create(c, A); const auto old = c.Begin(A); c.Publish(old, 7600000);
        assert(c.Read().state == State::Ready && c.Read().sequence == 3);
        Ready(c, A, 92); c.Publish(old, 0);
        assert(c.Read().state == State::Invalid && c.Read().sequence == 4 && c.Read().value == -1);
        Create(c, B); c.Destroyed(A); Ready(c, B, 50);
        assert(c.Read().state == State::Invalid);
        Core epochs(2); epochs.Destroyed(A); epochs.Destroyed(B); epochs.Destroyed(A);
        Create(epochs, A); Ready(epochs, A, 76); assert(epochs.Read().state == State::Invalid);
    } else if (is("concurrent")) {
        Core c; Create(c, A); std::atomic<bool> done{false};
        std::thread writer([&] { for (int i = 0; i < 10000; ++i) Ready(c, A, i % 101); done = true; });
        do {
            const auto s = ReadOther(c);
            assert(s.generation != 0 && s.sequence != 0);
            if (s.state == State::Ready) assert(s.value >= 0 && s.value <= 100);
            else assert(s.value == -1);
        } while (!done);
        writer.join();
    } else { return 2; }
}
