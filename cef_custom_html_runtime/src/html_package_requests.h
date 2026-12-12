#pragma once

#include <cctype>
#include <filesystem>
#include <optional>
#include <string>
#include <string_view>

#ifdef _WIN32
#include <windows.h>
#endif

namespace crs_html_package {

inline std::optional<std::filesystem::path> FilePath(
    std::string_view url) {
  if (!url.starts_with("file:///")) {
    return std::nullopt;
  }
  const auto end = url.find_first_of("?#", 7);
  const auto encoded = url.substr(7, end == url.npos ? end : end - 7);
  std::string decoded;
  decoded.reserve(encoded.size());
  for (std::size_t i = 0; i < encoded.size(); ++i) {
    unsigned char ch = static_cast<unsigned char>(encoded[i]);
    if (ch == '%') {
      if (i + 2 >= encoded.size()) {
        return std::nullopt;
      }
      auto hex = [](unsigned char digit) -> int {
        if (digit >= '0' && digit <= '9') return digit - '0';
        if (digit >= 'a' && digit <= 'f') return digit - 'a' + 10;
        if (digit >= 'A' && digit <= 'F') return digit - 'A' + 10;
        return -1;
      };
      const int high = hex(static_cast<unsigned char>(encoded[i + 1]));
      const int low = hex(static_cast<unsigned char>(encoded[i + 2]));
      if (high < 0 || low < 0) {
        return std::nullopt;
      }
      ch = static_cast<unsigned char>((high << 4) | low);
      i += 2;
    }
    if (ch == 0 || ch == '\\') {
      return std::nullopt;
    }
    decoded.push_back(static_cast<char>(ch));
  }
#ifdef _WIN32
  // Local Windows file URLs use /C:/... . Require a drive-qualified path;
  // keep remote/UNC URLs, backslashes, NULs and alternate streams excluded.
  if (decoded.size() < 4 || decoded[0] != '/' ||
      !((decoded[1] >= 'A' && decoded[1] <= 'Z') ||
        (decoded[1] >= 'a' && decoded[1] <= 'z')) ||
      decoded[2] != ':' || decoded[3] != '/' ||
      decoded.find(':', 3) != std::string::npos) {
    return std::nullopt;
  }
  decoded.erase(0, 1);
  const int count = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS,
                                       decoded.c_str(), -1, nullptr, 0);
  if (!count) return std::nullopt;
  std::wstring wide(static_cast<std::size_t>(count), L'\0');
  if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, decoded.c_str(), -1,
                           wide.data(), count)) return std::nullopt;
  wide.resize(static_cast<std::size_t>(count - 1));
  const std::filesystem::path path(wide);
#else
  const std::filesystem::path path(decoded);
#endif
  if (!path.is_absolute()) {
    return std::nullopt;
  }
  std::error_code error;
  auto canonical = std::filesystem::canonical(path, error);
  if (error) {
    return std::nullopt;
  }
  return canonical;
}

inline std::optional<std::filesystem::path> PackageRoot(
    std::string_view url) {
  auto root = FilePath(url);
  if (!root || !std::filesystem::is_directory(*root)) {
    return std::nullopt;
  }
  return root;
}

inline bool Contains(const std::filesystem::path& root,
                     const std::filesystem::path& target) {
  auto owner = root.begin();
  auto file = target.begin();
  while (owner != root.end() && file != target.end()) {
    if (*owner != *file) {
      return false;
    }
    ++owner;
    ++file;
  }
  return owner == root.end();
}

inline bool RequestAllowed(std::string_view url,
                           const std::filesystem::path& root) {
  if (root.empty()) {
    return url == "about:blank";
  }
  if (url == "about:blank" || url == "about:srcdoc" ||
      url.starts_with("data:") || url.starts_with("blob:")) {
    return true;
  }
  const auto requested = FilePath(url);
  return requested && Contains(root, *requested);
}

}  // namespace crs_html_package
