"""
Top Sectors (52-Week Strength) - roz automatic update
------------------------------------------------------
GitHub isko roz (Mon-Fri, market band hone ke baad) khud chalata hai
aur docs/index.html page banata hai. Wahi page aapka link hai.

Isko apne computer par bhi chala sakte ho:  python sector_scan.py
(terminal me Top 7 sector print honge aur docs/index.html ban jayega)
"""
# Is file ka version (GitHub par jo version bada ho, wahi file chalti hai). Har nayi file me ye number badhta hai.
SCRIPT_VERSION = 2026120230

import csv
import gzip
import html
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import requests

IST = timezone(timedelta(hours=5, minutes=30))
OUT_DIR = "docs"
HIST_FILE = os.path.join("data", "history.csv")
TOP_N = 7          # Top 7 = Swing trading dashboard wale tarike (momentum groups) se upar ke 7 sector
NEAR_HIGH = 15     # Top Sector score: stock apne 52W high ke 15% andar ho to "52W high ke paas"
STRONG_MAX = 3     # "strong stocks" list: har sector ke sirf itne stock (1W return me sabse upar wale)
LIST_NEAR = 15     # "strong stocks" list: sirf wo stock jo 52W high ke 15% andar hain
NSE_S = None       # NSE ka session (sector ke stocks laane ke liye)
DIAG = {}          # page ke neeche "data check" line ke liye
LIQ_CR = 10        # Top 7 sectors ke stocks ki list: aaj kam se kam itna turnover (₹ Cr)
CONST_CACHE = os.path.join("data", "constituents.json")
CONST_VER = 2      # file-naam ki list badle to ise badhao (purane "nahi mila" dobara try honge)

# Kisi sector ko NSE ranking ke Top 7 se bahar rakhna ho to uska naam yahan likho, jaise ["PHARMA", "BANK"]
# Abhi khaali hai = saare sectors Top 7 me aa sakte hain
SWING_EXCLUDE = []

# Ye index "sector" nahi hain (strategy / equal weight / ESG waale) - ranking se bahar
SKIP_WORDS = ["EQUAL WEIGHT", "EQL WGT", "ESG", "SHARIAH", "LIQUID", "GROUP",
              "25/50", "EX-", "LOW VOL", "QUALITY", "ALPHA", "VALUE", "MOMENTUM",
              "DIVIDEND", "GROWTH", "TOTAL MARKET", "CORPORATE", "SME", "IPO",
              "MULTICAP", ":", "NIFTY100 ", "NIFTY200 ", "NIFTY500 ", "NIFTY50 ",
              "TOP 10", "TOP 15", "TOP 20", "CONGLOMERATE"]

# Ye "index" hain, asli sector / industry nahi (alag-alag dhande ki companies mili hui) - ranking se bahar.
# Inki jagah unke stocks apne asli sector / industry me gine jaate hain.
NOT_INDUSTRY = ["MNC", "PSE", "SERVICES SECTOR", "CONSUMPTION", "NON-CYCLICAL", "COMMODITIES",
                "MANUFACTURING", "RURAL", "MOBILITY", "HOUSING", "INDIA DIGITAL"]

# Agar NSE "key" na de, to in shabdon se sector pehchano
SECTOR_WORDS = ["AUTO", "BANK", "FINANC", "FMCG", "IT", "MEDIA", "METAL", "PHARMA",
                "REALTY", "HEALTH", "CONSUMER DURABLES", "OIL", "CHEMICAL", "ENERGY",
                "INFRA", "PSE", "CPSE", "COMMODITIES", "CONSUMPTION", "SERVICES SECTOR",
                "DEFENCE", "CAPITAL MARKET", "MANUFACTURING", "EV", "DIGITAL", "TOURISM",
                "HOUSING", "MOBILITY", "TRANSPORT", "RURAL", "RAILWAY", "POWER",
                "HOSPITAL", "NBFC", "INSURANCE", "CEMENT", "MNC", "INTERNET", "TELECOM"]

# Market ka mood dikhane ke liye
BROAD = {"NIFTY 50": "Nifty 50", "NIFTY MIDCAP 100": "Nifty Midcap 100",
         "NIFTY SMALLCAP 100": "Nifty Smallcap 100", "NIFTY MIDSMALLCAP 400": "Nifty MidSmallcap 400",
         "NIFTY IPO": "Nifty IPO"}

# Backup source (Yahoo Finance) - agar NSE ka data na mile
YAHOO = {
    "NIFTY AUTO": "^CNXAUTO", "NIFTY BANK": "^NSEBANK", "NIFTY IT": "^CNXIT",
    "NIFTY PHARMA": "^CNXPHARMA", "NIFTY FMCG": "^CNXFMCG", "NIFTY METAL": "^CNXMETAL",
    "NIFTY REALTY": "^CNXREALTY", "NIFTY ENERGY": "^CNXENERGY",
    "NIFTY PSU BANK": "^CNXPSUBANK", "NIFTY MEDIA": "^CNXMEDIA",
    "NIFTY INFRASTRUCTURE": "^CNXINFRA", "NIFTY PSE": "^CNXPSE",
    "NIFTY COMMODITIES": "^CNXCMDT", "NIFTY INDIA CONSUMPTION": "^CNXCONSUM",
    "NIFTY SERVICES SECTOR": "^CNXSERVICE", "NIFTY MNC": "^CNXMNC",
    "NIFTY FINANCIAL SERVICES": "NIFTY_FIN_SERVICE.NS",
    "NIFTY PRIVATE BANK": "NIFTY_PVT_BANK.NS",
    "NIFTY CONSUMER DURABLES": "NIFTY_CONSR_DURBL.NS",
    "NIFTY HEALTHCARE INDEX": "NIFTY_HEALTHCARE.NS",
    "NIFTY OIL & GAS": "NIFTY_OIL_AND_GAS.NS",
    "NIFTY INDIA DEFENCE": "NIFTY_IND_DEFENCE.NS",
    "NIFTY CPSE": "NIFTY_CPSE.NS",
}
BROAD_YAHOO = {"NIFTY 50": "^NSEI", "NIFTY MIDCAP 100": "NIFTY_MIDCAP_100.NS",
               "NIFTY SMALLCAP 100": "^CNXSC"}

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/market-data/live-market-indices",
}


# ---------------- chhote helper ----------------
def num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    s = str(v).replace(",", "").strip()
    if s in ("", "-", "NA", "None"):
        return None
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def has_word(text, words):
    return any(re.search(r"\b" + re.escape(w), text) for w in words)


ALWAYS_SECTOR = {"NIFTY BANK", "NIFTY FINANCIAL SERVICES", "NIFTY FIN SERVICE"}


def is_sector(up, key):
    if up in ALWAYS_SECTOR:
        return True
    if any(w in up for w in SKIP_WORDS):
        return False
    if any(w in up for w in NOT_INDUSTRY):
        return False
    if key is not None:
        return key.upper() in ("SECTORAL INDICES", "THEMATIC INDICES")
    return has_word(up, SECTOR_WORDS)


def swing_ok(up):
    return not any(w in up for w in SWING_EXCLUDE)


# page par dikhne wala naam badalna ho to yahan: "purana naam": "naya naam"
RENAME = {"MidSmall Healthcare": "Healthcare", "Realty": "Real Estate"}

FIX = {"It": "IT", "Fmcg": "FMCG", "Psu": "PSU", "Pse": "PSE", "Cpse": "CPSE",
       "Ev": "EV", "Nbfc": "NBFC", "Mnc": "MNC", "Midsmall": "MidSmall", "Ipo": "IPO"}


def pretty(name):
    n = name.strip()
    if n.upper().startswith("NIFTY "):
        n = n[6:]
    words = [FIX.get(w.capitalize(), w.capitalize()) for w in n.split()]
    words = [w for w in words if w != "Index"]
    n = " ".join(words) or name
    return RENAME.get(n, n)


def make_row(name, last, hi, lo, r1w=None, r1m=None, r1y=None, chg=None, adv=None, dec=None):
    hi, lo = max(hi, last), min(lo, last)
    return {"key": name.upper().strip(), "name": pretty(name), "last": last, "hi": hi,
            "lo": lo, "r1w": r1w, "r1m": r1m, "r1y": r1y, "chg": chg, "adv": adv, "dec": dec}


# ---------------- Source 1: NSE ----------------
def fetch_nse():
    global NSE_S
    last_err = None
    for attempt in range(3):
        try:
            s = requests.Session()
            s.headers.update(HEADERS)
            s.get("https://www.nseindia.com/", timeout=20)
            time.sleep(2)
            r = s.get("https://www.nseindia.com/api/allIndices", timeout=30)
            r.raise_for_status()
            j = r.json()
            NSE_S = s
            break
        except Exception as e:  # dobara try
            last_err = e
            time.sleep(5)
    else:
        raise RuntimeError(f"NSE se data nahi mila: {last_err}")

    items = j.get("data") or []
    has_key = any(it.get("key") for it in items)
    sectors, broad = [], []
    for it in items:
        name = (it.get("index") or it.get("indexSymbol") or "").strip()
        up = name.upper()
        last, hi, lo = num(it.get("last")), num(it.get("yearHigh")), num(it.get("yearLow"))
        if not name or not last or not hi or not lo:
            continue
        wk = num(it.get("oneWeekAgo")) or num(it.get("oneWeekAgoVal")) or num(it.get("weekAgo"))
        row = make_row(name, last, hi, lo,
                       r1w=(last / wk - 1) * 100 if wk else None,
                       r1m=num(it.get("perChange30d")),
                       r1y=num(it.get("perChange365d")),
                       chg=num(it.get("percentChange")),
                       adv=num(it.get("advances")), dec=num(it.get("declines")))
        if up in BROAD:
            row["name"] = BROAD[up]
            broad.append(row)
        if is_sector(up, it.get("key") if has_key else None):
            sectors.append(row)

    date = None
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            date = datetime.strptime(str(j.get("timestamp", "")).strip(), fmt).date()
            break
        except ValueError:
            pass
    return sectors, broad, date, "NSE India"


# ---------------- Source 2: Yahoo Finance (backup) ----------------
def fetch_yahoo():
    import pandas as pd
    import yfinance as yf

    allmap = {**YAHOO, **BROAD_YAHOO}
    tickers = list(dict.fromkeys(allmap.values()))
    df = yf.download(tickers, period="14mo", interval="1d", group_by="ticker",
                     auto_adjust=False, progress=False, threads=True)
    sectors, broad, dates = [], [], []
    for name, t in allmap.items():
        try:
            d = df[t].dropna(subset=["Close"])
        except Exception:
            continue
        if len(d) < 60:
            continue
        c = d["Close"].astype(float)
        last = float(c.iloc[-1])
        yr = d.iloc[-252:]
        hi = float(pd.concat([yr["High"], yr["Close"]]).max())
        lows = pd.concat([yr["Low"], yr["Close"]])
        lo = float(lows[lows > 0].min())

        def ret(n):
            return (last / float(c.iloc[-1 - n]) - 1) * 100 if len(c) > n else None

        row = make_row(name, last, hi, lo, r1w=ret(5), r1m=ret(21),
                       r1y=ret(250) if len(c) > 250 else None, chg=ret(1))
        dates.append(d.index[-1].date())
        if name in BROAD:
            row["name"] = BROAD[name]
            broad.append(row)
        else:
            sectors.append(row)
    return sectors, broad, (max(dates) if dates else None), "Yahoo Finance"


# ---------------- Sector ke stocks: NSE ki roz ki public files se ----------------
ARCH_HEADERS = {"User-Agent": HEADERS["User-Agent"], "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9"}
CONST_HOSTS = ["https://www.niftyindices.com/IndexConstituent/",
               "https://nsearchives.nseindia.com/content/indices/"]
ARCH_HOSTS = ["https://nsearchives.nseindia.com", "https://archives.nseindia.com"]
# jin index ki stock-list file ka naam alag hai
FILE_ALIAS = {
    "NIFTY FINANCIAL SERVICES": ["finance"],
    "NIFTY OIL & GAS": ["oilgas"],
    "NIFTY INFRASTRUCTURE": ["infra"],
    "NIFTY INDIA CONSUMPTION": ["consumption"],
    "NIFTY SERVICES SECTOR": ["service"],
    "NIFTY HEALTHCARE INDEX": ["healthcare"],
    "NIFTY MIDSMALL FINANCIAL SERVICES": ["midsmallfinancailservice", "midsmallfinancialservice"],
    "NIFTY MIDSMALL IT & TELECOM": ["midsmallitandtelecom", "midsmallittelecom"],
    "NIFTY EV & NEW AGE AUTOMOTIVE": ["evnewageautomotive", "ev"],
    "NIFTY INDIA INFRASTRUCTURE & LOGISTICS": ["indiainfrastructurelogistics", "indiainfrastructureandlogistics",
                                               "india_infrastructure_logistics", "indiainfralogistics",
                                               "infrastructurelogistics", "infralogistics"],
    "NIFTY PRIVATE BANK": ["pvtbank", "privatebank", "private_bank", "pvt_bank"],
    "NIFTY NON-CYCLICAL CONSUMER": ["noncyclicalconsumer", "non_cyclical_consumer", "noncyclical",
                                    "noncyclicalconsumerindex"],
    "NIFTY TRANSPORTATION & LOGISTICS": ["transportationlogistics"],
}


def _get_text(sess, url, must=None):
    try:
        r = sess.get(url, timeout=40)
        if r.status_code != 200 or len(r.content) < 100:
            return None
        t = r.content.decode("utf-8-sig", "ignore")
        if must and must.upper() not in t[:4000].upper():
            return None
        return t
    except Exception:
        return None


def const_files(key):
    names = list(FILE_ALIAS.get(key, []))
    base = key.upper().replace("NIFTY ", "", 1).lower()
    for b in (base.replace("&", "and"), base):
        b = re.sub(r"[^a-z0-9]", "", b)
        if b and b not in names:
            names.append(b)
    out = []
    for n in names:
        out += [f"ind_nifty{n}list.csv", f"ind_nifty{n}_list.csv",
                f"ind_nifty_{n}list.csv", f"ind_nifty_{n}_list.csv"]
    return list(dict.fromkeys(out))


def load_constituents(sess, sectors):
    """Har sector index ke stocks ki list (NSE / niftyindices ki CSV). 7 din tak yaad rakhte hain."""
    try:
        with open(CONST_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    today = datetime.now(IST).date()
    found = 0
    for sec in sectors:
        if sec.get("custom"):
            found += 1
            continue
        c = cache.get(sec["key"]) or {}
        if c.get("checked"):
            age = (today - datetime.strptime(c["checked"], "%Y-%m-%d").date()).days
            if (c.get("syms") and age < 7) or (not c.get("syms") and age < 3 and c.get("v") == CONST_VER):
                if c.get("syms"):
                    sec["syms"] = c["syms"]
                    found += 1
                continue
        tries = ([c["file"]] if c.get("file") else []) + [h + f for f in const_files(sec["key"]) for h in CONST_HOSTS]
        syms, src = [], ""
        for url in tries:
            t = _get_text(sess, url, must="Symbol")
            time.sleep(0.15)
            if not t:
                continue
            rows = list(csv.DictReader(t.splitlines()))
            col = next((k for k in (rows[0].keys() if rows else []) if k and k.strip().lower() == "symbol"), None)
            if col:
                syms = [r[col].strip().upper() for r in rows if r.get(col) and r[col].strip()]
            if len(syms) >= 3:
                src = url
                break
            syms = []
        cache[sec["key"]] = {"syms": syms, "file": src, "checked": today.isoformat(), "v": CONST_VER}
        if syms:
            sec["syms"] = syms
            found += 1
    # backup: Private Bank ki file na mile to Bank list me se PSU bank hata do
    by_key = {x["key"]: x for x in sectors}
    pb, bk, psu = by_key.get("NIFTY PRIVATE BANK"), by_key.get("NIFTY BANK"), by_key.get("NIFTY PSU BANK")
    if pb and not pb.get("syms") and bk and bk.get("syms") and psu and psu.get("syms"):
        pb["syms"] = [x for x in bk["syms"] if x not in set(psu["syms"])]
        found += 1
    os.makedirs(os.path.dirname(CONST_CACHE), exist_ok=True)
    with open(CONST_CACHE, "w", encoding="utf-8") as f:
        json.dump(cache, f)
    return found


def load_bhav(sess, d):
    """NSE bhavcopy: har stock ka close, pichhla close, turnover (data/bhav cache se, warna NSE)"""
    data, _ = bhav_full(sess, d)
    if not data:
        return None
    return {s: {"close": v[3], "prev": v[0], "turn": v[4]} for s, v in data.items()}


def load_52w(sess, d):
    """NSE ki 52 week high/low report: har stock ka 52W high"""
    for host in ARCH_HOSTS:
        t = _get_text(sess, f"{host}/content/CM_52_wk_High_low_{d:%d%m%Y}.csv", must="SYMBOL")
        if not t:
            continue
        lines = t.splitlines()
        start = next((i for i, l in enumerate(lines) if "SYMBOL" in l.upper() and "52" in l), None)
        if start is None:
            continue
        rdr = csv.reader(lines[start:])
        head = [h.strip().strip('"').upper() for h in next(rdr, [])]
        hcol = next((i for i, h in enumerate(head) if "52" in h and "HIGH" in h and "DATE" not in h and "DT" not in h), None)
        scol = head.index("SYMBOL") if "SYMBOL" in head else None
        sercol = head.index("SERIES") if "SERIES" in head else None
        if hcol is None or scol is None:
            continue
        out = {}
        for r in rdr:
            if len(r) <= max(hcol, scol):
                continue
            if sercol is not None and r[sercol].strip() not in ("EQ", "BE", "BZ"):
                continue
            v = num(r[hcol].strip())
            if v:
                out[r[scol].strip().upper()] = v
        if out:
            return out
    return None


def find_recent(loader, sess, d0, backs):
    for b in backs:
        d = d0 - timedelta(days=b)
        if d.weekday() >= 5:
            continue
        data = loader(sess, d)
        if data:
            return data, d
    return None, None


def add_breadth(sectors, date_iso):
    """Har sector: kitne stock 52W high ke NEAR_HIGH% andar hain + un stocks ki list"""
    sess = requests.Session()
    sess.headers.update(ARCH_HEADERS)
    d0 = datetime.strptime(date_iso, "%Y-%m-%d").date()
    bhav, bd = find_recent(load_bhav, sess, d0, (0, 1, 2, 3, 4))
    hi52, hd = find_recent(load_52w, sess, bd, (0, 1, 2, 3)) if bd else (None, None)
    wk, wd = find_recent(load_bhav, sess, bd, (7, 8, 6, 9, 10, 5, 11)) if bd else (None, None)
    nconst = load_constituents(sess, sectors) if (bhav and hi52) else 0
    ok = 0
    for sec in sectors:
        syms = sec.get("syms") or []
        if not (syms and bhav and hi52):
            continue
        near = total = 0
        stocks = []
        for sym in syms:
            b, h = bhav.get(sym), hi52.get(sym)
            if not b or not b.get("close") or not h:
                continue
            total += 1
            h = max(h, b["close"])
            if b["close"] >= h * (1 - NEAR_HIGH / 100):
                near += 1
            if b["close"] >= h * (1 - LIST_NEAR / 100):
                w = (wk or {}).get(sym)
                stocks.append({"s": sym,
                               "d1": (b["close"] / b["prev"] - 1) * 100 if b.get("prev") else None,
                               "w1": (b["close"] / w["close"] - 1) * 100 if w and w.get("close") else None,
                               "fh": (h - b["close"]) / h * 100, "turn": b.get("turn")})
        if total:
            sec["near"], sec["total"], sec["stocks"] = near, total, stocks
            ok += 1

    def f(d):
        return d.strftime("%d %b") if d else "not found"

    DIAG["breadth"] = (f"{ok}/{len(sectors)} sectors (stock lists {nconst}, bhavcopy {f(bd)}, "
                       f"52W file {f(hd)}, last week's bhavcopy {f(wd)})")
    print("Stocks 52W high ke paas:", DIAG["breadth"])


# ---------------- 1 hafte (1W) ka return ----------------
def norm(name):
    return re.sub(r"\s+", " ", str(name).upper().strip())


def fill_1w(rows, date_iso, hist):
    """NSE ne 1W na diya ho to: pichhle hafte ki NSE index closing file se, ya apni history se nikalo."""
    need = [r for r in rows if r.get("r1w") is None]
    if not need:
        DIAG["1w"] = "from NSE"
        return
    d0 = datetime.strptime(date_iso, "%Y-%m-%d").date()
    sess = NSE_S or requests.Session()
    sess.headers.update(HEADERS)
    closes, used = {}, ""
    for back in (7, 8, 6, 9, 10, 5, 11):
        d = d0 - timedelta(days=back)
        if d.weekday() >= 5:
            continue
        for host in ("https://nsearchives.nseindia.com", "https://archives.nseindia.com"):
            try:
                r = sess.get(f"{host}/content/indices/ind_close_all_{d.strftime('%d%m%Y')}.csv", timeout=30)
                if r.status_code == 200 and b"Index Name" in r.content[:400]:
                    for row in csv.DictReader(r.content.decode("utf-8-sig", "ignore").splitlines()):
                        nk = next((k for k in row if k and "Index Name" in k), None)
                        ck = next((k for k in row if k and "Closing" in k), None)
                        v = num(row.get(ck)) if ck else None
                        if nk and v:
                            closes[norm(row[nk])] = v
                    used = d.strftime("%d %b")
                    break
            except Exception:
                pass
        if closes:
            break
    filled = 0
    for r in need:
        c = closes.get(norm(r["key"]))
        if c:
            r["r1w"] = (r["last"] / c - 1) * 100
            filled += 1
    # backup: apni history (pichhle hafte ka index value)
    for r in [x for x in need if x.get("r1w") is None]:
        best = None
        for h in hist:
            if h.get("sector") != r["key"] or not h.get("last"):
                continue
            gap = (d0 - datetime.strptime(h["date"], "%Y-%m-%d").date()).days
            if 5 <= gap <= 10 and (best is None or abs(gap - 7) < best[0]):
                best = (abs(gap - 7), num(h["last"]))
        if best and best[1]:
            r["r1w"] = (r["last"] / best[1] - 1) * 100
            filled += 1
    DIAG["1w"] = f"{filled}/{len(need)}" + (f" (NSE file {used})" if used else " (NSE file not found)")
    print("1W:", DIAG["1w"])


# ---------------- Money Flow: paisa kahan ja raha hai ----------------
SEGMENTS = [("NIFTY 100", "Large cap", "#3b82f6"), ("NIFTY MIDCAP 150", "Mid cap", "#f97316"),
            ("NIFTY SMALLCAP 250", "Small cap", "#14b8a6"), ("NIFTY MICROCAP 250", "Micro cap", "#eab308")]
FLOW_LIQ_CR = 10    # liquid = pichhle 20 din ka average turnover ₹10 Cr+
FLOW_DAYS = 46      # kitne trading din ka bhavcopy chahiye


def load_ind_close(sess, d):
    for host in ARCH_HOSTS:
        t = _get_text(sess, f"{host}/content/indices/ind_close_all_{d:%d%m%Y}.csv", must="Index Name")
        if not t:
            continue
        out = {}
        for row in csv.DictReader(t.splitlines()):
            nk = next((k for k in row if k and "Index Name" in k), None)
            ck = next((k for k in row if k and "Closing" in k), None)
            v = num(row.get(ck)) if ck else None
            if nk and v:
                out[norm(row[nk])] = v
        if out:
            return out
    return None


def _median(v):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    m = len(v) // 2
    return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2


FLOW_TESTS = [   # (test, naam, weight) - lambe samay wale tests ko double weight
    ("nf20", "net paisa (20 din)", 2),
    ("m1", "1 mahine ka return", 2),
    ("nf5", "net paisa (5 din)", 1),
    ("w1", "1 hafte ka return", 1),
    ("above", "20-DMA ke upar stocks", 1),
    ("share_chg", "paise ke hisse me badhat", 1),
]
FLOW_MAX = 3 * sum(w for _, _, w in FLOW_TESTS)


def money_flow(date_iso):
    """Large / Mid / Small / Micro: 6 tests, har test me 3/2/1/0 points x weight"""
    if _FRAMES is None:
        DIAG["flow"] = "no price history"
        return None
    import numpy as np
    days, C, P, AC, AH, AL, T = _FRAMES
    if len(days) < 30:
        DIAG["flow"] = f"only {len(days)} days of data"
        return None
    sess = requests.Session()
    sess.headers.update(ARCH_HEADERS)
    segs = [{"key": k, "name": n, "color": c} for k, n, c in SEGMENTS]
    nlist = load_constituents(sess, segs)
    ACf = AC.ffill(limit=3)
    R = C / P - 1
    t20all = T.iloc[-20:].mean()
    for sg in segs:
        syms = [x for x in (sg.get("syms") or []) if x in C.columns
                and C[x].iloc[-1] == C[x].iloc[-1] and (t20all[x] or 0) >= FLOW_LIQ_CR]
        sg["count"] = len(syms)
        if not syms:
            sg.update({k: None for k in ("w1", "m1", "above", "nf5", "nf20", "trend")})
            sg["t5"] = sg["t20"] = 0.0
            continue
        a, w = ACf[syms], t20all[syms]

        def wavg(x):
            ok = x.notna() & w.notna()
            return float((x[ok] * w[ok]).sum() / w[ok].sum()) if ok.any() and w[ok].sum() else None

        V = T[syms].fillna(0)
        S = np.sign(R[syms]).fillna(0)
        v5, v20 = V.iloc[-5:].values.sum(), V.iloc[-20:].values.sum()
        rr = a.pct_change(fill_method=None)
        den = rr.notna().mul(w, axis=1).sum(axis=1)
        dr = (rr * w).sum(axis=1) / den.where(den > 0)
        idx = (1 + dr.fillna(0)).cumprod()
        a10, a20, last = idx.iloc[-10:].mean(), idx.iloc[-20:].mean(), idx.iloc[-1]
        sg.update({
            "w1": wavg((a.iloc[-1] / a.iloc[-6] - 1) * 100),
            "m1": wavg((a.iloc[-1] / a.iloc[-22] - 1) * 100),
            "above": float((a.iloc[-1] > a.iloc[-20:].mean()).mean() * 100),
            "nf5": float((V.iloc[-5:] * S.iloc[-5:]).values.sum() / v5 * 100) if v5 else None,
            "nf20": float((V.iloc[-20:] * S.iloc[-20:]).values.sum() / v20 * 100) if v20 else None,
            "t5": float(v5), "t20": float(V.iloc[-25:-5].values.sum()),
            "trend": "Up" if last > a10 and last > a20 else ("Down" if last < a10 and last < a20 else "Mixed"),
        })
    tot5 = sum(sg["t5"] for sg in segs)
    tot20 = sum(sg["t20"] for sg in segs)
    for sg in segs:
        sg["share"] = sg["t5"] / tot5 * 100 if tot5 else None
        prev = sg["t20"] / tot20 * 100 if tot20 else None
        sg["share_chg"] = sg["share"] - prev if sg["share"] is not None and prev is not None else None
        sg["vs_month"] = (sg["t5"] / 5) / (sg["t20"] / 20) if sg["t20"] else None
        sg["pts"], sg["best"] = 0, set()
    for test, _, wt in FLOW_TESTS:
        ranked = sorted([sg for sg in segs if sg.get(test) is not None], key=lambda x: -x[test])
        for i, sg in enumerate(ranked):
            sg["pts"] += max(0, 3 - i) * wt
            if i == 0:
                sg["best"].add(test)
    win = max(segs, key=lambda x: (x["pts"], x.get("nf20") or -999))
    early = max([sg for sg in segs if sg.get("nf5") is not None], key=lambda x: x["nf5"], default=None)
    DIAG["flow"] = f"{len(days)} days of data, stock lists {nlist}/4"
    print("Money flow:", win["name"], [(sg["name"], sg["pts"]) for sg in segs])
    return {"segs": segs, "win": win, "early": early, "date": days[-1]}


# ---------------- PRICE HISTORY (apne groups ke liye) ----------------
# Roz ka NSE bhavcopy data/bhav/ me save hota hai (pehli baar ~13 mahine ka, phir roz sirf naya din).
# Isse Textiles jaise groups ka 1D/1W/1M/1Y nikalta hai, aur Money Flow bhi tez chalta hai.
BHAV_DIR = os.path.join("data", "bhav")
BHAV_STATE = os.path.join("data", "bhav", "_state.json")
KEEP_CAL_DAYS = 400    # itne din ka bhavcopy rakhte hain (1 saal ke return ke liye kaafi)
BACKFILL_SEC = 900     # ek run me purana data laane me max 15 minute
_FRAMES = None         # (days, close, prev, adjusted close / high / low, turnover Cr)
DUP_DAYS = 0           # chhutti wale "copy" din jo hataye gaye


def _bhav_path(d):
    return os.path.join(BHAV_DIR, f"{d:%Y%m%d}.csv.gz")


def _parse_bhav_full(t):
    rdr = csv.reader(t.splitlines())
    head = [h.strip().upper() for h in next(rdr, [])]
    ix = {h: i for i, h in enumerate(head)}
    need = ("SYMBOL", "SERIES", "PREV_CLOSE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE")
    if not all(k in ix for k in need):
        return None
    out = {}
    for r in rdr:
        if len(r) < len(head):
            continue
        ser = r[ix["SERIES"]].strip()
        if ser not in ("EQ", "BE", "BZ"):
            continue
        sym = r[ix["SYMBOL"]].strip().upper()
        if sym in out and ser != "EQ":
            continue
        turn = num(r[ix["TURNOVER_LACS"]].strip()) if "TURNOVER_LACS" in ix else None
        opn = num(r[ix["OPEN_PRICE"]].strip()) if "OPEN_PRICE" in ix else None
        out[sym] = (num(r[ix["PREV_CLOSE"]].strip()), num(r[ix["HIGH_PRICE"]].strip()),
                    num(r[ix["LOW_PRICE"]].strip()), num(r[ix["CLOSE_PRICE"]].strip()),
                    round(turn / 100, 3) if turn is not None else None, opn)
    return out or None


def bhav_full(sess, d, net=True):
    """Ek din ka bhavcopy: {SYMBOL: (prev, high, low, close, turnover Cr)}. Pehle cache, warna NSE."""
    p = _bhav_path(d)
    if os.path.exists(p):
        try:
            with gzip.open(p, "rt", encoding="utf-8") as f:
                rd = csv.reader(f)
                next(rd, None)
                data = {r[0]: tuple(num(x) if x != "" else None for x in r[1:6]) for r in rd if len(r) >= 6}
            if data:
                return data, 200
        except Exception:
            pass
    if not net or sess is None:
        return None, 0
    code = 0
    for host in ARCH_HOSTS:
        try:
            r = sess.get(f"{host}/products/content/sec_bhavdata_full_{d:%d%m%Y}.csv", timeout=40)
        except Exception:
            code = -1
            continue
        code = r.status_code
        if r.status_code != 200 or len(r.content) < 100:
            continue
        data = _parse_bhav_full(r.content.decode("utf-8-sig", "ignore"))
        if data:
            os.makedirs(BHAV_DIR, exist_ok=True)
            with gzip.open(p, "wt", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["s", "prev", "high", "low", "close", "turn_cr", "open"])
                for s, v in data.items():
                    w.writerow([s] + ["" if x is None else x for x in v])
            return data, 200
    return None, code


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def ensure_history(sess, end):
    """Bhavcopy cache bharo: pehli baar ~2 saal, uske baad sirf naye din"""
    os.makedirs(BHAV_DIR, exist_ok=True)
    st = _read_json(BHAV_STATE, {})
    missing = set(st.get("missing", []))
    span = KEEP_CAL_DAYS
    todo = []
    for k in range(span + 1):
        d = end - timedelta(days=k)
        if d.weekday() < 5 and d.isoformat() not in missing and not os.path.exists(_bhav_path(d)):
            todo.append(d)
    t0, got, fails, done_all = time.time(), 0, 0, True
    for d in todo:
        if time.time() - t0 > BACKFILL_SEC or fails >= 8:
            done_all = False
            break
        data, code = bhav_full(sess, d)
        if data:
            got += 1
            fails = 0
        elif code == 404:
            if (end - d).days > 3:
                missing.add(d.isoformat())   # chhutti ka din
        else:
            fails += 1
        time.sleep(0.1)
    cut = (end - timedelta(days=KEEP_CAL_DAYS + 30)).isoformat()
    st = {"missing": sorted(m for m in missing if m >= cut)}
    with open(BHAV_STATE, "w", encoding="utf-8") as f:
        json.dump(st, f)
    print(f"Bhavcopy cache: {got} naye din laaye, baaki {len(todo) - got}")
    return done_all


def prune_history(end):
    cut = end - timedelta(days=KEEP_CAL_DAYS)
    for fn in os.listdir(BHAV_DIR):
        if fn.endswith(".csv.gz"):
            try:
                if datetime.strptime(fn[:8], "%Y%m%d").date() < cut:
                    os.remove(os.path.join(BHAV_DIR, fn))
            except ValueError:
                pass


def split_factor(C, P, th):
    """Bonus / split ka factor har din ke liye (1 = kuch nahi hua).
    1) NSE ka prev close kal ke close se alag ho -> factor = prev close / kal ka close
       (par jis din bahut saare stock ek saath alag hon, wo chhooti hui special session hai, split nahi)
    2) NSE prev close aksar split ke baad bhi purana hi rakhta hai -> close ek din me 40%+ gire
       ya 65%+ badhe (circuit me ye mumkin nahi) to wo bhi split / bonus hai (1/2, 1/5, 1/10 ... par snap)"""
    import numpy as np
    import pandas as pd
    pc = C.ffill().shift(1)
    F = P / pc
    F = F.where((F - 1).abs() > th, 1.0)
    F = F.where((F > 0.02) & (F < 50), 1.0).fillna(1.0)
    n = (F != 1.0).sum(axis=1)
    lim = (C.notna().sum(axis=1) * 0.05).clip(lower=20)
    F.loc[n > lim] = 1.0
    r = (C / pc).to_numpy(dtype=float)
    Fv = F.to_numpy(dtype=float).copy()
    with np.errstate(invalid="ignore"):
        big = ((r < 0.6) | (r > 1.65)) & (Fv == 1.0) & np.isfinite(r) & (r > 0.02) & (r < 50)
    if big.any():
        std = np.array([1/20, 1/10, 1/8, 1/6, 1/5, 1/4, 1/3, 2/5, 1/2, 2, 3, 4, 5, 10])
        vals = r[big]
        d = np.abs(np.log(vals[:, None]) - np.log(std[None, :]))
        k = d.argmin(axis=1)
        Fv[big] = np.where(d[np.arange(len(vals)), k] < np.log(1.12), std[k], vals)
    return pd.DataFrame(Fv, index=F.index, columns=F.columns)


def build_frames(end):
    """Cache ke saare din se har stock ka close (bonus / split ke hisaab se adjusted)"""
    global _FRAMES
    import pandas as pd
    days = []
    for fn in sorted(os.listdir(BHAV_DIR)):
        if fn.endswith(".csv.gz"):
            try:
                d = datetime.strptime(fn[:8], "%Y%m%d").date()
            except ValueError:
                continue
            if d <= end:
                days.append(d)
    raw = {}
    for d in days:
        data, _ = bhav_full(None, d, net=False)
        if data:
            raw[d] = data
    days = sorted(raw)
    if len(days) < 25:
        return len(days)
    fr = {}
    for k, name in ((0, "P"), (1, "H"), (2, "L"), (3, "C"), (4, "T")):
        fr[name] = pd.DataFrame.from_dict({d: {s: v[k] for s, v in raw[d].items()} for d in days},
                                          orient="index").sort_index().astype(float)
    C = fr["C"]
    P, H, L, T = (fr[x].reindex(columns=C.columns) for x in ("P", "H", "L", "T"))
    # Chhutti ke din NSE pichhle din ki hi file de deta hai (same close, same turnover).
    # Aise "copy" din hata do, warna wo nakli split ban kar pichhla daam bigaad dete hain.
    global DUP_DAYS
    same_c = (C == C.shift(1)).sum(axis=1) / C.notna().sum(axis=1).clip(lower=1)
    same_t = (T == T.shift(1)).sum(axis=1) / T.notna().sum(axis=1).clip(lower=1)
    dup = (same_c > 0.7) & (same_t > 0.5)
    DUP_DAYS = int(dup.sum())
    if DUP_DAYS:
        keep = ~dup.values
        days = [d for d, k in zip(days, keep) if k]
        C, P, H, L, T = (x.loc[keep] for x in (C, P, H, L, T))
    # bonus / split: NSE ka "prev close" adjusted hota hai -> purane price us hisaab se badlo
    F = split_factor(C, P, 0.005)
    mult = F.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    _FRAMES = (days, C, P, C * mult, H * mult, L * mult, T)
    return len(days)


def price_history(date_iso):
    end = datetime.strptime(date_iso, "%Y-%m-%d").date()
    sess = requests.Session()
    sess.headers.update(ARCH_HEADERS)
    done = ensure_history(sess, end)
    if done:
        prune_history(end)
    n = build_frames(end)
    DIAG["hist"] = (f"{n} days" + (f" ({DUP_DAYS} holiday copy days removed)" if DUP_DAYS else "")
                    + ("" if done else " (older data still downloading)"))


# ---------------- MARKET BREADTH (for the "read" headline, fresh highs / lows, last sessions) ----------------
BREADTH_LIQ_CR = 1      # stock counted in breadth if its 20-day average turnover is at least this (Rs Cr)
READ_NAMES = [("strength", "Broad strength"), ("healthy", "Healthy, improving"), ("mixed", "Mixed"),
              ("soft", "Soft"), ("weak", "Broad weakness")]


def read_of(p50, net1m):
    """One word for the day: share of stocks above their 50-day average + net new 1-month highs."""
    if p50 is None:
        return None
    if p50 >= 60 and (net1m or 0) > 0:
        return "strength"
    if p50 >= 50 and (net1m or 0) >= 0:
        return "healthy"
    if p50 >= 40:
        return "mixed"
    if p50 >= 30:
        return "soft"
    return "weak"


def market_breadth():
    if _FRAMES is None:
        DIAG["mkt"] = "no price history"
        return None
    import pandas as pd
    days, C, P, AC, AH, AL, T = _FRAMES
    if len(days) < 60:
        DIAG["mkt"] = f"only {len(days)} days of data"
        return None
    liquid = T.iloc[-20:].mean() >= BREADTH_LIQ_CR
    cols = [s for s in AC.columns if liquid.get(s, False) and AC[s].iloc[-60:].notna().sum() >= 40]
    A, H, L = AC[cols], AH[cols], AL[cols]
    valid = A.notna()
    sma50 = A.rolling(50, min_periods=40).mean()
    above = (A > sma50) & sma50.notna()
    p50 = (above.sum(axis=1) / sma50.notna().sum(axis=1).clip(lower=1) * 100).where(sma50.notna().sum(axis=1) > 50)

    def fresh(win, minp):
        ph = H.shift(1).rolling(win, min_periods=minp).max()
        pl = L.shift(1).rolling(win, min_periods=minp).min()
        hi = ((H > ph) & ph.notna()).sum(axis=1)
        lo = ((L < pl) & pl.notna()).sum(axis=1)
        ok = ph.notna().sum(axis=1) > 50
        return hi.where(ok), lo.where(ok)

    h1, l1 = fresh(21, 15)
    h6, l6 = fresh(126, 100)
    h52, l52 = fresh(250, 200)
    r20 = A / A.shift(20) - 1
    thrust = ((r20 >= 0.25).sum(axis=1) - (r20 <= -0.25).sum(axis=1)).where(r20.notna().sum(axis=1) > 50)

    def lst(s, nd=0):
        return [None if pd.isna(v) else (round(float(v), nd) if nd else int(v)) for v in s]

    out = {"dates": [pd.Timestamp(d).strftime("%d/%m/%y") for d in days],
           "p50": lst(p50, 1), "n1": lst(h1 - l1), "n6": lst(h6 - l6), "n52": lst(h52 - l52),
           "thrust": lst(thrust), "n": len(cols)}
    out["read"] = [read_of(p, n) for p, n in zip(out["p50"], out["n1"])]

    def last(s, k=1):
        v = s.iloc[-k] if len(s) >= k else None
        return None if v is None or pd.isna(v) else int(v)

    out["today"] = {"p50": out["p50"][-1], "h1": last(h1), "l1": last(l1), "h6": last(h6), "l6": last(l6),
                    "h52": last(h52), "l52": last(l52)}
    out["yday"] = {"n1": out["n1"][-2] if len(out["n1"]) > 1 else None,
                   "n6": out["n6"][-2] if len(out["n6"]) > 1 else None,
                   "n52": out["n52"][-2] if len(out["n52"]) > 1 else None}
    DIAG["mkt"] = f"{len(cols)} stocks, {len(days)} days"
    return out


# ---------------- APNE GROUPS: jin sector ka NSE index nahi hai (jaise Textiles) ----------------
# NSE ki stock list (Nifty Total Market) me har stock ki "Industry" likhi hoti hai.
# Usi se group banate hain aur uske stocks ka average 1D/1W/1M/1Y nikalte hain.
# Naya group chahiye to yahan ek line jodo: ("Page par naam", ["NSE INDUSTRY KA NAAM"])
CUSTOM_GROUPS = [
    ("Textiles", ["TEXTILES"]),
    ("Capital Goods", ["CAPITAL GOODS"]),
    ("Construction", ["CONSTRUCTION"]),
    ("Consumer Services", ["CONSUMER SERVICES"]),
    ("Power", ["POWER"]),
    ("Telecom", ["TELECOMMUNICATION"]),
    ("Paper & Forest", ["FOREST MATERIALS"]),
]
IND_CACHE = os.path.join("data", "industry.json")
IND_FILES = ["ind_niftytotalmarket_list.csv", "ind_nifty500list.csv", "ind_niftymicrocap250_list.csv"]


def load_industry(sess):
    """{SYMBOL: INDUSTRY} NSE ki index stock-list files se (7 din cache)"""
    cache = _read_json(IND_CACHE, {})
    today = datetime.now(IST).date()
    if cache.get("map") and cache.get("checked"):
        if (today - datetime.strptime(cache["checked"], "%Y-%m-%d").date()).days < 7:
            return cache["map"]
    out = {}
    for fn in IND_FILES:
        for host in CONST_HOSTS:
            t = _get_text(sess, host + fn, must="Symbol")
            time.sleep(0.15)
            if not t:
                continue
            rows = list(csv.DictReader(t.splitlines()))
            keys = rows[0].keys() if rows else []
            sc = next((k for k in keys if k and k.strip().lower() == "symbol"), None)
            ic = next((k for k in keys if k and "industry" in k.strip().lower()), None)
            if sc and ic:
                for r in rows:
                    sym, ind = (r.get(sc) or "").strip().upper(), (r.get(ic) or "").strip().upper()
                    if sym and ind:
                        out.setdefault(sym, ind)
                break
    if len(out) > 100:
        os.makedirs(os.path.dirname(IND_CACHE), exist_ok=True)
        with open(IND_CACHE, "w", encoding="utf-8") as f:
            json.dump({"checked": today.isoformat(), "map": out}, f)
        return out
    return cache.get("map") or {}


def add_custom_groups(sectors):
    if _FRAMES is None:
        DIAG["grp"] = "no bhavcopy history"
        return
    sess = requests.Session()
    sess.headers.update(ARCH_HEADERS)
    ind = load_industry(sess)
    if not ind:
        DIAG["grp"] = "NSE industry list not found"
        return
    days, C, P, AC = _FRAMES[:4]
    have = {s["name"].upper() for s in sectors}
    made = []
    for name, inds in CUSTOM_GROUPS:
        if name.upper() in have:
            continue        # NSE ka index pehle se hai
        syms = [x for x, i in ind.items() if i in inds and x in AC.columns]
        if len(syms) < 5:
            continue
        ret = AC[syms].pct_change(fill_method=None).clip(-0.5, 0.5)
        avg = ret.mean(axis=1, skipna=True).fillna(0)
        idx = (1 + avg).cumprod() * 1000
        last = float(idx.iloc[-1])
        win = idx.iloc[-250:]

        def back(n):
            return (last / float(idx.iloc[-1 - n]) - 1) * 100 if len(idx) > n else None

        today = C[syms].iloc[-1] / P[syms].iloc[-1] - 1
        row = make_row(name, last, float(win.max()), float(win.min()), r1w=back(5), r1m=back(21),
                       r1y=back(250) if len(idx) > 250 else None, chg=float(avg.iloc[-1]) * 100,
                       adv=int((today > 0).sum()), dec=int((today < 0).sum()))
        row.update({"key": name.upper() + " (GROUP)", "syms": syms, "custom": True})
        sectors.append(row)
        made.append(f"{name} {len(syms)}")
    DIAG["grp"] = (", ".join(made) or "none") + f" (data {days[-1]:%d %b})"
    print("Apne groups:", DIAG["grp"])



# ---------------- Milte-julte sectors ----------------
# Ek parivaar ke sectors me se sirf sabse upar wala Top 7 me aata hai
FAMILY = {
    "health": ["healthcare", "midsmall healthcare", "pharma", "hospitals"],
    "capmkt": ["capital markets", "midsmall financial services"],
    "bank": ["bank", "private bank", "psu bank", "financial services"],
    "realty": ["realty", "real estate", "reits & realty", "housing", "core housing"],
    "consumption": ["india consumption", "midsmall india consumption", "non-cyclical consumer", "fmcg",
                    "india new age consumption"],
    "it": ["it", "midsmall it & telecom", "india digital", "india internet"],
    "infra": ["infrastructure", "india infrastructure & logistics"],
    "auto": ["auto", "ev & new age automotive", "mobility", "transportation & logistics"],
    "psu": ["pse", "cpse", "india railways psu"],
    "energy": ["energy", "oil & gas", "power"],
    "metal": ["metal", "commodities"],
}


def family_of(name):
    n = name.lower().strip()
    for fam, names in FAMILY.items():
        if n in names:
            return fam
    return None


# ---------------- Score ----------------
def pct_rank(vals):
    """0-100 rank; barabar values ko barabar rank"""
    idx = [i for i, v in enumerate(vals) if v is not None]
    out = [None] * len(vals)
    n = len(idx)
    srt = sorted(idx, key=lambda i: vals[i])
    pos = 0
    while pos < n:
        end = pos
        while end + 1 < n and vals[srt[end + 1]] == vals[srt[pos]]:
            end += 1
        rank = 100.0 if n == 1 else (pos + end) / 2 * 100.0 / (n - 1)
        for k in range(pos, end + 1):
            out[srt[k]] = rank
        pos = end + 1
    return out


def score_all(sectors):
    """Score = 20% stocks 52W high ke paas (% me) + 15% stocks 52W high ke paas (ginti) + 25% 1W
    + 15% A/D (aaj kitne % stock upar) + 15% 1D + 10% 1M   (sab baaki sectors ke mukable rank)"""
    for s in sectors:
        s["from_hi"] = (s["hi"] - s["last"]) / s["hi"] * 100
        s.setdefault("near", None)
        s.setdefault("total", None)
        s["near_pct"] = s["near"] / s["total"] * 100 if s["total"] else None
        a, d = s.get("adv"), s.get("dec")
        s["ad_pct"] = a / (a + d) * 100 if a is not None and d is not None and (a + d) > 0 else None
    pnear = pct_rank([s["near_pct"] for s in sectors])
    pcount = pct_rank([s["near"] if s["total"] else None for s in sectors])   # ginti: bade sector peeche na rahein
    pad = pct_rank([s["ad_pct"] for s in sectors])
    p1w = pct_rank([s["r1w"] for s in sectors])
    p1d = pct_rank([s["chg"] for s in sectors])
    p1m = pct_rank([s["r1m"] for s in sectors])
    for i, s in enumerate(sectors):
        parts = [(0.20, pnear[i]), (0.15, pcount[i]), (0.25, p1w[i]), (0.15, pad[i]), (0.15, p1d[i]), (0.10, p1m[i])]
        parts = [(w, v) for w, v in parts if v is not None]
        s["score"] = round(sum(w * v for w, v in parts) / sum(w for w, _ in parts)) if parts else 0
    sectors.sort(key=lambda s: (-s["score"], -(s["near_pct"] or 0), -(s["near"] or 0), -(s["r1w"] or -99)))
    sr, used = 0, {}
    for i, s in enumerate(sectors, 1):
        s["rank"] = i
        s["swing"] = swing_ok(s["key"])
        s["srank"], s["dup_of"] = None, None
        if not s["swing"]:
            continue
        fam = family_of(s["name"])
        if fam and fam in used:
            s["dup_of"] = used[fam]      # isi parivaar ka upar wala sector pehle hi Top list me hai
            continue
        sr += 1
        s["srank"] = sr
        if fam:
            used[fam] = s["name"]
    return sectors


# ---------------- History (rank change + streak) ----------------
def load_hist():
    if not os.path.exists(HIST_FILE):
        return []
    with open(HIST_FILE, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_hist(rows, sectors, date, broad=()):
    rows = [r for r in rows if r["date"] != date]
    rows += [{"date": date, "sector": s["key"], "rank": s["rank"], "score": s["score"],
              "srank": s["srank"] or "", "last": s["last"]} for s in sectors]
    rows += [{"date": date, "sector": b["key"], "rank": "", "score": "", "srank": "",
              "last": b["last"]} for b in broad]
    keep = set(sorted({r["date"] for r in rows})[-150:])
    rows = [r for r in rows if r["date"] in keep]
    os.makedirs(os.path.dirname(HIST_FILE), exist_ok=True)
    with open(HIST_FILE, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["date", "sector", "rank", "score", "srank", "last"],
                           extrasaction="ignore", restval="")
        w.writeheader()
        w.writerows(rows)


def add_history_info(sectors, hist, date):
    past = sorted({r["date"] for r in hist if r["date"] < date}, reverse=True)
    by_date = {}
    for r in hist:
        by_date.setdefault(r["date"], {})[r["sector"]] = r
    prev = by_date.get(past[0], {}) if past else {}
    for s in sectors:
        p = prev.get(s["key"])
        s["prev_rank"] = int(p["rank"]) if p and p.get("rank") else None
        streak = 0
        if s["srank"] and s["srank"] <= TOP_N:
            streak = 1
            for d in past:
                r = by_date[d].get(s["key"])
                if r and r.get("srank") and int(r["srank"]) <= TOP_N:
                    streak += 1
                else:
                    break
        s["streak"] = streak
    return bool(past)


# ---------------- WEEKLY SETUPS (O'Neil weekly momentum scan - aapke 6 rules) ----------------
WK_TIGHT = 4.5        # max weekly close-to-close change, %
WK_TIGHT_N = 2        # kitne tight hafte chahiye
WK_EMA_MAX = 15.0     # 10-week EMA se zyada se zyada % upar
WK_EMA_MIN = -100     # 10-week EMA se kam se kam % (-100 = koi neeche ki limit nahi)
WK_VOL_DRY = 1.00     # pichhle hafton ka volume / 10-week average volume
DAILY_20DMA = 3.00    # 20-day moving average se max % doori (upar ya neeche)
ABOVE_52WL = 50.0     # 52-week low se kam se kam % upar
MIN_TURNOVER = 10     # 20 din ka average turnover, crore
SALES_GROWTH = 25.0   # fundamental pass ke liye min sales growth %
WK_MAX = 500          # rules poore karne wale saare stock dikhte hain (koi limit nahi)


def load_52w_hl(sess, d):
    """NSE ki 52 week high/low report: {SYMBOL: (52W high, 52W low)}"""
    for host in ARCH_HOSTS:
        t = _get_text(sess, f"{host}/content/CM_52_wk_High_low_{d:%d%m%Y}.csv", must="SYMBOL")
        if not t:
            continue
        lines = t.splitlines()
        start = next((i for i, l in enumerate(lines) if l.strip().strip('"').upper().startswith("SYMBOL")), None)
        if start is None:
            continue
        out = {}
        for r in csv.reader(lines[start + 1:]):
            if len(r) < 6:
                continue
            if r[1].strip() not in ("EQ", "BE", "BZ"):
                continue
            hi, lo = num(r[2].strip()), num(r[4].strip())
            if hi and lo:
                out[r[0].strip().upper()] = (hi, lo)
        if out:
            return out
    return None


def load_fundamentals():
    """fundamentals.csv (Screener.in se): {SYMBOL: {sales, pat, trigger}}. File na ho to None."""
    for path in ("fundamentals.csv", os.path.join("data", "fundamentals.csv")):
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8-sig") as fh:
                rd = csv.DictReader(fh)
                out = {}
                for r in rd:
                    r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
                    sym = (r.get("symbol") or "").upper()
                    if not sym:
                        continue
                    sales = num(r.get("sales_growth") or r.get("sales") or "")
                    pat = num(r.get("pat_growth") or r.get("pat") or r.get("profit_growth") or "")
                    out[sym] = {"sales": sales, "pat": pat, "trigger": r.get("trigger") or r.get("news") or ""}
                return out
        except Exception:
            return None
    return None


def weekly_setups(sectors, groups=None):
    """O'Neil weekly momentum scan: 6 technical filter, NSE ke saare stock"""
    if _FRAMES is None:
        DIAG["weekly"] = "no price history"
        return None
    import pandas as pd
    days, C, P, AC, AH, AL, T = _FRAMES
    if len(days) < 60:
        DIAG["weekly"] = "not enough data - " + str(len(days)) + " days"
        return None
    ind = (_read_json(IND_CACHE, {}) or {}).get("map") or {}
    eq, yind = set(), {}
    try:
        with open(os.path.join("data", "swing", "equity_list.csv"), encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if (r.get("series") or "").strip() in ("EQ", "BE", "BZ"):
                    eq.add((r.get("symbol") or "").strip().upper())
    except Exception:
        eq = set()
    try:
        with open(os.path.join("data", "swing", "company_details.csv"), encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("yindustry"):
                    yind[r["symbol"].strip().upper()] = r["yindustry"].strip()
    except Exception:
        yind = {}
    universe = sorted((set(ind) | eq) & set(AC.columns))
    sec_of = {}
    if groups:      # Top 7 momentum groups (swing dashboard) ke stocks pehle
        for i, g in enumerate(groups, 1):
            for x in g.get("stocks") or []:
                sec_of.setdefault(x["s"], (i, g["name"]))
    else:
        for sec in sorted([x for x in sectors if x.get("srank") and x["srank"] <= TOP_N], key=lambda x: x["srank"]):
            for sym in sec.get("syms") or []:
                sec_of.setdefault(sym, (sec["srank"], sec["name"]))

    def label(sym):
        if sym in sec_of:
            return sec_of[sym][1]
        return ind[sym].title() if ind.get(sym) else (yind.get(sym) or "")

    # 52W high/low: NSE ki report (mile to), warna pichhle 250 din ke close se
    w52, w52_src = None, "250 din ke close se"
    try:
        sess = requests.Session()
        sess.headers.update(ARCH_HEADERS)
        for back in range(0, 4):
            w52 = load_52w_hl(sess, days[-1] - timedelta(days=back))
            if w52:
                w52_src = "NSE 52W report"
                break
    except Exception:
        w52 = None
    # weekly data: Friday ko khatam hone wale hafte (hafte ka aakhri close, volume ka total)
    tix = pd.to_datetime(pd.Index(days))
    V = (T * 1e7 / AC).where(AC > 0)                  # volume = turnover / price
    wc = AC.set_axis(tix).resample("W-FRI").last()
    wv = V.set_axis(tix).resample("W-FRI").sum(min_count=1)
    wchg = (wc / wc.shift(1) - 1) * 100
    ema10 = wc.ewm(span=10, adjust=False).mean()
    c = AC.iloc[-1]
    rawc = C.iloc[-1]
    sma20 = AC.iloc[-20:].mean()
    t20 = T.iloc[-20:].mean()
    hi250, lo250 = AC.iloc[-250:].max(), AC.iloc[-250:].min()
    nlen = AC.notna().sum()
    last_wchg = wchg.iloc[-WK_TIGHT_N:]
    wk_ema = (wc.iloc[-1] / ema10.iloc[-1] - 1) * 100
    vol_ratio = wv.iloc[-WK_TIGHT_N:].mean() / wv.iloc[-10:].mean()

    def f(x):
        try:
            y = float(x)
            return None if y != y else y
        except (TypeError, ValueError):
            return None

    names = [f"Liquidity {MIN_TURNOVER}Cr+", "Tight weeks", "10-week EMA par rest", "Weekly volume dry",
             "Daily 20 DMA ke paas", f"52WL se {ABOVE_52WL:g}%+ upar"]
    funnel = {"Shuru (saare stock)": 0}
    for n in names:
        funnel[n] = 0
    res = []
    for sym in universe:
        try:
            if nlen[sym] < 60 or f(c[sym]) is None:
                continue
            funnel["Shuru (saare stock)"] += 1
            if w52 and sym in w52:
                h52, l52 = w52[sym]
                ratio = f(c[sym]) / f(rawc[sym]) if f(rawc[sym]) else 1.0
                h52, l52 = h52 * ratio, l52 * ratio
            else:
                h52, l52 = f(hi250[sym]), f(lo250[sym])
            tw = last_wchg[sym]
            dma = (c[sym] / sma20[sym] - 1) * 100 if f(sma20[sym]) else None
            checks = [
                (f(t20[sym]) or 0) >= MIN_TURNOVER,
                tw.notna().all() and bool((tw.abs() <= WK_TIGHT).all()),
                f(wk_ema[sym]) is not None and WK_EMA_MIN <= wk_ema[sym] <= WK_EMA_MAX,
                f(vol_ratio[sym]) is not None and vol_ratio[sym] <= WK_VOL_DRY,
                dma is not None and abs(dma) <= DAILY_20DMA,
                bool(l52) and c[sym] >= l52 * (1 + ABOVE_52WL / 100),
            ]
            okk = True
            for n, ok_ in zip(names, checks):
                if not ok_:
                    okk = False
                    break
                funnel[n] += 1
            if not okk:
                continue
            res.append({"s": sym, "c": round(float(rawc[sym]), 2), "dma": round(dma, 2),
                        "ema": round(float(wk_ema[sym]), 2),
                        "fh": round((c[sym] / h52 - 1) * 100, 2) if h52 else None,
                        "fl": round((c[sym] / l52 - 1) * 100, 2) if l52 else None,
                        "vr": round(float(vol_ratio[sym]), 2), "turn": round(float(t20[sym]), 1),
                        "sec": label(sym), "k": sec_of.get(sym, (99,))[0]})
        except Exception:
            continue
    # pehle Top sector wale stock (sector rank ke kram me), phir baaki; har group me 20DMA ke sabse paas wale pehle
    res.sort(key=lambda x: (x["k"], abs(x["dma"])))
    fund = load_fundamentals()
    fpass = []
    if fund is not None:
        for x in res:
            fd = fund.get(x["s"])
            if fd:
                x["sales"], x["pat"], x["trigger"] = fd["sales"], fd["pat"], fd["trigger"]
                if fd["sales"] is not None and fd["sales"] >= SALES_GROWTH and (fd["pat"] is None or fd["pat"] >= fd["sales"]):
                    fpass.append(x)
    # purani CSV file (pehle page se download hoti thi) ab nahi chahiye - ho to hata do
    try:
        old_csv = os.path.join(OUT_DIR, "oneill_result.csv")
        if os.path.exists(old_csv):
            os.remove(old_csv)
    except Exception:
        pass
    DIAG["weekly"] = (f"{len(res)} stocks (checked {funnel['Shuru (saare stock)']}, 52W {'NSE report' if w52_src == 'NSE 52W report' else 'from 250-day closes'}, "
                      f"fundamentals {'found' if fund is not None else 'not found'})")
    return {"rows": res[:WK_MAX], "n": len(res), "date": days[-1], "ndays": len(days), "funnel": funnel,
            "w52": w52_src, "fund": fund is not None, "fpass": fpass}


def tv_url(sym):
    """TradingView chart ka link: NSE:SYMBOL ('-' ko TradingView '_' likhta hai, jaise BAJAJ_AUTO; '&' waisa hi, jaise M&M)"""
    return "https://www.tradingview.com/chart/?symbol=" + quote("NSE:" + str(sym).replace("-", "_"), safe="")


# ---------------- Top 7 = Swing trading dashboard wale tarike ke upar ke 7 groups ----------------
# swing_dashboard.py har run me upar ke 7 momentum groups data/swing/top_groups.json me likhta hai.
# Yahi Top 7 is page par dikhte hain. File na mile / purani ho to NSE index wala Top 7 dikhega.
TOP_GROUPS_FILE = os.path.join("data", "swing", "top_groups.json")


def load_top_groups(date_iso):
    """swing_dashboard.py ke Top 7 momentum groups (agar data 5 din se purana nahi)"""
    tg = _read_json(TOP_GROUPS_FILE, None)
    try:
        gd = datetime.strptime(tg["data_date"], "%Y-%m-%d").date()
        sd = datetime.strptime(date_iso, "%Y-%m-%d").date()
        if not tg["groups"] or abs((sd - gd).days) > 5:
            return None
        for g in tg["groups"]:
            st = g.get("stocks") or []
            g["near"] = sum(1 for x in st if x.get("fh") is not None and x["fh"] <= NEAR_HIGH)
    except Exception:
        return None
    return tg


# ---------------- HTML page (English, "ledger" look) ----------------
APP_NAME = "Sector Desk"
APP_URL_ACTIONS = "https://github.com/kaindalmanish55-debug/Market-Dashboard/actions/workflows/daily.yml"
SITE_URL = "https://kaindalmanish55-debug.github.io/Market-Dashboard/"
LOCAL = not os.environ.get("GITHUB_ACTIONS")      # True = running on your own computer (Sector Desk app)


def e(x):
    return html.escape(str(x), quote=True)


def pct(v, signed=True):
    if v is None:
        return "–"
    return f"{v:+.1f}%" if signed else f"{v:.1f}%"


def tone(v):
    if v is None:
        return ""
    return "up" if v > 0 else ("dn" if v < 0 else "")


def move_tag(s, have_past):
    if not have_past:
        return ""
    if s["prev_rank"] is None:
        return '<span class="mv new">New</span>'
    d = s["prev_rank"] - s["rank"]
    if d > 0:
        return f'<span class="mv up">▲{d} <small>(was {s["prev_rank"]})</small></span>'
    if d < 0:
        return f'<span class="mv dn">▼{-d} <small>(was {s["prev_rank"]})</small></span>'
    return ""


def dup_tag(s, cutoff):
    if s.get("dup_of") and s["rank"] < cutoff:
        return '<span class="ex">like ' + e(s["dup_of"]) + '</span>'
    return ""


def near_txt(s):
    return f'{s["near"]}/{s["total"]}' if s.get("total") else "–"


def ordinal(n):
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def streak_text(s, have_past):
    if not have_past:
        return ""
    if s["streak"] <= 1:
        return f"New in the Top {TOP_N} today"
    return f'{ordinal(s["streak"])} day in the Top {TOP_N}'


def sec_head(sid, title, desc=""):
    return (f'<div class="sh"><h2>{title}</h2><button class="hide" type="button" data-hide="{sid}" '
            f'aria-label="Hide this section">Hide ×</button></div>' + (f'<p class="desc">{desc}</p>' if desc else ""))


def flow_section(flow):
    if not flow:
        return ('<section class="sec" id="flow">' + sec_head("flow", "Where the money is flowing")
                + '<p class="empty">Money-flow data did not come today. See the data check at the bottom.</p></section>')
    win, early = flow["win"], flow.get("early")
    names = {"nf20": "20-day net money", "m1": "1-month return", "nf5": "5-day net money",
             "w1": "1-week return", "above": "share of stocks above the 20-day average", "share_chg": "rising share of money"}
    why = ", ".join(names[t] for t, _, _ in FLOW_TESTS if t in win["best"])

    def sp(v):
        return "–" if v is None else f"{v:+.0f}%"

    rows = [("Points", lambda sg: f'<b>{sg["pts"]}</b> <small>/ {FLOW_MAX}</small>', None),
            ("Net money, 20 days", lambda sg: sp(sg.get("nf20")), "nf20"),
            ("Net money, 5 days", lambda sg: sp(sg.get("nf5")), "nf5"),
            ("1-month return", lambda sg: pct(sg.get("m1")), "m1"),
            ("1-week return", lambda sg: pct(sg.get("w1")), "w1"),
            ("Above 20-day average", lambda sg: pct(sg.get("above"), False), "above"),
            ("Share of money, 5 days", lambda sg: pct(sg.get("share"), False), None),
            ("Change in share", lambda sg: "–" if sg.get("share_chg") is None else f'{sg["share_chg"]:+.1f} pts', "share_chg"),
            ("Trend, 10 &amp; 20 days", lambda sg: {"Up": "Up", "Down": "Down", "Mixed": "Mixed"}.get(sg.get("trend"), "–"), None),
            ("Liquid stocks", lambda sg: str(sg["count"]), None)]
    key_of = {"nf20": "nf20", "nf5": "nf5", "m1": "m1", "w1": "w1", "share_chg": "share_chg"}
    head = "".join(f'<th class="c{" win" if sg is win else ""}">{e(sg["name"])}'
                   + ('<span class="lead">Leading</span>' if sg is win else "") + '</th>' for sg in flow["segs"])
    body = ""
    for label, fn, test in rows:
        tds = ""
        for sg in flow["segs"]:
            v = fn(sg)
            cls = tone(sg.get(key_of[test])) if test in key_of else ""
            best = " best" if test and test in sg["best"] else ""
            tds += f'<td class="c{" win" if sg is win else ""}{best} {cls}">{v}</td>'
        body += f'<tr><th scope="row">{label}</th>{tds}</tr>'
    early_txt = ""
    if early and early is not win and (early.get("nf5") or 0) > 0:
        early_txt = (f' Over the last 5 days the most new money went into <b>{e(early["name"].lower())}s</b> '
                     f'(net {early["nf5"]:+.0f}%), an early sign worth watching for a week or two.')
    return f"""<section class="sec" id="flow">
{sec_head("flow", "Where the money is flowing")}
<p class="lede sm">Money is moving into <b>{e(win["name"].lower())}s</b>, which scored {win["pts"]} of {FLOW_MAX} points{(". Best on " + e(why.replace(", ", "; "))) if why else ""}.{early_txt}</p>
<div class="scroll"><table class="flowt"><thead><tr><th></th>{head}</tr></thead><tbody>{body}</tbody></table></div>
<p class="fine">Liquid stocks only (20-day average turnover ₹{FLOW_LIQ_CR} Cr+). Large = Nifty 100, Mid = Midcap 150, Small = Smallcap 250, Micro = Microcap 250. Net money = value traded on up-closes minus value on down-closes, as a share of all value traded. Each test gives 3, 2, 1, 0 points; the 20-day and 1-month tests count double. Underlined cells were best on that test.</p>
</section>"""


NO_SWING = [("Financial", "financial"), ("Banks", "bank"), ("Pharma", "pharma"),
            ("Textile", "textile"), ("Infra", "infra")]


def noswing_section(top):
    chips = "".join(f'<li>{e(n)}</li>' for n, _ in NO_SWING)
    hit = [s["name"] for s in top if any(k in s["name"].lower() for _, k in NO_SWING)]
    note = (f'<p class="desc">In today\'s Top {TOP_N}: <b>{e(", ".join(hit))}</b>. Weekly-timeframe trades only there.</p>'
            if hit else "")
    return (f'<section class="sec" id="weeklyonly">' + sec_head("weeklyonly", "Weekly-only sectors",
            "No daily swing trades in these sectors, only weekly-timeframe trades.")
            + f'<ul class="chips">{chips}</ul>{note}</section>')


def weekly_section(ws):
    if not ws:
        return ('<section class="sec" id="weekly">' + sec_head("weekly", "Weekly setups")
                + '<p class="empty">The weekly scan did not run today (no data). See the data check at the bottom.</p></section>')
    rows = ws["rows"]
    d = ws["date"].strftime("%d %b %Y") if hasattr(ws["date"], "strftime") else str(ws["date"])

    def lst(rs):
        if not rs:
            return '<p class="empty">None today.</p>'
        return '<ol class="wl">' + "".join(
            '<li><a class="tv" href="' + e(tv_url(x["s"])) + '" target="_blank" rel="noopener"><b>' + e(x["s"]) + '</b></a><small>' + e(x["sec"] or "–")
            + ('' if x["k"] == 99 else f' · <span class="nw top">Top {TOP_N}</span>') + '</small></li>' for x in rs) + '</ol>'

    tv = ", ".join(x["s"] for x in rows)
    out = (f'<section class="sec" id="weekly">' + sec_head("weekly", f"Weekly setups <span class=\"cnt\">{ws['n']}</span>",
           f"Data to {e(d)}. Stocks from the Top {TOP_N} sectors come first. Tap a name to open its chart in TradingView.")
           + lst(rows)
           + f'<p class="tvl"><button class="pill" type="button" data-copy="{e(tv)}">Copy for TradingView</button> <span class="cpok" aria-live="polite"></span></p>')
    if ws.get("fund"):
        fp = ws["fpass"]
        out += f'<h3 class="h3">Fundamental pass <span class="cnt">{len(fp)}</span></h3>' + lst(fp)
    out += '</section>'
    return out


def strong_section(top):
    if not any("stocks" in s for s in top):
        return '<p class="empty">Stock data did not come today. See the data check at the bottom.</p>', ""
    blocks, syms = [], []
    for i, s in enumerate(top, 1):
        st = [x for x in s.get("stocks", []) if x["turn"] is None or x["turn"] >= LIQ_CR]
        st.sort(key=lambda x: -(x["w1"] if x["w1"] is not None else -999))
        st = st[:STRONG_MAX]
        for x in st:
            if x["s"] not in syms:
                syms.append(x["s"])
        if "stocks" not in s:
            body = '<p class="empty">Stock list not found for this sector.</p>'
        elif not st:
            body = f'<p class="empty">No liquid stock within {LIST_NEAR}% of its 52-week high.</p>'
        else:
            trs = "".join('<tr><td class="sym">' + e(x["s"]) + '</td>'
                          f'<td class="r {tone(x["d1"])}">{pct(x["d1"])}</td>'
                          f'<td class="r {tone(x["w1"])}">{pct(x["w1"])}</td>'
                          f'<td class="r">{pct(-x["fh"]) if x["fh"] >= 0.05 else "0.0%"}</td>'
                          f'<td class="r">{"–" if x["turn"] is None else format(x["turn"], ",.0f")}</td></tr>' for x in st)
            body = ('<table class="mini"><thead><tr><th>Stock</th><th class="r">1D</th><th class="r">1W</th>'
                    '<th class="r">From high</th><th class="r">₹ Cr</th></tr></thead><tbody>' + trs + '</tbody></table>')
        blocks.append(f'<div class="sb"><h3><span class="rk">{i}</span>{e(s["name"])}</h3>{body}</div>')
    return '<div class="sbs">' + "".join(blocks) + '</div>', ", ".join(syms)


SUPPORT_TXT = {"strong": "most of the group is in an uptrend", "some": "part of the group is in an uptrend",
               "thin": "only the leaders are moving"}


def group_move(g, have_past=True):
    k, r = g.get("kal"), g.get("today_rank") or g["rank"]
    if k is None:
        return ""
    d = k - r
    if d > 0:
        return f'<span class="mv up">▲{d} <small>(was {k})</small></span>'
    if d < 0:
        return f'<span class="mv dn">▼{-d} <small>(was {k})</small></span>'
    return ""


def group_weeks(g):
    w = g.get("weeks") or 1
    if w >= 3:
        return f"3+ weeks in the Top {TOP_N}"
    if w == 2:
        return f"2nd week in the Top {TOP_N}"
    return f"New in the Top {TOP_N} this week"


def build_html(sectors, broad, date, source, have_past, flow=None, ws=None, tg=None, mkt=None):
    top = [s for s in sectors if s.get("srank") and s["srank"] <= TOP_N]
    cutoff = max((s["rank"] for s in top), default=0)
    d_obj = datetime.strptime(date, "%Y-%m-%d")
    now = datetime.now(IST)
    groups = tg["groups"][:TOP_N] if tg else []
    if groups:
        cutoff = 0
        names = ", ".join(g["name"] for g in groups)
        strong_html, strong_syms = strong_section(
            [{"name": g["name"], "stocks": [x for x in g.get("stocks") or [] if x.get("fh") is not None and x["fh"] <= LIST_NEAR]}
             for g in groups])
        top_for_nosw = [{"name": g["name"]} for g in groups]
    else:
        names = ", ".join(s["name"] for s in top)
        strong_html, strong_syms = strong_section(top)
        top_for_nosw = top
    gdate_txt = ""
    if groups and tg.get("data_date") and tg["data_date"] != date:
        gdate_txt = " · Top " + str(TOP_N) + " data " + datetime.strptime(tg["data_date"], "%Y-%m-%d").strftime("%d/%m/%y")
    live = (now.weekday() < 5 and 9 * 60 + 15 <= now.hour * 60 + now.minute < 15 * 60 + 30
            and str(date) == now.strftime("%Y-%m-%d"))

    # ---- index strip
    strip = "".join(f'<span class="ix">{e(b["name"])} <b class="{tone(b["chg"])}">{pct(b["chg"], True).replace("+-", "-")}</b> today</span>'
                    for b in broad)

    # ---- the read (headline)
    read_html = ""
    if mkt and mkt["today"]["p50"] is not None:
        t = mkt["today"]
        rd = mkt["read"][-1]
        rname = dict(READ_NAMES).get(rd, "")
        lead_bits = ""
        if groups:
            follow = " and ".join(e(g["name"]) for g in groups[1:3])
            lead_bits = f' {e(groups[0]["name"])} leads the sector table' + (f'; {follow} follow.' if follow else '.')
        elif top:
            lead = top[0]
            st = f' for the {ordinal(lead["streak"])} day' if have_past and lead.get("streak", 0) > 1 else ""
            follow = " and ".join(e(s["name"]) for s in top[1:3])
            lead_bits = f' {e(lead["name"])} leads the sector table{st}' + (f'; {follow} follow.' if follow else '.')
        n50 = next((b for b in broad if b["name"] == "Nifty 50"), None)
        n50_txt = ""
        if n50 and n50.get("hi"):
            under = (n50["hi"] - n50["last"]) / n50["hi"] * 100
            n50_txt = (" The Nifty 50 is at its one-year high." if under < 0.05
                       else f" The Nifty 50 is {under:.1f}% under its one-year high.")
        p = t["p50"]
        read_html = f"""<section class="sec read" id="read">
<div class="sh"><p class="kick k-{rd}">{e(rname)}</p><button class="hide" type="button" data-hide="read" aria-label="Hide this section">Hide ×</button></div>
<p class="lede">{p:.0f}% of stocks sit above their 50-day average. {t["h1"]} stocks hit a one-month high against {t["l1"]} one-month lows, and {t["h6"]} reached six-month highs against {t["l6"]} lows.{lead_bits}{n50_txt}</p>
</section>"""

    # ---- top 7
    top_rows = ""
    for i, s in enumerate(top, 1):
        meta = (f'<span><b>{near_txt(s)}</b> stocks near 52W high</span>'
                f'<span>1D <b class="{tone(s["chg"])}">{pct(s["chg"])}</b></span>'
                f'<span>1W <b class="{tone(s["r1w"])}">{pct(s["r1w"])}</b></span>'
                f'<span>1M <b class="{tone(s["r1m"])}">{pct(s["r1m"])}</b></span>'
                + ('<span>Index at its 52W high</span>' if (s.get("from_hi") or 0) < 0.05
                   else f'<span>Index {pct(s["from_hi"], False)} under its 52W high</span>'))
        stk = streak_text(s, have_past)
        top_rows += f"""<li>
  <span class="rk">{i}</span>
  <div class="tb"><div class="tn"><b>{e(s["name"])}</b>{move_tag(s, have_past)}{f'<span class="streak">{e(stk)}</span>' if stk else ''}</div>
  <div class="tm">{meta}</div></div>
  <div class="ts"><span class="bar"><i style="width:{s["score"]}%"></i></span><b>{s["score"]}</b></div>
</li>"""

    if groups:
        z = lambda v: 0.0 if v is not None and abs(v) < 0.05 else v
        top_rows = ""
        for i, g in enumerate(groups, 1):
            d1, w1, m1 = z(g.get("d1")), z(g.get("w1")), z(g.get("m1"))
            rd = int(g.get("ready") or 0)
            sup = g.get("support") or ""
            meta = (f'<span><b>{g["leaders"]}/{g["n"]}</b> momentum leaders</span>'
                    f'<span><b>{g.get("near", 0)}/{g["n"]}</b> near 52W high</span>'
                    + (f'<span><b>{rd}</b> in a setup (tight or pullback)</span>' if rd else '<span>No leader in a setup yet</span>')
                    + f'<span>1D <b class="{tone(d1)}">{pct(d1)}</b></span><span>1W <b class="{tone(w1)}">{pct(w1)}</b></span>'
                    f'<span>1M <b class="{tone(m1)}">{pct(m1)}</b></span>'
                    + (f'<span>Support: <b>{e(sup)}</b>, {e(SUPPORT_TXT.get(sup, ""))}</span>' if sup else ""))
            top_rows += f"""<li>
  <span class="rk">{i}</span>
  <div class="tb"><div class="tn"><b>{e(g["name"])}</b>{group_move(g)}<span class="streak">{e(group_weeks(g))}</span></div>
  <div class="tm">{meta}</div></div>
  <div class="ts"><span class="bar"><i style="width:{max(0, min(100, g["score"]))}%"></i></span><b>{g["score"]}</b></div>
</li>"""

    # ---- fresh highs / lows
    hl_html = ""
    if mkt:
        t, y = mkt["today"], mkt["yday"]
        rws = [("1M", t["h1"], t["l1"], y["n1"]), ("6M", t["h6"], t["l6"], y["n6"]), ("52W", t["h52"], t["l52"], y["n52"])]
        mx = max([v or 0 for _, h, l, _ in rws for v in (h, l)] + [1])
        for lab, h, l, yn in rws:
            if h is None or l is None:
                continue
            net = h - l
            hl_html += (f'<div class="hlr"><span class="hll">{lab}</span>'
                        f'<span class="hlo"><small>{l}</small><i style="width:{l / mx * 100:.1f}%"></i></span>'
                        f'<span class="hln {tone(net)}">{net:+d}</span>'
                        f'<span class="hhi"><i style="width:{h / mx * 100:.1f}%"></i><small>{h}</small></span>'
                        f'<span class="hly">{"–" if yn is None else f"{yn:+d}"}</span></div>')
        hl_html = f"""<section class="sec" id="highs">
{sec_head("highs", "Fresh highs against fresh lows", "How many stocks traded above their highest (right) or below their lowest (left) price of the last 1 and 6 months and 52 weeks. Highs and lows are intraday.")}
<div class="hl"><div class="hlr hlh"><span></span><span class="r">New lows</span><span class="c">Net</span><span>New highs</span><span class="r">Yesterday's net</span></div>{hl_html}</div>
</section>"""

    # ---- all indices table
    show_ad = any(s["adv"] is not None for s in sectors)
    rows = "".join(f"""<tr class="{'' if s['swing'] else 'off'}">
<td class="c">{s["rank"]}</td>
<td class="nm">{e(s["name"])} {move_tag(s, have_past)}{dup_tag(s, cutoff)}{'<span class="ex">own group</span>' if s.get("custom") else ''}</td>
<td class="sc2"><span class="mb"><i style="width:{s["score"]}%"></i></span>{s["score"]}</td>
<td class="r">{near_txt(s)}</td>
<td class="r {tone(s["chg"])}">{pct(s["chg"])}</td>
<td class="r {tone(s["r1w"])}">{pct(s["r1w"])}</td>
<td class="r {tone(s["r1m"])}">{pct(s["r1m"])}</td>
<td class="r {tone(s["r1y"])}">{pct(s["r1y"])}</td>
<td class="r">{pct(s["from_hi"], False)}</td>
{f'<td class="r">{int(s["adv"] or 0)}/{int(s["dec"] or 0)}</td>' if show_ad else ''}
</tr>""" for s in sectors)

    payload = json.dumps({"mkt": mkt, "reads": READ_NAMES}).replace("<", "\\u003c")
    n_stocks = f' · {mkt["n"]:,} stocks' if mkt else ""
    swing_href = (SITE_URL + "swing.html") if LOCAL else "swing.html"
    swing_link = f'<a class="seg" href="{swing_href}">Swing</a>'
    upd = now.strftime("%d/%m/%y · %I:%M %p IST")

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{APP_NAME} · India</title>
<meta name="theme-color" content="#f5efe4">
<link rel="manifest" href="manifest.webmanifest">
<link rel="icon" href="favicon.ico" sizes="any">
<link rel="icon" href="icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="icon-192.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@700;800;900&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&family=Source+Sans+3:wght@400;600;700&display=swap" rel="stylesheet">
<script>try{{var t=localStorage.getItem("sd-theme");if(t)document.documentElement.dataset.theme=t;}}catch(e){{}}</script>
<style>{LEDGER_CSS}</style>
</head>
<body>
<div class="page">
<header class="mast">
  <div class="mast-l"><h1>{APP_NAME} <span class="dot">·</span> India</h1></div>
  <div class="mast-r">
    <div class="ctl1"><nav class="segs" aria-label="Pages"><span class="seg on" aria-current="page">Sectors</span>{swing_link}</nav></div>
    <div class="ctl2">
      <details class="menu"><summary>☰ Sections</summary><div class="menu-b">
        <a href="#read">The read</a><a href="#history">How the read has changed</a><a href="#top">Top {TOP_N} sectors</a>
        <a href="#highs">Fresh highs and lows</a><a href="#sessions">Last sessions</a><a href="#flow">Money flow</a>
        <a href="#strong">Strongest stocks</a><a href="#weekly">Weekly setups</a><a href="#weeklyonly">Weekly-only sectors</a>
        <a href="#all">All sector indices</a><button type="button" id="showall">Show hidden sections</button></div></details>
      <button type="button" class="tog" id="theme">☾ Dark</button>
    </div>
    <p class="meta">Data {d_obj:%d/%m/%y}{e(gdate_txt)} · updated {e(upd)}<br>{"Market open, figures are not final" if live else "NSE end-of-day data"}{n_stocks}</p>
  </div>
</header>

<section class="sec strip" id="strip"><div class="ixs">{strip}</div><button class="hide" type="button" data-hide="strip" aria-label="Hide this section">Hide ×</button></section>

{read_html}

<section class="sec" id="history">
  <div class="sh"><h3 class="h3">How the read has changed</h3><div class="rng" data-for="hist"><button type="button" data-n="63">3 months</button><button type="button" data-n="126" class="on">6 months</button><button type="button" data-n="250">1 year</button></div></div>
  <div class="hbar" id="hbar" role="img" aria-label="Market read for each day"></div>
  <div class="hax"><span id="h0"></span><span id="hday">Tap or point at a bar to see that day</span><span id="h1"></span></div>
  <div class="leg" id="hleg"></div>
  <p class="fine">Each day is read from end-of-day figures: the share of stocks above their 50-day average and net new one-month highs.</p>
</section>

<section class="sec" id="top">
{sec_head("top", f"Top {TOP_N} sectors", ("Picked the same way as the swing dashboard: first find the fastest-moving liquid stocks (momentum leaders), then see which industry groups hold the most of them." if groups else "Ranked against every other sector: how many of its stocks sit near their 52-week high, plus 1-week, 1-day and 1-month returns. Look-alike sectors (like Healthcare and Pharma) count once."))}
<ol class="tops">{top_rows}</ol>
<p class="acts"><button class="pill" type="button" data-copy="{e(names)}">Copy Top {TOP_N} names</button><a class="pill" href="{swing_href}">Open the swing dashboard</a><span class="cpok" aria-live="polite"></span></p>
</section>

{hl_html}

<section class="sec" id="sessions">
  <div class="sh"><h2>The last sessions</h2><button class="hide" type="button" data-hide="sessions" aria-label="Hide this section">Hide ×</button></div>
  <p class="desc">One square per day, oldest on the left, today on the right. Teal means broad strength, clay means broad weakness. Monthly thrust counts stocks up 25% or more in 20 sessions, minus those down 25% or more.</p>
  <div class="rng" data-for="sq"><button type="button" data-n="125" class="on">6 months</button><button type="button" data-n="250">1 year</button></div>
  <div class="sqs" id="sqs"></div>
</section>

{flow_section(flow)}

<section class="sec" id="strong">
{sec_head("strong", f"Strongest stocks in the Top {TOP_N}", f"Liquid stocks (₹{LIQ_CR} Cr+ traded today) within {LIST_NEAR}% of their 52-week high. Up to {STRONG_MAX} per sector, best 1-week return first.")}
<p class="acts"><button class="pill" type="button" data-copy="{e(strong_syms)}">Copy all symbols for TradingView</button><span class="cpok" aria-live="polite"></span></p>
{strong_html}
</section>

{weekly_section(ws)}

{noswing_section(top_for_nosw)}

<section class="sec" id="all">
{sec_head("all", "NSE sector index ranking (old method, for reference)" if groups else "All sector indices", "Score 100 is the strongest. Near 52W high = how many of the sector's stocks are within " + str(NEAR_HIGH) + "% of their 52-week high. ▲/▼ = places moved since the last trading day. “like …” = a look-alike of a higher sector, so it is not in the Top " + str(TOP_N) + ". “own group” = no NSE index exists, so the group is built from NSE's industry list.")}
<div class="scroll"><table class="all">
<thead><tr><th class="c">#</th><th>Sector</th><th>Score</th><th class="r">Near 52W high</th><th class="r">1D</th><th class="r">1W</th><th class="r">1M</th><th class="r">1Y</th><th class="r">Index under high</th>{'<th class="r">Up/Down</th>' if show_ad else ''}</tr></thead>
<tbody>{rows}</tbody></table></div>
</section>

<footer class="foot">
  <p>{(f"<b>How the Top {TOP_N} are picked</b> (as on the swing dashboard): a momentum leader is a liquid stock (₹10 Cr+ traded a day) that is {e(tg.get('leader_rule', ''))}. Each industry group is scored against the others: 40% number of leaders · 30% share of the group that are leaders · 30% share of the group up 5%+ in the last 2 weeks. Only groups with 2+ leaders get a score; groups with 3+ leaders come first. The NSE index ranking: 20% share of stocks within {NEAR_HIGH}% of their 52-week high · 15% how many such stocks · 25% 1-week return · 15% share of stocks up today · 15% 1-day return · 10% 1-month return.") if groups else f"<b>How the Top {TOP_N} score is built</b> (against all other sectors): 20% share of stocks within {NEAR_HIGH}% of their 52-week high · 15% how many such stocks · 25% 1-week return · 15% share of stocks up today · 15% 1-day return · 10% 1-month return."}</p>
  <p>{"This copy runs on your computer. Double-click Sector Desk again for fresh data (after 6 PM IST for final figures)." if LOCAL else f'Updates on its own Mon–Fri at 6 and 7 PM IST (GitHub sometimes runs late). <a href="{APP_URL_ACTIONS}" target="_blank" rel="noopener">Update the data now</a> with the Run workflow button.'}</p>
  <p class="fine">Data check: 1W {e(DIAG.get("1w", "–"))} · near-high stocks {e(DIAG.get("breadth", "–"))} · money flow {e(DIAG.get("flow", "–"))} · price history {e(DIAG.get("hist", "–"))} · own groups {e(DIAG.get("grp", "–"))} · Top {TOP_N} {e(DIAG.get("groups", "–"))} · breadth {e(DIAG.get("mkt", "–"))} · weekly {e(DIAG.get("weekly", "–"))}. Source: {e(source)}.</p>
  <p class="fine">For study only. Not buy or sell advice.</p>
</footer>
</div>
<script id="data" type="application/json">{payload}</script>
<script>{LEDGER_JS}</script>
</body>
</html>
"""


LEDGER_CSS = r"""
:root{--paper:#f5efe4;--paper2:#eee6d6;--ink:#1c1b19;--ink2:#3b3833;--mut:#6f695f;--rule:#d9d0c0;--rule2:#1c1b19;
--teal:#1e7a6b;--sage:#8dbcad;--ochre:#b8892f;--salmon:#e3a28b;--clay:#c2452c;--up:#1e7a6b;--dn:#c2452c;
--serif:"Source Serif 4",Georgia,"Times New Roman",serif;--disp:"Playfair Display",Georgia,"Times New Roman",serif;
--sans:"Source Sans 3","Segoe UI",system-ui,-apple-system,sans-serif}
[data-theme=dark]{--paper:#1a1916;--paper2:#24221e;--ink:#eee7da;--ink2:#d6cebf;--mut:#a39a8c;--rule:#3b3731;--rule2:#eee7da;
--teal:#3aa592;--sage:#6c9c8e;--ochre:#d3a447;--salmon:#d48d76;--clay:#e2674c;--up:#4fbaa6;--dn:#ee7b61}
*{box-sizing:border-box;min-width:0}
html{background:var(--paper);color-scheme:light}[data-theme=dark]{color-scheme:dark}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 var(--sans)}
.page{max-width:1290px;margin:0 auto;padding:28px clamp(16px,4vw,48px) 60px}
a{color:inherit}
.up{color:var(--up)}.dn{color:var(--dn)}
td,.hln,.hll,.rk,b,.meta{font-variant-numeric:tabular-nums lining-nums}
.mast{display:flex;justify-content:space-between;align-items:flex-end;gap:16px 28px;flex-wrap:wrap;padding-bottom:14px;border-bottom:4px double var(--rule2)}
.mast h1{margin:0;font:900 clamp(34px,5.4vw,58px)/1.02 var(--disp);letter-spacing:-.01em}
.mast .dot{font-weight:700}
.mast-r{display:flex;flex-direction:column;align-items:flex-end;gap:8px;margin-left:auto}
.ctl2{display:flex;gap:8px;align-items:center}
.segs{display:inline-flex;border:1px solid var(--rule2);border-radius:3px;overflow:hidden}
.seg{display:inline-block;padding:7px 18px;font:600 16px var(--sans);text-decoration:none;color:var(--ink)}
.seg.on{background:var(--ink);color:var(--paper)}
a.seg:hover{background:var(--paper2)}
.menu{position:relative}.menu summary,.tog{list-style:none;cursor:pointer;font:15px var(--sans);color:var(--mut);background:transparent;border:1px solid var(--rule);border-radius:3px;padding:4px 12px}
.menu summary::-webkit-details-marker{display:none}
.menu-b{position:absolute;right:0;top:calc(100% + 6px);z-index:5;background:var(--paper);border:1px solid var(--rule2);padding:8px 0;min-width:240px;box-shadow:0 8px 24px rgba(0,0,0,.12)}
.menu-b a,.menu-b button{display:block;width:100%;text-align:left;padding:7px 16px;text-decoration:none;font:15px var(--sans);color:var(--ink);background:none;border:0;cursor:pointer}
.menu-b a:hover,.menu-b button:hover{background:var(--paper2)}
.menu-b button{border-top:1px solid var(--rule);margin-top:6px;color:var(--mut)}
.meta{margin:0;text-align:right;color:var(--mut);font-size:15px;line-height:1.5}
.sec{padding:22px 0 26px;border-bottom:1px solid var(--rule)}
.sec.hid{display:none}
.sh{display:flex;justify-content:space-between;align-items:baseline;gap:12px}
.sh h2{margin:0;font:700 17px/1.3 var(--sans);letter-spacing:.14em;text-transform:uppercase}
.h3{margin:0;font:700 18px var(--sans)}
.cnt{font:600 15px var(--sans);letter-spacing:0;color:var(--mut);margin-left:6px}
.hide{flex:none;background:none;border:0;color:var(--mut);opacity:.75;font:14px var(--sans);cursor:pointer;padding:2px 0}
.hide:hover{opacity:1;color:var(--ink)}
.desc{margin:6px 0 16px;color:var(--mut);max-width:78ch;font-size:16px}
.fine{margin:10px 0 0;color:var(--mut);font-size:14px;max-width:90ch}
.empty{color:var(--mut)}
button:focus-visible,a:focus-visible,summary:focus-visible{outline:2px solid var(--teal);outline-offset:2px}
.strip{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 0}
.ixs{display:flex;flex-wrap:wrap;gap:6px 30px;color:var(--mut);font-size:16px}
.ix b{color:var(--ink);font-weight:700}.ix b.up,.ix b.dn{color:var(--ink)}
.read{padding-top:14px}
.kick{margin:0;font:800 22px var(--disp);letter-spacing:.14em;text-transform:uppercase}
.k-strength{color:var(--teal)}.k-healthy{color:#5f9c8b}.k-mixed{color:var(--ochre)}.k-soft{color:#c7836b}.k-weak{color:var(--clay)}
.lede{margin:6px 0 4px;font:400 clamp(22px,2.7vw,33px)/1.42 var(--serif);font-feature-settings:"onum";max-width:34em;color:var(--ink)}
.lede.sm{font-size:clamp(19px,2vw,24px);margin-bottom:14px}
.lede b{font-weight:600}
.rng{display:inline-flex;border:1px solid var(--rule2);border-radius:2px;overflow:hidden;flex:none}
.rng button{font:15px var(--sans);padding:6px 14px;border:0;background:transparent;color:var(--ink);cursor:pointer}
.rng button+button{border-left:1px solid var(--rule2)}
.rng button.on{background:var(--ink);color:var(--paper)}
#history .sh{align-items:center;margin-bottom:12px;flex-wrap:wrap}
.hbar{display:flex;height:42px;gap:0;cursor:pointer}
.hbar i{flex:1;display:block;min-width:1px}
.hbar i:hover,.hbar i.sel{outline:2px solid var(--ink);outline-offset:-2px;position:relative;z-index:1}
.c-strength{background:var(--teal)}.c-healthy{background:var(--sage)}.c-mixed{background:var(--ochre)}.c-soft{background:var(--salmon)}.c-weak{background:var(--clay)}.c-none{background:var(--rule)}
.hax{display:flex;justify-content:space-between;gap:12px;color:var(--mut);font-size:15px;margin-top:10px}
#hday{text-align:center}
.leg{display:flex;flex-wrap:wrap;gap:6px 22px;margin-top:12px;font-size:16px}
.leg span{display:inline-flex;align-items:center;gap:7px}.leg i{width:14px;height:14px;display:inline-block}
.leg b{font-weight:700}
.tops{list-style:none;margin:6px 0 0;padding:0}
.tops li{display:grid;grid-template-columns:56px minmax(0,1fr) minmax(150px,240px);gap:18px;align-items:center;padding:14px 0;border-top:1px solid var(--rule)}
.tops li:first-child{border-top:0}
.rk{font:800 32px/1 var(--disp);color:var(--ink)}
.tn{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 12px}
.tn b{font:700 22px/1.25 var(--serif)}
.tm{display:flex;flex-wrap:wrap;gap:2px 18px;color:var(--mut);font-size:15px;margin-top:4px}
.tm b{color:var(--ink);font-weight:700}.tm b.up{color:var(--up)}.tm b.dn{color:var(--dn)}
.ts{display:flex;align-items:center;gap:12px}
.ts .bar{flex:1;height:10px;background:var(--paper2);display:block}
.ts .bar i{display:block;height:100%;background:var(--teal)}
.ts b{font:800 26px var(--disp);min-width:38px;text-align:right}
.mv{font-size:13px;font-weight:700;white-space:nowrap}.mv small{font-weight:400;color:var(--mut)}
.mv.up{color:var(--up)}.mv.dn{color:var(--dn)}.mv.new{color:var(--ochre)}
.streak{color:var(--mut);font-size:14px}
.acts{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:16px 0 0}
.pill{display:inline-flex;align-items:center;min-height:40px;padding:0 16px;border:1px solid var(--rule2);border-radius:2px;background:transparent;color:var(--ink);font:600 15px var(--sans);text-decoration:none;cursor:pointer}
.pill:hover{background:var(--paper2)}
.cpok{color:var(--teal);font-size:14px}
.hl{display:grid;gap:4px;max-width:1180px}
.hlr{display:grid;grid-template-columns:60px minmax(0,1fr) 84px minmax(0,1fr) 140px;align-items:center;gap:12px;min-height:38px}
.hlh{color:var(--mut);font-size:14px;letter-spacing:.08em;text-transform:uppercase}
.hlh .r{text-align:right}.hlh .c{text-align:center}
.hll{font:800 22px var(--disp)}
.hlo{display:flex;justify-content:flex-end;align-items:center;gap:8px}
.hlo i{display:block;height:30px;background:var(--clay)}
.hhi{display:flex;align-items:center;gap:8px}
.hhi i{display:block;height:30px;background:var(--teal)}
.hlo small,.hhi small{color:var(--mut);font-size:15px}
.hln{text-align:center;font:800 24px var(--disp)}.hln.up{color:var(--up)}.hln.dn{color:var(--dn)}
.hly{text-align:right;color:var(--mut);font-size:16px}
.rng[data-for=sq]{margin:0 0 14px}
.sqs{display:grid;gap:10px}
.sqr{display:grid;grid-template-columns:170px minmax(0,1fr);gap:16px;align-items:center}
.sqr>span{font-size:16px}
.sqc{display:flex;gap:2px;height:30px}
.sqc i{flex:1;display:block;border-radius:1px}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:15px}
th{text-align:left;font-weight:600;color:var(--mut);font-size:14px;padding:8px 8px;border-bottom:1px solid var(--rule2)}
td{padding:9px 8px;border-bottom:1px solid var(--rule);vertical-align:middle}
.r{text-align:right;white-space:nowrap}.c{text-align:center;white-space:nowrap}
td.nm{font-weight:600}
td.sc2{white-space:nowrap;font-weight:700}
.mb{display:inline-block;width:52px;height:7px;background:var(--paper2);margin-right:8px;vertical-align:middle}
.mb i{display:block;height:100%;background:var(--teal)}
tr.off td{color:var(--mut)}tr.off td.nm{font-weight:400}
.ex{display:inline-block;white-space:nowrap;font-size:12px;color:var(--mut);border:1px solid var(--rule);padding:0 6px;margin-left:6px}
.flowt th[scope=row]{font-weight:400;color:var(--ink2);border-bottom:1px solid var(--rule);white-space:nowrap}
.flowt thead th{font:700 16px var(--sans);color:var(--ink);text-align:center}
.flowt .win{background:var(--paper2)}
.flowt thead th.win{border-top:3px solid var(--teal)}
.flowt td.best{text-decoration:underline;text-decoration-color:var(--ochre);text-decoration-thickness:2px;text-underline-offset:4px}
.lead{display:block;font:600 12px var(--sans);letter-spacing:.1em;text-transform:uppercase;color:var(--teal)}
.sbs{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:8px 36px}
.sb{overflow-x:auto}
.sb h3{display:flex;align-items:baseline;gap:10px;margin:14px 0 4px;font:700 19px var(--serif)}
.sb h3 .rk{font-size:20px}
table.mini{font-size:14px}table.mini td.sym{font-weight:700}
.wl{list-style:none;margin:4px 0 0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));border-top:1px solid var(--rule)}
.wl li{padding:9px 10px 9px 0;border-bottom:1px solid var(--rule)}
.wl b{display:block;font-weight:700;overflow-wrap:anywhere}
.wl a.tv{color:inherit;text-decoration:none}.wl a.tv b{text-decoration:underline dotted;text-underline-offset:3px}
.wl small{display:block;color:var(--mut);font-size:14px;line-height:1.35}
.top{color:var(--teal);font-weight:600}.nw{white-space:nowrap}
.tvl{margin:16px 0 0}
.chips{list-style:none;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:8px}
.chips li{padding:5px 14px;border:1px solid var(--clay);color:var(--clay);font-weight:600}
.foot{padding:22px 0 0;color:var(--ink2);font-size:15px}
.foot p{max-width:95ch;margin:0 0 10px}
@media (max-width:760px){
 .mast{align-items:flex-start}.mast-r{align-items:flex-start;margin-left:0}.meta{text-align:left}
 .tops li{grid-template-columns:34px minmax(0,1fr);gap:2px 10px;align-items:start;padding:12px 0}.ts{grid-column:2}.rk{font-size:24px;line-height:1.3}
 .ts b{font-size:22px}.tm{gap:0 14px;font-size:14px}
 .tn b{font-size:20px}
 .hlr{grid-template-columns:44px minmax(0,1fr) 54px minmax(0,1fr);gap:8px}.hly,.hlh span:last-child{display:none}
 .hln{font-size:20px}.hll{font-size:18px}
 .sqr{grid-template-columns:1fr;gap:4px}.sqc{height:22px;gap:1px}
 .hax{font-size:13px}.leg{font-size:14px}
 table{font-size:14px}th,td{padding:8px 5px}
}
@media print{.hide,.ctl1,.ctl2,.rng,.acts,.tvl{display:none}}
"""

LEDGER_JS = r"""
(function(){
  var D = JSON.parse(document.getElementById("data").textContent || "{}"), M = D.mkt;
  var names = {}; (D.reads || []).forEach(function(r){ names[r[0]] = r[1]; });
  function store(k, v){ try{ localStorage.setItem(k, v); }catch(e){} }
  function load(k){ try{ return localStorage.getItem(k); }catch(e){ return null; } }
  // theme
  var tb = document.getElementById("theme"), root = document.documentElement;
  function setT(t){ root.dataset.theme = t; tb.textContent = t === "dark" ? "☀ Light" : "☾ Dark"; }
  setT(root.dataset.theme || "light");
  tb.addEventListener("click", function(){ var t = root.dataset.theme === "dark" ? "light" : "dark"; setT(t); store("sd-theme", t); });
  // hide / show sections
  var hidden = (load("sd-hidden") || "").split(",").filter(Boolean);
  function applyHidden(){ document.querySelectorAll(".sec").forEach(function(s){ s.classList.toggle("hid", hidden.indexOf(s.id) >= 0); }); }
  applyHidden();
  document.querySelectorAll("[data-hide]").forEach(function(b){ b.addEventListener("click", function(){
    hidden.push(b.dataset.hide); store("sd-hidden", hidden.join(",")); applyHidden(); }); });
  document.getElementById("showall").addEventListener("click", function(){ hidden = []; store("sd-hidden", ""); applyHidden(); });
  document.querySelectorAll(".menu-b a").forEach(function(a){ a.addEventListener("click", function(){
    var id = a.getAttribute("href").slice(1), i = hidden.indexOf(id);
    if (i >= 0){ hidden.splice(i, 1); store("sd-hidden", hidden.join(",")); applyHidden(); }
    a.closest("details").open = false; }); });
  // copy buttons
  document.querySelectorAll("[data-copy]").forEach(function(b){ b.addEventListener("click", function(){
    var t = b.dataset.copy, ok = b.parentNode.querySelector(".cpok");
    if (!t){ if (ok) ok.textContent = "Nothing to copy today"; return; }
    var done = function(){ if (ok) ok.textContent = "Copied"; };
    if (navigator.clipboard) navigator.clipboard.writeText(t).then(done, function(){ if (ok) ok.textContent = t; });
    else if (ok) ok.textContent = t; }); });
  if (/Android/i.test(navigator.userAgent)) document.querySelectorAll("a.tv").forEach(function(a){
    var u = a.href; a.href = "intent://" + u.replace("https://", "") + "#Intent;scheme=https;package=com.tradingview.tradingviewapp;S.browser_fallback_url=" + encodeURIComponent(u) + ";end";
    a.removeAttribute("target"); });
  if (!M){ var h = document.getElementById("history"), s = document.getElementById("sessions"); if (h) h.remove(); if (s) s.remove(); return; }
  // how the read has changed
  var hbar = document.getElementById("hbar"), hday = document.getElementById("hday");
  function drawHist(n){
    var k = M.read.length, a = Math.max(0, k - n), html = "", cnt = {};
    for (var i = a; i < k; i++){ var r = M.read[i] || "none"; cnt[r] = (cnt[r] || 0) + 1;
      html += '<i class="c-' + r + '" data-i="' + i + '"></i>'; }
    hbar.innerHTML = html;
    document.getElementById("h0").textContent = M.dates[a];
    document.getElementById("h1").textContent = M.dates[k - 1] + " (latest)";
    document.getElementById("hleg").innerHTML = (D.reads || []).map(function(r){
      return '<span><i class="c-' + r[0] + '"></i>' + r[1] + ' <b>' + (cnt[r[0]] || 0) + '</b></span>'; }).join("");
    hday.textContent = "Tap or point at a bar to see that day";
  }
  function showDay(i){
    var p = M.p50[i], n = M.n1[i];
    hday.textContent = M.dates[i] + ": " + (names[M.read[i]] || "no read") + (p == null ? "" : " · " + Math.round(p) + "% above 50-day avg")
      + (n == null ? "" : " · net 1M highs " + (n > 0 ? "+" : "") + n);
  }
  hbar.addEventListener("mouseover", function(ev){ var i = ev.target.dataset.i; if (i) showDay(+i); });
  hbar.addEventListener("click", function(ev){ var i = ev.target.dataset.i; if (!i) return;
    hbar.querySelectorAll(".sel").forEach(function(x){ x.classList.remove("sel"); }); ev.target.classList.add("sel"); showDay(+i); });
  // last sessions squares
  var css = getComputedStyle(root);
  function mix(c1, c2, t){ return "color-mix(in srgb, " + c1 + " " + Math.round(t * 100) + "%, " + c2 + ")"; }
  function sqColor(v, scale){
    if (v == null) return "transparent";
    var t = Math.max(-1, Math.min(1, v / (scale || 1)));
    var base = "var(--paper2)";
    if (Math.abs(t) < 0.06) return base;
    return mix(t > 0 ? "var(--teal)" : "var(--clay)", base, 0.25 + 0.75 * Math.abs(t));
  }
  function drawSq(n){
    var k = M.dates.length, a = Math.max(0, k - n);
    var rows = [["Net 1-month highs", M.n1, 0], ["Net 6-month highs", M.n6, 0], ["Above 50-day average", M.p50, 50], ["Monthly thrust", M.thrust, 0]];
    var out = "";
    rows.forEach(function(r){
      var vals = r[1].slice(a), c = r[2], mx = 1;
      vals.forEach(function(v){ if (v != null) mx = Math.max(mx, Math.abs(v - c)); });
      out += '<div class="sqr"><span>' + r[0] + '</span><div class="sqc">' + vals.map(function(v, j){
        var lab = M.dates[a + j] + ": " + (v == null ? "–" : (c ? Math.round(v) + "%" : (v > 0 ? "+" : "") + v));
        return '<i title="' + lab + '" style="background:' + sqColor(v == null ? null : v - c, mx) + '"></i>'; }).join("") + '</div></div>';
    });
    document.getElementById("sqs").innerHTML = out;
  }
  document.querySelectorAll(".rng").forEach(function(g){ g.addEventListener("click", function(ev){
    var b = ev.target.closest("button"); if (!b) return;
    g.querySelectorAll("button").forEach(function(x){ x.classList.toggle("on", x === b); });
    if (g.dataset.for === "hist") drawHist(+b.dataset.n); else drawSq(+b.dataset.n); }); });
  drawHist(126); drawSq(125);
})();
"""


# ---------------- APP FILES: logo + manifest (so the page installs as a desktop app with its own icon) ----------------
APP_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">
  <rect width="512" height="512" rx="112" fill="#1c1b19"/>
  <rect x="84" y="78" width="344" height="10" rx="2" fill="#f5efe4"/>
  <rect x="84" y="98" width="344" height="4" rx="2" fill="#f5efe4"/>
  <rect x="96"  y="300" width="50" height="112" rx="4" fill="#d0553a"/>
  <rect x="164" y="256" width="50" height="156" rx="4" fill="#e3a28b"/>
  <rect x="232" y="214" width="50" height="198" rx="4" fill="#d1a347"/>
  <rect x="300" y="170" width="50" height="242" rx="4" fill="#8dbcad"/>
  <rect x="368" y="128" width="50" height="284" rx="4" fill="#34a891"/>
  <rect x="84" y="420" width="344" height="10" rx="2" fill="#f5efe4"/>
</svg>"""
LOGO_SHAPES = [  # (x, y, w, h, colour) on a 512 x 512 canvas - same drawing as icon.svg
    (84, 78, 344, 10, "#f5efe4"), (84, 98, 344, 4, "#f5efe4"),
    (96, 300, 50, 112, "#d0553a"), (164, 256, 50, 156, "#e3a28b"), (232, 214, 50, 198, "#d1a347"),
    (300, 170, 50, 242, "#8dbcad"), (368, 128, 50, 284, "#34a891"), (84, 420, 344, 10, "#f5efe4")]


def logo_png(size):
    """Draws the logo as a PNG (numpy only), so no picture files need uploading."""
    import numpy as np, zlib, struct
    ss = 4
    n = size * ss
    t = (np.arange(n) + 0.5) / n * 512
    X, Y = np.meshgrid(t, t)
    img = np.zeros((n, n, 4))
    r = 112.0
    cx, cy = np.clip(X, r, 512 - r), np.clip(Y, r, 512 - r)
    inside = (X - cx) ** 2 + (Y - cy) ** 2 <= r * r
    img[inside] = [0x1c, 0x1b, 0x19, 255]
    for x, y, w, h, col in LOGO_SHAPES:
        m = (X >= x) & (X < x + w) & (Y >= y) & (Y < y + h)
        img[m] = [int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16), 255]
    img = img.reshape(size, ss, size, ss, 4).mean(axis=(1, 3))
    a = img[..., 3:4]
    rgb = np.where(a > 0, img[..., :3] * 255 / np.maximum(a, 1e-9), 0)
    px = np.concatenate([rgb, a], axis=2).round().clip(0, 255).astype(np.uint8)
    raw = b"".join(b"\x00" + px[i].tobytes() for i in range(size))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def logo_ico(sizes=(16, 32, 48, 256)):
    import struct
    pngs = [logo_png(s) for s in sizes]
    out = struct.pack("<HHH", 0, 1, len(sizes))
    off = 6 + 16 * len(sizes)
    for s, p in zip(sizes, pngs):
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(p), off)
        off += len(p)
    return out + b"".join(pngs)


def write_app_files():
    try:
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(os.path.join(OUT_DIR, "icon.svg"), "w", encoding="utf-8") as fh:
            fh.write(APP_ICON_SVG)
        files = {"icon-192.png": lambda: logo_png(192), "icon-512.png": lambda: logo_png(512), "favicon.ico": logo_ico}
        for name, make in files.items():
            path = os.path.join(OUT_DIR, name)
            if not os.path.exists(path):          # draw once; after that the file is kept
                with open(path, "wb") as fh:
                    fh.write(make())
        manifest = {"name": APP_NAME + " · India", "short_name": APP_NAME, "start_url": "./", "scope": "./",
                    "display": "standalone", "background_color": "#f5efe4", "theme_color": "#1c1b19",
                    "description": "Daily NSE sector strength, market breadth and setups.",
                    "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
                              {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"},
                              {"src": "icon.svg", "sizes": "any", "type": "image/svg+xml"}]}
        with open(os.path.join(OUT_DIR, "manifest.webmanifest"), "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=1)
    except Exception as ex:
        DIAG["app"] = f"app files error: {type(ex).__name__}"


# ---------------- main ----------------
def main():
    data, errors = None, []
    for fn in (fetch_nse, fetch_yahoo):
        try:
            sectors, broad, date, source = fn()
            if len(sectors) >= TOP_N:
                data = (sectors, broad, date, source)
                break
            errors.append(f"{source}: sirf {len(sectors)} sector mile")
        except Exception as ex:
            errors.append(f"{fn.__name__}: {ex}")
    if not data:
        print("Aaj data nahi mila, purana page waisa hi rahega:")
        for m in errors:
            print("  -", m)
        sys.exit(1)

    sectors, broad, date, source = data
    date = (date or datetime.now(IST).date()).isoformat()
    hist = load_hist()
    try:
        price_history(date)
    except Exception as ex:
        DIAG["hist"] = f"error: {type(ex).__name__}"
    try:
        flow = money_flow(date)
    except Exception as ex:
        DIAG["flow"] = f"error: {type(ex).__name__}"
        flow = None
    try:
        add_custom_groups(sectors)
    except Exception as ex:
        DIAG["grp"] = f"error: {type(ex).__name__}"
    fill_1w(sectors + broad, date, hist)
    add_breadth(sectors, date)
    sectors = score_all(sectors)
    order = list(BROAD.values())
    broad.sort(key=lambda b: order.index(b["name"]) if b["name"] in order else 99)
    have_past = add_history_info(sectors, hist, date)
    save_hist(hist, sectors, date, broad)

    # Swing trading dashboard (sector_strength.py ka GitHub version) pehle banao: docs/swing.html
    # Uske Top 7 momentum groups hi is page ke Top 7 bante hain (data/swing/top_groups.json)
    swing = os.path.join(os.path.dirname(os.path.abspath(__file__)), "swing_dashboard.py")
    if os.path.exists(swing):
        import subprocess
        try:
            subprocess.run([sys.executable, swing], timeout=1500, check=False)
        except Exception as ex:
            print(f"Swing dashboard nahi bana: {ex}")
    tg = load_top_groups(date)
    if tg is None:
        print("Top 7 momentum groups nahi mile - NSE index wala Top 7 dikhega")
        DIAG["groups"] = "swing groups not found, showing the NSE index Top 7"
    else:
        DIAG["groups"] = "from the swing dashboard groups (data " + tg["data_date"] + ")"

    try:
        ws = weekly_setups(sectors, tg["groups"][:TOP_N] if tg else None)
    except Exception as ex:
        DIAG["weekly"] = f"error: {type(ex).__name__}"
        ws = None

    try:
        mkt = market_breadth()
    except Exception as ex:
        DIAG["mkt"] = f"error: {type(ex).__name__}"
        mkt = None

    os.makedirs(OUT_DIR, exist_ok=True)
    write_app_files()
    with open(os.path.join(OUT_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(build_html(sectors, broad, date, source, have_past, flow, ws, tg, mkt))

    print(f"Data: {date}  (source: {source})")
    print(f"Top {TOP_N} sectors:")
    for s in [x for x in sectors if x.get("srank") and x["srank"] <= TOP_N]:
        print(f"  {s['srank']}. {s['name']:<28} score {s['score']:>3}  "
              f"52W high ke paas {near_txt(s):>6}  1D {pct(s['chg'])}  1W {pct(s['r1w'])}")
    if tg:
        print("Top 7 (swing dashboard ke groups): " + ", ".join(g["name"] for g in tg["groups"][:TOP_N]))
    print(f"Page ban gaya: {os.path.join(OUT_DIR, 'index.html')}")


if __name__ == "__main__":
    main()
