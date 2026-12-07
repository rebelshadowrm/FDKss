#pragma once
#include "fdkss/api.h"
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <span>
#include <string>
#include <string_view>

namespace script_program {
inline constexpr std::size_t authored_max_bytes = 1024 * 1024;
inline constexpr std::uint32_t authored_max_functions = 256;

struct Header { char magic[4]; std::uint32_t functions, count, variables, inputs, outputs; };
struct Function {
    std::uint32_t code; std::uint8_t inputs, flags0, flags1, outputs;
    std::uint32_t output_args, input_args, structs, struct_data, checksum, name;
    bool operator==(const Function &) const = default;
};
static_assert(sizeof(Header) == 24 && sizeof(Function) == 32);

inline bool authored_header(std::span<const unsigned char> source, Header &header) {
    if (source.size() < sizeof(Header) || source.size() > authored_max_bytes) return false;
    std::memcpy(&header, source.data(), sizeof(header));
    return !std::memcmp(header.magic, "#scp", 4) && header.functions >= sizeof(Header) &&
        header.functions <= source.size() && header.count && header.count <= authored_max_functions &&
        header.count <= (source.size() - header.functions) / sizeof(Function) &&
        !header.inputs && !header.outputs && header.variables <= source.size();
}

inline std::uint32_t checksum(std::string_view value) {
    std::uint32_t crc = 0xffffffff;
    for (const unsigned char ch : value) {
        crc ^= ch;
        for (unsigned bit = 0; bit < 8; ++bit) crc = (crc >> 1) ^ (0xedb88320 & (0u - (crc & 1)));
    }
    return crc;
}

template<class Read>
bool function(const Header &header, std::size_t size, std::uint32_t index, Read read,
              Function &record, std::string &name) {
    const auto offset = header.functions + std::size_t(index) * sizeof(Function);
    if (index >= header.count || offset > size || sizeof(Function) > size - offset ||
        !read(offset, &record, sizeof(record)) || record.code >= size || (record.name >> 30) != 3) return false;
    const auto name_offset = record.name & 0x3fffffff;
    if (name_offset >= size || record.input_args > size || record.output_args > size ||
        record.inputs > (size - record.input_args) / 4 || record.outputs > (size - record.output_args) / 4) return false;
    char text[256]{};
    const auto length = std::min(sizeof(text), size - name_offset);
    if (!read(name_offset, text, length) || !std::memchr(text, 0, length)) return false;
    name = text;
    return checksum(name) == record.checksum;
}

inline int FDKSS_CALL authored_declarations(void *, const fdkss_value *args, std::size_t count,
        fdkss_result_fn emit, void *sink, char *error, std::size_t capacity) {
    const auto fail = [&](const char *message) {
        std::snprintf(error, capacity, "%s", message);
        return 1;
    };
    if (!args || !emit || (count != 2 && count != 3) || args[1].type != FDKSS_INTEGER ||
        args[1].integer < 0 || args[1].integer > authored_max_functions ||
        (count == 3 && (args[2].type != FDKSS_INTEGER || args[2].integer < 1 || args[2].integer > 16)))
        return fail("expected compiled bytes, a function index or offset and a page size of 1..16");
    Header header{};
    if (args[0].type != FDKSS_STRING || !args[0].string ||
        !authored_header({reinterpret_cast<const unsigned char *>(args[0].string), args[0].string_size}, header))
        return fail("invalid authored program header");
    const std::string_view source(args[0].string, args[0].string_size);
    const auto read = [&](std::size_t offset, void *out, std::size_t bytes) {
        if (offset > source.size() || bytes > source.size() - offset) return false;
        std::memcpy(out, source.data() + offset, bytes);
        return true;
    };
    const auto put_integer = [&](std::uint32_t number) {
        fdkss_value value{};
        value.type = FDKSS_INTEGER;
        value.integer = number;
        return emit(sink, &value);
    };
    const auto put_string = [&](std::string_view text) {
        fdkss_value value{};
        value.type = FDKSS_STRING;
        value.string = text.data();
        value.string_size = text.size();
        return emit(sink, &value);
    };
    struct Declaration { Function record{}; std::string name; };
    const auto first = static_cast<std::uint32_t>(args[1].integer);
    const auto copy = [&](std::uint32_t index, Declaration &decl) {
        return function(header, source.size(), index, read, decl.record, decl.name) &&
            decl.record.outputs <= decl.record.inputs;
    };
    if (count == 2) {
        if (first >= header.count) { fdkss_value missing{}; return emit(sink, &missing); }
        Declaration decl;
        if (!copy(first, decl)) return fail("invalid compiled parameter declaration");
        const auto &record = decl.record;
        const std::string inputs(source.substr(record.input_args, record.inputs * 4));
        const std::string defaults(source.substr(record.output_args, record.outputs * 4));
        return put_string(decl.name) || put_string(inputs) || put_string(defaults);
    }
    std::array<Declaration, 16> rows{};
    const auto end = std::min(header.count, first + static_cast<std::uint32_t>(args[2].integer));
    for (auto i = first; i < end; ++i)
        if (!copy(i, rows[i - first])) return fail("invalid compiled function declaration");
    if (put_integer(header.count)) return 1;
    for (auto i = first; i < end; ++i) {
        const auto &decl = rows[i - first];
        if (put_string(decl.name) || put_integer(decl.record.inputs) || put_integer(decl.record.outputs)) return 1;
    }
    return 0;
}
}
