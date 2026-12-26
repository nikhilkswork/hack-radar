"""Guards that keep the bot from looking like spam (see CLAUDE.md "Rules for alerts")."""
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.session import Base
from app.database.crud import get_or_create_user, upsert_hackathon
from app.database.schema import User, Notification
from app.models.hackathon import HackathonEvent
from app.notifications import sender
from app.notifications.sender import dispatch_hackathon_notifications, SendBudget
from app.notifications.telegram import TelegramNotifier


# ---------- helpers ----------

@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


def make_event(n, is_demo=False):
    return HackathonEvent(
        source="test", source_event_id=f"e{n}", title=f"Online Hack {n}",
        url=f"https://x.test/{n}", location="Online", online=True, is_demo=is_demo,
    )


def add_users(db, *ids):
    for tid in ids:
        get_or_create_user(db, telegram_id=tid, username=f"u{tid}")


class FakeNotifier:
    """Stands in for telegram_notifier; returns scripted results."""

    def __init__(self, results=None, token="fake-token"):
        self.token = token
        self.results = list(results or [])
        self.calls = []
        self.last_error_code = None

    def send_hackathon_alert(self, chat_id, event):
        self.calls.append((chat_id, event.title))
        ok, err, code = self.results.pop(0) if self.results else (True, None, None)
        self.last_error_code = code
        return ok, err


class FakeResponse:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


# ---------- dispatcher guards ----------

def test_demo_events_are_never_sent(db):
    add_users(db, 1)
    ev = make_event(1, is_demo=True)
    h, _, _ = upsert_hackathon(db, ev.to_dict())
    fake = FakeNotifier()
    with patch.object(sender, "telegram_notifier", fake):
        assert dispatch_hackathon_notifications(db, h, ev) == 0
    assert fake.calls == []


def test_cap_limits_messages_per_run(db):
    add_users(db, 1)
    budget = SendBudget(limit=3)
    fake = FakeNotifier()
    with patch.object(sender, "telegram_notifier", fake):
        for n in range(8):
            ev = make_event(n)
            h, _, _ = upsert_hackathon(db, ev.to_dict())
            dispatch_hackathon_notifications(db, h, ev, budget)
    assert len(fake.calls) == 3
    assert budget.sent == 3
    assert budget.held_back == 5


def test_invalid_token_stops_all_sending_but_does_not_raise(db):
    add_users(db, 1, 2)
    budget = SendBudget(limit=10)
    fake = FakeNotifier(results=[(False, "Unauthorized", 401)])
    with patch.object(sender, "telegram_notifier", fake):
        for n in range(3):
            ev = make_event(n)
            h, _, _ = upsert_hackathon(db, ev.to_dict())
            dispatch_hackathon_notifications(db, h, ev, budget)
    assert len(fake.calls) == 1  # only the first attempt
    assert "401" in budget.stop_reason


def test_rate_limit_stops_sending_for_the_run(db):
    add_users(db, 1)
    budget = SendBudget(limit=10)
    fake = FakeNotifier(results=[(True, None, None), (False, "Too Many Requests", 429)])
    with patch.object(sender, "telegram_notifier", fake):
        for n in range(5):
            ev = make_event(n)
            h, _, _ = upsert_hackathon(db, ev.to_dict())
            dispatch_hackathon_notifications(db, h, ev, budget)
    assert len(fake.calls) == 2
    assert "429" in budget.stop_reason


def test_user_who_blocked_bot_gets_paused(db):
    add_users(db, 1, 2)
    fake = FakeNotifier(results=[(False, "Forbidden: bot was blocked by the user", 403), (True, None, None)])
    ev = make_event(1)
    h, _, _ = upsert_hackathon(db, ev.to_dict())
    with patch.object(sender, "telegram_notifier", fake):
        sent = dispatch_hackathon_notifications(db, h, ev, SendBudget(limit=10))
    assert sent == 1
    assert db.query(User).filter_by(telegram_id=1).one().is_active is False
    assert db.query(User).filter_by(telegram_id=2).one().is_active is True


def test_same_event_is_sent_to_a_user_only_once(db):
    add_users(db, 1)
    ev = make_event(1)
    h, _, _ = upsert_hackathon(db, ev.to_dict())
    fake = FakeNotifier()
    with patch.object(sender, "telegram_notifier", fake):
        dispatch_hackathon_notifications(db, h, ev)
        dispatch_hackathon_notifications(db, h, ev)
    assert len(fake.calls) == 1
    assert db.query(Notification).count() == 1


def test_missing_token_stops_after_first_failure(db):
    add_users(db, 1)
    budget = SendBudget(limit=10)
    fake = FakeNotifier(results=[(False, "TELEGRAM_BOT_TOKEN is not configured", None)], token="")
    with patch.object(sender, "telegram_notifier", fake):
        for n in range(3):
            ev = make_event(n)
            h, _, _ = upsert_hackathon(db, ev.to_dict())
            dispatch_hackathon_notifications(db, h, ev, budget)
    assert len(fake.calls) == 1
    assert "not configured" in budget.stop_reason


# ---------- Telegram client ----------

def make_client():
    sleeps = []
    clock = iter(range(0, 10_000, 100))  # each call is 100s later: no pacing sleeps
    client = TelegramNotifier(token="123:abc", sleep=sleeps.append, clock=lambda: next(clock))
    return client, sleeps


def test_client_waits_for_retry_after_then_succeeds():
    client, sleeps = make_client()
    responses = [
        FakeResponse(429, {"ok": False, "error_code": 429, "description": "Too Many Requests",
                           "parameters": {"retry_after": 3}}),
        FakeResponse(200, {"ok": True}),
    ]
    with patch("app.notifications.telegram.requests.post", side_effect=responses):
        ok, err = client.send_message(1, "hi")
    assert ok is True
    assert 4 in sleeps  # retry_after + 1


def test_client_gives_up_on_long_retry_after():
    client, sleeps = make_client()
    resp = FakeResponse(429, {"ok": False, "error_code": 429, "parameters": {"retry_after": 600}})
    with patch("app.notifications.telegram.requests.post", return_value=resp) as post:
        ok, err = client.send_message(1, "hi")
    assert ok is False
    assert client.last_error_code == 429
    assert post.call_count == 1
    assert 601 not in sleeps


def test_client_stops_for_good_after_401():
    client, _ = make_client()
    resp = FakeResponse(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
    with patch("app.notifications.telegram.requests.post", return_value=resp) as post:
        assert client.send_message(1, "hi")[0] is False
        assert client.send_message(2, "hi")[0] is False
    assert post.call_count == 1
    assert client.auth_failed is True


def test_client_does_not_retry_403():
    client, _ = make_client()
    resp = FakeResponse(403, {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked by the user"})
    with patch("app.notifications.telegram.requests.post", return_value=resp) as post:
        ok, _ = client.send_message(1, "hi")
    assert ok is False
    assert post.call_count == 1
    assert client.last_error_code == 403


def test_client_spaces_out_messages():
    sleeps = []
    t = [0.0]
    client = TelegramNotifier(token="123:abc", sleep=sleeps.append, clock=lambda: t[0])
    with patch("app.notifications.telegram.requests.post", return_value=FakeResponse(200, {"ok": True})):
        client.send_message(1, "a")
        t[0] += 0.2  # next send only 0.2s later
        client.send_message(1, "b")
    assert sleeps and sleeps[0] == pytest.approx(0.9)
