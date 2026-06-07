# ML - Lokaalbezetting Voorspellingsmodel

Machine learning pipeline voor **voorspelling van studentenaanwezigheid**

---

## ML Pipeline Overzicht

```
Data (occupancy_features.csv)
        ↓
[ml_workflow1.ipynb] - Verkenning & baseline modellen
        ↓
[ml_workflow_2.ipynb] - Geoptimaliseerd model met feature engineering
        ↓
XGBoost Best Model (opgeslagen in models/)
        ↓
[voorspellingLessen.ipynb] - Voorspellingen op nieuwe lessen
```

---

## ml_workflow1.ipynb - Baseline & Exploratie

### Doel
Verkennen van data, baseline modellen trainen en MAPE metric toepassen op alle 5 algoritmes.

### Data Verwerking
- **Bron**: `../data/features/occupancy_features.csv`
- **Filtering**: Alleen lessen met WiFi-data (`heeft_wifi_data == True`)
- **Periode**: Hele semester (datum range in data)

### Features (11 totaal)
| Feature | Type | Beschrijving |
|---------|------|-------------|
| `inschrijvingen` | Numeriek | Aantal ingeschreven studenten |
| `semester_voortgang` | Numeriek | Fractie van semester voltooid (0-1) |
| `olod` | Encoded | Cursuscode (LabelEncoded) |
| `lesgever` | Encoded | Docent naam (LabelEncoded) |
| `werkvorm` | Encoded | Onderwijsvorm (hoorcollege, practicum, etc.) |
| `lokaal_type` | Encoded | Ruimtetype (auditoria, laptoplokaal, etc.) |
| `dag_van_week` | Numeriek | 1=Maandag ... 7=Zondag |
| `starttijd_uren` | Numeriek | Decimaal (bijv. 8.5 = 08:30) |
| `eindtijd_uren` | Numeriek | Eindtijd in decimale uren |
| `duur_uren` | Numeriek | Lesduur in uren |
| `verplicht` | Binair | 1 als aanwezigheid >80%, else 0 |

### Modellen Getest
1. **Linear Regression** - Baseline
2. **Ridge** - Regularisatie
3. **Random Forest** - Ensemble
4. **Gradient Boosting** - Iteratief ensemble
5. **XGBoost** - Optimized Gradient Boosting

### Output
- Model performance metrics (MAE, RMSE, R²) voor alle 5 modellen
- **MAPE scores** voor elk model (Mean Absolute Percentage Error)
- Grafieken: distributie, correlaties, feature importance
- Alle modellen opgeslagen in `models/`

---

## ml_workflow_2.ipynb - Optimalisatie & Feature Engineering

### Doel
Verbeteren van model performance door agressieve data cleaning en betere feature engineering.

### Data Verwerking (Stricter)
1. **Start**: Alle lessen met WiFi-data
2. **Filter 1**: Verwijder lessen met <5% aanwezigheid
3. **Filter 2**: Verwijder lessen met slechts 1 aanwezig persoon
   - Verwijdert ruis uit kleine groepen

**Resultaat**: Schonere dataset met meer betrouwbare patronen

### Geavanceerde Features
- **Klasgroep analyse**: Enkel vs. meerdere klasgroepen
- **Vak-specifieke statistieken**: Top 15 beste/slechtste aanwezigheidspercentages
- **Aanwezigheids%**: Gemiddelde aanwezigheid als % van inschrijvingen
- **Relatieve scores**: Aanwezigheid als % van maximaal waargenomen

### Modellen Getest
Dezelfde 5 modellen als workflow1, maar op **schonere data**.

### Selectie van Best Model
**XGBoost** geselecteerd als best model omdat:
- Laagste MAPE-waarde
- Minst gevoelig voor overfitting
- Beste performance op validatiedata

### Output
- **Best Model**: `xgb_occupancy_model.pkl` (opgeslagen)
- **Scaler**: `scaler.pkl` (StandardScaler, voor feature normalisatie)
- **Label Encoders**: Voor categorische variabelen (olod, lesgever, werkvorm, lokaal_type)

---

## voorspellingLessen.ipynb - Praktische Toepassing

### Doel
Voorspel aanwezigheid voor **specifieke toekomstige of historische lessen** door het beste XGBoost model toe te passen.

### Workflow
1. **Data laden** → Laad training-data en LabelEncoders
2. **Feature engineering** → Bouw features voor target-les
3. **Voorspelling** → XGBoost.predict()
4. **Vergelijking** → Toon voorspeld vs. daadwerkelijk (als les al plaatsgevonden)

### Geïmplementeerde Lessen

#### Sectie 1-3: Deep Learning (MC/DATA/1)
- Lesweek: Donderdag 4 December 2025
- Output: Voorspeld aantal + gemiddelde historisch

#### Sectie 4: OOSD I (PBA-TIN-TI/1H)
- Lesweek: Vrijdag 5 December 2025
- Visualisatie: Capaciteitsgat-grafiek (voorspeld vs. inschrijvingen)

#### Sectie 5: Modern Data Architectures (PBA-TIN-TI/3A3)
- Lesweek: Dinsdag 9 December 2025
- Output: Voorspeld aantal + gemiddelde

#### Sectie 6: Web Development I (PBA-TIN-TI/1D)
- Lesweek: Dinsdag 9 December 2025
- Output: Voorspeld aantal + gemiddelde

#### Sectie 7: OOSD II (PBA-TIN-TI/1F) - TOEKOMSTIGE LES
- Lesweek: Maandag 9 Februari 2026
- Bijzonder: Voorspelling voor les buiten huidigeperiode

#### Sectie 8: Web Development II (PBA-TIN-TI/1A) - TOEKOMSTIGE LES
- Lesweek: Maandag 9 Februari 2026
- Data: Manueel ingevoerd (69 inschrijvingen, 13:30-15:30)
- Opmerking: Demonstreert planning-use case voor toekomstige roosters

---

## Technische Implementatie

### Afhankelijkheden
```
pandas, numpy, scikit-learn, xgboost, matplotlib, seaborn
```

### Model Loading (voorspellingLessen.ipynb)
```python
with open(Path("models/xgb_occupancy_model.pkl"), "rb") as f:
    best_model = pickle.load(f)
```

### Feature Engineering Pattern
```python
X_lesson = pd.DataFrame([{
    'inschrijvingen': 69,
    'semester_voortgang': (target_date - semester_start).days / semester_duur,
    'olod': le_olod.transform(['Cursnaam'])[0],
    'dag_van_week': 1,  # Maandag
    'starttijd_uren': 13.5,  # 13:30
    ...
}])[feature_cols]

prediction = best_model.predict(X_lesson)[0]
```

### Safe Encoding (voor onbekende waarden)
Fallback-mechanisme voor categories niet in training-data:
- Probeer LabelEncoder.transform()
- Bij fout: gebruik mode uit historische data
- Als laatste resort: fallback naar 0

---

## Projectstructuur

```
ML/
├── ml_workflow1.ipynb                    # Fase 1: Baseline modellen + MAPE
├── ml_workflow_2.ipynb                   # Fase 2: Optimalisatie + Best Model selectie
├── voorspellingLessen.ipynb              # Fase 3: Voorspellingen in praktijk
├── models/
│   ├── xgb_occupancy_model.pkl           # ✓ BEST MODEL (XGBoost)
│   ├── scaler.pkl                        # StandardScaler
│   ├── [other models].pkl                # Random Forest, GB, etc. (backup)
├── grenzen_voorspelling.png              # Visualisatie: Trend vs. Incidents
├── requirements.txt                      # Dependencies
└── README.md                             # Dit bestand
```

---

## Workflow Gebruik

### Stap 1: Training
```bash
# Baseline models trainen
jupyter notebook ml_workflow1.ipynb

# Geoptimaliseerd model trainen
jupyter notebook ml_workflow_2.ipynb
```

### Stap 2: Voorspellingen
```bash
# Toepas best model op nieuwe lessen
jupyter notebook voorspellingLessen.ipynb
```

---

## Beheer & Onderhoud

### Model Retraining
- Update wanneer nieuw semester beschikbaar
- Controleer feature drift over tijd
- Valideer tegen nieuwe data

### Feature Updates
Bij wijzigingen in lesrooster-structuur:
1. Update feature_cols in beide workflows
2. Retrain beide modellen
3. Update Label Encoders
4. Zet nieuwe model.pkl in models/


