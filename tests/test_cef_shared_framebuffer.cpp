// Standalone producer exercised by test_cef_portable_runtime.py, without CEF.
#include <algorithm>
#include <iostream>
#include <string>
#include <vector>

#include "../cef_custom_html_runtime/src/shared_framebuffer.h"
#include "../cef_custom_html_runtime/src/html_package_requests.h"

int main() {
  std::string path;
  if (!std::getline(std::cin, path)) return 1;
  crs_frame::SharedFrameBuffer frame;
  if (frame.Open(path, -1, 2) || frame.Open(path, 0, 2)) return 2;
  if (!frame.Open(path, 4, 2) || frame.sequence() != 0) return 3;
  std::vector<uint8_t> pixels(32, 0x7b);
  frame.Write(pixels.data(), 4, 2);
  if (frame.sequence() != 2) return 4;
  std::cout << "ready" << std::endl;
  std::string command;
  if (!std::getline(std::cin, command) || command != "next") return 5;
  frame.Write(pixels.data(), 3, 2);  // Wrong geometry must not publish a frame.
  if (frame.sequence() != 2) return 6;
  std::fill(pixels.begin(), pixels.end(), 0xa5);
  frame.Write(pixels.data(), 4, 2);
  if (frame.sequence() != 4) return 7;
  std::cout << "updated" << std::endl;
  if (!std::getline(std::cin, command) || command != "close") return 8;
  frame.Close();
  if (frame.sequence() != 0) return 9;
  std::string root_url, child_url, sibling_url;
  if (!std::getline(std::cin, root_url) || !std::getline(std::cin, child_url) ||
      !std::getline(std::cin, sibling_url)) return 10;
  auto root = crs_html_package::PackageRoot(root_url);
  if (!root || !crs_html_package::RequestAllowed(child_url, *root) ||
      crs_html_package::RequestAllowed(sibling_url, *root) ||
      crs_html_package::RequestAllowed("https://example.invalid/code.js", *root) ||
      crs_html_package::FilePath("file:///bad%00path") ||
      crs_html_package::FilePath("file:///bad%5cpath") ||
      crs_html_package::FilePath("file:///bad%ZZpath")) return 11;
  return 0;
}
