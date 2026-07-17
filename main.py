from __future__ import annotations

import argparse
import logging
import sys

from config import get_booking_details, get_settings
from monitor import KonzinfoMonitor
from telegram_alert import TelegramClient


def setup_logging() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(settings.log_file, encoding="utf-8"),
        ],
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Konzinfo appointment availability monitor.")
    parser.add_argument("--once", action="store_true", help="Run a single availability check.")
    parser.add_argument(
        "--test-telegram",
        action="store_true",
        help="Send a Telegram test message and exit.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    setup_logging()
    settings = get_settings()

    if args.test_telegram:
        TelegramClient(settings.telegram_token, settings.telegram_chat_id).test()
        logging.info("Telegram test sent.")
        return 0

    monitor = KonzinfoMonitor(settings, get_booking_details())
    try:
        if args.once:
            result = monitor.run_once()
            logging.info("Single check result: %s - %s", result.state, result.message)
            if result.appointment_found:
                logging.info("Keeping browser open after appointment detection.")
                monitor.keep_browser_open = True
                input("Appointment found. Browser is intentionally left open. Press Enter to exit...")
            elif result.blocked:
                logging.warning("IP block detected. Browser will be closed and monitor will exit.")
                monitor.close()
                return 3
            else:
                monitor.close()
            return 0 if result.state != "unknown" else 2

        monitor.run_forever()
        if monitor.keep_browser_open:
            input("Appointment found. Browser is intentionally left open. Press Enter to exit...")
        return 0
    except KeyboardInterrupt:
        logging.info("Interrupted by user.")
        if monitor.keep_browser_open:
            logging.info("Keeping browser open because an appointment page was reached.")
        else:
            monitor.close()
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
