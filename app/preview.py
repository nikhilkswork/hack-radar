"""
Dry run: fetch events from the enabled sources and show which ones a user with
the given preferences would be alerted about. Sends nothing, writes nothing.

    python -m app.preview                              # Kerala + Online (default)
    python -m app.preview --locations Kerala,Online,India
    python -m app.preview --categories "AI / ML" --show-messages
    python -m app.preview --sources devfolio,unstop
"""
import argparse
import html
import logging
import re

from app.database.schema import User, UserPreference
from app.matching.location import classify_location
from app.matching.matcher import match_user_preference
from app.notifications.telegram import format_hackathon_message
from app.sources.registry import source_registry

DEFAULT_SOURCES = ["devfolio", "unstop", "devpost", "mlh"]


def split(value: str):
    return [v.strip() for v in value.split(",") if v.strip()]


def fetch(source_names):
    events = []
    for name in source_names:
        adapter = source_registry.get_adapter(name)
        if not adapter:
            print(f"  ! unknown source '{name}'")
            continue
        try:
            raws = adapter.fetch_events()
            parsed = []
            for raw in raws:
                try:
                    parsed.append(adapter.parse_event(raw))
                except Exception as e:
                    print(f"  ! {name}: could not parse one event ({e})")
            print(f"  {name:10} {len(parsed)} events")
            events.extend(parsed)
        except Exception as e:
            print(f"  ! {name}: failed ({e})")
    return events


def as_plain_text(message: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", message))


def main():
    p = argparse.ArgumentParser(description="Preview HackRadar alerts without sending anything.")
    p.add_argument("--locations", default="Kerala,Online", help='e.g. "Kerala,Online,India" or "Anywhere"')
    p.add_argument("--modes", default="Online,Offline,Hybrid")
    p.add_argument("--categories", default="General", help='e.g. "AI / ML,Web Development"')
    p.add_argument("--min-prize", type=float, default=0.0)
    p.add_argument("--sources", default=",".join(DEFAULT_SOURCES))
    p.add_argument("--show-messages", action="store_true", help="print the full alert text for each match")
    p.add_argument("--show-skipped", action="store_true", help="also list events that did not match, with the reason")
    args = p.parse_args()

    logging.basicConfig(level=logging.WARNING)

    pref = UserPreference()
    pref.locations = split(args.locations)
    pref.modes = split(args.modes)
    pref.categories = split(args.categories)
    pref.min_prize_pool = args.min_prize
    user = User(telegram_id=0, is_active=True)
    user.preferences = pref

    print(f"Preferences: locations={pref.locations} modes={pref.modes} "
          f"categories={pref.categories} min_prize={pref.min_prize_pool}")
    print("Fetching (nothing is saved or sent)...")
    events = fetch(split(args.sources))

    matched, skipped = [], []
    for ev in events:
        ok, reasons = match_user_preference(user, ev)
        (matched if ok else skipped).append((ev, reasons))

    print(f"\n=== {len(matched)} of {len(events)} events would be sent ===")
    for ev, reasons in matched:
        start = ev.start_datetime.strftime("%d %b %Y") if ev.start_datetime else "date TBD"
        print(f"\n• {ev.title}  [{ev.source}]")
        print(f"  {classify_location(ev).label}  |  {start}")
        print(f"  {ev.registration_url or ev.url}")
        if args.show_messages:
            print("  " + "-" * 50)
            print("  " + as_plain_text(format_hackathon_message(ev)).replace("\n", "\n  "))
            print("  " + "-" * 50)

    if args.show_skipped:
        print(f"\n=== {len(skipped)} skipped ===")
        for ev, reasons in skipped:
            print(f"- {ev.title[:50]:50}  {reasons[0]}")


if __name__ == "__main__":
    main()
