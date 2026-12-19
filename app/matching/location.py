"""
Work out how reachable an event is for someone living in Kerala.

Every event lands in exactly one tier:
  KERALA         offline/hybrid event in Kerala
  ONLINE         online event, or hybrid outside Kerala (can join online)
  INDIA_FAR      offline event elsewhere in India (Bengaluru, Chennai, ...)
  INDIA_UNKNOWN  offline in India but the city isn't given
  ABROAD         offline event outside India
  UNKNOWN        not enough information
"""
import re
from dataclasses import dataclass
from typing import Iterable, Optional

from app.models.hackathon import HackathonEvent

KERALA = "kerala"
ONLINE = "online"
INDIA_FAR = "india_far"
INDIA_UNKNOWN = "india_unknown"
ABROAD = "abroad"
UNKNOWN = "unknown"

# Districts, their older/English names, and well-known tech hubs/campuses
KERALA_PLACES = [
    "kerala",
    "thiruvananthapuram", "trivandrum", "technopark",
    "kollam", "quilon",
    "pathanamthitta",
    "alappuzha", "alleppey",
    "kottayam",
    "idukki",
    "ernakulam", "kochi", "cochin", "kakkanad", "infopark", "cusat",
    "thrissur", "trichur",
    "palakkad", "palghat",
    "malappuram",
    "kozhikode", "calicut",
    "wayanad",
    "kannur", "cannanore",
    "kasaragod", "kasargod",
]

INDIAN_STATES = [
    "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa",
    "gujarat", "haryana", "himachal pradesh", "jharkhand", "karnataka", "kerala",
    "madhya pradesh", "maharashtra", "manipur", "meghalaya", "mizoram", "nagaland",
    "odisha", "punjab", "rajasthan", "sikkim", "tamil nadu", "telangana", "tripura",
    "uttar pradesh", "uttarakhand", "west bengal",
    "delhi", "jammu", "kashmir", "ladakh", "puducherry", "pondicherry", "chandigarh",
]

INDIAN_CITIES = [
    "bangalore", "bengaluru", "mumbai", "new delhi", "hyderabad", "chennai",
    "kolkata", "pune", "noida", "gurgaon", "gurugram", "ahmedabad", "jaipur",
    "coimbatore", "mangalore", "mangaluru", "mysore", "mysuru", "madurai",
    "vellore", "manipal", "surat", "indore", "bhopal", "lucknow", "nagpur",
    "visakhapatnam", "vizag", "bhubaneswar", "patna", "chandigarh", "dehradun",
]

INDIA_COUNTRY_VALUES = {"india", "in", "ind", "bharat"}

# Location strings that say nothing about the place
PLACEHOLDER_LOCATIONS = {"", "in-person", "in person", "offline", "india (in-person)", "tbd", "tba"}


@dataclass(frozen=True)
class LocationInfo:
    tier: str
    label: str  # short human-readable tag for alerts and match reasons


def _has_word(text: str, words: Iterable[str]) -> Optional[str]:
    for w in words:
        if re.search(r"\b" + re.escape(w) + r"\b", text):
            return w
    return None


def _place_text(event: HackathonEvent) -> str:
    parts = [event.location, event.city, event.state, event.country]
    return " ".join(p for p in parts if p).lower()


def _place_name(event: HackathonEvent) -> str:
    parts = [p for p in [event.city, event.state] if p]
    if parts:
        return ", ".join(parts)
    loc = (event.location or "").strip()
    return loc if loc.lower() not in PLACEHOLDER_LOCATIONS else ""


def classify_location(event: HackathonEvent) -> LocationInfo:
    if event.online and not event.hybrid:
        return LocationInfo(ONLINE, "🌐 Online")

    place = _place_text(event)
    state = (event.state or "").strip().lower()
    country = (event.country or "").strip().lower()
    if country == "international":  # placeholder some adapters use when unknown
        country = ""
    name = _place_name(event)

    if state == "kerala" or _has_word(place, KERALA_PLACES):
        mode = "Hybrid in" if event.hybrid else "In"
        return LocationInfo(KERALA, f"📍 {mode} Kerala" + (f": {name}" if name else ""))

    if event.hybrid:
        return LocationInfo(ONLINE, "🌐 Hybrid, can join online" + (f" (venue: {name})" if name else ""))

    if country and country not in INDIA_COUNTRY_VALUES:
        return LocationInfo(ABROAD, f"✈️ Abroad: {name or event.country}")

    known_indian_place = _has_word(place, INDIAN_STATES) or _has_word(place, INDIAN_CITIES)
    is_india = country in INDIA_COUNTRY_VALUES or known_indian_place

    # Location doesn't say where: look for a Kerala hint in the title or organizer
    if not known_indian_place:
        hint_text = " ".join(p for p in [event.title, event.organizer] if p).lower()
        if _has_word(hint_text, KERALA_PLACES):
            return LocationInfo(KERALA, "📍 Probably in Kerala (from title/organizer)")

    if is_india:
        if known_indian_place:
            return LocationInfo(INDIA_FAR, f"🚆 Far from Kerala: {name or 'elsewhere in India'}")
        return LocationInfo(INDIA_UNKNOWN, "❓ In India, city not given")

    return LocationInfo(UNKNOWN, "❓ Location unknown")
