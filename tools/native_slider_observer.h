#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <mutex>

namespace dc_slider_observer {
enum class Kind { Frame, Create, Begin, End, Destroy, StaleEnd, Duplicate, Overflow, LogLimit };
enum class Role { Lifecycle, Drag, Release };
struct Event {
    Kind kind;
    Role role;
    std::uint64_t generation, frame;
    std::uint32_t thread, frame_thread;
    unsigned live, active;
};
struct Ticket {
    std::size_t slot = 16;
    std::uint64_t generation = 0;
    Role role = Role::Lifecycle;
};

// Pointer values are identities only; no engine object is ever dereferenced here.
class Observer {
public:
    static constexpr std::size_t Capacity = 16;
    static constexpr unsigned LogLimit = 512;
    using Sink = void(*)(const Event&);
    explicit Observer(Sink sink) : sink_(sink) {}

    void Frame(std::uint32_t thread) {
        std::lock_guard<std::mutex> lock(mutex_);
        ++frame_;
        if (frame_thread_ == thread) return;
        frame_thread_ = thread;
        Emit(Kind::Frame, Role::Lifecycle, 0, 0, thread);
    }
    void Created(void* pointer, std::uint32_t thread) {
        if (!pointer) return;
        std::lock_guard<std::mutex> lock(mutex_);
        for (const auto& s : slots_) {
            if (s.pointer == pointer) {
                Emit(Kind::Duplicate, Role::Lifecycle, s.generation, s.active, thread);
                return;
            }
        }
        for (auto& s : slots_) {
            if (s.pointer) continue;
            s = {pointer, ++generation_, 0};
            Emit(Kind::Create, Role::Lifecycle, s.generation, 0, thread);
            return;
        }
        Emit(Kind::Overflow, Role::Lifecycle, 0, 0, thread);
    }
    Ticket Begin(void* pointer, Role role, std::uint32_t thread) {
        if (!pointer) return {};
        std::lock_guard<std::mutex> lock(mutex_);
        for (std::size_t i = 0; i < Capacity; ++i) {
            auto& s = slots_[i];
            if (s.pointer != pointer) continue;
            ++s.active;
            Emit(Kind::Begin, role, s.generation, s.active, thread);
            return {i, s.generation, role};
        }
        return {};
    }
    void End(Ticket ticket, std::uint32_t thread) {
        if (ticket.slot >= Capacity) return;
        std::lock_guard<std::mutex> lock(mutex_);
        auto& s = slots_[ticket.slot];
        if (!s.pointer || s.generation != ticket.generation || !s.active) {
            Emit(Kind::StaleEnd, ticket.role, ticket.generation, 0, thread);
            return;
        }
        --s.active;
        Emit(Kind::End, ticket.role, ticket.generation, s.active, thread);
    }
    void Destroyed(void* pointer, std::uint32_t thread) {
        if (!pointer) return;
        std::lock_guard<std::mutex> lock(mutex_);
        for (auto& s : slots_) {
            if (s.pointer != pointer) continue;
            const auto generation = s.generation;
            const auto active = s.active;
            s = {};
            Emit(Kind::Destroy, Role::Lifecycle, generation, active, thread);
            return;
        }
    }
private:
    struct Slot { void* pointer = nullptr; std::uint64_t generation = 0; unsigned active = 0; };
    std::mutex mutex_;
    std::array<Slot, Capacity> slots_{};
    Sink sink_;
    std::uint64_t generation_ = 0, frame_ = 0;
    std::uint32_t frame_thread_ = 0;
    unsigned logged_ = 0;

    void Emit(Kind kind, Role role, std::uint64_t generation, unsigned active, std::uint32_t thread) {
        if (!sink_ || logged_ > LogLimit) return;
        unsigned live = 0;
        for (const auto& s : slots_) if (s.pointer) ++live;
        if (logged_ == LogLimit) kind = Kind::LogLimit;
        ++logged_;
        sink_({kind, role, generation, frame_, thread, frame_thread_, live, active});
    }
};
}
