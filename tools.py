"""The agent's six tools. Five only read. save_note changes something, so it waits for the user's click.

Each tool has a name, a description and described inputs, which the LLM sees. Errors say what to do next.
"""
import re
from dataclasses import dataclass, field
from typing import Callable

import feeds
import store
import web

MAX_ARTICLE = 24_000  # characters sent to the LLM
MAX_PAGE = 12_000


class ToolError(Exception):
    """A mistake the LLM can fix. The message is sent back to it."""


@dataclass
class Context:
    """What one conversation allows. approve(title, text) asks the user and returns True or False."""
    approve: Callable[[str, str], bool] = lambda title, text: False
    seen_urls: set[str] = field(default_factory=set)

    def remember_links(self, text: str):
        self.seen_urls.update(url.rstrip(".,;:!?") for url in re.findall(r"https?://[^\s<>\"'()\[\]]+", text))


TOOLS: dict[str, dict] = {}


def tool(description: str, **parameters):
    """Register a function as a tool, together with the schema the LLM sees."""
    def register(function):
        TOOLS[function.__name__] = {"run": function, "description": description, "parameters": parameters}
        return function
    return register


def text_input(description, example, required=True):
    return {"type": "string", "description": description, "example": example, "required": required}


def number_input(description, example, low, high, required=False):
    return {"type": "integer", "description": description, "example": example, "required": required,
            "minimum": low, "maximum": high}


# ---------- the tools ----------

@tool("Search the user's saved newsletter articles by keyword. Returns up to 5 matches, best first. "
      "It returns titles only; call read_article for the content.",
      query=text_input("One to four keywords, not a sentence", "ice cream"),
      source=text_input("Limit to one newsletter by name", "Finshots", required=False),
      days_back=number_input("How many days back to look. Default 30", 30, 1, 365))
def search_articles(context, query, source="", days_back=30):
    found = store.search_articles(query, source, days_back)
    if not found:
        names = ", ".join(s["name"] for s in store.sources(selected_only=True)[:15]) or "none yet"
        raise ToolError(f"No article matched. Try one keyword or a larger days_back. Newsletters available: {names}.")
    return {"articles": [{"article_id": store.article_code(a["id"]), "source": a["source"], "date": a["date"][:10],
                          "title": a["title"], "headlines_only": bool(a["is_links"])} for a in found]}


@tool("Read one newsletter article in full.",
      article_id=text_input("An id from search_articles or from the open article", "A-0042"))
def read_article(context, article_id):
    number = store.parse_code(article_id, "A")
    if number is None:
        raise ToolError("article_id must look like A-0042. Call search_articles to get one.")
    article = store.article(number)
    if article is None:
        raise ToolError(f"There is no article {article_id}. Call search_articles to get a valid id.")
    article = feeds.fill_short_post(article)
    context.remember_links(article["html"] or "")
    result = {"article_id": article["code"], "source": article["source"], "date": article["date"][:10],
              "title": article["title"], "text": article["text"][:MAX_ARTICLE]}
    if article["url"]:
        context.seen_urls.add(article["url"])
        result["url"] = article["url"]
    if len(article["text"]) > MAX_ARTICLE:
        result["note"] = "The end of this long article was cut."
    return result


@tool("Search the web for other reports, checks or later news. Returns up to 5 results with a title, url, date "
      "and short extract. Call read_web_page to read one properly.",
      query=text_input("A short search query, with names and a figure or date if useful",
                       "Kwality Wall's Go Zero stake valuation"),
      recent_days=number_input("Only results from the last N days. Leave out for any date", 7, 1, 365))
def search_web(context, query, recent_days=None):
    results = web.search(query, recent_days)
    if not results:
        raise ToolError("No web results. Use fewer words, or leave out recent_days.")
    context.seen_urls.update(r["url"] for r in results)
    return {"results": results}


@tool("Read the main text of one web page.",
      url=text_input("A url exactly as given by search_web, an article or the user", "https://example.com/story"))
def read_web_page(context, url):
    # Only known links: a trick in an article can't make the agent invent an address that carries private notes.
    if url not in context.seen_urls:
        raise ToolError("Use a url exactly as it appeared in search_web results, an article or the user's question. "
                        "Call search_web to find one.")
    page = web.read_page(url)
    context.remember_links(page["html"])
    return {"url": page["url"], "title": page["title"], "date": page["date"], "text": page["text"][:MAX_PAGE]}


@tool("Search the notes and ideas the user has saved. Returns up to 5 matches.",
      query=text_input("One to four keywords", "quick commerce"))
def search_notes(context, query):
    found = store.search_notes(query)
    if not found:
        raise ToolError("No notes matched. Try one other keyword, or continue without them.")
    return {"notes": [{"note_id": n["code"], "title": n["title"], "text": n["text"][:2000],
                       "about_article": n["article_title"], "date": n["created"][:10]} for n in found]}


@tool("Save a note or idea for the user. Use it only when the user asks to save something. "
      "The user sees the note and must approve it.",
      title=text_input("A short title", "Ice cream is becoming a quick commerce fight"),
      text=text_input("The note itself, in the user's voice, with sources", "Go Zero grew through ..."),
      article_id=text_input("The article this note is about", "A-0042", required=False))
def save_note(context, title, text, article_id=""):
    if not text.strip():
        raise ToolError("Text is empty. Write the note first.")
    number = None
    if article_id:
        number = store.parse_code(article_id, "A")
        if number is None or store.article(number) is None:
            raise ToolError("article_id must be an existing id such as A-0042. Leave it out if unsure.")
    if not context.approve(title, text):
        raise ToolError("The user chose not to save this note. Do not try again; finish with your answer.")
    return {"saved": store.note_code(store.add_note(title, text, number))}


# ---------- what the LLM sees, and the checks before a tool runs ----------

def schemas() -> list[dict]:
    listed = []
    for name, spec in TOOLS.items():
        properties = {p: {k: v for k, v in rule.items() if k != "required"} for p, rule in spec["parameters"].items()}
        required = [p for p, rule in spec["parameters"].items() if rule["required"]]
        listed.append({"name": name, "description": spec["description"],
                       "parameters": {"type": "object", "properties": properties, "required": required}})
    return listed


def _check(name: str, arguments: dict) -> dict:
    """Compare the LLM's inputs with the schema and explain any mistake."""
    rules = TOOLS[name]["parameters"]
    if not isinstance(arguments, dict):
        raise ToolError(f'tool_arguments must be an object, for example {{"{next(iter(rules))}": ...}}.')
    unknown = set(arguments) - set(rules)
    if unknown:
        raise ToolError(f"{name} has no input called {', '.join(sorted(unknown))}. Its inputs are: {', '.join(rules)}.")
    checked = {}
    for key, rule in rules.items():
        value = arguments.get(key)
        if value is None or value == "":
            if rule["required"]:
                raise ToolError(f"{name} needs {key}: {rule['description']}. Example: {rule['example']!r}.")
            continue
        if rule["type"] == "integer":
            try:
                value = int(value)
            except (TypeError, ValueError):
                raise ToolError(f"{key} must be a whole number. Example: {rule['example']}.") from None
            value = max(rule["minimum"], min(rule["maximum"], value))
        elif not isinstance(value, str):
            raise ToolError(f"{key} must be text. Example: {rule['example']!r}.")
        checked[key] = value
    return checked


def run_tool(name: str, arguments: dict, context: Context) -> dict:
    """Run one tool. Always returns a dict: a result, or {"error": "what to do next"}."""
    if name not in TOOLS:
        return {"error": f"There is no tool called {name}. Available tools: {', '.join(TOOLS)}."}
    try:
        return TOOLS[name]["run"](context, **_check(name, arguments))
    except (ToolError, web.WebError) as error:
        return {"error": str(error)}
    except Exception as error:  # a bug in a tool should not end the conversation
        return {"error": f"{name} failed unexpectedly ({type(error).__name__}). Try a different step."}
