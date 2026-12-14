#include "native_enter_state.h"
#include <cstdio>
#include <cstdlib>
#include <string>
using namespace dc_enter_state;
static void check(bool ok, const char* label) {
    if (!ok) { std::fprintf(stderr, "%s\n", label); std::exit(1); }
}
static Token fresh(State& s, bool keypad = false) {
    s.Physical(1, keypad, false, true, true);
    return s.Physical(1, keypad, true, false, false);
}
static Context context() { return {"123456-654321", "GER", "FRA", "7", std::string(32, 'a'), 3}; }
int main(int argc, char** argv) {
    check(argc == 2, "case required");
    const std::string test = argv[1];
    State s;
    s.Attach(1);
    if (test == "physical") {
        check(!s.Physical(1, false, true, false, false).serial, "initial UNKNOWN grants");
        const auto t = fresh(s);
        check(t.serial != 0, "release then fresh down denied");
        check(!s.Physical(1, false, true, true, false).serial, "repeat grants");
        check(!s.Physical(1, false, true, false, false).serial, "duplicate down grants");
        s.Physical(1, false, false, false, false);
        check(!s.Physical(1, false, true, false, false).serial, "malformed up rearms");
    } else if (test == "focus") {
        fresh(s); s.Invalidate();
        check(!s.Physical(1, false, true, false, false).serial, "focus change rearms");
        check(fresh(s).serial != 0, "physical release cannot recover");
        s.Attach(2);
        check(!s.Physical(1, false, true, false, false).serial, "wrong window grants");
        check(!s.Physical(2, false, true, false, false).serial, "window switch rearms");
    } else if (test == "keypad") {
        const auto a = fresh(s), b = fresh(s, true);
        check(a.serial && b.serial && a.serial != b.serial, "key identities aliased");
        check(!s.Physical(1, false, true, false, false).serial, "keypad release rearms main key");
    } else if (test == "copy_claim") {
        const auto t = fresh(s);
        const auto a = s.Begin(Kind::Wrapper, 11, t);
        check(s.Complete(a), "ctor failed");
        const auto b = s.Begin(Kind::Wrapper, 12, s.Peek(Kind::Wrapper, 11));
        check(s.Complete(b), "copy failed");
        check(s.Claim(s.Peek(Kind::Wrapper, 11)), "first claim denied");
        check(!s.Claim(s.Peek(Kind::Wrapper, 12)), "copy claims twice");
    } else if (test == "untagged") {
        const auto a = s.Begin(Kind::Wrapper, 11, fresh(s)); s.Complete(a);
        const auto b = s.Begin(Kind::Wrapper, 11, {}); s.Complete(b);
        check(!s.Peek(Kind::Wrapper, 11).serial, "untagged ctor inherits old token");
        check(!s.Complete(a), "old ctor restores tag");
    } else if (test == "destroy") {
        const auto a = s.Begin(Kind::Wrapper, 11, fresh(s));
        s.Remove(Kind::Wrapper, 11);
        check(!s.Complete(a), "nested destruction resurrected tag");
        const auto b = s.Begin(Kind::Wrapper, 11, fresh(s));
        check(!s.Complete(a) && s.Complete(b), "address reuse lacks generation fence");
    } else if (test == "node") {
        const auto t = fresh(s);
        const auto a = s.Begin(Kind::Node, 11, t); s.Complete(a);
        const auto b = s.Begin(Kind::Wrapper, 11, {}); s.Complete(b);
        check(s.Take(Kind::Node, 11).serial == t.serial, "poll cannot take exact node tag");
        check(!s.Take(Kind::Node, 11).serial, "node can be taken twice");
        check(!s.Peek(Kind::Wrapper, 11).serial, "node tag leaked into untagged wrapper");
    } else if (test == "overflow") {
        const auto t = fresh(s);
        for (std::uintptr_t i = 1; i <= State::Capacity; ++i)
            check(s.Complete(s.Begin(Kind::Wrapper, i, t)), "capacity reached too soon");
        check(!s.Complete(s.Begin(Kind::Wrapper, State::Capacity + 1, t)), "overflow accepted");
        check(!s.Claim(t), "overflow leaves old grants usable");
    } else if (test == "intent") {
        auto c = context();
        std::string draft = "public dummy draft";
        const auto t = fresh(s);
        check(s.Queue(t, c, draft, true), "valid intent denied");
        draft = "later edit";
        check(!s.Queue(t, c, draft, true), "duplicate queued");
        auto intent = s.TakeIntent(c);
        check(intent && intent->draft == "public dummy draft", "intent is not an immutable value copy");
        check(!s.TakeIntent(c), "intent can be taken twice");
        check(!s.Queue(t, c, draft, true), "completion rearms claim");
    } else if (test == "intent_invalid") {
        auto c = context();
        const auto t = fresh(s);
        check(!s.Queue(t, c, "draft", false), "ineligible intent queued");
        check(!s.Queue(t, c, "draft", true), "ineligible first attempt can retry");
        check(!s.Queue(fresh(s), c, std::string(8001, 'X'), true), "oversized draft queued");
        check(!s.Queue(fresh(s), c, " \t\r\n", true), "empty draft queued");
        check(!s.Queue(fresh(s), c, std::string("A\0B", 3), true), "NUL draft queued");
    } else if (test == "intent_stale") {
        auto c = context();
        check(s.Queue(fresh(s), c, "draft", true), "queue failed");
        s.Mouse();
        check(!s.TakeIntent(c), "mouse did not cancel pending intent");
        check(s.Queue(fresh(s), c, "draft", true), "second queue failed");
        ++c.panel_generation;
        check(!s.TakeIntent(c), "recreated panel retained intent");
        check(!s.TakeIntent(context()), "stale intent recovered later");
        check(s.Queue(fresh(s), c, "draft", true), "third queue failed");
        c.session[0] = 'b';
        check(!s.TakeIntent(c), "rotated session retained intent");
    } else if (test == "mouse_grant") {
        const auto t = fresh(s);
        const auto w = s.Begin(Kind::Wrapper, 11, t); s.Complete(w);
        s.Mouse();
        check(!s.Queue(s.Peek(Kind::Wrapper, 11), context(), "draft", true), "old outstanding Enter crossed mouse fence");
        check(!s.Claim(t), "mouse retained old claim");
        check(!s.Physical(1, false, true, false, false).serial, "mouse rearms held physical key");
        check(s.Queue(fresh(s), context(), "new press", true), "fresh release/down cannot recover after mouse");
    } else if (test == "keyup_bits") {
        s.Physical(1, false, false, false, true);
        check(!s.Physical(1, false, true, false, false).serial, "invalid keyup previous-state rearms latch");
        check(fresh(s).serial != 0, "valid previous-state keyup rejected");
    } else if (test == "exhaustion") {
        for (int counter = 0; counter != 3; ++counter) {
            State limited(2); limited.Attach(1);
            const auto t = fresh(limited);
            if (counter == 0) { fresh(limited); check(!fresh(limited).serial, "serial wrapped"); }
            if (counter == 1) {
                limited.Complete(limited.Begin(Kind::Node, 11, t));
                limited.Complete(limited.Begin(Kind::Node, 12, t));
                check(!limited.Complete(limited.Begin(Kind::Node, 13, t)), "generation wrapped");
            }
            if (counter == 2) { limited.Mouse(); limited.Mouse(); limited.Mouse(); }
            check(!limited.Claim(t), "exhaustion retained old grant");
            limited.Invalidate(); limited.Attach(2); limited.Attach(1);
            check(!fresh(limited).serial, "exhaustion recovered through invalidate/attach");
        }
    } else if (test == "eviction") {
        const auto old = fresh(s);
        const auto ticket = s.Begin(Kind::Wrapper, 11, old); s.Complete(ticket);
        for (std::size_t i = 0; i < State::Capacity; ++i) fresh(s);
        check(!s.Claim(old) && !s.Peek(Kind::Wrapper, 11).serial, "evicted grant aliased modulo slot");
    } else if (test == "pending_full") {
        auto c = context();
        check(s.Queue(fresh(s), c, "first", true), "first queue denied");
        const auto second = fresh(s);
        check(!s.Queue(second, c, "second", true), "full pending slot overwritten");
        auto intent = s.TakeIntent(c);
        check(intent && intent->draft == "first", "full slot mutated original draft");
        check(!s.Queue(second, c, "second", true), "full-slot failure can retry old grant");
    } else if (test == "overflow_recover") {
        const auto old = fresh(s);
        const auto old_ticket = s.Begin(Kind::Node, 999, old);
        for (std::uintptr_t i = 1; i <= State::Capacity; ++i) s.Begin(Kind::Wrapper, i, old);
        const auto next = fresh(s);
        check(next.serial && next.serial != old.serial, "sidecar overflow cannot safely recover");
        check(!s.Claim(old) && !s.Complete(old_ticket), "recovery revived old token/ticket");
        check(s.Complete(s.Begin(Kind::Node, 999, next)), "new construction failed after recovery");
    } else { check(false, "unknown case"); }
    return 0;
}
