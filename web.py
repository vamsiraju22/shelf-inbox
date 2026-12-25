"""The two ways this app touches the web: search it, and read one page."""
import ipaddress
import re
import socket
from datetime import date, timedelta
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura

import config

MAX_BYTES = 4_000_000
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) InboxShelf/1.0",
           "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.5"}


class WebError(Exception):
    """A message that tells the reader (or the LLM) what to do next."""


def check_public(url: str):
    """Refuse anything but ordinary public websites, so a page can't send us to this Mac or home network."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise WebError("The url must start with https://.")
    try:
        found = {info[4][0] for info in socket.getaddrinfo(parts.hostname, None)}
    except OSError as error:
        raise WebError(f"Could not find the website {parts.hostname}. Check the url.") from error
    if not all(ipaddress.ip_address(ip.split("%")[0]).is_global for ip in found):
        raise WebError("That address is on a private network. Use a public web page.")


def download(url: str) -> tuple[str, bytes]:
    """Fetch a page, checking every redirect. Returns the final url and its content."""
    try:
        with httpx.Client(timeout=20, headers=BROWSER, follow_redirects=False) as client:
            for _ in range(6):
                check_public(url)
                with client.stream("GET", url) as response:
                    if response.is_redirect:
                        url = urljoin(url, response.headers["location"])
                        continue
                    if response.status_code >= 400:
                        raise WebError(f"This page refused the request (code {response.status_code}). "
                                       "Pick another link from the search results.")
                    content = b""
                    for chunk in response.iter_bytes():
                        content += chunk
                        if len(content) > MAX_BYTES:
                            break
                    return url, content
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        raise WebError("This page did not load. Pick another link from the search results.") from error
    raise WebError("This page redirects too many times. Pick another link.")


def read_page(url: str) -> dict:
    """Title, date, text and HTML of the main article on a page."""
    final_url, content = download(url)
    page = trafilatura.bare_extraction(content, url=final_url, with_metadata=True)
    if page is None or len(page.text or "") < 200:
        raise WebError("This page has no readable article; it may need a login. "
                       "Pick another link from the search results.")
    html = trafilatura.extract(content, url=final_url, output_format="html", include_links=True) or ""
    return {"url": final_url, "title": page.title or "", "date": page.date or "", "text": page.text, "html": html}


def search(query: str, recent_days: int | None = None, max_results: int = 5) -> list[dict]:
    """Search the web through Tavily."""
    key = config.get("TAVILY_API_KEY")
    if not key:
        raise WebError("Web search has no key yet. Answer from the articles and say the web was not checked.")
    body = {"query": query, "search_depth": "basic", "max_results": max_results, "include_published_date": True}
    if recent_days:
        body["start_date"] = (date.today() - timedelta(days=recent_days)).isoformat()
    try:
        response = httpx.post("https://api.tavily.com/search", json=body, timeout=30,
                              headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as error:
        raise WebError("Web search did not respond. Try once more, or say the web was not checked.") from error
    if response.status_code == 401:
        raise WebError("The Tavily key was refused. Say the web was not checked, and that the key needs fixing.")
    if response.status_code in (429, 432, 433):
        raise WebError("Search limit reached. Answer from the article and say the web was not checked.")
    if response.status_code >= 400:
        raise WebError("Web search could not handle that query. Try a shorter one.")
    return [{"title": r.get("title") or "", "url": r["url"], "date": r.get("published_date") or "",
             "extract": re.sub(r"\s+", " ", r.get("content") or "")[:500]}
            for r in response.json().get("results", [])]
