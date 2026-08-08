"""
Runs everything that happens without the user asking:
- Personalized daily briefings at each user's chosen time
- One-off reminders (e.g. "remind me 1hr before Apple's earnings call")
- Watchlist alerts (e.g. "notify me if TSLA moves 5%")

Quality over frequency: the daily brief job skips sending anything if there's
nothing genuinely worth surfacing for that user.
"""
import logging
from datetime import datetime
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.database import get_session
from app.models import User, WatchlistItem, Alert, Reminder
from app.services import financial_data
from app.ai.llm_client import generate_daily_brief

logger = logging.getLogger("atlas.scheduler")
scheduler = AsyncIOScheduler()


def start_scheduler(bot):
    """bot: the telegram Bot instance used to push proactive messages."""
    # Check every minute for users whose briefing_time matches "now", and for due reminders/alerts.
    scheduler.add_job(_run_due_daily_briefs, CronTrigger(minute="*"), args=[bot], id="daily_briefs", replace_existing=True)
    scheduler.add_job(_run_due_reminders, CronTrigger(minute="*"), args=[bot], id="reminders", replace_existing=True)
    scheduler.add_job(_check_watchlist_alerts, CronTrigger(minute="*/15"), args=[bot], id="alerts", replace_existing=True)
    scheduler.start()
    logger.info("Scheduler started.")


async def _run_due_daily_briefs(bot):
    now_hhmm = datetime.now().strftime("%H:%M")
    with get_session() as session:
        users = session.query(User).filter(User.briefing_time == now_hhmm).all()
        for user in users:
            brief = generate_daily_brief(session, user)
            if brief and brief.strip().lower() != "skip":
                await bot.send_message(chat_id=int(user.telegram_id), text=brief)


async def _run_due_reminders(bot):
    now = datetime.utcnow()
    with get_session() as session:
        due = session.query(Reminder).filter(Reminder.fired.is_(False), Reminder.remind_at <= now).all()
        for r in due:
            await bot.send_message(chat_id=int(r.user.telegram_id), text=f"⏰ Reminder: {r.description}")
            r.fired = True


async def _check_watchlist_alerts(bot):
    with get_session() as session:
        alerts = session.query(Alert).filter(Alert.active.is_(True)).all()
        for alert in alerts:
            if not alert.symbol:
                continue
            quote = financial_data.get_quote(alert.symbol)
            change = quote.get("change_pct")
            if change is None:
                continue
            threshold = alert.threshold_pct or 5.0
            if abs(change) >= threshold:
                await bot.send_message(
                    chat_id=int(alert.user.telegram_id),
                    text=(f"🚨 {alert.symbol} moved {change:+.2f}% today — "
                          f"crossed your {threshold}% alert threshold."),
                )
                alert.last_triggered_at = datetime.utcnow()
