# ce_qui_reste.ps1 : que reste-t-il de NetWiimote sur ce PC ? LECTURE SEULE : ne supprime, ne ferme et ne modifie rien.
# A lancer apres la desinstallation (PowerShell, sans droits administrateur) :
#   powershell -NoProfile -ExecutionPolicy Bypass -File ce_qui_reste.ps1
# Resultat : « propre » ou la liste de ce qui reste. Code de sortie : 0 propre, 1 il reste quelque chose.
# Jamais signale comme reste : tes donnees de Cemu (%APPDATA%\Cemu : cles, jeux, sauvegardes, profils), seulement
# rappelees a titre d'information (profils « NetWiimote pont N » et dossiers de sauvegarde que NetWiimote y a mis).
# Parametres (tests) : -Dossier <dossier d'installation> -Temp <dossier temporaire> -CemuProfils <controllerProfiles>
#   -Bureau <dossier> -Menu <dossier> (par defaut : ceux du compte Windows courant).
param(
    [string]$Dossier = (Join-Path $env:LOCALAPPDATA 'NetWiimote'),
    [string]$Temp = $env:TEMP,
    [string]$CemuProfils = (Join-Path $env:APPDATA 'Cemu\controllerProfiles'),
    [string]$Bureau = [Environment]::GetFolderPath('Desktop'),
    [string]$Menu = (Join-Path ([Environment]::GetFolderPath('Programs')) '')
)
$ErrorActionPreference = 'SilentlyContinue'
$AppId = '{6F1C2E7A-4B8D-4E21-9C3F-2A7D5B9E0C41}_is1'
$Discord = 'discord-1579251571752050708'
$Restes = New-Object System.Collections.Generic.List[string]
$Infos = New-Object System.Collections.Generic.List[string]
$Prefixe = ($Dossier.TrimEnd('\') + '\').ToLower()

function Reste([string]$t) { $Restes.Add($t) }
function Info([string]$t) { $Infos.Add($t) }
function DansDossier([string]$p) { $p -and ($p.ToLower().Replace('/', '\').StartsWith($Prefixe)) }

# 1. dossier d'installation (lanceur, Python embarque python\, Cemu NetWiimote cemu\, sc2dsu\, tools\, config\)
if (Test-Path -LiteralPath $Dossier) {
    $contenu = @(Get-ChildItem -LiteralPath $Dossier -Force)
    $autres = @($contenu | Where-Object { $_.Name -ne 'config' })
    if ($autres.Count -eq 0 -and $contenu.Count -gt 0) {
        Info "reglages gardes (tu as repondu Non) : $Dossier\config  (supprime ce dossier a la main si tu n'en veux plus)"
    } else {
        Reste ("dossier d'installation : $Dossier (" + (($contenu | Select-Object -First 8 | ForEach-Object Name) -join ', ') + ')')
    }
}

# 2. cle de desinstallation (Applications installees)
foreach ($h in 'HKCU:', 'HKLM:', 'HKLM:\Software\WOW6432Node') {
    $base = if ($h -eq 'HKLM:\Software\WOW6432Node') { $h } else { "$h\Software" }
    $k = "$base\Microsoft\Windows\CurrentVersion\Uninstall\$AppId"
    if (Test-Path $k) { Reste "cle de desinstallation : $k" }
}

# 3. demarrage de Windows, protocole Discord, PATH
$run = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run').NetWiimote
if ($run) { Reste "demarrage de Windows : HKCU\...\Run\NetWiimote = $run" }
if (Test-Path "HKCU:\Software\Classes\$Discord") { Reste "protocole Discord : HKCU\Software\Classes\$Discord" }
$path = (Get-ItemProperty 'HKCU:\Environment').Path
if ($path) {
    foreach ($e in ($path -split ';')) {
        $x = [Environment]::ExpandEnvironmentVariables($e)
        if ((DansDossier ($x.TrimEnd('\') + '\')) -or $x -match '(?i)\\NetWiimote(\\|$)') { Reste "PATH (compte courant) : $e" }
    }
}

# 4. raccourcis (bureau, menu Demarrer)
foreach ($d in @($Bureau, $Menu)) {
    if ($d -and (Test-Path -LiteralPath $d)) {
        foreach ($n in 'NetWiimote.lnk', 'Cemu NetWiimote.lnk') {
            $f = Join-Path $d $n
            if (Test-Path -LiteralPath $f) { Reste "raccourci : $f" }
        }
        $g = Join-Path $d 'NetWiimote'
        if (Test-Path -LiteralPath $g -PathType Container) { Reste "dossier du menu Demarrer : $g" }
    }
}

# 5. pare-feu : groupe « NetWiimote » ou programme du dossier d'installation (lu dans le registre, sans droits)
$fw = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules'
if ($fw) {
    foreach ($p in $fw.PSObject.Properties) {
        if ($p.Value -isnot [string]) { continue }
        $v = $p.Value
        $nom = ([regex]'\|Name=([^|]*)').Match($v).Groups[1].Value
        $app = ([regex]'(?i)\|App=([^|]*)').Match($v).Groups[1].Value
        if ($v -match '\|EmbedCtxt=NetWiimote\|') { Reste "regle du pare-feu (groupe NetWiimote) : $nom" }
        elseif (DansDossier $app) { Reste "regle du pare-feu (programme NetWiimote) : $nom -> $app" }
    }
}

# 6. taches planifiees (NetWiimote n'en cree pas : verification)
foreach ($t in @(Get-ScheduledTask)) {
    $acts = ($t.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -join ' '
    if ($t.TaskName -match '(?i)netwiimote' -or (DansDossier (($acts.Trim('"', ' ')) -replace '^"', ''))) {
        Reste "tache planifiee : $($t.TaskPath)$($t.TaskName)"
    }
}

# 7. processus lances depuis le dossier d'installation (lanceur, ponts, agent DSU, sc2dsu, Cemu NetWiimote, diffusion)
$noms = 'python.exe', 'pythonw.exe', 'py.exe', 'pyw.exe', 'sc2dsu.exe', 'Cemu.exe', 'mediamtx.exe', 'ffmpeg.exe', 'ffprobe.exe'
foreach ($pr in @(Get-CimInstance Win32_Process | Where-Object { $noms -contains $_.Name })) {
    $vise = (DansDossier $pr.ExecutablePath) -or
            ($pr.Name -match '(?i)^pyw?(thonw?)?\.exe$' -and $pr.CommandLine -and $pr.CommandLine.ToLower().Contains($Prefixe))
    if ($vise) { Reste "processus ouvert : $($pr.Name) (PID $($pr.ProcessId))" }
}

# 8. dossiers temporaires de la mise a jour en un clic
if ($Temp -and (Test-Path -LiteralPath $Temp)) {
    $tmp = @(Get-ChildItem -LiteralPath $Temp -Directory -Filter 'netwiimote_maj_*' -Force)
    if ($tmp.Count -gt 0) { Reste ("dossiers temporaires : $($tmp.Count) x $Temp\netwiimote_maj_*") }
}

# 9. information seulement : Cemu de l'utilisateur (jamais signale comme reste)
if ($CemuProfils -and (Test-Path -LiteralPath $CemuProfils)) {
    $pont = @(0..3 | ForEach-Object { Join-Path $CemuProfils "NetWiimote pont $_.xml" } | Where-Object { Test-Path -LiteralPath $_ })
    if ($pont.Count -gt 0) {
        Info "profils manette « NetWiimote pont N » dans Cemu : $($pont.Count) (gardes si tu as repondu Non ; sans danger)"
    }
    $parent = Split-Path -Parent $CemuProfils
    $sauv = @(Get-ChildItem -LiteralPath $parent -Directory -Filter 'controllerProfiles_sauvegarde_NetWiimote_*' -Force)
    if ($sauv.Count -gt 0) {
        Info "sauvegardes de tes profils Cemu faites par NetWiimote : $($sauv.Count) dossier(s) dans $parent (jamais supprimees : a toi de voir)"
    }
}
Info "Cemu (%APPDATA%\Cemu : cles, jeux, sauvegardes) : jamais touche par la desinstallation."

# resultat
Write-Output "NetWiimote : ce qui reste sur ce PC (lecture seule, rien n'est modifie)"
Write-Output "dossier d'installation verifie : $Dossier"
Write-Output ''
if ($Restes.Count -eq 0) {
    Write-Output 'RESULTAT : propre (plus rien de NetWiimote)'
} else {
    Write-Output "RESULTAT : il reste $($Restes.Count) element(s) :"
    foreach ($r in $Restes) { Write-Output "  - $r" }
}
if ($Infos.Count -gt 0) {
    Write-Output ''
    Write-Output 'Pour information (normal) :'
    foreach ($i in $Infos) { Write-Output "  * $i" }
}
if ($Restes.Count -eq 0) { exit 0 } else { exit 1 }
