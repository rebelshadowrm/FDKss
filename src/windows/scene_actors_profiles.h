#pragma once
#include "scene_inventory.h"
namespace scene_actors {
struct Profile {const char *sha256;std::array<application_state::Pin,5> bodies;};
inline constexpr Profile profiles[]={
{"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",{{{0x78310,89,"09b861d27daec074782f170cfbe79e83eb7fee1860c69a0705877eceebfb1f4e"},{0x68c650,143,"804f277bb4d671a5fe0a065cd5a13c469fe6bf6a5a06daec48929be3afcfa76a"},{0x68c6e0,110,"777b457cfbb7db1cec0c9eee4b28670bc0acafd80b267adc13c6ee8f569fdfc3"},{0x68c750,77,"53bc2e7532c2bce92a372aa6f750a3fe255028d019df117a40c9ca4025869d50"},{0x68c7c0,157,"68d2c6f6bf4b83ff827b4fc7b261ad219b79f17030da17274b725dcbc94b5773"}}}},
{"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",{{{0x747f0,89,"756837f5ea9447f28a77f78e542f7a72ed03fbab0f99627464841c9783c8033d"},{0x7427d0,143,"bfd9b939ef851d3dbb0885cb8c7280f473993fb4eb73534ccd3589d60157a636"},{0x742860,110,"dd2cb4218443e21222c6e6a9e366d251c03b64f2bb43ececd16c26c6120d2a7a"},{0x7428d0,77,"0676fbd1ea32f58999ff06d31a34cddae11e61b3c79d46193037711e39128354"},{0x742940,157,"8d9390366e5a3be14fa54b7dcdf8d2d44ea3a976e7f0964c6fff6ddf6d6d9496"}}}},
};
inline const Profile *select(const char *sha){if(sha)for(const auto &p:profiles)if(!std::strcmp(p.sha256,sha))return &p;return nullptr;}
}
