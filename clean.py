"""Turn messy newsletter HTML into clean, safe article HTML and plain text."""
import re
from html import escape

from bs4 import BeautifulSoup, Comment, NavigableString

SKIP = {"script", "style", "head", "title", "meta", "link", "noscript", "svg", "form", "iframe", "object"}
INLINE = {"a", "b", "strong", "i", "em", "span", "font", "u", "small", "sup", "sub", "code", "mark", "s",
          "label", "abbr", "time", "center"}
HEADINGS = {"h1": "h2", "h2": "h2", "h3": "h3", "h4": "h3", "h5": "h3", "h6": "h3"}
FOOTER = re.compile(r"unsubscribe|view (this|it|in|email)[\w ]* (in|browser|online)|manage (your )?"
                    r"(email |subscription )?preferences|update your preferences|read (in|on) (the )?(app|browser)",
                    re.I)
HIDDEN = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|max-height\s*:\s*0(px)?\s*(;|$)|"
                    r"font-size\s*:\s*0(px)?\s*(;|$)", re.I)
INVISIBLE = re.compile("[\u200b-\u200f\u2060\u00ad\u034f\ufeff\u2007\u061c]")


def _safe_link(url: str) -> str:
    url = (url or "").strip()
    return url if re.match(r"https?://", url, re.I) else ""


class _Cleaner:
    """Walks the HTML once and keeps only headings, paragraphs, lists, quotes, links and images."""

    def __init__(self):
        self.blocks: list[tuple[str, str, str, int]] = []  # tag, html, text, characters inside links
        self._reset()

    def _reset(self):
        self.html, self.text, self.linked = [], [], 0

    def flush(self, tag: str):
        text = re.sub(r"\s+", " ", "".join(self.text)).strip()
        html = re.sub(r"\s+", " ", "".join(self.html)).strip()
        if text or "<img" in html:
            self.blocks.append((tag, html, text, self.linked))
        self._reset()

    def walk(self, node, tag="p", href="", bold=False, italic=False):
        for child in node.children:
            if isinstance(child, Comment):
                continue
            if isinstance(child, NavigableString):
                self._add_text(INVISIBLE.sub("", str(child)), href, bold, italic)
                continue
            name = child.name.lower()
            if name in SKIP or HIDDEN.search(child.get("style") or ""):
                continue
            if name == "br":
                self.html.append("<br>")
                self.text.append(" ")
            elif name == "img":
                self._add_image(child)
            elif name in INLINE:
                self.walk(child, tag, _safe_link(child.get("href")) if name == "a" else href,
                          bold or name in ("b", "strong"), italic or name in ("i", "em"))
            else:
                self.flush(tag)
                inner = HEADINGS.get(name) or (name if name in ("li", "blockquote") else tag)
                self.walk(child, inner, href, bold, italic)
                self.flush(inner)

    def _add_text(self, text, href, bold, italic):
        if not text:
            return
        html = escape(text)
        if text.strip():
            if bold:
                html = f"<strong>{html}</strong>"
            if italic:
                html = f"<em>{html}</em>"
            if href:
                html = f'<a href="{escape(href)}" target="_blank" rel="noreferrer">{html}</a>'
                self.linked += len(text.strip())
        self.html.append(html)
        self.text.append(text)

    def _add_image(self, img):
        # Images can be tracking pixels, so the address goes in data-src and loads only on request.
        src = _safe_link(img.get("src"))
        size = [re.sub(r"\D", "", str(img.get(side) or "")) for side in ("width", "height")]
        if src and not any(s and int(s) < 60 for s in size):
            self.html.append(f'<img data-src="{escape(src)}" alt="{escape(img.get("alt") or "")}">')


def clean_html(raw: str) -> dict:
    """Return {html, text, words, is_links}. is_links marks digests that hold only headlines and links."""
    soup = BeautifulSoup(raw or "", "lxml")
    cleaner = _Cleaner()
    cleaner.walk(soup.body or soup)
    cleaner.flush("p")
    blocks = [b for b in cleaner.blocks if not (len(b[2]) < 300 and FOOTER.search(b[2]))]

    parts, in_list = [], False
    for tag, html, _, _ in blocks:
        if (tag == "li") != in_list:
            parts.append("</ul>" if in_list else "<ul>")
            in_list = not in_list
        parts.append(f"<{tag}>{html}</{tag}>")
    if in_list:
        parts.append("</ul>")

    text = "\n\n".join(b[2] for b in blocks if b[2])
    words = len(text.split())
    linked_share = sum(b[3] for b in blocks) / max(1, len(text))
    longest = max((len(b[2]) for b in blocks), default=0)
    return {"html": "\n".join(parts), "text": text, "words": words,
            "is_links": words < 120 or linked_share > 0.45 or longest < 100}


def clean_text(raw: str) -> dict:
    """Same result for a plain-text mail."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", raw or "") if p.strip()]
    linked = [re.sub(r"(https?://[^\s<>\"]+)", r'<a href="\1">\1</a>', escape(p)) for p in paragraphs]
    return clean_html("".join(f"<p>{p}</p>" for p in linked))


def excerpt(text: str, length: int = 220) -> str:
    """First real sentences of the article, for its card."""
    paragraphs = [p for p in text.split("\n\n") if len(p) > 60] or [text]
    short = " ".join(paragraphs)[: length + 1]
    return short if len(short) <= length else short[:length].rsplit(" ", 1)[0] + "…"
