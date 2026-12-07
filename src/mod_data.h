#pragma once

#include <algorithm>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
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
#endif

namespace mod_data {
namespace fs = std::filesystem;
constexpr std::size_t maximum_bytes = 65536;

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

inline std::vector<std::string> filenames(const fs::path &directory) {
    std::vector<std::string> names;
    if (!fs::exists(fs::symlink_status(directory))) return names;
    check_directory(directory);
    std::size_t inspected=0;
    for (const auto &entry : fs::directory_iterator(directory)) {
        if (++inspected>4096) throw std::runtime_error("mod data directory exceeds 4096 entries");
        const auto utf8=entry.path().filename().u8string();
        std::string name(utf8.begin(),utf8.end());
        if (valid_name(name) && regular_data_file(entry.path(),entry.symlink_status()))
            names.push_back(std::move(name));
    }
    std::sort(names.begin(),names.end());
    return names;
}

inline bool create(const fs::path &directory, const fs::path &filename, std::string_view payload) {
    fs::create_directory(directory);
    check_directory(directory);
    const auto destination=directory/filename;
    const auto stamp=std::chrono::steady_clock::now().time_since_epoch().count();
    fs::path temporary;
    for (unsigned attempt=0; attempt<64; ++attempt) {
        temporary=directory/(".pending-"+std::to_string(stamp)+"-"+std::to_string(attempt));
        if (fs::create_directory(temporary)) break;
        if (attempt==63) throw std::runtime_error("could not reserve a temporary mod data file");
    }
    struct Cleanup {
        fs::path directory, file;
        ~Cleanup() {
            std::error_code ignored;
            fs::remove(file,ignored);
            fs::remove(directory,ignored);
        }
    } cleanup{temporary,temporary/"contents"};
    std::ofstream stream;
    stream.exceptions(std::ios::badbit | std::ios::failbit);
    stream.open(cleanup.file,std::ios::binary);
    stream.write(payload.data(),static_cast<std::streamsize>(payload.size()));
    stream.close();
    // Publish the closed file only if no writer has created this name.
#if defined(_WIN32)
    if (MoveFileW(cleanup.file.c_str(),destination.c_str())) return true;
    const auto error=GetLastError();
    if (error==ERROR_ALREADY_EXISTS || error==ERROR_FILE_EXISTS) return false;
    throw std::system_error(static_cast<int>(error),std::system_category(),"publish mod data");
#else
    std::error_code error;
    fs::create_hard_link(cleanup.file,destination,error);
    if (error==std::errc::file_exists) return false;
    if (error) throw std::system_error(error,"publish mod data");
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
    std::ifstream stream(path,std::ios::binary);
    stream.read(buffer,maximum_bytes+1);
    if (!stream.eof() || stream.bad() || stream.gcount()>static_cast<std::streamsize>(maximum_bytes))
        throw std::runtime_error("mod data file is unreadable or exceeds 64 KiB");
    return static_cast<std::size_t>(stream.gcount());
}
}
