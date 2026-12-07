#include "fdkss/plugin.h"
#include <cstdio>
#include <cstring>
#include <string_view>
#include <thread>
#ifndef FDKSS_FIXTURE_BUILD
#define FDKSS_FIXTURE_BUILD 1
#endif
struct State {
    const fdkss_plugin_host *host;
    fdkss_describe_binding_fn describe = nullptr;
    double elapsed = 0;
    fdkss_plugin_read_snapshot_fn read = nullptr;
    void *reader_context = nullptr;
    fdkss_plugin_send_event_fn send = nullptr;
    void *sender_context = nullptr;
    fdkss_plugin_observe_snapshot_fn observe = nullptr;
    fdkss_plugin_cancel_snapshot_fn cancel = nullptr;
    uint64_t token=0, samples=0, instance=0, revision=0;
    size_t sample_size=0;
    int initial=0;
    unsigned char sample_bytes[3]{};
    bool rearm=false;
};
#if FDKSS_FIXTURE_BUILD == 2
static int FDKSS_CALL watch_sample(void *user, uint64_t token, const fdkss_snapshot_sample *sample,
        char *, size_t) {
    auto &state=*static_cast<State *>(user);
    if (token!=state.token || sample->size>sizeof(state.sample_bytes) ||
        (!sample->instance && (sample->bytes || sample->size || sample->revision)) ||
        (sample->instance && (!sample->bytes || !sample->revision))) return 1;
    ++state.samples;
    state.initial=sample->initial;
    state.instance=sample->instance;
    state.revision=sample->revision;
    state.sample_size=sample->size;
    std::memset(state.sample_bytes,0xee,sizeof(state.sample_bytes));
    if (sample->size) std::memcpy(state.sample_bytes,sample->bytes,sample->size);
    if (state.rearm) {
        state.rearm=false;
        int removed=0;
        const auto context=state.host->context;
        if (state.cancel(context,token,&removed)!=FDKSS_OK || !removed ||
            state.observe(context,"Isolated","peer_data",1,watch_sample,&state,&state.token)!=FDKSS_OK) return 1;
    }
    return 0;
}
static int FDKSS_CALL failing_sample(void *user, uint64_t, const fdkss_snapshot_sample *, char *error, size_t capacity) {
    auto &state=*static_cast<State *>(user);
    state.host->log(state.host->context,"failing watch delivered");
    std::snprintf(error,capacity,"fixture failed snapshot callback");
    return 1;
}
static fdkss_status start_watch(State &state) {
    return state.observe(state.host->context,"Isolated","peer_data",1,watch_sample,&state,&state.token);
}
static int FDKSS_CALL peer_watch(void *user, const char *input, char *output, size_t capacity) {
    auto &state=*static_cast<State *>(user);
    const std::string_view command=input;
    if (!state.observe || !state.cancel) return 1;
    if (command=="watch") {
        if (start_watch(state)!=FDKSS_OK) return 1;
    } else if (command=="rearm") {
        state.rearm=true;
    } else if (command=="cancel") {
        int removed=0;
        if (state.cancel(state.host->context,state.token,&removed)!=FDKSS_OK) return 1;
        std::snprintf(output,capacity,"%d",removed);
    } else if (command=="fail") {
        uint64_t token;
        if (state.observe(state.host->context,"Isolated","peer_data",1,failing_sample,&state,&token)!=FDKSS_OK) return 1;
    } else if (command=="sample") {
        std::snprintf(output,capacity,"%llu %d %llu %llu %zu %02x%02x%02x",
            static_cast<unsigned long long>(state.samples),state.initial,
            static_cast<unsigned long long>(state.instance),static_cast<unsigned long long>(state.revision),
            state.sample_size,unsigned(state.sample_bytes[0]),unsigned(state.sample_bytes[1]),unsigned(state.sample_bytes[2]));
    } else return 1;
    return 0;
}
static int FDKSS_CALL message_sample(void *user,const char *,char *output,size_t capacity) {
    const auto &state=*static_cast<State *>(user);
    char bytes[]{'A',0,'B'};
    uint64_t sequence=0;
    if (!state.send || state.send(state.sender_context,"fixture",1,bytes,sizeof(bytes),&sequence)!=FDKSS_OK) return 1;
    bytes[0]='X';
    std::snprintf(output,capacity,"%llu",static_cast<unsigned long long>(sequence));
    return 0;
}
static int FDKSS_CALL peer_sample(void *user, const char *, char *output, size_t capacity) {
    const auto &state = *static_cast<State *>(user);
    if (!state.read) return 1;
    size_t size = 0;
    uint64_t instance = 0, revision = 0;
    auto read = [&](void *buffer, size_t length) {
        return state.read(state.reader_context, "Isolated", "peer_data", 1, buffer, length, &size, &instance, &revision);
    };
    unsigned char bytes[3]{0xee,0xee,0xee};
    const auto status = read(bytes, 1);
    if (size > 1) {
        if (status != FDKSS_INVALID_ARGUMENT || bytes[0] != 0xee || !instance || !revision) return 1;
        const auto expected_instance = instance, expected_revision = revision;
        if (read(bytes, sizeof(bytes)) != FDKSS_OK || instance != expected_instance || revision != expected_revision) return 1;
    } else if (status != FDKSS_OK) return 1;
    std::snprintf(output, capacity, "%llu %llu %zu %02x%02x%02x",
        static_cast<unsigned long long>(instance), static_cast<unsigned long long>(revision), size,
        unsigned(bytes[0]), unsigned(bytes[1]), unsigned(bytes[2]));
    return 0;
}
#endif
static int FDKSS_CALL elapsed(void *user, const fdkss_value *, size_t count,
    fdkss_result_fn emit, void *sink, char *error, size_t capacity) {
    if (count) { std::snprintf(error, capacity, "elapsed takes no arguments"); return 1; }
    fdkss_value value{}; value.type = FDKSS_NUMBER; value.number = static_cast<State *>(user)->elapsed;
    return emit(sink, &value);
}
static int FDKSS_CALL version(void *, const char *, char *output, size_t capacity) {
    std::snprintf(output, capacity, "build-%d", FDKSS_FIXTURE_BUILD); return 0;
}
static int FDKSS_CALL capture(void *user, const fdkss_value *value) {
    if (value->type != FDKSS_INTEGER || value->integer != 42) return 1;
    *static_cast<bool *>(user) = true; return 0;
}
static int FDKSS_CALL start(const fdkss_plugin_host *host, void **output, char *error, size_t capacity) {
    if (host->size != sizeof(*host) || host->abi_version != FDKSS_PLUGIN_ABI_VERSION) return 1;
    auto *state = new State{host}; *output = state;
    host->log(host->context, "native-start");
    if (host->register_typed(host->context, "native.elapsed", elapsed, state) != FDKSS_OK ||
        host->register_string(host->context, "native.version", version, nullptr) != FDKSS_OK) return 1;
#if FDKSS_FIXTURE_BUILD == 2
    if (host->register_string(host->context, "native.peer_sample", peer_sample, state) != FDKSS_OK ||
        host->register_string(host->context, "native.peer_watch", peer_watch, state) != FDKSS_OK ||
        host->register_string(host->context, "native.message_sample", message_sample, state) != FDKSS_OK) return 1;
#endif
    fdkss_status other = FDKSS_OK;
    std::thread thread([&] { other = host->register_typed(host->context, "native.other", elapsed, state); }); thread.join();
    if (other != FDKSS_WRONG_THREAD) return 1;
    char response[128];
    if (host->call_string(host->context, "test.echo", "plugin", response, sizeof(response)) != FDKSS_OK ||
        std::string_view(response) != "echo:plugin") return 1;
    fdkss_value argument{}; argument.type = FDKSS_INTEGER; argument.integer = 42;
    bool captured = false;
    if (host->invoke(host->context, "typed.echo", &argument, 1, capture, &captured, error, capacity) != FDKSS_OK || !captured) return 1;
    captured=false;
    if (host->invoke(host->context,"typed.bad_result",&argument,1,capture,&captured,error,capacity)!=FDKSS_ERROR || captured) return 1;
    argument.type=FDKSS_NUMBER;
    if (host->invoke(host->context,"typed.echo",&argument,1,capture,&captured,error,capacity)!=FDKSS_INVALID_ARGUMENT || captured) return 1;
    if (std::string_view(host->mod_name) == "StartFailure") {
        std::snprintf(error, capacity, "fixture start failure"); return 1;
    }
    return 0;
}
static int FDKSS_CALL update(void *user, double delta, char *error, size_t capacity) {
    auto *state = static_cast<State *>(user);
    state->elapsed += delta;
    state->host->log(state->host->context, "native-update");
    if (state->host->register_typed(state->host->context, "native.late", elapsed, state) != FDKSS_ERROR) return 1;
    if (std::string_view(state->host->mod_name) == "UpdateFailure") {
        std::snprintf(error, capacity, "fixture update failure"); return 1;
    }
    return 0;
}
static int FDKSS_CALL event(void *user, const char *name, const fdkss_value *values, size_t count,
    char *error, size_t capacity) {
    auto *state = static_cast<State *>(user);
    if (std::string_view(name) == "custom.unselected") state->host->log(state->host->context, "unselected-event");
    if (std::string_view(name) != "custom.native") return 0;
    state->host->log(state->host->context, "native-event");
    if (count != 1 || values[0].type != FDKSS_INTEGER || values[0].integer != 42) return 1;
    if (std::string_view(state->host->mod_name) == "EventFailure") {
        std::snprintf(error, capacity, "fixture event failure"); return 1;
    }
    return 0;
}
static void FDKSS_CALL stop(void *user) {
    auto *state = static_cast<State *>(user);
    if (!state) return;
    fdkss_binding_info info{};
    if (state->describe && state->describe(state->host->context, "test.echo", &info)==FDKSS_OK &&
            info.kind==FDKSS_BINDING_STRING)
        state->host->log(state->host->context,"describe at stop");
    uint64_t sequence;
    if (state->send && state->send(state->sender_context,"fixture",1,nullptr,0,&sequence)==FDKSS_ERROR)
        state->host->log(state->host->context,"sender-expired");
    if (state->read) {
        size_t size;
        uint64_t instance, revision;
        if (state->read(state->reader_context, "Isolated", "peer_data", 1, nullptr, 0,
                        &size, &instance, &revision) == FDKSS_ERROR)
            state->host->log(state->host->context, "reader-expired");
    }
    if (state->cancel && state->token) {
        int removed;
        if (state->cancel(state->host->context,state->token,&removed)==FDKSS_ERROR)
            state->host->log(state->host->context,"observer-expired");
    }
    state->host->log(state->host->context, "native-stop");
    delete state;
}
static int FDKSS_CALL filter(void *user, const char *name, const fdkss_value *, size_t count, size_t index,
    fdkss_value *value, char *, size_t) {
    auto *state = static_cast<State *>(user);
    if (std::string_view(name) != "custom.filter" || count != 1 || index != 0) return 0;
    if (std::string_view(state->host->mod_name) == "FilterNative") value->integer += 10;
    if (std::string_view(state->host->mod_name) == "FilterFailure") value->type = FDKSS_STRING;
    return 0;
}
#if FDKSS_FIXTURE_BUILD == 2
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginBindSnapshotObserver(void *user,
        fdkss_plugin_observe_snapshot_fn observe, fdkss_plugin_cancel_snapshot_fn cancel, void *context,
        char *, size_t) {
    auto &state=*static_cast<State *>(user);
    if (context!=state.host->context) return 1;
    state.observe=observe;
    state.cancel=cancel;
    if (std::string_view(state.host->mod_name)!="AlphaNative") return 0;
    fdkss_status foreign_observe=FDKSS_OK,foreign_cancel=FDKSS_OK;
    std::thread worker([&] {
        uint64_t token=0;
        int removed=0;
        foreign_observe=observe(context,"Isolated","peer_data",1,watch_sample,&state,&token);
        foreign_cancel=cancel(context,1,&removed);
    });
    worker.join();
    uint64_t token=1;
    if (foreign_observe!=FDKSS_WRONG_THREAD || foreign_cancel!=FDKSS_WRONG_THREAD ||
        observe(context,"bad/path","peer_data",1,watch_sample,&state,&token)!=FDKSS_INVALID_ARGUMENT ||
        token!=0) return 1;
    return start_watch(state)!=FDKSS_OK;
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginStartWithBindings(const fdkss_plugin_host *host,
        fdkss_describe_binding_fn describe, void **output, char *error, size_t capacity) {
    if (start(host,output,error,capacity)) return 1;
    static_cast<State *>(*output)->describe=describe;
    fdkss_binding_info info{};
    auto lookup=[&](const char *name) { return describe(host->context,name,&info); };
    fdkss_status foreign=FDKSS_OK;
    std::thread worker([&] { foreign=lookup("typed.echo"); });
    worker.join();
    if (foreign!=FDKSS_WRONG_THREAD || lookup("")!=FDKSS_INVALID_ARGUMENT ||
        describe(host->context,"typed.echo",nullptr)!=FDKSS_INVALID_ARGUMENT) return 1;
    if (lookup("typed.echo")!=FDKSS_OK || info.kind!=FDKSS_BINDING_TYPED || !info.has_signature ||
        info.parameter_count!=1 || info.return_count!=1 || info.parameters[0]!=FDKSS_INTEGER ||
        info.returns[0]!=FDKSS_INTEGER) return 1;
    info.parameters[0]=FDKSS_NIL;
    if (lookup("typed.echo")!=FDKSS_OK || info.parameters[0]!=FDKSS_INTEGER) return 1;
    if (lookup("typed.empty")!=FDKSS_OK || !info.has_signature || info.parameter_count || info.return_count ||
        lookup("typed.dynamic")!=FDKSS_OK || info.kind!=FDKSS_BINDING_TYPED || info.has_signature ||
        lookup("test.echo")!=FDKSS_OK || info.kind!=FDKSS_BINDING_STRING ||
        lookup("native.elapsed")!=FDKSS_OK || info.kind!=FDKSS_BINDING_ABSENT ||
        lookup("missing")!=FDKSS_OK || info.kind!=FDKSS_BINDING_ABSENT) return 1;
    host->log(host->context,"described host bindings");
    return 0;
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginBindEventSender(void *user,
        fdkss_plugin_send_event_fn send,void *context,char *,size_t) {
    auto &state=*static_cast<State *>(user);
    state.send=send;
    state.sender_context=context;
    uint64_t sequence=0;
    fdkss_status foreign=FDKSS_OK;
    std::thread worker([&]{foreign=send(context,"fixture",1,"",0,&sequence);});
    worker.join();
    return foreign!=FDKSS_WRONG_THREAD || send(context,"fixture",1,nullptr,0,&sequence)!=FDKSS_ERROR ||
        send(context,"bad/name",1,"",0,&sequence)!=FDKSS_INVALID_ARGUMENT ||
        send(context,"fixture",1,nullptr,1,&sequence)!=FDKSS_INVALID_ARGUMENT ||
        send(context,"fixture",1,"",4097,&sequence)!=FDKSS_INVALID_ARGUMENT ||
        send(context,"fixture",0,"",0,&sequence)!=FDKSS_INVALID_ARGUMENT;
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginBindSnapshotReader(void *user,
        fdkss_plugin_read_snapshot_fn read, void *context, char *, size_t) {
    auto &state = *static_cast<State *>(user);
    state.read = read;
    state.reader_context = context;
    size_t size;
    uint64_t instance, revision;
    auto attempt = [&] { return read(context, "Isolated", "peer_data", 1, nullptr, 0, &size, &instance, &revision); };
    fdkss_status foreign = FDKSS_OK;
    std::thread worker([&] { foreign = attempt(); });
    worker.join();
    return foreign != FDKSS_WRONG_THREAD || attempt() != FDKSS_ERROR;
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginBindSnapshotPublisher(void *,
        fdkss_plugin_publish_snapshot_fn publish,void *context,char *,size_t) {
    uint64_t result=0;
    fdkss_status foreign=FDKSS_OK;
    std::thread worker([&] { foreign=publish(context,"data",1,"test",4,&result); });
    worker.join();
    if (foreign!=FDKSS_WRONG_THREAD || publish(context,"bad/name",1,"",0,&result)!=FDKSS_INVALID_ARGUMENT ||
        publish(context,"data",0,"",0,&result)!=FDKSS_INVALID_ARGUMENT ||
        publish(context,"data",1,nullptr,1,&result)!=FDKSS_INVALID_ARGUMENT ||
        publish(context,"data",1,"",65537,&result)!=FDKSS_INVALID_ARGUMENT) return 1;
    if (publish(context,"data",1,"",0,&result)!=FDKSS_OK || result!=1 ||
        publish(context,"data",2,nullptr,0,&result)!=FDKSS_OK || result!=0 ||
        publish(context,"data",1,nullptr,0,&result)!=FDKSS_OK || result!=1) return 1;
    char bytes[]{'A',0,'B'};
    if (publish(context,"data",2,bytes,sizeof(bytes),&result)!=FDKSS_OK || result!=2) return 1;
    bytes[0]='Z';
    return 0;
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginDeclareSignatures(void *user,
        fdkss_add_signature_fn add,void *sink,char *,size_t) {
    const fdkss_value_type number=FDKSS_NUMBER;
    const fdkss_signature signature{nullptr,0,&number,1};
    if (add(sink,"native.elapsed",&signature)) return 1;
    if (std::string_view(static_cast<State *>(user)->host->mod_name)=="SignatureFailure")
        add(sink,"native.elapsed",&signature); // Ignore failure to test candidate rejection.
    return 0;
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginSubscribeEvents(void *user, fdkss_add_event_fn add,
        void *sink, char *, size_t) {
    const auto *state=static_cast<State *>(user);
    const std::string_view mod=state->host->mod_name;
    if (mod=="SelectionFailure") { add(sink,nullptr); return 0; }
    if (mod=="Silent") return 0;
    char event_name[]="custom.native";
    const int result=add(sink,event_name) || add(sink,event_name);
    event_name[0]='X';
    return result;
}
#endif
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginQuery(uint32_t abi, fdkss_plugin_exports *output, size_t capacity) {
    if (abi != FDKSS_PLUGIN_ABI_VERSION || !output || capacity < FDKSS_PLUGIN_EXPORTS_BASE_SIZE) return 1;
#if defined(FDKSS_FIXTURE_LEGACY_ABI)
    if (capacity != FDKSS_PLUGIN_EXPORTS_BASE_SIZE) return 1;
#endif
    const size_t bytes = capacity >= sizeof(*output) ? sizeof(*output) : FDKSS_PLUGIN_EXPORTS_BASE_SIZE;
    fdkss_plugin_exports table{}; table.size = static_cast<uint32_t>(bytes); table.abi_version = FDKSS_PLUGIN_ABI_VERSION;
#if defined(FDKSS_FIXTURE_BAD_ABI)
    table.abi_version = 999;
#endif
    table.start = start; table.update = update; table.event = event; table.stop = stop; table.filter = filter;
    std::memcpy(output, &table, bytes);
    return 0;
}
