from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    environment: str = "production"
    domain: str = ""
    public_base_url: str = ""
    webhook_path: str = "/webhook"
    max_bot_token: str = ""
    max_webhook_secret: str = ""
    gigachat_credentials: str = ""
    gigachat_scope: str = "GIGACHAT_API_PERS"
    database_url: str = ""
