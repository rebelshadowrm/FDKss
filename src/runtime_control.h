#pragma once
#include "fdkss/api.h"
#include <cstdint>
#include <filesystem>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <vector>

// Internal owner-thread coordination between the adapter and the shared runtime.
namespace runtime_control {
fdkss_status tick(fdkss_runtime *, double delta, bool process_self_reloads);
bool changing_mods(const fdkss_runtime *);
std::uint64_t console_target(const fdkss_runtime *, std::string_view name);
// Once discovery succeeds, withdraw the disabled closure from the adapter
// before the first stop or replacement callback can open a file.
using BeforeRetire = void (*)(const std::set<std::string> &);
std::optional<std::vector<std::filesystem::path>> refresh(fdkss_runtime &, BeforeRetire = nullptr);
bool loaded(const fdkss_runtime *, std::string_view name);
std::vector<std::string> loaded_names(const fdkss_runtime *);
}
