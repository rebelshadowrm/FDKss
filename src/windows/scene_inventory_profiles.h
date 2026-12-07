#pragma once
#include "current_scene.h"

// Pinned data descriptions, not callable methods or object lifetime approval.
namespace scene_inventory {
struct Type {
    unsigned table, locator, type, hierarchy, first;
    const char *name;
    const char *parent = nullptr;
};
inline constexpr char actor_base_name[] = ".?AVActor@fdk@@";
struct GroupDirectory {
    unsigned offset;
    std::array<application_state::Pin,2> bodies;
    Type grid;
    std::array<application_state::Pin,3> member_bodies;
};
struct Profile { const char *sha256; unsigned children; const Type *scenes; std::size_t scene_types; const Type *actors; std::size_t actor_types; std::array<application_state::Pin,8> bodies; unsigned primary=0x30; const GroupDirectory *groups=nullptr; };
inline constexpr Type ysx_scenes[] = {
    {0xa65be8,0xabc460,0xb89d90,0xabc160,0x2fd100,".?AVCYsXScene@ysX@@"},
    {0xa85fb8,0xad74b8,0xb89d70,0xabc1a0,0x699560,".?AVScene@fdk@@"},
};
inline constexpr Type ysx_actors[] = {
    {0xa85730,0xad6b90,0xba2b28,0xa99f88,0x68c6e0,".?AVActor@fdk@@"},
    {0xa860b0,0xad7508,0xba2b00,0xa99f38,0x6a3420,".?AVBasicActor@fdk@@",actor_base_name},
    {0xa42500,0xa9a150,0xba2b48,0xa99fe8,0x2bc20,".?AVCBaseActor@ysX@@",".?AVBasicActor@fdk@@"},
    {0xa42978,0xa9abf8,0xba3588,0xa9ab90,0x39910,".?AVCBaseCameraActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa5ba88,0xaae288,0xb8a768,0xaa6a78,0x1e4280,".?AVCBasicChr@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa42f50,0xa9ad60,0xba36f8,0xa9ad08,0x3b200,".?AVCCameraActor@ysX@@",".?AVCBaseCameraActor@ysX@@"},
    {0xa46638,0xa9da70,0xba5d28,0xa9da30,0x814b0,".?AVCDamageColliderActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa4d058,0xaa6aa8,0xb8fa20,0xaa6a90,0x129da0,".?AVCEnemyActor@ysX@@",".?AVCBasicChr@ysX@@"},
    {0xa4da50,0xaa6b38,0xbaf7d0,0xaa6b20,0x12ff90,".?AVCEventActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa4f3a8,0xaa7360,0xbaff40,0xaa7320,0x138ee0,".?AVCFollowCameraActor@ysX@@",".?AVCBaseCameraActor@ysX@@"},
    {0xa4fe98,0xaa7500,0xbaffd0,0xaa74e8,0x1401f0,".?AVCLocatorActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa50328,0xaa7610,0xbb0020,0xaa75d0,0x1408a0,".?AVCManaRailActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa51720,0xaa8240,0xbb1048,0xaa8228,0x1614e0,".?AVCMountActor@ysX@@",".?AVCBasicChr@ysX@@"},
    {0xa52128,0xaa8350,0xbb10a0,0xaa8338,0x163030,".?AVCPathActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa52fc0,0xaa8768,0xbb12e0,0xaa8750,0x16bac0,".?AVCPlayerActor@ysX@@",".?AVCBasicChr@ysX@@"},
    {0xa43580,0xa9ae78,0xba38e0,0xa9ae38,0x3ceb0,".?AVCSimpleCameraActor@ysX@@",".?AVCBaseCameraActor@ysX@@"},
    {0xa52940,0xaa8600,0xbb1250,0xaa8520,0x163860,".?AVCSpawnActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa53b10,0xaa88f0,0xbb13f0,0xaa88d8,0x172c50,".?AVCTideActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa88a60,0xad8fa8,0xbd6000,0xad8f38,0x6ec260,".?AVDirectionalLightActor@fdk@@",actor_base_name},
    {0xa89118,0xad9630,0xbd6260,0xad9600,0x6f09c0,".?AVEnvSoundActor@fdk@@",actor_base_name},
    {0xa4dee0,0xaa6bb8,0xbaf7f8,0xaa6ba0,0x130180,".?AVGodRayActor@field@ysX@@",actor_base_name},
    {0xa4e0d0,0xaa6c38,0xbaf828,0xaa6c20,0x1305d0,".?AVLensFlareActor@field@ysX@@",actor_base_name},
    {0xa4e398,0xaa6d88,0xbaf900,0xaa6d30,0x1310a0,".?AVLightProbeActor@field@ysX@@",actor_base_name},
    {0xa4e6b8,0xaa7038,0xbafba0,0xaa6f90,0x132a70,".?AVMapObjectActor@field@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa5ed40,0xaafdd0,0xbb7980,0xaafdb8,0x25ec60,".?AVNavigationPathActor@fieldmap@ed9@@",actor_base_name},
    {0xa4eca8,0xaa70b8,0xbafc18,0xaa70a0,0x135390,".?AVParticleFogActor@field@ysX@@",actor_base_name},
    {0xa4ef40,0xaa7248,0xbafdc8,0xaa71e0,0x136c60,".?AVPlantActor@field@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa88c20,0xad9028,0xbd5fd0,0xad8fe8,0x6ebca0,".?AVPointLightActor@fdk@@",actor_base_name},
    {0xa88b40,0xad9000,0xbd6030,0xad8fd0,0x6ebf20,".?AVSpotLightActor@fdk@@",actor_base_name},
    {0xa4f938,0xaa73f0,0xbaff70,0xaa73d8,0x13efd0,".?AVTerrainActor@field@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xa8c3b8,0xadc570,0xbd7bf0,0xadc5d8,0x73bff0,".?AVVFXActor@fdk@@",actor_base_name},
    {0xa4fd80,0xaa7470,0xbaffa0,0xaa7458,0x13f150,".?AVVolumeFogActor@field@ysX@@",actor_base_name},
};
inline constexpr Type ysxpn_scenes[] = {
    {0xb4bcb8,0xba9a80,0xc8c300,0xba9768,0x363d70,".?AVCYsXScene@ysX@@"},
    {0xb6f768,0xbc65c8,0xc8c2e0,0xba9750,0x74f300,".?AVScene@fdk@@"},
};
inline constexpr Type ysxpn_actors[] = {
    {0xb6edd0,0xbc5df0,0xca7a68,0xb844a0,0x742860,".?AVActor@fdk@@"},
    {0xb6f970,0xbc68e0,0xca7a40,0xb84450,0x759ea0,".?AVBasicActor@fdk@@",actor_base_name},
    {0xb24160,0xb84888,0xca7a88,0xb84500,0x2c1a0,".?AVCBaseActor@ysX@@",".?AVBasicActor@fdk@@"},
    {0xb24600,0xb85330,0xca8748,0xb852c8,0x3c6c0,".?AVCBaseCameraActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb40100,0xb995b0,0xc8cce8,0xb917d0,0x22cb70,".?AVCBasicChr@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb24c10,0xb85498,0xca88b8,0xb85440,0x3e320,".?AVCCameraActor@ysX@@",".?AVCBaseCameraActor@ysX@@"},
    {0xb28018,0xb879f8,0xcaacf8,0xb879b8,0x7d6e0,".?AVCDamageColliderActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb30640,0xb91800,0xc92830,0xb917e8,0x16e8c0,".?AVCEnemyActor@ysX@@",".?AVCBasicChr@ysX@@"},
    {0xb310e0,0xb91890,0xcb5710,0xb91878,0x175190,".?AVCEventActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb32aa8,0xb920b8,0xcb5e80,0xb92078,0x17e2a0,".?AVCFollowCameraActor@ysX@@",".?AVCBaseCameraActor@ysX@@"},
    {0xb335e8,0xb92258,0xcb5f10,0xb92240,0x185c40,".?AVCLocatorActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb33aa8,0xb92368,0xcb5f60,0xb92328,0x1862f0,".?AVCManaRailActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb34fb8,0xb92f48,0xcb6f28,0xb92f30,0x1a7630,".?AVCMountActor@ysX@@",".?AVCBasicChr@ysX@@"},
    {0xb35a58,0xb93058,0xcb6f80,0xb93040,0x1a9270,".?AVCPathActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb36950,0xb93470,0xcb71c0,0xb93458,0x1b1850,".?AVCPlayerActor@ysX@@",".?AVCBasicChr@ysX@@"},
    {0xb25270,0xb855b0,0xca8aa0,0xb85570,0x40010,".?AVCSimpleCameraActor@ysX@@",".?AVCBaseCameraActor@ysX@@"},
    {0xb362a0,0xb93308,0xcb7130,0xb93228,0x1a9a60,".?AVCSpawnActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb37538,0xb935f8,0xcb72d0,0xb935e0,0x1b9050,".?AVCTideActor@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb71c30,0xbc7e18,0xce0008,0xbc7d70,0x79baa0,".?AVDirectionalLightActor@fdk@@",actor_base_name},
    {0xb723e0,0xbc8600,0xce02e0,0xbc85c0,0x7a2790,".?AVEnvSoundActor@fdk@@",actor_base_name},
    {0xb315a0,0xb91910,0xcb5738,0xb918f8,0x175380,".?AVGodRayActor@field@ysX@@",actor_base_name},
    {0xb31780,0xb91990,0xcb5768,0xb91978,0x1757d0,".?AVLensFlareActor@field@ysX@@",actor_base_name},
    {0xb31a48,0xb91ae0,0xcb5840,0xb91a88,0x1762b0,".?AVLightProbeActor@field@ysX@@",actor_base_name},
    {0xb31d58,0xb91d90,0xcb5ae0,0xb91ce8,0x177c60,".?AVMapObjectActor@field@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb43728,0xb9b300,0xcbe7c0,0xb9b2c0,0x2ab600,".?AVNavigationPathActor@fieldmap@ed9@@",actor_base_name},
    {0xb32378,0xb91e10,0xcb5b58,0xb91df8,0x17a710,".?AVParticleFogActor@field@ysX@@",actor_base_name},
    {0xb32610,0xb91fa0,0xcb5d08,0xb91f38,0x17c000,".?AVPlantActor@field@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb71dd0,0xbc7e40,0xce0068,0xbc7e90,0x79b4d0,".?AVPointLightActor@fdk@@",actor_base_name},
    {0xb71d00,0xbc7e68,0xce0038,0xbc7d88,0x79b750,".?AVSpotLightActor@fdk@@",actor_base_name},
    {0xb33068,0xb92148,0xcb5eb0,0xb92130,0x184a90,".?AVTerrainActor@field@ysX@@",".?AVCBaseActor@ysX@@"},
    {0xb76550,0xbcb930,0xce1cb8,0xbcb958,0x7f72c0,".?AVVFXActor@fdk@@",actor_base_name},
    {0xb334e0,0xb921c8,0xcb5ee0,0xb921b0,0x184c10,".?AVVolumeFogActor@field@ysX@@",actor_base_name},
};
inline constexpr Type daybreak1_scenes[] = {
    {0x7de8b0,0x80e498,0x8a3ed0,0x803098,0x40aa00,".?AVScene@fdk@@"},
    {0x7cec50,0x803190,0x8a3ef0,0x8030b0,0x2388f0,".?AVScene@fieldmap@ed9@@"},
};
inline constexpr Type daybreak1_actors[] = {
    {0x7c7ff8,0x7fb718,0x89b8c0,0x7fb5a8,0x1aaef0,".?AVActor@chara@ed9@@",actor_base_name},
    {0x7dccf0,0x80c980,0x895da0,0x7f3ca8,0xa37d0,".?AVActor@fdk@@"},
    {0x7e16e0,0x811da8,0x8ac480,0x811d50,0x472550,".?AVBasicActor@fdk@@",actor_base_name},
    {0x7bcc48,0x7f3cd8,0x895dc0,0x7f3cc0,0xa37d0,".?AVCursorActor@TargetCursor@battle@ed9@@",actor_base_name},
    {0x7dfdb8,0x80f660,0x8ab210,0x80f620,0x44d090,".?AVDirectionalLightActor@fdk@@",actor_base_name},
    {0x7e1318,0x811670,0x8ac128,0x811630,0x46bb30,".?AVEnvSoundActor@fdk@@",actor_base_name},
    {0x7cb7a0,0x8011c8,0x8a2588,0x8011b0,0x1f9930,".?AVEventBox@fieldmap@ed9@@",actor_base_name},
    {0x7cb908,0x8012c8,0x8a25f8,0x8012b0,0x1fce00,".?AVFieldItem@fieldmap@ed9@@",actor_base_name},
    {0x7cbcf8,0x8015d0,0x8a2818,0x8015b8,0x204ae0,".?AVGodRayActor@fieldmap@ed9@@",actor_base_name},
    {0x7cbe38,0x801650,0x8a2848,0x801638,0x204fa0,".?AVLightProbeActor@fieldmap@ed9@@",actor_base_name},
    {0x7cbf40,0x8016d0,0x8a2880,0x8016b8,0x206b80,".?AVLookPoint@fieldmap@ed9@@",actor_base_name},
    {0x7cd248,0x8025a8,0x8a34c0,0x8024d8,0x21ba80,".?AVMonsterAreaActor@fieldmap@ed9@@",actor_base_name},
    {0x7cd4a0,0x8026a8,0x8a35c0,0x802690,0x222590,".?AVNavigationPathActor@fieldmap@ed9@@",actor_base_name},
    {0x7cd800,0x802948,0x8a38d0,0x8028a0,0x222b00,".?AVObjectActor@fieldmap@ed9@@",actor_base_name},
    {0x7cdfb8,0x802c40,0x8a3a50,0x802c28,0x229a30,".?AVParticleFogActor@fieldmap@ed9@@",actor_base_name},
    {0x7ce058,0x802cc0,0x8a3a88,0x802ca8,0x22b5f0,".?AVPathActor@fieldmap@ed9@@",actor_base_name},
    {0x7ce290,0x802dc0,0x8a3bc8,0x802d80,0x22b8d0,".?AVPlantActor@fieldmap@ed9@@",actor_base_name},
    {0x7dfe58,0x80f638,0x8ab1e0,0x80f608,0x44cd90,".?AVPointLightActor@fdk@@",actor_base_name},
    {0x7cf048,0x8037a8,0x8a4558,0x803790,0x245710,".?AVTerrainActor@fieldmap@ed9@@",actor_base_name},
    {0x7bccf8,0x7f3d58,0x895e00,0x7f3d40,0xa84a0,".?AVTurnAreaActor@battle@ed9@@",actor_base_name},
    {0x7e17f0,0x811e10,0x8ac4a8,0x811e38,0x4727f0,".?AVVFXActor@fdk@@",actor_base_name},
    {0x7cf0f8,0x803828,0x8a4588,0x803810,0x245c20,".?AVVolumeFogActor@fieldmap@ed9@@",actor_base_name},
};
inline constexpr Type daybreak2_scenes[] = {
    {0x940778,0x974660,0xa2bc40,0x967270,0x599ba0,".?AVScene@fdk@@"},
    {0x926ea0,0x967368,0xa2bc60,0x967288,0x2d55c0,".?AVScene@fieldmap@ed9@@"},
};
inline constexpr Type daybreak2_actors[] = {
    {0x91e380,0x95d740,0xa20f38,0x95d530,0x213790,".?AVActor@chara@ed9@@",actor_base_name},
    {0x93d698,0x9729a8,0xa19fe0,0x954668,0xc33b0,".?AVActor@fdk@@"},
    {0x943fa8,0x978400,0xa35f08,0x9783a8,0x60b390,".?AVBasicActor@fdk@@",actor_base_name},
    {0x90d4b0,0x954698,0xa1a000,0x954680,0xc33b0,".?AVCursorActor@TargetCursor@battle@ed9@@",actor_base_name},
    {0x942710,0x975c28,0xa34aa0,0x975b40,0x5e7e50,".?AVDirectionalLightActor@fdk@@",actor_base_name},
    {0x943d30,0x977ff0,0xa35d80,0x977fc0,0x6057d0,".?AVEnvSoundActor@fdk@@",actor_base_name},
    {0x922f98,0x964f18,0xa29ea8,0x964eb0,0x27c580,".?AVEventBox@fieldmap@ed9@@",actor_base_name},
    {0x923150,0x965018,0xa29f18,0x965000,0x280b80,".?AVFieldItem@fieldmap@ed9@@",actor_base_name},
    {0x9235c0,0x965320,0xa2a138,0x965308,0x289d20,".?AVGodRayActor@fieldmap@ed9@@",actor_base_name},
    {0x9236d8,0x9653a0,0xa2a168,0x965388,0x28a380,".?AVLightProbeActor@fieldmap@ed9@@",actor_base_name},
    {0x9237f0,0x9654a0,0xa2a1e0,0x965460,0x28c060,".?AVLookPoint@fieldmap@ed9@@",actor_base_name},
    {0x924f68,0x966680,0xa2b1f0,0x9665b0,0x2aa500,".?AVMonsterAreaActor@fieldmap@ed9@@",actor_base_name},
    {0x9252b0,0x966780,0xa2b2f0,0x966768,0x2b4910,".?AVNavigationPathActor@fieldmap@ed9@@",actor_base_name},
    {0x925650,0x966aa0,0xa2b5a8,0x9669d0,0x2b53f0,".?AVObjectActor@fieldmap@ed9@@",actor_base_name},
    {0x925f68,0x966d98,0xa2b730,0x966d80,0x2bf300,".?AVParticleFogActor@fieldmap@ed9@@",actor_base_name},
    {0x926130,0x966e18,0xa2b768,0x966e00,0x2c2810,".?AVPathActor@fieldmap@ed9@@",actor_base_name},
    {0x9263e8,0x966f98,0xa2b938,0x966f30,0x2c2b00,".?AVPlantActor@fieldmap@ed9@@",actor_base_name},
    {0x9425b0,0x975bd8,0xa34ad0,0x975ba8,0x5e7720,".?AVPointLightActor@fdk@@",actor_base_name},
    {0x942660,0x975c00,0xa34b00,0x975bc0,0x5e7a50,".?AVSpotLightActor@fdk@@",actor_base_name},
    {0x927360,0x967ba0,0xa2c460,0x967b88,0x2e45b0,".?AVTerrainActor@fieldmap@ed9@@",actor_base_name},
    {0x90d570,0x954718,0xa1a040,0x954700,0xc8c50,".?AVTurnAreaActor@battle@ed9@@",actor_base_name},
    {0x9429a0,0x976000,0xa34ce0,0x976028,0x5e9e80,".?AVVFXActor@fdk@@",actor_base_name},
    {0x927420,0x967c20,0xa2c490,0x967c08,0x2e4bb0,".?AVVolumeFogActor@fieldmap@ed9@@",actor_base_name},
};
inline constexpr Type horizon_scenes[] = {
    {0xb6e658,0xc1a138,0xd501d8,0xc0c830,0x69cc80,".?AVScene@fdk@@"},
    {0xb3e3b8,0xc0c788,0xd501a8,0xc0c7b0,0x108180,".?AVScene@fieldmap@ed9@@"},
};
inline constexpr Type horizon_actors[] = {
    {0xb336a0,0xc021d8,0xd44738,0xc02200,0x176b40,".?AVActor@chara@ed9@@",actor_base_name},
    {0xb68ee8,0xc19020,0xd3e3a0,0xbf97f8,0x67b1d0,".?AVActor@fdk@@"},
    {0xb78d70,0xc1f5e0,0xd5bc60,0xc1f608,0x79ed50,".?AVBasicActor@fdk@@",actor_base_name},
    {0xb21298,0xbf9750,0xd3e360,0xbf9778,0x11d1f0,".?AVCursorActor@TargetCursor@battle@ed9@@",actor_base_name},
    {0xb73bd8,0xc1c830,0xd5a610,0xc1c858,0x7200b0,".?AVDirectionalLightActor@fdk@@",actor_base_name},
    {0xb75220,0xc1ebc8,0xd5b850,0xc1ebf0,0x73ffb0,".?AVEnvSoundActor@fdk@@",actor_base_name},
    {0xb3a048,0xc0a9e0,0xd4e8a0,0xc0aa08,0x30d9b0,".?AVEventBox@fieldmap@ed9@@",actor_base_name},
    {0xb3a280,0xc0abd8,0xd4e980,0xc0ac00,0x3123f0,".?AVFieldItem@fieldmap@ed9@@",actor_base_name},
    {0xb3a738,0xc0ae60,0xd4eb30,0xc0ae88,0x320210,".?AVGodRayActor@fieldmap@ed9@@",actor_base_name},
    {0xb3a858,0xc0aee0,0xd4eb60,0xc0af08,0x320d70,".?AVLightProbeActor@fieldmap@ed9@@",actor_base_name},
    {0xb3a998,0xc0af60,0xd4eb98,0xc0af88,0x3227b0,".?AVLookPoint@fieldmap@ed9@@",actor_base_name},
    {0xb3b940,0xc0b978,0xd4f578,0xc0b9a0,0x33a910,".?AVMonsterAreaActor@fieldmap@ed9@@",actor_base_name},
    {0xb3c510,0xc0bcf8,0xd4f9e0,0xc0bd20,0x347e70,".?AVNavigationPathActor@fieldmap@ed9@@",actor_base_name},
    {0xb3c698,0xc0bdc8,0xd4fa68,0xc0bdf0,0x349770,".?AVObjectActor@fieldmap@ed9@@",actor_base_name},
    {0xb3d668,0xc0c310,0xd4fe28,0xc0c338,0x354fb0,".?AVParticleFogActor@fieldmap@ed9@@",actor_base_name},
    {0xb3da68,0xc0c390,0xd4fe60,0xc0c3b8,0x3590c0,".?AVPathActor@fieldmap@ed9@@",actor_base_name},
    {0xb3db18,0xc0c410,0xd4fe90,0xc0c438,0x359db0,".?AVPlantActor@fieldmap@ed9@@",actor_base_name},
    {0xb73a78,0xc1c730,0xd5a5b0,0xc1c758,0x720130,".?AVPointLightActor@fdk@@",actor_base_name},
    {0xb73b28,0xc1c7b0,0xd5a5e0,0xc1c7d8,0x7201b0,".?AVSpotLightActor@fdk@@",actor_base_name},
    {0xb3ed28,0xc0ced0,0xd50928,0xc0cef8,0x37ee20,".?AVTerrainActor@fieldmap@ed9@@",actor_base_name},
    {0xb21448,0xbf9820,0xd3e3c0,0xbf9848,0x121dd0,".?AVTurnAreaActor@battle@ed9@@",actor_base_name},
    {0xb73e10,0xc1cc48,0xd5a7f8,0xc1cc70,0x724440,".?AVVFXActor@fdk@@",actor_base_name},
    {0xb3ef18,0xc0d050,0xd50ae0,0xc0d078,0x37fe20,".?AVVolumeFogActor@fieldmap@ed9@@",actor_base_name},
};
inline constexpr Type kyoto_scenes[] = {
    {0xa3d0b8,0xa89890,0xb3de38,0xa6ad88,0x508650,".?AVScene@fdk@@"},
    {0xa1da58,0xa6ae58,0xb3de08,0xa6ad70,0x1d2c10,".?AVScene@fieldmap@tx2@@"},
};
inline constexpr Type kyoto_actors[] = {
    {0xa12b90,0xa5e808,0xb2a9d8,0xa589d8,0x3da30,".?AVActor@chara@tx2@@",".?AVBaseActor@actor@tx2@@"},
    {0xa39d50,0xa86db0,0xb2a6c8,0xa584e0,0x3d8f0,".?AVActor@fdk@@"},
    {0xa07fc0,0xa58510,0xb2a6e8,0xa584f8,0x3b1b0,".?AVBaseActor@actor@tx2@@",actor_base_name},
    {0xa3f840,0xa8c5c8,0xb568a0,0xa8c5f0,0x581840,".?AVBasicActor@fdk@@",actor_base_name},
    {0xa08dd0,0xa58b60,0xb2aa00,0xa589f0,0x3da30,".?AVCharaActor@debug@tx2@@",".?AVActor@chara@tx2@@"},
    {0xa3e6b0,0xa8b040,0xb55f30,0xa8b000,0x554700,".?AVDirectionalLightActor@fdk@@",actor_base_name},
    {0xa3e600,0xa8aec0,0xb55ee0,0xa8ae90,0x551b10,".?AVEnvSoundActor@fdk@@",actor_base_name},
    {0xa1a690,0xa690f8,0xb3c4f0,0xa690a0,0x199850,".?AVEventBox@fieldmap@tx2@@",actor_base_name},
    {0xa1a8b8,0xa69248,0xb3c5a0,0xa69218,0x3d8f0,".?AVFieldItem@fieldmap@tx2@@",actor_base_name},
    {0xa18a28,0xa67d68,0xb3b798,0xa67d50,0x1717f0,".?AVGimmickFlowAreaActor@fieldmap@tx2@@",actor_base_name},
    {0xa1aa48,0xa693c0,0xb3c6e8,0xa693a8,0x19fe90,".?AVGodRayActor@fieldmap@tx2@@",actor_base_name},
    {0xa1ab50,0xa69440,0xb3c718,0xa69428,0x1a0570,".?AVLightProbeActor@fieldmap@tx2@@",actor_base_name},
    {0xa1ac50,0xa69548,0xb3c750,0xa694f0,0x1a21f0,".?AVLookPoint@fieldmap@tx2@@",".?AVBaseActor@actor@tx2@@"},
    {0xa1be50,0xa6a1b8,0xb3d3b8,0xa6a1a0,0x1bbdd0,".?AVMapRailActor@fieldmap@tx2@@",".?AVPathActor@fieldmap@tx2@@"},
    {0xa1c1d0,0xa6a338,0xb3d4d0,0xa6a320,0x1c0d80,".?AVNavigationPathActor@fieldmap@tx2@@",actor_base_name},
    {0xa1c678,0xa6a5e0,0xb3d788,0xa6a550,0x1c1830,".?AVObjectActor@fieldmap@tx2@@",".?AVBaseActor@actor@tx2@@"},
    {0xa1ce70,0xa6a888,0xb3d888,0xa6a870,0x1caab0,".?AVParticleFogActor@fieldmap@tx2@@",actor_base_name},
    {0xa1cfb8,0xa6a8b0,0xb3d3e8,0xa6a188,0x1cf3f0,".?AVPathActor@fieldmap@tx2@@",actor_base_name},
    {0xa1d2b8,0xa6ab30,0xb3dbd0,0xa6aa78,0x1cf660,".?AVPlantActor@fieldmap@tx2@@",actor_base_name},
    {0xa3e7f0,0xa8b018,0xb55f90,0xa8af70,0x554010,".?AVPointLightActor@fdk@@",actor_base_name},
    {0xa1c088,0xa6a2b8,0xb3d4a0,0xa6a2a0,0x1be550,".?AVRoomBoxActor@fieldmap@tx2@@",actor_base_name},
    {0xa3e750,0xa8b068,0xb55f60,0xa8af58,0x554320,".?AVSpotLightActor@fdk@@",actor_base_name},
    {0xa08e88,0xa58b38,0xb2a9a8,0xa589c0,0x3d8f0,".?AVTakeShotActor@debug@tx2@@",actor_base_name},
    {0xa1dc80,0xa6b2c0,0xb3e290,0xa6b2a8,0x1e1770,".?AVTerrainActor@fieldmap@tx2@@",actor_base_name},
    {0xa3e938,0xa8b120,0xb55ff0,0xa8b170,0x5555d0,".?AVVFXActor@fdk@@",actor_base_name},
};
// Scene construction and base teardown are already pinned below. These
// additional bodies consume and clear the separate Actor group directory.
inline constexpr GroupDirectory ysx_groups{0x1a8, {{
    {0x699bc0,377,"58b1a72aae0a0f5e6c423aa8570624fc74ee8bd30962c5256d52e99aebe1824e"},
    {0x69a120,388,"218df8a9d9565f0799890d476ece8fd9034e727907a17ecc63a75562f561f58b"},
}}, {0xa8c850,0xadc860,0xbd7d00,0xadc8c0,0x7402e0,".?AVSceneGrid@fdk@@"}, {{
    {0x69e660,219,"164f0bce3d16263c04f4c822fc7bc2c06ed87e4ce42f82b11ba013f5244f3b1c"},
    {0x7402e0,114,"49762db5782eace12d78dfa508b62e42b8d0b5e5708d408a51d28c8d6c9f84e6"},
    {0x69ea40,4499,"62929bf75a6bc0aa391ad94515846a41af9d3e083099cb66eadb6a85c48bf313"},
}}};
inline constexpr GroupDirectory ysxpn_groups{0x118, {{
    {0x74f970,377,"2add3cc54a67d42e27bb379fefee3e77448c0f387f898f4121dd82a56a102a2f"},
    {0x74fe50,372,"ec157a53ccbb7d69f8d65642e5234c31d836e8605af44428f6a51dca6a738aec"},
}}, {0xb769d0,0xbcbc58,0xce1dc8,0xbcbc40,0x7fc5d0,".?AVSceneGrid@fdk@@"}, {{
    {0x753e90,197,"10a12a657f62f94d4e1d6252c0657ea9900079ea077276db6179e197477b74d6"},
    {0x7fc5d0,114,"a1977e84c1d6abb5b765233e6e896b7706395dea847caedf743e0c603ecef686"},
    {0x7543c0,4593,"c64053b4e918762e5294458335211ae96d9cea4e2f6bde337c229a6414550d3e"},
}}};

inline constexpr Profile profiles[] = {
    {"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",0xd8,ysx_scenes,std::size(ysx_scenes),ysx_actors,std::size(ysx_actors), {{
        {0x6990a0,1210,"5150abe7ddd66d37950bba0a67301a9d6d1e15d1332ed58640f6bf8587bec72f"},
        {0x6995a0,429,"b765e926b86974c8a0ce08517382b7a69ae15bc43fbd9f29c82c0d3aa37519ef"},
        {0x699930,642,"fba964b5838dfcf8c22705c73a8a35b92648fd7c10b90138278ef3c89e62229b"},
        {0x699d90,150,"5baa59743d4915282557d7b6cb05c6b07ca6c2d633ba2acf9a3be5be46702143"},
        {0x699e30,134,"1a4a4c7bfd979937e9311db7b8d99c9e343edd816231a9992c445a05e961d008"},
        {0x35f30,103,"e0d6ef28d4f357966d0d946f276365ab14fc00fd0fbe5ae75b29cf8a6cce306a"},
        {0x69a600,149,"f123dd57855fe4968836735af9178a72c49512f7ec95818c215eb4a0b90b8764"},
        {0x2fdbc0,106,"e3d55ab24aaf30d4e1ea26476ff5e219b334cac8677dac11a7cbfe77de8572b3"},
    }},0x30,&ysx_groups},
    {"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",0x48,ysxpn_scenes,std::size(ysxpn_scenes),ysxpn_actors,std::size(ysxpn_actors), {{
        {0x74ef10,996,"1bdb0500f39de2f5c54f8953b984daf63ab255a20068efa947312827eeccfc45"},
        {0x74f340,451,"15b5909f4517902e9f9c97ccd4c624e9b5551c2364180c25314174fc126bb0dc"},
        {0x74f6e0,645,"cdac6d3a9f2be0f1a95e2be0b5fcb1b9a570593ed8570b0984890aa8e4291d1c"},
        {0x74fb70,137,"ed4571434a02140aa6bd815b6430458c4ca0805b6c57e1ac653e0d9ead48f25a"},
        {0x74fc00,134,"5bd01ae2a9129d7985e039b9311e4b0c359ed02c37d345f11bdb5a70af2a8c75"},
        {0x38aa0,103,"ca264fe8813e512058565109baeae57ea8fccd91654f111c1accefcbe71eb319"},
        {0x750230,133,"60543e7af5d76e34aa9aa99cd8899c5512a0ef06a2f5b7feff04a6a1b2776d83"},
        {0x364bb0,501,"fe7cac56ef81d25640f7a11faf242b15dc0c128e9bf8cad58a2100bc3eac45af"},
    }},0x30,&ysxpn_groups},
    {"089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a",0x48,daybreak1_scenes,std::size(daybreak1_scenes),daybreak1_actors,std::size(daybreak1_actors), {{
        {0x40a6b0,834,"117924b647623dda2a557a52aeac90606729dedbec0389ac46eb773ffb03925e"},
        {0x40aa40,512,"4d00c4c257f6c025b397967b64ab3f33e5f824949901d6da2a0ce689c096886f"},
        {0x40b090,361,"5530c9d0cb61d55c43dd6e5ba957190eefb4716db069ac2bdf8b22a5a62749c9"},
        {0x40b250,137,"ed4571434a02140aa6bd815b6430458c4ca0805b6c57e1ac653e0d9ead48f25a"},
        {0x40b2e0,134,"5caf1a3d25ce86524d26c68617f912c76ce715f02ac436bc40134aa6c0eab3c5"},
        {0x2f2b0,103,"8210d3e16bdab32ca152c74458dc33550600ef44ef13324ceebda0206f44cc0f"},
        {0x40b6f0,484,"25c8286e0dff8a9cf7ad868d4bcc18ccf8ac72f24a58c45ae3f014491d19430b"},
        {0x40b8e0,133,"7c92928808e145f90e5c1e447f58c0644621d77d5022197ee3167a006e676a0c"},
    }}},

    {"2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27",0x48,daybreak2_scenes,std::size(daybreak2_scenes),daybreak2_actors,std::size(daybreak2_actors), {{
        {0x599870,803,"d0a3660322eab3c3fe610907970aa7bc9ce67a048e21ee1f49bf9cb7a5d6709c"},
        {0x599be0,443,"10da50043c0e9c028ae57599d3cdd726e42008bfd40b7668f2348993eef93792"},
        {0x59a1b0,377,"582daf6540f15e7801b483615627bd4952849a65c0fb1ea0f4dd84637ae06ec1"},
        {0x59a380,137,"ed4571434a02140aa6bd815b6430458c4ca0805b6c57e1ac653e0d9ead48f25a"},
        {0x59a410,134,"a0bea18687bf0dce5d721d250b75b28e28208438150f5ab9d9e8db160592309b"},
        {0x4a3d0,103,"000da62f7a18a0ebc9876a66d094e17cca40272d00227036e4402d845fa20a42"},
        {0x59a710,524,"d0b7a814084983469b9f3ba61cc8e9ca22f3e5912b3980a6efd969328eccda4c"},
        {0x59a920,133,"01139362de682a705209a6d3b26d1ffe7d6c96d4ab18a363633e29a8df5b8e18"},
    }}},

    {"d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b",0x48,horizon_scenes,std::size(horizon_scenes),horizon_actors,std::size(horizon_actors), {{
        {0x69c480,1021,"72bfbd60ba134f9b353b9221a828accfb6c33a396c868be6e105ae220d29cb0e"},
        {0x69ca90,420,"c5e392018d620cd3a264508a521b9ad84c5ae221fd7083612c6ce5eab52bd03c"},
        {0x69d4b0,344,"f563084c3c216f864920bd3efab48791c7e72163d9c95c928cb728f365afe8fe"},
        {0x69df90,137,"ed4571434a02140aa6bd815b6430458c4ca0805b6c57e1ac653e0d9ead48f25a"},
        {0x69cd00,197,"65c9065489b7f070638e5a877cf71c7bd04e2c8d0ca7e923f9837c230d1536b6"},
        {0x6a4c90,178,"8d096e8ab0927266a8e68cc7330aaf6c1f2c74379f1a22241279c23286446238"},
        {0x6a3af0,526,"ece6c3451194abe43d643ee9f52d86d6fbc493fa2b389bec0fbafb2bbf01abfb"},
        {0x6a3e20,171,"98b3783edcd6a153feb38341e91132f151966af1d1bcf2654fbaab69b62cd508"},
    }}},

    {"3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610",0x170,kyoto_scenes,std::size(kyoto_scenes),kyoto_actors,std::size(kyoto_actors),{{
        {0x508180,1227,"7e8da2d1e26406af765bfdbac26b28e08b73bb06e59467af449688d2040c11be"},
        {0x5086c0,641,"bbf35b683d9c5b1b5002b6704ffd42ed3fc0d036fbd540c7e132a1e18d51d4e9"},
        {0x508bc0,737,"fe469d29672d0e51094b1396069bf37cf020e0a0da3550e6497c55a16cc5d6f0"},
        {0x508eb0,272,"5172fcb01d43cccf428bcaa33b3ed74b0fcc5901854972748ef8f245a8de35e8"},
        {0x509020,150,"a86c238c4468920931708f1e6f01a9d7a418e5a48fdb1555016218c503d0f6bb"},
        {0x1b08b0,572,"0c06410ad89fc22272b63db066b734a3982c226984314a1485c5dea95868a508"},
        {0x25be0,109,"45f0bb1e7a208ab64240e512f545b1e4272cc35f1b86dea23b863d4c4d6197f7"},
        {0x509350,519,"5741c86aa8ab3a1e1775770b2e7130e6bb11b27ff807ecb89f26236e41f1920c"},
    }},0x158},
};
}
