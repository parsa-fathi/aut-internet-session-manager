"""Offline unit tests for portal HTML parsing and URL safety helpers."""

from __future__ import annotations

import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import aut_internet  # noqa: E402


class LoginFormParserTests(unittest.TestCase):
    def test_extracts_login_form_and_hidden_fields(self) -> None:
        html = '''
        <form method="post" action="https://login.aut.ac.ir/login" name="login">
            <input name="username" type="text" value="">
            <input name="password" type="password" value="">
            <input type="hidden" name="dst" value="">
            <input type="hidden" name="popup" value="false">
            <input type="hidden" name="erase-cookie" value="false">
        </form>
        '''
        parser = aut_internet.LoginFormParser()
        parser.feed(html)

        form = parser.login_form()
        self.assertIsNotNone(form)
        assert form is not None
        self.assertEqual(form["method"], "post")
        self.assertEqual(form["action"], "https://login.aut.ac.ir/login")
        self.assertEqual(form["fields"]["popup"], "false")
        self.assertIn("erase-cookie", form["fields"])

    def test_returns_none_when_login_form_is_missing(self) -> None:
        parser = aut_internet.LoginFormParser()
        parser.feed('<html><body><p>Logged in</p></body></html>')
        self.assertIsNone(parser.login_form())


class LogoutLinkParserTests(unittest.TestCase):
    def test_extracts_session_specific_logout_link(self) -> None:
        html = '<a href="/logout/session-token-123">Logout</a>'
        parser = aut_internet.LogoutLinkParser()
        parser.feed(html)
        self.assertEqual(parser.logout_href, "/logout/session-token-123")

    def test_ignores_unrelated_links(self) -> None:
        parser = aut_internet.LogoutLinkParser()
        parser.feed('<a href="/status">Status</a><a href="/login">Login</a>')
        self.assertIsNone(parser.logout_href)


class PortalURLSafetyTests(unittest.TestCase):
    def test_accepts_known_https_portal_hosts(self) -> None:
        self.assertEqual(
            aut_internet.validate_portal_url("https://login.aut.ac.ir/login"),
            "https://login.aut.ac.ir/login",
        )

    def test_rejects_http_and_untrusted_hosts(self) -> None:
        for url in (
            "http://internet.aut.ac.ir/logout/token",
            "https://example.com/logout/token",
            "https://login.aut.ac.ir.example.com/login",
        ):
            with self.subTest(url=url):
                with self.assertRaises(aut_internet.PortalError):
                    aut_internet.validate_portal_url(url)

    def test_redacts_session_token_from_logout_url(self) -> None:
        url = "https://internet.aut.ac.ir/logout/private-session-token?next=/status"
        safe_url = aut_internet.safe_url_for_log(url)
        self.assertEqual(
            safe_url,
            "https://internet.aut.ac.ir/logout/<redacted>",
        )
        self.assertNotIn("private-session-token", safe_url)


class CredentialsSafetyTests(unittest.TestCase):
    def test_rejects_non_object_credentials_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            credentials_path = Path(tmp_dir) / "credentials.json"
            credentials_path.write_text('["user", "password"]', encoding="utf-8")
            with mock.patch.object(aut_internet, "CREDENTIALS_FILE", credentials_path):
                with self.assertRaises(aut_internet.PortalError):
                    aut_internet.load_credentials()

    def test_rejects_non_string_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            credentials_path = Path(tmp_dir) / "credentials.json"
            credentials_path.write_text(
                json.dumps({"username": None, "password": "secret"}),
                encoding="utf-8",
            )
            with mock.patch.object(aut_internet, "CREDENTIALS_FILE", credentials_path):
                with self.assertRaises(aut_internet.PortalError):
                    aut_internet.load_credentials()

    def test_validates_credentials_before_creating_network_session(self) -> None:
        logger = logging.getLogger("credentials-preflight-test")
        with mock.patch(
            "aut_internet.load_credentials",
            side_effect=aut_internet.PortalError("Invalid credentials file"),
        ), mock.patch("aut_internet.make_session") as make_session:
            with self.assertRaises(aut_internet.PortalError):
                aut_internet.refresh_session(logger)
            make_session.assert_not_called()


class ScheduleParsingTests(unittest.TestCase):
    def test_parses_24_hour_schedule(self) -> None:
        self.assertEqual(aut_internet.parse_run_at("00:10"), (0, 10))
        self.assertEqual(aut_internet.parse_run_at("23:59"), (23, 59))

    def test_rejects_invalid_schedule(self) -> None:
        for value in ("24:00", "12:60", "noon", "9:05"):
            with self.subTest(value=value):
                with self.assertRaises(aut_internet.PortalError):
                    aut_internet.parse_run_at(value)


if __name__ == "__main__":
    unittest.main()
