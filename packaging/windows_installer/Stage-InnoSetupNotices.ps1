[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Destination,
    [string]$Compiler = 'C:\Program Files\Inno Setup 7\ISCC.exe'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Compiler = (Get-Item -LiteralPath $Compiler -ErrorAction Stop).FullName
$version = (& $Compiler --version | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $version -ne '7.1.1') {
    throw "Expected Inno Setup compiler 7.1.1; detected '$version'."
}

$license = Join-Path (Split-Path -Parent $Compiler) 'LICENSE.TXT'
$notice = Join-Path $PSScriptRoot 'INSTALLER_NOTICES.md'
$inputs = [ordered]@{
    'Inno-Setup-LICENSE.TXT' = $license
    'INSTALLER_NOTICES.md' = $notice
}
foreach ($name in $inputs.Keys) {
    if (-not (Test-Path -LiteralPath $inputs[$name] -PathType Leaf)) {
        throw "Missing required notice source: $($inputs[$name])"
    }
}

$Destination = [IO.Path]::GetFullPath($Destination)
if (Test-Path -LiteralPath $Destination) {
    throw "Use a fresh notices/evidence destination: $Destination"
}
[void][IO.Directory]::CreateDirectory($Destination)

$hashes = [ordered]@{}
foreach ($name in $inputs.Keys) {
    $original = $inputs[$name]
    $copy = Join-Path $Destination $name
    $digest = (Get-FileHash -LiteralPath $original -Algorithm SHA256).Hash
    Copy-Item -LiteralPath $original -Destination $copy
    if ((Get-FileHash -LiteralPath $copy -Algorithm SHA256).Hash -ne $digest) {
        throw "Notice copy differs from its original: $name"
    }
    $hashes[$name] = $digest.ToLowerInvariant()
}

$record = [ordered]@{
    tool = 'Inno Setup'
    compiler_version = $version
    compiler_sha256 = (Get-FileHash -LiteralPath $Compiler -Algorithm SHA256).Hash.ToLowerInvariant()
    notice_sha256 = $hashes
}
$record | ConvertTo-Json -Depth 4 |
    Set-Content -LiteralPath (Join-Path $Destination 'inno-setup-evidence.json') -Encoding UTF8
Write-Host "Verified Inno Setup 7.1.1 notice copies and recorded hashes: $Destination"
