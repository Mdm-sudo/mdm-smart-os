# MDM Smart OS – lista dei lavori

## Fatto
- Sistema senza tracce di Home Assistant: avvio, nome di rete, console, interfaccia, icone, testi, link di aiuto (→ assistenza.mdmsmart.com)
- Cloud Nabu Casa e avvisi esterni disattivati di serie
- Canale aggiornamenti MDM (GitHub Pages) e immagini con marchio MDM
- Logo MDM (casa arcobaleno)
- Schermata cliente bloccata (niente menu, niente impostazioni), tecnico con menu e matita
- Tecnico registrato solo dalla tastiera del NUC, avviso se qualcuno entra con le credenziali del tecnico
- "Le mie automazioni" del cliente (Scheduler)
- Sfondi animati: meteo, notte, Natale, compleanni
- Aggiornamenti prudenti: canale MDM ogni notte + aggiornamenti di sistema solo dopo 10 giorni di prova, con backup
- Riscaldamento Node-RED MDM (v1.16): zone, caldaia monotubo, limiti termo imparati, si aggiorna da solo
- Pagine Riscaldamento ed Energia (kWh, costi giorno/mese)
- AI tecnico locale (Ollama): automazioni guidate create spente, flussi Node-RED controllati
- Clima Samsung in locale (LocalThings, copia nostra), niente SmartThings
- Avviso porte/finestre aperte da più di 30 minuti
- Controllo automatico del sistema ogni mattina con riepilogo al tecnico
- Accesso al Supervisor dal canale ufficiale (pronto per il 2027.6)
- **Motore congelato (strada A)**: versioni decise da MDM in versioni-bloccate.json, nessuna scheda di aggiornamento, app ferme

## Da fare
4. **Pagina "Rete Wi-Fi"** (tecnico): IP di MDM Smart e dei dispositivi, mappa di aggancio agli access point (Shelly, Tasmota, ESPHome), indipendente dal router
5. **Dispositivi Wi-Fi in locale**: Shelly, Tasmota, ESPHome, Matter, WLED trovati da soli; Tuya in locale con chiave presa una volta dal cloud (pulsante)
6. **Più coordinatori Zigbee**: una rete Zigbee2MQTT per coordinatore, con nome e mappa propri
7. **Allarme Ajax in locale**
   - Stato in tempo reale tramite protocollo SIA (l'hub manda gli eventi a MDM Smart come a una centrale di vigilanza): inserito, disinserito, allarmi, porte, batterie
   - Inserimento/disinserimento a filo: MultiTransmitter (o modulo relè Ajax) + relè comandato da MDM Smart
   - Pagina "Allarme Ajax" nel menu tecnico per la configurazione
8. **Alexa e Google** gratis e in locale tramite Matter (QR code dalla pagina "Assistenti vocali"); allarme e cancello esclusi di serie
9. **Avvisi AI solo per il tecnico**: i controlli fissi ci sono già (ogni mattina); manca la piccola AI che scrive il messaggio
10. **Collegamento tra più case dello stesso cliente**
    - Spento di serie: si attiva o si disattiva con un interruttore, casa per casa, dal menu tecnico
    - Si sceglie cosa condividere (solo stato, oppure anche comandi e automazioni tra le case)
    - Se si spegne o salta il collegamento, ogni casa continua a funzionare da sola
11. Icone delle integrazioni copiate su server MDM (non più scaricate dal server di Home Assistant)

## In lavorazione (avvio automatico MDM)
- Configurazione copiata al primo avvio: tema scuro MDM, schermo intero per il cliente (niente menu laterale), "Le mie automazioni" (Scheduler)
- App installate da sole: Mosquitto, Node-RED, Zigbee2MQTT (coordinatore trovato da solo), Matter Hub per Alexa e Google, Cloudflared (in attesa del token)
- Secondo coordinatore Zigbee: servizio "MDM Smart: Aggiungi coordinatore Zigbee" (seconda rete Zigbee2MQTT)
- Nuova chiavetta ISO con le ultime modifiche di sistema (console tecnico, nomi app)

## Strada B (futuro)
Sistema senza motore Home Assistant: Linux + Mosquitto + Zigbee2MQTT (anche doppio) + Node-RED + pannello/app MDM. Da fare a fasi su un NUC di prova.
