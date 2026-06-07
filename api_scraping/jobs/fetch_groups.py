import pandas as pd
from api_scraping.API_client import APIClient
from api_scraping.utils.api_logger import log_api_response

client = APIClient()

EXPECTED_COLS = ["SUBGROEPID", "SUBGROEPCODE", "DEELGROEPID", "NAAM", "EMAIL"]
LOG_EMPTY_BODIES = False

def fetch_students_for_classgroup(classgroup: str | int) -> pd.DataFrame | None:
    try:
        resp = client._request("GET", f"/students/{classgroup}")
        status = resp.status_code
        try:
            data = resp.json()
        except Exception:
            
            log_api_response(classgroup, {"non_json_body": resp.text[:500]}, status)
            return None
    except Exception as e:
        
        log_api_response(classgroup, {"error": str(e)}, None)
        return None

    
    count = 0
    if isinstance(data, dict):
        count = int(data.get("count", 0))
    if (count > 0) or (status and status >= 400) or LOG_EMPTY_BODIES:
        log_api_response(classgroup, data, status)

    
    students = data.get("students") if isinstance(data, dict) else None
    if not isinstance(students, list) or not students:
        return None

    df = pd.DataFrame(students)
    for col in EXPECTED_COLS:
        if col not in df.columns:
            df[col] = pd.NA
    df = df[EXPECTED_COLS]
    df["Classgroup"] = str(classgroup)
    return df
