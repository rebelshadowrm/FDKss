#pragma once
#include "scene_loads.h"

// Fresh, bounded copies of the currently stored field Scene identifier. Original
// constructors, writers and teardown paths are pinned independently per build.
// Deletion precedes root/link clearing; identifier writes precede loader success.
// Owner-thread execution and rereads detect observed changes, not lifetime,
// synchronization or same-address reuse. No receiver is retained or exposed.
namespace current_scene {
enum class Representation {inline_ascii,indirect_small};
struct Profile {
    const char *sha256;
    const char *kind;
    unsigned root, manager_table, scene_link, scene_table, value_offset, capacity;
    std::array<application_state::Pin,15> bodies;
    bool self_link=true;
    Representation representation=Representation::inline_ascii;
};
inline constexpr Profile profiles[] = {
    {"3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610", "path",
     0xb6dcb8,0xa1bdf0,0x198,0xa1da58,0x54,0x100, {{
        {0x3e650,13669,"511302b24464ae03e39d3459825a88ebc3d1e38a67edd17bb0c47153a093e04b"},
        {0x41c20,979,"02f71c267d412e6ae9f91f08942f8d5bebeb5d90b312c388bbeac8a743965076"},
        {0x1a3330,2155,"c2bf325afb19989c066c1f481f63a3178b96b0bd6dd948a0fdf82f887e9aedab"},
        {0x1a3c10,505,"9b46cff0a51656b88dd00a1cb4a28e536d2065ba57beb1f4a144711bc8941775"},
        {0x1a47e0,2022,"9a816a51458708755d5f4685b0991f37831c991fdb030e3f5d6d876453dae74c"},
        {0x1d27e0,845,"45fb7e28924137ab10e4be4b62bd9fd2e8297542fb7952bedba8b4d52f542d44"},
        {0x1d2c10,361,"d052e830edafd76d883f08713adfa6baf4023bf46b3e4b6b054007763d22b58d"},
        {0x508180,1227,"7e8da2d1e26406af765bfdbac26b28e08b73bb06e59467af449688d2040c11be"},
        {0x508bc0,737,"fe469d29672d0e51094b1396069bf37cf020e0a0da3550e6497c55a16cc5d6f0"},
        {0x1d3180,116,"cf9971f175cfc70a79faa2629590c04257abc2527d938983e64479a1ba18b50c"},
        {0x1a3ba0,110,"53a659ff1613b3cb00d0aec0f8671cc0d822845aa7829e3d4e1969a8e8ddd377"},
        {0x5086c0,641,"bbf35b683d9c5b1b5002b6704ffd42ed3fc0d036fbd540c7e132a1e18d51d4e9"},
        {0x88970,96,"45d895b3361da023efcbcb7c4f903982298ec7111490e970729e04f696fd4fc7"},
        {0x7986e0,354,"86eb27c27f85716d8e1b29deda37aeba2c73ecf10425cfc2d4eb8a1aa59ef5de"},
        {0x798844,336,"e81cc21f1fc0655eee742715b1b853aac2b5fc24bb0b2d1ee856f8d5cba58f4c"}}}},
    {"d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b", "name",
     0xd600b8,0xb3aac8,0x148,0xb3e3b8,0x8,0x20, {{
        {0x69b930,831,"21876669f8b276c8405950b1f26920f16718739bea472fe8505ff8ba9778b562"},
        {0x67c90,6853,"4793a8f8fefc4e9811956f9658285d9ddc95ab112dc484adbb3e9ee5286308c9"},
        {0x325a40,2159,"20a3f50b556cf0c815c0ee052f9f14d3618d8341981d1f8db8b2245469c211c8"},
        {0x370b00,689,"da39314ab592ded474b8f30e2f36e15cb57ae055471ae8bf12993272f857dc98"},
        {0x69c480,1021,"72bfbd60ba134f9b353b9221a828accfb6c33a396c868be6e105ae220d29cb0e"},
        {0x32b7b0,1361,"5d38f4b35bf3760814aede941d53a9b7e307e33253785612579c2f0614037f4f"},
        {0x3266d0,871,"6a952603cd7b3ff2570b238a7b294a5be47bbe32ef2048b9444003e98736f7e2"},
        {0x370f30,393,"13deaad7c5f8619f0d098a358e25504997f6eed88647c7e35924390c72d44325"},
        {0x371ca0,277,"c386778e95c4a233d5306626f8a2a6edb3c165f4de5a4dfebc391a9eef4b9352"},
        {0x66a20,944,"8dd4a818eb8e5068ea8a5e3d8ed2b8ac57758371dff22dc6c6ec9367164e5c4a"},
        {0x69d370,307,"bba89a4f0f2a1990a11ad5f9248d412576902718ced3bad13d4be8c6906952a3"},
        {0x69ca90,420,"c5e392018d620cd3a264508a521b9ad84c5ae221fd7083612c6ce5eab52bd03c"},
        {0x3271d0,52,"05535799ae05897680f427579c9ad4f44ca5d9912aa33bfa2666f5ed849656e1"}}}},
    {"089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a", "name",
     0x90d4b8,0x7cca48,0xe8,0x7cec50,0x8,0x20, {{
        {0x31d50,7015,"14da916a6e067590980768eb101debc5adf8f022a3e1d9b35ceb54b98d539fea"},
        {0x338c0,1019,"4ccf8b2dc3b74731cec4dc65970dd79e7eb0f2fe819af831f33093838e773822"},
        {0x207610,1832,"650f6e7ef0a7686540f0f12df29a2c59ae84050c15fd14fd3fc97375577a7775"},
        {0x207d40,52,"704131880df6aa019056805cc5e5788fd60f61e05940e8c82dbc76f5770db73f"},
        {0x207d80,669,"9be0d4c37677f8ab4c1e9c4ac01800d47937ea17def626586335715074a0fa95"},
        {0x208780,1124,"b8c35d5b8ac7fdeb7f7ad01746dd9891c848566a94c12cc280652c0bfe167738"},
        {0x238310,1297,"51a7278622adff200f4fce43c6ee30e0674f0923b5f46873416946e3aa8fd216"},
        {0x2388f0,267,"07bd65bd871c58e4b753b6e58641dfc53581c61af7029c0bac007e863a532baa"},
        {0x40aa40,512,"4d00c4c257f6c025b397967b64ab3f33e5f824949901d6da2a0ce689c096886f"},
        {0x238c40,239,"d26cf4ee7da852a9da3829613a1070e9654d39b85ecdf775bada60d7d5e7d3c7"},
        {0x40ae10,632,"7ddacd4f4420f2d6dcd764d3067e4e85363fc6714aaafa4dca960249c9abc901"},
        {0x40a6b0,834,"117924b647623dda2a557a52aeac90606729dedbec0389ac46eb773ffb03925e"},
        {0x2ccc0,87,"eb4b32712c3a6558f4722b13cdd22cfb42be582053388c722df9d3ca6b44430e"},
        {0x412610,859,"eef9f5f60f31bf1a5316efb5d83ab9f93748277a670edf433d451e9ae90d59bf"},
        {0x238ab0,390,"e33fc89eadad751204f2582932566c5147bf01151f7fc6d5b655f17a747950d9"}}}},
    {"2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27", "name",
     0xa7e3f0,0x9246f8,0x128,0x926ea0,0x8,0x20, {{
        {0x30240,7902,"5a4e4c43f91fbaf76d75a8bd4d4aae26641fe629c7b05e5e9db67207dd6a6936"},
        {0x32150,943,"4379f02be72b9d3e9a8dd22706acf89db755faf8e306e57ed68fe61c20ce9c5d"},
        {0x28d190,2093,"cb6f28f240e03b2e276ea5b66c3e045459248625c45456a1c7b51b03a054293b"},
        {0x28d9c0,52,"d9c8807b705b0e203888e5a50372a91d38918250d2c69f04269380ff3e171e56"},
        {0x28da00,787,"169a72a00e5d2501a2b82cb8b3faf3b8e6571d7d2bdd6a2d80b6a8c6b7a7fc9b"},
        {0x28e7b0,1846,"e989c1afc5e7b90d1ac0333973d4ca36160f6cbda5f0e81970fd15b65599308e"},
        {0x2d5230,697,"5ced8c84dec509f261854583c6373b8608d1d097c9c67ff4b31a1f64b06e7eae"},
        {0x2d55c0,281,"8ecd3326a564430f74e79c7ebdabdf6b6b3f61c3fad0fd45b7cc99b29af83232"},
        {0x599be0,443,"10da50043c0e9c028ae57599d3cdd726e42008bfd40b7668f2348993eef93792"},
        {0x2d5870,115,"5784b106677ac95a033becbe798fbc9766dee950149fe632d740c8de4bbd5784"},
        {0x599f70,574,"83c2ef10f86822035c12961577824ac109da57f745c0fcab11c262f283630911"},
        {0x599870,803,"d0a3660322eab3c3fe610907970aa7bc9ce67a048e21ee1f49bf9cb7a5d6709c"},
        {0x2e430,89,"77f4e39bb2d2f83c53e20440614cf77c8181883f17380f2e9c12ddb64883b482"},
        {0x5a1a50,881,"845f922f4d1b884107bd2d800d3e0e52b6b16f410698c6cea1cf46cc264bf58e"},
        {0x2d56e0,392,"aaec3847cf0163d2a225ee8f1a63930e28629aa4ed28dde9e54cb8320328549c"}}}},
    {"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246", "path",
     0xc0fdb8,0xa5a590,0x480,0xa65be8,0x718,0x100, {{
        {0x1c8c20,17308,"99b3875d22f12ffa749846e2d75713f6a90d8380663cc07911024e578772c5ff"},
        {0x1cd9c0,1253,"c2a09027ae00594c39c0afef34fc370ceacb00e0aa433968312c94f004ddfeed"},
        {0x1c88d0,52,"982d358c2ad2ca1d8d64decdcec92c0e13643a900967406c35ff1e7887891b16"},
        {0x1c8a40,299,"f8821cb46190fdd38880b47ca987e0bfd9102ad9010f57896913bda7b9332be8"},
        {0x2fce90,617,"262e49ee1223d7e58c0c1860e0f72413e0ee20bfbf27ac03c1b81b2eb96c2d31"},
        {0x2fd100,382,"a2f8dc5f4b219f3abf079f7badafd17e81623959437b8d930b1d5cf9695ccc1a"},
        {0x2fd6d0,507,"8a9c5195785bdae84619fe86c6cf66cead60c0483a2c90bf13e5da1c05df3fb9"},
        {0x41fc0,113,"55791f5382e1e3f6861f689c3475d75e14d436946f473f22abdf82ce987c648f"},
        {0x397e0,173,"a89162c957ae4c8b093a63b65dcd8bd8bfd45b5b3c9ccc68c42e4f1b3bea7a10"},
        {0x6990a0,1210,"5150abe7ddd66d37950bba0a67301a9d6d1e15d1332ed58640f6bf8587bec72f"},
        {0x6995a0,429,"b765e926b86974c8a0ce08517382b7a69ae15bc43fbd9f29c82c0d3aa37519ef"},
        {0x298580,521,"b05101f45d6c8e0cbe72d5d8013f93ad4b1cc0a9ff9f1b766a1da9ebdde3ebb9"},
        {0x2a3770,7725,"266e774e43a455b5a263d59996a4afe7b371f50413593f135efba7d5ee1fe710"},
        {0x1c8280,1612,"d736d2f88b278d53745d3bb2903f00814637c4cc2c67b33a99dec9d2b919aa06"},
        {0x69ea40,4499,"62929bf75a6bc0aa391ad94515846a41af9d3e083099cb66eadb6a85c48bf313"}}}, false, Representation::indirect_small},
    {"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e", "path",
     0xd2a280,0xb3ebf0,0x480,0xb4bcb8,0x710,0x100, {{
        {0x21f980,17594,"90cfbd500f21c4138cb9baebc5d684da5fddf8326e95d1a92e2a9bf4a96fe54f"},
        {0x224260,1384,"4424c2995e0281d3c9cbf5cee51ec9ffcc741c76e4fe5206ab3eabfb3a35d329"},
        {0x21f670,52,"6302969daf168ac8d34c3aead80ea38705804febf5ea8c1c18b560c6810ed64a"},
        {0x21f7f0,385,"420c0fa44b49645ffc8438b13f5ce566195393e089c54f0cbfe8eecd99c138c3"},
        {0x363980,1008,"18c94827b7680944883d9aee4787346230429f135a1344fb8363f23c6e133d5e"},
        {0x363d70,52,"c01a8525ad81412860af24a8b74d6fe6ebf6d9e5f9c1bda47b3d26a173f1787b"},
        {0x363fb0,440,"a013de3b19506067cf06b46d98e5b0698e7960dfe4b137868ac24dd9e70e93e7"},
        {0x364470,537,"6aa79e4814624b7a0c7630c1ea4b6a78e1a75fc0c826769749fb2bf71d4802bf"},
        {0x455c0,113,"124d73afa8cae7fb6d2ae10a4cd8e4c5d27eb26336fb9a24772086e42ce13e9b"},
        {0x3c580,173,"572159309bb665659f7cb90b59103c18ec8b9bd24b0a1339ea32d7c981839f93"},
        {0x74ef10,996,"1bdb0500f39de2f5c54f8953b984daf63ab255a20068efa947312827eeccfc45"},
        {0x74f340,451,"15b5909f4517902e9f9c97ccd4c624e9b5551c2364180c25314174fc126bb0dc"},
        {0x2f4130,578,"71b619d51345490dde73f6bb680888e611edc4ad1aa6bcf3b01f78267c07b305"},
        {0x300340,8644,"b7bf6d8f61624a5391595c0ea06807566744d483d83595ba444faec7d50a42bd"},
        {0x21eff0,1651,"269322d4b0a981e52b18f1c45cc254a67ac0471427f7a4f0abe6caad356183d7"}}}, false, Representation::indirect_small}
};
inline const Profile *select(const char *sha) {
    if(sha)for(const auto &profile:profiles)if(std::strcmp(sha,profile.sha256)==0)return &profile;
    return nullptr;
}
struct Snapshot {
    bool available=false;
    const char *kind=nullptr;
    std::array<char,256> value{};
    // A completed-load observation, independent of the stored scene identifier.
    std::uint64_t load_sequence=0;

    bool operator==(const Snapshot &) const = default;
};
inline bool address(std::uintptr_t base,std::size_t offset,std::size_t size,std::uintptr_t &at) {
    if(!base || !size || offset>UINTPTR_MAX-base)return false;
    at=base+offset;
    return size-1<=UINTPTR_MAX-at;
}
inline bool pointer(std::uintptr_t value) {
    return value>=0x10000 && value<=0x00007fffffffffffULL && value%alignof(std::uintptr_t)==0;
}
inline bool byte_range(std::uintptr_t value,std::size_t size) {
    constexpr std::uintptr_t maximum=0x00007fffffffffffULL;
    return value>=0x10000 && size && value<=maximum && size-1<=maximum-value;
}
template<class Reader> inline bool read_at(Reader &read,std::uintptr_t base,std::size_t offset,void *out,std::size_t size) {
    std::uintptr_t at=0;
    return address(base,offset,size,at) && read(at,out,size);
}
inline bool bodies(std::uintptr_t base,const Profile &profile) {
    for(const auto &pin:profile.bodies)
        if(pin.size && !code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    return true;
}
// Separated from owner/code guards so deterministic synthetic readers can change
// any source between reads. Reader receives addresses but no native pointer is
// dereferenced by this operation. True/unavailable means a stable absent/empty
// observation; false refuses malformed, unreadable or observably changing data.
template<class Reader> inline bool copy_fields(std::uintptr_t base,const Profile &profile,Snapshot &out,Reader &&read) {
    out={};
    if(!base || !profile.kind || !profile.capacity || profile.capacity>out.value.size())return false;
    if(profile.representation!=Representation::inline_ascii && profile.representation!=Representation::indirect_small)return false;
    const bool indirect=profile.representation==Representation::indirect_small;
    std::uintptr_t root_address=0,manager_expected=0,scene_expected=0;
    if(!address(base,profile.root,sizeof(std::uintptr_t),root_address) ||
       !address(base,profile.manager_table,sizeof(std::uintptr_t),manager_expected) ||
       !address(base,profile.scene_table,sizeof(std::uintptr_t),scene_expected))return false;
    std::uintptr_t manager=0,manager_table=0,self=0,scene=0,scene_table=0;
    if(!read(root_address,&manager,sizeof(manager)))return false;
    if(!manager) {
        std::uintptr_t again=0;
        return read(root_address,&again,sizeof(again)) && again==0;
    }
    if(!pointer(manager) ||
       !read_at(read,manager,0,&manager_table,sizeof(manager_table)) || manager_table!=manager_expected ||
       (profile.self_link && (!read_at(read,manager,8,&self,sizeof(self)) || self!=manager)) ||
       !read_at(read,manager,profile.scene_link,&scene,sizeof(scene)))return false;
    std::array<unsigned char,260> bytes{},again_bytes{};
    std::array<unsigned char,256> text{},again_text{};
    const std::size_t record_size=indirect ? 20 : profile.capacity+sizeof(std::uint32_t);
    std::uint32_t length=0;
    std::uintptr_t buffer=0;
    if(scene && (!pointer(scene) ||
       !read_at(read,scene,0,&scene_table,sizeof(scene_table)) || scene_table!=scene_expected ||
       !read_at(read,scene,profile.value_offset,bytes.data(),record_size)))return false;
    if(scene && indirect) {
        std::uint32_t allocation=0;std::uintptr_t inline_buffer=0,record=0;
        std::memcpy(&buffer,bytes.data(),sizeof(buffer));
        std::memcpy(&length,bytes.data()+12,sizeof(length));
        std::memcpy(&allocation,bytes.data()+16,sizeof(allocation));
        if(length>=profile.capacity || allocation<length+1 ||
           !address(scene,profile.value_offset,record_size,record) ||
           !address(record,8,1,inline_buffer) ||
           (allocation<=4 ? buffer!=inline_buffer : buffer==inline_buffer) ||
           !byte_range(buffer,static_cast<std::size_t>(length)+1) ||
           !read_at(read,buffer,0,text.data(),static_cast<std::size_t>(length)+1))return false;
    }

    // Reverse-order rereads bracket the record with the same root, owner and
    // link. Include every string byte, even after NUL and for zero length.
    std::uintptr_t again=0;
    if(scene && indirect && (!read_at(read,buffer,0,again_text.data(),static_cast<std::size_t>(length)+1) || text!=again_text))return false;
    if(scene && (!read_at(read,scene,profile.value_offset,again_bytes.data(),record_size) || bytes!=again_bytes ||
       !read_at(read,scene,0,&again,sizeof(again)) || again!=scene_table))return false;
    if(!read_at(read,manager,profile.scene_link,&again,sizeof(again)) || again!=scene ||
       (profile.self_link && (!read_at(read,manager,8,&again,sizeof(again)) || again!=self)) ||
       !read_at(read,manager,0,&again,sizeof(again)) || again!=manager_table ||
       !read(root_address,&again,sizeof(again)) || again!=manager)return false;
    if(!scene)return true;
    if(!indirect)std::memcpy(&length,bytes.data()+profile.capacity,sizeof(length));
    const auto *value=indirect ? text.data() : bytes.data();
    if(length>=profile.capacity || value[length]!=0)return false;
    for(std::size_t i=0;i<length;++i)if(value[i]<32 || value[i]>126)return false;
    if(!length)return true;
    Snapshot result{};result.available=true;result.kind=profile.kind;
    std::memcpy(result.value.data(),value,length);out=result;return true;
}
template<class ReadScene,class ReadLoad>
inline bool copy_with_load_observation(Snapshot &out,ReadScene read_scene,ReadLoad read_load) {
    out={};
    Snapshot result{};
    scene_loads::Snapshot before{},after{};
    if(!read_load(before) || !read_scene(result) || !read_load(after) || before.sequence!=after.sequence)return false;
    result.load_sequence=after.sequence;
    out=result;
    return true;
}
inline bool context_range(std::uintptr_t base,const application_state::Profile &app,const scene_loads::Profile &loader) {
    std::uintptr_t at=0;
    if(!address(base,app.root,sizeof(std::uintptr_t),at) ||
       !address(base,app.storage,sizeof(std::uintptr_t),at) ||
       !address(base,app.table,sizeof(std::uintptr_t),at) ||
       !address(base,loader.loader.rva,loader.loader.size,at))return false;
    for(const auto &pin:app.bodies)if(!address(base,pin.rva,pin.size,at))return false;
    return true;
}
inline bool copy(std::uintptr_t base,DWORD owner,const char *sha,Snapshot &out) {
    out={};const auto *profile=select(sha);
    if(!profile || !base || !owner || owner!=GetCurrentThreadId())return false;
    const auto *app=application_state::select(sha);const auto *loader=scene_loads::select(sha);
    if(!app || !loader || scene_loads::image!=base || !context_range(base,*app,*loader))return false;
    // Preserve hook and original-body validation around the stored field copy.
    return copy_with_load_observation(out,[&](Snapshot &result) {
        return bodies(base,*profile) && copy_fields(base,*profile,result,application_state::read);
    },[&](scene_loads::Snapshot &observed) {
        return scene_loads::snapshot(base,owner,sha,observed) && scene_loads::image==base;
    });
}
}
