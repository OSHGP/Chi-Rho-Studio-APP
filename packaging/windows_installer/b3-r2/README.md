# Chi Rho Studio Beta 3 Windows installer source

Installer revision: B3-R2

Application version: 0.16.0-b.3

Application source commit: 7f05f405342ced8666d27457614ae40ba764f951

Required compiler: Inno Setup 7.1.1

The R2 Inno Setup script and icon artwork match the accepted installer build
inputs. The public build driver and verification scripts are adapted from the
Beta 2 kit to use the Beta 3 artifact names, payload identity and hashes.
The adapted public build workflow has not been exercised on Windows yet.

## Local installer build

Download these files from the public Beta 3 release:

https://github.com/OSHGP/Chi-Rho-Studio-APP/releases/tag/v0.16.0-b.3

- Chi-Rho-Studio-0.16.0-b.3-Windows-x64-Trial.zip
- Chi-Rho-Studio-0.16.0-b.3-Windows-x64-Source.zip
- SHA256SUMS.txt

Keep them together in a single directory.

From this source directory, run in Windows PowerShell:

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Build-CRSInstaller.ps1 -Artifacts 'C:\Downloads\CRS-Beta3' -Work 'C:\CRS-build\beta3-r2'

Choose a new work directory outside the input directory. Supply -Compiler
if Inno Setup is installed elsewhere.

The driver verifies the original archive hashes, installer source, artwork
and portable payload manifest before compilation. Local rebuilds remain test
candidates and are not guaranteed byte-identical to the official installer.

## Official installer candidate

The R2 installer adds Quick Setup after interactive upgrades, using the
existing repair mechanism. The application version and portable payload are
the same as Beta 3 R1. The R2 installer was compiled and its upgrade behavior
was tested successfully on Windows.

Filename: Chi-Rho-Studio-0.16.0-b.3-Windows-x64-Setup.exe

SHA-256: dd97154e59fe1de498ae3f23148c2c8947ded1fb1c9240a4241e21d16e1ad916

Package manifest SHA-256: e771e70206ac25bc02d42e7a91a309bc7605063a3dd68eb1e7194ac799a94d6c
