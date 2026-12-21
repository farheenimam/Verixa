from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    public_url: str = "http://localhost:8000"
    secret_key: str
    webhook_secret: str
    database_url: str = "postgresql+psycopg://verixa:verixa@localhost:5432/verixa"
    totp_encryption_key: str = ""  # a Fernet key for two-step verification secrets, see .env.example

    # Email for forgot password links. With SMTP_HOST empty, the link is printed in the server console instead.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""

    # T-046: where Run Now runs the Test Library. Empty means Run Now is off. Must look like staging (not production).
    staging_base_url: str = ""
    run_time_limit_minutes: int = Field(30, ge=1, le=24 * 60)  # T-054: each of the UI and the API run stops after this

    # T-073: the Jira fallback (one site, an email and an API token) for when no account has Jira linked. Empty is off
    jira_base_url: str = ""
    jira_email: str = ""
    jira_api_token: str = ""

    github_client_id: str
    github_client_secret: str
    atlassian_client_id: str
    atlassian_client_secret: str

    @field_validator("secret_key", "webhook_secret")
    @classmethod
    def long_enough(cls, value: str) -> str:
        """An empty key would let anyone forge a session cookie or a webhook delivery, so the server refuses to start."""
        if len(value.strip()) < 16:
            raise ValueError("must be a long random string. See .env.example for how to generate one")
        return value

    @field_validator("public_url")
    @classmethod
    def no_trailing_slash(cls, url: str) -> str:
        return url.rstrip("/")  # callback and webhook addresses are built by adding a path to it

    @field_validator("database_url")
    @classmethod
    def use_psycopg(cls, url: str) -> str:
        """Neon hands out postgresql:// addresses, which SQLAlchemy reads as psycopg2. We install psycopg 3,
        so the same address the agents use works here unchanged."""
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url


settings = Settings()
