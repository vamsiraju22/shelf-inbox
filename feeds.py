"""Blogs that don't email you: read their RSS feed."""
import calendar
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import feedparser
from bs4 import BeautifulSoup

import store
import web
from clean import clean_html


def _load(url: str):
    final_url, content = web.download(url)
    return final_url, content, feedparser.parse(content)


def add_feed(url: str) -> dict:
    """Accepts a feed link or just the blog's address, and finds the feed itself."""
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    final_url, content, feed = _load(url)
    if not feed.entries:
        link = BeautifulSoup(content, "lxml").find(
            "link", rel="alternate", type=lambda t: t in ("application/rss+xml", "application/atom+xml"))
        if not link or not link.get("href"):
            raise web.WebError("No feed found at that address. Look for an RSS link on the blog and paste that.")
        final_url, content, feed = _load(urljoin(final_url, link["href"]))
        if not feed.entries:
            raise web.WebError("That blog's feed is empty.")
    name = feed.feed.get("title") or urlparse(final_url).hostname
    source_id = store.upsert_source("feed", final_url, name, topic="Blogs", verdict="reading", selected=1)
    store.select_source(source_id, True)
    return {"id": source_id, "name": name}


def fetch_feed(source: dict, limit: int = 20) -> int:
    """Save new posts from one feed. Returns how many were new."""
    _, _, feed = _load(source["address"])
    new = 0
    for entry in feed.entries[:limit]:
        body = entry.content[0].value if entry.get("content") else entry.get("summary", "")
        stamp = entry.get("published_parsed") or entry.get("updated_parsed")
        date = datetime.fromtimestamp(calendar.timegm(stamp), timezone.utc) if stamp else datetime.now(timezone.utc)
        link = entry.get("link", "")
        new += store.add_article(source["id"], entry.get("id") or link or entry.get("title", ""),
                                 entry.get("title") or "(no title)", date.isoformat(timespec="seconds"),
                                 link if link.startswith(("http://", "https://")) else "", clean_html(body))
    store.mark_fetched(source["id"])
    return new


def fill_short_post(article: dict) -> dict:
    """Many feeds hold only a teaser. Fetch the full post once, when it is first needed."""
    if article["source_kind"] == "feed" and article["url"] and (article["words"] or 0) < 150:
        try:
            page = web.read_page(article["url"])
        except web.WebError:
            return article  # keep the teaser; the reader still links to the post
        content = clean_html(page["html"])
        if content["words"] > (article["words"] or 0):
            store.replace_content(article["id"], content)
            return store.article(article["id"])
    return article
