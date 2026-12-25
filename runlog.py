"""Two logs per question.

logs/          a readable, cleaned log for GitHub: long texts cut, notes hidden, no keys or email address.
logs/private/  the exact messages sent to the LLM. Git ignores this folder.
"""
import json
import re
from datetime import datetime

import config

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
CUT = 300


def clean(value, cut: int = CUT) -> str:
    """Make a value safe to publish."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    for name in config.KEYS:
        secret = config.get(name)
        if len(secret) > 5:
            text = text.replace(secret, "[hidden]")
    text = EMAIL.sub("[email]", text)
    return text if len(text) <= cut else f"{text[:cut]}… [{len(text) - cut:,} more characters]"


def _clean_result(tool: str, result: dict):
    if "error" in result:
        return result
    if tool == "search_notes":
        return f"[{len(result['notes'])} private notes hidden]"
    return {key: [{k: clean(v, 160) for k, v in item.items()} for item in value] if isinstance(value, list)
            else clean(value, 200) for key, value in result.items()}


class RunLog:
    def __init__(self, question, article, model, system):
        self.started = datetime.now()
        self.exact = {"model": model, "question": question, "system": system, "calls": []}
        self.lines = [f"# {clean(question)}", "", f"- Date: {self.started:%d %B %Y, %H:%M}", f"- Model: `{model}`"]
        if article:
            self.lines.append(f"- Open article: {article['code']}, {clean(article['title'])} ({article['source']})")
        self.used = []

    def request(self, call, messages):
        self.exact["calls"].append({"call": call, "messages_sent": [dict(m) for m in messages]})
        size = sum(len(m["content"]) for m in messages)
        self.lines += ["", f"## LLM call {call}", "",
                       f"Sent the system prompt and the full history: {len(messages)} messages, {size:,} characters."]

    def reply(self, call, text):
        self.exact["calls"][-1]["reply"] = text
        shown = text
        if '"save_note"' in text:
            shown = '{"tool_name": "save_note", "tool_arguments": "[private note hidden]"}'
        self.lines += ["", "LLM replied:", "", "```json", clean(shown.strip(), 4000), "```"]

    def tool(self, call, name, arguments, result):
        self.used.append(name)
        self.exact["calls"][-1]["tool_result"] = result
        self.lines += ["", f"Tool `{name}` returned:", "", "```json",
                       json.dumps(_clean_result(name, result), indent=2, ensure_ascii=False), "```"]

    def finish(self, answer, calls):
        self.exact["answer"] = answer
        self.lines += ["", "## Result", "", f"- LLM calls: {calls}",
                       f"- Tools used: {', '.join(self.used) or 'none'}", "", clean(answer, 5000), ""]
        words = "-".join(re.findall(r"[a-z0-9]+", clean(self.exact["question"]).lower())[:6]) or "question"
        name = f"{self.started:%Y-%m-%d_%H%M%S}_{words}"
        private = config.LOG_DIR / "private"
        private.mkdir(parents=True, exist_ok=True)
        (private / f"{name}.json").write_text(json.dumps(self.exact, indent=2, ensure_ascii=False), "utf-8")
        path = config.LOG_DIR / f"{name}.md"
        path.write_text("\n".join(self.lines), "utf-8")
        return path
