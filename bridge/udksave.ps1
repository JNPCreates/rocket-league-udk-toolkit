# Saves the open UDK map to a file through the editor's own File > Save As dialog,
# driven by window messages only (no mouse/keyboard).
# Usage: udksave.ps1 -Path 'C:\UDK\UDKGame\Content\Maps\MyMap\MyMap.udk'
#        udksave.ps1 -Path ... -Quiet   (experimental: moves the Save As dialog off-screen the moment it appears)
#        udksave.ps1 -ListMenu      (prints the editor's menu items and IDs)
# Why a dialog at all: UDK has no silent map-save command. File > Save Current Level still asks for a path when the map was
# opened with MAP LOAD, and OBJ SAVEPACKAGE on a map package writes an empty (129-byte) file. Never use it for maps.
param([string]$Path, [switch]$ListMenu, [switch]$Quiet, [int]$TimeoutSec = 900, [string]$Session)
$ErrorActionPreference = 'Stop'
if (-not ('UdkMenu' -as [type])) {
Add-Type @'
using System; using System.Text; using System.Collections.Generic; using System.Runtime.InteropServices;
public class UdkMenu {
  public delegate bool EP(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern IntPtr GetMenu(IntPtr h);
  [DllImport("user32.dll")] static extern int GetMenuItemCount(IntPtr m);
  [DllImport("user32.dll")] static extern IntPtr GetSubMenu(IntPtr m, int pos);
  [DllImport("user32.dll")] static extern uint GetMenuItemID(IntPtr m, int pos);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetMenuString(IntPtr m, uint id, StringBuilder s, int n, uint flags);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, int m, IntPtr w, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h, int m, IntPtr w, string l);
  [DllImport("user32.dll")] static extern bool EnumWindows(EP f, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr p, EP f, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern int GetDlgCtrlID(IntPtr h);
  [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr h);
  static string T(IntPtr h){ var s=new StringBuilder(512); GetWindowText(h,s,512); return s.ToString(); }
  static string C(IntPtr h){ var s=new StringBuilder(128); GetClassName(h,s,128); return s.ToString(); }
  public static List<string> Items(IntPtr wnd){ var o=new List<string>(); IntPtr m=GetMenu(wnd); if(m==IntPtr.Zero) return o; Walk(m,"",o); return o; }
  static void Walk(IntPtr m, string pre, List<string> o){ int n=GetMenuItemCount(m); for(int i=0;i<n;i++){ var s=new StringBuilder(256); GetMenuString(m,(uint)i,s,256,0x400); IntPtr sub=GetSubMenu(m,i);
      if(sub!=IntPtr.Zero) Walk(sub, pre+s.ToString().Replace("&","")+" > ", o); else o.Add(GetMenuItemID(m,i)+"\t"+pre+s.ToString().Replace("&","")); } }
  public static IntPtr FindTop(uint pid, string titlePart){ IntPtr r=IntPtr.Zero; EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h,out p); if(p==pid && IsWindowVisible(h) && T(h).Contains(titlePart)){ r=h; return false; } return true; }, IntPtr.Zero); return r; }
  public static IntPtr FindChild(IntPtr d, string cls, string text){ IntPtr r=IntPtr.Zero; EnumChildWindows(d,(h,l)=>{ if(C(h)==cls && (text==null || T(h).Replace("&","")==text)){ r=h; return false; } return true; }, IntPtr.Zero); return r; }
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr a, int x, int y, int cx, int cy, uint f);
  public static void ClickButton(IntPtr b){ PostMessage(GetParent(b),0x0111,(IntPtr)(GetDlgCtrlID(b)&0xFFFF),b); }
}
'@
}
. (Join-Path $PSScriptRoot 'lock.ps1')
$lock = Enter-BridgeLock
try {
if ($Session) { $env:RLUDK_SESSION = $Session }
Assert-BridgeSession
$sess = Get-BridgeSession
if ($Path -and $sess -and $sess.map -and [IO.Path]::GetFileNameWithoutExtension($Path) -ne $sess.map) {
  throw "Session '$($sess.owner)' is working on map '$($sess.map)'; refusing to save as '$Path'."
}
$p = Get-Process UDK | Select-Object -First 1
$main = $p.MainWindowHandle
$items = [UdkMenu]::Items($main)
if ($ListMenu) { $items; return }
if (-not $Path) { throw 'Give -Path' }
New-Item -ItemType Directory -Force (Split-Path $Path) | Out-Null
$sa = $items | Where-Object { $_ -match "`tFile > Save( Current Level)? As" -or $_ -match "`tFile > Save As" } | Select-Object -First 1
if (-not $sa) { throw "Save As menu item not found. Menu: $($items -join '; ')" }
$id = [int]($sa -split "`t")[0]
# close leftover modeless/modal windows that would block or confuse the save (stale Save As from a failed run, Map Check after open)
foreach ($t in @('Save As', 'Map Check')) {
  for ($k = 0; $k -lt 5; $k++) {
    $old = [UdkMenu]::FindTop([uint32]$p.Id, $t); if ($old -eq [IntPtr]::Zero) { break }
    [void][UdkMenu]::PostMessage($old, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero)   # WM_CLOSE
    Start-Sleep -Milliseconds 700
  }
}
[void][UdkMenu]::PostMessage($main, 0x0111, [IntPtr]$id, [IntPtr]::Zero)   # WM_COMMAND menu id
# wait for the Save dialog
$dlg = [IntPtr]::Zero; $deadline = (Get-Date).AddSeconds(60)
while ($dlg -eq [IntPtr]::Zero -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds $(if ($Quiet) { 20 } else { 300 }); $dlg = [UdkMenu]::FindTop([uint32]$p.Id, 'Save') }
if ($Quiet -and $dlg -ne [IntPtr]::Zero) { [void][UdkMenu]::SetWindowPos($dlg, [IntPtr]::Zero, -32000, -32000, 0, 0, 0x0015) }   # SWP_NOSIZE|NOZORDER|NOACTIVATE
if ($dlg -eq [IntPtr]::Zero) { throw 'Save dialog did not appear.' }
$edit = [UdkMenu]::FindChild($dlg, 'Edit', $null)
if ($edit -eq [IntPtr]::Zero) { throw 'File name box not found in Save dialog.' }
[void][UdkMenu]::SendMessage($edit, 0x000C, [IntPtr]::Zero, $Path)
Start-Sleep -Milliseconds 300
$btn = [UdkMenu]::FindChild($dlg, 'Button', 'Save')
if ($btn -eq [IntPtr]::Zero) { [void][UdkMenu]::PostMessage($dlg, 0x0111, [IntPtr]1, [IntPtr]::Zero) } else { [UdkMenu]::ClickButton($btn) }
# wait until UDK is idle again (handles the size-warning popup via udk.ps1's idle logic)
Start-Sleep 2
& (Join-Path $PSScriptRoot 'udk.ps1') 'FLUSHLOG' -TimeoutSec $TimeoutSec | Out-Null
if (Test-Path $Path) { "Saved: $Path ($([int]((Get-Item $Path).Length/1MB)) MB)" } else { "Save not confirmed: $Path missing" }
} finally { Exit-BridgeLock $lock }
