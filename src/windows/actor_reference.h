#pragma once

#include "fdkss/api.h"
#include "lifetimes.h"
#include <array>
#include <charconv>
#include <cstdio>
#include <cstring>
#include <string>
#include <string_view>
#include <unordered_set>

namespace actor_reference {
struct Result {
    const char *state; // Null for a malformed reference.
    std::uintptr_t address = 0;
};

inline std::string issue(std::uint64_t scene_epoch,actor_lifetimes::Stamp stamp,
                         std::uintptr_t address,std::uintptr_t table) {
    char token[144]{};
    std::snprintf(token,sizeof(token),"@%llu:%llu:%llu:%llx:%llx",
        static_cast<unsigned long long>(scene_epoch),static_cast<unsigned long long>(stamp.epoch),
        static_cast<unsigned long long>(stamp.generation),static_cast<unsigned long long>(address),
        static_cast<unsigned long long>(table));
    return token;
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
    if (!actor_lifetimes::valid(address,stamp)) return {"expired"};
    if (!supported) return {"unavailable"};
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
