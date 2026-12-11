# Getting Started

[Contents](README.md)

## Verify the Windows download

Download the portable ZIP from the official release page linked in the
[project README](../README.md). The README lists the expected SHA-256. In
PowerShell, change to the folder containing the ZIP and run:

    Get-FileHash -Algorithm SHA256 -LiteralPath ".\CRS-portable-windows64-5d922fe22785820f13cb318ae202f9aae03333c8.zip"

Compare all 64 hexadecimal digits with the published value. If they differ,
download a fresh copy from the release page before using it.

## Extract and launch

1. Extract the complete ZIP with **Extract All** or another ZIP extractor.
   Keep `_internal` and `cef_custom_html_runtime` beside `ChiRhoStudio.exe`.
2. Install the [Microsoft Visual C++ v14 x64 Redistributable](https://aka.ms/vc14/vc_redist.x64.exe)
   if needed. Use version `14.44.35211.0` or newer. Once installed, this
   prerequisite is available offline.
3. Run `ChiRhoStudio.exe` from the extracted folder. This beta is an
   unsigned portable build. If Windows displays a warning, check the
   download location and hash and follow your site's software policy.
4. In **Chi Rho Studio Quick Setup**, choose **Use this workspace** to
   accept the offered location, **Create a new workspace** to set up a
   separate folder, or **Open an existing workspace** to reuse your data.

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
