"""Collect public evidence and publish a reproducible forecast snapshot."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
import json
import math
from pathlib import Path
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from announcements import Page, SITES, collect_announcements
from auto_evidence import RULES_VERSION, approve_discoveries, primary_url, publisher_links
from readiness_targets import WATCH, collect_target
from project_readiness import BIP_RAW, SOURCES as PROJECT_SOURCES, refresh_project
from model import ANCHOR, MODEL, REPORT, compare, forecast, https_host, reviewed_evidence

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "site/data/forecast.json"
REGISTRY = ROOT / "evidence/registry.json"
DID = "did:plc:melooq3pgxglmzuttf2wr5es"
SOURCES = {
    "arXiv": "https://rss.arxiv.org/rss/quant-ph",
    "Phys.org": "https://phys.org/rss-feed/physics-news/quantum-physics/",
    "Bluesky": "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?"
    + urlencode({"actor": DID, "filter": "posts_no_replies", "limit": 100}),
}
TOPIC = re.compile(r"qubit|error.correct|fault.tolerant|quantum comput|rsa[ -]?2048|secp256k1|quantum processor", re.I)
PAPER = re.compile(r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5})", re.I)


def iso_day(raw):
    try:
        stamp = datetime.fromisoformat(raw)
    except ValueError:
        stamp = parsedate_to_datetime(raw)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc).date().isoformat()


def clean(raw):
    return " ".join(re.sub(r"<[^>]*>", " ", html.unescape(raw)).split())


def parse_rss(payload):
    root = ET.fromstring(payload)
    channel = root.find("channel")
    if channel is None:
        raise ValueError("Expected an RSS channel")
    for item in channel.findall("item"):
        yield (item.findtext("title", ""), item.findtext("description", ""),
               item.findtext("link", ""), item.findtext("pubDate", ""))


def parse_social(payload):
    for item in json.loads(payload)["feed"]:
        post = item["post"]
        if item.get("reason") or post["author"]["did"] != DID or post["record"].get("reply"):
            continue
        key = post["uri"].rsplit("/", 1)[-1]
        record = post["record"]
        yield record["text"].splitlines()[0] if record["text"].splitlines() else "", record["text"], (
            f"https://bsky.app/profile/{DID}/post/{key}"
        ), record["createdAt"]


def collect(source, payload, first, last):
    entries = parse_social(payload) if source == "Bluesky" else parse_rss(payload)
    records = []
    for title, body, link, stamp in entries:
        if not stamp or not title or not link:
            continue
        try:
            day = iso_day(stamp)
        except (ValueError, TypeError, OverflowError):
            continue
        if not first <= day <= last:
            continue
        raw_body = body
        title, body = clean(title), clean(body)
        if not TOPIC.search(f"{title} {body}"):
            continue
        parsed = urlsplit(link)
        if parsed.scheme != "https" or parsed.hostname not in {
            "arxiv.org", "www.arxiv.org", "phys.org", "www.phys.org", "bsky.app"
        }:
            continue
        paper = PAPER.search(f"{link} {body}")
        paper_id = paper[1] if paper else None
        key = f"arxiv:{paper_id}" if source == "arXiv" and paper_id else f"{parsed.hostname}{parsed.path}"
        item = {"id": key, "paper": paper_id, "day": day, "source": source,
                "title": title[:240], "url": link}
        if links := publisher_links(Page(raw_body.encode()), link):
            item["primarySources"] = links
        records.append(item)
    return records


def fetch(url, *, verify_source=False):
    request = Request(url, headers={"User-Agent": "qy2kclock/1.0 (daily public research monitor)"})
    with urlopen(request, timeout=15) as response:
        if verify_source and response.geturl() != url:
            if not primary_url(url) or primary_url(response.geturl()) != primary_url(url):
                raise ValueError("Evidence URL redirected to a different document")
        payload = response.read(5_000_001)
        if len(payload) > 5_000_000:
            raise ValueError("Feed exceeded size limit")
        return payload


def update(day, previous, payloads, registry, baseline=False, announcements=None, evidence_fetch=None):
    if previous.get("model") != MODEL:
        previous = {}
    today = day.isoformat()
    yesterday = (day - timedelta(days=1)).isoformat()
    first = previous.get("trackingSince") or (None if baseline else yesterday)
    window = max(first or yesterday, (day - timedelta(days=7)).isoformat())
    records = {item["id"]: item for item in previous.get("evidence", []) + previous.get("pendingEvidence", [])
               if item["day"] >= ((day - timedelta(days=7)).isoformat()
                                  if item["source"] in SITES else window)}
    statuses = {}
    for source in SOURCES:
        if baseline:
            statuses[source] = "pending"
            continue
        try:
            payload = payloads[source]
            if isinstance(payload, Exception):
                raise payload
            for item in collect(source, payload, window, today):
                saved = records.setdefault(item["id"], item)
                if item.get("primarySources"):
                    records[item["id"]] = {**saved, "primarySources": item["primarySources"]}
            statuses[source] = "checked"
        except (OSError, ValueError, KeyError, TypeError, IndexError, ET.ParseError) as error:
            print(f"{source}: {type(error).__name__}: {error}")
            statuses[source] = "unavailable"
    configured = registry.get("researchWatchlist", {})
    for source in SITES:
        if source not in configured:
            continue
        batch = (announcements or {}).get(source)
        if isinstance(batch, Exception):
            statuses[source] = "unavailable"
            print(f"{source}: {type(batch).__name__}: {batch}")
        elif batch is None:
            statuses[source] = "pending"
        else:
            items, statuses[source] = batch
            for item in items:
                records[item["id"]] = item
    ordered = sorted(records.values(), key=lambda item: (item["day"], item["id"]), reverse=True)
    evidence = [item for item in ordered if item["day"] <= today]
    reviews = reviewed_evidence(registry, day)
    approved, decisions = approve_discoveries(evidence, previous, reviews, day, evidence_fetch)
    reviews.extend(approved)
    reviews.sort(key=lambda item: (item["day"], item["id"]), reverse=True)
    rsa = forecast_record(today, previous, reviews, "RSA-2048")
    p256 = {}
    if pair := registry.get("p256Bridge"):
        https_host(pair["url"])
        bridge = math.log2(pair["p256Qubits"] / pair["rsaQubits"])
        p256 = forecast_record(today, previous.get("p256", {}), reviews, "P-256", bridge)
        p256["bridge"] = pair
    return {
        "model": MODEL,
        "asOf": day.isoformat(),
        "evidenceDay": today,
        "trackingSince": first,
        "report": REPORT,
        "sources": statuses,
        "evidence": evidence,
        "evidenceRulesVersion": RULES_VERSION,
        "evidenceDecisions": decisions,
        "pendingEvidence": [item for item in ordered if item["day"] > today],
        "xAccounts": registry["xAccounts"],
        "researchWatchlist": registry.get("researchWatchlist", {}),
        **rsa,
        **({"p256": p256} if p256 else {}),
    }


def forecast_record(today, previous, reviews, target, bridge=0):
    selected = [item for item in reviews
                if item.get("target", item.get("comparison", {}).get("target", "RSA-2048")) == target]
    inputs = {item["id"]: item for item in selected if "doublings" in item}
    same_day = previous.get("asOf") == today
    comparison_inputs = previous.get("comparisonInputs" if same_day else "modelInputs", {})
    movement = compare(comparison_inputs, inputs, bridge)
    result = forecast(inputs, bridge)
    history = [entry for entry in previous.get("history", []) if entry["day"] != today]
    history.insert(0, {"day": today, "median": result["quantiles"]["50"], "days": movement["days"]})
    return {"asOf": today, "reviews": selected, "comparisonInputs": comparison_inputs,
            "modelInputs": inputs, "movement": movement, "history": history, **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--day", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--fixtures", type=Path, help="Read arxiv.xml, phys.xml and bluesky.json without networking")
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--baseline", action="store_true", help="Create a survey-only snapshot without networking")
    args = parser.parse_args()
    previous = json.loads(args.output.read_text(encoding="utf-8")) if args.output.exists() else {}
    if args.day < ANCHOR or args.day.isoformat() < previous.get("asOf", ""):
        parser.error("Forecast date precedes the anchor or existing snapshot")
    if args.baseline and previous.get("trackingSince"):
        parser.error("A baseline cannot overwrite a tracked snapshot")
    registry = json.loads(args.registry.read_text(encoding="utf-8-sig"))
    payloads = {}
    announcements = {}
    targets = {"targets": {issuer: item for issuer, item in previous.get("readinessTargets", {}).get("targets", {}).items()
                            if issuer in WATCH and item.get("domain") == WATCH[issuer][0]},
               "sources": previous.get("readinessTargets", {}).get("sources", {}).copy()}
    projects = {project: record for project, record in previous.get("projectReadiness", {}).items()
                if project in PROJECT_SOURCES}
    if args.fixtures:
        payloads = {source: (args.fixtures / name).read_bytes() for source, name in
                    zip(SOURCES, ("arxiv.xml", "phys.xml", "bluesky.json"))}
    elif not args.baseline:
        first = (args.day - timedelta(days=7)).isoformat()
        last = args.day.isoformat()
        handles = {urlsplit(url).path.strip("/").lower() for url in registry["xAccounts"].values()}
        with ThreadPoolExecutor() as pool:
            jobs = {source: pool.submit(fetch, url) for source, url in SOURCES.items()}
            organization_jobs = {
                source: pool.submit(collect_announcements, source, fetch, handles, first, last, iso_day, TOPIC)
                for source in SITES if source in registry.get("researchWatchlist", {})
            }
            bip_document = pool.submit(fetch, BIP_RAW)

            def readiness_fetch(url):
                return bip_document.result() if url == BIP_RAW else fetch(url)

            readiness_jobs = {issuer: pool.submit(collect_target, issuer, readiness_fetch, args.day)
                              for issuer in WATCH}
            project_jobs = {project: pool.submit(refresh_project, project, readiness_fetch, args.day,
                                                projects.get(project, {})) for project in PROJECT_SOURCES}
            for results, tasks in ((payloads, jobs), (announcements, organization_jobs)):
                for source, job in tasks.items():
                    try:
                        results[source] = job.result()
                    except (OSError, ValueError) as error:
                        results[source] = error
            for issuer, job in readiness_jobs.items():
                try:
                    target = job.result()
                    if target:
                        targets["targets"][issuer] = target
                    targets["sources"][issuer] = "published target found" if target else "no explicit date found"
                except (OSError, ValueError, ET.ParseError) as error:
                    targets["sources"][issuer] = "unavailable"
                    print(f"Readiness {issuer}: {type(error).__name__}: {error}")
            projects = {project: job.result() for project, job in project_jobs.items()}
    evidence_fetch = None if args.fixtures or args.baseline else lambda url: fetch(url, verify_source=True)
    snapshot = update(args.day, previous, payloads, registry, args.baseline, announcements, evidence_fetch)
    snapshot["readinessTargets"] = targets
    snapshot["projectReadiness"] = projects
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(".tmp")
    temporary.write_bytes((json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    temporary.replace(args.output)
    print(f"{snapshot['asOf']} | {snapshot['sources']} | median {snapshot['quantiles']['50']}")


if __name__ == "__main__":
    main()
