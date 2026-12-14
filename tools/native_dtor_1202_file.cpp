#include <windows.h>
#include <bcrypt.h>
#include "native_dtor_1202.h"
#include <fstream>
#include <iostream>
#include <iterator>
#include <string>
#include <vector>
#include <cstring>
#include <stdexcept>
#include <cctype>

#pragma comment(lib, "bcrypt.lib")

static std::string Hash(const std::vector<unsigned char>& bytes) {
    BCRYPT_ALG_HANDLE algorithm = nullptr;
    if (BCryptOpenAlgorithmProvider(&algorithm, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0)
        throw std::runtime_error("hash provider failed");
    unsigned char digest[32]{};
    const auto status = BCryptHash(algorithm, nullptr, 0, const_cast<PUCHAR>(bytes.data()),
                                   static_cast<ULONG>(bytes.size()), digest, sizeof(digest));
    BCryptCloseAlgorithmProvider(algorithm, 0);
    if (status < 0) throw std::runtime_error("hash failed");
    const char hex[] = "0123456789abcdef";
    std::string result;
    for (const auto byte : digest) { result += hex[byte >> 4]; result += hex[byte & 15]; }
    return result;
}

template<typename T>
static T At(const std::vector<unsigned char>& bytes, std::size_t offset) {
    if (offset > bytes.size() || sizeof(T) > bytes.size() - offset) throw std::runtime_error("truncated image");
    T result;
    std::memcpy(&result, bytes.data() + offset, sizeof(result));
    return result;
}

static std::array<std::uint8_t, 5> Entry(const std::vector<unsigned char>& bytes) {
    const auto dos = At<IMAGE_DOS_HEADER>(bytes, 0);
    if (dos.e_magic != IMAGE_DOS_SIGNATURE || dos.e_lfanew < 0) throw std::runtime_error("DOS header");
    const auto nt = At<IMAGE_NT_HEADERS64>(bytes, static_cast<std::size_t>(dos.e_lfanew));
    if (nt.Signature != IMAGE_NT_SIGNATURE || nt.FileHeader.Machine != IMAGE_FILE_MACHINE_AMD64 ||
        nt.OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC || nt.FileHeader.NumberOfSections > 96 ||
        nt.FileHeader.SizeOfOptionalHeader != sizeof(IMAGE_OPTIONAL_HEADER64)) throw std::runtime_error("PE header");
    const auto table = static_cast<std::size_t>(dos.e_lfanew) + sizeof(IMAGE_NT_HEADERS64);
    std::array<std::uint8_t, 5> result{};
    unsigned matches = 0;
    for (unsigned i = 0; i < nt.FileHeader.NumberOfSections; ++i) {
        const auto section = At<IMAGE_SECTION_HEADER>(bytes, table + i * sizeof(IMAGE_SECTION_HEADER));
        const std::uint64_t start = section.VirtualAddress;
        const std::uint64_t end = start + section.SizeOfRawData;
        if (start <= dc_dtor_1202::EntryRva && dc_dtor_1202::EntryRva + 5 <= end) {
            if (!(section.Characteristics & IMAGE_SCN_MEM_EXECUTE) ||
                section.Characteristics & IMAGE_SCN_MEM_DISCARDABLE) throw std::runtime_error("entry section");
            const auto offset = std::uint64_t(section.PointerToRawData) + dc_dtor_1202::EntryRva - start;
            if (offset > bytes.size() || 5 > bytes.size() - offset) throw std::runtime_error("entry bounds");
            std::memcpy(result.data(), bytes.data() + static_cast<std::size_t>(offset), 5);
            ++matches;
        }
    }
    if (matches != 1) throw std::runtime_error("ambiguous entry");
    return result;
}

static std::uint64_t Address(const char* text) {
    const std::string value(text);
    if (value.empty()) throw std::runtime_error("address");
    const bool hex = value.size() > 2 && value[0] == '0' && (value[1] == 'x' || value[1] == 'X');
    for (std::size_t i = hex ? 2u : 0u; i < value.size(); ++i) {
        const auto c = static_cast<unsigned char>(value[i]);
        if (hex ? !std::isxdigit(c) : !std::isdigit(c)) throw std::runtime_error("address");
    }
    std::size_t end = 0;
    const auto result = std::stoull(value, &end, hex ? 16 : 10);
    if (end != value.size()) throw std::runtime_error("address suffix");
    return result;
}

template<std::size_t N>
static std::string Hex(const std::array<std::uint8_t, N>& bytes) {
    const char digits[] = "0123456789abcdef";
    std::string result;
    for (const auto byte : bytes) { result += digits[byte >> 4]; result += digits[byte & 15]; }
    return result;
}

int main(int argc, char** argv) {
    try {
        if (argc != 5) throw std::runtime_error("usage: image module_base callback trampoline");
        const auto base = Address(argv[2]);
        const auto callback = Address(argv[3]);
        const auto trampoline = Address(argv[4]);
        std::ifstream file(argv[1], std::ios::binary | std::ios::ate);
        if (!file) throw std::runtime_error("image unavailable");
        const auto size = file.tellg();
        if (size <= 0 || size > 512 * 1024 * 1024) throw std::runtime_error("image size");
        file.seekg(0);
        std::vector<unsigned char> bytes(static_cast<std::size_t>(size));
        if (!file.read(reinterpret_cast<char*>(bytes.data()), static_cast<std::streamsize>(bytes.size())))
            throw std::runtime_error("image read");
        const auto digest = Hash(bytes);
        if (digest != dc_dtor_1202::ImageSha256) throw std::runtime_error("image identity mismatch");
        const auto measured = Entry(bytes);
        dc_dtor_1202::Plan plan;
        const auto error = dc_dtor_1202::Build(digest, base, measured, callback, trampoline, plan);
        if (error != dc_dtor_1202::Error::None) throw std::runtime_error("builder rejected addresses/bytes");
        std::cout << "{\"image_sha256\":\"" << digest << "\",\"entry\":" << plan.entry_address
                  << ",\"continuation\":" << plan.continuation << ",\"trampoline_address\":" << plan.trampoline_address
                  << ",\"patch_hex\":\"" << Hex(plan.patch) << "\",\"trampoline_hex\":\"" << Hex(plan.trampoline)
                  << "\",\"runtime_allowed\":false,\"addresses_measured_from_process\":false}\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
