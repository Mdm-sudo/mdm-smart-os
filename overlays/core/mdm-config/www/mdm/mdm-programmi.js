// MDM Smart – "I miei programmi": accendi/spegni le cose agli orari che vuoi.
// Pensata per il cliente: frasi in italiano, pochi passi grandi, niente termini tecnici.
// Sotto usa Scheduler (gli stessi programmi di prima restano validi).
(() => {
  const GIORNI = [["mon", "Lun"], ["tue", "Mar"], ["wed", "Mer"], ["thu", "Gio"], ["fri", "Ven"], ["sat", "Sab"], ["sun", "Dom"]];
  const FERIALI = ["mon", "tue", "wed", "thu", "fri"];
  const WEEKEND = ["sat", "sun"];
  const DOMINI = {
    light: { nome: "Luci", icona: "mdi:lightbulb", fare: [["turn_on", "Accendi"], ["turn_off", "Spegni"]] },
    switch: { nome: "Prese e interruttori", icona: "mdi:power-socket-eu", fare: [["turn_on", "Accendi"], ["turn_off", "Spegni"]] },
    cover: { nome: "Tapparelle", icona: "mdi:window-shutter", fare: [["open_cover", "Apri"], ["close_cover", "Chiudi"]] },
    climate: { nome: "Clima", icona: "mdi:air-conditioner", fare: [["turn_on", "Accendi"], ["turn_off", "Spegni"]] },
    fan: { nome: "Ventilatori", icona: "mdi:fan", fare: [["turn_on", "Accendi"], ["turn_off", "Spegni"]] },
    input_boolean: { nome: "Comandi", icona: "mdi:toggle-switch", fare: [["turn_on", "Accendi"], ["turn_off", "Spegni"]] },
    scene: { nome: "Scene", icona: "mdi:palette", fare: [["turn_on", "Attiva"]] },
    script: { nome: "Scene", icona: "mdi:script-text", fare: [["turn_on", "Avvia"]] },
  };
  const VERBO = { turn_on: "accendi", turn_off: "spegni", open_cover: "apri", close_cover: "chiudi" };

  const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

  function giorniFrase(w) {
    if (!w || !w.length || w.includes("daily")) return "tutti i giorni";
    if (w.includes("workday")) return "dal lunedì al venerdì";
    if (w.includes("weekend")) return "sabato e domenica";
    const s = [...w].sort((a, b) => GIORNI.findIndex((g) => g[0] === a) - GIORNI.findIndex((g) => g[0] === b));
    if (s.join() === FERIALI.join()) return "dal lunedì al venerdì";
    if (s.join() === WEEKEND.join()) return "sabato e domenica";
    if (s.length === 7) return "tutti i giorni";
    return s.map((d) => GIORNI.find((g) => g[0] === d)?.[1] || d).join(", ");
  }

  class MdmProgrammi extends HTMLElement {
    setConfig(c) { this._c = c || {}; this._passo = 0; this._nuovo = null; }
    getCardSize() { return 6; }
    getGridOptions() { return { columns: 12, rows: "auto" }; }
    set hass(h) {
      const prima = this._h;
      this._h = h;
      if (!this.shadowRoot) { this.attachShadow({ mode: "open" }); this._disegna(); return; }
      // ridisegno solo se cambiano i programmi (non a ogni sensore che si muove)
      const firma = this._firma(h);
      if (!prima || firma !== this._ultimaFirma) this._disegna();
    }
    _firma(h) {
      return Object.values(h.states).filter((s) => s.entity_id.startsWith("switch.schedule_")).map((s) => s.entity_id + s.state + s.last_updated).join("|");
    }
    _riscaldamento() {
      const usati = new Set();
      for (const s of Object.values(this._h.states)) {
        if (!s.entity_id.startsWith("sensor.riscaldamento_")) continue;
        for (const k of ["valvole", "clima", "caldaia", "aiuto_aria"]) {
          const v = s.attributes[k];
          for (const x of Array.isArray(v) ? v : v ? [v] : []) usati.add(x);
        }
      }
      return usati;
    }
    _dispositivi() {
      const h = this._h, risc = this._riscaldamento();
      const ent = h.entities || {};
      return Object.values(h.states)
        .filter((s) => {
          const d = s.entity_id.split(".")[0];
          if (!DOMINI[d] || s.entity_id.startsWith("switch.schedule_") || risc.has(s.entity_id)) return false;
          const e = ent[s.entity_id];
          if (e && (e.entity_category || e.hidden)) return false;
          return s.state !== "unavailable";
        })
        .map((s) => ({ id: s.entity_id, nome: s.attributes.friendly_name || s.entity_id, dominio: s.entity_id.split(".")[0] }))
        .sort((a, b) => a.nome.localeCompare(b.nome, "it"));
    }
    _programmi() {
      return Object.values(this._h.states)
        .filter((s) => s.entity_id.startsWith("switch.schedule_"))
        .map((s) => {
          const a = s.attributes;
          const ent = (a.entities || [])[0];
          const az = (a.actions || [])[0]?.service || "";
          const ora = String((a.timeslots || [])[0] || "").slice(0, 5);
          const nome = ent ? this._h.states[ent]?.attributes?.friendly_name || ent : "";
          const verbo = VERBO[az.split(".")[1]] || az;
          return { id: s.entity_id, acceso: s.state !== "off", frase: `Alle ${ora}, ${giorniFrase(a.weekdays)}: ${verbo} ${nome}`, a };
        })
        .sort((x, y) => x.frase.localeCompare(y.frase));
    }

    _disegna() {
      if (!this._h || !this.shadowRoot) return;
      this._ultimaFirma = this._firma(this._h);
      const st = `
        <style>
          :host{display:block}
          .t{font-family:var(--paper-font-body1_-_font-family, inherit)}
          .card{background:var(--card-background-color);border-radius:20px;padding:18px;border:1px solid var(--divider-color);margin-bottom:12px}
          h3{margin:0 0 4px;font-size:22px;font-weight:600;color:var(--primary-text-color)}
          .sub{color:var(--secondary-text-color);font-size:15px;margin:0 0 14px}
          button{font:inherit;cursor:pointer;border:0;border-radius:14px}
          .grande{width:100%;padding:18px;font-size:18px;font-weight:600;background:#8b5cf6;color:#fff;display:flex;align-items:center;justify-content:center;gap:10px}
          .riga{display:flex;align-items:center;gap:12px;padding:14px;border-radius:16px;background:rgba(139,92,246,.08);margin-top:10px}
          .riga .fr{flex:1;font-size:17px;color:var(--primary-text-color);line-height:1.35}
          .riga.spento .fr{opacity:.5}
          .tog{padding:10px 14px;font-size:15px;font-weight:600;min-width:84px}
          .tog.si{background:#22c55e;color:#fff}.tog.no{background:var(--divider-color);color:var(--primary-text-color)}
          .canc{background:transparent;color:var(--secondary-text-color);padding:8px}
          .vuoto{color:var(--secondary-text-color);font-size:16px;padding:10px 2px}
          .scelte{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
          .sc{padding:16px 12px;font-size:16px;background:rgba(139,92,246,.1);color:var(--primary-text-color);text-align:left;display:flex;gap:10px;align-items:center}
          .sc.on{background:#8b5cf6;color:#fff}
          .gr{font-size:14px;font-weight:600;color:var(--secondary-text-color);margin:14px 0 6px;text-transform:uppercase;letter-spacing:.5px}
          input[type=time]{font-size:34px;padding:10px 14px;border-radius:14px;border:2px solid #8b5cf6;background:transparent;color:var(--primary-text-color);color-scheme:dark}
          input[type=search]{width:100%;box-sizing:border-box;font-size:17px;padding:12px 14px;border-radius:14px;border:1px solid var(--divider-color);background:transparent;color:var(--primary-text-color);margin-bottom:6px}
          .piede{display:flex;gap:10px;margin-top:18px}
          .piede button{flex:1;padding:16px;font-size:17px;font-weight:600}
          .indietro{background:var(--divider-color);color:var(--primary-text-color)}
          .avanti{background:#8b5cf6;color:#fff}
          .avanti[disabled]{opacity:.4;cursor:default}
          .frase{font-size:22px;line-height:1.4;color:var(--primary-text-color);padding:16px;border-radius:16px;background:rgba(34,197,94,.12)}
          .passi{display:flex;gap:6px;margin-bottom:14px}.passi i{flex:1;height:6px;border-radius:3px;background:var(--divider-color)}.passi i.f{background:#8b5cf6}
          ha-icon{--mdc-icon-size:24px}
        </style>`;
      const errore = this._errore ? `<div class="card" style="border-color:#ef4444;color:#ef4444">${esc(this._errore)}</div>` : "";
      this._errore = null;
      this.shadowRoot.innerHTML = st + `<div class="t">${errore}${this._nuovo ? this._htmlNuovo() : this._htmlElenco()}</div>`;
      this._collega();
    }

    _htmlElenco() {
      const p = this._programmi();
      return `<div class="card">
        <h3>I miei programmi</h3>
        <p class="sub">Le cose che si accendono e si spengono da sole, agli orari che scegli tu.</p>
        <button class="grande" data-a="nuovo"><ha-icon icon="mdi:plus-circle"></ha-icon> Nuovo programma</button>
        ${p.length ? p.map((x) => `
          <div class="riga ${x.acceso ? "" : "spento"}">
            <div class="fr">${esc(x.frase)}</div>
            <button class="tog ${x.acceso ? "si" : "no"}" data-a="tog" data-id="${x.id}">${x.acceso ? "Attivo" : "Spento"}</button>
            <button class="canc" data-a="canc" data-id="${x.id}" title="Elimina">${this._conferma === x.id ? "<b style='color:#ef4444'>Elimina?</b>" : "<ha-icon icon='mdi:trash-can-outline'></ha-icon>"}</button>
          </div>`).join("") : `<div class="vuoto">Non hai ancora nessun programma. Tocca «Nuovo programma» per crearne uno.</div>`}
      </div>`;
    }

    _htmlNuovo() {
      const n = this._nuovo, passi = `<div class="passi">${[0, 1, 2, 3].map((i) => `<i class="${i <= this._passo ? "f" : ""}"></i>`).join("")}</div>`;
      const piede = (ok, testo = "Avanti") => `<div class="piede"><button class="indietro" data-a="indietro">${this._passo ? "Indietro" : "Annulla"}</button><button class="avanti" data-a="avanti" ${ok ? "" : "disabled"}>${testo}</button></div>`;
      if (this._passo === 0) {
        const cerca = (n.cerca || "").toLowerCase();
        const lista = this._dispositivi().filter((d) => !cerca || d.nome.toLowerCase().includes(cerca));
        const gruppi = {};
        for (const d of lista) (gruppi[DOMINI[d.dominio].nome] ||= []).push(d);
        return `<div class="card">${passi}<h3>Cosa vuoi comandare?</h3>
          <input type="search" placeholder="Cerca (es. luce cucina)" value="${esc(n.cerca || "")}" data-a="cerca">
          ${Object.entries(gruppi).map(([g, ds]) => `<div class="gr">${esc(g)}</div><div class="scelte">${ds.map((d) => `
            <button class="sc ${n.id === d.id ? "on" : ""}" data-a="disp" data-id="${d.id}"><ha-icon icon="${DOMINI[d.dominio].icona}"></ha-icon>${esc(d.nome)}</button>`).join("")}</div>`).join("") || `<div class="vuoto">Nessun dispositivo trovato.</div>`}
          ${piede(!!n.id)}</div>`;
      }
      if (this._passo === 1) {
        const fare = DOMINI[n.id.split(".")[0]].fare;
        return `<div class="card">${passi}<h3>Cosa deve fare ${esc(this._nomeDi(n.id))}?</h3>
          <div class="scelte">${fare.map(([s, t]) => `<button class="sc ${n.servizio === s ? "on" : ""}" data-a="fare" data-s="${s}" style="font-size:20px;justify-content:center">${t}</button>`).join("")}</div>
          ${piede(!!n.servizio)}</div>`;
      }
      if (this._passo === 2) {
        const g = n.giorni;
        const chip = (val, t) => `<button class="sc ${JSON.stringify(g) === JSON.stringify(val) ? "on" : ""}" data-a="giorni" data-g='${JSON.stringify(val)}'>${t}</button>`;
        return `<div class="card">${passi}<h3>A che ora?</h3>
          <input type="time" value="${n.ora || "07:00"}" data-a="ora">
          <h3 style="margin-top:20px">Quali giorni?</h3>
          <div class="scelte">${chip(["daily"], "Tutti i giorni")}${chip(FERIALI, "Lunedì – Venerdì")}${chip(WEEKEND, "Sabato e domenica")}</div>
          <div class="gr">Oppure scegli i giorni</div>
          <div class="scelte">${GIORNI.map(([k, t]) => `<button class="sc ${g.includes(k) && !g.includes("daily") ? "on" : ""}" data-a="giorno" data-k="${k}" style="justify-content:center">${t}</button>`).join("")}</div>
          ${piede(!!n.ora && g.length > 0)}</div>`;
      }
      return `<div class="card">${passi}<h3>Va bene così?</h3>
        <div class="frase">${esc(this._frase())}</div>
        ${piede(true, "✔ Salva il programma")}</div>`;
    }

    _nomeDi(id) { return this._h.states[id]?.attributes?.friendly_name || id; }
    _frase() {
      const n = this._nuovo;
      const verbo = DOMINI[n.id.split(".")[0]].fare.find((f) => f[0] === n.servizio)?.[1] || "";
      return `Alle ${n.ora}, ${giorniFrase(n.giorni)}: ${verbo.toLowerCase()} ${this._nomeDi(n.id)}`;
    }

    _collega() {
      const r = this.shadowRoot;
      r.querySelectorAll("[data-a]").forEach((el) => {
        const a = el.dataset.a;
        if (a === "cerca") {
          el.addEventListener("input", () => { this._nuovo.cerca = el.value; const pos = el.selectionStart; this._disegna(); const ni = this.shadowRoot.querySelector("[data-a=cerca]"); ni.focus(); ni.setSelectionRange(pos, pos); });
          return;
        }
        if (a === "ora") { el.addEventListener("change", () => { this._nuovo.ora = el.value; this._disegna(); }); return; }
        el.addEventListener("click", () => this._azione(a, el));
      });
    }

    async _azione(a, el) {
      const h = this._h;
      try {
        if (a === "nuovo") { this._nuovo = { giorni: ["daily"], ora: "07:00" }; this._passo = 0; }
        else if (a === "disp") { this._nuovo.id = el.dataset.id; this._nuovo.servizio = null; }
        else if (a === "fare") { this._nuovo.servizio = el.dataset.s; }
        else if (a === "giorni") { this._nuovo.giorni = JSON.parse(el.dataset.g); }
        else if (a === "giorno") {
          let g = this._nuovo.giorni.filter((x) => x !== "daily");
          g = g.includes(el.dataset.k) ? g.filter((x) => x !== el.dataset.k) : [...g, el.dataset.k];
          this._nuovo.giorni = g;
        }
        else if (a === "indietro") { if (this._passo) this._passo--; else this._nuovo = null; }
        else if (a === "avanti") {
          if (this._passo < 3) this._passo++;
          else {
            const n = this._nuovo, dom = n.id.split(".")[0];
            const giorni = n.giorni.length === 7 ? ["daily"] : n.giorni;
            await h.callService("scheduler", "add", {
              weekdays: giorni,
              timeslots: [{ start: `${n.ora}:00`, actions: [{ service: `${dom}.${n.servizio}`, entity_id: n.id }] }],
              repeat_type: "repeat",
              name: this._frase(),
            });
            this._nuovo = null;
          }
        }
        else if (a === "tog") {
          const st = h.states[el.dataset.id];
          await h.callService("switch", st && st.state !== "off" ? "turn_off" : "turn_on", { entity_id: el.dataset.id });
        }
        else if (a === "canc") {
          // due tocchi per eliminare (niente finestre che sul telefono possono non comparire)
          if (this._conferma === el.dataset.id) { this._conferma = null; await h.callService("scheduler", "remove", { entity_id: el.dataset.id }); }
          else { this._conferma = el.dataset.id; setTimeout(() => { if (this._conferma === el.dataset.id) { this._conferma = null; this._disegna(); } }, 4000); }
        }
      } catch (err) {
        this._errore = "Non sono riuscito: " + (err?.message || err);
      }
      this._disegna();
    }
  }

  if (!customElements.get("mdm-programmi")) customElements.define("mdm-programmi", MdmProgrammi);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "mdm-programmi", name: "MDM · I miei programmi", description: "Programmi orari semplici per il cliente" });
})();
