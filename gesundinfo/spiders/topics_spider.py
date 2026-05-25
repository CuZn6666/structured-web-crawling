# gesundinfo/spiders/topics_spider.py
import re
from urllib.parse import urlsplit

import scrapy

from gesundinfo.items import TopicItem, TopicMembershipItem, PageItem


def slugify(text: str) -> str:
    text = (text or "").strip().lower()
    text = re.sub(r"[^0-9a-zäöüß]+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text.strip("-")


def is_internal(url: str) -> bool:
    return url.startswith("https://www.gesundheitsinformation.de") or url.startswith(
        "http://www.gesundheitsinformation.de"
    )


def normalize_url(url: str) -> str:
    if not url:
        return url
    return url.split("#", 1)[0].strip()


def looks_like_letter_page(url: str) -> bool:
    # /themengebiete/<something>/<a|b|c>.html
    path = urlsplit(url).path
    return bool(re.search(r"^/themengebiete/[^/]+/[a-z]\.html$", path))


def looks_like_topic_landing(url: str) -> bool:
    # /themengebiete/<something>.html
    path = urlsplit(url).path
    return bool(re.search(r"^/themengebiete/[^/]+\.html$", path))


def is_noise_text(t: str) -> bool:
    if not t:
        return True
    x = t.strip().lower()
    return x in {"impressum", "datenschutz", "kontakt", "newsletter", "glossar", "service", "finden", "leichte sprache"}


class TopicsSpider(scrapy.Spider):
    """
    Themengebiete pipeline (图1+图2):
      1) overview_url: /themengebiete/  -> themengebiet topics + seed landing pages
      2) each themengebiet landing page -> follow its A-Z letter pages
      3) letter pages -> term topics + topic_memberships (themengebiet -> term)
    """

    name = "topics"
    allowed_domains = ["gesundheitsinformation.de"]

    custom_settings = {
        "ITEM_PIPELINES": {"gesundinfo.pipelines.GesundinfoPostgresPipeline": 300}
    }

    def __init__(self, overview_url=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.overview_url = overview_url or "https://www.gesundheitsinformation.de/themengebiete/"

    def start_requests(self):
        yield scrapy.Request(self.overview_url, callback=self.parse_overview)

    def parse_overview(self, response):
        # record overview page (traceability)
        yield PageItem(
            url=response.url,
            title="Themengebiete (overview)",
            content="",
            page_type="topics_overview",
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

        for a in main.css("a[href]"):
            href = a.attrib.get("href")
            if not href:
                continue
            url = normalize_url(response.urljoin(href))
            if not is_internal(url):
                continue
            if not looks_like_topic_landing(url):
                continue

            name = " ".join(t.strip() for t in a.css("::text").getall() if t.strip())
            if len(name) < 2 or is_noise_text(name):
                continue

            if url in seen:
                continue
            seen.add(url)

            yield TopicItem(
                name=name,
                slug=slugify(name),
                url=url,
                topic_type="themengebiet",
                source_url=response.url,
            )

            # seed landing page
            yield PageItem(
                url=url,
                title=name,
                content="",
                page_type="topic_landing",
                is_placeholder=True,
                source_url=response.url,
                sections=[],
                links=[],
                images=[],
                tables=[],
            )

            # crawl landing to find category A-Z subpages and terms
            yield scrapy.Request(url, callback=self.parse_themengebiet, meta={"parent_url": url, "parent_name": name})

            count += 1

        self.logger.info("Overview themengebiet topics=%d | %s", count, response.url)

    def parse_themengebiet(self, response):
        parent_url = response.meta["parent_url"]

        main = response.css("main")
        if not main or not main.get():
            main = response.css("body")

        # find letter pages inside this themengebiet
        letter_pages = []
        for href in main.css("a[href]::attr(href)").getall():
            url = normalize_url(response.urljoin(href))
            if not is_internal(url):
                continue
            if looks_like_letter_page(url):
                letter_pages.append(url)

        letter_pages = sorted(set(letter_pages))

        if letter_pages:
            for lp in letter_pages:
                yield scrapy.Request(
                    lp,
                    callback=self.parse_themengebiet_letter,
                    meta={"parent_url": parent_url},
                    dont_filter=True,
                )
            self.logger.info("Themengebiet %s | letter_pages=%d", parent_url, len(letter_pages))
            return

        # fallback: sometimes the landing page already lists terms directly
        yield from self._extract_terms_and_membership(response, parent_url, source_url=response.url)

    def parse_themengebiet_letter(self, response):
        parent_url = response.meta["parent_url"]
        yield from self._extract_terms_and_membership(response, parent_url, source_url=response.url)

    def _extract_terms_and_membership(self, response, parent_url: str, source_url: str):
        main = response.css("main")
        if not main or not main.get():
            main = response.css("body")

        seen = set()
        terms = 0

        # primary: list entries
        candidates = []
        for a in main.css("ul li a[href]"):
            href = a.attrib.get("href")
            url = normalize_url(response.urljoin(href))
            if not is_internal(url):
                continue
            if not url.endswith(".html"):
                continue

            text = " ".join(t.strip() for t in a.css("::text").getall() if t.strip())
            if not text or len(text) < 2:
                continue
            if text.strip().lower() == "weiterlesen":
                continue

            candidates.append((url, text))

        # secondary: teaser/card title links (if ul not present)
        if not candidates:
            for a in main.css("h2 a[href], h3 a[href], a.teaser__title[href]"):
                href = a.attrib.get("href")
                url = normalize_url(response.urljoin(href))
                if not is_internal(url):
                    continue
                if not url.endswith(".html"):
                    continue
                text = " ".join(t.strip() for t in a.css("::text").getall() if t.strip())
                if not text or len(text) < 2:
                    continue
                candidates.append((url, text))

        for url, name in candidates:
            if url in seen:
                continue
            seen.add(url)

            # term topic
            yield TopicItem(
                name=name,
                slug=slugify(name),
                url=url,
                topic_type="term",
                source_url=source_url,
            )

            # seed as content page
            yield PageItem(
                url=url,
                title=name,
                content="",
                page_type="content",
                is_placeholder=True,
                source_url=source_url,
                sections=[],
                links=[],
                images=[],
                tables=[],
            )

            # membership: themengebiet -> term
            yield TopicMembershipItem(
                parent_url=parent_url,
                child_url=url,
                source_url=source_url,
            )

            terms += 1

        self.logger.info("Extracted terms=%d | parent=%s | from=%s", terms, parent_url, source_url)
