# Reserve the UDK editor for a whole sequence of steps (load map -> import -> build paths -> save).
#   session.ps1 begin <Name> [-Map <MapName>]   reserve the editor; waits up to -WaitSec if another session holds it
#   session.ps1 end   <Name>                    release it (always do this when the sequence is finished)
#   session.ps1 status                          who holds it, which map, when it was last used
# While a session is active, every bridge command must carry the same name: -Session <Name> on udk.ps1, udksave.ps1,
# udkmove.ps1 and udkwin.ps1 click, or $env:RLUDK_SESSION. Other callers are refused, so they can't change the open map.
# A session that sends no command for 20 minutes expires (a crashed agent can't block the editor forever).
# With -Map, udksave.ps1 refuses to save under any other map name.
param([Parameter(Position = 0)][ValidateSet('begin', 'end', 'status')][string]$Action = 'status',
      [Parameter(Position = 1)][string]$Name, [string]$Map, [int]$WaitSec = 600, [switch]$Force)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lock.ps1')
if ($Action -ne 'status' -and -not ($Name -match '^[A-Za-z0-9_.-]+$')) { throw 'Give a session name (letters, digits, _ . -).' }
$deadline = (Get-Date).AddSeconds($WaitSec)
while ($true) {
  $lock = Enter-BridgeLock
  try {
    $s = Get-BridgeSession
    switch ($Action) {
      'status' { if ($s) { "Session '$($s.owner)' map=$($s.map) since $($s.started) last $($s.last)" } else { 'No active session: the editor is free.' }; return }
      'end' {
        if (-not $s) { 'No active session.'; return }
        if ($s.owner -ne $Name -and -not $Force) { throw "Session belongs to '$($s.owner)', not '$Name'." }
        Remove-Item $script:SessionFile -Force; "Session '$($s.owner)' ended."; return
      }
      'begin' {
        if (-not $s -or $s.owner -eq $Name -or $Force) {
          $now = (Get-Date).ToString('o')
          Save-BridgeSession ([pscustomobject]@{ owner = $Name; map = $Map; started = $now; last = $now })
          "Session '$Name' holds the editor" + $(if ($Map) { " (map $Map)" } else { '' }) + ". Pass -Session $Name to bridge commands; end it with: session.ps1 end $Name"
          return
        }
        if ((Get-Date) -ge $deadline) { throw "Editor still reserved by '$($s.owner)' (map $($s.map)) after $WaitSec s." }
        if (-not $said) { Write-Host "Editor reserved by '$($s.owner)' (map $($s.map)); waiting..."; $said = $true }
      }
    }
  } finally { Exit-BridgeLock $lock }
  Start-Sleep -Seconds 5
}
