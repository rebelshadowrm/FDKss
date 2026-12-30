#pragma once

#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <map>
#include <set>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
#include <vector>
#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace mod_requirements {
using Names = std::vector<std::string>;
constexpr std::size_t max_bytes = 16384;

inline bool identifier(std::string_view name) {
    return !name.empty() && std::all_of(name.begin(), name.end(), [](unsigned char c) {
        return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
               (c >= '0' && c <= '9') || c == '-' || c == '_';
    });
}

struct Rule {
    Names providers;
    std::string error;
};
using Rules = std::map<std::string, Rule, std::less<>>;

inline Rule parse(std::string_view bytes) {
    if (bytes.size() > max_bytes) return {{}, "fdkss.requires exceeds 16384 bytes"};
    if (bytes.starts_with("\xef\xbb\xbf")) bytes.remove_prefix(3);
    Names names;
    std::size_t number = 0;
    while (!bytes.empty()) {
        ++number;
        const auto bad = [number](const char *message) {
            return Rule{{}, "fdkss.requires line " + std::to_string(number) + ": " + message};
        };
        const auto end = bytes.find('\n');
        auto line = bytes.substr(0, end);
        bytes = end == bytes.npos ? std::string_view{} : bytes.substr(end + 1);
        if (end != std::string_view::npos && line.ends_with('\r')) line.remove_suffix(1);
        for (const unsigned char c : line)
            if (c != '\t' && (c < 32 || c > 126)) return bad("expected ASCII text");
        const auto first = line.find_first_not_of(" \t");
        if (first == line.npos || line[first] == '#') continue;
        line = line.substr(first, line.find_last_not_of(" \t") - first + 1);
        if (line.size() > 255 || !identifier(line)) return bad("expected one exact mod folder name");
        if (names.size() == 128) return bad("at most 128 providers allowed");
        if (std::find(names.begin(), names.end(), line) != names.end()) return bad("duplicate provider");
        names.emplace_back(line);
    }
    return {std::move(names), {}};
}

inline Rule read(const std::filesystem::path &directory) {
    namespace fs = std::filesystem;
    const auto file = directory / "fdkss.requires";
    std::error_code error;
    const auto status = fs::symlink_status(file, error);
    if (status.type() == fs::file_type::not_found &&
        (!error || error == std::errc::no_such_file_or_directory)) return {};
    if (error || !fs::is_regular_file(status)) return {{}, "fdkss.requires must be a readable regular file"};
    // A stream short read can signal EOF even when a byte-range lock
    // prevented the read. Compare the actual count with the opened file.
    std::string bytes(max_bytes + 1, '\0');
#if defined(_WIN32)
    const auto handle = CreateFileW(file.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        nullptr, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
    if (handle == INVALID_HANDLE_VALUE) return {{}, "could not open fdkss.requires"};
    BY_HANDLE_FILE_INFORMATION info{};
    DWORD count = 0;
    const bool regular = GetFileType(handle) == FILE_TYPE_DISK && GetFileInformationByHandle(handle, &info) &&
        !(info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT));
    const bool oversized = info.nFileSizeHigh || info.nFileSizeLow > max_bytes;
    const bool complete = regular && !oversized &&
        ReadFile(handle, bytes.data(), static_cast<DWORD>(bytes.size()), &count, nullptr) && count == info.nFileSizeLow;
    CloseHandle(handle);
#else
    const auto handle = ::open(file.c_str(), O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (handle < 0) return {{}, "could not open fdkss.requires"};
    struct stat info{};
    const bool regular = ::fstat(handle, &info) == 0 && S_ISREG(info.st_mode) && info.st_size >= 0;
    const bool oversized = regular && static_cast<std::uintmax_t>(info.st_size) > max_bytes;
    const auto count = regular && !oversized ? ::read(handle, bytes.data(), bytes.size()) : -1;
    const bool complete = count >= 0 && count == info.st_size;
    ::close(handle);
#endif
    if (oversized) return {{}, "fdkss.requires exceeds 16384 bytes"};
    if (!complete) return {{}, "could not read complete fdkss.requires"};
    bytes.resize(static_cast<std::size_t>(count));
    return parse(bytes);
}

inline bool initial_layer(const std::filesystem::path &directory) {
    const auto rule = read(directory);
    return rule.error.empty() && rule.providers.empty();
}

struct Plan {
    Names ordered;
    std::map<std::string, std::string, std::less<>> refused;
};

// Sort the complete set before startup. A broken declaration blocks just its
// dependents. Distinguish that propagation from a cycle in the remaining set.
inline Plan resolve(const Rules &rules) {
    Plan result;
    std::map<std::string, Names> clients;
    std::map<std::string, std::size_t> missing;
    std::set<std::string> ready;
    Names invalid;
    for (const auto &[name, rule] : rules) {
        std::string reason = rule.error;
        for (const auto &provider : rule.providers) {
            if (!rules.contains(provider) && reason.empty()) reason = "missing or disabled required mod " + provider;
            clients[provider].push_back(name);
        }
        if (!reason.empty()) {
            result.refused.emplace(name, std::move(reason));
            invalid.push_back(name);
        } else if (rule.providers.empty()) ready.insert(name);
        else missing.emplace(name, rule.providers.size());
    }
    // The work list can grow. Avoid keeping references into it or recursing
    // through a long user-authored chain.
    for (std::size_t i = 0; i < invalid.size(); ++i) {
        const auto blocked = invalid[i];
        for (const auto &name : clients[blocked]) {
            if (!missing.erase(name)) continue;
            result.refused.emplace(name, "required mod " + blocked + " is unavailable");
            invalid.push_back(name);
        }
    }
    while (!ready.empty()) {
        auto next = ready.extract(ready.begin());
        auto &name = result.ordered.emplace_back(std::move(next.value()));
        for (const auto &client : clients[name]) {
            const auto found = missing.find(client);
            if (found == missing.end() || --found->second != 0) continue;
            ready.insert(client);
            missing.erase(found);
        }
    }
    // Every residual vertex has at least one residual provider. Reporting an
    // actual blocked edge also identifies useful context for downstream mods.
    for (const auto &row : missing) {
        const auto &name = row.first;
        const auto &deps = rules.at(name).providers;
        const auto edge = std::find_if(deps.begin(), deps.end(), [&](const auto &p) { return missing.contains(p); });
        result.refused.emplace(name, "dependency cycle blocks required mod " + *edge);
    }
    return result;
}
} // namespace mod_requirements
