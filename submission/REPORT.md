# Báo cáo công bố orders

Trả lời năm câu R7 bằng kết quả của chính lần chạy đã nộp. Mỗi câu 3–6 câu văn, toàn báo cáo tối đa 2 trang. Nêu số đo hoặc ID, đường dẫn và cơ chế tạo kết quả.

Giữ các tiêu đề và viết câu trả lời ngay dưới dòng nguồn số liệu.

## R1 · Chất lượng và đối soát

Nguồn số liệu: `results/quality.json` (khóa `integration`), `results/integration.json`, `results/gate.json` (`hold.order_diffs`).

Trên dữ liệu tích hợp, Q01 (accuracy) có 32/4054 đơn vị lỗi và Q02 (consistency) có 8/2000, cả hai áp dụng HOLD. Q03 (completeness) lỗi 9/4252 và Q04 (validity) lỗi 27/4252, cả hai áp dụng QUARANTINE. Q05 (uniqueness) lỗi 162/4090 và Q06 (timeliness) có 60 đơn vị trễ nhưng vẫn PASS ở ngưỡng 95%. Hai rule dùng WARN thay cho HOLD là Q05 và Q06; nếu đổi sang HOLD thì các bản trùng sẽ bị giữ lại, còn để WARN thì vẫn công bố nhưng có cảnh báo. Gold so theo nhóm vì so theo nhóm mới cho ra giá trị thực: nhóm NORTH ngày 2026-12-03 có silver 2 dòng/460.000 VND nhưng candidate 3 dòng/700.000 VND, số dòng và giá trị đều khác nhau, trong đó O-1042 lệch từ 240.000 lên 480.000 VND, nên cổng trả HOLD với reason `GROUP_MISMATCH` và con trỏ vẫn ở `gold-prev`.

## R2 · Nguồn đối chứng

Nguồn số liệu: `results/quarantine.jsonl` (dòng `rule_id` = `Q01`), `data/integration/order_events.jsonl` (đọc dòng theo `raw_ref`), `data/integration/payments_ledger.csv`.

Đơn O-00141 (`ingest_id` `orders:0:816`, `raw_ref` `order_events.jsonl#L817`) có `amount_vnd` 261500, trong khi sổ cái `payments_ledger.csv` ghi 261000 cho `source_seq` 2, nên Q01 bắt với code `ACCURACY_MISMATCH`. Q04 cho qua vì 261500 là số nguyên, không âm và `status` hợp lệ, tức vẫn nằm trong ngưỡng cho phép. Vì vậy validity chưa đủ để bảo đảm accuracy: hợp lệ chỉ là thuộc ngưỡng cho phép, còn đúng thì cần so với một chuẩn bên ngoài. Trong bài chuẩn đó là sổ cái thanh toán; hệ thật cần nguồn đối chứng do bên khác ghi lại, như sao kê ngân hàng hoặc cổng thanh toán.

## R3 · Hợp đồng và RACI

Nguồn số liệu: `results/ci/results.xml`, `results/ci/summary.json`, `contracts/ownership.yaml`.

Ba kết quả trong JUnit: `minor_rename` bị BLOCK với reason `BREAKING_REQUIRES_MAJOR` vì đổi tên `status` thành `order_status` là thay đổi phá vỡ nhưng chỉ tăng minor; `major_unapproved` bị BLOCK với `MISSING_CONSUMER_APPROVAL` vì đã tăng major nhưng thiếu duyệt của consumer; `major_approved` PASS với `MIGRATION_VERIFIED` vì đủ duyệt và migration khớp fixture. Khi đổi `status` sang `order_status`, đề xuất nâng version từ 1.4.0 lên 2.0.0, giữ song song hai cột 30 ngày, và người duyệt là consumer `orders_agent`. Dòng RACI từ `contracts/ownership.yaml`: `orders_owner` = A (duy nhất), `orders_steward` và `platform_custodian` = R, `privacy_officer` và ba consumer (`revenue_dashboard`, `cancel_training_set`, `orders_agent`) = C.

## R4 · Lineage và độ phủ

Nguồn số liệu: `results/lineage/deck/events.jsonl`, `results/lineage/deck/impact.json`, `results/lineage/full/impact.json`.

Run ID thật của `normalize_orders` là `7924f02e-8cad-5692-bb04-7b3993fccb16`, và đường tới `serving.orders_agent/order_status` đi `source.orders/status` → `bronze.order_events/after.status` → `silver.orders/status` → `serving.orders_agent/order_status`. Ở bản `deck`, coverage chỉ 2/3, nên từ nguồn các đích chỉ là `POSSIBLE_IMPACT`, trong khi tính từ bronze thì `silver.orders/status` và `serving.orders_agent/order_status` là `CONFIRMED_IMPACT`. Vì chưa đủ sự kiện nên chưa thể kết luận chắc về view `serving.orders_agent`; cần thêm sự kiện để confirm impact, và ở bản `full` coverage 3/3 thì mọi đích đều là `CONFIRMED_IMPACT`.

## R5 · Quyền đọc và lưu giữ

Nguồn số liệu: `results/audit.jsonl`, `results/access.json`, `results/pii.json` (`errors`), `docs/LEGAL_NOTES.md`.

Theo `audit.jsonl`, `req-01` (`agent_north` đọc vùng NORTH) được ALLOW với reason `ALLOW_REGION`, còn `req-03` (`agent_north` đọc vùng SOUTH) bị DENY với `REGION_DENIED` và `row_count` 0. Detector PII không có lỗi nào (`errors` rỗng trong `results/pii.json`), tức không quan sát thấy báo nhầm hay bỏ sót trên dữ liệu của lab. Nhãn `restricted` trong hợp đồng khách hàng đánh dấu họ tên, email, điện thoại, số định danh để view không chọn các cột đó dù detector có bỏ sót; theo Nghị định 356/2025/NĐ-CP Điều 3 khoản 1, 7, 11, họ tên, số điện thoại và số định danh cần bảo vệ, và view `serving.orders_agent` chỉ để lộ email đã che và mã đơn, nhưng phần này vẫn có thể nối với dữ liệu khác theo `docs/LEGAL_NOTES.md`. Đề xuất giữ quarantine 30 ngày để đối soát và phát lại, xóa sớm hơn khi xong mục đích (Luật 91/2025/QH15 Điều 3 khoản 4 và Điều 14).
