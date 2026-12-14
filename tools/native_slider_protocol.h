#pragma once
#include "native_slider_candidate.h"
#include <string>
#include <string_view>

namespace dc_slider_protocol {
using dc_slider_candidate::Snapshot;
using dc_slider_candidate::State;
inline bool Number(std::string_view text, unsigned maximum, bool zero = false) {
    if (text.empty() || text.size() > 7 || (text.size() > 1 && text[0] == '0')) return false;
    unsigned value = 0;
    for (const char c : text) {
        if (c < '0' || c > '9') return false;
        value = value * 10 + static_cast<unsigned>(c - '0');
    }
    return (zero || value) && value <= maximum;
}
inline bool Session(std::string_view text) {
    if (text.size() != 32) return false;
    for (const char c : text) if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    return true;
}
inline bool Campaign(std::string_view text) {
    if (text.size() != 13 || text[6] != '-') return false;
    for (std::size_t i = 0; i < text.size(); ++i)
        if (i != 6 && (text[i] < '0' || text[i] > '9')) return false;
    return true;
}
inline bool Tag(std::string_view text) {
    if (text.size() != 3 || text[0] < 'A' || text[0] > 'Z') return false;
    for (const char c : text) if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9'))) return false;
    return true;
}
struct Event {
    std::string campaign, tag, day, op, revision, format, save, epoch;
};
inline bool Parse(std::string_view line, Event& event) {
    if (line.size() > 256 || line.substr(0, 9) != "DC_PROBE|") return false;
    line.remove_prefix(9);
    unsigned seen = 0;
    while (!line.empty()) {
        const auto end = line.find('|');
        const auto field = line.substr(0, end);
        const auto split = field.find('=');
        if (split == std::string_view::npos) return false;
        const auto key = field.substr(0, split), value = field.substr(split + 1);
        unsigned bit = 0;
        std::string* destination = nullptr;
        if (key == "campaign") { bit = 1; destination = &event.campaign; }
        else if (key == "tag") { bit = 2; destination = &event.tag; }
        else if (key == "day") { bit = 4; destination = &event.day; }
        else if (key == "op") { bit = 8; destination = &event.op; }
        else if (key == "revision") { bit = 16; destination = &event.revision; }
        else if (key == "format") { bit = 32; destination = &event.format; }
        else if (key == "save") { bit = 64; destination = &event.save; }
        else if (key == "epoch") { bit = 128; destination = &event.epoch; }
        else return false;
        if (seen & bit) return false;
        seen |= bit;
        *destination = std::string(value);
        if (end == std::string_view::npos) break;
        line.remove_prefix(end + 1);
        if (line.empty()) return false;
    }
    const unsigned required = (event.op == "config" ? 127u : event.op == "config_refresh" ? 95u : 31u) | (seen & 128u);
    return seen == required && (!(seen & 128u) || Number(event.epoch, 1000000)) &&
        Campaign(event.campaign) && Tag(event.tag) && Number(event.day, 2000000, true) &&
        Number(event.revision, 1000000) &&
        (event.op == "config_open" || event.op == "config_close" || event.op == "key_show" || event.op == "key_hide" ||
         (event.op == "config_refresh" && Number(event.save, 1000000)) ||
         (event.op == "config" && Number(event.save, 1000000) &&
          (event.format == "openai" || event.format == "anthropic")));
}
inline std::string Context(const Event& event, const std::string& session) {
    return event.campaign + " " + event.tag + " " + event.day + " " + event.revision + " " + session + " " + event.save;
}

// Copies immutable click-time samples. No engine objects, pointers, requests or effects.
class Protocol {
public:
    bool Bind(const std::string& session, const std::string& epoch = "") {
        std::lock_guard<std::mutex> lock(mutex_);
        if (!epoch.empty() && !CurrentLoad(epoch)) return false;
        captured_ = armed_ = false;
        session_ = Session(session) ? session : "";
        return !session_.empty();
    }
    std::string ChatSession(const std::string& epoch = "") {
        std::lock_guard<std::mutex> lock(mutex_);
        return active_ && (epoch.empty() || CurrentLoad(epoch)) ? session_ : "";
    }
    std::string WindowContext() {
        std::lock_guard<std::mutex> lock(mutex_);
        return active_ && opened_ ? std::to_string(load_epoch_) + " " + scope_.campaign + " " + scope_.tag + " " + scope_.revision : "";
    }
    bool AcceptedSave(const Event& event) {
        std::lock_guard<std::mutex> lock(mutex_);
        return active_ && opened_ && captured_ && event.epoch == std::to_string(load_epoch_) &&
            Context(event, session_) == pending_ && event.format == saved_format_;
    }
    std::string SavedContext() {
        std::lock_guard<std::mutex> lock(mutex_);
        return active_ && opened_ && captured_ ? pending_ : "";
    }
    std::string LoadReply() {
        std::lock_guard<std::mutex> lock(mutex_);
        return load_.empty() ? "OK waiting " + std::to_string(load_epoch_) :
            "OK load " + std::to_string(load_epoch_) + " " + load_;
    }
    bool Activate(const std::string& epoch, const std::string& session) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (activation_attempted_ || !CurrentLoad(epoch) || session.empty() || session != session_) return false;
        activation_attempted_ = true;
        return true;
    }
    bool CompleteActivation(const std::string& epoch, const std::string& session) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (!activation_attempted_ || active_ || !CurrentLoad(epoch) || session.empty() || session != session_) return false;
        active_ = true;
        return true;
    }
    void Observe(const std::string& line, Snapshot snapshot) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (line.rfind("DC_LOAD|", 0) == 0 || line.find("Resetting game") != std::string::npos ||
            line.find("Executing History from") != std::string::npos || line.find("Launching SINGLEPLAYER") != std::string::npos) {
            Reset();
            if (!exhausted_ && line.rfind("DC_LOAD|", 0) == 0) {
                Event loaded;
                if (Parse("DC_PROBE|" + line.substr(8) + "|op=config_open|revision=1", loaded))
                    load_ = loaded.campaign + " " + loaded.tag + " " + loaded.day;
            }
            return;
        }
        if (!active_) return;
        Event event;
        if (!Parse(line, event) || event.epoch != std::to_string(load_epoch_)) return;
        if (event.op == "config_open") {
            release_.clear();
            if (!scope_.campaign.empty() && event.campaign == scope_.campaign && event.tag == scope_.tag &&
                (std::stoul(event.revision) <= std::stoul(scope_.revision) || std::stoul(event.day) < std::stoul(scope_.day))) {
                opened_ = captured_ = armed_ = false; return;
            }
            if (event.campaign != scope_.campaign || event.tag != scope_.tag) last_save_ = 0;
            scope_ = event;
            opened_ = true;
            captured_ = armed_ = false;
            return;
        }
        if (!opened_ || !SameScope(event) || std::stoul(event.day) < std::stoul(scope_.day)) return;
        if (event.op == "config_close") { opened_ = captured_ = armed_ = false; return; }
        if (event.op == "config_refresh") {
            release_.clear();
            captured_ = armed_ = false;
            const auto serial = std::stoul(event.save);
            if (serial <= last_save_ || session_.empty()) return;
            last_save_ = serial;
            scope_.day = event.day;
            pending_ = Context(event, session_);
            armed_ = true;
            return;
        }
        if (event.op == "config") {
            captured_ = false;
            const bool match = armed_ && Context(event, session_) == pending_;
            armed_ = false;
            if (!match) return;
            sample_ = snapshot;
            saved_format_ = event.format;
            release_ = pending_;
            captured_ = true;
        }
    }
    bool Release(const std::string& context) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (context.empty() || context != release_) return false;
        release_.clear();
        return true;
    }
    std::string SnapshotReply(const std::string& context, Snapshot current) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (!opened_ || !captured_ || session_.empty() || context != pending_ || sample_.state != State::Ready ||
            !sample_.generation || !sample_.sequence || sample_.value < 0 || sample_.value > 100 ||
            current.generation != sample_.generation || (current.state != State::Ready && current.state != State::Unknown))
            return "FAIL slider snapshot unavailable";
        return "OK ready " + std::to_string(sample_.generation) + " " + std::to_string(sample_.sequence) + " " +
            std::to_string(sample_.value) + " " + pending_;
    }
private:
    std::mutex mutex_;
    Event scope_{};
    std::string session_, pending_, release_, load_, saved_format_;
    std::uint64_t load_epoch_ = 0;
    bool active_ = false, activation_attempted_ = false, exhausted_ = false;
    Snapshot sample_{};
    unsigned long last_save_ = 0;
    bool opened_ = false, armed_ = false, captured_ = false;
    bool SameScope(const Event& event) const {
        return event.campaign == scope_.campaign && event.tag == scope_.tag && event.revision == scope_.revision;
    }
    bool CurrentLoad(const std::string& epoch) const {
        return !exhausted_ && !load_.empty() && epoch == std::to_string(load_epoch_);
    }
    void Reset() {
        active_ = activation_attempted_ = false;
        load_.clear();
        if (load_epoch_ >= 1000000) exhausted_ = true;
        else ++load_epoch_;
        opened_ = armed_ = captured_ = false;
        scope_ = {};
        release_.clear();
        last_save_ = 0;
    }
};
} // namespace dc_slider_protocol
