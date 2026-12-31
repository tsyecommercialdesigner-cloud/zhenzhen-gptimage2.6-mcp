#requires -Version 7.4
# 第二层，仅单元和组件测试。
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))

function Write-CiNote([string]$Text) {
    Write-Host $Text
    if ($env:GITHUB_ACTIONS -eq 'true') {
        Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY -Value $Text -Encoding utf8
    }
}

function Invoke-Check([string]$Name, [scriptblock]$Action, [switch]$Test) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $report = Join-Path $root "junit-$([guid]::NewGuid()).xml"
    $result = '失败，退出码 1'
    $global:LASTEXITCODE = 0
    try {
        & $Action $report
        if ($LASTEXITCODE) { throw "命令退出码为 $LASTEXITCODE" }
        if ($Test) {
            # 默认使用本次生成的 JUnit XML。其他框架可换成等效的原生报告检查。
            $xml = [xml]::new()
            $reader = [Xml.XmlReader]::Create($report)
            try { $xml.Load($reader) } finally { $reader.Dispose() }
            $count = $xml.SelectNodes('/testsuite/testcase | /testsuites//testsuite/testcase').Count
            $invalid = $xml.SelectSingleNode('//failure | //error | //skipped | //*[@failures > 0 or @errors > 0 or @skipped > 0]')
            $incomplete = $xml.SelectSingleNode('//*[@tests and not(number(@tests) = count(.//testcase))]')
            if (!$count -or $invalid -or $incomplete) {
                throw "$Name 缺少实际用例或包含失败、错误、跳过。"
            }
            $result = "通过，$count 个用例，退出码 0"
        } else {
            $result = '通过，退出码 0'
        }
    } catch {
        if ($LASTEXITCODE) {
            $result = "失败，退出码 $LASTEXITCODE"
            exit $LASTEXITCODE
        }
        throw
    } finally {
        try { Write-CiNote ("- {0} · {1} · {2} ms" -f $Name, $result, $timer.ElapsedMilliseconds) }
        finally {
            if (Test-Path -LiteralPath $report -PathType Leaf) { Remove-Item -LiteralPath $report }
        }
    }
}

. "$PSScriptRoot/project.ps1"
$scratch = $null
Push-Location -LiteralPath $root
try {
    if ($env:GITHUB_ACTIONS -eq 'true' -and (
        $env:GITHUB_EVENT_NAME -cne 'pull_request' -or $env:GITHUB_BASE_REF -cne 'dev' -or
        $env:TEST_LAYER -cne 'dev' -or !$env:GITHUB_STEP_SUMMARY
    )) { throw '此入口仅用于本地验证或指向 dev 的 PR。' }

    # 只准备本层测试所需的环境。
    Invoke-Check 'prepare' {
        $script:scratch = (New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ('zz-ci-' + [guid]::NewGuid().ToString('N')))).FullName
        Initialize-ProjectChecks
    }
    Invoke-Check 'unit' -Test {
        param($Report)
        Invoke-ProjectTests $Report @(
            'tests/test_generation.py',
            'tests/unit/test_architecture.py',
            'tests/unit/test_maintenance.py',
            'tests/unit/test_router.py',
            'tests/unit/test_offline_collection.py',
            'tests/test_config.py',
            'tests/test_prompt_templates.py',
            'tests/test_ci_policy.py',
            'tests/test_retention_preview.py'
        )
    }
    Invoke-Check 'component' -Test {
        param($Report)
        Invoke-ProjectTests $Report @(
            'tests/test_database.py',
            'tests/test_repository_tasks.py',
            'tests/test_scheduler_engine.py',
            'tests/test_recovery_service.py',
            'tests/test_t8_star_provider.py',
            'tests/test_artifacts_storage.py'
        )
    }
} finally {
    Pop-Location
    Remove-CheckEnvironment
}
