# Starts The Long Dark directly in the given save, without the movie and menu.
param([string]$Slot)
$ErrorActionPreference = 'Stop'
try {
    $props = Join-Path $PSScriptRoot '..\..\local.props'
    if (-not (Test-Path $props)) { throw 'Run setup.ps1 first.' }
    $local = ([xml](Get-Content $props -Raw)).Project.PropertyGroup
    $game = $local.TheLongDarkPath
    if (-not $Slot) { $Slot = $local.TestSave }
    if (-not $Slot) { throw 'Give a save, e.g. test-game.bat sandbox22, or set the default: setup.bat -TestSave sandbox22' }
    if (-not (Test-Path "$env:LOCALAPPDATA\Hinterland\TheLongDark\Survival\$Slot")) { throw "There is no save $Slot." }
    if (Get-Process tld -ErrorAction SilentlyContinue) { throw 'The game is already running.' }
    if (-not (Get-Process steam -ErrorAction SilentlyContinue)) { throw 'Start Steam first.' }
    Start-Process "$game\tld.exe" -ArgumentList "-savefile=$Slot" -WorkingDirectory $game
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Yellow
    exit 1
}
