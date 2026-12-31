# CI uses a fresh runner. Local checks use a disposable environment, never the Host installation.
function Initialize-ProjectChecks {
    if (!$IsWindows) { throw 'Windows tests require Windows.' }
    $env:VIRTUAL_ENV = $null
    $env:PYTHONPATH = $null
    $env:PYTHONOPTIMIZE = $null
    $env:PYTEST_ADDOPTS = $null
    $env:ZHENZHEN_GPTIMAGEGEN_API_KEY = 'test-only'
    $env:ZHENZHEN_IMAGE_API_KEY = 'test-only'
    $env:PYTHONNOUSERSITE = '1'
    $env:PYTHONUTF8 = '1'
    if ((uv --version) -notmatch '^uv 0\.14\.0\b') { throw 'Require uv 0.14.0' }
    if ($env:GITHUB_ACTIONS -eq 'true') {
        $expected = Join-Path $env:RUNNER_TEMP 'project-tools\Scripts\uv.exe'
        $actual = [IO.Path]::GetFullPath((Get-Command uv).Source)
        if ($actual -ne [IO.Path]::GetFullPath($expected)) { throw "Unexpected uv at $actual" }
        uv python install 3.12.14
    }
    $base = [IO.Path]::GetFullPath((uv python find --system --managed-python --no-python-downloads 3.12.14))
    if (!$base.StartsWith([IO.Path]::GetFullPath((uv python dir)) + '\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected Python' }
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $scratch 'venv'
    uv sync --quiet --locked --no-python-downloads --python $base
    $script:python = Join-Path $env:UV_PROJECT_ENVIRONMENT 'Scripts/python.exe'
    & $python -I -c 'import sys,struct,pathlib,win32api,fastmcp; assert sys.version_info[:3]==(3,12,14) and struct.calcsize("P")==8 and pathlib.Path(sys.base_prefix).samefile(pathlib.Path(sys.argv[1]).parent) and pathlib.Path(sys.executable).samefile(sys.argv[2])' $base $python
    $env:PATH = "$(Split-Path $python);$env:PATH"
    if ((openspec --version) -ne '2.0.0') { throw 'Require OpenSpec 2.0.0' }
    openspec validate --specs --strict
    & "$PSScriptRoot/check-manual.ps1" -Python $python
    openspec validate --changes --strict
}

function Invoke-ProjectTests([string]$Report, [string[]]$Cases, [switch]$Owner) {
    [string[]]$runner = if ($Owner) { @('tests/run_windows_ci.py') } else { @('-m','pytest') }
    # POSIX chmod has no equivalent in the Windows ACL suite.
    $temp = Join-Path $scratch ([guid]::NewGuid().ToString())
    & $python @runner -q -p no:cacheprovider "--basetemp=$temp" "--junitxml=$Report" --deselect=tests/test_discovery.py::test_refuses_to_read_unprotected_file @Cases
}

function Remove-CheckEnvironment {
    $parent = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
    if ($scratch -and (Test-Path -LiteralPath $scratch)) {
        $item = Get-Item -LiteralPath $scratch
        if ($item.Parent.FullName -ne $parent -or $item.Name -notmatch '^zz-ci-[a-f0-9]{32}$' -or $item.LinkType) { throw 'Unexpected test directory' }
        Remove-Item -LiteralPath $item.FullName -Recurse -Force
    }
}
