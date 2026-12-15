# Screenshot of one program's main window (no screen capture, no input): winshot.ps1 -Process RocketLeague -Out C:\path\shot.png
param([string]$Process = 'RocketLeague', [Parameter(Mandatory)][string]$Out, [string]$Title = '')
Add-Type -AssemblyName System.Drawing
Add-Type @'
using System; using System.Runtime.InteropServices;
public static class WinShot {
  [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out R r);
  [StructLayout(LayoutKind.Sequential)] public struct R { public int L, T, Ri, B; }
  public static void Shot(IntPtr h, string path) {
    R r; GetWindowRect(h, out r); int w = r.Ri - r.L, ht = r.B - r.T;
    using (var bmp = new System.Drawing.Bitmap(w, ht)) {
      using (var g = System.Drawing.Graphics.FromImage(bmp)) { IntPtr dc = g.GetHdc(); PrintWindow(h, dc, 2); g.ReleaseHdc(dc); }
      bmp.Save(path, System.Drawing.Imaging.ImageFormat.Png);
    }
  }
}
'@ -ReferencedAssemblies System.Drawing
$p = Get-Process $Process -ErrorAction Stop | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
$h = $p.MainWindowHandle
if ($Title) { Add-Type @'
using System; using System.Text; using System.Runtime.InteropServices;
public static class WF { public delegate bool EP(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumWindows(EP f, IntPtr l);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  public static IntPtr Find(uint pid, string t){ IntPtr f=IntPtr.Zero; EnumWindows((w,l)=>{ uint p; GetWindowThreadProcessId(w,out p); var s=new StringBuilder(512); GetWindowText(w,s,512); if(p==pid && s.ToString().StartsWith(t)){ f=w; return false;} return true; }, IntPtr.Zero); return f; } }
'@
  $h = [WF]::Find([uint32]$p.Id, $Title) }
[WinShot]::Shot($h, $Out); $Out
