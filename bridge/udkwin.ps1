# Window helpers for the UDK editor (no mouse/keyboard use).
#   udkwin.ps1 list                -> visible UDK windows (dialogs show up here)
#   udkwin.ps1 read  <hwnd>        -> text and buttons of a dialog
#   udkwin.ps1 click <hwnd> <text> -> press the button with that text in dialog <hwnd> (takes the bridge lock; add -Session <Name> during a session)
#   udkwin.ps1 shot  [path]        -> screenshot of the main UDK window (png)
param([string]$Action = 'list', [string]$Hwnd, [string]$Text, [string]$Session)
if (-not ('UdkWin' -as [type])) {
Add-Type -ReferencedAssemblies System.Drawing @'
using System; using System.Text; using System.Collections.Generic; using System.Runtime.InteropServices;
public class UdkWin {
  public delegate bool EP(IntPtr h, IntPtr l);
  [StructLayout(LayoutKind.Sequential)] public struct R { public int L,T,Ri,B; }
  [DllImport("user32.dll")] static extern bool EnumWindows(EP f, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr p, EP f, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, int m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] static extern int GetDlgCtrlID(IntPtr h);
  [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr h);
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out R r);
  [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint f);
  static string T(IntPtr h){ var s=new StringBuilder(2048); GetWindowText(h,s,2048); return s.ToString(); }
  static string C(IntPtr h){ var s=new StringBuilder(128); GetClassName(h,s,128); return s.ToString(); }
  public static List<string> List(uint pid){ var o=new List<string>(); EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h,out p); if(p==pid && IsWindowVisible(h)) o.Add(h+"\t"+T(h)); return true; }, IntPtr.Zero); return o; }
  public static List<string> Read(IntPtr d){ var o=new List<string>(); EnumChildWindows(d,(h,l)=>{ string t=T(h); if(t.Length>0) o.Add("["+C(h)+"] "+t); return true; }, IntPtr.Zero); return o; }
  public static bool Click(IntPtr d, string text){ IntPtr found=IntPtr.Zero; EnumChildWindows(d,(h,l)=>{ if(C(h)=="Button" && T(h).Replace("&","").Equals(text, StringComparison.OrdinalIgnoreCase)){ found=h; return false; } return true; }, IntPtr.Zero);
    if(found==IntPtr.Zero) return false; PostMessage(GetParent(found), 0x0111, (IntPtr)(GetDlgCtrlID(found) & 0xFFFF), found); return true; }
  public static void Shot(IntPtr h, string path){ R r; GetWindowRect(h,out r); int w=r.Ri-r.L, ht=r.B-r.T;
    using(var bmp=new System.Drawing.Bitmap(w,ht)){ using(var g=System.Drawing.Graphics.FromImage(bmp)){ var dc=g.GetHdc(); PrintWindow(h,dc,2); g.ReleaseHdc(dc); }
      using(var s=new System.Drawing.Bitmap(bmp, w/2, ht/2)) s.Save(path, System.Drawing.Imaging.ImageFormat.Png); } }
}
'@
}
$proc = Get-Process UDK -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $proc) { throw 'UDK is not running.' }
switch ($Action) {
  'list'  { [UdkWin]::List([uint32]$proc.Id) }
  'read'  { [UdkWin]::Read([IntPtr][int64]$Hwnd) }
  'click' {   # clicking changes editor state: same lock and session rules as udk.ps1
    . (Join-Path $PSScriptRoot 'lock.ps1'); $lock = Enter-BridgeLock
    try { if ($Session) { $env:RLUDK_SESSION = $Session }; Assert-BridgeSession
      if ([UdkWin]::Click([IntPtr][int64]$Hwnd, $Text)) { "clicked '$Text'" } else { "button '$Text' not found" } } finally { Exit-BridgeLock $lock } }
  'shot'  { if (-not $Hwnd) { $Hwnd = (Join-Path $env:TEMP 'udk_shot.png') }; [UdkWin]::Shot($proc.MainWindowHandle, $Hwnd); $Hwnd }
}
