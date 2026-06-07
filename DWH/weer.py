import os
import requests
import psycopg2
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

# === CONFIG ===
load_dotenv()

VC_API_KEY = os.getenv("VISUALCROSSING_API_KEY")
LAT, LON = 51.031669, 3.701196  # Gent

DB_CFG = dict(
    host=os.getenv("DB_HOST"),
    port=os.getenv("DB_PORT"),
    database="aanwezigheid",
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD")
)

TZ_BE = ZoneInfo("Europe/Brussels")

# === DATABASE CONNECTIE ===
try:
    conn = psycopg2.connect(**DB_CFG)
    cur = conn.cursor()
    print("✅ Verbinding met database succesvol.")
except Exception as e:
    raise SystemExit(f"❌ Databaseverbinding mislukt: {e}")


def get_dim_keys(dt: datetime):
    """Zoekt of maakt DatumKey en TijdKey in de dimensietabellen."""
    date_str = dt.date().isoformat()
    time_str = dt.strftime("%H:%M:%S")

    # DimDatum
    cur.execute("SELECT DatumKey FROM DimDatum WHERE Datum = %s;", (date_str,))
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
        """, (date_str, dag, week, maand, jaar, dagvdweek, isweekend))
        datum_key = cur.fetchone()[0]
        conn.commit()

    # DimTijd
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
        conn.commit()

    return datum_key, tijd_key


def upsert_weather_records(records):
    """Batch insert of update (UPSERT) van weerdata."""
    if not records:
        print("⚠️ Geen records om toe te voegen.")
        return

    cur.executemany("""
        INSERT INTO FactWeer (DatumKey, TijdKey, TempC, GevoelstempC,
                              Luchtvochtigheid, WindsnelheidKph, NeerslagMm1h)
        VALUES (%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (DatumKey, TijdKey)
        DO UPDATE SET
            TempC = EXCLUDED.TempC,
            GevoelstempC = EXCLUDED.GevoelstempC,
            Luchtvochtigheid = EXCLUDED.Luchtvochtigheid,
            WindsnelheidKph = EXCLUDED.WindsnelheidKph,
            NeerslagMm1h = EXCLUDED.NeerslagMm1h;
    """, records)
    conn.commit()
    print(f"💾 {len(records)} records toegevoegd of bijgewerkt in FactWeer.")


# Zorg dat deze constraint bestaat in je database:
# ALTER TABLE FactWeer ADD CONSTRAINT unique_factweer UNIQUE (DatumKey, TijdKey);


# === HUIDIG + KOMENDE 5 DAGEN (per uur) ===
print("🌦️ Ophalen actuele + voorspelde weerdata (per uur) via Visual Crossing API")

start_date = datetime.now(TZ_BE).date()  # vandaag
end_date = start_date + timedelta(days=7)  # komende 7 dagen

url = (
    f"https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/"
    f"{LAT},{LON}/{start_date}/{end_date}"
    f"?unitGroup=metric&include=hours&key={VC_API_KEY}&contentType=json"
)

response = requests.get(url)
if response.status_code != 200:
    print(f"❌ Fout bij ophalen data: {response.status_code} - {response.text}")
    cur.close()
    conn.close()
    raise SystemExit()

data = response.json()

records = []
for day in data.get("days", []):
    for hour in day.get("hours", []):
        # Combineer datum + tijd (Visual Crossing geeft lokale tijd)
        dt_str = f"{day['datetime']} {hour['datetime']}"
        dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ_BE)

        datum_key, tijd_key = get_dim_keys(dt)

        records.append((
            datum_key,
            tijd_key,
            hour.get("temp"),
            hour.get("feelslike"),
            hour.get("humidity"),
            hour.get("windspeed"),
            hour.get("precip")
        ))

upsert_weather_records(records)

cur.close()
conn.close()
print("🎉 Weerdata (actueel + 5 dagen vooruit, per uur, Belgische tijd) succesvol toegevoegd of overschreven!")
