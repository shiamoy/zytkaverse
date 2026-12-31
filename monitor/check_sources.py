
"""Monitor redeem-code sources and detect candidate codes for review."""

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
from urllib.request import Request, urlopen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "monitor", "sources.json")
STATE = os.path.join(ROOT, "monitor", "source_state.json")
OUT = os.path.join(ROOT, "monitor", "check_log.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 ZYTKAVERSE-CodeMonitor/5.0"
}

CODE_PATTERN = re.compile(
    r"(?=[A-Z0-9-]{6,20}\Z)(?=.*[A-Z])[A-Z0-9-]+",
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

# Matches the WWM tracker's JavaScript date/code data.
WWM_DATA_PATTERN = re.compile(
    r"""date\s*:\s*["'](\d{1,2}/\d{1,2})["']\s*,\s*
        codes\s*:\s*\[([^\]]*)\]""",
    re.IGNORECASE | re.VERBOSE | re.DOTALL,
)

QUOTED_VALUE_PATTERN = re.compile(r"""["']([^"']+)["']""")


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


def fetch_discord_channel(channel_id):
    """Read recent messages from a configured Discord channel using a bot token."""
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("DISCORD_BOT_TOKEN secret is not configured")

    url = f"https://discord.com/api/v10/channels/{channel_id}/messages?limit=100"
    request = Request(url, headers={
        "Authorization": f"Bot {token}",
        "User-Agent": "ZYTKAVERSE-CodeMonitor/1.0",
    })
    with urlopen(request, timeout=25) as response:
        messages = json.loads(response.read(2_000_000).decode("utf-8"))

    if not isinstance(messages, list):
        raise RuntimeError("Discord API returned an unexpected response")

    parts = []
    for message in messages:
        parts.append(str(message.get("content", "")))
        for embed in message.get("embeds", []):
            parts.extend([str(embed.get("title", "")), str(embed.get("description", ""))])
            for field in embed.get("fields", []):
                parts.extend([str(field.get("name", "")), str(field.get("value", ""))])
    return "\\n".join(parts)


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


def extract_kupon_oncehuman(html):
    """Extract only codes in Kupon's Global Active codes section.

    The page labels each redeemable code with a following Copy control.
    Unconfirmed and Korea-only sections are intentionally excluded.
    """
    text = extract_text(html)
    active = re.search(
        r"Active codes(.*?)Unconfirmed codes",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if not active:
        return [], "Kupon Global Active codes section not detected"

    candidates = set()
    for match in re.finditer(
        r"\b([A-Z0-9]{6,20})\s+Copy\b",
        active.group(1),
        re.IGNORECASE,
    ):
        code = match.group(1).upper()
        if CODE_PATTERN.fullmatch(code):
            candidates.add(code)

    return sorted(candidates), "Kupon Global Active codes section (official-page checked label)"


def extract_wwm_tracker(html):
    """Extract codes from the newest date entry in WWM JavaScript data."""

    entries = []

    for match in WWM_DATA_PATTERN.finditer(html):
        date_text = match.group(1)
        raw_codes = match.group(2)

        month, day = map(int, date_text.split("/"))

        if not (1 <= month <= 12 and 1 <= day <= 31):
            continue

        codes = set()

        for value_match in QUOTED_VALUE_PATTERN.finditer(raw_codes):
            value = unescape(value_match.group(1))
            code = re.split(r"[｜|]", value, maxsplit=1)[0].strip().upper()

            if CODE_PATTERN.fullmatch(code):
                codes.add(code)

        if codes:
            entries.append({
                "date": date_text,
                "month": month,
                "day": day,
                "codes": codes,
            })

    if not entries:
        return [], "No WWM JavaScript date/code entries detected"

    latest = max(
        entries,
        key=lambda entry: (entry["month"], entry["day"])
    )

    return sorted(latest["codes"]), (
        f"Latest detected tracker entry: {latest['date']}"
    )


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

        if source.get("type") == "discord" and not os.environ.get("DISCORD_BOT_TOKEN", "").strip():
            row.update({
                "result": "skipped",
                "note": "DISCORD_BOT_TOKEN secret is not configured; Discord source was not read.",
            })
            results.append(row)
            print(f"{source['game']} | {source['name']} | skipped | Discord bot token not configured")
            continue

        try:
            if source.get("type") == "discord":
                html = fetch_discord_channel(source["channel_id"])
            else:
                html = fetch(source["url"])

            # Hash the complete source payload, including Discord messages.
            digest = hashlib.sha256(
                html.encode("utf-8")
            ).hexdigest()

            old = state.get(source["url"], {})
            changed = old.get("content_hash") != digest

            if is_wwm_tracker(source):
                candidates, detail = extract_wwm_tracker(html)
            elif "kupon.kr/en/games/once-human" in source.get("url", "").lower():
                candidates, detail = extract_kupon_oncehuman(html)
            else:
                text = extract_text(html)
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

    # Auto-publish only sources explicitly enabled in sources.json.
    # Existing entries are preserved; newly detected codes are added once.
    codes_path = os.path.join(ROOT, "codes.json")
    published = load_json(codes_path, {"oh": [], "wwm": []})
    today = datetime.now(timezone.utc).date().isoformat()
    added = {"oh": [], "wwm": []}

    for row in results:
        game = row.get("game")
        if game not in ("oh", "wwm") or not row.get("auto_publish"):
            continue
        if row.get("result") != "ok":
            continue
        known = {
            str(item.get("code", "")).upper()
            for item in published.get(game, [])
        }
        for candidate in row.get("candidate_codes", []):
            code = str(candidate).strip().upper()
            if not code or code in known:
                continue
            published.setdefault(game, []).append({
                "code": code,
                "status": "active",
                "expires": "Not specified",
                "checked": today,
                "added_at": datetime.now(timezone.utc).isoformat(),
                "source": row.get("name", "Automated source monitor"),
            })
            known.add(code)
            added[game].append(code)

    if any(added.values()):
        save_json(codes_path, published)

    for row in results:
        row["auto_published_codes"] = (
            added.get(row.get("game"), [])
            if row.get("auto_publish") and row.get("result") == "ok"
            else []
        )

    save_json(STATE, state)

    save_json(OUT, {
        "checked_at": now(),
        "sources": results,
    })

    failures = [row for row in results if row.get("result") == "error"]
    print(f"Source check summary: {len(results) - len(failures)}/{len(results)} sources read successfully.")
    if failures:
        print("Failed sources: " + "; ".join(
            f"{row.get('name', row.get('url', 'unknown'))}: {row.get('note', 'unknown error')}"
            for row in failures
        ))
        sys.exit(1)


if __name__ == "__main__":
    main()
