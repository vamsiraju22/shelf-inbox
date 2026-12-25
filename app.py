"""Inbox Shelf: starts a private server on this Mac and shows it in an app window.

    python app.py             open the window
    python app.py --browser   open in your browser instead
"""
import argparse
import json
import queue
import secrets
import socket
import threading
import time
import uuid
import webbrowser

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

import agent
import config
import feeds
import llm
import mailbox
import prompts
import store
import tools
import web

TOKEN = secrets.token_urlsafe(24)  # only the app's own page knows it, so other websites can't call us
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
approvals: dict[str, queue.Queue] = {}
stops: dict[str, threading.Event] = {}
mail_lock = threading.Lock()


def only_our_page(x_token: str = Header("")):
    if not secrets.compare_digest(x_token.encode(), TOKEN.encode()):
        raise HTTPException(403, "Open this through the Inbox Shelf window.")


api = Depends(only_our_page)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.hostname not in ("127.0.0.1", "localhost"):
        return JSONResponse({"detail": "Local use only."}, 403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; "
        "img-src https: http: data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(mailbox.MailError)
@app.exception_handler(web.WebError)
@app.exception_handler(llm.LLMError)
async def plain_error(_, error):
    return JSONResponse({"detail": str(error)}, 400)


def stream(work):
    """Run work(emit) in a thread and send each event to the page as one line of JSON."""
    events = queue.Queue()

    def run():
        try:
            work(events.put)
        except (mailbox.MailError, web.WebError, llm.LLMError) as error:
            events.put({"type": "error", "message": str(error)})
        except Exception as error:
            print(f"Unexpected error: {error!r}")
            events.put({"type": "error", "message": f"Something went wrong ({type(error).__name__}). Try again."})
        finally:
            events.put(None)

    threading.Thread(target=run, daemon=True).start()

    def lines():
        while (event := events.get()) is not None:
            yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


# ---------- page and setup ----------

@app.get("/", response_class=HTMLResponse)
def page():
    return (config.ROOT / "web" / "index.html").read_text("utf-8").replace("__TOKEN__", TOKEN)


@app.get("/api/state", dependencies=[api])
def state():
    return {"keys": config.status(), "models": llm.available(), "sources": store.sources()}


class Setup(BaseModel):
    values: dict[str, str]


@app.post("/api/setup", dependencies=[api])
def save_setup(body: Setup):
    config.save(body.values)
    return state()


# ---------- subscriptions ----------

def sort_senders(senders: list[dict], emit):
    """Ask the LLM once per 60 senders: reading or offer, and which topic."""
    model = llm.first_ready()
    for sender in senders:
        sender.update(verdict="unsorted", topic="Other")
    if model is None:
        return
    for start in range(0, len(senders), 60):
        batch = senders[start:start + 60]
        emit({"type": "progress", "text": f"Sorting {min(start + 60, len(senders))} of {len(senders)} senders"})
        listed = [{"n": n, "name": s["name"], "subjects": s["subjects"]} for n, s in enumerate(batch, 1)]
        try:
            sorted_senders = agent.ask_json(prompts.SORT_SENDERS, json.dumps(listed, ensure_ascii=False), model)
        except llm.LLMError as error:
            emit({"type": "notice", "text": f"Some senders are not sorted yet. {error}"})
            return
        for item in sorted_senders if isinstance(sorted_senders, list) else []:
            number = item.get("n") if isinstance(item, dict) else None
            if isinstance(number, int) and 1 <= number <= len(batch) and item.get("kind") in ("reading", "offer"):
                batch[number - 1].update(verdict=item["kind"], topic=str(item.get("topic") or "Other")[:30])


@app.post("/api/discover", dependencies=[api])
def discover():
    def work(emit):
        with mail_lock:
            emit({"type": "progress", "text": "Looking through the last 60 days of All Mail"})
            senders = mailbox.find_subscriptions(progress=lambda text: emit({"type": "progress", "text": text}))
        known = {s["address"]: s for s in store.sources() if s["verdict"] != "unsorted"}
        sort_senders([s for s in senders if s["address"] not in known], emit)
        for s in senders:
            old = known.get(s["address"], {})
            store.upsert_source("mail", s["address"], s["name"], mails=s["mails"], last_seen=s["last_seen"],
                                subjects=json.dumps(s["subjects"]), verdict=s.get("verdict") or old["verdict"],
                                topic=s.get("topic") or old["topic"])
        emit({"type": "done", "found": len(senders)})
    return stream(work)


class Tick(BaseModel):
    selected: bool


@app.post("/api/sources/{source_id}", dependencies=[api])
def tick(source_id: int, body: Tick):
    store.select_source(source_id, body.selected)
    return {"ok": True}


class Feed(BaseModel):
    url: str


@app.post("/api/feeds", dependencies=[api])
def add_feed(body: Feed):
    return feeds.add_feed(body.url)


@app.post("/api/fetch", dependencies=[api])
def fetch():
    """Collect new articles from every ticked source."""
    def work(emit):
        chosen, new, problems = store.sources(selected_only=True), 0, []
        mail = [s for s in chosen if s["kind"] == "mail"]
        for source in (s for s in chosen if s["kind"] == "feed"):
            emit({"type": "progress", "text": f"Reading {source['name']}"})
            try:
                new += feeds.fetch_feed(source)
            except web.WebError as error:
                problems.append(f"{source['name']}: {error}")
        if mail:
            with mail_lock, mailbox.gmail() as box:
                for source in mail:
                    emit({"type": "progress", "text": f"Reading {source['name']}"})
                    new += mailbox.fetch_source(box, source)
        for problem in problems:
            emit({"type": "notice", "text": problem})
        emit({"type": "done", "new": new})
    return stream(work)


# ---------- articles and notes ----------

@app.get("/api/articles", dependencies=[api])
def list_articles(saved: bool = False, source: int | None = None):
    return store.article_cards(saved, source)


def get_article(article_id: int) -> dict:
    article = store.article(article_id)
    if article is None:
        raise HTTPException(404, "That article is no longer here.")
    return article


@app.get("/api/articles/{article_id}", dependencies=[api])
def open_article(article_id: int):
    article = feeds.fill_short_post(get_article(article_id))
    store.set_article(article_id, "opened", 1)
    points = json.loads(article["key_points"]) if article["key_points"] else None
    chat = store.latest_chat(article_id)
    return {**article, "text": None, "key_points": points, "notes": store.notes(article_id),
            "chat": {"id": chat["id"], "view": chat["view"]} if chat else None}


class Saved(BaseModel):
    saved: bool


@app.post("/api/articles/{article_id}/save", dependencies=[api])
def save_article(article_id: int, body: Saved):
    store.set_article(article_id, "saved", int(body.saved))
    return {"ok": True}


class ModelChoice(BaseModel):
    model: str = llm.DEFAULT_MODEL


@app.post("/api/articles/{article_id}/keypoints", dependencies=[api])
def key_points(article_id: int, body: ModelChoice):
    article = get_article(article_id)
    reply = agent.ask_json(prompts.KEY_POINTS, f"{article['title']}\n\n{article['text'][:tools.MAX_ARTICLE]}", body.model)
    if not isinstance(reply, dict) or not isinstance(reply.get("points"), list):
        raise llm.LLMError("The model's reply could not be read. Try again.")
    points = {"summary": str(reply.get("summary") or ""), "points": [str(p) for p in reply["points"]][:6]}
    store.set_article(article_id, "key_points", json.dumps(points))
    return points


class Note(BaseModel):
    title: str = ""
    text: str
    article_id: int | None = None


@app.get("/api/notes", dependencies=[api])
def list_notes():
    return store.notes()


@app.post("/api/notes", dependencies=[api])
def create_note(body: Note):
    if not body.text.strip():
        raise HTTPException(400, "Write something first.")
    return {"id": store.add_note(body.title or body.text.strip().split("\n")[0][:70], body.text, body.article_id)}


@app.delete("/api/notes/{note_id}", dependencies=[api])
def remove_note(note_id: int):
    store.delete_note(note_id)
    return {"ok": True}


# ---------- asking the agent ----------

class Question(BaseModel):
    question: str
    article_id: int | None = None
    chat_id: str | None = None
    model: str = llm.DEFAULT_MODEL


@app.post("/api/ask", dependencies=[api])
def ask(body: Question):
    if not body.question.strip():
        raise HTTPException(400, "Type a question first.")
    article = get_article(body.article_id) if body.article_id else None
    old = store.chat(body.chat_id) if body.chat_id else None
    chat_id = old["id"] if old else uuid.uuid4().hex
    run_id = uuid.uuid4().hex
    answers, stop = queue.Queue(), threading.Event()
    approvals[run_id], stops[run_id] = answers, stop

    def work(emit):
        view = {"question": body.question.strip(), "steps": [], "answer": "", "calls": 0, "model": body.model}

        def record(event):
            if event["type"] == "step":
                view["steps"].append({k: event[k] for k in ("call", "reason", "tool", "arguments")})
            elif event["type"] == "retry":
                view["steps"].append({"call": event["call"], "reason": event["reason"]})
            elif event["type"] == "result":
                view["steps"][-1]["result"] = event["result"]
            elif event["type"] == "answer":
                view.update(answer=event["answer"], calls=event["calls"], log=event["log"])
            emit(event)

        def approve(title, text) -> bool:
            emit({"type": "approve", "title": title, "text": text})
            deadline = time.time() + 600
            while time.time() < deadline and not stop.is_set():
                try:
                    return answers.get(timeout=0.5)
                except queue.Empty:
                    continue
            return False

        emit({"type": "start", "run_id": run_id, "chat_id": chat_id})
        try:
            result = agent.run_agent(view["question"], article, body.model, old["messages"] if old else None,
                                     tools.Context(approve=approve), stop.is_set, record)
            store.save_chat(chat_id, body.article_id, result["messages"], [*(old["view"] if old else []), view])
        finally:
            approvals.pop(run_id, None)
            stops.pop(run_id, None)
    return stream(work)


@app.get("/api/chat", dependencies=[api])
def general_chat():
    """The latest conversation that isn't tied to one article."""
    chat = store.latest_chat(None)
    return {"id": chat["id"], "view": chat["view"]} if chat else None


class Approval(BaseModel):
    yes: bool


@app.post("/api/runs/{run_id}/approve", dependencies=[api])
def approve_note(run_id: str, body: Approval):
    if run_id in approvals:
        approvals[run_id].put(body.yes)
    return {"ok": run_id in approvals}


@app.post("/api/runs/{run_id}/stop", dependencies=[api])
def stop_run(run_id: str):
    if run_id in stops:
        stops[run_id].set()
    return {"ok": True}


# ---------- start ----------

def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def main():
    parser = argparse.ArgumentParser(description="Inbox Shelf")
    parser.add_argument("--browser", action="store_true", help="open in your browser instead of a window")
    parser.add_argument("--port", type=int, default=0)
    options = parser.parse_args()
    store.setup()
    port = options.port or free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    url = f"http://127.0.0.1:{port}"
    if options.browser:
        threading.Timer(1, webbrowser.open, [url]).start()
        print(f"Inbox Shelf is at {url}  (Ctrl+C to stop)")
        server.run()
        return
    import webview  # imported here so --browser works without it
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    webview.create_window("Inbox Shelf", url, width=1320, height=860, min_size=(960, 620), text_select=True)
    webview.start()


if __name__ == "__main__":
    main()
