#pragma once

#include <algorithm>
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
#include <vector>
#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/file.h>
#include <unistd.h>
#endif

namespace mod_data {
namespace fs = std::filesystem;
constexpr std::size_t maximum_bytes = 65536;
constexpr std::size_t maximum_entries = 4096;
#if defined(_WIN32) || (defined(__linux__) && defined(RENAME_NOREPLACE))
constexpr std::size_t publication_slots = 1;
#else
// A hard link needs a second entry until the staging name is removed.
constexpr std::size_t publication_slots = 2;
#endif

inline bool valid_name(std::string_view name) {
    if (name.empty() || name.size() > 96 || name.front()=='.' || name.front()==' ' ||
        name.back()=='.' || name.back()==' ') return false;
    for (char c : name) {
        if (!(c>='a' && c<='z') && !(c>='A' && c<='Z') && !(c>='0' && c<='9') &&
            c!=' ' && c!='_' && c!='-' && c!='.') return false;
    }
    std::string stem(name.substr(0,name.find('.')));
    while (!stem.empty() && stem.back()==' ') stem.pop_back();
    for (auto &c : stem) if (c>='a' && c<='z') c=static_cast<char>(c-'a'+'A');
    return stem!="CON" && stem!="NUL" && stem!="AUX" && stem!="PRN" &&
        !(stem.size()==4 && (stem.starts_with("COM") || stem.starts_with("LPT")) &&
          stem.back()>='0' && stem.back()<='9');
}

inline void check_directory(const fs::path &directory) {
    if (!fs::is_directory(fs::symlink_status(directory)))
        throw std::runtime_error("expected a regular mod data directory");
#if defined(_WIN32)
    const auto attributes=GetFileAttributesW(directory.c_str());
    if (attributes==INVALID_FILE_ATTRIBUTES || (attributes & FILE_ATTRIBUTE_REPARSE_POINT))
        throw std::runtime_error("mod data directory is unavailable or redirected");
#endif
}

inline bool regular_data_file(const fs::path &path, fs::file_status status) {
    if (!fs::is_regular_file(status)) return false;
#if defined(_WIN32)
    const auto attributes=GetFileAttributesW(path.c_str());
    return attributes!=INVALID_FILE_ATTRIBUTES && !(attributes & FILE_ATTRIBUTE_REPARSE_POINT);
#else
    (void)path;
    return true;
#endif
}

// One traversal may see both names of several successive publications.
// Only discount a staging name that has actually disappeared. Bound the
// work even if another process continually adds and removes temporary files.
class ListingBudget {
    std::size_t inspected = 0;
    std::vector<std::string> pending;
public:
    void observe(const std::string &name) {
        if (++inspected > 2 * maximum_entries)
            throw std::runtime_error("mod data listing unstable or exceeds 4096 entries");
        constexpr std::string_view prefix = ".pending-";
        if (name.starts_with(prefix) && name.size() <= 48 &&
            name.find_first_not_of("0123456789-", prefix.size()) == std::string::npos)
            pending.push_back(name);
        if (inspected - pending.size() > maximum_entries)
            throw std::runtime_error("mod data directory exceeds 4096 entries");
    }
    void verify(const fs::path &directory) const {
        if (inspected <= maximum_entries) return;
        auto excess = inspected - maximum_entries;
        for (const auto &name : pending) {
            if (fs::symlink_status(directory / name).type() == fs::file_type::not_found && --excess == 0)
                return;
        }
        throw std::runtime_error("mod data directory exceeds 4096 entries");
    }
};

inline std::vector<std::string> filenames(const fs::path &directory) {
    if (!fs::exists(fs::symlink_status(directory))) return {};
    check_directory(directory);
    ListingBudget budget;
    std::vector<std::string> names;
    for (const auto &entry : fs::directory_iterator(directory)) {
        const auto utf8 = entry.path().filename().u8string();
        std::string name(utf8.begin(), utf8.end());
        budget.observe(name);
        if (valid_name(name) && regular_data_file(entry.path(), entry.symlink_status()))
            names.push_back(std::move(name));
    }
    budget.verify(directory);
    std::sort(names.begin(), names.end());
    return names;
}

// A count and a create are one decision, even across runtime instances.
// Never wait on the owner thread. OS ownership ends on process exit.
class PublicationGuard {
#if defined(_WIN32)
    HANDLE mutex = nullptr;

    static std::wstring lock_name(const fs::path &directory) {
        // Derive the same name through aliases without denying directory
        // access to readers or requiring delete permission on the directory.
        const auto dir = CreateFileW(directory.c_str(), FILE_READ_ATTRIBUTES,
            FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING,
            FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
        if (dir == INVALID_HANDLE_VALUE)
            throw std::system_error(static_cast<int>(GetLastError()), std::system_category(), "open mod data directory");
        FILE_ID_INFO id{};
        const bool identified = GetFileInformationByHandleEx(dir, FileIdInfo, &id, sizeof(id)) != FALSE;
        const auto error = GetLastError();
        CloseHandle(dir);
        if (!identified)
            throw std::system_error(static_cast<int>(error), std::system_category(), "identify mod data directory");
        auto name = L"Global\\FDKss.Data." + std::to_wstring(id.VolumeSerialNumber) + L".";
        for (const auto byte : id.FileId.Identifier) {
            name += L"0123456789abcdef"[byte >> 4];
            name += L"0123456789abcdef"[byte & 15];
        }
        return name;
    }
#else
    int handle = -1;
#endif
public:
    explicit PublicationGuard(const fs::path &directory) {
#if defined(_WIN32)
        const auto name = lock_name(directory);
        mutex = CreateMutexW(nullptr, FALSE, name.c_str());
        if (!mutex)
            throw std::system_error(static_cast<int>(GetLastError()), std::system_category(), "open mod data lock");
        const auto result = WaitForSingleObject(mutex, 0);
        if (result != WAIT_OBJECT_0 && result != WAIT_ABANDONED) {
            const auto error = GetLastError();
            CloseHandle(mutex);
            mutex = nullptr;
            if (result != WAIT_TIMEOUT)
                throw std::system_error(static_cast<int>(error), std::system_category(), "lock mod data directory");
        }
#else
        handle = open(directory.c_str(), O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        if (handle == -1) throw std::system_error(errno, std::generic_category(), "open mod data directory");
        if (flock(handle, LOCK_EX | LOCK_NB) == -1) {
            const int error = errno;
            close(handle);
            handle = -1;
            if (error != EWOULDBLOCK && error != EAGAIN)
                throw std::system_error(error, std::generic_category(), "lock mod data directory");
        }
#endif
    }
    PublicationGuard(const PublicationGuard &) = delete;
    PublicationGuard &operator=(const PublicationGuard &) = delete;
    explicit operator bool() const {
#if defined(_WIN32)
        return mutex != nullptr;
#else
        return handle != -1;
#endif
    }
    ~PublicationGuard() {
#if defined(_WIN32)
        if (mutex) {
            ReleaseMutex(mutex);
            CloseHandle(mutex);
        }
#else
        if (handle != -1) close(handle);
#endif
    }
};

inline bool create(const fs::path &directory, const fs::path &filename, std::string_view payload) {
    fs::create_directory(directory);
    check_directory(directory);
    const auto destination = directory / filename;
    if (fs::exists(fs::symlink_status(destination))) return false;
    const PublicationGuard guard(directory);
    // Another writer may have finished publishing but still hold the lock.
    // A known duplicate remains a conflict even at capacity or under contention.
    if (fs::exists(fs::symlink_status(destination))) return false;
    if (!guard) throw std::runtime_error("mod data directory is busy");
    std::size_t entries = 0;
    for (auto it = fs::directory_iterator(directory); it != fs::directory_iterator(); ++it) {
        if (++entries + publication_slots > maximum_entries) {
            if constexpr (publication_slots == 2)
                throw std::runtime_error("mod data publication needs two free entries (4096 entry limit)");
            throw std::runtime_error("mod data directory is full (4096 entries)");
        }
    }

    // One exclusive, filtered file reserves the final slot. Rename that
    // entry in place so interruption cannot strand an extra directory.
    const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
    fs::path temporary;
    std::FILE *file = nullptr;
    for (unsigned attempt = 0; attempt < 64 && !file; ++attempt) {
        temporary = directory / (".pending-" + std::to_string(stamp) + "-" + std::to_string(attempt));
#if defined(_WIN32)
        const int error = _wfopen_s(&file, temporary.c_str(), L"wbx");
#else
        file = std::fopen(temporary.c_str(), "wbx");
        const int error = errno;
#endif
        if (!file && error != EEXIST)
            throw std::system_error(error, std::generic_category(), "stage mod data");
    }
    if (!file) throw std::runtime_error("could not reserve a temporary mod data file");
    struct Cleanup {
        const fs::path &path;
        bool pending = true;
        ~Cleanup() {
            std::error_code ignored;
            if (pending) fs::remove(path, ignored);
        }
    } cleanup{temporary};
    const bool written = payload.empty() || std::fwrite(payload.data(), 1, payload.size(), file) == payload.size();
    if (std::fclose(file) != 0 || !written)
        throw std::runtime_error("could not write complete mod data file");

#if defined(_WIN32)
    if (MoveFileW(temporary.c_str(), destination.c_str())) {
        cleanup.pending = false;
        return true;
    }
    const auto error = GetLastError();
    if (error == ERROR_ALREADY_EXISTS || error == ERROR_FILE_EXISTS) return false;
    throw std::system_error(static_cast<int>(error), std::system_category(), "publish mod data");
#elif defined(__linux__) && defined(RENAME_NOREPLACE)
    if (renameat2(AT_FDCWD, temporary.c_str(), AT_FDCWD, destination.c_str(), RENAME_NOREPLACE) == 0) {
        cleanup.pending = false;
        return true;
    }
    const int error = errno;
    if (error == EEXIST) return false;
    throw std::system_error(error, std::generic_category(), "publish mod data");
#else
    std::error_code error;
    fs::create_hard_link(temporary, destination, error);
    if (error == std::errc::file_exists) return false;
    if (error) throw std::system_error(error, "publish mod data");
    return true;
#endif
}

inline std::optional<std::size_t> read(const fs::path &directory, const fs::path &filename, char *buffer) {
    if (!fs::exists(fs::symlink_status(directory))) return std::nullopt;
    check_directory(directory);
    const auto path=directory/filename;
    const auto status=fs::symlink_status(path);
    if (!fs::exists(status)) return std::nullopt;
    if (!regular_data_file(path,status)) throw std::runtime_error("expected a regular mod data file");
#if defined(_WIN32)
    // A rename can expose the final name while its handle still holds
    // DELETE access. Share that access so the complete file is readable.
    const auto file = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        nullptr, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
    if (file == INVALID_HANDLE_VALUE)
        throw std::system_error(static_cast<int>(GetLastError()), std::system_category(), "open mod data file");
    BY_HANDLE_FILE_INFORMATION info{};
    DWORD length = 0;
    const bool complete = GetFileInformationByHandle(file, &info) &&
        !(info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)) &&
        info.nFileSizeHigh == 0 && info.nFileSizeLow <= maximum_bytes &&
        ReadFile(file, buffer, static_cast<DWORD>(maximum_bytes + 1), &length, nullptr) &&
        length == info.nFileSizeLow;
    CloseHandle(file);
    if (!complete) throw std::runtime_error("mod data file is unreadable or exceeds 64 KiB");
    return length;
#else
    std::ifstream stream(path,std::ios::binary);
    stream.read(buffer,maximum_bytes+1);
    if (!stream.eof() || stream.bad() || stream.gcount()>static_cast<std::streamsize>(maximum_bytes))
        throw std::runtime_error("mod data file is unreadable or exceeds 64 KiB");
    return static_cast<std::size_t>(stream.gcount());
#endif
}
}
