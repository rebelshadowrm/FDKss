#pragma once
#include <cstdint>
#include <filesystem>
#include <set>
#include <string>
#include <string_view>
#include <vector>
namespace content_overlay {
// Verified FileStream::Open ABI, including its fifth, stack-passed argument.
using Open = int (__fastcall *)(void *, const char *, std::uint32_t, std::uint32_t, std::uint16_t);
struct Request { std::string path; std::uint32_t mode, flags; bool redirected; int result; };
struct Status { bool enabled; std::size_t files; std::uint64_t opens, redirects, dropped; };
bool start(void *target, const std::filesystem::path &mods);
using LayerEnabled = bool (*)(const char *mod_name, void *context);
struct Exclusions {
    std::uint64_t instance = 0, revision = 0;
    std::vector<std::string> keys;
};
using LayerExclusions = bool (*)(const char *mod_name, const Exclusions &prior, Exclusions &next, void *context);
std::vector<std::string> parse_exclusions(std::string_view bytes);
bool refresh(const std::filesystem::path &mods, LayerEnabled = nullptr, void *context = nullptr,
             LayerExclusions = nullptr, const std::vector<std::filesystem::path> *approved = nullptr,
             LayerEnabled loaded = nullptr);
// Finish cold indexing with committed owners. Report any omitted invalid
// layer while retaining healthy layers. Suspension follows the first update.
bool refresh_after_start(const std::filesystem::path &mods, LayerEnabled loaded, void *context);
// Owner-thread calls. Worker opens retain their selection until the original returns.
void retire_layers(const std::set<std::string> &owners);
void select_layers(LayerEnabled, void *context, LayerExclusions = nullptr);
bool provider(std::string_view logical_path, std::string &name);
bool stop();
Status status();
std::vector<Request> drain(std::size_t limit = 16);
std::string error();
std::string describe(bool requests);
}
