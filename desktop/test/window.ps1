# G187: the built window against a scratch backend, on the runner. Proves three things and captures the screen:
#  1. the window loads the web UI and stays up;
#  2. it fits the monitor's work area (the screen less the taskbar), so the chat composer is never behind the taskbar;
#  3. a size the person picks comes back on the next launch.
# Usage: window.ps1 -Exe <cicada-desktop.exe> -Out <folder>, with CICADA_HOME and CICADA_PORT naming a scratch backend.
param([Parameter(Mandatory)] [string] $Exe, [Parameter(Mandatory)] [string] $Out)
$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class Win {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int ht, uint flags);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint msg, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc f, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, System.Text.StringBuilder s, int n);
  // The process's visible top-level window with this title and a real size (not a tray or helper window).
  public static IntPtr Find(uint pid, string title) {
    IntPtr found = IntPtr.Zero;
    EnumWindows((h, l) => {
      uint owner; GetWindowThreadProcessId(h, out owner);
      if (owner != pid || !IsWindowVisible(h)) return true;
      var text = new System.Text.StringBuilder(256); GetWindowText(h, text, 256);
      RECT r; GetWindowRect(h, out r);
      if (text.ToString() == title && r.Right - r.Left > 200 && r.Bottom - r.Top > 200) { found = h; return false; }
      return true;
    }, IntPtr.Zero);
    return found;
  }
}
'@
[Win]::SetProcessDPIAware() | Out-Null

function Shot([string] $name) {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
  $bmp.Save((Join-Path $Out $name))
  $g.Dispose(); $bmp.Dispose()
}

# The process's visible top-level window titled Cicada (MainWindowHandle can name a 16x16 helper window instead).
function Find-Window($proc) {
  for ($i = 0; $i -lt 60; $i++) {
    $h = [Win]::Find([uint32]$proc.Id, 'Cicada')
    if ($h -ne [IntPtr]::Zero) { return $h }
    Start-Sleep -Milliseconds 500
  }
  throw 'the window never showed'
}

function Rect-Of($h) {
  $r = New-Object Win+RECT
  [Win]::GetWindowRect($h, [ref] $r) | Out-Null
  [pscustomobject]@{ X = $r.Left; Y = $r.Top; W = $r.Right - $r.Left; H = $r.Bottom - $r.Top }
}

$work = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$report = [ordered]@{ screen = "$($screen.Width)x$($screen.Height)"; work_area = "$($work.X),$($work.Y) $($work.Width)x$($work.Height)" }
# A fresh place: nothing remembered from an earlier run on this runner.
Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $env:APPDATA 'com.rorosaga.cicada.windows\window.json')

# 1 and 2: the first launch.
$app = Start-Process -PassThru $Exe
$h = Find-Window $app
Start-Sleep 20
Shot 'window.png'
$first = Rect-Of $h
$report.first = $first
if ($app.HasExited) { throw 'the window exited by itself' }
# GetWindowRect counts Windows' invisible resize borders (about 7 px a side), which may overhang the work area.
$slack = 10
$inside = $first.X -ge $work.X - $slack -and $first.Y -ge $work.Y -and
  ($first.X + $first.W) -le ($work.X + $work.Width + $slack) -and ($first.Y + $first.H) -le ($work.Y + $work.Height + $slack)
$report.fits = $inside

# 3: the person picks a size, closes the window (it stays in the tray), and Cicada starts again.
$picked = @{ X = 60; Y = 40; W = 820; H = 560 }
[Win]::SetWindowPos($h, [IntPtr]::Zero, $picked.X, $picked.Y, $picked.W, $picked.H, 0x0014) | Out-Null  # NOZORDER|NOACTIVATE
Start-Sleep 2
$report.picked = Rect-Of $h
[Win]::PostMessage($h, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null  # WM_CLOSE: hides to the tray, keeps the place
Start-Sleep 3
$report.saved = Get-Content -Raw -ErrorAction SilentlyContinue (Join-Path $env:APPDATA 'com.rorosaga.cicada.windows\window.json')
Stop-Process -Id $app.Id -Force -ErrorAction SilentlyContinue
$app.WaitForExit(10000) | Out-Null

$again = Start-Process -PassThru $Exe
$h2 = Find-Window $again
Start-Sleep 12
Shot 'window-remembered.png'
$second = Rect-Of $h2
$report.second = $second
Stop-Process -Id $again.Id -Force -ErrorAction SilentlyContinue
$kept = [math]::Abs($second.W - $report.picked.W) -le 2 -and [math]::Abs($second.H - $report.picked.H) -le 2 -and
  [math]::Abs($second.X - $report.picked.X) -le 2 -and [math]::Abs($second.Y - $report.picked.Y) -le 2
$report.remembered = $kept

$report | ConvertTo-Json -Depth 4 | Tee-Object (Join-Path $Out 'window.json')
if (-not $inside) { throw "the window is outside the work area: $($first | ConvertTo-Json -Compress)" }
if (-not $kept) { throw "the picked size did not come back: $($second | ConvertTo-Json -Compress)" }
