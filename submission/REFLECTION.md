# Phản tư kỹ thuật

| Nội dung | Ghi nhận |
|---|---|
| Một quyết định kỹ thuật đã đổi sau phép kiểm. Ghi tên phép kiểm và thay đổi. | Chưa phải đổi. Các phép kiểm công khai (`pytest`: 88 passed) và `evaluate.py` (85/85) đạt ngay lần chạy đầu sau khi áp CP1–CP5, nên không có quyết định nào phải sửa lại. |
| Một giới hạn còn lại và tình huống ảnh hưởng đến kết quả. | Dữ liệu trong lab là dữ liệu tổng hợp, nên kết quả chưa chứng minh hệ chạy đúng trên dữ liệu thật. Detector PII dựa trên regex nên có thể bỏ sót họ tên hoặc định dạng số lạ; khi đó chỉ còn nhãn `restricted` và view thu hẹp cột để bảo vệ. |
| Mức dùng AI theo RULES, công cụ và phần đã dùng nếu có, cùng cách tự kiểm. | Dùng Claude (AI) để viết code các hàm CP1–CP5 theo mức AI được phép trong RULES của Day 20. Tôi tự chạy `pytest` và `evaluate.py` trên máy mình và đối chiếu số liệu với các tệp trong `results/`; phần giải thích trong báo cáo dựa trên câu trả lời của tôi, AI chỉ ghép lại thành văn. |
