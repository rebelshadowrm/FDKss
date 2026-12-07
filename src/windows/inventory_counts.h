#pragma once

#include "sky_savedata.h"
#include <algorithm>
#include <cstring>
#include <span>
#include <vector>

namespace inventory_counts {
using sky_savedata::select;
using sky_savedata::profiles;
constexpr std::size_t limit = 64;
constexpr unsigned item_count = 5000, wide_begin = 310, wide_end = 317;
enum class Acquisition : std::uint32_t { unavailable, clear, set };
struct Snapshot {
    bool available = false;
    std::array<std::uint32_t, limit> values{};
    std::array<Acquisition, limit> acquisition{};
    bool operator==(const Snapshot &) const = default;
};

inline bool valid_ids(std::span<const unsigned> ids) {
    if (ids.empty() || ids.size() > limit) return false;
    for (std::size_t i = 0; i < ids.size(); ++i) {
        if (ids[i] >= item_count || std::find(ids.begin(), ids.begin() + i, ids[i]) != ids.begin() + i) return false;
    }
    return true;
}

template<class Read>
bool copy_fields(std::uintptr_t base, const sky_savedata::Profile &profile,
                 std::span<const unsigned> ids, Snapshot &out, Read read, bool with_acquisition=false) {
    out = {};
    if (!valid_ids(ids)) return false;
    return sky_savedata::stable_copy(base, profile, out, read, [&](auto manager, auto &fetch, Snapshot &copy) {
        for (std::size_t i = 0; i < ids.size(); ++i) {
            const unsigned id = ids[i];
            if (id >= wide_begin && id <= wide_end) {
                if (!fetch(manager, profile.special + 4*(id-wide_begin), &copy.values[i], sizeof(std::uint32_t)) ||
                    copy.values[i] > 0x1fffffff) return false;
            } else {
                std::uint16_t ordinary = 0;
                const auto offset=profile.items+4*id;
                if (with_acquisition && id && id!=wide_end+1) {
                    std::array<std::uint8_t,3> entry{};
                    if (!fetch(manager,offset,entry.data(),entry.size())) return false;
                    std::memcpy(&ordinary,entry.data(),sizeof(ordinary));
                    copy.acquisition[i]=(entry[2]&1) ? Acquisition::set : Acquisition::clear;
                } else if (!fetch(manager,offset,&ordinary,sizeof(ordinary))) return false;
                copy.values[i] = ordinary;
            }
        }
        copy.available = true;
        return true;
    });
}

struct Stock {
    bool available = false;
    std::vector<std::array<std::uint32_t,2>> items;
    bool operator==(const Stock &) const = default;
};

template<class Read>
bool copy_stock(std::uintptr_t base, const sky_savedata::Profile &profile, Stock &out, Read read) {
    return sky_savedata::stable_copy(base, profile, out, read, [&](auto manager, auto &fetch, Stock &copy) {
        std::vector<std::uint32_t> ordinary(item_count);
        std::array<std::uint32_t,wide_end-wide_begin+1> wide{};
        // The final ordinary count ends halfway through its four-byte slot.
        if (!fetch(manager, profile.items, ordinary.data(), ordinary.size()*4-2) ||
            !fetch(manager, profile.special, wide.data(), sizeof(wide))) return false;
        for (unsigned id = 0; id < item_count; ++id) {
            const auto count = id >= wide_begin && id <= wide_end ? wide[id-wide_begin] : ordinary[id] & 0xffffu;
            if (count > 0x1fffffff) return false;
            if (count) copy.items.push_back({id,count});
        }
        copy.available = true;
        return true;
    });
}
}
