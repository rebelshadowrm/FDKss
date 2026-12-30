#pragma once

#include "fdkss/api.h"
#include "lifetimes.h"
#include <array>
#include <charconv>
#include <cstdio>
#include <cstring>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_set>
#include <vector>

namespace actor_reference {
struct Result {
    const char *state; // Null for a malformed reference.
    std::uintptr_t address = 0;
    int refuse(char *error, std::size_t capacity) const {
        if (error && capacity)
            std::snprintf(error, capacity, "scene actor reference %s", state ? state : "malformed");
        return 1;
    }
};

inline std::string issue(std::uint64_t scene_epoch,actor_lifetimes::Stamp stamp,
                         std::uintptr_t address,std::uintptr_t table) {
    // Three decimal uint64s, two hexadecimal pointers and five separators.
    // Keep the existing token representation while formatting a whole page.
    char token[3 * 20 + 2 * 16 + 5];
    char *next = token;
    const auto append = [&](char prefix, std::uint64_t field, int radix) {
        *next++ = prefix;
        next = std::to_chars(next, token + sizeof(token), field, radix).ptr;
    };
    append('@', scene_epoch, 10);
    append(':', stamp.epoch, 10);
    append(':', stamp.generation, 10);
    append(':', address, 16);
    append(':', table, 16);
    return std::string(token, next);
}

template<class Pointer>
std::string issue_from_collection(std::uint64_t scene_epoch, actor_lifetimes::CollectionStamp collection,
                                  std::uintptr_t address, Pointer pointer) {
    const auto stamp = collection.observe(address);
    if (!stamp) return {};
    const auto table = pointer(address);
    if (!table || !collection.current()) return {};
    return issue(scene_epoch, *stamp, address, table);
}

// The runtime permits a null string pointer only for an empty string.
inline std::optional<std::string_view> page_filter(const fdkss_value *args, std::size_t count, fdkss_result_fn emit) {
    if (!args || !emit || count != 3 || args[0].type != FDKSS_INTEGER || args[0].integer < 0 ||
        args[0].integer > 16384 || args[1].type != FDKSS_INTEGER || args[1].integer < 1 ||
        args[1].integer > 63 || args[2].type != FDKSS_STRING || (!args[2].string && args[2].string_size))
        return std::nullopt;
    return std::string_view(args[2].string ? args[2].string : "", args[2].string_size);
}

// Buffer the whole page. A change during filtering or issuance must refuse
// even the cursor, including for an empty or entirely filtered page.
template<class Matches, class Pointer>
int page(std::span<const std::uintptr_t> actors, std::uint64_t scene_epoch,
         actor_lifetimes::CollectionStamp collection, std::size_t index, std::size_t limit,
         Matches matches, Pointer pointer, fdkss_result_fn emit, void *sink, char *error, std::size_t capacity) {
    const auto refuse_page = [&] {
        if (error && capacity) std::snprintf(error, capacity, "Scene Actor collection changed during enumeration");
        return 1;
    };
    std::vector<std::string> tokens;
    tokens.reserve(limit);
    for (; index < actors.size() && tokens.size() < limit; ++index) {
        if (!collection.current()) return refuse_page();
        const auto address = actors[index];
        if (!address || !matches(address)) continue;
        tokens.push_back(issue_from_collection(scene_epoch, collection, address, pointer));
        if (tokens.back().empty()) return refuse_page();
    }
    if (!collection.current()) return refuse_page();
    fdkss_value value{};
    value.type = FDKSS_INTEGER;
    value.integer = index < actors.size() ? static_cast<std::int64_t>(index) : -1;
    if (emit(sink, &value)) return 1;
    for (const auto &token : tokens) {
        value.type = FDKSS_STRING; value.string = token.data(); value.string_size = token.size();
        if (emit(sink, &value)) return 1;
    }
    return 0;
}

template<class Collection, class Pointer, class KnownType>
Result inspect(std::string_view token, std::uint64_t scene_epoch,
               const std::unordered_set<std::uintptr_t> &members, Collection collection,
               Pointer pointer, KnownType known_type) {
    if (!token.starts_with('@')) return {};
    token.remove_prefix(1);
    std::array<std::uint64_t,5> fields{};
    for (size_t i = 0; i < fields.size(); ++i) {
        const auto separator = token.find(':');
        if ((separator == token.npos) != (i == fields.size()-1)) return {};
        const auto word = token.substr(0,separator);
        const auto parsed = std::from_chars(word.data(),word.data()+word.size(),fields[i],i<3 ? 10 : 16);
        if (parsed.ec != std::errc{} || parsed.ptr != word.data()+word.size()) return {};
        if (separator != token.npos) token.remove_prefix(separator+1);
    }
    const auto address = static_cast<std::uintptr_t>(fields[3]);
    if (!address || !fields[4]) return {};
    const actor_lifetimes::Stamp stamp{fields[1],fields[2]};
    if (fields[0] != scene_epoch || !actor_lifetimes::valid(address,stamp)) return {"expired"};
    const bool available = collection();
    // The Scene copy and table read can overlap retirement on an engine worker.
    if (!actor_lifetimes::valid(address,stamp)) return {"expired"};
    if (!available) return {"unavailable"};
    if (!members.contains(address)) return {"not_member"};
    const auto table = pointer(address);
    if (!actor_lifetimes::valid(address,stamp)) return {"expired"};
    if (!table) return {"unavailable"};
    if (table != fields[4]) return {"type_changed"};
    const bool supported = known_type(address);
    // A notification for another address can invalidate the cached
    // membership check while leaving this receiver's own stamp intact.
    const bool consistent = collection();
    if (!actor_lifetimes::valid(address,stamp)) return {"expired"};
    if (!supported || !consistent) return {"unavailable"};
    return {"current",address};
}

template<class Inspect>
int status(bool owner, Inspect inspect_token, const fdkss_value *args, size_t count,
           fdkss_result_fn emit, void *sink, char *error, size_t capacity) {
    if (owner && count == 1 && args && args[0].type == FDKSS_STRING && args[0].string && emit) {
        const auto result = inspect_token({args[0].string,args[0].string_size});
        if (result.state) {
            fdkss_value value{};
            value.type = FDKSS_STRING;
            value.string = result.state;
            value.string_size = std::strlen(result.state);
            return emit(sink,&value);
        }
    }
    std::snprintf(error,capacity,"expected a guarded Scene Actor reference on the owning update thread");
    return 1;
}
}
