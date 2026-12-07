"""Derive the documented stage of tracked projects from official sources."""

import re

from readiness_targets import WATCH

CLOUDFLARE = "https://developers.cloudflare.com/ssl/post-quantum-cryptography/pqc-cloudflare-products/"
BIP_SOURCE = "https://github.com/bitcoin/bips/blob/master/bip-0360.mediawiki"
BIP_RAW = WATCH["Bitcoin BIPs"][1]
SOURCES = {"cloudflare-visitor-tls": CLOUDFLARE + "index.md", "bitcoin-bip360": BIP_RAW}


def cloudflare_record(payload):
    text = payload.decode("utf-8")
    match = re.search(r"^## Visitor to Cloudflare\s*\r?\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not match:
        raise ValueError("Visitor-to-Cloudflare section missing")
    rows = {}
    for row in re.finditer(r"^\|\s*(Key agreement|Signatures)\s*\|\s*([^|]+)\|", match[1], re.M):
        field, status = row.groups()
        if field in rows:
            raise ValueError("Duplicate Cloudflare protection status")
        rows[field] = status.strip()
    if rows.keys() != {"Key agreement", "Signatures"}:
        raise ValueError("Cloudflare protection statuses missing")

    def state(value):
        if value.startswith("\u2705"):
            return "live"
        if value.startswith("\U0001f6a7"):
            return "rollout"
        if re.match(r"withdrawn\b", value, re.I):
            return "withdrawn"
        if value.startswith("\U0001f4dd") or re.match(r"(?:not yet|not supported|planned)\b", value, re.I):
            return "planned"
        raise ValueError("Unrecognized Cloudflare protection status")

    states = {field: state(value) for field, value in rows.items()}
    checks = {}
    if "live" in states.values():
        stage = "production"
        if states["Key agreement"] == "live":
            checks["live"] = "Cloudflare documents live key agreement for supported visitor clients."
        if states["Signatures"] == "live":
            checks["live"] = "Cloudflare documents live post-quantum signatures on this connection path."
            checks["authentication"] = "Cloudflare marks signatures as live in the visitor-to-edge table."
    elif any(value in {"rollout", "withdrawn"} for value in states.values()):
        stage = None
    else:
        stage = "planning"
        checks = {"proposal": "The project publishes a visitor-to-edge transition plan.",
                  "scope": "The official table identifies the TLS connection path and protections."}
    summary = "Key agreement: " + states["Key agreement"] + "; signatures: " + states["Signatures"] + "."
    source_url = CLOUDFLARE + "#visitor-to-cloudflare"
    cryptography = []
    if "TLS 1.3" in match[1]:
        cryptography.append({"label": "TLS 1.3", "role": "Tracked protocol", "url": source_url})
    if states["Key agreement"] == "live" and re.search(r"\bX25519MLKEM768\b", rows["Key agreement"]):
        cryptography.append({"label": "X25519 + ML-KEM-768", "role": "Live hybrid key agreement", "url": source_url})
    return {"stage": stage, "verifiedChecks": checks, "summary": summary, "cryptography": cryptography,
            "limit": "This covers only the visitor-to-edge TLS connection. Client support affects end-to-end coverage.",
            "liveKeyAgreement": states["Key agreement"] == "live",
            "source": "Cloudflare visitor-to-edge deployment table", "url": CLOUDFLARE + "#visitor-to-cloudflare"}


def bitcoin_record(payload):
    text = payload.decode("utf-8")
    header = re.search(r"<pre>\s*(.*?)\s*</pre>", text, re.S | re.I)
    if not header or not re.search(r"^\s*BIP:\s*360\s*$", header[1], re.M):
        raise ValueError("BIP 360 metadata missing")
    if not re.search(r"^\s*Title:\s*Pay-to-Merkle-Root(?: \(P2MR\))?\s*$", header[1], re.M):
        raise ValueError("BIP 360 metadata missing")
    statuses = re.findall(r"^\s*Status:\s*([^\r\n]+)", header[1], re.M)
    if len(statuses) != 1:
        raise ValueError("BIP status missing or ambiguous")
    status = statuses[0].strip()
    if status in {"Draft", "Complete", "Proposed"}:
        stage = "planning"
        checks = {"proposal": f"The BIP registry lists BIP 360 as {status}.",
                  "scope": "The proposal specifies the Pay-to-Merkle-Root output type."}
    elif status in {"Deployed", "Active"}:
        stage = "production"
        checks = {"live": f"The BIP registry lists the proposal as {status}."}
    elif status in {"Closed", "Withdrawn", "Rejected", "Replaced"}:
        stage, checks = None, {}
    else:
        raise ValueError(f"Unknown BIP 360 status: {status}")
    return {"stage": stage, "verifiedChecks": checks, "summary": f"BIP 360 status: {status}.",
            "limit": "This tracks Pay-to-Merkle-Root, which addresses long-exposure attacks. Full post-quantum signature adoption is outside this scope.",
            "source": "Bitcoin Improvement Proposal 360", "url": BIP_SOURCE}


PARSERS = {"cloudflare-visitor-tls": cloudflare_record, "bitcoin-bip360": bitcoin_record}


def refresh_project(project, fetch, day, previous):
    checked = day.isoformat()
    try:
        record = PARSERS[project](fetch(SOURCES[project]))
    except (OSError, ValueError) as error:
        print(f"Tracked project {project}: {type(error).__name__}: {error}")
        return {**previous, "checkedOn": checked, "status": "unavailable"}
    return {**record, "checkedOn": checked, "verifiedOn": checked, "status": "verified"}
