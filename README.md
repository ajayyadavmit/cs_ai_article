# Github Page Template: Article Collection
## This template can be used for other domains such as finance, arts etc.. to track article, news, blogs on their domain. 

# Publish with GitHub Pages
To publish the website, enable GitHub Pages for the repository using the `main` branch and root folder.

# Adapting the template to another subject
change the Search_queries, Topic_keywords, and region in `scripts/collect_articles.py` to adapt the template to a different subject. 

1. Replace `SEARCH_QUERIES` with common topic searches.
2. Change `TOPIC_KEYWORDS` to represent the new subject's categories.
3. Update `COUNTRY_NAMES` in the collector and `countryNames` in the browser if different country labels are needed. Discovery should remain based on the common searches.
4. Update the site copy in `header.html`, `footer.html`, and `index.html`.
5. Adjust `SITE_URL` for the deployment URL.

The front end is data-driven: article cards and gist text are never written into `index.html`.


# project as a data-driven template.

* Separated presentation from collection: index.html, styles.css, and app.js render data; header.html and footer.html load as separate fragments. The Python collector no longer generates or edits the page.
* Added four region tabs, scoped search, article-type labels, collection dates, and gist controls that appear only when a summary exists.
- Updated collect_articles.py to gather web articles through Google News RSS and research records through Crossref, assign regions, write JSON and RSS, and make Gemini summaries opt-in. Summaries are limited to the newest two articles per region.
- Added feed.xml and updated the workflow to stage only the article data and feed—not the manually maintained templates—in cs-education-digest.yml.


## Workflow Github

Article collection is already automatic when you manually run the workflow—you don’t need to select a separate option.

In GitHub, go to **Actions → Collect education articles → Run workflow**. Leave both optional inputs unchecked to collect articles and update the RSS feed only. Select **Generate an OpenAI web-search education digest with source links** to refresh the AI Education Digest tab. Add the `OPENAI_API_KEY` repository secret first; the key is used only by the manual digest job. Select **Use Gemini for short summaries** only if you also want the separate article gists.



## Architecture

```text
                  Scheduled Job or Manual Workflow
                                  |
                                  v
                    scripts/collect_articles.py
                    - Search Google News RSS and Crossref
                    - Score and region-tag results
                    - Optional Gemini gists
                    - Write article data and RSS
                    - Optional OpenAI web-search education digest
                         /                  \
                        v                    v
             data/articles.json          feed.xml
                      |
                      v
           data/ai_education_digest.json (optional)
                        \                    /
                         \                  /
                          v                v
                index.html + assets/js/app.js
                    |                 |
            header.html         footer.html
                    \                 /
                     assets/css/styles.css
                              |
                              v
                    GitHub Pages website
```

### File responsibilities

| File/folder | Responsibility | Changed by Actions? |
|---|---|---|
| `scripts/collect_articles.py` | Search Google News and Crossref, relevance scoring, region/type labels, optional Gemini summaries, JSON and RSS output | No |
| `data/articles.json` | Collected article records consumed by the website | **Yes** |
| `data/ai_education_digest.json` | Optional OpenAI web-search education digest and citations | Yes, with manual run |
| `feed.xml` | Public RSS 2.0 feed generated | **Yes** |
| `index.html` |  page structure and accessible tabs/search controls | **No** |
| `header.html` | Reusable header fragment loaded by JavaScript | **No** |
| `footer.html` | Reusable footer fragment loaded by JavaScript | **No** |
| `assets/css/styles.css` | Hand-maintained layout, responsive styling, and visual design | **No** |
| `assets/js/app.js` | Loads fragments and JSON, builds cards, tabs, search, sharing, and gist UI | **No** |
| `.github/workflows/cs-education-digest.yml` | Schedule, optional summary/digest inputs, dependency setup, and allow-listed data commits | Workflow definition |

The workflow has a collection job that publishes `data/articles.json` and `feed.xml` before separate optional AI jobs start. Gemini summaries are committed separately from the OpenAI web-search digest. An AI failure therefore cannot block publication of the collected articles. 

## Article collection settings

Edit the clearly marked settings near the top of [`scripts/collect_articles.py`](scripts/collect_articles.py):

| Setting | Purpose |
|---|---|
| `GEMINI_MODEL` | Gemini model name; may also be overridden with the `GEMINI_MODEL` environment variable. |
| `GENERATE_SUMMARIES` | Defaults to `false`; the workflow's manual-run checkbox enables it for that run only. |
| `SUMMARY_AUDIENCE` | Audience/topic phrase included in the optional Gemini gist prompt; override through the environment when adapting the template. |
| `MAX_GLOBAL_ARTICLES` | Maximum number of Global articles retained. Default: 40. |
| `REGIONAL_ARTICLE_TARGET` | Maximum number of Regional articles retained per tab.  |
| `OLDER_ARTICLE_LIMIT_DAYS` | Older items are retained only up to this age. |
| `MAX_SUMMARIES_PER_REGION` | Maximum number of newest records eligible for gist summaries in each  Region. Default: 2. |
| `OPENAI_DIGEST_MODEL` | OpenAI model used for the optional web-search education digest. Default: `gpt-4.1-mini`. |
| `GENERATE_OPENAI_DIGEST` | Defaults to `false`; explicitly enables generation of the separate OpenAI education digest. |
| `OPENAI_DIGEST_MAX_WORDS` | Maximum word count for the digest body. Source URLs are stored separately and do not count toward this limit. Default: 500. |
| `MAX_ARTICLE_TEXT_CHARS` | Upper bound on publisher text sent to Gemini. Default: 3,500 characters. |
| `SECONDS_BETWEEN_SEARCH_CALLS` | Delay between Crossref API queries. |
| `SECONDS_BETWEEN_GEMINI_CALLS` | Delay between summary requests. |
| `SITE_URL` | Base site URL included in the RSS channel; defaults to this repository's GitHub Pages URL. Override with the `SITE_URL` environment variable for a custom domain. |
| `SEARCH_QUERIES` | The shared subject searches sent to Google News RSS and Crossref. |
| `TOPIC_KEYWORDS` | Relevance scoring and topic labels; these are not search queries. |
| `REGIONS` | Region labels used when selecting the newest summary-eligible records. |

### Article collection and locations

The same `SEARCH_QUERIES` are used for every search. Google News runs them through US-English and India-English editions. 
---
 The Nepal  searches use a different  threshold . News searches look back up to 365 days; relevant older results are retained. Crossref uses the common queries for scholarly publication metadata and checks author affiliations when available, requesting up to 25 records per query.

Location is an approximate signal for where computer-science education work is happening, not a verified geographic fact. The collector uses explicit country names, relevant place/institution names, recognized publication domains (including `.in`, `.np`, `.com.np`, `.us` and selected known local publishers).

Google News RSS and Crossref article collection run without an AI key. Optional article gists use Gemini and require `GEMINI_API_KEY`; the optional education digest uses OpenAI web search and requires `OPENAI_API_KEY`. 

### Common questions

- **Is an AI model used to find articles?** Not for `data/articles.json`: Google News RSS finds news and publication links, and Crossref finds scholarly publication metadata. 
- **What is Crossref?** It is a public scholarly-publication metadata service. It supplies details such as paper titles, authors, dates, abstracts, and DOI links.
- **What appears in Global?** Articles without a strong location signal, or with conflicting regional-edition hints, remain in Global. If a country can be detected, it appears as a label on the Global card.

## Optional Gemini summaries and OpenAI education digest

The scheduled run only collects articles and updates the RSS feed. The AI jobs run only when selected in a manual workflow dispatch. The Gemini key is only needed if you also want the separate article gists.

Only the newest two articles per region are summary-eligible (up to eight articles total). Gists request 35–55 words, send at most 3,500 source characters, and cap generated output at 150 tokens. 

Article collection does not require an AI key. The collection job commits the article JSON and RSS before the optional AI jobs start. Gists and the OpenAI digest each run in their own job, so one feature failing does not prevent the collection or the other feature from being committed.

The **AI Education Digest** tab displays an optional education research scan generated by OpenAI's Responses API with its web-search tool. The app displays the digest as readable sections and displays citation links returned by the API separately. The digest is separate from article collection, capped at 500 words, and saved with its source list to `data/ai_education_digest.json`. 

To generate or refresh the digest manually:

1. In GitHub, open **Settings → Secrets and variables → Actions → New repository secret**. Set the name to `OPENAI_API_KEY` and the value to your OpenAI API key. Never put the key in frontend code, a committed file, or a GitHub Actions variable.
2. Open **Actions → Collect education articles → Run workflow**.
3. Check **Generate an OpenAI web-search education digest with source links**. Leave **Use Gemini for short summaries** unchecked unless you separately want Gemini gists.
4. Start the workflow. Article collection runs first; the OpenAI job runs only because you selected it, then commits a successful digest to `data/ai_education_digest.json`.

For a local digest-only test, set `OPENAI_API_KEY` in your local terminal environment and run:

```sh
python scripts/collect_articles.py --digest-only
```

This makes one OpenAI request and writes only `data/ai_education_digest.json`; it does not collect articles or rewrite `data/articles.json` or `feed.xml`. Do not paste your API key into chat or commit it to the repository. To make the digest part of the website, serve the site locally over HTTP and refresh the page.

## Website and RSS feed

The RSS 2.0 feed is published at [`feed.xml`](feed.xml). The collector generates it from the same final article records that it writes to [`data/articles.json`](data/articles.json).

### How the RSS feed is generated

When `scripts/collect_articles.py` runs, it follows this sequence:

1. Load and normalize existing records from `data/articles.json`.
2. Discover new Google News RSS and Crossref records, then merge them with existing records by cleaned article URL.
3. Keep records within `OLDER_ARTICLE_LIMIT_DAYS`, sort newest-first, and apply the configured caps: up to 40 Global records and up to `REGIONAL_ARTICLE_TARGET` records for each USA, India, and Nepal region.
4. Optionally generate summaries if explicitly enabled. Summaries are off by default and are not needed to create the RSS feed.
5. Add the collection date, write the retained records to `data/articles.json`, then pass that same in-memory list to `write_rss_feed()` to create/replace `feed.xml`.

The RSS writer creates a standard RSS 2.0 `<channel>` and one `<item>` for each retained article. Each item contains:

| RSS element | Value |
|---|---|
| `<title>` | Article or paper title |
| `<link>` and `<guid>` | Article URL; the GUID is marked as not necessarily a permalink |
| `<description>` | Generated summary when present, otherwise the source description |
| `<category>` | Region, content type, and topic categories (duplicate category labels are omitted) |
| `<pubDate>` | Publication date when it can be parsed |

These details are written by `write_rss_feed()` in `scripts/collect_articles.py`. `SITE_URL` controls the channel's site link. The output path is the repository's root `feed.xml`.

To refresh the feed locally, run the collector from the repository root:

```sh
python scripts/collect_articles.py
```

This requires the collector's Python dependencies and internet access to Google News RSS and Crossref, but not a Gemini API key. After a successful run, review both `data/articles.json` and `feed.xml`. To preview the site and feed locally, start the HTTP server and open `http://localhost:8000` and `http://localhost:8000/feed.xml`.

GitHub Actions runs the collector on its daily schedule or when manually started. If the generated JSON or RSS changed, the workflow commits and pushes only `data/articles.json` and `feed.xml`; GitHub Pages then serves the updated `feed.xml`. The public feed URL is [`https://ajayyadavmit.github.io/cs_ai_article/feed.xml`](https://ajayyadavmit.github.io/cs_ai_article/feed.xml).

### Run the website locally

From the repository root, start a local static web server:

```sh
python3 -m http.server 8000
```

Open [http://localhost:8000](http://localhost:8000) in a browser. Use HTTP rather than opening `index.html` as a `file://` URL because the page fetches its fragments and article JSON.

### Run article collection locally

From the repository root, install the Python dependencies and run the collector:

The collector uses those packages to fetch Google News RSS and Crossref results and parse their metadata. 

```sh
python3 --version
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install feedparser requests beautifulsoup4 trafilatura
python scripts/collect_articles.py
python3.14 -m http.server 8000
```

This performs live requests to Google News RSS and Crossref, then updates `data/articles.json` and `feed.xml`. A Gemini API key is not needed for collection. Gemini summaries are off by default; only set `GENERATE_SUMMARIES=true` and provide `GEMINI_API_KEY` if you explicitly want summaries.


### Quick visual customization

The main colors and page surfaces are CSS custom properties at the top of [`assets/css/styles.css`](assets/css/styles.css), inside `:root`. Change these to adjust the theme without editing every component:

| CSS variable | Controls |
|---|---|
| `--page` | Page background |
| `--surface` | Cards and panels |
| `--ink` | Main text |
| `--muted` | Secondary text |
| `--line` | Borders |
| `--green`, `--green-dark`, `--green-soft` | Main accent and its shades |
| `--blue-soft` | Region badge background |
| `--shadow` | Panel and card shadow |

Layout and component rules are grouped by page area in the same stylesheet (header, intro, collection, tabs, cards, and footer). Mobile adjustments are in the `max-width: 640px` media query at the end.

## Data record

| Field | Meaning |
|---|---|
| `title`, `url` | Article title and resolved publisher URL |
| `rss_url` | Original Google News RSS URL used to retrieve the item |
| `publisher`, `author` | Publisher and author, where available |
| `published`, `year`, `first_seen`, `collected_at` | Publication date, year, first discovery date, and latest collection run date |
| `description` | Short source description from the feed |
| `score`, `categories` | Phrase-based relevance score and topic labels |
| `region` | `Global`, `USA`, `India`, or `Nepal` |
| `source`, `content_type` | Discovery source (`Google News` or `Crossref`) and UI type label |
| `summary`, `summary_status` | Optional gist and its status (`pending`, `ok`, `error`, or `not_requested`) |
| `summary_error`, `summarised_at` | Diagnostic and timestamp fields when a summary was attempted |

The collector does not persist full publisher article text.

# Test Dependencies and workflow

Install dependencies from `requirements.txt` with `python3 -m pip install -r requirements.txt`. The daily workflow runs article collection at 00:15 UTC. Manual runs can independently opt in to the gist-summary job and the OpenAI education digest job. The workflow commits only generated data and RSS files, preserving all manually maintained templates.

`tests/test_collect_articles.py` contains automated checks for collector behavior, such as region classification, summary eligibility, RSS output, digest parsing, and error handling. Tests use sample data and mocked external calls, so they do not need API keys or make real AI requests.

Run Test  with:

```sh
python3 -m unittest discover -s tests -v
```

 Tests help catch regressions but cannot guarantee that every live website or external API will always work.


