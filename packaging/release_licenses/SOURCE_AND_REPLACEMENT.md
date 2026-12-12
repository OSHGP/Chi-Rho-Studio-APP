# Windows source and library replacement

This document applies to the Chi Rho Studio portable Windows build identified
by its `package-manifest.json`. Original APP source is licensed under MPL 2.0.
The app includes `LICENSE` and `LICENSE-SCOPE.md`. Download the matching
`CRS-source-windows64-<commit>.zip` from the same release page as the binary. The
source archive must be distributed alongside the binary ZIP. Its
`SOURCE-MANIFEST.json` identifies the exact CRS commit and SHA-256 of every
source file archive. A temporary GitHub Actions artifact is not the public
source-delivery location.

## Source included in the matching source archive

| Component | Version | Source archive |
| --- | --- | --- |
| Chi Rho Studio application and build scripts | Same commit as binary | `ChiRhoStudio-app-<commit>.zip` |
| Qt Core, GUI, Network, Widgets and plugins | 6.12.0 | `qtbase-v6.12.0-*.tar.gz` |
| Qt Qml and Quick | 6.12.0 | `qtdeclarative-v6.12.0-*.tar.gz` |
| Qt image-format plugins | 6.12.0 | `qtimageformats-v6.12.0-*.tar.gz` |
| Qt Multimedia | 6.12.0 | `qtmultimedia-v6.12.0-*.tar.gz` |
| Qt Svg | 6.12.0 | `qtsvg-v6.12.0-*.tar.gz` |
| Qt WebSockets | 6.12.0 | `qtwebsockets-v6.12.0-*.tar.gz` |
| Qt release build/provisioning scripts | 6.12.0 | `qt5-build-scripts-v6.12.0-*.tar.gz` |
| PySide6 and shiboken6 bindings | 6.12.0 | `pyside-setup-v6.12.0-*.tar.gz` |
| FFmpeg shared libraries supplied with Qt Multimedia | 9.0.1 | `ffmpeg-9.0.1.tar.gz` |
| zlib used by the Qt FFmpeg build | 1.3.1 | `zlib-1.3.1.tar.gz` |

The FFmpeg and zlib files are the original release tarballs selected by the
bundled Qt 6.12.0 Windows provisioning scripts. The source archive also has
`FFMPEG_BUILD_CONFIG.txt`, recording the configuration embedded in the five
packaged FFmpeg DLLs and identifying the Qt build scripts. Each file is listed
with its SHA-256 in `SOURCE-MANIFEST.json`.

The installed license and copyright notices are in `THIRD_PARTY_NOTICES.md`
and `third_party_licenses/`. The included Qt and PySide6/shiboken6 shared
libraries and bindings use LGPLv3. The FFmpeg shared libraries use LGPL 2.1 or
later. Recipients may replace these libraries with compatible modified builds
and reverse engineer the application to debug their library modifications, as
provided by the applicable LGPL terms.

## Replacing Qt and PySide libraries

The portable folder has `ChiRhoStudio.exe` at its root and native libraries in
`_internal/`. Use the source archives above, a Windows x64 MSVC toolchain
compatible with the bundled Python 3.12 runtime, and the Qt for Python Windows
build instructions in `pyside-setup`. Build Qt as shared libraries with the
same major version, then build the PySide6/shiboken6 bindings against that Qt
build and Python 3.12. Compatible Qt modules can be substituted under
`_internal/PySide6/`: `Qt6*.dll`, PySide6 `Qt*.pyd`, `pyside6.abi3.dll`, and the
corresponding `plugins/` DLLs. Replace `shiboken6` bindings in their matching
`_internal/` location when rebuilding the bindings. Keep all mutually dependent
DLLs and plugins from one compatible build together. Qt and PySide APIs and
binary interfaces must match; a mismatched set may fail to start.

Close Chi Rho Studio, make a copy of the portable folder, substitute the
compatible libraries in the copy, and launch `ChiRhoStudio.exe` from that copy.
There is no signature or integrity check that prevents modified Qt libraries
from loading. `package-manifest.json` records the original release hashes and
will no longer match a modified copy; it is not a startup lock. You may also
rebuild the full portable application using the included
`packaging/build_windows_exe.py` and CEF helper build scripts, supplying the
rebuilt compatible Qt/PySide libraries in its Windows build environment.

## Replacing FFmpeg

The Qt FFmpeg media backend uses these dynamically loaded files in
`_internal/PySide6/`: `avcodec-63.dll`, `avformat-63.dll`, `avutil-61.dll`,
`swresample-7.dll`, and `swscale-10.dll`. Build FFmpeg 9.0.1 as shared DLLs with
matching major ABI names and replace all five in a copy of the portable folder.
The packaged DLLs embed this configure line (the build's local paths may be
changed when rebuilding); it is also in the matching source archive:

```
--prefix=/c/FFmpeg-n9.0.1/build/msvc/installed --disable-programs --disable-doc --disable-debug --enable-network --disable-lzma --enable-pic --disable-vulkan --disable-v4l2-m2m --disable-decoder=truemotion1 --disable-avdevice --disable-avfilter --enable-zlib --extra-cflags='-IC:/zlib-1.3.1/build/amd64' --extra-ldflags='-LIBPATH:C:/zlib-1.3.1/build/amd64' --toolchain=msvc --enable-shared --disable-static
```

Qt's Windows FFmpeg build guidance explains the MSVC/MSYS2 prerequisites. The
same five library names and compatible ABI are required by the packaged Qt
Multimedia plugin. Test video and audio in a copied application folder after
replacing them.

## Other source information

Python 3.12.10: <https://github.com/python/cpython/tree/v3.12.10>.
The retained Python OpenSSL DLL pair identifies as 3.0.16:
<https://github.com/openssl/openssl/tree/openssl-3.0.16>.
Qt uses the Windows Schannel TLS plugin and retains its certificate-only
backend. The Qt OpenSSL plugin is excluded. The binary provenance report
records whether the separate MySQL OpenSSL pair was removed or never collected.
CEF 151.3.17 with Chromium 151.0.7922.138: CEF source for the pinned
distribution is at <https://github.com/chromiumembedded/cef/tree/f059e67> and Chromium source at
<https://chromium.googlesource.com/chromium/src/+/refs/tags/151.0.7922.138>.
The bundled Chromium third-party credits are extracted from the same pinned
CEF resource pack into `third_party_licenses/Chromium/credits.html`.

The included `dxcompiler.dll` is the custom Dawn build in the official CEF
distribution. Dawn pins the DirectX Shader Compiler source at
<https://github.com/microsoft/DirectXShaderCompiler/tree/02e491eb019766b866bcf09c427365713353841b>.
The matching license and third-party notices are in
`third_party_licenses/DirectXShaderCompiler/`. The portable package excludes
the Windows SDK copies of `d3dcompiler_47.dll` and `dxil.dll`.
