# gesundinfo/spiders/az_spider.py
import re
from urllib.parse import urlsplit

import scrapy

from gesundinfo.items import TopicItem, PageItem


def slugify(text: str) -> str:
    text = (text or "").strip().lower()
    text = re.sub(r"[^0-9a-zäöüß]+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text.strip("-")


def normalize_url(url: str) -> str:
    if not url:
        return url
    return url.split("#", 1)[0].strip()


def is_internal(url: str) -> bool:
    return url.startswith("https://www.gesundheitsinformation.de") or url.startswith(
        "http://www.gesundheitsinformation.de"
    )


def looks_like_az_letter_page(url: str) -> bool:
    # /themengebiete/themen-von-a-bis-z/a.html
    path = urlsplit(url).path
    return bool(re.search(r"^/themengebiete/themen-von-a-bis-z/[a-z]\.html$", path))


class AzSpider(scrapy.Spider):
    name = "az"
    allowed_domains = ["gesundheitsinformation.de"]

    custom_settings = {
        "ITEM_PIPELINES": {"gesundinfo.pipelines.GesundinfoPostgresPipeline": 300}
    }

    def __init__(self, az_url=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.az_url = az_url or "https://www.gesundheitsinformation.de/themengebiete/themen-von-a-bis-z/"

    def start_requests(self):
        yield scrapy.Request(self.az_url, callback=self.parse_index)

    def parse_index(self, response):
        yield PageItem(
            url=response.url,
            title="Themen von A–Z (index)",
            content="",
            page_type="az_index",
            is_placeholder=False,
            source_url=None,
            sections=[],
            links=[],
            images=[],
            tables=[],
        )

        main = response.css("main")
        if not main or not main.get():
            main = response.css("body")

        letter_pages = set()
        for href in main.css("a[href]::attr(href)").getall():
            url = normalize_url(response.urljoin(href))
            if not is_internal(url):
                continue
            if looks_like_az_letter_page(url):
                letter_pages.add(url)

        if not letter_pages:
            # fallback: sometimes letters are not inside main
            for href in response.css("a[href]::attr(href)").getall():
                url = normalize_url(response.urljoin(href))
                if is_internal(url) and looks_like_az_letter_page(url):
                    letter_pages.add(url)

        for lp in sorted(letter_pages):
            yield scrapy.Request(lp, callback=self.parse_letter, dont_filter=True)

        self.logger.info("A-Z index found letter_pages=%d", len(letter_pages))

    def parse_letter(self, response):
        yield PageItem(
            url=response.url,
            title=(response.css("h1::text").get() or "").strip() or "A-Z letter page",
            content="",
            page_type="az_letter",
            is_placeholder=False,
            source_url=None,
            sections=[],
            links=[],
            images=[],
            tables=[],
        )

        main = response.css("main")
        if not main or not main.get():
            main = response.css("body")

        seen = set()
        count = 0

        for a in main.css("ul li a[href]"):
            href = a.attrib.get("href")
            if not href:
                continue
            url = normalize_url(response.urljoin(href))
            if not is_internal(url):
                continue
            if not url.endswith(".html"):
                continue

            name = " ".join(t.strip() for t in a.css("::text").getall() if t.strip())
            if not name or len(name) < 2:
                continue

            if url in seen:
                continue
            seen.add(url)

            yield TopicItem(
                name=name,
                slug=slugify(name),
                url=url,
                topic_type="term",
                source_url=response.url,
            )

            yield PageItem(
                url=url,
                title=name,
                content="",
                page_type="content",
                is_placeholder=True,
                source_url=response.url,
                sections=[],
                links=[],
                images=[],
                tables=[],
            )

            count += 1

        self.logger.info("A-Z letter terms=%d | %s", count, response.url)
