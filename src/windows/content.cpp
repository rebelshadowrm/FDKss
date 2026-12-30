#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <MinHook.h>
#include "content.h"
#include "../mod_directories.h"
#include "../mod_requirements.h"
#include <algorithm>
#include <array>
#include <atomic>
#include <cstring>
#include <memory>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <unordered_map>
#include <utility>

namespace content_overlay {
namespace {
struct Asset { std::size_t layer; std::string destination; };
struct Index {
    std::vector<std::string> layers;
    std::vector<std::filesystem::path> deferred_roots;
    std::unordered_map<std::string, std::vector<Asset>> paths;
};
struct Selection {
    std::shared_ptr<const Index> index;
    std::vector<bool> active;
    std::vector<Exclusions> exclusions;
    std::size_t count = 0;

    const Asset *winner(const std::string &key, const std::vector<Asset> &candidates) const {
        for (auto it = candidates.rbegin(); it != candidates.rend(); ++it) {
            const auto &keys = exclusions[it->layer].keys;
            if (active[it->layer] && !std::binary_search(keys.begin(), keys.end(), key)) return &*it;
        }
        return nullptr;
    }
    const Asset *find(const std::string &key) const {
        const auto entry = index->paths.find(key);
        return entry == index->paths.end() ? nullptr : winner(key, entry->second);
    }
};
std::atomic<std::shared_ptr<const Selection>> files;
void publish(std::shared_ptr<Selection> selection) {
    selection->count = std::count_if(selection->index->paths.begin(), selection->index->paths.end(),
        [&](const auto &entry) { return selection->winner(entry.first, entry.second) != nullptr; });
    files.store(std::move(selection), std::memory_order_release);
}
std::atomic<bool> enabled{false};
std::atomic<std::uint64_t> opens{0}, redirects{0};
Open original = nullptr;
void *target = nullptr;
bool attempted = false;
std::array<unsigned char, 5> installed_patch{};
std::mutex diagnostics;
std::string last_error;
struct Trace { std::array<char, 512> path{}; std::uint32_t mode, flags; bool redirected; int result; };
std::array<Trace, 512> traces{};
std::size_t trace_count = 0;
std::uint64_t dropped = 0;
thread_local bool reentrant = false;

std::optional<std::string> normalize(std::string_view path) {
    if (path.empty() || path.size() >= 512) return {};
    std::string result;
    for (const unsigned char ch : path) {
        if (ch < 32 || ch >= 127 || ch == ':') return {};
        result += ch == '\\' ? '/' : ch >= 'A' && ch <= 'Z' ? static_cast<char>(ch + 32) : static_cast<char>(ch);
    }
    if (result.front() == '/' || result.back() == '/') return {};
    std::size_t begin = 0;
    while (begin < result.size()) {
        const auto end = result.find('/', begin);
        const auto part = result.substr(begin, end == result.npos ? end : end - begin);
        if (part.empty() || part == "." || part == "..") return {};
        begin = end == result.npos ? result.size() : end + 1;
    }
    return result;
}
std::string utf8(const std::filesystem::path &path) {
    const auto value = path.u8string();
    return {reinterpret_cast<const char *>(value.data()), value.size()};
}
void failure(const std::string &message) { std::lock_guard guard(diagnostics); last_error = message; }
bool mh(MH_STATUS result) {
    if (result == MH_OK) return true;
    failure(MH_StatusToString(result)); return false;
}
int __fastcall open(void *stream, const char *path, std::uint32_t mode, std::uint32_t flags, std::uint16_t extra) {
    if (!enabled.load(std::memory_order_acquire) || reentrant) return original(stream, path, mode, flags, extra);
    reentrant = true;
    struct Reset { ~Reset() { reentrant = false; } } reset;
    ++opens;
    std::array<char, 512> text{};
    // Engine paths are valid C strings; bound our own copy and preserve unknown paths.
    std::size_t length = 0;
    if (path) while (length < text.size() - 1 && path[length]) { text[length] = path[length]; ++length; }
    bool redirected = false;
    int result = 0;
    const auto snapshot = files.load(std::memory_order_acquire);
    const std::string *replacement = nullptr;
    try {
        if (snapshot && path && !path[length] && (mode == 0 || mode == 2) && !(flags & 4)) {
            if (auto key = normalize(std::string_view(text.data(), length))) {
                if (const auto *asset = snapshot->find(*key)) replacement = &asset->destination;
            }
        }
    } catch (...) { replacement = nullptr; } // Allocation failure preserves the original engine request.
    if (replacement) {
        // Absolute-path flag bypasses FDK language/path mapping; disable its two cache paths.
        redirected = true; ++redirects;
        result = original(stream, replacement->c_str(), mode, (flags | 4u) & ~3u, extra);
    } else result = original(stream, path, mode, flags, extra);
    {
        std::lock_guard guard(diagnostics);
        if (trace_count < traces.size()) traces[trace_count++] = {text, mode, flags, redirected, result};
        else ++dropped;
    }
    return result;
}
}
std::vector<std::string> parse_exclusions(std::string_view bytes) {
    std::vector<std::string> keys;
    if (bytes.empty() || bytes.size() > 64 * 512 - 1) return {};
    for (;;) {
        const auto end = bytes.find('\n');
        auto key = normalize(bytes.substr(0, end));
        if (!key || keys.size() == 64) return {};
        keys.push_back(std::move(*key));
        if (end == bytes.npos) break;
        bytes.remove_prefix(end + 1);
    }
    std::sort(keys.begin(), keys.end());
    if (std::adjacent_find(keys.begin(), keys.end()) != keys.end()) return {};
    return keys;
}
namespace {
using LayerFiles = std::vector<std::pair<std::string, std::string>>;

LayerFiles collect_layer(const std::filesystem::path &root, std::size_t remaining) {
    LayerFiles result;
    if (!std::filesystem::is_directory(root / "Assets")) return result;
    const auto assets = std::filesystem::canonical(root / "Assets");
    for (const auto &entry : std::filesystem::recursive_directory_iterator(assets)) {
        if (!entry.is_regular_file()) continue;
        if (result.size() >= remaining) throw std::runtime_error("content overlay exceeds 65536 files");
        auto key = normalize(utf8(entry.path().lexically_relative(assets)));
        if (!key) throw std::runtime_error("asset keys must be printable ASCII relative paths without dot components");
        const auto absolute = std::filesystem::canonical(entry.path());
        const auto relative = absolute.lexically_relative(assets);
        if (relative.empty() || *relative.begin() == L"..") throw std::runtime_error("asset resolves outside its mod Assets directory");
        auto destination = utf8(absolute);
        if (destination.size() >= 512) throw std::runtime_error("asset absolute path exceeds FDK's 511-byte path limit");
        result.emplace_back(std::move(*key), std::move(destination));
    }
    return result;
}

enum class Scan { preliminary, startup, refresh };

bool build_index(Scan pass, const std::filesystem::path &mods, LayerEnabled layer_enabled, void *context,
                 LayerExclusions layer_exclusions, const std::vector<std::filesystem::path> *approved, LayerEnabled loaded) {
    try {
        // Startup callbacks can change the files between the runtime's
        // discovery pass and indexing. Never apply a different layer name
        // to the retained instance's suspension and exclusion snapshots.
        const auto roots = mod_directories::enabled(mods);
        if (approved && roots != *approved)
            throw std::runtime_error("enabled mod folders changed during refresh");
        auto candidate = std::make_shared<Index>();
        auto selection = std::make_shared<Selection>();
        std::size_t indexed_files = 0;
        std::string problem;
        for (const auto &root : roots) {
            const auto name = utf8(root.filename());
            if (!mod_requirements::identifier(name)) continue;
            if (loaded && !loaded(name.c_str(), context)) continue;
            if (!loaded && !layer_enabled && !mod_requirements::initial_layer(root)) {
                if (candidate->deferred_roots.empty()) candidate->deferred_roots = roots;
                continue;
            }
            // Validate a whole layer before adding any of its files. We don't
            // know which owners will start during the preliminary pass. Retry
            // a failed layer only if its owner commits. A later full refresh
            // keeps the previous index atomically on any indexing error.
            LayerFiles entries;
            try { entries = collect_layer(root, 65536 - indexed_files); }
            catch (const std::runtime_error &error) {
                if (pass == Scan::refresh) throw;
                if (pass == Scan::preliminary) {
                    if (candidate->deferred_roots.empty()) candidate->deferred_roots = roots;
                } else if (problem.empty()) problem = "skipped asset layer " + name + ": " + error.what();
                continue;
            }
            if (entries.empty()) continue;
            const auto layer = candidate->layers.size();
            candidate->layers.push_back(name);
            selection->active.push_back(!layer_enabled || layer_enabled(name.c_str(), context));
            Exclusions rules;
            if (layer_exclusions) layer_exclusions(name.c_str(), {}, rules, context);
            selection->exclusions.push_back(std::move(rules));
            indexed_files += entries.size();
            for (auto &[key, destination] : entries)
                candidate->paths[key].push_back({layer, std::move(destination)});
        }
        if (mod_directories::enabled(mods) != roots)
            throw std::runtime_error("enabled mod folders changed during indexing");
        selection->index = std::move(candidate);
        publish(std::move(selection));
        failure(problem);
        return problem.empty();
    } catch (const std::exception &exception) { failure(exception.what()); return false; }
}
}
bool refresh(const std::filesystem::path &mods, LayerEnabled layer_enabled, void *context,
             LayerExclusions layer_exclusions, const std::vector<std::filesystem::path> *approved, LayerEnabled loaded) {
    return build_index(Scan::refresh, mods, layer_enabled, context, layer_exclusions, approved, loaded);
}
bool refresh_after_start(const std::filesystem::path &mods, LayerEnabled loaded, void *context) {
    const auto current = files.load(std::memory_order_acquire);
    if (!current || !enabled.load(std::memory_order_acquire)) return true;
    if (!loaded) { failure("missing mod ownership check"); return false; }
    // Discard failed owners even if a new scan fails. Apply suspensions and
    // exclusions only after the first update, in both startup paths.
    select_layers(loaded, context);
    if (current->index->deferred_roots.empty()) return true;
    return build_index(Scan::startup, mods, nullptr, context, nullptr, &current->index->deferred_roots, loaded);
}
void retire_layers(const std::set<std::string> &owners) {
    const auto current = files.load(std::memory_order_acquire);
    if (!current || !enabled.load(std::memory_order_acquire)) return;
    // During refresh the runtime is busy. Preserve every surviving owner's
    // suspension and exclusions without re-entering it to read snapshots.
    std::shared_ptr<Selection> next;
    for (std::size_t i = 0; i < current->active.size(); ++i) {
        if (!current->active[i] || !owners.contains(current->index->layers[i])) continue;
        if (!next) next = std::make_shared<Selection>(*current);
        next->active[i] = false;
    }
    if (next) publish(std::move(next));
}
void select_layers(LayerEnabled layer_enabled, void *context, LayerExclusions layer_exclusions) {
    const auto current = files.load(std::memory_order_acquire);
    if (!current || !layer_enabled || !enabled.load(std::memory_order_acquire)) return;
    std::shared_ptr<Selection> next;
    for (std::size_t i = 0; i < current->active.size(); ++i) {
        const auto *name = current->index->layers[i].c_str();
        const bool active = layer_enabled(name, context);
        Exclusions rules;
        const bool changed = layer_exclusions && layer_exclusions(name, current->exclusions[i], rules, context);
        if (!changed && active == current->active[i]) continue;
        if (!next) next = std::make_shared<Selection>(*current);
        next->active[i] = active;
        if (changed) next->exclusions[i] = std::move(rules);
    }
    if (next) publish(std::move(next));
}
bool provider(std::string_view path, std::string &name) {
    const auto key = normalize(path);
    if (!key || !enabled.load(std::memory_order_acquire)) return false;
    name.clear();
    const auto current = files.load(std::memory_order_acquire);
    if (current) {
        if (const auto *asset = current->find(*key)) name = current->index->layers[asset->layer];
    }
    return true;
}
bool start(void *address, const std::filesystem::path &mods) {
    if (attempted || !address) return false;
    if (!build_index(Scan::preliminary, mods, nullptr, nullptr, nullptr, nullptr, nullptr)) return false;
    attempted = true; target = address;
    if (!mh(MH_Initialize())) return false;
    if (!mh(MH_CreateHook(target, reinterpret_cast<void *>(&open), reinterpret_cast<void **>(&original)))) return false;
    enabled.store(true, std::memory_order_release);
    if (!mh(MH_EnableHook(target))) { enabled.store(false, std::memory_order_release); return false; }
    std::memcpy(installed_patch.data(), target, installed_patch.size());
    return true;
}
bool stop() {
    enabled.store(false, std::memory_order_release);
    if (original) {
        // A later mod may have replaced or chained our detour. Preserve its patch.
        if (std::memcmp(target, installed_patch.data(), installed_patch.size()) != 0) return true;
        const auto result = MH_DisableHook(target);
        if (result != MH_OK && result != MH_ERROR_DISABLED) return mh(result);
    }
    // Retain trampoline storage for calls that were already in flight. DLL is pinned.
    return true;
}
Status status() {
    const auto snapshot = files.load(std::memory_order_acquire);
    std::lock_guard guard(diagnostics);
    return {enabled.load(), snapshot ? snapshot->count : 0, opens.load(), redirects.load(), dropped};
}
std::vector<Request> drain(std::size_t limit) {
    std::lock_guard guard(diagnostics);
    const auto count = std::min(limit, trace_count);
    std::vector<Request> result; result.reserve(count);
    for (std::size_t index = 0; index < count; ++index) {
        const auto &trace = traces[index];
        result.push_back({trace.path.data(), trace.mode, trace.flags, trace.redirected, trace.result});
    }
    std::copy(traces.begin() + count, traces.begin() + trace_count, traces.begin());
    trace_count -= count;
    return result;
}
std::string error() { std::lock_guard guard(diagnostics); return last_error; }
std::string describe(bool requests) {
    if (!requests) {
        const auto state = status();
        return std::string("{\"enabled\":") + (state.enabled ? "true" : "false") +
            ",\"files\":" + std::to_string(state.files) + ",\"opens\":" + std::to_string(state.opens) +
            ",\"redirects\":" + std::to_string(state.redirects) + ",\"dropped_trace\":" + std::to_string(state.dropped) + "}";
    }
    auto quote = [](std::string_view value) {
        constexpr char hex[] = "0123456789abcdef";
        std::string result = "\"";
        for (const unsigned char ch : value) {
            if (ch == '"' || ch == '\\') { result += '\\'; result += ch; }
            else if (ch < 32) { result += "\\u00"; result += hex[ch >> 4]; result += hex[ch & 15]; }
            else result += ch;
        }
        return result + '"';
    };
    std::string result = "[";
    for (const auto &request : drain()) {
        if (result.size() > 1) result += ',';
        result += "{\"path\":" + quote(request.path) + ",\"mode\":" + std::to_string(request.mode) +
            ",\"flags\":" + std::to_string(request.flags) + ",\"redirected\":" +
            (request.redirected ? "true" : "false") + ",\"result\":" + std::to_string(request.result) + "}";
    }
    return result + "]";
}
}
