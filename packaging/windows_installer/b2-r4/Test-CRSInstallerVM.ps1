# Run inside the extracted B2-R4 VM bundle. Read-only, does not launch Setup.
[CmdletBinding()]
param([switch]$Installed)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$expectedManifest = '604a68506baee009646102d5d2dba869fc38c74ee8d68c681747eaa8c901a5e1'
$name = 'Chi-Rho-Studio-0.16.0-b.2-Windows-x64-Setup.exe'
$evidence = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'build-evidence.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($evidence.installer_name -cne $name -or $evidence.app_version -cne '0.16.0-b.2' -or
    $evidence.installer_kit -cne 'B2-R4' -or $evidence.runtime_arguments -cne '/install /norestart' -or
    $evidence.installer_icon_sha256 -ne 'd93254030f9333f8b0326a40239c0f9d592c0e05b18668373f6b66b00c8bbc3a' -or
    $evidence.installer_icon_source_sha256 -ne '288baf6ff19fb0146045f359416bb65929f96336fcd84c39bfa5b2919e80f26a' -or
    $evidence.maintenance_schema -ne 7 -or $evidence.installer_revision -ne 4 -or $evidence.package_manifest_sha256 -ne $expectedManifest -or
    $evidence.app_source_commit -ne '2d1abd325b37b489b2bcfcd218668cf204ead45b') {
    throw 'This evidence is not for the accepted beta payload and B2-R4 installer.'
}
$setupFile = Get-Item -LiteralPath (Join-Path $PSScriptRoot $name)
$setupHash = (Get-FileHash -LiteralPath $setupFile.FullName -Algorithm SHA256).Hash
if ($setupFile.Length -ne $evidence.installer_bytes -or $setupHash -ne $evidence.installer_sha256) {
    throw 'Installer size or digest differs from build evidence.'
}
Write-Host "PASS: installer matches the supplied build evidence."
Write-Host "Compare against the build machine SHA-256: $setupHash"
$verify = Join-Path $PSScriptRoot 'Verify-CRSInstallerPayload.ps1'
if ((Get-FileHash -LiteralPath $verify -Algorithm SHA256).Hash -ne
    '71c2e0d870114ba97feec10b8d777e26e7bbdc037f53aa7e4f5eb06f284e7c09') {
    throw 'Verifier differs from the original candidate.'
}
if ($Installed) {
    $root = Join-Path $env:LOCALAPPDATA 'Programs\Chi-Rho-Studio'
    & $verify -Root $root -ExpectedManifestSha256 $expectedManifest -AllowInstallerFiles
}
