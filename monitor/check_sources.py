
"""Monitor redeem-code sources and detect candidate codes for review."""

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
from urllib.request import Request, urlopen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "monitor", "sources.json")
STATE = os.path.join(ROOT, "monitor", "source_state.json")
OUT = os.path.join(ROOT, "monitor", "check_log.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 ZYTKAVERSE-CodeMonitor/2.0"
}

# Candidate format: uppercase letters and numbers, 6–20 characters.
CODE_PATTERN = re.compile(r"\b[A-Z0-9]{6,20}\b")

KEYWORDS = (
    "redeem code",
    "redemption code",
    "gift code",
    "coupon code",
    "code:",
    "codes",
    "兑换码",
    "礼包码",
)


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in ("script", "style", "noscript", "svg"):
            self.skip_depth += 1

    def handle_endtag(self, tag):
        if tag.lower() in ("script", "style", "noscript", "svg"):
            self.skip_depth = max(0, self.skip_depth - 1)

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(data)


def now():
    return datetime.now(timezone.utc).isoformat()


def fetch(url):
    request = Request(url, headers=HEADERS)
    with urlopen(request, timeout=25) as response:
        raw = response.read(3_000_000)
        charset = response.headers.get_content_charset() or "utf-8"

    return raw.decode(charset, errors="replace")


def extract_text(html):
    parser = TextExtractor()
    parser.feed(html)
    return " ".join(unescape(" ".join(parser.parts)).split())


def extract_candidates(text):
    """Find code-like strings near redeem-code related keywords."""
    candidates = set()
    lower_text = text.lower()

    for keyword in KEYWORDS:
        start = 0

        while True:
            position = lower_text.find(keyword, start)
            if position == -1:
                break

            # Inspect text around the keyword.
            section = text[position:position + 350]

            for match in CODE_PATTERN.findall(section.upper()):
                # Avoid obvious years and very short numeric-only strings.
                if match.isdigit():
                    continue

                if not any(char.isalpha() for char in match):
                    continue

                candidates.add(match)

            start = position + len(keyword)

    return sorted(candidates)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def main():
    config = load_json(CONFIG, {"sources": []})
    state = load_json(STATE, {})
    results = []

    for source in config["sources"]:
        checked_at = now()

        row = {
            **source,
            "checked_at": checked_at,
            "result": "error",
            "candidate_codes": [],
        }

        try:
            html = fetch(source["url"])
            text = extract_text(html)

            digest = hashlib.sha256(
                text.encode("utf-8")
            ).hexdigest()

            old = state.get(source["url"], {})
            changed = old.get("content_hash") != digest

            candidates = extract_candidates(text)

            row.update({
                "result": "ok",
                "content_hash": digest,
                "changed": changed,
                "candidate_codes": candidates,
                "candidate_status": "unverified",
                "note": (
                    "Candidates require manual verification. "
                    "Nothing is automatically published."
                ),
            })

            state[source["url"]] = {
                "content_hash": digest,
                "last_checked": checked_at,
            }

        except Exception as error:
            row["note"] = (
                f"{type(error).__name__}: {error}"
            )

        results.append(row)

        print(
            f"{source['game']} | {source['name']} | "
            f"{row['result']} | "
            f"candidates={len(row['candidate_codes'])}"
        )

    save_json(STATE, state)

    save_json(OUT, {
        "checked_at": now(),
        "sources": results,
    })


if __name__ == "__main__":
    main()
