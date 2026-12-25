"""Read-only Gmail over IMAP: find the newsletters, then fetch the ones the user ticked.

Finshots and others skip the inbox through a label, so everything searches All Mail.
"""
import email
import email.policy
import imaplib
import re
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parseaddr, parsedate_to_datetime

import config
import store
from clean import clean_html, clean_text

HEADERS = "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE LIST-UNSUBSCRIBE LIST-ID)])"


class MailError(Exception):
    """A problem the user can fix, in plain words."""


@contextmanager
def gmail():
    address, password = config.get("GMAIL_ADDRESS"), config.get("GMAIL_APP_PASSWORD")
    if not address or not password:
        raise MailError("Add your Gmail address and app password on the Setup screen first.")
    try:
        box = imaplib.IMAP4_SSL("imap.gmail.com", timeout=60)
    except OSError as error:
        raise MailError("Could not reach Gmail. Check your internet connection.") from error
    try:
        try:
            box.login(address, password)
        except (imaplib.IMAP4.error, UnicodeEncodeError) as error:
            raise MailError("Gmail refused the sign-in. Use a 16-letter app password, not your normal password, "
                            "and check the address.") from error
        # readonly=True: this connection cannot mark, move or delete anything.
        status, _ = box.select(_all_mail(box), readonly=True)
        if status != "OK":
            raise MailError("Gmail did not open All Mail. In Gmail settings, under Labels, tick 'Show in IMAP' "
                            "for All Mail.")
        yield box
    finally:
        try:
            box.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


def _all_mail(box) -> str:
    """The folder's name changes with the Gmail language, so find it by its \\All mark."""
    for line in box.list()[1] or []:
        match = re.match(rb'\(([^)]*)\) (?:"[^"]*"|NIL) (.+)', line or b"")
        if match and rb"\All" in match.group(1).split():
            return match.group(2).decode()
    raise MailError("Could not find All Mail. In Gmail settings, under Labels, tick 'Show in IMAP' for All Mail.")


def _search(box, gmail_query: str) -> list[bytes]:
    """Search with the same words you would type in Gmail's search box."""
    quoted = '"' + gmail_query.replace("\\", "\\\\").replace('"', '\\"') + '"'
    status, data = box.uid("SEARCH", "X-GM-RAW", quoted)
    if status != "OK":
        raise MailError("Gmail search failed. Try again in a minute.")
    return data[0].split() if data and data[0] else []


def _fetch(box, uids: list[bytes], what: str, batch: int):
    """Yield (Gmail's message id, uid, content) for each mail."""
    what = f"(X-GM-MSGID {what.strip('()')})"
    for start in range(0, len(uids), batch):
        status, data = box.uid("FETCH", b",".join(uids[start:start + batch]).decode(), what)
        if status != "OK":
            raise MailError("Gmail stopped part way through. Try Refresh again.")
        for item in data:
            if isinstance(item, tuple):
                message_id = re.search(rb"X-GM-MSGID (\d+)", item[0])
                uid = re.search(rb"UID (\d+)", item[0])
                if message_id and uid:
                    yield message_id.group(1).decode(), uid.group(1), item[1]


def _parse(raw: bytes):
    return email.message_from_bytes(raw, policy=email.policy.default)


def _header(message, name: str) -> str:
    try:
        return re.sub(r"\s+", " ", str(message[name] or "")).strip()
    except Exception:  # some senders write headers that Python's parser rejects
        return ""


def _date(message) -> str:
    try:
        date = parsedate_to_datetime(_header(message, "Date"))
        date = date if date.tzinfo else date.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        date = datetime.now(timezone.utc)
    return date.astimezone(timezone.utc).isoformat(timespec="seconds")


def find_subscriptions(days: int = 60, progress=lambda text: None) -> list[dict]:
    """Every sender with an unsubscribe header, most frequent first. Reads headers only."""
    senders = defaultdict(lambda: {"mails": 0, "subjects": [], "last_seen": "", "name": ""})
    with gmail() as box:
        uids = _search(box, f"newer_than:{int(days)}d -in:sent -in:drafts -in:chats")[-8000:]
        for number, (_, _, raw) in enumerate(_fetch(box, uids, HEADERS, 250), 1):
            if number % 250 == 0:
                progress(f"Checked {number} of {len(uids)} mail headers")
            message = _parse(raw)
            name, address = parseaddr(_header(message, "From"))
            if not address or not (_header(message, "List-Unsubscribe") or _header(message, "List-Id")):
                continue
            sender, date = senders[address.lower()], _date(message)
            sender["mails"] += 1
            sender["subjects"].append((date, _header(message, "Subject")))
            if date >= sender["last_seen"]:
                sender["last_seen"], sender["name"] = date, name or address
    found = []
    for address, sender in senders.items():
        newest = [subject for _, subject in sorted(sender["subjects"], reverse=True)[:3]]
        found.append({**sender, "address": address, "subjects": newest})
    return sorted(found, key=lambda s: -s["mails"])


def _body(message) -> dict:
    """The mail's article. Prefers HTML, falls back to plain text."""
    for kind, cleaner in (("html", clean_html), ("plain", clean_text)):
        part = message.get_body((kind,))
        if part is None:
            continue
        try:
            raw = part.get_content()
        except (LookupError, UnicodeError):  # unknown or wrong character set
            raw = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
        content = cleaner(raw)
        if content["text"]:
            return content
    return clean_text("This mail has no readable text.")


def fetch_source(box, source: dict, first_days: int = 14, limit: int = 40) -> int:
    """Save new mails from one ticked sender. Returns how many were new."""
    days = first_days
    if source["last_fetch"]:
        days = (datetime.now(timezone.utc) - datetime.fromisoformat(source["last_fetch"])).days + 2
    known, new = store.known_ids(source["id"]), 0
    uids = _search(box, f"from:{source['address']} newer_than:{days}d -in:sent")[-limit:]
    fresh = [uid for message_id, uid, _ in _fetch(box, uids, "(BODY.PEEK[HEADER.FIELDS (DATE)])", 100)
             if message_id not in known]
    for message_id, _, raw in _fetch(box, fresh, "(BODY.PEEK[])", 5):
        message = _parse(raw)
        if parseaddr(_header(message, "From"))[1].lower() != source["address"]:
            continue  # Gmail's from: search can match a similar sender
        title = _header(message, "Subject") or "(no subject)"
        new += store.add_article(source["id"], message_id, title, _date(message), "", _body(message))
    store.mark_fetched(source["id"])
    return new
