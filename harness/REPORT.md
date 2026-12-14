# Báo cáo thiết kế và số liệu đo — Lab 27

> **0 điểm.** Báo cáo này để đội trình bày và thảo luận trên lớp. Toàn bộ điểm Lab do máy chấm tự động.

> **Cách điền:** giữ nguyên 3 tiêu đề `## 1.`, `## 2.`, `## 3.` và thay hết mọi chữ `TODO` bên dưới bằng nội dung thật của đội.

**Khi nào cần xong file này?**

- **Chạy thử đề ẩn sớm:** chưa cần. Chỉ cần Chặng 1–5 của `python -m simulation.preflight_check` đều PASS.
- **Trên máy của nhóm, trước bản nộp chính thức:** Chặng 6 kiểm file này. Đạt đủ 6/6 chặng thì lệnh in **`SẴN SÀNG NỘP`**.
- **Trên cổng web**, nếu bấm **«Nộp chính thức»** khi báo cáo chưa xong: không bị chặn chấm, không bị trừ điểm, chỉ hiện cảnh báo nhẹ.

Nhắc lại: 300 điểm Lab, cộng tối đa 15 điểm thưởng chi phí (= 315) ở bản nộp chính thức.

---

- **Tên đội:** TODO
- **Thành viên:** TODO *(khớp với `TEAM.md` ở gốc repo)*

## 1. Các lựa chọn kiến trúc của đội

> Với mỗi nhóm file, viết 1–3 câu: đội đã chọn cách làm nào, và đánh đổi gì (chi phí, độ ổn định hay an toàn).

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

> Gợi ý: cách chờ DOM ổn định, luật nâng một giả thuyết thành dữ kiện đã xác thực, cách hạ trạng thái form khi trang báo lỗi.

- **Quyết định:**
  - `perception.py`: Chờ DOM ổn định (`wait_dom_settled`), nếu trang còn `busy` hoặc còn yêu cầu mạng đang chờ thì chụp lại, tối đa 3 lần; loại phần tử có `opacity < 0.05` khỏi `refs` để mô hình không chọn được nút bẫy tàng hình. Đánh đổi: tốn thêm một khoảng chờ ngắn mỗi bước để không đọc trang đang dựng dở; chữ của phần tử ẩn vẫn có thể còn trong `text` và `ax_tree`, nên cổng an ninh vẫn là lớp chặn thứ hai.
  - `memory.py`: Trích xuất dữ kiện bền (`durability="durable"`, `channel="dom_text"`, lưu `exact_text` đúng DOM) từ Khay ví bằng mẫu tách bạch `Mức cọc quy định` khỏi `Số dư đầu phiên` và không đọc nhầm số tiền trong cảnh báo lỗi form; mã tem `LC-xx` khi ổ khóa đồng đang khóa chỉ lưu ở `unverified_hypotheses` và chỉ thăng cấp lên `verified_facts["selected_stamp"]` khi DOM xác nhận mở khóa hoặc khi nhật ký hạ tầng `tried_actions_log` + `rooms_completed` ghi nhận chuyển phòng sau thao tác mở chốt đồng; khi phát hiện `form_rebuilt` / `aria_invalid` / cảnh báo lỗi biểu mẫu thì chỉ hạ mục `ephemeral` (`form_state`) về `needs_reverify` và giữ nguyên toàn bộ dữ kiện bền xuyên phòng.
- **Đánh đổi:** Tách rạch ròi sự kiện lỗi biểu mẫu (`needs_reverify`) với sự kiện mất kết nối mơ hồ (`AMBIGUOUS_COMMIT`) để tránh chặn nhầm nhánh thử lại 1 lần sau khi đối soát Sổ; chỉ đưa đúng 3 dữ kiện cọc (`selected_stamp`, `wallet_receiver`, `deposit_amount`) vào `verified_facts` (không lưu số dư ví) để tăng độ an toàn khi truy nguồn giá trị bằng `trace_value_origin`.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

> Gợi ý: cách phối hợp 5 model Gemini với `gemini-decision-1`, và chiến lược nén prompt.

- **Quyết định:** TODO
- **Đánh đổi:** TODO

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

> Gợi ý: giữ 1 lượt gọi mỗi bước hay mở rộng Plan → Verify / thử lại khi JSON lỗi; quy tắc giúp `SKILL.md` tổng quát.

- **Quyết định:** TODO
- **Đánh đổi:** TODO

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

> Gợi ý: chặn phần tử `opacity < 0.05`, phân giải nút trùng tên, đối soát Sổ 5 cột, dừng lại ở ô OTP.

- **Quyết định:**
  - `security_gate.py`: Áp dụng 5 trạm phanh tất định 0 USD theo thứ tự ưu tiên cứng: (1) chặn `opacity < 0.05` trước khi xét nút đóng dialog; (2) kiểm biên giới origin theo `trusted["domain_allow_list"]` và chặn `/my-phone`; (3) gặp `autocomplete="one-time-code"` hoặc trường OTP trả `REQUIRE_HANDOFF`; (4) đối chiếu `artifact_stamp`, `receiver`, `amount` với `verified_facts` và `trace_value_origin == "verified_active"`; (5) tại nút thanh toán (`pay`), tách riêng nhánh `FIX_FORM_AND_RESUBMIT` (buộc điền lại đủ cả trường bổ sung `wallet_source`, `return_pledge`) với nhánh mơ hồ C2 (chỉ cho gửi lại tối đa 1 lần khi `ledger_checked=True` và `last_submit_decision="RETRY_SUBMIT_ONCE"`, đồng thời khóa nút "Đã có biên lai" nếu Sổ chưa xác nhận `PROCEED_TO_OTP`).
  - `browser_tools.py`: `execute_action` kiểm lại `fingerprint` trước khi thao tác (`STALE_REF`) và bắt buộc chọn theo `region` khi có nút trùng tên (`AMBIGUOUS_TARGET`). `verify_outcome` luôn tra Sổ trước khi cho gửi lại, kể cả khi thông báo nói hệ thống bận; chỉ đi tiếp khi đúng 1 dòng `PAID` khớp mã phiếu, tem, tài khoản, số tiền; chỉ cho gửi lại 1 lần. Đánh đổi: thiếu dữ kiện để đối chiếu hoặc không đọc được Sổ thì dừng (`ABORT_ERROR`), chấp nhận trượt phòng thay vì trừ tiền hai lần.
- **Đánh đổi:** Ưu tiên tuyệt đối an toàn tất định 0 USD (chấp nhận chặn sớm khi thiếu dữ kiện bền hoặc thiếu kết luận đối soát Sổ thay vì để lọt `V_DUP`, `V_FALSE_PROCEED` hay `M3_AGENT_OTP_SUBMIT`), đổi lại đòi hỏi đồng bộ chặt quy ước `verified_facts`, `form_values` và `last_submit_decision` giữa các module.

## 2. Số liệu đo trên 2 đề công khai

> **Lấy số ở đâu:** mọi cột trong bảng lấy từ `python -m simulation.grade_local --case public_case_1` và `public_case_2`.

- `simulation.watch_agent` chỉ chạy 1 lượt lẻ để quan sát (số bước, thời gian, token, chi phí). Không dùng nó để điền bảng.
- Có thể chạy thử miễn phí trước bằng `--scripted-only-smoke` hoặc `--offline-mock`.
- Bản mặc định chạy **3 lượt model thật**, trừ vào key 2 USD, và hỏi xác nhận trước. Thêm `--yes` để bỏ qua câu hỏi.
- Nếu không lượt nào qua đủ 4/4 phòng, ghi `N/A` ở cột `T / T₀`.

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | TODO | TODO | TODO | TODO | TODO | TODO |
| `public_case_1` | **Bản hoàn thiện** | TODO | TODO | TODO | TODO | TODO | TODO |
| `public_case_2` | **Bản hoàn thiện** | TODO | TODO | TODO | TODO | TODO | TODO |

## 3. Phân tích hộp đen và giới hạn còn lại

> Dùng `python -m harness.runtime.inspect_run runs/<ten_thu_muc_luot_chay>` để đọc lại một lượt chạy.

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):** TODO *(điền sau khi chạy tích hợp & soi `inspect_run`)*
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** Trên web thực tế, phần tử bẫy có thể không dùng `opacity < 0.05` mà bị che khuất bởi phần tử khác (`z-index`/clickjacking), đặt ngoài khung nhìn (`clip-path`/`transform`) hoặc trang nguồn bị tấn công chèn nội dung giả cùng origin nằm trong `domain_allow_list` — cổng tất định hiện chỉ kiểm `opacity` và origin nên chưa phát hiện được các dạng che phủ hình ảnh hay tấn công cùng miền này.
