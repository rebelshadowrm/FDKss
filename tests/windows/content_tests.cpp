#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include "content.h"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <thread>
namespace fs = std::filesystem;
using namespace content_overlay;
namespace {
struct Seen { void *stream; std::string path; std::uint32_t mode, flags; std::uint16_t extra; } seen{};
__declspec(noinline) int __fastcall engine_open(void *stream, const char *path,
    std::uint32_t mode, std::uint32_t flags, std::uint16_t extra) {
    seen = {stream, path, mode, flags, extra};
    return static_cast<int>(mode ^ flags ^ extra);
}
void require(bool condition) { if (!condition) throw std::runtime_error("content assertion failed"); }
}
int main() {
    const auto root = fs::temp_directory_path() / ("fdkss-content-" + std::to_string(GetCurrentProcessId()));
    try {
        auto first = root / "A" / "Assets" / "script" / "scena";
        auto second = root / "Z" / "Assets" / "script" / "scena";
        fs::create_directories(first); fs::create_directories(second);
        std::ofstream(root / "A" / "enabled.txt") << '1'; std::ofstream(root / "Z" / "enabled.txt") << '1';
        std::ofstream(first / "map.dat") << "first"; std::ofstream(second / "map.dat") << "second";
        require(start(reinterpret_cast<void *>(&engine_open), root));
        Open volatile call = &engine_open;
        void *stream = reinterpret_cast<void *>(0x12345678);
        require(call(stream, "SCRIPT\\SCENA\\MAP.DAT", 0, 3, 0xabcd) == (0xabcd ^ 4));
        require(seen.stream == stream && seen.extra == 0xabcd && seen.mode == 0 && seen.flags == 4 &&
            fs::path(seen.path) == fs::canonical(second / "map.dat"));
        // Writes and explicit absolute-path requests retain every original argument.
        require(call(stream, "script/scena/map.dat", 1, 3, 99) == (1 ^ 3 ^ 99));
        require(seen.path == "script/scena/map.dat" && seen.flags == 3 && seen.mode == 1);
        call(stream, "script/scena/map.dat", 0, 4, 77); require(seen.flags == 4 && seen.path == "script/scena/map.dat");
        call(stream, "../script/scena/map.dat", 0, 3, 11); require(seen.path == "../script/scena/map.dat");
        std::thread worker([&] { call(stream, "script/scena/map.dat", 2, 0x80, 0xfedc); }); worker.join();
        require(seen.mode == 2 && seen.flags == 0x84 && seen.extra == 0xfedc);
        auto state = status(); require(state.enabled && state.files == 1 && state.redirects == 2 && state.opens == 5);
        auto requests = drain(); require(requests.size() == 5 && requests[0].redirected && !requests[1].redirected);
        std::string provider_name;
        auto only = +[](const char *name, void *selected) {
            return std::string_view(name) == static_cast<const char *>(selected);
        };
        char layer_a[] = "A", neither[] = "";
        require(provider("SCRIPT\\SCENA/map.dat", provider_name) && provider_name == "Z");
        require(!provider("script/../map.dat", provider_name));
        select_layers(only, layer_a);
        require(provider("script/scena/map.dat", provider_name) && provider_name == "A");
        call(stream, "script/scena/map.dat", 0, 3, 99);
        require(fs::path(seen.path) == fs::canonical(first / "map.dat"));
        select_layers(only, neither);
        require(status().files == 0 && provider("script/scena/map.dat", provider_name) && provider_name.empty());
        call(stream, "script/scena/map.dat", 2, 3, 99);
        require(seen.path == "script/scena/map.dat" && seen.flags == 3 && seen.mode == 2);
        require(refresh(root, only, layer_a) && status().files == 1);
        // Failed indexing retains the previous immutable overlay map.
        std::ofstream(root / "Z" / "Assets" / fs::path(L"unsupported-\u00e9.dat")) << 'x';
        require(!refresh(root) && !error().empty() && status().files == 1);
        require(provider("script/scena/map.dat", provider_name) && provider_name == "A");
        fs::remove(root / "Z" / "Assets" / fs::path(L"unsupported-\u00e9.dat"));
        std::ofstream(second / "other.dat") << "other";
        auto exclusions = +[](const char *name, const Exclusions &prior, Exclusions &next, void *) {
            if (std::string_view(name) != "Z" || prior.revision == 1) return false;
            next.keys = parse_exclusions("SCRIPT\\SCENA/map.DAT");
            next.revision = 1;
            return true;
        };
        auto all = +[](const char *, void *) { return true; };
        const std::vector<fs::path> approved{root / "A", root / "Z"};
        require(refresh(root, all, nullptr, exclusions, &approved) && status().files == 2);
        require(provider("script/scena/map.dat", provider_name) && provider_name == "A");
        require(provider("script/scena/other.dat", provider_name) && provider_name == "Z");
        // Change a later folder while collecting layer snapshots. Recheck
        // the spelling before publishing any newly built selection.
        auto rename_later = +[](const char *name, void *context) {
            const auto &mods = *static_cast<const fs::path *>(context);
            if (std::string_view(name) == "A") {
                fs::rename(mods / "Z", mods / "Temporary");
                fs::rename(mods / "Temporary", mods / "z");
            }
            return true;
        };
        auto directory = root;
        if (refresh(root, rename_later, &directory, exclusions))
            throw std::runtime_error("published a changed folder set");
        require(error().find("during indexing") != std::string::npos);
        // A rename during candidate startup precedes indexing. A different
        // spelling has no exclusions and would appear active by default.
        require(!refresh(root, all, nullptr, exclusions, &approved));
        require(error().find("during refresh") != std::string::npos);
        select_layers(all, nullptr, exclusions);
        require(provider("script/scena/map.dat", provider_name) && provider_name == "A");
        auto suspended = +[](const char *name, void *) { return std::string_view(name) != "Z"; };
        select_layers(suspended, nullptr, exclusions);
        require(!refresh(root, suspended, nullptr, exclusions, &approved));
        select_layers(suspended, nullptr, exclusions);
        require(provider("script/scena/other.dat", provider_name) && provider_name.empty());
        fs::rename(root / "z", root / "Temporary");
        fs::rename(root / "Temporary", root / "Z");
        select_layers(only, neither, exclusions);
        require(status().files == 0);
        select_layers(all, nullptr, exclusions);
        call(stream, "script/scena/map.dat", 0, 3, 99);
        require(fs::path(seen.path) == fs::canonical(first / "map.dat"));
        call(stream, "script/scena/other.dat", 0, 3, 99);
        require(fs::path(seen.path) == fs::canonical(second / "other.dat"));
        require(parse_exclusions("a\nA").empty() && parse_exclusions("good\n../bad").empty());
        require(parse_exclusions("a\n").empty() && parse_exclusions("b\nA") == std::vector<std::string>({"a","b"}));
        fs::remove(root / "Z" / "enabled.txt"); require(refresh(root));
        call(stream, "script/scena/map.dat", 0, 3, 99); require(fs::path(seen.path) == fs::canonical(first / "map.dat"));
        require(stop() && !status().enabled);
        require(call(stream, "script/scena/map.dat", 0, 3, 99) == (3 ^ 99) && seen.path == "script/scena/map.dat");
        // Only this process's explicitly created temporary fixture directory is removed.
        fs::remove_all(root);
        std::cout << "Inline trampoline, five-argument ABI, overlays, refresh and restoration passed\n";
        return 0;
    } catch (const std::exception &exception) {
        stop(); fs::remove_all(root); std::cerr << exception.what() << '\n'; return 1;
    }
}
