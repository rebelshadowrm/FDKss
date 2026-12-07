#pragma once
#include "controlled_character.h"
#include <bit>
#include <cmath>

namespace horizon_position {
using Position = std::array<std::uint32_t,3>;
using Rotation = std::array<std::uint32_t,4>;
inline constexpr application_state::Pin position_bodies[]{
    {0x36cac0,34,"bfb74fe70e79149484818fa32d2312bd35bd23427ad661b9d215433766238916"},
    {0x69a9e0,63,"66b3e5b0e6df3594c4e01dc516714a651f5d438cb86fd10ac9fcd6c095eba8c6"},
};
inline constexpr application_state::Pin orientation_bodies[]{
    {0x36caf0,9,"9059f43e7a511aa4646857fabe02f9182c4bf5639fb4881fd7efc09bca98ebac"},
    {0x69aa40,43,"ef3165376ff45d867b04159a7a49f0a340abff5eb258798d519efa8859a5f29f"},
};
inline constexpr application_state::Pin shared_bodies[]{
    {0x67bff0,5,"9e75390b88319a6173004f77bafd6781be7a5a066de6edc258240b4e00e70898"},
    {0x295230,8,"1658d251b0b6cb18dd8ede24529d8292f9e6bee2cbe135848b42f8ff62a143ee"},
    {0x29d900,115,"9f7ee30001756bfb1c67640e91b31939c9152372ba53b2fb24747c288c674005"},
    {0x2ab400,45,"3cd295398d57024a1739c9c9a0ab2b086a39bf2f98402173d6dbb5d3b83e5eb2"},
    {0x6656f0,83,"86904dd337ad230210e19c2930faff65ac721bb3071725bf4fd02a84ec392345"},
    {0x6f11c0,4,"9e0960ab8c5c3b85f5d4d06888aa5125a4c2e5df6b3bb89ef00bd4adf3096a32"},
};

struct Child {
    std::uintptr_t link,model,nodes;
    bool operator==(const Child &) const = default;
};
struct Orientation {
    std::uint32_t yaw=0;
    Rotation rotation{};
    bool operator==(const Orientation &) const = default;
};
static_assert(sizeof(Orientation)==20 && offsetof(Orientation,rotation)==4);

inline bool upright(const Orientation &orientation) {
    const double yaw=std::bit_cast<float>(orientation.yaw);
    const auto q=std::bit_cast<std::array<float,4>>(orientation.rotation);
    if(!std::isfinite(yaw) || std::abs(yaw)>6.283186 || q[0]!=0 || q[2]!=0)return false;
    const double y=std::sin(yaw/2),w=std::cos(yaw/2);
    constexpr double tolerance=0.00001;
    return (std::abs(q[1]-y)<=tolerance && std::abs(q[3]-w)<=tolerance) ||
           (std::abs(q[1]+y)<=tolerance && std::abs(q[3]+w)<=tolerance);
}
struct Snapshot {
    controlled_character::FieldPlayerContext field{};
    Position actor{},shadow{},controller{};
    Rotation rotation{};
    std::uint32_t yaw=0;
    std::array<std::uint32_t,2> pending{};
    std::uint8_t controller_flag=0,rotation_mode=0;
    std::uintptr_t root_model=0,link_storage=0;
    std::vector<Child> children;
    bool operator==(const Snapshot &) const = default;
};

template<class Read> bool inspect(std::uintptr_t base,const current_scene::Profile &scene,
        const controlled_character::FieldPlayerProfile &profile,Snapshot &out,Read &read) {
    Snapshot row{};
    if(!controlled_character::read_field_player_context(base,profile,scene,row.field,read) || !row.field.actor)
        return false;
    const auto fetch=[&](std::uintptr_t from,std::size_t offset,auto &value) {
        std::uintptr_t at=0;
        return current_scene::address(from,offset,sizeof(value),at) && current_scene::byte_range(at,sizeof(value)) &&
               read(at,&value,sizeof(value));
    };
    const auto actor=row.field.actor,controller=row.field.controller;
    std::uintptr_t table=0,linked=0;
    std::uint64_t count=0;
    std::uint8_t refresh_gate=0;
    if(!fetch(actor,0,table) || table!=base+profile.actor_table ||
       !fetch(actor,0xf0,row.actor) || !fetch(actor,0x100,row.shadow) ||
       !fetch(actor,0x120,row.rotation) || !fetch(actor,0x16c,row.rotation_mode) ||
       !fetch(controller,0x428,row.controller) ||
       !fetch(controller,0x438,row.yaw) || !fetch(controller,0x4be,row.controller_flag) ||
       !fetch(actor,0x1990,linked) || linked || !fetch(actor,0x1ff8,row.pending) ||
       !fetch(actor,0x2045,refresh_gate) || refresh_gate!=1 ||
       !fetch(actor,0x2b8,row.root_model) || !current_scene::pointer(row.root_model) ||
       !fetch(actor,0x370,row.link_storage) || !fetch(actor,0x378,count) || count>64 ||
       (count && !current_scene::pointer(row.link_storage))) return false;
    for(std::size_t i=0;i<count;++i) {
        Child child{};
        std::uintptr_t nested=0;
        std::uint64_t nodes=0;
        if(!fetch(row.link_storage,i*sizeof(std::uintptr_t),child.link) || !current_scene::pointer(child.link) ||
           !fetch(child.link,0x58,child.model) || !current_scene::pointer(child.model) ||
           !fetch(child.link,0x68,nested) || nested || !fetch(child.model,0x1a0,child.nodes) ||
           !fetch(child.model,0x1a8,nodes) || nodes) return false;
        row.children.push_back(child);
    }
    out=std::move(row);
    return true;
}

inline bool writable(std::uintptr_t address,std::size_t size) {
    MEMORY_BASIC_INFORMATION region{};
    if(!VirtualQuery(reinterpret_cast<const void *>(address),&region,sizeof(region)) || region.State!=MEM_COMMIT ||
       (region.Protect&(PAGE_GUARD|PAGE_NOACCESS)) || (region.Protect&0xff)!=PAGE_READWRITE) return false;
    const auto start=reinterpret_cast<std::uintptr_t>(region.BaseAddress);
    return address>=start && address-start<=region.RegionSize && size<=region.RegionSize-(address-start);
}

inline const application_state::Pin *changed_body(std::uintptr_t image,std::span<const application_state::Pin> operation=position_bodies) {
    for(const auto &pin:shared_bodies)if(!code_integrity::body(image,pin.rva,pin.size,pin.sha256))return &pin;
    for(const auto &pin:operation)if(!code_integrity::body(image,pin.rva,pin.size,pin.sha256))return &pin;
    return nullptr;
}

using Accessor=std::uintptr_t (__fastcall *)(std::uintptr_t);
using Refresh=void (__fastcall *)(std::uintptr_t,std::uint32_t,std::uint32_t);

inline std::uintptr_t unlinked_transform(std::uintptr_t base,std::uintptr_t actor) {
    const auto transform=reinterpret_cast<Accessor>(base+0x67bff0)(actor);
    return transform==actor+0x70 && !reinterpret_cast<Accessor>(base+0x295230)(actor) ? transform : 0;
}

inline bool submit(std::uintptr_t base,const Snapshot &previous,const Position &replacement) {
    const auto actor=previous.field.actor,controller=previous.field.controller;
    if(!writable(controller+0x428,sizeof(Position)) || !writable(controller+0x4be,1) ||
       !writable(actor+0xf0,0x1c) || !writable(actor+0x1ff8,8)) return false;
    using SetPosition=void (__fastcall *)(std::uintptr_t,const Position *);
    const auto transform=unlinked_transform(base,actor);
    if(!transform)return false;
    reinterpret_cast<SetPosition>(base+0x36cac0)(controller,&replacement);
    reinterpret_cast<SetPosition>(base+0x69a9e0)(transform,&replacement);
    reinterpret_cast<Refresh>(base+0x29d900)(actor,1,1);
    return true;
}

inline bool submit(std::uintptr_t base,const Snapshot &previous,const Orientation &replacement) {
    const auto actor=previous.field.actor,controller=previous.field.controller;
    if(previous.rotation_mode || !writable(controller+0x438,4) || !writable(actor+0x120,16) ||
       !writable(actor+0x16c,1) || !writable(actor+0x1ff8,8))return false;
    const auto transform=unlinked_transform(base,actor);
    if(!transform)return false;
    using SetRotation=void (__fastcall *)(std::uintptr_t,const Rotation *);
    using SetYaw=void (__fastcall *)(std::uintptr_t,float);
    reinterpret_cast<SetRotation>(base+0x69aa40)(transform,&replacement.rotation);
    reinterpret_cast<SetYaw>(base+0x36caf0)(controller,std::bit_cast<float>(replacement.yaw));
    reinterpret_cast<Refresh>(base+0x29d900)(actor,1,1);
    return true;
}
}
