from decimal import Decimal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Default to SQLite so the project runs with zero setup. Point at Postgres in .env
    # (see .env.example) for the real, designed-for target.
    database_url: str = "sqlite:///./payouts.db"

    advance_rate: Decimal = Decimal("0.10")     # 10% advance
    withdrawal_cooldown_hours: int = 24         # one withdrawal per 24h


settings = Settings()
