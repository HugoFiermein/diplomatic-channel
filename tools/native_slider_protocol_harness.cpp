#include "native_slider_protocol.h"
#include <cstdio>
#include <cstdlib>
#include <string>
using dc_slider_candidate::State;
using dc_slider_candidate::Snapshot;
using dc_slider_protocol::Protocol;
static void check(bool ok, const char* message) {
    if (!ok) { std::fprintf(stderr, "%s\n", message); std::exit(1); }
}
static const std::string session(32, 'a'), next_session(32, 'b');
static const std::string context = "123456-654321 GER 100 7 ";
static std::string prefix = "DC_PROBE|campaign=123456-654321|tag=GER|day=100|epoch=1|op=";
static Snapshot live{State::Ready, 2, 17, 76};
static void opened(Protocol& p) {
    p.Observe("DC_LOAD|campaign=123456-654321|tag=GER|day=100", live);
    check(p.Bind(session), "bind failed");
    const auto load = p.LoadReply();
    const auto start = std::string("OK load ").size();
    const auto epoch = load.substr(start, load.find(' ', start) - start);
    check(p.Activate(epoch, session) && p.CompleteActivation(epoch, session), "activation failed");
    prefix = "DC_PROBE|campaign=123456-654321|tag=GER|day=100|epoch=" + epoch + "|op=";
    p.Observe(prefix + "config_open|revision=7", live);
}
static void saved(Protocol& p, const char* serial = "1") {
    p.Observe(prefix + "config_refresh|revision=7|save=" + serial, live);
    p.Observe(prefix + "config|revision=7|format=openai|save=" + serial, live);
}
static std::string request(const std::string& s = session, const char* serial = "1") {
    return context + s + " " + serial;
}
int main(int argc, char** argv) {
    check(argc == 2, "case required");
    const std::string test = argv[1];
    Protocol p;
    opened(p);
    if (test == "capture") {
        saved(p);
        const Snapshot later{State::Ready, 2, 19, 92};
        check(p.SnapshotReply(request(), later) == "OK ready 2 17 76 " + request(), "returned late value");
        check(p.SnapshotReply(request(), later) == "OK ready 2 17 76 " + request(), "read mutated capture");
    } else if (test == "repeated") {
        saved(p);
        check(p.SnapshotReply(request(), live).rfind("OK ready", 0) == 0, "first not captured");
        saved(p);
        check(p.SnapshotReply(request(), live).rfind("FAIL", 0) == 0, "duplicate save rearmed capture");
        live.sequence = 19; live.value = 92; saved(p, "2");
        check(p.SnapshotReply(request(session, "1"), live).rfind("FAIL", 0) == 0, "old save accepted");
        check(p.SnapshotReply(request(session, "2"), live) == "OK ready 2 19 92 " + request(session, "2"),
            "new save failed");
    } else if (test == "session") {
        saved(p); check(p.Bind(next_session), "rebind failed");
        check(p.SnapshotReply(request(), live).rfind("FAIL", 0) == 0, "old session accepted");
        check(p.SnapshotReply(request(next_session), live).rfind("FAIL", 0) == 0, "old capture relabelled");
        saved(p, "2");
        check(p.SnapshotReply(request(next_session, "2"), live).rfind("OK ready", 0) == 0,
            "same open window cannot save after rebind");
    } else if (test == "close") {
        saved(p); p.Observe(prefix + "config_close|revision=7", live);
        check(p.SnapshotReply(request(), live).rfind("FAIL", 0) == 0, "closed scope readable");
        saved(p, "2");
        check(p.SnapshotReply(request(session, "2"), live).rfind("FAIL", 0) == 0, "save without open captured");
    } else if (test == "reset") {
        saved(p); p.Observe("DC_LOAD|campaign=222222-333333|tag=FRA|day=0", live);
        check(p.SnapshotReply(request(), live).rfind("FAIL", 0) == 0, "load kept capture");
    } else if (test == "lifecycle") {
        saved(p);
        for (Snapshot state : {Snapshot{State::Destroyed, 0, 18, -1}, Snapshot{State::Invalid, 0, 18, -1},
                Snapshot{State::Ready, 3, 20, 76}, Snapshot{State::Ambiguous, 0, 18, -1}})
            check(p.SnapshotReply(request(), state).rfind("FAIL", 0) == 0, "stale lifetime accepted");
        check(p.SnapshotReply(request(), Snapshot{State::Unknown, 2, 18, -1}).rfind("OK ready", 0) == 0,
            "later update invalidated immutable click sample");
    } else if (test == "nonready") {
        p.Observe(prefix + "config_refresh|revision=7|save=1", live);
        p.Observe(prefix + "config|revision=7|format=openai|save=1", Snapshot{State::Unknown, 2, 18, -1});
        check(p.SnapshotReply(request(), live).rfind("FAIL", 0) == 0, "unknown click later became ready");
    } else if (test == "release") {
        saved(p);
        check(!p.Release(request(next_session)), "wrong session released busy");
        check(p.Bind(next_session), "save rotation failed");
        p.Observe(prefix + "config_close|revision=7", live);
        check(p.Release(request()), "valid completed save cannot release after close/rebind");
        check(!p.Release(request()), "release replay accepted");
    } else if (test == "release_stale") {
        saved(p);
        p.Observe("DC_LOAD|campaign=123456-654321|tag=GER|day=100", live);
        check(!p.Release(request()), "load retained busy release");
        opened(p); saved(p);
        p.Observe(prefix + "config_open|revision=8", live);
        check(!p.Release(request()), "new window retained old busy release");
        p.Observe(prefix + "config_close|revision=8", live);
        p.Observe(prefix + "config_open|revision=9", live);
        p.Observe(prefix + "config_refresh|revision=9|save=2", live);
        p.Observe(prefix + "config|revision=9|format=openai|save=2", live);
        p.Observe(prefix + "config_refresh|revision=9|save=3", live);
        check(!p.Release("123456-654321 GER 100 9 " + session + " 2"), "new Save kept old release");
    } else if (test == "load_epoch") {
        check(p.LoadReply() == "OK load 1 123456-654321 GER 100", "current native load missing");
        p.Observe("DC_LOAD|campaign=222222-333333|tag=FRA|day=0", live);
        check(p.LoadReply() == "OK load 2 222222-333333 FRA 0", "second native load not current");
        check(!p.Bind(next_session, "1"), "stale load bound new world");
        check(!p.Activate("1", session), "stale load activated new world");
        check(p.Bind(next_session, "2") && p.Activate("2", next_session) && p.CompleteActivation("2", next_session),
            "current handshake failed");
        check(!p.Activate("2", next_session), "activation replay can reset active actions");
        p.Observe("Resetting game", live);
        check(p.LoadReply() == "OK waiting 3", "reset kept old load available");
        check(!p.Activate("3", next_session), "incomplete load activated");
    } else if (test == "schema") {
        for (const auto& bad : {prefix + "config|revision=7|format=openai|save=1",
                prefix + "config_refresh|revision=07|save=1", prefix + "config_refresh|revision=7|save=01",
                prefix + "config_refresh|revision=7|save=1|extra=x"}) p.Observe(bad, live);
        check(p.SnapshotReply(request(), live).rfind("FAIL", 0) == 0, "malformed log captured");
        saved(p);
        for (const auto& bad : {request() + " extra", context + session + " 01", context + session + " 0",
                context + session + " 1000001", std::string("123456-654321 FRA 100 7 ") + session + " 1"})
            check(p.SnapshotReply(bad, live).rfind("FAIL", 0) == 0, "malformed context accepted");
        check(!p.Bind("bad") && p.SnapshotReply(request(), live).rfind("FAIL", 0) == 0,
            "invalid bind retained usable old session");
    } else { check(false, "unknown case"); }
    return 0;
}
