#define main dc_runtime_fixture_main
#include "native_slider_runtime_harness.cpp"
#undef main
using DWORD = unsigned;
static void* key_boxes[2] = {reinterpret_cast<void*>(0x1000), reinterpret_cast<void*>(0x2000)};
static std::string key_text[2];
static bool masks[2] = {true, true};
static int role(void* box) { return box == key_boxes[0] ? 0 : box == key_boxes[1] ? 1 : -1; }
static bool RawBoxName(void* box, char* output, std::size_t) {
    const int r = role(box);
    if (r < 0) return false;
    std::strcpy(output, r == 0 ? "dc_local_api_key" : ("dc_local_api_key" "_current"));
    return true;
}
static long long RawBoxLen(void* box) { const int r = role(box); return r < 0 ? -1 : static_cast<long long>(key_text[r].size()); }
static bool fail_read_new = false, fail_clear_new = false;
static bool ReadBoxUtf8(void* box, std::string& output) { const int r = role(box); if (r < 0 || (r == 0 && fail_read_new)) return false; output = key_text[r]; return true; }
static bool RawBoxSetText(void* box, const char* text) { const int r = role(box); if (r < 0 || (r == 0 && !*text && fail_clear_new)) return false; key_text[r] = text; return true; }
static void Refresh(void*) {}
static auto g_ebRefresh = &Refresh;
static void FakeMask(void* box, bool mask) { masks[role(box)] = mask; }
#define DC_SECRET_MASK(box, mask) FakeMask(box, mask)
static void SecureZeroMemory(void* address, std::size_t size) { std::memset(address, 0, size); }
static std::string Query(const std::string&) { return "OK "; }
namespace dc_chat_input { static bool Matches(std::uintptr_t, const unsigned char*, std::size_t) { return true; } }
#include "native_slider_binding.h"
#include "native_secret_runtime.h"
static void emit(const std::string& value) {
    MsvcString text{}; text.ptr = value.data(); text.size = value.size(); text.cap = value.size();
    dc_slider_binding::Observe(&text);
}
int main(int argc, char** argv) {
    require(argc == 2, "case required");
    const std::string test = argv[1];
    char fixture[] = "fixture", init[] = "abi_initial"; char* args[] = {fixture, init};
    require(dc_runtime_fixture_main(2, args) == 0, "runtime fixture failed");
    dc_secret::owner = 7;
    dc_secret::fields[0] = {key_boxes[0], 1}; dc_secret::fields[1] = {key_boxes[1], 2};
    dc_secret::serial = 2;
    dc_slider_binding::on_event = &dc_secret::Observe;
    const std::string session(32, 'a');
    const std::string prefix = "DC_PROBE|campaign=123456-654321|tag=GER|day=100|epoch=1|op=";
    const auto context = "123456-654321 GER 100 7 " + session + " 1";
    require(dc_slider_binding::Command("bridge.slider.bind " + session + " 76") == "OK bound", "bind failed");
    emit("DC_LOAD|campaign=123456-654321|tag=GER|day=100");
    require(dc_slider_binding::Command("bridge.slider.activate 1 " + session) == "OK activated", "activation failed");
    emit(prefix + "config_open|revision=7");
    dc_secret::Tick();
    const auto open = "bridge.key.open 1 123456-654321 GER 7 " + dc_secret::Hex("DC_DUMMY_CURRENT");
    if (test != "late_open") {
        require(dc_secret::Command(open).rfind("OK opened", 0) == 0, "key open failed");
        require(key_text[1] == "DC_DUMMY_CURRENT" && key_text[0].empty(), "current/new were mixed");
    }
    key_text[0] = "DC_DUMMY_NEW";
    emit(prefix + "config_refresh|revision=7|save=1"); emit(prefix + "config|revision=7|format=openai|save=1");
    if (test == "clear_failed" || test == "read_failed") {
        fail_clear_new = test == "clear_failed"; fail_read_new = test == "read_failed";
        require(dc_secret::Command("bridge.key.finish " + context + " commit " + dc_secret::Hex("DC_DUMMY_NEW")).rfind("FAIL", 0) == 0, "failed field operation returned success");
        require(key_text[0] == "DC_DUMMY_NEW" && !dc_secret::saved_context.empty(), "failed completion lost draft/snapshot");
    } else if (test == "late_open" || test == "repeat_open") {
        if (test == "late_open") require(dc_secret::Command("bridge.key.finish " + context + " commit " + dc_secret::Hex("DC_DUMMY_NEW")) == "OK updated", "finish failed");
        const auto before = key_text[1];
        require(dc_secret::Command(open).rfind("FAIL", 0) == 0 && key_text[1] == before, "late/repeated open overwrote current");
    } else if (test == "rejected_config") {
        key_text[0] = "DC_DUMMY_LATER";
        emit(prefix + "config|revision=8|format=openai|save=1");
        require(dc_secret::Command("bridge.key.read_new " + context) == "OK key " + dc_secret::Hex("DC_DUMMY_NEW"), "rejected config replaced snapshot");
    } else if (test == "capture") {
        key_text[0] = "DC_DUMMY_LATER";
        require(dc_secret::Command("bridge.key.read_new " + context) == "OK key " + dc_secret::Hex("DC_DUMMY_NEW"), "captured late key instead of Save key");
        require(dc_secret::Command("bridge.key.finish " + context + " commit " + dc_secret::Hex("DC_DUMMY_NEW")) == "OK updated", "finish failed");
        require(key_text[0] == "DC_DUMMY_LATER" && key_text[1] == "DC_DUMMY_NEW", "commit deleted later draft or retained old current");
    } else if (test == "clear") {
        require(dc_secret::Command("bridge.key.finish " + context + " commit " + dc_secret::Hex("DC_DUMMY_NEW")) == "OK updated", "commit failed");
        require(key_text[0].empty(), "committed new field not cleared");
    } else if (test == "error") {
        require(dc_secret::Command("bridge.key.finish " + context + " refresh " + dc_secret::Hex("DC_DUMMY_ACTUALLY_SAVED")) == "OK updated", "error refresh failed");
        require(key_text[0] == "DC_DUMMY_NEW" && key_text[1] == "DC_DUMMY_ACTUALLY_SAVED", "failed Save erased draft or claimed stale current");
    } else if (test == "reveal") {
        emit(prefix + "key_show|revision=7"); dc_secret::Tick();
        require(!masks[0] && !masks[1], "show did not reveal");
        emit(prefix + "key_hide|revision=7"); dc_secret::Tick();
        require(masks[0] && masks[1], "hide did not mask");
        require(key_text[0] == "DC_DUMMY_NEW" && key_text[1] == "DC_DUMMY_CURRENT", "presentation replaced real field data");
    } else if (test == "stale") {
        emit(prefix + "config_close|revision=7");
        require(dc_secret::Command(open).rfind("FAIL", 0) == 0, "stale queued fill reopened closed window");
        require(dc_secret::Command("bridge.key.read_new " + context).rfind("FAIL", 0) == 0, "closed snapshot readable");
        dc_secret::Tick(); require(key_text[0].empty() && key_text[1].empty(), "close retained fields");
    } else if (test == "destroy") {
        dc_secret::Destroyed(key_boxes[0]);
        dc_secret::fields[0] = {key_boxes[0], 9};
        emit("unrelated game log");
        require(dc_secret::Command(open).rfind("FAIL", 0) == 0, "dtor/recreate revived old queued fill");
    } else if (test == "thread") {
        fixture_thread = 8;
        require(dc_secret::Command(open).rfind("FAIL", 0) == 0, "foreign thread used key field");
    } else { require(false, "unknown case"); }
    return 0;
}
