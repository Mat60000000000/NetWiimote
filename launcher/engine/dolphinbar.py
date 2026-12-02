"""Bouton « Reparer la Dolphin Bar » : redemarre le peripherique USB de la barre, comme la debrancher et la rebrancher.

Barre trouvee par son identifiant materiel USB : USB\\VID_057E&PID_0306 (ou 0330). En mode 4 elle se presente comme une
Wiimote, avec une interface HID par emplacement (USB\\VID_057E&PID_0306&MI_00..03) sous un parent USB commun : c'est ce
parent (la barre elle-meme) qui est redemarre. Une Wiimote appairee en Bluetooth a le meme VID/PID mais n'est PAS un
peripherique USB (BTHENUM / HID\\{...}) : jamais touchee. Plusieurs barres ou aucune : on ne touche a rien.

Redemarrage : pnputil /restart-device <id> ; si pnputil ne connait pas cette commande (Windows trop ancien) :
Disable-PnpDevice puis Enable-PnpDevice sur le meme id. Les deux demandent les droits administrateur : une fenetre
PowerShell est lancee en administrateur (Windows demande « Oui » a l'ami, UAC).
Limite : le redemarrage refait la detection USB mais ne coupe pas l'alimentation de la barre ; si sa puce est coincee,
seul le debranchement reel la debloque (c'est ce que dit le message en cas d'echec).
"""
import json
import os
import re
import subprocess
import time

NO_WINDOW = 0x08000000
BAR_ID = re.compile(r"^USB\\VID_057E&PID_0(306|330)\\[A-Za-z0-9&_.\-]+$", re.IGNORECASE)

FIND_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$out = @()
$seen = @{}
$devs = @(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match '^USB\\VID_057E&PID_0(306|330)(&MI_\d\d)?\\' })
foreach ($d in $devs) {
  $id = $d.InstanceId
  if ($id -match '&MI_\d\d\\') {
    $p = (Get-PnpDeviceProperty -InstanceId $id -KeyName 'DEVPKEY_Device_Parent').Data
    if ($p -and $p -match '^USB\\VID_057E&PID_0(306|330)\\') { $id = $p } else { continue }
  }
  if ($seen.ContainsKey($id)) { continue }
  $seen[$id] = $true
  $top = Get-PnpDevice -InstanceId $id
  $kids = @($devs | Where-Object { $_.InstanceId -match '&MI_\d\d\\' }).Count
  $out += [pscustomobject]@{ id = $id; name = [string]$top.FriendlyName; status = [string]$top.Status; interfaces = $kids }
}
ConvertTo-Json -Compress -InputObject @($out)
"""

REPAIR_PS = r"""
$ErrorActionPreference = 'Stop'
$script:disabled = $false
$script:back = $false
$id = '__ID__'
$out = '__OUT__'
function Save($ok, $how, $msg) {
  [pscustomobject]@{ ok = $ok; how = $how; message = [string]$msg } | ConvertTo-Json -Compress | Set-Content -Encoding UTF8 -LiteralPath $out
}
try {
  $d = Get-PnpDevice -InstanceId $id
  if (-not $d) { Save $false 'introuvable' 'la barre a disparu avant la reparation'; exit 2 }
  $r = (& pnputil /restart-device "$id" 2>&1 | Out-String)
  if ($LASTEXITCODE -eq 0) { Save $true 'pnputil' $r.Trim(); exit 0 }
  $script:disabled = $true
  Disable-PnpDevice -InstanceId $id -Confirm:$false
  Start-Sleep -Seconds 2
  Enable-PnpDevice -InstanceId $id -Confirm:$false
  $script:disabled = $false
  Save $true 'desactiver-reactiver' ('pnputil : ' + $r.Trim())
  exit 0
} catch {
  $err = $_.Exception.Message
  if ($script:disabled) {
    # jamais laisser la barre desactivee : Windows s'en souviendrait meme apres un rebranchement
    for ($i = 0; $i -lt 3; $i++) {
      try { Start-Sleep -Seconds 1; Enable-PnpDevice -InstanceId $id -Confirm:$false; $script:disabled = $false; $script:back = $true; break } catch { }
    }
  }
  if ($script:disabled) { Save $false 'reste-desactivee' $err }
  elseif ($script:back) { Save $true 'desactiver-reactiver' ('reactivee au 2e essai : ' + $err); exit 0 }
  else { Save $false 'erreur' $err }
  exit 1
}
"""


def _ps(script, prelude="", timeout=60):
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                           prelude + script], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          creationflags=NO_WINDOW, timeout=timeout)


def find_bars(prelude=""):
    """[{"id", "name", "status", "interfaces"}] des Dolphin Bar / adaptateurs USB branches ; ([], erreur) si illisible."""
    try:
        r = _ps(FIND_PS, prelude)
        data = json.loads((r.stdout or "").strip() or "[]")
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return [], "liste des peripheriques illisible (%s)" % e
    data = [data] if isinstance(data, dict) else (data or [])
    bars = [d for d in data if isinstance(d, dict) and BAR_ID.match(str(d.get("id") or ""))]
    return bars, None


def repair(bar_id, work_dir, elevate=True, prelude="", timeout=120):
    """Redemarre la barre. {"ok", "how", "message", "refused"}. elevate=False : sans UAC (banc d'essai)."""
    if not BAR_ID.match(bar_id or ""):
        return {"ok": False, "how": "refuse", "message": "identifiant inattendu, rien touche : %s" % bar_id, "refused": False}
    os.makedirs(work_dir, exist_ok=True)
    out = os.path.join(work_dir, "dolphinbar_resultat.json")
    script = os.path.join(work_dir, "dolphinbar_reparer.ps1")
    try:
        os.remove(out)
    except OSError:
        pass
    body = REPAIR_PS.replace("__ID__", bar_id.replace("'", "''")).replace("__OUT__", out.replace("'", "''"))
    with open(script, "w", encoding="utf-8-sig") as f:
        f.write(prelude + body)
    refused = False
    try:
        if elevate:
            # fenetre PowerShell en administrateur (UAC) ; attend sa fin
            arg = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"%s\"" % script
            r = _ps("try { $p = Start-Process powershell -Verb RunAs -Wait -PassThru -ArgumentList '%s'; exit $p.ExitCode } "
                    "catch { Write-Output ('REFUS ' + $_.Exception.Message); exit 1223 }" % arg.replace("'", "''"),
                    timeout=timeout)
            refused = r.returncode == 1223 or "REFUS" in (r.stdout or "")
        else:
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script],
                           capture_output=True, text=True, creationflags=NO_WINDOW, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "how": "erreur", "message": "lancement impossible (%s)" % e, "refused": False}
    try:
        with open(out, encoding="utf-8-sig") as f:
            res = json.load(f)
    except (OSError, ValueError):
        if refused:
            return {"ok": False, "how": "annule", "message": "demande de Windows refusee (il fallait cliquer « Oui »)",
                    "refused": True}
        return {"ok": False, "how": "erreur", "message": "pas de resultat (fenetre administrateur fermee ?)", "refused": False}
    finally:
        for p in (script,):
            try:
                os.remove(p)
            except OSError:
                pass
    return {"ok": bool(res.get("ok")), "how": res.get("how") or "?", "message": res.get("message") or "", "refused": False}


def run_repair(work_dir, elevate=True, prelude=""):
    """Tout le bouton : trouve LA barre, la redemarre. {"ok", "text", "detail"} (texte pour l'ami)."""
    t0 = time.monotonic()
    bars, err = find_bars(prelude)
    if err:
        return {"ok": False, "text": "Reparation impossible (%s) : debranche la Dolphin Bar et rebranche-la." % err, "detail": err}
    if not bars:
        return {"ok": False, "text": "Aucune Dolphin Bar trouvee sur ce PC : rien n'a ete touche. Debranche la Dolphin Bar et "
                                     "rebranche-la (autre port USB si possible).", "detail": "aucune barre USB VID_057E"}
    if len(bars) > 1:
        return {"ok": False, "text": "%d Dolphin Bar branchees : je ne sais pas laquelle reparer, rien n'a ete touche. Debranche "
                                     "celle de la Wiimote perdue et rebranche-la." % len(bars),
                "detail": ", ".join(b["id"] for b in bars)}
    bar = bars[0]
    r = repair(bar["id"], work_dir, elevate, prelude)
    detail = "barre %s (%s, %s interface(s)) : %s %s" % (bar["id"], bar.get("name") or "?", bar.get("interfaces"), r["how"],
                                                        r["message"])
    if r["ok"]:
        return {"ok": True, "text": "Dolphin Bar redemarree (%.0f s) : appuie sur un bouton de la Wiimote, elle devrait revenir "
                                    "d'ici 10 s. Si elle ne revient pas : debranche la Dolphin Bar et rebranche-la."
                                    % (time.monotonic() - t0), "detail": detail}
    if r["refused"]:
        return {"ok": False, "text": "Reparation annulee : Windows demandait l'autorisation (clique « Oui »). Sinon, debranche "
                                     "la Dolphin Bar et rebranche-la.", "detail": detail}
    if r["how"] == "reste-desactivee":
        return {"ok": False, "text": "La reparation a echoue et la Dolphin Bar est restee desactivee : ouvre le Gestionnaire de "
                                     "peripheriques, clic droit sur « Nintendo RVL-CNT-01 » / « Peripherique USB composite » > "
                                     "Activer, puis debranche la Dolphin Bar et rebranche-la.", "detail": detail}
    return {"ok": False, "text": "La reparation a echoue : debranche la Dolphin Bar et rebranche-la.", "detail": detail}
