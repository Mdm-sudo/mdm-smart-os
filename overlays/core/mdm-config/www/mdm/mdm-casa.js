// MDM Smart – pagina "Casa"
// Si costruisce da sola con i dispositivi della casa:
//   intestazione "Ciao, <nome>", Monitoraggio Energia, Comandi Rapidi, Le tue stanze
//   sfondo animato (meteo, notte, Natale, compleanni)
// Personalizzabile per ogni casa nella configurazione della dashboard:
//   strategy:
//     type: custom:mdm-casa
//     sottotitolo: Benvenuto nel tuo MDM Impianti smart
//     comandi: [climate.sala, alarm_control_panel.casa]   (facoltativo)
//     consumo: sensor.potenza_casa                         (facoltativo)
//     compleanni: [{nome: Marco, data: "11-27"}]           (facoltativo)
//     sfondo: auto | sole | nuvole | pioggia | neve | notte | natale | compleanno | nessuno
(() => {
  const SFONDI = "/local/mdm/sfondi/";
  const LOGO = "/static/icons/favicon-512x512.png";
  const COLORI = ["#22c55e", "#8b5cf6", "#f59e0b", "#3b82f6", "#ef4444", "#14b8a6", "#ec4899", "#a3a3a3"];
  const DOMINI_COMANDI = ["climate", "alarm_control_panel", "humidifier", "water_heater", "lock", "cover", "fan"];
  // Il cliente vede solo l'app: niente menu, intestazioni, impostazioni, link a pagine di sistema.
  // ignore_disable_km: il trucco "?disable_km" nell'indirizzo non funziona.
  const KIOSK = {
    hide_sidebar: true, hide_menubutton: true, hide_header: true, hide_search: true, hide_assistant: true,
    hide_edit_dashboard: true, hide_settings: true, hide_account: true, hide_notifications: true,
    hide_overflow: true, hide_refresh: true, hide_reload_resources: true, hide_add_to_home_assistant: true,
    hide_unused_entities: true, ignore_disable_km: true, ignore_mobile_settings: true, block_context_menu: true,
    hide_dialog_header_breadcrumb_navigation: true, hide_dialog_header_history: true, hide_dialog_header_settings: true,
    hide_dialog_header_overflow: true, hide_dialog_header_add_to: true, hide_dialog_header_action_items: true,
    hide_dialog_history_show_more: true, hide_dialog_logbook_show_more: true, hide_dialog_update_actions: true,
  };
  const NASCOSTI = new Set(["sensor.mdm_preparazione", "sensor.mdm_casa"]);

  const sx = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // ---------- dati della casa ----------
  function entitaVisibili(hass) {
    const reg = hass.entities || {};
    return Object.keys(hass.states).filter((id) => {
      if (NASCOSTI.has(id)) return false;
      const e = reg[id];
      if (/zigbee2mqtt_bridge|_bridge_|permit_join|_restart$|_update$/.test(id)) return false; // parti tecniche
      if (/^(input_boolean\.riscaldamento_|sensor\.riscaldamento_|input_datetime\.riscaldamento_)/.test(id)) return false; // nella pagina riscaldamento
      if (!e) return true;
      return !e.hidden && !e.entity_category;
    });
  }

  const funziona = (hass, id) => !["unavailable", "unknown"].includes(hass.states[id]?.state);

  // Etichette scelte dal tecnico: "Comando rapido" e "Nascondi al cliente"
  async function etichette(hass) {
    try {
      const lista = await hass.callWS({ type: "config/label_registry/list" });
      const trova = (re) => lista.filter((l) => re.test(l.name || "")).map((l) => l.label_id);
      return { rapidi: trova(/comand[oi] rapid/i), nascosti: trova(/nascond/i) };
    } catch (e) {
      return { rapidi: [], nascosti: [] };
    }
  }
  const haEtichetta = (hass, id, lista) => lista.length && (hass.entities?.[id]?.labels || []).some((l) => lista.includes(l));

  function areaDi(hass, id) {
    const e = hass.entities?.[id];
    if (!e) return undefined;
    if (e.area_id) return e.area_id;
    return e.device_id ? hass.devices?.[e.device_id]?.area_id : undefined;
  }

  function trovaConsumo(hass, ids) {
    const candidati = ids.filter((id) => {
      const a = hass.states[id].attributes;
      return id.startsWith("sensor.") && a.device_class === "power" && !isNaN(parseFloat(hass.states[id].state));
    });
    // solo un contatore generale riconoscibile, mai il consumo di un singolo apparecchio
    return candidati.find((id) => /casa|total|generale|contatore|quadro|rete|grid|house|home|consum|lettura|shelly_?em|_em_|3em|pro_?em/i.test(id + " " + (hass.states[id].attributes.friendly_name || "")));
  }

  function compleannoOggi(config) {
    const oggi = new Date();
    const mmgg = `${String(oggi.getMonth() + 1).padStart(2, "0")}-${String(oggi.getDate()).padStart(2, "0")}`;
    return (config.compleanni || []).find((c) => String(c.data || "").slice(-5) === mmgg);
  }

  function sceltaSfondo(hass, config) {
    if (config.sfondo && config.sfondo !== "auto") return config.sfondo;
    if (compleannoOggi(config)) return "compleanno";
    const d = new Date();
    if ((d.getMonth() === 11 && d.getDate() >= 1) || (d.getMonth() === 0 && d.getDate() <= 6)) return "natale";
    const meteo = Object.keys(hass.states).find((id) => id.startsWith("weather."));
    const s = meteo ? hass.states[meteo].state : "";
    if (/snow/.test(s)) return "neve";
    if (/rain|pouring|lightning|hail/.test(s)) return "pioggia";
    const notte = hass.states["sun.sun"]?.state === "below_horizon" || s === "clear-night";
    if (notte) return "notte";
    if (/cloud|fog|partly/.test(s)) return "nuvole";
    return "sole";
  }

  function sfondo(nome) {
    if (!nome || nome === "nessuno") return undefined;
    return `url("${SFONDI}${nome}.svg") right top / cover no-repeat fixed, var(--primary-background-color)`;
  }

  // Zone del riscaldamento MDM: input_boolean "Riscaldamento X", input_number "X comfort/notte/fuori casa/doccia"
  function zoneRiscaldamento(hass) {
    const zone = [];
    for (const id of Object.keys(hass.states)) {
      const m = id.match(/^input_boolean\.riscaldamento_([a-z0-9_]+?)$/);
      if (!m || m[1].endsWith("_automatico")) continue;
      const z = m[1];
      const nome = (hass.states[id].attributes.friendly_name || z).replace(/^Riscaldamento\s+/i, "");
      const e = (x) => (hass.states[x] ? x : undefined);
      zone.push({
        nome, acceso: id, auto: e(`input_boolean.riscaldamento_${z}_automatico`),
        comfort: e(`input_number.${z}_comfort`), notte: e(`input_number.${z}_notte`),
        fuori_casa: e(`input_number.${z}_fuori_casa`), doccia: e(`input_number.${z}_doccia`),
        stato: e(`sensor.riscaldamento_${z}`),
        minima: e(`input_number.${z}_minima`), accendi_sotto: e(`input_number.${z}_accendi_sotto`), spegni_sopra: e(`input_number.${z}_spegni_sopra`),
        termo_auto: e(`input_boolean.${z}_termo_automatico`), termo_max: e(`input_number.${z}_termo_max`), termo_min: e(`input_number.${z}_termo_min`),
      });
    }
    return zone.sort((a, b) => a.nome.localeCompare(b.nome, "it"));
  }
  // "impronta" di cosa c'è in casa: se cambia, la pagina Casa va ricostruita
  function firmaCasa(hass) {
    return `${zoneRiscaldamento(hass).length}|${hass.states["sensor.energia_oggi"] ? 1 : 0}`;
  }
  function statoZona(hass, id) {
    const a = hass.states[id]?.attributes || {};
    const parti = [];
    if (a.temperatura != null) parti.push(`${a.temperatura}°C`);
    if (a.obiettivo != null) parti.push(`obiettivo ${a.obiettivo}°C (${a.modalita || ""})`);
    parti.push(a.scalda ? "🔥 scalda" : "⏸ " + hass.states[id].state);
    return parti.join(" · ");
  }


  // ---------- pagina RISCALDAMENTO completa (si aggiorna da sola con le nuove versioni) ----------
  function vistaRiscaldamento(hass, conIndietro) {
    const risc = zoneRiscaldamento(hass);
    const sez = [];
    const tile = (entity, extra = {}) => (hass.states[entity] ? [{ type: "tile", entity, ...extra }] : []);
    const prima = risc.find((z) => z.stato);
    const a0 = (prima && hass.states[prima.stato]?.attributes) || {};

    // Generale: caldaia, contatore, esterno, presenza
    const generale = [{ type: "custom:mdm-titolo", titolo: "Riscaldamento", sottotitolo: `MDM v${a0.versione || "?"} · ${a0.in_casa ? "in casa" : a0.in_arrivo ? "in arrivo" : "fuori casa"}${a0.notte ? " · notte" : ""}${a0.esterna != null ? " · esterno " + a0.esterna + "°" : ""}` }];
    if (a0.caldaia) generale.push(...tile(a0.caldaia, { name: "Caldaia", icon: "mdi:water-boiler", color: "deep-orange", grid_options: { columns: 6 } }));
    if (prima) generale.push({ type: "tile", entity: prima.stato, name: "Caldaia oggi", icon: "mdi:counter", state_content: ["caldaia_accensioni_oggi", "caldaia_minuti_oggi"], grid_options: { columns: 6 } });
    if (a0.caldaia) generale.push({ type: "history-graph", title: "Caldaia e valvole (24 ore)", hours_to_show: 24, entities: [a0.caldaia, ...risc.flatMap((z) => (hass.states[z.stato]?.attributes?.valvole || []))].filter((e) => hass.states[e]), grid_options: { columns: 12 } });
    sez.push({ type: "grid", column_span: 3, cards: generale });

    for (const z of risc) {
      const a = (z.stato && hass.states[z.stato]?.attributes) || {};
      const carte = [{ type: "custom:mdm-titolo", titolo: `Zona ${z.nome}`, zona: z.stato }];
      if (z.stato) carte.push({ type: "tile", entity: z.stato, name: "Cosa sta facendo", icon: "mdi:information-outline", state_content: ["state", "modalita", "obiettivo"], grid_options: { columns: 12 } });
      // temperature istantanee
      for (const id of a.sonde || []) carte.push(...tile(id, { icon: "mdi:home-thermometer-outline", grid_options: { columns: 6 } }));
      for (const id of a.sonde_termo || []) carte.push(...tile(id, { icon: "mdi:radiator", color: "deep-orange", grid_options: { columns: 6 } }));
      for (const id of a.clima || []) carte.push(...tile(id, { state_content: ["current_temperature", "hvac_action"], grid_options: { columns: 6 } }));
      for (const id of a.valvole || []) carte.push(...tile(id, { icon: "mdi:valve", grid_options: { columns: 6 } }));
      for (const id of a.aiuto_aria || []) carte.push(...tile(id, { icon: "mdi:fan", grid_options: { columns: 6 } }));
      for (const id of a.aperture || []) carte.push(...tile(id, { grid_options: { columns: 6 } }));
      // comandi
      if (z.acceso) carte.push({ type: "tile", entity: z.acceso, name: "Riscaldamento", icon: "mdi:radiator", grid_options: { columns: 6 } });
      if (z.auto) carte.push({ type: "tile", entity: z.auto, name: "Automatico", icon: "mdi:brain", grid_options: { columns: 6 } });
      for (const [chiave, etichetta, icona] of [["comfort", "Comfort", "mdi:home-thermometer"], ["notte", "Notte", "mdi:weather-night"], ["fuori_casa", "Fuori casa", "mdi:home-export-outline"], ["doccia", "Doccia", "mdi:shower"]]) {
        if (z[chiave]) carte.push({ type: "tile", entity: z[chiave], name: etichetta, icon: icona, features: [{ type: "numeric-input", style: "buttons" }], features_position: "bottom", grid_options: { columns: 6, rows: 2 } });
      }
      // quando accendere e spegnere, temperatura minima
      for (const [chiave, etichetta, icona] of [["minima", "Minima stanza (mai sotto)", "mdi:thermometer-low"], ["accendi_sotto", "Accendi quando mancano", "mdi:arrow-down-bold"], ["spegni_sopra", "Spegni quando supera di", "mdi:arrow-up-bold"]]) {
        if (z[chiave]) carte.push({ type: "tile", entity: z[chiave], name: etichetta, icon: icona, features: [{ type: "numeric-input", style: "buttons" }], features_position: "bottom", grid_options: { columns: 4, rows: 2 } });
      }
      // limiti dei termosifoni
      const autoTermo = z.termo_auto && hass.states[z.termo_auto]?.state === "on";
      if (z.termo_auto) carte.push({ type: "tile", entity: z.termo_auto, name: autoTermo ? "Limiti termo: AUTOMATICI (tocca per impostarli tu)" : "Limiti termo: A MANO (tocca per automatici)", icon: "mdi:auto-fix", tap_action: { action: "toggle" }, grid_options: { columns: 12 } });
      for (const [chiave, etichetta, icona] of [["termo_max", "Termo max (ferma)", "mdi:thermometer-chevron-up"], ["termo_min", "Termo min (riparte)", "mdi:thermometer-chevron-down"]]) {
        if (!z[chiave]) continue;
        if (autoTermo) carte.push({ type: "tile", entity: z.stato || z[chiave], name: etichetta + " · auto", icon: icona, state_content: [chiave], grid_options: { columns: 6 } });
        else carte.push({ type: "tile", entity: z[chiave], name: etichetta, icon: icona, features: [{ type: "numeric-input", style: "buttons" }], features_position: "bottom", grid_options: { columns: 6, rows: 2 } });
      }
      // grafico della zona: stanza, termo, obiettivo
      const grafico = [...(a.sonde || []), ...(a.sonde_termo || [])].filter((e) => hass.states[e]);
      if (grafico.length) carte.push({ type: "history-graph", title: `Temperature ${z.nome} (24 ore)`, hours_to_show: 24, entities: grafico, grid_options: { columns: 12 } });
      sez.push({ type: "grid", cards: carte });
    }
    const orari = ["sveglia", "letto", "doccia"].map((o) => `input_datetime.riscaldamento_${o}`).filter((id) => hass.states[id]);
    if (orari.length) sez.push({ type: "grid", cards: [{ type: "custom:mdm-titolo", titolo: "Orari", sottotitolo: "Sveglia, letto e doccia" }, ...orari.map((id) => ({ type: "tile", entity: id, grid_options: { columns: 4 } }))] });
    if (!risc.length) sez.push({ type: "grid", cards: [{ type: "custom:mdm-titolo", titolo: "Nessuna zona", sottotitolo: "Configura le zone nel flusso Node-RED \"MDM Riscaldamento\" e premi Distribuisci" }] });
    if (conIndietro) sez[0].cards.unshift(indietro());
    return { title: "Riscaldamento", path: "riscaldamento", icon: "mdi:radiator", type: "sections", max_columns: 3, sections: sez };
  }

  // Plancia a sé "Riscaldamento": strategy: { type: custom:mdm-riscaldamento }
  class MdmRiscaldamentoStrategy extends HTMLElement {
    static async generate(config, hass) {
      return { views: [{ ...vistaRiscaldamento(hass, false), background: sfondo((config && config.sfondo) || "notte") }] };
    }
  }

  const indietro = (dove = "casa") => ({ type: "custom:mdm-indietro", naviga: `/lovelace/${dove}` });

  function vistaEnergia(hass, scelto) {
    const ids = entitaVisibili(hass);
    const spenta = scelto === "" || scelto === "nessuno" || scelto === false;
    const consumo = spenta ? undefined : (scelto && hass.states[scelto] ? scelto : trovaConsumo(hass, ids));
    const energia = ids.filter((id) => id.startsWith("sensor.") && !/^sensor\.energia_(casa|oggi|mese)$/.test(id) && hass.states[id].attributes.device_class === "energy" && hass.states[id].attributes.state_class);
    const carte = [
      indietro(),
      { type: "custom:mdm-titolo", titolo: "Analisi Energia", sottotitolo: "Consumi di oggi e degli ultimi giorni" },
      ...["sensor.energia_oggi", "sensor.costo_energia_oggi", "sensor.energia_mese", "sensor.costo_energia_mese"].filter((e) => hass.states[e]).map((e) => ({ type: "tile", entity: e, grid_options: { columns: 6 } })),
      ...(consumo ? [{ type: "history-graph", title: "Potenza (ultime 24 ore)", hours_to_show: 24, entities: [consumo], grid_options: { columns: 12 } }] : []),
    ];
    if (hass.states["sensor.energia_casa"]) {
      carte.push({ type: "statistics-graph", title: "Consumo al giorno (kWh)", chart_type: "bar", period: "day", days_to_show: 30, stat_types: ["change"], entities: ["sensor.energia_casa"], grid_options: { columns: 12 } });
      carte.push({ type: "statistics-graph", title: "Consumo al mese (kWh)", chart_type: "bar", period: "month", days_to_show: 365, stat_types: ["change"], entities: ["sensor.energia_casa"], grid_options: { columns: 12 } });
    }
    if (energia.length) {
      carte.push({ type: "statistics-graph", title: "Energia al giorno", chart_type: "bar", period: "day", days_to_show: 14, stat_types: ["change"], entities: energia.slice(0, 4), grid_options: { columns: 12 } });
    }
    if (carte.length === 2) carte.push({ type: "custom:mdm-titolo", titolo: "Nessun dato", sottotitolo: "Il contatore dei consumi non è ancora collegato" });
    return { title: "Analisi Energia", path: "energia", subview: true, type: "sections", max_columns: 1, sections: [{ type: "grid", cards: carte }] };
  }

  // Pagine che si costruiscono quando le apri
  class MdmVistaRiscaldamento extends HTMLElement {
    static async generate(config, hass) {
      return { ...vistaRiscaldamento(hass, true), path: "riscaldamento", subview: true, background: config?.background };
    }
  }
  class MdmVistaEnergia extends HTMLElement {
    static async generate(config, hass) {
      const casa = hass.states["sensor.mdm_casa"]?.attributes || {};
      return { ...vistaEnergia(hass, casa.consumo ?? config?.consumo), background: config?.background };
    }
  }

  // ---------- strategia della dashboard ----------
  class MdmCasaStrategy extends HTMLElement {
    static async generate(config, hass) {
      // Impostazioni di questa casa scritte dal tecnico in /config/mdm/casa.yaml
      const casa = hass.states["sensor.mdm_casa"]?.attributes || {};
      config = { ...(config || {}), ...Object.fromEntries(Object.entries(casa).filter(([k, v]) => v !== null && v !== undefined && !["friendly_name", "icon"].includes(k))) };
      const nascondi = new Set(config.nascondi || []);
      const et = await etichette(hass);
      const ids = entitaVisibili(hass).filter((id) => !nascondi.has(id) && !haEtichetta(hass, id, et.nascosti));
      const nomeSfondo = sceltaSfondo(hass, config);
      const bg = sfondo(nomeSfondo);
      const festeggiato = compleannoOggi(config);

      // Energia
      // consumo: "" o "nessuno" nel file = niente riquadro energia
      const scelto = config.consumo;
      const energiaSpenta = scelto === "" || scelto === "nessuno" || scelto === false;
      const consumo = energiaSpenta ? undefined : (scelto && hass.states[scelto] ? scelto : trovaConsumo(hass, ids));
      // il pulsante Energia c'è se c'è il contatore OPPURE i sensori energia MDM (sensor.energia_oggi)
      const vediEnergia = !energiaSpenta && (consumo || hass.states["sensor.energia_oggi"] || hass.states["sensor.energia_casa"]);
      const sezioni = [
        {
          type: "grid",
          column_span: 3,
          cards: [{
            type: "custom:mdm-benvenuto",
            firma: firmaCasa(hass),
            sottotitolo: config.sottotitolo || "Benvenuto nel tuo MDM Impianti smart",
            compleanno: festeggiato ? festeggiato.nome : undefined,
          }],
        },
      ];

      if (vediEnergia) {
        sezioni.push({
          type: "grid",
          cards: [
            { type: "custom:mdm-titolo", titolo: "Monitoraggio Energia", sottotitolo: "Gestione consumi e statistiche" },
            ...(consumo ? [{ type: "custom:mdm-pulsante", icona: "mdi:flash", titolo: "Istantaneo", entita: consumo, colore: "#ef4444" }] : []),
            ...(hass.states["sensor.energia_oggi"] ? [{ type: "custom:mdm-pulsante", icona: "mdi:calendar-today", titolo: "Oggi", entita: "sensor.energia_oggi", colore: "#f59e0b", naviga: "/lovelace/energia" }] : []),
            ...(hass.states["sensor.costo_energia_mese"] ? [{ type: "custom:mdm-pulsante", icona: "mdi:currency-eur", titolo: "Spesa del mese", entita: "sensor.costo_energia_mese", colore: "#22c55e", naviga: "/lovelace/energia" }] : []),
            { type: "custom:mdm-pulsante", icona: "mdi:chart-box-outline", titolo: "Analisi Energia", sottotitolo: "Grafici e Storico", naviga: "/lovelace/energia", colore: "#22c55e" },
          ],
        });
      }

      // Comandi rapidi
      // nella pagina del cliente niente riquadri "entità non trovata": salto quelli che non esistono
      let comandi = Array.isArray(config.comandi) ? config.comandi.filter((id) => hass.states[id]) : config.comandi;
      if (Array.isArray(comandi) && !comandi.length) comandi = undefined;
      const scelti = ids.filter((id) => haEtichetta(hass, id, et.rapidi));
      if (!comandi && scelti.length) comandi = scelti;
      if (!comandi) {
        comandi = ids
          .filter((id) => funziona(hass, id))
          .filter((id) => DOMINI_COMANDI.includes(id.split(".")[0]))
          .sort((a, b) => DOMINI_COMANDI.indexOf(a.split(".")[0]) - DOMINI_COMANDI.indexOf(b.split(".")[0]))
          .slice(0, 8);
        if (comandi.length < 4) {
          comandi = comandi.concat(ids.filter((id) => funziona(hass, id) && /^(light|switch)\./.test(id)).slice(0, 8 - comandi.length));
        }
      }
      if (comandi.length) {
        sezioni.push({
          type: "grid",
          cards: [
            { type: "custom:mdm-titolo", titolo: "Comandi Rapidi" },
            ...comandi.map((id) => ({ type: "tile", entity: id, vertical: true, grid_options: { columns: 3, rows: 2 }, features_position: "bottom" })),
          ],
        });
      }

      // Stanze
      let aree = Object.values(hass.areas || {}).filter((a) => ids.some((id) => areaDi(hass, id) === a.area_id));
      aree.sort((a, b) => a.name.localeCompare(b.name, "it"));
      if (Array.isArray(config.stanze) && config.stanze.length) {
        // il tecnico sceglie quali stanze e in che ordine (nome o id della stanza)
        const chiave = (x) => String(x).trim().toLowerCase();
        aree = config.stanze.map((n) => Object.values(hass.areas || {}).find((a) => chiave(a.area_id) === chiave(n) || chiave(a.name) === chiave(n))).filter(Boolean);
      }
      if (aree.length) {
        sezioni.push({
          type: "grid",
          cards: [
            { type: "custom:mdm-titolo", titolo: "Le tue stanze", sottotitolo: "Tocca per gestire gli ambienti" },
            ...aree.map((a, i) => ({
              type: "custom:mdm-pulsante",
              icona: a.icon || "mdi:home-outline",
              titolo: a.name,
              colore: COLORI[i % COLORI.length],
              naviga: `/lovelace/stanza-${a.area_id}`,
              piatto: true,
            })),
          ],
        });
      }

      // Schede aggiunte dal tecnico in mdm/casa.yaml
      //   schede: visibili a tutti (anche al cliente) · schede_tecnico: solo per il tecnico
      const extra = [...(Array.isArray(config.schede) ? config.schede : []), ...(hass.user?.is_admin && Array.isArray(config.schede_tecnico) ? config.schede_tecnico : [])]
        .filter((c) => c && typeof c === "object" && c.type);
      if (extra.length) {
        sezioni.push({ type: "grid", cards: [{ type: "custom:mdm-titolo", titolo: config.titolo_schede || "In evidenza" }, ...extra.map((c) => ({ grid_options: { columns: 12 }, ...c }))] });
      }

      // Riscaldamento MDM (creato dal flusso Node-RED): pagina setpoint
      const risc = zoneRiscaldamento(hass);
      const vedeRisc = risc.length && (hass.user?.is_admin || config.riscaldamento_cliente !== false);
      const vediRiscPulsante = hass.user?.is_admin || config.riscaldamento_cliente !== false;
      const vediEnergiaPulsante = !energiaSpenta;
      if (vedeRisc) {
        // in alto, subito sotto il benvenuto: una riga per zona (temperatura dal vivo) + pagina completa
        sezioni.splice(1, 0, {
          type: "grid",
          cards: [
            { type: "custom:mdm-titolo", titolo: "Riscaldamento", sottotitolo: "Tocca una zona per temperature e orari" },
            ...risc.map((z) => ({ type: "custom:mdm-pulsante", icona: "mdi:radiator", titolo: z.nome, zona: z.stato, sottotitolo: " ", naviga: "/lovelace/riscaldamento", colore: "#f97316" })),
            { type: "custom:mdm-pulsante", icona: "mdi:thermostat", titolo: "Temperature e orari", sottotitolo: "Comfort, notte, fuori casa, sveglia", naviga: "/lovelace/riscaldamento", colore: "#f97316", grid_options: { columns: 12 } },
          ],
        });
      }

      // i due pulsanti ci sono SEMPRE (anche se in questo momento i dati non sono ancora arrivati)
      const pagine = [];
      if (vediRiscPulsante && !vedeRisc) pagine.push({ type: "custom:mdm-pulsante", icona: "mdi:radiator", titolo: "Riscaldamento", sottotitolo: "Temperature e orari", naviga: "/lovelace/riscaldamento", colore: "#f97316" });
      if (vediEnergiaPulsante && !vediEnergia) pagine.push({ type: "custom:mdm-pulsante", icona: "mdi:flash", titolo: "Energia", sottotitolo: "Consumi e costi", naviga: "/lovelace/energia", colore: "#22c55e" });
      if (pagine.length) sezioni.splice(1, 0, { type: "grid", cards: [{ type: "custom:mdm-titolo", titolo: "Le tue pagine" }, ...pagine] });

      sezioni.push({
        type: "grid",
        cards: [
          { type: "custom:mdm-titolo", titolo: "Le mie automazioni" },
          { type: "custom:mdm-pulsante", icona: "mdi:clock-outline", titolo: "Programmi e orari", sottotitolo: "Crea le tue automazioni", naviga: "/lovelace/automazioni", colore: "#8b5cf6", grid_options: { columns: 12 } },
        ],
      });

      // Pagina SEMPLICE (casa.yaml: pagina_semplice: true), per chi vuole il minimo:
      // scritte e pulsanti grandi, solo riscaldamento, comandi e stanze.
      let sezioniCasa = sezioni;
      if (config.pagina_semplice === true) {
        const via = ["Monitoraggio Energia", "Le mie automazioni", config.titolo_schede || "In evidenza"];
        sezioniCasa = sezioni
          .filter((sz) => !via.includes(sz.cards?.[0]?.titolo))
          .map((sz) => ({ ...sz, cards: sz.cards.filter((c) => c.naviga !== "/lovelace/energia").map((c) => (String(c.type).startsWith("custom:mdm-") ? { ...c, grande: true } : c)) }))
          .filter((sz) => sz.cards.length > 1 || sz.cards[0]?.type === "custom:mdm-benvenuto");
      }
      const viste = [
        { title: "Casa", path: "casa", icon: "mdi:home", type: "sections", max_columns: config.pagina_semplice === true ? 2 : 3, background: bg, sections: sezioniCasa },
        {
          title: "Le mie automazioni", path: "automazioni", subview: true, type: "sections", max_columns: 1, background: bg,
          sections: [{ type: "grid", cards: [indietro(), { type: "custom:mdm-programmi" }] }],
        },
      ];


      // Pagine Riscaldamento ed Energia: si costruiscono quando le apri (dati sempre completi)
      if (vediRiscPulsante) viste.push({ title: "Riscaldamento", path: "riscaldamento", subview: true, background: bg, strategy: { type: "custom:mdm-vista-riscaldamento", background: bg } });
      if (vediEnergiaPulsante) viste.push({ title: "Analisi Energia", path: "energia", subview: true, background: bg, strategy: { type: "custom:mdm-vista-energia", background: bg, consumo: config.consumo } });

      // Una pagina per ogni stanza
      for (const a of aree) {
        const dentro = ids.filter((id) => areaDi(hass, id) === a.area_id && !/^(sensor|binary_sensor|update|button|event|number|select|text|image|camera|scene|script|automation)\./.test(id));
        const sensori = ids.filter((id) => areaDi(hass, id) === a.area_id && /^(sensor|binary_sensor)\./.test(id));
        const carte = [indietro(), { type: "custom:mdm-titolo", titolo: a.name }];
        for (const id of dentro) carte.push({ type: "tile", entity: id, features_position: "bottom" });
        if (sensori.length) {
          carte.push({ type: "custom:mdm-titolo", titolo: "Sensori" });
          for (const id of sensori) carte.push({ type: "tile", entity: id, grid_options: { columns: 6 } });
        }
        viste.push({ title: a.name, path: `stanza-${a.area_id}`, subview: true, type: "sections", max_columns: 2, background: bg, sections: [{ type: "grid", column_span: 2, cards: carte }] });
      }

      return {
        kiosk_mode: {
          ...KIOSK,
          non_admin_settings: { ...KIOSK },
          // Tecnico: menu laterale, barra in alto e matita per modificare
          admin_settings: { ...KIOSK, hide_sidebar: false, hide_menubutton: false, hide_header: false, hide_edit_dashboard: false, hide_settings: false, hide_search: false, hide_account: false, hide_notifications: false, hide_overflow: false, block_context_menu: false, hide_dialog_header_settings: false, hide_dialog_header_overflow: false, hide_dialog_header_history: false, hide_dialog_history_show_more: false, hide_dialog_logbook_show_more: false },
          ...(config.kiosk_mode || {}),
        },
        views: viste,
      };
    }
  }

  // ---------- carte ----------
  const BASE = `
    :host{display:block}
    *{box-sizing:border-box}
    .t{font-family:var(--ha-font-family-body,Roboto,system-ui,sans-serif)}
  `;

  class Carta extends HTMLElement {
    setConfig(c) { this._c = c || {}; this._disegna(); }
    set hass(h) { this._h = h; this._aggiorna?.(); }
    getCardSize() { return 1; }
    getGridOptions() { return { columns: 12, rows: "auto" }; }
    _vai(url) {
      history.pushState(null, "", url);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    }
  }

  class MdmBenvenuto extends Carta {
    _disegna() {
      if (!this.shadowRoot) this.attachShadow({ mode: "open" });
      this.shadowRoot.innerHTML = `
        <style>${BASE}
          .box{display:flex;align-items:center;gap:14px;padding:18px 6px 6px}
          img{width:54px;height:54px;flex:none;filter:drop-shadow(0 2px 8px rgba(139,92,246,.35))}
          .testi{flex:1;min-width:0}
          h1{margin:0;font-size:${this._c.grande ? 28 : 19}px;font-weight:700;color:var(--primary-text-color)}
          p{margin:2px 0 0;font-size:${this._c.grande ? 19 : 14}px;color:var(--secondary-text-color)}
          .festa{color:#f59e0b}
          button{border:0;background:var(--card-background-color);color:var(--secondary-text-color);width:42px;height:42px;border-radius:50%;cursor:pointer;display:none;align-items:center;justify-content:center}
          button.si{display:flex}
          ha-icon{--mdc-icon-size:22px}
        </style>
        <div class="box t">
          <img src="${LOGO}" alt="MDM Smart">
          <div class="testi"><h1 class="ciao"></h1><p class="sotto"></p></div>
        </div>`;
      this._aggiorna();
    }
    _aggiorna() {
      if (!this.shadowRoot || !this._h) return;
      const nome = (this._h.user?.name || "").split(" ")[0];
      const ciao = this.shadowRoot.querySelector(".ciao");
      const sotto = this.shadowRoot.querySelector(".sotto");
      if (this._c.compleanno) {
        ciao.innerHTML = `<span class="festa">Buon compleanno, ${sx(this._c.compleanno)}!</span>`;
      } else {
        ciao.textContent = nome ? `Ciao, ${nome}` : "Ciao";
      }
      sotto.textContent = this._c.sottotitolo || "";
      this._controllaCompleta();
    }
    // La pagina si costruisce all'apertura: se in quel momento il sistema non aveva ancora
    // caricato tutto (riscaldamento, energia: es. app aperta durante un riavvio) la ricostruisco da sola.
    _controllaCompleta() {
      if (this._c.firma === undefined || !this._h) return;
      const ora = Date.now();
      this._nato = this._nato || ora;
      if (firmaCasa(this._h) === this._c.firma) { this._diverso = 0; return; }
      this._diverso = this._diverso || ora;
      if (ora - this._nato < 15000 || ora - this._diverso < 10000) return;
      if (this._fatto && ora - this._fatto < 60000) return;
      if (this._fatto) {
        let n = 0;
        try { n = +sessionStorage.getItem("mdm-ricarica") || 0; } catch (e) { /* */ }
        if (ora - n > 600000) {
          try { sessionStorage.setItem("mdm-ricarica", String(ora)); } catch (e) { /* */ }
          location.reload();
        }
        return;
      }
      this._fatto = ora;
      this.dispatchEvent(new CustomEvent("config-refresh", { bubbles: true, composed: true }));
    }
  }

  class MdmTitolo extends Carta {
    _aggiorna() {
      if (!this._c?.zona || !this._h || !this.shadowRoot) return;
      const p = this.shadowRoot.querySelector("p");
      if (p) p.textContent = statoZona(this._h, this._c.zona);
    }
    _disegna() {
      if (this._c.zona && !this._c.sottotitolo) this._c = { ...this._c, sottotitolo: " " };
      if (!this.shadowRoot) this.attachShadow({ mode: "open" });
      this.shadowRoot.innerHTML = `
        <style>${BASE}
          div{padding:22px 6px 4px}
          h2{margin:0;font-size:${this._c.grande ? 34 : 26}px;font-weight:${this._c.grande ? 600 : 400};color:var(--primary-text-color);letter-spacing:-.2px}
          p{margin:8px 0 0;font-size:${this._c.grande ? 20 : 16}px;color:var(--secondary-text-color)}
        </style>
        <div class="t"><h2>${sx(this._c.titolo)}</h2>${this._c.sottotitolo ? `<p>${sx(this._c.sottotitolo)}</p>` : ""}</div>`;
      this._aggiorna();
    }
  }

  class MdmPulsante extends Carta {
    getGridOptions() { return { columns: this._c?.grande ? 12 : 6, rows: "auto" }; }
    _disegna() {
      if (!this.shadowRoot) this.attachShadow({ mode: "open" });
      const col = this._c.colore || "var(--primary-color)";
      const piatto = !!this._c.piatto;
      const g = !!this._c.grande;
      this.shadowRoot.innerHTML = `
        <style>${BASE}
          ha-card{display:flex;align-items:center;gap:14px;padding:${piatto ? "18px 16px" : "14px 14px"};cursor:pointer;
            min-height:${g ? 96 : 68}px;transition:transform .12s ease;
            ${piatto ? "" : `background:color-mix(in srgb, ${col} 16%, var(--card-background-color));border-color:color-mix(in srgb, ${col} 35%, transparent);`}}
          ha-card:active{transform:scale(.98)}
          .ic{width:${piatto ? "auto" : "40px"};height:40px;border-radius:50%;flex:none;display:flex;align-items:center;justify-content:center;
            ${piatto ? "" : `background:color-mix(in srgb, ${col} 22%, transparent);`}color:${col}}
          ha-icon{--mdc-icon-size:${g ? "34px" : piatto ? "28px" : "22px"}}
          .ic{${g ? "width:56px;height:56px;" : ""}}
          .tx{min-width:0}
          b{display:block;font-size:${g ? 22 : 16}px;font-weight:600;color:var(--primary-text-color);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
          span{display:block;font-size:${g ? 18 : 13}px;color:var(--secondary-text-color);margin-top:${g ? 4 : 2}px;white-space:${g ? "normal" : "nowrap"};overflow:hidden;text-overflow:ellipsis}
        </style>
        <ha-card class="t">
          <div class="ic"><ha-icon icon="${sx(this._c.icona || "mdi:circle")}"></ha-icon></div>
          <div class="tx"><b>${sx(this._c.titolo)}</b><span class="sotto">${sx(this._c.sottotitolo || "")}</span></div>
        </ha-card>`;
      this.shadowRoot.querySelector("ha-card").onclick = () => {
        if (this._c.naviga) return this._vai(this._c.naviga);
        if (this._c.entita) {
          this.dispatchEvent(new CustomEvent("hass-more-info", { bubbles: true, composed: true, detail: { entityId: this._c.entita } }));
        }
      };
      this._aggiorna();
    }
    _aggiorna() {
      if (this.shadowRoot && this._h && this._c?.zona) {
        // zona del riscaldamento: temperatura attuale → obiettivo, 🔥 se sta scaldando (dal vivo)
        const a = this._h.states[this._c.zona]?.attributes || {};
        const el = this.shadowRoot.querySelector(".sotto");
        if (el) el.textContent = a.temperatura != null
          ? `${a.temperatura}° → ${a.obiettivo ?? "?"}°${a.scalda ? " · 🔥 scalda" : ""}${a.modalita ? " · " + a.modalita : ""}`
          : "In attesa dei dati";
        return;
      }
      if (!this.shadowRoot || !this._h || !this._c?.entita) return;
      const st = this._h.states[this._c.entita];
      const el = this.shadowRoot.querySelector(".sotto");
      if (!el) return;
      if (!st) { el.textContent = "Non disponibile"; return; }
      const v = parseFloat(st.state);
      const u = st.attributes.unit_of_measurement || "";
      el.textContent = isNaN(v) ? st.state : `${Math.round(v * 10) / 10} ${u}`.trim();
    }
  }

  class MdmIndietro extends Carta {
    _disegna() {
      if (!this.shadowRoot) this.attachShadow({ mode: "open" });
      this.shadowRoot.innerHTML = `
        <style>${BASE}
          button{display:inline-flex;align-items:center;gap:6px;margin:14px 2px 0;padding:10px 16px 10px 10px;border:0;border-radius:22px;
            background:var(--card-background-color);color:var(--primary-text-color);font-size:15px;cursor:pointer}
          ha-icon{--mdc-icon-size:22px}
        </style>
        <button class="t"><ha-icon icon="mdi:chevron-left"></ha-icon>Casa</button>`;
      this.shadowRoot.querySelector("button").onclick = () => this._vai(this._c.naviga || "/lovelace/casa");
    }
  }

  // Pulsante "Casa" nelle pagine del tecnico (senza menu laterale non c'è altro modo per tornare)
  function utente() {
    return document.querySelector("home-assistant")?.hass?.user;
  }
  function soloApp() {
    const u = utente();
    if (!u || u.is_admin) return;
    const p = location.pathname;
    if (p.startsWith("/lovelace") || p.startsWith("/auth") || p.startsWith("/onboarding")) return;
    history.replaceState(null, "", "/lovelace/casa");
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: true } }));
  }
  setInterval(soloApp, 400);

  function pulsanteCasa() {
    if (!utente()?.is_admin) { const x = document.getElementById("mdm-torna-casa"); if (x) x.style.display = "none"; return; }
    let b = document.getElementById("mdm-torna-casa");
    const fuori = !location.pathname.startsWith("/lovelace") && location.pathname !== "/" && !location.pathname.startsWith("/auth") && !location.pathname.startsWith("/onboarding");
    if (!fuori) { if (b) b.style.display = "none"; return; }
    if (!b) {
      b = document.createElement("button");
      b.id = "mdm-torna-casa";
      b.title = "Torna alla pagina Casa";
      b.innerHTML = '<svg viewBox="0 0 24 24" width="22" height="22"><path fill="currentColor" d="M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z"/></svg><span>Casa</span>';
      b.style.cssText = "position:fixed;left:16px;bottom:16px;z-index:9999;display:flex;align-items:center;gap:6px;padding:10px 16px 10px 12px;border:0;border-radius:24px;background:#8b5cf6;color:#fff;font:600 15px Roboto,system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.35);cursor:pointer";
      b.onclick = () => {
        history.pushState(null, "", "/lovelace/casa");
        window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
      };
      document.body.appendChild(b);
    }
    b.style.display = "flex";
  }
  setInterval(pulsanteCasa, 800);

  // App con la versione vecchia in memoria (succede sui telefoni): se sul NUC c'è una versione
  // più nuova di questa pagina, svuoto la memoria dell'app e ricarico. Tenere uguale a versione.txt
  const VERSIONE_PAGINA = 16;
  async function controllaVersione() {
    try {
      const r = await fetch(`/local/mdm/versione.txt?t=${Date.now()}`, { cache: "no-store" });
      if (!r.ok) return;
      const sul_nuc = parseInt(await r.text(), 10);
      if (!(sul_nuc > VERSIONE_PAGINA)) return;
      let fatto = 0;
      try { fatto = +sessionStorage.getItem("mdm-versione") || 0; } catch (e) { /* */ }
      if (Date.now() - fatto < 600000) return;
      try { sessionStorage.setItem("mdm-versione", String(Date.now())); } catch (e) { /* */ }
      try { if (window.caches) for (const k of await caches.keys()) await caches.delete(k); } catch (e) { /* */ }
      try { const regs = await navigator.serviceWorker?.getRegistrations?.(); for (const g of regs || []) await g.update(); } catch (e) { /* */ }
      location.reload();
    } catch (e) { /* senza rete: riprovo dopo */ }
  }
  setTimeout(controllaVersione, 5000);
  setInterval(controllaVersione, 600000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) controllaVersione(); });

  const def = (n, c) => { if (!customElements.get(n)) customElements.define(n, c); };
  def("ll-strategy-dashboard-mdm-casa", MdmCasaStrategy);
  def("ll-strategy-dashboard-mdm-riscaldamento", MdmRiscaldamentoStrategy);
  def("ll-strategy-view-mdm-vista-riscaldamento", MdmVistaRiscaldamento);
  def("ll-strategy-view-mdm-vista-energia", MdmVistaEnergia);
  def("mdm-benvenuto", MdmBenvenuto);
  def("mdm-titolo", MdmTitolo);
  def("mdm-pulsante", MdmPulsante);
  def("mdm-indietro", MdmIndietro);
})();
