; NetWiimote - installateur UNIQUE NetWiimote_Setup.exe (hote ET ami ; etape 5d, unique depuis l'etape E du premier
; lancement guide). Construit par faire_setup_hote.py (verifie le paquet AVANT de compiler). Le role se choisit au
; premier lancement (guide ui\bienvenue.html) et se change avec « Changer de role ».
; Premier lancement guide : config\premier_lancement.json {"a_faire": true} est ecrit SEULEMENT si config\ est absent ou
; vide avant l'installation (installation neuve) ; jamais si un role ou une config existent deja ; beta.json jamais touche.
; Installe dans %LOCALAPPDATA%\NetWiimote, sans droits administrateur :
;   - le lanceur en fichiers + son Python embarque (python\) : comme le setup ami (meme AppId : une seule entree
;     « NetWiimote » dans Windows, un setup remplace l'autre) ;
;   - Cemu NetWiimote (cemu\ = paquet Cemu_hote) : il utilise %APPDATA%\Cemu comme le Cemu officiel ; le setup
;     n'y touche JAMAIS (ni installation, ni desinstallation) ;
;   - en option, chacun detecte (rien a faire / utiliser l'existant / installer notre version / ne pas installer) et
;     telecharge depuis sa source officielle avec empreinte SHA-256 verifiee :
;       sc2dsu   -> {app}\sc2dsu\            (ajoute au PATH de l'utilisateur, retire a la desinstallation)
;       ffmpeg   -> {app}\tools\ffmpeg\bin\  (ajoute au PATH de l'utilisateur, retire a la desinstallation)
;       MediaMTX -> {app}\tools\mediamtx\    (trouve par le lanceur ; aucune cle TLS *.key *.crt *.pem gardee)
; Desinstallation : ferme les programmes lances depuis {app} (lanceur, Cemu NetWiimote, ffmpeg, MediaMTX, sc2dsu),
; demande s'il faut garder les reglages (config\), propose de retirer les regles de pare-feu « NetWiimote »
; (demande d'autorisation Windows si accepte).
; Options de ligne de commande (tests, installation silencieuse) :
;   /SC2DSU=present|telecharger|non   /FFMPEG=present|telecharger|non   /MEDIAMTX=present|telecharger|non
;   desinstalleur : /SUPPRIMER_REGLAGES=1  /PAREFEU=retirer|garder|simuler  (en silencieux : reglages et regles gardes)

#ifndef AppVer
  #define AppVer "0.0.0.0"
#endif
#ifndef Source
  #define Source "sortie\NetWiimote_hote"
#endif
#define Sc2dsuVer "0.3.2"
#define Sc2dsuUrl "https://github.com/KillerPixelCrew/sc2dsu/releases/download/v0.3.2/sc2dsu-v0.3.2-windows-x86_64.exe"
#define Sc2dsuSha "27e0c37af6d0202cf58185ca01772f3fadb15e2c83ae8568f395f2f5150280dd"
; ffmpeg : build « essentials » de gyan.dev (source Windows citee par ffmpeg.org), miroir GitHub officiel GyanD
#define FfmpegVer "9.1"
#define FfmpegUrl "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip"
#define FfmpegSha "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
#define FfmpegExeSha "ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07"
#define FfmpegTop "ffmpeg-9.1-essentials_build"
#define MtxVer "1.21.4"
#define MtxUrl "https://github.com/bluenviron/mediamtx/releases/download/v1.21.4/mediamtx_v1.21.4_windows_amd64.zip"
#define MtxSha "835645b2700ffce4d2b6cb04bfa0aadce95335da6dfc0d7c2114e6da585734f8"
#define MtxExeSha "18ea5e8ddbe561c99262679acd03faab4a284713bda6e8a21319fc1b57f9765e"

[Setup]
AppId={{6F1C2E7A-4B8D-4E21-9C3F-2A7D5B9E0C41}
AppName=NetWiimote
AppVersion={#AppVer}
AppVerName=NetWiimote {#AppVer}
AppPublisher=Mat60
DefaultDirName={localappdata}\NetWiimote
DisableDirPage=yes
DefaultGroupName=NetWiimote
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=sortie
OutputBaseFilename=NetWiimote_Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; logo : installateur\logo\netwiimote.ico (fait depuis logo\logo_netwiimote.png)
SetupIconFile=logo\netwiimote.ico
ChangesEnvironment=yes
UninstallDisplayName=NetWiimote
UninstallDisplayIcon={app}\ui\netwiimote.ico
SetupLogging=yes
ArchiveExtraction=full

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "bureau"; Description: "Créer les raccourcis sur le bureau (NetWiimote et Cemu NetWiimote)"; GroupDescription: "Raccourcis :"

[Files]
; dossier prepare et verifie par faire_setup_hote.py : le lanceur + python\ + cemu\ (paquet Cemu_hote). JAMAIS config\
; (le lanceur le cree ; le role se choisit au premier lancement) ; exclusions repetees ici par securite.
; lancer_launcher.bat et INSTALLER_ET_JOUER.bat sont installes : ils comptent dans l'empreinte du lanceur (meme
; empreinte que l'hote, sinon le test ami disait « Version » orange a tort). maquette* et historique_*.txt : jamais
; (conception, adresses et noms possibles ; deja refuses par verifier_exclusions.py avant la compilation)
Source: "{#Source}\*"; DestDir: "{app}"; Excludes: "\config\*,\LISEZ_MOI.txt,maquette*,historique_*.txt,__pycache__,*.pyc,*.key,*.crt,*.pem,otp.bin,seeprom.bin,keys.txt,\cemu\mlc01\*,settings.xml"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\NetWiimote"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\ui\netwiimote.ico"; Comment: "Jouer à plusieurs avec de vraies Wiimotes"
Name: "{autoprograms}\Cemu NetWiimote"; Filename: "{app}\cemu\lancer_cemu_netwiimote.bat"; WorkingDir: "{app}\cemu"; IconFilename: "{app}\cemu\Cemu.exe"; Comment: "Cemu modifié pour NetWiimote (mêmes jeux et sauvegardes que Cemu)"
Name: "{autodesktop}\NetWiimote"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\ui\netwiimote.ico"; Tasks: bureau
Name: "{autodesktop}\Cemu NetWiimote"; Filename: "{app}\cemu\lancer_cemu_netwiimote.bat"; WorkingDir: "{app}\cemu"; IconFilename: "{app}\cemu\Cemu.exe"; Tasks: bureau

[UninstallDelete]
; tout ce qui est cree APRES l'installation : uniquement DANS le dossier d'installation. config\ : gere par le code.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\engine"
Type: filesandordirs; Name: "{app}\ui"
Type: filesandordirs; Name: "{app}\sc2dsu"
Type: filesandordirs; Name: "{app}\cemu"
Type: filesandordirs; Name: "{app}\tools"
Type: filesandordirs; Name: "{app}\maquette"
Type: filesandordirs; Name: "{app}\ancienne_version"
Type: filesandordirs; Name: "{app}\maj_tmp"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: files; Name: "{app}\*.py"
Type: files; Name: "{app}\*.bat"
Type: files; Name: "{app}\*.txt"

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; Description: "Lancer NetWiimote"; Flags: postinstall nowait skipifsilent

[Code]
const
  NT = 3;                    // outils : 0 sc2dsu, 1 ffmpeg, 2 MediaMTX
  FW_KEY = 'SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules';
var
  TName, TVer, TUrl, TSha, TExeSha, TFile, TParam, TUse: array[0..2] of String;
  TFound, TErr: array[0..2] of String;
  TSame, TGot: array[0..2] of Boolean;
  TMode: array[0..2] of Integer;          // 0 utiliser celui present / rien, 1 telecharger, 2 ne pas installer
  TPage: array[0..2] of TInputOptionWizardPage;
  InfoPage: TOutputMsgWizardPage;
  DownloadPage: TDownloadWizardPage;
  KeepSettings: Boolean;
  FreshConfig: Boolean;                    // config\ absent ou vide avant l'installation : premier lancement guide

function AppDir(): String;
begin
  // {app} n'est pas encore connu dans InitializeWizard : meme valeur (defaut, installation precedente ou /DIR=)
  Result := RemoveBackslashUnlessRoot(WizardDirValue());
end;

function OurDir(I: Integer): String;
begin
  case I of
    0: Result := ExpandConstant('{app}\sc2dsu');
    1: Result := ExpandConstant('{app}\tools\ffmpeg\bin');
  else
    Result := ExpandConstant('{app}\tools\mediamtx');
  end;
end;

function InPath(Exe: String): String;
var
  P, D: String;
  I: Integer;
begin
  Result := '';
  P := GetEnv('PATH') + ';';
  while P <> '' do begin
    I := Pos(';', P);
    D := Trim(Copy(P, 1, I - 1));
    Delete(P, 1, I);
    if (D <> '') and FileExists(AddBackslash(D) + Exe) then begin
      Result := AddBackslash(D) + Exe;
      exit;
    end;
  end;
end;

// meme recherche que le lanceur (engine/friend.py find_sc2dsu) : PATH, puis le dossier de winget
function FindSc2dsu(): String;
var
  F: TFindRec;
  W: String;
begin
  // le notre d'abord (installation precedente : son dossier est en tete du PATH, mais pas forcement dans le PATH de
  // ce processus), puis PATH, puis winget
  if FileExists(AppDir() + '\sc2dsu\sc2dsu.exe') then begin
    Result := AppDir() + '\sc2dsu\sc2dsu.exe';
    exit;
  end;
  Result := InPath('sc2dsu.exe');
  if Result <> '' then exit;
  W := ExpandConstant('{localappdata}\Microsoft\WinGet');
  if FileExists(W + '\Links\sc2dsu.exe') then begin
    Result := W + '\Links\sc2dsu.exe';
    exit;
  end;
  if FindFirst(W + '\Packages\NightHammer1000.sc2dsu_*', F) then begin
    try
      repeat
        if FileExists(W + '\Packages\' + F.Name + '\sc2dsu.exe') then begin
          Result := W + '\Packages\' + F.Name + '\sc2dsu.exe';
          exit;
        end;
      until not FindNext(F);
    finally
      FindClose(F);
    end;
  end;
end;

// le notre d'abord (installation precedente : en tete du PATH de l'utilisateur, mais pas forcement dans le PATH de ce
// processus), puis PATH, puis winget Gyan.FFmpeg (comme engine/stream/tools.py find_ffmpeg)
function FindFfmpeg(): String;
var
  F, G: TFindRec;
  W: String;
begin
  if FileExists(AppDir() + '\tools\ffmpeg\bin\ffmpeg.exe') then begin
    Result := AppDir() + '\tools\ffmpeg\bin\ffmpeg.exe';
    exit;
  end;
  Result := InPath('ffmpeg.exe');
  if Result <> '' then exit;
  W := ExpandConstant('{localappdata}\Microsoft\WinGet\Packages');
  if FindFirst(W + '\Gyan.FFmpeg*', F) then begin
    try
      repeat
        if FindFirst(W + '\' + F.Name + '\ffmpeg-*', G) then begin
          try
            repeat
              if FileExists(W + '\' + F.Name + '\' + G.Name + '\bin\ffmpeg.exe') then
                Result := W + '\' + F.Name + '\' + G.Name + '\bin\ffmpeg.exe';
            until not FindNext(G);
          finally
            FindClose(G);
          end;
        end;
      until (Result <> '') or not FindNext(F);
    finally
      FindClose(F);
    end;
  end;
end;

// meme ordre que le lanceur (find_mediamtx) : tools\mediamtx, dossier MediaMTX a cote, PATH
function FindMediamtx(): String;
begin
  Result := '';
  if FileExists(AppDir() + '\tools\mediamtx\mediamtx.exe') then
    Result := AppDir() + '\tools\mediamtx\mediamtx.exe'
  else if FileExists(ExtractFileDir(AppDir()) + '\MediaMTX\mediamtx.exe') then
    Result := ExtractFileDir(AppDir()) + '\MediaMTX\mediamtx.exe'
  else
    Result := InPath('mediamtx.exe');
end;

function SameFile(Path, Sha: String): Boolean;
begin
  Result := False;
  if (Path = '') or (Sha = '') then exit;
  try
    Result := Lowercase(GetSHA256OfFile(Path)) = Sha;
  except
    Result := False;
  end;
end;

procedure InitTools();
begin
  TName[0] := 'sc2dsu'; TVer[0] := '{#Sc2dsuVer}'; TUrl[0] := '{#Sc2dsuUrl}'; TSha[0] := '{#Sc2dsuSha}';
  TExeSha[0] := '{#Sc2dsuSha}'; TFile[0] := 'sc2dsu.exe'; TParam[0] := 'SC2DSU';
  TUse[0] := 'sert seulement si tu joues avec un Steam Controller sur ce PC (« Mes manettes »).';
  TName[1] := 'ffmpeg'; TVer[1] := '{#FfmpegVer}'; TUrl[1] := '{#FfmpegUrl}'; TSha[1] := '{#FfmpegSha}';
  TExeSha[1] := '{#FfmpegExeSha}'; TFile[1] := 'ffmpeg.zip'; TParam[1] := 'FFMPEG';
  TUse[1] := 'sert à diffuser l''écran du GamePad (et le son) aux amis.';
  TName[2] := 'MediaMTX'; TVer[2] := '{#MtxVer}'; TUrl[2] := '{#MtxUrl}'; TSha[2] := '{#MtxSha}';
  TExeSha[2] := '{#MtxExeSha}'; TFile[2] := 'mediamtx.zip'; TParam[2] := 'MEDIAMTX';
  TUse[2] := 'sert à diffuser l''écran du GamePad aux amis (serveur de diffusion).';
  TFound[0] := FindSc2dsu();
  TFound[1] := FindFfmpeg();
  TFound[2] := FindMediamtx();
end;

procedure InitializeWizard();
var
  I: Integer;
  Desc, Src: String;
begin
  InitTools();
  InfoPage := CreateOutputMsgPage(wpWelcome, 'Cemu et tes jeux', 'À lire avant d''installer',
    'NetWiimote ne fournit ni jeux ni clés. Si tu utilises déjà Cemu, rien à faire. ' +
    'Sinon, lance Cemu NetWiimote une fois et suis son assistant.' + #13#10#13#10 +
    'Cemu NetWiimote utilise le même dossier que Cemu (%APPDATA%\Cemu : clés, jeux, sauvegardes). ' +
    'Cette installation n''y touche jamais, ni sa désinstallation.');
  for I := 0 to NT - 1 do begin
    TSame[I] := SameFile(TFound[I], TExeSha[I]);
    TGot[I] := False;
    TErr[I] := '';
    if I = 0 then Src := 'son GitHub officiel'
    else if I = 1 then Src := 'gyan.dev, build officiel pour Windows'
    else Src := 'son GitHub officiel';
    if TFound[I] = '' then
      Desc := TName[I] + ' ' + TUse[I] + ' Il n''est pas installé sur ce PC.'
    else if TSame[I] then
      Desc := TName[I] + ' ' + TVer[I] + ' est déjà installé (' + TFound[I] + ') : rien à faire.'
    else
      Desc := TName[I] + ' ' + TUse[I] + ' Un ' + TName[I] + ' est déjà installé (' + TFound[I] +
        '), différent de la version ' + TVer[I] + '.';
    if I = 0 then
      TPage[I] := CreateInputOptionPage(wpSelectTasks, TName[I], Desc, 'Choisis, puis clique sur Suivant.', True, False)
    else
      TPage[I] := CreateInputOptionPage(TPage[I - 1].ID, TName[I], Desc, 'Choisis, puis clique sur Suivant.', True, False);
    if TFound[I] = '' then begin
      TPage[I].Add('Télécharger et installer ' + TName[I] + ' ' + TVer[I] + ' (depuis ' + Src + ')');
      TPage[I].Add('Ne pas l''installer');
    end else if TSame[I] then
      TPage[I].Add('Utiliser celui déjà présent')
    else begin
      TPage[I].Add('Utiliser celui déjà présent');
      TPage[I].Add('Installer ' + TName[I] + ' ' + TVer[I] + ' pour NetWiimote (téléchargé depuis ' + Src + ')');
    end;
    TPage[I].SelectedValueIndex := 0;
  end;
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), 'Téléchargement des outils choisis...', nil);
end;

// 0 = utiliser celui present (ou rien), 1 = telecharger, 2 = ne pas installer
function Choice(I: Integer): Integer;
var
  Param: String;
begin
  Param := Lowercase(ExpandConstant('{param:' + TParam[I] + '|}'));
  if Param = 'telecharger' then Result := 1
  else if Param = 'non' then Result := 2
  else if Param = 'present' then Result := 0
  else if TFound[I] = '' then begin
    if TPage[I].SelectedValueIndex = 0 then Result := 1 else Result := 2;
  end else if TSame[I] then Result := 0
  else if TPage[I].SelectedValueIndex = 1 then Result := 1
  else Result := 0;
end;

procedure DownloadOne(I: Integer; WithPage: Boolean);
begin
  if TGot[I] or (TMode[I] <> 1) then exit;
  try
    if WithPage then begin
      DownloadPage.Clear;
      DownloadPage.Add(TUrl[I], TFile[I], TSha[I]);
      DownloadPage.Download;
    end else
      DownloadTemporaryFile(TUrl[I], TFile[I], TSha[I], nil);
    TGot[I] := True;
    Log(TName[I] + ' : telecharge, empreinte verifiee');
  except
    TErr[I] := 'téléchargement : ' + GetExceptionMessage;
    Log(TName[I] + ' : telechargement echoue : ' + GetExceptionMessage);
    TMode[I] := 2;
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  I: Integer;
begin
  Result := True;
  if (CurPageID = wpReady) and not WizardSilent() then begin
    DownloadPage.Show;
    try
      for I := 0 to NT - 1 do begin
        TMode[I] := Choice(I);
        DownloadOne(I, True);
      end;
    finally
      DownloadPage.Hide;
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  I: Integer;
begin
  Result := '';
  for I := 0 to NT - 1 do begin
    if not TGot[I] and (TErr[I] = '') then begin
      TMode[I] := Choice(I);
      DownloadOne(I, False);                 // installation silencieuse (pas de page de telechargement)
    end;
    Log(TName[I] + ' : trouve=' + TFound[I] + ' identique=' + IntToStr(Ord(TSame[I])) + ' choix=' + IntToStr(TMode[I]));
  end;
end;

// PATH de l'utilisateur (HKCU\Environment) : notre dossier en tete, ou retire. Les autres entrees sont gardees TELLES
// QUELLES (entrees vides, « ; » final) ; rien n'est ecrit si notre dossier n'y est pas. (code du setup ami, valide)
function PathWithout(Path, Dir: String; var Found: Boolean): String;
var
  Rest, Seg: String;
  I: Integer;
  More, First: Boolean;
begin
  Result := '';
  Found := False;
  First := True;
  Rest := Path;
  repeat
    I := Pos(';', Rest);
    if I > 0 then begin
      Seg := Copy(Rest, 1, I - 1);
      Delete(Rest, 1, I);
      More := True;
    end else begin
      Seg := Rest;
      Rest := '';
      More := False;
    end;
    if (Trim(Seg) <> '') and (CompareText(RemoveBackslashUnlessRoot(Trim(Seg)), RemoveBackslashUnlessRoot(Dir)) = 0) then
      Found := True
    else begin
      if not First then Result := Result + ';';
      Result := Result + Seg;
      First := False;
    end;
  until not More;
end;

procedure AddToPath(Dir: String);
var
  Old, Rest: String;
  Found: Boolean;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Old) then Old := '';
  Rest := PathWithout(Old, Dir, Found);
  if Old = '' then
    RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Dir)
  else
    RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Dir + ';' + Rest);
end;

procedure RemoveFromPath(Dir: String);
var
  Old, New: String;
  Found: Boolean;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Old) then exit;
  New := PathWithout(Old, Dir, Found);
  if not Found then exit;                     // notre dossier absent : on ne touche a rien
  if New = '' then RegDeleteValue(HKCU, 'Environment', 'Path')
  else RegWriteExpandStringValue(HKCU, 'Environment', 'Path', New);
end;

// decompresse une archive zip telechargee dans {tmp}\<Dest> (extracteur d'Inno, sinon tar.exe de Windows)
function Unzip(ZipName, Dest: String): Boolean;
var
  Code: Integer;
begin
  Result := False;
  DelTree(Dest, True, True, True);
  ForceDirectories(Dest);
  try
    ExtractArchive(ZipName, Dest, '', True, nil);
    Result := True;
  except
    Log('extracteur Inno : ' + GetExceptionMessage + ' ; essai avec tar.exe');
    Result := Exec(ExpandConstant('{sys}\tar.exe'), '-xf "' + ZipName + '" -C "' + Dest + '"', '', SW_HIDE,
      ewWaitUntilTerminated, Code) and (Code = 0);
  end;
end;

// jamais de cle ou certificat TLS dans le dossier de MediaMTX
procedure DeleteKeys(Dir: String);
var
  F: TFindRec;
  E: String;
begin
  if FindFirst(Dir + '\*', F) then begin
    try
      repeat
        E := Lowercase(ExtractFileExt(F.Name));
        if ((F.Attributes and FILE_ATTRIBUTE_DIRECTORY) = 0) and ((E = '.key') or (E = '.crt') or (E = '.pem')) then begin
          DeleteFile(Dir + '\' + F.Name);
          Log('MediaMTX : cle/certificat retire : ' + F.Name);
        end;
      until not FindNext(F);
    finally
      FindClose(F);
    end;
  end;
end;

function CopyChecked(Src, Dst, Sha: String): Boolean;
begin
  Result := FileCopy(Src, Dst, False);
  if Result and (Sha <> '') then
    Result := SameFile(Dst, Sha);
end;

procedure InstallTool(I: Integer);
var
  Dir, X: String;
begin
  if (TMode[I] <> 1) or not TGot[I] then exit;
  Dir := OurDir(I);
  ForceDirectories(Dir);
  if I = 0 then begin
    if CopyChecked(ExpandConstant('{tmp}\sc2dsu.exe'), Dir + '\sc2dsu.exe', TExeSha[0]) then AddToPath(Dir)
    else TErr[0] := 'copie impossible (sc2dsu déjà lancé ?)';
  end else if I = 1 then begin
    X := ExpandConstant('{tmp}\ffx');
    if not Unzip(ExpandConstant('{tmp}\ffmpeg.zip'), X) then TErr[1] := 'archive illisible'
    else if not CopyChecked(X + '\{#FfmpegTop}\bin\ffmpeg.exe', Dir + '\ffmpeg.exe', TExeSha[1]) then
      TErr[1] := 'copie impossible (ffmpeg déjà lancé ?)'
    else begin
      FileCopy(X + '\{#FfmpegTop}\bin\ffprobe.exe', Dir + '\ffprobe.exe', False);
      FileCopy(X + '\{#FfmpegTop}\LICENSE', ExtractFileDir(Dir) + '\LICENSE.txt', False);
      AddToPath(Dir);
    end;
    DelTree(X, True, True, True);
  end else begin
    X := ExpandConstant('{tmp}\mtx');
    if not Unzip(ExpandConstant('{tmp}\mediamtx.zip'), X) then TErr[2] := 'archive illisible'
    else if not CopyChecked(X + '\mediamtx.exe', Dir + '\mediamtx.exe', TExeSha[2]) then
      TErr[2] := 'copie impossible (MediaMTX déjà lancé ?)'
    else begin
      FileCopy(X + '\mediamtx.yml', Dir + '\mediamtx.yml', False);
      FileCopy(X + '\LICENSE', Dir + '\LICENSE', False);
    end;
    DeleteKeys(Dir);
    DelTree(X, True, True, True);
  end;
  if TErr[I] = '' then Log(TName[I] + ' : installe dans ' + Dir);
end;

// config\ absent, ou dossier vide : installation neuve (aucun role, aucun reglage)
function ConfigEmpty(): Boolean;
var
  Dir: String;
  FR: TFindRec;
begin
  Dir := ExpandConstant('{app}\config');
  Result := True;
  if not DirExists(Dir) then exit;
  if FindFirst(Dir + '\*', FR) then begin
    try
      repeat
        if (FR.Name <> '.') and (FR.Name <> '..') then begin
          Result := False;
          break;
        end;
      until not FindNext(FR);
    finally
      FindClose(FR);
    end;
  end;
end;

procedure WriteFirstRun();
var
  Dir: String;
begin
  Dir := ExpandConstant('{app}\config');
  if not ConfigEmpty() then begin
    Log('premier lancement guide : config\ deja rempli entre-temps, rien ecrit');
    exit;
  end;
  ForceDirectories(Dir);
  if SaveStringToFile(Dir + '\premier_lancement.json', '{"a_faire": true}' + Chr(13) + Chr(10), False) then
    Log('premier lancement guide : config\premier_lancement.json ecrit (installation neuve)')
  else
    Log('premier lancement guide : ecriture impossible (le lanceur ouvrira la page habituelle)');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  I: Integer;
  Msg: String;
begin
  if CurStep = ssInstall then begin
    FreshConfig := ConfigEmpty();
    if FreshConfig then Log('premier lancement guide : installation neuve (config\ absent ou vide)')
    else Log('premier lancement guide : config\ existe deja (role ou reglages) : rien ecrit');
  end;
  if CurStep = ssPostInstall then begin
    if FreshConfig then WriteFirstRun();
    Msg := '';
    for I := 0 to NT - 1 do begin
      InstallTool(I);
      if TErr[I] <> '' then begin
        Log(TName[I] + ' : ERREUR ' + TErr[I]);
        Msg := Msg + '- ' + TName[I] + ' : ' + TErr[I] + #13#10;
      end;
    end;
    if Msg <> '' then
      SuppressibleMsgBox('Certains outils n''ont pas pu être installés :' + #13#10 + Msg +
        'NetWiimote marche quand même (Wiimotes). Relance l''installation plus tard pour les ajouter.',
        mbInformation, MB_OK, IDOK);
  end;
end;

// ---------------------------------------------------------------- desinstallation
function GetLongPathName(lpszShortPath: String; lpszLongPath: String; cchBuffer: DWORD): DWORD;
  external 'GetLongPathNameW@kernel32.dll stdcall';

function LongPath(P: String): String;
var
  Buf: String;
  N: DWORD;
begin
  Result := P;
  SetLength(Buf, 1024);
  N := GetLongPathName(P, Buf, 1024);
  if (N > 0) and (N < 1024) then Result := Copy(Buf, 1, N);
end;

// programmes lances DEPUIS le dossier d'installation : leurs fichiers sont verrouilles tant qu'ils tournent
function AppProcesses(App: String; var Pids: String): Integer;
var
  Locator, Svc, Items, Item: Variant;
  I: Integer;
  Path, Prefix: String;
begin
  Result := 0;
  Pids := '';
  Prefix := AddBackslash(LongPath(App));
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Svc := Locator.ConnectServer('.', 'root\CIMV2');
    Items := Svc.ExecQuery('SELECT ProcessId, ExecutablePath FROM Win32_Process WHERE Name=''python.exe'' OR ' +
      'Name=''pythonw.exe'' OR Name=''sc2dsu.exe'' OR Name=''Cemu.exe'' OR Name=''mediamtx.exe'' OR ' +
      'Name=''ffmpeg.exe'' OR Name=''ffprobe.exe''');
    for I := 0 to Items.Count - 1 do begin
      Item := Items.ItemIndex(I);
      if not VarIsNull(Item.ExecutablePath) then begin
        Path := LongPath(Item.ExecutablePath);
        if CompareText(Copy(Path, 1, Length(Prefix)), Prefix) = 0 then begin
          Pids := Pids + ' /PID ' + IntToStr(Item.ProcessId);
          Result := Result + 1;
        end;
      end;
    end;
  except
    Log('liste des processus impossible : ' + GetExceptionMessage);
  end;
end;

function InitializeUninstall(): Boolean;
var
  App, Pids: String;
  N, Code: Integer;
begin
  Result := True;
  App := ExpandConstant('{app}');
  N := AppProcesses(App, Pids);
  if N = 0 then exit;
  Log('programmes NetWiimote ouverts :' + Pids);
  if SuppressibleMsgBox('NetWiimote est encore ouvert (lanceur, Cemu NetWiimote, diffusion, Wiimote ou Steam Controller).' +
       Chr(13) + Chr(10) + 'Le fermer maintenant pour pouvoir le désinstaller ? (une partie en cours dans Cemu NetWiimote sera ' +
       'fermée sans sauvegarder)', mbConfirmation, MB_YESNO, IDYES) <> IDYES then begin
    Result := False;
    exit;
  end;
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T' + Pids, '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(1500);
  if AppProcesses(App, Pids) > 0 then begin
    SuppressibleMsgBox('NetWiimote n''a pas pu être fermé. Ferme-le (ou redémarre le PC), puis relance la désinstallation.',
      mbError, MB_OK, IDOK);
    Result := False;
  end;
end;

// regles du pare-feu du groupe « NetWiimote » (lues dans le registre, sans droits administrateur)
function FirewallRuleCount(): Integer;
var
  Names: TArrayOfString;
  I: Integer;
  V: String;
begin
  Result := 0;
  if not RegGetValueNames(HKLM, FW_KEY, Names) then exit;
  for I := 0 to GetArrayLength(Names) - 1 do
    if RegQueryStringValue(HKLM, FW_KEY, Names[I], V) then
      if Pos('|EmbedCtxt=NetWiimote|', V) > 0 then Result := Result + 1;
end;

procedure RemoveFirewallRules();
var
  N, Code: Integer;
  Param, Cmd: String;
  Remove: Boolean;
begin
  N := FirewallRuleCount();
  Log('pare-feu : ' + IntToStr(N) + ' regle(s) du groupe NetWiimote');
  if N = 0 then exit;
  Param := Lowercase(ExpandConstant('{param:PAREFEU|}'));
  if Param = 'retirer' then Remove := True
  else if (Param = 'garder') or (Param = 'simuler') then Remove := False
  else
    Remove := SuppressibleMsgBox('Retirer aussi les ' + IntToStr(N) + ' règles du pare-feu « NetWiimote » de ce PC ?' + #13#10 +
      'Oui : Windows va demander l''autorisation (fenêtre Oui / Non).' + #13#10 +
      'Non : elles restent (utile si tu réinstalles NetWiimote).', mbConfirmation, MB_YESNO, IDNO) = IDYES;
  Cmd := '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "Remove-NetFirewallRule -Group ''NetWiimote''"';
  if Param = 'simuler' then begin
    Log('pare-feu : SIMULATION, commande qui serait lancee avec autorisation : powershell.exe ' + Cmd);
    exit;
  end;
  if not Remove then begin
    Log('pare-feu : regles gardees');
    exit;
  end;
  if not ShellExec('runas', 'powershell.exe', Cmd, '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Log('pare-feu : autorisation refusee ou PowerShell impossible (code ' + IntToStr(Code) + ')');
  N := FirewallRuleCount();
  Log('pare-feu : il reste ' + IntToStr(N) + ' regle(s) NetWiimote');
  if N > 0 then
    SuppressibleMsgBox('Les règles du pare-feu « NetWiimote » n''ont pas été retirées (autorisation refusée ?).' + #13#10 +
      'Tu peux les retirer plus tard dans le Pare-feu Windows (groupe NetWiimote).', mbInformation, MB_OK, IDOK);
end;

// garde-fou : jamais de suppression d'un dossier systeme ou personnel (dossier d'installation anormal)
function SafeApp(App: String): Boolean;
var
  A: String;
begin
  A := RemoveBackslashUnlessRoot(LongPath(App));
  Result := (Length(A) > 3) and (DirExists(A)) and
    (CompareText(A, RemoveBackslashUnlessRoot(LongPath(ExpandConstant('{localappdata}')))) <> 0) and
    (CompareText(A, RemoveBackslashUnlessRoot(LongPath(ExpandConstant('{userappdata}')))) <> 0) and
    (CompareText(A, RemoveBackslashUnlessRoot(LongPath(ExpandConstant('{userappdata}\Cemu')))) <> 0) and
    (Pos(Lowercase(AddBackslash(LongPath(ExpandConstant('{userappdata}\Cemu')))), Lowercase(AddBackslash(A))) <> 1) and
    (CompareText(A, RemoveBackslashUnlessRoot(LongPath(ExpandConstant('{%USERPROFILE}')))) <> 0) and
    (CompareText(A, RemoveBackslashUnlessRoot(LongPath(ExpandConstant('{userdesktop}')))) <> 0) and
    (CompareText(A, RemoveBackslashUnlessRoot(LongPath(ExpandConstant('{userdocs}')))) <> 0) and
    (CompareText(A, RemoveBackslashUnlessRoot(LongPath(ExpandConstant('{win}')))) <> 0) and
    (CompareText(A, RemoveBackslashUnlessRoot(LongPath(ExpandConstant('{commonpf}')))) <> 0);
end;

procedure DeleteAllBut(Dir, Keep: String);
var
  F: TFindRec;
begin
  if FindFirst(Dir + '\*', F) then begin
    try
      repeat
        if (F.Name <> '.') and (F.Name <> '..') and (CompareText(F.Name, Keep) <> 0) then begin
          if (F.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0 then DelTree(Dir + '\' + F.Name, True, True, True)
          else DeleteFile(Dir + '\' + F.Name);
        end;
      until not FindNext(F);
    finally
      FindClose(F);
    end;
  end;
end;

procedure RemoveStartupEntry(App: String);
var
  V: String;
begin
  // etape 12 : entree "NetWiimote" de la case "Lancer NetWiimote au demarrage de Windows" (HKCU\...\Run, compte
  // courant). Retiree seulement si elle ouvre CE dossier ("<App>\app.py") : jamais celle d'une autre installation.
  if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'NetWiimote', V) then begin
    if Pos('"' + Lowercase(AddBackslash(App) + 'app.py') + '"', Lowercase(V)) > 0 then begin
      if RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'NetWiimote') then
        Log('entree de demarrage de Windows retiree : ' + V)
      else
        Log('entree de demarrage de Windows : suppression impossible : ' + V);
    end else
      Log('entree de demarrage de Windows d''une autre installation, gardee : ' + V);
  end;
end;

procedure RemoveDiscordProtocol(App: String);
var
  V: String;
begin
  // beta : protocole discord-1579251571752050708:// de la case "Accepter les invitations Discord" (HKCU, compte
  // courant). Retire seulement si sa commande ouvre CE dossier ("<App>\app.py") : jamais celui d'une autre installation.
  if RegQueryStringValue(HKCU, 'Software\Classes\discord-1579251571752050708\shell\open\command', '', V) then begin
    if Pos('"' + Lowercase(AddBackslash(App) + 'app.py') + '"', Lowercase(V)) > 0 then begin
      if RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Classes\discord-1579251571752050708') then
        Log('protocole Discord retire : ' + V)
      else
        Log('protocole Discord : suppression impossible : ' + V);
    end else
      Log('protocole Discord d''une autre installation, garde : ' + V);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  App: String;
begin
  App := ExpandConstant('{app}');
  if CurUninstallStep = usUninstall then begin
    if ExpandConstant('{param:SUPPRIMER_REGLAGES|0}') = '1' then
      KeepSettings := False
    else
      KeepSettings := SuppressibleMsgBox('Garder tes réglages et ton profil (code de session, noms des amis, réseaux du pare-feu...) ?' + #13#10 +
        'Oui : ils resteront dans ' + App + '\config pour une prochaine installation.' + #13#10 +
        'Non : tout est supprimé.' + #13#10#13#10 +
        'Tes jeux, clés et sauvegardes de Cemu (%APPDATA%\Cemu) ne sont jamais touchés.', mbConfirmation, MB_YESNO, IDYES) = IDYES;
    RemoveFirewallRules();
    RemoveFromPath(App + '\sc2dsu');
    RemoveFromPath(App + '\tools\ffmpeg\bin');
    RemoveStartupEntry(App);
    RemoveDiscordProtocol(App);
  end;
  if CurUninstallStep = usPostUninstall then begin
    if not SafeApp(App) then
      Log('dossier d''installation inattendu, rien supprime en plus : ' + App)
    else if KeepSettings then begin
      DeleteAllBut(App, 'config');
      Log('reglages gardes : ' + App + '\config');
    end else
      DelTree(App, True, True, True);
  end;
end;
