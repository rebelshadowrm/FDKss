#pragma once

#include "scene_inventory.h"
#include <immintrin.h>
#include <optional>
#include <span>

namespace controlled_character_max_health {
inline constexpr std::size_t max_chain=64;

inline constexpr application_state::Pin original_bodies[]{
    {0x31adb0,289,"9f583f395a19371e9fe37b960341e44976ea3f9dd31b7328f3ac890568e258be"},
    {0x317fd0,141,"92243d3154e9bbb59349ba6ff193646d765832d8fec8f5f83deb7baf392d94ca"},
    {0x2cf220,128,"3c39fb89b26346bd501b064db99469741acb37e8ba62b722e881a8cc1aa7777f"},
    {0x210b80,100,"1347e5ad94c31ccc520a203f6e06420e7aa622bfb5a2250b42130533e6e6a56a"},
    {0x464620,173,"7568b14769bc8306059ad1a4d1edb18ee73e82616c0b468a7e7906c2b3d01786"},
    {0x465a90,6,"090853f75ad08b81a346b6fce3ce2bb05be8a21603f21bf1bee92f1c46f25293"},
    {0x317d10,181,"1c437dfc9008eb92e22fcc59a67fe2969004f9d9036c79d3da1d830c53a62b94"},
    {0x317df0,211,"f2946bf3490e6b493cbfa2e418dc88762d778c5254d975a8d59f3611b0a45fe2"},
    {0x315c20,416,"2371765a243f205d2deca67dc51f2ac27b767e3e9d9af9e0fa5d59b411ee686e"},
    {0x317ed0,94,"d84e6ff4f9be341d30b01786495f38086f73e2ca792abf2c74f6ff32b03912f2"},
    {0x299ae0,10836,"310872c09a040562a64565cea0dc6a7d885e304def4bdcaf2d74d7a60bd16dbe"},
    {0x29f190,4962,"9b471ef4984286b54de2a17328555de4cd65bb40cc86edc609dbe8439a628090"},
    {0x2a0500,776,"35befd8de5ff0b8b6900447fdb4b2274c50b26ee395c7f77e923a517f619beaf"},
};

inline constexpr application_state::Pin proud_bodies[]{
    {0x381da0,355,"8c6f40570504af99222f040c15edda663064cd500ac6f0694316d71dced4000e"},
    {0x37ef60,148,"a3bf79da02e15e4b186e9254bed9a7b5e86cfbed23b6aa83dc5b1aa40772811c"},
    {0x332ba0,127,"24d79e9823bc30916c462a64953e05ce354be3664cc77bd7edfcf86cdfc5ecab"},
    {0x25bc20,100,"955a5c079cb8ec329797d6f4fc54d77045c43abc4eb4e4af88823767f24d2b4d"},
    {0x4daa20,160,"1ac91efc2c2cad6ba095dc6391d61e606a5e5034186ec1245a3c6358583ed516"},
    {0x4dbe90,6,"090853f75ad08b81a346b6fce3ce2bb05be8a21603f21bf1bee92f1c46f25293"},
    {0x37eb40,186,"796be35211d0ef731bea74a260b2e244e99dc33eba345b299aae6eda44dcf48a"},
    {0x37ec20,211,"785054b3508958fbb059e2fc63ccb61ff5fbf77f01a864ccb1fe481b02860ef9"},
    {0x37ca40,416,"4d1fda1b20f96f030ba0a81846cd38afe6d7f2e0472fa7d578a664f0244fc795"},
    {0x37ed00,94,"54866afc1570ae92b5dcba9b14d41b7db3dd270c45110c6cf5d61109d93dd57d"},
    {0x2f5720,10560,"0001532e8ea1f812b2f053e79f8722131285cb2562214d6fb89a556cdd852060"},
    {0x2fb090,5702,"5b10765f03680fdcb63e100a20e12022ec3aaead149c02cec4f8d96e82dbc6ff"},
    {0x2fc6e0,901,"c598fe251489b0d352914a47e16a46e22ef19f5bf7b9dc4046529e8138395b80"},
};

struct Profile {
    const char *sha256;
    unsigned config_root,config_alias,flag_context,mode_byte,extra_records;
    unsigned flag_getter,constant_getter;
    scene_inventory::Type manager,flag,constant;
    bool capped;
    std::span<const application_state::Pin> bodies;
};

inline constexpr Profile profiles[]{
    {"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",
     0xc0fda8,0xd0bb50,0x243b8,0x1b6df,0x272a8,0x210b80,0x465a90,
     {0xa5a1d0,0xaace70,0xbb58e8,0xaace98,0x1e1380,".?AVCConstantValueMgr@ysX@@"},
     {0xa63b00,0xaba038,0xbbda88,0xab9ff8,0x2cfab0,".?AV?$CFlagObject@$0A@@ysX@@"},
     {0xa6f3b8,0xac4fa0,0xbc7f18,0xac4fc8,0x465a70,".?AVCConstantValueF@CConstantValueMgr@ysX@@"},false,original_bodies},
    {"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",
     0xd2a270,0xe26890,0x24558,0x1ba67,0x274f8,0x25bc20,0x4dbe90,
     {0xb3e800,0xb98340,0xcbc540,0xb98310,0x22a270,".?AVCConstantValueMgr@ysX@@"},
     {0xb49748,0xba74a0,0xcc6388,0xba7488,0x3337c0,".?AV?$CFlagObject@$0A@@ysX@@"},
     {0xb55ef8,0xbb30f0,0xcd1470,0xbb3098,0x4dbe70,".?AVCConstantValueF@CConstantValueMgr@ysX@@"},true,proud_bodies},
};

inline const Profile *select(const char *sha) {
    if(sha)for(const auto &profile:profiles)if(std::strcmp(sha,profile.sha256)==0)return &profile;
    return nullptr;
}

inline bool verify_bodies(std::uintptr_t base,const Profile &profile) {
    for(const auto &pin:profile.bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    return true;
}

template<class Fetch> bool read_flag(std::uintptr_t base,std::uintptr_t context,const Profile &profile,
        bool &enabled,Fetch &fetch) {
    std::uintptr_t slot=0,head=0,node=0;
    unsigned char nil=0;
    if(!scene_inventory::verify_type_fields(base,context,profile.flag,fetch) ||
       !fetch(base,profile.flag.table+8,&slot,sizeof(slot)) || slot!=base+profile.flag_getter ||
       !fetch(context,8,&head,sizeof(head)) || !current_scene::pointer(head) ||
       !fetch(head,0x19,&nil,sizeof(nil)) || nil!=1 || !fetch(head,8,&node,sizeof(node)))return false;
    auto candidate=head;
    for(std::size_t count=0;node!=head;++count) {
        if(count==max_chain || !current_scene::pointer(node))return false;
        std::uint32_t key=0;
        if(!fetch(node,0x19,&nil,sizeof(nil)) || nil!=0 || !fetch(node,0x1c,&key,sizeof(key)))return false;
        if(key>=4)candidate=node;
        if(!fetch(node,key>=4 ? 0 : 0x10,&node,sizeof(node)))return false;
    }
    enabled=false;
    if(candidate!=head) {
        std::uint32_t key=0;
        unsigned char bits=0;
        if(!fetch(candidate,0x1c,&key,sizeof(key)) || !fetch(candidate,0x20,&bits,sizeof(bits)))return false;
        enabled=key==4 && (bits&0x40)!=0;
    }
    return true;
}

inline bool finite(std::uint32_t bits) { return (bits&0x7f800000u)!=0x7f800000u; }

template<class Fetch> bool constant(std::uintptr_t base,std::uintptr_t manager,std::uint32_t key,
        const Profile &profile,std::uint32_t &bits,Fetch &fetch) {
    bits=0;
    std::uintptr_t header=0,buckets=0;
    std::uint64_t mask=0;
    if(!fetch(manager,0x58,&header,sizeof(header)) || !current_scene::pointer(header) ||
       !fetch(manager,0x68,&buckets,sizeof(buckets)) || !current_scene::pointer(buckets) ||
       !fetch(manager,0x80,&mask,sizeof(mask)) || mask>0xfffff || ((mask+1)&mask))return false;
    std::uint64_t hash=0xcbf29ce484222325ull;
    for(unsigned shift=0;shift<32;shift+=8)hash=(hash^((key>>shift)&0xffu))*0x100000001b3ull;
    std::array<std::uintptr_t,2> pair{};
    if(!fetch(buckets,(hash&mask)*sizeof(pair),pair.data(),sizeof(pair)) ||
       !current_scene::pointer(pair[0]) || !current_scene::pointer(pair[1]))return false;
    auto node=pair[1];
    for(std::size_t count=0;node!=header;++count) {
        if(count==max_chain || !current_scene::pointer(node))return false;
        std::uint32_t candidate=0;
        if(!fetch(node,0x10,&candidate,sizeof(candidate)))return false;
        if(candidate==key) {
            std::uintptr_t value=0,slot=0;
            return fetch(node,0x18,&value,sizeof(value)) && current_scene::pointer(value) &&
                   scene_inventory::verify_type_fields(base,value,profile.constant,fetch) &&
                   fetch(base,profile.constant.table+8,&slot,sizeof(slot)) && slot==base+profile.constant_getter &&
                   fetch(value,8,&bits,sizeof(bits)) && finite(bits);
        }
        if(node==pair[0])return true;
        if(!fetch(node,8,&node,sizeof(node)) || node==header)return false;
    }
    return pair[0]==header;
}

// The pinned scalar SSE order preserves the original single-precision steps.
// Restore the thread's floating-point status and control after the arithmetic.
struct Caps {std::uint32_t bonus=0,maximum=0;};
inline std::uint32_t calculate(std::uint32_t stored,std::uint32_t party_base,std::uint32_t status_bonus,
        std::uint32_t party_bonus,std::uint32_t extra_bonus,std::uint32_t scale,
        std::optional<std::int32_t> record_bonus,const std::optional<Caps> &caps) {
    const auto saved=_mm_getcsr();
    _mm_setcsr(saved|0x1f80u);
    const auto scalar=[](std::uint32_t word){return _mm_castsi128_ps(_mm_cvtsi32_si128(static_cast<int>(word)));};
    const auto zero=_mm_setzero_ps();
    auto maximum=_mm_add_ss(_mm_add_ss(scalar(stored),zero),_mm_add_ss(scalar(party_base),zero));
    auto party_sum=_mm_add_ss(scalar(party_bonus),zero);
    if(record_bonus)party_sum=_mm_add_ss(party_sum,_mm_cvtsi32_ss(zero,*record_bonus));
    party_sum=_mm_add_ss(party_sum,scalar(extra_bonus));
    const auto stored_bonus=_mm_add_ss(scalar(status_bonus),zero);
    auto bonus=caps ? _mm_add_ss(stored_bonus,party_sum) : _mm_add_ss(party_sum,stored_bonus);
    if(caps)bonus=_mm_min_ss(bonus,scalar(caps->bonus));
    if(_mm_comigt_ss(bonus,zero))maximum=_mm_add_ss(maximum,_mm_mul_ss(scalar(scale),bonus));
    if(caps)maximum=_mm_min_ss(maximum,scalar(caps->maximum));
    const auto bits=static_cast<std::uint32_t>(_mm_cvtsi128_si32(_mm_castps_si128(maximum)));
    _mm_setcsr(saved);
    return bits;
}

template<class Fetch> bool copy_fields(std::uintptr_t base,std::uintptr_t game,std::uintptr_t status,
        std::size_t party_offset,std::uint32_t id,const Profile &profile,std::uint32_t &out,Fetch &fetch) {
    out=0;
    std::uint32_t kind=0;
    unsigned char mode=0;
    std::uintptr_t config=0,alias=0;
    if((id!=1 && id!=2) || (profile.capped && (!fetch(status,0xc,&kind,sizeof(kind)) || kind!=1)) ||
       !fetch(game,profile.mode_byte,&mode,sizeof(mode)))return false;
    bool alternate=(mode&1)!=0;
    if(!alternate && !read_flag(base,game+profile.flag_context,profile,alternate,fetch))return false;
    // Game constructs the four slots as separate nonpolymorphic allocations.
    std::array<std::uintptr_t,4> records{};
    if(!fetch(game,profile.extra_records,records.data(),sizeof(records)))return false;
    for(auto row=records.begin();row!=records.end();++row) {
        if(*row && (!current_scene::pointer(*row) || std::find(records.begin(),row,*row)!=row))return false;
    }
    std::optional<std::int32_t> record_bonus;
    if(const auto record=records[id-1+2*alternate]) {
        std::int32_t bonus=0;
        if(!fetch(record,0x6c,&bonus,sizeof(bonus)))return false;
        record_bonus=bonus;
    }
    if(!fetch(base,profile.config_root,&config,sizeof(config)) || !current_scene::pointer(config) ||
       !fetch(base,profile.config_alias,&alias,sizeof(alias)) || config!=alias ||
       !scene_inventory::verify_type_fields(base,config,profile.manager,fetch))return false;

    std::uint32_t stored=0,party_base=0,status_bonus=0,party_bonus=0,extra_bonus=0;
    std::uint32_t scale=0;
    if(!fetch(status,0x18,&stored,sizeof(stored)) || !finite(stored) ||
       !fetch(game,party_offset+0xc4,&party_base,sizeof(party_base)) || !finite(party_base) ||
       !fetch(status,0x34,&status_bonus,sizeof(status_bonus)) || !finite(status_bonus) ||
       !fetch(game,party_offset+0xbc,&party_bonus,sizeof(party_bonus)) || !finite(party_bonus) ||
       !fetch(game,party_offset+0x16c,&extra_bonus,sizeof(extra_bonus)) || !finite(extra_bonus) ||
       !constant(base,config,0xfdcfd0e2,profile,scale,fetch))return false;
    std::optional<Caps> caps;
    if(profile.capped) {
        caps.emplace();
        if(!constant(base,config,0x9f8d381e,profile,caps->bonus,fetch) ||
           !constant(base,config,0xa5953853,profile,caps->maximum,fetch))return false;
    }
    const auto bits=calculate(stored,party_base,status_bonus,party_bonus,extra_bonus,scale,record_bonus,caps);
    if(!finite(bits) || ((bits&0x80000000u) && (bits&0x7fffffffu)))return false;
    out=bits;
    return true;
}
}
