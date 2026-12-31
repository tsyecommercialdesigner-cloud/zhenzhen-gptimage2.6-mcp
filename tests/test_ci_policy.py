"""Exercise release verification decisions without calling GitHub."""
import json
import io
import zipfile
import runpy
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / '.github/scripts/verify_merge.py'

@pytest.mark.parametrize(('mode', 'expected'), [
    ('verified', 'reuse=true'),
    ('tree_mismatch', 'reuse=false'),
    ('no_artifact', 'reuse=false'),
    ('api_error', 'reuse=false'),
    ('wrong_base', 'reuse=false'),
])
def test_merge_reuse_requires_exact_evidence(monkeypatch, tmp_path, mode, expected):
    output = tmp_path / 'out'
    monkeypatch.setenv('GITHUB_OUTPUT', str(output))
    monkeypatch.setenv('GITHUB_REPOSITORY', 'owner/repo')
    monkeypatch.setenv('GITHUB_SHA', 'merged')
    pr = {'number': 12, 'merged_at': '2026-01-02T00:00:00Z', 'merge_commit_sha': 'merged',
          'base': {'ref': 'main', 'sha': 'old' if mode == 'wrong_base' else 'base'},
          'head': {'ref': 'dev', 'sha': 'head'}}
    def fake(cmd, **kwargs):
        if cmd[:2] == ['git', 'rev-list']:
            return 'merged base head\n'
        if cmd[:2] == ['git', 'merge-tree']:
            return 'candidate-tree\n'
        if cmd[:2] == ['git', 'rev-parse']:
            return ('different' if mode == 'tree_mismatch' else 'candidate-tree') + '\n'
        if cmd[:2] == ['gh', 'api']:
            if mode == 'api_error':
                raise subprocess.CalledProcessError(1, cmd)
            endpoint = cmd[-1]
            if endpoint.endswith('/pulls'):
                return json.dumps([pr])
            if endpoint.endswith('/zip'):
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, 'w') as archive:
                    archive.writestr('candidate-tree.txt', 'candidate-tree')
                return buf.getvalue()
            if '/artifacts' in endpoint:
                return json.dumps({'artifacts': [] if mode == 'no_artifact' else [{'id': 9, 'name': 'release-candidate-12', 'expired': False}]})
            return json.dumps({'workflow_runs': [{'id': 7, 'head_sha': 'head', 'conclusion': 'success', 'event': 'pull_request', 'run_started_at': '2026-01-01T00:00:00Z'}]})
        raise AssertionError(cmd)
    monkeypatch.setattr(subprocess, 'check_output', fake)
    runpy.run_path(str(SCRIPT))
    assert expected in output.read_text(encoding='utf-8')

CLASSIFIER = Path(__file__).parents[1] / '.github/scripts/classify_changes.py'

@pytest.mark.parametrize(('files', 'patch', 'expected'), [
    ('README.md\n', '+ordinary documentation\n', 'docs_only=true'),
    ('src/module.py\n', '+x = 1\n', 'docs_only=false'),
])
def test_change_classification(monkeypatch, tmp_path, files, patch, expected):
    output = tmp_path / 'out'
    monkeypatch.setenv('GITHUB_OUTPUT', str(output))
    monkeypatch.setenv('BASE_SHA', 'base')
    monkeypatch.setenv('HEAD_SHA', 'head')
    monkeypatch.chdir(tmp_path)
    def fake(cmd, **kwargs):
        return files if '--name-only' in cmd else patch
    monkeypatch.setattr(subprocess, 'check_output', fake)
    runpy.run_path(str(CLASSIFIER))
    assert expected in output.read_text(encoding='utf-8')

def test_credential_scan_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setenv('GITHUB_OUTPUT', str(tmp_path / 'out'))
    monkeypatch.setenv('BASE_SHA', 'base')
    monkeypatch.setenv('HEAD_SHA', 'head')
    def fake(cmd, **kwargs):
        return 'notes.md\n' if '--name-only' in cmd else '+Authorization: Bearer sk-' + 'x' * 20
    monkeypatch.setattr(subprocess, 'check_output', fake)
    with pytest.raises(SystemExit, match='Potential credential'):
        runpy.run_path(str(CLASSIFIER))

def test_current_workflow_and_rule_boundaries():
    import yaml
    root = SCRIPT.parents[2]
    workflows = root / '.github/workflows'
    ci, release = (yaml.load((workflows / name).read_text('utf-8'), Loader=yaml.BaseLoader)
                   for name in ('ci.yml', 'release.yml'))
    assert list(ci['on']) == ['pull_request']
    assert set(ci['on']['pull_request']['branches']) == {'dev', 'main'}
    assert list(release['on']) == ['workflow_dispatch']
    assert [job['name'] for job in ci['jobs'].values()] == ['quality']
    assert [job['name'] for job in release['jobs'].values()] == ['release-quality']
    for workflow in (ci, release):
        assert set(workflow['permissions'].values()) == {'read'}
    for branch in ('dev', 'main'):
        ruleset = json.loads((root / f'.github/rulesets/{branch}.json').read_text('utf8'))
        assert ruleset['conditions']['ref_name'] == {'include': [f'refs/heads/{branch}'], 'exclude': []}
        assert ruleset['enforcement'] == 'active' and ruleset['bypass_actors'] == []
        rules = {r['type']: r.get('parameters') for r in ruleset['rules']}
        assert {'deletion', 'non_fast_forward', 'pull_request'} <= rules.keys()
        checks = rules['required_status_checks']
        assert checks['strict_required_status_checks_policy'] is True
        assert checks['required_status_checks'] == [{'context': 'quality', 'integration_id': 15368}]
    for script in ('dev', 'main', 'release'):
        assert '_NOT_CONFIGURED' not in (root / f'scripts/ci/{script}.ps1').read_text('utf8')


def test_candidate_evidence_matches_release_reader():
    import yaml
    workflows = SCRIPT.parents[1] / 'workflows'
    ci = yaml.load((workflows / 'ci.yml').read_text('utf8'), Loader=yaml.BaseLoader)
    reader = (workflows / 'release.yml').read_text('utf8')
    steps = ci['jobs']['gate']['steps']
    names = [step.get('name') for step in steps]
    required = ['Verify candidate and select test layer', 'Preserve third-layer candidate', 'Run selected PR tests']
    assert all(names.count(name) == 1 for name in required)
    assert [name for name in names if name in required] == required
    assert ','.join(f"'{name}'" for name in required) in reader
    assert 'pr-candidate-v1' in reader
    assert 'pr-candidate-v1' in steps[names.index(required[0])]['run']
    assert steps[names.index(required[1])]['with']['path'].endswith('/candidate.json')

def test_powershell_test_runner_preserves_arguments():
    script = """
    $ErrorActionPreference = 'Stop'
    . ./scripts/ci/project.ps1
    $scratch = $env:TEMP
    $python = { ConvertTo-Json -InputObject $args -Compress }
    foreach ($owner in $false, $true) {
        Invoke-ProjectTests 'report.xml' @('first.py', 'second.py') -Owner:$owner
    }
    """
    output = subprocess.check_output(
        ['pwsh', '-NoProfile', '-NonInteractive', '-Command', script],
        cwd=Path(__file__).resolve().parents[1],
        text=True,
    )
    normal, owner = map(json.loads, output.splitlines())
    assert normal[:3] == ['-m', 'pytest', '-q']
    assert owner[:2] == ['tests/run_windows_ci.py', '-q']
    for args in (normal, owner):
        assert args[-2:] == ['first.py', 'second.py']
