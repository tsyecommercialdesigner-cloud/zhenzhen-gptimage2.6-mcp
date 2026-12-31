#requires -Version 7.4
# 第四层，仅从已核验候选的 release.yml 进入，不创建标签或发布。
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

function Get-PackageHashes {
    $files = @(Get-ChildItem -LiteralPath $env:RELEASE_DIR -Force)
    if (!$files.Count) { throw '没有可验收的发行物。' }
    foreach ($file in $files) {
        if ($file.PSIsContainer -or $file.LinkType -or !$file.Length -or
            $file.Name.StartsWith('.') -or $file.Name -eq 'SHA256SUMS') {
            throw '产物须为非空普通附件，SHA256SUMS 由工作流生成。'
        }
        "$((Get-FileHash -Algorithm SHA256 -LiteralPath $file.FullName).Hash)  $($file.Name)"
    }
}

. "$PSScriptRoot/project.ps1"
$scratch = $null
Push-Location -LiteralPath $root
try {
    # 授权、PR 资格和合并历史由上游工作流核验。这里防止本地误启动或检出漂移。
    if ($env:GITHUB_ACTIONS -cne 'true' -or $env:GITHUB_EVENT_NAME -cne 'workflow_dispatch' -or
        $env:GITHUB_REF -cne 'refs/heads/main' -or $env:GITHUB_JOB -cne 'verify' -or
        $env:GITHUB_WORKFLOW_REF -cne "$env:GITHUB_REPOSITORY/.github/workflows/release.yml@refs/heads/main" -or
        !$env:GITHUB_STEP_SUMMARY -or !$env:RUNNER_TEMP -or !$env:RELEASE_DIR) {
        throw '必须从 main 的受控发布验收工作流启动。'
    }
    Invoke-Check 'candidate' {
        $format = git rev-parse --show-object-format=storage
        $oid = switch -CaseSensitive ($format) {
            'sha1'   { '\A(?!0+\z)[0-9a-f]{40}\z' }
            'sha256' { '\A(?!0+\z)[0-9a-f]{64}\z' }
            default  { throw '未知的 Git 存储格式。' }
        }
        if ($env:RELEASE_TAG -cnotmatch '\Av[0-9]+\.[0-9]+\.[0-9]+\z' -or
            $env:QUALITY_RUN_ID -notmatch '\A[1-9][0-9]*\z' -or
            $env:GITHUB_SHA -cnotmatch $oid -or $env:TARGET_SHA -cnotmatch $oid -or
            $env:PR_BASE -cnotmatch $oid -or $env:PR_HEAD -cnotmatch $oid -or
            (git rev-parse HEAD) -cne $env:TARGET_SHA -or
            (git show -s --format=%P HEAD) -cne "$env:PR_BASE $env:PR_HEAD" -or
            (git rev-parse 'HEAD^{tree}') -cne (git rev-parse 'HEAD^2^{tree}')) {
            throw '候选版本、第三层记录或合并提交不匹配。'
        }
        git merge-base --is-ancestor HEAD $env:GITHUB_SHA
        $dir = Get-Item -LiteralPath $env:RELEASE_DIR -Force
        $expected = Join-Path $env:RUNNER_TEMP 'verified-release'
        if (!$dir.PSIsContainer -or $dir.LinkType -or $dir.FullName -ne [IO.Path]::GetFullPath($expected) -or
            (Get-ChildItem -LiteralPath $dir.FullName -Force)) {
            throw '工作流必须提供本次新建的空产物目录。'
        }
    }

    # 核对标签与源码版本，执行适用的静态、类型和安全检查。
    Invoke-Check 'preflight' {
        $script:scratch = (New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ('zz-ci-' + [guid]::NewGuid().ToString('N')))).FullName
        Initialize-ProjectChecks
        & $python -I scripts/ci/packages.py version $env:RELEASE_TAG
        uvx --from ruff==0.16.5 ruff format --check scripts/ci installer
        uvx --from ruff==0.16.5 ruff check scripts/ci installer
        uvx --from pyright==1.1.407 pyright --pythonpath $python scripts/ci installer
        & $python -m compileall -q src
        Invoke-Check 'default token ACL' -Test {
            param($Report)
            Invoke-ProjectTests $Report @('tests/test_private_runtime.py','tests/test_discovery.py')
        }
        $legacy = Join-Path $scratch 'legacy'
        New-Item -ItemType Directory -Path $legacy | Out-Null
        git archive --format=tar --output="$scratch/legacy.tar" f62b9760757247ec93b1f9d18bb431293bbeac77 src pyproject.toml uv.lock .python-version
        tar -xf "$scratch/legacy.tar" -C $legacy
        $env:ZHENZHEN_TEST_V012_INSTALL = $legacy
        $current = $env:UV_PROJECT_ENVIRONMENT
        try {
            $env:UV_PROJECT_ENVIRONMENT = Join-Path $legacy '.venv'
            uv sync --directory $legacy --locked --no-dev --no-python-downloads
        } finally { $env:UV_PROJECT_ENVIRONMENT = $current }
    }
    Invoke-Check 'build' {
        # 仅构建一次。将待验收的附件放入 $env:RELEASE_DIR，不写入测试报告。
        uv build --no-create-gitignore --out-dir $env:RELEASE_DIR
        & $python -I scripts/ci/packages.py inspect $env:RELEASE_DIR
        & $python -I installer/build.py $env:RELEASE_DIR
        & $python -I scripts/ci/packages.py delivery $env:RELEASE_DIR
    }
    $before = Get-PackageHashes
    Invoke-Check 'e2e' -Test {
        param($Report)
        # 对这批发行物实测用户流程，包括项目适用的安装、更新和恢复。
        Invoke-ProjectTests $Report @('installer/check_delivery.py','scripts/ci/package_e2e.py','tests/test_shared_install_upgrade.py','tests/test_local_end_to_end.py') -Owner
    }
    Invoke-Check 'regression' -Test {
        param($Report)
        # 独立发现全部用例，不复用 PR 的筛选条件。
        Invoke-ProjectTests $Report @('tests') -Owner
    }
    Invoke-Check 'verified files' {
        if (Compare-Object $before (Get-PackageHashes) -CaseSensitive) { throw '验收期间发行物发生变化。' }
    }
} finally {
    Pop-Location
    Remove-CheckEnvironment
}
