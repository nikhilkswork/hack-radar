import re
from typing import List, Tuple
from app.models.hackathon import HackathonEvent
from app.database.schema import User
from app.matching.location import (
    classify_location, KERALA, ONLINE, INDIA_FAR, INDIA_UNKNOWN, ABROAD
)

# Category synonyms and keyword mapping for robust semantic matching
CATEGORY_KEYWORDS = {
    "AI / ML": [
        "ai", "ml", "machine learning", "artificial intelligence", "deep learning",
        "genai", "generative ai", "llm", "neural", "computer vision", "nlp", "data science"
    ],
    "Web Development": [
        "web", "frontend", "backend", "full stack", "fullstack", "react", "next.js",
        "node", "vue", "angular", "javascript", "typescript", "html", "css", "django", "flask"
    ],
    "App Development": [
        "app", "mobile", "android", "ios", "flutter", "react native", "swift", "kotlin"
    ],
    "Cybersecurity": [
        "cyber", "security", "infosec", "forensics", "cryptography", "hacking", "ctf"
    ],
    "Blockchain": [
        "blockchain", "web3", "crypto", "defi", "solidity", "ethereum", "smart contract", "nft"
    ],
    "IoT": [
        "iot", "internet of things", "embedded", "sensors", "arduino", "raspberry pi"
    ],
    "Robotics": [
        "robot", "robotics", "robowars", "drone", "autonomous", "mechatronics", "bot"
    ],
    "Cloud": [
        "cloud", "aws", "azure", "gcp", "devops", "docker", "kubernetes", "serverless"
    ],
    "Data Science": [
        "data science", "data analytics", "data mining", "pandas", "analytics", "big data"
    ],
    "Open Source": [
        "open source", "opensource", "foss", "github", "git"
    ],
    "Hardware": [
        "hardware", "pcb", "electronics", "3d printing", "cad", "vlsi", "fpga"
    ],
    "Game Development": [
        "game", "gaming", "unity", "unreal", "godot", "game dev"
    ],
    "General": [
        "hackathon", "innovation", "code", "tech", "competition", "development"
    ]
}

def match_location(pref_locations: List[str], event: HackathonEvent) -> Tuple[bool, str]:
    """
    Check if event matches user location preference.

    "Kerala"        offline/hybrid events in Kerala
    "Online"        online events (and hybrid ones outside Kerala)
    "India"         any offline event in India; far ones are labelled as such
    "International" offline events outside India
    anything else   matched as text against the event's location fields
    """
    info = classify_location(event)

    if not pref_locations:
        return True, f"Location: Anywhere ({info.label})"

    loc_text = " ".join(filter(None, [
        event.location, event.city, event.state, event.country, event.title
    ])).lower()

    for target in pref_locations:
        t_low = target.lower().strip()
        if t_low == "anywhere":
            return True, f"Location: Anywhere ({info.label})"
        if t_low == "online" and info.tier == ONLINE:
            return True, f"Location: {info.label}"
        if t_low == "kerala" and info.tier == KERALA:
            return True, f"Location: {info.label}"
        if t_low == "india" and info.tier in (KERALA, INDIA_FAR, INDIA_UNKNOWN):
            return True, f"Location: {info.label}"
        if t_low == "international" and info.tier == ABROAD:
            return True, f"Location: {info.label}"
        if t_low not in ("online", "kerala", "india", "international") and t_low in loc_text:
            return True, f"Location match: {target} ({info.label})"

    return False, f"Location does not match ({info.label})"


def match_mode(pref_modes: List[str], event: HackathonEvent) -> Tuple[bool, str]:
    """Check if event mode matches user preferred modes"""
    if not pref_modes:
        return True, "Mode: any"

    if event.hybrid and "Hybrid" in pref_modes:
        return True, "Mode: Hybrid"
    if event.online and "Online" in pref_modes:
        return True, "Mode: Online"
    if not event.online and "Offline" in pref_modes:
        return True, "Mode: Offline"

    return False, "Mode does not match"


def match_category(pref_categories: List[str], event: HackathonEvent) -> Tuple[bool, str]:
    """Check if event matches user preferred categories"""
    if not pref_categories or "General" in pref_categories:
        return True, "Category: General"

    event_text = " ".join([
        event.title.lower(),
        (event.description or "").lower(),
        " ".join([c.lower() for c in event.categories]),
        " ".join([t.lower() for t in event.technologies]),
        " ".join([tag.lower() for tag in event.tags])
    ])

    for cat in pref_categories:
        if cat == "General":
            return True, "Category: General"
        
        keywords = CATEGORY_KEYWORDS.get(cat, [cat.lower()])
        for kw in keywords:
            # Use word boundary or direct search
            pattern = r"\b" + re.escape(kw) + r"\b"
            if re.search(pattern, event_text, re.IGNORECASE):
                return True, f"Category match: {cat} (via '{kw}')"

    return False, "Category does not match"


def match_prize(min_prize: float, event: HackathonEvent) -> Tuple[bool, str]:
    """Check if event meets minimum prize requirement"""
    if min_prize <= 0:
        return True, "Prize: no minimum requirement"

    if event.prize_pool_amount is not None:
        if event.prize_pool_amount >= min_prize:
            return True, f"Prize: {event.prize_pool_amount} >= {min_prize}"
        return False, f"Prize: {event.prize_pool_amount} < {min_prize}"

    # If event has no prize info and user asked for min prize, do not match
    return False, "Prize information missing or 0"


def match_user_preference(user: User, event: HackathonEvent) -> Tuple[bool, List[str]]:
    """
    Evaluate all preference criteria for a user against an event.
    Returns: (is_match, reasons)
    """
    if not user.is_active:
        return False, ["User paused alerts"]

    pref = user.preferences
    if not pref:
        # Default match everything
        return True, ["Default preferences"]

    reasons = []

    # 1. Mode Match
    mode_ok, mode_reason = match_mode(pref.modes, event)
    if not mode_ok:
        return False, [mode_reason]
    reasons.append(mode_reason)

    # 2. Location Match
    loc_ok, loc_reason = match_location(pref.locations, event)
    if not loc_ok:
        return False, [loc_reason]
    reasons.append(loc_reason)

    # 3. Category Match
    cat_ok, cat_reason = match_category(pref.categories, event)
    if not cat_ok:
        return False, [cat_reason]
    reasons.append(cat_reason)

    # 4. Prize Match
    prize_ok, prize_reason = match_prize(pref.min_prize_pool or 0.0, event)
    if not prize_ok:
        return False, [prize_reason]
    reasons.append(prize_reason)

    return True, reasons
