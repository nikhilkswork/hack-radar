import logging
from typing import Optional
from sqlalchemy.orm import Session
from app.config import settings
from app.database.schema import User, Hackathon, Notification
from app.database.crud import get_or_create_user, record_notification, log_error
from app.models.hackathon import HackathonEvent
from app.matching.matcher import match_user_preference
from app.notifications.telegram import telegram_notifier

logger = logging.getLogger("hackradar.notifications.dispatcher")


class SendBudget:
    """
    Tracks alert sending across one monitor run: a cap on messages, and a
    stop switch for when Telegram says no (bad token, heavy rate limiting).
    """

    def __init__(self, limit: int):
        self.limit = limit
        self.sent = 0
        self.held_back = 0  # matched but not sent because of the cap or a stop
        self.stop_reason: Optional[str] = None

    def can_send(self) -> bool:
        return self.stop_reason is None and self.sent < self.limit

    def stop(self, reason: str):
        if self.stop_reason is None:
            self.stop_reason = reason
            logger.error(f"Stopping Telegram alerts for this run: {reason}")


def dispatch_hackathon_notifications(
    db: Session,
    hackathon_obj: Hackathon,
    event: HackathonEvent,
    budget: Optional[SendBudget] = None,
) -> int:
    """
    Match a newly discovered hackathon against all registered active users
    and send Telegram notifications. Returns count of notifications successfully sent.

    Guards: demo events are never sent; with a budget, at most budget.limit
    messages go out per run, and sending stops if the token is rejected or
    Telegram keeps rate limiting us.
    """
    if event.is_demo or getattr(hackathon_obj, "is_demo", False):
        logger.info(f"Not sending demo event '{event.title}' to real chats.")
        return 0

    if budget is None:
        budget = SendBudget(limit=10**9)  # callers that don't pass one (tests) get no cap
    # If no users registered yet, seed default TELEGRAM_CHAT_ID from .env if present
    user_count = db.query(User).count()
    if user_count == 0 and settings.TELEGRAM_CHAT_ID:
        try:
            chat_id_int = int(settings.TELEGRAM_CHAT_ID)
            get_or_create_user(
                db=db,
                telegram_id=chat_id_int,
                username="default_admin_chat",
                first_name="Default Admin"
            )
        except Exception as e:
            logger.warning(f"Could not register default TELEGRAM_CHAT_ID: {e}")

    active_users = db.query(User).filter(User.is_active == True).all()
    if not active_users:
        logger.info("No active Telegram users found for notification.")
        return 0

    sent_count = 0
    for user in active_users:
        # Check if already notified for this event
        already_notified = db.query(Notification).filter(
            Notification.user_id == user.id,
            Notification.hackathon_id == hackathon_obj.id,
            Notification.status == "sent"
        ).first()

        if already_notified:
            continue

        # Evaluate preference matching
        is_match, reasons = match_user_preference(user, event)
        if not is_match:
            logger.debug(f"User {user.telegram_id} skipped: {reasons}")
            continue

        if not budget.can_send():
            budget.held_back += 1
            logger.info(f"Holding back '{event.title}' for user {user.telegram_id}: "
                        f"{budget.stop_reason or f'per-run cap of {budget.limit} reached'}")
            continue

        logger.info(f"User {user.telegram_id} matches '{event.title}' ({', '.join(reasons)})")

        # Send Telegram notification
        success, error_msg = telegram_notifier.send_hackathon_alert(
            chat_id=user.telegram_id,
            event=event
        )

        status_str = "sent" if success else "failed"
        record_notification(
            db=db,
            user_id=user.id,
            hackathon_id=hackathon_obj.id,
            channel="telegram",
            status=status_str,
            error_message=error_msg
        )

        if success:
            sent_count += 1
            budget.sent += 1
            logger.info(f"✅ Notification sent to Telegram user {user.telegram_id}")
        else:
            code = telegram_notifier.last_error_code
            if not telegram_notifier.token:
                budget.stop("TELEGRAM_BOT_TOKEN is not configured")
            elif code == 401:
                budget.stop("Telegram rejected the bot token (401). Check TELEGRAM_BOT_TOKEN.")
            elif code == 429:
                budget.stop("Telegram is rate limiting the bot (429).")
            elif code == 403:
                # The user blocked the bot or deleted the chat; messaging them again looks like spam.
                user.is_active = False
                db.commit()
                logger.warning(f"User {user.telegram_id} blocked the bot (403). Paused their alerts.")
            logger.error(f"❌ Failed to notify Telegram user {user.telegram_id}: {error_msg}")
            log_error(
                db=db,
                component="telegram_dispatcher",
                error_type="TelegramDeliveryError",
                message=f"Failed to deliver alert to user {user.telegram_id}: {error_msg}",
                source=event.source
            )

    return sent_count
