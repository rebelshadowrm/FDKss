#pragma once
#include "application_state.h"
#include <MinHook.h>
#include <array>
#include <atomic>

// Pinned original-Nordics root-scene load observer. No Scene/Actor pointer is followed or
// retained. Copies an incoming native string before forwarding the original call.
// Publication is a completed loader observation, never a current-world assertion.
namespace scene_loads {
inline constexpr std::uintptr_t entry=0x2fe310;
inline constexpr const char *body_hash="ccbe9ec67cdf474d579f483c8f604ea5e3691a2b0e42ef9ef92d1f320a27f578";
inline constexpr const char *tail_hash="bf577b0580e8d2093b292cf69669020dec654f571cb9c1043677e700184e130a";
struct Snapshot {std::uint64_t sequence=0;std::array<char,256> name{};bool succeeded=false;};
using Original=bool (__fastcall *)(void *,const char *);
inline Original original=nullptr;
inline std::uintptr_t image=0;
inline std::atomic<bool> enabled{false};
inline bool attempted=false;
inline SRWLOCK lock=SRWLOCK_INIT;
struct Guard {Guard(){AcquireSRWLockExclusive(&lock);} ~Guard(){ReleaseSRWLockExclusive(&lock);} Guard(const Guard &)=delete;Guard &operator=(const Guard &)=delete;};
inline Snapshot latest;
inline std::array<unsigned char,5> patch{};
inline bool selected(const char *sha) {
    return sha && std::strcmp(sha,"224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246")==0;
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
inline bool __fastcall dispatch(void *self,const char *name) {
    std::array<char,256> copied{};
    bool observed=enabled.load(std::memory_order_acquire) && name_copy(reinterpret_cast<std::uintptr_t>(name),copied);
    // Borrow the incoming path only during its native call. Preserve native AL.
    const auto result=original(self,name);
    if(observed && enabled.load(std::memory_order_acquire)) {
        Guard guard;
        if(enabled.load(std::memory_order_acquire)) {
            latest.name=copied;latest.succeeded=result;
            latest.sequence=latest.sequence==INT64_MAX ? 1 : latest.sequence+1;
        }
    }
    return result;
}
inline bool start(std::uintptr_t base,DWORD owner,const char *sha) {
    const auto *p=application_state::select(sha);
    if(attempted || !selected(sha) || !p || !application_state::context(base,owner,*p) ||
        !application_state::body(base,entry,241,body_hash) ||
        !application_state::body(base,0x2a3770,7725,"266e774e43a455b5a263d59996a4afe7b371f50413593f135efba7d5ee1fe710") ||
        !application_state::body(base,0x1c8280,1612,"d736d2f88b278d53745d3bb2903f00814637c4cc2c67b33a99dec9d2b919aa06"))return false;
    attempted=true;image=base;
    const auto initialized=MH_Initialize();
    if(initialized!=MH_OK && initialized!=MH_ERROR_ALREADY_INITIALIZED)return false;
    auto *target=reinterpret_cast<void *>(base+entry);
    if(MH_CreateHook(target,reinterpret_cast<void *>(&dispatch),reinterpret_cast<void **>(&original))!=MH_OK)return false;
    if(MH_EnableHook(target)!=MH_OK)return false;
    if(!application_state::read(base+entry,patch.data(),patch.size()) || patch[0]!=0xe9) {
        MH_DisableHook(target);return false;
    }
    enabled.store(true,std::memory_order_release);return true;
}
inline bool stop() {
    enabled.store(false,std::memory_order_release);
    if(original && !application_state::body(image,entry,241,body_hash)) {
        std::array<unsigned char,5> current{};
        if(!application_state::read(image+entry,current.data(),current.size()) || current!=patch)return false;
        const auto stopped=MH_DisableHook(reinterpret_cast<void *>(image+entry));
        if(stopped!=MH_OK && stopped!=MH_ERROR_DISABLED)return false;
        if(!application_state::body(image,entry,241,body_hash))return false;
    }
    // Keep trampoline/module storage for late or chained dispatches, as existing
    // resource hooks do. No runtime/Lua pointer is ever used on the worker.
    Guard guard;latest={};return true;
}
inline bool snapshot(std::uintptr_t base,DWORD owner,const char *sha,Snapshot &out) {
    const auto *p=application_state::select(sha);std::array<unsigned char,5> current{};
    if(!enabled.load(std::memory_order_acquire) || !selected(sha) || !p ||
        !application_state::context(base,owner,*p) ||
        !application_state::read(base+entry,current.data(),current.size()) || current!=patch ||
        !application_state::body(base,entry+5,236,tail_hash))return false;
    Guard guard;out=latest;return true;
}
}
