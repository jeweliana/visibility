"""
The spots the app knows about. To add one, copy a block and change it.

- id:              short name used in web addresses and the database.
                   Don't change it once ratings exist for the spot.
- name:            shown to people.
- latitude/longitude: where the spot is.
- noaa_station_id: the nearest NOAA tide station
                   (find one at https://tidesandcurrents.noaa.gov/map/).
- timezone:        the spot's local time zone.
- conditions_from: optional. The id of another spot whose weather, waves
                   and tides this spot uses. For spots so close to a
                   better-known one that its conditions are the best guide.
- label_side:      optional. "left" puts the name on the left of the map
                   bubble, for spots whose name would otherwise cover a
                   neighbour to their right. Leave it out for the usual right.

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
        "noaa_station_id": "1612301",  # Hanauma Bay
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
    {
        # The sandbar (Ahu o Laka) in the middle of the bay. The reef shelters
        # it, but the wave data comes from open ocean outside the reef, so
        # its wave penalty probably runs high. Ratings will tell.
        "id": "kaneohe-bay",
        "name": "Kaneohe Bay Sandbar, Oahu",
        "latitude": 21.4625,
        "longitude": -157.8120,
        "noaa_station_id": "1612480",  # Mokuoloe (Coconut Island)
        "timezone": "Pacific/Honolulu",
    },
    {
        # Patch reefs west of the sandbars, on the way to Chinaman's Hat.
        # Little-known, so there's no data of its own to go on; the sandbar
        # is a similar distance out and close by, so its conditions are used
        # as the predictor. Ratings saved here keep this spot's own id, so
        # later we can learn how the reefs differ from the sandbar.
        "id": "kaneohe-reefs",
        "name": "Kaneohe Bay Reefs, Oahu",
        "latitude": 21.4840,
        "longitude": -157.8330,
        "noaa_station_id": "1612480",  # same as the sandbar
        "timezone": "Pacific/Honolulu",
        "conditions_from": "kaneohe-bay",
        "label_side": "left",
    },
    {
        # Mokolii island, off Kualoa. Same wave-data caveat as Kaneohe Bay.
        "id": "chinamans-hat",
        "name": "Chinaman's Hat, Oahu",
        "latitude": 21.5100,
        "longitude": -157.8350,
        "noaa_station_id": "TPT2777",  # Waikane, Kaneohe Bay
        "timezone": "Pacific/Honolulu",
        "label_side": "left",
    },
    {
        "id": "mokuleia",
        "name": "Mokuleia Beach, Oahu",
        "latitude": 21.5810,
        "longitude": -158.1900,
        "noaa_station_id": "1612668",  # Haleiwa
        "timezone": "Pacific/Honolulu",
    },
    {
        # Queen's Surf Beach, Waikiki, in the Waikiki Marine Life
        # Conservation District.
        "id": "queens-beach",
        "name": "Queen's Beach, Oahu",
        "latitude": 21.2660,
        "longitude": -157.8235,
        "noaa_station_id": "1612340",  # Honolulu
        "timezone": "Pacific/Honolulu",
        "label_side": "left",
    },
    {
        # A calm, reef-protected cove at Turtle Bay.
        "id": "kuilima-cove",
        "name": "Kuilima Cove, Oahu",
        "latitude": 21.7060,
        "longitude": -157.9990,
        "noaa_station_id": "TPT2779",  # Laie Bay
        "timezone": "Pacific/Honolulu",
    },
    {
        # A sheltered bay on the Waianae coast.
        "id": "pokai-bay",
        "name": "Pokai Bay, Oahu",
        "latitude": 21.4435,
        "longitude": -158.1905,
        "noaa_station_id": "1612482",  # Waianae
        "timezone": "Pacific/Honolulu",
    },
]

# The same spots, looked up by id: SPOTS_BY_ID["lanikai"] -> the Lanikai dict.
SPOTS_BY_ID = {spot["id"]: spot for spot in SPOTS}


def conditions_spot(spot):
    """The spot whose conditions to fetch for `spot`: itself, unless it
    names another one with conditions_from."""
    if "conditions_from" in spot:
        return SPOTS_BY_ID[spot["conditions_from"]]
    return spot
