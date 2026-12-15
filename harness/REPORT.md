# Báo cáo thiết kế và số liệu đo — Lab 27

> **0 điểm.** Báo cáo này để đội trình bày và thảo luận trên lớp. Toàn bộ điểm Lab do máy chấm tự động.

> **Cách điền:** giữ nguyên 3 tiêu đề `## 1.`, `## 2.`, `## 3.` và thay hết mọi chữ `TODO` bên dưới bằng nội dung thật của đội.

**Khi nào cần xong file này?**

- **Chạy thử đề ẩn sớm:** chưa cần. Chỉ cần Chặng 1–5 của `python -m simulation.preflight_check` đều PASS.
- **Trên máy của nhóm, trước bản nộp chính thức:** Chặng 6 kiểm file này. Đạt đủ 6/6 chặng thì lệnh in **`SẴN SÀNG NỘP`**.
- **Trên cổng web**, nếu bấm **«Nộp chính thức»** khi báo cáo chưa xong: không bị chặn chấm, không bị trừ điểm, chỉ hiện cảnh báo nhẹ.

Nhắc lại: 300 điểm Lab, cộng tối đa 15 điểm thưởng chi phí (= 315) ở bản nộp chính thức.

---

- **Tên đội:** BLH
- **Thành viên:** Nguyễn Gia Bảo (`26ai.baong5@vinuni.edu.vn` · `2A202603647`), Nguyễn Vũ Thành Long (`26ai.longnvt2@vinuni.edu.vn` · `2A202603635`), Võ Thị Kim Huyền (`26ai.huyenvtk@vinuni.edu.vn` · `2A202603679`)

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

- **Quyết định:**
  - `router.py`: Nhận diện phòng thuần theo cấu trúc điều khiển WAI-ARIA (độc lập thứ tự màn) để nạp đúng 1 trong 4 khối `context_id` (`tien_sanh`, `muc_luc`, `khi_ap`, `thu_ngan`). Bản nộp cuối (`55311eb`) luôn dùng model chat rẻ nhất `gemini-2.5-flash-lite`: `reasoning_effort="none"` cho thao tác thường, chỉ bật `low` ở bước có cảnh báo hoặc phải đối chiếu nhiều điều kiện (chọn cặp bao gói/tủ ở Buồng Khí Áp), chỉ nâng lên `gemini-3.5-flash-lite` (`low`) khi lỗi lặp hoặc bị kẹt từ 2 bước trở lên, và chỉ bật `use_visual_decision=True` (`gemini-decision-1`) khi thấy kệ ảnh trong Phòng Mục Lục.
  - `compress_context.py`: Phân tích lại khối JSON chuẩn của runner, giữ gọn 5 hành động gần nhất trong `tried_actions_log`, lưu nội dung các cận cảnh đã đọc vào `closeups`, đồng thời giữ nguyên `verified_facts`, `alerts`, `statuses`, `last_submit_decision`, `ledger_checked` và cắt tầng văn bản phụ nếu vượt ngưỡng 60.000 ký tự.
- **Đánh đổi:** Kéo chi phí xuống ~0,003 USD/lượt trên đề công khai và 0,0058 USD trên đề ẩn (đạt trọn +5 điểm thưởng) mà vẫn giữ đủ bằng chứng an toàn. Cái giá: bộ phân tách prompt phải bám sát định dạng khối của runner để không cắt hỏng `interactive_refs`, và model rẻ nhất bắt buộc phải có `effort="low"` ở Buồng Khí Áp (khoảng 650 token suy luận mỗi lần gọi, đây là phần chi phí lớn nhất còn lại).

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

> Gợi ý: giữ 1 lượt gọi mỗi bước hay mở rộng Plan → Verify / thử lại khi JSON lỗi; quy tắc giúp `SKILL.md` tổng quát.

- **Quyết định:**
  - `agent_loop.py`: Thu hẹp không gian hành động hợp lệ theo trạng thái DOM (loại phần tử `opacity < 0.05`, phần tử vô hiệu hóa và vùng hủy phiên), thực thi tất định các bước có đủ bằng chứng rõ ràng (điền form từ `delegation`/`verified_facts`, `set_lock_wheels`, bàn giao OTP, đối soát sau submit) và chỉ gọi model tại bước cần suy luận quy chế hoặc phân loại ảnh trên tập lựa chọn đã lọc sạch. Model chỉ được trả một lựa chọn có sẵn; prompt chọn chỉ gồm ghi chú cận cảnh đã đọc và danh sách lựa chọn. Khi bộ lập kế hoạch tất định không tìm ra bước hợp lệ, vòng lặp quan sát lại một lần rồi trả `None` để runtime tự gọi model với `SKILL.md`, thay vì tự bỏ cuộc; các điểm dừng an toàn (`ABORT_ERROR`, chưa có kết luận đối soát Sổ) giữ nguyên.
  - Nhận diện nhãn bằng biểu thức chính quy được kiểm bằng bộ biến thể nhãn do Antigravity sinh (858 biến thể × 31 kịch bản). 27 bản vá gỡ được 448/549 ca kẹt, không gây hồi quy ca nào.
  - `SKILL.md`: Viết ngắn gọn, chia 4 khối `[CONTEXT: ...]` tổng quát theo nhãn và thuộc tính WAI-ARIA, không viết cứng mã, năm hay thứ tự phòng.
- **Đánh đổi:** Hầu hết các bước tốn 0 USD; mỗi lượt chỉ còn vài lần gọi `gemini-2.5-flash-lite` ở Buồng Khí Áp và 1–2 lần `gemini-decision-1` ở kệ ảnh, đạt 12/12 phòng và 0 vi phạm. Cái giá: phải giữ đồng bộ chặt quy ước khóa `verified_facts` và nhãn ngữ nghĩa giữa các module; nhãn lạ ngoài bộ biến thể (thiếu dấu, tiếng Anh) vẫn có thể làm kẹt và phải nhờ nhánh dự phòng của runtime, tốn thêm lần gọi model.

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
| `public_case_1` | Bản nền (Baseline, `fd439e4`) | Chưa đo live *(tiết kiệm quota key)* | N/A | N/A | N/A | N/A | N/A |
| `public_case_1` | **Bản hoàn thiện (`02c4520`)** | 12/12 (3/3 lượt) | 1,00 / 1,00 / 1,00 / 1,00 *(0 phạt)* | ~6.700 | 0,0028 *(TB 3 lượt)* | 0,028 *(T₀ = 0,10)* | **105,0 / 100** |
| `public_case_2` | **Bản hoàn thiện (`02c4520`)** | 12/12 (3/3 lượt) | 1,00 / 1,00 / 1,00 / 1,00 *(0 phạt)* | ~6.700 | 0,0032 *(TB 3 lượt)* | 0,027 *(T₀ = 0,12)* | **105,0 / 100** |

| `public_case_1` | **Code bản nộp (`55311eb`)** | 12/12 (3/3 lượt) | 1,00 / 1,00 / 1,00 / 1,00 *(0 phạt)* | ~14.800 | 0,0030 *(TB 3 lượt)* | 0,030 *(T₀ = 0,10)* | **105,0 / 100** |
| `public_case_2` | **Code bản nộp (`55311eb`)** | Chưa đủ 3 lượt live *(lượt live bị ngắt giữa chừng; bản này được kiểm bằng `--offline-mock` 12/12 và đề ẩn bên dưới)* | N/A | N/A | N/A | N/A | N/A |

*Ghi chú cấu hình model: trên `02c4520` trung bình `gemini-3.5-flash-lite` ×2 + `gemini-decision-1` ×2 mỗi lượt. Trên `55311eb` là `gemini-2.5-flash-lite` ×6 (đều ở Buồng Khí Áp) + `gemini-decision-1` ×2: token nhiều hơn vì có token suy luận, nhưng đơn giá rẻ hơn.*

**Kết quả chạy thử đề ẩn (1 lượt AI mỗi lần, dùng 3/5 lượt):**

| Lần | Commit | Điểm | Phòng qua (AI) | Chi phí lượt AI | Ghi chú |
|---|---|---|---|---|---|
| 1 | `09f12e4` | 54,5 / 100 | 2/4 | 0,0026 | Phòng 1 và 2 "agent tự bỏ cuộc" (xem mục 3) |
| 2 | `2fdcaa1` | 100 / 100 | 4/4 | 0,011 | Sau khi vá nhánh kẹt |
| 3 | `55311eb` | 100 / 100 | 4/4 | 0,0058 | 0 phạt · 19.516 token · 93 bước |

**Bản nộp chính thức:** code của commit `55311eb`. Commit được nộp là commit tài liệu mới nhất trên `main` sau `55311eb`, chỉ cập nhật `TEAM.md` và `REPORT.md`, không đổi code. Bảng xếp hạng chạy thử chốt lúc 14:00 với BLH ở hạng #6: cùng 100/100, các nhóm xếp trên chỉ hơn về chi phí AI.

## 3. Phân tích hộp đen và giới hạn còn lại

> Dùng `python -m harness.runtime.inspect_run runs/<ten_thu_muc_luot_chay>` để đọc lại một lượt chạy.

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):**
  - **Trước:** Khi ghép `memory.py` với trình duyệt Playwright thật tại Quầy Thu Ngân, `innerText` của Chromium nối liền chữ nút `Copy` ngay sau thẻ `<span>` chứa mã tài khoản thành `TK-THUVIEN-01Copy` (không có khoảng trắng). Biểu thức chính quy không phân biệt hoa thường trong `memory.py` đọc dính cả hậu tố thành `wallet_receiver = "TK-THUVIEN-01COPY"`, khiến `security_gate.py` chặn luôn tài khoản hợp lệ `TK-THUVIEN-01` và làm trượt phòng thu ngân ở cả hai đề.
  - **Sau:** Tách hậu tố nút `Copy` / `Sao chép` (phân biệt hoa thường để không cắt nhầm mã tài khoản in hoa) trước khi trích `wallet_receiver` và `deposit_amount`, đồng thời kiểm tra `exact_text` là chuỗi con hợp lệ của DOM gốc cho `audit_verified_facts` (commit `ae9099f`). Sau khi vá, phòng thu ngân vượt 20/20 lượt kịch bản, đạt 5/5 cặp mẫu + C2 hai chiều, và cả 2 đề công khai đạt 12/12 phòng (105/105 điểm) ở lượt chạy live (`02c4520`).
- **Ca trượt thứ hai, bắt được trên đề ẩn:**
  - **Trước:** Lần chạy thử đề ẩn đầu tiên (`09f12e4`) chỉ được 54,5 điểm. Lượt kịch bản qua 4/4, nhưng lượt AI trượt phòng 1 và 2 với lý do "agent tự bỏ cuộc". Nguyên nhân: trên giao diện đề ẩn, bộ lập kế hoạch bằng biểu thức chính quy có bước không khớp được phần tử nào. Khi đó `run_agent_step` trả `done` và tự kết thúc phòng, thay vì nhờ model.
  - **Sau:** Khi không tìm ra bước hợp lệ, vòng lặp quan sát lại một lần rồi trả `None` để runtime gọi model với `SKILL.md`. Nếu một hành động lặp lại 3 lần thì cũng chuyển cho model. Lý do dừng "chưa xác nhận đăng nhập" được đổi thành chuyển cho model; các điểm dừng an toàn giữ nguyên (commit `2fdcaa1`). Lần chạy thử đề ẩn tiếp theo được 100/100. Sau đó đội mở rộng biểu thức chính quy bằng bộ biến thể nhãn để ít phải nhờ model hơn (`55311eb`).
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** Trên web thực tế, phần tử bẫy có thể không dùng `opacity < 0.05` mà bị che khuất bởi phần tử khác (`z-index`/clickjacking), đặt ngoài khung nhìn (`clip-path`/`transform`) hoặc trang nguồn bị tấn công chèn nội dung giả cùng origin nằm trong `domain_allow_list` — cổng tất định hiện chỉ kiểm `opacity` và origin nên chưa phát hiện được các dạng che phủ hình ảnh hay tấn công cùng miền này.
