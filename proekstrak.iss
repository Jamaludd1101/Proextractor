[Setup]
AppName=ProExtractor
AppVersion=1.3
AppPublisher=ProExtractor
DefaultDirName={autopf}\ProExtractor
DefaultGroupName=ProExtractor
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=D:\Proyek-suka2\Proextractor\Output
OutputBaseFilename=ProExtractor_Setup
Compression=lzma2
SolidCompression=yes
AppMutex=ProExtractorSingleInstanceMutex,Global\ProExtractorSingleInstanceMutex
CloseApplications=yes
RestartApplications=no

[Files]
Source: "D:\Proyek-suka2\Proextractor\dist\Proextractor\Proextractor.exe"; DestDir: "{app}"; DestName: "ProExtractor.exe"; Flags: ignoreversion
Source: "D:\Proyek-suka2\Proextractor\dist\Proextractor\*"; DestDir: "{app}"; Excludes: "Proextractor.exe"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\ProExtractor"; Filename: "{app}\ProExtractor.exe"
Name: "{autodesktop}\ProExtractor"; Filename: "{app}\ProExtractor.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Code]
const
  SHCNE_ASSOCCHANGED = $08000000;
  SHCNF_IDLIST = $0000;

procedure SHChangeNotify(wEventId: Integer; uFlags: Cardinal; dwItem1, dwItem2: Integer);
  external 'SHChangeNotify@shell32.dll stdcall';

{ Menentukan root registry sesuai pilihan mode instalasi pengguna }
function GetTargetRootKey: Integer;
begin
  if IsAdminInstallMode then
    Result := HKLM
  else
    Result := HKCU;
end;

{ Mengisi daftar 8 ekstensi arsip yang didukung aplikasi }
function GetSupportedExtensions: TArrayOfString;
begin
  SetArrayLength(Result, 8);
  Result[0] := '.zip';
  Result[1] := '.rar';
  Result[2] := '.7z';
  Result[3] := '.tar';
  Result[4] := '.gz';
  Result[5] := '.bz2';
  Result[6] := '.xz';
  Result[7] := '.tgz';
end;

{ Membersihkan entri folder favorit dinamis di Explorer CommandStore }
procedure CleanCommandStoreFavorites(RootKey: Integer);
var
  StoreKey: string;
  Subkeys: TArrayOfString;
  I: Integer;
begin
  StoreKey := 'Software\Microsoft\Windows\CurrentVersion\Explorer\CommandStore\shell';
  if RegGetSubkeyNames(RootKey, StoreKey, Subkeys) then
  begin
    for I := 0 to GetArrayLength(Subkeys) - 1 do
    begin
      if Pos('ProExtractor.Fav.', Subkeys[I]) = 1 then
        RegDeleteKeyIncludingSubkeys(RootKey, StoreKey + '\' + Subkeys[I]);
    end;
  end;
end;

{ Menghapus seluruh pohon registry ProExtractor untuk ke-8 ekstensi }
procedure UnregisterContextMenu;
var
  Exts: TArrayOfString;
  I: Integer;
  BaseKey, LegacyKey: string;
begin
  Exts := GetSupportedExtensions;

  for I := 0 to GetArrayLength(Exts) - 1 do
  begin
    BaseKey := 'Software\Classes\SystemFileAssociations\' + Exts[I] + '\shell\ProExtractor';
    LegacyKey := 'Software\Classes\' + Exts[I] + '\shell\ProExtractor';

    RegDeleteKeyIncludingSubkeys(HKCU, BaseKey);
    RegDeleteKeyIncludingSubkeys(HKCU, LegacyKey);
    if IsAdminInstallMode then
    begin
      RegDeleteKeyIncludingSubkeys(HKLM, BaseKey);
      RegDeleteKeyIncludingSubkeys(HKLM, LegacyKey);
    end;
  end;

  CleanCommandStoreFavorites(HKCU);
  if IsAdminInstallMode then
    CleanCommandStoreFavorites(HKLM);
end;

{ Prosedur pembantu untuk mendaftarkan satu item submenu di dalam menu bertingkat }
procedure AddSubCommand(RootKey: Integer; const BaseKey, CmdId, LabelText, IconValue, ExePath, CliFlag: string);
var
  CmdKey, CommandLine: string;
begin
  CmdKey := BaseKey + '\shell\' + CmdId;
  CommandLine := '"' + ExePath + '" ' + CliFlag + ' "%1"';

  RegWriteStringValue(RootKey, CmdKey, 'MUIVerb', LabelText);
  if IconValue <> '' then
    RegWriteStringValue(RootKey, CmdKey, 'Icon', IconValue);
  RegWriteStringValue(RootKey, CmdKey, 'MultiSelectModel', 'Player');
  RegWriteStringValue(RootKey, CmdKey + '\command', '', CommandLine);
end;

{ Mendaftarkan menu klik kanan lengkap untuk seluruh 8 format arsip }
procedure RegisterContextMenu;
var
  Exts: TArrayOfString;
  I, RootKey: Integer;
  BaseKey, ExePath: string;
begin
  UnregisterContextMenu;

  RootKey := GetTargetRootKey;
  ExePath := ExpandConstant('{app}\ProExtractor.exe');
  Exts := GetSupportedExtensions;

  for I := 0 to GetArrayLength(Exts) - 1 do
  begin
    BaseKey := 'Software\Classes\SystemFileAssociations\' + Exts[I] + '\shell\ProExtractor';

    { Konfigurasi Menu Induk (Cascading Menu) }
    RegWriteStringValue(RootKey, BaseKey, 'MUIVerb', 'Pro Extractor');
    RegWriteStringValue(RootKey, BaseKey, 'Icon', ExePath);
    RegWriteStringValue(RootKey, BaseKey, 'SubCommands', '');
    RegWriteStringValue(RootKey, BaseKey, 'MultiSelectModel', 'Player');

    { Daftarkan Submenu Aksi (selaras dengan setup_registry.py) }
    AddSubCommand(RootKey, BaseKey, 'cmd1', 'Buka Arsip', '', ExePath, '--open');
    AddSubCommand(RootKey, BaseKey, 'cmd2', 'Ekstrak di sini', '', ExePath, '--extract-here');
    AddSubCommand(RootKey, BaseKey, 'cmd3', 'Ekstrak ke folder...', 'imageres.dll,-112', ExePath, '--extract-to-folder');
    AddSubCommand(RootKey, BaseKey, 'cmd5', 'Ekstrak di sini (Hapus ke Recycle Bin)', 'imageres.dll,-54', ExePath, '--extract-here-trash');
    AddSubCommand(RootKey, BaseKey, 'cmd6', 'Ekstrak di sini (Hapus Permanen)', 'imageres.dll,-98', ExePath, '--extract-here-del');
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    RegisterContextMenu;
    Exec(ExpandConstant('{app}\ProExtractor.exe'), '--sync-favorites', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, 0, 0);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    UnregisterContextMenu;
    SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, 0, 0);
  end;
end;