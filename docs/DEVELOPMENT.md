# Development and testing

Start with [Source setup](SOURCE_SETUP.md) to select the dependencies and
runtime for your platform. The application version is stored in
[`version.json`](../version.json).

## Automated tests

From the repository root, activate the source environment with
`source .venv/bin/activate` on Linux or `call .venv\Scripts\activate.bat` in
Windows Command Prompt. Run:

```text
python -m unittest discover -s tests
python tests/smoke_test.py
```

Tests include Qt workflows. Use a graphical session for desktop checks.
For CommonJS tests, use Node.js. In Bash, run
`for test in tests/*.cjs; do node "$test" || exit; done`. In PowerShell, run
`Get-ChildItem tests -Filter *.cjs | ForEach-Object { node $_.FullName; if ($LASTEXITCODE -ne 0) { throw $_.Name } }`.
The CEF build has separate C++ and process-level checks. See the
[Linux runtime guide](../cef_custom_html_runtime/README.md#build-on-linux) or
the Windows instructions below.

## Build the Windows helper

Use Windows x64, Python 3.12, CMake, and the Visual Studio 2022 C++ x64 tools.
Pass `build_windows.py` a new work directory outside the checkout. The script
downloads and checks the pinned official SDK by default. For an existing
verified SDK, supply `--cef-root` with its extracted directory.

```powershell
py -3 cef_custom_html_runtime/build_windows.py --work-dir 'C:\Build\CRS CEF'
py -3 packaging/source_runtime.py stage-windows-build 'C:\Build\CRS CEF\runtime'
powershell -NoProfile -ExecutionPolicy Bypass -File .\cef_custom_html_runtime\stage-windows\prepare_windows_runtime.ps1
py -3 cef_custom_html_runtime/check_windows_runtime.py --runtime cef_custom_html_runtime/stage-windows --local-build --no-report
```

The build checks the framebuffer across processes. The runtime check verifies
two rendered documents with a Unicode workspace path, renderer token
restrictions, and clean shutdown. `--no-report` keeps the staged inventory
intact. The staging command applies the same Microsoft DLL exclusion and
Dawn DXC pin as portable packaging.

## Build a new Windows portable package

Use a clean checkout with Git and a dedicated x64 Python 3.12.10 environment.
The [manual portable workflow](../.github/workflows/windows-portable-exe.yml)
shows the pinned dependency installation and the steps to build, verify and
collect notices. Its output is a new build from the selected source commit.

For a local build, follow the same commands in PowerShell. Set
`$env:GITHUB_SHA = git rev-parse HEAD` before building the helper and the
portable output. Pass the helper's raw `runtime` directory to
`packaging/build_windows_exe.py --runtime` with a separate, new
`--work-dir` outside the checkout. The packager applies the payload policy,
runs the CEF check, and collects license, provenance and file-hash records.
Use `python packaging/build_windows_source_bundle.py` from the checkout to
stage the matching corresponding source. Both the helper and the package
builders have `--help` for their other arguments.

The [source and replacement guide](../packaging/release_licenses/SOURCE_AND_REPLACEMENT.md)
describes the source bundled with the portable release and the procedure for
replacing its libraries.

## Localization test data

English is the only complete application locale bundled with public
distributions. Optional language packs, including Russian, are distributed
separately through DLC. Compatibility supplements remain in the application.

The private development checkout retains a Russian catalog for Cyrillic
translation and layout testing. The public source excludes this catalog.
Tests that explicitly require Russian translations need a separately
supplied compatible Russian catalog in a disposable test checkout.

Keep the Russian test catalog out of public commits and release archives.
