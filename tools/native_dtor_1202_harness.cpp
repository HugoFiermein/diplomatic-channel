#include "native_dtor_1202.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>

static void check(bool value, const char* message) {
    if (!value) { std::fprintf(stderr, "%s\n", message); std::exit(1); }
}

int main(int argc, char** argv) {
    using namespace dc_dtor_1202;
    check(argc == 2, "case required");
    constexpr std::uint64_t base = 0x140000000ULL;
    constexpr std::uint64_t entry = base + EntryRva;
    constexpr std::uint64_t trampoline = 0x180000000ULL;
    const std::array<std::uint8_t, 5> original = {0x48, 0x89, 0x5C, 0x24, 0x08};
    Plan plan{};
    if (std::strcmp(argv[1], "success") == 0) {
        check(Build(ImageSha256, base, original, entry + 0x1000, trampoline, plan) == Error::None, "valid build rejected");
        check(plan.entry_address == entry && plan.continuation == entry + 5 &&
              plan.trampoline_address == trampoline, "wrong addresses");
        const std::array<std::uint8_t, 5> patch = {0xE9, 0xFB, 0x0F, 0, 0};
        check(plan.patch == patch, "rel32 patch wrong");
        check(std::memcmp(plan.trampoline.data(), original.data(), 5) == 0, "displaced instruction not preserved");
        const std::uint8_t prefix[] = {0xFF, 0x25, 0, 0, 0, 0};
        check(std::memcmp(plan.trampoline.data() + 5, prefix, 6) == 0, "return jump clobbers registers");
        std::uint64_t destination = 0;
        for (unsigned i = 0; i < 8; ++i) destination |= std::uint64_t(plan.trampoline[11 + i]) << (8 * i);
        check(destination == entry + 5, "absolute continuation wrong");
        check(!plan.installation_proven && !plan.runtime_allowed, "byte builder granted runtime");
    } else if (std::strcmp(argv[1], "identity") == 0) {
        auto changed = original; changed[4] ^= 1;
        check(Build("wrong", base, original, entry + 0x1000, trampoline, plan) == Error::ImageIdentity, "wrong image admitted");
        check(Build(ImageSha256, base, changed, entry + 0x1000, trampoline, plan) == Error::EntryBytes, "wrong bytes admitted");
    } else if (std::strcmp(argv[1], "rel32") == 0) {
        check(Build(ImageSha256, base, original, entry + 5 + 0x7FFFFFFFULL, trampoline, plan) == Error::None,
              "positive rel32 endpoint rejected");
        check(plan.patch[1] == 0xFF && plan.patch[4] == 0x7F, "positive endpoint encoding wrong");
        check(Build(ImageSha256, base, original, entry + 5 - 0x80000000ULL, trampoline, plan) == Error::None,
              "negative rel32 endpoint rejected");
        check(plan.patch[1] == 0 && plan.patch[4] == 0x80, "negative endpoint encoding wrong");
        check(Build(ImageSha256, base, original, entry + 5 + 0x80000000ULL, trampoline, plan) == Error::BranchRange,
              "positive overflow admitted");
        check(Build(ImageSha256, base, original, entry + 5 - 0x80000001ULL, trampoline, plan) == Error::BranchRange,
              "negative overflow admitted");
    } else if (std::strcmp(argv[1], "geometry") == 0) {
        check(Build(ImageSha256, 0, original, entry + 0x1000, trampoline, plan) == Error::Address, "zero base admitted");
        check(Build(ImageSha256, std::numeric_limits<std::uint64_t>::max(), original, entry + 0x1000, trampoline, plan) == Error::Address,
              "overflowing module admitted");
        check(Build(ImageSha256, base, original, entry + 0x1000, entry + 4, plan) == Error::Overlap, "overlapping trampoline admitted");
        check(Build(ImageSha256, base, original, trampoline + 1, trampoline, plan) == Error::Overlap, "callback inside trampoline admitted");
        check(Build(ImageSha256, base, original, entry + 1, trampoline, plan) == Error::Overlap, "callback inside patch admitted");
        check(Build(ImageSha256, base, original, entry + 5, trampoline, plan) == Error::Overlap, "callback equals continuation admitted");
        check(Build(ImageSha256, base, original, entry + 0x1000, entry + 5, plan) == Error::Overlap,
              "trampoline overwrites continuation admitted");
    } else if (std::strcmp(argv[1], "atomic-output") == 0) {
        check(Build(ImageSha256, base, original, entry + 0x1000, trampoline, plan) == Error::None, "setup failed");
        const auto before = plan;
        check(Build(ImageSha256, base, original, 0, trampoline, plan) == Error::Address, "invalid callback admitted");
        check(plan.patch == before.patch && plan.trampoline == before.trampoline && plan.continuation == before.continuation &&
              plan.entry_address == before.entry_address && plan.trampoline_address == before.trampoline_address,
              "rejection changed caller plan");
    } else check(false, "unknown case");
}
