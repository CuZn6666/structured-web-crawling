# gesundinfo/items.py
import scrapy


class PageItem(scrapy.Item):
    url = scrapy.Field()
    title = scrapy.Field()

    # legacy field (some spiders may still use it)
    content = scrapy.Field()

    # preferred dual fields
    content_html = scrapy.Field()
    content_text = scrapy.Field()

    # Optional metadata
    page_type = scrapy.Field()        # content | topic_landing | topics_overview | az_index | az_letter | other
    is_placeholder = scrapy.Field()   # True if only seeded, not fully extracted
    source_url = scrapy.Field()       # where we discovered this page

    sections = scrapy.Field()         # list[dict]
    links = scrapy.Field()            # list[dict]  (page-level links)
    images = scrapy.Field()           # list[dict]
    tables = scrapy.Field()           # list[dict]


class TopicItem(scrapy.Item):
    name = scrapy.Field()
    slug = scrapy.Field()
    url = scrapy.Field()              # landing/content URL for this topic/term
    topic_type = scrapy.Field()       # themengebiet | term
    source_url = scrapy.Field()       # which index page it came from


class TopicMembershipItem(scrapy.Item):
    parent_url = scrapy.Field()       # themengebiet url
    child_url = scrapy.Field()        # term url
    source_url = scrapy.Field()       # which page created this relation
