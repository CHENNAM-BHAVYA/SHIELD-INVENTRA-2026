"""Environment-backed application settings."""

from dataclasses import dataclass
from pathlib import Path
import os
import secrets

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    environment: str = "development"
    secret_key: str = ""
    database_url: str = "sqlite:///./data/shield.db"
    allowed_origins: tuple[str, ...] = (
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    )
    access_token_expire_minutes: int = 15
    evidence_storage_dir: Path = PROJECT_ROOT / "data" / "evidence"
    max_evidence_size_bytes: int = 20 * 1024 * 1024

    def __post_init__(self) -> None:
        if self.access_token_expire_minutes < 1:
            raise ValueError("Access token expiry must be at least one minute.")
        if self.max_evidence_size_bytes < 1:
            raise ValueError("Maximum evidence size must be at least one byte.")
        secret_key = self.secret_key.strip()
        if self.environment.lower() == "production":
            if (
                len(secret_key) < 32
                or secret_key.lower().startswith(
                    ("replace-with-", "change-me", "development-only")
                )
            ):
                raise ValueError(
                    "Production requires an explicitly configured, unique secret "
                    "key of at least 32 characters."
                )
        elif not secret_key:
            secret_key = secrets.token_urlsafe(48)
        object.__setattr__(self, "secret_key", secret_key)

    @classmethod
    def from_environment(cls) -> "Settings":
        origins = os.getenv(
            "SHIELD_ALLOWED_ORIGINS",
            "http://localhost:8000,http://127.0.0.1:8000",
        )
        return cls(
            environment=os.getenv("SHIELD_ENV", "development"),
            secret_key=os.getenv("SHIELD_SECRET_KEY", ""),
            database_url=os.getenv("SHIELD_DATABASE_URL", "sqlite:///./data/shield.db"),
            allowed_origins=tuple(
                origin.strip() for origin in origins.split(",") if origin.strip()
            ),
            access_token_expire_minutes=int(
                os.getenv("SHIELD_ACCESS_TOKEN_EXPIRE_MINUTES", "15")
            ),
            evidence_storage_dir=Path(
                os.getenv(
                    "SHIELD_EVIDENCE_STORAGE_DIR",
                    str(PROJECT_ROOT / "data" / "evidence"),
                )
            ),
            max_evidence_size_bytes=int(
                os.getenv("SHIELD_MAX_EVIDENCE_SIZE_BYTES", str(20 * 1024 * 1024))
            ),
        )
