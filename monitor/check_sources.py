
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
    "User-Agent": "Mozilla/5.0 ZYTKAVERSE-CodeMonitor/4.0"
}

CODE_PATTERN = re.compile(
    r"(?=[A-Z0-9-]{6,20}\b)(?=.*[A-Z])(?=.*\d)[A-Z0-9-]+",
    re.IGNORECASE,
)

LABEL_PATTERN = re.compile(
    r"\b(?:redeem(?:ption)?\s+code|gift\s+code|coupon\s+code|code)"
    r"\s*(?:is\s*|[:：=]\s*)"
    r"['\"`]?([A-Z0-9][A-Z0-9-]{5,19})\b",
    re.IGNORECASE,
)

CHINESE_PATTERN = re.compile(
    r"(?:兑换码|礼包码)\s*[:：=]\s*"
    r"['\"`]?([A-Z0-9][A-Z0-9-]{5,19})\b",
    re.IGNORECASE,
)

MONTHS = (
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|"
    r"May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|"
    r"Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
)

DATE_PATTERN = re.compile(
    rf"\b(?:{MONTHS})\s+\d{{1,2}}(?:,\s*\d{{4}})?\b",
    re.IGNORECASE,
)

COPY_CODE_PATTERN = re.compile(
    r"\b([A-Z0-9][A-Z0-9-]{5,19})\s*Copy\b",
    re.IGNORECASE,
)


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()

        if tag in ("script", "style", "noscript", "svg"):
            self.skip_depth += 1
        elif not self.skip_depth and tag in (
            "br", "p", "div", "section", "article",
            "h1", "h2", "h3", "h4", "li"
        ):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag.lower() in ("script", "style", "noscript", "svg"):
            self.skip_depth = max(0, self.skip_depth - 1)
        elif not self.skip_depth and tag.lower() in (
            "p", "div", "section", "article",
            "h1", "h2", "h3", "h4", "li"
        ):
            self.parts.append("\n")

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
    return unescape(" ".join(parser.parts))


def extract_candidates(text):
    candidates = set()

    for pattern in (LABEL_PATTERN, CHINESE_PATTERN):
        for match in pattern.finditer(text):
            code = match.group(1).upper().strip("-")

            if CODE_PATTERN.fullmatch(code):
                candidates.add(code)

    return sorted(candidates)


def extract_wwm_tracker(text):
    """Read codes from the newest dated section of the WWM tracker."""

    dates = list(DATE_PATTERN.finditer(text))

    if not dates:
        return [], "No date sections detected"

    # Each date starts a section. Select the latest date.
    sections = []

    for index, match in enumerate(dates):
        start = match.end()
        end = (
            dates[index + 1].start()
            if index + 1 < len(dates)
            else len(text)
        )

        date_text = match.group(0)
        sections.append((date_text, text[start:end]))

    latest_date, latest_section = sections[0]

    for date_text, section in sections[1:]:
        try:
            current = datetime.strptime(
                date_text.replace(",", ""), "%b %d %Y"
            )
            previous = datetime.strptime(
                latest_date.replace(",", ""), "%b %d %Y"
            )
        except ValueError:
            try:
                current = datetime.strptime(
                    date_text.replace(",", ""), "%B %d %Y"
                )
                previous = datetime.strptime(
                    latest_date.replace(",", ""), "%B %d %Y"
                )
            except ValueError:
                current = None
                previous = None

        if current and previous and current > previous:
            latest_date, latest_section = date_text, section

    candidates = set()

    for match in COPY_CODE_PATTERN.finditer(latest_section):
        code = match.group(1).upper().strip("-")

        if CODE_PATTERN.fullmatch(code):
            candidates.add(code)

    return sorted(candidates), f"Latest detected section: {latest_date}"


def is_wwm_tracker(source):
    url = source.get("url", "").lower()
    name = source.get("name", "").lower()

    return (
        "raellen.github.io/wherewindsmeet-coupon" in url
        or "wwm code tracker" in name
    )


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

            if is_wwm_tracker(source):
                candidates, detail = extract_wwm_tracker(text)
            else:
                candidates = extract_candidates(text)
                detail = "Explicit code-label detection"

            row.update({
                "result": "ok",
                "content_hash": digest,
                "changed": changed,
                "candidate_codes": candidates,
                "candidate_status": "unverified",
                "note": (
                    f"{detail}. Candidates are not verified. "
                    "Manual verification is required. "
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
