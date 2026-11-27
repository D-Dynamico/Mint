"""Settings loaded once from env / .env (§11).

All secrets, model IDs, the Graph API version, caps and thresholds live here.
Nothing else reads os.environ directly.
"""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,  # blank lines in .env.example mean "not set"
        extra="ignore",
    )

    # WhatsApp Cloud API (§3)
    wa_token: SecretStr
    wa_phone_number_id: str
    wa_app_secret: SecretStr
    wa_verify_token: SecretStr
    graph_api_version: str

    # Models (§4, §5, §6). Optional until Stage 2.
    gemini_api_key: SecretStr | None = None
    vision_model: str | None = None
    image_model: str | None = None
    gemini_timeout_seconds: float = Field(default=60.0, gt=0)  # §9: per call

    # Guards (§8)
    generation_enabled: bool = True
    daily_edit_cap: int = Field(default=60, ge=0)
    daily_vision_cap: int = Field(default=300, ge=0)
    user_jobs_per_hour: int = Field(default=5, ge=0)

    # Verification (§6.2). Set after fixture tuning.
    similarity_min: float | None = None

    @property
    def graph_base_url(self) -> str:
        return f"https://graph.facebook.com/{self.graph_api_version}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
