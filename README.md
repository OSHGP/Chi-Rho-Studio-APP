# Chi Rho Studio

Chi Rho Studio is a portable church presentation application for Scripture,
hymns, Media, Service Plans, in-room presentations, and OBS Browser Source
output.

## Download Chi Rho Studio

### [Download for Windows (64-bit)](https://github.com/OSHGP/Chi-Rho-Studio-APP/releases/download/v0.16.0-b.1/CRS-portable-windows64-5d922fe22785820f13cb318ae202f9aae03333c8.zip)

**Version 0.16.0-b.1 -- Initial public beta -- 240 MB**

See [Quick Start](help/QUICK_START.md) for download verification,
installation and first launch.

### Required Windows runtime

Microsoft Visual C++ v14 x64 Redistributable, version 14.44.35211.0
or newer, must be installed.

- [Download Microsoft Visual C++ Redistributable (x64)](https://aka.ms/vc14/vc_redist.x64.exe)
- [Microsoft Redistributable information](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/)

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

## Initial public beta

Version **0.16.0-b.1**, channel **beta**. The Windows portable build was made
on December 10, 2026. The [release page](https://github.com/OSHGP/Chi-Rho-Studio-APP/releases)
is the location for the portable application and its corresponding source.
Keep these published SHA-256 values with the downloads.

Portable application, 240,110,635 bytes

    CRS-portable-windows64-5d922fe22785820f13cb318ae202f9aae03333c8.zip
    SHA-256 78b842690d4c3a9b9dc7784c7cba26b6530c66b565035dd80913bea26e45e6a6

Corresponding source, 189,018,208 bytes

    CRS-source-windows64-5d922fe22785820f13cb318ae202f9aae03333c8.zip
    SHA-256 13b9a1816d2b6ed09eadbea882b34869ea285b31a114bd1f17ba5f09de8d73ce

Application source commit `5d922fe22785820f13cb318ae202f9aae03333c8`.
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
