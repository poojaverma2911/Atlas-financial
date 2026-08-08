"""
Transcribes Telegram voice messages so they can flow through the same
conversational pipeline as text. Runs on Groq's hosted Whisper — same free
API key as the chat model, no separate provider needed.
"""
from groq import Groq
from app.config import settings


def transcribe(file_path: str) -> str:
    if not settings.groq_api_key:
        return (
            "[Voice message received, but no transcription provider is configured. "
            "Set GROQ_API_KEY in .env to enable voice — for now, could you type that?]"
        )

    client = Groq(api_key=settings.groq_api_key)
    with open(file_path, "rb") as f:
        result = client.audio.transcriptions.create(
            model=settings.groq_whisper_model,
            file=f,
        )
    return result.text
