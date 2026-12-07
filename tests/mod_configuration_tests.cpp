#include <cstdio>
#include <cstdlib>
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
}

int main(int argc, char **argv) {
    if (argc != 4) return EXIT_FAILURE;
    const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
    const auto scratch = mod_data::fs::temp_directory_path() / ("fdkss-mod-configuration-" + std::to_string(stamp));
    if (!mod_data::fs::create_directory(scratch)) return EXIT_FAILURE;
    const ScratchDirectory cleanup{scratch};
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
