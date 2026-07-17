# Konzinfo Appointment Monitor

DrissionPage-based appointment monitor for [Konzinfo Booking](https://konzinfobooking.mfa.gov.hu/). It opens a persistent Chromium profile, fills the booking form, watches for available slots, sends Telegram alerts, and can select the first free slot.

This project can help international students and other applicants in Hungary monitor appointment availability for consular legalisation or apostille-related services. It is designed for personal, responsible use where manually checking the booking page repeatedly would be impractical.

> Use this responsibly. This project does not solve CAPTCHA, bypass rate limits, evade IP blocks, rotate proxies, or hide automation. If the site blocks your connection, the monitor stops. But it will not block. Do not worry. 

## Features

- Persistent browser profile in `./browser_data`
- Telegram message and screenshot alerts
- Single-check and continuous monitor modes
- Slow-loading date-page wait handling
- No-date modal detection
- IP-block page detection with stop alert
- Rate-limit backoff
- First-free-slot selection and booking attempt
- Browser stays open when a slot is found, booking succeeds, or manual action is needed

## Requirements

- Python 3.11+
- Chrome or Chromium installed
- Telegram bot token and chat ID

Install Python dependencies:

```powershell
python -m pip install -r requirements.txt
```

## Configuration

Copy the example environment file:

```powershell
Copy-Item .env.example .env
```

Edit `.env` with your Telegram and booking details:

```text
TELEGRAM_BOT_TOKEN=123456789:replace-me
TELEGRAM_CHAT_ID=123456789

CHECK_MIN_SECONDS=600
CHECK_MAX_SECONDS=900

BOOKING_CONSULATE_SHORT=Hungary - Budapest
BOOKING_CONSULATE_FULL=Hungary - Budapest, Ministry of Foreign Affairs and Trade, Department of Consular Affairs and Citizenship
BOOKING_APPLICATION_TYPE=MFA Legalisation  (max. 5 pieces)

BOOKING_NAME=Example Applicant
BOOKING_BIRTH_DATE=29/03/2004
BOOKING_PHONE=+3612345678
BOOKING_EMAIL=applicant@example.com
BOOKING_DOCUMENTS=2
```

`BOOKING_BIRTH_DATE` must use `DD/MM/YYYY`.

## Commands

Test Telegram:

```powershell
python main.py --test-telegram
```

Run one check:

```powershell
python main.py --once
```

Run continuously:

```powershell
python main.py
```

## Runtime Behavior

In continuous mode, the monitor:

- checks every `CHECK_MIN_SECONDS` to `CHECK_MAX_SECONDS` with jitter
- waits up to 150 seconds after `Select date` for slow slot rendering
- waits 30 minutes on rate-limit signals
- waits 15 minutes on ordinary errors or unknown states
- closes the browser between no-date checks
- stops on IP-block pages and sends a Telegram stop alert
- keeps the browser open when availability is found or booking is attempted

When free slots are detected, the monitor:

1. saves an availability screenshot
2. selects the first visible free slot
3. clicks `Continue to validation`
4. clicks `Complete booking`
5. saves a result screenshot
6. sends a Telegram alert
7. stops and leaves the browser open

## Project Files

- `main.py` - CLI entry point
- `monitor.py` - browser automation and state detection
- `config.py` - `.env` loading and validated configuration
- `telegram_alert.py` - Telegram Bot API sender
- `SELECTORS.md` - selector analysis from local HTML snapshots
- `.env.example` - safe configuration template

## Safety Notes

- Do not commit `.env`, `browser_data/`, `screenshots/`, logs, or captured HTML from real sessions.
- Keep polling intervals conservative.
- If you see an IP-block message, stop using the same connection until it clears.
- This tool automates a real public service. Make sure your usage follows the website's rules and local law.
