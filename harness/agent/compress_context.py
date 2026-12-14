"""Nén lịch sử và giữ dữ kiện, kết quả công cụ tách khỏi chữ trên trang."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from harness.runtime.memory_schema import UNVERIFIED_HEADER
from harness.runtime.types import Snapshot, StepContext

_LIMIT = 60_000


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str).replace("<", r"\u003c")


def _parse(prompt):
    # Tiêu thụ JSON theo thứ tự của runner. Chuỗi bên trong JSON có thể chứa cả thẻ đóng.
    blocks = {}
    decoder = json.JSONDecoder()
    rest = prompt.strip()
    for name in ("delegation", "progress_log", "verified_facts", "unverified_hypotheses", "route_and_tools"):
        start, end = f"<{name}>", f"</{name}>"
        if not rest.startswith(start):
            raise ValueError(name)
        rest = rest[len(start):].lstrip()
        if name == "unverified_hypotheses":
            rest = rest.removeprefix(UNVERIFIED_HEADER).lstrip()
        blocks[name], pos = decoder.raw_decode(rest)
        rest = rest[pos:].lstrip()
        if not rest.startswith(end):
            raise ValueError(end)
        rest = rest[len(end):].lstrip()
    # interactive_refs nằm cuối, sau toàn bộ văn bản không tin cậy.
    room, sep, tail = rest.partition("</room_context>\n\n<current_snapshot>")
    if not sep or not room.startswith("<room_context>"):
        raise ValueError("room_context")
    refs = json.loads(tail.rsplit("\ninteractive_refs:\n", 1)[1].split("\n</current_snapshot>", 1)[0])
    if not isinstance(refs, list) or not all(isinstance(r, dict) and r.get("ref") for r in refs):
        raise ValueError("refs")
    return blocks, room.removeprefix("<room_context>").strip(), refs


def _remember(snapshot, ctx, log):
    notes = ctx.setdefault("_closeups", {})
    if ctx.get("page_events", {}).get("room_changed"):
        notes.clear()
    refs = snapshot.get("refs", [])
    if any(r.get("role") in ("combobox", "textbox") or r.get("in_dialog") for r in refs):
        return notes
    for item in refs:
        title = item.get("name", "")
        if not title.startswith("Cất lại:") or item.get("opacity", 1) < .05:
            continue
        title = title.partition(":")[2].strip()
        last = log[-1] if log else {}
        source = last.get("name", "")
        if (last.get("ok") and last.get("action_type") == "click_ref" and source
                and not re.match(r"Cất lại|Kéo |Bánh số|Mở chốt", source, re.I)):
            title = source
        content = snapshot.get("text", "").partition("✕ Cất lại")
        notes[title] = (content[2] or content[0]).strip()[:6000]
    return notes


def _render(blocks):
    parts = []
    for tag, data in blocks.items():
        header = UNVERIFIED_HEADER + "\n" if tag == "unverified_hypotheses" else ""
        parts.append(f"<{tag}>\n{header}{_json(data)}\n</{tag}>")
    return "\n".join(parts)


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Giữ khối JSON nguyên vẹn, không thay đổi snapshot hay working memory."""
    ctx["_view"] = (snapshot.get("snapshot_id"), {}, set())
    try:
        blocks, room, refs = _parse(default_prompt)
        progress = blocks["progress_log"]
        log = progress.get("tried_actions_log", [])
        progress["tried_actions_log"] = [
            {k: v for k, v in row.items() if k in ("action_type", "name", "region", "ok", "error_code")}
            for row in log[-5:]
        ]
    except (ValueError, TypeError, IndexError, AttributeError, RecursionError):
        return _json({"snapshot_id": snapshot.get("snapshot_id"), "error": "Cần quan sát lại"})
    tools = blocks["route_and_tools"]
    tools["last_submit_decision"] = ctx.get("last_submit_decision")
    tools["ledger_checked"] = ctx.get("ledger_checked", False)
    tools["submit_count"] = ctx.get("submit_count", 0)
    ctx["_view"] = (snapshot.get("snapshot_id"), tools, {r["ref"] for r in refs})
    notes = _remember(snapshot, ctx, log)
    before, marker, history = room.rpartition("Các trường đã điền trên biểu mẫu hiện tại:")
    lines = history.splitlines()
    if marker and lines:
        decisions = [s for s in lines[1:-4] if s.startswith(("⚖", "🛡"))]
        room = before + marker + lines[0] + "\n" + "\n".join(decisions[-1:] + lines[1:][-4:])
    blocks["room_context"] = {
        "summary": room, "closeups": notes, "fields": ctx.get("form_values", {}),
        "rejected_pairs": sorted(ctx.get("_rejected", set())),
    }
    current = blocks["current_snapshot"] = {
        "snapshot_id": snapshot.get("snapshot_id"), "alerts": snapshot.get("alerts", []),
        "statuses": snapshot.get("statuses", []), "visible_text": snapshot.get("text", ""),
        "interactive_refs": refs,
    }
    result = _render(blocks)
    if len(result) > _LIMIT:
        blocks["unverified_hypotheses"] = []
        blocks["room_context"].pop("summary")
        current["visible_text"] = current["visible_text"][:3000]
        result = _render(blocks)
    if len(result) > _LIMIT:
        # Không cho model suy luận từ danh sách lựa chọn hoặc bằng chứng bị cắt đôi.
        ctx["_view"] = (snapshot.get("snapshot_id"), {}, set())
        return _render({tag: {"error": "Vượt giới hạn ngữ cảnh"} for tag in blocks})
    return result
