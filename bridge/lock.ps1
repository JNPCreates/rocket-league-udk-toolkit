# Shared bridge lock: only one bridge command may talk to UDK at a time (overlapping commands during a modal
# dialog crash UDK). A named mutex works across processes, so two agents or terminals queue up instead of colliding.
# Re-entrant on the same thread: udksave/udkmove call udk.ps1 while holding it, which is fine.
# Dot-source it: . (Join-Path $PSScriptRoot 'lock.ps1');  $lock = Enter-BridgeLock;  try { ... } finally { Exit-BridgeLock $lock }
function Enter-BridgeLock([int]$TimeoutSec = 1800) {
  $m = New-Object System.Threading.Mutex($false, 'Local\RocketLeagueUdkToolkitBridge')
  try {
    if (-not $m.WaitOne([TimeSpan]::FromSeconds(5))) {
      Write-Host 'Bridge busy (another agent/terminal is sending UDK commands); waiting...'
      if (-not $m.WaitOne([TimeSpan]::FromSeconds($TimeoutSec))) { throw "Bridge still busy after $TimeoutSec s." }
    }
  } catch [System.Threading.AbandonedMutexException] { }   # previous holder crashed: we own it now
  $m
}
function Exit-BridgeLock($m) { if ($m) { try { $m.ReleaseMutex() } catch {} ; $m.Dispose() } }
