# ZIP extraction does not preserve the sandbox runtime directory's LPAC ACL.
# Grant only read/execute to restricted application packages on this directory.
$ErrorActionPreference = 'Stop'
& icacls.exe $PSScriptRoot /grant '*S-1-15-2-2:(OI)(CI)(RX)' /T
if ($LASTEXITCODE -ne 0) { throw 'Could not set the CEF runtime sandbox ACL.' }
Write-Host 'Windows CEF runtime directory prepared for sandboxed children.'
