"""MDM Smart: automazioni create dall'AI in modo "guidato".

Il modello piccolo sbagliava spesso a scrivere lo YAML. Qui NON scrive YAML:
compila un modulo (JSON con schema fisso) in cui può scegliere SOLO fra i
dispositivi che esistono davvero e fra azioni già pronte. L'automazione la
costruisco io da quel modulo, la controllo e la creo già SPENTA.
"""
from __future__ import annotations

import re

from homeassistant.core import HomeAssistant

DOMINI_DISPOSITIVI = ("light", "switch", "climate", "cover", "sensor", "binary_sensor", "alarm_control_panel",
                      "valve", "input_boolean", "input_number", "person", "scene", "script", "lock", "fan",
                      "humidifier", "media_player", "sun", "device_tracker", "weather")
AZIONI = ["accendi", "spegni", "inverti", "apri", "chiudi", "imposta_temperatura", "imposta_luminosita",
          "inserisci_allarme_casa", "inserisci_allarme_totale", "inserisci_allarme_notte", "disinserisci_allarme",
          "notifica_app", "notifica_telefono", "attendi_minuti", "attiva_scena"]
DOMANDA = re.compile(r"^\s*(quali|quale|come|perch|cosa|che cosa|chi|quant|dove|spiega|dimmi|mostra|elenca|c'è|ci sono)", re.I)
AUTOMAZIONE = re.compile(r"\b(quando|alle \d|ogni|se |appena|accend|speng|avvis|notific|automazion|apri|chiud|attiv|disattiv|inserisc|disinserisc|tramonto|alba)", re.I)

REGOLE_GUIDATA = """Compila il modulo dell'automazione richiesta dal tecnico (rispondi SOLO con il JSON).
- "quando": cosa fa partire l'automazione. tipo: cambia_stato (dispositivo + nuovo_stato, per_minuti se deve restare così),
  ora (ora "HH:MM"), alba / tramonto (sfasamento_minuti, negativo = prima), sopra / sotto (dispositivo + valore).
- "solo_se": condizioni (può essere vuoto). tipo: stato (dispositivo + stato), fascia_oraria (dalle, alle "HH:MM"),
  sopra / sotto (dispositivo + valore), buio, giorno.
- "fai": azioni in ordine. accendi/spegni/inverti/apri/chiudi (dispositivo), imposta_temperatura (dispositivo clima + valore),
  imposta_luminosita (luce + valore 0-100), inserisci_allarme_* / disinserisci_allarme (dispositivo allarme),
  notifica_app / notifica_telefono (testo), attendi_minuti (valore), attiva_scena (dispositivo scena).
- Stati: per porte/finestre/movimento usa "on" (aperto/rilevato) o "off"; per le persone "home" o "not_home".
- Scegli i dispositivi SOLO dall'elenco. Non usare caldaia, valvole e clima del riscaldamento: li gestisce MDM Riscaldamento.
- "spiegazione": in una riga, in italiano, cosa fa."""

RILEGGI = """Il tecnico ha chiesto: {domanda}

L'automazione preparata fa questo:
{descrizione}

Fa ESATTAMENTE quello che è stato chiesto (momento giusto, condizioni giuste, dispositivi giusti, niente di mancante)?
Se sì rispondi solo: OK
Se no rispondi con una sola riga che dice cosa cambiare."""

STATI = {"acceso": "on", "accesa": "on", "aperto": "on", "aperta": "on", "rilevato": "on", "on": "on",
         "spento": "off", "spenta": "off", "chiuso": "off", "chiusa": "off", "off": "off",
         "in casa": "home", "a casa": "home", "casa": "home", "home": "home", "fuori": "not_home",
         "fuori casa": "not_home", "via": "not_home", "not_home": "not_home"}


def e_automazione(domanda: str) -> bool:
    return bool(AUTOMAZIONE.search(domanda)) and not DOMANDA.search(domanda)


def _parole(t: str) -> set[str]:
    import unicodedata

    t = unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()
    return {w for w in re.split(r"[^a-z0-9]+", t) if len(w) >= 3} - {
        "crea", "creami", "una", "automazione", "quando", "che", "mi", "della", "dello", "delle", "del", "con",
        "accendi", "accende", "spegni", "spegne", "alle", "ogni", "per", "tramonto", "alba", "minuti", "ore", "the"}


def _utili(hass: HomeAssistant) -> list:
    """Dispositivi veri: niente impostazioni interne (es. 'Do not disturb') né diagnostica."""
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    out = []
    for st in hass.states.async_all():
        if st.domain not in DOMINI_DISPOSITIVI or st.entity_id.startswith(("sensor.mdm_", "sensor.riscaldamento_")):
            continue
        e = reg.async_get(st.entity_id)
        if e and (e.entity_category is not None or e.hidden_by is not None):
            continue
        out.append(st)
    return out


def dispositivi(hass: HomeAssistant, domanda: str = "") -> list[str]:
    """I dispositivi fra cui il modello può scegliere: se la richiesta nomina qualcosa,
    solo quelli che gli somigliano (molto più facile per un modello piccolo)."""
    tutti = _utili(hass)
    parole = _parole(domanda)
    punteggi = []
    for st in tutti:
        p = len(parole & (_parole(st.name or "") | _parole(st.entity_id.replace(".", " "))))
        if p:
            punteggi.append((p, st.entity_id))
    sempre = [s.entity_id for s in tutti if s.domain in ("sun", "person", "alarm_control_panel")]
    if len(punteggi) >= 1:
        scelti = [e for _, e in sorted(punteggi, key=lambda x: -x[0])][:40]
        return list(dict.fromkeys(scelti + sempre))
    return sorted(s.entity_id for s in tutti)[:400]


def suggeriti(hass: HomeAssistant, domanda: str) -> str:
    righe = []
    for eid in dispositivi(hass, domanda)[:25]:
        st = hass.states.get(eid)
        righe.append(f"- {st.name if st else eid} ({eid})")
    return "\n".join(righe)


def coerente(domanda: str, m: dict) -> list[str]:
    """Controllo semplice: il modulo rispetta le parole chiave della richiesta?"""
    d = domanda.lower()
    tipi = {q.get("tipo") for q in m.get("quando") or []}
    azioni = {f.get("azione") for f in m.get("fai") or []}
    err = []
    if "tramonto" in d and "tramonto" not in tipi:
        err.append("la richiesta parla di TRAMONTO: in 'quando' usa tipo 'tramonto'")
    if re.search(r"\balba\b", d) and "alba" not in tipi:
        err.append("la richiesta parla di ALBA: in 'quando' usa tipo 'alba'")
    if re.search(r"\balle\s+\d", d) and "ora" not in tipi and not any(c.get("tipo") == "fascia_oraria" for c in m.get("solo_se") or []):
        err.append("la richiesta dice un orario: usa 'quando' tipo 'ora' con l'ora HH:MM")
    if re.search(r"\baccend|\baccendi|\bapri", d) and not azioni & {"accendi", "apri", "imposta_luminosita", "imposta_temperatura", "attiva_scena"}:
        err.append("la richiesta dice di ACCENDERE: in 'fai' usa l'azione 'accendi'")
    if re.search(r"\bspegn|\bchiud", d) and not azioni & {"spegni", "chiudi"}:
        err.append("la richiesta dice di SPEGNERE: in 'fai' usa l'azione 'spegni'")
    return err


def schema(hass: HomeAssistant, domanda: str = "") -> dict:
    ent = dispositivi(hass, domanda) + [""]
    s = lambda: {"type": "string"}  # noqa: E731
    n = lambda: {"type": "number"}  # noqa: E731
    return {
        "type": "object",
        "properties": {
            "nome": s(), "spiegazione": s(),
            "quando": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"type": "object", "properties": {
                "tipo": {"enum": ["cambia_stato", "ora", "alba", "tramonto", "sopra", "sotto"]},
                "dispositivo": {"enum": ent}, "nuovo_stato": s(), "per_minuti": n(), "ora": s(), "valore": n(),
                "sfasamento_minuti": n()}, "required": ["tipo", "dispositivo"]}},
            "solo_se": {"type": "array", "maxItems": 4, "items": {"type": "object", "properties": {
                "tipo": {"enum": ["stato", "fascia_oraria", "sopra", "sotto", "buio", "giorno"]},
                "dispositivo": {"enum": ent}, "stato": s(), "dalle": s(), "alle": s(), "valore": n()},
                "required": ["tipo"]}},
            "fai": {"type": "array", "minItems": 1, "maxItems": 8, "items": {"type": "object", "properties": {
                "azione": {"enum": AZIONI}, "dispositivo": {"enum": ent}, "valore": n(), "testo": s()},
                "required": ["azione"]}},
        },
        "required": ["nome", "spiegazione", "quando", "solo_se", "fai"],
    }


def _ora(t) -> str | None:
    m = re.match(r"^\s*(\d{1,2})[:.](\d{2})", str(t or ""))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return f"{int(m.group(1)):02d}:{m.group(2)}:00"


def _stato(v) -> str:
    v = str(v or "").strip()
    return STATI.get(v.lower(), v)


def _nome(hass, eid) -> str:
    st = hass.states.get(eid)
    return st.name if st else eid


def costruisci(hass: HomeAssistant, m: dict, riscaldamento: set[str]) -> tuple[dict | None, list[str], str]:
    """Dal modulo all'automazione vera. Ritorna (automazione, errori, descrizione leggibile)."""
    err: list[str] = []
    desc: list[str] = []
    triggers, conditions, actions = [], [], []
    for i, q in enumerate(m.get("quando") or [], 1):
        t, d = q.get("tipo"), q.get("dispositivo") or ""
        if t == "cambia_stato":
            if not d:
                err.append(f"quando n.{i}: manca il dispositivo"); continue
            tr = {"trigger": "state", "entity_id": d}
            txt = f"quando {_nome(hass, d)} cambia"
            if q.get("nuovo_stato"):
                tr["to"] = _stato(q["nuovo_stato"]); txt = f"quando {_nome(hass, d)} diventa «{tr['to']}»"
            if q.get("per_minuti"):
                tr["for"] = {"minutes": int(q["per_minuti"])}; txt += f" per {int(q['per_minuti'])} minuti"
            triggers.append(tr); desc.append(txt)
        elif t == "ora":
            o = _ora(q.get("ora"))
            if not o:
                err.append(f"quando n.{i}: ora non valida ({q.get('ora')}), scrivi HH:MM"); continue
            triggers.append({"trigger": "time", "at": o}); desc.append(f"alle {o[:5]}")
        elif t in ("alba", "tramonto"):
            tr = {"trigger": "sun", "event": "sunrise" if t == "alba" else "sunset"}
            sf = int(q.get("sfasamento_minuti") or 0)
            if sf:
                h, mn = divmod(abs(sf), 60)
                tr["offset"] = f"{'-' if sf < 0 else ''}{h:02d}:{mn:02d}:00"
            triggers.append(tr); desc.append(f"al {t}" + (f" ({sf:+d} min)" if sf else ""))
        elif t in ("sopra", "sotto"):
            if not d or q.get("valore") is None:
                err.append(f"quando n.{i}: servono dispositivo e valore"); continue
            triggers.append({"trigger": "numeric_state", "entity_id": d, ("above" if t == "sopra" else "below"): q["valore"]})
            desc.append(f"quando {_nome(hass, d)} va {t} {q['valore']}")
    for i, c in enumerate(m.get("solo_se") or [], 1):
        t, d = c.get("tipo"), c.get("dispositivo") or ""
        if t == "stato":
            if not d or not c.get("stato"):
                err.append(f"solo_se n.{i}: servono dispositivo e stato"); continue
            conditions.append({"condition": "state", "entity_id": d, "state": _stato(c["stato"])})
            desc.append(f"solo se {_nome(hass, d)} è «{_stato(c['stato'])}»")
        elif t == "fascia_oraria":
            a, b = _ora(c.get("dalle")), _ora(c.get("alle"))
            if not a and not b:
                err.append(f"solo_se n.{i}: fascia oraria senza orari"); continue
            cond = {"condition": "time"}
            if a: cond["after"] = a
            if b: cond["before"] = b
            conditions.append(cond); desc.append(f"solo fra le {a[:5] if a else '…'} e le {b[:5] if b else '…'}")
        elif t in ("sopra", "sotto"):
            if not d or c.get("valore") is None:
                err.append(f"solo_se n.{i}: servono dispositivo e valore"); continue
            conditions.append({"condition": "numeric_state", "entity_id": d, ("above" if t == "sopra" else "below"): c["valore"]})
            desc.append(f"solo se {_nome(hass, d)} è {t} {c['valore']}")
        elif t in ("buio", "giorno"):
            conditions.append({"condition": "state", "entity_id": "sun.sun", "state": "below_horizon" if t == "buio" else "above_horizon"})
            desc.append("solo se è buio" if t == "buio" else "solo se è giorno")
    telefoni = sorted(s for s in hass.services.async_services().get("notify", {}) if s.startswith("mobile_app_"))
    for i, f in enumerate(m.get("fai") or [], 1):
        a, d, v, testo = f.get("azione"), f.get("dispositivo") or "", f.get("valore"), (f.get("testo") or "").strip()
        dom = d.split(".")[0] if d else ""
        if d and d in riscaldamento and a not in ("notifica_app", "notifica_telefono", "attendi_minuti"):
            err.append(f"fai n.{i}: {d} è gestito da MDM Riscaldamento, non usarlo"); continue
        if a in ("accendi", "spegni", "inverti", "apri", "chiudi", "imposta_temperatura", "imposta_luminosita", "attiva_scena") or a.startswith(("inserisci_allarme", "disinserisci")):
            if not d:
                err.append(f"fai n.{i}: '{a}' senza dispositivo"); continue
        mappa = {
            "accendi": {"cover": "open_cover", "valve": "open_valve", "scene": "turn_on", "script": "turn_on"},
            "spegni": {"cover": "close_cover", "valve": "close_valve"},
            "apri": {"cover": "open_cover", "valve": "open_valve", "lock": "unlock", "switch": "turn_on", "light": "turn_on"},
            "chiudi": {"cover": "close_cover", "valve": "close_valve", "lock": "lock", "switch": "turn_off", "light": "turn_off"},
        }
        if a in ("accendi", "spegni", "inverti", "apri", "chiudi"):
            srv = mappa.get(a, {}).get(dom) or {"accendi": "turn_on", "spegni": "turn_off", "inverti": "toggle"}.get(a)
            if not srv or not hass.services.has_service(dom, srv):
                err.append(f"fai n.{i}: {_nome(hass, d)} ({d}) non si può '{a}'"); continue
            actions.append({"action": f"{dom}.{srv}", "target": {"entity_id": d}}); desc.append(f"→ {a} {_nome(hass, d)}")
        elif a == "imposta_temperatura":
            if dom != "climate" or v is None:
                err.append(f"fai n.{i}: imposta_temperatura vuole un clima e un valore"); continue
            actions.append({"action": "climate.set_temperature", "target": {"entity_id": d}, "data": {"temperature": v}}); desc.append(f"→ {_nome(hass, d)} a {v}°")
        elif a == "imposta_luminosita":
            if dom != "light" or v is None:
                err.append(f"fai n.{i}: imposta_luminosita vuole una luce e un valore 0-100"); continue
            actions.append({"action": "light.turn_on", "target": {"entity_id": d}, "data": {"brightness_pct": max(1, min(100, int(v)))}}); desc.append(f"→ {_nome(hass, d)} al {int(v)}%")
        elif a.startswith(("inserisci_allarme", "disinserisci")):
            srv = {"inserisci_allarme_casa": "alarm_arm_home", "inserisci_allarme_totale": "alarm_arm_away",
                   "inserisci_allarme_notte": "alarm_arm_night", "disinserisci_allarme": "alarm_disarm"}[a]
            if dom != "alarm_control_panel":
                err.append(f"fai n.{i}: {a} vuole un dispositivo allarme (alarm_control_panel.…)"); continue
            actions.append({"action": f"alarm_control_panel.{srv}", "target": {"entity_id": d}}); desc.append(f"→ {a.replace('_', ' ')}")
        elif a == "notifica_app":
            actions.append({"action": "persistent_notification.create", "data": {"title": "MDM Smart", "message": testo or m.get("nome", "Avviso")}}); desc.append(f"→ notifica nell'app: «{testo}»")
        elif a == "notifica_telefono":
            if not telefoni:
                actions.append({"action": "persistent_notification.create", "data": {"title": "MDM Smart", "message": testo or "Avviso"}})
                desc.append(f"→ notifica nell'app (nessun telefono collegato): «{testo}»")
            for t in telefoni:
                actions.append({"action": f"notify.{t}", "data": {"title": "MDM Smart", "message": testo or "Avviso"}})
            if telefoni:
                desc.append(f"→ notifica sui telefoni: «{testo}»")
        elif a == "attendi_minuti":
            if not v:
                err.append(f"fai n.{i}: attendi_minuti senza minuti"); continue
            actions.append({"delay": {"minutes": int(v)}}); desc.append(f"→ aspetta {int(v)} minuti")
        elif a == "attiva_scena":
            if dom != "scene":
                err.append(f"fai n.{i}: attiva_scena vuole una scena"); continue
            actions.append({"action": "scene.turn_on", "target": {"entity_id": d}}); desc.append(f"→ attiva {_nome(hass, d)}")
    if not triggers:
        err.append("manca il 'quando'")
    if not actions:
        err.append("manca il 'fai'")
    auto = {"alias": (m.get("nome") or "Automazione AI")[:80], "description": f"Creata dall'AI tecnico MDM. {m.get('spiegazione', '')}"[:250],
            "triggers": triggers, "conditions": conditions, "actions": actions,
            "mode": "restart" if any("delay" in x for x in actions) else "single"}
    return (auto if not err else None), err, "\n".join(desc)


async def crea_spenta(hass: HomeAssistant, auto: dict) -> str:
    """Scrive l'automazione in automations.yaml, ricarica e la spegne (resta spenta anche dopo i riavvii)."""
    import os
    import time

    import yaml as pyyaml

    aid = f"mdm_ai_{int(time.time())}"
    percorso = hass.config.path("automations.yaml")

    def scrivi() -> None:
        elenco = []
        if os.path.exists(percorso):
            with open(percorso, encoding="utf8") as f:
                elenco = pyyaml.safe_load(f) or []
        if not isinstance(elenco, list):
            raise RuntimeError("automations.yaml non è un elenco")
        elenco.append({"id": aid, **auto})
        with open(percorso + ".mdm", "w", encoding="utf8") as f:
            pyyaml.safe_dump(elenco, f, allow_unicode=True, sort_keys=False)
        os.replace(percorso + ".mdm", percorso)

    await hass.async_add_executor_job(scrivi)
    await hass.services.async_call("automation", "reload", blocking=True)
    for st in hass.states.async_all("automation"):
        if st.attributes.get("id") == aid:
            await hass.services.async_call("automation", "turn_off", {"entity_id": st.entity_id}, blocking=True)
            return aid
    return aid
