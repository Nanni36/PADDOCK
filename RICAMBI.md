# Ricerca ricambi

Cerchi un pezzo, il programma lo cerca su eBay e ti mostra i risultati
ordinati **dal più economico al più caro, spedizione compresa**.

Su eBay vendono anche i negozi di ricambi veri — **WRS** compresa, con il
suo negozio ufficiale `wrs_italy` — quindi una sola connessione copre
decine di venditori invece di uno.

---

## Avviare

```bash
cd ~/paddock
python3 ricambi.py
```

Il browser si apre da solo su `http://localhost:8010`.
Per chiudere: `Ctrl + C`.

---

## Le chiavi eBay (una volta sola)

1. Vai su **developer.ebay.com** e registrati — è gratis, ed è una
   registrazione normale: non devi chiedere il permesso a nessuno.
2. Vai su **Application Keysets** e crea un'applicazione.
3. Prendi le chiavi **Production** — non Sandbox, quelle hanno dati finti.
4. Lancia `python3 ricambi.py` una volta: ti crea il file
   `chiavi-ebay.txt`. Aprilo, incolla le due chiavi dopo il segno uguale,
   salva, rilancia.

### Il Cert ID è un segreto

Chi lo legge può usare il tuo account eBay a tuo nome. Per questo:

- **non va mai caricato su GitHub** — c'è un `.gitignore` che lo blocca
- **non sta nella pagina web** — resta dentro `ricambi.py`, sul tuo Mac

È il motivo per cui questa ricerca è un programma e non solo una pagina:
se la chiave stesse nel sito, chiunque lo aprisse potrebbe copiarla.

---

## Se eBay rifiuta la ricerca

Può succedere che la registrazione funzioni ma la ricerca risponda **403**.
Significa che per cercare in produzione servono i permessi dell'eBay
Partner Network — che è anche il loro programma di affiliazione, quello
che un domani pagherebbe una commissione su ogni acquisto partito da
Paddock.

La pagina te lo dice chiaramente invece di mostrare una schermata vuota.
Se succede, lo sappiamo in dieci minuti invece che dopo settimane.

---

## Come leggere i risultati

L'ordine è sul **totale che paghi davvero**: pezzo + spedizione. Un pezzo
da 80 € con 15 € di spedizione sta sotto a uno da 90 € spedito gratis.

Quando il venditore non pubblica il costo di spedizione compare
**"da verificare"**, e il confronto usa solo il prezzo del pezzo. Una
spedizione sconosciuta non è una spedizione gratis, e non la diamo per
tale — come per i posti liberi nel calendario.

---

## Cercare su altri eBay nazionali

Molti negozi tedeschi e spagnoli spediscono in Italia a prezzi migliori.
In cima a `ricambi.py` c'è:

```python
MERCATO = "EBAY_IT"
```

Cambiandolo in `EBAY_DE`, `EBAY_FR`, `EBAY_ES` o `EBAY_GB` si cerca su
quel mercato. Il negozio WRS, per esempio, è su eBay Germania.

---

## Aggiungere altri venditori

Ogni sito nuovo ha bisogno di una porta d'ingresso ufficiale: un'API o un
programma di affiliazione. Se ce l'ha, entra e funziona in automatico. Se
non ce l'ha resta fuori — meglio saperlo subito che costruire qualcosa che
si rompe fra due mesi.

Mandami il sito e lo verifico.
