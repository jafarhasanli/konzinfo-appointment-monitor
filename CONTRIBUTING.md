# Contributing

Thanks for improving this project.

## Ground Rules

- Do not add CAPTCHA solving, CAPTCHA bypassing, proxy rotation, fingerprint spoofing, or block evasion features.
- Do not commit secrets, screenshots, browser profiles, logs, or captured HTML pages from real sessions.
- Keep selectors documented in `SELECTORS.md` when changing browser behavior.
- Prefer conservative polling and stop-on-block behavior over aggressive retries.

## Local Checks

Run this before opening a pull request:

```powershell
python -m py_compile .\main.py .\config.py .\telegram_alert.py .\monitor.py
```

If you change dependencies, update `requirements.txt` and the setup section in `README.md`.

