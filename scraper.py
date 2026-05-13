"""
TripAdvisor Hotel Reviews Scraper

Scrapes hotel reviews from TripAdvisor's internal GraphQL API using curl_cffi
for TLS fingerprint impersonation. Supports proxy rotation, date filtering,
and multiple export formats.

Usage:
    python scraper.py --ids 258705 --lang en --max 100
    python scraper.py --urls "https://www.tripadvisor.com/Hotel_Review-g60745-d258705-Reviews-Hotel_Name.html"
"""
from __future__ import annotations

import json
import csv
import time
import random
import string
import re
import sys
import argparse
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, field, asdict
from typing import Optional, List, Tuple, Dict

try:
    from curl_cffi import requests as cffi_requests
except ImportError:
    sys.exit("Install curl_cffi: pip install curl_cffi")


# ─── Config ──────────────────────────────────────────────────────────────────

GRAPHQL_URL = "https://www.tripadvisor.com/data/graphql/ids"
QUERY_ID = "ef1a9f94012220d3"  # Verified May 2026
REVIEWS_PER_PAGE = 20
CHROME_PROFILES = ["chrome120", "chrome124", "chrome131"]

DEFAULT_DELAY_RANGE = (3.0, 7.0)
RETRY_DELAY_RANGE = (10.0, 20.0)
MAX_RETRIES = 3


# ─── Models ──────────────────────────────────────────────────────────────────

@dataclass
class Review:
    id: int = 0
    title: str = ""
    text: str = ""
    rating: int = 0
    published_date: str = ""
    created_date: str = ""
    language: str = ""
    original_language: str = ""
    trip_type: str = ""
    stay_date: str = ""
    publish_platform: str = ""
    username: str = ""
    user_display_name: str = ""
    user_location: str = ""
    user_contributions: int = 0
    helpful_votes: int = 0
    photos_count: int = 0
    labels: str = ""
    hotel_name: str = ""
    review_url: str = ""
    mgmt_response: str = ""


@dataclass
class ScrapeResult:
    hotel_name: str = ""
    location_id: int = 0
    total_reviews: int = 0
    scraped_reviews: int = 0
    reviews: List[Review] = field(default_factory=list)


# ─── Utilities ───────────────────────────────────────────────────────────────

def generate_request_id(length: int = 180) -> str:
    chars = string.ascii_letters + string.digits
    return "".join(random.choices(chars, k=length))


def extract_ids_from_url(url: str) -> Tuple[int, int]:
    """Extract geoId and locationId from a TripAdvisor URL."""
    geo = re.search(r"-g(\d+)", url)
    loc = re.search(r"-d(\d+)", url)
    geo_id = int(geo.group(1)) if geo else 0
    location_id = int(loc.group(1)) if loc else 0
    return geo_id, location_id


def random_delay(delay_range: Tuple[float, float] = DEFAULT_DELAY_RANGE):
    time.sleep(random.uniform(*delay_range))


# ─── HTTP Client ─────────────────────────────────────────────────────────────

class TripAdvisorClient:
    def __init__(self, proxies: Optional[List[str]] = None):
        self.proxies = proxies or []
        self._proxy_index = 0

    def _get_proxy(self) -> Optional[Dict]:
        if not self.proxies:
            return None
        proxy = self.proxies[self._proxy_index % len(self.proxies)]
        self._proxy_index += 1
        return {"https": proxy, "http": proxy}

    def _build_headers(self) -> Dict[str, str]:
        request_id = generate_request_id()
        return {
            "Origin": "https://www.tripadvisor.com",
            "Referer": "https://www.tripadvisor.com/Hotels",
            "Pragma": "no-cache",
            "X-Requested-By": request_id,
            "Cookie": f"TAUnique={request_id}",
            "Content-Type": "application/json;charset=utf-8",
            "Accept-Encoding": "gzip, deflate, br",
            "Accept-Language": "en-US,en;q=0.9",
        }

    def _build_payload(
        self,
        location_id: int,
        offset: int,
        language: Optional[str],
    ) -> list:
        variables = {
            "locationId": location_id,
            "offset": offset,
            "limit": REVIEWS_PER_PAGE,
        }

        if language:
            variables["filters"] = [{"axis": "LANGUAGE", "selections": [language]}]
            variables["language"] = language

        return [
            {
                "variables": variables,
                "extensions": {
                    "preRegisteredQueryId": QUERY_ID,
                },
            }
        ]

    def fetch_reviews_page(
        self,
        location_id: int,
        offset: int,
        language: Optional[str] = None,
    ) -> Optional[dict]:
        payload = self._build_payload(location_id, offset, language)
        headers = self._build_headers()
        proxy = self._get_proxy()
        profile = random.choice(CHROME_PROFILES)

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = cffi_requests.post(
                    GRAPHQL_URL,
                    headers=headers,
                    json=payload,
                    proxies=proxy,
                    impersonate=profile,
                    timeout=30,
                )

                if resp.status_code in (429, 403):
                    wait = random.uniform(*RETRY_DELAY_RANGE) * attempt
                    print(f"  [{resp.status_code}] Blocked. Waiting {wait:.1f}s (attempt {attempt}/{MAX_RETRIES})")
                    time.sleep(wait)
                    headers = self._build_headers()
                    proxy = self._get_proxy()
                    profile = random.choice(CHROME_PROFILES)
                    continue

                resp.raise_for_status()
                data = resp.json()

                if isinstance(data, list) and data and "errors" in data[0]:
                    errors = data[0]["errors"]
                    print(f"  GraphQL error: {errors[0].get('message', 'unknown')}")
                    return None

                return data

            except Exception as e:
                print(f"  Request error (attempt {attempt}/{MAX_RETRIES}): {e}")
                if attempt < MAX_RETRIES:
                    time.sleep(random.uniform(*RETRY_DELAY_RANGE))
                    headers = self._build_headers()
                    proxy = self._get_proxy()

        return None


# ─── Response Parser ─────────────────────────────────────────────────────────

def parse_reviews(raw: list, min_rating: int = 1, min_year: int = 0) -> Tuple[List[Review], int, str, int]:
    """Parse GraphQL response. Returns (reviews, total_count, hotel_name, old_count)."""
    reviews = []
    total = 0
    hotel_name = ""
    old_count = 0

    try:
        locations = raw[0]["data"]["ReviewsProxy_getReviewListPageForLocation"]
        page = locations[0]
        total = page.get("totalCount", 0)

        for r in page.get("reviews", []):
            location = r.get("location") or {}
            hotel_name = hotel_name or location.get("name", "")

            published = r.get("publishedDate", "")
            if min_year:
                try:
                    review_year = int(published[:4]) if published else 0
                except (ValueError, IndexError):
                    review_year = 0
                if review_year and review_year < min_year:
                    old_count += 1
                    continue

            rating = r.get("rating", 0)
            if rating < min_rating:
                continue

            trip_info = r.get("tripInfo") or {}
            user_profile = r.get("userProfile") or {}
            hometown = user_profile.get("hometown") or {}
            contributions = user_profile.get("contributionCounts") or {}
            mgmt = r.get("mgmtResponse") or {}

            review = Review(
                id=r.get("id", 0),
                title=r.get("title", ""),
                text=r.get("text", ""),
                rating=rating,
                published_date=published,
                created_date=r.get("createdDate", ""),
                language=r.get("language", ""),
                original_language=r.get("originalLanguage", ""),
                trip_type=trip_info.get("tripType", ""),
                stay_date=trip_info.get("stayDate", ""),
                publish_platform=r.get("publishPlatform", ""),
                username=user_profile.get("username", ""),
                user_display_name=user_profile.get("displayName", ""),
                user_location=hometown.get("fallbackString") or "",
                user_contributions=contributions.get("sumAllUgc", 0),
                helpful_votes=r.get("helpfulVotes", 0),
                photos_count=len(r.get("photoIds") or []),
                labels=", ".join(r.get("labels") or []),
                hotel_name=location.get("name", ""),
                review_url=(r.get("reviewDetailPageWrapper") or {}).get("reviewDetailPageRoute", {}).get("url", ""),
                mgmt_response=mgmt.get("text", "") if isinstance(mgmt, dict) else "",
            )
            reviews.append(review)
    except (KeyError, IndexError, TypeError) as e:
        print(f"  Parse error: {e}")

    return reviews, total, hotel_name, old_count


# ─── Main Scraper ────────────────────────────────────────────────────────────

def scrape_hotel(
    location_id: int,
    language: Optional[str] = None,
    max_reviews: Optional[int] = None,
    min_rating: int = 1,
    min_year: int = 0,
    proxies: Optional[List[str]] = None,
    delay_range: Tuple[float, float] = DEFAULT_DELAY_RANGE,
) -> ScrapeResult:
    client = TripAdvisorClient(proxies=proxies)
    result = ScrapeResult(location_id=location_id)
    offset = 0
    seen_ids: set = set()

    print(f"\n{'='*60}")
    print(f"Scraping hotel (locationId: {location_id})")
    print(f"Language: {language or 'all'} | Min rating: {min_rating} | Min year: {min_year or 'none'}")
    if max_reviews:
        print(f"Limit: {max_reviews} reviews")
    print(f"{'='*60}\n")

    while True:
        print(f"  offset={offset}...", end=" ", flush=True)
        raw = client.fetch_reviews_page(location_id, offset, language)

        if raw is None:
            print("FAILED")
            break

        reviews, total, hotel_name, old_count = parse_reviews(raw, min_rating, min_year)

        if not result.hotel_name and hotel_name:
            result.hotel_name = hotel_name
        if total > 0:
            result.total_reviews = total

        new_count = 0
        for r in reviews:
            if r.id not in seen_ids:
                seen_ids.add(r.id)
                result.reviews.append(r)
                new_count += 1

        result.scraped_reviews = len(result.reviews)

        status = f"+{new_count} new, total: {result.scraped_reviews}/{result.total_reviews}"
        if old_count:
            status += f", {old_count} old"
        print(f"OK ({status})")

        page_size = len((raw[0].get("data", {}).get("ReviewsProxy_getReviewListPageForLocation", [{}])[0]).get("reviews", []))

        if min_year and old_count >= page_size:
            print(f"  All reviews on this page are before {min_year}. Stopping.")
            break

        if not reviews and old_count == 0:
            print("  No more reviews.")
            break

        if max_reviews and result.scraped_reviews >= max_reviews:
            result.reviews = result.reviews[:max_reviews]
            result.scraped_reviews = len(result.reviews)
            print(f"  Limit reached ({max_reviews}).")
            break

        if result.scraped_reviews >= result.total_reviews:
            print("  All reviews collected.")
            break

        offset += REVIEWS_PER_PAGE
        random_delay(delay_range)

    print(f"\nResult: {result.scraped_reviews} reviews from '{result.hotel_name}'")
    return result


def scrape_multiple_hotels(
    urls: List[str],
    language: Optional[str] = None,
    max_reviews: Optional[int] = None,
    min_rating: int = 1,
    min_year: int = 0,
    proxies: Optional[List[str]] = None,
    delay_range: Tuple[float, float] = DEFAULT_DELAY_RANGE,
) -> List[ScrapeResult]:
    results = []
    for i, url in enumerate(urls, 1):
        print(f"\n[Hotel {i}/{len(urls)}] {url}")
        _, location_id = extract_ids_from_url(url)
        if not location_id:
            print(f"  Could not extract locationId from: {url}")
            continue

        r = scrape_hotel(
            location_id=location_id,
            language=language,
            max_reviews=max_reviews,
            min_rating=min_rating,
            min_year=min_year,
            proxies=proxies,
            delay_range=delay_range,
        )
        results.append(r)

        if i < len(urls):
            wait = random.uniform(10, 20)
            print(f"\nWaiting {wait:.1f}s before next hotel...")
            time.sleep(wait)

    return results


# ─── Export ──────────────────────────────────────────────────────────────────

def export_json(results: List[ScrapeResult], output_dir: str = "output"):
    out = Path(output_dir)
    out.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    for r in results:
        safe_name = re.sub(r"[^\w\-]", "_", r.hotel_name or str(r.location_id))
        filepath = out / f"{safe_name}_{timestamp}.json"

        data = {
            "hotel_name": r.hotel_name,
            "location_id": r.location_id,
            "total_reviews": r.total_reviews,
            "scraped_reviews": r.scraped_reviews,
            "scraped_at": datetime.now().isoformat(),
            "reviews": [asdict(rev) for rev in r.reviews],
        }

        filepath.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON saved: {filepath}")


def export_csv(results: List[ScrapeResult], output_dir: str = "output"):
    out = Path(output_dir)
    out.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    for r in results:
        safe_name = re.sub(r"[^\w\-]", "_", r.hotel_name or str(r.location_id))
        filepath = out / f"{safe_name}_{timestamp}.csv"

        if not r.reviews:
            continue

        fields = list(asdict(r.reviews[0]).keys())

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for rev in r.reviews:
                writer.writerow(asdict(rev))

        print(f"CSV saved: {filepath}")


# ─── CLI ─────────────────────────────────────────────────────────────────────

def load_proxies(filepath: str) -> List[str]:
    path = Path(filepath)
    if not path.exists():
        print(f"Proxy file not found: {filepath}")
        return []
    lines = path.read_text().strip().splitlines()
    proxies = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    print(f"Loaded {len(proxies)} proxies from {filepath}")
    return proxies


def main():
    parser = argparse.ArgumentParser(
        description="TripAdvisor Hotel Reviews Scraper (GraphQL + curl_cffi)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scraper.py --ids 258705 --lang en --max 100
  python scraper.py --urls "URL1" "URL2" --proxies proxies.txt --format both
  python scraper.py --ids 258705 --lang all --min-rating 4 --min-year 2025
        """,
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--urls", nargs="+", help="TripAdvisor hotel URLs")
    group.add_argument("--ids", nargs="+", type=int, help="TripAdvisor location IDs")

    parser.add_argument("--lang", default="all", help="Language code (en, es, fr, de...) or 'all' (default: all)")
    parser.add_argument("--max", type=int, default=None, help="Max reviews per hotel")
    parser.add_argument("--min-rating", type=int, default=1, choices=[1, 2, 3, 4, 5], help="Minimum star rating (default: 1)")
    parser.add_argument("--min-year", type=int, default=0, help="Minimum review year (e.g., 2025). Stops when all reviews on a page are older.")
    parser.add_argument("--proxies", type=str, default=None, help="Path to proxy list file")
    parser.add_argument("--format", default="both", choices=["json", "csv", "both"], help="Output format (default: both)")
    parser.add_argument("--output", default="output", help="Output directory (default: output)")
    parser.add_argument("--delay-min", type=float, default=3.0, help="Min delay between requests in seconds (default: 3.0)")
    parser.add_argument("--delay-max", type=float, default=7.0, help="Max delay between requests in seconds (default: 7.0)")

    args = parser.parse_args()

    proxies = load_proxies(args.proxies) if args.proxies else None
    delay_range = (args.delay_min, args.delay_max)
    language = None if args.lang == "all" else args.lang

    if args.urls:
        results = scrape_multiple_hotels(
            urls=args.urls,
            language=language,
            max_reviews=args.max,
            min_rating=args.min_rating,
            min_year=args.min_year,
            proxies=proxies,
            delay_range=delay_range,
        )
    else:
        results = []
        for lid in args.ids:
            r = scrape_hotel(
                location_id=lid,
                language=language,
                max_reviews=args.max,
                min_rating=args.min_rating,
                min_year=args.min_year,
                proxies=proxies,
                delay_range=delay_range,
            )
            results.append(r)

    if args.format in ("json", "both"):
        export_json(results, args.output)
    if args.format in ("csv", "both"):
        export_csv(results, args.output)

    print(f"\n{'='*60}")
    print("SUMMARY")
    print(f"{'='*60}")
    total = sum(r.scraped_reviews for r in results)
    for r in results:
        print(f"  {r.hotel_name or r.location_id}: {r.scraped_reviews}/{r.total_reviews} reviews")
    print(f"  Total: {total} reviews scraped")


if __name__ == "__main__":
    main()
