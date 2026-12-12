# Run Chi Rho Studio from source

Use a writable checkout and a regular user account. The source launchers use
64-bit x86-64 Python 3.12 or newer, including `venv` and `pip`, with available
wheels for [the dependencies](../requirements.txt). Python 3.12 is the documented
baseline. Keep the checkout in its own directory so each copy has its own
virtual environment. First setup needs access to a Python package index or a
configured local wheel source.

Both launchers check the CEF runtime before preparing `.venv`. They install
the Python dependencies when the environment is first prepared, the
requirements change, or the dependency check fails. They reuse a working
environment on later launches. The launchers pass arguments through to CRS and
return its exit code. Use a terminal to see startup errors.

## Windows x64

1. Install 64-bit Python with pip and the Python Launcher, or put Python on
   `PATH`. The system must have the Microsoft Visual C++ v14 x64
   Redistributable (14.44.35211.0 or newer) described in the
   [public README](../README.md#required-windows-runtime).
2. Download the [Windows portable beta ZIP](../README.md#download-chi-rho-studio)
   from the release, then run these commands in PowerShell from the source
   checkout. Replace the quoted ZIP path with the downloaded file. Use
   `python` in place of `py -3` if you installed Python without the launcher.

   ```powershell
   py -3 packaging/source_runtime.py install-windows-release 'C:\Downloads\CRS-portable-windows64-5d922fe22785820f13cb318ae202f9aae03333c8.zip'
   powershell -NoProfile -ExecutionPolicy Bypass -File .\cef_custom_html_runtime\stage-windows\prepare_windows_runtime.ps1
   .\run.bat
   ```

The installer checks the entire release ZIP against the published SHA-256. It
verifies the Windows sidecar's pinned manifest, helper source, and every
runtime file, then stages only the sidecar. If `stage-windows` already exists,
move it aside before reinstalling. The permission command grants restricted
application packages read/execute access only to the staged runtime and needs
no elevation when you own the directory. Keep all files in the staged runtime
together. The existing DLL policy omits `d3dcompiler_47.dll` and `dxil.dll` and
retains the pinned Dawn `dxcompiler.dll`.

The [release](https://github.com/OSHGP/Chi-Rho-Studio-APP/releases/tag/v0.16.0-b.1)
carries the published SHA-256 list and corresponding source. The downloaded
portable ZIP retains `THIRD_PARTY_NOTICES.md` and
[SOURCE_AND_REPLACEMENT.md](../packaging/release_licenses/SOURCE_AND_REPLACEMENT.md).
The CEF sidecar includes its upstream `LICENSE.txt`.

## Linux x86-64

Use a Linux graphical session with the Qt desktop libraries and the CEF
runtime libraries available. A current glibc-based distribution with an X11
or XWayland session, NSS, GTK, graphics and audio libraries is the baseline.
The Qt xcb backend needs `libxcb-cursor` and its usual X11 dependencies.
Linux also needs unprivileged user namespaces and seccomp for the CEF sandbox.
Use a regular desktop login.

The current beta release has no prebuilt Linux CRS helper. For this revision,
use the [pinned local Linux build](../cef_custom_html_runtime/README.md#build-on-linux)
once, then start CRS from the checkout:

```bash
./run.sh
```

An upstream CEF SDK or a Chromium installation alone cannot run CRS.
The Linux helper needs the adjacent libraries, locales and resources.
See [CEF build and sandbox checks](../cef_custom_html_runtime/README.md).

## Workspaces and diagnostics

- Leave the existing workspace, application settings and workspace-location
  file where they are. A fresh source launch opens the workspace chooser.
  Use **Create a new workspace** to select an empty folder or **Open an
  existing workspace** to select a CRS workspace. The desktop shortcut option
  belongs to the Windows portable EXE. Continue with the Bible and presentation
  steps in the [public Quick Start](../help/QUICK_START.md).
- If Python is missing, use the platform installation guidance above. On
  Linux, install the distribution's Python venv support if it is packaged
  separately. If a dependency import fails after installation, check the
  missing library named in the terminal output. To recreate a broken
  Python environment, close CRS and move only `.venv` aside.
- If CEF is missing or its inventory fails validation, restore the verified
  stage from the platform instructions. If loaded from a separate verified
  location, set `CRS_CEF_HELPER` to the full path to
  `crs_cef_osr_helper` (Linux) or `crs_cef_osr_helper.exe` (Windows).
- If CEF cannot start on Windows, check the VC++ prerequisite and repeat
  the permission command from the checkout. On Linux, check
  `ldd cef_custom_html_runtime/stage/crs_cef_osr_helper` for unresolved
  libraries and check the distro's user-namespace policy. The sandbox is
  required on both platforms.
