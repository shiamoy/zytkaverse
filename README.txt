ZYTKAVERSE — REDEEM CODES

Website:
- index.html: responsive frontend
- codes.json: public code list (only reviewed entries should be published)

Source monitoring scaffold:
- monitor/sources.json: the four source URLs selected by the user
- monitor/check_sources.py: fetches each page and records content changes
- .github/workflows/check-code-sources.yml: GitHub Actions schedule every 3 hours
- monitor/check_log.json: latest check results
- monitor/source_state.json: last-seen content hashes

IMPORTANT LIMITATIONS
This first monitoring connection checks whether each source can be fetched and whether its text content changed. It does NOT reliably extract or validate redeem codes, and does NOT automatically publish codes. This is intentional: source pages can mix active, expired, regional, and unconfirmed codes. Each code must be reviewed and entered into codes.json with its source and status before it appears publicly.

To activate scheduled checks:
1. Create a GitHub repository and upload this folder's contents.
2. Enable GitHub Actions for the repository.
3. Run the workflow once using Actions > Check redeem-code sources > Run workflow.
4. Check monitor/check_log.json for successful fetches. A source may block automated requests or change its page format.

The workflow runs every 3 hours (UTC). Discord notifications, automated code extraction, expiry detection, and Cloudflare Pages deployment are not connected yet.
