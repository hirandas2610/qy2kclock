from datetime import date, datetime, timezone
from email.utils import format_datetime
import unittest

from auto_evidence import FIELDS, estimate_rows
from tests.test_forecast import fixtures
from update import update

BASE = "https://globalriskinstitute.org/publication/fixture-baseline/"
FIRST = "https://quantum-journal.org/papers/q-2026-12-04-1234/"
NEXT = "https://quantum-journal.org/papers/q-2026-12-05-1235/"
DAY = date(2026, 12, 5)
REGISTRY = {"xAccounts": {}, "reviews": []}


def report(day, qubits, previous=None, *, runtime="24", rate="0.001", architecture="Surface code"):
    headers = "".join(f"<th>{name}</th>" for name in (*FIELDS, "previous estimate"))
    link = f'<a href="{previous}">Source</a>' if previous else ""
    values = ("RSA-2048", runtime, qubits, architecture, rate, 1000, ".99", link)
    cells = "".join(f"<td>{value}</td>" for value in values)
    return (f'<meta name="datePublished" content="{day}"><h1>Fixture estimate</h1>'
            f'<table><tr>{headers}</tr><tr>{cells}</tr></table>').encode()


def run(day, previous, url, documents, *, same_day=False):
    payloads = fixtures()
    payloads["Phys.org"] = payloads["Phys.org"].replace(
        b"</title>", f'</title><description><![CDATA[<a href="{url}">Primary paper</a>]]></description>'.encode(), 1)
    if same_day:
        stamp = datetime(day.year, day.month, day.day, 8, tzinfo=timezone.utc)
        payloads["Phys.org"] = payloads["Phys.org"].replace(
            b"Fri, 04 Dec 2026 22:00:00 GMT", format_datetime(stamp, usegmt=True).encode())
    return update(day, previous, payloads, REGISTRY, evidence_fetch=documents.__getitem__)


class AutoEvidenceTest(unittest.TestCase):
    def test_publishes_and_replaces_a_linked_estimate_without_double_counting(self):
        documents = {
            BASE: report("2026-02-01", 1_000_000),
            FIRST: report("2026-12-04", 800_000, BASE),
            NEXT: report("2026-12-05", 700_000, FIRST),
        }
        first = run(DAY, {}, FIRST, documents)
        self.assertTrue(first["reviews"][0]["automatic"])
        decision = first["evidenceDecisions"]["phys.org/news/example.html"]
        self.assertEqual((decision["status"], decision["targets"]), ("approved", ["RSA-2048"]))
        self.assertLess(first["movement"]["days"], 0)
        self.assertEqual(run(DAY, first, FIRST, documents), first)
        tomorrow = date(2026, 12, 6)
        second = run(tomorrow, first, NEXT, documents)
        self.assertEqual(list(second["modelInputs"]), ["auto:RSA-2048"])
        comparison = second["modelInputs"]["auto:RSA-2048"]["comparison"]
        self.assertEqual((comparison["previousQubits"], comparison["updatedQubits"]), (1_000_000, 700_000))
        self.assertEqual(second["movement"]["items"][0]["change"], "Revised")
        self.assertEqual(run(tomorrow, second, NEXT, documents), second)

    def test_publishes_and_approves_same_day_discovery_in_one_run(self):
        documents = {BASE: report("2026-02-01", 1_000_000), FIRST: report(DAY.isoformat(), 800_000, BASE)}
        snapshot = run(DAY, {}, FIRST, documents, same_day=True)
        self.assertEqual(snapshot["evidenceDay"], DAY.isoformat())
        self.assertTrue(any(item["day"] == DAY.isoformat() and item["source"] == "Phys.org"
                            for item in snapshot["evidence"]))
        self.assertEqual(snapshot["pendingEvidence"], [])
        self.assertEqual(snapshot["reviews"][0]["day"], DAY.isoformat())
        self.assertLess(snapshot["movement"]["days"], 0)
        self.assertEqual(run(DAY, snapshot, FIRST, documents, same_day=True), snapshot)

    def test_mismatched_incomplete_or_untrusted_evidence_stays_in_discovery(self):
        for document in (
            report("2026-12-04", 800_000, BASE, runtime="12"),
            report("2026-12-04", 800_000, BASE, rate="0.002"),
            report("2026-12-04", 800_000, BASE, architecture="Unknown"),
            report("2026-12-04", 800_000, "https://example.com/baseline"),
            report("2026-12-06", 800_000, BASE),
        ):
            with self.subTest(document=document):
                result = run(DAY, {}, FIRST, {BASE: report("2026-02-01", 1_000_000), FIRST: document})
                self.assertEqual(result["modelInputs"], {})
                decision = result["evidenceDecisions"]["phys.org/news/example.html"]
                self.assertEqual(decision["status"], "discovery")
                self.assertTrue(decision["reason"])
                self.assertEqual(result["movement"]["days"], 0)
                self.assertTrue(any(item["source"] == "Phys.org" for item in result["evidence"]))

    def test_matches_equivalent_explicit_units(self):
        comparison = (report("2026-12-04", 800_000, BASE, runtime="1", rate="0.1")
                      .replace(b"runtime (hours)", b"runtime (days)")
                      .replace(b"physical error rate", b"physical error rate (%)")
                      .replace(b"cycle time (ns)", "cycle time (µs)".encode())
                      .replace(b"<td>1000</td>", b"<td>1</td>")
                      .replace(b"success probability", b"success probability (%)")
                      .replace(b"<td>.99</td>", b"<td>99</td>"))
        result = run(DAY, {}, FIRST, {BASE: report("2026-02-01", 1_000_000), FIRST: comparison})
        self.assertEqual(result["modelInputs"]["auto:RSA-2048"]["comparison"]["updatedQubits"], 800_000)

    def test_replays_public_benchmark_examples_without_promoting_different_runtimes(self):
        # Transcribed resource/runtime points, not copies of the papers' table layouts.
        # https://quantum-journal.org/papers/q-2021-04-15-433/
        # https://arxiv.org/abs/2603.28627
        examples = [
            ("RSA-2048", "2021-04-15", "20,000,000", "8", "Surface code"),
            ("P-256", "2026-03-31", "26,000", "a few days", "Neutral-atom array"),
        ]
        for target, day, qubits, runtime, architecture in examples:
            with self.subTest(target=target):
                document = report(day, qubits, runtime=runtime, architecture=architecture)
                document = document.replace(b"<td>RSA-2048</td>", f"<td>{target}</td>".encode())
                self.assertEqual(list(estimate_rows(document, FIRST)), [])

    def test_preserves_active_forecast_if_a_publisher_is_unavailable(self):
        first = run(DAY, {}, FIRST, {BASE: report("2026-02-01", 1_000_000),
                                    FIRST: report("2026-12-04", 800_000, BASE)})
        def offline(_url):
            raise OSError("fixture unavailable")

        result = update(date(2026, 12, 6), first, fixtures(), REGISTRY, evidence_fetch=offline)
        self.assertEqual(result["quantiles"], first["quantiles"])
        self.assertEqual(result["modelInputs"], first["modelInputs"])
