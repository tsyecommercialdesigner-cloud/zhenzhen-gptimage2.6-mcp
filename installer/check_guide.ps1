# Run only against a locally built test executable and an isolated instance.
param([string]$Exe, [string]$Root, [string]$Version)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$assembly = [Reflection.Assembly]::LoadFile($Exe)
$guide = $assembly.GetType('EnvGuide', $true)
$launcher = $assembly.GetType('Launcher', $true)
$flags = [Reflection.BindingFlags]'NonPublic,Static'
function Assert-Result([bool]$Ok) {
    if (!$Ok) { throw "Guide check failed at $($MyInvocation.ScriptLineNumber)" }
}
$verified = $launcher.GetMethod('Verified', $flags)
Assert-Result ($verified.Invoke($null, @(0,'OK token install','token','install')))
Assert-Result (!$verified.Invoke($null, @(0,'OK wrong install','token','install')))
Assert-Result (!$verified.Invoke($null, @(1,'OK token install','token','install')))
foreach ($action in 'install','upgrade','repair','verify','uninstall','rollback') {
    $gate = $launcher.GetMethod('NeedsGuide', $flags)
    Assert-Result ($gate.Invoke($null,@($true,$true,$action)) -eq ($action -in 'install','upgrade'))
    Assert-Result (!$gate.Invoke($null,@($false,$true,$action)))
    Assert-Result (!$gate.Invoke($null,@($true,$false,$action)))
}
$path = Join-Path $Root '.env'
$prepare = $guide.GetMethod('Prepare', $flags)
$tryOpen = $guide.GetMethod('TryOpen', $flags)
$fail = [Action[Diagnostics.ProcessStartInfo]] { throw 'simulated failure' }
$dialog = $guide.GetMethod('Dialog', $flags)
$target = $guide.GetMethod('Target', $flags)
foreach ($index in 2,1,0,-1) {
    $form = $dialog.Invoke($null, @($Root,($index -eq 2),($index -eq -1)))
    try {
        $form.Opacity = 0
        $form.ShowInTaskbar = $false
        $buttons = $form.Controls[0].Controls[1].Controls
        Assert-Result ($buttons.Count -eq 3)
        $message = $form.Controls[0].Controls[0].Text
        Assert-Result ($message.Contains($Root) -and !$message.Contains('test-only'))
        Assert-Result ($message.Contains('检测到用户级') -eq ($index -eq 2))
        Assert-Result ($message.Contains('无法准备') -eq ($index -eq -1))
        $form.Add_Shown({
            if ($index -lt 0) { $form.Close() } else { $buttons[$index].PerformClick() }
        })
        $choice = $form.ShowDialog()
        Assert-Result ($choice.ToString() -eq @('OK','Yes','Cancel','Cancel')[$index])
        $request = $target.Invoke($null, @($Root,$choice))
        if ($index -eq 0) {
            Assert-Result ($request.FileName -eq (Join-Path ([Environment]::SystemDirectory) 'notepad.exe'))
            Assert-Result (!$request.UseShellExecute -and $request.Arguments -eq ('"'+$path+'"'))
        } elseif ($index -eq 1) {
            Assert-Result ($request.FileName -eq "https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/blob/v$Version/MANUAL.md")
        } else { Assert-Result ($null -eq $request) }
        Assert-Result ($tryOpen.Invoke($null,@($Root,$choice,$fail)) -eq ($choice -eq 'Cancel'))
    } finally { $form.Dispose() }
}
Assert-Result ($prepare.Invoke($null,@($Root)) -eq $path)
$acl = [IO.File]::GetAccessControl($path).GetSecurityDescriptorSddlForm("Access,Owner,Group")
$hash = (Get-FileHash -LiteralPath $path).Hash
$null = $prepare.Invoke($null,@($Root))
Assert-Result ((Get-FileHash -LiteralPath $path).Hash -eq $hash)
Assert-Result ([IO.File]::GetAccessControl($path).GetSecurityDescriptorSddlForm("Access,Owner,Group") -ceq $acl)
