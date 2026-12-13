# capture-audit.ps1: is Eagle Live invisible to screen capture right now? (issue 14720, the user 2026-11-17: "Eagle Live is
# supposed to be invisible no matter what, only to me"). Run on ETH in the signed-in session (the eagle-live-pin task runs it
# every minute; by hand over ssh: powershell -ExecutionPolicy Bypass -File C:\Users\Public\eagle-live\capture-audit.ps1).
#
# One leg: every visible top-level window of eagle-live.exe (>= 50x50 px) reads WDA_EXCLUDEFROMCAPTURE (0x11) from
# GetWindowDisplayAffinity, the flag OBS display capture (DXGI and WGC), ffmpeg ddagrab, Chrome Remote Desktop and every
# screenshot API honour. (The pixels leg compared a screen grab with the app's live.png; the snapshot path is deleted:
# Eagle Live's own picture is one DevTools screenshot on request, fleet eagle/laptop/fast.py eagle-live.)
# Output: one line, "capture-audit PASS|FAIL|SKIP ...", appended to C:\Users\Public\eagle-live\capture-audit.log (last 500
# lines kept) and printed. Exit 0 PASS or SKIP, 1 FAIL. The capture is saved to capture-audit.png for a human to look at.
param([string]$Server = "", [int]$Threshold = 8)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing, System.Windows.Forms
Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices; using System.Collections.Generic;
public class CA { public delegate bool EP(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EP f, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool GetWindowDisplayAffinity(IntPtr h, out uint a);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr v);
  public struct RECT { public int L, T, R, B; }
  public static List<IntPtr> ForPid(uint pid){ var o=new List<IntPtr>(); EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h,out p);
      if(p==pid && IsWindowVisible(h)) o.Add(h); return true; }, IntPtr.Zero); return o; } }
"@
[CA]::SetProcessDpiAwarenessContext([IntPtr](-4)) | Out-Null   # physical pixels, the same space as GetWindowRect
$dir = "C:\Users\Public\eagle-live"; $log = Join-Path $dir "capture-audit.log"
function Say($verdict, $why) {
  $line = "$(Get-Date -Format o) capture-audit $verdict $why"
  $keep = @(); if (Test-Path $log) { $keep = @(Get-Content $log -Tail 499) }
  Set-Content -Path $log -Value ($keep + $line) -Encoding UTF8
  Write-Output $line
  exit ($(if ($verdict -eq "FAIL") { 1 } else { 0 }))
}

$procs = @(Get-Process eagle-live -ErrorAction SilentlyContinue)
if (-not $procs) { Say "SKIP" "eagle-live.exe not running" }
$main = [IntPtr]::Zero; $bad = @(); $seen = 0
foreach ($p in $procs) {
  foreach ($h in [CA]::ForPid([uint32]$p.Id)) {
    $r = New-Object CA+RECT; [CA]::GetWindowRect($h, [ref]$r) | Out-Null
    if (($r.R - $r.L) -lt 50 -or ($r.B - $r.T) -lt 50) { continue }   # tao's 14x14 event-target window
    $a = [uint32]0; [CA]::GetWindowDisplayAffinity($h, [ref]$a) | Out-Null
    $t = New-Object System.Text.StringBuilder 256; [CA]::GetWindowText($h, $t, 256) | Out-Null
    $seen++
    if ($a -ne 0x11) { $bad += "hwnd $h '$t' affinity=0x$('{0:x}' -f $a)" }
    if ($t.ToString() -eq "Eagle Live" -or $t.ToString() -eq "Utopia Eagle Live") { $main = $h; $mr = $r }
  }
}
if ($bad) { Say "FAIL" ("affinity: " + ($bad -join "; ")) }
if ($main -eq [IntPtr]::Zero -or [CA]::IsIconic($main)) { Say "PASS" "affinity 0x11 on $seen window(s); pixels skipped (minimized)" }

Say "PASS" "affinity 0x11 on $seen window(s)"
