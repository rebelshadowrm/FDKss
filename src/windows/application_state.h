#pragma once
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>

// A copied state-manager word in static CApp storage. No heap object is borrowed.
// Each profile has independent original-code evidence; other builds stay refused.
namespace application_state {
struct Pin { unsigned rva, size; const char *sha256; };
enum class Layout { deque, indexed_tracked };
struct Profile {
    const char *sha256;
    unsigned root, storage, table, count, state;
    std::array<Pin, 4> bodies;
    Layout layout = Layout::deque;
    unsigned state_slots = 12;
    unsigned stack_positions = 4;
};
inline constexpr Profile profiles[] = {
    {"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",
     0xc0fdb8, 0xc0ffb0, 0xa5a590, 0xc10420, 0xc10428, {{
        {0x1ce0e0, 720, "2d0f0f81b3baa7860e8316af488c83b39a476a024b3c8dab1c575eff5246a721"},
        {0x1d2b80, 202, "800ad46e4c288f7586e3b7097966a268fb34a3884bf0c8a851cb92e207605090"},
        {0x1e1920, 127, "4e22f71f57cbd4eaf3aa31cac1679eb52a4a3c05a89f8dfd770160f25b58d31b"},
        {0x1d2ce0, 400, "8d5bb88e2d299e25562493c69485dfb1e011036458dca0b8037eafcbfa75a47b"}}}},
    {"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",
     0xd2a280, 0xd2a4f0, 0xb3ebf0, 0xd2a960, 0xd2a968, {{
        {0x224b30, 740, "f652323efda2141be2a038a65342c5d031e96b7f7dfa6fdd010127b769b3c8d2"},
        {0x229010, 202, "014ad909e860a5ae0639f348b329280e669bd2e5953f0289585eab541e8e0841"},
        {0x22a820, 127, "7b513a3df4259883f0de1fd9a7932e005f9007206df282de5fa9a73b40a331b8"},
        {0x229190, 410, "f013067ab5dde2b36c07713dc95ee7500008f78a7ebe8f53bf86d91238a874dd"}}}},
    {"089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a",
     0x90d6b0, 0x90d5b0, 0x7b9c30, 0x90d728, 0x90d73c, {{
        {0x31770, 866, "a82b067bb279431b8bf6dc6e09ccad2c3478c184cd0f566bec4f7af1a8fc4074"},
        {0x31d50, 7015, "14da916a6e067590980768eb101debc5adf8f022a3e1d9b35ceb54b98d539fea"},
        {0x36030, 735, "4e0b190c9c68c7f7e6f456d99ecb7b5f84812110434597d4846deea76ef7eb4b"},
        {0x338c0, 1019, "4ccf8b2dc3b74731cec4dc65970dd79e7eb0f2fe819af831f33093838e773822"}}}, Layout::indexed_tracked, 8},
    {"2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27",
     0xa7e630, 0xa7e530, 0x909450, 0xa7e698, 0xa7e6ac, {{
        {0x2fc60, 828, "b819247d0ca8b2356092573485b4808293b5638a5ff8a03fc37ce4f4c54bc135"},
        {0x30240, 7902, "5a4e4c43f91fbaf76d75a8bd4d4aae26641fe629c7b05e5e9db67207dd6a6936"},
        {0x33f90, 725, "e678c74821ae51fcca625cc454852d9d065596a7c95378b8d6d2bf9e3c455415"},
        {0x32150, 943, "4379f02be72b9d3e9a8dd22706acf89db755faf8e306e57ed68fe61c20ce9c5d"}}}, Layout::indexed_tracked, 6},
    {"3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610",
     0xb6a340, 0xb6a1f0, 0xa08d18, 0xb6a438, 0xb6a44c, {{
        {0x3daa0, 1995, "c9fc4056959136cea1e1b75a704711cff7ccc11e9047cc7413978b3179c1e93b"},
        {0x43470, 786, "730a7a8b2cc45ecb23c0484ef31509824958675c5fb99a60d1830d31d6efbf42"},
        {0x41c20, 979, "02f71c267d412e6ae9f91f08942f8d5bebeb5d90b312c388bbeac8a743965076"},
        {0x43340, 299, "915aa98a9ac638559c57b861cd5dac11d59e01ed6c7bb82117392d6775868438"}}}, Layout::indexed_tracked, 6, 16},
    {"d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b",
     0xd612b0, 0xd5fc60, 0xb18eb8, 0xd5fe18, 0xd5fe34, {{
        {0x65900, 987, "1da50e4470bfe76162b1b725b085d986566cf55289d1ebbe691d7a19fa3b4f06"},
        {0x6b6c0, 323, "1ee4f95685362767b892fbba68cede55660bc3df77f4ed378818b6d9428ce401"},
        {0x67c90, 6853, "4793a8f8fefc4e9811956f9658285d9ddc95ab112dc484adbb3e9ee5286308c9"},
        {0x66a20, 944, "8dd4a818eb8e5068ea8a5e3d8ed2b8ac57758371dff22dc6c6ec9367164e5c4a"}}}, Layout::indexed_tracked, 6}
};
inline const Profile *select(const char *sha256) {
    for (const auto &candidate : profiles) if (std::strcmp(sha256, candidate.sha256) == 0) return &candidate;
    return nullptr;
}
inline bool read(std::uintptr_t at, void *out, std::size_t size) {
    SIZE_T copied = 0;
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void *>(at), out, size, &copied) && copied == size;
}
inline bool body(std::uintptr_t base, unsigned rva, unsigned size, const char *expected) {
    std::array<unsigned char, 8192> bytes{};
    if (size > bytes.size() || !read(base + rva, bytes.data(), size)) return false;
    BCRYPT_ALG_HANDLE algorithm = nullptr; BCRYPT_HASH_HANDLE hash = nullptr;
    unsigned char digest[32]{};
    bool ok = BCryptOpenAlgorithmProvider(&algorithm, BCRYPT_SHA256_ALGORITHM, nullptr, 0) >= 0;
    if (ok) ok = BCryptCreateHash(algorithm, &hash, nullptr, 0, nullptr, 0, 0) >= 0;
    if (ok) ok = BCryptHashData(hash, bytes.data(), size, 0) >= 0;
    if (ok) ok = BCryptFinishHash(hash, digest, sizeof(digest), 0) >= 0;
    if (hash) BCryptDestroyHash(hash);
    if (algorithm) BCryptCloseAlgorithmProvider(algorithm, 0);
    char text[65]{};
    for (unsigned i = 0; i != 32; ++i) std::snprintf(text + 2*i, 3, "%02x", digest[i]);
    return ok && std::strcmp(text, expected) == 0;
}
inline bool context(std::uintptr_t base, DWORD owner, const Profile &profile) {
    if (!base || !owner || owner != GetCurrentThreadId()) return false;
    // Full unmodified entry families; do not call the native dispatchers.
    for (const auto &pin : profile.bodies) if (!body(base, pin.rva, pin.size, pin.sha256)) return false;
    std::uintptr_t root = 0, table = 0;
    return read(base + profile.root, &root, sizeof(root)) && root == base + profile.storage &&
        read(base + profile.storage, &table, sizeof(table)) && table == base + profile.table;
}
inline bool copy(std::uintptr_t base, DWORD owner, const Profile &profile, std::int32_t &id, bool &available) {
    available = false;
    if (!context(base, owner, profile)) return false;
    std::uint64_t count = 0, after = 0;
    const auto count_size = profile.layout == Layout::indexed_tracked ? sizeof(std::uint32_t) : sizeof(count);
    if (
        !read(base + profile.count, &count, count_size) ||
        !read(base + profile.state, &id, sizeof(id)) ||
        !read(base + profile.count, &after, count_size) || count != after) return false;
    // Indexed profiles track a native state word; stack index zero is valid.
    // Do not infer deque emptiness or active gameplay from this representation.
    if (profile.layout == Layout::indexed_tracked) {
        if (count >= profile.stack_positions) return false;
        if (id == -1) return true;
        if (id < 0 || static_cast<unsigned>(id) >= profile.state_slots) return false;
        available = true;
        return true;
    }
    // Empty stack may leave a historical word. Never present it as current state.
    if (!count || id == -1) return true;
    if (id < 0 || static_cast<unsigned>(id) >= profile.state_slots) return false;
    available = true;
    return true;
}
}
