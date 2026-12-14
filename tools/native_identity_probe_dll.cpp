#include <windows.h>
#include <cstdint>

// Version occupies the high word; runtime activation bit 0 is permanently clear.
extern "C" __declspec(dllexport) std::uint32_t dc_identity_probe_build_info() noexcept {
    return 0x00010000u;
}

BOOL WINAPI DllMain(HINSTANCE, DWORD, LPVOID) {
    return TRUE;
}
