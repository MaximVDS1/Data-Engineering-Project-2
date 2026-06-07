from dotenv import load_dotenv
import requests
import pandas as pd
import os
from pydantic import BaseModel
import time

#Klasse zal er voor zorgen dat pydantic library via BaseModel de input voor de token zal valideren
class Token(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    exp: float | None = None

#Waarden instellen voor de api om volgende functies herbruikbaar te maken, zorgt ervoor dat deze stap niet steeds hoeft her uitgevoerd moet worden
class APIClient:
    def __init__(self, base_url: str | None = None, timeout: int | None = None):
        load_dotenv()
        self.base_url = os.getenv("BASE_URL")
        self.timeout = timeout or os.getenv("timeout")
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})
        self._token: Token | None = None

        self._authenticate()

    #Authentication via secret in environment
    def _authenticate(self):
        response = self.session.post(
            f"{self.base_url}/auth/login",
            json={"secret": os.getenv("DEP_SECRET")},
            headers={"Content-Type": "application/json"},
            timeout= self.timeout,
        )
        response.raise_for_status()

        #Validatie van de token via zijn klasse
        self._token= Token(**response.json())

        #headers bevatten nu de bearer, waardoor de volgende api calls kunnen worden uitgevoerd
        self.session.headers.update({"Authorization": f"{self._token.token_type} {self._token.access_token}",
                                     "Accept": "application/json"})
    
    def _request(self, method: str, path: str, **kwargs):
        url = f"{self.base_url}{path}"

        for attempt in range(5):

            #request wordt gedaan adhv flexibele method en url om deze functie herbruikbaar te maken
            response = self.session.request(method, url, timeout=self.timeout, **kwargs)

            #waarschijnlijk verlopen token
            if response.status_code == 401 and attempt < 1:
                self._authenticate()
                continue
            
            #vaak voorkomende errors in API's, te veel gebruik of netwerk fout/systeem fout
            if response.status_code in (429, 500, 502, 503, 504):
                time.sleep(min(2 ** attempt +(attempt *0.1),10))
                continue
                
            response.raise_for_status()
            return response
        
        response.raise_for_status()

        
    def wifi_last_minutes(self, minutes: int):
            return self._request("GET", f"/wifi-clients/last-{minutes}-minutes").json()

    def students_by_subgroup(self, subgroup_id: str | int):
        return self._request("GET", f"/students/{subgroup_id}").json()

            

        