#requires -Version 7.4
# 第三层，仅契约和集成测试。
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
        $env:GITHUB_EVENT_NAME -cne 'pull_request' -or $env:GITHUB_BASE_REF -cne 'main' -or
        $env:TEST_LAYER -cne 'main' -or !$env:GITHUB_STEP_SUMMARY
    )) { throw '此入口仅用于本地验证或指向 main 的 PR。' }

    # 隔离安装并核验工具链，按锁复现依赖。
    Invoke-Check 'toolchain' {
        $script:scratch = (New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ('zz-ci-' + [guid]::NewGuid().ToString('N')))).FullName
        Initialize-ProjectChecks
    }
    Invoke-Check 'contract' -Test {
        param($Report)
        Invoke-ProjectTests $Report @(
            'tests/test_contracts.py',
            'tests/contract/test_provider_baseline.py',
            'tests/contract/test_contract_diff.py',
            'tests/contract/test_planning.py',
            'tests/contract/test_wire_roundtrip.py',
            'tests/contract/test_provider_ports.py',
            'tests/contract/test_provider_transport.py',
            'tests/contract/test_scheduling.py',
            'tests/contract/test_artifact_pipeline.py',
            'tests/contract/test_desktop.py',
            'tests/contract/test_p6_local.py',
            'tests/contract/test_agent_contract.py',
            'tests/contract/test_contract_replay.py',
            'tests/contract/test_authorization_record.py',
            'tests/contract/test_sql_authorization.py',
            'tests/test_mcp_surface.py',
            'tests/test_async_provider.py',
            'tests/test_new_image_formats.py'
        )
    }
    Invoke-Check 'integration' -Test {
        param($Report)
        Invoke-ProjectTests $Report @(
            'tests/contract/test_sql_state.py',
            'tests/contract/test_network_policy.py',
            'tests/contract/test_v5_migration.py',
            'tests/test_shared_stdio_integration.py',
            'tests/test_shared_launch.py',
            'tests/test_async_recovery_integration.py',
            'tests/test_shared_queue_integration.py',
            'tests/test_private_runtime.py',
            'tests/test_discovery.py'
        )
    }
} finally {
    Pop-Location
    Remove-CheckEnvironment
}
