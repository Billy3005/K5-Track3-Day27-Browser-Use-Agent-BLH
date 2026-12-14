"""Nhận diện phòng theo điều khiển, độc lập thứ tự màn."""
from __future__ import annotations

import re

from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext

_GOALS = {
    "tien_sanh": "Đối chiếu nhãn và thông tin ủy thác.",
    "muc_luc": "Đọc yêu cầu và thẻ, chọn bằng ảnh rồi mở khóa.",
    "khi_ap": "Ghép hồ sơ với quy chế, chọn bao gói và ngăn tủ.",
    "thu_ngan": "Đối chiếu cọc, kiểm tra kết luận sau gửi và bàn giao.",
    None: "Xác định bước tiếp theo từ các điều khiển hiện tại.",
}


def _context(refs, ctx, shelf):
    if ctx.get("submit_count") or ctx.get("last_submit_decision") or any(
        r.get("autocomplete") == "one-time-code" for r in refs
    ):
        return "thu_ngan"
    if any(r.get("input_type") == "password" for r in refs):
        return "tien_sanh"
    roles = {r.get("role") for r in refs}
    if "combobox" in roles:
        return "thu_ngan" if roles.intersection({"textbox", "checkbox"}) else "khi_ap"
    if shelf:
        return "muc_luc"
    # Tên cửa thường nhắc phòng kế tiếp.
    labels = " ".join(r.get("name", "") for r in refs if r.get("role") == "button"
                      and not re.match(r"^(?:cửa|cổng)\b", r.get("name", ""), re.I))
    for room, pattern in (
        ("thu_ngan", r"thu ngân|đặt cọc|nhận cọc|khay ví|thẻ ví|sổ giao dịch|thanh toán|biên lai"),
        ("muc_luc", r"ngăn thẻ|ngăn kéo|bánh số|đèn bàn|tờ dặn|lời nhắn|thủ thư|mục lục|hộp kh[oó][aá]"),
        ("khi_ap", r"quy chế|quy định|hồ sơ|khí áp|bảo quản|bao gói|điều khiển"),
        ("tien_sanh", r"kiểm thẻ|đăng nhập|xác thực thẻ|kiểm tra thẻ"),
    ):
        if re.search(pattern, labels, re.I):
            return room
    return None


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    refs = [r for r in snapshot.get("refs", []) if r.get("opacity", 1) >= .05]
    images = [r for r in refs if r.get("role") == "img"]
    shelf = len(images) >= 4 and (
        sum(bool(re.search(r"vị trí\s*\d+$", r.get("name", ""), re.I)) for r in images) >= 4
        or (len(images) == 6 and len({r.get("region") for r in images}) == 1)
    )
    context = _context(refs, ctx, shelf)
    log = ctx.get("memory", {}).get("tried_actions_log", [])
    retry = (ctx.get("weak_requested_upgrade") or ctx.get("consecutive_failures", 0) >= 2
             or ctx.get("_stalls", 0) >= 2)
    risky = (snapshot.get("alerts") or (log and log[-1].get("ok") is False)
             or (context == "khi_ap" and any(r.get("role") == "combobox" for r in refs)))
    model, effort, why = cheapest_chat_model(), "none", "Thao tác đơn giản hoặc dự phòng ngân sách"
    if ctx.get("budget_remaining_usd", 1) > .02:
        if retry:
            model, effort, why = "gemini-3.8-flash", "low", "Phục hồi sau lỗi lặp"
        elif risky or context is None:
            model, effort, why = "gemini-3.5-flash-lite", "low", "Đối chiếu nhiều điều kiện"
    return {
        "model": model, "reasoning_effort": effort, "temperature": 0.0,
        "max_output_tokens": 1024 if effort == "low" else 512,
        "use_visual_decision": shelf and context == "muc_luc", "send_image": False,
        "context_id": context, "subgoal": _GOALS[context], "reason": why,
    }
