# Chi Rho Studio CEF runtime

Chi Rho Studio uses CEF for Preview, Presentation, scene thumbnails,
Appearance preview and imported Custom HTML. The helper source and its CEF
license are in this directory. The runtime is pinned to
`151.3.17+gf059e67+chromium-151.0.7922.138`.

Use [Source setup](../docs/SOURCE_SETUP.md) to install the verified, prebuilt
Windows sidecar from the published beta ZIP.

## Build on Linux

Use an x86-64 Linux system with Bash, Python 3.12 or newer as `python3`,
curl, tar with bzip2 support, GNU coreutils, CMake 3.21 or newer, Ninja,
a C/C++ toolchain with C++20 support, and X11 development headers and
libraries (for example, `libX11-devel` on Fedora or `libx11-dev` on Debian).
From this directory run:

```bash
./setup_cef151.sh
./build_linux.sh
```

The setup command checks the downloaded SDK archive against the official CEF
SHA-1 and a pinned SHA-256 before extraction. You can also point the build at an existing,
verified copy of the exact pinned Linux64 standard SDK:

```bash
./build_linux.sh "/path/to/the/pinned/CEF SDK"
```

The build stages the sandboxed helper, libraries, resources, licenses and
SHA-256 manifest in `stage/`. Move any existing `stage/` aside before a
rebuild. Leave the CEF sandbox file with the permissions created by the build.
When running CRS as an ordinary user, the renderer must use the
user-namespace and seccomp sandbox. With CRS rendering a Preview scene,
run `python3 sandbox_status.py stage/crs_cef_osr_helper` and check the renderer
for `Seccomp=2` and the absence of a sandbox-disabling flag.

## Build on Windows

See [Build the Windows helper](../docs/DEVELOPMENT.md#build-the-windows-helper).
The official CEF bootstrap EXE loads the adjacent project-built helper DLL with
CEF's native sandbox context. The stage directory needs read/execute access
for restricted application packages. Keep `LICENSE.txt`, all sidecars,
resources and locales with the runtime.
