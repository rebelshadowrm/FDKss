#ifndef FDKSS_API_H
#define FDKSS_API_H
#include <stddef.h>
#include <stdint.h>
#if defined(_WIN32)
# if defined(FDKSS_BUILD)
#  define FDKSS_API __declspec(dllexport)
# else
#  define FDKSS_API __declspec(dllimport)
# endif
# define FDKSS_CALL __cdecl
#else
# define FDKSS_API __attribute__((visibility("default")))
# define FDKSS_CALL
#endif
#ifdef __cplusplus
extern "C" {
#endif
/* Compile-time release of these headers. Use the ABI numbers for negotiation. */
#define FDKSS_SDK_VERSION "0.8.0-rc.32"
#define FDKSS_ABI_VERSION 1u
typedef struct fdkss_runtime fdkss_runtime;
typedef enum fdkss_status {
    FDKSS_OK = 0, FDKSS_INVALID_ARGUMENT = 1, FDKSS_WRONG_THREAD = 2,
    FDKSS_REENTRANT = 3, FDKSS_ERROR = 4
} fdkss_status;
/* Strings are UTF-8, borrowed only for the duration of the callback. */
typedef void (FDKSS_CALL *fdkss_log_fn)(void *user, const char *mod, const char *message);
/* Return 0 on success. Write a NUL-terminated result/error into output.
   Native functions and log callbacks must not reenter the runtime. */
typedef int (FDKSS_CALL *fdkss_native_fn)(void *user, const char *input,
                                       char *output, size_t capacity);
/* Additive ABI 1 extension. Typed calls use fdk.invoke(name, ...).
   Strings may contain NUL bytes; string_size is authoritative. No coercion.
   Arguments and emitted values are borrowed during each callback only. */
typedef enum fdkss_value_type {
    FDKSS_NIL = 0, FDKSS_BOOLEAN = 1, FDKSS_INTEGER = 2,
    FDKSS_NUMBER = 3, FDKSS_STRING = 4
} fdkss_value_type;
typedef struct fdkss_value {
    fdkss_value_type type;
    int boolean;
    int64_t integer;
    double number;
    const char *string;
    size_t string_size;
} fdkss_value;
/* Emit results in order. Returns nonzero when invalid or over the limit.
   Maximum: 64 arguments/results and 1 MiB of result strings per call.
   Emit only synchronously from this callback; never retain the sink. */
typedef int (FDKSS_CALL *fdkss_result_fn)(void *sink, const fdkss_value *value);
typedef int (FDKSS_CALL *fdkss_typed_native_fn)(void *user,
    const fdkss_value *arguments, size_t count, fdkss_result_fn emit, void *sink,
    char *error, size_t error_capacity);
/* All operations, including destruction, run on the creating/game thread.
   Handles are single-threaded; do not call concurrently. No work in DllMain. */
FDKSS_API uint32_t FDKSS_CALL fdkss_abi_version(void);
FDKSS_API fdkss_status FDKSS_CALL fdkss_create(const char *mods_directory,
    fdkss_log_fn logger, void *user, fdkss_runtime **out);
FDKSS_API fdkss_status FDKSS_CALL fdkss_register_native(fdkss_runtime *,
    const char *name, fdkss_native_fn callback, void *user);
FDKSS_API fdkss_status FDKSS_CALL fdkss_register_typed_native(fdkss_runtime *,
    const char *name, fdkss_typed_native_fn callback, void *user);
/* Fixed scalar signatures are copied on registration. Each list may have 0..64
   entries. Supply NULL for an empty list. INTEGER and NUMBER are distinct.
   Arguments are checked before the call and results before publication.
   A NULL signature uses the existing variable-shape calling convention. */
typedef struct fdkss_signature {
    const fdkss_value_type *parameters;
    size_t parameter_count;
    const fdkss_value_type *returns;
    size_t return_count;
} fdkss_signature;
FDKSS_API fdkss_status FDKSS_CALL fdkss_register_typed_native_signature(fdkss_runtime *,
    const char *name, fdkss_typed_native_fn callback, void *user, const fdkss_signature *);
/* Resolve fdkss.requires before startup. Blocked mods are diagnosed through
   the logger. Other mods can start and the call can still return FDKSS_OK. */
FDKSS_API fdkss_status FDKSS_CALL fdkss_start(fdkss_runtime *);
FDKSS_API fdkss_status FDKSS_CALL fdkss_tick(fdkss_runtime *, double delta_seconds);
/* Custom events cannot use reserved names: start, update, stop. */
FDKSS_API fdkss_status FDKSS_CALL fdkss_emit(fdkss_runtime *, const char *event,
                                          const char *payload);
FDKSS_API fdkss_status FDKSS_CALL fdkss_emit_values(fdkss_runtime *, const char *event,
    const fdkss_value *arguments, size_t count);
/* Deliver to one loaded mod instance. A stale or zero identity returns
   INVALID_ARGUMENT. Lua and native handlers use the normal event lifecycle. */
FDKSS_API fdkss_status FDKSS_CALL fdkss_emit_mod_values(fdkss_runtime *, uint64_t identity,
    const char *event, const fdkss_value *arguments, size_t count);
/* Hook callbacks may return a replacement for one scalar argument. Nil leaves it
   unchanged. Types must match; numeric replacements must be finite and in bounds.
   Erroring/invalid callbacks are disabled while other subscribers continue. */
/* Number bounds always apply. Integer bounds apply when minimum < maximum;
   equal bounds leave integers unrestricted (existing raw-return hooks use 0,0). */
FDKSS_API fdkss_status FDKSS_CALL fdkss_filter_values(fdkss_runtime *, const char *event,
    fdkss_value *arguments, size_t count, size_t writable_index, double minimum, double maximum);
/* Reload or load the exact enabled folder name, including case. A rejected
   candidate leaves the previous instance running. An explicit attempt consumes
   that instance's pending self-reload request, including on failure.
   Required providers must be running. Success can change enumeration order. */
FDKSS_API fdkss_status FDKSS_CALL fdkss_reload(fdkss_runtime *, const char *mod_name);
/* Stop one mod without editing its enabled marker. Returns FDKSS_ERROR
   if a loaded client still requires this provider. Unload clients first. */
FDKSS_API fdkss_status FDKSS_CALL fdkss_unload(fdkss_runtime *, const char *mod_name);
FDKSS_API fdkss_status FDKSS_CALL fdkss_mod_count(fdkss_runtime *, size_t *out);
/* Copy one published byte string on the owner thread. Missing provider,
   channel or version returns OK with zero instance, revision and byte count.
   With a matching row, byte_count is its exact size. Insufficient capacity
   returns INVALID_ARGUMENT without copying a prefix. No NUL is appended. */
FDKSS_API fdkss_status FDKSS_CALL fdkss_read_mod_snapshot(fdkss_runtime *,
    const char *provider, const char *channel, uint32_t version, void *output, size_t capacity,
    size_t *byte_count, uint64_t *instance, uint64_t *revision);
FDKSS_API fdkss_status FDKSS_CALL fdkss_mod_name(fdkss_runtime *, size_t index, char *output, size_t capacity);
/* Additive ABI 1: opaque identities distinguish successful reloads of the same
   mod. Caller identity is available only inside a typed native callback and may
   be queried there despite runtime reentry restrictions. Zero means unavailable.
   Liveness queries run on the owner thread outside callbacks; failed reloads
   retain the previous identity. These functions never invoke mod code. */
FDKSS_API uint64_t FDKSS_CALL fdkss_native_caller(const fdkss_runtime *);
/* Borrowed calling mod name during its owner-thread typed native call.
   Returns null during candidate initialization and outside a committed mod. */
FDKSS_API const char *FDKSS_CALL fdkss_loaded_caller_name(const fdkss_runtime *);
FDKSS_API int FDKSS_CALL fdkss_mod_alive(const fdkss_runtime *, uint64_t identity);
/* Execute a UTF-8 text chunk in an existing mod's state at an owner-thread boundary.
   Returns tab-separated tostring results. Errors are available through last_error.
   Execution side effects persist even if result formatting/capacity fails. */
FDKSS_API fdkss_status FDKSS_CALL fdkss_execute(fdkss_runtime *, const char *mod_name,
    const char *source, char *output, size_t capacity);
/* Borrowed until the next API operation; query only on the creating thread. */
FDKSS_API const char *FDKSS_CALL fdkss_last_error(const fdkss_runtime *);
FDKSS_API fdkss_status FDKSS_CALL fdkss_destroy(fdkss_runtime *);
#ifdef __cplusplus
}
#endif
#endif
