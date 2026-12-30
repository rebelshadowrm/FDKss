#include "actor_notifications.h"
#include "combat_observation.h"
#include "fdkss/api.h"
#include "plugin.h"
#include "runtime_control.h"
#include "mod_directories.h"
#include "mod_requirements.h"
#include "mod_data.h"
#include "lua_json.h"
#include "script_program.h"
extern "C" {
#include <lua.h>
#include <lauxlib.h>
#include <lualib.h>
}
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <map>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <unordered_map>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
struct Mod;
struct Native { fdkss_native_fn callback; void *user; };
struct Signature {
    std::vector<fdkss_value_type> parameters, returns;
};
struct TypedNative {
    fdkss_typed_native_fn callback;
    void *user;
    std::optional<Signature> signature{};
};
struct ModEvent {
    std::uint64_t publisher;
    std::string name, bytes;
    lua_Integer sequence;
};
struct fdkss_runtime {
    fs::path root;
    fdkss_log_fn logger{};
    void *log_user{};
    std::thread::id owner = std::this_thread::get_id();
    bool busy = false;
    bool started = false;
    bool changing_mods = false;
    std::uint64_t next_identity = 0;
    const Mod *native_caller = nullptr;
    std::string error;
    std::unordered_map<std::string, Native> natives;
    std::unordered_map<std::string, TypedNative> typed_natives;
    std::vector<std::unique_ptr<Mod>> mods;
    std::vector<ModEvent> pending_events;
    void log(const char *mod, const char *message) noexcept {
        if (logger) { try { logger(log_user, mod, message); } catch (...) {} }
    }
};
struct Mod {
    fdkss_runtime *runtime;
    std::string name;
    std::uint64_t identity;
    lua_State *state{};
    struct Handler {
        int reference;
        int command_group, command;
        bool accepts(const fdkss_value *values, size_t count) const {
            if (command_group < 0) return true;
            return values && count >= 2 && values[0].type == FDKSS_INTEGER &&
                   values[0].integer == command_group && values[1].type == FDKSS_INTEGER &&
                   values[1].integer == command;
        }
    };
    using Subscriptions = std::map<std::int64_t, Handler>;
    std::unordered_map<std::string, std::shared_ptr<Subscriptions>> handlers;
    std::int64_t next_token = 1;
    bool registering_plugin = false;
    bool committed = false;
    mod_requirements::Names providers;
    // The pending action belongs to this instance. Replacing or unloading it
    // destroys the request, even if a later mod has the same directory name.
    enum class Reload { idle, queued, failed, stopping };
    Reload reload = Reload::idle;
    std::unordered_map<std::string, Native> local_natives;
    std::unordered_map<std::string, TypedNative> local_typed_natives;
    struct Snapshot {
        std::string channel, bytes;
        lua_Integer version, revision;
    };
    std::vector<Snapshot> snapshots;
    lua_Integer last_revision=0;
    lua_Integer last_event=0;
    struct SnapshotWatch {
        std::string provider, channel;
        uint32_t version;
        fdkss_plugin_snapshot_fn callback;
        void *user;
        uint64_t instance=0, revision=0;
        bool sampled=false;
    };
    std::map<uint64_t, SnapshotWatch> snapshot_watches;
    uint64_t last_watch=0;
    std::unique_ptr<NativePlugin> plugin;
    Mod(fdkss_runtime *r, std::string n) : runtime(r), name(std::move(n)), identity(0) {
        if (r->next_identity >= static_cast<std::uint64_t>(INT64_MAX)) throw std::runtime_error("mod identities exhausted");
        identity=++r->next_identity;
    }
    ~Mod() {
        committed=false;
        snapshot_watches.clear();
        if (state) lua_close(state);
        plugin.reset();
    }
};

namespace {
bool valid_types(const fdkss_value_type *types, size_t count) {
    if (count > 64 || (count && !types)) return false;
    for (size_t i=0; i<count; ++i)
        if (types[i]<FDKSS_NIL || types[i]>FDKSS_STRING) return false;
    return true;
}
bool copy_signature(TypedNative &binding, const fdkss_signature *source) {
    if (binding.signature || !source || !valid_types(source->parameters,source->parameter_count) ||
        !valid_types(source->returns,source->return_count)) return false;
    Signature signature;
    if (source->parameter_count)
        signature.parameters.assign(source->parameters, source->parameters + source->parameter_count);
    if (source->return_count)
        signature.returns.assign(source->returns, source->returns + source->return_count);
    binding.signature=std::move(signature);
    return true;
}
struct PluginDeclarations {
    Mod &mod;
    bool valid=true;
    static int FDKSS_CALL add(void *sink, const char *name, const fdkss_signature *signature) noexcept {
        auto &self=*static_cast<PluginDeclarations *>(sink);
        if (self.mod.runtime->owner != std::this_thread::get_id()) return 1;
        try {
            if (self.valid && name) {
                auto it=self.mod.local_typed_natives.find(name);
                if (it!=self.mod.local_typed_natives.end() && copy_signature(it->second,signature)) return 0;
            }
        } catch (...) {}
        self.valid=false;
        return 1;
    }
};
#if defined(_MSC_VER)
__declspec(noinline)
#endif
const TypedNative *find_typed(const Mod &mod,const char *name,bool &failed) noexcept {
    try {
        const std::string key(name);
        auto local=mod.local_typed_natives.find(key);
        if (local!=mod.local_typed_natives.end()) return &local->second;
        auto global=mod.runtime->typed_natives.find(key);
        return global==mod.runtime->typed_natives.end() ? nullptr : &global->second;
    } catch (...) { failed=true; return nullptr; }
}
const char *type_name(fdkss_value_type type) {
    static constexpr const char *names[]{"nil","boolean","integer","number","string"};
    return names[type];
}
bool check_signature(const std::vector<fdkss_value_type> &expected, const fdkss_value *values,
    size_t count,const char *label,char *error,size_t capacity) {
    if (count!=expected.size()) {
        std::snprintf(error,capacity,"expected %zu %ss, received %zu",expected.size(),label,count);
        return false;
    }
    for (size_t i=0;i<count;++i) {
        if (values[i].type!=expected[i]) {
            std::snprintf(error,capacity,"%s %zu must be %s",label,i+1,type_name(expected[i]));
            return false;
        }
    }
    return true;
}
struct NativeCaller {
    fdkss_runtime &runtime; const Mod *previous;
    explicit NativeCaller(Mod &mod) : runtime(*mod.runtime), previous(runtime.native_caller) { runtime.native_caller = &mod; }
    ~NativeCaller() { runtime.native_caller = previous; }
};
bool plugin_owner(Mod *mod) { return mod && mod->runtime->owner == std::this_thread::get_id(); }
bool valid_name(const char *name);
void FDKSS_CALL plugin_log(void *context, const char *message) {
    auto *mod = static_cast<Mod *>(context);
    if (plugin_owner(mod) && message) mod->runtime->log(mod->name.c_str(), message);
}
const char *binding_kind(const Mod &mod, const char *name) {
    if (mod.local_natives.contains(name) || mod.runtime->natives.contains(name)) return "string";
    if (mod.local_typed_natives.contains(name) || mod.runtime->typed_natives.contains(name)) return "typed";
    return nullptr;
}
fdkss_status FDKSS_CALL plugin_describe_binding(void *context, const char *name, fdkss_binding_info *output) {
    auto *mod = static_cast<Mod *>(context);
    if (!plugin_owner(mod)) return FDKSS_WRONG_THREAD;
    if (!name || !*name || !output) return FDKSS_INVALID_ARGUMENT;
    try {
        const std::string key(name);
        fdkss_binding_info info{};
        const auto &runtime = *mod->runtime;
        if (runtime.natives.contains(key)) {
            info.kind = FDKSS_BINDING_STRING;
        } else if (const auto found = runtime.typed_natives.find(key); found != runtime.typed_natives.end()) {
            info.kind = FDKSS_BINDING_TYPED;
            if (const auto &signature = found->second.signature) {
                info.has_signature = 1;
                info.parameter_count = static_cast<uint32_t>(signature->parameters.size());
                info.return_count = static_cast<uint32_t>(signature->returns.size());
                std::copy(signature->parameters.begin(), signature->parameters.end(), info.parameters);
                std::copy(signature->returns.begin(), signature->returns.end(), info.returns);
            }
        }
        *output = info;
        return FDKSS_OK;
    } catch (...) { return FDKSS_ERROR; }
}
fdkss_status FDKSS_CALL plugin_register_string(void *context, const char *name, fdkss_native_fn callback, void *user) {
    auto *mod = static_cast<Mod *>(context);
    if (!plugin_owner(mod)) return FDKSS_WRONG_THREAD;
    if (!callback || !name || !*name) return FDKSS_INVALID_ARGUMENT;
    try {
        if (!mod->registering_plugin || binding_kind(*mod, name)) return FDKSS_ERROR;
        mod->local_natives.emplace(name, Native{callback, user}); return FDKSS_OK;
    }
    catch (...) { return FDKSS_ERROR; }
}
fdkss_status FDKSS_CALL plugin_register_typed(void *context, const char *name, fdkss_typed_native_fn callback, void *user) {
    auto *mod = static_cast<Mod *>(context);
    if (!plugin_owner(mod)) return FDKSS_WRONG_THREAD;
    if (!callback || !name || !*name) return FDKSS_INVALID_ARGUMENT;
    try {
        if (!mod->registering_plugin || binding_kind(*mod, name)) return FDKSS_ERROR;
        mod->local_typed_natives.emplace(name, TypedNative{callback, user}); return FDKSS_OK;
    }
    catch (...) { return FDKSS_ERROR; }
}
fdkss_status FDKSS_CALL plugin_call_string(void *context, const char *name, const char *input, char *output, size_t capacity) {
    auto *mod = static_cast<Mod *>(context);
    if (!plugin_owner(mod)) return FDKSS_WRONG_THREAD;
    if (!name || !input || !output || !capacity || capacity > 16384) return FDKSS_INVALID_ARGUMENT;
    std::fill_n(output, capacity, '\0');
    const auto found = mod->runtime->natives.find(name);
    if (found == mod->runtime->natives.end()) return FDKSS_INVALID_ARGUMENT;
    try {
        const int status = found->second.callback(found->second.user, input, output, capacity);
        if (output[capacity - 1] != 0) { output[capacity - 1] = 0; return FDKSS_ERROR; }
        return status ? FDKSS_ERROR : FDKSS_OK;
    } catch (...) { std::snprintf(output, capacity, "native function threw"); return FDKSS_ERROR; }
}
fdkss_status invoke_checked(const TypedNative &, const fdkss_value *, size_t,
    fdkss_result_fn, void *, char *, size_t);
fdkss_status FDKSS_CALL plugin_invoke(void *context, const char *name, const fdkss_value *args, size_t count,
    fdkss_result_fn emit, void *sink, char *error, size_t capacity) {
    auto *mod = static_cast<Mod *>(context);
    if (!plugin_owner(mod)) return FDKSS_WRONG_THREAD;
    if (!name || (!args && count) || count > 64 || !emit || !error || !capacity) return FDKSS_INVALID_ARGUMENT;
    error[0] = 0;
    error[capacity - 1] = 0;
    for (size_t i = 0; i < count; ++i) {
        if (args[i].type < FDKSS_NIL || args[i].type > FDKSS_STRING ||
            (args[i].type == FDKSS_NUMBER && !std::isfinite(args[i].number)) ||
            (args[i].type == FDKSS_STRING && !args[i].string && args[i].string_size)) return FDKSS_INVALID_ARGUMENT;
    }
    const auto found = mod->runtime->typed_natives.find(name);
    if (found == mod->runtime->typed_natives.end()) {
        std::snprintf(error, capacity, "typed native function unavailable"); return FDKSS_INVALID_ARGUMENT;
    }
    try {
        NativeCaller caller(*mod);
        if (found->second.signature)
            return invoke_checked(found->second,args,count,emit,sink,error,capacity);
        const int status = found->second.callback(found->second.user, args, count, emit, sink, error, capacity);
        if (error[capacity - 1] != 0) { error[capacity - 1] = 0; return FDKSS_ERROR; }
        return status ? FDKSS_ERROR : FDKSS_OK;
    } catch (...) { std::snprintf(error, capacity, "typed native function threw"); return FDKSS_ERROR; }
}
Mod *context(lua_State *L) {
    return static_cast<Mod *>(lua_touserdata(L, lua_upvalueindex(1)));
}
int request_self_reload(lua_State *L) {
    if (lua_gettop(L) != 0) return luaL_error(L, "request_self_reload expects no arguments");
    auto &mod = *context(L);
    if (!mod.committed || mod.reload == Mod::Reload::stopping)
        return luaL_error(L, "request_self_reload requires a running mod");
    const bool queued = mod.reload != Mod::Reload::queued;
    mod.reload = Mod::Reload::queued;
    lua_pushboolean(L, queued);
    return 1;
}
int reload_status(lua_State *L) {
    if (lua_gettop(L) != 0) return luaL_error(L, "reload_status expects no arguments");
    const auto &mod = *context(L);
    if (!mod.committed || mod.reload == Mod::Reload::stopping) lua_pushliteral(L, "inactive");
    else if (mod.reload == Mod::Reload::queued) lua_pushliteral(L, "queued");
    else if (mod.reload == Mod::Reload::failed) lua_pushliteral(L, "failed");
    else lua_pushliteral(L, "idle");
    return 1;
}
// Keep filesystem exception handling out of the Lua callback's longjmp frame.
struct DataFileResult {
    char error[256]{};
    std::optional<std::size_t> length;
    bool created=false;
};
#if defined(_MSC_VER)
__declspec(noinline)
#endif
void access_mod_file(const Mod &mod, std::string_view filename, const char *payload,
                     std::size_t payload_size, char *buffer, DataFileResult &result) noexcept {
    try {
        if (!mod_data::valid_name(filename)) throw std::runtime_error("invalid mod data filename");
        const auto directory=mod.runtime->root/mod.name/"Data";
        if (payload) result.created=mod_data::create(directory,filename,{payload,payload_size});
        else result.length=mod_data::read(directory,filename,buffer);
    } catch (const std::exception &failure) {
        std::snprintf(result.error,sizeof(result.error),"%s",failure.what());
    } catch (...) {
        std::snprintf(result.error,sizeof(result.error),"mod data operation failed");
    }
}
int mod_data_file(lua_State *L, bool saving) {
    if (lua_gettop(L)!=(saving ? 2 : 1) || lua_type(L,1)!=LUA_TSTRING ||
        (saving && lua_type(L,2)!=LUA_TSTRING))
        return luaL_error(L,"expected a data filename%s",saving ? " and byte string" : "");
    std::size_t name_size=0, payload_size=0;
    const char *name=lua_tolstring(L,1,&name_size);
    const char *payload=saving ? lua_tolstring(L,2,&payload_size) : nullptr;
    if (payload_size>mod_data::maximum_bytes) return luaL_error(L,"mod data exceeds 64 KiB");
    char *buffer=saving ? nullptr : static_cast<char *>(lua_newuserdatauv(L,mod_data::maximum_bytes+1,0));
    DataFileResult result;
    access_mod_file(*context(L),{name,name_size},payload,payload_size,buffer,result);
    if (*result.error) return luaL_error(L,"%s",result.error);
    if (saving) lua_pushboolean(L,result.created);
    else if (result.length) lua_pushlstring(L,buffer,*result.length);
    else lua_pushnil(L);
    return 1;
}
int save_new_data(lua_State *L) { return mod_data_file(L,true); }
int read_data(lua_State *L) { return mod_data_file(L,false); }
int allocate_data_names(lua_State *L) {
    lua_newuserdatauv(L,static_cast<std::size_t>(luaL_checkinteger(L,1)),0);
    return 1;
}
int list_data(lua_State *L) {
    if (lua_gettop(L)!=0) return luaL_error(L,"list_data takes no arguments");
    const auto &mod=*context(L);
    char error[256]{};
    int status=LUA_OK;
    int count=0;
    lua_pushcfunction(L,allocate_data_names);
    try {
        const auto names=mod_data::filenames(mod.runtime->root/mod.name/"Data");
        std::size_t bytes=0;
        for (const auto &name : names) bytes+=name.size()+1;
        // A protected allocation lets the C++ filesystem results unwind on Lua OOM.
        lua_pushinteger(L,static_cast<lua_Integer>(bytes));
        status=lua_pcall(L,1,1,0);
        if (status==LUA_OK) {
            auto *dest=static_cast<char *>(lua_touserdata(L,-1));
            for (const auto &name : names) {
                std::memcpy(dest,name.c_str(),name.size()+1);
                dest+=name.size()+1;
            }
            count=static_cast<int>(names.size());
        }
    } catch (const std::exception &failure) {
        std::snprintf(error,sizeof(error),"%s",failure.what());
    } catch (...) {
        std::snprintf(error,sizeof(error),"mod data listing failed");
    }
    if (*error) return luaL_error(L,"%s",error);
    if (status!=LUA_OK) return lua_error(L);
    const auto *name=static_cast<const char *>(lua_touserdata(L,-1));
    lua_createtable(L,count,0);
    for (int i=1;i<=count;++i) {
        const auto length=std::strlen(name);
        lua_pushlstring(L,name,length);
        lua_rawseti(L,-2,i);
        name+=length+1;
    }
    return 1;
}
int native_binding_kind(lua_State *L) {
    if (lua_gettop(L) != 1 || lua_type(L, 1) != LUA_TSTRING)
        return luaL_error(L, "binding_kind expects one binding name");
    size_t length = 0;
    const char *name = lua_tolstring(L, 1, &length);
    if (!length || std::memchr(name, '\0', length))
        return luaL_error(L, "invalid binding name");
    const char *kind = nullptr;
    bool failed = false;
    try { kind = binding_kind(*context(L), name); }
    catch (...) { failed = true; }
    if (failed) return luaL_error(L, "binding lookup failed");
    if (kind) lua_pushstring(L, kind);
    else lua_pushnil(L);
    return 1;
}
bool valid_snapshot_channel(std::string_view name) {
    return !name.empty() && name.size() <= 64 &&
        name.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")==name.npos;
}
std::string_view snapshot_name(lua_State *L,int index) {
    luaL_checktype(L,index,LUA_TSTRING);
    size_t length;
    const char *bytes=lua_tolstring(L,index,&length);
    std::string_view name(bytes,length);
    if (!valid_snapshot_channel(name))
        luaL_argerror(L,index,"expected 1..64 letters, digits, underscores or hyphens");
    return name;
}
lua_Integer snapshot_version(lua_State *L,int index) {
    if (!lua_isinteger(L,index) || lua_tointeger(L,index)<1 || lua_tointeger(L,index)>INT32_MAX)
        luaL_argerror(L,index,"expected a positive 32-bit integer version");
    return lua_tointeger(L,index);
}
// MSVC's Lua longjmp unwinds C++ frames. Keep owning strings and exception
// cleanup entirely outside the frame that raises a Lua argument/error result.
#if defined(_MSC_VER)
__declspec(noinline)
#endif
const char *store_mod_snapshot(Mod &mod,std::string_view channel,lua_Integer version,
                              const char *bytes,size_t length,bool &removed) noexcept {
    auto &rows=mod.snapshots;
    auto row=std::find_if(rows.begin(),rows.end(),[&](const auto &s){return s.channel==channel;});
    if (!bytes) {
        removed=row!=rows.end() && row->version==version;
        if (removed) rows.erase(row);
        return nullptr;
    }
    if (row==rows.end() && rows.size()==16) return "snapshot channel limit reached";
    if (mod.last_revision==LUA_MAXINTEGER) return "snapshot revisions exhausted";
    try {
        Mod::Snapshot next{std::string(channel),std::string(bytes,length),version,mod.last_revision+1};
        if (row==rows.end()) rows.push_back(std::move(next));
        else *row=std::move(next);
        ++mod.last_revision;
    } catch (...) { return "could not store mod snapshot"; }
    return nullptr;
}
fdkss_status FDKSS_CALL plugin_publish_snapshot(void *context,const char *channel,uint32_t version,
        const void *bytes,size_t size,uint64_t *result) {
    auto *mod=static_cast<Mod *>(context);
    if (!plugin_owner(mod)) return FDKSS_WRONG_THREAD;
    if (!result) return FDKSS_INVALID_ARGUMENT;
    *result=0;
    if (!channel || !valid_snapshot_channel(channel) || !version || version>INT32_MAX ||
        size>65536 || (!bytes && size)) return FDKSS_INVALID_ARGUMENT;
    bool removed=false;
    if (store_mod_snapshot(*mod,channel,version,static_cast<const char *>(bytes),size,removed))
        return FDKSS_ERROR;
    *result=bytes ? static_cast<uint64_t>(mod->last_revision) : static_cast<uint64_t>(removed);
    return FDKSS_OK;
}
fdkss_status FDKSS_CALL plugin_read_snapshot(void *context, const char *provider, const char *channel,
        uint32_t version, void *output, size_t capacity, size_t *size, uint64_t *instance, uint64_t *revision);
fdkss_status enqueue_mod_event(Mod &mod, std::string_view channel, uint32_t version,
                               const char *bytes, size_t size, uint64_t &sequence) noexcept {
    sequence=0;
    if (!mod.committed || mod.last_event==LUA_MAXINTEGER) return FDKSS_ERROR;
    auto &pending=mod.runtime->pending_events;
    if (pending.size()>=128) return FDKSS_OK;
    try {
        auto name="mod."+mod.name+"."+std::string(channel)+"."+std::to_string(version);
        pending.push_back({mod.identity,std::move(name),std::string(bytes ? bytes : "",size),mod.last_event+1});
        sequence=static_cast<uint64_t>(++mod.last_event);
        return FDKSS_OK;
    } catch (...) { return FDKSS_ERROR; }
}
fdkss_status FDKSS_CALL plugin_send_event(void *context,const char *channel,uint32_t version,
                                        const void *bytes,size_t size,uint64_t *sequence) {
    auto *mod=static_cast<Mod *>(context);
    if (!plugin_owner(mod)) return FDKSS_WRONG_THREAD;
    if (!sequence || !channel || !valid_snapshot_channel(channel) || !version || version>INT32_MAX ||
        (!bytes && size) || size>4096) return FDKSS_INVALID_ARGUMENT;
    return enqueue_mod_event(*mod,channel,version,static_cast<const char *>(bytes),size,*sequence);
}
int send_mod_event(lua_State *L) {
    if (lua_gettop(L)!=3) return luaL_error(L,"send_mod_event expects channel, version and bytes");
    const auto channel=snapshot_name(L,1);
    const auto version=snapshot_version(L,2);
    luaL_checktype(L,3,LUA_TSTRING);
    size_t size=0;
    const char *bytes=lua_tolstring(L,3,&size);
    if (size>4096) return luaL_error(L,"mod event exceeds 4096 bytes");
    auto &mod=*context(L);
    if (!mod.committed) return luaL_error(L,"mod events require a loaded publisher");
    uint64_t sequence=0;
    if (enqueue_mod_event(mod,channel,static_cast<uint32_t>(version),bytes,size,sequence)!=FDKSS_OK)
        return luaL_error(L,"could not queue mod event");
    if (!sequence) { lua_pushnil(L); lua_pushliteral(L,"mod event queue full"); return 2; }
    lua_pushinteger(L,static_cast<lua_Integer>(sequence));
    return 1;
}
int publish_mod_snapshot(lua_State *L) {
    if (lua_gettop(L)!=3) return luaL_error(L,"publish_mod_snapshot expects channel, version and bytes or nil");
    const auto channel=snapshot_name(L,1);
    const auto version=snapshot_version(L,2);
    auto &mod=*context(L);
    size_t length=0;
    const char *bytes=nullptr;
    if (!lua_isnil(L,3)) {
        luaL_checktype(L,3,LUA_TSTRING);
        bytes=lua_tolstring(L,3,&length);
    }
    if (length>65536) return luaL_error(L,"snapshot exceeds 65536 bytes");
    bool removed=false;
    if (const char *error=store_mod_snapshot(mod,channel,version,bytes,length,removed))
        return luaL_error(L,"%s",error);
    if (bytes) lua_pushinteger(L,mod.last_revision);
    else lua_pushboolean(L,removed);
    return 1;
}
const Mod::Snapshot *find_snapshot(const fdkss_runtime &runtime,std::string_view provider,
        std::string_view channel,lua_Integer version,uint64_t &identity) {
    for (const auto &mod:runtime.mods) {
        if (mod->name!=provider) continue;
        for (const auto &row:mod->snapshots) {
            if (row.channel!=channel || row.version!=version) continue;
            identity=mod->identity;
            return &row;
        }
        break;
    }
    return nullptr;
}
fdkss_status FDKSS_CALL plugin_observe_snapshot(void *context, const char *provider, const char *channel,
        uint32_t version, fdkss_plugin_snapshot_fn callback, void *user, uint64_t *token) {
    auto *mod=static_cast<Mod *>(context);
    if (!plugin_owner(mod)) return FDKSS_WRONG_THREAD;
    if (!token) return FDKSS_INVALID_ARGUMENT;
    *token=0;
    if (!valid_name(provider) || !channel || !valid_snapshot_channel(channel) ||
        !version || version>INT32_MAX || !callback) return FDKSS_INVALID_ARGUMENT;
    if ((!mod->committed && !mod->registering_plugin) || mod->snapshot_watches.size()>=16 ||
        mod->last_watch==UINT64_MAX) return FDKSS_ERROR;
    try {
        const auto next=mod->last_watch+1;
        mod->snapshot_watches.emplace(next, Mod::SnapshotWatch{provider,channel,version,callback,user});
        *token=mod->last_watch=next;
        return FDKSS_OK;
    } catch (...) { return FDKSS_ERROR; }
}
fdkss_status FDKSS_CALL plugin_cancel_snapshot(void *context,uint64_t token,int *removed) {
    auto *mod=static_cast<Mod *>(context);
    if (!plugin_owner(mod)) return FDKSS_WRONG_THREAD;
    if (!token || !removed) return FDKSS_INVALID_ARGUMENT;
    *removed=0;
    if (!mod->committed && !mod->registering_plugin) return FDKSS_ERROR;
    *removed=static_cast<int>(mod->snapshot_watches.erase(token));
    return FDKSS_OK;
}
void deliver_snapshot_watches(Mod &mod) {
    auto &watches=mod.snapshot_watches;
    const auto cutoff=mod.last_watch;
    auto next=watches.begin();
    while (next!=watches.end() && next->first<=cutoff) {
        const auto token=next->first;
        auto &watch=next->second;
        uint64_t instance=0;
        const auto *row=find_snapshot(*mod.runtime,watch.provider,watch.channel,watch.version,instance);
        const auto revision=row ? static_cast<uint64_t>(row->revision) : 0;
        if (!watch.sampled || instance!=watch.instance || revision!=watch.revision) {
            // The callback can replace the source publication or cancel any watch.
            const std::string bytes=row ? row->bytes : std::string{};
            const fdkss_snapshot_sample sample{row ? bytes.data() : nullptr,bytes.size(),
                instance,revision,!watch.sampled};
            watch.sampled=true;
            watch.instance=instance;
            watch.revision=revision;
            if (!mod.plugin->snapshot(watch.callback,watch.user,token,sample)) watches.erase(token);
        }
        next=watches.upper_bound(token);
    }
}
int read_mod_snapshot(lua_State *L) {
    if (lua_gettop(L)!=3) return luaL_error(L,"read_mod_snapshot expects provider, channel and version");
    size_t length;
    luaL_checktype(L,1,LUA_TSTRING);
    const char *bytes=lua_tolstring(L,1,&length);
    const auto channel=snapshot_name(L,2);
    const auto version=snapshot_version(L,3);
    uint64_t identity=0;
    const auto *row=find_snapshot(*context(L)->runtime,{bytes,length},channel,version,identity);
    if (!row) { lua_pushnil(L); return 1; }
    const auto revision=row->revision;
    lua_pushlstring(L,row->bytes.data(),row->bytes.size());
    lua_pushinteger(L,revision);
    lua_pushinteger(L,static_cast<lua_Integer>(identity));
    return 3;
}
int native_binding_signature(lua_State *L) {
    if (lua_gettop(L)!=1 || lua_type(L,1)!=LUA_TSTRING)
        return luaL_error(L,"binding_signature expects one binding name");
    size_t length;
    const char *name=lua_tolstring(L,1,&length);
    if (!length || std::memchr(name,0,length)) return luaL_error(L,"invalid binding name");
    bool failed=false;
    const TypedNative *binding=find_typed(*context(L),name,failed);
    if (failed) return luaL_error(L,"binding lookup failed");
    if (!binding || !binding->signature) { lua_pushnil(L); return 1; }
    lua_createtable(L,0,2);
    auto push=[&](const char *key,const std::vector<fdkss_value_type> &types) {
        lua_createtable(L,static_cast<int>(types.size()),0);
        for (size_t i=0;i<types.size();++i) {
            lua_pushstring(L,type_name(types[i]));
            lua_rawseti(L,-2,i+1);
        }
        lua_setfield(L,-2,key);
    };
    push("parameters",binding->signature->parameters);
    push("returns",binding->signature->returns);
    return 1;
}
int native_bindings(lua_State *L) {
    std::string_view prefix;
    if (lua_gettop(L) != 0) {
        if (lua_gettop(L) != 1 || lua_type(L, 1) != LUA_TSTRING)
            return luaL_error(L, "bindings expects an optional string prefix");
        size_t length = 0;
        const char *text = lua_tolstring(L, 1, &length);
        prefix = std::string_view(text, length);
        if (prefix.find('\0') != std::string_view::npos)
            return luaL_error(L, "invalid binding prefix");
    }
    const auto &mod = *context(L);
    lua_newtable(L);
    auto copy = [&](const auto &registry, const char *kind) {
        for (const auto &entry : registry) {
            if (!std::string_view(entry.first).starts_with(prefix)) continue;
            lua_pushstring(L, kind);
            lua_setfield(L, -2, entry.first.c_str());
        }
    };
    copy(mod.runtime->natives, "string");
    copy(mod.runtime->typed_natives, "typed");
    copy(mod.local_natives, "string");
    copy(mod.local_typed_natives, "typed");
    return 1;
}
#if defined(_MSC_VER)
__declspec(noinline)
#endif
bool add_subscription(Mod &mod, const char *event, Mod::Handler handler) noexcept {
    try {
        const auto it = mod.handlers.find(event);
        if (it != mod.handlers.end()) it->second->emplace(mod.next_token, handler);
        else {
            auto subscriptions = std::make_shared<Mod::Subscriptions>();
            subscriptions->emplace(mod.next_token, handler);
            mod.handlers.emplace(event, std::move(subscriptions));
        }
        return true;
    } catch (...) { return false; }
}
int register_handler(lua_State *L, const char *event, int callback, int group, int command) {
    auto *mod = context(L);
    luaL_checktype(L, callback, LUA_TFUNCTION);
    if (!*event) return luaL_error(L, "event name cannot be empty");
    if (mod->next_token == INT64_MAX) return luaL_error(L, "callback tokens exhausted");
    lua_pushvalue(L, callback);
    const int ref = luaL_ref(L, LUA_REGISTRYINDEX);
    if (!add_subscription(*mod, event, {ref, group, command})) {
        luaL_unref(L, LUA_REGISTRYINDEX, ref);
        return luaL_error(L, "could not register callback");
    }
    lua_pushinteger(L, mod->next_token++);
    return 1;
}
int on(lua_State *L) {
    return register_handler(L, luaL_checkstring(L, 1), 2, -1, -1);
}
template<bool Completion=false> int on_command_capture(lua_State *L) {
    const auto group = luaL_checkinteger(L, 1), command = luaL_checkinteger(L, 2);
    if (group < 0 || group >= 28 || command < 0 || command >= 256)
        return luaL_error(L, "command selector outside catalog");
    return register_handler(L, Completion ? "hook.script.command.completion.post" : "hook.script.command.capture.pre",
                            3, static_cast<int>(group), static_cast<int>(command));
}
bool remove_subscription(Mod &mod, std::int64_t token) {
    for (auto event = mod.handlers.begin(); event != mod.handlers.end(); ++event) {
        auto &entries = *event->second;
        const auto handler = entries.find(token);
        if (handler == entries.end()) continue;
        const int reference = handler->second.reference;
        entries.erase(handler);
        if (entries.empty()) mod.handlers.erase(event);
        luaL_unref(mod.state, LUA_REGISTRYINDEX, reference);
        return true;
    }
    return false;
}
int off(lua_State *L) {
    const auto token = luaL_checkinteger(L, 1);
    lua_pushboolean(L, remove_subscription(*context(L), token));
    return 1;
}
int log(lua_State *L) {
    const char *message = luaL_checkstring(L, 1);
    auto *mod = context(L);
    mod->runtime->log(mod->name.c_str(), message);
    return 0;
}
int escape_nuls(lua_State *L) {
    size_t length = 0;
    const char *text = lua_tolstring(L, 1, &length);
    luaL_Buffer buffer;
    luaL_buffinit(L, &buffer);
    for (size_t i = 0; i < length; ++i) {
        if (text[i] == '\0') luaL_addstring(&buffer, "\\0");
        else luaL_addchar(&buffer, text[i]);
    }
    luaL_pushresult(&buffer);
    return 1;
}
void append_tostring(lua_State *L, luaL_Buffer *buffer, int index) {
    size_t length = 0;
    const char *text = luaL_tolstring(L, index, &length);
    if (std::memchr(text, 0, length)) {
        lua_pushcfunction(L, escape_nuls);
        lua_insert(L, -2);
        lua_call(L, 1, 1);
    }
    luaL_addvalue(buffer);
}
int print(lua_State *L) {
    const int count = lua_gettop(L);
    luaL_Buffer buffer;
    luaL_buffinit(L, &buffer);
    for (int index = 1; index <= count; ++index) {
        if (index > 1) luaL_addchar(&buffer, '\t');
        append_tostring(L, &buffer, index);
    }
    luaL_pushresult(&buffer);
    auto *mod = context(L);
    mod->runtime->log(mod->name.c_str(), lua_tostring(L, -1));
    return 0;
}
int native_call(lua_State *L) {
    auto *mod = context(L);
    const char *name = luaL_checkstring(L, 1);
    const char *input = luaL_optstring(L, 2, "");
    // No nontrivial automatic objects may remain alive across luaL_error's longjmp.
    fdkss_native_fn callback = nullptr;
    void *user = nullptr;
    {
        const auto local = mod->local_natives.find(name);
        if (local != mod->local_natives.end()) { callback = local->second.callback; user = local->second.user; }
        const auto it = mod->runtime->natives.find(name);
        if (!callback && it != mod->runtime->natives.end()) {
            callback = it->second.callback;
            user = it->second.user;
        }
    }
    if (!callback) return luaL_error(L, "native function unavailable: %s", name);
    char output[16384]{};
    int status = -1;
    bool threw = false;
    try { status = callback(user, input, output, sizeof(output)); }
    catch (...) { threw = true; }
    if (threw) return luaL_error(L, "native function threw: %s", name);
    if (output[sizeof(output) - 1] != '\0')
        return luaL_error(L, "native output exceeded capacity: %s", name);
    if (status != 0) return luaL_error(L, "native %s failed: %s", name, output);
    lua_pushstring(L, output);
    return 1;
}
struct TypedResults {
    std::array<fdkss_value, 64> values{};
    std::array<char *, 64> strings{};
    static constexpr size_t max_string_bytes=1024*1024;
    size_t count = 0, used = 0;
    bool failed = false;
    char error[1024]{};
    void release_strings() { for (auto *bytes:strings) std::free(bytes); }
};
int FDKSS_CALL collect_result(void *sink, const fdkss_value *value) {
    auto &results = *static_cast<TypedResults *>(sink);
    if (results.failed) return 1;
    if (!value || results.count == results.values.size() ||
        value->type < FDKSS_NIL || value->type > FDKSS_STRING ||
        (value->type == FDKSS_NUMBER && !std::isfinite(value->number)) ||
        (value->type == FDKSS_STRING && ((!value->string && value->string_size) ||
            value->string_size > results.max_string_bytes - results.used))) {
        results.failed = true;
        return 1;
    }
    auto &copy = results.values[results.count++];
    copy = *value;
    if (value->type == FDKSS_STRING) {
        auto &bytes=results.strings[results.count-1];
        if(value->string_size) {
            bytes=static_cast<char *>(std::malloc(value->string_size));
            if(!bytes){results.failed=true;return 1;}
            std::memcpy(bytes,value->string,value->string_size);
        }
        copy.string=bytes ? bytes : "";
        results.used += value->string_size;
    }
    return 0;
}
fdkss_status invoke_checked(const TypedNative &binding,const fdkss_value *args,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    const auto &signature=*binding.signature;
    if (!check_signature(signature.parameters,args,count,"argument",error,capacity)) return FDKSS_INVALID_ARGUMENT;
    struct NativeResults : TypedResults {
        ~NativeResults() { release_strings(); }
    } results;
    const int status=binding.callback(binding.user,args,count,collect_result,&results,error,capacity);
    if (error[capacity-1]) { error[capacity-1]=0; return FDKSS_ERROR; }
    if (status) return FDKSS_ERROR;
    if (results.failed) {
        std::snprintf(error,capacity,"typed native emitted invalid or excessive results");
        return FDKSS_ERROR;
    }
    if (!check_signature(signature.returns,results.values.data(),results.count,"result",error,capacity))
        return FDKSS_ERROR;
    for (size_t i=0;i<results.count;++i) if (emit(sink,&results.values[i])) return FDKSS_ERROR;
    return FDKSS_OK;
}
// Lua's Windows longjmp unwinds C++ frames. Keep copied string allocations
// behind this protected frame, freeing them after either result or error.
int push_typed_results(lua_State *L) {
    const auto *results=static_cast<const TypedResults *>(lua_touserdata(L,1));
    if(results->error[0])return luaL_error(L,"%s",results->error);
    if(!lua_checkstack(L,static_cast<int>(results->count)))return luaL_error(L,"cannot allocate result stack");
    for(size_t i=0;i<results->count;++i) {
        const auto &value=results->values[i];
        switch(value.type) {
        case FDKSS_NIL:lua_pushnil(L);break;
        case FDKSS_BOOLEAN:lua_pushboolean(L,value.boolean);break;
        case FDKSS_INTEGER:lua_pushinteger(L,value.integer);break;
        case FDKSS_NUMBER:lua_pushnumber(L,value.number);break;
        case FDKSS_STRING:lua_pushlstring(L,value.string,value.string_size);break;
        }
    }
    return static_cast<int>(results->count);
}
int typed_call(lua_State *L) {
    auto *mod = context(L);
    const char *name = luaL_checkstring(L, 1);
    const int count = lua_gettop(L) - 1;
    if (count > 64) return luaL_error(L, "typed native accepts at most 64 arguments");
    std::array<fdkss_value, 64> arguments{};
    for (int i = 0; i < count; ++i) {
        auto &value = arguments[i];
        const int index = i + 2;
        switch (lua_type(L, index)) {
        case LUA_TNIL: value.type = FDKSS_NIL; break;
        case LUA_TBOOLEAN: value.type = FDKSS_BOOLEAN; value.boolean = lua_toboolean(L, index); break;
        case LUA_TNUMBER:
            if (lua_isinteger(L, index)) { value.type = FDKSS_INTEGER; value.integer = lua_tointeger(L, index); }
            else {
                value.type = FDKSS_NUMBER; value.number = lua_tonumber(L, index);
                if (!std::isfinite(value.number)) return luaL_error(L, "argument %d must be finite", i + 1);
            }
            break;
        case LUA_TSTRING:
            value.type = FDKSS_STRING;
            value.string = lua_tolstring(L, index, &value.string_size);
            break;
        default: return luaL_error(L, "argument %d must be nil, boolean, number or string", i + 1);
        }
    }
    bool failed=false;
    const TypedNative *binding=find_typed(*mod,name,failed);
    if (failed) return luaL_error(L,"binding lookup failed");
    if (!binding) return luaL_error(L, "typed native unavailable: %s", name);
    char mismatch[128]{};
    if (binding->signature && !check_signature(binding->signature->parameters,arguments.data(),count,"argument",mismatch,sizeof(mismatch)))
        return luaL_error(L,"%s: %s",name,mismatch);
    if(!lua_checkstack(L,2))return luaL_error(L,"cannot allocate protected result frame");
    const int initial_top=lua_gettop(L);int protected_status=LUA_OK;
    {
        TypedResults results;char error[1024]{};int status=-1;bool threw=false;
        try {NativeCaller caller(*mod);status=binding->callback(binding->user,arguments.data(),count,collect_result,&results,error,sizeof(error));}
        catch(...) {threw=true;}
        error[sizeof(error)-1]='\0';
        if(threw)std::snprintf(results.error,sizeof(results.error),"typed native threw: %s",name);
        else if(results.failed)std::snprintf(results.error,sizeof(results.error),"typed native emitted invalid or excessive results: %s",name);
        else if(status)std::snprintf(results.error,sizeof(results.error),"typed native %s failed: %s",name,error);
        else if(binding->signature)check_signature(binding->signature->returns,results.values.data(),results.count,"result",results.error,sizeof(results.error));
        lua_pushcfunction(L,push_typed_results);lua_pushlightuserdata(L,&results);
        protected_status=lua_pcall(L,1,LUA_MULTRET,0);
        results.release_strings();
    }
    if(protected_status!=LUA_OK)return lua_error(L);
    return lua_gettop(L)-initial_top;
}
int traceback(lua_State *L) {
    const char *message = lua_tostring(L, 1);
    luaL_traceback(L, L, message ? message : "non-string Lua error", 1);
    return 1;
}
int format_results(lua_State *L) {
    const int count = lua_gettop(L);
    luaL_Buffer buffer;
    luaL_buffinit(L, &buffer);
    for (int index = 1; index <= count; ++index) {
        if (index > 1) luaL_addchar(&buffer, '\t');
        append_tostring(L, &buffer, index);
    }
    luaL_pushresult(&buffer);
    return 1;
}
bool protected_call(Mod &mod, int arguments, int returns = 0) {
    auto *L = mod.state;
    const int function_index = lua_gettop(L) - arguments;
    lua_pushcfunction(L, traceback);
    lua_insert(L, function_index);
    const int result = lua_pcall(L, arguments, returns, function_index);
    if (result != LUA_OK) {
        const char *message = lua_tostring(L, -1);
        mod.runtime->log(mod.name.c_str(), message ? message : "Lua error");
        lua_pop(L, 1);
    }
    lua_remove(L, function_index);
    return result == LUA_OK;
}
void push_value(lua_State *L, const fdkss_value &value) {
    switch (value.type) {
    case FDKSS_NIL: lua_pushnil(L); break;
    case FDKSS_BOOLEAN: lua_pushboolean(L, value.boolean); break;
    case FDKSS_INTEGER: lua_pushinteger(L, value.integer); break;
    case FDKSS_NUMBER: lua_pushnumber(L, value.number); break;
    case FDKSS_STRING: lua_pushlstring(L, value.string ? value.string : "", value.string_size); break;
    }
}
bool valid_replacement(const fdkss_value &candidate, const fdkss_value &original, double minimum, double maximum) {
    if (candidate.type != original.type) return false;
    if (candidate.type == FDKSS_NUMBER)
        return std::isfinite(candidate.number) && candidate.number >= minimum && candidate.number <= maximum;
    if (candidate.type == FDKSS_INTEGER && minimum < maximum)
        return static_cast<long double>(candidate.integer) >= minimum && static_cast<long double>(candidate.integer) <= maximum;
    return true;
}
template<class Call>
bool deliver_callbacks(Mod &mod, const char *event, const fdkss_value *values, size_t count, Call call) {
    const auto it = mod.handlers.find(event);
    if (it == mod.handlers.end()) return true;
    // The last removal can erase the event from the mod while this delivery runs.
    const auto entries = it->second;
    const auto cutoff = mod.next_token;
    if (!lua_checkstack(mod.state, static_cast<int>(count) + 8)) {
        mod.runtime->log(mod.name.c_str(), "could not allocate event argument stack");
        return false;
    }
    bool ok = true;
    auto next = entries->begin();
    while (next != entries->end() && next->first < cutoff) {
        const auto [token, handler] = *next;
        if (handler.accepts(values, count) && !call(handler.reference)) {
            remove_subscription(mod, token);
            ok = false;
        }
        // The callback may have removed itself, removed later entries or added new ones.
        next = entries->upper_bound(token);
    }
    return ok;
}
void dispatch_filter(Mod &mod, const char *event, fdkss_value *values, size_t count,
    size_t index, double minimum, double maximum) {
    if (mod.plugin) {
        auto candidate = values[index];
        if (mod.plugin->filter(event, values, count, index, candidate)) {
            if (valid_replacement(candidate, values[index], minimum, maximum)) values[index] = candidate;
            else {
                mod.runtime->log(mod.name.c_str(), "native filter returned invalid replacement; disabled");
                mod.plugin->reject_filter();
            }
        }
        mod.plugin->event(event, values, count);
    }
    deliver_callbacks(mod, event, values, count, [&](int ref) {
        lua_rawgeti(mod.state, LUA_REGISTRYINDEX, ref);
        for (size_t i = 0; i < count; ++i) push_value(mod.state, values[i]);
        if (!protected_call(mod, static_cast<int>(count), 1)) return false;
        bool valid = true;
        if (!lua_isnil(mod.state, -1)) {
            auto candidate = values[index];
            if (candidate.type == FDKSS_NUMBER) {
                valid = lua_type(mod.state, -1) == LUA_TNUMBER;
                if (valid) candidate.number = lua_tonumber(mod.state, -1);
            } else if (candidate.type == FDKSS_INTEGER) {
                valid = lua_isinteger(mod.state, -1) != 0;
                if (valid) candidate.integer = lua_tointeger(mod.state, -1);
            } else {
                valid = lua_type(mod.state, -1) == LUA_TBOOLEAN;
                if (valid) candidate.boolean = lua_toboolean(mod.state, -1);
            }
            valid = valid && valid_replacement(candidate, values[index], minimum, maximum);
            if (valid) values[index] = candidate;
        }
        lua_pop(mod.state, 1);
        if (!valid) mod.runtime->log(mod.name.c_str(), "hook returned invalid replacement; disabled");
        return valid;
    });
}
bool dispatch(Mod &mod, const char *event, const char *payload = nullptr,
              const double *delta = nullptr, const fdkss_value *values = nullptr, size_t count = 0) {
    if (std::string_view(event) == "stop") mod.reload = Mod::Reload::stopping;
    bool ok = true;
    if (mod.plugin) {
        if (delta) ok = mod.plugin->update(*delta);
        else if (std::string_view(event) != "start" && std::string_view(event) != "stop") {
            fdkss_value argument{};
            if (payload) {
                argument.type = FDKSS_STRING; argument.string = payload; argument.string_size = std::char_traits<char>::length(payload);
                ok = mod.plugin->event(event, &argument, 1);
            } else ok = mod.plugin->event(event, values, count);
        }
    }
    const bool lua_ok = deliver_callbacks(mod, event, values, count, [&](int ref) {
        lua_rawgeti(mod.state, LUA_REGISTRYINDEX, ref);
        int nargs = 0;
        if (values) {
            for (size_t i = 0; i < count; ++i) {
                const auto &value = values[i];
                switch (value.type) {
                case FDKSS_NIL: lua_pushnil(mod.state); break;
                case FDKSS_BOOLEAN: lua_pushboolean(mod.state, value.boolean); break;
                case FDKSS_INTEGER: lua_pushinteger(mod.state, value.integer); break;
                case FDKSS_NUMBER: lua_pushnumber(mod.state, value.number); break;
                case FDKSS_STRING: lua_pushlstring(mod.state, value.string ? value.string : "", value.string_size); break;
                }
            }
            nargs = static_cast<int>(count);
        } else if (delta) { lua_pushnumber(mod.state, *delta); nargs = 1; }
        else if (payload) { lua_pushstring(mod.state, payload); nargs = 1; }
        return protected_call(mod, nargs);
    });
    return ok && lua_ok;
}
std::unique_ptr<Mod> load(fdkss_runtime &runtime, const fs::path &directory, const std::string &name) {
    auto mod = std::make_unique<Mod>(&runtime, name);
    const auto native = directory / "Native" / "main.dll";
    if (fs::is_regular_file(native)) {
        fdkss_plugin_host host{};
        host.size = sizeof(host); host.abi_version = FDKSS_PLUGIN_ABI_VERSION;
        host.context = mod.get(); host.mod_name = mod->name.c_str(); host.log = plugin_log;
        host.register_string = plugin_register_string; host.register_typed = plugin_register_typed;
        host.call_string = plugin_call_string; host.invoke = plugin_invoke;
        mod->plugin = std::make_unique<NativePlugin>(native, host);
        mod->registering_plugin = true;
        PluginDeclarations declarations{*mod};
        const bool started = mod->plugin->start(PluginDeclarations::add,&declarations,plugin_publish_snapshot,
            plugin_read_snapshot,plugin_send_event,plugin_describe_binding,plugin_observe_snapshot,plugin_cancel_snapshot);
        mod->registering_plugin = false;
        if (!declarations.valid) mod->runtime->log(mod->name.c_str(),"native binding signature declaration rejected");
        if (!started || !declarations.valid) return nullptr;
    }
    mod->state = luaL_newstate();
    if (!mod->state) throw std::runtime_error("could not allocate Lua state");
    auto *L = mod->state;
    // Trusted local mods: standard libraries are deliberately available.
    luaL_openlibs(L);
    lua_pushlightuserdata(L, mod.get());
    lua_pushcclosure(L, print, 1);
    lua_setglobal(L, "print");
    lua_newtable(L);
    using LuaBinding = std::pair<const char *, lua_CFunction>;
    for (const auto &binding : {LuaBinding{"on", on}, {"off", off}, {"log", log}, {"call", native_call},
                               {"_on_command_capture", on_command_capture<>}, {"_on_command_completion", on_command_capture<true>},
                               {"invoke", typed_call}, {"binding_kind", native_binding_kind}, {"bindings", native_bindings},
                               {"binding_signature",native_binding_signature},
                               {"send_mod_event",send_mod_event},{"publish_mod_snapshot",publish_mod_snapshot},{"read_mod_snapshot",read_mod_snapshot},
                               {"request_self_reload", request_self_reload}, {"reload_status", reload_status},
                               {"save_new_data", save_new_data}, {"read_data", read_data}, {"list_data", list_data}}) {
        lua_pushlightuserdata(L, mod.get());
        lua_pushcclosure(L, binding.second, 1);
        lua_setfield(L, -2, binding.first);
    }
    lua_json::install(L);
    lua_pushstring(L, mod->name.c_str()); lua_setfield(L, -2, "mod_name");
    lua_pushstring(L, FDKSS_SDK_VERSION); lua_setfield(L, -2, "version");
    lua_setglobal(L, "fdk");
    // Root references resolve on every access; they never cache engine pointers.
    constexpr char object_api[] = R"lua(
        function fdk.set_overlay_text(text,...)
            assert(select('#',...)==0 and fdk.binding_kind('game.overlay')=='string','mod overlay unavailable')
            if text~=nil then
                assert(type(text)=='string' and #text<=4096 and utf8.len(text) and
                    not text:gsub('[\t\r\n]',''):find('%c'),'expected up to 4096 bytes of UTF-8 display text')
            end
            return fdk.publish_mod_snapshot('overlay_text',1,text)
        end
        function fdk.on_mod_event(provider,channel,version,callback,...)
            assert(type(provider)=='string' and provider:match('^[A-Za-z0-9_-]+$'),'invalid mod event provider')
            assert(type(channel)=='string' and #channel<=64 and channel:match('^[A-Za-z0-9_-]+$'),'invalid mod event channel')
            assert(math.type(version)=='integer' and version>=1 and version<=0x7fffffff,'invalid mod event version')
            assert(type(callback)=='function' and select('#',...)==0,'expected a mod event callback')
            return fdk.on('mod.'..provider..'.'..channel..'.'..version,callback)
        end
        function fdk.mod_panel(operation,...)
            assert(select('#',...)==0 and (operation=='open' or operation=='selected' or operation=='close'),
                   'expected open, selected or close')
            return fdk.invoke('game.mod_panel',operation)
        end
        function fdk.set_assets_enabled(enabled,...)
            assert(fdk.binding_kind('game.asset_provider')=='typed','mod asset overlay unavailable')
            assert(type(enabled)=='boolean' and select('#',...)==0,'expected one boolean')
            if enabled then return fdk.publish_mod_snapshot('assets_suspended',1,nil) end
            return fdk.publish_mod_snapshot('assets_suspended',1,'1')
        end
        function fdk.set_asset_exclusions(keys,...)
            assert(fdk.binding_kind('game.asset_provider')=='typed','mod asset overlay unavailable')
            assert(type(keys)=='table' and select('#',...)==0,'expected an array of asset keys')
            local n,ordered,seen=0,{},{}
            for i in next,keys do
                n=n+1
                assert(n<=64 and math.type(i)=='integer' and i>=1 and i<=64,'expected up to 64 asset keys')
            end
            for i=1,n do
                local key=rawget(keys,i)
                assert(type(key)=='string','expected a dense array of asset keys')
                fdk.asset_provider(key)
                key=key:lower():gsub('\\','/')
                assert(not seen[key],'duplicate asset key')
                seen[key]=true
                ordered[i]=key
            end
            table.sort(ordered)
            local bytes=n>0 and table.concat(ordered,'\n') or nil
            return fdk.publish_mod_snapshot('asset_exclusions',1,bytes)
        end
        function fdk.asset_provider(key,...)
            assert(type(key)=='string' and select('#',...)==0,'expected one logical asset key')
            return fdk.invoke('game.asset_provider',key)
        end
        local function resource_copy(hp, max_hp, ep, max_ep, cp, max_cp)
            if hp == nil then return nil end
            return {hp=hp, max_hp=max_hp, ep=ep, max_ep=max_ep, cp=cp, max_cp=max_cp}
        end
        function fdk.player_resources()
            if fdk.binding_kind('engine.player_resources')~='typed' and
               fdk.binding_kind('engine.player_health_sample')=='typed' then
                local hp, max_hp=fdk.invoke('engine.player_health_sample')
                return resource_copy(hp,max_hp)
            end
            return resource_copy(fdk.invoke('engine.player_resources'))
        end
        function fdk.application_viewport_snapshot(...)
            assert(select('#',...)==0,'application_viewport_snapshot expects no arguments')
            local x,y,width,height=fdk.invoke('engine.application_viewport')
            if x==nil then return nil end
            assert(math.type(x)=='integer' and math.type(y)=='integer' and x>=0 and y>=0 and x<=65535 and y<=65535 and
                   math.type(width)=='integer' and math.type(height)=='integer' and width>0 and height>0 and
                   width<=65535 and height<=65535,'invalid application viewport')
            return {x=x,y=y,width=width,height=height}
        end
        function fdk.current_scene_snapshot(...)
            assert(select('#',...)==0,'current_scene_snapshot expects no arguments')
            local result=table.pack(fdk.invoke('engine.current_scene'))
            if result[1]==nil then
                assert(result.n==1,'invalid unavailable current scene field')
                return nil
            end
            local kind,value=result[1],result[2]
            assert(result.n==2 and (kind=='path' or kind=='name') and type(value)=='string' and
                   #value>0 and #value<=(kind=='path' and 255 or 31) and
                   not value:find('[^ -~]'),'invalid current scene field')
            return {kind=kind,value=value,atomic=false}
        end
        local function sky_scene_identity()
            local result = table.pack(fdk.invoke('engine.get', 'scene', 'map_id'))
            assert(result.n == 1, 'invalid Sky map identifier result count')
            local value = result[1]
            if value == nil or value == '' then return nil end
            assert(type(value) == 'string' and #value <= 31 and not value:find('[^ -~]'), 'invalid Sky map identifier')
            return {kind = 'map_id', value = value, atomic = false}
        end
        local function scene_identity_reader()
            if fdk.binding_kind('engine.current_scene') == 'typed' then return fdk.current_scene_snapshot end
            if fdk.binding_kind('engine.get') == 'typed' and fdk.binding_kind('engine.property_schema') == 'typed' then
                return sky_scene_identity
            end
            error('scene identity is unavailable on this attachment', 3)
        end
        function fdk.scene_identity(...)
            assert(select('#', ...) == 0, 'scene_identity takes no arguments')
            return scene_identity_reader()()
        end
        function fdk.scene_load_snapshot(...)
            assert(select('#',...)==0,'scene_load_snapshot expects no arguments')
            local sequence,path,succeeded=fdk.invoke('engine.scene_load')
            if sequence==nil then return nil end
            return {sequence=sequence,path=path,succeeded=succeeded}
        end
        function fdk.scene_load_history(...)
            assert(select('#',...)==0,'scene_load_history expects no arguments')
            local v=table.pack(fdk.invoke('engine.scene_load_history'))
            assert(v.n==3,'invalid Scene load history arity')
            local first,wrapped,packed=table.unpack(v,1,3)
            assert(math.type(first)=='integer' and first>=0 and type(wrapped)=='boolean' and
                   type(packed)=='string' and #packed<=32*257 and #packed%257==0,
                   'invalid Scene load history bounds')
            local count=#packed//257
            assert((count==0 and first==0 and not wrapped) or
                   (count>0 and first>=1 and first<=math.maxinteger-(count-1) and (first==1 or count==32)),
                   'invalid Scene load history sequence range')
            local entries={}
            for at=1,#packed,257 do
                local result,raw=string.unpack('<I1c256',packed,at)
                local end_at=raw:find('%z')
                assert(result<=1 and end_at and end_at>1 and raw:sub(end_at):match('^%z+$'),
                       'invalid Scene load history record')
                local path=raw:sub(1,end_at-1)
                assert(not path:find('[^ -~]'),'invalid Scene load history path')
                entries[#entries+1]={sequence=first+#entries,path=path,succeeded=result==1}
            end
            return {entries=entries,truncated=first>1 or wrapped,sequence_wrapped=wrapped}
        end
        function fdk.title_phase_snapshot(...)
            assert(select('#',...)==0,'title_phase_snapshot expects no arguments')
            local samples,position,current,requested,frames,age,thread=fdk.invoke('engine.title_phase')
            if samples==nil then return nil end
            return {samples=samples,stack_position=position,state_id=current,requested_state_id=requested,
                frame_count=frames,age_milliseconds=age,update_thread=thread}
        end
        function fdk.application_timing_snapshot(...)
            assert(select('#',...)==0,'application_timing_snapshot expects no arguments')
            local values=table.pack(fdk.invoke('engine.application_timing'))
            assert(values.n==3,'invalid application timing arity')
            local count,delta,fps=table.unpack(values,1,3)
            assert(math.type(count)=='integer' and count>=0 and count<=0xffffffff and
                   type(delta)=='number' and delta>=0 and delta<=60 and
                   type(fps)=='number' and fps>=0 and fps<=10000,'invalid application timing')
            return {update_counter=count,delta_seconds=delta,reported_fps=fps}
        end
        local function float32_word(n)
            assert(type(n)=='number' and n==n+0.0,'expected a finite float32 value')
            local raw=string.unpack('<I8',string.pack('<d',n))
            local sign=(raw>>32)&0x80000000
            local exponent=(raw>>52)&0x7ff
            local fraction=raw&0x000fffffffffffff
            if exponent==0 and fraction==0 then return sign end
            if exponent>=897 and exponent<=1150 and (fraction&0x1fffffff)==0 then
                return sign | ((exponent-896)<<23) | (fraction>>29)
            end
            if exponent>=874 and exponent<=896 then
                local shift=926-exponent
                local mantissa=(1<<52)|fraction
                if (mantissa&((1<<shift)-1))==0 then return sign | (mantissa>>shift) end
            end
            error('expected an exactly representable finite float32')
        end
        function fdk.framework_timing_snapshot(...)
            assert(select('#',...)==0,'framework_timing_snapshot expects no arguments')
            local v=table.pack(fdk.invoke('engine.framework_timing'))
            assert(v.n==6,'invalid framework timing arity')
            for i=1,4 do
                local n=v[i]
                assert(math.type(n)=='float','invalid framework timing number tag')
                float32_word(n)
            end
            assert(math.type(v[5])=='integer' and v[5]>=0 and
                math.type(v[6])=='integer' and v[6]>=0,'invalid framework timing history')
            local capacity=16
            if v[5]>=16 or v[6]>16 then
                local ok,build=pcall(fdk.call,'game.build_sha256')
                if ok and build=='d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b' then capacity=30 end
            end
            assert(v[5]<capacity and v[6]<=capacity,'invalid framework timing history')
            return {clamped_step_seconds=v[1],scaled_step_seconds=v[2],smoothed_step_seconds=v[3],
                time_scale=v[4],history_next=v[5],history_count=v[6],atomic=false}
        end
    )lua" R"lua(
        function fdk.scene_actors_snapshot(...)
            assert(select('#',...)==0,'scene_actors_snapshot expects no arguments')
            local v=table.pack(fdk.invoke('engine.scene_actors'))
            if v.n==1 and v[1]==nil then return nil end
            assert(v.n==3,'invalid scene actors arity')
            local count,scenes,bytes=table.unpack(v,1,3)
            assert(math.type(count)=='integer' and count>=0 and count<=4096 and
                   math.type(scenes)=='integer' and scenes>=1 and scenes<=128 and
                   type(bytes)=='string' and #bytes==count*172,'invalid scene actors bounds')
            local actors={}
            for at=1,#bytes,172 do
                local length,hash,flags,class,name=string.unpack('<I4I4I4c128c32',bytes,at)
                local zero=class:find('\0',1,true)
                assert(zero and zero>1 and class:sub(zero):match('^%z+$'),'invalid scene actors class padding')
                class=class:sub(1,zero-1)
                assert(not class:find('[^ -~]'),'invalid scene actors class text')
                assert(length<=31 and not name:sub(1,length):find('\0',1,true) and
                       name:sub(length+1):match('^%z+$'),'invalid scene actors name padding')
                local hex={}
                for i=1,length do hex[i]=string.format('%02x',name:byte(i)) end
                actors[#actors+1]={class_name=class,name_hex=table.concat(hex),name_hash=hash,update_flags=flags}
            end
            return {actor_count=count,scene_count=scenes,actors=actors,atomic=false}
        end
        local function widen_float32(word)
            local exponent=(word>>23)&0xff
            local fraction=word&0x7fffff
            assert(exponent~=255,'nonfinite transform component')
            -- Integer decoding preserves float32 subnormals under DAZ and FTZ.
            local n
            if exponent==0 then n=fraction*2^-149
            else n=(0x800000|fraction)*2^(exponent-150) end
            if (word&0x80000000)~=0 then return -n end
            return n
        end
        local function unpack_actor_components(bytes, at)
            local x,y,z,qx,qy,qz,qw=string.unpack('<I4I4I4I4I4I4I4',bytes,at)
            return {widen_float32(x),widen_float32(y),widen_float32(z)},
                   {widen_float32(qx),widen_float32(qy),widen_float32(qz),widen_float32(qw)}
        end
        function fdk.rotate_vector(rotation_xyzw,vector,...)
            assert(select('#',...)==0,'rotate_vector expects a quaternion and a vector')
            local function pack_components(values,count)
                assert(type(values)=='table' and getmetatable(values)==nil,'expected an array of components')
                for index in next,values do
                    assert(math.type(index)=='integer' and index>=1 and index<=count,'unexpected component')
                end
                local words={}
                for index=1,count do words[index]=string.pack('<I4',float32_word(values[index])) end
                return table.concat(words)
            end
            local packed=pack_components(rotation_xyzw,4)..pack_components(vector,3)
            local result=table.pack(fdk.invoke('engine.rotate_vector',packed))
            assert(result.n==1 and type(result[1])=='string' and #result[1]==12,'invalid rotated vector')
            local x,y,z=string.unpack('<I4I4I4',result[1])
            return {widen_float32(x),widen_float32(y),widen_float32(z)}
        end
        local function valid_actor_class(class)
            return type(class)=='string' and #class>0 and #class<128 and not class:find('[^ -~]')
        end
        function fdk.scene_actor_class_ancestry(class_name, ...)
            assert(select('#',...)==0 and valid_actor_class(class_name),'expected one printable Actor class name')
            local arity=table.pack(fdk.invoke('engine.scene_actor_class_ancestry',class_name))
            assert(arity.n==1,'invalid Scene Actor ancestry arity')
            local encoded=arity[1]
            if encoded==nil then return nil end
            assert(type(encoded)=='string' and #encoded>=1 and #encoded<=639,'invalid Scene Actor ancestry bytes')
            local names,seen={},{}
            for name in (encoded..'\n'):gmatch('(.-)\n') do
                assert(#names<5 and valid_actor_class(name) and not seen[name],'invalid Scene Actor ancestry entry')
                names[#names+1]=name
                seen[name]=true
            end
            assert(names[1]==class_name and names[#names]=='.?AVActor@fdk@@','invalid Scene Actor ancestry endpoints')
            return names
        end
        local class_ancestry=fdk.scene_actor_class_ancestry
        local function declared_subclass(leaf,base)
            local names=class_ancestry(leaf)
            assert(names,'Scene inventory class is absent from the pinned ancestry')
            for i=2,#names do
                if names[i]==base then return true end
            end
            return false
        end
        local max_tree_actors=8192
        local function decode_scene_nodes(scenes,bytes,max_total)
            assert(type(bytes)=='string' and #bytes==136*scenes,'invalid Scene node bytes')
            local nodes,total,last_parent={},0,0
            for i=1,scenes do
                local parent,count,name=string.unpack('<I4I4c128',bytes,1+136*(i-1))
                local zero=name:find('\0',1,true)
                assert(zero and name:sub(zero):match('^%z+$'),'invalid Scene class padding')
                name=name:sub(1,zero-1)
                assert(valid_actor_class(name) and parent<i and (parent==0)==(i==1)
                       and parent>=last_parent,'invalid Scene class or parent')
                local depth=parent==0 and 0 or nodes[parent].depth+1
                total=total+count
                assert(depth<=16 and count<=4096 and total<=(max_total or 4096),'invalid Scene depth or Actor count')
                nodes[i]={class_name=name,parent_index=parent~=0 and parent or nil,depth=depth,actor_count=count}
                last_parent=parent
            end
            return nodes,total
        end
    )lua" R"lua(
        local function copy_scene_path(path)
            local count,copy=0,{}
            for key in next,path do
                assert(math.type(key)=='integer' and key>=1 and key<=17,'invalid Scene path index')
                count=count+1
            end
            assert(count>=1,'expected a root Scene path')
            for i=1,count do
                local part=rawget(path,i)
                assert(type(part)=='table','expected a dense Scene path')
                local class,ordinal=rawget(part,'class_name'),rawget(part,'ordinal')
                assert(valid_actor_class(class) and math.type(ordinal)=='integer' and
                       ordinal>=1 and ordinal<=128 and (i>1 or ordinal==1),'invalid Scene path segment')
                copy[i]={class_name=class,ordinal=ordinal}
            end
            return copy
        end
        local function encode_scene_path(path)
            local bytes={}
            for i,part in ipairs(path) do bytes[i]=string.pack('<I1s1',part.ordinal,part.class_name) end
            return table.concat(bytes)
        end
    )lua" R"lua(
        local function checked_actor_slot(path,direct_slot,expected_class,expected_name,max_slot,extra)
            assert(extra==0 and type(path)=='table' and math.type(direct_slot)=='integer' and
                   direct_slot>=1 and direct_slot<=max_slot and valid_actor_class(expected_class) and
                   (expected_name==nil or (type(expected_name)=='string' and #expected_name<=31 and not expected_name:find('%z'))),
                   'expected Scene path, direct slot, exact Actor class and optional stored name')
            return copy_scene_path(path)
        end
        local function pack_sky_scene_path(path)
            local ordinals={}
            for i,part in ipairs(path) do
                if part.class_name~='.?AVScene@fieldmap@sora@@' then return nil end
                ordinals[i]=part.ordinal
            end
            return string.pack('<'..string.rep('I4',#ordinals),table.unpack(ordinals))
        end
        local function guarded_actor_slot_token(path,direct_slot,expected_class,expected_name)
            local packed=pack_sky_scene_path(path)
            if not packed then return nil end
            local response=table.pack(fdk.invoke('engine.scene_actor_at_path',packed,direct_slot,expected_class,expected_name))
            local token=response[1]
            assert(response.n==1 and (token==nil or (type(token)=='string' and token:sub(1,1)=='@')),
                   'invalid guarded Scene slot lookup result')
            return token
        end
        function fdk.scene_actor_at_path(path,direct_slot,expected_class,expected_name,...)
            path=checked_actor_slot(path,direct_slot,expected_class,expected_name,16384,select('#',...))
            assert(fdk.binding_kind('engine.scene_actor_at_path')=='typed','guarded Scene slot lookup unavailable')
            local token=guarded_actor_slot_token(path,direct_slot,expected_class,expected_name)
            return token and fdk.object(token)
        end
        local function guarded_slot_values(token,path,slot,class_name,expected_name,names)
            local snapshot=fdk.object(token):copy_properties(names)
            local values=snapshot and snapshot.values
            assert(values and (values.class==nil or values.class==class_name) and
                   (expected_name==nil or values.name==nil or values.name==expected_name) and
                   guarded_actor_slot_token(path,slot,class_name,values.name or expected_name)==token,
                   'Scene slot changed during property copy')
            return values
        end
        local function sibling_ordinals(nodes)
            local ordinals,counts={},{}
            local previous=-1
            for i,node in ipairs(nodes) do
                local parent=node.parent_index or 0
                if parent~=previous then counts={}; previous=parent end
                local ordinal=(counts[node.class_name] or 0)+1
                counts[node.class_name],ordinals[i]=ordinal,ordinal
            end
            return ordinals
        end
        local function resolve_scene_path(nodes,ordinals,path)
            local parent=nil
            for _,part in ipairs(path) do
                local found
                for i,node in ipairs(nodes) do
                    if node.parent_index==parent and node.class_name==part.class_name and ordinals[i]==part.ordinal then
                        found=i
                        break
                    end
                end
                if not found then return nil end
                parent=found
            end
            return parent
        end
        local function containing_path(nodes,ordinals,index)
            local path={}
            while index do
                local node=nodes[index]
                path[node.depth+1]={class_name=node.class_name,ordinal=ordinals[index]}
                index=node.parent_index
            end
            return path
        end
    )lua" R"lua(
        local kyoto_actor_class='.?AVActor@chara@tx2@@'
        local selector_page='engine.scene_actor_selector_page'
        local function valid_actor_selector(value)
            return math.type(value)=='integer' and value>=0 and value<=0xffffffff
        end
        local function copy_actor_metadata(binding, with_spatial, keep_pose, ...)
            local class_filter,slot_filter,name_filter,include_derived=...
            local by_selector=binding=='engine.scene_actor_by_selector'
            if by_selector then class_filter,slot_filter=kyoto_actor_class,nil end
            local selected_health=binding=='engine.scene_actor_selected_health_page'
            local selected_nordics_health=binding=='engine.scene_actor_selected_nordics_health_page'
            local selected_resources=binding=='engine.scene_actor_selected_resources_page'
            local selected_status=selected_health or selected_nordics_health or selected_resources
            local page=selected_status or binding==selector_page or binding=='engine.scene_actor_page' or binding=='engine.scene_actor_page_by_path'
            if page then class_filter,slot_filter,name_filter,include_derived=select(4,...),nil,nil,select(5,...) end
            local second_name
            if binding=='engine.scene_actor_tree_details' and type(include_derived)=='string' then
                second_name,include_derived=include_derived,false
            end
            if type(slot_filter)=='boolean' then include_derived,slot_filter=slot_filter,nil end
            local matched=include_derived and {} or nil
            local v=table.pack(fdk.invoke(binding,...))
            if v.n==1 and v[1]==nil then return nil end
            local locators=by_selector or binding=='engine.scene_actor_slot_matches'
            local indexed=page or locators or binding=='engine.scene_actor_tree_details'
            local filtered_page=page and class_filter~=nil
            assert(v.n==(by_selector and 10 or filtered_page and 9 or (locators or selected_status or binding==selector_page) and 8 or indexed and 7 or 5),
                   'invalid scene actor metadata arity')
            local count,scenes,fields,mask,bytes=table.unpack(v,1,5)
            local stride=with_spatial and 240 or 212
            local record_limit=by_selector and 1 or page and select(3,...) or 4096
            assert(math.type(count)=='integer' and count>=0 and count<=record_limit and
                   math.type(scenes)=='integer' and scenes>=1 and scenes<=128 and
                   math.type(fields)=='integer' and fields>=1 and fields<=2 and
                   math.type(mask)=='integer' and mask>=0 and mask<(1<<fields) and
                   type(bytes)=='string' and #bytes==count*stride,'invalid scene actor metadata bounds')
            assert(not slot_filter or slot_filter<=fields,'copied Actor slot is unavailable')
            local hashes,actors,nul={},{},string.char(0)
            for i=1,fields do hashes[i]=(mask&(1<<(i-1)))~=0 end
            for at=1,#bytes,stride do
                local flags,class,l1,h1,b1,l2,h2,b2=string.unpack('<I4c128I4I4c32I4I4c32',bytes,at)
                local zero=class:find(nul,1,true)
                assert(zero and zero>1 and class:sub(zero):match('^%z+$'),'invalid scene actor metadata class padding')
                class=class:sub(1,zero-1)
                assert(not class:find('[^ -~]'),'invalid scene actor metadata class text')
                if class_filter and class~=class_filter then
                    assert(matched,'unexpected copied Actor class')
                    if not matched[class] then
                        assert(declared_subclass(class,class_filter),'unexpected copied Actor subclass')
                        matched[class]=true
                    end
                end
                local strings,slots={},{{l1,h1,b1},{l2,h2,b2}}
                for i,slot in ipairs(slots) do
                    local length,hash,raw=slot[1],slot[2],slot[3]
                    if i>fields then
                        assert(length==0 and hash==0 and raw:match('^%z+$'),'invalid unused metadata slot')
                    else
                        local copied=raw:sub(1,length)
                        assert(length<=31 and not copied:find(nul,1,true) and
                               raw:sub(length+1):match('^%z+$'),'invalid metadata string padding')
                        assert(i~=slot_filter or copied==name_filter or copied==second_name,'unexpected copied Actor name')
                        local copied_hash=nil
                        if hashes[i] then copied_hash=hash else assert(hash==0,'invalid absent metadata hash') end
                        local hex={}
                        for n=1,length do hex[n]=string.format('%02x',raw:byte(n)) end
                        strings[i]={hex=table.concat(hex),hash=copied_hash}
                    end
                end
                local row={class_name=class,update_flags=flags,strings=strings}
                if with_spatial then
                    row.translation,row.rotation_xyzw=unpack_actor_components(bytes,at+212)
                    if keep_pose and count==1 then row.pose=bytes:sub(at+212,at+239) end
                end
                actors[#actors+1]=row
            end
            local nodes,tree_count
            if indexed then
                assert(type(v[6])=='string' and #v[6]==4*count,'invalid Scene index bytes')
                nodes,tree_count=decode_scene_nodes(scenes,v[7],(page or by_selector) and max_tree_actors)
                if locators then
                    assert(type(v[8])=='string' and #v[8]==4*count,'invalid matching Actor slot bytes')
                end
                local last,used,last_slot=0,0,0
                for i,row in ipairs(actors) do
                    local index=string.unpack('<I4',v[6],4*i-3)
                    assert(nodes[index] and index>=last,'invalid containing Scene index')
                    used=index==last and used+1 or 1
                    assert(used<=nodes[index].actor_count,'too many matches in Scene')
                    if locators then
                        if index~=last then last_slot=0 end
                        local slot=string.unpack('<I4',v[8],4*i-3)
                        assert(slot>last_slot and slot<=nodes[index].actor_count,'invalid matching Actor slot')
                        row.slot,last_slot=slot,slot
                    end
                    row.scene_index,last=index,index
                end
            end
            local copy={actor_count=count,scene_count=scenes,string_hashes=hashes,actors=actors,nodes=nodes,atomic=false}
            if filtered_page then
                assert(type(v[8])=='string' and #v[8]==4*count and math.type(v[9])=='integer','invalid Actor page slots')
                for i,row in ipairs(actors) do row.slot=string.unpack('<I4',v[8],4*i-3) end
                copy.next_match=v[9]
            end
            if by_selector then
                local matches,key=v[9],v[10]
                assert(math.type(matches)=='integer' and matches>=0 and count==(matches==1 and 1 or 0),
                       'invalid Scene Actor selector match count')
                if count==1 then
                    assert(valid_actor_selector(key) and key==select(2,...),'unexpected Scene Actor selector')
                    actors[1].actor_selector=key
                else
                    assert(key==nil,'unexpected selector without a unique Actor')
                end
                copy.selector_matches=matches
            elseif binding==selector_page then
                local actor=actors[1]
                if actor and actor.class_name==kyoto_actor_class then
                    assert(valid_actor_selector(v[8]),'invalid Scene Actor selector')
                    actor.actor_selector=v[8]
                else
                    assert(v[8]==nil,'unexpected Scene Actor selector')
                end
            elseif (selected_health or selected_nordics_health) and v[8]~=nil then
                assert(count==1 and type(v[8])=='string' and #v[8]==8,'invalid selected Actor health copy')
                local hp,max_hp=string.unpack(selected_nordics_health and '<ff' or '<i4i4',v[8])
                assert(hp>=0 and hp<math.huge and max_hp>=0 and max_hp<math.huge,'invalid selected Actor health values')
                copy.selected_values={hp=hp,max_hp=max_hp}
            elseif selected_resources and v[8]~=nil then
                assert(count==1 and type(v[8])=='string' and #v[8]==24,'invalid selected Actor resource copy')
                local hp,max_hp,ep,max_ep,cp,max_cp=string.unpack('<i4i4i4i4i4i4',v[8])
                assert(hp>=0 and hp<=max_hp and ep>=0 and ep<=max_ep and cp>=0 and cp<=max_cp,
                       'invalid selected Actor resource values')
                copy.selected_values=resource_copy(hp,max_hp,ep,max_ep,cp,max_cp)
                -- The selected CP setter still uses the smaller, full traversal.
                copy.resource_edit_scope=tree_count<=4096
            end
            return copy
        end
        function fdk.scene_actor_metadata_snapshot(...)
            assert(select('#',...)==0,'scene_actor_metadata_snapshot expects no arguments')
            return copy_actor_metadata('engine.scene_actor_metadata',false,false)
        end
        local function name_count_selection(slot,name,class_name)
            assert(math.type(slot)=='integer' and slot>=1 and slot<=2 and type(name)=='string' and
                   #name<=31 and not name:find('%z') and (class_name==nil or valid_actor_class(class_name)),
                   'expected a stored Actor string slot, bytes and optional exact class')
        end
        function fdk.scene_actor_name_count(slot,name,class_name,...)
            assert(select('#',...)==0,'scene_actor_name_count accepts one stored name selection')
            name_count_selection(slot,name,class_name)
            local result=table.pack(fdk.invoke('engine.scene_actor_name_count',slot,name,class_name))
            if result.n==1 and result[1]==nil then return nil end
            local count,scenes=result[1],result[2]
            assert(result.n==2 and math.type(count)=='integer' and count>=0 and count<=4096 and
                   math.type(scenes)=='integer' and scenes>=1 and scenes<=128,'invalid stored Actor name count')
            return {slot=slot,stored_name=name,class_name=class_name,count=count,scene_count=scenes,atomic=false}
        end
        local function details_snapshot(binding,...)
            local class,slot,name,derived=...
            local count=select('#',...)
            assert(count==0 or (count==1 and valid_actor_class(class)) or
                   (count==2 and valid_actor_class(class) and type(slot)=='boolean') or
                   ((count==3 or (count==4 and type(derived)=='boolean')) and
                    (valid_actor_class(class) or (class==nil and not derived)) and
                    math.type(slot)=='integer' and slot>=1 and slot<=2 and
                    type(name)=='string' and #name<=31 and not name:find('%z')),
                   'scene_actor_details_snapshot expects a class, optional stored bytes and optional derived selection')
            return copy_actor_metadata(binding,true,false,...)
        end
        function fdk.scene_actor_details_snapshot(...)
            return details_snapshot('engine.scene_actor_details',...)
        end
        function fdk.scene_actor_tree_details_snapshot(...)
            return details_snapshot('engine.scene_actor_tree_details',...)
        end
        local function read_actor_page(first_slot,limit,class_name,include_derived,scene_index,path,selected_binding)
            assert(math.type(first_slot)=='integer' and first_slot>=1 and first_slot<=4096 and
                   math.type(limit)=='integer' and limit>=1 and limit<=64 and (class_name==nil or valid_actor_class(class_name)) and
                   (include_derived==nil or (type(include_derived)=='boolean' and (class_name or not include_derived))),
                   'invalid first slot, Actor page size, class or inheritance selection')
            local binding,selection='engine.scene_actor_page',scene_index
            if path then
                binding=selected_binding or 'engine.scene_actor_page_by_path'
                selection=encode_scene_path(path)
            end
            local copy
            if include_derived then copy=copy_actor_metadata(binding,true,false,selection,first_slot,limit,class_name,true)
            elseif class_name then copy=copy_actor_metadata(binding,true,false,selection,first_slot,limit,class_name)
            else copy=copy_actor_metadata(binding,true,false,selection,first_slot,limit) end
            if not copy then return nil end
            if path then scene_index=resolve_scene_path(copy.nodes,sibling_ordinals(copy.nodes),path) end
            local node=copy.nodes[scene_index]
            local count=node and node.actor_count or 0
            local maximum=math.max(0,math.min(limit,count-first_slot+1))
            assert(copy.actor_count<=maximum and (class_name or copy.actor_count==maximum),'invalid direct Actor page count')
            local last=first_slot-1
            for i,actor in ipairs(copy.actors) do
                assert(actor.scene_index==scene_index,'Actor page contains a different Scene')
                if class_name then
                    assert(actor.slot>last and actor.slot<=count,'invalid matching Actor slot')
                else actor.slot=first_slot+i-1 end
                last=actor.slot
            end
            local following=first_slot+copy.actor_count
            if class_name then
                following=copy.next_match
                assert(following==0 or (copy.actor_count==limit and following>last and following<=count),'invalid next matching slot')
                if following==0 then following=count+1 end
            end
            return {scene_index=scene_index,scene=node,first_slot=first_slot,actors=copy.actors,
                    next_slot=following<=count and following or nil,selected_values=copy.selected_values,
                    resource_edit_scope=copy.resource_edit_scope,atomic=false}
        end
    )lua" R"lua(
        function fdk.scene_actor_page(scene_index,first_slot,limit,class_name,include_derived,...)
            assert(select('#',...)==0 and math.type(scene_index)=='integer' and scene_index>=1 and scene_index<=128,
                   'invalid Scene index')
            return read_actor_page(first_slot,limit,class_name,include_derived,scene_index)
        end
        function fdk.scene_actor_page_by_path(path,first_slot,limit,class_name,include_derived,...)
            assert(select('#',...)==0 and type(path)=='table','expected a Scene path')
            return read_actor_page(first_slot,limit,class_name,include_derived,nil,copy_scene_path(path))
        end
        local function stored_hex(name)
            return (name:gsub('.',function(c) return string.format('%02x',c:byte()) end))
        end
        local function stored_bytes(hex)
            return (hex:gsub('..',function(pair) return string.char(tonumber(pair,16)) end))
        end
        local function actor_locator(actor,path)
            local first_name=stored_bytes(actor.strings[1].hex)
            return {path=path,direct_slot=actor.slot,class_name=actor.class_name,first_name=first_name}
        end
    )lua" R"lua(
        do
            local function padded_slot_field(bytes)
                local zero=bytes:find('\0',1,true)
                assert(zero and bytes:sub(zero):match('^%z+$'),'invalid Scene slot locator padding')
                return bytes:sub(1,zero-1)
            end
            function fdk.scene_actor_slots_by_path(path,first_slot,limit,...)
                assert(select('#',...)==0 and type(path)=='table' and math.type(first_slot)=='integer' and
                       first_slot>=1 and first_slot<=4096 and math.type(limit)=='integer' and limit>=1 and limit<=64,
                       'expected a Scene path, first slot 1..4096 and page size 1..64')
                path=copy_scene_path(path)
                local binding='engine.scene_actor_slots_by_path'
                local slots,count,next_slot,scene_index={}
                if fdk.binding_kind(binding)=='typed' then
                    local packed=pack_sky_scene_path(path)
                    if not packed then return nil end
                    local wire=table.pack(fdk.invoke(binding,packed,first_slot,limit))
                    if wire.n==1 and wire[1]==nil then return nil end
                    count,next_slot=wire[1],wire[2]
                    assert(wire.n==3 and math.type(count)=='integer' and count>=0 and count<=16384 and
                           math.type(next_slot)=='integer' and type(wire[3])=='string' and #wire[3]%164==0,
                           'invalid Scene slot locator page')
                    local end_slot=math.min(count,4096,first_slot+limit-1)
                    local following=end_slot>=first_slot and end_slot<math.min(count,4096) and end_slot+1 or 0
                    assert(next_slot==following and #wire[3]//164<=math.max(0,end_slot-first_slot+1),'invalid Scene slot continuation')
                    local previous=first_slot-1
                    for at=1,#wire[3],164 do
                        local slot,class,stored=string.unpack('<I4c128c32',wire[3],at)
                        class=padded_slot_field(class)
                        assert(slot>previous and slot<=end_slot and valid_actor_class(class),'invalid Scene slot locator')
                        previous=slot
                        slots[#slots+1]={path=copy_scene_path(path),direct_slot=slot,class_name=class,first_name=padded_slot_field(stored)}
                    end
                    if next_slot==0 then next_slot=nil end
                else
                    assert(fdk.binding_kind('engine.scene_actor_page_by_path')=='typed','Scene slot pages unavailable')
                    local page=read_actor_page(first_slot,limit,nil,nil,nil,path)
                    if not page or not page.scene then return nil end
                    count,next_slot,scene_index=page.scene.actor_count,page.next_slot,page.scene_index
                    for i,actor in ipairs(page.actors) do slots[i]=actor_locator(actor,copy_scene_path(path)) end
                end
                local examined=math.max(0,math.min(count,4096,first_slot+limit-1)-first_slot+1)
                return {first_slot=first_slot,slot_count=count,examined_slots=examined,skipped_slots=examined-#slots,
                        next_slot=next_slot,scene_index=scene_index,slots=slots,truncated=count>4096,atomic=false}
            end
        end
    )lua" R"lua(
        local function separation(a,b)
            return b[1]-a[1],b[2]-a[2],b[3]-a[3]
        end
        local function finite_coordinate(value)
            return type(value)=='number' and math.abs(value+0.0)<=0x1.fffffep127
        end
        function fdk.scene_actor_pair_distance(slot,first_name,second_name,...)
            assert(select('#',...)==0 and first_name~=second_name,'expected two distinct stored names')
            name_count_selection(slot,first_name)
            name_count_selection(slot,second_name)
            local snapshot=copy_actor_metadata('engine.scene_actor_tree_details',true,false,nil,slot,first_name,second_name)
            if not snapshot then return nil end
            local result={first_count=0,second_count=0,atomic=false}
            local first,second
            local key=stored_hex(first_name)
            for _,actor in ipairs(snapshot.actors) do
                if actor.strings[slot].hex==key then first,result.first_count=actor,result.first_count+1
                else second,result.second_count=actor,result.second_count+1 end
            end
            if result.first_count==0 or result.second_count==0 then result.state='missing'
            elseif result.first_count~=1 or result.second_count~=1 then result.state='ambiguous'
            elseif first.scene_index~=second.scene_index then result.state='different_scenes'
            else
                result.state,result.scene_index='unique',first.scene_index
                local x,y,z=separation(first.translation,second.translation)
                result.delta={x,y,z}
                result.distance_squared=x*x+y*y+z*z
                result.distance=math.sqrt(result.distance_squared)
            end
            return result
        end
        function fdk.nearby_scene_actors(slot,name,limit,class_name,...)
            assert(select('#',...)==0 and math.type(limit)=='integer' and limit>=1 and limit<=64,
                   'expected a nearby Actor limit from 1 to 64')
            name_count_selection(slot,name,class_name)
            local snapshot=details_snapshot('engine.scene_actor_tree_details')
            if not snapshot then return nil end
            assert(slot<=#snapshot.string_hashes,'stored Actor slot unavailable')
            local wanted=stored_hex(name)
            local anchor,count=nil,0
            for _,actor in ipairs(snapshot.actors) do
                if actor.strings[slot].hex==wanted then
                    anchor,count=actor,count+1
                end
            end
            local result={anchor_count=count,state=count==0 and 'missing' or 'ambiguous',atomic=false}
            if count~=1 then return result end
            result.state,result.anchor,result.scene='unique',anchor,snapshot.nodes[anchor.scene_index]
            local neighbors={}
            for index,actor in ipairs(snapshot.actors) do
                if actor~=anchor and actor.scene_index==anchor.scene_index and
                   (class_name==nil or actor.class_name==class_name) then
                    local x,y,z=separation(anchor.translation,actor.translation)
                    neighbors[#neighbors+1]={actor=actor,index=index,distance_squared=x*x+y*y+z*z}
                end
            end
            table.sort(neighbors,function(a,b)
                if a.distance_squared==b.distance_squared then return a.index<b.index end
                return a.distance_squared<b.distance_squared
            end)
            result.total=#neighbors
            for i=#neighbors,limit+1,-1 do neighbors[i]=nil end
            result.neighbors=neighbors
            return result
        end
        local function read_named_transform(slot,name,class_name)
            local details=copy_actor_metadata('engine.scene_actor_details',true,true,class_name,slot,name)
            if not details then return nil end
            local count=details.actor_count
            local value={slot=slot,stored_name=name,class_name=class_name,count=count,
                         scene_count=details.scene_count,atomic=false}
            if count==1 then
                local actor=details.actors[1]
                value.state,value.actor_class='unique',actor.class_name
                value.pose=actor.pose
            else
                value.state=count==0 and 'missing' or 'ambiguous'
            end
            return value
        end
        local function unpack_transform(value)
            if value and value.pose then
                value.translation,value.rotation_xyzw=unpack_actor_components(value.pose,1)
                value.pose=nil
            end
            return value
        end
        function fdk.scene_actor_transform_snapshot(slot,name,class_name,...)
            assert(select('#',...)==0,'scene_actor_transform_snapshot accepts one stored name selection')
            name_count_selection(slot,name,class_name)
            return unpack_transform(read_named_transform(slot,name,class_name))
        end
        local function read_neighbors(bytes,total,limit,actor_count)
            assert(math.type(total)=='integer' and total>=0 and total<actor_count and
                   type(bytes)=='string' and #bytes==56*math.min(total,limit),'invalid nearby Actor count')
            local neighbors,seen={},{}
            local previous
            for at=1,#bytes,56 do
                local distance,slot,wx,wy,wz,name=string.unpack('<dI4I4I4I4c32',bytes,at)
                local x,y,z=widen_float32(wx),widen_float32(wy),widen_float32(wz)
                local zero=name:find('\0',1,true)
                assert(zero and name:sub(zero):match('^%z+$') and
                       slot>=1 and slot<=actor_count and not seen[slot] and
                       distance>=0 and distance<math.huge and
                       math.abs(x)<math.huge and math.abs(y)<math.huge and math.abs(z)<math.huge,
                       'invalid nearby Actor record')
                assert(not previous or distance>previous.distance_squared or
                       (distance==previous.distance_squared and slot>previous.scene_slot),'invalid nearby Actor order')
                seen[slot]=true
                previous={distance_squared=distance,scene_slot=slot,translation={x,y,z},stored_name=name:sub(1,zero-1)}
                neighbors[#neighbors+1]=previous
            end
            return neighbors
        end
    )lua" R"lua(
        local function read_controlled_character(binding,maximum,requested_id,include_tree,class_name,limit,member_pose,stored_name)
            local values
            if stored_name~=nil then values=table.pack(fdk.invoke(binding,class_name,limit,stored_name))
            elseif class_name then values=table.pack(fdk.invoke(binding,class_name,limit))
            elseif member_pose then values=table.pack(fdk.invoke(binding,requested_id,maximum==true,true))
            elseif requested_id then values=table.pack(fdk.invoke(binding,requested_id,maximum==true))
            elseif maximum or include_tree then values=table.pack(fdk.invoke(binding,true))
            else values=table.pack(fdk.invoke(binding)) end
            if values.n==1 and values[1]==nil then return nil end
            local party=requested_id~=nil or binding=='engine.controlled_party_member'
            local count=maximum and 5 or 4
            assert(values.n==count+(party and 2 or 0)+(requested_id and 1 or 0)+((include_tree or member_pose) and 2 or 0)+(class_name and 2 or 0),'invalid controlled character arity')
            local name,hash,scenes=table.unpack(values,1,3)
            assert(type(name)=='string' and #name<=31 and not name:find('%z') and
                   (((binding=='engine.controlled_character' or binding=='engine.controlled_character_health_i32') and hash==nil) or
                    (math.type(hash)=='integer' and hash>=0 and hash<=0xffffffff)) and
                   math.type(scenes)=='integer' and scenes>=1 and scenes<=128,'invalid controlled character values')
            local result={stored_name=name,stored_name_hash=hash,scene_count=scenes,atomic=false}
            if party then
                local id,row=values[count+1],values[count+2]
                assert(math.type(id)=='integer' and (id==1 or id==2) and math.type(row)=='integer' and
                       row>=0 and row<3,'invalid selected party member')
                result.character_id,result.party_row=id,row
                if requested_id then
                    assert(id==requested_id and type(values[count+3])=='boolean','invalid requested party member')
                    result.controlled=values[count+3]
                    if member_pose then
                        local index,pose=values[count+4],values[count+5]
                        assert(math.type(index)=='integer' and index>=1 and index<=scenes and
                               type(pose)=='string' and #pose==28,'invalid party member Scene or pose')
                        result.scene_index=index
                        result.translation,result.rotation_xyzw=unpack_actor_components(pose,1)
                    end
                end
            end
            if include_tree then
                local index=values[5]
                assert(math.type(index)=='integer' and index>=1 and index<=scenes,'invalid selected Scene index')
                local nodes=decode_scene_nodes(scenes,values[6])
                assert(nodes[index].actor_count>0,'selected Scene has no Actors')
                if class_name then
                    result.class_name,result.total=class_name,values[7]
                    result.neighbors=read_neighbors(values[8],result.total,limit,nodes[index].actor_count)
                end
                result.scene_index=index
                result.scene_path={}
                while index do
                    local node=nodes[index]
                    node.index=index
                    table.insert(result.scene_path,1,node)
                    index=node.parent_index
                end
            end
            return result,values[4],values[5]
        end
        local function read_character_pose(include_tree,class_name,limit,stored_name)
            local result,pose=read_controlled_character('engine.controlled_character',nil,nil,include_tree,class_name,limit,nil,stored_name)
            if not result then return nil end
            assert(type(pose)=='string' and #pose==28,'invalid controlled character pose')
            for offset=1,28,4 do
                assert((string.unpack('<I4',pose,offset)&0x7f800000)~=0x7f800000,'nonfinite transform component')
            end
            result.pose=pose
            return result
        end
        function fdk.controlled_character_snapshot(...)
            assert(select('#',...)==0,'controlled_character_snapshot expects no arguments')
            return unpack_transform(read_character_pose())
        end
        function fdk.controlled_character_scene_snapshot(...)
            assert(select('#',...)==0,'controlled_character_scene_snapshot expects no arguments')
            return unpack_transform(read_character_pose(true))
        end
        local function read_controlled_slot(with_pose)
            local binding=with_pose and 'engine.controlled_character_location' or 'engine.controlled_character_slot'
            local sample=table.pack(fdk.invoke(binding))
            if sample.n==1 and sample[1]==nil then return nil end
            local scenes,index,slot,class_name,name,tree=table.unpack(sample,1,6)
            assert(sample.n==(with_pose and 7 or 6) and math.type(scenes)=='integer' and scenes>=1 and scenes<=128 and
                   math.type(index)=='integer' and index>=1 and index<=scenes and math.type(slot)=='integer' and
                   valid_actor_class(class_name) and type(name)=='string' and #name<=31 and not name:find('%z'),
                   'invalid controlled character slot')
            local nodes=decode_scene_nodes(scenes,tree)
            assert(slot>=1 and slot<=nodes[index].actor_count,'invalid controlled character direct slot')
            local locator={path=containing_path(nodes,sibling_ordinals(nodes),index),direct_slot=slot,
                           class_name=class_name,first_name=name,atomic=false}
            if not with_pose then return locator end
            local pose=sample[7]
            assert(type(pose)=='string' and #pose==28,'invalid controlled character location')
            local position=unpack_actor_components(pose,1)
            return locator,nodes[index].actor_count,position
        end
        function fdk.controlled_character_slot(...)
            assert(select('#',...)==0,'controlled_character_slot expects no arguments')
            return read_controlled_slot(false)
        end
        function fdk.nearby_player_actors(class_name,limit,...)
            assert(select('#',...)==0 and valid_actor_class(class_name) and
                   math.type(limit)=='integer' and limit>=1 and limit<=64,'expected an exact Actor class and limit 1..64')
            return unpack_transform(read_character_pose(true,class_name,limit))
        end
        function fdk.player_waypoint(class_name,name,...)
            assert(select('#',...)==0 and valid_actor_class(class_name) and type(name)=='string' and
                   #name<=31 and not name:find('%z'),'expected an exact Actor class and stored name')
            local player=unpack_transform(read_character_pose(true,class_name,1,name))
            if not player then return nil end
            local count=player.total
            local target=player.neighbors[1]
            assert(not target or target.stored_name==name,'unexpected waypoint name')
            local result={state=count==0 and 'missing' or count==1 and 'unique' or 'ambiguous',
                          count=count,scene_index=player.scene_index,atomic=false}
            if count==1 then
                local x,y,z=separation(player.translation,target.translation)
                result.player_position,result.target_position=player.translation,target.translation
                result.delta,result.distance={x,y,z},math.sqrt(x*x+y*y+z*z)
                result.target_slot=target.scene_slot
            end
            return result
        end
        local function health_word(word)
            assert(math.type(word)=='integer' and word>=0 and word<=0xffffffff,'invalid controlled character health bits')
            local magnitude=word&0x7fffffff
            assert(magnitude<0x7f800000 and (magnitude==0 or word==magnitude),'invalid controlled character health')
            return word
        end
        local function integer_health_word(word)
            assert(math.type(word)=='integer' and word>=0 and word<=0x7fffffff,'invalid controlled character integer health')
            return word
        end
        local function controlled_health_binding()
            if fdk.binding_kind('engine.controlled_character_health_i32')=='typed' then
                return 'engine.controlled_character_health_i32'
            end
            return 'engine.controlled_character_health'
        end
        local function read_health_words(maximum,binding,requested_id,member_pose)
            local result,current,effective=read_controlled_character(binding,maximum,requested_id,nil,nil,nil,member_pose)
            if not result then return nil end
            result.integer_health=binding=='engine.controlled_character_health_i32'
            local checked=result.integer_health and integer_health_word or health_word
            result.current_word=checked(current)
            if maximum then result.maximum_word=checked(effective) end
            return result
        end
        local function unpack_health(result)
            if not result then return nil end
            if result.integer_health then
                result.current_hp,result.maximum_hp=result.current_word,result.maximum_word
            else
                result.current_hp=widen_float32(result.current_word)
                if result.maximum_word then result.maximum_hp=widen_float32(result.maximum_word) end
            end
            result.current_word,result.maximum_word,result.integer_health=nil,nil,nil
            return result
        end
        function fdk.controlled_character_health_snapshot(...)
            local count=select('#',...)
            local maximum=...
            assert(count==0 or (count==1 and type(maximum)=='boolean'),
                   'controlled_character_health_snapshot accepts an optional boolean')
            return unpack_health(read_health_words(maximum,controlled_health_binding()))
        end
        function fdk.controlled_party_member_snapshot(include_maximum,...)
            assert(select('#',...)==0 and (include_maximum==nil or type(include_maximum)=='boolean'),
                   'controlled_party_member_snapshot accepts an optional maximum selection')
            return unpack_health(read_health_words(include_maximum,'engine.controlled_party_member'))
        end
        function fdk.party_member_snapshot(id,include_maximum,include_pose,...)
            assert(select('#',...)==0 and math.type(id)=='integer' and (id==1 or id==2) and
                   (include_maximum==nil or type(include_maximum)=='boolean') and
                   (include_pose==nil or type(include_pose)=='boolean'),'expected party ID 1 or 2 and optional maximum and pose flags')
            return unpack_health(read_health_words(include_maximum,'engine.party_member',id,include_pose))
        end
        function fdk.scene_actor_spatial_snapshot(...)
            assert(select('#',...)==0,'scene_actor_spatial_snapshot expects no arguments')
            local v=table.pack(fdk.invoke('engine.scene_actor_spatial'))
            if v.n==1 and v[1]==nil then return nil end
            assert(v.n==3,'invalid scene actor spatial arity')
            local count,scenes,bytes=table.unpack(v,1,3)
            assert(math.type(count)=='integer' and count>=0 and count<=4096 and
                   math.type(scenes)=='integer' and scenes>=1 and scenes<=128 and
                   type(bytes)=='string' and #bytes==count*156,'invalid scene actor spatial bounds')
            local actors,nul={},string.char(0)
            for at=1,#bytes,156 do
                local class=string.unpack('<c128',bytes,at)
                local zero=class:find(nul,1,true)
                assert(zero and zero>1 and class:sub(zero):match('^%z+$'),'invalid spatial class padding')
                class=class:sub(1,zero-1)
                assert(not class:find('[^ -~]'),'invalid spatial class text')
                local translation,rotation=unpack_actor_components(bytes,at+128)
                actors[#actors+1]={class_name=class,translation=translation,rotation_xyzw=rotation}
            end
            return {actor_count=count,scene_count=scenes,actors=actors,atomic=false}
        end
        local function decode_actor_classes(bytes,actors)
            assert(type(bytes)=='string' and #bytes%132==0 and #bytes<=32*132,'invalid scene inventory class bounds')
            local classes,total,last={},0,nil
            for at=1,#bytes,132 do
                local count,name=string.unpack('<I4c128',bytes,at)
                local zero=name:find('\0',1,true)
                assert(zero and zero>1 and name:sub(zero):match('^%z+$'),'invalid scene inventory class padding')
                name=name:sub(1,zero-1)
                for i=1,#name do local byte=name:byte(i);assert(byte>=32 and byte<=126,'invalid scene inventory class text') end
                assert(count>=1 and count<=actors and (not last or last<name),'invalid scene inventory class count/order')
                total=total+count;last=name;classes[#classes+1]={class_name=name,count=count}
            end
            assert(total==actors,'scene inventory class sum differs')
            return classes
        end
        function fdk.scene_inventory_snapshot(...)
            assert(select('#',...)==0,'scene_inventory_snapshot expects no arguments')
            local values=table.pack(fdk.invoke('engine.scene_inventory'))
            if values.n==1 and values[1]==nil then return nil end
            assert(values.n==3,'invalid scene inventory arity')
            local actors,scenes,bytes=table.unpack(values,1,3)
            assert(math.type(actors)=='integer' and actors>=0 and actors<=max_tree_actors and
                   math.type(scenes)=='integer' and scenes>=1 and scenes<=128 and actors<=4096*scenes,
                   'invalid scene inventory bounds')
            local classes=decode_actor_classes(bytes,actors)
            return {actor_count=actors,scene_count=scenes,classes=classes,atomic=false}
        end
        function fdk.nordics_boss_actor_snapshot(...)
            assert(select('#',...)==0,'nordics_boss_actor_snapshot expects no arguments')
            local binding='engine.nordics_boss_actor'
            assert(fdk.binding_kind(binding)=='typed','Nordics boss Actor copy is unsupported')
            local values=table.pack(fdk.invoke(binding))
            if values.n==1 and values[1]==nil then return nil end
            assert(values.n==1 and type(values[1])=='boolean','invalid Nordics boss Actor result')
            return {present=values[1],atomic=false}
        end
    )lua" R"lua(
        function fdk.scene_tree_snapshot(with_classes,with_groups,...)
            local with_members=with_groups=='members'
            assert(select('#',...)==0 and (with_classes==nil or type(with_classes)=='boolean') and
                   (with_groups==nil or type(with_groups)=='boolean' or with_members),
                   'scene_tree_snapshot accepts optional class-count and group selections')
            local binding=with_members and 'engine.scene_tree_group_members' or
                with_groups and 'engine.scene_tree_groups' or 'engine.scene_tree'
            local values
            if with_classes then values=table.pack(fdk.invoke(binding,true))
            else values=table.pack(fdk.invoke(binding)) end
            if values.n==1 and values[1]==nil then return nil end
            local actors,scenes,bytes=table.unpack(values,1,3)
            local group_index=with_classes and 6 or 4
            local expected=group_index-1+(with_members and 2 or with_groups and 1 or 0)
            local max_total=with_groups and 4096 or max_tree_actors
            assert(values.n==expected and math.type(actors)=='integer' and actors>=0 and actors<=max_total and
                   math.type(scenes)=='integer' and scenes>=1 and scenes<=128 and
                   type(bytes)=='string' and #bytes==136*scenes,'invalid Scene tree bounds')
            local nodes,total=decode_scene_nodes(scenes,bytes,max_total)
            assert(total==actors,'direct Scene Actor counts differ from total')
            if with_classes then
                local classes=decode_actor_classes(values[4],actors)
                local matrix=values[5]
                assert(type(matrix)=='string' and #matrix==2*#classes*scenes,'invalid per-Scene class counts')
                local totals,at={},1
                for _,node in ipairs(nodes) do
                    node.classes={}
                    local sum=0
                    for col,row in ipairs(classes) do
                        local count
                        count,at=string.unpack('<I2',matrix,at)
                        totals[col]=(totals[col] or 0)+count
                        sum=sum+count
                        if count>0 then node.classes[#node.classes+1]={class_name=row.class_name,count=count} end
                    end
                    assert(sum==node.actor_count,'per-Scene class sum differs')
                end
                for col,row in ipairs(classes) do assert(totals[col]==row.count,'tree class sum differs') end
            end
            if with_groups then
                local counts=values[group_index]
                assert(type(counts)=='string' and #counts==4*scenes,'invalid per-Scene Actor group counts')
                local group_total,at=0,1
                for _,node in ipairs(nodes) do
                    node.actor_group_count,at=string.unpack('<I4',counts,at)
                    group_total=group_total+node.actor_group_count
                    assert(group_total<=4096,'Scene Actor group count exceeds bounds')
                end
                if with_members then
                    local members=values[group_index+1]
                    assert(type(members)=='string' and #members==4*group_total,'invalid Actor group member counts')
                    local member_total,index=0,1
                    for _,node in ipairs(nodes) do
                        node.actor_group_member_counts={}
                        for group=1,node.actor_group_count do
                            local count
                            count,index=string.unpack('<I4',members,index)
                            member_total=member_total+count
                            assert(member_total<=4096,'Actor group member count exceeds bounds')
                            node.actor_group_member_counts[group]=count
                        end
                    end
                end
            end
            return {actor_count=actors,scene_count=scenes,nodes=nodes,atomic=false}
        end
        function fdk.scene_paths_snapshot(...)
            assert(select('#',...)==0,'scene_paths_snapshot takes no arguments')
            local nodes
            if fdk.binding_kind('engine.scene_paths')=='typed' then
                local wire=table.pack(fdk.invoke('engine.scene_paths'))
                assert(wire.n==1,'invalid Scene path arity')
                local bytes=wire[1]
                if bytes==nil then return nil end
                assert(type(bytes)=='string' and #bytes>=8 and #bytes<=256*8 and #bytes%8==0,'invalid Scene path records')
                local total,last_parent=0,0
                nodes={}
                for i=1,#bytes//8 do
                    local parent,count=string.unpack('<I4I4',bytes,(i-1)*8+1)
                    assert(parent>=last_parent and parent<i and (parent==0)==(i==1),'invalid Scene path parent')
                    local depth=parent==0 and 0 or nodes[parent].depth+1
                    total=total+count
                    assert(depth<=16 and total<=16384,'invalid Scene path depth or slot count')
                    nodes[i]={class_name='.?AVScene@fieldmap@sora@@',parent_index=parent~=0 and parent or nil,
                              depth=depth,actor_count=count}
                    last_parent=parent
                end
            else
                assert(fdk.binding_kind('engine.scene_tree')=='typed','Scene path discovery unavailable')
                local tree=fdk.scene_tree_snapshot()
                if not tree then return nil end
                nodes=tree.nodes
            end
            local scenes,ordinals={},sibling_ordinals(nodes)
            for i,node in ipairs(nodes) do
                assert(ordinals[i]<=128,'Scene path exceeds sibling bounds')
                scenes[i]={path=containing_path(nodes,ordinals,i),parent_index=node.parent_index,slot_count=node.actor_count}
            end
            return {scene_count=#scenes,scenes=scenes,atomic=false}
        end
    )lua" R"lua(
        function fdk.application_state_snapshot(...)
            assert(select('#',...)==0,'application_state_snapshot expects no arguments')
            local id=fdk.invoke('engine.application_state')
            if id==nil then return nil end
            assert(math.type(id)=='integer','invalid application state ID')
            return {state_id=id}
        end
        local function decode_battle(count,bytes)
            if count==nil then return nil end
            assert(math.type(count)=='integer' and count>=0 and count<=70 and
                   type(bytes)=='string' and #bytes==count*32,'invalid battle snapshot')
            local records={}
            for i=1,count do
                local word,level,hp,max_hp,ep,max_ep,cp,max_cp=string.unpack('<I4I4I4I4I4I4I4I4',bytes,(i-1)*32+1)
                assert(hp<=max_hp and ep<=max_ep and cp<=max_cp and
                       max_hp<=2147483647 and max_ep<=2147483647 and max_cp<=2147483647,'invalid battle resources')
                records[i]={index=i-1,status_word=word,level=level,
                    hp=hp,max_hp=max_hp,ep=ep,max_ep=max_ep,cp=cp,max_cp=max_cp}
            end
            return {count=count,records=records,atomic=false}
        end
        function fdk.battle_snapshot(...)
            assert(select('#',...)==0,'battle_snapshot expects no arguments')
            return decode_battle(fdk.invoke('engine.battle_snapshot'))
        end
    )lua" R"lua(
        function fdk.battle_activity_snapshot(...)
            assert(select('#',...)==0,'battle_activity_snapshot expects no arguments')
            local row=table.pack(fdk.invoke('engine.battle_activity'))
            if row.n==1 and row[1]==nil then return nil end
            local active,count,flags=table.unpack(row,1,3)
            assert(type(active)=='boolean' and math.type(count)=='integer' and count>=0 and count<=70 and
                   ((active and row.n==3 and math.type(flags)=='integer' and flags>=0 and flags<=0xffffffff) or
                    (not active and row.n==2)), 'invalid battle activity snapshot')
            return {active=active,roster_count=count,raw_flags=flags,atomic=false}
        end
        function fdk.turn_battle_snapshot(...)
            assert(select('#',...)==0,'turn_battle_snapshot expects no arguments')
            local row=table.pack(fdk.invoke('engine.turn_battle'))
            assert(row.n==1 and (row[1]==nil or type(row[1])=='boolean'), 'invalid turn battle snapshot')
            if row[1]~=nil then return {active=row[1],atomic=false} end
        end
        function fdk.wave_battle_snapshot(...)
            assert(select('#',...)==0,'wave_battle_snapshot expects no arguments')
            local row=table.pack(fdk.invoke('engine.wave_battle'))
            assert(row.n==1 and (row[1]==nil or type(row[1])=='boolean'), 'invalid wave battle snapshot')
            if row[1]~=nil then return {active=row[1],atomic=false} end
        end
        function fdk.observe_battle_roster(seconds,callback,...)
            assert(select('#',...)==0 and fdk.binding_kind('engine.battle_snapshot')=='typed',
                   'battle roster observation unavailable or unexpected arguments')
            assert(type(seconds)=='number' and seconds>=0.01 and seconds<=60 and type(callback)=='function',
                   'expected observation interval of 0.01..60 seconds and callback')
            local previous_state,previous_bytes
            return fdk.every(seconds,function()
                local ok,count,bytes=pcall(fdk.invoke,'engine.battle_snapshot')
                if ok and math.type(count)=='integer' and type(bytes)=='string'
                   and bytes==previous_bytes and count==#bytes/32 then return end
                local snapshot
                if ok then ok,snapshot=pcall(decode_battle,count,bytes) end
                local state='read_failed'
                if ok then
                    state=snapshot and (snapshot.count==0 and 'empty' or 'populated') or 'unavailable'
                end
                if previous_state==state and not snapshot then return end
                previous_state,previous_bytes=state,snapshot and bytes or nil
                callback(state,ok and snapshot or nil)
            end)
        end
        function fdk.set_player_resource(name, value)
            return fdk.invoke('engine.set_player_resource', name, value)
        end
        local function check_resource_edit(name,expected,replacement,extra)
            assert(extra==0 and (name=='hp' or name=='ep' or name=='cp') and
                   math.type(expected)=='integer' and expected>=0 and expected<=2147483647 and
                   math.type(replacement)=='integer' and replacement>=-2147483648 and replacement<=2147483647,
                   'expected hp/ep/cp, a nonnegative current integer and a signed 32-bit replacement')
        end
        local function checked_resource_result(result,expected,replacement)
            local applied,previous,value,maximum=table.unpack(result,1,4)
            assert(result.n==4 and type(applied)=='boolean' and math.type(previous)=='integer' and
                   math.type(value)=='integer' and math.type(maximum)=='integer' and
                   maximum<=2147483647 and previous>=0 and previous<=maximum and
                   ((applied and previous==expected and value==math.max(0,math.min(replacement,maximum))) or
                    (not applied and previous~=expected and value==previous)), 'invalid conditional player resource result')
            return {applied=applied,previous=previous,value=value,maximum=maximum,atomic=false}
        end
        local function set_resource(reference, name, expected, replacement, ...)
            check_resource_edit(name,expected,replacement,select('#',...))
            local result
            if reference then
                result=table.pack(fdk.invoke('engine.set_character_resource_if_current',reference,name,expected,replacement))
            else
                result=table.pack(fdk.invoke('engine.set_player_resource_if_current',name,expected,replacement))
            end
            return checked_resource_result(result,expected,replacement)
        end
        function fdk.set_player_resource_if_current(...)
            return set_resource(nil,...)
        end
        local function condition_bytes(count, bytes)
            if count == nil then
                assert(bytes==nil,'invalid absent condition snapshot')
                return nil
            end
            assert(math.type(count)=='integer' and count>=0 and count<=128 and
                   type(bytes)=='string' and #bytes==count*72,'invalid condition snapshot')
            return bytes
        end
        local function condition_records(bytes)
            if bytes==nil then return nil end
            local records={}
            if #bytes==0 then return records end
            local ok,build=pcall(fdk.call,'game.build_sha256')
            local has_counter=ok and build=='d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf'
            for offset=1,#bytes,72 do
                local raw=bytes:sub(offset,offset+71)
                local record={raw_key=string.unpack('<I4',raw),raw_bytes=raw}
                if has_counter then record.remaining_counter=string.unpack('<i4',raw,45) end
                records[#records+1]=record
            end
            return records
        end
        local function condition_copy(...)
            return condition_records(condition_bytes(...))
        end
        function fdk.player_conditions()
            return condition_copy(fdk.invoke('engine.player_conditions'))
        end
        local function model_copy(name,version,meshes,nodes)
            if name==nil then return nil end
            assert(type(name)=='string' and #name<=63 and not name:find('\0',1,true) and
                math.type(version)=='integer' and version>=4 and version<=5 and
                math.type(meshes)=='integer' and meshes>=0 and meshes<=10000 and
                math.type(nodes)=='integer' and nodes>=0 and nodes<=10000,'invalid model snapshot')
            return {name=name,format_version=version,mesh_count=meshes,node_count=nodes}
        end
    )lua" R"lua(
        local copy_reference_properties, observe_properties, set_position, receiver_schema, receiver_methods
        local observe_conditions
        function fdk.object(root)
            assert(type(root) == 'string', 'engine root must be a string')
            return setmetatable({}, {
                __index = function(_, key)
                    if key=='command_ids' and root:sub(1,13)=='script_group:' then
                        return function(_, ...)
                            assert(select('#',...)==0,'command_ids takes no arguments')
                            local bytes=fdk.invoke('engine.get',root,'command_ids')
                            assert(type(bytes)=='string' and #bytes<=256,'invalid implemented command ID list')
                            local ids={}
                            for i=1,#bytes do
                                local id=bytes:byte(i)
                                assert(i==1 or ids[i-1]<id,'unordered or duplicate command IDs')
                                ids[i]=id
                            end
                            return ids
                        end
                    end
                    if key == 'reference_status' and root:sub(1,1) == '@' then
                        return function(_, ...)
                            assert(select('#', ...) == 0, 'reference_status takes no arguments')
                            return fdk.invoke('engine.actor_reference_status', root)
                        end
                    end
    )lua" R"lua(
                    if key=='scene_locations' and root:sub(1,1)=='@' and
                       fdk.binding_kind('engine.actor_scene_locations')=='typed' then
                        return function(_, limit, ...)
                            if limit==nil then limit=16 end
                            assert(select('#',...)==0 and math.type(limit)=='integer' and limit>=1 and limit<=64,
                                   'scene_locations expects an optional limit of 1..64')
                            local response=table.pack(fdk.invoke('engine.actor_scene_locations',root,limit))
                            local count,bytes=response[1],response[2]
                            assert(response.n==2 and math.type(count)=='integer' and count>=1 and count<=16384 and
                                   type(bytes)=='string' and #bytes==76*math.min(count,limit),'invalid Actor Scene locations')
                            local records={}
                            for offset=1,#bytes,76 do
                                local slot,depth,next_offset=string.unpack('<I4I4',bytes,offset)
                                assert(slot>=1 and slot<=16384 and depth>=1 and depth<=17,'invalid Actor Scene location')
                                local path={}
                                for i=1,17 do
                                    local ordinal
                                    ordinal,next_offset=string.unpack('<I4',bytes,next_offset)
                                    if i<=depth then
                                        assert(ordinal>=1 and ordinal<=128 and (i~=1 or ordinal==1),'invalid Scene path ordinal')
                                        path[i]={class_name='.?AVScene@fieldmap@sora@@',ordinal=ordinal}
                                    else assert(ordinal==0,'unexpected trailing Scene path ordinal') end
                                end
                                records[#records+1]={direct_slot=slot,path=path}
                            end
                            return {count=count,locations=records,truncated=count>#records,atomic=false}
                        end
                    end
    )lua" R"lua(
                    if key=='field_monster_setup' and root:sub(1,1)=='@' and
                       fdk.binding_kind('engine.actor_field_monster_setup')=='typed' then
                        return function(_, ...)
                            assert(select('#',...)==0,'field_monster_setup takes no arguments')
                            local row=table.pack(fdk.invoke('engine.actor_field_monster_setup',root))
                            if row.n==1 and row[1]==nil then return nil end
                            local index,map,area,template=table.unpack(row,1,4)
                            local function identifier(value,limit)
                                return type(value)=='string' and #value<=limit and value:match('^[A-Za-z0-9_.%-]+$')
                            end
                            assert(row.n==4 and math.type(index)=='integer' and index>=0 and index<4096 and
                                   identifier(map,31) and identifier(area,31) and identifier(template,63),
                                   'invalid field monster setup record')
                            return {map_id=map,area_name=area,actor_template=template,table_index=index,atomic=false}
                        end
                    end
                    if key == 'is_current_player' and root:sub(1,1) == '@' then
                        return function(_, ...)
                            assert(select('#', ...) == 0, 'is_current_player takes no arguments')
                            local actor = fdk.invoke('engine.get', root, 'address')
                            local player = fdk.invoke('engine.get', 'player', 'address')
                            assert(type(actor) == 'string' and fdk.invoke('engine.get', root, 'address') == actor,
                                   'Scene Actor changed during player comparison')
                            return player == actor
                        end
                    end
                    if key=='set_player_position_if_current' and root:sub(1,1)=='@' then
                        return function(_, expected, replacement, ...)
                            return set_position(root,expected,replacement,...)
                        end
                    end
                    if key=='set_property_if_current' then
                        return function(_, name, expected, replacement, ...)
                            if root:sub(1,1)~='@' then
                                return fdk.set_property_if_current(root,name,expected,replacement,...)
                            end
                            if name=='position' then return set_position(root,expected,replacement,...) end
                            return set_resource(root,name,expected,replacement,...)
                        end
                    end
                    if key=='property_schema' then
                        return function(_,structured,...)
                            assert(select('#',...)==0,'property_schema expects an optional structured selection')
                            return receiver_schema(root,structured)
                        end
                    end
                    if key == 'copy_properties' then
                        return function(_, names, ...)
                            assert(select('#', ...)==0, 'copy_properties expects a property array')
                            return copy_reference_properties(root,names)
                        end
                    end
                    if key == 'observe_properties' then
                        return function(_, names, seconds, callback, ...)
                            local schema = root:sub(1,1) == '@' and 'actor' or root
                            return observe_properties(root, schema, names, seconds, callback, ...)
                        end
                    end
                    if key == 'status_value' then
                        return function(_, selector) return fdk.invoke('engine.character_status_value',root,selector) end
                    end
                    if key == 'model_info' then
                        return function(_, ...)
                            assert(select('#',...)==0,'model_info expects no arguments')
                            return model_copy(fdk.invoke('engine.actor_model',root))
                        end
                    end
                    if key == 'resources' then
                        return function(_) return resource_copy(fdk.invoke('engine.character_resources',root)) end
                    end
                    if key == 'conditions' then
                        return function(_) return condition_copy(fdk.invoke('engine.character_conditions',root)) end
                    end
                    if key=='observe_conditions' and (root=='player' or root:sub(1,1)=='@') then
                        return function(_,seconds,callback,on_failure,...)
                            assert(select('#',...)==0,'observe_conditions received extra arguments')
                            if root=='player' then
                                local actor=assert(fdk.current_player_actor(),'current player unavailable')
                                return actor:observe_conditions(seconds,callback,on_failure)
                            end
                            return observe_conditions(root,seconds,callback,on_failure)
                        end
                    end
                    if key=='method_schema' and (root:sub(1,1)=='@' or root=='player') then
                        return function(_,...)
                            assert(select('#',...)==0,'method_schema takes no arguments')
                            if root=='player' then
                                local player=fdk.current_player_actor()
                                if not player then return nil end
                                return player:method_schema()
                            end
                            return receiver_methods(root)
                        end
                    end
                    if key == 'call' then
                        return function(_, name, ...) return fdk.invoke('engine.call', root, name, ...) end
                    end
                    if key == 'class_info' or key == 'is_a' then
                        return function(_, expected)
                            if key == 'is_a' then assert(type(expected)=='string', 'class name must be a string') end
                            local info
                            for index=0,1023 do
                                local name, base, count, flags, offset, constructor, contained, member, vbtable, displacement, attributes =
                                    fdk.invoke('engine.class_info',root,index)
                                assert(type(name)=='string' and type(base)=='string' and math.type(count)=='integer' and count>=1 and count<=1024,
                                    'invalid class metadata')
                                if not info then info={name=name, flags=flags, object_offset=offset, constructor_offset=constructor, bases={}} end
                                assert(name==info.name and count==(info.count or count), 'class metadata changed during inspection')
                                info.count=count
                                info.bases[#info.bases+1]={name=base,contained_bases=contained,member_offset=member,
                                    vbtable_offset=vbtable,virtual_displacement=displacement,attributes=attributes}
                                if index+1==count then break end
                            end
                            if key=='class_info' then return info end
                            for _, base in ipairs(info.bases) do if base.name==expected then return true end end
                            return false
                        end
                    end
                    return fdk.invoke('engine.get', root, key)
                end,
                __newindex = function(_, key, value) fdk.invoke('engine.set', root, key, value) end,
                __metatable = 'FDK root reference',
                __tostring = function() return 'FDK root: ' .. root end
            })
        end
        fdk.engine = {}
        local guarded_properties = {
            framework = {time_scale = {'set_time_scale_if_current', 'number'}},
            player = {
                hp = {'set_player_resource_if_current', 'integer', 'hp'},
                ep = {'set_player_resource_if_current', 'integer', 'ep'},
                cp = {'set_player_resource_if_current', 'integer', 'cp'},
                position = {'set_player_position_if_current', 'vector3'},
                position_x = {'set_player_coordinate_if_current', 'number', 'x'},
                position_y = {'set_player_coordinate_if_current', 'number', 'y'},
                position_z = {'set_player_coordinate_if_current', 'number', 'z'}
            }
        }
        local structured_groups = {
            {name='position',type='vector3',format='<ddd',components={'position_x','position_y','position_z'}},
            {name='rotation_xyzw',type='quaternion',format='<dddd',components={'rotation_x','rotation_y','rotation_z','rotation_w'}}
        }
        local group_by_type,group_by_component={},{}
        for _,group in ipairs(structured_groups) do
            group_by_type[group.type]=group
            for _,name in ipairs(group.components) do group_by_component[name]=group end
        end
        local resource_fields = {hp=true,max_hp=true,ep=true,max_ep=true,cp=true,max_cp=true}
        function fdk.property_schema(root, structured, ...)
            assert(select('#', ...) == 0 and type(root) == 'string' and #root >= 1 and #root <= 32 and
                   (structured == nil or type(structured) == 'boolean'), 'expected a root name and optional structured selection')
            local rows, seen, offset = {}, {}, 0
            repeat
                local page = table.pack(fdk.invoke('engine.property_schema', root, offset, 16))
                assert(page.n >= 1 and (page.n - 1) % 3 == 0, 'invalid property schema page')
                local count, next_offset = (page.n - 1) // 3, page[1]
                assert(count <= 16 and offset + count <= 128 and
                       (next_offset == -1 or (count > 0 and next_offset == offset + count)),
                       'invalid property schema cursor')
                for i = 2, page.n, 3 do
                    local name, type_name, writable = page[i], page[i + 1], page[i + 2]
                    assert(type(name) == 'string' and #name > 0 and not seen[name] and
                           (type_name == 'string' or type_name == 'integer' or type_name == 'number' or type_name == 'boolean') and
                           type(writable) == 'boolean', 'invalid property schema entry')
                    local edit = guarded_properties[root] and guarded_properties[root][name]
                    local conditional = writable and edit ~= nil and edit[2] == type_name
                        and fdk.binding_kind('engine.' .. edit[1]) == 'typed'
                    rows[#rows + 1] = {name = name, type = type_name, writable = writable, conditional_write = conditional}
                    seen[name] = rows[#rows]
                end
                offset = next_offset
            until offset == -1
            if structured and (root=='actor' or root=='player') then
                for _,group in ipairs(structured_groups) do
                    local complete = not seen[group.name]
                    local writable = root=='player' and group.name=='position'
                    for _,name in ipairs(group.components) do
                        local field=seen[name]
                        complete=complete and field~=nil and field.type=='number'
                        writable=writable and field~=nil and field.writable
                    end
                    if complete then
                        rows[#rows+1]={name=group.name,type=group.type,writable=false,
                            conditional_write=writable and fdk.binding_kind('engine.set_player_position_if_current')=='typed',
                            components={table.unpack(group.components)}}
                    end
                end
            end
            return rows
        end
        function fdk.set_property_if_current(root, name, expected, replacement, ...)
            assert(select('#', ...) == 0 and type(root) == 'string' and type(name) == 'string',
                   'expected a property root, name, current value and replacement')
            for _, field in ipairs(fdk.property_schema(root,true)) do
                if field.name == name then
                    assert(field.conditional_write, 'conditional editing unavailable for ' .. root .. '.' .. name)
                    local edit = guarded_properties[root][name]
                    if edit[3] then return fdk[edit[1]](edit[3], expected, replacement) end
                    return fdk[edit[1]](expected, replacement)
                end
            end
            error('unknown property ' .. root .. '.' .. name)
        end
        receiver_schema=function(receiver,structured)
            local reference=receiver:sub(1,1)=='@'
            if not reference and receiver~='player' then return fdk.property_schema(receiver,structured) end
            local rows=fdk.property_schema('actor',structured)
            local kind='player'
            if reference then
                if fdk.binding_kind('engine.actor_property_kind')~='typed' then return rows end
                kind=fdk.invoke('engine.actor_property_kind',receiver)
                if kind=='object' then
                    local common={}
                    for _,row in ipairs(rows) do
                        if row.name=='class' or row.name=='address' then common[#common+1]=row end
                    end
                    return common
                end
                assert(kind=='actor' or kind=='character' or kind=='player','invalid guarded Actor property family')
                if kind=='actor' then return rows end
            end
            local indices={}
            for i,row in ipairs(rows) do indices[row.name]=i end
            for _,row in ipairs(fdk.property_schema('player',structured)) do
                if reference then
                    local resource=row.name=='hp' or row.name=='ep' or row.name=='cp'
                    row.conditional_write=(resource and row.type=='integer' and row.writable and
                        fdk.binding_kind('engine.set_character_resource_if_current')=='typed') or
                        (row.name=='position' and kind=='player' and
                        fdk.binding_kind('engine.set_player_actor_position_if_current')=='typed')
                end
                rows[indices[row.name] or #rows+1]=row
            end
            return rows
        end
    )lua" R"lua(
        local function prepare_guarded_slot_edit(locator,property,binding,execute)
            assert(type(locator)=='table','expected an exact named Scene slot locator')
            local slot,class_name,name=rawget(locator,'direct_slot'),rawget(locator,'class_name'),rawget(locator,'first_name')
            assert(type(name)=='string','an exact stored name is required for a slot edit')
            local path=checked_actor_slot(rawget(locator,'path'),slot,class_name,name,4096,0)
            assert(fdk.binding_kind('engine.scene_actor_at_path')=='typed' and fdk.binding_kind(binding)=='typed',
                   'guarded Scene slot editing is unavailable')
            local function lookup() return guarded_actor_slot_token(path,slot,class_name,name) end
            local token=lookup()
            if not token then return nil end
            local editable=false
            for _,field in ipairs(receiver_schema(token,true)) do
                if field.name==property then editable=field.conditional_write; break end
            end
            assert(editable and lookup()==token,'Scene slot property is unavailable or its selection changed')
            local pending=true
            local function commit(...)
                assert(select('#',...)==0,'commit takes no arguments')
                if not pending then return {state='spent',atomic=false} end
                pending=false
                if lookup()~=token then return {state='selection_changed',atomic=false} end
                return execute(token)
            end
            local function cancel(...)
                assert(select('#',...)==0,'cancel takes no arguments')
                local cancelled=pending
                pending=false
                return cancelled
            end
            return {commit=commit,cancel=cancel}
        end
        function fdk.prepare_scene_actor_resource_edit(locator,resource,expected,replacement,...)
            check_resource_edit(resource,expected,replacement,select('#',...))
            return prepare_guarded_slot_edit(locator,resource,'engine.set_character_resource_if_current',function(token)
                local result=set_resource(token,resource,expected,replacement)
                result.state=result.applied and 'applied' or 'value_changed'
                return result
            end)
        end
    )lua" R"lua(
        local function property_count(names)
            assert(type(names)=='table','expected a property name array')
            local count = rawlen(names)
            assert(count >= 1 and count <= 16, 'select 1..16 properties')
            for key in next, names do
                assert(math.type(key) == 'integer' and key >= 1 and key <= count, 'expected a dense property array')
            end
            return count
        end
        local function select_properties(names,count,fields)
            local selected, seen = {}, {}
            for i = 1, count do
                local name = rawget(names, i)
                assert(type(name) == 'string' and name ~= 'address' and fields[name] and not seen[name],
                       'expected unique declared properties without addresses')
                seen[name], selected[i] = fields[name], name
            end
            return selected, seen
        end
        local function property_selection(root, names, actor_reference)
            assert(type(root) == 'string' and (actor_reference or (root ~= 'actor' and root:sub(1,1)~='@')),
                   'expected a named root and property array')
            local count = property_count(names)
            local fields = {}
            for _, field in ipairs(receiver_schema(actor_reference or root,true)) do fields[field.name] = field.type end
            return select_properties(names,count,fields)
        end
    )lua" R"lua(
        local observe_scene_query
        do
            local order={'class','position','rotation_xyzw','update_flags','scene_class','scene_index'}
            local types={class='string',position='vector3',rotation_xyzw='quaternion',update_flags='integer',
                         scene_class='string',scene_index='integer'}
            local function schema()
                local fields={}
                for i,name in ipairs(order) do
                    fields[i]={name=name,type=types[name],writable=false,conditional_write=false}
                end
                return fields
            end
            local function actor_values(actor,node,selected,status)
                local source={class=actor.class_name,position=actor.translation,rotation_xyzw=actor.rotation_xyzw,
                              update_flags=actor.update_flags,scene_class=node.class_name,scene_index=actor.scene_index}
                local values={}
                for _,key in ipairs(selected) do values[key]=source[key] or (status and status[key]) end
                return values
            end
            local function actor_query_result(listing)
                return {state='absent',count=0,scenes=listing=='scenes' and {} or nil,
                        slots=listing=='slots' and {} or nil,atomic=false}
            end
            local function query_from_reader(read,fields,describe,guarded,edits)
                fields=fields or types
                local function properties(names)
                    return select_properties(names,property_count(names),fields)
                end
                local function copy(_,names)
                    local selected=properties(names)
                    local result=read(selected)
                    assert(result.state~='unavailable','selected Actor properties are unavailable for this Scene slot')
                    return result
                end
                local function observe(_,names,seconds,callback,on_interruption,...)
                    assert(select('#',...)<=(guarded and 0 or 1) and type(callback)=='function' and
                           (on_interruption==nil or type(on_interruption)=='function'),'expected a property observer')
                    local resume_on_read_failure=...
                    assert(resume_on_read_failure==nil or resume_on_read_failure==false or
                           (resume_on_read_failure==true and on_interruption),
                           'resuming failed reads requires an interruption callback and a boolean option')
                    local selected,fields=properties(names)
                    return observe_scene_query(read,selected,fields,seconds,callback,on_interruption,guarded,resume_on_read_failure)
                end
                local function scenes(_, ...)
                    assert(select('#',...)==0,'containing_scenes takes no arguments')
                    return read(nil,'scenes')
                end
                local function slots(_, ...)
                    assert(select('#',...)==0,'matching_slots takes no arguments')
                    return read(nil,'slots')
                end
                local query={property_schema=describe or schema,copy_properties=copy,observe_properties=observe,
                             containing_scenes=scenes,matching_slots=slots}
                if edits and next(edits) then
                    function query.set_property_if_current(_,name,expected,replacement,...)
                        assert(select('#',...)==0 and type(name)=='string' and edits[name],
                               'conditional write unavailable for this Scene-slot property')
                        return edits[name](name,expected,replacement)
                    end
                end
                return query
            end
            local function scene_slot_edits(path,slot,class_name,expected_name,sky)
                local edits={}
                if expected_name==nil then return edits end
                local locator={path=path,direct_slot=slot,class_name=class_name,first_name=expected_name}
                local function resource(name,expected,replacement)
                    return fdk.set_scene_actor_resource_if_current(locator,name,expected,replacement)
                end
                if sky then
                    if fdk.binding_kind('engine.set_character_resource_if_current')=='typed' then
                        edits.hp,edits.ep,edits.cp=resource,resource,resource
                    end
                    if fdk.binding_kind('engine.set_player_actor_position_if_current')=='typed' then
                        edits.position=function(_,expected,replacement)
                            local plan=fdk.prepare_scene_actor_position_edit(locator,expected,replacement)
                            return plan and plan.commit() or {state='selection_changed',atomic=false}
                        end
                    end
                elseif class_name=='.?AVActor@chara@ed9@@' then
                    if fdk.binding_kind('engine.set_scene_actor_resource_if_current')=='typed' then edits.cp=resource end
                    if fdk.binding_kind('engine.set_scene_actor_position_if_current')=='typed' then
                        edits.position=function(_,expected,replacement)
                            return fdk.set_scene_actor_position_if_current(locator,expected,replacement)
                        end
                    end
                end
                return edits
            end
    )lua" R"lua(
            local function guarded_slot_query(path,slot,class_name,expected_name)
                local fields={scene_class='string'}
                local edits=scene_slot_edits(path,slot,class_name,expected_name,true)
                for _,root in ipairs({'actor','player'}) do
                    for _,row in ipairs(fdk.property_schema(root,true)) do
                        if row.name~='address' then fields[row.name]=row.type end
                    end
                end
                local function lookup() return guarded_actor_slot_token(path,slot,class_name,expected_name) end
                local function describe(_, ...)
                    assert(select('#',...)==0,'property_schema takes no arguments')
                    local token=lookup()
                    if not token then return {} end
                    local schema={{name='scene_class',type='string',writable=false,conditional_write=false}}
                    for _,row in ipairs(receiver_schema(token,true)) do
                        if row.name~='address' then
                            row.writable=false
                            row.conditional_write=edits[row.name]~=nil and row.conditional_write
                            schema[#schema+1]=row
                        end
                    end
                    assert(lookup()==token,'Scene slot changed during property discovery')
                    return schema
                end
                local function read(selected,listing)
                    local result=actor_query_result(listing)
                    local token=lookup()
                    if not token then
                        if sky_scene_identity() then result.state='missing' end
                        return result
                    end
                    result.state,result.count='unique',1
                    if result.scenes then
                        result.scenes[1]={count=1,path=copy_scene_path(path)}
                    elseif result.slots then
                        local value=guarded_slot_values(token,path,slot,class_name,expected_name,{'name'})
                        result.slots[1]={path=copy_scene_path(path),direct_slot=slot,class_name=class_name,first_name=value.name}
                    else
                        local native={}
                        local scene_class
                        for _,name in ipairs(selected) do
                            if name=='scene_class' then scene_class=path[#path].class_name
                            else native[#native+1]=name end
                        end
                        local values=#native>0 and guarded_slot_values(token,path,slot,class_name,expected_name,native) or {}
                        values.scene_class=scene_class
                        result.values=values
                        return result,token
                    end
                    return result
                end
                return query_from_reader(read,fields,describe,true,edits)
            end
    )lua" R"lua(
            function fdk.scene_actor_query(slot,name,class_name,scene_class,...)
                local path=type(scene_class)=='table' and copy_scene_path(scene_class) or nil
                assert(select('#',...)==0 and (path or scene_class==nil or valid_actor_class(scene_class)),
                       'expected a containing Scene class or path')
                local owner_class=type(scene_class)=='string' and scene_class or nil
                name_count_selection(slot,name,class_name)
                assert(fdk.binding_kind('engine.scene_actor_tree_details')=='typed','Scene Actor query unavailable')
                local function read(selected,listing)
                    local result=actor_query_result(listing)
                    local binding=listing=='slots' and 'engine.scene_actor_slot_matches' or 'engine.scene_actor_tree_details'
                    if listing=='slots' then
                        assert(fdk.binding_kind(binding)=='typed','Scene Actor match locators unavailable')
                    end
                    local snapshot=details_snapshot(binding,class_name,slot,name)
                    if not snapshot then return result end
                    local nodes=snapshot.nodes
                    local ordinals=(path or listing) and sibling_ordinals(nodes)
                    local scoped=path and resolve_scene_path(nodes,ordinals,path)
                    local match,node,group
                    for _,actor in ipairs(snapshot.actors) do
                        local index=actor.scene_index
                        local containing=nodes[index]
                        if scoped==index or (not path and (not owner_class or owner_class==containing.class_name)) then
                            result.count=result.count+1
                            match,node=actor,containing
                            if result.scenes then
                                if not group or group.index~=index then
                                    group={index=index,count=0,path=containing_path(nodes,ordinals,index)}
                                    result.scenes[#result.scenes+1]=group
                                end
                                group.count=group.count+1
                            elseif result.slots then
                                result.slots[#result.slots+1]=actor_locator(actor,containing_path(nodes,ordinals,index))
                            end
                        end
                    end
                    result.state=result.count==0 and 'missing' or result.count==1 and 'unique' or 'ambiguous'
                    if not listing and result.count==1 then result.values=actor_values(match,node,selected) end
                    return result
                end
                return query_from_reader(read)
            end
            function fdk.scene_actor_slot_query(path,slot,class_name,expected_name,...)
                path=checked_actor_slot(path,slot,class_name,expected_name,4096,select('#',...))
                if fdk.binding_kind('engine.scene_actor_at_path')=='typed' then
                    return guarded_slot_query(path,slot,class_name,expected_name)
                end
                local expected_hex=expected_name and stored_hex(expected_name)
                assert(fdk.binding_kind('engine.scene_actor_page_by_path')=='typed','Scene Actor slot query unavailable')
                local field_resources=class_name=='.?AVActor@chara@ed9@@'
                local integer_health=field_resources or class_name=='.?AVActor@chara@tx2@@'
                local health=integer_health and 'engine.scene_actor_selected_health_page' or
                    'engine.scene_actor_selected_nordics_health_page'
                local resources='engine.scene_actor_selected_resources_page'
                local health_capable=(integer_health or class_name=='.?AVCPlayerActor@ysX@@') and
                    fdk.binding_kind(health)=='typed'
                local resources_capable=field_resources and health_capable and fdk.binding_kind(resources)=='typed'
                local edits=scene_slot_edits(path,slot,class_name,expected_name,false)
                local encoded_path=edits.position and encode_scene_path(path)
                local function selected_position()
                    if not encoded_path then return false end
                    local ok,loc=pcall(fdk.controlled_character_slot)
                    return ok and loc~=nil and loc.direct_slot==slot and loc.class_name==class_name and
                           loc.first_name==expected_name and encode_scene_path(loc.path)==encoded_path
                end
                local function exact_page(binding)
                    local page=read_actor_page(slot,1,nil,nil,nil,path,binding)
                    local actor=page and page.actors[1]
                    if actor and (actor.class_name~=class_name or
                       (expected_hex and actor.strings[1].hex~=expected_hex)) then actor=nil end
                    return page,actor
                end
                local fields,describe
                if health_capable then
                    local health_type=integer_health and 'integer' or 'number'
                    fields={hp=health_type,max_hp=health_type}
                    if resources_capable then
                        for _,name in ipairs({'ep','max_ep','cp','max_cp'}) do fields[name]='integer' end
                    end
                    for key,value in pairs(types) do fields[key]=value end
                    describe=function(_, ...)
                        assert(select('#',...)==0,'property_schema takes no arguments')
                        local available=schema()
                        available[2].conditional_write=selected_position()
                        local resource_edits=false
                        local names
                        if resources_capable then
                            local ok,page,actor=pcall(exact_page,resources)
                            if ok and actor and page.selected_values then
                                names={'hp','max_hp','ep','max_ep','cp','max_cp'}
                                resource_edits=page.resource_edit_scope
                            end
                        end
                        if not names then
                            local page,actor=exact_page(health)
                            if actor and page.selected_values then names={'hp','max_hp'} end
                        end
                        if names then
                            for _,name in ipairs(names) do
                                available[#available+1]={name=name,type=fields[name],writable=false,
                                    conditional_write=resource_edits and edits[name]~=nil}
                            end
                        end
                        return available
                    end
                end
                return query_from_reader(function(selected,listing)
                    local result=actor_query_result(listing)
                    local binding
                    if selected and health_capable then
                        for _,name in ipairs(selected) do
                            if resource_fields[name] then
                                if name~='hp' and name~='max_hp' then binding=resources; break end
                                binding=health
                            end
                        end
                    end
                    local page,actor=exact_page(binding)
                    if not page then return result end
                    result.state='missing'
                    if not actor then return result end
                    result.state,result.count='unique',1
                    if result.scenes then
                        result.scenes[1]={index=page.scene_index,count=1,path=copy_scene_path(path)}
                    elseif result.slots then
                        result.slots[1]=actor_locator(actor,copy_scene_path(path))
                    elseif binding and not page.selected_values then result.state='unavailable'
                    else result.values=actor_values(actor,page.scene,selected,page.selected_values) end
                    return result
                end,fields,describe,false,edits)
            end
    )lua" R"lua(
            function fdk.scene_actor_health_at_path(path,slot,expected_name,...)
                assert(fdk.binding_kind('engine.scene_actor_slot_health')=='typed','Scene Actor health is unavailable')
                path=checked_actor_slot(path,slot,'.?AVCEnemyActor@ysX@@',expected_name,4096,select('#',...))
                local binding,encoded='engine.scene_actor_slot_health',encode_scene_path(path)
                local result
                if expected_name~=nil then result=table.pack(fdk.invoke(binding,encoded,slot,1,expected_name))
                else result=table.pack(fdk.invoke(binding,encoded,slot,1)) end
                assert(result.n==1,'invalid Scene Actor health result count')
                local bytes=result[1]
                if bytes==nil then return nil end
                assert(type(bytes)=='string' and #bytes==8,'invalid Scene Actor health record')
                local current,maximum=string.unpack('<ff',bytes)
                assert(finite_coordinate(current) and finite_coordinate(maximum) and maximum>=0,'invalid Scene Actor HP')
                return {current_hp=current,base_maximum_hp=maximum,atomic=false}
            end
            function fdk.scene_actor_keys_at_path(path,slot,expected_name,...)
                local binding='engine.scene_actor_slot_keys'
                assert(fdk.binding_kind(binding)=='typed','Scene Actor keys are unavailable')
                path=checked_actor_slot(path,slot,kyoto_actor_class,expected_name,4096,select('#',...))
                local arguments={encode_scene_path(path),slot,1,expected_name}
                local result=table.pack(fdk.invoke(binding,table.unpack(arguments)))
                if result.n==1 and result[1]==nil then return nil end
                local selector,key=table.unpack(result,1,2)
                assert(result.n==2 and valid_actor_selector(selector) and (key==nil or valid_actor_selector(key)),
                       'invalid Scene Actor keys')
                return {actor_selector=selector,status_key=key,atomic=false}
            end
            function fdk.scene_actor_region(center,radius,limit,class_name,path,include_derived,...)
                assert(select('#',...)==0 and type(center)=='table' and rawlen(center)==3 and
                       finite_coordinate(radius) and radius>=0 and math.type(limit)=='integer' and limit>=1 and limit<=64 and
                       (class_name==nil or valid_actor_class(class_name)) and (path==nil or type(path)=='table') and
                       (include_derived==nil or (type(include_derived)=='boolean' and (class_name or not include_derived))),
                       'expected a center, radius, limit and optional Actor class, Scene path and derived selection')
                local point={}
                for key,value in next,center do
                    assert(math.type(key)=='integer' and key>=1 and key<=3 and finite_coordinate(value),
                           'invalid Actor region point')
                    point[key]=value+0.0
                end
                assert(point[1] and point[2] and point[3],'expected three region coordinates')
                if path then path=copy_scene_path(path) end
                local binding='engine.scene_actor_slot_matches'
                assert(fdk.binding_kind(binding)=='typed','Scene Actor region unavailable')
                local snapshot
                if include_derived then snapshot=details_snapshot(binding,class_name,true)
                elseif class_name then snapshot=details_snapshot(binding,class_name)
                else snapshot=details_snapshot(binding) end
                if not snapshot then return nil end
                local nodes=snapshot.nodes
                local ordinals=sibling_ordinals(nodes)
                local index=path and resolve_scene_path(nodes,ordinals,path) or nil
                local squared=(radius+0.0)*radius
                local matches={}
                for order,actor in ipairs(snapshot.actors) do
                    if not path or actor.scene_index==index then
                        local x,y,z=separation(point,actor.translation)
                        local distance=x*x+y*y+z*z
                        if distance<=squared then matches[#matches+1]={actor=actor,distance=distance,order=order} end
                    end
                end
                table.sort(matches,function(a,b)
                    if a.distance==b.distance then return a.order<b.order end
                    return a.distance<b.distance
                end)
                local actors={}
                for i=1,math.min(limit,#matches) do
                    local match=matches[i]
                    local actor=match.actor
                    local locator=actor_locator(actor,containing_path(nodes,ordinals,actor.scene_index))
                    locator.distance_squared,locator.position=match.distance,actor.translation
                    actors[i]=locator
                end
                return {actors=actors,count=#matches,scene_index=index,atomic=false}
            end
        end
        local function guarded_scene_slot_pose()
            if fdk.binding_kind('engine.scene_actor_at_path')=='typed' then return true end
            assert(fdk.binding_kind('engine.scene_actor_page_by_path')=='typed','Scene slot pose copy unavailable')
            return false
        end
        local function slot_count_gap(count,expected)
            if count==nil then return 'scene_unavailable' end
            if count~=expected then return 'slot_count_changed' end
        end
        local function guarded_count_gap(path,expected)
            local page=fdk.scene_actor_slots_by_path(path,1,1)
            return slot_count_gap(page and page.slot_count,expected)
        end
        local function checked_selector_slot(path,slot,name,expected_selector,extra)
            assert(fdk.binding_kind(selector_page)=='typed','Scene Actor selector pose unavailable')
            assert(expected_selector==nil or valid_actor_selector(expected_selector),'invalid expected Actor selector')
            return checked_actor_slot(path,slot,kyoto_actor_class,name,4096,extra)
        end
        local function read_scene_slot_pose(path,direct_slot,class_name,expected_name,guarded,expected_slot_count,binding,expected_selector,expected_token)
            local name,position,rotation,selector
            local token
            if guarded then
                -- Sky resolves the token separately. Bracket even a missing match.
                if expected_slot_count then
                    local gap=guarded_count_gap(path,expected_slot_count)
                    if gap then return nil,nil,gap end
                end
                token=guarded_actor_slot_token(path,direct_slot,class_name,expected_name)
                if expected_token and token~=expected_token then return nil,nil,'reference_changed' end
                if token then
                    local value=guarded_slot_values(token,path,direct_slot,class_name,expected_name,{'class','name','position','rotation_xyzw'})
                    name,position,rotation=value.name,value.position,value.rotation_xyzw
                end
                if expected_slot_count then
                    local gap=guarded_count_gap(path,expected_slot_count)
                    if gap then return nil,nil,gap end
                end
                if not token then return nil end
            else
                local page=read_actor_page(direct_slot,1,nil,nil,nil,path,binding)
                if expected_slot_count then
                    local gap=slot_count_gap(page and page.scene and page.scene.actor_count,expected_slot_count)
                    if gap then return nil,nil,gap end
                end
                local actor=page and page.actors[1]
                if not actor or actor.class_name~=class_name then return nil end
                local hex=actor.strings[1].hex
                if expected_name~=nil and hex~=stored_hex(expected_name) then return nil end
                selector=actor.actor_selector
                if expected_selector~=nil and selector~=expected_selector then return nil,nil,'actor_selector_changed' end
                name=stored_bytes(hex)
                position,rotation=actor.translation,actor.rotation_xyzw
            end
            return {path=path,direct_slot=direct_slot,class_name=class_name,first_name=name,
                    position=position,rotation_xyzw=rotation,actor_selector=selector,atomic=false},token
        end
        function fdk.copy_scene_actor_at_path(path,direct_slot,class_name,expected_name,...)
            path=checked_actor_slot(path,direct_slot,class_name,expected_name,4096,select('#',...))
            local pose=read_scene_slot_pose(path,direct_slot,class_name,expected_name,guarded_scene_slot_pose())
            return pose
        end
        function fdk.copy_scene_actor_pose_with_selector(path,direct_slot,expected_name,expected_selector,...)
            path=checked_selector_slot(path,direct_slot,expected_name,expected_selector,select('#',...))
            local pose=read_scene_slot_pose(path,direct_slot,kyoto_actor_class,expected_name,false,nil,selector_page,expected_selector)
            return pose
        end
        local function checked_selector_path(path,actor_selector,extra)
            assert(fdk.binding_kind('engine.scene_actor_by_selector')=='typed','Scene Actor selector lookup unavailable')
            assert(extra==0 and type(path)=='table' and valid_actor_selector(actor_selector),
                   'expected a Scene path and an unsigned 32-bit Actor selector')
            return copy_scene_path(path)
        end
        local function find_by_selector(path,actor_selector)
            local copy=copy_actor_metadata('engine.scene_actor_by_selector',true,false,encode_scene_path(path),actor_selector)
            if not copy then return nil end
            local index=resolve_scene_path(copy.nodes,sibling_ordinals(copy.nodes),path)
            local node,count=copy.nodes[index],copy.selector_matches
            assert(count<=(node and node.actor_count or 0),'too many selector matches in Scene')
            if not node then return nil end
            local result={state=count==1 and 'unique' or count==0 and 'missing' or 'ambiguous',
                          count=count,scene_index=index,slot_count=node.actor_count,atomic=false}
            local actor=copy.actors[1]
            if actor then
                assert(actor.scene_index==index,'selector match in a different Scene')
                result.pose={path=path,direct_slot=actor.slot,class_name=actor.class_name,
                             first_name=stored_bytes(actor.strings[1].hex),actor_selector=actor.actor_selector,
                             position=actor.translation,rotation_xyzw=actor.rotation_xyzw,atomic=false}
            end
            return result
        end
        function fdk.find_scene_actor_by_selector(path,actor_selector,...)
            path=checked_selector_path(path,actor_selector,select('#',...))
            return find_by_selector(path,actor_selector)
        end
    )lua" R"lua(
        local function read_property_values(root, selected, fields)
            local function read(name)
                local result = table.pack(fdk.invoke('engine.get', root, name))
                assert(result.n == 1, 'invalid property result count')
                return result[1]
            end
            local address = read('address')
            if address == nil then
                assert(read('address') == nil, 'property snapshot receiver changed')
                return nil
            end
            assert(type(address) == 'string' and #address <= 18 and address:match('^0x[1-9a-f][0-9a-f]*$'),
                   'invalid property receiver identity')
            local class = read('class')
            assert(type(class) == 'string' and #class > 0, 'invalid property receiver class')
            local values = {}
            local components = {}
            local resources
            local function component(name)
                if components[name] == nil then
                    local n = read(name)
                    assert(type(n)=='number' and n > -math.huge and n < math.huge, 'invalid spatial component')
                    components[name] = n
                end
                return components[name]
            end
            for _, name in ipairs(selected) do
                local expected = fields[name]
                local group=group_by_type[expected]
                if group then
                    local numbers={}
                    for i,key in ipairs(group.components) do numbers[i]=component(key) end
                    values[name]=string.pack(group.format,table.unpack(numbers))
                else
                    local value
                    if resource_fields[name] and root:sub(1,1)=='@' and fdk.binding_kind('engine.character_resources')=='typed' then
                        if not resources then
                            local words=table.pack(fdk.invoke('engine.character_resources',root))
                            assert(words.n==6,'character resources unavailable')
                            for i=1,6,2 do
                                assert(math.type(words[i])=='integer' and math.type(words[i+1])=='integer' and
                                       words[i]>=0 and words[i]<=words[i+1] and words[i+1]<=2147483647,
                                       'invalid character resource values')
                            end
                            resources=resource_copy(table.unpack(words,1,6))
                        end
                        value=resources[name]
                    elseif group_by_component[name] and fields[group_by_component[name].name]==group_by_component[name].type then
                        value = component(name)
                    else
                        value = name == 'class' and class or read(name)
                    end
                    assert((expected == 'integer' and math.type(value) == 'integer') or
                           (expected ~= 'integer' and type(value) == expected), 'property type or availability changed')
                    values[name] = value
                end
            end
            assert(read('class') == class and read('address') == address, 'property snapshot receiver changed')
            return values
        end
        local function property_snapshot(root, values, fields)
            if values == nil then return nil end
            for _,group in ipairs(structured_groups) do
                if fields[group.name]==group.type then
                    local numbers={string.unpack(group.format,values[group.name])}
                    numbers[#numbers]=nil -- unpack also returns the next byte offset
                    values[group.name]=numbers
                end
            end
            return {root = root, values = values, atomic = false}
        end
        copy_reference_properties=function(receiver,names)
            local actor=receiver:sub(1,1)=='@'
            local schema=actor and 'actor' or receiver
            local selected,fields=property_selection(schema,names,actor and receiver)
            return property_snapshot(schema,read_property_values(receiver,selected,fields),fields)
        end
        function fdk.copy_object_properties(root, names, ...)
            assert(select('#', ...) == 0, 'copy_object_properties expects a named root and property array')
            local selected, fields = property_selection(root, names)
            return property_snapshot(root, read_property_values(root, selected, fields),fields)
        end
    )lua" R"lua(
        local function conditional_scalar_result(response, expected, replacement, error_message)
            local applied,previous,value=table.unpack(response,1,3)
            assert(response.n==3 and type(applied)=='boolean' and math.type(previous)=='float' and
                   previous>-math.huge and previous<math.huge and math.type(value)=='float' and
                   ((applied and previous==expected and value==string.unpack('<f',string.pack('<f',replacement))) or
                    (not applied and previous~=expected and value==previous)), error_message)
            return {applied=applied,previous=previous,value=value,atomic=false}
        end
        function fdk.set_time_scale_if_current(expected,replacement,...)
            assert(select('#',...)==0 and type(expected)=='number' and expected>-math.huge and expected<math.huge and
                   type(replacement)=='number' and replacement>=0.25 and replacement<=2,
                   'expected a finite current scale and replacement between 0.25 and 2')
            local response=table.pack(fdk.invoke('engine.set_time_scale_if_current',expected,replacement))
            return conditional_scalar_result(response,expected,replacement,'invalid conditional time-scale result')
        end
        function fdk.set_player_coordinate_if_current(axis, expected, replacement, ...)
            assert(select('#',...)==0 and (axis=='x' or axis=='y' or axis=='z') and
                   type(expected)=='number' and expected>-math.huge and expected<math.huge and
                   type(replacement)=='number' and replacement>=-1000000 and replacement<=1000000,
                   'expected axis x, y or z, a finite current value and a replacement within +/-1000000')
            local response=table.pack(fdk.invoke('engine.set_player_coordinate_if_current',axis,expected,replacement))
            return conditional_scalar_result(response,expected,replacement,'invalid conditional coordinate result')
        end
        local function position_vector(value)
            if type(value)~='table' then return false end
            for key in next,value do
                if math.type(key)~='integer' or key<1 or key>3 then return false end
            end
            for i=1,3 do
                local n=rawget(value,i)
                if type(n)~='number' or not (n>=-1000000 and n<=1000000) then return false end
            end
            return true
        end
        local function check_position_edit(expected,replacement,extra)
            assert(extra==0 and position_vector(expected) and position_vector(replacement),
                   'expected two XYZ arrays of finite coordinates within +/-1000000')
        end
        local function checked_position_result(response,x,y,z)
            local submitted,a,b,c=table.unpack(response,1,4)
            assert(response.n==4 and type(submitted)=='boolean' and position_vector({a,b,c}) and
                   submitted==(a==x and b==y and c==z),'invalid conditional position result')
            return {submitted=submitted,previous={a,b,c},atomic=false}
        end
        set_position = function(receiver,expected,replacement,...)
            check_position_edit(expected,replacement,select('#',...))
            local x,y,z=expected[1],expected[2],expected[3]
            local response
            if receiver then
                response=table.pack(fdk.invoke('engine.set_player_actor_position_if_current',receiver,x,y,z,
                                                replacement[1],replacement[2],replacement[3]))
            else
                response=table.pack(fdk.invoke('engine.set_player_position_if_current',x,y,z,
                                                replacement[1],replacement[2],replacement[3]))
            end
            return checked_position_result(response,x,y,z)
        end
        function fdk.set_player_position_if_current(...)
            return set_position(nil,...)
        end
    )lua" R"lua(
        local function slot_edit_arguments(locator)
            assert(type(locator)=='table','expected an exact named Scene slot locator')
            local slot,class_name,name=rawget(locator,'direct_slot'),rawget(locator,'class_name'),rawget(locator,'first_name')
            assert(type(name)=='string','an exact stored name is required for a slot edit')
            local path=checked_actor_slot(rawget(locator,'path'),slot,class_name,name,4096,0)
            return encode_scene_path(path),slot,class_name,name
        end
        function fdk.set_scene_actor_resource_if_current(locator,resource,expected,replacement,...)
            check_resource_edit(resource,expected,replacement,select('#',...))
            local binding='engine.set_scene_actor_resource_if_current'
            if fdk.binding_kind(binding)=='typed' then
                local path,slot,class_name,name=slot_edit_arguments(locator)
                local response=table.pack(fdk.invoke(binding,path,slot,class_name,name,resource,expected,replacement))
                if response.n==1 and response[1]==nil then return {state='selection_changed',atomic=false} end
                local result=checked_resource_result(response,expected,replacement)
                result.state=result.applied and 'applied' or 'value_changed'
                return result
            end
            assert(fdk.binding_kind('engine.set_character_resource_if_current')=='typed',
                   'Scene slot resource editing is unavailable')
            local edit=fdk.prepare_scene_actor_resource_edit(locator,resource,expected,replacement)
            return edit and edit.commit() or {state='selection_changed',atomic=false}
        end
    )lua" R"lua(
        function fdk.set_scene_actor_position_if_current(locator,expected,replacement,...)
            check_position_edit(expected,replacement,select('#',...))
            local path,slot,class_name,name=slot_edit_arguments(locator)
            local x,y,z=expected[1],expected[2],expected[3]
            local response=table.pack(fdk.invoke('engine.set_scene_actor_position_if_current',path,slot,class_name,name,
                                                 x,y,z,replacement[1],replacement[2],replacement[3]))
            if response.n==1 and response[1]==nil then return {state='selection_changed',atomic=false} end
            local result=checked_position_result(response,x,y,z)
            result.state=result.submitted and 'submitted' or 'value_changed'
            return result
        end
        local function pack_orientation(value)
            assert(type(value)=='table','expected an orientation with yaw and rotation_xyzw')
            local yaw,q=rawget(value,'yaw'),rawget(value,'rotation_xyzw')
            assert(finite_coordinate(yaw) and math.abs(yaw)<=6.283186 and type(q)=='table',
                   'expected a bounded yaw and XYZW quaternion')
            for key in next,q do
                assert(math.type(key)=='integer' and key>=1 and key<=4,'expected four quaternion components')
            end
            local components={}
            for i=1,4 do
                local component=rawget(q,i)
                assert(finite_coordinate(component) and math.abs(component)<=1.00001,'invalid quaternion component')
                components[i]=component
            end
            return string.pack('<fffff',yaw,table.unpack(components))
        end
        local function unpack_orientation(bytes)
            assert(type(bytes)=='string' and #bytes==20,'invalid orientation result')
            local yaw,x,y,z,w=string.unpack('<fffff',bytes)
            local result={yaw=yaw,rotation_xyzw={x,y,z,w},atomic=false}
            pack_orientation(result)
            return result
        end
        function fdk.controlled_character_orientation_snapshot(...)
            assert(select('#',...)==0,'controlled_character_orientation_snapshot expects no arguments')
            local response=table.pack(fdk.invoke('engine.controlled_character_orientation'))
            assert(response.n==1,'invalid copied orientation result')
            return unpack_orientation(response[1])
        end
        function fdk.set_scene_actor_orientation_if_current(locator,expected,replacement,...)
            assert(select('#',...)==0,'expected a current Scene slot and two orientation values')
            local path,slot,class_name,name=slot_edit_arguments(locator)
            local wanted=pack_orientation(expected)
            local response=table.pack(fdk.invoke('engine.set_scene_actor_orientation_if_current',path,slot,class_name,name,
                                                 wanted,pack_orientation(replacement)))
            if response.n==1 and response[1]==nil then return {state='selection_changed',atomic=false} end
            local submitted,previous=table.unpack(response,1,2)
            assert(response.n==2 and type(submitted)=='boolean' and submitted==(previous==wanted),
                   'invalid conditional orientation result')
            return {state=submitted and 'submitted' or 'value_changed',submitted=submitted,
                    previous=unpack_orientation(previous),atomic=false}
        end
        function fdk.prepare_scene_actor_position_edit(locator,expected,replacement,...)
            check_position_edit(expected,replacement,select('#',...))
            expected={expected[1],expected[2],expected[3]}
            replacement={replacement[1],replacement[2],replacement[3]}
            return prepare_guarded_slot_edit(locator,'position','engine.set_player_actor_position_if_current',function(token)
                local result=set_position(token,expected,replacement)
                result.state=result.submitted and 'submitted' or 'value_changed'
                return result
            end)
        end
        receiver_methods=function(...)
            local values = table.pack(fdk.invoke('engine.actor_method_schema',...))
            assert((values.n>0 or select('#',...)==1) and values.n <= 60 and values.n % 6 == 0, 'invalid Actor method schema')
            local rows, seen = {}, {}
            for i = 1, values.n, 6 do
                local name, receiver, argc, result, resultc, mutates = table.unpack(values, i, i + 5)
                assert(type(name) == 'string' and #name > 0 and not seen[name] and
                       (receiver == 'actor' or receiver == 'character') and
                       math.type(argc) == 'integer' and argc >= 0 and argc <= 62 and
                       (result == 'nil' or result == 'integer' or result == 'number' or result == 'string') and
                       math.type(resultc) == 'integer' and resultc >= 1 and resultc <= 64 and
                       type(mutates) == 'boolean', 'invalid Actor method declaration')
                seen[name] = true
                rows[#rows + 1] = {name = name, receiver = receiver, argument_count = argc,
                                   result_type = result, result_count = resultc, mutates = mutates}
            end
            return rows
        end
        function fdk.actor_method_schema(...)
            assert(select('#', ...) == 0, 'actor_method_schema takes no arguments')
            return receiver_methods()
        end
        function fdk.command_group(group)
            assert(math.type(group)=='integer' and group>=0 and group<28, 'command group must be 0..27')
            return fdk.object('script_group:'..group)
        end
        function fdk.find_command_groups(class_filter)
            assert(class_filter==nil or type(class_filter)=='string', 'class filter must be a string')
            local result={}
            for group=0,27 do
                local object=fdk.command_group(group)
                local class=object.class
                assert(type(class)=='string', 'command group unavailable')
                if class_filter==nil or class:find(class_filter,1,true) then result[#result+1]=object end
            end
            return result
        end
        local function visit_scene_objects(class_filter, name_filter, include_derived, visit)
            assert(class_filter == nil or type(class_filter) == 'string', 'class filter must be a string')
            assert(name_filter == nil or type(name_filter) == 'string', 'name filter must be a string')
            assert(include_derived == nil or type(include_derived)=='boolean', 'include_derived must be a boolean')
            assert(not include_derived or (type(class_filter)=='string' and #class_filter>0), 'inherited search requires a class name')
            local offset = 0
            repeat
                local page = table.pack(fdk.invoke('engine.list', offset, 32, include_derived and '' or class_filter or ''))
                local next_offset = page[1]
                assert(next_offset == -1 or next_offset > offset, 'invalid object enumeration cursor')
                for i = 2, page.n do
                    local object = fdk.object(page[i])
                    local name = name_filter ~= nil and object.name or nil
                    if (name_filter == nil or name:find(name_filter, 1, true)) and
                        (not include_derived or object:is_a(class_filter)) then
                        local match = visit(object, name)
                        if match ~= nil then return match end
                    end
                end
                offset = next_offset
            until offset == -1
            return nil
        end
        local function select_unique_actor(name,class_name,id)
            assert(fdk.binding_kind('engine.list')=='typed' and fdk.binding_kind('engine.get')=='typed',
                   'Scene Actor references unavailable')
            local scene=fdk.object('scene')
            local before=scene.address
            if before==nil then
                assert(scene.address==nil,'Scene changed during Actor selection')
                return nil
            end
            local function matches(actor,stored)
                if id~=nil then
                    local entity=actor.entity_id
                    assert(math.type(entity)=='integer' and entity>=0 and entity<=0xffffffff,'Actor entity ID unavailable')
                    if entity~=id then return false end
                end
                return (name==nil or stored==name) and (class_name==nil or actor.class==class_name)
            end
            local count,match=0,nil
            visit_scene_objects(class_name,name,false,function(actor,stored)
                if matches(actor,stored) then
                    count=count+1
                    if count==1 then match=actor else match=nil end
                end
            end)
            if match then
                assert(matches(match,name~=nil and match.name),'Actor selection changed')
            end
            assert(scene.address==before,'Scene changed during Actor selection')
            return {state=count==1 and 'unique' or count==0 and 'missing' or 'ambiguous',count=count,actor=match},scene,before
        end
        function fdk.find_unique_actor(selector,...)
            assert(type(selector)=='table' and select('#',...)==0,'expected one Actor selector')
            for key in next,selector do
                assert(key=='name' or key=='class_name' or key=='entity_id','unknown Actor selector field')
            end
            local name,class,id=rawget(selector,'name'),rawget(selector,'class_name'),rawget(selector,'entity_id')
            assert(name~=nil or class~=nil or id~=nil,'expected at least one Actor selector field')
            assert(name==nil or (type(name)=='string' and #name<=31 and not name:find('%z')),'invalid stored Actor name')
            assert(class==nil or valid_actor_class(class),'invalid exact Actor class')
            assert(id==nil or (math.type(id)=='integer' and id>=0 and id<=0xffffffff),'expected a uint32 entity ID')
            local result=select_unique_actor(name,class,id)
            return result
        end
        function fdk.scene_actor_position_snapshot(name, class_name, ...)
            assert(select('#',...)==0 and type(name)=='string' and #name<=31 and not name:find('%z') and
                   (class_name==nil or valid_actor_class(class_name)), 'expected stored Actor name and optional exact class')
            if fdk.binding_kind('engine.scene_actor_details')=='typed' then
                local selected=fdk.scene_actor_transform_snapshot(1,name,class_name)
                if not selected then return nil end
                return {state=selected.state,count=selected.count,stored_name=name,actor_class=selected.actor_class,
                        position=selected.translation,atomic=false}
            end
            assert(fdk.binding_kind('engine.list')=='typed' and fdk.binding_kind('engine.property_schema')=='typed',
                   'Actor position selection unavailable')
            local selection,scene,address=select_unique_actor(name,class_name,nil)
            if not selection then return nil end
            local match=selection.actor
            local result={state=selection.state,count=selection.count,stored_name=name,atomic=false}
            if match then
                local fields=match:copy_properties({'name','class','position_x','position_y','position_z'}).values
                assert(fields.name==name and (not class_name or fields.class==class_name),'Actor selection changed')
                result.state,result.actor_class='unique',fields.class
                result.position={fields.position_x,fields.position_y,fields.position_z}
                for _,v in ipairs(result.position) do
                    assert(v>-math.huge and v<math.huge,'invalid Actor position')
                end
            end
            assert(scene.address==address,'Scene changed during Actor position selection')
            return result
        end
        function fdk.find_objects(class_filter, name_filter, include_derived)
            local objects = {}
            visit_scene_objects(class_filter, name_filter, include_derived, function(object)
                objects[#objects + 1] = object
            end)
            return objects
        end
        function fdk.current_player_actor(...)
            assert(select('#',...) == 0 and fdk.binding_kind('engine.list') == 'typed'
                   and fdk.binding_kind('engine.get') == 'typed', 'current player Actor selection unavailable')
            local scene, player = fdk.object('scene'), fdk.object('player')
            local scene_key, player_key = scene.address, player.address
            local match
            if scene_key and player_key then
                local class = player.class
                assert(valid_actor_class(class), 'current player class unavailable')
                match = visit_scene_objects(class, nil, false, function(actor)
                    if actor.address == player_key and actor.class == class then return actor end
                end)
            end
            assert(scene.address == scene_key and player.address == player_key and
                   (not match or match:is_current_player()), 'Scene or player changed during selection')
            return match
        end
        function fdk.find_actor_by_entity_id(id, class_name, ...)
            assert(select('#',...)==0 and math.type(id)=='integer' and id>=0 and id<=0xffffffff and
                   (class_name==nil or valid_actor_class(class_name)), 'expected uint32 entity ID and optional exact Actor class')
            local selection=select_unique_actor(nil,class_name,id)
            if selection then selection.entity_id=id end
            return selection
        end
        function fdk.find_object(class_filter, name_filter, include_derived)
            return visit_scene_objects(class_filter, name_filter, include_derived, function(object) return object end)
        end
        function fdk.copy_scene_objects(limit, class_filter, name_filter, include_derived)
            if limit == nil then limit = 64 end
            assert(math.type(limit) == 'integer' and limit >= 1 and limit <= 256, 'scene object copy limit must be 1..256')
            local records = {}
            local truncated = visit_scene_objects(class_filter, name_filter, include_derived, function(object, name)
                if #records == limit then return true end
                local class_name, actor_name = object.class, name or object.name
                assert(type(class_name) == 'string' and type(actor_name) == 'string', 'scene object changed during copy')
                records[#records + 1] = {class_name = class_name, name = actor_name}
            end)
            return {records = records, truncated = truncated == true}
        end
    )lua" R"lua(
        local hook_phases={
            {'application.update',true,true},
            {'script.command',false,true},
            {'script.command.argument',true,nil},
            {'script.command.capture',false,nil},
            {'script.command.completion',nil,false},
            {'actor.type_name',false,false},
            {'actor.type_id',false,true},
            {'actor.type_flags',false,true},
            {'actor.get_transform',false,false},
            {'actor.set_placement',false,false},
            {'status.resource_change',false,false}
        }
        function fdk.hook_schema(name,...)
            assert(select('#',...)==0 and (name==nil or type(name)=='string'),'expected an optional hook name')
            local rows={}
            if fdk.binding_kind('engine.hook_supported')~='typed' then return rows end
            for _,entry in ipairs(hook_phases) do
                if (name==nil or name==entry[1]) and fdk.invoke('engine.hook_supported',entry[1]) then
                    if entry[2]~=nil then rows[#rows+1]={name=entry[1],phase='pre',accepts_replacement=entry[2]} end
                    if entry[3]~=nil then
                        rows[#rows+1]={name=entry[1],phase='post',accepts_replacement=entry[3]}
                    end
                end
            end
            return rows
        end
        function fdk.hook(name, phase, callback)
            assert(phase == 'pre' or phase == 'post', 'hook phase must be pre or post')
            assert(type(callback) == 'function', 'hook callback must be a function')
            assert(fdk.invoke('engine.hook_supported', name), 'unsupported engine function hook')
            if name == 'script.command.argument' or name == 'script.command.capture' then
                assert(phase == 'pre', 'command argument hooks support pre phase only')
                return fdk.on('hook.' .. name .. '.' .. phase, callback)
            end
            if name == 'script.command.completion' then
                assert(phase == 'post', 'command completion hooks support post phase only')
                return fdk.on('hook.script.command.completion.post', callback)
            end
            if name == 'script.command' or name == 'actor.type_name' or name == 'actor.type_id' or name == 'actor.type_flags' or name == 'actor.get_transform' or name=='actor.set_placement' or name=='status.resource_change' then return fdk.on('hook.' .. name .. '.' .. phase, callback) end
            return fdk.on('hook.' .. name .. '.' .. phase, function(root, ...)
                return callback(fdk.object(root), ...)
            end)
        end
        function fdk.observe_hook(name,phase,callback)
            assert(type(callback)=='function','hook observer must be a function')
            return fdk.hook(name,phase,function(...) callback(...) end)
        end
        function fdk.decode_command_arguments(count,raw,...)
            assert(select('#',...)==0 and (count==nil or (math.type(count)=='integer' and count>=0 and count<=0xffffffff)),
                   'invalid captured argument count')
            if raw==nil then return {state='unavailable',count=count} end
            assert(count and count<=32 and type(raw)=='string' and #raw==count*4,'invalid captured argument bytes')
            local arguments={}
            for i=1,count do
                local word=string.unpack('<I4',raw,1+4*(count-i))
                local tag=word>>30
                local arg={index=i-1,word=word,tag=tag,kind='opaque'}
                if tag==1 then
                    arg.kind='integer'
                    arg.value=(word & 0x3fffffff)-((word & 0x20000000)<<1)
                elseif tag==2 then
                    local value=string.unpack('<f',string.pack('<I4',(word<<2)&0xffffffff))
                    if value>-math.huge and value<math.huge then arg.kind,arg.value='float',value
                    else arg.kind='nonfinite' end
                end
                arguments[i]=arg
            end
            return {state='complete',count=count,arguments=arguments}
        end
        local on_command_capture,on_command_completion=fdk._on_command_capture,fdk._on_command_completion
        fdk._on_command_capture,fdk._on_command_completion=nil,nil
        local function check_observed_command(hook,group,command,callback,extra)
            assert(extra==0 and math.type(group)=='integer' and group>=0 and group<28 and
                   math.type(command)=='integer' and command>=0 and command<256 and type(callback)=='function',
                   'expected group 0..27, command 0..255 and a callback')
            assert(fdk.binding_kind('engine.script_command_info')=='typed' and
                   fdk.binding_kind('engine.hook_supported')=='typed' and
                   fdk.invoke('engine.hook_supported',hook), 'VM command capture unavailable')
            assert(fdk.invoke('engine.script_command_info',group,command), 'unimplemented VM command')
        end
        function fdk.observe_script_command(group,command,callback,...)
            check_observed_command('script.command.capture',group,command,callback,select('#',...))
            return on_command_capture(group,command,function(g,id,program,fn,count,raw)
                callback({group=g,command=id,program=program,function_name=fn,
                          arguments=fdk.decode_command_arguments(count,raw)})
            end)
        end
        function fdk.observe_script_command_completion(group,command,callback,...)
            check_observed_command('script.command.completion',group,command,callback,select('#',...))
            return on_command_completion(group,command,function(g,id,program,fn,count,raw,word,result)
                callback({group=g,command=id,program=program,function_name=fn,
                          arguments=fdk.decode_command_arguments(count,raw),result_word=word,result=result})
            end)
        end
    )lua" R"lua(
        function fdk.stored_characters(...)
            assert(select('#', ...) == 0, 'stored_characters expects no arguments')
            local words = table.pack(fdk.invoke('engine.stored_character_ids'))
            assert(words.n == 1, 'invalid stored character result')
            local bytes = words[1]
            if bytes == nil then return nil end
            assert(type(bytes) == 'string' and #bytes == 400, 'invalid stored character key array')
            local characters, by_id, excluded = {}, {}, 0
            for offset = 1, #bytes, 4 do
                local id = string.unpack('<I4', bytes, offset)
                if id >= 65535 then
                    excluded = excluded + 1
                elseif by_id[id] then
                    by_id[id].records = by_id[id].records + 1
                else
                    local entry = {char_id=id, records=1}
                    by_id[id] = entry
                    characters[#characters+1] = entry
                end
            end
            return {characters=characters, excluded_records=excluded, atomic=false}
        end
        local function check_quartz_character(character)
            assert(math.type(character)=='integer' and character>=0 and character<65535,
                   'expected a character ID from 0 through 65534')
        end
        function fdk.quartz_catalog(...)
            assert(select('#',...)==0,'quartz_catalog takes no arguments')
            local result=table.pack(fdk.invoke('engine.quartz_catalog'))
            if result.n==1 and result[1]==nil then return nil end
            local capacity,raw=result[1],result[2]
            assert(result.n==2 and math.type(capacity)=='integer' and (capacity==6 or capacity==7) and
                   type(raw)=='string' and #raw>0 and #raw<=4096*6 and #raw%6==0,'invalid Quartz catalog')
            local items={}
            for at=1,#raw,6 do
                local id,group,flags,word=string.unpack('<I2BBI2',raw,at)
                assert(id>0 and id<5000 and not items[id] and flags<=3 and (capacity==7 or word==0),
                       'invalid Quartz rule')
                local scope=(flags & 1)~=0 and 'character' or (flags & 2)~=0 and 'line' or 'none'
                local rule={item_id=id,duplicate_group=group,duplicate_scope=scope}
                if capacity==7 then rule.minimum_slot_level=(word-1) & 0xffffffff end
                items[id]=rule
            end
            return {items=items,atomic=false}
        end
        function fdk.orbment_slot_definitions(character,...)
            assert(select('#',...)==0,'expected one character ID')
            check_quartz_character(character)
            local result=table.pack(fdk.invoke('engine.orbment_slot_definitions',character))
            if result.n==1 and result[1]==nil then return nil end
            local capacity,raw=result[1],result[2]
            assert(result.n==2 and math.type(capacity)=='integer' and (capacity==6 or capacity==7) and
                   type(raw)=='string' and #raw%3==0 and #raw<=capacity*3,'invalid Orbment slot definitions')
            local slots={}
            for i=1,#raw,3 do
                local line,element,bypass=raw:byte(i,i+2)
                local slot={index=#slots,line_id=line,element_restriction=element}
                if capacity==6 then slot.level_bypass=bypass~=0 else assert(bypass==0,'unexpected level bypass') end
                slots[#slots+1]=slot
            end
            return {char_id=character,slot_capacity=capacity,slots=slots,atomic=false}
        end
        local function read_quartz_words(character)
            local words = table.pack(fdk.invoke('engine.quartz_slots', character))
            if words.n == 1 and words[1] == nil then return nil end
            local count = words[1]
            assert(math.type(count) == 'integer' and (count == 0 or count == 6 or count == 7) and
                   words.n == 1 + 2*count, 'invalid Quartz slot result')
            for i=2,words.n do
                local word=words[i]
                assert(math.type(word)=='integer' and word>=0 and word<=0xffffffff,'invalid Quartz slot word')
            end
            return words
        end
        local function quartz_snapshot(character,words)
            if not words then return nil end
            local count,slots=words[1],{}
            for i=1,count do
                slots[i]={index=i-1,item_id=words[1+i],level=words[1+count+i]}
            end
            return {char_id=character,present=count>0,slots=slots,atomic=false}
        end
        function fdk.quartz_slots(character,...)
            assert(select('#',...)==0,'quartz_slots expects one character ID')
            check_quartz_character(character)
            return quartz_snapshot(character,read_quartz_words(character))
        end
        local function inventory_selection(ids)
            assert(type(ids)=='table','expected an array of item IDs')
            local count,seen=rawlen(ids),{}
            assert(count>=1 and count<=64,'select 1..64 item IDs')
            for key in next,ids do
                assert(math.type(key)=='integer' and key>=1 and key<=count,'expected dense item ID array')
            end
            local selected={}
            for i=1,count do
                local id=rawget(ids,i)
                assert(math.type(id)=='integer' and id>=0 and id<5000 and not seen[id],'invalid or duplicate item ID')
                seen[id],selected[i]=true,id
            end
            return selected
        end
        local function read_inventory(selected)
            local count=#selected
            local values=table.pack(fdk.invoke('engine.inventory_counts',table.unpack(selected)))
            if values.n==1 and values[1]==nil then return nil end
            assert(values.n==count,'inventory count result differs from selection')
            local items={}
            for i,id in ipairs(selected) do
                local n=values[i]
                assert(math.type(n)=='integer' and n>=0 and n<=0x1fffffff,'invalid inventory count')
                items[id]=n
            end
            return {counts=items,atomic=false}
        end
        function fdk.inventory_counts(ids,...)
            assert(select('#',...)==0,'expected one array of item IDs')
            return read_inventory(inventory_selection(ids))
        end
        local function read_inventory_records(selected)
            local result=table.pack(fdk.invoke('engine.inventory_records',table.unpack(selected)))
            if result.n==1 and result[1]==nil then return nil end
            local bytes=result[1]
            assert(result.n==1 and type(bytes)=='string' and #bytes==8*#selected,'invalid inventory record bytes')
            local items={}
            for i,id in ipairs(selected) do
                local count,marker=string.unpack('<I4I4',bytes,8*i-7)
                local wide=id>=310 and id<=317
                local ordinary=id~=0 and (id<310 or id>318)
                assert(count<=(wide and 0x1fffffff or 0xffff) and
                       (ordinary and (marker==1 or marker==2) or not ordinary and marker==0),'invalid inventory record')
                local item={count=count}
                if ordinary then item.acquisition_mark=marker==2 end
                items[id]=item
            end
            return {items=items,atomic=false}
        end
        function fdk.inventory_records(ids,...)
            assert(select('#',...)==0,'expected one array of item IDs')
            return read_inventory_records(inventory_selection(ids))
        end
    )lua" R"lua(
        local function quartz_targets(desired)
            assert(type(desired)=='table' and getmetatable(desired)==nil,'expected a slot array')
            local count=rawlen(desired)
            assert(count==6 or count==7,'expected six or seven slot items')
            for key in next,desired do
                assert(math.type(key)=='integer' and key>=1 and key<=count,'invalid slot array key')
            end
            local items,wanted={},{}
            for i=1,count do
                local id=rawget(desired,i)
                assert(math.type(id)=='integer' and id>=0 and id<=0xffffffff,'invalid target item ID')
                if id~=0 then
                    if not wanted[id] then items[#items+1]=id; wanted[id]=0 end
                    wanted[id]=wanted[id]+1
                end
            end
            table.sort(items)
            return count,items,wanted
        end
        local function recheck_quartz(character,before)
            local after=read_quartz_words(character)
            assert(after and after.n==before.n,'character changed during Quartz preview')
            for i=1,before.n do assert(after[i]==before[i],'Quartz configuration changed during preview') end
        end
        function fdk.quartz_stock_requirements(character,desired,...)
            assert(select('#',...)==0,'expected a character ID and desired slot items')
            check_quartz_character(character)
            local count,items,wanted=quartz_targets(desired)
            local before=read_quartz_words(character)
            if not before or before[1]==0 then return nil end
            assert(before[1]==count,'target slot count differs from character')
            local selected,equipped={},{}
            for _,id in ipairs(items) do
                if id<5000 then selected[#selected+1]=id end
            end
            for i=1,count do
                local id=before[i+1]
                equipped[id]=(equipped[id] or 0)+1
            end
            local stock=#selected>0 and read_inventory(selected) or nil
            recheck_quartz(character,before)
            local rows={}
            for _,id in ipairs(items) do
                local held=equipped[id] or 0
                local extra=math.max(0,wanted[id]-held)
                local spare=stock and stock.counts[id]
                rows[#rows+1]={item_id=id,desired_slots=wanted[id],currently_slotted=held,
                    additional_copies=extra,observed_inventory=spare,
                    shortfall_against_observed_count=spare and math.max(0,extra-spare) or nil}
            end
            return {char_id=character,current=quartz_snapshot(character,before),items=rows,atomic=false}
        end
        local function inventory_bytes()
            local result=table.pack(fdk.invoke('engine.inventory_items'))
            assert(result.n==1,'invalid inventory result count')
            return result[1]
        end
        local function inventory_rows(raw)
            if raw==nil then return nil end
            assert(type(raw)=='string' and #raw<=40000 and #raw%8==0,'invalid inventory rows')
            local items,last={},-1
            for at=1,#raw,8 do
                local id,count=string.unpack('<I4I4',raw,at)
                local maximum=(id>=310 and id<=317) and 0x1fffffff or 0xffff
                assert(id>last and id<5000 and count>0 and count<=maximum,'invalid inventory ID or count')
                items[#items+1]={item_id=id,count=count}
                last=id
            end
            return items
        end
        function fdk.inventory_items(...)
            assert(select('#',...)==0,'inventory_items takes no arguments')
            local items=inventory_rows(inventory_bytes())
            return items and {items=items,atomic=false}
        end
    )lua" R"lua(
        function fdk.quartz_item_definitions(ids,...)
            assert(select('#',...)==0,'expected an item ID array')
            local selected=inventory_selection(ids)
            local result=table.pack(fdk.invoke('engine.quartz_item_definitions',table.unpack(selected)))
            assert(result.n==1,'invalid Quartz item result count')
            local bytes=result[1]
            if bytes==nil then return nil end
            assert(type(bytes)=='string' and #bytes%4==0 and #bytes<=268*#selected,'invalid Quartz item bytes')
            local items,missing,offset={},{},1
            for _,id in ipairs(selected) do
                if offset<=#bytes and string.unpack('<I4',bytes,offset)==id then
                    local _,element,count,at=string.unpack('<I4I4I4',bytes,offset)
                    assert(element<=255 and count>=1 and count<=64 and at+4*count-1<=#bytes,
                           'invalid Quartz item character list')
                    local characters={}
                    for i=1,count do characters[i],at=string.unpack('<I4',bytes,at) end
                    items[id]={item_id=id,element=element,characters=characters,any_character=characters[1]==65535}
                    offset=at
                else
                    missing[#missing+1]=id
                end
            end
            assert(offset==#bytes+1,'unexpected Quartz item ID or trailing data')
            return {items=items,missing_ids=missing,atomic=false}
        end
    )lua" R"lua(
        local function quartz_install_code(character,i,id,current,layout,catalog,definitions)
            if id==0 then return nil,'removal' end
            local slot,rule,item=current.slots[i],layout.slots[i],definitions[id]
            local candidate=catalog[id]
            if not rule or not item or not candidate then return nil,'missing_input' end
            local sky2=layout.slot_capacity==7
            if not item.any_character then
                local allowed=false
                for _,member in ipairs(item.characters) do
                    if member==character then allowed=true; break end
                end
                if not allowed then return sky2 and 8 or 3,'character_restriction' end
            end
            if rule.element_restriction~=0 and rule.element_restriction~=item.element then
                return sky2 and 5 or 3,'slot_element'
            end
            if sky2 then
                if candidate.minimum_slot_level==nil then return nil,'missing_input' end
                if slot.level<candidate.minimum_slot_level then return 3,'slot_level' end
            elseif slot.level==0 and not rule.level_bypass then return 3,'slot_level' end
            local scope=candidate.duplicate_scope
            local unknown=false
            if scope~='none' then
                for j,other in ipairs(current.slots) do
                    if j~=i and other.item_id~=0 then
                        local line=layout.slots[j] and layout.slots[j].line_id
                        local relevant=scope=='character' or line==nil or line==rule.line_id
                        if relevant then
                            local held=catalog[other.item_id]
                            if not held then unknown=true
                            elseif held.duplicate_group==candidate.duplicate_group then
                                if scope=='character' then return 1,'character_duplicate' end
                                if line~=nil then return 2,'line_duplicate' end
                                unknown=true
                            end
                        end
                    end
                end
            end
            if unknown then return nil,'missing_duplicate_input' end
            if id==slot.item_id then return sky2 and 4 or 3,'already_equipped' end
            return 0,'compatible'
        end
        function fdk.quartz_install_checks(character,desired,...)
            assert(select('#',...)==0,'expected a character ID and desired slot items')
            check_quartz_character(character)
            local count,items=quartz_targets(desired)
            local before=read_quartz_words(character)
            if not before or before[1]==0 then return nil end
            assert(before[1]==count,'target slot count differs from character')
            local current=quartz_snapshot(character,before)
            local layout=fdk.orbment_slot_definitions(character)
            local catalog=fdk.quartz_catalog()
            if not layout or not catalog then return nil end
            assert(layout.slot_capacity==count,'Orbment slot capacity differs from equipment')
            local ids={}
            for _,id in ipairs(items) do if id<5000 then ids[#ids+1]=id end end
            local definitions={}
            if #ids>0 then
                local rows=fdk.quartz_item_definitions(ids)
                if not rows then return nil end
                definitions=rows.items
            end
            recheck_quartz(character,before)
            local checks={}
            for i=1,count do
                local code,reason=quartz_install_code(character,i,desired[i],current,layout,catalog.items,definitions)
                checks[i]={index=i-1,item_id=desired[i],code=code,reason=reason}
            end
            return {char_id=character,current=current,checks=checks,atomic=false}
        end
    )lua" R"lua(
        function fdk.quartz_slot_options(character,index,first_id,...)
            check_quartz_character(character)
            assert(select('#',...)==0 and math.type(index)=='integer' and index>=0 and index<7 and
                   (first_id==nil or (math.type(first_id)=='integer' and first_id>=0 and first_id<5000)),
                   'expected a zero-based slot and optional first item ID')
            local before=read_quartz_words(character)
            if not before or before[1]==0 then return nil end
            assert(index<before[1],'slot outside character equipment')
            local current=quartz_snapshot(character,before)
            local layout=fdk.orbment_slot_definitions(character)
            local catalog=fdk.quartz_catalog()
            if not layout or not catalog then return nil end
            assert(layout.slot_capacity==before[1],'Orbment slot capacity differs from equipment')
            local function page()
                local stock=fdk.inventory_items()
                if not stock then return nil end
                local ids,counts={},{}
                for _,row in ipairs(stock.items) do
                    if row.item_id>=(first_id or 0) and catalog.items[row.item_id] then
                        if #ids==64 then return ids,counts,row.item_id end
                        ids[#ids+1]=row.item_id
                        counts[#counts+1]=row.count
                    end
                end
                return ids,counts
            end
            local ids,counts,next_id=page()
            if not ids then return nil end
            local options={}
            if #ids>0 then
                local definitions=fdk.quartz_item_definitions(ids)
                local names=fdk.item_definitions(ids,true)
                if not definitions or not names then return nil end
                for i,id in ipairs(ids) do
                    local code,reason=quartz_install_code(character,index+1,id,current,layout,catalog.items,definitions.items)
                    local item=names.items[id]
                    options[i]={item_id=id,name=item and item.name,count=counts[i],code=code,reason=reason}
                end
            end
            local again,stock,next_again=page()
            assert(again and #again==#ids and next_again==next_id,'spare Quartz selection changed')
            for i,id in ipairs(ids) do
                assert(again[i]==id and stock[i]==counts[i],'spare Quartz inventory changed')
            end
            recheck_quartz(character,before)
            return {char_id=character,index=index,current=current,options=options,next_item_id=next_id,atomic=false}
        end
        function fdk.item_definitions(ids,with_names,...)
            assert(select('#',...)==0 and (with_names==nil or type(with_names)=='boolean'),
                   'expected an item ID array and optional name selection')
            local selected=inventory_selection(ids)
            local binding=with_names and 'engine.named_item_definitions' or 'engine.item_definitions'
            local result=table.pack(fdk.invoke(binding,table.unpack(selected)))
            if result.n==1 and result[1]==nil then return nil end
            assert(result.n==(with_names and 2 or 1),'invalid item definition result')
            local names,name_at=result[2],1
            if with_names then assert(type(names)=='string' and #names<=257*#selected,'invalid item names') end
            local bytes=result[1]
            assert(type(bytes)=='string' and #bytes%8==0 and #bytes<=8*#selected,'invalid item definition bytes')
            local items,missing,offset={},{},1
            for _,id in ipairs(selected) do
                local key,size
                if offset<=#bytes then key,size=string.unpack('<I4I4',bytes,offset) end
                if key==id then
                    local capacity=(id>=310 and id<=317) and 99999 or size
                    items[id]={item_id=id,stack_size=size,return_limit=capacity}
                    if with_names then
                        local length
                        length,name_at=string.unpack('<I2',names,name_at)
                        if length~=0xffff then
                            assert(length<=255 and name_at+length-1<=#names,'invalid item name length')
                            local name=names:sub(name_at,name_at+length-1)
                            assert(not name:find('%z'),'invalid embedded zero in item name')
                            items[id].name=name
                            name_at=name_at+length
                        end
                    end
                    offset=offset+8
                else
                    missing[#missing+1]=id
                end
            end
            assert(offset==#bytes+1,'unexpected or out-of-order item definitions')
            assert(not with_names or name_at==#names+1,'unexpected item name bytes')
            return {items=items,missing_ids=missing,atomic=false}
        end
        function fdk.resource_battle_membership(...)
            assert(select('#',...)==0,'resource_battle_membership expects no arguments')
            local result=table.pack(fdk.invoke('engine.resource_battle_membership'))
            if result.n==1 and result[1]==nil then return {state='absent'} end
            local size,matches,index=table.unpack(result,1,3)
            assert(result.n==3 and math.type(size)=='integer' and size>=0 and size<=70 and
                   math.type(matches)=='integer' and matches>=0 and matches<=size and
                   ((matches==1 and math.type(index)=='integer' and index>=0 and index<size) or
                    (matches~=1 and index==nil)), 'invalid resource receiver membership')
            return {state=matches==1 and 'unique' or matches==0 and 'unlisted' or 'ambiguous',
                    roster_count=size, matches=matches, index=index}
        end
        local function copy_history_fields(entry)
            local copy={}
            for key,value in pairs(entry) do copy[key]=value end
            return copy
        end
        local function resource_membership(unavailable)
            if not unavailable then
                local ok, match = pcall(fdk.resource_battle_membership)
                if ok then return match end
            end
            return {state='unavailable'}
        end
        local function record_history(capacity,label,subscribe,copy_entry)
            assert(math.type(capacity)=='integer' and capacity>=1 and capacity<=1024,
                   label..' history capacity must be 1..1024')
            local ring,sequence={},0
            local token=subscribe(function(entry)
                assert(sequence<math.maxinteger,'history sequence exhausted')
                sequence=sequence+1
                entry.sequence=sequence
                ring[(sequence-1)%capacity+1]=entry
            end)
            local history={}
            function history.read(after_sequence, limit)
                assert(math.type(after_sequence)=='integer' and after_sequence>=0 and after_sequence<=sequence,
                       label..' history cursor outside this recording')
                assert(limit==nil or (math.type(limit)=='integer' and limit>=0 and limit<=1024),
                       label..' history read limit must be 0..1024')
                local first=math.max(after_sequence,sequence-capacity)
                local last=first+math.min(sequence-first,limit or capacity)
                local entries={}
                for i=first+1,last do
                    entries[#entries+1]=copy_entry(ring[(i-1)%capacity+1])
                end
                return {entries=entries,missed=first-after_sequence,sequence=last,latest=sequence}
            end
            function history.stop()
                return fdk.off(token)
            end
            return history
        end
        function fdk.resource_change_history(capacity, with_roster)
            return record_history(capacity,'resource',function(append)
                assert(with_roster==nil or type(with_roster)=='boolean','with_roster must be boolean')
                if with_roster then
                    assert(fdk.binding_kind('engine.resource_battle_membership')=='typed','resource roster lookup unavailable')
                end
                return fdk.hook('status.resource_change','post',function(_,word,level,resource,operation,
                        request,before,maximum,after,after_maximum,copy_error)
                    local entry={observed_unix=os.time(),status_word=word,level=level,resource=resource,
                        operation=operation,request=request,before=before,maximum=maximum,after=after,
                        after_maximum=after_maximum,copy_error=copy_error}
                    if with_roster then
                        local match=resource_membership(copy_error)
                        entry.roster_state,entry.roster_count=match.state,match.roster_count
                        entry.roster_matches,entry.roster_index=match.matches,match.index
                    end
                    append(entry)
                end)
            end,copy_history_fields)
        end
        function fdk.on_combat_resource_change(callback,with_target_status,...)
            assert(select('#',...)==0 and type(callback)=='function' and
                   (with_target_status==nil or type(with_target_status)=='boolean'),
                   'expected a combat resource change callback and optional target status flag')
            local capabilities=fdk.combat_observation_capabilities()
            local basis,with_roster=capabilities.resource_changes,capabilities.resource_target_status~=nil
            if not basis or (with_target_status and not with_roster) then return nil,'unsupported' end
            local sequence=0
            return fdk.hook(basis,'post',function(_address,word,_level,resource,operation,request,before,maximum,
                                                 after,after_maximum,copy_error)
                assert(sequence<math.maxinteger,'combat resource change sequence exhausted')
                sequence=sequence+1
                local row={kind='resource_change',basis=basis,sequence=sequence,resource=resource,
                           operation=operation,request=request,before=before,maximum=maximum,
                           state='unavailable',copy_error=copy_error}
                if not copy_error and after~=nil and after_maximum~=nil then
                    row.state,row.after,row.after_maximum,row.delta='copied',after,after_maximum,after-before
                end
                row.target=with_roster and resource_membership(row.state=='unavailable') or {state='unavailable'}
                if with_target_status and row.target.state=='unique' then
                    if math.type(word)=='integer' and word>=0 and word<=0xffffffff then
                        row.target.status_word=word
                    else
                        row.target={state='unavailable'}
                    end
                end
                callback(row)
            end)
        end
        function fdk.script_command_completion_history(group,command,capacity,...)
            assert(select('#',...)==0,'unexpected command history arguments')
            return record_history(capacity,'command',function(append)
                return fdk.observe_script_command_completion(group,command,function(entry)
                    entry.observed_unix=os.time()
                    append(entry)
                end)
            end,function(entry)
                local copy=copy_history_fields(entry)
                copy.arguments=copy_history_fields(entry.arguments)
                if entry.arguments.arguments then
                    local words={}
                    for i,row in ipairs(entry.arguments.arguments) do words[i]=copy_history_fields(row) end
                    copy.arguments.arguments=words
                end
                return copy
            end)
        end
        fdk.unhook = fdk.off
        function fdk.bind_key(key, callback, modifiers)
            assert(math.type(key) == 'integer' and key >= 8 and key < 255 and key ~= 0x78 and key ~= 0x79 and key ~= 0x7a,
                'key must be a Windows keyboard virtual-key code; F9/F10/F11 are reserved')
            modifiers = modifiers or 0
            assert(math.type(modifiers) == 'integer' and modifiers >= 0 and modifiers <= 7,
                'key modifiers must be a bitmask: Shift=1, Ctrl=2, Alt=4')
            assert(type(callback) == 'function', 'key callback must be a function')
            return fdk.on('input.key', function(code, pressed, held)
                if code == key and pressed and held == modifiers then callback(code, held) end
            end)
        end
        fdk.unbind_key = fdk.off
        -- One permanent update handler lets timers be scheduled from callbacks without
        -- mutating the C++ handler vector during dispatch.
        local timers, timer_count, next_timer = {}, 0, 0
        local function schedule(seconds, callback, repeating, ...)
            assert(type(seconds) == 'number' and seconds == seconds and seconds >= 0 and seconds <= 31536000,
                'timer delay must be finite and between zero and one year')
            assert(not repeating or seconds >= 0.000001, 'timer interval must be at least one microsecond')
            assert(type(callback) == 'function', 'timer callback must be a function')
            assert(timer_count < 1024, 'mod timer limit reached')
            assert(next_timer < math.maxinteger, 'timer identifiers exhausted')
            next_timer = next_timer + 1
            timers[next_timer] = {remaining=seconds, interval=repeating and seconds, callback=callback, args=table.pack(...)}
            timer_count = timer_count + 1
            return next_timer
        end
        function fdk.delay(seconds, callback, ...) return schedule(seconds, callback, false, ...) end
        function fdk.every(seconds, callback, ...) return schedule(seconds, callback, true, ...) end
        function fdk.cancel_timer(token)
            if timers[token] == nil then return false end
            timers[token] = nil
            timer_count = timer_count - 1
            return true
        end
    )lua" R"lua(
        -- A successful read can start a new comparison even when the value
        -- itself is nil. Keep this signal private to the polling helpers.
        local new_baseline={}
        local function observe_copy(reader, keys, seconds, callback, on_interruption, reset_on_interruption, scope_keys, copy_value)
            assert(type(seconds)=='number' and seconds>=0.01 and seconds<=60,
                   'snapshot observation interval must be finite and between 0.01 and 60 seconds')
            assert(type(callback)=='function','snapshot observer must be a function')
            local previous, initialized, interrupted
            local clone=copy_value or function(value)
                if value==nil then return nil end
                local result={}
                for _,key in ipairs(keys) do result[key]=value[key] end
                return result
            end
            return fdk.every(seconds,function()
                local value,stable=reader()
                if stable==false then
                    if (on_interruption or reset_on_interruption) and not interrupted then
                        previous,initialized,interrupted=nil,false,true
                        if on_interruption then on_interruption() end
                    end
                    return
                end
                interrupted=false
                if stable==new_baseline then previous,initialized=nil,false end
                if scope_keys and previous and value then
                    for _,key in ipairs(scope_keys) do
                        if previous[key]~=value[key] then previous,initialized=nil,false; break end
                    end
                end
                local changed=not initialized or (value==nil)~=(previous==nil)
                if value and previous then
                    for _,key in ipairs(keys) do if value[key]~=previous[key] then changed=true end end
                end
                if changed then
                    local old,initial=clone(previous),not initialized
                    previous=clone(value);initialized=true
                    callback(clone(value),old,initial)
                end
            end)
        end
        function fdk.observe_mod_snapshot(provider,channel,version,seconds,callback,...)
            assert(select('#',...)==0,'unexpected snapshot observer arguments')
            local read=fdk.read_mod_snapshot
            read(provider,channel,version)
            return observe_copy(function()
                local bytes,revision,instance=read(provider,channel,version)
                if bytes~=nil then return {bytes=bytes,revision=revision,instance=instance} end
            end,{'bytes','revision','instance'},seconds,callback)
        end
        function fdk.observe_application_state(seconds,callback)
            return observe_copy(fdk.application_state_snapshot,{'state_id'},seconds,callback)
        end
    )lua" R"lua(
        local function observe_battle_state(snapshot,keys,seconds,callback,on_interruption)
            assert(on_interruption==nil or type(on_interruption)=='function','expected optional interruption callback')
            local reason
            local function read()
                local ok,value=pcall(snapshot)
                if ok then return value end
                reason=tostring(value)
                return nil,false
            end
            local notify=on_interruption and function() on_interruption(reason) end
            return observe_copy(read,keys,seconds,callback,notify,true)
        end
        function fdk.observe_battle_activity(seconds,callback,on_interruption,...)
            assert(select('#',...)==0 and fdk.binding_kind('engine.battle_activity')=='typed',
                   'battle activity observation unavailable or unexpected arguments')
            return observe_battle_state(fdk.battle_activity_snapshot,{'active','roster_count','raw_flags','atomic'},
                                        seconds,callback,on_interruption)
        end
        function fdk.observe_turn_battle(seconds,callback,on_interruption,...)
            assert(select('#',...)==0 and fdk.binding_kind('engine.turn_battle')=='typed',
                   'turn battle observation unavailable or unexpected arguments')
            return observe_battle_state(fdk.turn_battle_snapshot,{'active','atomic'},seconds,callback,on_interruption)
        end
        function fdk.observe_wave_battle(seconds,callback,on_interruption,...)
            assert(select('#',...)==0 and fdk.binding_kind('engine.wave_battle')=='typed',
                   'wave battle observation unavailable or unexpected arguments')
            return observe_battle_state(fdk.wave_battle_snapshot,{'active','atomic'},seconds,callback,on_interruption)
        end
        local function observe_guarded(reader,keys,seconds,callback,on_failure)
            assert(on_failure==nil or type(on_failure)=='function','expected an optional failure callback')
            local token
            local function read()
                local ok,value,scope=pcall(reader)
                if ok then return value,scope==new_baseline and new_baseline or nil end
                fdk.cancel_timer(token)
                if on_failure then on_failure(tostring(value)) else error(value) end
                return nil,false
            end
            token=observe_copy(read,keys,seconds,callback)
            return token
        end
    )lua" R"lua(
        local function changed_stock(previous,current,initial)
            local changes={}
            local i,j=1,1
            while i<=#previous or j<=#current do
                local old,new=previous[i],current[j]
                local id=math.min(old and old.item_id or math.huge,new and new.item_id or math.huge)
                local before,after=0,0
                if old and old.item_id==id then before=old.count; i=i+1 end
                if new and new.item_id==id then after=new.count; j=j+1 end
                if before~=after then
                    local row={item_id=id,after=after}
                    if not initial then row.before=before; row.delta=after-before end
                    changes[#changes+1]=row
                end
            end
            return changes
        end
        function fdk.observe_inventory_changes(seconds,callback,on_interruption)
            assert(fdk.binding_kind('engine.inventory_items')=='typed' and fdk.binding_kind('engine.get')=='typed',
                   'field inventory observation unavailable')
            assert(type(callback)=='function' and (on_interruption==nil or type(on_interruption)=='function'),
                   'expected inventory observer callbacks')
            local cached_bytes,cached_rows
            local function read()
                local scene=fdk.engine.scene
                local address,map=scene.address,scene.map_id
                if not address or type(map)~='string' or map=='' then return nil end
                local raw=inventory_bytes()
                if raw==nil or scene.address~=address or scene.map_id~=map then return nil end
                if raw~=cached_bytes then
                    cached_rows=inventory_rows(raw)
                    cached_bytes=raw
                end
                return {scene=address,map=map,items=cached_rows}
            end
            return observe_copy(function()
                local ok,sample=pcall(read)
                if not ok or not sample then return nil,false end
                return sample
            end,{'scene','map','items'},seconds,function(now,previous,initial)
                local rows=changed_stock(previous and previous.items or {},now.items,initial)
                callback({map_id=now.map,initial=initial,held=#now.items,changes=rows,atomic=false})
            end,on_interruption,true,{'scene','map'})
        end
    )lua" R"lua(
        function fdk.observe_inventory_counts(ids,seconds,callback,on_failure)
            assert(fdk.binding_kind('engine.inventory_counts')=='typed','inventory counts unavailable')
            local selected=inventory_selection(ids)
            return observe_guarded(function()
                local snapshot=read_inventory(selected)
                return snapshot and snapshot.counts
            end,selected,seconds,callback,on_failure)
        end
        function fdk.observe_quartz_slots(character,seconds,callback,on_failure)
            assert(fdk.binding_kind('engine.quartz_slots')=='typed','Quartz slots unavailable')
            check_quartz_character(character)
            assert(type(callback)=='function','expected a Quartz slot observer')
            -- One count plus at most seven item and seven level words.
            local keys={}
            for i=1,15 do keys[i]=i end
            return observe_guarded(function() return read_quartz_words(character) end,keys,seconds,
                function(now,previous,initial)
                    callback(quartz_snapshot(character,now),quartz_snapshot(character,previous),initial)
                end,on_failure)
        end
        observe_conditions=function(reference,seconds,callback,on_failure)
            assert(fdk.binding_kind('engine.character_conditions')=='typed','character conditions unavailable')
            assert(type(callback)=='function','expected a condition observer callback')
            return observe_guarded(function()
                local raw=condition_bytes(fdk.invoke('engine.character_conditions',reference))
                if raw then return {raw=raw} end
            end,{'raw'},seconds,function(now,previous,initial)
                callback(condition_records(now and now.raw),condition_records(previous and previous.raw),initial)
            end,on_failure)
        end
    )lua" R"lua(
        local function scene_load_sequence()
            local load=fdk.scene_load_snapshot()
            return load and load.sequence or 0
        end
        local function resource_scene_boundary()
            local scene=fdk.current_scene_snapshot()
            return scene and scene.value,scene_load_sequence()
        end
        local function field_resource_sample(health_only)
            local scene,sequence=resource_scene_boundary()
            if not scene then return nil,'unavailable' end
            local binding=health_only and 'engine.player_health_sample' or 'engine.player_resource_sample'
            local row=table.pack(fdk.invoke(binding))
            local later,later_sequence=resource_scene_boundary()
            if later~=scene or later_sequence~=sequence then return nil,'transition' end
            if row.n==1 and row[1]==nil then return nil,'unavailable' end
            if health_only then
                local hp,maximum,selection,status_key=table.unpack(row,1,4)
                assert(row.n==4 and integer_health_word(hp)<=integer_health_word(maximum) and
                       math.type(selection)=='integer' and selection>=0 and selection<=0xffffffff and
                       math.type(status_key)=='integer' and status_key>=0 and status_key<=0xffffffff,
                       'invalid selected HP sample')
                return resource_copy(hp,maximum),string.pack('<I4I4',selection,status_key),scene,sequence
            end
            local key,index,owner,slot,name=table.unpack(row,7,11)
            assert(row.n==11 and math.type(key)=='integer' and key>=0 and key<=0xffffffff and key~=0xffff and
                   math.type(index)=='integer' and index>=0 and index<100 and
                   math.type(owner)=='integer' and owner>=1 and owner<=128 and
                   math.type(slot)=='integer' and slot>=1 and slot<=4096 and
                   type(name)=='string' and #name<=31 and not name:find('%z'),'invalid field resource selection')
            for i=1,6,2 do
                assert(integer_health_word(row[i])<=integer_health_word(row[i+1]),'invalid field resource pair')
            end
            return resource_copy(table.unpack(row,1,6)),string.pack('<I4I2I2I2s1',key,index,owner,slot,name),scene,sequence
        end
        local function sky_resource_reader()
            local player,scene = fdk.object('player'),fdk.object('scene')
            return function()
                local p,s,map=player.address,scene.address,scene.map_id
                if not p or not s or not map then return nil,'unavailable' end
                local values=fdk.player_resources()
                if player.address~=p or scene.address~=s or scene.map_id~=map then return nil,'transition' end
                if not values then return nil,'unavailable' end
                return values,p,s,map
            end
        end
        function fdk.observe_player_resources(seconds, callback, ...)
            local full=fdk.binding_kind('engine.player_resources')=='typed'
            local health_only=not full and fdk.binding_kind('engine.player_health_sample')=='typed'
            assert(select('#',...)==0 and (full or health_only),
                   'player resource observation unavailable')
            local read_sample
            if not health_only and fdk.binding_kind('engine.get')=='typed' then
                read_sample=sky_resource_reader()
            else
                assert((health_only or fdk.binding_kind('engine.player_resource_sample')=='typed') and
                       fdk.binding_kind('engine.current_scene')=='typed' and fdk.binding_kind('engine.scene_load')=='typed',
                       'player resource observation unavailable')
                read_sample=function() return field_resource_sample(health_only) end
            end
            local last_source,last_scene,last_marker
            local scope=0
            return observe_copy(function()
                local ok,row,source,scene,marker=pcall(read_sample)
                if not ok or not row then
                    last_source,last_scene,last_marker=nil,nil,nil
                    return {state=ok and source or 'read_failed'}
                end
                if source~=last_source or scene~=last_scene or marker~=last_marker then scope=scope+1 end
                last_source,last_scene,last_marker=source,scene,marker
                row.state,row.scope='present',scope
                return row
            end, {'state','scope','hp','max_hp','ep','max_ep','cp','max_cp'}, seconds,callback)
        end
        function fdk.observe_scene_loads(seconds,callback,...)
            assert(select('#',...)==0 and type(callback)=='function','expected a Scene load history callback')
            assert(type(seconds)=='number' and seconds>=0.01 and seconds<=60,
                   'snapshot observation interval must be finite and between 0.01 and 60 seconds')
            assert(fdk.binding_kind('engine.scene_load_history')=='typed',
                   'Scene load history is unavailable on this attachment')
            local watermark,wrapped=0,false
            return fdk.every(seconds,function()
                local history=fdk.scene_load_history()
                local entries=history.entries
                local latest=entries[#entries]
                if latest==nil then return end
                local restarted=(history.sequence_wrapped and not wrapped) or latest.sequence<watermark
                local missed
                if restarted then
                    watermark=0
                else
                    missed=math.max(0,entries[1].sequence-watermark-1)
                end
                if latest.sequence==watermark then return end
                local fresh={}
                for _,entry in ipairs(entries) do
                    if entry.sequence>watermark then fresh[#fresh+1]=entry end
                end
                watermark,wrapped=latest.sequence,history.sequence_wrapped
                callback({entries=fresh,missed=missed,sequence_restarted=restarted})
            end)
        end
        function fdk.observe_scene_identity(seconds, callback)
            return observe_copy(scene_identity_reader(), {'kind','value','atomic'}, seconds, callback)
        end
        local function same_scene_copy(before,after)
            return (before==nil and after==nil) or
                   (before~=nil and after~=nil and before.kind==after.kind and before.value==after.value)
        end
        local function checked_scene_load()
            local ok,load=pcall(fdk.scene_load_snapshot)
            if not ok then return nil end
            if load==nil then return 0 end
            if type(load)=='table' and math.type(load.sequence)=='integer' and load.sequence>0 then
                return load.sequence
            end
        end
        -- A completion can leave the Scene identifier unchanged. Compare the
        -- entire read, including its identity checks, even when a native copy fails.
        local function load_scoped(reader,mark_gap)
            local tracked=fdk.binding_kind('engine.scene_load')=='typed'
            if not tracked and not mark_gap then return reader end
            local function sequence()
                if tracked then return checked_scene_load() end
                return 0
            end
            local previous
            local function interrupt(reason)
                previous=nil
                if mark_gap then mark_gap(reason) end
                return nil,false
            end
            return function()
                local before=sequence()
                if before==nil then return interrupt('read_failed') end
                local ok,value,gap=pcall(reader)
                local after=sequence()
                if after==nil then return interrupt('read_failed') end
                if before~=after then return interrupt('scene_changed') end
                if not ok then
                    if mark_gap then return interrupt('read_failed') end
                    error(value,0)
                end
                if gap~=nil then return interrupt(gap or 'scene_changed') end
                local changed=previous~=after
                previous=after
                if changed then return value,new_baseline end
                return value
            end
        end
        function fdk.observe_scene_paths(seconds,callback,on_interruption,...)
            assert(select('#',...)==0 and (fdk.binding_kind('engine.scene_paths')=='typed' or
                   fdk.binding_kind('engine.scene_tree')=='typed'),'Scene path observation unavailable or unexpected arguments')
            assert(type(callback)=='function' and (on_interruption==nil or type(on_interruption)=='function'),
                   'expected a Scene paths observer and optional interruption callback')
            local scene=scene_identity_reader()
            local reason
            local function read_tree()
                local before=scene()
                local tree=fdk.scene_paths_snapshot()
                local after=scene()
                if not same_scene_copy(before,after) then return nil,'scene_changed' end
                if not tree then return {signature=''} end
                if not after then return nil,'scene_unavailable' end
                local parts={}
                for i,row in ipairs(tree.scenes) do
                    local leaf=row.path[#row.path]
                    parts[i]=string.pack('<I2I4s1I2',row.parent_index or 0,row.slot_count,leaf.class_name,leaf.ordinal)
                end
                tree.scene_kind,tree.scene_value=after.kind,after.value
                return {tree=tree,signature=table.concat(parts),scene_kind=after.kind,scene_value=after.value}
            end
            local function copy_row(row)
                if not row then return nil end
                local tree=row.tree
                local copy={signature=row.signature,scene_kind=row.scene_kind,scene_value=row.scene_value}
                if tree then
                    local scenes={}
                    for i,node in ipairs(tree.scenes) do
                        scenes[i]={path=copy_scene_path(node.path),parent_index=node.parent_index,slot_count=node.slot_count}
                    end
                    copy.tree={scene_count=tree.scene_count,scenes=scenes,atomic=false,
                               scene_kind=tree.scene_kind,scene_value=tree.scene_value}
                end
                return copy
            end
            local notify=on_interruption and function() on_interruption(reason) end
            local sample=load_scoped(read_tree,function(why) reason=why end)
            return observe_copy(sample,{'signature','scene_kind','scene_value'},seconds,function(now,previous,initial)
                callback(now and now.tree,previous and previous.tree,initial)
            end,notify,true,{'scene_kind','scene_value'},copy_row)
        end
    )lua" R"lua(
        -- Compare the original float bytes. Each delivery gets fresh path and transform tables.
        local function pack_actor_pose(row,pose)
            row.name=pose.first_name
            row.actor_selector=pose.actor_selector
            row.position=string.pack('<fff',table.unpack(pose.position))
            row.rotation=string.pack('<ffff',table.unpack(pose.rotation_xyzw))
        end
        local function unpack_actor_pose(row,path,slot,class_name)
            if not row.position then return nil end
            local x,y,z=string.unpack('<fff',row.position)
            local qx,qy,qz,qw=string.unpack('<ffff',row.rotation)
            return {path=copy_scene_path(path),direct_slot=slot,class_name=class_name,first_name=row.name,
                    position={x,y,z},rotation_xyzw={qx,qy,qz,qw},actor_selector=row.actor_selector,atomic=false}
        end
        local function check_slot_count(expected,direct_slot,guarded)
            assert(math.type(expected)=='integer' and expected>=direct_slot and
                   expected<=(guarded and 16384 or 4096),'invalid expected Scene slot count')
            assert(not guarded or fdk.binding_kind('engine.scene_actor_slots_by_path')=='typed','Scene slot counts unavailable')
        end
    )lua" R"lua(
        -- A bound reader never follows a recovery. Bracket the entire copy,
        -- including the Scene checks and failures, with observed completions.
        local function bind_scene_copy(guarded,copy,error_message)
            local scene=scene_identity_reader()
            local identity,sequence,failure
            local function sample()
                local before=scene()
                if not before then return nil,'scene_unavailable' end
                if identity and not same_scene_copy(identity,before) then return nil,'scene_changed' end
                local value,reason=copy(before)
                if not same_scene_copy(before,scene()) then return nil,'scene_changed' end
                identity=before
                return value,reason
            end
            local function read(...)
                assert(select('#',...)==0,error_message)
                if failure then return nil,failure end
                if not guarded then
                    local current=checked_scene_load()
                    if not current then failure='read_failed'
                    elseif sequence and current~=sequence then failure='scene_changed' end
                    if failure then return nil,failure end
                    sequence=current
                end
                local ok,value,problem=pcall(sample)
                if not guarded then
                    local after=checked_scene_load()
                    if not after then failure='read_failed'
                    elseif sequence~=after then failure='scene_changed' end
                end
                if not failure then
                    if not ok then failure='read_failed'
                    elseif not value then failure=problem or 'no_match' end
                end
                if failure then return nil,failure end
                return value
            end
            local initial,reason=read()
            if not initial then return nil,reason end
            return read,initial
        end
        function fdk.bind_scene_actor_pose(path,direct_slot,class_name,expected_slot_count,expected_name,...)
            path=checked_actor_slot(path,direct_slot,class_name,expected_name,4096,select('#',...))
            local binding=class_name==kyoto_actor_class and selector_page or nil
            local guarded=not binding and guarded_scene_slot_pose()
            check_slot_count(expected_slot_count,direct_slot,guarded)
            if binding then
                assert(fdk.binding_kind(binding)=='typed','Scene Actor selector pose unavailable')
            end
            if not guarded then
                assert(fdk.binding_kind('engine.current_scene')=='typed' and fdk.binding_kind('engine.scene_load')=='typed',
                       'Scene identity and load tracking required for bound poses')
            end
            local token,selector
            local function copy()
                local pose,key,problem=read_scene_slot_pose(path,direct_slot,class_name,expected_name,guarded,
                                                           expected_slot_count,binding,selector,token)
                if not pose then return nil,problem or 'no_match' end
                token,selector,expected_name=key,pose.actor_selector,pose.first_name
                pose.path=copy_scene_path(path)
                return pose
            end
            return bind_scene_copy(guarded,copy,'a bound pose reader takes no arguments')
        end
    )lua" R"lua(
        local function observe_slot_pose(path,direct_slot,class_name,expected_name,seconds,callback,on_interruption,expected_slot_count,guarded,binding,expected_selector)
            assert(type(callback)=='function' and (on_interruption==nil or type(on_interruption)=='function'),
                   'expected a Scene slot pose observer and optional interruption callback')
            if expected_slot_count~=nil then check_slot_count(expected_slot_count,direct_slot,guarded) end
            local scene=scene_identity_reader()
            local last_key,scope,gap=nil,0,nil
            local function copy()
                local before=scene()
                local pose,token,problem=read_scene_slot_pose(path,direct_slot,class_name,expected_name,guarded,expected_slot_count,binding,expected_selector)
                local after=scene()
                if not same_scene_copy(before,after) then return nil,'scene_changed' end
                if not after and (pose or expected_slot_count) then return nil,'scene_unavailable' end
                if problem then return nil,problem end
                -- A different selector breaks comparison even when every transform byte matches.
                local key=token or (pose and pose.actor_selector)
                if key~=nil and last_key~=nil and key~=last_key then scope=scope+1 end
                last_key=key
                local row={state=not after and 'absent' or pose and 'present' or 'missing',
                           scene_kind=after and after.kind,scene_value=after and after.value,scope=scope}
                if pose then pack_actor_pose(row,pose) end
                return row
            end
            local function sample(row)
                if not row then return nil end
                local result={state=row.state,scene_kind=row.scene_kind,scene_value=row.scene_value,atomic=false}
                result.pose=unpack_actor_pose(row,path,direct_slot,class_name)
                return result
            end
            local notify=on_interruption and function() on_interruption(gap) end
            local scoped=load_scoped(copy,function(why) last_key=nil;gap=why end)
            return observe_copy(scoped,{'state','scene_kind','scene_value','scope','name','position','rotation','actor_selector'},
                seconds,function(now,previous,initial) callback(sample(now),sample(previous),initial) end,
                notify,true,{'scene_kind','scene_value','scope'})
        end
        function fdk.observe_scene_actor_at_path(path,direct_slot,class_name,expected_name,seconds,callback,on_interruption,expected_slot_count,...)
            path=checked_actor_slot(path,direct_slot,class_name,expected_name,4096,select('#',...))
            return observe_slot_pose(path,direct_slot,class_name,expected_name,seconds,callback,on_interruption,expected_slot_count,guarded_scene_slot_pose())
        end
        function fdk.observe_scene_actor_pose_with_selector(path,direct_slot,expected_name,seconds,callback,on_interruption,expected_slot_count,expected_selector,...)
            path=checked_selector_slot(path,direct_slot,expected_name,expected_selector,select('#',...))
            return observe_slot_pose(path,direct_slot,kyoto_actor_class,expected_name,seconds,callback,on_interruption,
                                     expected_slot_count,false,selector_page,expected_selector)
        end
    )lua" R"lua(
        function fdk.observe_scene_actor_by_selector(path,actor_selector,seconds,callback,on_interruption,...)
            path=checked_selector_path(path,actor_selector,select('#',...))
            assert(fdk.binding_kind('engine.current_scene')=='typed' and fdk.binding_kind('engine.scene_load')=='typed',
                   'Scene identity and load tracking required for selector observation')
            assert(type(callback)=='function' and (on_interruption==nil or type(on_interruption)=='function'),
                   'expected a selector observer and optional interruption callback')
            local scene=scene_identity_reader()
            local gap
            local function read()
                local before=scene()
                local current=find_by_selector(path,actor_selector)
                local after=scene()
                if not same_scene_copy(before,after) then return nil,'scene_changed' end
                if not after or not current then return nil,'scene_unavailable' end
                local row={state=current.state,count=current.count,scene_index=current.scene_index,
                           slot_count=current.slot_count,scene_kind=after.kind,scene_value=after.value}
                if current.pose then
                    row.slot=current.pose.direct_slot
                    pack_actor_pose(row,current.pose)
                end
                return row
            end
            local function sample(row)
                if not row then return nil end
                return {state=row.state,count=row.count,scene_index=row.scene_index,slot_count=row.slot_count,
                        scene_kind=row.scene_kind,scene_value=row.scene_value,atomic=false,
                        pose=unpack_actor_pose(row,path,row.slot,kyoto_actor_class)}
            end
            -- A selector can be reused. Never compare poses across a change of locator.
            local scoped=load_scoped(read,function(why) gap=why end)
            return observe_copy(scoped,
                {'state','count','scene_index','slot_count','scene_kind','scene_value','slot','name','position','rotation','actor_selector'},
                seconds,function(now,previous,initial) callback(sample(now),sample(previous),initial) end,
                on_interruption and function() on_interruption(gap) end,true,
                {'scene_kind','scene_value','scene_index','slot_count','state','slot','name'})
        end
    )lua" R"lua(
        observe_scene_query=function(read,selected,fields,seconds,callback,on_interruption,guarded,resume_on_read_failure)
            assert(guarded or fdk.binding_kind('engine.current_scene')=='typed','Scene identity observation unavailable')
            local scene=guarded and sky_scene_identity or fdk.current_scene_snapshot
            local keys={'state','count','scene_kind','scene_value'}
            local scope_keys={'scene_kind','scene_value'}
            local last_token,scope=nil,0
            if guarded then
                keys[#keys+1]='scope'
                scope_keys[#scope_keys+1]='scope'
            end
            for _,name in ipairs(selected) do keys[#keys+1]=name end
            local function sample()
                local before=scene()
                local result,token=read(selected)
                local after=scene()
                if not same_scene_copy(before,after) or (result.state~='absent' and not after) then return nil,false end
                if token and last_token and token~=last_token then scope=scope+1 end
                last_token=token
                local row={state=result.state,count=result.count,scene_kind=after and after.kind,scene_value=after and after.value}
                if guarded then row.scope=scope end
                if result.values then
                    for _,name in ipairs(selected) do
                        local group=group_by_type[fields[name]]
                        local v=result.values[name]
                        row[name]=group and string.pack(group.format,table.unpack(v)) or v
                    end
                end
                return row
            end
            local function recoverable_sample()
                local ok,row,stable=pcall(sample)
                if not ok or stable==false then last_token=nil; return nil,false end
                return row
            end
            local function unpack_sample(row)
                if not row then return nil end
                local values
                if row.state=='unique' then
                    values={}
                    for _,name in ipairs(selected) do values[name]=row[name] end
                    values=property_snapshot('actor',values,fields).values
                end
                return {state=row.state,count=row.count,scene_kind=row.scene_kind,scene_value=row.scene_value,
                        values=values,atomic=false}
            end
            local reader=(guarded or resume_on_read_failure) and recoverable_sample or sample
            return observe_copy(load_scoped(reader),keys,seconds,function(now,previous,initial)
                callback(unpack_sample(now),unpack_sample(previous),initial)
            end,on_interruption,true,scope_keys)
        end
        local function observe_scene_copy(read,keys,seconds,callback,on_interruption)
            assert(on_interruption==nil or type(on_interruption)=='function','expected optional interruption callback')
            local reason
            local record=on_interruption and function(why) reason=why end
            local notify=on_interruption and function() on_interruption(reason) end
            return observe_copy(load_scoped(read,record),keys,seconds,callback,notify,true)
        end
        function fdk.observe_current_scene(seconds,callback,on_interruption,...)
            assert(select('#',...)==0,'unexpected current Scene observer arguments')
            local keys={'kind','value','atomic'}
            if on_interruption==nil then
                -- Preserve change-only delivery and cancellation on a failed copy.
                return observe_copy(fdk.current_scene_snapshot,keys,seconds,callback)
            end
            assert(fdk.binding_kind('engine.current_scene')=='typed' and fdk.binding_kind('engine.scene_load')=='typed',
                   'current Scene recovery requires stored fields and load history')
            return observe_scene_copy(fdk.current_scene_snapshot,keys,seconds,callback,on_interruption)
        end
        function fdk.observe_scene_actor_class(class_name, seconds, callback, include_derived, on_interruption, ...)
            assert(select('#',...)==0 and valid_actor_class(class_name) and
                   (include_derived==nil or type(include_derived)=='boolean'),
                   'expected a printable Actor class name and optional derived selection')
            assert(fdk.binding_kind('engine.scene_inventory')=='typed' and fdk.binding_kind('engine.current_scene')=='typed',
                   'Scene Actor class observation is unavailable on this attachment')
            assert(not include_derived or fdk.binding_kind('engine.scene_actor_class_ancestry')=='typed',
                   'Derived Actor class observation is unavailable on this attachment')
            local function read_class()
                local before=fdk.current_scene_snapshot()
                local inventory=fdk.scene_inventory_snapshot()
                local after=fdk.current_scene_snapshot()
                if not same_scene_copy(before,after) then return nil,false end
                if not inventory then return nil end
                local count=0
                for _,row in ipairs(inventory.classes) do
                    if row.class_name==class_name or (include_derived and declared_subclass(row.class_name,class_name)) then
                        count=count+row.count
                    end
                end
                return {class_name=class_name,count=count,scene_count=inventory.scene_count,atomic=false,
                        scene_kind=after and after.kind,scene_value=after and after.value}
            end
            return observe_scene_copy(read_class,{'class_name','count','scene_count','scene_kind','scene_value','atomic'},
                seconds,callback,on_interruption)
        end
        function fdk.observe_scene_actor_name_count(slot,name,seconds,callback,class_name,on_interruption,...)
            assert(select('#',...)==0,'observe_scene_actor_name_count accepts one stored name selection')
            name_count_selection(slot,name,class_name)
            assert(fdk.binding_kind('engine.scene_actor_name_count')=='typed' and
                   fdk.binding_kind('engine.current_scene')=='typed',
                   'Scene Actor name count observation is unavailable on this attachment')
            local function read_count()
                local before=fdk.current_scene_snapshot()
                local result=fdk.scene_actor_name_count(slot,name,class_name)
                local after=fdk.current_scene_snapshot()
                if not same_scene_copy(before,after) then return nil,false end
                if result and after then result.scene_kind,result.scene_value=after.kind,after.value end
                return result
            end
            return observe_scene_copy(read_count,{'slot','stored_name','class_name','count','scene_count',
                'scene_kind','scene_value','atomic'},seconds,callback,on_interruption)
        end
    )lua" R"lua(
        function fdk.observe_scene_actor_transform(slot,name,seconds,callback,class_name,on_interruption,...)
            assert(select('#',...)==0 and type(callback)=='function',
                   'expected one stored Actor name selection and a transform callback')
            name_count_selection(slot,name,class_name)
            assert(fdk.binding_kind('engine.scene_actor_details')=='typed' and
                   fdk.binding_kind('engine.current_scene')=='typed',
                   'Scene Actor transform observation is unavailable on this attachment')
            local function read_transform()
                local before=fdk.current_scene_snapshot()
                local result=read_named_transform(slot,name,class_name)
                local after=fdk.current_scene_snapshot()
                if not same_scene_copy(before,after) then return nil,false end
                if result and after then result.scene_kind,result.scene_value=after.kind,after.value end
                return result
            end
            return observe_scene_copy(read_transform,{'slot','stored_name','class_name','state','count','actor_class','pose',
                'scene_count','scene_kind','scene_value','atomic'},seconds,function(current,previous,initial)
                callback(unpack_transform(current),unpack_transform(previous),initial)
            end,on_interruption)
        end
        local function bracket_character(reader,option,check_scene_load)
            local sequence=check_scene_load and scene_load_sequence()
            local before=fdk.current_scene_snapshot()
            local result=reader(option)
            local after=fdk.current_scene_snapshot()
            if not same_scene_copy(before,after) or
               (check_scene_load and scene_load_sequence()~=sequence) then return nil,false end
            if result and after then
                result.scene_kind,result.scene_value=after.kind,after.value
                result.scene_load_sequence=sequence or nil
            end
            return result
        end
        local function player_location_adapter()
            local selected=fdk.binding_kind('engine.controlled_character')=='typed'
            assert((selected and fdk.binding_kind('engine.current_scene')=='typed') or
                   (not selected and fdk.binding_kind('engine.get')=='typed' and
                    fdk.binding_kind('engine.property_schema')=='typed'),'player location unavailable')
            return selected
        end
        -- Hold the guarded Sky reference, never a raw receiver. Check both
        -- its generation and its selection on either side of each copy.
        local function bind_guarded_player(copy,error_message)
            assert(fdk.binding_kind('engine.list')=='typed' and fdk.binding_kind('engine.actor_reference_status')=='typed',
                   'guarded player binding unavailable')
            local player
            local function problem()
                if player:reference_status()~='current' then return 'reference_changed' end
                if not player:is_current_player() then return 'selection_changed' end
            end
            return bind_scene_copy(true,function(scene)
                if not player then
                    player=fdk.current_player_actor()
                    if not player then return nil,'player_unavailable' end
                end
                local failure=problem()
                if failure then return nil,failure end
                local value,reason=copy(player,scene)
                failure=problem()
                if failure then return nil,failure end
                return value,reason
            end,error_message)
        end
        function fdk.bind_player_inventory(ids,...)
            assert(select('#',...)==0,'bind_player_inventory expects one array of item IDs')
            assert(fdk.binding_kind('engine.inventory_records')=='typed' and fdk.binding_kind('engine.get')=='typed'
                   and fdk.binding_kind('engine.property_schema')=='typed' and fdk.binding_kind('engine.current_scene')~='typed',
                   'player inventory binding unavailable')
            local selected=inventory_selection(ids)
            local baseline
            return bind_guarded_player(function(_,scene)
                local current=read_inventory_records(selected)
                if not current then return nil,'inventory_unavailable' end
                -- Keep the first decoded rows private, including on the first call.
                if not baseline then baseline=current.items end
                local items={}
                for _,id in ipairs(selected) do
                    local first,now=baseline[id],current.items[id]
                    items[id]={initial_count=first.count,count=now.count,count_delta=now.count-first.count,
                               initial_acquisition_mark=first.acquisition_mark,acquisition_mark=now.acquisition_mark}
                end
                return {map_id=scene.value,items=items,atomic=false}
            end,'a bound inventory reader takes no arguments')
        end
    )lua" R"lua(
        function fdk.bind_player_location(...)
            assert(select('#',...)==0,'bind_player_location takes no arguments')
            local message='a bound player location reader takes no arguments'
            local function location(scene,position)
                assert(type(position)=='table' and #position==3 and finite_coordinate(position[1]) and
                       finite_coordinate(position[2]) and finite_coordinate(position[3]),'invalid player location')
                return {scene_kind=scene.kind,scene_value=scene.value,position=position,atomic=false}
            end
            if not player_location_adapter() then
                return bind_guarded_player(function(player,scene)
                    return location(scene,player:copy_properties({'position'}).values.position)
                end,message)
            end
            assert(fdk.binding_kind('engine.controlled_character_location')=='typed' and
                   fdk.binding_kind('engine.scene_load')=='typed','controlled player location binding unavailable')
            local locator,count
            return bind_scene_copy(false,function(scene)
                local current,slots,xyz=read_controlled_slot(true)
                if not current then return nil,'player_unavailable' end
                if locator then
                    if current.direct_slot~=locator.direct_slot or current.class_name~=locator.class_name or
                       current.first_name~=locator.first_name or encode_scene_path(current.path)~=encode_scene_path(locator.path) then
                        return nil,'selection_changed'
                    end
                    if slots~=count then return nil,'slot_count_changed' end
                else
                    locator,count=current,slots
                end
                return location(scene,xyz)
            end,message)
        end
    )lua" R"lua(
        local function read_player_location(selected,tracked)
            local sequence
            if tracked then sequence=assert(checked_scene_load(),'Scene load read failed') end
            local before=fdk.scene_identity()
            local position
            if before then
                if selected then
                    local actor=fdk.controlled_character_snapshot()
                    position=actor and actor.translation
                else
                    local player=fdk.copy_object_properties('player',{'position'})
                    position=player and player.values.position
                end
            end
            local after=fdk.scene_identity()
            if tracked and sequence~=assert(checked_scene_load(),'Scene load read failed') then return nil,false end
            if not same_scene_copy(before,after) then return nil,false end
            if not position then return nil,true,sequence end
            return {scene_kind=after.kind,scene_value=after.value,position=position,atomic=false},true,sequence
        end
        function fdk.player_location_snapshot(...)
            assert(select('#',...)==0,'player_location_snapshot takes no arguments')
            local location,stable=read_player_location(player_location_adapter(),fdk.binding_kind('engine.scene_load')=='typed')
            assert(stable~=false,'Scene changed during player location copy')
            return location
        end
        function fdk.observe_player_region(center,radius,seconds,callback,on_failure,...)
            assert(select('#',...)==0 and type(center)=='table' and type(callback)=='function',
                   'expected a player location, radius, interval and region callback')
            local kind,scene,point=center.scene_kind,center.scene_value,center.position
            assert((kind=='map_id' or kind=='name' or kind=='path') and type(scene)=='string' and
                   #scene>0 and #scene<=(kind=='path' and 255 or 31) and not scene:find('[^ -~]'),
                   'invalid region Scene')
            assert(type(point)=='table' and #point==3 and finite_coordinate(point[1]) and
                   finite_coordinate(point[2]) and finite_coordinate(point[3]),'invalid region coordinates')
            assert(finite_coordinate(radius) and radius>=0,'invalid region radius')
            local selected=player_location_adapter()
            local x,y,z=point[1]+0.0,point[2]+0.0,point[3]+0.0
            local squared=(radius+0.0)*radius
            local tracked=fdk.binding_kind('engine.scene_load')=='typed'
            local previous
            local function classify(sample)
                if not sample then return 'unavailable' end
                if sample.scene_kind~=kind or sample.scene_value~=scene then return 'other_scene' end
                local p=sample.position
                local dx,dy,dz=p[1]-x,p[2]-y,p[3]-z
                return dx*dx+dy*dy+dz*dz<=squared and 'inside' or 'outside'
            end
            local function read()
                local sample,stable,sequence=read_player_location(selected,tracked)
                if not stable then return {state='transition'} end
                local reset=previous and previous~=sequence
                previous=sequence
                return {state=classify(sample)},reset and new_baseline or nil
            end
            return observe_guarded(read,{'state'},seconds,function(now,old,initial)
                callback(now.state,old and old.state,initial)
            end,on_failure)
        end
        local function character_sample(reader,option,check_scene_load)
            local ok,result,stable=pcall(bracket_character,reader,option,check_scene_load)
            if not ok then return nil,false end
            return result,stable
        end
        function fdk.observe_controlled_character(seconds,callback,...)
            assert(select('#',...)==0 and type(callback)=='function','expected a controlled character pose callback')
            assert(fdk.binding_kind('engine.controlled_character')=='typed' and fdk.binding_kind('engine.current_scene')=='typed',
                   'controlled character pose observation is unavailable on this attachment')
            return observe_copy(function() return character_sample(read_character_pose) end,
                {'stored_name','stored_name_hash','scene_count','pose','scene_kind','scene_value','atomic'},seconds,
                function(current,previous,initial)
                    callback(unpack_transform(current),unpack_transform(previous),initial)
                end)
        end
        local function observe_health(binding,requested_id,seconds,callback,include_maximum,on_interruption,...)
            assert(select('#',...)==0 and (include_maximum==nil or type(include_maximum)=='boolean') and
                   (on_interruption==nil or type(on_interruption)=='function') and
                   type(callback)=='function','expected a health observer callback and optional maximum selection')
            assert(fdk.binding_kind(binding)=='typed' and
                   fdk.binding_kind('engine.current_scene')=='typed',
                   'controlled character health observation is unavailable on this attachment')
            local function read_health(option) return read_health_words(option,binding,requested_id) end
            local integer_health=binding=='engine.controlled_character_health_i32'
            local check_scene_load=requested_id~=nil and fdk.binding_kind('engine.scene_load')=='typed'
            local scope_keys=(integer_health or check_scene_load) and {'scene_kind','scene_value','scene_load_sequence'}
            return observe_copy(function() return character_sample(read_health,include_maximum,check_scene_load) end,
                {'stored_name','stored_name_hash','scene_count','current_word','maximum_word','integer_health',
                 'character_id','party_row','controlled','scene_kind','scene_value','scene_load_sequence','atomic'},seconds,function(current,previous,initial)
                callback(unpack_health(current),unpack_health(previous),initial)
            end,on_interruption,requested_id~=nil or integer_health,scope_keys)
        end
        function fdk.observe_controlled_character_health(...)
            return observe_health(controlled_health_binding(),nil,...)
        end
        function fdk.observe_controlled_party_member(...)
            return observe_health('engine.controlled_party_member',nil,...)
        end
        function fdk.observe_party_member(id,...)
            assert(math.type(id)=='integer' and (id==1 or id==2),'expected party ID 1 or 2')
            return observe_health('engine.party_member',id,...)
        end
        observe_properties = function(receiver, schema, names, seconds, callback, ...)
            assert(select('#', ...) == 0 and type(callback) == 'function', 'expected a property observer callback')
            local is_actor = schema == 'actor' and receiver ~= schema
            local selected, fields = property_selection(schema, names, is_actor and receiver)
            local function read()
                local values = read_property_values(receiver, selected, fields)
                assert(not is_actor or values ~= nil, 'observed Scene Actor is unavailable')
                return values
            end
            return observe_copy(read, selected,
                seconds, function(current, previous, initial)
                    callback(property_snapshot(schema, current, fields), property_snapshot(schema, previous, fields), initial)
                end)
        end
        function fdk.observe_object_properties(root, names, seconds, callback, ...)
            return observe_properties(root, root, names, seconds, callback, ...)
        end
        function fdk.observe_application_viewport(seconds,callback)
            return observe_copy(fdk.application_viewport_snapshot,{'x','y','width','height'},seconds,callback)
        end
        fdk.on('update', function(dt)
            local snapshot = {}
            for token in pairs(timers) do snapshot[#snapshot + 1] = token end
            table.sort(snapshot)
            for _, token in ipairs(snapshot) do
                local timer = timers[token]
                if timer then
                    timer.remaining = timer.remaining - dt
                    if timer.remaining <= 0 then
                        if timer.interval then
                            -- Coalesce missed periods to one callback; keep the next phase.
                            timer.remaining = timer.interval - ((-timer.remaining) % timer.interval)
                        else
                            fdk.cancel_timer(token)
                        end
                        local ok, failure = xpcall(timer.callback, debug.traceback, table.unpack(timer.args, 1, timer.args.n))
                        if not ok then
                            fdk.cancel_timer(token)
                            fdk.log('timer callback failed: ' .. tostring(failure))
                        end
                    end
                end
            end
        end)
        local function enumerate(binding, ...)
            local result, offset, args = {}, 0, table.pack(...)
            repeat
                local page
                if binding == 'engine.script_names' then
                    page = table.pack(fdk.invoke(binding, offset, 32, args[1]))
                else
                    page = table.pack(fdk.invoke(binding, args[1], offset, 32))
                end
                for i = 2, page.n do result[#result + 1] = page[i] end
                assert(page[1] == -1 or page[1] > offset, 'invalid script enumeration cursor')
                offset = page[1]
            until offset == -1
            return result
        end
    )lua" R"lua(
        local function read_registrations(name,with_rows)
            local result=table.pack(fdk.invoke('engine.script_registrations',name))
            assert(result.n==1,'invalid script registration response')
            local raw=result[1]
            if raw==nil then return nil end
            assert(type(raw)=='string' and #raw<=4096*16 and #raw%16==0,'invalid script registration rows')
            local last,rows=-1,with_rows and {} or nil
            for offset=1,#raw,16 do
                local index,owner,group,references=string.unpack('<I4I4I4I4',raw,offset)
                assert(index>last and index<4096 and references>0 and references<=0x7fffffff,'invalid script registration entry')
                if rows then rows[#rows+1]={index=index,owner=owner,group=group,references=references} end
                last=index
            end
            return raw,rows
        end
        local function registration_groups(raw)
            local groups,order={},{}
            for offset=1,#raw,16 do
                local index,owner,group,refs=string.unpack('<I4I4I4I4',raw,offset)
                local key=raw:sub(offset+4,offset+11)
                if not groups[key] then
                    groups[key]={owner=owner,group=group,entries={}}
                    order[#order+1]=key
                end
                local entries=groups[key].entries
                entries[#entries+1]={index=index,references=refs}
            end
            return groups,order
        end
        local function same_registration_rows(a,b)
            if #a~=#b then return false end
            for i,row in ipairs(a) do
                if row.index~=b[i].index or row.references~=b[i].references then return false end
            end
            return true
        end
        local function observe_registrations(name,seconds,callback,interrupted)
            assert(fdk.binding_kind('engine.script_registrations')=='typed','script registrations unavailable')
            assert(type(callback)=='function' and (interrupted==nil or type(interrupted)=='function'),
                   'expected registration observer callbacks')
            local function read()
                local ok,raw=pcall(read_registrations,name,false)
                if not ok or raw==nil then return nil,false end
                return {raw=raw}
            end
            return observe_copy(read,{'raw'},seconds,function(now,previous,initial)
                local new,order=registration_groups(now.raw)
                local old,old_order=registration_groups(previous and previous.raw or '')
                local added,removed,changed={},{},{}
                for _,key in ipairs(order) do
                    if not old[key] then added[#added+1]=new[key]
                    elseif not same_registration_rows(old[key].entries,new[key].entries) then
                        changed[#changed+1]={before=old[key],after=new[key]}
                    end
                end
                for _,key in ipairs(old_order) do
                    if not new[key] then removed[#removed+1]=old[key] end
                end
                callback({name=name,initial=initial,count=#now.raw//16,added=added,removed=removed,changed=changed})
            end,interrupted,true)
        end
    )lua" R"lua(
        local function script_word(value)
            return math.type(value)=='integer' and value>=0 and value<=0xffffffff
        end
        local function copy_registered(binding,name,owner,group,selector,by_index)
            local row=table.pack(fdk.invoke(binding,name,owner,group,selector))
            if row.n==1 and row[1]==nil then return nil end
            local slot,index,metadata,raw,value=table.unpack(row,1,5)
            assert(row.n==(by_index and 6 or 5) and math.type(slot)=='integer' and slot>=0 and slot<4096 and
                   math.type(index)=='integer' and index>=0 and index<4096 and
                   script_word(metadata) and script_word(raw),'invalid registered variable')
            local variable = by_index and row[6] or selector
            assert(type(variable)=='string' and #variable>0 and (not by_index or index==selector),'invalid registered declaration')
            return {name=variable,index=index,raw_metadata=metadata,raw_value=raw,value=value,
                    registration_index=slot,owner=owner,group=group,atomic=false}
        end
        local function unpack_parameters(index,fn,inputs,defaults)
            assert(type(fn)=='string' and type(inputs)=='string' and type(defaults)=='string'
                and #inputs<=1020 and #inputs%4==0 and #defaults%4==0 and #defaults<=#inputs,
                'invalid script parameter data')
            local required = (#inputs-#defaults)//4
            local params = {}
            for i=0,#inputs//4-1 do
                local raw = string.unpack('<I4',inputs,1+4*i)
                local row = {index=i,raw_metadata=raw,by_reference=(raw & 4)~=0}
                if i>=required then row.raw_default=string.unpack('<I4',defaults,1+4*(i-required)) end
                params[i+1]=row
            end
            return {name=fn,index=index,required_count=required,parameters=params}
        end
        local function check_function_page(offset,limit,maximum)
            assert(math.type(offset)=='integer' and offset>=0 and offset<=maximum and
                   math.type(limit)=='integer' and limit>=1 and limit<=16,'expected function offset and page size 1..16')
        end
        local function unpack_function_page(raw,start,offset,limit,maximum)
            local total=raw[start]
            assert(math.type(total)=='integer' and total>=0 and total<=maximum,'invalid function catalog size')
            local count=math.min(limit,math.max(0,total-offset))
            assert(raw.n==start+3*count,'incomplete function catalog page')
            local rows={}
            for i=0,count-1 do
                local at=start+1+3*i
                local fn,inputs,defaults=raw[at],raw[at+1],raw[at+2]
                assert(type(fn)=='string' and #fn<=255 and not fn:find('%z') and
                       math.type(inputs)=='integer' and inputs>=0 and inputs<=255 and
                       math.type(defaults)=='integer' and defaults>=0 and defaults<=inputs,'invalid function declaration')
                rows[i+1]={index=offset+i,name=fn,input_count=inputs,required_count=inputs-defaults}
            end
            return {total=total,entries=rows,next_index=offset+count<total and offset+count or nil}
        end
        local function unpack_registered_variable_page(raw,owner,group,offset,limit)
            if raw.n==1 and raw[1]==nil then return nil end
            local slot,total=raw[1],raw[2]
            assert(math.type(slot)=='integer' and slot>=0 and slot<4096 and
                   math.type(total)=='integer' and total>=0 and total<=4096,'invalid registered variable page')
            local count=math.min(limit,math.max(0,total-offset))
            assert(raw.n==2+4*count,'incomplete registered variable page')
            local rows={}
            for i=0,count-1 do
                local at=3+4*i
                local name,metadata,word,value=table.unpack(raw,at,at+3)
                assert(type(name)=='string' and #name>0 and #name<=255 and not name:find('%z') and
                       script_word(metadata) and script_word(word),'invalid registered variable declaration')
                rows[i+1]={index=offset+i,name=name,raw_metadata=metadata,raw_value=word,value=value}
            end
            return {owner=owner,group=group,registration_index=slot,total=total,entries=rows,
                    next_index=offset+count<total and offset+count or nil,atomic=false}
        end
        function fdk.compiled_functions(bytes,offset,limit,...)
            assert(type(bytes)=='string' and select('#',...)==0,'expected compiled bytes, offset and page size')
            check_function_page(offset,limit,256)
            local raw=table.pack(fdk.invoke('script.compiled_declarations',bytes,offset,limit))
            return unpack_function_page(raw,1,offset,limit,256)
        end
        function fdk.compiled_parameters_at(bytes,index,...)
            assert(type(bytes)=='string' and math.type(index)=='integer' and index>=0 and index<=256 and
                   select('#',...)==0,'expected compiled bytes and zero-based function index')
            local raw=table.pack(fdk.invoke('script.compiled_declarations',bytes,index))
            if raw.n==1 and raw[1]==nil then return nil end
            assert(raw.n==3,'invalid compiled parameter response')
            return unpack_parameters(index,table.unpack(raw,1,3))
        end
    )lua" R"lua(
        function fdk.script(name)
            assert(type(name) == 'string', 'script name must be a string')
            return setmetatable({}, {
                __index = {
                    info = function()
                        local size, count, inputs, outputs = fdk.invoke('engine.script_info', name)
                        if size == nil then return nil end
                        return {name=name, size_bytes=size, function_count=count, input_variables=inputs, output_variables=outputs}
                    end,
                    functions = function() return enumerate('engine.script_functions', name) end,
                    registrations = function(_, ...)
                        assert(select('#',...)==0,'registrations takes no arguments')
                        local raw,rows=read_registrations(name,true)
                        if raw==nil then return nil end
                        return {name=name,entries=rows,atomic=false}
                    end,
                    observe_registrations = function(_,seconds,callback,interrupted,...)
                        assert(select('#',...)==0,'unexpected registration observer arguments')
                        return observe_registrations(name,seconds,callback,interrupted)
                    end,
                    parameters_at = function(_, index)
                        local fn, inputs, defaults = fdk.invoke('engine.script_parameters_at', name, index)
                        if fn == nil then return nil end
                        return unpack_parameters(index,fn,inputs,defaults)
                    end,
                    registered_functions = function(_,owner,group,offset,limit,...)
                        assert(select('#',...)==0,'expected owner, group, function offset and page size')
                        check_function_page(offset,limit,65536)
                        local raw=table.pack(fdk.invoke('engine.script_registered_functions',name,owner,group,offset,limit))
                        if raw.n==1 and raw[1]==nil then return nil end
                        local slot=raw[1]
                        assert(math.type(slot)=='integer' and slot>=0 and slot<4096,'invalid script registration index')
                        local page=unpack_function_page(raw,2,offset,limit,65536)
                        page.owner,page.group,page.registration_index,page.atomic=owner,group,slot,false
                        return page
                    end,
                    registered_parameters_at = function(_,owner,group,index,...)
                        assert(select('#',...)==0,'expected owner, group and function index')
                        local values=table.pack(fdk.invoke('engine.script_registered_parameters_at',name,owner,group,index))
                        if values.n==1 and values[1]==nil then return nil end
                        local slot,fn,inputs,defaults=table.unpack(values)
                        assert(values.n==4 and math.type(slot)=='integer' and slot>=0 and slot<4096,
                               'invalid script registration index')
                        local signature=unpack_parameters(index,fn,inputs,defaults)
                        signature.registration_index,signature.owner,signature.group=slot,owner,group
                        signature.atomic=false
                        return signature
                    end,
                    registered_variable = function(_,owner,group,variable,...)
                        assert(select('#',...)==0,'registered_variable expects owner, group and variable name')
                        return copy_registered('engine.script_registered_variable',name,owner,group,variable,false)
                    end,
                    registered_variable_at = function(_,owner,group,index,...)
                        assert(select('#',...)==0,'registered_variable_at expects owner, group and declaration index')
                        return copy_registered('engine.script_registered_variable_at',name,owner,group,index,true)
                    end,
                    registered_variables = function(_,owner,group,offset,limit,...)
                        assert(select('#',...)==0 and math.type(offset)=='integer' and offset>=0 and offset<=4096 and
                               math.type(limit)=='integer' and limit>=1 and limit<=8,'expected variable offset and page size 1..8')
                        local raw=table.pack(fdk.invoke('engine.script_registered_variables',name,owner,group,offset,limit))
                        return unpack_registered_variable_page(raw,owner,group,offset,limit)
                    end,
                    observe_registered_variable = function(_,owner,group,variable,seconds,callback,on_interruption,...)
                        local function key(n) return math.type(n)=='integer' and n>=0 and n<=0xffffffff end
                        assert(select('#',...)==0 and key(owner) and key(group) and #name>0 and #name<=31 and
                               not name:find('%z') and type(variable)=='string' and #variable>0 and #variable<=255 and
                               not variable:find('%z') and (on_interruption==nil or type(on_interruption)=='function'),
                               'expected a registration, declared variable and optional interruption callback')
                        local binding='engine.script_registered_variable'
                        assert(fdk.binding_kind(binding)=='typed','registered variable observation unavailable')
                        local function sample()
                            local ok,result=pcall(copy_registered,binding,name,owner,group,variable,false)
                            if not ok then return nil,false end
                            return result
                        end
                        return observe_copy(sample,{'registration_index','owner','group','name','index','raw_metadata',
                            'raw_value','value','atomic'},seconds,callback,on_interruption or function() end)
                    end,
                    variables = function() return enumerate('engine.script_variables', name) end,
                    set_variable = function(_, variable, value) return fdk.invoke('engine.script_variable_set', name, variable, value) end,
                    variable_info = function(_, variable)
                        local index, metadata, raw, value = fdk.invoke('engine.script_variable_info', name, variable)
                        if index == nil then return nil end
                        return {name=variable, index=index, raw_metadata=metadata, raw_value=raw, value=value}
                    end,
                    call_constant = function(_, fn) return fdk.invoke('engine.script_constant', name, fn) end,
                    call_pure = function(_, fn, ...) return fdk.invoke('engine.script_pure', name, fn, ...) end,
                    call_pure_async = function(_, fn, quantum, ...) return fdk.invoke('engine.script_pure_async', quantum, name, fn, ...) end,
                    call_registered_pure_async = function(_, owner, group, fn, quantum, ...)
                        return fdk.invoke('engine.script_registered_pure_async', quantum, name, owner, group, fn, ...)
                    end,
                    preview_registered_pure = function(_, owner, group, fn, ...)
                        return fdk.invoke('engine.script_preview_registered_pure', name, owner, group, fn, ...)
                    end,
                    preview_pure = function(_, fn, ...) return fdk.invoke('engine.script_pure_preview', name, fn, ...) end,
                    function_at = function(_, index)
                        local fn, index, inputs, outputs, flags0, flags1, checksum, code = fdk.invoke('engine.script_function_at', name, index)
                        if fn == nil then return nil end
                        return {name=fn, index=index, input_count=inputs, default_count=outputs, flags0=flags0,
                            flags1=flags1, checksum=checksum, code_offset=code}
                    end,
                    function_info = function(_, fn)
                        local index, inputs, outputs, flags0, flags1, checksum, code = fdk.invoke('engine.script_function_info', name, fn)
                        if index == nil then return nil end
                        return {name=fn, index=index, input_count=inputs, default_count=outputs, flags0=flags0,
                            flags1=flags1, checksum=checksum, code_offset=code}
                    end
                },
                __newindex = function() error('script references are read-only') end,
                __metatable = 'FDK script reference',
                __tostring = function() return 'FDK script: ' .. name end
            })
        end
        function fdk.script_wait(seconds, quantum) return fdk.invoke('engine.vm_wait', seconds, quantum == nil and 16 or quantum) end
        local function check_script_job_id(id)
            assert(math.type(id)=='integer' and id>0, 'expected a positive script job ID')
        end
        function fdk.script_job_result(id, ...)
            check_script_job_id(id)
            assert(select('#',...)==0, 'script_job_result takes one job ID')
            local record = table.pack(fdk.invoke('engine.vm_job_result', id))
            if record.n==1 and record[1]==nil then return nil end
            local status, value, slices, failure = table.unpack(record,1,4)
            local known = status=='queued' or status=='running' or status=='complete' or status=='cancelled' or status=='failed'
            assert(record.n==4 and known and math.type(slices)=='integer' and slices>=0 and slices<=2048 and
                   (status~='queued' or slices==0) and (status=='queued' or status=='cancelled' or slices>0) and
                   type(failure)=='string' and (status=='failed' or failure=='') and
                   (value==nil or (status=='complete' and (type(value)=='number' or type(value)=='string'))),
                   'invalid copied script job result')
            return {id=id,status=status,result=value,slices=slices,failure=failure}
        end
        function fdk.script_job_ids(...)
            assert(select('#',...)==0,'script_job_ids takes no arguments')
            local values=table.pack(fdk.invoke('engine.vm_job_ids'))
            assert(values.n<=24,'too many copied script job IDs')
            local ids,last={},0
            for i=1,values.n do
                local id=values[i]
                assert(math.type(id)=='integer' and id>last,'invalid copied script job ID order')
                ids[i],last=id,id
            end
            return ids
        end
        function fdk.cancel_script_job(id, ...)
            check_script_job_id(id)
            assert(select('#',...)==0, 'cancel_script_job takes one job ID')
            local result = table.pack(fdk.invoke('engine.vm_job_cancel', id))
            assert(result.n==1 and type(result[1])=='boolean', 'invalid script job cancellation result')
            return result[1]
        end
        function fdk.discard_script_job_result(id, ...)
            check_script_job_id(id)
            assert(select('#',...)==0, 'discard_script_job_result takes one job ID')
            local result = table.pack(fdk.invoke('engine.vm_job_discard',id))
            assert(result.n==1 and type(result[1])=='boolean', 'invalid script job result discard')
            return result[1]
        end
        function fdk.on_script_job_finished(callback,...)
            assert(select('#',...)==0 and type(callback)=='function','expected a script job callback')
            assert(fdk.binding_kind('engine.vm_job_result')=='typed','script job results unavailable')
            return fdk.on('script.job.finished',function(id,status,value,slices,failure)
                callback({id=id,status=status,result=value,slices=slices,failure=failure})
            end)
        end
        function fdk.on_script_job_complete(id, seconds, callback, ...)
            check_script_job_id(id)
            assert(select('#',...)==0 and type(callback)=='function', 'expected a script job completion callback')
            assert(type(seconds)=='number' and seconds>=0.01 and seconds<=60, 'script job polling interval must be 0.01..60 seconds')
            assert(fdk.binding_kind('engine.vm_job_result')=='typed', 'script job results are unavailable on this attachment')
            local token
            token = fdk.every(seconds,function()
                local result = fdk.script_job_result(id)
                if result==nil or (result.status~='queued' and result.status~='running') then
                    fdk.cancel_timer(token)
                    callback(result)
                end
            end)
            return token
        end
        function fdk.call_compiled_async(bytes, fn, quantum, ...) return fdk.invoke('engine.script_compiled_async', bytes, fn, quantum == nil and 16 or quantum, ...) end
        function fdk.preview_compiled_job(bytes, fn, ...)
            local values=table.pack(fdk.invoke('engine.script_compiled_job_preview',bytes,fn,...))
            local result,mode=values[1],values[2]
            assert(values.n==2 and (result==nil or type(result)=='number' or type(result)=='string') and
                (mode=='pure' or mode=='private-wait' or mode=='private-timer-read'),'invalid compiled job preview')
            return {result=result,mode=mode}
        end
        function fdk.call_compiled(bytes, fn, ...) return fdk.invoke('engine.script_compiled', bytes, fn, ...) end
        function fdk.preview_compiled(bytes, fn, ...) return fdk.invoke('engine.script_compiled_preview', bytes, fn, ...) end
        function fdk.find_scripts(name_filter)
            local result = {}
            for _, name in ipairs(enumerate('engine.script_names', name_filter or '')) do
                result[#result + 1] = fdk.script(name)
            end
            return result
        end
        for _, root in ipairs({'application', 'framework', 'fieldmap', 'scene', 'player_controller', 'player', 'script_manager', 'player_model'}) do
            fdk.engine[root] = fdk.object(root)
        end
    )lua";
    if (luaL_loadbufferx(L, object_api, sizeof(object_api) - 1, "@FDKss/object-api", "t") != LUA_OK ||
        !protected_call(*mod, 0)) throw std::runtime_error("could not initialize object API");
    if (luaL_loadbufferx(L, actor_notifications::lua, sizeof(actor_notifications::lua)-1,
        "@FDKss/actor-notifications", "t") != LUA_OK || !protected_call(*mod, 0))
        throw std::runtime_error("could not initialize actor notifications");
    if (luaL_loadbufferx(L, combat_observation::lua, sizeof(combat_observation::lua)-1,
        "@FDKss/combat-observation", "t") != LUA_OK || !protected_call(*mod, 0))
        throw std::runtime_error("could not initialize combat observation API");
    lua_getglobal(L, "package");
    const std::string scripts = (directory / "Scripts").generic_string();
    const std::string search = scripts + "/?.lua;" + scripts + "/?/init.lua";
    lua_pushstring(L, search.c_str()); lua_setfield(L, -2, "path");
    // Binary Lua extensions must be exposed through the adapter's native registry.
    lua_pushliteral(L, ""); lua_setfield(L, -2, "cpath");
    lua_pop(L, 1);
    const auto entry = directory / "Scripts" / "main.lua";
    if (!fs::exists(fs::symlink_status(entry))) {
        if (mod->plugin) {
            runtime.log(mod->name.c_str(), "loaded native-only mod");
            return mod;
        }
        if (fs::is_directory(directory / "Assets")) {
            runtime.log(mod->name.c_str(), "loaded content-only mod; content requires a supporting adapter");
            return mod;
        }
        runtime.log(mod->name.c_str(), "could not open Scripts/main.lua");
        return nullptr;
    }
    if (!fs::is_regular_file(entry)) throw std::runtime_error("Scripts/main.lua must be a regular file");
    // A locked byte can look like EOF even when badbit is clear. Read the
    // full length from the same open file before executing any Lua prefix.
    std::ifstream file(entry, std::ios::binary | std::ios::ate);
    if (!file) throw std::runtime_error("could not open Scripts/main.lua");
    std::streamoff remaining = file.tellg();
    if (remaining < 0 || !file.seekg(0, std::ios::beg))
        throw std::runtime_error("could not determine Scripts/main.lua length");
    std::string source;
    std::array<char, 8192> buffer;
    while (remaining > 0) {
        const auto size = static_cast<std::streamsize>(std::min<std::streamoff>(remaining, buffer.size()));
        if (!file.read(buffer.data(), size)) throw std::runtime_error("could not read complete Scripts/main.lua");
        source.append(buffer.data(), static_cast<std::size_t>(size));
        remaining -= size;
    }
    if (file.peek() != std::char_traits<char>::eof() || file.bad())
        throw std::runtime_error("Scripts/main.lua changed while reading");
    const auto entry_utf8 = entry.u8string();
    const std::string chunk_name = "@" + std::string(reinterpret_cast<const char *>(entry_utf8.data()), entry_utf8.size());
    if (luaL_loadbufferx(L, source.data(), source.size(), chunk_name.c_str(), "t") != LUA_OK) {
        runtime.log(mod->name.c_str(), lua_tostring(L, -1));
        return nullptr;
    }
    if (!protected_call(*mod, 0)) return nullptr;
    if (!dispatch(*mod, "start")) {
        dispatch(*mod, "stop");
        return nullptr;
    }
    runtime.log(mod->name.c_str(), "loaded");
    return mod;
}
std::string folder_name(const fs::path &directory) {
    // Invalid names still need a diagnostic on Windows code pages that
    // cannot represent them. The loader accepts only ASCII identifiers.
    const auto bytes = directory.filename().u8string();
    return {reinterpret_cast<const char *>(bytes.data()), bytes.size()};
}
bool valid_name(const char *name) {
    return name && mod_requirements::identifier(name);
}
template<class Operation>
fdkss_status guarded(fdkss_runtime *runtime, Operation operation) noexcept {
    if (!runtime) return FDKSS_INVALID_ARGUMENT;
    if (runtime->owner != std::this_thread::get_id()) return FDKSS_WRONG_THREAD;
    if (runtime->busy) return FDKSS_REENTRANT;
    runtime->busy = true;
    struct Reset { bool &busy; ~Reset() { busy = false; } } reset{runtime->busy};
    try {
        runtime->error.clear();
        return operation();
    } catch (const std::exception &e) {
        try { runtime->error = e.what(); } catch (...) {}
    } catch (...) {
        try { runtime->error = "unknown runtime error"; } catch (...) {}
    }
    return FDKSS_ERROR;
}
void require_started(fdkss_runtime *r) {
    if (!r->started) throw std::runtime_error("runtime has not started");
}
struct ModChange {
    fdkss_runtime &runtime;
    explicit ModChange(fdkss_runtime &r) : runtime(r) { runtime.changing_mods = true; }
    ~ModChange() { runtime.changing_mods = false; }
};
std::string conflicting_name(const fdkss_runtime &runtime, const std::string &name) {
    // An exact in-place replacement cannot create an extra slot. Another
    // case-sensitive sibling may have disappeared since its own startup.
    for (const auto &mod : runtime.mods)
        if (mod->name == name) return {};
    const auto key = mod_directories::folded(name);
    for (const auto &mod : runtime.mods) {
        if (key != mod_directories::folded(mod->name)) continue;
        const auto other = runtime.root / mod->name;
        if (!fs::is_directory(other) || fs::equivalent(runtime.root / name, other)) return mod->name;
    }
    return {};
}
// Mod identifiers are ASCII and case sensitive, even when filesystem lookup is not.
// Enumerate the actual spelling before running *any* candidate code.
fs::path reload_directory(const fdkss_runtime &runtime, const std::string &name) {
    const auto directory = runtime.root / name;
    if (!fs::is_regular_file(directory / "enabled.txt"))
        throw std::runtime_error("mod is not enabled");
    const auto enabled = mod_directories::enabled(runtime.root, directory);
    if (std::find(enabled.begin(), enabled.end(), directory) == enabled.end())
        throw std::runtime_error("use the exact mod folder spelling for reload");
    const auto conflict = conflicting_name(runtime, name);
    if (!conflict.empty())
        throw std::runtime_error("unload " + conflict + " before reloading a case-only rename");
    return directory;
}
using mod_requirements::Rules;
using mod_requirements::Rule;

Rules discover(fdkss_runtime &runtime, const std::vector<fs::path> &folders) {
    Rules rules;
    for (const auto &folder : folders) {
        const auto name = folder_name(folder);
        if (!valid_name(name.c_str())) {
            runtime.log(name.c_str(), "skipped: use letters, digits, underscores or hyphens in mod names");
            continue;
        }
        rules.emplace(name, mod_requirements::read(folder));
    }
    return rules;
}
Rules committed_rules(const fdkss_runtime &runtime) {
    Rules rules;
    for (const auto &mod : runtime.mods)
        rules.emplace(mod->name, Rule{mod->providers, {}});
    return rules;
}
void retire(fdkss_runtime &runtime, std::size_t slot) {
    auto &mods = runtime.mods;
    dispatch(*mods[slot], "stop");
    // Lua finalizers and native stop must run with an intact list of
    // remaining providers, never while vector::erase is moving their slots.
    auto previous = std::move(mods[slot]);
    mods.erase(mods.begin() + static_cast<std::ptrdiff_t>(slot));
}
void retire_disabled(fdkss_runtime &runtime, const Rules &enabled, runtime_control::BeforeRetire before_retire) {
    // Use the currently running contracts, even if the files already describe
    // a different graph. Their providers precede them in runtime.mods.
    std::set<std::string> removed;
    for (const auto &mod : runtime.mods) {
        if (!enabled.contains(mod->name)) removed.insert(mod->name);
        else for (const auto &provider : mod->providers) {
            if (!removed.contains(provider)) continue;
            removed.insert(mod->name);
            runtime.log(mod->name.c_str(), ("unloading: required mod " + provider + " was disabled").c_str());
            break;
        }
    }
    if (before_retire && !removed.empty()) before_retire(removed);
    for (auto i = runtime.mods.size(); i > 0; --i) {
        if (!removed.contains(runtime.mods[i-1]->name)) continue;
        const auto name = runtime.mods[i-1]->name;
        retire(runtime, i-1);
        runtime.log(name.c_str(), "disabled and unloaded");
    }
}
void validate_rule(const fs::path &directory, const Rule &expected) {
    const auto actual = mod_requirements::read(directory);
    if (!actual.error.empty()) throw std::runtime_error(actual.error);
    if (actual.providers != expected.providers)
        throw std::runtime_error("fdkss.requires changed during startup; try again");
}
void replace_mod(fdkss_runtime &runtime, const std::string &name, const Rule &rule) {
    auto &mods = runtime.mods;
    const auto slot = static_cast<std::size_t>(std::find_if(mods.begin(), mods.end(),
        [&](const auto &mod) { return mod->name == name; }) - mods.begin());
    const auto directory = reload_directory(runtime, name);
    if (!rule.error.empty()) throw std::runtime_error(rule.error);
    validate_rule(directory, rule);

    // A batch may only partly succeed. Check each proposed change against
    // what is actually running, not what earlier candidates intended to load.
    std::vector<std::size_t> order;
    std::vector<std::unique_ptr<Mod>> sorted;
    if (slot == mods.size() || mods[slot]->providers != rule.providers) {
        auto graph = committed_rules(runtime);
        graph[name] = rule;
        const auto plan = mod_requirements::resolve(graph);
        if (!plan.refused.empty()) throw std::runtime_error(plan.refused.at(name));
        std::map<std::string, std::size_t> slots;
        for (std::size_t i = 0; i < mods.size(); ++i) slots.emplace(mods[i]->name, i);
        slots.emplace(name, slot);
        for (const auto &next : plan.ordered) order.push_back(slots.at(next));
        sorted.reserve(order.size());
        mods.reserve(order.size());
    }
    // Finish allocating the new order and provider list before entering
    // candidate code. Slot moves leave the Mod objects at stable addresses.
    auto providers = rule.providers;
    std::unique_ptr<Mod> candidate;
    try { candidate = load(runtime, directory, name); }
    catch (const std::exception &error) {
        if (slot == mods.size()) throw;
        throw std::runtime_error(std::string("reload failed; previous mod retained: ") + error.what());
    }
    if (!candidate) throw std::runtime_error(slot == mods.size()
        ? "load failed (see log)" : "reload failed; previous mod retained (see log)");
    candidate->providers = std::move(providers);
    if (slot == mods.size()) mods.push_back(std::move(candidate));
    else {
        dispatch(*mods[slot], "stop");
        mods[slot] = std::move(candidate);
    }
    mods[slot]->committed = true;
    if (order.empty()) return;
    for (const auto i : order) sorted.push_back(std::move(mods[i]));
    mods.swap(sorted);
}
// Cold startup, full refresh and simultaneous requests all use a single
// discovery snapshot. A failed attempt also blocks new consumers this pass,
// even when the previous provider was retained and can still serve old ones.
void apply_plan(fdkss_runtime &runtime, const Rules &rules, bool starting,
                const std::set<std::string> *requested = nullptr,
                runtime_control::BeforeRetire before_retire = nullptr) {
    const auto plan = mod_requirements::resolve(rules);
    const auto selected = [&](const std::string &name) { return !requested || requested->contains(name); };
    if (starting) {
        runtime.mods.reserve(plan.ordered.size());
        runtime.started = true;
    } else if (!requested) retire_disabled(runtime, rules, before_retire);
    for (const auto &[name, reason] : plan.refused)
        if (selected(name)) runtime.log(name.c_str(), reason.c_str());
    std::set<std::string> failed;
    for (const auto &name : plan.ordered) {
        const auto &rule = rules.at(name);
        const auto blocked = std::find_if(rule.providers.begin(), rule.providers.end(),
            [&](const auto &provider) { return failed.contains(provider); });
        if (blocked != rule.providers.end()) {
            failed.insert(name);
            if (selected(name))
                runtime.log(name.c_str(), ("required mod " + *blocked + " failed to load").c_str());
            continue;
        }
        if (!selected(name)) continue;
        try {
            if (!starting) {
                replace_mod(runtime, name, rule);
                continue;
            }
            // Earlier startup callbacks may have renamed this directory or
            // replaced it with an alias of a case-sensitive sibling.
            const auto directory = reload_directory(runtime, name);
            validate_rule(directory, rule);
            auto providers = rule.providers;
            auto mod = load(runtime, directory, name);
            if (mod) {
                mod->providers = std::move(providers);
                mod->committed = true;
                runtime.mods.push_back(std::move(mod));
                continue;
            }
        } catch (const std::exception &error) { runtime.log(name.c_str(), error.what()); }
        catch (...) { runtime.log(name.c_str(), "mod load failed"); }
        failed.insert(name);
    }
}
void replace_queued(fdkss_runtime &runtime) {
    std::set<std::string> requested;
    for (auto &mod : runtime.mods) {
        if (mod->reload != Mod::Reload::queued) continue;
        mod->reload = Mod::Reload::failed;
        requested.insert(mod->name);
    }
    if (requested.empty()) return;
    // Never read unrequested mods' new declarations. They are still bound by
    // their committed requirements, even if their files have since changed.
    auto rules = committed_rules(runtime);
    for (const auto &name : requested) rules.at(name) = mod_requirements::read(runtime.root / name);
    apply_plan(runtime, rules, false, &requested);
}
fdkss_status copy_mod_snapshot(fdkss_runtime *r, const char *provider, const char *channel,
        uint32_t version, void *output, size_t capacity, size_t *size, uint64_t *instance, uint64_t *revision) {
    if (!size || !instance || !revision) return FDKSS_INVALID_ARGUMENT;
    *size=0; *instance=0; *revision=0;
    if (!valid_name(provider) || !valid_name(channel) || std::strlen(channel)>64 ||
        !version || version>INT32_MAX || (!output && capacity)) return FDKSS_INVALID_ARGUMENT;
    require_started(r);
    const auto *row=find_snapshot(*r,provider,channel,version,*instance);
    if (!row) return FDKSS_OK;
    *revision=static_cast<uint64_t>(row->revision);
    *size=row->bytes.size();
    if (*size>capacity) return FDKSS_INVALID_ARGUMENT;
    if (*size) std::memcpy(output,row->bytes.data(),*size);
    return FDKSS_OK;
}
fdkss_status FDKSS_CALL plugin_read_snapshot(void *context, const char *provider, const char *channel,
        uint32_t version, void *output, size_t capacity, size_t *size, uint64_t *instance, uint64_t *revision) {
    auto *mod = static_cast<Mod *>(context);
    if (!plugin_owner(mod)) return FDKSS_WRONG_THREAD;
    if (!mod->committed || !mod->runtime->started) return FDKSS_ERROR;
    return copy_mod_snapshot(mod->runtime, provider, channel, version, output, capacity, size, instance, revision);
}
}

bool runtime_control::changing_mods(const fdkss_runtime *r) {
    return !r || r->owner != std::this_thread::get_id() || r->changing_mods;
}
std::uint64_t runtime_control::console_target(const fdkss_runtime *r, std::string_view name) {
    if (changing_mods(r) || !fdkss_loaded_caller_name(r)) return 0;
    for (const auto &mod : r->mods)
        if (mod->name == name) return mod->identity;
    return 0;
}
std::optional<std::vector<fs::path>> runtime_control::refresh(fdkss_runtime &runtime, BeforeRetire before_retire) {
    std::optional<std::vector<fs::path>> approved;
    const auto result = guarded(&runtime, [&] {
        require_started(&runtime);
        ModChange changing(runtime);
        // A full refresh consumes all pending attempts even if discovery fails.
        for (auto &mod : runtime.mods)
            if (mod->reload == Mod::Reload::queued) mod->reload = Mod::Reload::failed;
        auto folders = mod_directories::enabled(runtime.root);
        bool allowed = true;
        for (const auto &folder : folders) {
            const auto name = folder_name(folder);
            if (!valid_name(name.c_str())) continue;
            const auto prior = conflicting_name(runtime, name);
            if (prior.empty()) continue;
            allowed = false;
            runtime.log(prior.c_str(), "refresh refused: unload before a case-only rename");
            for (auto &mod : runtime.mods)
                if (mod->name == prior) mod->reload = Mod::Reload::failed;
        }
        if (allowed) {
            const auto rules = discover(runtime, folders);
            for (auto &mod : runtime.mods) mod->reload = Mod::Reload::failed;
            apply_plan(runtime, rules, false, nullptr, before_retire);
            approved.emplace(std::move(folders));
        }
        return FDKSS_OK;
    });
    if (result == FDKSS_ERROR) runtime.log("FDKss", runtime.error.c_str());
    return approved;
}
bool runtime_control::loaded(const fdkss_runtime *runtime, std::string_view name) {
    if (changing_mods(runtime) || runtime->busy) return false;
    return std::any_of(runtime->mods.begin(), runtime->mods.end(),
        [&](const auto &mod) { return mod->committed && mod->name == name; });
}
std::vector<std::string> runtime_control::loaded_names(const fdkss_runtime *runtime) {
    std::vector<std::string> names;
    if (!runtime || runtime->owner != std::this_thread::get_id()) return names;
    // This read is also used inside owner callbacks. A queued replacement
    // can reorder the slots before this tick's first event or update.
    names.reserve(runtime->mods.size());
    for (const auto &mod : runtime->mods)
        if (mod && mod->committed) names.push_back(mod->name);
    return names;
}

extern "C" {
uint32_t FDKSS_CALL fdkss_abi_version(void) { return FDKSS_ABI_VERSION; }
fdkss_status FDKSS_CALL fdkss_create(const char *root, fdkss_log_fn logger,
                                   void *user, fdkss_runtime **out) {
    if (!out) return FDKSS_INVALID_ARGUMENT;
    *out = nullptr;
    if (!root || !*root) return FDKSS_INVALID_ARGUMENT;
    try {
        auto runtime = std::make_unique<fdkss_runtime>();
        runtime->root = fs::absolute(fs::path(std::u8string(reinterpret_cast<const char8_t *>(root))));
        if (!fs::is_directory(runtime->root)) return FDKSS_INVALID_ARGUMENT;
        runtime->logger = logger;
        runtime->log_user = user;
        runtime->typed_natives.emplace("script.compiled_declarations",
            TypedNative{script_program::authored_declarations, nullptr});
        *out = runtime.release();
        return FDKSS_OK;
    } catch (...) { return FDKSS_ERROR; }
}
fdkss_status FDKSS_CALL fdkss_register_native(fdkss_runtime *r, const char *name,
                                            fdkss_native_fn callback, void *user) {
    return guarded(r, [&] {
        if (!name || !*name || !callback) return FDKSS_INVALID_ARGUMENT;
        if (r->started) throw std::runtime_error("register native functions before starting");
        if (r->typed_natives.contains(name) || !r->natives.emplace(name, Native{callback, user}).second)
            throw std::runtime_error("native function already registered");
        return FDKSS_OK;
    });
}
fdkss_status FDKSS_CALL fdkss_register_typed_native(fdkss_runtime *r, const char *name,
                                                  fdkss_typed_native_fn callback, void *user) {
    return fdkss_register_typed_native_signature(r,name,callback,user,nullptr);
}
fdkss_status FDKSS_CALL fdkss_register_typed_native_signature(fdkss_runtime *r, const char *name,
        fdkss_typed_native_fn callback, void *user, const fdkss_signature *signature) {
    return guarded(r, [&] {
        if (!name || !*name || !callback) return FDKSS_INVALID_ARGUMENT;
        if (r->started) throw std::runtime_error("register native functions before starting");
        TypedNative binding{callback,user};
        if (signature && !copy_signature(binding,signature)) return FDKSS_INVALID_ARGUMENT;
        if (r->natives.contains(name) || !r->typed_natives.emplace(name,std::move(binding)).second)
            throw std::runtime_error("native function already registered");
        return FDKSS_OK;
    });
}
fdkss_status FDKSS_CALL fdkss_start(fdkss_runtime *r) {
    return guarded(r, [&] {
        if (r->started) throw std::runtime_error("runtime already started");
        ModChange changing(*r);
        // Finish discovery and name conversion before executing any startup
        // code. A scan error leaves this runtime unstarted and retryable.
        apply_plan(*r, discover(*r, mod_directories::enabled(r->root)), true);
        return FDKSS_OK;
    });
}
fdkss_status FDKSS_CALL fdkss_tick(fdkss_runtime *r, double delta) {
    return runtime_control::tick(r, delta, true);
}
}
fdkss_status runtime_control::tick(fdkss_runtime *r, double delta, bool process_self_reloads) {
    return guarded(r, [&] {
        if (!std::isfinite(delta) || delta < 0) return FDKSS_INVALID_ARGUMENT;
        require_started(r);
        // Snapshot requests before changing any slot. Requests from this
        // tick's handlers wait for the next valid tick.
        if (process_self_reloads) {
            ModChange changing(*r);
            replace_queued(*r);
        }
        // Freeze this batch before delivery. Replies and update publications wait for the next tick.
        std::vector<ModEvent> batch;
        batch.swap(r->pending_events);
        for (const auto &event : batch) {
            const bool loaded=std::any_of(r->mods.begin(),r->mods.end(),
                [&](const auto &mod){return mod->identity==event.publisher;});
            if (!loaded) continue;
            fdkss_value values[3]{};
            values[0].type=FDKSS_STRING; values[0].string=event.bytes.data(); values[0].string_size=event.bytes.size();
            values[1].type=FDKSS_INTEGER; values[1].integer=event.sequence;
            values[2].type=FDKSS_INTEGER; values[2].integer=static_cast<int64_t>(event.publisher);
            for (auto &mod : r->mods) dispatch(*mod,event.name.c_str(),nullptr,nullptr,values,3);
        }
        for (auto &mod : r->mods) deliver_snapshot_watches(*mod);
        for (auto &mod : r->mods) dispatch(*mod, "update", nullptr, &delta);
        return FDKSS_OK;
    });
}
extern "C" {
fdkss_status FDKSS_CALL fdkss_emit(fdkss_runtime *r, const char *event, const char *payload) {
    return guarded(r, [&] {
        if (!event || !*event || !payload) return FDKSS_INVALID_ARGUMENT;
        if (std::string(event) == "start" || std::string(event) == "update" ||
            std::string(event) == "stop") return FDKSS_INVALID_ARGUMENT;
        require_started(r);
        for (auto &mod : r->mods) dispatch(*mod, event, payload);
        return FDKSS_OK;
    });
}
static fdkss_status emit_values(fdkss_runtime *r,uint64_t identity,bool directed,const char *event,
        const fdkss_value *values,size_t count) {
    return guarded(r, [&] {
        if (!event || !*event || count > 64 || (!values && count)) return FDKSS_INVALID_ARGUMENT;
        const std::string_view name=event;
        if (name=="start" || name=="update" || name=="stop" || (directed && !identity))
            return FDKSS_INVALID_ARGUMENT;
        for (size_t i = 0; i < count; ++i) {
            const auto &value = values[i];
            if (value.type < FDKSS_NIL || value.type > FDKSS_STRING ||
                (value.type == FDKSS_NUMBER && !std::isfinite(value.number)) ||
                (value.type == FDKSS_STRING && !value.string && value.string_size)) return FDKSS_INVALID_ARGUMENT;
        }
        require_started(r);
        for (auto &mod : r->mods) {
            if (directed && mod->identity!=identity) continue;
            dispatch(*mod,event,nullptr,nullptr,values,count);
            if (directed) return FDKSS_OK;
        }
        return directed ? FDKSS_INVALID_ARGUMENT : FDKSS_OK;
    });
}
fdkss_status FDKSS_CALL fdkss_emit_values(fdkss_runtime *r,const char *event,const fdkss_value *values,size_t count) {
    return emit_values(r,0,false,event,values,count);
}
fdkss_status FDKSS_CALL fdkss_emit_mod_values(fdkss_runtime *r,uint64_t identity,const char *event,
        const fdkss_value *values,size_t count) {
    return emit_values(r,identity,true,event,values,count);
}
fdkss_status FDKSS_CALL fdkss_filter_values(fdkss_runtime *r, const char *event,
    fdkss_value *values, size_t count, size_t index, double minimum, double maximum) {
    return guarded(r, [&] {
        if (!event || !*event || !values || count > 64 || index >= count ||
            values[index].type < FDKSS_BOOLEAN || values[index].type > FDKSS_NUMBER ||
            !std::isfinite(minimum) || !std::isfinite(maximum) || minimum > maximum) return FDKSS_INVALID_ARGUMENT;
        if (std::string_view(event) == "start" || std::string_view(event) == "update" || std::string_view(event) == "stop")
            return FDKSS_INVALID_ARGUMENT;
        for (size_t i = 0; i < count; ++i) {
            const auto &value = values[i];
            if (value.type < FDKSS_NIL || value.type > FDKSS_STRING ||
                (value.type == FDKSS_NUMBER && !std::isfinite(value.number)) ||
                (value.type == FDKSS_STRING && !value.string && value.string_size)) return FDKSS_INVALID_ARGUMENT;
        }
        if (!valid_replacement(values[index], values[index], minimum, maximum)) return FDKSS_INVALID_ARGUMENT;
        require_started(r);
        for (auto &mod : r->mods) dispatch_filter(*mod, event, values, count, index, minimum, maximum);
        return FDKSS_OK;
    });
}
fdkss_status FDKSS_CALL fdkss_reload(fdkss_runtime *r, const char *name) {
    return guarded(r, [&] {
        if (!valid_name(name)) return FDKSS_INVALID_ARGUMENT;
        require_started(r);
        ModChange changing(*r);
        for (auto &mod : r->mods)
            if (mod->name == name) mod->reload = Mod::Reload::failed;
        replace_mod(*r, name, mod_requirements::read(r->root / name));
        return FDKSS_OK;
    });
}
fdkss_status FDKSS_CALL fdkss_mod_count(fdkss_runtime *r, size_t *out) {
    return guarded(r, [&] {
        if (!out) return FDKSS_INVALID_ARGUMENT;
        *out = r->mods.size();
        return FDKSS_OK;
    });
}
fdkss_status FDKSS_CALL fdkss_read_mod_snapshot(fdkss_runtime *r,const char *provider,const char *channel,
        uint32_t version,void *output,size_t capacity,size_t *size,uint64_t *instance,uint64_t *revision) {
    return guarded(r,[&] {
        return copy_mod_snapshot(r, provider, channel, version, output, capacity, size, instance, revision);
    });
}
fdkss_status FDKSS_CALL fdkss_unload(fdkss_runtime *r, const char *name) {
    return guarded(r, [&] {
        if (!valid_name(name)) return FDKSS_INVALID_ARGUMENT;
        require_started(r);
        ModChange changing(*r);
        const auto it = std::find_if(r->mods.begin(), r->mods.end(), [&](const auto &mod) { return mod->name == name; });
        if (it == r->mods.end()) throw std::runtime_error("mod is not loaded");
        for (const auto &mod : r->mods)
            if (std::find(mod->providers.begin(), mod->providers.end(), name) != mod->providers.end())
                throw std::runtime_error(std::string(name) + " is required by " + mod->name);
        retire(*r, static_cast<std::size_t>(it - r->mods.begin()));
        return FDKSS_OK;
    });
}
fdkss_status FDKSS_CALL fdkss_mod_name(fdkss_runtime *r, size_t index, char *output, size_t capacity) {
    if (output && capacity) output[0] = '\0';
    return guarded(r, [&] {
        if (!output || !capacity) return FDKSS_INVALID_ARGUMENT;
        if (index >= r->mods.size()) return FDKSS_INVALID_ARGUMENT;
        const auto &name = r->mods[index]->name;
        if (name.size() >= capacity) throw std::runtime_error("mod name exceeds output capacity");
        std::copy(name.begin(), name.end(), output); output[name.size()] = '\0';
        return FDKSS_OK;
    });
}
uint64_t FDKSS_CALL fdkss_native_caller(const fdkss_runtime *r) {
    return r && r->owner == std::this_thread::get_id() && r->native_caller ? r->native_caller->identity : 0;
}
const char *FDKSS_CALL fdkss_loaded_caller_name(const fdkss_runtime *r) {
    return fdkss_native_caller(r) && r->native_caller->committed ? r->native_caller->name.c_str() : nullptr;
}
int FDKSS_CALL fdkss_mod_alive(const fdkss_runtime *r, uint64_t identity) {
    if (!r || !identity || r->owner != std::this_thread::get_id() || r->busy) return 0;
    for (const auto &mod : r->mods) if (mod->identity == identity) return 1;
    return 0;
}
fdkss_status FDKSS_CALL fdkss_execute(fdkss_runtime *r, const char *name,
    const char *source, char *output, size_t capacity) {
    if (output && capacity) output[0] = '\0';
    return guarded(r, [&] {
        if (!valid_name(name) || !source || !output || !capacity) return FDKSS_INVALID_ARGUMENT;
        require_started(r);
        Mod *mod = nullptr;
        for (auto &candidate : r->mods) if (candidate->name == name) mod = candidate.get();
        if (!mod) throw std::runtime_error("mod is not loaded");
        auto *L = mod->state;
        const int top = lua_gettop(L);
        struct Restore {
            lua_State *L; int top;
            ~Restore() { lua_settop(L, top); }
        } restore{L, top};
        lua_pushcfunction(L, traceback);
        const int handler = lua_gettop(L);
        int status = luaL_loadbufferx(L, source, std::char_traits<char>::length(source), "@FDKss/console", "t");
        if (status == LUA_OK) status = lua_pcall(L, 0, LUA_MULTRET, handler);
        if (status != LUA_OK) throw std::runtime_error(lua_tostring(L, -1) ? lua_tostring(L, -1) : "Lua error");
        lua_remove(L, handler);
        const int results = lua_gettop(L) - top;
        lua_pushcfunction(L, format_results);
        lua_insert(L, top + 1);
        if (lua_pcall(L, results, 1, 0) != LUA_OK)
            throw std::runtime_error(lua_tostring(L, -1) ? lua_tostring(L, -1) : "result formatting failed");
        size_t length = 0;
        const char *text = lua_tolstring(L, -1, &length);
        if (length >= capacity) throw std::runtime_error("console result exceeded output capacity");
        if (length) std::copy_n(text, length, output);
        output[length] = '\0';
        return FDKSS_OK;
    });
}
const char *FDKSS_CALL fdkss_last_error(const fdkss_runtime *r) {
    if (!r) return "invalid runtime";
    if (r->owner != std::this_thread::get_id()) return "wrong thread";
    return r->error.c_str();
}
fdkss_status FDKSS_CALL fdkss_destroy(fdkss_runtime *r) {
    if (!r) return FDKSS_INVALID_ARGUMENT;
    const auto status = guarded(r, [&] {
        ModChange changing(*r);
        while (!r->mods.empty()) retire(*r, r->mods.size()-1);
        return FDKSS_OK;
    });
    if (status == FDKSS_OK) delete r;
    return status;
}
}
