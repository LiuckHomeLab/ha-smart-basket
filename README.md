<p align="center">
  <img src="custom_components/smart_basket/brand/logo.png" alt="Smart Basket" width="520">
</p>

# Smart Basket

Lista della spesa intelligente per Home Assistant, su qualsiasi entità
`todo.*`: card a tessere colorate con catalogo italiano, sessione «spesa in
corso» condivisa tra telefoni, suggerimenti ricorrenti con previsione di
esaurimento dichiarata, codice a barre e carte fedeltà con permessi
famiglia/personale applicati lato server.

![Card Smart Basket con spesa in corso](docs/smart-basket-card.png)

*Screenshot con dati di esempio.*

## Funzioni

- **Card `custom:smart-basket-card`**: tessere con icona per articolo;
  tocco = comprato/rimetti in lista, pressione lunga = quantità, nota,
  categoria/icona associabili ed elimina con conferma in due tocchi.
- **Spesa in corso**: «Inizia spesa» avvia una sessione condivisa sulla lista
  (con notifica Home Assistant configurabile, nessun destinatario di
  default). Gli articoli toccati vanno **Nel carrello** senza sparire;
  sezioni Da prendere / Nel carrello / Già presi con avanzamento. **Fine
  spesa** completa solo gli articoli nel carrello e li registra nello
  storico; gli altri restano in lista.
- **Catalogo italiano**: 486 articoli in 13 categorie, ricerca, indice A–Z,
  swipe orizzontale per cambiare categoria, prodotti personalizzati con icona
  prevista e associazioni persistenti lato Home Assistant (valgono su tutti i
  telefoni). Nomi e categorie derivano dal catalogo italiano dell'app Bring;
  icone nostre, nessun artwork Bring.
- **Ricorrenti e previsione**: solo dagli acquisti osservati dalla card, con
  timestamp del server. Con meno di 3 acquisti nessuna data inventata: la
  confidenza è dichiarata in card.
- **Codice a barre**: scansione con camera solo dove il browser/WebView
  espone davvero `BarcodeDetector` e camera in HTTPS; import di
  foto/screenshot dove supportato; altrove inserimento manuale dichiarato.
  Le associazioni codice→prodotto sono salvate lato Home Assistant. La
  ricerca online su Open Food Facts è solo opt-in (`barcode_lookup: true`,
  invia solo il codice).
- **Carte fedeltà**: sezione dedicata con griglia colorata, icone
  preselezionabili, scansione/import/manuale e vista cassa con barcode
  (Code 128, EAN-13/EAN-8/UPC-A) e QR generati localmente. Visibilità
  **famiglia** (utenti autenticati) o **personale** (solo proprietario,
  controllo lato server: nemmeno un amministratore le legge da questi
  comandi). Nessuna carta di default e nessun mirror `localStorage` dei
  codici.
- **Editor visivo** con copia/incolla JSON e annulla/ripeti.

## Installazione

**Marketplace / HACS** (repository personalizzato):

1. Aggiungi `LiuckHomeLab/ha-smart-basket` come repository personalizzato,
   categoria **Integrazione**, e installa **Smart Basket**.
2. Riavvia Home Assistant.
3. **Impostazioni → Dispositivi e servizi → Aggiungi integrazione →
   Smart Basket**.

**Manuale**: copia `custom_components/smart_basket` in
`config/custom_components/`, riavvia e aggiungi l'integrazione come sopra.

## Configurazione card

```yaml
type: custom:smart-basket-card
entity: todo.lista_spesa   # obbligatoria: nessuna lista di default
title: Spesa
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

## Privacy e permessi

- Dati nello Store di Home Assistant dell'integrazione, websocket
  autenticato e validato lato server. Nessun default personale: Store vuoto,
  nessuna lista, nessun destinatario notifica, nessuna carta.
- Carte personali: solo proprietario. Carte famiglia: lettura/modifica per
  gli utenti autenticati, eliminazione per creatore o amministratore,
  privatizzazione solo per creatore/amministratore.
- Ricerca barcode online disattivata di default.

## Migrazione da Habix Cards

La lista della spesa non fa più parte di Habix Cards. Al primo setup, se
esiste lo Store legacy `jarvis_cards.shopping_associations`, associazioni,
storico, barcode e carte fedeltà vengono importati una tantum nello Store
Smart Basket senza modificare né cancellare lo Store legacy (rollback
possibile); un marcatore impedisce reimportazioni. La card registra anche
l'alias legacy `custom:jarvis-shopping-card`, così una plancia esistente
continua a funzionare: il percorso consigliato è installare Smart Basket,
passare la plancia a `custom:smart-basket-card`, ricaricare la pagina e poi
aggiornare Habix Cards.

## API interna Habix

Per il widget Habix Shortcuts l'integrazione espone in processo `hass.data["smart_basket"]["phone_api"]` (`async_summary`, `async_suggestions`, `async_add`): usa lista/titolo dalle opzioni dell'integrazione (`entity`/`title`), lo stesso storico della card e nessun servizio o comando websocket nuovo. Senza lista configurata dichiara `available=False` invece di usare un default.

## Limiti

- La scansione con camera dipende da browser/WebView e HTTPS: dove
  `BarcodeDetector` o la camera non sono disponibili, la card lo dichiara e
  resta l'inserimento manuale o l'import di un'immagine dove supportato.
- La previsione di esaurimento usa solo gli acquisti segnati comprati in
  questa card: quelli segnati altrove non hanno data e non vengono
  retrodatati.
