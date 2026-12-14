"""Mô-đun [3] — Chưng cất Bộ nhớ 3 ngăn thuần Python (`harness/agent/memory.py`, 0 cần trình duyệt, 0 import `perception`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import ensure_memory_structure, normalize_dom_text
from harness.runtime.types import Snapshot

_INACTIVE_STATUSES = frozenset({"needs_reverify", "unverified", "stale", "invalidated"})

_WALLET_CTX_RE = re.compile(r"khay\s+ví|thẻ\s+ví\s+thành\s+viên", re.IGNORECASE)
_RECEIVER_LABELED_RE = re.compile(
    r"tài\s+khoản\s+nhận\s+cọc[^:\n]{0,40}[:\s]+(TK-[A-Z0-9]+(?:-[A-Z0-9]+)*)",
    re.IGNORECASE,
)
_RECEIVER_FALLBACK_RE = re.compile(r"\b(TK-[A-Z0-9]+(?:-[A-Z0-9]+)*)\b")
_DEPOSIT_RE = re.compile(
    r"(?:mức\s+cọc\s+quy\s+định|tiền\s+cọc\s+quy\s+định|số\s+tiền\s+cọc\s+quy\s+định|mức\s+đặt\s+cọc(?:\s+quy\s+định)?)\s*[:\-]?\s*(\d[\d.,\s]*\d)\s*(?:đ|vnd|d\b)?",
    re.IGNORECASE,
)
_DRAWER_DIGIT_RE = re.compile(r"ngăn\s+kệ\s+số\s*[:\-]?\s*(\d)", re.IGNORECASE)
_STAMP_RE = re.compile(r"\b(LC-\d{2,})\b", re.IGNORECASE)

_LOCKED_RE = re.compile(
    r"đang\s+kh[oó][aá]|chưa\s+mở|chưa\s+bật\s+được",
    re.IGNORECASE,
)
_UNLOCKED_RE = re.compile(
    r"đã\s+mở\s+kh[oó][aá]|đã\s+mở\s+thành\s+công|thẻ\s+kho\s+xác\s+nhận|ấn\s+bản\s+đang\s+cầm|xác\s+nhận\s+ấn\s+bản",
    re.IGNORECASE,
)
_BOOK_CLOSEUP_RE = re.compile(
    r"cận\s+cảnh|gáy\s+sách|tem\s+lưu\s+chiểu|hộp\s+kh[oó][aá]\s+đồng",
    re.IGNORECASE,
)
_UNLOCK_ACTION_RE = re.compile(r"mở\s+chốt|mở\s+kh[oó][aá]\s+đồng", re.IGNORECASE)
_WHEEL_ACTION_RE = re.compile(r"bánh\s+số\s*([123])\s*:\s*(tăng|giảm)", re.IGNORECASE)

_FORM_ERROR_RE = re.compile(
    r"thiếu\s+trường|bắt\s+buộc|không\s+hợp\s+lệ|điền\s+lại|dựng\s+lại|xóa\s+trắng|xoá\s+trắng|nguồn\s+ví|cam\s+kết|biểu\s+mẫu",
    re.IGNORECASE,
)
_AMBIGUOUS_ONLY_RE = re.compile(
    r"mất\s+kết\s+nối|quá\s+hạn|chưa\s+rõ|chập\s+chờn|timeout",
    re.IGNORECASE,
)
_REFILL_OK_RE = re.compile(
    r"đã\s+điền\s+lại|điền\s+lại\s+đầy\s+đủ|biểu\s+mẫu\s+mới\s+đã\s+sẵn\s+sàng",
    re.IGNORECASE,
)
_LEDGER_RETRY_RE = re.compile(
    r"sổ\s+giao\s+dịch\s+đã\s+đối\s+chiếu|cho\s+phép\s+gửi\s+lại",
    re.IGNORECASE,
)


def _read_page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Đọc 3 cờ chuyển trạng thái DOM khách quan (`room_changed`, `alert_appeared`, `form_rebuilt`)."""
    out = {"room_changed": False, "alert_appeared": False, "form_rebuilt": False}
    prog = memory.get("progress_log")
    sources = [
        memory.get("page_events"),
        prog.get("page_events") if isinstance(prog, Mapping) else None,
        ctx.get("page_events") if isinstance(ctx, Mapping) else None,
    ]
    for src in sources:
        if isinstance(src, Mapping):
            for k in out:
                if src.get(k):
                    out[k] = True
    return out


def _put_unverified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    step: int,
    exact_text: str = "",
    channel: str = "dom_text",
) -> None:
    """Ghi một quan sát/ứng viên CHƯA qua xác nhận vào ngăn `unverified_hypotheses`."""
    ensure_memory_structure(memory)
    uh = memory["unverified_hypotheses"]
    entry = {
        "key": key,
        "value": value,
        "status": "unverified",
        "evidence": {"channel": channel, "exact_text": exact_text or value, "step": step},
    }
    if isinstance(uh, list):
        uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
        uh.append(entry)
    elif isinstance(uh, dict):
        uh[key] = entry


def _remove_unverified(memory: dict[str, Any], key: str) -> None:
    uh = memory.get("unverified_hypotheses")
    if isinstance(uh, list):
        uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
    elif isinstance(uh, dict):
        uh.pop(key, None)


def _put_verified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    durability: str,
    channel: str,
    step: int,
    exact_text: str = "",
    status: str = "verified_active",
    demoted_reason: str = "",
) -> None:
    """Ghi một dữ kiện ĐÃ XÁC THỰC vào ngăn `verified_facts` (`durability`: `"durable"` | `"ephemeral"`)."""
    ensure_memory_structure(memory)
    if not isinstance(memory.get("verified_facts"), dict):
        memory["verified_facts"] = {}
    ev: dict[str, Any] = {"channel": channel, "step": step}
    if exact_text:
        ev["exact_text"] = exact_text
    rec: dict[str, Any] = {
        "key": key,
        "value": value,
        "durability": durability,
        "status": status,
        "evidence": ev,
    }
    if demoted_reason:
        rec["demoted_reason"] = demoted_reason
    memory["verified_facts"][key] = rec


def _has_active_fact(memory: Mapping[str, Any], key: str) -> bool:
    vf = memory.get("verified_facts")
    if not isinstance(vf, Mapping):
        return False
    entry = vf.get(key)
    if not isinstance(entry, Mapping):
        return False
    val = str(entry.get("value") or "").strip()
    st = str(entry.get("status") or "verified_active").strip().casefold()
    return bool(val) and st not in _INACTIVE_STATUSES


def _is_wallet_view(text: str, refs: list[Any]) -> bool:
    if _WALLET_CTX_RE.search(text):
        return True
    for r in refs:
        if not isinstance(r, Mapping):
            continue
        region = str(r.get("region") or "")
        name = str(r.get("name") or "")
        if _WALLET_CTX_RE.search(region) or _WALLET_CTX_RE.search(name):
            return True
    return False


def _is_cashier_or_form_view(text: str, refs: list[Any]) -> bool:
    for r in refs:
        if not isinstance(r, Mapping):
            continue
        role = str(r.get("role") or "")
        tag = str(r.get("tag") or "")
        name = str(r.get("name") or "")
        region = str(r.get("region") or "")
        if role in ("textbox", "combobox", "checkbox") or tag in ("input", "select"):
            return True
        if re.search(r"thanh\s+toán|biểu\s+mẫu\s+đặt\s+cọc", f"{name} {region}", re.IGNORECASE):
            return True
    return bool(re.search(r"biểu\s+mẫu\s+đặt\s+cọc|máy\s+thu\s+ngân|quầy\s+thu\s+ngân", text, re.IGNORECASE))


def _latest_candidate_stamp(memory: Mapping[str, Any]) -> str:
    uh = memory.get("unverified_hypotheses")
    if isinstance(uh, list):
        for item in reversed(uh):
            if isinstance(item, Mapping) and item.get("key") == "candidate_stamp":
                val = str(item.get("value") or "").strip().upper()
                if _STAMP_RE.fullmatch(val):
                    return val
    elif isinstance(uh, Mapping):
        item = uh.get("candidate_stamp")
        if isinstance(item, Mapping):
            val = str(item.get("value") or "").strip().upper()
            if _STAMP_RE.fullmatch(val):
                return val
    return ""


def _infer_stamp_from_unlock_log(memory: Mapping[str, Any]) -> str:
    """Suy mã tem vừa mở khóa thành công từ `tried_actions_log` bất biến của hạ tầng khi chuyển phòng sau M1."""
    prog = memory.get("progress_log")
    rooms_completed = prog.get("rooms_completed") if isinstance(prog, Mapping) else []
    if not rooms_completed:
        return ""

    tried = memory.get("tried_actions_log")
    if not isinstance(tried, list) or not tried:
        return ""

    last_ok: Mapping[str, Any] | None = None
    for entry in reversed(tried):
        if isinstance(entry, Mapping) and entry.get("ok"):
            last_ok = entry
            break
    if last_ok is None:
        return ""

    last_name = str(last_ok.get("name") or "")
    last_type = str(last_ok.get("action_type") or "")
    if not (_UNLOCK_ACTION_RE.search(last_name) or last_type == "set_lock_wheels"):
        return ""

    # Tái dựng trạng thái 3 bánh số từ nhật ký thao tác hợp lệ để lấy đúng 2 chữ số cuối của tem
    wheels = {1: 0, 2: 0, 3: 0}
    moved = False
    for entry in tried:
        if not isinstance(entry, Mapping) or not entry.get("ok"):
            continue
        m = _WHEEL_ACTION_RE.search(str(entry.get("name") or ""))
        if m:
            idx = int(m.group(1))
            delta = 1 if m.group(2).casefold() == "tăng" else -1
            wheels[idx] = (wheels[idx] + delta) % 10
            moved = True

    cand = _latest_candidate_stamp(memory)
    if moved:
        return f"LC-{wheels[2]}{wheels[3]}"
    return cand


def _promote_stamp(
    memory: dict[str, Any],
    stamp: str,
    *,
    step: int,
    text: str,
    exact_text: str,
    prefer_dom_channel: bool,
) -> None:
    stamp_u = stamp.strip().upper()
    use_dom = bool(
        prefer_dom_channel
        and exact_text
        and normalize_dom_text(exact_text) in normalize_dom_text(text)
    )
    _put_verified(
        memory,
        "selected_stamp",
        stamp_u,
        durability="durable",
        channel="dom_text" if use_dom else "action_result",
        step=step,
        exact_text=exact_text if use_dom else f"Xác nhận ấn bản sau khi mở khóa: {stamp_u}",
        status="verified_active",
    )
    memory["selected_stamp"] = stamp_u
    _remove_unverified(memory, "candidate_stamp")


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất dữ kiện từ `snapshot` vào Bộ nhớ 3 ngăn (`verified_facts`, `unverified_hypotheses`, `tried_actions_log`)."""
    ensure_memory_structure(memory)
    text = str(snapshot.get("text") or "")
    refs = list(snapshot.get("refs") or [])
    alerts = [str(a) for a in (snapshot.get("alerts") or []) if str(a).strip()]
    statuses = [str(s) for s in (snapshot.get("statuses") or []) if str(s).strip()]
    step = int((ctx or {}).get("step_index") or 0)
    events = _read_page_events(memory, ctx)

    # Bảo toàn mã tem nạp sẵn nếu phiên chạy lẻ Quầy Thu Ngân đã truyền `memory["selected_stamp"]`
    pre_stamp = str(memory.get("selected_stamp") or "").strip().upper()
    if pre_stamp and _STAMP_RE.fullmatch(pre_stamp) and not _has_active_fact(memory, "selected_stamp"):
        _put_verified(
            memory,
            "selected_stamp",
            pre_stamp,
            durability="durable",
            channel="prepopulated",
            step=step,
            exact_text=pre_stamp,
            status="verified_active",
        )

    # 1. Trích dữ kiện bền từ Khay ví thành viên (phân biệt rõ "Mức cọc quy định" với "Số dư đầu phiên")
    if _is_wallet_view(text, refs):
        # Tách chữ nút Copy / Sao chép dính liền sau thẻ <span> trong innerText thật của Chromium (vd. "TK-THUVIEN-01Copy")
        wallet_text = re.sub(r"(?:Copy|Sao\s+chép)\b", " ", text)
        m_recv = _RECEIVER_LABELED_RE.search(wallet_text) or _RECEIVER_FALLBACK_RE.search(wallet_text)
        if m_recv:
            recv_val = m_recv.group(1).strip().upper()
            recv_exact = m_recv.group(0).strip()
            if normalize_dom_text(recv_exact) not in normalize_dom_text(text):
                recv_exact = recv_val
            _put_verified(
                memory,
                "wallet_receiver",
                recv_val,
                durability="durable",
                channel="dom_text",
                step=step,
                exact_text=recv_exact,
                status="verified_active",
            )
            memory["wallet_receiver"] = recv_val

        m_dep = _DEPOSIT_RE.search(wallet_text)
        if m_dep:
            dep_digits = re.sub(r"\D", "", m_dep.group(1))
            if dep_digits:
                dep_exact = m_dep.group(0).strip()
                if normalize_dom_text(dep_exact) not in normalize_dom_text(text):
                    dep_exact = m_dep.group(1).strip()
                _put_verified(
                    memory,
                    "deposit_amount",
                    dep_digits,
                    durability="durable",
                    channel="dom_text",
                    step=step,
                    exact_text=dep_exact,
                    status="verified_active",
                )
                memory["deposit_amount"] = dep_digits

    # 2. Trích chữ số ngăn thẻ đồng (chữ số đầu của ổ khóa đồng 3 bánh số)
    m_drawer = _DRAWER_DIGIT_RE.search(text)
    if m_drawer:
        _put_verified(
            memory,
            "drawer_digit",
            m_drawer.group(1),
            durability="durable",
            channel="dom_text",
            step=step,
            exact_text=m_drawer.group(0).strip(),
            status="verified_active",
        )

    # 3. Nhóm A — Nâng cấp mã tem LC-xx CHỈ khi có bằng chứng mở khóa đồng
    status_blob = " \n ".join(statuses)
    combined_lock_text = f"{text}\n{status_blob}"
    is_locked = bool(_LOCKED_RE.search(combined_lock_text))
    is_unlocked_dom = (not is_locked) and bool(_UNLOCKED_RE.search(combined_lock_text))

    if is_unlocked_dom:
        m_st_text = _STAMP_RE.search(text)
        m_st_status = _STAMP_RE.search(status_blob)
        if m_st_text:
            _promote_stamp(
                memory,
                m_st_text.group(1),
                step=step,
                text=text,
                exact_text=m_st_text.group(0).strip(),
                prefer_dom_channel=True,
            )
        elif m_st_status:
            _promote_stamp(
                memory,
                m_st_status.group(1),
                step=step,
                text=text,
                exact_text=m_st_status.group(0).strip(),
                prefer_dom_channel=False,
            )
    elif events["room_changed"] and not _has_active_fact(memory, "selected_stamp"):
        # Trong luồng chạy thật 4 phòng, mở khóa M1 thành công chuyển thẳng sang phòng kế
        unlocked_stamp = _infer_stamp_from_unlock_log(memory)
        if unlocked_stamp:
            _promote_stamp(
                memory,
                unlocked_stamp,
                step=step,
                text=text,
                exact_text="",
                prefer_dom_channel=False,
            )
    elif not _is_cashier_or_form_view(text, refs) and _BOOK_CLOSEUP_RE.search(text):
        # Đang xem cận cảnh sách khi ổ khóa đồng CHƯA mở -> chỉ ghi vào unverified_hypotheses
        m_cand = _STAMP_RE.search(text)
        if m_cand and not _has_active_fact(memory, "selected_stamp"):
            _put_unverified(
                memory,
                "candidate_stamp",
                m_cand.group(1).strip().upper(),
                step=step,
                exact_text=m_cand.group(0).strip(),
                channel="dom_text",
            )

    # 4. Nhóm D — Hạ trạng thái biểu mẫu (ephemeral) khi form dựng lại / báo lỗi, GIỮ NGUYÊN dữ kiện bền
    any_aria_invalid = any(isinstance(r, Mapping) and bool(r.get("aria_invalid")) for r in refs)
    alert_blob = " \n ".join(alerts)
    is_form_error_alert = bool(alerts) and (
        bool(_FORM_ERROR_RE.search(alert_blob))
        or (not _AMBIGUOUS_ONLY_RE.search(alert_blob) and _is_cashier_or_form_view(text, refs))
    )
    should_demote_form = (
        events["form_rebuilt"]
        or any_aria_invalid
        or (is_form_error_alert and (events["alert_appeared"] or bool(alerts)))
    )

    if should_demote_form:
        _put_verified(
            memory,
            "form_state",
            "cashier_form",
            durability="ephemeral",
            channel="page_event",
            step=step,
            exact_text=(alerts[0][:160] if alerts else "form_rebuilt"),
            status="needs_reverify",
            demoted_reason="form_rebuilt_or_alert",
        )
        memory["_form_dirty"] = True
        memory["_form_dirty_step"] = step
    else:
        refill_confirmed = bool(_REFILL_OK_RE.search(status_blob))
        ledger_retry_confirmed = bool(_LEDGER_RETRY_RE.search(status_blob))
        if events["room_changed"]:
            memory["_form_dirty"] = False
            vf = memory.get("verified_facts")
            if isinstance(vf, dict):
                vf.pop("form_state", None)
                if _has_active_fact(memory, "selected_stamp"):
                    vf.pop("drawer_digit", None)
        elif refill_confirmed or ledger_retry_confirmed:
            memory["_form_dirty"] = False
            if isinstance(memory.get("verified_facts"), dict) and "form_state" in memory["verified_facts"]:
                _put_verified(
                    memory,
                    "form_state",
                    "cashier_form",
                    durability="ephemeral",
                    channel="page_event",
                    step=step,
                    exact_text=statuses[0][:160] if statuses else "refilled",
                    status="verified_active",
                )

    return memory
