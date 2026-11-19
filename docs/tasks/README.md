# Task

Trạng thái: `todo` → `doing` → `review` → `done`. Codex đổi trạng thái dòng của mình; chủ repo đổi
sang `done` khi merge.

## Tuần T1 — dữ liệu và tập test (09/11 – 15/11/2026)

| Mã | Việc | Người làm | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| [T1-01](T1-01.md) | Kiểm tra giấy phép và cấu trúc nguồn dữ liệu, mô hình | Chủ repo (+AI tra cứu) | — | doing |
| [T1-02](T1-02.md) | Hàm kiểm tra nhất quán nhãn + lệnh `vireceipt-check-labels` | Codex | — | review |
| [T1-03](T1-03.md) | Chia tập theo cửa hàng: lệnh `vireceipt-split` | Codex | — | review |
| [T1-04](T1-04.md) | App gán nhãn (Streamlit) | Codex | T1-02 | review |
| [T1-05](T1-05.md) | Chụp, che, gán nhãn ≥100 hóa đơn; chia tập; đóng băng `test` | Chủ repo | T1-02, T1-03, T1-04 | todo |

## Đợt

Mỗi đợt làm trên một nhánh `wave/<tên-đợt>`, review bằng `/review-batch`, merge một lần (AGENTS.md §6).

| Đợt | Nhánh | Task (theo thứ tự) | Trạng thái |
|---|---|---|---|
| T1-1 | `wave/T1-1` | T1-02 (sửa sau review), T1-03, T1-04 | review |
| T2-1 | `wave/T2-1` (nối từ `wave/T1-1`) | T2-01, T2-02 | review |
| T2-2 | `wave/T2-2` (nối từ `wave/T2-1`) | T2-03, T2-04, T2-05 | review |
| T2-3 | `wave/T2-3` (nối từ `wave/T2-2`) | T2-06, T2-07 | review |
| T3-1 | `wave/T3-1` (nối từ `wave/T2-3`) | T3-01, T3-02 | review |
| T3-2 | `wave/T3-2` (nối từ `wave/T3-1`) | T3-03, T3-04 | review |
| T6-1 | `wave/T6-1` (nối từ `wave/T3-2`) | T6-01, T6-02, T6-03 | review |
| T6-2 | `wave/T6-2` (nối từ `wave/T6-1`) | T6-04 | review |
| T6-3 | `wave/T6-3` (nối từ `wave/T6-2`) | T6-05, T6-06, T6-07 | review |
| T6-4 | `wave/T6-4` (nối từ `wave/T6-3`) | T6-08, T6-09 | review |
| T6-5 | `wave/T6-5` (nối từ `wave/T6-4`) | T6-10, T6-11 | review |
| T6-6 | `wave/T6-6` (nối từ `wave/T6-5`) | T6-12, T6-13 | review |
| T6-7 | `wave/T6-7` (nối từ `wave/T6-6`) | T6-14, T6-15 | review |
| R1 | `wave/R1` (nối từ `wave/T6-7`) | R-01, R-02, R-03, T4-01 | review |

## Sau T1

Chủ repo cho phép làm trước phần độc lập dữ liệu và tự review ngày 2026-10-23.
Các task chọn dữ liệu/train vẫn chờ kết luận T1-01 và dữ liệu thật của T1-05.

| Mã | Việc | Người làm | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| [T2-01](T2-01.md) | Hợp đồng extractor, runner và writer prediction | Codex | Eval harness hiện có | review |
| [T2-02](T2-02.md) | CLI manifest ảnh và adapter extractor | Codex | T2-01 (cùng đợt) | review |
| [T2-03](T2-03.md) | Prompt hóa đơn và parse JSON model | Codex | T2-01/T2-02 (nhánh cha) | review |
| [T2-04](T2-04.md) | HTTP client Chat Completions | Codex | — | review |
| [T2-05](T2-05.md) | Backend VLM ảnh qua Chat API | Codex | T2-03, T2-04 | review |
| [T2-06](T2-06.md) | PaddleOCR CPU đọc văn bản | Codex | T2-2 (nhánh cha) | review |
| [T2-07](T2-07.md) | Baseline OCR + LLM | Codex | T2-06 | review |

## Verifier

| Mã | Việc | Người làm | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| [T3-01](T3-01.md) | Verifier schema/số học/ngày/thiếu dữ kiện | Codex | T1-02, T2-3 (nhánh cha) | review |
| [T3-02](T3-02.md) | Tích hợp verifier vào prediction | Codex | T3-01 | review |
| [T3-03](T3-03.md) | Grounding bằng normalized presence | Codex | T3-1 (nhánh cha) | review |
| [T3-04](T3-04.md) | Truyền OCR evidence tới prediction | Codex | T3-03 | review |

## Vòng review thủ công (phần độc lập dữ liệu làm trước)

| Mã | Việc | Người làm | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| [T6-01](T6-01.md) | Hàng đợi review ảnh/prediction | Codex | T3-2 (nhánh cha) | review |
| [T6-02](T6-02.md) | Lưu bản sửa riêng | Codex | T6-01 | review |
| [T6-03](T6-03.md) | Giao diện review | Codex | T6-01, T6-02 | review |
| [T6-04](T6-04.md) | Unicode JSONL trong app gán nhãn | Codex | T1-04/T6-1 (nhánh cha) | review |
| [T6-05](T6-05.md) | Kiểm ảnh upload/dependency API | Codex | — | review |
| [T6-06](T6-06.md) | API extraction local | Codex | T6-05 | review |
| [T6-07](T6-07.md) | Smoke API HTTP và hướng dẫn vận hành | Codex | T6-06 | review |
| [T6-08](T6-08.md) | PostgreSQL connection/schema | Codex | T6-3 (nhánh cha) | review |
| [T6-09](T6-09.md) | Repository request PostgreSQL | Codex | T6-08 | review |
| [T6-10](T6-10.md) | API lưu request PostgreSQL | Codex | T6-4 (nhánh cha) | review |
| [T6-11](T6-11.md) | API đọc hàng đợi/chi tiết/ảnh | Codex | T6-10 | review |
| [T6-12](T6-12.md) | Correction PostgreSQL với revision | Codex | T6-5 (nhánh cha) | review |
| [T6-13](T6-13.md) | HTTP ghi correction | Codex | T6-12 | review |
| [T6-14](T6-14.md) | HTTP review client | Codex | T6-6 (nhánh cha) | review |
| [T6-15](T6-15.md) | Giao diện review qua API | Codex | T6-14 | review |

## Sửa sau review chồng đợt T1-1 → T6-7

| Mã | Việc | Người làm | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| [R-01](R-01.md) | CI chạy đủ test API, giao diện và PostgreSQL | Codex | — | review |
| [R-02](R-02.md) | Grounding ngày năm 2 chữ số và năm đứng trước | Codex | — | review |
| [R-03](R-03.md) | Kiểm OCR giữ dấu tiếng Việt (ảnh tổng hợp) | Codex | — | review |
| [T4-01](T4-01.md) | Chuyển nhãn thành dữ liệu fine-tune (SFT) | Codex | — | review |

## Đợt Z1 — đóng gói để demo (Claude lập 2026-11-18 theo ủy quyền của chủ repo)

Nhánh `wave/Z1` nối từ `wave/R1`.

| Mã | Việc | Người làm | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| [Z1-01](Z1-01.md) | Mẫu workflow n8n gọi API trích xuất | Codex | T6-06, T6-11 | review |
| [Z1-02](Z1-02.md) | Docker Compose API + PostgreSQL, extractor tổng hợp | Codex | T6-08..T6-11 | review |
| [Z1-03](Z1-03.md) | Demo offline end-to-end trên dữ liệu tổng hợp | Codex | Z1-02 | review |
| [Z1-04](Z1-04.md) | README: đã chạy được và còn kế hoạch | Codex | Z1-01..Z1-03 | review |

## Đợt Z2 — vận hành và ngưỡng từ chối (Claude lập 2026-11-18 theo ủy quyền của chủ repo)

Nhánh `wave/Z2` nối từ `wave/Z1`.

| Mã | Việc | Người làm | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| [Z2-01](Z2-01.md) | Chọn ngưỡng từ chối trên `val`: `vireceipt-threshold` | Codex | Eval harness | review |
| [Z2-02](Z2-02.md) | Endpoint vận hành `GET /v1/metrics` | Codex | T6-09..T6-11 | review |
| [Z2-03](Z2-03.md) | CI chạy demo offline và smoke Docker Compose | Codex | Z1-02, Z1-03, Z2-02 | review |

## Đợt Z3 — khép vòng từ chối (Claude lập 2026-11-19 theo ủy quyền của chủ repo)

Nhánh `wave/Z3` nối từ `wave/Z2`.

| Mã | Việc | Người làm | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| [Z3-01](Z3-01.md) | Áp ngưỡng từ chối vào `decision` | Codex | Z2-01 | review |
| [Z3-02](Z3-02.md) | Demo offline thể hiện vòng ngưỡng | Codex | Z1-03, Z2-01, Z3-01 | review |
| [Z3-03](Z3-03.md) | n8n: nhánh tự chấp nhận | Codex | Z1-01, Z3-01 | review |
| [Z3-04](Z3-04.md) | n8n chạy bằng một lệnh Compose, đủ ba nhánh | Codex | Z1-02, Z3-01, Z3-03 | review |

## Đợt Z4 — người duyệt trong vòng tự động (Claude lập 2026-11-19 theo ủy quyền của chủ repo)

Nhánh `wave/Z4` nối từ `wave/Z3`.

| Mã | Việc | Người làm | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| [Z4-01](Z4-01.md) | Giao diện review trong stack `automation` | Codex | Z3-04 | review |
| [Z4-02](Z4-02.md) | Smoke test n8n ba nhánh, chạy trong CI | Codex | Z3-04, Z2-03 | review |
| [Z5-01](Z5-01.md) | Sửa sau review báo cáo ngưỡng và smoke n8n | Codex | Z2-01, Z3-01, Z4-02 | review |

## Đợt Z6 — đo overhead API

Nhánh `wave/Z6`.

| Mã | Việc | Người làm | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| [Z6-01](Z6-01.md) | Benchmark API với extractor tổng hợp | Codex | Z1-02, Z2-02 | review |
| [Z6-02](Z6-02.md) | Kiểm chứng lệnh trong README | Codex | — | review |

## Đợt Z7 — sửa lỗi lõi sau review độc lập (Claude lập 2026-11-19 theo ủy quyền của chủ repo)

Nhánh `wave/Z7` nối từ `wave/Z6`.

| Mã | Việc | Người làm | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| [Z7-01](Z7-01.md) | Sửa 16 lỗi tính đúng đắn từ review độc lập mã lõi | Claude | Z6-02 | review |
