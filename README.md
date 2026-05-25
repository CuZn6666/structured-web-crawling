# Structured Web Crawling for gesundheitsinformation.de
- Beginner Practical<br>
- Winter Term 2025/26
- Tongxin Zhang(tongxin.zhang@stud.uni-heidelberg.de)
# Abstract
This project implements a structured web crawler for the  **gesundheitsinformation.de** Instead of storing **raw HTML**, the crawler extracts content into a normalized **PostgreSQL** database schema that supports direct, query-friendly analysis. The pipeline models the site around topics and pages, and decomposes each page into ordered sections as well as embedded resources such as links, images, and tables. In the current crawl, the database contains `53` topics and `965` pages, represented by `7,011` sections, `20,891` links, `1,099` images, and `143` tables. This structured representation enables downstream tasks such as topic-wise aggregation, coverage statistics, content auditing, and link analysis using standard SQL without manual post-processing. The crawler is implemented with Scrapy and follows a multi-stage workflow: seeding topic landing pages, optionally discovering additional internal URLs, and finally parsing article pages into structured entities. To improve robustness and reproducibility, the project applies URL normalization and includes consistency checks (e.g., foreign-key integrity between pages and extracted entities). The resulting dataset provides a solid foundation for exploring public health information at scale and can be extended towards incremental updates, richer metadata extraction, or integration into search and retrieval pipelines.
## Table of Contents
- 1 Motivation
- 2 Target Website (with snippets)
- 3 System Overview (Crawler Architecture)
- 4 Conceptual Model (ER Diagram)
- 5 Relational Schema
- 6 Crawling Results & Statistics
- 7 Data Examples & SQL Queries
- 8 Evaluation / Data Quality Checks
- 9 Limitations & Future Work
- 10 Conclusion
- 11（Additional Supplement）
- 12Tools and Reuse / License and Contact

## 1 Motivation
This project extracts **normalized entities** (topics, pages, sections, links, images, tables) from gesundheitsinformation.de and stores them in **PostgreSQL** so that analytics can be computed **directly in SQL** (instead of manual cleaning of raw HTML).

## 1.1 Why perform structured crawling, and what are its advantages compared to “saving raw HTML only”?
Web pages contain rich health information, but raw HTML is not query-friendly and typically requires custom parsing for every analysis task.  
Structured crawling provides:
- **Queryability**: run joins and aggregations (e.g., sections per page, internal vs. external links) with standard SQL.
- **Separation of concerns**: extraction is done once; downstream analyses reuse the normalized tables without re-parsing HTML.
- **Integrity & consistency**: explicit relationships (topic → page → section → link) enable sanity checks and reproducible results.
- **Extensibility**: the schema can be extended with new attributes (e.g., metadata, timestamps) without changing existing analyses.

## 2 Target Website (with snippets)

The target website **gesundheitsinformation.de** organizes content by *topics*.
Each topic has a **landing page** that lists links to multiple **article pages**.
Each article page is decomposed into ordered **sections**, and may contain embedded **links**, **images**, and **tables**.
Below, I show two concrete examples (Snippet A/B) and the corresponding extracted database records.

---

### 2A Snippet A: Topic landing page

**A1. Topic metadata and landing-page mapping (topics → pages).**  
This screenshot shows how one topic is stored in `topics` (name, slug, url) and linked to its landing page in `pages` via `topics.landing_page_id`.
```sql
WITH t AS (
  SELECT id, name, slug, url, landing_page_id
  FROM topics
  WHERE landing_page_id IS NOT NULL
  ORDER BY id
  LIMIT 1
)
SELECT
  t.id              AS topic_id,
  t.name            AS topic_name,
  t.slug            AS topic_slug,
  t.url             AS topic_url,
  t.landing_page_id AS landing_page_id,
  p.url             AS landing_page_url
FROM t
JOIN pages p
  ON p.id = t.landing_page_id;

```
<img src="report/A1.png" width="900" />

**A3. Links extracted from the landing page (seed links).**  
This screenshot shows the number of links extracted from the landing page in `links`, grouped by whether the link is internal (`is_internal = true`). These links serve as seeds for crawling the internal article pages.
```sql
WITH t AS (
  SELECT landing_page_id
  FROM topics
  WHERE landing_page_id IS NOT NULL
  ORDER BY id
  LIMIT 1
)
SELECT
  l.is_internal,
  COUNT(*) AS cnt
FROM links l
WHERE l.parent_page = (SELECT landing_page_id FROM t)
GROUP BY l.is_internal
ORDER BY l.is_internal DESC;
```
<img src="report/A3.png" width="900" />

---

### 2B Snippet B: Article page

**B1. Selected article page (pages).**  
This screenshot shows the chosen article page record in `pages` (ID and URL).
```sql
-- B1: locate the selected article page (metadata)
SELECT
  p.id,
  p.url
FROM pages p
WHERE p.id = 511;
```
<img src="report/B1.png" width="900" />

**B2. Extracted ordered sections (sections).**  
This screenshot shows the first sections extracted from the article page in `sections`, including their order (`position`) and section identifiers (`title`, `slug`) with a short content preview.
```sql
-- B2: show ordered sections (first 5)
SELECT
  s.position,
  s.title,
  s.slug,
  LEFT(COALESCE(s.content, ''), 200) AS content_preview
FROM sections s
WHERE s.page_id = 511
ORDER BY s.position
LIMIT 5;
```
<img src="report/B2.png" width="900" />

**B3. Links extracted from the article page (links).**  
This screenshot shows how many links were extracted from this article page and stored in `links` (internal vs external).
```sql
-- B3: link statistics (internal vs external)
SELECT
  l.is_internal,
  COUNT(*) AS cnt
FROM links l
WHERE l.parent_page = 511
GROUP BY l.is_internal
ORDER BY l.is_internal DESC;
```
<img src="report/B3.png" width="900" />

**B4. Embedded media extracted from the article page (images/tables).**  
This screenshot shows the number of extracted images and tables for the article page, including one example image URL (if present).
```sql
-- B4: images count + example, tables count + example (may be NULL if none)
SELECT
  (SELECT COUNT(*) FROM images  WHERE page_id = 511) AS images_cnt,
  (SELECT MIN(url) FROM images WHERE page_id = 511) AS example_image_url,
  (SELECT COUNT(*) FROM tables WHERE page_id = 511) AS tables_cnt,
  (SELECT MIN(caption) FROM tables WHERE page_id = 511) AS example_table_caption;
```
<img src="report/B4.png" width="900" />


## 3 System Overview (Crawler Architecture)
## 3.1 Overview in a Nutshell
The system is a multi-stage Scrapy crawler that discovers topic landing pages, follows internal article links, extracts structured content (pages/sections/links/images/tables), and persists normalized entities into PostgreSQL via a single pipeline.
## 3.2 Architecture Diagram
### Architecture (high level)

```text
[az_spider.py]  (entry)
      |
      v
[topics_spider.py]
  -> writes: topics + landing_page_id
      |
      v   (follow internal links)
[content_spider.py]
  -> writes: pages + sections + links + images + tables
      |
      v
[Pipeline]
  - normalize_url / slugify
  - dedup / upsert
  - write to PostgreSQL
```
## 3.3 Data Flow Division of Labor
### Components

**TopicsSpider**
- Input: topic index / navigation pages
- Output: `topics` rows (name, slug, url) + mapping to landing page (`topics.landing_page_id -> pages.id`)
- Role: create the crawl frontier by collecting landing pages

**ContentSpider**
- Input: landing pages and discovered internal article pages
- Output: structured entities for each page:
  - `pages` (url, metadata)
  - `sections` (ordered by position, title/slug/content)
  - `links` (href + is_internal + section_id)
  - `images`, `tables` (embedded resources)
- Role: parse and decompose HTML into queryable records

**PostgresPipeline**
- Normalization: `normalize_url`, `slugify`, canonical URL handling
- Deduplication: idempotent inserts / UPSERT to avoid duplicates across reruns
- Storage: consistent foreign keys (`sections.page_id -> pages.id`, `links.section_id -> sections.id`, etc.)
## 3.4 Deduplication and Standardization (Rules)
### URL normalization & deduplication

To ensure stable identifiers and avoid duplicates, URLs are normalized before storage:
- remove fragments (`#...`)
- normalize trailing slashes
- canonicalize scheme/host (https, www)
- drop common tracking parameters (if present)

A slug is derived from titles to create stable keys for topics/sections.
All database writes are idempotent (UPSERT / conflict handling), so rerunning the crawler does not create duplicates.
## 3.5How to implement
### How to run

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

scrapy crawl topics
scrapy crawl content
```

## 4 Conceptual Model (ER Diagram)

The conceptual model is expressed as an ER diagram.  
Foreign keys are intentionally **not** shown as attributes; instead, referential dependencies are represented by **relationships + cardinalities**.  
The corresponding FK columns are implemented in the relational schema (PostgreSQL).

![ER diagram](report/ER.png)

### 4.1 Entities (high level)
- **Topic**: thematic entry that points to a landing page and groups related pages.
- **Page**: a crawled webpage (landing or article).
- **Section**: ordered content blocks within a page.
- **Link**: hyperlink extracted from a page (and optionally from a specific section).
- **Image** / **Table**: embedded media extracted from a page.

### 4.2 Relationships and cardinalities (→ relational FKs)
- **Topic — has pages — Page**  
  Implemented by: `pages.topic_id → topics.id` (1 Topic : N Pages)

- **Topic — landing_page — Page**  
  Implemented by: `topics.landing_page_id → pages.id`  
  Constraint: `topics.landing_page_id` is **UNIQUE**, therefore **a page can be landing page of at most one topic** (optional 1:1)

- **Page — has — Section**  
  Implemented by: `sections.page_id → pages.id` (1 Page : N Sections)

- **Page — contains — Link**  
  Implemented by: `links.parent_page → pages.id` (1 Page : N Links)

- **Section — origin (optional) — Link**  
  Implemented by: `links.section_id → sections.id` (Link → 0/1 Section, because `section_id` may be NULL)

- **Page — has — Image**  
  Implemented by: `images.page_id → pages.id` (1 Page : N Images)

- **Page — has — Table**  
  Implemented by: `tables.page_id → pages.id` (1 Page : N Tables)

## 5 Relational Schema

This section summarizes the implemented PostgreSQL schema (DDL). The full `CREATE TABLE ...` statements are provided in `schema/` (see `schema.sql`). Here we highlight the main relations and the key constraints that enforce the conceptual model.

### 5.1 Relations (tables)

- **topics**(
  `id` PK,
  `name`,
  `slug`,
  `url`,
  `landing_page_id` FK → pages(id),
  `source_url`
)

- **pages**(
  `id` PK,
  `url` UNIQUE,
  `title`,
  `content`,
  `page_type`,
  `is_placeholder`,
  `source_url`,
  `topic_id` FK → topics(id)  *(optional, if present in your schema)*
)

- **sections**(
  `id` PK,
  `page_id` FK → pages(id),
  `slug`,
  `title`,
  `position`,
  `content`
)

- **links**(
  `id` PK,
  `parent_page` FK → pages(id),
  `href`,
  `is_internal`,
  `section_id` FK → sections(id) NULLABLE
)

- **images**(
  `id` PK,
  `page_id` FK → pages(id),
  `url`,
  `caption`
)

- **tables**(
  `id` PK,
  `page_id` FK → pages(id),
  `caption`,
  `html`
)

### 5.2 Key constraints (PK/FK/UNIQUE) and rationale

- **Topic landing page mapping (1:1, enforced):**
  - `topics.landing_page_id` is a FK to `pages.id`.
  - Additionally, `topics.landing_page_id` is **UNIQUE**, so one page can be the landing page of **at most one** topic (1:1 mapping, as required).

- **Canonical page identity (deduplication):**
  - `pages.url` is **UNIQUE**. This makes the pipeline idempotent: re-crawling does not create duplicate page rows.

- **Stable ordered sections per page:**
  - `sections.page_id` is a FK to `pages.id`.
  - `(sections.page_id, sections.position)` is **UNIQUE** to ensure a consistent ordering of sections within the same page.

- **Links attached to pages, optionally to a section:**
  - `links.parent_page` is a FK to `pages.id` (every link belongs to exactly one page).
  - `links.section_id` is **NULLABLE** because some links can be extracted at page level (e.g., landing page navigation or elements not mapped to a concrete content section).

- **Media objects (images/tables) belong to exactly one page:**
  - `images.page_id` and `tables.page_id` are FKs to `pages.id`.
  - (Optional but recommended) `(images.page_id, images.url)` can be **UNIQUE** to avoid duplicates on repeated crawls.

### 5.3 Indexing (performance notes)

To speed up common queries (counts, joins, link analysis), indexes are created on:
- `sections(page_id)`
- `links(parent_page)`, `links(section_id)`
- `images(page_id)`
- `tables(page_id)`
- `topics(landing_page_id)` and/or `pages(url)`

(Exact index definitions can be found in `schema/`.)

## 6 Crawling Results & Statistics

This section summarizes what has been crawled and stored in the PostgreSQL database.

### 6.1 Extracted item counts (core content tables)

The crawl produced the following amounts of structured content:

- **sections:** 7011  
- **links:** 20891  
- **images:** 1099  
- **tables:** 143  

![6.1 counts](report/6_1_counts.png)

### 6.2 Pages by type

Pages are stored with a `page_type` label to distinguish between article pages and topic landing pages:

- **content:** 922  
- **topic_landing_page:** 43  

![6.2 pages by type](report/6_2_pages_by_type.png)

### 6.3 Topics coverage

In total, the crawler identified and stored:

- **topics:** 53

![6.3 topics count](report/PS1_topic.png)

### 6.4 Link distribution (internal vs external)

Links are classified via `is_internal`:

- **internal (true):** 20008  
- **external (false):** 883  

This indicates that most extracted links point to pages within the same website domain (site navigation and cross-references).

![6.4 links internal vs external](report/6_4_links_internal_external.png)

### 6.5 Average page structure depth (sections per content page)

To quantify how “structured” a typical article page is after extraction, the following statistic was computed:

- **average sections per content page:** 7.60

![6.5 average sections per content page](report/PS2_average.png)
## 7 Data Examples & SQL Queries

This section provides concrete, reproducible data examples using selected query outputs (screenshots) from the PostgreSQL database populated by the crawler.  
The goal is to demonstrate (i) how the crawler’s structured extraction maps to the schema, and (ii) what typical downstream analyses/lookups look like on the resulting dataset.  
All screenshots below contain the executed SQL statements and their corresponding result sets.

### 7.1 Topics and their landing pages (example rows)

This example validates the **Topic → landing Page** association in the dataset.  
Each topic is linked to exactly one landing page (as modeled in the conceptual schema), and the landing page URL is stored in `pages`.

![Topic landing page mapping (sample)](report/7_1_topic_landing.png)

### 7.2 Content-page distribution by topic (Top 10)

This example shows how many **content pages** were collected per topic and highlights that topic sizes differ substantially (which reflects the website’s natural structure).  
The output can be used to identify the largest topic areas and prioritize validation / downstream processing.

![Top topics by number of content pages](report/7_2A.png)

### 7.3 (Optional) Additional topic-level breakdown

This screenshot provides an additional topic-oriented view (e.g., an alternative ordering/aggregation or a complementary slice of the same analysis).  
It serves as another sanity check that topic assignment and page typing are consistent.

![Additional topic-level breakdown](report/7_2B.png)

### 7.4 Average structural depth: sections per content page

To quantify how structured the extracted articles are, this example computes the **average number of sections per content page**.  
In the current crawl, content pages have on average **7.60 sections per page**, indicating that articles are consistently segmented into multiple ordered blocks.

![Average sections per content page](report/7_2D.png)

### 7.5 Internal vs. external links

This example verifies the link classification (`is_internal`) and the overall link volume.  
The dataset is dominated by internal links, which is expected for a well-structured content portal with cross-references between pages.

![Internal vs external links](report/7_2C.png)

### 7.6 Example: section titles and ordering within pages

This example illustrates the **ordered section structure** captured in the database: sections are stored with positions and titles, enabling reconstruction of the original page outline and supporting section-level retrieval.

![Section ordering and titles](report/7_2E.png)

### 7.7 Example: pages with many embedded images

This example highlights pages with a high number of extracted images, demonstrating that embedded media was captured and linked back to pages as separate entities.  
Such queries are useful for detecting media-heavy pages and validating extraction completeness.

![Pages with most images](report/7_2F.png)

## 8 Evaluation / Data Quality Checks

This section summarizes basic integrity and data quality checks on the crawled dataset.  
All checks were executed directly in PostgreSQL; the exact queries and outputs are shown in the screenshots below.

### 8.1 Orphan records (missing parent page)

Goal: verify that extracted entities (e.g., sections/links/images/tables) always reference an existing parent `page`.  
Result: the check indicates **0 orphan tables** (and analogously, the other child entities were validated in the same way), suggesting referential integrity is preserved in the exported dataset.
```sql
-- sections without a parent page
SELECT COUNT(*) AS orphan_sections
FROM sections s
LEFT JOIN pages p ON p.id = s.page_id
WHERE p.id IS NULL;

-- links without a parent page
SELECT COUNT(*) AS orphan_links
FROM links l
LEFT JOIN pages p ON p.id = l.parent_page
WHERE p.id IS NULL;

-- images without a parent page
SELECT COUNT(*) AS orphan_images
FROM images i
LEFT JOIN pages p ON p.id = i.page_id
WHERE p.id IS NULL;

-- tables without a parent page
SELECT COUNT(*) AS orphan_tables
FROM tables t
LEFT JOIN pages p ON p.id = t.page_id
WHERE p.id IS NULL;
```
![8.1 orphan checks](report/8_1.png)

### 8.2 Topic landing page uniqueness

Goal: ensure that each landing page is assigned to **at most one topic** (logical uniqueness of `topics.landing_page_id`).  
Result: the output is empty (no rows returned), meaning **no landing page is used by multiple topics**, consistent with the intended UNIQUE constraint / semantics.
```sql
SELECT landing_page_id, COUNT(*) AS topics_cnt
FROM topics
GROUP BY landing_page_id
HAVING COUNT(*) > 1;
```
![8.2 landing page uniqueness](report/8_2.png)

### 8.3 Duplicate URL detection

Goal: detect potential duplicates caused by crawling or normalization issues (e.g., same URL stored multiple times).  
Result: the output shows no duplicates reported by this check, suggesting that URL normalization + uniqueness assumptions hold for the current dataset snapshot.
```sql
-- duplicated page URLs
SELECT url, COUNT(*) AS cnt
FROM pages
GROUP BY url
HAVING COUNT(*) > 1
ORDER BY cnt DESC;

-- duplicated topic URLs (if topics.url exists)
SELECT url, COUNT(*) AS cnt
FROM topics
GROUP BY url
HAVING COUNT(*) > 1
ORDER BY cnt DESC;
```
![8.3 duplicate URLs](report/8_3.png)

### 8.4 Content pages with zero sections

Goal: identify content pages that have **no extracted sections**, which can indicate parsing failures, unexpected HTML structure, or non-article pages classified as content.  
Result: **31 content pages** have zero sections. These are candidates for closer inspection (e.g., verify page type classification, HTML layout differences, or extraction rules).
```sql
SELECT COUNT(*) AS content_pages_with_zero_sections
FROM (
  SELECT p.id
  FROM pages p
  LEFT JOIN sections s ON s.page_id = p.id
  WHERE p.page_type = 'content'
  GROUP BY p.id
  HAVING COUNT(s.id) = 0
) x;

```
![8.4 zero-section content pages](report/8_4.png)

## 9 Limitations & Future Work
- This section summarizes current limitations of the crawler/database pipeline and outlines concrete directions for future improvements.
##9.1 Coverage & completeness
**Limitations**
- The crawl is limited to the parts of the site reachable through the chosen entry points and link-following rules. Some pages may remain undiscovered if they are not linked from landing pages or if they require different navigation paths.
- The dataset reflects a snapshot in time. If the website changes, the stored content may become outdated.

**Future work**

- Add a systematic discovery strategy (e.g., sitemap ingestion if available, or a controlled breadth-first exploration over selected directories) to reduce the risk of missing relevant pages.
- Introduce incremental re-crawling (e.g., based on last_modified/ETag when available, or change detection via content hashes) to keep the dataset up to date.
## 9.2 Content extraction robustness
**Limitations**
- HTML structures can vary across pages; some sections or embedded objects may not follow the same templates, which can lead to missing or partially extracted data.
- Media extraction is currently limited to the elements supported by the implemented parsers (e.g., images/tables as currently modeled).

**Future work**

- Add template-aware parsing and fallback heuristics for section detection (e.g., handling special boxes, lists, accordions, or “related content” blocks explicitly).
- Extend extraction to additional structured elements where useful (e.g., captions, figure/table numbering, structured metadata, or source references if present).
## 9.3 Deduplication & canonicalization
**Limitations**
- URL canonicalization is heuristic-based. Even with normalization, different URL variants (tracking parameters, fragments, trailing slashes, language variants) may still cause duplicates or near-duplicates.
- Content-level duplicates can occur if pages share large text fragments or if the site offers multiple routes to the same content.

**Future work**

- Strengthen canonicalization rules (parameter allow/deny lists, stable canonical URL detection from HTML where available).
- Add content-hash based de-duplication (e.g., normalized text hash) and “near-duplicate” detection to support clustering and quality reporting.
## 9.4 Data quality & constraints
**Limitations**
- Some integrity constraints are enforced in the relational schema, but a few checks are still performed “by convention” (e.g., semantic uniqueness assumptions beyond strict keys/constraints).
- Orphan records can be prevented by strict FK constraints, but this may require careful ordering of inserts/updates and consistent pipeline behavior.

**Future work**

- Make additional assumptions explicit as constraints where appropriate (e.g., UNIQUE constraints for identifiers that are logically unique).
- Add automated validation steps (CI or a small validation script) that regularly runs data-quality checks and reports anomalies.
## 9.5 Performance & scalability
**Limitations**
- Crawling performance depends on network latency and rate limits. Large-scale re-crawls may take substantial time if performed from scratch.
- Database operations can become slower as tables grow, especially for joins/aggregations without appropriate indexes.

**Future work**

- Add or refine indexes based on the most common query patterns (topic-page navigation, per-page extraction objects, link lookups).
Support incremental crawling and batch upserts to reduce runtime for repeated runs.
- Add monitoring metrics (pages/min, error rates, retry counts) to make performance changes measurable.
## 9.6 Reproducibility & portability
**Limitations**
- Reproducing the exact dataset requires stable external conditions (same site state, same crawl rules, same runtime environment).

**Future work**

- Provide a fully reproducible workflow: pinned dependencies, documented environment setup, and an end-to-end “crawl → load → validate” procedure.
- Optionally add containerization (Docker) to standardize execution across machines.

## 10 Conclusion

- This project delivers an end-to-end pipeline for **structured web crawling** of *gesundheitsinformation.de* and persistent storage in **PostgreSQL** with a clear **ER-based conceptual model** and an exported **relational schema**.

- The resulting dataset captures the site in a reproducible, queryable form: topics are linked to landing pages and associated content pages, while each page is decomposed into ordered sections and enriched with extracted links, images, and tables. Together with the included statistics, examples, and data-quality checks, the repository provides a solid baseline for downstream analysis and further extensions (e.g., incremental re-crawling, improved discovery strategies, and richer validation).

- Overall, the work demonstrates how a domain-specific crawler can transform semi-structured web content into a consistent relational dataset suitable for exploration, auditing, and future research prototypes.





---

## 11（Additional Supplement）
## Data model notes: `slug` (meaning & usage)

In this project, a **slug** is a short, URL-friendly identifier (lowercase, typically using `-`)
that can be used consistently in URLs and as stable identifiers in the database.

Two tables use `slug`, with slightly different semantics:

### 1) `topics.slug` — stable identifier for a topic
- Purpose: consistently identify a topic (querying / displaying / constructing readable URLs)
- Example: `topics.slug = 'diabetes'`

Interpretation (common pattern):
- A topic has a **landing page**, so you can retrieve its URL via a FK join.

**Example mapping**
- Topic: `topics.slug = 'diabetes'`
- Landing page: `topics.landing_page_id -> pages.id -> pages.url`

**Example SQL: show topic slug + landing page URL**
```sql
SELECT
  t.slug AS topic_slug,
  p.url  AS topic_landing_url
FROM topics t
JOIN pages p ON p.id = t.landing_page_id
ORDER BY t.slug;
```
>Note: if your schema instead stores topic membership on pages (e.g., pages.topic_id -> topics.id),
then the landing page relation may differ. Adjust the join accordingly.

### 1) `sections.slug` — stable identifier for a subsection within a page (anchor-like)
Purpose: identify a subsection within a page (similar to anchor points in URLs)
Example: sections.title = 'Symptome' and sections.slug = 'symptome'
Interpretation:
Every section belongs to exactly one page: sections.page_id -> pages.id
An anchor-style URL can be reconstructed as: pages.url || '#' || sections.slug
Example SQL: show section slug + page URL + anchor URL
```sql
SELECT
  s.title AS section_title,
  s.slug  AS section_slug,
  p.url   AS page_url,
  (p.url || '#' || s.slug) AS anchor_url
FROM sections s
JOIN pages p ON p.id = s.page_id
ORDER BY p.id, s.slug;
```
### Why this design matters
Using slugs makes the dataset:
more readable for humans (stable identifiers in queries/logs)
more robust for downstream usage (URLs/anchors can be reconstructed)
more query-friendly (no ad-hoc string cleaning needed outside SQL)

## Tool
Most important high-level dependencies used in this practical:
- Python (crawler & utilities)
- Scrapy (web crawling)
- PostgreSQL (persistent storage)
- psycopg2 / SQLAlchemy (database access, if applicable)
- lxml / BeautifulSoup (HTML parsing, if applicable)
- pandas (analysis / reporting, if applicable)
- pgAdmin 4 (manual inspection & screenshots)
- Environment note: tested on macOS + Python virtual environment.
(Optional) If you used a specific Python version, add it here.
## Reuse / License
- Code in this repository is provided for academic use within this practical.
- Crawled content originates from the target website(**https://www.gesundheitsinformation.de**) and remains subject to the original website’s copyright and terms of use.
- The dataset and screenshots in report/ are intended for coursework documentation and evaluation only.
**Contact**
If you have questions or want to reproduce the setup, feel free to contact:tongxin.zhang@stud.uni-heidelberg.de


