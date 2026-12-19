# Smart Basket 0.1.0

Prima versione autonoma: shopping e carte fedeltà scorporati da Jarvis Cards
in integrazione generica dedicata.

- Card `custom:smart-basket-card` su qualsiasi entità `todo.*` (nessuna lista
  di default): tessere, catalogo italiano 486 articoli/13 categorie, ricerca,
  indice A–Z, swipe categorie, quantità/nota/icona/categoria da pressione lunga.
- Ricorrenti e previsione esaurimento dagli acquisti osservati, confidenza
  dichiarata, nessuna data con storico insufficiente.
- Codice a barre: scansione/import immagine dove il browser li supporta,
  manuale dichiarato altrove, associazioni lato HA, Open Food Facts opt-in.
- Carte fedeltà famiglia/personale con permessi lato server, vista cassa
  barcode+QR generati localmente, nessun mirror locale dei codici.
- Editor visivo con copia/incolla e annulla/ripeti.
- Migrazione una tantum e non distruttiva dallo Store Jarvis Cards
  (associazioni, storico, barcode, carte fedeltà); alias card/editor
  `jarvis-shopping-card` e comandi websocket legacy `jarvis_cards/*` verso lo
  Store Smart Basket per la transizione.
- Nessun default personale: Store vuoto, notifica "Inizia spesa" senza
  destinatari finché non configurata.
