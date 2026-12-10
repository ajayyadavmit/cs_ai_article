# Github Page Template: Article Collection
## This template can be used for other domains such as finance, arts etc.. to collect article. 

# Publish with GitHub Pages
To publish the website, enable GitHub Pages for the repository using the `main` branch and root folder.

# Data Driven Project Template : Adapting to another subject
Edit [`article_settings.toml`](article_settings.toml) to adapt the collector. Search queries are generated from `topic_keywords`; there is no separate `SEARCH_QUERIES` list.

1. Replace the categories and phrases under `[topic_keywords]`. They drive search, filtering, and article labels.
2. Update `[content]`, `[summary].prompt`, and `[digest].prompt` for the new audience and subject.
3. Adjust `[topic_search]` and `[collection]` to tune Nepal search breadth, article limits, lookback, and request pacing.
4. To change region labels, update `REGIONS` and country detection in the collector, the region configuration in `assets/js/app.js`, and the tabs in `index.html`.
5. Update site copy in `header.html`, `footer.html`, and `index.html`.
6. Set `[site].url` for the deployment URL. `SITE_URL` in the environment overrides this value.

The GitHub workflow does not need changes for topic or prompt edits. Keep API keys in GitHub Secrets or local environment variables, never in the TOML file.

The front end is `data-driven`.


## Workflow Github

Article collection is already automatic when you manually run the workflow—you don’t need to select a separate option.

In GitHub, go to **Actions → Collect education articles → Run workflow**. Leave both optional inputs unchecked to collect articles and update the RSS feed only. Select **Generate an OpenAI web-search education digest with source links** to refresh the AI Education Digest tab. Add the `OPENAI_API_KEY` repository secret first; the key is used only by the manual digest job. Select **Use Gemini for short summaries** only if you also want the separate article gists.



## Architecture
* Separated presentation from collection: index.html, styles.css, and app.js render data; header.html and footer.html load as separate fragments. The Python collector no longer generates or edits the page.
* Added four region tabs, scoped search, article-type labels, collection dates, and gist controls that appear only when a summary exists.
- Updated collect_articles.py to gather web articles through Google News RSS and research records through Crossref, match topic phrases, assign regions, write JSON and RSS, and make Gemini summaries opt-in. Summary eligibility is configured in article_settings.toml.
- Added feed.xml and updated the workflow to stage only the article data and feed—not the manually maintained templates—in cs-education-digest.yml.

```text
                  Scheduled Job or Manual Workflow
                                  |
                                  v
                    scripts/collect_articles.py
                    - Search Google News RSS and Crossref
                    - Match configured topic phrases and region-tag results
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
| `article_settings.toml` | User-editable topics, prompts, model defaults, collection limits, and search settings | No |
| `scripts/collect_articles.py` | Search Google News and Crossref, topic matching, region/type labels, optional AI features, JSON and RSS output | No |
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

Edit [`article_settings.toml`](article_settings.toml) for persistent collector defaults. API keys and workflow feature flags remain environment-controlled.

| Setting | Purpose |
|---|---|
| `[topic_keywords]` | Category names and phrases used to generate searches, filter matches, and label articles. |
| `[summary].prompt` | Gemini gist prompt; supports `{audience}`, `{title}`, and `{source_text}`. |
| `[digest].prompt` | OpenAI web-search prompt; supports `{digest_subject}`. |
| `[content]` | Summary audience and digest subject. |
| `[models]` | Default Gemini and OpenAI model names. `GEMINI_MODEL` and `OPENAI_DIGEST_MODEL` environment variables override them. |
| `[collection]` | Article caps, lookback period, summary eligibility, text limit, and request delays. |
| `[topic_search].nepal_keywords_per_search` | Number of topic phrases combined per Nepal-qualified Google News query. |
| `[site].url` | Default RSS channel URL. The `SITE_URL` environment variable overrides it. |
| `GENERATE_SUMMARIES`, `GENERATE_OPENAI_DIGEST` | Workflow-controlled feature flags; both default to `false`. |
| `GEMINI_API_KEY`, `OPENAI_API_KEY` | API keys supplied through local environment variables or GitHub Secrets. Do not put keys in the TOML file. |

### Article collection and locations

Google News and Crossref searches are generated from the phrases under `[topic_keywords]`. Google News runs category searches through US-English and India-English editions, and runs additional Nepal-qualified queries in batches configured by `[topic_search].nepal_keywords_per_search`. The search lookback and retention limits are configured in `[collection]`.

Location is an approximate signal, not a verified geographic fact. The collector uses country names, place and institution names, and recognized publisher domains. Region labels are shared with the frontend; changing them requires coordinated updates to the collector, `assets/js/app.js`, and `index.html`.

Google News RSS and Crossref article collection run without an AI key. Optional article gists use Gemini and require `GEMINI_API_KEY`; the optional education digest uses OpenAI web search and requires `OPENAI_API_KEY`. 

### Common questions

- **Is an AI model used to find articles?** Not for `data/articles.json`: Google News RSS finds news and publication links, and Crossref finds scholarly publication metadata. 
- **What is Crossref?** It is a public scholarly-publication metadata service. It supplies details such as paper titles, authors, dates, abstracts, and DOI links.
- **What appears in Global?** Articles without a strong location signal, or with conflicting regional-edition hints, remain in Global. If a country can be detected, it appears as a label on the Global card.

## Optional Gemini summaries and OpenAI education digest

The scheduled run only collects articles and updates the RSS feed. The AI jobs run only when selected in a manual workflow dispatch. The Gemini key is only needed if you also want the separate article gists.

The newest four articles per region are summary-eligible (up to 16 total). The gist prompt in `article_settings.toml` aims for 200–355 words and sends at most 3,500 source characters. Output is currently capped at 220 tokens, which may truncate a gist before it reaches that word count; increase `[summary].max_output_tokens` if longer gists are needed.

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
| `categories` | Topic labels matched from the configured topic phrases |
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


