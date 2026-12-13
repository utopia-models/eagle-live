# eagle-live-watchdog.ps1 (task eagle-live-watchdog, every minute, same user as eagle-live-app): the supervisor. If Eagle Live is not running,
# start it through its own task (eagle-live-app); log one line per start to C:\Users\Public\eagle-live\watchdog.log. It never touches a
# running Eagle Live (no restart, no move), so it is safe during a take. Install: eagle-live-watchdog.ps1 -Install (once, from the signed-in session).
param([switch]$Install)
$d = 'C:\Users\Public\eagle-live'; $log = "$d\watchdog.log"
if ($Install) {
  $a = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument "--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $d\eagle-live-watchdog.ps1"
  $t = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
  $p = (Get-ScheduledTask eagle-live-app).Principal
  $s = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 2)
  Register-ScheduledTask -TaskName eagle-live-watchdog -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null
  # and Task Scheduler's own restart-on-failure for eagle-live-app
  $app = Get-ScheduledTask eagle-live-app; $app.Settings.RestartCount = 5; $app.Settings.RestartInterval = 'PT1M'
  Set-ScheduledTask -TaskName eagle-live-app -Settings $app.Settings | Out-Null
  'installed'; return
}
if (-not (Get-Process eagle-live -ErrorAction SilentlyContinue)) {
  Start-ScheduledTask eagle-live-app
  Add-Content $log "$(Get-Date -Format o) eagle-live not running: started task eagle-live-app"
  if ((Get-Item $log).Length -gt 200KB) { Get-Content $log -Tail 200 | Set-Content $log }
}
