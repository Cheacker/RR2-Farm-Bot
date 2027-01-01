; Builds RR2Bot-Setup.exe from the finished app folder. build.ps1 calls it with /DVersion, /DAppDir and /O.
#ifndef Version
  #error Run build.ps1, it passes the version and the app folder
#endif

[Setup]
; never change the id: it is how a newer setup finds the installed copy
AppId={{7E0B6E0C-52B4-4C0E-9B5E-6C1B0F2D9A71}
AppName=RR2 Farm Bot
AppVersion={#Version}
AppPublisher=Cheacker
AppPublisherURL=https://github.com/Cheacker/RR2-Farm-Bot
; the app writes its settings and logs next to the exe, so it needs a folder the user may write to
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\RR2 Farm Bot
DisableProgramGroupPage=yes
DisableDirPage=auto
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=no
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=docs\app.ico
UninstallDisplayIcon={app}\RR2Bot.exe
OutputBaseFilename=RR2Bot-Setup

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"

[InstallDelete]
; an update must not leave program files of the old version behind
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\En_Templates"

[Files]
; the excluded names are what the bot writes: never ship them if the app folder was already used
Source: "{#AppDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion; Excludes: "\logs,\fail_debug,\captured_inactives,\treasure_bases,\settings.json,\player_data.json,\session_log.txt"

[Icons]
Name: "{autoprograms}\RR2 Farm Bot"; Filename: "{app}\RR2Bot.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\RR2 Farm Bot"; Filename: "{app}\RR2Bot.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
; the app writes its name and icon for Windows notifications there (src/updates.py)
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\RR2FarmBot.Updates"; Flags: uninsdeletekey dontcreatekey

[Run]
Filename: "{app}\RR2Bot.exe"; Description: "Open RR2 Farm Bot"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[Code]
const
  CloseFirst = 'RR2 Farm Bot is open. Stop the bot, close its window and try again.';

{ Windows does not let anyone write to the exe of a running program }
function AppIsOpen: Boolean;
var
  F: TFileStream;
begin
  Result := False;
  if not FileExists(ExpandConstant('{app}\RR2Bot.exe')) then exit;
  try
    F := TFileStream.Create(ExpandConstant('{app}\RR2Bot.exe'), fmOpenReadWrite);
    F.Free;
  except
    Result := True;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  if AppIsOpen then Result := CloseFirst else Result := '';
end;

function InitializeUninstall: Boolean;
begin
  Result := not AppIsOpen;
  if not Result then SuppressibleMsgBox(CloseFirst, mbError, MB_OK, IDOK);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  App: String;
begin
  if Step <> usPostUninstall then exit;
  App := ExpandConstant('{app}');
  if not DirExists(App) then exit;
  if SuppressibleMsgBox('Also delete your settings and logs?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) <> IDYES then exit;
  DelTree(App + '\logs', True, True, True);
  DelTree(App + '\fail_debug', True, True, True);
  DelTree(App + '\captured_inactives', True, True, True);
  DelTree(App + '\treasure_bases', True, True, True);
  DeleteFile(App + '\settings.json');
  DeleteFile(App + '\player_data.json');
  DeleteFile(App + '\session_log.txt');
  RemoveDir(App);
end;
