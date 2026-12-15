# Move (or rotate/rescale) ONE placed actor in the open UDK map, in seconds. No re-paste of the level, no lighting.
#   udkmove.ps1 -Name TestRing1 -Location "0,-3000,1700"      absolute (quote the numbers)
#   udkmove.ps1 -Name TestRing1 -Delta "0,0,200"            relative
#   udkmove.ps1 -Name TestRing1 -Yaw 0   /  -Scale 1.5
# How: ACTOR SELECT NAME= -> EDIT COPY (exact T3D of that actor) -> edit text -> ACTOR DELETE -> EDIT PASTE.
# UDK 2015 has no "move actor" console command, so this is the fastest exact way. Prints the actor's (possibly new) name.
param([Parameter(Mandatory)][string]$Name, [string]$Location, [string]$Delta, [Nullable[int]]$Yaw, [Nullable[int]]$Pitch, [Nullable[double]]$Scale)
$ErrorActionPreference = 'Stop'
$u = Join-Path $PSScriptRoot 'udk.ps1'
. (Join-Path $PSScriptRoot 'lock.ps1')
$lock = Enter-BridgeLock
try {
$t0 = Get-Date
# your clipboard is yours: save it and put it back afterwards (this tool has to use copy/paste)
$userClip = try { Get-Clipboard -Raw -ErrorAction Stop } catch { $null }
& $u 'ACTOR SELECT NONE' | Out-Null
& $u "ACTOR SELECT NAME=$Name" | Out-Null
Set-Clipboard -Value 'EMPTY'
& $u 'EDIT COPY' | Out-Null
$t3d = Get-Clipboard -Raw
$n = [regex]::Matches($t3d, 'Begin Actor Class=\w+ Name=(\w+)')
if ($n.Count -ne 1) { throw "Expected 1 actor named '$Name', got $($n.Count)." }
$m = [regex]::Match($t3d, '(\r?\n\s*)Location=\(X=([-\d.]+),Y=([-\d.]+),Z=([-\d.]+)\)')
$x = [double]$m.Groups[2].Value; $y = [double]$m.Groups[3].Value; $z = [double]$m.Groups[4].Value
function V3($s) { $v = @($s -split '[,\s]+' | Where-Object { $_ -ne '' } | ForEach-Object { [double]::Parse($_, [Globalization.CultureInfo]::InvariantCulture) }); if ($v.Count -ne 3) { throw "Need 3 numbers, got '$s'" }; ,$v }
if ($Location) { $v = V3 $Location; $x, $y, $z = $v }
if ($Delta) { $v = V3 $Delta; $x += $v[0]; $y += $v[1]; $z += $v[2] }
$inv = [Globalization.CultureInfo]::InvariantCulture
$t3d = $t3d.Remove($m.Index, $m.Length).Insert($m.Index, $m.Groups[1].Value + [string]::Format($inv, 'Location=(X={0:F6},Y={1:F6},Z={2:F6})', $x, $y, $z))
if ($null -ne $Yaw -or $null -ne $Pitch) {
  $r = [regex]::Match($t3d, 'Rotation=\(Pitch=(-?\d+),Yaw=(-?\d+),Roll=(-?\d+)\)')
  $p = if ($null -ne $Pitch) { $Pitch } elseif ($r.Success) { $r.Groups[1].Value } else { 0 }
  $yw = if ($null -ne $Yaw) { $Yaw } elseif ($r.Success) { $r.Groups[2].Value } else { 0 }
  $rl = if ($r.Success) { $r.Groups[3].Value } else { 0 }
  $new = "Rotation=(Pitch=$p,Yaw=$yw,Roll=$rl)"
  if ($r.Success) { $t3d = $t3d.Remove($r.Index, $r.Length).Insert($r.Index, $new) } else { $t3d = $t3d.Insert($m.Index, $m.Groups[1].Value + $new) }
}
if ($null -ne $Scale) {
  $t3d = [regex]::Replace($t3d, '(\r?\n\s*)DrawScale=[-\d.]+', '')
  $t3d = $t3d.Insert($m.Index, $m.Groups[1].Value + ('DrawScale={0}' -f $Scale.ToString($inv)))
}
& $u 'ACTOR DELETE' | Out-Null
Set-Clipboard -Value $t3d
& $u 'EDIT PASTE' | Out-Null
Set-Clipboard -Value 'EMPTY'
& $u 'EDIT COPY' | Out-Null        # pasted actor is selected: read back its name + location
$cb = Get-Clipboard -Raw
& $u 'ACTOR SELECT NONE' | Out-Null
$nn = [regex]::Match($cb, 'Begin Actor Class=\w+ Name=(\w+)').Groups[1].Value
$nl = [regex]::Match($cb, '\n\s*Location=\(([^)]*)\)').Groups[1].Value
"moved $Name -> $nn at ($nl) in $([math]::Round(((Get-Date) - $t0).TotalSeconds, 1)) s"
if ($null -ne $userClip) { Set-Clipboard -Value $userClip } else { Set-Clipboard -Value $null }
} finally { Exit-BridgeLock $lock }
