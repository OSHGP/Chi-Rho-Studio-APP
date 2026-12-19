[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Artifacts,
    [Parameter(Mandatory=$true)][string]$Work,
    [string]$Compiler = (Join-Path $env:ProgramFiles 'Inno Setup 7\ISCC.exe')
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$commit = '2d1abd325b37b489b2bcfcd218668cf204ead45b'
$manifestPin = '604a68506baee009646102d5d2dba869fc38c74ee8d68c681747eaa8c901a5e1'
$scriptPins = [ordered]@{
    'Chi-Rho-Studio.iss' = '8c9c749fa873325b2c6084b46aaf35cd508bd3805c0fa537ec799b0d021493ed'
    'Verify-CRSInstallerPayload.ps1' = '71c2e0d870114ba97feec10b8d777e26e7bbdc037f53aa7e4f5eb06f284e7c09'
    'Test-CRSInstallerVM.ps1' = '117857b1a1c66c67ce4e40fc248a2101877b40290010bb600faca0b211220554'
}
$iconPins = [ordered]@{
    'CRS-Package-Purple.svg' = '2c4c990cf653def32de49dc3dbdece25db1efe1443e8d9d3d11067e42f233422'
    'CRS-Package-Purple.ico' = 'd02ec832ab4b6089395df204c2ead757267e4a0c5827105cb3e88b3e5601b4ca'
    'CRS-Package-Teal.svg' = 'fcdf9747b97da8df227b3239a83428bd6440ce6144a61d51efe0bd5999e5b197'
    'CRS-Package-Teal.ico' = '8d0cb38e619ea88fc277d1b1afee58d9bb80de0bd7430a03a5fb5cb1b76e691c'
    'CRS-ServicePlan.ico' = 'd40dd0e880adb2add8ddf2c7265ce431199b9c3dea08f33685b4c129e27b3955'
    'CRS-Package.svg' = 'fef0dafa383fb03c5113bf8361fbdc2ce3785ae853d6407da0c82d0414709592'
    'CRS-ServicePlan.svg' = 'd3a467248f92cda5a9f5a46821ebe60ada7ec590d0f19dd19c3c314391956a7b'
    'CRS-Package.ico' = '0e57000b35e33e78eb24aaa602144146a1180078a80d0fbd1dbde3cf76608542'
    'CRS-Installer.ico' = 'd93254030f9333f8b0326a40239c0f9d592c0e05b18668373f6b66b00c8bbc3a'
    'unbox.svg' = '288baf6ff19fb0146045f359416bb65929f96336fcd84c39bfa5b2919e80f26a'
}
function Assert-CRSBuildInputs([string]$Directory) {
    foreach ($pins in @($scriptPins, $iconPins)) {
        foreach ($inputName in $pins.Keys) {
            $fullPath = Join-Path $Directory $inputName
            if ((Get-FileHash -LiteralPath $fullPath -Algorithm SHA256).Hash -ne $pins[$inputName]) {
                throw "Installer input changed: $inputName. Use a fresh extraction of the B2-R4 kit."
            }
        }
    }
}
$expected = [ordered]@{
    "Chi-Rho-Studio-0.16.0-b.2-Windows-x64.zip" = '7945d8110f572701d393551a0f4f44617545e1ec36eae4b77717f68fff003e51'
    "Chi-Rho-Studio-0.16.0-b.2-Windows-Source.zip" = 'e46d3e62a040d034b63ecbf1c098fe5136e66a6986df5a8285ad97e950ec0f33'
    'SHA256SUMS.txt' = (Get-FileHash -LiteralPath (Join-Path $Artifacts 'SHA256SUMS.txt') -Algorithm SHA256).Hash
}
function Assert-Originals {
    foreach ($name in $expected.Keys) {
        $path = Join-Path $Artifacts $name
        if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $expected[$name]) {
            throw "Accepted artifact SHA-256 mismatch: $name"
        }
        Write-Host "PASS: $name"
    }
}

$Artifacts = (Get-Item -LiteralPath $Artifacts).FullName.TrimEnd('\')
$Work = [IO.Path]::GetFullPath($Work).TrimEnd('\')
if ($Work.Equals($Artifacts, [StringComparison]::OrdinalIgnoreCase) -or
    $Work.StartsWith($Artifacts + '\', [StringComparison]::OrdinalIgnoreCase) -or
    $Artifacts.StartsWith($Work + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Use a separate work directory outside the original artifact directory.'
}
if (Test-Path -LiteralPath $Work) { throw "Work directory exists; supply a new -Work path: $Work" }
$Compiler = (Get-Item -LiteralPath $Compiler).FullName
$compilerVersion = (& $Compiler --version | Out-String).Trim()
if ($LASTEXITCODE -ne 0) { throw 'Could not determine Inno Setup compiler version.' }
Write-Host "Compiler: $compilerVersion"
if ($compilerVersion -notmatch '^7\.') { throw 'Use the Inno Setup 7 command-line compiler.' }
if ($compilerVersion -ne '7.1.1') { throw 'Inno Setup 7.1.1 is required.' }
Assert-CRSBuildInputs $PSScriptRoot
Write-Host 'PASS: verified installer scripts, the unbox SVG and the five-size setup icon.'
# The [Code] section is last in this kit. Inno scans section headers before
# parsing Pascal, including any indented line whose first token starts with "[".
$insideCode = $false
$lineNumber = 0
foreach ($scriptLine in (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Chi-Rho-Studio.iss') -Encoding UTF8)) {
    $lineNumber++
    $trimmed = $scriptLine.Trim()
    if ($insideCode -and $trimmed.StartsWith('[')) {
        throw "Unexpected section or bracket-leading Pascal line at Chi-Rho-Studio.iss line $lineNumber."
    }
    if ($trimmed -eq '[Code]') { $insideCode = $true }
}
if (-not $insideCode) { throw 'Inno Setup [Code] section missing.' }
Write-Host 'PASS: no bracket-leading Pascal lines in the final [Code] section.'
Assert-Originals

$zip = Join-Path $Artifacts "Chi-Rho-Studio-0.16.0-b.2-Windows-x64.zip"
New-Item -ItemType Directory -Path $Work | Out-Null
$payload = Join-Path $Work 'payload'
$evidence = Join-Path $Work 'evidence'
New-Item -ItemType Directory -Path $evidence | Out-Null
foreach ($name in @('Chi-Rho-Studio.iss','Verify-CRSInstallerPayload.ps1','Test-CRSInstallerVM.ps1','Build-CRSInstaller.ps1','CRS-Installer.ico','unbox.svg','CRS-ServicePlan.ico','CRS-ServicePlan.svg','CRS-Package.ico','CRS-Package.svg','CRS-Package-Purple.svg','CRS-Package-Purple.ico','CRS-Package-Teal.svg','CRS-Package-Teal.ico')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $Work
}
$license = Join-Path (Split-Path -Parent $Compiler) 'LICENSE.TXT'
if (Test-Path -LiteralPath $license -PathType Leaf) {
    Copy-Item -LiteralPath $license -Destination (Join-Path $evidence 'Inno-Setup-LICENSE.TXT')
} else {
    throw 'Inno Setup LICENSE.TXT not found.'
}

Assert-CRSBuildInputs $Work
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
# Keep the same artifact open read-only through the final hash check and extraction.
$readLock = [IO.File]::Open($zip, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
try {
    if ((Get-FileHash -InputStream $readLock -Algorithm SHA256).Hash -ne $expected["Chi-Rho-Studio-0.16.0-b.2-Windows-x64.zip"]) {
        throw 'Portable ZIP changed before extraction.'
    }
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, (Join-Path $Work 'extracted'))
    $extracted = Join-Path $Work 'extracted'
    if (Test-Path -LiteralPath (Join-Path $extracted 'package-manifest.json') -PathType Leaf) {
        Move-Item -LiteralPath $extracted -Destination $payload
    } else {
        $children = @(Get-ChildItem -LiteralPath $extracted -Force)
        if ($children.Count -ne 1 -or -not $children[0].PSIsContainer) { throw 'Unexpected archive root.' }
        Move-Item -LiteralPath $children[0].FullName -Destination $payload
    }
} finally {
    $readLock.Dispose()
}
$manifestHash = (Get-FileHash -LiteralPath (Join-Path $payload 'package-manifest.json') -Algorithm SHA256).Hash
& (Join-Path $Work 'Verify-CRSInstallerPayload.ps1') -Root $payload -ExpectedManifestSha256 $manifestPin
Write-Host "Original package manifest SHA-256: $manifestHash"

# Do not inherit IDE signing tools or sign the test-only candidate.
& $Compiler '--no-ide-signtools' '--no-signing' (Join-Path $Work 'Chi-Rho-Studio.iss')
if ($LASTEXITCODE -ne 0) { throw "ISCC compilation failed: $LASTEXITCODE" }

$installer = Join-Path $Work 'output\Chi-Rho-Studio-0.16.0-b.2-Windows-x64-Setup.exe'
$installerHash = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash
& (Join-Path $Work 'Verify-CRSInstallerPayload.ps1') -Root $payload -ExpectedManifestSha256 $manifestPin
Assert-Originals

Assert-CRSBuildInputs $Work
$record = [ordered]@{
    installer_revision = 4
    installer_kit = 'B2-R4'
    maintenance_schema = 7
    installer_icon_sha256 = $iconPins['CRS-Installer.ico']
    installer_icon_source_sha256 = $iconPins['unbox.svg']
    runtime_arguments = '/install /norestart'
    runtime_minimum = '14.44.35211.0'
    runtime_download_version = '14.52.37029.0'
    runtime_url = 'https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe'
    runtime_expected_sha256 = '9c02c9ed120f671b900e6b9471d890e3b2414117a7e53f4ae2e855466fa2b7c9'
    runtime_verification = 'Pinned SHA-256 and valid Microsoft Corporation Authenticode at install time'
    script_sha256 = $scriptPins
    status = 'TEST ONLY; native installer acceptance and independent review pending'
    app_version = '0.16.0-b.2'
    app_source_commit = $commit
    original_artifact_sha256 = $expected
    package_manifest_sha256 = $manifestHash.ToLowerInvariant()
    compiler_version = $compilerVersion
    compiler_sha256 = (Get-FileHash -LiteralPath $Compiler -Algorithm SHA256).Hash.ToLowerInvariant()
    installer_script_sha256 = (Get-FileHash -LiteralPath (Join-Path $Work 'Chi-Rho-Studio.iss') -Algorithm SHA256).Hash.ToLowerInvariant()
    installer_name = (Get-Item -LiteralPath $installer).Name
    installer_bytes = (Get-Item -LiteralPath $installer).Length
    installer_sha256 = $installerHash.ToLowerInvariant()
}
$record | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $evidence 'build-evidence.json') -Encoding UTF8
# Create the VM transfer bundle automatically, without altering either approved ZIP.
$transfer = Join-Path $Work 'CRS-0.16.0-b.2-B2-R4-VM-TEST-ONLY.zip'
$transferInputs = @(
    $installer
    (Join-Path $evidence 'build-evidence.json')
    (Join-Path $Work 'Verify-CRSInstallerPayload.ps1')
    (Join-Path $Work 'Test-CRSInstallerVM.ps1')
)
$bundle = [IO.Compression.ZipFile]::Open($transfer, [IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($inputFile in $transferInputs) {
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $bundle, $inputFile, [IO.Path]::GetFileName($inputFile), [IO.Compression.CompressionLevel]::NoCompression)
    }
} finally {
    $bundle.Dispose()
}
$bundle = [IO.Compression.ZipFile]::OpenRead($transfer)
try {
    if ($bundle.Entries.Count -ne $transferInputs.Count) { throw 'Unexpected VM bundle file count.' }
    foreach ($inputFile in $transferInputs) {
        $entry = $bundle.GetEntry([IO.Path]::GetFileName($inputFile))
        if ($null -eq $entry) { throw "Missing VM bundle file: $inputFile" }
        $entryStream = $entry.Open()
        try {
            $digest = (Get-FileHash -InputStream $entryStream -Algorithm SHA256).Hash
        } finally {
            $entryStream.Dispose()
        }
        if ($digest -ne (Get-FileHash -LiteralPath $inputFile -Algorithm SHA256).Hash) {
            throw "Changed VM bundle file: $inputFile"
        }
    }
} finally {
    $bundle.Dispose()
}
Write-Host "PASS: verified all four VM transfer entries."
Write-Host "TEST ONLY installer: $installer"
Write-Host "Installer SHA-256: $installerHash"
Write-Host "Manifest SHA-256:  $manifestHash"
Write-Host "VM transfer: $transfer"
Write-Host "VM ZIP SHA-256: $((Get-FileHash -LiteralPath $transfer -Algorithm SHA256).Hash)"
Write-Host 'Original artifacts unchanged. Do not publish this candidate.'
