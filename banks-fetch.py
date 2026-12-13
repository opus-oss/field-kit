#!/usr/bin/env python3
# Bank failures data: pulls every FDIC-insured bank failure since 2000 from the FDIC's own BankFind
# failures API (name, place, closing date, total assets), the acquirer from the FDIC's failed bank list,
# and the consumer price index (CPIAUCSL) from FRED to restate each bank's assets in today's dollars.
# Writes banks.json for banks.html. A browser can't read these sources directly (no CORS),
# so the Banks workflow runs this and commits banks.json. If the FDIC can't be reached, the last
# good banks.json is left alone and the run fails, so the page never goes blank.
import csv, datetime as dt, io, json, os, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "banks.json")
UA = {"User-Agent": "field-kit-banks/1.0 (+https://github.com/opus-oss/field-kit)"}
SINCE = 2000

FDIC_API = "https://banks.data.fdic.gov/api/failures"
FDIC_FIELDS = "NAME,CITYST,PSTALP,FAILDATE,FAILYR,QBFASSET,QBFDEP,COST,RESTYPE,RESTYPE1,CERT,FIN,CHCLASS1"
# The failed bank list (acquirers). The FDIC has moved this file before, so try each address in turn.
BANKLIST = [
    "https://www.fdic.gov/bank-failures/download-data.csv",
    "https://www.fdic.gov/bank/individual/failed/banklist.csv",
]
CPI_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL"


def get(url, tries=3):
    err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(3 * (i + 1))
    raise err


def parse_date(s):
    s = (s or "").strip()
    for f in ("%m/%d/%Y", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%d-%b-%y", "%d-%b-%Y"):
        try:
            return dt.datetime.strptime(s[:19] if "T" in s else s, f).date()
        except ValueError:
            pass
    return None


def num(v):
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", "").replace("$", ""))
    except ValueError:
        return None


def fdic_failures():
    rows, offset = [], 0
    while True:
        q = urllib.parse.urlencode({
            "filters": f"FAILYR:[{SINCE} TO *]", "fields": FDIC_FIELDS,
            "sort_by": "FAILDATE", "sort_order": "DESC",
            "limit": 1000, "offset": offset, "format": "json",
        })
        j = json.loads(get(f"{FDIC_API}?{q}"))
        batch = [d.get("data", d) for d in j.get("data", [])]
        rows += batch
        total = (j.get("meta") or {}).get("total") or len(rows)
        offset += len(batch)
        if not batch or offset >= total:
            break
    if rows:
        print("FDIC fields seen:", sorted(rows[0].keys()))
        print("FDIC sample:", json.dumps(rows[0])[:400])
    return rows


def acquirers():
    for url in BANKLIST:
        try:
            raw = get(url, tries=2)
        except Exception as e:
            print(f"failed bank list not reached at {url}: {e}")
            continue
        try:
            txt = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            txt = raw.decode("cp1252", "replace")  # the FDIC file pads headers with non-breaking spaces
        if "<html" in txt[:500].lower():
            print(f"failed bank list at {url} returned a web page, skipping")
            continue
        rd = csv.DictReader(io.StringIO(txt))
        rd.fieldnames = [(f or "").strip().strip("﻿").lower() for f in rd.fieldnames]
        out = {}
        for r in rd:
            cert = (r.get("cert") or "").strip()
            acq = (r.get("acquiring institution") or "").strip()
            if acq.lower().startswith("no acquirer"):
                acq = "No buyer; the FDIC paid depositors directly"
            if cert and acq:
                out[cert] = acq
        if out:
            print(f"acquirers: {len(out)} from {url}")
            return out
        print(f"failed bank list at {url} had no usable rows; columns: {rd.fieldnames}; starts: {txt[:200]!r}")
    return {}


SMALL = {"of", "and", "the", "in", "at", "for", "de"}
VOWELS = set("aeiouy")


def nice(name):
    # FDIC names come in capitals. Title-case them, but keep FSB, N.A., B&T and the like in capitals.
    if not name.isupper():
        return name
    out = []
    for i, w in enumerate(name.split()):
        lw = w.lower()
        core = lw.strip(".,()-")
        if "&" in w or (core and not (set(core) & VOWELS)) or core in {"usa", "na", "ssb", "fsa", "ii", "iii"}:
            out.append(w.upper())
        elif i and lw in SMALL:
            out.append(lw)
        else:
            out.append("-".join(p[:1].upper() + p[1:] for p in lw.split("-")))
    return " ".join(out)


def nice_place(s):
    s = (s or "").strip()
    if "," in s:
        city, st = s.rsplit(",", 1)
        return f"{nice(city.strip())}, {st.strip().upper()}"
    return nice(s)


def cpi():
    txt = get(CPI_CSV).decode("utf-8", "replace")
    pts = []
    for r in csv.DictReader(io.StringIO(txt)):
        d = parse_date(r.get("observation_date") or r.get("DATE") or "")
        v = num(r.get("CPIAUCSL"))
        if d and v:
            pts.append((d, v))
    pts.sort()
    if not pts:
        raise RuntimeError("no CPI rows")
    return pts


def cpi_at(pts, d):
    # The index for the failure's month; if that month isn't out yet, the newest month.
    key = d.replace(day=1)
    best = pts[0][1]
    for pd, v in pts:
        if pd <= key:
            best = v
        else:
            break
    return best


def main():
    try:
        raw = fdic_failures()
    except Exception as e:
        print(f"FDIC failures API not reached: {e}", file=sys.stderr)
        sys.exit(1)
    if len(raw) < 100:
        print(f"only {len(raw)} failures came back, keeping the last good banks.json", file=sys.stderr)
        sys.exit(1)
    pts = cpi()
    cpi_month, cpi_now = pts[-1]
    acq = acquirers()

    banks, skipped = [], 0
    for r in raw:
        d = parse_date(r.get("FAILDATE"))
        if not d or d.year < SINCE:
            skipped += 1
            continue
        restype = (r.get("RESTYPE") or "").upper()
        if restype and restype != "FAILURE":
            skipped += 1  # open-bank assistance, not a failure
            continue
        assets_k = num(r.get("QBFASSET"))
        cert = str(r.get("CERT") or "").split(".")[0]
        m = None if assets_k is None else assets_k / 1000.0  # $ millions
        adj = None if m is None else m * cpi_now / cpi_at(pts, d)
        city = (r.get("CITYST") or "").strip()
        banks.append({
            "name": nice((r.get("NAME") or "").strip()),
            "place": nice_place(city),
            "date": d.isoformat(),
            "assets": None if m is None else round(m, 2),
            "adj": None if adj is None else round(adj, 2),
            "deposits": None if num(r.get("QBFDEP")) is None else round(num(r.get("QBFDEP")) / 1000.0, 2),
            "cost": None if num(r.get("COST")) is None else round(num(r.get("COST")) / 1000.0, 2),
            "acq": acq.get(cert, ""),
            "cert": cert,
        })
    banks.sort(key=lambda b: b["date"])
    print(f"kept {len(banks)} failures since {SINCE}, skipped {skipped}; newest {banks[-1]['date']} {banks[-1]['name']}")

    out = {
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "since": SINCE,
        "cpi_month": cpi_month.isoformat(),
        "cpi_latest": cpi_now,
        "units": "assets, deposits and cost in $ millions; adj = assets in dollars of cpi_month",
        "sources": {
            "failures": "https://banks.data.fdic.gov/bankfind-suite/failures",
            "failed_bank_list": "https://www.fdic.gov/bank-failures/failed-bank-list",
            "cpi": "https://fred.stlouisfed.org/series/CPIAUCSL",
        },
        "banks": banks,
    }
    with open(OUT, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
