#pragma once
#include "native_slider_protocol.h"

namespace dc_slider_binding {
static dc_slider_protocol::Protocol protocol;
static void (*on_event)(const std::string&) = nullptr;

static void Observe(const MsvcString* text) {
    const auto sample = dc_slider_runtime::fence.ReadForEvent(GetCurrentThreadId());
    char buffer[513];
    std::size_t size = 0;
    const auto copy = [](const MsvcString* source, char* output, std::size_t* length) -> bool {
        __try {
            if (!source || source->size > 512 || source->size > source->cap) return false;
            *length = source->size;
            std::memcpy(output, StrData(source), *length);
            output[*length] = 0;
            return true;
        } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
    };
    if (!copy(text, buffer, &size)) return;
    std::string line(buffer, size);
    while (!line.empty() && (line.back() == '\r' || line.back() == '\n')) line.pop_back();
    const auto probe = line.find("DC_PROBE|");
    const auto load = line.find("DC_LOAD|");
    if (probe != std::string::npos) line.erase(0, probe);
    else if (load != std::string::npos) line.erase(0, load);
    protocol.Observe(line, sample);
    if (on_event) on_event(line);
}
static std::string Command(const std::string& command) {
    static const std::string bind = "bridge.slider.bind ", snapshot = "bridge.slider.snapshot ",
        release = "bridge.slider.release ";
    if (command == "bridge.slider.load") return protocol.LoadReply();
    static const std::string activate = "bridge.slider.activate ";
    if (command.rfind(activate, 0) == 0) {
        const auto args = command.substr(activate.size());
        const auto split = args.find(' ');
        if (split == std::string::npos || !protocol.Activate(args.substr(0, split), args.substr(split + 1)))
            return "FAIL stale slider load";
        const auto reply = Query("every_country = { limit = { is_ai = no } "
            "set_variable = { dc_local_native_epoch = " + args.substr(0, split) + " } " +
            "clr_country_flag = dc_local_busy clr_country_flag = dc_local_settings_open "
            "clr_country_flag = dc_local_api_dropdown_open set_variable = { dc_local_offer_a = 0 } "
            "set_variable = { dc_local_offer_b = 0 } set_country_flag = dc_local_native_ready "
            "add_to_variable = { dc_local_dirty = 1 } }");
        return reply.rfind("OK ", 0) == 0 && protocol.CompleteActivation(args.substr(0, split), args.substr(split + 1))
            ? "OK activated" : "FAIL slider activation failed";
    }
    if (command.rfind(bind, 0) == 0) {
        const auto args = command.substr(bind.size());
        const auto split = args.find(' ');
        const auto end = split == std::string::npos ? split : args.find(' ', split + 1);
        const auto value = split == std::string::npos ? "" : args.substr(split + 1, end - split - 1);
        const auto epoch = end == std::string::npos ? "" : args.substr(end + 1);
        if (split == std::string::npos || !dc_slider_protocol::Session(args.substr(0, split)) ||
            !dc_slider_protocol::Number(value, 100, true) || (end != std::string::npos && epoch.empty()))
            return "FAIL invalid slider binding";
        const auto state = dc_slider_runtime::fence.Read().state;
        if (state == dc_slider_candidate::State::Invalid ||
            (dc_slider_runtime::Initial() < 0 && state != dc_slider_candidate::State::Unavailable &&
             state != dc_slider_candidate::State::Destroyed)) return "FAIL start worker before loading campaign";
        if (!protocol.Bind(args.substr(0, split), epoch) ||
            !dc_slider_runtime::ConfigureInitial(std::stoi(value))) return "FAIL slider binding unavailable";
        return "OK bound";
    }
    if (command.rfind(snapshot, 0) == 0)
        return protocol.SnapshotReply(command.substr(snapshot.size()), dc_slider_runtime::fence.Read());
    if (command.rfind(release, 0) == 0)
        return protocol.Release(command.substr(release.size())) ? "OK released" : "FAIL slider release unavailable";
    return "FAIL slider operation unavailable";
}
} // namespace dc_slider_binding
