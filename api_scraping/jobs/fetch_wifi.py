from datetime import datetime, timedelta
import os
import pandas as pd
from api_scraping.API_client import APIClient


def run(minutes: int, out_dir: str = "data/wifi_clients"):

    #haal client op uit andere python file
    client = APIClient()
    data = client.wifi_last_minutes(minutes)
    df = pd.DataFrame(data)

    # tijd nu en tijd waar tot de fetch gaat
    end_time = datetime.now()
    start_time = end_time - timedelta(minutes=minutes)

    
    start_str = start_time.strftime("%Y-%m-%d_%H-%M")
    end_str = end_time.strftime("%Y-%m-%d_%H-%M")

    out_csv = os.path.join(out_dir, f"{start_str}_to_{end_str}.csv")

    df["start_time"] = start_time.isoformat(timespec="seconds")
    df["end_time"] = end_time.isoformat(timespec="seconds")

    df.to_csv(out_csv, index=False, encoding="utf-8")
    print(f"CSV saved to: {out_csv}")

if __name__ == "__main__":
    run(minutes=10)
