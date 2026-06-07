import os, csv, re
import psycopg2
from psycopg2.extras import execute_batch
from datetime import datetime
from dotenv import load_dotenv

# ==============================
# ⚙️ Configuratie
# ==============================
ROOSTER_FILE = r"C:/Users/arnet/Documents/School 2025-2026/DEP2/dep2-25-26-g14/data/rooster_update.csv"
DT_FMT = "%Y-%m-%d %H:%M:%S"   # op basis van jouw voorbeelddata
BATCH_SIZE = 5000
load_dotenv()
# ==============================
# 🔌 Database connectie
# ==============================

def connect():
    DB_CFG = dict(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT", 5432),
        database="aanwezigheid",
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD")
    )
    conn = psycopg2.connect(**DB_CFG)
    conn.autocommit = False
    print("[factlesrooster] ✅ Verbonden met database.")
    return conn

# ==============================
# 📚 Prefetch helpers
# ==============================
def prefetch_dim_lookups(conn):
    """Laad Dim-tabellen in cache."""
    cache = {}
    with conn.cursor() as cur:
        cur.execute("SELECT DatumKey, Datum FROM DimDatum;")
        cache["datum"] = {r[1]: r[0] for r in cur.fetchall()}

        cur.execute("SELECT TijdKey, VolledigeTijd FROM DimTijd;")
        cache["tijd"] = {r[1]: r[0] for r in cur.fetchall()}

        cur.execute("SELECT SubgroepKey, DeelgroepId::text FROM DimKlasgroep;")
        cache["subgroep"] = {r[1]: r[0] for r in cur.fetchall()}

        cur.execute("SELECT LokaalKey, Code, Lokaal FROM DimLokaal;")
        lokaal_lookup = {}
        for k, code, lokaal in cur.fetchall():
            if code:
                lokaal_lookup[code.strip()] = k
            if lokaal:
                lokaal_lookup[lokaal.strip()] = k
        cache["lokaal"] = lokaal_lookup

        cur.execute("SELECT OlodKey, OlodCode FROM DimOlod;")
        cache["olod"] = {str(r[1]): r[0] for r in cur.fetchall()}
    print(f"🧠 Cache geladen: {len(cache['datum'])} datums, {len(cache['tijd'])} tijden, "
          f"{len(cache['subgroep'])} subgroepen, {len(cache['lokaal'])} lokalen, {len(cache['olod'])} olods.")
    return cache

# ==============================
# 🔍 Dim helpers
# ==============================
def get_or_create_datum_key(conn, cache, d):
    if d in cache["datum"]:
        return cache["datum"][d]
    with conn.cursor() as cur:
        weekday = d.isoweekday()
        is_weekend = weekday >= 6
        cur.execute("""
            INSERT INTO DimDatum (Datum, Dag, Week, Maand, Jaar, DagVdWeek, IsWeekend)
            VALUES (%s, %s, EXTRACT(WEEK FROM %s)::INT, %s, %s, %s, %s)
            RETURNING DatumKey;
        """, (d, d.day, d, d.month, d.year, d.strftime("%A"), is_weekend))
        key = cur.fetchone()[0]
        cache["datum"][d] = key
        return key

def get_or_create_time_key(conn, cache, t):
    if t in cache["tijd"]:
        return cache["tijd"][t]
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO DimTijd (VolledigeTijd, Uur, Minuut, Seconde)
            VALUES (%s, %s, %s, %s) RETURNING TijdKey;
        """, (t, t.hour, t.minute, t.second))
        key = cur.fetchone()[0]
        cache["tijd"][t] = key
        return key

# ==============================
# 🔍 Kleine helpers
# ==============================
def lookup_subgroep_keys(cache, classgroups_cell):
    if not classgroups_cell:
        return []
    ids = [s.strip() for s in classgroups_cell.split("|") if s.strip()]
    return [cache["subgroep"][i] for i in ids if i in cache["subgroep"]]

def lookup_lokaal_keys(cache, rooms_cell):
    if not rooms_cell:
        return []
    tokens = [s.strip() for s in rooms_cell.split("|") if s.strip()]
    return [cache["lokaal"][t] for t in tokens if t in cache["lokaal"]]

def lookup_olod_keys(cache, raw):
    if not raw:
        return []
    codes = [s.strip() for s in raw.split("|") if s.strip()]
    return [cache["olod"][c] for c in codes if c in cache["olod"]]

def parse_teachers(raw):
    if not raw:
        return []
    return [int(tok) for tok in raw.split("|") if tok.strip().isdigit()]

# ==============================
# ⚡ Verwerken en upserten
# ==============================
def process_file(conn, cache, path):
    print(f"📄 Verwerken: {path}")
    rows_to_insert = []
    total = 0

    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=",")
        for row in reader:
            total += 1
            try:
                start_dt = datetime.strptime(row["Start"], DT_FMT)
                end_dt = datetime.strptime(row["End"], DT_FMT)
            except Exception:
                continue

            datum_key = get_or_create_datum_key(conn, cache, start_dt.date())
            begin_tijd_key = get_or_create_time_key(conn, cache, start_dt.time())
            eind_tijd_key = get_or_create_time_key(conn, cache, end_dt.time())

            status = row.get("Status", "").strip() or "Onbekend"
            werkvorm = row.get("WorkFormCourse", "").strip() or "Onbekend"
            docent_ids = parse_teachers(row.get("TeacherIds", ""))
            sub_keys = lookup_subgroep_keys(cache, row.get("Classgroups", "")) or [None]
            lokaal_keys = lookup_lokaal_keys(cache, row.get("Rooms", "")) or [None]
            olod_keys = lookup_olod_keys(cache, row.get("OlodPointers", "")) or [None]
            extern_id = int(row["Id"]) if str(row["Id"]).isdigit() else None

            for sub_key in sub_keys:
                for lokaal_key in lokaal_keys:
                    for olod_key in olod_keys:
                        rows_to_insert.append((
                            datum_key, begin_tijd_key, eind_tijd_key, status, werkvorm,
                            docent_ids[0] if docent_ids else None,
                            olod_key,
                            sub_key, lokaal_key, extern_id
                        ))

    with conn.cursor() as cur:
        execute_batch(cur, """
            INSERT INTO FactLesrooster
                (DatumKey, BeginTijdKey, EindTijdKey, Status, Werkvorm,
                 DocentId, OlodKey, SubgroepKey, LokaalKey, ExternAllesId)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (ExternAllesId) DO UPDATE SET
                DatumKey = EXCLUDED.DatumKey,
                BeginTijdKey = EXCLUDED.BeginTijdKey,
                EindTijdKey = EXCLUDED.EindTijdKey,
                Status = EXCLUDED.Status,
                Werkvorm = EXCLUDED.Werkvorm,
                DocentId = EXCLUDED.DocentId,
                OlodKey = EXCLUDED.OlodKey,
                SubgroepKey = EXCLUDED.SubgroepKey,
                LokaalKey = EXCLUDED.LokaalKey;
        """, rows_to_insert, page_size=BATCH_SIZE)
    conn.commit()
    print(f"✅ {total:,} CSV-rijen verwerkt → {len(rows_to_insert):,} upserts uitgevoerd.")

# ==============================
# 🚀 Main
# ==============================
def main():
    conn = connect()
    try:
        cache = prefetch_dim_lookups(conn)
        if not os.path.exists(ROOSTER_FILE):
            print(f"❌ Bestand niet gevonden: {ROOSTER_FILE}")
            return
        process_file(conn, cache, ROOSTER_FILE)
        print("🎉 Dagelijkse rooster-update succesvol verwerkt!")
    except Exception as e:
        conn.rollback()
        print("❌ Fout tijdens verwerken:", e)
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    main()
