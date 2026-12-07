#pragma once
#include "player_conditions.h"

namespace character_snapshots {
template<class Resolve, class Player, class ActorLayout> int property_kind(std::uintptr_t image, const player_resources::Profile &profile,
    Resolve resolve, Player player, ActorLayout actor_layout, const fdkss_value *args, std::size_t count, fdkss_result_fn emit, void *sink,
    char *error, std::size_t capacity) {
    const auto fail=[&](const char *message){std::snprintf(error,capacity,"%s",message);return 1;};
    if (count!=1 || !args || !emit || args[0].type!=FDKSS_STRING || !args[0].string ||
        args[0].string_size<2 || args[0].string_size>128 || args[0].string[0]!='@')
        return fail("expected a guarded Scene Actor reference");
    const std::string_view token(args[0].string,args[0].string_size);
    const auto actor=resolve(token);
    std::uintptr_t table=0,again=0;
    if (!actor || !player_resources::read(actor,&table,sizeof(table)))
        return fail("Scene Actor reference expired or unreadable");
    const auto selected=player();
    const bool character=table==image+profile.table;
    const bool has_fields=actor_layout(actor);
    if (resolve(token)!=actor || !player_resources::read(actor,&again,sizeof(again)) || again!=table ||
        (selected==actor)!=(player()==actor)) return fail("Scene Actor changed during property discovery");
    const std::string_view kind=!has_fields ? "object" : character ? (selected==actor ? "player" : "character") : "actor";
    fdkss_value value{};
    value.type=FDKSS_STRING;value.string=kind.data();value.string_size=kind.size();
    return emit(sink,&value);
}
// Resolve only the existing player root or generation-stamped scene references.
// The caller checks the owner thread before entering this shared validator.
template<class Resolve> int snapshot(std::uintptr_t image,const player_resources::Profile &resources,
    const player_conditions::Profile &conditions,bool condition_records,Resolve resolve,
    const fdkss_value *args,std::size_t count,fdkss_result_fn emit,void *sink,char *error,std::size_t capacity) {
    const auto fail=[&](const char *message){std::snprintf(error,capacity,"%s",message);return 1;};
    if(count!=1 || !args || args[0].type!=FDKSS_STRING || !args[0].string || !emit)
        return fail("character snapshot expects one current character reference");
    const std::string_view reference(args[0].string,args[0].string_size);
    if(reference!="player" && (reference.empty() || reference.front()!='@'))
        return fail("character snapshot expects player or a scene actor reference");
    const auto actor=resolve(reference);
    std::uintptr_t table=0;
    if(!actor || !player_resources::read(actor,&table,8) || table!=image+resources.table)
        return fail("character snapshot reference is stale or is not a covered character");
    bool first=true;
    const auto current=[&] {if(first){first=false;return actor;}return resolve(reference);};
    return condition_records ? player_conditions::snapshot(image,resources,conditions,current,0,emit,sink,error,capacity)
        : player_resources::snapshot(image,resources,current,0,emit,sink,error,capacity);
}
}
