# Two layers of protection for the one shared UDK editor. Dot-source this file; every bridge script does.
#
# 1. Command lock (named mutex): only one bridge command talks to UDK at a time. Overlapping commands during a modal
#    dialog crash UDK. Works across processes, so other terminals and agents queue up instead of colliding.
#    Re-entrant on the same thread: udksave/udkmove call udk.ps1 while holding it.
# 2. Editor session (session.ps1 begin <Name>): reserves the editor for a whole sequence (load map, import, save), so
#    another agent can't load a different map in between. While a session is active, bridge commands that don't carry
#    the same name (-Session <Name> or $env:RLUDK_SESSION) are refused. A session idle for 20 minutes expires.
$script:SessionFile = Join-Path $env:TEMP 'rludk_session.json'
$script:SessionIdleMin = 20

function Enter-BridgeLock([int]$TimeoutSec = 1800) {
  $m = New-Object System.Threading.Mutex($false, 'Local\RocketLeagueUdkToolkitBridge')
  try {
    if (-not $m.WaitOne([TimeSpan]::FromSeconds(5))) {
      Write-Host 'Bridge busy (another agent/terminal is sending UDK commands); waiting...'
      if (-not $m.WaitOne([TimeSpan]::FromSeconds($TimeoutSec))) { $m.Dispose(); throw "Bridge still busy after $TimeoutSec s." }
    }
  } catch [System.Threading.AbandonedMutexException] { }   # previous holder crashed: we own it now
  $m
}
function Exit-BridgeLock($m) { if ($m) { try { $m.ReleaseMutex() } catch {} ; $m.Dispose() } }

# Active session or $null (expired sessions count as none). Call while holding the command lock.
function Get-BridgeSession {
  if (-not (Test-Path $script:SessionFile)) { return $null }
  try { $s = Get-Content $script:SessionFile -Raw | ConvertFrom-Json } catch { return $null }
  if (((Get-Date) - [datetime]$s.last).TotalMinutes -gt $script:SessionIdleMin) { return $null }
  $s
}
function Save-BridgeSession($s) { $s | ConvertTo-Json | Set-Content $script:SessionFile -Encoding UTF8 }

# Refuse the command if someone else holds the editor; refresh our own session's idle timer.
function Assert-BridgeSession {
  $s = Get-BridgeSession
  if (-not $s) { return }
  $me = $env:RLUDK_SESSION
  if ($me -ne $s.owner) {
    throw "UDK is reserved by session '$($s.owner)' (map: $($s.map); last command $($s.last)). Wait for it to end, or pass -Session '$($s.owner)' if that is you."
  }
  $s.last = (Get-Date).ToString('o'); Save-BridgeSession $s
}
