# list, search and get on `rco map` JSON, with no rco code (card 1391).
#
# usage: rco map > map.json
#        pwsh map-lookup.ps1 list [KIND|PATH] map.json
#        pwsh map-lookup.ps1 search REGEX map.json
#        pwsh map-lookup.ps1 get NAME map.json
#
# Prints a JSON list of the map's node objects, the same list as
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

function Get-MapNodes($nodes, [string]$where) {
    foreach ($n in $nodes) {
        $here = if ($n.psobject.properties['path'] -and $n.path) { $n.path } else { $where }
        [pscustomobject]@{ node = $n; where = $here }
        if ($n.psobject.properties['children']) { Get-MapNodes $n.children $here }
    }
}

$pairs = @(foreach ($t in @($m.trees)) { if ($null -ne $t) { Get-MapNodes $t.nodes '' } })
$pairs += @(foreach ($f in @($m.parts)) { if ($null -ne $f) { Get-MapNodes $f.nodes $f.path } })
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
    'search' { $pairs | Where-Object { $_.node.name -cmatch $key -or ($_.node.module -and $_.node.module -cmatch $key) } }
    'get' { $pairs | Where-Object { $_.node.name -ceq $key -or ($_.node.module -and $_.node.module -ceq $key) } }
}
ConvertTo-Json -InputObject @($found | ForEach-Object { $_.node }) -depth 100 -compress
