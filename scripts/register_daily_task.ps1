<#
.SYNOPSIS
  Creates (or updates) the Windows scheduled task that runs the daily library update.

.DESCRIPTION
  Runs `python -m ingest.run_daily` from this project every day at the time set for
  daily_collect in config/schedule.json (1:00 a.m. by default, in this PC's time zone).
  If the PC was off or asleep at that time, the task runs as soon as it is back on,
  and the run itself catches up everything missed since each source's last success.

  The task runs as you, only while you are signed in to Windows (no password is stored).
  Output goes to data/logs/daily_YYYY-MM-DD.log; the summary to reports/daily/.

.EXAMPLE
  .\scripts\register_daily_task.ps1                 # create or update the task
  .\scripts\register_daily_task.ps1 -Time 02:00     # another time
  .\scripts\register_daily_task.ps1 -NoDiscover     # skip the Claude web-search sweep
  .\scripts\register_daily_task.ps1 -RunNow         # also start one run right away
  .\scripts\register_daily_task.ps1 -Remove         # delete the task
#>
param(
  [string]$Time,
  [switch]$NoDiscover,
  [switch]$RulesOnly,
  [switch]$RunNow,
  [switch]$Remove,
  [string]$TaskName = "LeaderLink Hub daily update"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if ($Remove) {
  if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Removed the task '$TaskName'."
  } else {
    Write-Host "There is no task called '$TaskName'."
  }
  return
}

if (-not (Test-Path $python)) { throw "Python virtual environment not found at $python. Run the set-up steps in README.md first." }

if (-not $Time) {
  $schedule = Get-Content (Join-Path $root "config\schedule.json") -Raw | ConvertFrom-Json
  $Time = ($schedule.daily_steps | Where-Object { $_.name -eq "daily_collect" }).start
  if (-not $Time) { $Time = "01:00" }
}

$runArgs = "-m ingest.run_daily"
if ($RulesOnly) { $runArgs += " --rules-only" } elseif ($NoDiscover) { $runArgs += " --no-discover" }

$action = New-ScheduledTaskAction -Execute $python -Argument $runArgs -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet `
  -StartWhenAvailable `
  -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries `
  -ExecutionTimeLimit (New-TimeSpan -Hours 4) `
  -MultipleInstances IgnoreNew `
  -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 30)
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

$task = New-ScheduledTask -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
  -Description "Collects new healthcare news, rules and events, summarizes them and publishes them to the LeaderLink Hub library. Project: $root"
Register-ScheduledTask -TaskName $TaskName -InputObject $task -Force | Out-Null

Write-Host "Scheduled '$TaskName' every day at $Time (this PC's time), running: python $runArgs"
Write-Host "Logs: $root\data\logs   Reports: $root\reports\daily"
if ($RunNow) {
  Start-ScheduledTask -TaskName $TaskName
  Write-Host "Started a run now."
}
