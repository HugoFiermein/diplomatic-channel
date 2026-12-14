#pragma once
#include <array>
#include <cstdint>
#include <limits>
#include <string_view>

namespace dc_dtor_1202 {
inline constexpr std::string_view ImageSha256 = "7c0be4eabf7dff4b9f0196850587325668f383180ae27a6d50623ce307683ecf";
inline constexpr std::uint64_t EntryRva = 0x237B5E0;
inline constexpr std::array<std::uint8_t, 5> EntryBytes = {0x48, 0x89, 0x5C, 0x24, 0x08};

enum class Error { None, ImageIdentity, EntryBytes, Address, Overlap, BranchRange };

// Byte plan only. Caller must measure image identity/bytes, allocate executable
// storage and establish installation/ABI/EH guarantees separately. No Win32 calls.
struct Plan {
    std::uint64_t entry_address = 0;
    std::uint64_t continuation = 0;
    std::uint64_t trampoline_address = 0;
    std::array<std::uint8_t, 5> patch{};
    std::array<std::uint8_t, 19> trampoline{};
    bool installation_proven = false;
    bool runtime_allowed = false;
};

inline bool Overlaps(std::uint64_t a, std::uint64_t size_a,
                     std::uint64_t b, std::uint64_t size_b) noexcept {
    return a < b + size_b && b < a + size_a;
}

// Caller owns the full callback/trampoline allocation spans and must establish
// their disjointness from the whole original function and all live storage.
// Always check Error::None: failure deliberately preserves any previous Plan.
inline Error Build(std::string_view measured_image_sha256, std::uint64_t module_base,
                   const std::array<std::uint8_t, 5>& observed_bytes,
                   std::uint64_t callback, std::uint64_t trampoline_address, Plan& output) noexcept {
    if (measured_image_sha256 != ImageSha256) return Error::ImageIdentity;
    if (observed_bytes != EntryBytes) return Error::EntryBytes;
    constexpr auto max = (std::numeric_limits<std::uint64_t>::max)();
    if (!module_base || module_base > max - EntryRva - 5 || !callback || callback == max ||
        !trampoline_address || trampoline_address > max - 19) return Error::Address;
    const auto entry = module_base + EntryRva;
    const auto next = entry + 5;
    if (Overlaps(entry, 5, trampoline_address, 19) ||
        Overlaps(next, 1, trampoline_address, 19) || callback == next ||
        Overlaps(entry, 5, callback, 1) || Overlaps(trampoline_address, 19, callback, 1)) return Error::Overlap;
    std::uint32_t relative;
    if (callback >= next) {
        const auto distance = callback - next;
        if (distance > 0x7FFFFFFFULL) return Error::BranchRange;
        relative = static_cast<std::uint32_t>(distance);
    } else {
        const auto distance = next - callback;
        if (distance > 0x80000000ULL) return Error::BranchRange;
        relative = 0u - static_cast<std::uint32_t>(distance);
    }
    Plan plan;
    plan.entry_address = entry;
    plan.continuation = next;
    plan.trampoline_address = trampoline_address;
    plan.patch[0] = 0xE9;
    for (unsigned i = 0; i < 4; ++i) plan.patch[i + 1] = static_cast<std::uint8_t>(relative >> (8 * i));
    for (unsigned i = 0; i < EntryBytes.size(); ++i) plan.trampoline[i] = EntryBytes[i];
    // mov [rsp+8],rbx; jmp qword ptr [rip+0]; dq original+5.
    // No call, stack adjustment or register clobber. Original EH equivalence
    // for an exception in the relocated instruction remains unproven.
    plan.trampoline[5] = 0xFF;
    plan.trampoline[6] = 0x25;
    for (unsigned i = 0; i < 8; ++i) plan.trampoline[11 + i] = static_cast<std::uint8_t>(next >> (8 * i));
    output = plan;
    return Error::None;
}
} // namespace dc_dtor_1202
