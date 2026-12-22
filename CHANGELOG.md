# Public changelog

[Contents](help/README.md)

## 0.16.0-b.3

Third public beta, focused on Windows application identification and installation.

- Embed Windows company, product, file version and copyright information in
  the application executable.
- Identify the application as a prerelease in its Windows version resource.
- Verify the embedded application metadata during the Windows build.
- Include matching version and copyright information in the installer.
- Reopen Quick Setup after interactive upgrades and repairs, allowing the
  operator to confirm or select a workspace without discarding existing data.
- Document the default Windows installation location in the README and Quick Start.

### Distribution

The Windows installer is recommended for regular church use. The standalone
Windows ZIP is available as a limited-use trial for evaluation without installation.
Both contain the same free application, with no expiration or feature restrictions.
The Windows binaries remain unsigned.

See the [Beta 3 release](https://github.com/OSHGP/Chi-Rho-Studio-APP/releases/tag/v0.16.0-b.3)
for downloads and checksums. Windows corresponding source and Linux source
remain available. Linux standalone portable and installer packages remain deferred.

## 0.16.0-b.2

Second public beta, incorporating early operator feedback.

### Improvements

- Open `.chirho` Service Plans directly from the operating system.
- Enforce one CRS operator instance per user session.
- Bring the existing operator window forward when opening a Service Plan on Windows.
- Preserve unsaved queue protection when opening another Service Plan.
- Improve Bible book autocomplete, chapter selection and verse-range handling.
- Improve presentation audio startup reliability.
- Improve long-title display in content libraries and the Service Queue.
- Improve queue thumbnail captions.
- Shorten generated managed media paths while preserving full display titles.
- Expand the shared software license collection and acknowledgments.
- Correct the Licenses & Notices menu label.
- Support native `.chirho-hymnal`, `.chirho-html` and `.chirho-bcc` packages.
- Preserve compatibility with legacy ZIP packages.
- Prefer CRS package extensions in import dialogs, with ZIP available separately.
- Improve long Hymnal titles and suggested export filenames.
- Improve localized file dialog labels.
- Introduce the Windows installer with installation, update, repair and removal.
- Provide color-coded Windows package icons and Service Plan file association.

### Distribution

Beta 2 provides Windows portable, Windows installer, Windows corresponding
source and Linux source downloads. Linux standalone portable and installer
packages remain deferred.

See the [Beta 2 release](https://github.com/OSHGP/Chi-Rho-Studio-APP/releases/tag/v0.16.0-b.2) for downloads and checksums.

## 0.16.0-b.1

Initial public beta for early operator feedback.

- Prepare services with Bible passages, hymns, Text, images, video, and local
  HTML. Organize the Service Queue with Dividers and operator Notes.
- Import Scripture reference lists or CSV files, mark an Opening Passage,
  and export Bible references. **View Example** provides in-app guidance
  for failed Hymn and Hymnal ZIP imports.
- Save and open portable Service Plans. Open a received plan in Guest mode
  for temporary use or as a Local service.
- Run a Presentation display and use the local Output URL in an OBS Browser
  Source. Choose optional languages and check for application updates from
  Help.

This Windows build was tested in a virtual machine. Physical GPU/APU
coverage and specialized native HTTPS failure cases are deferred. The
post-publication check for live update discovery remains open.

The release archives received an archive-content screen and a targeted
metadata review. The square emblem retains its existing OSHGP attribution
and descriptive metadata. The CEF helper DLL contains the OSHGP Windows
build-path prefix `C:\Users\OSHGP`. The screen used string patterns and
archive inspection. Some nested members could not be read and archive
links were left untraversed. Pattern matches are leads. They do not
validate debug record or credential candidates. Coverage excludes
unsupported encoded resources, full DIB or compressed PNG metadata
decoding, embedded EXE icon resource parsing, visual artwork and rights
assessment, and machine-code decompilation.

See the [release assets and checksums](https://github.com/OSHGP/Chi-Rho-Studio-APP/releases/tag/v0.16.0-b.1) or
[Quick Start](help/QUICK_START.md).
