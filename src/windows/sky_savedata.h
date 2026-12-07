#pragma once

#include "current_scene.h"
#include "code_integrity.h"

namespace sky_savedata {
struct Profile {
    const char *sha256;
    unsigned root, table, locator, destructor, items, special;
    application_state::Pin item_count_body;
    std::array<application_state::Pin,2> manager_bodies;
    application_state::Pin item_acquisition_body;
};

inline constexpr Profile profiles[] = {
    {"4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf",
     0x8fefc0,0x7fa008,0x83b1a8,0x357200,0x116724,0x1f38e0,
        {0x3b2d00,204,"06d3799a2171df39f21f7103705b532f01a560523b28441efee0307eff523789"}, {{
        {0x357070,389,"ff25a2dccf2b037cfb51a0e930673bfbb8bdcfa78c0d63e2ed0b102f00a946d9"},
        {0x2dd40,292,"6af132c9ef53931fdf7b8fe2e3a9e5ba895c947ebf1027fc789af5d0d2bed187"}}},
        {0x330910,682,"50a9f8fd4bd3e8b37667387ad909f39834a412d3669940ddafd08df204cd897a"}},
    {"d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf",
     0xc60e50,0xb107e0,0xb5dec0,0x4377a0,0x128a4c,0x20b628,
        {0x49af70,204,"0110d7b21a4b2e90e06459ae3cc055b8e1a7e31bb4e51fbd9da0d8eb0594d836"}, {{
        {0x4375e0,445,"1f0f4a4aa7f9569b595507affd7d7ae14e3517f6b08bff9f23ec1ef915b88516"},
        {0x2f8a0,292,"55419ec088e17ae4225c0423794f27a82f9a48224371eb51f14ad3a2bcf74ad8"}}},
        {0x4056b0,682,"459b76d689eaae8b14e8e249b6825457d4809effd4be5f7feeb44a438a4fd65f"}},
};

inline const Profile *select(const char *sha) {
    if(sha)for(const auto &profile:profiles)if(std::strcmp(profile.sha256,sha)==0)return &profile;
    return nullptr;
}

// Read a bounded value twice on the runtime owner. The two observations must
// agree across root and virtual-table checks. No game address leaves this scope.
template<class Value, class Read, class Copy>
bool stable_copy(std::uintptr_t base, const Profile &profile, Value &out, Read read, Copy copy) {
    out = {};
    const auto fetch=[&](std::uintptr_t object,std::size_t offset,void *dest,std::size_t bytes) {
        std::uintptr_t at=0;
        return current_scene::address(object,offset,bytes,at) && current_scene::byte_range(at,bytes) && read(at,dest,bytes);
    };
    std::uintptr_t manager=0;
    const auto same_root=[&] {
        std::uintptr_t again=0;
        return fetch(base,profile.root,&again,sizeof(again)) && again==manager;
    };
    if(!fetch(base,profile.root,&manager,sizeof(manager)))return false;
    if(!manager)return same_root();
    if(!current_scene::pointer(manager))return false;
    const auto matches_type=[&] {
        std::array<std::uintptr_t,2> words{};
        std::uintptr_t table=0;
        return fetch(manager,0,&table,sizeof(table)) && table==base+profile.table &&
               fetch(base,profile.table-8,words.data(),sizeof(words)) &&
               words[0]==base+profile.locator && words[1]==base+profile.destructor;
    };
    Value first{}, second{};
    if (!same_root() || !matches_type() || !copy(manager, fetch, first) ||
        !same_root() || !matches_type() || !copy(manager, fetch, second) ||
        first != second || !same_root() || !matches_type()) return false;
    out = first;
    return true;
}
}
