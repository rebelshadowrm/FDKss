#ifndef FDKSS_PLUGIN_H
#define FDKSS_PLUGIN_H
#include "api.h"
#if defined(_WIN32)
#define FDKSS_PLUGIN_EXPORT __declspec(dllexport)
#else
#define FDKSS_PLUGIN_EXPORT __attribute__((visibility("default")))
#endif
#ifdef __cplusplus
extern "C" {
#endif
#define FDKSS_PLUGIN_ABI_VERSION 1u
/* All host functions run synchronously on the runtime owner thread.
   The host and context are borrowed until stop returns. Do not retain them afterward.
   Registration is allowed only during start; bindings belong to this mod's Lua state.
   Use the host table, not imported fdkss.dll symbols. No work in DllMain. */
typedef struct fdkss_plugin_host {
    uint32_t size, abi_version;
    void *context;
    const char *mod_name;
    void (FDKSS_CALL *log)(void *context, const char *message);
    fdkss_status (FDKSS_CALL *register_string)(void *context, const char *name,
        fdkss_native_fn, void *user);
    fdkss_status (FDKSS_CALL *register_typed)(void *context, const char *name,
        fdkss_typed_native_fn, void *user);
    fdkss_status (FDKSS_CALL *call_string)(void *context, const char *name,
        const char *input, char *output, size_t capacity);
    fdkss_status (FDKSS_CALL *invoke)(void *context, const char *name,
        const fdkss_value *, size_t count, fdkss_result_fn, void *sink,
        char *error, size_t error_capacity);
} fdkss_plugin_host;
typedef struct fdkss_plugin_exports {
    uint32_t size, abi_version;
    /* Set *state to plugin-owned storage. Stop must handle partially initialized state. */
    int (FDKSS_CALL *start)(const fdkss_plugin_host *, void **state, char *error, size_t capacity);
    int (FDKSS_CALL *update)(void *state, double delta_seconds, char *error, size_t capacity);
    /* Custom typed/string events, including observer hooks. Start/stop/update use lifecycle functions. */
    int (FDKSS_CALL *event)(void *state, const char *event, const fdkss_value *, size_t count,
        char *error, size_t capacity);
    /* Join plugin-owned threads and release state before returning. Required, even without state. */
    void (FDKSS_CALL *stop)(void *state);
    /* Optional ABI 1 tail extension. Return a replacement scalar in value.
       Core validates its type/range. Args are read-only; observer event follows.
       Older plugins may export only FDKSS_PLUGIN_EXPORTS_BASE_SIZE bytes. */
    int (FDKSS_CALL *filter)(void *state, const char *event, const fdkss_value *, size_t count,
        size_t writable_index, fdkss_value *value, char *error, size_t capacity);
} fdkss_plugin_exports;
#define FDKSS_PLUGIN_EXPORTS_BASE_SIZE offsetof(fdkss_plugin_exports, filter)
/* Export this function from Native/main.dll. Query must not start engine work.
   Return nonzero if the requested ABI or output capacity is unsupported. */
typedef int (FDKSS_CALL *fdkss_plugin_query_fn)(uint32_t abi_version,
    fdkss_plugin_exports *output, size_t capacity);
/* Description of a host operation available through call_string or invoke.
   The caller owns this value. A typed operation may have no fixed signature.
   has_signature distinguishes that case from a declared zero-input, zero-result call. */
typedef enum fdkss_binding_kind {
    FDKSS_BINDING_ABSENT, FDKSS_BINDING_STRING, FDKSS_BINDING_TYPED
} fdkss_binding_kind;
typedef struct fdkss_binding_info {
    fdkss_binding_kind kind;
    uint32_t has_signature, parameter_count, return_count;
    fdkss_value_type parameters[64], returns[64];
} fdkss_binding_info;
typedef fdkss_status (FDKSS_CALL *fdkss_describe_binding_fn)(void *context, const char *name,
    fdkss_binding_info *output);
/* Optional ABI 1 export FDKssPluginStartWithBindings. Replaces the ordinary
   start callback on supporting hosts. Keep ordinary start for older hosts.
   describe uses host->context and is available on the owner thread through
   stop. Unknown or Lua-local names return OK with kind ABSENT. No binding is
   executed. Querying a binding provides no guarantee about a receiver or field. */
typedef int (FDKSS_CALL *fdkss_plugin_start_with_bindings_fn)(const fdkss_plugin_host *host,
    fdkss_describe_binding_fn describe, void **state, char *error, size_t capacity);
/* Optional ABI 1 export named FDKssPluginSubscribeEvents. Called once on the
   owner thread after successful start. Add exact, nonempty event names during
   this call only. The host copies each name; adding one twice is idempotent.
   With the export present, zero names selects no observer events. Without it,
   the host delivers all events. Update, stop and filter have separate callbacks.
   A failed selection rejects the candidate and calls stop. Older hosts ignore
   the export, so keep event-name checks in plugins supporting such hosts. */
typedef int (FDKSS_CALL *fdkss_add_event_fn)(void *sink, const char *event_name);
typedef int (FDKSS_CALL *fdkss_plugin_subscribe_events_fn)(void *state,
    fdkss_add_event_fn add, void *sink, char *error, size_t error_capacity);
/* Optional ABI 1 export FDKssPluginDeclareSignatures. After start, declare
   fixed signatures for any typed bindings registered by this mod. Names and
   type lists are borrowed only during add. Duplicate/invalid declarations
   reject the candidate. Older hosts ignore this export. */
typedef int (FDKSS_CALL *fdkss_add_signature_fn)(void *sink, const char *name,
    const fdkss_signature *signature);
typedef int (FDKSS_CALL *fdkss_plugin_declare_signatures_fn)(void *state,
    fdkss_add_signature_fn add, void *sink, char *error, size_t error_capacity);
/* Optional ABI 1 export FDKssPluginBindSnapshotPublisher. Called after start.
   The plugin may retain publish and context through stop. Invoke only on the owner
   thread. Channel uses 1..64 ASCII letters, digits, underscores or hyphens.
   Version is 1..INT32_MAX. A non-null buffer publishes up to 65536 copied bytes
   and returns the revision. Null with zero size clears the matching version and
   returns 1 if removed, 0 if absent. Failed candidates discard their own rows. */
typedef fdkss_status (FDKSS_CALL *fdkss_plugin_publish_snapshot_fn)(void *context,
    const char *channel, uint32_t version, const void *bytes, size_t size, uint64_t *result);
typedef int (FDKSS_CALL *fdkss_plugin_bind_snapshot_publisher_fn)(void *state,
    fdkss_plugin_publish_snapshot_fn publish, void *context, char *error, size_t error_capacity);
/* Optional ABI 1 export FDKssPluginBindEventSender. A loaded plugin can queue
   an event on its owner thread. Channel uses the snapshot naming rules.
   Version is 1..INT32_MAX, payload is at most 4096 bytes (NULL is allowed
   for zero bytes). OK returns a positive sequence when queued or zero when
   the queue is full. Function and context expire before native stop. */
typedef fdkss_status (FDKSS_CALL *fdkss_plugin_send_event_fn)(void *context,
    const char *channel, uint32_t version, const void *bytes, size_t size, uint64_t *sequence);
typedef int (FDKSS_CALL *fdkss_plugin_bind_event_sender_fn)(void *state,
    fdkss_plugin_send_event_fn send, void *context, char *error, size_t error_capacity);
/* Optional ABI 1 export FDKssPluginBindSnapshotReader. Save read and context
   after start. A loaded plugin can read a provider on the owner thread.
   Missing provider/channel/version returns OK with zero size, instance and
   revision. A short buffer returns INVALID_ARGUMENT with all three metadata
   fields filled and leaves output untouched. A matching empty value has a
   nonzero instance and revision. The copy has no trailing NUL. Initialization
   and native stop return ERROR. Release the function and context at stop. */
typedef fdkss_status (FDKSS_CALL *fdkss_plugin_read_snapshot_fn)(void *context,
    const char *provider, const char *channel, uint32_t version, void *output, size_t capacity,
    size_t *byte_count, uint64_t *instance, uint64_t *revision);
typedef int (FDKSS_CALL *fdkss_plugin_bind_snapshot_reader_fn)(void *state,
    fdkss_plugin_read_snapshot_fn read, void *context, char *error, size_t error_capacity);
/* Optional ABI 1 export FDKssPluginBindSnapshotObserver. Register on the owner
   thread during this export or while the plugin is loaded. A mod can hold 16
   subscriptions. Tokens belong to this plugin instance. Cancel returns OK for
   a valid token and writes 1 if removed, or 0 if already absent.

   Before update callbacks, observers receive the current value on their first
   sample and when the matching provider instance or revision changes. An
   absent value has zero instance/revision/size and null bytes. A present empty
   value has a nonzero instance and revision. Bytes and the sample are borrowed
   only during the callback. A failing callback removes its subscription.
   Cancellation inside a callback is allowed. Subscriptions made during
   snapshot delivery begin next tick. Functions expire before native stop. */
typedef struct fdkss_snapshot_sample {
    const void *bytes;
    size_t size;
    uint64_t instance, revision;
    int initial;
} fdkss_snapshot_sample;
typedef int (FDKSS_CALL *fdkss_plugin_snapshot_fn)(void *user, uint64_t token,
    const fdkss_snapshot_sample *current, char *error, size_t error_capacity);
typedef fdkss_status (FDKSS_CALL *fdkss_plugin_observe_snapshot_fn)(void *context,
    const char *provider, const char *channel, uint32_t version, fdkss_plugin_snapshot_fn callback,
    void *user, uint64_t *token);
typedef fdkss_status (FDKSS_CALL *fdkss_plugin_cancel_snapshot_fn)(void *context,
    uint64_t token, int *removed);
typedef int (FDKSS_CALL *fdkss_plugin_bind_snapshot_observer_fn)(void *state,
    fdkss_plugin_observe_snapshot_fn observe, fdkss_plugin_cancel_snapshot_fn cancel,
    void *context, char *error, size_t error_capacity);
#ifdef __cplusplus
}
#endif
#endif
