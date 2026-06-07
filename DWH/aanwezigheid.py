import os
import psycopg2
import pandas as pd
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from dotenv import load_dotenv
from glob import glob
from psycopg2.extras import execute_batch

# === CONFIG ===
load_dotenv()

DATA_DIR = "C:/Users/arnet/Documents/School 2025-2026/DEP2/dep2-25-26-g14/data/wifi_clients"
TZ_BE = ZoneInfo("Europe/Brussels")

DB_CFG = dict(
    host=os.getenv("DB_HOST"),
    port=os.getenv("DB_PORT"),
    database="aanwezigheid",
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD")
)

LOG_PREFIX = "[wifi_import]"

# === CONNECTIE ===
try:
    conn = psycopg2.connect(**DB_CFG)
    cur = conn.cursor()
    print(f"{LOG_PREFIX} ✅ Verbonden met database.")
except Exception as e:
    raise SystemExit(f"{LOG_PREFIX} ❌ Databaseverbinding mislukt: {e}")

# === LAATSTE CSV-BESTAND OPHALEN ===
csv_files = sorted(glob(os.path.join(DATA_DIR, "*.csv")), key=os.path.getmtime)
if not csv_files:
    raise SystemExit(f"{LOG_PREFIX} ❌ Geen CSV-bestanden gevonden in {DATA_DIR}")

last_file = csv_files[-1]
print(f"{LOG_PREFIX} 📄 Laatste bestand gevonden: {os.path.basename(last_file)}")

df = pd.read_csv(last_file)
if df.empty:
    raise SystemExit(f"{LOG_PREFIX} ⚠️  CSV-bestand is leeg — geen import uitgevoerd.")

# === CACHES ===
cache_students, cache_datums, cache_tijden, cache_lokalen, cache_weer = {}, {}, {}, {}, {}

# === HULPFUNCTIES ===
def get_tijd_key(dt: datetime):
    """Haalt TijdKey op of maakt aan indien niet bestaat."""
    time_str = dt.strftime("%H:%M:%S")
    if time_str in cache_tijden:
        return cache_tijden[time_str]
    cur.execute("SELECT TijdKey FROM DimTijd WHERE VolledigeTijd = %s;", (time_str,))
    row = cur.fetchone()
    if row:
        tijd_key = row[0]
    else:
        uur, minuut, seconde = dt.hour, dt.minute, dt.second
        cur.execute("""
            INSERT INTO DimTijd (VolledigeTijd, Uur, Minuut, Seconde)
            VALUES (%s,%s,%s,%s)
            RETURNING TijdKey;
        """, (time_str, uur, minuut, seconde))
        tijd_key = cur.fetchone()[0]
    cache_tijden[time_str] = tijd_key
    return tijd_key


def get_datum_key(dt: datetime):
    """Haalt DatumKey op of maakt aan indien niet bestaat."""
    date_str = dt.date().isoformat()
    if date_str in cache_datums:
        return cache_datums[date_str]
    cur.execute("SELECT DatumKey FROM DimDatum WHERE Datum = %s;", (dt.date(),))
    row = cur.fetchone()
    if row:
        datum_key = row[0]
    else:
        dag, week, maand, jaar = dt.day, dt.isocalendar().week, dt.month, dt.year
        dagvdweek = dt.strftime("%A")
        isweekend = dagvdweek in ["Saturday", "Sunday"]
        cur.execute("""
            INSERT INTO DimDatum (Datum, Dag, Week, Maand, Jaar, DagVdWeek, IsWeekend)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            RETURNING DatumKey;
        """, (dt.date(), dag, week, maand, jaar, dagvdweek, isweekend))
        datum_key = cur.fetchone()[0]
    cache_datums[date_str] = datum_key
    return datum_key


def round_to_nearest_hour(dt: datetime) -> datetime:
    """Rond tijd af naar het dichtste uur (half uur of meer → volgend uur)."""
    if dt.minute >= 30:
        dt = dt.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    else:
        dt = dt.replace(minute=0, second=0, microsecond=0)
    return dt


def get_weer_key(dt: datetime):
    """Zoekt WeerKey op op basis van DatumKey en TijdKey (afgerond op uur)."""
    rounded_dt = round_to_nearest_hour(dt)
    date_str = rounded_dt.date().isoformat()
    time_str = rounded_dt.strftime("%H:%M:%S")

    cache_key = f"{date_str} {time_str}"
    if cache_key in cache_weer:
        return cache_weer[cache_key]

    datum_key = get_datum_key(rounded_dt)
    tijd_key = get_tijd_key(rounded_dt)

    cur.execute("""
        SELECT WeerKey FROM FactWeer
        WHERE DatumKey = %s AND TijdKey = %s;
    """, (datum_key, tijd_key))
    row = cur.fetchone()
    weer_key = row[0] if row else None

    cache_weer[cache_key] = weer_key
    return weer_key


# === VERWERK HET LAATSTE BESTAND ===
print(f"{LOG_PREFIX} 🚀 Start import van {os.path.basename(last_file)}")
records = []

for _, row in df.iterrows():
    email = row.get("username")
    ap_id = row.get("ap_id")
    if pd.isna(email) or not str(email).strip():
        continue
    email = str(email).strip().lower()

    # Student lookup
    if email in cache_students:
        student_key, subgroep_key = cache_students[email]
    else:
        cur.execute("SELECT StudentKey, SubgroepKey FROM DimStudent WHERE Email = %s;", (email,))
        s_row = cur.fetchone()
        if s_row:
            student_key, subgroep_key = s_row
        else:
            cur.execute("""
                INSERT INTO DimStudent (Username, Email)
                VALUES (%s, %s)
                RETURNING StudentKey, SubgroepKey;
            """, (email.split("@")[0], email))
            student_key, subgroep_key = cur.fetchone()
        cache_students[email] = (student_key, subgroep_key)

    # Tijd + Datum
    try:
        start_dt = datetime.fromisoformat(row["start_time"]).astimezone(TZ_BE)
        end_dt = datetime.fromisoformat(row["end_time"]).astimezone(TZ_BE)
    except Exception:
        continue

    datum_key = get_datum_key(start_dt)
    tijd_key = get_tijd_key(start_dt)
    wifi_start_tijd_key = get_tijd_key(start_dt)
    wifi_eind_tijd_key = get_tijd_key(end_dt)
    weer_key = get_weer_key(start_dt)

    # Les lookup
    cur.execute("""
        SELECT LesKey, LokaalKey
        FROM FactLesrooster
        WHERE SubgroepKey = %s
          AND DatumKey = %s
          AND BeginTijdKey <= %s
          AND EindTijdKey >= %s
        LIMIT 1;
    """, (subgroep_key, datum_key, tijd_key, tijd_key))
    l_row = cur.fetchone()
    if l_row:
        les_key, lokaal_key = l_row
    else:
        les_key = None
        if ap_id in cache_lokalen:
            lokaal_key = cache_lokalen[ap_id]
        else:
            cur.execute("SELECT LokaalKey FROM DimLokaal WHERE Code = %s;", (ap_id,))
            lo_row = cur.fetchone()
            lokaal_key = lo_row[0] if lo_row else None
            cache_lokalen[ap_id] = lokaal_key

    records.append((
        student_key, subgroep_key, les_key, lokaal_key,
        datum_key, tijd_key, weer_key,
        wifi_start_tijd_key, wifi_eind_tijd_key,
        row.get("family"), row.get("model"), row.get("os"), row.get("manufacture"),
        row.get("wlan_id"), row.get("ap_id"), row.get("rssi"), row.get("is_guest"),
        row.get("tx_rate"), row.get("rx_rate"),
        row.get("tx_pkts"), row.get("rx_pkts"),
        row.get("tx_bytes"), row.get("rx_bytes"),
        row.get("tx_retries"), row.get("rx_retries"),
        row.get("tx_bps"), row.get("rx_bps")
    ))

# === BATCH INSERT ===
if records:
    execute_batch(cur, """
        INSERT INTO FactAanwezigheid (
            StudentKey, SubgroepKey, LesKey, LokaalKey,
            DatumKey, TijdKey, WeerKey,
            WifiStartTijdKey, WifiEindTijdKey,
            Family, Model, Besturingssysteem, Fabrikant,
            WlanId, ApId, Rssi, IsGast,
            TxRate, RxRate, TxPkts, RxPkts, TxBytes, RxBytes,
            TxRetries, RxRetries, TxBps, RxBps
        )
        VALUES (
            %s,%s,%s,%s,%s,%s,%s,
            %s,%s,
            %s,%s,%s,%s,
            %s,%s,%s,%s,
            %s,%s,%s,%s,%s,%s,
            %s,%s,%s,%s
        )
        ON CONFLICT DO NOTHING;
    """, records, page_size=1000)
    conn.commit()
    print(f"{LOG_PREFIX} 💾 {len(records)} records toegevoegd uit {os.path.basename(last_file)}.")
else:
    print(f"{LOG_PREFIX} ⚠️ Geen geldige records in {os.path.basename(last_file)}.")

print(f"{LOG_PREFIX} 🎉 Import succesvol afgerond ({datetime.now(TZ_BE)})")
cur.close()
conn.close()
