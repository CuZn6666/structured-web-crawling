# gesundinfo/spiders/discover_pages_spider.py
from urllib.parse import urlsplit, urlunsplit

import psycopg2
import scrapy

from gesundinfo.items import PageItem


def normalize_url(url: str) -> str:
    if not url:
        return url
    url = url.strip()
    parts = urlsplit(url)
    parts = parts._replace(fragment="")
    return urlunsplit(parts)


def is_internal(url: str) -> bool:
    return url.startswith("https://www.gesundheitsinformation.de") or url.startswith(
        "http://www.gesundheitsinformation.de"
    )


def is_skippable_href(href: str) -> bool:
    if not href:
        return True
    h = href.strip().lower()
    return h.startswith("#") or h.startswith("mailto:") or h.startswith("tel:") or h.startswith("javascript:")


class DiscoverPagesSpider(scrapy.Spider):
    """
    Crawl topic_landing pages and discover more internal content URLs,
    then seed them into pages as placeholders.
    """

    name = "discover_pages"

    custom_settings = {
        "ITEM_PIPELINES": {"gesundinfo.pipelines.GesundinfoPostgresPipeline": 300}
    }

    def __init__(self, limit=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit = int(limit) if limit else None

    def start_requests(self):
        conn = psycopg2.connect(host="localhost", dbname="gesundinfo", user="tongxinzhang")
        cur = conn.cursor()

        # check if page_type exists
        cur.execute(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema='public' AND table_name='pages' AND column_name='page_type';
            """
        )
        has_page_type = cur.fetchone() is not None

        if has_page_type:
            sql = """
                SELECT url
                FROM pages
                WHERE page_type = 'topic_landing'
                ORDER BY id ASC
            """
        else:
            # fallback: discover from all pages (less precise)
            sql = "SELECT url FROM pages ORDER BY id ASC"

        if self.limit:
            sql += " LIMIT %s"
            cur.execute(sql, (self.limit,))
        else:
            cur.execute(sql)

        rows = cur.fetchall()
        cur.close()
        conn.close()

        self.logger.info("Loaded %d seed pages", len(rows))
        for (url,) in rows:
            if url:
                yield scrapy.Request(url=url, callback=self.parse, dont_filter=True)

    def parse(self, response):
        main = response.css("main")
        if not main or not main.get():
            main = response.css("body")

        discovered = 0
        for a in main.css("a[href]"):
            href = a.attrib.get("href")
            if is_skippable_href(href):
                continue
            abs_url = normalize_url(response.urljoin(href))
            if not abs_url or not is_internal(abs_url):
                continue

            yield PageItem(
                url=abs_url,
                title=None,
                content="",
                page_type="content",
                is_placeholder=True,
                source_url=response.url,
                sections=[],
                links=[],
                images=[],
                tables=[],
            )
            discovered += 1

        self.logger.info("Discovered %d urls from %s", discovered, response.url)
