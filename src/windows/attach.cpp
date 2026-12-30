#include "actor_construction.h"
#include "framework_bridge.h"
#include "framework_profiles.h"
#include "application_state.h"
#include "application_viewport.h"
#include "application_timing.h"
#include "framework_timing.h"
#include "scene_loads.h"
#include "current_scene.h"
#include "scene_inventory.h"
#include "nordics_boss_actor.h"
#include "scene_actor_metadata.h"
#include "scene_actor_spatial.h"
#include "scene_actor_details.h"
#include "inventory_counts.h"
#include "item_definitions.h"
#include "orbment_slots.h"
#include "quartz_slots.h"
#include "controlled_character.h"
#include "horizon_position.h"
#include "turn_battle.h"
#include "kyoto_player_health.h"
#include "kyoto_wave_battle.h"
#include "vector_rotation.h"
#include "scene_actors.h"
#include "title_phase.h"
#include "actor_hooks.h"
#include "placement_hooks.h"
#include "resource_hooks.h"
#include "native_math.h"
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include "fdkss/api.h"
#include "../runtime_control.h"
#include "sky1.h"
#include "sky2.h"
#include "engine_property_schema.h"
#include "console.h"
#include "content.h"
#include "program_lifetimes.h"
#include "commands.h"
#include "scripts.h"
#include "vm_hooks.h"
#include "input.h"
#include "overlay.h"
#include <atomic>
#include <chrono>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_set>
#include <vector>
#if defined(FDKSS_TEST_PROFILE)
#include "test_profile.h"
#endif

namespace {
enum class Driver { steam_callbacks, application_update, framework_frame };
enum class Extension { none, sky_first, sky_second };
using FrameContract = bool (*)(framework_bridge::Profile &);
bool frame_contract(framework_bridge::Profile &contract, std::uint32_t image_size,
                    std::uint32_t frame, std::uint32_t root, std::uint32_t table,
                    std::uint32_t thread, std::span<const unsigned char> body, std::uint32_t delta = 0x3c) {
    const auto image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    if (!image) return false;
    const auto *dos = reinterpret_cast<const IMAGE_DOS_HEADER *>(image);
    if (dos->e_magic != IMAGE_DOS_SIGNATURE || dos->e_lfanew <= 0 || dos->e_lfanew > 0x1000) return false;
    const auto *pe = reinterpret_cast<const IMAGE_NT_HEADERS64 *>(image + dos->e_lfanew);
    if (pe->Signature != IMAGE_NT_SIGNATURE || pe->FileHeader.Machine != IMAGE_FILE_MACHINE_AMD64 ||
        pe->OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC ||
        pe->OptionalHeader.SizeOfImage != image_size) return false;
    // Independently verified Framework root, primary table, main-thread ID and
    // float passed to Application phases. Actor worker identity is a different field.
    contract = {image, image_size, frame, root, table, thread, delta, body};
    return true;
}
bool pn_frame_contract(framework_bridge::Profile &contract) {
    return frame_contract(contract, framework_profiles::pn_image_size,
                          0x761520, 0xe26950, 0xb70230, 0xe260f8, framework_profiles::pn_frame_body);
}
bool ysx_frame_contract(framework_bridge::Profile &contract) {
    return frame_contract(contract, framework_profiles::ysx_image_size,
                          0x6a8cf0, 0xd0bb90, 0xa86988, 0xd0b658, framework_profiles::ysx_frame_body);
}
bool daybreak1_frame_contract(framework_bridge::Profile &contract) {
    return frame_contract(contract, framework_profiles::daybreak1_image_size,
                          0x3ffdb0, 0x90edf0, 0x7dd8a8, 0x90ec38, framework_profiles::daybreak1_frame_body);
}
bool daybreak2_frame_contract(framework_bridge::Profile &contract) {
    return frame_contract(contract, framework_profiles::daybreak2_image_size,
                          0x586e30, 0xa7ebf0, 0x93e978, 0xa7eaa0, framework_profiles::daybreak2_frame_body);
}
bool kyoto_frame_contract(framework_bridge::Profile &contract) {
    return frame_contract(contract, framework_profiles::kyoto_image_size,
                          0x4f7f10, 0xb6dd80, 0xa3bd38, 0xb6b048, framework_profiles::kyoto_frame_body, 0x38);
}
bool horizon_frame_contract(framework_bridge::Profile &contract) {
    return frame_contract(contract, framework_profiles::horizon_image_size,
                          0x6717b0, 0xd61418, 0xb67c50, 0xd6135c, framework_profiles::horizon_frame_body, 0x40);
}
#if defined(FDKSS_TEST_FRAME_PROFILE)
bool fixture_frame_contract(framework_bridge::Profile &contract) {
    using Provider = const framework_bridge::Profile *(__cdecl *)();
    const auto provider = reinterpret_cast<Provider>(GetProcAddress(GetModuleHandleW(nullptr), "TestFrameworkProfile"));
    const auto value = provider ? provider() : nullptr;
    if (!value) return false;
    contract = *value;
    return true;
}
#endif
struct Profile {
    const wchar_t *file;
    const char *name;
    const char *sha256;
    Driver driver = Driver::steam_callbacks;
    Extension extension = Extension::none;
    FrameContract frame_contract = nullptr;
    bool sky_extensions() const { return extension != Extension::none; }
    bool second_sky() const { return extension == Extension::sky_second; }
    const char *source() const {
        switch (driver) {
        case Driver::application_update: return "fdk.application.update";
        case Driver::framework_frame: return "fdk.framework.frame";
        default: return "steam.callbacks";
        }
    }
};
constexpr Profile profiles[] = {
#if defined(FDKSS_TEST_PROFILE)
#if defined(FDKSS_TEST_FRAME_PROFILE)
    {L"fdkss_framework_platform_fixture.exe", "FDKss framework platform test host", FDKSS_TEST_SHA256,
     Driver::framework_frame, Extension::none, fixture_frame_contract
    },
#else
    {L"fdkss_adapter_fixture.exe", "FDKss adapter test host", FDKSS_TEST_SHA256,
#if defined(FDKSS_TEST_ENGINE_PROFILE)
     Driver::application_update, Extension::sky_first
#else
     Driver::steam_callbacks, Extension::none
#endif
    },
#endif
#endif
    {L"sora_1st.exe", "Trails in the Sky 1st Chapter",
     "4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf", Driver::application_update, Extension::sky_first},
    {L"sora_2nd.exe", "Trails in the Sky 2nd Chapter",
     "d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf", Driver::application_update, Extension::sky_second},
    {L"ysx_pn.exe", "Ys X - Proud Nordics",
     "34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e",
     Driver::framework_frame, Extension::none, pn_frame_contract},
    {L"ysx.exe", "Ys X - Nordics",
     "224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246",
     Driver::framework_frame, Extension::none, ysx_frame_contract},
    {L"kuro.exe", "Trails through Daybreak",
     "089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a",
     Driver::framework_frame, Extension::none, daybreak1_frame_contract},
    {L"kuro2.exe", "Trails through Daybreak II",
     "2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27",
     Driver::framework_frame, Extension::none, daybreak2_frame_contract},
    {L"kyoto_xanadu.exe", "Kyoto Xanadu",
     "3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610",
     Driver::framework_frame, Extension::none, kyoto_frame_contract},
    {L"kai.exe", "Trails beyond the Horizon",
     "d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b",
     Driver::framework_frame, Extension::none, horizon_frame_contract}
};
using Pump = void (__cdecl *)(void);
using Update = std::uintptr_t (__fastcall *)(void *, float);
std::atomic<Pump> original{nullptr};
std::atomic<Update> original_update{nullptr};
std::atomic<DWORD> owner{0};
std::atomic<bool> installed{false};
std::atomic<unsigned> commands{0};
constexpr unsigned command_stop = 1, command_reload = 2, command_detach = 4;
void **hook_slot = nullptr;
std::mutex attachment_mutex;
std::ofstream logfile;
std::filesystem::path mods_directory;
const Profile *profile = nullptr;
fdkss_runtime *runtime = nullptr;
std::vector<std::string> loaded_mod_names;
bool attempted = false;
bool vm_installed = false;
inline constexpr std::size_t vm_dispatch_size=95;
inline constexpr char vm_dispatch_sha256[]="30b1ec70041d4a6d3629b82933a84ef144707babb572b1ea048eced92042de06";
sky1_scripts::CatalogProfile sky2_catalog{0xc60e58, 0xb12fd0, 0xc60ec0, 0xb1ad08, 0xa0};
bool reload_down = false;
bool stop_down = false;
auto last_tick = std::chrono::steady_clock::now();
std::uint64_t update_count = 0;
double current_delta = 0;
thread_local bool in_callback = false;

void FDKSS_CALL logger(void *, const char *mod, const char *message) {
    logfile << '[' << mod << "] " << message << '\n';
    logfile.flush();
    developer_overlay::log(mod, message);
}
int FDKSS_CALL game_name(void *, const char *, char *out, size_t capacity) {
    const int count = std::snprintf(out, capacity, "%s", profile->name);
    return count < 0 || static_cast<size_t>(count) >= capacity;
}
int FDKSS_CALL build_hash(void *, const char *, char *out, size_t capacity) {
    const int count = std::snprintf(out, capacity, "%s", profile->sha256);
    return count < 0 || static_cast<size_t>(count) >= capacity;
}
int FDKSS_CALL update_info(void *, const char *, char *out, size_t capacity) {
    const int count = std::snprintf(out, capacity,
        "{\"source\":\"%s\",\"thread\":%lu,\"count\":%llu,\"delta_seconds\":%.9g}",
        profile->source(),
        static_cast<unsigned long>(owner.load()), static_cast<unsigned long long>(update_count), current_delta);
    return count < 0 || static_cast<size_t>(count) >= capacity;
}
int FDKSS_CALL capability_info(void *, const char *, char *out, size_t capacity) {
    // Registration scope; each operation retains its own live availability guards.
    const int count = std::snprintf(out, capacity,
        "{\"update_source\":\"%s\",\"engine_properties\":%s,\"actor_api\":%s,\"vm_api\":%s,\"application_state\":%s,\"application_viewport\":%s,\"application_timing\":%s,\"framework_timing\":%s,\"scene_loads\":%s,\"title_phase\":%s,\"current_scene\":%s,\"scene_inventory\":%s,\"scene_actors\":%s,\"scene_actor_metadata\":%s,\"scene_actor_spatial\":%s}",
        profile->source(), profile->sky_extensions() ? "true" : "false",
        profile->sky_extensions() ? "true" : "false", profile->sky_extensions() ? "true" : "false",
        application_state::select(profile->sha256) ? "true" : "false",
        application_viewport::select(profile->sha256) ? "true" : "false",
        application_timing::select(profile->sha256) ? "true" : "false",
        framework_timing::select(profile->sha256) ? "true" : "false",
        scene_loads::enabled.load() ? "true" : "false",title_phase::enabled.load() ? "true" : "false",
        current_scene::select(profile->sha256) && scene_loads::enabled.load() ? "true" : "false",
        scene_inventory::select(profile->sha256) && scene_loads::enabled.load() ? "true" : "false",
        scene_actors::select(profile->sha256) && scene_loads::enabled.load() ? "true" : "false",
        scene_actor_metadata::select(profile->sha256) && scene_loads::enabled.load() ? "true" : "false",
        scene_actor_spatial::select(profile->sha256) && scene_loads::enabled.load() ? "true" : "false");
    return count < 0 || static_cast<size_t>(count) >= capacity;
}
template<bool Tree,scene_inventory::GroupCopy Groups=scene_inventory::GroupCopy::none>
int FDKSS_CALL scene_inventory_copy(void *,const fdkss_value *args,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    using scene_inventory::GroupCopy;
    static_assert(Groups==GroupCopy::none || Tree);
    try {
        scene_inventory::Snapshot copy{};
        const bool option=Tree && count==1 && args && args[0].type==FDKSS_BOOLEAN;
        const bool with_classes=option && args[0].boolean;
        if((count && !option) || !emit || !scene_inventory::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),profile->sha256,copy,Tree,with_classes,Groups)) {
            std::snprintf(error,capacity,"Scene inventory requires valid selection and verified owner/build/body/metadata/copy context");return 1;
        }
        fdkss_value value{};
        if(!copy.available){value.type=FDKSS_NIL;return emit(sink,&value);}
        value.type=FDKSS_INTEGER;value.integer=copy.actor_count;if(emit(sink,&value))return 1;
        value.integer=copy.scene_count;if(emit(sink,&value))return 1;
        const auto emit_rows=[&](const auto *data,std::size_t size) {
            value.type=FDKSS_STRING;
            value.string=size ? reinterpret_cast<const char *>(data) : "";
            value.string_size=size*sizeof(*data);
            return emit(sink,&value);
        };
        if constexpr(Tree) {
            if(emit_rows(copy.nodes.data(),copy.nodes.size()))return 1;
            if(with_classes && (emit_rows(copy.classes.data(),copy.class_count) ||
                               emit_rows(copy.node_class_counts.data(),copy.node_class_counts.size())))return 1;
            if constexpr(Groups!=GroupCopy::none) {
                if(emit_rows(copy.node_group_counts.data(),copy.node_group_counts.size()))return 1;
            }
            if constexpr(Groups==GroupCopy::members)
                return emit_rows(copy.group_member_counts.data(),copy.group_member_counts.size());
            return 0;
        } else {
            return emit_rows(copy.classes.data(),copy.class_count);
        }
    } catch(...) {
        std::snprintf(error,capacity,"scene inventory copied-storage failure");return 1;
    }
}
int FDKSS_CALL scene_actor_ancestry_copy(void *,const fdkss_value *args,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    const auto *inventory=scene_inventory::select(profile->sha256);
    if(!inventory || !args || count!=1 || !emit || args[0].type!=FDKSS_STRING || !args[0].string ||
       !scene_actor_details::valid_class({args[0].string,args[0].string_size})) {
        std::snprintf(error,capacity,"Scene Actor ancestry expects a pinned profile and one class name");
        return 1;
    }
    const auto *type=scene_inventory::actor_type(*inventory,{args[0].string,args[0].string_size});
    fdkss_value value{};
    if(!type) {
        value.type=FDKSS_NIL;
        return emit(sink,&value);
    }
    scene_inventory::Ancestry names{};
    const auto length=scene_inventory::actor_ancestry(*inventory,*type,names);
    if(!length) {
        std::snprintf(error,capacity,"Invalid pinned Scene Actor ancestry");
        return 1;
    }
    std::array<char,128*scene_inventory::max_ancestry> encoded{};
    auto *last=encoded.data();
    for(std::size_t i=0;i<length;++i) {
        if(i)*last++='\n';
        last=std::copy(names[i].begin(),names[i].end(),last);
    }
    value.type=FDKSS_STRING;
    value.string=encoded.data();
    value.string_size=static_cast<std::size_t>(last-encoded.data());
    return emit(sink,&value);
}
int FDKSS_CALL scene_actors_copy(void *,const fdkss_value *,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    try {
        scene_actors::Snapshot copy{};
        if(count || !emit || !scene_actors::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),profile->sha256,copy)) {
            std::snprintf(error,capacity,"scene actors requires verified owner/build/body/metadata/copy context and no arguments");return 1;
        }
        fdkss_value value{};
        if(!copy.available){value.type=FDKSS_NIL;return emit(sink,&value);}
        value.type=FDKSS_INTEGER;value.integer=static_cast<std::int64_t>(copy.actors.size());if(emit(sink,&value))return 1;
        value.integer=copy.scene_count;if(emit(sink,&value))return 1;
        value.type=FDKSS_STRING;value.string=reinterpret_cast<const char *>(copy.actors.data());
        value.string_size=copy.actors.size()*sizeof(scene_actors::Record);return emit(sink,&value);
    } catch(...) {
        std::snprintf(error,capacity,"scene actors copied-storage failure");return 1;
    }
}
template<class Snapshot> int emit_actor_metadata(const Snapshot &copy,fdkss_result_fn emit,void *sink) {
    fdkss_value value{};
    if(!copy.available){value.type=FDKSS_NIL;return emit(sink,&value);}
    value.type=FDKSS_INTEGER;value.integer=static_cast<std::int64_t>(copy.actors.size());if(emit(sink,&value))return 1;
    value.integer=copy.scene_count;if(emit(sink,&value))return 1;
    value.integer=copy.string_count;if(emit(sink,&value))return 1;
    value.integer=copy.hash_mask;if(emit(sink,&value))return 1;
    value.type=FDKSS_STRING;value.string=reinterpret_cast<const char *>(copy.actors.data());
    value.string_size=copy.actors.size()*sizeof(copy.actors[0]);return emit(sink,&value);
}
int FDKSS_CALL scene_actor_metadata_copy(void *,const fdkss_value *,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    try {
        scene_actor_metadata::Snapshot copy{};
        if(count || !emit || !scene_actor_metadata::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),profile->sha256,copy)) {
            std::snprintf(error,capacity,"scene actor metadata requires verified owner/build/body/copy context and no arguments");return 1;
        }
        return emit_actor_metadata(copy,emit,sink);
    } catch(...) {
        std::snprintf(error,capacity,"scene actor metadata copied-storage failure");return 1;
    }
}
int FDKSS_CALL scene_actor_name_count(void *, const fdkss_value *args, size_t count,
    fdkss_result_fn emit, void *sink, char *error, size_t capacity) {
    try {
        if (!emit || !args || (count!=2 && count!=3) || args[0].type!=FDKSS_INTEGER ||
            args[0].integer<1 || args[0].integer>2 || args[1].type!=FDKSS_STRING ||
            !args[1].string || args[1].string_size>31 ||
            (count==3 && args[2].type!=FDKSS_NIL && (args[2].type!=FDKSS_STRING || !args[2].string ||
             !scene_actor_details::valid_class({args[2].string,args[2].string_size})))) {
            std::snprintf(error,capacity,"Actor name count expects a saved string slot, bytes and optional exact class");
            return 1;
        }
        const auto slot=static_cast<unsigned>(args[0].integer);
        const std::string_view name(args[1].string,args[1].string_size);
        const auto class_name=count==3 && args[2].type==FDKSS_STRING ?
            std::string_view(args[2].string,args[2].string_size) : std::string_view{};
        scene_actor_metadata::NameCount copy{};
        if (!scene_actor_metadata::count_name(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),
                                               profile->sha256,slot,name,class_name,copy)) {
            std::snprintf(error,capacity,"Actor name count requires verified owner/build/body/copy context and slot");
            return 1;
        }
        fdkss_value result{};
        if (!copy.available) return emit(sink,&result);
        result.type=FDKSS_INTEGER;
        result.integer=copy.count;
        if (emit(sink,&result)) return 1;
        result.integer=copy.scene_count;
        return emit(sink,&result);
    } catch (...) {
        std::snprintf(error,capacity,"Actor name count copied-storage failure");
        return 1;
    }
}
bool verified_dispatch_owner(std::uintptr_t image,DWORD thread);

int emit_actor_details(const scene_actor_details::Selection &selection,fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    try {
        const auto image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
        const auto thread=owner.load();
        const bool kyoto_slot=selection.kyoto_slot() ||
            (selection.selected_status==scene_actor_details::SelectedStatus::health &&
             kyoto_player_health::supported(profile->sha256));
        scene_actor_details::Snapshot copy{};
        if(!emit || (kyoto_slot && (thread!=GetCurrentThreadId() || !verified_dispatch_owner(image,thread))) ||
           !scene_actor_details::copy(image,thread,profile->sha256,copy,selection) ||
           (kyoto_slot && !verified_dispatch_owner(image,thread))) {
            std::snprintf(error,capacity,"scene actor details requires verified owner/build/body/copy context");return 1;
        }
        if(selection.slot_read==scene_actor_details::SlotRead::enemy_health) {
            fdkss_value value{};
            if(copy.enemy_health) {
                value.type=FDKSS_STRING;
                value.string=reinterpret_cast<const char *>(&*copy.enemy_health);
                value.string_size=sizeof(*copy.enemy_health);
            }
            return emit(sink,&value);
        }
        if(selection.slot_read==scene_actor_details::SlotRead::kyoto_keys) {
            fdkss_value value{};
            if(!copy.kyoto_keys)return emit(sink,&value);
            value.type=FDKSS_INTEGER;
            value.integer=copy.kyoto_keys->actor_selector;
            if(emit(sink,&value))return 1;
            if(copy.kyoto_keys->status_key)value.integer=*copy.kyoto_keys->status_key;
            else value={};
            return emit(sink,&value);
        }
        if(emit_actor_metadata(copy,emit,sink))return 1;
        if(selection.include_tree) {
            if(copy.available) {
                fdkss_value value{};
                value.type=FDKSS_STRING;
                value.string=copy.scene_indices.empty() ? "" : reinterpret_cast<const char *>(copy.scene_indices.data());
                value.string_size=copy.scene_indices.size()*sizeof(copy.scene_indices[0]);
                if(emit(sink,&value))return 1;
                value.string=reinterpret_cast<const char *>(copy.nodes.data());
                value.string_size=copy.nodes.size()*sizeof(copy.nodes[0]);
                const bool filtered_page=selection.page && !selection.class_name.empty();
                if(selection.include_slots || filtered_page) {
                    if(emit(sink,&value))return 1;
                    value.string=copy.matched_slots.empty() ? "" : reinterpret_cast<const char *>(copy.matched_slots.data());
                    value.string_size=copy.matched_slots.size()*sizeof(copy.matched_slots[0]);
                    if(filtered_page) {
                        if(emit(sink,&value))return 1;
                        value={}; value.type=FDKSS_INTEGER;
                        value.integer=selection.kyoto_selector ? copy.selector_matches : copy.next_match;
                    }
                }
                if(emit(sink,&value))return 1;
                if(selection.kyoto_selector || selection.slot_read==scene_actor_details::SlotRead::kyoto_pose) {
                    value={};
                    if(copy.actor_selector) {
                        value.type=FDKSS_INTEGER;
                        value.integer=*copy.actor_selector;
                    }
                    return emit(sink,&value);
                }
                if(selection.selected_status==scene_actor_details::SelectedStatus::resources) {
                    value={};
                    if(!copy.selected_resources)return emit(sink,&value);
                    const auto &resources=*copy.selected_resources;
                    const std::array values{resources.hp,resources.ep,resources.cp};
                    static_assert(sizeof(values)==24);
                    value.type=FDKSS_STRING;
                    value.string=reinterpret_cast<const char *>(values.data());
                    value.string_size=sizeof(values);
                    return emit(sink,&value);
                }
                if(selection.selected_status==scene_actor_details::SelectedStatus::health) {
                    value={};
                    if(copy.selected_health) {
                        value.type=FDKSS_STRING;
                        value.string=reinterpret_cast<const char *>(&*copy.selected_health);
                        value.string_size=sizeof(*copy.selected_health);
                    }
                    return emit(sink,&value);
                }
                if(selection.selected_status==scene_actor_details::SelectedStatus::nordics_health) {
                    value={};
                    if(copy.selected_nordics_health) {
                        const auto &health=*copy.selected_nordics_health;
                        value.type=FDKSS_STRING;
                        value.string=reinterpret_cast<const char *>(health.data());
                        value.string_size=sizeof(health);
                    }
                    return emit(sink,&value);
                }
            }
        }
        return 0;
    } catch(...) {
        std::snprintf(error,capacity,"scene actor details copied-storage failure");return 1;
    }
}
template<bool Tree,bool Slots=false> int FDKSS_CALL scene_actor_details_copy(void *,const fdkss_value *args,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    scene_actor_details::Selection selection{};
    selection.include_tree=Tree;
    selection.include_slots=Slots;
    const bool stored=count==3 || count==4;
    const bool pair=Tree && !Slots && args && count==4 && args[3].type==FDKSS_STRING;
    const bool derived_option=count==2 || (count==4 && !pair);
    if(count && (!args || count>4 ||
       ((!stored || args[0].type!=FDKSS_NIL) &&
        (args[0].type!=FDKSS_STRING || !args[0].string ||
         !scene_actor_details::valid_class({args[0].string,args[0].string_size}))) ||
       (stored && (args[1].type!=FDKSS_INTEGER || args[1].integer<1 || args[1].integer>2 ||
                   args[2].type!=FDKSS_STRING || !args[2].string)) ||
       (pair && !args[3].string) || (derived_option && (args[count-1].type!=FDKSS_BOOLEAN ||
                           (args[count-1].boolean && args[0].type==FDKSS_NIL))))) {
        std::snprintf(error,capacity,"scene actor details expects a class, optional stored name and optional derived selection");return 1;
    }
    if(count && args[0].type==FDKSS_STRING)selection.class_name={args[0].string,args[0].string_size};
    if(stored) {
        selection.slot=static_cast<unsigned>(args[1].integer);
        selection.stored_name={args[2].string,args[2].string_size};
    }
    if(derived_option)selection.include_derived=args[count-1].boolean;
    if(pair)selection.second_name=std::string_view(args[3].string,args[3].string_size);
    return emit_actor_details(selection,emit,sink,error,capacity);
}
int FDKSS_CALL scene_actor_by_selector(void *,const fdkss_value *args,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    std::array<scene_actor_details::ScenePathPart,scene_inventory::max_depth+1> storage{};
    if(!args || count!=2 || args[0].type!=FDKSS_STRING || !args[0].string || args[0].string_size>storage.size()*129 ||
       args[1].type!=FDKSS_INTEGER || args[1].integer<0 || args[1].integer>0xffffffff) {
        std::snprintf(error,capacity,"expected a Scene path and an unsigned 32-bit Actor selector");return 1;
    }
    const auto path=scene_actor_details::decode_path({args[0].string,args[0].string_size},storage);
    if(path.empty()) {
        std::snprintf(error,capacity,"invalid Scene path bytes");return 1;
    }
    scene_actor_details::Selection selection{};
    selection.include_tree=true;
    selection.class_name=kyoto_player_health::actor_class;
    selection.page=scene_actor_details::Page{0,1,1,path};
    selection.kyoto_selector=static_cast<std::uint32_t>(args[1].integer);
    return emit_actor_details(selection,emit,sink,error,capacity);
}
enum class PageStatus {none,enemy,kyoto_keys,kyoto_pose,selected_health,selected_resources,selected_nordics_health};
template<bool ByPath=false,PageStatus Status=PageStatus::none> int FDKSS_CALL scene_actor_page_copy(void *,const fdkss_value *args,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    if(!args || count<3 || count>5 || args[1].type!=FDKSS_INTEGER || args[2].type!=FDKSS_INTEGER ||
       args[1].integer<1 || args[1].integer>4096 ||
       args[2].integer<1 || args[2].integer>64) {
        std::snprintf(error,capacity,"Actor page expects a Scene selector, first direct slot and limit of 1..64");return 1;
    }
    scene_actor_details::Selection selection{};
    selection.include_tree=true;
    if constexpr(Status==PageStatus::enemy || Status==PageStatus::kyoto_keys) {
        static_assert(ByPath);
        if(count>4 || args[2].integer!=1 || (count==4 && (args[3].type!=FDKSS_STRING || !args[3].string))) {
            std::snprintf(error,capacity,"Actor copy expects an exact Scene slot and optional stored name");return 1;
        }
        selection.slot_read=Status==PageStatus::enemy ? scene_actor_details::SlotRead::enemy_health : scene_actor_details::SlotRead::kyoto_keys;
        if(count==4)selection.slot_name=std::string_view(args[3].string,args[3].string_size);
    } else if constexpr(Status!=PageStatus::none) {
        static_assert(ByPath);
        if(count!=3 || args[2].integer!=1) {
            std::snprintf(error,capacity,"selected Actor properties expect one exact Scene slot");return 1;
        }
        if constexpr(Status==PageStatus::kyoto_pose)selection.slot_read=scene_actor_details::SlotRead::kyoto_pose;
        if constexpr(Status==PageStatus::selected_health)selection.selected_status=scene_actor_details::SelectedStatus::health;
        if constexpr(Status==PageStatus::selected_resources)selection.selected_status=scene_actor_details::SelectedStatus::resources;
        if constexpr(Status==PageStatus::selected_nordics_health)selection.selected_status=scene_actor_details::SelectedStatus::nordics_health;
    } else if(count>=4) {
        if(args[3].type!=FDKSS_STRING || !args[3].string ||
           !scene_actor_details::valid_class({args[3].string,args[3].string_size})) {
            std::snprintf(error,capacity,"expected a decorated Actor class");return 1;
        }
        selection.class_name={args[3].string,args[3].string_size};
    }
    if(count==5) {
        if(args[4].type!=FDKSS_BOOLEAN) {
            std::snprintf(error,capacity,"expected a boolean include_derived option");return 1;
        }
        selection.include_derived=args[4].boolean;
    }
    scene_actor_details::Page page{0,static_cast<unsigned>(args[1].integer),static_cast<unsigned>(args[2].integer)};
    std::array<scene_actor_details::ScenePathPart,scene_inventory::max_depth+1> path{};
    if constexpr (ByPath) {
        if(args[0].type!=FDKSS_STRING || !args[0].string || !args[0].string_size ||
           args[0].string_size>path.size()*129) {
            std::snprintf(error,capacity,"expected a bounded Scene path");return 1;
        }
        page.path=scene_actor_details::decode_path({args[0].string,args[0].string_size},path);
        if(page.path.empty()) {
            std::snprintf(error,capacity,"invalid Scene path bytes");return 1;
        }
    } else {
        if(args[0].type!=FDKSS_INTEGER || args[0].integer<1 || args[0].integer>scene_inventory::max_scenes) {
            std::snprintf(error,capacity,"expected a one-based Scene index");return 1;
        }
        page.scene=static_cast<unsigned>(args[0].integer);
    }
    selection.page=page;
    return emit_actor_details(selection,emit,sink,error,capacity);
}
bool original_bodies_match(std::uintptr_t base, std::span<const application_state::Pin> pins) {
    return std::all_of(pins.begin(), pins.end(), [base](const auto &body) {
        return code_integrity::body(base, body.rva, body.size, body.sha256);
    });
}

int FDKSS_CALL character_keys_copy(void *, const fdkss_value *, size_t count,
        fdkss_result_fn emit, void *sink, char *error, size_t capacity) {
    const auto *manager = sky_savedata::select(profile->sha256);
    const auto *layout = quartz_slots::select(profile->sha256);
    if (!manager || !layout || !emit || count != 0 || owner.load() != GetCurrentThreadId()) {
        std::snprintf(error, capacity, "stored character lookup requires the verified owner and no arguments");
        return 1;
    }
    const auto base = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto &lookup = layout->bodies.back();
    if (!original_bodies_match(base, manager->manager_bodies) ||
        !code_integrity::body(base, lookup.rva, lookup.size, lookup.sha256)) {
        std::snprintf(error, capacity, "stored character lookup original body differs");
        return 1;
    }
    quartz_slots::CharacterKeys copy{};
    if (!quartz_slots::copy_character_keys(base, *manager, *layout, copy, application_state::read)) {
        std::snprintf(error, capacity, "stored character IDs changed or could not be copied");
        return 1;
    }
    fdkss_value value{};
    if (copy.manager_present) {
        value.type = FDKSS_STRING;
        value.string = reinterpret_cast<const char *>(copy.ids.data());
        value.string_size = sizeof(copy.ids);
    }
    return emit(sink, &value);
}

int FDKSS_CALL quartz_slot_copy(void *, const fdkss_value *args, size_t count,
        fdkss_result_fn emit, void *sink, char *error, size_t capacity) {
    const auto *manager = sky_savedata::select(profile->sha256);
    const auto *layout = quartz_slots::select(profile->sha256);
    if (!manager || !layout || !emit || !args || count != 1 || args[0].type != FDKSS_INTEGER ||
        args[0].integer < 0 || args[0].integer >= 65535 || owner.load() != GetCurrentThreadId()) {
        std::snprintf(error, capacity, "Quartz slots require a character ID from 0 through 65534 on the verified owner");
        return 1;
    }
    const auto base = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    if (!original_bodies_match(base, manager->manager_bodies) || !original_bodies_match(base, layout->bodies)) {
        std::snprintf(error, capacity, "Quartz reader original body differs");
        return 1;
    }
    quartz_slots::Snapshot copy{};
    if (!quartz_slots::copy_fields(base, *manager, *layout, static_cast<unsigned>(args[0].integer),
                                  copy, application_state::read)) {
        std::snprintf(error, capacity, "Quartz slots require stable, unique character storage");
        return 1;
    }
    fdkss_value value{};
    if (!copy.manager_present) return emit(sink, &value);
    value.type = FDKSS_INTEGER;
    value.integer = copy.record == 100 ? 0 : layout->slots;
    if (emit(sink, &value)) return 1;
    if (copy.record != 100) {
        for (unsigned i = 0; i < 2*layout->slots; ++i) {
            value.integer = copy.words[i];
            if (emit(sink, &value)) return 1;
        }
    }
    return 0;
}
bool item_selection(const fdkss_value *args,size_t count,std::array<unsigned,inventory_counts::limit> &ids) {
    if(!args || !count || count>ids.size())return false;
    for(std::size_t i=0;i<count;++i) {
        if(args[i].type!=FDKSS_INTEGER || args[i].integer<0 || args[i].integer>=5000)return false;
        ids[i]=static_cast<unsigned>(args[i].integer);
    }
    return inventory_counts::valid_ids({ids.data(),count});
}

bool inventory_bodies_match(std::uintptr_t base,const sky_savedata::Profile &pin) {
    const auto &handler=pin.item_count_body;
    return code_integrity::body(base,handler.rva,handler.size,handler.sha256) && original_bodies_match(base,pin.manager_bodies);
}

int FDKSS_CALL orbment_slot_copy(void *,const fdkss_value *args,size_t count,
        fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    const auto *pin=orbment_slots::select(profile->sha256);
    if(!pin || !emit || owner.load()!=GetCurrentThreadId() || count!=1 || !args ||
       args[0].type!=FDKSS_INTEGER || args[0].integer<0 || args[0].integer>=65535) {
        std::snprintf(error,capacity,"Orbment slot definitions require a character ID on the verified owner");return 1;
    }
    try {
        const auto base=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
        orbment_slots::Snapshot snapshot{};
        if(!original_bodies_match(base,pin->bodies) ||
           !orbment_slots::copy_fields(base,*pin,static_cast<unsigned>(args[0].integer),snapshot,application_state::read)) {
            std::snprintf(error,capacity,"Orbment slot lookup or table failed validation");return 1;
        }
        fdkss_value value{};
        if(!snapshot.available)return emit(sink,&value);
        value.type=FDKSS_INTEGER;value.integer=pin->slots;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_STRING;value.string=reinterpret_cast<const char *>(snapshot.rows.data());
        value.string_size=snapshot.count*sizeof(snapshot.rows[0]);return emit(sink,&value);
    } catch(...) {std::snprintf(error,capacity,"could not copy Orbment definitions");return 1;}
}

int FDKSS_CALL quartz_catalog_copy(void *,const fdkss_value *,size_t count,
        fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    const auto *pin=orbment_slots::select(profile->sha256);
    if(!pin || !emit || count || owner.load()!=GetCurrentThreadId()) {
        std::snprintf(error,capacity,"Quartz catalog requires the verified owner and no arguments");return 1;
    }
    try {
        const auto base=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
        orbment_slots::QuartzCatalog snapshot;
        if(!original_bodies_match(base,pin->bodies) ||
           !orbment_slots::copy_catalog(base,*pin,snapshot,application_state::read)) {
            std::snprintf(error,capacity,"Quartz catalog failed original body or table validation");return 1;
        }
        fdkss_value value{};
        if(!snapshot.available)return emit(sink,&value);
        value.type=FDKSS_INTEGER;value.integer=pin->slots;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_STRING;value.string=reinterpret_cast<const char *>(snapshot.rules.data());
        value.string_size=snapshot.rules.size()*sizeof(orbment_slots::QuartzRule);return emit(sink,&value);
    } catch(...) {std::snprintf(error,capacity,"could not copy Quartz catalog");return 1;}
}

int FDKSS_CALL inventory_items_copy(void *,const fdkss_value *,size_t count,
        fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    const auto *pin=inventory_counts::select(profile->sha256);
    if(!pin || !emit || count || owner.load()!=GetCurrentThreadId()) {
        std::snprintf(error,capacity,"inventory enumeration requires the verified owner and no arguments");return 1;
    }
    const auto base=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    try {
        inventory_counts::Stock stock;
        if(!inventory_bodies_match(base,*pin) || !inventory_counts::copy_stock(base,*pin,stock,application_state::read)) {
            std::snprintf(error,capacity,"inventory body or saved item storage changed");return 1;
        }
        fdkss_value value{};
        if(stock.available) {
            value.type=FDKSS_STRING;
            value.string=stock.items.empty() ? "" : reinterpret_cast<const char *>(stock.items.data());
            value.string_size=stock.items.size()*sizeof(stock.items[0]);
        }
        return emit(sink,&value);
    } catch(...) {std::snprintf(error,capacity,"could not copy inventory");return 1;}
}

template<bool WithAcquisition=false> int FDKSS_CALL inventory_count_copy(void *,const fdkss_value *args,size_t count,
        fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    const auto *pin=inventory_counts::select(profile->sha256);
    std::array<unsigned,inventory_counts::limit> ids{};
    if(!pin || !emit || owner.load()!=GetCurrentThreadId() || !item_selection(args,count,ids)) {
        std::snprintf(error,capacity,"inventory counts require 1..64 distinct item IDs on the verified owner");return 1;
    }
    const auto base=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    if (!inventory_bodies_match(base,*pin)) {
        std::snprintf(error,capacity,"inventory count original body differs");return 1;
    }
    if constexpr (WithAcquisition) {
        const auto &body=pin->item_acquisition_body;
        if (!code_integrity::body(base,body.rva,body.size,body.sha256)) {
            std::snprintf(error,capacity,"inventory acquisition original body differs");return 1;
        }
    }
    inventory_counts::Snapshot copy{};
    if(!inventory_counts::copy_fields(base,*pin,{ids.data(),count},copy,application_state::read,WithAcquisition)) {
        std::snprintf(error,capacity,"inventory requires distinct IDs and stable verified storage");return 1;
    }
    fdkss_value result{};
    if(!copy.available)return emit(sink,&result);
    if constexpr (WithAcquisition) {
        std::array<std::array<std::uint32_t,2>,inventory_counts::limit> rows{};
        for (std::size_t i=0;i<count;++i)
            rows[i]={copy.values[i],static_cast<std::uint32_t>(copy.acquisition[i])};
        result.type=FDKSS_STRING;
        result.string=reinterpret_cast<const char *>(rows.data());
        result.string_size=count*sizeof(rows[0]);
        return emit(sink,&result);
    }
    result.type=FDKSS_INTEGER;
    for(std::size_t i=0;i<count;++i) {
        result.integer=copy.values[i];if(emit(sink,&result))return 1;
    }
    return 0;
}
template<item_definitions::Fields Fields> int FDKSS_CALL item_definition_copy(void *,const fdkss_value *args,size_t count,
        fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    try {
        const auto *pin=item_definitions::select(profile->sha256);
        std::array<unsigned,inventory_counts::limit> ids{};
        if(!pin || !emit || owner.load()!=GetCurrentThreadId() || !item_selection(args,count,ids)) {
            std::snprintf(error,capacity,"item definitions require 1..64 distinct item IDs on the verified owner");
            return 1;
        }
        const auto base=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
        item_definitions::Snapshot snapshot{};
        if constexpr(Fields==item_definitions::Fields::quartz) {
            const auto *orbment=orbment_slots::select(profile->sha256);
            if(!orbment || !original_bodies_match(base,orbment->bodies)) {
                std::snprintf(error,capacity,"Quartz compatibility originals failed validation");return 1;
            }
        }
        if(!original_bodies_match(base,pin->bodies) ||
           (Fields!=item_definitions::Fields::stack && !original_bodies_match(base,pin->name_bodies)) ||
           !item_definitions::copy_fields(base,*pin,{ids.data(),count},snapshot,application_state::read,Fields)) {
            std::snprintf(error,capacity,"item lookup originals or loaded item table failed validation");
            return 1;
        }
        fdkss_value result{};
        if(!snapshot.available)return emit(sink,&result);
        if constexpr(Fields==item_definitions::Fields::quartz) {
            std::vector<std::uint32_t> rows;
            for(std::size_t i=0;i<count;++i) {
                const auto &row=snapshot.quartz[i];
                if(row.characters.empty())continue;
                rows.insert(rows.end(),{ids[i],row.element,static_cast<std::uint32_t>(row.characters.size())});
                rows.insert(rows.end(),row.characters.begin(),row.characters.end());
            }
            result.type=FDKSS_STRING;
            result.string=rows.empty() ? "" : reinterpret_cast<const char *>(rows.data());
            result.string_size=rows.size()*sizeof(rows[0]);
            return emit(sink,&result);
        }
        std::array<std::uint32_t,2*inventory_counts::limit> words{};
        std::size_t used=0;
        for(std::size_t i=0;i<count;++i)if(snapshot.sizes[i]) {
            words[used++]=ids[i];
            words[used++]=*snapshot.sizes[i];
        }
        result.type=FDKSS_STRING;
        result.string=reinterpret_cast<const char *>(words.data());
        result.string_size=used*sizeof(words[0]);
        if constexpr(Fields==item_definitions::Fields::names) {
            if(emit(sink,&result))return 1;
            std::string names;
            for(std::size_t i=0;i<count;++i)if(snapshot.sizes[i]) {
                const auto &name=snapshot.names[i];
                const std::uint16_t size=name.begin ? static_cast<std::uint16_t>(name.bytes.size()) : UINT16_MAX;
                names.append(reinterpret_cast<const char *>(&size),sizeof(size));
                names.append(name.bytes);
            }
            result.string=names.data();
            result.string_size=names.size();
            return emit(sink,&result);
        }
        return emit(sink,&result);
    } catch(...) {
        std::snprintf(error,capacity,"item definition copy failed");
        return 1;
    }
}

std::uintptr_t __fastcall application_update(void *application,float delta);
bool verified_dispatch_owner(std::uintptr_t image,DWORD thread) {
    if(profile->sky_extensions()) {
        Update target=nullptr;
        return installed.load(std::memory_order_acquire) && hook_slot &&
            application_state::read(reinterpret_cast<std::uintptr_t>(hook_slot),&target,sizeof(target)) &&
            target==application_update && (profile->second_sky() ? sky2::owner_thread() : sky1::owner_thread());
    }
    framework_bridge::Profile frame{};
    DWORD published=0;
    return profile->frame_contract && profile->frame_contract(frame) && frame.image_base==image &&
        application_state::read(image+frame.owner_thread_rva,&published,sizeof(published)) &&
        published==thread && framework_bridge::owns_dispatch(image,frame.frame_rva);
}
struct HorizonSlot {
    std::array<scene_actor_details::ScenePathPart,scene_inventory::max_depth+1> storage{};
    std::span<const scene_actor_details::ScenePathPart> path;
    std::string_view class_name,name;
    unsigned slot=0;

    bool read(const fdkss_value *args) {
        if(args[0].type!=FDKSS_STRING || !args[0].string || args[0].string_size>storage.size()*129 ||
           args[1].type!=FDKSS_INTEGER || args[1].integer<1 || args[1].integer>scene_inventory::max_actors ||
           args[2].type!=FDKSS_STRING || !args[2].string || args[3].type!=FDKSS_STRING || !args[3].string)return false;
        path=scene_actor_details::decode_path({args[0].string,args[0].string_size},storage);
        slot=static_cast<unsigned>(args[1].integer);
        class_name={args[2].string,args[2].string_size};
        name={args[3].string,args[3].string_size};
        return !path.empty() && scene_actor_details::valid_class(class_name) && name.size()<=31 &&
               name.find('\0')==std::string_view::npos;
    }

    bool matches(const controlled_character::Snapshot &selected) const {
        const std::string_view stored(reinterpret_cast<const char *>(selected.name.bytes.data()),selected.name.length);
        return class_name==controlled_character::field_character_class && name==stored && slot==selected.scene_slot &&
               scene_actor_details::resolve_path(selected.nodes,path)==selected.scene_index;
    }
};

bool stable_horizon_field(std::uintptr_t image,DWORD thread,const current_scene::Profile &scene,
        const controlled_character::FieldPlayerProfile &player,horizon_position::Snapshot &before,
        std::optional<controlled_character::Snapshot> &selected,bool tree) {
    auto read=application_state::read;
    horizon_position::Snapshot again{};
    return horizon_position::inspect(image,scene,player,before,read) &&
           controlled_character::copy(image,thread,player.sha256,selected,controlled_character::Field::pose,0,tree) && selected &&
           horizon_position::inspect(image,scene,player,again,read) && before==again &&
           before.actor==before.controller && before.pending==std::array<std::uint32_t,2>{} && before.controller_flag==1 &&
           std::bit_cast<horizon_position::Position>(selected->pose.translation)==before.actor &&
           std::bit_cast<horizon_position::Rotation>(selected->pose.rotation_xyzw)==before.rotation &&
           verified_dispatch_owner(image,thread);
}

template<bool AtSlot=false> int FDKSS_CALL horizon_position_if_current(void *,const fdkss_value *args,size_t count,
        fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    const auto fail=[&](const char *message) {
        std::snprintf(error,capacity,"%s",message);
        return 1;
    };
    constexpr std::size_t coordinate_start=AtSlot ? 4 : 0;
    if(!args || count!=coordinate_start+6 || !emit)return fail("expected current and replacement XYZ coordinates");
    HorizonSlot locator;
    if constexpr(AtSlot) {
        if(!locator.read(args))return fail("invalid exact Scene slot selector");
    }
    std::array<double,6> coordinates{};
    for(std::size_t i=0;i<coordinates.size();++i) {
        const auto &arg=args[coordinate_start+i];
        if(arg.type==FDKSS_INTEGER)coordinates[i]=static_cast<double>(arg.integer);
        else if(arg.type==FDKSS_NUMBER)coordinates[i]=arg.number;
        else return fail("expected six finite coordinates within +/-1000000");
        if(!std::isfinite(coordinates[i]) || std::abs(coordinates[i])>1000000)
            return fail("expected six finite coordinates within +/-1000000");
    }
    const auto *sha=profile->sha256;
    const auto image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto thread=GetCurrentThreadId();
    if(std::strcmp(sha,controlled_character::horizon_sha) || owner.load()!=thread)
        return fail("Horizon position requires the pinned build and runtime owner");
    if(!verified_dispatch_owner(image,thread))
        return fail("Horizon position requires the verified Framework dispatch");
    if(const auto *body=horizon_position::changed_body(image)) {
        std::snprintf(error,capacity,"Horizon position original routine 0x%x differs",body->rva);
        return 1;
    }
    const auto *scene=current_scene::select(sha);
    const auto *player=controlled_character::field_player(sha);
    const auto *application=application_state::select(sha);
    std::int32_t mode=0;
    bool available=false;
    if(!scene || !player || !application ||
       !application_state::copy(image,thread,*application,mode,available) || !available || mode!=4)
        return fail("Horizon position requires the verified field state");
    auto read=application_state::read;
    bool submitted=false;
    try {
        horizon_position::Snapshot before{},again{};
        std::optional<controlled_character::Snapshot> selected;
        if(!stable_horizon_field(image,thread,*scene,*player,before,selected,AtSlot))
            return fail("Horizon position requires a stable selected Field Actor with an idle refresh");
        if constexpr(AtSlot) {
            if(!locator.matches(*selected)) {
                const fdkss_value changed{};
                return emit(sink,&changed);
            }
        }
        std::array<float,3> previous=std::bit_cast<std::array<float,3>>(before.actor);
        horizon_position::Position replacement{};
        bool matches=true;
        for(std::size_t i=0;i<previous.size();++i) {
            if(!std::isfinite(previous[i]) || std::abs(previous[i])>1000000)
                return fail("stored player position is outside the placement bounds");
            matches=matches && previous[i]==coordinates[i];
            replacement[i]=std::bit_cast<std::uint32_t>(static_cast<float>(coordinates[i+3]));
        }
        if(matches) {
            if(!horizon_position::submit(image,before,replacement))
                return fail("Horizon position receiver storage is unavailable");
            submitted=true;
            auto expected=std::move(before);
            expected.actor=expected.shadow=expected.controller=replacement;
            expected.pending={1,1};
            expected.controller_flag=0;
            if(!horizon_position::inspect(image,*scene,*player,again,read) ||
               again!=expected || !verified_dispatch_owner(image,thread))
                return fail("Horizon position submission could not be confirmed");
        }
        fdkss_value value{};
        value.type=FDKSS_BOOLEAN;
        value.boolean=submitted;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_NUMBER;
        for(const auto axis:previous) {
            value.number=axis;
            if(emit(sink,&value))return 1;
        }
        return 0;
    } catch(...) {
        return fail(submitted ? "Horizon position submission could not be confirmed" :
                               "Horizon position receiver check failed");
    }
}
template<bool Set=false> int FDKSS_CALL horizon_orientation(void *,const fdkss_value *args,size_t count,
        fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    using horizon_position::Orientation;
    const auto fail=[&](const char *message) {
        std::snprintf(error,capacity,"%s",message);
        return 1;
    };
    if(count!=(Set ? 6u : 0u) || !emit || (Set && !args))return fail("invalid Horizon orientation arguments");
    HorizonSlot locator;
    Orientation expected{},replacement{};
    if constexpr(Set) {
        if(!locator.read(args))return fail("invalid exact Scene slot selector");
        for(const auto i:{4,5})if(args[i].type!=FDKSS_STRING || !args[i].string || args[i].string_size!=sizeof(Orientation))
            return fail("expected two packed yaw and quaternion pairs");
        std::memcpy(&expected,args[4].string,sizeof(expected));
        std::memcpy(&replacement,args[5].string,sizeof(replacement));
        if(!horizon_position::upright(expected) || !horizon_position::upright(replacement))
            return fail("expected consistent finite upright yaw and quaternion pairs");
    }
    const auto image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto thread=GetCurrentThreadId();
    const auto *sha=profile->sha256;
    if(std::strcmp(sha,controlled_character::horizon_sha) || owner.load()!=thread || !verified_dispatch_owner(image,thread))
        return fail("Horizon orientation requires the pinned build and verified Framework owner");
    if(horizon_position::changed_body(image,horizon_position::orientation_bodies))
        return fail("Horizon orientation original routines differ");
    const auto *scene=current_scene::select(sha);
    const auto *player=controlled_character::field_player(sha);
    const auto *application=application_state::select(sha);
    std::int32_t mode=0;
    bool available=false;
    if(!scene || !player || !application ||
       !application_state::copy(image,thread,*application,mode,available) || !available || mode!=4)
        return fail("Horizon orientation requires the verified field state");
    bool submitted=false;
    try {
        horizon_position::Snapshot before{};
        std::optional<controlled_character::Snapshot> selected;
        if(!stable_horizon_field(image,thread,*scene,*player,before,selected,Set) || before.rotation_mode)
            return fail("Horizon orientation requires a stable selected Field Actor in quaternion storage mode");
        const Orientation previous{before.yaw,before.rotation};
        if(!horizon_position::upright(previous))return fail("stored orientation is outside the verified upright range");
        fdkss_value value{};
        if constexpr(Set) {
            if(!locator.matches(*selected))return emit(sink,&value);
            if(previous==expected) {
                if(!horizon_position::submit(image,before,replacement))return fail("Horizon orientation receiver storage is unavailable");
                submitted=true;
                before.yaw=replacement.yaw;
                before.rotation=replacement.rotation;
                before.pending={1,1};
                horizon_position::Snapshot after{};
                auto read=application_state::read;
                if(!horizon_position::inspect(image,*scene,*player,after,read) || after!=before ||
                   !verified_dispatch_owner(image,thread))return fail("Horizon orientation submission could not be confirmed");
            }
            value.type=FDKSS_BOOLEAN;
            value.boolean=submitted;
            if(emit(sink,&value))return 1;
        }
        value.type=FDKSS_STRING;
        value.string=reinterpret_cast<const char *>(&previous);
        value.string_size=sizeof(previous);
        return emit(sink,&value);
    } catch(...) {
        return fail(submitted ? "Horizon orientation submission could not be confirmed" :
                               "Horizon orientation receiver check failed");
    }
}
template<bool AtSlot=false> int FDKSS_CALL horizon_cp_if_current(void *,const fdkss_value *args,size_t count,
        fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    const auto fail=[&](const char *message) {
        std::snprintf(error,capacity,"%s",message);
        return 1;
    };
    constexpr auto offset=AtSlot ? 4u : 0u;
    if(count!=offset+3 || !args || !emit)return fail("invalid conditional Horizon resource arguments");
    HorizonSlot locator;
    if constexpr(AtSlot) {
        if(!locator.read(args))return fail("invalid exact Scene slot selector");
    }
    args+=offset;
    if(args[0].type!=FDKSS_STRING || !args[0].string ||
       std::string_view(args[0].string,args[0].string_size)!="cp" ||
       args[1].type!=FDKSS_INTEGER || args[1].integer<0 || args[1].integer>INT32_MAX ||
       args[2].type!=FDKSS_INTEGER || args[2].integer<INT32_MIN || args[2].integer>INT32_MAX)
        return fail("Horizon resource editing accepts cp, a nonnegative current integer and a signed 32-bit replacement");
    const auto image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto thread=GetCurrentThreadId();
    const auto *sha=profile->sha256;
    const auto *application=application_state::select(sha);
    const auto *scene=current_scene::select(sha);
    const auto *player=controlled_character::field_player(sha);
    if(std::strcmp(sha,controlled_character::horizon_sha) || !application || !scene || !player || owner.load()!=thread ||
       !verified_dispatch_owner(image,thread))
        return fail("Horizon CP requires the pinned build and verified Framework owner");
    constexpr unsigned assign_status=0x11add0;
    constexpr std::uint32_t assign_cp=11;
    if(!code_integrity::body(image,assign_status,1844,"58f094a51bb515e8d17183dc33f7b2f7a0ecd18b733694f639358623e9623c19") ||
       !code_integrity::body(image,0x11b444,192,"f77b65e9016c1012742d61538254cca53f26b9632fd1d58699551a9e4a40490f") ||
       !turn_battle::verify_bodies(image,turn_battle::horizon))
        return fail("Horizon CP or turn-battle original code differs");
    const auto ready=[&]() {
        std::int32_t state=0;
        bool available=false;
        std::optional<bool> in_battle;
        return application_state::copy(image,thread,*application,state,available) && available && state==4 &&
               turn_battle::copy(image,turn_battle::horizon,application_state::read,in_battle) && in_battle==false &&
               verified_dispatch_owner(image,thread);
    };
    bool submitted=false;
    try {
        std::optional<controlled_character::Snapshot> before;
        if(!ready() || !controlled_character::copy(image,thread,sha,before,controlled_character::Field::resources,0,AtSlot) ||
           !before || !before->resources || !ready())
            return fail("Horizon CP requires a stable selected field status row outside turn battle");
        if constexpr(AtSlot) {
            if(!locator.matches(*before)) {
                const fdkss_value changed{};
                return emit(sink,&changed);
            }
        }
        auto wanted=*before->resources;
        const auto previous=wanted.cp;
        if(previous.current==args[1].integer) {
            controlled_character::FieldPlayerContext context;
            field_character_health::StatusRow source;
            auto read=application_state::read;
            auto fetch=[&](std::uintptr_t address,std::size_t offset,void *destination,std::size_t length) {
                std::uintptr_t at=0;
                return current_scene::address(address,offset,length,at) && read(at,destination,length);
            };
            std::uintptr_t writable=0;
            const auto row=before->resource_source.payload;
            std::array<std::int32_t,2> latest{};
            if(!controlled_character::read_field_player_context(image,*player,*scene,context,read) ||
               context!=before->resource_owner ||
               !field_character_health::horizon_status_row(image,context.actor,source,fetch) ||
               source!=before->resource_source ||
               !row || !current_scene::address(row,0x20,8,writable) || (writable%4)!=0 ||
               !horizon_position::writable(writable,4) ||
               !application_state::read(writable,latest.data(),sizeof(latest)) ||
               latest!=std::array<std::int32_t,2>{previous.current,previous.maximum})
                return fail("Horizon CP status row or writable word changed before submission");
            using Assign=void (__fastcall *)(std::uintptr_t,std::uint32_t,std::int32_t);
            const auto replacement=static_cast<std::int32_t>(args[2].integer);
            reinterpret_cast<Assign>(image+assign_status)(row,assign_cp,replacement);
            submitted=true;
            wanted.cp.current=std::clamp(replacement,std::int32_t{0},previous.maximum);
            std::optional<controlled_character::Snapshot> after;
            if(!controlled_character::copy(image,thread,sha,after,controlled_character::Field::resources,0,AtSlot) || !after ||
               after->resource_source!=before->resource_source || after->resource_owner!=before->resource_owner ||
               after->resources!=wanted || !ready())
                return fail("Horizon CP assignment was submitted but confirmation failed");
            if constexpr(AtSlot) {
                if(!locator.matches(*after))return fail("Horizon CP was assigned but the selected Scene slot changed");
            }
        }
        fdkss_value value{};
        value.type=FDKSS_BOOLEAN;
        value.boolean=submitted;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_INTEGER;
        for(auto word:{previous.current,wanted.cp.current,previous.maximum}) {
            value.integer=word;
            if(emit(sink,&value))return 1;
        }
        return 0;
    } catch(...) {
        return fail(submitted ? "Horizon CP assignment was submitted but confirmation failed" :
                               "Horizon CP receiver check failed");
    }
}
int FDKSS_CALL rotate_vector(void *,const fdkss_value *args,size_t count,fdkss_result_fn emit,
        void *sink,char *error,size_t capacity) {
    std::array<std::uint32_t,7> input{};
    std::array<std::uint32_t,3> output{};
    if(count!=1 || !args || !emit || args[0].type!=FDKSS_STRING || !args[0].string || args[0].string_size!=sizeof(input)) {
        std::snprintf(error,capacity,"rotate_vector expects seven packed float32 components");
        return 1;
    }
    std::memcpy(input.data(),args[0].string,sizeof(input));
    if(!vector_rotation::invoke(profile->sha256,verified_dispatch_owner,owner.load(),input,output)) {
        std::snprintf(error,capacity,"rotate_vector requires the verified owner, original routine and finite values");
        return 1;
    }
    fdkss_value value{};
    value.type=FDKSS_STRING;
    value.string=reinterpret_cast<const char *>(output.data());
    value.string_size=sizeof(output);
    return emit(sink,&value);
}
int FDKSS_CALL turn_battle_copy(void *,const fdkss_value *,size_t count,fdkss_result_fn emit,
        void *sink,char *error,size_t capacity) {
    const auto image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto thread=GetCurrentThreadId();
    const auto *battle=profile ? turn_battle::select(profile->sha256) : nullptr;
    std::optional<bool> snapshot;
    if(count || !emit || !battle || owner.load()!=thread ||
       !verified_dispatch_owner(image,thread) || !turn_battle::verify_bodies(image,*battle) ||
       !turn_battle::copy(image,*battle,application_state::read,snapshot) || !verified_dispatch_owner(image,thread)) {
        std::snprintf(error,capacity,"turn battle requires the verified owner, original code and stable manager");
        return 1;
    }
    fdkss_value value{};
    if(snapshot.has_value()) {
        value.type=FDKSS_BOOLEAN;
        value.boolean=*snapshot;
    }
    return emit(sink,&value);
}
int FDKSS_CALL kyoto_player_health_copy(void *,const fdkss_value *,size_t count,fdkss_result_fn emit,
        void *sink,char *error,size_t capacity) {
    const auto image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto thread=GetCurrentThreadId();
    std::optional<kyoto_player_health::Health> snapshot;
    if(count || !emit || !profile || !kyoto_player_health::supported(profile->sha256) || owner.load()!=thread ||
       !verified_dispatch_owner(image,thread) || !kyoto_player_health::verify_bodies(image) ||
       !kyoto_player_health::copy(image,application_state::read,snapshot) || !verified_dispatch_owner(image,thread)) {
        std::snprintf(error,capacity,"selected HP requires the verified Kyoto owner and stable field selection");
        return 1;
    }
    fdkss_value value{};
    if(!snapshot)return emit(sink,&value);
    value.type=FDKSS_INTEGER;
    for(auto word:{snapshot->hp[0],snapshot->hp[1],snapshot->selection,snapshot->status_key}) {
        value.integer=word;
        if(emit(sink,&value))return 1;
    }
    return 0;
}
int FDKSS_CALL nordics_boss_actor_copy(void *,const fdkss_value *,size_t count,fdkss_result_fn emit,
        void *sink,char *error,size_t capacity) {
    try {
        const auto image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
        const auto thread=GetCurrentThreadId();
        const auto *boss=profile ? nordics_boss_actor::select(profile->sha256) : nullptr;
        std::optional<bool> snapshot;
        if(!count && emit && boss && owner.load()==thread && verified_dispatch_owner(image,thread) &&
           nordics_boss_actor::copy(image,thread,*boss,snapshot) && verified_dispatch_owner(image,thread)) {
            fdkss_value value{};
            if(snapshot.has_value()) {
                value.type=FDKSS_BOOLEAN;
                value.boolean=*snapshot;
            }
            return emit(sink,&value);
        }
    } catch(...) {
        std::snprintf(error,capacity,"Nordics boss Actor copy could not allocate its snapshot");
        return 1;
    }
    std::snprintf(error,capacity,"Nordics boss Actor copy requires the verified owner and stable matching Scene roots");
    return 1;
}
int FDKSS_CALL kyoto_wave_battle_copy(void *,const fdkss_value *,size_t count,fdkss_result_fn emit,
        void *sink,char *error,size_t capacity) {
    const auto image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto thread=GetCurrentThreadId();
    std::optional<bool> snapshot;
    if(count || !emit || !profile || !kyoto_wave_battle::supported(profile->sha256) || owner.load()!=thread ||
       !verified_dispatch_owner(image,thread) || !kyoto_wave_battle::verify_bodies(image) ||
       !kyoto_wave_battle::copy(image,application_state::read,snapshot) || !verified_dispatch_owner(image,thread)) {
        std::snprintf(error,capacity,"wave battle requires the verified Kyoto owner and stable original manager");
        return 1;
    }
    fdkss_value value{};
    if(snapshot.has_value()) {
        value.type=FDKSS_BOOLEAN;
        value.boolean=*snapshot;
    }
    return emit(sink,&value);
}
enum class PartyQuery {none, selected, by_id};
template<controlled_character::Field Field,PartyQuery Query=PartyQuery::none>
int FDKSS_CALL controlled_character_copy(void *,const fdkss_value *args,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    try {
        constexpr bool health=Field==controlled_character::Field::health;
        constexpr std::size_t required=Query==PartyQuery::by_id ? 1 : 0;
        unsigned requested_id=0;
        if constexpr(Query==PartyQuery::by_id) {
            if(!args || !count || args[0].type!=FDKSS_INTEGER || (args[0].integer!=1 && args[0].integer!=2)) {
                std::snprintf(error,capacity,"expected Nordics party character ID 1 or 2");
                return 1;
            }
            requested_id=static_cast<unsigned>(args[0].integer);
        }
        const bool have_pose_option=Query==PartyQuery::by_id && count==3 && args && args[2].type==FDKSS_BOOLEAN;
        const bool optional=(count==required+1 || have_pose_option) && args && args[required].type==FDKSS_BOOLEAN;
        const bool member_pose=have_pose_option && args[2].boolean;
        const bool maximum=health && optional && args[required].boolean;
        controlled_character::NearbyQuery nearby{};
        if constexpr(!health) {
            if((count==2 || count==3) && args && args[0].type==FDKSS_STRING && args[0].string &&
               (count==2 || (args[2].type==FDKSS_STRING && args[2].string)) &&
               args[1].type==FDKSS_INTEGER && args[1].integer>=1 && args[1].integer<=64) {
                const std::string_view name(args[0].string,args[0].string_size);
                const auto *tree=scene_inventory::select(profile->sha256);
                if(tree && scene_actor_details::valid_class(name) && scene_inventory::actor_type(*tree,name)) {
                    nearby={name,static_cast<unsigned>(args[1].integer)};
                    if(count==3)nearby.stored_name=std::string_view(args[2].string,args[2].string_size);
                }
            }
        }
        const bool include_tree=nearby.limit || (!health && optional && args[required].boolean);
        const auto field=maximum ? controlled_character::Field::health_with_maximum : Field;
        std::optional<controlled_character::Snapshot> snapshot;
        if((count!=required && !optional && !nearby.limit) || !emit || !controlled_character::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),
                                                        owner.load(),profile->sha256,snapshot,field,requested_id,include_tree,nearby,member_pose)) {
            std::snprintf(error,capacity,"controlled character requires verified owner/build/body/selection context and valid arguments");
            return 1;
        }
        fdkss_value value{};
        if(!snapshot) return emit(sink,&value);
        if constexpr(Query!=PartyQuery::none) {
            if(!snapshot->party.character_id) {
                std::snprintf(error,capacity,"selected party character ID is ambiguous");
                return 1;
            }
        }
        value.type=FDKSS_STRING;
        value.string=reinterpret_cast<const char *>(snapshot->name.bytes.data());
        value.string_size=snapshot->name.length;
        if(emit(sink,&value))return 1;
        value.type=snapshot->has_name_hash ? FDKSS_INTEGER : FDKSS_NIL;
        value.integer=snapshot->name.hash;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_INTEGER;
        value.integer=snapshot->scene_count;
        if(emit(sink,&value))return 1;
        if constexpr(health) {
            value.integer=snapshot->integer_health ? snapshot->integer_health->current : snapshot->current_hp_bits;
            if(emit(sink,&value))return 1;
            if(maximum) {
                value.integer=snapshot->integer_health ? snapshot->integer_health->maximum : snapshot->maximum_hp_bits;
                if(emit(sink,&value))return 1;
            }
            if constexpr(Query!=PartyQuery::none) {
                value.integer=snapshot->party.character_id;
                if(emit(sink,&value))return 1;
                value.integer=snapshot->party.row;
                if(emit(sink,&value))return 1;
                if constexpr(Query==PartyQuery::by_id) {
                    value.type=FDKSS_BOOLEAN;
                    value.boolean=snapshot->controlled;
                    if(emit(sink,&value))return 1;
                    if(member_pose) {
                        value.type=FDKSS_INTEGER;
                        value.integer=snapshot->scene_index;
                        if(emit(sink,&value))return 1;
                        value.type=FDKSS_STRING;
                        value.string=reinterpret_cast<const char *>(&snapshot->pose);
                        value.string_size=sizeof(snapshot->pose);
                        return emit(sink,&value);
                    }
                }
            }
            return 0;
        }
        value.type=FDKSS_STRING;
        value.string=reinterpret_cast<const char *>(&snapshot->pose);
        value.string_size=sizeof(snapshot->pose);
        if(!include_tree)return emit(sink,&value);
        if(emit(sink,&value))return 1;
        value.type=FDKSS_INTEGER;
        value.integer=snapshot->scene_index;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_STRING;
        value.string=reinterpret_cast<const char *>(snapshot->nodes.data());
        value.string_size=snapshot->nodes.size()*sizeof(scene_inventory::TreeNode);
        if(!nearby.limit)return emit(sink,&value);
        if(emit(sink,&value))return 1;
        value.type=FDKSS_INTEGER;
        value.integer=snapshot->neighbors.total;
        if(emit(sink,&value))return 1;
        value.type=FDKSS_STRING;
        value.string=snapshot->neighbors.actors.empty() ? "" :
            reinterpret_cast<const char *>(snapshot->neighbors.actors.data());
        value.string_size=snapshot->neighbors.actors.size()*sizeof(controlled_character::NearbyActor);
        return emit(sink,&value);
    } catch(...) {
        std::snprintf(error,capacity,"controlled character copied-storage failure");
        return 1;
    }
}
template<bool scoped> int FDKSS_CALL field_character_resources_copy(void *,const fdkss_value *,size_t count,
        fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    try {
        std::optional<controlled_character::Snapshot> snapshot;
        if(count || !emit || !controlled_character::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),
                owner.load(),profile->sha256,snapshot,controlled_character::Field::resources)) {
            std::snprintf(error,capacity,"field resource copy requires a verified selected-character status row and no arguments");
            return 1;
        }
        fdkss_value value{};
        if(!snapshot)return emit(sink,&value);
        const auto &resources=*snapshot->resources;
        value.type=FDKSS_INTEGER;
        for(const auto &pair:{resources.hp,resources.ep,resources.cp}) {
            value.integer=pair.current;
            if(emit(sink,&value))return 1;
            value.integer=pair.maximum;
            if(emit(sink,&value))return 1;
        }
        if constexpr(scoped) {
            for(const auto part:{resources.status_key,resources.row_index,snapshot->scene_index,snapshot->scene_slot}) {
                value.integer=part;
                if(emit(sink,&value))return 1;
            }
            value.type=FDKSS_STRING;
            value.string=reinterpret_cast<const char *>(snapshot->name.bytes.data());
            value.string_size=snapshot->name.length;
            return emit(sink,&value);
        }
        return 0;
    } catch(...) {
        std::snprintf(error,capacity,"field resource copied-storage failure");
        return 1;
    }
}
// The pose and the slot come from one checked selection and Scene traversal.
// Preserve the original six-value slot query for existing callers.
template<bool WithPose>
int FDKSS_CALL controlled_character_slot_copy(void *,const fdkss_value *,size_t count,
        fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    try {
        const auto *sha=profile->sha256;
        std::optional<controlled_character::Snapshot> snapshot;
        if(count || !emit || !controlled_character::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),
                owner.load(),sha,snapshot,controlled_character::Field::pose,0,true)) {
            std::snprintf(error,capacity,"controlled character slot requires verified owner/build/body/selection context and no arguments");
            return 1;
        }
        fdkss_value value{};
        if(!snapshot)return emit(sink,&value);
        for(const auto number:{snapshot->scene_count,snapshot->scene_index,snapshot->scene_slot}) {
            value.type=FDKSS_INTEGER;
            value.integer=number;
            if(emit(sink,&value))return 1;
        }
        const std::string_view kind=controlled_character::field_player(sha) ?
            controlled_character::field_character_class : controlled_character::player_class;
        value.type=FDKSS_STRING;
        value.string=kind.data();
        value.string_size=kind.size();
        if(emit(sink,&value))return 1;
        value.string=reinterpret_cast<const char *>(snapshot->name.bytes.data());
        value.string_size=snapshot->name.length;
        if(emit(sink,&value))return 1;
        value.string=reinterpret_cast<const char *>(snapshot->nodes.data());
        value.string_size=snapshot->nodes.size()*sizeof(scene_inventory::TreeNode);
        if constexpr(WithPose) {
            if(emit(sink,&value))return 1;
            value.string=reinterpret_cast<const char *>(&snapshot->pose);
            value.string_size=sizeof(snapshot->pose);
        }
        return emit(sink,&value);
    } catch(...) {
        std::snprintf(error,capacity,"controlled character slot copied-storage failure");
        return 1;
    }
}
int FDKSS_CALL scene_actor_spatial_copy(void *,const fdkss_value *,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    try {
        scene_actor_spatial::Snapshot copy{};
        if(count || !emit || !scene_actor_spatial::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),profile->sha256,copy)) {
            std::snprintf(error,capacity,"scene actor spatial copy requires verified owner/build/body context and no arguments");return 1;
        }
        fdkss_value value{};
        if(!copy.available){value.type=FDKSS_NIL;return emit(sink,&value);}
        value.type=FDKSS_INTEGER;value.integer=static_cast<std::int64_t>(copy.actors.size());if(emit(sink,&value))return 1;
        value.integer=copy.scene_count;if(emit(sink,&value))return 1;
        value.type=FDKSS_STRING;value.string=reinterpret_cast<const char *>(copy.actors.data());
        value.string_size=copy.actors.size()*sizeof(scene_actor_spatial::Record);return emit(sink,&value);
    } catch(...) {std::snprintf(error,capacity,"scene actor spatial copied-storage failure");return 1;}
}
int FDKSS_CALL current_scene_copy(void *,const fdkss_value *,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    current_scene::Snapshot copy{};
    if(count || !emit || !current_scene::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),profile->sha256,copy)) {
        std::snprintf(error,capacity,"current scene field requires verified owner/build/body/copy context and no arguments");return 1;
    }
    fdkss_value value{};
    if(!copy.available){value.type=FDKSS_NIL;return emit(sink,&value);}
    value.type=FDKSS_STRING;value.string=copy.kind;value.string_size=std::strlen(value.string);
    if(emit(sink,&value))return 1;
    value.string=copy.value.data();value.string_size=std::strlen(value.string);return emit(sink,&value);
}
int FDKSS_CALL scene_load_copy(void *,const fdkss_value *,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    scene_loads::Snapshot copy{};
    if(count || !emit || !scene_loads::snapshot(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),profile->sha256,copy)) {
        std::snprintf(error,capacity,"scene load snapshot requires verified owner/build/hook and no arguments");return 1;
    }
    fdkss_value v{};
    if(!copy.sequence) {v.type=FDKSS_NIL;return emit(sink,&v);}
    v.type=FDKSS_INTEGER;v.integer=copy.sequence;if(emit(sink,&v))return 1;
    v.type=FDKSS_STRING;v.string=copy.name.data();v.string_size=std::strlen(v.string);if(emit(sink,&v))return 1;
    v.type=FDKSS_BOOLEAN;v.boolean=copy.succeeded;return emit(sink,&v);
}
int FDKSS_CALL scene_load_history_copy(void *,const fdkss_value *,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    scene_loads::Journal copy{};
    if(count || !emit || !scene_loads::history(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),
                                               owner.load(),profile->sha256,copy)) {
        std::snprintf(error,capacity,"scene load history requires verified owner/build/hook and no arguments");return 1;
    }
    const auto first=copy.first_sequence();
    fdkss_value value{};
    value.type=FDKSS_INTEGER;value.integer=static_cast<std::int64_t>(first);if(emit(sink,&value))return 1;
    value.type=FDKSS_BOOLEAN;value.boolean=copy.sequence_wrapped;if(emit(sink,&value))return 1;
    std::array<char,scene_loads::history_capacity*257> bytes{};
    std::size_t written=0;
    for(auto sequence=first;sequence && sequence<=copy.sequence;++sequence) {
        const auto &row=copy.at(sequence);
        bytes[written++]=row.succeeded ? 1 : 0;
        std::memcpy(bytes.data()+written,row.name.data(),row.name.size());
        written+=row.name.size();
    }
    value.type=FDKSS_STRING;value.string=bytes.data();value.string_size=written;
    return emit(sink,&value);
}
int FDKSS_CALL application_timing_copy(void *,const fdkss_value *,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    application_timing::Values values{};const auto *binding=application_timing::select(profile->sha256);
    if(count || !emit || !binding || !application_timing::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),*binding,values)) {
        std::snprintf(error,capacity,"application timing requires no arguments and verified owner/build/body/storage/numeric context");return 1;
    }
    fdkss_value value{};value.type=FDKSS_INTEGER;value.integer=values.update_counter;
    if(emit(sink,&value))return 1;
    value.type=FDKSS_NUMBER;value.number=values.delta_seconds;
    if(emit(sink,&value))return 1;
    value.number=values.reported_fps;return emit(sink,&value);
}
int FDKSS_CALL framework_timing_copy(void *,const fdkss_value *,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    framework_timing::Values values{};const auto *binding=framework_timing::select(profile->sha256);
    if(count || !emit || !binding || !in_callback || !framework_bridge::active() ||
       !framework_timing::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),*binding,values,
                               framework_bridge::owns_frame_trampoline)) {
        std::snprintf(error,capacity,"framework timing requires no arguments and verified active owner/build/body/source context");return 1;
    }
    fdkss_value v{};v.type=FDKSS_NUMBER;
    for(float number:{values.clamped_step_seconds,values.scaled_step_seconds,values.smoothed_step_seconds,values.time_scale}) {
        v.number=framework_timing::number(number);if(emit(sink,&v))return 1;
    }
    v.type=FDKSS_INTEGER;v.integer=values.history_next;if(emit(sink,&v))return 1;
    v.integer=values.history_count;return emit(sink,&v);
}
int FDKSS_CALL title_phase_copy(void *,const fdkss_value *,size_t count,
    fdkss_result_fn emit,void *sink,char *error,size_t capacity) {
    title_phase::Snapshot copy{};
    if(count || !emit || !title_phase::snapshot(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),profile->sha256,copy)) {
        std::snprintf(error,capacity,"title phase requires verified owner/build/hook and no arguments");return 1;
    }
    fdkss_value v{};
    if(!copy.samples){v.type=FDKSS_NIL;return emit(sink,&v);}
    v.type=FDKSS_INTEGER;
    const std::int64_t values[]{static_cast<std::int64_t>(copy.samples),copy.values.position,copy.values.current,
        copy.values.requested,copy.values.frames,static_cast<std::int64_t>(GetTickCount64()-copy.tick),copy.update_thread};
    for(const auto value:values){v.integer=value;if(emit(sink,&v))return 1;}return 0;
}
int FDKSS_CALL application_viewport_copy(void *, const fdkss_value *, size_t count,
    fdkss_result_fn emit, void *sink, char *error, size_t capacity) {
    application_viewport::Rectangle rectangle{}; bool available = false;
    const auto *binding = application_viewport::select(profile->sha256);
    if (count || !emit || !binding || !application_viewport::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)), owner.load(), *binding, rectangle, available)) {
        std::snprintf(error, capacity, "application viewport requires no arguments and verified owner/build/body/storage/rectangle context");
        return 1;
    }
    fdkss_value value{};
    if (!available) { value.type = FDKSS_NIL; return emit(sink, &value); }
    for (const auto word : {rectangle.x, rectangle.y, rectangle.width, rectangle.height}) {
        value.type = FDKSS_INTEGER; value.integer = word;
        if (emit(sink, &value)) return 1;
    }
    return 0;
}
int FDKSS_CALL application_state_copy(void *, const fdkss_value *, size_t count,
    fdkss_result_fn emit, void *sink, char *error, size_t capacity) {
    std::int32_t id = -1; bool available = false;
    const auto *binding = application_state::select(profile->sha256);
    if (count || !emit || !binding || !application_state::copy(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)), owner.load(), *binding, id, available)) {
        std::snprintf(error, capacity, "application state requires no arguments and the verified owner/build/body/storage context"); return 1;
    }
    fdkss_value value{};
    value.type = available ? FDKSS_INTEGER : FDKSS_NIL;
    value.integer = id;
    return emit(sink, &value);
}
int FDKSS_CALL inspect_framework(void *, const char *, char *out, size_t capacity) {
    return profile->second_sky() ? sky2::describe("framework", out, capacity) : sky1::describe("framework", out, capacity);
}
int FDKSS_CALL inspect_objects(void *, const char *, char *out, size_t capacity) {
    return profile->second_sky() ? sky2::describe("objects", out, capacity) : sky1::describe("objects", out, capacity);
}
int FDKSS_CALL inspect_scene(void *, const char *, char *out, size_t capacity) {
    return profile->second_sky() ? sky2::describe("scene", out, capacity) : sky1::describe("scene", out, capacity);
}
int FDKSS_CALL inspect_player(void *, const char *, char *out, size_t capacity) {
    return profile->second_sky() ? sky2::describe("player", out, capacity) : sky1::describe("player", out, capacity);
}
int FDKSS_CALL inspect_content(void *, const char *, char *out, size_t capacity) {
    const auto value = content_overlay::describe(false);
    if (value.size() >= capacity) return 1;
    std::memcpy(out, value.c_str(), value.size() + 1); return 0;
}
bool assets_enabled(const char *mod, void *context) {
    char byte = 0;
    size_t size = 0;
    std::uint64_t instance = 0, revision = 0;
    const auto result = fdkss_read_mod_snapshot(static_cast<fdkss_runtime *>(context), mod, "assets_suspended", 1,
        &byte, 1, &size, &instance, &revision);
    return !(result == FDKSS_OK && size == 1 && byte == '1');
}
bool asset_exclusions(const char *mod, const content_overlay::Exclusions &prior,
                      content_overlay::Exclusions &next, void *context) {
    auto *rt = static_cast<fdkss_runtime *>(context);
    size_t size = 0;
    const auto read = [&](void *bytes, size_t capacity) {
        return fdkss_read_mod_snapshot(rt, mod, "asset_exclusions", 1, bytes, capacity, &size,
                                       &next.instance, &next.revision);
    };
    const auto result = read(nullptr, 0);
    if (result != FDKSS_OK && !(result == FDKSS_INVALID_ARGUMENT && size)) return false;
    if (next.instance == prior.instance && next.revision == prior.revision) return false;
    if (size && size <= 64 * 512 - 1) {
        std::string bytes(size, '\0');
        if (read(bytes.data(), bytes.size()) != FDKSS_OK) return false;
        next.keys = content_overlay::parse_exclusions(bytes);
    }
    return true;
}
int FDKSS_CALL asset_provider(void *, const fdkss_value *args, size_t count, fdkss_result_fn emit,
                              void *sink, char *error, size_t capacity) {
    std::string name;
    if (count != 1 || args[0].type != FDKSS_STRING || !args[0].string ||
        !content_overlay::provider({args[0].string, args[0].string_size}, name)) {
        std::snprintf(error, capacity, "expected an active content overlay and a relative printable ASCII asset key");
        return 1;
    }
    fdkss_value value{};
    value.type = name.empty() ? FDKSS_NIL : FDKSS_STRING;
    value.string = name.data();
    value.string_size = name.size();
    return emit(sink, &value);
}
int FDKSS_CALL inspect_file_requests(void *, const char *, char *out, size_t capacity) {
    const auto value = content_overlay::describe(true);
    if (value.size() >= capacity) return 1;
    std::memcpy(out, value.c_str(), value.size() + 1); return 0;
}
int FDKSS_CALL change_time_scale(void *, const char *input, char *out, size_t capacity) {
    return sky1::set_time_scale(input, out, capacity);
}
int FDKSS_CALL mod_names(void *, const char *, char *out, size_t capacity) {
    std::string names = "[";
    for (const auto &name : loaded_mod_names) { if (names.size() > 1) names += ','; names += '"' + name + '"'; }
    names += ']';
    const auto count = std::snprintf(out, capacity, "%s", names.c_str());
    return count < 0 || static_cast<size_t>(count) >= capacity;
}
int FDKSS_CALL mod_directory(void *, const char *, char *out, size_t capacity) {
    const auto path = mods_directory.generic_u8string();
    const auto count = std::snprintf(out, capacity, "%s", reinterpret_cast<const char *>(path.c_str()));
    return count < 0 || static_cast<size_t>(count) >= capacity;
}
int FDKSS_CALL request_reload(void *, const char *, char *out, size_t capacity) {
    if (runtime_control::changing_mods(runtime)) {
        std::snprintf(out, capacity, "reload requires a running mod outside startup and stop");
        return 1;
    }
    commands.fetch_or(command_reload);
    const auto count = std::snprintf(out, capacity, "queued");
    return count < 0 || static_cast<size_t>(count) >= capacity;
}
int FDKSS_CALL enqueue_console(void *, const fdkss_value *args, std::size_t count, fdkss_result_fn emit,
                               void *sink, char *error, std::size_t capacity) {
    if (count != 2 || args[0].type != FDKSS_STRING || args[1].type != FDKSS_STRING ||
        !args[0].string || !args[1].string || args[0].string_size > 255 || args[1].string_size > 8192) {
        std::snprintf(error, capacity, "expected target mod and Lua source strings"); return 1;
    }
    try {
        const std::string target(args[0].string, args[0].string_size);
        fdkss_value value{}; value.type = FDKSS_INTEGER;
        value.integer = developer_overlay::enqueue(target, std::string(args[1].string, args[1].string_size),
            fdkss_native_caller(runtime), runtime_control::console_target(runtime, target));
        return emit(sink, &value);
    } catch (const std::exception &failure) { std::snprintf(error, capacity, "%s", failure.what()); return 1; }
}
void publish_mod_names() {
    loaded_mod_names.clear();
    size_t count = 0;
    if (!runtime || fdkss_mod_count(runtime, &count) != FDKSS_OK) return;
    for (size_t i = 0; i < count; ++i) {
        char name[256]{};
        if (fdkss_mod_name(runtime, i, name, sizeof(name)) == FDKSS_OK) loaded_mod_names.emplace_back(name);
    }
}
int FDKSS_CALL hook_supported(void *, const fdkss_value *args, size_t count,
    fdkss_result_fn emit, void *sink, char *error, size_t capacity) {
    if (count != 1 || args[0].type != FDKSS_STRING) {
        std::snprintf(error, capacity, "expected engine function name string"); return 1;
    }
    fdkss_value value{}; value.type = FDKSS_BOOLEAN;
    const std::string_view name(args[0].string, args[0].string_size);
    value.boolean = profile->sky_extensions() && (name == "application.update" ||
        ((name == "script.command" || name == "script.command.argument" || name == "script.command.capture" ||
          name == "script.command.completion") && vm_installed) ||
        ((name == "actor.type_name" || name == "actor.type_id" || name == "actor.type_flags" || name == "actor.get_transform") && actor_hooks::active()) ||
        (name=="actor.set_placement" && placement_hooks::active()) ||
        (name=="status.resource_change" && resource_hooks::active()));
    return emit(sink, &value);
}
void update_event(const char *phase, double &delta, std::uintptr_t &result) {
    if (!runtime) return;
    fdkss_value values[3]{};
    values[0].type = FDKSS_STRING; values[0].string = "application"; values[0].string_size = 11;
    values[1].type = FDKSS_NUMBER; values[1].number = delta;
    values[2].type = FDKSS_INTEGER; values[2].integer = static_cast<std::int64_t>(result);
    const bool pre = std::strcmp(phase, "hook.application.update.pre") == 0;
    fdkss_filter_values(runtime, phase, values, pre ? 2 : 3, pre ? 1 : 2, 0, pre ? 1 : 0);
    if (pre) delta = values[1].number;
    else result = static_cast<std::uintptr_t>(values[2].integer);
}
std::string utf8(const std::filesystem::path &path) {
    const auto value = path.u8string();
    return {reinterpret_cast<const char *>(value.data()), value.size()};
}
void reload_mods() {
    if (!runtime) return;
    std::unordered_set<std::string> enabled_mods;
    const auto folders = runtime_control::begin_refresh(*runtime);
    if (!folders) return;
    for (const auto &folder : *folders) {
        const auto name = utf8(folder.filename());
        enabled_mods.insert(name);
        const auto status = fdkss_reload(runtime, name.c_str());
        if (status == FDKSS_INVALID_ARGUMENT)
            logger(nullptr, name.c_str(), "skipped: use letters, digits, underscores or hyphens in mod names");
        else if (status != FDKSS_OK) logger(nullptr, name.c_str(), fdkss_last_error(runtime));
    }
    std::vector<std::string> disabled_mods;
    std::size_t count = 0;
    if (fdkss_mod_count(runtime, &count) == FDKSS_OK) {
        for (std::size_t index = 0; index < count; ++index) {
            char name[256]{};
            if (fdkss_mod_name(runtime, index, name, sizeof(name)) == FDKSS_OK && !enabled_mods.contains(name))
                disabled_mods.emplace_back(name);
        }
    }
    for (const auto &name : disabled_mods) {
        if (fdkss_unload(runtime, name.c_str()) != FDKSS_OK) logger(nullptr, name.c_str(), fdkss_last_error(runtime));
        else logger(nullptr, name.c_str(), "disabled and unloaded");
    }
    publish_mod_names();
    if (profile->sky_extensions() &&
        !content_overlay::refresh(mods_directory, assets_enabled, runtime, asset_exclusions, &*folders))
        logger(nullptr, "FDKss", content_overlay::error().c_str());
}
bool stop_scripts() {
    if(!title_phase::stop()) {logger(nullptr,"FDKss","Title phase hook restoration refused");return false;}
    if(!scene_loads::stop()) {logger(nullptr,"FDKss","Scene load hook restoration refused");return false;}
    if (profile->sky_extensions()) sky1_scripts::stop_jobs();
    if (profile->sky_extensions() && !program_lifetimes::stop()) {
        logger(nullptr, "FDKss", "Script descriptor hook still active; retry stop/detach"); return false;
    }
    if (!developer_overlay::stop()) {
        logger(nullptr, "FDKss", "Could not restore renderer hook; retry stop/detach"); return false;
    }
    if (profile->sky_extensions() && !content_overlay::stop()) {
        logger(nullptr, "FDKss", "Could not restore content hook; retry stop/detach"); return false;
    }
    if (profile->sky_extensions() && !vm_hooks::stop()) {
        logger(nullptr, "FDKss", "Could not restore VM command slots; retry stop/detach"); return false;
    }
    vm_installed = false;
    if (profile->sky_extensions() && !actor_construction::stop()) {
        logger(nullptr, "FDKss", "Could not restore Actor constructor/base destructor; retry stop/detach"); return false;
    }
    if (profile->sky_extensions() && !actor_hooks::stop()) {
        logger(nullptr, "FDKss", "Could not restore actor getter slots; retry stop/detach"); return false;
    }
    if(profile->sky_extensions() && !resource_hooks::stop()) {logger(nullptr,"FDKss","Could not restore native resource hook; retry stop/detach");return false;}
    if(profile->sky_extensions() && !placement_hooks::stop()) {logger(nullptr,"FDKss","Could not restore character placement hook; retry stop/detach");return false;}
    if (runtime) {
        if (fdkss_destroy(runtime) != FDKSS_OK) return false;
        runtime = nullptr;
        loaded_mod_names.clear();
        logger(nullptr, "FDKss", "Lua stopped for this session");
    }
    if (profile->sky_extensions() && !(profile->second_sky() ? sky2::restore_changes() : sky1::restore_changes())) {
        logger(nullptr, "FDKss", "Could not restore engine changes; retry stop/detach before ending the session");
        return false;
    }
    return true;
}
void restore_hook();
std::uintptr_t run_scripts(double delta, bool wall_clock = false, std::uintptr_t result = 0) {
    if (!installed.load(std::memory_order_acquire)) return result;
    DWORD expected = 0;
    const DWORD thread = GetCurrentThreadId();
    owner.compare_exchange_strong(expected, thread);
    if (owner.load() != thread) return result;
    if (profile->second_sky() && !sky2::owner_thread()) return result;
    if (in_callback) return result;
    in_callback = true;
    try {
        if (wall_clock) {
            const auto now = std::chrono::steady_clock::now();
            delta = attempted ? std::chrono::duration<double>(now - last_tick).count() : 0.0;
            last_tick = now;
        }
        if (!std::isfinite(delta) || delta < 0) {
            in_callback = false;
            return result;
        }
        ++update_count;
        current_delta = delta;
        if (profile->sky_extensions()) { if (profile->second_sky()) sky2::refresh_scene(); else sky1::refresh_scene(); }
        if (!attempted) {
            attempted = true;
            if (profile->sky_extensions() && !(profile->second_sky() ? sky2::start_lifetimes() : sky1::start_lifetimes()))
                throw std::runtime_error("Actor destructor slots changed; refusing unsafe object references");
#if !defined(FDKSS_TEST_PROFILE)
            if (profile->sky_extensions()) {
                auto *target = reinterpret_cast<unsigned char *>(GetModuleHandleW(nullptr)) +
                    (profile->second_sky() ? 0x654640 : 0x51bf50);
                constexpr unsigned char prologue[]{0x48, 0x89, 0x5c, 0x24, 0x20, 0x55, 0x56, 0x57};
                if (std::memcmp(target, prologue, sizeof(prologue)) != 0)
                    logger(nullptr, "FDKss", "FileStream open prologue changed; content overlay unavailable");
                else if (!content_overlay::start(target, mods_directory))
                    logger(nullptr, "FDKss", content_overlay::error().c_str());
                if (!program_lifetimes::start(profile->second_sky(), thread))
                    logger(nullptr, "FDKss", "Script descriptor destructor changed; unload tracking unavailable");
            }
#endif
            char thread_message[128]{};
            std::snprintf(thread_message, sizeof(thread_message), "Initializing Lua on thread %lu (%s)",
                static_cast<unsigned long>(thread), profile->source());
            logger(nullptr, "FDKss", thread_message);
            const auto root = utf8(mods_directory);
            scene_loads::start(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),profile->sha256);
            title_phase::start(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),owner.load(),profile->sha256);
            if (fdkss_create(root.c_str(), logger, nullptr, &runtime) == FDKSS_OK) {
                fdkss_register_native(runtime, "game.name", game_name, nullptr);
                fdkss_register_native(runtime, "game.build_sha256", build_hash, nullptr);
                fdkss_register_native(runtime, "game.update_info", update_info, nullptr);
                fdkss_register_native(runtime, "game.capabilities", capability_info, nullptr);
                if (application_state::select(profile->sha256))
                    fdkss_register_typed_native(runtime, "engine.application_state", application_state_copy, nullptr);
                if (application_viewport::select(profile->sha256))
                    fdkss_register_typed_native(runtime, "engine.application_viewport", application_viewport_copy, nullptr);
                if (application_timing::select(profile->sha256))
                    fdkss_register_typed_native(runtime,"engine.application_timing",application_timing_copy,nullptr);
                if (framework_timing::select(profile->sha256))
                    fdkss_register_typed_native(runtime,"engine.framework_timing",framework_timing_copy,nullptr);
                if(scene_loads::enabled.load()) {
                    fdkss_register_typed_native(runtime,"engine.scene_load",scene_load_copy,nullptr);
                    fdkss_register_typed_native(runtime,"engine.scene_load_history",scene_load_history_copy,nullptr);
                }
                if(scene_loads::enabled.load() && current_scene::select(profile->sha256))
                    fdkss_register_typed_native(runtime,"engine.current_scene",current_scene_copy,nullptr);
                const auto *inventory=scene_inventory::select(profile->sha256);
                if(scene_loads::enabled.load() && inventory) {
                    fdkss_register_typed_native(runtime,"engine.scene_inventory",scene_inventory_copy<false>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.scene_tree",scene_inventory_copy<true>,nullptr);
                    if(inventory->groups) {
                        fdkss_register_typed_native(runtime,"engine.scene_tree_groups",scene_inventory_copy<true,scene_inventory::GroupCopy::directory>,nullptr);
                        fdkss_register_typed_native(runtime,"engine.scene_tree_group_members",scene_inventory_copy<true,scene_inventory::GroupCopy::members>,nullptr);
                        if(nordics_boss_actor::select(profile->sha256))
                            fdkss_register_typed_native(runtime,"engine.nordics_boss_actor",nordics_boss_actor_copy,nullptr);
                    }
                    fdkss_register_typed_native(runtime,"engine.scene_actor_class_ancestry",scene_actor_ancestry_copy,nullptr);
                }
                if(scene_loads::enabled.load() && scene_actors::select(profile->sha256))
                    fdkss_register_typed_native(runtime,"engine.scene_actors",scene_actors_copy,nullptr);
                if(scene_loads::enabled.load() && scene_actor_metadata::select(profile->sha256)) {
                    fdkss_register_typed_native(runtime,"engine.scene_actor_metadata",scene_actor_metadata_copy,nullptr);
                    fdkss_register_typed_native(runtime,"engine.scene_actor_name_count",scene_actor_name_count,nullptr);
                }
                if(scene_loads::enabled.load() && scene_actor_details::supported(profile->sha256)) {
                    fdkss_register_typed_native(runtime,"engine.scene_actor_details",scene_actor_details_copy<false>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.scene_actor_tree_details",scene_actor_details_copy<true>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.scene_actor_slot_matches",scene_actor_details_copy<true,true>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.scene_actor_page",scene_actor_page_copy<>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.scene_actor_page_by_path",scene_actor_page_copy<true>,nullptr);
                    if(enemy_actor_health::select(profile->sha256))
                        fdkss_register_typed_native(runtime,"engine.scene_actor_slot_health",scene_actor_page_copy<true,PageStatus::enemy>,nullptr);
                    if(kyoto_player_health::supported(profile->sha256)) {
                        fdkss_register_typed_native(runtime,"engine.scene_actor_slot_keys",scene_actor_page_copy<true,PageStatus::kyoto_keys>,nullptr);
                        fdkss_register_typed_native(runtime,"engine.scene_actor_selector_page",scene_actor_page_copy<true,PageStatus::kyoto_pose>,nullptr);
                        fdkss_register_typed_native(runtime,"engine.scene_actor_by_selector",scene_actor_by_selector,nullptr);
                    }
                    if(controlled_character_max_health::select(profile->sha256))
                        fdkss_register_typed_native(runtime,"engine.scene_actor_selected_nordics_health_page",
                            scene_actor_page_copy<true,PageStatus::selected_nordics_health>,nullptr);
                    if(!field_character_health::select(profile->sha256).empty() || kyoto_player_health::supported(profile->sha256))
                        fdkss_register_typed_native(runtime,"engine.scene_actor_selected_health_page",
                            scene_actor_page_copy<true,PageStatus::selected_health>,nullptr);
                    if(field_character_health::select_resources(profile->sha256))
                        fdkss_register_typed_native(runtime,"engine.scene_actor_selected_resources_page",
                            scene_actor_page_copy<true,PageStatus::selected_resources>,nullptr);
                    if(std::strcmp(profile->sha256,controlled_character::horizon_sha)==0) {
                        fdkss_register_typed_native(runtime,"engine.set_player_position_if_current",horizon_position_if_current<>,nullptr);
                        fdkss_register_typed_native(runtime,"engine.set_scene_actor_position_if_current",horizon_position_if_current<true>,nullptr);
                        fdkss_register_typed_native(runtime,"engine.controlled_character_orientation",horizon_orientation<>,nullptr);
                        fdkss_register_typed_native(runtime,"engine.set_scene_actor_orientation_if_current",horizon_orientation<true>,nullptr);
                    }
                }
                if(scene_loads::enabled.load() && (controlled_character::select(profile->sha256) ||
                        controlled_character::field_player(profile->sha256))) {
                    fdkss_register_typed_native(runtime,"engine.controlled_character",
                        controlled_character_copy<controlled_character::Field::pose>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.controlled_character_slot",controlled_character_slot_copy<false>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.controlled_character_location",controlled_character_slot_copy<true>,nullptr);
                }
                if(scene_loads::enabled.load() && controlled_character_health::select(profile->sha256)) {
                    fdkss_register_typed_native(runtime,"engine.controlled_character_health",
                        controlled_character_copy<controlled_character::Field::health>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.controlled_party_member",
                        controlled_character_copy<controlled_character::Field::health,PartyQuery::selected>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.party_member",
                        controlled_character_copy<controlled_character::Field::health,PartyQuery::by_id>,nullptr);
                }
                if(scene_loads::enabled.load() && !field_character_health::select(profile->sha256).empty())
                    fdkss_register_typed_native(runtime,"engine.controlled_character_health_i32",
                        controlled_character_copy<controlled_character::Field::health>,nullptr);
                if(scene_loads::enabled.load() && field_character_health::select_resources(profile->sha256)) {
                    fdkss_register_typed_native(runtime,"engine.player_resources",field_character_resources_copy<false>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.player_resource_sample",field_character_resources_copy<true>,nullptr);
                    if(std::strcmp(profile->sha256,controlled_character::horizon_sha)==0) {
                        fdkss_register_typed_native(runtime,"engine.set_player_resource_if_current",horizon_cp_if_current<>,nullptr);
                        fdkss_register_typed_native(runtime,"engine.set_scene_actor_resource_if_current",horizon_cp_if_current<true>,nullptr);
                    }
                }
                if(turn_battle::select(profile->sha256))
                    fdkss_register_typed_native(runtime,"engine.turn_battle",turn_battle_copy,nullptr);
                if(kyoto_wave_battle::supported(profile->sha256))
                    fdkss_register_typed_native(runtime,"engine.wave_battle",kyoto_wave_battle_copy,nullptr);
                if(scene_loads::enabled.load() && kyoto_player_health::supported(profile->sha256))
                    fdkss_register_typed_native(runtime,"engine.player_health_sample",kyoto_player_health_copy,nullptr);
                if(scene_loads::enabled.load() && scene_actor_spatial::select(profile->sha256))
                    fdkss_register_typed_native(runtime,"engine.scene_actor_spatial",scene_actor_spatial_copy,nullptr);
                if(quartz_slots::select(profile->sha256)) {
                    fdkss_register_typed_native(runtime,"engine.stored_character_ids",character_keys_copy,nullptr);
                    fdkss_register_typed_native(runtime,"engine.quartz_slots",quartz_slot_copy,nullptr);
                }
                if(inventory_counts::select(profile->sha256)) {
                    fdkss_register_typed_native(runtime,"engine.inventory_counts",inventory_count_copy<>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.inventory_items",inventory_items_copy,nullptr);
                    fdkss_register_typed_native(runtime,"engine.inventory_records",inventory_count_copy<true>,nullptr);
                }
                if(item_definitions::select(profile->sha256)) {
                    using item_definitions::Fields;
                    fdkss_register_typed_native(runtime,"engine.item_definitions",item_definition_copy<Fields::stack>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.named_item_definitions",item_definition_copy<Fields::names>,nullptr);
                    fdkss_register_typed_native(runtime,"engine.quartz_item_definitions",item_definition_copy<Fields::quartz>,nullptr);
                }
                if(orbment_slots::select(profile->sha256)) {
                    fdkss_register_typed_native(runtime,"engine.orbment_slot_definitions",orbment_slot_copy,nullptr);
                    fdkss_register_typed_native(runtime,"engine.quartz_catalog",quartz_catalog_copy,nullptr);
                }
                if(vector_rotation::select(profile->sha256))
                {
                    constexpr fdkss_value_type packed=FDKSS_STRING;
                    const fdkss_signature signature{&packed,1,&packed,1};
                    fdkss_register_typed_native_signature(runtime,"engine.rotate_vector",rotate_vector,nullptr,&signature);
                }
                if(title_phase::enabled.load()) fdkss_register_typed_native(runtime,"engine.title_phase",title_phase_copy,nullptr);
                fdkss_register_native(runtime, "game.mod_names", mod_names, nullptr);
                fdkss_register_native(runtime, "game.mod_directory", mod_directory, nullptr);
                fdkss_register_native(runtime, "game.request_reload", request_reload, nullptr);
                if (profile->driver != Driver::framework_frame)
                    fdkss_register_native(runtime, "game.overlay", developer_overlay::command, nullptr);
                if (profile->sky_extensions()) {
                    fdkss_register_typed_native(runtime,"game.mod_panel",developer_overlay::mod_panel,runtime);
                    static native_math::Context native_math_context{reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),profile->second_sky()};
                    fdkss_register_typed_native(runtime,"engine.native_abs",native_math::absolute,&native_math_context);
                    fdkss_register_typed_native(runtime,"engine.native_min",native_math::minimum,&native_math_context);
                    fdkss_register_typed_native(runtime,"engine.native_max",native_math::maximum,&native_math_context);
                    fdkss_register_typed_native(runtime,"engine.native_sqrt",native_math::square_root,&native_math_context);
                    fdkss_register_typed_native(runtime, "engine.actor_hook_info", actor_hooks::info, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_hook_probe", actor_hooks::request_probe, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_hook_probe_result", actor_hooks::probe_result, nullptr);
                    fdkss_register_typed_native(runtime,"engine.placement_hook_info",placement_hooks::info,nullptr);
                    fdkss_register_typed_native(runtime,"engine.resource_hook_info",resource_hooks::info,nullptr);
                    fdkss_register_typed_native(runtime,"engine.resource_battle_membership",resource_hooks::battle_membership,nullptr);
                    fdkss_register_typed_native(runtime,"engine.placement_hook_probe",placement_hooks::request_probe,nullptr);
                    fdkss_register_typed_native(runtime,"engine.placement_hook_probe_result",placement_hooks::probe_result,nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_constructor_info", actor_construction::info, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_constructor_self_test", actor_construction::self_test, nullptr);
                    sky1_scripts::bind_jobs(runtime, profile->second_sky() ? &sky2_catalog : nullptr);
                    fdkss_register_native(runtime, "game.script_lifetimes", program_lifetimes::info, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_program_lifetime_self_test", program_lifetimes::self_test, nullptr);
                }
                fdkss_register_typed_native(runtime, "game.console_enqueue", enqueue_console, nullptr);
                fdkss_register_typed_native(runtime, "game.console_result", developer_overlay::result, nullptr);
                if (profile->driver != Driver::framework_frame) {
                    fdkss_register_typed_native(runtime, "game.browser_request", developer_overlay::browser_request, runtime);
                    fdkss_register_typed_native(runtime, "game.browser_info", developer_overlay::browser_info, nullptr);
                    fdkss_register_typed_native(runtime, "game.browser_result", developer_overlay::browser_result, nullptr);
                    fdkss_register_typed_native(runtime, "game.browser_call", developer_overlay::browser_call, runtime);
                    fdkss_register_typed_native(runtime, "game.browser_watch", developer_overlay::browser_watch, runtime);
                }
                fdkss_register_typed_native(runtime, "engine.hook_supported", hook_supported, nullptr);
                if (profile->sky_extensions()) {
                    fdkss_register_native(runtime, "game.framework", inspect_framework, nullptr);
                    if (content_overlay::status().enabled)
                        fdkss_register_typed_native(runtime, "game.asset_provider", asset_provider, nullptr);
                    fdkss_register_native(runtime, "game.objects", inspect_objects, nullptr);
                    fdkss_register_native(runtime, "game.scene", inspect_scene, nullptr);
                    fdkss_register_native(runtime, "game.player", inspect_player, nullptr);
                }
                if (profile->sky_extensions() && !profile->second_sky()) {
                    fdkss_register_native(runtime, "game.content", inspect_content, nullptr);
                    fdkss_register_native(runtime, "game.file_requests", inspect_file_requests, nullptr);
                    fdkss_register_native(runtime, "game.set_time_scale", change_time_scale, nullptr);
                    fdkss_register_typed_native(runtime, "engine.get", sky1::get_property, nullptr);
                    fdkss_register_typed_native(runtime, "engine.property_schema", engine_property_schema::describe<false>, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_method_schema", sky1::actor_method_schema, nullptr);
                    fdkss_register_typed_native(runtime, "engine.player_resources", sky1::player_resources, nullptr);
                    fdkss_register_typed_native(runtime, "engine.battle_snapshot", sky1::battle_roster, nullptr);
                    fdkss_register_typed_native(runtime, "engine.battle_activity", sky1::battle_activity, nullptr);
                    fdkss_register_typed_native(runtime, "engine.player_conditions", sky1::player_conditions, nullptr);
                    fdkss_register_typed_native(runtime, "engine.character_resources", sky1::character_resources, nullptr);
                    fdkss_register_typed_native(runtime, "engine.character_model", sky1::character_model, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_model", sky1::actor_model, nullptr);
                    fdkss_register_typed_native(runtime, "engine.character_status_value", sky1::character_status_value, nullptr);
                    fdkss_register_typed_native(runtime, "engine.character_conditions", sky1::character_conditions, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_player_resource", sky1::set_player_resource, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_player_resource_if_current", sky1::set_player_resource_if_current, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_character_resource_if_current", sky1::set_character_resource_if_current, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_reference_status", sky1::actor_reference_status, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_scene_locations", sky1::actor_scene_locations, nullptr);
                    fdkss_register_typed_native(runtime, "engine.scene_actor_at_path", sky1::scene_actor_at_path, nullptr);
                    fdkss_register_typed_native(runtime, "engine.scene_actor_slots_by_path", sky1::scene_actor_slots_by_path, nullptr);
                    fdkss_register_typed_native(runtime, "engine.scene_paths", sky1::scene_paths, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_property_kind", sky1::actor_property_kind, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set", sky1::set_property, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_time_scale_if_current",sky1::set_time_scale_if_current,nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_player_coordinate_if_current", sky1::set_player_coordinate_if_current, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_player_position_if_current", sky1::set_player_position_if_current, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_player_actor_position_if_current", sky1::set_player_actor_position_if_current, nullptr);
                    fdkss_register_typed_native(runtime, "engine.list", sky1::list_objects, nullptr);
                    fdkss_register_typed_native(runtime, "engine.class_info", sky1::class_info, nullptr);
                    fdkss_register_typed_native(runtime, "engine.call", sky1::call_method, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_command_groups", native_commands::groups, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_command_info", native_commands::info, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_command_page", native_commands::page, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_names", sky1_scripts::names, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_info", sky1_scripts::info, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_functions", sky1_scripts::functions, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_function_info", sky1_scripts::function_info, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_function_at", sky1_scripts::function_at, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_parameters_at", sky1_scripts::parameters_at, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_registered_parameters_at", sky1_scripts::registered_parameters_at, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_registered_functions", sky1_scripts::registered_functions, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_registered_variables", sky1_scripts::registered_variables, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_preview_registered_pure", sky1_scripts::preview_registered_pure, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_registrations", sky1_scripts::registrations, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_registered_variable", sky1_scripts::registered_variable, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_registered_variable_at", sky1_scripts::registered_variable_at, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_variables", sky1_scripts::variables, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_variable_info", sky1_scripts::variable_info, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_variable_set", sky1_scripts::set_variable, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_self_test", sky1_scripts::self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_constant", sky1_scripts::call_constant, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_pure", sky1_scripts::call_pure, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_pure_preview", sky1_scripts::preview_pure, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_pure_self_test", sky1_scripts::pure_self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_arithmetic_self_test", sky1_scripts::arithmetic_self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_float_self_test", sky1_scripts::float_self_test, nullptr);
                    fdkss_register_typed_native(runtime,"engine.vm_native_math_self_test",sky1_scripts::native_math_self_test,nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_branch_self_test", sky1_scripts::branch_self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_loop_self_test", sky1_scripts::loop_self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_budget_self_test", sky1_scripts::budget_self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_lease_self_test", sky1_scripts::lease_self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_global_self_test", sky1_scripts::global_self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_nested_self_test", sky1_scripts::nested_self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_comparison_self_test", sky1_scripts::comparison_self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.vm_default_self_test", sky1_scripts::default_self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.resource_read", sky1::read_resource, nullptr);
#if !defined(FDKSS_TEST_PROFILE)
                    const auto image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
                    void **slots[]{reinterpret_cast<void **>(image + 0x7fc550 + 0x20),
                        reinterpret_cast<void **>(image + 0x8041e8 + 0x20)};
                    vm_installed = code_integrity::body(image,0x4b29f0,vm_dispatch_size,vm_dispatch_sha256) &&
                        vm_hooks::start(slots, 2, reinterpret_cast<void *>(image + 0x4b29f0), runtime, thread);
                    if (!vm_installed) logger(nullptr, "FDKss", "VM dispatch body or slots changed; VM hooks unavailable");
#endif
                }
                if (profile->second_sky()) {
                    fdkss_register_native(runtime, "game.content", inspect_content, nullptr);
                    fdkss_register_native(runtime, "game.file_requests", inspect_file_requests, nullptr);
                    fdkss_register_typed_native(runtime, "engine.get", sky2::get_property, nullptr);
                    fdkss_register_typed_native(runtime, "engine.property_schema", engine_property_schema::describe<true>, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_method_schema", sky2::actor_method_schema, nullptr);
                    fdkss_register_typed_native(runtime, "engine.player_resources", sky2::player_resources, nullptr);
                    fdkss_register_typed_native(runtime, "engine.battle_snapshot", sky2::battle_roster, nullptr);
                    fdkss_register_typed_native(runtime, "engine.battle_activity", sky2::battle_activity, nullptr);
                    fdkss_register_typed_native(runtime, "engine.player_conditions", sky2::player_conditions, nullptr);
                    fdkss_register_typed_native(runtime, "engine.character_resources", sky2::character_resources, nullptr);
                    fdkss_register_typed_native(runtime, "engine.character_model", sky2::character_model, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_model", sky2::actor_model, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_field_monster_setup", sky2::actor_field_monster_setup, nullptr);
                    fdkss_register_typed_native(runtime, "engine.character_status_value", sky2::character_status_value, nullptr);
                    fdkss_register_typed_native(runtime, "engine.character_conditions", sky2::character_conditions, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_player_resource", sky2::set_player_resource, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_player_resource_if_current", sky2::set_player_resource_if_current, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_character_resource_if_current", sky2::set_character_resource_if_current, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_reference_status", sky2::actor_reference_status, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_scene_locations", sky2::actor_scene_locations, nullptr);
                    fdkss_register_typed_native(runtime, "engine.scene_actor_at_path", sky2::scene_actor_at_path, nullptr);
                    fdkss_register_typed_native(runtime, "engine.scene_actor_slots_by_path", sky2::scene_actor_slots_by_path, nullptr);
                    fdkss_register_typed_native(runtime, "engine.scene_paths", sky2::scene_paths, nullptr);
                    fdkss_register_typed_native(runtime, "engine.actor_property_kind", sky2::actor_property_kind, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set", sky2::set_property, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_time_scale_if_current",sky2::set_time_scale_if_current,nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_player_coordinate_if_current", sky2::set_player_coordinate_if_current, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_player_position_if_current", sky2::set_player_position_if_current, nullptr);
                    fdkss_register_typed_native(runtime, "engine.set_player_actor_position_if_current", sky2::set_player_actor_position_if_current, nullptr);
                    fdkss_register_typed_native(runtime, "engine.list", sky2::list_objects, nullptr);
                    fdkss_register_typed_native(runtime, "engine.class_info", sky2::class_info, nullptr);
                    fdkss_register_typed_native(runtime, "engine.call", sky2::call_method, nullptr);
                    fdkss_register_typed_native(runtime, "engine.script_command_groups", native_commands::groups, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_command_info", native_commands::info, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_command_page", native_commands::page, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_names", sky1_scripts::names, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_info", sky1_scripts::info, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_functions", sky1_scripts::functions, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_function_info", sky1_scripts::function_info, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_function_at", sky1_scripts::function_at, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_parameters_at", sky1_scripts::parameters_at, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_registered_parameters_at", sky1_scripts::registered_parameters_at, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_registered_functions", sky1_scripts::registered_functions, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_registered_variables", sky1_scripts::registered_variables, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_preview_registered_pure", sky1_scripts::preview_registered_pure, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_registrations", sky1_scripts::registrations, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_registered_variable", sky1_scripts::registered_variable, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_registered_variable_at", sky1_scripts::registered_variable_at, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_variables", sky1_scripts::variables, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_variable_info", sky1_scripts::variable_info, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_variable_set", sky1_scripts::set_variable, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_self_test", sky1_scripts::self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_constant", sky1_scripts::call_constant, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_pure", sky1_scripts::call_pure, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.script_pure_preview", sky1_scripts::preview_pure, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_pure_self_test", sky1_scripts::pure_self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_arithmetic_self_test", sky1_scripts::arithmetic_self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_float_self_test", sky1_scripts::float_self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime,"engine.vm_native_math_self_test",sky1_scripts::native_math_self_test,&sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_branch_self_test", sky1_scripts::branch_self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_loop_self_test", sky1_scripts::loop_self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_budget_self_test", sky1_scripts::budget_self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_lease_self_test", sky1_scripts::lease_self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_global_self_test", sky1_scripts::global_self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_nested_self_test", sky1_scripts::nested_self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_comparison_self_test", sky1_scripts::comparison_self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.vm_default_self_test", sky1_scripts::default_self_test, &sky2_catalog);
                    fdkss_register_typed_native(runtime, "engine.content_self_test", sky2::content_self_test, nullptr);
                    fdkss_register_typed_native(runtime, "engine.resource_read", sky2::read_resource, nullptr);
#if !defined(FDKSS_TEST_PROFILE)
                    // Independently traced Sky 2 Thread dispatch: RCX=this,
                    // EDX=group, R8D=command. Both primary tables share it.
                    const auto image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
                    void **slots[]{reinterpret_cast<void **>(image + 0xb13128 + 0x20),
                        reinterpret_cast<void **>(image + 0xb1c318 + 0x20)};
                    vm_installed = code_integrity::body(image,0x5e63c0,vm_dispatch_size,vm_dispatch_sha256) &&
                        vm_hooks::start(slots, 2, reinterpret_cast<void *>(image + 0x5e63c0), runtime, thread);
                    if (!vm_installed) logger(nullptr, "FDKss", "Sky 2 VM dispatch body or slots changed; VM hooks unavailable");
#endif
                }
#if !defined(FDKSS_TEST_PROFILE)
                if (profile->sky_extensions() && !actor_construction::start(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)), profile->second_sky(), thread))
                    logger(nullptr, "FDKss", "Actor constructor profile changed; constructor tracking unavailable");
                if (profile->sky_extensions() && !actor_hooks::start(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)), profile->second_sky(), runtime, thread))
                    logger(nullptr, "FDKss", "Actor getter slots changed; actor hooks unavailable");
                if(profile->sky_extensions() && !resource_hooks::start(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),profile->second_sky(),runtime,thread))
                    logger(nullptr,"FDKss","Native resource setter profile changed; resource hooks unavailable");
                if(profile->sky_extensions() && !placement_hooks::start(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),profile->second_sky(),runtime,thread))
                    logger(nullptr,"FDKss","Character placement profile changed; placement hooks unavailable");
#endif
                if (fdkss_start(runtime) != FDKSS_OK) {
                    logger(nullptr, "FDKss", fdkss_last_error(runtime));
                    actor_construction::stop();
                    actor_hooks::stop();
                    resource_hooks::stop();
                    placement_hooks::stop();
                    vm_hooks::stop(); vm_installed = false;
                    fdkss_destroy(runtime);
                    runtime = nullptr;
                }
                publish_mod_names();
#if !defined(FDKSS_TEST_PROFILE)
                if (runtime && profile->sky_extensions()) developer_overlay::bind_browser(profile->second_sky(),
                    profile->second_sky() ? sky2::get_property : sky1::get_property,
                    profile->second_sky() ? sky2::list_objects : sky1::list_objects,
                    profile->second_sky() ? sky2::set_property : sky1::set_property,
                    profile->second_sky() ? sky2::call_method : sky1::call_method);
                if (runtime && profile->sky_extensions() && !developer_overlay::start(profile->second_sky()))
                    logger(nullptr, "FDKss", "Renderer profile changed; developer overlay unavailable");
#endif
            } else logger(nullptr, "FDKss", "Could not initialize Mods directory");
            last_tick = std::chrono::steady_clock::now();
        }
        if (runtime) {
            if(profile->sky_extensions())placement_hooks::service_probe();
            if (profile->sky_extensions()) sky1_scripts::service_jobs(runtime,static_cast<float>(delta));
            if (profile->sky_extensions()) program_lifetimes::emit_events(runtime);
            if (profile->sky_extensions()) actor_construction::emit_events(runtime);
            if (profile->sky_extensions()) { if (profile->second_sky()) sky2::emit_lifetime_events(runtime); else sky1::emit_lifetime_events(runtime); }
            if (profile->sky_extensions() && actor_hooks::probe_pending()) {
                fdkss_value args[2]{};for(auto &arg : args)arg.type=FDKSS_STRING;
                args[0].string="player";args[0].string_size=6;args[1].string="address";args[1].string_size=7;
                std::uintptr_t actor=0;char error[128]{};
                const auto getter=profile->second_sky() ? sky2::get_property : sky1::get_property;
                getter(nullptr,args,2,+[](void *out,const fdkss_value *value)->int {
                    if(value->type!=FDKSS_STRING || value->string_size<3 || value->string_size>32 ||
                        value->string[0]!='0' || value->string[1]!='x')return 1;
                    const auto end=value->string+value->string_size;
                    const auto parsed=std::from_chars(value->string+2,end,*static_cast<std::uintptr_t *>(out),16);
                    return parsed.ec!=std::errc{} || parsed.ptr!=end;
                },&actor,error,sizeof(error));
                actor_hooks::service_probe(actor);
            }
            // Collect frame controls before consuming a mod's pending request.
            // Stop and detach outrank a full reload, which replaces each slot once.
            DWORD foreground_pid = 0;
            GetWindowThreadProcessId(GetForegroundWindow(), &foreground_pid);
            const bool focused = foreground_pid == GetCurrentProcessId();
            const bool down = focused && (GetAsyncKeyState(VK_F10) & 0x8000) != 0;
            const bool stop = focused && (GetAsyncKeyState(VK_F11) & 0x8000) != 0;
            if (down && !reload_down) commands.fetch_or(command_reload);
            if (stop && !stop_down) commands.fetch_or(command_stop);
            reload_down = down;
            stop_down = stop;
            runtime_control::tick(runtime, delta, commands.load() == 0);
            if (profile->sky_extensions()) content_overlay::select_layers(assets_enabled, runtime, asset_exclusions);
            developer_overlay::service(runtime);
            if (profile->sky_extensions() && developer_overlay::needs_game_snapshot()) {
                developer_overlay::Snapshot snapshot{};
                snapshot.updates = update_count; snapshot.owner_thread = thread;
                const auto getter = profile->second_sky() ? sky2::get_property : sky1::get_property;
                const auto number = +[](void *sink, const fdkss_value *value) -> int {
                    if (value->type == FDKSS_NUMBER) *static_cast<double *>(sink) = value->number;
                    else if (value->type == FDKSS_INTEGER) *static_cast<double *>(sink) = static_cast<double>(value->integer);
                    else return 1;
                    return 0;
                };
                fdkss_value args[2]{};
                for (auto &arg : args) arg.type = FDKSS_STRING;
                args[0].string = "scene"; args[0].string_size = 5;
                args[1].string = "map_id"; args[1].string_size = 6;
                char error[128]{};
                getter(nullptr, args, 2, +[](void *sink, const fdkss_value *value) -> int {
                    if (value->type != FDKSS_STRING) return 1;
                    auto *snapshot = static_cast<developer_overlay::Snapshot *>(sink);
                    const auto size = std::min(value->string_size, sizeof(snapshot->map) - 1);
                    std::memcpy(snapshot->map, value->string, size); return 0;
                }, &snapshot, error, sizeof(error));
                args[0].string = "player"; args[0].string_size = 6;
                snapshot.player_available = true;
                const char *names[]{"position_x", "position_y", "position_z"};
                for (int axis = 0; axis < 3; ++axis) {
                    args[1].string = names[axis]; args[1].string_size = 10;
                    if (getter(nullptr, args, 2, number, &snapshot.position[axis], error, sizeof(error))) snapshot.player_available = false;
                }
                args[0].string = "framework"; args[0].string_size = 9;
                args[1].string = "time_scale"; args[1].string_size = 10;
                getter(nullptr, args, 2, number, &snapshot.time_scale, error, sizeof(error));
                developer_overlay::publish(snapshot);
            }
            if (profile->sky_extensions()) update_event("hook.application.update.post", delta, result);
            if (!(commands.load() & (command_stop | command_detach))) {
                static keyboard_input::State keyboard;
                std::array<bool, 256> keys{};
                if (focused) for (int key = 8; key < 255; ++key) keys[key] = (GetAsyncKeyState(key) & 0x8000) != 0;
                keyboard.sample(focused && !developer_overlay::captures_keyboard(), keys, [](int key, bool pressed, int modifiers) {
                    fdkss_value values[3]{};
                    values[0].type = FDKSS_INTEGER; values[0].integer = key;
                    values[1].type = FDKSS_BOOLEAN; values[1].boolean = pressed;
                    values[2].type = FDKSS_INTEGER; values[2].integer = modifiers;
                    fdkss_emit_values(runtime, "input.key", values, 3);
                });
            }
        }
        live_console::pump(runtime);
        const unsigned requested = commands.exchange(0);
        if (requested & command_detach) {
            if (stop_scripts()) restore_hook();
        } else if (requested & command_stop) stop_scripts();
        else if (requested & command_reload) reload_mods();
    } catch (const std::exception &e) { logger(nullptr, "FDKss", e.what()); }
    catch (...) { logger(nullptr, "FDKss", "Unexpected adapter error"); }
    in_callback = false;
    return result;
}
void __cdecl pump() {
    original.load(std::memory_order_acquire)();
    run_scripts(0.0, true);
}
void framework_frame_post(double delta, std::uintptr_t result) {
    run_scripts(delta, false, result);
}
std::uintptr_t __fastcall application_update(void *application, float delta) {
    if (installed.load(std::memory_order_acquire) && owner.load() == GetCurrentThreadId() && runtime &&
        !in_callback && std::isfinite(delta) && delta >= 0) {
        in_callback = true;
        try {
            if (profile->second_sky()) sky2::refresh_scene(); else sky1::refresh_scene();
            double filtered = delta;
            std::uintptr_t unused = 0;
            update_event("hook.application.update.pre", filtered, unused);
            delta = static_cast<float>(filtered);
        } catch (const std::exception &e) { logger(nullptr, "FDKss", e.what()); }
        catch (...) { logger(nullptr, "FDKss", "Unexpected pre-update hook error"); }
        in_callback = false;
    }
    const auto result = original_update.load(std::memory_order_acquire)(application, delta);
    // The engine update method releases its internal lock before returning.
    // Run Lua afterward, before Framework signals the main thread that this update ended.
    return run_scripts(static_cast<double>(delta), false, result);
}
void restore_hook() {
    if (profile->driver == Driver::framework_frame) {
        const bool restored = framework_bridge::stop();
        installed.store(false, std::memory_order_release);
        live_console::stop();
        logger(nullptr, "FDKss", restored ? "Framework frame detached; complete original body verified; DLL remains pinned" :
            "Framework frame restoration refused; callback dispatch disabled; foreign bytes and pinned trampoline retained");
        return;
    }
    const auto replacement = profile->sky_extensions() ? reinterpret_cast<void *>(&application_update) : reinterpret_cast<void *>(&pump);
    const auto target = profile->sky_extensions() ? reinterpret_cast<void *>(original_update.load()) : reinterpret_cast<void *>(original.load());
    DWORD protection = 0, ignored = 0;
    if (!VirtualProtect(hook_slot, sizeof(void *), PAGE_READWRITE, &protection)) {
        logger(nullptr, "FDKss", "Hook restoration failed; request detach again");
        return;
    }
    void *previous = InterlockedCompareExchangePointer(reinterpret_cast<void *volatile *>(hook_slot), target, replacement);
    if (!VirtualProtect(hook_slot, sizeof(void *), protection, &ignored))
        logger(nullptr, "FDKss", "Could not restore hook-page protection");
    installed.store(false, std::memory_order_release);
    live_console::stop();
    logger(nullptr, "FDKss", previous == replacement ? "Hook detached; DLL remains loaded" :
        "Hook slot changed externally; left it untouched and disabled Lua");
}
std::filesystem::path module_path(HMODULE module) {
    wchar_t path[32768]{};
    const DWORD length = GetModuleFileNameW(module, path, 32768);
    if (!length || length >= 32768) throw std::runtime_error("could not resolve module path");
    return std::filesystem::path(path);
}
std::string hash_file(const std::filesystem::path &path) {
    std::ifstream stream(path, std::ios::binary);
    if (!stream) throw std::runtime_error("could not open game executable");
    BCRYPT_ALG_HANDLE algorithm = nullptr;
    BCRYPT_HASH_HANDLE hash = nullptr;
    struct Cleanup {
        BCRYPT_ALG_HANDLE &a; BCRYPT_HASH_HANDLE &h;
        ~Cleanup() { if (h) BCryptDestroyHash(h); if (a) BCryptCloseAlgorithmProvider(a, 0); }
    } cleanup{algorithm, hash};
    if (BCryptOpenAlgorithmProvider(&algorithm, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0 ||
        BCryptCreateHash(algorithm, &hash, nullptr, 0, nullptr, 0, 0) < 0)
        throw std::runtime_error("could not initialize SHA-256");
    char buffer[65536];
    while (stream) {
        stream.read(buffer, sizeof(buffer));
        if (stream.gcount() && BCryptHashData(hash, reinterpret_cast<PUCHAR>(buffer),
            static_cast<ULONG>(stream.gcount()), 0) < 0) throw std::runtime_error("SHA-256 failed");
    }
    if (!stream.eof()) throw std::runtime_error("could not read game executable");
    unsigned char digest[32]{};
    if (BCryptFinishHash(hash, digest, sizeof(digest), 0) < 0) throw std::runtime_error("SHA-256 failed");
    constexpr char hex[] = "0123456789abcdef";
    std::string result;
    for (auto byte : digest) { result += hex[byte >> 4]; result += hex[byte & 15]; }
    return result;
}
void **find_pump_slot(HMODULE module) {
    auto *base = reinterpret_cast<unsigned char *>(module);
    auto *dos = reinterpret_cast<IMAGE_DOS_HEADER *>(base);
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return nullptr;
    auto *nt = reinterpret_cast<IMAGE_NT_HEADERS64 *>(base + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE || nt->FileHeader.Machine != IMAGE_FILE_MACHINE_AMD64) return nullptr;
    const auto &directory = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (!directory.VirtualAddress) return nullptr;
    auto *entry = reinterpret_cast<IMAGE_IMPORT_DESCRIPTOR *>(base + directory.VirtualAddress);
    for (; entry->Name; ++entry) {
        if (_stricmp(reinterpret_cast<char *>(base + entry->Name), "steam_api64.dll") != 0) continue;
        if (!entry->OriginalFirstThunk) return nullptr;
        auto *names = reinterpret_cast<IMAGE_THUNK_DATA64 *>(base + entry->OriginalFirstThunk);
        auto *slots = reinterpret_cast<IMAGE_THUNK_DATA64 *>(base + entry->FirstThunk);
        for (; names->u1.AddressOfData; ++names, ++slots) {
            if (IMAGE_SNAP_BY_ORDINAL64(names->u1.Ordinal)) continue;
            auto *import = reinterpret_cast<IMAGE_IMPORT_BY_NAME *>(base + names->u1.AddressOfData);
            if (std::strcmp(reinterpret_cast<char *>(import->Name), "SteamAPI_RunCallbacks") == 0)
                return reinterpret_cast<void **>(&slots->u1.Function);
        }
    }
    return nullptr;
}
}

// Called explicitly by the injector after LoadLibrary has completed.
// No initialization under loader lock; the module remains loaded until process exit.
extern "C" __declspec(dllexport) DWORD WINAPI FDKssAttach(void *) {
    try {
        std::lock_guard lock(attachment_mutex);
        if (installed.load()) return ERROR_ALREADY_EXISTS;
        HMODULE self = nullptr;
        if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
            reinterpret_cast<LPCWSTR>(&FDKssAttach), &self)) return GetLastError();
        const auto directory = module_path(self).parent_path();
        logfile.open(directory / "FDKss.log", std::ios::app);
        if (!logfile) return ERROR_ACCESS_DENIED;
        const auto game = module_path(nullptr);
        const auto fingerprint = hash_file(game);
        for (const auto &candidate : profiles) {
            if (_wcsicmp(game.filename().c_str(), candidate.file) == 0 && fingerprint == candidate.sha256)
                profile = &candidate;
        }
        if (!profile) {
            logger(nullptr, "FDKss", "Unsupported executable/build; refusing to install hook");
            logfile.close();
            return ERROR_BAD_EXE_FORMAT;
        }
        mods_directory = directory / "Mods";
        std::filesystem::create_directories(mods_directory);
        if (profile->driver == Driver::framework_frame) {
            framework_bridge::Profile contract{};
            if (profile->sky_extensions() || !profile->frame_contract || !profile->frame_contract(contract)) return ERROR_INVALID_DATA;
            scene_loads::start_code(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)),profile->sha256);
            if (!framework_bridge::install(contract, framework_frame_post)) {
                if(!scene_loads::stop())logger(nullptr,"FDKss","Scene observer restoration failed after frame installation refusal");
                return ERROR_INVALID_DATA;
            }
            logger(nullptr, "FDKss", "Attached framework frame bridge; core mod platform only; waiting for the proved owner");
            installed.store(true, std::memory_order_release);
            if (!live_console::start()) logger(nullptr, "FDKss", "Live console unavailable; frame bridge and mods remain active");
            return ERROR_SUCCESS;
        }
        if (profile->driver == Driver::application_update && !profile->sky_extensions()) return ERROR_INVALID_DATA;
        void **slot = profile->sky_extensions() ? (profile->second_sky() ? sky2::update_slot() : sky1::update_slot()) :
            find_pump_slot(GetModuleHandleW(nullptr));
#if defined(FDKSS_TEST_ENGINE_PROFILE)
        if (_wcsicmp(game.filename().c_str(), L"fdkss_adapter_fixture.exe") == 0) {
            using FixtureSlot = void **(__cdecl *)(void);
            const auto fixture_slot = reinterpret_cast<FixtureSlot>(GetProcAddress(GetModuleHandleW(nullptr), "TestUpdateSlot"));
            slot = fixture_slot ? fixture_slot() : nullptr;
        }
#endif
        if (!slot || !*slot) return ERROR_PROC_NOT_FOUND;
        hook_slot = slot;
        // Pin the DLL: unloading it while the IAT references pump would be unsafe.
        if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
            reinterpret_cast<LPCWSTR>(&FDKssAttach), &self)) return GetLastError();
        DWORD protection = 0;
        if (!VirtualProtect(slot, sizeof(void *), PAGE_READWRITE, &protection)) return GetLastError();
        void *replacement = nullptr;
        if (profile->sky_extensions()) {
            original_update.store(reinterpret_cast<Update>(*slot), std::memory_order_release);
            replacement = reinterpret_cast<void *>(&application_update);
        } else {
            original.store(reinterpret_cast<Pump>(*slot), std::memory_order_release);
            replacement = reinterpret_cast<void *>(&pump);
        }
        InterlockedExchangePointer(reinterpret_cast<void *volatile *>(slot), replacement);
        DWORD ignored = 0;
        if (!VirtualProtect(slot, sizeof(void *), protection, &ignored))
            logger(nullptr, "FDKss", "Warning: could not restore IAT page protection");
        logger(nullptr, "FDKss", profile->sky_extensions() ?
            "Attached; waiting for FDK application update to initialize Lua" :
            "Attached; waiting for Steam callback pump to initialize Lua");
        installed.store(true, std::memory_order_release);
        if (!live_console::start()) logger(nullptr, "FDKss", "Live console unavailable; update hook and mods remain active");
        return ERROR_SUCCESS;
    } catch (...) { return ERROR_DLL_INIT_FAILED; }
}
extern "C" __declspec(dllexport) DWORD WINAPI FDKssRequestReload(void *) {
    if (!installed.load(std::memory_order_acquire)) return ERROR_INVALID_STATE;
    commands.fetch_or(command_reload);
    return ERROR_SUCCESS;
}
extern "C" __declspec(dllexport) DWORD WINAPI FDKssRequestStop(void *) {
    if (!installed.load(std::memory_order_acquire)) return ERROR_INVALID_STATE;
    commands.fetch_or(command_stop);
    return ERROR_SUCCESS;
}
extern "C" __declspec(dllexport) DWORD WINAPI FDKssRequestDetach(void *) {
    if (!installed.load(std::memory_order_acquire)) return ERROR_INVALID_STATE;
    commands.fetch_or(command_detach);
    return ERROR_SUCCESS;
}
