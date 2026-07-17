from __future__ import annotations

import logging
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from config import BookingDetails, Settings
from telegram_alert import TelegramClient


NO_APPOINTMENTS_TEXT = "currently no appointments available"
RATE_LIMIT_PATTERNS = ("429", "too many requests", "rate limit", "rate-limit")
BLOCKED_PATTERNS = (
    "has been blocked",
    "your ip",
    "therefore the website is not available",
    "different internet connection",
)


@dataclass(frozen=True)
class CheckResult:
    state: str
    message: str
    screenshot: Path | None = None
    dates: str = "Date selection page opened; please inspect available slots."

    @property
    def appointment_found(self) -> bool:
        return self.state in {"available", "booked", "booking_failed"}

    @property
    def rate_limited(self) -> bool:
        return self.state == "rate_limited"

    @property
    def blocked(self) -> bool:
        return self.state == "blocked"

    @property
    def unknown(self) -> bool:
        return self.state == "unknown"


class KonzinfoMonitor:
    def __init__(self, settings: Settings, details: BookingDetails) -> None:
        self.settings = settings
        self.details = details
        self.page: Any | None = None
        self.telegram = TelegramClient(settings.telegram_token, settings.telegram_chat_id)
        self.keep_browser_open = False

    def run_once(self) -> CheckResult:
        self._ensure_dirs()
        page = self._page()
        logging.info("Opening %s", self.settings.url)
        page.get(self.settings.url)
        self._human_pause(2.0, 4.5)

        if self._is_ip_blocked():
            screenshot = self._screenshot("ip_blocked")
            result = CheckResult("blocked", "IP block page detected. Stopping monitor.", screenshot)
            self._send_system_alert(result)
            return result

        if self._is_rate_limited():
            screenshot = self._screenshot("rate_limited")
            return CheckResult("rate_limited", "Rate limit detected.", screenshot)

        if not self._wait_for_form():
            screenshot = self._screenshot("unknown_no_form")
            return CheckResult("unknown", "Booking form did not become ready.", screenshot)

        self._fill_booking_data()
        self._human_pause(1.0, 2.0)
        self._click_select_date()
        wait_state = self._wait_for_availability_or_no_dates()

        if self._birth_date_validation_visible():
            screenshot = self._screenshot("birth_date_validation")
            return CheckResult(
                "unknown",
                "Date of birth validation is still visible after filling.",
                screenshot,
            )

        if self._is_rate_limited():
            screenshot = self._screenshot("rate_limited")
            return CheckResult("rate_limited", "Rate limit detected after submit.", screenshot)

        if self._is_ip_blocked():
            screenshot = self._screenshot("ip_blocked")
            result = CheckResult("blocked", "IP block page detected after submit. Stopping monitor.", screenshot)
            self._send_system_alert(result)
            return result

        if wait_state == "no_dates" or self._has_no_appointments_modal():
            screenshot = self._screenshot("no_dates")
            logging.info("No appointments available.")
            return CheckResult("no_dates", "No appointments available.", screenshot)

        if wait_state == "available" or self._free_slot_count() > 0:
            dates = self._extract_dates_text()
            selected_slot = ""
            try:
                selected_slot = self._select_first_free_slot()
            except Exception:
                logging.exception("Available slots were detected, but slot selection failed.")
            available_screenshot = self._screenshot("available_selected")
            if not selected_slot:
                result = CheckResult(
                    "booking_failed",
                    "Available slots were detected, but no slot could be selected.",
                    available_screenshot,
                    dates or "Available slots detected.",
                )
                try:
                    self._send_booking_alert(result)
                except Exception:
                    logging.exception(
                        "Availability detected, but Telegram alert failed. "
                        "Stopping anyway so the browser stays on the appointment page."
                    )
                self.keep_browser_open = True
                return result

            try:
                booked = self._complete_booking_flow()
            except Exception:
                logging.exception("Slot was selected, but booking flow failed.")
                booked = False
            screenshot = self._screenshot("booked" if booked else "booking_failed")
            result = CheckResult(
                "booked" if booked else "booking_failed",
                "Appointment was booked." if booked else "Slot was selected, but booking could not be completed.",
                screenshot,
                selected_slot or dates or "Available slot selected.",
            )
            try:
                self._send_booking_alert(result)
            except Exception:
                logging.exception(
                    "Availability/booking detected, but Telegram alert failed. "
                    "Stopping anyway so the browser stays on the appointment page."
                )
            self.keep_browser_open = True
            return result

        screenshot = self._screenshot("unknown_state")
        logging.warning("Unknown page state after form submission.")
        return CheckResult("unknown", "Unknown state after form submission.", screenshot)

    def run_forever(self) -> None:
        while True:
            try:
                result = self.run_once()
                logging.info("Check result: %s - %s", result.state, result.message)
                if result.appointment_found:
                    self.keep_browser_open = True
                    logging.info("Appointment found. Stopping monitor and keeping browser open.")
                    return
                if result.blocked:
                    logging.warning("IP block detected. Stopping monitor.")
                    self.close()
                    return
                if result.rate_limited:
                    wait_seconds = self.settings.rate_limit_wait_seconds
                elif result.unknown:
                    wait_seconds = self.settings.unknown_wait_seconds
                else:
                    wait_seconds = self._next_interval()
                self.close()
            except Exception:
                logging.exception("Check failed.")
                self.close()
                wait_seconds = self.settings.error_wait_seconds

            logging.info("Sleeping for %.1f minutes.", wait_seconds / 60)
            time.sleep(wait_seconds)

    def close(self) -> None:
        if self.page is None:
            return
        try:
            self.page.quit()
        except Exception:
            logging.debug("Could not close browser cleanly.", exc_info=True)
        finally:
            self.page = None

    def _page(self) -> Any:
        if self.page is not None:
            return self.page

        try:
            from DrissionPage import ChromiumOptions, ChromiumPage
        except ImportError as exc:
            raise RuntimeError(
                "DrissionPage is not installed. Run: python -m pip install -r requirements.txt"
            ) from exc

        options = ChromiumOptions()
        user_data = str(self.settings.browser_data_dir)
        if hasattr(options, "set_user_data_path"):
            options.set_user_data_path(user_data)
        elif hasattr(options, "set_paths"):
            options.set_paths(user_data_path=user_data)
        else:
            options.set_argument(f"--user-data-dir={user_data}")

        for arg in (
            "--start-maximized",
            "--disable-blink-features=AutomationControlled",
        ):
            try:
                options.set_argument(arg)
            except Exception:
                logging.debug("Could not set browser argument %s", arg, exc_info=True)

        self.page = ChromiumPage(options)
        return self.page

    def _fill_booking_data(self) -> None:
        logging.info("Filling booking form.")
        self._select_modal_option(
            button_selector='#label1 button[data-target="#modal2"]',
            modal_selector="#modal2",
            option_text=self.details.consulate_short,
            search_text=self.details.consulate_short,
            save=False,
        )
        self._human_pause(1.5, 3.0)

        self._select_modal_option(
            button_selector='#label3 button[data-target="#modalCases"]',
            modal_selector="#modalCases",
            option_text="MFA Legalisation",
            search_text="MFA Legalisation",
            save=True,
        )
        self._human_pause(1.0, 2.5)

        self._set_input("#label4", self.details.name)
        self._set_duet_date(
            "#birthDateComponent",
            "#birthDate",
            self.details.birth_date_display,
            self.details.birth_date_iso,
        )
        self._set_input("#label9", self.details.phone)
        self._set_input("#label10", self.details.email)
        self._set_reenter_email(self.details.email)
        self._set_input("#label1000", self.details.documents)
        self._set_checked("#slabel13", True)
        self._set_checked("#label13", True)

    def _select_modal_option(
        self,
        button_selector: str,
        modal_selector: str,
        option_text: str,
        search_text: str,
        save: bool,
    ) -> None:
        self._click(button_selector)
        self._human_pause(0.8, 1.8)
        self._set_input(f'{modal_selector} input[placeholder="Search"]', search_text)
        self._human_pause(0.6, 1.2)

        clicked = self._run_js(
            """
            const [modalSelector, wanted] = arguments;
            const modal = document.querySelector(modalSelector);
            if (!modal) return false;
            const normalizedWanted = wanted.toLowerCase().replace(/\\s+/g, ' ').trim();
            for (const label of modal.querySelectorAll('label.form-check-label')) {
                const labelText = label.textContent.toLowerCase().replace(/\\s+/g, ' ').trim();
                if (!labelText.includes(normalizedWanted)) continue;
                const input = document.getElementById(label.getAttribute('for'));
                if (!input) continue;
                input.scrollIntoView({block: 'center'});
                input.click();
                input.dispatchEvent(new Event('change', {bubbles: true}));
                return true;
            }
            return false;
            """,
            modal_selector,
            option_text,
        )
        if not clicked:
            raise RuntimeError(f"Could not select option containing {option_text!r}.")

        self._human_pause(0.8, 1.8)
        if save:
            self._click(f"{modal_selector} .modal-footer .btn-success")

    def _click_select_date(self) -> None:
        clicked = self._run_js(
            """
            for (const button of document.querySelectorAll('#foglalasi-adatok button')) {
                if ((button.textContent || '').toLowerCase().includes('select date')) {
                    button.scrollIntoView({block: 'center'});
                    button.click();
                    return true;
                }
            }
            return false;
            """
        )
        if not clicked:
            raise RuntimeError("Could not find Select date button.")

    def _wait_for_availability_or_no_dates(self) -> str:
        deadline = time.time() + self.settings.availability_wait_seconds
        last_log = 0.0
        while time.time() < deadline:
            if self._is_rate_limited():
                return "rate_limited"
            if self._has_no_appointments_modal():
                return "no_dates"
            if self._free_slot_count() > 0:
                return "available"
            if self._is_date_page_open():
                active = self._run_js(
                    """
                    const container = document.querySelector('#idopontok-valasztasa');
                    return Boolean(container);
                    """
                )
                if active and time.time() - last_log > 10:
                    logging.info("Date page is open; still waiting for free slot rendering.")
                    last_log = time.time()
            time.sleep(1.0)
        return "timeout"

    def _free_slot_count(self) -> int:
        return int(
            self._run_js(
                """
                const isVisible = (el) => {
                    if (!el) return false;
                    const style = window.getComputedStyle(el);
                    return style.display !== 'none'
                        && style.visibility !== 'hidden'
                        && el.getClientRects().length > 0;
                };
                return Array.from(document.querySelectorAll('#idopontok-valasztasa a.box.free'))
                    .filter(isVisible).length;
                """
            )
            or 0
        )

    def _select_first_free_slot(self) -> str:
        selected = self._run_js(
            """
            const isVisible = (el) => {
                if (!el) return false;
                const style = window.getComputedStyle(el);
                return style.display !== 'none'
                    && style.visibility !== 'hidden'
                    && el.getClientRects().length > 0;
            };
            const slots = Array.from(document.querySelectorAll('#idopontok-valasztasa a.box.free'))
                .filter(isVisible);
            if (!slots.length) return '';
            const slot = slots[0];
            const time = slot.querySelector('time');
            const parts = Array.from(slot.querySelectorAll('time, span'))
                .map((el) => (el.textContent || '').trim())
                .filter(Boolean);
            const label = parts.join(' ');
            slot.scrollIntoView({block: 'center'});
            slot.click();
            return (time && time.getAttribute('datetime')) || label;
            """
        )
        self._human_pause(1.0, 2.0)
        return str(selected or "")

    def _complete_booking_flow(self) -> bool:
        if not self._click_continue_to_validation():
            logging.warning("Could not continue to validation after selecting a slot.")
            return False
        if not self._wait_for_validation_page():
            logging.warning("Validation page did not open after selecting a slot.")
            return False
        self._human_pause(1.0, 2.0)
        if not self._click_complete_booking():
            logging.warning("Could not click Complete booking.")
            return False
        if self._wait_for_confirmation_page():
            logging.info("Booking confirmation page opened.")
            return True
        logging.warning("Complete booking clicked, but confirmation page did not open in time.")
        return False

    def _click_continue_to_validation(self) -> bool:
        deadline = time.time() + self.settings.booking_step_wait_seconds
        while time.time() < deadline:
            clicked = self._run_js(
                """
                for (const button of document.querySelectorAll('#le button')) {
                    const text = (button.textContent || '').toLowerCase();
                    if (!text.includes('continue to validation')) continue;
                    if (button.disabled) return false;
                    button.scrollIntoView({block: 'center'});
                    button.click();
                    return true;
                }
                return false;
                """
            )
            if clicked:
                return True
            time.sleep(1.0)
        return False

    def _wait_for_validation_page(self) -> bool:
        deadline = time.time() + self.settings.booking_step_wait_seconds
        while time.time() < deadline:
            active = self._run_js(
                """
                const pane = document.querySelector('#megerosites');
                const style = pane ? window.getComputedStyle(pane) : null;
                return Boolean(pane
                    && pane.classList.contains('active')
                    && pane.classList.contains('show')
                    && style.display !== 'none'
                    && style.visibility !== 'hidden'
                    && pane.getClientRects().length > 0);
                """
            )
            if active:
                return True
            time.sleep(1.0)
        return False

    def _click_complete_booking(self) -> bool:
        deadline = time.time() + self.settings.booking_step_wait_seconds
        while time.time() < deadline:
            clicked = self._run_js(
                """
                for (const button of document.querySelectorAll('#megerosites button')) {
                    const text = (button.textContent || '').toLowerCase();
                    if (!text.includes('complete booking')) continue;
                    if (button.disabled) return false;
                    button.scrollIntoView({block: 'center'});
                    button.click();
                    return true;
                }
                return false;
                """
            )
            if clicked:
                return True
            time.sleep(1.0)
        return False

    def _wait_for_confirmation_page(self) -> bool:
        deadline = time.time() + self.settings.booking_step_wait_seconds
        while time.time() < deadline:
            confirmed = self._run_js(
                """
                const pane = document.querySelector('#visszaigazolas');
                const style = pane ? window.getComputedStyle(pane) : null;
                const active = Boolean(pane
                    && pane.classList.contains('active')
                    && pane.classList.contains('show')
                    && style.display !== 'none'
                    && style.visibility !== 'hidden'
                    && pane.getClientRects().length > 0);
                const text = ((pane && pane.textContent) || '').toLowerCase();
                return active || text.includes('we have registered your booking');
                """
            )
            if confirmed:
                return True
            time.sleep(1.0)
        return False

    def _set_reenter_email(self, value: str) -> None:
        ok = self._run_js(
            """
            const value = arguments[0];
            const labels = Array.from(document.querySelectorAll('label'));
            const label = labels.find((item) =>
                (item.textContent || '').toLowerCase().includes('re-enter the email')
            );
            if (!label) return false;
            const targetId = label.getAttribute('for');
            const input = targetId ? document.getElementById(targetId) : null;
            if (!input) return false;
            input.scrollIntoView({block: 'center'});
            input.focus();
            input.value = '';
            input.dispatchEvent(new Event('input', {bubbles: true}));
            input.value = value;
            input.dispatchEvent(new Event('input', {bubbles: true}));
            input.dispatchEvent(new Event('change', {bubbles: true}));
            return true;
            """,
            value,
        )
        if not ok:
            raise RuntimeError("Could not fill re-enter email field.")

    def _set_input(self, selector: str, value: str) -> None:
        ok = self._run_js(
            """
            const [selector, value] = arguments;
            const el = document.querySelector(selector);
            if (!el) return false;
            el.scrollIntoView({block: 'center'});
            el.focus();
            el.value = '';
            el.dispatchEvent(new Event('input', {bubbles: true}));
            el.value = value;
            el.dispatchEvent(new Event('input', {bubbles: true}));
            el.dispatchEvent(new Event('change', {bubbles: true}));
            return true;
            """,
            selector,
            value,
        )
        if not ok:
            raise RuntimeError(f"Could not fill input {selector}.")
        self._human_pause(0.25, 0.75)

    def _set_duet_date(
        self,
        component_selector: str,
        input_selector: str,
        display_value: str,
        iso_value: str,
    ) -> None:
        self._type_visible_input(input_selector, display_value)
        ok = self._run_js(
            """
            const [componentSelector, inputSelector, displayValue, isoValue] = arguments;
            const component = document.querySelector(componentSelector);
            const input = document.querySelector(inputSelector);
            if (!component || !input) return false;
            component.value = isoValue;
            input.value = displayValue;
            const hidden = component.querySelector('input[type="hidden"][name="date"]');
            if (hidden) hidden.value = isoValue;
            for (const target of [component, input, hidden].filter(Boolean)) {
                target.dispatchEvent(new Event('input', {bubbles: true}));
                target.dispatchEvent(new Event('change', {bubbles: true}));
            }
            component.dispatchEvent(new CustomEvent('duetChange', {
                bubbles: true,
                detail: { value: isoValue }
            }));
            input.dispatchEvent(new FocusEvent('blur', {bubbles: true}));
            return true;
            """,
            component_selector,
            input_selector,
            display_value,
            iso_value,
        )
        if not ok:
            raise RuntimeError("Could not set date of birth.")
        self._human_pause(0.25, 0.75)

    def _type_visible_input(self, selector: str, value: str) -> None:
        page = self._page()
        self._run_js(
            """
            const selector = arguments[0];
            const el = document.querySelector(selector);
            if (el) {
                el.scrollIntoView({block: 'center'});
                el.focus();
                el.select && el.select();
            }
            """,
            selector,
        )
        try:
            element = page.ele(selector)
            element.click()
            self._human_pause(0.15, 0.35)
            try:
                element.clear()
            except Exception:
                self._run_js(
                    """
                    const el = document.querySelector(arguments[0]);
                    if (el) {
                        el.value = '';
                        el.dispatchEvent(new Event('input', {bubbles: true}));
                    }
                    """,
                    selector,
                )
            try:
                element.input(value, clear=True)
            except TypeError:
                element.input(value)
        except Exception:
            logging.debug("Typed input fallback failed for %s.", selector, exc_info=True)
            self._run_js(
                """
                const [selector, value] = arguments;
                const el = document.querySelector(selector);
                if (el) {
                    el.value = value;
                    el.dispatchEvent(new Event('input', {bubbles: true}));
                    el.dispatchEvent(new Event('change', {bubbles: true}));
                }
                """,
                selector,
                value,
            )

    def _set_checked(self, selector: str, checked: bool) -> None:
        ok = self._run_js(
            """
            const [selector, checked] = arguments;
            const el = document.querySelector(selector);
            if (!el) return false;
            el.scrollIntoView({block: 'center'});
            if (el.checked !== checked) el.click();
            el.dispatchEvent(new Event('change', {bubbles: true}));
            return true;
            """,
            selector,
            checked,
        )
        if not ok:
            raise RuntimeError(f"Could not set checkbox {selector}.")
        self._human_pause(0.25, 0.75)

    def _click(self, selector: str) -> None:
        ok = self._run_js(
            """
            const selector = arguments[0];
            const el = document.querySelector(selector);
            if (!el) return false;
            el.scrollIntoView({block: 'center'});
            el.click();
            return true;
            """,
            selector,
        )
        if not ok:
            raise RuntimeError(f"Could not click {selector}.")

    def _wait_for_form(self) -> bool:
        deadline = time.time() + self.settings.page_wait_seconds
        while time.time() < deadline:
            if self._run_js("return Boolean(document.querySelector('#foglalasi-adatok'));"):
                return True
            time.sleep(0.5)
        return False

    def _has_no_appointments_modal(self) -> bool:
        return bool(
            self._run_js(
                """
                const isVisible = (el) => {
                    if (!el) return false;
                    const style = window.getComputedStyle(el);
                    return style.display !== 'none'
                        && style.visibility !== 'hidden'
                        && el.getClientRects().length > 0;
                };
                const modal = document.querySelector('#Torles.modal.show');
                if (isVisible(modal)) return true;

                for (const selector of ['#Torles [role="alert"]', '#nocase']) {
                    const el = document.querySelector(selector);
                    const text = ((el && el.textContent) || '').toLowerCase();
                    if (isVisible(el) && text.includes('currently no appointments available')) {
                        return true;
                    }
                }
                return false;
                """
            )
        )

    def _birth_date_validation_visible(self) -> bool:
        return bool(
            self._run_js(
                """
                const el = document.querySelector('#errBirthDate');
                if (!el) return false;
                const text = (el.textContent || '').toLowerCase();
                const style = window.getComputedStyle(el);
                const visible = style.display !== 'none'
                    && style.visibility !== 'hidden'
                    && el.getClientRects().length > 0;
                return visible && text.includes('date of birth');
                """
            )
        )

    def _is_date_page_open(self) -> bool:
        return bool(
            self._run_js(
                """
                const isVisible = (el) => {
                    if (!el) return false;
                    const style = window.getComputedStyle(el);
                    return style.display !== 'none'
                        && style.visibility !== 'hidden'
                        && el.getClientRects().length > 0;
                };
                const pane = document.querySelector('#idopontvalasztas');
                const activePane = Boolean(pane && pane.classList.contains('active') && pane.classList.contains('show'));
                return activePane && isVisible(pane);
                """
            )
        )

    def _extract_dates_text(self) -> str:
        raw = self._run_js(
            """
            const pane = document.querySelector('#idopontvalasztas');
            const appointments = document.querySelector('#idopontok-valasztasa');
            return ((appointments && appointments.innerText) || (pane && pane.innerText) || '').trim();
            """
        )
        text = str(raw or "")
        text = re.sub(r"\s+", " ", text).strip()
        return text[:900]

    def _is_rate_limited(self) -> bool:
        text = str(
            self._run_js("return (document.body && document.body.innerText) || document.title || '';")
            or ""
        ).lower()
        return any(pattern in text for pattern in RATE_LIMIT_PATTERNS)

    def _is_ip_blocked(self) -> bool:
        text = str(
            self._run_js("return (document.body && document.body.innerText) || document.title || '';")
            or ""
        ).lower()
        return all(pattern in text for pattern in ("your ip", "blocked")) or any(
            pattern in text for pattern in BLOCKED_PATTERNS
        )

    def _send_system_alert(self, result: CheckResult) -> None:
        caption = (
            "\U000026A0\U0000FE0F KONZINFO MONITOR STOPPED\n"
            f"Status: {result.message}\n"
            f"Link: {self.settings.url}"
        )
        logging.info("Sending Telegram system alert.")
        try:
            if result.screenshot:
                self.telegram.send_photo(result.screenshot, caption)
            else:
                self.telegram.send_message(caption)
        except Exception:
            logging.exception("Could not send Telegram system alert.")

    def _send_booking_alert(self, result: CheckResult) -> None:
        if result.state == "booked":
            title = "\U0001F6A8 APPOINTMENT BOOKED!"
        elif result.state == "booking_failed":
            title = "\U0001F6A8 APPOINTMENT FOUND - ACTION NEEDED!"
        else:
            title = "\U0001F6A8 APPOINTMENT FOUND!"
        caption = (
            f"{title}\n"
            f"Consulate: {self.details.consulate_full}\n"
            f"Dates: {result.dates}\n"
            f"Status: {result.message}\n"
            f"Link: {self.settings.url}"
        )
        logging.info("Sending Telegram booking alert.")
        if result.screenshot:
            self.telegram.send_photo(result.screenshot, caption)
        else:
            self.telegram.send_message(caption)

    def _screenshot(self, prefix: str) -> Path:
        self._ensure_dirs()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.settings.screenshots_dir / f"{prefix}_{timestamp}.png"
        page = self._page()
        try:
            page.get_screenshot(path=str(path), full_page=True)
        except TypeError:
            page.get_screenshot(str(path))
        logging.info("Saved screenshot: %s", path)
        return path

    def _run_js(self, script: str, *args: Any) -> Any:
        page = self._page()
        try:
            return page.run_js(script, *args)
        except TypeError:
            return page.run_js(script, as_expr=False, args=list(args))

    def _next_interval(self) -> int:
        base = random.randint(
            self.settings.min_interval_seconds,
            self.settings.max_interval_seconds,
        )
        jitter = random.randint(-self.settings.jitter_seconds, self.settings.jitter_seconds)
        return max(60, base + jitter)

    def _human_pause(self, low: float, high: float) -> None:
        time.sleep(random.uniform(low, high))

    def _ensure_dirs(self) -> None:
        self.settings.browser_data_dir.mkdir(exist_ok=True)
        self.settings.screenshots_dir.mkdir(exist_ok=True)
