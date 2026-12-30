#include "fdkss/api.h"
#include <algorithm>
#include <array>
#include <bit>
#if defined(_WIN32)
#include <xmmintrin.h>
#endif
#include <cstdint>
#include <cstring>
#include <cmath>
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>
#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif
namespace fs = std::filesystem;
void require(bool value, const char *message) {
    if (!value) throw std::runtime_error(message);
}
struct Fixture {
    fs::path root = fs::temp_directory_path() /
        ("fdkss-test-" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    fdkss_runtime *runtime{};
    std::vector<std::string> logs;
    ~Fixture() {
        if (runtime) fdkss_destroy(runtime);
        std::error_code ignored;
        fs::remove_all(root, ignored);
    }
    void script(const char *name, const char *source, bool enabled = true) {
        const auto directory = root / name;
        fs::create_directories(directory / "Scripts");
        std::ofstream(directory / "Scripts" / "main.lua") << source;
        if (enabled) std::ofstream(directory / "enabled.txt") << "1";
    }
    static void FDKSS_CALL logger(void *user, const char *mod, const char *message) {
        static_cast<Fixture *>(user)->logs.push_back(std::string(mod) + ":" + message);
    }
    static int FDKSS_CALL native(void *user, const char *input, char *out, size_t capacity) {
        auto *fixture = static_cast<Fixture *>(user);
        require(fdkss_tick(fixture->runtime, 0.1) == FDKSS_REENTRANT, "native reentry was allowed");
        const int count = std::snprintf(out, capacity, "echo:%s", input);
        return count < 0 || static_cast<size_t>(count) >= capacity;
    }
    void create() {
        fs::create_directories(root);
        const auto path = root.u8string();
        require(fdkss_create(reinterpret_cast<const char *>(path.c_str()), logger, this, &runtime) == FDKSS_OK,
                "create failed");
    }
    size_t matches(const std::string &message) const {
        return static_cast<size_t>(std::count(logs.begin(), logs.end(), message));
    }
};
#if defined(_WIN32)
struct ByteLock {
    HANDLE file;
    OVERLAPPED region{};
    explicit ByteLock(const fs::path &path, DWORD offset = 0)
        : file(CreateFileW(path.c_str(), GENERIC_READ | GENERIC_WRITE,
              FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_EXISTING, 0, nullptr)) {
        require(file != INVALID_HANDLE_VALUE, "open lock fixture");
        region.Offset = offset;
        if (!LockFileEx(file, LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY, 0, 1, 0, &region)) {
            CloseHandle(file);
            throw std::runtime_error("lock fixture byte");
        }
    }
    ByteLock(const ByteLock &) = delete;
    ByteLock &operator=(const ByteLock &) = delete;
    ~ByteLock() {
        UnlockFileEx(file, 0, 1, 0, &region);
        CloseHandle(file);
    }
};
#endif
void test_locked_requirements() {
#if defined(_WIN32)
    Fixture f;
    f.script("Good", "print('ok')");
    f.script("Locked", "print('unwanted startup')");
    const auto declaration = f.root / "Locked" / "fdkss.requires";
    std::ofstream(declaration) << "Unavailable";
    f.create();
    {
        ByteLock lock(declaration);
        require(fdkss_start(f.runtime) == FDKSS_OK && f.matches("Good:ok") == 1 &&
                !f.matches("Locked:unwanted startup") && fdkss_reload(f.runtime, "Locked") == FDKSS_ERROR &&
                !f.matches("Locked:unwanted startup") &&
                std::string(fdkss_last_error(f.runtime)).find("fdkss.requires") != std::string::npos,
                "locked declaration treated as empty");
    }
    require(fdkss_reload(f.runtime, "Locked") == FDKSS_ERROR &&
            std::string(fdkss_last_error(f.runtime)).find("Unavailable") != std::string::npos,
            "missing requirement hidden after unlocking");
#endif
}

void test_locked_provider_script() {
#if defined(_WIN32)
    Fixture f;
    f.script("Empty", "");
    f.script("Client", R"lua(
        print('entered')
        local _, _, id = fdk.read_mod_snapshot('Zulu', 'ready', 1)
        function same()
            local value, rev, current = fdk.read_mod_snapshot('Zulu', 'ready', 1)
            return value == 'live' and rev == 1 and current == id
        end
        assert(same())
    )lua");
    std::ofstream(f.root / "Client" / "fdkss.requires") << "Zulu";
    const auto script = f.root / "Zulu" / "Scripts" / "main.lua";
    const auto body = std::string(65536, ' ') +
        "fdk.publish_mod_snapshot('ready',1,'live'); fdk.on('stop',function() print('retired') end)";
    f.script("Zulu", body.c_str());
    f.create();
    {
        ByteLock lock(script);
        require(fdkss_start(f.runtime) == FDKSS_OK && f.matches("Empty:loaded") == 1 &&
                !f.matches("Zulu:loaded") && !f.matches("Client:entered") &&
                f.matches("Client:required mod Zulu failed to load") == 1,
                "unreadable script committed as empty during startup");
    }
    require(fdkss_reload(f.runtime, "Zulu") == FDKSS_OK && fdkss_reload(f.runtime, "Client") == FDKSS_OK,
            "provider recovery after unlocking");
    const auto run = [&](const char *name, const char *query) {
        char result[96]{};
        require(fdkss_execute(f.runtime, name, query, result, sizeof(result)) == FDKSS_OK, "query locked mod");
        return std::string(result);
    };
    for (DWORD offset : {0u, 65536u}) {
        ByteLock lock(script, offset);
        require(fdkss_reload(f.runtime, "Zulu") == FDKSS_ERROR &&
                std::string(fdkss_last_error(f.runtime)).find("Scripts/main.lua") != std::string::npos &&
                run("Client", "return same()") == "true", "explicit reload accepted an incomplete script");
        for (auto name : {"Client", "Zulu"})
            require(run(name, "return fdk.request_self_reload()") == "true", "queue locked provider");
        require(fdkss_tick(f.runtime, .01) == FDKSS_OK && run("Client", "return same()") == "true" &&
                run("Client", "return fdk.reload_status()") == "failed" &&
                run("Zulu", "return fdk.reload_status()") == "failed" &&
                f.matches("Client:entered") == 1 && !f.matches("Zulu:retired"),
                "queued reload replaced a locked provider or its client");
    }
    require(fdkss_tick(f.runtime, .01) == FDKSS_OK && run("Client", "return same()") == "true" &&
            fdkss_reload(f.runtime, "Zulu") == FDKSS_OK && run("Client", "return same()") == "false" &&
            f.matches("Zulu:retired") == 1, "unlocked script retried or failed to replace");
#endif
}

void test_startup_rename() {
    Fixture f;
    f.script("First", "assert(fdk.call('test.rename') == 'renamed')");
    f.script("Zulu", "print('provider')");
    f.script("Consumer", "print('unwanted client')");
    std::ofstream(f.root / "Consumer" / "fdkss.requires") << "Zulu\n";
    const bool distinct = !fs::exists(f.root / "zulu");
#if defined(_WIN32)
    // Windows directory symlinks can require administrative privileges.
    if (distinct) return;
#endif
    if (distinct) f.script("zulu", "print('sibling')");
    auto change = +[](void *user, const char *, char *out, size_t size) -> int {
        const auto &path = static_cast<Fixture *>(user)->root;
        const bool sibling = fs::exists(path / "zulu") && !fs::equivalent(path / "Zulu", path / "zulu");
        fs::rename(path / "Zulu", path / "Temporary");
        if (sibling) fs::create_directory_symlink(path / "zulu", path / "Zulu");
        else fs::rename(path / "Temporary", path / "zulu");
        std::snprintf(out, size, "renamed");
        return 0;
    };
    f.create();
    require(fdkss_register_native(f.runtime, "test.rename", change, &f) == FDKSS_OK &&
            fdkss_start(f.runtime) == FDKSS_OK && f.matches("First:loaded") == 1 &&
            f.matches("Zulu:provider") == 0 && f.matches("Zulu:sibling") == 0 &&
            f.matches("Consumer:unwanted client") == 0 && f.matches("zulu:sibling") == (distinct ? 1u : 0u),
            "provider entered under a stale folder spelling after discovery");
}

void test_required_mod_order() {
    Fixture f;
    constexpr auto service = R"lua(
        fdk.on('start', function() fdk.publish_mod_snapshot('ready', 1, 'live'); print('started') end)
        fdk.on('update', function() print('updated') end)
        fdk.on('stop', function() print('stopped') end)
    )lua";
    f.script("Zulu", service);
    f.script("Middle", service);
    f.script("Client", R"lua(
        assert(fdk.read_mod_snapshot('Zulu', 'ready', 1) == 'live')
        fdk.on('start', function() fdk.publish_mod_snapshot('ready', 1, 'client'); print('started') end)
        fdk.on('update', function() print('updated') end)
        fdk.on('stop', function()
            assert(fdk.read_mod_snapshot('Zulu', 'ready', 1) == 'live')
            print('stopped')
        end)
    )lua");
    f.script("Alpha", R"lua(
        assert(fdk.read_mod_snapshot('Client', 'ready', 1) == 'client')
        print('started')
        fdk.on('update', function() print('updated') end)
        fdk.on('stop', function()
            assert(fdk.read_mod_snapshot('Client', 'ready', 1) == 'client')
            print('stopped')
        end)
    )lua");
    std::ofstream(f.root / "Alpha" / "fdkss.requires", std::ios::binary)
        << "\xef\xbb\xbf" " # header\r\n  Client\t\r\n\nZulu";
    std::ofstream(f.root / "Client" / "fdkss.requires") << "Zulu\n";
    std::ofstream(f.root / "Middle" / "fdkss.requires") << "";
    f.create();
    require(fdkss_start(f.runtime) == FDKSS_OK && fdkss_tick(f.runtime, .01) == FDKSS_OK,
            "provider startup or update failed");
    require(fdkss_unload(f.runtime, "Zulu") == FDKSS_ERROR &&
            std::string(fdkss_last_error(f.runtime)).find("required by Client") != std::string::npos,
            "removed a provider while in use");
    require(fdkss_destroy(f.runtime) == FDKSS_OK, "provider shutdown");
    f.runtime = nullptr;
    std::erase_if(f.logs, [](const auto &line) { return line.ends_with(":loaded"); });
    require(f.logs == std::vector<std::string>{
        "Middle:started", "Zulu:started", "Client:started", "Alpha:started",
        "Middle:updated", "Zulu:updated", "Client:updated", "Alpha:updated",
        "Alpha:stopped", "Client:stopped", "Zulu:stopped", "Middle:stopped"},
        "dependency lifecycle order or snapshot visibility");
}

void test_required_mod_failures() {
    Fixture f;
    const auto blocked = [&](const char *name, const std::string &rule) {
        f.script(name, "print('unwanted startup')");
        std::ofstream(f.root / name / "fdkss.requires", std::ios::binary) << rule;
    };
    f.script("Good", "print('ok')");
    f.script("Disabled", "print('unwanted startup')", false);
    f.script("Broken", "error('provider startup failed')");
    blocked("Depends", "Broken");
    blocked("Downstream", "Depends");
    blocked("Case", "good");
    blocked("Absent", "Missing");
    blocked("DisabledClient", "Disabled");
    blocked("Self", "Self");
    blocked("Left", "Right");
    blocked("Right", "Left");
    blocked("Indirect", "Right");
    blocked("Other", "Left\nAbsent");
    blocked("Duplicate", "Good\n\tGood");
    blocked("Traversal", "../Good");
    blocked("Invalid", "Good\rGood");
    blocked("Control", std::string("Good\0", 5));
    blocked("Long", std::string(16385, ' '));
    std::string many;
    for (int i = 0; i != 129; ++i) many += "P" + std::to_string(i) + "\n";
    blocked("Many", many);
    f.script("Directory", "print('unwanted startup')");
    fs::create_directory(f.root / "Directory" / "fdkss.requires");
    f.create();
    size_t count = 0;
    require(fdkss_start(f.runtime) == FDKSS_OK && fdkss_mod_count(f.runtime, &count) == FDKSS_OK &&
            count == 1 && f.matches("Good:ok") == 1 &&
            std::none_of(f.logs.begin(), f.logs.end(), [](const auto &s) { return s.ends_with(":unwanted startup"); }),
            "ran blocked code or stopped an unrelated mod");
    const auto diagnostic = [&](const std::string &prefix) {
        return std::any_of(f.logs.begin(), f.logs.end(), [&](const auto &s) { return s.starts_with(prefix); });
    };
    require(diagnostic("Depends:required mod Broken failed") && diagnostic("Downstream:required mod Depends failed") &&
            diagnostic("Case:missing or disabled required mod good") && diagnostic("Absent:missing or disabled required mod Missing") &&
            diagnostic("DisabledClient:missing or disabled required mod Disabled") &&
            diagnostic("Self:dependency cycle") && diagnostic("Left:dependency cycle") &&
            diagnostic("Right:dependency cycle") && diagnostic("Indirect:dependency cycle") &&
            diagnostic("Other:required mod Absent") && diagnostic("Directory:fdkss.requires must be") &&
            diagnostic("Duplicate:fdkss.requires line 2: duplicate provider") &&
            diagnostic("Long:fdkss.requires exceeds") && diagnostic("Many:fdkss.requires line 129:") &&
            diagnostic("Control:fdkss.requires line 1:") && diagnostic("Invalid:fdkss.requires line 1:") &&
            diagnostic("Traversal:fdkss.requires line 1:"), "missing requirement diagnosis");
}

void test_required_mod_replacement() {
    Fixture f;
    constexpr auto client = R"lua(
        local data, revision, provider = fdk.read_mod_snapshot('Zulu', 'ready', 1)
        assert(data and revision == 1 and provider)
        at_start = provider
        print('read '..data)
        fdk.on('stop', function() print('client stop') end)
    )lua";
    const auto service = [&](const char *value) {
        const auto source = std::string("fdk.publish_mod_snapshot('ready', 1, '") + value + "'); print('published')";
        f.script("Zulu", source.c_str());
    };
    const auto needs = [&](const char *name, const char *provider) {
        std::ofstream(f.root / name / "fdkss.requires") << provider;
    };
    const auto run = [&](const char *name, const char *script) {
        char text[256]{};
        require(fdkss_execute(f.runtime, name, script, text, sizeof(text)) == FDKSS_OK, "query running mod");
        return std::string(text);
    };
    const auto queue = [&](const char *name) {
        require(run(name, "return fdk.request_self_reload()") == "true", "queue replacement");
    };
    const auto tick = [&] { require(fdkss_tick(f.runtime, .01) == FDKSS_OK, "reload tick"); };
    const auto current = "local _,_,id=fdk.read_mod_snapshot('Zulu','ready',1); return id==at_start";
    f.script("Alpha", client);
    needs("Alpha", "Zulu");
    service("first");
    f.create();
    require(fdkss_start(f.runtime) == FDKSS_OK && f.matches("Alpha:read first") == 1, "client before provider");
    for (bool reverse : {false, true}) {
        queue(reverse ? "Zulu" : "Alpha");
        queue(reverse ? "Alpha" : "Zulu");
        service(reverse ? "third" : "second");
        tick();
        require(run("Alpha", current) == "true", "simultaneous reload read a stale provider");
    }
    require(f.matches("Alpha:client stop") == 2 && f.matches("Alpha:read second") == 1 &&
            f.matches("Alpha:read third") == 1, "client replaced more than once");
    queue("Alpha");
    queue("Zulu");
    f.script("Zulu", "print('reject'); error('retain provider')");
    tick();
    tick();
    require(run("Alpha", current) == "true" && run("Alpha", "return fdk.reload_status()") == "failed" &&
            f.matches("Alpha:client stop") == 2 && f.matches("Zulu:reject") == 1,
            "a failed provider attempt started a new client or retried");
    service("fourth");
    needs("Zulu", "Alpha");
    require(fdkss_reload(f.runtime, "Zulu") == FDKSS_ERROR &&
            std::string(fdkss_last_error(f.runtime)).find("cycle") != std::string::npos &&
            f.matches("Zulu:published") == 3, "cyclic replacement entered startup");
    needs("Zulu", "");
    needs("Alpha", "Missing");
    queue("Alpha");
    require(fdkss_reload(f.runtime, "Alpha") == FDKSS_ERROR && fdkss_unload(f.runtime, "Zulu") == FDKSS_ERROR,
            "failed replacement changed the committed requirements");
    require(fdkss_reload(f.runtime, "Zulu") == FDKSS_OK && run("Alpha", current) == "false",
            "provider-only reload restarted its client or read unrelated edits");
    needs("Alpha", "Zulu");
    tick();
    require(f.matches("Alpha:client stop") == 2 && f.matches("Zulu:published") == 4,
            "failed explicit reload replayed a pending request");
    needs("Alpha", "");
    require(fdkss_reload(f.runtime, "Alpha") == FDKSS_OK && f.matches("Alpha:read fourth") == 1 &&
            fdkss_unload(f.runtime, "Zulu") == FDKSS_OK, "dropping a requirement did not release the provider");
    f.script("Zulu", "print('reintroduced')");
    needs("Zulu", "Alpha");
    require(fdkss_reload(f.runtime, "Zulu") == FDKSS_OK && fdkss_unload(f.runtime, "Alpha") == FDKSS_ERROR,
            "new mod lost its declaration");
    // Both slots change direction. Reordering during iteration must not lose
    // a request or start a candidate twice.
    needs("Zulu", "");
    needs("Alpha", "Zulu");
    f.script("Alpha", "print('reversed')");
    queue("Zulu");
    queue("Alpha");
    tick();
    char first[32]{};
    require(f.matches("Zulu:reintroduced") == 2 && f.matches("Alpha:reversed") == 1 &&
            fdkss_mod_name(f.runtime, 0, first, sizeof(first)) == FDKSS_OK && std::string(first) == "Zulu" &&
            fdkss_unload(f.runtime, "Zulu") == FDKSS_ERROR, "lost the reversed provider relationship");
}


void test_startup_names() {
    for (const auto &invalid : {fs::path(u8"Z_\u6D4B\u8BD5"), fs::path(u8"A_\u6D4B\u8BD5"), fs::path("Z Bad")}) {
        Fixture f;
        f.script("Middle", "assert(fdk.save_new_data('first', 'once')); print('started')");
        const auto bad = f.root / invalid;
        fs::create_directories(bad / "Scripts");
        std::ofstream(bad / "enabled.txt") << '1';
        std::ofstream(bad / "Scripts" / "main.lua") << "print('unexpected startup')";
        f.create();
        require(fdkss_start(f.runtime) == FDKSS_OK, "invalid folder interrupted startup");
        const auto bytes = invalid.u8string();
        const std::string label(bytes.begin(), bytes.end());
        const auto diagnostic = label + ":skipped: use letters, digits, underscores or hyphens in mod names";
        size_t count{};
        require(f.matches(diagnostic) == 1 && !f.logs.empty() && f.logs.front() == diagnostic &&
                f.matches("Middle:started") == 1 && !f.matches(label + ":unexpected startup") &&
                fdkss_mod_count(f.runtime, &count) == FDKSS_OK && count == 1,
                "invalid folder was not diagnosed before the first valid startup");
        fs::remove(f.root / "Middle" / "Data" / "first");
        require(fdkss_reload(f.runtime, "Middle") == FDKSS_OK && f.matches("Middle:started") == 2,
                "unrelated invalid name blocked a healthy reload");
    }
    // A real discovery failure leaves startup retryable, with no side effects.
    Fixture f;
    f.create();
    require(fs::remove(f.root), "test root was not empty");
    require(fdkss_start(f.runtime) == FDKSS_ERROR && fdkss_tick(f.runtime, .01) != FDKSS_OK,
            "failed directory scan left a running runtime");
    f.script("Healthy", "print('started')");
    require(fdkss_start(f.runtime) == FDKSS_OK && f.matches("Healthy:started") == 1,
            "failed directory scan prevented retry");
}

void test_exact_mod_name() {
    Fixture f;
    constexpr auto script = R"lua(
        fdk.on('start', function() print('start') end)
        fdk.on('update', function() print('tick') end)
        fdk.on('stop', function() print('stop') end)
    )lua";
    f.script("Journal", script);
    f.create();
    require(fdkss_start(f.runtime) == FDKSS_OK, "exact-name fixture");
    size_t count{};
    const auto active = [&] {
        require(fdkss_mod_count(f.runtime, &count) == FDKSS_OK, "count loaded mods");
        return count;
    };
    const auto alias = f.root / "journal";
    const bool insensitive = fs::exists(alias);
    require(fdkss_reload(f.runtime, "journal") == FDKSS_ERROR,
            "a case alias started another copy of Journal");
    if (insensitive)
        require(std::strstr(fdkss_last_error(f.runtime), "exact") != nullptr, "missing spelling diagnostic");
    require(active() == 1 && f.matches("Journal:start") == 1 && f.matches("journal:start") == 0 &&
            f.matches("Journal:stop") == 0, "a refused name ran startup or stopped the original");
    require(fdkss_tick(f.runtime, .01) == FDKSS_OK && f.matches("Journal:tick") == 1 &&
            f.matches("journal:tick") == 0, "duplicate delivery after case refusal");
    require(fdkss_reload(f.runtime, "Journal") == FDKSS_OK && active() == 1 &&
            f.matches("Journal:start") == 2 && f.matches("Journal:stop") == 1, "exact replacement changed");
    require(fdkss_unload(f.runtime, "Journal") == FDKSS_OK && active() == 0, "exact unload failed");
    require(fdkss_reload(f.runtime, "journal") == FDKSS_ERROR && active() == 0 &&
            f.matches("journal:start") == 0, "a case alias was admitted as a new mod");
    require(fdkss_reload(f.runtime, "Journal") == FDKSS_OK && active() == 1, "exact fresh load");
    if (insensitive) {
        // A checked-out folder can change its spelling while the first instance is still alive.
        fs::rename(f.root / "Journal", f.root / "Renaming");
        fs::rename(f.root / "Renaming", alias);
        require(fdkss_reload(f.runtime, "journal") == FDKSS_ERROR && active() == 1 &&
                !f.matches("journal:start"), "case-only rename duplicated the loaded mod");
        require(fdkss_unload(f.runtime, "Journal") == FDKSS_OK &&
                fdkss_reload(f.runtime, "journal") == FDKSS_OK && active() == 1, "unload before rename");
    } else {
        f.script("journal", script);
        require(!fs::equivalent(f.root / "Journal", alias) &&
                fdkss_reload(f.runtime, "journal") == FDKSS_OK && active() == 2, "distinct case-sensitive mod rejected");
        require(fdkss_tick(f.runtime, .01) == FDKSS_OK && f.matches("Journal:tick") == 2 &&
                f.matches("journal:tick") == 1, "distinct mods did not both update");
        const auto stops = f.matches("Journal:stop");
        fs::rename(f.root / "Journal", f.root / "Absent");
        require(fdkss_reload(f.runtime, "journal") == FDKSS_OK && active() == 2 &&
                f.matches("journal:start") == 2 && f.matches("Journal:stop") == stops,
                "missing sibling blocked the surviving case-sensitive name");
    }
}

void test_case_link() {
#if !defined(_WIN32)
    Fixture f;
    f.script("Journal", "print('started')");
    if (fs::exists(f.root / "journal")) return;
    fs::create_directory_symlink(f.root / "Journal", f.root / "journal");
    f.create();
    require(fdkss_start(f.runtime) == FDKSS_OK, "linked folder fixture");
    size_t count{};
    require(fdkss_mod_count(f.runtime, &count) == FDKSS_OK && count == 1 &&
            f.matches("Journal:started") == 1 && !f.matches("journal:started"), "linked alias duplicated startup");
    require(fdkss_reload(f.runtime, "journal") == FDKSS_ERROR && !f.matches("journal:started"),
            "linked alias entered startup during reload");
    // A broken, unrelated directory must not enter selective discovery.
    fs::create_directory_symlink("Loop", f.root / "Loop");
    require(fdkss_reload(f.runtime, "Journal") == FDKSS_OK && f.matches("Journal:started") == 2,
            "unrelated link blocked a healthy mod");
#endif
}

void test_self_reload() {
    Fixture f;
    f.script("Journal", R"lua(
        assert(fdk.reload_status() == 'inactive' and not pcall(fdk.request_self_reload))
        ticks = 0
        fdk.on('start', function()
            assert(not pcall(fdk.request_self_reload))
            fdk.publish_mod_snapshot('state', 1, 'prior')
            print('old started')
        end)
        fdk.on('stop', function()
            assert(fdk.reload_status() == 'inactive' and not pcall(fdk.request_self_reload))
            print('old stopped')
        end)
        fdk.on('update', function()
            ticks = ticks + 1
            if ticks == 1 then
                assert(fdk.request_self_reload())
                assert(not fdk.request_self_reload())
                fdk.send_mod_event('notice', 1, 'still current')
                print('queued within update')
            end
        end)
        fdk.on('update', function() print('old update finished') end)
    )lua");
    f.script("Peer", R"lua(
        fdk.on('start', function() print('peer started') end)
        fdk.on('stop', function() print('peer stopped') end)
        fdk.on('update', function() print('peer tick') end)
        fdk.on('mod.Journal.notice.1', function(payload) print(payload) end)
    )lua");
    f.create();
    require(fdkss_start(f.runtime) == FDKSS_OK, "reload fixture");
    const auto query = [&](const char *source) {
        char result[256]{};
        require(fdkss_execute(f.runtime, "Journal", source, result, sizeof(result)) == FDKSS_OK, "self-reload query");
        return std::string(result);
    };
    const auto sample = [&] {
        require(fdkss_tick(f.runtime, .1) == FDKSS_OK, "self-reload tick");
    };
    const auto identity = [&] {
        return query("local _,_,id=fdk.read_mod_snapshot('Journal','state',1); assert(id); return id");
    };
    const auto old = identity();
    const auto old_id = std::stoull(old);
    require(fdkss_mod_alive(f.runtime, old_id), "no initial owner");
    require(query("return fdk.reload_status(), pcall(fdk.request_self_reload, 'Peer') and 1 or 0") == "idle\t0" &&
            query("return pcall(fdk.reload_status, true) and 1 or 0") == "0", "argument validation");
    sample();
    require(f.matches("Journal:queued within update") == 1 && f.matches("Journal:old update finished") == 1 &&
            query("return fdk.reload_status()") == "queued", "request ran during callback");
    require(fdkss_tick(f.runtime, -1) == FDKSS_INVALID_ARGUMENT && query("return fdk.reload_status()") == "queued",
            "invalid tick consumed pending request");
    f.script("Journal", R"lua(
        fdk.on('start', function()
            print('candidate starting')
            error('deliberate replacement failure')
        end)
        fdk.on('stop', function() print('candidate stopped') end)
    )lua");
    sample();
    require(query("return fdk.reload_status(), ticks") == "failed\t2" && identity() == old &&
            fdkss_mod_alive(f.runtime, old_id) &&
            f.matches("Journal:old stopped") == 0 && f.matches("Journal:candidate stopped") == 1 &&
            f.matches("Peer:still current") == 1, "failed replacement lost old state or messages");
    sample();
    require(f.matches("Journal:candidate starting") == 1 && query("return ticks") == "3",
            "failed replacement automatically retried");
    require(query("fdk.delay(.01, function() print('expired timer') end); "
                  "fdk.send_mod_event('notice',1,'expired event'); return fdk.request_self_reload()") == "true",
            "could not queue corrected replacement");
    f.script("Journal", R"lua(
        fdk.on('start', function()
            fdk.publish_mod_snapshot('state',1,'new')
            print('new started')
        end)
        fdk.on('update', function() print('new tick') end)
        fdk.on('stop', function() print('new stopped') end)
    )lua");
    sample();
    require(query("return fdk.reload_status(), ticks == nil") == "idle\ttrue" && identity() != old &&
            f.matches("Journal:old stopped") == 1 && f.matches("Journal:new started") == 1 &&
            f.matches("Journal:new tick") == 1 && f.matches("Peer:expired event") == 0 &&
            f.matches("Journal:expired timer") == 0, "replaced instance leaked into its successor");
    const auto fresh_id = std::stoull(identity());
    require(!fdkss_mod_alive(f.runtime, old_id) && fdkss_mod_alive(f.runtime, fresh_id) &&
            fdkss_emit_mod_values(f.runtime, old_id, "late", nullptr, 0) == FDKSS_INVALID_ARGUMENT &&
            fdkss_emit_mod_values(f.runtime, fresh_id, "late", nullptr, 0) == FDKSS_OK,
            "directed work reached a retired owner");
    require(query("return fdk.request_self_reload()") == "true" && fdkss_reload(f.runtime, "Journal") == FDKSS_OK,
            "explicit replacement of queued instance");
    sample();
    require(f.matches("Journal:new started") == 2 && f.matches("Journal:new stopped") == 1,
            "queued operation reached explicit replacement");
    require(!fdkss_mod_alive(f.runtime, fresh_id), "explicit replacement kept an old owner");
    require(query("return fdk.request_self_reload()") == "true", "request before disable");
    fs::remove(f.root / "Journal/enabled.txt");
    sample();
    require(query("return fdk.reload_status()") == "failed" && f.matches("Journal:new started") == 2,
            "disabled marker admitted candidate");
    require(query("return fdk.request_self_reload()") == "true" && fdkss_unload(f.runtime, "Journal") == FDKSS_OK,
            "unload pending instance");
    sample();
    require(f.matches("Journal:new stopped") == 2 && f.matches("Journal:new started") == 2 &&
            f.matches("Peer:peer started") == 1 && !f.matches("Peer:peer stopped") &&
            f.matches("Peer:peer tick") == 7, "self-reload disrupted peer or survived unload");
}

void test_reload_boundaries() {
    Fixture f;
    constexpr auto initial = R"lua(
        fdk.on('start', function() print('original start') end)
        fdk.on('stop', function() print('original stop') end)
        fdk.on('swap', function()
            assert(fdk.request_self_reload())
            print('queued')
        end)
    )lua";
    f.script("A", initial);
    f.script("B", initial);
    f.create();
    require(fdkss_start(f.runtime) == FDKSS_OK, "simultaneous reload fixture");
    const auto request = [&] {
        require(fdkss_emit(f.runtime, "swap", "") == FDKSS_OK, "emit shared request");
    };
    const auto tick = [&] {
        require(fdkss_tick(f.runtime, 0) == FDKSS_OK, "pending reload tick");
    };
    request();
    require(f.matches("A:queued") == 1 && f.matches("B:queued") == 1, "requests not independent");
    fdkss_status status = FDKSS_OK;
    std::thread other([&] { status = fdkss_tick(f.runtime, .25); });
    other.join();
    require(status == FDKSS_WRONG_THREAD, "foreign owner consumed reload");
    f.script("A", "print('rejected'); error('stop here')");
    require(fdkss_reload(f.runtime, "A") == FDKSS_ERROR &&
            std::strstr(fdkss_last_error(f.runtime), "previous mod retained") != nullptr,
            "explicit failure was hidden");
    f.script("A", initial);
    tick();
    char response[128]{};
    require(fdkss_execute(f.runtime, "A", "return fdk.reload_status()", response, sizeof(response)) == FDKSS_OK &&
            std::string(response) == "failed" && f.matches("A:rejected") == 1 &&
            f.matches("A:original start") == 1 && f.matches("A:original stop") == 0 &&
            f.matches("B:original start") == 2 && f.matches("B:original stop") == 1,
            "explicit failure consumed a peer request or automatically retried");
    request();
    f.script("B", "print('rejected'); error('invalid B')");
    tick();
    tick();
    require(f.matches("A:original start") == 2 && f.matches("A:original stop") == 1 &&
            f.matches("B:original start") == 2 && f.matches("B:original stop") == 1 &&
            f.matches("B:rejected") == 1 && f.matches("B:reload failed; previous mod retained (see log)") == 1,
            "same tick attempts did not isolate a failed candidate");
    request();
    require(fdkss_destroy(f.runtime) == FDKSS_OK, "shutdown with pending requests");
    f.runtime = nullptr;
    require(f.matches("A:original stop") == 2 && f.matches("B:original stop") == 2 &&
            f.matches("A:original start") == 2 && f.matches("B:rejected") == 1, "work ran at shutdown");
}

void test_mod_data() {
    Fixture f;
    f.script("First", "");
    f.script("Second", "");
    f.create();
    require(fdkss_start(f.runtime)==FDKSS_OK,"data fixture start");
    char response[256]{};
    const auto run=[&](const char *mod,const char *code) {
        require(fdkss_execute(f.runtime,mod,code,response,sizeof(response))==FDKSS_OK,"mod data Lua execution");
        return std::string(response);
    };
    require(run("First",R"lua(
        assert(#fdk.list_data()==0 and not pcall(fdk.list_data,"../Second"))
        assert(fdk.read_data("Field loadout.json")==nil)
        local bytes=string.rep("a\0b\n",16384)
        assert(fdk.save_new_data("Field loadout.json",bytes))
        assert(not fdk.save_new_data("Field loadout.json","replacement"))
        assert(fdk.read_data("Field loadout.json")==bytes)
        assert(fdk.save_new_data("empty","") and fdk.read_data("empty")=="")
        for _,bad in ipairs({"../other","x/y","a:b","CON.json","nul .txt","bad.","a\0b",".pending"}) do
            assert(not pcall(fdk.save_new_data,bad,"x") and not pcall(fdk.read_data,bad))
        end
        assert(not pcall(fdk.save_new_data,"large",bytes.."x"))
        return true
    )lua")=="true","bounded create-only mod data");
    require(run("First",R"lua(
        local decode=fdk.decode_json
        local data=decode([[{"text":"a\u0000\ud83d\ude00","nil":null,"rows":[null,false,0],
                            "min":-9223372036854775808,"max":9223372036854775807,"real":1.25}]])
        assert(data.text=="a\0"..utf8.char(0x1f600) and data['nil']==fdk.json_null and data.missing==nil)
        assert(data.rows[1]==fdk.json_null and not data.rows[2] and #data.rows==3)
        assert(data.min==math.mininteger and data.max==math.maxinteger and data.real==1.25)
        assert(decode(string.rep(' ',65532)..'null')==fdk.json_null)
        for _,bad in ipairs({'', '1 2', 'NaN', '1e999', '9223372036854775808','18446744073709551616',
                             '[1,]', '{"a":null,"a":0}', '"\255"', '"x'..string.char(0)..'"',
                             string.rep('[',66)..'0'..string.rep(']',66),string.rep(' ',65537)}) do
            assert(not pcall(decode,bad),bad)
        end
        return not pcall(decode,4) and not pcall(decode,'null',0)
    )lua")=="true","strict bounded mod JSON with exact integers and preserved nulls");
    require(run("First",R"lua(
        local encode,decode=fdk.encode_json,fdk.decode_json
        local array=fdk.json_array()
        assert(encode(array)=='[]' and encode({})=='{}' and encode(nil)=='null')
        array[1],array[2]=fdk.json_null,true
        assert(encode(array)=='[null,true]' and encode({3,4})=='[3,4]')
        local message='tab\t\0quote" slash\\ '..utf8.char(0x1f600)
        local object={z=math.maxinteger,a=math.mininteger,float=-0.0,text=message,array=array}
        local text=encode(object)
        local read=decode(text)
        assert(text==encode({array=array,text=message,float=-0.0,a=math.mininteger,z=math.maxinteger}))
        assert(text:match('^{"a":%-9223372036854775808,"array":'))
        assert(read.a==math.mininteger and read.z==math.maxinteger and read.text==message
               and math.type(read.float)=='float' and 1/read.float==-math.huge and read.array[1]==fdk.json_null)
        local child={value=7}
        assert(encode({child,child})=='[{"value":7},{"value":7}]')
        local cyclic={};cyclic.self=cyclic
        local deep=0;for i=1,64 do deep={deep} end
        assert(#encode(deep)==129 and #encode(string.rep('x',65534))==65536)
        for _,bad in ipairs({math.huge,0/0,{[2]=true},{[1]=false,key="mixed"},{[false]='bad'},cyclic,
                             {deep},"\255",string.rep('x',65535),string.rep('\0',10923),function() end,
                             setmetatable({},{__pairs=function() error('unexpected dispatch') end})}) do
            assert(not pcall(encode,bad),'invalid JSON input accepted')
        end
        array.flag=true
        return not pcall(encode,array) and not pcall(encode) and not pcall(fdk.json_array,1)
    )lua")=="true","stable JSON encoding, explicit empty arrays and bounded unsupported values");
    require(run("Second","return fdk.read_data('Field loadout.json'),fdk.save_new_data('Field loadout.json','second')")==
            "nil\ttrue","separate data directories");
    const auto directory=f.root/"First"/"Data";
    fs::create_directory(directory/"not-a-file");
    fs::create_directory(directory/".pending-example");
    std::ofstream(directory/".hidden")<<"private";
    std::ofstream(directory/"unsupported+name")<<"private";
    std::error_code link_error;
    fs::create_symlink(f.root/"Second"/"Data"/"Field loadout.json",directory/"redirected.json",link_error);
    if (!link_error) require(run("First","return (pcall(fdk.read_data,'redirected.json'))")=="false",
                             "redirected mod data is unreadable");
    require(run("First","local names=fdk.list_data(); names[1]='edited'; return table.concat(fdk.list_data(),',')")==
            "Field loadout.json,empty","ordered detached mod filenames");
    require(run("Second","return table.concat(fdk.list_data(),',')")=="Field loadout.json","file listing scoped to calling mod");
    require(fdkss_reload(f.runtime,"First")==FDKSS_OK &&
            run("First","return #fdk.read_data('Field loadout.json')")=="65536","data survives mod reload");
    std::ofstream(f.root/"First"/"Data"/"large",std::ios::binary)<<std::string(65537,'x');
    require(run("First","return (pcall(fdk.read_data,'large'))")=="false","oversized existing file");
    require(run("First","return table.concat(fdk.list_data(),',')")=="Field loadout.json,empty,large",
            "list names independently of file size after reload");
}
void test_mod_snapshots() {
    Fixture f;
    f.script("Provider","assert(fdk.publish_mod_snapshot('health',1,'old')==1)");
    f.script("Consumer","");
    f.create();
    require(fdkss_start(f.runtime)==FDKSS_OK,"snapshot start");
    std::array<char,4> native_bytes{'X','X','X','X'};
    uint64_t instance=0,revision=0;
    size_t bytes=0;
    auto native_read=[&](size_t capacity) {
        return fdkss_read_mod_snapshot(f.runtime,"Provider","health",1,native_bytes.data(),capacity,&bytes,&instance,&revision);
    };
    require(native_read(2)==FDKSS_INVALID_ARGUMENT && native_bytes[0]=='X' && bytes==3 && instance && revision==1,
            "native snapshot short buffer");
    require(native_read(3)==FDKSS_OK && std::string_view(native_bytes.data(),4)=="oldX","native exact snapshot size");
    char output[256]{};
    auto run=[&](const char *mod,const char *code) {
        require(fdkss_execute(f.runtime,mod,code,output,sizeof(output))==FDKSS_OK,"snapshot Lua execution");
        return std::string(output);
    };
    require(run("Consumer",R"lua(
        local read=fdk.read_mod_snapshot
        local value,revision,instance=read('Provider','health',1)
        first_instance=instance
        assert(value=='old' and revision==1 and instance>0 and read('Provider','health',2)==nil)
        assert(fdk.publish_mod_snapshot('health',1,'my copy')==1)
        return read('Consumer','health',1)=='my copy' and read('Provider','health',1)=='old'
    )lua")=="true","isolated snapshot sources");
    require(run("Consumer",R"lua(
        changes={}
        assert(not pcall(fdk.observe_mod_snapshot,'Provider','bad.channel',2,.01,function() end))
        assert(not pcall(fdk.observe_mod_snapshot,'Provider','health',2,0,function() end))
        token=fdk.observe_mod_snapshot('Provider','health',2,.01,function(current,previous,initial)
            changes[#changes+1]={initial=initial,current=current and current.bytes,
                previous=previous and previous.bytes,revision=current and current.revision,
                instance=current and current.instance}
            if current then current.bytes='callback edit'; current.revision=-1 end
        end)
        return #changes
    )lua")=="0","snapshot observer delivered before the first tick");
    const auto sample=[&] { require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"snapshot observer tick"); };
    sample();sample();
    require(run("Consumer","return #changes,changes[1].initial,changes[1].current,changes[1].previous")==
            "1\ttrue\tnil\tnil","initial absence or repeated unchanged callback");
    require(run("Provider",R"lua(
        local put=fdk.publish_mod_snapshot
        assert(put('health',2,'a\0b')==2 and not put('health',1,nil))
        assert(not pcall(put,'bad\0name',1,'') and not pcall(put,'health',0,'x'))
        assert(not pcall(put,'health',1.0,'x') and not pcall(put,'health',1,{}))
        for i=1,15 do put('channel'..i,1,'') end
        assert(not pcall(put,'excess',1,'') and not pcall(put,'health',2,string.rep('x',65537)))
        assert(put('channel1',1,nil) and not put('channel1',1,nil))
        return put('excess',1,string.rep('x',65536))==18
    )lua")=="true","snapshot bounds and withdrawal");
    sample();sample();
    require(run("Consumer","local c=changes[2];return #changes,c.current==string.char(97,0,98),c.previous,c.revision,c.initial")==
            "2\ttrue\tnil\t2\tfalse","new publication snapshot callback");
    f.script("Provider","fdk.publish_mod_snapshot('health',2,'failed');error('reject candidate')");
    require(fdkss_reload(f.runtime,"Provider")==FDKSS_ERROR,"failed snapshot publisher accepted");
    sample();
    require(run("Consumer","return #changes")=="2","failed publisher triggered a snapshot change");
    require(run("Consumer",R"lua(
        local bytes,rev,instance=fdk.read_mod_snapshot('Provider','health',2)
        saved=bytes
        return bytes=='a\0b' and instance==first_instance and rev==2 and fdk.read_mod_snapshot('Provider','health',1)==nil
    )lua")=="true","failed reload damaged active snapshot");
    f.script("Provider","fdk.publish_mod_snapshot('health',2,'new')");
    require(fdkss_reload(f.runtime,"Provider")==FDKSS_OK,"snapshot publisher reload");
    require(run("Consumer",R"lua(
        local bytes,rev,instance=fdk.read_mod_snapshot('Provider','health',2)
        return bytes=='new' and rev==1 and instance~=first_instance and saved=='a\0b'
    )lua")=="true","reloaded snapshot instance/copy");
    sample();
    require(fdkss_reload(f.runtime,"Provider")==FDKSS_OK,"same-value snapshot publisher reload");
    sample();
    require(run("Consumer",R"lua(
        local a,b=changes[3],changes[4]
        return #changes,a.current=='new' and a.previous=='a\0b',
               a.revision==b.revision and a.instance~=b.instance and b.current==b.previous
    )lua")=="4\ttrue\ttrue","snapshot provider replacement or callback-owned rows differed");
    require(run("Provider","return fdk.publish_mod_snapshot('health',2,nil)")=="true","snapshot withdrawal fixture");
    sample();sample();
    require(run("Consumer","return #changes,changes[5].current,changes[5].previous")=="5\tnil\tnew","snapshot withdrawal callback");
    require(run("Provider","return fdk.publish_mod_snapshot('health',2,'')")=="2","empty snapshot publication");
    sample();
    require(fdkss_unload(f.runtime,"Provider")==FDKSS_OK,"snapshot publisher unload");
    sample();
    require(run("Consumer",R"lua(
        return #changes,changes[6].current=='',changes[7].previous=='',changes[7].current==nil,fdk.cancel_timer(token)
    )lua")=="7\ttrue\ttrue\ttrue\ttrue","snapshot empty publication, provider unload or cancellation");
    sample();
    require(run("Consumer","return #changes")=="7","cancelled snapshot observer fired");
    require(native_read(4)==FDKSS_OK && !instance && !revision && !bytes,"native stale publication survived unload");
    require(run("Consumer","return fdk.read_mod_snapshot('Provider','health',2)==nil")=="true","stale unloaded publication");
}
void test_mod_events() {
    Fixture f;
    f.script("Provider","assert(not pcall(fdk.send_mod_event,'health',1,'candidate'))");
    f.script("View",R"lua(
        received={}; replies=0
        token=fdk.on_mod_event('Provider','health',1,function(bytes,seq,instance)
            received[#received+1]={bytes,seq,instance}
            if seq==1 then fdk.send_mod_event('reply',1,'seen') end
        end)
        fdk.on_mod_event('View','reply',1,function() replies=replies+1 end)
        fdk.on_mod_event('Provider','health',1,function() error('expected subscriber failure') end)
    )lua");
    f.create();
    require(fdkss_start(f.runtime)==FDKSS_OK,"message runtime startup");
    char result[512]{};
    auto run=[&](const char *name,const char *code) {
        require(fdkss_execute(f.runtime,name,code,result,sizeof(result))==FDKSS_OK,"message fixture console");
        return std::string(result);
    };
    auto tick=[&]{require(fdkss_tick(f.runtime,.01)==FDKSS_OK,"message delivery tick");};
    require(run("Provider",R"lua(
        fdk.mod_name='View'
        assert(not pcall(fdk.send_mod_event,'bad.channel',1,'') and not pcall(fdk.send_mod_event,'health',0,''))
        assert(not pcall(fdk.send_mod_event,'health',1,string.rep('a',4097)))
        return fdk.send_mod_event('health',1,'a\0b'),fdk.send_mod_event('health',2,''),fdk.send_mod_event('health',1,'')
    )lua")=="1\t2\t3","message enqueue");
    require(run("View","return #received,replies")=="0\t0","reentrant message delivery");
    tick();
    require(run("View",R"lua(
        first=received[1][3]
        return #received,replies,received[1][1]=='a\0b',received[2][1]=='',received[2][2],first==received[2][3]
    )lua")=="2\t0\ttrue\ttrue\t3\ttrue","message order, bytes, version and instance");
    tick();
    require(run("View","return replies")=="1","reply did not wait for next tick");
    require(run("Provider",R"lua(
        for i=1,128 do assert(fdk.send_mod_event('other',1,'')==3+i) end
        return fdk.send_mod_event('other',1,'')
    )lua")=="nil\tmod event queue full","queue bound");
    tick();
    require(run("Provider","return fdk.send_mod_event('health',1,'old')")=="132","queue recovery");
    f.script("Provider","assert(not pcall(fdk.send_mod_event,'health',1,'candidate'));error('reject reload')");
    require(fdkss_reload(f.runtime,"Provider")==FDKSS_ERROR,"failed publisher candidate accepted");
    tick();
    require(run("View","return #received,received[3][1],received[3][3]==first")=="3\told\ttrue","failed reload lost event");
    run("Provider","fdk.send_mod_event('health',1,'stale')");
    f.script("Provider","");
    require(fdkss_reload(f.runtime,"Provider")==FDKSS_OK,"publisher replacement");
    run("Provider","assert(fdk.send_mod_event('health',1,'new')==1)");
    tick();
    require(run("View","return #received,received[4][1],received[4][3]~=first,fdk.off(token)")=="4\tnew\ttrue\ttrue",
            "publisher replacement leaked stale message");
    run("Provider","fdk.send_mod_event('health',1,'removed')");
    tick();
    require(run("View","return #received")=="4","removed subscriber called");
}
void test_inventory_export() {
    Fixture f;
    fs::create_directories(f.root);
    fs::copy(FDKSS_INVENTORY_EXPORT, f.root/"InventoryExport", fs::copy_options::recursive);
    std::ofstream(f.root/"InventoryExport"/"enabled.txt") << "1";
    f.create();
    require(fdkss_start(f.runtime) == FDKSS_OK, "inventory export startup");
    char output[512]{};
    auto run = [&](const char *source) {
        require(fdkss_execute(f.runtime, "InventoryExport", source, output, sizeof(output)) == FDKSS_OK,
                "inventory export Lua workflow");
    };
    run(R"lua(
        assert(not pcall(export_inventory_stock, 'unsupported.json'))
        assert(fdk.read_data('unsupported.json') == nil)
        build = string.rep('a', 64)
        fdk.call = function(name)
            assert(name == 'game.build_sha256')
            return build
        end
        fdk.inventory_items = function() return {items = {}} end
        assert(export_inventory_stock('empty.json'))
        assert(fdk.read_data('empty.json'):find('"items":[]', 1, true))
        fdk.inventory_items = function()
            local items = {}
            for id = 0, 4999 do
                items[id + 1] = {item_id = id, count = id >= 310 and id <= 317 and 0x1fffffff or 0xffff}
            end
            return {items = items}
        end
        assert(export_inventory_stock('full.json'))
        local saved = fdk.read_data('full.json')
        local stock = fdk.decode_json(saved)
        assert(#stock.items == 5000 and stock.items[1][1] == 0 and stock.items[5000][1] == 4999)
        assert(stock.items[311][2] == 0x1fffffff and stock.items[319][2] == 0xffff)
        assert(stock.format == 'fdkss.sky-inventory' and stock.version == 1)
        assert(stock.kind == 'stock' and stock.build_sha256 == build and stock.atomic == false)
        fdk.inventory_records = function(ids)
            assert(ids[1] == 319 and ids[2] == 310)
            return {items = {[319] = {count = 0, acquisition_mark = false}, [310] = {count = 12}}}
        end
        assert(export_inventory_records('records.json', {319, 310}))
        local records = fdk.decode_json(fdk.read_data('records.json'))
        assert(records.kind == 'records' and #records.items == 2)
        assert(records.items[1][1] == 319 and #records.items[1] == 3 and records.items[1][3] == false)
        assert(records.items[2][1] == 310 and #records.items[2] == 2)
        assert(not export_inventory_records('full.json', {319, 310}))
        assert(fdk.read_data('full.json') == saved)
    )lua");
}
void test_bound_player_inventory() {
    Fixture f;
    fs::create_directories(f.root);
    fs::copy(FDKSS_INVENTORY_EXPORT,f.root/"InventoryExport",fs::copy_options::recursive);
    std::ofstream(f.root/"InventoryExport"/"enabled.txt")<<"1";
    f.create();
    require(fdkss_start(f.runtime)==FDKSS_OK,"bound inventory fixture startup");
    char output[512]{};
    auto run=[&](const char *source) {
        if(fdkss_execute(f.runtime,"InventoryExport",source,output,sizeof(output))!=FDKSS_OK)
            throw std::runtime_error(fdkss_last_error(f.runtime));
        return std::string(output);
    };
    require(run(R"lua(
        local bind=fdk.bind_player_inventory
        assert(not pcall(bind,{319}))
        local fields={get=true,list=true,property_schema=true,actor_reference_status=true,inventory_records=true}
        fdk.binding_kind=function(op) if fields[op:sub(8)] then return 'typed' end end
        local map,selected,generation='mp0000',true,1
        local calls,bindings,copies=0,0,0
        local during,broken
        fdk.current_player_actor=function()
            bindings=bindings+1
            if not selected then return nil end
            local issued=generation
            return {
                reference_status=function()
                    return issued==generation and 'current' or 'expired'
                end,
                is_current_player=function() return selected end
            }
        end
        local stock={[0]={1,0},[310]={0x1fffffff,0},[317]={0,0},[318]={2,0},
                     [319]={0,1},[3700]={1,2},[4999]={0xffff,1}}
        fdk.invoke=function(op,...)
            calls=calls+1
            if op=='engine.get' then
                local root,name=...
                assert(root=='scene' and name=='map_id')
                return map
            end
            assert(op=='engine.inventory_records')
            copies=copies+1
            if during then during() end
            if broken then return broken() end
            local rows={}
            for i,id in ipairs({...}) do
                local row=stock[id] or {0,1}
                rows[i]=string.pack('<I4I4',row[1],row[2])
            end
            return table.concat(rows)
        end
        local ids={3700,319,310,317,318,0,4999}
        for _,name in ipairs({'get','list','property_schema','actor_reference_status','inventory_records'}) do
            fields[name]=false
            assert(not pcall(bind,ids))
            fields[name]=true
        end
        fields.current_scene=true
        assert(not pcall(bind,ids))
        fields.current_scene=nil
        local all={}
        for i=1,65 do all[i]=i-1 end
        for _,bad in ipairs({false,{},all,{2,2},{[2]=1},{[1]=1,extra=3},{310.0},{-1},{5000},{'0'}}) do
            assert(not pcall(bind,bad))
        end
        assert(not pcall(bind,ids,nil) and calls==0 and bindings==0)
        all[65]=nil
        local many,full=bind(all)
        assert(many and full.items[63].count==0 and full.items[0].count==1)
        local read,first=bind(ids)
        assert(read and first.map_id==map and first.atomic==false)
        assert(first.items[319].initial_acquisition_mark==false and first.items[319].count_delta==0)
        assert(first.items[3700].acquisition_mark==true and first.items[3700].initial_count==1)
        for _,id in ipairs({0,310,317,318}) do
            assert(first.items[id].acquisition_mark==nil and first.items[id].initial_acquisition_mark==nil)
        end
        ids[1]=17
        first.items[319].acquisition_mark=true
        first.items[3700].count=27
        first.items[310]=nil
        first.map_id='edited'
        stock[319]={0,2}
        stock[3700]={7,1}
        stock[310]={0,0}
        stock[317]={0x1fffffff,0}
        stock[4999]={0,1}
        assert(not pcall(read,nil) and copies==2)
        local next_sample=read()
        local items=next_sample.items
        assert(not items[17] and next_sample.map_id=='mp0000' and next_sample.atomic==false)
        assert(items[319].count_delta==0 and items[319].acquisition_mark and items[319].initial_acquisition_mark==false)
        assert(items[3700].count_delta==6 and items[3700].initial_count==1 and items[3700].count==7)
        assert(items[3700].acquisition_mark==false and items[3700].initial_acquisition_mark)
        assert(items[310].count_delta==-0x1fffffff and items[317].count_delta==0x1fffffff and items[4999].count_delta==-65535)
        items[3700].initial_count=0
        stock[3700]={6,1}
        assert(read().items[3700].count_delta==5 and bindings==2 and many().items[0].count==1)
        local function stopped(action,expected,at_copy)
            local reader=assert(bind({319}))
            local before=copies
            if at_copy then during=action else action() end
            local value,reason=reader()
            assert(value==nil and reason==expected and copies==before+(at_copy and 1 or 0))
            map,selected,broken,during='mp0000',true,nil,nil
            local n,b=calls,bindings
            local again,terminal=reader()
            assert(again==nil and terminal==reason and calls==n and bindings==b)
        end
        for _,at_copy in ipairs({false,true}) do
            stopped(function() generation=generation+1 end,'reference_changed',at_copy)
            stopped(function() selected=false end,'selection_changed',at_copy)
            stopped(function() map='mp0001' end,'scene_changed',at_copy)
        end
        stopped(function() map=nil end,'scene_unavailable',false)
        stopped(function() broken=function() return nil end end,'inventory_unavailable',true)
        for _,bad in ipairs({
            function() error('unstable storage') end,
            function() return nil,'extra' end,
            function() return 'short' end,
            function() return string.pack('<I4I4',0x10000,1) end,
            function() return string.pack('<I4I4',1,0) end
        }) do
            stopped(function() broken=bad end,'read_failed',true)
        end
        local function no_binding(expected)
            local reader,reason=bind({319})
            assert(reader==nil and reason==expected)
        end
        selected=false
        no_binding('player_unavailable')
        selected=true
        broken=function() return nil end
        no_binding('inventory_unavailable')
        local missing,why=bind_inventory_export({319})
        assert(missing==nil and why=='inventory_unavailable')
        broken=nil
        during=function() generation=generation+1 end
        no_binding('reference_changed')
        during=nil
        -- An idle reader must reject the old generation before asking for stock.
        local old=assert(bind({319}))
        generation=generation+1
        local before=copies
        local value,reason=old()
        assert(not value and reason=='reference_changed' and copies==before)
        local fresh=assert(bind({319}))
        assert(fresh().items[319].count_delta==0)

        local build=string.rep('c',64)
        fdk.call=function(op) assert(op=='game.build_sha256');return build end
        local chosen={3700,319,310,0}
        local export,initial=bind_inventory_export(chosen)
        chosen[2]=42
        initial.items[310]=nil
        assert(export('unchanged.json'))
        assert(fdk.read_data('unchanged.json'):find('"items":[]',1,true))
        stock[310]={70000,0}
        stock[319]={0,1}
        stock[3700]={0,1}
        assert(export('changed.json'))
        local bytes=fdk.read_data('changed.json')
        local doc=fdk.decode_json(bytes)
        assert(doc.format=='fdkss.sky-inventory-changes' and doc.version==1 and doc.kind=='changes')
        assert(doc.atomic==false and doc.map_id==map and doc.build_sha256==build)
        assert(table.concat(doc.selected,',')=='0,310,319,3700' and #doc.items==3)
        local a,b,c=table.unpack(doc.items)
        assert(#a==3 and a[1]==310 and a[2]==0 and a[3]==70000)
        assert(#b==5 and b[1]==319 and b[2]==0 and b[3]==0 and b[4]==true and b[5]==false)
        assert(#c==5 and c[1]==3700 and c[2]==6 and c[3]==0 and c[4]==false and c[5]==false)
        stock[310]={0,0}
        assert(export('changed.json')==false and fdk.read_data('changed.json')==bytes)
        selected=false
        local ok,problem=export('stopped.json')
        assert(ok==nil and problem=='selection_changed')
        selected=true
        assert(export('stopped.json')==nil and fdk.read_data('stopped.json')==nil)
        return 'checked'
    )lua")=="checked","bound Sky inventory baselines, refusals and change exports");
}
void test_field_bookmarks() {
    Fixture f;
    fs::create_directories(f.root);
    fs::copy(FDKSS_FIELD_BOOKMARKS,f.root/"Bookmarks",fs::copy_options::recursive);
    std::ofstream(f.root/"Bookmarks"/"enabled.txt")<<"1";
    f.create();
    require(fdkss_start(f.runtime)==FDKSS_OK,"bookmark mod startup");
    char output[512]{};
    auto run=[&](const char *lua){
        require(fdkss_execute(f.runtime,"Bookmarks",lua,output,sizeof(output))==FDKSS_OK,"bookmark Lua workflow");
        return std::string(output);
    };
    require(run("return (pcall(fdk.player_location_snapshot))")=="false","unsupported location reader");
    const auto setup=R"lua(
        build=string.rep('a',64);fdk.call=function(name) assert(name=='game.build_sha256');return build end
        mode='field';scene='field A';position={-0.,2.,3.}
        fdk.binding_kind=function(name)
            if mode=='field' and (name=='engine.current_scene' or name=='engine.controlled_character') or
               mode=='sky' and (name=='engine.property_schema' or name=='engine.get') then return 'typed' end
        end
        fdk.scene_identity=function()
            return scene and {kind=mode=='sky' and 'map_id' or 'name',value=scene}
        end
        fdk.controlled_character_snapshot=function()
            assert(mode=='field'); if transition then scene='field B' end
            return position and {translation={table.unpack(position)}}
        end
        fdk.copy_object_properties=function(root,fields)
            assert(mode=='sky' and root=='player' and #fields==1 and fields[1]=='position')
            return position and {values={position={table.unpack(position)}}}
        end
    )lua";
    run(setup);
    require(run("assert(save_field_bookmark('Inn'));return save_field_bookmark('Inn'),table.concat(field_bookmarks(),',')")==
            "false\tInn","create-only named bookmark");
    require(fdkss_reload(f.runtime,"Bookmarks")==FDKSS_OK,"bookmark reload");
    run(setup);
    require(run("position={-3.,-2.,3.};local a=compare_field_bookmark('Inn'); return a.coordinate_distance==5,1/a.saved[1]==-math.huge,a.delta[2]==4")==
            "true\ttrue\ttrue","bookmark deltas, reload and signed zero");
    require(run("build=string.rep('b',64);return (pcall(compare_field_bookmark,'Inn'))")=="false","bookmark build mismatch");
    require(run("build=string.rep('a',64);scene='field B';return (pcall(compare_field_bookmark,'Inn'))")=="false","bookmark Scene mismatch");
    require(run("mode='sky';scene='map';return save_field_bookmark('Town'),fdk.player_location_snapshot().scene_kind")==
            "true\tmap_id","Sky structured position route");
    require(run("position=nil;return fdk.player_location_snapshot(),pcall(fdk.player_location_snapshot,1) and true or false")==
            "nil\tfalse","absent player and arity refusal");
    require(run("scene=nil;return fdk.player_location_snapshot()")=="nil","absent Scene");
    require(run("mode='field';scene='field A';transition=true;return (pcall(fdk.player_location_snapshot))")=="false",
            "Scene change during bracket");
    require(run("fdk.save_new_data('bad.fwp','bad');return (pcall(compare_field_bookmark,'bad'))")=="false","invalid saved bookmark");
    run(setup);
    run(R"lua(
        transition=false
        states={}
        function remember(state,previous,initial)
            assert(previous==states[#states] and initial==(#states==0))
            states[#states+1]=state
        end
        region=watch_field_bookmark('Inn',5,remember)
    )lua");
    auto tick=[&] {require(fdkss_tick(f.runtime,0.11)==FDKSS_OK,"region timer tick");};
    tick();
    run("position={3,6,3}");tick(); // Exactly five units from the bookmark.
    run("position={3,7,3}");tick();tick();
    run("transition=true");tick();
    run("transition=false");tick();
    run("position=nil");tick();
    run("scene='field A';position={0,2,3}");tick();
    require(run("return table.concat(states,','),fdk.cancel_timer(region)")==
            "inside,outside,transition,other_scene,unavailable,inside\ttrue","Scene-scoped sampled region changes");
    run(R"lua(
        local center=fdk.player_location_snapshot()
        assert(not pcall(fdk.observe_player_region,center,-1,0.1,remember))
        assert(not pcall(fdk.observe_player_region,center,0/0,0.1,remember))
        assert(not pcall(fdk.observe_player_region,center,math.huge,0.1,remember))
        states={}
        region=fdk.observe_player_region(center,0,0.01,remember,function(reason) failure=reason end)
        center.position[1]=10
        center.scene_value='changed'
    )lua");
    tick();
    run("fdk.controlled_character_snapshot=function() error('read failed') end");tick();
    require(run("return table.concat(states,','),failure:find('read failed',1,true)~=nil,fdk.cancel_timer(region)")==
            "inside\ttrue\tfalse","frozen region, zero radius and cancellation on failed read");
    run(setup);
    run(R"lua(
        local kind,copy=fdk.binding_kind,fdk.controlled_character_snapshot
        function fdk.binding_kind(name)
            if name=='engine.scene_load' then return 'typed' end
            return kind(name)
        end
        serial=0
        function fdk.scene_load_snapshot()
            if load_error then error('missing completion') end
            if serial~=0 then return {sequence=serial,succeeded=false} end
        end
        function fdk.controlled_character_snapshot()
            local value=copy()
            if during then serial=serial+1 end
            if fail_after then load_error=true end
            return value
        end
        local center=assert(fdk.player_location_snapshot())
        during=true
        assert(not pcall(fdk.player_location_snapshot))
        during=false
        fail_after=true
        assert(not pcall(fdk.player_location_snapshot))
        fail_after,load_error=false,false
        events={}
        region=fdk.observe_player_region(center,0,.01,function(state,prior,initial)
            events[#events+1]=state..'/'..(prior or '-')..'/'..tostring(initial)
        end,function(reason) stopped=reason end)
    )lua");
    tick();tick();
    run("serial=serial+1");tick();tick();
    run("during=true");tick();tick();
    run("during=false");tick();
    run("position={1,2,3}");tick();
    run("fail_after=true");tick();
    run("load_error=false;fail_after=false;position=nil");tick();
    require(run("return table.concat(events,','),stopped:find('Scene load read failed',1,true)~=nil,fdk.cancel_timer(region)")==
            "inside/-/true,inside/-/true,transition/inside/false,inside/-/true,outside/inside/false\ttrue\tfalse",
            "same-name completions, failed loader return, discarded coordinates and cancelled region");
}
void test_bound_player_location() {
    Fixture f;
    fs::create_directories(f.root);
    fs::copy(FDKSS_FIELD_BOOKMARKS,f.root/"Location",fs::copy_options::recursive);
    std::ofstream(f.root/"Location"/"enabled.txt")<<"1";
    f.create();
    require(fdkss_start(f.runtime)==FDKSS_OK,"location fixture startup");
    char output[512]{};
    auto run=[&](const char *source){
        if(fdkss_execute(f.runtime,"Location",source,output,sizeof(output))!=FDKSS_OK)
            throw std::runtime_error(fdkss_last_error(f.runtime));
        return std::string(output);
    };
    require(run(R"lua(
        local bind=fdk.bind_player_location
        assert(not pcall(bind))
        local fields={controlled_character=true,current_scene=true,scene_load=true}
        fdk.binding_kind=function(name)
            if fields[name:sub(8)] then return 'typed' end
        end
        assert(not pcall(bind))
        fields.controlled_character_location=true
        local calls=0
        local function fixture()
            return {scene='same',serial=0,index=3,slot=2,count=2,kind='Player',name=string.char(255),
                    pose=string.pack('<I4I4fffff',0x80000000,1,3,0,0,0,1)}
        end
        local state=fixture()
        local function node(parent,count,class) return string.pack('<I4I4c128',parent,count,class) end
        fdk.invoke=function(op,...)
            assert(select('#',...)==0)
            calls=calls+1
            if op=='engine.current_scene' then
                if not state.scene then return nil end
                return 'name',state.scene
            end
            if op=='engine.scene_load' then
                if state.load_error then error('unavailable') end
                if state.serial==0 then return nil end
                return state.serial,'same',false
            end
            assert(op=='engine.controlled_character_location')
            if state.absent then return nil end
            if state.read_error then error('no copy') end
            if state.change_scene then state.scene='other' end
            if state.change_load then state.serial=state.serial+1 end
            if state.fail_after then state.load_error=true end
            local tree=node(0,0,'Root')..node(1,2,'Child')..node(1,state.count,'Child')
            local values={3,state.index,state.slot,state.kind,state.name,state.tree or tree,state.pose}
            return table.unpack(values,1,state.arity or 7)
        end
        assert(not pcall(bind,nil) and calls==0)
        local sample,first=bind()
        assert(sample and first.scene_value=='same' and first.scene_kind=='name' and first.atomic==false)
        assert(1/first.position[1]==-math.huge and first.position[2]==2^-149 and first.position[3]==3)
        first.position[1],first.scene_value=99,'another'
        local before=calls
        assert(not pcall(sample,nil) and calls==before)
        state.pose=string.pack('<fffffff',2,3,4,0,0,0,1)
        local copy=sample()
        assert(copy.scene_value=='same' and copy.position[1]==2 and copy.position[3]==4)
        local function refuses(change,expected)
            state=fixture()
            local read=assert(bind())
            for key,value in pairs(change) do state[key]=value end
            local v,reason=read()
            assert(v==nil and reason==expected,tostring(reason))
            state=fixture()
            local n=calls
            local later,again=read()
            assert(later==nil and again==expected and calls==n)
        end
        for _,change in ipairs({{index=2},{slot=1},{kind='Another'},{name=''}}) do
            refuses(change,'selection_changed')
        end
        refuses({count=3},'slot_count_changed')
        refuses({absent=true},'player_unavailable')
        refuses({scene=false},'scene_unavailable')
        for _,change in ipairs({{scene='elsewhere'},{serial=1},{change_load=true},{change_scene=true}}) do
            refuses(change,'scene_changed')
        end
        for _,change in ipairs({{slot=0},{slot=3},{index=4},{count=0},{kind=''},{name=string.char(0)},
              {arity=6},{arity=8},{pose='short'},{tree='bad'},{pose=string.rep(string.pack('<I4',0x7f800000),7)},
              {pose=string.rep('x',24)..string.pack('<I4',0x7fc00000)},{load_error=true},{serial=-1},
              {fail_after=true},{read_error=true}}) do
            refuses(change,'read_failed')
        end
        state.absent=true
        local read,why=bind()
        assert(not read and why=='player_unavailable')
        state=fixture()
        state.change_load=true
        read,why=bind()
        assert(not read and why=='scene_changed')
        local build=string.rep('a',64)
        fdk.call=function(op) assert(op=='game.build_sha256');return build end
        assert(fdk.save_new_data('Inn.fwp',string.pack('<c4c64s1s1ddd','FWP1',build,'name','same',5,7,4)))
        state=fixture()
        state.pose=string.pack('<fffffff',2,3,4,0,0,0,1)
        local compare,start=bind_field_bookmark('Inn')
        assert(start.coordinate_distance==5 and not pcall(compare,1))
        start.saved[1],start.current[2],start.delta[3]=-1,-1,-1
        state.pose=string.pack('<fffffff',5,7,4,0,0,0,1)
        local moved=compare()
        assert(moved.coordinate_distance==0 and moved.saved[1]==5 and moved.current[2]==7 and moved.delta[3]==0)
        state.name='other'
        local lost,reason=compare()
        assert(not lost and reason=='selection_changed')
        state=fixture()
        assert(compare()==nil)
        state.scene='elsewhere'
        assert(not pcall(bind_field_bookmark,'Inn'))
        state.absent=true
        local missing,problem=bind_field_bookmark('Inn')
        assert(not missing and problem=='player_unavailable')
        return 'checked'
    )lua")=="checked","controller location selection, copy and permanent expiry");
    require(run(R"lua(
        local bind=fdk.bind_player_location
        local map='field'
        local selected,stamp,read_count,bind_count=true,'current',0,0
        local on_copy
        local actor={}
        function actor:reference_status() return stamp end
        function actor:is_current_player() return selected end
        function actor:copy_properties(names)
            assert(#names==1 and names[1]=='position')
            read_count=read_count+1
            if on_copy then on_copy() end
            return {values={position={1,2,3}}}
        end
        fdk.current_player_actor=function()
            bind_count=bind_count+1
            if selected then return actor end
        end
        fdk.invoke=function(op,root,name)
            assert(op=='engine.get' and root=='scene' and name=='map_id')
            return map
        end
        local fields={get=true,property_schema=true,list=true}
        fdk.binding_kind=function(name) if fields[name:sub(8)] then return 'typed' end end
        assert(not pcall(bind))
        fields.actor_reference_status=true
        local read,first=bind()
        assert(read and first.scene_kind=='map_id' and first.scene_value=='field')
        first.position[1]=12
        assert(read().position[1]==1 and read_count==2 and bind_count==1)
        local function refuses(action,expected,during)
            local sample=assert(bind())
            if during then on_copy=action else action() end
            local before=read_count
            local v,reason=sample()
            assert(not v and reason==expected and read_count==before+(during and 1 or 0))
            selected,stamp,map,on_copy=true,'current','field',nil
            local binds,reads=bind_count,read_count
            local again,why=sample()
            assert(not again and why==reason and binds==bind_count and reads==read_count)
        end
        for _,during in ipairs({false,true}) do
            refuses(function() selected=false end,'selection_changed',during)
            refuses(function() stamp='expired' end,'reference_changed',during)
            refuses(function() map='different' end,'scene_changed',during)
        end
        selected=false
        local no_player,reason=bind()
        assert(not no_player and reason=='player_unavailable')
        return 'checked'
    )lua")=="checked","guarded Sky selection before and after the position copy");
}
void test_lifecycle_and_reload() {
    Fixture f;
    f.script("Alpha", R"(
        shared = 'alpha'
        local helper = require('helper')
        fdk.on('start', function() print('started', helper); fdk.log(fdk.call('test.echo', 'hi')) end)
        fdk.on('update', function(dt) assert(dt == 0.25); fdk.log('old') end)
        fdk.on('map.loaded', function(name) fdk.log(name) end)
        fdk.on('stop', function() fdk.log('stopped') end)
    )");
    std::ofstream(f.root / "Alpha" / "Scripts" / "helper.lua") << "return 'module'";
    f.script("Beta", "assert(shared == nil); fdk.on('update', function() fdk.log('beta') end)");
    f.script("Disabled", "error('disabled script ran')", false);
    f.script("SyntaxError", "this is not Lua !");
    f.create();
    require(fdkss_register_native(f.runtime, "test.echo", Fixture::native, &f) == FDKSS_OK, "register failed");
    require(fdkss_register_native(f.runtime, "test.echo", Fixture::native, &f) == FDKSS_ERROR, "duplicate native allowed");
    require(fdkss_tick(f.runtime, 0) == FDKSS_ERROR, "tick before start allowed");
    require(fdkss_start(f.runtime) == FDKSS_OK, "start failed");
    size_t count = 0;
    require(fdkss_mod_count(f.runtime, &count) == FDKSS_OK && count == 2, "bad mod count");
    require(f.matches("Alpha:started\tmodule") == 1, "print/module failed");
    require(f.matches("Alpha:echo:hi") == 1, "native result missing");
    require(fdkss_start(f.runtime) == FDKSS_ERROR, "double start allowed");
    require(fdkss_tick(f.runtime, -1) == FDKSS_INVALID_ARGUMENT, "negative delta allowed");
    require(fdkss_tick(f.runtime, 0.25) == FDKSS_OK, "tick failed");
    require(f.matches("Alpha:old") == 1 && f.matches("Beta:beta") == 1, "callbacks failed");
    require(fdkss_emit(f.runtime, "map.loaded", "Rolent") == FDKSS_OK, "event failed");
    require(f.matches("Alpha:Rolent") == 1, "payload missing");
    require(fdkss_emit(f.runtime, "stop", "") == FDKSS_INVALID_ARGUMENT, "reserved event allowed");
    f.script("Alpha", "bad Lua !!!");
    require(fdkss_reload(f.runtime, "Alpha") == FDKSS_ERROR, "invalid reload accepted");
    require(std::string(fdkss_last_error(f.runtime)).find("retained") != std::string::npos, "reload error missing");
    fdkss_tick(f.runtime, 0.25);
    require(f.matches("Alpha:old") == 2 && f.matches("Alpha:stopped") == 0, "failed reload lost old mod");
    f.script("Alpha", "fdk.on('start', function() error('startup failure') end)");
    require(fdkss_reload(f.runtime, "Alpha") == FDKSS_ERROR, "failed startup accepted");
    f.script("Alpha", "fdk.on('update', function() fdk.log('new') end); fdk.on('stop', function() fdk.log('newstop') end)");
    require(fdkss_reload(f.runtime, "Alpha") == FDKSS_OK, "reload failed");
    require(f.matches("Alpha:stopped") == 1, "old mod was not stopped");
    fdkss_tick(f.runtime, 0.25);
    require(f.matches("Alpha:new") == 1, "new callback not active");
    require(fdkss_reload(f.runtime, "../escape") == FDKSS_INVALID_ARGUMENT, "traversal accepted");
    fdkss_status wrong_thread = FDKSS_OK;
    std::thread thread([&] { wrong_thread = fdkss_tick(f.runtime, 0.25); }); thread.join();
    require(wrong_thread == FDKSS_WRONG_THREAD, "wrong thread accepted");
    require(fdkss_destroy(f.runtime) == FDKSS_OK, "destroy failed"); f.runtime = nullptr;
    require(f.matches("Alpha:newstop") == 1, "stop failed");
}
void test_error_isolation() {
    Fixture f;
    f.script("Broken", R"(
        fdk.on('update', function() error('deliberate failure') end)
        fdk.on('update', function() fdk.log('healthy') end)
        fdk.on('custom', function() fdk.on('update', function() end) end)
    )");
    f.script("Healthy", "fdk.on('update', function() fdk.log('running') end)");
    f.create(); fdkss_start(f.runtime);
    fdkss_tick(f.runtime, 0.1); fdkss_tick(f.runtime, 0.1);
    require(f.matches("Broken:healthy") == 2 && f.matches("Healthy:running") == 2, "error killed other callbacks");
    size_t failures = 0;
    for (const auto &line : f.logs) if (line.find("deliberate failure") != std::string::npos) ++failures;
    require(failures == 1, "failing callback was not disabled");
    fdkss_emit(f.runtime, "custom", "");
    fdkss_tick(f.runtime, 0.1);
    require(f.matches("Broken:healthy") == 3, "registration during callback corrupted handlers");
}
void test_invalid_inputs() {
    require(fdkss_abi_version() == 1, "bad ABI version");
    require(fdkss_tick(nullptr, 0) == FDKSS_INVALID_ARGUMENT, "null runtime accepted");
    fdkss_runtime *runtime = reinterpret_cast<fdkss_runtime *>(1);
    require(fdkss_create("", nullptr, nullptr, &runtime) == FDKSS_INVALID_ARGUMENT && !runtime, "bad create output");
    Fixture f; f.create();
    require(fdkss_start(f.runtime) == FDKSS_OK, "empty start failed");
    size_t count = 99; fdkss_mod_count(f.runtime, &count); require(count == 0, "empty mod count");
#if defined(_WIN32)
    auto attach = reinterpret_cast<DWORD (WINAPI *)(void *)>(GetProcAddress(GetModuleHandleW(L"fdkss.dll"), "FDKssAttach"));
    require(attach && attach(nullptr) == ERROR_BAD_EXE_FORMAT, "unsupported executable was not rejected");
#endif
}
int FDKSS_CALL typed_echo(void *user, const fdkss_value *args, size_t count,
    fdkss_result_fn emit, void *sink, char *, size_t) {
    auto &f = *static_cast<Fixture *>(user);
    require(fdkss_tick(f.runtime, 0) == FDKSS_REENTRANT, "typed native allowed reentry");
    for (size_t i = 0; i < count; ++i) if (emit(sink, &args[i])) return 1;
    return 0;
}
int FDKSS_CALL typed_invalid(void *, const fdkss_value *, size_t,
    fdkss_result_fn emit, void *sink, char *, size_t) {
    fdkss_value value{}; value.type = FDKSS_STRING; value.string_size = 1;
    emit(sink, &value); // Deliberately ignore sink failure: runtime must still reject.
    return 0;
}
int FDKSS_CALL typed_overflow(void *, const fdkss_value *, size_t,
    fdkss_result_fn emit, void *sink, char *, size_t) {
    fdkss_value value{};
    for (int i = 0; i < 65; ++i) emit(sink, &value);
    return 0;
}
int FDKSS_CALL typed_throw(void *, const fdkss_value *, size_t,
    fdkss_result_fn, void *, char *, size_t) { throw std::runtime_error("test"); }
void test_typed_natives() {
    Fixture f;
    int calls=0;
    auto echo_counted=[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,
                         void *sink,char *,size_t) {
        ++*static_cast<int *>(user);
        for (size_t i=0;i<count;++i) if (emit(sink,&args[i])) return 1;
        return 0;
    };
    f.script("Typed", R"(
        assert(fdk.binding_kind('test.echo') == 'string')
        assert(fdk.binding_kind('typed.echo') == 'typed')
        assert(fdk.binding_kind('typed.throw') == 'typed')
        assert(fdk.binding_kind('typed.missing') == nil)
        local all=fdk.bindings()
        assert(all['test.echo']=='string' and all['typed.throw']=='typed')
        for name,kind in pairs(all) do assert(kind==fdk.binding_kind(name)) end
        local typed=fdk.bindings('typed.')
        assert(typed['test.echo']==nil and typed['typed.echo']=='typed')
        typed['typed.echo']=nil
        assert(fdk.bindings('typed.')['typed.echo']=='typed' and next(fdk.bindings('Typed.'))==nil)
        assert(fdk.bindings('')['test.echo']=='string' and next(fdk.bindings('typed.+'))==nil)
        assert(not pcall(fdk.bindings,7) and not pcall(fdk.bindings,nil))
        assert(not pcall(fdk.bindings,'a\0b') and not pcall(fdk.bindings,'a','b'))
        assert(not pcall(fdk.binding_kind))
        assert(not pcall(fdk.binding_kind, {}))
        assert(not pcall(fdk.binding_kind, 7))
        assert(not pcall(fdk.binding_kind, ''))
        assert(not pcall(fdk.binding_kind, 'typed.echo\0suffix'))
        assert(not pcall(fdk.binding_kind, 'test.echo', nil))
        local binary = 'a\0b'
        assert(fdk.binding_signature('typed.echo')==nil and fdk.binding_signature('test.echo')==nil)
        assert(fdk.binding_signature('unknown')==nil and not pcall(fdk.binding_signature,'x\0y'))
        local sig=fdk.binding_signature('typed.fixed')
        assert(table.concat(sig.parameters,',')=='integer,string' and table.concat(sig.returns,',')=='integer,string')
        sig.parameters[1]='nil'
        assert(fdk.binding_signature('typed.fixed').parameters[1]=='integer')
        local n,s=fdk.invoke('typed.fixed',4,binary)
        assert(n==4 and s==binary)
        assert(not pcall(fdk.invoke,'typed.fixed',4.0,binary) and not pcall(fdk.invoke,'typed.fixed',4))
        assert(not pcall(fdk.invoke,'typed.bad_result',4,binary))
        local a,b,c,d,e = fdk.invoke('typed.echo', nil, true, 9223372036854775807, 1.25, binary)
        assert(a == nil and b == true and c == 9223372036854775807 and math.type(c) == 'integer')
        assert(d == 1.25 and e == binary and #e == 3)
        assert(select('#', fdk.invoke('typed.echo', nil)) == 1)
        assert(select('#', fdk.invoke('typed.echo')) == 0)
        assert(not pcall(fdk.invoke, 'typed.echo', {}))
        assert(not pcall(fdk.invoke, 'typed.echo', 0/0))
        assert(not pcall(fdk.invoke, 'typed.echo', math.huge))
        assert(not pcall(fdk.invoke, 'typed.missing'))
        assert(not pcall(fdk.invoke, 'typed.invalid'))
        assert(not pcall(fdk.invoke, 'typed.overflow'))
        assert(not pcall(fdk.invoke, 'typed.throw'))
        assert(not pcall(fdk.invoke, 'typed.echo', table.unpack({}, 1, 65)))
        local values = table.pack(fdk.invoke('typed.echo', table.unpack({}, 1, 64)))
        assert(values.n == 64)
        fdk.log('typed passed')
    )");
    f.create();
    require(fdkss_register_native(f.runtime, "test.echo", Fixture::native, &f) == FDKSS_OK, "string registration failed");
    require(fdkss_register_typed_native(f.runtime, "typed.echo", typed_echo, &f) == FDKSS_OK, "typed registration failed");
    require(fdkss_register_native(f.runtime, "typed.echo", Fixture::native, &f) == FDKSS_ERROR, "cross registry duplicate allowed");
    require(fdkss_register_typed_native(f.runtime, "typed.echo", typed_echo, &f) == FDKSS_ERROR, "typed duplicate allowed");
    require(fdkss_register_typed_native(f.runtime,"game.asset_provider",typed_echo,&f)==FDKSS_OK,"asset provider fixture");
    fdkss_register_typed_native(f.runtime, "typed.invalid", typed_invalid, nullptr);
    fdkss_register_typed_native(f.runtime, "typed.overflow", typed_overflow, nullptr);
    fdkss_register_typed_native(f.runtime, "typed.throw", typed_throw, nullptr);
    fdkss_value_type types[]{FDKSS_INTEGER,FDKSS_STRING};
    fdkss_signature signature{types,2,types,2};
    require(fdkss_register_typed_native_signature(f.runtime,"typed.fixed",echo_counted,&calls,&signature)==FDKSS_OK,"fixed signature");
    signature.return_count=1;
    require(fdkss_register_typed_native_signature(f.runtime,"typed.bad_result",echo_counted,&calls,&signature)==FDKSS_OK,"return signature");
    types[0]=FDKSS_NIL;
    signature.parameter_count=65;
    require(fdkss_register_typed_native_signature(f.runtime,"typed.invalid_shape",echo_counted,&calls,&signature)==FDKSS_INVALID_ARGUMENT,"oversized signature");
    signature={nullptr,1,nullptr,0};
    require(fdkss_register_typed_native_signature(f.runtime,"typed.invalid_shape",echo_counted,&calls,&signature)==FDKSS_INVALID_ARGUMENT,"null parameter array");
    require(fdkss_start(f.runtime) == FDKSS_OK, "typed start failed");
    char result[256]{};
    require(fdkss_execute(f.runtime,"Typed",R"lua(
        assert(fdk.set_asset_exclusions({'Z/MAP','a\\B'})==1)
        local paths=fdk.read_mod_snapshot('Typed','asset_exclusions',1)
        assert(paths=='a/b\nz/map')
        for _,bad in ipairs({{'A','a'},{[2]='x'},{[65]='x'},{bad='x'},{4}}) do
            assert(not pcall(fdk.set_asset_exclusions,bad))
        end
        assert(fdk.read_mod_snapshot('Typed','asset_exclusions',1)==paths)
        assert(fdk.set_asset_exclusions({})==true)
    )lua",result,sizeof(result))==FDKSS_OK,"per-file exclusions failed");
    require(calls==2,"invalid shape entered callback or valid shape skipped callback");
    require(f.matches("Typed:typed passed") == 1, "typed conversions/failure isolation failed");
    require(fdkss_register_typed_native(f.runtime, "typed.late", typed_echo, &f) == FDKSS_ERROR, "late registration allowed");
}
void test_console() {
    Fixture f;
    f.script("Console", "fdk.on('update', function() fdk.log('alive') end)");
    f.create(); fdkss_start(f.runtime);
    char result[256]{};
    require(fdkss_execute(f.runtime, "Console", "counter = 4; return counter, true, nil", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "4\ttrue\tnil", "console results failed");
    require(fdkss_execute(f.runtime, "Console", "return pcall(fdk.scene_identity), "
        "pcall(fdk.observe_scene_identity,.1,function() end) and true or false", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "false\tfalse", "unsupported standalone scene reader did not refuse");
    require(fdkss_execute(f.runtime, "Console", "counter = counter + 1; return counter", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "5", "console did not persist globals");
    require(fdkss_execute(f.runtime, "Console", "return 'a\\0b'", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "a\\0b", "console truncated binary string");
    char large[13000]{};
    require(fdkss_execute(f.runtime, "Console", "return string.rep('x', 9000), 42", large, sizeof(large)) == FDKSS_OK &&
        std::string(large) == std::string(9000, 'x') + "\t42", "large console result corrupted Lua buffer");
    require(fdkss_execute(f.runtime, "Console", "print(string.rep('q', 9000)); return 'printed'", result, sizeof(result)) == FDKSS_OK &&
        f.matches("Console:" + std::string(9000, 'q')) == 1, "large print corrupted Lua buffer");
    require(fdkss_execute(f.runtime, "Console", "error('console failure')", result, sizeof(result)) == FDKSS_ERROR,
        "console runtime error allowed");
    require(fdkss_execute(f.runtime, "Console", "syntax !", result, sizeof(result)) == FDKSS_ERROR, "console syntax error allowed");
    require(fdkss_execute(f.runtime, "Console", "return setmetatable({}, {__tostring=function() error('format failure') end})", result, sizeof(result)) == FDKSS_ERROR,
        "console formatting error escaped protection");
    require(fdkss_execute(f.runtime, "Console", "late=fdk.on('update', function() fdk.log('late'); fdk.off(late) end)",
        result, sizeof(result)) == FDKSS_OK, "register update from a running mod");
    require(fdkss_execute(f.runtime, "Console", "return 'too long'", result, 2) == FDKSS_ERROR, "console result overflow allowed");
    require(fdkss_execute(f.runtime, "Missing", "return 1", result, sizeof(result)) == FDKSS_ERROR, "missing console mod allowed");
    require(fdkss_execute(f.runtime, "Console", "return 42", result, sizeof(result)) == FDKSS_OK && std::string(result) == "42",
        "console did not recover after failures");
    fdkss_tick(f.runtime, 0.1);
    require(f.matches("Console:alive") == 1 && f.matches("Console:late") == 1, "console callback delivery failed");
}
void test_typed_events_and_removal() {
    Fixture f;
    f.script("Events", R"(
        local token
        token = fdk.on('typed.event', function(n, b, s, empty)
            assert(n == 42 and b == true and s == 'a\0b' and empty == nil)
            assert(fdk.off(token))
            fdk.log('once')
        end)
        local removed = fdk.on('typed.event', function() error('removed callback ran') end)
        assert(fdk.off(removed) and not fdk.off(removed))
        fdk.on('typed.event', function() fdk.log('persistent') end)
        assert(not fdk.off(removed)) -- Registry reference reuse must not reuse tokens.
        local first, later
        first=fdk.on('replace',function()
            assert(fdk.off(first) and fdk.off(later))
            -- Erase the last entry and recreate the event during delivery.
            fdk.on('replace',function() fdk.log('replacement') end)
            error('after replacement')
        end)
        later=fdk.on('replace',function() error('removed later handler ran') end)
        local append
        append=fdk.on('append',function()
            for i=1,32 do fdk.on('append',function() fdk.log('appended') end) end
            fdk.off(append)
        end)
        local filter
        filter=fdk.on('changing.filter',function(n)
            assert(fdk.off(filter))
            fdk.on('changing.filter',function(value) return value+2 end)
            return n+1
        end)
    )");
    f.create(); fdkss_start(f.runtime);
    fdkss_value values[4]{};
    values[0].type = FDKSS_INTEGER; values[0].integer = 42;
    values[1].type = FDKSS_BOOLEAN; values[1].boolean = 1;
    values[2].type = FDKSS_STRING; values[2].string = "a\0b"; values[2].string_size = 3;
    require(fdkss_emit_values(f.runtime, "typed.event", values, 4) == FDKSS_OK, "typed event failed");
    fdkss_emit_values(f.runtime, "typed.event", values, 4);
    require(f.matches("Events:once") == 1 && f.matches("Events:persistent") == 2, "callback removal failed");
    fdkss_emit_values(f.runtime,"replace",nullptr,0);
    require(f.matches("Events:replacement")==0,"replacement ran during the original event");
    fdkss_emit_values(f.runtime,"replace",nullptr,0);
    require(f.matches("Events:replacement")==1,"self-removal and error disabled the replacement");
    fdkss_emit_values(f.runtime,"append",nullptr,0);
    require(f.matches("Events:appended")==0,"new handlers ran during their registration emission");
    fdkss_emit_values(f.runtime,"append",nullptr,0);
    require(f.matches("Events:appended")==32,"appended handlers were lost");
    fdkss_value changed{};
    changed.type=FDKSS_INTEGER; changed.integer=1;
    require(fdkss_filter_values(f.runtime,"changing.filter",&changed,1,0,0,10)==FDKSS_OK && changed.integer==2 &&
            fdkss_filter_values(f.runtime,"changing.filter",&changed,1,0,0,10)==FDKSS_OK && changed.integer==4,
            "filter registration affected the wrong emission");
    require(fdkss_emit_values(f.runtime, "update", values, 4) == FDKSS_INVALID_ARGUMENT, "reserved typed event allowed");
    require(fdkss_emit_values(f.runtime, "typed.event", nullptr, 1) == FDKSS_INVALID_ARGUMENT, "null arguments allowed");
    values[2].string = nullptr;
    require(fdkss_emit_values(f.runtime, "typed.event", values, 4) == FDKSS_INVALID_ARGUMENT, "invalid string allowed");
}
void test_compiled_declarations() {
    Fixture f;
    f.script("Catalog", R"lua(
        local header=string.pack('<c4I4I4I4I4I4','#scp',24,2,88,0,0)
        local function row(code,inputs,defaults,metadata,default_words,crc,name)
            return string.pack('<I4BBBBI4I4I4I4I4I4',code,inputs,0,0,defaults,
                               default_words,metadata,0,0,crc,0xc0000000|name)
        end
        local first=row(108,2,1,96,104,0xbdde3fee,88)
        local second=row(109,0,0,108,108,0xd6783379,92)
        local data=header..first..second..'One\0Two\0'..string.pack('<I4I4I4',1,4,0x40000007)..'\13\13'
        assert(fdk.binding_kind('script.compiled_declarations')=='typed')
        assert(fdk.binding_kind('engine.script_compiled_declarations')==nil)
        local one=fdk.compiled_functions(data,0,1)
        assert(one.total==2 and one.next_index==1 and #one.entries==1)
        assert(one.entries[1].index==0 and one.entries[1].name=='One')
        assert(one.entries[1].input_count==2 and one.entries[1].required_count==1)
        local two=fdk.compiled_functions(data,one.next_index,1)
        assert(two.total==2 and two.next_index==nil and two.entries[1].name=='Two')
        assert(#fdk.compiled_functions(data,256,16).entries==0)
        assert(fdk.compiled_parameters_at(data,256)==nil)
        local params=fdk.compiled_parameters_at(data,0)
        assert(params.index==0 and params.name=='One' and params.required_count==1 and #params.parameters==2)
        assert(params.parameters[1].raw_metadata==1 and not params.parameters[1].by_reference)
        assert(params.parameters[2].raw_metadata==4 and params.parameters[2].by_reference)
        assert(params.parameters[2].raw_default==0x40000007)
        params.parameters[2].raw_default=0
        assert(fdk.compiled_parameters_at(data,0).parameters[2].raw_default==0x40000007)
        assert(#fdk.compiled_parameters_at(data,1).parameters==0)
        local broken_crc=data:sub(1,80)..string.pack('<I4',0)..data:sub(85)
        assert(fdk.compiled_functions(broken_crc,0,1).entries[1].name=='One')
        assert(not pcall(fdk.compiled_functions,broken_crc,0,2))
        assert(not pcall(fdk.compiled_parameters_at,data:sub(1,106),0))
        assert(not pcall(fdk.compiled_functions,data,0,17))
        local shared=data:sub(1,16)..string.pack('<I4',1)..data:sub(21)
        assert(not pcall(fdk.compiled_functions,shared,0,1))
        assert(not pcall(fdk.compiled_functions,string.rep('x',1048577),0,1))
        function catalog_loaded() return true end
    )lua");
    f.create();
    require(fdkss_start(f.runtime)==FDKSS_OK,"compiled declaration fixture start");
    char result[16]{};
    require(fdkss_execute(f.runtime,"Catalog","return catalog_loaded()",result,sizeof(result))==FDKSS_OK &&
            std::string_view(result)=="true","standalone compiled declarations and refusal");
}
void test_selected_command_observation() {
    Fixture f;
    f.script("Subscriber", R"lua(
        local function ignore() end
        for _,pair in ipairs({{-1,0},{28,0},{0,256},{0,-1},{"1",5},{1,5.5}}) do
            assert(not pcall(fdk.observe_script_command,pair[1],pair[2],ignore))
        end
        local ok,err=pcall(fdk.observe_script_command,1,7,ignore)
        assert(not ok and err:find('unimplemented VM command',1,true))
        assert(not pcall(fdk.observe_script_command,1,5,"invalid"))
        local calls,token=0
        token=fdk.observe_script_command(1,5,function(event)
            assert(event.group==1 and event.command==5 and event.program=='field' and event.function_name=='Run')
            calls=calls+1
            local sample=event.arguments
            if calls==1 then
                assert(sample.state=='unavailable' and sample.count==nil)
            elseif calls==2 then
                assert(sample.state=='complete' and #sample.arguments==0)
            else
                assert(sample.arguments[1].value==-1 and fdk.unhook(token) and not fdk.unhook(token))
                sample.arguments[1].value=42
            end
            return 99
        end)
        fdk.observe_script_command(1,5,function(event)
            local args=event.arguments.arguments
            if args and #args>0 then assert(args[1].value==-1) end
        end)
        assert(not pcall(fdk.script_command_completion_history,1,5,0))
        assert(not pcall(fdk.script_command_completion_history,1,7,2))
        assert(not pcall(fdk.script_command_completion_history,1,5,2,true))
        command_history=fdk.script_command_completion_history(1,5,2)
        assert(command_history.read(0).latest==0)
        function total() return calls end
    )lua");
    f.create();
    auto supported=+[](void *,const fdkss_value *,size_t,fdkss_result_fn emit,void *sink,char *,size_t) {
        fdkss_value v{}; v.type=FDKSS_BOOLEAN; v.boolean=1; return emit(sink,&v);
    };
    auto info=+[](void *,const fdkss_value *args,size_t n,fdkss_result_fn emit,void *sink,char *,size_t) {
        if(n!=2 || args[0].type!=FDKSS_INTEGER || args[1].type!=FDKSS_INTEGER) return 1;
        fdkss_value v{};
        if(args[0].integer==1 && args[1].integer==5) {
            v.type=FDKSS_STRING; v.string="{}"; v.string_size=2;
        }
        return emit(sink,&v);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.hook_supported",supported,nullptr)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.script_command_info",info,nullptr)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"VM observer setup");
    for(int generation=0;generation<2;++generation) {
        if(generation) require(fdkss_reload(f.runtime,"Subscriber")==FDKSS_OK,"VM observer reload");
        fdkss_value event[8]{};
        event[0].type=event[1].type=FDKSS_INTEGER;
        event[2].type=event[3].type=FDKSS_STRING;
        event[2].string="field"; event[2].string_size=5;
        event[3].string="Run"; event[3].string_size=3;
        event[6].type=event[7].type=FDKSS_INTEGER;
        event[6].integer=0x40000001;event[7].integer=1;
        auto send=[&](int group,int command) {
            event[0].integer=group; event[1].integer=command;
            require(fdkss_emit_values(f.runtime,"hook.script.command.capture.pre",event,6)==FDKSS_OK,"VM capture delivery");
            require(fdkss_emit_values(f.runtime,"hook.script.command.completion.post",event,8)==FDKSS_OK,"VM completion delivery");
        };
        send(2,5); send(1,6); send(1,5);
        event[4].type=FDKSS_INTEGER; event[5].type=FDKSS_STRING; event[5].string="";
        send(1,5);
        event[4].integer=1; event[5].string="\xff\xff\xff\x7f"; event[5].string_size=4;
        send(1,5); send(1,5);
        char result[32]{};
        require(fdkss_execute(f.runtime,"Subscriber","return total()",result,sizeof(result))==FDKSS_OK &&
                std::string_view(result)=="3","VM observer filter, argument isolation and removal");
        require(fdkss_execute(f.runtime,"Subscriber",R"lua(
            local empty=command_history.read(0,0)
            assert(#empty.entries==0 and empty.missed==2 and empty.sequence==2 and empty.latest==4)
            local first=command_history.read(0,1)
            assert(first.missed==2 and first.sequence==3 and first.latest==4 and #first.entries==1)
            local entry=first.entries[1]
            assert(entry.sequence==3 and entry.result_word==0x40000001 and entry.result==1 and entry.observed_unix>0)
            assert(entry.arguments.arguments[1].value==-1)
            entry.arguments.arguments[1].value=99
            entry.arguments.state='edited'
            local again=command_history.read(2)
            assert(again.entries[1].arguments.arguments[1].value==-1 and again.entries[1].arguments.state=='complete')
            local terminal=command_history.read(first.sequence,1)
            assert(terminal.missed==0 and terminal.sequence==4 and terminal.entries[1].sequence==4)
            assert(not pcall(command_history.read,5) and not pcall(command_history.read,0,1025))
            assert(command_history.stop() and not command_history.stop())
            return true
        )lua",result,sizeof(result))==FDKSS_OK && std::string_view(result)=="true","VM history cursor and ownership");
        send(1,5);
        require(fdkss_execute(f.runtime,"Subscriber","return command_history.read(4).latest",result,sizeof(result))==FDKSS_OK &&
                std::string_view(result)=="4","stopped VM history received another completion");
    }
}
void test_hook_replacements() {
    Fixture f;
    f.script("Observer", R"(
        local phases=fdk.hook_schema()
        assert(#phases==5 and #fdk.hook_schema('absent')==0)
        local entries=fdk.hook_schema('actor.type_id')
        assert(#entries==2 and entries[1].phase=='pre' and not entries[1].accepts_replacement)
        assert(entries[2].phase=='post' and entries[2].accepts_replacement)
        entries[2].accepts_replacement=false
        assert(fdk.hook_schema('actor.type_id')[2].accepts_replacement)
        assert(#fdk.hook_schema('script.command.argument')==1)
        local calls=0
        local token
        token=fdk.observe_hook('actor.type_id','post',function(address,kind,id)
            assert(address=='copied' and kind=='fixture' and id==13)
            calls=calls+1
            assert(fdk.unhook(token))
            return 99
        end)
        function observed_calls() return calls end
    )");
    f.script("Alpha", R"(
        fdk.on('filter.number', function(n) return n / 2 end)
        fdk.on('filter.integer', function(n) return n + 1 end)
        fdk.on('filter.boolean', function(b) return not b end)
        fdk.on('filter.many', function(...) assert(select('#', ...) == 64); return select(64, ...) + 1 end)
    )");
    f.script("Broken", R"(
        fdk.on('filter.number', function() return math.huge end)
        fdk.on('filter.integer', function() return 1.5 end)
        fdk.on('filter.boolean', function() return 1 end)
    )");
    f.script("Zeta", R"(
        fdk.on('filter.number', function(n) assert(n == 0.25); return n + 0.1 end)
        fdk.on('filter.integer', function(n) assert(n == 43); return n + 1 end)
        fdk.on('filter.boolean', function(b) assert(b == false) end)
        fdk.on('update', function() fdk.log('alive') end)
    )");
    f.create();
    auto available=+[](void *,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t){
        if(count!=1 || args[0].type!=FDKSS_STRING)return 1;
        std::string_view name(args[0].string,args[0].string_size);
        fdkss_value v{};v.type=FDKSS_BOOLEAN;
        v.boolean=name=="actor.type_id" || name=="application.update" || name=="script.command.argument";
        return emit(sink,&v);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.hook_supported",available,nullptr)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"hook observer setup");
    fdkss_value id_event[3]{};
    id_event[0].type=id_event[1].type=FDKSS_STRING;
    id_event[0].string="copied";id_event[0].string_size=6;
    id_event[1].string="fixture";id_event[1].string_size=7;
    id_event[2].type=FDKSS_INTEGER;id_event[2].integer=13;
    for(int generation=0;generation<2;++generation){
        if(generation)require(fdkss_reload(f.runtime,"Observer")==FDKSS_OK,"reload hook observer");
        for(int i=0;i<2;++i)
            require(fdkss_filter_values(f.runtime,"hook.actor.type_id.post",id_event,3,2,0,99)==FDKSS_OK &&
                    id_event[2].integer==13,"observer return altered native value");
        char result[32]{};
        require(fdkss_execute(f.runtime,"Observer","return observed_calls()",result,sizeof(result))==FDKSS_OK &&
                std::string_view(result)=="1","observer removal and reload");
    }
    fdkss_value value{}; value.type = FDKSS_NUMBER;
    for (int i = 0; i < 2; ++i) {
        value.number = 0.5;
        require(fdkss_filter_values(f.runtime, "filter.number", &value, 1, 0, 0, 1) == FDKSS_OK &&
            std::abs(value.number - 0.35) < 1e-12, "numeric hook replacement chain failed");
    }
    value.type = FDKSS_INTEGER; value.integer = 42;
    require(fdkss_filter_values(f.runtime, "filter.integer", &value, 1, 0, 0, 0) == FDKSS_OK && value.integer == 44,
        "integer hook replacement failed");
    value.type = FDKSS_BOOLEAN; value.boolean = 1;
    require(fdkss_filter_values(f.runtime, "filter.boolean", &value, 1, 0, 0, 0) == FDKSS_OK && !value.boolean,
        "boolean hook replacement failed");
    require(f.matches("Broken:hook returned invalid replacement; disabled") == 3, "invalid replacement callbacks were not isolated");
    fdkss_value many[64]{};
    for (int i = 0; i < 64; ++i) { many[i].type = FDKSS_INTEGER; many[i].integer = i + 1; }
    require(fdkss_filter_values(f.runtime, "filter.many", many, 64, 63, 0, 0) == FDKSS_OK && many[63].integer == 65,
        "large hook argument stack failed");
    require(fdkss_filter_values(f.runtime, "filter.many", many, 64, 64, 0, 0) == FDKSS_INVALID_ARGUMENT, "invalid writable index allowed");
    value.type = FDKSS_NUMBER; value.number = -1;
    require(fdkss_filter_values(f.runtime, "filter.number", &value, 1, 0, 0, 1) == FDKSS_INVALID_ARGUMENT, "invalid initial bounds allowed");
    fdkss_tick(f.runtime, 0.1);
    require(f.matches("Zeta:alive") == 1, "hook replacement errors killed updates");
}
#if defined(FDKSS_NATIVE_V1)
void test_native_plugins() {
    Fixture f;
    auto native = [&](const char *name, const fs::path &library) {
        const auto directory = f.root / name / "Native";
        fs::create_directories(directory);
        std::ofstream(f.root / name / "enabled.txt") << '1';
        fs::copy_file(library, directory / "main.dll", fs::copy_options::overwrite_existing);
    };
    f.script("AlphaNative", "fdk.on('update', function() fdk.log('lua-update') end)");
    f.script("Isolated", "assert(next(fdk.bindings('native.')) == nil and fdk.binding_kind('native.elapsed') == nil and not pcall(fdk.invoke, 'native.elapsed'))");
    f.script("UpdateFailure", "fdk.on('update', function() fdk.log('lua-update') end)");
    for (const auto *name : {"AlphaNative", "NativeOnly", "StartFailure", "UpdateFailure", "EventFailure", "FilterFailure"}) native(name, FDKSS_NATIVE_V1);
    for (const auto *name : {"FilterNative", "Silent", "SelectionFailure","SignatureFailure"}) native(name, FDKSS_NATIVE_V2);
    native("LegacyNative", FDKSS_NATIVE_LEGACY);
    native("BadABI", FDKSS_NATIVE_BAD);
    f.create();
    fdkss_register_native(f.runtime, "test.echo", Fixture::native, &f);
    const fdkss_value_type integer=FDKSS_INTEGER;
    const fdkss_signature fixed{&integer,1,&integer,1}, no_results{&integer,1,nullptr,0};
    fdkss_register_typed_native_signature(f.runtime, "typed.echo", typed_echo, &f,&fixed);
    fdkss_register_typed_native_signature(f.runtime, "typed.bad_result", typed_echo, &f,&no_results);
    const fdkss_signature empty{};
    require(fdkss_register_typed_native_signature(f.runtime, "typed.empty", typed_echo, &f, &empty)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime, "typed.dynamic", typed_echo, &f)==FDKSS_OK,
            "describe fixture registrations");
    require(fdkss_start(f.runtime) == FDKSS_OK, "native load broke runtime startup");
    require(f.matches("FilterNative:described host bindings")==1 && !f.matches("LegacyNative:described host bindings"),
            "ordinary and extended native startup selection");
    size_t count = 0; fdkss_mod_count(f.runtime, &count);
    require(count == 9, "native-only/legacy/failed native mod count wrong");
    auto published = [&](const char *provider) {
        char data[3]{};
        size_t size=0;
        uint64_t instance=0,revision=0;
        require(fdkss_read_mod_snapshot(f.runtime,provider,"data",2,data,sizeof(data),&size,&instance,&revision)
                == FDKSS_OK,"native publication reader failed");
        if (instance) require(size==3 && revision==2 && data[0]=='A' && data[1]==0 && data[2]=='B',
                              "native publication bytes or revision changed");
        return instance;
    };
    require(published("FilterNative") && !published("AlphaNative") && !published("SignatureFailure") &&
            !published("SelectionFailure"),"publication escaped candidate scope");
    require(f.matches("SelectionFailure:native-stop")==1,"rejected event selection did not clean up startup state");
    require(f.matches("SignatureFailure:native-stop")==1,"rejected plugin signature did not clean up");
    require(f.matches("StartFailure:native-stop") == 1, "partial native start was not cleaned up");
    char result[128]{};
    auto execute = [&](const char *source) { return fdkss_execute(f.runtime, "AlphaNative", source, result, sizeof(result)); };
    require(execute("return fdk.binding_kind('native.version'), fdk.binding_kind('native.elapsed'), fdk.binding_kind('typed.echo')") == FDKSS_OK &&
        std::string(result) == "string\ttyped\ttyped", "mod-local binding discovery failed");
    require(execute("local n=fdk.bindings('native.'); return n['native.version'],n['native.elapsed'],n['typed.echo']") == FDKSS_OK &&
        std::string(result) == "string\ttyped\tnil", "mod-local binding catalog scope differs");
    require(execute("return fdk.call('native.version'), fdk.invoke('native.elapsed')") == FDKSS_OK &&
        std::string(result) == "build-1\t0.0", "native Lua bindings failed");
    fdkss_tick(f.runtime, 0.25); fdkss_tick(f.runtime, 0.25);
    require(f.matches("UpdateFailure:native-update") == 1 && f.matches("UpdateFailure:lua-update") == 2,
        "native update errors were not isolated");
    fdkss_value value{}; value.type = FDKSS_INTEGER; value.integer = 42;
    fdkss_emit_values(f.runtime, "custom.native", &value, 1); fdkss_emit_values(f.runtime, "custom.native", &value, 1);
    require(f.matches("AlphaNative:native-event") == 2 && f.matches("EventFailure:native-event") == 1,
        "native events/errors failed");
    fdkss_emit_values(f.runtime,"custom.unselected",&value,1);
    require(f.matches("Silent:native-event")==0 && f.matches("Silent:native-update")==2 &&
            f.matches("FilterNative:native-event")==2 && f.matches("FilterNative:unselected-event")==0 &&
            f.matches("LegacyNative:unselected-event")==1 && f.matches("AlphaNative:unselected-event")==1,
            "empty, exact or legacy event selection differs");
    value.integer = 42;
    require(fdkss_filter_values(f.runtime, "custom.filter", &value, 1, 0, 0, 0) == FDKSS_OK && value.integer == 52,
        "native hook replacement failed");
    value.integer = 42; fdkss_filter_values(f.runtime, "custom.filter", &value, 1, 0, 0, 0);
    require(value.integer == 52 && f.matches("FilterFailure:native filter returned invalid replacement; disabled") == 1,
        "invalid native filter was not isolated");
    native("AlphaNative", FDKSS_NATIVE_V2); // Original DLL must remain editable while a shadow is loaded.
    f.script("AlphaNative", "error('failed reload candidate')");
    require(fdkss_reload(f.runtime, "AlphaNative") == FDKSS_ERROR, "failed native candidate accepted");
    require(!published("AlphaNative"),"failed native reload leaked a publication");
    fdkss_emit_values(f.runtime,"custom.unselected",&value,1);
    require(f.matches("AlphaNative:unselected-event")==2,"failed candidate replaced active event selection");
    require(execute("return fdk.call('native.version'), fdk.invoke('native.elapsed')") == FDKSS_OK &&
        std::string(result) == "build-1\t0.5", "failed reload replaced old native bindings/state");
    f.script("AlphaNative", "assert(fdk.call('native.version') == 'build-2')");
    require(fdkss_reload(f.runtime, "AlphaNative") == FDKSS_OK, "native DLL hot reload failed");
    const auto native_instance=published("AlphaNative");
    require(native_instance && native_instance!=published("FilterNative"),"native providers shared identity");
    require(execute("local b,r,i=fdk.read_mod_snapshot('FilterNative','data',2); return b==string.char(65,0,66) and r==2 and i>0")==FDKSS_OK &&
            std::string(result)=="true","different Lua mod could not read a native publication");
    require(execute("local s=fdk.binding_signature('native.elapsed');return #s.parameters,s.returns[1]")==FDKSS_OK &&
            std::string(result)=="0\tnumber","reloaded native binding signature differs");
    fdkss_emit_values(f.runtime,"custom.unselected",&value,1);
    require(f.matches("AlphaNative:unselected-event")==2,"reloaded plugin received an unselected event");
    require(execute("return fdk.call('native.version'), fdk.invoke('native.elapsed')") == FDKSS_OK &&
        std::string(result) == "build-2\t0.0", "new native code did not replace old code");
    require(fdkss_unload(f.runtime, "NativeOnly") == FDKSS_OK && f.matches("NativeOnly:native-stop") == 1,
        "native-only unload did not stop the plugin");
    require(fdkss_unload(f.runtime,"FilterNative")==FDKSS_OK && !published("FilterNative"),
            "unloaded native publication remained visible");
    require(f.matches("FilterNative:describe at stop")==1, "binding description expired before native stop");
    auto publish_peer = [&](const char *source) {
        require(fdkss_execute(f.runtime, "Isolated", source, result, sizeof(result)) == FDKSS_OK,
                "Lua provider could not update native reader");
    };
    auto check_peer = [&](const std::string &expected) {
        require(execute("return fdk.call('native.peer_sample')") == FDKSS_OK &&
                result == expected, "native plugin did not copy the expected Lua snapshot");
    };
    auto peer_instance = [&] {
        unsigned char bytes[3];
        size_t size;
        uint64_t instance, revision;
        require(fdkss_read_mod_snapshot(f.runtime,"Isolated","peer_data",1,bytes,sizeof(bytes),
                    &size,&instance,&revision) == FDKSS_OK && instance, "Lua snapshot missing");
        return instance;
    };
    auto watch_command = [&](const char *command, const std::string &expected) {
        const auto source="return fdk.call('native.peer_watch','"+std::string(command)+"')";
        require(execute(source.c_str())==FDKSS_OK && result==expected,"native snapshot observer state differs");
    };
    auto watch_tick = [&]{require(fdkss_tick(f.runtime,.01)==FDKSS_OK,"deliver native snapshot observation");};
    check_peer("0 0 0 eeeeee");
    watch_tick();
    watch_command("sample","1 1 0 0 0 eeeeee");
    publish_peer("fdk.publish_mod_snapshot('peer_data',1,string.char(65,0,66))");
    const auto first_peer = peer_instance();
    check_peer(std::to_string(first_peer) + " 1 3 410042");
    watch_tick();
    watch_command("sample","2 0 "+std::to_string(first_peer)+" 1 3 410042");
    f.script("Isolated","fdk.publish_mod_snapshot('peer_data',1,'bad'); error('reject candidate')");
    require(fdkss_reload(f.runtime, "Isolated") == FDKSS_ERROR, "failed provider reload accepted");
    check_peer(std::to_string(first_peer) + " 1 3 410042");
    watch_tick();
    watch_command("sample","2 0 "+std::to_string(first_peer)+" 1 3 410042");
    f.script("Isolated","fdk.publish_mod_snapshot('peer_data',1,string.char(65,0,66))");
    require(fdkss_reload(f.runtime,"Isolated")==FDKSS_OK,"same-byte provider reload");
    const auto same_peer=peer_instance();
    require(same_peer!=first_peer,"same-byte publication has a new provider instance");
    watch_tick();
    watch_command("sample","3 0 "+std::to_string(same_peer)+" 1 3 410042");
    f.script("Isolated","fdk.publish_mod_snapshot('peer_data',1,'')");
    require(fdkss_reload(f.runtime, "Isolated") == FDKSS_OK, "provider reload failed");
    const auto second_peer = peer_instance();
    require(first_peer != second_peer && same_peer!=second_peer, "reloaded Lua provider reused its instance");
    check_peer(std::to_string(second_peer) + " 1 0 eeeeee");
    watch_tick();
    watch_command("sample","4 0 "+std::to_string(second_peer)+" 1 0 eeeeee");
    publish_peer("fdk.publish_mod_snapshot('peer_data',2,'new version')");
    check_peer("0 0 0 eeeeee");
    watch_tick();
    watch_command("sample","5 0 0 0 0 eeeeee");
    watch_command("cancel","1");
    watch_command("cancel","0");
    publish_peer("fdk.publish_mod_snapshot('peer_data',1,'Z')");
    check_peer(std::to_string(second_peer) + " 3 1 5aeeee");
    watch_tick();
    watch_command("sample","5 0 0 0 0 eeeeee");
    watch_command("watch","");
    watch_command("fail","");
    watch_command("rearm","");
    watch_tick();
    watch_command("sample","6 1 "+std::to_string(second_peer)+" 3 1 5aeeee");
    watch_tick();
    watch_command("sample","7 1 "+std::to_string(second_peer)+" 3 1 5aeeee");
    require(f.matches("AlphaNative:failing watch delivered")==1 &&
            f.matches("AlphaNative:native snapshot callback failed: fixture failed snapshot callback")==1,
            "failed watcher was not isolated");
    publish_peer("received={};fdk.on_mod_event('AlphaNative','fixture',1,function(bytes,seq,id) "
                 "received[#received+1]={bytes,seq,id} end)");
    require(execute("return fdk.call('native.message_sample')")==FDKSS_OK && std::string(result)=="1","native message");
    require(execute("for i=1,127 do assert(fdk.send_mod_event('padding',1,'')==1+i) end;return fdk.call('native.message_sample')")==
            FDKSS_OK && std::string(result)=="0","native sender queue saturation");
    require(fdkss_tick(f.runtime,.01)==FDKSS_OK,"deliver native message");
    publish_peer("return #received,received[1][1]=='A\\0B',received[1][2],received[1][3]");
    require(std::string(result)=="1\ttrue\t1\t"+std::to_string(native_instance),"native event bytes and publisher identity");
    require(execute("return fdk.call('native.message_sample')")==FDKSS_OK && std::string(result)=="129","native sender recovery");
    require(fdkss_unload(f.runtime, "Isolated") == FDKSS_OK, "Lua provider unload failed");
    watch_tick();
    watch_command("sample","8 0 0 0 0 eeeeee");
    check_peer("0 0 0 eeeeee");
    require(fdkss_destroy(f.runtime) == FDKSS_OK, "native runtime shutdown failed"); f.runtime = nullptr;
    require(f.matches("AlphaNative:sender-expired")==2 && f.matches("FilterNative:sender-expired")==1,"native event sender teardown");
    require(f.matches("AlphaNative:reader-expired") == 2 && f.matches("FilterNative:reader-expired") == 1,
            "a plugin retained active snapshot reads through teardown");
    require(f.matches("AlphaNative:observer-expired")==2,"snapshot observation did not expire before native stop");
    require(f.matches("AlphaNative:native-stop") == 3 && f.matches("NativeOnly:native-stop") == 1,
        "native shutdown/reload cleanup failed");
    const auto cache = f.root / ".fdkss-native-cache";
    require(fs::exists(cache) && fs::is_empty(cache), "native shadow DLLs were not cleaned up");
}
#endif
void test_content_only_mod() {
    Fixture f;
    fs::create_directories(f.root / "AssetsOnly" / "Assets");
    std::ofstream(f.root / "AssetsOnly" / "enabled.txt") << '1';
    f.create();
    require(fdkss_start(f.runtime) == FDKSS_OK, "content-only runtime start failed");
    size_t count = 0;
    fdkss_mod_count(f.runtime, &count);
    require(count == 1, "content-only mod was not accepted");
    char result[64]{};
    require(fdkss_execute(f.runtime, "AssetsOnly", "return fdk.version", result, sizeof(result)) == FDKSS_OK,
        "content-only mod has no console state");
    require(std::strcmp(result, FDKSS_SDK_VERSION) == 0, "Lua version differs from the SDK");
    require(fdkss_reload(f.runtime, "AssetsOnly") == FDKSS_OK, "content-only reload failed");
}
int FDKSS_CALL script_fixture(void *user, const fdkss_value *args, size_t count,
    fdkss_result_fn emit, void *sink, char *, size_t) {
    const auto kind = reinterpret_cast<std::uintptr_t>(user);
    auto number = [&](std::int64_t n) { fdkss_value v{}; v.type = FDKSS_INTEGER; v.integer = n; return emit(sink, &v); };
    if(kind==16) {
        require(count==5 && args[2].integer==7,"registered function page arguments");
        if(args[1].integer!=17) { fdkss_value nil{}; return emit(sink,&nil); }
        if(number(9) || number(3))return 1;
        const char *names[]{"First","Second","Third"};
        for(auto index=args[3].integer; index<3 && index<args[3].integer+args[4].integer; ++index) {
            fdkss_value name{};name.type=FDKSS_STRING;name.string=names[index];name.string_size=std::strlen(name.string);
            if(emit(sink,&name) || number(3) || number(index))return 1;
        }
        return 0;
    }
    if(kind==15) {
        require(count==7 && args[0].integer==2 && std::string_view(args[1].string,args[1].string_size)=="script0" &&
                args[2].integer==17 && args[3].integer==7 && std::string_view(args[4].string,args[4].string_size)=="example" &&
                args[5].type==FDKSS_NIL && args[6].number==1.25,"registered job argument forwarding");
        return number(41);
    }
    if(kind==14) {
        require(count==7 && args[1].integer==17 && args[2].integer==7 &&
                std::string_view(args[3].string,args[3].string_size)=="example" && args[4].integer==21 &&
                args[5].type==FDKSS_NIL && args[6].number==1.25,"registered preview argument forwarding");
        return number(-3);
    }
    if(kind==17) {
        require(count==5 && args[2].integer==7,"registered variable page keys");
        fdkss_value nil{};
        if(args[1].integer!=17)return emit(sink,&nil);
        if(number(9) || number(4))return 1;
        const auto offset=args[3].integer;
        const auto end=std::min<std::int64_t>(4,offset+args[4].integer);
        constexpr std::array words{0x7ffffffdu,0u,0x8ff00000u,0xc0000080u};
        constexpr std::array labels{"count","unset","scale","label"};
        const std::array<fdkss_value,4> values{{{.type=FDKSS_INTEGER,.integer=-3}, {},
            {.type=FDKSS_NUMBER,.number=1.5},{.type=FDKSS_STRING,.string="label value",.string_size=11}}};
        for(auto i=offset;i<end;++i) {
            const auto name=labels[i];
            const fdkss_value field{.type=FDKSS_STRING,.string=name,.string_size=std::strlen(name)};
            if(emit(sink,&field) || number(i+10) || number(words[i]) || emit(sink,&values[i]))return 1;
        }
        return 0;
    }
    if(kind==13) {
        require(count==4 && args[1].integer==17 && args[2].integer==7,"registered parameter keys");
        fdkss_value missing{};
        if(args[3].integer!=4)return emit(sink,&missing);
        if(number(9))return 1;
        const fdkss_value named[]{args[0],args[3]};
        return script_fixture(reinterpret_cast<void *>(9),named,2,emit,sink,nullptr,0);
    }
    if(kind==10) {
        require(count==1 && args[0].type==FDKSS_STRING,"registration name selection");
        std::array<std::uint32_t,8> words{0,16,7,1,9,17,7,5};
        fdkss_value v{};v.type=FDKSS_STRING;
        v.string=reinterpret_cast<const char *>(words.data());v.string_size=sizeof(words);
        return emit(sink,&v);
    }
    if(kind==11 || kind==12) {
        require(count==4 && args[1].integer==17 && args[2].integer==7,"registered variable keys");
        fdkss_value nil{};
        if(kind==12) {
            require(args[3].type==FDKSS_INTEGER,"registered declaration index");
            if(args[3].integer!=4)return emit(sink,&nil);
            for(const auto n:{9,4,3,0})if(number(n))return 1;
            if(emit(sink,&nil))return 1;
            fdkss_value name{};name.type=FDKSS_STRING;name.string="unset";name.string_size=5;
            return emit(sink,&name);
        }
        if(std::string_view(args[3].string,args[3].string_size)=="absent")return emit(sink,&nil);
        for(const auto n:{9,4,3,0})if(number(n))return 1;
        return emit(sink,&nil);
    }
    if (kind == 8) {
        require(count == 5 && args[2].type == FDKSS_INTEGER && args[2].integer == -7 &&
            args[3].type == FDKSS_NIL && args[4].type == FDKSS_NUMBER && args[4].number == 1.5,
            "pure call lost scalar argument order or nil");
        return number(-7);
    }
    if (kind >= 2 && kind != 5) {
        require(count == (kind == 2 ? 1 : kind == 7 ? 3 : 2), "script info arguments wrong");
        if (std::string_view(args[0].string, args[0].string_size) == "missing") { fdkss_value v{}; return emit(sink, &v); }
        if (kind == 9) {
            const std::string words[] = {"function4", std::string("\x04\0\0\0\x09\0\0\0",8), std::string(4,'\0')};
            for (const auto &word : words) {
                fdkss_value v{}; v.type=FDKSS_STRING; v.string=word.data(); v.string_size=word.size();
                if (emit(sink,&v)) return 1;
            }
            return 0;
        }
        if (kind == 6) {
            if (number(0) || number(4294967295LL) || number(0)) return 1;
            fdkss_value value{}; return emit(sink, &value);
        }
        if (kind == 7) return number(args[2].integer);
        if (kind == 2) { for (auto n : {2048, 35, 1, 0}) if (number(n)) return 1; }
        else {
            if (kind == 4) { fdkss_value v{}; v.type = FDKSS_STRING; v.string="function4"; v.string_size=9; if (emit(sink, &v)) return 1; }
            for (auto n : {4, 2, 1, 0, 0, 123, 64}) if (number(n)) return 1;
        }
        return 0;
    }
    require(count == 3, "script enumeration arguments wrong");
    const auto offset = args[kind == 0 ? 0 : 1].integer;
    const auto limit = args[kind == 0 ? 1 : 2].integer;
    const auto end = std::min<std::int64_t>(35, offset + limit);
    if (number(end < 35 ? end : -1)) return 1;
    for (auto i = offset; i < end; ++i) {
        const auto name = std::string(kind == 0 ? "script" : kind == 5 ? "variable" : "function") + std::to_string(i);
        fdkss_value v{}; v.type = FDKSS_STRING; v.string = name.data(); v.string_size = name.size();
        if (emit(sink, &v)) return 1;
    }
    return 0;
}
void test_script_references() {
    Fixture f;
    f.script("Scripts", R"(
        local programs = fdk.find_scripts()
        assert(#programs == 35 and programs[35]:info().function_count == 35)
        assert(programs[1]:info().name == 'script0')
        local functions = programs[1]:functions()
        assert(#functions == 35 and functions[35] == 'function34')
        local fn = programs[1]:function_info('function4')
        assert(fn.index == 4 and fn.input_count == 2 and fn.default_count == 1 and fn.code_offset == 64)
        assert(programs[1]:function_at(4).name == 'function4')
        local signature = programs[1]:parameters_at(4)
        local registration = programs[1]:registrations()
        assert(registration.atomic==false and #registration.entries==2 and registration.entries[2].index==9)
        assert(registration.entries[2].owner==17 and registration.entries[2].group==7 and registration.entries[2].references==5)
        assert(programs[1]:call_registered_pure_async(17,7,'example',2,nil,1.25)==41)
        assert(programs[1]:preview_registered_pure(17,7,'example',21,nil,1.25)==-3)
        local page=programs[1]:registered_functions(17,7,0,2)
        assert(page.registration_index==9 and page.total==3 and page.next_index==2 and
               page.entries[2].name=='Second' and page.entries[2].input_count==3 and page.entries[2].required_count==2)
        page=programs[1]:registered_functions(17,7,page.next_index,2)
        assert(#page.entries==1 and page.entries[1].index==2 and page.next_index==nil and not page.atomic)
        assert(#programs[1]:registered_functions(17,7,65536,1).entries==0 and programs[1]:registered_functions(0,7,0,1)==nil)
        assert(not pcall(function() programs[1]:registered_functions(17,7,0,17) end))
        local selected=programs[1]:registered_parameters_at(17,7,4)
        assert(selected.registration_index==9 and selected.owner==17 and selected.group==7 and selected.atomic==false)
        assert(selected.name==signature.name and selected.required_count==1 and selected.parameters[1].by_reference and
               selected.parameters[2].raw_default==0 and programs[1]:registered_parameters_at(17,7,50)==nil)
        local scoped=programs[1]:registered_variable(17,7,'unset')
        assert(scoped.value==nil and scoped.raw_value==0 and scoped.index==4 and scoped.registration_index==9)
        assert(programs[1]:registered_variable(17,7,'absent')==nil)
        local at=programs[1]:registered_variable_at(17,7,4)
        assert(at.name=='unset' and at.value==nil and at.raw_value==0 and at.index==4 and at.registration_index==9)
        assert(programs[1]:registered_variable_at(17,7,5)==nil)
        local variables_page=programs[1]:registered_variables(17,7,0,2)
        assert(variables_page.registration_index==9 and variables_page.owner==17 and variables_page.group==7)
        assert(variables_page.total==4 and variables_page.next_index==2 and not variables_page.atomic)
        assert(variables_page.entries[1].index==0 and variables_page.entries[1].value==-3)
        local unset=variables_page.entries[2]
        assert(unset.name=='unset' and unset.index==1 and unset.raw_value==0 and unset.raw_metadata==11 and unset.value==nil)
        variables_page=programs[1]:registered_variables(17,7,variables_page.next_index,8)
        assert(#variables_page.entries==2 and variables_page.next_index==nil)
        assert(variables_page.entries[1].value==1.5 and variables_page.entries[2].value=='label value')
        assert(#programs[1]:registered_variables(17,7,4096,1).entries==0)
        assert(programs[1]:registered_variables(0,7,0,1)==nil)
        assert(not pcall(programs[1].registered_variables,programs[1],17,7,0,9))
        assert(signature.index==4 and signature.name=='function4' and signature.required_count==1)
        assert(signature.parameters[1].by_reference and signature.parameters[1].raw_default==nil)
        assert(signature.parameters[2].index==1 and signature.parameters[2].raw_metadata==9
               and not signature.parameters[2].by_reference and signature.parameters[2].raw_default==0)
        assert(fdk.script('missing'):parameters_at(0)==nil)
        local variables = programs[1]:variables()
        assert(#variables == 35 and variables[35] == 'variable34')
        local variable = programs[1]:variable_info('variable0')
        assert(variable.name == 'variable0' and variable.index == 0 and variable.raw_metadata == 4294967295)
        assert(variable.raw_value == 0 and variable.value == nil)
        assert(programs[1]:set_variable('variable0', 42) == 42)
        assert(programs[1]:call_pure('identity', -7, nil, 1.5) == -7)
        assert(programs[1]:preview_pure('identity', -7, nil, 1.5) == -7)
        assert(fdk.script('missing'):variable_info('none') == nil)
        assert(fdk.script('missing'):info() == nil and fdk.script('missing'):function_info('none') == nil)
        assert(not pcall(function() programs[1].name = 'other' end))
        fdk.log('script-references-passed')
    )");
    f.create();
    const char *names[]{"engine.script_names", "engine.script_functions", "engine.script_info", "engine.script_function_info", "engine.script_function_at", "engine.script_variables", "engine.script_variable_info", "engine.script_variable_set", "engine.script_pure"};
    for (std::uintptr_t i = 0; i < 9; ++i)
        fdkss_register_typed_native(f.runtime, names[i], script_fixture, reinterpret_cast<void *>(i));
    fdkss_register_typed_native(f.runtime, "engine.script_pure_preview", script_fixture, reinterpret_cast<void *>(8));
    fdkss_register_typed_native(f.runtime, "engine.script_parameters_at", script_fixture, reinterpret_cast<void *>(9));
    fdkss_register_typed_native(f.runtime,"engine.script_registered_pure_async",script_fixture,reinterpret_cast<void *>(15));
    fdkss_register_typed_native(f.runtime,"engine.script_preview_registered_pure",script_fixture,reinterpret_cast<void *>(14));
    fdkss_register_typed_native(f.runtime, "engine.script_registered_functions", script_fixture, reinterpret_cast<void *>(16));
    fdkss_register_typed_native(f.runtime, "engine.script_registered_parameters_at", script_fixture, reinterpret_cast<void *>(13));
    fdkss_register_typed_native(f.runtime, "engine.script_registrations", script_fixture, reinterpret_cast<void *>(10));
    fdkss_register_typed_native(f.runtime, "engine.script_registered_variable", script_fixture, reinterpret_cast<void *>(11));
    fdkss_register_typed_native(f.runtime, "engine.script_registered_variable_at", script_fixture, reinterpret_cast<void *>(12));
    fdkss_register_typed_native(f.runtime, "engine.script_registered_variables", script_fixture, reinterpret_cast<void *>(17));
    require(fdkss_start(f.runtime) == FDKSS_OK && f.matches("Scripts:script-references-passed") == 1,
        "script helper pagination/info failed");
    char result[1024]{};
    const auto run=[&](const char *code) {
        require(fdkss_execute(f.runtime,"Scripts",code,result,sizeof(result))==FDKSS_OK,"registered variable observer");
        return std::string(result);
    };
    run(R"(
        local script=fdk.script('script0')
        local invoke=fdk.invoke
        mode=1
        fdk.invoke=function(binding,...)
            if binding~='engine.script_registered_variable' then return invoke(binding,...) end
            if mode==0 then return nil end
            if mode<0 then error('registration changed') end
            if mode==3 then return 9,4,3,0,nil end
            return 9,4,3,0x40000000+mode,mode
        end
        events={}
        token=script:observe_registered_variable(17,7,'counter',0.01,function(a,b,initial)
            events[#events+1]=table.concat({a and tostring(a.value) or 'absent',
                b and tostring(b.value) or 'absent',tostring(initial)},'/')
            if a then a.value='changed by callback' end
        end,function() events[#events+1]='interrupted' end)
        assert(not pcall(script.observe_registered_variable,script,-1,7,'counter',.01,function() end))
    )");
    const auto tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"registered variable tick");};
    tick();tick();
    run("mode=2");tick();
    run("mode=-1");tick();tick();
    run("mode=2");tick();
    run("mode=3");tick();
    run("mode=0");tick();tick();
    require(run("return table.concat(events,','),fdk.cancel_timer(token),fdk.cancel_timer(token)")==
            "1/absent/true,2/1/false,interrupted,2/absent/true,nil/2/false,absent/nil/false\ttrue\tfalse",
            "registered variable coalescing, ownership, interruption and absence");
    run("mode=1");tick();
    require(run("return #events")=="6","cancelled registration observer delivered another sample");
    run(R"(
        local function row(i,o,g,r) return string.pack('<I4I4I4I4',i,o,g,r) end
        first=row(1,10,7,2)..row(4,20,7,1)..row(5,10,7,3)
        second=row(2,10,7,4)..row(5,10,7,3)..row(6,10,8,1)
        raw=first
        local invoke=fdk.invoke
        fdk.invoke=function(binding,...)
            if binding=='engine.script_registrations' then return raw end
            return invoke(binding,...)
        end
        changes={}
        watch=fdk.script('script0'):observe_registrations(.01,function(change)
            assert(change.name=='script0')
            changes[#changes+1]=change
            if #changes==1 then
                assert(#change.added[1].entries==2 and change.added[1].entries[2].index==5)
                change.added[1].entries[1].references=999
            end
        end,function() changes[#changes+1]='interrupted' end)
    )");
    tick();tick();
    run("raw=second");tick();
    run("raw=''");tick();tick();
    run("raw=nil");tick();
    run("raw='malformed'");tick();
    run("raw=''");tick();
    require(run(R"(
        local a,b,c,d,e=table.unpack(changes)
        assert(#changes==5 and a.initial and a.count==3 and #a.added==2)
        assert(not b.initial and b.count==3 and #b.changed==1 and #b.removed==1 and #b.added==1)
        assert(b.added[1].group==8 and b.removed[1].owner==20)
        assert(b.changed[1].before.entries[1].references==2 and b.changed[1].before.entries[1].index==1)
        assert(b.changed[1].after.entries[1].references==4 and b.changed[1].after.entries[1].index==2)
        assert(c.count==0 and #c.removed==2 and not c.initial and d=='interrupted')
        assert(e.count==0 and #e.added==0 and e.initial)
        return fdk.cancel_timer(watch)
    )")=="true","registration changes, initial state and interruption");
    run("raw=first");tick();
    require(run("return #changes")=="5","cancelled registration list observer fired");
}
void test_mod_unload() {
    Fixture f;
    f.script("Alpha", "fdk.on('update', function() fdk.log('update') end); fdk.on('stop', function() fdk.log('stop') end)");
    f.script("Beta", "value=11; fdk.on('update', function() fdk.log('update') end)");
    f.create(); require(fdkss_start(f.runtime) == FDKSS_OK, "unload start failed");
    char name[64]{};
    require(fdkss_mod_name(f.runtime, 0, name, sizeof(name)) == FDKSS_OK && std::string(name) == "Alpha", "mod name lookup failed");
    require(fdkss_mod_name(f.runtime, 0, name, 2) == FDKSS_ERROR && !*name, "short mod-name buffer accepted");
    require(fdkss_unload(f.runtime, "../Alpha") == FDKSS_INVALID_ARGUMENT, "unsafe mod name accepted");
    require(fdkss_unload(f.runtime, "Alpha") == FDKSS_OK && f.matches("Alpha:stop") == 1, "unload did not run stop");
    require(fs::exists(f.root / "Alpha" / "enabled.txt"), "unload edited the marker");
    require(fdkss_unload(f.runtime, "Alpha") == FDKSS_ERROR, "missing mod unload accepted");
    fdkss_tick(f.runtime, 0.1);
    require(f.matches("Alpha:update") == 0 && f.matches("Beta:update") == 1, "unload affected another mod's callbacks");
    require(fdkss_execute(f.runtime, "Beta", "return value", name, sizeof(name)) == FDKSS_OK && std::string(name) == "11", "unload changed another Lua state");
    require(fdkss_reload(f.runtime, "Alpha") == FDKSS_OK, "unloaded mod could not be loaded again");
    fdkss_tick(f.runtime, 0.1); require(f.matches("Alpha:update") == 1, "re-enabled callbacks missing");
}
void test_timers() {
    Fixture f;
    f.script("Timers", R"(
        events = {}
        local function record(value) events[#events + 1] = value end
        assert(not pcall(fdk.delay, 0/0, function() end))
        assert(not pcall(fdk.delay, math.huge, function() end))
        assert(not pcall(fdk.every, 0, function() end))
        local cancelled = fdk.delay(0, function() error('cancelled timer ran') end)
        assert(fdk.cancel_timer(cancelled) and not fdk.cancel_timer(cancelled))
        fdk.delay(0, function(a, b, c)
            assert(a == 'first' and b == nil and c == 7)
            record(a)
            fdk.delay(0, record, 'nested')
        end, 'first', nil, 7)
        fdk.delay(0.5, record, 'delayed')
        repeating = fdk.every(0.25, record, 'repeat')
        fdk.every(0.25, function() error('timer-probe-failure') end)
        local later
        fdk.delay(0.25, function() assert(fdk.cancel_timer(later)); record('cancel-later') end)
        later = fdk.delay(0.25, function() error('later timer ran') end)
    )");
    f.create(); require(fdkss_start(f.runtime) == FDKSS_OK, "timer runtime start failed");
    auto check = [&](const char *expected) {
        char result[1024]{};
        require(fdkss_execute(f.runtime, "Timers", "return table.concat(events, ',')", result, sizeof(result)) == FDKSS_OK,
            "timer state query failed");
        require(std::string(result) == expected, "timer order/count wrong");
    };
    check("");
    fdkss_tick(f.runtime, 0); check("first");
    fdkss_tick(f.runtime, 0.25); check("first,repeat,cancel-later,nested");
    fdkss_tick(f.runtime, 1); check("first,repeat,cancel-later,nested,delayed,repeat");
    require(std::count_if(f.logs.begin(), f.logs.end(), [](const auto &log) {
        return log.starts_with("Timers:timer callback failed:");
    }) == 1, "failing timer was not disabled independently");
    char result[128]{};
    require(fdkss_execute(f.runtime, "Timers", "return fdk.cancel_timer(repeating)", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "true", "repeating timer cancellation failed");
    fdkss_tick(f.runtime, 10); check("first,repeat,cancel-later,nested,delayed,repeat");
    f.script("Timers", "events={}; fdk.delay(0, function() events[1]='new-state' end)");
    require(fdkss_reload(f.runtime, "Timers") == FDKSS_OK, "timer mod reload failed");
    fdkss_tick(f.runtime, 0); check("new-state");
}
void test_key_bindings() {
    Fixture f;
    f.script("Keys", R"(
        presses=0
        token=fdk.bind_key(65, function(key, modifiers) assert(key==65 and modifiers==2); presses=presses+1 end, 2)
        assert(not pcall(fdk.bind_key, 0x78, function() end))
        assert(not pcall(fdk.bind_key, 0x79, function() end))
        assert(not pcall(fdk.bind_key, 0x7a, function() end))
        assert(not pcall(fdk.bind_key, 65, function() end, 8))
        assert(not pcall(fdk.bind_key, 65.5, function() end))
        fdk.bind_key(65, function() error('key-probe-failure') end, 2)
    )");
    f.create(); require(fdkss_start(f.runtime) == FDKSS_OK, "key runtime start failed");
    auto emit = [&](int key, bool down, int modifiers) {
        fdkss_value values[3]{};
        values[0].type=FDKSS_INTEGER; values[0].integer=key;
        values[1].type=FDKSS_BOOLEAN; values[1].boolean=down;
        values[2].type=FDKSS_INTEGER; values[2].integer=modifiers;
        fdkss_emit_values(f.runtime, "input.key", values, 3);
    };
    emit(65, true, 0); emit(65, false, 2); emit(66, true, 2);
    emit(65, true, 2); emit(65, true, 2);
    char result[128]{};
    require(fdkss_execute(f.runtime, "Keys", "return presses, fdk.unbind_key(token)", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "2\ttrue", "key filtering or cancellation failed");
    emit(65, true, 2);
    require(fdkss_execute(f.runtime, "Keys", "return presses", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "2", "unbound key callback ran");
    require(std::count_if(f.logs.begin(), f.logs.end(), [](const auto &log) {
        return log.find("key-probe-failure") != std::string::npos;
    }) == 1, "failing key binding was not isolated");
}
void test_named_object_search() {
    struct Search { int pages = 0, reads = 0; std::string filter, first_name = "door[0]"; } search;
    Fixture f; f.script("Search", ""); f.create();
    auto list = +[](void *user, const fdkss_value *args, size_t count, fdkss_result_fn emit, void *sink, char *, size_t) -> int {
        auto &state = *static_cast<Search *>(user);
        require(count == 3 && args[0].type == FDKSS_INTEGER && args[2].type == FDKSS_STRING, "search page arguments wrong");
        ++state.pages; state.filter.assign(args[2].string, args[2].string_size);
        const bool first = args[0].integer == 0;
        fdkss_value result{}; result.type = FDKSS_INTEGER; result.integer = first ? 2 : -1;
        if (emit(sink, &result)) return 1;
        for (const char *token : first ? std::vector<const char *>{"@a", "@b"} : std::vector<const char *>{"@c"}) {
            result.type = FDKSS_STRING; result.string = token; result.string_size = 2;
            if (emit(sink, &result)) return 1;
        }
        return 0;
    };
    auto get = +[](void *user, const fdkss_value *args, size_t count, fdkss_result_fn emit, void *sink, char *, size_t) -> int {
        auto &state = *static_cast<Search *>(user); ++state.reads;
        require(count == 2, "search property arguments wrong");
        const std::string_view field(args[1].string, args[1].string_size);
        if(field=="address") {
            fdkss_value result{.type=FDKSS_STRING,.string="0x12345",.string_size=7};
            return emit(sink,&result);
        }
        if(field.starts_with("position_")) {
            fdkss_value result{.type=FDKSS_NUMBER,.number=1.25};
            return emit(sink,&result);
        }
        if(field=="entity_id") {
            const std::string_view root(args[0].string,args[0].string_size);
            fdkss_value result{.type=FDKSS_INTEGER,.integer=root=="@b"?0xffffffffLL:12};
            return emit(sink,&result);
        }
        require(field == "name" || field == "class", "search read wrong property");
        const std::string_view root(args[0].string, args[0].string_size);
        const std::string_view name = root == "@a" ? std::string_view(state.first_name) : root == "@b" ? "door.1" : "shop door";
        const std::string_view class_name = root == "@c" ? ".?AVOther@@" : ".?AVDerived@@";
        const auto value = field == "name" ? name : class_name;
        fdkss_value result{}; result.type = FDKSS_STRING; result.string = value.data(); result.string_size = value.size();
        return emit(sink, &result);
    };
    auto metadata=+[](void *,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        require(count==2 && args[0].type==FDKSS_STRING && args[1].type==FDKSS_INTEGER,"search metadata arguments");
        const bool other=std::string_view(args[0].string,args[0].string_size)=="@c";
        const char *name=other ? ".?AVOther@@" : ".?AVDerived@@";
        for(const char *text : {name,args[1].integer==0 ? name : ".?AVBase@@"}) {
            fdkss_value v{};v.type=FDKSS_STRING;v.string=text;v.string_size=std::strlen(text);if(emit(sink,&v))return 1;
        }
        for(const int64_t value : {int64_t(2),int64_t(0),int64_t(0),int64_t(0),int64_t(args[1].integer?0:1),int64_t(0),int64_t(-1),int64_t(0),int64_t(0)}) {
            fdkss_value v{};v.type=FDKSS_INTEGER;v.integer=value;if(emit(sink,&v))return 1;
        }
        return 0;
    };
    auto actor_schema=+[](void *,const fdkss_value *,size_t,fdkss_result_fn emit,void *sink,char *,size_t) {
        fdkss_value result{.type=FDKSS_INTEGER,.integer=-1};
        if(emit(sink,&result))return 1;
        for(const char *name:{"class","name","position_x","position_y","position_z"}) {
            for(const char *text:{name,std::string_view(name).starts_with("position_")?"number":"string"}) {
                result={.type=FDKSS_STRING,.string=text,.string_size=std::strlen(text)};
                if(emit(sink,&result))return 1;
            }
            result={.type=FDKSS_BOOLEAN,.boolean=false};
            if(emit(sink,&result))return 1;
        }
        return 0;
    };
    require(fdkss_register_typed_native(f.runtime,"engine.property_schema",actor_schema,nullptr)==FDKSS_OK,"position schema");
    require(fdkss_register_typed_native(f.runtime, "engine.list", list, &search) == FDKSS_OK &&
        fdkss_register_typed_native(f.runtime, "engine.get", get, &search) == FDKSS_OK &&
        fdkss_register_typed_native(f.runtime, "engine.class_info", metadata, nullptr) == FDKSS_OK && fdkss_start(f.runtime) == FDKSS_OK, "search fixture failed");
    char result[256]{};
    require(fdkss_execute(f.runtime, "Search", "return #fdk.find_objects()", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "3" && search.pages == 2 && search.reads == 0, "unfiltered search added property reads");
    search.pages = search.reads = 0;
    require(fdkss_execute(f.runtime, "Search", "return fdk.find_object('ObjectActor', 'door.').name", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "door.1" && search.pages == 1 && search.filter == "ObjectActor", "first search failed to stop early or pass class filter");
    require(fdkss_execute(f.runtime, "Search", "local a=fdk.find_objects(nil,'[0]');return #a,a[1].name", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "1\tdoor[0]", "name substring interpreted as a Lua pattern");
    require(fdkss_execute(f.runtime, "Search", "return fdk.find_object(nil,'missing')", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "nil", "missing first search did not return nil");
    require(fdkss_execute(f.runtime, "Search", "return pcall(fdk.find_objects,nil,42)", result, sizeof(result)) == FDKSS_OK &&
        std::string(result).starts_with("false\t"), "invalid name filter accepted");
    search.pages=search.reads=0;
    require(fdkss_execute(f.runtime,"Search","return #fdk.find_objects('.?AVBase@@',nil,true)",result,sizeof(result))==FDKSS_OK &&
        std::string(result)=="3" && search.filter.empty() && search.reads==0,"inherited search native prefilter");
    require(fdkss_execute(f.runtime,"Search","return #fdk.find_objects('.?AVDerived@@',nil,true)",result,sizeof(result))==FDKSS_OK &&
        std::string(result)=="2","concrete inherited search");
    search.pages=search.reads=0;
    require(fdkss_execute(f.runtime,"Search","return fdk.find_object('.?AVBase@@','door.',true).name",result,sizeof(result))==FDKSS_OK &&
        std::string(result)=="door.1" && search.pages==1,"inherited first-match stop/name filter");
    require(fdkss_execute(f.runtime,"Search","return fdk.find_object('Base',nil,true)",result,sizeof(result))==FDKSS_OK && std::string(result)=="nil","inherited exact match");
    for(const char *lua : {"return pcall(fdk.find_objects,nil,nil,true)","return pcall(fdk.find_objects,'',nil,true)","return pcall(fdk.find_objects,'Actor',nil,1)"})
        require(fdkss_execute(f.runtime,"Search",lua,result,sizeof(result))==FDKSS_OK && std::string(result).starts_with("false\t"),"inherited invalid arguments");
    search.pages = search.reads = 0;
    require(fdkss_execute(f.runtime, "Search",
        "saved=fdk.copy_scene_objects(2);local r=saved.records[1];return #saved.records,saved.truncated,r.class_name,r.name,r.address,getmetatable(r)",
        result, sizeof(result)) == FDKSS_OK && std::string(result) == "2\ttrue\t.?AVDerived@@\tdoor[0]\tnil\tnil" &&
        search.pages == 2 && search.reads == 4, "bounded copy must stop at the first extra match and return only owned values");
    search.first_name = "changed";
    require(fdkss_execute(f.runtime, "Search",
        "local now=fdk.copy_scene_objects(nil,'.?AVDerived@@','changed',true);return saved.records[1].name,#now.records,now.truncated,now.records[1].name",
        result, sizeof(result)) == FDKSS_OK && std::string(result) == "door[0]\t1\tfalse\tchanged",
        "copied descriptors must retain their values and support exact inherited filtering");
    require(fdkss_execute(f.runtime, "Search",
        "local x=fdk.copy_scene_objects(1,nil,'missing');return #x.records,x.truncated", result, sizeof(result)) == FDKSS_OK &&
        std::string(result) == "0\tfalse", "an available collection with no matches must return an empty copy");
    search.pages = 0;
    for (const char *lua : {"return pcall(fdk.copy_scene_objects,0)", "return pcall(fdk.copy_scene_objects,257)",
                            "return pcall(fdk.copy_scene_objects,2.5)"}) {
        require(fdkss_execute(f.runtime, "Search", lua, result, sizeof(result)) == FDKSS_OK &&
            std::string(result).starts_with("false\t"), "invalid scene object copy limit accepted");
    }
    require(search.pages == 0, "invalid scene object copy limit reached the collection");
    auto position=[&](const char *code) {
        require(fdkss_execute(f.runtime,"Search",code,result,sizeof(result))==FDKSS_OK,"position query");
        return std::string(result);
    };
    require(position("local s=fdk.scene_actor_position_snapshot('door.1');return s.state,s.count,s.position[3],s.actor_class")
            =="unique\t1\t1.25\t.?AVDerived@@","Sky exact position");
    search.first_name="door.1";
    require(position("local s=fdk.scene_actor_position_snapshot('door.1');return s.state,s.count,s.position")
            =="ambiguous\t2\tnil","Sky duplicate name");
    require(position("local s=fdk.scene_actor_position_snapshot('door.1','.?AVOther@@');return s.state,s.count")
            =="missing\t0","Sky exact class");
    require(position("local s=fdk.find_actor_by_entity_id(0xffffffff);return s.state,s.count,s.actor.entity_id")
            =="unique\t1\t4294967295","Unique scene entity ID");
    require(position("local s=fdk.find_actor_by_entity_id(12);return s.state,s.count,s.actor")
            =="ambiguous\t2\tnil","Shared entity ID refuses a reference");
    require(position("local s=fdk.find_actor_by_entity_id(12,'.?AVOther@@');return s.count,s.actor.name")
            =="1\tshop door","Exact class disambiguates a shared entity ID");
    require(position("local s=fdk.find_actor_by_entity_id(0);return s.state,s.count,s.actor")
            =="missing\t0\tnil","Missing entity ID");
    require(position("local s=fdk.find_unique_actor({name='door.1',entity_id=12,class_name='.?AVDerived@@'});"
                     "return s.state,s.count,s.actor.name,s.actor.entity_id")==
            "unique\t1\tdoor.1\t12","combined selector did not resolve a duplicate name and ID");
    require(position("local s=fdk.find_unique_actor({name='door.1'});return s.state,s.count,s.actor")==
            "ambiguous\t2\tnil","name only selector returned an ambiguous Actor");
    require(position("local s=fdk.find_unique_actor({class_name='.?AVOther@@'});return s.state,s.actor.name")==
            "unique\tshop door","exact class only selector");
    require(position("local s=fdk.find_unique_actor({name='shop',entity_id=12});return s.state,s.count")==
            "missing\t0","name substring matched exact selector");
    const auto before_invalid=search.pages;
    require(position(R"lua(
        for _,bad in ipairs({{},{name='a\0b'},{class_name=1},{entity_id=-1},{address='1'},{name=string.rep('a',32)}}) do
            assert(not pcall(fdk.find_unique_actor,bad))
        end
        return true
    )lua")=="true" && before_invalid==search.pages,"invalid combined selector reached collection");
    for (const char *bad : {"-1","0x100000000","1.0","'12'","12,''","12,nil,true"}) {
        const auto code=std::string("return pcall(fdk.find_actor_by_entity_id,")+bad+")";
        require(position(code.c_str()).starts_with("false\t") && before_invalid==search.pages,"Invalid entity selection");
    }
    require(position(R"lua(
        local invoke=fdk.invoke
        local addresses={scene='1',player='3',['@a']='2',['@b']='3',['@c']='4'}
        local expired,transition=false,false
        function fdk.invoke(binding,root,field,...)
            if binding=='engine.get' and field=='address' then
                if root=='@b' and expired then error('scene actor reference expired') end
                if root=='@a' and transition then addresses.player='2' end
                return addresses[root]
            end
            return invoke(binding,root,field,...)
        end
        local selected=assert(fdk.current_player_actor())
        assert(selected.name=='door.1' and selected:is_current_player())
        assert(not fdk.object('@a'):is_current_player())
        addresses.player='2'
        assert(not selected:is_current_player())
        addresses.player='3'
        expired=true
        assert(not pcall(selected.is_current_player,selected))
        expired=false
        addresses.player='5'
        assert(fdk.current_player_actor()==nil)
        addresses.player=nil
        assert(fdk.current_player_actor()==nil)
        addresses.player='3'
        transition=true
        assert(not pcall(fdk.current_player_actor))
        assert(not pcall(fdk.current_player_actor,nil))
        return true
    )lua")=="true","current player Actor selection, transition or reference expiry");

}
void test_property_schema() {
    struct SchemaFixture { unsigned calls = 0; bool bad_cursor = false; } schema;
    struct MethodFixture { unsigned calls = 0; bool duplicate = false; } methods;
    Fixture f; f.script("Schema", ""); f.create();
    auto describe = +[](void *user, const fdkss_value *args, std::size_t count,
                         fdkss_result_fn emit, void *sink, char *, std::size_t) -> int {
        auto &state = *static_cast<SchemaFixture *>(user);
        ++state.calls;
        require(count == 3 && args[0].type == FDKSS_STRING &&
            std::string_view(args[0].string, args[0].string_size) == "scene" &&
            args[1].type == FDKSS_INTEGER && args[2].type == FDKSS_INTEGER && args[2].integer == 16,
            "property schema Lua arguments");
        const bool first = args[1].integer == 0;
        fdkss_value value{};
        value.type = FDKSS_INTEGER;
        value.integer = state.bad_cursor ? args[1].integer : (first ? 1 : -1);
        if (emit(sink, &value)) return 1;
        value.type = FDKSS_STRING;
        for (const char *text : {first ? "class" : "map_id", "string"}) {
            value.string = text;
            value.string_size = std::strlen(text);
            if (emit(sink, &value)) return 1;
        }
        value.type = FDKSS_BOOLEAN;
        value.boolean = false;
        return emit(sink, &value);
    };
    auto describe_methods = +[](void *user, const fdkss_value *args, std::size_t count,
                                 fdkss_result_fn emit, void *sink, char *, std::size_t) -> int {
        if (count==1) {
            require(args[0].type==FDKSS_STRING,"Actor schema selector");
            if (std::string_view(args[0].string,args[0].string_size)=="@empty") return 0;
        } else require(count == 0, "Actor schema received extra Lua arguments");
        auto &state = *static_cast<MethodFixture *>(user);
        ++state.calls;
        constexpr fdkss_value row[]{
            {.type=FDKSS_STRING, .string="get_transform", .string_size=13},
            {.type=FDKSS_STRING, .string="actor", .string_size=5},
            {.type=FDKSS_INTEGER, .integer=0},
            {.type=FDKSS_STRING, .string="number", .string_size=6},
            {.type=FDKSS_INTEGER, .integer=16},
            {.type=FDKSS_BOOLEAN, .boolean=false},
        };
        for (int copy = 0; copy < (state.duplicate ? 2 : 1); ++copy) {
            for (const auto &value : row) if (emit(sink, &value)) return 1;
        }
        return 0;
    };
    require(fdkss_register_typed_native(f.runtime, "engine.property_schema", describe, &schema) == FDKSS_OK &&
        fdkss_register_typed_native(f.runtime, "engine.actor_method_schema", describe_methods, &methods) == FDKSS_OK &&
        fdkss_start(f.runtime) == FDKSS_OK, "engine schema fixture start");
    char response[256]{};
    require(fdkss_execute(f.runtime, "Schema",
        "local s=fdk.property_schema('scene');s[1].name='changed';local t=fdk.property_schema('scene');"
        "return #t,t[1].name,t[2].name,t[2].type,t[2].writable",
        response, sizeof(response)) == FDKSS_OK && std::string(response) == "2\tclass\tmap_id\tstring\tfalse" &&
        schema.calls == 4, "property schema pagination or copied ownership");
    schema.bad_cursor = true;
    require(fdkss_execute(f.runtime, "Schema", "return pcall(fdk.property_schema,'scene')", response, sizeof(response)) ==
        FDKSS_OK && std::string(response).starts_with("false\t"), "property schema accepted a regressing cursor");
    const auto calls = schema.calls;
    require(fdkss_execute(f.runtime, "Schema", "return pcall(fdk.property_schema,'scene',1)", response, sizeof(response)) ==
        FDKSS_OK && std::string(response).starts_with("false\t") && schema.calls == calls,
        "property schema accepted extra Lua arguments");
    require(fdkss_execute(f.runtime, "Schema",
        "local r=fdk.actor_method_schema();r[1].name='changed';local row=fdk.actor_method_schema()[1];"
        "return row.name,row.receiver,row.argument_count,row.result_type,row.result_count,row.mutates",
        response, sizeof(response)) == FDKSS_OK && std::string(response) == "get_transform\tactor\t0\tnumber\t16\tfalse" &&
        methods.calls == 2, "Actor method schema did not return typed owned values");
    require(fdkss_execute(f.runtime, "Schema", "return pcall(fdk.actor_method_schema,nil)", response, sizeof(response)) ==
        FDKSS_OK && std::string(response).starts_with("false\t") && methods.calls == 2,
        "Actor method schema accepted extra Lua arguments");
    methods.duplicate = true;
    require(fdkss_execute(f.runtime, "Schema", "return pcall(fdk.actor_method_schema)", response, sizeof(response)) ==
        FDKSS_OK && std::string(response).starts_with("false\t"), "Actor method schema accepted duplicate names");
    methods.duplicate=false;
    require(fdkss_execute(f.runtime,"Schema","return #fdk.object('@empty'):method_schema(),"
        "fdk.object('@selected'):method_schema()[1].name",response,sizeof(response))==FDKSS_OK &&
        std::string(response)=="0\tget_transform","receiver-specific method schema");
}

void test_inventory_counts() {
    Fixture f;f.script("Inventory","");f.create();
    struct State {unsigned calls=0;bool absent=false;} state;
    auto counts=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t) {
        auto &state=*static_cast<State *>(user);++state.calls;
        fdkss_value value{};
        if(state.absent)return emit(sink,&value);
        for(size_t i=0;i<count;++i) {
            value.type=FDKSS_INTEGER;
            value.integer=args[i].integer==310 ? 90001 : 0;
            if(emit(sink,&value))return 1;
        }
        return 0;
    };
    auto records=+[](void *user,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t) {
        const auto &state=*static_cast<State *>(user);
        fdkss_value value{};
        if(state.absent)return emit(sink,&value);
        const std::array<std::uint32_t,10> words{7,2,0,1,90001,0,13,0,0,0};
        if(count!=5)return 1;
        value.type=FDKSS_STRING;
        value.string=reinterpret_cast<const char *>(words.data());
        value.string_size=sizeof(words);
        return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.inventory_counts",counts,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.inventory_records",records,&state)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"inventory setup");
    char result[256]{};
    auto run=[&](const char *source) {
        require(fdkss_execute(f.runtime,"Inventory",source,result,sizeof(result))==FDKSS_OK,"inventory Lua");
        return std::string(result);
    };
    require(run("held=fdk.inventory_counts({4999,310});return held.atomic,held.counts[310],held.counts[4999],held.counts[0]")
            =="false\t90001\t0\tnil","owned inventory keyed by requested IDs");
    for(auto code:{"return pcall(fdk.inventory_counts,{})","return pcall(fdk.inventory_counts,{310,310})",
                   "return pcall(fdk.inventory_counts,{[2]=310})","return pcall(fdk.inventory_counts,{5000})",
                   "return pcall(fdk.inventory_counts,{1.0})"})
        require(run(code).starts_with("false\t") && state.calls==1,"invalid inventory selection reached native");
    state.absent=true;
    require(run("return fdk.inventory_counts({310}),held.counts[310]")=="nil\t90001","absent manager");
    state.absent=false;
    require(run("local ids={}; for i=1,64 do ids[i]=i-1 end; local s=fdk.inventory_counts(ids); return s.counts[0],s.counts[63]")
            =="0\t0","full inventory selection");
    require(run(R"lua(
        local s=fdk.inventory_records({3700,3701,310,318,0})
        local known,unknown=s.items[3700],s.items[3701]
        assert(known.acquisition_mark and known.count==7 and unknown.acquisition_mark==false and unknown.count==0)
        assert(s.items[310].count==90001 and s.items[310].acquisition_mark==nil)
        assert(s.items[318].count==13 and s.items[318].acquisition_mark==nil and s.items[0].acquisition_mark==nil)
        assert(not pcall(fdk.inventory_records,{3700,3701,310,318,2}))
        known.acquisition_mark=false
        return fdk.inventory_records({3700,3701,310,318,0}).items[3700].acquisition_mark,s.atomic
    )lua")=="true\tfalse","inventory metadata copies and incompatible marker refusal");
    state.absent=true;
    require(run("return fdk.inventory_records({3700})")=="nil","inventory records absent manager");
}
void test_player_journal_history() {
    Fixture f;
    f.script("Journal", R"lua(
        fdk.binding_kind = function() return 'typed' end
        fdk.observe_player_resources = function(_, cb) sample = cb; return 1 end
        fdk.call = function() return 'build' end
    )lua");
    f.script("KyotoJournal", R"lua(
        fdk.binding_kind = function(name)
            if name == 'engine.player_health_sample' or name == 'engine.current_scene' or name == 'engine.scene_load' then
                return 'typed'
            end
        end
        fdk.observe_player_resources = function(interval, callback)
            assert(interval == 0.04)
            sample = callback
            return 7
        end
        fdk.cancel_timer = function(token) assert(token == 7); return true end
        fdk.call = function() return 'kyoto' end
    )lua");
    std::ifstream source(FDKSS_PLAYER_JOURNAL);
    require(source.good(), "open shipped player journal");
    std::ofstream(f.root / "Journal/Scripts/main.lua", std::ios::app) << source.rdbuf();
    source.clear();
    source.seekg(0);
    std::ofstream(f.root / "KyotoJournal/Scripts/main.lua", std::ios::app) << source.rdbuf();
    f.create();
    require(fdkss_start(f.runtime)==FDKSS_OK, "journal runtime startup");
    char result[256]{};
    auto code = R"lua(
        local epoch = string.rep('a',32)
        local first = open_player_journal(epoch)
        assert(first:find('"last":null',1,true))
        assert(open_player_journal(string.rep('b',32)) == first)
        for i=1,90 do sample({state='unavailable'}) end
        local page = read_player_journal(epoch,0)
        assert(page:find('"missed":26,"latest":90',1,true))
        local n=0
        for seq in page:gmatch('"sequence":(%d+)') do
            n=n+1; assert(tonumber(seq)==26+n)
        end
        assert(n==24 and read_player_journal(epoch,90):find('"samples":[]',1,true))
        assert(not pcall(read_player_journal,string.rep('b',32),0))
        assert(not pcall(read_player_journal,epoch,91))
        sample({state='present',scope=1,hp=84,max_hp=120,ep=18,max_ep=20,cp=80,max_cp=200})
        local row=fdk.decode_json(read_player_journal(epoch,90)).samples[1]
        assert(row.state=='present' and row.hp==84 and row.max_hp==120 and row.ep==18 and row.max_ep==20 and
               row.cp==80 and row.max_cp==200)
        return true
    )lua";
    require(fdkss_execute(f.runtime,"Journal",code,result,sizeof(result))==FDKSS_OK &&
            std::string(result)=="true","shipped player journal history, cursor and epoch");
    auto health_code = R"lua(
        local epoch = string.rep('a',32)
        open_player_journal(epoch)
        sample({state='unavailable'})
        sample({state='present',scope=1,hp=84,max_hp=120})
        local page = fdk.decode_json(read_player_journal(epoch,0))
        assert(page.latest==2 and page.samples[1].state=='unavailable')
        assert(page.samples[1].hp==nil and page.samples[1].scope==nil)
        local row=page.samples[2]
        assert(row.state=='present' and row.scope==1 and row.hp==84 and row.max_hp==120)
        assert(row.ep==nil and row.max_ep==nil and row.cp==nil and row.max_cp==nil)
        return true
    )lua";
    require(fdkss_execute(f.runtime,"KyotoJournal",health_code,result,sizeof(result))==FDKSS_OK &&
            std::string(result)=="true","shipped Kyoto HP-only journal sample");
    require(fdkss_reload(f.runtime,"KyotoJournal")==FDKSS_OK,"reload shipped Kyoto health journal");
    require(fdkss_execute(f.runtime,"KyotoJournal","sample({state='present',scope=1,hp=84,max_hp=120});"
            "return stop_player_journal() and not stop_player_journal()",result,sizeof(result))==FDKSS_OK &&
            std::string(result)=="true","shipped Kyoto health journal cancellation");
    std::vector<std::string> kinds;
    for (const auto &line : f.logs) {
        constexpr auto prefix = std::string_view{"KyotoJournal:{\"kind\":\""};
        if (line.starts_with(prefix)) kinds.push_back(line.substr(prefix.size(),line.find('"',prefix.size())-prefix.size()));
    }
    require(kinds==std::vector<std::string>{"start","sample","sample","stop","start","sample","stop"},
            "replacement journal header appeared before the previous stop");
}
void test_quartz_bindings() {
    Fixture f;
    fs::create_directories(f.root);
    f.script("QuartzBindings", "");
    f.create();
    struct SlotState { int count=6, item=4100, level_offset=0; } slot_state;
    auto &slot_count=slot_state.count;
    auto slots = +[](void *user, const fdkss_value *args, size_t count, fdkss_result_fn emit, void *sink, char *, size_t) {
        if (count != 1 || args[0].type != FDKSS_INTEGER) return 1;
        fdkss_value value{};
        const auto &state=*static_cast<SlotState *>(user);
        if (state.count == -2) return 1;
        if (args[0].integer == 1 || state.count == -1) return emit(sink, &value);
        int n = args[0].integer == 2 ? 0 : state.count;
        value.type = FDKSS_INTEGER;
        value.integer = n;
        if (emit(sink, &value)) return 1;
        for (int i=0; i<2*n; ++i) {
            value.integer = i < n ? (i == 0 ? 65535 : state.item) : i-n+state.level_offset;
            if (emit(sink, &value)) return 1;
        }
        return 0;
    };
    int observed_stock = 3;
    auto inventory = +[](void *user, const fdkss_value *args, size_t count, fdkss_result_fn emit, void *sink, char *, size_t) {
        fdkss_value value{};
        const int stock=*static_cast<int *>(user);
        if (stock==-1) return emit(sink,&value);
        if (stock==-2) return 1;
        value.type = FDKSS_INTEGER;
        for (size_t i=0; i<count; ++i) {
            if (args[i].integer==310) value.integer=90001;
            else if (args[i].integer==3701) value.integer=stock;
            else if (args[i].integer==4100) value.integer=0;
            else return 1;
            if (emit(sink,&value)) return 1;
        }
        return 0;
    };
    int definition_mode=0;
    auto definitions=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t) {
        auto mode=*static_cast<int *>(user);
        fdkss_value value{};
        if(mode==1)return emit(sink,&value);
        std::array<std::uint32_t,128> words{};
        std::size_t used=0;
        for(size_t i=0;i<count;++i) {
            if(args[i].integer==4999)continue;
            words[used++]=mode==2 ? 4998 : static_cast<unsigned>(args[i].integer);
            words[used++]=args[i].integer==4100 ? 99 : 0;
        }
        value.type=FDKSS_STRING;
        value.string=reinterpret_cast<const char *>(words.data());
        value.string_size=used*sizeof(words[0]);
        return emit(sink,&value);
    };
    auto named_definitions=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t) {
        auto mode=*static_cast<int *>(user);
        std::vector<std::uint32_t> words;
        std::string names;
        for(size_t i=0;i<count;++i) {
            auto id=static_cast<unsigned>(args[i].integer);
            if(id==4999)continue;
            words.push_back(id);words.push_back(99);
            const std::string name=id==4100 ? "Example" : "";
            std::uint16_t length=id==317 ? UINT16_MAX : static_cast<std::uint16_t>(name.size());
            names.append(reinterpret_cast<const char *>(&length),2);
            names+=name;
        }
        fdkss_value value{};
        value.type=FDKSS_STRING;
        value.string=reinterpret_cast<const char *>(words.data());value.string_size=words.size()*4;
        if(emit(sink,&value))return 1;
        if(mode==3)names+="!";
        value.string=names.data();value.string_size=names.size();
        return emit(sink,&value);
    };
    std::array<std::uint32_t,100> ids;
    ids.fill(65535);
    ids[0]=0; ids[3]=37; ids[9]=0; ids[40]=0xffffffff; ids[99]=65534;
    auto keys = +[](void *user, const fdkss_value *, size_t count, fdkss_result_fn emit, void *sink, char *, size_t) {
        if (count) return 1;
        auto &ids=*static_cast<std::array<std::uint32_t,100> *>(user);
        fdkss_value value{};
        value.type=FDKSS_STRING;
        value.string=reinterpret_cast<const char *>(ids.data());
        value.string_size=sizeof(ids);
        return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.stored_character_ids",keys,&ids)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.quartz_slots",slots,&slot_state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.item_definitions",definitions,&definition_mode)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.named_item_definitions",named_definitions,&definition_mode)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.inventory_counts",inventory,&observed_stock)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK, "Quartz binding fixture startup");
    auto run = [&](const char *source) {
        char result[512]{};
        if (fdkss_execute(f.runtime,"QuartzBindings",source,result,sizeof(result))!=FDKSS_OK)
            throw std::runtime_error(std::string("Quartz binding Lua failed. ")+fdkss_last_error(f.runtime));
        return std::string(result);
    };
    require(run(R"lua(
        local preview=fdk.quartz_stock_requirements
        local result=preview(0,{3701,4100,3701,3701,3701,3701})
        local a,b=table.unpack(result.items)
        assert(a.item_id==3701 and a.desired_slots==5 and a.currently_slotted==0 and
               a.additional_copies==5 and a.observed_inventory==3 and a.shortfall_against_observed_count==2)
        assert(b.item_id==4100 and b.currently_slotted==5 and b.additional_copies==0 and
               b.observed_inventory==0 and b.shortfall_against_observed_count==0)
        assert(#preview(0,{0,0,0,0,0,0}).items==0)
        local unknown=preview(0,{65535,0,0,0,0,0}).items[1]
        assert(unknown.currently_slotted==1 and unknown.observed_inventory==nil and unknown.shortfall_against_observed_count==nil)
        assert(preview(1,{0,0,0,0,0,0})==nil and not pcall(preview,0,{0,0,0,0,0,0,0}))
        assert(not pcall(preview,0,{0,0,0,0,0,-1}) and not pcall(preview,0,{0,0,0,0,0,0,extra=1}))
        local invoke=fdk.invoke
        local calls=0
        fdk.invoke=function(name,...)
            if name=='engine.quartz_slots' then
                calls=calls+1
                if calls==2 then return 0 end
            end
            return invoke(name,...)
        end
        local ok=pcall(preview,0,{4100,0,0,0,0,0})
        fdk.invoke=invoke
        return not ok and calls==2
    )lua")=="true","whole-loadout stock requirements and changing equipment");
    require(run(R"lua(
        local original=fdk.invoke
        local count,allowed,minimum,scope,element=6,65535,1,0,0
        local equipped,levels={0,0,0,0,0,0,0},{1,1,1,1,1,1,1}
        local changed,reads=false,0
        fdk.invoke=function(name,...)
            if name=='engine.quartz_slots' then
                reads=reads+1
                if changed and reads==2 then return 0 end
                local data={count}
                for i=1,count do data[#data+1]=equipped[i] end
                for i=1,count do data[#data+1]=levels[i] end
                return table.unpack(data)
            elseif name=='engine.quartz_catalog' then
                return count,string.pack('<I2BBI2',3700,9,scope,count==7 and minimum+1 or 0)
            elseif name=='engine.orbment_slot_definitions' then
                return count,string.rep(string.char(1,element,0),count)
            elseif name=='engine.quartz_item_definitions' then
                return string.pack('<I4I4I4I4',3700,5,1,allowed)
            end
            return original(name,...)
        end
        for _,capacity in ipairs({6,7}) do
            count=capacity
            local target={3700,0,0,0,0,0}
            if count==7 then target[7]=0 end
            local function expect(reason,code)
                local r=fdk.quartz_install_checks(1,target)
                assert(#r.checks==count and r.current.slots[1].item_id==equipped[1])
                local first=r.checks[1]
                assert(first.index==0 and first.item_id==3700 and first.reason==reason and first.code==code)
                assert(r.checks[2].reason=='removal' and r.checks[2].code==nil)
            end
            expect('compatible',0)
            allowed=2; element=3; expect('character_restriction',count==7 and 8 or 3)
            allowed=1; expect('slot_element',count==7 and 5 or 3)
            element=0; levels[1]=0; expect('slot_level',3)
            levels[1]=1; equipped[2]=3700; scope=1; expect('character_duplicate',1)
            scope=2; expect('line_duplicate',2)
            equipped[2]=4711; expect('missing_duplicate_input',nil)
            equipped[1],equipped[2],scope=3700,0,0; expect('already_equipped',count==7 and 4 or 3)
            equipped[1]=0
            reads,changed=0,true
            assert(not pcall(fdk.quartz_install_checks,1,target) and reads==2)
            changed=false
        end
        fdk.invoke=original
        return true
    )lua")=="true","per-build Quartz install reasons, precedence, missing inputs and equipment recheck");
    require(run(R"lua(
        local original=fdk.invoke
        local capacity,stock_reads,unstable=6,0,false
        fdk.invoke=function(name,...)
            if name=='engine.quartz_slots' then
                local words={capacity}
                for i=1,capacity do words[#words+1]=i==1 and 1001 or 0 end
                for i=1,capacity do words[#words+1]=2 end
                return table.unpack(words)
            elseif name=='engine.orbment_slot_definitions' then
                return capacity,string.rep(string.char(1,0,0),capacity)
            elseif name=='engine.inventory_items' then
                stock_reads=stock_reads+1
                local rows={string.pack('<I4I4',89,2)}
                for id=1001,1067 do rows[#rows+1]=string.pack('<I4I4',id,unstable and stock_reads==2 and 3 or 1) end
                return table.concat(rows)
            elseif name=='engine.quartz_catalog' then
                local rows={}
                for id=1001,1067 do rows[#rows+1]=string.pack('<I2BBI2',id,0,0,capacity==7 and 1 or 0) end
                return capacity,table.concat(rows)
            elseif name=='engine.quartz_item_definitions' then
                local rows={}
                for _,id in ipairs({...}) do
                    if id~=1067 then rows[#rows+1]=string.pack('<I4I4I4I4',id,0,1,65535) end
                end
                return table.concat(rows)
            elseif name=='engine.named_item_definitions' then
                local rows,names={},{}
                for _,id in ipairs({...}) do
                    rows[#rows+1]=string.pack('<I4I4',id,99)
                    names[#names+1]=string.pack('<I2',1)..'Q'
                end
                return table.concat(rows),table.concat(names)
            end
            return original(name,...)
        end
        for _,n in ipairs({6,7}) do
            capacity=n
            local p=fdk.quartz_slot_options(1,0)
            assert(#p.options==64 and p.next_item_id==1065 and p.options[1].reason=='already_equipped')
            local next_page=fdk.quartz_slot_options(1,0,p.next_item_id)
            assert(#next_page.options==3 and next_page.next_item_id==nil)
            assert(next_page.options[1].name=='Q' and next_page.options[1].count==1 and next_page.options[1].code==0)
            assert(next_page.options[3].code==nil and next_page.options[3].reason=='missing_input')
            assert(#fdk.quartz_slot_options(1,0,4999).options==0 and not pcall(fdk.quartz_slot_options,1,n))
        end
        stock_reads,unstable=0,true
        local ok=pcall(fdk.quartz_slot_options,1,0)
        fdk.invoke=original
        return not ok and stock_reads==2
    )lua")=="true","Quartz slot option paging, candidate counts, unverified rows and stock changes");
    require(run("local s=fdk.item_definitions({4999,310,4100});return s.missing_ids[1],s.items[310].stack_size,"
                "s.items[310].return_limit,s.items[4100].return_limit,s.atomic")==
            "4999\t0\t99999\t99\tfalse","missing and special item stack definitions");
    require(run(R"lua(
        local invoke=fdk.invoke
        local capacity,bytes=6,string.char(255,0,1,2,4,0)
        fdk.invoke=function(name,...)
            if name=='engine.orbment_slot_definitions' then
                if not capacity then return nil end
                return capacity,bytes
            end
            return invoke(name,...)
        end
        local s=fdk.orbment_slot_definitions(0)
        assert(s.slots[1].level_bypass and s.slots[2].level_bypass==false and s.slots[2].index==1)
        assert(s.slots[2].element_restriction==4 and s.slots[1].line_id==255)
        capacity=7
        assert(not pcall(fdk.orbment_slot_definitions,0))
        bytes=string.char(255,0,0)
        assert(fdk.orbment_slot_definitions(0).slots[1].level_bypass==nil)
        bytes=''
        assert(#fdk.orbment_slot_definitions(654).slots==0)
        capacity=nil
        assert(fdk.orbment_slot_definitions(0)==nil and not pcall(fdk.orbment_slot_definitions,65535))
        fdk.invoke=invoke
        return true
    )lua")=="true","per-build Orbment slot rules");
    require(run(R"lua(
        local invoke=fdk.invoke
        local capacity,raw,items=7,nil,nil
        local function row(id,group,flags,word) return string.pack('<I2BBI2',id,group,flags,word) end
        fdk.invoke=function(name,...)
            if name=='engine.quartz_catalog' then
                if raw==nil then return nil end
                return capacity,raw
            elseif name=='engine.quartz_item_definitions' then
                return items
            elseif name=='engine.inventory_items' then
                return string.pack('<I4I4I4I4',3701,1,3702,2)
            elseif name=='engine.orbment_slot_definitions' then
                return 6,string.rep(string.char(1,0,1),6)
            end
            return invoke(name,...)
        end
        assert(fdk.quartz_catalog()==nil)
        local a=row(3701,4,3,0)
        for _,bad in ipairs({'', 'short', a..a, row(0,0,0,0), row(5000,0,0,0), row(3700,1,4,0)}) do
            raw=bad
            assert(not pcall(fdk.quartz_catalog))
        end
        raw=a..row(3702,1,2,2)
        local rules=fdk.quartz_catalog().items
        assert(rules[3701].duplicate_scope=='character' and rules[3701].minimum_slot_level==0xffffffff)
        assert(rules[3702].duplicate_scope=='line' and rules[3702].minimum_slot_level==1)
        capacity=6
        assert(not pcall(fdk.quartz_catalog))
        raw=a..row(3702,1,0,0)
        assert(fdk.quartz_catalog().items[3701].minimum_slot_level==nil)
        raw=raw..row(4100,4,0,0)
        assert(fdk.quartz_item_definitions({3701})==nil)
        items=string.pack('<I4I4I4I4I4',3702,2,2,5,0)
        local d=fdk.quartz_item_definitions({3701,3702})
        assert(d.missing_ids[1]==3701 and not d.items[3702].any_character and d.items[3702].characters[2]==0)
        items=string.pack('<I4I4I4I4',3702,2,1,5)
        items=string.pack('<I4I4I4I4',3702,2,1,65535)
        assert(fdk.quartz_item_definitions({3702}).items[3702].any_character)
        items=''
        for _,bad in ipairs({'xx',string.pack('<I4I4I4',3702,1,0),string.pack('<I4I4I4',3702,1,2),
                              string.pack('<I4I4I4I4',3701,1,1,0),string.pack('<I4I4I4I4',3702,256,1,0)}) do
            items=bad
            assert(not pcall(fdk.quartz_item_definitions,{3702}))
        end
        fdk.invoke=invoke
        return true
    )lua")=="true","Quartz duplicate scopes, Sky level rules and item declarations");
    require(run(R"lua(
        local invoke=fdk.invoke
        local raw
        fdk.invoke=function(name,...)
            if name=='engine.inventory_items' then return raw end
            return invoke(name,...)
        end
        assert(fdk.inventory_items()==nil)
        raw=''
        assert(#fdk.inventory_items().items==0)
        local function pair(id,count) return string.pack('<I4I4',id,count) end
        for _,bad in ipairs({'x',pair(5000,1),pair(318,65536),pair(310,0x20000000),pair(4,0),
                             pair(4,1)..pair(4,2),pair(4,1)..pair(3,2)}) do
            raw=bad
            assert(not pcall(fdk.inventory_items))
        end
        local pairs={}
        for id=0,63 do pairs[#pairs+1]=pair(id,1) end
        raw=table.concat(pairs)..pair(310,90001)..pair(4100,17)
        assert(not pcall(fdk.inventory_items,1))
        local s=fdk.inventory_items()
        fdk.invoke=invoke
        return #s.items,s.items[65].count,s.atomic
    )lua")=="66\t90001\tfalse","owned held item rows and wire refusal");
    require(run(R"lua(
        local invoke,kind,every,engine=fdk.invoke,fdk.binding_kind,fdk.every,fdk.engine
        local raw,switch,tick
        local scene={address='scene1',map_id='field'}
        fdk.engine={scene=scene}
        fdk.invoke=function(name)
            assert(name=='engine.inventory_items')
            if switch then scene.address=switch; switch=nil end
            return raw
        end
        fdk.binding_kind=function() return 'typed' end
        fdk.every=function(seconds,fn) tick=fn; return 41 end
        local events,interruptions={},0
        assert(fdk.observe_inventory_changes(.1,function(event)
            events[#events+1]=event
        end,function() interruptions=interruptions+1 end)==41)
        local function row(id,count) return string.pack('<I4I4',id,count) end
        raw=row(1,2)..row(310,80000); tick(); tick()
        assert(#events==1 and events[1].initial and events[1].held==2 and events[1].atomic==false)
        assert(events[1].changes[1].before==nil and events[1].changes[2].delta==nil)
        events[1].changes[1].after=999
        raw=row(5,1)..row(310,79998); tick()
        local c=events[2].changes
        assert(not events[2].initial and #c==3 and c[1].item_id==1 and c[1].before==2 and c[1].after==0)
        assert(c[2].item_id==5 and c[2].before==0 and c[2].delta==1 and c[3].delta==-2)
        raw=nil; tick(); tick()
        raw='x'; tick()
        assert(interruptions==1 and #events==2)
        raw=''; tick()
        assert(events[3].initial and events[3].held==0 and #events[3].changes==0)
        raw=row(5,3); switch='scene2'; tick()
        assert(#events==3 and interruptions==2)
        tick()
        scene.map_id='second'; tick()
        assert(#events==5 and events[4].initial and events[5].initial and events[5].map_id=='second')
        assert(events[5].changes[1].before==nil and events[5].changes[1].after==3)
        fdk.invoke,fdk.binding_kind,fdk.every,fdk.engine=invoke,kind,every,engine
        return true
    )lua")=="true","field inventory deltas, absent samples and changed field baselines");
    definition_mode=1;
    require(run("return fdk.item_definitions({4100})")=="nil","absent item table");
    definition_mode=2;
    require(run("return pcall(fdk.item_definitions,{4100})").starts_with("false\t"),"unexpected definition ID");
    definition_mode=0;
    require(run("local s=fdk.item_definitions({4100,310,317,4999},true);return s.items[4100].name,"
                "#s.items[310].name,s.items[317].name,s.missing_ids[1]")=="Example\t0\tnil\t4999",
            "named item definitions distinguish empty, absent name, and missing rows");
    definition_mode=3;
    require(run("return pcall(fdk.item_definitions,{4100},true)").starts_with("false\t"),"extra name bytes refused");
    definition_mode=0;
    for (int n : {6,7}) {
        slot_count = n;
        require(run("local s=fdk.quartz_slots(0); local last=s.slots[#s.slots]; return #s.slots,last.level")
                ==std::to_string(n)+"\t"+std::to_string(n-1),"Quartz slots");
    }
    require(run("local s=fdk.stored_characters(); local c=s.characters; return #c,c[1].char_id,c[1].records,c[2].char_id,c[3].char_id,s.excluded_records")
            =="3\t0\t2\t37\t65534\t96","Direct character lookup IDs including duplicates and excluded records");
    require(run("return pcall(fdk.quartz_slots,65535)").starts_with("false\t"),"Invalid character ID");
    run(R"(
        local ids={3701,4100}
        stock_events={}; failures=0
        stock_timer=fdk.observe_inventory_counts(ids,.01,function(now,old,initial)
            if now then assert(now[4100]==0) end
            stock_events[#stock_events+1]=tostring(now and now[3701])..'/'..tostring(old and old[3701])..'/'..tostring(initial)
            if now then now[3701]=999 end
        end,function() failures=failures+1 end)
        ids[1]=4999
    )");
    for(int stock:{3,3,2,-1,-1,0,-2,7}){
        observed_stock=stock;
        require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"inventory observation tick");
    }
    require(run("return table.concat(stock_events,','),failures,fdk.cancel_timer(stock_timer)")==
            "3/nil/true,2/3/false,nil/2/false,0/nil/false\t1\tfalse","selected stock changes and cancellation");
    run(R"(
        quartz_events={}; quartz_failures=0
        local function describe(snapshot)
            if not snapshot then return 'nil' end
            assert(snapshot.char_id==0 and snapshot.atomic==false)
            if not snapshot.present then assert(#snapshot.slots==0); return 'absent' end
            local last=snapshot.slots[#snapshot.slots]
            assert(last.index==#snapshot.slots-1)
            return last.item_id..':'..last.level
        end
        assert(not pcall(fdk.observe_quartz_slots,65535,.01,print))
        quartz_timer=fdk.observe_quartz_slots(0,.01,function(now,old,initial)
            quartz_events[#quartz_events+1]=describe(now)..'/'..describe(old)..'/'..tostring(initial)
            if now and now.present then now.slots[#now.slots].item_id=99 end
        end,function(reason) assert(type(reason)=='string'); quartz_failures=quartz_failures+1 end)
    )");
    const SlotState samples[]={{6,4100,0},{6,4100,0},{6,4101,0},{6,4101,2},{0},{-1},{-1},
                               {7,4100,0},{-2},{6,4100,0}};
    for(const auto &sample:samples) {
        slot_state=sample;
        require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"Quartz slot observation tick");
    }
    require(run("return table.concat(quartz_events,','),quartz_failures,fdk.cancel_timer(quartz_timer)")==
            "4100:5/nil/true,4101:5/4100:5/false,4101:7/4101:5/false,absent/4101:7/false,"
            "nil/absent/false,4100:6/nil/false\t1\tfalse","Quartz item, level, absence, isolation and retirement");

}
void test_property_snapshot() {
    enum class Mode { present, absent, replaced, wrong_type, read_failed };
    struct Sample {
        Mode mode=Mode::present;
        unsigned reads=0,address_reads=0,slot_reads=0;
        unsigned count_reads=0;
        int slot_count=479;
        bool change_after_lookup=false;
        int hp=10;
        double x=1.5;
        bool replace_slot=false;
        const char *slot_token="@fixture";
    } sample;
    Fixture f;
    f.script("PropertyCopy", "");
    f.create();
    auto schema = +[](void *, const fdkss_value *args, size_t count, fdkss_result_fn emit,
                       void *sink, char *, size_t) -> int {
        require(count == 3 && args[0].type == FDKSS_STRING && args[1].integer == 0 &&
            args[2].integer == 16, "snapshot declaration query signature");
        const std::string_view root(args[0].string,args[0].string_size);
        if (root != "player" && root != "actor") return 1;
        auto text = [](const char *s) { return fdkss_value{.type=FDKSS_STRING,.string=s,.string_size=std::strlen(s)}; };
        const fdkss_value end{.type=FDKSS_INTEGER,.integer=-1};
        const fdkss_value read_only{.type=FDKSS_BOOLEAN,.boolean=false};
        if (emit(sink,&end)) return 1;
        const char *names[][2]{{"class","string"},{"address","string"},
            {root=="player" ? "hp" : "position_x",root=="player" ? "integer" : "number"},
            {root=="player" ? "state" : "name",root=="player" ? "boolean" : "string"}};
        for (const auto &pair : names) {
            const auto name=text(pair[0]),type=text(pair[1]);
            if (emit(sink,&name) || emit(sink,&type) || emit(sink,&read_only)) return 1;
        }
        if (root=="player") {
            const auto name=text("max_hp"),type=text("integer");
            if (emit(sink,&name) || emit(sink,&type) || emit(sink,&read_only)) return 1;
        }
        if (root=="actor") {
            for (auto axis : {"position_y","position_z","rotation_x","rotation_y","rotation_z","rotation_w"}) {
                const auto name=text(axis), type=text("number");
                if (emit(sink,&name) || emit(sink,&type) || emit(sink,&read_only)) return 1;
            }
        }
        return 0;
    };
    auto property = +[](void *opaque, const fdkss_value *args, size_t count, fdkss_result_fn emit,
                          void *sink, char *error, size_t capacity) -> int {
        auto &sample=*static_cast<Sample *>(opaque);
        ++sample.reads;
        require(count==2 && args[0].type==FDKSS_STRING && args[1].type==FDKSS_STRING, "wrong snapshot arguments");
        const std::string_view root(args[0].string,args[0].string_size);
        const std::string_view name(args[1].string,args[1].string_size);
        fdkss_value value{};
        if (root=="scene" && name=="map_id") {
            value={.type=FDKSS_STRING,.string="fixture-map",.string_size=11};
            return emit(sink,&value);
        }
        require(root=="player" || root=="@fixture" || root=="@fixture2", "wrong snapshot receiver");
        if (name=="address") {
            ++sample.address_reads;
            if (sample.mode==Mode::absent) return emit(sink,&value);
            const auto *address=sample.mode==Mode::replaced && sample.address_reads>1 ? "0x20000" : "0x10000";
            value={.type=FDKSS_STRING,.string=address,.string_size=7};
        } else if (name=="class") {
            value={.type=FDKSS_STRING,.string="Character",.string_size=9};
        } else if (name=="name") {
            value={.type=FDKSS_STRING,.string="\xff",.string_size=1};
        } else if (name=="hp") {
            if (sample.mode==Mode::read_failed) {
                std::snprintf(error,capacity,"model property read failed");
                return 1;
            }
            value=sample.mode==Mode::wrong_type ? fdkss_value{.type=FDKSS_NUMBER,.number=10} :
                fdkss_value{.type=FDKSS_INTEGER,.integer=sample.hp};
        } else if (name=="rotation_x" || name=="rotation_y" || name=="rotation_z" || name=="rotation_w") {
            value={.type=FDKSS_NUMBER,.number=name=="rotation_w" ? sample.x : 0.0};
        } else if (name=="position_x") {
            value={.type=FDKSS_NUMBER,.number=sample.x};
        } else if (name=="position_y" || name=="position_z") {
            value={.type=FDKSS_NUMBER,.number=name=="position_y" ? 7.0 : -2.0};
        } else if (name=="state") {
            value={.type=FDKSS_BOOLEAN,.boolean=false};
        } else {
            require(false,"unexpected property selected");
        }
        return emit(sink,&value);
    };
    const char *kind="actor";
    unsigned resource_copies=0;
    auto copy_resources=+[](void *opaque,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        if (count!=1 || args[0].type!=FDKSS_STRING || std::string_view(args[0].string,args[0].string_size)!="@fixture") return 1;
        ++*static_cast<unsigned *>(opaque);
        for (auto n : {10,20,3,6,7,9}) {
            fdkss_value value{.type=FDKSS_INTEGER,.integer=n};
            if (emit(sink,&value)) return 1;
        }
        return 0;
    };
    auto classify=+[](void *opaque,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        if (count!=1 || args[0].type!=FDKSS_STRING) return 1;
        const std::string_view receiver(args[0].string,args[0].string_size);
        if (receiver!="@fixture" && receiver!="@fixture2") return 1;
        const auto value=*static_cast<const char **>(opaque);
        const fdkss_value row{.type=FDKSS_STRING,.string=value,.string_size=std::strlen(value)};
        return emit(sink,&row);
    };
    auto slot=+[](void *opaque,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &sample=*static_cast<Sample *>(opaque);
        require(count==4 && args[0].type==FDKSS_STRING && args[0].string_size==4 &&
                args[0].string[0]==1 && args[1].type==FDKSS_INTEGER &&
                args[2].type==FDKSS_STRING && std::string_view(args[2].string,args[2].string_size)=="Character",
                "invalid guarded Scene slot arguments");
        fdkss_value result{};
        if(args[1].integer!=5 || (args[3].type!=FDKSS_NIL &&
           (args[3].type!=FDKSS_STRING || std::string_view(args[3].string,args[3].string_size)!="\xff")))
            return emit(sink,&result);
        const char *token=++sample.slot_reads>1 && sample.replace_slot ? "@replaced" : sample.slot_token;
        result={.type=FDKSS_STRING,.string=token,.string_size=std::strlen(token)};
        return emit(sink,&result);
    };
    auto slot_page=+[](void *opaque,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &sample=*static_cast<Sample *>(opaque);
        if(count!=3 || args[0].type!=FDKSS_STRING || args[0].string_size!=4 || args[0].string[0]!=1 ||
           args[1].type!=FDKSS_INTEGER || args[2].type!=FDKSS_INTEGER)return 1;
        if(args[1].integer==1 && args[2].integer==1) {
            ++sample.count_reads;
            fdkss_value value{};
            if(sample.slot_count<0)return emit(sink,&value);
            value.type=FDKSS_INTEGER;
            value.integer=sample.slot_count+(sample.change_after_lookup && sample.count_reads%2==0 ? 1 : 0);
            if(emit(sink,&value))return 1;
            value.integer=value.integer>1 ? 2 : 0;
            if(emit(sink,&value))return 1;
            // The first direct slot is empty, but still contributes to the count.
            value={.type=FDKSS_STRING,.string="",.string_size=0};
            return emit(sink,&value);
        }
        const bool capped=args[1].integer==4096;
        fdkss_value value{.type=FDKSS_INTEGER,.integer=capped ? 5000 : 4};
        if(emit(sink,&value))return 1;
        value.integer=capped ? 0 : 3;
        if(emit(sink,&value))return 1;
        std::string bytes(capped ? 0 : 164,'\0');
        if(!capped) {
            bytes[0]=2;
            std::memcpy(bytes.data()+4,"Character",9);
            bytes[132]='\xff';
            if(sample.replace_slot)bytes.back()='X';
        }
        value.type=FDKSS_STRING;value.string=bytes.data();value.string_size=bytes.size();
        return emit(sink,&value);
    };
    auto paths=+[](void *opaque,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        if(count)return 1;
        auto &sample=*static_cast<Sample *>(opaque);
        const std::array<std::uint32_t,8> rows{0,4,1,8,sample.replace_slot ? 0u : 1u,5,2,3};
        const fdkss_value value{.type=FDKSS_STRING,.string=reinterpret_cast<const char *>(rows.data()),.string_size=sizeof(rows)};
        return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.actor_property_kind",classify,&kind)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.character_resources",copy_resources,&resource_copies)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.property_schema",schema,nullptr) == FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.get",property,&sample) == FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.scene_actor_at_path",slot,&sample) == FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.scene_actor_slots_by_path",slot_page,&sample) == FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.scene_paths",paths,&sample) == FDKSS_OK &&
        fdkss_start(f.runtime) == FDKSS_OK, "property snapshot setup failed");
    char result[512]{};
    auto run = [&](const char *lua) {
        require(fdkss_execute(f.runtime,"PropertyCopy",lua,result,sizeof(result)) == FDKSS_OK, "property snapshot Lua");
        return std::string(result);
    };
    require(run("held=fdk.copy_object_properties('player',{'class','hp','position_x','state'});"
        "return held.root,held.atomic,held.values.class,held.values.hp,held.values.position_x,held.values.state,"
        "held.values.address,getmetatable(held.values)") == "player\tfalse\tCharacter\t10\t1.5\tfalse\tnil\tnil",
        "snapshot types and copied values");
    require(run("actor=fdk.object('@fixture');actor_copy=actor:copy_properties({'class','position_x'});"
                "return actor_copy.root,actor_copy.values.class,actor_copy.values.position_x,"
                "actor_copy.values.address,actor_copy.atomic")=="actor\tCharacter\t1.5\tnil\tfalse","Actor properties");
    const auto actor_reads=sample.reads;
    require(run("return pcall(actor.copy_properties,actor,{'hp'})").starts_with("false\t") &&
            run("return pcall(actor.copy_properties,actor,{'address'})").starts_with("false\t") &&
            actor_reads==sample.reads,"Actor schema field scope");
    kind="character";
    require(run(R"(
        local available={}
        for _,s in ipairs(actor:property_schema(true)) do
            assert(not available[s.name])
            available[s.name]=s
        end
        assert(available.hp and available.position and not available.hp.writable)
        local a=actor:copy_properties({'hp','max_hp','position'})
        assert(a.values.max_hp==20)
        return a.root,a.values.hp,a.values.position[2],(pcall(fdk.copy_object_properties,'@fixture',{'hp'}))
    )")=="actor\t10\t7.0\tfalse" && resource_copies==1,"character-specific and inherited declarations");
    kind="object";
    require(run("local s=actor:property_schema(true);return #s,s[1].name,s[2].name,"
                "(pcall(actor.copy_properties,actor,{'position'}))")=="2\tclass\taddress\tfalse",
            "unverified Actor base only exposes diagnostic identity");
    kind="actor";
    sample.mode=Mode::replaced;sample.address_reads=0;
    require(run("return pcall(actor.copy_properties,actor,{'class'})").starts_with("false\t") &&
            run("return actor_copy.values.position_x")=="1.5","Actor changed across copy");
    sample.mode=Mode::present;
    sample.hp=20;
    require(run("local new=fdk.copy_object_properties('player',{'hp'});return held.values.hp,new.values.hp") ==
        "10\t20", "prior property copy changed");
    const auto reads=sample.reads;
    for (const auto *code : {
        "return pcall(fdk.copy_object_properties,'player',{'hp','address'})",
        "return pcall(fdk.copy_object_properties,'player',{'hp','unknown'})",
        "return pcall(fdk.copy_object_properties,'player',{'hp','hp'})",
        "return pcall(fdk.copy_object_properties,'player',{[1]='hp',[3]='state'})",
        "return pcall(fdk.copy_object_properties,'player',{'hp', extra=true})",
        "return pcall(fdk.copy_object_properties,'player',{'hp'},nil)"}) {
        require(run(code).starts_with("false\t") && sample.reads==reads, "invalid snapshot selection read a receiver");
    }
    sample.mode=Mode::absent;
    require(run("return fdk.copy_object_properties('player',{'hp'})") == "nil" && sample.reads==reads+2,
        "verified missing root did not return nil");
    for (auto mode : {Mode::replaced,Mode::wrong_type,Mode::read_failed}) {
        sample.mode=mode;
        sample.address_reads=0;
        require(run("return pcall(fdk.copy_object_properties,'player',{'hp'})").starts_with("false\t"),
            "snapshot ignored receiver replacement, failed read or changed property type");
    }
    sample.mode=Mode::present;
    run(R"(
        events={}
        local selected={'hp','state'}
        listener=fdk.observe_object_properties('player',selected,.01,function(current,previous,initial)
            local function hp(sample)
                if not sample then return 'absent' end
                assert(sample.root=='player' and sample.atomic==false and sample.values.state==false)
                return sample.values.hp
            end
            events[#events+1]=table.concat({hp(current),hp(previous),tostring(initial)},'/')
            if current then current.values.hp=-999 end
            if previous then previous.values.hp=-999 end
        end)
        selected[1]='unknown'
    )");
    auto tick = [&] { require(fdkss_tick(f.runtime,.02) == FDKSS_OK, "property observer tick failed"); };
    tick(); tick();
    sample.hp=30; tick();
    sample.mode=Mode::absent; tick(); tick();
    sample.mode=Mode::present; tick();
    require(run("return #events,events[1],events[2],events[3],events[4]") ==
        "4\t20/absent/true\t30/20/false\tabsent/30/false\t30/absent/false",
        "property observer selection, copied history or absence transitions");
    require(run("return fdk.cancel_timer(listener)") == "true", "property observer cancellation");
    sample.hp=40; tick();
    require(run("return #events") == "4", "cancelled property observer ran");
    require(run(R"(
        local plain=fdk.property_schema('actor')
        local structured=fdk.property_schema('actor',true)
        local p,q=structured[#structured-1],structured[#structured]
        assert(#structured==#plain+2 and p.name=='position' and p.type=='vector3' and
               not p.writable and not p.conditional_write and table.concat(p.components,',')=='position_x,position_y,position_z')
        assert(q.name=='rotation_xyzw' and q.type=='quaternion' and not q.writable and not q.conditional_write)
        assert(table.concat(q.components,',')=='rotation_x,rotation_y,rotation_z,rotation_w')
        local v=actor:copy_properties({'position','position_x'}).values
        assert(#v.position==3 and v.position_x==v.position[1] and v.position[2]==7 and v.position[3]==-2)
        return true
    )")=="true","structured Actor schema and copy");
    require(run(R"lua(
        sky_path={{class_name='.?AVScene@fieldmap@sora@@',ordinal=1}}
        local sample=assert(fdk.copy_scene_actor_at_path(sky_path,5,'Character'))
        assert(sample.class_name=='Character' and sample.direct_slot==5 and sample.first_name==string.char(255))
        assert(sample.atomic==false and sample.address==nil and sample.token==nil)
        assert(sample.position[1]==1.5 and sample.rotation_xyzw[4]==1.5)
        assert(fdk.copy_scene_actor_at_path(sky_path,5,'Character','')==nil)
        sample.path[1].ordinal=3
        assert(sky_path[1].ordinal==1)
        return true
    )lua")=="true","guarded Sky slot pose and owned path");
    require(run(R"lua(
        local page=assert(fdk.scene_actor_slots_by_path(sky_path,1,2))
        assert(page.slot_count==4 and page.examined_slots==2 and page.skipped_slots==1 and page.next_slot==3)
        assert(page.scene_index==nil and page.atomic==false and not page.truncated)
        local row=page.slots[1]
        assert(#page.slots==1 and row.direct_slot==2 and row.class_name=='Character' and row.first_name==string.char(255))
        row.path[1].ordinal=2
        assert(sky_path[1].ordinal==1)
        local capped=assert(fdk.scene_actor_slots_by_path(sky_path,4096,2))
        assert(capped.slot_count==5000 and capped.examined_slots==1 and capped.skipped_slots==1 and
               capped.truncated and capped.next_slot==nil and #capped.slots==0)
        assert(fdk.scene_actor_slots_by_path({{class_name='Other',ordinal=1}},1,2)==nil)
        assert(not pcall(fdk.scene_actor_slots_by_path,sky_path,1,65))
        return true
    )lua")=="true","guarded Sky locator page counts and truncation");
    require(run(R"lua(
        local snapshot=fdk.scene_paths_snapshot()
        local root,first,second,nested=table.unpack(snapshot.scenes)
        assert(snapshot.scene_count==4 and not snapshot.atomic and root.parent_index==nil and root.slot_count==4)
        assert(first.parent_index==1 and second.path[2].ordinal==2 and nested.parent_index==2)
        assert(nested.path[2].ordinal==1 and nested.path[3].ordinal==1 and nested.slot_count==3)
        root.path[1].ordinal=9
        assert(first.path[1].ordinal==1)
        assert(fdk.scene_actor_slots_by_path({nested.path[1]},1,2).slot_count==4)
        return true
    )lua")=="true","Sky path snapshots preserve siblings and independent paths");
    sample.replace_slot=true;sample.slot_reads=0;
    require(run("return pcall(fdk.copy_scene_actor_at_path,sky_path,5,'Character')").starts_with("false\t"),
            "copied pose escaped a replaced slot token");
    require(run("return pcall(fdk.scene_actor_slots_by_path,sky_path,1,2)").starts_with("false\t"),
            "Sky slot page accepted noncanonical name bytes");
    require(run("return pcall(fdk.scene_paths_snapshot)").starts_with("false\t"),
            "Sky paths accepted a second root");
    sample.replace_slot=false;
    run(R"lua(
        pose_samples,pose_gaps={},{}
        pose_watch=fdk.observe_scene_actor_at_path(sky_path,5,'Character',nil,.02,function(now,previous,initial)
            assert(now.state=='present' and now.scene_kind=='map_id' and now.scene_value=='fixture-map')
            assert(now.pose.first_name==string.char(255) and now.pose.token==nil and now.pose.atomic==false)
            pose_samples[#pose_samples+1]={initial,previous and previous.pose.position[1]}
            now.pose.position[1]=42
        end,function(reason) pose_gaps[#pose_gaps+1]=reason end)
    )lua");
    tick(); tick();
    require(run("return #pose_samples,pose_samples[1][1]")=="1\ttrue","guarded slot initial sample repeated");
    sample.slot_token="@fixture2"; tick();
    require(run("return #pose_samples,pose_samples[2][1],pose_samples[2][2]")=="2\ttrue\tnil",
            "same-address guarded token replacement reused the prior pose");
    sample.slot_token="@fixture";sample.replace_slot=true;sample.slot_reads=0;
    tick(); tick();
    require(run("return #pose_samples,#pose_gaps,pose_gaps[1]")=="2\t1\tread_failed",
            "unstable guarded read did not interrupt once");
    sample.replace_slot=false;tick();
    require(run("return #pose_samples,pose_samples[3][1],pose_samples[3][2],fdk.cancel_timer(pose_watch)")=="3\ttrue\tnil\ttrue",
            "guarded observer failed to rebaseline after a gap");
    tick();
    require(run("return #pose_samples")=="3","cancelled guarded slot observer ran");
    require(sample.count_reads==0,"unguarded pose watch requested extra count pages");
    run(R"lua(
        counted={}
        local function receive(now,previous,initial)
            assert(initial and previous==nil and now.state=='present' and now.pose.position[1]==1.5)
            counted[#counted+1]=now.state
            now.pose.position[1]=42
        end
        local function interrupted(reason) counted[#counted+1]=reason end
        local function watch(...)
            return fdk.observe_scene_actor_at_path(sky_path,5,'Character',nil,.02,receive,interrupted,...)
        end
        for _,bad in ipairs({false,0,4,479.0,479.5,'479',{},16385}) do assert(not pcall(watch,bad)) end
        assert(not pcall(watch,479,nil) and not pcall(watch,nil,479))
        assert(fdk.cancel_timer(watch(16384)))
        counted_watch=watch(479)
    )lua");
    sample.slot_reads=0;
    tick();tick();
    require(sample.count_reads==4 && sample.slot_reads==4 && run("return #counted")=="1",
            "Sky count guard must surround the token and property checks on each read");
    sample.slot_count=480;tick();tick();
    require(sample.count_reads==6 && sample.slot_reads==4 && run("return table.concat(counted,',')")=="present,slot_count_changed",
            "changed Sky count reached the Actor or reported the same interruption twice");
    sample.slot_count=479;tick();
    sample.change_after_lookup=true;tick();tick();
    sample.change_after_lookup=false;tick();
    sample.slot_token="@fixture2";tick();
    sample.slot_count=-1;tick();tick();
    sample.slot_count=479;tick();
    sample.slot_count=16385;tick();
    sample.slot_count=479;tick();
    require(run("return table.concat(counted,','),fdk.cancel_timer(counted_watch)")==
            "present,slot_count_changed,present,slot_count_changed,present,present,scene_unavailable,present,read_failed,present\ttrue",
            "Sky count drift, token replacement or unavailable count crossed a pose baseline");
    sample.slot_token="@fixture";sample.count_reads=0;
    run(R"lua(
        counted={}
        counted_watch=fdk.observe_scene_actor_at_path(sky_path,4,'Character',nil,.02,function(now,previous,initial)
            assert(initial and previous==nil and not now.pose)
            counted[#counted+1]=now.state
        end,function(reason) counted[#counted+1]=reason end,479)
    )lua");
    sample.change_after_lookup=true;tick();
    sample.change_after_lookup=false;tick();
    require(sample.count_reads==4 && run("return table.concat(counted,','),fdk.cancel_timer(counted_watch)")==
            "slot_count_changed,missing\ttrue","missing Sky match escaped the second count check");
    tick();
    require(sample.count_reads==4,"cancelled Sky pose watch still queried slot counts");
    run(R"lua(
        function bind_sky_pose()
            return fdk.bind_scene_actor_pose(sky_path,5,'Character',479)
        end
        saved_reader,first_pose=bind_sky_pose()
        assert(type(saved_reader)=='function' and first_pose.first_name==string.char(255))
        assert(first_pose.token==nil and first_pose.address==nil and first_pose.atomic==false)
        first_pose.path[1].ordinal=2
        first_pose.position[1]=42
        local copy=saved_reader()
        assert(copy and copy.path[1].ordinal==1 and copy.position[1]==1.5)
    )lua");
    sample.slot_token="@fixture2";
    const auto address_before_replacement=sample.address_reads;
    require(run("return saved_reader()")=="nil\treference_changed" &&
            sample.address_reads==address_before_replacement,"bound Sky pose read through a replacement token");
    sample.slot_token="@fixture";
    const auto reads_before_recovery=sample.slot_reads;
    require(run("return saved_reader()")=="nil\treference_changed" && sample.slot_reads==reads_before_recovery,
            "expired Sky reader resumed when the original token returned");
    sample.count_reads=0;sample.change_after_lookup=true;
    require(run("return bind_sky_pose()")=="nil\tslot_count_changed","Sky binding ignored a late count change");
    sample.change_after_lookup=false;
    run("saved_reader=assert(bind_sky_pose())");
    sample.replace_slot=true;sample.slot_reads=0;
    require(run("return saved_reader()")=="nil\tread_failed","mixed Sky binding escaped a token change within the read");
    sample.replace_slot=false;
    require(run("return saved_reader()")=="nil\tread_failed","interrupted Sky reader revived");
    require(run(R"lua(
        sky_slot=fdk.scene_actor_slot_query(sky_path,5,'Character',string.char(255))
        local fields={}
        for _,row in ipairs(sky_slot:property_schema()) do
            assert(not row.writable and not row.conditional_write)
            fields[row.name]=row.type
        end
        assert(fields.class=='string' and fields.position=='vector3' and fields.scene_class=='string' and fields.address==nil)
        local sample=sky_slot:copy_properties({'class','position','scene_class'})
        assert(sample.count==1 and sample.state=='unique' and sample.values.address==nil and not sample.atomic)
        assert(sample.values.scene_class==sky_path[1].class_name and sample.values.position[1]==1.5)
        assert(select('#',sky_slot:copy_properties({'class'}))==1)
        assert(sky_slot:containing_scenes().scenes[1].index==nil)
        local locator=sky_slot:matching_slots().slots[1]
        assert(locator.first_name==string.char(255) and locator.direct_slot==5)
        locator.path[1].ordinal=2
        assert(sky_slot:matching_slots().slots[1].path[1].ordinal==1)
        assert(not pcall(sky_slot.copy_properties,sky_slot,{'address'}))
        assert(not pcall(sky_slot.copy_properties,sky_slot,{'scene_index'}))
        local missing=fdk.scene_actor_slot_query(sky_path,4,'Character')
        assert(#missing:property_schema()==0 and missing:copy_properties({'class'}).state=='missing')
        return true
    )lua")=="true","guarded slot exposes only copied fields and exact locators");
    kind="object";
    require(run(R"lua(
        local schema=sky_slot:property_schema()
        assert(#schema==2 and schema[1].name=='scene_class' and schema[2].name=='class')
        assert(not pcall(sky_slot.copy_properties,sky_slot,{'position'}))
        return sky_slot:copy_properties({'class'}).values.class
    )lua")=="Character","slot schema and selection honor the guarded receiver family");
    kind="actor";
    run(R"lua(
        query_seen,query_gaps={},0
        local function unused() end
        local function subscribe(extra)
            return sky_slot:observe_properties({'position'},.02,unused,unused,extra)
        end
        assert(not pcall(subscribe,true) and not pcall(subscribe,false) and not pcall(subscribe,nil),
               'guarded slot observers must retain their original arity')
        query_timer=sky_slot:observe_properties({'position'},.02,function(now,previous,initial)
            assert(now.scene_kind=='map_id' and now.atomic==false and now.count==1 and now.values.token==nil)
            query_seen[#query_seen+1]={initial,previous and previous.values.position[1]}
            now.values.position[1]=42
        end,function() query_gaps=query_gaps+1 end)
    )lua");
    tick();tick();
    sample.slot_token="@fixture2";tick();
    sample.slot_token="@fixture";sample.replace_slot=true;sample.slot_reads=0;tick();tick();
    require(run("return #query_seen,query_seen[2][1],query_seen[2][2],query_gaps")=="2\ttrue\tnil\t1",
            "guarded property observation compared a replaced or inconsistent slot");
    sample.replace_slot=false;tick();
    require(run("return #query_seen,query_seen[3][1],query_seen[3][2],fdk.cancel_timer(query_timer)")=="3\ttrue\tnil\ttrue",
            "guarded property observation did not recover or cancel");
    run(R"(
        seen={}
        local names={'position_x','position','rotation_w','rotation_xyzw'}
        watch=actor:observe_properties(names,.01,function(current, previous, initial)
            assert(current.root == 'actor' and current.atomic == false and current.values.address == nil)
            assert(current.values.position[1]==current.values.position_x and
                   (not previous or previous.values.position[1]==previous.values.position_x))
            current.values.position[1]=-99
            assert(#current.values.rotation_xyzw==4 and current.values.rotation_xyzw[4]==current.values.rotation_w)
            assert(not previous or previous.values.rotation_xyzw[4]==previous.values.rotation_w)
            current.values.rotation_xyzw[4]=-99
            seen[#seen+1] = table.concat({tostring(initial),tostring(previous and previous.values.position_x),
                                         tostring(current.values.position_x)},'/')
            current.values.position_x=-99
        end)
        names[1]='address'
    )");
    tick(); tick();
    sample.x=2.5; tick();
    require(run("return #seen,seen[1],seen[2]")=="2\ttrue/nil/1.5\tfalse/1.5/2.5","Actor observer copy isolation");
    sample.mode=Mode::absent; tick();
    sample.mode=Mode::present; sample.x=3.5; tick();
    require(run("return #seen,fdk.cancel_timer(watch)")=="2\tfalse","missing Actor stopped observation before reuse");
    const auto after_cancel=sample.reads;
    require(run("return pcall(fdk.observe_object_properties,'player',{'unknown'},.01,function() end)").starts_with("false\t") &&
        sample.reads==after_cancel, "invalid property observer registration opened the receiver");
    run("listener=fdk.observe_object_properties('player',{'hp'},.01,function() error('unexpected event') end)");
    sample.mode=Mode::read_failed; tick();
    auto logged = [&](std::string_view text) {
        return std::any_of(f.logs.begin(), f.logs.end(), [&](const auto &line) { return line.find(text) != std::string::npos; });
    };
    require(run("return fdk.cancel_timer(listener)") == "false" && logged("model property read failed"),
        "failed property read did not cancel and log its sampler");
    sample.mode=Mode::present;
    run("listener=fdk.observe_object_properties('player',{'hp'},.01,function() error('callback failure') end)");
    tick();
    require(run("return fdk.cancel_timer(listener)") == "false" && logged("callback failure"),
        "failed property callback did not cancel its sampler");
    run("listener=fdk.observe_object_properties('player',{'hp'},.01,function() error('stale watcher') end)");
    const auto before_reload=sample.reads;
    require(fdkss_reload(f.runtime,"PropertyCopy") == FDKSS_OK, "property observer reload failed");
    tick();
    require(run("return listener, events")=="nil\tnil" && sample.reads==before_reload, "old property timer survived reload");
}

void test_actor_notifications() {
    struct Actors { std::vector<std::string> tokens; unsigned pages=0, reads=0; bool unavailable=false, malformed=false; } actors;
    for (unsigned i=0;i<40;++i) actors.tokens.push_back("@1:1:"+std::to_string(i+1)+":abc:123");
    Fixture f; f.script("Discovery", R"(
        received, filtered, failures, cancelled = 0, 0, 0, 0
        all=fdk.notify_on_actor_discovered(nil,function(actor) assert(actor.class);received=received+1 end)
        matching=fdk.notify_on_actor_discovered('Actor[',function() filtered=filtered+1 end)
        fdk.notify_on_actor_discovered(nil,function() failures=failures+1;error('discovery-failure') end)
        local later
        fdk.notify_on_actor_discovered(nil,function() fdk.cancel_actor_notification(later) end)
        later=fdk.notify_on_actor_discovered(nil,function() cancelled=cancelled+1 end)
        assert(not pcall(fdk.notify_on_actor_discovered, false, function() end))
        assert(not pcall(fdk.notify_on_actor_discovered, nil, 42))
    )"); f.create();
    auto list=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *error,size_t size)->int {
        auto &state=*static_cast<Actors *>(user);++state.pages;
        require(count==3 && args[1].integer==32 && args[2].string_size==0,"notification page was not shared/bounded");
        if(state.unavailable) {std::snprintf(error,size,"scene unavailable");return 1;}
        const auto start=static_cast<std::size_t>(args[0].integer);
        const auto end=(std::min)(start+32,state.tokens.size());
        fdkss_value value{};value.type=FDKSS_INTEGER;
        value.integer=state.malformed ? static_cast<std::int64_t>(start) : end<state.tokens.size() ? static_cast<std::int64_t>(end) : -1;
        if(emit(sink,&value))return 1;
        for(auto i=start;i<end;++i) {value.type=FDKSS_STRING;value.string=state.tokens[i].data();value.string_size=state.tokens[i].size();if(emit(sink,&value))return 1;}
        return 0;
    };
    auto get=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &state=*static_cast<Actors *>(user);++state.reads;
        require(count==2 && std::string_view(args[1].string,args[1].string_size)=="class","notification inspected an unexpected property");
        const std::string_view token(args[0].string,args[0].string_size);
        fdkss_value value{};
        if(std::find(state.tokens.begin(),state.tokens.end(),token)!=state.tokens.end()) {
            value.type=FDKSS_STRING;value.string="Actor[fixture]";value.string_size=14;
        }
        return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.list",list,&actors)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.get",get,&actors)==FDKSS_OK && fdkss_start(f.runtime)==FDKSS_OK,"notification fixture start failed");
    auto tick=[&] {require(fdkss_tick(f.runtime,0.01)==FDKSS_OK,"notification tick failed");};
    char result[256]{};
    auto check=[&](const char *expected) {
        require(fdkss_execute(f.runtime,"Discovery","return received,filtered,failures,cancelled",result,sizeof(result))==FDKSS_OK && std::string(result)==expected,"notification counts incorrect");
    };
    tick();check("32\t32\t1\t0");require(actors.pages==1,"more than one discovery page per update");
    tick();check("40\t40\t1\t0");
    for(unsigned i=0;i<4;++i)tick();check("40\t40\t1\t0");
    require(std::count_if(f.logs.begin(),f.logs.end(),[](const auto &log){return log.starts_with("Discovery:actor notification callback failed:");})==1,"discovery callback error was not isolated");
    actors.tokens.push_back("@1:1:41:abc:123");tick();tick();check("41\t41\t1\t0");
    actors.tokens.erase(actors.tokens.begin());tick();tick();
    actors.tokens.insert(actors.tokens.begin(),"@1:1:99:abc:123");tick();tick();check("42\t42\t1\t0");
    // A scene change midway through a scan restarts from page zero before notifying.
    tick();
    actors.tokens={"@2:1:1:abc:123","@2:1:2:abc:123"};tick();tick();check("44\t44\t1\t0");
    actors.unavailable=true;tick();check("44\t44\t1\t0");actors.unavailable=false;
    actors.malformed=true;tick();check("44\t44\t1\t0");actors.malformed=false;tick();check("44\t44\t1\t0");
    require(fdkss_execute(f.runtime,"Discovery","return fdk.cancel_actor_notification(all),fdk.cancel_actor_notification(all)",result,sizeof(result))==FDKSS_OK && std::string(result)=="true\tfalse","notification cancellation failed");
    actors.tokens.push_back("@2:1:3:abc:123");tick();check("44\t45\t1\t0");
    f.script("Discovery","received=0;token=fdk.notify_on_actor_discovered(nil,function() received=received+1 end)");
    require(fdkss_reload(f.runtime,"Discovery")==FDKSS_OK,"notification reload failed");tick();
    require(fdkss_execute(f.runtime,"Discovery","return received, fdk.cancel_actor_notification(token)",result,sizeof(result))==FDKSS_OK && std::string(result)=="3\ttrue","notification state survived reload");
    const auto pages=actors.pages;tick();require(actors.pages==pages,"cancelled final subscription continued polling");
    require(fdkss_execute(f.runtime,"Discovery",R"(local ids={};for i=1,64 do ids[i]=fdk.notify_on_actor_discovered(nil,function() end) end;assert(not pcall(fdk.notify_on_actor_discovered,nil,function() end));for _,id in ipairs(ids) do assert(fdk.cancel_actor_notification(id)) end)",result,sizeof(result))==FDKSS_OK,"notification subscription bounds failed");
}
void test_command_group_discovery() {
    Fixture f;f.script("Groups","");f.create();
    struct State {bool missing=false;unsigned reads=0;std::string ids;} state;
    auto get=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *error,size_t capacity)->int {
        auto &s=*static_cast<State *>(user);++s.reads;
        require(count==2 && args[0].type==FDKSS_STRING && args[1].type==FDKSS_STRING,"group arguments");
        const std::string root(args[0].string,args[0].string_size);require(root.starts_with("script_group:"),"group root");
        const auto group=std::stoi(root.substr(13));require(group>=0 && group<28,"group range");
        if(s.missing && group==7){std::snprintf(error,capacity,"group unavailable");return 1;}
        fdkss_value v{};
        const std::string_view field(args[1].string,args[1].string_size);
        if(field=="command_ids") {
            v.type=FDKSS_STRING;v.string=s.ids.data();v.string_size=s.ids.size();
        }else if(field=="class") {
            v.type=FDKSS_STRING;v.string=group==0 ? ".?AVCommandSys@@" : ".?AVCommandOther@@";v.string_size=std::strlen(v.string);
        }else{v.type=FDKSS_INTEGER;v.integer=group;}
        return emit(sink,&v);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.get",get,&state)==FDKSS_OK && fdkss_start(f.runtime)==FDKSS_OK,"group setup");
    char result[256]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Groups",lua,result,sizeof(result))==FDKSS_OK,"group Lua");return std::string(result);};
    require(run("local g=fdk.find_command_groups();return #g,g[1].group,g[28].group")=="28\t0\t27" && state.reads==30,"group ordered discovery/read validation");
    require(run("local g=fdk.find_command_groups('CommandSys');return #g,g[1].group")=="1\t0","group class filter");
    require(run("return #fdk.find_command_groups('[Command')")=="0","group literal filter");
    require(run("return #fdk.command_group(1):command_ids()")=="0","empty command group");
    state.ids={0,3,static_cast<char>(255)};
    require(run("local g=fdk.command_group(1);local a=g:command_ids();a[3]=7;return table.concat(g:command_ids(),',')")=="0,3,255","sparse copied IDs");
    for(auto invalid : {std::string(2,'a'),std::string("ba"),std::string(257,'a')}) {
        state.ids=invalid;
        require(run("return pcall(function() fdk.command_group(1):command_ids() end)").starts_with("false\t"),"invalid command ID list");
    }
    for(const char *lua : {"return pcall(fdk.command_group,-1)","return pcall(fdk.command_group,28)","return pcall(fdk.command_group,0.5)","return pcall(fdk.command_group,'0')","return pcall(fdk.find_command_groups,1)"})
        require(run(lua).starts_with("false\t"),"group invalid arguments");
    state.missing=true;require(run("return pcall(fdk.find_command_groups)").starts_with("false\t"),"missing group partial discovery");
}
void test_class_metadata() {
    Fixture f;f.script("Classes","");f.create();
    struct State {bool changed=false,invalid=false,expired=false;int calls=0;} state;
    auto inspect=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *error,size_t capacity)->int {
        auto &s=*static_cast<State *>(user);++s.calls;
        require(count==2 && args[0].type==FDKSS_STRING && args[1].type==FDKSS_INTEGER,"class arguments");
        if(s.expired){std::snprintf(error,capacity,"expired");return 1;}
        const auto index=args[1].integer;require(index>=0 && index<2,"class index");
        auto text=[&](const char *str){fdkss_value v{};v.type=FDKSS_STRING;v.string=str;v.string_size=std::strlen(str);return emit(sink,&v);};
        if(text(s.changed && index==1 ? ".?AVChanged@@" : ".?AVDerived@@") || text(index ? ".?AVBase@@" : ".?AVDerived@@"))return 1;
        for(const int64_t i : {s.invalid?int64_t(1025):int64_t(2),int64_t(0),int64_t(0),int64_t(0),int64_t(index?0:1),int64_t(0),int64_t(-1),int64_t(0),int64_t(0)}) {
            fdkss_value v{};v.type=FDKSS_INTEGER;v.integer=i;if(emit(sink,&v))return 1;
        }
        return 0;
    };
    require(fdkss_register_typed_native(f.runtime,"engine.class_info",inspect,&state)==FDKSS_OK && fdkss_start(f.runtime)==FDKSS_OK,"class setup");
    char result[256]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Classes",lua,result,sizeof(result))==FDKSS_OK,"class Lua");return std::string(result);};
    require(run("local o=fdk.object('player');local m=o:class_info();return m.name,#m.bases,m.bases[2].vbtable_offset,o:is_a('.?AVBase@@'),o:is_a('.?AVDerived@@'),o:is_a('Base')")==".?AVDerived@@\t2\t-1\ttrue\ttrue\tfalse","class copy and exact ancestry");
    require(run("return pcall(function() return fdk.engine.player:is_a(1) end)").starts_with("false\t"),"class invalid name");
    state.changed=true;require(run("return pcall(function() return fdk.engine.player:class_info() end)").starts_with("false\t"),"class changed snapshot");state.changed=false;
    state.invalid=true;require(run("return pcall(function() return fdk.engine.player:class_info() end)").starts_with("false\t"),"class count bound");state.invalid=false;
    state.expired=true;require(run("return pcall(function() return fdk.object('@expired'):is_a('.?AVBase@@') end)").starts_with("false\t"),"expired class handle");
}
void test_player_condition_copies() {
    Fixture f;f.script("Conditions","");f.create();
    struct State {bool absent=false,malformed=false,empty=false;unsigned reads=0;std::array<char,144> bytes{};} state;
    const std::uint32_t first=27,second=22;std::memcpy(state.bytes.data(),&first,4);std::memcpy(state.bytes.data()+72,&second,4);
    auto snapshot=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        require(count==0 || (count==1 && args[0].type==FDKSS_STRING && std::string_view(args[0].string,args[0].string_size)=="@fixture"),"condition helper reference routing");auto &s=*static_cast<State *>(user);fdkss_value v{};
        ++s.reads;
        if(s.absent)return emit(sink,&v);
        v.type=FDKSS_INTEGER;v.integer=s.empty ? 0 : 2;if(emit(sink,&v))return 1;
        v.type=FDKSS_STRING;v.string=s.bytes.data();v.string_size=s.malformed ? 71 : s.empty ? 0 : s.bytes.size();return emit(sink,&v);
    };
    auto resources=+[](void *,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        require(count==1 && args[0].type==FDKSS_STRING && std::string_view(args[0].string,args[0].string_size)=="@fixture","resource helper reference routing");
        fdkss_value v{};v.type=FDKSS_INTEGER;
        for(auto n:{7,10,4,20,99,200}){v.integer=n;if(emit(sink,&v))return 1;}return 0;
    };
    auto status_value=+[](void *,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        require(count==2 && args[0].type==FDKSS_STRING && std::string_view(args[0].string,args[0].string_size)=="@fixture" && args[1].type==FDKSS_INTEGER && args[1].integer==80,"status helper reference/selector routing");
        fdkss_value v{};v.type=FDKSS_INTEGER;v.integer=4294967295ll;return emit(sink,&v);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.player_conditions",snapshot,&state)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.character_conditions",snapshot,&state)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.character_resources",resources,nullptr)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.character_status_value",status_value,nullptr)==FDKSS_OK &&
        fdkss_start(f.runtime)==FDKSS_OK,"condition copy setup");
    char result[256]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Conditions",lua,result,sizeof(result))==FDKSS_OK,"condition copy Lua");return std::string(result);};
    require(run("local r=fdk.player_conditions();cached=r;return #r,r[1].raw_key,r[2].raw_key,#r[1].raw_bytes")=="2\t27\t22\t72","populated condition copy");
    const std::int32_t counter=-2;
    std::memcpy(state.bytes.data()+44,&counter,sizeof(counter));
    require(run("return fdk.player_conditions()[1].remaining_counter")=="nil","unknown condition schema");
    require(run("local call=fdk.call; fdk.call=function(k) assert(k=='game.build_sha256'); return 'd8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf' end; local r=fdk.object('@fixture'):conditions(); fdk.call=call; return r[1].remaining_counter,r[2].remaining_counter")=="-2\t0","Sky2 signed condition counters");
    require(run("local c=fdk.object('@fixture');local r=c:conditions();local s=c:resources();return #r,r[1].raw_key,s.hp,s.cp")=="2\t27\t7\t99","reference snapshot helpers");
    require(run("return fdk.object('@fixture'):status_value(80)")=="4294967295","status helper unsigned copied result");
    state.bytes[0]=1;
    require(run("local r=fdk.player_conditions();return cached[1].raw_key,r[1].raw_key,cached[1].raw_bytes==r[1].raw_bytes")=="27\t1\tfalse","condition bytes retained across source change");
    state.absent=true;require(run("return fdk.object('@fixture'):conditions()")=="nil","reference missing manager");state.absent=false;
    state.absent=true;require(run("return fdk.player_conditions()")=="nil","condition absent");state.absent=false;
    state.malformed=true;require(run("return pcall(fdk.player_conditions)").starts_with("false\t"),"condition malformed snapshot accepted");
    state.malformed=false;
    state.bytes[72]=1; // Two records can share the same raw key.
    run(R"(
        local actor=fdk.object('@fixture')
        fdk.current_player_actor=function() return actor end
        observed={};stops=0
        token=fdk.engine.player:observe_conditions(.01,function(now,old,initial)
            local function label(rows)
                if not rows then return 'missing' end
                if #rows==0 then return 'empty' end
                return rows[1].raw_key..','..rows[2].raw_key..','..rows[2].raw_bytes:byte(72)
            end
            observed[#observed+1]=label(now)..'/'..label(old)..'/'..tostring(initial)
            if now and now[1] then now[1].raw_key=999 end
        end,function(reason) assert(reason:find('invalid condition snapshot',1,true));stops=stops+1 end)
        fdk.current_player_actor=function() error('observer reselected the player') end
    )");
    const auto tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"condition observer update");};
    tick();tick();
    state.bytes.back()=7;tick();
    state.empty=true;tick();tick();
    state.absent=true;tick();tick();
    state.absent=false;tick();
    require(run("return table.concat(observed,';')")==
        "1,1,0/missing/true;1,1,7/1,1,0/false;empty/1,1,7/false;missing/empty/false;empty/missing/false",
        "condition observer raw changes, private copies, empty and absent storage");
    state.malformed=true;tick();const auto reads=state.reads;tick();
    require(run("return stops,#observed,fdk.cancel_timer(token)")=="1\t5\tfalse" && state.reads==reads,
            "failed condition observation did not stop exactly once");
    run("token=fdk.object('@fixture'):observe_conditions(.01,function() error('cancelled') end); assert(fdk.cancel_timer(token))");
    tick();require(state.reads==reads,"cancelled condition observer sampled again");
}
void test_player_resource_observation() {
    Fixture f;
    f.script("Samples",R"(
        local p,s={address='player'},{address='scene',map_id='field'}
        fdk.object=function(name) return name=='player' and p or s end
        fdk.binding_kind=function() return 'typed' end
        cp=3
        fdk.player_resources=function()
            if cp==-1 then error('test read failure') end
            if cp==-2 then return nil end
            return {hp=4,max_hp=4,ep=5,max_ep=9,cp=cp,max_cp=20}
        end
        function change_scene() s.map_id='second' end
        local rows={}
        token=fdk.observe_player_resources(.01,function(now,old)
            rows[#rows+1]=now.state..':'..tostring(now.scope)..':'..tostring(now.cp)
            if old and old.cp then assert(old.cp<=20) end
            now.cp=999
        end)
        function events() return table.concat(rows,',') end
    )");
    f.create();require(fdkss_start(f.runtime)==FDKSS_OK,"resource observer startup");
    auto run=[&](const char *code) {
        char result[512]{};
        if (fdkss_execute(f.runtime,"Samples",code,result,sizeof(result))!=FDKSS_OK)
            throw std::runtime_error(std::string("Resource observer Lua failed. ")+fdkss_last_error(f.runtime));
        return std::string(result);
    };
    auto tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"resource sample update");};
    tick();tick();run("cp=2");tick();run("change_scene()");tick();
    run("cp=-1");tick();tick();run("cp=-2");tick();run("cp=3");tick();
    require(run("return events()")=="present:1:3,present:1:2,present:2:2,read_failed:nil:nil,unavailable:nil:nil,present:3:3",
            "resource observer copies, boundaries and recovery");
    require(run("return fdk.cancel_timer(token),fdk.cancel_timer(token)")=="true\tfalse","resource observer cancel");
    run(R"lua(
        key, slot, cp, load, mode = 1, 39, 3, nil, 'present'
        fdk.binding_kind=function(name)
            return (name=='engine.player_resources' or name=='engine.player_resource_sample' or
                    name=='engine.current_scene' or name=='engine.scene_load') and 'typed' or nil
        end
        fdk.object=function() error('field observation accessed Sky objects') end
        fdk.invoke=function(binding)
            if binding=='engine.current_scene' then return 'name','field' end
            if binding=='engine.scene_load' then
                if load then return load,'field',true end
                return nil
            end
            assert(binding=='engine.player_resource_sample')
            if mode=='unavailable' then return nil end
            if mode=='transition' then load=load+1 end
            return 16777217,16777218,310,330,cp,200,key,2,1,slot,'player'
        end
        local rows={}
        token=fdk.observe_player_resources(.01,function(now,old)
            rows[#rows+1]=now.state..':'..tostring(now.scope)..':'..tostring(now.cp)
            if now.state=='present' then
                assert(now.hp==16777217 and not now.key and not now.slot)
            end
            if old and old.cp then assert(old.cp<=200) end
            now.cp=999
        end)
        function events() return table.concat(rows,',') end
    )lua");
    tick();tick();run("cp=2");tick();run("key=7");tick();run("slot=40");tick();
    run("load=1");tick();run("mode='transition'");tick();tick();
    run("mode='unavailable'");tick();run("mode='present'; cp=201");tick();
    run("cp=2");tick();require(run("return fdk.cancel_timer(token)")=="true","field resource observer cancel");
    run("cp=1");tick();
    require(run("return events()")==
            "present:1:3,present:1:2,present:2:2,present:3:2,present:4:2,transition:nil:nil,"
            "unavailable:nil:nil,read_failed:nil:nil,present:5:2",
            "field resource observer must reset across selection, load and interrupted samples");
    run(R"lua(
        assert(fdk.combat_observation_capabilities().resources=='player_resources')
        rows={}
        token=fdk.observe_combat('resources', .01, function(row)
            assert(row.kind=='resources' and row.basis=='player_resources' and row.sequence==#rows+1)
            local value=row.values
            if value then
                assert(row.subject=='selected_character' and row.party_id==nil)
                assert(math.type(value.hp.current)=='integer' and value.hp.current==16777217)
                assert(value.ep.current==310 and value.ep.maximum==330 and value.cp.maximum==200)
            end
            rows[#rows+1]=table.concat({row.state,row.scope or '-',value and value.cp.delta or '-'},'/')
            if value then value.cp.current=-1 end
        end)
    )lua");
    tick();run("cp=0");tick();run("cp=3");tick();run("key=2;cp=7");tick();
    run("mode='transition'");tick();tick();run("mode='unavailable'");tick();
    run("mode='present';cp=201");tick();run("cp=2");tick();
    require(run("return table.concat(rows,','),fdk.cancel_timer(token)") ==
            "present/1/-,present/1/-1,present/1/3,present/2/-,transition/-/-,unavailable/-/-,"
            "read_failed/-/-,present/3/-\ttrue", "combat resource projection or continuity differs");

    std::ifstream example(FDKSS_COMBAT_OBSERVATION, std::ios::binary);
    require(static_cast<bool>(example), "open reference combat observation mod");
    const std::string source{std::istreambuf_iterator<char>(example), std::istreambuf_iterator<char>()};
    run(source.c_str());
    run(R"lua(
        assert(fdk.decode_json(combat_resource_meter()).state=='not_started')
        assert(fdk.decode_json(combat_window_meter()).state=='not_started')
        local opened, reason=show_combat_meter()
        assert(not opened and reason=='unsupported')
        assert(start_combat_log(true) and not start_combat_log())
        assert(fdk.decode_json(combat_window_meter()).state=='unsupported')
        assert(not export_combat_log('combat.json'))
    )lua");
    const auto sample=[&]{require(fdkss_tick(f.runtime,.10)==FDKSS_OK,"combat recorder update");};
    sample();run("cp=5");sample();run("cp=1");sample();
    run(R"lua(
        local meter=fdk.decode_json(combat_resource_meter())
        assert(meter.state=='present' and meter.scope==1 and meter.values.cp.current==1)
        assert(meter.values.cp.increase==3 and meter.values.cp.decrease==4 and meter.values.cp.comparisons==2)
    )lua");
    run("mode='unavailable'");sample();
    run("assert(fdk.decode_json(combat_resource_meter()).state=='unavailable');mode='present';cp=0");sample();
    run("local meter=fdk.decode_json(combat_resource_meter());assert(meter.scope==2 and meter.values.cp.increase==nil)");
    for(int i=1;i<=100;++i) {
        run(i%2 ? "cp=1" : "cp=0");
        sample();
    }
    run("assert(stop_combat_log() and not stop_combat_log());cp=9");sample();
    run(R"lua(
        local meter=fdk.decode_json(combat_resource_meter())
        assert(meter.values.cp.comparisons==100 and meter.values.cp.increase==50 and meter.values.cp.decrease==50)
        assert(export_combat_log('combat.json') and export_combat_log('copy.json'))
        local bytes=fdk.read_data('combat.json')
        assert(bytes==fdk.read_data('copy.json') and not export_combat_log('combat.json'))
        assert(bytes==fdk.read_data('combat.json'))
        local log=fdk.decode_json(bytes)
        assert(log.format=='fdkss.combat-observation-log' and log.version==1)
        assert(log.sources.resources=='player_resources' and log.sources.action_attribution==false)
        assert(log.dropped_records==9 and #log.records==96)
        for index,row in ipairs(log.records) do
            assert(row.order==index+9 and row.sequence==row.order and row.kind=='resources' and row.scope==2)
            assert(row.values.cp.delta==(row.order%2==0 and 1 or -1))
        end
    )lua");
    const auto journal_rows=std::count_if(f.logs.begin(), f.logs.end(), [](const std::string &line) {
        return line.starts_with("Samples:{");
    });
    require(journal_rows==107 && f.matches("Samples:{\"kind\":\"stop\",\"records\":105}")==1,
            "full combat journal must outlive retention and stop exactly once");

    run(R"lua(
        local kind,invoke=fdk.binding_kind,fdk.invoke
        fdk.binding_kind=function(name)
            if name=='engine.turn_battle' then return 'typed' end
            return kind(name)
        end
        fdk.invoke=function(name,...)
            if name=='engine.turn_battle' then return active end
            return invoke(name,...)
        end
        function get_window() return fdk.decode_json(combat_window_meter()) end
        active,cp=false,9
        assert(start_combat_log())
        assert(get_window().state=='awaiting_activity')
    )lua");
    sample();run("assert(get_window().state=='inactive');active=true;cp=7");sample();
    run(R"lua(
        local window=get_window()
        assert(window.state=='active' and window.basis=='turn_battle' and window.window_id==1)
        assert(window.opening=='observed_start' and window.last_active_order==window.open_order)
        assert(window.resources.values.cp.current==7 and window.resources.values.cp.comparisons==0)
        assert(window.resources.values.cp.decrease==nil)
        assert(fdk.decode_json(combat_resource_meter()).values.cp.decrease==2)
        cp=4
    )lua");
    sample();
    run("assert(get_window().resources.values.cp.decrease==3);key=key+1;cp=10");sample();
    run("assert(get_window().resources.scope==2 and get_window().resources.values.cp.comparisons==0);cp=12");sample();
    run("active=false;cp=15");sample();
    run(R"lua(
        local window=get_window()
        assert(window.state=='closed' and window.closing=='observed_end' and window.close_order>window.open_order)
        assert(window.resources.values.cp.current==12 and window.resources.values.cp.increase==2)
        assert(window.resources.values.cp.decrease==0 and window.resources.values.cp.comparisons==1)
        active=true
    )lua");
    sample();run("mode='unavailable'");sample();
    run("assert(get_window().window_id==2 and get_window().resources.state=='unavailable');mode='present';cp=2");sample();
    run("assert(get_window().resources.values.cp.comparisons==0);active=nil");sample();
    run("assert(get_window().closing=='lost' and get_window().close_order>get_window().open_order);active=true");sample();
    run(R"lua(
        assert(stop_combat_log())
        local window=get_window()
        assert(window.window_id==3 and window.opening=='initially_active')
        assert(window.state=='closed' and window.closing=='capture_stopped' and window.close_order==nil)
    )lua");

    run(R"lua(
        local kind=fdk.binding_kind
        fdk.binding_kind=function(name)
            if name=='game.mod_panel' then return 'typed' end
            if name=='game.overlay' then return 'string' end
            return kind(name)
        end
        panel_owner, panel_allowed, panel_closes='other', false, 0
        fdk.mod_panel=function(operation)
            if operation=='open' then
                if panel_allowed then panel_owner=fdk.mod_name end
                return panel_allowed
            end
            if operation=='selected' then return panel_owner==fdk.mod_name end
            assert(operation=='close')
            if panel_owner~=fdk.mod_name then return false end
            panel_owner=nil
            panel_closes=panel_closes+1
            return true
        end
        function panel_copy() return fdk.read_mod_snapshot(fdk.mod_name,'overlay_text',1) end
        fdk.set_overlay_text('Previous text')
        local opened, reason=show_combat_meter()
        assert(not opened and reason=='unavailable' and panel_copy()=='Previous text')
        panel_allowed=true
        assert(show_combat_meter() and panel_copy():find('Window 3  |  Capture stopped',1,true))
        local _,revision=panel_copy()
        assert(show_combat_meter() and select(2,panel_copy())==revision)
        active,cp=true,9
        assert(start_combat_log())
    )lua");
    sample();sample();
    run(R"lua(
        local text=panel_copy()
        assert(text:find('Window 1  |  Active',1,true))
        assert(text:find('HP 16777217 / 16777218',1,true))
        assert(text:find('CP 9 / 200',1,true) and not text:find('CP 9 / 200  |',1,true))
        _,panel_revision=panel_copy()
    )lua");
    sample();sample();
    run("assert(select(2,panel_copy())==panel_revision);cp=4");sample();sample();
    run("assert(panel_copy():find('CP 4 / 200  |  +0 / -5',1,true));active=false;cp=11");sample();sample();
    run(R"lua(
        local text=panel_copy()
        assert(text:find('Window 1  |  Ended',1,true) and text:find('CP 4 / 200  |  +0 / -5',1,true))
        panel_owner='other'
    )lua");
    sample();
    run(R"lua(
        assert(panel_copy()==nil and panel_owner=='other' and panel_closes==0)
        assert(not hide_combat_meter() and show_combat_meter())
        fdk.set_overlay_text('Replacement text')
        cp=8
    )lua");
    sample();sample();
    run(R"lua(
        assert(panel_copy()=='Replacement text' and panel_owner==fdk.mod_name and panel_closes==0)
        assert(not hide_combat_meter() and show_combat_meter())
        assert(stop_combat_log() and hide_combat_meter())
        assert(panel_copy()==nil and panel_owner==nil and panel_closes==1)
        assert(export_combat_log('panel-combat.json'))
    )lua");
}
void test_kyoto_combat_hp() {
    Fixture f;
    f.script("Kyoto", R"lua(
        current,maximum,selection,key,load=16777217,16777218,1,98,0
        fdk.binding_kind=function(name)
            return (name=='engine.player_health_sample' or name=='engine.current_scene' or name=='engine.scene_load') and 'typed' or nil
        end
        fdk.invoke=function(name)
            if name=='engine.current_scene' then return 'path','field/test' end
            if name=='engine.scene_load' then return load,'field/test',true end
            assert(name=='engine.player_health_sample')
            if current==nil then return nil end
            return current,maximum,selection,key
        end
        assert(fdk.combat_observation_capabilities().resources=='player_health')
        local direct=fdk.player_resources()
        assert(direct.hp==16777217 and direct.max_hp==16777218 and direct.ep==nil)
        rows={}
        token=fdk.observe_combat('resources',0.01,function(row)
            local hp=row.values and row.values.hp
            assert(row.basis=='player_health' and row.sequence==#rows+1 and row.party_id==nil)
            if hp then assert(math.type(hp.current)=='integer' and row.values.ep==nil and row.values.cp==nil) end
            rows[#rows+1]=table.concat({row.state,row.scope or '-',hp and hp.delta or '-'},'/')
        end)
    )lua");
    f.create();
    require(fdkss_start(f.runtime)==FDKSS_OK,"Kyoto HP observer setup");
    auto run=[&](const char *lua){
        char result[256]{};
        require(fdkss_execute(f.runtime,"Kyoto",lua,result,sizeof(result))==FDKSS_OK,"Kyoto HP observer query");
        return std::string(result);
    };
    auto tick=[&]{require(fdkss_tick(f.runtime,0.01)==FDKSS_OK,"Kyoto HP observer tick");};
    tick();tick();
    run("current=16777215");tick();
    run("selection=2");tick();
    run("load=1");tick();
    run("current=nil");tick();
    run("current=16777217");tick();
    run("maximum=3");tick();
    require(run("return table.concat(rows,','),fdk.cancel_timer(token)")==
            "present/1/-,present/1/-2,present/2/-,present/3/-,unavailable/-/-,present/4/-,read_failed/-/-\ttrue",
            "Kyoto HP resource scope or cancellation differs");
}
void test_combat_resource_changes() {
    Fixture f;
    f.script("Combat", "");
    f.script("CombatObservation", "");
    std::ifstream example(FDKSS_COMBAT_OBSERVATION);
    require(example.good(),"open shipped combat recorder");
    std::ofstream(f.root/"CombatObservation/Scripts/main.lua",std::ios::app)<<example.rdbuf();
    f.create();
    struct State {bool supported=false; int matches=1; int lookups=0;} state;
    const auto supported=+[](void *opaque,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t){
        if(count!=1 || args[0].type!=FDKSS_STRING)return 1;
        fdkss_value value{};
        value.type=FDKSS_BOOLEAN;
        value.boolean=static_cast<State *>(opaque)->supported &&
                      std::string_view(args[0].string,args[0].string_size)=="status.resource_change";
        return emit(sink,&value);
    };
    const auto roster=+[](void *opaque,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t){
        auto &state=*static_cast<State *>(opaque);
        ++state.lookups;
        fdkss_value value{};
        if(count || state.matches==-2)return 1;
        if(state.matches==-1)return emit(sink,&value);
        value.type=FDKSS_INTEGER;
        value.integer=4;
        if(emit(sink,&value))return 1;
        value.integer=state.matches;
        if(emit(sink,&value))return 1;
        value.type=state.matches==1 ? FDKSS_INTEGER : FDKSS_NIL;
        value.integer=2;
        return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.hook_supported",supported,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.resource_battle_membership",roster,&state)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"combat resource change setup");
    auto check=[&](const char *lua,const char *mod="Combat"){
        char result[32]{};
        require(fdkss_execute(f.runtime,mod,lua,result,sizeof(result))==FDKSS_OK &&
                std::string_view(result)=="true","combat resource change Lua validation");
    };
    check(R"lua(
        local token,reason=fdk.on_combat_resource_change(function() error('unsupported') end)
        local caps=fdk.combat_observation_capabilities()
        assert(token==nil and reason=='unsupported' and not caps.resource_changes and not caps.resource_target_status)
        return not pcall(fdk.on_combat_resource_change,nil)
    )lua");
    check("local ok,reason=start_combat_log(true,true); return not ok and reason=='resource changes unsupported'",
          "CombatObservation");
    state.supported=true;
    check(R"lua(
        local caps=fdk.combat_observation_capabilities()
        assert(caps.resource_changes=='status.resource_change' and caps.resource_target_status=='roster_status_word')
        rows={}
        first=fdk.on_combat_resource_change(function(row) row.target.index=99 end)
        second=fdk.on_combat_resource_change(function(row) rows[#rows+1]=row end)
        return type(first)=='number' and type(second)=='number'
    )lua");
    check("return start_combat_log(true,true)","CombatObservation");
    fdkss_value event[11]{};
    const auto string_at=[&](size_t i,std::string_view value){
        event[i].type=FDKSS_STRING;event[i].string=value.data();event[i].string_size=value.size();
    };
    const auto integer_at=[&](size_t i,std::int64_t value){event[i].type=FDKSS_INTEGER;event[i].integer=value;};
    const auto emit=[&](size_t count){
        require(fdkss_emit_values(f.runtime,"hook.status.resource_change.post",event,count)==FDKSS_OK,
                "combat resource delivery");
    };
    string_at(0,"0xabcdef");integer_at(1,193);integer_at(2,56);
    string_at(3,"hp");string_at(4,"add");integer_at(5,-7);integer_at(6,15);integer_at(7,20);
    integer_at(8,8);integer_at(9,20);
    emit(10);
    check(R"lua(
        local r=rows[1]
        assert(r.kind=='resource_change' and r.basis=='status.resource_change' and r.sequence==1)
        assert(r.resource=='hp' and r.operation=='add' and r.request==-7 and r.before==15 and r.maximum==20)
        assert(r.after==8 and r.after_maximum==20 and r.delta==-7 and r.state=='copied')
        assert(r.target.state=='unique' and r.target.index==2 and r.target.matches==1 and r.target.roster_count==4)
        assert(not r.source and not r.address and not r.status_word and not r.target.status_word and not r.level)
        return fdk.off(first) and not fdk.off(first)
    )lua");
    for(const int count : {0,2,-1,-2}){
        state.matches=count;
        integer_at(8,15);
        emit(10);
    }
    const auto before_failure=state.lookups;
    event[8]={};event[9]={};string_at(10,"copy failed");
    emit(11);
    require(state.lookups==before_failure,"failed copy attempted membership lookup");
    check(R"lua(
        assert(rows[1].target.index==2 and rows[2].target.state=='unlisted' and rows[2].delta==0)
        assert(rows[3].target.state=='ambiguous' and rows[3].target.matches==2 and rows[3].target.index==nil)
        assert(rows[4].target.state=='absent' and rows[5].target.state=='unavailable')
        local r=rows[6]
        assert(r.sequence==6 and r.state=='unavailable' and r.target.state=='unavailable' and r.copy_error=='copy failed')
        assert(r.after==nil and r.delta==nil)
        return fdk.off(second)
    )lua");
    check("return stop_combat_log() and not stop_combat_log()", "CombatObservation");
    emit(11);
    check("return #rows==6");
    check(R"lua(
        assert(export_combat_log('setters.json'))
        local log=fdk.decode_json(fdk.read_data('setters.json'))
        assert(log.version==2 and log.sources.resource_change=='status.resource_change' and #log.records==6)
        assert(log.records[1].target.index==2 and log.records[1].delta==-7 and log.records[1].order==1)
        assert(not log.sources.resource_target_status and not log.records[1].target.status_word)
        assert(log.records[6].sequence==6 and log.records[6].order==6 and log.records[6].state=='unavailable')
        return not export_combat_log('setters.json')
    )lua", "CombatObservation");

    check(R"lua(
        local kind=fdk.binding_kind
        fdk.binding_kind=function(name)
            if name=='engine.resource_battle_membership' then return nil end
            return kind(name)
        end
        assert(fdk.combat_observation_capabilities().resource_target_status==nil)
        local callback=function() error('unsupported') end
        local token,reason=fdk.on_combat_resource_change(callback,true)
        fdk.binding_kind=kind
        assert(token==nil and reason=='unsupported')
        assert(not pcall(fdk.on_combat_resource_change,callback,1))
        assert(not pcall(fdk.on_combat_resource_change,callback,true,false))
        target_rows={}
        target_token=fdk.on_combat_resource_change(function(row) target_rows[#target_rows+1]=row end,true)
        return type(target_token)=='number'
    )lua");
    check("return start_combat_log(true,true,nil,true)", "CombatObservation");
    state.matches=1;
    integer_at(8,8);integer_at(9,20);
    emit(10);
    integer_at(1,0xffffffff);
    emit(10);
    integer_at(1,0x100000000);
    emit(10);
    integer_at(1,193);
    state.matches=2;
    emit(10);
    event[8]={};event[9]={};
    emit(11);
    check(R"lua(
        assert(target_rows[1].target.status_word==193 and target_rows[1].target.index==2)
        assert(target_rows[2].target.status_word==0xffffffff)
        assert(target_rows[3].target.state=='unavailable' and not target_rows[3].target.status_word)
        assert(target_rows[4].target.state=='ambiguous' and not target_rows[4].target.status_word)
        assert(target_rows[5].state=='unavailable' and target_rows[5].target.state=='unavailable')
        return fdk.off(target_token)
    )lua");
    check(R"lua(
        assert(stop_combat_log() and export_combat_log('targets.json'))
        local log=fdk.decode_json(fdk.read_data('targets.json'))
        assert(log.version==5 and log.sources.resource_target_status=='roster_status_word' and #log.records==5)
        assert(log.records[1].target.status_word==193 and log.records[1].target.index==2)
        assert(log.records[2].target.status_word==0xffffffff)
        assert(not log.records[3].target.status_word and log.records[3].state=='copied')
        assert(not log.records[4].target.status_word and not log.records[5].target.status_word)
        return not pcall(start_combat_log,false,false,nil,true)
    )lua", "CombatObservation");

    check(R"lua(
        local kind,invoke=fdk.binding_kind,fdk.invoke
        fdk.binding_kind=function(name)
            if name=='engine.battle_activity' then return 'typed' end
            if name=='game.mod_panel' then return 'typed' end
            if name=='game.overlay' then return 'string' end
            return kind(name)
        end
        fdk.mod_panel=function() return true end
        fdk.invoke=function(name,...)
            if name=='engine.battle_activity' then
                if active then return true,4,1 end
                return false,0
            end
            return invoke(name,...)
        end
        function get_window() return fdk.decode_json(combat_window_meter()) end
        active=false
        return start_combat_log(false,true) and show_combat_meter()
    )lua", "CombatObservation");
    const auto sample=[&]{require(fdkss_tick(f.runtime,.10)==FDKSS_OK,"setter window update");};
    sample();
    state.matches=1;
    integer_at(8,8);integer_at(9,20);
    emit(10);
    check("active=true; return get_window().state=='inactive'","CombatObservation");sample();
    emit(10);
    state.matches=2;integer_at(8,15);emit(10);
    string_at(3,"ep");event[8]={};event[9]={};emit(11);
    sample();
    check(R"lua(
        local window=get_window()
        assert(window.state=='active' and window.resources.state=='unsupported')
        local hp,ep=window.setter_effects.hp,window.setter_effects.ep
        assert(hp.deliveries==2 and hp.copied==2 and hp.unchanged==1)
        assert(hp.increased==0 and hp.decreased==7 and hp.readback_unavailable==0)
        assert(hp.first_order > window.open_order and hp.last_order == hp.first_order+1)
        assert(hp.target_states.unique==1 and hp.target_states.ambiguous==1)
        assert(ep.deliveries==1 and ep.copied==0 and ep.readback_unavailable==1)
        assert(ep.decreased==nil and ep.increased==nil and ep.target_states.unavailable==1)
        local text=fdk.read_mod_snapshot(fdk.mod_name,'overlay_text',1)
        assert(text:find('Copied setter changes  |  gain / loss',1,true))
        assert(text:find('HP  |  2 copied  |  +0 / -7',1,true))
        assert(text:find('EP  |  0 copied  |  1 unavailable',1,true))
        active=false
        return true
    )lua", "CombatObservation");sample();
    emit(11);
    check(R"lua(
        local window=get_window()
        assert(window.state=='closed' and window.closing=='observed_end')
        assert(window.setter_effects.ep.deliveries==1)
        return stop_combat_log() and start_combat_log()
    )lua", "CombatObservation");
    check("active=true; return true","CombatObservation");sample();
    check("return get_window().state=='active' and get_window().setter_effects==nil and stop_combat_log() and hide_combat_meter()",
          "CombatObservation");
}
void test_battle_copies() {
    Fixture f;f.script("Battle","");f.create();
    struct State {bool absent=false,malformed=false,empty=false;std::array<std::uint32_t,8> row{60000,45,1813,12186,1000,1000,199,200};};State state;
    const auto snapshot=+[](void *opaque,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        require(count==0,"battle arguments reached native");const auto &state=*static_cast<State *>(opaque);
        fdkss_value value{};if(state.absent)return emit(sink,&value);
        value.type=FDKSS_INTEGER;value.integer=state.empty ? 0 : 1;if(emit(sink,&value))return 1;
        value={};value.type=FDKSS_STRING;value.string=reinterpret_cast<const char *>(state.row.data());
        value.string_size=state.empty ? 0 : (state.malformed ? 31 : sizeof(state.row));return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.battle_snapshot",snapshot,&state)==FDKSS_OK && fdkss_start(f.runtime)==FDKSS_OK,"battle setup");
    char result[256]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Battle",lua,result,sizeof(result))==FDKSS_OK,"battle Lua copy");return std::string(result);};
    require(run("held=fdk.battle_snapshot();return held.count,held.records[1].index,held.records[1].status_word,held.records[1].hp,held.atomic")=="1\t0\t60000\t1813\tfalse","battle populated decode");
    state.row[0]=60001;state.row[2]=900;
    require(run("local current=fdk.battle_snapshot();return held.records[1].hp,current.records[1].hp,held.records[1].status_word,current.records[1].status_word")=="1813\t900\t60000\t60001","battle replacement changed held copy");
    require(run("held.records[1].hp=7;return fdk.battle_snapshot().records[1].hp")=="900","battle local edit wrote source");
    state.absent=true;require(run("return fdk.battle_snapshot()")=="nil","battle absent");state.absent=false;
    state.malformed=true;require(run("return pcall(fdk.battle_snapshot)").starts_with("false\t"),"battle truncated packet accepted");state.malformed=false;
    state.row[2]=state.row[3]+1;require(run("return pcall(fdk.battle_snapshot)").starts_with("false\t"),"battle invalid resources accepted");
    require(run("return pcall(fdk.battle_snapshot,1)").starts_with("false\t"),"battle arguments ignored");
    run(R"(observed={}; timer=fdk.observe_battle_roster(.02,function(state,s)
        table.insert(observed,state..(s and s.count==1 and tostring(s.records[1].hp) or ''))
        if s and s.count==1 then s.records[1].hp=0 end
    end))");
    const auto tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"battle observation tick");};
    tick();tick();state.row[2]=900;tick();tick();
    state.row[2]=901;tick();state.absent=true;tick();tick();
    state.absent=false;state.empty=true;tick();state.empty=false;tick();
    require(run("return fdk.cancel_timer(timer)")=="true","cancel battle observation");
    state.absent=true;tick();
    require(run("return table.concat(observed,',')")=="read_failed,populated900,populated901,unavailable,empty,populated901",
            "battle roster observation lost an interval, leaked a callback edit or failed to coalesce");
}
void test_battle_activity() {
    Fixture f;f.script("Activity","");f.create();
    enum State { inactive,active,absent,failed,malformed,roster_change } state=inactive;
    const auto native=+[](void *opaque,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t) {
        require(count==0,"battle activity arguments reached native");
        const auto value_state=*static_cast<State *>(opaque);
        fdkss_value value{};
        if(value_state==failed)return 1;
        if(value_state==absent)return emit(sink,&value);
        const bool is_active=value_state==active || value_state==roster_change;
        value.type=FDKSS_BOOLEAN;value.boolean=is_active;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_INTEGER;
        value.integer=value_state==malformed ? 71 : value_state==roster_change ? 5 : is_active ? 6 : 0;
        if(emit(sink,&value))return 1;
        if(!is_active)return 0;
        value.integer=0x34;return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.battle_activity",native,&state)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"initialize battle activity fixture");
    const auto run=[&](const char *lua) {
        char result[256]{};
        require(fdkss_execute(f.runtime,"Activity",lua,result,sizeof(result))==FDKSS_OK,"battle activity Lua");
        return std::string(result);
    };
    run(R"(
        seen={}
        token=fdk.observe_battle_activity(.02,function(current,previous,initial)
            if current then
                assert(current.atomic==false and current.roster_count==(current.active and 6 or 0))
                local previous_count=previous and previous.roster_count
                table.insert(seen,table.concat({tostring(initial),tostring(current.active),tostring(current.raw_flags),tostring(previous_count)},'/'))
                current.roster_count=999
            else table.insert(seen,'absent') end
        end,function(reason) assert(type(reason)=='string');table.insert(seen,'gap') end)
    )");
    const auto tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"battle activity observer tick");};
    tick();tick();state=active;tick();tick();state=failed;tick();tick();state=active;tick();
    state=absent;tick();tick();state=malformed;
    require(run("return pcall(fdk.battle_activity_snapshot)").starts_with("false\t"),"invalid roster count accepted");
    require(run("return pcall(fdk.battle_activity_snapshot,1)").starts_with("false\t"),"extra activity argument accepted");
    require(run("return fdk.cancel_timer(token)")=="true","cancel battle activity observer");
    tick();
    require(run("return table.concat(seen,',')")=="true/false/nil/nil,false/true/52/0,gap,true/true/52/nil,absent",
            "battle activity initial observation, deduplication, interruption and cancellation");
    run(R"(
        windows={}
        local capabilities=fdk.combat_observation_capabilities()
        assert(capabilities.activity=='battle_activity' and capabilities.action_attribution==false)
        capabilities.activity=nil
        token=fdk.observe_combat('activity',.02,function(row)
            assert(row.kind=='activity' and row.basis=='battle_activity' and row.sequence==#windows+1)
            windows[#windows+1]=table.concat({row.state,row.window_id or '-',row.boundary or '-',row.roster_count or '-'},'/')
            if row.state=='active' then assert(row.raw_flags==52) else assert(row.raw_flags==nil) end
            row.window_id=999
        end)
    )");
    state=active;tick();tick();state=roster_change;tick();state=failed;tick();tick();
    state=active;tick();state=absent;tick();tick();state=inactive;tick();state=active;tick();state=inactive;tick();
    require(run("return fdk.cancel_timer(token)")=="true","cancel combat activity subscription");
    state=active;tick();
    require(run("return table.concat(windows,',')") ==
            "active/1/initially_active/6,active/1/-/5,interrupted/1/lost/-,active/2/initially_active/6,"
            "unavailable/2/lost/-,inactive/-/-/0,active/3/observed_start/6,inactive/3/observed_end/0",
            "combat windows across baseline, gap, absence, active changes and cancellation");
}
void test_battle_mode(const char *mode) {
    Fixture f;f.script("Mode","");f.create();
    enum State { inactive,active,absent,failed,malformed } state=inactive;
    const auto native=+[](void *opaque,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t) {
        require(count==0,"battle mode arguments reached native");
        const auto current=*static_cast<State *>(opaque);
        fdkss_value row{};
        if(current==failed)return 1;
        if(current==absent)return emit(sink,&row);
        row.type=current==malformed ? FDKSS_INTEGER : FDKSS_BOOLEAN;
        row.boolean=current==active;
        return emit(sink,&row);
    };
    const auto binding=std::string("engine.")+mode;
    require(fdkss_register_typed_native(f.runtime,binding.c_str(),native,&state)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"initialize battle mode fixture");
    const auto run=[&](const char *lua) {
        char result[256]{};
        require(fdkss_execute(f.runtime,"Mode",lua,result,sizeof(result))==FDKSS_OK,"battle mode Lua");
        return std::string(result);
    };
    run((std::string("mode='")+mode+"'").c_str());
    run(R"(
        seen={}
        snapshot=fdk[mode..'_snapshot']
        token=fdk['observe_'..mode](.02,function(current,previous,initial)
            if current then assert(current.atomic==false and current.roster_count==nil) end
            local active=current and tostring(current.active) or 'absent'
            local prior=previous and tostring(previous.active) or 'absent'
            table.insert(seen,table.concat({tostring(initial),active,prior},'/'))
            if current then current.active=99 end
        end,function(reason) assert(type(reason)=='string');table.insert(seen,'gap') end)
    )");
    const auto tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"battle mode observer tick");};
    tick();tick();state=active;tick();state=failed;tick();tick();state=active;tick();
    state=absent;tick();tick();state=malformed;
    require(run("return pcall(snapshot)").starts_with("false\t"),"invalid battle mode storage accepted");
    require(run("return pcall(snapshot,1)").starts_with("false\t"),"extra battle mode argument accepted");
    require(run("return fdk.cancel_timer(token)")=="true","cancel battle mode observer");
    tick();
    require(run("return table.concat(seen,',')")=="true/false/absent,false/true/false,gap,true/true/absent,false/absent/true",
            "battle mode samples, deduplication, interruption and cancellation");
    run(R"(
        windows={}
        assert(fdk.combat_observation_capabilities().activity==mode)
        local missing,reason=fdk.observe_combat('resources',.02,function() error('unsupported delivery') end)
        assert(missing==nil and reason=='unsupported')
        local party,party_reason=fdk.observe_combat('party_resources',.02,function() error('unsupported delivery') end,1)
        assert(party==nil and party_reason=='unsupported' and fdk.combat_observation_capabilities().party_resources==nil)
        token=fdk.observe_combat('activity',.02,function(row)
            assert(row.basis==mode and row.roster_count==nil and row.raw_flags==nil)
            windows[#windows+1]=row.boundary or row.state
            if row.boundary=='observed_end' then assert(fdk.cancel_timer(token)) end
        end)
    )");
    state=inactive;tick();state=active;tick();state=inactive;tick();state=active;tick();
    require(run("return table.concat(windows,',')")=="inactive,observed_start,observed_end",
            "battle mode windows and cancellation from callback");
}
void test_enemy_slot_health() {
    Fixture f;f.script("Enemies","");f.create();
    enum State { present,absent,malformed } mode=present;
    enum KeysState { both_keys,selector_only,missing_keys,bad_key } keys_state=both_keys;
    const auto native=+[](void *opaque,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t) {
        require(count==4 && args[0].type==FDKSS_STRING && std::string_view(args[0].string,args[0].string_size)=="\1\4Root" &&
            args[1].integer==5 && args[2].integer==1 && args[3].type==FDKSS_STRING && args[3].string_size==0,
            "enemy HP exact Scene path and explicit empty name routing");
        const auto state=*static_cast<State *>(opaque);
        const std::array<std::uint32_t,2> words{0x80000000u,state==malformed ? 0x7f800000u : 0x42968000u};
        fdkss_value value{};
        if(state!=absent) {
            value.type=FDKSS_STRING;value.string=reinterpret_cast<const char *>(words.data());value.string_size=sizeof(words);
        }
        return emit(sink,&value);
    };
    const auto keys=+[](void *opaque,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t) {
        require((count==3 || (count==4 && args[3].type==FDKSS_STRING && args[3].string_size==0)) &&
            args[0].type==FDKSS_STRING && std::string_view(args[0].string,args[0].string_size)=="\1\4Root" &&
            args[1].integer==5 && args[2].integer==1,"Kyoto exact Scene key arguments");
        const auto state=*static_cast<KeysState *>(opaque);
        fdkss_value value{};
        if(state==missing_keys)return emit(sink,&value);
        value.type=FDKSS_INTEGER;value.integer=50000;
        if(emit(sink,&value))return 1;
        if(state==selector_only)value={};
        else value.integer=state==bad_key ? -1 : 0xffffffffLL;
        return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.scene_actor_slot_health",native,&mode)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_slot_keys",keys,&keys_state)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"start enemy health fixture");
    const auto run=[&](const char *lua) {
        char result[256]{};
        require(fdkss_execute(f.runtime,"Enemies",lua,result,sizeof(result))==FDKSS_OK,"enemy slot Lua");
        return std::string(result);
    };
    require(run("path={{class_name='Root',ordinal=1}}; local h=fdk.scene_actor_health_at_path(path,5,'');"
                "return 1/h.current_hp,h.base_maximum_hp,h.atomic,h.address")=="-inf\t75.25\tfalse\tnil","enemy health exact values");
    mode=absent;
    require(run("return fdk.scene_actor_health_at_path(path,5,'')")=="nil","missing enemy status");
    mode=malformed;
    require(run("return pcall(fdk.scene_actor_health_at_path,path,5,'')").starts_with("false\t"),"invalid enemy health accepted");
    require(run("return pcall(fdk.scene_actor_health_at_path,path,4097,'')").starts_with("false\t"),"invalid enemy slot accepted");
    require(run("local k=fdk.scene_actor_keys_at_path(path,5,'');return k.actor_selector,k.status_key,k.atomic,k.address")==
            "50000\t4294967295\tfalse\tnil","Kyoto raw key pair copied to Lua");
    run(R"lua(
        assert(not pcall(fdk.copy_scene_actor_pose_with_selector,path,5))
        assert(not pcall(fdk.find_scene_actor_by_selector,path,50000))
        assert(not pcall(fdk.observe_scene_actor_by_selector,path,50000,.02,function() end))
        assert(not pcall(fdk.observe_scene_actor_pose_with_selector,path,5,nil,.02,function() end))
    )lua");
    keys_state=selector_only;
    require(run("local k=fdk.scene_actor_keys_at_path(path,5);return k.actor_selector,k.status_key")==
            "50000\tnil","Kyoto selector with absent status");
    keys_state=missing_keys;
    require(run("return fdk.scene_actor_keys_at_path(path,5)")=="nil","missing Kyoto slot");
    keys_state=bad_key;
    require(run("return pcall(fdk.scene_actor_keys_at_path,path,5)").starts_with("false\t"),"invalid Kyoto key accepted");
    require(run("return pcall(fdk.scene_actor_keys_at_path,path,0)").starts_with("false\t"),"invalid Kyoto slot accepted");
}
void test_character_model_copy() {
    Fixture f;f.script("Models","");f.create();
    struct State {std::string name="hero";bool absent=false,malformed=false;int version=4;};State state;
    const auto model=+[](void *opaque,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        require(count==1 && args[0].type==FDKSS_STRING && std::string_view(args[0].string,args[0].string_size)=="@fixture","model helper reference routing");
        const auto &state=*static_cast<State *>(opaque);fdkss_value value{};
        if(state.absent)return emit(sink,&value);
        value.type=FDKSS_STRING;value.string=state.name.data();value.string_size=state.name.size();if(emit(sink,&value))return 1;
        for(const auto number:{state.version,3,247}){value={};value.type=state.malformed ? FDKSS_NUMBER : FDKSS_INTEGER;value.integer=number;if(emit(sink,&value))return 1;}
        return 0;
    };
    require(fdkss_register_typed_native(f.runtime,"engine.actor_model",model,&state)==FDKSS_OK && fdkss_start(f.runtime)==FDKSS_OK,"model setup");
    char result[256]{};
    const auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Models",lua,result,sizeof(result))==FDKSS_OK,"model helper Lua");return std::string(result);};
    require(run("cached=fdk.object('@fixture'):model_info();return cached.name,cached.format_version,cached.mesh_count,cached.node_count")=="hero\t4\t3\t247","copied model fields");
    state.name="changed";require(run("local m=fdk.object('@fixture'):model_info();return cached.name,m.name,cached==m")=="hero\tchanged\tfalse","model copied ownership");
    require(run("return pcall(function()return fdk.object('@fixture'):model_info(1)end)").starts_with("false\t"),"model extra argument refused");
    state.absent=true;require(run("return fdk.object('@fixture'):model_info()")=="nil","model absent");state.absent=false;
    state.version=5;require(run("return fdk.object('@fixture'):model_info().format_version")=="5","model version5 copied");
    state.version=6;require(run("return pcall(function()return fdk.object('@fixture'):model_info()end)").starts_with("false\t"),"unknown model version refused");state.version=4;
    state.malformed=true;require(run("return pcall(function()return fdk.object('@fixture'):model_info()end)").starts_with("false\t"),"model malformed numbers refused");state.malformed=false;
    state.name=std::string("a\0b",3);require(run("return pcall(function()return fdk.object('@fixture'):model_info()end)").starts_with("false\t"),"model embedded nul refused");
    state.name.assign(64,'x');require(run("return pcall(function()return fdk.object('@fixture'):model_info()end)").starts_with("false\t"),"model oversized name refused");
}
void test_conditional_time_scale() {
    Fixture f;f.script("Scale","");f.create();
    struct State {float scale=1.f;int calls=0;bool bad_result=false;} state;
    auto native=+[](void *opaque,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &state=*static_cast<State *>(opaque);
        ++state.calls;
        require(count==2,"scale test argument count");
        const auto number=[](const fdkss_value &value) {
            return value.type==FDKSS_INTEGER ? static_cast<double>(value.integer) : value.number;
        };
        const auto previous=state.scale;
        const bool matches=number(args[0])==static_cast<double>(previous);
        if(matches)state.scale=static_cast<float>(number(args[1]));
        fdkss_value v{};
        v.type=FDKSS_BOOLEAN;v.boolean=matches;if(emit(sink,&v))return 1;
        v.type=FDKSS_NUMBER;v.number=previous;if(emit(sink,&v))return 1;
        v.number=state.bad_result ? 2.f : state.scale;
        return emit(sink,&v);
    };
    const auto coordinate=+[](void *user,const fdkss_value *args,std::size_t count,fdkss_result_fn emit,void *sink,
                              char *,std::size_t)->int {
        auto &calls=*static_cast<int *>(user);
        ++calls;
        if(count!=3 || args[0].type!=FDKSS_STRING || std::string_view(args[0].string,args[0].string_size)!="z" ||
           args[1].type!=FDKSS_INTEGER || args[1].integer!=3 || args[2].type!=FDKSS_NUMBER || args[2].number!=-0.3)return 1;
        fdkss_value row{};
        row.type=FDKSS_BOOLEAN;
        row.boolean=1;
        if(emit(sink,&row))return 1;
        row.type=FDKSS_NUMBER;
        row.number=3;
        if(emit(sink,&row))return 1;
        row.number=-.3f;
        return emit(sink,&row);
    };
    int coordinate_calls=0, position_calls=0, actor_position_calls=0;
    const auto position=+[](void *user,const fdkss_value *args,std::size_t count,fdkss_result_fn emit,void *sink,
                            char *,std::size_t)->int {
        ++*static_cast<int *>(user);
        if (count==7) {
            require(args[0].type==FDKSS_STRING && std::string_view(args[0].string,args[0].string_size)=="@selected",
                    "conditional Actor position lost the selected reference");
            ++args;
            --count;
        }
        require(count==6,"conditional position must send six coordinates");
        for (int i=0;i<6;++i) require(args[i].type==FDKSS_INTEGER && args[i].integer==i+1,"XYZ argument order");
        fdkss_value response{};response.type=FDKSS_BOOLEAN;response.boolean=1;
        if (emit(sink,&response))return 1;
        response.type=FDKSS_NUMBER;
        for (int i=1;i<=3;++i) {response.number=i;if(emit(sink,&response))return 1;}
        return 0;
    };
    struct ResourceEdit {int calls=0;std::int64_t cp=198;bool malformed=false;} resource;
    const auto edit_resource=+[](void *user,const fdkss_value *args,std::size_t count,fdkss_result_fn emit,void *sink,
                                 char *,std::size_t)->int {
        auto &state=*static_cast<ResourceEdit *>(user);
        ++state.calls;
        if(count==7) {
            if(args[0].type!=FDKSS_STRING || std::string_view(args[0].string,args[0].string_size)!="\1\1S" ||
               args[1].type!=FDKSS_INTEGER || args[2].type!=FDKSS_STRING || args[3].type!=FDKSS_STRING)return 1;
            if(args[1].integer!=2 || std::string_view(args[3].string,args[3].string_size)!="actor") {
                const fdkss_value absent{};
                return emit(sink,&absent);
            }
            args+=4;
            count-=4;
        }
        if (count==4) {
            if (args[0].type!=FDKSS_STRING || std::string_view(args[0].string,args[0].string_size)!="@selected") return 1;
            ++args;
            --count;
        }
        if(count!=3 || args[0].type!=FDKSS_STRING || std::string_view(args[0].string,args[0].string_size)!="cp" ||
           args[1].type!=FDKSS_INTEGER || args[2].type!=FDKSS_INTEGER)return 1;
        const auto previous=state.cp;
        const bool matches=previous==args[1].integer;
        if(matches)state.cp=std::clamp<std::int64_t>(args[2].integer,0,200);
        fdkss_value value{};
        value.type=FDKSS_BOOLEAN;value.boolean=matches;if(emit(sink,&value))return 1;
        value.type=FDKSS_INTEGER;value.integer=previous;if(emit(sink,&value))return 1;
        value.integer=state.malformed ? 0 : state.cp;if(emit(sink,&value))return 1;
        value.integer=200;return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.set_time_scale_if_current",native,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.set_player_position_if_current",position,&position_calls)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.set_player_actor_position_if_current",position,&actor_position_calls)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.set_player_coordinate_if_current",coordinate,&coordinate_calls)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.set_player_resource_if_current",edit_resource,&resource)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.set_character_resource_if_current",edit_resource,&resource)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.set_scene_actor_resource_if_current",edit_resource,&resource)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"conditional scale setup");
    char text[256]{};
    const auto run=[&](const char *code) {
        require(fdkss_execute(f.runtime,"Scale",code,text,sizeof(text))==FDKSS_OK,"conditional scale Lua");
        return std::string(text);
    };
    require(run("local row=fdk.set_time_scale_if_current(.5,.75);return row.applied,row.previous,row.value,row.atomic")==
            "false\t1.0\t1.0\tfalse" && state.scale==1,"conditional scale copied mismatch");
    require(run("local row=fdk.set_time_scale_if_current(1,.75);return row.applied,row.previous,row.value")==
            "true\t1.0\t0.75" && state.scale==.75,"conditional scale copied success");
    require(run("return pcall(fdk.set_time_scale_if_current,math.huge,.75)").starts_with("false\t") &&
            run("return pcall(fdk.set_time_scale_if_current,1,.249999999)").starts_with("false\t") &&
            state.calls==2,"conditional scale validates arguments before native access");
    state.bad_result=true;
    require(run("return pcall(fdk.set_time_scale_if_current,.5,1)").starts_with("false\t"),
            "conditional scale refuses mismatched result");
    require(run("local r=fdk.set_player_position_if_current({1,2,3},{4,5,6});return r.submitted,r.previous[2],r.atomic")==
            "true\t2.0\tfalse","conditional position SDK result");
    require(run("local a=fdk.object('@selected'); return a:set_player_position_if_current({1,2,3},{4,5,6}).submitted")=="true" &&
            actor_position_calls==1 && position_calls==1,"receiver-specific placement routing");
    require(run("return (pcall(fdk.set_player_position_if_current,{1,2,3},{4,5,6,7}))")=="false" &&
            run("return (pcall(fdk.set_player_position_if_current,{1,0/0,3},{4,5,6}))")=="false" &&
            position_calls==1,"conditional position argument validation");
    require(run("local r=fdk.set_player_coordinate_if_current('z',3,-.3);"
                "return r.applied,r.previous,r.value==string.unpack('<f',string.pack('<f',-.3)),r.atomic")==
            "true\t3.0\ttrue\tfalse","conditional coordinate result and float32 rounding");
    require(run("return pcall(fdk.set_player_coordinate_if_current,'yaw',3,-.3)").starts_with("false\t") &&
            run("return pcall(fdk.set_player_coordinate_if_current,'z',3,1000001)").starts_with("false\t") &&
            run("return pcall(fdk.set_player_coordinate_if_current,'z',math.huge,1)").starts_with("false\t") &&
            coordinate_calls==1,"conditional coordinate validates arguments before native access");
    require(run("local r=fdk.set_player_resource_if_current('cp',197,999);"
                "return r.applied,r.previous,r.value,r.maximum,r.atomic")==
            "false\t198\t198\t200\tfalse" && resource.cp==198,"conditional resource mismatch differs");
    require(run("local r=fdk.set_player_resource_if_current('cp',198,999);return r.applied,r.previous,r.value")==
            "true\t198\t200" && resource.cp==200,"conditional resource clamp differs");
    require(run("return pcall(fdk.set_player_resource_if_current,'cp',198.0,200)").starts_with("false\t") &&
            run("return pcall(fdk.set_player_resource_if_current,'max_cp',200,198)").starts_with("false\t") &&
            resource.calls==2,"conditional resource invalid arguments reached native");
    resource.malformed=true;
    require(run("return pcall(fdk.set_player_resource_if_current,'cp',198,199)").starts_with("false\t"),
            "conditional resource accepted a result inconsistent with a mismatch");
    resource.malformed=false;
    require(run(R"lua(
        local a=fdk.object('@selected')
        local r=a:set_property_if_current('cp',199,198)
        assert(not r.applied and r.previous==200 and r.value==200)
        assert(a:set_property_if_current('cp',200,199).applied)
        assert(a:set_property_if_current('cp',199,200).applied)
        assert(not pcall(a.set_property_if_current,a,'max_cp',200,199))
        local expired=fdk.object('@expired')
        return (pcall(expired.set_property_if_current,expired,'cp',200,199))
    )lua")=="false" && resource.cp==200,"guarded character resource selection and restoration");
    state.bad_result=false;
    require(run(R"lua(
        local invoke=fdk.invoke
        function fdk.invoke(binding,root,...)
            if binding~='engine.property_schema' then return invoke(binding,root,...) end
            if root=='framework' then return -1,'time_scale','number',true end
            if root=='actor' then return -1,'position_z','number',false end
            if root=='player' then
                return -1,'hp','integer',true,'ep','integer',true,'cp','integer',true,
                       'position_x','number',true,'position_y','number',true,'position_z','number',true,
                       'yaw_radians','number',true,'max_cp','integer',false
            end
            error('unknown schema root')
        end
        local n=0
        for _,root in ipairs({'framework','player','actor'}) do
            for _,row in ipairs(fdk.property_schema(root)) do
                if row.conditional_write then n=n+1 end
            end
        end
        return n
    )lua")=="7","guarded property discovery");
    require(run("return fdk.set_property_if_current('framework','time_scale',.75,1).value")=="1.0" &&
            run("return fdk.set_property_if_current('player','position_z',3,-.3).applied")=="true" &&
            run("return fdk.set_property_if_current('player','cp',199,198).applied")=="false" &&
            run("return fdk.set_property_if_current('player','cp',200,198).value")=="198",
            "schema dispatch, stale comparison or native result differs");
    require(run(R"lua(
        local locator={path={{class_name='S',ordinal=1}},direct_slot=2,class_name='Character',first_name='actor'}
        local edit=fdk.set_scene_actor_resource_if_current
        local denied=edit(locator,'cp',197,200)
        assert(denied.state=='value_changed' and not denied.applied and denied.value==198)
        local applied=edit(locator,'cp',198,999)
        assert(applied.state=='applied' and applied.applied and applied.value==200 and not applied.atomic)
        locator.direct_slot=3
        local changed=edit(locator,'cp',200,198)
        assert(changed.state=='selection_changed' and changed.value==nil and not changed.atomic)
        locator.direct_slot=2
        locator.first_name='other'
        assert(edit(locator,'cp',200,198).state=='selection_changed')
        locator.first_name='actor'
        return edit(locator,'cp',200,198).value
    )lua")=="198" && resource.cp==198,"exact slot resource arguments, refusal and conditional result");
    const auto before=resource.calls;
    require(run(R"lua(
        local edit=fdk.set_property_if_current
        assert(not pcall(edit,'actor','position_z',3,-.3))
        assert(not pcall(edit,'player','yaw_radians',0,1))
        assert(not pcall(edit,'player','unknown',0,1))
        assert(not pcall(edit,'absent','cp',198,199))
        assert(not pcall(edit,'player','cp',198.0,199))
        assert(not pcall(edit,'player','cp',198,199,nil))
        fdk.binding_kind=function() return nil end
        assert(fdk.property_schema('player')[3].conditional_write==false)
        return (pcall(edit,'player','cp',198,199))
    )lua")=="false" && resource.calls==before && coordinate_calls==2,"unsupported property reached a setter");
}
void test_scene_load_history_copy() {
    Fixture f;f.script("SceneLoads","");f.create();
    struct State {std::int64_t first=0;bool wrapped=false;std::string bytes;int mode=0,calls=0;} state;
    const auto native=+[](void *u,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &state=*static_cast<State *>(u);
        ++state.calls;
        if(count)return 1;
        fdkss_value v{};
        v.type=FDKSS_INTEGER;v.integer=state.first;if(emit(sink,&v))return 1;
        v.type=FDKSS_BOOLEAN;v.boolean=state.wrapped;if(emit(sink,&v))return 1;
        if(state.mode==1)return 0;
        v.type=FDKSS_STRING;v.string=state.bytes.data();v.string_size=state.bytes.size();
        return emit(sink,&v);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.scene_load_history",native,&state)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"Scene load history fixture");
    char result[256]{};
    auto run=[&](const char *lua) {
        require(fdkss_execute(f.runtime,"SceneLoads",lua,result,sizeof(result))==FDKSS_OK,"Scene load history Lua");
        return std::string(result);
    };
    auto record=[](const std::string &path,bool okay) {
        std::string packed(257,'\0');
        packed[0]=okay ? 1 : 0;
        packed.replace(1,path.size(),path);
        return packed;
    };
    require(run("local s=fdk.scene_load_history(); return #s.entries,s.truncated,s.sequence_wrapped")==
            "0\tfalse\tfalse","Scene load history empty");
    require(run("return pcall(fdk.scene_load_history,nil)").starts_with("false\t") && state.calls==1,
            "Scene load history arguments refused");
    state.first=1;
    state.bytes=record("scene/inner.json",false)+record("scene/outer.json",true);
    require(run("saved=fdk.scene_load_history(); local a,b=saved.entries[1],saved.entries[2];"
                "return a.sequence,a.path,a.succeeded,b.sequence,b.path,b.succeeded")==
            "1\tscene/inner.json\tfalse\t2\tscene/outer.json\ttrue","Scene load history records and order");
    require(run("saved.entries[1].path='changed'; return fdk.scene_load_history().entries[1].path")=="scene/inner.json",
            "Scene load history values are independent");
    state.first=20;state.bytes.clear();
    for(unsigned i=0;i<32;++i)state.bytes+=record(std::string(255,'x'),true);
    require(run("local h=fdk.scene_load_history(); return h.entries[1].sequence,h.entries[32].sequence,"
                "#h.entries[1].path,h.truncated,h.sequence_wrapped")=="20\t51\t255\ttrue\tfalse","history capacity and overwrite");
    state.first=1;state.wrapped=true;state.bytes=record("new",true);
    require(run("local h=fdk.scene_load_history();return h.entries[1].sequence,h.truncated,h.sequence_wrapped")==
            "1\ttrue\ttrue","history sequence wrap");
    state.wrapped=false;
    auto refused=[&] {return run("return pcall(fdk.scene_load_history)").starts_with("false\t");};
    state.mode=1;require(refused(),"history truncated arity");state.mode=0;
    state.first=0;require(refused(),"history populated with no sequence");
    state.first=2;require(refused(),"history incomplete overwritten range");
    state.first=INT64_MAX;state.bytes+=record("new",true);require(refused(),"history sequence overflow");
    state.first=1;
    for(auto malformed:{record("",false),record("\x01",true),record("foo",true).substr(0,256)}) {
        state.bytes=malformed;require(refused(),"history malformed row");
    }
    state.bytes=record("foo",true);state.bytes[256]='x';require(refused(),"history nonzero path tail");
    state.bytes=record("foo",true);state.bytes[0]=2;require(refused(),"history unknown completion result");

    state.first=0;state.bytes.clear();
    require(run(
        "batches={}; token=fdk.observe_scene_loads(.05,function(batch) "
        "  batches[#batches+1]=table.concat({#batch.entries,batch.entries[1].sequence,"
        "  batch.entries[#batch.entries].sequence,tostring(batch.missed),tostring(batch.sequence_restarted)},'|');"
        "  batch.entries[1].path='local edit'; table.remove(batch.entries) end); "
        "return math.type(token)")=="integer","Scene load observer timer");
    auto tick=[&] {require(fdkss_tick(f.runtime,.05)==FDKSS_OK,"Scene load owner update");};
    tick();
    require(run("return #batches")=="0","no Scene load callback before a completion");
    state.first=1;state.bytes=record("first",false)+record("second",true);
    tick();tick();
    require(run("return #batches,batches[1],fdk.scene_load_history().entries[1].path")=="1\t2|1|2|0|false\tfirst",
            "Scene load delivery coalesces repeats and owns callback values");
    state.first=6;state.bytes.clear();
    for(unsigned i=0;i<32;++i)state.bytes+=record("entry",true);
    tick();
    require(run("return #batches,batches[2]")=="2\t32|6|37|3|false","Scene load observer reports overwritten rows");
    state.first=7;
    tick();
    require(run("return #batches,batches[3]")=="3\t1|38|38|0|false","Scene load observer delivers only new rows");
    state.first=1;state.wrapped=true;state.bytes=record("restart",true);
    tick();tick();
    require(run("return #batches,batches[4],fdk.cancel_timer(token),fdk.cancel_timer(token)")==
            "4\t1|1|1|nil|true\ttrue\tfalse","Scene load observer reports and resumes after sequence restart");
    state.bytes+=record("after cancellation",true);
    tick();
    require(run("return #batches")=="4","cancelled Scene load observer skips subsequent completions");
    require(run("bad_token=fdk.observe_scene_loads(.05,function()error('failure')end); "
                "return pcall(fdk.observe_scene_loads,0,print)").starts_with("false\t"),"Scene load observer invalid interval");
    tick();
    require(run("return fdk.cancel_timer(bad_token)")=="false","Scene load observer callback failure cancels timer");
}
struct SceneLoadFixture {
    std::int64_t sequence=0;
    bool drifting=false, succeeded=true;
    int fail_on_read=0;

    static int FDKSS_CALL read(void *u,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t) {
        if(count)return 1;
        auto &marker=*static_cast<SceneLoadFixture *>(u);
        if(marker.fail_on_read>0 && --marker.fail_on_read==0)return 1;
        if(marker.drifting)++marker.sequence;
        fdkss_value value{};
        if(!marker.sequence)return emit(sink,&value);
        value.type=FDKSS_INTEGER;value.integer=marker.sequence;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_STRING;value.string="fixture";value.string_size=7;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_BOOLEAN;value.boolean=marker.succeeded;
        return emit(sink,&value);
    }
};

void test_selector_pose() {
    Fixture f;f.script("Selector","");f.create();
    struct Page {
        int calls=0;
        std::int64_t selector=0;
        unsigned slots=2;
        float x=1.5f;
        bool other_class=false,emit_selector=true,short_result=false,absent=false;
        bool lookup=false,wrong_path=false;
        char first_name='Z';
        std::int64_t requested=0,matches=1;
        std::uint32_t slot=2;
    } page,lookup;
    lookup.lookup=true;
    const auto read=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &p=*static_cast<Page *>(user);++p.calls;
        require(count==(p.lookup?2:3) && args[0].type==FDKSS_STRING &&
                std::string_view(args[0].string,args[0].string_size)=="\1\4Root" && args[1].type==FDKSS_INTEGER,
                "expected a selector request on the root path");
        if(p.lookup)require(args[1].integer==p.requested,"selector lookup changed its key");
        else require(args[1].integer==2 && args[2].type==FDKSS_INTEGER && args[2].integer==1,
                     "selector must use one exact slot page");
        fdkss_value v{};
        if(p.absent)return emit(sink,&v);
        const bool found=p.lookup?p.slot!=0:p.slots>=2;
        v.type=FDKSS_INTEGER;
        for(int word:{found?1:0,1,1,0}){v.integer=word;if(emit(sink,&v))return 1;}
        std::array<char,240> data{};
        const char *type=p.other_class?"Other":".?AVActor@chara@tx2@@";
        std::memcpy(data.data()+4,type,std::strlen(type));
        data[132]=1;data[140]=p.first_name;
        const std::array<float,7> pose{p.x,-0.f,2.f,3.f,4.f,5.f,6.f};
        std::memcpy(data.data()+212,pose.data(),sizeof(pose));
        v={.type=FDKSS_STRING,.string=data.data(),.string_size=found?data.size():0u};
        if(emit(sink,&v))return 1;
        const std::uint32_t index=1;
        v.string=reinterpret_cast<const char *>(&index);v.string_size=found?4:0;
        if(emit(sink,&v))return 1;
        std::array<char,136> node{};
        std::memcpy(node.data()+4,&p.slots,4);std::memcpy(node.data()+8,p.wrong_path?"Else":"Root",4);
        v.string=node.data();v.string_size=node.size();
        if(emit(sink,&v))return 1;
        if(p.short_result)return 0;
        if(p.lookup) {
            v.string=reinterpret_cast<const char *>(&p.slot);v.string_size=found?4:0;
            if(emit(sink,&v))return 1;
            v={};v.type=FDKSS_INTEGER;v.integer=p.matches;
            if(emit(sink,&v))return 1;
        }
        v={};
        if(p.emit_selector){v.type=FDKSS_INTEGER;v.integer=p.selector;}
        return emit(sink,&v);
    };
    struct Current {
        bool absent=false,other=false;
        int change_on_read=0;
    } identity;
    const auto current=+[](void *user,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        if(count)return 1;
        auto &scene=*static_cast<Current *>(user);
        if(scene.change_on_read>0 && --scene.change_on_read==0)scene.other=!scene.other;
        fdkss_value v{};
        if(scene.absent)return emit(sink,&v);
        v={.type=FDKSS_STRING,.string="path",.string_size=4};
        if(emit(sink,&v))return 1;
        v.string=scene.other?"scene/other.json":"scene/field.json";v.string_size=16;
        return emit(sink,&v);
    };
    SceneLoadFixture load{};
    require(fdkss_register_typed_native(f.runtime,"engine.scene_actor_selector_page",read,&page)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_by_selector",read,&lookup)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_load",SceneLoadFixture::read,&load)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.current_scene",current,&identity)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"start selector page fixture");
    const auto run=[&](const char *lua) {
        char out[512]{};
        if(fdkss_execute(f.runtime,"Selector",lua,out,sizeof(out))!=FDKSS_OK)
            throw std::runtime_error(std::string("Selector pose Lua failed. ")+fdkss_last_error(f.runtime));
        return std::string(out);
    };
    const auto tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"selector pose tick");};
    run(R"lua(
        path={{class_name='Root',ordinal=1}}
        read=fdk.copy_scene_actor_pose_with_selector
        find=fdk.find_scene_actor_by_selector
        follow=fdk.observe_scene_actor_by_selector
        watch=fdk.observe_scene_actor_pose_with_selector
        local function fn() end
        for _,bad in ipairs({-1,1.0,4294967296,false,{},'1'}) do
            assert(not pcall(read,path,2,nil,bad))
            assert(not pcall(find,path,bad))
            assert(not pcall(follow,path,bad,.02,fn))
            assert(not pcall(watch,path,2,nil,.02,fn,nil,nil,bad))
        end
        assert(not pcall(read,path,2,nil,0,nil) and not pcall(watch,path,2,nil,.02,fn,nil,nil,0,nil))
        assert(not pcall(read,path,0) and not pcall(read,path,4097) and not pcall(read,path,2,string.char(0)))
        assert(not pcall(watch,path,2,nil,.02,fn,nil,1) and not pcall(watch,path,2,nil,.02,fn,nil,4097))
    )lua");
    run(R"lua(
        local fn=function() end
        assert(not pcall(follow,path,0,0,fn) and not pcall(follow,path,0,61,fn))
        assert(not pcall(follow,{},0,.02,fn) and not pcall(follow,false,0,.02,fn))
        assert(not pcall(follow,path,0,.02,fn,nil,nil) and not pcall(follow,path,0,.02))
        assert(not pcall(follow,path,0,.02,fn,false))
        assert(not pcall(find,path) and not pcall(find,path,0,nil))
        assert(not pcall(find,false,0) and not pcall(find,{},0))
        assert(not pcall(find,{{class_name='Root',ordinal=2}},0))
    )lua");
    require(!page.calls && !lookup.calls,"invalid selector input reached a page");
    run(R"lua(
        local result=assert(find(path,0))
        assert(result.state=='unique' and result.count==1 and result.slot_count==2)
        assert(result.scene_index==1 and result.atomic==false)
        original=assert(result.pose)
        assert(original.first_name=='Z' and original.actor_selector==0 and original.direct_slot==2)
        assert(original.class_name=='.?AVActor@chara@tx2@@' and original.atomic==false and original.address==nil)
        assert(original.position[1]==1.5 and 1/original.position[2]==-math.huge and original.rotation_xyzw[4]==6)
        assert(original.path~=path and original.path[1]~=path[1] and original.path[1].class_name=='Root')
    )lua");
    lookup.slot=1;lookup.x=7;
    run(R"lua(
        local moved=assert(find(path,0).pose)
        assert(moved.direct_slot==1 and moved.position[1]==7 and moved.actor_selector==0)
        assert(original.direct_slot==2 and original.position[1]==1.5)
    )lua");
    lookup.selector=lookup.requested=0xffffffffu;
    require(run("return find(path,4294967295).pose.actor_selector")=="4294967295","lookup lost unsigned selector");
    require(lookup.calls==3 && !page.calls,"selector lookup must use one traversal per call");
    lookup.requested=0;
    const auto lookup_refused=[&]{
        require(run("return pcall(find,path,0)").starts_with("false\t"),"invalid selector lookup result accepted");
    };
    lookup_refused(); // Different selector than requested.
    lookup.selector=0;lookup.other_class=true;lookup_refused();
    lookup.other_class=false;lookup.slot=3;lookup_refused();
    lookup.slot=1;lookup.wrong_path=true;lookup_refused();
    lookup.wrong_path=false;lookup.short_result=true;lookup_refused();
    lookup.short_result=false;lookup.matches=2;lookup_refused(); // Ambiguous with a pose.
    lookup.matches=1;lookup.emit_selector=false;lookup_refused();
    lookup.slot=0;lookup_refused(); // Unique without a pose.
    lookup.matches=-1;lookup_refused();
    lookup.matches=3;lookup_refused(); // More matches than direct slots.
    lookup.matches=0;lookup.emit_selector=true;lookup_refused();
    lookup.emit_selector=false;
    run("local r=find(path,0);assert(r.state=='missing' and r.count==0 and not r.pose and r.slot_count==2)");
    lookup.matches=2;
    run("local r=find(path,0);assert(r.state=='ambiguous' and r.count==2 and not r.pose)");
    lookup.matches=0;lookup.wrong_path=true;
    run("assert(find(path,0)==nil)");
    lookup.wrong_path=false;lookup.absent=true;
    run("assert(find(path,0)==nil)");
    run(R"lua(
        held=assert(read(path,2,'Z',0))
        assert(held.actor_selector==0 and not held.atomic and held.direct_slot==2 and held.first_name=='Z')
        assert(held.position[1]==1.5 and 1/held.position[2]==-math.huge and held.rotation_xyzw[4]==6)
        assert(read(path,2,'Z',1)==nil and read(path,2,'')==nil)
    )lua");
    require(page.calls==3,"selector read must use one native page per request");
    page.selector=0xffffffff;
    require(run("return read(path,2).actor_selector,held.actor_selector")=="4294967295\t0","unsigned selector or owned copy");
    const auto refused=[&] {
        require(run("return pcall(read,path,2)").starts_with("false\t"),"invalid selector response accepted");
    };
    page.selector=-1;refused();page.selector=0x100000000LL;refused();
    page.selector=50100;page.short_result=true;refused();page.short_result=false;
    page.emit_selector=false;refused();
    page.other_class=true;
    require(run("return read(path,2)")=="nil","wrong class supplied a selector pose");
    page.emit_selector=true;refused();
    page.other_class=false;page.slots=1;refused();
    page.emit_selector=false;
    require(run("return read(path,2)")=="nil","missing slot supplied a selector pose");
    page.slots=2;page.emit_selector=true;
    page.selector=0;
    run(R"lua(
        function bind_character()
            return fdk.bind_scene_actor_pose(path,2,'.?AVActor@chara@tx2@@',2,'Z')
        end
        read_bound,baseline=bind_character()
        assert(baseline.actor_selector==0 and baseline.position[1]==1.5)
        baseline.actor_selector=42
        assert(read_bound().actor_selector==0)
    )lua");
    page.selector=0xffffffff;
    require(run("return read_bound()")=="nil\tactor_selector_changed","zero selector did not pin a Kyoto binding");
    page.selector=0;
    const auto stale_calls=page.calls;
    require(run("return read_bound()")=="nil\tactor_selector_changed" && page.calls==stale_calls,
            "expired Kyoto reader followed a reused selector");
    page.selector=50100;
    run("read_bound=assert(bind_character())");
    page.first_name='B';
    require(run("return read_bound()")=="nil\tno_match","bound Kyoto character changed its name");
    page.first_name='Z';page.emit_selector=false;
    require(run("return bind_character()")=="nil\tread_failed","Kyoto binding accepted a missing selector");
    page.emit_selector=true;
    run(R"lua(
        events={}
        function record(now,previous,initial)
            assert(initial==(previous==nil))
            if not now.pose then events[#events+1]=now.state;return end
            local pose=now.pose
            assert(pose.path[1].ordinal==1 and pose.first_name=='Z' and not pose.atomic)
            if not initial then
                assert(previous.pose.actor_selector==pose.actor_selector and previous.pose.position[1]==1.5)
            end
            events[#events+1]=(initial and 'start' or 'change')..pose.actor_selector
            pose.actor_selector=-1;pose.position[1]=99;pose.path[1].ordinal=3
        end
        function gap(reason) events[#events+1]=reason end
        token=watch(path,2,'Z',.02,record,gap)
        path[1].ordinal=2
    )lua");
    tick();tick();page.x=2.f;tick();
    page.selector=50101;tick();tick();
    page.selector=0;tick();load.sequence=1;tick();
    require(run("return table.concat(events,','),fdk.cancel_timer(token)")==
            "start50100,change50100,start50101,start0,start0\ttrue","same-pose replacement or Scene load reused an old baseline");
    run("events={};path[1].ordinal=1;token=watch(path,2,'Z',.02,record,gap,2,0)");
    tick();page.selector=1;tick();tick();page.selector=0;tick();
    page.slots=3;page.selector=1;tick();page.slots=2;page.selector=0;tick();
    page.emit_selector=false;tick();tick();page.emit_selector=true;tick();
    load.drifting=true;page.selector=1;tick();load={};page.selector=0;tick();
    require(run("return table.concat(events,','),fdk.cancel_timer(token)")==
            "start0,actor_selector_changed,start0,slot_count_changed,start0,read_failed,start0,scene_changed,start0\ttrue",
            "selector interruption delivery, precedence or baseline reset");
    run("events={};token=watch(path,2,'Z',.02,record,nil,nil,0)");
    tick();page.selector=1;tick();page.selector=0;tick();
    page.other_class=true;page.emit_selector=false;tick();
    require(run("return table.concat(events,','),fdk.cancel_timer(token)")=="start0,start0,missing\ttrue",
            "selector mismatch without an interruption callback or wrong-class match");
    page.other_class=false;page.emit_selector=true;page.absent=true;
    require(run("return read(path,2,'Z',0)")=="nil","absent Scene supplied a selector pose");
    run("events={};token=watch(path,2,'Z',.02,record,gap,2,0)");
    tick();tick();page.absent=false;tick();page.absent=true;tick();page.absent=false;tick();
    require(run("return table.concat(events,','),fdk.cancel_timer(token)")==
            "scene_unavailable,start0,scene_unavailable,start0\ttrue","absent selector page did not reset count checks");
    run("events={};token=watch(path,2,'other',.02,record,gap,2,1)");
    tick();page.selector=1;tick();
    require(run("return table.concat(events,','),fdk.cancel_timer(token)")=="missing\ttrue",
            "wrong name must not reveal changes to a selector");
    const auto calls=page.calls;tick();tick();
    require(page.calls==calls,"cancelled selector watch kept reading");

    // Poll the entire Scene by selector, including when the old slot no longer matches.
    lookup=Page{};
    lookup.lookup=true;
    run(R"lua(
        events={}
        function receive(now,previous,initial)
            assert(initial==(previous==nil) and now.scene_kind=='path' and now.scene_value=='scene/field.json')
            assert(now.atomic==false and now.scene_index==1)
            local label=initial and 'start' or 'delta'
            if now.pose then
                local p=now.pose
                assert(now.state=='unique' and now.count==1 and p.actor_selector==0 and p.atomic==false)
                assert(p.path[1].class_name=='Root' and p.path[1].ordinal==1)
                assert(p.class_name=='.?AVActor@chara@tx2@@' and 1/p.position[2]==-math.huge and p.rotation_xyzw[4]==6)
                if previous then
                    local q=previous.pose
                    assert(q.direct_slot==p.direct_slot and q.first_name==p.first_name)
                    assert(q.path[1]~=p.path[1] and q.path[1].ordinal==1 and q.position[1]==1.5)
                    assert(q.rotation_xyzw[4]==6 and previous.slot_count==now.slot_count)
                end
                label=label..p.first_name..p.direct_slot..'/'..now.slot_count
                p.path[1].ordinal=3;p.position[1]=99;p.rotation_xyzw[4]=-1;p.direct_slot=42
            else
                assert(now.state=='missing' and now.count==0 or now.state=='ambiguous' and now.count>=2)
                label=label..now.state..now.count
            end
            events[#events+1]=label
            now.slot_count=0;now.state='edited'
        end
        local owner={{class_name='Root',ordinal=1}}
        token=follow(owner,0,.02,receive,gap)
        owner[1].class_name='Edited'
    )lua");
    tick();tick();lookup.x=7;tick();
    lookup.slot=1;tick();lookup.slots=3;tick();lookup.first_name='A';tick();tick();
    require(lookup.calls==7 && run("return table.concat(events,',')")==
            "startZ2/2,deltaZ2/2,startZ1/2,startZ1/3,startA1/3","selector watch missed a move or compared different locators");
    run("events={}");
    lookup.slot=0;lookup.matches=0;lookup.emit_selector=false;tick();tick();
    lookup.matches=2;tick();tick();lookup.matches=3;tick();
    lookup.matches=1;lookup.slot=1;lookup.emit_selector=true;tick();
    ++load.sequence;tick();
    require(run("return table.concat(events,',')")==
            "startmissing0,startambiguous2,deltaambiguous3,startA1/3,startA1/3","nonunique selector, recovery or same-Scene reload");
    run("events={}");
    lookup.absent=true;tick();tick();lookup.absent=false;tick();
    lookup.short_result=true;tick();tick();lookup.short_result=false;tick();
    load.drifting=true;lookup.short_result=true;tick();lookup.short_result=false;load={};tick();
    load.fail_on_read=2;tick();tick();
    require(run("return table.concat(events,','),fdk.cancel_timer(token),fdk.cancel_timer(token)")==
            "scene_unavailable,startA1/3,read_failed,startA1/3,scene_changed,startA1/3,read_failed,startA1/3\ttrue\tfalse",
            "selector watch gap precedence, deduplication, recovery or cancellation");
    run("events={};token=follow(path,0,.02,receive)");
    tick();lookup.absent=true;tick();lookup.absent=false;tick();
    require(run("return table.concat(events,','),fdk.cancel_timer(token)")=="startA1/3,startA1/3\ttrue",
            "selector watch silently reused a sample from before a gap");
    run(R"lua(
        events={}
        token=follow(path,0,.02,function(now,old,initial)
            assert(initial and not old)
            events[#events+1]=now.scene_value
        end,gap)
    )lua");
    tick();identity.other=true;tick();identity.change_on_read=2;tick();tick();
    identity.absent=true;tick();tick();identity.absent=false;tick();
    require(run("return table.concat(events,','),fdk.cancel_timer(token)")==
            "scene/field.json,scene/other.json,scene_changed,scene/field.json,scene_unavailable,scene/field.json\ttrue",
            "selector watch crossed a Scene change or supplied a pose without a Scene");
    run("token=follow(path,0,.02,function() error('stop') end)");
    tick();
    require(run("return fdk.cancel_timer(token)")=="false","throwing selector callback kept its timer");
    const auto queries=lookup.calls;
    tick();tick();
    require(lookup.calls==queries,"cancelled selector observer kept searching");
}

void test_scene_actor_metadata_copy() {
    Fixture f;f.script("Metadata","");f.script("CombatObservation","");
    std::ifstream example(FDKSS_COMBAT_OBSERVATION,std::ios::binary);
    require(example.good(),"party CombatObservation example fixture");
    std::ofstream(f.root/"CombatObservation/Scripts/main.lua",std::ios::app)<<example.rdbuf();
    f.create();
    struct State {std::string bytes,indices,nodes;std::int64_t count=1,scenes=1,fields=1,mask=1;int mode=0,calls=0;
                  std::array<uint32_t,2> slots{1,3}; int next_match=4; bool locators=false;
                  bool health_page=false,resource_page=false,health_available=true;
                  std::array<std::int32_t,2> hp{16777217,16777218};
                  std::array<std::int32_t,6> resources{16777217,16777218,310,320,66,180};} state,selected_health,selected_resources,selected_nordics;
    selected_health.health_page=true;
    selected_resources.mode=1;
    auto row=[] {
        std::string bytes(212,'\0');const std::uint32_t flags=0xffffffff,length=2,hash=0xffffffff;
        std::memcpy(bytes.data(),&flags,4);std::memcpy(bytes.data()+4,".?AVFixture@fdk@@",17);
        std::memcpy(bytes.data()+132,&length,4);std::memcpy(bytes.data()+136,&hash,4);
        bytes[140]=char(0x81);bytes[141]=char(0xff);return bytes;
    };
    state.bytes=row();const auto valid=state.bytes;
    auto native=+[](void *u,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &s=*static_cast<State *>(u);++s.calls;
        const bool by_path=count>=3 && count<=5 && args[0].type==FDKSS_STRING && args[2].type==FDKSS_INTEGER;
        const bool page=by_path || (count>=3 && count<=5 && args[0].type==FDKSS_INTEGER);
        if(page) {
            require(args[1].type==FDKSS_INTEGER && args[2].type==FDKSS_INTEGER,"Actor page bounds routed");
            if(count>=4)require(args[3].type==FDKSS_STRING,"Actor class page filter routed");
            if(count==5)require(args[4].type==FDKSS_BOOLEAN && args[4].boolean,"Actor page inheritance routed");
            if(by_path) {
                const std::string_view path(args[0].string,args[0].string_size);
                require(path.size()==6 && path.starts_with("\1\1S") && path.substr(4)=="\1S","Scene path bytes routed");
            }
        } else if(count==3 || count==4) {
            require((args[0].type==FDKSS_NIL || args[0].type==FDKSS_STRING) &&
                    args[1].type==FDKSS_INTEGER && args[2].type==FDKSS_STRING,"stored Actor selection routed");
            if(count==4)require(args[3].type==FDKSS_BOOLEAN || args[3].type==FDKSS_STRING,"stored Actor selection option routed");
        } else if(count==2) {
            require(args[0].type==FDKSS_STRING && args[1].type==FDKSS_BOOLEAN,"derived Actor selection routed");
        } else if(count && (count!=1 || args[0].type!=FDKSS_STRING || !args[0].string_size))return 1;
        fdkss_value v{};
        if(s.mode==1){v.type=FDKSS_NIL;return emit(sink,&v);}
        v.type=FDKSS_INTEGER;
        for(auto integer:{s.count,s.scenes,s.fields,s.mask}){v.integer=integer;if(emit(sink,&v))return 1;}
        v.type=FDKSS_STRING;v.string=s.bytes.data();v.string_size=s.bytes.size();if(emit(sink,&v))return 1;
        if(s.mode==3) {
            v.string=s.indices.data();v.string_size=s.indices.size();if(emit(sink,&v))return 1;
            v.string=s.nodes.data();v.string_size=s.nodes.size();if(emit(sink,&v))return 1;
            if(count>=4 && page) {
                v.string=reinterpret_cast<const char *>(s.slots.data());v.string_size=sizeof(s.slots);
                if(emit(sink,&v))return 1;
                v.type=FDKSS_INTEGER;v.integer=s.next_match;return emit(sink,&v);
            }
            if(s.locators) {
                v.string=reinterpret_cast<const char *>(s.slots.data());v.string_size=sizeof(s.slots);
                return emit(sink,&v);
            }
            if(s.health_page || s.resource_page) {
                v={};
                if(s.health_available) {
                    v.type=FDKSS_STRING;
                    v.string=reinterpret_cast<const char *>(s.resource_page ? s.resources.data() : s.hp.data());
                    v.string_size=s.resource_page ? sizeof(s.resources) : sizeof(s.hp);
                }
                return emit(sink,&v);
            }
            return 0;
        }
        return s.mode==2?emit(sink,&v):0;
    };
    auto ancestry=+[](void *,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        if(count!=1 || args[0].type!=FDKSS_STRING || std::string_view(args[0].string,args[0].string_size)!=".?AVFixture@fdk@@")return 1;
        constexpr char chain[]=".?AVFixture@fdk@@\n.?AVActor@fdk@@";
        fdkss_value result{.type=FDKSS_STRING,.string=chain,.string_size=sizeof(chain)-1};
        return emit(sink,&result);
    };
    struct Scene {unsigned reads=0;bool drifting=false;const char *label="fixture";} scene;
    auto current_scene=+[](void *user,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        if(count)return 1;
        auto &scene=*static_cast<Scene *>(user);
        const bool other=(++scene.reads%2==0) && scene.drifting;
        if (!scene.label) {
            const fdkss_value absent{};
            return emit(sink,&absent);
        }
        fdkss_value value{.type=FDKSS_STRING,.string="name",.string_size=4};
        if(emit(sink,&value))return 1;
        value.string=other?"other":scene.label;
        value.string_size=std::strlen(value.string);
        return emit(sink,&value);
    };
    auto controlled=+[](void *u,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &s=*static_cast<State *>(u);
        ++s.calls;
        const bool waypoint=count==3 && args[2].type==FDKSS_STRING;
        const bool nearby=(count==2 || waypoint) && args[0].type==FDKSS_STRING && args[1].type==FDKSS_INTEGER;
        const auto name=waypoint ? std::string_view(args[2].string,args[2].string_size) : std::string_view{};
        const bool tree=nearby || (count==1 && args[0].type==FDKSS_BOOLEAN && args[0].boolean);
        if(count && !tree)return 1;
        fdkss_value value{};
        if(s.mode==1)return emit(sink,&value);
        value.type=FDKSS_STRING;
        value.string="ADOL";
        value.string_size=4;
        if(emit(sink,&value))return 1;
        value.type=s.mode==4 ? FDKSS_NIL : FDKSS_INTEGER;
        value.integer=s.mode==2 ? -1 : 0xf0000000LL;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_INTEGER;
        value.integer=tree ? 3 : 1;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_STRING;
        value.string=s.bytes.data()+212;
        value.string_size=s.mode==3 ? 27 : 28;
        if(!tree)return emit(sink,&value);
        if(emit(sink,&value))return 1;
        value.type=FDKSS_INTEGER;
        value.integer=s.mode==5 ? 4 : 3;
        if(emit(sink,&value))return 1;
        std::array<char,3*136> nodes{};
        for(size_t i=0;i<3;++i) {
            nodes[i*136]=i ? 1 : 0;
            nodes[i*136+4]=i==2 && s.mode!=6 ? (nearby ? 4 : 1) : 0;
            const char *name=i ? "Child" : "Root";
            std::memcpy(nodes.data()+i*136+8,name,std::strlen(name));
        }
        value.type=FDKSS_STRING;
        value.string=nodes.data();
        value.string_size=nodes.size();
        if(!nearby)return emit(sink,&value);
        if(emit(sink,&value))return 1;
        value.type=FDKSS_INTEGER;
        const int matches=waypoint && name=="missing" ? 0 : waypoint && name=="X" ? 1 : 2;
        value.integer=s.mode==7 ? 4 : matches;
        if(emit(sink,&value))return 1;
        std::array<char,112> records{};
        const double distance=4;
        for(unsigned i=0;i<2;++i) {
            auto *row=records.data()+56*i;
            std::memcpy(row,&distance,8);
            row[8]=s.mode==8 ? 2 : static_cast<char>(i+2);
            row[24]='X';
            if(name=="duplicate")std::memcpy(row+24,name.data(),name.size());
        }
        value.type=FDKSS_STRING;
        value.string=records.data();
        value.string_size=56*std::min<std::int64_t>(args[1].integer,matches);
        return emit(sink,&value);
    };
    auto controlled_slot=+[](void *u,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &s=*static_cast<State *>(u);
        ++s.calls;
        if(count)return 1;
        fdkss_value value{};
        if(s.mode==1)return emit(sink,&value);
        value.type=FDKSS_INTEGER;
        for(auto word:{3,s.mode==5 ? 4 : 3,s.mode==6 ? 5 : 4}) {
            value.integer=word;
            if(emit(sink,&value))return 1;
        }
        value={.type=FDKSS_STRING,.string=".?AVFixture@fdk@@",.string_size=17};
        if(emit(sink,&value))return 1;
        value.string="\x81\xff";value.string_size=2;
        if(emit(sink,&value))return 1;
        std::array<char,3*136> nodes{};
        for(size_t i=0;i<3;++i) {
            nodes[i*136]=i ? 1 : 0;
            nodes[i*136+4]=i ? 4 : 0;
            std::memcpy(nodes.data()+i*136+8,i ? "Child" : "Root",i ? 5 : 4);
        }
        value.string=nodes.data();value.string_size=nodes.size();
        return emit(sink,&value);
    };
    struct HealthState {
        std::int64_t bits=0x431d0000,maximum=0x431d0000;
        bool absent=false,refuse=false;
        unsigned calls=0;
        int party_id=0,row=0;
        bool by_id=false,controlled=false;
        HealthState *first_member=nullptr;
    } health,party_health,other_health;
    SceneLoadFixture load;
    other_health.by_id=true;
    other_health.party_id=2;
    party_health.party_id=2;
    party_health.row=1;
    auto controlled_health=+[](void *u,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &registered=*static_cast<HealthState *>(u);
        const bool first=registered.first_member && count && args[0].type==FDKSS_INTEGER && args[0].integer==1;
        auto &s=first ? *registered.first_member : registered;
        ++s.calls;
        if(s.refuse)return 1;
        bool maximum=count!=0;
        if(s.by_id) {
            if((count!=2 && count!=3) || args[0].type!=FDKSS_INTEGER || args[0].integer!=(first ? 1 : 2) ||
               args[1].type!=FDKSS_BOOLEAN ||
               (count==3 && (args[2].type!=FDKSS_BOOLEAN || !args[2].boolean)))return 1;
            maximum=args[1].boolean!=0;
        } else if(count && (count!=1 || args[0].type!=FDKSS_BOOLEAN || !args[0].boolean))return 1;
        fdkss_value result{};
        if(s.absent)return emit(sink,&result);
        result.type=FDKSS_STRING;
        result.string="ADOL";
        result.string_size=4;
        if(emit(sink,&result))return 1;
        result.type=FDKSS_INTEGER;
        for(auto value:{0xf0000000LL,1LL,static_cast<long long>(s.bits)}) {
            result.integer=value;
            if(emit(sink,&result))return 1;
        }
        if(maximum) {
            result.integer=s.maximum;
            if(emit(sink,&result))return 1;
        }
        if(s.party_id) {
            result.integer=s.party_id;
            if(emit(sink,&result))return 1;
            result.integer=s.row;
            if(emit(sink,&result))return 1;
            if(s.by_id) {
                result.type=FDKSS_BOOLEAN;
                result.boolean=s.controlled;
                if(emit(sink,&result))return 1;
                if(count==3) {
                    result.type=FDKSS_INTEGER;
                    result.integer=1;
                    if(emit(sink,&result))return 1;
                    const float pose[]{1,-2,3,0,0,0,1};
                    result.type=FDKSS_STRING;
                    result.string=reinterpret_cast<const char *>(pose);
                    result.string_size=sizeof(pose);
                    return emit(sink,&result);
                }
            }
        }
        return 0;
    };
    require(fdkss_register_typed_native(f.runtime,"engine.scene_actor_metadata",native,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.controlled_character",controlled,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.controlled_character_slot",controlled_slot,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.controlled_character_health",controlled_health,&health)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.controlled_party_member",controlled_health,&party_health)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.party_member",controlled_health,&other_health)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_load",SceneLoadFixture::read,&load)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_tree_details",native,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_slot_matches",native,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_page",native,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_page_by_path",native,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_selected_health_page",native,&selected_health)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_selected_nordics_health_page",native,&selected_nordics)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_selected_resources_page",native,&selected_resources)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_details",native,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_class_ancestry",ancestry,nullptr)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.current_scene",current_scene,&scene)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"metadata setup");
    char out[1024]{};
    auto run=[&](const char *lua) {
        if(fdkss_execute(f.runtime,"Metadata",lua,out,sizeof(out))!=FDKSS_OK)
            throw std::runtime_error(std::string("Metadata Lua failed. ")+fdkss_last_error(f.runtime));
        return std::string(out);
    };
    require(run("held=fdk.scene_actor_metadata_snapshot();local r=held.actors[1];return held.actor_count,held.string_hashes[1],r.strings[1].hex,r.strings[1].hash,r.update_flags,held.atomic")=="1\ttrue\t81ff\t4294967295\t4294967295\tfalse","metadata hashed copy");
    require(run("held.actors[1].strings[1].hex='bad';return fdk.scene_actor_metadata_snapshot().actors[1].strings[1].hex")=="81ff","metadata owned nested strings");
    const auto calls=state.calls;require(run("return pcall(fdk.scene_actor_metadata_snapshot,1)").starts_with("false\t") && calls==state.calls,"metadata arguments reached native");
    state.mode=1;require(run("return fdk.scene_actor_metadata_snapshot()")=="nil","metadata absent");state.mode=2;
    require(run("return pcall(fdk.scene_actor_metadata_snapshot)").starts_with("false\t"),"metadata extra arity");state.mode=0;
    for(unsigned mode=0;mode<7;++mode) {
        state.bytes=valid;
        if(mode==0)state.bytes[132]=32;
        if(mode==1)state.bytes[140]=0;
        if(mode==2)state.bytes[142]=1;
        if(mode==3)state.bytes[131]=1;
        if(mode==4)state.bytes[172]=1;
        if(mode==5)state.bytes[180]=1;
        if(mode==6)state.bytes.pop_back();
        require(run("return pcall(fdk.scene_actor_metadata_snapshot)").starts_with("false\t"),"metadata packed boundaries");
    }
    state.bytes=valid;state.fields=2;state.mask=0;
    require(run("return pcall(fdk.scene_actor_metadata_snapshot)").starts_with("false\t"),"metadata fabricated absent hash");
    std::fill(state.bytes.begin()+136,state.bytes.begin()+140,0);
    const std::uint32_t second_length=1;std::memcpy(state.bytes.data()+172,&second_length,4);state.bytes[180]='s';
    require(run("local s=fdk.scene_actor_metadata_snapshot();return #s.string_hashes,s.string_hashes[1],s.string_hashes[2],s.actors[1].strings[1].hash,s.actors[1].strings[2].hex")=="2\tfalse\tfalse\tnil\t73","metadata two unhashed strings");
    const auto dual=state.bytes;state.fields=0;require(run("return pcall(fdk.scene_actor_metadata_snapshot)").starts_with("false\t"),"metadata field count");
    state.fields=2;state.mask=4;require(run("return pcall(fdk.scene_actor_metadata_snapshot)").starts_with("false\t"),"metadata hash mask");
    state.mask=0;state.count=0;state.bytes.clear();require(run("local s=fdk.scene_actor_metadata_snapshot();return s.actor_count,#s.actors,#s.string_hashes")=="0\t0\t2","metadata available empty");
    for(unsigned i=0;i<4096;++i)state.bytes+=dual;state.count=4096;
    require(state.bytes.size()==868352 && run("return #fdk.scene_actor_metadata_snapshot().actors")=="4096","metadata maximum real typed copy");
    state.count=4097;require(run("return pcall(fdk.scene_actor_metadata_snapshot)").starts_with("false\t"),"metadata count bound");

    std::string first=dual,second=dual;
    const std::array<float,7> first_values{-0.f,1.5f,0.f,2.f,0.f,0.f,1.f};
    const std::array<float,7> second_values{0.f,9.f,0.f,6.f,0.f,0.f,-1.f};
    second[140]='b';
    first.append(reinterpret_cast<const char *>(first_values.data()),sizeof(first_values));
    second.append(reinterpret_cast<const char *>(second_values.data()),sizeof(second_values));
    state.count=2;state.bytes=first+second;
    require(run("local s=fdk.scene_actor_details_snapshot(); local a,b=s.actors[1],s.actors[2]; return "
                "s.atomic,a.class_name==b.class_name,a.strings[1].hex,a.translation[2],1/a.translation[1],"
                "b.strings[1].hex,b.translation[2],b.rotation_xyzw[1]")=="false\ttrue\t81ff\t1.5\t-inf\t62ff\t9.0\t6.0",
            "details preserve row pairing and float bits");
    require(run("local s=fdk.scene_actor_details_snapshot(); s.actors[2].strings[1].hex='x'; s.actors[2].translation[2]=77; "
                "local a=fdk.scene_actor_details_snapshot().actors[2]; return a.strings[1].hex,a.translation[2]")=="62ff\t9.0",
            "details are owned nested values");
    state.mode=3;state.scenes=3;state.nodes.assign(3*136,0);
    for(unsigned i=0;i<3;++i) {
        state.nodes[i*136]=i!=0;
        state.nodes[i*136+4]=i!=0;
        state.nodes[i*136+8]='S';
    }
    state.indices.assign(8,0);state.indices[0]=2;state.indices[4]=3;
    require(run("return pcall(fdk.scene_actor_page,2,1,2)").starts_with("false\t"),"sibling cannot fill an Actor page");
    state.indices[4]=2;state.nodes[136+4]=4;
    require(run("local p=fdk.scene_actor_page(2,2,2);return p.scene.actor_count,p.actors[1].slot,p.actors[2].slot,p.next_slot")==
            "4\t2\t3\t4","direct Actor page slots and continuation");
    require(run("local p=fdk.scene_actor_page(2,3,2);return p.actors[1].scene_index,p.next_slot")=="2\tnil","page at end");
    require(run("local p=fdk.scene_actor_page(2,1,2,'.?AVFixture@fdk@@');return p.actors[1].slot,p.actors[2].slot,p.next_slot")==
            "1\t3\t4","filtered Actor slots must preserve gaps and next match");
    run("path={{class_name='S',ordinal=1},{class_name='S',ordinal=1}}");
    const auto small_tree=state.nodes;
    state.nodes[5]=16;state.nodes[136+4]=0;state.nodes[136+5]=16;state.nodes[272+4]=0;
    require(run("local p=fdk.scene_actor_slots_by_path(path,4095,2);"
                "return p.slot_count,p.slots[2].direct_slot,p.next_slot")=="4096\t4096\tnil",
            "copied locator page at the direct tree limit");
    require(run("return pcall(fdk.scene_actor_tree_details_snapshot)").starts_with("false\t"),
            "full details accepted a tree over its record limit");
    state.nodes[272+4]=1;
    require(run("return pcall(fdk.scene_actor_page,2,1,2)").starts_with("false\t"),"page accepted 8193 references");
    state.nodes[5]=0;state.nodes[136+4]=1;
    require(run("return pcall(fdk.scene_actor_page,2,1,2)").starts_with("false\t"),"page accepted 4097 direct slots");
    state.nodes=small_tree;
    require(run("local p=fdk.scene_actor_page_by_path(path,1,2,'.?AVFixture@fdk@@');"
                "return p.scene_index,p.actors[1].slot,p.actors[2].slot,p.next_slot")=="2\t1\t3\t4",
            "Scene path page continuation");
    require(run("local a=fdk.scene_actor_page(2,1,2,'.?AVActor@fdk@@',true);"
                "local b=fdk.scene_actor_page_by_path(path,1,2,'.?AVActor@fdk@@',true);"
                "return a.actors[1].class_name,b.actors[2].slot,b.next_slot")==".?AVFixture@fdk@@\t3\t4",
            "inherited Actor page selected concrete rows");
    require(run("return pcall(fdk.scene_actor_page_by_path,path,1,2,'Unrelated',true)").starts_with("false\t"),
            "inherited Actor page accepted unrelated row");
    require(run("path[2].ordinal=2; return pcall(fdk.scene_actor_page_by_path,path,2,2)").starts_with("false\t"),
            "path page accepted sibling payload");
    const auto path_calls=state.calls;
    require(run("path[1].ordinal=2;return pcall(fdk.scene_actor_page_by_path,path,1,1)").starts_with("false\t") &&
            state.calls==path_calls,"malformed path reached adapter");
    state.next_match=3;
    require(run("return pcall(fdk.scene_actor_page,2,1,2,'.?AVFixture@fdk@@')").starts_with("false\t"),"repeated cursor accepted");
    state.next_match=0;state.slots[1]=1;
    require(run("return pcall(fdk.scene_actor_page,2,1,2,'.?AVFixture@fdk@@')").starts_with("false\t"),"duplicate matching slot accepted");
    state.nodes[136+4]=1;state.indices[4]=3;
    require(run("local s=fdk.scene_actor_tree_details_snapshot(nil,2,'s'); return s.actors[1].scene_index,"
                "s.actors[2].scene_index,s.nodes[3].parent_index")=="2\t3\t1","indexed sibling rows");
    state.count=1;state.bytes=first;state.indices.resize(4);
    require(run(R"lua(
        local path={{class_name='S',ordinal=1},{class_name='S',ordinal=1}}
        local kind,name='.?AVFixture@fdk@@',string.char(129,255)
        slot_query=fdk.scene_actor_slot_query(path,1,kind,name)
        path[2].class_name='T'
        local results=slot_query:containing_scenes()
        assert(results.state=='unique' and results.scenes[1].path[2].class_name=='S')
        results.scenes[1].path[2].class_name='T'
        assert(slot_query:containing_scenes().scenes[1].path[2].class_name=='S')
        path[2].class_name='S'
        local function read(class,expected)
            return fdk.scene_actor_slot_query(path,1,class,expected):copy_properties({'position'})
        end
        assert(read('Other').state=='missing')
        assert(read(kind,'').state=='missing')
        assert(read(kind,'b').count==0)
        assert(read(kind,name).state=='unique')
        assert(not pcall(fdk.scene_actor_slot_query,path,1.0,kind))
        assert(not pcall(fdk.scene_actor_slot_query,path,1,kind,string.char(0)))
        local pose=assert(fdk.copy_scene_actor_at_path(path,1,kind,name))
        assert(pose.first_name==name and pose.direct_slot==1 and pose.atomic==false)
        assert(pose.token==nil and pose.address==nil and 1/pose.position[1]==-math.huge and #pose.rotation_xyzw==4)
        pose.path[2].ordinal=2
        assert(path[2].ordinal==1)
        assert(fdk.copy_scene_actor_at_path(path,1,'Other',name)==nil)
        assert(fdk.copy_scene_actor_at_path(path,1,kind,'')==nil)
        assert(not pcall(fdk.copy_scene_actor_at_path,path,4097,kind))
        local page=assert(fdk.scene_actor_slots_by_path(path,1,1))
        assert(page.scene_index==2 and page.examined_slots==1 and page.skipped_slots==0 and #page.slots==1)
        assert(page.slots[1].first_name==name and page.slots[1].class_name==kind and page.slots[1].direct_slot==1)
        page.slots[1].path[2].ordinal=2
        assert(path[2].ordinal==1)
        local sample=slot_query:copy_properties({'class','position','scene_index'})
        return sample.state,sample.values.class,1/sample.values.position[1],sample.values.scene_index
    )lua")=="unique\t.?AVFixture@fdk@@\t-inf\t2","direct slot class and raw-name guards");
    run(R"lua(
        local path={{class_name='S',ordinal=1},{class_name='S',ordinal=1}}
        local function callbacks(events,kind)
            return function(current,previous,initial)
                assert(initial and previous==nil and (not current or current.sequence==nil))
                events[#events+1]=current and (current.state or 'tree') or 'absent'
            end,function(...)
                if kind=='query' then assert(select('#',...)==0) end
                events[#events+1]=(...) or 'gap'
            end
        end
        loads_pose,loads_query={},{}
        load_timers={
            fdk.observe_scene_actor_at_path(path,1,'.?AVFixture@fdk@@',string.char(129,255),.01,
                                            callbacks(loads_pose,'pose')),
            slot_query:observe_properties({'position'},.01,callbacks(loads_query,'query'))
        }
    )lua");
    const auto sample_load=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"same-Scene load observation");};
    sample_load();sample_load();
    load.sequence=1;sample_load();sample_load();
    load.succeeded=false;load.sequence=2;sample_load();
    load.drifting=true;sample_load();sample_load();
    load.drifting=false;sample_load();
    load.sequence=-1;sample_load();sample_load();
    load.sequence=1;load.succeeded=true;sample_load();
    state.mode=1;scene.label=nullptr;sample_load();sample_load();
    load.sequence=2;sample_load();
    require(run(R"lua(
        for _,token in ipairs(load_timers) do assert(fdk.cancel_timer(token)) end
        return table.concat(loads_pose,','),table.concat(loads_query,',')
    )lua")=="present,present,present,scene_changed,present,read_failed,present,absent,absent\t"
            "unique,unique,unique,gap,unique,gap,unique,absent,absent",
            "same-name loads, gaps or absent roots crossed Scene observer baselines");
    load={};state.mode=3;scene.label="fixture";
    run(R"lua(
        property_log={}
        local function receive(current,previous,initial)
            assert(current.state=='unique' and previous==nil and initial)
            property_log[#property_log+1]='copy'
        end
        local function gap(...)
            assert(select('#',...)==0)
            property_log[#property_log+1]='gap'
        end
        local fields={'position'}
        retry_query=slot_query:observe_properties(fields,.01,receive,gap,true)
        legacy_query=slot_query:observe_properties(fields,.01,function() end,gap)
        assert(not pcall(slot_query.observe_properties,slot_query,fields,.01,receive,nil,true))
        assert(not pcall(slot_query.observe_properties,slot_query,fields,.01,receive,gap,'yes'))
        assert(not pcall(slot_query.observe_properties,slot_query,fields,.01,receive,gap,true,1))
    )lua");
    sample_load();sample_load();
    state.bytes.clear();sample_load();sample_load();
    state.bytes=first;sample_load();sample_load();
    require(run("return table.concat(property_log,','),fdk.cancel_timer(retry_query),fdk.cancel_timer(legacy_query)")==
            "copy,gap,copy\ttrue\tfalse","query recovery must be explicit and restart the comparison once");
    run(R"lua(
        local p={{class_name='S',ordinal=1},{class_name='S',ordinal=1}}
        local kind,name='.?AVFixture@fdk@@',string.char(129,255)
        pose_samples,pose_gaps={},{}
        pose_watch=fdk.observe_scene_actor_at_path(p,1,kind,name,.02,function(now,previous,initial)
            local pose=now.pose
            pose_samples[#pose_samples+1]={now.state,initial,previous and previous.state,
                previous and previous.pose and previous.pose.position[2]}
            if pose then
                assert(pose.path[2].ordinal==1 and pose.first_name==name and pose.direct_slot==1)
                assert(1/pose.position[1]==-math.huge and #pose.rotation_xyzw==4)
                pose.path[2].ordinal=3;pose.position[2]=77
            end
        end,function(reason) pose_gaps[#pose_gaps+1]=reason end)
        p[2].ordinal=2
    )lua");
    const auto pose_tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"slot pose observer tick");};
    pose_tick();pose_tick();
    require(run("return #pose_samples,table.unpack(pose_samples[1],1,3)")=="1\tpresent\ttrue\tnil",
            "copied slot observer initial sample or cadence");
    run("saved_slot=slot_query:copy_properties({'position'})");
    const float new_slot_y=2.5f;
    std::memcpy(state.bytes.data()+216,&new_slot_y,4);
    pose_tick();
    require(run("return #pose_samples,table.unpack(pose_samples[2],1,4)")=="2\tpresent\tfalse\tpresent\t1.5",
            "edited pose leaked into the copied slot observer state");
    scene.drifting=true;pose_tick();pose_tick();
    require(run("return #pose_samples,#pose_gaps,pose_gaps[1]")=="2\t1\tscene_changed",
            "mixed Scene read did not interrupt once");
    scene.drifting=false;scene.label=nullptr;pose_tick();
    require(run("return #pose_samples,#pose_gaps")=="2\t1","missing Scene identity escaped the gap");
    state.mode=1;pose_tick();
    require(run("return #pose_samples,table.unpack(pose_samples[3],1,3)")=="3\tabsent\ttrue\tnil",
            "absent slot observer did not start a fresh comparison");
    scene.label="fixture";state.mode=3;state.bytes=first;
    state.bytes[132]=0;state.bytes[140]=0;state.bytes[141]=0;
    pose_tick();
    require(run("return #pose_samples,fdk.cancel_timer(pose_watch),table.unpack(pose_samples[4],1,3)")=="4\ttrue\tmissing\ttrue\tnil",
            "copied slot observer failed to report the missing name and cancel");
    require(run("local path=slot_query:containing_scenes().scenes[1];return path")=="nil","changed slot name refuses");
    require(run("local p={{class_name='S',ordinal=1},{class_name='S',ordinal=1}};"
                "return fdk.scene_actor_slot_query(p,1,'.?AVFixture@fdk@@',''):copy_properties({'class'}).state")==
            "unique","unnamed Actor can be selected by direct slot");
    require(run("local r=slot_query:copy_properties({'position'});return r.state,r.values")=="missing\tnil",
            "the original slot query returned stale values after losing its match");
    state.bytes=first;
    run(R"lua(
        local p={{class_name='S',ordinal=1},{class_name='S',ordinal=1}}
        local function watch(receive,interrupted,expected)
            return fdk.observe_scene_actor_at_path(p,1,'.?AVFixture@fdk@@',string.char(129,255),.02,
                                                   receive,interrupted,expected)
        end
        counted={}
        local function receive(now,previous,initial)
            assert(initial==(previous==nil))
            counted[#counted+1]=initial and now.state or previous.state..'>'..now.state
            if now.pose then
                assert(now.pose.path[2].ordinal==1 and now.pose.position[2]==1.5)
                now.pose.path[2].ordinal=2
                now.pose.position[2]=0
            end
        end
        assert(not pcall(watch,receive,nil,4097))
        assert(fdk.cancel_timer(watch(receive,nil,4096)))
        counted_watch=watch(receive,function(reason) counted[#counted+1]=reason end,1)
        p[2].ordinal=2
    )lua");
    const auto page_calls=state.calls;
    pose_tick();pose_tick();
    require(state.calls==page_calls+2,"counted pose must use the same copied page for count and pose");
    state.nodes[136+4]=2;pose_tick();pose_tick();
    state.nodes[136+4]=1;pose_tick();
    state.bytes[140]='b';pose_tick();
    state.nodes[136+4]=2;pose_tick();
    state.nodes[136+4]=1;pose_tick();
    require(run("return table.concat(counted,',')")==
            "present,slot_count_changed,present,present>missing,slot_count_changed,missing",
            "copied slot count must interrupt both present and missing matches and reset the comparison");
    run("counted={}");
    state.bytes=first;
    state.mode=1;pose_tick();pose_tick();
    state.mode=3;pose_tick();
    state.bytes.clear();pose_tick();pose_tick();
    state.bytes=first;pose_tick();
    scene.label=nullptr;pose_tick();
    scene.label="fixture";pose_tick();
    state.nodes[136+4]=2;scene.drifting=true;pose_tick();
    state.nodes[136+4]=1;scene.drifting=false;pose_tick();
    state.nodes[136+4]=2;load.drifting=true;pose_tick();
    state.nodes[136+4]=1;load={};pose_tick();
    const auto empty_slot_tick=[&] {
        state.nodes[136+4]=0;state.indices.clear();state.count=0;state.bytes.clear();pose_tick();
        state.nodes[136+4]=1;state.indices.assign(4,0);state.indices[0]=2;state.count=1;state.bytes=first;
    };
    empty_slot_tick();pose_tick();
    require(run("return table.concat(counted,','),fdk.cancel_timer(counted_watch)")==
            "scene_unavailable,present,read_failed,present,scene_unavailable,present,scene_changed,present,scene_changed,present,"
            "slot_count_changed,present\ttrue",
            "missing or malformed pages, identity changes and load drift must discard mixed results");
    run(R"lua(
        local path={{class_name='S',ordinal=1},{class_name='S',ordinal=1}}
        counted={}
        counted_watch=fdk.observe_scene_actor_at_path(path,1,'.?AVFixture@fdk@@',nil,.02,function(now,previous,initial)
            assert(initial and previous==nil)
            counted[#counted+1]=now.state
        end,nil,1)
    )lua");
    pose_tick();empty_slot_tick();pose_tick();
    require(run("return table.concat(counted,','),fdk.cancel_timer(counted_watch)")=="present,present\ttrue",
            "a zero count must interrupt even without a gap callback");
    run(R"lua(
        local bind=fdk.bind_scene_actor_pose
        local kind='.?AVFixture@fdk@@'
        local path={{class_name='S',ordinal=1},{class_name='S',ordinal=1}}
        for _,bad in ipairs({false,0,-1,1.0,1.2,'1',{},4097}) do
            assert(not pcall(bind,path,1,kind,bad))
        end
        assert(not pcall(bind,path,1,kind))
        assert(not pcall(bind,path,1,kind,1,nil,1))
        assert(not pcall(bind,path,2,kind,1))
        assert(not pcall(bind,path,1,kind,1,false))
        assert(not pcall(bind,{},1,kind,1))
        local missing,reason=bind(path,1,kind,1,'other')
        assert(not missing and reason=='no_match')
        local changed,why=bind(path,1,kind,2)
        assert(not changed and why=='slot_count_changed')
        function bind_pose()
            return bind({{class_name='S',ordinal=1},{class_name='S',ordinal=1}},1,kind,1)
        end
        bound,baseline=bind(path,1,kind,1)
        assert(type(bound)=='function' and not pcall(bound,nil))
        path[2].ordinal=2
        baseline.first_name='other'
        baseline.path[1]={}
        baseline.position[2]=-100
        local a=assert(bound())
        assert(a.path[1].ordinal==1 and a.path[2].ordinal==1 and a.first_name==string.char(129,255))
        assert(a.position[2]==1.5 and 1/a.position[1]==-math.huge and #a.rotation_xyzw==4 and a.atomic==false)
        a.path[2].ordinal=3
        a.position[2]=17
        assert(bound().path[2].ordinal==1 and bound().position[2]==1.5)
    )lua");
    state.bytes[140]='b';
    require(run("return bound()")=="nil\tno_match","omitted name did not pin the first stored bytes");
    state.bytes=first;
    const auto inactive_calls=state.calls;
    require(run("return bound()")=="nil\tno_match" && state.calls==inactive_calls,"missed slot revived");
    run("bound=assert(bind_pose())");
    state.nodes[136+4]=2;
    require(run("return bound()")=="nil\tslot_count_changed","slot count changed within the same Scene");
    state.nodes[136+4]=1;
    require(run("return bound()")=="nil\tslot_count_changed","restored count revived an expired reader");
    run("bound=assert(bind_pose())");
    const auto same_path_calls=state.calls;
    load.sequence=1;load.succeeded=false;
    require(run("return bound()")=="nil\tscene_changed" && state.calls==same_path_calls,
            "same-path loader completion must stop the reader before resolving the old slot");
    run("bound=assert(bind_pose())");
    scene.label="other";
    require(run("return bound()")=="nil\tscene_changed" && state.calls==same_path_calls+1,
            "changed Scene reached slot lookup");
    scene.label=nullptr;
    require(run("return bind_pose()")=="nil\tscene_unavailable","missing Scene accepted a binding");
    scene.label="fixture";scene.drifting=true;
    require(run("return bind_pose()")=="nil\tscene_changed","drifting Scene produced a mixed binding");
    scene.drifting=false;load.drifting=true;
    require(run("return bind_pose()")=="nil\tscene_changed","load changed during pose binding");
    load={};load.fail_on_read=2;
    require(run("return bind_pose()")=="nil\tread_failed","late load-read failure ignored");
    load.sequence=-1;
    require(run("return bind_pose()")=="nil\tread_failed","malformed load snapshot accepted");
    load={};
    run("bound=assert(bind_pose())");
    state.bytes.clear();
    require(run("return bound()")=="nil\tread_failed","malformed page yielded a pose");
    state.bytes=first;
    require(run("return bound()")=="nil\tread_failed","failed native copy did not expire the binding");
    run("bound,original_pose=bind_pose()");
    std::memcpy(state.bytes.data()+216,&new_slot_y,4);
    require(run("return bound().position[2],original_pose.position[2]")=="2.5\t1.5","bound pose did not copy the current transform");
    require(run(R"lua(
        local current=slot_query:copy_properties({'position'})
        return current.state,current.atomic,current.values.position[2],saved_slot.values.position[2]
    )lua")=="unique\tfalse\t2.5\t1.5","a matching slot must be reread without changing the earlier copy");
    selected_health.mode=3;selected_health.scenes=state.scenes;selected_health.nodes=state.nodes;
    selected_health.fields=state.fields;selected_health.mask=state.mask;
    selected_health.indices=state.indices;selected_health.bytes=first;
    std::fill_n(selected_health.bytes.data()+4,128,'\0');
    constexpr std::string_view field_class=".?AVActor@chara@ed9@@";
    std::memcpy(selected_health.bytes.data()+4,field_class.data(),field_class.size());
    require(run(R"lua(
        local p={{class_name='S',ordinal=1},{class_name='S',ordinal=1}}
        selected_q=fdk.scene_actor_slot_query(p,1,'.?AVActor@chara@ed9@@',string.char(129,255))
        local schema=selected_q:property_schema()
        assert(#schema==8 and schema[7].name=='hp' and schema[8].name=='max_hp')
        assert(schema[7].type=='integer' and not schema[7].writable and not schema[7].conditional_write)
        local row=selected_q:copy_properties({'hp','max_hp','position'})
        assert(row.state=='unique' and row.values.hp==16777217 and row.values.max_hp==16777218)
        assert(1/row.values.position[1]==-math.huge)
        row.values.hp=2; row.values.position[2]=44
        assert(selected_q:copy_properties({'hp','position'}).values.position[2]==1.5)
        local wrong=fdk.scene_actor_slot_query(p,1,'.?AVActor@chara@ed9@@','')
        assert(#wrong:property_schema()==6 and wrong:copy_properties({'hp'}).state=='missing')
        health_samples={}
        health_watch=selected_q:observe_properties({'hp','max_hp'},.02,function(now,previous,initial)
            health_samples[#health_samples+1]={now.state,now.values and now.values.hp,initial}
        end)
        return true
    )lua")=="true","selected slot combined property copy and exact name");
    pose_tick();
    require(run("return #health_samples,table.unpack(health_samples[1],1,3)")=="1\tunique\t16777217\ttrue",
            "selected slot health observer baseline");
    selected_health.health_available=false;
    require(run("return #selected_q:property_schema(),pcall(selected_q.copy_properties,selected_q,{'hp'})")
            .starts_with("6\tfalse\t"),"selected health property loss");
    pose_tick();
    require(run("return #health_samples,table.unpack(health_samples[2],1,3)")=="2\tunavailable\tnil\tfalse",
            "selected slot observer must report unavailable values");
    selected_health.health_available=true;selected_health.hp[0]=16777216;
    pose_tick();
    require(run("return fdk.cancel_timer(health_watch),#health_samples,table.unpack(health_samples[3],1,3)")==
            "true\t3\tunique\t16777216\tfalse","selected slot health recovery and cancellation");

    constexpr std::string_view kyoto_class=".?AVActor@chara@tx2@@";
    std::memcpy(selected_health.bytes.data()+4,kyoto_class.data(),kyoto_class.size());
    require(run(R"lua(
        local path={{class_name='S',ordinal=1},{class_name='S',ordinal=1}}
        local actor=fdk.scene_actor_slot_query(path,1,'.?AVActor@chara@tx2@@',string.char(129,255))
        local schema=actor:property_schema()
        assert(#schema==8 and schema[7].name=='hp' and schema[8].name=='max_hp')
        assert(schema[7].type=='integer' and not schema[7].writable and not schema[7].conditional_write)
        local row=actor:copy_properties({'hp','max_hp','position'})
        assert(row.state=='unique' and row.values.hp==16777216 and row.values.max_hp==16777218)
        assert(1/row.values.position[1]==-math.huge and not pcall(actor.copy_properties,actor,{'ep'}))
        local wrong=fdk.scene_actor_slot_query(path,1,'.?AVActor@chara@tx2@@','')
        assert(wrong:copy_properties({'hp'}).state=='missing')
        return true
    )lua")=="true","Kyoto exact slot exposes read-only integer HP with the pose");
    std::memcpy(selected_health.bytes.data()+4,field_class.data(),field_class.size());

    selected_nordics=selected_health;
    std::fill_n(selected_nordics.bytes.data()+4,128,'\0');
    constexpr std::string_view player_class=".?AVCPlayerActor@ysX@@";
    std::memcpy(selected_nordics.bytes.data()+4,player_class.data(),player_class.size());
    const std::array<float,2> nordics_hp{156.75f,157.f};
    static_assert(sizeof(nordics_hp)==sizeof(selected_nordics.hp));
    std::memcpy(selected_nordics.hp.data(),nordics_hp.data(),sizeof(nordics_hp));
    require(run(R"lua(
        local path={{class_name='S',ordinal=1},{class_name='S',ordinal=1}}
        nordics_q=fdk.scene_actor_slot_query(path,1,'.?AVCPlayerActor@ysX@@',string.char(129,255))
        local schema=nordics_q:property_schema()
        assert(#schema==8 and schema[7].name=='hp' and schema[8].name=='max_hp')
        assert(schema[7].type=='number' and not schema[7].conditional_write)
        local row=nordics_q:copy_properties({'hp','max_hp','position'})
        assert(row.state=='unique' and row.values.hp==156.75 and row.values.max_hp==157.0)
        assert(math.type(row.values.max_hp)=='float' and 1/row.values.position[1]==-math.huge)
        assert(not pcall(nordics_q.copy_properties,nordics_q,{'ep'}))
        nordics_samples={}
        nordics_watch=nordics_q:observe_properties({'hp'},.02,function(now,previous,initial)
            nordics_samples[#nordics_samples+1]={now.state,now.values and now.values.hp,initial}
        end)
        return true
    )lua")=="true","Nordics exact slot float property schema and combined copy");
    pose_tick();
    require(run("return #nordics_samples,table.unpack(nordics_samples[1],1,3)")=="1\tunique\t156.75\ttrue",
            "Nordics selected slot observer baseline");
    selected_nordics.health_available=false;
    pose_tick();
    require(run("return fdk.cancel_timer(nordics_watch),#nordics_samples,table.unpack(nordics_samples[2],1,3)")==
            "true\t2\tunavailable\tnil\tfalse","Nordics slot observer clears health when selection moves");
    selected_nordics.health_available=true;
    selected_nordics.hp[0]=0x7f800000;
    require(run("return pcall(nordics_q.copy_properties,nordics_q,{'hp'})").starts_with("false\t"),
            "Nordics slot rejects nonfinite float health bytes");

    selected_resources=selected_health;
    selected_resources.resource_page=true;
    require(run(R"lua(
        local declared=selected_q:property_schema()
        assert(#declared==12 and declared[9].name=='ep' and declared[12].name=='max_cp')
        assert(declared[9].type=='integer' and not declared[9].writable)
        local copy=selected_q:copy_properties({'hp','max_hp','ep','max_ep','cp','max_cp','position'})
        local v=copy.values
        assert(copy.state=='unique' and v.hp==16777217 and v.max_hp==16777218 and
               v.ep==310 and v.max_ep==320 and v.cp==66 and v.max_cp==180 and 1/v.position[1]==-math.huge)
        v.cp=99
        local next=selected_q:copy_properties({'hp','cp'}).values
        assert(next.hp==16777217 and next.cp==66)
        resource_changes={}
        resource_timer=selected_q:observe_properties({'cp'},.02,function(now)
            resource_changes[#resource_changes+1]=now.values.cp
        end)
        return true
    )lua")=="true","selected resource properties, exact integers and copied values");
    pose_tick();
    selected_resources.resources[4]=65;
    pose_tick();
    require(run("return fdk.cancel_timer(resource_timer),table.unpack(resource_changes)")=="true\t66\t65",
            "resource property observation and cancellation");
    selected_resources.resources[4]=181;
    require(run("return #selected_q:property_schema(),selected_q:copy_properties({'hp'}).values.hp")==
            "8\t16777216","independent health read and schema survive a bad resource pair");
    require(run("return pcall(selected_q.copy_properties,selected_q,{'cp'})").starts_with("false\t"),
            "invalid selected resource pair is unavailable");
    selected_resources.health_available=false;
    require(run("return pcall(selected_q.copy_properties,selected_q,{'ep'})").starts_with("false\t"),
            "unrelated slot cannot disclose selected resource properties");
    selected_resources.health_available=true;
    selected_resources.resources[4]=66;
    // Two child Scenes hold one Actor each. Change only the root's count
    // while reusing the same selected-slot query across the edit boundary.
    const auto resource_nodes=selected_resources.nodes;
    auto set_resource_root_count=[&](std::uint32_t count) {
        std::memcpy(selected_resources.nodes.data()+4,&count,sizeof(count));
    };
    set_resource_root_count(4094);
    require(run(R"lua(
        local kind,stored='.?AVActor@chara@ed9@@',string.char(129,255)
        local path={{class_name='S',ordinal=1},{class_name='S',ordinal=1}}
        local old_kind,old_slot=fdk.binding_kind,fdk.controlled_character_slot
        local old_edit=fdk.set_scene_actor_resource_if_current
        fdk.binding_kind=function(name)
            if name=='engine.set_scene_actor_resource_if_current' or name=='engine.set_scene_actor_position_if_current' then
                return 'typed'
            end
            return old_kind(name)
        end
        fdk.controlled_character_slot=function()
            return {path=path,direct_slot=1,class_name=kind,first_name=stored}
        end
        fdk.set_scene_actor_resource_if_current=function(locator,name,expected,replacement)
            assert(locator.direct_slot==1 and locator.class_name==kind and locator.first_name==stored and
                   locator.path[1].ordinal==1 and name=='cp' and expected==66 and replacement==65)
            return {state='applied'}
        end
        local q=fdk.scene_actor_slot_query(path,1,kind,stored)
        function resource_schema_probe()
            local cp=q:property_schema()[11]
            assert(cp.name=='cp' and not cp.writable)
            return cp.conditional_write,q:copy_properties({'cp'}).values.cp
        end
        local scope={}
        for _,field in ipairs(q:property_schema()) do scope[field.name]=field.conditional_write end
        assert(scope.cp and scope.position and not scope.hp and not scope.ep)
        local wrong=fdk.scene_actor_slot_query(path,1,kind,'wrong')
        for _,field in ipairs(wrong:property_schema()) do assert(not field.conditional_write) end
        local unnamed=fdk.scene_actor_slot_query(path,1,kind)
        assert(unnamed.set_property_if_current==nil)
        path[1].ordinal=3
        assert(q:set_property_if_current('cp',66,65).state=='applied')
        fdk.binding_kind,fdk.controlled_character_slot,fdk.set_scene_actor_resource_if_current=old_kind,old_slot,old_edit
        return true
    )lua")=="true","copied query edits require a named selected slot and own the original locator");
    require(run("return resource_schema_probe()")=="true\t66","CP editable at 4096 tree references");
    set_resource_root_count(4095);
    require(run("return resource_schema_probe()")=="false\t66","CP remains readable but not editable at 4097 references");
    selected_resources.nodes=resource_nodes;
    require(run("local editable=resource_schema_probe();resource_schema_probe=nil;return editable")=="true",
            "CP edit availability is recomputed after returning to a smaller tree");
    state.mode=1;
    require(run("local r=slot_query:copy_properties({'position'});return r.state,r.count,r.values")==
            "absent\t0\tnil","slot query absent root");
    state.mode=3;state.count=2;state.bytes=first+second;state.indices.resize(8);state.indices[4]=3;
    run("query=fdk.scene_actor_query(2,'s','.?AVFixture@fdk@@','S'); "
        "fields={'class','position','rotation_xyzw','update_flags','scene_class','scene_index'}");
    const auto before_query = state.calls;
    require(run("local s=query:property_schema();s[2].writable=true;local fresh=query:property_schema();"
                "return #s,s[2].type,fresh[2].writable,fresh[2].conditional_write") ==
            "6\tvector3\tfalse\tfalse", "query schema ownership or writability");
    require(run("return pcall(query.copy_properties,query,{'address'})").starts_with("false\t") &&
            run("return pcall(query.copy_properties,query,{'class','class'})").starts_with("false\t") &&
            run("return pcall(query.copy_properties,query,{[2]='position'})").starts_with("false\t") &&
            state.calls == before_query, "invalid property query reached native");
    require(run("local r=query:copy_properties(fields);return r.state,r.count,r.values") ==
            "ambiguous\t2\tnil", "duplicate query supplied values");
    state.locators=true;state.slots={1,1};
    require(run(R"lua(
        local r=query:matching_slots()
        local a,b=table.unpack(r.slots)
        assert(a.direct_slot==1 and b.direct_slot==1)
        assert(a.class_name==b.class_name and a.path[2].ordinal==1 and b.path[2].ordinal==2)
        assert(a.first_name==string.char(129,255) and b.first_name==string.char(98,255))
        a.path[2].ordinal=9
        return r.state,r.count,query:matching_slots().slots[1].path[2].ordinal
    )lua")=="ambiguous\t2\t1","matched locators contain owned paths and their exact stored name");
    require(run(R"lua(
        local center={0,0,0}
        local first=fdk.scene_actor_region(center,9,1)
        assert(first.count==2 and #first.actors==1 and first.actors[1].distance_squared==2.25)
        local path={{class_name='S',ordinal=1},{class_name='S',ordinal=2}}
        local scoped=fdk.scene_actor_region(center,9,2,'.?AVFixture@fdk@@',path)
        assert(scoped.count==1 and scoped.scene_index==3 and scoped.actors[1].distance_squared==81)
        assert(scoped.actors[1].first_name==string.char(98,255) and scoped.actors[1].direct_slot==1)
        assert(fdk.scene_actor_region(center,8.99,2,'.?AVFixture@fdk@@',path).count==0)
        path[2].ordinal=3
        assert(fdk.scene_actor_region(center,9,2,nil,path).count==0)
        for _,bad in ipairs({{0,0},{0,0,0,x=1},{0,0,math.huge},{0,0,0/0},{0,0,1e99}}) do
            assert(not pcall(fdk.scene_actor_region,bad,9,2))
        end
        assert(not pcall(fdk.scene_actor_region,center,-1,2))
        assert(not pcall(fdk.scene_actor_region,center,1,65))
        assert(not pcall(fdk.scene_actor_region,center,1,2,nil,nil,true))
        return first.actors[1].position[2],scoped.actors[1].class_name
    )lua")=="1.5\t.?AVFixture@fdk@@","Actor region radius boundary, scope, limit and input bounds");
    const float tied_position=1.5f;
    std::memcpy(state.bytes.data()+240+216,&tied_position,4);
    require(run("local p=fdk.scene_actor_region({0,0,0},2,2,'.?AVActor@fdk@@',nil,true);"
                "return p.count,p.actors[1].path[2].ordinal,p.actors[2].path[2].ordinal")==
            "2\t1\t2","Actor region ties preserve traversal order and derived inclusion");
    state.bytes=first+second;
    state.slots[1]=2;
    require(run("return pcall(query.matching_slots,query)").starts_with("false\t"),"slot beyond containing Scene accepted");
    state.slots[1]=1;state.indices[4]=2;state.nodes[136+4]=2;
    require(run("return pcall(query.matching_slots,query)").starts_with("false\t"),"duplicate locator slot accepted");
    state.nodes[136+4]=1;state.indices[4]=3;state.locators=false;
    require(run(R"lua(
        local r=query:containing_scenes()
        assert(r.state=='ambiguous' and r.count==2 and #r.scenes==2)
        for i,scene in ipairs(r.scenes) do
            assert(scene.count==1 and scene.index==1+i and #scene.path==2)
            assert(scene.path[1].class_name=='S' and scene.path[1].ordinal==1)
            assert(scene.path[2].class_name=='S' and scene.path[2].ordinal==i)
        end
        local path=r.scenes[2].path
        scoped=fdk.scene_actor_query(2,'s','.?AVFixture@fdk@@',path)
        path[2].ordinal=1
        local sample=scoped:copy_properties({'scene_index'})
        local single=scoped:containing_scenes()
        for _,bad in ipairs({{},{[2]=path[1]},{{class_name='S',ordinal=2}},
            {{class_name='S',ordinal=1},{class_name='S',ordinal=0}}}) do
            assert(not pcall(fdk.scene_actor_query,2,'s',nil,bad))
        end
        return sample.state,sample.values.scene_index,single.scenes[1].path[2].ordinal
    )lua")=="unique\t3\t2","copy and reselect same-class sibling path");
    state.nodes[2*136+8]='T';
    require(run("local r=scoped:containing_scenes();return r.state,#r.scenes,scoped:copy_properties({'class'}).values")==
            "missing\t0\tnil","stale Scene ordinal unexpectedly resolved");
    require(run("local r=query:copy_properties(fields);local v=r.values;v.position[1]=27;return r.state,r.count,"
                "v.class,v.position[2],v.rotation_xyzw[1],v.update_flags,v.scene_class,v.scene_index,r.atomic") ==
            "unique\t1\t.?AVFixture@fdk@@\t1.5\t2.0\t4294967295\tS\t2\tfalse", "selected Scene properties");
    require(run("local v=query:copy_properties({'position'}).values;return 1/v.position[1],v.class") ==
            "-inf\tnil", "query retained edited values or included unrequested fields");
    state.nodes[136+8]='T';
    require(run("local r=query:copy_properties(fields);return r.state,r.count,r.values") ==
            "missing\t0\tnil", "query did not reselect changed Scenes");
    state.mode=1;
    require(run("local r=query:copy_properties(fields);return r.state,r.count,r.values") ==
            "absent\t0\tnil", "missing root confused with missing Actor");
    state.mode=3;state.nodes[136+8]='S';
    run(R"(
        events={}; interruptions=0; keys={'position','rotation_xyzw','update_flags'}
        query_token=query:observe_properties(keys,.02,function(current,previous,initial)
            local v=current.values
            events[#events+1]={state=current.state,scope=current.scene_value,initial=initial,
                old=previous and previous.state,old_y=previous and previous.values and previous.values.position[2]}
            if v then
                assert(v.class==nil and v.update_flags==4294967295 and #v.rotation_xyzw==4)
                v.position[2],v.rotation_xyzw[1]=77,81
            end
        end,function() interruptions=interruptions+1 end)
        keys[1]='unknown'
    )");
    const auto query_tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"property query observer tick");};
    query_tick();query_tick();
    require(run("return #events,events[1].state,events[1].initial,events[1].scope")==
            "1\tunique\ttrue\tfixture","equal samples repeated or first observation lost");
    const float moved_y=8.5f;
    std::memcpy(state.bytes.data()+216,&moved_y,4);
    query_tick();
    require(run("return #events,events[2].old_y,events[2].initial")=="2\t1.5\tfalse",
            "callback mutation escaped the observer");
    state.nodes[2*136+8]='S';query_tick();
    require(run("return events[3].state,events[3].old_y")=="ambiguous\t8.5","selection ambiguity not observed");
    scene.label="new-map";query_tick();
    require(run("return events[4].state,events[4].old,events[4].initial,events[4].scope")==
            "ambiguous\tnil\ttrue\tnew-map","map transition reused old property values");
    scene.drifting=true;query_tick();query_tick();
    require(run("return #events,interruptions")=="4\t1","mixed map sample reached callback");
    scene.drifting=false;scene.label="fixture";state.bytes=first+second;query_tick();
    require(run("return #events,events[5].initial,events[5].old,fdk.cancel_timer(query_token)")==
            "5\ttrue\tnil\ttrue","interrupted observer did not establish a fresh baseline");
    query_tick();
    require(run("return #events, fdk.cancel_timer(query_token)")=="5\tfalse","cancelled query observer fired");

    require(run("local r=fdk.nearby_scene_actors(1,string.char(129,255),3); return r.state,r.total,#r.neighbors,"
                "r.anchor.scene_index,r.scene.parent_index")=="unique\t0\t0\t2\t1","exclude sibling Scene");
    require(run("local r=fdk.nearby_scene_actors(2,'s',3);return r.state,r.anchor_count,r.neighbors")==
            "ambiguous\t2\tnil","ambiguous anchor refusal");
    require(run("local r=fdk.nearby_scene_actors(1,'absent',3);return r.state,r.anchor_count,r.anchor")==
            "missing\t0\tnil","missing nearby anchor");
    run("a,b=string.char(129,255),string.char(98,255)");
    require(run("local r=fdk.scene_actor_pair_distance(1,a,b);return r.state,r.first_count,r.second_count,r.delta")==
            "different_scenes\t1\t1\tnil","pair across sibling Scenes");
    require(run("return pcall(fdk.scene_actor_pair_distance,1,a,'other')").starts_with("false\t"),
            "unexpected native pair row accepted");
    state.nodes[2*136+4]=2;state.indices[0]=3;
    require(run("local r=fdk.scene_actor_pair_distance(1,b,a);return r.state,r.scene_index,r.delta[2],r.distance_squared,r.distance")==
            "unique\t3\t-7.5\t56.25\t7.5","reversed same-Scene pair distance");
    state.count=1;state.bytes=first;state.indices.resize(4);
    require(run("local r=fdk.scene_actor_pair_distance(1,b,a);return r.state,r.first_count,r.second_count,r.distance")==
            "missing\t0\t1\tnil","missing first actor");
    state.nodes[2*136+4]=4;
    state.indices.assign(16,0);
    for(unsigned i=0;i<4;++i)state.indices[4*i]=3;
    auto closer_actor=second;
    const float near_y=2.5f;
    std::memcpy(closer_actor.data()+216,&near_y,sizeof(near_y));
    state.count=4;state.bytes=first+second+closer_actor+closer_actor;
    require(run("local r=fdk.scene_actor_pair_distance(1,a,b);return r.state,r.first_count,r.second_count,r.distance")==
            "ambiguous\t1\t3\tnil","ambiguous second actor");
    require(run("local r=fdk.nearby_scene_actors(1,string.char(129,255),2,'.?AVFixture@fdk@@');"
                "return r.total,#r.neighbors,r.neighbors[1].index,r.neighbors[2].index,"
                "r.neighbors[2].distance_squared")=="3\t2\t3\t4\t1.0","nearest order, tie and limit");
    require(run("local r=fdk.nearby_scene_actors(1,string.char(129,255),1,'Other');return r.state,r.total")==
            "unique\t0","neighbor class independent of anchor");
    const auto nearby_calls=state.calls;
    require(run("return pcall(fdk.scene_actor_pair_distance,1,a,a)").starts_with("false\t") && state.calls==nearby_calls,
            "duplicate stored name reached native");
    require(run("return pcall(fdk.nearby_scene_actors,1,'x',65)").starts_with("false\t") && state.calls==nearby_calls,
            "oversized nearby query rejected before collection");
    state.nodes[2*136+4]=1;state.count=2;state.bytes=first+second;
    state.indices.assign(8,0);state.indices[0]=2;
    state.indices[4]=2;
    require(run("return pcall(fdk.scene_actor_tree_details_snapshot)").starts_with("false\t"),"per-Scene match bound");
    state.mode=0;state.scenes=1;
    state.count=1;state.bytes=first;
    require(run("local s=fdk.scene_actor_position_snapshot(string.char(129,255));"
                "return s.state,s.count,s.position[2],s.actor_class,s.rotation_xyzw")==
            "unique\t1\t1.5\t.?AVFixture@fdk@@\tnil","copied-profile exact position");
    state.count=2;state.bytes=first+second;
    const auto details_calls=state.calls;
    require(run("return pcall(fdk.scene_actor_details_snapshot,nil)").starts_with("false\t") && state.calls==details_calls,
            "details invalid arguments reached native");
    require(run("return fdk.scene_actor_details_snapshot('.?AVFixture@fdk@@').actor_count")=="2","details class argument routed");
    require(run("return pcall(fdk.scene_actor_details_snapshot,'wrong')").starts_with("false\t"),"details foreign returned class refused");
    const auto filter_calls=state.calls;
    require(run("return pcall(fdk.scene_actor_details_snapshot,string.char(0))").starts_with("false\t") &&
            run("return pcall(fdk.scene_actor_details_snapshot,string.rep('x',128))").starts_with("false\t") &&
            state.calls==filter_calls,"details invalid class argument reached native");
    require(run("return fdk.scene_actor_details_snapshot(nil,2,'s').actor_count")=="2" &&
            run("return fdk.scene_actor_details_snapshot('.?AVFixture@fdk@@',2,'s').actor_count")=="2",
            "details copied slot matched both rows");
    require(run("return fdk.scene_actor_details_snapshot('.?AVActor@fdk@@',true).actor_count")=="2" &&
            run("return fdk.scene_actor_details_snapshot('.?AVActor@fdk@@',2,'s',true).actor_count")=="2",
            "details derived records must preserve counted stored-name checks");
    require(run("return pcall(fdk.scene_actor_details_snapshot,'unrelated',true)").starts_with("false\t") &&
            run("return pcall(fdk.scene_actor_details_snapshot,'.?AVActor@fdk@@',false)").starts_with("false\t") &&
            run("return pcall(fdk.scene_actor_details_snapshot,nil,2,'s',true)").starts_with("false\t"),
            "details reject unrelated base, disabled inheritance and missing class");
    require(run("return pcall(fdk.scene_actor_details_snapshot,nil,1,string.char(129,255))").starts_with("false\t"),
            "details wrong returned raw name refused");
    state.count=1;state.bytes=first;
    require(run("return fdk.scene_actor_details_snapshot(nil,1,string.char(129,255)).actors[1].strings[1].hex")=="81ff",
            "details counted name accepts non-UTF8 bytes");
    state.fields=1;
    require(run("return pcall(fdk.scene_actor_details_snapshot,nil,2,'s')").starts_with("false\t"),
            "details unavailable slot refused");
    const auto name_calls=state.calls;
    require(run("return pcall(fdk.scene_actor_details_snapshot,nil,1.0,'s')").starts_with("false\t") &&
            run("return pcall(fdk.scene_actor_details_snapshot,nil,1,string.char(0))").starts_with("false\t") &&
            run("return pcall(fdk.scene_actor_details_snapshot,nil,1,string.rep('b',32))").starts_with("false\t") &&
            state.calls==name_calls,"details invalid name selection reached native");
    state.count=2;state.fields=2;state.bytes=first+second;
    state.bytes.pop_back();
    require(run("return pcall(fdk.scene_actor_details_snapshot)").starts_with("false\t"),"details short row");
    state.bytes=first+second;
    const auto infinity=std::numeric_limits<float>::infinity();
    std::memcpy(state.bytes.data()+240+212,&infinity,sizeof(infinity));
    require(run("return pcall(fdk.scene_actor_details_snapshot)").starts_with("false\t"),"details nonfinite second row");
    state.mode=1;
    require(run("return fdk.scene_actor_details_snapshot()")=="nil","details absence");
    state.mode=0;state.count=0;state.bytes.clear();
    require(run("local s=fdk.scene_actor_details_snapshot();return #s.actors,#s.string_hashes")=="0\t2","details empty copy");
    require(run("return fdk.scene_actor_details_snapshot('missing').actor_count")=="0","details filtered empty copy");
    for(unsigned i=0;i<4096;++i)state.bytes+=first;
    state.count=4096;
    require(state.bytes.size()==983040 && run("return #fdk.scene_actor_details_snapshot().actors")=="4096","details maximum typed copy");

    state.count=1;state.bytes=first;
    require(run("name=string.char(129,255);class='.?AVFixture@fdk@@';"
                "local r=fdk.scene_actor_transform_snapshot(1,name,class);return r.state,r.count,r.actor_class,"
                "1/r.translation[1],r.rotation_xyzw[1],r.atomic,r.pose")==
            "unique\t1\t.?AVFixture@fdk@@\t-inf\t2.0\tfalse\tnil","unique named transform preserves owned float32 values");
    run("events={};token=fdk.observe_scene_actor_transform(1,name,.01,function(current,previous,initial) "
        "events[#events+1]={current and current.state or 'absent',previous and previous.state or 'absent',"
        "current and current.translation and 1/current.translation[1],"
        "previous and previous.translation and 1/previous.translation[1],initial,current and current.scene_value};"
        "if current and current.translation then current.translation[1]=77 end end,class)");
    auto tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"named transform observer tick");};
    scene.drifting=true;tick();scene.drifting=false;
    require(run("return #events")=="0","Scene drift emitted a transform sample");
    tick();tick();
    require(run("return #events,events[1][1],events[1][3],events[1][5],events[1][6]")==
            "1\tunique\t-inf\ttrue\tfixture","initial transform or stable duplicate differs");
    const float positive_zero=0.f;
    std::memcpy(state.bytes.data()+212,&positive_zero,sizeof(positive_zero));
    tick();
    require(run("return #events,events[2][3],events[2][4],events[2][5]")=="2\tinf\t-inf\tfalse",
            "transform watcher missed stored bits or retained a mutable callback array");
    state.count=2;state.bytes=first+first;tick();
    require(run("local r=fdk.scene_actor_transform_snapshot(1,name);return r.state,r.count,r.translation,r.actor_class")==
            "ambiguous\t2\tnil\tnil","ambiguous transform invents a unique row");
    state.count=0;state.bytes.clear();tick();
    state.mode=1;tick();
    require(run("return #events,events[3][1],events[4][1],events[4][2],events[5][1],events[5][2]")==
            "5\tambiguous\tmissing\tambiguous\tabsent\tmissing","transform selection transitions differ");
    state.mode=0;state.count=1;state.bytes=first;tick();
    load.sequence=1;tick();tick();
    load.drifting=true;tick();tick();load.drifting=false;tick();
    require(run("return #events,events[7][5],events[7][4],events[8][5],events[8][4]")==
            "8\ttrue\tnil\ttrue\tnil","named transform reused a baseline across loads");
    scene.drifting=true;tick();tick();scene.drifting=false;tick();tick();
    require(run("return #events,events[9][5],events[9][4]")=="9\ttrue\tnil",
            "named transform kept a stale baseline after Scene drift without a handler");
    state.mode=1;tick();tick();++load.sequence;tick();tick();
    require(run("return #events,events[10][5],events[11][1],events[11][2],events[11][5]")==
            "11\tfalse\tabsent\tabsent\ttrue","unchanged absent transform missed a new load");
    load={};state.mode=0;
    require(run("return fdk.cancel_timer(token),fdk.cancel_timer(token)")=="true\tfalse","transform timer cancellation");
    run(R"lua(
        recovered={}
        token=fdk.observe_scene_actor_transform(1,name,.01,function(v,old,initial)
            assert(v.state=='unique' and not old and initial)
            recovered[#recovered+1]=v.state
        end,class,function(reason) recovered[#recovered+1]=reason end)
        assert(not pcall(fdk.observe_scene_actor_transform,1,name,.01,print,class,false))
    )lua");
    tick();state.bytes.clear();tick();tick();state.bytes=first;tick();tick();
    require(run("return table.concat(recovered,','),fdk.cancel_timer(token)")=="unique,read_failed,unique\ttrue",
            "transform did not resume after an unreadable copy");
    const auto cancelled=state.calls;
    tick();
    require(run("return pcall(fdk.scene_actor_transform_snapshot,0,name,class)").starts_with("false\t") &&
            state.calls==cancelled,"cancelled or malformed transform read the engine");

    state.mode=0;state.count=1;state.bytes=first;
    const std::uint32_t smallest_subnormal=1;
    std::memcpy(state.bytes.data()+216,&smallest_subnormal,sizeof(smallest_subnormal));
#if defined(_WIN32)
    const auto saved_mode=_mm_getcsr();
    _mm_setcsr(saved_mode|0x8040u);
#endif
    const auto precise=run("local r=fdk.scene_actor_transform_snapshot(1,name,class);"
                           "return string.format('%x',string.unpack('<I8',string.pack('<d',r.translation[2]))),"
                           "1/r.translation[1]");
    const auto detail_bits=run("local r=fdk.scene_actor_details_snapshot().actors[1];"
                               "return string.format('%x',string.unpack('<I8',string.pack('<d',r.translation[2])))");
#if defined(_WIN32)
    const auto active_mode=_mm_getcsr();
    _mm_setcsr(saved_mode);
    require((active_mode&~0x3fu)==((saved_mode|0x8040u)&~0x3fu),"transform changed FP control mode");
#endif
    require(precise=="36a0000000000000\t-inf","transform lost subnormal bits or signed zero under DAZ/FTZ");
    require(detail_bits=="36a0000000000000","Actor details lost the smallest positive subnormal");

    require(run("p=fdk.controlled_character_snapshot();return p.stored_name,p.stored_name_hash,p.scene_count,"
                "1/p.translation[1],p.rotation_xyzw[1],p.atomic") == "ADOL\t4026531840\t1\t-inf\t2.0\tfalse",
            "controlled character copied fields");
    require(run("p.translation[1]=77;local r=fdk.controlled_character_snapshot();return 1/r.translation[1]")=="-inf",
            "controlled character must own value arrays");
    state.mode=4;
    require(run("local r=fdk.controlled_character_snapshot();return r.stored_name_hash,r.scene_count,1/r.translation[1]")==
            "nil\t1\t-inf","controlled character preserves the absent stored hash");
    require(run("local p=fdk.controlled_character_scene_snapshot(); local path=p.scene_path;"
                "return p.scene_index,#path,path[1].class_name,path[2].index,path[2].parent_index,path[2].actor_count")==
            "3\t2\tRoot\t3\t1\t1","selected character path through identical-class siblings");
    require(run(R"lua(
        local slot=fdk.controlled_character_slot()
        assert(slot.class_name=='.?AVFixture@fdk@@' and slot.first_name==string.char(129,255))
        assert(not slot.atomic and slot.path[1].class_name=='Root' and slot.path[1].ordinal==1)
        slot.path[2].ordinal=99
        local copy=fdk.controlled_character_slot()
        return copy.direct_slot,copy.path[2].class_name,copy.path[2].ordinal
    )lua")=="4\tChild\t2","controlled slot owns the exact sibling locator and name bytes");
    const auto before_invalid_slot=state.calls;
    require(run("return pcall(fdk.controlled_character_slot,nil)").starts_with("false\t") &&
            state.calls==before_invalid_slot,"invalid controlled slot arguments reached native");
    require(run("local p=fdk.nearby_player_actors('Actor',1);local n=p.neighbors[1];"
                "return p.total,#p.neighbors,p.scene_index,n.scene_slot,n.distance_squared,n.stored_name")==
            "2\t1\t3\t2\t4.0\tX","selected player neighborhood cap and owned names");
    state.bytes=first;
    require(run("local p=fdk.player_waypoint('Actor','X');return p.state,p.count,p.scene_index,p.target_slot,"
                "p.delta[2],p.distance,p.atomic")=="unique\t1\t3\t2\t-1.5\t1.5\tfalse","waypoint coordinates");
    require(run("local p=fdk.player_waypoint('Actor','duplicate');return p.state,p.count,p.target_position,p.distance")==
            "ambiguous\t2\tnil\tnil","ambiguous waypoint returned a direction");
    require(run("local p=fdk.player_waypoint('Actor','missing');return p.state,p.count,p.delta")==
            "missing\t0\tnil","missing waypoint returned a direction");
    require(run("return pcall(fdk.player_waypoint,'Actor','unexpected')").starts_with("false\t"),
            "waypoint accepted a different returned name");
    const auto before_waypoint=state.calls;
    require(run("return pcall(fdk.player_waypoint,'Actor',string.rep('x',32))").starts_with("false\t") &&
            state.calls==before_waypoint,"oversized waypoint name reached the adapter");
    for(int bad:{7,8}) {
        state.mode=bad;
        require(run("return pcall(fdk.nearby_player_actors,'Actor',2)").starts_with("false\t"),
                "invalid nearby count or duplicate slot");
    }
    require(run("return pcall(fdk.nearby_player_actors,'Actor',65)").starts_with("false\t"),"invalid nearby limit");
    for(int bad:{5,6}) {
        state.mode=bad;
        require(run("return pcall(fdk.controlled_character_scene_snapshot)").starts_with("false\t"),
                "invalid selected Scene index or empty containing Scene");
        require(run("return pcall(fdk.controlled_character_slot)").starts_with("false\t"),
                "controlled slot accepted an invalid Scene index or direct slot");
    }
    state.mode=1;
    require(run("return fdk.controlled_character_snapshot()") == "nil","checked absence of controlled character");
    require(run("return fdk.controlled_character_slot()") == "nil","selected character slot absence");
    require(run("return fdk.player_waypoint('Actor','X')") == "nil","waypoint with absent player");
    for(int bad:{2,3}) {
        state.mode=bad;
        require(run("return pcall(fdk.controlled_character_snapshot)").starts_with("false\t"),"invalid controlled character data");
    }
    const auto before_invalid=state.calls;
    require(run("return pcall(fdk.controlled_character_snapshot,nil)").starts_with("false\t") && state.calls==before_invalid,
            "controlled character malformed request reached native");
    require(run("return pcall(fdk.observe_controlled_character,.01,print,true)").starts_with("false\t") &&
            state.calls==before_invalid,"unexpected pose observer option");
    run("poses={};pt=fdk.observe_controlled_character(.01,function(a,b,initial) "
        "poses[#poses+1]={a and 1/a.translation[1],b and 1/b.translation[1],a and a.stored_name_hash,"
        "b and b.stored_name_hash,a and a.scene_value,initial};if a then a.translation[1]=100 end end)");
    tick(); // The preceding malformed pose must leave the observer available.
    state.mode=4;scene.drifting=true;tick();scene.drifting=false;
    std::memcpy(state.bytes.data()+212,&infinity,sizeof(infinity));
    tick();
    require(run("return #poses")=="0","pose observer published malformed data or a drifting Scene");
    state.bytes=first;tick();tick();
    require(run("return #poses,poses[1][1],poses[1][3],poses[1][5],poses[1][6]")==
            "1\t-inf\tnil\tfixture\ttrue","pose initial delivery, optional hash or stable duplicate differs");
    std::memcpy(state.bytes.data()+212,&positive_zero,sizeof(positive_zero));
    tick();
    require(run("return #poses,poses[2][1],poses[2][2],poses[2][6]")=="2\tinf\t-inf\tfalse",
            "pose observer missed signed zero or retained mutable arrays");
    state.mode=0;tick();state.mode=1;tick();tick();
    require(run("return #poses,poses[3][3],poses[3][4],poses[4][1],poses[4][2]")==
            "4\t4026531840\tnil\tnil\tinf","pose hash change or verified absence differs");
    require(run("return fdk.cancel_timer(pt),fdk.cancel_timer(pt)")=="true\tfalse","pose observer cancellation");
    const auto stopped_pose=state.calls;
    tick();
    require(stopped_pose==state.calls,"cancelled pose observer read the engine");
    require(run("local r=fdk.controlled_character_health_snapshot();"
                "return r.stored_name,r.stored_name_hash,r.scene_count,r.current_hp,r.atomic,r.translation") ==
                "ADOL\t4026531840\t1\t157.0\tfalse\tnil","copied controlled character health values");
    require(run("local a=fdk.controlled_character_health_snapshot(true);"
                "local b=fdk.controlled_character_health_snapshot(false);"
                "return a.current_hp,a.maximum_hp,b.maximum_hp") == "157.0\t157.0\tnil","explicit maximum-health copy");
    health.maximum=0x7f800000LL;
    require(run("return pcall(fdk.controlled_character_health_snapshot,true)").starts_with("false\t") &&
            run("return fdk.controlled_character_health_snapshot().current_hp")=="157.0",
            "malformed maximum must leave the current-health path usable");
    health.bits=0x80000000LL;
    require(run("return 1/fdk.controlled_character_health_snapshot().current_hp") == "-inf","health signed zero");
    health.bits=1;
    require(run("local hp=fdk.controlled_character_health_snapshot().current_hp;"
                "return string.format('%x',string.unpack('<I8',string.pack('<d',hp)))") == "36a0000000000000",
            "health subnormal precision");
    for(auto invalid:{-1LL,0x100000000LL,0x7f800000LL,0xbf800000LL}) {
        health.bits=invalid;
        require(run("return pcall(fdk.controlled_character_health_snapshot)").starts_with("false\t"),"invalid current health data");
    }
    health.absent=true;
    require(run("return fdk.controlled_character_health_snapshot()") == "nil","checked absence of controlled character health");
    const auto health_calls=health.calls;
    require(run("return pcall(fdk.controlled_character_health_snapshot,1)").starts_with("false\t") && health.calls==health_calls,
            "controlled character health malformed request reached native");

    health.absent=false;health.bits=0x431d0000;health.maximum=0x431d0000;
    require(run("return pcall(fdk.observe_controlled_character_health,.01,function()end,'maximum')").starts_with("false\t"),
            "invalid maximum selection was accepted by health observer");
    run("health_events={};health_token=fdk.observe_controlled_character_health(.01,function(a,b,initial) "
        "health_events[#health_events+1]={a and a.stored_name or 'absent',a and a.current_hp,a and a.maximum_hp,"
        "b and b.current_hp,b and b.maximum_hp,a and a.scene_value,initial,a and 1/a.current_hp};"
        "if a then a.current_hp=-100; a.maximum_hp=-200; a.stored_name='other' end end,true)");
    scene.drifting=true;tick();scene.drifting=false;
    health.refuse=true;tick();health.refuse=false;
    require(run("return #health_events") == "0","health observer published a refused or drifting sample");
    tick();tick();
    require(run("local a=health_events[1];return #health_events,a[1],a[2],a[3],a[6],a[7]") ==
            "1\tADOL\t157.0\t157.0\tfixture\ttrue","initial copied health or stable duplicate differs");
    health.bits=0x431c0000;health.maximum=0x431e0000;tick();
    require(run("local a=health_events[2];return #health_events,a[1],a[2],a[3],a[4],a[5],a[7]") ==
            "2\tADOL\t156.0\t158.0\t157.0\t157.0\tfalse","health observer did not preserve owned previous values");
    health.bits=0;tick();health.bits=0x80000000LL;tick();
    require(run("return #health_events,health_events[3][8],health_events[4][8]") == "4\tinf\t-inf",
            "health observer missed a stored signed-zero transition");
    health.absent=true;tick();tick();
    require(run("return #health_events,health_events[5][1],1/health_events[5][4]") == "5\tabsent\t-inf",
            "health observer absence or prior value differs");
    require(run("return fdk.cancel_timer(health_token),fdk.cancel_timer(health_token)") == "true\tfalse",
            "health observer cancellation");
    const auto cancelled_health=health.calls;
    tick();
    require(health.calls==cancelled_health,"cancelled health observer still queried the engine");
    require(run("local a=fdk.controlled_party_member_snapshot();local b=fdk.controlled_party_member_snapshot(true);"
                "return a.character_id,a.party_row,a.maximum_hp,b.current_hp,b.maximum_hp")==
            "2\t1\tnil\t157.0\t157.0","party snapshot arity and copied fields");
    require(run("local a=fdk.party_member_snapshot(2);local b=fdk.party_member_snapshot(2,true);"
                "return a.controlled,a.maximum_hp,b.character_id,b.maximum_hp")=="false\tnil\t2\t157.0",
            "party lookup with optional maximum");
    require(run("local a=fdk.party_member_snapshot(2,true,true);local b=fdk.party_member_snapshot(2);"
                "return a.scene_index,a.translation[2],a.rotation_xyzw[4],a.maximum_hp,b.scene_index,b.translation")==
            "1\t-2.0\t1.0\t157.0\tnil\tnil","optional party pose preserves existing default result");
    other_health.party_id=1;
    require(run("return pcall(fdk.party_member_snapshot,2)").starts_with("false\t"),"party lookup accepted wrong ID");
    other_health.absent=true;
    require(run("return fdk.party_member_snapshot(2)")=="nil","absent party member");
    require(run("return (pcall(fdk.observe_party_member,3,.01,function() end))")=="false",
            "observer accepted unknown game party ID");
    run(R"lua(
        member_events={}
        member_token=fdk.observe_party_member(2,.01,function(now,old,initial)
            local function state(p)
                if not p then return 'absent' end
                assert(p.character_id==2 and p.maximum_hp==157 and p.scene_value=='fixture')
                return p.party_row..'/'..tostring(p.controlled)
            end
            member_events[#member_events+1]=(initial and 'initial:' or '')..state(old)..'>'..state(now)
            if now then now.party_row=99 end
        end,true)
    )lua");
    tick();other_health.absent=false;other_health.party_id=2;tick();tick();
    other_health.controlled=true;tick();other_health.row=1;tick();
    other_health.refuse=true;tick();tick();other_health.refuse=false;tick();
    other_health.absent=true;tick();
    require(run("return table.concat(member_events,','),fdk.cancel_timer(member_token)")==
            "initial:absent>absent,absent>0/false,0/false>0/true,0/true>1/true,initial:absent>1/true,1/true>absent\ttrue",
            "party member control changes, absence or recovery baseline");
    other_health.absent=false;other_health.controlled=false;
    run(R"lua(
        assert(fdk.combat_observation_capabilities().party_resources=='party_member')
        for _,id in ipairs({0,3,1.0,'2'}) do
            assert(not pcall(fdk.observe_combat,'party_resources',.01,function() end,id))
        end
        assert(not pcall(fdk.observe_combat,'party_resources',.01,function() end))
        assert(not pcall(fdk.observe_combat,'resources',.01,function() end,2))
        explicit_party={}
        explicit_token=fdk.observe_combat('party_resources',.01,function(row)
            assert(row.kind=='party_resources' and row.basis=='party_member' and row.party_id==2)
            assert(row.sequence==#explicit_party+1)
            local hp=row.values and row.values.hp
            if hp then
                assert(row.subject=='party_member' and hp.maximum==157 and type(row.controlled)=='boolean')
            else
                assert(row.scope==nil and row.controlled==nil and row.subject==nil)
            end
            explicit_party[#explicit_party+1]=table.concat({row.state,row.scope or '-',tostring(row.controlled),
                hp and hp.delta~=nil and string.format('%g',hp.delta) or '-'},'/')
            if hp then hp.current=999 end
        end,2)
    )lua");
    tick();tick();
    other_health.bits=std::bit_cast<std::uint32_t>(156.5f);tick();
    other_health.controlled=true;tick();
    load.sequence=1;tick();
    other_health.row=0;tick();
    other_health.absent=true;tick();tick();
    other_health.absent=false;tick();
    load.drifting=true;tick();tick();load.drifting=false;tick();
    require(run("return table.concat(explicit_party,','),fdk.cancel_timer(explicit_token),fdk.cancel_timer(explicit_token)")==
            "present/1/false/-,present/1/false/-0.5,present/1/true/0,present/2/true/-,present/3/true/-,"
            "unavailable/-/nil/-,present/4/true/-,interrupted/-/nil/-,present/5/true/-\ttrue\tfalse",
            "explicit party HP state, scope, copy ownership or same-path reload differs");
    const auto cancelled_party=other_health.calls;tick();
    require(other_health.calls==cancelled_party,"cancelled party HP observer still queried the engine");
    run("party_rows={};party_token=fdk.observe_controlled_party_member(.01,function(a,b,initial) "
        "party_rows[#party_rows+1]=a.party_row end)");
    tick();party_health.row=2;tick();
    require(run("return table.concat(party_rows,','),fdk.cancel_timer(party_token)")=="1,2\ttrue",
            "party row change with equal health");
    run(R"lua(
        assert(fdk.combat_observation_capabilities().resources=='controlled_party_member')
        combat_party={}
        combat_token=fdk.observe_combat('resources', .01, function(row)
            assert(row.kind=='resources' and row.basis=='controlled_party_member')
            local values=row.values
            if values then
                assert(values.ep==nil and values.cp==nil and values.hp.maximum==157)
                assert(row.subject=='selected_character')
            end
            local delta=values and values.hp.delta
            combat_party[#combat_party+1]=table.concat({row.state,row.scope or '-',row.party_id or '-',
                                                       delta and string.format('%g',delta) or '-'},'/')
        end)
    )lua");
    tick();party_health.bits=std::bit_cast<std::uint32_t>(156.5f);tick();
    party_health.row=1;tick();party_health.party_id=1;tick();
    party_health.absent=true;tick();tick();party_health.absent=false;tick();
    party_health.refuse=true;tick();tick();party_health.refuse=false;tick();
    require(run("return table.concat(combat_party,','),fdk.cancel_timer(combat_token)") ==
            "present/1/2/-,present/1/2/-0.5,present/2/2/-,present/3/1/-,unavailable/-/-/-,"
            "present/4/1/-,interrupted/-/-/-,present/5/1/-\ttrue", "selected party resource projection or reset differs");
    party_health.party_id=3;
    require(run("return pcall(fdk.controlled_party_member_snapshot)").starts_with("false\t"),"invalid party ID accepted");
    health.absent=false;
    run("observations={};health_token=fdk.observe_controlled_character_health(.01,function(a,b,initial) "
        "observations[#observations+1]=tostring(initial)..'/'..tostring(b==nil) end,true,"
        "function() observations[#observations+1]='interrupted' end)");
    tick();health.refuse=true;tick();tick();health.refuse=false;tick();tick();
    require(run("return table.concat(observations,','),fdk.cancel_timer(health_token)")==
            "true/true,interrupted,true/true\ttrue","interrupted health sampling must restart from an owned baseline");
    auto combat=[&](const char *lua) {
        if(fdkss_execute(f.runtime,"CombatObservation",lua,out,sizeof(out))!=FDKSS_OK)
            throw std::runtime_error(std::string("Party CombatObservation fixture failed. ")+fdkss_last_error(f.runtime));
        return std::string(out);
    };
    const auto sample=[&]{require(fdkss_tick(f.runtime,.11)==FDKSS_OK,"fixed party recorder tick");};
    require(combat("return start_combat_log(true,false,2)")=="true","fixed party journal setup");
    sample();
    other_health.controlled=false;other_health.bits=std::bit_cast<std::uint32_t>(150.5f);sample();
    require(combat(R"lua(
        local m=fdk.decode_json(combat_resource_meter())
        return m.party_id,m.controlled,m.values.hp.decrease,m.values.hp.comparisons
    )lua")=="2\tfalse\t6.0\t1","fixed party meter follows uncontrolled member");
    other_health.absent=true;sample();
    require(combat("local m=fdk.decode_json(combat_resource_meter());return m.state,m.party_id,m.values")==
            "unavailable\t2\tnil","unavailable fixed party loses HP baseline and retains requested ID");
    other_health.absent=false;sample();
    require(combat(R"lua(
        assert(stop_combat_log() and not stop_combat_log())
        assert(export_combat_log('party-2.json') and not export_combat_log('party-2.json'))
        local log=fdk.decode_json(fdk.read_data('party-2.json'))
        assert(log.version==3 and log.sources.resources=='party_member' and log.sources.party_id==2)
        assert(log.sources.activity==nil and log.sources.resource_change==nil)
        assert(#log.records==4)
        for i,row in ipairs(log.records) do
            assert(row.party_id==2 and row.kind=='resources' and row.basis=='party_member' and i==row.order and i==row.sequence)
        end
        assert(log.records[1].controlled and log.records[2].controlled==false)
        assert(log.records[2].values.hp.delta==-6 and log.records[3].state=='unavailable')
        assert(log.records[4].scope==2 and log.records[4].values.hp.delta==nil)
        return fdk.decode_json(combat_window_meter()).state
    )lua")=="unsupported","fixed party version, capture shape and resource scope");

    HealthState first_health;
    first_health.by_id=true;first_health.party_id=1;first_health.controlled=true;
    other_health.first_member=&first_health;
    require(combat(R"lua(
        local observe=fdk.observe_combat
        fdk.observe_combat=function(stream,seconds,callback,id)
            if id==2 then return nil,'fixture refused the second member' end
            return observe(stream,seconds,callback,id)
        end
        local ok,err=pcall(start_combat_log,false,false,'both')
        fdk.observe_combat=observe
        return not ok and string.find(err,'fixture refused the second member',1,true)~=nil
    )lua")=="true","paired setup reports a failed member registration");
    sample();
    require(first_health.calls==0,"paired setup cancels the first member after a failed second subscription");
    require(combat(R"lua(
        assert(start_combat_log(true,false,'both'))
        local meter=fdk.decode_json(combat_resource_meter())
        return meter.state=='party_members' and #meter.members==2 and
               meter.members[1].state=='awaiting_sample' and meter.members[2].party_id==2
    )lua")=="true","paired journal setup provides both pending meters");
    sample();
    first_health.bits=std::bit_cast<std::uint32_t>(154.f);
    other_health.bits=std::bit_cast<std::uint32_t>(152.5f);
    first_health.controlled=false;other_health.controlled=true;sample();
    other_health.absent=true;first_health.bits=std::bit_cast<std::uint32_t>(153.f);sample();
    require(combat(R"lua(
        local members=fdk.decode_json(combat_resource_meter()).members
        assert(members[1].party_id==1 and members[1].controlled==false)
        assert(members[1].values.hp.decrease==4 and members[1].values.hp.comparisons==2)
        return members[2].state=='unavailable' and members[2].party_id==2
    )lua")=="true","member loss preserves the other member's baseline and totals");
    other_health.absent=false;sample();
    require(combat(R"lua(
        assert(stop_combat_log() and export_combat_log('party-both.json'))
        local log=fdk.decode_json(fdk.read_data('party-both.json'))
        assert(log.version==4 and log.sources.resources=='party_member' and log.sources.party_id==nil)
        assert(#log.sources.party_ids==2 and log.sources.party_ids[1]==1 and log.sources.party_ids[2]==2)
        assert(#log.records==7)
        local sequences={0,0}
        for i,row in ipairs(log.records) do
            local id=row.party_id
            sequences[id]=sequences[id]+1
            assert(row.order==i and row.sequence==sequences[id])
            if id==2 and row.sequence==2 then assert(row.values.hp.delta==2 and row.controlled) end
            if id==2 and row.sequence==4 then assert(row.scope==2 and row.values.hp.delta==nil) end
        end
        return sequences[1]==3 and sequences[2]==4
    )lua")=="true","paired journal retains independent sequences and recovery scopes");
    const auto paired_first_calls=first_health.calls,paired_second_calls=other_health.calls;
    sample();
    require(first_health.calls==paired_first_calls && other_health.calls==paired_second_calls,
            "paired recorder stop cancels both subscriptions");
}
void test_prepared_slot_resource_edit() {
    struct State {
        const char *token="@actor1";
        int cp=200,calls=0,placements=0;
        bool fail=false,player=false;
        std::array<double,3> position{1.0,2.0,-1.0};
    } model;
    Fixture f;
    f.script("SlotEdit", "");
    f.create();
    auto schema=+[](void *,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        if(count!=3 || args[0].type!=FDKSS_STRING)return 1;
        const fdkss_value end{.type=FDKSS_INTEGER,.integer=-1};
        if(emit(sink,&end))return 1;
        if(std::string_view(args[0].string,args[0].string_size)=="actor")return 0;
        const fdkss_value name{.type=FDKSS_STRING,.string="cp",.string_size=2};
        const fdkss_value type{.type=FDKSS_STRING,.string="integer",.string_size=7};
        const fdkss_value writable{.type=FDKSS_BOOLEAN,.boolean=true};
        if(emit(sink,&name) || emit(sink,&type) || emit(sink,&writable))return 1;
        const fdkss_value number{.type=FDKSS_STRING,.string="number",.string_size=6};
        for(const char *axis:{"position_x","position_y","position_z"}) {
            const fdkss_value key{.type=FDKSS_STRING,.string=axis,.string_size=10};
            if(emit(sink,&key) || emit(sink,&number) || emit(sink,&writable))return 1;
        }
        return 0;
    };
    auto classify=+[](void *user,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        const char *kind=static_cast<State *>(user)->player ? "player" : "character";
        const fdkss_value value{.type=FDKSS_STRING,.string=kind,.string_size=std::strlen(kind)};
        return count==1 ? emit(sink,&value) : 1;
    };
    auto locate=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &state=*static_cast<State *>(user);
        if(count!=4 || args[0].type!=FDKSS_STRING || args[0].string_size!=4 || args[0].string[0]!=1 ||
           args[1].type!=FDKSS_INTEGER || args[1].integer!=2 || args[3].type!=FDKSS_STRING ||
           std::string_view(args[3].string,args[3].string_size)!="actor")return 1;
        fdkss_value value{};
        if(state.token)value={.type=FDKSS_STRING,.string=state.token,.string_size=std::strlen(state.token)};
        return emit(sink,&value);
    };
    auto setter=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *error,size_t capacity)->int {
        auto &state=*static_cast<State *>(user);
        ++state.calls;
        if(state.fail) {std::snprintf(error,capacity,"unresolved native edit");return 1;}
        if(count!=4 || args[0].type!=FDKSS_STRING || !state.token ||
           std::string_view(args[0].string,args[0].string_size)!=state.token)return 1;
        const int prior=state.cp;
        const bool applied=args[2].integer==prior;
        if(applied)state.cp=static_cast<int>(std::clamp<std::int64_t>(args[3].integer,0,200));
        const fdkss_value changed{.type=FDKSS_BOOLEAN,.boolean=applied};
        if(emit(sink,&changed))return 1;
        for(int n:{prior,state.cp,200}) {
            const fdkss_value value{.type=FDKSS_INTEGER,.integer=n};
            if(emit(sink,&value))return 1;
        }
        return 0;
    };
    auto place=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &state=*static_cast<State *>(user);
        if(count!=7 || args[0].type!=FDKSS_STRING || !state.player ||
           std::string_view(args[0].string,args[0].string_size)!=state.token)return 1;
        const auto coordinate=[&](size_t i){return args[i].type==FDKSS_INTEGER ? static_cast<double>(args[i].integer) : args[i].number;};
        const std::array expected{coordinate(1),coordinate(2),coordinate(3)};
        const auto previous=state.position;
        const bool submitted=previous==expected;
        if(submitted) {
            ++state.placements;
            state.position={coordinate(4),coordinate(5),coordinate(6)};
        }
        const fdkss_value result{.type=FDKSS_BOOLEAN,.boolean=submitted};
        if(emit(sink,&result))return 1;
        for(double n:previous) {
            const fdkss_value value{.type=FDKSS_NUMBER,.number=n};
            if(emit(sink,&value))return 1;
        }
        return 0;
    };
    auto place_at_slot=+[](void *,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        constexpr std::string_view scene=".?AVScene@fieldmap@sora@@";
        if(count!=10 || args[0].type!=FDKSS_STRING || args[0].string_size!=scene.size()+2 ||
           args[0].string[0]!=1 || args[0].string[1]!=scene.size() ||
           std::string_view(args[0].string+2,scene.size())!=scene || args[1].type!=FDKSS_INTEGER)return 1;
        const fdkss_value changed{};
        if(args[1].integer!=2)return emit(sink,&changed);
        const fdkss_value submitted{.type=FDKSS_BOOLEAN,.boolean=args[5].integer==2};
        if(emit(sink,&submitted))return 1;
        for(double n:{1.0,2.0,-1.0}) {
            const fdkss_value value{.type=FDKSS_NUMBER,.number=n};
            if(emit(sink,&value))return 1;
        }
        return 0;
    };
    auto orientation=+[](void *,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        constexpr std::array<float,5> words{0,0,0,0,1};
        const auto *bytes=reinterpret_cast<const char *>(words.data());
        if(count) {
            if(count!=6 || args[1].type!=FDKSS_INTEGER || args[4].type!=FDKSS_STRING ||
               args[4].string_size!=sizeof(words) || args[5].type!=FDKSS_STRING || args[5].string_size!=sizeof(words))return 1;
            const fdkss_value absent{};
            if(args[1].integer!=2)return emit(sink,&absent);
            const fdkss_value submitted{.type=FDKSS_BOOLEAN,.boolean=std::memcmp(args[4].string,bytes,sizeof(words))==0};
            if(emit(sink,&submitted))return 1;
        }
        const fdkss_value current{.type=FDKSS_STRING,.string=bytes,.string_size=sizeof(words)};
        return emit(sink,&current);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.property_schema",schema,nullptr)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.actor_property_kind",classify,&model)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.scene_actor_at_path",locate,&model)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.set_character_resource_if_current",setter,&model)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.set_player_actor_position_if_current",place,&model)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.set_scene_actor_position_if_current",place_at_slot,nullptr)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.controlled_character_orientation",orientation,nullptr)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.set_scene_actor_orientation_if_current",orientation,nullptr)==FDKSS_OK &&
        fdkss_start(f.runtime)==FDKSS_OK,"prepared Sky slot edit setup");
    const auto run=[&](const char *code){
        char value[512]{};
        require(fdkss_execute(f.runtime,"SlotEdit",code,value,sizeof(value))==FDKSS_OK,"prepared Sky slot edit Lua");
        return std::string(value);
    };
    require(run(R"lua(
        locator={path={{class_name='.?AVScene@fieldmap@sora@@',ordinal=1}},direct_slot=2,class_name='Character',first_name='actor'}
        function prepare(expected,replacement) return fdk.prepare_scene_actor_resource_edit(locator,'cp',expected,replacement) end
        assert(not pcall(fdk.prepare_scene_actor_resource_edit,locator,'max_cp',200,199))
        pending=assert(prepare(200,199))
        assert(pending.address==nil and pending.token==nil)
        return true
    )lua")=="true" && model.calls==0 && model.cp==200,"preparing a slot edit reached the setter");
    model.token="@actor2";
    require(run("return pending.commit().state,pending.commit().state,pending.cancel()")=="selection_changed\tspent\tfalse" &&
        model.calls==0 && model.cp==200,"prepared edit retargeted a replaced Actor");
    require(run("local x=prepare(200,199);return x.cancel(),x.commit().state,x.cancel()")=="true\tspent\tfalse" && model.calls==0,
            "cancelled slot resource edit reached the setter");
    require(run("local x=prepare(199,198).commit();return x.state,x.previous,x.value,x.atomic")=="value_changed\t200\t200\tfalse" &&
        model.calls==1 && model.cp==200,"prepared edit did not honor comparison");
    require(run("local x=prepare(200,199);locator.path[1].ordinal=2;locator.direct_slot=3;"
                "return x.commit().state,x.commit().state")=="applied\tspent" && model.calls==2 && model.cp==199,
            "prepared edit used mutable locator or ran twice");
    require(run("locator.path[1].ordinal=1;locator.direct_slot=2;return prepare(199,200).commit().state")=="applied" &&
        model.cp==200,"prepared edit restoration");
    model.fail=true;
    require(run("local x=prepare(200,199);return pcall(x.commit),x.commit().state")=="false\tspent" && model.calls==4,
            "failed native submission left an armed edit");
    model.token=nullptr;
    require(run("return prepare(200,199)")=="nil" && model.calls==4,"missing slot prepared an edit");
    require(run("return fdk.set_scene_actor_resource_if_current(locator,'cp',200,199).state")=="selection_changed" &&
            model.calls==4,"Sky slot dispatch must preserve the missing selection");
    model.token="@actor1";
    model.fail=false;
    require(run(R"lua(
        local edit=fdk.set_scene_actor_resource_if_current
        assert(edit(locator,'cp',200,199).state=='applied')
        return edit(locator,'cp',199,200).state
    )lua")=="applied" && model.cp==200 && model.calls==6,"Sky exact slot dispatch through the guarded receiver");
    model.player=true;
    require(run(R"lua(
        local path=locator.path
        local q=fdk.scene_actor_slot_query(path,2,'Character','actor')
        local editable={}
        for _,field in ipairs(q:property_schema()) do
            assert(not field.writable)
            if field.conditional_write then editable[field.name]=true end
        end
        assert(editable.cp and editable.position and not editable.scene_class)
        assert(fdk.scene_actor_slot_query(path,2,'Character').set_property_if_current==nil)
        assert(not pcall(q.set_property_if_current,q,'scene_class',0,1))
        assert(not pcall(q.set_property_if_current,q,'cp',200,199,nil))
        assert(q:set_property_if_current('cp',200,199).state=='applied')
        assert(q:set_property_if_current('cp',199,200).state=='applied')
        assert(q:set_property_if_current('position',{0,0,0},{1,3,-1}).state=='value_changed')
        return true
    )lua")=="true" && model.cp==200 && model.calls==8 && model.placements==0,
            "guarded slot discovers and composes conditional properties");
    model.player=false;
    require(run("return pcall(fdk.prepare_scene_actor_position_edit,locator,{1,2,-1},{1,3,-1})").starts_with("false\t"),
            "non-player Actor prepared a placement");
    model.player=true;
    require(run(R"lua(
        local prepare=fdk.prepare_scene_actor_position_edit
        assert(not pcall(prepare,locator,{1,2,-1,z=4},{1,3,-1}))
        assert(not pcall(prepare,locator,{1,2,-1},{1,math.huge,-1}))
        local expected,replacement={1,2,-1},{1,3,-1}
        local planned=assert(prepare(locator,expected,replacement))
        expected[1],replacement[2]=0,19
        local edited=planned.commit()
        return edited.state,edited.previous[2],edited.atomic,planned.commit().state
    )lua")=="submitted\t2.0\tfalse\tspent" && model.position[1]==3.0 && model.placements==1,
            "prepared placement did not own XYZ inputs or ran twice");
    require(run("local x=fdk.prepare_scene_actor_position_edit(locator,{1,2,-1},{1,4,-1}).commit();"
                "return x.state,x.previous[2]")=="value_changed\t3.0" && model.placements==1,
            "stale prepared placement reached the original mover");
    require(run("pending=assert(fdk.prepare_scene_actor_position_edit(locator,{1,3,-1},{1,2,-1})); return true")=="true",
            "could not prepare current-player restoration");
    model.player=false;
    require(run("return pcall(pending.commit),pending.commit().state")=="false\tspent" && model.position[1]==3.0,
            "placement targeted an Actor after it lost player control");
    model.player=true;
    require(run("return fdk.prepare_scene_actor_position_edit(locator,{1,3,-1},{1,2,-1}).commit().state")=="submitted" &&
        model.position[1]==2.0 && model.placements==2,"prepared position restoration");
    require(run(R"lua(
        local submit=fdk.set_scene_actor_position_if_current
        assert(not pcall(submit,locator,{1,2,-1},{1,math.huge,-1}))
        local applied=submit(locator,{1,2,-1},{1,3,-1})
        local stale=submit(locator,{1,3,-1},{1,4,-1})
        locator.direct_slot=3
        local changed=submit(locator,{1,2,-1},{1,3,-1})
        assert(not applied.atomic and not stale.atomic and not changed.atomic and changed.previous==nil)
        return applied.state,applied.submitted,stale.state,stale.previous[2],changed.state
    )lua")=="submitted\ttrue\tvalue_changed\t2.0\tselection_changed","same-dispatch exact slot edit results");
    require(run(R"lua(
        local current=fdk.controlled_character_orientation_snapshot()
        local submit=fdk.set_scene_actor_orientation_if_current
        assert(not pcall(submit,locator,current,{yaw=0,rotation_xyzw={0,0,0}}))
        assert(submit(locator,current,current).state=='selection_changed')
        locator.direct_slot=2
        local applied=submit(locator,current,current)
        current.rotation_xyzw[2]=-0.0
        local stale=submit(locator,current,current)
        return applied.state,stale.state,1/stale.previous.rotation_xyzw[2],stale.previous.atomic
    )lua")=="submitted\tvalue_changed\tinf\tfalse","orientation uses all five copied words, including signed zero");
}

void test_integer_character_health() {
    Fixture f;
    f.script("Health", "");
    f.create();
    std::int64_t hp=16777217;
    auto copy=+[](void *data,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        if(count>1 || (count && (!args || args[0].type!=FDKSS_BOOLEAN || !args[0].boolean)))return 1;
        const fdkss_value name{.type=FDKSS_STRING,.string="chara",.string_size=5};
        const fdkss_value no_hash{},scenes{.type=FDKSS_INTEGER,.integer=3};
        const fdkss_value current{.type=FDKSS_INTEGER,.integer=*static_cast<std::int64_t *>(data)};
        const fdkss_value maximum{.type=FDKSS_INTEGER,.integer=16777219};
        if(emit(sink,&name) || emit(sink,&no_hash) || emit(sink,&scenes) || emit(sink,&current))return 1;
        return count ? emit(sink,&maximum) : 0;
    };
    auto scene=+[](void *,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        const fdkss_value kind{.type=FDKSS_STRING,.string="name",.string_size=4};
        const fdkss_value value{.type=FDKSS_STRING,.string="d6010",.string_size=5};
        return count || emit(sink,&kind) || emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.controlled_character_health_i32",copy,&hp)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.current_scene",scene,nullptr)==FDKSS_OK &&
        fdkss_start(f.runtime)==FDKSS_OK,"integer health setup");
    const auto run=[&](const char *code){
        char value[512]{};
        require(fdkss_execute(f.runtime,"Health",code,value,sizeof(value))==FDKSS_OK,"integer health Lua");
        return std::string(value);
    };
    require(run(R"lua(
        local hp=fdk.controlled_character_health_snapshot(true)
        assert(hp.stored_name_hash==nil and math.type(hp.current_hp)=='integer' and math.type(hp.maximum_hp)=='integer')
        assert(hp.current_hp==16777217 and hp.maximum_hp==16777219 and hp.integer_health==nil)
        assert(fdk.controlled_character_health_snapshot().maximum_hp==nil)
        count,gaps=0,0
        observer=fdk.observe_controlled_character_health(.02,function(current,previous,initial)
            count,last,first=count+1,current.current_hp,initial
            previous_hp=previous and previous.current_hp
            assert(current.maximum_hp==16777219 and current.scene_value=='d6010')
        end,true,function() gaps=gaps+1 end)
        return true
    )lua")=="true","integer health loses precision in its Lua snapshot");
    require(fdkss_tick(f.runtime,.02)==FDKSS_OK && run("return count,last,first")=="1\t16777217\ttrue",
            "integer health observer baseline");
    hp=16777218;
    require(fdkss_tick(f.runtime,.02)==FDKSS_OK && run("return count,last,first,previous_hp")=="2\t16777218\tfalse\t16777217",
            "integer health observer did not compare exact words");
    hp=0x80000000;
    require(fdkss_tick(f.runtime,.02)==FDKSS_OK && run("return count,gaps,pcall(fdk.controlled_character_health_snapshot)").starts_with("2\t1\tfalse\t"),
            "integer health range or interruption was ignored");
}

void test_vector_rotation_values() {
    Fixture f;f.script("Rotation","");f.create();
    struct State {std::array<std::uint32_t,7> words{};unsigned calls=0;bool invalid=false;} state;
    auto native=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t) {
        auto &state=*static_cast<State *>(user);
        ++state.calls;
        if(count!=1 || args[0].type!=FDKSS_STRING || args[0].string_size!=sizeof(state.words))return 1;
        std::memcpy(state.words.data(),args[0].string,sizeof(state.words));
        fdkss_value value{};
        value.type=FDKSS_STRING;
        value.string=reinterpret_cast<const char *>(state.words.data()+4);
        value.string_size=state.invalid ? 8 : 12;
        return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.rotate_vector",native,&state)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"rotation setup");
    char out[512]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Rotation",lua,out,sizeof(out))==FDKSS_OK,"rotation Lua");return std::string(out);};
    require(run("q={1,2,3,4};v={-0.0,2^-149,-2};local r=fdk.rotate_vector(q,v);r[3]=9;"
                "return 1/r[1],r[2]==2^-149,v[3],q[4]")=="-inf\ttrue\t-2\t4","rotation owned vector and subnormal");
    require(state.words==std::array<std::uint32_t,7>{0x3f800000,0x40000000,0x40400000,0x40800000,0x80000000,1,0xc0000000},
            "rotation word order");
    for(const char *bad:{"{1,2,3}","{0,0,0,0,w=1}","{0,0,0,0.1}","{0,0,0,math.huge}","setmetatable(q,{})"}) {
        const std::string query="return (pcall(fdk.rotate_vector,"+std::string(bad)+",v))";
        require(run(query.c_str())=="false","invalid quaternion reached the native binding");
    }
    require(state.calls==1,"invalid rotation made a native call");
    state.invalid=true;
    require(run("q={0,0,0,1};return (pcall(fdk.rotate_vector,q,v))")=="false","short native rotation reply");
}
void test_scene_actor_spatial_copy() {
    Fixture f;f.script("Spatial","");f.create();
    struct State {std::string bytes;std::int64_t count=1,scenes=1;int mode=0,calls=0;} state;
    std::string valid(156,'\0');std::memcpy(valid.data(),".?AVFixture@fdk@@",17);
    const std::array<float,7> numbers{-0.f,1.5f,-2.25f,2.f,-3.f,4.f,-.5f};
    std::memcpy(valid.data()+128,numbers.data(),sizeof(numbers));state.bytes=valid;
    auto native=+[](void *u,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &s=*static_cast<State *>(u);++s.calls;if(count)return 1;fdkss_value v{};
        if(s.mode==1){v.type=FDKSS_NIL;return emit(sink,&v);}
        v.type=FDKSS_INTEGER;v.integer=s.count;if(emit(sink,&v))return 1;
        v.integer=s.scenes;if(emit(sink,&v))return 1;
        v.type=FDKSS_STRING;v.string=s.bytes.data();v.string_size=s.bytes.size();if(emit(sink,&v))return 1;
        return s.mode==2?emit(sink,&v):0;
    };
    require(fdkss_register_typed_native(f.runtime,"engine.scene_actor_spatial",native,&state)==FDKSS_OK && fdkss_start(f.runtime)==FDKSS_OK,"spatial setup");
    char out[1024]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Spatial",lua,out,sizeof(out))==FDKSS_OK,"spatial Lua");return std::string(out);};
    require(run("held=fdk.scene_actor_spatial_snapshot();local r=held.actors[1];return held.actor_count,r.translation[2],r.rotation_xyzw[1],r.rotation_xyzw[4],held.atomic")=="1\t1.5\t2.0\t-0.5\tfalse","spatial raw values no normalization");
    require(run("return 1/held.actors[1].translation[1]")=="-inf","spatial signed zero");
    const std::uint32_t negative_subnormal=0x80000001u;
    std::memcpy(state.bytes.data()+128+24,&negative_subnormal,sizeof(negative_subnormal));
#if defined(_WIN32)
    const auto saved_mode=_mm_getcsr();
    _mm_setcsr(saved_mode|0x8040u);
#endif
    const auto quaternion_bits=run("local r=fdk.scene_actor_spatial_snapshot().actors[1];"
                                   "return string.format('%x',string.unpack('<I8',string.pack('<d',r.rotation_xyzw[4])))");
#if defined(_WIN32)
    _mm_setcsr(saved_mode);
#endif
    require(quaternion_bits=="b6a0000000000000","Actor spatial copy lost the negative subnormal");
    state.bytes=valid;
    require(run("held.actors[1].translation[2]=99;return fdk.scene_actor_spatial_snapshot().actors[1].translation[2]")=="1.5","spatial nested copy ownership");
    const auto calls=state.calls;require(run("return pcall(fdk.scene_actor_spatial_snapshot,1)").starts_with("false\t") && calls==state.calls,"spatial arguments reached native");
    for(unsigned index=0;index<7;++index)for(float bad:{std::numeric_limits<float>::infinity(),std::numeric_limits<float>::quiet_NaN()}) {
        state.bytes=valid;std::memcpy(state.bytes.data()+128+index*4,&bad,4);
        require(run("return pcall(fdk.scene_actor_spatial_snapshot)").starts_with("false\t"),"nonfinite spatial packed component");
    }
    for(unsigned mode=0;mode<4;++mode) {
        state.bytes=valid;
        if(mode==0)state.bytes[0]='\0';if(mode==1)state.bytes[127]=1;
        if(mode==2)state.bytes[0]=char(0xff);if(mode==3)state.bytes.pop_back();
        require(run("return pcall(fdk.scene_actor_spatial_snapshot)").starts_with("false\t"),"spatial class/payload boundaries");
    }
    state.bytes=valid;state.mode=1;require(run("return fdk.scene_actor_spatial_snapshot()")=="nil","spatial nil");
    state.mode=2;require(run("return pcall(fdk.scene_actor_spatial_snapshot)").starts_with("false\t"),"spatial extra arity");state.mode=0;
    state.count=0;state.bytes.clear();require(run("local s=fdk.scene_actor_spatial_snapshot();return s.actor_count,#s.actors")=="0\t0","spatial available empty");
    for(unsigned i=0;i<4096;++i)state.bytes+=valid;state.count=4096;
    require(state.bytes.size()==638976 && run("return #fdk.scene_actor_spatial_snapshot().actors")=="4096","spatial maximum actual typed payload");
    state.count=4097;require(run("return pcall(fdk.scene_actor_spatial_snapshot)").starts_with("false\t"),"spatial count bound");
}
void test_scene_actors_copy() {
    Fixture f;f.script("Actors","");f.create();
    struct State {std::string bytes;int mode=0,calls=0;std::int64_t count=1,scenes=1;} state;
    auto row=[](unsigned length,const std::string &name) {
        std::string bytes(172,'\0');std::uint32_t words[3]{length,0xffffffff,0xffffffff};
        std::memcpy(bytes.data(),words,12);std::memcpy(bytes.data()+12,".?AVFixture@fdk@@",17);
        std::memcpy(bytes.data()+140,name.data(),std::min<std::size_t>(name.size(),32));return bytes;
    };
    state.bytes=row(2,std::string("\x81\xff",2));const auto valid=state.bytes;
    auto native=+[](void *u,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &s=*static_cast<State *>(u);++s.calls;if(count)return 1;fdkss_value v{};
        if(s.mode==1){v.type=FDKSS_NIL;return emit(sink,&v);}
        v.type=FDKSS_INTEGER;v.integer=s.count;if(emit(sink,&v))return 1;
        v.integer=s.scenes;if(emit(sink,&v))return 1;
        v.type=FDKSS_STRING;v.string=s.bytes.data();v.string_size=s.bytes.size();if(emit(sink,&v))return 1;
        return s.mode==2 ? emit(sink,&v):0;
    };
    require(fdkss_register_typed_native(f.runtime,"engine.scene_actors",native,&state)==FDKSS_OK && fdkss_start(f.runtime)==FDKSS_OK,"Scene actors setup");
    char out[1024]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Actors",lua,out,sizeof(out))==FDKSS_OK,"actors Lua");return std::string(out);};
    require(run("held=fdk.scene_actors_snapshot();local r=held.actors[1];return held.actor_count,held.scene_count,r.name_hex,r.name_hash,r.update_flags,held.atomic")=="1\t1\t81ff\t4294967295\t4294967295\tfalse","actors raw names/flags");
    require(run("held.actors[1].name_hex='bad';return fdk.scene_actors_snapshot().actors[1].name_hex")=="81ff","actors owned nested rows");
    const auto calls=state.calls;require(run("return pcall(fdk.scene_actors_snapshot,1)").starts_with("false\t") && calls==state.calls,"actors arity reached native");
    state.mode=1;require(run("return fdk.scene_actors_snapshot()")=="nil","actors absent");
    state.mode=2;require(run("return pcall(fdk.scene_actors_snapshot)").starts_with("false\t"),"actors extra result");state.mode=0;
    for(unsigned mode=0;mode<5;++mode){state.bytes=valid;if(mode==0)state.bytes[0]=32;if(mode==1)state.bytes[142]=1;if(mode==2)state.bytes[140]=0;if(mode==3)state.bytes[139]=1;if(mode==4)state.bytes.pop_back();require(run("return pcall(fdk.scene_actors_snapshot)").starts_with("false\t"),"actors packed bounds");}
    state.bytes.clear();state.count=0;require(run("local s=fdk.scene_actors_snapshot();return s.actor_count,#s.actors")=="0\t0","actors available empty");
    // Exercise the full bound through the real typed collector, beyond16KiB.
    for(unsigned i=0;i<4096;++i)state.bytes+=valid;state.count=4096;
    require(run("return #fdk.scene_actors_snapshot().actors")=="4096","actors maximum typed payload");
    state.count=4097;require(run("return pcall(fdk.scene_actors_snapshot)").starts_with("false\t"),"actors count bound");
    // The aggregate typed string limit is independent of the wrapper schema.
    state.bytes.assign(1024*1024,'a');
    require(run("local a,b,s=fdk.invoke('engine.scene_actors');return #s")=="1048576","typed exact1MiB");
    state.bytes.push_back('a');require(run("return pcall(fdk.invoke,'engine.scene_actors')").starts_with("false\t"),"typed over1MiB");
    state.bytes.assign(512*1024,'b');state.mode=2;
    require(run("local a,b,s,t=fdk.invoke('engine.scene_actors');return #s,#t,s:sub(1,1),t:sub(1,1)")=="524288\t524288\tb\tb","typed aggregate exact limit and distinct copies");
    state.bytes.push_back('b');require(run("return pcall(fdk.invoke,'engine.scene_actors')").starts_with("false\t"),"typed aggregate over limit");
}
void test_scene_inventory_copy() {
    Fixture f;f.script("Inventory","");f.create();
    SceneLoadFixture load;
    auto row=[](std::uint32_t count,const std::string &name) {
        std::string bytes(132,'\0');for(unsigned i=0;i<4;++i)bytes[i]=static_cast<char>((count>>(i*8))&255);
        std::memcpy(bytes.data()+4,name.data(),std::min<std::size_t>(128,name.size()));return bytes;
    };
    struct State {int mode=0,calls=0;std::int64_t actors=3,scenes=2;std::string bytes;} state;
    const auto valid=row(2,".?AVAlpha@fdk@@")+row(1,".?AVBeta@fdk@@");state.bytes=valid;
    auto snapshot=+[](void *user,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &s=*static_cast<State *>(user);++s.calls;if(count)return 1;fdkss_value v{};
        if(s.mode==1){v.type=FDKSS_NIL;return emit(sink,&v);}if(s.mode==3)return 0;
        v.type=s.mode==5 ? FDKSS_NUMBER : FDKSS_INTEGER;v.integer=s.actors;v.number=static_cast<double>(s.actors);if(emit(sink,&v))return 1;
        v.type=FDKSS_INTEGER;v.integer=s.scenes;if(emit(sink,&v))return 1;if(s.mode==4)return 0;
        v.type=FDKSS_STRING;v.string=s.bytes.data();v.string_size=s.bytes.size();if(emit(sink,&v))return 1;
        return s.mode==2 ? emit(sink,&v) : 0;
    };
    struct SceneState {const char *name="entry";unsigned calls=0;bool transition=false;} scene;
    auto current_scene=+[](void *user,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        if(count)return 1;
        auto &s=*static_cast<SceneState *>(user);
        ++s.calls;
        fdkss_value value{.type=FDKSS_STRING,.string="name",.string_size=4};
        if(emit(sink,&value))return 1;
        value.string=s.transition && (s.calls%2==0) ? "transitional" : s.name;
        value.string_size=std::strlen(value.string);
        return emit(sink,&value);
    };
    std::string malformed_ancestry;
    auto class_ancestry=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        if(count!=1 || args[0].type!=FDKSS_STRING)return 1;
        const std::string_view class_name(args[0].string,args[0].string_size);
        const auto &bad=*static_cast<const std::string *>(user);
        std::string_view chain=bad;
        if(chain.empty()) {
            if(class_name==".?AVAlpha@fdk@@")chain=".?AVAlpha@fdk@@\n.?AVActor@fdk@@";
            else if(class_name==".?AVBeta@fdk@@")chain=".?AVBeta@fdk@@\n.?AVAlpha@fdk@@\n.?AVActor@fdk@@";
        }
        fdkss_value value{};
        value.type=chain.empty() ? FDKSS_NIL : FDKSS_STRING;
        value.string=chain.data();value.string_size=chain.size();
        return emit(sink,&value);
    };
    struct NameState {int calls=0;std::int64_t matches=1;bool absent=false;} names;
    auto name_count=+[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &state=*static_cast<NameState *>(user);
        ++state.calls;
        if(count!=3 || args[0].type!=FDKSS_INTEGER || args[0].integer!=1 || args[1].type!=FDKSS_STRING ||
           std::string_view(args[1].string,args[1].string_size)!=std::string_view("\x81\xff",2) ||
           args[2].type!=FDKSS_STRING || std::string_view(args[2].string,args[2].string_size)!=".?AVAlpha@fdk@@")return 1;
        fdkss_value result{};
        if(state.absent)return emit(sink,&result);
        result.type=FDKSS_INTEGER;
        result.integer=state.matches;
        if(emit(sink,&result))return 1;
        result.integer=2;
        return emit(sink,&result);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.scene_inventory",snapshot,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_tree",snapshot,&state)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_load",SceneLoadFixture::read,&load)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.current_scene",current_scene,&scene)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_class_ancestry",class_ancestry,&malformed_ancestry)==FDKSS_OK &&
            fdkss_register_typed_native(f.runtime,"engine.scene_actor_name_count",name_count,&names)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"inventory setup");
    char result[1024]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Inventory",lua,result,sizeof(result))==FDKSS_OK,"inventory Lua");return std::string(result);};
    auto tree_node=[&](char parent,unsigned count,const char *name) {
        return std::string(1,parent)+std::string(3,'\0')+row(count,name);
    };
    const auto root=tree_node(0,2,"Root"),child=tree_node(1,1,"Child");
    state.bytes=root+child;
    require(run("tree=fdk.scene_tree_snapshot();return tree.nodes[1].parent_index,tree.nodes[2].depth,tree.nodes[2].parent_index,tree.nodes[2].actor_count,tree.nodes[2].class_name")==
            "nil\t1\t1\t1\tChild","Scene tree direct counts or parent indices differ");
    require(run("tree.nodes[1].actor_count=99;return fdk.scene_tree_snapshot().nodes[1].actor_count")=="2","Scene tree is not an independent copy");
    require(run(R"lua(
        local snapshot=assert(fdk.scene_paths_snapshot())
        local root,child=table.unpack(snapshot.scenes)
        assert(snapshot.scene_count==2 and not snapshot.atomic and root.slot_count==2 and child.slot_count==1)
        assert(root.parent_index==nil and child.parent_index==1 and child.path[2].class_name=='Child')
        assert(#root.path==1 and #child.path==2 and child.path[2].ordinal==1)
        root.path[1].class_name='Edited'
        return child.path[1].class_name
    )lua")=="Root","portable copied Scene paths are independent");
    require(run(R"lua(
        paths_seen, path_gaps = {}, {}
        paths_token=fdk.observe_scene_paths(.01,function(current,previous,initial)
            local function count(snapshot)
                if not snapshot then return '-' end
                assert(not snapshot.atomic and snapshot.scene_kind=='name')
                assert(snapshot.scenes[2].path[1].ordinal==1)
                return tostring(snapshot.scenes[2].slot_count)
            end
            paths_seen[#paths_seen+1]=table.concat({current and current.scene_value or '-',count(current),
                count(previous),tostring(initial)},'/')
            if current then current.scenes[2].path[1].ordinal=99;current.scenes[2].slot_count=99 end
            if previous then previous.scenes[2].path[1].ordinal=98 end
        end,function(reason) path_gaps[#path_gaps+1]=reason end)
        return true
    )lua")=="true","start portable Scene path observer");
    const auto tick_paths=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"Scene path observation tick");};
    tick_paths();tick_paths();
    state.actors=4;state.bytes=root+tree_node(1,2,"Child");tick_paths();
    scene.name="new-scene";tick_paths();
    scene.transition=true;tick_paths();tick_paths();scene.transition=false;tick_paths();
    state.bytes.clear();tick_paths();tick_paths();
    state.mode=1;tick_paths();tick_paths();
    state.mode=0;state.actors=3;state.bytes=root+child;tick_paths();
    require(run("return table.concat(paths_seen,','),table.concat(path_gaps,','),fdk.cancel_timer(paths_token)")==
        "entry/1/-/true,entry/2/1/false,new-scene/2/-/true,new-scene/2/-/true,-/-/-/true,new-scene/1/-/true"
        "\tscene_changed,read_failed\ttrue","Scene path scope, ownership and absence across interrupted reads");
    run(R"lua(
        path_loads={}
        paths_token=fdk.observe_scene_paths(.01,function(current,previous,initial)
            assert(initial and previous==nil and (not current or current.sequence==nil))
            path_loads[#path_loads+1]=current and 'tree' or 'absent'
        end,function(why) path_loads[#path_loads+1]=why end)
    )lua");
    tick_paths();load.sequence=1;tick_paths();tick_paths();
    state.mode=3;load.drifting=true;tick_paths();tick_paths();
    state.mode=0;load.drifting=false;tick_paths();
    state.mode=1;tick_paths();load.succeeded=false;++load.sequence;tick_paths();
    load.fail_on_read=2;tick_paths();
    const auto skipped=state.calls;
    load.fail_on_read=1;tick_paths();
    require(state.calls==skipped,"unavailable load marker did not stop the Scene path copy");
    tick_paths();tick_paths();
    require(run("return table.concat(path_loads,','),fdk.cancel_timer(paths_token)")==
            "tree,tree,scene_changed,tree,absent,absent,read_failed,absent\ttrue",
            "hierarchy compared across same-identifier loads");
    state.mode=0;load={};
    const auto after_cancel=state.calls;tick_paths();
    require(state.calls==after_cancel,"cancelled Scene path observer sampled again");
    scene.name="entry";
    require(run(R"lua(
        local original=fdk.invoke
        local matrix=string.pack('<I2I2I2I2',1,1,1,0)
        local classes=string.pack('<I4c128I4c128',2,'Alpha',1,'Beta')
        fdk.invoke=function(name,...)
            local actors,scenes,nodes=original(name)
            if select('#',...)==0 then return actors,scenes,nodes end
            assert(name=='engine.scene_tree' and select('#',...)==1 and (...)==true)
            return actors,scenes,nodes,classes,matrix
        end
        local nodes=fdk.scene_tree_snapshot(true).nodes
        assert(nodes[1].classes[2].class_name=='Beta' and nodes[2].classes[1].count==1 and #nodes[2].classes==1)
        assert(fdk.scene_tree_snapshot(false).nodes[1].classes==nil)
        for _,bad in ipairs({'',string.pack('<I2I2I2I2',1,0,1,1),string.pack('<I2I2I2I2',2,0,1,0)}) do
            matrix=bad
            assert(not pcall(fdk.scene_tree_snapshot,true))
        end
        fdk.invoke=original
        return true
    )lua")=="true","node class records, legacy shape and inconsistent class totals");
    require(run(R"lua(
        local original=fdk.invoke
        assert(fdk.binding_kind('engine.scene_tree_groups')~='typed')
        assert(not pcall(fdk.scene_tree_snapshot,false,true))
        assert(not pcall(fdk.scene_tree_snapshot,false,'members'))
        local groups=string.pack('<I4I4',2,0)
        local members=string.pack('<I4I4',3,0)
        local matrix=string.pack('<I2I2I2I2',1,1,1,0)
        local classes=string.pack('<I4c128I4c128',2,'Alpha',1,'Beta')
        fdk.invoke=function(name,...)
            local actors,scenes,nodes=original('engine.scene_tree')
            if name=='engine.scene_tree' then return actors,scenes,nodes end
            assert(name=='engine.scene_tree_groups' or name=='engine.scene_tree_group_members')
            if actors==nil then return nil end
            local values={actors,scenes,nodes}
            if select('#',...)~=0 then
                assert(select('#',...)==1 and (...)==true)
                values[4],values[5]=classes,matrix
            end
            values[#values+1]=groups
            if name=='engine.scene_tree_group_members' then values[#values+1]=members end
            return table.unpack(values)
        end
        local grouped=fdk.scene_tree_snapshot(nil,true)
        assert(grouped.nodes[1].actor_group_count==2 and grouped.nodes[2].actor_group_count==0)
        assert(grouped.actor_count==3 and grouped.nodes[1].actor_count==2 and grouped.nodes[1].classes==nil and not grouped.atomic)
        local both=fdk.scene_tree_snapshot(true,true)
        assert(both.nodes[1].actor_group_count==2 and both.nodes[2].classes[1].count==1)
        assert(both.nodes[1].actor_group_member_counts==nil)
        local typed=fdk.scene_tree_snapshot(true,'members')
        assert(typed.actor_count==3 and typed.nodes[1].actor_count==2 and #typed.nodes[1].classes==2)
        assert(typed.nodes[1].actor_group_member_counts[1]==3 and typed.nodes[1].actor_group_member_counts[2]==0)
        assert(#typed.nodes[2].actor_group_member_counts==0)
        typed.nodes[1].actor_group_member_counts[1]=90
        assert(fdk.scene_tree_snapshot(nil,'members').nodes[1].actor_group_member_counts[1]==3)
        assert(fdk.scene_tree_snapshot(false,false).nodes[1].actor_group_count==nil)
        grouped.nodes[1].actor_group_count=99
        assert(fdk.scene_tree_snapshot(false,true).nodes[1].actor_group_count==2)
        for _,bad in ipairs({'',string.pack('<I4',2),string.pack('<I4I4',4097,0),string.pack('<I4I4',4096,1),false}) do
            groups=bad
            assert(not pcall(fdk.scene_tree_snapshot,false,true))
        end
        groups=string.pack('<I4I4',2,0)
        for _,bad in ipairs({'',string.pack('<I4',3),string.pack('<I4I4',4096,1),false}) do
            members=bad
            assert(not pcall(fdk.scene_tree_snapshot,true,'members'))
        end
        groups=string.pack('<I4I4',0,0)
        members=''
        assert(#fdk.scene_tree_snapshot(false,'members').nodes[1].actor_group_member_counts==0)
        assert(not pcall(fdk.scene_tree_snapshot,false,1))
        assert(not pcall(fdk.scene_tree_snapshot,false,'typed'))
        assert(not pcall(fdk.scene_tree_snapshot,false,true,true))
        fdk.invoke=original
        return true
    )lua")=="true","Scene group count selection, ownership, compatibility and bounds");
    require(run(R"lua(
        local binding='engine.nordics_boss_actor'
        local sample=fdk.nordics_boss_actor_snapshot
        assert(not pcall(sample))
        local kind,invoke=fdk.binding_kind,fdk.invoke
        fdk.binding_kind=function(name) return name==binding and 'typed' or kind(name) end
        local mode='present'
        fdk.invoke=function(name,...)
            assert(name==binding and select('#',...)==0)
            if mode=='present' then return true end
            if mode=='empty' then return false end
            if mode=='absent' then return nil end
            if mode=='extra' then return true,nil end
            return 1
        end
        local copy=sample()
        assert(copy.present and copy.atomic==false)
        copy.present=false
        assert(sample().present and not pcall(sample,nil))
        mode='empty';assert(sample().present==false)
        mode='absent';assert(sample()==nil)
        mode='extra';assert(not pcall(sample))
        mode='number';assert(not pcall(sample))
        fdk.binding_kind,fdk.invoke=kind,invoke
        return true
    )lua")=="true","Nordics boss Actor owned projection, checked absence and typed binding");
    for(const auto &bad:{child+child,root+root,root+tree_node(2,1,"Self"),root+tree_node(1,0,"Child"),root+tree_node(1,1,"Bad\n"),root}) {
        state.bytes=bad;require(run("return pcall(fdk.scene_tree_snapshot)").starts_with("false\t"),"malformed Scene tree accepted");
    }
    state.mode=1;require(run("return fdk.scene_tree_snapshot()")=="nil","Scene tree absence");
    state.mode=0;state.bytes=valid;
    require(run("held=fdk.scene_inventory_snapshot();return held.actor_count,held.scene_count,#held.classes,held.classes[1].class_name,held.classes[1].count,held.atomic")=="3\t2\t2\t.?AVAlpha@fdk@@\t2\tfalse","inventory copied class counts");
    require(run("held.classes[1].count=999;local fresh=fdk.scene_inventory_snapshot();return fresh.classes[1].count,held==fresh,held.classes==fresh.classes")=="2\tfalse\tfalse","inventory nested copy independence");
    const int calls=state.calls;require(run("return pcall(fdk.scene_inventory_snapshot,1)").starts_with("false\t") && state.calls==calls,"inventory extra argument reached native");
    state.mode=1;require(run("return fdk.scene_inventory_snapshot()")=="nil","inventory absent");
    for(const int mode:{2,3,4,5}){state.mode=mode;require(run("return pcall(fdk.scene_inventory_snapshot)").starts_with("false\t"),"inventory malformed arity/type accepted");}
    state.mode=0;
    const std::vector<std::string> bad{valid.substr(1),row(0,".?AVAlpha@fdk@@")+row(3,".?AVBeta@fdk@@"),row(3,std::string(128,'x')),row(3,"bad\n"),row(1,".?AVBeta@fdk@@")+row(2,".?AVAlpha@fdk@@"),row(1,".?AVAlpha@fdk@@")+row(2,".?AVAlpha@fdk@@"),row(2,".?AVAlpha@fdk@@")};
    for(const auto &bytes:bad){state.bytes=bytes;require(run("return pcall(fdk.scene_inventory_snapshot)").starts_with("false\t"),"inventory malformed packed data accepted");}
    state.bytes=row(3,".?AVAlpha@fdk@@");state.bytes[131]='x';require(run("return pcall(fdk.scene_inventory_snapshot)").starts_with("false\t"),"inventory nonzero class padding");
    state.bytes.clear();state.actors=0;state.scenes=1;require(run("local s=fdk.scene_inventory_snapshot();return s.actor_count,s.scene_count,#s.classes")=="0\t1\t0","inventory available empty");
    state.scenes=0;require(run("return pcall(fdk.scene_inventory_snapshot)").starts_with("false\t"),"inventory invalid Scene count");

    state.scenes=2;state.actors=8192;state.bytes=row(8192,"Alpha");
    require(run("return fdk.scene_inventory_snapshot().classes[1].count")=="8192","large inventory class total");
    state.scenes=1;
    require(run("return pcall(fdk.scene_inventory_snapshot)").starts_with("false\t"),"impossible single Scene count");
    state.scenes=3;state.actors=8193;state.bytes=row(8193,"Alpha");
    require(run("return pcall(fdk.scene_inventory_snapshot)").starts_with("false\t"),"oversized inventory");
    state.scenes=2;state.actors=8192;state.bytes=tree_node(0,4096,"Root")+tree_node(1,4096,"Child");
    require(run(R"lua(
        local invoke=fdk.invoke
        fdk.invoke=function(name,...)
            local actors,scenes,tree=invoke('engine.scene_tree')
            if name=='engine.scene_tree' then
                return actors,scenes,tree,string.pack('<I4c128',8192,'Alpha'),string.pack('<I2I2',4096,4096)
            end
            return actors,scenes,tree,string.pack('<I4I4',0,0)
        end
        local copy=fdk.scene_tree_snapshot(true)
        assert(copy.actor_count==8192 and copy.nodes[2].classes[1].count==4096)
        assert(not pcall(fdk.scene_tree_snapshot,false,true))
        fdk.invoke=invoke
        return true
    )lua")=="true","large tree class matrix and unchanged grouped bound");
    state.bytes=tree_node(0,4095,"Root")+tree_node(1,4097,"Child");
    require(run("return pcall(fdk.scene_tree_snapshot)").starts_with("false\t"),"oversized direct node");
    state.scenes=2;state.actors=3;state.bytes=valid;
    run("events={};token=fdk.observe_scene_actor_class('.?AVAlpha@fdk@@',.01,function(current,previous,initial) "
        "events[#events+1]={current and current.count or -1,previous and previous.count or -1,initial,"
        "current and current.scene_value or 'absent'};if current then current.count=999 end;"
        "if previous then previous.count=998 end end)");
    auto tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"Actor class observer tick");};
    scene.transition=true;tick();scene.transition=false;
    require(run("return #events")=="0","Scene drift emitted a class observation");
    tick();tick();
    require(run("return #events,events[1][1],events[1][3],events[1][4]")=="1\t2\ttrue\tentry","initial owned Actor class observation");
    state.bytes=row(3,".?AVBeta@fdk@@");tick();
    scene.name="next";tick();
    state.mode=1;tick();
    require(run("return #events,events[2][1],events[2][2],events[3][4],events[4][1],events[4][2]")==
        "4\t0\t2\tnext\t-1\t0","class count, empty class, Scene change or absence differs");
    require(run("return fdk.cancel_timer(token),fdk.cancel_timer(token)")=="true\tfalse","Actor class cancellation");
    const auto reads=state.calls;
    tick();require(state.calls==reads,"cancelled Actor class observer read the Scene");
    require(run("return pcall(fdk.observe_scene_actor_class,string.char(0),.01,function()end)").starts_with("false\t"),
        "malformed Actor class filter accepted");
    run("failing=fdk.observe_scene_actor_class('fixture',.01,function()error('fixture callback')end)");tick();
    require(run("return fdk.cancel_timer(failing)")=="false","failed Actor class callback was not cancelled");

    require(run("local names=fdk.scene_actor_class_ancestry('.?AVBeta@fdk@@'); names[2]='changed'; "
        "return #names,fdk.scene_actor_class_ancestry('.?AVBeta@fdk@@')[2],fdk.scene_actor_class_ancestry('unlisted')")==
        "3\t.?AVAlpha@fdk@@\tnil","Actor ancestry must be copied and distinguish unlisted classes");
    for(const char *bad:{"wrong-leaf\n.?AVActor@fdk@@",".?AVBeta@fdk@@\n\n.?AVActor@fdk@@",
        ".?AVBeta@fdk@@\n.?AVBeta@fdk@@\n.?AVActor@fdk@@",".?AVBeta@fdk@@\nwrong-root"}) {
        malformed_ancestry=bad;
        require(run("return pcall(fdk.scene_actor_class_ancestry,'.?AVBeta@fdk@@')").starts_with("false\t"),
                "malformed Actor ancestry accepted");
    }
    malformed_ancestry.clear();state.mode=0;state.bytes=valid;
    run("derived=fdk.observe_scene_actor_class('.?AVAlpha@fdk@@',.01,function(current) derived_count=current.count end,true);"
        "exact=fdk.observe_scene_actor_class('.?AVAlpha@fdk@@',.01,function(current) exact_count=current.count end,false)");
    tick();
    require(run("return derived_count,exact_count,fdk.cancel_timer(derived),fdk.cancel_timer(exact)")==
        "3\t2\ttrue\ttrue","derived Scene observer did not combine exact and descendant class counts");

    require(run("name=string.char(129,255);class='.?AVAlpha@fdk@@';local r=fdk.scene_actor_name_count(1,name,class);"
                "return r.count,r.scene_count,r.slot,r.stored_name==name,r.class_name==class,r.atomic")==
            "1\t2\t1\ttrue\ttrue\tfalse","copied stored-name count differs");
    const auto name_reads=names.calls;
    require(run("return pcall(fdk.scene_actor_name_count,0,name,class)").starts_with("false\t") &&
            run("return pcall(fdk.scene_actor_name_count,1,string.char(0),class)").starts_with("false\t") &&
            names.calls==name_reads,"invalid Actor name selection reached native");
    names.matches=4097;
    require(run("return pcall(fdk.scene_actor_name_count,1,name,class)").starts_with("false\t"),
        "Actor name count exceeded the bounded collection");
    names.matches=1;
    run("name_events={};name_token=fdk.observe_scene_actor_name_count(1,name,.01,function(current,previous,initial) "
        "name_events[#name_events+1]={current and current.count or -1,previous and previous.count or -1,initial,"
        "current and current.scene_value or 'absent'};if current then current.count=99 end end,class)");
    scene.transition=true;tick();scene.transition=false;
    require(run("return #name_events")=="0","drifting Scene emitted a name count");
    tick();tick();
    names.matches=0;tick();
    scene.name="other";tick();
    names.absent=true;tick();
    require(run("return #name_events,name_events[1][1],name_events[1][3],name_events[2][1],name_events[2][2],"
                "name_events[3][4],name_events[4][1]")=="4\t1\ttrue\t0\t1\tother\t-1",
        "name-count callback drift, count, empty result, Scene change or absence differs");
    require(run("return fdk.cancel_timer(name_token),fdk.cancel_timer(name_token)")=="true\tfalse","Actor name observer cancellation");
    const auto cancelled_reads=names.calls;
    tick();
    require(names.calls==cancelled_reads,"cancelled Actor name observer read the Scene");

    names.absent=false;
    run(R"lua(
        count_loads={classes=0,names=0}
        local function count(which)
            return function(current,previous,initial)
                assert(initial and not previous and current and current.sequence==nil)
                count_loads[which]=count_loads[which]+1
            end
        end
        class_token=fdk.observe_scene_actor_class(class,.01,count('classes'))
        name_token=fdk.observe_scene_actor_name_count(1,name,.01,count('names'),class)
    )lua");
    tick();tick();load.sequence=1;tick();tick();
    load.drifting=true;tick();tick();load.drifting=false;tick();
    scene.transition=true;tick();tick();scene.transition=false;tick();tick();
    require(run("return count_loads.classes,count_loads.names,fdk.cancel_timer(class_token),fdk.cancel_timer(name_token)")==
            "4\t4\ttrue\ttrue","Actor counts compared across a load or identifier drift without a handler");

    run("class_token=fdk.observe_scene_actor_class(class,.01,function() count_loads.classes=count_loads.classes+1 end)");
    state.mode=3;load.drifting=true;tick();
    state.mode=0;load.drifting=false;tick();
    state.mode=3;tick();
    require(run("return count_loads.classes,fdk.cancel_timer(class_token)")=="5\tfalse",
            "a load transition must suppress a failed copy, a stable reader error must stop the timer");

    state.mode=0;names.matches=1;
    run(R"lua(
        class_log,name_log={},{}
        local function got(log)
            return function(v,old,initial)
                assert(initial and not old)
                log[#log+1]=v and 'copy' or 'absent'
            end
        end
        local function gap(log) return function(reason) log[#log+1]=reason end end
        class_token=fdk.observe_scene_actor_class(class,.01,got(class_log),true,gap(class_log))
        name_token=fdk.observe_scene_actor_name_count(1,name,.01,got(name_log),class,gap(name_log))
        assert(not pcall(fdk.observe_scene_actor_class,class,.01,print,nil,true))
        assert(not pcall(fdk.observe_scene_actor_name_count,1,name,.01,print,class,42))
        assert(not pcall(fdk.observe_scene_actor_class,class,.01,print,false,print,1))
    )lua");
    tick();state.mode=3;names.matches=4097;tick();tick();
    state.mode=0;names.matches=1;tick();tick();
    scene.transition=true;tick();tick();scene.transition=false;tick();
    load.drifting=true;tick();tick();load.drifting=false;
    state.mode=1;names.absent=true;tick();tick();
    ++load.sequence;tick();tick();
    require(run(R"lua(
        local expected='copy,read_failed,copy,scene_changed,copy,scene_changed,absent,absent'
        assert(table.concat(class_log,',')==expected and table.concat(name_log,',')==expected)
        return fdk.cancel_timer(class_token),fdk.cancel_timer(name_token)
    )lua")=="true\ttrue","class and name count interruption recovery");
    run("failed_gap=fdk.observe_scene_actor_class(class,.01,print,nil,function() error('failed gap') end)");
    state.mode=3;tick();
    require(run("return fdk.cancel_timer(failed_gap)")=="false","failing interruption callback kept its timer");
}
void test_application_timing_copy() {
    Fixture f;f.script("Timing","");f.create();
    struct State {int mode=0,calls=0;std::int64_t counter=0xffffffff;double delta=.125,fps=8;} state;
    auto snapshot=+[](void *user,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &s=*static_cast<State *>(user);++s.calls;if(count)return 1;
        fdkss_value v{};v.type=s.mode==4 ? FDKSS_NUMBER : FDKSS_INTEGER;v.integer=s.counter;
        if(emit(sink,&v))return 1;if(s.mode==1)return 0;
        v.type=FDKSS_NUMBER;v.number=s.delta;if(emit(sink,&v))return 1;
        v.number=s.fps;if(emit(sink,&v))return 1;
        return s.mode==2 ? emit(sink,&v) : 0;
    };
    require(fdkss_register_typed_native(f.runtime,"engine.application_timing",snapshot,&state)==FDKSS_OK && fdkss_start(f.runtime)==FDKSS_OK,"timing setup");
    char result[1024]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Timing",lua,result,sizeof(result))==FDKSS_OK,"timing Lua");return std::string(result);};
    require(run("held=fdk.application_timing_snapshot();return held.update_counter,held.delta_seconds,held.reported_fps")=="4294967295\t0.125\t8.0","timing owned tuple");
    state.counter=0;require(run("local n=fdk.application_timing_snapshot();return held.update_counter,n.update_counter,held==n")=="4294967295\t0\tfalse","timing wrap/held copy");
    const int calls=state.calls;require(run("return pcall(fdk.application_timing_snapshot,1)").starts_with("false\t") && state.calls==calls,"timing extra argument reached native");
    for(const int mode:{1,2,4}){state.mode=mode;require(run("return pcall(fdk.application_timing_snapshot)").starts_with("false\t"),"timing malformed arity/type accepted");}
    state.mode=0;state.counter=-1;require(run("return pcall(fdk.application_timing_snapshot)").starts_with("false\t"),"timing negative counter");
    state.counter=0;state.delta=std::numeric_limits<double>::infinity();require(run("return pcall(fdk.application_timing_snapshot)").starts_with("false\t"),"timing nonfinite step");
    state.delta=0;state.fps=10001;require(run("return pcall(fdk.application_timing_snapshot)").starts_with("false\t"),"timing high FPS");
}
void test_framework_timing_copy() {
    Fixture f;f.script("FrameTiming","");f.create();
    struct State {int mode=0,calls=0;std::array<double,4> values{-0.,.125,.25,2.};std::int64_t next=15,count=16;bool horizon=false;} state;
    auto snapshot=+[](void *user,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &s=*static_cast<State *>(user);++s.calls;if(count)return 1;fdkss_value v{};
        if(s.mode==1)return 0;
        for(unsigned i=0;i<4;++i){v.type=s.mode==4 && i==0?FDKSS_INTEGER:FDKSS_NUMBER;v.number=s.values[i];if(emit(sink,&v))return 1;}
        v.type=FDKSS_INTEGER;v.integer=s.next;if(emit(sink,&v))return 1;v.integer=s.count;if(emit(sink,&v))return 1;
        return s.mode==2?emit(sink,&v):0;
    };
    auto build=+[](void *user,const char *,char *out,size_t capacity)->int {
        const auto &state=*static_cast<State *>(user);
        std::snprintf(out,capacity,"%s",state.horizon?
            "d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b":
            "089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a");
        return 0;
    };
    require(fdkss_register_native(f.runtime,"game.build_sha256",build,&state)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.framework_timing",snapshot,&state)==FDKSS_OK && fdkss_start(f.runtime)==FDKSS_OK,"Framework timing setup");
    char result[1024]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"FrameTiming",lua,result,sizeof(result))==FDKSS_OK,"Framework timing Lua");return std::string(result);};
    require(run("held=fdk.framework_timing_snapshot();return held.scaled_step_seconds,held.history_next,held.history_count,held.atomic,1/held.clamped_step_seconds")=="0.125\t15\t16\tfalse\t-inf","Framework timing tuple/signed zero");
    state.values[1]=.5;require(run("local n=fdk.framework_timing_snapshot();return held.scaled_step_seconds,n.scaled_step_seconds,held==n")=="0.125\t0.5\tfalse","Framework timing owned held tuple");
    const int calls=state.calls;require(run("return pcall(fdk.framework_timing_snapshot,1)").starts_with("false\t") && state.calls==calls,"Framework timing extra argument reached native");
    for(int mode:{1,2,4}){state.mode=mode;require(run("return pcall(fdk.framework_timing_snapshot)").starts_with("false\t"),"Framework timing bad arity/tag accepted");}
    state.mode=0;
    for(double bad:{std::numeric_limits<double>::infinity(),std::numeric_limits<double>::quiet_NaN(),.1,1e100}) {
        state.values[0]=bad;require(run("return pcall(fdk.framework_timing_snapshot)").starts_with("false\t"),"Framework timing invalid float32 accepted");
    }
    state.values[0]=0.;state.next=16;require(run("return pcall(fdk.framework_timing_snapshot)").starts_with("false\t"),"Framework timing invalid ring index");
    state.next=0;state.count=17;require(run("return pcall(fdk.framework_timing_snapshot)").starts_with("false\t"),"Framework timing invalid ring count");
    state.horizon=true;state.next=29;state.count=30;
    require(run("local s=fdk.framework_timing_snapshot();return s.history_next,s.history_count")=="29\t30","Horizon Framework timing ring bounds");
    state.next=30;require(run("return pcall(fdk.framework_timing_snapshot)").starts_with("false\t"),"Horizon invalid ring index");
    state.next=0;state.count=31;require(run("return pcall(fdk.framework_timing_snapshot)").starts_with("false\t"),"Horizon invalid ring count");
    state.horizon=false;state.count=0;state.values[0]=std::bit_cast<double>(std::uint64_t{874}<<52);
#if defined(_WIN32)
    const auto previous_mode=_mm_getcsr();
    for(unsigned mode:{0x1f80u,0x9fc0u}) {
        _mm_setcsr(mode);
#endif
        require(run("local s=fdk.framework_timing_snapshot();return string.format('%x',string.unpack('<I8',string.pack('<d',s.clamped_step_seconds)))")=="36a0000000000000","Framework timing subnormal bits under FP mode");
        require(run("return string.format('%.17g',fdk.framework_timing_snapshot().clamped_step_seconds)")=="1.4012984643248171e-45","Framework timing subnormal decimal under FP mode");
#if defined(_WIN32)
        require((_mm_getcsr()&~0x3fu)==mode,"Framework timing changed FP control mode");
    }
    _mm_setcsr(previous_mode);
#endif
}
void test_current_scene_copy() {
    Fixture f;f.script("Scene","");f.create();
    struct State {std::string kind="path",value="scene/quoted\"path\\x.json";int mode=0,calls=0;} state;
    auto snapshot=+[](void *user,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &s=*static_cast<State *>(user);++s.calls;if(count)return 1;
        fdkss_value v{};
        if(s.mode==3)return 0;
        if(s.mode==1 || s.mode==4){v.type=FDKSS_NIL;if(emit(sink,&v))return 1;if(s.mode==1)return 0;}
        v.type=FDKSS_STRING;v.string=s.kind.data();v.string_size=s.kind.size();if(emit(sink,&v))return 1;
        v.string=s.value.data();v.string_size=s.value.size();if(emit(sink,&v))return 1;
        if(s.mode==2)return emit(sink,&v);
        return 0;
    };
    require(fdkss_register_typed_native(f.runtime,"engine.current_scene",snapshot,&state)==FDKSS_OK &&
            fdkss_start(f.runtime)==FDKSS_OK,"scene copy setup");
    char result[2048]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Scene",lua,result,sizeof(result))==FDKSS_OK,"scene copy Lua");return std::string(result);};
    require(run("held=fdk.current_scene_snapshot();return held.kind,held.value,held.atomic")=="path\tscene/quoted\"path\\x.json\tfalse","scene owned string shape");
    require(run("return pcall(fdk.observe_current_scene,.01,function()end,function()end)").starts_with("false\t"),
            "stored Scene recovery accepted a missing load marker");
    require(run("return pcall(fdk.observe_scene_actor_class,'fixture',.01,function()end)").starts_with("false\t"),
            "Actor class timer accepted a missing typed inventory binding");
    require(run("local scene=fdk.scene_identity();return scene.kind,scene.value,scene.atomic")==
        "path\tscene/quoted\"path\\x.json\tfalse","portable scene path changed");
    state.value="scene/new.json";
    require(run("local fresh=fdk.current_scene_snapshot();return held.value,fresh.value,held==fresh")=="scene/quoted\"path\\x.json\tscene/new.json\tfalse","scene held copy changed");
    const int calls=state.calls;
    require(run("return pcall(fdk.current_scene_snapshot,1)").starts_with("false\t") && state.calls==calls,"scene extra argument reached native");
    state.mode=1;require(run("return fdk.current_scene_snapshot()")=="nil","scene absent result");
    for(const int mode:{2,3,4}){state.mode=mode;require(run("return pcall(fdk.current_scene_snapshot)").starts_with("false\t"),"scene malformed arity accepted");}
    state.mode=0;state.kind="name";state.value.assign(31,'x');
    require(run("return #fdk.current_scene_snapshot().value")=="31","scene name bound");
    require(run("local scene=fdk.scene_identity();return scene.kind,#scene.value")=="name\t31","portable scene name changed");
    state.value.push_back('x');require(run("return pcall(fdk.current_scene_snapshot)").starts_with("false\t"),"scene long name accepted");
    state.kind="path";state.value.assign(255,'x');require(run("return #fdk.current_scene_snapshot().value")=="255","scene path bound");
    for(const auto &value:{std::string(256,'x'),std::string(),std::string("a\0b",3),std::string("a\nb"),std::string(1,char(128))}){
        state.value=value;require(run("return pcall(fdk.current_scene_snapshot)").starts_with("false\t"),"scene malformed string accepted");
    }
    state.kind="unknown";state.value="valid";require(run("return pcall(fdk.current_scene_snapshot)").starts_with("false\t"),"scene unknown representation accepted");
    state.kind="name";state.value="first";state.mode=1;
    run("events={};token=fdk.observe_current_scene(.01,function(new,old,initial) events[#events+1]={new and new.value or 'absent',old and old.value or 'absent',initial};if new then new.value='mutated' end;if old then old.value='mutated-old' end end)");
    auto tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"scene observer tick");};
    tick();tick();state.mode=0;tick();tick();state.value="second";tick();state.mode=1;tick();
    require(run("return #events,events[1][1],events[1][3],events[2][1],events[3][2],events[4][1],events[4][2]")=="4\tabsent\ttrue\tfirst\tfirst\tabsent\tsecond","scene observer copies/change/removal");
    require(run("return fdk.cancel_timer(token)")=="true","scene observer cancellation");state.mode=0;tick();
    require(run("return #events")=="4","cancelled scene observer ran");
    require(fdkss_reload(f.runtime,"Scene")==FDKSS_OK,"scene reload");
    require(run("return held,events")=="nil\tnil","scene globals survived reload");
}
void test_current_scene_recovery() {
    Fixture f;
    f.script("Scene", "");
    f.create();
    SceneLoadFixture load;
    struct State {
        std::string name = "first";
        bool absent = false, fail = false;
        unsigned reads = 0;
    } scene;
    auto snapshot = +[](void *user, const fdkss_value *, size_t count, fdkss_result_fn emit,
                        void *sink, char *, size_t) -> int {
        auto &s = *static_cast<State *>(user);
        ++s.reads;
        if (count || s.fail) return 1;
        fdkss_value v{};
        if (s.absent) return emit(sink, &v);
        v.type = FDKSS_STRING;
        v.string = "name"; v.string_size = 4;
        if (emit(sink, &v)) return 1;
        v.string = s.name.data(); v.string_size = s.name.size();
        return emit(sink, &v);
    };
    auto capabilities = +[](void *, const char *, char *out, size_t capacity) -> int {
        const int n = std::snprintf(out, capacity, R"({"current_scene":true})");
        return n < 0 || static_cast<size_t>(n) >= capacity;
    };
    require(fdkss_register_typed_native(f.runtime, "engine.current_scene", snapshot, &scene) == FDKSS_OK &&
            fdkss_register_typed_native(f.runtime, "engine.scene_load", SceneLoadFixture::read, &load) == FDKSS_OK &&
            fdkss_register_native(f.runtime, "game.capabilities", capabilities, nullptr) == FDKSS_OK &&
            fdkss_start(f.runtime) == FDKSS_OK, "stored Scene recovery setup");
    char result[2048]{};
    auto run = [&](const char *lua) {
        require(fdkss_execute(f.runtime, "Scene", lua, result, sizeof(result)) == FDKSS_OK, "stored Scene recovery Lua");
        return std::string(result);
    };
    auto tick = [&] { require(fdkss_tick(f.runtime, .25) == FDKSS_OK, "stored Scene recovery tick"); };
    run(R"lua(
        local watch=fdk.observe_current_scene
        local function noop() end
        assert(not pcall(watch,.25,noop,false))
        assert(not pcall(watch,.25,noop,noop,nil))
        assert(not pcall(watch,.25,nil,noop))
        assert(not pcall(watch,0/0,noop,noop))
        events={}
        function note(event) events[#events+1]=event end
        token=watch(.25,function(value,old,initial)
            note(table.concat({value and value.value or '-',old and old.value or '-',tostring(initial)},'/'))
            if value then value.value='edited' end
            if old then old.value='edited-old' end
        end,note)
        legacy=watch(.25,function() legacy_calls=(legacy_calls or 0)+1 end)
    )lua");
    require(!scene.reads, "stored Scene observer read during registration");
    scene.fail = true; tick(); tick();
    require(run("return table.concat(events),legacy_calls,fdk.cancel_timer(legacy)") == "read_failed\tnil\tfalse",
            "first refusal must interrupt once and cancel the legacy timer");
    scene.fail = false; tick(); tick();
    scene.name = "second"; tick();
    scene.absent = true; tick(); tick();
    require(run("return table.concat(events,',')") == "read_failed,first/-/true,second/first/false,-/second/false",
            "stored Scene fresh copy, change, or absence");
    load.sequence = 1; load.succeeded = false; tick();
    scene.absent = false; tick();
    ++load.sequence; tick(); tick();
    require(run("return table.concat(events,',',5)") == "-/-/true,second/-/false,second/-/true",
            "failed load, repeated absence or same name did not restart the comparison");
    load.drifting = true; tick(); tick();
    load.drifting = false; tick();
    load.fail_on_read = 1; tick();
    load.fail_on_read = 2; tick();
    tick();
    scene.name.clear(); tick();
    scene.absent = true; tick();
    require(run("return table.concat(events,',',8)") ==
            "scene_changed,second/-/true,read_failed,second/-/true,read_failed,-/-/true",
            "drift, marker errors, malformed identifier or verified empty recovery");
    require(run("return fdk.cancel_timer(token), fdk.cancel_timer(token)") == "true\tfalse", "recovery cancel");
    auto reads = scene.reads;
    tick();
    require(scene.reads == reads, "cancelled observer read again");
    run("bad=fdk.observe_current_scene(.25,function() error('bad value') end,note)");
    tick();
    require(run("return fdk.cancel_timer(bad),#events") == "false\t13", "value callback failure was swallowed");
    run("bad=fdk.observe_current_scene(.25,note,function() error('bad gap') end)");
    scene.fail = true; tick();
    require(run("return fdk.cancel_timer(bad)") == "false", "gap callback failure was swallowed");
    run("pending=fdk.observe_current_scene(.25,note,note)");
    tick();
    reads = scene.reads;
    require(fdkss_reload(f.runtime, "Scene") == FDKSS_OK, "reload during a stored Scene interruption");
    tick();
    require(scene.reads == reads, "interrupted timer survived reload");

    // Run the shipped example against the same typed readers.
    std::ifstream example(FDKSS_CURRENT_SCENE_OBSERVER, std::ios::binary);
    require(example.good(), "open CurrentSceneObserver");
    const std::string source{std::istreambuf_iterator<char>(example), std::istreambuf_iterator<char>()};
    f.script("Scene", source.c_str());
    require(fdkss_reload(f.runtime, "Scene") == FDKSS_OK, "reload CurrentSceneObserver");
    auto status = [&] {
        return run("local s=fdk.decode_json(current_scene_observer_status());"
                   "return s.observations,s.interruptions,s.interrupted,"
                   "s.snapshot==fdk.json_null and '-' or s.snapshot.value");
    };
    require(status() == "0\t0\tfalse\t-", "example invented a startup observation");
    scene.fail = false; scene.absent = false; scene.name = "field"; tick();
    require(status() == "1\t0\tfalse\tfield", "example failed to publish the first copy");
    scene.fail = true; tick(); tick();
    require(status() == "1\t1\ttrue\t-", "example returned a stale copy or counted consecutive failures");
    scene.fail = false; tick();
    require(status() == "2\t1\tfalse\tfield", "example failed to resume on the same identifier");
    scene.absent = true; tick();
    require(status() == "3\t1\tfalse\t-", "example confused absence with an interrupted copy");
    require(fdkss_reload(f.runtime, "Scene") == FDKSS_OK && status() == "0\t0\tfalse\t-" &&
            f.matches("Scene:CurrentSceneObserver stopped") == 1, "example failed to stop or reset on reload");
}

void test_sky_scene_identity() {
    struct State { std::string id = "mp0000"; bool absent = false, invalid_count = false; unsigned reads = 0; } state;
    Fixture f;
    f.script("Sky", ""); f.create();
    auto property = +[](void *user, const fdkss_value *args, size_t count, fdkss_result_fn emit,
                        void *sink, char *, size_t) -> int {
        auto &state = *static_cast<State *>(user);
        ++state.reads;
        require(count == 2 && args[0].type == FDKSS_STRING && args[1].type == FDKSS_STRING &&
            std::string_view(args[0].string, args[0].string_size) == "scene" &&
            std::string_view(args[1].string, args[1].string_size) == "map_id", "portable scene read used a different field");
        if (state.invalid_count) return 0;
        fdkss_value result{};
        if (!state.absent)
            result = {.type=FDKSS_STRING, .string=state.id.data(), .string_size=state.id.size()};
        return emit(sink, &result);
    };
    require(fdkss_register_typed_native(f.runtime, "engine.get", property, &state) == FDKSS_OK &&
        fdkss_register_typed_native(f.runtime, "engine.property_schema", typed_throw, nullptr) == FDKSS_OK &&
        fdkss_start(f.runtime) == FDKSS_OK, "Sky scene identity setup");
    char result[512]{};
    auto run = [&](const char *code) {
        require(fdkss_execute(f.runtime,"Sky",code,result,sizeof(result)) == FDKSS_OK, "Sky scene identity Lua failed");
        return std::string(result);
    };
    require(run("return pcall(fdk.observe_current_scene,.01,function()end,function()end)").starts_with("false\t") &&
            state.reads == 0, "stored Scene recovery accepted the Sky map reader");
    require(run("held=fdk.scene_identity();return held.kind,held.value,held.atomic")=="map_id\tmp0000\tfalse", "Sky map identity");
    run("calls={};token=fdk.observe_scene_identity(.01,function(a,b,initial) "
        "calls[#calls+1]=table.concat({a and a.value or 'absent',b and b.value or 'absent',tostring(initial)},'/');"
        "if a then a.value='copy' end end)");
    auto tick = [&] { require(fdkss_tick(f.runtime,.02) == FDKSS_OK, "Sky scene observer tick failed"); };
    tick(); tick();
    state.id = "mp2000"; tick();
    state.absent = true; tick();
    require(run("return held.value,#calls,calls[1],calls[2],calls[3]")==
        "mp0000\t3\tmp0000/absent/true\tmp2000/mp0000/false\tabsent/mp2000/false", "portable scene samples or owned copies differ");
    require(run("return fdk.cancel_timer(token),fdk.scene_identity()")=="true\tnil", "Sky absence or cancel result");
    const auto reads = state.reads;
    require(run("return pcall(fdk.scene_identity,nil)").starts_with("false\t") && state.reads == reads,
        "extra scene identity argument reached native");
    state.absent = false; state.id = "";
    require(run("return fdk.scene_identity()")=="nil", "empty stored Sky ID was exposed");
    state.id.assign(32, 'x');
    require(run("return pcall(fdk.scene_identity)").starts_with("false\t"), "overlong stored Sky ID accepted");
    state.id.assign("abc\x01");
    require(run("return pcall(fdk.scene_identity)").starts_with("false\t"), "control byte in stored Sky ID accepted");
    state.invalid_count = true;
    require(run("return pcall(fdk.scene_identity)").starts_with("false\t"), "malformed native map result accepted");
}
void test_script_job_observation() {
    struct State { unsigned polls=0; int mode=0; std::vector<std::int64_t> ids; bool discarded=false; } source;
    Fixture f; f.script("Jobs",""); f.create();
    auto result = +[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &state=*static_cast<State *>(user);
        require(count==1 && args[0].type==FDKSS_INTEGER,"wrong job observation signature");
        ++state.polls;
        fdkss_value empty{};
        if (args[0].integer!=1 || state.discarded) return emit(sink,&empty);
        constexpr const char *names[]{"queued","running","complete","cancelled","failed","complete"};
        const auto text=[](const char *s){return fdkss_value{.type=FDKSS_STRING,.string=s,.string_size=std::strlen(s)};};
        const auto status=text(names[state.mode]);
        const fdkss_value value=state.mode==2 ? fdkss_value{.type=FDKSS_INTEGER,.integer=210} : empty;
        const fdkss_value slices{.type=FDKSS_INTEGER,.integer=state.mode==0 ? 0 : 7};
        const auto failure=text(state.mode==4 ? "controlled failure" : "");
        return emit(sink,&status) || emit(sink,&value) || emit(sink,&slices) ||
            (state.mode!=5 && emit(sink,&failure));
    };
    auto cancel = +[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &state=*static_cast<State *>(user);
        require(count==1 && args[0].type==FDKSS_INTEGER,"wrong job cancellation signature");
        const bool owned=args[0].integer==1 && (state.mode==0 || state.mode==1);
        if(owned)state.mode=3;
        fdkss_value value{.type=FDKSS_BOOLEAN,.boolean=owned};
        return emit(sink,&value);
    };
    auto ids = +[](void *user,const fdkss_value *,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        require(count==0,"job ID list requires no arguments");
        for (auto id : static_cast<const State *>(user)->ids) {
            fdkss_value value{.type=FDKSS_INTEGER,.integer=id};
            if (emit(sink,&value)) return 1;
        }
        return 0;
    };
    auto discard = +[](void *user,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto &state=*static_cast<State *>(user);
        require(count==1 && args[0].type==FDKSS_INTEGER,"wrong job result discard signature");
        const bool erased=args[0].integer==1 && state.mode>=2 && !state.discarded;
        if(erased) state.discarded=true;
        fdkss_value value{.type=FDKSS_BOOLEAN,.boolean=erased};
        return emit(sink,&value);
    };
    auto preview = +[](void *,const fdkss_value *args,size_t count,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        require(count>=2 && args[0].type==FDKSS_STRING && args[0].string_size==3 && args[0].string[1]=='\0' &&
            args[1].type==FDKSS_STRING,"preview did not receive binary input and function");
        const std::string_view name(args[1].string,args[1].string_size);
        fdkss_value value{};
        const char *mode="pure";
        if(name=="Wait") {
            require(count==4 && args[2].type==FDKSS_NIL && args[3].integer==91,"preview did not preserve position of nil");
            value.type=FDKSS_INTEGER;value.integer=47;mode="private-wait";
        } else if(name=="Timer") {
            value.type=FDKSS_NUMBER;value.number=0.;mode="private-timer-read";
        } else if(name=="Invalid") mode="unsupported";
        if(emit(sink,&value))return 1;
        value.type=FDKSS_STRING;value.string=mode;value.string_size=std::strlen(mode);
        return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"engine.vm_job_result",result,&source)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.vm_job_cancel",cancel,&source)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.vm_job_ids",ids,&source)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.vm_job_discard",discard,&source)==FDKSS_OK &&
        fdkss_register_typed_native(f.runtime,"engine.script_compiled_job_preview",preview,nullptr)==FDKSS_OK &&
        fdkss_start(f.runtime)==FDKSS_OK,"script job observation setup");
    char output[512]{};
    auto run=[&](const char *lua){require(fdkss_execute(f.runtime,"Jobs",lua,output,sizeof(output))==FDKSS_OK,"job Lua");return std::string(output);};
    auto tick=[&]{require(fdkss_tick(f.runtime,.02)==FDKSS_OK,"job watcher tick");};
    require(run("return #fdk.script_job_ids()") == "0","empty job ID list");
    source.ids={1,3,44};
    require(run("local ids=fdk.script_job_ids();ids[1]=999;return table.concat(fdk.script_job_ids(),',')")=="1,3,44",
            "job IDs must be independent copies in submission order");
    for (const auto &bad : {std::vector<std::int64_t>{0},std::vector<std::int64_t>{2,1},std::vector<std::int64_t>{3,3},
                            std::vector<std::int64_t>(25,1)}) {
        source.ids=bad;
        require(run("return pcall(fdk.script_job_ids)").starts_with("false\t"),"invalid copied job IDs accepted");
    }
    require(run("return pcall(fdk.script_job_ids,1)").starts_with("false\t"),"job ID list accepted an argument");
    require(run(R"lua(local p=fdk.preview_compiled_job('a\0b','Wait',nil,91);return p.result,p.mode)lua")=="47\tprivate-wait",
        "preview dropped binary bytes, a variadic argument or wait mode");
    require(run(R"lua(local a=fdk.preview_compiled_job('a\0b','Empty');local b=fdk.preview_compiled_job('a\0b','Timer');
        return a.result,a.mode,b.mode,math.type(b.result))lua")=="nil\tpure\tprivate-timer-read\tfloat","preview result kind");
    require(run(R"lua(return pcall(fdk.preview_compiled_job,'a\0b','Invalid'))lua").starts_with("false\t"),"preview mode guard");
    require(run("local j=fdk.script_job_result(1);return j.status,j.slices,j.result,j.failure")=="queued\t0\tnil\t",
        "queued job status");
    run("events={};token=fdk.on_script_job_complete(1,.01,function(j)events[#events+1]=j;j.slices=-1 end)");
    tick();
    source.mode=1;tick();
    require(run("return #events,fdk.script_job_result(1).status")=="0\trunning","pending job called completion");
    source.mode=2;tick();tick();
    require(run("return #events,events[1].status,events[1].result,fdk.script_job_result(1).slices,fdk.cancel_timer(token)")==
        "1\tcomplete\t210\t7\tfalse","completed job delivered more than one copy or altered native state");
    require(run("return pcall(fdk.discard_script_job_result,0),pcall(fdk.discard_script_job_result,1,2) and true or false")==
        "false\tfalse" && !source.discarded,"malformed job result discard reached the native binding");
    require(run("local held=fdk.script_job_result(1);return fdk.discard_script_job_result(2),"
                "fdk.discard_script_job_result(1),fdk.discard_script_job_result(1),fdk.script_job_result(1),held.result")==
        "false\ttrue\tfalse\tnil\t210","discard crossed ownership, repeated or changed a copied result");
    source.discarded=false;
    source.mode=1;
    run("token=fdk.on_script_job_complete(1,.01,function(j)ended=j.status end)");
    require(run("return fdk.cancel_script_job(2),fdk.cancel_script_job(1),fdk.cancel_script_job(1)")=="false\ttrue\tfalse",
        "cancellation crossed ownership or repeated");
    tick();require(run("return ended")=="cancelled","cancelled result not delivered");
    source.mode=4;
    run("token=fdk.on_script_job_complete(1,.01,function(j)failure=j.failure end)");
    tick();require(run("return failure")=="controlled failure","failed job message not delivered");
    run("token=fdk.on_script_job_complete(2,.01,function(j)absent=j==nil end)");
    tick();require(run("return absent,fdk.script_job_result(2)")=="true\tnil","unavailable job not represented by nil");
    source.mode=5;
    require(run("return pcall(fdk.script_job_result,1)").starts_with("false\t"),"malformed native job tuple accepted");
    const auto polls=source.polls;
    require(run("return pcall(fdk.script_job_result,0),pcall(fdk.on_script_job_complete,1,.001,function() end) and true or false")==
        "false\tfalse" && source.polls==polls,"invalid registration invoked the scheduler");
    run("token=fdk.on_script_job_complete(1,.01,function() error('stale job') end)");
    require(fdkss_reload(f.runtime,"Jobs")==FDKSS_OK,"job observer fixture reload");
    tick();
    require(source.polls==polls && run("return token,events")=="nil\tnil","job observer survived mod reload");
}

void test_native_caller_identity() {
    Fixture f;
    for (const char *name:{"Owner","Other"})
        f.script(name,"fdk.on('test.private',function(s) assert(s=='only'); fdk.log('private event') end)");
    f.create();
    auto identity=+[](void *user,const fdkss_value *,size_t,fdkss_result_fn emit,void *sink,char *,size_t)->int {
        auto *r=static_cast<fdkss_runtime *>(user); const auto id=fdkss_native_caller(r);
        require(id!=0 && !fdkss_mod_alive(r,id),"caller scope/liveness reentry");
        fdkss_value value{}; value.type=FDKSS_INTEGER; value.integer=static_cast<int64_t>(id); return emit(sink,&value);
    };
    require(fdkss_register_typed_native(f.runtime,"test.identity",identity,f.runtime)==FDKSS_OK && fdkss_start(f.runtime)==FDKSS_OK,"identity setup");
    auto get=[&](const char *name) {
        char result[64]{}; require(fdkss_execute(f.runtime,name,"return fdk.invoke('test.identity')",result,sizeof(result))==FDKSS_OK,"identity invoke");
        require(!fdkss_native_caller(f.runtime),"caller scope leaked"); return std::stoull(result);
    };
    const auto old=get("Owner"), other=get("Other");
    const fdkss_value message{.type=FDKSS_STRING,.string="only",.string_size=4};
    require(fdkss_emit_mod_values(f.runtime,old,"test.private",&message,1)==FDKSS_OK &&
            f.matches("Owner:private event")==1 && f.matches("Other:private event")==0,"directed event crossed instances");
    require(fdkss_emit_mod_values(f.runtime,0,"test.private",&message,1)==FDKSS_INVALID_ARGUMENT &&
            fdkss_emit_mod_values(f.runtime,other,"update",nullptr,0)==FDKSS_INVALID_ARGUMENT,"invalid directed event accepted");
    require(old!=other && fdkss_mod_alive(f.runtime,old),"mod identities");
    f.script("Owner","invalid Lua !"); require(fdkss_reload(f.runtime,"Owner")==FDKSS_ERROR,"failed reload");
    require(get("Owner")==old && fdkss_mod_alive(f.runtime,old),"failed reload changed identity");
    f.script("Owner",""); require(fdkss_reload(f.runtime,"Owner")==FDKSS_OK,"identity reload");
    const auto fresh=get("Owner"); require(fresh!=old && !fdkss_mod_alive(f.runtime,old) && fdkss_mod_alive(f.runtime,fresh),"reload identity reuse");
    require(fdkss_emit_mod_values(f.runtime,old,"test.private",&message,1)==FDKSS_INVALID_ARGUMENT,
            "stale event reached replacement");
    require(fdkss_unload(f.runtime,"Owner")==FDKSS_OK && !fdkss_mod_alive(f.runtime,fresh) && fdkss_mod_alive(f.runtime,other),"unload identity");
    bool foreign=false; std::thread worker([&]{foreign=!fdkss_native_caller(f.runtime) && !fdkss_mod_alive(f.runtime,other);}); worker.join();
    require(foreign,"foreign identity access");
}
int main() {
    try {
        test_startup_names();
        test_locked_requirements();
        test_locked_provider_script();
        test_startup_rename();
        test_required_mod_order();
        test_required_mod_failures();
        test_required_mod_replacement();
        test_exact_mod_name();
        test_case_link();
        test_self_reload();
        test_reload_boundaries();
        test_mod_data();
        test_mod_snapshots();
        test_mod_events();
        test_compiled_declarations();
        test_selected_command_observation();
        test_inventory_export();
        test_bound_player_inventory();
        test_field_bookmarks();
        test_bound_player_location();
        test_player_resource_observation();
        test_battle_activity();
        test_battle_mode("turn_battle"); test_battle_mode("wave_battle");
        test_kyoto_combat_hp();
        test_enemy_slot_health();
        test_selector_pose();
        test_lifecycle_and_reload(); test_error_isolation(); test_invalid_inputs(); test_typed_natives(); test_console(); test_typed_events_and_removal(); test_hook_replacements(); test_content_only_mod(); test_script_references(); test_mod_unload(); test_timers(); test_key_bindings(); test_named_object_search(); test_property_schema(); test_inventory_counts(); test_player_journal_history(); test_quartz_bindings(); test_property_snapshot(); test_conditional_time_scale(); test_actor_notifications(); test_class_metadata(); test_command_group_discovery(); test_player_condition_copies(); test_combat_resource_changes(); test_battle_copies(); test_character_model_copy(); test_scene_inventory_copy(); test_scene_actors_copy(); test_scene_load_history_copy(); test_scene_actor_metadata_copy(); test_prepared_slot_resource_edit(); test_integer_character_health(); test_vector_rotation_values(); test_scene_actor_spatial_copy(); test_application_timing_copy(); test_framework_timing_copy(); test_current_scene_copy(); test_current_scene_recovery(); test_sky_scene_identity(); test_script_job_observation(); test_native_caller_identity();
#if defined(FDKSS_NATIVE_V1)
        test_native_plugins();
#endif
        std::cout << "Runtime tests passed\n"; return 0;
    } catch (const std::exception &e) { std::cerr << "FAILED: " << e.what() << '\n'; return 1; }
}
