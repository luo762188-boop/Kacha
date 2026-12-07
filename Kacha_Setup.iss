; 卡擦 (Kacha) v2.0 - Inno Setup 6 官方单文件安装包构建脚本
; 编译后会生成一个独立的官方安装程序：Output\Kacha_Setup_v2.0.exe
; 支持：自定义安装磁盘/目录、桌面快捷方式、开机自启选项、开始菜单与系统自带卸载程序

#define MyAppName "卡擦 Kacha"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "Kacha Studio"
#define MyAppExeName "Kacha.exe"

[Setup]
AppId={{9F2B7C4E-3A1D-4E8B-8C2A-7D6F5E4B3A20}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Kacha
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes
OutputDir=installer_output
OutputBaseFilename=Kacha_Setup_v{#MyAppVersion}
SetupIconFile=kacha.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式(&D)"; GroupDescription: "附加选项:"
Name: "autostart"; Description: "开机自动在后台静默启动(&A)"; GroupDescription: "附加选项:"; Flags: unchecked

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "kacha.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\kacha.ico"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\卡擦"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\kacha.ico"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "KachaScreenshot"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent
