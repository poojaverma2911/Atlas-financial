"""
Telegram handlers. Deliberately minimal in surface area — text, voice, photo,
and document are the only entry points, per the spec (no slash commands,
inline buttons, or menus for the actual product experience).

/start is unavoidable as Telegram's own bot-initiation mechanism, so it's kept
as a single natural-language welcome rather than a form or menu.
"""
import logging
import os
import tempfile
import base64

from telegram import Update
from telegram.ext import ContextTypes

from app.database import get_session
from app.services.user_service import get_or_create_user
from app.services import voice as voice_service, documents as doc_service
from app.ai.llm_client import handle_user_message
from app.models import Document

logger = logging.getLogger("atlas.bot")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    telegram_user = update.effective_user
    with get_session() as session:
        user = get_or_create_user(session, telegram_user.id, telegram_user.first_name, telegram_user.username or "")
        # Let Claude itself drive the first message — keeps onboarding conversational, not scripted.
        reply = handle_user_message(
            session, user,
            "(system: this is a brand new conversation — greet the user naturally and begin onboarding "
            "with a single friendly question about what best describes their role.)",
        )
    await update.message.reply_text(reply)


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    telegram_user = update.effective_user
    text = update.message.text
    with get_session() as session:
        user = get_or_create_user(session, telegram_user.id, telegram_user.first_name, telegram_user.username or "")
        reply = handle_user_message(session, user, text, input_type="text")
    await update.message.reply_text(reply)


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    telegram_user = update.effective_user
    voice_file = await update.message.voice.get_file()

    with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as tmp:
        await voice_file.download_to_drive(tmp.name)
        transcript = voice_service.transcribe(tmp.name)
    os.unlink(tmp.name)

    with get_session() as session:
        user = get_or_create_user(session, telegram_user.id, telegram_user.first_name, telegram_user.username or "")
        reply = handle_user_message(session, user, transcript, input_type="voice")
    await update.message.reply_text(reply)


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Images (chart screenshots, filing pages, etc.) go to Claude as vision input."""
    telegram_user = update.effective_user
    photo = update.message.photo[-1]
    photo_file = await photo.get_file()

    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        await photo_file.download_to_drive(tmp.name)
        with open(tmp.name, "rb") as f:
            image_b64 = base64.b64encode(f.read()).decode("utf-8")
    os.unlink(tmp.name)

    caption = update.message.caption or "What do you see in this image? Give me the relevant financial takeaway."

    with get_session() as session:
        user = get_or_create_user(session, telegram_user.id, telegram_user.first_name, telegram_user.username or "")
        # Multimodal content block, OpenAI/Groq-shaped. Routed to the vision model
        # for this turn only — the conversational memory layer itself is text-based.
        content = [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
            {"type": "text", "text": caption},
        ]
        reply = handle_user_message(session, user, content, input_type="image")
    await update.message.reply_text(reply)


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Uploaded financial documents: extract, store, summarize, and let the user ask questions."""
    telegram_user = update.effective_user
    doc = update.message.document
    tg_file = await doc.get_file()

    os.makedirs("data/uploads", exist_ok=True)
    local_path = os.path.join("data/uploads", f"{telegram_user.id}_{doc.file_name}")
    await tg_file.download_to_drive(local_path)

    extracted = doc_service.extract_text(local_path)
    doc_type = doc_service.classify_doc_type(doc.file_name, extracted[:2000])

    with get_session() as session:
        user = get_or_create_user(session, telegram_user.id, telegram_user.first_name, telegram_user.username or "")
        record = Document(
            user_id=user.id, file_name=doc.file_name, file_path=local_path,
            doc_type=doc_type, extracted_text=extracted,
        )
        session.add(record)
        session.flush()

        prompt = (
            f"(system: the user just uploaded '{doc.file_name}', classified as {doc_type}. "
            f"Here is the extracted content, truncated if long:\n\n{extracted[:15000]}\n\n"
            f"Give a concise executive summary — key figures, notable changes, and anything a "
            f"finance professional should flag. Then invite them to ask follow-up questions.)"
        )
        reply = handle_user_message(session, user, prompt, input_type="document")
        record.summary = reply
        session.flush()

    await update.message.reply_text(reply)
