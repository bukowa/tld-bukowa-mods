# Prepares the repository on this machine. Safe to run repeatedly.
#   .\setup.ps1                     build the mods
#   .\setup.ps1 -Re                 also the game analysis tools (downloads Java and Ghidra, about 800 MB)
#   .\setup.ps1 -TestSave sandbox22  the save test-game.bat starts in
#   .\setup.ps1 -GameDir D:\...     if the game is not found automatically
param([string]$GameDir, [string]$TestSave, [switch]$Re)
$ErrorActionPreference = 'Stop'

function Find-Game {
    $steam = (Get-ItemProperty 'HKCU:\Software\Valve\Steam' -ErrorAction SilentlyContinue).SteamPath
    if (-not $steam) { return }
    $libraries = @($steam)
    $vdf = Join-Path $steam 'steamapps\libraryfolders.vdf'
    if (Test-Path $vdf) {
        $libraries += Select-String -Path $vdf -Pattern '"path"\s+"([^"]+)"' |
            ForEach-Object { $_.Matches[0].Groups[1].Value -replace '\\\\', '\' }
    }
    foreach ($library in $libraries) {
        # not Join-Path: it fails when the library's drive is disconnected
        $candidate = "$library\steamapps\common\TheLongDark" -replace '/', '\'
        if (Test-Path -LiteralPath "$candidate\tld.exe") { return $candidate }
    }
}
function Assert-Command([string]$Name, [string]$Hint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) { throw "'$Name' is missing. $Hint" }
}

Assert-Command dotnet 'Install .NET SDK 10: https://dotnet.microsoft.com/download'
if (-not (dotnet --list-sdks | Where-Object { [int]($_ -split '\.')[0] -ge 10 })) {
    throw '.NET SDK 10 or newer is required: https://dotnet.microsoft.com/download'
}

if (-not $GameDir) { $GameDir = Find-Game }
if (-not $GameDir) { throw 'The Long Dark was not found. Give its folder: .\setup.ps1 -GameDir "D:\...\TheLongDark"' }
if (-not (Test-Path -LiteralPath "$GameDir\tld.exe")) { throw "There is no tld.exe in '$GameDir'." }
$GameDir = (Resolve-Path -LiteralPath $GameDir).ProviderPath.TrimEnd('\')
Write-Host "Game: $GameDir"
if (-not (Test-Path -LiteralPath "$GameDir\MelonLoader\Il2CppAssemblies\Assembly-CSharp.dll")) {
    throw 'MelonLoader files are missing. Install MelonLoader 0.7.3 (https://melonwiki.xyz), start the game once and run setup again.'
}

$propsFile = Join-Path $PSScriptRoot 'local.props'
if (-not $TestSave -and (Test-Path $propsFile)) {
    $TestSave = ([xml](Get-Content $propsFile -Raw)).Project.PropertyGroup.TestSave
}
$escaped = [Security.SecurityElement]::Escape($GameDir)
$save = [Security.SecurityElement]::Escape($TestSave)
$xml = "<Project>`r`n  <PropertyGroup>`r`n    <TheLongDarkPath>$escaped</TheLongDarkPath>`r`n    <TestSave>$save</TestSave>`r`n  </PropertyGroup>`r`n</Project>`r`n"
[IO.File]::WriteAllText($propsFile, $xml)

Write-Host 'Building the mods...'
dotnet build (Join-Path $PSScriptRoot 'TldMods.slnx') -c Release -v q -nologo
if ($LASTEXITCODE) { throw 'Building the mods failed.' }

if ($Re) {
    Assert-Command uv 'Install uv: https://docs.astral.sh/uv/getting-started/installation/'
    Push-Location (Join-Path $PSScriptRoot 'tools\re')
    try {
        uv run tldre setup
        if ($LASTEXITCODE) { throw 'Preparing the analysis tools failed.' }
    } finally { Pop-Location }
}
Write-Host 'Done.' -ForegroundColor Green
