import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import settings
from app.database import init_db, get_session
from app.bot.telegram_client import build_telegram_app
from app.services.scheduler import start_scheduler
from app.services.integrations.google_oauth import exchange_code_for_credentials, credentials_to_json
from app.services import financial_data
from app.services.user_service import get_or_create_user
from app.ai.llm_client import handle_user_message
from app.models import Integration, WatchlistItem, Alert, Reminder, Message

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger("atlas.main")

telegram_app = build_telegram_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()

    await telegram_app.initialize()
    await telegram_app.start()
    await telegram_app.updater.start_polling(drop_pending_updates=True)
    start_scheduler(telegram_app.bot)
    logger.info("Atlas Financial Assistant is live.")

    yield

    await telegram_app.updater.stop()
    await telegram_app.stop()
    await telegram_app.shutdown()


app = FastAPI(title="Atlas Financial Assistant", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/", response_class=HTMLResponse)
def dashboard():
    """Web dashboard — a text-only test surface for the assistant outside Telegram.
    Voice/image handling and proactive daily briefs only run through the real bot."""
    return FileResponse("app/static/index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


class ChatRequest(BaseModel):
    user_id: str
    message: str


@app.post("/api/chat")
def api_chat(req: ChatRequest):
    with get_session() as session:
        user = get_or_create_user(session, req.user_id, first_name="Web User")
        try:
            reply = handle_user_message(session, user, req.message, input_type="text")
        except Exception as e:
            logger.exception("Chat handling failed")
            return {"error": str(e)}
    return {"reply": reply}


@app.get("/api/history")
def api_history(user_id: str = Query(...)):
    with get_session() as session:
        user = get_or_create_user(session, user_id, first_name="Web User")
        rows = (
            session.query(Message)
            .filter(Message.user_id == user.id)
            .order_by(Message.created_at.asc())
            .limit(50)
            .all()
        )
        return {"messages": [{"role": m.role, "content": m.content} for m in rows]}


@app.get("/api/state")
def api_state(user_id: str = Query(...)):
    """Feeds the sidebar: profile, watchlist (with live prices), alerts, reminders, integrations."""
    with get_session() as session:
        user = get_or_create_user(session, user_id, first_name="Web User")

        watchlist_rows = (
            session.query(WatchlistItem)
            .filter(WatchlistItem.user_id == user.id, WatchlistItem.active.is_(True))
            .all()
        )
        watchlist = []
        for w in watchlist_rows:
            change_pct = None
            if w.kind == "ticker":
                quote = financial_data.get_quote(w.symbol_or_topic)
                change_pct = quote.get("change_pct")
            watchlist.append({
                "symbol_or_topic": w.symbol_or_topic,
                "kind": w.kind,
                "change_pct": change_pct,
            })

        alerts = [{"description": a.description} for a in
                   session.query(Alert).filter(Alert.user_id == user.id, Alert.active.is_(True)).all()]
        reminders = [{"description": r.description} for r in
                      session.query(Reminder).filter(Reminder.user_id == user.id, Reminder.fired.is_(False)).all()]
        integrations = [{"provider": i.provider, "status": i.status} for i in
                          session.query(Integration).filter(Integration.user_id == user.id).all()]

        return {
            "role": user.role,
            "sectors_followed": user.sectors_followed or [],
            "briefing_time": user.briefing_time,
            "watchlist": watchlist,
            "alerts": alerts,
            "reminders": reminders,
            "integrations": integrations,
        }


@app.get("/api/market")
def api_market():
    """Feeds the header ticker tape with a live market snapshot."""
    indices = financial_data.get_market_indices()
    return {"indices": [
        {"name": name, "price": q.get("price"), "change_pct": q.get("change_pct")}
        for name, q in indices.items()
    ]}


@app.get("/integrations/google/callback", response_class=HTMLResponse)
def google_oauth_callback(code: str = Query(...), state: str = Query(...)):
    """Google redirects here after the user approves access. Exchanges the code
    for tokens and marks the corresponding Integration row as connected."""
    payload = json.loads(state)
    telegram_id = payload["telegram_id"]
    provider = payload["provider"]

    creds = exchange_code_for_credentials(provider, code)
    creds_json = credentials_to_json(creds)

    with get_session() as session:
        from app.models import User
        user = session.query(User).filter(User.telegram_id == str(telegram_id)).first()
        integration = session.query(Integration).filter(
            Integration.user_id == user.id, Integration.provider == provider
        ).first()
        if not integration:
            integration = Integration(user_id=user.id, provider=provider)
            session.add(integration)
        integration.status = "connected"
        integration.credentials_json = creds_json
        from datetime import datetime
        integration.connected_at = datetime.utcnow()

    return HTMLResponse(
        f"<html><body style='font-family:sans-serif;text-align:center;padding-top:80px'>"
        f"<h2>✅ {provider.replace('_', ' ').title()} connected</h2>"
        f"<p>You can close this tab and go back to Telegram.</p></body></html>"
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)
