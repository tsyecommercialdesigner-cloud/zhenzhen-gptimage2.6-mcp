#requires -Version 7.4
param([string]$Manual='MANUAL.md',[string]$Python='.venv/Scripts/python.exe')
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$text = Get-Content -LiteralPath $Manual -Raw -Encoding utf8
$blocks = [regex]::Matches($text,'(?ms)^```powershell\r?\n(.*?)^```\s*$')
if (!$blocks.Count) { throw 'Missing PowerShell examples' }
foreach ($block in $blocks) {
    $errors=$null
    $null=[Management.Automation.Language.Parser]::ParseInput($block.Groups[1].Value,[ref]$null,[ref]$errors)
    if ($errors) { throw "Invalid PowerShell example at offset $($block.Index)" }
}
& $Python -I -X utf8 "$PSScriptRoot/check_manual.py" $Manual
