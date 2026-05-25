# gesundinfo/spiders/content_spider.py
import re
from urllib.parse import urlsplit, urlunsplit

import psycopg2
import scrapy
from lxml import etree
from scrapy.selector import Selector

from gesundinfo.items import PageItem


def slugify(text: str) -> str:
    text = (text or "").strip().lower()
    text = re.sub(r"[^0-9a-zäöüß]+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text.strip("-")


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
    """Only for original hrefs (possibly # / mailto: / tel: / javascript:)"""
    if not href:
        return True
    h = href.strip().lower()
    return h.startswith("#") or h.startswith("mailto:") or h.startswith("tel:") or h.startswith("javascript:")


class ContentSpider(scrapy.Spider):
    name = "content"

    custom_settings = {
        "ITEM_PIPELINES": {"gesundinfo.pipelines.GesundinfoPostgresPipeline": 300}
    }

    def __init__(self, limit=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit = int(limit) if limit is not None else None

    def start_requests(self):
        conn = psycopg2.connect(host="localhost", dbname="gesundinfo", user="tongxinzhang")
        cur = conn.cursor()

        # Automatic adaptation of field existence
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema='public'
              AND table_name='pages'
              AND column_name IN ('page_type','is_placeholder','content_text','content');
            """
        )
        cols = {r[0] for r in cur.fetchall()}
        has_page_type = "page_type" in cols
        has_is_placeholder = "is_placeholder" in cols
        has_content_text = "content_text" in cols
        has_content = "content" in cols

        where = []
        params = []

        # Only capture content type (if page_type exists)
        if has_page_type:
            where.append("page_type = %s")
            params.append("content")

        # 抓“需要补全”的页面：placeholder=true 或 正文为空
        empties = []
        if has_is_placeholder:
            empties.append("COALESCE(is_placeholder,false) = TRUE")
        if has_content_text:
            empties.append("COALESCE(content_text,'') = ''")
        elif has_content:
            empties.append("COALESCE(content,'') = ''")

        if empties:
            where.append("(" + " OR ".join(empties) + ")")

        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        sql = f"SELECT url FROM pages {where_sql} ORDER BY id ASC"

        if self.limit:
            sql += " LIMIT %s"
            params.append(self.limit)

        cur.execute(sql, tuple(params))
        rows = cur.fetchall()
        cur.close()
        conn.close()

        self.logger.info("Loaded %d URLs to fill from pages table", len(rows))
        for (url,) in rows:
            if url:
                yield scrapy.Request(url=url, callback=self.parse_page, dont_filter=True)

    # ---------------- parsing helpers ----------------
    def _pick_content_root(self, response: scrapy.http.Response) -> Selector:
        candidates = [
            response.css("main article"),
            response.css("main #content"),
            response.css("main .content"),
            response.css("main"),
        ]
        for c in candidates:
            if c and c.get():
                return c
        return response.css("body")

    def _iter_headings(self, content_root: Selector):
        xpath = (
            ".//h2[not(ancestor::nav) and not(ancestor::aside) and not(ancestor::header) and not(ancestor::footer)]"
            " | .//h3[not(ancestor::nav) and not(ancestor::aside) and not(ancestor::header) and not(ancestor::footer)]"
        )
        return content_root.xpath(xpath)

    def _extract_section_block(self, heading_sel: Selector):
        heading_el = heading_sel.root
        block_nodes = []
        for sib in heading_el.itersiblings():
            tag = (sib.tag or "").lower()
            if tag in ("h2", "h3"):
                break
            block_nodes.append(sib)

        if not block_nodes:
            return "", "", []

        html = "".join(etree.tostring(n, encoding="unicode") for n in block_nodes)
        tmp = Selector(text=f"<div>{html}</div>")
        text = " ".join(t.strip() for t in tmp.xpath("//text()").getall() if t.strip())

        hrefs = []
        for href_raw in tmp.css("a[href]::attr(href)").getall():
            href_raw = (href_raw or "").strip()
            if not href_raw or is_skippable_href(href_raw):
                continue
            hrefs.append(href_raw)

        return html, text, hrefs

    def _extract_images(self, content_root: Selector, response: scrapy.http.Response):
        images = []
        for img in content_root.css("img"):
            src = img.attrib.get("src") or img.attrib.get("data-src")
            if not src:
                continue
            url = normalize_url(response.urljoin(src))
            if not url:
                continue

            alt = (img.attrib.get("alt") or "").strip()
            cap = alt

            fig = img.xpath("ancestor::figure[1]")
            if fig:
                figcap = " ".join(
                    t.strip()
                    for t in fig.css("figcaption *::text, figcaption::text").getall()
                    if t.strip()
                )
                if figcap:
                    cap = figcap

            images.append({"url": url, "caption": cap})

        # 去重
        seen = set()
        out = []
        for im in images:
            if im["url"] in seen:
                continue
            seen.add(im["url"])
            out.append(im)
        return out

    def _extract_tables(self, content_root: Selector):
        tables = []
        for t in content_root.css("table"):
            html = t.get()
            if not html:
                continue
            cap = " ".join(x.strip() for x in t.css("caption *::text, caption::text").getall() if x.strip())
            tables.append({"caption": cap, "html": html})
        return tables

    # ---------------- main parse ----------------
    def parse_page(self, response: scrapy.http.Response):
        content_root = self._pick_content_root(response)

        title = response.css("main h1::text").get() or response.css("h1::text").get()
        title = title.strip() if title else response.url

        full_text = " ".join(t.strip() for t in content_root.xpath(".//text()").getall() if t.strip())

        sections = []
        headings = self._iter_headings(content_root)

        cleaned = []
        for h in headings:
            sec_title = " ".join(h.css("::text").getall()).strip()
            if not sec_title or len(sec_title) < 2:
                continue
            cleaned.append((h, sec_title))

        # 防止极端页面 headings 过多
        if len(cleaned) > 60:
            cleaned = cleaned[:60]

        # 关键修复：标准 enumerate 解包（不会语法错误）
        for idx, (h, sec_title) in enumerate(cleaned, start=1):
            sec_slug = slugify(sec_title)
            html, text, hrefs = self._extract_section_block(h)

            sec_links = []
            for href_raw in hrefs:
                # 注意：skippable 只对原始 href 判断；join 后一般不会是 mailto/tel/#
                if is_skippable_href(href_raw):
                    continue
                abs_url = normalize_url(response.urljoin(href_raw))
                if not abs_url:
                    continue
                sec_links.append({"href": abs_url, "is_internal": bool(is_internal(abs_url))})

            sections.append(
                {"slug": sec_slug, "title": sec_title, "position": idx, "html": html, "text": text, "links": sec_links}
            )

        images = self._extract_images(content_root, response)
        tables = self._extract_tables(content_root)

        self.logger.info(
            "Parsed %s | title=%s | text_len=%d | sections=%d | images=%d | tables=%d",
            response.url,
            title[:60],
            len(full_text),
            len(sections),
            len(images),
            len(tables),
        )

        yield PageItem(
            url=response.url,
            title=title,
            content=full_text,
            page_type="content",
            is_placeholder=False,
            source_url=None,
            sections=sections,
            links=[],
            images=images,
            tables=tables,
        )
