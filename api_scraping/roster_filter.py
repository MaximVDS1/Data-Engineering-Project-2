# Script voor het ophalen van alle unieke klasgroepen en voor het opmaken van de roosters via de lesrooster csv's.
import pandas as pd
import glob
from pathlib import Path

# --- Inlezen lookup lokalen ---
lokalen = pd.read_csv('data/lookup/FMIS_lokalen.csv', sep=';')

# --- Rooster CSV's verzamelen ---
csv_bestanden = glob.glob('data/lesroosters/*.csv')
if not csv_bestanden:
    raise FileNotFoundError("Geen CSV-bestanden gevonden in 'data/lesroosters/'. Controleer het pad of voeg bestanden toe.")

# --- Roosters inlezen en concateneren ---
roosters = pd.concat(
    (pd.read_csv(f, sep=';', low_memory=False) for f in csv_bestanden),
    ignore_index=True
)

# --- Datumkolommen naar datetime ---
# Pas 'dayfirst=True' aan indien je brondatum dd/mm/yyyy is; laat weg als het ISO is.
roosters['Updated'] = pd.to_datetime(roosters.get('Updated'), errors='coerce')
roosters['End'] = pd.to_datetime(roosters.get('Updated'), errors='coerce')
roosters['Start']   = pd.to_datetime(roosters.get('Start'),   errors='coerce')

# --- Filter lokalen met GSCHB ---
lokalenfilter = lokalen['Gebouw-beschrijving'].str.contains('GSCHB', na=False, regex=False)
lokalen_gschb = lokalen[lokalenfilter]

# --- Filter roosters op Rooms die in de GSCHB-lokalen zitten ---
gschb_roosters = roosters[roosters['Rooms'].isin(lokalen_gschb['Code'])]

# --- Laatste updates per Id behouden ---
gschb_roosters = gschb_roosters.sort_values('Updated', ascending=False, na_position='last')
gschb_roosters_only_latest_update = gschb_roosters.drop_duplicates(subset='Id', keep='first').reset_index(drop=True)

# --- Filter op Start >= 2025-09-22 08:15:00 ---
cutoff = pd.Timestamp('2025-09-22 08:15:00')
gschb_roosters_only_latest_update = gschb_roosters_only_latest_update[
    gschb_roosters_only_latest_update['Start'] >= cutoff
]

# --- Wegschrijven (zonder extra indexkolom) ---
Path('data').mkdir(exist_ok=True)
gschb_roosters_only_latest_update = gschb_roosters_only_latest_update.sort_values(["Start"]).reset_index(drop=True)
gschb_roosters_only_latest_update.to_csv("data/rooster_update.csv", index=False)

# --- Unieke klasgroepen ophalen en schrijven naar csv ---
unique_classgroups = (
    gschb_roosters_only_latest_update['Classgroups']
    .dropna()
    .astype(str)
    .str.split('|')
    .explode()
    .str.strip()
    .drop_duplicates()
)

unique_classgroups.to_csv("data/unique_classgroups.csv", index=False)
# Deze wordt gebruikt en wordt aangepast in classgroup_scraper.py, niet runnen dus.
# unique_classgroups.to_csv("data/unique_classgroups_usable_copy.csv", index=False)
