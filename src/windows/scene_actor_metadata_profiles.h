#pragma once
#include "scene_actors_profiles.h"
namespace scene_actor_metadata {
struct Profile {const char *sha256;std::array<unsigned,2> strings;unsigned string_count,hash_mask,flags;const application_state::Pin *bodies;std::size_t body_count;};
inline constexpr application_state::Pin daybreak1_bodies[]={
{0x3f1f60,347,"dcf0bcc8626e768967230781198f7e7e6c3645c0b6f6e6b4c7ab34c1129e3957"},
{0xa37d0,110,"d466108c77ca779382e06ff5b7dcc7c9ce697bb3a0ba26e4eaad6bdf08c13031"},
{0x3f20c0,77,"1f6300d66b53f84dfe0ed69499b772e13c3d35b38993256df5c6dd959bc74da4"},
{0x2ccc0,87,"eb4b32712c3a6558f4722b13cdd22cfb42be582053388c722df9d3ca6b44430e"},
};
inline constexpr application_state::Pin daybreak2_bodies[]={
{0x5793d0,140,"0ed39c356047fe61ff25b963154fa9fb2da3aa002c82c516daa76d6a3959b952"},
{0x2e430,89,"77f4e39bb2d2f83c53e20440614cf77c8181883f17380f2e9c12ddb64883b482"},
{0xc33b0,110,"99e9ffb1fd5501c78b2f27ecc2209145b2757ee723281df5294da92587355f0a"},
{0x579460,77,"30701e76d938d14c1596b52444f397fa3667ba0621b6828fd41ab53d28923be9"},
};
inline constexpr application_state::Pin horizon_bodies[]={
{0x67b000,267,"c216fccd37b9c37e3c76a79c82934482094278e3185514d608e8a812b8adb727"},
{0x67b110,184,"ea5a10ba5ae6270858345bba2b88253d29fd833381e6d1e157cc9089b850d2e4"},
{0x67b1d0,221,"b219e62420af16672402ea3544d2f3dc849a7cbc840efae30b7a1c597b37e313"},
};
inline constexpr application_state::Pin kyoto_bodies[]={
{0x4d04d0,150,"a05eb6f9977eaa2828f1d69130552b656afecc9b795fcbbe017b1a870afcbb1b"},
{0x49c40,87,"684040e649ec1768ac0c164e0c6e9008ac9ef822de0f33eba4cd8a2afe670904"},
{0x4d0570,59,"855c19294f136e7f756df3e74aab7c5023623bc8cfeb4b0618d6e2cdd315b9c2"},
};
inline constexpr Profile profiles[]={
{"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",{{0x10,0}},1,1,0x18c,scene_actors::profiles[0].bodies.data(),5},
{"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",{{0x10,0}},1,1,0x18c,scene_actors::profiles[1].bodies.data(),5},
{"089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a",{{0x10,0x34}},2,0,0x1a8,daybreak1_bodies,std::size(daybreak1_bodies)},
{"2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27",{{0x10,0x34}},2,0,0x18c,daybreak2_bodies,std::size(daybreak2_bodies)},
{"d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b",{{0x10,0x38}},2,0,0x18c,horizon_bodies,std::size(horizon_bodies)},
{"3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610",{{0x10,0x38}},2,0,0x190,kyoto_bodies,std::size(kyoto_bodies)},
};
inline const Profile *select(const char *sha){if(sha)for(const auto &p:profiles)if(!std::strcmp(p.sha256,sha))return &p;return nullptr;}
}
