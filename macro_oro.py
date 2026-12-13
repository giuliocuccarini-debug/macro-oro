# -*- coding: utf-8 -*-
"""
MACRO ORO - pagina che mostra i fattori macro che muovono l'oro.
Scarica dati gratuiti (FRED, Yahoo Finance, calendario ForexFactory),
crea macro_oro.html nella stessa cartella e la aggiorna ogni 15 minuti.

Uso:  python macro_oro.py          -> aggiorna una volta e apre la pagina
      python macro_oro.py --loop   -> aggiorna ogni 15 minuti (lasciare aperto)
      python macro_oro.py --demo   -> dati finti, solo per provare la grafica
"""
import csv, io, json, os, sys, time, math, html, random, webbrowser
import urllib.request
from datetime import datetime, timedelta, timezone, date

CARTELLA = os.path.dirname(os.path.abspath(__file__))
PAGINA = os.path.join(CARTELLA, "macro_oro.html")
CACHE_CAL = os.path.join(CARTELLA, "calendario_cache.json")
LOG = os.path.join(CARTELLA, "macro_oro.log")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
OGNI_MIN = 15


def adesso():
    """Ora italiana, anche se il computer (o GitHub) è in UTC."""
    return ora_italia(datetime.now(timezone.utc))


def log(msg):
    riga = adesso().strftime("%d/%m %H:%M:%S ") + msg
    print(riga)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(riga + "\n")
    except Exception:
        pass


def scarica(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


# ---------------------------------------------------------------- ora Italia
def ultima_domenica(anno, mese):
    d = date(anno, mese + 1, 1) - timedelta(days=1) if mese < 12 else date(anno, 12, 31)
    while d.weekday() != 6:
        d -= timedelta(days=1)
    return d


def ora_italia(dt_utc):
    """Converte un datetime UTC in ora italiana (CET/CEST) senza librerie extra."""
    a = dt_utc.year
    inizio = datetime(a, 3, ultima_domenica(a, 3).day, 1, 0, tzinfo=timezone.utc)
    fine = datetime(a, 10, ultima_domenica(a, 10).day, 1, 0, tzinfo=timezone.utc)
    off = 2 if inizio <= dt_utc < fine else 1
    return (dt_utc + timedelta(hours=off)).replace(tzinfo=None)


# ---------------------------------------------------------------- serie dati
def fred(serie, giorni=200):
    """Serie giornaliera FRED (CSV pubblico, niente chiave). Ritorna [(data, valore)]."""
    da = (date.today() - timedelta(days=giorni)).isoformat()
    txt = scarica(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={serie}&cosd={da}", timeout=15)
    out = []
    for r in csv.reader(io.StringIO(txt)):
        if len(r) < 2 or not r[0][:1].isdigit():
            continue
        try:
            out.append((r[0], float(r[1])))
        except ValueError:
            pass
    if not out:
        raise ValueError("serie vuota")
    return out


def _tesoro_anno(tipo, anno):
    url = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
           f"{anno}/all?type={tipo}&field_tdr_date_value={anno}&page&_format=csv")
    out = {}
    for r in csv.DictReader(io.StringIO(scarica(url))):
        col = next((k for k in r if k.strip().lower() == "10 yr"), None)
        try:
            m, d, y = r["Date"].split("/")
            out[f"{y}-{m}-{d}"] = float(r[col])
        except Exception:
            pass
    return out


def tesoro(cosa):
    """Riserva per FRED: dati ufficiali del Tesoro USA. cosa = 'reale' oppure 'be' (nominale - reale)."""
    anni = sorted({date.today().year, (date.today() - timedelta(days=200)).year})
    reale, nom = {}, {}
    for a in anni:
        reale.update(_tesoro_anno("daily_treasury_real_yield_curve", a))
        if cosa == "be":
            nom.update(_tesoro_anno("daily_treasury_yield_curve", a))
    if cosa == "reale":
        out = sorted(reale.items())
    else:
        out = sorted((d, round(nom[d] - reale[d], 2)) for d in reale if d in nom)
    if not out:
        raise ValueError("serie vuota")
    return out


def yahoo(simbolo):
    """Chiusure giornaliere 6 mesi + ultimo prezzo da Yahoo Finance."""
    for host in ("query1", "query2"):
        try:
            txt = scarica(f"https://{host}.finance.yahoo.com/v8/finance/chart/"
                          f"{urllib.request.quote(simbolo)}?range=6mo&interval=1d")
            res = json.loads(txt)["chart"]["result"][0]
            ts = res["timestamp"]
            cl = res["indicators"]["quote"][0]["close"]
            out = []
            for t, c in zip(ts, cl):
                if c is None:
                    continue
                out.append((datetime.fromtimestamp(t, timezone.utc).date().isoformat(), float(c)))
            ultimo = res.get("meta", {}).get("regularMarketPrice")
            if ultimo and out:
                oggi = date.today().isoformat()
                if out[-1][0] == oggi:
                    out[-1] = (oggi, float(ultimo))
            if out:
                return out
        except Exception as e:
            err = e
    raise err


# Ogni fattore: fonte principale + riserva, unità, come leggerlo
FATTORI = [
    dict(id="reale", nome="Rendimento reale 10 anni (TIPS)", corto="Reale 10Y",
         fonti=[("fred", "DFII10"), ("tesoro", "reale")], unita="%", dec=2, soglia=0.05, segno=-1,
         su="I rendimenti reali salgono: tenere oro (che non paga interessi) costa di più. Pressione ribassista.",
         giu="I rendimenti reali scendono: l'oro diventa più conveniente da tenere. Spinta rialzista.",
         piatto="Rendimenti reali fermi: nessuna spinta da qui.",
         nota="Il fattore storicamente più legato all'oro. Dal 2022 il legame è più debole perché le banche centrali comprano oro comunque."),
    dict(id="nominale", nome="Rendimento Treasury USA 10 anni", corto="US10Y",
         fonti=[("yahoo", "^TNX"), ("fred", "DGS10")], unita="%", dec=2, soglia=0.07, segno=-1,
         su="Il rendimento nominale sale: di solito pesa sull'oro, soprattutto se sale anche il reale.",
         giu="Il rendimento nominale scende: di solito aiuta l'oro.",
         piatto="Rendimento nominale stabile.",
         nota="Nominale = reale + inflazione attesa. Conta di più capire quale delle due parti si muove."),
    dict(id="breakeven", nome="Inflazione attesa 10 anni (breakeven)", corto="Breakeven 10Y",
         fonti=[("fred", "T10YIE"), ("tesoro", "be")], unita="%", dec=2, soglia=0.04, segno=+1,
         su="Il mercato si aspetta più inflazione: l'oro è visto come difesa. Leggero sostegno.",
         giu="Il mercato si aspetta meno inflazione: un motivo in meno per comprare oro.",
         piatto="Inflazione attesa stabile.",
         nota="Se sale il breakeven ma il nominale resta fermo, il reale scende: buono per l'oro."),
    dict(id="dxy", nome="Dollaro USA (DXY)", corto="DXY",
         fonti=[("yahoo", "DX-Y.NYB"), ("fred", "DTWEXBGS")], unita="", dec=2, soglia=0.5, segno=-1, pct=True,
         su="Il dollaro si rafforza: l'oro costa di più per chi compra in altre valute. Pressione ribassista.",
         giu="Il dollaro si indebolisce: di solito l'oro sale.",
         piatto="Dollaro stabile.",
         nota="Relazione inversa forte nel breve periodo, soprattutto nei giorni di dati USA."),
    dict(id="wti", nome="Petrolio WTI", corto="WTI",
         fonti=[("yahoo", "CL=F"), ("fred", "DCOILWTICO")], unita="$", dec=2, soglia=3.0, segno=+1, pct=True,
         su="Il petrolio sale: più inflazione attesa e spesso più tensione geopolitica. Leggero sostegno all'oro.",
         giu="Il petrolio scende: inflazione attesa più bassa. Leggero freno all'oro.",
         piatto="Petrolio stabile.",
         nota="Effetto indiretto, passa dall'inflazione attesa. Pesa meno di dollaro e rendimenti."),
    dict(id="brent", nome="Petrolio Brent", corto="Brent",
         fonti=[("yahoo", "BZ=F"), ("fred", "DCOILBRENTEU")], unita="$", dec=2, soglia=3.0, segno=0, pct=True,
         su="Brent in salita.", giu="Brent in discesa.", piatto="Brent stabile.",
         nota="Il riferimento europeo. Si muove quasi sempre insieme al WTI."),
]
ORO = dict(id="oro", nome="Oro (future GC)", corto="Oro", fonti=[("yahoo", "GC=F")], unita="$", dec=1, pct=True)


def carica_serie(f, demo=False):
    if demo:
        base = {"reale": 1.9, "nominale": 4.2, "breakeven": 2.3, "dxy": 99.5, "wti": 62, "brent": 66, "oro": 4250}[f["id"]]
        v, out = base, []
        for i in range(130):
            v += random.gauss(0, base * 0.008)
            out.append(((date.today() - timedelta(days=130 - i)).isoformat(), v))
        return out, "demo"
    errori = []
    for tipo, cod in f["fonti"]:
        try:
            if tipo == "fred":
                return fred(cod), "FRED " + cod
            if tipo == "tesoro":
                return tesoro(cod), "Tesoro USA (home.treasury.gov)"
            return yahoo(cod), "Yahoo " + cod
        except Exception as e:
            errori.append(f"{tipo} {cod}: {e}")
    raise RuntimeError("; ".join(errori))


def variazione(s, n, pct):
    if len(s) <= n:
        return None
    a, b = s[-1 - n][1], s[-1][1]
    return (b / a - 1) * 100 if pct else b - a


# ---------------------------------------------------------------- calendario
TRADUZIONI = [
    ("Non-Farm Employment Change", "NFP: nuovi posti di lavoro USA", "Il dato più forte del mese per l'oro: sopra le attese = dollaro su, oro giù (e viceversa)."),
    ("Unemployment Rate", "Tasso di disoccupazione USA", "Disoccupazione in salita = Fed più morbida = di solito oro su."),
    ("Average Hourly Earnings", "Salari orari USA", "Salari alti = inflazione = Fed più dura."),
    ("Core CPI", "Inflazione CPI core (senza cibo ed energia)", "Sopra le attese = rendimenti su = oro giù nel breve."),
    ("CPI", "Inflazione CPI", "Sopra le attese = rendimenti su = oro giù nel breve."),
    ("Core PCE", "Inflazione PCE core (quella che guarda la Fed)", "Sopra le attese = Fed più dura = oro giù."),
    ("PCE", "Inflazione PCE", "Sopra le attese = Fed più dura = oro giù."),
    ("Core PPI", "Prezzi alla produzione core", "Anticipa il CPI."),
    ("PPI", "Prezzi alla produzione", "Anticipa il CPI."),
    ("Federal Funds Rate", "DECISIONE TASSI FED", "Il momento più volatile: guarda anche il comunicato e la conferenza 30 minuti dopo."),
    ("FOMC Statement", "Comunicato Fed", "Esce con la decisione sui tassi."),
    ("FOMC Press Conference", "Conferenza stampa Fed", "Movimenti forti in entrambe le direzioni."),
    ("FOMC Meeting Minutes", "Verbali riunione Fed", "Possono cambiare le attese sui tagli."),
    ("FOMC Economic Projections", "Previsioni Fed (dot plot)", "Quanti tagli si aspetta la Fed."),
    ("Fed Chair", "Discorso del presidente Fed", "Parole sui tassi muovono dollaro e oro."),
    ("Powell", "Discorso di Powell", "Parole sui tassi muovono dollaro e oro."),
    ("Unemployment Claims", "Richieste sussidi disoccupazione", "Ogni giovedì. Muove poco, salvo sorprese grandi."),
    ("JOLTS", "Posti di lavoro aperti (JOLTS)", "Mercato del lavoro."),
    ("ADP Non-Farm", "Occupazione privata ADP", "Anticipo (imperfetto) dell'NFP."),
    ("Advance GDP", "PIL USA (prima stima)", "Crescita forte = dollaro su."),
    ("GDP", "PIL USA", "Crescita forte = dollaro su."),
    ("Core Retail Sales", "Vendite al dettaglio core", "Consumi forti = dollaro su."),
    ("Retail Sales", "Vendite al dettaglio", "Consumi forti = dollaro su."),
    ("ISM Manufacturing PMI", "ISM manifattura", "Sopra 50 = economia in espansione."),
    ("ISM Services PMI", "ISM servizi", "Sopra 50 = economia in espansione."),
    ("Prelim UoM Inflation Expectations", "Inflazione attesa consumatori (Michigan)", ""),
    ("Prelim UoM Consumer Sentiment", "Fiducia consumatori (Michigan)", ""),
]


def traduci(titolo):
    for k, it, perche in TRADUZIONI:
        if k.lower() in titolo.lower():
            return it, perche
    return titolo, ""


def calendario(demo=False):
    """Eventi USA della settimana (impatto alto e medio). Cache 1 ora: ForexFactory limita i download."""
    if demo:
        lun = adesso().date() - timedelta(days=adesso().weekday())
        ev = [("CPI m/m", 1, "14:30", "High"), ("Core CPI m/m", 1, "14:30", "High"), ("Unemployment Claims", 3, "14:30", "Medium"),
              ("Federal Funds Rate", 2, "20:00", "High"), ("FOMC Press Conference", 2, "20:30", "High"), ("Retail Sales m/m", 3, "14:30", "High")]
        out = []
        for t, g, h, imp in ev:
            it, p = traduci(t)
            out.append(dict(quando=f"{(lun + timedelta(days=g)).isoformat()} {h}", titolo=it, originale=t, impatto=imp,
                            previsione="0.3%", precedente="0.2%", perche=p))
        return out, "demo"
    dati = None
    try:
        if os.path.exists(CACHE_CAL) and time.time() - os.path.getmtime(CACHE_CAL) < 3600:
            with open(CACHE_CAL, encoding="utf-8") as f:
                dati = json.load(f)
    except Exception:
        dati = None
    if dati is None:
        try:
            dati = json.loads(scarica("https://nfs.faireconomy.media/ff_calendar_thisweek.json"))
            with open(CACHE_CAL, "w", encoding="utf-8") as f:
                json.dump(dati, f)
        except Exception as e:
            if os.path.exists(CACHE_CAL):
                with open(CACHE_CAL, encoding="utf-8") as f:
                    dati = json.load(f)
                log(f"calendario: uso copia vecchia ({e})")
            else:
                raise
    out = []
    for e in dati:
        if e.get("country") != "USD" or e.get("impact") not in ("High", "Medium"):
            continue
        try:
            dt = datetime.fromisoformat(e["date"]).astimezone(timezone.utc)
            quando = ora_italia(dt).strftime("%Y-%m-%d %H:%M")
        except Exception:
            quando = str(e.get("date", ""))[:16].replace("T", " ")
        it, perche = traduci(e.get("title", ""))
        out.append(dict(quando=quando, titolo=it, originale=e.get("title", ""), impatto=e["impact"],
                        previsione=e.get("forecast", ""), precedente=e.get("previous", ""), perche=perche))
    out.sort(key=lambda x: x["quando"])
    return out, "ForexFactory"


# ---------------------------------------------------------------- pagina
def esc(x):
    return html.escape(str(x), quote=True)


def num(v, dec, segno=False):
    if v is None:
        return "–"
    s = f"{v:+,.{dec}f}" if segno else f"{v:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def sparkline(s, w=320, h=70):
    pts = [v for _, v in s[-65:]]
    if len(pts) < 2:
        return ""
    lo, hi = min(pts), max(pts)
    rng = (hi - lo) or 1
    xy = [(i * w / (len(pts) - 1), h - 6 - (v - lo) / rng * (h - 12)) for i, v in enumerate(pts)]
    d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in xy)
    area = d + f" L{w},{h} L0,{h} Z"
    x, y = xy[-1]
    return (f'<svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" class="spark" aria-hidden="true">'
            f'<path d="{area}" class="area"/><path d="{d}" class="line" vector-effect="non-scaling-stroke"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" class="dot"/></svg>')


def lettura(f, s):
    """Ritorna (testo, effetto sull'oro: +1 rialzista, -1 ribassista, 0 neutro)."""
    pct = f.get("pct", False)
    v5 = variazione(s, 5, pct)
    if v5 is None:
        return "Dati insufficienti.", 0
    if v5 > f["soglia"]:
        return f["su"], f["segno"]
    if v5 < -f["soglia"]:
        return f["giu"], -f["segno"]
    return f["piatto"], 0


def card(f, s, fonte, effetto, testo):
    pct = f.get("pct", False)
    u = f["unita"]
    ultimo = s[-1][1]
    valore = (u + " " if u == "$" else "") + num(ultimo, f["dec"]) + (u if u == "%" else "")
    var = []
    for n, et in ((1, "1 giorno"), (5, "1 settimana"), (21, "1 mese")):
        v = variazione(s, n, pct)
        # verde = buono per l'oro, rosso = cattivo per l'oro
        k = (v or 0) * (f["segno"] or 1)
        cls = "" if not k else ("su" if k > 0 else "giu")
        txt = "–" if v is None else (num(v, 2, True) + "%" if pct else num(v * 100, 0, True) + " pb")
        var.append(f'<span class="{cls}"><small>{et}</small>{txt}</span>')
    badge = {1: ('pro', 'Aiuta l\'oro'), -1: ('contro', 'Pesa sull\'oro'), 0: ('neutro', 'Neutro')}[effetto]
    if f["id"] == "brent":
        badge = ('neutro', 'Come il WTI')
    agg = datetime.fromisoformat(s[-1][0]).strftime("%d/%m")
    return f'''<article class="card {badge[0]}">
<header><h3>{esc(f["nome"])}</h3><b class="badge">{badge[1]}</b></header>
<p class="val">{esc(valore)}</p>
<div class="var">{"".join(var)}</div>
{sparkline(s)}
<p class="read">{esc(testo)}</p>
<p class="nota">{esc(f["nota"])}</p>
<p class="src">Dato del {agg} · {esc(fonte)}</p>
</article>'''


def costruisci(demo=False):
    card_html, punteggio, problemi, sintesi = [], 0, [], []
    oro_html = ""
    try:
        so, fo = carica_serie(ORO, demo)
        u = so[-1][1]
        vv = [(et, variazione(so, n, True)) for n, et in ((1, "oggi"), (5, "settimana"), (21, "mese"))]
        bits = "".join(f'<span class="{"su" if (v or 0) > 0 else "giu"}"><small>{et}</small>{num(v, 2, True)}%</span>' for et, v in vv)
        oro_html = f'''<div class="oro"><p class="lbl">Oro, future GC</p><p class="prezzo">$ {num(u, 1)}</p>
<div class="var">{bits}</div>{sparkline(so, 600, 120)}<p class="src">{esc(fo)} · ultimi 3 mesi · XAUUSD spot di solito 10-30 $ sotto il future</p></div>'''
    except Exception as e:
        problemi.append(f"Oro: {e}")
    for f in FATTORI:
        try:
            s, fonte = carica_serie(f, demo)
            testo, eff = lettura(f, s)
            if f["id"] != "brent":
                punteggio += eff * (2 if f["id"] in ("reale", "dxy") else 1)
                if eff:
                    sintesi.append((f["corto"], eff))
            card_html.append(card(f, s, fonte, eff, testo))
        except Exception as e:
            problemi.append(f'{f["nome"]}: {e}')
            card_html.append(f'<article class="card neutro"><header><h3>{esc(f["nome"])}</h3></header>'
                             f'<p class="read">Dato non disponibile adesso. Riprovo al prossimo aggiornamento.</p></article>')
    if punteggio >= 2:
        titolo, cls = "Il vento macro questa settimana soffia a favore dell'oro", "pro"
    elif punteggio <= -2:
        titolo, cls = "Il vento macro questa settimana soffia contro l'oro", "contro"
    else:
        titolo, cls = "Vento macro misto: nessuna spinta chiara sull'oro", "neutro"
    pro = [n for n, e in sintesi if e > 0]
    contro = [n for n, e in sintesi if e < 0]
    sottot = []
    if pro:
        sottot.append("A favore: " + ", ".join(pro) + ".")
    if contro:
        sottot.append("Contro: " + ", ".join(contro) + ".")
    if not sottot:
        sottot.append("Rendimenti, dollaro e petrolio sono fermi rispetto a una settimana fa.")

    # calendario
    try:
        ev, fcal = calendario(demo)
    except Exception as e:
        ev, fcal = [], ""
        problemi.append(f"Calendario: {e}")
    oggi = adesso().strftime("%Y-%m-%d")
    giorni_it = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"]
    righe = []
    for e in ev:
        try:
            d = datetime.strptime(e["quando"], "%Y-%m-%d %H:%M")
            g = f'{giorni_it[d.weekday()]} {d.strftime("%d/%m")}'
            h = d.strftime("%H:%M")
        except Exception:
            g, h = e["quando"], ""
        passato = e["quando"][:10] < oggi
        cl = ("alto" if e["impatto"] == "High" else "medio") + (" passato" if passato else "") + (" oggi" if e["quando"][:10] == oggi else "")
        att = []
        if e["previsione"]:
            att.append(f"attese {esc(e['previsione'])}")
        if e["precedente"]:
            att.append(f"prima {esc(e['precedente'])}")
        righe.append(f'''<li class="{cl}"><div class="quando"><b>{esc(g)}</b><span>{esc(h)}</span></div>
<div class="cosa"><p class="t">{esc(e["titolo"])}</p><p class="o">{esc(e["originale"])}{" · " + " · ".join(att) if att else ""}</p>
{f'<p class="p">{esc(e["perche"])}</p>' if e["perche"] else ""}</div></li>''')
    cal_html = "".join(righe) or '<li><div class="cosa"><p class="t">Nessun evento USA importante trovato per questa settimana.</p></div></li>'

    ora = adesso().strftime("%d/%m/%Y alle %H:%M")
    prob = ""
    if problemi:
        prob = '<details class="prob"><summary>Alcuni dati non sono arrivati</summary><ul>' + \
               "".join(f"<li>{esc(p)}</li>" for p in problemi) + "</ul></details>"
    for p in problemi:
        log("ERRORE " + p)

    return PAGINA_HTML.format(titolo=esc(titolo), cls=cls, sottot=esc(" ".join(sottot)), oro=oro_html,
                              cards="".join(card_html), cal=cal_html, ora=ora, fcal=esc(fcal), prob=prob,
                              demo='<p class="demo">DATI DI PROVA, NON REALI</p>' if demo else "",
                              ogni=OGNI_MIN)


PAGINA_HTML = '''<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="300">
<title>Macro oro</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Sofia+Sans+Condensed:wght@700;800&family=Instrument+Sans:wght@400;600&display=swap" rel="stylesheet">
<style>
:root{{color-scheme:light dark;--bg:light-dark(#ffffff,#120f0a);--ink:light-dark(#15120d,#f3eee4);--mut:light-dark(#5f584c,#b3aa98);
--gold:#d4a017;--band:light-dark(#15120d,#1d1810);--line:light-dark(#e6e0d4,#2e281e);--card:light-dark(#faf8f3,#1a160f);
--su:light-dark(#0f7a3d,#4cc47f);--giu:light-dark(#c0331b,#ff6b4d);--pro:light-dark(#0f7a3d,#4cc47f);--contro:light-dark(#c0331b,#ff6b4d)}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 "Instrument Sans",system-ui,sans-serif;overflow-x:clip}}
h1,h2,h3,.prezzo,.val{{font-family:"Sofia Sans Condensed","Arial Narrow",sans-serif;font-weight:800;line-height:1.05;margin:0}}
.wrap{{max-width:1240px;margin:0 auto;padding:0 18px}}
.top{{background:var(--band);color:#f3eee4;padding:28px 0 30px}}
.top .wrap{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.1fr);gap:28px;align-items:end}}
.top h1{{font-size:clamp(32px,5vw,52px);color:#fff}}
.top h1.pro{{color:#7fe0a5}}.top h1.contro{{color:#ff8a70}}
.top .sub{{color:#d8cfbd;margin:12px 0 0;font-size:17px}}
.top .agg{{color:#9d937f;font-size:13px;margin-top:14px}}
.oro{{background:var(--gold);color:#1a1405;border-radius:14px;padding:18px 18px 12px}}
.oro .lbl{{margin:0;font-weight:600}}.oro .prezzo{{font-size:clamp(40px,7vw,64px)}}
.oro .spark{{height:110px}}.oro .line{{stroke:#1a1405}}.oro .area{{fill:rgba(26,20,5,.12)}}.oro .dot{{fill:#1a1405}}
.oro .src{{color:#3d3214}}.oro .var span.su,.oro .var span.giu{{color:#1a1405}}
.var{{display:flex;flex-wrap:wrap;gap:6px 18px;margin:6px 0;font-weight:600;font-variant-numeric:tabular-nums}}
.var small{{display:block;font-weight:400;font-size:13px;opacity:.75}}
.su{{color:var(--su)}}.giu{{color:var(--giu)}}
.spark{{width:100%;height:70px;display:block;margin:6px 0}}
.line{{fill:none;stroke:var(--gold);stroke-width:2}}.area{{fill:color-mix(in srgb,var(--gold) 14%,transparent)}}.dot{{fill:var(--gold)}}
main h2{{font-size:clamp(26px,3.5vw,36px);margin:36px 0 6px}}
main .intro{{color:var(--mut);margin:0 0 16px;max-width:70ch}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:14px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}}
.card header{{display:flex;justify-content:space-between;gap:10px;align-items:start}}
.card h3{{font-size:21px}}
.badge{{flex:none;font-size:13px;padding:3px 10px;border-radius:99px;white-space:nowrap;background:var(--line)}}
.card.pro .badge{{background:var(--pro);color:#fff}}.card.contro .badge{{background:var(--contro);color:#fff}}
.val{{font-size:40px;margin:8px 0 2px;font-variant-numeric:tabular-nums}}
.read{{font-weight:600;margin:8px 0 4px}}.nota{{color:var(--mut);font-size:14px;margin:0}}
.src{{color:var(--mut);font-size:13px;margin:8px 0 0}}
.cal{{list-style:none;padding:0;margin:0;border-top:1px solid var(--line)}}
.cal li{{display:grid;grid-template-columns:7.5em minmax(0,1fr);gap:12px;padding:12px 0;border-bottom:1px solid var(--line)}}
.cal .quando b{{display:block}}.cal .quando span{{font-size:22px;font-weight:600;font-variant-numeric:tabular-nums}}
.cal li.alto .t::before{{content:"";display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--giu);margin-right:8px}}
.cal li.medio .t::before{{content:"";display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--gold);margin-right:8px}}
.cal li.oggi{{background:color-mix(in srgb,var(--gold) 14%,transparent)}}
.cal li.passato{{opacity:.5}}
.cal p{{margin:0}}.cal .t{{font-weight:600}}.cal .o{{color:var(--mut);font-size:14px}}.cal .p{{font-size:14px}}
.legenda{{color:var(--mut);font-size:14px;margin:10px 0 0}}
.come{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:14px}}
.come div{{border-top:3px solid var(--gold);padding-top:8px}}.come p{{margin:4px 0 0;font-size:15px}}
.prob{{margin:20px 0;color:var(--mut);font-size:14px}}
.demo{{background:#c0331b;color:#fff;text-align:center;margin:0;padding:6px;font-weight:600}}
footer{{color:var(--mut);font-size:13px;padding:30px 0 40px}}
@media(max-width:760px){{.top .wrap{{grid-template-columns:minmax(0,1fr)}}}}
</style></head><body>
{demo}
<section class="top"><div class="wrap">
<div><h1 class="{cls}">{titolo}</h1><p class="sub">{sottot}</p>
<p class="agg">Aggiornato il {ora} · si aggiorna da solo ogni {ogni} minuti</p></div>
{oro}
</div></section>
<main class="wrap">
<h2>I fattori che muovono l'oro</h2>
<p class="intro">Per ognuno: valore di oggi, variazione (pb = punti base, 100 pb = 1%), andamento degli ultimi 3 mesi e cosa significa per l'oro. Variazioni in verde = buone per l'oro, in rosso = cattive. La lettura usa la variazione dell'ultima settimana.</p>
<div class="grid">{cards}</div>
<h2>Eventi USA della settimana</h2>
<p class="intro">Orari in ora italiana. Nei 5 minuti attorno a questi dati l'oro può muoversi di 10-30 $ in pochi secondi: senza stop è il momento più pericoloso.</p>
<ul class="cal">{cal}</ul>
<p class="legenda">Pallino rosso = impatto alto · pallino oro = impatto medio · in evidenza = oggi · sbiaditi = già usciti. Fonte: {fcal}.</p>
<h2>Come leggerla in 30 secondi</h2>
<div class="come">
<div><b>1. Guarda il titolo in alto</b><p>Riassume reale, nominale, breakeven, dollaro e petrolio della settimana. Reale e dollaro contano il doppio.</p></div>
<div><b>2. Reale e dollaro insieme</b><p>Se scendono tutti e due, il vento è a favore dei long. Se salgono tutti e due, attenzione ai long.</p></div>
<div><b>3. Il calendario prima di entrare</b><p>Prima di un CPI, NFP o Fed meglio essere flat o con stop. Le zone tecniche saltano facilmente.</p></div>
<div><b>4. Macro = direzione, non ingresso</b><p>La macro dice da che parte soffia il vento per giorni o settimane. L'ingresso lo decidono i livelli sul grafico.</p></div>
</div>
{prob}
</main>
<footer class="wrap">Fonti gratuite: FRED (Federal Reserve di St. Louis) o Tesoro USA per rendimento reale e breakeven, con 1 giorno di ritardo; Yahoo Finance per oro, dollaro, Treasury 10 anni e petrolio, con circa 15 minuti di ritardo; ForexFactory per il calendario. Non è un consiglio di investimento.</footer>
</body></html>'''


def aggiorna(demo=False):
    pagina = costruisci(demo)
    tmp = PAGINA + ".tmp"
    os.makedirs(os.path.dirname(PAGINA), exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(pagina)
    os.replace(tmp, PAGINA)
    log("pagina aggiornata")


if __name__ == "__main__":
    demo = "--demo" in sys.argv
    if "--sito" in sys.argv:  # usato da GitHub: scrive sito/index.html e basta
        PAGINA = os.path.join(CARTELLA, "sito", "index.html")
        OGNI_MIN = 30
        aggiorna(demo)
        sys.exit(0)
    aggiorna(demo)
    webbrowser.open("file:///" + PAGINA.replace("\\", "/"))
    if "--loop" in sys.argv:
        while True:
            time.sleep(OGNI_MIN * 60)
            try:
                aggiorna(demo)
            except Exception as e:
                log(f"ERRORE aggiornamento: {e}")
