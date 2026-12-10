; Instalador do AeroRAW Converter (Inno Setup 6). Não compile direto: use tools/montar_distribuicao.py,
; que informa a versão, a pasta do programa já montada e a pasta de saída.
;
; Instala só para o usuário atual (sem pedir administrador), em %LOCALAPPDATA%\Programs. Não cria nada
; que inicie com o Windows. Ao desinstalar, as configurações e o histórico (%LOCALAPPDATA%\AeroRAW) ficam.

#ifndef Versao
  #error Use tools/montar_distribuicao.py
#endif

[Setup]
; O AppId identifica o programa entre versões: nunca mudar.
AppId={{B2386E6C-E929-45AF-99FA-6E8BD9669E91}
AppName=AeroRAW Converter
AppVersion={#Versao}
AppVerName=AeroRAW Converter {#Versao}
AppPublisher=Pedro Paulo de Lima
AppCopyright=© 2026 Pedro Paulo de Lima
VersionInfoVersion={#Versao}
PrivilegesRequired=lowest
DefaultDirName={autopf}\AeroRAW Converter
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
SetupIconFile=aeroraw.ico
UninstallDisplayIcon={app}\AeroRAW Converter.exe
UninstallDisplayName=AeroRAW Converter
OutputDir={#Saida}
OutputBaseFilename=AeroRAW-Converter-{#Versao}-instalador
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Windows 10 versão 1809 ou mais novo (exigência do Qt 6)
MinVersion=10.0.17763
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Numa atualização, os arquivos da versão anterior não podem se misturar com os novos.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\licencas"

[Files]
Source: "{#Origem}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\AeroRAW Converter"; Filename: "{app}\AeroRAW Converter.exe"
Name: "{autodesktop}\AeroRAW Converter"; Filename: "{app}\AeroRAW Converter.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AeroRAW Converter.exe"; Description: "{cm:LaunchProgram,AeroRAW Converter}"; Flags: nowait postinstall skipifsilent
