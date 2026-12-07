#pragma once

#include "controlled_character_health.h"

namespace enemy_actor_health {
inline constexpr char class_name[]=".?AVCEnemyActor@ysX@@";

struct Profile {
    unsigned actor_table;
    std::array<application_state::Pin,5> bodies;
};

inline constexpr Profile profiles[]{
    {0xa4d058,{{
        {0x129a30,873,"39debaccd41583a15792a3a27045974c4d0748d1d3f3230972657826c02416f7"},
        {0x129de0,394,"7faca03e9a8b04b4549ebf39b78814d18ba027992ceef41c313ee714c73deb3f"},
        {0x20fb60,415,"3b695965e8ea2cca0924cddd5a4c3133ffb86bb76e023ae73628fec5f01f4511"},
        {0x31ce40,100,"048b672801b8761e9e29cfd2af4a5ca97ef06d51d897dbce79a78958e51c8161"},
        {0x1fb2f0,1736,"9489826dd41482500def14ae45c4b5f232964626ff5837dac0c9c959ccbc3e41"},
    }}},
    {0xb30640,{{
        {0x16e550,873,"e23b150f649407b116e37848efd1500bfbc4b6ce262b2c9a628155ee9106c9cd"},
        {0x16e900,409,"2d445c733fb88557f66505cb1a9d926cb8d2ed068146627443eec11fbc88dcce"},
        {0x382a20,500,"c54ae82e9d0608c4f03fbd2be63ce0dd11752760c03389d4ea9b5cb4fd308519"},
        {0x384310,100,"5b2eb5bde8e8477d9c93f20e831fbbc41d2a6a618f6e1196f32440bec5c988d8"},
        {0x245950,1820,"73510ea3e0cff9a3f9265844fe77b34245d452b3a785bce0c97c45f331ee0e60"},
    }}},
};

inline const Profile *select(const char *sha) {
    const auto *status=controlled_character_health::select(sha);
    if(status==&controlled_character_health::profiles[0])return &profiles[0];
    if(status==&controlled_character_health::profiles[1])return &profiles[1];
    return nullptr;
}

inline bool verify_bodies(std::uintptr_t base,const Profile &profile,const controlled_character_health::Profile &status) {
    for(const auto &pin:profile.bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    return controlled_character_health::verify_bodies(base,status);
}

struct Values {std::uint32_t current_bits=0,base_maximum_bits=0;};
static_assert(sizeof(Values)==8);

// The Scene traversal verifies the exact Actor type and rechecks every read.
template<class Fetch> bool copy(std::uintptr_t base,std::uintptr_t actor,const char *sha,
        std::optional<Values> &out,Fetch &fetch) {
    out.reset();
    const auto *profile=select(sha);
    const auto *layout=controlled_character_health::select(sha);
    if(!profile || !layout)return false;
    std::uintptr_t table=0,status=0,drop=0;
    std::array<std::uintptr_t,2> getters{};
    unsigned char owned=0;
    if(!fetch(actor,0,&table,sizeof(table)) || table!=base+profile->actor_table ||
       !fetch(base,profile->actor_table+layout->getter_slot*8,getters.data(),sizeof(getters)) ||
       getters!=std::array<std::uintptr_t,2>{base+layout->getter,base+layout->allocate} ||
       !fetch(base,profile->actor_table+layout->drop_slot*8,&drop,sizeof(drop)) || drop!=base+layout->drop ||
       !fetch(actor,layout->status_link,&status,sizeof(status)) ||
       !fetch(actor,layout->ownership_flag,&owned,sizeof(owned)) || owned>1)return false;
    if(!owned || !status)return true;
    Values values{};
    if(!current_scene::pointer(status) || !scene_inventory::verify_type_fields(base,status,layout->status,fetch) ||
       !fetch(status,controlled_character_health::current_hp,&values,sizeof(values)) ||
       !controlled_character_max_health::finite(values.current_bits) ||
       !controlled_character_max_health::finite(values.base_maximum_bits) ||
       (values.base_maximum_bits>0x80000000u))return false;
    out=values;
    return true;
}
}
