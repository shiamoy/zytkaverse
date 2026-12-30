"""Fetch official game news listings and maintain JSON feeds for the update pages."""
import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
HEADERS = {"User-Agent": "Mozilla/5.0 ZYTKAVERSE-NewsMonitor/1.0"}
SOURCES = {
    "oh": "https://www.oncehuman.game/news/update/",
    "wwm": "https://www.wherewindsmeetgame.com/news/",
}
MAX_ITEMS = 40  # Keep the public feed focused on recent official posts

class ListingParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.current = None
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag.lower() == "a" and attrs.get("href"):
            self.current = {"href": attrs["href"], "text": ""}
    def handle_data(self, data):
        if self.current is not None:
            self.current["text"] += data
    def handle_endtag(self, tag):
        if tag.lower() == "a" and self.current is not None:
            self.links.append(self.current)
            self.current = None

class MetaParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}
        self.title = False
        self.title_text = ""
    def handle_starttag(self, tag, attrs):
        if tag.lower() == "meta":
            a = dict(attrs)
            key = (a.get("property") or a.get("name") or "").lower()
            if key and a.get("content"):
                self.meta[key] = a["content"].strip()
        if tag.lower() == "title":
            self.title = True
    def handle_data(self, data):
        if self.title:
            self.title_text += data
    def handle_endtag(self, tag):
        if tag.lower() == "title":
            self.title = False

def fetch(url):
    req = Request(url, headers=HEADERS)
    with urlopen(req, timeout=30) as response:
        raw = response.read(3_000_000)
        charset = response.headers.get_content_charset() or "utf-8"
    return raw.decode(charset, errors="replace")

def date_from(html, meta, url=""):
    # The official article URL embeds the publication date as YYYYMMDD.
    m = re.search(r"/(20\d{2})(\d{2})(\d{2})/", urlparse(url).path)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date().isoformat()
        except ValueError:
            pass
    value = meta.get("article:published_time") or meta.get("datePublished") or meta.get("date") or meta.get("pubdate") or ""
    # Some official WWM pages expose publication dates in visible page text, not metadata.
    for pattern in (r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})", r"(20\d{2})\.(\d{1,2})\.(\d{1,2})"):
        m = re.search(pattern, value) or re.search(pattern, html)
        if m:
            try:
                return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date().isoformat()
            except ValueError:
                pass
    return ""

def tag_for(title):
    t = title.lower()
    for words, label in [
        (("patch", "fix", "optimization"), "PATCH NOTES"),
        (("dev letter", "developer letter", "dev blog"), "DEVELOPER"),
        (("event", "campaign", "celebration"), "EVENT"),
        (("appearance", "outfit", "cosmetic"), "APPEARANCES"),
        (("maintenance", "notice"), "NOTICE"),
        (("update", "version"), "VERSION UPDATE"),
    ]:
        if any(w in t for w in words):
            return label
    return "OFFICIAL NEWS"

def parse_game(game, listing_url):
    html = fetch(listing_url)
    parser = ListingParser()
    parser.feed(html)
    host = urlparse(listing_url).netloc
    seen, items = set(), []
    for link in parser.links:
        title = re.sub(r"\s+", " ", unescape(link["text"])).strip()
        url = urljoin(listing_url, link["href"])
        p = urlparse(url)
        if p.netloc != host or "/news/" not in p.path:
            continue
        if not title or len(title) < 8 or url in seen:
            continue
        if p.path.rstrip("/").endswith(("/news", "/news/update", "/news/official")):
            continue
        if any(x in p.path.lower() for x in ("/category/", "/tag/")):
            continue
        seen.add(url)
        try:
            detail = fetch(url)
            meta_parser = MetaParser()
            meta_parser.feed(detail)
            # Listing anchor text often contains the entire teaser/body, not the headline.
            # Prefer article-level metadata/title and only fall back to listing text.
            article_title = (meta_parser.meta.get("og:title") or
                             meta_parser.meta.get("twitter:title") or
                             meta_parser.title_text.strip())
            title = re.sub(r"\s+", " ", unescape(article_title or title)).strip()
            title = re.sub(r"^\[latest\]\s*", "", title, flags=re.I)
            title = re.split(r"\s+(?:Dear Metas[, :]|Dear Jianghu Friends[, :])", title, maxsplit=1, flags=re.I)[0].strip(" -|")
            desc = (meta_parser.meta.get("og:description") or
                    meta_parser.meta.get("description") or
                    meta_parser.meta.get("twitter:description") or "").strip()
            desc = re.sub(r"\s+", " ", unescape(desc))
            # Ignore generic site-wide descriptions; do not repeat them on every card.
            if desc and any(s in desc.lower() for s in ("strange worlds survival game", "browse official", "news & updates")):
                desc = ""
            published = date_from(detail, meta_parser.meta, url)
            today = datetime.now(timezone.utc).date()
            if not published or published > today.isoformat():
                continue
            if datetime.fromisoformat(published).date() < today - timedelta(days=30):
                continue
            items.append({
                "date": datetime.fromisoformat(published).strftime("%d %b %Y").upper(),
                "published_at": published,
                "tag": tag_for(title),
                "title": title[:180],
                "text": desc[:420] or "Read the official announcement for the full details.",
                "url": url,
                "source": "Official",
            })
        except Exception as exc:
            print(f"{game} article skipped: {url}: {type(exc).__name__}: {exc}")
        if len(items) >= MAX_ITEMS:
            break
    # Some official listing pages expose mirrored links for the same announcement.
    # Keep only one card per normalized title, preferring the newest dated item.
    unique = {}
    for item in items:
        key = re.sub(r"[^a-z0-9]+", " ", item["title"].lower()).strip()
        if not key:
            continue
        if key not in unique or item["published_at"] > unique[key]["published_at"]:
            unique[key] = item
    items = sorted(unique.values(), key=lambda x: x["published_at"], reverse=True)
    return items

def main():
    os.makedirs(DATA, exist_ok=True)
    failures = []
    for game, url in SOURCES.items():
        path = os.path.join(DATA, f"{game}-news.json")
        try:
            fresh = parse_game(game, url)
            # Merge discoveries with the existing archive, then prune expired posts.
            # A zero-result parser must not erase valid posts that are still within 30 days.
            existing = []
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        existing = json.load(f)
                    if not isinstance(existing, list):
                        existing = []
                except Exception:
                    existing = []
            merged = {}
            for item in existing + fresh:
                key = item.get("url") or re.sub(r"[^a-z0-9]+", " ", item.get("title", "").lower()).strip()
                if key:
                    if key not in merged or item.get("published_at", "") > merged[key].get("published_at", ""):
                        merged[key] = item
            cutoff = datetime.now(timezone.utc).date() - timedelta(days=30)
            result = [
                item for item in merged.values()
                if item.get("published_at") and
                cutoff <= datetime.fromisoformat(item["published_at"]).date() <= datetime.now(timezone.utc).date()
            ]
            result.sort(key=lambda item: item["published_at"], reverse=True)
            result = result[:MAX_ITEMS]
            # Keep the previous file intact only if parsing failed (handled below).
            # A successful empty parse still prunes records older than 30 days.
            with open(path, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            print(f"{game}: {len(fresh)} fetched; {len(result)} stored in rolling 30-day feed")
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            failures.append(f"{game}: {message}")
            print(f"{game}: feed check failed: {message}")
            if not os.path.exists(path):
                with open(path, "w", encoding="utf-8") as f:
                    json.dump([], f)
    if failures:
        print("News processing failed: " + "; ".join(failures))
        sys.exit(1)
    print("Official news feeds processed successfully for both games.")

if __name__ == "__main__":
    main()
