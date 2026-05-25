# gesundinfo/pipelines.py
import re
from urllib.parse import urlsplit, urlunsplit

import psycopg2
from psycopg2.extras import execute_values

from gesundinfo.items import PageItem, TopicItem, TopicMembershipItem


def _table_has_column(cur, table: str, col: str) -> bool:
    cur.execute(
        """
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = %s
          AND column_name = %s
        """,
        (table, col),
    )
    return cur.fetchone() is not None


def _table_exists(cur, table: str) -> bool:
    cur.execute(
        """
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema='public' AND table_name=%s
        """,
        (table,),
    )
    return cur.fetchone() is not None


def _get_table_columns(cur, table: str) -> set[str]:
    cur.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema='public' AND table_name=%s
        """,
        (table,),
    )
    return {r[0] for r in cur.fetchall()}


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


class GesundinfoPostgresPipeline:
    """
    Writes:
      - PageItem  -> pages / sections / links / images / tables
      - TopicItem -> topics
      - TopicMembershipItem -> topic_memberships
    """

    # 避免用“空 sections/空正文”覆盖已有数据
    SKIP_OVERWRITE_IF_EMPTY = True

    def __init__(self):
        self.conn = None
        self.cur = None

        self._pages_cols = {}
        self._sections_cols = {}
        self._topics_cols = {}
        self._tm_cols = {}

        self._has_tables = {}
        self._table_cols_cache = {}

    # ---------- lifecycle ----------
    def open_spider(self, spider):
        self.conn = psycopg2.connect(
            host="localhost",
            dbname="gesundinfo",
            user="tongxinzhang",
        )
        self.conn.autocommit = False
        self.cur = self.conn.cursor()

        # existence
        for t in ["pages", "sections", "links", "images", "tables", "topics", "topic_memberships"]:
            self._has_tables[t] = _table_exists(self.cur, t)
            if self._has_tables[t]:
                self._table_cols_cache[t] = _get_table_columns(self.cur, t)
            else:
                self._table_cols_cache[t] = set()

        # pages (compat: content_text vs content)
        if self._has_tables["pages"]:
            self._pages_cols["page_type"] = _table_has_column(self.cur, "pages", "page_type")
            self._pages_cols["is_placeholder"] = _table_has_column(self.cur, "pages", "is_placeholder")
            self._pages_cols["source_url"] = _table_has_column(self.cur, "pages", "source_url")
            self._pages_cols["content_text"] = _table_has_column(self.cur, "pages", "content_text")
            self._pages_cols["content"] = _table_has_column(self.cur, "pages", "content")

        # sections (your DB: content + text; some schemas use html instead of content)
        if self._has_tables["sections"]:
            self._sections_cols["content"] = _table_has_column(self.cur, "sections", "content")
            self._sections_cols["html"] = _table_has_column(self.cur, "sections", "html")
            self._sections_cols["text"] = _table_has_column(self.cur, "sections", "text")

        # topics (need url to support memberships)
        if self._has_tables["topics"]:
            self._topics_cols["id"] = _table_has_column(self.cur, "topics", "id")
            self._topics_cols["topic_type"] = _table_has_column(self.cur, "topics", "topic_type")
            self._topics_cols["source_url"] = _table_has_column(self.cur, "topics", "source_url")
            self._topics_cols["slug"] = _table_has_column(self.cur, "topics", "slug")
            self._topics_cols["name"] = _table_has_column(self.cur, "topics", "name")
            self._topics_cols["url"] = _table_has_column(self.cur, "topics", "url")

        # topic_memberships (try common column names)
        if self._has_tables["topic_memberships"]:
            cols = self._table_cols_cache["topic_memberships"]
            # most common
            self._tm_cols["parent"] = "parent_topic_id" if "parent_topic_id" in cols else None
            self._tm_cols["child"] = "child_topic_id" if "child_topic_id" in cols else None
            # fallback variants
            if self._tm_cols["parent"] is None and "parent_id" in cols:
                self._tm_cols["parent"] = "parent_id"
            if self._tm_cols["child"] is None and "child_id" in cols:
                self._tm_cols["child"] = "child_id"

            self._tm_cols["source_url"] = "source_url" if "source_url" in cols else None

        spider.logger.info(
            "[PIPELINE] Connected | has_tables=%s",
            self._has_tables,
        )
        spider.logger.info(
            "[PIPELINE] pages_cols=%s | sections_cols=%s | topics_cols=%s | tm_cols=%s",
            self._pages_cols,
            self._sections_cols,
            self._topics_cols,
            self._tm_cols,
        )

        # hard fail early if memberships enabled but topics has no url
        if self._has_tables["topic_memberships"] and self._has_tables["topics"] and not self._topics_cols.get("url"):
            raise RuntimeError("topics table has no 'url' column, cannot build topic_memberships.")

        # hard fail early if topic_memberships cols not recognized
        if self._has_tables["topic_memberships"]:
            if not self._tm_cols.get("parent") or not self._tm_cols.get("child"):
                raise RuntimeError(
                    "topic_memberships columns not recognized. "
                    "Expected parent_topic_id/child_topic_id (or parent_id/child_id)."
                )

    def close_spider(self, spider):
        if self.conn:
            try:
                self.conn.commit()
                spider.logger.info("[PIPELINE] Commit and closing connection.")
            finally:
                try:
                    self.cur.close()
                finally:
                    self.conn.close()

    # ---------- pages ----------
    def _get_page_row(self, url: str):
        self.cur.execute("SELECT id, title FROM pages WHERE url = %s;", (url,))
        return self.cur.fetchone()

    def _upsert_page(self, item: PageItem) -> int:
        url = normalize_url((item.get("url") or "").strip())
        if not url:
            raise ValueError("PageItem.url is empty")

        title = (item.get("title") or "").strip()
        content_text = (item.get("content") or "").strip()  # spider passes full text here

        page_type = item.get("page_type")
        is_placeholder = item.get("is_placeholder")
        source_url = item.get("source_url")

        row = self._get_page_row(url)
        if row:
            page_id, _old_title = row
            set_parts, set_vals = [], []

            if title:
                set_parts.append("title = %s")
                set_vals.append(title)

            if content_text:
                if self._pages_cols.get("content_text"):
                    set_parts.append("content_text = %s")
                    set_vals.append(content_text)
                elif self._pages_cols.get("content"):
                    set_parts.append("content = %s")
                    set_vals.append(content_text)

            if self._pages_cols.get("page_type"):
                set_parts.append("page_type = %s")
                set_vals.append(page_type)

            if self._pages_cols.get("is_placeholder"):
                set_parts.append("is_placeholder = %s")
                set_vals.append(bool(is_placeholder))

            if self._pages_cols.get("source_url"):
                set_parts.append("source_url = %s")
                set_vals.append(source_url)

            if set_parts:
                self.cur.execute(
                    f"UPDATE pages SET {', '.join(set_parts)} WHERE id = %s;",
                    tuple(set_vals + [page_id]),
                )
            return page_id

        # insert new
        cols = ["url", "title"]
        vals = [url, title]

        if self._pages_cols.get("content_text"):
            cols.append("content_text")
            vals.append(content_text)
        elif self._pages_cols.get("content"):
            cols.append("content")
            vals.append(content_text)

        if self._pages_cols.get("page_type"):
            cols.append("page_type")
            vals.append(page_type)
        if self._pages_cols.get("is_placeholder"):
            cols.append("is_placeholder")
            vals.append(bool(is_placeholder))
        if self._pages_cols.get("source_url"):
            cols.append("source_url")
            vals.append(source_url)

        placeholders = ", ".join(["%s"] * len(cols))
        self.cur.execute(
            f"INSERT INTO pages ({', '.join(cols)}) VALUES ({placeholders}) RETURNING id;",
            tuple(vals),
        )
        return self.cur.fetchone()[0]

    @staticmethod
    def _dedup_links(links):
        seen = set()
        out = []
        for l in links or []:
            href = normalize_url((l.get("href") or "").strip())
            if not href or href in seen:
                continue
            seen.add(href)
            out.append({"href": href, "is_internal": bool(l.get("is_internal"))})
        return out

    # ---------- topics ----------
    def _get_topic_id_by_url(self, url: str):
        if not self._has_tables.get("topics"):
            return None
        url = normalize_url((url or "").strip())
        if not url:
            return None
        self.cur.execute("SELECT id FROM topics WHERE url = %s;", (url,))
        row = self.cur.fetchone()
        return row[0] if row else None

    def _upsert_topic(self, item: TopicItem):
        if not self._has_tables.get("topics"):
            return

        name = (item.get("name") or "").strip()
        url = normalize_url((item.get("url") or "").strip())
        topic_type = item.get("topic_type")
        source_url = item.get("source_url")
        slug = (item.get("slug") or "").strip() or slugify(name)

        if not url:
            return

        existing_id = self._get_topic_id_by_url(url)
        if existing_id:
            set_parts, set_vals = [], []
            if name and self._topics_cols.get("name"):
                set_parts.append("name = %s")
                set_vals.append(name)
            if self._topics_cols.get("slug"):
                set_parts.append("slug = %s")
                set_vals.append(slug)
            if self._topics_cols.get("topic_type"):
                set_parts.append("topic_type = %s")
                set_vals.append(topic_type)
            if self._topics_cols.get("source_url"):
                set_parts.append("source_url = %s")
                set_vals.append(source_url)

            if set_parts:
                self.cur.execute(
                    f"UPDATE topics SET {', '.join(set_parts)} WHERE id = %s;",
                    tuple(set_vals + [existing_id]),
                )
            return

        # insert
        if not self._topics_cols.get("url"):
            raise RuntimeError("topics table has no 'url' column (required).")

        cols, vals = [], []
        if self._topics_cols.get("name"):
            cols.append("name")
            vals.append(name)
        if self._topics_cols.get("slug"):
            cols.append("slug")
            vals.append(slug)
        cols.append("url")
        vals.append(url)

        if self._topics_cols.get("topic_type"):
            cols.append("topic_type")
            vals.append(topic_type)
        if self._topics_cols.get("source_url"):
            cols.append("source_url")
            vals.append(source_url)

        placeholders = ", ".join(["%s"] * len(cols))
        self.cur.execute(
            f"INSERT INTO topics ({', '.join(cols)}) VALUES ({placeholders});",
            tuple(vals),
        )

    # ---------- topic_memberships ----------
    def _upsert_membership(self, item: TopicMembershipItem, spider):
        if not self._has_tables.get("topic_memberships"):
            return
        if not self._has_tables.get("topics"):
            return

        parent_url = normalize_url((item.get("parent_url") or "").strip())
        child_url = normalize_url((item.get("child_url") or "").strip())
        source_url = (item.get("source_url") or "").strip() or None

        if not parent_url or not child_url:
            return

        parent_id = self._get_topic_id_by_url(parent_url)
        child_id = self._get_topic_id_by_url(child_url)

        if not parent_id or not child_id:
            spider.logger.warning(
                "[PIPELINE] membership skipped (topic not found yet) | parent=%s child=%s",
                parent_url,
                child_url,
            )
            return

        parent_col = self._tm_cols["parent"]
        child_col = self._tm_cols["child"]
        src_col = self._tm_cols.get("source_url")

        # 1) try ON CONFLICT (requires unique/PK)
        try:
            if src_col:
                self.cur.execute(
                    f"""
                    INSERT INTO topic_memberships ({parent_col}, {child_col}, {src_col})
                    VALUES (%s, %s, %s)
                    ON CONFLICT ({parent_col}, {child_col})
                    DO UPDATE SET {src_col} = EXCLUDED.{src_col};
                    """,
                    (parent_id, child_id, source_url),
                )
            else:
                self.cur.execute(
                    f"""
                    INSERT INTO topic_memberships ({parent_col}, {child_col})
                    VALUES (%s, %s)
                    ON CONFLICT ({parent_col}, {child_col})
                    DO NOTHING;
                    """,
                    (parent_id, child_id),
                )
            return
        except psycopg2.Error as e:
            # 如果没有 unique/PK，会报 invalid_column_reference / undefined_object 等
            spider.logger.info(
                "[PIPELINE] membership ON CONFLICT failed (fallback to SELECT+INSERT) | err=%s",
                getattr(e, "pgerror", str(e))[:200],
            )
            self.conn.rollback()

        # 2) fallback: SELECT exists then INSERT (works without constraint)
        if src_col:
            self.cur.execute(
                f"SELECT 1 FROM topic_memberships WHERE {parent_col}=%s AND {child_col}=%s LIMIT 1;",
                (parent_id, child_id),
            )
            if self.cur.fetchone() is None:
                self.cur.execute(
                    f"INSERT INTO topic_memberships ({parent_col}, {child_col}, {src_col}) VALUES (%s, %s, %s);",
                    (parent_id, child_id, source_url),
                )
            else:
                # update source_url if provided
                if source_url:
                    self.cur.execute(
                        f"UPDATE topic_memberships SET {src_col}=%s WHERE {parent_col}=%s AND {child_col}=%s;",
                        (source_url, parent_id, child_id),
                    )
        else:
            self.cur.execute(
                f"SELECT 1 FROM topic_memberships WHERE {parent_col}=%s AND {child_col}=%s LIMIT 1;",
                (parent_id, child_id),
            )
            if self.cur.fetchone() is None:
                self.cur.execute(
                    f"INSERT INTO topic_memberships ({parent_col}, {child_col}) VALUES (%s, %s);",
                    (parent_id, child_id),
                )

    # ---------- main ----------
    def process_item(self, item, spider):
        try:
            with self.conn:
                # 1) topics
                if isinstance(item, TopicItem):
                    self._upsert_topic(item)
                    return item

                # 2) memberships
                if isinstance(item, TopicMembershipItem):
                    self._upsert_membership(item, spider)
                    return item

                # 3) pages
                if isinstance(item, PageItem):
                    page_id = self._upsert_page(item)

                    sections = item.get("sections") or []
                    images = item.get("images") or []
                    tables = item.get("tables") or []
                    content_text = (item.get("content") or "").strip()

                    if self.SKIP_OVERWRITE_IF_EMPTY:
                        if len(sections) == 0 and len(images) == 0 and len(tables) == 0 and len(content_text) == 0:
                            spider.logger.info(
                                "[PIPELINE] Skip overwrite (empty everything) | url=%s",
                                item.get("url"),
                            )
                            return item

                    # delete & rebuild per page
                    if self._has_tables.get("links"):
                        self.cur.execute("DELETE FROM links WHERE parent_page = %s;", (page_id,))
                    if self._has_tables.get("sections"):
                        self.cur.execute("DELETE FROM sections WHERE page_id = %s;", (page_id,))
                    if self._has_tables.get("images"):
                        self.cur.execute("DELETE FROM images WHERE page_id = %s;", (page_id,))
                    if self._has_tables.get("tables"):
                        self.cur.execute("DELETE FROM tables WHERE page_id = %s;", (page_id,))

                    sec_count, link_count, img_count, tbl_count = 0, 0, 0, 0

                    # sections + section links
                    if self._has_tables.get("sections"):
                        for s in sections:
                            sec_slug = s.get("slug")
                            sec_title = s.get("title")
                            sec_pos = s.get("position")
                            sec_html = s.get("html")
                            sec_text = s.get("text")

                            # choose content column
                            # your DB: sections(content,text); some schema uses (html,text)
                            if self._sections_cols.get("content"):
                                self.cur.execute(
                                    """
                                    INSERT INTO sections (page_id, slug, title, position, content, text)
                                    VALUES (%s, %s, %s, %s, %s, %s)
                                    RETURNING id;
                                    """,
                                    (page_id, sec_slug, sec_title, sec_pos, sec_html, sec_text),
                                )
                            elif self._sections_cols.get("html"):
                                self.cur.execute(
                                    """
                                    INSERT INTO sections (page_id, slug, title, position, html, text)
                                    VALUES (%s, %s, %s, %s, %s, %s)
                                    RETURNING id;
                                    """,
                                    (page_id, sec_slug, sec_title, sec_pos, sec_html, sec_text),
                                )
                            else:
                                # minimal: only meta + text
                                self.cur.execute(
                                    """
                                    INSERT INTO sections (page_id, slug, title, position, text)
                                    VALUES (%s, %s, %s, %s, %s)
                                    RETURNING id;
                                    """,
                                    (page_id, sec_slug, sec_title, sec_pos, sec_text),
                                )

                            section_id = self.cur.fetchone()[0]
                            sec_count += 1

                            if self._has_tables.get("links"):
                                links = self._dedup_links(s.get("links") or [])
                                if links:
                                    values = [(page_id, l["href"], bool(l["is_internal"]), section_id) for l in links]
                                    execute_values(
                                        self.cur,
                                        "INSERT INTO links (parent_page, href, is_internal, section_id) VALUES %s;",
                                        values,
                                    )
                                    link_count += len(values)

                    # images (optional)
                    if self._has_tables.get("images") and images:
                        img_cols = self._table_cols_cache["images"]
                        if {"page_id", "url"}.issubset(img_cols):
                            has_caption = "caption" in img_cols
                            values = []
                            for im in images:
                                u = (im.get("url") or "").strip()
                                if not u:
                                    continue
                                if has_caption:
                                    values.append((page_id, u, im.get("caption")))
                                else:
                                    values.append((page_id, u))
                            if values:
                                if has_caption:
                                    execute_values(self.cur, "INSERT INTO images (page_id, url, caption) VALUES %s;", values)
                                else:
                                    execute_values(self.cur, "INSERT INTO images (page_id, url) VALUES %s;", values)
                                img_count = len(values)
                        else:
                            spider.logger.warning("[PIPELINE] images table columns not supported, skip images insert.")

                    # tables (optional)
                    if self._has_tables.get("tables") and tables:
                        tb_cols = self._table_cols_cache["tables"]
                        if {"page_id", "html"}.issubset(tb_cols):
                            has_caption = "caption" in tb_cols
                            values = []
                            for tb in tables:
                                h = (tb.get("html") or "").strip()
                                if not h:
                                    continue
                                if has_caption:
                                    values.append((page_id, tb.get("caption"), h))
                                else:
                                    values.append((page_id, h))
                            if values:
                                if has_caption:
                                    execute_values(self.cur, "INSERT INTO tables (page_id, caption, html) VALUES %s;", values)
                                else:
                                    execute_values(self.cur, "INSERT INTO tables (page_id, html) VALUES %s;", values)
                                tbl_count = len(values)
                        else:
                            spider.logger.warning("[PIPELINE] tables table columns not supported, skip tables insert.")

                    spider.logger.info(
                        "[PIPELINE] DB write ok | page_id=%s | sections=%d links=%d images=%d tables=%d | url=%s",
                        page_id,
                        sec_count,
                        link_count,
                        img_count,
                        tbl_count,
                        item.get("url"),
                    )
                    return item

            return item
        except Exception as e:
            if self.conn:
                self.conn.rollback()
            spider.logger.error("[PIPELINE] DB write failed: %s", e, exc_info=True)
            raise
