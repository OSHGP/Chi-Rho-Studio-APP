# Chi Rho Studio Beta 2 Windows installer source

Installer revision: B2-R4

Application version: 0.16.0-b.2

Application source commit: 2d1abd325b37b489b2bcfcd218668cf204ead45b

Required compiler: Inno Setup 7.1.1

The accepted Inno Setup script, verification scripts, and icon artwork are
preserved byte-for-byte. The build driver has been adapted for public
archive names and caller-selected paths; this adaptation has not itself
been compiled on Windows.

## Local installer build

Download the following files from the public Beta 2 release:

https://github.com/OSHGP/Chi-Rho-Studio-APP/releases/tag/v0.16.0-b.2

- Chi-Rho-Studio-0.16.0-b.2-Windows-x64.zip
- Chi-Rho-Studio-0.16.0-b.2-Windows-Source.zip
- SHA256SUMS.txt

Keep them together in a single directory.

From this source directory, run in Windows PowerShell:

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Build-CRSInstaller.ps1 -Artifacts 'C:\Downloads\CRS-Beta2' -Work 'C:\CRS-build\beta2-r4'

Choose a new work directory outside the input directory. Supply -Compiler
if Inno Setup is installed elsewhere.

The driver verifies the archive hashes, installer sources, artwork and
portable payload manifest before compilation. Local rebuilds remain test
candidates, and are not guaranteed byte-identical to the official installer.

## Official accepted installer

The original B2-R4 installer passed new installation, update, repair and
removal acceptance testing.

Filename: Chi-Rho-Studio-0.16.0-b.2-Windows-x64-Setup.exe

SHA-256: 58084a139f4f0926a12b13b045d90ea135ea9e86aecf1880d821f81db414f8ff
