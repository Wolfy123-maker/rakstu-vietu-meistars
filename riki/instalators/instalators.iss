; Rakstu vietu meistars: Windows instalētājs (Inno Setup 7).
; Nebūvē ar roku: palaid  python riki\buvet_instalatoru.py  (tas padod ceļus un versiju).
;
;   APP     mape app (programma) no šī repozitorija
;   RT      pārnēsājamā mape, no kuras ņem python, models, bible_src, cache un .exe
;   VERSIJA versija no app\versija.json
;   OUT     kur likt gatavo instalētāju
;
; Instalē lietotāja mapē (%LOCALAPPDATA%\Programs) bez administratora tiesībām,
; lai atjaunināšana no GitHub varētu nomainīt mapi app. Mapi var izvēlēties arī citu
; (piemēram D:), jo kopā vajag ap 10 GB.
; Lietotāja dati (projekti, iestatījumi) ir Dokumentos un atinstalējot paliek.

#ifndef APP
  #define APP "..\..\app"
#endif
#ifndef RT
  #define RT "D:\Rakstu_vietu_meistars v2"
#endif
#ifndef VERSIJA
  #define VERSIJA "0"
#endif
#ifndef OUT
  #define OUT "..\..\dist\instalators"
#endif

#define NOSAUKUMS "Rakstu vietu meistars"
#define EXE "Rakstu vietu meistars.exe"

[Setup]
AppId={{6354E0FD-439A-4B7F-BAC3-9CCA8E998DED}
AppName={#NOSAUKUMS}
AppVersion={#VERSIJA}
AppVerName={#NOSAUKUMS} {#VERSIJA}
AppPublisher=Rakstu vietu meistars
AppPublisherURL=https://github.com/Wolfy123-maker/rakstu-vietu-meistars
AppSupportURL=https://github.com/Wolfy123-maker/rakstu-vietu-meistars
AppUpdatesURL=https://github.com/Wolfy123-maker/rakstu-vietu-meistars/releases
VersionInfoVersion=1.0.0.0
VersionInfoProductTextVersion={#VERSIJA}
DefaultDirName={autopf}\{#NOSAUKUMS}
DefaultGroupName={#NOSAUKUMS}
DisableProgramGroupPage=yes
DisableDirPage=no
DisableWelcomePage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OUT}
OutputBaseFilename=Rakstu_vietu_meistars_instalators_{#VERSIJA}
SetupIconFile={#APP}\logo.ico
UninstallDisplayIcon={app}\{#EXE}
UninstallDisplayName={#NOSAUKUMS}
WizardStyle=modern
; ~10 GB: instalētājs tiek sadalīts setup.exe + .bin failos (visiem jābūt vienā mapē)
DiskSpanning=yes
; ~2 GB daļas, lai der arī FAT32 zibatmiņai (max 4 GB failā)
DiskSliceSize=2000000000
SlicesPerDisk=1
Compression=lzma2/fast
SolidCompression=no
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=no

[Languages]
Name: "lv"; MessagesFile: "Latvian.isl"

[Types]
Name: "pilna"; Description: "Pilna instalēšana (ar gramatikas modeli)"
Name: "maza"; Description: "Bez gramatikas modeļa (4,9 GB mazāk)"
Name: "pielagota"; Description: "Pielāgota"; Flags: iscustom

[Components]
Name: "programma"; Description: "Programma, runas atpazīšana un Bībeles teksti"; Types: pilna maza pielagota; Flags: fixed
Name: "gramatika"; Description: "Gramatikas un atstāstu valodas modelis (Gemma, 4,9 GB)"; Types: pilna

[Tasks]
Name: "darbvirsma"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; programma (bez lietotāja iestatījumiem un Python kešatmiņas)
Source: "{#APP}\*"; DestDir: "{app}\app"; Excludes: "__pycache__,*.pyc,iestatijumi.json,app_vecais_*"; Flags: recursesubdirs createallsubdirs ignoreversion; Components: programma
Source: "{#RT}\{#EXE}"; DestDir: "{app}"; Flags: ignoreversion; Components: programma
Source: "{#RT}\LASI_MANI.txt"; DestDir: "{app}"; Flags: ignoreversion; Components: programma
Source: "{#RT}\Instrukcija - Rakstu vietu meistars.docx"; DestDir: "{app}"; Flags: ignoreversion; Components: programma
; Python ar bibliotēkām (arī NVIDIA, lai strādā ar videokarti)
Source: "{#RT}\python\*"; DestDir: "{app}\python"; Flags: recursesubdirs createallsubdirs ignoreversion; Components: programma
; Bībeles teksti un sagatavotie dati
Source: "{#RT}\bible_src\*"; DestDir: "{app}\bible_src"; Flags: recursesubdirs createallsubdirs ignoreversion; Components: programma
Source: "{#RT}\cache\*"; DestDir: "{app}\cache"; Excludes: "*.log,*.txt,iestatijumi.json"; Flags: recursesubdirs createallsubdirs ignoreversion; Components: programma
; modeļi (jau saspiesti, tāpēc bez papildu saspiešanas)
Source: "{#RT}\models\whisper-lv\*"; DestDir: "{app}\models\whisper-lv"; Flags: recursesubdirs createallsubdirs ignoreversion nocompression; Components: programma
Source: "{#RT}\models\e5\*"; DestDir: "{app}\models\e5"; Flags: recursesubdirs createallsubdirs ignoreversion nocompression; Components: programma
Source: "{#RT}\models\llm\dict\*"; DestDir: "{app}\models\llm\dict"; Flags: recursesubdirs createallsubdirs ignoreversion; Components: programma
Source: "{#RT}\models\llm\llama\*"; DestDir: "{app}\models\llm\llama"; Flags: recursesubdirs createallsubdirs ignoreversion; Components: gramatika
Source: "{#RT}\models\llm\gemma.gguf"; DestDir: "{app}\models\llm"; Flags: ignoreversion nocompression; Components: gramatika

[Icons]
Name: "{autoprograms}\{#NOSAUKUMS}"; Filename: "{app}\{#EXE}"; WorkingDir: "{app}"
Name: "{autoprograms}\{#NOSAUKUMS} - instrukcija"; Filename: "{app}\Instrukcija - Rakstu vietu meistars.docx"
Name: "{autodesktop}\{#NOSAUKUMS}"; Filename: "{app}\{#EXE}"; WorkingDir: "{app}"; Tasks: darbvirsma

[Run]
Filename: "{app}\{#EXE}"; Description: "{cm:LaunchProgram,{#NOSAUKUMS}}"; Flags: nowait postinstall skipifsilent

[InstallDelete]
; vecā programmas versija pirms jaunās instalēšanas (lai nepaliek izdzēsti faili)
Type: filesandordirs; Name: "{app}\app\__pycache__"
Type: filesandordirs; Name: "{app}\app_jauns"

[UninstallDelete]
; tikai programmas faili; Dokumenti\Rakstu vietu meistars un rezultāti paliek
Type: filesandordirs; Name: "{app}\app_vecais_*"
Type: filesandordirs; Name: "{app}\app_jauns"

[CustomMessages]
lv.LaunchProgram=Atvērt %1

[Code]
// Pēc atinstalēšanas izdzēš programmas mapes pilnībā (arī failus, ko pievienoja
// atjaunināšana vai Python), bet ne rezultātus. Ja iestatījumi glabājās programmas
// mapē, tos saglabā kā iestatijumi_rezerve.json.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var A: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    A := ExpandConstant('{app}');
    if FileExists(A + '\app\iestatijumi.json') then
      FileCopy(A + '\app\iestatijumi.json', A + '\iestatijumi_rezerve.json', False);
    DelTree(A + '\app', True, True, True);
    DelTree(A + '\python', True, True, True);
    DelTree(A + '\models', True, True, True);
    DelTree(A + '\bible_src', True, True, True);
    DelTree(A + '\cache', True, True, True);
    RemoveDir(A);
  end;
end;
