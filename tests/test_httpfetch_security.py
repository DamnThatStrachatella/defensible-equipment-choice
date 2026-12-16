import ssl
import unittest
import urllib.error
import urllib.request
from unittest.mock import Mock, patch

from ingest import httpfetch


class HTTPFetchSecurityTests(unittest.TestCase):
    def test_bad_scheme_credentials_and_controls_rejected_before_io(self):
        for url in (
            "file:///etc/passwd",
            "ftp://example.invalid/a",
            "https://user:pass@example.invalid",
            "https://example.invalid/\nsecret",
        ):
            with (
                self.subTest(url=url),
                patch.object(httpfetch, "_download") as download,
            ):
                with self.assertRaises(ValueError):
                    httpfetch.fetch(url)
                download.assert_not_called()

    def test_redirect_cannot_change_scheme_or_downgrade_tls(self):
        handler = httpfetch.SafeRedirect()
        request = urllib.request.Request("https://example.invalid/start")
        for target in ("file:///secret", "http://example.invalid/end"):
            with (
                self.subTest(target=target),
                self.assertRaises((ValueError, urllib.error.URLError)),
            ):
                handler.redirect_request(request, None, 302, "Found", {}, target)

    def test_body_limit_and_verified_tls_context(self):
        response = Mock()
        response.read.return_value = b"x" * 5
        opener = Mock()
        opener.open.return_value.__enter__ = Mock(return_value=response)
        opener.open.return_value.__exit__ = Mock(return_value=False)
        with patch.object(
            httpfetch.urllib.request, "build_opener", return_value=opener
        ) as factory, self.assertRaises(ValueError):
            httpfetch._download("https://example.invalid", 4, 1)
        handler = next(
            h
            for h in factory.call_args.args
            if isinstance(h, urllib.request.HTTPSHandler)
        )
        self.assertEqual(handler._context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(handler._context.check_hostname)
        response.read.assert_called_once_with(5)

    def test_robots_failure_is_not_permission(self):
        with patch.object(httpfetch, "_download", side_effect=OSError("offline")):
            self.assertFalse(httpfetch._robots_allowed("https://example.invalid/page"))
        for code, allowed in (
            (401, False),
            (403, False),
            (404, True),
            (410, True),
            (500, False),
        ):
            error = urllib.error.HTTPError(
                "https://example.invalid/robots.txt", code, "fixture", {}, None
            )
            with patch.object(httpfetch, "_download", side_effect=error):
                self.assertEqual(
                    httpfetch._robots_allowed("https://example.invalid/page"), allowed
                )
