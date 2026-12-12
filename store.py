"""Oja Link data store: listings, alerts, deals, ratings (SQLite)."""
import csv
import os
import sqlite3
import time
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
DB_PATH = DATA_DIR / "ojalink.db"
SEED = Path(__file__).parent / "data" / "seed_listings.csv"

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
  id TEXT PRIMARY KEY,
  type TEXT NOT NULL,              -- surplus | need
  item TEXT NOT NULL,
  quantity REAL,
  unit TEXT,
  price_ngn REAL,                  -- public asking price (surplus)
  private_limit_ngn REAL,          -- seller's lowest / buyer's highest; never shown
  area TEXT,
  days_in_stock INTEGER,
  deal_preference TEXT,
  logistics_preference TEXT,
  note TEXT,
  rescue INTEGER DEFAULT 0,
  owner_chat_id INTEGER,           -- NULL for demo/seed listings
  owner_name TEXT,
  status TEXT DEFAULT 'open',      -- open | closed
  basis TEXT,
  created_at REAL
);
CREATE TABLE IF NOT EXISTS alerts (
  chat_id INTEGER, item TEXT, area TEXT, created_at REAL
);
CREATE TABLE IF NOT EXISTS deals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  listing_id TEXT, item TEXT, quantity REAL, unit TEXT,
  value_ngn REAL, created_at REAL
);
CREATE TABLE IF NOT EXISTS ratings (
  chat_id INTEGER, stars INTEGER, by_chat_id INTEGER, created_at REAL
);
CREATE TABLE IF NOT EXISTS prefs (
  chat_id INTEGER PRIMARY KEY, language TEXT
);
CREATE TABLE IF NOT EXISTS history (
  chat_id INTEGER, role TEXT, content TEXT, created_at REAL
);
CREATE TABLE IF NOT EXISTS connections (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  listing_id TEXT, requester_chat_id INTEGER, requester_name TEXT,
  message TEXT, status TEXT DEFAULT 'pending', created_at REAL
);
"""


def db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init():
    with db() as con:
        con.executescript(SCHEMA)
        n = con.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
        if n == 0 and SEED.exists():
            with open(SEED, newline="") as f:
                for r in csv.DictReader(f):
                    con.execute(
                        "INSERT INTO listings (id,type,item,quantity,unit,price_ngn,area,days_in_stock,"
                        "deal_preference,note,rescue,basis,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            r["listing_id"], r["type"], r["item"], _num(r["quantity"]), r["unit"],
                            _num(r["asking_price_ngn"]), r["area"], _int(r["days_in_stock"]),
                            r["deal_preference"], r["note"], 1 if "RESCUE" in r["note"].upper() else 0,
                            r["basis"], time.time(),
                        ),
                    )


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def public(row):
    """A listing as other traders may see it (never the private limit or owner id)."""
    d = dict(row)
    d.pop("private_limit_ngn", None)
    d.pop("owner_chat_id", None)
    d["demo_listing"] = row["owner_chat_id"] is None
    return d


def new_id(kind):
    prefix = "L" if kind == "surplus" else "N"
    with db() as con:
        n = con.execute("SELECT COUNT(*) FROM listings WHERE type=?", (kind,)).fetchone()[0]
    return f"{prefix}{n + 101:03d}"


def add_listing(**kw):
    lid = new_id(kw["type"])
    with db() as con:
        con.execute(
            "INSERT INTO listings (id,type,item,quantity,unit,price_ngn,private_limit_ngn,area,days_in_stock,"
            "deal_preference,logistics_preference,note,rescue,owner_chat_id,owner_name,basis,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                lid, kw["type"], kw["item"], kw.get("quantity"), kw.get("unit"), kw.get("price_ngn"),
                kw.get("private_limit_ngn"), kw.get("area"), kw.get("days_in_stock"),
                kw.get("deal_preference"), kw.get("logistics_preference"), kw.get("note"),
                1 if kw.get("rescue") else 0, kw.get("owner_chat_id"), kw.get("owner_name"),
                "Live listing on Oja Link", time.time(),
            ),
        )
    return lid


def get(lid):
    with db() as con:
        return con.execute("SELECT * FROM listings WHERE id=?", (lid,)).fetchone()


def search(item=None, kind=None, area=None, limit=8):
    q, args = "SELECT * FROM listings WHERE status='open'", []
    if kind:
        q += " AND type=?"
        args.append(kind)
    rows = [dict(r) for r in db().execute(q, args).fetchall()]
    words = [w for w in (item or "").lower().replace("(", " ").replace(")", " ").split() if len(w) > 2]

    def score(r):
        s = 0
        name = r["item"].lower()
        s += sum(3 for w in words if w in name)
        if area and r["area"] and area.lower() in r["area"].lower():
            s += 2
        s += 2 * (r["rescue"] or 0)
        s += min((r["days_in_stock"] or 0) / 30, 1)
        return s

    if words:
        rows = [r for r in rows if any(w in r["item"].lower() for w in words)]
    rows.sort(key=score, reverse=True)
    return rows[:limit]


def close(lid):
    with db() as con:
        con.execute("UPDATE listings SET status='closed' WHERE id=?", (lid,))


def my_listings(chat_id):
    with db() as con:
        return [dict(r) for r in con.execute(
            "SELECT * FROM listings WHERE owner_chat_id=? AND status='open'", (chat_id,)).fetchall()]


def add_alert(chat_id, item, area):
    with db() as con:
        con.execute("INSERT INTO alerts VALUES (?,?,?,?)", (chat_id, item, area, time.time()))


def alerts_for(item):
    words = [w for w in item.lower().split() if len(w) > 2]
    with db() as con:
        rows = con.execute("SELECT * FROM alerts").fetchall()
    return [r for r in rows if any(w in r["item"].lower() for w in words)]


def record_deal(listing_id, item, quantity, unit, value_ngn):
    with db() as con:
        con.execute(
            "INSERT INTO deals (listing_id,item,quantity,unit,value_ngn,created_at) VALUES (?,?,?,?,?,?)",
            (listing_id, item, quantity, unit, value_ngn, time.time()),
        )


def saved_totals():
    with db() as con:
        r = con.execute("SELECT COUNT(*) n, COALESCE(SUM(value_ngn),0) v FROM deals").fetchone()
    return {"deals": r["n"], "value_ngn": r["v"]}


def add_rating(chat_id, stars, by_chat_id):
    with db() as con:
        con.execute("INSERT INTO ratings VALUES (?,?,?,?)", (chat_id, stars, by_chat_id, time.time()))


def rating_of(chat_id):
    if chat_id is None:
        return None
    with db() as con:
        r = con.execute("SELECT AVG(stars) a, COUNT(*) n FROM ratings WHERE chat_id=?", (chat_id,)).fetchone()
    return {"average_stars": round(r["a"], 1) if r["a"] else None, "ratings": r["n"]}


def add_connection(listing_id, requester_chat_id, requester_name, message):
    with db() as con:
        cur = con.execute(
            "INSERT INTO connections (listing_id,requester_chat_id,requester_name,message,created_at) "
            "VALUES (?,?,?,?,?)",
            (listing_id, requester_chat_id, requester_name, message, time.time()),
        )
        return cur.lastrowid


def get_connection(cid):
    with db() as con:
        return con.execute("SELECT * FROM connections WHERE id=?", (cid,)).fetchone()


def set_connection(cid, status):
    with db() as con:
        con.execute("UPDATE connections SET status=? WHERE id=?", (status, cid))


def get_history(chat_id, limit=16):
    with db() as con:
        rows = con.execute(
            "SELECT role, content FROM history WHERE chat_id=? ORDER BY created_at DESC LIMIT ?",
            (chat_id, limit)).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def add_history(chat_id, role, content):
    with db() as con:
        con.execute("INSERT INTO history VALUES (?,?,?,?)", (chat_id, role, content, time.time()))


def clear_history(chat_id):
    with db() as con:
        con.execute("DELETE FROM history WHERE chat_id=?", (chat_id,))


def set_language(chat_id, lang):
    with db() as con:
        con.execute("INSERT INTO prefs (chat_id, language) VALUES (?,?) "
                    "ON CONFLICT(chat_id) DO UPDATE SET language=excluded.language", (chat_id, lang))


def get_language(chat_id):
    with db() as con:
        r = con.execute("SELECT language FROM prefs WHERE chat_id=?", (chat_id,)).fetchone()
    return r["language"] if r else None
