# Runs a mod's feature tests (mods/<Mod>/tests) inside the game and prints the report.
#   run-tests.bat                  tests of ChaosLoot
#   run-tests.bat OtherMod         tests of another mod
#   run-tests.bat ChaosLoot -Feature scatter   only scatter.feature
#   run-tests.bat ChaosLoot -Show  with the game visible in a window
# The game runs on a hidden desktop in the test save, so it neither shows up nor takes the focus, and
# closes when done. All saves and the game's settings are put back afterwards.
param([string]$Mod = 'ChaosLoot', [string]$Feature = '*', [string]$Slot, [int]$TimeoutMinutes = 20, [switch]$Show)
$ErrorActionPreference = 'Stop'

$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).ProviderPath
# Both folders matter: TheLongDark (saves, profile) and TheLongDarkNoSync (settings). The -savefile option
# makes the game overwrite the profile, so everything here has to be put back.
$data = "$env:LOCALAPPDATA\Hinterland"
$saves = "$data\TheLongDark\Survival"
$registry = 'HKCU:\Software\Hinterland\TheLongDark'
$display = @{}
$installed = $false
$backup = $null
$exit = 1

function Get-Hash([string]$Path) {
    $sha = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($Path)
    try { [BitConverter]::ToString($sha.ComputeHash($stream)) } finally { $stream.Dispose(); $sha.Dispose() }
}
function Restore-Saves {
    foreach ($file in Get-ChildItem -LiteralPath $backup -File -Recurse) {
        $live = $data + $file.FullName.Substring($backup.Length)
        if (-not (Test-Path -LiteralPath $live) -or (Get-Hash $live) -ne (Get-Hash $file.FullName)) {
            Copy-Item -LiteralPath $file.FullName -Destination $live -Force
            Write-Host "Restored $($file.Name)"
        }
    }
    # Files the test run created are moved away, not deleted.
    foreach ($file in Get-ChildItem -LiteralPath $data -File -Recurse) {
        if (-not (Test-Path -LiteralPath ($backup + $file.FullName.Substring($data.Length)))) {
            $created = New-Item -ItemType Directory -Force "$output\created-saves"
            Move-Item -LiteralPath $file.FullName -Destination $created.FullName
            Write-Host "Moved away $($file.Name)"
        }
    }
    foreach ($name in $display.Keys) { Set-ItemProperty -LiteralPath $registry -Name $name -Value $display[$name] }
}

try {
    $local = ([xml](Get-Content (Join-Path $root 'local.props') -Raw)).Project.PropertyGroup
    $game = $local.TheLongDarkPath
    if (-not $Slot) { $Slot = $local.TestSave }
    $tests = "$root\mods\$Mod\tests"
    if (-not (Test-Path $tests)) { throw "There are no tests in $tests." }
    if (-not $Slot -or -not (Test-Path "$saves\$Slot")) { throw 'Set the test save first: setup.bat -TestSave sandbox22' }
    if (Get-Process tld -ErrorAction SilentlyContinue) { throw 'The game is already running.' }
    if (-not (Get-Process steam -ErrorAction SilentlyContinue)) { throw 'Start Steam first.' }

    $output = "$root\_tests\$(Get-Date -Format 'yyyy-MM-dd_HH-mm-ss')"
    New-Item -ItemType Directory -Force $output | Out-Null

    dotnet build "$root\mods\$Mod" -c Release -v q -nologo -p:Deploy=true
    if ($LASTEXITCODE) { throw 'Building the mod failed.' }
    dotnet build $tests -c Release -v q -nologo
    if ($LASTEXITCODE) { throw 'Building the tests failed.' }
    Copy-Item "$tests\bin\Release\net6.0\$Mod.Tests.dll", "$tests\$Feature.feature" $output

    $key = Get-Item -LiteralPath $registry
    foreach ($name in $key.GetValueNames() -like 'Screenmanager *') { $display[$name] = $key.GetValue($name) }
    Copy-Item -LiteralPath $data -Destination "$output\saves" -Recurse
    $backup = "$output\saves"
    Copy-Item "$root\mods\TestRunner\bin\Release\net6.0\TestRunner.dll" "$game\Mods"
    $installed = $true

    Write-Host "Starting the game in $Slot..."
    $arguments = "-savefile=$Slot `"-modtests=$output`" -screen-fullscreen 0 -screen-width 1280 -screen-height 720"
    if (-not $Show) { Add-Type -Path (Join-Path $PSScriptRoot 'HiddenDesktop.cs') }
    $report = "$output\report.txt"
    $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
    do {
        # A scenario may ask for a restart; the next run takes the file away and goes on from there.
        if (Test-Path "$output\restart.json") { Write-Host 'Starting the game again...' }
        if ($Show) { Start-Process "$game\tld.exe" -ArgumentList $arguments -WorkingDirectory $game }
        else { [void][HiddenDesktop]::Start("$game\tld.exe", $arguments, $game) }
        Start-Sleep 20
        while (Get-Process tld -ErrorAction SilentlyContinue) {
            $finished = (Test-Path $report) -and (Select-String -Path $report -Pattern '^RESULT ' -Quiet)
            if ($finished) { Wait-Process tld -Timeout 60 -ErrorAction SilentlyContinue }
            if ($finished -or (Get-Date) -gt $deadline) {
                # No other copy was running when we started, so this one is ours.
                Get-Process tld -ErrorAction SilentlyContinue | Stop-Process -Force
                break
            }
            Start-Sleep 2
        }
        Start-Sleep 3
        Get-Content "$game\MelonLoader\Latest.log" | Add-Content "$output\Latest.log"
    } while ((Test-Path "$output\restart.json") -and -not $finished -and (Get-Date) -lt $deadline)
    if (-not (Test-Path $report)) { throw "The tests did not start. See $output\Latest.log" }
    Get-Content $report
    $result = Select-String -Path $report -Pattern '^RESULT passed (\d+), failed (\d+)'
    if (-not $result) { throw 'The run stopped before the end.' }
    Write-Host "Report and pictures: $output"
    if ($result.Matches[0].Groups[2].Value -eq '0') { $exit = 0 }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Yellow
} finally {
    if ($installed) { Remove-Item "$game\Mods\TestRunner.dll" -ErrorAction Continue }
    if ($backup) {
        if (Get-Process tld -ErrorAction SilentlyContinue) { Write-Host "The game is still running. Saves from before the tests: $backup" -ForegroundColor Yellow }
        else { Restore-Saves; Write-Host 'Saves and settings are as they were before the tests.' }
    }
}
exit $exit
