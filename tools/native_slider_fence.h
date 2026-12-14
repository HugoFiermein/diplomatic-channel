#pragma once
#include "native_slider_candidate.h"

namespace dc_slider_fence {
using dc_slider_candidate::FactoryTicket;
using dc_slider_candidate::Snapshot;
using dc_slider_candidate::State;
using dc_slider_candidate::Unit;
struct Ticket { std::uint64_t generation = 0, serial = 0, epoch = 0; };

// One exact named control; pointers are identities, never engine memory access.
// The adapter must serialize each call, but must not hold a lock through original.
class Fence {
public:
    static constexpr std::size_t DepthLimit = 16;
    explicit Fence(std::uint64_t limit = (std::numeric_limits<std::uint64_t>::max)()) : limit_(limit) {}

    FactoryTicket FactoryBegin() {
        std::lock_guard<std::mutex> lock(mutex_);
        return {epoch_, !poisoned_};
    }
    Ticket Constructing(FactoryTicket factory, void* identity, int initial, std::uint32_t thread) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (poisoned_) return {};
        if (!factory.valid || factory.epoch != epoch_ || !identity || identity_ || !thread ||
            initial < 0 || initial > 100) { Poison(); return {}; }
        if (!Advance(generation_) || !Advance(sequence_)) return {};
        identity_ = identity;
        thread_ = thread;
        initial_ = initial;
        constructing_ = true;
        construction_ = {generation_, sequence_, epoch_};
        Unknown();
        return construction_;
    }
    void Created(Ticket ticket, void* result, std::uint32_t thread) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (poisoned_) return;
        if (!constructing_ || !Same(ticket, construction_) || ticket.epoch != epoch_ ||
            result != identity_ || !OnThread(thread) || depth_) { Poison(); return; }
        constructing_ = false;
        Ready(initial_);
    }
    Ticket Begin(void* identity, std::uint32_t thread) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (poisoned_ || !identity || identity != identity_) return {};
        if (!OnThread(thread) || constructing_ || depth_ == DepthLimit ||
            (depth_ && !frames_[depth_ - 1].sampled)) { Poison(); return {}; }
        if (!Advance(sequence_)) return {};
        const Ticket ticket{generation_, sequence_, epoch_};
        frames_[depth_++] = {ticket, false};
        Unknown();
        return ticket;
    }
    void Sample(Ticket ticket, std::int64_t copied_output, std::uint32_t thread) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (poisoned_) return;
        if (!OnThread(thread) || !Top(ticket) || frames_[depth_ - 1].sampled ||
            copied_output < 0 || copied_output > 100 * Unit || copied_output % Unit) {
            Poison(); return;
        }
        latest_ = static_cast<int>(copied_output / Unit);
        frames_[depth_ - 1].sampled = true;
    }
    void End(Ticket ticket, std::uint32_t thread) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (poisoned_) return;
        if (!OnThread(thread) || !Top(ticket) || !frames_[depth_ - 1].sampled) { Poison(); return; }
        --depth_;
        // Common stores before callbacks; it never restores its older sample afterwards.
        if (!depth_ && latest_ >= 0) Ready(latest_);
    }
    bool Preview(void* identity, std::uint32_t thread) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (poisoned_ || !identity || identity != identity_) return false;
        if (!OnThread(thread) || constructing_) { Poison(); return false; }
        if (!Advance(sequence_)) return false;
        latest_ = -1;
        Unknown();
        return true;
    }
    void RangeChanging(void* identity) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (identity && identity == identity_) Poison();
    }
    void Destroyed(void* identity) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (poisoned_ || !Advance(epoch_)) return;
        if (!identity || identity != identity_) return;
        if (constructing_ || depth_) { Poison(); return; }
        if (!Advance(sequence_)) return;
        identity_ = nullptr;
        thread_ = 0;
        snapshot_ = {State::Destroyed, 0, sequence_, -1};
    }
    Snapshot Read() {
        std::lock_guard<std::mutex> lock(mutex_);
        return snapshot_;
    }
    Snapshot ReadForEvent(std::uint32_t thread) {
        std::lock_guard<std::mutex> lock(mutex_);
        return OnThread(thread) ? snapshot_ : Snapshot{};
    }
    void Invalidate() {
        std::lock_guard<std::mutex> lock(mutex_);
        Poison();
    }
private:
    struct Frame { Ticket ticket{}; bool sampled = false; };
    std::mutex mutex_;
    std::array<Frame, DepthLimit> frames_{};
    std::size_t depth_ = 0;
    void* identity_ = nullptr;
    std::uint32_t thread_ = 0;
    std::uint64_t epoch_ = 0, generation_ = 0, sequence_ = 0;
    const std::uint64_t limit_;
    bool poisoned_ = false, constructing_ = false;
    int initial_ = -1, latest_ = -1;
    Ticket construction_{};
    Snapshot snapshot_{};

    static bool Same(Ticket a, Ticket b) {
        return a.generation && a.generation == b.generation && a.serial == b.serial && a.epoch == b.epoch;
    }
    bool Top(Ticket ticket) const {
        return depth_ && ticket.epoch == epoch_ && Same(ticket, frames_[depth_ - 1].ticket);
    }
    bool OnThread(std::uint32_t thread) const { return thread && thread == thread_; }
    bool Advance(std::uint64_t& counter) {
        if (counter >= limit_) { Poison(); return false; }
        ++counter;
        return true;
    }
    void Poison() {
        poisoned_ = true;
        snapshot_ = {State::Invalid, 0, sequence_, -1};
    }
    void Unknown() { snapshot_ = {State::Unknown, generation_, sequence_, -1}; }
    void Ready(int value) {
        if (Advance(sequence_)) snapshot_ = {State::Ready, generation_, sequence_, value};
    }
};
} // namespace dc_slider_fence
