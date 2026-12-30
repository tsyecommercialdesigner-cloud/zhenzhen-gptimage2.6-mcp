// Shared per-user entry installer. Include from a reviewed project script.
#if (Ver >> 8) != 0x070101
  #error This template targets Inno Setup 7.1.1
#endif
#ifndef EntryId
  #error Compile project.example.iss or the project entry script
#endif
#if TargetArch != "x64"
  #error Only native Windows x64 has been selected for this template
#endif
#if (EntryId == "") || (EntryName == "") || (EntryVersion == "")
  #error Missing entry identity
#endif
#define SafeChars "abcdefghijklmnopqrstuvwxyz0123456789-"
#define KeyText LowerCase(EntryId)
#define KeyIndex
#sub CheckKeyChar
  #if !Pos(Copy(KeyText, KeyIndex, 1), SafeChars)
    #error Use only ASCII letters, digits and hyphens in EntryId
  #endif
#endsub
#for {KeyIndex = 1; KeyIndex <= Len(KeyText); KeyIndex++} CheckKeyChar
#define VersionIndex
#sub CheckVersionChar
  #if !Pos(Copy(EntryVersion, VersionIndex, 1), "0123456789.")
    #error EntryVersion must use digits and dots
  #endif
#endsub
#for {VersionIndex = 1; VersionIndex <= Len(EntryVersion); VersionIndex++} CheckVersionChar
#ifdef DemoOnly
  #if (ProjectType != "demo") || (EntryId != "OpenSpec-Inno-Demo-bd728cea") || (EntryVersion != "0.0.1") || (EntryName != "OpenSpec Inno Demo")
    #error Demo identity is reserved
  #endif
  #if PayloadSource != (AddBackslash(SourcePath) + "project.example.iss")
    #error The demo can only install its own source text
  #endif
  #define InstalledFile "demo.txt"
  #define PayloadSHA256 GetSHA256OfFile(PayloadSource)
#else
  #if (ProjectType != "agent-skills") && (ProjectType != "mcp-server")
    #error Unsupported project type
  #endif
  #if (LowerCase(EntryId) == "openspec-inno-demo-bd728cea") || (EntryName == "OpenSpec Inno Demo")
    #error Replace demo identity before packaging
  #endif
  #if LowerCase(ExtractFileExt(PayloadSource)) != "exe"
    #error Expected a single maintenance executable
  #endif
  #ifndef PayloadSHA256
    #error Pin the reviewed maintenance entry SHA-256
  #endif
  #if LowerCase(GetSHA256OfFile(PayloadSource)) != LowerCase(PayloadSHA256)
    #error Maintenance entry digest mismatch
  #endif
  #define InstalledFile "maintenance.exe"
#endif

[Setup]
AppId={#EntryId}
AppName={#EntryName}
AppVersion={#EntryVersion}
SetupArchitecture=x64
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
PrivilegesRequired=lowest
SetupMutex=Local\{#EntryId}-setup
DefaultDirName={localappdata}\{#EntryId}
DisableDirPage=yes
UsePreviousAppDir=no
DisableProgramGroupPage=yes
CloseApplications=no
RestartApplications=no
WizardStyle=modern
OutputDir=output
OutputBaseFilename={#EntryId}-{#EntryVersion}-win-{#TargetArch}
#ifdef SigningProfile
SignTool={#SigningProfile}
SignedUninstaller=yes
#endif

[Languages]
Name: "zh"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Messages]
#ifdef DemoOnly
FinishedLabelNoIcons=示例文本已安装。未安装技能或服务器。
FinishedLabel=示例文本已安装。未安装技能或服务器。
#else
FinishedLabelNoIcons=维护入口已就绪。请打开维护程序完成业务操作并查看核验结果。
FinishedLabel=维护入口已就绪。请从开始菜单打开维护程序完成业务操作并查看核验结果。
#endif

[Files]
Source: "{#PayloadSource}"; DestDir: "{app}"; DestName: "{#InstalledFile}"; Flags: onlyifdoesntexist; AfterInstall: VerifyEntry

#ifndef DemoOnly
#ifdef StartMenuEntry
[Icons]
Name: "{userprograms}\{#EntryId}"; Filename: "{app}\{#InstalledFile}"; WorkingDir: "{app}"
#endif
#endif

[Code]
var
  EntryVerified: Boolean;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Target: String;
begin
  Target := ExpandConstant('{localappdata}\{#EntryId}');
  Result := '安装位置不匹配。请使用当前用户的默认位置。';
  if CompareText(ExpandConstant('{app}'), Target) <> 0 then Exit;
  Result := '已存在维护入口或同名文件。请检查现有安装，勿覆盖或删除。';
  if DirExists(Target) or FileExists(Target) or
     RegKeyExists(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#EntryId}_is1') then Exit;
#ifdef DemoOnly
  Result := '';
#else
#ifdef StartMenuEntry
  if FileExists(ExpandConstant('{userprograms}\{#EntryId}.lnk')) then Exit;
#endif
  Result := CheckEntryInstall(Target);
#endif
end;

procedure VerifyEntry;
begin
  if CompareText(GetSHA256OfFile(ExpandConstant('{app}\{#InstalledFile}')), '{#PayloadSHA256}') <> 0 then
    RaiseException('入口文件核验失败。请保留现场并联系维护者。');
  EntryVerified := True;
  Log('Entry payload verified. Business status not evaluated.');
end;

// A skipped file must not count as a successful deployment.
function GetCustomSetupExitCode(): Integer;
begin
  Result := 0;
  if not EntryVerified then Result := 20;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpFinished) and not EntryVerified then begin
    WizardForm.FinishedHeadingLabel.Caption := '维护入口未通过核验';
    WizardForm.FinishedLabel.Caption := '请勿使用。保留现场并联系维护者检查安装状态。';
  end;
end;

#ifndef DemoOnly
function InitializeUninstall(): Boolean;
begin
  Result := CanRemoveEntry(ExpandConstant('{app}'));
  if not Result then
    SuppressibleMsgBox('尚未确认可安全移除维护入口。请先检查业务安装与恢复材料。', mbError, MB_OK, IDOK);
end;
#endif
