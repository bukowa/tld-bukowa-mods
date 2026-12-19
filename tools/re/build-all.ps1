# Full pipeline after setup.ps1 -Re or a game update: map, C# signatures, Ghidra project, SQLite.
# About 45 minutes; keeps Windows awake for the whole run and works at idle CPU priority.
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
public static class SleepBlocker {
    [DllImport("kernel32.dll")] static extern uint SetThreadExecutionState(uint f);
    public static void PreventSleep() { SetThreadExecutionState(0x80000000u | 0x00000001u); }
    public static void AllowSleep()   { SetThreadExecutionState(0x80000000u); }
}
'@
(Get-Process -Id $PID).PriorityClass = 'Idle'   # children inherit idle priority
Set-Location $PSScriptRoot
[SleepBlocker]::PreventSleep()
$code = 0
try {
    foreach ($step in 'setup', 'map', 'decomp', 'build', 'extract') {
        uv run tldre $step
        if ($LASTEXITCODE) { $code = $LASTEXITCODE; throw "$step failed ($code)" }
    }
} catch { Write-Output "ERROR: $_"; if (-not $code) { $code = 1 } }
finally { [SleepBlocker]::AllowSleep() }
Write-Output "BUILD EXIT $code"
exit $code
