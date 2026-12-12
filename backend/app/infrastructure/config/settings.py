from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    max_bot_token: str = ""
    max_webhook_secret: str = ""
    max_bot_username: str = ""
    gigachat_credentials: str = ""
    database_url: str = ""
    platform_api_base: str = "https://green.ano-cst.ru"
    platform_service_token: str = ""
    mcp_token: str = ""
