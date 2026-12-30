; Tuxthographe — Installateur Windows 11 sans droits administrateur (Inno Setup 6)
#ifndef AppVersion
  #define AppVersion "0.5.0"
#endif

[Setup]
AppId={{9F2E4B7C-4D1A-4E83-B9D2-7E5A1C8F0500}}
AppName=Tuxthographe
AppVersion={#AppVersion}
AppVerName=Tuxthographe {#AppVersion}
AppPublisher=AlaarYo
AppPublisherURL=https://github.com/AlaarYo/Tuxthographe
AppSupportURL=https://github.com/AlaarYo/Tuxthographe/issues
AppUpdatesURL=https://github.com/AlaarYo/Tuxthographe/releases
DefaultDirName={localappdata}\Tuxthographe
DefaultGroupName=Tuxthographe
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\release-dist
OutputBaseFilename=Tuxthographe-Setup-{#AppVersion}
SetupIconFile=..\..\assets\tux_professor.ico
UninstallDisplayIcon={app}\Tuxthographe.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
AppMutex=Tuxthographe_SingleInstance_Mutex
CloseApplications=yes
RestartApplications=no
LicenseFile=
ChangesEnvironment=no

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "autostart"; Description: "Lancer Tuxthographe automatiquement au démarrage de Windows"; GroupDescription: "Options supplémentaires :"
Name: "desktopicon"; Description: "Créer un raccourci sur le Bureau"; GroupDescription: "Options supplémentaires :"; Flags: unchecked

[Files]
Source: "..\..\dist\Tuxthographe\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Tuxthographe"; Filename: "{app}\Tuxthographe.exe"; IconFilename: "{app}\Tuxthographe.exe"; Comment: "Ouvrir Tuxthographe"
Name: "{group}\Tuxthographe (Arrière-plan)"; Filename: "{app}\Tuxthographe.exe"; Parameters: "--minimized"; IconFilename: "{app}\Tuxthographe.exe"; Comment: "Lancer Tuxthographe réduit près de l'horloge"
Name: "{group}\Désinstaller Tuxthographe"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Tuxthographe"; Filename: "{app}\Tuxthographe.exe"; IconFilename: "{app}\Tuxthographe.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Tuxthographe"; ValueData: """{app}\Tuxthographe.exe"" --minimized"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\Tuxthographe.exe"; Description: "Lancer Tuxthographe maintenant"; Flags: nowait postinstall skipifsilent
