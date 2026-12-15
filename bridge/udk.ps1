# Sends editor commands into the open UDK editor's command box (bottom-left),
# without using the mouse or keyboard. Waits until UDK is idle before and after
# each command, and clears known harmless pop-ups (FBX version warning, texture overwrite).
# Usage: udk.ps1 'ACTOR SELECT NONE'
#        udk.ps1 -Import 'C:\path\file.t3d'    (adds the file's actors to the open map)
#        udk.ps1 -File 'C:\path\commands.txt'  (one command per line; # comments)
#        add -Session <Name> while an editor session is active (see session.ps1)
param([string]$Command, [string]$Import, [string]$File, [int]$TimeoutSec = 600, [string]$Session)
$ErrorActionPreference = 'Stop'

if (-not ('UdkBridge2' -as [type])) {
Add-Type @'
using System; using System.Text; using System.Collections.Generic; using System.Runtime.InteropServices;
public class UdkBridge2 {
  public delegate bool EP(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumWindows(EP f, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr p, EP f, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr h);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern int GetDlgCtrlID(IntPtr h);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr h, int m, IntPtr w, string l);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, int m, IntPtr w, IntPtr l);
  static string T(IntPtr h){ var s=new StringBuilder(1024); GetWindowText(h,s,1024); return s.ToString(); }
  static string C(IntPtr h){ var s=new StringBuilder(128); GetClassName(h,s,128); return s.ToString(); }
  public static IntPtr MainWnd(uint pid){ IntPtr m=IntPtr.Zero; EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h,out p);
      if(p==pid && IsWindowVisible(h) && T(h).Contains("Unreal Development Kit")){ m=h; return false; } return true; }, IntPtr.Zero); return m; }
  // Visible top-level windows of UDK other than the main window and the Content Browser.
  public static List<KeyValuePair<IntPtr,string>> Popups(uint pid){ var o=new List<KeyValuePair<IntPtr,string>>();
    EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h,out p); if(p==pid && IsWindowVisible(h)){ string t=T(h);
      if(t.Length>0 && !t.Contains("Unreal Development Kit") && t!="Content Browser") o.Add(new KeyValuePair<IntPtr,string>(h,t)); } return true; }, IntPtr.Zero); return o; }
  public static bool Click(IntPtr d, string text){ IntPtr f=IntPtr.Zero; EnumChildWindows(d,(h,l)=>{ if(C(h)=="Button" && T(h).Replace("&","").Equals(text,StringComparison.OrdinalIgnoreCase)){ f=h; return false; } return true; }, IntPtr.Zero);
    if(f==IntPtr.Zero) return false; PostMessage(GetParent(f),0x0111,(IntPtr)(GetDlgCtrlID(f)&0xFFFF),f); return true; }
  public static string AllText(IntPtr d){ var sb=new StringBuilder(); EnumChildWindows(d,(h,l)=>{ sb.Append(T(h)).Append(" | "); return true; }, IntPtr.Zero); return sb.ToString(); }
  public static IntPtr CommandEdit(IntPtr main){ IntPtr best=IntPtr.Zero; int bestScore=int.MinValue;
    EnumChildWindows(main,(c,l)=>{ if(C(c)=="Edit" && C(GetParent(c)).Contains("ComboBox")){ R r; GetWindowRect(c,out r); int s=r.B-r.L; if(s>bestScore){bestScore=s;best=c;} } return true; }, IntPtr.Zero); return best; }
  [StructLayout(LayoutKind.Sequential)] public struct R { public int L,T,Ri,B; }
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out R r);
  public static void Send(IntPtr edit, string cmd){ SendMessage(edit,0x000C,IntPtr.Zero,cmd); PostMessage(edit,0x0102,(IntPtr)0x0D,(IntPtr)0x001C0001); }
}
'@
}

function Get-Udk { $p = Get-Process UDK -ErrorAction SilentlyContinue | Select-Object -First 1; if (-not $p) { throw 'UDK is not running.' }; $p }

# Wait until no pop-ups remain; auto-handle known harmless ones. Throws on unknown dialogs.
function Wait-Idle([int]$Seconds) {
  $deadline = (Get-Date).AddSeconds($Seconds); $quiet = 0
  while ((Get-Date) -lt $deadline) {
    $p = Get-Udk
    $pops = [UdkBridge2]::Popups([uint32]$p.Id)
    if ($pops.Count -eq 0) { $quiet++; if ($quiet -ge 2) { return } ; Start-Sleep -Milliseconds 400; continue }
    $quiet = 0
    foreach ($kv in $pops) {
      $t = $kv.Value
      if ($t -match 'Incompatible FBX') { [void][UdkBridge2]::Click($kv.Key,'Disable this warning'); Start-Sleep -Milliseconds 300; [void][UdkBridge2]::Click($kv.Key,'OK') }
      elseif ($t -eq 'Message' -and [UdkBridge2]::AllText($kv.Key) -match 'successfully saved') { [void][UdkBridge2]::Click($kv.Key,'OK') }
      elseif ($t -match 'Many Actors') { [void][UdkBridge2]::Click($kv.Key,'Disable this warning'); Start-Sleep -Milliseconds 300; [void][UdkBridge2]::Click($kv.Key,'Yes') }
      elseif ($t -eq 'Map Check') { [void][UdkBridge2]::Click($kv.Key,'Close') }   # never touch the user's clipboard
      elseif ($t -eq 'Confirm Save As') { [void][UdkBridge2]::Click($kv.Key,'Yes') }
      elseif ($t -eq 'Lighting Build Options') { [void][UdkBridge2]::Click($kv.Key,'OK') }
      elseif ($t -eq 'Lighting Results') { [void][UdkBridge2]::Click($kv.Key,'Close') }   # never touch the user's clipboard
      elseif ($t -eq 'Load Errors') { try { [UdkBridge2]::AllText($kv.Key) | Add-Content (Join-Path $env:TEMP 'udk_load_errors.txt') } catch {}; [void][UdkBridge2]::Click($kv.Key,'OK') }
      elseif ($t -eq 'Updating Changed Materials') { [void][UdkBridge2]::Click($kv.Key,'Cancel') }   # never resave stock/dummy packages
      elseif ($t -match 'Overwrite existing') { [void][UdkBridge2]::Click($kv.Key,'Replace All') }
      elseif ($t -match 'Please Wait|Progress|Compiling|Building|^Save As$|^Open$') { }  # busy, just wait
      else { throw "UDK shows a dialog I don't know: '$t' :: $([UdkBridge2]::AllText($kv.Key))" }
    }
    Start-Sleep -Milliseconds 700
  }
  throw "UDK still busy after $Seconds s."
}

function Send-Cmd([string]$c) {
  $p = Get-Udk
  Wait-Idle $TimeoutSec
  $main = [UdkBridge2]::MainWnd([uint32]$p.Id); if ($main -eq [IntPtr]::Zero) { throw 'UDK main window not found.' }
  $edit = [UdkBridge2]::CommandEdit($main); if ($edit -eq [IntPtr]::Zero) { throw 'UDK command box not found.' }
  [UdkBridge2]::Send($edit, $c)
  Start-Sleep -Milliseconds 600
  Wait-Idle $TimeoutSec
  "Done: $c"
}

# Log check after imports: new lines in UDKGame\Logs\Launch.log that usually mean a broken import.
function Get-UdkLog { $p = Get-Udk; Join-Path (Split-Path (Split-Path (Split-Path $p.Path))) 'UDKGame\Logs\Launch.log' }
function Get-LogSize { $l = Get-UdkLog; if (Test-Path $l) { (Get-Item $l).Length } else { 0 } }
function Show-ImportProblems([long]$start) {
  Send-Cmd 'FLUSHLOG' | Out-Null
  $l = Get-UdkLog; if (-not (Test-Path $l)) { return }
  $fs = [IO.File]::Open($l, 'Open', 'Read', 'ReadWrite'); try { [void]$fs.Seek([Math]::Min($start, $fs.Length), 'Begin'); $txt = (New-Object IO.StreamReader($fs)).ReadToEnd() } finally { $fs.Close() }
  $bad = @($txt -split "`n" | Where-Object { $_ -match 'Unknown property|Failed to compile|Failed to find object|Failed to load|Warning, Failed' })
  if ($bad.Count) { "LOG PROBLEMS after import ($($bad.Count)):"; $bad | Select-Object -First 15 | ForEach-Object { '  ' + $_.Trim() } } else { 'Log check: clean' }
}

. (Join-Path $PSScriptRoot 'lock.ps1')
$lock = Enter-BridgeLock
try {
  if ($Session) { $env:RLUDK_SESSION = $Session }
  Assert-BridgeSession
  if ($Import) { $Command = 'MAP IMPORTADD FILE="' + (Resolve-Path $Import).Path + '"'; $logStart = Get-LogSize }
  if ($File) {
    $lines = Get-Content $File | Where-Object { $_.Trim() -and -not $_.TrimStart().StartsWith('#') }
    $n = 0; foreach ($l in $lines) { $n++; Send-Cmd $l.Trim() | Out-Null; if ($n % 10 -eq 0) { "$n / $($lines.Count)" } }
    "Finished $n commands."
  } elseif ($Command) { Send-Cmd $Command; if ($Import) { Show-ImportProblems $logStart } }
  else { throw 'Give a command, -Import file, or -File list.' }
} finally { Exit-BridgeLock $lock }
