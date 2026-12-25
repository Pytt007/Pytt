; =============================================================================
; Pytt Windows Installer Script — Inno Setup 6 (pytt_setup.iss)
; Generates: installer_out\Pytt-Setup-1.0.0.exe
; Zero personal user data bundled; per-user data lives in %LOCALAPPDATA%\Pytt\
; =============================================================================

#define MyAppName "Pytt"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Pytt007"
#define MyAppURL "https://github.com/Pytt007/Pytt"
#define MyAppExeName "Pytt.exe"
#define MyCompanionExeName "PyttCompanion.exe"

[Setup]
AppId={{8E3C6B42-4B7A-4F62-A6A5-91F2C5B71001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=installer_out
OutputBaseFilename=Pytt-Setup-{#MyAppVersion}
SetupIconFile=viewer\pytt.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Créer les raccourcis sur le Bureau (Pytt & Pytt Companion)"; GroupDescription: "Raccourcis :"
Name: "autostart"; Description: "Lancer Pytt Companion automatiquement au démarrage de Windows"; GroupDescription: "Démarrage :"

[Files]
Source: "dist\Pytt\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Pytt"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Pytt Companion"; Filename: "{app}\{#MyCompanionExeName}"
Name: "{group}\Désinstaller Pytt"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Pytt"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{autodesktop}\Pytt Companion"; Filename: "{app}\{#MyCompanionExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "PyttCompanion"; ValueData: """{app}\{#MyCompanionExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Lancer Pytt et ouvrir l'assistant de configuration"; Flags: nowait postinstall skipifsilent
