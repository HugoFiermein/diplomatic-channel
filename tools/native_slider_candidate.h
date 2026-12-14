#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <mutex>

namespace dc_slider_candidate {
constexpr std::int64_t Unit = 100000;
enum class State { Unavailable, Unknown, Ready, Ambiguous, Destroyed, Invalid };
struct Snapshot {
    // Ready denotes a copied normalizer sample, not proof of the caller's current commit.
    State state = State::Unavailable;
    std::uint64_t generation = 0, sequence = 0;
    int value = -1;
};
struct FactoryTicket { std::uint64_t epoch = 0; bool valid = false; };
struct UpdateTicket { std::uint64_t generation = 0, sequence = 0; };

// Proposed policy only; the engine still performs its original clamp/grid normalization.
inline std::int64_t SoftSnap(std::int64_t candidate) {
    for (const auto anchor : {0LL, 2500000LL, 5000000LL, 7500000LL, 10000000LL}) {
        if (candidate >= anchor - 75000 && candidate <= anchor + 75000) return anchor;
    }
    return candidate;
}

// Identity metadata only. No lookup dereferences an engine object or holds it alive.
class Core {
public:
    static constexpr std::size_t Capacity = 16;
    explicit Core(std::uint64_t limit = (std::numeric_limits<std::uint64_t>::max)()) : limit_(limit) {}

    FactoryTicket FactoryBegin() {
        std::lock_guard<std::mutex> lock(mutex_);
        return {epoch_, !poisoned_};
    }
    void Created(FactoryTicket ticket, void* pointer) {
        if (!pointer) return;
        std::lock_guard<std::mutex> lock(mutex_);
        if (poisoned_) return;
        // A rejected creation loses registry completeness; never infer unique afterwards.
        if (!ticket.valid || ticket.epoch != epoch_ || Find(pointer)) { Poison(); return; }
        for (auto& slot : slots_) {
            if (slot.pointer) continue;
            if (!Advance(generation_) || !Advance(sequence_)) return;
            slot = {pointer, generation_};
            Refresh();
            return;
        }
        Poison();
    }
    void Destroyed(void* pointer) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (poisoned_ || !Advance(epoch_)) return;
        if (auto* slot = Find(pointer)) {
            if (!Advance(sequence_)) return;
            *slot = {};
            Refresh();
        }
    }
    UpdateTicket Begin(void* pointer) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (poisoned_ || Live() != 1) return {};
        const auto* slot = Find(pointer);
        if (!slot) return {};
        // Even a newer result may be overwritten by the outer engine caller later.
        if (pending_.generation) { Poison(); return {}; }
        if (!Advance(sequence_)) return {};
        snapshot_ = {State::Unknown, slot->generation, sequence_, -1};
        pending_ = {slot->generation, sequence_};
        return pending_;
    }
    void Publish(UpdateTicket ticket, std::int64_t copied_output) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (poisoned_ || !ticket.generation || pending_.generation != ticket.generation ||
            pending_.sequence != ticket.sequence) return;
        pending_ = {};
        if (snapshot_.state != State::Unknown || snapshot_.generation != ticket.generation ||
            snapshot_.sequence != ticket.sequence) return;
        if (!Advance(sequence_)) return;
        const bool valid = copied_output >= 0 && copied_output <= 100 * Unit && copied_output % Unit == 0;
        snapshot_ = {valid ? State::Ready : State::Invalid, ticket.generation, sequence_,
                     valid ? static_cast<int>(copied_output / Unit) : -1};
    }
    Snapshot Read() {
        std::lock_guard<std::mutex> lock(mutex_);
        return snapshot_;
    }
private:
    struct Slot { void* pointer = nullptr; std::uint64_t generation = 0; };
    std::mutex mutex_;
    std::array<Slot, Capacity> slots_{};
    Snapshot snapshot_{};
    UpdateTicket pending_{};
    std::uint64_t epoch_ = 0, generation_ = 0, sequence_ = 0;
    const std::uint64_t limit_;
    bool poisoned_ = false;

    bool Advance(std::uint64_t& counter) {
        if (counter >= limit_) { Poison(); return false; }
        ++counter;
        return true;
    }
    void Poison() {
        poisoned_ = true;
        snapshot_ = {State::Invalid, 0, sequence_, -1};
    }
    Slot* Find(void* pointer) {
        if (!pointer) return nullptr;
        for (auto& slot : slots_) if (slot.pointer == pointer) return &slot;
        return nullptr;
    }
    std::size_t Live() const {
        std::size_t count = 0;
        for (const auto& slot : slots_) if (slot.pointer) ++count;
        return count;
    }
    void Refresh() {
        const auto count = Live();
        if (count == 1) {
            for (const auto& slot : slots_) {
                if (slot.pointer) { snapshot_ = {State::Unknown, slot.generation, sequence_, -1}; return; }
            }
        }
        snapshot_ = {count ? State::Ambiguous : State::Destroyed, 0, sequence_, -1};
    }
};

// Model adapter, not an installed hook. Caller must prove all pointer lifetimes and
// exact identity/callsite/range gates. No metadata lock spans the original call.
template<class Original>
std::int64_t* Normalize(Core& core, void* identity, void* range, std::int64_t* output,
                        const std::int64_t* candidate, Original original) {
    const auto ticket = core.Begin(identity);
    if (!ticket.generation) return original(range, output, candidate);
    if (!candidate) {
        auto* result = original(range, output, candidate);
        core.Publish(ticket, -1);
        return result;
    }
    const auto local = SoftSnap(*candidate);
    auto* result = original(range, output, &local);
    const auto copied = output && result == output ? *output : -1;
    core.Publish(ticket, copied);
    return result;
}
} // namespace dc_slider_candidate
