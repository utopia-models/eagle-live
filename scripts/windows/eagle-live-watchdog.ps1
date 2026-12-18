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
# UTO-23046: a WebView that stops answering DevTools (:9340) is as dead as a missing process (fast.py eagle_live "wedged"). The task fires every
# minute, so this run loops for ~55 s, probing every 2 s; two misses in a row (about 4 s) and it stops the app and relaunches it THROUGH the
# scheduled task (Start-Process comes up without DevTools). At most one restart per 30 s, five per 10 min (a crash loop is logged, not hammered).
function Log($m) { Add-Content $log "$(Get-Date -Format o) $m"; if ((Get-Item $log).Length -gt 200KB) { Get-Content $log -Tail 200 | Set-Content $log } }
function Probe { try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:9340/json/version' -TimeoutSec 2; $r.StatusCode -eq 200 } catch { $false } }
$stamp = "$d\watchdog.restarts"; $miss = 0; $end = (Get-Date).AddSeconds(55)
do {
  if (-not (Get-Process eagle-live -ErrorAction SilentlyContinue)) {
    Start-ScheduledTask eagle-live-app; Log 'eagle-live not running: started task eagle-live-app'; $miss = 0; Start-Sleep 5; continue
  }
  if (Probe) { $miss = 0 } else { $miss++ }
  if ($miss -ge 2) {
    $now = Get-Date; $t = @(if (Test-Path $stamp) { Get-Content $stamp | ForEach-Object { [datetime]$_ } } | Where-Object { $_ -gt $now.AddMinutes(-10) })
    if ($t.Count -ge 5 -or ($t.Count -and ($now - $t[-1]).TotalSeconds -lt 30)) { Log 'WebView wedged (DevTools :9340 silent) but restart limit hit; not restarting'; $miss = 0 }
    else {
      Log 'WebView wedged (DevTools :9340 silent twice): stop + Start-ScheduledTask eagle-live-app'
      Get-Process eagle-live -ErrorAction SilentlyContinue | Stop-Process -Force
      Start-Sleep -Milliseconds 500; Start-ScheduledTask eagle-live-app
      (@($t) + $now.ToString('o')) | Set-Content $stamp; $miss = 0; Start-Sleep 8
    }
  }
  Start-Sleep 2
} while ((Get-Date) -lt $end)
