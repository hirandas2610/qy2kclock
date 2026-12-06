"""Read explicit migration dates from first-party project publications."""

from datetime import date, datetime
import re

from announcements import Page

from urllib.parse import urljoin, urlsplit
import xml.etree.ElementTree as ET

WATCH = {
    "Reserve Bank of India": ("Banking & Finance", "https://rbi.org.in/notifications_rss.xml", "rss", "rbi.org.in"),
    "Federal Reserve Board": ("Banking & Finance", "https://www.federalreserve.gov/feeds/press_bcreg.xml", "rss", "federalreserve.gov"),
    "TRAI": ("Telecommunications", "https://www.trai.gov.in/notifications/press-release", "index", "trai.gov.in"),
    "FCC": ("Telecommunications", "https://api2.fcc.gov/api/exp/v1.0.0/edocspublic/rss/bureaus/WTB", "rss", "fcc.gov"),
    "Bitcoin BIPs": ("Crypto", "https://raw.githubusercontent.com/bitcoin/bips/master/bip-0360.mediawiki", "document", "raw.githubusercontent.com"),
}
SCOPES = {
    "Banking & Finance": r"banks?|banking|regulated (?:entities|institutions)|financial institutions",
    "Telecommunications": r"telecommunicat\w*|telecom|carriers?|communications providers|network operators?",
    "Crypto": r"(?:bip\s*360|p2mr|pay-to-merkle-root).{0,95}(?:activation|activate|deployment)",
}
PQC = re.compile(r"post[- ]quantum|quantum[- ]safe|quantum[- ]resistant|\bpqc\b", re.I)
MONTHS = r"January|February|March|April|May|June|July|August|September|October|November|December"
DATE = rf"\d{{4}}-\d{{2}}-\d{{2}}|(?:{MONTHS}) \d{{1,2}},? \d{{4}}|\d{{1,2}} (?:{MONTHS}) \d{{4}}|(?:the )?end of \d{{4}}"
DEADLINE = re.compile(rf"\b(?:by|on|for)\s+({DATE})\b", re.I)
ACTION = re.compile(r"\b(?:complet(?:e|ion)|finish|full deployment|fully deploy|fully roll out|activate|activation)\b", re.I)
REQUIREMENT = re.compile(r"\b(?:must|shall|required to|mandated to)\b", re.I)
UNCONFIRMED = re.compile(r"\b(?:could|might|tentative|propos(?:e|ed|al)|hypothetical|testnet|prototype|pilot|draft|example|not)\b", re.I)


def parse_deadline(raw):
    if match := re.fullmatch(r"(?:the )?end of (\d{4})", raw, re.I):
        return date(int(match[1]), 12, 31)
    for fmt in ("%Y-%m-%d", "%B %d %Y", "%d %B %Y"):
        try:
            return datetime.strptime(raw.replace(",", ""), fmt).date()
        except ValueError:
            continue
    return None


def published_target(domain, payload, checked_day, url, issuer):
    scope = SCOPES[domain]
    if domain == "Crypto":
        text = payload.decode("utf-8")
        if not re.search(r"^\s*Status:\s*(Deployed|Active)\s*$", text, re.I | re.M):
            return None
        paragraphs = text.splitlines()
    else:
        fragments = re.findall(rb"<(?:p|li)\b[^>]*>(.*?)</(?:p|li)>", payload, re.I | re.S)
        paragraphs = [" ".join(Page(fragment).visible) for fragment in fragments]
        if not paragraphs:
            paragraphs = Page(payload).visible

    candidates = {}
    for paragraph in paragraphs:
        # Sentence boundaries exclude decimal points in report IDs such as PQ.06.
        for claim in re.split(r"(?<=[.!?])\s+", paragraph):
            match = DEADLINE.search(claim)
            if not match or UNCONFIRMED.search(claim) or (domain != "Crypto" and not PQC.search(claim)):
                continue
            if domain != "Crypto" and not REQUIREMENT.search(claim):
                continue
            before_date = claim[:match.start()]
            if not re.search(scope, before_date, re.I) or not ACTION.search(before_date):
                continue
            published = parse_deadline(match[1])
            if published:
                candidates[published] = claim
    if len(candidates) != 1:
        return None
    deadline, claim = next(iter(candidates.items()))
    return {"date": deadline.isoformat(), "label": issuer, "domain": domain, "deadlineLabel": deadline.isoformat(),
            "url": url, "claim": claim, "checkedOn": checked_day.isoformat()}


def collect_target(issuer, fetch, checked_day):
    domain, index, kind, host = WATCH[issuer]
    payload = fetch(index)
    if kind == "document":
        return published_target(domain, payload, checked_day, index, issuer)

    if kind == "rss":
        channel = ET.fromstring(payload).find("channel")
        if channel is None:
            raise ValueError("Expected an RSS channel")
        links = [(item.findtext("link") or "", (item.findtext("title") or "") + " " +
                  (item.findtext("description") or "")) for item in channel.findall("item")]
    else:
        page = Page(payload)
        links = list(page.link_labels.items())

    found = {}
    relevant = []
    for href, text in links:
        url = urljoin(index, href)
        parts = urlsplit(url)
        hostname = parts.hostname or ""
        if (parts.scheme == "https" and (hostname == host or hostname.endswith("." + host))
                and PQC.search(text) and url not in relevant):
            relevant.append(url)
    for url in relevant[:8]:
        payload = fetch(url)
        if payload.startswith(b"%PDF"):
            continue
        candidate = published_target(domain, payload, checked_day, url, issuer)
        if candidate:
            found[candidate["date"]] = candidate
    return next(iter(found.values())) if len(found) == 1 else None
