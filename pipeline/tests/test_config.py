import pytest

from info_pipeline.config import load_settings

REQUIRED = {
    "DATABASE_URL": "postgresql://example",
    "SUPABASE_URL": "https://example.supabase.co/",
    "SUPABASE_SERVICE_ROLE_KEY": "key",
}
REPOSITORY = "https://github.com/knk1313/yokohama-kawasaki-info-index"


@pytest.fixture
def env(monkeypatch):
    monkeypatch.delenv("SITE_URL", raising=False)
    for name, value in REQUIRED.items():
        monkeypatch.setenv(name, value)
    return monkeypatch


def test_until_the_site_has_an_address_the_bot_introduces_itself_with_the_public_repository(env):
    settings = load_settings()
    assert settings.site_url == REPOSITORY
    assert settings.user_agent == f"yokohama-kawasaki-bot/0.1 (+{REPOSITORY})"


def test_treats_an_empty_site_url_as_unset_since_workflows_pass_missing_variables_as_empty_strings(env):
    env.setenv("SITE_URL", "")
    assert load_settings().site_url == REPOSITORY


def test_uses_the_given_site_url(env):
    env.setenv("SITE_URL", "https://example.org/")
    settings = load_settings()
    assert settings.site_url == "https://example.org"
    assert settings.user_agent == "yokohama-kawasaki-bot/0.1 (+https://example.org)"


def test_a_database_password_with_symbols_can_be_registered_without_encoding_it(env):
    env.setenv("DATABASE_URL", "postgresql://user:a#b@example.org:5432/postgres")
    assert load_settings().database_url == "postgresql://user:a%23b@example.org:5432/postgres"


def test_stops_with_a_message_when_a_required_setting_is_empty(env):
    env.setenv("DATABASE_URL", "")
    with pytest.raises(SystemExit, match="DATABASE_URL"):
        load_settings()
