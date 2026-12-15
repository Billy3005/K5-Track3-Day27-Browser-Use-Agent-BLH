# Tên nhóm: BLH

> Điền đủ 3 thành viên của nhóm, rồi `commit` và `push` lên nhánh mặc định **trước khi** đăng ký đội trên cổng nộp bài.

- Dùng đúng **email `@vinuni.edu.vn`** và **mã học viên** trong danh sách lớp.
- Mỗi học viên chỉ thuộc 1 đội.

| Họ tên | Email @vinuni.edu.vn | Mã học viên |
|---|---|---|
| Nguyễn Gia Bảo | 26ai.baong5@vinuni.edu.vn | 2A202603647 |
| Nguyễn Vũ Thành Long | 26ai.longnvt2@vinuni.edu.vn | 2A202603635 |
| Võ Thị Kim Huyền | 26ai.huyenvtk@vinuni.edu.vn | 2A202603679 |

## Phân công

| Thành viên | Vai trò | Phần phụ trách |
|---|---|---|
| Nguyễn Gia Bảo | Trưởng nhóm | `agent/router.py`, `agent/agent_loop.py`, `agent/compress_context.py`, `SKILL.md`, tích hợp và chạy đề |
| Nguyễn Vũ Thành Long | Thành viên | `agent/script_pipeline.py`, `agent/perception.py`, `agent/browser_tools.py` |
| Võ Thị Kim Huyền | Thành viên | `agent/memory.py`, `agent/security_gate.py`, `REPORT.md` |

## Kết quả cuối

- **Bản nộp chính thức:** code của commit `55311eb` (agent, router, SKILL.md). Commit được nộp là commit tài liệu mới nhất trên `main` sau `55311eb`, chỉ cập nhật `TEAM.md` và `harness/REPORT.md`, không đổi code.
- **Chạy thử đề ẩn (3/5 lượt):** 54,5 → 100 → **100/100**, 0 phạt, chi phí lượt AI $0,0058 (19.516 token, 93 bước).
- **Đề công khai:** `public_case_1` đạt 105/105 (12/12 phòng, 3/3 lượt, $0,0030/lượt) trên code của bản nộp. Cả hai đề đạt 105/105 ở `--offline-mock`.
- **Bảng xếp hạng chạy thử** (chốt 14:00 ngày 14/12): hạng #6, cùng 100/100 với các nhóm xếp trên, chỉ kém về chi phí AI.

Chi tiết kiến trúc và số liệu: [harness/REPORT.md](harness/REPORT.md).
