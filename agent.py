"""The agent: an LLM in a loop with tools.

    question -> LLM -> tool -> result -> LLM -> tool -> result -> LLM -> answer

Every LLM call carries the full history. Run it in the terminal with:
    python agent.py "your question"  [--article A-0042] [--model claude-haiku-5-5]
"""
import argparse
import json
import re
from datetime import date

import llm
import prompts
import runlog
import store
import tools

MAX_CALLS = 8


def parse_reply(text: str) -> dict:
    """Read the LLM's JSON, forgiving code fences and extra words around it."""
    text = llm.strip_fences(text)
    try:
        reply = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start < 0:
            raise ValueError("no JSON object found") from None
        try:
            reply, _ = json.JSONDecoder().raw_decode(text[start:])
        except json.JSONDecodeError as error:
            raise ValueError(f"the JSON is broken: {error.msg}") from None
    if not isinstance(reply, dict) or not ("answer" in reply or "tool_name" in reply):
        raise ValueError('the object needs either "answer" or "tool_name"')
    return reply


def open_question(question: str, article: dict | None) -> str:
    """The first message. It names the open article but not its text, so the agent has to read it."""
    if not article:
        return question
    return (f"Open article: {article['code']}, \"{article['title']}\" from {article['source']}, "
            f"{article['date'][:10]}\n\nQuestion: {question}")


def run_agent(question: str, article: dict | None = None, model: str = llm.DEFAULT_MODEL,
              history: list[dict] | None = None, context: tools.Context | None = None,
              stopped=lambda: False, emit=lambda event: None) -> dict:
    """Run the loop. emit() receives each step as it happens. Returns {answer, messages, calls}."""
    context = context or tools.Context()
    messages = list(history or [])
    messages.append({"role": "user", "content": open_question(question, article)})
    for message in messages:
        context.remember_links(message["content"])
    system = prompts.agent_prompt(tools.schemas(), date.today().strftime("%A %d %B %Y"), MAX_CALLS)
    log = runlog.RunLog(question, article, model, system)
    answer = None

    try:
        for call in range(1, MAX_CALLS + 1):
            if stopped():
                answer = "Stopped."
                break
            emit({"type": "thinking", "call": call})
            log.request(call, messages)
            reply_text = llm.call_llm(system, messages, model,
                                      on_wait=lambda seconds: emit({"type": "waiting", "seconds": seconds}))
            log.reply(call, reply_text)
            messages.append({"role": "assistant", "content": reply_text})

            try:
                reply = parse_reply(reply_text)
            except ValueError as problem:
                emit({"type": "retry", "call": call, "reason": f"The reply was not valid ({problem}), so it was asked again."})
                messages.append({"role": "user", "content": f"Your reply could not be read: {problem}. "
                                                            "Send one valid JSON object and nothing else."})
                continue

            if "answer" in reply:
                answer = str(reply["answer"]).strip()
                break

            name, arguments = str(reply["tool_name"]), reply.get("tool_arguments") or {}
            emit({"type": "step", "call": call, "reason": str(reply.get("reason") or ""), "tool": name,
                  "arguments": arguments})
            result = tools.run_tool(name, arguments, context)
            log.tool(call, name, arguments, result)
            emit({"type": "result", "call": call, "result": result})

            left = MAX_CALLS - call
            content = f"Result of {name}:\n{json.dumps(result, ensure_ascii=False)}"
            if left == 1:
                content += "\n\nThis is your last reply. Give your answer now with what you have."
            messages.append({"role": "user", "content": content})

        if answer is None:
            answer = f"I used all {MAX_CALLS} steps without finishing. Try a narrower question."
    except llm.LLMError as error:
        log.finish(f"ERROR: {error}", call)
        raise
    if not messages[-1]["role"] == "assistant":  # keep turns alternating for the next question
        messages.append({"role": "assistant", "content": json.dumps({"answer": answer}, ensure_ascii=False)})
    path = log.finish(answer, call)
    emit({"type": "answer", "answer": answer, "calls": call, "model": model, "log": path.name})
    return {"answer": answer, "messages": messages, "calls": call}


def ask_json(system: str, content: str, model: str):
    """One plain LLM call with a JSON reply. Used for sorting and key points, which need no agent."""
    text = llm.strip_fences(llm.call_llm(system, [{"role": "user", "content": content}], model))
    match = re.search(r"[\[{].*[\]}]", text, re.S)
    try:
        return json.loads(match.group(0) if match else text)
    except json.JSONDecodeError as error:
        raise llm.LLMError("The model's reply could not be read. Try again.") from error


# ---------- terminal version ----------

def _print_event(event):
    kind = event["type"]
    if kind == "thinking":
        print(f"\n--- LLM call {event['call']} ---")
    elif kind == "waiting":
        print(f"  (rate limit, waiting {event['seconds']}s)")
    elif kind == "step":
        print(f"Why:    {event['reason']}\nTool:   {event['tool']}({json.dumps(event['arguments'], ensure_ascii=False)})")
    elif kind == "result":
        print(f"Result: {json.dumps(event['result'], ensure_ascii=False)[:400]}")
    elif kind == "answer":
        print(f"\nAnswer after {event['calls']} LLM calls:\n{event['answer']}\n\nLog: logs/{event['log']}")


def _approve_in_terminal(title, text):
    return input(f"\nSave this note?\n  {title}\n  {text}\n[y/N] ").strip().lower() == "y"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ask one question in the terminal.")
    parser.add_argument("question")
    parser.add_argument("--article", help="article id, such as A-0042")
    parser.add_argument("--model", default=llm.DEFAULT_MODEL, choices=llm.MODELS)
    options = parser.parse_args()
    store.setup()
    opened = store.article(store.parse_code(options.article, "A") or 0) if options.article else None
    try:
        run_agent(options.question, opened, options.model, context=tools.Context(approve=_approve_in_terminal),
                  emit=_print_event)
    except llm.LLMError as error:
        raise SystemExit(f"\n{error}")
