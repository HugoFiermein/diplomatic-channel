#pragma once
#include "native_identity_probe.h"

namespace dc_identity {
enum : std::uint32_t {
    CallbackReentry = 10, CallbackThread = 11, CallbackException = 12,
    UnknownIdentity = 13, DuplicateIdentity = 14, IdentityCapacity = 15
};

// Numeric observations only; observed generations do not retain or validate engine objects.
// Not connected to the DLL. No TLS, backend, game reads, allocation, I/O, or activation API.
template<std::size_t Events = 400, std::size_t Identities = 400>
class CallbackCollector {
    static_assert(Identities > 0 && Identities <= 400, "bounded identities required");
    struct Entry {
        std::uintptr_t identity = 0;
        std::uintptr_t generation = 0;
        bool alive = false;
    };
    Trace<Events> trace_{};
    std::array<Entry, Identities> identities_{};
    const std::uint32_t owner_thread_;
    std::atomic_flag busy_ = ATOMIC_FLAG_INIT;
    std::uint64_t next_token_ = 0;
    std::uintptr_t next_generation_ = 0;

    class Admission {
        CallbackCollector& owner_;
        bool acquired_ = false;
    public:
        std::uint64_t token = 0;
        Admission(CallbackCollector& owner, std::uint32_t thread) noexcept : owner_(owner) {
            if (!owner_.trace_.enabled()) return;
            if (!thread || thread != owner_.owner_thread_) {
                owner_.trace_.Disable(CallbackThread);
                return;
            }
            if (owner_.busy_.test_and_set(std::memory_order_acquire)) {
                owner_.trace_.Disable(CallbackReentry);
                return;
            }
            acquired_ = true;
            if (owner_.trace_.enabled()) token = ++owner_.next_token_;
        }
        Admission(const Admission&) = delete;
        Admission& operator=(const Admission&) = delete;
        ~Admission() { if (acquired_) owner_.busy_.clear(std::memory_order_release); }
        bool active() const noexcept { return acquired_ && owner_.trace_.enabled(); }
    };

    Entry* Find(std::uintptr_t identity) noexcept {
        for (auto& entry : identities_) if (entry.identity == identity && identity) return &entry;
        return nullptr;
    }
    Entry* Register(std::uintptr_t identity) noexcept {
        if (!identity) { trace_.Disable(UnknownIdentity); return nullptr; }
        auto* entry = Find(identity);
        if (entry && entry->alive) { trace_.Disable(DuplicateIdentity); return nullptr; }
        if (!entry) {
            for (auto& candidate : identities_) {
                if (!candidate.identity) { entry = &candidate; break; }
            }
        }
        if (!entry) { trace_.Disable(IdentityCapacity); return nullptr; }
        *entry = {identity, ++next_generation_, true};
        return entry;
    }
    Entry* Live(std::uintptr_t identity) noexcept {
        auto* entry = Find(identity);
        if (!entry || !entry->alive) { trace_.Disable(UnknownIdentity); return nullptr; }
        return entry;
    }
public:
    explicit CallbackCollector(std::uint32_t owner_thread) noexcept : owner_thread_(owner_thread) {}
    bool Enable() noexcept {
        if (!owner_thread_) { trace_.Disable(CallbackThread); return false; }
        return trace_.Enable();
    }
    void Disable() noexcept { trace_.Disable(); }
    const Trace<Events>& trace() const noexcept { return trace_; }

    template<typename Original>
    void* Factory(std::uint32_t thread, Original&& original,
                  void* a, void* b, void* c, void* d, const void* e) {
        Admission admission(*this, thread);
        if (admission.active()) trace_.RecordEvent(10, thread, admission.token,
                                                  {Identity(a), Identity(b), Identity(c), Identity(d), Identity(e), 0});
        void* result;
        try { result = original(a, b, c, d, e); }
        catch (...) { trace_.Disable(CallbackException); throw; }
        if (admission.active()) {
            if (auto* entry = Register(Identity(result)))
                trace_.RecordEvent(11, thread, admission.token, {Identity(result), entry->generation, 0, 0, 0, 0});
        }
        return result;
    }

    template<typename Original>
    void Dtor(std::uint32_t thread, Original&& original, void* object) {
        Admission admission(*this, thread);
        if (admission.active()) {
            if (auto* entry = Live(Identity(object))) {
                entry->alive = false;
                trace_.RecordEvent(12, thread, admission.token, {Identity(object), entry->generation, 0, 0, 0, 0});
            }
        }
        try { original(object); }
        catch (...) { trace_.Disable(CallbackException); throw; }
    }

    template<typename Original>
    bool Buffer(std::uint32_t thread, Original&& original, void* buffer, void* event) {
        Admission admission(*this, thread);
        if (admission.active()) {
            const auto numeric = Identity(buffer);
            if (numeric < 0x80) trace_.Disable(UnknownIdentity);
            else if (auto* entry = Live(numeric - 0x80))
                trace_.RecordEvent(13, thread, admission.token,
                                   {numeric, Identity(event), entry->identity, entry->generation, 0, 0});
        }
        try { return original(buffer, event); }
        catch (...) { trace_.Disable(CallbackException); throw; }
    }

    template<typename Original>
    void Logger(std::uint32_t thread, Original&& original, void* logger, unsigned flags,
                const void* file, int line, const void* text) {
        Admission admission(*this, thread);
        if (admission.active())
            trace_.RecordEvent(14, thread, admission.token, {Identity(logger), flags, 0, 0, 0, 0});
        try { original(logger, flags, file, line, text); }
        catch (...) { trace_.Disable(CallbackException); throw; }
    }
};
}
