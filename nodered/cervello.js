// ============================================================
//  MDM Smart – CERVELLO DEL RISCALDAMENTO (gira ogni minuto)
//  VERSIONE 1.13
//  Non serve toccare questo blocco: le impostazioni della casa
//  sono nel blocco "⚙️ CONFIGURAZIONE CASA".
// ============================================================
const cfg = flow.get("config");
const ha = global.get("homeassistant");
const S = ha && ha.homeAssistant && ha.homeAssistant.states;
if (!cfg || !S || !Object.keys(S).length) { node.status({ fill: "yellow", shape: "ring", text: "attendo il sistema..." }); return null; }

const VERSIONE = "1.19";
const ora = Date.now();
const min = 60 * 1000;
const fuori = [];          // comandi da mandare
const avvisi = [];         // notifiche
const stati = [];          // sensori di stato per la dashboard
// memoria su file: sopravvive a riavvii e "Distribuisci" (se Node-RED ha l'archivio su file)
let archivio = "file";
let mem;
try { mem = flow.get("memoria", "file"); } catch (e) { archivio = undefined; }
if (mem === undefined) mem = flow.get("memoria");
mem = mem || {};
const t = (x) => (x === undefined || x === null || x === "" || isNaN(parseFloat(x)) ? null : parseFloat(x));
const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
const nome = (id) => norm(S[id] && S[id].attributes && S[id].attributes.friendly_name || id);
const dominio = (id) => id.split(".")[0];
const ok = (id) => id && S[id] && !["unavailable", "unknown"].includes(S[id].state);
const media = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);
const ids = Object.keys(S);

// ---------- ricerca dispositivi per nome ----------
function trova(chi, domini) {
  if (!chi) return [];
  if (S[chi]) return [chi];
  const n = norm(chi);
  const esatti = ids.filter((id) => (!domini || domini.includes(dominio(id))) && nome(id) === n);
  if (esatti.length) return esatti;
  // es. dispositivo Zigbee "Valvola Giorno" -> entità "Valvola Giorno Switch"
  const lunghi = ids.filter((id) => (!domini || domini.includes(dominio(id))) && nome(id).startsWith(n + " "));
  if (lunghi.length) return lunghi.slice(0, 1);
  // es. "Clima Sala" -> "Salotto Condizionatore Sala": stesso tipo e stessa stanza nel nome
  const parole = n.split(" ");
  if (parole.length >= 2) {
    const stanza = parole.slice(1).join(" ");
    const simili = ids.filter((id) => (!domini || domini.includes(dominio(id))) && (" " + nome(id) + " ").includes(" " + stanza + " "));
    if (simili.length === 1) return simili;
  }
  return [];
}
function sondeId(prefisso, stanza) {
  const n = norm(prefisso + " " + stanza);
  const temperatura = (id) => S[id].attributes.device_class === "temperature" || /°c|°f/i.test(S[id].attributes.unit_of_measurement || "");
  return ids.filter((id) => dominio(id) === "sensor" && (nome(id) === n || nome(id).startsWith(n + " ")) && temperatura(id));
}
function sonde(prefisso, stanza) {
  const n = norm(prefisso + " " + stanza);
  // solo la temperatura (un sensore Zigbee "Sonda Cucina" ha anche umidità e batteria)
  const temperatura = (id) => S[id].attributes.device_class === "temperature" || /°c|°f/i.test(S[id].attributes.unit_of_measurement || "");
  return ids.filter((id) => dominio(id) === "sensor" && (nome(id) === n || nome(id).startsWith(n + " ")) && ok(id) && temperatura(id)).map((id) => t(S[id].state)).filter((v) => v !== null);
}
function aperture(stanza) {
  const n = norm(stanza);
  return ids.filter((id) => dominio(id) === "binary_sensor"
    && ["window", "door", "opening", "garage_door"].includes(S[id].attributes.device_class)
    && (nome(id).split(" ").includes(n) || nome(id).endsWith(" " + n) || nome(id).includes(" " + n + " ")));
}
function helper(tipo, nomeHelper) { // entity_id del comando creato dal blocco "Crea comandi"
  const id = tipo + "." + norm(nomeHelper).replace(/ /g, "_");
  return S[id] ? id : null;
}
function val(tipo, nomeHelper, predefinito) {
  const id = helper(tipo, nomeHelper);
  if (!id || !ok(id)) return predefinito;
  if (tipo === "input_boolean") return S[id].state === "on";
  if (tipo === "input_datetime") return S[id].state; // "HH:MM:SS"
  return t(S[id].state) ?? predefinito;
}
function minutiDa(hhmm) { const [h, m] = String(hhmm || "00:00").split(":").map(Number); return h * 60 + m; }
const adesso = new Date(); const minutoGiorno = adesso.getHours() * 60 + adesso.getMinutes();
function dentro(da, a, m = minutoGiorno) { return da <= a ? m >= da && m < a : m >= da || m < a; }

// ---------- esterno ----------
let esterna = media(sonde("Sonda", "Esterna").concat(sonde("Sonda", "Esterno")));
if (esterna === null) {
  const meteo = ids.find((id) => dominio(id) === "weather" && ok(id));
  if (meteo) esterna = t(S[meteo].attributes.temperature);
}
mem.esterne = (mem.esterne || []).concat(esterna !== null ? [[ora, esterna]] : []).filter(([q]) => ora - q < 24 * 60 * min);
const esterna24 = media(mem.esterne.map(([, v]) => v));
const estate = esterna24 !== null && esterna24 >= cfg.estate_da;

// ---------- presenza ----------
const allarme = (cfg.allarme && trova(cfg.allarme, ["alarm_control_panel"])[0]) || ids.find((id) => dominio(id) === "alarm_control_panel" && ok(id));
const statoAllarme = allarme ? S[allarme].state : null;
const persone = ids.filter((id) => dominio(id) === "person");
const tracciati = persone.length ? persone : ids.filter((id) => dominio(id) === "device_tracker" && S[id].attributes.source_type === "gps");
const qualcunoInCasa = tracciati.some((id) => S[id].state === "home");
// allarme inserito ma un telefono dice "a casa" = state dormendo (non "fuori casa")
const allarmeInserito = statoAllarme && String(statoAllarme).startsWith("armed");
let inCasa;
if (tracciati.length) inCasa = qualcunoInCasa || (statoAllarme === "disarmed" && !!cfg.allarme_disattivo_vuol_dire_in_casa);
else if (statoAllarme === "armed_away" || statoAllarme === "armed_vacation") inCasa = false;
else inCasa = true;
if (statoAllarme === "armed_vacation") inCasa = false;

// rientro: qualcuno si avvicina a casa (GPS) entro i km impostati
const casaZona = S["zone.home"];
function km(a, b) {
  const R = 6371, r = Math.PI / 180;
  const dLat = (b[0] - a[0]) * r, dLon = (b[1] - a[1]) * r;
  const x = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(x));
}
let inArrivo = false;
if (!inCasa && casaZona && cfg.rientro_km > 0) {
  const h = [casaZona.attributes.latitude, casaZona.attributes.longitude];
  mem.dist = mem.dist || {};
  for (const id of tracciati) {
    const a = S[id].attributes;
    if (a.latitude === undefined) continue;
    const d = km(h, [a.latitude, a.longitude]);
    const prima = mem.dist[id];
    if (d <= cfg.rientro_km && prima && d < prima.d - 0.3) inArrivo = true;
    if (!prima || ora - prima.q > 5 * min) mem.dist[id] = { d, q: ora };
  }
}

// notte: orario, allarme notte, telefoni in carica la sera
const sveglia = minutiDa(val("input_datetime", "Riscaldamento sveglia", cfg.sveglia));
const letto = minutiDa(val("input_datetime", "Riscaldamento letto", cfg.letto));
const telefoniInCarica = ids.filter((id) => dominio(id) === "sensor" && /battery_state$/.test(id) && ok(id)).some((id) => S[id].state === "charging");
// l'allarme inserito con qualcuno in casa vale "notte" solo dalla sera fino alla sveglia:
// dopo l'orario della sveglia si scalda in comfort anche se l'allarme è ancora inserito (stai dormendo)
const allarmeNotte = (statoAllarme === "armed_night" || (allarmeInserito && inCasa)) && dentro(20 * 60, sveglia);
let notte = dentro(letto, sveglia) || allarmeNotte || (telefoniInCarica && minutoGiorno >= 21 * 60);

// ---------- zone ----------
mem.caldaiaSpentaIl = mem.caldaiaSpentaIl || 0;
if (!mem.avviato) { mem.avviato = ora; if (!mem.caldaiaSpentaIl) mem.caldaiaSpentaIl = ora - 30 * min; } // dopo un riavvio: pausa prudente
mem.zone = mem.zone || {};
let qualcunaChiede = false;
const nuoveDecisioni = {};

for (const [zona, z] of Object.entries(cfg.zone)) {
  if (!mem.zone[zona]) {
    // dopo un'importazione o un riavvio: riprendo quello che aveva imparato (salvato nel sensore di stato)
    const vecchio = S[`sensor.riscaldamento_${norm(zona).replace(/ /g, "_")}`];
    const a = (vecchio && vecchio.attributes) || {};
    mem.zone[zona] = {
      k: typeof a.inerzia_imparata === "number" ? a.inerzia_imparata : 0.03,
      velocita: typeof a.gradi_ora_imparati === "number" ? a.gradi_ora_imparati : 1.0,
      offsetTermo: typeof a.correzione_termo === "number" ? a.correzione_termo : 0,
      massimoVisto: typeof a.termo_massimo_imparato === "number" ? a.termo_massimo_imparato : undefined,
      accesaDa: 0, spentaDa: 0, osserva: null, finestraDa: 0,
    };
    if (!mem.giorno && typeof a.caldaia_accensioni_oggi === "number" && a.giorno === new Date().toDateString())
      mem.giorno = { data: a.giorno, accensioni: a.caldaia_accensioni_oggi, minuti: a.caldaia_minuti_oggi || 0, ieri: a.caldaia_ieri || null };
  }
  const m = mem.zone[zona];
  const acceso = val("input_boolean", `Riscaldamento ${zona}`, true);
  const automatico = val("input_boolean", `Riscaldamento ${zona} automatico`, true);
  const comfort = val("input_number", `${zona} comfort`, z.comfort);
  const tNotte = val("input_number", `${zona} notte`, z.notte);
  const tFuori = val("input_number", `${zona} fuori casa`, z.fuori_casa);
  // regolabili dall'app: temperatura minima della stanza e quando accendere/spegnere
  const minima = val("input_number", `${zona} minima`, z.minima ?? null);
  const accendiSotto = Math.max(0.1, val("input_number", `${zona} accendi sotto`, z.accendi_sotto ?? cfg.isteresi));
  const spegniSopra = Math.max(0, val("input_number", `${zona} spegni sopra`, z.spegni_sopra ?? ((z.valvole || []).length ? 0 : (cfg.clima_spegni_sopra ?? 1))));

  let stanza = media([].concat(...z.stanze.map((s) => sonde("Sonda", s))));
  let sondaClima = false;
  if (stanza === null) {
    // zona senza "Sonda": uso la temperatura letta dal clima (meno precisa)
    const daClima = (z.clima || []).map((c) => trova(c, ["climate"])[0]).filter((id) => ok(id)).map((id) => t(S[id].attributes.current_temperature)).filter((v) => v !== null);
    if (daClima.length) { stanza = media(daClima); sondaClima = true; }
  }
  const termo = Math.max(...[].concat(...z.stanze.map((s) => sonde("Termo", s))), -99);
  const termoOk = termo > -99 ? termo : null;
  // finestre: zona ferma dopo pochi minuti; porte: solo se restano aperte a lungo
  const sensori = [].concat(...z.stanze.map(aperture));
  const eFinestra = (id) => nome(id).includes("finestra") || S[id].attributes.device_class === "window";
  const finestreAperte = sensori.filter((id) => eFinestra(id) && S[id].state === "on");
  const porteAperte = sensori.filter((id) => !eFinestra(id) && S[id].state === "on");
  m.finestraDa = finestreAperte.length ? (m.finestraDa || ora) : 0;
  m.portaDa = porteAperte.length ? (m.portaDa || ora) : 0;
  const finestraAperta = (m.finestraDa && ora - m.finestraDa > cfg.finestra_minuti * min)
    || (m.portaDa && ora - m.portaDa > (cfg.porta_minuti ?? 10) * min);
  const aperturaMotivo = m.finestraDa && ora - m.finestraDa > cfg.finestra_minuti * min ? "finestra aperta" : "porta aperta da più di " + (cfg.porta_minuti ?? 10) + " min";
  const valvole = [].concat(...(z.valvole || []).map((v) => trova(v, ["switch", "valve", "climate", "input_boolean"])));
  const clima = [].concat(...(z.clima || []).map((v) => trova(v, ["climate"])));
  const valvolaAperta = valvole.some((id) => ["on", "open", "heat", "opening"].includes(S[id].state));

  // ---- obiettivo (setpoint intelligente) ----
  let obiettivo, motivo;
  if (!automatico) { obiettivo = comfort; motivo = "manuale"; }
  else if (!inCasa && !inArrivo) { obiettivo = tFuori; motivo = "fuori casa"; }
  else if (inArrivo) { obiettivo = comfort; motivo = "in arrivo"; }
  else if (notte) {
    obiettivo = tNotte; motivo = "notte";
    // partenza anticipata: arriva a comfort per la sveglia, imparando quanto ci mette
    if (stanza !== null) {
      const serve = Math.max(0, comfort - stanza) / Math.max(0.2, m.velocita) * 60;
      const anticipo = Math.min(180, serve + 15);
      if (dentro((sveglia - anticipo + 1440) % 1440, sveglia)) { obiettivo = comfort; motivo = "preparo la sveglia"; }
    }
  } else { obiettivo = comfort; motivo = "comfort"; }

  // doccia: spinta al bagno
  if (z.doccia && acceso && automatico && inCasa) {
    const d = minutiDa(val("input_datetime", "Riscaldamento doccia", cfg.doccia));
    const tDoccia = val("input_number", `${zona} doccia`, z.doccia_temperatura || comfort + 2);
    if (dentro((d - 60 + 1440) % 1440, (d + 30) % 1440)) { obiettivo = tDoccia; motivo = "doccia"; }
  }
  // temperatura minima della stanza: l'obiettivo non scende mai sotto (notte, fuori casa...)
  if (minima !== null && obiettivo < minima) { obiettivo = minima; motivo += " (minima)"; }
  // più freddo fuori = parte un po' prima (compensa le dispersioni)
  if (esterna !== null && automatico && esterna < 5 && motivo !== "fuori casa") obiettivo += Math.min(0.5, (5 - esterna) * 0.05);

  // ---- decisione ----
  // ---- limiti dei TERMO (temperatura dei termosifoni) ----
  // max: arrivati qui i termo hanno abbastanza calore -> fermo la caldaia
  // min: sotto questa i termo non scaldano più -> se serve, riparto
  // automatico: li calcolo dalla temperatura esterna e li correggo imparando
  //             (se la stanza non arriva all'obiettivo alzo, se lo supera abbasso)
  const haValvole = (z.valvole || []).length > 0;
  const termoAuto = val("input_boolean", `${zona} termo automatico`, true);
  m.offsetTermo = m.offsetTermo || 0;
  let termoMax, termoMin;
  if (termoAuto) {
    const est = esterna !== null ? esterna : 5;
    termoMax = Math.max(38, Math.min(cfg.termo_max_assoluto, 40 + (15 - est) * 1.0 + m.offsetTermo));
    termoMin = Math.max(cfg.termo_min_assoluto, termoMax - cfg.termo_differenza);
  } else {
    termoMax = val("input_number", `${zona} termo max`, 55);
    termoMin = val("input_number", `${zona} termo min`, 38);
  }
  termoMax = Math.round(termoMax); termoMin = Math.round(termoMin);

  let chiede = m.chiede || false;
  let perche = "";
  if (!acceso) { chiede = false; perche = "zona spenta"; }
  else if (estate) { chiede = false; perche = "stagione calda"; }
  else if (finestraAperta) { chiede = false; perche = aperturaMotivo; }
  else if (stanza === null) { chiede = false; perche = "nessuna sonda trovata"; }
  else {
    // inerzia dei termosifoni in ghisa: chiudo prima se il calore già nei termo basta
    const previsto = termoOk !== null && termoOk > stanza ? stanza + m.k * (termoOk - stanza) : stanza;
    const termoCaldi = haValvole && termoOk !== null && termoOk > termoMin;
    if (!chiede && stanza < obiettivo - accendiSotto) {
      if (termoCaldi) perche = `aspetto che i termo scendano sotto ${termoMin}° (ora ${termoOk.toFixed(0)}°)`;
      else { chiede = true; perche = "sotto obiettivo"; }
    }
    else if (chiede && haValvole && termoOk !== null && m.storiaTermo && m.storiaTermo.length >= 15
             && ora - m.storiaTermo[0][0] >= 19 * min
             && ora - m.accesaDa > 35 * min && termoOk > stanza + 12
             && termoOk - Math.min(...m.storiaTermo.map(([, v]) => v)) < 1.0) {
      chiede = false; perche = `termo saturi a ${termoOk.toFixed(0)}° (non salgono più): basta così`;
      m.massimoVisto = m.massimoVisto ? Math.round((0.7 * m.massimoVisto + 0.3 * termoOk) * 10) / 10 : termoOk;
      if (termoMax > termoOk + 2) m.offsetTermo = Math.max(-10, m.offsetTermo - 1); // il max era troppo alto: lo avvicino piano piano
      m.ciclo = { q: ora, obiettivo, picco: stanza };
    }
    else if (chiede && haValvole && termoOk !== null && termoOk >= termoMax) {
      chiede = false; perche = `termo arrivati a ${termoMax}°: il calore basta`;
      m.ciclo = { q: ora, obiettivo, picco: stanza };
    }
    else if (chiede && (stanza >= obiettivo + spegniSopra || previsto >= obiettivo + spegniSopra + 0.1)) {
      chiede = false; perche = previsto > stanza ? "il calore nei termo basta" : "obiettivo raggiunto";
      m.ciclo = { q: ora, obiettivo, picco: stanza };
    }
    else perche = chiede ? "scaldo" : "temperatura ok";
  }
  // storia dei termo degli ultimi 20 minuti (per capire se sono saturi)
  if (chiede && termoOk !== null) m.storiaTermo = (m.storiaTermo || []).concat([[ora, termoOk]]).filter(([q]) => ora - q <= 20 * min);
  else m.storiaTermo = [];
  // tempo minimo di accensione (no accendi-spegni)
  if (!chiede && m.chiede && valvolaAperta && ora - m.accesaDa < cfg.minimo_acceso_minuti * min && acceso && !finestraAperta && !estate) { chiede = true; perche += " (minimo acceso)"; m.ciclo = null; }

  // apprendimento dei limiti termo: guardo per 2 ore dopo ogni spegnimento
  if (m.ciclo && stanza !== null) {
    m.ciclo.picco = Math.max(m.ciclo.picco, stanza);
    if (ora - m.ciclo.q > 120 * min || chiede) {
      if (termoAuto) {
        if (m.ciclo.picco < m.ciclo.obiettivo - 0.3) m.offsetTermo = Math.min(15, m.offsetTermo + 1);      // non ci è arrivata: termo più caldi
        else if (m.ciclo.picco > m.ciclo.obiettivo + 0.6) m.offsetTermo = Math.max(-10, m.offsetTermo - 1); // troppo caldo: termo più bassi, si risparmia
      }
      m.ciclo = null;
    }
  }

  // antigelo con zona spenta: solo un avviso
  if (!acceso && stanza !== null && stanza < cfg.antigelo && (!m.avvisoGelo || ora - m.avvisoGelo > 6 * 60 * min)) {
    m.avvisoGelo = ora;
    avvisi.push(`❄️ ${zona}: ${stanza.toFixed(1)}°C, sotto ${cfg.antigelo}°C. La zona è spenta.`);
  }
  if (finestraAperta && !m.avvisoFinestra) { m.avvisoFinestra = ora; } if (!finestraAperta) m.avvisoFinestra = 0;

  nuoveDecisioni[zona] = { chiede, perche, obiettivo, motivo, stanza, termo: termoOk, valvole, clima, valvolaAperta, m, z, acceso, finestraAperta, automatico, sondaClima, sensoriAperture: sensori, termoMax, termoMin, termoAuto, haValvole, accendiSotto, spegniSopra, minima, idSonde: [].concat(...z.stanze.map((x) => sondeId("Sonda", x))), idTermo: [].concat(...z.stanze.map((x) => sondeId("Termo", x))) };
  if (chiede && valvole.length) qualcunaChiede = true;
}

// ---------- caldaia e valvole: SICUREZZA IMPIANTO SENZA RICIRCOLO ----------
// Regola fissa: la caldaia NON deve MAI essere accesa con tutte le valvole chiuse.
//  - accendo la caldaia solo quando una valvola risulta GIÀ aperta (conferma del dispositivo)
//  - spengo prima la caldaia; chiudo l'ultima valvola solo quando la caldaia risulta
//    spenta da almeno "valvola_chiude_dopo_minuti" (lo smaltimento del calore)
//  - controllo continuo: caldaia accesa e nessuna valvola aperta -> la spengo SUBITO e avviso
const caldaia = cfg.caldaia ? trova(cfg.caldaia, ["switch", "input_boolean", "climate", "water_heater"])[0] : null;
const caldaiaOn = (id) => id && ["on", "heat"].includes(S[id].state);
const aperta = (id) => ["on", "open", "heat", "opening"].includes(S[id].state);
const caldaiaOra = caldaia ? caldaiaOn(caldaia) : Object.values(nuoveDecisioni).some((d) => d.valvolaAperta);
if (mem.caldaiaEraAccesa && !caldaiaOra) mem.caldaiaSpentaIl = ora;   // spegnimento VISTO dal dispositivo
if (!mem.caldaiaEraAccesa && caldaiaOra) mem.caldaiaAccesaIl = ora;    // accensione VISTA dal dispositivo
mem.caldaiaEraAccesa = caldaiaOra;
const pausa = !caldaiaOra && mem.caldaiaSpentaIl && ora - mem.caldaiaSpentaIl < cfg.pausa_caldaia_minuti * min;
const dopoSpegnimento = (cfg.valvola_chiude_dopo_minuti ?? 3) * min;

// 1) chi deve scaldare (con la pausa caldaia)
for (const d of Object.values(nuoveDecisioni)) {
  d.apri = d.chiede;
  d.perche2 = d.perche;
  // la pausa caldaia riguarda solo le zone con valvole (la caldaia); le zone solo-clima no
  // niente pausa se la stanza è davvero fredda (es. appena rientrato: obiettivo 19, in casa 17)
  // o se l'obiettivo è appena salito (rientro, sveglia, fine notte) e manca almeno 1 grado
  const sale = d.m.obiettivoPrima !== undefined && d.obiettivo > d.m.obiettivoPrima + 0.4;
  if (sale) d.m.salitoIl = ora;
  d.m.obiettivoPrima = d.obiettivo;
  const manca = d.stanza !== null ? d.obiettivo - d.stanza : 0;
  const freddo = manca >= (cfg.pausa_salta_se_mancano_gradi ?? 1.5) || (d.m.salitoIl && ora - d.m.salitoIl < 30 * min && manca >= 1);
  // ...ma riparto SOLO quando i termosifoni hanno ceduto il calore (termo sceso vicino al minimo)
  // e comunque dopo almeno 15 minuti: se i termo sono ancora caldi riaccendere non serve a niente
  // (prima si spegneva e riaccendeva ogni 25 minuti con 2 minuti di pausa)
  const ferma = ora - mem.caldaiaSpentaIl;
  const termoScarichi = d.termo !== null && d.termoMin ? d.termo <= d.termoMin + 2 : ferma >= 30 * min;
  const saltoPausa = freddo && termoScarichi && ferma >= (cfg.pausa_minima_minuti ?? 15) * min;
  if (d.apri && d.valvole.length && !d.valvolaAperta && pausa && saltoPausa) d.perche2 = `salto la pausa: mancano ${Math.round(manca * 10) / 10}° e i termo sono scesi a ${d.termo !== null ? d.termo + "°" : "?"}`;
  else if (d.apri && d.valvole.length && !d.valvolaAperta && pausa) {
    d.apri = false;
    d.perche2 = freddo
      ? `aspetto che i termo cedano il calore (${d.termo !== null ? d.termo + "°" : "?"} → ${d.termoMin}°), al massimo ${Math.ceil((cfg.pausa_caldaia_minuti * min - ferma) / min)} min`
      : `pausa caldaia (${Math.ceil((cfg.pausa_caldaia_minuti * min - ferma) / min)} min)`;
  }
}
// 1b) APPROFITTO della caldaia: se una zona scalda, apro anche le altre zone con valvola
//     che sono sotto il loro obiettivo (anche di poco), così non devono aspettare la pausa di 1 ora
const qualcunaScalda = Object.values(nuoveDecisioni).some((d) => d.valvole.length && d.apri);
if (qualcunaScalda) {
  for (const d of Object.values(nuoveDecisioni)) {
    if (d.apri || !d.valvole.length || !d.acceso || d.finestraAperta || estate || d.stanza === null) continue;
    const termoPieni = d.termo !== null && d.termoMax && d.termo >= d.termoMax;
    if (d.stanza < d.obiettivo && !termoPieni) {
      d.apri = true;
      d.m.chiede = true;
      d.perche2 = "approfitto della caldaia accesa";
      d.m.accesaDa = d.m.accesaDa && d.valvolaAperta ? d.m.accesaDa : ora;
    }
  }
}

// 2) caldaia
const tutteLeValvole = [].concat(...Object.values(nuoveDecisioni).map((d) => d.valvole));
const valvoleAperte = tutteLeValvole.filter(aperta);
const serveCaldaia = Object.values(nuoveDecisioni).some((d) => d.valvole.length && d.apri && d.valvolaAperta);
let caldaiaComando = null;
if (caldaia) {
  const dom = dominio(caldaia);
  const spegni = dom === "climate" ? { action: "climate.set_hvac_mode", target: { entity_id: caldaia }, data: { hvac_mode: "off" } } : { action: `${dom}.turn_off`, target: { entity_id: caldaia } };
  const accendi = dom === "climate" ? { action: "climate.set_hvac_mode", target: { entity_id: caldaia }, data: { hvac_mode: "heat" } } : { action: `${dom}.turn_on`, target: { entity_id: caldaia } };
  if (caldaiaOra && !valvoleAperte.length) {
    caldaiaComando = "spegni (nessuna valvola aperta!)";
    fuori.unshift(spegni);
    if (!mem.avvisoValvole || ora - mem.avvisoValvole > 30 * min) { mem.avvisoValvole = ora; avvisi.push("⚠️ Caldaia accesa con tutte le valvole chiuse: spenta subito. Controlla le valvole."); }
  } else if (serveCaldaia && !caldaiaOra) { caldaiaComando = "accendi"; fuori.push(accendi); }
  else if (!serveCaldaia && caldaiaOra && mem.caldaiaAccesaIl && ora - mem.caldaiaAccesaIl < cfg.minimo_acceso_minuti * min && valvoleAperte.length) {
    caldaiaComando = "tengo accesa (minimo " + cfg.minimo_acceso_minuti + " min)";
  }
  else if (!serveCaldaia && caldaiaOra) { caldaiaComando = "spegni"; fuori.unshift(spegni); }
}
// la caldaia è (o potrebbe essere) ancora calda e in moto: serve almeno una valvola aperta
const proteggi = caldaia && (caldaiaOra || (mem.caldaiaSpentaIl && ora - mem.caldaiaSpentaIl < dopoSpegnimento));
let restanoAperte = Object.values(nuoveDecisioni).filter((d) => d.apri).reduce((n, d) => n + d.valvole.filter(aperta).length, 0);

for (const [zona, d] of Object.entries(nuoveDecisioni)) {
  const { m, z } = d;
  const apri = d.apri;
  let perche = d.perche2;

  // valvole
  for (const id of d.valvole) {
    const dom = dominio(id);
    const isAperta = aperta(id);
    if (apri && !isAperta) {
      if (dom === "climate") fuori.push({ action: "climate.set_temperature", target: { entity_id: id }, data: { temperature: d.obiettivo + 1, hvac_mode: "heat" } });
      else fuori.push({ action: dom === "valve" ? "valve.open_valve" : `${dom}.turn_on`, target: { entity_id: id } });
      m.accesaDa = ora;
    } else if (!apri && isAperta) {
      if (proteggi && restanoAperte === 0) {
        // ultima valvola aperta: la tengo aperta finché la caldaia non è spenta e smaltita
        restanoAperte = 1;
        perche += " · valvola aperta finché la caldaia si ferma";
        continue;
      }
      if (dom === "climate") fuori.push({ action: "climate.set_hvac_mode", target: { entity_id: id }, data: { hvac_mode: "off" } });
      else fuori.push({ action: dom === "valve" ? "valve.close_valve" : `${dom}.turn_off`, target: { entity_id: id } });
      m.spentaDa = ora;
      // impara l'inerzia: guardo quanto sale ancora la stanza dopo la chiusura
      if (d.stanza !== null && d.termo !== null && d.termo > d.stanza + 3) m.osserva = { q: ora, stanza: d.stanza, termo: d.termo, picco: d.stanza };
    }
  }
  // apprendimento inerzia (k) dopo la chiusura
  if (m.osserva && d.stanza !== null) {
    m.osserva.picco = Math.max(m.osserva.picco, d.stanza);
    if (ora - m.osserva.q > 90 * min || apri) {
      const kNuovo = (m.osserva.picco - m.osserva.stanza) / (m.osserva.termo - m.osserva.stanza);
      if (kNuovo >= 0 && kNuovo < 0.15) m.k = Math.round((0.8 * m.k + 0.2 * kNuovo) * 1000) / 1000;
      m.osserva = null;
    }
  }
  // apprendimento velocità di riscaldamento (°C/ora) mentre scalda
  if (apri && d.stanza !== null) {
    if (!m.misura) m.misura = { q: ora, s: d.stanza };
    else if (ora - m.misura.q >= 30 * min) {
      const v = (d.stanza - m.misura.s) / ((ora - m.misura.q) / (60 * min));
      if (v > 0.05 && v < 5) m.velocita = Math.round((0.8 * m.velocita + 0.2 * v) * 100) / 100;
      m.misura = { q: ora, s: d.stanza };
    }
  } else m.misura = null;

  // aiuto aria: es. deumidificatore in bagno acceso mentre i termo scaldano (muove l'aria)
  for (const id of [].concat(...(z.aiuto_aria || []).map((v) => trova(v, ["switch", "fan", "humidifier", "input_boolean"])))) {
    const dom = dominio(id);
    const acceso = S[id].state === "on";
    const vuole = d.acceso && !d.finestraAperta && (apri || (d.termo !== null && d.stanza !== null && d.termo > d.stanza + 8 && m.ariaDa));
    if (vuole && !acceso) { fuori.push({ action: `${dom}.turn_on`, target: { entity_id: id } }); m.ariaDa = ora; }
    else if (!vuole && acceso && m.ariaDa) { fuori.push({ action: `${dom}.turn_off`, target: { entity_id: id } }); m.ariaDa = 0; } // spengo solo se l'ho acceso io
  }

  // clima: principale (unica fonte) o solo spinta
  for (const id of d.clima) {
    if (!ok(id)) continue; // clima non raggiungibile (es. integrazione tolta): non mando comandi a vuoto
    const stato = S[id].state;
    const ruolo = z.clima_ruolo || (d.valvole.length ? "spinta" : "principale");
    let vuoleCaldo;
    if (!d.acceso || estate || d.finestraAperta || d.stanza === null) vuoleCaldo = false;
    else if (ruolo === "principale") {
      // Clima inverter: pochi avvii e lunghi. Una volta acceso NON lo spengo a ogni mezzo grado:
      // lo lascio acceso e gli abbasso il setpoint, così il compressore gira piano (consuma poco).
      // Lo spengo solo se la stanza resta ben sopra l'obiettivo per un po'.
      if (stato === "heat" && !m.climaDa) m.climaDa = ora; // acceso a mano o dopo un riavvio
      const minAcceso = (cfg.clima_minimo_minuti ?? 30) * min;
      const minSpento = (cfg.clima_spento_minimo_minuti ?? 30) * min;
      const sopra = d.stanza > d.obiettivo + d.spegniSopra + (d.sondaClima ? 1 : 0); // senza Sonda il clima legge più caldo
      m.climaSopraDa = stato === "heat" && sopra ? (m.climaSopraDa || ora) : 0;
      if (stato === "heat") {
        vuoleCaldo = !(m.climaSopraDa && ora - m.climaSopraDa > (cfg.clima_sopra_per_minuti ?? 30) * min && ora - m.climaDa > minAcceso);
      } else {
        vuoleCaldo = d.stanza < d.obiettivo - d.accendiSotto;
        if (vuoleCaldo && m.climaSpentoIl && ora - m.climaSpentoIl < minSpento && d.stanza > d.obiettivo - 1.5) vuoleCaldo = false;
      }
    }
    else {
      // spinta: solo se fa molto freddo o la mattina per fare prima, mai per mezzo grado
      const moltoFreddo = d.stanza < d.obiettivo - cfg.spinta_clima_sotto;
      const mattina = d.motivo === "preparo la sveglia" && d.stanza < d.obiettivo - 1;
      vuoleCaldo = moltoFreddo || mattina || (stato === "heat" && m.climaDa && ora - m.climaDa < 20 * min) || (stato === "heat" && d.stanza < d.obiettivo - 0.5);
    }
    // Clima PRINCIPALE guidato dalla sonda della stanza: gli chiedo qualche grado in più
    // (il suo sensore in alto sente l'aria calda e si fermerebbe troppo presto, a singhiozzo),
    // e lo spengo io quando la sonda della stanza arriva all'obiettivo.
    let setClima;
    if (ruolo === "principale") {
      if (d.sondaClima) {
        // nessuna Sonda in stanza: il clima si regola da solo sul suo sensore, gli do l'obiettivo
        setClima = d.obiettivo + (cfg.clima_senza_sonda_sopra ?? 0);
      } else {
        // con la Sonda: correzione lenta (ogni 20 min al massimo mezzo grado) per tenere la stanza all'obiettivo
        if (m.climaCorr === undefined) m.climaCorr = 1;
        if (stato === "heat" && (!m.climaCorrIl || ora - m.climaCorrIl > 20 * min)) {
          if (d.stanza < d.obiettivo - 0.2) m.climaCorr += 0.5;
          else if (d.stanza > d.obiettivo + 0.3) m.climaCorr -= 0.5;
          m.climaCorr = Math.max(-1, Math.min(cfg.clima_sopra_gradi ?? 2, m.climaCorr));
          m.climaCorrIl = ora;
        }
        setClima = d.obiettivo + m.climaCorr;
      }
    } else setClima = d.obiettivo + 0.5;
    setClima = Math.round(Math.min(setClima, cfg.clima_massimo ?? 25) * 2) / 2;
    if (vuoleCaldo && stato !== "heat") { fuori.push({ action: "climate.set_temperature", target: { entity_id: id }, data: { hvac_mode: "heat", temperature: setClima } }); m.climaDa = ora; }
    else if (vuoleCaldo && t(S[id].attributes.temperature) !== setClima && ruolo === "principale") fuori.push({ action: "climate.set_temperature", target: { entity_id: id }, data: { temperature: setClima } });
    else if (!vuoleCaldo && stato !== "off" && !estate && (d.automatico || !d.acceso || stato === "heat" && m.climaDa)) {
      // in automatico (o zona spenta) il clima lo comanda il sistema: se non serve lo spengo
      fuori.push({ action: "climate.set_hvac_mode", target: { entity_id: id }, data: { hvac_mode: "off" } }); m.climaDa = 0; m.climaSopraDa = 0; m.climaSpentoIl = ora;
    }
  }

  m.chiede = d.chiede;
  stati.push({
    entity_id: `sensor.riscaldamento_${norm(zona).replace(/ /g, "_")}`,
    state: perche,
    attributes: {
      friendly_name: `Riscaldamento ${zona}`, versione: VERSIONE,
      caldaia_accensioni_oggi: mem.giorno ? mem.giorno.accensioni : 0, caldaia_minuti_oggi: mem.giorno ? Math.round(mem.giorno.minuti) : 0, caldaia_ieri: mem.giorno ? mem.giorno.ieri : null,
      termo_massimo_imparato: m.massimoVisto || null, correzione_termo: m.offsetTermo || 0, giorno: mem.giorno ? mem.giorno.data : null,
      caldaia: caldaia || null, aperture: d.sensoriAperture || [],
      aiuto_aria: [].concat(...(z.aiuto_aria || []).map((v) => trova(v, ["switch", "fan", "humidifier", "input_boolean"]))), icon: apri ? "mdi:radiator" : "mdi:radiator-off",
      obiettivo: Math.round(d.obiettivo * 10) / 10, modalita: d.motivo, temperatura: d.stanza !== null ? Math.round(d.stanza * 10) / 10 : null,
      termo: d.termo, termo_max: d.haValvole ? d.termoMax : null, termo_min: d.haValvole ? d.termoMin : null, limiti_termo: d.haValvole ? (d.termoAuto ? `automatici (correzione ${m.offsetTermo >= 0 ? "+" : ""}${m.offsetTermo}°)` : "impostati a mano") : null, sonde: d.idSonde, sonde_termo: d.idTermo, scalda: apri, accendi_sotto: d.accendiSotto, spegni_sopra: d.spegniSopra, minima: d.minima, origine_temperatura: d.sondaClima ? "dal clima (manca la Sonda)" : "Sonda", inerzia_imparata: m.k, gradi_ora_imparati: m.velocita,
      valvole: d.valvole, clima: d.clima, in_casa: inCasa, in_arrivo: inArrivo, notte, esterna,
    },
  });
}

// contatore del giorno: accensioni e minuti di caldaia
const oggi = new Date().toDateString();
if (!mem.giorno || mem.giorno.data !== oggi) mem.giorno = { data: oggi, accensioni: 0, minuti: 0, ieri: mem.giorno ? { accensioni: mem.giorno.accensioni, minuti: Math.round(mem.giorno.minuti) } : null };
if (caldaiaOra) mem.giorno.minuti += 1;
if (caldaiaComando === "accendi") mem.giorno.accensioni += 1;
const oraAccesa = caldaia ? (caldaiaComando === "accendi" || (caldaiaOra && !String(caldaiaComando).startsWith("spegni"))) : Object.values(nuoveDecisioni).some((d) => d.valvolaAperta);

try { if (archivio) flow.set("memoria", mem, archivio); else flow.set("memoria", mem); } catch (e) { flow.set("memoria", mem); }
node.status({ fill: oraAccesa ? "red" : "green", shape: "dot", text: `v${VERSIONE} · oggi ${mem.giorno ? mem.giorno.accensioni : 0} accensioni / ${mem.giorno ? Math.round(mem.giorno.minuti) : 0} min · ${caldaia ? (oraAccesa ? "🔥 caldaia ON · " : "caldaia off · ") : ""}${inCasa ? "in casa" : inArrivo ? "in arrivo" : "fuori"}${notte ? " · notte" : ""} · est ${esterna ?? "?"}° · ${Object.entries(nuoveDecisioni).map(([z, d]) => z + ":" + (d.chiede ? "ON" : "off")).join(" ")}` });

return [
  fuori.map((c) => ({ payload: c })),
  avvisi.map((a) => ({ payload: { action: "persistent_notification.create", data: { title: "Riscaldamento", message: a } } })),
  stati.map((s) => ({ topic: s.entity_id, payload: { state: s.state, attributes: s.attributes } })),
];
