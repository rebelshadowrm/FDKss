#pragma once

#include "mod_data.h"
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <yyjson.h>
extern "C" {
#include <lauxlib.h>
}

namespace lua_json {
inline void push_value(lua_State *L,yyjson_val *value) {
    luaL_checkstack(L,5,"JSON nesting");
    if(yyjson_is_null(value))lua_pushvalue(L,lua_upvalueindex(1));
    else if(yyjson_is_bool(value))lua_pushboolean(L,yyjson_get_bool(value));
    else if(yyjson_is_str(value))lua_pushlstring(L,yyjson_get_str(value),yyjson_get_len(value));
    else if(yyjson_is_sint(value))lua_pushinteger(L,yyjson_get_sint(value));
    else if(yyjson_is_uint(value) && yyjson_get_uint(value)<=static_cast<uint64_t>(LUA_MAXINTEGER))
        lua_pushinteger(L,static_cast<lua_Integer>(yyjson_get_uint(value)));
    else if(yyjson_is_real(value))lua_pushnumber(L,yyjson_get_real(value));
    else if(yyjson_is_arr(value)) {
        lua_createtable(L,static_cast<int>(yyjson_arr_size(value)),0);
        size_t index,total;
        yyjson_val *entry;
        yyjson_arr_foreach(value,index,total,entry) {
            push_value(L,entry);
            lua_rawseti(L,-2,static_cast<lua_Integer>(index+1));
        }
    } else if(yyjson_is_obj(value)) {
        lua_createtable(L,0,static_cast<int>(yyjson_obj_size(value)));
        size_t index,total;
        yyjson_val *key,*entry;
        yyjson_obj_foreach(value,index,total,key,entry) {
            lua_pushlstring(L,yyjson_get_str(key),yyjson_get_len(key));
            lua_pushvalue(L,-1);
            if(lua_rawget(L,-3)!=LUA_TNIL)luaL_error(L,"duplicate JSON object member");
            lua_pop(L,1);
            push_value(L,entry);
            lua_rawset(L,-3);
        }
    } else luaL_error(L,"JSON number outside Lua numeric range");
}

inline int decode(lua_State *L) {
    if(lua_gettop(L)!=1 || lua_type(L,1)!=LUA_TSTRING)return luaL_error(L,"decode_json expects a string");
    size_t length=0;
    const char *bytes=lua_tolstring(L,1,&length);
    if(!length || length>mod_data::maximum_bytes)return luaL_error(L,"JSON input must contain 1..65536 bytes");
    constexpr auto flags=YYJSON_READ_BIGNUM_AS_RAW;
    const size_t capacity=yyjson_read_max_memory_usage(length,flags);
    // Lua owns the pool even when a nested push raises a Lua error.
    void *storage=lua_newuserdatauv(L,capacity,0);
    yyjson_alc allocator{};
    if(!yyjson_alc_pool_init(&allocator,storage,capacity))return luaL_error(L,"JSON buffer unavailable");
    yyjson_read_err error{};
    auto *document=yyjson_read_opts(const_cast<char *>(bytes),length,flags,&allocator,&error);
    if(!document)return luaL_error(L,"invalid JSON at byte %I: %s",static_cast<lua_Integer>(error.pos+1),error.msg);
    push_value(L,yyjson_doc_get_root(document));
    yyjson_doc_free(document);
    return 1;
}

class Encoder {
public:
    lua_State *state;
    yyjson_mut_doc *document;
    std::array<const void *,64> ancestors{};
    std::size_t remaining=mod_data::maximum_bytes;

    void charge(std::size_t minimum) {
        if (minimum>remaining) throw std::runtime_error("JSON output exceeds 65536 bytes");
        remaining-=minimum;
    }

    yyjson_mut_val *string(int index) {
        std::size_t length=0;
        const char *text=lua_tolstring(state,index,&length);
        charge(2);
        charge(length);
        return yyjson_mut_strncpy(document,text,length);
    }

    yyjson_mut_val *value(int index,std::size_t depth) {
        yyjson_mut_val *result=nullptr;
        switch (lua_type(state,index)) {
        case LUA_TNIL:
            charge(4);
            result=yyjson_mut_null(document);
            break;
        case LUA_TBOOLEAN:
            charge(lua_toboolean(state,index) ? 4 : 5);
            result=yyjson_mut_bool(document,lua_toboolean(state,index)!=0);
            break;
        case LUA_TNUMBER:
            charge(1);
            if (lua_isinteger(state,index)) {
                result=yyjson_mut_sint(document,lua_tointeger(state,index));
            } else {
                const double number=lua_tonumber(state,index);
                if (!std::isfinite(number)) throw std::runtime_error("JSON numbers must be finite");
                result=yyjson_mut_real(document,number);
            }
            break;
        case LUA_TSTRING:
            result=string(index);
            break;
        case LUA_TTABLE:
            result=table(lua_absindex(state,index),depth);
            break;
        case LUA_TUSERDATA:
            if (lua_rawequal(state,index,lua_upvalueindex(1))) {
                charge(4);
                result=yyjson_mut_null(document);
                break;
            }
            [[fallthrough]];
        default:
            throw std::runtime_error("unsupported Lua value for JSON");
        }
        if (!result) throw std::bad_alloc{};
        return result;
    }

private:
    yyjson_mut_val *table(int index,std::size_t depth) {
        if (depth==ancestors.size()) throw std::runtime_error("JSON nesting exceeds 64 levels");
        const auto identity=lua_topointer(state,index);
        const auto active_end=ancestors.begin()+depth;
        if (std::find(ancestors.begin(),active_end,identity)!=active_end)
            throw std::runtime_error("cyclic table cannot be JSON");
        ancestors[depth]=identity;
        const int top=lua_gettop(state);
        if (!lua_checkstack(state,3)) throw std::runtime_error("JSON encoder stack unavailable");
        bool marked_array=false;
        if (lua_getmetatable(state,index)) {
            marked_array=lua_rawequal(state,-1,lua_upvalueindex(2))!=0;
            lua_pop(state,1);
            if (!marked_array) throw std::runtime_error("JSON requires a plain table or fdk.json_array()");
        }
        charge(2);
        std::size_t count=0,highest=0;
        bool object_keys=false,array_keys=false;
        lua_pushnil(state);
        while (lua_next(state,index)) {
            // Each entry needs at least one value byte and all but the first need a comma.
            charge(count ? 2 : 1);
            ++count;
            if (lua_type(state,-2)==LUA_TSTRING) object_keys=true;
            else if (lua_isinteger(state,-2)) {
                const auto key=lua_tointeger(state,-2);
                if (key<1 || key>static_cast<lua_Integer>(mod_data::maximum_bytes))
                    throw std::runtime_error("JSON array indices must be positive and dense");
                array_keys=true;
                highest=std::max(highest,static_cast<std::size_t>(key));
            } else throw std::runtime_error("JSON object keys must be strings");
            lua_pop(state,1);
        }
        // The child values account for the minimum one byte charged above.
        remaining+=count;
        if ((marked_array || array_keys) && object_keys)
            throw std::runtime_error("JSON tables cannot mix array and object keys");
        if (marked_array || array_keys) {
            if (highest!=count) throw std::runtime_error("JSON array indices must be dense");
            auto *array=yyjson_mut_arr(document);
            if (!array) throw std::bad_alloc{};
            for (std::size_t i=1;i<=count;++i) {
                lua_rawgeti(state,index,static_cast<lua_Integer>(i));
                if (!yyjson_mut_arr_append(array,value(-1,depth+1))) throw std::bad_alloc{};
                lua_pop(state,1);
            }
            return array;
        }
        auto *object=yyjson_mut_obj(document);
        if (!object) throw std::bad_alloc{};
        if (!lua_checkstack(state,static_cast<int>(count)+3))
            throw std::runtime_error("JSON encoder stack unavailable");
        struct Key { std::string_view text; int index; };
        std::vector<Key> keys;
        keys.reserve(count);
        lua_pushnil(state);
        while (lua_next(state,index)) {
            lua_pop(state,1);
            std::size_t length=0;
            const char *text=lua_tolstring(state,-1,&length);
            keys.push_back({{text,length},lua_gettop(state)});
            lua_pushvalue(state,-1); // Keep the original key rooted for sorted lookups.
        }
        std::sort(keys.begin(),keys.end(),[](const Key &a,const Key &b){return a.text<b.text;});
        for (const auto &key:keys) {
            charge(1); // Colon.
            auto *name=string(key.index);
            lua_pushvalue(state,key.index);
            lua_rawget(state,index);
            if (!name || !yyjson_mut_obj_add(object,name,value(-1,depth+1))) throw std::bad_alloc{};
            lua_pop(state,1);
        }
        lua_settop(state,top);
        return object;
    }
};

// Finish C++ exception handling and release JSON storage before any Lua error.
#if defined(_MSC_VER)
__declspec(noinline)
#endif
inline void encode_into(lua_State *L,char *buffer,std::size_t &length,char *failure,std::size_t capacity) noexcept {
    try {
        const std::unique_ptr<yyjson_mut_doc,decltype(&yyjson_mut_doc_free)> doc(
            yyjson_mut_doc_new(nullptr),yyjson_mut_doc_free);
        if (!doc) throw std::bad_alloc{};
        Encoder encoder{L,doc.get()};
        yyjson_mut_doc_set_root(doc.get(),encoder.value(1,0));
        yyjson_write_err error{};
        const std::unique_ptr<char,decltype(&std::free)> encoded(
            yyjson_mut_write_opts(doc.get(),YYJSON_WRITE_NOFLAG,nullptr,&length,&error),std::free);
        if (!encoded) throw std::runtime_error(error.msg ? error.msg : "JSON writer failed");
        if (length>mod_data::maximum_bytes) throw std::runtime_error("JSON output exceeds 65536 bytes");
        std::memcpy(buffer,encoded.get(),length);
    } catch (const std::exception &error) {
        std::snprintf(failure,capacity,"%s",error.what());
    } catch (...) {
        std::snprintf(failure,capacity,"JSON writer failed");
    }
}

inline int encode(lua_State *L) {
    if (lua_gettop(L)!=1) return luaL_error(L,"encode_json expects one value");
    auto *buffer=static_cast<char *>(lua_newuserdatauv(L,mod_data::maximum_bytes,0));
    std::size_t length=0;
    char failure[192]{};
    encode_into(L,buffer,length,failure,sizeof(failure));
    if (*failure) return luaL_error(L,"%s",failure);
    lua_pushlstring(L,buffer,length);
    return 1;
}

inline int empty_array(lua_State *L) {
    if (lua_gettop(L)!=0) return luaL_error(L,"json_array takes no arguments");
    lua_newtable(L);
    lua_pushvalue(L,lua_upvalueindex(1));
    lua_setmetatable(L,-2);
    return 1;
}

inline void install(lua_State *L) {
    lua_newuserdatauv(L,0,0);
    lua_createtable(L,0,2);
    lua_pushboolean(L,false);lua_setfield(L,-2,"__metatable");
    lua_pushcfunction(L,[](lua_State *state)->int{lua_pushliteral(state,"null");return 1;});
    lua_setfield(L,-2,"__tostring");
    lua_setmetatable(L,-2);
    lua_pushvalue(L,-1);lua_setfield(L,-3,"json_null");
    lua_pushvalue(L,-1);lua_pushcclosure(L,decode,1);lua_setfield(L,-3,"decode_json");
    lua_createtable(L,0,1);
    lua_pushboolean(L,false);lua_setfield(L,-2,"__metatable");
    lua_pushvalue(L,-1);lua_pushcclosure(L,empty_array,1);lua_setfield(L,-4,"json_array");
    lua_pushcclosure(L,encode,2);lua_setfield(L,-2,"encode_json");
}
}
