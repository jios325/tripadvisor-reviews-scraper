# tripadvisor-reviews-scraper

A fast, lightweight Python scraper for TripAdvisor hotel reviews using their internal GraphQL API. No browser automation required.

[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

## Features

- **GraphQL API** — Direct access to TripAdvisor's internal endpoint. No Selenium, Playwright, or headless browsers.
- **TLS Fingerprinting Bypass** — Uses `curl_cffi` to impersonate real Chrome browser TLS signatures, bypassing Cloudflare and DataDome detection.
- **Smart Anti-Detection** — Randomized delays, rotating request IDs, realistic headers, and optional proxy rotation.
- **Date Filtering** — Scrape only recent reviews (configurable minimum year) instead of crawling the entire history.
- **Duplicate Detection** — Skip reviews already collected in previous runs.
- **Multiple Export Formats** — JSON and CSV output with full structured data.
- **SQL Generation** — Generate ready-to-execute SQL INSERT statements for direct database import.
- **Multi-Hotel Support** — Scrape multiple hotels in a single run via URLs or location IDs.
- **Proxy Rotation** — Built-in support for residential proxy lists with round-robin rotation.

## Extracted Fields

Each review includes 21 structured fields:

| Field | Description |
|---|---|
| `id` | TripAdvisor review ID |
| `title` | Review title |
| `text` | Full review text |
| `rating` | Star rating (1-5) |
| `published_date` | Date the review was published |
| `created_date` | Date the review was created |
| `language` | Review language code |
| `original_language` | Original language before translation |
| `trip_type` | FAMILY, COUPLES, BUSINESS, SOLO, FRIENDS |
| `stay_date` | Month and year of the stay |
| `publish_platform` | DESKTOP, MOBILE, etc. |
| `username` | Reviewer's username |
| `user_display_name` | Reviewer's display name |
| `user_location` | Reviewer's hometown |
| `user_contributions` | Total contributions by the user |
| `helpful_votes` | Number of helpful votes |
| `photos_count` | Number of photos attached |
| `labels` | Review labels/tags |
| `hotel_name` | Hotel name |
| `review_url` | Direct URL to the review |
| `mgmt_response` | Management response text |

## Quick Start

### Installation

```bash
git clone https://github.com/jios325/tripadvisor-reviews-scraper.git
cd tripadvisor-reviews-scraper
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Basic Usage

```bash
# Scrape by TripAdvisor URL
python scraper.py \
  --urls "https://www.tripadvisor.com/Hotel_Review-g60745-d258705-Reviews-Hotel_Commonwealth-Boston_Massachusetts.html" \
  --max 100

# Scrape by location ID (the number after -d in the URL)
python scraper.py --ids 258705 --lang en --max 50

# Multiple hotels
python scraper.py --ids 258705 154444 671741 --lang all

# With proxy rotation
python scraper.py --ids 258705 --proxies proxies.txt
```

### Output

Results are saved to the `output/` directory in JSON and/or CSV format:

```bash
python scraper.py --ids 258705 --format json    # JSON only
python scraper.py --ids 258705 --format csv     # CSV only
python scraper.py --ids 258705 --format both    # Both (default)
```

### SQL Generation

Generate SQL INSERT statements for direct database import:

```bash
python sql_generator.py --ids 258705 154444 --min-year 2025 --min-rating 4
```

This creates one `.sql` file per location with `START TRANSACTION` / `COMMIT` blocks.

## Finding the Location ID

The location ID is the number after `-d` in any TripAdvisor hotel URL:

```
https://www.tripadvisor.com/Hotel_Review-g60745-d258705-Reviews-Hotel_Name.html
                                                 ^^^^^^
                                                 This is the location ID: 258705
```

## Configuration

### CLI Options

| Option | Default | Description |
|---|---|---|
| `--urls` | — | TripAdvisor hotel URLs (space-separated) |
| `--ids` | — | Location IDs (space-separated integers) |
| `--lang` | `es` | Language filter (`en`, `es`, `fr`, `de`, `all` for no filter) |
| `--max` | unlimited | Maximum reviews per hotel |
| `--proxies` | none | Path to proxy list file |
| `--format` | `both` | Output format: `json`, `csv`, or `both` |
| `--output` | `output` | Output directory |
| `--delay-min` | `3.0` | Minimum delay between requests (seconds) |
| `--delay-max` | `7.0` | Maximum delay between requests (seconds) |

### Using Proxies

Create a text file with one proxy per line:

```
http://user:pass@proxy1.example.com:8080
http://user:pass@proxy2.example.com:8080
socks5://user:pass@proxy3.example.com:1080
```

Residential proxies are recommended. Datacenter IPs are quickly blocked by TripAdvisor.

## How It Works

### Technical Details

1. **Endpoint**: `https://www.tripadvisor.com/data/graphql/ids`
2. **Method**: POST with JSON payload containing a pre-registered query ID
3. **Authentication**: Self-generated 180-char alphanumeric token sent as both `X-Requested-By` header and `TAUnique` cookie
4. **Response**: Structured JSON with up to 20 reviews per request
5. **TLS**: `curl_cffi` impersonates Chrome 120/124/131 TLS fingerprints

### Anti-Detection Techniques

- **TLS Fingerprinting**: Real Chrome cipher suites and HTTP/2 settings via `curl_cffi`
- **Session Isolation**: Fresh request ID generated per request (no session correlation)
- **Randomized Delays**: Configurable random intervals between requests (default 3-7s)
- **Proxy Rotation**: Round-robin cycling through residential proxy list
- **Chrome Profile Rotation**: Random selection from multiple Chrome impersonation profiles
- **Retry with Backoff**: Exponential backoff on 429/403 responses with proxy and profile rotation

### Query ID Maintenance

TripAdvisor periodically rotates their pre-registered query IDs. If the scraper starts returning errors:

1. Open TripAdvisor in Chrome
2. Open DevTools (F12) > Network tab
3. Navigate to a hotel's reviews page
4. Filter network requests for `graphql/ids`
5. Inspect the request payload for `preRegisteredQueryId`
6. Update `QUERY_ID` in `scraper.py`

Current verified query ID (May 2026): `ef1a9f94012220d3`

## Legal Disclaimer

**This tool is provided for educational and research purposes only.**

- TripAdvisor's Terms of Service prohibit automated data collection. Use of this tool may violate those terms.
- Users are solely responsible for ensuring their use complies with all applicable laws and regulations, including but not limited to the Computer Fraud and Abuse Act (CFAA), GDPR, and local data protection laws.
- The authors do not encourage or condone the use of this tool for any purpose that violates TripAdvisor's Terms of Service or any applicable law.
- This tool does not bypass any authentication, login, or paywall mechanisms.
- Always review and respect `robots.txt` directives and rate limits.
- If you plan to use scraped data commercially, consult a legal professional first.

**The authors assume no liability for how this tool is used.**

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting a PR.

Areas where contributions are especially appreciated:

- Updated query IDs when TripAdvisor rotates them
- Support for restaurants, attractions, and airlines
- Additional export formats
- Improved language detection
- Performance optimizations
- Documentation and translations

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.

## Acknowledgments

- [algo7/TripAdvisor-Review-Scraper](https://github.com/algo7/TripAdvisor-Review-Scraper) — Go-based scraper that documented the GraphQL endpoint structure
- [curl_cffi](https://github.com/lexiforest/curl_cffi) — Python library for TLS fingerprint impersonation
- [Scrapfly](https://scrapfly.io/blog/posts/how-to-scrape-tripadvisor) — Detailed technical documentation on TripAdvisor's anti-bot measures
