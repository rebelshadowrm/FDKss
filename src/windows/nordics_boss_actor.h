#pragma once

#include "scene_inventory.h"
#include <optional>

namespace nordics_boss_actor {
struct TableEntry { unsigned word, function; };
struct Profile {
    const char *sha256;
    unsigned game_root, setup, status, status_table, condition, condition_table;
    std::array<TableEntry,4> entries;
    std::array<application_state::Pin,12> bodies;
};
inline constexpr Profile profiles[]={
    {"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",
     0xc0fc28,0x71c,0xe98,0xa5ba10,0x17d0,0xa5ba30,
     {{{0xa4d090,0x12fcd0},{0xa4d078,0x12fcf0},{0xa5ba10,0x2f3a0},{0xa5ba38,0x210b80}}},
     {{
        {0x20ac10,817,"5496ee2496683e9c122de13d121b6f5388190c231c52b807db79ff8735126b77"},
        {0x69a120,388,"218df8a9d9565f0799890d476ece8fd9034e727907a17ecc63a75562f561f58b"},
        {0x2b9ff0,127,"5d9f4d95be4a06af34ec32db1247fb8bcf9ed4f10fd31c8a2a8972dd372ba6b2"},
        {0x210b80,100,"1347e5ad94c31ccc520a203f6e06420e7aa622bfb5a2250b42130533e6e6a56a"},
        {0x210bf0,157,"00be05174b3171498e3424ebfe23018e368998cb7fb82d8b994827fb549dc533"},
        {0x211460,28,"ccb31fd78cde717c4da65e00a1bc3ebed031467df4ad2087fe425cef6624eca4"},
        {0x2113f0,104,"adbfc0580fbcb97e80ff1b7336f2c1211c6bca04d6af7937335dd1a139891d2c"},
        {0x1e2c70,5645,"96c7e73843c1c22c6dc85ad97da4088d187fa3ba76127aefc074143d8ac6b2ea"},
        {0x1e6cd0,1038,"ad7a5d82f7112ef8c2f99f384e63ddc87d1b36997fa418fdac183db4ddf2644e"},
        {0x12fcd0,8,"d9dec7f1c985a583adcdef0f0270257ce2d187de033575585025ee310aacb0e6"},
        {0x12fcf0,6,"78262a06c2b16d7b76e088dc19dc1fd6db519bc2ff6897b713199e6dda79973e"},
        {0x2f3a0,3,"e18aacce29affcdddaa5f641ac1ec12552e0fe9d066e6408941b1792818b8619"}
     }}},
    {"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",
     0xd2a0e8,0x7a4,0xf80,0xb40080,0x19c0,0xb400a0,
     {{{0xb30668,0x174f10},{0xb30650,0x174f30},{0xb40080,0x30b20},{0xb400a8,0x25bc20}}},
     {{
        {0x256200,683,"70201a0b671056217fd30cac346cbd41bda51305e62763c14adeda97f3b6dced"},
        {0x74fe50,372,"ec157a53ccbb7d69f8d65642e5234c31d836e8605af44428f6a51dca6a738aec"},
        {0x319bc0,130,"b55204137deb997fe9fedfa0d8d18a5e81c8789ec256ef6c336e5badea7ee430"},
        {0x25bc20,100,"955a5c079cb8ec329797d6f4fc54d77045c43abc4eb4e4af88823767f24d2b4d"},
        {0x25bd20,134,"3fd26e09645c08f37fc6a5b2b81fcba795ae9c79780694b2a69e9cf4066248ca"},
        {0x25c580,28,"ccb31fd78cde717c4da65e00a1bc3ebed031467df4ad2087fe425cef6624eca4"},
        {0x25c510,104,"c9a6508afe6fb262eec5e224cee425ae367f4991753f773346d77a72e706c828"},
        {0x22b4b0,5815,"8467c4a355d22db24edb32eeda47fd005d1dc053150356252830753b5c5d1e53"},
        {0x22fae0,1084,"cf42b98638c48048833c5a252d5e1a890596293eb079bc97c2c872505e93d22c"},
        {0x174f10,8,"7353364e7868b67c96e90b57a24e5ac3e67bf5f65a23b3a3205c15d71a7cf0d0"},
        {0x174f30,6,"78262a06c2b16d7b76e088dc19dc1fd6db519bc2ff6897b713199e6dda79973e"},
        {0x30b20,3,"e18aacce29affcdddaa5f641ac1ec12552e0fe9d066e6408941b1792818b8619"}
     }}}
};

inline const Profile *select(const char *sha) {
    if(sha)for(const auto &profile:profiles)if(std::strcmp(sha,profile.sha256)==0)return &profile;
    return nullptr;
}

template<class Fetch> bool read_candidate(std::uintptr_t base,std::uintptr_t actor,const Profile &profile,Fetch &fetch,
                                         bool &matches) {
    matches=false;
    for(const auto &entry:profile.entries) {
        std::uintptr_t function=0;
        if(!fetch(base,entry.word,&function,sizeof(function)) || function!=base+entry.function)return false;
    }
    std::uintptr_t status=0,table=0,head=0,node=0;
    std::uint8_t setup=0,sentinel=0;
    if(!fetch(actor,profile.status,&status,sizeof(status)) || status!=base+profile.status_table ||
       !fetch(actor,profile.setup,&setup,sizeof(setup)) ||
       !fetch(actor,profile.condition,&table,sizeof(table)) || table!=base+profile.condition_table ||
       !fetch(actor,profile.condition+8,&head,sizeof(head)) || !current_scene::pointer(head) ||
       !fetch(head,0x19,&sentinel,sizeof(sentinel)) || sentinel!=1 ||
       !fetch(head,8,&node,sizeof(node)))return false;
    // Condition 0x35 uses group 6 and bit 5 in the lower-bound tree entry.
    std::uintptr_t lower=0;
    std::uint32_t lower_key=0;
    for(std::size_t depth=0;node!=head;++depth) {
        std::uint32_t key=0;
        if(depth==96 || !current_scene::pointer(node) ||
           !fetch(node,0x19,&sentinel,sizeof(sentinel)) || sentinel ||
           !fetch(node,0x1c,&key,sizeof(key)))return false;
        if(key>=6) {
            lower=node;
            lower_key=key;
        }
        if(!fetch(node,key>=6 ? 0 : 0x10,&node,sizeof(node)))return false;
    }
    if(lower && lower_key==6) {
        std::uint8_t bits=0;
        if(!fetch(lower,0x20,&bits,sizeof(bits)))return false;
        matches=setup!=0 && (bits&0x20)!=0;
    }
    return true;
}

template<class Reader> bool copy_fields(std::uintptr_t base,const Profile &profile,
        const current_scene::Profile &root,const scene_inventory::Profile &inventory,Reader &&read,
        std::optional<bool> &out) {
    out.reset();
    bool present=false;
    auto actor_copy=[&](std::uintptr_t actor,std::string_view name,auto &fetch,std::uint32_t) {
        if(name!=".?AVCEnemyActor@ysX@@")return true;
        bool candidate=false;
        if(!read_candidate(base,actor,profile,fetch,candidate))return false;
        present=present || candidate;
        return true;
    };
    scene_inventory::Snapshot snapshot{};
    if(!scene_inventory::copy_fields_with_actors(base,root,inventory,snapshot,read,actor_copy,true,nullptr,false,
            scene_inventory::GroupCopy::actors,profile.game_root))return false;
    if(snapshot.available)out=present;
    return true;
}

inline bool copy(std::uintptr_t base,DWORD owner,const Profile &profile,std::optional<bool> &out) {
    out.reset();
    const auto *root=current_scene::select(profile.sha256);
    const auto *inventory=scene_inventory::select(profile.sha256);
    if(!root || !inventory || !inventory->groups || !owner || owner!=GetCurrentThreadId())return false;
    current_scene::Snapshot before{},after{};
    if(!current_scene::copy(base,owner,profile.sha256,before))return false;
    const auto verified=[&](const auto &pins) {
        return std::all_of(pins.begin(),pins.end(),[&](const auto &pin) {
            return code_integrity::body(base,pin.rva,pin.size,pin.sha256);
        });
    };
    if(!verified(profile.bodies) || !verified(inventory->bodies) || !verified(inventory->groups->bodies) ||
       !verified(inventory->groups->member_bodies))return false;
    std::optional<bool> value;
    if(!copy_fields(base,profile,*root,*inventory,application_state::read,value) ||
       !current_scene::copy(base,owner,profile.sha256,after) ||
       before.available!=after.available || before.available!=value.has_value() || before.value!=after.value)return false;
    out=value;
    return true;
}
}
