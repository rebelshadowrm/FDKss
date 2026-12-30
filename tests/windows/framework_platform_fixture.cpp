#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "framework_bridge.h"
#include <array>
#include <atomic>
#include <cstring>
#include <cwchar>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace {
struct Framework { std::uintptr_t table; std::array<unsigned char, 0x34> padding{}; float delta = .25f; };
static_assert(offsetof(Framework, delta) == 0x3c);
std::uintptr_t table[1]{};
Framework object{};
Framework *root = &object;
DWORD owner = 0;
std::atomic<unsigned> native_calls{0};
std::atomic<std::uintptr_t> native_result{0};
__declspec(noinline) std::uintptr_t __fastcall native_frame(void *receiver) {
    ++native_calls;
    const auto value = reinterpret_cast<std::uintptr_t>(receiver) ^ GetTickCount64();
    native_result = value;
    return value;
}
void check(bool value) { if (!value) throw std::runtime_error("framework platform fixture assertion failed"); }
std::size_t occurrences(const std::string &text, const char *needle) {
    std::size_t count = 0, at = 0;
    while ((at = text.find(needle, at)) != text.npos) { ++count; ++at; }
    return count;
}
}
extern "C" __declspec(dllexport) const framework_bridge::Profile *__cdecl TestFrameworkProfile() {
    static std::vector<unsigned char> body;
    static framework_bridge::Profile profile{};
    if (body.empty()) {
        const auto base = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
        const auto *dos = reinterpret_cast<const IMAGE_DOS_HEADER *>(base);
        const auto *pe = reinterpret_cast<const IMAGE_NT_HEADERS64 *>(base + dos->e_lfanew);
        const auto target = reinterpret_cast<std::uintptr_t>(&native_frame);
        DWORD64 function_base = 0;
        const auto function = RtlLookupFunctionEntry(target, &function_base, nullptr);
        check(function && function_base == base && function->BeginAddress == target - base);
        body.assign(reinterpret_cast<unsigned char *>(target), reinterpret_cast<unsigned char *>(base + function->EndAddress));
        const auto rva = [&](auto pointer) { return static_cast<std::uint32_t>(reinterpret_cast<std::uintptr_t>(pointer) - base); };
        profile = {base, pe->OptionalHeader.SizeOfImage, rva(&native_frame), rva(&root), rva(table), rva(&owner), 0x3c, body};
    }
    return &profile;
}
int wmain(int argc, wchar_t **argv) {
    // Isolated injector refusal host: no DLL or game memory is ever loaded.
    if (argc == 2 && std::wcscmp(argv[1], L"--hold") == 0) { Sleep(30000); return 0; }
    try {
        check(argc == 2);
        owner = GetCurrentThreadId(); object.table = reinterpret_cast<std::uintptr_t>(table);
        const std::filesystem::path dll(argv[1]);
        const auto directory = dll.parent_path();
        const auto scripts = directory / "Mods" / "CoreProbe" / "Scripts";
        std::filesystem::create_directories(scripts);
        std::ofstream(directory / "FDKss.log", std::ios::trunc);
        std::ofstream(directory / "Mods" / "CoreProbe" / "enabled.txt") << "1";
        const auto client = directory / "Mods" / "AClient";
        const auto service = directory / "Mods" / "ZService";
        const auto later = directory / "Mods" / "BClient";
        for (const auto &mod : {client, service, later}) {
            std::filesystem::create_directories(mod / "Scripts");
            std::ofstream(mod / "enabled.txt") << '1';
        }
        std::ofstream(later / "fdkss.requires") << "";
        std::ofstream(later / "Scripts" / "main.lua") << R"lua(
            fdk.on("update", function() assert(fdk.request_self_reload()) end)
        )lua";
        std::ofstream(client / "fdkss.requires") << "ZService\n";
        std::ofstream(service / "Scripts" / "main.lua") << R"lua(
            fdk.publish_mod_snapshot("ready", 1, "available")
            fdk.on("stop", function() print("service stopped") end)
        )lua";
        std::ofstream(client / "Scripts" / "main.lua") << R"lua(
            local value, _, id = fdk.read_mod_snapshot("ZService", "ready", 1)
            assert(value == "available")
            print("client started")
            fdk.on("stop", function()
                local _, _, current = fdk.read_mod_snapshot("ZService", "ready", 1)
                assert(current == id)
                print("client stopped")
            end)
        )lua";
        std::ofstream(scripts / "main.lua") << R"(
            fdk.on('start', function()
                assert(fdk.call('game.name') == 'FDKss framework platform test host')
                assert(#fdk.call('game.build_sha256') == 64)
                assert(fdk.call('game.update_info'):find('fdk.framework.frame', 1, true))
                local caps = fdk.call('game.capabilities')
                assert(caps:find('"actor_api":false', 1, true))
                assert(caps:find('"engine_properties":false', 1, true))
                assert(caps:find('"vm_api":false', 1, true))
                assert(not pcall(fdk.call, 'engine.actor_constructor_info'))
                assert(not pcall(fdk.call, 'game.browser_info'))
                assert(not pcall(fdk.call, 'game.overlay'))
                assert(not pcall(fdk.call, 'game.request_reload'))
                assert(not pcall(fdk.hook, 'application.update', 'pre', function() end))
                fdk.log('core-start')
            end)
            fdk.on('update', function(dt) assert(dt == .25); fdk.log('core-update') end)
            fdk.on('stop', function() fdk.log('core-stop') end)
        )";
        const auto module = LoadLibraryW(dll.c_str()); check(module != nullptr);
        using Command = DWORD (WINAPI *)(void *);
        const auto attach = reinterpret_cast<Command>(GetProcAddress(module, "FDKssAttach"));
        const auto reload = reinterpret_cast<Command>(GetProcAddress(module, "FDKssRequestReload"));
        const auto stop = reinterpret_cast<Command>(GetProcAddress(module, "FDKssRequestStop"));
        const auto detach = reinterpret_cast<Command>(GetProcAddress(module, "FDKssRequestDetach"));
        check(attach && reload && stop && detach && attach(nullptr) == ERROR_SUCCESS);
        const auto contract = TestFrameworkProfile();
        const auto call = [] { check(native_frame(&object) == native_result.load()); };
        call();
        // BClient now sorts after ZService. The first update of the new
        // instance should see the new order even before a full refresh.
        std::ofstream(later / "fdkss.requires") << "ZService\n";
        std::ofstream(later / "Scripts" / "main.lua") << R"lua(
            local first = true
            fdk.on("update", function()
                if not first then return end
                first = false
                local positions = {}
                for i, name in ipairs(fdk.decode_json(fdk.call("game.mod_names"))) do positions[name] = i end
                assert(positions.ZService < positions.BClient, "mod list order is stale")
                print("updated mod list")
            end)
        )lua";
        call();
        check(std::filesystem::remove(later / "enabled.txt"));
        std::thread foreign(call); foreign.join();
        const auto invalid = directory / "Mods" / std::filesystem::path(u8"Z_\u6D4B\u8BD5");
        check(std::filesystem::create_directory(invalid));
        std::ofstream(invalid / "enabled.txt") << '1';
        // A still-enabled client must retire before its disabled provider.
        check(std::filesystem::remove(service / "enabled.txt"));
        check(reload(nullptr) == ERROR_SUCCESS); call(); call();
        check(std::filesystem::remove(invalid / "enabled.txt") && std::filesystem::remove(invalid));
        std::ofstream(service / "enabled.txt") << '1';

        // Keep work in the adapter's queue while only CoreProbe changes instance.
        const auto peer = directory / "Mods" / "QueuePeer";
        std::filesystem::create_directories(peer / "Scripts");
        std::ofstream(peer / "enabled.txt") << "1";
        std::ofstream(peer / "Scripts" / "main.lua") << R"lua(
            local submitted = false
            fdk.on("update", function()
                if not submitted and fdk.read_mod_snapshot("CoreProbe", "stage", 1) then
                    submitted = true
                    assert(fdk.invoke("game.console_enqueue","CoreProbe","print('expired target')") == 3)
                end
            end)
        )lua";
        const auto write = [&](const char *body) {
            std::ofstream output(scripts / "main.lua");
            output << body;
            check(output.good());
        };
        write(R"lua(
            fdk.on("update", function()
                fdk.publish_mod_snapshot("stage",1,"ready")
                assert(fdk.invoke("game.console_enqueue","CoreProbe","print('current job')") == 1)
                assert(fdk.invoke("game.console_enqueue","QueuePeer","print('expired sender')") == 2)
                assert(fdk.request_self_reload())
            end)
        )lua");
        check(reload(nullptr) == ERROR_SUCCESS); call(); call();
        // The refresh restored both owners. Disable both at the next refresh.
        check(std::filesystem::remove(client / "enabled.txt"));
        check(std::filesystem::remove(service / "enabled.txt"));
        write(R"lua(
            local ticks = 0
            fdk.on("update", function()
                ticks = ticks + 1
                if ticks ~= 3 then return end
                for id=2,3 do
                    local phase, status, message = fdk.invoke("game.console_result",id)
                    assert(phase == 2 and status ~= 0 and message:find("instance"))
                end
                print("expired jobs cancelled")
                assert(fdk.request_self_reload())
            end)
        )lua");
        call(); call(); call();
        // An external refresh already outstanding at the tick boundary wins.
        write(R"lua(
            print("overlap started")
            local ticks = 0
            fdk.on("update", function()
                ticks = ticks + 1
                if ticks == 5 then assert(fdk.reload_status() == "failed") end
                if ticks == 1 or ticks == 5 then assert(fdk.request_self_reload()) end
                if ticks == 3 then
                    assert(fdk.reload_status() == "failed")
                    print("failure retained")
                    assert(fdk.request_self_reload())
                end
                if ticks == 4 then assert(fdk.reload_status() == "queued") end
                if ticks == 6 then
                    print("rename retained")
                    assert(fdk.reload_status() == "queued")
                end
                if ticks == 7 then
                    assert(fdk.reload_status() == "failed")
                    print("discovery failure retained")
                    assert(fdk.request_self_reload())
                end
            end)
            fdk.on("stop", function()
                assert(not pcall(fdk.call, "game.request_reload"))
                assert(not pcall(fdk.invoke, "game.console_enqueue", "CoreProbe", "print('late')"))
                print("overlap stopped")
            end)
        )lua");
        check(reload(nullptr) == ERROR_SUCCESS); call(); call();
        write("print('rejected once'); error('controlled candidate failure')");
        check(reload(nullptr) == ERROR_SUCCESS); call(); call();
        write("print('unexpected startup')");
        const auto current = scripts.parent_path();
        const auto temporary = current.parent_path() / "Renaming";
        const auto renamed = current.parent_path() / "coreprobe";
        check(!std::filesystem::exists(temporary));
        std::filesystem::rename(current, temporary);
        std::filesystem::rename(temporary, renamed);
        // Even a different mod must not enter startup or publish an asset
        // layer under a new spelling when this refresh is refused.
        std::ofstream(peer / "Scripts" / "main.lua") << "print('unexpected peer startup')";
        check(reload(nullptr) == ERROR_SUCCESS); call();
        std::ofstream(peer / "Scripts" / "main.lua") << "-- idle fixture";
        std::filesystem::rename(renamed, temporary);
        std::filesystem::rename(temporary, current);
        call();
        // The fixture owns this isolated Mods directory. A refresh failure
        // during enumeration must consume the pending self-reload as well.
        const auto unavailable = directory / "Unavailable";
        check(!std::filesystem::exists(unavailable));
        std::filesystem::rename(directory / "Mods", unavailable);
        const auto requested = reload(nullptr);
        call();
        std::filesystem::rename(unavailable, directory / "Mods");
        check(requested == ERROR_SUCCESS);
        call();
        check(stop(nullptr) == ERROR_SUCCESS); call();
        check(detach(nullptr) == ERROR_SUCCESS); call(); call();
        check(native_calls == 21);
        check(!std::memcmp(reinterpret_cast<void *>(contract->image_base + contract->frame_rva),
                           contract->original_body.data(), contract->original_body.size()));
        std::ifstream log(directory / "FDKss.log");
        const std::string contents{std::istreambuf_iterator<char>(log), std::istreambuf_iterator<char>()};
        if (occurrences(contents, "core-start") != 2 || occurrences(contents, "core-stop") != 2 ||
            occurrences(contents, "updated mod list") != 1 ||
            occurrences(contents, "client started") != 2 || occurrences(contents, "client stopped") != 2 ||
            occurrences(contents, "service stopped") != 2 ||
            occurrences(contents, "unloading: required mod ZService was disabled") != 1 ||
            occurrences(contents, "missing or disabled required mod ZService") != 1 ||
            contents.find("client stopped") > contents.find("service stopped") ||
            contents.rfind("client stopped") > contents.rfind("service stopped") ||
            occurrences(contents, "skipped: use letters, digits, underscores or hyphens in mod names") != 1 ||
            occurrences(contents, "core-update") != 5 || occurrences(contents, "stack traceback") != 1 ||
            occurrences(contents, "current job") != 1 || contents.find("expired sender") != contents.npos ||
            contents.find("expired target") != contents.npos || occurrences(contents, "expired jobs cancelled") != 1 ||
            occurrences(contents, "overlap started") != 1 || occurrences(contents, "overlap stopped") != 1 ||
            occurrences(contents, "rejected once") != 1 || occurrences(contents, "[CoreProbe] failure retained") != 1 ||
            occurrences(contents, "discovery failure retained") != 1 ||
            occurrences(contents, "rename retained") != 1 || contents.find("unexpected startup") != contents.npos ||
            contents.find("unexpected peer startup") != contents.npos ||
            contents.find("complete original body verified") == contents.npos) {
            std::cerr << contents; return 1;
        }
        std::cout << "Framework core platform and extension isolation passed\n";
        return 0;
    } catch (const std::exception &error) { std::cerr << error.what() << '\n'; return 1; }
}
