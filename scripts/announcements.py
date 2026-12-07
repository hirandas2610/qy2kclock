"""Find dated announcements and linked public X posts on official sites."""

from datetime import datetime
from html.parser import HTMLParser
import json
import re
from urllib.parse import urljoin, urlsplit

SITES = {
    "Quantinuum": ("https://www.quantinuum.com/news/blog", "/blog/"),
    "Google Quantum AI": ("https://research.google/blog/label/quantum/", "/blog/"),
    "IBM Quantum": ("https://www.ibm.com/quantum/blog", "/quantum/blog/"),
}
QUANTINUUM_RELEASES = ("https://www.quantinuum.com/news/news", "/press-releases/")
X_HOSTS = {"x.com", "www.x.com", "twitter.com", "www.twitter.com"}
X_POST = re.compile(r"/([A-Za-z0-9_]{1,15})/status/(\d+)/?")
PUBLISHED_DATE = re.compile(
    r"(?:\d{1,2} [A-Z][a-z]{2,8} \d{4}|[A-Z][a-z]{2,8} \d{1,2}, \d{4})"
)


class Page(HTMLParser):
    def __init__(self, data):
        super().__init__()
        self.links = []
        self.link_labels = {}
        self.link_context = {}
        self.anchor = None
        self.anchor_text = []
        self.meta = {}
        self.times = []
        self.structured = []
        self.heading = []
        self.visible = []
        self.in_heading = False
        self.hidden_tag = None
        self.read_json = False
        self.feed(data.decode("utf-8", errors="replace"))
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and attrs.get("href"):
            self.anchor = attrs["href"]
            self.anchor_text = []
            self.links.append(self.anchor)
            self.link_context.setdefault(self.anchor, self.visible[-5:])
        elif tag == "meta" and attrs.get("content"):
            key = attrs.get("property") or attrs.get("name") or attrs.get("itemprop")
            if key:
                self.meta.setdefault(key.lower(), attrs["content"])
        elif tag == "time" and attrs.get("datetime"):
            self.times.append(attrs["datetime"])
        elif tag == "h1":
            self.in_heading = True
        elif tag in {"script", "style"}:
            self.hidden_tag = tag
            self.read_json = attrs.get("type") == "application/ld+json"

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None:
            label = " ".join(self.anchor_text)
            if label and len(label) > len(self.link_labels.get(self.anchor, "")):
                self.link_labels[self.anchor] = label
            self.anchor = None
        elif tag == "h1":
            self.in_heading = False
        elif tag == self.hidden_tag:
            self.hidden_tag = None
            self.read_json = False

    def handle_data(self, text):
        text = " ".join(text.split())
        if self.read_json:
            try:
                self.structured.append(json.loads(text))
            except ValueError:
                pass
        if self.hidden_tag or not text:
            return
        if self.anchor is not None:
            self.anchor_text.append(text)
        if self.in_heading:
            self.heading.append(text)
        self.visible.append(text)


def article_metadata(nodes):
    for node in nodes:
        if isinstance(node, list):
            yield from article_metadata(node)
        elif isinstance(node, dict):
            if node.get("datePublished"):
                yield node
            yield from article_metadata([node.get("@graph")])


def published(page, structured, listing_date=None):
    candidates = [
        page.meta.get("article:published_time"), page.meta.get("datepublished"),
        page.meta.get("parsely-pub-date"), page.meta.get("pubdate"),
        structured.get("datePublished"), listing_date, *page.times,
    ]
    # Some publisher templates present the date as plain text near the heading.
    if page.heading:
        start = page.visible.index(page.heading[0])
        candidates.extend(text for text in page.visible[max(0, start - 6):start + 35]
                          if PUBLISHED_DATE.fullmatch(text))
    for raw in candidates:
        if not isinstance(raw, str):
            continue
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
                try:
                    return datetime.strptime(raw, fmt)
                except ValueError:
                    continue
    return None


def article_links(index, prefix, page):
    found = {}
    for href in page.links:
        parts = urlsplit(urljoin(index, href))
        path = parts.path.rstrip("/")
        if (parts.scheme == "https" and parts.netloc == urlsplit(index).netloc
                and path.startswith(prefix) and path[len(prefix):] and "/" not in path[len(prefix):]):
            label = page.link_labels.get(href, "")
            match = PUBLISHED_DATE.search(label)
            date_label = match.group() if match else None
            title = label[match.end():].strip() if match and match.start() == 0 else ""
            # Newsroom cards place a standalone date and headline before their generic link.
            if not date_label and index == QUANTINUUM_RELEASES[0]:
                context = page.link_context[href]
                if len(context) >= 2 and PUBLISHED_DATE.fullmatch(context[-2]):
                    date_label, title = context[-2:]
            key = f"https://{parts.netloc}{path}"
            if key not in found or (date_label and not found[key][1]):
                found[key] = (f"https://{parts.netloc}{parts.path}", date_label, title)
    return sorted(found.values(), key=lambda item: not item[1])[:12]


def x_posts(links, allowed_handles):
    found = {}
    for link in links:
        parts = urlsplit(link)
        match = X_POST.fullmatch(parts.path)
        if parts.scheme == "https" and parts.netloc.lower() in X_HOSTS and match:
            handle, post_id = match.groups()
            if handle.lower() in allowed_handles:
                found[post_id] = f"https://x.com/{handle}/status/{post_id}"
    return list(found.values())


def collect_announcements(source, fetch, allowed_handles, first, last, to_day, relevant):
    args = (source, fetch, allowed_handles, first, last, to_day, relevant)
    try:
        return collect_index(*args, *SITES[source])
    except (OSError, ValueError) as error:
        if source != "Quantinuum":
            raise
        try:
            return collect_index(*args, *QUANTINUUM_RELEASES)
        except (OSError, ValueError) as fallback:
            raise ValueError(f"Blog: {error}; press releases: {fallback}") from fallback


def collect_index(source, fetch, allowed_handles, first, last, to_day, relevant, index, prefix):
    from auto_evidence import publisher_links
    links = article_links(index, prefix, Page(fetch(index)))
    if not links:
        raise ValueError("No article links found on announcement index")
    records = []
    checked = 0
    failed = 0
    example_failure = ""
    for url, listing_date, listing_title in links:
        try:
            page = Page(fetch(url))
        except (OSError, ValueError) as error:
            if not example_failure:
                example_failure = f"{url}: {error}"
            if not (listing_date and listing_title):
                failed += 1
                continue
            page = Page(b"")
            failed += 1
        metadata = next(article_metadata(page.structured), {})
        stamp = published(page, metadata, listing_date)
        title = " ".join(str(metadata.get("headline") or " ".join(page.heading)
                             or page.meta.get("og:title") or listing_title).split())
        if not stamp or not title:
            if not example_failure:
                example_failure = f"{url}: missing title or publication date"
            failed += 1
            continue
        checked += 1
        day = to_day(stamp.isoformat())
        description = page.meta.get("description") or page.meta.get("og:description", "")
        if first <= day <= last and relevant.search(f"{title} {description}"):
            entry = {"id": url.rstrip("/"), "paper": None, "day": day, "source": source,
                     "title": title[:240], "url": url}
            if links := publisher_links(page, url):
                entry["primarySources"] = links
            posts = x_posts(page.links, allowed_handles)
            if posts:
                entry["xPosts"] = posts
            records.append(entry)
    if not checked:
        raise ValueError(f"No title and publication date found on announcement articles ({example_failure})")
    return records, "partial" if failed else "checked"
