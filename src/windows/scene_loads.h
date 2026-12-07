#pragma once
#include "application_state.h"
#include "code_integrity.h"
#include <MinHook.h>
#include <array>
#include <atomic>
#include <intrin.h>

// Independently pinned root-scene load observers. No Scene/Actor pointer is followed or
// retained. Copies an incoming native string before forwarding the original call.
// Publication is a completed loader observation, never a current-world assertion.
namespace scene_loads {
struct Profile {
    const char *sha256;
    application_state::Pin loader;
    const char *tail_hash;
    std::array<application_state::Pin,15> dependencies;
    unsigned caller_return=0; // Zero: all calls. Otherwise one proved native callsite.
    unsigned register_arguments=2; // Preserve every consumed GPR argument of the pinned body.
};
inline constexpr Profile profiles[] = {
    {"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",
     {0x2fe310,241,"ccbe9ec67cdf474d579f483c8f604ea5e3691a2b0e42ef9ef92d1f320a27f578"},
     "bf577b0580e8d2093b292cf69669020dec654f571cb9c1043677e700184e130a", {{
        {0x2a3770,7725,"266e774e43a455b5a263d59996a4afe7b371f50413593f135efba7d5ee1fe710"},
        {0x1c8280,1612,"d736d2f88b278d53745d3bb2903f00814637c4cc2c67b33a99dec9d2b919aa06"}}}},
    {"089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a",
     {0x40f8a0,4883,"a6449b01da09e539818250f8f34949412cc902f7b90115080cc9dfb2f9dcb310"},
     "6c3b55a6e49a23f7f69c3a97d2216bb56b6878f5c621d07b417c703d7c911f77", {{
        {0x20c920,5918,"cb94572c2d8965025c26005eeb0e7a0c09dd9366c3a016c41834eca676cfd495"},
        {0x238310,1297,"51a7278622adff200f4fce43c6ee30e0674f0923b5f46873416946e3aa8fd216"},
        {0x412610,859,"eef9f5f60f31bf1a5316efb5d83ab9f93748277a670edf433d451e9ae90d59bf"},
        {0x98560,326,"76d4870090daf38ee607cd25e92dbcb13e409020b7c31246604687dab54d7375"},
        {0x44e2f0,456,"26725e744a4b9a106eab414f6e415793428d53e8dea8883e9511c0ad7b6afadd"},
        {0x238c40,239,"d26cf4ee7da852a9da3829613a1070e9654d39b85ecdf775bada60d7d5e7d3c7"},
        {0x238ab0,390,"e33fc89eadad751204f2582932566c5147bf01151f7fc6d5b655f17a747950d9"}}},0x20cedb},
    {"2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27",
     {0x59e960,5349,"598445c29e146625cd8107ab1b05987444d3e262b561acdf7a418754da3bd47b"},
     "a8480589435c9526d03bc505835e9df254270fd6ff304b706de865c95f04fb19", {{
        {0x295a30,8837,"f60c1dd4b5551e610c66d5125652c8fb026d6722bfb10c99f2a72204efab9fe5"},
        {0x2d5230,697,"5ced8c84dec509f261854583c6373b8608d1d097c9c67ff4b31a1f64b06e7eae"},
        {0x5a1a50,881,"845f922f4d1b884107bd2d800d3e0e52b6b16f410698c6cea1cf46cc264bf58e"},
        {0xb6920,331,"0d50e0e363e82c06873fbcfc380211288828ad31cf401eed98d61fc569a1d8e4"},
        {0x599870,803,"d0a3660322eab3c3fe610907970aa7bc9ce67a048e21ee1f49bf9cb7a5d6709c"},
        {0x2d5870,115,"5784b106677ac95a033becbe798fbc9766dee950149fe632d740c8de4bbd5784"},
        {0x2d56e0,392,"aaec3847cf0163d2a225ee8f1a63930e28629aa4ed28dde9e54cb8320328549c"}}},0x296230},
    {"34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",
     {0x3656a0,257,"f4d52f3916e69f6d2ed7836c6a3c6309a855d477a8607e42297eb92a9df0ecdd"},
     "424ae82e3b57a0b0340654adbba780548de40b688fc202ce411fef4d095b9d14", {{
        {0x300340,8644,"b7bf6d8f61624a5391595c0ea06807566744d483d83595ba444faec7d50a42bd"},
        {0x363980,1008,"18c94827b7680944883d9aee4787346230429f135a1344fb8363f23c6e133d5e"},
        {0x774690,3248,"a5ba91e2d10d344235880ee4acc51b36f84e396c3f689b78b5753467d9e5b4d2"},
        {0x21f980,17594,"90cfbd500f21c4138cb9baebc5d684da5fddf8326e95d1a92e2a9bf4a96fe54f"},
        {0x7543c0,4593,"c64053b4e918762e5294458335211ae96d9cea4e2f6bde337c229a6414550d3e"}}},0x300c64},
    {"d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b",
     {0x6a0310,2655,"7c3056e6e5aa7ac85f0d8bc297865e8d28a90d55dc6e0ac6592bf24352fc18d0"},
     "8db59a615bb1552168f092a63a49814230afd2353b1b8aefa592d551e6230de3", {{
        {0x69b930,831,"21876669f8b276c8405950b1f26920f16718739bea472fe8505ff8ba9778b562"},
        {0x32e080,6043,"9c7b6840336fbff093e53bf2c32e2304f0905d27d2885fd78b16313ae92bef03"},
        {0x67c90,6853,"4793a8f8fefc4e9811956f9658285d9ddc95ab112dc484adbb3e9ee5286308c9"},
        {0x325a40,2159,"20a3f50b556cf0c815c0ee052f9f14d3618d8341981d1f8db8b2245469c211c8"},
        {0x370b00,689,"da39314ab592ded474b8f30e2f36e15cb57ae055471ae8bf12993272f857dc98"},
        {0x69c480,1021,"72bfbd60ba134f9b353b9221a828accfb6c33a396c868be6e105ae220d29cb0e"}}},0x32e46a,4},
    {"3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610",
     {0x50d3c0,6035,"59f7048d584c7ec6691828d098ff315392661121c2cdc61b60b07f72731e05d3"},
     "ade7a96dd818b3b49d1a48972e0aae8fd9513dcd3d921e8237a8e5469b7b7e71", {{
        {0x1abd10,7535,"83a1143cb51a418c3af4ad86b7f72a021bdc9003e0137e4a8be52f110ca9516d"},
        {0x1d27e0,845,"45fb7e28924137ab10e4be4b62bd9fd2e8297542fb7952bedba8b4d52f542d44"},
        {0x508180,1227,"7e8da2d1e26406af765bfdbac26b28e08b73bb06e59467af449688d2040c11be"},
        {0x1d3180,116,"cf9971f175cfc70a79faa2629590c04257abc2527d938983e64479a1ba18b50c"},
        {0x1d2f00,626,"5467ee7ca3a8f040ad3edcf014c77c9d96817c159669adec90771a737ae541c7"},
        {0x508bc0,737,"fe469d29672d0e51094b1396069bf37cf020e0a0da3550e6497c55a16cc5d6f0"},
        {0x5089f0,109,"68e79bf29782f11cac3a441f9c95a7bed8dc6e538d7c316cb50c1f5c44c29f8b"},
        {0x1d3640,96,"872d15367732f9388cc1e4345c663b2b5feb73e3ea787f019562aab12d3ac41e"},
        {0x510ce0,96,"c3392a4c9fde4af5dd5aa6f91d54be5e21263e8803b79f021cea6bafd4055475"},
        {0x510d40,267,"2d9b3b66d92786570989ee21c3f16dc8c71dec87a459dab33ebcc9c2021f7cde"},
        {0x54f750,881,"45873b8d3c6caf80ed847436c0ef52ba26cbfe6c68e33fe89d247dd8ef205032"},
        {0x550270,459,"d434231f6e309e3b2e905b6ed9457687942b938aabfcacab571be4a129d35348"},
        {0x550440,1525,"267d2e5c6e2a2a82369ed1a90db29cf1de1e473a665f27a29bf8d4839544369e"},
        {0x1a3330,2155,"c2bf325afb19989c066c1f481f63a3178b96b0bd6dd948a0fdf82f887e9aedab"},
        {0x3e650,13669,"511302b24464ae03e39d3459825a88ebc3d1e38a67edd17bb0c47153a093e04b"}}},0x1ac6f7,2}
};
inline const Profile *select(const char *sha) {
    if(sha)for(const auto &p:profiles)if(std::strcmp(sha,p.sha256)==0)return &p;
    return nullptr;
}
inline bool selected(const char *sha) {return select(sha)!=nullptr;}
inline bool originals(std::uintptr_t base,const Profile &profile) {
    const auto &pin=profile.loader;
    if(!code_integrity::body(base,pin.rva,pin.size,pin.sha256))return false;
    for(const auto &dependency:profile.dependencies)
        if(dependency.size && !code_integrity::body(base,dependency.rva,dependency.size,dependency.sha256))return false;
    return true;
}
struct Snapshot {std::uint64_t sequence=0;std::array<char,256> name{};bool succeeded=false;};
inline constexpr std::size_t history_capacity=32;
struct Journal {
    std::array<Snapshot,history_capacity> rows{};
    std::uint64_t sequence=0;
    bool sequence_wrapped=false;

    std::uint64_t first_sequence() const {
        return sequence>rows.size() ? sequence-rows.size()+1 : (sequence ? 1 : 0);
    }
    const Snapshot &at(std::uint64_t sequence_number) const {
        return rows[(sequence_number-1)%rows.size()];
    }
    Snapshot last() const {return sequence ? at(sequence) : Snapshot{};}

    void append(const std::array<char,256> &name,bool succeeded) {
        if(sequence==INT64_MAX) {
            sequence=0;
            sequence_wrapped=true;
        }
        const auto index=sequence++%rows.size();
        rows[index]={sequence,name,succeeded};
    }
};
using Original=bool (__fastcall *)(void *,const char *);
using OriginalFour=bool (__fastcall *)(void *,const char *,std::uintptr_t,std::uintptr_t);
inline Original original=nullptr;
inline OriginalFour original_four=nullptr;
inline std::uintptr_t image=0;
inline const Profile *active=nullptr;
inline std::atomic<bool> enabled{false};
inline std::atomic<bool> attempted{false};
inline SRWLOCK lock=SRWLOCK_INIT;
struct Guard {Guard(){AcquireSRWLockExclusive(&lock);} ~Guard(){ReleaseSRWLockExclusive(&lock);} Guard(const Guard &)=delete;Guard &operator=(const Guard &)=delete;};
inline Journal journal;
inline std::array<unsigned char,5> patch{};
inline bool caller_selected(std::uintptr_t caller) {
    return !active || !active->caller_return || caller==image+active->caller_return;
}
inline bool name_copy(std::uintptr_t address,std::array<char,256> &name) {
    if(!address || address>UINTPTR_MAX-name.size())return false;
    for(std::size_t i=0;i<name.size();++i) {
        unsigned char c=0;
        if(!application_state::read(address+i,&c,1))return false;
        if(!c){name[i]=0;return i!=0;}
        // Current contract accepts printable ASCII identifiers only.
        if(c<32 || c>126)return false;
        name[i]=static_cast<char>(c);
    }
    return false;
}
inline void publish(bool observed,const std::array<char,256> &copied,bool result) {
    if(observed && enabled.load(std::memory_order_acquire)) {
        Guard guard;
        if(enabled.load(std::memory_order_acquire))journal.append(copied,result);
    }
}
inline bool __fastcall dispatch(void *self,const char *name) {
    std::array<char,256> copied{};
    const bool observed=enabled.load(std::memory_order_acquire) &&
        caller_selected(reinterpret_cast<std::uintptr_t>(_ReturnAddress())) &&
        name_copy(reinterpret_cast<std::uintptr_t>(name),copied);
    const auto result=original(self,name);
    publish(observed,copied,result);return result;
}
inline bool __fastcall dispatch_four(void *self,const char *name,std::uintptr_t third,std::uintptr_t fourth) {
    std::array<char,256> copied{};
    const bool observed=enabled.load(std::memory_order_acquire) &&
        caller_selected(reinterpret_cast<std::uintptr_t>(_ReturnAddress())) &&
        name_copy(reinterpret_cast<std::uintptr_t>(name),copied);
    // Opaque extra register values are forwarded unchanged, never followed or retained.
    const auto result=original_four(self,name,third,fourth);
    publish(observed,copied,result);return result;
}
// Attach-time code-only setup observes initialization loads before the first
// Framework update. No engine receiver/root is read and no game function called.
// Owner/build/storage context is still required by the public snapshot binding.
inline bool start_code(std::uintptr_t base,const char *sha) {
    const auto *profile=select(sha);
    if(attempted || !base || !profile || (profile->register_arguments!=2 && profile->register_arguments!=4) || !originals(base,*profile))return false;
    HMODULE pinned=nullptr;
    if(!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_PIN,
            reinterpret_cast<LPCWSTR>(&dispatch),&pinned))return false;
    attempted=true;image=base;active=profile;
    const auto initialized=MH_Initialize();
    if(initialized!=MH_OK && initialized!=MH_ERROR_ALREADY_INITIALIZED)return false;
    auto *target=reinterpret_cast<void *>(base+active->loader.rva);
    auto *detour=active->register_arguments==4 ? reinterpret_cast<void *>(&dispatch_four) : reinterpret_cast<void *>(&dispatch);
    auto **forwarding=active->register_arguments==4 ? reinterpret_cast<void **>(&original_four) : reinterpret_cast<void **>(&original);
    if(MH_CreateHook(target,detour,forwarding)!=MH_OK)return false;
    if(MH_EnableHook(target)!=MH_OK)return false;
    if(!application_state::read(base+active->loader.rva,patch.data(),patch.size()) || patch[0]!=0xe9) {
        MH_DisableHook(target);return false;
    }
    enabled.store(true,std::memory_order_release);return true;
}
inline bool start(std::uintptr_t base,DWORD owner,const char *sha) {
    const auto *p=application_state::select(sha);
    return p && application_state::context(base,owner,*p) && start_code(base,sha);
}
inline bool stop() {
    enabled.store(false,std::memory_order_release);
    const bool forwarding=active && (active->register_arguments==4 ? original_four!=nullptr : original!=nullptr);
    if(forwarding && !code_integrity::body(image,active->loader.rva,active->loader.size,active->loader.sha256)) {
        std::array<unsigned char,5> current{};
        if(!application_state::read(image+active->loader.rva,current.data(),current.size()) || current!=patch)return false;
        const auto stopped=MH_DisableHook(reinterpret_cast<void *>(image+active->loader.rva));
        if(stopped!=MH_OK && stopped!=MH_ERROR_DISABLED)return false;
        if(!code_integrity::body(image,active->loader.rva,active->loader.size,active->loader.sha256))return false;
    }
    // Keep trampoline/module storage for late or chained dispatches, as existing
    // resource hooks do. No runtime/Lua pointer is ever used on the worker.
    Guard guard;journal={};return true;
}
inline bool checked_context(std::uintptr_t base,DWORD owner,const char *sha) {
    const auto *p=application_state::select(sha);std::array<unsigned char,5> current{};
    const auto *profile=select(sha);
    return enabled.load(std::memory_order_acquire) && profile && active==profile && p && base==image &&
        application_state::context(base,owner,*p) &&
        application_state::read(base+profile->loader.rva,current.data(),current.size()) && current==patch &&
        code_integrity::body(base,profile->loader.rva+5,profile->loader.size-5,profile->tail_hash);
}
inline bool snapshot(std::uintptr_t base,DWORD owner,const char *sha,Snapshot &out) {
    out={};
    if(!checked_context(base,owner,sha))return false;
    Guard guard;
    if(!enabled.load(std::memory_order_acquire))return false;
    out=journal.last();
    return true;
}
inline bool history(std::uintptr_t base,DWORD owner,const char *sha,Journal &out) {
    out={};
    if(!checked_context(base,owner,sha))return false;
    Guard guard;
    if(!enabled.load(std::memory_order_acquire))return false;
    out=journal;
    return true;
}
}
