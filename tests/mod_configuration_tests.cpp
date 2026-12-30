#include <cstdio>
#include <cstdlib>
#include <future>
#include <memory>

#include "lua_json.h"
#include "mod_data.h"

extern "C" {
#include <lualib.h>
}

namespace {
using mod_data::fs::path;

const path &data_directory(lua_State *state) {
    return *static_cast<const path *>(lua_touserdata(state, lua_upvalueindex(1)));
}

template<int (*operation)(lua_State *)>
int run_data_operation(lua_State *state) {
    try {
        return operation(state);
    } catch (const std::exception &error) {
        lua_pushstring(state, error.what());
    }
    return lua_error(state);
}

int create_data(lua_State *state) {
    const char *name = luaL_checkstring(state, 1);
    std::size_t length = 0;
    const char *value = luaL_checklstring(state, 2, &length);
    if (!mod_data::valid_name(name) || length > mod_data::maximum_bytes)
        throw std::runtime_error("Invalid mod data file");
    lua_pushboolean(state, mod_data::create(data_directory(state), name, {value, length}));
    return 1;
}

int read_data(lua_State *state) {
    const char *name = luaL_checkstring(state, 1);
    if (!mod_data::valid_name(name)) throw std::runtime_error("Invalid mod data filename");
    char buffer[mod_data::maximum_bytes + 1];
    const auto length = mod_data::read(data_directory(state), name, buffer);
    if (length) lua_pushlstring(state, buffer, *length);
    else lua_pushnil(state);
    return 1;
}

int list_data(lua_State *state) {
    const auto names = mod_data::filenames(data_directory(state));
    lua_createtable(state, static_cast<int>(names.size()), 0);
    lua_Integer index = 1;
    for (const auto &name : names) {
        lua_pushlstring(state, name.data(), name.size());
        lua_seti(state, -2, index++);
    }
    return 1;
}

struct ScratchDirectory {
    const path directory;

    ~ScratchDirectory() {
        std::error_code ignored;
        mod_data::fs::remove_all(directory, ignored);
    }
};

// Model the order in which a directory iterator can observe temporary
// and final names across consecutive publications.
void test_listing_during_publication(const path &directory) {
    mod_data::fs::create_directory(directory);
    mod_data::ListingBudget budget;
    for (int i = 0; i < 4093; ++i) budget.observe("entry-" + std::to_string(i));
    for (int i = 0; i < 3; ++i) {
        const auto pending = ".pending-" + std::to_string(i) + "-0";
        const auto published = "new-" + std::to_string(i);
        std::ofstream(directory / pending) << "complete";
        budget.observe(pending);
        mod_data::fs::rename(directory / pending, directory / published);
        budget.observe(published);
    }
    budget.verify(directory);
    // A surviving pending name must still consume a real slot.
    std::ofstream(directory / ".pending-1-0") << "unrelated";
    try {
        budget.verify(directory);
    } catch (const std::runtime_error &error) {
        if (std::string_view(error.what()).find("4096") != std::string_view::npos) return;
        throw;
    }
    throw std::runtime_error("discounted a surviving staging file");
}

// Entries excluded from list_data still use a slot in its bounded scan.
// Model a staging directory left behind by an interrupted older writer.
void test_directory_capacity(const path &directory) {
    auto check = [](bool result, const char *message) {
        if (!result) throw std::runtime_error(message);
    };
    const auto pending = directory / ".pending-interrupted";
    mod_data::fs::create_directories(pending);
    std::ofstream(pending / "contents") << "unfinished";
    for (int i = 0; i < 4094; ++i) {
        std::ofstream file(directory / ("other-" + std::to_string(i)));
        check(file.good(), "could not stage capacity check");
    }
    if constexpr (mod_data::publication_slots == 2) {
        bool reserved = false;
        try {
            mod_data::create(directory, "previous", "saved");
        } catch (const std::runtime_error &error) {
            reserved = std::string_view(error.what()).find("two free entries") != std::string_view::npos;
        }
        check(reserved && !mod_data::fs::exists(directory / "previous"), "unsafe hard-link publication");
        check(mod_data::fs::remove(directory / "other-1"), "could not reserve staging space");
    }
    check(mod_data::create(directory, "previous", "saved"), "last safe publication refused");
    if constexpr (mod_data::publication_slots == 2) std::ofstream(directory / "other-1") << "external";
    check(mod_data::filenames(directory).size() == 4095, "unexpected visible count");
    check(!mod_data::create(directory, "previous", "replace"), "duplicate overwrote a full directory");
    bool refused = false;
    try {
        mod_data::create(directory, "extra", "new");
    } catch (const std::runtime_error &error) {
        refused = std::string_view(error.what()).find("4096") != std::string_view::npos;
    }
    check(refused && !mod_data::fs::exists(directory / "extra"), "published past the listing limit");
    check(mod_data::filenames(directory).size() == 4095, "full directory became unreadable");
    std::vector<char> bytes(mod_data::maximum_bytes + 1);
    check(mod_data::read(directory, "previous", bytes.data()) == 5 &&
          std::string_view(bytes.data(), 5) == "saved", "previous data changed");
#if defined(_WIN32)
    // A just-renamed file can still have an open handle with DELETE access.
    const auto handle = CreateFileW((directory / "previous").c_str(), DELETE,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0, nullptr);
    check(handle != INVALID_HANDLE_VALUE, "could not emulate the publisher's rename handle");
    try {
        check(mod_data::read(directory, "previous", bytes.data()) == 5 &&
              std::string_view(bytes.data(), 5) == "saved", "could not read through the rename handle");
    } catch (...) {
        CloseHandle(handle);
        throw;
    }
    CloseHandle(handle);
#endif
    check(mod_data::fs::file_size(pending / "contents") == 10, "modified another writer's staging files");
    // External or older writers can still overfill the directory. Even
    // with a pending name present the listing must refuse a partial view.
    std::ofstream(directory / ".external") << "unrelated";
    refused = false;
    try {
        mod_data::filenames(directory);
    } catch (const std::runtime_error &error) {
        refused = std::string_view(error.what()).find("4096") != std::string_view::npos;
    }
    check(refused && mod_data::fs::remove(directory / ".external"), "oversized directory was truncated");
    check(mod_data::fs::remove(directory / "other-0"), "could not free a slot");
    {
        const mod_data::PublicationGuard held(directory);
        check(static_cast<bool>(held), "could not hold the writer lock");
        // A Windows mutex can be reacquired by its owning thread.
        auto contender = std::async(std::launch::async, [&] {
            check(mod_data::filenames(directory).size() == 4094, "writer prevented reads");
            check(!mod_data::create(directory, "previous", "replace"), "lost duplicate under contention");
            try {
                mod_data::create(directory, "extra", "competing");
            } catch (const std::runtime_error &error) {
                return std::string_view(error.what()).find("busy") != std::string_view::npos;
            }
            return false;
        });
        check(contender.get() && !mod_data::fs::exists(directory / "extra"), "writer bypassed the lock");
    }
    if constexpr (mod_data::publication_slots == 2)
        check(mod_data::fs::remove(directory / "other-1"), "could not free a second slot");
    check(mod_data::create(directory, "extra", "new") &&
          mod_data::filenames(directory).size() == 4096 - mod_data::publication_slots,
          "publication did not recover");
}
}

int main(int argc, char **argv) {
    if (argc != 4) return EXIT_FAILURE;
    const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
    const auto scratch = mod_data::fs::temp_directory_path() / ("fdkss-mod-configuration-" + std::to_string(stamp));
    if (!mod_data::fs::create_directory(scratch)) return EXIT_FAILURE;
    const ScratchDirectory cleanup{scratch};
    try {
        test_listing_during_publication(scratch / "Listing");
        test_directory_capacity(scratch / "Capacity");
    } catch (const std::exception &error) {
        std::fprintf(stderr, "Mod data capacity: %s\n", error.what());
        return EXIT_FAILURE;
    }
    auto data = scratch / "Data";
    std::unique_ptr<lua_State, decltype(&lua_close)> state(luaL_newstate(), lua_close);
    if (!state) return EXIT_FAILURE;
    auto *lua = state.get();
    luaL_openlibs(lua);
    lua_newtable(lua);
    lua_json::install(lua);
    luaL_Reg bindings[] = {
        {"save_new_data", run_data_operation<create_data>},
        {"read_data", run_data_operation<read_data>},
        {"list_data", run_data_operation<list_data>},
        {nullptr, nullptr}
    };
    lua_pushlightuserdata(lua, &data);
    luaL_setfuncs(lua, bindings, 1);
    lua_setglobal(lua, "fdk");
    if (luaL_loadfile(lua, argv[2]) == LUA_OK) {
        lua_pushstring(lua, argv[1]);
        lua_pushstring(lua, argv[3]);
        if (lua_pcall(lua, 2, 0, 0) == LUA_OK) return EXIT_SUCCESS;
    }
    std::fprintf(stderr, "%s\n", lua_tostring(lua, -1));
    return EXIT_FAILURE;
}
