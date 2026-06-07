#!/root/dep2-25-26-g14/dep_venv

#Weerdata dagelijks ophalen & in de DWH steken
python3 DWH/weer.py

#Rooster filteren en verwerken
python3 api_scraping/roster_filter.py

#Script voor het vullen van DWH met roosterdata



