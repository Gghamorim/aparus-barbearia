from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, StringConstraints
from pydantic_settings import BaseSettings, SettingsConfigDict

ContactPhone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+[1-9][0-9]{6,14}$")]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    app_name: str = "Chatbot de Barbearia"
    openai_api_key: SecretStr | None = None
    openai_model: str | None = None
    supabase_url: str | None = None
    supabase_key: SecretStr | None = None
    whatsapp_access_token: SecretStr | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_verify_token: SecretStr | None = None
    whatsapp_app_secret: SecretStr | None = None
    panel_db_path: Path = Path("data/papitp.sqlite3")
    panel_utc_offset_minutes: int = Field(default=-180, ge=-840, le=840)  # Compatibilidade com arquivos .env anteriores.
    panel_secure_cookie: bool = False
    panel_contact_phone: ContactPhone | None = None
