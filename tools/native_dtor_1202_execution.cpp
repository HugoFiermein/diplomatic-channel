#include <windows.h>
#include "native_dtor_1202.h"
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>

int main() {
    auto* page = static_cast<unsigned char*>(VirtualAlloc(nullptr, 4096, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
    if (!page) return 1;
    const auto fail = [&](const char* message) { std::fprintf(stderr, "%s\n", message); VirtualFree(page, 0, MEM_RELEASE); return 1; };
    auto* entry = page + 64;
    auto* trampoline = page + 128;
    auto* callback = page + 256;
    const auto entry_address = reinterpret_cast<std::uint64_t>(entry);
    if (entry_address <= dc_dtor_1202::EntryRva) return fail("allocation too low");
    dc_dtor_1202::Plan plan;
    if (dc_dtor_1202::Build(dc_dtor_1202::ImageSha256, entry_address - dc_dtor_1202::EntryRva,
                          dc_dtor_1202::EntryBytes, reinterpret_cast<std::uint64_t>(callback),
                          reinterpret_cast<std::uint64_t>(trampoline), plan) != dc_dtor_1202::Error::None)
        return fail("build rejected owned addresses");
    std::memcpy(entry, plan.patch.data(), plan.patch.size());
    // Owned continuation returns the original argument. No game code is executed.
    const unsigned char continuation[] = {0x48, 0x8B, 0xC1, 0xC3};
    std::memcpy(entry + 5, continuation, sizeof(continuation));
    std::memcpy(trampoline, plan.trampoline.data(), plan.trampoline.size());
    const unsigned char jump[] = {0xFF, 0x25, 0, 0, 0, 0};
    std::memcpy(callback, jump, sizeof(jump));
    const auto target = reinterpret_cast<std::uint64_t>(trampoline);
    std::memcpy(callback + sizeof(jump), &target, sizeof(target));
    DWORD previous = 0;
    if (!VirtualProtect(page, 4096, PAGE_EXECUTE_READ, &previous)) return fail("RX protection failed");
    if (!FlushInstructionCache(GetCurrentProcess(), page, 4096)) return fail("cache flush failed");
    using Function = std::uint64_t (*)(std::uint64_t);
    const auto direct = reinterpret_cast<Function>(trampoline);
    const auto hooked = reinterpret_cast<Function>(entry);
    const std::array<std::uint64_t, 4> values = {0, 1, 0x0123456789ABCDEFULL, 0xFFFFFFFFFFFFFFFFULL};
    for (const auto value : values) {
        if (direct(value) != value) return fail("direct trampoline changed return");
        if (hooked(value) != value) return fail("entry/callback/trampoline changed return");
    }
    if (!VirtualFree(page, 0, MEM_RELEASE)) return 1;
    std::puts("owned-native-chain PASS calls=8 game_code=false");
    return 0;
}
