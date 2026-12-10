import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from scripts import collect_articles


class RegionClassificationTests(unittest.TestCase):
    def test_explicit_country_names_assign_expected_region(self):
        self.assertEqual(collect_articles.infer_region("A coding study in India"), "India")
        self.assertEqual(collect_articles.infer_region("Schools in Nepal"), "Nepal")
        self.assertEqual(collect_articles.infer_region("Schools in the United States"), "USA")
        self.assertEqual(collect_articles.infer_region("A coding study in Philadelphia"), "USA")

    def test_non_local_story_defaults_to_global(self):
        self.assertEqual(collect_articles.infer_region("A global learning experiment"), "Global")

    def test_country_is_detected_for_global_location_label(self):
        self.assertEqual(collect_articles.infer_country("A study published in Syria"), "Syria")
        self.assertEqual(collect_articles.infer_country("A Canadian classroom AI study"), "")

    def test_domain_and_search_edition_are_location_hints(self):
        self.assertEqual(
            collect_articles.infer_region(
                "Computer science education research",
                publisher_url="https://example.in/article",
            ),
            "India",
        )
        self.assertEqual(
            collect_articles.infer_region(
                "Computer science education research",
                publisher_url="https://example.com.np/article",
            ),
            "Nepal",
        )
        self.assertEqual(
            collect_articles.infer_region(
                "Computer science education research",
                publisher_url="https://example.com/article",
            ),
            "Global",
        )
        self.assertEqual(
            collect_articles.infer_region(
                "Computer science education research",
                edition_country="India",
            ),
            "India",
        )
        self.assertEqual(
            collect_articles.infer_region(
                "Computer science education research in the United States",
                publisher_url="https://example.in/article",
            ),
            "USA",
        )

    def test_relevant_financial_education_is_classified(self):
        finance_topics = {
            "Financial Literacy Education": ["financial literacy education"]
        }
        with patch.object(collect_articles, "TOPIC_KEYWORDS", finance_topics):
            categories = collect_articles.classify_topics(
                "Financial literacy education in schools",
                "Students learn budgeting and saving.",
            )

        self.assertIn("Financial Literacy Education", categories)
        self.assertTrue(collect_articles.passes_news_filters(categories, 30))

    def test_unrelated_classroom_research_is_rejected(self):
        finance_topics = {
            "Financial Literacy Education": ["financial literacy education"]
        }
        with patch.object(collect_articles, "TOPIC_KEYWORDS", finance_topics):
            categories = collect_articles.classify_topics(
                "A classroom activity about chemical reactions",
                "The study examines teaching and student learning.",
            )

        self.assertEqual(categories, [])
        self.assertFalse(collect_articles.passes_news_filters(categories, 30))

    def test_topic_matches_still_obey_article_age_limit(self):
        finance_topics = {
            "Financial Literacy Education": ["financial education"]
        }
        with patch.object(collect_articles, "TOPIC_KEYWORDS", finance_topics):
            categories = collect_articles.classify_topics(
                "Financial education curriculum for school students"
            )

        self.assertTrue(collect_articles.passes_news_filters(categories, 30))
        self.assertFalse(collect_articles.passes_news_filters(categories, 500))


class SummaryScopeTests(unittest.TestCase):
    def test_newest_configured_count_per_region_remains_summary_eligible(self):
        article_count = collect_articles.MAX_SUMMARIES_PER_REGION + 3
        articles = [
            {
                "url": f"https://example.org/{region}/{day}",
                "region": region,
                "published": (date(2026, 1, 1) + timedelta(days=day)).isoformat(),
                "summary": "Existing gist",
                "summary_status": "ok",
            }
            for region in collect_articles.REGIONS
            for day in range(article_count)
        ]

        eligible = collect_articles.prepare_summary_scope(articles)

        self.assertEqual(
            len(eligible),
            len(collect_articles.REGIONS) * collect_articles.MAX_SUMMARIES_PER_REGION,
        )
        for region in collect_articles.REGIONS:
            dates = sorted(
                a["published"] for a in eligible if a["region"] == region
            )
            self.assertEqual(
                dates,
                [
                    (
                        date(2026, 1, 1)
                        + timedelta(days=day)
                    ).isoformat()
                    for day in range(
                        article_count - collect_articles.MAX_SUMMARIES_PER_REGION,
                        article_count,
                    )
                ],
            )
        eligible_urls = {article["url"] for article in eligible}
        excluded = [article for article in articles if article["url"] not in eligible_urls]
        self.assertTrue(all(not a["summary"] for a in excluded))
        self.assertTrue(all(a["summary_status"] == "not_requested" for a in excluded))

    def test_article_text_fetch_failure_does_not_stop_remaining_summaries(self):
        articles = [
            {"url": "https://example.org/1", "title": "First", "summary": ""},
            {"url": "https://example.org/2", "title": "Second", "summary": ""},
        ]
        with (
            patch.object(
                collect_articles,
                "fetch_article_text",
                side_effect=[RuntimeError("publisher unavailable"), "Article text " * 10],
            ),
            patch.object(collect_articles, "generate_gist", return_value="Short gist"),
            patch.object(collect_articles.time, "sleep"),
        ):
            processed = collect_articles.generate_missing_summaries(articles)

        self.assertEqual(processed, 2)
        self.assertEqual(articles[0]["summary_status"], "error")
        self.assertEqual(articles[0]["summary"], "")
        self.assertEqual(articles[1]["summary"], "Short gist")


class ArticleQuotaTests(unittest.TestCase):
    def test_global_and_regional_article_limits(self):
        articles = []
        for region, count in (("Global", 45), ("USA", 20), ("India", 18), ("Nepal", 16)):
            articles.extend({
                "url": f"https://example.org/{region}/{index}",
                "region": region,
                "published": f"2026-03-{index:02d}",
            } for index in range(1, count + 1))

        retained = collect_articles.apply_article_quotas(articles)

        self.assertEqual(sum(a["region"] == "Global" for a in retained), 40)
        self.assertEqual(sum(a["region"] == "USA" for a in retained), 15)
        self.assertEqual(sum(a["region"] == "India" for a in retained), 15)
        self.assertEqual(sum(a["region"] == "Nepal" for a in retained), 15)


class FeedTests(unittest.TestCase):
    def test_rss_contains_article_region_and_category(self):
        articles = [{
            "title": "Teaching Python in Nepal",
            "url": "https://example.org/python-nepal",
            "published": "2026-03-20",
            "description": "A classroom guide",
            "summary": "",
            "region": "Nepal",
            "content_type": "Research paper",
            "categories": ["CS Education"],
        }]
        with tempfile.TemporaryDirectory() as directory:
            feed_path = Path(directory) / "feed.xml"
            with patch.object(collect_articles, "RSS_FILE", feed_path):
                collect_articles.write_rss_feed(articles)
            root = ET.parse(feed_path).getroot()

        item = root.find("./channel/item")
        self.assertIsNotNone(item)
        self.assertEqual(item.findtext("title"), "Teaching Python in Nepal")
        self.assertEqual(item.findtext("description"), "A classroom guide")
        self.assertEqual(
            [node.text for node in item.findall("category")],
            ["Nepal", "Research paper", "CS Education"],
        )


class CrossrefTests(unittest.TestCase):
    def test_crossref_record_has_date_region_and_research_type(self):
        class Text:
            def __init__(self, value, *_args, **_kwargs):
                self.value = value

            def get_text(self, *_args, **_kwargs):
                return self.value

        fake_bs4 = SimpleNamespace(BeautifulSoup=Text)
        record = {
            "title": ["Financial education research in India"],
            "abstract": "This study examines financial literacy education in schools.",
            "DOI": "10.1234/example",
            "URL": "https://doi.org/10.1234/example",
            "published": {"date-parts": [[2026, 4]]},
            "author": [{"given": "Asha", "family": "Rao"}],
            "container-title": ["Journal of Computing Education"],
        }
        finance_topics = {"Financial Literacy Education": ["financial education"]}
        with (
            patch.dict("sys.modules", {"bs4": fake_bs4}),
            patch.object(collect_articles, "TOPIC_KEYWORDS", finance_topics),
        ):
            article = collect_articles.parse_crossref_item(record)

        self.assertIsNotNone(article)
        self.assertEqual(article["published"], "2026-04-01")
        self.assertEqual(article["region"], "India")
        self.assertEqual(article["content_type"], "Research paper")
        self.assertEqual(article["author"], "Asha Rao")

    def test_crossref_affiliation_can_assign_a_local_region(self):
        class Text:
            def __init__(self, value, *_args, **_kwargs):
                self.value = value

            def get_text(self, *_args, **_kwargs):
                return self.value

        fake_bs4 = SimpleNamespace(BeautifulSoup=Text)
        record = {
            "title": ["Financial literacy education study"],
            "abstract": "A study of classroom financial education.",
            "DOI": "10.1234/nepal",
            "URL": "https://doi.org/10.1234/nepal",
            "published": {"date-parts": [[2026, 4]]},
            "author": [{
                "given": "Sita",
                "family": "Sharma",
                "affiliation": [{"name": "Tribhuvan University, Kathmandu, Nepal"}],
            }],
            "container-title": ["Computing Education Research"],
        }
        finance_topics = {
            "Financial Literacy Education": ["financial literacy education"]
        }
        with (
            patch.dict("sys.modules", {"bs4": fake_bs4}),
            patch.object(collect_articles, "TOPIC_KEYWORDS", finance_topics),
        ):
            article = collect_articles.parse_crossref_item(record)

        self.assertIsNotNone(article)
        self.assertEqual(article["region"], "Nepal")
        self.assertEqual(article["location_basis"], "article text")


class OpenAIDigestTests(unittest.TestCase):
    def test_digest_caps_words_and_extracts_unique_citation_urls(self):
        response = {
            "output": [{
                "type": "message",
                "content": [{
                    "type": "output_text",
                    "text": " ".join(f"word{index}" for index in range(510)),
                    "annotations": [
                        {
                            "type": "url_citation",
                            "title": "Research article",
                            "url": "https://example.org/research?utm_source=openai",
                        },
                        {
                            "type": "url_citation",
                            "title": "Research article",
                            "url": "https://example.org/research?utm_source=openai",
                        },
                    ],
                }],
            }],
        }

        digest = collect_articles.parse_openai_digest_response(response)

        self.assertEqual(len(digest["text"].split()), 500)
        self.assertEqual(len(digest["sources"]), 1)
        self.assertEqual(digest["sources"][0]["url"], "https://example.org/research")

    def test_digest_requires_cited_sources(self):
        response = {
            "output": [{
                "type": "message",
                "content": [{"type": "output_text", "text": "Recent research insights."}],
            }],
        }

        with self.assertRaisesRegex(RuntimeError, "no cited web search"):
            collect_articles.parse_openai_digest_response(response)

    def test_digest_preserves_markdown_sections(self):
        response = {
            "output": [{
                "type": "message",
                "content": [{
                    "type": "output_text",
                    "text": "Overview.\n\n### Recent trends\n\nA useful finding.",
                    "annotations": [{
                        "type": "url_citation",
                        "title": "Source",
                        "url": "https://example.org/research",
                    }],
                }],
            }],
        }

        digest = collect_articles.parse_openai_digest_response(response)

        self.assertEqual(
            digest["text"],
            "Overview.\n\n### Recent trends\n\nA useful finding.",
        )

    def test_digest_uses_openai_responses_web_search(self):
        api_response = SimpleNamespace(
            status_code=200,
            raise_for_status=lambda: None,
            json=lambda: {
                "output": [{
                    "type": "message",
                    "content": [{
                        "type": "output_text",
                        "text": "A research summary.",
                        "annotations": [{
                            "type": "url_citation",
                            "title": "Source",
                            "url": "https://example.org/research",
                        }],
                    }],
                }],
            },
        )
        def post(url, headers, json, timeout):
            self.assertEqual(url, "https://api.openai.com/v1/responses")
            self.assertEqual(headers["Authorization"], "Bearer test-key")
            self.assertEqual(json["model"], collect_articles.OPENAI_DIGEST_MODEL)
            self.assertEqual(json["tools"], [{"type": "web_search"}])
            self.assertEqual(timeout, 320)
            return api_response

        http_session = SimpleNamespace(post=post)
        with (
            patch.object(collect_articles, "OPENAI_API_KEY", "test-key"),
            patch.object(collect_articles, "get_session", return_value=http_session),
        ):
            digest = collect_articles.generate_openai_digest()

        self.assertEqual(digest["text"], "A research summary.")
        self.assertEqual(digest["sources"][0]["url"], "https://example.org/research")


class GeminiGistClientLifecycleTests(unittest.TestCase):
    def make_google_module(self, request_error=None):
        client = SimpleNamespace(closed=False)

        def generate_content(**_kwargs):
            if client.closed:
                raise AssertionError("Gemini client closed before request completed.")
            if request_error:
                raise request_error
            return SimpleNamespace(text="A short, useful gist.")

        client.models = SimpleNamespace(generate_content=generate_content)
        client.close = lambda: setattr(client, "closed", True)
        google_module = ModuleType("google")
        google_module.genai = SimpleNamespace(Client=lambda **_kwargs: client)
        return google_module, client

    def test_gist_closes_the_client_after_success(self):
        google_module, client = self.make_google_module()
        with (
            patch.dict("sys.modules", {"google": google_module}),
            patch.object(collect_articles, "GEMINI_API_KEY", "test-key"),
        ):
            gist = collect_articles.generate_gist(
                {"title": "AI in education"},
                "A sufficiently long source text. " * 5,
            )

        self.assertEqual(gist, "A short, useful gist.")
        self.assertTrue(client.closed)

    def test_gist_closes_the_client_when_request_fails(self):
        google_module, client = self.make_google_module(
            request_error=RuntimeError("request failed")
        )
        with (
            patch.dict("sys.modules", {"google": google_module}),
            patch.object(collect_articles, "GEMINI_API_KEY", "test-key"),
        ):
            with self.assertRaisesRegex(RuntimeError, "request failed"):
                collect_articles.generate_gist(
                    {"title": "AI in education"},
                    "A sufficiently long source text. " * 5,
                )

        self.assertTrue(client.closed)


class MainModeTests(unittest.TestCase):
    def test_digest_only_writes_digest_without_running_collection(self):
        digest = {"text": "Research summary", "sources": []}
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory) / "data"
            with (
                patch.object(collect_articles, "DATA_DIR", data_dir),
                patch.object(collect_articles, "DATA_FILE", data_dir / "articles.json"),
                patch.object(collect_articles, "RSS_FILE", Path(directory) / "feed.xml"),
                patch.object(collect_articles, "OPENAI_API_KEY", "test-key"),
                patch.object(collect_articles, "GENERATE_SUMMARIES", False),
                patch.object(collect_articles, "GENERATE_OPENAI_DIGEST", False),
                patch.object(collect_articles, "generate_openai_digest", return_value=digest),
                patch.object(collect_articles, "load_database", side_effect=AssertionError),
                patch.object(collect_articles, "discover_articles", side_effect=AssertionError),
                patch.object(
                    collect_articles, "discover_research_papers", side_effect=AssertionError
                ),
            ):
                collect_articles.main(digest_only=True)

            self.assertEqual(
                json.loads(
                    (data_dir / "ai_education_digest.json").read_text(encoding="utf-8")
                ),
                digest,
            )
            self.assertFalse((data_dir / "articles.json").exists())
            self.assertFalse((Path(directory) / "feed.xml").exists())

    def test_digest_only_requires_an_api_key(self):
        with (
            patch.object(collect_articles, "OPENAI_API_KEY", ""),
            patch.object(collect_articles, "GENERATE_SUMMARIES", False),
            patch.object(collect_articles, "GENERATE_OPENAI_DIGEST", False),
        ):
            with self.assertRaisesRegex(RuntimeError, "OPENAI_API_KEY"):
                collect_articles.main(digest_only=True)

    def test_summaries_only_skips_article_discovery(self):
        record = {
            "title": "Computer science education research",
            "url": "https://example.org/article",
            "region": "Global",
            "published": "2026-04-01",
            "summary": "",
        }
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory) / "data"
            data_dir.mkdir()
            data_file = data_dir / "articles.json"
            data_file.write_text(json.dumps([record]), encoding="utf-8")
            rss_file = Path(directory) / "feed.xml"
            with (
                patch.object(collect_articles, "DATA_DIR", data_dir),
                patch.object(collect_articles, "DATA_FILE", data_file),
                patch.object(collect_articles, "RSS_FILE", rss_file),
                patch.object(collect_articles, "GEMINI_API_KEY", "test-key"),
                patch.object(collect_articles, "GENERATE_SUMMARIES", True),
                patch.object(collect_articles, "GENERATE_OPENAI_DIGEST", False),
                patch.object(collect_articles, "generate_missing_summaries", return_value=0),
                patch.object(collect_articles, "discover_articles", side_effect=AssertionError),
                patch.object(
                    collect_articles, "discover_research_papers", side_effect=AssertionError
                ),
            ):
                collect_articles.main(summaries_only=True)

            self.assertTrue(rss_file.exists())
            self.assertEqual(len(json.loads(data_file.read_text(encoding="utf-8"))), 1)


class DatabaseTests(unittest.TestCase):
    def test_existing_records_receive_region_and_stale_error_summaries_are_cleared(self):
        records = [{
            "title": "AI classroom research in India",
            "url": "https://example.org/article",
            "summary": "Summary generation failed: an old error",
        }]
        with tempfile.TemporaryDirectory() as directory:
            data_file = Path(directory) / "articles.json"
            data_file.write_text(json.dumps(records), encoding="utf-8")
            with (
                patch.object(collect_articles, "DATA_FILE", data_file),
                patch.object(collect_articles, "DATA_DIR", Path(directory)),
            ):
                loaded = collect_articles.load_database()

        article = loaded["https://example.org/article"]
        self.assertEqual(article["region"], "India")
        self.assertEqual(article["summary"], "")
        self.assertEqual(article["summary_status"], "error")


if __name__ == "__main__":
    unittest.main()
