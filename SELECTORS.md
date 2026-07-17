# Konzinfo Booking Selector Analysis

Source files analyzed first:

- `konzinfo_form.html`
- `konzinfo_no_dates.html`

## Booking Form

| Purpose | Primary selector | Fallback / notes |
| --- | --- | --- |
| Booking data pane | `#foglalasi-adatok` | Active when it has classes `active show`. |
| Date selection pane | `#idopontvalasztas` | Date page is open when this pane has `active show`, or when `#idopontok-valasztasa` is visible. |
| Progress tab: booking | `#foglalasi-adatok-tab` | Text: `Booking data`. |
| Progress tab: select date | `#idopontvalasztas-tab` | Text: `Select a date`. |
| Consulate selector button | `#label1 button[data-target="#modal2"]` | Button text: `Select location`. |
| Consulate modal | `#modal2` | Title: `Please select a Consulate`. |
| Consulate modal search | `#modal2 input[placeholder="Search"]` | Used to filter to `Hungary - Budapest`. |
| Consulate radio | `#036a6f20-0bd2-4bbb-b78e-17df3cd252ee` | Label text: `Hungary - Budapest`. Prefer label text fallback because generated IDs may change. |
| Selected consulate card | `label[for="label1m"]` near card body | Expected text: `Hungary - Budapest, Ministry of Foreign Affairs and Trade, Department of Consular Affairs and Citizenship`. |
| Application selector button | `#label3 button[data-target="#modalCases"]` | Button text: `Select type of application`. |
| Application modal | `#modalCases` | Title: `Applications`. |
| Application modal search | `#modalCases input[placeholder="Search"]` | Used to filter to `MFA Legalisation`. |
| Application checkbox | `#1e054109-25c8-4eb0-a039-3873a5d177da` | Label text: `MFA Legalisation  (max. 5 pieces)`. Prefer label text fallback. |
| Application modal save | `#modalCases .modal-footer .btn-success` | Button text: `Save`. |
| Name | `#label4` | Label: `Name`. |
| Date of birth | `#birthDate` | Hidden sibling stores ISO date. The component has `#birthDateComponent`. |
| Number of applicants | `#label6` | Hidden field in this workflow; leave unchanged unless visible. |
| Phone number | `#label9` | Placeholder: `e.g. +3612345678`. |
| Email address | `#label10` | Type: `email`. |
| Re-enter email | input following label text `Re-enter the email address` | ID is generated in snapshots (`#a5b...` / `#a515...`) and must be found by label text. |
| Number of documents | `#label1000` | Label: `Number of documents`. |
| Procedure consent | `#slabel13` | Label starts `I have read and acknowledged...`. |
| Personal data consent | `#label13` | Label starts `I give my consent...`. |
| Select date button | `#foglalasi-adatok button.btn-primary.w-100` | Button text: `Select date`. |

## No Availability State

| Purpose | Primary selector | Fallback / notes |
| --- | --- | --- |
| No appointments modal | `#Torles.modal.show` | Present in `konzinfo_no_dates.html`. |
| No appointments message | `#Torles [role="alert"]` | Text: `We inform you that there are currently no appointments available...`. |
| Hidden no-case message | `#nocase` | Same no-appointments text, may appear after case selection. |
| Hidden global error | `#errFull` | Same no-appointments text, used for screen readers. |
| Modal OK button | `#Torles .modal-footer .btn-primary` | Button text: `OK »`. |

## Date Selection / Availability State

| Purpose | Primary selector | Fallback / notes |
| --- | --- | --- |
| Date page container | `#idopontvalasztas` | Active date page if classes include `active show`. |
| Date picker component | `#idoszakComponent` | Contains input `#idoszak`. |
| Appointment list container | `#idopontok-valasztasa` | Empty in the provided no-date snapshots. Any visible appointment buttons/cards here indicate likely availability. |
| Date pagination | `nav[aria-label="Browse dates"] .pagination` | Useful for confirming the date page rendered. |
| Continue to validation | `#le button` with text `Continue to validation` | Must not be clicked automatically. |

## CAPTCHA / Rate-Limit Signals

| Purpose | Selector / text | Notes |
| --- | --- | --- |
| Invisible reCAPTCHA badge | `.grecaptcha-badge`, `.g-recaptcha-response`, iframe title `reCAPTCHA` | The bot must not solve, bypass, or manipulate CAPTCHA. |
| Rate limit | Page text/status containing `429`, `Too Many Requests`, or `rate limit` | On detection, wait 30 minutes. |
| Blazor error | `#blazor-error-ui` visible | Treat as unknown/error state and screenshot. |

## Implementation Plan

1. Use DrissionPage `ChromiumPage` with `ChromiumOptions` and `./browser_data` as the persistent profile directory.
2. Create `./screenshots` and structured logging before each run.
3. Navigate to `https://konzinfobooking.mfa.gov.hu/`, wait for Blazor form selectors, and fill the form slowly with random pauses.
4. Select consulate and application by visible label text, with snapshot IDs as secondary hints.
5. Fill personal fields, set both consent checkboxes, then click only `Select date`; never click final validation/booking buttons.
6. Detect no-availability via `#Torles`, `#nocase`, `#errFull`, and exact modal text.
7. Detect availability when the date-selection pane opens and appointment controls/cards appear, or conservatively when the date page opens without the no-availability modal.
8. On availability, save a screenshot, send the Telegram message and screenshot, stop the loop, and keep the browser open.
9. In continuous mode, sleep 5-7 minutes plus random jitter; on 429 sleep 30 minutes; on other errors sleep 15 minutes; on unknown state screenshot and wait.
10. Provide `python main.py`, `python main.py --once`, and `python main.py --test-telegram`.

## Uncertainties

- Telegram credentials are not present in the workspace. The bot will read `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` from the environment or optional `.env`.
- The live site may rotate Blazor-generated input IDs, especially the re-enter-email field. The implementation uses label text and DOM proximity fallbacks for that field.
- CAPTCHA is present as invisible reCAPTCHA. The bot will not solve or bypass it; it reduces risk by using a persistent profile, slow form interactions, and low-frequency checks.
- The provided snapshots show an empty `#idopontok-valasztasa` on the date page. If the live appointment markup differs, the bot will still alert when the date page opens without the no-availability modal, so you can manually inspect and proceed.
