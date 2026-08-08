from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Boolean, ForeignKey, Float, JSON
)
from sqlalchemy.orm import relationship

from app.database import Base


class User(Base):
    """One row per Telegram user. Central place for profile + preferences + memory."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    telegram_id = Column(String, unique=True, index=True, nullable=False)
    first_name = Column(String, default="")
    username = Column(String, default="")

    # Onboarding / profile
    onboarding_stage = Column(String, default="not_started")
    # not_started -> asked_role -> asked_interests -> asked_alerts ->
    # asked_briefing_time -> offered_integrations -> completed
    role = Column(String, default="")                 # investor / analyst / founder / student / etc
    sectors_followed = Column(JSON, default=list)      # ["AI", "Semiconductors"]
    briefing_time = Column(String, default="")          # "08:00"
    briefing_timezone = Column(String, default="Asia/Kolkata")
    additional_verticals = Column(JSON, default=list)   # optional non-finance interests

    # Freeform personalization memory, continuously updated by the AI layer.
    # e.g. {"likes_short_answers": true, "prefers_charts": false, "recurring_questions": [...]}
    memory_notes = Column(JSON, default=dict)

    created_at = Column(DateTime, default=datetime.utcnow)

    messages = relationship("Message", back_populates="user", cascade="all, delete-orphan")
    watchlist_items = relationship("WatchlistItem", back_populates="user", cascade="all, delete-orphan")
    documents = relationship("Document", back_populates="user", cascade="all, delete-orphan")
    integrations = relationship("Integration", back_populates="user", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="user", cascade="all, delete-orphan")
    reminders = relationship("Reminder", back_populates="user", cascade="all, delete-orphan")


class Message(Base):
    """Conversation history — used both for chat context and long-term memory extraction."""
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    role = Column(String, nullable=False)   # "user" | "assistant"
    content = Column(Text, nullable=False)
    input_type = Column(String, default="text")  # text | voice | image | document
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="messages")


class WatchlistItem(Base):
    """Companies / tickers / topics the user wants monitored."""
    __tablename__ = "watchlist_items"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    symbol_or_topic = Column(String, nullable=False)   # "TSLA", "AAPL", "AI regulation"
    kind = Column(String, default="ticker")             # ticker | topic | sector
    notify_on = Column(JSON, default=list)               # ["major_news", "sec_filing", "price_move_5pct"]
    price_move_threshold_pct = Column(Float, nullable=True)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="watchlist_items")


class Document(Base):
    """Uploaded financial documents (reports, filings, decks) and their extracted summaries."""
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    file_name = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    doc_type = Column(String, default="unknown")   # annual_report | earnings_deck | filing | other
    extracted_text = Column(Text, default="")
    summary = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="documents")


class Integration(Base):
    """Connected third-party accounts (Gmail, Calendar, Drive, Sheets)."""
    __tablename__ = "integrations"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    provider = Column(String, nullable=False)   # gmail | google_calendar | google_drive | google_sheets
    status = Column(String, default="not_connected")  # not_connected | pending | connected | revoked
    credentials_json = Column(Text, default="")  # encrypted/serialized OAuth token in production
    connected_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="integrations")


class Alert(Base):
    """Custom market/event alerts, e.g. 'notify if TSLA moves 5% in a day'."""
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    description = Column(String, nullable=False)
    symbol = Column(String, nullable=True)
    condition_type = Column(String, default="price_move")  # price_move | news | filing | earnings
    threshold_pct = Column(Float, nullable=True)
    active = Column(Boolean, default=True)
    last_triggered_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="alerts")


class Reminder(Base):
    """One-off reminders, e.g. 'remind me 1hr before Apple's earnings call'."""
    __tablename__ = "reminders"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    description = Column(String, nullable=False)
    remind_at = Column(DateTime, nullable=False)
    fired = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="reminders")
