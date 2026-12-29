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

  // ---------------- ZONE (casa Mirco) ----------------
  zone: {
    GIORNO: {
      stanze: ["Sala Pranzo", "Cucina"],              // Sonda Sala Pranzo, TERMO Sala Pranzo (+ Sonda Cucina quando la metti)
      valvole: ["switch.valvola_giorno"],
      clima: ["climate.salotto_condizionatore_sala"], // solo spinta
      comfort: 20, notte: 18, fuori_casa: 17,
    },
    BAGNO: {
      stanze: ["Bagno"],                              // Sonda Bagno, TERMO Bagno
      valvole: ["switch.valvola_bagno"],
      comfort: 20, notte: 18, fuori_casa: 17,
      doccia: true, doccia_temperatura: 23,
      aiuto_aria: ["switch.deumidificatore"],         // acceso mentre i termo scaldano: muove l'aria
    },
    NOTTE: {
      stanze: ["Ingresso", "Camera"],                 // manca "Sonda Ingresso": per ora usa la temperatura del clima
      clima: ["climate.ingresso_condizionatore_ingresso"], // unica fonte di calore
      comfort: 18, notte: 17, fuori_casa: 16,
    },
  },

  // ---------------- CALDAIA E ALLARME ----------------
  caldaia: "switch.caldaia",
  allarme: "alarm_control_panel.pannello_di_sicurezza_intelligente",

  // ---------------- ORARI DI PARTENZA ----------------
  // (poi li cambi dall'app: "Riscaldamento sveglia/letto/doccia")
  sveglia: "06:30", letto: "22:30", doccia: "07:00",

  // ---------------- REGOLE ----------------
  pausa_caldaia_minuti: 60,     // caldaia ferma almeno 1 ora dopo lo spegnimento
  pausa_salta_se_mancano_gradi: 1.5, // ...ma se in stanza mancano almeno 1,5° all'obiettivo riparte subito
  valvola_chiude_dopo_minuti: 1, // impianto senza ricircolo: l'ultima valvola chiude solo
                                 // quando la caldaia è spenta da almeno questi minuti
  minimo_acceso_minuti: 10,     // niente accendi-spegni
  termo_max_assoluto: 65,       // limiti termo automatici: mai sopra
  termo_min_assoluto: 28,       //                          mai sotto
  termo_differenza: 15,         // min = max - questa differenza
  isteresi: 0.3,                // °C sotto l'obiettivo prima di accendere
  spinta_clima_sotto: 1.5,      // il clima "spinta" parte solo se manca più di così
  clima_minimo_minuti: 30,      // clima principale: acceso almeno 30 min...
  clima_spento_minimo_minuti: 30, // ...e spento almeno 30 min (salvo freddo vero)
  clima_spegni_sopra: 1,        // lo spengo solo se la stanza resta 1° sopra l'obiettivo...
  clima_sopra_per_minuti: 30,   // ...per almeno 30 min; altrimenti resta acceso e va piano
  finestra_minuti: 2,           // finestra aperta da più di 2 min = zona ferma
  porta_minuti: 10,             // porta aperta da più di 10 min = zona ferma
  antigelo: 7,                  // zona spenta: avviso se scende sotto
  estate_da: 18,                // media esterna 24h sopra -> niente riscaldamento
  rientro_km: 10,               // ti avvicini a casa entro 10 km -> scalda (0 = mai)
  allarme_disattivo_vuol_dire_in_casa: true,
});
node.status({ fill: "green", shape: "dot", text: "configurazione caricata" });
return msg;
