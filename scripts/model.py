"""Public-key scenario model and reproducible change attribution."""

from datetime import date, timedelta
import math
import re
from urllib.parse import urlsplit

ANCHOR = date(2026, 3, 9)
YEAR = 365.2425
REPORT = "https://globalriskinstitute.org/publication/quantum-threat-timeline-report-2025b/"
MODEL = "2.0"
DOUBLING_YEARS = (1, 2, 4)
TARGETS = {"RSA-2048", "P-256"}
QUANTILES = (10, 25, 50, 75, 90)
REVIEW_TYPES = {
    "peer_reviewed": "Peer-reviewed research",
    "technical_report": "Institutional technical report",
    "experimental_preprint": "Experimental preprint",
    "modeling_preprint": "Modeling preprint",
}


def logit(p):
    return math.log(p / (1 - p))


SHAPE = (logit(0.605) - logit(0.385)) / math.log(15 / 10)
SCALE = 10 / math.exp(logit(0.385) / SHAPE)


def baseline(years):
    return -math.expm1(-math.log1p((max(0, years) / SCALE) ** SHAPE))


def https_host(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("Expected a public HTTPS link")
    return parts.hostname.lower()


def reviewed_evidence(registry, day, *, include_today=False):
    reviews = []
    ids = set()
    accounts = registry["xAccounts"]
    for url in accounts.values():
        handle = urlsplit(url).path
        if https_host(url) != "x.com" or not re.fullmatch(r"/[A-Za-z0-9_]{1,15}", handle):
            raise ValueError("X account links must be public x.com profiles")
    for record in registry["reviews"]:
        item = dict(record)
        identifier = item["id"]
        if identifier in ids:
            raise ValueError(f"Duplicate evidence ID: {identifier}")
        ids.add(identifier)
        item["typeLabel"] = REVIEW_TYPES[item["kind"]]
        for field in ("title", "source", "measurement", "reason"):
            if not item[field].strip():
                raise ValueError(f"{identifier}: missing {field}")
        item_day = date.fromisoformat(item["day"])
        source_host = https_host(item["url"])
        if source_host in {"x.com", "twitter.com", "bsky.app"}:
            raise ValueError(f"{identifier}: review requires a primary source")
        revision = item.get("comparison")
        target = item.get("target", revision["target"] if revision else "RSA-2048")
        if target not in TARGETS:
            raise ValueError(f"{identifier}: unknown forecast target")
        if revision is not None:
            if item["kind"] not in {"peer_reviewed", "technical_report"} or item_day <= ANCHOR:
                raise ValueError(f"{identifier}: revision needs post-baseline reviewed research")
            if revision["target"] != target or revision["runtimeHours"] != 24:
                raise ValueError(f"{identifier}: comparison must use the named 24-hour benchmark")
            previous_host = https_host(revision["previousUrl"])
            if previous_host in {"x.com", "twitter.com", "bsky.app"}:
                raise ValueError(f"{identifier}: previous estimate must cite primary research")
            old, new = revision["previousQubits"], revision["updatedQubits"]
            if type(old) is not int or type(new) is not int or min(old, new) <= 0:
                raise ValueError(f"{identifier}: expected positive integer qubit counts")
            if not revision["matchedConditions"].strip():
                raise ValueError(f"{identifier}: document the matched experimental assumptions")
            item["doublings"] = math.log2(new / old)
        if item_day < day or (include_today and item_day == day):
            reviews.append(item)
    return sorted(reviews, key=lambda item: (item["day"], item["id"]), reverse=True)


def forecast(inputs, bridge=0):
    # Equal-weight scaling scenarios; the four-doubling cap limits extrapolation.
    doublings = max(-4, min(4, sum(item["doublings"] for item in inputs.values())))
    shifts = [(bridge + doublings) * years for years in DOUBLING_YEARS]
    at_anchor = [baseline(-shift) for shift in shifts]

    def probability(days):
        years = days / YEAR
        # Condition the full mixture on the event being unmet on the fixed survey date.
        return sum(baseline(years - shift) - start for shift, start in zip(shifts, at_anchor)) / (
            len(shifts) - sum(at_anchor)
        )

    def quantile(p):
        lo, hi = 0, round(200 * YEAR)
        while lo < hi:
            mid = (lo + hi) // 2
            if probability(mid) < p:
                lo = mid + 1
            else:
                hi = mid
        return (ANCHOR + timedelta(days=lo)).isoformat()

    quantiles = {str(p): quantile(p / 100) for p in QUANTILES}
    end_year = int(quantiles["90"][:4]) + 2
    plot_days = [ANCHOR] + [date(y, 1, 1) for y in range(ANCHOR.year + 1, end_year)]
    return {
        "quantiles": quantiles,
        "curve": [{"day": day.isoformat(), "p": round(probability((day - ANCHOR).days), 6)}
                  for day in plot_days],
    }


def compare(before, after, bridge=0):
    working = before.copy()
    changes = []
    previous_median = date.fromisoformat(forecast(before, bridge)["quantiles"]["50"])
    start = previous_median
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        if new is None:
            del working[key]
        else:
            working[key] = new
        median = date.fromisoformat(forecast(working, bridge)["quantiles"]["50"])
        if (old or {}).get("doublings") != (new or {}).get("doublings"):
            changes.append({
                **(new or old),
                "change": "Removed" if new is None else "Revised" if old else "Added",
                "days": (median - previous_median).days,
            })
        previous_median = median
    return {"previousMedian": start.isoformat(), "days": (previous_median - start).days,
            "items": changes}
