#pragma once
#include "engine_property_schema.h"
#include "../actor_types.h"

namespace engine_method_schema {
struct Method {
    const char *name;
    const char *receiver;
    std::int64_t argument_count;
    fdkss_value_type result_type;
    std::int64_t result_count;
    bool mutates;
    std::uintptr_t slot, rva;
};

consteval Method scalar(const char *name, fdkss_value_type result, std::uintptr_t slot, std::uintptr_t rva) {
    if (std::string_view(name) == "set_native_state_byte" && result == FDKSS_NIL)
        return {name, "character", 1, result, 1, true, slot, rva};
    if (result == FDKSS_STRING || result == FDKSS_INTEGER)
        return {name, "actor", 0, result, 1, false, slot, rva};
    throw "Unspecified Actor method contract";
}

#define FDKSS_METHOD(name, slot, rva, result) scalar(#name, result, slot, rva),
#define FDKSS_ACTOR_METHOD(name, slot, rva) {#name, "actor", 0, FDKSS_NUMBER, 16, false, slot, rva},
#define FDKSS_PLACEMENT(name, rva) {#name, "character", 4, FDKSS_NIL, 1, true, 0, rva},
inline constexpr Method first[]{
#include "fdkss/sky1_methods.inc"
#include "fdkss/sky1_actor_methods.inc"
#include "fdkss/sky1_placement.inc"
};
inline constexpr Method second[]{
#include "fdkss/sky2_methods.inc"
#include "fdkss/sky2_actor_methods.inc"
#include "fdkss/sky2_placement.inc"
};
#undef FDKSS_PLACEMENT
#undef FDKSS_ACTOR_METHOD
#undef FDKSS_METHOD
static_assert(std::max(std::size(first), std::size(second)) * 6 <= 64);

inline int emit_rows(std::span<const Method> methods,fdkss_result_fn emit,void *sink) {
    const auto text = [](const char *value) {
        return fdkss_value{.type=FDKSS_STRING, .string=value, .string_size=std::string_view(value).size()};
    };
    for (const auto &method : methods) {
        const auto *result = method.result_type == FDKSS_NIL ? "nil" : engine_property_schema::type_name(method.result_type);
        const fdkss_value values[]{
            text(method.name), text(method.receiver),
            {.type=FDKSS_INTEGER, .integer=method.argument_count}, text(result),
            {.type=FDKSS_INTEGER, .integer=method.result_count},
            {.type=FDKSS_BOOLEAN, .boolean=method.mutates},
        };
        for (const auto &value : values)
            if (emit(sink, &value)) return 1;
    }
    return 0;
}

template<bool Sky2>
int FDKSS_CALL describe(void *, const fdkss_value *, std::size_t count, fdkss_result_fn emit,
                        void *sink, char *error, std::size_t capacity) {
    if (count || !emit) {
        std::snprintf(error,capacity,"actor method schema takes no arguments");
        return 1;
    }
    return emit_rows(Sky2 ? std::span<const Method>(second) : std::span<const Method>(first),emit,sink);
}

// Only declare a virtual method when this receiver has its original or an owned
// observation slot. Dispatch still checks the complete function body on each call.
template<bool Sky2,class Resolve,class Covered,class Pointer,class Owns,class Placement>
int guarded(std::uintptr_t base,Resolve resolve,Covered covered,Pointer pointer,Owns owns,Placement placement,
            const fdkss_value *args,std::size_t count,fdkss_result_fn emit,void *sink,char *error,std::size_t capacity) {
    const auto fail=[&](const char *message){std::snprintf(error,capacity,"%s",message);return 1;};
    if (!emit || count!=1 || !args || args[0].type!=FDKSS_STRING || !args[0].string ||
        args[0].string_size<2 || args[0].string_size>128 || args[0].string[0]!='@')
        return fail("expected a guarded Scene Actor reference");
    const std::string_view token(args[0].string,args[0].string_size);
    const auto actor=resolve(token);
    const auto table=actor ? pointer(actor) : 0;
    if (!table) return fail("Scene Actor reference expired or unreadable");
    const auto types=Sky2 ? std::span<const actor_types::Profile>(actor_types::second) : std::span<const actor_types::Profile>(actor_types::first);
    const auto type=std::find_if(types.begin(),types.end(),[&](const auto &t){return table==base+t.table;});
    constexpr auto methods=Sky2 ? std::span(second) : std::span(first);
    std::array<Method,methods.size()> selected{};
    std::size_t used=0;
    if (covered(actor)) {
        for (const auto &method:methods) {
            if (method.mutates && table!=base+(Sky2 ? 0xafdec8 : 0x7eb7d0)) continue;
            if (!method.slot) {
                if (!placement()) continue;
            } else {
                auto rva=method.rva;
                if (!method.mutates && method.result_count==1) {
                    if (type==types.end()) continue;
                    rva=method.slot==8 ? type->name : method.slot==16 ? type->id : type->flags;
                }
                const auto slot=table+method.slot;
                if (pointer(slot)!=base+rva && (method.mutates || !owns(slot,base+rva))) continue;
            }
            selected[used++]=method;
        }
    }
    if (resolve(token)!=actor || pointer(actor)!=table) return fail("Scene Actor changed during method discovery");
    return emit_rows(std::span(selected).first(used),emit,sink);
}
} // namespace engine_method_schema
