"""
SQL Generator for TripAdvisor Reviews

Scrapes reviews and generates SQL INSERT statements ready for database import.
Supports duplicate detection against existing data, date filtering, and rating filters.

Usage:
    python sql_generator.py --ids 258705 154444 --min-year 2025 --min-rating 4
    python sql_generator.py --ids 258705 --existing-links existing_links.txt
"""
from __future__ import annotations

import json
import time
import random
import string
import re
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict, Tuple

try:
    from curl_cffi import requests as cffi_requests
except ImportError:
    sys.exit("Install curl_cffi: pip install curl_cffi")


# ─── Config ──────────────────────────────────────────────────────────────────

GRAPHQL_URL = "https://www.tripadvisor.com/data/graphql/ids"
QUERY_ID = "ef1a9f94012220d3"  # Verified May 2026
REVIEWS_PER_PAGE = 20
CHROME_PROFILES = ["chrome120", "chrome124", "chrome131"]
DELAY_RANGE = (3.0, 7.0)
RETRY_DELAY_RANGE = (10.0, 20.0)
MAX_RETRIES = 3

MONTHS_LONG = {
    1: "January", 2: "February", 3: "March", 4: "April",
    5: "May", 6: "June", 7: "July", 8: "August",
    9: "September", 10: "October", 11: "November", 12: "December",
}

MONTHS_SHORT = {
    1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr",
    5: "May", 6: "Jun", 7: "Jul", 8: "Aug",
    9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec",
}


# ─── Utilities ───────────────────────────────────────────────────────────────

def generate_request_id(length: int = 180) -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=length))


def format_date_stayed(stay_date: str) -> str:
    """Convert '2026-05' to 'May 2026'."""
    if not stay_date:
        return ""
    try:
        parts = stay_date.split("-")
        year = int(parts[0])
        month = int(parts[1])
        return f"{MONTHS_LONG[month]} {year}"
    except (ValueError, IndexError, KeyError):
        return stay_date


def format_date_comment(published_date: str) -> str:
    """Convert '2026-05-11' to '11 May'."""
    if not published_date:
        return ""
    try:
        parts = published_date.split("-")
        month = int(parts[1])
        day = int(parts[2]) if len(parts) > 2 else 1
        return f"{day} {MONTHS_SHORT[month]}"
    except (ValueError, IndexError, KeyError):
        return published_date


def build_comment_link(review_url: str, domain: str = "www.tripadvisor.com") -> str:
    if not review_url:
        return ""
    return f"https://{domain}{review_url}"


def extract_profile_picture(user_profile: dict) -> Optional[str]:
    try:
        avatar = user_profile.get("avatar") or {}
        data = avatar.get("data") or {}
        photo = data.get("photoSizeDynamic") or {}
        template = photo.get("urlTemplate", "")
        if template:
            return template.replace("{width}", "100").replace("{height}", "100")
    except (AttributeError, TypeError):
        pass
    return None


def escape_sql(value: str) -> str:
    if value is None:
        return ""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def detect_language(text: str, title: str) -> str:
    sample = f"{title} {text}".lower()
    es_words = ["el", "la", "los", "las", "del", "que", "muy", "fue", "nos", "por", "con", "para", "como", "todo", "bien", "pero"]
    en_words = ["the", "was", "and", "for", "with", "this", "that", "very", "had", "our", "were", "from", "have", "been", "great", "good"]
    pt_words = ["foi", "muito", "para", "com", "uma", "dos", "das", "tinha", "bom"]

    es_count = sum(1 for w in es_words if f" {w} " in f" {sample} ")
    en_count = sum(1 for w in en_words if f" {w} " in f" {sample} ")
    pt_count = sum(1 for w in pt_words if f" {w} " in f" {sample} ")

    if pt_count > es_count and pt_count > en_count:
        return "pt"
    if es_count >= en_count:
        return "es"
    return "en"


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
        rid = generate_request_id()
        return {
            "Origin": "https://www.tripadvisor.com",
            "Referer": "https://www.tripadvisor.com/Hotels",
            "Pragma": "no-cache",
            "X-Requested-By": rid,
            "Cookie": f"TAUnique={rid}",
            "Content-Type": "application/json;charset=utf-8",
            "Accept-Encoding": "gzip, deflate, br",
            "Accept-Language": "en-US,en;q=0.9",
        }

    def fetch_reviews(self, location_id: int, offset: int) -> Optional[list]:
        payload = [
            {
                "variables": {
                    "locationId": location_id,
                    "offset": offset,
                    "limit": REVIEWS_PER_PAGE,
                },
                "extensions": {"preRegisteredQueryId": QUERY_ID},
            }
        ]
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
                    print(f"    [{resp.status_code}] Waiting {wait:.1f}s (attempt {attempt}/{MAX_RETRIES})")
                    time.sleep(wait)
                    headers = self._build_headers()
                    proxy = self._get_proxy()
                    profile = random.choice(CHROME_PROFILES)
                    continue

                resp.raise_for_status()
                data = resp.json()

                if isinstance(data, list) and data and "errors" in data[0]:
                    print(f"    GraphQL error: {data[0]['errors'][0].get('message')}")
                    return None

                return data

            except Exception as e:
                print(f"    Error (attempt {attempt}/{MAX_RETRIES}): {e}")
                if attempt < MAX_RETRIES:
                    time.sleep(random.uniform(*RETRY_DELAY_RANGE))
                    headers = self._build_headers()
                    proxy = self._get_proxy()

        return None


# ─── Scraping ────────────────────────────────────────────────────────────────

def scrape_location(
    client: TripAdvisorClient,
    location_id: int,
    existing_links: set,
    min_rating: int = 4,
    min_year: int = 0,
    domain: str = "www.tripadvisor.com",
) -> List[dict]:
    all_reviews = []
    offset = 0
    seen_ids = set()

    while True:
        print(f"    offset={offset}...", end=" ", flush=True)
        raw = client.fetch_reviews(location_id, offset)

        if raw is None:
            print("FAILED")
            break

        try:
            page = raw[0]["data"]["ReviewsProxy_getReviewListPageForLocation"][0]
            total = page.get("totalCount", 0)
            reviews = page.get("reviews", [])
        except (KeyError, IndexError, TypeError):
            print("Response structure error")
            break

        if offset == 0:
            print(f"({total} total)", end=" ")

        new_count = 0
        skipped_rating = 0
        skipped_dup = 0
        skipped_old = 0
        old_in_page = 0

        for r in reviews:
            rid = r.get("id", 0)
            if rid in seen_ids:
                continue
            seen_ids.add(rid)

            published = r.get("publishedDate", "")
            if min_year:
                try:
                    review_year = int(published[:4]) if published else 0
                except (ValueError, IndexError):
                    review_year = 0
                if review_year and review_year < min_year:
                    skipped_old += 1
                    old_in_page += 1
                    continue

            rating = r.get("rating", 0)
            if rating < min_rating:
                skipped_rating += 1
                continue

            review_url = (r.get("reviewDetailPageWrapper") or {}).get("reviewDetailPageRoute", {}).get("url", "")
            comment_link = build_comment_link(review_url, domain)

            if comment_link in existing_links:
                skipped_dup += 1
                continue

            user_profile = r.get("userProfile") or {}
            trip_info = r.get("tripInfo") or {}

            review_data = {
                "rate": float(rating),
                "title": r.get("title", ""),
                "author": user_profile.get("displayName", ""),
                "comment": r.get("text", ""),
                "date_stayed": format_date_stayed(trip_info.get("stayDate", "")),
                "comment_link": comment_link,
                "date_comment": format_date_comment(r.get("publishedDate", "")),
                "profile_picture": extract_profile_picture(user_profile),
            }

            lang = detect_language(r.get("text", ""), r.get("title", ""))

            all_reviews.append({
                "review_data": review_data,
                "rate": rating,
                "lang": lang,
                "comment_link": comment_link,
            })

            existing_links.add(comment_link)
            new_count += 1

        status_parts = [f"+{new_count} new"]
        if skipped_rating:
            status_parts.append(f"{skipped_rating} low-rated")
        if skipped_dup:
            status_parts.append(f"{skipped_dup} dup")
        if skipped_old:
            status_parts.append(f"{skipped_old} old")
        print(f"OK ({', '.join(status_parts)})")

        if min_year and old_in_page >= len(reviews):
            print(f"    All reviews on this page are before {min_year}. Stopping.")
            break

        if not reviews or len(reviews) < REVIEWS_PER_PAGE:
            break

        offset += REVIEWS_PER_PAGE
        time.sleep(random.uniform(*DELAY_RANGE))

    return all_reviews


# ─── SQL Generation ──────────────────────────────────────────────────────────

def generate_sql_file(
    location_id: int,
    hotel_name: str,
    reviews: List[dict],
    output_dir: Path,
    table_name: str = "reviews",
    hotel_id_column: str = "hotel_id",
    hotel_id_value: Optional[int] = None,
):
    if not reviews:
        print(f"  No new reviews for {hotel_name}")
        return

    safe_name = re.sub(r"[^\w\-]", "_", hotel_name or str(location_id))
    filepath = output_dir / f"{safe_name}.sql"

    hid = hotel_id_value if hotel_id_value is not None else location_id

    lines = []
    lines.append(f"-- TripAdvisor reviews for: {hotel_name} (location_id={location_id})")
    lines.append(f"-- Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"-- Total: {len(reviews)} new reviews")
    lines.append("")
    lines.append("START TRANSACTION;")
    lines.append("")

    for r in reviews:
        comments_json = json.dumps(r["review_data"], ensure_ascii=False)
        comments_escaped = escape_sql(comments_json)

        lines.append(
            f"INSERT INTO {table_name} ({hotel_id_column}, is_visible, rate, lang, comments, created_at, updated_at) "
            f"VALUES ({hid}, 1, {r['rate']}, '{r['lang']}', "
            f"'{comments_escaped}', NOW(), NOW());"
        )

    lines.append("")
    lines.append("COMMIT;")
    lines.append("")

    filepath.write_text("\n".join(lines), encoding="utf-8")
    print(f"  SQL saved: {filepath} ({len(reviews)} inserts)")


# ─── CLI ─────────────────────────────────────────────────────────────────────

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Scrape TripAdvisor reviews and generate SQL INSERT statements",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python sql_generator.py --ids 258705 --min-year 2025 --min-rating 4
  python sql_generator.py --ids 258705 154444 --existing-links links.txt --domain www.tripadvisor.com.mx
        """,
    )

    parser.add_argument("--ids", nargs="+", type=int, required=True, help="TripAdvisor location IDs")
    parser.add_argument("--min-rating", type=int, default=4, choices=[1, 2, 3, 4, 5], help="Minimum star rating (default: 4)")
    parser.add_argument("--min-year", type=int, default=0, help="Minimum review year (default: no limit)")
    parser.add_argument("--existing-links", type=str, default=None, help="File with existing comment_link URLs to skip (one per line)")
    parser.add_argument("--domain", type=str, default="www.tripadvisor.com", help="TripAdvisor domain for comment links (default: www.tripadvisor.com)")
    parser.add_argument("--output", default="sql", help="Output directory (default: sql)")
    parser.add_argument("--table", default="reviews", help="SQL table name (default: reviews)")
    parser.add_argument("--proxies", type=str, default=None, help="Path to proxy list file")

    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(exist_ok=True)

    existing_links = set()
    if args.existing_links:
        path = Path(args.existing_links)
        if path.exists():
            lines = path.read_text().strip().splitlines()
            existing_links = {l.strip() for l in lines if l.strip()}
            print(f"Loaded {len(existing_links)} existing links for dedup")

    proxies = None
    if args.proxies:
        path = Path(args.proxies)
        if path.exists():
            lines = path.read_text().strip().splitlines()
            proxies = [l.strip() for l in lines if l.strip() and not l.startswith("#")]
            print(f"Loaded {len(proxies)} proxies")

    client = TripAdvisorClient(proxies=proxies)

    for location_id in args.ids:
        print(f"\n{'='*60}")
        print(f"Scraping location {location_id}")
        print(f"{'='*60}")

        reviews = scrape_location(
            client, location_id, existing_links,
            min_rating=args.min_rating,
            min_year=args.min_year,
            domain=args.domain,
        )

        hotel_name = ""
        if reviews:
            hotel_name = reviews[0]["review_data"].get("title", str(location_id))
            # Try to extract hotel name from comment_link
            link = reviews[0].get("comment_link", "")
            match = re.search(r"Reviews-(.+?)\.html", link)
            if match:
                hotel_name = match.group(1).replace("-", " ").replace("_", " ")

        generate_sql_file(
            location_id=location_id,
            hotel_name=hotel_name,
            reviews=reviews,
            output_dir=output_dir,
            table_name=args.table,
            hotel_id_value=location_id,
        )

        print(f"  {len(reviews)} new reviews")

        time.sleep(random.uniform(5, 10))

    print(f"\n{'='*60}")
    print("DONE")
    print(f"{'='*60}")
    sql_files = sorted(output_dir.glob("*.sql"))
    total = 0
    for f in sql_files:
        count = f.read_text().count("INSERT INTO")
        total += count
        print(f"  {f.name}: {count} inserts")
    print(f"  Total: {total} inserts in {len(sql_files)} files")


if __name__ == "__main__":
    main()
