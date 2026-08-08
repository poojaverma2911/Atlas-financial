from telegram.ext import Application, MessageHandler, CommandHandler, filters

from app.config import settings
from app.bot import handlers


def build_telegram_app() -> Application:
    application = Application.builder().token(settings.telegram_bot_token).build()

    # /start is Telegram's own bot-initiation mechanism — everything after is natural language.
    application.add_handler(CommandHandler("start", handlers.start))

    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handlers.handle_text))
    application.add_handler(MessageHandler(filters.VOICE, handlers.handle_voice))
    application.add_handler(MessageHandler(filters.PHOTO, handlers.handle_photo))
    application.add_handler(MessageHandler(filters.Document.ALL, handlers.handle_document))

    return application
