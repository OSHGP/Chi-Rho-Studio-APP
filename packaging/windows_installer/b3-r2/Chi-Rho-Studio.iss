; CRS 0.16.0-b.3 installer candidate B3-R2. TEST ONLY until accepted.
; The complete, verified original portable ZIP is extracted to payload\.
; AppId is stable for this proposed installer family. Do not change after acceptance.
[Setup]
AppId={{13F4B3F9-38F7-4575-90CA-5F9ABA552404}
AppName=Chi Rho Studio
AppVersion=0.16.0-b.3
AppPublisher=OSHGP
AppPublisherURL=https://github.com/OSHGP/Chi-Rho-Studio-APP
AppSupportURL=https://github.com/OSHGP/Chi-Rho-Studio-APP/issues
DefaultDirName={localappdata}\Programs\Chi-Rho-Studio
DisableDirPage=yes
UsePreviousAppDir=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0
SetupIconFile=CRS-Installer.ico
UninstallDisplayIcon={app}\ChiRhoStudio.exe
OutputDir=output
OutputBaseFilename=Chi-Rho-Studio-0.16.0-b.3-Windows-x64-Setup
VersionInfoVersion=0.16.0.3
VersionInfoCompany=OSHGP
VersionInfoDescription=Chi Rho Studio Setup
VersionInfoProductName=Chi Rho Studio
VersionInfoTextVersion=0.16.0-b.3
VersionInfoProductTextVersion=0.16.0-b.3
VersionInfoCopyright=Copyright (c) 2026 OSHGP and contributors
VersionInfoOriginalFileName=Chi-Rho-Studio-0.16.0-b.3-Windows-x64-Setup.exe
Compression=lzma2
SolidCompression=yes
SetupLogging=yes
CloseApplications=yes
RestartApplications=no
ChangesAssociations=yes

[Files]
Source: "payload\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

Source: "CRS-ServicePlan.ico"; DestDir: "{app}\installer-icons"; Flags: ignoreversion
Source: "CRS-Package.ico"; DestDir: "{app}\installer-icons"; Flags: ignoreversion
Source: "CRS-Package-Purple.ico"; DestDir: "{app}\installer-icons"; Flags: ignoreversion
Source: "CRS-Package-Teal.ico"; DestDir: "{app}\installer-icons"; Flags: ignoreversion

[Registry]
Root: HKCU; Subkey: "Software\Classes\.chirho"; ValueType: string; ValueName: ""; ValueData: "OSHGP.CRS.ServicePlan"; Flags: createvalueifdoesntexist; Check: CanClaimExtension('.chirho', 'OSHGP.CRS.ServicePlan')
Root: HKCU; Subkey: "Software\Classes\.chirho\OpenWithProgids"; ValueType: string; ValueName: "OSHGP.CRS.ServicePlan"; ValueData: ""; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\.chirho-background"; ValueType: string; ValueName: ""; ValueData: "OSHGP.CRS.Background"; Flags: createvalueifdoesntexist; Check: CanClaimExtension('.chirho-background', 'OSHGP.CRS.Background')
Root: HKCU; Subkey: "Software\Classes\.chirho-card"; ValueType: string; ValueName: ""; ValueData: "OSHGP.CRS.Card"; Flags: createvalueifdoesntexist; Check: CanClaimExtension('.chirho-card', 'OSHGP.CRS.Card')
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.ServicePlan"; ValueType: string; ValueName: ""; ValueData: "Chi Rho Studio Service Plan"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.ServicePlan\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\installer-icons\CRS-ServicePlan.ico,0"
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.Background"; ValueType: string; ValueName: ""; ValueData: "Chi Rho Studio Background Package"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.Background\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\installer-icons\CRS-Package-Teal.ico,0"
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.Card"; ValueType: string; ValueName: ""; ValueData: "Chi Rho Studio Card Package"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.Card\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\installer-icons\CRS-Package-Teal.ico,0"
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.ServicePlan\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ChiRhoStudio.exe"" ""%1"""

Root: HKCU; Subkey: "Software\Classes\.chirho-hymnal"; ValueType: string; ValueName: ""; ValueData: "OSHGP.CRS.Hymnal"; Flags: createvalueifdoesntexist; Check: CanClaimExtension('.chirho-hymnal', 'OSHGP.CRS.Hymnal')
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.Hymnal"; ValueType: string; ValueName: ""; ValueData: "Chi Rho Studio Hymnal Package"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.Hymnal\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\installer-icons\CRS-Package-Purple.ico,0"

Root: HKCU; Subkey: "Software\Classes\.chirho-html"; ValueType: string; ValueName: ""; ValueData: "OSHGP.CRS.HTML"; Flags: createvalueifdoesntexist; Check: CanClaimExtension('.chirho-html', 'OSHGP.CRS.HTML')
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.HTML"; ValueType: string; ValueName: ""; ValueData: "Chi Rho Studio HTML Media Package"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.HTML\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\installer-icons\CRS-Package.ico,0"

Root: HKCU; Subkey: "Software\Classes\.chirho-bcc"; ValueType: string; ValueName: ""; ValueData: "OSHGP.CRS.BCC"; Flags: createvalueifdoesntexist; Check: CanClaimExtension('.chirho-bcc', 'OSHGP.CRS.BCC')
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.BCC"; ValueType: string; ValueName: ""; ValueData: "Chi Rho Studio Background & Card Collection"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\OSHGP.CRS.BCC\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\installer-icons\CRS-Package-Teal.ico,0"

[Icons]
Name: "{userprograms}\Chi Rho Studio"; Filename: "{app}\ChiRhoStudio.exe"; WorkingDir: "{app}"

; Only CRS Quick Setup owns the desktop shortcut and workspace selection.
; Never remove the application tree recursively on upgrade or uninstall.
[Run]
Filename: "{app}\ChiRhoStudio.exe"; WorkingDir: "{app}"; Description: "Launch Chi Rho Studio"; Flags: postinstall nowait skipifsilent runasoriginaluser; Check: CanLaunchCRS

[Messages]
AboutSetupMenuItem=&About Chi Rho Studio Setup...
AboutSetupTitle=About Chi Rho Studio Setup
AboutSetupNote=Chi Rho Studio 0.16.0-b.3%nOSHGP (Open Source Home Grown Projects)%nApplication license: MPL 2.0%nhttps://github.com/OSHGP/Chi-Rho-Studio-APP%n%nInstaller created with Inno Setup.

[Code]
const
  CRSVersion = '0.16.0-b.3';
  CRSUninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{13F4B3F9-38F7-4575-90CA-5F9ABA552404}_is1';
  RuntimeKey = 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64';
  { Microsoft.VCRedist.2015+.x64 14.52.37029.0 (see README for provenance).
    Keep the immutable URL and the expected digest paired. }
  RuntimeURL = 'https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe';
  RuntimeSHA256 = '9c02c9ed120f671b900e6b9471d890e3b2414117a7e53f4ae2e855466fa2b7c9';
  RuntimeFile = 'VC_redist.x64.exe';
  ManualURL = 'https://aka.ms/vc14/vc_redist.x64.exe';
  ReadOnlyDenyWrite = 32;  { Delphi fmOpenRead or fmShareDenyWrite }
  BlankLine = #13#10#13#10;
  RuntimeName = 'Microsoft Visual C++ v14 Redistributable (x64)';
  RuntimeHelp = 'You can also install the Microsoft x64 runtime separately from ';

var
  RuntimeDownload: TDownloadWizardPage;
  RuntimeProgress: TOutputMarqueeProgressWizardPage;
  RuntimeRestartPending: Boolean;
  MaintenancePage: TInputOptionWizardPage;
  RemovalPage: TOutputMsgMemoWizardPage;
  RemovalInProgress, QuickSetupRequested: Boolean;
  RemovalFolderButton: TNewButton;
  ExistingInstalled, CanRemove, MaintenanceExit: Boolean;
  InstalledVersion: String;
  VersionRelation: Integer;

function HasRequiredRuntime: Boolean;
var
  Installed, Major, Minor, Bld, Rbld: Cardinal;
begin
  Result := False;
  if not RegQueryDWordValue(HKLM64, RuntimeKey, 'Installed', Installed) then Exit;
  if Installed <> 1 then Exit;
  if not RegQueryDWordValue(HKLM64, RuntimeKey, 'Major', Major) then Exit;
  if not RegQueryDWordValue(HKLM64, RuntimeKey, 'Minor', Minor) then Exit;
  if not RegQueryDWordValue(HKLM64, RuntimeKey, 'Bld', Bld) then Exit;
  if not RegQueryDWordValue(HKLM64, RuntimeKey, 'Rbld', Rbld) then Exit;
  Log(Format('Detected VC++ x64 runtime: %d.%d.%d.%d', [Major, Minor, Bld, Rbld]));
  { Minimum 14.44.35211.0. The revision is unsigned, so 0 is the lower bound. }
  Result := (Major > 14) or ((Major = 14) and
    ((Minor > 44) or ((Minor = 44) and (Bld >= 35211))));
end;

function ReadVersionNumber(const S: String; var P, N: Integer): Boolean;
begin
  N := 0;
  Result := False;
  if P > Length(S) then Exit;
  if (S[P] < '0') or (S[P] > '9') then Exit;
  while P <= Length(S) do
  begin
    if (S[P] < '0') or (S[P] > '9') then Break;
    if N > 99999 then Exit;
    N := N * 10 + Ord(S[P]) - Ord('0');
    P := P + 1;
  end;
  Result := True;
end;

function ParseCRSVersion(const S: String; var A, B, C, Stage, Sequence: Integer): Boolean;
var
  P: Integer;
  Tag: String;
begin
  Result := False;
  P := 1;
  if not ReadVersionNumber(S, P, A) then Exit;
  if Copy(S, P, 1) <> '.' then Exit;
  P := P + 1;
  if not ReadVersionNumber(S, P, B) then Exit;
  if Copy(S, P, 1) <> '.' then Exit;
  P := P + 1;
  if not ReadVersionNumber(S, P, C) then Exit;
  Stage := 3;
  Sequence := 0;
  if P > Length(S) then
  begin
    Result := True;
    Exit;
  end;
  if Copy(S, P, 1) <> '-' then Exit;
  P := P + 1;
  Tag := '';
  while P <= Length(S) do
  begin
    if S[P] = '.' then Break;
    Tag := Tag + S[P];
    P := P + 1;
  end;
  if Tag = 'a' then Stage := 0
  else if Tag = 'b' then Stage := 1
  else if Tag = 'rc' then Stage := 2
  else Exit;
  if Copy(S, P, 1) <> '.' then Exit;
  P := P + 1;
  if not ReadVersionNumber(S, P, Sequence) then Exit;
  Result := P > Length(S);
end;

function CompareInstalledVersion(const S: String): Integer;
var
  A, B, C, Stage, Sequence: Integer;
  X, Y, Z, ReleaseStage, ReleaseSequence: Integer;
begin
  { -1 older, 0 same, 1 newer, 2 unrecognized. Unknown versions are protected. }
  Result := 2;
  if not ParseCRSVersion(S, A, B, C, Stage, Sequence) then Exit;
  if not ParseCRSVersion(CRSVersion, X, Y, Z, ReleaseStage, ReleaseSequence) then Exit;
  Result := 0;
  if A <> X then
  begin
    if A < X then Result := -1 else Result := 1;
  end
  else if B <> Y then
  begin
    if B < Y then Result := -1 else Result := 1;
  end
  else if C <> Z then
  begin
    if C < Z then Result := -1 else Result := 1;
  end
  else if Stage <> ReleaseStage then
  begin
    if Stage < ReleaseStage then Result := -1 else Result := 1;
  end
  else if Sequence <> ReleaseSequence then
  begin
    if Sequence < ReleaseSequence then Result := -1 else Result := 1;
  end;
end;

function ExpectedAppPath: String;
begin
  Result := RemoveBackslashUnlessRoot(ExpandConstant('{localappdata}\Programs\Chi-Rho-Studio'));
end;

function ExistingLocationMatches: Boolean;
var
  Location: String;
begin
  Result := False;
  if not RegQueryStringValue(HKCU, CRSUninstallKey, 'InstallLocation', Location) then Exit;
  Result := CompareText(RemoveBackslashUnlessRoot(Location), ExpectedAppPath) = 0;
end;

function ReadLocalUninstaller(var Exe: String): Boolean;
var
  Command, FileName: String;
  I: Integer;
begin
  Result := False;
  Exe := '';
  if IsAdmin then Exit;
  if not ExistingLocationMatches then Exit;
  if not RegQueryStringValue(HKCU, CRSUninstallKey, 'UninstallString', Command) then Exit;
  { Accept only a literal Inno uninstaller path in the known per-user folder. }
  if (Length(Command) < 2) or (Copy(Command, 1, 1) <> '"') or
     (Copy(Command, Length(Command), 1) <> '"') then Exit;
  Exe := Copy(Command, 2, Length(Command) - 2);
  if CompareText(RemoveBackslashUnlessRoot(ExtractFileDir(Exe)), ExpectedAppPath) <> 0 then Exit;
  FileName := ExtractFileName(Exe);
  if (Length(FileName) <> 12) or (CompareText(Copy(FileName, 1, 5), 'unins') <> 0) or
     (CompareText(Copy(FileName, 9, 4), '.exe') <> 0) then Exit;
  for I := 6 to 8 do
    if (FileName[I] < '0') or (FileName[I] > '9') then Exit;
  Exe := ExpectedAppPath + '\' + FileName;
  Result := FileExists(Exe) and FileExists(ChangeFileExt(Exe, '.dat'));
end;

function InitializeSetup: Boolean;
begin
  ExistingInstalled := RegKeyExists(HKCU, CRSUninstallKey);
  InstalledVersion := '';
  VersionRelation := 0;
  Result := True;
  if ExistingInstalled then
  begin
    if not ExistingLocationMatches then
    begin
      SuppressibleMsgBox('CRS has an installation record at an unexpected location. ' +
        'Use Windows Installed apps to review that installation before continuing.',
        mbError, MB_OK, IDOK);
      Result := False;
      Exit;
    end;
    if not RegQueryStringValue(HKCU, CRSUninstallKey, 'DisplayVersion', InstalledVersion) then
      InstalledVersion := '';
    VersionRelation := CompareInstalledVersion(InstalledVersion);
    if (VersionRelation > 0) and WizardSilent then
    begin
      Log('Silent setup blocked: installed version is newer or unknown.');
      Result := False;
    end;
  end;
end;

procedure OpenRemainingFolder(Sender: TObject);
var
  Root: String;
  ErrorCode: Integer;
begin
  if RemovalPage = nil then Exit;
  Root := ExpectedAppPath;
  if not DirExists(Root) then
  begin
    RemovalFolderButton.Visible := False;
    MsgBox('The remaining files folder no longer exists.', mbInformation, MB_OK);
    Exit;
  end;
  { A fixed local folder only. No workspace path is read or executed. }
  if not ShellExec('open', Root, '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode) then
  begin
    Log(Format('Could not open remaining files folder (Windows code %d).', [ErrorCode]));
    MsgBox('Windows could not open the folder. You can copy the path from the details.',
      mbInformation, MB_OK);
  end;
end;

procedure CreateMaintenancePage;
var
  ActionName, Desc, Exe: String;
begin
  if not ExistingInstalled or WizardSilent then Exit;
  Desc := 'Installed version: ' + InstalledVersion + '. Installer version: ' + CRSVersion + '.';
  if InstalledVersion = '' then Desc := 'Installed version could not be determined. Installer version: ' + CRSVersion + '.';
  if VersionRelation = -1 then ActionName := 'Upgrade Chi Rho Studio'
  else if VersionRelation = 0 then ActionName := 'Repair Chi Rho Studio'
  else ActionName := 'Keep the existing version (cancel setup)';
  if VersionRelation > 0 then
    Desc := Desc + ' Setup will not overwrite a newer or unrecognized version.';
  MaintenancePage := CreateInputOptionPage(wpWelcome, 'Chi Rho Studio is already installed',
    Desc, 'Choose an action. Your workspace and settings are kept.', True, False);
  MaintenancePage.Add(ActionName);
  CanRemove := ReadLocalUninstaller(Exe);
  if CanRemove then MaintenancePage.Add('Remove Chi Rho Studio');
  MaintenancePage.SelectedValueIndex := 0;
  RemovalPage := CreateOutputMsgMemoPage(MaintenancePage.ID,
    'Chi Rho Studio removal finished', 'Review any remaining personal files.',
    'Setup does not delete your workspace or personal settings.',
    '');
  RemovalPage.RichEditViewer.Height := RemovalPage.RichEditViewer.Height - ScaleY(31);
  RemovalFolderButton := TNewButton.Create(WizardForm);
  RemovalFolderButton.Parent := RemovalPage.Surface;
  RemovalFolderButton.Caption := 'Open remaining files folder';
  RemovalFolderButton.Left := RemovalPage.RichEditViewer.Left;
  RemovalFolderButton.Top := RemovalPage.RichEditViewer.Top + RemovalPage.RichEditViewer.Height + ScaleY(8);
  RemovalFolderButton.Width := ScaleX(202);
  RemovalFolderButton.Height := ScaleY(23);
  RemovalFolderButton.Anchors := [akLeft, akBottom];
  RemovalFolderButton.OnClick := @OpenRemainingFolder;
  RemovalFolderButton.Visible := False;
end;

procedure PopulateRemovalPage;
var
  Root, Details: String;
begin
  Root := ExpectedAppPath;
  Details := 'Saved Service Plans (.chirho) and packages (.chirho-hymnal, .chirho-html, .chirho-background, .chirho-card, .chirho-bcc) are not deleted by Setup.' + BlankLine + 'Installation folder:' + #13#10 + Root + BlankLine;
  if FileExists(Root + '\ChiRhoStudio.exe') then
    Details := 'The application executable is still present. Close Setup, restart Windows if needed, ' +
      'and review the remaining files.' + BlankLine + Details;
  if FileExists(Root + '\application-settings.json') then
    Details := Details + 'Personal settings: application-settings.json' + #13#10;
  if FileExists(Root + '\workspace-location.json') then
    Details := Details + 'Workspace location: workspace-location.json (see its path field).' + #13#10 +
      'The selected workspace may be on another drive or in a shared folder.' + #13#10;
  if DirExists(Root + '\workspace') then
    Details := Details + 'Local workspace folder: workspace' + #13#10;
  Details := Details + BlankLine +
    'You can manually delete personal files you no longer need after backing them up. ' +
    'Review the folder first. Custom or unrelated desktop shortcuts are preserved.' + BlankLine +
    'Caution: deleting a workspace permanently removes its data and may affect other computers. ' +
    'Keep the workspace-location file until you have located your workspace.' + BlankLine +
    'Click Close to exit Setup.';
  { Assign Unicode plain text; no RTF or parsing of workspace data. }
  RemovalPage.RichEditViewer.ReadOnly := True;
  RemovalPage.RichEditViewer.WordWrap := True;
  RemovalPage.RichEditViewer.ScrollBars := ssVertical;
  RemovalPage.RichEditViewer.Lines.Text := Details;
  RemovalFolderButton.Visible := DirExists(Root);
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if RemovalPage <> nil then
    if PageID = RemovalPage.ID then
      Result := not MaintenanceExit;
end;

function BackButtonClick(CurPageID: Integer): Boolean;
begin
  Result := not (MaintenanceExit or RemovalInProgress);
end;

function CRSBlockReason(const ActionName, ActionVerb: String): String;
var
  Params: String;
  Status: Integer;
  Captured: TExecOutput;
begin
  { Fail closed if the local process query cannot be verified.
    Name-only checking intentionally includes other copies of CRS. }
  Result := 'Setup could not verify that Chi Rho Studio is closed. ' +
    ActionName + ' has been stopped. Close CRS and try again.';
  Params := '-NoLogo -NoProfile -NonInteractive -Command "' +
    '$ErrorActionPreference = ''Stop''; try { ' +
    '$p = @([System.Diagnostics.Process]::GetProcessesByName(''ChiRhoStudio'')); ' +
    'if ($p.Count -gt 0) { [Console]::WriteLine(''CRS_REMOVE_RUNNING'') } ' +
    'else { [Console]::WriteLine(''CRS_REMOVE_CLOSED'') }; exit 0 ' +
    '} catch { exit 31 }"';
  try
    if not ExecAndCaptureOutput(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      Params, ExpandConstant('{sys}'), SW_HIDE, ewWaitUntilTerminated, Status, Captured) then
    begin
      Log(Format('Could not start %s process check (Windows code %d).', [ActionVerb, Status]));
      Exit;
    end;
    Log(Format('%s process check returned %d.', [ActionName, Status]));
    if (Status <> 0) or Captured.Error then Exit;
    if GetArrayLength(Captured.StdOut) <> 1 then Exit;
    if Trim(Captured.StdOut[0]) = 'CRS_REMOVE_CLOSED' then
      Result := ''
    else if Trim(Captured.StdOut[0]) = 'CRS_REMOVE_RUNNING' then
      Result := 'Chi Rho Studio is currently running.' + BlankLine +
        'Please save your work and close all instances of Chi Rho Studio before trying ' + ActionVerb + ' again.';
  except
    Log(ActionName + ' process check failed: ' + GetExceptionMessage);
  end;
end;

function CanClaimExtension(Ext, Prog: String): Boolean;
var V: String;
begin
  Result := False;
  if RegQueryStringValue(HKCU, 'Software\Classes\' + Ext, '', V) then Exit;
  if RegQueryStringValue(HKLM, 'Software\Classes\' + Ext, '', V) then Exit;
  Result := True;
end;

procedure ReleaseExtension(Ext, Prog: String);
var V: String;
begin
  if RegQueryStringValue(HKCU, 'Software\Classes\' + Ext, '', V) then
    if CompareText(V, Prog) = 0 then
      RegDeleteValue(HKCU, 'Software\Classes\' + Ext, '');
end;

{ Remove only the standard desktop link targeting this installed executable.
  Use the current user's Windows known folder, including redirected desktops.
  A failed inspection is nonfatal and leaves the link untouched. }
procedure RemoveInstalledDesktopShortcut;
var
  Params: String;
  Status: Integer;
  Captured: TExecOutput;
begin
  if FileExists(ExpectedAppPath + '\ChiRhoStudio.exe') then Exit;
  Params := '-NoLogo -NoProfile -NonInteractive -Command "' +
    '$ErrorActionPreference = ''Stop''; try { ' +
    '$desktop = [Environment]::GetFolderPath(''DesktopDirectory''); ' +
    'if ([string]::IsNullOrWhiteSpace($desktop)) { exit 0 }; ' +
    '$link = Join-Path $desktop ''Chi Rho Studio.lnk''; ' +
    'if (-not (Test-Path -LiteralPath $link -PathType Leaf)) { exit 0 }; ' +
    '$item = Get-Item -LiteralPath $link -Force; ' +
    'if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { exit 0 }; ' +
    '$expected = Join-Path ([Environment]::GetFolderPath(''LocalApplicationData'')) ''Programs\Chi-Rho-Studio\ChiRhoStudio.exe''; ' +
    '$shell = New-Object -ComObject WScript.Shell; ' +
    '$shortcut = $shell.CreateShortcut($link); ' +
    'if ([string]::IsNullOrWhiteSpace($shortcut.TargetPath)) { exit 0 }; ' +
    'if ([string]::Equals([IO.Path]::GetFullPath($shortcut.TargetPath), [IO.Path]::GetFullPath($expected), [StringComparison]::OrdinalIgnoreCase) ' +
    '-and [string]::IsNullOrWhiteSpace($shortcut.Arguments) ' +
    '-and -not (Test-Path -LiteralPath $expected)) { ' +
    'Remove-Item -LiteralPath $link -ErrorAction Stop; [Console]::WriteLine(''CRS desktop shortcut removed'') }; ' +
    'exit 0 } catch { exit 31 }"';
  try
    if ExecAndCaptureOutput(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      Params, ExpandConstant('{sys}'), SW_HIDE, ewWaitUntilTerminated, Status, Captured) then
      Log(Format('Desktop shortcut cleanup returned %d.', [Status]))
    else
      Log('Desktop shortcut cleanup could not start; shortcut preserved.');
  except
    Log('Desktop shortcut cleanup failed: ' + GetExceptionMessage);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    ReleaseExtension('.chirho', 'OSHGP.CRS.ServicePlan');
    ReleaseExtension('.chirho-background', 'OSHGP.CRS.Background');
    ReleaseExtension('.chirho-hymnal', 'OSHGP.CRS.Hymnal');
    ReleaseExtension('.chirho-html', 'OSHGP.CRS.HTML');
    ReleaseExtension('.chirho-bcc', 'OSHGP.CRS.BCC');
    ReleaseExtension('.chirho-card', 'OSHGP.CRS.Card');
  end;
  if CurUninstallStep = usPostUninstall then
    RemoveInstalledDesktopShortcut;
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
    MsgBox('Your workspace, settings and saved .chirho, .chirho-hymnal, .chirho-html, .chirho-background, .chirho-card and .chirho-bcc files are not deleted by Setup.', mbInformation, MB_OK);
end;

function InitializeUninstall: Boolean;
var
  Reason: String;
begin
  { Also guard the newly installed standalone uninstaller, including silent use.
    Existing older uninstallers are protected by the maintenance wrapper only. }
  Reason := CRSBlockReason('Removal', 'removal');
  Result := Reason = '';
  if not Result then
  begin
    Log(Reason);
    if not UninstallSilent then
      MsgBox(Reason, mbInformation, MB_OK);
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Choice, ExitCode: Integer;
  Uninstaller, Reason: String;
begin
  Result := not (MaintenanceExit or RemovalInProgress);
  if not Result then Exit;
  if MaintenancePage = nil then Exit;
  if CurPageID <> MaintenancePage.ID then Exit;
  QuickSetupRequested := False;
  Choice := MaintenancePage.SelectedValueIndex;
  if Choice = 0 then
  begin
    if VersionRelation <= 0 then
    begin
      { Keep the user on this page until CRS has shut down normally.
        Do not let repair or upgrade invoke automatic application closure. }
      begin
        if VersionRelation = 0 then
          Reason := CRSBlockReason('Repair', 'repair')
        else
          Reason := CRSBlockReason('Upgrade', 'upgrade');
        if Reason <> '' then
        begin
          Result := False;
          Log(Reason);
          MsgBox(Reason, mbInformation, MB_OK);
          Exit;
        end;
      end;
      QuickSetupRequested := (not IsAdmin) and (not WizardSilent);
      Exit;
    end;
    Result := False;
    MaintenanceExit := True;
    WizardForm.Close;
    Exit;
  end;
  Result := False;
  if (Choice = 1) and CanRemove then
  begin
    if not ReadLocalUninstaller(Uninstaller) then
    begin
      MsgBox('The registered uninstaller is unavailable. Use Windows Installed apps.',
        mbError, MB_OK);
      Exit;
    end;
    RemovalInProgress := True;
    try
      { Check before confirmation so a running CRS triggers only the
        save-and-close notice and leaves Setup on the maintenance page. }
      Reason := CRSBlockReason('Removal', 'removal');
      if Reason <> '' then
      begin
        Log(Reason);
        MsgBox(Reason, mbInformation, MB_OK);
        Exit;
      end;
      if MsgBox('Remove Chi Rho Studio? Your workspace and settings will be kept.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then Exit;
      { Check again immediately before invoking even an older registered uninstaller. }
      Reason := CRSBlockReason('Removal', 'removal');
      if Reason <> '' then
      begin
        Log(Reason);
        MsgBox(Reason, mbInformation, MB_OK);
        Exit;
      end;
      { Keep Inno progress and critical errors; suppress the duplicate routine
        confirmation and success box. Never delete user folders in Setup. }
      if not Exec(Uninstaller, '/SILENT /NORESTART /LOG', ExpectedAppPath,
        SW_SHOWNORMAL, ewWaitUntilTerminated, ExitCode) then
      begin
        MsgBox('Windows could not start the uninstaller.', mbError, MB_OK);
        Exit;
      end;
    finally
      RemovalInProgress := False;
    end;
    if (ExitCode <> 0) or RegKeyExists(HKCU, CRSUninstallKey) then
    begin
      MsgBox('Removal did not complete. Close any running Chi Rho Studio instances and try again, ' +
        'or cancel Setup and review Installed apps.',
        mbInformation, MB_OK);
      Exit;
    end;
    RemoveInstalledDesktopShortcut;
    PopulateRemovalPage;
    MaintenanceExit := True;
    Result := True;
  end;
end;

procedure CancelButtonClick(CurPageID: Integer; var Cancel, Confirm: Boolean);
begin
  if RemovalInProgress then
  begin
    Cancel := False;
    Confirm := False;
    Exit;
  end;
  if MaintenanceExit then
  begin
    Cancel := True;
    Confirm := False;
  end;
end;

procedure InitializeWizard;
begin
  CreateMaintenancePage;
  RuntimeDownload := CreateDownloadPage('Downloading the Microsoft runtime',
    'Setup will check the download before starting it.', nil);
  RuntimeDownload.ShowBaseNameInsteadOfUrl := True;
  RuntimeProgress := CreateOutputMarqueeProgressPage('Preparing Chi Rho Studio',
    RuntimeName);
end;

function FetchRuntime: String;
begin
  Result := '';
  RuntimeDownload.Clear;
  RuntimeDownload.Add(RuntimeURL, RuntimeFile, RuntimeSHA256);
  RuntimeDownload.Show;
  try
    try
      RuntimeDownload.Download;
    except
      Log('Runtime download or digest check failed: ' + GetExceptionMessage);
      if RuntimeDownload.AbortedByUser then
        Result := 'The runtime download was canceled.'
      else
        Result := 'Setup could not download or verify the Microsoft runtime. ' +
          'Check your connection and try again.' + #13#10 + RuntimeHelp + ManualURL;
    end;
  finally
    RuntimeDownload.Hide;
  end;
end;

function HasMicrosoftSignature: Boolean;
var
  Params: String;
  Status: Integer;
  Captured: TExecOutput;
begin
  { Fixed, local Windows PowerShell command. No user paths or downloaded
    script text are evaluated. The working directory is Inno's own temporary folder. }
  Result := False;
  Params := '-NoLogo -NoProfile -NonInteractive -Command "' +
    '$ErrorActionPreference = ''Stop''; ' +
    'try { ' +
    '$p = [IO.Path]::Combine([Environment]::CurrentDirectory, ''VC_redist.x64.exe''); ' +
    '$sig = Microsoft.PowerShell.Security\Get-AuthenticodeSignature -LiteralPath $p; ' +
    'if ($sig.Status -ne ''Valid'' -or $null -eq $sig.SignerCertificate) { exit 11 }; ' +
    '$name = $sig.SignerCertificate.GetNameInfo(' +
    '[System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false); ' +
    'if ($name -ne ''Microsoft Corporation'') { exit 12 }; ' +
    '[Console]::WriteLine(''CRS_MICROSOFT_SIGNATURE_OK''); exit 0 ' +
    '} catch { exit 13 }"';
  if not ExecAndCaptureOutput(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    Params, ExpandConstant('{tmp}'), SW_SHOWNORMAL, ewWaitUntilTerminated, Status, Captured) then
  begin
    Log(Format('Could not start signature verification (Windows code %d).', [Status]));
    Exit;
  end;
  Log(Format('Microsoft signature check returned %d.', [Status]));
  if (Status <> 0) or Captured.Error then Exit;
  if GetArrayLength(Captured.StdOut) <> 1 then Exit;
  Result := Trim(Captured.StdOut[0]) = 'CRS_MICROSOFT_SIGNATURE_OK';
end;

function RunVerifiedRuntime(var ExitCode: Integer): String;
var
  RuntimePath: String;
  HoldFile: TFileStream;
begin
  Result := '';
  RuntimePath := ExpandConstant('{tmp}\') + RuntimeFile;
  RuntimeProgress.SetText('Checking the Microsoft download and publisher...', '');
  RuntimeProgress.Show;
  try
    RuntimeProgress.Animate;
    { Keep the file open for reading only throughout both checks and execution. }
    HoldFile := TFileStream.Create(RuntimePath, ReadOnlyDenyWrite);
    try
      if CompareText(GetSHA256OfFile(RuntimePath), RuntimeSHA256) <> 0 then
      begin
        Result := 'The Microsoft runtime failed its SHA-256 check. Setup will not run it.';
        Exit;
      end;
      if not HasMicrosoftSignature then
      begin
        Result := 'Setup could not verify the Microsoft signature using Windows PowerShell. ' +
          'The download will not run.' + #13#10 + RuntimeHelp + ManualURL;
        Exit;
      end;
      Log('Microsoft VC++ download passed SHA-256 and Authenticode checks.');
      RuntimeProgress.SetText('Waiting for Microsoft Visual C++ Setup...',
        'Review any license terms in the Microsoft window. Close it when finished.');
      RuntimeProgress.Animate;
      { The Microsoft bootstrapper requests its own elevation. CRS stays per user. }
      if not Exec(RuntimePath, '/install /norestart', ExpandConstant('{tmp}'),
        SW_SHOWNORMAL, ewWaitUntilTerminated, ExitCode) then
        Result := Format('Windows could not start the Microsoft runtime installer (code %d).', [ExitCode]) + #13#10 +
          RuntimeHelp + ManualURL;
    finally
      HoldFile.Free;
    end;
  finally
    RuntimeProgress.Hide;
  end;
end;

function EnsureRuntime(var NeedsRestart: Boolean): String;
var
  ExitCode: Integer;
  RuntimeReady: Boolean;
begin
  Result := '';
  if HasRequiredRuntime then
  begin
    Log('VC++ prerequisite already met. Skipping download.');
    Exit;
  end;
  { Silent installs cannot imply consent to install a separate prerequisite. }
  if WizardSilent then
  begin
    Result := 'Install the Visual C++ v14 x64 runtime 14.44.35211.0 or newer before silent setup.';
    Exit;
  end;
  if MsgBox('Chi Rho Studio requires the following component:' + BlankLine +
    'Microsoft Visual C++ Redistributable (x64)' + #13#10 +
    'Version 14.44.35211.0 or newer.' + BlankLine +
    'Would you like to download it from Microsoft and install it now?',
    mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
  begin
    Result := 'The Microsoft runtime is required. No download was started.' + #13#10 +
      RuntimeHelp + ManualURL;
    Exit;
  end;
  Log('User requested download and interactive Microsoft Setup.');
  Result := FetchRuntime;
  if Result <> '' then Exit;
  ExitCode := -1;
  Result := RunVerifiedRuntime(ExitCode);
  if Result <> '' then Exit;
  Log(Format('Microsoft runtime installer exit code: %d', [ExitCode]));
  RuntimeReady := HasRequiredRuntime;
  { Normalize HRESULT_FROM_WIN32 results from the Microsoft bootstrapper. }
  if (ExitCode >= -2147024896) and (ExitCode <= -2146959361) then
    ExitCode := ExitCode + 2147024896;
  if (ExitCode = 1641) or (ExitCode = 3010) then
  begin
    RuntimeRestartPending := True;
    if (ExitCode = 1641) or not RuntimeReady then
    begin
      NeedsRestart := True;
      Result := 'Restart Windows, then run Chi Rho Studio Setup again to finish.';
    end
    else
      Log('Runtime registration verified. Finish installing CRS, defer launch until restart.');
    Exit;
  end;
  if (ExitCode = 1602) or (ExitCode = 1223) then
  begin
    Result := 'Microsoft Setup was canceled. Chi Rho Studio needs the runtime to continue.';
    Exit;
  end;
  if (ExitCode <> 0) and (ExitCode <> 1638) then
  begin
    Result := Format('The Microsoft runtime installer returned code %d.', [ExitCode]) + #13#10 +
      RuntimeHelp + ManualURL;
    Exit;
  end;
  if not RuntimeReady then
    Result := 'Setup could not confirm Visual C++ v14 x64 14.44.35211.0 or newer after installation.' + #13#10 +
      RuntimeHelp + ManualURL;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  CurrentVersion: String;
begin
  Result := '';
  if MaintenanceExit then
  begin
    Result := 'Maintenance is complete. Close Setup.';
    Exit;
  end;
  { Re-check at the point of writing files, including unattended Setup. }
  if not RegKeyExists(HKCU, CRSUninstallKey) then QuickSetupRequested := False;
  if RegKeyExists(HKCU, CRSUninstallKey) then
  begin
    if not ExistingLocationMatches then
    begin
      Result := 'The installation location could not be confirmed. Close Setup.';
      Exit;
    end;
    if not RegQueryStringValue(HKCU, CRSUninstallKey, 'DisplayVersion', CurrentVersion) then
      CurrentVersion := '';
    if CompareInstalledVersion(CurrentVersion) <> VersionRelation then QuickSetupRequested := False;
    if CompareInstalledVersion(CurrentVersion) > 0 then
    begin
      Result := 'A newer or unrecognized version is installed. Use the appropriate installer.';
      Exit;
    end;
    { Recheck repair or upgrade before preparation, also covering silent
      setup and a newly launched CRS instance after the maintenance page. }
    begin
      if CompareInstalledVersion(CurrentVersion) = 0 then
        Result := CRSBlockReason('Repair', 'repair')
      else
        Result := CRSBlockReason('Upgrade', 'upgrade');
      if Result <> '' then
      begin
        Log(Result);
        Exit;
      end;
    end;
  end;
  if CompareText(RemoveBackslashUnlessRoot(WizardDirValue()),
    RemoveBackslashUnlessRoot(ExpandConstant('{localappdata}\Programs\Chi-Rho-Studio'))) <> 0 then
  begin
    Result := 'This candidate must install in the current user''s LocalAppData Programs folder.';
    Exit;
  end;
  try
    Result := EnsureRuntime(NeedsRestart);
  except
    Log('Microsoft runtime preparation exception: ' + GetExceptionMessage);
    Result := 'Could not prepare the Microsoft runtime. See the Setup log for details.' + #13#10 +
      RuntimeHelp + ManualURL;
  end;
  if Result <> '' then Log(Result);
end;

function ResetQuickSetup: Boolean;
var
  Params: String;
  Status: Integer;
  Captured: TExecOutput;
begin
  Result := False;
  { Fixed local PowerShell command. It edits only one boolean token in the
    generated settings JSON, validates both versions, and keeps a unique
    original backup. User data is never interpreted as a command. }
  Params := '-NoLogo -NoProfile -NonInteractive -Command "' +
    '$ErrorActionPreference = ''Stop''; ' +
    '$root = [Environment]::CurrentDirectory; ' +
    '$p = [IO.Path]::Combine($root, ''application-settings.json''); ' +
    '$tmp = $null; ' +
    'try { ' +
    'if (-not [IO.File]::Exists($p)) { [Console]::WriteLine(''CRS_QUICK_SETUP_READY''); exit 0 }; ' +
    'if (([IO.File]::GetAttributes($p) -band [IO.FileAttributes]::ReparsePoint) -or ([IO.File]::GetAttributes($root) -band [IO.FileAttributes]::ReparsePoint)) { exit 21 }; ' +
    '$utf8 = New-Object System.Text.UTF8Encoding -ArgumentList $false,$true; ' +
    '$text = $utf8.GetString([IO.File]::ReadAllBytes($p)); ' +
    '$obj = ConvertFrom-Json -InputObject $text -ErrorAction Stop; ' +
    'if (($obj -isnot [PSCustomObject]) -or ($obj.format -cne ''chi-rho-application-settings'') -or ($obj.version -ne 1)) { exit 22 }; ' +
    'if (-not (($obj.setup_completed -is [bool]) -and $obj.setup_completed)) { [Console]::WriteLine(''CRS_QUICK_SETUP_READY''); exit 0 }; ' +
    '$q = [char]34; ' +
    '$pattern = ''(?m)^  '' + $q + ''setup_completed'' + $q + '': true(?=,?\r?$)''; ' +
    '$matchesFound = [regex]::Matches($text, $pattern); ' +
    'if ($matchesFound.Count -ne 1) { exit 23 }; ' +
    '$pos = $matchesFound[0].Index + $matchesFound[0].Length - 4; ' +
    '$new = $text.Substring(0,$pos) + ''false'' + $text.Substring($pos+4); ' +
    '$parsed = ConvertFrom-Json -InputObject $new -ErrorAction Stop; ' +
    'if (($parsed.setup_completed -isnot [bool]) -or $parsed.setup_completed) { exit 24 }; ' +
    '$id = [Guid]::NewGuid().ToString(''N''); ' +
    '$tmp = [IO.Path]::Combine($root, ''.application-settings.repair-'' + $id + ''.tmp''); ' +
    '$backup = [IO.Path]::Combine($root, ''.application-settings.repair-'' + $id + ''.bak''); ' +
    '[IO.File]::WriteAllText($tmp,$new,$utf8); ' +
    'if ($utf8.GetString([IO.File]::ReadAllBytes($p)) -cne $text) { exit 25 }; ' +
    '[IO.File]::Replace($tmp,$p,$backup); ' +
    '[Console]::WriteLine(''CRS_QUICK_SETUP_READY''); ' +
    'exit 0 ' +
    '} catch { exit 26 } ' +
    'finally { if ($null -ne $tmp -and [IO.File]::Exists($tmp)) { [IO.File]::Delete($tmp) } }"';
  if not ExecAndCaptureOutput(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    Params, ExpectedAppPath, SW_HIDE, ewWaitUntilTerminated, Status, Captured) then
  begin
    Log(Format('Could not start Quick Setup reset (Windows code %d).', [Status]));
    Exit;
  end;
  Log(Format('Quick Setup reset returned %d.', [Status]));
  if (Status <> 0) or Captured.Error then Exit;
  if GetArrayLength(Captured.StdOut) <> 1 then Exit;
  Result := Trim(Captured.StdOut[0]) = 'CRS_QUICK_SETUP_READY';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResetOK: Boolean;
begin
  if (CurStep <> ssPostInstall) or (not QuickSetupRequested) then Exit;
  QuickSetupRequested := False;
  { Only explicit, interactive, non-elevated repair or upgrade reaches this point.
    Do not change user state before a completed application file install. }
  ResetOK := False;
  try
    ResetOK := ResetQuickSetup;
  except
    Log('Quick Setup reset exception: ' + GetExceptionMessage);
  end;
  if not ResetOK then
  begin
    Log('Application maintenance finished; Quick Setup reset could not be confirmed.');
    MsgBox('Chi Rho Studio maintenance finished, but Setup could not reopen Quick Setup. ' +
      'Your existing settings were not intentionally removed. See the Setup log for details.',
      mbInformation, MB_OK);
  end;
end;

function NeedRestart: Boolean;
begin
  Result := RuntimeRestartPending;
end;

function CanLaunchCRS: Boolean;
begin
  { A manually elevated Setup cannot recover the original user's token. }
  Result := (not IsAdmin) and (not WizardSilent) and (not RuntimeRestartPending);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if RemovalPage <> nil then
    if CurPageID = RemovalPage.ID then
    begin
      WizardForm.BackButton.Visible := False;
      WizardForm.NextButton.Visible := False;
      WizardForm.CancelButton.Caption := 'Close';
      WizardForm.CancelButton.Enabled := True;
      if WizardForm.CancelButton.CanFocus then
        WizardForm.ActiveControl := WizardForm.CancelButton;
      Exit;
    end;
  { Leave the operator in control of any restart. }
  if RuntimeRestartPending then
  begin
    if (CurPageID = wpFinished) and WizardForm.NoRadio.Visible then
      WizardForm.NoRadio.Checked := True;
    if (CurPageID = wpPreparing) and WizardForm.PreparingNoRadio.Visible and
       (WizardForm.PreparingNoRadio.Caption = SetupMessage(msgNoRadio)) then
      WizardForm.PreparingNoRadio.Checked := True;
  end;
end;
