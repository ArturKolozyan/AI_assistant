from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    max_bot_token: str = ""
    max_webhook_secret: str = ""
    gigachat_credentials: str = ""
    database_url: str = ""
