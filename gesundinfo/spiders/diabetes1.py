def parse_typ1(self, response):
    # Title: Prioritize h1 tags within the main section to avoid capturing header titles.
    page_title = response.css("main h1::text").get(default="").strip()
    if not page_title:
        page_title = response.url

    menu = []

    # Keep it within the main content area as much as possible, avoiding navigation in headers or footers.
    for a in response.css("main nav a[href]"):
        href_raw = (a.attrib.get("href") or "").strip()
        if not href_raw:
            continue

        # Text stability: Combine all text to prevent `get()` from returning `None`.
        name = " ".join(t.strip() for t in a.css("::text").getall() if t.strip())
        if not name:
            continue

        # Table of Contents (TOC) typically consists of anchor links (#...); retain only these while filtering out site-wide menus.
        if not (href_raw.startswith("#") or href_raw.startswith(response.url + "#")):
            continue

        link = response.urljoin(href_raw)  # Retain the fragment for “trace to the position within the page”
        menu.append({"name": name, "url": link})

    yield {
        "page_title": page_title,
        "menu": menu,
    }
