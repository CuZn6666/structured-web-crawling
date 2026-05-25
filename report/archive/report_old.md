---
title: "Gesundheitsinformation.de Web Crawler"
author: "Tongxin Zhang"
date: "2026-01-29"
---

# 1. Overview

This project implements a web crawler for **https://www.gesundheitsinformation.de/**.
The crawler discovers topic pages (Themengebiete), content pages (articles/terms), and extracts structured content into a PostgreSQL database.

**Tech stack**: Python, Scrapy, PostgreSQL (pgAdmin4), lxml.

# 2. Goals and Scope

## 2.1 Goals
- Discover and store internal pages from gesundheitsinformation.de in a relational database.
- Extract structured content:
  - page metadata (url, title, type)
  - full text content
  - sections (h2/h3-based segmentation)
  - links (page-level and section-level)
  - images (src + caption)
  - tables (html + caption)
- Build a database schema that supports analysis and reporting.

## 2.2 Scope / Limitations
- Only internal links (domain gesundheitsinformation.de) are considered.
- Some pages may remain placeholders if not yet fetched by the content crawler.
- Robots.txt is obeyed and a request delay is configured to reduce load.

# 3. Architecture

## 3.1 Data Flow (High-level)
1. **TopicsSpider** crawls the Themengebiete overview and topic landing pages:
   - Inserts topics into `topics`
   - Seeds discovered pages into `pages` as placeholders
   - Creates hierarchical relationships in `topic_memberships` (themengebiet -> term)
2. **DiscoverPagesSpider** (optional) expands the set of pages by scanning existing topic landing pages and seeding newly discovered internal URLs into `pages` as placeholders.
3. **ContentSpider** fetches placeholder content pages and extracts content/sections/links/images/tables into the database.

## 3.2 Scrapy Components
- `items.py`: defines `PageItem`, `TopicItem`, `TopicMembershipItem`
- `pipelines.py`: upsert logic into PostgreSQL, including deduplication and safe overwrite policy
- `settings.py`: pipeline registration, crawling constraints (robots, delay, log level)

# 4. Database Schema

## 4.1 Tables
### `pages`
Stores all discovered pages (both fully crawled pages and placeholders).
Key columns:
- `url` (unique)
- `title`
- `content_text`
- `page_type` (content / topics_overview / topic_landing / other)
- `is_placeholder`
- `source_url` (where it was discovered)

### `topics`
Stores topic entities (e.g., Themengebiete and term pages).
Key columns:
- `name`
- `slug` (unique)
- `url` (unique)
- `topic_type` (themengebiet / term / az_letter / other)
- `source_url`

### `sections`
Stores content sections segmented by headings.
Key columns:
- `page_id` -> `pages.id`
- `slug`, `title`, `position`
- `content` (HTML snippet)
- `text` (plain text)

### `links`
Stores links found in pages or sections.
Key columns:
- `parent_page` -> `pages.id`
- `href`
- `is_internal`
- `section_id` -> `sections.id` (nullable)

### `images`
Stores images found in content pages.
Key columns:
- `page_id` -> `pages.id`
- `url`
- `caption`

### `tables`
Stores HTML tables found in content pages.
Key columns:
- `page_id` -> `pages.id`
- `caption`
- `html`

### `topic_memberships`
Represents the relationship between topics (hierarchy).
- `parent_topic_id` -> `topics.id`
- `child_topic_id` -> `topics.id`
- `source_url` (provenance)
Primary key: **(parent_topic_id, child_topic_id)**

## 4.2 Relationship Explanation (ER perspective)
- A `Topic` can be a **parent** in 0..* memberships.
- A `Topic` can be a **child** in 0..* memberships.
- Each `TopicMembership` references exactly **one parent topic** and **one child topic**.
- This is **not** an “is-a” relationship; it is a **self-referencing relationship** (Topic ↔ Topic) materialized via an associative entity.

# 5. Crawling and Extraction Logic

## 5.1 TopicsSpider
- Starts from: `https://www.gesundheitsinformation.de/themengebiete/`
- Extracts topic landing pages and inserts them as `TopicItem(topic_type='themengebiet')`
- Seeds landing pages into `pages` with `page_type='topic_landing'` and `is_placeholder=true`
- From each themengebiet landing page, follows A–Z subpages when present.
- Extracts term pages and inserts them as `TopicItem(topic_type='term')`
- Seeds term pages into `pages` with `page_type='content'` and `is_placeholder=true`
- Inserts `TopicMembershipItem(parent=themengebiet, child=term)` into `topic_memberships`

## 5.2 DiscoverPagesSpider (optional)
- Reads `pages` where `page_type='topic_landing'`
- Scans internal links and seeds them into `pages` as placeholders
- Purpose: improve coverage and discover additional internal content URLs

## 5.3 ContentSpider
- Reads placeholder pages from database (pages that are missing content or marked placeholder)
- Extracts:
  - full text (`content_text`)
  - sections based on h2/h3 boundaries
  - section-level links
  - images + captions
  - tables (HTML)
- Writes structured output into `pages`, `sections`, `links`, `images`, `tables`

# 6. Data Summary (Current Run)

## 6.1 Table Counts
- pages: 920
- topics: 919 (themengebiet: 53, term: 866)
- sections: 6782
- links: 16724
- images: 884
- tables: 143
- topic_memberships: 35773

## 6.2 Quality Indicators
- Placeholders in `pages`: 59
- Pages with non-empty `content_text`: 860
- Avg sections per page: 7.37

# 7. How to Reproduce

## 7.1 Setup
- Install dependencies
- Create PostgreSQL database and tables (schema SQL)

## 7.2 Run
Example commands:
```bash
scrapy crawl topics -L INFO
scrapy crawl discover_pages -L INFO
scrapy crawl content -L INFO
# 8. Discussion and Next Steps

## What works well

- The crawler stores page-level content (`pages`) and structured sub-elements (`sections`, `links`, `images`, `tables`) in PostgreSQL.
- Topic discovery is separated from content extraction:
  - `topics_spider` discovers Themengebiete (topic categories) and terms, and populates `topics` plus the relationship table `topic_memberships`.
  - `content_spider` parses article pages and extracts section blocks (`h2/h3`), links per section, images, and HTML tables.
- URL normalization removes fragments (`#...`), reducing duplicates caused by in-page anchors.

## Current dataset snapshot (PostgreSQL)

- `pages`: 920 total, including 59 placeholders; 860 pages already contain non-empty `content_text`.
- `topics`: 919 total (53 `themengebiet`, 866 `term`).
- `topic_memberships`: 35,773 (many-to-many/self-referential structure between topics).
- `sections`: 6,782 (avg. 7.37 sections per page).
- `links`: 16,724
- `images`: 884
- `tables`: 143

## Limitations / known issues

- Some pages are still placeholders (seeded but not fully parsed yet). This is expected if discovery ran before full content crawling.
- Topic typing relies on HTML patterns and site structure; changes on the website may require selector updates.
- Incremental crawling is not implemented (pages may be re-downloaded even if unchanged).

## Next steps

- Improve coverage for special index pages (e.g., A–Z pages) and refine topic typing for edge cases.
- Add stronger canonicalization rules (e.g., normalize trailing slashes, unify http/https, remove tracking query parameters if any).
- Implement incremental crawling:
  - store a `last_crawled_at` timestamp and/or a content hash,
  - skip reprocessing unchanged pages.
- Add analytics SQL views:
  - top linked pages,
  - pages with most sections/links,
  - topics with highest number of term memberships,
  - placeholder completion progress over time.


# 9. References

- gesundheitsinformation.de (target website)
- Scrapy documentation
- PostgreSQL documentation
- psycopg2 documentation
- lxml documentation
- Pandoc documentation (for Markdown → PDF export)
