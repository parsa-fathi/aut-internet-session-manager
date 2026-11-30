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


# User preferences are stored locally. Passwords are stored in the OS credential vault.
SETTINGS_FILE = BASE_DIR / "settings.json"
KEYRING_SERVICE = "AUT Internet Session Manager"

DEFAULT_SETTINGS = {
    "username": "",
    "remember_password": True,
    "run_at": RUN_AT,
    "retry_every_minutes": RETRY_EVERY_MINUTES,
    "request_timeout_seconds": REQUEST_TIMEOUT_SECONDS,
    "logout_verify_attempts": LOGOUT_VERIFY_ATTEMPTS,
    "logout_verify_interval_seconds": LOGOUT_VERIFY_INTERVAL_SECONDS,
}


def normalize_settings(data: dict) -> dict:
    """Validate and normalize the non-secret application settings."""
    if not isinstance(data, dict):
        raise PortalError("Settings must be stored as a JSON object.")

    settings = dict(DEFAULT_SETTINGS)
    settings.update(data)

    username = settings.get("username", "")
    if not isinstance(username, str):
        raise PortalError("Username in settings must be a string.")
    settings["username"] = username.strip()

    remember_password = settings.get("remember_password", True)
    if not isinstance(remember_password, bool):
        raise PortalError("remember_password must be true or false.")
    settings["remember_password"] = remember_password

    run_at = settings.get("run_at", RUN_AT)
    if not isinstance(run_at, str):
        raise PortalError("The daily run time must be text in HH:MM format.")
    settings["run_at"] = run_at.strip()
    parse_run_at(settings["run_at"])

    ranges = {
        "retry_every_minutes": (1, 1440),
        "request_timeout_seconds": (1, 300),
        "logout_verify_attempts": (1, 20),
        "logout_verify_interval_seconds": (0, 60),
    }
    for key, (minimum, maximum) in ranges.items():
        value = settings.get(key)
        if isinstance(value, bool):
            raise PortalError(f"{key} must be a whole number.")
        try:
            number = int(value)
        except (TypeError, ValueError) as exc:
            raise PortalError(f"{key} must be a whole number.") from exc
        if str(value).strip() not in {str(number), f"+{number}"}:
            raise PortalError(f"{key} must be a whole number.")
        if not minimum <= number <= maximum:
            raise PortalError(
                f"{key} must be between {minimum} and {maximum}."
            )
        settings[key] = number

    return settings


def load_settings() -> dict:
    """Load saved preferences, or return defaults on first launch."""
    if not SETTINGS_FILE.exists():
        return dict(DEFAULT_SETTINGS)
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PortalError(f"Could not read settings.json: {exc}") from exc
    return normalize_settings(data)


def save_settings(data: dict) -> dict:
    """Persist preferences without storing the account password."""
    settings = normalize_settings(data)
    temporary_file = SETTINGS_FILE.with_name(SETTINGS_FILE.name + ".tmp")
    try:
        temporary_file.write_text(
            json.dumps(settings, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary_file.replace(SETTINGS_FILE)
    except OSError as exc:
        try:
            temporary_file.unlink(missing_ok=True)
        except OSError:
            pass
        raise PortalError(f"Could not save settings.json: {exc}") from exc
    return settings


def get_saved_password(username: str) -> Optional[str]:
    """Read a password from the operating system's credential store."""
    try:
        import keyring
        return keyring.get_password(KEYRING_SERVICE, username)
    except Exception as exc:
        raise PortalError(
            "The operating system credential store is not available. "
            "Install the requirements and try again."
        ) from exc


def store_password(username: str, password: str) -> None:
    """Save a password in the operating system's credential store."""
    if not username or not password:
        raise PortalError("A username and password are required.")
    try:
        import keyring
        keyring.set_password(KEYRING_SERVICE, username, password)
        saved = keyring.get_password(KEYRING_SERVICE, username)
        if saved != password:
            raise RuntimeError("Credential store did not confirm the saved value.")
    except Exception as exc:
        raise PortalError(
            "Could not save the password in the operating system credential store. "
            "Check that Windows Credential Manager is available."
        ) from exc


def delete_saved_password(username: str) -> None:
    """Remove a previously saved password when the user disables remember-password."""
    if not username:
        return
    try:
        import keyring
        try:
            keyring.delete_password(KEYRING_SERVICE, username)
        except (
            keyring.errors.PasswordDeleteError,
            keyring.errors.NoKeyringError,
        ):
            # No configured vault means there is nothing this app can remove.
            # The saved preference is still set to false, so the app will not
            # read or use a remembered password on the next launch.
            pass
    except Exception as exc:
        raise PortalError(
            "Could not remove the saved password from the operating system credential store."
        ) from exc


def apply_settings(settings: dict) -> None:
    """Apply validated settings to the session manager's runtime defaults."""
    global RUN_AT, RETRY_EVERY_MINUTES, REQUEST_TIMEOUT_SECONDS
    global LOGOUT_VERIFY_ATTEMPTS, LOGOUT_VERIFY_INTERVAL_SECONDS
    values = normalize_settings(settings)
    RUN_AT = values["run_at"]
    RETRY_EVERY_MINUTES = values["retry_every_minutes"]
    REQUEST_TIMEOUT_SECONDS = values["request_timeout_seconds"]
    LOGOUT_VERIFY_ATTEMPTS = values["logout_verify_attempts"]
    LOGOUT_VERIFY_INTERVAL_SECONDS = values["logout_verify_interval_seconds"]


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
    if sys.stdout is not None:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    logger.addHandler(file_handler)
    return logger


def load_credentials_from_file() -> tuple[str, str]:
    """Read the legacy credentials.json file for backward compatibility."""
    if not CREDENTIALS_FILE.exists():
        raise PortalError(
            "No account is configured. Enter your username and password in the desktop app."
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
        raise PortalError("Username or password is not configured.")
    return username, password


def load_credentials() -> tuple[str, str]:
    """Load credentials from the OS vault; support the old JSON file as fallback."""
    settings = load_settings()
    username = settings.get("username", "").strip()

    if not settings.get("remember_password", True):
        raise PortalError(
            "Password remembering is disabled in the saved settings. "
            "Open the desktop app to enter the password for this session."
        )

    if username:
        try:
            password = get_saved_password(username)
        except PortalError:
            password = None
            if not CREDENTIALS_FILE.exists():
                raise
        if password:
            return username, password

        # A matching legacy file can be used until the desktop app migrates it.
        if CREDENTIALS_FILE.exists():
            legacy_username, legacy_password = load_credentials_from_file()
            if legacy_username == username:
                return legacy_username, legacy_password
        raise PortalError(
            "The saved password was not found in the operating system credential store. "
            "Open the desktop app and enter the password again."
        )

    return load_credentials_from_file()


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


def refresh_session(
    logger: logging.Logger,
    credentials: Optional[tuple[str, str]] = None,
) -> None:
    logger.info("========== Starting session check and refresh ==========")

    # Validate credentials before logging out. A missing or malformed local
    # credentials file must never destroy an otherwise valid portal session.
    username, password = credentials if credentials is not None else load_credentials()
    if not username.strip() or not password:
        raise PortalError("A username and password are required.")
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


def wait_until(
    target: datetime,
    logger: logging.Logger,
    stop_event=None,
) -> bool:
    """Wait for a target time. Return False when a caller requests a stop."""
    seconds = max(0.0, (target - datetime.now()).total_seconds())
    if seconds > 0:
        logger.info("Next scheduled run: %s", target.strftime("%Y-%m-%d %H:%M"))
    while seconds > 0:
        if stop_event is not None:
            if stop_event.wait(min(seconds, 30.0)):
                return False
        else:
            time.sleep(min(seconds, 30.0))
        seconds = max(0.0, (target - datetime.now()).total_seconds())
    return stop_event is None or not stop_event.is_set()


def run_daily(
    logger: logging.Logger,
    stop_event=None,
    credentials: Optional[tuple[str, str]] = None,
) -> None:
    """Run the daily scheduler, with optional GUI stop control and credentials."""
    hour, minute = parse_run_at(RUN_AT)
    last_successful_date = None
    logger.info("Daily schedule enabled. Run time: %s", RUN_AT)
    logger.info("The scheduler is running. Use Stop in the app to end it.")

    while stop_event is None or not stop_event.is_set():
        now = datetime.now()
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)

        # If the script starts after today's scheduled time, run now.
        if now >= target and last_successful_date != now.date():
            target = now
        elif last_successful_date == now.date() or now < target:
            if last_successful_date == now.date():
                target += timedelta(days=1)

        if not wait_until(target, logger, stop_event):
            break

        # Keep retrying at the configured interval until a login is verified.
        while stop_event is None or not stop_event.is_set():
            try:
                refresh_session(logger, credentials=credentials)
                last_successful_date = datetime.now().date()
                break
            except PortalError as exc:
                logger.error("Operation failed: %s", exc)
                logger.warning(
                    "Retrying in %d minutes.", RETRY_EVERY_MINUTES
                )
                if stop_event is not None:
                    if stop_event.wait(RETRY_EVERY_MINUTES * 60):
                        break
                else:
                    time.sleep(RETRY_EVERY_MINUTES * 60)

    logger.info("Daily scheduler stopped.")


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
        # Apply saved preferences before running in either CLI or GUI mode.
        apply_settings(load_settings())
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
