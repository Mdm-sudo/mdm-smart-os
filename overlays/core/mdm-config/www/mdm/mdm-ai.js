// MDM Smart – pagina "AI tecnico" (AI locale sul NUC, solo amministratori)
// Le richieste lavorano in sottofondo: puoi chiudere la pagina e tornare dopo.
(() => {
  const sx = (s) => String(s ?? "").replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  function formatta(t) {
    return String(t).split("```").map((p, i) => {
      if (i % 2 === 0) return p.trim() ? `<p>${sx(p.trim()).replace(/\n/g, "<br>")}</p>` : "";
      return `<div class="codice"><button class="copia">Copia</button><pre>${sx(p.replace(/^[a-z]*\n/i, ""))}</pre></div>`;
    }).join("");
  }
  const Riconoscimento = window.SpeechRecognition || window.webkitSpeechRecognition;

  class MdmAiTecnico extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this.shadowRoot.innerHTML = `
        <style>
          :host{display:block;height:100%;background:var(--primary-background-color);color:var(--primary-text-color);font-family:var(--ha-font-family-body,Roboto,system-ui,sans-serif)}
          .pagina{max-width:900px;margin:0 auto;height:100%;display:flex;flex-direction:column;padding:16px;box-sizing:border-box}
          header{display:flex;align-items:center;gap:12px;padding:4px 4px 12px}
          header img{width:40px;height:40px} h1{font-size:22px;margin:0;font-weight:600}
          .stato{font-size:13px;color:var(--secondary-text-color)}
          .chat{flex:1;overflow:auto;display:flex;flex-direction:column;gap:10px;padding:8px 2px}
          .msg{max-width:88%;padding:10px 14px;border-radius:16px;line-height:1.45;font-size:15px}
          .msg p{margin:0 0 6px}
          .tu{align-self:flex-end;background:var(--primary-color);color:#fff;border-bottom-right-radius:4px}
          .ai{align-self:flex-start;background:var(--card-background-color);border:1px solid var(--divider-color,#2c2350);border-bottom-left-radius:4px}
          .passi{font-size:12px;color:var(--secondary-text-color);margin-top:6px}
          .aiuto{font-size:13px;color:var(--secondary-text-color);margin-top:8px}
          .controlli{font-size:13px;margin-top:8px;color:#22c55e}
          .codice{position:relative;margin:6px 0}
          pre{background:#0b0716;color:#e7e3ff;padding:12px;border-radius:10px;overflow:auto;font-size:13px;margin:0}
          .copia{position:absolute;top:6px;right:6px;border:0;border-radius:8px;padding:4px 10px;background:var(--primary-color);color:#fff;cursor:pointer;font-size:12px}
          .azioni{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}
          .azioni button{border:0;border-radius:10px;padding:8px 12px;cursor:pointer;font-size:13px;background:#22c55e;color:#04110a;font-weight:600}
          .azioni button.leggi{background:var(--secondary-background-color,#241a45);color:var(--primary-text-color)}
          .esempi{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 10px}
          .esempi button{border:1px solid var(--divider-color,#2c2350);background:var(--card-background-color);color:var(--primary-text-color);border-radius:16px;padding:8px 12px;cursor:pointer;font-size:13px}
          form{display:flex;gap:8px;padding-top:8px}
          textarea{flex:1;resize:none;border-radius:14px;border:1px solid var(--divider-color,#2c2350);background:var(--card-background-color);color:var(--primary-text-color);padding:12px;font:inherit;font-size:15px;min-height:48px;max-height:160px}
          form button{border:0;border-radius:14px;padding:0 16px;background:var(--primary-color);color:#fff;font-weight:600;cursor:pointer;font-size:15px}
          form button.mic{background:var(--card-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color,#2c2350);font-size:20px}
          form button.mic.ascolta{background:#ef4444;color:#fff}
        </style>
        <div class="pagina">
          <header><img src="/static/icons/favicon-512x512.png" alt=""><div><h1>AI tecnico</h1><div class="stato">controllo...</div></div></header>
          <div class="esempi">
            <button>Crea un'automazione: luci esterne accese al tramonto e spente a mezzanotte</button>
            <button>Node-RED: avvisami se la porta d'ingresso resta aperta più di 5 minuti</button>
            <button>Quali dispositivi hanno la batteria bassa?</button>
            <button>Quali dispositivi non sono disponibili?</button>
          </div>
          <div class="chat"></div>
          <form><button type="button" class="mic" title="Parla">🎤</button><textarea rows="1" placeholder="Chiedi all'AI della casa (anche a voce con 🎤)..."></textarea><button type="submit">Invia</button></form>
        </div>`;
      const $ = (q) => this.shadowRoot.querySelector(q);
      this.$chat = $(".chat"); this.$stato = $(".stato"); this.$testo = $("textarea"); this.$mic = $(".mic");
      $("form").addEventListener("submit", (e) => { e.preventDefault(); this.invia(); });
      this.$testo.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); this.invia(); } });
      this.shadowRoot.querySelectorAll(".esempi button").forEach((b) => b.addEventListener("click", () => { this.$testo.value = b.textContent; this.invia(); }));
      this.$mic.addEventListener("click", () => this.ascolta());
      if (!Riconoscimento) this.$mic.style.display = "none";
      this.$chat.addEventListener("click", (e) => this.clic(e));
      this.letti = new Set();
    }

    set hass(h) { this._hass = h; if (!this._timer) { this.aggiorna(); this._timer = setInterval(() => this.aggiorna(), 4000); } }
    disconnectedCallback() { clearInterval(this._timer); this._timer = null; }

    async api(metodo, corpo) {
      const a = this._hass.auth;
      if (a.expired) await a.refreshAccessToken();
      const r = await fetch("/api/mdm/ai", { method: metodo, headers: { "Content-Type": "application/json", Authorization: "Bearer " + a.accessToken }, body: corpo ? JSON.stringify(corpo) : undefined });
      const d = await r.json();
      if (!r.ok) throw new Error(d.message || r.status);
      return d;
    }

    async aggiorna() {
      try {
        const d = await this.api("GET");
        this.$stato.textContent = `Modello ${d.modello} · ${d.stato}${d.percentuale != null ? " " + d.percentuale + "%" : ""} · gira sul NUC, senza cloud`;
        this.lavori = d.lavori || [];
        this.disegna();
      } catch (e) { this.$stato.textContent = "AI non raggiungibile: " + e.message; }
    }

    disegna() {
      const firma = JSON.stringify(this.lavori.map((l) => [l.id, l.stato, l.passi.length]));
      if (firma === this._firma) return;
      this._firma = firma;
      const giu = this.$chat.scrollTop + this.$chat.clientHeight >= this.$chat.scrollHeight - 40;
      this.$chat.innerHTML = this.lavori.map((l) => {
        const lavora = !["fatto", "errore"].includes(l.stato);
        const passi = l.passi.length ? `<div class="passi">${l.passi.map(sx).join(" → ")}</div>` : "";
        const corpo = lavora
          ? `<p>⏳ Sto lavorando… puoi anche chiudere la pagina, trovi qui il risultato.</p>${passi}`
          : `${formatta(l.risposta)}${l.controlli?.length ? `<div class="controlli">${l.controlli.map((c) => (c.startsWith("⚠️") ? sx(c) : "✔ " + sx(c))).join("<br>")}</div>` : ""}
             ${l.nodered ? `<p class="aiuto">In Node-RED: menu ☰ → <b>Importa</b> → incolla → Importa → <b>Distribuisci</b>. La scheda nasce <b>spenta</b>: controllala, poi doppio clic sulla scheda → Abilitato → Distribuisci.</p>` : ""}
             <div class="azioni">${l.creata ? `<button data-vai="${l.creata}">Apri l'automazione (è spenta)</button>` : ""}${l.config && !l.creata ? `<button data-crea="${l.id}">Crea automazione (spenta)</button>` : ""}${l.nodered ? `<button data-flusso="${l.id}">Copia flusso per Node-RED</button><button class="leggi" data-apri="1">Apri Node-RED</button>` : ""}<button class="leggi" data-leggi="${l.id}">🔊 Leggi</button></div>${passi}`;
        return `<div class="msg tu"><p>${sx(l.domanda)}</p></div><div class="msg ai">${corpo}</div>`;
      }).join("");
      if (giu) this.$chat.scrollTop = this.$chat.scrollHeight;
    }

    async clic(e) {
      const t = e.target;
      if (t.classList.contains("copia")) {
        navigator.clipboard?.writeText(t.nextElementSibling.textContent);
        t.textContent = "Copiato"; setTimeout(() => (t.textContent = "Copia"), 1500);
      } else if (t.dataset.flusso) {
        const l = this.lavori.find((x) => x.id === t.dataset.flusso);
        if (!l?.nodered) return;
        try { await navigator.clipboard.writeText(l.nodered); t.textContent = "✔ Copiato: ora incollalo in Node-RED → Importa"; }
        catch (err) { window.prompt("Copia questo testo e incollalo in Node-RED → Importa", l.nodered); }
      } else if (t.dataset.apri) {
        window.open("/hassio/ingress/a0d7b954_nodered", "_blank");
      } else if (t.dataset.vai) {
        history.pushState(null, "", `/config/automation/edit/${t.dataset.vai}`);
        window.dispatchEvent(new CustomEvent("location-changed"));
      } else if (t.dataset.crea) {
        const l = this.lavori.find((x) => x.id === t.dataset.crea);
        if (!l?.config) return;
        const id = "mdm_ai_" + Date.now();
        try {
          // initial_state: false -> nasce spenta, la accendi tu dopo averla controllata
          await this._hass.callApi("POST", `config/automation/config/${id}`, { ...l.config, id });
          // la spengo subito (resta spenta anche dopo i riavvii, finché non la accendi tu)
          for (let i = 0; i < 20; i++) {
            const e = Object.values(this._hass.states).find((x) => x.entity_id.startsWith("automation.") && x.attributes.id === id);
            if (e) { await this._hass.callService("automation", "turn_off", { entity_id: e.entity_id }); break; }
            await new Promise((r) => setTimeout(r, 500));
          }
          t.textContent = "✔ Creata (spenta): controllala in Automazioni e accendila";
          t.disabled = true;
        } catch (err) { t.textContent = "Errore: " + (err.message || err.body?.message || err); }
      } else if (t.dataset.leggi && "speechSynthesis" in window) {
        const l = this.lavori.find((x) => x.id === t.dataset.leggi);
        const testo = String(l?.risposta || "").split("```").filter((_, i) => i % 2 === 0).join(" ");
        const u = new SpeechSynthesisUtterance(testo || "Ho preparato l'automazione.");
        u.lang = "it-IT"; speechSynthesis.cancel(); speechSynthesis.speak(u);
      }
    }

    ascolta() {
      if (this._rec) { this._rec.stop(); return; }
      const rec = new Riconoscimento();
      rec.lang = "it-IT"; rec.interimResults = true; rec.continuous = false;
      const prima = this.$testo.value;
      rec.onresult = (ev) => { this.$testo.value = (prima + " " + Array.from(ev.results).map((r) => r[0].transcript).join(" ")).trim(); };
      rec.onend = () => { this._rec = null; this.$mic.classList.remove("ascolta"); if (this.$testo.value.trim() && this.$testo.value !== prima) this.invia(); };
      rec.onerror = (ev) => { this.$stato.textContent = ev.error === "not-allowed" ? "Microfono non permesso: serve l'indirizzo https (mirco.mdmsmart.com)" : "Microfono: " + ev.error; };
      this._rec = rec; this.$mic.classList.add("ascolta"); rec.start();
    }

    async invia() {
      const domanda = this.$testo.value.trim();
      if (!domanda) return;
      this.$testo.value = "";
      const storia = [];
      for (const l of (this.lavori || []).slice(-3)) if (l.stato === "fatto") storia.push({ role: "user", content: l.domanda }, { role: "assistant", content: l.risposta });
      try { await this.api("POST", { domanda, storia }); this._firma = null; await this.aggiorna(); this.$chat.scrollTop = this.$chat.scrollHeight; }
      catch (e) { this.$stato.textContent = "Errore: " + e.message; }
    }
  }
  if (!customElements.get("mdm-ai-tecnico")) customElements.define("mdm-ai-tecnico", MdmAiTecnico);
})();
