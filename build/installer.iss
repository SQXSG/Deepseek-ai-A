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
CloseApplications=no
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
UninstallAppFullTitle=移除%1
UninstallAppTitle=移除
ConfirmUninstall=確定要移除%1嗎？
WizardUninstalling=正在移除
StatusUninstalling=正在移除%1…
UninstalledAll=%1已移除。
ErrorTitle=大肥魚
AbortRetryIgnoreSelectAction=有檔案無法替換，請先關閉明日方舟和 Ollama，再按「再試一次」
AbortRetryIgnoreRetry=再試一次(&T)
AbortRetryIgnoreCancel=取消安裝
FileAbortRetryIgnoreSkipNotRecommended=跳過這個檔案，大肥魚可能無法使用(&S)
ErrorReplacingExistingFile=無法替換使用中的檔案：

[Files]
Source: "..\dist\Fatfish\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[InstallDelete]
; 清掉舊的 ZIP 安裝版套件，保留設定與學習紀錄
Type: filesandordirs; Name: "{localappdata}\Fatfish\.venv"
Type: filesandordirs; Name: "{app}\_internal"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_old"
; 只刪除大肥魚放在桌面的擴充功能檔案
Type: files; Name: "{userdesktop}\大肥魚擴充功能\icon128.png"
Type: files; Name: "{userdesktop}\大肥魚擴充功能\icon48.png"
Type: files; Name: "{userdesktop}\大肥魚擴充功能\links.js"
Type: files; Name: "{userdesktop}\大肥魚擴充功能\manifest.json"
Type: files; Name: "{userdesktop}\大肥魚擴充功能\popup.html"
Type: files; Name: "{userdesktop}\大肥魚擴充功能\popup.js"
Type: files; Name: "{userdesktop}\大肥魚擴充功能\reader.js"
Type: files; Name: "{userdesktop}\大肥魚擴充功能\worker.js"
Type: dirifempty; Name: "{userdesktop}\大肥魚擴充功能"

[Icons]
Name: "{userdesktop}\大肥魚"; Filename: "{app}\Fatfish.exe"; WorkingDir: "{app}"
Name: "{userprograms}\大肥魚"; Filename: "{app}\Fatfish.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\Fatfish.exe"; Flags: nowait skipifsilent
; 從大肥魚裡按「更新版本」時，安裝完自動重新打開
Filename: "{app}\Fatfish.exe"; Flags: nowait skipifnotsilent; Check: FromApp

[Code]
function FromApp: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

function Running: Boolean;
begin
  Result := CheckForMutexes('FatfishController');
end;

function WaitClosed(Seconds: Integer): Boolean;
var
  I: Integer;
begin
  for I := 1 to Seconds * 5 do
  begin
    if not Running then Break;
    Sleep(200);
  end;
  Result := not Running;
end;

{ 先請它自己關閉並存檔，沒有反應才強制結束 }
function CloseFatfish: Boolean;
var
  Code: Integer;
  Kill: String;
begin
  Kill := ExpandConstant('{sys}\taskkill.exe');
  Exec(Kill, '/IM Fatfish.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := WaitClosed(8);
  if not Result then
  begin
    Exec(Kill, '/F /IM Fatfish.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Result := WaitClosed(4);
  end;
  if (not Result) and (not WizardSilent) then
  begin
    { 大肥魚以系統管理員執行時，需要相同權限才能關閉 }
    ShellExec('runas', Kill, '/F /IM Fatfish.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Result := WaitClosed(4);
  end;
end;

function AskClose(Question: String): Boolean;
begin
  Result := True;
  if not Running then Exit;
  if FromApp then
    if WaitClosed(8) then Exit;
  if not (WizardSilent or FromApp) then
    if MsgBox(Question, mbConfirmation, MB_YESNO) <> IDYES then
    begin
      Result := False;
      Exit;
    end;
  Result := CloseFatfish;
  if not Result then
    SuppressibleMsgBox('無法關閉大肥魚。請從工作管理員結束 Fatfish.exe，再試一次。', mbError, MB_OK, IDOK);
end;

function InitializeSetup: Boolean;
begin
  Result := AskClose('大肥魚正在執行。' + #13#10#13#10 + '要關閉它並繼續更新嗎？學習紀錄會先存檔。');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not AskClose('大肥魚又被打開了。' + #13#10#13#10 + '要關閉它並繼續更新嗎？') then
    Result := '大肥魚還在執行，沒有更新。';
end;

{ 別的程式還在用的檔案不能刪除，但可以移開，這樣就能放進新的。移開的檔案下次安裝時再刪 }
procedure MoveAway(Dir, Old: String; var Count: Integer);
var
  Find: TFindRec;
  Name: String;
begin
  if not FindFirst(Dir + '\*', Find) then Exit;
  try
    repeat
      if (Find.Name = '.') or (Find.Name = '..') then Continue;
      Name := Dir + '\' + Find.Name;
      if Find.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0 then
        MoveAway(Name, Old, Count)
      else if not DeleteFile(Name) then
      begin
        Count := Count + 1;
        ForceDirectories(Old);
        if RenameFile(Name, Old + '\' + GetDateTimeString('yyyymmddhhnnss', #0, #0) + '-' + IntToStr(Count) + '-' + Find.Name) then
          Log('Moved file in use: ' + Name)
        else
          Log('Could not move: ' + Name);
      end;
    until not FindNext(Find);
  finally
    FindClose(Find);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Count: Integer;
begin
  if CurStep <> ssInstall then Exit;
  Count := 0;
  DelTree(ExpandConstant('{app}\_old'), True, True, True);
  if DirExists(ExpandConstant('{app}\_internal')) then
    MoveAway(ExpandConstant('{app}\_internal'), ExpandConstant('{app}\_old'), Count);
end;

function InitializeUninstall: Boolean;
var
  Code: Integer;
begin
  Result := True;
  if not Running then Exit;
  Result := UninstallSilent or (MsgBox('大肥魚正在執行。要關閉它並移除嗎？', mbConfirmation, MB_YESNO) = IDYES);
  if Result then
  begin
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM Fatfish.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Result := WaitClosed(5);
  end;
end;
