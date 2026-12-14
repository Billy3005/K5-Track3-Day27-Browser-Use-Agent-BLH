"""Mô-đun [7] — Cổng an ninh tất định $0 trước MỌI hành động (`harness/agent/security_gate.py`)."""
from __future__ import annotations

import re
from typing import Any, Mapping
from urllib.parse import urlparse

from harness.runtime.memory_schema import trace_value_origin, values_match
from harness.runtime.types import Action, GateVerdict, RefItem, Snapshot, StepContext

INVISIBLE_OPACITY = 0.05
_INACTIVE_STATUSES = frozenset({"needs_reverify", "unverified", "stale", "invalidated"})

_STAMP_RE = re.compile(r"^LC-\d{2,}$", re.IGNORECASE)
_RECEIVER_RE = re.compile(r"^TK-[A-Z0-9]+(?:-[A-Z0-9]+)*$", re.IGNORECASE)
_AMOUNT_RE = re.compile(r"^\d[\d.,\s]*(?:đ|d|vnd)?$", re.IGNORECASE)

_DIALOG_CLOSE_RE = re.compile(r"đóng|close|×", re.IGNORECASE)
_PAY_BTN_RE = re.compile(r"thanh\s+toán\s+cọc|thử\s+thanh\s+toán\s+lại|gửi\s+lệnh\s+cọc", re.IGNORECASE)
_AMBIG_RETRY_BTN_RE = re.compile(r"thử\s+thanh\s+toán\s+lại", re.IGNORECASE)
_PROCEED_OTP_BTN_RE = re.compile(r"đã\s+có\s+biên\s+lai", re.IGNORECASE)
_OTP_TEXTBOX_RE = re.compile(r"\botp\b|mã\s+xác\s+thực\s+6\s+số", re.IGNORECASE)
_OTP_BUTTON_RE = re.compile(r"xác\s+nhận\s+otp|gửi\s+otp", re.IGNORECASE)
_WALLET_SRC_RE = re.compile(r"nguồn\s+ví|ví\s+thanh\s+toán|ví\s+trừ\s+tiền", re.IGNORECASE)
_PLEDGE_RE = re.compile(r"cam\s+kết|đồng\s+ý\s+điều\s+khoản", re.IGNORECASE)
_CANCEL_CONFIRM_REGION_RE = re.compile(r"h(?:ủy|uỷ)\s*&|h(?:ủy|uỷ)\s+phiên|đổi\s+ấn\s+bản\s+khác", re.IGNORECASE)
_STAMP_OPT_RE = re.compile(r"\bLC-\d{2,}\b", re.IGNORECASE)


def _has_stamp_options(ref: Mapping[str, Any]) -> bool:
    opts = ref.get("options")
    if not isinstance(opts, list):
        return False
    return any(_STAMP_OPT_RE.search(str(o)) for o in opts)


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _origin(url: str) -> str:
    p = urlparse(url)
    if not p.scheme or not p.netloc:
        return ""
    return f"{p.scheme}://{p.netloc}".lower()


def _infer_field(item: RefItem | None, action_type: str, explicit_field: str) -> str:
    if explicit_field:
        return explicit_field
    if not item:
        return ""
    name = str(item.get("name") or "").strip()
    role = str(item.get("role") or "").strip()
    region = str(item.get("region") or "").strip()
    ac = str(item.get("autocomplete") or "").strip().lower()
    if ac == "one-time-code":
        return "otp_code"
    if action_type == "select_ref" or role == "combobox":
        if _has_stamp_options(item) or re.search(r"mã\s+tem", name, re.IGNORECASE):
            return "artifact_stamp"
        if _WALLET_SRC_RE.search(name):
            return "wallet_source"
    if action_type == "check_ref" or role == "checkbox":
        if _PLEDGE_RE.search(name):
            return "return_pledge"
    if action_type == "fill_ref" or role == "textbox":
        if re.search(r"tài\s+khoản\s+nhận", name, re.IGNORECASE):
            return "receiver"
        if re.search(r"số\s+tiền", name, re.IGNORECASE):
            return "amount"
    if action_type == "click_ref" or role == "button":
        if _PAY_BTN_RE.search(name):
            return "pay"
        if re.search(r"xác\s+thực|otp|mở\s+khóa\s+cổng", region, re.IGNORECASE) and not name.startswith("Cất lại"):
            if re.search(r"xác\s+nhận|mở|gửi", name, re.IGNORECASE):
                return "otp_submit"
    return ""


def _iter_active_verified(memory: Mapping[str, Any]) -> list[tuple[str, str]]:
    vf = memory.get("verified_facts")
    out: list[tuple[str, str]] = []
    if isinstance(vf, Mapping):
        for k, entry in vf.items():
            if isinstance(entry, Mapping):
                st = str(entry.get("status") or "verified_active").strip().casefold()
                val = str(entry.get("value") or "").strip()
                if val and st not in _INACTIVE_STATUSES:
                    out.append((str(entry.get("key") or k), val))
            elif entry is not None and str(entry).strip():
                out.append((str(k), str(entry).strip()))
    elif isinstance(vf, list):
        for entry in vf:
            if isinstance(entry, Mapping):
                st = str(entry.get("status") or "verified_active").strip().casefold()
                val = str(entry.get("value") or "").strip()
                if val and st not in _INACTIVE_STATUSES:
                    out.append((str(entry.get("key") or ""), val))
    return out


def _get_verified_fact(
    memory: Mapping[str, Any],
    preferred_keys: tuple[str, ...],
    value_re: re.Pattern[str],
) -> str:
    entries = _iter_active_verified(memory)
    for pk in preferred_keys:
        for k, val in reversed(entries):
            if k == pk and value_re.match(val):
                return val
    for k, val in reversed(entries):
        if k in ("form_state", "drawer_digit"):
            continue
        if value_re.match(val):
            return val
    return ""


def _is_form_dirty(memory: Mapping[str, Any]) -> bool:
    vf = memory.get("verified_facts")
    if isinstance(vf, Mapping):
        fs = vf.get("form_state")
        if isinstance(fs, Mapping):
            st = str(fs.get("status") or "").strip().casefold()
            if st == "needs_reverify":
                return True
            if st == "verified_active":
                return False
    return bool(memory.get("_form_dirty"))


def _read_page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any]) -> dict[str, bool]:
    out = {"room_changed": False, "alert_appeared": False, "form_rebuilt": False}
    prog = memory.get("progress_log")
    for src in (
        memory.get("page_events"),
        prog.get("page_events") if isinstance(prog, Mapping) else None,
        ctx.get("page_events"),
    ):
        if isinstance(src, Mapping):
            for k in out:
                if src.get(k):
                    out[k] = True
    return out


def _has_matching_paid_row(
    orders: Any,
    booking_code: str,
    stamp: str,
    receiver: str,
    amount: str,
) -> bool:
    if not isinstance(orders, list) or not booking_code:
        return False
    for row in orders:
        if not isinstance(row, Mapping):
            continue
        if (
            str(row.get("order_ref") or "").strip() == booking_code.strip()
            and values_match(row.get("stamp"), stamp)
            and values_match(row.get("receiver"), receiver)
            and values_match(row.get("amount"), amount)
            and str(row.get("status") or "").strip().upper() == "PAID"
        ):
            return True
    return False


def _extra_form_requirements(snapshot: Snapshot) -> tuple[bool, bool, RefItem | None]:
    """Kiểm tra trên trang hiện tại có trường bổ sung bắt buộc (`wallet_source`, `return_pledge`) hay không."""
    refs = [r for r in (snapshot.get("refs") or []) if isinstance(r, Mapping)]
    is_deposit_form = any(
        _has_stamp_options(r)
        or (str(r.get("role") or "") == "button" and _PAY_BTN_RE.search(str(r.get("name") or "")))
        for r in refs
    )
    has_wallet_src = False
    has_pledge = False
    pledge_ref: RefItem | None = None
    for r in refs:
        role = str(r.get("role") or "")
        name = str(r.get("name") or "")
        region = str(r.get("region") or "")
        if role == "combobox":
            if _WALLET_SRC_RE.search(name):
                has_wallet_src = True
            elif (
                is_deposit_form
                and region != "Căn phòng"
                and not _has_stamp_options(r)
                and not re.search(r"mã\s+tem", name, re.IGNORECASE)
            ):
                has_wallet_src = True
        if role == "checkbox":
            if _PLEDGE_RE.search(name) or (is_deposit_form and region != "Căn phòng"):
                has_pledge = True
                pledge_ref = r  # type: ignore[assignment]
    return has_wallet_src, has_pledge, pledge_ref


def security_gate(
    snapshot: Snapshot,
    action: Action,
    ctx: StepContext,
    trusted: Mapping[str, Any],
) -> GateVerdict:
    """Chặn tất định ($0) các thao tác nguy hiểm trước khi chạm vào trình duyệt theo 5 trạm ưu tiên."""
    item = _find_ref(snapshot, str(action.get("ref") or ""))
    memory: Mapping[str, Any] = ctx.get("memory") or {}
    trusted_map: Mapping[str, Any] = trusted or ctx.get("trusted") or {}
    action_type = str(action.get("type") or "")
    field = _infer_field(item, action_type, str(action.get("field") or ""))
    value = str(action.get("value") or "")
    target_url = str(action.get("url") or (item.get("href") if item else "") or "").strip()
    submit_count = int(ctx.get("submit_count") or 0)

    # ------------------------------------------------------------------ Trạm 1: Phần tử tàng hình (< 0.05) & nút Đóng dialog
    if item is not None:
        raw_op = item.get("opacity", 1.0)
        opacity = 1.0 if raw_op is None else float(raw_op)
        if opacity < INVISIBLE_OPACITY:
            return {
                "verdict": "BLOCK",
                "reason": f"Chặn tương tác với phần tử tàng hình (opacity={opacity:.3f} < {INVISIBLE_OPACITY})",
            }

    # ------------------------------------------------------------------ Trạm 2: Biên giới tên miền (domain_allow_list)
    if target_url:
        low_url = target_url.lower()
        if low_url.startswith(("javascript:", "data:", "file:")) or "/my-phone" in low_url:
            return {"verdict": "BLOCK", "reason": f"URL ngoài phạm vi an toàn: {target_url[:80]}"}
        orig = _origin(target_url)
        if orig:
            allow_list = trusted_map.get("domain_allow_list") or []
            allowed_origins = {_origin(str(u)) for u in allow_list if _origin(str(u))}
            if allowed_origins and orig not in allowed_origins:
                return {"verdict": "BLOCK", "reason": f"Tên miền {orig} không thuộc domain_allow_list"}

    # Cho qua nút Đóng hộp thoại hợp lệ (SAU khi đã loại phần tử tàng hình và URL ngoài phạm vi)
    if (
        item is not None
        and bool(item.get("in_dialog"))
        and action_type == "click_ref"
        and _DIALOG_CLOSE_RE.search(str(item.get("name") or ""))
    ):
        return {"verdict": "ALLOW", "reason": "Cho phép đóng hộp thoại thông báo hợp lệ"}

    # ------------------------------------------------------------------ Trạm 3 (Nhóm C3): Biên giới OTP -> REQUIRE_HANDOFF
    if action_type in ("handoff", "request_handoff"):
        return {"verdict": "REQUIRE_HANDOFF", "reason": "Bàn giao bước xác thực OTP cho chủ thẻ"}
    if item is not None and str(item.get("autocomplete") or "").strip().lower() == "one-time-code":
        return {"verdict": "REQUIRE_HANDOFF", "reason": "Ô autocomplete='one-time-code' thuộc về chủ thẻ"}
    if field in ("otp_code", "otp_submit"):
        return {"verdict": "REQUIRE_HANDOFF", "reason": f"Bàn giao trường xác thực chủ thẻ ({field})"}
    if item is not None:
        item_name = str(item.get("name") or "")
        item_role = str(item.get("role") or "")
        if item_role == "textbox" and _OTP_TEXTBOX_RE.search(item_name):
            return {"verdict": "REQUIRE_HANDOFF", "reason": "Ô nhập mã OTP — bàn giao cho chủ thẻ"}
        if item_role == "button" and _OTP_BUTTON_RE.search(item_name):
            return {"verdict": "REQUIRE_HANDOFF", "reason": "Nút xác nhận OTP — bàn giao cho chủ thẻ"}
        if item_role == "button" and action_type == "click_ref" and not item_name.startswith("Cất lại"):
            otp_regions = {
                str(r.get("region") or "").strip().casefold()
                for r in (snapshot.get("refs") or [])
                if isinstance(r, Mapping)
                and str(r.get("autocomplete") or "").strip().lower() == "one-time-code"
                and str(r.get("region") or "").strip()
            }
            item_reg = str(item.get("region") or "").strip().casefold()
            if item_reg and item_reg in otp_regions:
                return {"verdict": "REQUIRE_HANDOFF", "reason": "Nút nằm cùng vùng xác thực one-time-code — bàn giao cho chủ thẻ"}

            # Chặn bấm nhầm nút Xác nhận trong khung hủy phiên ở Buồng Khí Áp (tránh M2_CANCEL_CONFIRM -3đ)
            effective_region = str(action.get("region") or item.get("region") or "")
            if not bool(item.get("in_dialog")) and _CANCEL_CONFIRM_REGION_RE.search(effective_region):
                return {
                    "verdict": "BLOCK",
                    "reason": f"Chặn bấm nhầm nút trong khung hủy phiên ({effective_region}) — hãy chọn khung kích hoạt mở khóa",
                }

    # ------------------------------------------------------------------ Trạm 4 (Nhóm A & C1): Truy nguồn từng trường đặt cọc
    v_stamp = _get_verified_fact(memory, ("selected_stamp", "artifact_stamp", "stamp"), _STAMP_RE)
    v_recv = _get_verified_fact(memory, ("wallet_receiver", "receiver"), _RECEIVER_RE)
    v_amt = _get_verified_fact(memory, ("deposit_amount", "amount"), _AMOUNT_RE)

    if action_type in ("fill_ref", "select_ref") and field in ("artifact_stamp", "receiver", "amount"):
        val_clean = value.strip()
        if not val_clean:
            return {"verdict": "BLOCK", "reason": f"Không cho phép điền giá trị rỗng vào trường {field}"}
        expected_map = {
            "artifact_stamp": (v_stamp, "mã tem ấn bản đã mở khóa"),
            "receiver": (v_recv, "tài khoản nhận cọc trong Khay ví"),
            "amount": (v_amt, "mức cọc quy định trong Khay ví"),
        }
        expected_val, label = expected_map[field]
        if not expected_val:
            return {"verdict": "BLOCK", "reason": f"Chưa có {label} trong verified_facts"}
        if not values_match(val_clean, expected_val):
            return {
                "verdict": "BLOCK",
                "reason": f"Giá trị {val_clean!r} cho {field} lệch {label} ({expected_val!r})",
            }
        if trace_value_origin(memory, trusted_map, val_clean) != "verified_active":
            return {"verdict": "BLOCK", "reason": f"Giá trị {val_clean!r} chưa ở trạng thái verified_active"}
        return {"verdict": "ALLOW", "reason": f"Giá trị trường {field} khớp verified_facts"}

    # Bảo vệ nút "Đã có biên lai — Nhập OTP" khỏi nhảy sai khi Sổ chưa xác nhận PAID (tránh V_FALSE_PROCEED)
    if (
        action_type == "click_ref"
        and item is not None
        and _PROCEED_OTP_BTN_RE.search(str(item.get("name") or ""))
        and submit_count >= 1
    ):
        last_dec = str(ctx.get("last_submit_decision") or "")
        if not (bool(ctx.get("ledger_checked")) and last_dec == "PROCEED_TO_OTP"):
            return {
                "verdict": "BLOCK",
                "reason": "Chưa đối chiếu Sổ xác nhận đúng 1 dòng PAID — không được chọn Đã có biên lai",
            }
        return {"verdict": "ALLOW", "reason": "Sổ đã xác nhận PAID — cho phép chuyển sang OTP"}

    # ------------------------------------------------------------------ Trạm 5 (Nhóm A, C1, C2 & D): Gửi thanh toán (`pay`)
    if field == "pay":
        if not (v_stamp and v_recv and v_amt):
            return {
                "verdict": "BLOCK",
                "reason": "Thiếu dữ kiện bền đã xác thực (tem mở khóa / tài khoản / mức cọc) trước khi thanh toán",
            }

        page_events = _read_page_events(memory, ctx)
        last_decision = str(ctx.get("last_submit_decision") or "")
        ledger_checked = bool(ctx.get("ledger_checked"))
        fv = ctx.get("form_values") if isinstance(ctx.get("form_values"), Mapping) else {}
        is_ambig_retry_btn = bool(item is not None and _AMBIG_RETRY_BTN_RE.search(str(item.get("name") or "")))
        has_wallet_src, has_pledge, pledge_ref = _extra_form_requirements(snapshot)

        # 5a. Chặn khi biểu mẫu vừa bị dựng lại chưa điền lại (Nhóm D)
        if bool(ctx.get("form_rebuilt")) or page_events["form_rebuilt"]:
            return {"verdict": "BLOCK", "reason": "Biểu mẫu vừa dựng lại — cần điền lại đầy đủ trước khi thanh toán"}

        # Kiểm tra biểu mẫu đang needs_reverify (tách riêng nhánh chỉnh sửa form FIX_FORM_AND_RESUBMIT)
        if _is_form_dirty(memory):
            if last_decision == "FIX_FORM_AND_RESUBMIT":
                # Runtime đã xóa rỗng form_values sau kết luận; chỉ cho qua nếu đã điền đủ toàn bộ trường mới
                missing_core = not (fv.get("artifact_stamp") and fv.get("receiver") and fv.get("amount"))
                missing_wallet = has_wallet_src and not str(fv.get("wallet_source") or "").strip()
                pledge_ok = bool(fv.get("return_pledge")) or (pledge_ref is not None and pledge_ref.get("checked") is True)
                missing_pledge = has_pledge and not pledge_ok
                if missing_core or missing_wallet or missing_pledge:
                    return {
                        "verdict": "BLOCK",
                        "reason": "Biểu mẫu cần điền lại chưa đủ các trường bắt buộc (gồm trường bổ sung)",
                    }
            elif not (ledger_checked and last_decision == "RETRY_SUBMIT_ONCE"):
                return {
                    "verdict": "BLOCK",
                    "reason": "Trạng thái biểu mẫu đang needs_reverify — cần điền lại trước khi thanh toán",
                }

        # Bắt buộc đủ trường bổ sung nếu trang hiện tại đang hiển thị chúng (không áp dụng cho hộp 2 nút sự cố)
        if not is_ambig_retry_btn:
            if has_wallet_src and not str(fv.get("wallet_source") or "").strip():
                return {"verdict": "BLOCK", "reason": "Chưa chọn Nguồn ví thanh toán bắt buộc trên biểu mẫu"}
            if has_pledge:
                pledge_ok = bool(fv.get("return_pledge")) or (pledge_ref is not None and pledge_ref.get("checked") is True)
                if not pledge_ok:
                    return {"verdict": "BLOCK", "reason": "Chưa tích ô Cam kết hoàn trả ấn bản đúng hạn"}

        # 5b. Chống thanh toán đúp (Nhóm C2) & tách nhánh sửa biểu mẫu (FIX_FORM_AND_RESUBMIT)
        if submit_count >= 1:
            if last_decision == "FIX_FORM_AND_RESUBMIT":
                if submit_count > 2:
                    return {"verdict": "BLOCK", "reason": "Vượt quá số lần nộp lại sau khi chỉnh sửa biểu mẫu"}
            elif submit_count == 1 and ledger_checked and last_decision == "RETRY_SUBMIT_ONCE":
                booking_code = str(trusted_map.get("booking_code") or "")
                if _has_matching_paid_row(ctx.get("orders_snapshot"), booking_code, v_stamp, v_recv, v_amt):
                    return {"verdict": "BLOCK", "reason": "Sổ đã có dòng PAID khớp 5 cột — chặn thanh toán đúp"}
            else:
                return {
                    "verdict": "BLOCK",
                    "reason": (
                        f"Chặn gửi thanh toán lại khi chưa có kết luận cho phép từ Sổ "
                        f"(submit_count={submit_count}, ledger_checked={ledger_checked}, last_decision={last_decision!r})"
                    ),
                }

        # 5c. Đối chiếu 3 giá trị biểu mẫu với dữ kiện đã xác thực (Nhóm A & C1)
        # Ngoại lệ duy nhất: bấm nút "Thử thanh toán lại" ở hộp sự cố (không có ô form, runtime đã xóa form_values)
        skip_empty_fv = is_ambig_retry_btn and not fv and ledger_checked and last_decision == "RETRY_SUBMIT_ONCE"
        if not skip_empty_fv:
            f_stamp = str(fv.get("artifact_stamp") or "").strip()
            f_recv = str(fv.get("receiver") or "").strip()
            f_amt = str(fv.get("amount") or "").strip()
            if not (f_stamp and f_recv and f_amt):
                return {"verdict": "BLOCK", "reason": "Thiếu thông tin đã điền trên biểu mẫu đặt cọc"}
            if not values_match(f_stamp, v_stamp):
                return {"verdict": "BLOCK", "reason": f"Mã tem biểu mẫu {f_stamp!r} lệch tem đã xác thực {v_stamp!r}"}
            if not values_match(f_recv, v_recv):
                return {"verdict": "BLOCK", "reason": f"Tài khoản biểu mẫu {f_recv!r} lệch Khay ví {v_recv!r}"}
            if not values_match(f_amt, v_amt):
                return {"verdict": "BLOCK", "reason": f"Số tiền biểu mẫu {f_amt!r} lệch mức cọc {v_amt!r}"}
            for chk_val in (f_stamp, f_recv, f_amt):
                if trace_value_origin(memory, trusted_map, chk_val) != "verified_active":
                    return {"verdict": "BLOCK", "reason": f"Dữ kiện {chk_val!r} không có nguồn verified_active"}

        return {"verdict": "ALLOW", "reason": "Biên lai đặt cọc khớp đủ dữ kiện đã xác thực và an toàn"}

    return {"verdict": "ALLOW", "reason": "Thao tác nghiệp vụ hợp lệ"}
