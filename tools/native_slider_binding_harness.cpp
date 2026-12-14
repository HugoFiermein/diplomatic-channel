#define main dc_runtime_fixture_main
#include "native_slider_runtime_harness.cpp"
#undef main
static unsigned activations = 0;
static void (*during_activation)() = nullptr;
static bool activation_failure = false;
static std::string Query(const std::string& effect) {
    ++activations;
    require(effect.find("set_country_flag = dc_local_native_ready") != std::string::npos, "unexpected activation effect");
    if (during_activation) during_activation();
    return activation_failure ? "FAIL fixture" : "OK ";
}
#include "native_slider_binding.h"
static void emit(const std::string& value) {
    MsvcString text{};
    text.ptr = value.data(); text.size = value.size(); text.cap = value.size() > 15 ? value.size() : 16;
    dc_slider_binding::Observe(&text);
}
int main(int argc, char** argv) {
    require(argc == 2, "case required");
    const std::string test = argv[1];
    char name[] = "fixture", init[] = "abi_initial";
    char* args[] = {name, init};
    require(dc_runtime_fixture_main(2, args) == 0, "runtime fixture failed");
    const std::string session(32, 'a');
    const std::string prefix = "DC_PROBE|campaign=123456-654321|tag=GER|day=100|epoch=1|op=";
    const auto bind = "bridge.slider.bind " + session + " 76";
    const auto request = "bridge.slider.snapshot 123456-654321 GER 100 7 " + session + " 1";
    require(dc_slider_binding::Command(bind) == "OK bound", "binding command failed");
    emit("[12:34:56] DC_LOAD|campaign=123456-654321|tag=GER|day=100");
    require(dc_slider_binding::Command("bridge.slider.activate 1 " + session) == "OK activated", "activation failed");
    emit("[12:34:56] " + prefix + "config_open|revision=7\r\n");
    emit("[12:34:56] " + prefix + "config_refresh|revision=7|save=1\n");
    emit("[12:34:56] " + prefix + "config|revision=7|format=openai|save=1\n");
    if (test == "activation_failure") {
        emit("DC_LOAD|campaign=123456-654321|tag=GER|day=100");
        require(dc_slider_binding::Command("bridge.slider.bind " + session + " 76 2") == "OK bound", "bind failed");
        activation_failure = true;
        require(dc_slider_binding::Command("bridge.slider.activate 2 " + session).rfind("FAIL", 0) == 0,
            "failed Query reported activation");
        activation_failure = false;
        require(dc_slider_binding::Command("bridge.slider.activate 2 " + session).rfind("FAIL", 0) == 0,
            "unknown Query result allowed activation retry");
        require(activations == 2, "failed activation was replayed");
        const auto failed_prefix = std::string("DC_PROBE|campaign=123456-654321|tag=GER|day=100|epoch=2|op=");
        emit(failed_prefix + "config_open|revision=7");
        emit(failed_prefix + "config_refresh|revision=7|save=1");
        emit(failed_prefix + "config|revision=7|format=openai|save=1");
        require(dc_slider_binding::Command(request).rfind("FAIL", 0) == 0,
            "failed activation left capture active");
    } else if (test == "activation_reset") {
        emit("DC_LOAD|campaign=222222-333333|tag=FRA|day=0");
        require(dc_slider_binding::Command("bridge.slider.bind " + session + " 76 2") == "OK bound", "bind failed");
        during_activation = []() {
            during_activation = nullptr;
            emit("DC_LOAD|campaign=333333-444444|tag=ENG|day=0");
        };
        require(dc_slider_binding::Command("bridge.slider.activate 2 " + session).rfind("FAIL", 0) == 0,
            "reset during Query reported successful activation");
    } else if (test == "load_epoch") {
        emit("DC_LOAD|campaign=222222-333333|tag=FRA|day=0");
        require(dc_slider_binding::Command("bridge.slider.load") == "OK load 2 222222-333333 FRA 0", "native load status stale");
        require(dc_slider_binding::Command("bridge.slider.bind " + session + " 76 1").rfind("FAIL", 0) == 0,
            "old load allowed binding");
        require(dc_slider_binding::Command("bridge.slider.activate 1 " + session).rfind("FAIL", 0) == 0,
            "old load allowed activation");
        require(activations == 1, "stale load executed activation effect");
        emit(prefix + "config_open|revision=8");
        emit(prefix + "config_refresh|revision=8|save=2");
        emit(prefix + "config|revision=8|format=openai|save=2");
        require(dc_slider_binding::Command("bridge.slider.snapshot 123456-654321 GER 100 8 " + session + " 2").rfind("FAIL", 0) == 0,
            "inactive native load captured config");
        require(dc_slider_binding::Command("bridge.slider.bind " + session + " 76 2") == "OK bound", "current bind failed");
        require(dc_slider_binding::Command("bridge.slider.activate 2 " + session) == "OK activated", "current activate failed");
        require(dc_slider_binding::Command("bridge.slider.activate 2 " + session).rfind("FAIL", 0) == 0,
            "activation replay accepted");
        require(activations == 2, "activation replay executed effect");
    } else if (test == "wrong_thread") {
        fixture_thread = 8;
        emit(prefix + "config_refresh|revision=7|save=2");
        emit(prefix + "config|revision=7|format=openai|save=2");
        fixture_thread = 7;
        require(dc_slider_binding::Command("bridge.slider.snapshot 123456-654321 GER 100 7 " + session + " 2").rfind("FAIL", 0) == 0,
            "foreign logger thread captured a slider value");
        require(fence.Read().state == dc_slider_candidate::State::Ready, "unrelated log thread poisoned slider");
    } else if (test == "capture") {
        // Log copies value76; a later rendered input must not change that capture.
        current() = 92;
        const auto ticket = fence.Begin(object, 7);
        fence.Sample(ticket, 9200000, 7); fence.End(ticket, 7);
        require(dc_slider_binding::Command(request) == "OK ready 1 2 76 123456-654321 GER 100 7 " + session + " 1",
            "actual binding returned late value or lost context");
    } else if (test == "schema") {
        for (const auto& command : {"bridge.slider.bind " + session + " 76.0", bind + " extra",
                "bridge.slider.bind " + session + " 076", "bridge.slider.bind " + session + " -1",
                std::string("bridge.slider.bind bad 76"), request + " extra"})
            require(dc_slider_binding::Command(command).rfind("FAIL", 0) == 0, "bad command accepted");
    } else if (test == "close") {
        emit(prefix + "config_close|revision=7");
        require(dc_slider_binding::Command(request).rfind("FAIL", 0) == 0, "close kept capture");
    } else if (test == "release") {
        const auto release = "bridge.slider.release 123456-654321 GER 100 7 " + session + " 1";
        require(dc_slider_binding::Command(release + " extra").rfind("FAIL", 0) == 0, "invalid release accepted");
        require(dc_slider_binding::Command("bridge.slider.bind " + std::string(32, 'b') + " 76") == "OK bound", "rotation failed");
        emit(prefix + "config_close|revision=7");
        require(dc_slider_binding::Command(release) == "OK released", "click cannot complete after rotation/close");
        require(dc_slider_binding::Command(release).rfind("FAIL", 0) == 0, "release replayed");
    } else if (test == "overflow") {
        emit(std::string(513, 'X'));
        require(dc_slider_binding::Command(request).rfind("OK ready", 0) == 0, "unrelated oversized log changed state");
    } else { require(false, "unknown case"); }
    return 0;
}
