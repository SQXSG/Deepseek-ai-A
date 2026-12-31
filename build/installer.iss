; 大肥魚安裝檔（Inno Setup 6）
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId=FatfishController
AppName=大肥魚
AppVersion={#AppVersion}
AppVerName=大肥魚
AppPublisher=SQXSG
AppMutex=FatfishController
DefaultDirName={localappdata}\Programs\Fatfish
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=no
DisableFinishedPage=yes
WizardStyle=modern
SetupIconFile=..\fatfish.ico
UninstallDisplayIcon={app}\Fatfish.exe
UninstallDisplayName=大肥魚
OutputDir=..\dist
OutputBaseFilename=Fatfish-Setup
Compression=lzma2
SolidCompression=yes

[LangOptions]
LanguageName=繁體中文
LanguageID=$0404
DialogFontName=Microsoft JhengHei UI
DialogFontSize=10

[Messages]
SetupAppTitle=安裝大肥魚
SetupWindowTitle=安裝%1
WizardReady=確認安裝
ReadyLabel1=即將在你的電腦安裝[name]。
ReadyLabel2a=按「確認安裝」後，會在桌面建立捷徑，並自動打開大肥魚。
ReadyLabel2b=按「確認安裝」後，會在桌面建立捷徑，並自動打開大肥魚。
ButtonInstall=確認安裝(&I)
ButtonCancel=取消
ButtonBack=上一步(&B)
ButtonNext=下一步(&N)
ButtonFinish=完成(&F)
ButtonYes=是(&Y)
ButtonNo=否(&N)
ButtonOK=確定
WizardPreparing=準備安裝
PreparingDesc=正在準備安裝[name]。
WizardInstalling=正在安裝
InstallingLabel=正在安裝[name]，請稍候。
StatusCreateDirs=正在建立資料夾…
StatusExtractFiles=正在複製檔案…
StatusCreateIcons=正在建立捷徑…
StatusSavingUninstall=正在儲存移除資訊…
StatusRunProgram=正在完成安裝…
ExitSetupTitle=取消安裝
ExitSetupMessage=安裝還沒完成，確定要取消嗎？
SetupAppRunningError=%1正在執行。%n%n請先關閉它，再按「確定」繼續。
UninstallAppRunningError=%1正在執行。%n%n請先關閉它，再按「確定」繼續。
UninstallAppFullTitle=移除%1
UninstallAppTitle=移除
ConfirmUninstall=確定要移除%1嗎？
WizardUninstalling=正在移除
StatusUninstalling=正在移除%1…
UninstalledAll=%1已移除。

[Files]
Source: "..\dist\Fatfish\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[InstallDelete]
; 清掉舊的 ZIP 安裝版套件，保留設定與學習紀錄
Type: filesandordirs; Name: "{localappdata}\Fatfish\.venv"
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{userdesktop}\大肥魚"; Filename: "{app}\Fatfish.exe"; WorkingDir: "{app}"
Name: "{userprograms}\大肥魚"; Filename: "{app}\Fatfish.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\Fatfish.exe"; Flags: nowait skipifsilent
