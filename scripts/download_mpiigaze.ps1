$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$url = 'https://datasets.d2.mpi-inf.mpg.de/MPIIGaze/MPIIGaze.tar.gz'
$archive = 'data/raw/MPIIGaze.tar.gz'
$partial = "$archive.part"
New-Item -ItemType Directory -Force data/raw | Out-Null
if (Test-Path -LiteralPath $archive) {
    Write-Output "Archive already exists: $archive (run extraction/audit to validate it)"
    exit 0
}
& curl.exe --fail --location --retry 3 --connect-timeout 30 --continue-at - --output $partial $url
if ($LASTEXITCODE -ne 0) { throw 'Download failed; partial file retained for resume.' }
if ((Get-Item -LiteralPath $partial).Length -ne 2102164307) {
    throw 'Unexpected archive size. Check source version before proceeding.'
}
Move-Item -LiteralPath $partial -Destination $archive
Write-Output "Downloaded $archive. Next: python scripts/extract_mpiigaze.py"
