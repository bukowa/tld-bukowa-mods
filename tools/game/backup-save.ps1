# Backs up The Long Dark saves. Only copies, never changes the saves.
$ErrorActionPreference = 'Stop'
$source = Join-Path $env:LOCALAPPDATA 'Hinterland'
$root = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'TLD-backup'
$target = Join-Path $root (Get-Date -Format 'yyyy-MM-dd_HH-mm-ss')

if (Get-Process tld -ErrorAction SilentlyContinue) {
    Write-Host 'The game is running. Close it and run the backup again.' -ForegroundColor Yellow
    exit 1
}
New-Item -ItemType Directory -Path $target | Out-Null
Copy-Item (Join-Path $source '*') $target -Recurse

function Get-Sha([string]$path) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { [BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($path))) } finally { $sha.Dispose() }
}
$before = Get-ChildItem $source -Recurse -File
$bad = @($before | Where-Object {
    $copy = Join-Path $target $_.FullName.Substring($source.Length + 1)
    -not (Test-Path $copy) -or (Get-Sha $copy) -ne (Get-Sha $_.FullName)
})
if ($bad.Count) { Write-Host "ERROR: $($bad.Count) files were not copied correctly" -ForegroundColor Red; exit 1 }
Write-Host "OK: $($before.Count) files in $target" -ForegroundColor Green
