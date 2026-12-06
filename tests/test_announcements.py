from datetime import date
import unittest

from announcements import QUANTINUUM_RELEASES, SITES, collect_announcements
from update import TOPIC, iso_day, update


class AnnouncementsTest(unittest.TestCase):
    def test_official_sites_and_x_links_are_collected_without_scoring(self):
        markup = {
            "Quantinuum": b'<h1>Fault-tolerant quantum computation</h1><time datetime="2026-12-02">',
            "Google Quantum AI": b'''<script type="application/ld+json">
              {"@graph":[{"datePublished":"2026-12-03","headline":"Quantum error correction"}]}
              </script>''',
            "IBM Quantum": b'<h1>Quantum processor benchmark</h1><div>Date</div><div>4 Dec 2026</div>',
        }
        registry = {"xAccounts": {"IBM Research": "https://x.com/IBMResearch"}, "reviews": [],
                    "researchWatchlist": {name: listing for name, (listing, _) in SITES.items()}}
        sources = {}
        for name, (listing, prefix) in SITES.items():
            article = prefix + "article"
            hrefs = f'<a href="{article}">Article</a><a href="{article}?foo=1">Duplicate</a>'
            body = markup[name] + b'''
              <a href="https://twitter.com/IBMResearch/status/123?s=10">Original post</a>
              <a href="https://x.com/IBMResearch/status/123">Duplicate post</a>
              <a href="https://x.com/unknown/status/124">Untrusted account</a>
              <a href="https://twitter.com/intent/tweet?text=share">Share button</a>'''
            records, status = collect_announcements(
                name, lambda url: hrefs.encode() if url == listing else body,
                {"ibmresearch"}, "2026-12-01", "2026-12-05", iso_day, TOPIC,
            )
            self.assertEqual(status, "checked")
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["xPosts"], ["https://x.com/IBMResearch/status/123"])
            sources[name] = records, status

        snapshot = update(date(2026, 12, 5), {}, {}, registry, baseline=True, announcements=sources)
        self.assertEqual(len(snapshot["evidence"]), 3)
        self.assertEqual(snapshot["modelInputs"], {})
        self.assertEqual(snapshot["movement"]["days"], 0)

    def test_source_with_no_parseable_articles_reports_failure(self):
        with self.assertRaisesRegex(ValueError, "No title and publication date"):
            collect_announcements("IBM Quantum", lambda _: b'<a href="/quantum/blog/article">Article</a>',
                                  set(), "2026-12-01", "2026-12-05", iso_day, TOPIC)

    def test_google_uses_dated_index_labels_and_preserves_article_slash(self):
        index, prefix = SITES["Google Quantum AI"]
        url = "https://research.google" + prefix + "dated-article/"
        documents = {
            index: f'<a href="{url}"><span>December 4, 2026</span><h3>Quantum processor advance</h3></a>'.encode(),
            url: b'<a href="https://x.com/GoogleQuantumAI/status/123">Post</a>',
        }
        records, status = collect_announcements(
            "Google Quantum AI", documents.__getitem__, {"googlequantumai"},
            "2026-12-01", "2026-12-05", iso_day, TOPIC,
        )
        self.assertEqual(status, "checked")
        self.assertEqual(records[0]["url"], url)
        self.assertEqual(records[0]["title"], "Quantum processor advance")
        self.assertEqual(records[0]["day"], "2026-12-04")
        self.assertEqual(len(records[0]["xPosts"]), 1)

    def test_quantinuum_uses_press_release_index_when_blog_cannot_be_parsed(self):
        blog, _ = SITES["Quantinuum"]
        releases, prefix = QUANTINUUM_RELEASES
        url = "https://www.quantinuum.com" + prefix + "quantum-release"
        documents = {
            blog: b"<h1>Blog</h1>",
            releases: f"""
              <div>December 2, 2026</div>
              <h3>Quantum error correction advance</h3>
              <a href="{url}">Read our announcement</a>
              <a href="/news/news">Read our announcement</a>
            """.encode(),
            url: b'<main><a href="https://x.com/QuantinuumQC/status/123">Post</a></main>',
        }
        records, status = collect_announcements(
            "Quantinuum", documents.__getitem__, {"quantinuumqc"}, "2026-12-01", "2026-12-05", iso_day, TOPIC,
        )
        self.assertEqual(status, "checked")
        self.assertEqual(records[0]["url"], url)
        self.assertEqual(records[0]["day"], "2026-12-02")
        self.assertEqual(records[0]["title"], "Quantum error correction advance")
        self.assertEqual(records[0]["xPosts"], ["https://x.com/QuantinuumQC/status/123"])
