from datetime import date
import json
import unittest

from model import baseline
from update import DID, update

DAY = date(2026, 12, 5)
RSS = '''<rss xmlns:arxiv="http://arxiv.org/schemas/atom"><channel>{}</channel></rss>'''
PAPER = '''<item><title>Experimental demonstration of below-threshold error correction</title>
<link>https://arxiv.org/abs/{identifier}</link>
<pubDate>{stamp}</pubDate><arxiv:announce_type>new</arxiv:announce_type></item>'''
NEWS = '''<item><title>New quantum processor tests</title>
<link>https://phys.org/news/example.html</link>
<pubDate>Fri, 04 Dec 2026 22:00:00 GMT</pubDate></item>'''
POST = {"post": {"author": {"did": DID}, "uri": f"at://{DID}/app.bsky.feed.post/example",
                 "record": {"text": "Paper on qubits https://arxiv.org/abs/2612.00001",
                            "createdAt": "2026-12-04T20:00:00Z"}}}


def fixtures():
    yesterday = PAPER.format(identifier="2612.00001", stamp="Fri, 04 Dec 2026 05:00:00 GMT")
    today = PAPER.format(identifier="2612.00002", stamp="Sat, 05 Dec 2026 05:00:00 GMT")
    return {"arXiv": RSS.format(yesterday + yesterday + today).encode(),
            "Phys.org": RSS.format(NEWS).encode(),
            "Bluesky": json.dumps({"feed": [POST]}).encode()}


REGISTRY = {"xAccounts": {}, "reviews": []}


def reviewed(kind="peer_reviewed", qubits=900_000):
    return {
        "xAccounts": {},
        "reviews": [{
            "id": "fixture-comparison", "day": "2026-12-04",
            "title": "Synthetic test comparison", "source": "Test journal",
            "url": "https://example.org/new", "kind": kind,
            "measurement": "Synthetic updated qubit estimate.",
            "reason": "Comparable conditions in this fixture.",
            "comparison": {
                "target": "RSA-2048", "runtimeHours": 24,
                "previousQubits": 1_000_000, "updatedQubits": qubits,
                "previousUrl": "https://example.org/previous",
                "matchedConditions": "Same architecture, physical error, cycle time and success criteria.",
            },
        }],
    }


class ForecastTest(unittest.TestCase):
    def test_survey_fit_and_quantile_order(self):
        self.assertAlmostEqual(baseline(10), 0.385)
        self.assertAlmostEqual(baseline(15), 0.605)
        snapshot = update(DAY, {}, {}, REGISTRY, baseline=True)
        dates = list(snapshot["quantiles"].values())
        self.assertEqual(sorted(dates), dates)
        probabilities = [point["p"] for point in snapshot["curve"]]
        self.assertEqual(sorted(probabilities), probabilities)

    def test_discovery_never_moves_clock(self):
        snapshot = update(DAY, {}, fixtures(), REGISTRY)
        self.assertEqual(set(snapshot["sources"].values()), {"checked"})
        self.assertEqual(len(snapshot["evidence"]), 4)
        self.assertIn(DAY.isoformat(), [entry["day"] for entry in snapshot["evidence"]])
        self.assertEqual(snapshot["pendingEvidence"], [])
        self.assertEqual(snapshot["modelInputs"], {})
        self.assertEqual(snapshot["movement"]["days"], 0)
        self.assertEqual(update(DAY, snapshot, fixtures(), REGISTRY), snapshot)

    def test_feed_failures_preserve_data(self):
        snapshot = update(DAY, {}, fixtures(), REGISTRY)
        failures = {source: OSError("fixture outage") for source in fixtures()}
        following = update(date(2026, 12, 6), snapshot, failures, REGISTRY)
        self.assertEqual(set(following["sources"].values()), {"unavailable"})
        self.assertEqual(len(following["evidence"]), 4)
        self.assertEqual(following["pendingEvidence"], [])
        self.assertEqual(following["quantiles"], snapshot["quantiles"])

    def test_reviewed_revisions_move_both_ways_and_explain_the_delta(self):
        snapshot = update(DAY, {}, fixtures(), reviewed())
        change = snapshot["movement"]
        self.assertLess(change["days"], 0)
        self.assertEqual(sum(item["days"] for item in change["items"]), change["days"])
        self.assertEqual(update(DAY, snapshot, fixtures(), reviewed()), snapshot)
        next_day = date(2026, 12, 6)
        quiet = update(next_day, snapshot, fixtures(), reviewed())
        self.assertEqual(quiet["movement"]["days"], 0)
        self.assertEqual(quiet["quantiles"], snapshot["quantiles"])
        revised = update(next_day, snapshot, fixtures(), reviewed(qubits=1_100_000))
        self.assertGreater(revised["movement"]["days"], 0)
        self.assertEqual(revised["movement"]["items"][0]["change"], "Revised")
        self.assertEqual(len(revised["history"]), 2)

    def test_preprint_and_future_review_are_not_eligible(self):
        with self.assertRaisesRegex(ValueError, "post-baseline reviewed research"):
            update(DAY, {}, fixtures(), reviewed(kind="experimental_preprint"))
        registry = reviewed()
        registry["reviews"][0]["day"] = DAY.isoformat()
        self.assertEqual(update(DAY, {}, fixtures(), registry)["modelInputs"], {})
