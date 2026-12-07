"""Promote explicitly comparable, publisher-hosted estimates into the forecast."""

from collections import Counter
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urlsplit

from announcements import Page, article_metadata, published
from model import ANCHOR, TARGETS, reviewed_evidence

RULES_VERSION = 2
BENCHMARK = re.compile(r"\b(?:RSA[- ]?2048|(?:NIST )?P[- ]?256|secp256r1)\b", re.I)
FIELDS = ("target", "runtime (hours)", "physical qubits", "architecture",
          "physical error rate", "cycle time (ns)", "success probability")
HEADER_ALIASES = {
    "algorithm": "target", "cryptographic target": "target",
    "runtime (h)": "runtime (hours)", "runtime (days)": "runtime (hours)",
    "physical qubit count": "physical qubits", "hardware architecture": "architecture",
    "physical error rate (%)": "physical error rate",
    "cycle time (µs)": "cycle time (ns)", "cycle time (μs)": "cycle time (ns)",
    "success probability (%)": "success probability", "prior estimate": "previous estimate",
}
UNIT_SCALE = {
    "runtime (days)": Decimal(24), "physical error rate (%)": Decimal("0.01"),
    "cycle time (µs)": Decimal(1000), "cycle time (μs)": Decimal(1000),
    "success probability (%)": Decimal("0.01"),
}
NUMBER = re.compile(r"(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})(?:e[+-]?[0-9]{1,3})?", re.I)
PUBLISHERS = {
    "quantum-journal.org": (r"/papers/q-\d{4}-\d{2}-\d{2}-\d+", "Quantum", "peer_reviewed"),
    "globalriskinstitute.org": (r"/publication/[a-z0-9-]+", "Global Risk Institute", "technical_report"),
}


def primary_url(url):
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme != "https" or host not in PUBLISHERS or parts.netloc != host:
        return None
    path = parts.path.rstrip("/")
    if re.fullmatch(PUBLISHERS[host][0], path):
        return f"https://{host}{path}/"
    return None


def resolve_primary(base, href):
    try:
        return primary_url(urljoin(base, href))
    except ValueError:
        return None


def publisher_links(page, base):
    return sorted({url for link in page.links if (url := resolve_primary(base, link))})


def arxiv_publisher(payload):
    # An arXiv citation is discovery metadata. The journal page must supply the estimate.
    doi = Page(payload).meta.get("citation_doi", "")
    match = re.fullmatch(r"10\.22331/(q-\d{4}-\d{2}-\d{2}-\d+)", doi)
    return f"https://quantum-journal.org/papers/{match[1]}/" if match else None


class EstimateTable(HTMLParser):
    """Extract explicitly labeled rows and links from simple HTML tables."""

    def __init__(self, payload):
        super().__init__()
        self.tables = []
        self.table = self.row = self.cell = None
        self.depth = 0
        self.feed(payload.decode("utf-8", errors="replace"))
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.depth += 1
            self.table = [] if self.depth == 1 else None
            self.row = self.cell = None
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in {"td", "th"} and self.row is not None:
            self.cell = ([], [])
        elif tag == "a" and self.cell is not None:
            href = dict(attrs).get("href")
            if href:
                self.cell[1].append(href)

    def handle_data(self, text):
        if self.cell is not None:
            self.cell[0].append(text)

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.cell is not None:
            text, links = self.cell
            self.row.append((" ".join("".join(text).split()), links))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.depth:
            self.depth -= 1
            if self.table is not None:
                self.tables.append(self.table)
            self.table = self.row = self.cell = None


def publication_date(page):
    stamp = page.meta.get("citation_publication_date") or page.meta.get("citation_date")
    if stamp:
        try:
            return date.fromisoformat(stamp.replace("/", "-"))
        except ValueError:
            pass
    stamp = published(page, next(article_metadata(page.structured), {}))
    return stamp.date() if stamp else None


def estimate_rows(payload, url):
    for table in EstimateTable(payload).tables:
        if not table:
            continue
        labels = [text.lower() for text, _ in table[0]]
        headers = [HEADER_ALIASES.get(label, label) for label in labels]
        scales = {header: UNIT_SCALE.get(label, 1) for header, label in zip(headers, labels)}
        if not set(FIELDS) <= set(headers) or len(headers) != len(set(headers)):
            continue
        for row in table[1:]:
            if len(row) != len(headers):
                continue
            cells = dict(zip(headers, row))
            target, runtime, qubits, arch, error, cycle, success = [cells[field][0] for field in FIELDS]
            target = {"rsa 2048": "RSA-2048", "rsa2048": "RSA-2048", "nist p-256": "P-256",
                      "secp256r1": "P-256"}.get(target.lower(), target.upper())
            if target not in TARGETS or not NUMBER.fullmatch(runtime) or Decimal(runtime) * scales["runtime (hours)"] != 24 or not re.fullmatch(r"[1-9][0-9]{0,14}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,4}", qubits):
                continue
            if (not re.fullmatch(r"[a-z0-9][a-z0-9 .+/()-]{4,120}", arch.lower())
                    or arch.lower() in {"unknown", "various", "unspecified", "assumed", "generic", "other"}):
                continue
            if not all(NUMBER.fullmatch(value) for value in (error, cycle, success)):
                continue
            rates = tuple(Decimal(value) * scales[field] for value, field in zip((error, cycle, success), FIELDS[4:]))
            if not (0 < rates[0] < 1 and rates[1] > 0 and 0 < rates[2] <= 1):
                continue
            links = cells.get("previous estimate", ("", []))[1]
            previous = resolve_primary(url, links[0]) if len(links) == 1 else None
            yield target, int(qubits.replace(",", "")), (arch.lower(), *(rate.normalize() for rate in rates)), previous


def approve_discoveries(evidence, previous, reviews, day, fetch):
    # Hold one linked resource-estimate chain per target. Its single input
    # measures total change from its baseline, even after many revisions.
    active = {target: item for target, snapshot in (("RSA-2048", previous), ("P-256", previous.get("p256", {})))
              if (item := snapshot.get("modelInputs", {}).get(f"auto:{target}"))}
    manual = {item["comparison"]["target"] for item in reviews if "comparison" in item}
    for target in manual:
        active.pop(target, None)

    decisions = {}
    if fetch is not None:
        def load(url):
            if url not in cache:
                try:
                    cache[url] = fetch(url)
                except (OSError, ValueError) as error:
                    print(f"Evidence source unavailable {url}: {error}")
                    cache[url] = b""
            return cache[url]

        cache = {}
        candidates = {}
        by_paper = {}
        for item in evidence:
            key = item.get("paper") or item["id"]
            candidates.setdefault(key, set()).update(item.get("primarySources", []))
            if item.get("paper") and BENCHMARK.search(item["title"]):
                by_paper[key] = item["paper"]

        for key, paper in by_paper.items():
            if re.fullmatch(r"\d{4}\.\d{4,5}", paper):
                if url := arxiv_publisher(load("https://arxiv.org/abs/" + paper)):
                    candidates[key].add(url)
                elif not candidates[key]:
                    decisions[key] = {"status": "discovery", "reason": "No supported primary publication found."}

        reports = {}
        reasons = {}
        for url in sorted({url for links in candidates.values() for link in links if (url := primary_url(link))}):
            report = load(url)
            if not report:
                reasons[url] = "Primary publication could not be fetched."
                continue
            page = Page(report)
            stamp = publication_date(page)
            if not stamp or not page.heading:
                reasons[url] = "Publication date or title could not be verified."
            elif not ANCHOR < stamp <= day:
                reasons[url] = "The publication is outside the eligible date window."
            elif not (rows := list(estimate_rows(report, url))):
                reasons[url] = "No complete, supported 24-hour estimate was extracted."
            else:
                reports[url] = (stamp, " ".join(page.heading), rows)

        competing = Counter((target, parent) for _, _, rows in reports.values()
                            for target, _, _, parent in rows if parent)
        for url, (stamp, title, rows) in sorted(reports.items(), key=lambda report: (report[1][0], report[0])):
            for target, qubits, conditions, parent in rows:
                if target in manual:
                    reasons[url] = "An existing registry comparison takes precedence for this target."
                    continue
                if not parent or parent == url:
                    reasons[url] = "No eligible earlier estimate was cited."
                    continue
                if competing[target, parent] != 1:
                    reasons[url] = "Competing revisions cite the same earlier estimate."
                    continue
                if sum(row[0] == target for row in rows) != 1:
                    reasons[url] = "Multiple estimates for the same target make the comparison ambiguous."
                    continue
                current = active.get(target)
                if current and (current["url"] != parent or stamp <= date.fromisoformat(current["day"])):
                    reasons[url] = "The estimate does not supersede the active comparison."
                    continue
                old_report = load(parent)
                old_page = Page(old_report)
                old_stamp = publication_date(old_page)
                matching = {n for t, n, c, _ in estimate_rows(old_report, parent) if t == target and c == conditions}
                if (len(matching) != 1 or old_stamp is None or old_stamp >= stamp
                        or (not current and old_stamp > ANCHOR)):
                    reasons[url] = "The cited estimate is unavailable, too recent, or uses different assumptions."
                    continue
                prior = matching.pop()
                if current and prior != current["comparison"]["updatedQubits"]:
                    reasons[url] = "The cited estimate differs from the stored comparison."
                    continue
                baseline = current["comparison"]["previousQubits"] if current else prior
                baseline_url = current["comparison"]["previousUrl"] if current else parent
                architecture, error, cycle, success = conditions
                matched = (f"{architecture}; physical error rate {error:g}; "
                           f"cycle time {cycle:g} ns; success probability {success:g}.")
                if current and matched != current["comparison"]["matchedConditions"]:
                    reasons[url] = "The hardware assumptions differ from the active forecast scenario."
                    continue
                _, source, kind = PUBLISHERS[urlsplit(url).hostname]
                active[target] = {
                    "id": f"auto:{target}", "day": stamp.isoformat(), "title": title,
                    "source": source, "url": url, "kind": kind, "automatic": True,
                    "measurement": f"{prior:,} → {qubits:,} physical qubits versus the cited estimate.",
                    "reason": "Publisher tables agree on the target, 24-hour runtime and the hardware assumptions below.",
                    "supersedesUrl": parent,
                    "comparison": {"target": target, "runtimeHours": 24, "previousQubits": baseline,
                                   "updatedQubits": qubits, "previousUrl": baseline_url,
                                   "matchedConditions": matched},
                }
        approved = [(item["url"], target) for target, item in active.items()]
        for key, links in candidates.items():
            targets = sorted({target for url, target in approved if url in links})
            if targets:
                decisions[key] = {"status": "approved", "targets": targets,
                                  "reason": "The publisher estimates passed the comparison rules."}
            elif links:
                decisions[key] = {"status": "discovery",
                                  "reason": next((reasons[url] for url in sorted(links) if url in reasons),
                                                 "No active comparable estimate for this publication.")}

    approved_reviews = reviewed_evidence({"xAccounts": {}, "reviews": list(active.values())}, day, include_today=True)
    return approved_reviews, decisions
