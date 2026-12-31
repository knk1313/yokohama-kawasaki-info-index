import os
from dataclasses import dataclass

from info_pipeline.database_url import with_encoded_password

REPOSITORY = "https://github.com/knk1313/yokohama-kawasaki-info-index"


@dataclass(frozen=True)
class Settings:
    database_url: str
    supabase_url: str
    service_role_key: str
    site_url: str

    @property
    def user_agent(self) -> str:
        return user_agent(self.site_url)


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"環境変数 {name} を設定してください（.env.example を参照）")
    return value


def _optional(name: str, default: str) -> str:
    return os.environ.get(name) or default


def user_agent(site: str) -> str:
    return f"yokohama-kawasaki-bot/0.1 (+{site})"


def site_url() -> str:
    return _optional("SITE_URL", REPOSITORY).rstrip("/")


def load_settings() -> Settings:
    return Settings(
        database_url=with_encoded_password(_require("DATABASE_URL")),
        supabase_url=_require("SUPABASE_URL").rstrip("/"),
        service_role_key=_require("SUPABASE_SERVICE_ROLE_KEY"),
        site_url=site_url(),
    )
