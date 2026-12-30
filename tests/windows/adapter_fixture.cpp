#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <string>
#include <thread>
#include <cstdint>
#include <atomic>
#include <chrono>
extern "C" __declspec(dllimport) void __cdecl SteamAPI_RunCallbacks(void);
extern "C" __declspec(dllimport) unsigned __cdecl TestPumpCount(void);
static unsigned engine_calls = 0;
static float expected_original_delta = 0.25f;
static std::uintptr_t __fastcall fixture_update(void *application, float delta) {
    if (application != reinterpret_cast<void *>(0x1234) || delta != expected_original_delta) return 0;
    ++engine_calls;
    return 0x123456789abcdef0ull;
}
using Update = std::uintptr_t (__fastcall *)(void *, float);
static Update update_slot = fixture_update;
extern "C" __declspec(dllexport) void **__cdecl TestUpdateSlot(void) {
    return reinterpret_cast<void **>(&update_slot);
}
extern "C" __declspec(dllexport) __declspec(noinline) int __fastcall TestFileOpen(
    void *, const char *, std::uint32_t mode, std::uint32_t flags, std::uint16_t extra) {
    return static_cast<int>(GetCurrentThreadId() ^ mode ^ flags ^ extra);
}
int wmain(int argc, wchar_t **argv) {
    if (argc != 2 && argc != 3) return 2;
    const bool mutate = argc == 3 && std::wstring(argv[2]) == L"--engine-mutate";
    const bool engine = mutate || (argc == 3 && std::wstring(argv[2]) == L"--engine");
    const bool console = argc == 3 && std::wstring(argv[2]) == L"--console";
    const auto dll = std::filesystem::path(argv[1]);
    const auto root = dll.parent_path();
    const auto scripts = root / "Mods" / "AdapterTest" / "Scripts";
    const auto service = root / "Mods" / "LayerService";
    const auto dependent = root / "Mods" / "ZClient";
    const auto suspended = root / "Mods" / "ZZSuspended";
    const auto invalid = root / "Mods" / "InvalidLayer";
    const bool refresh_layers = engine && !mutate;
    std::filesystem::create_directories(scripts);
    std::ofstream(root / "Mods" / "AdapterTest" / "enabled.txt") << "1";
    std::ofstream script(scripts / "main.lua");
    script << R"(
        fdk.on('start', function()
            assert(fdk.call('game.name') == 'FDKss adapter test host')
            assert(#fdk.call('game.build_sha256') == 64)
            fdk.log('fixture-start')
        end)
        fdk.on('update', function(dt)
            assert(dt >= 0)
            fdk.log('fixture-update')
        end)
        fdk.on('stop', function() fdk.log('fixture-stop') end)
    )";
    if (engine) {
        std::filesystem::create_directories(scripts.parent_path() / "Assets");
        std::ofstream(scripts.parent_path() / "Assets" / "fixture.dat") << "data";
        script << "local mutate = " << (mutate ? "true" : "false") << '\n';
        script << R"(
        local frames = 0
        fdk.on('update', function()
            frames = frames + 1
            if frames == 2 then assert(fdk.request_self_reload()) end
        end)
        fdk.hook('application.update', 'pre', function(app, dt)
            assert(tostring(app) == 'FDK root: application' and dt == 0.25)
            fdk.log('fixture-pre')
        end)
        fdk.hook('application.update', 'post', function(app, dt, result)
            assert((dt == 0.25 or (mutate and dt == 0.125)) and result == 0x123456789abcdef0)
            fdk.log('fixture-post')
        end)
        local removed = fdk.hook('application.update', 'pre', function() error('removed hook ran') end)
        assert(fdk.unhook(removed) and not fdk.unhook(removed))
        fdk.on('update', function(dt)
            assert(dt == 0.25 or (mutate and dt == 0.125))
            assert(fdk.call('game.update_info'):find('fdk.application.update', 1, true))
        end)
        if mutate then
            fdk.set_assets_enabled(false)
            fdk.on("update", function()
                local current = fdk.asset_provider("fixture.dat")
                if frames == 1 then assert(current == "AdapterTest") else assert(current == nil) end
                print("single layer checked")
            end)
            fdk.hook('application.update', 'pre', function(app, dt) return dt / 2 end)
            fdk.hook('application.update', 'post', function(app, dt, result) return 42 end)
        end
    )";
    }
    if (refresh_layers) {
        for (const auto &mod : {service, dependent, suspended}) {
            std::filesystem::create_directories(mod / "Scripts");
            std::ofstream(mod / "enabled.txt") << '1';
        }
        for (const auto &mod : {dependent, suspended}) {
            std::filesystem::create_directories(mod / "Assets");
            std::ofstream(mod / "Assets" / "fixture.dat") << "data";
        }
        std::filesystem::create_directories(invalid / "Assets");
        std::ofstream(invalid / "enabled.txt") << '1';
        std::ofstream(invalid / "Assets" / "partial.dat") << '1';
        std::ofstream(invalid / "Assets" / std::filesystem::path(L"bad-\u00e9.dat")) << '1';
        std::ofstream(scripts.parent_path() / "Assets" / "excluded.dat") << "excluded";
        std::ofstream(service / "Scripts" / "main.lua") << R"lua(
            fdk.on("stop", function()
                assert(fdk.asset_provider("fixture.dat") == "AdapterTest")
                assert(fdk.asset_provider("excluded.dat") == nil)
                print("stop fallback observed")
            end)
        )lua";
        std::ofstream(dependent / "fdkss.requires") << "LayerService";
        std::ofstream(suspended / "Scripts" / "main.lua") << "fdk.set_assets_enabled(false)";
        script << R"lua(
            local function owners()
                local names = {}
                for _, name in ipairs(fdk.decode_json(fdk.call("game.mod_names"))) do names[name] = true end
                return names, fdk.asset_provider("fixture.dat")
            end
            local names, layer = owners()
            if names.AdapterTest then
                assert(not names.LayerService and not names.ZClient and names.ZZSuspended)
                assert(layer == "AdapterTest", "stale layer during refresh: "..tostring(layer))
                assert(fdk.asset_provider("excluded.dat") == nil)
                print("refresh fallback observed")
            end
            fdk.set_asset_exclusions({"excluded.dat"})
            fdk.on("update", function()
                if frames == 1 and not names.AdapterTest then
                    assert(fdk.asset_provider("fixture.dat") == "ZZSuspended", "suspension applied before first update")
                    assert(fdk.asset_provider("excluded.dat") == "AdapterTest", "exclusion applied before first update")
                    assert(fdk.asset_provider("partial.dat") == nil, "invalid layer partially visible")
                    print("initial selection observed")
                end
                if frames ~= 2 then return end
                local active, selected = owners()
                assert(active.ZClient and active.LayerService and selected == "ZClient")
                print("dependent layer observed")
            end)
        )lua";
    }
    script.close();
    // A dedicated writable test directory; removing only this fixture's log.
    std::error_code ignored;
    std::filesystem::remove(root / "FDKss.log", ignored);
    SteamAPI_RunCallbacks();
    HMODULE module = LoadLibraryW(dll.c_str());
    if (!module) { std::cerr << "Test adapter did not load\n"; return 1; }
    const auto attach = reinterpret_cast<DWORD (WINAPI *)(void *)>(GetProcAddress(module, "FDKssAttach"));
    if (!attach || attach(nullptr) != ERROR_SUCCESS || attach(nullptr) != ERROR_ALREADY_EXISTS) {
        std::cerr << "Test adapter did not attach\n"; return 1;
    }
    const DWORD fixture_owner = GetCurrentThreadId();
    auto invoke_update = [&] {
        const bool hooked_owner = update_slot != fixture_update && GetCurrentThreadId() == fixture_owner;
        expected_original_delta = mutate && hooked_owner && engine_calls != 0 ? 0.125f : 0.25f;
        const auto result = update_slot(reinterpret_cast<void *>(0x1234), 0.25f);
        const auto expected_result = mutate && hooked_owner ? 42ull : 0x123456789abcdef0ull;
        if (result != expected_result) throw std::runtime_error("Engine arguments/result corrupted");
    };
    if (engine) {
        invoke_update();
        if (refresh_layers) {
            const auto reload = reinterpret_cast<DWORD (WINAPI *)(void *)>(GetProcAddress(module, "FDKssRequestReload"));
            if (!std::filesystem::remove(service / "enabled.txt") || !std::filesystem::remove(invalid / "enabled.txt") ||
                !reload || reload(nullptr) != ERROR_SUCCESS) return 1;
        }
        invoke_update();
    }
    SteamAPI_RunCallbacks(); SteamAPI_RunCallbacks();
    // The original pump must still execute on other threads, without entering Lua there.
    std::thread other([] { SteamAPI_RunCallbacks(); }); other.join();
    if (engine) {
        std::thread other_update(invoke_update); other_update.join();
        if (engine_calls != 3) { std::cerr << "Original engine update lost calls\n"; return 1; }
    }
    if (TestPumpCount() != 4) { std::cerr << "Original pump lost calls\n"; return 1; }
    size_t expected_updates = 3;
    std::atomic<bool> client_done{false};
    std::string console_error;
    std::thread client;
    if (console) {
        client = std::thread([&] {
            const auto name = L"\\\\.\\pipe\\FDKss-" + std::to_wstring(GetCurrentProcessId());
            for (const auto &query : {std::string("AdapterTest\nreturn 6 * 7"), std::string("AdapterTest\nerror('pipe-test-error')"),
                    std::string("AdapterTest\nassert(fdk.request_self_reload()); return fdk.call('game.request_reload')")}) {
                if (!WaitNamedPipeW(name.c_str(), 1000)) { console_error = "Console pipe unavailable"; break; }
                HANDLE pipe = CreateFileW(name.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr, OPEN_EXISTING, 0, nullptr);
                if (pipe == INVALID_HANDLE_VALUE) { console_error = "Console pipe did not open"; break; }
                DWORD mode = PIPE_READMODE_MESSAGE, sent = 0, received = 0;
                char response[16384]{};
                bool ok = SetNamedPipeHandleState(pipe, &mode, nullptr, nullptr) &&
                    WriteFile(pipe, query.data(), static_cast<DWORD>(query.size()), &sent, nullptr) && sent == query.size();
                // Delay the reader: disconnect must not discard a buffered response.
                std::this_thread::sleep_for(std::chrono::milliseconds(20));
                ok = ok && ReadFile(pipe, response, sizeof(response), &received, nullptr);
                CloseHandle(pipe);
                const std::string text(response, received);
                const bool matched = query.find("6 * 7") != query.npos ? text == "OK\n42" :
                    query.find("request_self_reload") != query.npos ? text == "OK\nqueued" :
                    text.starts_with("ERROR\n") && text.find("pipe-test-error") != text.npos;
                if (!ok || !matched) {
                    console_error = "Wrong console response: " + text; break;
                }
            }
            client_done.store(true);
        });
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(3);
        while (!client_done.load() && std::chrono::steady_clock::now() < deadline) {
            SteamAPI_RunCallbacks(); ++expected_updates;
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        }
    }
    const auto detach = reinterpret_cast<DWORD (WINAPI *)(void *)>(GetProcAddress(module, "FDKssRequestDetach"));
    if (!detach || detach(nullptr) != ERROR_SUCCESS) { std::cerr << "Detach request failed\n"; return 1; }
    if (engine) invoke_update(); else SteamAPI_RunCallbacks();
    if (client.joinable()) client.join();
    if (console && (!client_done.load() || !console_error.empty())) { std::cerr << console_error; return 1; }
    // Once detached, originals still run but no Lua callback should fire.
    if (engine) invoke_update(); else SteamAPI_RunCallbacks();
    std::ifstream log(root / "FDKss.log");
    const std::string contents{std::istreambuf_iterator<char>(log), std::istreambuf_iterator<char>()};
    const auto count = [&](const std::string &marker) {
        size_t total = 0, offset = 0;
        while ((offset = contents.find(marker, offset)) != contents.npos) { ++total; offset += marker.size(); }
        return total;
    };
    size_t updates = 0, cursor = 0;
    while ((cursor = contents.find("fixture-update", cursor)) != contents.npos) { ++updates; ++cursor; }
    if (engine) {
        size_t pres = 0, posts = 0;
        cursor = 0; while ((cursor = contents.find("fixture-pre", cursor)) != contents.npos) { ++pres; ++cursor; }
        cursor = 0; while ((cursor = contents.find("fixture-post", cursor)) != contents.npos) { ++posts; ++cursor; }
        if (pres != 2 || posts != 3 || contents.find("fixture-post") > contents.find("fixture-pre")) {
            std::cerr << "Wrong hook phase counts/order:\n" << contents; return 1;
        }
    }
    if (refresh_layers) {
        if (!std::filesystem::remove(dependent / "enabled.txt") || !std::filesystem::remove(suspended / "enabled.txt")) return 1;
        if (count("skipped asset layer InvalidLayer") != 1 || count("initial selection observed") != 1 ||
            count("dependent layer observed") != 1 ||
            count("stop fallback observed") != 1 ||
            count("refresh fallback observed") != 1) {
            std::cerr << "Wrong layer during refresh:\n" << contents; return 1;
        }
    }
    const auto generations = console || refresh_layers ? 2u : 1u;
    if ((mutate && count("single layer checked") != expected_updates) ||
        contents.find("stack traceback") != std::string::npos ||
        count("fixture-start") != generations || count("fixture-stop") != generations ||
        updates != expected_updates ||
        contents.find("Hook detached") == std::string::npos) {
        std::cerr << "Wrong adapter lifecycle/update count:\n" << contents; return 1;
    }
    std::cout << "Windows adapter fixture passed\n";
    return 0;
}
