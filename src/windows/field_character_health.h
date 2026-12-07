#pragma once

#include "current_scene.h"

#include <array>
#include <cstdint>
#include <cstring>
#include <optional>
#include <span>

namespace field_character_health {
struct StatusTable {
    unsigned manager_slot,rows_offset,row_size,row_count;
};
inline constexpr char horizon_sha[]="d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b";
inline constexpr char daybreak1_sha[]="089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a";
inline constexpr char daybreak2_sha[]="2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27";
inline constexpr StatusTable horizon_table{0xd60250,0x196ec0,0x4e4,100};
inline constexpr application_state::Pin horizon_bodies[]={
    {0xc3d80,349,"13298566408bbc6abab1ab141501b9f63f78d601db7bfc92b306078051fe4322"},
    {0x290370,1745,"c0aca4c34e2be6a89d9eb64da520d930ae3aeda031e73da6db47235fce5cea02"},
    {0x290ca0,210,"fca69cfc0b08ca9914b4d650bfc5c8268e4364125c7e8aa91db2b20354c9ac08"},
    {0xf8440,370,"bc9109db79a52d407185df996ddb911c75802d7e53c9c85c10365946ed729b9f"},
    {0x28aa80,1901,"efdd62557d90b92bb13866abcfae2740e9de2d08e79e54e311d6d7bdf2f79b56"},
    {0x4eba80,159,"72e953d2c6a174500a0f444cafe6a376a3d365495655cd760a835a998a1847c7"},
    {0x103aa0,4,"92ca7142687bd5513bea360e328ca1c00c3c3a9b71ffdda7bfc2407de7693978"},
    {0x118fa0,3,"19d200194d49b34530548575f37a1bb4203ee60f18d42f0084e86b7a8c899faa"},
    {0x1198a0,5,"f7cc2696d6f93b91c6d7e600e7d6ab0b3d0b21f85b88c098a59e32df4c430652"},
    {0x293b60,8,"43799b688285c892592d4b88a9cc63e3192ba2b4f750f6352992a9378987ffd1"},
};
inline constexpr application_state::Pin horizon_resource_bodies[]={
    {0x60bde0,1371,"ceb195f71b2a4a688daf54f08ce431b32ea926bdacdbbe0abf910ece2b45b1c8"},
    {0x60a0a0,1482,"771fa9ccf88b4816f54b64187fe440e0db988f9badacfaa67028c5d7da63abae"},
};
inline constexpr application_state::Pin daybreak1_bodies[]={
    {0x2ebb40,168,"8be25ab3bc6df74688d8c2278ef0c80e70966a9e5ae4e2c4800fe0b06fd3f967"},
    {0x3c14d0,830,"61efaf7a76227888bcf3a08551bed2f9b5cfadca526e88add7e05d7a7fe83bdc"},
    {0xb9020,549,"223980ecacf99fe3acb1f1538fd2864bf58e08b13ce3a98ed4566e326f7761d8"},
    {0x1aa730,1978,"730ef529e93c70b485eddc91d60bd3e38c3befc2f3393ce079e7bac5cd720eda"},
    {0x1b7980,609,"2eadefdc789ad541e17eba4b8616a4507e703801b38574c133dce74cd794e54d"},
    {0x2e4510,510,"ecb6ab2b62cf492dff91b50263b787289e4ffd29bfc3ec8c529447703f486f78"},
    {0x344e0,783,"10f8f84ec25ce3bce52659013dc1e49410fb6cd91c92456973ec53cf5029d031"},
    {0x9fad0,347,"a0a31bab7b65f3e79eb3ea2241c00424149813d1965e2f1132d8a719a2c4f549"},
    {0x1e5050,770,"aa47268fa3010c2fa43942bebe1136f528254f75eac05c54f0785871bf02a299"},
};
inline constexpr application_state::Pin daybreak1_resource_bodies[]={
    {0x3c0b60,912,"70375ebddd8857056e2c9e073fb50c36fae74b72695de7e69ddacae161653c5d"},
    {0x3c0ef0,157,"1e26829c73480a3f849c890c062d07ccb4bf22451ea3f28404518fa41172bbf0"},
    {0x3c1e40,448,"dab1e8b503e1bcb5d8e1b00ddee30083e6385ee1e12c78541e814613ae99b712"},
};
inline constexpr application_state::Pin daybreak2_bodies[]={
    {0x42de80,238,"d67ad6fbef5aceee477f7707033c85629410ab71c2779b0ee47bd726951ba01e"},
    {0x545290,839,"7d77056e8b5ebc131bbf2e002bf686b02e4580bb7a06c4ce2fcb316adf95aa9f"},
    {0x286160,239,"756e989b60f9308ae50f2c8f4da87552c2b74a3c3bec5d02f6acc4b5573d54ef"},
    {0x212f70,2066,"ef3870f978b4a8735c6c6b7194ab55bdbc9aca22009314794a4bd53bc3282347"},
    {0x32150,943,"4379f02be72b9d3e9a8dd22706acf89db755faf8e306e57ed68fe61c20ce9c5d"},
    {0x35630,547,"a35810b976c66c3228d95216fa74f1872fe2710dc8fe0479436240e324cf92ad"},
};
inline constexpr application_state::Pin daybreak2_resource_bodies[]={
    {0xc0b30,1179,"9cd8077f5738cc6b4c720b17244d036072f1e53ff76be0fa90c064dcfff055c0"},
    {0x54497b,901,"883afd85a326f508ee5a444f30071444129c1a35096ef017069e6db69eac4dbb"},
    {0x544d00,147,"5dd860cb37b42a6b293cf1ed22832e17feee3c913b201ee27945c7c4e78d0464"},
    {0x545c10,496,"018cf74397b0b2829fa9a4dd44d649eb0a0445cf737bcc64a0cffdc3fc81556f"},
};

struct DirectStatusProfile {
    const char *sha256;
    StatusTable table;
    unsigned manager_table,actor_key,idle_mutex;
    std::span<const application_state::Pin> bodies;
};
inline constexpr DirectStatusProfile direct_profiles[]={
    {daybreak1_sha,
        {0x90d510,0x9bcec,0x3e8,100},0x7d50e0,0x1b0,0x4b0e00,daybreak1_bodies},
    {daybreak2_sha,
        {0xa7e458,0x1771cc,0x46c,100},0x932f50,0x1a8,0,daybreak2_bodies},
};
inline const DirectStatusProfile *select_direct(const char *build) {
    if(build)for(const auto &profile:direct_profiles)if(std::strcmp(build,profile.sha256)==0)return &profile;
    return nullptr;
}

struct Values {
    std::int32_t current=0,maximum=0;
    bool operator==(const Values &) const = default;
};
static_assert(sizeof(Values)==8);
struct Resources {
    Values hp, ep, cp;
    std::uint32_t status_key=0,row_index=0;
    bool operator==(const Resources &) const = default;
};

struct ResourceProfile {
    const char *sha256;
    unsigned ep_offset,cp_offset;
    std::span<const application_state::Pin> bodies;
};
inline constexpr ResourceProfile resource_profiles[]={
    {horizon_sha,0x18,0x20,horizon_resource_bodies},
    {daybreak1_sha,0x14,0x1c,daybreak1_resource_bodies},
    {daybreak2_sha,0x14,0x1c,daybreak2_resource_bodies},
};
inline const ResourceProfile *select_resources(const char *build) {
    if(build)for(const auto &profile:resource_profiles)if(std::strcmp(build,profile.sha256)==0)return &profile;
    return nullptr;
}

inline bool verify_resource_bodies(std::uintptr_t base,const char *build) {
    const auto *layout=select_resources(build);
    if(!layout)return false;
    for(const auto &pin:layout->bodies)
        if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    return true;
}

inline std::span<const application_state::Pin> select(const char *build) {
    if(build && std::strcmp(build,horizon_sha)==0)return horizon_bodies;
    if(const auto *profile=select_direct(build))return profile->bodies;
    return {};
}

inline bool verify_bodies(std::uintptr_t base,const char *build) {
    const auto bodies=select(build);
    if(bodies.empty())return false;
    for(const auto &pin:bodies)if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    return true;
}

inline bool row_range(std::uintptr_t manager,const StatusTable &table,std::uintptr_t &rows) {
    const auto size=table.row_size*table.row_count;
    return current_scene::pointer(manager) && current_scene::address(manager,table.rows_offset,size,rows) &&
           current_scene::byte_range(rows,size);
}

template<class Fetch> bool copy_values(std::uintptr_t payload,bool maximum,std::optional<Values> &out,Fetch &fetch) {
    Values values{};
    if(!fetch(payload,0x0c,&values,maximum ? sizeof(values) : sizeof(values.current)) || values.current<0 || values.maximum<0)
        return false;
    out=values;
    return true;
}

struct StatusRow {
    std::uintptr_t manager=0,payload=0;
    std::uint32_t status_key=0,row_index=0;
    bool operator==(const StatusRow &) const = default;
};
template<class Fetch> bool horizon_status_row(std::uintptr_t base,std::uintptr_t actor,StatusRow &row,Fetch &fetch) {
    const auto &table=horizon_table;
    std::uintptr_t wrapper=0,manager=0,payload=0,linked_actor=0,rows=0;
    if(!fetch(actor,0x19a8,&wrapper,sizeof(wrapper)))return false;
    if(!wrapper)return true;
    if(!current_scene::pointer(wrapper) || !fetch(wrapper,0x560,&linked_actor,sizeof(linked_actor)) || linked_actor!=actor ||
       !fetch(wrapper,0,&payload,sizeof(payload)) || !fetch(base,table.manager_slot,&manager,sizeof(manager)))return false;
    if(!payload || !manager)return true;
    // The original resolver can return an odd row, which has four-byte alignment.
    if(!row_range(manager,table,rows) || payload<rows || payload-rows>=table.row_size*table.row_count ||
       (payload-rows)%table.row_size!=0)return false;
    std::uint32_t actor_id=0,status_id=0;
    if(!fetch(actor,0x1a8,&actor_id,sizeof(actor_id)) || !fetch(payload,0,&status_id,sizeof(status_id)) ||
       status_id!=actor_id || status_id==0xffff)return false;
    row={manager,payload,status_id,static_cast<std::uint32_t>((payload-rows)/table.row_size)};
    return true;
}

template<class Fetch> bool copy_horizon(std::uintptr_t base,std::uintptr_t actor,bool maximum,std::optional<Values> &out,Fetch &fetch) {
    StatusRow row;
    return horizon_status_row(base,actor,row,fetch) && (!row.payload || copy_values(row.payload,maximum,out,fetch));
}

template<class Fetch> bool direct_status_row(std::uintptr_t base,const DirectStatusProfile &profile,std::uintptr_t actor,
        StatusRow &row,Fetch &fetch) {
    const auto &table=profile.table;
    std::uintptr_t manager=0,vtable=0,rows=0;
    if(!fetch(base,table.manager_slot,&manager,sizeof(manager)))return false;
    if(!manager)return true;
    std::uint32_t actor_id=0;
    if(!row_range(manager,table,rows) || !fetch(manager,0,&vtable,sizeof(vtable)) || vtable!=base+profile.manager_table ||
       !fetch(actor,profile.actor_key,&actor_id,sizeof(actor_id)) || actor_id==0xffff)return false;
    // Daybreak I's original resolver synchronizes on the save manager. Track the
    // idle words with the row so an observed lock transition invalidates the copy.
    if(profile.idle_mutex) {
        std::array<std::int32_t,2> mutex{};
        if(!fetch(manager,profile.idle_mutex,&mutex,sizeof(mutex)) || mutex!=std::array<std::int32_t,2>{-1,0})return false;
    }
    for(unsigned i=0;i<table.row_count;++i) {
        const auto payload=rows+i*table.row_size;
        std::uint32_t status_id=0;
        if(!fetch(payload,0,&status_id,sizeof(status_id)))return false;
        if(status_id==actor_id) {
            row={manager,payload,status_id,i};
            return true;
        }
    }
    // Daybreak II can also resolve a data-table alias with a different stored key.
    return false;
}

template<class Fetch> bool copy_resources(std::uintptr_t base,const char *build,std::uintptr_t actor,
        std::optional<Resources> &out,Fetch &fetch,StatusRow *source=nullptr) {
    out.reset();
    if(source)*source={};
    const auto *layout=select_resources(build);
    if(!layout)return false;
    StatusRow row;
    const auto *direct=select_direct(build);
    if(direct) {
        if(!direct_status_row(base,*direct,actor,row,fetch))return false;
    } else {
        if(!horizon_status_row(base,actor,row,fetch))return false;
        constexpr unsigned savedata_manager_table=0xb50be8;
        std::uintptr_t table=0;
        if(row.payload && (!fetch(row.manager,0,&table,sizeof(table)) || table!=base+savedata_manager_table))return false;
    }
    if(!row.payload)return true;
    Resources values{};
    if(!fetch(row.payload,0x0c,&values.hp,sizeof(values.hp)) ||
       !fetch(row.payload,layout->ep_offset,&values.ep,sizeof(values.ep)) ||
       !fetch(row.payload,layout->cp_offset,&values.cp,sizeof(values.cp)))return false;
    for(const auto &pair:{values.hp,values.ep,values.cp})
        if(pair.current<0 || pair.maximum<pair.current)return false;
    values.status_key=row.status_key;
    values.row_index=row.row_index;
    out=values;
    if(source)*source=row;
    return true;
}

template<class Fetch> bool copy(std::uintptr_t base,const char *build,std::uintptr_t actor,bool maximum,
        std::optional<Values> &out,Fetch &fetch) {
    out.reset();
    if(build && std::strcmp(build,horizon_sha)==0)return copy_horizon(base,actor,maximum,out,fetch);
    if(const auto *direct=select_direct(build)) {
        StatusRow row;
        return direct_status_row(base,*direct,actor,row,fetch) && (!row.payload || copy_values(row.payload,maximum,out,fetch));
    }
    return false;
}
}
