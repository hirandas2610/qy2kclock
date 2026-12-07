from datetime import date
import unittest
from unittest.mock import patch
from ssl import SSLCertVerificationError
from urllib.error import URLError

from readiness_targets import WATCH, collect_target, published_target


DAY = date(2026, 12, 5)
RBI_URL = "https://rbi.org.in/notification"
BIP_URL = WATCH["Bitcoin BIPs"][1]


class ReadinessTargetsTest(unittest.TestCase):
    def test_banking_date_comes_from_authority_document(self):
        index = WATCH["Reserve Bank of India"][1]
        data = {
            index: f"""<rss><channel><item><title>Post-quantum cryptography for banks</title>
                <link>{RBI_URL}</link></item></channel></rss>""".encode(),
            RBI_URL: b"<p><strong>Banks</strong> must complete post-quantum migration by the end of 2029.</p>",
        }
        result = collect_target("Reserve Bank of India", data.__getitem__, DAY)
        self.assertEqual(result["date"], "2029-12-31")
        self.assertEqual(result["domain"], "Banking & Finance")
        self.assertEqual(result["url"], RBI_URL)

    def test_telecom_feed_ignores_external_links(self):
        index = WATCH["FCC"][1]
        payload = b"""<rss><channel><item><title>Post-quantum cryptography for telecom</title>
            <link>https://example.org/announcement</link></item></channel></rss>"""
        self.assertIsNone(collect_target("FCC", {index: payload}.__getitem__, DAY))

    def test_pilot_forecast_and_draft_dates_do_not_count(self):
        pilot = b"<p>Telecom operators must complete a post-quantum pilot by 2028-07-01.</p>"
        draft = b"Status: Draft\nBIP 360 activation is scheduled for 2028-07-01."
        advisory = b"<p>Banks should complete post-quantum migration by 2030-01-01.</p>"
        self.assertIsNone(published_target("Telecommunications", pilot, DAY, "https://fcc.gov/n", "FCC"))
        self.assertIsNone(published_target("Crypto", draft, DAY, BIP_URL, "Bitcoin BIPs"))
        self.assertIsNone(published_target("Banking & Finance", advisory, DAY, RBI_URL, "Reserve Bank of India"))

    def test_bitcoin_requires_active_or_deployed_status(self):
        active = b"Status: Deployed\nBIP 360 activation is scheduled for August 1, 2028."
        self.assertEqual(published_target("Crypto", active, DAY, BIP_URL, "Bitcoin BIPs")["date"], "2028-08-01")

    def test_conflicting_dates_from_one_authority_do_not_count(self):
        article = b"""<p>Banks must complete post-quantum migration by 2029-01-01.
        Banks must complete post-quantum migration by 2030-01-01.</p>"""
        self.assertIsNone(published_target("Banking & Finance", article, DAY, RBI_URL, "Reserve Bank of India"))

    def test_trai_retries_certificate_failure_on_official_alternate(self):
        index = WATCH["TRAI"][1]
        alternate = index.replace("www.trai.gov.in", "trai.gov.in")
        article = "https://trai.gov.in/notifications/test"
        requests = []

        def fetch(url):
            requests.append(url)
            if url == index:
                raise URLError(SSLCertVerificationError("fixture untrusted certificate"))
            if url == alternate:
                return b'<a href="/notifications/test">Post-quantum migration for telecom</a>'
            if url == article:
                return b"<p>Telecom carriers must complete post-quantum migration by 2030-12-31.</p>"
            self.fail(f"Unexpected URL {url}")

        result = collect_target("TRAI", fetch, DAY)
        self.assertEqual(requests, [index, alternate, article])
        self.assertEqual(result["url"], article)
        self.assertEqual(result["date"], "2030-12-31")

    def test_trai_reports_unavailable_if_both_certificates_fail(self):
        def fetch(_url):
            raise URLError(SSLCertVerificationError("fixture untrusted certificate"))

        with patch("readiness_targets.fetch_trai_with_windows", return_value=None), self.assertRaises(URLError):
            collect_target("TRAI", fetch, DAY)

    def test_trai_uses_verified_windows_transport_after_both_certificate_errors(self):
        def fetch(_url):
            raise URLError(SSLCertVerificationError("fixture untrusted certificate"))

        with patch("readiness_targets.fetch_trai_with_windows", return_value=b"<html>No matching notices</html>") as fallback:
            self.assertIsNone(collect_target("TRAI", fetch, DAY))
            fallback.assert_called_once_with(WATCH["TRAI"][1])
