"""Central configuration, loaded from environment variables / .env"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Telegram
    telegram_bot_token: str = ""

    # AI (Groq — free tier, OpenAI-compatible)
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"          # text + tool-calling (production model)
    groq_vision_model: str = "qwen/qwen3.6-27b"       # used only for image/photo turns
    groq_whisper_model: str = "whisper-large-v3-turbo"  # voice transcription

    # DB
    database_url: str = "sqlite:///./data/atlas.db"

    # Financial data
    finnhub_api_key: str = ""
    alpha_vantage_api_key: str = ""
    sec_edgar_user_agent: str = "Atlas Financial Assistant (contact@example.com)"

    # Google
    google_client_secrets_file: str = "credentials.json"
    google_oauth_redirect_uri: str = "http://localhost:8000/integrations/google/callback"

    # App
    app_timezone: str = "Asia/Kolkata"
    log_level: str = "INFO"


settings = Settings()
