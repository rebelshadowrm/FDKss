#pragma once

#include "sky_savedata.h"

namespace quartz_slots {
struct Layout {
    const char *sha256;
    unsigned records, stride, slots;
    std::array<application_state::Pin, 3> bodies;
};

inline constexpr Layout layouts[] = {
    {"4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf", 0x1022f8, 0x298, 6, {{
        {0x3a29e0,369,"ebdcb07db3cf804dc489aed3181a4322cce640c1133e92e65fa30a4d76a09829"},
        {0x3a2e50,254,"a8106d45bf4859413232fb386f643adcce7b03c9dff8f804f1f664cfae9eead6"},
        {0x35d530,238,"c4dabf223955047e49d7d95dfb42981e3411e8211b1b13116ee31d485133994f"}}}},
    {"d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf", 0x1142f8, 0x2a0, 7, {{
        {0x487a70,369,"0b41355f5731044c04e05728f1a0a854646ecb7c0e59c0026b945377c4b5b5f3"},
        {0x487f20,254,"6cd57877421581a2264260d09f16124e42e7e8f1f2ce8f49297ff2162ffd8ea1"},
        {0x43d3a0,238,"ef12fc196a2fabf07da3601fb281cf483540a363f50723d7372559078a0dfe15"}}}},
};

inline const Layout *select(const char *sha) {
    for (const auto &layout : layouts)
        if (sha && std::strcmp(sha, layout.sha256) == 0) return &layout;
    return nullptr;
}

struct Snapshot {
    bool manager_present = false;
    unsigned record = 100;
    std::array<std::uint32_t, 14> words{};
    bool operator==(const Snapshot &) const = default;
};

struct CharacterKeys {
    bool manager_present = false;
    std::array<std::uint32_t, 100> ids{};
    bool operator==(const CharacterKeys &) const = default;
};

template<class Read>
bool copy_character_keys(std::uintptr_t base, const sky_savedata::Profile &profile, const Layout &layout,
                         CharacterKeys &out, Read read) {
    out = {};
    if (std::strcmp(layout.sha256, profile.sha256) != 0) return false;
    return sky_savedata::stable_copy(base, profile, out, read, [&](auto manager, auto &fetch, CharacterKeys &copy) {
        copy.manager_present = true;
        for (std::size_t i = 0; i < copy.ids.size(); ++i) {
            if (!fetch(manager, layout.records + i*layout.stride, &copy.ids[i], sizeof(copy.ids[i]))) return false;
        }
        return true;
    });
}

template<class Read>
bool copy_fields(std::uintptr_t base, const sky_savedata::Profile &profile, const Layout &layout,
                 unsigned character, Snapshot &out, Read read) {
    out = {};
    if (character >= 65535 || std::strcmp(layout.sha256, profile.sha256) != 0) return false;
    return sky_savedata::stable_copy(base, profile, out, read, [&](auto manager, auto &fetch, Snapshot &copy) {
        copy.manager_present = true;
        // Only inspect direct character-ID matches. The original resolver
        // also has a table-based fallback for IDs absent from this array.
        for (unsigned i = 0; i < 100; ++i) {
            const auto offset = layout.records + i*layout.stride;
            std::uint32_t id = 0;
            if (!fetch(manager, offset, &id, sizeof(id))) return false;
            if (id != character) continue;
            if (copy.record != 100 ||
                !fetch(manager, offset + 0x22c, copy.words.data(), 2*layout.slots*sizeof(std::uint32_t))) return false;
            copy.record = i;
        }
        return true;
    });
}
}
