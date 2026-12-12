#include <cassert>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <string>
#include <unistd.h>

#include "src/html_package_requests.h"

int main() {
  namespace fs = std::filesystem;
  char directory[] = "/tmp/crs-html-policy-XXXXXX";
  const char* created = mkdtemp(directory);
  assert(created != nullptr);

  const fs::path media(created);
  const fs::path package = media / "items" / "first";
  const fs::path sibling = media / "items" / "second";
  fs::create_directories(package / "pages");
  fs::create_directories(sibling);
  std::ofstream(package / "pages" / "index.html") << "entry";
  std::ofstream(package / "pages" / "theme script.js") << "local";
  std::ofstream(sibling / "secret.js") << "outside";
  fs::create_symlink(sibling / "secret.js", package / "linked.js");
  fs::create_directory_symlink(sibling, package / "linked-dir");

  const auto root = crs_html_package::PackageRoot(
      "file://" + package.string());
  assert(root && *root == package);
  assert(!crs_html_package::PackageRoot("https://example.org/"));
  assert(crs_html_package::RequestAllowed(
      "file://" + (package / "pages" / "index.html").string(), *root));
  assert(crs_html_package::RequestAllowed(
      "file://" + (package / "pages" / "theme%20script.js").string(),
      *root));
  assert(!crs_html_package::RequestAllowed(
      "file://" + (sibling / "secret.js").string(), *root));
  assert(!crs_html_package::RequestAllowed(
      "file://" + (package / "linked.js").string(), *root));
  assert(!crs_html_package::RequestAllowed(
      "file://" + (package / "linked-dir" / "secret.js").string(), *root));
  assert(!crs_html_package::RequestAllowed(
      "file://" + package.string() + "/%2e%2e/second/secret.js",
      *root));
  assert(!crs_html_package::RequestAllowed(
      "file://" + package.string() + "/%00secret.js", *root));
  assert(!crs_html_package::RequestAllowed(
      "file://" + (package / ".." / "second" / "secret.js").string(),
      *root));
  assert(!crs_html_package::RequestAllowed(
      "file://" + (package / "missing.js").string(), *root));
  assert(!crs_html_package::RequestAllowed(
      "file://example.org" + (package / "pages" / "index.html").string(),
      *root));
  assert(crs_html_package::RequestAllowed("data:image/png;base64,AA==", *root));
  assert(crs_html_package::RequestAllowed("blob:null/example", *root));
  assert(crs_html_package::RequestAllowed("about:blank", *root));
  assert(crs_html_package::RequestAllowed("about:srcdoc", *root));
  assert(!crs_html_package::RequestAllowed("https://cdn.example/js", *root));
  assert(!crs_html_package::RequestAllowed("wss://cdn.example/ws", *root));
  assert(crs_html_package::RequestAllowed("about:blank", {}));
  assert(!crs_html_package::RequestAllowed("https://cdn.example/js", {}));

  fs::remove_all(media);
}
