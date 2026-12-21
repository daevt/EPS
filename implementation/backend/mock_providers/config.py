"""Settings for the simulated providers (separate process; never imports ``app``)."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class MockSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../mock_providers.env", "mock_providers.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    MOCK_DATABASE_URL: str
    PROVIDER_BANK_HMAC_SECRET: str
    PROVIDER_GATEWAY_HMAC_SECRET: str
    TIMEOUT_MODE_DELAY_SECONDS: float = Field(8, ge=0)

    def secret_for(self, provider: str) -> str:
        return (self.PROVIDER_BANK_HMAC_SECRET if provider == "BANK"
                else self.PROVIDER_GATEWAY_HMAC_SECRET)
