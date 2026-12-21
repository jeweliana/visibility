"""
The spots the app knows about. To add one, copy a block and change it.

- id:              short name used in web addresses and the database.
                   Don't change it once ratings exist for the spot.
- name:            shown to people.
- latitude/longitude: where the spot is.
- noaa_station_id: the nearest NOAA tide station
                   (find one at https://tidesandcurrents.noaa.gov/map/).
- timezone:        the spot's local time zone.

A note on the marine data: Open-Meteo's marine model covers the ocean in
squares a few miles across, and each spot gets the nearest one. For some
spots (Shark's Cove especially) that square is several miles offshore, so
its wave heights describe open-ocean swell, not what breaks at the beach.
Real ratings will show how much that matters.
"""

SPOTS = [
    {
        "id": "hanauma-bay",
        "name": "Hanauma Bay, Oahu",
        "latitude": 21.2690,
        "longitude": -157.6938,
        "noaa_station_id": "1612340",  # Honolulu
        "timezone": "Pacific/Honolulu",
    },
    {
        "id": "sharks-cove",
        "name": "Shark's Cove, Oahu",
        "latitude": 21.6545,
        "longitude": -158.0631,
        "noaa_station_id": "1612668",  # Haleiwa
        "timezone": "Pacific/Honolulu",
    },
    {
        "id": "electric-beach",
        "name": "Electric Beach, Oahu",
        "latitude": 21.3555,
        "longitude": -158.1320,
        "noaa_station_id": "1612482",  # Waianae
        "timezone": "Pacific/Honolulu",
    },
    {
        "id": "lanikai",
        "name": "Lanikai Beach, Oahu",
        "latitude": 21.3925,
        "longitude": -157.7130,
        "noaa_station_id": "1612480",  # Mokuoloe
        "timezone": "Pacific/Honolulu",
    },
]

# The same spots, looked up by id: SPOTS_BY_ID["lanikai"] -> the Lanikai dict.
SPOTS_BY_ID = {spot["id"]: spot for spot in SPOTS}
