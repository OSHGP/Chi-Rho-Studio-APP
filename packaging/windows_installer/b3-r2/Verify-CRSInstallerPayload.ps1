[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [string]$Root,
    [Parameter(Mandatory=$true)]
    [ValidatePattern('^[0-9a-fA-F]{64}$')]
    [string]$ExpectedManifestSha256,
    [switch]$AllowInstallerFiles
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Root = (Get-Item -LiteralPath $Root).FullName.TrimEnd('\')
$manifestPath = Join-Path $Root 'package-manifest.json'
if ((Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash -ne $ExpectedManifestSha256) {
    throw 'Package manifest SHA-256 mismatch.'
}
$manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ($manifest.source_commit -ne '7f05f405342ced8666d27457614ae40ba764f951') {
    throw 'Unexpected application source identity.'
}

$expected = @{}
foreach ($property in $manifest.files_sha256.PSObject.Properties) {
    $name = $property.Name.Replace('\','/')
    if ($expected.ContainsKey($name) -or $name -match '(^/|:|(^|/)\.\.?(/|$))') {
        throw "Invalid or duplicate manifest member: $name"
    }
    $expected[$name] = [string]$property.Value
}
if ($expected.Count -eq 0 -or -not $expected.ContainsKey('ChiRhoStudio.exe')) {
    throw 'Manifest missing expected application files.'
}

$actual = @{}
foreach ($file in Get-ChildItem -LiteralPath $Root -Recurse -File -Force) {
    if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "Unexpected reparse-point file: $($file.FullName)"
    }
    $relative = $file.FullName.Substring($Root.Length + 1).Replace('\','/')
    if ($relative -eq 'package-manifest.json') { continue }
    if ($AllowInstallerFiles -and $relative -in @('installer-icons/CRS-ServicePlan.ico','installer-icons/CRS-Package.ico','installer-icons/CRS-Package-Purple.ico','installer-icons/CRS-Package-Teal.ico')) {
        $iconHashes = @{ 'installer-icons/CRS-ServicePlan.ico' = 'd40dd0e880adb2add8ddf2c7265ce431199b9c3dea08f33685b4c129e27b3955'; 'installer-icons/CRS-Package.ico' = '0e57000b35e33e78eb24aaa602144146a1180078a80d0fbd1dbde3cf76608542'; 'installer-icons/CRS-Package-Purple.ico' = 'd02ec832ab4b6089395df204c2ead757267e4a0c5827105cb3e88b3e5601b4ca'; 'installer-icons/CRS-Package-Teal.ico' = '8d0cb38e619ea88fc277d1b1afee58d9bb80de0bd7430a03a5fb5cb1b76e691c' }
        if ((Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash -ne $iconHashes[$relative]) { throw 'Association icon mismatch' }; continue
    }
    if ($AllowInstallerFiles -and $relative -match '^unins[0-9]{3}\.(exe|dat|msg)$') { continue }
    if (-not $expected.ContainsKey($relative)) { throw "Unexpected file: $relative" }
    if ($actual.ContainsKey($relative)) { throw "Duplicate file: $relative" }
    $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
    if ($hash -ne $expected[$relative]) { throw "SHA-256 mismatch: $relative" }
    $actual[$relative] = $true
}
foreach ($name in $expected.Keys) {
    if (-not $actual.ContainsKey($name)) { throw "Missing payload file: $name" }
}
if ($AllowInstallerFiles) {
    foreach ($icon in @('CRS-ServicePlan.ico','CRS-Package.ico','CRS-Package-Purple.ico','CRS-Package-Teal.ico')) {
        if (-not (Test-Path -LiteralPath (Join-Path $Root ('installer-icons/' + $icon)) -PathType Leaf)) { throw "Missing association icon: $icon" }
    }
}
Write-Host "PASS: $($actual.Count) manifest-listed files plus the independently pinned manifest."
