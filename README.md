<p align="center">
  <img src="custom_components/smart_basket/brand/logo.png" alt="Smart Basket" width="520">
</p>

# Smart Basket

Lista della spesa intelligente per Home Assistant: card a tessere su qualsiasi
entità `todo.*`, catalogo italiano per categorie, suggerimenti ricorrenti con
previsione di esaurimento dichiarata, codice a barre e carte fedeltà con
permessi famiglia/personale applicati lato server.

![Card Smart Basket](docs/smart-basket-card.png)

## Funzioni

- **Card `custom:smart-basket-card`**: tessere colorate con icona per articolo,
  tocco = comprato/rimetti in lista, pressione lunga = quantità, nota,
  categoria/icona associabili ed elimina con conferma in due tocchi. Il
  selettore icona prodotto mostra massimo 6 consigliate pertinenti e gruppi
  per categoria in una griglia fissa da 18 icone per pagina, senza
  inserimento testuale di emoji.
- **Catalogo**: 486 articoli italiani in 13 categorie, ricerca, indice A–Z,
  swipe orizzontale per cambiare categoria, prodotti personalizzati con icona
  prevista e associazioni persistenti lato HA (valgono su tutti i telefoni).
  Nomi/categorie derivano dal catalogo italiano dell'app Bring; icone nostre,
  nessun artwork Bring.
- **Ricorrenti e previsione**: solo dagli acquisti osservati dalla card
  (timestamp del server). Con meno di 3 acquisti nessuna data inventata:
  confidenza dichiarata in card.
- **Codice a barre**: scansione camera solo dove il browser/WebView espone
  davvero `BarcodeDetector` + camera in HTTPS; import foto/screenshot dove
  supportato; altrove inserimento manuale dichiarato. Associazioni
  codice→prodotto lato HA. Ricerca online Open Food Facts solo opt-in
  (`barcode_lookup: true`, invia solo il codice).
- **Carte fedeltà**: sezione dedicata, griglia colorata, icone
  preselezionabili, scansione/import/manuale, vista cassa con barcode
  (Code 128, EAN-13/EAN-8/UPC-A) e QR generati localmente. Visibilità
  **famiglia** (utenti autenticati) o **personale** (solo proprietario,
  controllo lato server: nemmeno un amministratore le legge da questi
  comandi). Nessun mirror `localStorage` dei codici, nessuna carta di default.
- **Editor visivo** con copia/incolla JSON e annulla/ripeti.
- **Spesa in corso**: "Inizia spesa" avvia una sessione condivisa sulla
  lista (e invia la notifica HA configurabile, nessun destinatario di
  default). Gli articoli toccati vanno **Nel carrello** senza sparire;
  sezioni Da prendere / Nel carrello / Già presi con avanzamento. **Fine
  spesa** completa solo gli articoli nel carrello e li registra nello
  storico; gli altri restano in lista.

## Installazione

Tramite HACS/Marketplace come repository personalizzato
`LiuckHomeLab/ha-smart-basket` (categoria integrazione), poi
**Impostazioni → Dispositivi e servizi → Aggiungi integrazione → Smart Basket**.

## Configurazione card

```yaml
type: custom:smart-basket-card
entity: todo.lista_spesa   # obbligatoria: nessuna lista di default
# title: Spesa
# show_completed: true
# show_recurring: true
# recurring_limit: 8
# show_forecast: true
# show_barcode: true
# show_loyalty: true
# barcode_lookup: false    # opt-in Open Food Facts
# notify_service: notify.mobile_app_telefono   # nessun default
# notify_services: [notify.mobile_app_a, notify.mobile_app_b]
# notify_url: /lista-spesa/spesa
```

## Migrazione da Jarvis Cards

Smart Basket nasce scorporando shopping e carte fedeltà da Jarvis Cards.

- Al primo setup, se esiste lo Store legacy
  `jarvis_cards.shopping_associations`, associazioni, storico, barcode e
  carte fedeltà vengono importati una tantum nello Store
  `smart_basket.data`. Lo Store legacy **non viene modificato né cancellato**
  (rollback possibile); in caso di conflitto vince il dato Smart Basket e lo
  storico viene unito per timestamp. Un marcatore impedisce reimportazioni:
  le cancellazioni in Smart Basket non riemergono.
- La card registra anche l'alias legacy `custom:jarvis-shopping-card` e
  l'editor `jarvis-shopping-card-editor`, e i comandi websocket legacy
  `jarvis_cards/*` puntano allo Store Smart Basket: una dashboard esistente
  continua a funzionare e a scrivere nei dati nuovi.
- Limite di coesistenza: se Jarvis Cards (con la sua copia shopping) è già
  caricata nella pagina, il tag `jarvis-shopping-card` resta il suo finché la
  pagina non viene ricaricata dopo averla aggiornata/rimossa; allo stesso modo
  un reload di Jarvis Cards può ri-registrare i suoi handler websocket legacy.
  Percorso consigliato: installa Smart Basket, passa la dashboard a
  `custom:smart-basket-card`, ricarica la pagina, poi aggiorna Jarvis Cards
  alla versione senza shopping.
- Mirror `localStorage` associazioni/storico scritti sia con chiavi
  `smart-basket-*` sia legacy `jarvis-shopping-*` per rollback; le chiavi
  legacy vengono anche lette. I codici fedeltà non hanno mirror locale.

## Privacy e permessi

- Dati nello Store HA dell'integrazione, websocket autenticato e validato
  lato server. Nessun default personale: Store vuoto, nessuna lista, nessun
  destinatario notifica, nessuna carta.
- Carte personali: solo proprietario. Carte famiglia: lettura/modifica utenti
  autenticati, eliminazione creatore o admin, privatizzazione solo
  creatore/admin.
- Ricerca barcode online disattivata di default.

## Sviluppo

```bash
python3 -m unittest discover -s tests
node --test "tests/js/*.test.mjs"
```
