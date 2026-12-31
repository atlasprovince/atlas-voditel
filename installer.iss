; ATLAS - Приложение водителя: установщик
; Запуск: iscc /DVersion=1.0.0 installer.iss - после build.py. Права администратора не нужны.

#define Name "ATLAS Водитель"

[Setup]
AppId={{6C0B2C1E-5B1D-4E57-9C39-7A2B0E8F41D3}
AppName={#Name}
AppVersion={#Version}
AppPublisher=ATLAS Group
AppPublisherURL=https://github.com/atlasprovince/atlas-voditel
DefaultDirName={localappdata}\Programs\{#Name}
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
CloseApplications=force
RestartApplications=no
OutputDir=dist
OutputBaseFilename=ATLAS-Voditel-{#Version}
SetupIconFile=brand\icon.ico
UninstallDisplayIcon={app}\{#Name}.exe
UninstallDisplayName={#Name}
VersionInfoVersion={#Version}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\{#Name}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Name}.exe"
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Name}.exe"

[Run]
Filename: "{app}\{#Name}.exe"; Description: "Запустить {#Name}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#Name}.exe"; Flags: nowait; Check: WizardSilent

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\{#Name}"
