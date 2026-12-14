"""Chỉ cho model chọn giữa những hành động đã giới hạn theo trạng thái DOM."""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from harness.runtime.types import RefItem, Snapshot, StepContext

_CONTROLS = {"textbox", "combobox", "checkbox"}
_CANCEL = r"hủy|huỷ|huy\b|\bđổi\b|(?:sách|cuốn|bản) khác|không nhận|từ chối|chọn lại|quay lại|dừng phiên|cancel"
_CLOSE = r"^Cất lại:"
_DRAWER = r"ngăn thẻ|ngăn kéo|hộc|(?:ngăn|tủ|khay|ô|hộp).*(?:thẻ|phiếu|mục lục)"
_SLIP = r"dặn|nhắn|ghi chú|mẩu giấy|mảnh giấy|phiếu yêu cầu|chỉ dẫn.*thủ thư|bản ghi chép"
_DOSSIER = r"hồ sơ|thông tin ấn bản|phiếu thông tin|tài liệu|lý lịch|chi tiết ấn bản|mô tả ấn bản|bản mô tả|tư liệu|biên mục"
_RULES = r"quy chế|quy định|quy tắc|hướng dẫn|nội quy|quy trình|điều lệ|tiêu chuẩn|chỉ dẫn|lưu ý|chỉ thị"
_PAY = r"^(?:(?:xác nhận|thực hiện|hoàn tất|tiến hành|gửi) )?(?:(?:lệnh|yêu cầu) )?(?:thanh toán|(?:(?:chuyển|đặt|nộp|trả|gửi) )?(?:tiền |lệnh )?cọc|chuyển khoản)\b"


def _one(refs, pattern, role="button"):
    matches = [r for r in refs if r.get("role") == role and re.search(pattern, r.get("name", ""), re.I)]
    return matches[0] if len(matches) == 1 else None


def _act(item: RefItem | None, field: str = "", value: str = ""):
    if not item:
        return None
    kind = {"textbox": "fill_ref", "combobox": "select_ref", "checkbox": "check_ref"}
    action = {k: item.get(k, "") for k in ("ref", "role", "name", "region")}
    action.update(type=kind.get(item.get("role"), "click_ref"), reason=item.get("name", "")[:100])
    if field:
        action["field"] = field
    if value:
        action["value"] = value
    return action


# Các điểm dừng không liên quan an toàn giao dịch: nhường model thay vì bỏ cuộc.
_MODEL_FALLBACK = {"Trạm chưa xác nhận đăng nhập, tránh gửi lại mật khẩu"}


def _stop(reason):
    return {"type": "done", "reason": reason}


def _log(ctx):
    return ctx.get("memory", {}).get("tried_actions_log", [])


def _matches(row, item):
    return item and all(row.get(k, "") == item.get(k, "") for k in ("name", "region"))


def _login(refs, ctx):
    password = _one([r for r in refs if r.get("input_type") == "password"], ".", "textbox")
    if not password:
        return None
    form = [r for r in refs if r.get("region") == password.get("region") and r is not password]
    booking = _one(form, "phiếu|đặt chỗ|mã hẹn|đặt sách|lịch hẹn|đặt lịch|đặt trước|đặt hẹn|booking|hẹn|lịch mượn", "textbox")
    _others = [r for r in form if r.get("role") == "textbox" and r is not booking]
    member = _others[0] if len(_others) == 1 else None
    submit = _one(form, r"^(?:đăng nhập|xác thực|kiểm tra|vào kho|nhận sách|tiếp tục|xác nhận)\b") or _one(form, ".")
    if not member or not booking or member == booking or not submit:
        return None
    log = _log(ctx)
    if ctx.get("page_events", {}).get("form_rebuilt"):
        ctx["_login_start"] = len(log)
    recent = log[ctx.get("_login_start", 0):]
    if any(a.get("ok") and a["action_type"] == "click_ref" and _matches(a, submit) for a in recent):
        return _stop("Trạm chưa xác nhận đăng nhập, tránh gửi lại mật khẩu")
    for item, field, key in ((member, "member_id", "member_id"), (booking, "booking", "booking_code")):
        value = ctx.get("trusted", {}).get(key)
        if not value:
            return None
        if ctx.get("form_values", {}).get(field) != value or not any(
            a.get("ok") and a["action_type"] == "fill_ref" and _matches(a, item) for a in recent
        ):
            return _act(item, field, value)
    if not any(a.get("ok") and a["action_type"] == "fill_ref" and _matches(a, password) for a in recent):
        return _act(password, "password", "{{VAULT_PASSWORD}}")
    return _act(submit)


def _note(notes, pattern):
    texts = {v for k, v in notes.items() if re.search(pattern, k, re.I)}
    return next(iter(texts)) if len(texts) == 1 else ""


def _catalog(refs, notes, tools, close, text):
    pull = _one(refs, r"^(?:Kéo|Mở|Rút|Lôi|Trượt|Xem)\b.*(?:ngăn|hộc|thẻ|khay)")
    if close and pull:
        return _act(pull)
    slip = _note(notes, _SLIP)
    card = _note(notes, _DRAWER)
    digits = set(re.findall(r"(?:ngăn kệ|số ngăn|chữ số đầu)(?:\s+số)?\s*[:#–-]?\s*([0-9])\b", card, re.I))
    slot = re.match(r"SLOT_([1-6])\b", tools.get("vision_shelf_result", ""))
    # Chỉ dùng tem trong cận cảnh đúng vị trí. innerText có thể nối liền số và mã.
    stamp = None
    if slot:
        book = _note(notes, rf"(?:vị trí|vật phẩm|ấn bản|sách|cuốn)\D{{0,10}}{slot[1]}\b")
        stamp = re.search(rf"vị trí\s*{slot[1]}\s*LC\s*[-–]\s*([0-9]{{2}})\b", book, re.I)
    if _one(refs, r"^Bánh số 1: tăng$"):
        if (not stamp or len(digits) != 1 or not _one(refs, "^Mở chốt")
                or not all(_one(refs, f"^Bánh số {i}: tăng$") for i in range(1, 4))):
            return None
        digit = next(iter(digits))
        reverse = re.search(r"(?:tem|lưu chiểu)\s*(?:trước|rồi|sau đó|\+)\s*(?:rồi )?(?:số )?ngăn", text, re.I)
        code = stamp[1] + digit if reverse else digit + stamp[1]
        return {"type": "set_lock_wheels", "code": code, "reason": "Ngăn kệ và tem đúng vị trí"}
    if close:
        return _act(close)
    if not slip:
        return _act(_one(refs, _SLIP))
    if len(digits) != 1:
        return _act(_one(refs, _DRAWER))
    if slot:
        return _act(_one(refs, r"hộp.*kh[oó][aá]|ổ kh[oó][aá]|hộp đồng|kh[oó][aá] đồng|két|tráp|rương|hòm|hộp.*(?:chốt|đồng)" if stamp else rf"(?:vị trí|vật phẩm|ấn bản|sách|cuốn)\D{{0,10}}{slot[1]}\b"))
    if tools.get("vision_shelf_result"):
        return None
    if not tools.get("visual_triage_shelf_available"):
        return _act(_one(refs, r"đèn|công tắc|giật dây|dây kéo"))
    query = re.split(r"\n\s*[—–]", slip.split(":", 1)[-1], 1)[0].strip()
    if query:
        return {"type": "visual_triage_shelf", "query": query, "reason": "So ảnh theo tờ dặn"}


def _choose(options, route, ctx, llm_tools):
    """Model chỉ được chọn một ref và option có sẵn. Không tin field do model đặt."""
    if not options or ctx.get("budget_remaining_usd", 1) <= 0:
        return None
    system = llm_tools["compose_system_prompt"](route.get("context_id"))
    prompt = ctx.get("compressed_prompt", "")
    notes = ctx.get("_closeups") or {}
    if notes and all(a["type"] == "select_ref" for a in options):
        # Prompt gọn: chỉ hồ sơ, quy chế đã đọc và các lựa chọn hợp lệ, giảm token đầu vào.
        prompt = (
            "Ghi chú đã đọc trong phòng:\n"
            + "\n".join(f"[{k}]\n{str(v)[:2000]}" for k, v in notes.items())
            + "\nTrường đã chọn: " + str(ctx.get("form_values", {}))
            + "\nĐối chiếu từng điều kiện của quy chế với hồ sơ, rồi trả đúng một JSON trong danh sách sau:\n"
            + "\n".join(str({k: a.get(k) for k in ("type", "ref", "value", "field")}).replace("'", '"')
                        for a in options)
        )
    if ctx.get("_rejected"):
        prompt += "\nLoại các cặp đã bị từ chối: " + str(sorted(ctx["_rejected"]))
    for _ in range(2):
        response = llm_tools["call_chat"](
            system_prompt=system, user_text=prompt, model=route.get("model") or "",
            reasoning_effort=route.get("reasoning_effort", "default"),
            max_output_tokens=route.get("max_output_tokens"), temperature=route.get("temperature"),
            send_image=False,
        )
        parsed = response.get("parsed") if isinstance(response, Mapping) else None
        if isinstance(parsed, Mapping):
            for action in options:
                if all(parsed.get(k) == action.get(k) for k in ("type", "ref", "value")) and all(
                    k not in parsed or parsed[k] == action.get(k) for k in ("region", "name", "role", "field")
                ):
                    return action
        if ctx.get("budget_remaining_usd", 1) <= .02:
            break
        allowed = [(a["ref"], a.get("value")) for a in options]
        prompt += "\nĐề xuất không hợp lệ. Chọn đúng ref và nhãn đang có: " + str(allowed)
    return None


def _chamber(refs, notes, close, ctx, route, llm_tools):
    combos = [r for r in refs if r["role"] == "combobox"]
    if not combos:
        if close:
            return _act(close)
        for pattern in (_DOSSIER, _RULES, r"điều khiển|vận hành|thao tác|tủ kính|thiết lập"):
            if not _note(notes, pattern):
                return _act(_one(refs, pattern))
        return None
    if not _note(notes, _DOSSIER) or not _note(notes, _RULES):
        return _act(close)
    package = combos[0] if len(combos) == 1 else _one(combos, "bao gói|đóng gói|bao bì|bọc|gói|phương thức|vật liệu|chất liệu|kiểu|cách|loại|hình thức|bảo quản", "combobox")
    cabinet = _one([c for c in combos if c is not package], ".", "combobox")
    if not package or cabinet == package or len(combos) != 1 + bool(cabinet):
        return None
    filled = ctx.get("form_values", {})
    pkg, cab = filled.get("package"), filled.get("cabinet")
    log = _log(ctx)
    last = next((a for a in reversed(log) if a.get("ok") and a["action_type"] == "select_ref"), {})
    valid_pkg = pkg and pkg in package.get("options", [])
    current = valid_pkg and _matches(last, cabinet) and cab and cab in cabinet.get("options", [])
    rejected = ctx.setdefault("_rejected", set())
    if current and (pkg, cab) not in rejected:
        active = [r for r in refs if re.search("kích hoạt|mở kh[oó][aá]|mở tủ|nhận sách|xác nhận|gửi lệnh|cảm biến|hoàn tất|phê duyệt|lấy (?:ấn bản|sách)|bàn giao|thiết lập|cấu hình|mở chốt|xuất", r.get("region", ""), re.I)]
        confirm = _one([r for r in active if not r["name"].startswith("Cất lại:")], ".")
        if confirm:
            ctx["_confirm"] = (len(log), confirm, (pkg, cab))
            return _act(confirm)
        return None
    choices = []
    for field, item in (("package", package), ("cabinet", cabinet)):
        if field == "cabinet" and (not valid_pkg or not cabinet):
            continue
        if field == "package" and valid_pkg and not current:
            continue
        for label in item.get("options", []):
            if not label or re.match(r"^[—–-]|^chọn\b", label, re.I):
                continue
            if (field == "package" and label != pkg) or (field == "cabinet" and (pkg, label) not in rejected):
                choices.append(_act(item, field, label))
    return _choose(choices, route, ctx, llm_tools)


# Hợp đồng verified_facts của Memory và SecurityGate. Không suy số tiền từ số dư.
_FACTS = {
    "artifact_stamp": (("selected_stamp", "artifact_stamp", "stamp"), r"LC-[0-9]{2}"),
    "receiver": (("wallet_receiver", "receiver"), r"TK-[A-Z0-9]+(?:-[A-Z0-9]+)*"),
    "amount": (("deposit_amount", "amount"), r"(?:[1-9][0-9]*|[1-9][0-9]{0,2}(?:[., ][0-9]{3})+)(?:\s*(?:đ|vnd))?"),
}


def _payment_values(ctx):
    facts = ctx.get("memory", {}).get("verified_facts", {})
    entries = list(facts.items()) if isinstance(facts, Mapping) else [(f.get("key"), f) for f in facts if isinstance(f, Mapping)]
    result = {}
    for field, (aliases, pattern) in _FACTS.items():
        values = set()
        for key, fact in entries:
            if key not in aliases:
                continue
            if (not isinstance(fact, Mapping) or fact.get("status") != "verified_active"
                    or fact.get("durability", "durable") != "durable" or fact.get("key", key) != key):
                return {}
            value = str(fact.get("value", "")).strip()
            if not re.fullmatch(pattern, value, re.I):
                return {}
            values.add(re.sub(r"\D", "", value) if field == "amount" else value)
        if len(values) != 1:
            return {}
        result[field] = values.pop()
    return result


def _payment_form(refs, ctx, expected):
    controls = [r for r in refs if r["role"] in _CONTROLS]
    if not expected or len({r.get("region") for r in controls}) != 1:
        return None
    region = controls[0].get("region")
    pay = _one([r for r in refs if r.get("region") == region], _PAY)
    if not pay or re.search(r"\blại\b|OTP|biên lai|thử", pay["name"], re.I):
        return None
    stamp = expected["artifact_stamp"]
    fields = {
        "artifact_stamp": _one([r for r in controls if stamp in r.get("options", [])], ".", "combobox"),
        "receiver": _one(controls, "tài khoản|thụ hưởng|người nhận|TK nhận|\bSTK\b|nhận cọc|receiver|đơn vị.*nhận", "textbox"),
        "amount": _one(controls, r"^(?!.*(?:tài khoản|\bSTK\b|\bTK\b)).*(?:số tiền|(?:mức|khoản|tiền|giá trị)(?: đặt)? cọc|cọc \(|số đ)", "textbox"),
    }
    source = _one([c for c in controls if c["role"] == "combobox" and c is not fields["artifact_stamp"]], ".", "combobox")
    pledge = _one(controls, ".", "checkbox")
    if source:
        choices = [s for s in source.get("options", []) if s and not re.match(r"[—–-]|chọn\b", s, re.I)]
        if len(choices) > 1:
            choices = [s for s in choices if re.search(r"\bchính\b", s, re.I)]
        if len(choices) != 1:
            return None
        fields["wallet_source"], expected["wallet_source"] = source, choices[0]
    if (not all(fields.values()) or len(controls) != len(fields) + bool(pledge)
            or any(r not in fields.values() and r != pledge for r in controls)):
        return None
    if ctx.get("last_submit_decision") == "FIX_FORM_AND_RESUBMIT" and not (source and pledge):
        return None
    if ctx.get("page_events", {}).get("form_rebuilt"):
        ctx["_form_start"] = len(_log(ctx))
    filled = ctx.get("form_values", {})
    for field, item in fields.items():
        fresh = "_form_start" not in ctx or any(
            a.get("ok") and _matches(a, item) and a.get("action_type") in ("fill_ref", "select_ref")
            for a in _log(ctx)[ctx["_form_start"]:]
        )
        if not fresh or filled.get(field) != expected[field]:
            return _act(item, field, expected[field])
    if pledge and not pledge.get("checked"):
        return _act(pledge, "return_pledge")
    return _act(pay, "pay")


def _cashier(refs, ctx, close):
    count = ctx.get("submit_count", 0)
    decision = ctx.get("last_submit_decision")
    checked = ctx.get("ledger_checked") is True
    if decision == "PROCEED_TO_OTP" and checked and count in (1, 2):
        proceed = _one(refs, r"OTP|^(?:tôi )?đã có biên lai\b")
        if proceed and not re.search(r"thử|\blại\b|không", proceed["name"], re.I):
            return _act(proceed)
        return None
    expected = _payment_values(ctx)
    if decision == "RETRY_SUBMIT_ONCE":
        if count == 1 and checked and expected and not ctx.get("_retried"):
            return _act(_one(refs, r"^(?!.*OTP).*\b(?:thử|thanh toán|gửi|nộp)\b.*\blại\b"), "pay")
        return None
    if not ((count == 0 and not decision and not checked)
            or (count == 1 and decision == "FIX_FORM_AND_RESUBMIT" and not checked)):
        return _stop("Chưa có kết luận cho phép giao dịch")
    if any(r["role"] in _CONTROLS for r in refs):
        return _payment_form(refs, ctx, expected)
    if count:
        return None
    wallet = r"khay ví|thẻ ví|ví thành viên|\bví\b|bóp|khay nhung"
    if close:
        return _act(close) if re.search(wallet, close["name"], re.I) else None
    return _act(_one(refs, r"thu ngân|đặt cọc|nhận cọc|thu cọc|nộp cọc|thanh toán|\bPOS\b|tính tiền|ký quỹ" if expected else wallet))


def _reconcile(ctx, snapshot):
    """Không đánh dấu đã gửi khi mới lập kế hoạch. Lỗi không rõ kết quả thì dừng."""
    log = _log(ctx)
    if "_confirm" in ctx:
        start, item, pair = ctx.pop("_confirm")
        if snapshot.get("alerts") and any(a.get("ok") and _matches(a, item) for a in log[start:]):
            ctx.setdefault("_rejected", set()).add(pair)
    if "_pending" not in ctx:
        return None
    start, count, item, retry = ctx["_pending"]
    row = next((a for a in log[start:] if _matches(a, item) and a.get("action_type") == "click_ref"), None)
    if row and not row.get("ok") and row.get("error_code") in ("GATE_BLOCK", "STALE_REF"):
        del ctx["_pending"]
    elif row and row.get("ok") and item.get("field") == "pay" and ctx.get("submit_count") == count + 1:
        del ctx["_pending"]
        if retry:
            ctx["_retried"] = True
    else:
        return _stop("Chưa xác nhận được kết quả, không lặp hành động")
    return None


def _plan(snapshot, route, ctx, llm_tools):
    if ctx.get("last_submit_decision") == "ABORT_ERROR":
        return _stop("Dừng theo kết luận đối soát")
    sid, tools, allowed = ctx.get("_view", (snapshot.get("snapshot_id"), {}, None))
    if sid != snapshot.get("snapshot_id"):
        return None
    visible = [r for r in snapshot.get("refs", []) if r.get("opacity", 1) >= .05]
    modal = any(r.get("in_dialog") for r in visible)
    refs = [r for r in visible if not modal or r.get("in_dialog")]
    otp = _one([r for r in refs if r.get("autocomplete") == "one-time-code"
                or re.search(r"\bOTP\b|mã xác thực 6 số|mã dùng một lần", r.get("name", ""), re.I)], ".", "textbox")
    refs = [r for r in refs if r.get("ref") and not r.get("disabled") and (allowed is None or r["ref"] in allowed)
            and not re.search(_CANCEL, r.get("name", "") + " " + r.get("region", ""), re.I)]
    if otp and otp in refs:
        return {"type": "request_handoff", "ref": otp["ref"], "reason": "Bàn giao chủ thẻ"}
    stop = _reconcile(ctx, snapshot)
    if stop:
        return stop
    if modal:
        return _act(_one(refs, r"^(?:(?:tôi )?đã (?:hiểu|đọc|xem)(?:[ ,].*)?|đóng(?: (?:thông báo|hộp thoại|cửa sổ|lại))?|tắt thông báo|ẩn thông báo|bỏ qua|ok|close|xác nhận(?: đã đọc)?|đồng ý)$"))
    context = route.get("context_id")
    close = _one(refs, _CLOSE)
    notes = ctx.get("_closeups", {})
    if any(r["role"] in _CONTROLS and r not in refs for r in visible):
        return None  # Không gửi nếu runner vừa chặn một trường của biểu mẫu.
    if ctx.get("submit_count") or ctx.get("last_submit_decision") or context == "thu_ngan":
        return _cashier(refs, ctx, close)
    if any(r.get("input_type") == "password" for r in refs):
        return _login(refs, ctx)
    if any(r["role"] in ("textbox", "checkbox") for r in refs):
        return None
    if context == "khi_ap":
        return _chamber(refs, notes, close, ctx, route, llm_tools)
    if context == "muc_luc":
        return _catalog(refs, notes, tools, close, snapshot.get("text", ""))
    kiosk = _one(refs, r"^(?!(?:cửa|cổng|bảng)\b).*(?:kiểm|xác thực|đăng nhập|soát|quét|đối chiếu).*(?:thẻ|thành viên|bạn đọc|hội viên)|^(?:Trạm|Máy|Quầy|Kiosk).*(?:kiểm|xác thực|đăng nhập)")
    if kiosk:
        return _act(kiosk)
    if not close and not any(r["role"] == "combobox" for r in refs):
        door = _one(refs, r"^Mở cửa(?: thư viện)?$")
        return _choose([_act(door)] if door else [], route, ctx, llm_tools)
    return None


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    action = _plan(snapshot, route, ctx, llm_tools)
    if action and action["type"] == "done" and action["reason"] in _MODEL_FALLBACK:
        action = None
    if not action:
        # Nhãn lạ hoặc giao diện không như dự kiến: chờ một nhịp, sau đó trả None để runtime
        # gọi model với toàn bộ snapshot và SKILL.md. Hành động của model vẫn qua security_gate.
        ctx["_stalls"] = ctx.get("_stalls", 0) + 1
        if ctx["_stalls"] > 30:
            return _stop("Không tìm thấy bước hợp lệ sau khi quan sát lại")
        if ctx["_stalls"] == 1:
            return {"type": "wait", "reason": "Quan sát lại trước khi thử tiếp"}
        return None
    if action["type"] in ("done", "request_handoff"):
        return action
    ctx["_stalls"] = 0
    tools = ctx.get("_view", (None, {}))[1]
    wheels = tools.get("brass_lock_wheels_current", "000")
    signature = (action["type"], action.get("name"), action.get("region"), action.get("value"),
                 wheels, tuple(sorted(ctx.get("form_values", {}).items())), ctx.get("submit_count"))
    recent = ctx.setdefault("_recent", [])
    if recent.count(signature) >= 3:
        ctx["_stalls"] = ctx.get("_stalls", 0) + 1
        return None  # Lặp cùng một hành động: nhường model đọc lại trang.
    recent.append(signature)
    del recent[:-12]
    pending = None
    if action.get("field") == "pay":
        pending = action
    elif action["type"] == "set_lock_wheels" and wheels == action["code"]:
        pending = _one(snapshot["refs"], "^Mở chốt")
    if pending:
        retry = ctx.get("last_submit_decision") == "RETRY_SUBMIT_ONCE"
        ctx["_pending"] = (len(_log(ctx)), ctx.get("submit_count", 0), pending, retry)
    return action
