from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def load_dotenv(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


@dataclass(frozen=True)
class BookingDetails:
    consulate_short: str
    consulate_full: str
    application_type: str
    name: str
    birth_date_display: str
    birth_date_iso: str
    phone: str
    email: str
    documents: str


@dataclass(frozen=True)
class Settings:
    url: str = "https://konzinfobooking.mfa.gov.hu/"
    browser_data_dir: Path = ROOT / "browser_data"
    screenshots_dir: Path = ROOT / "screenshots"
    log_file: Path = ROOT / "monitor.log"
    min_interval_seconds: int = 5 * 60
    max_interval_seconds: int = 7 * 60
    jitter_seconds: int = 30
    rate_limit_wait_seconds: int = 30 * 60
    error_wait_seconds: int = 15 * 60
    unknown_wait_seconds: int = 15 * 60
    page_wait_seconds: int = 45
    availability_wait_seconds: int = 150
    booking_step_wait_seconds: int = 60
    telegram_token: str | None = None
    telegram_chat_id: str | None = None


def get_settings() -> Settings:
    load_dotenv()
    return Settings(
        min_interval_seconds=int(os.getenv("CHECK_MIN_SECONDS", 10 * 60)),
        max_interval_seconds=int(os.getenv("CHECK_MAX_SECONDS", 15 * 60)),
        telegram_token=os.getenv("TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID"),
    )


def get_booking_details() -> BookingDetails:
    load_dotenv()
    birth_date_display = _required_env("BOOKING_BIRTH_DATE")
    birth_date_iso = _date_to_iso(birth_date_display)
    return BookingDetails(
        consulate_short=os.getenv("BOOKING_CONSULATE_SHORT", "Hungary - Budapest"),
        consulate_full=os.getenv(
            "BOOKING_CONSULATE_FULL",
            "Hungary - Budapest, Ministry of Foreign Affairs and Trade, "
            "Department of Consular Affairs and Citizenship",
        ),
        application_type=os.getenv(
            "BOOKING_APPLICATION_TYPE",
            "MFA Legalisation  (max. 5 pieces)",
        ),
        name=_required_env("BOOKING_NAME"),
        birth_date_display=birth_date_display,
        birth_date_iso=birth_date_iso,
        phone=_required_env("BOOKING_PHONE"),
        email=_required_env("BOOKING_EMAIL"),
        documents=os.getenv("BOOKING_DOCUMENTS", "1"),
    )


def _required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _date_to_iso(display_value: str) -> str:
    try:
        return datetime.strptime(display_value, "%d/%m/%Y").date().isoformat()
    except ValueError as exc:
        raise RuntimeError(
            f"BOOKING_BIRTH_DATE must use DD/MM/YYYY format, got {display_value!r}."
        ) from exc
