#requires -Version 7.4
# Read only. Paths in the record are repository-relative even after OpenSpec archive.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9-]*$')][string]$Change,
    [Parameter(Mandatory)][ValidateSet('acceptance','archive')][string]$Phase,
    [string]$ChangeDir
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
function Assert-Record([bool]$Valid, [string]$Message) {
    if (!$Valid) { throw $Message }
}
function Get-CheckedFile([string]$Relative) {
    Assert-Record ($Relative -cmatch '^[\w.-]+(/[\w.-]+)+$') '请使用仓库相对路径。'
    $path = $root
    foreach ($part in $Relative.Split('/')) {
        Assert-Record (!$part.EndsWith('.')) '禁止目录穿越或路径别名。'
        $path = Join-Path $path $part
        $item = Get-Item -Force -LiteralPath $path
        Assert-Record (!($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) '禁止链接和挂载点。'
    }
    Assert-Record (!$item.PSIsContainer -and $item.Length -gt 0) '文件为空或为目录。'
    return $path
}
function Get-Record([string]$Relative) {
    $text = Get-Content -LiteralPath (Get-CheckedFile $Relative) -Raw -Encoding utf8
    Assert-Record ($text -notmatch '(?i)Bearer\s+\S|"(authorization|api[-_]?key|access_token|cookie|password)"\s*:|https?://[^"\s]*\?|[a-z]:\\\\|\.local/') '发现疑似敏感内容，请先脱敏。'
    try {
        $object = $text | ConvertFrom-Json -AsHashtable -NoEnumerate
    } catch {
        throw '记录必须为合法 JSON，请在本地检查内容。'
    }
    Assert-Record ($object -is [Collections.IDictionary]) '记录必须是 JSON 对象。'
    return $object
}
function Assert-Fields($Object, [string[]]$Keys) {
    foreach ($key in $Keys) {
        Assert-Record ($Object[$key] -is [string] -and $Object[$key].Trim().Length -gt 0) "缺少字段 $key"
    }
}
if (!$ChangeDir) {
    $ChangeDir = "openspec/changes/$Change"
    if (!(Test-Path -LiteralPath (Join-Path $root $ChangeDir)) -and $Phase -eq 'archive') {
        $matchesFound = @(Get-ChildItem -LiteralPath (Join-Path $root 'openspec/changes/archive') -Directory |
            Where-Object Name -CMatch "^\d{4}-\d{2}-\d{2}-$Change$" )
        Assert-Record ($matchesFound.Count -eq 1) '无法唯一定位归档目录，请指定 -ChangeDir。'
        $ChangeDir = "openspec/changes/archive/$($matchesFound[0].Name)"
    }
}
$r = Get-Record "$ChangeDir/api-evidence.json"
Assert-Fields $r @('change','mode','conclusion','limitations')
Assert-Record ($r.change -ceq $Change) '变更编号不一致。'
Assert-Record ($r.mode -cin @('offline_only','reuse','observed','not_applicable')) '未知验收方式。'
Assert-Record ($r.packages -is [array]) 'packages 必须为数组。'
$real = $r.mode -cin @('observed','reuse')
Assert-Record ($real -eq ($r.packages.Count -gt 0)) '实测或复用必须列出证据，离线或无关变更不得登记实测。'
$seen = @{}
foreach ($pack in $r.packages) {
    Assert-Fields $pack @('provider','series','baseline','run','feedback')
    Assert-Record ($pack.provider -cmatch '^[\w-]+$' -and $pack.series -cmatch '^[\w.-]+$') '包名称无效。'
    $dir = "refs/api-contracts/$($pack.provider)/$($pack.series)"
    foreach ($flag in 'legacy','protocol') {
        Assert-Record (!$pack.Contains($flag) -or $pack[$flag] -is [bool]) '包标记必须使用布尔值。'
    }
    if ($pack.legacy -eq $true) {
        $dir = "refs/api-contracts/$($pack.series)"
        Assert-Fields $pack @('legacy_reason')
    } else {
        $manifest = Get-Content -LiteralPath (Get-CheckedFile "$dir/manifest.yaml") -Raw
        $file = if ($pack.protocol -eq $true) { 'contract.py' } else { 'openapi.yaml' }
        $null = Get-CheckedFile "$dir/$file"
    }
    $summary = Get-Content -LiteralPath (Get-CheckedFile "$dir/VERIFIED-CONTRACT.md") -Raw
    Assert-Record ($pack.cases -is [array] -and $pack.cases.Count -gt 0) '必须列出案例。'
    foreach ($id in $pack.cases) {
        Assert-Record ($id -is [string] -and $id -cmatch '^[\w][\w.-]*$') '案例编号无效。'
        $file = "examples/$($id.ToLowerInvariant()).json"
        $case = Get-Record "$dir/$file"
        Assert-Record (!$seen["$dir/$file"] -and $case.case -ceq $id -and $case.provider -ceq $pack.provider) '案例重复或来源不一致。'
        $seen["$dir/$file"] = $true
        Assert-Record ($summary.Contains("]($file)")) 'VERIFIED-CONTRACT.md 未引用案例。'
        Assert-Record ($case.request_source -cin @('wire','request_data','snapshot_reconstruction','not_captured')) '请求来源不明或为演示案例。'
        $stages = @('upload','estimate','submit','query','stream','download','call') | Where-Object { $case[$_] }
        Assert-Record (@($stages).Count -gt 0) '未保留调用阶段。'
        Assert-Record (!$case.synthetic) '不得将合成数据登记为实测。'
        if (!$pack.legacy) {
            Assert-Record ($manifest.Contains($file)) '清单未登记案例路径。'
            Assert-Record ($case.outcome -cin @('success','rejected','failed','partial','unknown','estimate_only','estimate_unavailable')) '缺少有效的实测结论。'
            Assert-Fields $case.verification @('notes')
            Assert-Fields $case @('source','channel','outcome')
            Assert-Record ($case.verified_at -is [datetime] -or
                ($case.verified_at -is [string] -and $case.verified_at -match '^\d{4}-\d{2}-\d{2}($|T)')) '缺少实测日期。'
            Assert-Record ($case.series -ceq $pack.series -and $case.synthetic -is [bool]) '案例缺少正式包标记或系列不一致。'
        }
    }
    switch -CaseSensitive ($pack.feedback) {
        'pending' {
            if ($Phase -eq 'archive') { Assert-Fields $pack @('owner','follow_up','reason') }
        }
        'local_only' { Assert-Fields $pack @('reason') }
        'submitted' { Assert-Fields $pack @('reference') }
        'incorporated' {
            Assert-Fields $pack @('revision')
            Assert-Record ($pack.revision -cmatch '^[a-f0-9]{40}$') '请记录已核对的中央 main 完整提交。'
        }
        default { throw '缺少有效的回流处置。' }
    }
}
if ($real) {
    Assert-Record ($r.redaction_reviewed -is [bool] -and $r.redaction_reviewed) '缺少逐项脱敏复核。'
}
Write-Output "$Change $Phase OK ($($r.mode), $($seen.Count) cases)"
