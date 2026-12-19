import pytest

from app.models.hackathon import HackathonEvent
from app.matching.location import (
    classify_location, KERALA, ONLINE, INDIA_FAR, INDIA_UNKNOWN, ABROAD, UNKNOWN
)
from app.matching.matcher import match_location
from app.notifications.telegram import format_hackathon_message
from app.sources.unstop import UnstopSourceAdapter


def ev(title="Some Hack", location=None, city=None, state=None, country=None,
       online=False, hybrid=False, organizer=None):
    return HackathonEvent(
        source="test", source_event_id=title, title=title, url="https://x.test",
        location=location, city=city, state=state, country=country,
        online=online, hybrid=hybrid, organizer=organizer,
    )


# Shapes taken from real Devfolio / Unstop / MLH / Devpost data
@pytest.mark.parametrize("event,tier", [
    (ev(location="Online", online=True), ONLINE),
    (ev(location="Myladi, Kerala, India", city="Myladi", state="Kerala", country="India"), KERALA),
    (ev(location="Kozhikode", country="India"), KERALA),
    (ev(location="Calicut, India"), KERALA),
    (ev(location="Trivandrum"), KERALA),
    (ev(location="Kochi", hybrid=True), KERALA),
    (ev(location="Pune, Maharashtra, India", city="Pune", state="Maharashtra", country="India"), INDIA_FAR),
    (ev(location="Bengaluru, Karnataka, IN", city="Bengaluru", state="Karnataka", country="India"), INDIA_FAR),
    (ev(location="Chennai, Tamil Nadu, India", city="Chennai", state="Tamil Nadu", country="India"), INDIA_FAR),
    (ev(location="India (In-Person)", country="India"), INDIA_UNKNOWN),
    (ev(location="Waterloo, Ontario, CA", city="Waterloo", state="Ontario", country="CA"), ABROAD),
    (ev(location="Chang Wat Chiang Mai, Thailand", state="Chang Wat Chiang Mai", country="Thailand"), ABROAD),
    (ev(location="In-Person"), UNKNOWN),
    (ev(location="Bangalore", hybrid=True), ONLINE),  # hybrid outside Kerala: join online
])
def test_classify_location(event, tier):
    assert classify_location(event).tier == tier


def test_kerala_hint_from_title_or_organizer_when_location_is_blank():
    assert classify_location(ev(title="Hack Kochi 2027", location="In-Person")).tier == KERALA
    assert classify_location(ev(location="India (In-Person)", country="India",
                                organizer="Government Engineering College, Thrissur")).tier == KERALA


def test_title_hint_does_not_override_a_real_location():
    e = ev(title="Kerala Devs Meetup", location="Pune, Maharashtra, India",
           city="Pune", state="Maharashtra", country="India")
    assert classify_location(e).tier == INDIA_FAR


def test_kerala_words_need_whole_word_match():
    # "kollam" inside another word, "cusat" etc. must not trigger on substrings
    assert classify_location(ev(location="Kollamarket Road, Pune", city="Pune", country="India")).tier == INDIA_FAR


def test_far_label_names_the_city():
    e = ev(location="Bengaluru, Karnataka, India", city="Bengaluru", state="Karnataka", country="India")
    assert "Far from Kerala" in classify_location(e).label
    assert "Bengaluru" in classify_location(e).label


def test_kerala_plus_online_preference():
    prefs = ["Kerala", "Online"]
    assert match_location(prefs, ev(location="Kochi, Kerala", state="Kerala"))[0] is True
    assert match_location(prefs, ev(location="Online", online=True))[0] is True
    assert match_location(prefs, ev(location="Chennai, Tamil Nadu", state="Tamil Nadu", country="India"))[0] is False
    assert match_location(prefs, ev(location="Austin, TX", country="US"))[0] is False


def test_india_preference_includes_far_events_with_label():
    ok, reason = match_location(["India"], ev(location="Chennai, Tamil Nadu, India",
                                              city="Chennai", state="Tamil Nadu", country="India"))
    assert ok is True
    assert "Far from Kerala" in reason


def test_kerala_preference_no_longer_matches_title_substring_elsewhere():
    # Before: "kerala" anywhere in the title matched. Now the venue decides.
    e = ev(title="Kerala Devs Meetup", location="Pune, Maharashtra, India",
           city="Pune", state="Maharashtra", country="India")
    assert match_location(["Kerala"], e)[0] is False


def test_alert_message_shows_reach_line():
    msg = format_hackathon_message(ev(location="Kochi, Kerala, India", city="Kochi", state="Kerala", country="India"))
    assert "Reach:" in msg
    assert "In Kerala" in msg


def test_unstop_reads_city_and_state_from_address():
    raw = {
        "id": 1, "title": "DotSlash 10.0", "public_url": "hackathons/dotslash",
        "region": "offline", "organisation": {"name": "SVNIT Surat"},
        "address_with_country_logo": {"city": "Surat", "state": "Gujarat", "country": {"name": "India"}},
        "locations": [], "prizes": [], "filters": [], "required_skills": [],
    }
    e = UnstopSourceAdapter().parse_event(raw)
    assert (e.city, e.state, e.country) == ("Surat", "Gujarat", "India")
    assert e.location == "Surat, Gujarat, India"
    assert classify_location(e).tier == INDIA_FAR


MLH_CARD = """
<a href="https://s3.hackprix.tech/?utm_source=mlh" itemscope itemtype="https://schema.org/Event">
  <meta content="https://s3.hackprix.tech/" itemprop="url"/>
  <meta content="https://schema.org/OfflineEventAttendanceMode" itemprop="eventAttendanceMode"/>
  <meta content="2026-06-13T12:00:00Z" itemprop="startDate"/>
  <div itemprop="location" itemscope itemtype="https://schema.org/Place" style="display:none">
    <span itemprop="name">Hyderabad<!-- -->, Telangana</span>
    <div itemprop="address" itemscope itemtype="https://schema.org/PostalAddress">
      <meta content="Hyderabad" itemprop="addressLocality"/>
      <meta content="Telangana" itemprop="addressRegion"/>
      <meta content="IN" itemprop="addressCountry"/>
    </div>
  </div>
  <h4>HackPrix Season 3</h4>
</a>
"""


def test_mlh_reads_title_from_heading_and_address_from_meta(monkeypatch):
    from app.sources.mlh import MLHSourceAdapter

    class Resp:
        text = MLH_CARD

    adapter = MLHSourceAdapter()
    monkeypatch.setattr(adapter, "request", lambda *a, **k: Resp())
    raw = adapter.fetch_events()[0]
    e = adapter.parse_event(raw)
    assert e.title == "HackPrix Season 3"
    assert (e.city, e.state, e.country) == ("Hyderabad", "Telangana", "India")
    assert classify_location(e).tier == INDIA_FAR
