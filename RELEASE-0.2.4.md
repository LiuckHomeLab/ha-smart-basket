# Smart Basket 0.2.4

## API interna per Habix Shortcuts (retrocompatibile)

- Nuovo modulo `phone_api.py`, registrato in
  `hass.data["smart_basket"]["phone_api"]` per le altre
  integrazioni Habix (widget telefono): nessun servizio HA né
  comando websocket nuovo, card invariata.
- `async_summary()`: lista/titolo dalle opzioni dell'integrazione
  (`entity`/`title`), conteggio articoli da prendere e ultimi 3
  aggiunti (storico "added", quantità/unità dalla description
  `×2 · kg`). Lista non configurata o non raggiungibile:
  `available=False` dichiarato, nessun default inventato.
- `async_suggestions(query)`: max 8, senza duplicati, da storico
  (frequenza/recenza), associazioni e articoli in lista, con
  categoria e sorgente.
- `async_add(name, quantity, unit, user_id)`: valida nome (max 80),
  quantità 1–99 e unità (`pz`, `kg`, `conf.`, `g`, `l`); già in
  lista = nessun duplicato (`already_present`), completato =
  riattivato, nuovo = aggiunto con description `×N · unità`;
  registra l'evento "added" nello storico esistente, condiviso con
  la card. Errori come `ValueError` con messaggi italiani.
- Versioni allineate a 0.2.4: manifest e costante `VERSION`
  (risorsa card `?v={VERSION}`; nessuna versione scritta nei JS).
