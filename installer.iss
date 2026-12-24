; Inno Setup script para NutritionAgent
; Build:
;   iscc installer.iss
; Requiere: dist\NutritionAgent\ generado por PyInstaller.

#define MyAppName "NutritionAgent"
#define MyAppVersion "0.5.0"
#define MyAppPublisher "NutritionAgent"
#define MyAppURL "https://github.com/RenzoTM2705/NutritionAgent"
#define MyAppExeName "NutritionAgent.exe"

[Setup]
AppId={{8D3B5C1E-9A2F-4B7D-8C1E-5F6A7B8C9D0E}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=NutritionAgent-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=assets\nutritionagent.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
DisableDirPage=no
UsePreviousAppDir=yes

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"; Flags: unchecked

[Files]
Source: "dist\NutritionAgent\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Restos de la versión 0.2.x, cuando la app se llamaba NutricionAgent. Al
; mantener el mismo AppId, la actualización reutiliza la carpeta anterior.
[InstallDelete]
Type: files; Name: "{app}\NutricionAgent.exe"
Type: filesandordirs; Name: "{autoprograms}\NutricionAgent"
Type: files; Name: "{autodesktop}\NutricionAgent.lnk"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Desinstalar {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Abrir {#MyAppName}"; Flags: nowait postinstall skipifsilent
Filename: "https://ollama.com/download/windows"; Description: "Descargar Ollama (necesario para la IA)"; Flags: shellexec nowait postinstall skipifsilent unchecked

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  ConfigDir, EnvFile, ExampleEnv, VaultDir: string;
  Lines: TArrayOfString;
begin
  if CurStep = ssPostInstall then
  begin
    ConfigDir := ExpandConstant('{localappdata}\NutritionAgent');
    EnvFile := ConfigDir + '\.env';
    ExampleEnv := ExpandConstant('{app}\.env.example');
    VaultDir := ConfigDir + '\data\vault';

    if not DirExists(ConfigDir) then
      ForceDirectories(ConfigDir);
    if not DirExists(VaultDir) then
      ForceDirectories(VaultDir);

    if (not FileExists(EnvFile)) and FileExists(ExampleEnv) then
    begin
      if LoadStringsFromFile(ExampleEnv, Lines) then
        SaveStringsToFile(EnvFile, Lines, False);
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ConfigDir, OldDir: string;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    ConfigDir := ExpandConstant('{localappdata}\NutritionAgent');
    OldDir := ExpandConstant('{localappdata}\NutricionAgent');
    if DirExists(OldDir) and not DirExists(ConfigDir) then
      ConfigDir := OldDir;
    // En modo silencioso no se pregunta y los datos se conservan.
    if DirExists(ConfigDir) and not UninstallSilent then
    begin
      if MsgBox('¿Quieres borrar también tus datos de NutritionAgent?' + #13#10 +
                '(' + ConfigDir + ')', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      begin
        DelTree(ConfigDir, True, True, True);
        // Copia de la 0.2.x que la app dejó intacta al migrar.
        if DirExists(OldDir) then
          DelTree(OldDir, True, True, True);
      end;
    end;
  end;
end;