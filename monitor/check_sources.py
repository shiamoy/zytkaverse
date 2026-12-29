"""Fetch configured redeem-code sources and record content changes for review.

This deliberately does not auto-publish codes: source pages may include expired,
regional, unconfirmed, or incidental code-like strings. A reviewed codes.json
entry is required before a code appears on the public site.
"""
import hashlib, json, os, re, time
from datetime import datetime, timezone
from html import unescape
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, 'monitor', 'sources.json')
STATE = os.path.join(ROOT, 'monitor', 'source_state.json')
OUT = os.path.join(ROOT, 'monitor', 'check_log.json')
HEADERS = {'User-Agent': 'ZYTKAVERSE-CodeMonitor/1.0 (source-change monitoring)'}

def fetch(url):
    req = Request(url, headers=HEADERS)
    with urlopen(req, timeout=25) as response:
        raw = response.read(3_000_000)
        charset = response.headers.get_content_charset() or 'utf-8'
    return raw.decode(charset, errors='replace')

def main():
    config = json.load(open(CONFIG, encoding='utf-8'))
    try: state = json.load(open(STATE, encoding='utf-8'))
    except (FileNotFoundError, json.JSONDecodeError): state = {}
    results=[]
    for source in config['sources']:
        row={**source, 'checked_at':datetime.now(timezone.utc).isoformat(), 'result':'error'}
        try:
            html=fetch(source['url'])
            text=re.sub(r'<script\\b[^>]*>.*?</script>|<style\\b[^>]*>.*?</style>', ' ', html, flags=re.I|re.S)
            text=re.sub(r'<[^>]+>', ' ', text)
            text=' '.join(unescape(text).split())
            digest=hashlib.sha256(text.encode()).hexdigest()
            old=state.get(source['url'], {})
            row.update({'result':'ok','content_hash':digest,'changed':old.get('content_hash') != digest,
                        'note':'Source content fetched; changes require code-level review before publication.'})
            state[source['url']]={'content_hash':digest,'last_checked':row['checked_at']}
        except Exception as e:
            row['note']=f'{type(e).__name__}: {e}'
        results.append(row)
    json.dump(state, open(STATE,'w',encoding='utf-8'), ensure_ascii=False, indent=2)
    json.dump({'checked_at':datetime.now(timezone.utc).isoformat(),'sources':results},
              open(OUT,'w',encoding='utf-8'), ensure_ascii=False, indent=2)
    for r in results: print(f"{r['game']} | {r['name']} | {r['result']} | changed={r.get('changed','n/a')}")

if __name__ == '__main__': main()
