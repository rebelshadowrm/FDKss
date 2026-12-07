#pragma once
#include "application_state.h"
#include <MinHook.h>
#include <atomic>
#include <intrin.h>

// Owned scalar observation at the Daybreak TitleMenu update call. The incoming
// receiver is borrowed only before forwarding; no pointer survives the call.
namespace title_phase {
inline constexpr const char *sha256="089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a";
inline constexpr application_state::Pin entry{0x3764c0,166,"8d1df0a0e6a74268ac156769afe8686812676215a8d160af6b470e5f1ae73236"};
inline constexpr application_state::Pin caller{0x34e00,1109,"07b7a65d851c454576cd9b4897458f84e0691541d0a12153330bf9aa6dd60d4b"};
inline constexpr const char *tail_hash="56bd438fd9c2c3151d5eae4a853e069120e41005635a9b4a06e8968234dfe1f1";
struct Values {std::int32_t position=0,current=0,requested=0,frames=0;};
struct Snapshot {Values values{};std::uint64_t samples=0,tick=0;DWORD update_thread=0;};
using Original=void (__fastcall *)(void *,float);
inline Original original=nullptr;
inline std::uintptr_t image=0;
inline DWORD thread=0;
inline std::atomic<bool> enabled{false},attempted{false};
inline std::array<unsigned char,5> patch{};
inline Snapshot latest{};
inline SRWLOCK lock=SRWLOCK_INIT;
struct Guard {Guard(){AcquireSRWLockExclusive(&lock);}~Guard(){ReleaseSRWLockExclusive(&lock);}Guard(const Guard &)=delete;Guard &operator=(const Guard &)=delete;};
inline bool selected(const char *sha) {return sha && std::strcmp(sha,sha256)==0;}
inline bool copy_entry(std::uintptr_t base,std::uintptr_t self,Values &out) {
    std::uintptr_t identity=0,first=0,main=0;
    if(!self || self>UINTPTR_MAX-0x1a8 || !application_state::read(self,&identity,8) || identity!=self ||
       !application_state::read(self+8,&first,8) || first!=base+0x376570 ||
       !application_state::read(self+0x38,&main,8) || main!=base+0x377570)return false;
    std::int32_t position=0,after=0;std::array<std::int32_t,3> record{};
    if(!application_state::read(self+0x108,&position,4) || position<0 || position>=4 ||
       !application_state::read(self+0xd8+12*position,record.data(),sizeof(record)) ||
       !application_state::read(self+0x108,&after,4) || after!=position ||
       record[0]<0 || record[0]>=26 || record[1]<0 || record[1]>=26 || record[2]<0 || record[2]>0x7ffffff8)return false;
    out={position,record[0],record[1],record[2]};return true;
}
inline void forward(void *self,float delta,std::uintptr_t return_address) {
    Values copied{};
    const bool observed=enabled.load(std::memory_order_acquire) &&
        return_address==image+0x350f9 && copy_entry(image,reinterpret_cast<std::uintptr_t>(self),copied);
    const auto tick=GetTickCount64();
    original(self,delta);
    if(observed && enabled.load(std::memory_order_acquire)) {
        Guard guard;
        if(enabled.load(std::memory_order_acquire)) {
            latest.values=copied;latest.tick=tick;latest.update_thread=GetCurrentThreadId();
            latest.samples=latest.samples==INT64_MAX ? 1 : latest.samples+1;
        }
    }
}
inline void __fastcall dispatch(void *self,float delta) {forward(self,delta,reinterpret_cast<std::uintptr_t>(_ReturnAddress()));}
inline bool start(std::uintptr_t base,DWORD owner,const char *sha) {
    if(!selected(sha))return false;
    const auto *profile=application_state::select(sha);
    if(attempted.load() || !selected(sha) || !profile || !application_state::context(base,owner,*profile) ||
       !application_state::body(base,entry.rva,entry.size,entry.sha256) ||
       !application_state::body(base,caller.rva,caller.size,caller.sha256))return false;
    attempted=true;image=base;thread=owner;
    const auto initialized=MH_Initialize();
    if(initialized!=MH_OK && initialized!=MH_ERROR_ALREADY_INITIALIZED)return false;
    auto *target=reinterpret_cast<void *>(base+entry.rva);
    if(MH_CreateHook(target,reinterpret_cast<void *>(&dispatch),reinterpret_cast<void **>(&original))!=MH_OK || MH_EnableHook(target)!=MH_OK)return false;
    if(!application_state::read(base+entry.rva,patch.data(),patch.size()) || patch[0]!=0xe9) {MH_DisableHook(target);return false;}
    enabled.store(true,std::memory_order_release);return true;
}
inline bool stop() {
    enabled.store(false,std::memory_order_release);
    if(original && !application_state::body(image,entry.rva,entry.size,entry.sha256)) {
        std::array<unsigned char,5> current{};
        if(!application_state::read(image+entry.rva,current.data(),current.size()) || current!=patch)return false;
        const auto stopped=MH_DisableHook(reinterpret_cast<void *>(image+entry.rva));
        if(stopped!=MH_OK && stopped!=MH_ERROR_DISABLED)return false;
        if(!application_state::body(image,entry.rva,entry.size,entry.sha256))return false;
    }
    // Forwarding storage is pinned by the Framework attachment, including late calls.
    Guard guard;latest={};return true;
}
inline bool snapshot(std::uintptr_t base,DWORD owner,const char *sha,Snapshot &out) {
    if(!selected(sha))return false;
    const auto *profile=application_state::select(sha);std::array<unsigned char,5> current{};
    if(!enabled.load(std::memory_order_acquire) || !selected(sha) || !profile ||
       !application_state::context(base,owner,*profile) ||
       !application_state::body(base,caller.rva,caller.size,caller.sha256) ||
       !application_state::read(base+entry.rva,current.data(),current.size()) || current!=patch ||
       !application_state::body(base,entry.rva+5,entry.size-5,tail_hash))return false;
    Guard guard;out=latest;return true;
}
}
