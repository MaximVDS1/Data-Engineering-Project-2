import pandas as pd
import numpy as np
import psycopg2
from dotenv import load_dotenv
import os
from datetime import datetime, timedelta

class OccupancyFeatureEngineer:
    def __init__(self, db_host=None, db_port=None, db_name=None, db_user=None, db_password=None):
        """
        Feature engineering vanuit PostgreSQL DWH
        Als geen credentials worden meegegeven, worden ze uit .env geladen
        """
        load_dotenv()
        
        self.db_host = db_host or os.getenv("DB_HOST")
        self.db_port = db_port or os.getenv("DB_PORT")
        self.db_name = db_name or os.getenv("DB_NAME", "aanwezigheid")
        self.db_user = db_user or os.getenv("DB_USER")
        self.db_password = db_password or os.getenv("DB_PASSWORD")
        
        self.conn = None
        self.features_df = None
        
    def connect_db(self):
        """Verbind met de PostgreSQL database"""
        if self.conn is None or self.conn.closed:
            self.conn = psycopg2.connect(
                host=self.db_host,
                port=self.db_port,
                database=self.db_name,
                user=self.db_user,
                password=self.db_password
            )
        return self.conn
    
    def load_data_from_dwh(self, start_date='2025-09-25', end_date=None):
        """
        Laad lesrooster en WiFi aanwezigheid data uit DWH
        Inclusief klasgroep informatie (subgroep, deelgroep)
        """
        conn = self.connect_db()
        
        end_filter = f"AND dd_start.datum <= '{end_date}'" if end_date else ""
        
        # Query inclusief ingeschreven studenten via student_klasgroep
        # Let op: we filteren op academiejaar om geen studenten van vorige jaren mee te tellen
        query = f"""
        SELECT 
            fl.leskey,
            dl.code as lokaal,
            dd_start.datum as datum,
            dt_start.volledigetijd as starttijd,
            dt_eind.volledigetijd as eindtijd,
            EXTRACT(ISODOW FROM dd_start.datum) as dag_van_week,
            dt_start.uur as uur_van_dag,
            EXTRACT(EPOCH FROM (dt_eind.volledigetijd - dt_start.volledigetijd))/3600 as duur_uren,
            dl.capaciteit as max_capaciteit,
            dl.categorie as lokaal_type,
            fl.werkvorm as werkvorm,
            olod.naam as olod_naam,
            STRING_AGG(DISTINCT kg.subgroepcode, ', ' ORDER BY kg.subgroepcode) as klasgroepen,
            COUNT(DISTINCT CASE WHEN fk.subgroepkey IS NOT NULL THEN fk.subgroepkey END) as aantal_klasgroepen,
            fl.docentid as lesgevers,
            COUNT(DISTINCT sk.studentkey) as inschrijvingen,
            CASE 
                WHEN COUNT(DISTINCT fa.studentkey) > 0 THEN COUNT(DISTINCT fa.studentkey)
                ELSE NULL 
            END as wifi_aanwezigheid,
            CASE WHEN COUNT(fa.studentkey) > 0 THEN TRUE ELSE FALSE END as heeft_wifi_data
        FROM factlesrooster fl
        JOIN dimdatum dd_start ON fl.datumkey = dd_start.datumkey
        JOIN dimtijd dt_start ON fl.begintijdkey = dt_start.tijdkey
        JOIN dimtijd dt_eind ON fl.eindtijdkey = dt_eind.tijdkey
        JOIN dimlokaal dl ON fl.lokaalkey = dl.lokaalkey
        JOIN dimolod olod ON fl.olodkey = olod.olodkey
        JOIN factlesrooster_klasgroep fk ON fl.leskey = fk.leskey
        JOIN dimklasgroep kg ON fk.subgroepkey = kg.subgroepkey
        LEFT JOIN student_klasgroep sk ON sk.subgroepkey = kg.subgroepkey
        LEFT JOIN factaanwezigheid fa ON fa.leskey = fl.leskey AND fa.studentkey = sk.studentkey
        WHERE dd_start.datum >= '{start_date}'
          {end_filter}
          AND fl.status = 'Confirmed'
          AND dl.capaciteit > 0
        GROUP BY 
            fl.leskey, dl.code, dd_start.datum, dt_start.volledigetijd, dt_eind.volledigetijd,
            dt_start.uur, dl.capaciteit, dl.categorie, fl.werkvorm, olod.naam, fl.docentid
        ORDER BY dd_start.datum, dt_start.volledigetijd
        """
        
        self.features_df = pd.read_sql(query, conn)
        print(f"✅ Geladen: {len(self.features_df):,} lessen uit DWH")
        print(f"   Periode: {self.features_df['datum'].min()} t/m {self.features_df['datum'].max()}")
        print(f"   Lessen met WiFi data: {self.features_df['heeft_wifi_data'].sum():,}")
        
        return self.features_df
        
    def save_features_to_csv(self, output_path='occupancy_features.csv'):
        """
        Sla de geladen features op als CSV
        """
        if self.features_df is None:
            raise ValueError("Eerst data laden met load_data_from_dwh()")
        
        # Zorg dat de directory bestaat
        import os
        output_dir = os.path.dirname(output_path)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
        
        self.features_df.to_csv(output_path, index=False)
        print(f"\n💾 Features opgeslagen: {os.path.abspath(output_path)}")
        print(f"   Aantal rijen: {len(self.features_df):,}")
        print(f"   Aantal kolommen: {len(self.features_df.columns)}")
        
        return output_path
    
    def close(self):
        """Sluit database connectie"""
        if self.conn and not self.conn.closed:
            self.conn.close()
            print("✅ Database connectie gesloten")
    
    def create_occupancy_features(self):
        self.load_data()
        
        if self.wifi_df is None or self.reservations_df is None:
            return None
        
        reservations = self.reservations_df[self.reservations_df['Status'] == 'Confirmed'].copy()
        reservations = reservations[reservations['Rooms'].notna()].copy()
        reservations['Start'] = pd.to_datetime(reservations['Start'])
        reservations['End'] = pd.to_datetime(reservations['End'])
        
        reservations['dag_van_week'] = reservations['Start'].dt.dayofweek + 1
        reservations['uur_van_dag'] = reservations['Start'].dt.hour
        reservations['duur_uren'] = (reservations['End'] - reservations['Start']).dt.total_seconds() / 3600
        
        wifi_occupancy = self.process_wifi_occupancy()
        capacity_features = self.get_room_capacity()
        
        features_df = reservations.merge(
            capacity_features, 
            left_on='Rooms', 
            right_on='lokaal', 
            how='left'
        )
        
        if not wifi_occupancy.empty:
            features_df['heeft_wifi_data'] = True
            features_df['gem_wifi_aanwezigheid'] = wifi_occupancy['aanwezige_personen'].mean()
        else:
            features_df['heeft_wifi_data'] = False
            features_df['gem_wifi_aanwezigheid'] = 0
            
        features_df['capaciteit'] = features_df['capaciteit'].fillna(30)
        features_df['bezettingsgraad'] = (features_df['gem_wifi_aanwezigheid'] / features_df['capaciteit']) * 100
        features_df['bezettingsgraad'] = features_df['bezettingsgraad'].clip(0, 100)
        
        features_df['capaciteit_categorie'] = 'onbekend'
        features_df.loc[features_df['capaciteit'] <= 20, 'capaciteit_categorie'] = 'klein'
        features_df.loc[features_df['capaciteit'].between(21, 50), 'capaciteit_categorie'] = 'medium' 
        features_df.loc[features_df['capaciteit'] > 50, 'capaciteit_categorie'] = 'groot'
        
        output_columns = [
            'Rooms', 'Start', 'End', 'Classgroups',
            'dag_van_week', 'uur_van_dag', 'duur_uren',
            'capaciteit', 'lokaal_type', 'oppervlakte', 'capaciteit_categorie',
            'gem_wifi_aanwezigheid', 'bezettingsgraad', 'heeft_wifi_data'
        ]
        
        existing_columns = [col for col in output_columns if col in features_df.columns]
        final_features = features_df[existing_columns].copy()
        
        final_features.to_csv(f"{self.data_path}features/occupancy_features.csv", index=False)
        
        return final_features

if __name__ == "__main__":
    # Initialiseer feature engineer (leest credentials uit .env)
    engineer = OccupancyFeatureEngineer()
    
    # Laad data uit DWH vanaf 25 september 2025
    features = engineer.load_data_from_dwh(start_date='2025-09-25')
    
    # Sla op als CSV in de juiste map
    output_path = os.path.join(os.path.dirname(__file__), 'occupancy_features.csv')
    engineer.save_features_to_csv(output_path)
    
    # Sluit connectie
    engineer.close()
    
    print("\n✨ Klaar! Features zijn opgeslagen in data/features/occupancy_features.csv")