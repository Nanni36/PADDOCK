#!/usr/bin/env python3
"""
PADDOCK — ricerca ricambi su eBay.

Perche' questo e' un programma e non una pagina web soltanto:

eBay da' due chiavi, e la seconda (Cert ID) e' un SEGRETO. Se finisse
dentro una pagina web, chiunque apra il sito potrebbe leggerla e usarla
a tuo nome. Quindi la chiave resta qui, su questo computer, dentro un
file che non va mai caricato su GitHub.

Questo programma fa tre cose:
  1. si fa dare un permesso temporaneo da eBay usando le tue chiavi
  2. accende un piccolo server sul tuo computer
  3. quando la pagina chiede una ricerca, la gira a eBay e restituisce
     i risultati gia' ordinati dal piu' economico

La pagina web parla solo con questo programma, mai direttamente con eBay.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.parse
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import requests
except ImportError:
    print("\n  Manca la libreria 'requests'. Installala con:\n")
    print("      pip3 install requests\n")
    sys.exit(1)


BASE = Path(__file__).parent
CARTELLA_SITO = BASE / "docs"
FILE_CHIAVI = BASE / "chiavi-ebay.txt"
PORTA = 8010

# Mercato italiano. Cambiando questo si cercano altri eBay nazionali:
# EBAY_DE (Germania), EBAY_FR, EBAY_ES, EBAY_GB. Molti negozi di ricambi
# spediscono in Italia anche dall'estero, spesso a prezzi migliori.
MERCATO = "EBAY_IT"

URL_TOKEN = "https://api.ebay.com/identity/v1/oauth2/token"
URL_RICERCA = "https://api.ebay.com/buy/browse/v1/item_summary/search"


# ══════════════════════════════════════════════════════════════════
#  CHIAVI
# ══════════════════════════════════════════════════════════════════

MODELLO_CHIAVI = """# Chiavi eBay — QUESTO FILE NON VA MAI CARICATO SU GITHUB
#
# La seconda chiave e' un segreto: chi la ottiene puo' usare il tuo
# account eBay sviluppatore. Tienila solo su questo computer.
#
# Dove prenderle:
#   1. developer.ebay.com -> registrati (gratis)
#   2. Application Keysets -> crea un'applicazione
#   3. usa le chiavi PRODUCTION (non Sandbox: quelle hanno dati finti)
#
# Incolla qui sotto, dopo il segno uguale, senza virgolette.

APP_ID=
CERT_ID=
"""


def leggi_chiavi() -> tuple[str, str] | None:
    """Legge le chiavi dal file locale. None se mancano o sono vuote."""
    if not FILE_CHIAVI.exists():
        FILE_CHIAVI.write_text(MODELLO_CHIAVI, encoding="utf-8")
        return None

    valori = {}
    for riga in FILE_CHIAVI.read_text(encoding="utf-8").splitlines():
        riga = riga.strip()
        if not riga or riga.startswith("#") or "=" not in riga:
            continue
        chiave, _, valore = riga.partition("=")
        valori[chiave.strip().upper()] = valore.strip()

    app_id = valori.get("APP_ID", "")
    cert_id = valori.get("CERT_ID", "")
    if not app_id or not cert_id:
        return None
    return app_id, cert_id


# ══════════════════════════════════════════════════════════════════
#  PERMESSO eBAY
# ══════════════════════════════════════════════════════════════════

class Permesso:
    """
    eBay non accetta le chiavi a ogni richiesta: prima si scambiano con
    un permesso temporaneo che dura due ore. Questa classe lo tiene da
    parte e lo rinnova da sola quando scade.
    """

    def __init__(self, app_id: str, cert_id: str):
        self._credenziali = base64.b64encode(
            f"{app_id}:{cert_id}".encode()
        ).decode()
        self._token = None
        self._scade = 0.0

    def ottieni(self) -> str:
        if self._token and time.time() < self._scade - 60:
            return self._token

        risposta = requests.post(
            URL_TOKEN,
            headers={
                "Authorization": f"Basic {self._credenziali}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "grant_type": "client_credentials",
                "scope": "https://api.ebay.com/oauth/api_scope",
            },
            timeout=20,
        )
        if risposta.status_code != 200:
            raise ErroreEbay(
                "eBay non ha accettato le chiavi "
                f"(codice {risposta.status_code}). "
                "Controlla di aver copiato le chiavi PRODUCTION e non "
                "quelle Sandbox, e che non ci siano spazi di troppo.",
                dettaglio=risposta.text[:400],
            )

        dati = risposta.json()
        self._token = dati["access_token"]
        self._scade = time.time() + int(dati.get("expires_in", 7200))
        return self._token


class ErroreEbay(Exception):
    def __init__(self, messaggio: str, dettaglio: str = ""):
        super().__init__(messaggio)
        self.messaggio = messaggio
        self.dettaglio = dettaglio


# ══════════════════════════════════════════════════════════════════
#  RICERCA
# ══════════════════════════════════════════════════════════════════

def _numero(valore) -> float | None:
    try:
        return float(valore)
    except (TypeError, ValueError):
        return None


def _spedizione(articolo: dict) -> tuple[float | None, str | None]:
    """
    Costo e tempi di consegna, quando eBay li pubblica.
    Se non li pubblica restituiamo None invece di inventare uno zero:
    una spedizione sconosciuta non e' una spedizione gratis.
    """
    opzioni = articolo.get("shippingOptions") or []
    if not opzioni:
        return None, None

    prima = opzioni[0]
    costo = _numero((prima.get("shippingCost") or {}).get("value"))

    consegna = None
    minimo = prima.get("minEstimatedDeliveryDate")
    massimo = prima.get("maxEstimatedDeliveryDate")
    if minimo or massimo:
        consegna = (minimo or massimo or "")[:10]
    return costo, consegna


def cerca(permesso: Permesso, testo: str, solo_nuovo: bool = False,
          limite: int = 50) -> dict:
    parametri = {
        "q": testo,
        "limit": str(min(limite, 200)),
        # chiediamo a eBay di ordinare per prezzo, ma riordiniamo noi sul
        # TOTALE (articolo + spedizione): e' quello che si paga davvero
        "sort": "price",
    }
    if solo_nuovo:
        parametri["filter"] = "conditions:{NEW}"

    risposta = requests.get(
        URL_RICERCA,
        headers={
            "Authorization": f"Bearer {permesso.ottieni()}",
            "X-EBAY-C-MARKETPLACE-ID": MERCATO,
            "Accept": "application/json",
        },
        params=parametri,
        timeout=25,
    )

    if risposta.status_code == 403:
        raise ErroreEbay(
            "eBay ha rifiutato la ricerca in produzione (403). Di solito "
            "significa che per cercare servono i permessi dell'eBay "
            "Partner Network. E' esattamente la cosa che volevamo "
            "scoprire: ora lo sappiamo.",
            dettaglio=risposta.text[:400],
        )
    if risposta.status_code != 200:
        raise ErroreEbay(
            f"eBay ha risposto con un errore (codice {risposta.status_code}).",
            dettaglio=risposta.text[:400],
        )

    grezzi = risposta.json().get("itemSummaries") or []
    risultati = []

    for a in grezzi:
        prezzo = _numero((a.get("price") or {}).get("value"))
        if prezzo is None:
            continue                      # senza prezzo non e' confrontabile

        costo_sped, consegna = _spedizione(a)
        venditore = (a.get("seller") or {}).get("username")

        risultati.append({
            "titolo": a.get("title", ""),
            "prezzo": prezzo,
            "valuta": (a.get("price") or {}).get("currency", "EUR"),
            "spedizione": costo_sped,
            "totale": prezzo + costo_sped if costo_sped is not None else prezzo,
            "spedizione_nota": costo_sped is None,
            "consegna": consegna,
            "condizione": a.get("condition"),
            "venditore": venditore,
            "immagine": (a.get("image") or {}).get("imageUrl"),
            "url": a.get("itemWebUrl"),
            "paese": (a.get("itemLocation") or {}).get("country"),
        })

    # dal piu' economico al piu' caro, sul totale pagato
    risultati.sort(key=lambda r: r["totale"])
    return {"totale": len(risultati), "risultati": risultati}


# ══════════════════════════════════════════════════════════════════
#  SERVER LOCALE
# ══════════════════════════════════════════════════════════════════

class Gestore(SimpleHTTPRequestHandler):
    permesso: Permesso | None = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(CARTELLA_SITO), **kwargs)

    def log_message(self, formato, *argomenti):
        pass                              # niente rumore nel terminale

    def _json(self, dati: dict, codice: int = 200):
        corpo = json.dumps(dati, ensure_ascii=False).encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        pezzi = urllib.parse.urlsplit(self.path)

        if pezzi.path == "/api/cerca":
            campi = urllib.parse.parse_qs(pezzi.query)
            testo = (campi.get("q") or [""])[0].strip()

            if not testo:
                self._json({"errore": "Scrivi cosa stai cercando."}, 400)
                return
            if self.permesso is None:
                self._json({
                    "errore": "Chiavi eBay non ancora inserite.",
                    "dettaglio": f"Aprile e compilale in {FILE_CHIAVI.name}, "
                                 "poi rilancia il programma.",
                }, 503)
                return

            solo_nuovo = (campi.get("nuovo") or ["0"])[0] == "1"
            try:
                self._json(cerca(self.permesso, testo, solo_nuovo))
            except ErroreEbay as e:
                self._json({"errore": e.messaggio, "dettaglio": e.dettaglio}, 502)
            except requests.RequestException as e:
                self._json({
                    "errore": "Non riesco a raggiungere eBay.",
                    "dettaglio": str(e)[:300],
                }, 504)
            return

        if pezzi.path == "/":
            self.path = "/ricambi.html"
        return super().do_GET()


def main() -> int:
    print()
    print("  ╔══════════════════════════════════════════╗")
    print("  ║   PADDOCK — ricerca ricambi              ║")
    print("  ╚══════════════════════════════════════════╝")
    print()

    chiavi = leggi_chiavi()
    if chiavi is None:
        print(f"  Chiavi eBay non ancora inserite.")
        print(f"  Ho preparato il file:  {FILE_CHIAVI}")
        print()
        print("  Aprilo, incolla le due chiavi dopo il segno uguale,")
        print("  salva, e rilancia questo programma.")
        print()
        print("  (Il sito si apre lo stesso, ma la ricerca dira' che")
        print("   mancano le chiavi.)")
        print()
    else:
        app_id, cert_id = chiavi
        Gestore.permesso = Permesso(app_id, cert_id)
        print("  Chiavi trovate. Provo a farmi riconoscere da eBay...")
        try:
            Gestore.permesso.ottieni()
            print("  eBay mi ha riconosciuto. La ricerca e' pronta.")
        except ErroreEbay as e:
            print(f"  PROBLEMA: {e.messaggio}")
            if e.dettaglio:
                print(f"           {e.dettaglio[:200]}")
            print()
            print("  Il sito si apre lo stesso: la pagina ti ridira'")
            print("  l'errore quando provi a cercare.")
        except requests.RequestException as e:
            print(f"  Non riesco a raggiungere eBay: {e}")
        print()

    # spegne un server rimasto acceso da un lancio precedente
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORTA), Gestore)
    except OSError:
        print(f"  La porta {PORTA} e' gia' occupata: probabilmente il")
        print("  programma e' gia' aperto in un'altra finestra.")
        print(f"  Vai direttamente su http://localhost:{PORTA}")
        print()
        return 1

    indirizzo = f"http://localhost:{PORTA}"
    print(f"  Sito su {indirizzo}")
    print("  Per chiudere: Ctrl + C, poi chiudi questa finestra.")
    print()

    try:
        webbrowser.open(indirizzo)
    except Exception:
        pass

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Chiuso.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
