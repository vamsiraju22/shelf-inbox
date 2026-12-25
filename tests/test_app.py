"""Checks for the parts most likely to break. Run with: python -m pytest"""
import json

import pytest
from fastapi.testclient import TestClient

import agent
import app as application
import config
import feeds
import llm
import mailbox
import store
import tools
import web
from clean import clean_html


def fake_llm(monkeypatch, replies):
    """Replace the LLM with a script, and record what each call was sent."""
    sent, script = [], iter(replies)

    def call(system, messages, model, json_reply=True, on_wait=None):
        sent.append([dict(m) for m in messages])
        reply = next(script)
        return reply if isinstance(reply, str) else json.dumps(reply)
    monkeypatch.setattr(llm, "call_llm", call)
    return sent


def step(name, **arguments):
    return {"reason": "because", "tool_name": name, "tool_arguments": arguments}


# ---------- the loop ----------

def test_loop_chains_tools_and_sends_full_history(monkeypatch, finshots):
    monkeypatch.setattr(web, "search", lambda q, d=None: [{"title": "Deal", "url": "https://x.com/a", "date": "", "extract": "e"}])
    monkeypatch.setattr(web, "read_page", lambda u: {"url": u, "title": "Deal", "date": "", "text": "same figure", "html": ""})
    sent = fake_llm(monkeypatch, [step("read_article", article_id="A-0001"), step("search_web", query="ice cream deal"),
                                  step("read_web_page", url="https://x.com/a"), {"answer": "They agree."}])
    events = []
    result = agent.run_agent("Do others agree?", finshots, emit=events.append)
    assert result["answer"] == "They agree." and result["calls"] == 4
    assert [len(m) for m in sent] == [1, 3, 5, 7]          # history grows on every call
    assert sent[3][:5] == sent[2]                          # and nothing earlier is changed
    assert "430 crore" not in sent[0][0]["content"] and "430 crore" in sent[1][2]["content"]
    assert [e["tool"] for e in events if e["type"] == "step"] == ["read_article", "search_web", "read_web_page"]


def test_follow_up_question_keeps_the_conversation(monkeypatch, finshots):
    fake_llm(monkeypatch, [step("read_article", article_id="A-0001"), {"answer": "64%"}])
    first = agent.run_agent("What stake?", finshots)
    sent = fake_llm(monkeypatch, [{"answer": "430 crore"}])
    agent.run_agent("And the price?", finshots, history=first["messages"])
    assert "What stake?" in sent[0][0]["content"] and "And the price?" in sent[0][-1]["content"]


def test_bad_json_and_unknown_tool_are_sent_back(monkeypatch):
    sent = fake_llm(monkeypatch, ["I will search now", step("google_it", q="x"), "```json\n{\"answer\": \"ok\"}\n```"])
    assert agent.run_agent("hi")["answer"] == "ok"
    assert "could not be read" in sent[1][-1]["content"]
    assert "Available tools" in sent[2][-1]["content"]


def test_loop_always_ends(monkeypatch):
    sent = fake_llm(monkeypatch, [step("search_notes", query="x")] * 20)
    result = agent.run_agent("hi")
    assert result["calls"] == agent.MAX_CALLS and "last reply" in sent[-1][-1]["content"]


# ---------- tools ----------

def test_errors_teach(finshots):
    context = tools.Context()
    run = lambda name, **a: tools.run_tool(name, a, context).get("error", "")
    assert "A-0042" in run("read_article", article_id="42")
    assert "needs query" in run("search_articles")
    assert "no input called" in run("search_articles", keyword="ice")
    assert "Finshots" in run("search_articles", query="zebra")
    assert "search_web" in run("read_web_page", url="https://made.up/page")


def test_inputs_are_corrected_and_search_finds(finshots):
    found = tools.run_tool("search_articles", {"query": "ice cream", "days_back": "7"}, tools.Context())
    assert found["articles"][0]["article_id"] == "A-0001"


@pytest.mark.parametrize("yes", [True, False])
def test_note_needs_approval(finshots, yes):
    result = tools.run_tool("save_note", {"title": "T", "text": "Idea", "article_id": "A-0001"},
                            tools.Context(approve=lambda *_: yes))
    assert ("saved" in result) is yes and len(store.notes()) == int(yes)


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://192.168.1.1/", "http://169.254.169.254/x", "file:///etc/passwd"])
def test_private_addresses_are_refused(url):
    with pytest.raises(web.WebError):
        web.check_public(url)


# ---------- logs ----------

def test_public_log_hides_private_things(monkeypatch, finshots, private_folder):
    config.save({"GMAIL_ADDRESS": "someone@gmail.com", "GEMINI_API_KEY": "secret-key-123"})
    store.add_note("Secret plan", "buy a boat")
    fake_llm(monkeypatch, [step("read_article", article_id="A-0001"), step("search_notes", query="boat"),
                           step("save_note", title="t", text="hush hush"), {"answer": "Mail someone@gmail.com, secret-key-123"}])
    agent.run_agent("Question", finshots, context=tools.Context(approve=lambda *_: True))
    public = next((private_folder / "logs").glob("*.md")).read_text()
    for secret in ("someone@gmail.com", "secret-key-123", "buy a boat", "hush hush", "It grew fast. " * 30):
        assert secret not in public
    assert "LLM calls: 4" in public and "read_article, search_notes, save_note" in public
    assert len(list((private_folder / "logs" / "private").glob("*.json"))) == 1


# ---------- cleaning ----------

def test_newsletter_html_is_cleaned():
    page = clean_html("""<html><head><style>p{}</style></head><body><div style="display:none">hidden preview</div>
      <table><tr><td><h1>Title</h1><p>Hello <b>big</b> <a href="https://a.com/x">link</a>
      <a href="javascript:alert(1)">bad</a></p><script>alert(1)</script><img src="https://t.co/p.gif" width="1">
      <img src="https://a.com/chart.png" onerror="alert(1)"></td></tr></table>
      <p>&lt;img src=x onerror=alert(1)&gt;</p><p><a href="https://a.com/u">Unsubscribe</a> here</p></body></html>""")
    for gone in ("hidden preview", "<script", "javascript:", "p.gif", "onerror=\"", "<img src=x", "Unsubscribe"):
        assert gone not in page["html"]
    assert "<h2>Title</h2>" in page["html"] and 'data-src="https://a.com/chart.png"' in page["html"]


def test_digest_is_marked_as_links():
    digest = "".join(f'<p><a href="https://m.com/{i}">A headline about something interesting {i}</a></p>' for i in range(30))
    assert clean_html(digest)["is_links"]
    assert not clean_html("<p>" + "A full paragraph of story text. " * 40 + "</p>")["is_links"]


# ---------- Gmail, with a stand-in mailbox ----------

class FakeGmail:
    """Answers like Gmail's IMAP server, with replies in a different order than asked."""
    mails = {b"11": ("901", "Finshots <morning@finshots.in>", "Story one", "List-Unsubscribe: <https://f.in/u>\r\n"),
             b"12": ("902", "=?utf-8?q?Fin=C2=ADshots?= <morning@finshots.in>", "Story two", "List-Unsubscribe: <https://f.in/u>\r\n"),
             b"13": ("903", "A Friend <friend@gmail.com>", "Lunch?", "")}

    def __init__(self, *_, **__):
        self.log = []

    def login(self, *_): pass
    def logout(self): pass

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\All \\HasNoChildren) "/" "[Gmail]/All Mail"']

    def select(self, folder, readonly=False):
        assert folder == '"[Gmail]/All Mail"' and readonly
        return "OK", [b"3"]

    def uid(self, command, *args):
        self.log.append(args)
        if command == "SEARCH":
            return "OK", [b"11 12 13"]
        data = []
        for uid in reversed(args[0].encode().split(b",")):
            message_id, sender, subject, extra = self.mails[uid]
            head = f"From: {sender}\r\nSubject: {subject}\r\nDate: Fri, 25 Dec 2026 09:18:00 +0530\r\n{extra}"
            body = "Content-Type: text/html; charset=utf-8\r\n\r\n<p>" + "Story text. " * 80 + "</p>"
            data += [(b"1 (X-GM-MSGID %s UID %s BODY[] {9}" % (message_id.encode(), uid), (head + body).encode()), b")"]
        return "OK", data


def test_gmail_discovery_and_fetch(monkeypatch):
    config.save({"GMAIL_ADDRESS": "me@gmail.com", "GMAIL_APP_PASSWORD": "abcd efgh ijkl mnop"})
    assert config.get("GMAIL_APP_PASSWORD") == "abcdefghijklmnop"
    monkeypatch.setattr(mailbox.imaplib, "IMAP4_SSL", FakeGmail)
    found = mailbox.find_subscriptions()
    assert [(s["address"], s["mails"]) for s in found] == [("morning@finshots.in", 2)]
    store.upsert_source("mail", "morning@finshots.in", "Finshots", selected=1)
    with mailbox.gmail() as box:
        assert mailbox.fetch_source(box, store.sources()[0]) == 2     # the friend's mail is left out
        assert mailbox.fetch_source(box, store.sources()[0]) == 0     # nothing is saved twice
    assert {a["title"] for a in store.article_cards()} == {"Story one", "Story two"}


def test_feed_is_found_from_the_blog_address(monkeypatch):
    rss = b"""<rss version="2.0"><channel><title>My Blog</title><item><title>Post</title><link>https://b.com/1</link>
      <guid>1</guid><pubDate>Fri, 25 Dec 2026 04:00:00 GMT</pubDate><description>Short teaser</description></item></channel></rss>"""
    home = b'<html><head><link rel="alternate" type="application/rss+xml" href="/feed"></head></html>'
    monkeypatch.setattr(web, "download", lambda url: (url, rss if url.endswith("/feed") else home))
    assert feeds.add_feed("b.com")["name"] == "My Blog"
    assert feeds.fetch_feed(store.sources()[0]) == 1
    assert store.article(1)["url"] == "https://b.com/1"


# ---------- the local server ----------

def test_server_is_private():
    outside = TestClient(application.app, base_url="http://127.0.0.1")
    assert outside.get("/api/state").status_code == 403
    assert TestClient(application.app, base_url="http://evil.com").get("/").status_code == 403


def test_discover_then_ask_through_the_server(monkeypatch, finshots):
    client = TestClient(application.app, base_url="http://127.0.0.1", headers={"X-Token": application.TOKEN})
    config.save({"GEMINI_API_KEY": "k" * 10})
    monkeypatch.setattr(mailbox, "find_subscriptions", lambda progress: [
        {"address": "a@neuron.com", "name": "The Neuron", "mails": 9, "last_seen": "", "subjects": ["AI today"]},
        {"address": "b@shop.com", "name": "Shop", "mails": 3, "last_seen": "", "subjects": ["50% off"]}])
    fake_llm(monkeypatch, [[{"n": 1, "kind": "reading", "topic": "AI & Tech"}, {"n": 2, "kind": "offer", "topic": "Other"}]])
    client.post("/api/discover")
    verdicts = {s["name"]: s["verdict"] for s in client.get("/api/state").json()["sources"]}
    assert verdicts == {"Finshots": "reading", "The Neuron": "reading", "Shop": "offer"}
    assert "k" * 10 not in client.get("/api/state").text

    fake_llm(monkeypatch, ["not json", step("read_article", article_id="A-0001"), {"answer": "64%"}])
    events = [json.loads(line) for line in client.post("/api/ask", json={"question": "Stake?", "article_id": 1}).text.splitlines()]
    assert events[-1]["answer"] == "64%"
    saved = client.get("/api/articles/1").json()["chat"]["view"][0]     # the whole chain is kept, not only the answer
    assert saved["calls"] == 3 and [s["call"] for s in saved["steps"]] == [1, 2]
    assert saved["steps"][1]["tool"] == "read_article" and "430 crore" in saved["steps"][1]["result"]["text"]


# ---------- the two LLM services, against a stand-in server ----------

@pytest.fixture
def llm_server(monkeypatch):
    """A tiny local server that answers in each company's format and records what it was sent."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    seen, statuses = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, body))
            status = statuses.pop(0) if statuses else 200
            if "generateContent" in self.path:
                reply = {"candidates": [{"content": {"role": "model", "parts": [{"text": '{"answer": "g"}'}]}, "finishReason": "STOP"}]}
            else:
                reply = {"id": "m", "type": "message", "role": "assistant", "model": body["model"], "stop_reason": "end_turn",
                         "content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": '{"answer": "c"}'}],
                         "usage": {"input_tokens": 1, "output_tokens": 1}}
            if status != 200:
                reply = {"type": "error", "error": {"type": "rate_limit_error", "code": status, "message": "slow down", "status": "X"}}
            data = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_): pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", url)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
    config.save({"GEMINI_API_KEY": "g" * 10, "ANTHROPIC_API_KEY": "c" * 10})
    yield seen, statuses
    server.shutdown()


HISTORY = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "{}"}, {"role": "user", "content": "result"}]


def test_gemini_gets_the_history_and_retries_when_busy(llm_server, monkeypatch):
    seen, statuses = llm_server
    statuses.append(429)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    waits = []
    assert llm.call_llm("rules", HISTORY, "gemini-3.5-flash-lite", on_wait=waits.append) == '{"answer": "g"}'
    path, body = seen[-1]
    assert "gemini-3.5-flash-lite" in path and waits == [8] and len(seen) == 2
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user"]
    assert body["generationConfig"]["responseMimeType"] == "application/json"


def test_claude_gets_the_history(llm_server):
    seen, _ = llm_server
    assert llm.call_llm("rules", HISTORY, "claude-haiku-5-5") == '{"answer": "c"}'
    assert seen[-1][1]["system"] == "rules" and len(seen[-1][1]["messages"]) == 3
