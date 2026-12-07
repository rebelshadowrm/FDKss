#include "fdkss/plugin.h"
#include <cstdio>
#include <cstring>
#include <string_view>
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
struct Clock {
    const fdkss_plugin_host *host;
    double elapsed = 0;
    int64_t frames = 0, pre = 0, post = 0, thread = 0;
    int64_t callback_thread = 0;
    fdkss_plugin_publish_snapshot_fn publish = nullptr;
    fdkss_plugin_read_snapshot_fn read = nullptr;
    void *reader_context = nullptr;
    fdkss_plugin_send_event_fn send = nullptr;
    void *sender_context = nullptr;
    unsigned observed_period = 60;
    bool observing_settings = false;
};
static int FDKSS_CALL clock_values(void *user, const fdkss_value *, size_t count,
    fdkss_result_fn emit, void *sink, char *error, size_t capacity) {
    if (count) { std::snprintf(error, capacity, "native.clock takes no arguments"); return 1; }
    auto &clock = *static_cast<Clock *>(user);
    fdkss_value value{}; value.type = FDKSS_NUMBER; value.number = clock.elapsed;
    if (emit(sink, &value)) return 1;
    value.type = FDKSS_INTEGER;
    for (const auto integer : {clock.frames, clock.pre, clock.post, clock.thread}) {
        value.integer = integer; if (emit(sink, &value)) return 1;
    }
    return 0;
}
static int FDKSS_CALL callback_thread_value(void *user, const fdkss_value *, size_t count,
    fdkss_result_fn emit, void *sink, char *error, size_t capacity) {
    if (count) { std::snprintf(error, capacity, "native.clock_callback_thread takes no arguments"); return 1; }
    fdkss_value value{}; value.type = FDKSS_INTEGER;
    value.integer = static_cast<Clock *>(user)->callback_thread;
    return emit(sink, &value) ? 1 : 0;
}
static int FDKSS_CALL record_thread(void *user, const fdkss_value *value) {
    if (value->type == FDKSS_INTEGER) static_cast<Clock *>(user)->thread = value->integer;
    return 0;
}
static int start_clock(const fdkss_plugin_host *host, fdkss_describe_binding_fn describe,
        void **state, char *error, size_t capacity) {
    if (host->size != sizeof(*host) || host->abi_version != FDKSS_PLUGIN_ABI_VERSION) return 1;
    auto *clock = new Clock{host}; *state = clock;
    if (host->register_typed(host->context, "native.clock", clock_values, clock) != FDKSS_OK) {
        std::snprintf(error, capacity, "could not register native.clock"); return 1;
    }
    if (host->register_typed(host->context, "native.clock_callback_thread", callback_thread_value, clock) != FDKSS_OK) {
        std::snprintf(error, capacity, "could not register callback thread diagnostic"); return 1;
    }
    fdkss_value args[2]{};
    args[0].type = FDKSS_STRING; args[0].string = "framework"; args[0].string_size = 9;
    args[1].type = FDKSS_STRING; args[1].string = "update_thread"; args[1].string_size = 13;
    // The standalone host has no engine backend, which is also supported by this example.
    fdkss_binding_info getter{};
    if (describe && describe(host->context, "engine.get", &getter) != FDKSS_OK) {
        std::snprintf(error, capacity, "could not inspect engine.get");
        return 1;
    }
    if (!describe || getter.kind == FDKSS_BINDING_TYPED)
        host->invoke(host->context, "engine.get", args, 2, record_thread, clock, error, capacity);
    host->log(host->context, "NativeClock started");
    return 0;
}
static int FDKSS_CALL start(const fdkss_plugin_host *host, void **state, char *error, size_t capacity) {
    return start_clock(host, nullptr, state, error, capacity);
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginStartWithBindings(const fdkss_plugin_host *host,
        fdkss_describe_binding_fn describe, void **state, char *error, size_t capacity) {
    return start_clock(host, describe, state, error, capacity);
}
static unsigned sample_period(const Clock &clock) {
    if (clock.observing_settings) return clock.observed_period;
    unsigned char period = 0;
    size_t size = 0;
    uint64_t instance = 0, revision = 0;
    if (clock.read && clock.read(clock.reader_context, "ClockSettings", "sample_frames", 1,
            &period, sizeof(period), &size, &instance, &revision) == FDKSS_OK && size == 1 && period)
        return period;
    return 60;
}
static int FDKSS_CALL clock_setting(void *user, uint64_t, const fdkss_snapshot_sample *sample, char *, size_t) {
    auto &clock = *static_cast<Clock *>(user);
    const auto period = sample->size == 1 ? *static_cast<const unsigned char *>(sample->bytes) : 0;
    clock.observed_period = period ? period : 60;
    char message[128];
    std::snprintf(message, sizeof(message), "ClockSettings interval %u (instance %llu revision %llu, thread %lu)",
        clock.observed_period, static_cast<unsigned long long>(sample->instance),
        static_cast<unsigned long long>(sample->revision), GetCurrentThreadId());
    clock.host->log(clock.host->context, message);
    return 0;
}
static int FDKSS_CALL update(void *state, double delta, char *error, size_t capacity) {
    auto &clock = *static_cast<Clock *>(state);
    clock.callback_thread = GetCurrentThreadId();
    clock.elapsed += delta; ++clock.frames;
    if ((clock.publish || clock.send) && (clock.frames == 1 || clock.frames % sample_period(clock) == 0)) {
        char sample[96];
        const int size = std::snprintf(sample,sizeof(sample),"%lld %lld %lld %lld",
            static_cast<long long>(clock.frames), static_cast<long long>(clock.pre),
            static_cast<long long>(clock.post), static_cast<long long>(clock.callback_thread));
        uint64_t revision;
        if (size < 0 || static_cast<size_t>(size) >= sizeof(sample) ||
            (clock.publish && clock.publish(clock.host->context,"update_counts",1,sample,
                                            static_cast<size_t>(size),&revision) != FDKSS_OK)) {
            std::snprintf(error,capacity,"could not publish native update counts");
            return 1;
        }
        uint64_t sequence=0;
        if (clock.send && clock.send(clock.sender_context,"update_counts",1,sample,
                                     static_cast<size_t>(size),&sequence)!=FDKSS_OK) {
            std::snprintf(error,capacity,"could not send native update counts");
            return 1;
        }
        // A saturated event queue skips this notification. The latest snapshot remains readable.
    }
    return 0;
}
static int FDKSS_CALL event(void *state, const char *name, const fdkss_value *, size_t, char *, size_t) {
    auto &clock = *static_cast<Clock *>(state);
    if (std::string_view(name) == "hook.application.update.pre") ++clock.pre;
    if (std::string_view(name) == "hook.application.update.post") ++clock.post;
    return 0;
}
static void FDKSS_CALL stop(void *state) {
    auto *clock = static_cast<Clock *>(state);
    if (clock) { clock->host->log(clock->host->context, "NativeClock stopped"); delete clock; }
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginBindEventSender(void *state,
        fdkss_plugin_send_event_fn send, void *context, char *, size_t) {
    auto &clock=*static_cast<Clock *>(state);
    clock.send=send;
    clock.sender_context=context;
    return 0;
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginBindSnapshotReader(void *state,
        fdkss_plugin_read_snapshot_fn read, void *context, char *, size_t) {
    auto &clock = *static_cast<Clock *>(state);
    clock.read = read;
    clock.reader_context = context;
    return 0;
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginBindSnapshotObserver(void *state,
        fdkss_plugin_observe_snapshot_fn observe, fdkss_plugin_cancel_snapshot_fn, void *context, char *error, size_t capacity) {
    auto &clock = *static_cast<Clock *>(state);
    uint64_t token;
    if (observe(context, "ClockSettings", "sample_frames", 1, clock_setting, &clock, &token) != FDKSS_OK) {
        std::snprintf(error, capacity, "could not observe ClockSettings");
        return 1;
    }
    clock.observing_settings = true;
    return 0;
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginBindSnapshotPublisher(void *state,
        fdkss_plugin_publish_snapshot_fn publish, void *, char *, size_t) {
    static_cast<Clock *>(state)->publish = publish;
    return 0;
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginSubscribeEvents(void *, fdkss_add_event_fn add,
        void *sink, char *, size_t) {
    return add(sink,"hook.application.update.pre") || add(sink,"hook.application.update.post");
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginDeclareSignatures(void *,
        fdkss_add_signature_fn add, void *sink, char *, size_t) {
    const fdkss_value_type clock_types[]{FDKSS_NUMBER,FDKSS_INTEGER,FDKSS_INTEGER,FDKSS_INTEGER,FDKSS_INTEGER};
    const fdkss_signature clock{nullptr,0,clock_types,5};
    const fdkss_signature thread{nullptr,0,clock_types+1,1};
    return add(sink,"native.clock",&clock) || add(sink,"native.clock_callback_thread",&thread);
}
extern "C" FDKSS_PLUGIN_EXPORT int FDKSS_CALL FDKssPluginQuery(uint32_t abi, fdkss_plugin_exports *output, size_t capacity) {
    if (abi != FDKSS_PLUGIN_ABI_VERSION || !output || capacity < FDKSS_PLUGIN_EXPORTS_BASE_SIZE) return 1;
    const size_t bytes = capacity >= sizeof(*output) ? sizeof(*output) : FDKSS_PLUGIN_EXPORTS_BASE_SIZE;
    fdkss_plugin_exports table{}; table.size = static_cast<uint32_t>(bytes); table.abi_version = FDKSS_PLUGIN_ABI_VERSION;
    table.start = start; table.update = update; table.event = event; table.stop = stop;
    std::memcpy(output, &table, bytes);
    return 0;
}
