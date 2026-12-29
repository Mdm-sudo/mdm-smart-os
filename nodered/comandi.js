// Crea nell'app i comandi del riscaldamento che mancano (una volta sola).
const cfg = flow.get("config");
const ha = global.get("homeassistant");
const S = (ha && ha.homeAssistant && ha.homeAssistant.states) || {};
const slug = (s) => String(s).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
const out = [];
function crea(tipo, dati) { if (!S[`${tipo}.${slug(dati.name)}`]) out.push({ payload: { type: `${tipo}/create`, ...dati } }); }
for (const [zona, z] of Object.entries(cfg.zone)) {
  crea("input_boolean", { name: `Riscaldamento ${zona}`, icon: "mdi:radiator", initial: true });
  crea("input_boolean", { name: `Riscaldamento ${zona} automatico`, icon: "mdi:brain", initial: true });
  const n = (nome, v, icon) => crea("input_number", { name: `${zona} ${nome}`, min: 5, max: 28, step: 0.5, mode: "box", unit_of_measurement: "°C", icon, initial: v });
  n("comfort", z.comfort, "mdi:home-thermometer");
  n("notte", z.notte, "mdi:weather-night");
  n("fuori casa", z.fuori_casa, "mdi:home-export-outline");
  if (z.doccia) n("doccia", z.doccia_temperatura || z.comfort + 2, "mdi:shower");
  n("minima", z.minima ?? Math.min(z.notte, z.fuori_casa), "mdi:thermometer-low");
  const g = (nome, v, min0, icon) => crea("input_number", { name: `${zona} ${nome}`, min: min0, max: 3, step: 0.1, mode: "box", unit_of_measurement: "°C", icon, initial: v });
  g("accendi sotto", z.accendi_sotto ?? cfg.isteresi, 0.1, "mdi:arrow-down-bold");
  g("spegni sopra", z.spegni_sopra ?? ((z.valvole || []).length ? 0 : (cfg.clima_spegni_sopra ?? 1)), 0, "mdi:arrow-up-bold");
  if ((z.valvole || []).length) {
    crea("input_boolean", { name: `${zona} termo automatico`, icon: "mdi:auto-fix", initial: true });
    crea("input_number", { name: `${zona} termo max`, min: 30, max: 75, step: 1, mode: "box", unit_of_measurement: "°C", icon: "mdi:thermometer-chevron-up", initial: 55 });
    crea("input_number", { name: `${zona} termo min`, min: 20, max: 60, step: 1, mode: "box", unit_of_measurement: "°C", icon: "mdi:thermometer-chevron-down", initial: 38 });
  }
}
const ora = (nome, v, icon) => crea("input_datetime", { name: `Riscaldamento ${nome}`, has_date: false, has_time: true, icon, initial: v + ":00" });
ora("sveglia", cfg.sveglia, "mdi:alarm");
ora("letto", cfg.letto, "mdi:bed");
ora("doccia", cfg.doccia, "mdi:shower-head");
node.status({ text: out.length ? `creo ${out.length} comandi` : "comandi già presenti" });
return [out];
