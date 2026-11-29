#!/usr/bin/env python3
"""Daily session refresh for Amirkabir University's internet portal.

The script checks the portal status, logs out if the current session is active,
then logs in again. If the session is already logged out, it only logs in.

Credentials are read from credentials.json beside this script.
"""

from __future__ import annotations

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import re
import sys
import time
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlparse

import requests


# ---------------------------------------------------------------------------
# User settings
# ---------------------------------------------------------------------------
PORTAL_HOME = "https://internet.aut.ac.ir/"
STATUS_URL = "https://internet.aut.ac.ir/status"

# Daily time to refresh the portal session. Use 24-hour HH:MM format.
RUN_AT = "00:10"

# If a login attempt fails (for example, because Wi-Fi is temporarily down),
# retry after this many minutes until login succeeds.
RETRY_EVERY_MINUTES = 5

# Network timeout for each HTTP request.
REQUEST_TIMEOUT_SECONDS = 25

# Some portal deployments update the session state a short time after the
# logout endpoint returns. Poll the status page before treating logout as failed.
LOGOUT_VERIFY_ATTEMPTS = 6
LOGOUT_VERIFY_INTERVAL_SECONDS = 2

# Keep these files in the same folder as this script.
BASE_DIR = Path(__file__).resolve().parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
LOG_FILE = BASE_DIR / "aut_internet.log"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Safari/537.36"
)
ALLOWED_HOSTS = {"internet.aut.ac.ir", "login.aut.ac.ir"}


class PortalError(RuntimeError):
    """Raised when the portal state or login result cannot be verified."""


class LoginFormParser(HTMLParser):
    """Find the login form and collect its input fields, including hidden ones."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.forms: list[dict] = []
        self._current: Optional[dict] = None

    def handle_starttag(self, tag: str, attrs) -> None:
        attrs_dict = dict(attrs)
        if tag.lower() == "form":
            self._current = {
                "action": attrs_dict.get("action", ""),
                "method": attrs_dict.get("method", "get").lower(),
                "name": attrs_dict.get("name", ""),
                "fields": {},
            }
            self.forms.append(self._current)
        elif tag.lower() == "input" and self._current is not None:
            name = attrs_dict.get("name")
            if name:
                self._current["fields"][name] = attrs_dict.get("value", "")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "form":
            self._current = None

    def login_form(self) -> Optional[dict]:
        for form in self.forms:
            fields = form["fields"]
            if "username" in fields or "password" in fields:
                return form
        return None


class LogoutLinkParser(HTMLParser):
    """Find the session-specific logout link shown on the status page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.logout_href: Optional[str] = None

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() != "a":
            return
        href = dict(attrs).get("href", "")
        if re.search(r"/logout/[^/?#]+", href, flags=re.IGNORECASE):
            self.logout_href = href


def setup_logging() -> logging.Logger:
    logger = logging.getLogger("aut_internet")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def load_credentials() -> tuple[str, str]:
    if not CREDENTIALS_FILE.exists():
        raise PortalError(
            f"Credentials file not found: {CREDENTIALS_FILE}\n"
            "Rename credentials.example.json to credentials.json "
            "and enter your username and password."
        )

    try:
        data = json.loads(CREDENTIALS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PortalError(f"Could not read credentials.json: {exc}") from exc

    if not isinstance(data, dict):
        raise PortalError(
            "credentials.json must contain a JSON object with username and password fields."
        )

    username_value = data.get("username", "")
    password_value = data.get("password", "")
    if not isinstance(username_value, str) or not isinstance(password_value, str):
        raise PortalError("Username and password in credentials.json must be strings.")

    username = username_value.strip()
    password = password_value
    if not username or not password or username == "YOUR_USERNAME" or password == "YOUR_PASSWORD":
        raise PortalError(
            "Username or password is not configured in credentials.json."
        )
    return username, password


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
            # Avoid a cached status page when checking whether a session ended.
            "Cache-Control": "no-cache, no-store, max-age=0",
            "Pragma": "no-cache",
        }
    )
    return session


def get_status(session: requests.Session) -> tuple[bool, requests.Response, Optional[str]]:
    """Return (is_logged_in, response, logout_href).

    Do not guess if the response is neither a known status page nor a login page.
    """
    try:
        response = session.get(
            STATUS_URL, timeout=REQUEST_TIMEOUT_SECONDS, allow_redirects=True
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise PortalError(f"Could not check portal status: {exc}") from exc

    logout_parser = LogoutLinkParser()
    logout_parser.feed(response.text)
    if logout_parser.logout_href:
        return True, response, logout_parser.logout_href

    form_parser = LoginFormParser()
    form_parser.feed(response.text)
    if form_parser.login_form() is not None:
        return False, response, None

    # Some unauthenticated responses redirect to the portal home page.
    final_path = urlparse(response.url).path.rstrip("/")
    if final_path in {"", "/login"}:
        return False, response, None

    raise PortalError(
        "Could not identify the portal response. "
        f"Final URL: {response.url}, HTTP status: {response.status_code}"
    )


def validate_portal_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise PortalError(f"Received an unexpected portal URL: {url}")
    return url


def safe_url_for_log(url: str) -> str:
    """Return a URL summary without exposing the session-specific logout token."""
    parsed = urlparse(url)
    path = re.sub(r"(/logout/)[^/?#]+", r"\1<redacted>", parsed.path, flags=re.IGNORECASE)
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def logout_if_needed(session: requests.Session, logger: logging.Logger) -> None:
    is_logged_in, response, logout_href = get_status(session)
    if not is_logged_in:
        logger.info("Current status: logged out.")
        return

    logger.info("Current status: session is active. Logging out...")

    # Fetch the status page again before each attempt. The portal uses a
    # session-specific logout URL, so do not reuse an old logout token.
    for logout_attempt in range(1, 3):
        if logout_attempt > 1:
            is_logged_in, response, logout_href = get_status(session)
            if not is_logged_in:
                logger.info("Previous session logout confirmed.")
                return

        if not logout_href:
            raise PortalError("The session is active, but no logout link was found on the status page.")

        logout_url = validate_portal_url(urljoin(response.url, logout_href))
        try:
            logout_response = session.get(
                logout_url,
                headers={
                    "Referer": response.url,
                    "Cache-Control": "no-cache, no-store, max-age=0",
                    "Pragma": "no-cache",
                },
                timeout=REQUEST_TIMEOUT_SECONDS,
                allow_redirects=True,
            )
            logout_response.raise_for_status()
        except requests.RequestException as exc:
            raise PortalError(f"Logout request failed: {exc}") from exc

        logger.info(
            "Logout endpoint responded with HTTP %s; final page: %s; redirects: %d.",
            logout_response.status_code,
            safe_url_for_log(logout_response.url),
            len(logout_response.history),
        )

        # Do not check only once immediately after logout. Some portals need a
        # short time to update the session state on the status page.
        for check_number in range(1, LOGOUT_VERIFY_ATTEMPTS + 1):
            still_logged_in, _, _ = get_status(session)
            if not still_logged_in:
                logger.info("Previous session logout confirmed.")
                return
            if check_number < LOGOUT_VERIFY_ATTEMPTS:
                logger.info(
                    "The portal still reports an active session (verification %d/%d). Retrying status check...",
                    check_number,
                    LOGOUT_VERIFY_ATTEMPTS,
                )
                time.sleep(LOGOUT_VERIFY_INTERVAL_SECONDS)

        logger.warning(
            "The portal still reports an active session after logout attempt %d/2.",
            logout_attempt,
        )

    raise PortalError(
        "The logout endpoint returned a response, but the status page still reports an active session "
        f"after {2 * LOGOUT_VERIFY_ATTEMPTS} checks. The script did not submit the login form, "
        "because the previous session was not confirmed as closed. Check the logout endpoint "
        "response details above and share the log if the problem continues."
    )


def login(
    session: requests.Session,
    logger: logging.Logger,
    username: str,
    password: str,
) -> None:
    logger.info("Retrieving the login form...")

    try:
        page = session.get(
            PORTAL_HOME, timeout=REQUEST_TIMEOUT_SECONDS, allow_redirects=True
        )
        page.raise_for_status()
    except requests.RequestException as exc:
        raise PortalError(f"Could not retrieve the login page: {exc}") from exc

    parser = LoginFormParser()
    parser.feed(page.text)
    form = parser.login_form()
    if not form:
        # If the home page itself is already an authenticated landing page,
        # re-check status before reporting an unexpected response.
        is_logged_in, _, _ = get_status(session)
        if is_logged_in:
            logger.info("The portal reports an active session. No new login is required.")
            return
        raise PortalError("Login form was not found on the home page. The portal structure may have changed.")

    if form["method"] != "post":
        raise PortalError(f"Unexpected login form method: {form['method']}")

    action = validate_portal_url(urljoin(page.url, form["action"] or PORTAL_HOME))
    fields = dict(form["fields"])
    fields["username"] = username
    fields["password"] = password

    headers = {
        "Origin": f"{urlparse(action).scheme}://{urlparse(action).netloc}",
        "Referer": page.url,
        "Content-Type": "application/x-www-form-urlencoded",
    }

    logger.info("Submitting the login request...")
    try:
        result = session.post(
            action,
            data=fields,
            headers=headers,
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=True,
        )
        result.raise_for_status()
    except requests.RequestException as exc:
        raise PortalError(f"Login request failed: {exc}") from exc

    # A 200 response alone is not proof of a successful login.
    is_logged_in, _, _ = get_status(session)
    if not is_logged_in:
        raise PortalError(
            "The login request was sent, but the status page does not confirm authentication. "
            "Check the username, password, or portal response."
        )

    logger.info("Login successful. The status page confirms an active session.")


def refresh_session(logger: logging.Logger) -> None:
    logger.info("========== Starting session check and refresh ==========")

    # Validate credentials before logging out. A missing or malformed local
    # credentials file must never destroy an otherwise valid portal session.
    username, password = load_credentials()
    logger.info("Credentials file validated.")

    session = make_session()
    try:
        logout_if_needed(session, logger)
        login(session, logger, username, password)
        logger.info("========== Operation completed successfully ==========")
    finally:
        session.close()


def parse_run_at(value: str) -> tuple[int, int]:
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise PortalError("RUN_AT must use the 24-hour HH:MM format, for example 00:10.")
    try:
        parsed = datetime.strptime(value, "%H:%M")
        return parsed.hour, parsed.minute
    except ValueError as exc:
        raise PortalError("RUN_AT must use the 24-hour HH:MM format, for example 00:10.") from exc


def wait_until(target: datetime, logger: logging.Logger) -> None:
    seconds = max(0.0, (target - datetime.now()).total_seconds())
    if seconds > 0:
        logger.info("Next scheduled run: %s", target.strftime("%Y-%m-%d %H:%M"))
    while seconds > 0:
        time.sleep(min(seconds, 30.0))
        seconds = max(0.0, (target - datetime.now()).total_seconds())


def run_daily(logger: logging.Logger) -> None:
    hour, minute = parse_run_at(RUN_AT)
    last_successful_date = None
    logger.info("Daily schedule enabled. Run time: %s", RUN_AT)
    logger.info("Press Ctrl+C to stop.")

    while True:
        now = datetime.now()
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)

        # If the script starts after today's scheduled time, run now.
        if now >= target and last_successful_date != now.date():
            target = now
        elif last_successful_date == now.date() or now < target:
            if last_successful_date == now.date():
                target += timedelta(days=1)

        wait_until(target, logger)

        # Keep retrying at the configured interval until a login is verified.
        while True:
            try:
                refresh_session(logger)
                last_successful_date = datetime.now().date()
                break
            except PortalError as exc:
                logger.error("Operation failed: %s", exc)
                logger.warning(
                    "Retrying in %d minutes.", RETRY_EVERY_MINUTES
                )
                time.sleep(RETRY_EVERY_MINUTES * 60)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Refresh the Amirkabir University internet portal session."
    )
    parser.add_argument(
        "--now",
        action="store_true",
        help="Run once immediately instead of waiting for the daily schedule.",
    )
    args = parser.parse_args()
    logger = setup_logging()

    try:
        # Validate the time setting even when using --now.
        parse_run_at(RUN_AT)
        if args.now:
            refresh_session(logger)
        else:
            run_daily(logger)
        return 0
    except KeyboardInterrupt:
        logger.info("Script stopped by user.")
        return 0
    except PortalError as exc:
        logger.error("Error: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
