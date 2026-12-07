import json
import re
import sys

CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

SYSTEM_PREFIXES = (
    "<task-notification",
    "<system-reminder",
    "<local-command",
    "<bash-input",
    "<bash-stdout",
    "<bash-stderr",
    "<browser_instruction",
    "<ide_opened_file",
    "<ide_selection",
)


def blocks_of(content):
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [block for block in content or [] if isinstance(block, dict)]


def clip(text, limit):
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]} [truncated {len(text) - 2 * half} chars] {text[-half:]}"


def notification_result(text):
    match = re.search(r"<result>(.*?)(?:</result>|$)", text, re.S)
    return match[1].strip() if match else ""


def report_body(text):
    marker = "The report follows:"
    return text.split(marker, 1)[1] if marker in text else text


def entries(record):
    kind = record.get("type")
    if kind == "attachment":
        attachment = record.get("attachment") or {}
        if attachment.get("type") != "queued_command":
            return
        for block in blocks_of(attachment.get("prompt")):
            if block.get("type") != "text":
                continue
            text = block.get("text", "")
            if attachment.get("humanTurn") and text.lstrip().startswith(SYSTEM_PREFIXES):
                yield "SYSTEM NOTICE", clip(text, 500)
            elif attachment.get("humanTurn"):
                yield "USER (typed mid-turn)", text
            elif (attachment.get("origin") or {}).get("kind") == "peer":
                yield "SUBAGENT REPORT", clip(report_body(text), 1500)
        return
    message = record.get("message")
    if kind not in ("user", "assistant") or not isinstance(message, dict):
        return
    if record.get("isCompactSummary"):
        return
    if record.get("isMeta"):
        for block in blocks_of(message.get("content")):
            if block.get("type") == "text" and "<agent-message" in block.get("text", ""):
                yield "SUBAGENT REPORT", clip(report_body(block.get("text", "")), 1500)
        return
    for block in blocks_of(message.get("content")):
        if block.get("type") == "text":
            text = block.get("text", "")
            if kind == "assistant":
                yield "ASSISTANT", text
            elif text.lstrip().startswith("<task-notification") and notification_result(text):
                yield "SUBAGENT REPORT", clip(report_body(notification_result(text)), 1500)
            elif text.lstrip().startswith(SYSTEM_PREFIXES):
                yield "SYSTEM NOTICE", clip(text, 500)
            else:
                yield "USER", text
        elif block.get("type") == "tool_use":
            yield "TOOL CALL", clip(f"{block.get('name')} {json.dumps(block.get('input', {}))}", 500)
        elif block.get("type") == "tool_result":
            result = block.get("content")
            if isinstance(result, list):
                result = " ".join(r.get("text", "") for r in result if isinstance(r, dict))
            yield "TOOL RESULT", clip(str(result), 500)


def parse_range(arg):
    match = re.fullmatch(r"(\d+)-(\d+)", arg)
    if not match or int(match[1]) > int(match[2]):
        sys.exit(f"after one transcript path, give only ranges like 40-95, not: {arg}")
    return range(int(match[1]), int(match[2]) + 1)


if len(sys.argv) < 2:
    sys.exit("usage: chat_transcript.py <transcript.jsonl> [40-95 ...]")
rows = []
for line in open(sys.argv[1]):
    try:
        record = json.loads(line)
    except json.JSONDecodeError:
        continue
    if record.get("isSidechain"):
        continue
    for label, text in entries(record):
        if text.strip():
            rows.append((label, text, record.get("timestamp", "")))

left_out = set()
for arg in sys.argv[2:]:
    span = parse_range(arg)
    if span.stop - 1 > len(rows):
        sys.exit(f"range {arg} goes past the last entry, {len(rows)}")
    left_out.update(span)

for number, (label, text, timestamp) in enumerate(rows, 1):
    if number in left_out:
        continue
    clean = CONTROL_CHARS.sub("", text.strip())
    body = "\n".join("    " + row for row in clean.splitlines())
    print(f"===== #{number} {label} {timestamp[:16]}\n{body}\n")
