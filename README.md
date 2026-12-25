# Inbox Shelf

A Mac app that collects the newsletters buried in your Gmail, lets you read and save them in one place, and has an
agent that answers questions about them using your articles, your notes and the web.

A plain LLM can't do this: it can't see your mail or your notes, and it doesn't know today's news.

## Start

1. Double-click `run.command`. The first run sets up Python packages in `.venv` (needs Python 3.11 or newer).
   If macOS blocks it, open Terminal, type `bash `, drag `run.command` into the window and press Return.
2. On the **Setup** screen, paste your Gmail address, a [Gmail app password](https://myaccount.google.com/apppasswords),
   a [Gemini key](https://aistudio.google.com/apikey) and a free [Tavily key](https://app.tavily.com) for web search.
   A Claude key is optional.
3. On **Subscriptions**, press *Find newsletters*, tick what you want, then press *Read these*.

New articles are collected each time the app opens, and when you press *Refresh*.

## How the agent works

```text
question -> LLM -> tool -> result -> LLM -> tool -> result -> LLM -> answer
```

- The LLM chooses one tool at a time and replies in JSON, with a short reason for the step.
- Python runs the tool and adds the result to the history. **Every LLM call carries the full history.**
- The Ask panel shows each step: the reason, the tool, its inputs and its result. The loop stops after 8 LLM calls.
- Finding and collecting newsletters is ordinary code, because those steps never change.

| Tool | What it does |
| --- | --- |
| `search_articles` | Finds saved newsletter articles by keyword |
| `read_article` | Reads one article in full |
| `search_web` | Searches the web (Tavily) |
| `read_web_page` | Reads one web page |
| `search_notes` | Searches your notes and ideas |
| `save_note` | Saves a note, only after you click *Save note* |

The LLM is Gemini 3.5 Flash-Lite, or Claude Haiku 5.5 from the dropdown.

## Examples and the tools each one used

From the real logs in `logs/`. The first two are the runs in the demo video.

| Question | Tools used | LLM calls | Log |
| --- | --- | --- | --- |
| What are others reporting about this, and do they agree? (Kwality Wall's and Go Zero article open) | `read_article`, `search_web`, `read_web_page` (wrong link, refused), `read_web_page` | 5 | [log](logs/2026-12-26_011712_what-are-others-reporting-about-this.md) |
| What did my newsletters say about AI this week? | `search_articles`, `read_article` | 3 | [log](logs/2026-12-26_011926_what-did-my-newsletters-say-about.md) |
| What are others reporting about this, and do they agree? (an earlier run) | `read_article`, `search_web`, `read_web_page` | 5, one repeated because the reply was not valid JSON | [log](logs/2026-12-26_003927_what-are-others-reporting-about-this.md) |

## Files

| File | Job |
| --- | --- |
| `agent.py` | The loop. Also runs in the terminal: `.venv/bin/python agent.py "your question"` |
| `tools.py` | The six tools, their schemas and error messages |
| `prompts.py` | Every instruction the LLM gets |
| `llm.py` | Calls Gemini or Claude |
| `mailbox.py` | Reads Gmail and finds the newsletters |
| `feeds.py`, `web.py` | Blog feeds, web search and web pages |
| `clean.py` | Turns newsletter HTML into clean, safe text |
| `store.py` | Articles, notes and chats in one SQLite file |
| `runlog.py` | Writes a log for every question |
| `app.py`, `web/index.html` | The window and its screens |

Run the checks with `.venv/bin/pip install pytest && .venv/bin/python -m pytest`.

## Privacy

- Gmail is opened read-only. The app can't send, delete or mark mail.
- To find newsletters, the app reads mail headers only. Sender names and three subject lines per sender go to the LLM,
  which separates reading from offers. Full mails are read only for newsletters you tick.
- Questions send the articles and notes the agent opens to the LLM you picked. Google can use text sent on
  Gemini's free tier to improve its products.
- `.env` (keys), `data/` (articles, notes) and `logs/private/` (exact LLM messages) are ignored by Git.
- `logs/*.md` are cleaned: long texts are cut, and notes, keys and email addresses are hidden. Your questions and the
  answers are kept, so read each log before you publish it.
