# Chi Rho Studio

Chi Rho Studio is a church presentation application for Scripture,
hymns, Media, Service Plans, in-room presentations, and OBS Browser Source
output.

## Download Chi Rho Studio

**Windows:** Public Beta 3 (0.16.0-b.3)  
**Linux:** Public Beta 2 (0.16.0-b.2)

### [Download Windows Installer (64-bit)](https://github.com/OSHGP/Chi-Rho-Studio-APP/releases/download/v0.16.0-b.3/Chi-Rho-Studio-0.16.0-b.3-Windows-x64-Setup.exe)

Recommended for regular church use.

#### Default Windows installation location

The installer places Chi Rho Studio in the current user's Local AppData folder.
To open it, copy this path into the File Explorer address bar and press Enter.

```text
%LOCALAPPDATA%\Programs\Chi-Rho-Studio
```

Your workspace may be in the adjacent `workspace` folder or another location
you chose in Quick Setup.

### [Download Windows Trial (64-bit, limited use)](https://github.com/OSHGP/Chi-Rho-Studio-APP/releases/download/v0.16.0-b.3/Chi-Rho-Studio-0.16.0-b.3-Windows-x64-Trial.zip)

The standalone trial is intended for short-term evaluation without installation.
It contains the same free application, with no expiration or feature restrictions.
Windows folder protection and reduced performance may affect standalone use.

See [Quick Start](help/QUICK_START.md) for download verification,
installation and first launch.

### Required Windows runtime

Microsoft Visual C++ v14 x64 Redistributable, version 14.44.35211.0
or newer, must be installed.

- [Download Microsoft Visual C++ Redistributable (x64)](https://aka.ms/vc14/vc_redist.x64.exe)
- [Microsoft Redistributable information](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/)

### [Download Linux Source (64-bit)](https://github.com/OSHGP/Chi-Rho-Studio-APP/releases/tag/v0.16.0-b.2)

Beta 3 is a Windows-specific release. Linux users should continue using the
Beta 2 source release until Beta 4 becomes available.

## Run from source

Use [Source setup](docs/SOURCE_SETUP.md) for Linux and Windows x64
prerequisites, the matching CEF runtime, and the source launchers
[`run.sh`](run.sh) and [`run.bat`](run.bat).
See [Development and testing](docs/DEVELOPMENT.md) for build and test commands.

## Documentation

- [Quick Start](help/QUICK_START.md) for Windows setup and a first rehearsal.
- [Contents](help/README.md) for the offline help topics.
- [Public changelog](CHANGELOG.md) for this beta's features and limits.
- [About Chi Rho Studio](ABOUT.md) for project and content information.
- [Online Wiki](https://github.com/OSHGP/Chi-Rho-Studio-APP/wiki) for
  screenshots and worked examples.

## Windows Public Beta 3

Version **0.16.0-b.3**, channel **beta**.

See the [Beta 3 release](https://github.com/OSHGP/Chi-Rho-Studio-APP/releases/tag/v0.16.0-b.3) for:

- Windows x64 installer (recommended).
- Windows x64 standalone trial (limited use).
- Windows corresponding source.

The published `SHA256SUMS.txt` contains the checksums for the release downloads.

Linux standalone portable and installer packages remain deferred.

Application source commit `7f05f405342ced8666d27457614ae40ba764f951`.
CEF runtime source commit `6fb0e738f5084e202f84d84979ee45aafa7348a7`.

## Licenses, notices and source

Original APP source is covered by the [MPL 2.0](LICENSE) as described in
[LICENSE-SCOPE.md](LICENSE-SCOPE.md). The
[permissions for church materials](examples/MATERIALS-PERMISSIONS.md) cover
the materials identified there. Keep applicable attribution with any content
you share.

The original public documentation text in `README.md`, `ABOUT.md`,
`CHANGELOG.md` and `help/` is licensed under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
Credit OSHGP, link to the license and indicate any changes when reusing
the documentation. Artwork, branding (including the Chi Rho Studio name
and logo), translations and separately licensed materials fall outside
this documentation license. Their existing terms apply.

In the extracted Windows folder, open `THIRD_PARTY_NOTICES.md` and
`SOURCE_AND_REPLACEMENT.md` for bundled terms, corresponding source and
compatible library replacement. These files can be read offline. CRS also
provides **Help > Licenses & Notices**. The matching source ZIP has its own
`README.md` and `SOURCE-MANIFEST.json`.

## Feedback

Use the [APP repository](https://github.com/OSHGP/Chi-Rho-Studio-APP) to
report beta issues. Include the application version, Windows version and
steps to reproduce. Review logs and screenshots for personal or church
information before sharing.
