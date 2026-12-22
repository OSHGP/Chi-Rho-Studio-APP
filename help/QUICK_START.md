# Quick Start

[Contents](README.md)

## Verify the Windows download

Download the Windows installer from the official release page linked in the
[project README](../README.md). Download the release's `SHA256SUMS.txt` as well.
In PowerShell, change to the folder containing the installer and run the
following command for Beta 3.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath ".\Chi-Rho-Studio-0.16.0-b.3-Windows-x64-Setup.exe"
```

Compare all 64 hexadecimal digits with the matching entry in `SHA256SUMS.txt`.
If they differ, obtain a fresh copy from the official release page before using it.
The same verification procedure applies to ZIP downloads.

## Install and launch

1. Run the downloaded Windows installer. The beta is unsigned. If Windows
   displays a warning, verify the download and follow your site's software
   policy. Keep your security protections enabled.
2. Follow Setup's instructions for the Microsoft Visual C++ v14 x64
   Redistributable (version 14.44.35211.0 or newer). If it is already installed,
   the installer can continue without downloading it again.
3. Launch Chi Rho Studio. In **Chi Rho Studio Quick Setup**, choose
   **Use this workspace** to accept the offered location,
   **Create a new workspace** to set up a separate folder, or
   **Open an existing workspace** to reuse your data.
4. After an interactive upgrade or repair, Quick Setup lets you confirm
   the existing workspace or select a different one. Changing the application
   version does not require creating a new workspace.

### Default Windows installation location

Copy the following path into the File Explorer address bar and press Enter.

```text
%LOCALAPPDATA%\Programs\Chi-Rho-Studio
```

The folder is created for the current Windows user. There is no need to show
hidden folders. A workspace can be stored beside the application or in another
location you choose during Quick Setup.

### Windows Trial (limited use)

The standalone trial is intended for short-term evaluation without installation.
It includes the same free application without expiration or feature restrictions.
Windows folder protection and reduced performance may affect standalone use.
The installer is recommended for regular church services.

To try the ZIP without installation, extract the
complete archive with **Extract All**. Keep `_internal` and
`cef_custom_html_runtime` beside `ChiRhoStudio.exe`. Install the
[Microsoft Visual C++ v14 x64 Redistributable](https://aka.ms/vc14/vc_redist.x64.exe)
if needed before launching. Use a location where the current user and the
application have permission to write, and keep Windows security protections enabled.

## Hardware observations

These preliminary observations come from Windows 11 virtual machines
without dedicated GPU passthrough.

- **4 vCPU / 16 GB RAM** -- CRS operated, but OBS performance was limited.
- **6 vCPU / 16 GB RAM** -- CRS and OBS were usable with all features,
  although performance remained somewhat slow.

Use these observations as practical guidance. Minimum and recommended
system requirements have yet to be established. Physical Windows hardware
performance and GPU compatibility remain unverified.

## Rehearse one item

Import an image in **Settings > Content Libraries > Media** using
**Import Media…**. Return to the main window, select the image in **Media**
and choose **Add Next**. Select its row in **Service Queue** and choose
**Show Selected** while the audience output is disconnected or safe to
change. Confirm the result in Preview.

Next: [Service Queue](SERVICE_QUEUE.md) and
[Output and OBS](OUTPUT_AND_OBS.md). If CRS cannot start, see
[Troubleshooting](TROUBLESHOOTING.md).

[Online Wiki](https://github.com/OSHGP/Chi-Rho-Studio-APP/wiki) for
installation screenshots and a first-service walkthrough.
