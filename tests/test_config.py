import pytest

from app.config import Settings


def test_local_settings_generate_distinct_ephemeral_secrets():
    first = Settings()
    second = Settings()

    assert len(first.secret_key) >= 32
    assert first.secret_key != second.secret_key


@pytest.mark.parametrize(
    "secret_key",
    ["", "short", "replace-with-a-random-secret-of-at-least-32-characters"],
)
def test_production_settings_reject_missing_or_placeholder_secrets(secret_key):
    with pytest.raises(ValueError, match="explicitly configured"):
        Settings(environment="production", secret_key=secret_key)


def test_production_settings_accept_a_configured_long_secret():
    settings = Settings(
        environment="production",
        secret_key="a-unique-production-secret-key-that-is-at-least-32-characters",
    )

    assert settings.secret_key.startswith("a-unique-production-")
