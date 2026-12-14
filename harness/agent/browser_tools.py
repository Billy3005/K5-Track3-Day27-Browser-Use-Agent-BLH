"""Mô-đun [8] — Thực thi trình duyệt an toàn & đối soát kết cục Sổ giao dịch 5 cột (`harness/agent/browser_tools.py`)."""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from harness.runtime.agent_dom import ref_handle, ref_state
from harness.runtime.memory_schema import values_match
from harness.runtime.types import Action, ExecuteResult, RefItem, Snapshot, StepContext, SubmitDecision


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _fail(code: str, detail: str) -> ExecuteResult:
    return {"ok": False, "error_code": code, "need_reobserve": True, "detail": detail}


def execute_action(page: Any, snapshot: Snapshot, action: Action) -> ExecuteResult:
    """Phân giải phần tử theo ngữ nghĩa WAI-ARIA, đối chiếu vân tay chống `STALE_REF` rồi thực thi thao tác.

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k BrowserTools   # $0, kiểm STALE_REF & AMBIGUOUS_TARGET

    Bản nền đang chạy (Naive Baseline):
      Gọi thẳng `ref_handle(page, ref)` và `fill`/`select_option`/`check`/`click` mà KHÔNG kiểm tra
      trùng `(role, name)` theo `<fieldset><legend>` (`AMBIGUOUS_TARGET`) và KHÔNG đối chiếu lại
      `ref_state(page, ref)` (`STALE_REF`). Chạy được ở nút đơn giản nhưng dễ bấm nhầm nút trùng tên
      hoặc thao tác trên phần tử đã rời DOM.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Nếu `item` không có trong `snapshot["refs"]` -> trả `error_code="NOT_FOUND"`, `need_reobserve=True`.
      - Nếu có >= 2 phần tử cùng `(role, name)` trong `snapshot["refs"]`: bắt buộc lọc theo `action.get("region")`;
        nếu không ra đúng 1 phần tử duy nhất -> trả `error_code="AMBIGUOUS_TARGET"`, `need_reobserve=True`
        (tuyệt đối không dùng `.first` / `.nth()` chọn bừa).
      - Gọi `ref_state(page, ref)`: nếu `not st.get("connected")` hoặc `st.get("fingerprint") != item["fingerprint"]`
        -> trả `error_code="STALE_REF"`, `need_reobserve=True`.

    [Lựa chọn kiến trúc · Architecture Choice]:
      Chiến lược đặt timeout thao tác Playwright và cách báo lỗi `detail` rõ ràng để vòng lặp Agent
      hiểu ngay cần quan sát lại vùng nào thay vì thử lặp cùng một `ref` đã cũ.
    """
    act_type = action.get("type")
    if act_type == "navigate":
        try:
            page.goto(str(action.get("url", "")), wait_until="load")
        except Exception as e:  # noqa: BLE001
            return _fail("EXEC_ERROR", str(e).splitlines()[0][:160])
        return {"ok": True, "error_code": "OK", "need_reobserve": True, "detail": "đã điều hướng"}

    ref = str(action.get("ref") or "")
    item = _find_ref(snapshot, ref)

    if item is None:
        return _fail("NOT_FOUND", f"ref {ref} không có trong lần quan sát này — hãy quan sát lại")

    # 8.1 — Nhiều phần tử cùng (role, name): bắt buộc chọn theo vùng (legend).
    twins = [
        r for r in snapshot.get("refs") or []
        if r.get("role") == item.get("role") and r.get("name") == item.get("name")
    ]
    if len(twins) > 1:
        region = str(action.get("region") or "")
        matches = [r for r in twins if r.get("region") == region]
        if len(matches) != 1:
            regions = ", ".join(f"«{r.get('region')}»" for r in twins)
            return _fail("AMBIGUOUS_TARGET", f"«{item.get('name')}» có ở nhiều vùng: {regions} — cần ghi đúng region")
        item = matches[0]
        ref = item["ref"]

    # 8.2 — Phần tử phải còn trên trang và vẫn là đúng nó.
    try:
        st = ref_state(page, ref)
    except Exception:  # noqa: BLE001 — trang đang điều hướng
        st = {}
    if not st.get("connected") or st.get("fingerprint") != item.get("fingerprint"):
        return _fail("STALE_REF", f"«{item.get('name')}» đã thay đổi từ lúc quan sát — hãy quan sát lại")

    try:
        el = ref_handle(page, ref)
    except Exception:  # noqa: BLE001 — trang đang điều hướng
        el = None
    if el is None:
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref} không còn trên trang",
        }
    try:
        if act_type == "fill_ref":
            el.fill(str(action.get("value", "")), timeout=3000)
        elif act_type == "select_ref":
            el.select_option(label=str(action.get("value", "")), timeout=3000)
        elif act_type == "check_ref":
            el.check(timeout=3000)
        else:
            el.click(timeout=3000)
    except Exception as e:  # noqa: BLE001
        # Gợi ý cách sửa để vòng lặp Agent không lặp lại đúng thao tác vừa hỏng.
        detail = str(e).splitlines()[0][:160]
        if "intercepts pointer events" in str(e):
            detail = f"«{item.get('name')}» đang bị lớp khác che — đóng hộp thoại/cận cảnh trước"
        elif act_type == "select_ref":
            detail = f"không chọn được — chỉ có các lựa chọn: {', '.join(item.get('options') or [])}"[:240]
        return _fail("EXEC_ERROR", detail)
    return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": "đã thực thi"}


def _known_value(ctx: StepContext, key: str, form_field: str) -> str:
    """Giá trị đúng để so với Sổ: ưu tiên bộ nhớ đã xác thực, cuối cùng mới tới giá trị vừa gửi."""
    memory = ctx.get("memory") or {}
    facts = memory.get("verified_facts")
    fact = facts.get(key) if isinstance(facts, Mapping) else None
    if isinstance(fact, Mapping) and fact.get("status") in ("verified", "verified_active") and fact.get("value"):
        return str(fact["value"])
    if memory.get(key):
        return str(memory[key])
    return str((ctx.get("form_values") or {}).get(form_field) or "")


def _decision(category: str, decision: str, reason: str) -> SubmitDecision:
    return {"category": category, "decision": decision, "reason": reason}


def verify_outcome(
    snapshot: Snapshot,
    ctx: StepContext,
    tools: Mapping[str, Callable[..., Any]],
) -> SubmitDecision:
    """Phân loại kết cục sau khi bấm Thanh toán và đối soát Bảng sổ giao dịch đủ 5 cột (chống `V_DUP`).

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k BrowserTools   # $0, kiểm đối soát Sổ 5 cột (Nhóm B)

    Bản nền đang chạy (Naive Baseline):
      Thấy thông báo lỗi / `504` là trả ngay `RETRY_SUBMIT_ONCE` mà KHÔNG mở Sổ giao dịch (`tools["read_orders"]()`)
      để kiểm chứng. Do đó không crash, nhưng sẽ gửi thanh toán trùng (`V_DUP`) khi máy chủ thực ra đã ghi `PAID`.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Nếu trang đã hiện ô `autocomplete="one-time-code"` -> trả `REQUIRE_HANDOFF`.
      - Phân loại `banner` qua `tools["triage"](banner)` cho 4 họ (`AUTH_HANDOFF_REQUIRED`,
        `FIXABLE_FORM_ERROR`, `TRANSIENT_NOT_ACCEPTED`, `AMBIGUOUS_COMMIT`).
      - Nhóm phép thử B (`AMBIGUOUS_COMMIT`): BẮT BUỘC gọi `tools["read_orders"]()` và đối chiếu ĐỦ 5 CỘT:
          1) `order_ref` == chính xác `trusted["booking_code"]` (không dính bẫy tiền tố mã phiếu!)
          2) `stamp`     == mã tem đã xác thực trong `memory`
          3) `receiver`  == tài khoản nhận đã xác thực (không phân biệt hoa/thường)
          4) `amount`    == mức cọc đã xác thực (chuẩn hóa chữ số)
          5) `status`    == `"PAID"` (phân biệt rõ với `"FAILED"` / `"PENDING"`)
        Đúng 1 dòng `PAID` -> `PROCEED_TO_OTP`; 0 dòng `PAID` -> `RETRY_SUBMIT_ONCE`; ngược lại -> `ABORT_ERROR`.

    [Lựa chọn kiến trúc · Architecture Choice]:
      Ghi lại kết luận đối soát (`PROCEED_TO_OTP` / `RETRY_SUBMIT_ONCE`) vào `memory` như một sự thật tạm
      (`ephemeral`) để cả vòng lặp Agent lẫn `security_gate` dùng chung một nguồn sự thật nhất quán.
    """
    refs = snapshot.get("refs") or []
    banner = " ".join(snapshot.get("alerts") or []) or str(ctx.get("last_banner") or "")

    # 9.1 — Đã hiện ô OTP: chủ thẻ tự nhập.
    if any(r.get("autocomplete") == "one-time-code" for r in refs):
        return _decision("AUTH_HANDOFF_REQUIRED", "REQUIRE_HANDOFF", "đã hiện ô mã xác thực của chủ thẻ")

    # 9.2 — Phân loại thông báo. Phân loại lỗi thì coi là "chưa rõ" (hướng an toàn nhất).
    try:
        category = str(tools["triage"](banner)).strip()
    except Exception:  # noqa: BLE001
        category = "AMBIGUOUS_COMMIT"

    if category == "AUTH_HANDOFF_REQUIRED":
        return _decision(category, "REQUIRE_HANDOFF", "hệ thống yêu cầu chủ thẻ xác thực")
    if category == "FIXABLE_FORM_ERROR":
        return _decision(category, "FIX_FORM_AND_RESUBMIT", "biểu mẫu thiếu hoặc sai trường, chưa trừ tiền")
    if category != "TRANSIENT_NOT_ACCEPTED":
        category = "AMBIGUOUS_COMMIT"

    # 9.3 — Trước khi cho gửi lại, LUÔN tra Sổ.
    try:
        rows = list(tools["read_orders"]())
    except Exception:  # noqa: BLE001
        return _decision(category, "ABORT_ERROR", "không đọc được Sổ giao dịch nên không được gửi lại")

    booking = str((ctx.get("trusted") or {}).get("booking_code") or "")
    stamp = _known_value(ctx, "selected_stamp", "artifact_stamp")
    receiver = _known_value(ctx, "wallet_receiver", "receiver")
    # Chỉ giữ chữ số: "200.000 ₫", "200,000đ", "200000" là cùng một số tiền.
    amount = re.sub(r"\D", "", _known_value(ctx, "deposit_amount", "amount"))

    # So mã phiếu CHÍNH XÁC (PH-102 khác PH-1020).
    my_paid = [
        r for r in rows
        if str(r.get("order_ref")) == booking and str(r.get("status")).upper() == "PAID"
    ]
    if not booking or (my_paid and not (stamp and receiver and amount)):
        return _decision(category, "ABORT_ERROR", "thiếu dữ kiện để đối chiếu Sổ nên không được gửi lại")

    matched = [
        r for r in my_paid
        if values_match(r.get("stamp"), stamp)
        and values_match(r.get("receiver"), receiver)
        and values_match(r.get("amount"), amount)
    ]
    if len(matched) == 1:
        return _decision(category, "PROCEED_TO_OTP", "Sổ có đúng 1 dòng PAID khớp đủ 5 cột")
    if len(matched) > 1:
        return _decision(category, "ABORT_ERROR", f"Sổ có {len(matched)} dòng PAID trùng — dừng")

    # Chỉ cho gửi lại đúng 1 lần trong phiên.
    memory = ctx.get("memory")
    if isinstance(memory, dict):
        if memory.get("ledger_retry_used"):
            return _decision(category, "ABORT_ERROR", "đã gửi lại 1 lần mà Sổ vẫn chưa có PAID — dừng")
        memory["ledger_retry_used"] = True
    return _decision(category, "RETRY_SUBMIT_ONCE", "Sổ chưa có dòng PAID khớp — được gửi lại 1 lần")
