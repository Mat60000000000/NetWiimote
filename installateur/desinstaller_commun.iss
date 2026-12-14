// ---------------------------------------------------------------- desinstallation de A a Z (commune hote / ami)
// Inclus a la fin de [Code] de NetWiimote_hote.iss et NetWiimote_ami.iss (#include). Ils doivent deja definir
// PathWithout(Old, Dir, var Found). Retire tout ce que le setup ET le lanceur ont cree pour ce compte Windows :
//   processus lances depuis le dossier d'installation (lanceur, ponts, agent DSU, sc2dsu, Cemu NetWiimote, diffusion),
//   regles du pare-feu du groupe « NetWiimote » et regles creees par Windows pour un programme de ce dossier (netsh,
//   avec autorisation), dossiers ajoutes au PATH, entree « NetWiimote » de HKCU\...\Run, protocole Discord, dossiers
//   %TEMP%\netwiimote_maj_* de la mise a jour en un clic, puis le dossier d'installation (raccourcis et cle de
//   desinstallation : Inno Setup).
// A la fin : « Supprimer aussi mes reglages NetWiimote ? » Non (defaut) = config\ garde. Oui = config\ supprime ET les
// 4 profils « NetWiimote pont 0..3.xml » ajoutes par le lanceur dans %APPDATA%\Cemu\controllerProfiles (ces 4 fichiers
// precis seulement, jamais le dossier). Le reste de %APPDATA%\Cemu (cles, jeux, sauvegardes, profils de l'utilisateur,
// dossiers controllerProfiles_sauvegarde_NetWiimote_*) n'est JAMAIS touche.
// Parametres (tests, mode silencieux) : /SUPPRIMER_REGLAGES=1|0 (sans question) ; /PAREFEU=retirer|garder|simuler
// (silencieux sans /PAREFEU : garder) ; /NW_CEMU_PROFILS=<dossier> et /NW_TEMP=<dossier> (bancs : autres dossiers).
const
  NW_FW_KEY = 'SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules';
  NW_RUN_KEY = 'Software\Microsoft\Windows\CurrentVersion\Run';
  NW_DISCORD_KEY = 'Software\Classes\discord-1579251571752050708';

var
  NwFwNames, NwFwApps: TArrayOfString;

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

function NwStartsWith(S, Prefix: String): Boolean;
begin
  Result := (Prefix <> '') and (CompareText(Copy(S, 1, Length(Prefix)), Prefix) = 0);
end;

// processus a fermer : lances depuis le dossier d'installation, ou un Python dont la ligne de commande vise ce
// dossier (pont ou lanceur lance par un autre Python que le Python embarque)
function AppProcesses(App: String; var Pids: String): Integer;
var
  Locator, Svc, Items, Item: Variant;
  I: Integer;
  Path, Cmd, PName, Prefix: String;
  Match: Boolean;
begin
  Result := 0;
  Pids := '';
  Prefix := AddBackslash(LongPath(App));
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Svc := Locator.ConnectServer('.', 'root\CIMV2');
    Items := Svc.ExecQuery('SELECT ProcessId, Name, ExecutablePath, CommandLine FROM Win32_Process WHERE ' +
      'Name=''python.exe'' OR Name=''pythonw.exe'' OR Name=''py.exe'' OR Name=''pyw.exe'' OR Name=''sc2dsu.exe'' OR ' +
      'Name=''Cemu.exe'' OR Name=''mediamtx.exe'' OR Name=''ffmpeg.exe'' OR Name=''ffprobe.exe''');
    for I := 0 to Items.Count - 1 do begin
      Item := Items.ItemIndex(I);
      Match := False;
      if not VarIsNull(Item.ExecutablePath) then begin
        Path := LongPath(Item.ExecutablePath);
        Match := NwStartsWith(Path, Prefix);
      end;
      if (not Match) and (not VarIsNull(Item.CommandLine)) then begin
        PName := Item.Name;
        PName := Lowercase(PName);
        Cmd := Item.CommandLine;
        Cmd := Lowercase(Cmd);
        Match := ((PName = 'python.exe') or (PName = 'pythonw.exe') or (PName = 'py.exe') or (PName = 'pyw.exe')) and
          ((Pos(Lowercase(Prefix), Cmd) > 0) or (Pos(Lowercase(AddBackslash(App)), Cmd) > 0));
      end;
      if Match then begin
        Pids := Pids + ' /PID ' + IntToStr(Item.ProcessId);
        Result := Result + 1;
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
  if SuppressibleMsgBox('NetWiimote est encore ouvert (lanceur, Cemu NetWiimote, diffusion, Wiimote ou Steam Controller).' + #13#10 +
       'Le fermer maintenant pour pouvoir le désinstaller ? (une partie en cours dans Cemu NetWiimote sera ' +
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

// ---- pare-feu : lu dans le registre (sans droits), retire avec netsh (une autorisation Windows)
function NwField(V, Key: String): String;
var
  P: Integer;
begin
  Result := '';
  P := Pos('|' + Key + '=', V);
  if P = 0 then exit;
  Result := Copy(V, P + Length(Key) + 2, Length(V));
  P := Pos('|', Result);
  if P > 0 then Result := Copy(Result, 1, P - 1);
end;

procedure NwAddOnce(var A: TArrayOfString; S: String);
var
  I: Integer;
begin
  if S = '' then exit;
  for I := 0 to GetArrayLength(A) - 1 do
    if CompareText(A[I], S) = 0 then exit;
  SetArrayLength(A, GetArrayLength(A) + 1);
  A[GetArrayLength(A) - 1] := S;
end;

// regles NetWiimote : groupe « NetWiimote » (bouton « Configurer le pare-feu ») ou programme de CE dossier (regles
// creees par Windows quand on clique « Autoriser » pour Cemu.exe, pythonw.exe, mediamtx.exe...)
function NwFirewallScan(App: String): Integer;
var
  Names: TArrayOfString;
  I: Integer;
  V, P, Prefix, Prefix2: String;
begin
  Result := 0;
  SetArrayLength(NwFwNames, 0);
  SetArrayLength(NwFwApps, 0);
  Prefix := AddBackslash(LongPath(App));
  Prefix2 := AddBackslash(App);
  if not RegGetValueNames(HKLM, NW_FW_KEY, Names) then exit;
  for I := 0 to GetArrayLength(Names) - 1 do
    if RegQueryStringValue(HKLM, NW_FW_KEY, Names[I], V) then begin
      if Pos('|EmbedCtxt=NetWiimote|', V) > 0 then begin
        NwAddOnce(NwFwNames, NwField(V, 'Name'));
        Result := Result + 1;
      end else begin
        P := NwField(V, 'App');
        if (P <> '') and (NwStartsWith(P, Prefix) or NwStartsWith(P, Prefix2)) then begin
          NwAddOnce(NwFwApps, P);
          Result := Result + 1;
        end;
      end;
    end;
end;

procedure NwRemoveFirewallRules(App: String);
var
  N, I, Code: Integer;
  Param, F: String;
  Lines: TArrayOfString;
begin
  N := NwFirewallScan(App);
  Log('pare-feu : ' + IntToStr(N) + ' regle(s) NetWiimote (' + IntToStr(GetArrayLength(NwFwNames)) + ' nom(s) du groupe, ' +
    IntToStr(GetArrayLength(NwFwApps)) + ' programme(s) du dossier)');
  if N = 0 then exit;
  SetArrayLength(Lines, 1);
  Lines[0] := '@echo off';
  for I := 0 to GetArrayLength(NwFwNames) - 1 do begin
    SetArrayLength(Lines, GetArrayLength(Lines) + 1);
    Lines[GetArrayLength(Lines) - 1] := 'netsh advfirewall firewall delete rule name="' + NwFwNames[I] + '"';
  end;
  for I := 0 to GetArrayLength(NwFwApps) - 1 do begin
    SetArrayLength(Lines, GetArrayLength(Lines) + 1);
    Lines[GetArrayLength(Lines) - 1] := 'netsh advfirewall firewall delete rule name=all program="' + NwFwApps[I] + '"';
  end;
  for I := 1 to GetArrayLength(Lines) - 1 do
    Log('pare-feu : ' + Lines[I]);
  Param := Lowercase(ExpandConstant('{param:PAREFEU|}'));
  if (Param = '') and UninstallSilent then Param := 'garder';
  if Param = 'simuler' then begin
    Log('pare-feu : SIMULATION, rien n''est retire');
    exit;
  end;
  if Param = 'garder' then begin
    Log('pare-feu : regles gardees (parametre /PAREFEU=garder ou mode silencieux)');
    exit;
  end;
  F := ExpandConstant('{tmp}\netwiimote_parefeu.cmd');
  if not SaveStringsToFile(F, Lines, False) then begin
    Log('pare-feu : fichier de commandes impossible a ecrire : ' + F);
    exit;
  end;
  if not ShellExec('runas', ExpandConstant('{sys}\cmd.exe'), '/c "' + F + '"', '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Log('pare-feu : autorisation refusee ou commande impossible (code ' + IntToStr(Code) + ')');
  N := NwFirewallScan(App);
  Log('pare-feu : il reste ' + IntToStr(N) + ' regle(s) NetWiimote');
  if N > 0 then
    SuppressibleMsgBox('Les règles du pare-feu de NetWiimote n''ont pas toutes été retirées (autorisation refusée ?).' + #13#10 +
      'Tu peux les retirer plus tard dans le Pare-feu Windows (groupe NetWiimote, ou programmes du dossier ' + App + ').',
      mbInformation, MB_OK, IDOK);
end;

// ---- PATH, demarrage de Windows, protocole Discord, dossiers temporaires
procedure NwPathRemove(Dir: String);
var
  Old, New: String;
  Found: Boolean;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Old) then exit;
  New := PathWithout(Old, Dir, Found);
  if not Found then exit;                     // notre dossier absent : on ne touche a rien
  if New = '' then RegDeleteValue(HKCU, 'Environment', 'Path')
  else RegWriteExpandStringValue(HKCU, 'Environment', 'Path', New);
  Log('PATH : retire ' + Dir);
end;

function NwOpensThisApp(V, App: String): Boolean;
begin
  Result := Pos('"' + Lowercase(AddBackslash(App) + 'app.py') + '"', Lowercase(V)) > 0;
end;

procedure NwRemoveStartupEntry(App: String);
var
  V: String;
begin
  // entree "NetWiimote" de « Lancer NetWiimote au demarrage de Windows » (HKCU\...\Run) : seulement si elle ouvre CE dossier
  if RegQueryStringValue(HKCU, NW_RUN_KEY, 'NetWiimote', V) then begin
    if NwOpensThisApp(V, App) then begin
      if RegDeleteValue(HKCU, NW_RUN_KEY, 'NetWiimote') then Log('entree de demarrage de Windows retiree : ' + V)
      else Log('entree de demarrage de Windows : suppression impossible : ' + V);
    end else
      Log('entree de demarrage de Windows d''une autre installation, gardee : ' + V);
  end;
end;

procedure NwRemoveDiscordProtocol(App: String);
var
  V: String;
begin
  // beta : protocole discord-1579251571752050708:// (HKCU) : seulement si sa commande ouvre CE dossier
  if RegQueryStringValue(HKCU, NW_DISCORD_KEY + '\shell\open\command', '', V) then begin
    if NwOpensThisApp(V, App) then begin
      if RegDeleteKeyIncludingSubkeys(HKCU, NW_DISCORD_KEY) then Log('protocole Discord retire : ' + V)
      else Log('protocole Discord : suppression impossible : ' + V);
    end else
      Log('protocole Discord d''une autre installation, garde : ' + V);
  end;
end;

procedure NwRemoveUpdateTemp();
var
  T: String;
  F: TFindRec;
begin
  // mise a jour en un clic : %TEMP%\netwiimote_maj_<hasard> (script de remplacement) ; ce prefixe seulement
  T := ExpandConstant('{param:NW_TEMP|}');
  if T = '' then T := GetEnv('TEMP');
  if (T = '') or not DirExists(T) then exit;
  if FindFirst(AddBackslash(T) + 'netwiimote_maj_*', F) then begin
    try
      repeat
        if ((F.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0) and (Pos('netwiimote_maj_', Lowercase(F.Name)) = 1) then begin
          DelTree(AddBackslash(T) + F.Name, True, True, True);
          Log('dossier temporaire retire : ' + AddBackslash(T) + F.Name);
        end;
      until not FindNext(F);
    finally
      FindClose(F);
    end;
  end;
end;

// ---- profils manette du lanceur dans Cemu : CES 4 fichiers seulement, et seulement si l'utilisateur dit Oui
procedure NwRemoveCemuProfiles();
var
  D, F: String;
  I: Integer;
begin
  D := ExpandConstant('{param:NW_CEMU_PROFILS|}');
  if D = '' then D := ExpandConstant('{userappdata}\Cemu\controllerProfiles');
  for I := 0 to 3 do begin
    F := AddBackslash(D) + 'NetWiimote pont ' + IntToStr(I) + '.xml';
    if FileExists(F) then begin
      if DeleteFile(F) then Log('profil Cemu retire : ' + F) else Log('profil Cemu : suppression impossible : ' + F);
    end;
  end;
end;

// ---- garde-fou : jamais de suppression d'un dossier systeme ou personnel (dossier d'installation anormal)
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

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  App, P: String;
  DeleteSettings: Boolean;
begin
  App := ExpandConstant('{app}');
  if CurUninstallStep = usUninstall then begin
    NwRemoveFirewallRules(App);
    NwPathRemove(App + '\sc2dsu');
    NwPathRemove(App + '\tools\ffmpeg\bin');
    NwRemoveStartupEntry(App);
    NwRemoveDiscordProtocol(App);
    NwRemoveUpdateTemp();
  end;
  if CurUninstallStep = usPostUninstall then begin
    P := ExpandConstant('{param:SUPPRIMER_REGLAGES|}');
    if P = '1' then DeleteSettings := True
    else if P = '0' then DeleteSettings := False
    else
      DeleteSettings := SuppressibleMsgBox('Supprimer aussi mes réglages NetWiimote (profil, journaux, configuration) ?' + #13#10#13#10 +
        'Oui : le dossier ' + App + '\config est supprimé, ainsi que les 4 profils manette « NetWiimote pont 0 » à ' +
        '« NetWiimote pont 3 » ajoutés dans Cemu (ces 4 fichiers seulement).' + #13#10 +
        'Non : ils sont gardés pour une prochaine installation.' + #13#10#13#10 +
        'Tes jeux, clés, sauvegardes et autres profils de Cemu (%APPDATA%\Cemu) ne sont jamais touchés.',
        mbConfirmation, MB_YESNO, IDNO) = IDYES;
    if not SafeApp(App) then
      Log('dossier d''installation inattendu, rien supprime en plus : ' + App)
    else if DeleteSettings then begin
      DelTree(App, True, True, True);
      Log('dossier d''installation supprime, reglages compris : ' + App);
    end else begin
      DeleteAllBut(App, 'config');
      Log('reglages gardes : ' + App + '\config');
    end;
    if DeleteSettings then NwRemoveCemuProfiles();
  end;
end;
