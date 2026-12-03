# list, search and get on `rco map` JSON, with no rco code (card 1391).
#
# usage: rco map > map.json
#        pwsh map-lookup.ps1 list [KIND|PATH] map.json
#        pwsh map-lookup.ps1 search REGEX map.json
#        pwsh map-lookup.ps1 get NAME map.json
#
# Prints a JSON list of the map's node objects, each with its file as
# path when it has none and its module when the map left it out (a node
# leaves it out when it equals its parent's; a top node's parent is its
# tree), the same list as
# `rco map --list`, `--search` or `--get`. Nodes are walked depth first
# over trees[].nodes[], then parts[].nodes[], and their children. get is always a list: names
# collide. Without the script: $map = Get-Content map.json -Raw | ConvertFrom-Json
param(
    [parameter(mandatory = $true, position = 0)][validateset('list', 'search', 'get')][string]$op,
    [parameter(position = 1)][string]$key = '',
    [parameter(position = 2)][string]$file = ''
)
$ErrorActionPreference = 'stop'
if ($op -eq 'list' -and $file -eq '' -and $key -ne '' -and (Test-Path -LiteralPath $key -PathType leaf)) {
    $file = $key; $key = ''  # list with only the file
}
if ($op -ne 'list' -and $key -eq '') { Write-Error "$op needs an argument"; exit 2 }
$text = if ($file -ne '') { Get-Content -LiteralPath $file -Raw } else { [console]::in.ReadToEnd() }
$m = $text | ConvertFrom-Json

function Get-MapNodes($nodes, [string]$where, [string]$inherited) {
    foreach ($n in $nodes) {
        $here = if ($n.psobject.properties['path'] -and $n.path) { $n.path } else { $where }
        $mod = if ($n.psobject.properties['module']) { [string]$n.module } else { $inherited }
        [pscustomobject]@{ node = $n; where = $here; module = $mod }
        if ($n.psobject.properties['children']) { Get-MapNodes $n.children $here $mod }
    }
}

$pairs = @(foreach ($t in @($m.trees)) { if ($null -ne $t) { Get-MapNodes $t.nodes '' ([string]$t.module) } })
$pairs += @(foreach ($f in @($m.parts)) { if ($null -ne $f) { Get-MapNodes $f.nodes $f.path '' } })
$found = switch ($op) {
    'list' {
        if ($key -eq '') { $pairs }
        elseif (@($pairs | Where-Object { $_.node.kind -ceq $key }).Count -gt 0) {
            $pairs | Where-Object { $_.node.kind -ceq $key }
        } else {
            $d = $key.TrimEnd('/') + '/'
            $pairs | Where-Object { $_.where -ceq $key -or $_.where.StartsWith($d, [stringcomparison]::ordinal) }
        }
    }
    'search' { $pairs | Where-Object { $_.node.name -cmatch $key -or ($_.module -and $_.module -cmatch $key) } }
    'get' { $pairs | Where-Object { $_.node.name -ceq $key -or ($_.module -and $_.module -ceq $key) } }
}
# each node with its file as path and its module as module when it has none (cards 1409, 1392); a copy, so the map is unchanged
$out = @($found | ForEach-Object {
    $n = $_.node
    $needPath = -not ($n.psobject.properties['path'] -and $n.path) -and $_.where -ne ''
    $needModule = -not $n.psobject.properties['module'] -and $_.module -ne ''
    if ($needPath -or $needModule) {
        # Add-Member is the cmdlet; mid-line Member is an ordinary word
        $c = $n.psobject.Copy()
        if ($needPath) { $c | Add-Member -NotePropertyName path -NotePropertyValue $_.where -Force }
        if ($needModule) { $c | Add-Member -NotePropertyName module -NotePropertyValue $_.module -Force }
        $c
    } else { $n }
})
ConvertTo-Json -InputObject $out -depth 100 -compress
