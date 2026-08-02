<#
.SYNOPSIS
Register the daily 11 PM Windows Task Scheduler job that sends the work summary.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File .\register-task.ps1

.EXAMPLE
powershell -ExecutionPolicy Bypass -File .\register-task.ps1 -At "22:30" -TaskName "WorkLogSummary"

.NOTES
Runs only while you are logged on (no stored password). Remove with:
    Unregister-ScheduledTask -TaskName "WorkLogSummary" -Confirm:$false
#>
param(
    [string]$TaskName = "WorkLogSummary",
    [string]$At = "23:00"
)

$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $here "send.py"

if (-not (Test-Path $script)) {
    throw "send.py not found next to this script ($here)."
}

# pythonw.exe runs without flashing a console window; fall back to python.exe.
$python = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $python) {
    $python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
}
if (-not $python) {
    throw "No python.exe or pythonw.exe on PATH."
}

$action = New-ScheduledTaskAction -Execute $python `
    -Argument ('"{0}" --skip-if-empty' -f $script) `
    -WorkingDirectory $here

$trigger = New-ScheduledTaskTrigger -Daily -At $At

$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -DontStopOnIdleEnd `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5)

Register-ScheduledTask -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "Posts the day's Claude work log to Telegram." `
    -Force | Out-Null

Write-Output "Registered '$TaskName' to run $python at $At daily."
Write-Output "Test it now with: Start-ScheduledTask -TaskName '$TaskName'"
