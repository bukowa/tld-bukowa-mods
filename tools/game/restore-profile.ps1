# Started by start-game.ps1: waits for the game to close, then puts the profile and settings back.
# The copy is deleted only after every file has been checked.
param([int]$ProcessId, [string]$Copy, [string]$Data)
$ErrorActionPreference = 'Stop'
# Get-FileHash is missing when Windows PowerShell is started from PowerShell 7.
function Get-Hash([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return '' }
    $sha = [Security.Cryptography.SHA256]::Create()
    try { [BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($Path))) } finally { $sha.Dispose() }
}
$log = "$(Split-Path $Copy)\profile-restore.log"
try {
    Wait-Process -Id $ProcessId -ErrorAction SilentlyContinue
    foreach ($file in Get-ChildItem -LiteralPath $Copy -File -Recurse) {
        $live = $Data + $file.FullName.Substring($Copy.Length)
        $good = Get-Hash $file.FullName
        for ($try = 1; (Get-Hash $live) -ne $good; $try++) {
            if ($try -gt 20) { throw "Could not restore $live" }
            try {
                Copy-Item -LiteralPath $file.FullName -Destination $live -Force
                # Newer than the copy Steam Cloud has just received.
                (Get-Item -LiteralPath $live).LastWriteTime = Get-Date
                Add-Content $log "$(Get-Date -Format s) restored $($file.Name)"
            } catch { Start-Sleep -Milliseconds 500 }
        }
    }
    Remove-Item -LiteralPath $Copy -Recurse
    Add-Content $log "$(Get-Date -Format s) done"
} catch {
    Add-Content $log "$(Get-Date -Format s) FAILED: $($_.Exception.Message)"
}
