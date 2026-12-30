#pragma once
#include "fdkss/api.h"
#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

// Internal owner-thread coordination between the adapter and the shared runtime.
namespace runtime_control {
fdkss_status tick(fdkss_runtime *, double delta, bool process_self_reloads);
bool changing_mods(const fdkss_runtime *);
std::uint64_t console_target(const fdkss_runtime *, std::string_view name);
std::optional<std::vector<std::filesystem::path>> begin_refresh(fdkss_runtime &);
}
