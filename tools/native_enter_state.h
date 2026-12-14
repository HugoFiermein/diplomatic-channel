#pragma once
#include <array>
#include <cstdint>
#include <limits>
#include <mutex>
#include <optional>
#include <string>
#include <utility>

namespace dc_enter_state {
struct Token { std::uint64_t serial = 0; };
enum class Kind { Node, Wrapper };
struct Ticket {
    Kind kind = Kind::Node;
    std::uintptr_t identity = 0;
    std::uint64_t generation = 0;
};
struct Context {
    std::string campaign, player, target, revision, session;
    std::uint64_t panel_generation = 0, turn = 0;
    bool operator==(const Context& other) const {
        return campaign == other.campaign && player == other.player && target == other.target &&
            revision == other.revision && session == other.session && panel_generation == other.panel_generation && turn == other.turn;
    }
};
struct Intent { Context context; std::string draft; std::uint64_t serial = 0, mouse_epoch = 0; };

// Metadata only. Physical() accepts proven Win32 Enter events, never synthetic pump releases.
class State {
public:
    static constexpr std::size_t Capacity = 64;
    explicit State(std::uint64_t limit = (std::numeric_limits<std::uint64_t>::max)()) : limit_(limit) {}
    void Attach(std::uintptr_t window) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (window_ != window) { Cancel(); window_ = window; }
    }
    void Invalidate() {
        std::lock_guard<std::mutex> lock(mutex_);
        Cancel();
    }
    Token Physical(std::uintptr_t window, bool keypad, bool down, bool previous, bool transition) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (failed_ || !window_ || window != window_) return {};
        auto& key = keys_[keypad ? 1 : 0];
        if (!down) {
            if (transition && previous) key = Key::Armed;
            return {};
        }
        const bool fresh = key == Key::Armed && !previous && !transition;
        key = Key::Held;
        if (!fresh || !Advance(serial_)) return {};
        grants_[serial_ % Capacity] = {serial_, false};
        return {serial_};
    }
    Ticket Begin(Kind kind, std::uintptr_t identity, Token token) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (failed_ || !identity) return {};
        Slot* slot = Find(kind, identity);
        if (!slot) {
            for (auto& entry : slots_) if (!entry.identity) { slot = &entry; break; }
        }
        if (!slot) { Cancel(); return {}; }
        if (!Advance(generation_)) return {};
        *slot = {kind, identity, generation_, GrantFor(token) ? token : Token{}, false};
        return {kind, identity, generation_};
    }
    bool Complete(Ticket ticket) {
        std::lock_guard<std::mutex> lock(mutex_);
        auto* slot = Find(ticket.kind, ticket.identity);
        if (failed_ || !ticket.generation || !slot || slot->generation != ticket.generation || slot->ready) return false;
        slot->ready = true;
        return true;
    }
    Token Peek(Kind kind, std::uintptr_t identity) {
        std::lock_guard<std::mutex> lock(mutex_);
        return PeekLocked(Find(kind, identity));
    }
    Token Take(Kind kind, std::uintptr_t identity) {
        std::lock_guard<std::mutex> lock(mutex_);
        auto* slot = Find(kind, identity);
        const auto token = PeekLocked(slot);
        if (slot) *slot = {};
        return token;
    }
    void Remove(Kind kind, std::uintptr_t identity) { Take(kind, identity); }
    bool Claim(Token token) {
        std::lock_guard<std::mutex> lock(mutex_);
        return ClaimLocked(token);
    }
    bool Queue(Token token, const Context& context, const std::string& draft, bool eligible) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (!ClaimLocked(token) || !eligible || pending_ || !Valid(context) || draft.empty() || draft.size() > 8000 ||
            draft.find('\0') != std::string::npos || draft.find_first_not_of(" \t\r\n") == std::string::npos) return false;
        pending_ = Intent{context, draft, token.serial, mouse_epoch_};
        return true;
    }
    void Mouse() {
        std::lock_guard<std::mutex> lock(mutex_);
        pending_.reset();
        grants_.fill({});
        Advance(mouse_epoch_);
    }
    std::optional<Intent> TakeIntent(const Context& current) {
        std::lock_guard<std::mutex> lock(mutex_);
        auto result = std::move(pending_);
        pending_.reset();
        if (!result || failed_ || !(result->context == current) || result->mouse_epoch != mouse_epoch_) return {};
        return result;
    }
private:
    enum class Key { Unknown, Armed, Held };
    struct Grant { std::uint64_t serial = 0; bool claimed = false; };
    struct Slot {
        Kind kind = Kind::Node;
        std::uintptr_t identity = 0;
        std::uint64_t generation = 0;
        Token token{};
        bool ready = false;
    };
    std::mutex mutex_;
    std::array<Key, 2> keys_{};
    std::array<Grant, Capacity> grants_{};
    std::array<Slot, Capacity> slots_{};
    std::optional<Intent> pending_;
    std::uintptr_t window_ = 0;
    std::uint64_t serial_ = 0, generation_ = 0, mouse_epoch_ = 0;
    const std::uint64_t limit_;
    bool failed_ = false;
    void Cancel() {
        keys_.fill(Key::Unknown);
        grants_.fill({});
        slots_.fill({});
        pending_.reset();
    }
    bool Advance(std::uint64_t& value) {
        if (failed_ || value >= limit_) { failed_ = true; Cancel(); return false; }
        ++value;
        return true;
    }
    Grant* GrantFor(Token token) {
        if (failed_ || !token.serial) return nullptr;
        auto& grant = grants_[token.serial % Capacity];
        return grant.serial == token.serial ? &grant : nullptr;
    }
    bool ClaimLocked(Token token) {
        auto* grant = GrantFor(token);
        if (!grant || grant->claimed) return false;
        grant->claimed = true;
        return true;
    }
    Slot* Find(Kind kind, std::uintptr_t identity) {
        if (identity) for (auto& slot : slots_) if (slot.identity == identity && slot.kind == kind) return &slot;
        return nullptr;
    }
    Token PeekLocked(Slot* slot) {
        return slot && slot->ready && GrantFor(slot->token) ? slot->token : Token{};
    }
    static bool Tag(const std::string& value) {
        if (value.size() != 3 || value[0] < 'A' || value[0] > 'Z') return false;
        for (const char c : value) if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9'))) return false;
        return true;
    }
    static bool Valid(const Context& c) {
        if (c.campaign.size() != 13 || c.campaign[6] != '-' || !Tag(c.player) || !Tag(c.target) || c.player == c.target ||
            c.session.size() != 32 || !c.panel_generation || c.revision.empty() || c.revision.size() > 7 ||
            c.revision[0] == '0') return false;
        for (std::size_t i = 0; i < c.campaign.size(); ++i)
            if (i != 6 && (c.campaign[i] < '0' || c.campaign[i] > '9')) return false;
        for (const char x : c.session) if (!((x >= '0' && x <= '9') || (x >= 'a' && x <= 'f'))) return false;
        unsigned revision = 0;
        for (const char x : c.revision) {
            if (x < '0' || x > '9') return false;
            revision = revision * 10 + static_cast<unsigned>(x - '0');
        }
        return revision <= 1000000;
    }
};
} // namespace dc_enter_state
