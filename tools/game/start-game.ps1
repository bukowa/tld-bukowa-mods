# Starts The Long Dark in a window, directly in the test save, without the movie and menu.
# -savefile makes the game write an empty profile over the player's (see docs/RE-NOTES.md), so the profile
# and settings are copied first and a hidden helper (restore-profile.ps1) puts them back when the game closes.
# Only the test save is allowed: feats earned in a session started this way are not kept.
$ErrorActionPreference = 'Stop'
# Get-FileHash is missing when Windows PowerShell is started from PowerShell 7.
function Get-Hash([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return '' }
    $sha = [Security.Cryptography.SHA256]::Create()
    try { [BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($Path))) } finally { $sha.Dispose() }
}
try {
    $root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).ProviderPath
    if (-not (Test-Path "$root\local.props")) { throw 'Run setup.ps1 first.' }
    $local = ([xml](Get-Content "$root\local.props" -Raw)).Project.PropertyGroup
    $game = $local.TheLongDarkPath
    $slot = $local.TestSave
    $data = "$env:LOCALAPPDATA\Hinterland"
    if (-not $slot) { throw 'Set the test save first: setup.bat -TestSave sandbox22' }
    if (-not (Test-Path "$data\TheLongDark\Survival\$slot")) { throw "There is no save $slot." }
    if (Get-Process tld -ErrorAction SilentlyContinue) { throw 'The game is already running.' }
    if (-not (Get-Process steam -ErrorAction SilentlyContinue)) { throw 'Start Steam first.' }

    # Still there = the helper did not finish last time. Which files are right is for a person to decide.
    $copy = "$root\_tests\profile-copy"
    if (Test-Path $copy) { throw "The profile was not put back last time. Compare $copy with $data, copy back what is needed, then delete that folder." }

    dotnet build "$root\mods\ChaosLoot" -c Release -v q -nologo -p:Deploy=true
    if ($LASTEXITCODE) { throw 'Building the mod failed.' }

    $files = @(Get-ChildItem "$data\TheLongDark\Survival\profile_survival.*", "$data\TheLongDarkNoSync\Survival\settings_survival.*" -File)
    if (-not ($files.Name -like 'profile_*') -or -not ($files.Name -like 'settings_*')) { throw 'The profile or settings file was not found.' }
    foreach ($file in $files) {
        $target = $copy + $file.FullName.Substring($data.Length)
        New-Item -ItemType Directory -Force (Split-Path $target) | Out-Null
        Copy-Item -LiteralPath $file.FullName -Destination $target
        if ((Get-Hash $target) -ne (Get-Hash $file.FullName)) { throw "Could not copy $($file.Name)." }
    }

    $process = Start-Process "$game\tld.exe" -ArgumentList "-savefile=$slot -chaosloot-window" -WorkingDirectory $game -PassThru
    Start-Process powershell -WindowStyle Hidden -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSScriptRoot\restore-profile.ps1`" -ProcessId $($process.Id) -Copy `"$copy`" -Data `"$data`""
    Write-Host "Starting $slot. The profile and settings will be put back when the game closes."
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Yellow
    exit 1
}
