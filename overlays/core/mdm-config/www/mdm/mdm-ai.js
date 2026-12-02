// MDM Smart – pagina "AI tecnico" (intelligenza artificiale locale, solo amministratori)
(() => {
  const sx = (s) => String(s ?? "").replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  // testo con blocchi di codice ``` ... ``` copiabili
  function formatta(t) {
    const parti = String(t).split("```");
    return parti.map((p, i) => {
      if (i % 2 === 0) return `<p>${sx(p).replace(/\n/g, "<br>")}</p>`;
      const codice = p.replace(/^[a-z]*\n/i, "");
      return `<div class="codice"><button class="copia">Copia</button><pre>${sx(codice)}</pre></div>`;
    }).join("");
  }

  class MdmAiTecnico extends HTMLElement {
    constructor() {
      super();
      this.messaggi = [];
      this.attachShadow({ mode: "open" });
      this.shadowRoot.innerHTML = `
        <style>
          :host{display:block;height:100%;background:var(--primary-background-color);color:var(--primary-text-color);font-family:var(--ha-font-family-body,Roboto,system-ui,sans-serif)}
          .pagina{max-width:900px;margin:0 auto;height:100%;display:flex;flex-direction:column;padding:16px;box-sizing:border-box}
          header{display:flex;align-items:center;gap:12px;padding:4px 4px 12px}
          header img{width:40px;height:40px}
          h1{font-size:22px;margin:0;font-weight:600}
          .stato{font-size:13px;color:var(--secondary-text-color)}
          .chat{flex:1;overflow:auto;display:flex;flex-direction:column;gap:10px;padding:8px 2px}
          .msg{max-width:85%;padding:10px 14px;border-radius:16px;line-height:1.45;font-size:15px}
          .msg p{margin:0 0 6px}
          .tu{align-self:flex-end;background:var(--primary-color);color:#fff;border-bottom-right-radius:4px}
          .ai{align-self:flex-start;background:var(--card-background-color);border:1px solid var(--divider-color,#2c2350);border-bottom-left-radius:4px}
          .codice{position:relative;margin:6px 0}
          pre{background:#0b0716;color:#e7e3ff;padding:12px;border-radius:10px;overflow:auto;font-size:13px;margin:0}
          .copia{position:absolute;top:6px;right:6px;border:0;border-radius:8px;padding:4px 10px;background:var(--primary-color);color:#fff;cursor:pointer;font-size:12px}
          .esempi{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 10px}
          .esempi button{border:1px solid var(--divider-color,#2c2350);background:var(--card-background-color);color:var(--primary-text-color);border-radius:16px;padding:8px 12px;cursor:pointer;font-size:13px}
          form{display:flex;gap:8px;padding-top:8px}
          textarea{flex:1;resize:none;border-radius:14px;border:1px solid var(--divider-color,#2c2350);background:var(--card-background-color);color:var(--primary-text-color);padding:12px;font:inherit;font-size:15px;min-height:48px;max-height:160px}
          form button{border:0;border-radius:14px;padding:0 18px;background:var(--primary-color);color:#fff;font-weight:600;cursor:pointer}
          form button:disabled{opacity:.5}
        </style>
        <div class="pagina">
          <header><img src="/static/icons/favicon-512x512.png" alt=""><div><h1>AI tecnico</h1><div class="stato">controllo...</div></div></header>
          <div class="esempi">
            <button>Quali dispositivi hanno la batteria bassa?</button>
            <button>Che temperatura c'è in ogni stanza?</button>
            <button>Crea un'automazione: luci esterne accese al tramonto e spente a mezzanotte</button>
            <button>Quali dispositivi non sono disponibili?</button>
          </div>
          <div class="chat"></div>
          <form><textarea rows="1" placeholder="Chiedi qualcosa all'AI della casa..."></textarea><button type="submit">Invia</button></form>
        </div>`;
      const $ = (q) => this.shadowRoot.querySelector(q);
      this.$chat = $(".chat");
      this.$stato = $(".stato");
      this.$testo = $("textarea");
      this.$invia = $("form button");
      $("form").addEventListener("submit", (e) => { e.preventDefault(); this.invia(); });
      this.$testo.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); this.invia(); } });
      this.shadowRoot.querySelectorAll(".esempi button").forEach((b) => b.addEventListener("click", () => { this.$testo.value = b.textContent; this.invia(); }));
      this.$chat.addEventListener("click", (e) => {
        if (!e.target.classList.contains("copia")) return;
        navigator.clipboard?.writeText(e.target.nextElementSibling.textContent);
        e.target.textContent = "Copiato";
        setTimeout(() => (e.target.textContent = "Copia"), 1500);
      });
    }

    set hass(h) { this._hass = h; if (!this._timer) { this.aggiornaStato(); this._timer = setInterval(() => this.aggiornaStato(), 5000); } }
    disconnectedCallback() { clearInterval(this._timer); this._timer = null; }

    async token() {
      const a = this._hass.auth;
      if (a.expired) await a.refreshAccessToken();
      return a.accessToken;
    }

    async aggiornaStato() {
      try {
        const r = await fetch("/api/mdm/ai", { headers: { Authorization: "Bearer " + (await this.token()) } });
        const d = await r.json();
        this.$stato.textContent = `Modello ${d.modello} · ${d.stato}${d.percentuale != null ? " " + d.percentuale + "%" : ""} · gira sul NUC, senza cloud`;
      } catch (e) { this.$stato.textContent = "AI non raggiungibile"; }
    }

    aggiungi(ruolo, testo) {
      const div = document.createElement("div");
      div.className = "msg " + (ruolo === "user" ? "tu" : "ai");
      div.innerHTML = ruolo === "user" ? `<p>${sx(testo)}</p>` : formatta(testo);
      this.$chat.appendChild(div);
      this.$chat.scrollTop = this.$chat.scrollHeight;
      return div;
    }

    async invia() {
      const testo = this.$testo.value.trim();
      if (!testo || this.$invia.disabled) return;
      this.$testo.value = "";
      this.messaggi.push({ role: "user", content: testo });
      this.aggiungi("user", testo);
      const div = this.aggiungi("assistant", "Sto pensando... (sul NUC può volerci anche un minuto)");
      this.$invia.disabled = true;
      let risposta = "";
      try {
        const r = await fetch("/api/mdm/ai", {
          method: "POST",
          headers: { "Content-Type": "application/json", Authorization: "Bearer " + (await this.token()) },
          body: JSON.stringify({ messaggi: this.messaggi }),
        });
        if (!r.ok || !r.body) throw new Error((await r.json().catch(() => ({}))).message || r.status);
        const lettore = r.body.getReader();
        const dec = new TextDecoder();
        for (;;) {
          const { done, value } = await lettore.read();
          if (done) break;
          risposta += dec.decode(value, { stream: true });
          div.innerHTML = formatta(risposta);
          this.$chat.scrollTop = this.$chat.scrollHeight;
        }
      } catch (e) {
        risposta = risposta || `Errore: ${e.message || e}`;
        div.innerHTML = formatta(risposta);
      }
      this.messaggi.push({ role: "assistant", content: risposta });
      this.$invia.disabled = false;
      this.$testo.focus();
    }
  }
  if (!customElements.get("mdm-ai-tecnico")) customElements.define("mdm-ai-tecnico", MdmAiTecnico);
})();
