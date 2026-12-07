# vizier-watchdog.ps1 (task vizier-watchdog, every minute, same user as vizier-app): the supervisor. If Vizier is not running,
# start it through its own task (vizier-app); log one line per start to C:\Users\Public\vizier\watchdog.log. It never touches a
# running Vizier (no restart, no move), so it is safe during a take. Install: vizier-watchdog.ps1 -Install (once, from the signed-in session).
param([switch]$Install)
$d = 'C:\Users\Public\vizier'; $log = "$d\watchdog.log"
if ($Install) {
  $a = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument "--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $d\vizier-watchdog.ps1"
  $t = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
  $p = (Get-ScheduledTask vizier-app).Principal
  $s = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 2)
  Register-ScheduledTask -TaskName vizier-watchdog -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null
  # and Task Scheduler's own restart-on-failure for vizier-app
  $app = Get-ScheduledTask vizier-app; $app.Settings.RestartCount = 5; $app.Settings.RestartInterval = 'PT1M'
  Set-ScheduledTask -TaskName vizier-app -Settings $app.Settings | Out-Null
  'installed'; return
}
if (-not (Get-Process vizier -ErrorAction SilentlyContinue)) {
  Start-ScheduledTask vizier-app
  Add-Content $log "$(Get-Date -Format o) vizier not running: started task vizier-app"
  if ((Get-Item $log).Length -gt 200KB) { Get-Content $log -Tail 200 | Set-Content $log }
}
