#include "fdkss/api.h"
#include <chrono>
#include <charconv>
#include <cmath>
#include <cstdio>
#include <iostream>
#include <string>
#include <string_view>

static void FDKSS_CALL logger(void *, const char *mod, const char *message) {
    std::cout << '[' << mod << "] " << message << '\n';
}
static int FDKSS_CALL echo(void *, const char *input, char *output, size_t capacity) {
    const int count = std::snprintf(output, capacity, "%s", input);
    return count < 0 || static_cast<size_t>(count) >= capacity ? 1 : 0;
}
int main(int argc, char **argv) {
    const bool batch = argc == 3 && std::string_view(argv[1]) == "--batch";
    const bool interactive = argc == 2 && std::string_view(argv[1]) != "--batch";
    if (!batch && !interactive) {
        std::cerr << "Usage: fdkss_host [--batch] <Mods directory>\n";
        return 2;
    }
    const char *mods = argv[batch ? 2 : 1];
    fdkss_runtime *runtime = nullptr;
    if (fdkss_create(mods, logger, nullptr, &runtime) != FDKSS_OK) {
        std::cerr << "Could not create runtime; check Mods directory.\n"; return 1;
    }
    auto check = [&](fdkss_status status) {
        if (status != FDKSS_OK) std::cerr << "Status " << status << ": " << fdkss_last_error(runtime) << '\n';
        return status == FDKSS_OK;
    };
    if (!check(fdkss_register_native(runtime, "host.echo", echo, nullptr)) ||
        !check(fdkss_start(runtime))) { fdkss_destroy(runtime); return 1; }
    if (interactive)
        std::cout << "Commands: tick [seconds], reload <mod>, unload <mod>, emit <event> <payload>, exec <mod> <Lua>, quit\n";
    auto last = std::chrono::steady_clock::now();
    std::size_t line_number = 0;
    bool batch_failed = false;
    std::string line;
    while (std::getline(std::cin, line) && line != "quit") {
        ++line_number;
        bool accepted = true;
        if (line.find('\0') != std::string::npos) {
            std::cerr << (batch ? "Batch command contains NUL\n" : "Interactive command contains NUL\n");
            accepted = false;
        } else if (line == "tick") {
            if (batch) {
                std::cerr << "Batch tick requires explicit seconds\n";
                accepted = false;
            } else {
                const auto now = std::chrono::steady_clock::now();
                accepted = check(fdkss_tick(runtime, std::chrono::duration<double>(now - last).count()));
                last = now;
            }
        } else if (line.starts_with("tick ")) {
            double seconds = 0;
            const auto end = line.data() + line.size();
            const auto parsed = std::from_chars(line.data() + 5, end, seconds);
            if (parsed.ec != std::errc{} || parsed.ptr != end || !std::isfinite(seconds) || seconds < 0 || seconds > 60) {
                std::cerr << "Explicit tick requires finite seconds in 0..60\n";
                accepted = false;
            } else {
                accepted = check(fdkss_tick(runtime, seconds));
                if (interactive) last = std::chrono::steady_clock::now();
            }
        } else if (line.starts_with("reload ")) {
            accepted = check(fdkss_reload(runtime, line.c_str() + 7));
        } else if (line == "unload" || line.starts_with("unload ")) {
            const auto status = line == "unload" ? FDKSS_INVALID_ARGUMENT : fdkss_unload(runtime, line.c_str() + 7);
            if (status == FDKSS_INVALID_ARGUMENT) {
                std::cerr << "Usage: unload <mod>\n";
                accepted = false;
            } else {
                accepted = check(status);
            }
        } else if (line.starts_with("exec ")) {
            const auto split = line.find(' ', 5);
            if (split != std::string::npos) {
                char result[16384]{};
                accepted = check(fdkss_execute(runtime, line.substr(5, split - 5).c_str(),
                                               line.c_str() + split + 1, result, sizeof(result)));
                if (accepted) std::cout << result << '\n';
            } else {
                std::cerr << "Usage: exec <mod> <Lua>\n";
                accepted = false;
            }
        } else if (line.starts_with("emit ")) {
            const auto split = line.find(' ', 5);
            if (split != std::string::npos)
                accepted = check(fdkss_emit(runtime, line.substr(5, split - 5).c_str(), line.c_str() + split + 1));
            else {
                std::cerr << "Usage: emit <event> <payload>\n";
                accepted = false;
            }
        } else {
            std::cerr << "Unknown command\n";
            accepted = false;
        }
        if (batch && !accepted) {
            std::cerr << "Batch stopped at line " << line_number << '\n';
            batch_failed = true;
            break;
        }
    }
    if (batch && std::cin.bad()) {
        std::cerr << "Batch command input failed\n";
        batch_failed = true;
    }
    const bool destroyed = fdkss_destroy(runtime) == FDKSS_OK;
    return destroyed && !batch_failed ? 0 : 1;
}
