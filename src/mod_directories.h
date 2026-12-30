#pragma once
#include <algorithm>
#include <filesystem>
#include <map>
#include <vector>

namespace mod_directories {
namespace fs = std::filesystem;

// The loader and asset index must agree on a folder's spelling. A case-only
// link is one folder. Two physically distinct case-sensitive names are two mods.
inline auto folded(const fs::path &path) {
    auto key = path.filename().native();
    for (auto &c : key)
        if (c >= 'A' && c <= 'Z') c = static_cast<fs::path::value_type>(c + ('a' - 'A'));
    return key;
}
inline std::vector<fs::path> enabled(const fs::path &root, const fs::path &requested = {}) {
    const auto filter = folded(requested);
    std::map<fs::path::string_type, std::vector<fs::path>> groups;
    for (const auto &entry : fs::directory_iterator(root)) {
        const auto &path = entry.path();
        const auto key = folded(path);
        // Check the name before following links or testing enable markers.
        // A selective reload must not depend on an unrelated folder's health.
        if (!requested.empty() && key != filter) continue;
        if (!entry.is_directory() || !fs::is_regular_file(path / "enabled.txt")) continue;
        auto &group = groups[key];
        const auto same = std::find_if(group.begin(), group.end(),
            [&](const fs::path &prior) { return fs::equivalent(prior, path); });
        if (same == group.end()) group.push_back(path);
        else {
            const bool prior_link = fs::is_symlink(*same), link = fs::is_symlink(path);
            if (prior_link != link ? prior_link : path < *same) *same = path;
        }
    }
    std::vector<fs::path> result;
    for (const auto &entry : groups)
        result.insert(result.end(), entry.second.begin(), entry.second.end());
    std::sort(result.begin(), result.end());
    return result;
}
}
