#pragma once

#include "scene_inventory.h"
#include "controlled_character_max_health.h"

namespace controlled_character_health {
inline constexpr unsigned current_hp=0x14,party_stride=0x178,party_count=3;
struct Profile {
    const char *sha256;
    unsigned status_link,ownership_flag,party_rows;
    unsigned getter_slot,drop_slot,getter,allocate,drop;
    scene_inventory::Type status;
    std::array<application_state::Pin,12> bodies;
};

inline constexpr Profile profiles[] = {
    {"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",
     0x1428,0x1430,0x25a38,215,265,0x1f8e20,0x1f8dc0,0x201bb0,
     {0xa5b868,0xaae380,0xbb6a98,0xaae350,0x20fac0,".?AVCStatus@ysX@@"},{{
        {0x1f8e20,8,"7ccb28d14d34dd98bcdac76a2ecc990b0cd8ffb18b5b281b8add37e501805944"},
        {0x1f8dc0,87,"7abddf202486ce9dd86bdb349cedcb541f9c15068d8cbdacfd5c3dfd2b57d945"},
        {0x201bb0,88,"96f646ed01e0b28e60b8ee6c47b17c15b735a68326f561af281dda106d9643b0"},
        {0x300220,589,"2f364c54b8d669a3b43cc040436143b48a1e885b34300bf121c71fe0c9893034"},
        {0x16b7a0,785,"5a88a7667edb4dec5cd73122f66e6485fdfa16cebefc9afdf99f0f4638376bcd"},
        {0x1e43a0,3252,"6e340772cc1e2077daec6525a42f74eefbe81628c3df0a187d358b13f2b4ede4"},
        {0x2cb300,1889,"c448eb3f2109df53101bf528ae198aa47a136103cb75d3824b082d0d8fa23f75"},
        {0x2cc040,458,"0c31ec062ee9c1419b12152d759c38f59d4705118de504b5b425aa1db45738a3"},
        {0x20fac0,43,"96c14a61eb5e4a658e1c9f956ff0ce2f3378e595c2464c728de819801b1fc0ec"},
        {0x1845a0,233,"aa02f23283a8b6ba14f0ac17d3c40d6f6977f7de4771331b340710afd79358ae"},
        {0x31a910,224,"38b843b814ba980e595c147466b3712af6c90a63e426764dd630ff83cb4984dd"},
        {0x31baf0,158,"0f02ad02f01a0dc7cbd8ec6632131defd7518d20dafb4e92b8c581343dcc19ab"}}}},
    {"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",
     0x15f0,0x15f8,0x25bd8,227,282,0x243200,0x243160,0x24ccc0,
     {0xb3fec8,0xb996a8,0xcbd6a8,0xb99678,0x25ac90,".?AVCStatus@ysX@@"},{{
    {0x243200,8,"717e01c11942e46acf2c5b7766ca60084c4ddd23e1204d2d4bd21c55832e2287"},
    {0x243160,147,"534707a22d27a8c474a03278eaf1494acd725d171ece02022da19f43f3af4b31"},
    {0x24ccc0,88,"529dfafa8af72f1ce081d2a895c2ed58498c161ff600a6ab051c97f2ebac783b"},
    {0x367b50,588,"e76e399c21f4623dee83c5ad8888d86b7c3bb7ef66023c6ea5d13cfd22e8b596"},
    {0x22cc90,3167,"e0c8c27941515d73f0a511ad8e2a74981f45247f4022c46eeed5ea4eab744403"},
    {0x32e050,2225,"26b2ce63a57ac8e733ae2809f1b561f929515f4eaeaf00c0dc7ee195d5d93ce4"},
    {0x32efd0,611,"9d252f5a8fc4e9816d8fa2d8361c17df6ede57ee2bc39b7abb7cbf48a429d225"},
    {0x343c70,828,"3051e025f3a02994d3996b401e7ff450198cef151924a9831dacfe2f315620d7"},
    {0x25ac90,43,"640c61590f3bd0ba579d5579d4dfe341ee8633874efe3de8c5afa978cbf60122"},
    {0x1ca0f0,236,"76108ac4c76e5e6f889ef41686782e308652b9c1da0df1f0d629f85892bd7cd0"},
    {0x381860,235,"fe191a8eeb569f9599c3702e759936509ef139eb2864fa2505a0ee913811c688"},
    {0x588700,671,"9ae8dbf07b52ff2680e39a03f5e59e206dc5b436b2197b63a2d4d55a8c45da87"}}}},
};

inline const Profile *select(const char *sha) {
    if(sha)for(const auto &profile:profiles)if(std::strcmp(sha,profile.sha256)==0)return &profile;
    return nullptr;
}

inline bool verify_bodies(std::uintptr_t base,const Profile &profile) {
    for(const auto &pin:profile.bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    return true;
}

struct PartyRow {
    std::uint32_t id, padding;
    std::uintptr_t actor, status;
    bool operator==(const PartyRow &) const = default;
};
static_assert(sizeof(PartyRow)==24 && offsetof(PartyRow,actor)==8 && offsetof(PartyRow,status)==16);

struct PartySelection {
    std::uint32_t character_id=0, row=0;
};

template<class Fetch> bool copy_fields(std::uintptr_t base,unsigned actor_table,std::uintptr_t game,
        std::uintptr_t actor,const Profile &profile,std::uint32_t &out,Fetch &fetch,std::uint32_t *maximum=nullptr,
        PartySelection *selection=nullptr) {
    out=0;
    if(selection)*selection={};
    const auto *maximum_profile=maximum ? controlled_character_max_health::select(profile.sha256) : nullptr;
    if(maximum && !maximum_profile)return false;
    if(maximum)*maximum=0;
    std::array<std::uintptr_t,2> slots{};
    std::uintptr_t drop=0,status=0;
    unsigned char owned=0;
    if(!fetch(base,actor_table+profile.getter_slot*8,slots.data(),sizeof(slots)) ||
       slots!=std::array<std::uintptr_t,2>{base+profile.getter,base+profile.allocate} ||
       !fetch(base,actor_table+profile.drop_slot*8,&drop,sizeof(drop)) || drop!=base+profile.drop ||
       !fetch(actor,profile.status_link,&status,sizeof(status)) || !current_scene::pointer(status) ||
       !fetch(actor,profile.ownership_flag,&owned,sizeof(owned)) || owned!=0)return false;

    // The original party path lends the selected Actor its status. Resolve all
    // three rows before copying, and reject duplicate or conflicting references.
    std::uint32_t matched_id=0;
    std::size_t matched_offset=0;
    std::array<unsigned,3> id_counts{};
    for(std::size_t row=0;row<party_count;++row) {
        PartyRow entry{};
        const auto offset=profile.party_rows+row*party_stride;
        if(!fetch(game,offset,&entry,sizeof(entry)))return false;
        if(entry.id<id_counts.size())++id_counts[entry.id];
        if(entry.actor!=actor && entry.status!=status)continue;
        if(matched_id || entry.actor!=actor || entry.status!=status || (entry.id!=1 && entry.id!=2))return false;
        matched_id=entry.id;
        matched_offset=offset;
    }
    if(!matched_id)return false;

    std::uint32_t id=0,bits=0;
    if(!scene_inventory::verify_type_fields(base,status,profile.status,fetch) ||
       !fetch(status,8,&id,sizeof(id)) || id!=matched_id ||
       !fetch(status,current_hp,&bits,sizeof(bits)))return false;
    const auto magnitude=bits&0x7fffffffu;
    if(magnitude>=0x7f800000u || (magnitude && bits!=magnitude))return false;
    if(maximum && (id_counts[matched_id]!=1 || !controlled_character_max_health::copy_fields(
            base,game,status,matched_offset,matched_id,*maximum_profile,*maximum,fetch)))return false;
    if(selection && id_counts[matched_id]==1)
        *selection={matched_id,static_cast<std::uint32_t>((matched_offset-profile.party_rows)/party_stride)};
    out=bits;
    return true;
}
}
