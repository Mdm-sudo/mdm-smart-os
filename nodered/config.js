// ============================================================
//  ⚙️ CONFIGURAZIONE CASA – l'unico blocco da modificare
//  Dopo una modifica premi "Distribuisci" (Deploy) in alto a destra.
//
//  NOMI DA USARE NEI DISPOSITIVI (uguali in tutte le case):
//    Sonda <Stanza>   = temperatura della stanza      es. "Sonda Cucina"
//    TERMO <STANZA>   = sonda sul termosifone         es. "TERMO CUCINA"
//    Sonda Esterna    = temperatura esterna (se manca usa il meteo)
//    Finestre/porte   = sensori di apertura con il nome della stanza
//                       es. "Finestra Cucina", "Porta Bagno" (solo dove ci sono)
// ============================================================
flow.set("config", {

  // ---------------- ZONE ----------------
  // stanze: nomi come nelle sonde ("Sonda Cucina" -> "Cucina")
  // valvole: nome o entity_id delle valvole/relè che aprono la zona
  // clima: condizionatori della zona. Se la zona ha valvole il clima dà
  //        solo una spinta; se non ne ha, il clima è il riscaldamento.
  // comfort / notte / fuori_casa: temperature di partenza (poi le cambi
  //        dai comandi "GIORNO comfort", "GIORNO notte", ... nell'app)
  zone: {
    GIORNO: {
      stanze: ["Cucina", "Sala"],
      valvole: ["Valvola Giorno"],
      clima: ["climate.salotto_condizionatore_sala"],
      comfort: 20, notte: 18, fuori_casa: 17,
    },
    BAGNO: {
      stanze: ["Bagno"],
      valvole: ["Valvola Bagno"],
      comfort: 20, notte: 18, fuori_casa: 17,
      doccia: true, doccia_temperatura: 23,   // spinta prima della doccia
    },
    NOTTE: {
      stanze: ["Ingresso", "Camera"],
      clima: ["Clima Ingresso"],              // unica fonte di calore
      comfort: 18, notte: 17, fuori_casa: 16,
    },
    // PER AGGIUNGERE UNA ZONA copia un blocco qui sopra, es.:
    // TAVERNA: { stanze: ["Taverna"], valvole: ["Valvola Taverna"], comfort: 19, notte: 17, fuori_casa: 16 },
  },

  // ---------------- CALDAIA ----------------
  // si accende solo quando almeno una zona con valvola chiede calore
  caldaia: "switch.caldaia",

  // ---------------- ORARI DI PARTENZA ----------------
  // (poi li cambi dall'app: "Riscaldamento sveglia/letto/doccia")
  sveglia: "06:30", letto: "22:30", doccia: "07:00",

  // ---------------- REGOLE ----------------
  pausa_caldaia_minuti: 60,     // caldaia ferma almeno 1 ora dopo lo spegnimento
  minimo_acceso_minuti: 10,     // niente accendi-spegni
  isteresi: 0.3,                // °C sotto l'obiettivo prima di accendere
  spinta_clima_sotto: 1.5,      // il clima "spinta" parte solo se manca più di così
  finestra_minuti: 2,           // finestra aperta da più di 2 min = zona ferma
  antigelo: 7,                  // zona spenta: avviso se scende sotto
  estate_da: 18,                // media esterna 24h sopra -> niente riscaldamento
  rientro_km: 10,               // ti avvicini a casa entro 10 km -> scalda (0 = mai)
  allarme_disattivo_vuol_dire_in_casa: true,
});
node.status({ fill: "green", shape: "dot", text: "configurazione caricata" });
return msg;
