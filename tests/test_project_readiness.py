from datetime import date
import unittest

from project_readiness import BIP_RAW, SOURCES, bitcoin_record, cloudflare_record, refresh_project


def cloudflare(key="\u2705 X25519MLKEM768", signatures="\U0001f4dd Planned"):
    return f"""## Visitor to Cloudflare

Inbound TLS 1.3 from end-user clients to Cloudflare's edge.

| Protection | Status |
| --- | --- |
| Key agreement | {key} |
| Signatures | {signatures} |

## Cloudflare to origin

| Protection | Status |
| --- | --- |
| Signatures | \u2705 ML-DSA |
""".encode()


def bip(status):
    return f"""<pre>
  BIP: 360
  Layer: Consensus (soft fork)
  Title: Pay-to-Merkle-Root (P2MR)
  Status: {status}
  Type: Specification
</pre>
""".encode()


class ProjectReadinessTest(unittest.TestCase):
    def test_cloudflare_only_counts_visitor_to_edge(self):
        current = cloudflare_record(cloudflare())
        self.assertEqual(current["stage"], "production")
        self.assertEqual(set(current["verifiedChecks"]), {"live"})
        self.assertTrue(current["liveKeyAgreement"])
        upgraded = cloudflare_record(cloudflare(signatures="\u2705 Merkle Tree Certificates"))
        self.assertEqual(set(upgraded["verifiedChecks"]), {"live", "authentication"})
        withdrawn = cloudflare_record(cloudflare(key="Withdrawn"))
        self.assertIsNone(withdrawn["stage"])
        self.assertEqual(withdrawn["verifiedChecks"], {})
        self.assertFalse(withdrawn["liveKeyAgreement"])

    def test_bitcoin_tracks_deployment_and_withdrawal(self):
        for status, stage in (("Draft", "planning"), ("Complete", "planning"),
                              ("Deployed", "production"), ("Closed", None)):
            with self.subTest(status=status):
                self.assertEqual(bitcoin_record(bip(status))["stage"], stage)
        self.assertEqual(set(bitcoin_record(bip("Deployed"))["verifiedChecks"]), {"live"})
        self.assertEqual(bitcoin_record(bip("Closed"))["verifiedChecks"], {})

    def test_refresh_preserves_the_last_verified_evidence_when_sources_change(self):
        self.assertEqual(SOURCES["bitcoin-bip360"], BIP_RAW)
        first = refresh_project("bitcoin-bip360", lambda _: bip("Deployed"), date(2026, 12, 7), {})
        failed = refresh_project("bitcoin-bip360", lambda _: b"Unrecognized format", date(2026, 12, 8), first)
        self.assertEqual(failed["status"], "unavailable")
        self.assertEqual(failed["checkedOn"], "2026-12-08")
        self.assertEqual(failed["verifiedOn"], "2026-12-07")
        self.assertEqual(failed["verifiedChecks"], first["verifiedChecks"])
        restored = refresh_project("bitcoin-bip360", lambda _: bip("Closed"), date(2026, 12, 9), failed)
        self.assertEqual(restored["status"], "verified")
        self.assertIsNone(restored["stage"])
        self.assertEqual(restored["verifiedChecks"], {})
