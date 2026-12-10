"""Collect education articles, optionally request AI summaries, and write RSS."""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import time
import tomllib
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = ROOT / "article_settings.toml"
try:
    with CONFIG_FILE.open("rb") as config_file:
        SETTINGS = tomllib.load(config_file)
except (OSError, tomllib.TOMLDecodeError) as exc:
    raise RuntimeError(f"Could not load settings file {CONFIG_FILE}: {exc}") from exc

GENERATE_SUMMARIES = os.getenv("GENERATE_SUMMARIES", "false").strip().lower() == "true"
GENERATE_OPENAI_DIGEST = (
    os.getenv("GENERATE_OPENAI_DIGEST", "false").strip().lower() == "true"
)
GEMINI_MODEL = os.getenv("GEMINI_MODEL", SETTINGS["models"]["gemini"])
OPENAI_DIGEST_MODEL = os.getenv(
    "OPENAI_DIGEST_MODEL", SETTINGS["models"]["openai_digest"]
)
SUMMARY_AUDIENCE = SETTINGS["content"]["summary_audience"]
DIGEST_SUBJECT = SETTINGS["content"]["digest_subject"]

MAX_GLOBAL_ARTICLES = SETTINGS["collection"]["max_global_articles"]
REGIONAL_ARTICLE_TARGET = SETTINGS["collection"]["regional_article_target"]
NEPAL_ARTICLE_TARGET = SETTINGS["collection"]["nepal_article_target"]
OLDER_ARTICLE_LIMIT_DAYS = SETTINGS["collection"]["older_article_limit_days"]
MAX_SUMMARIES_PER_REGION = SETTINGS["collection"]["max_summaries_per_region"]
MAX_ARTICLE_TEXT_CHARS = SETTINGS["collection"]["max_article_text_chars"]
SECONDS_BETWEEN_SEARCH_CALLS = SETTINGS["collection"]["seconds_between_search_calls"]
SECONDS_BETWEEN_GEMINI_CALLS = SETTINGS["collection"]["seconds_between_gemini_calls"]
NEPAL_KEYWORDS_PER_SEARCH = SETTINGS["topic_search"]["nepal_keywords_per_search"]
SUMMARY_MAX_OUTPUT_TOKENS = SETTINGS["summary"]["max_output_tokens"]
SUMMARY_TEMPERATURE = SETTINGS["summary"]["temperature"]
SUMMARY_MINIMUM_SOURCE_CHARS = SETTINGS["summary"]["minimum_source_chars"]
OPENAI_DIGEST_MAX_WORDS = SETTINGS["digest"]["max_words"]
OPENAI_DIGEST_MAX_OUTPUT_TOKENS = SETTINGS["digest"]["max_output_tokens"]
SUMMARY_PROMPT = SETTINGS["summary"]["prompt"]
OPENAI_DIGEST_PROMPT = SETTINGS["digest"]["prompt"]
TOPIC_KEYWORDS = SETTINGS["topic_keywords"]

SITE_URL = os.getenv("SITE_URL", SETTINGS["site"]["url"]).rstrip("/")

REGIONS = ("Global", "USA", "India", "Nepal")
NEWS_EDITION_SEARCHES = (
    ("India", "IN", "en-IN"),
    ("USA", "US", "en-US"),
)
# ============================================================
# PATHS, CLIENTS, AND LOGGING
# ============================================================

DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "articles.json"
RSS_FILE = ROOT / "feed.xml"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
TODAY = datetime.now(timezone.utc).date()

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
session: Any | None = None


def get_session() -> Any:
    """Create the shared HTTP session only when collection is requested."""
    global session
    if session is None:
        import requests

        session = requests.Session()
        session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (compatible; CSAIEducationDigest/1.0; "
                "+https://ajayyadav.com.np)"
            )
        })
    return session


def clean_url(url: str) -> str:
    """Remove common tracking parameters while keeping meaningful URL data."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return url
    tracking_names = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "source"}
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in tracking_names
    ]
    return urlunparse((
        parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"),
        parsed.params, urlencode(query, doseq=True), "",
    ))


def parse_entry_date(entry: Any) -> str:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return ""
    try:
        return datetime(*parsed[:6], tzinfo=timezone.utc).date().isoformat()
    except (TypeError, ValueError):
        return ""


def age_in_days(date_text: str) -> int | None:
    if not date_text:
        return None
    try:
        return (TODAY - date.fromisoformat(date_text)).days
    except ValueError:
        return None


COUNTRY_NAMES = (
    "USA", "United States", "India", "Nepal", "United Kingdom", "Canada", "Russia",
    "Australia", "China", "Japan", "Germany", "France", "Singapore",
    "Finland", "Brazil", "Syria",
)

COUNTRY_TEXT_SIGNALS = {
    "USA": (
        r"\bu\.s\.a?\.?\b", r"\bu\.s\.?\b", r"\bamerican\b",
        r"\bunited states\b", r"\bnew york\b", r"\bcalifornia\b",
        r"\btexas\b", r"\bwashington\b", r"\bchicago\b", r"\bboston\b",
        r"\bphiladelphia\b", r"\bseattle\b", r"\blos angeles\b",
    ),
    "India": (
        r"\bindian\b", r"\bnew delhi\b", r"\bmumbai\b", r"\bbengaluru\b",
        r"\bbangalore\b", r"\bchennai\b", r"\bhyderabad\b", r"\bkolkata\b",
        r"\bncert\b", r"\bcbse\b", r"\biit\b",
    ),
    "Nepal": (
        r"\bnepali\b", r"\bnepalese\b", r"\bkathmandu\b", r"\bpokhara\b",
        r"\blalitpur\b", r"\bbhaktapur\b", r"\btribhuvan\b",
    ),
}


def country_from_domain(url: str) -> str:
    """Use country-code domains as a location hint; generic .com is not a hint."""
    host = urlparse(url).hostname or ""
    host = host.lower().removeprefix("www.")
    if host.endswith((".com.np", ".org.np", ".edu.np", ".np")) or host in {
        "kathmandupost.com",
        "risingnepaldaily.com",
        "myrepublica.nagariknetwork.com",
        "edusanjal.com","ekantipur.com",
        "techpana.com","ekantipur.com",
    }:
        return "Nepal"
    if host.endswith(".in") or host in {
        "thehindu.com",
        "indianexpress.com",
        "hindustantimes.com",
        "timesofindia.indiatimes.com",
        "ndtv.com",
    }:
        return "India"
    if host.endswith(".us"):
        return "USA"
    return ""


def infer_location(
    *values: str,
    publisher_url: str = "",
    edition_country: str = "",
) -> tuple[str, str]:
    """Infer a likely country and record whether text, domain, or edition signaled it."""
    text = " ".join(values).lower()
    for country, patterns in COUNTRY_TEXT_SIGNALS.items():
        if any(re.search(pattern, text) for pattern in patterns):
            return country, "article text"
    for country in COUNTRY_NAMES:
        if re.search(rf"\b{re.escape(country.lower())}\b", text):
            return ("USA" if country == "United States" else country), "article text"
    domain_country = country_from_domain(publisher_url)
    if domain_country:
        return domain_country, "publisher domain"
    if edition_country in ("USA", "India", "Nepal"):
        return edition_country, "news edition"
    return "", "unknown"


LOCATION_BASIS_PRIORITY = {
    "unknown": 0,
    "news edition": 1,
    "multiple editions": 1,
    "publisher domain": 2,
    "article text": 3,
}


def should_update_location(existing: dict[str, Any], candidate: dict[str, Any]) -> bool:
    existing_basis = existing.get("location_basis", "unknown")
    candidate_basis = candidate.get("location_basis", "unknown")
    if LOCATION_BASIS_PRIORITY.get(candidate_basis, 0) != LOCATION_BASIS_PRIORITY.get(
        existing_basis, 0
    ):
        return LOCATION_BASIS_PRIORITY.get(candidate_basis, 0) > LOCATION_BASIS_PRIORITY.get(
            existing_basis, 0
        )
    return False


def infer_country(*values: str, publisher_url: str = "") -> str:
    return infer_location(*values, publisher_url=publisher_url)[0]


def infer_region(
    *values: str,
    publisher_url: str = "",
    edition_country: str = "",
) -> str:
    """Map the three country tabs; other countries are shown under Global."""
    country = infer_location(
        *values,
        publisher_url=publisher_url,
        edition_country=edition_country,
    )[0]
    return country if country in ("India", "Nepal", "USA") else "Global"


def classify_topics(title: str, description: str = "") -> list[str]:
    """Return configured topics that appear in the article text."""
    text = f"{title} {description}".lower()
    categories = []
    for category, phrases in TOPIC_KEYWORDS.items():
        if any(phrase in text for phrase in phrases):
            categories.append(category)
    return categories


def topic_search_queries() -> list[str]:
    """Build one broad search query per topic category from its keywords."""
    return [
        "(" + " OR ".join(f'"{phrase}"' for phrase in phrases) + ")"
        for phrases in TOPIC_KEYWORDS.values()
    ]


def nepal_topic_search_queries() -> list[str]:
    """Build smaller Nepal-qualified searches from the configured topic phrases."""
    phrases = list(dict.fromkeys(
        phrase
        for topic_phrases in TOPIC_KEYWORDS.values()
        for phrase in topic_phrases
    ))
    return [
        "(" + " OR ".join(
            f'"{phrase}"'
            for phrase in phrases[index:index + NEPAL_KEYWORDS_PER_SEARCH]
        )
        + ") Nepal"
        for index in range(0, len(phrases), NEPAL_KEYWORDS_PER_SEARCH)
    ]


def passes_news_filters(categories: list[str], age: int | None) -> bool:
    if not categories:
        return False
    return age is None or 0 <= age <= OLDER_ARTICLE_LIMIT_DAYS


def discover_articles() -> list[dict[str, Any]]:
    """Search Google News RSS and return relevant, de-duplicated articles."""
    import feedparser
    import requests
    from bs4 import BeautifulSoup

    http = get_session()
    search_queries = topic_search_queries()
    query_specs = [
        (query, country_code, language, region)
        for query in search_queries
        for region, country_code, language in NEWS_EDITION_SEARCHES
    ]
    query_specs.extend(
        (query, "US", "en-US", "")
        for query in nepal_topic_search_queries()
    )
    found: dict[str, dict[str, Any]] = {}

    for query, country_code, language, edition_country in query_specs:
        edition = f"{country_code}:{language.split('-')[0]}"
        rss_url = (
            "https://news.google.com/rss/search?q="
            + requests.utils.quote(f"{query} when:{OLDER_ARTICLE_LIMIT_DAYS}d")
            + f"&hl={language}&gl={country_code}&ceid={edition}"
        )
        logging.info("RSS search: %s", query)
        try:
            response = http.get(rss_url, timeout=25)
            response.raise_for_status()
            feed = feedparser.parse(response.content)
        except requests.RequestException as exc:
            logging.warning("RSS request failed for %r: %s", query, exc)
            continue

        for entry in feed.entries:
            title = (entry.get("title") or "").strip()
            rss_url = (entry.get("link") or "").strip()
            if not title or not rss_url:
                continue
            description = BeautifulSoup(
                entry.get("summary", ""), "html.parser"
            ).get_text(" ", strip=True)
            categories = classify_topics(title, description)
            published = parse_entry_date(entry)
            age = age_in_days(published)
            if not passes_news_filters(categories, age):
                continue

            source = entry.get("source")
            publisher = source.get("title", "").strip() if isinstance(source, dict) else ""
            publisher_url = (
                source.get("href") or source.get("url") or ""
                if isinstance(source, dict)
                else ""
            )
            country, location_basis = infer_location(
                title,
                description,
                publisher,
                publisher_url=publisher_url,
                edition_country=edition_country,
            )
            article_url = clean_url(rss_url)
            article = {
                "title": title,
                "url": article_url,
                "rss_url": rss_url,
                "publisher": publisher,
                "publisher_url": publisher_url,
                "author": (entry.get("author") or "").strip() or "Not listed",
                "published": published,
                "year": published[:4] if published else "",
                "description": description,
                "categories": categories,
                "region": country if country in ("USA", "India", "Nepal") else "Global",
                "country": country,
                "location_basis": location_basis,
                "source": "Google News",
                "content_type": "Web article",
                "summary": "",
                "summary_status": "pending",
            }
            previous = found.get(article_url)
            if (
                previous
                and previous["location_basis"] == "news edition"
                and article["location_basis"] == "news edition"
                and previous["country"] != article["country"]
            ):
                previous.update({
                    "country": "",
                    "region": "Global",
                    "location_basis": "multiple editions",
                })
            elif previous is None or should_update_location(previous, article):
                found[article_url] = article

    results = list(found.values())
    sort_articles(results)
    logging.info("Discovered %d candidate articles.", len(results))
    return results


def crossref_published_date(item: dict[str, Any]) -> str:
    """Extract a normalized publication date from a Crossref work record."""
    for field in ("published", "published-print", "published-online"):
        date_value = item.get(field)
        date_parts = (
            date_value.get("date-parts", [[]])[0]
            if isinstance(date_value, dict)
            else []
        )
        if not date_parts:
            continue
        year, *month_day = date_parts
        month = month_day[0] if month_day else 1
        day = month_day[1] if len(month_day) > 1 else 1
        try:
            return date(int(year), int(month), int(day)).isoformat()
        except (TypeError, ValueError):
            continue
    return ""


def parse_crossref_item(item: dict[str, Any]) -> dict[str, Any] | None:
    """Convert a Crossref work into the shared article record schema."""
    from bs4 import BeautifulSoup

    titles = item.get("title") or []
    title = titles[0].strip() if titles and isinstance(titles[0], str) else ""
    if not title:
        return None
    abstract = BeautifulSoup(item.get("abstract", ""), "html.parser").get_text(
        " ", strip=True
    )
    authors = item.get("author") or []
    affiliations = " ".join(
        affiliation.get("name", "")
        for author in authors
        for affiliation in (author.get("affiliation") or [])
        if isinstance(affiliation, dict)
    )
    categories = classify_topics(title, abstract)
    if not categories:
        return None
    published = crossref_published_date(item)
    age = age_in_days(published)
    if age is not None and (age < 0 or age > OLDER_ARTICLE_LIMIT_DAYS):
        return None

    doi = (item.get("DOI") or "").strip()
    url = clean_url(item.get("URL") or (f"https://doi.org/{doi}" if doi else ""))
    if not url:
        return None
    container = item.get("container-title") or []
    publisher = container[0].strip() if container else item.get("publisher", "")
    author_names = [
        " ".join(part for part in (person.get("given"), person.get("family")) if part)
        for person in authors[:2]
    ]
    country, location_basis = infer_location(
        title, abstract, publisher or "", affiliations
    )
    return {
        "title": title,
        "url": url,
        "rss_url": url,
        "publisher": publisher or "Research publisher",
        "author": ", ".join(author_names) or "Not listed",
        "published": published,
        "year": published[:4] if published else "",
        "description": abstract[:1200],
        "affiliations": affiliations,
        "categories": categories,
        "region": country if country in ("USA", "India", "Nepal") else "Global",
        "country": country,
        "location_basis": location_basis,
        "source": "Crossref",
        "content_type": "Research paper",
        "summary": "",
        "summary_status": "pending",
    }


def discover_research_papers() -> list[dict[str, Any]]:
    """Search Crossref for recent research records matching education topics."""
    import requests

    http = get_session()
    start_date = (TODAY - timedelta(days=OLDER_ARTICLE_LIMIT_DAYS)).isoformat()
    found: dict[str, dict[str, Any]] = {}
    for query in topic_search_queries():
        params = {
            "query.bibliographic": query,
            "filter": f"from-pub-date:{start_date},until-pub-date:{TODAY.isoformat()}",
            "rows": 25,
            "sort": "published",
            "order": "desc",
        }
        try:
            response = http.get(
                "https://api.crossref.org/works", params=params, timeout=25
            )
            response.raise_for_status()
            records = response.json().get("message", {}).get("items", [])
        except (requests.RequestException, ValueError) as exc:
            logging.warning("Crossref search failed for %r: %s", query, exc)
            continue

        for record in records:
            article = parse_crossref_item(record)
            if not article:
                continue
            key = article["url"]
            if key not in found:
                found[key] = article
        time.sleep(SECONDS_BETWEEN_SEARCH_CALLS)

    results = list(found.values())
    sort_articles(results)
    logging.info("Discovered %d candidate research papers from Crossref.", len(results))
    return results


def fetch_article_text(article: dict[str, Any]) -> str:
    """Resolve the publisher page and extract a bounded text sample."""
    import requests
    import trafilatura

    try:
        response = get_session().get(
            article["rss_url"], timeout=25, allow_redirects=True
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        logging.warning("Could not retrieve %s: %s", article.get("url"), exc)
        return ""

    article["url"] = clean_url(response.url)
    metadata = trafilatura.extract_metadata(response.text)
    if metadata:
        if metadata.author:
            article["author"] = metadata.author.strip()
        if metadata.sitename:
            article["publisher"] = metadata.sitename.strip()
        if metadata.date and not article.get("published"):
            try:
                published = datetime.fromisoformat(
                    metadata.date.replace("Z", "+00:00")
                ).date().isoformat()
                article["published"] = published
                article["year"] = published[:4]
            except ValueError:
                logging.info("Publisher returned an unrecognized date for %s", article["url"])

    text = trafilatura.extract(
        response.text, include_comments=False, include_tables=True, favor_precision=True
    ) or ""
    return text[:MAX_ARTICLE_TEXT_CHARS]


def generate_gist(article: dict[str, Any], article_text: str) -> str:
    """Request a short gist from Gemini, importing its SDK only when enabled."""
    if not GEMINI_API_KEY:
        raise RuntimeError(
            "Summary generation was requested, but GEMINI_API_KEY is not configured."
        )
    from google import genai

    source_text = article_text.strip()
    if len(source_text) < SUMMARY_MINIMUM_SOURCE_CHARS:
        source_text = (article.get("description") or "").strip()
    if len(source_text) < SUMMARY_MINIMUM_SOURCE_CHARS:
        raise ValueError("The article text or RSS description is too short to summarize.")

    prompt = SUMMARY_PROMPT.format(
        audience=SUMMARY_AUDIENCE,
        title=article.get("title", ""),
        source_text=source_text[:MAX_ARTICLE_TEXT_CHARS],
    )
    client = genai.Client(api_key=GEMINI_API_KEY)
    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config={
                "max_output_tokens": SUMMARY_MAX_OUTPUT_TOKENS,
                "temperature": SUMMARY_TEMPERATURE,
            },
        )
    finally:
        client.close()
    gist = (getattr(response, "text", None) or "").strip()
    if not gist:
        raise RuntimeError("Gemini returned an empty summary.")
    return gist


def response_field(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def parse_openai_digest_response(response: Any) -> dict[str, Any]:
    """Extract a bounded digest and cited links from an OpenAI Responses API result."""
    digest_parts = []
    sources = []
    seen_urls = set()
    for output_item in response_field(response, "output", []) or []:
        if response_field(output_item, "type") != "message":
            continue
        for content in response_field(output_item, "content", []) or []:
            if response_field(content, "type") != "output_text":
                continue
            text = response_field(content, "text", "")
            if isinstance(text, str) and text.strip():
                digest_parts.append(text.strip())
            for annotation in response_field(content, "annotations", []) or []:
                if response_field(annotation, "type") != "url_citation":
                    continue
                url = response_field(annotation, "url", "")
                title = response_field(annotation, "title", "") or url
                if (
                    not isinstance(url, str)
                    or urlparse(url).scheme not in {"http", "https"}
                    or url in seen_urls
                ):
                    continue
                seen_urls.add(url)
                sources.append({"title": str(title), "url": clean_url(url)})

    digest_text = "\n\n".join(digest_parts).strip()
    words = list(re.finditer(r"\S+", digest_text))
    if len(words) > OPENAI_DIGEST_MAX_WORDS:
        digest_text = digest_text[:words[OPENAI_DIGEST_MAX_WORDS - 1].end()].rstrip()
    if not digest_text:
        raise RuntimeError("OpenAI returned an empty education digest.")
    if not sources:
        raise RuntimeError("OpenAI returned no cited web search source links.")
    return {"text": digest_text, "sources": sources}


def generate_openai_digest() -> dict[str, Any]:
    """Generate one opt-in education digest using OpenAI web search."""
    if not OPENAI_API_KEY:
        raise RuntimeError(
            "OpenAI digest generation was requested, but OPENAI_API_KEY is not configured."
        )

    prompt = OPENAI_DIGEST_PROMPT.format(digest_subject=DIGEST_SUBJECT)
    response = get_session().post(
        "https://api.openai.com/v1/responses",
        headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
        json={
            "model": OPENAI_DIGEST_MODEL,
            "tools": [{"type": "web_search"}],
            "input": prompt,
            "max_output_tokens": OPENAI_DIGEST_MAX_OUTPUT_TOKENS,
        },
        timeout=320,
    )
    response.raise_for_status()
    digest = parse_openai_digest_response(response.json())
    digest["generated_at"] = datetime.now(timezone.utc).isoformat()
    digest["model"] = OPENAI_DIGEST_MODEL
    return digest


def save_openai_digest(digest: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    digest_path = DATA_DIR / "ai_education_digest.json"
    digest_path.write_text(
        json.dumps(digest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def load_database() -> dict[str, dict[str, Any]]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DATA_FILE.exists():
        return {}
    try:
        records = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not load article database {DATA_FILE}: {exc}") from exc
    if not isinstance(records, list):
        raise ValueError(f"Article database must contain a JSON list: {DATA_FILE}")

    database = {}
    for item in records:
        if not isinstance(item, dict):
            logging.warning("Skipping malformed article record: expected an object.")
            continue
        url = item.get("url", "")
        if not isinstance(url, str) or not clean_url(url):
            continue
        item["url"] = clean_url(url)
        item.setdefault("author", "Not listed")
        item.setdefault("publisher", "Publisher not listed")
        item.setdefault("year", (item.get("published", "") or "")[:4])
        item.setdefault("categories", [])
        item.setdefault("source", "Google News")
        item.setdefault("content_type", "Web article")
        item.setdefault("summary", "")
        item.setdefault("summary_status", "pending")
        existing_country = item.get("country", "")
        existing_region = item.get("region", "")
        saved_edition = (
            existing_country
            if item.get("location_basis") == "news edition"
            and existing_country in ("USA", "India")
            else ""
        )
        if not saved_edition and existing_region in ("USA", "India"):
            saved_edition = existing_region
        country, location_basis = infer_location(
            item.get("title", ""),
            item.get("description", ""),
            item.get("publisher", ""),
            item.get("article_text", ""),
            item.get("affiliations", ""),
            publisher_url=item.get("publisher_url", ""),
            edition_country=saved_edition,
        )
        item["country"] = country
        item["region"] = country if country in ("USA", "India", "Nepal") else "Global"
        item["location_basis"] = location_basis
        for failure_text in (
            "summary generation failed",
            "the publisher did not provide enough accessible",
            "summary unavailable",
        ):
            if failure_text in item["summary"].lower():
                item["summary"] = ""
                item["summary_status"] = "error"
                break
        item.pop("article_text", None)
        database[item["url"]] = item
    return database


def sort_articles(articles: list[dict[str, Any]]) -> None:
    articles.sort(
        key=lambda item: (
            bool(item.get("published")),
            item.get("published", ""),
        ),
        reverse=True,
    )


def prepare_summary_scope(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only keep summaries on the newest configured count in each region."""
    sort_articles(articles)
    allowed_urls: set[str] = set()
    for region in REGIONS:
        regional = [item for item in articles if item.get("region") == region]
        sort_articles(regional)
        allowed_urls.update(
            item.get("url", "") for item in regional[:MAX_SUMMARIES_PER_REGION]
        )
    for item in articles:
        if item.get("url", "") not in allowed_urls:
            item["summary"] = ""
            item["summary_status"] = "not_requested"
            for field in (
                "summary_error", "summarised_at", "last_summarised", "summary_basis"
            ):
                item.pop(field, None)
    return [item for item in articles if item.get("url", "") in allowed_urls]


def generate_missing_summaries(summary_candidates: list[dict[str, Any]]) -> int:
    pending = [article for article in summary_candidates if not article.get("summary")]
    processed = 0
    for article in pending:
        logging.info("Preparing optional gist for %s", article.get("title", ""))
        try:
            article_text = fetch_article_text(article)
            article["summary"] = generate_gist(article, article_text)
            article["summary_status"] = "ok"
            article.pop("summary_error", None)
        except Exception as exc:
            article["summary"] = ""
            article["summary_status"] = "error"
            article["summary_error"] = f"{type(exc).__name__}: {exc}"
            logging.warning(
                "Summary failed for %r: %s", article.get("title", ""), exc
            )
        article["summarised_at"] = datetime.now(timezone.utc).isoformat()
        article.pop("article_text", None)
        processed += 1
        time.sleep(SECONDS_BETWEEN_GEMINI_CALLS)
    return processed


def apply_article_quotas(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep up to 40 Global articles and the configured regional count."""
    sort_articles(articles)
    retained = []
    for region, limit in (
        ("Global", MAX_GLOBAL_ARTICLES),
        ("USA", REGIONAL_ARTICLE_TARGET),
        ("India", REGIONAL_ARTICLE_TARGET),
        ("Nepal", NEPAL_ARTICLE_TARGET),
    ):
        regional = [item for item in articles if item.get("region") == region]
        retained.extend(regional[:limit])
    sort_articles(retained)
    return retained


def save_database(articles: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(
        json.dumps(articles, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def write_rss_feed(articles: list[dict[str, Any]]) -> None:
    """Write an RSS 2.0 feed with region and topic categories."""
    rss = ElementTree.Element("rss", {"version": "2.0"})
    channel = ElementTree.SubElement(rss, "channel")
    ElementTree.SubElement(channel, "title").text = "CS & AI Education Articles"
    ElementTree.SubElement(channel, "link").text = f"{SITE_URL}/"
    ElementTree.SubElement(channel, "description").text = (
        "Recent computer science and AI education articles grouped by region."
    )
    ElementTree.SubElement(channel, "language").text = "en"
    ElementTree.SubElement(channel, "lastBuildDate").text = format_datetime(
        datetime.now(timezone.utc)
    )

    for article in articles:
        item = ElementTree.SubElement(channel, "item")
        ElementTree.SubElement(item, "title").text = article.get("title", "")
        ElementTree.SubElement(item, "link").text = article.get("url", "")
        ElementTree.SubElement(item, "guid", {"isPermaLink": "false"}).text = (
            article.get("url", "")
        )
        ElementTree.SubElement(item, "description").text = (
            article.get("summary") or article.get("description", "")
        )
        categories = [
            article.get("region", "Global"),
            article.get("content_type", "Web article"),
            *article.get("categories", []),
        ]
        for category in dict.fromkeys(categories):
            ElementTree.SubElement(item, "category").text = category
        published = article.get("published", "")
        if published:
            try:
                published_date = datetime.fromisoformat(published).replace(
                    tzinfo=timezone.utc
                )
                ElementTree.SubElement(item, "pubDate").text = format_datetime(
                    published_date
                )
            except ValueError:
                logging.warning(
                    "Invalid published date for RSS article %r.", article.get("title")
                )

    ElementTree.ElementTree(rss).write(
        RSS_FILE, encoding="utf-8", xml_declaration=True
    )
    logging.info("RSS feed generated: %s", RSS_FILE)


def main(digest_only: bool = False, summaries_only: bool = False) -> None:
    if GENERATE_SUMMARIES and not GEMINI_API_KEY:
        raise RuntimeError(
            "Summary generation was requested, but GEMINI_API_KEY is not configured."
        )
    if GENERATE_OPENAI_DIGEST and not OPENAI_API_KEY:
        raise RuntimeError(
            "OpenAI digest generation was requested, but OPENAI_API_KEY is not configured."
        )
    if digest_only and summaries_only:
        raise ValueError("Digest-only and summaries-only modes cannot be combined.")
    if digest_only:
        if not OPENAI_API_KEY:
            raise RuntimeError(
                "OpenAI digest generation was requested, but OPENAI_API_KEY is not configured."
            )
        save_openai_digest(generate_openai_digest())
        logging.info("OpenAI education digest saved without running article collection.")
        return

    if summaries_only:
        if not GENERATE_SUMMARIES:
            raise RuntimeError(
                "Summaries-only mode requires GENERATE_SUMMARIES=true."
            )
        retained = apply_article_quotas(list(load_database().values()))
        summary_candidates = prepare_summary_scope(retained)
        processed = generate_missing_summaries(summary_candidates)
        for article in retained:
            article["collected_at"] = TODAY.isoformat()
        save_database(retained)
        write_rss_feed(retained)
        logging.info(
            "Finished Gemini gist update: %d summaries generated, %d summaries available.",
            processed,
            sum(bool(article.get("summary")) for article in retained),
        )
        return

    database = load_database()
    discovered = discover_articles() + discover_research_papers()
    for article in discovered:
        key = clean_url(article["url"])
        if key in database:
            old = database[key]
            old["categories"] = article["categories"]
            if should_update_location(old, article):
                old["region"] = article["region"]
                old["country"] = article.get("country", "")
                old["location_basis"] = article.get("location_basis", "unknown")
                old["publisher_url"] = article.get(
                    "publisher_url", old.get("publisher_url", "")
                )
            old["source"] = article["source"]
            old["content_type"] = article["content_type"]
            if not old.get("published") and article.get("published"):
                old["published"] = article["published"]
                old["year"] = article["year"]
            if article.get("description"):
                old["description"] = article["description"]
            if article.get("affiliations"):
                old["affiliations"] = article["affiliations"]
        else:
            article["first_seen"] = TODAY.isoformat()
            database[key] = article

    retained = []
    for article in database.values():
        article["categories"] = classify_topics(
            article.get("title", ""), article.get("description", "")
        )
        article.pop("score", None)
        if not article["categories"]:
            continue
        age = age_in_days(article.get("published", ""))
        if age is None or age <= OLDER_ARTICLE_LIMIT_DAYS:
            retained.append(article)
    sort_articles(retained)
    retained = apply_article_quotas(retained)
    summary_candidates = prepare_summary_scope(retained)

    processed = 0
    if GENERATE_SUMMARIES:
        processed = generate_missing_summaries(summary_candidates)

    for article in retained:
        article["collected_at"] = TODAY.isoformat()
    save_database(retained)
    write_rss_feed(retained)
    if GENERATE_OPENAI_DIGEST:
        save_openai_digest(generate_openai_digest())
    summary_count = sum(bool(article.get("summary")) for article in retained)
    logging.info(
        "Finished: %d articles, %d summaries generated this run, %d summaries available.",
        len(retained), processed, summary_count,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--digest-only",
        action="store_true",
        help="Generate the OpenAI education digest without collecting articles or rewriting the RSS feed.",
    )
    parser.add_argument(
        "--summaries-only",
        action="store_true",
        help="Generate eligible article gists without running article discovery.",
    )
    args = parser.parse_args()
    main(digest_only=args.digest_only, summaries_only=args.summaries_only)
