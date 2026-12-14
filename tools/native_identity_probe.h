#pragma once
#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>

namespace dc_identity {
enum : std::uint32_t { Stopped = 1, Overflow = 2 };
struct Record {
    std::uint64_t sequence = 0;
    std::uint64_t token = 0;
    std::uint32_t kind = 0;
    std::uint32_t thread = 0;
    std::array<std::uintptr_t, 6> values{};
};

template<std::size_t Capacity = 400>
class Trace {
    static_assert(Capacity > 0 && Capacity <= 400, "bounded trace required");
    static_assert(std::atomic<std::size_t>::is_always_lock_free, "lock-free reservation required");
    static_assert(std::atomic<std::uint32_t>::is_always_lock_free, "lock-free state required");
    static_assert(std::atomic<bool>::is_always_lock_free, "lock-free publication required");
    struct Slot {
        Record record{};
        std::atomic<bool> committed{false};
    };
    std::array<Slot, Capacity> slots_{};
    std::atomic<std::uint32_t> state_{0};
    std::atomic<std::uint32_t> reason_{0};
    std::atomic<std::size_t> reserved_{0};
    std::atomic<std::size_t> committed_{0};
    std::atomic<std::size_t> dropped_{0};
public:
    bool Enable() noexcept {
        std::uint32_t expected = 0;
        return state_.compare_exchange_strong(expected, 1);
    }
    void Disable(std::uint32_t reason = Stopped) noexcept {
        std::uint32_t expected = 0;
        reason_.compare_exchange_strong(expected, reason ? reason : Stopped);
        state_.store(2);
    }
    bool enabled() const noexcept { return state_.load() == 1; }
    std::uint32_t reason() const noexcept { return reason_.load(); }
    std::size_t count() const noexcept { return committed_.load(); }
    std::size_t dropped() const noexcept { return dropped_.load(); }

    // Disable does not wait for producers already admitted; their slots may still commit.
    bool RecordEvent(std::uint32_t kind, std::uint32_t thread, std::uint64_t token,
                     const std::array<std::uintptr_t, 6>& values) noexcept {
        if (!enabled()) return false;
        const auto index = reserved_.fetch_add(1);
        if (index >= Capacity) {
            dropped_.fetch_add(1);
            Disable(Overflow);
            return false;
        }
        auto& slot = slots_[index];
        slot.record = {static_cast<std::uint64_t>(index + 1), token, kind, thread, values};
        slot.committed.store(true, std::memory_order_release);
        committed_.fetch_add(1);
        return true;
    }
    // count is not a contiguous prefix while producers are running; each slot needs its own commit check.
    bool TryRead(std::size_t index, Record& output) const noexcept {
        if (index >= Capacity || !slots_[index].committed.load(std::memory_order_acquire)) return false;
        output = slots_[index].record;
        return true;
    }
};

inline std::uintptr_t Identity(const void* pointer) noexcept {
    return reinterpret_cast<std::uintptr_t>(pointer);
}

// Synthetic forwarding models, not detour callbacks or engine lifetime guards.
template<std::size_t N, typename Original>
void* Factory(Trace<N>& trace, std::uint32_t thread, std::uint64_t token, Original&& original,
              void* a, void* b, void* c, void* d, const void* e) {
    trace.RecordEvent(10, thread, token, {Identity(a), Identity(b), Identity(c), Identity(d), Identity(e), 0});
    void* result = original(a, b, c, d, e);
    trace.RecordEvent(11, thread, token, {Identity(result), 0, 0, 0, 0, 0});
    return result;
}

template<std::size_t N, typename Original>
void Dtor(Trace<N>& trace, std::uint32_t thread, std::uint64_t token, Original&& original, void* object) {
    trace.RecordEvent(12, thread, token, {Identity(object), 0, 0, 0, 0, 0});
    original(object);
}

template<std::size_t N, typename Original>
bool Buffer(Trace<N>& trace, std::uint32_t thread, std::uint64_t token, Original&& original,
            void* buffer, void* event) {
    trace.RecordEvent(13, thread, token, {Identity(buffer), Identity(event), 0, 0, 0, 0});
    return original(buffer, event);
}

template<std::size_t N, typename Original>
void Logger(Trace<N>& trace, std::uint32_t thread, std::uint64_t token, Original&& original,
            void* logger, unsigned flags, const void* file, int line, const void* text) {
    trace.RecordEvent(14, thread, token, {Identity(logger), flags, 0, 0, 0, 0});
    original(logger, flags, file, line, text);
}

enum class InstallState : std::uint32_t {
    New, Validating, Creating, Prepared, EnableAttempted,
    EnabledSynthetic, StoppedNoResources, RetainedIncomplete
};

// Fake-backend policy only. No addresses, MinHook calls, or runtime activation path.
class InstallationModel {
    std::atomic<InstallState> state_{InstallState::New};
    std::atomic<bool> retained_{false};
    std::atomic<bool> attempted_{false};
    std::atomic<unsigned> collection_{0};

    void Retain() noexcept {
        DisableCollection();
        state_.store(InstallState::RetainedIncomplete);
    }
    template<typename Backend>
    void CleanupBeforeEnable(Backend& backend) noexcept {
        DisableCollection();
        try {
            if (backend.cleanup_pre_enable()) {
                retained_.store(false);
                state_.store(InstallState::StoppedNoResources);
                return;
            }
        } catch (...) {}
        Retain();
    }
public:
    InstallState state() const noexcept { return state_.load(); }
    bool resources_retained() const noexcept { return retained_.load(); }
    bool enable_attempted() const noexcept { return attempted_.load(); }
    bool collection_enabled() const noexcept { return collection_.load() == 1; }
    static constexpr bool runtime_allowed() noexcept { return false; }
    void DisableCollection() noexcept { collection_.store(2); }

    template<typename Backend>
    bool Start(Backend& backend) noexcept {
        auto expected = InstallState::New;
        if (!state_.compare_exchange_strong(expected, InstallState::Validating)) return false;
        try {
            if (!backend.validate()) {
                DisableCollection();
                state_.store(InstallState::StoppedNoResources);
                return false;
            }
        } catch (...) {
            DisableCollection();
            state_.store(InstallState::StoppedNoResources);
            return false;
        }
        state_.store(InstallState::Creating);
        try {
            for (std::size_t id = 0; id < 4; ++id) {
                retained_.store(true);
                if (!backend.create(id)) {
                    CleanupBeforeEnable(backend);
                    return false;
                }
            }
        } catch (...) {
            CleanupBeforeEnable(backend);
            return false;
        }
        state_.store(InstallState::Prepared);
        attempted_.store(true);
        state_.store(InstallState::EnableAttempted);
        try {
            if (!backend.enable()) {
                Retain();
                return false;
            }
        } catch (...) {
            Retain();
            return false;
        }
        unsigned disabled = 0;
        collection_.compare_exchange_strong(disabled, 1);
        state_.store(InstallState::EnabledSynthetic);
        return true;
    }
};
}
