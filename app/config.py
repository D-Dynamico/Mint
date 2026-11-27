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
    judge_model: str | None = None  # §6.1; falls back to vision_model
    gemini_timeout_seconds: float = Field(default=60.0, gt=0)  # §9: per call

    # Guards (§8)
    generation_enabled: bool = True
    daily_edit_cap: int = Field(default=60, ge=0)
    daily_vision_cap: int = Field(default=300, ge=0)
    user_jobs_per_hour: int = Field(default=5, ge=0)
    # Real previews for WhatsApp users (§2). Off: photos are echoed (Stage 1).
    # Keep off while the Gemini key is free tier: user photos must not go to
    # the free tier (DECISIONS.md 2026-11-27).
    pipeline_enabled: bool = False
    # Testing only: save rejected previews to out/failed/ (app/debug_store.py).
    debug_save_failed: bool = False

    # Verification (§6.2). SSIM pass mark. 0.75 is a placeholder from synthetic
    # edits; retune on real edit outputs once billing works (DECISIONS.md).
    similarity_min: float = Field(default=0.75, gt=0, lt=1)
    # Above this the edit changed (almost) nothing: real edits scored 0.81-0.95,
    # a re-saved original >= 0.995 (DECISIONS.md 2026-11-27).
    similarity_max: float = Field(default=0.98, gt=0, le=1)
    # Lowest allowed SSIM of any 12% border strip, on 2px-blurred images:
    # redrawn-car failures 0.74-0.82, good edits >= 0.86 (DECISIONS.md 2026-11-28).
    edge_similarity_min: float = Field(default=0.84, gt=0, lt=1)

    @property
    def graph_base_url(self) -> str:
        return f"https://graph.facebook.com/{self.graph_api_version}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
