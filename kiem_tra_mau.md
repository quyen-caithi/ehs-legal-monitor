# KIỂM TRA DỮ LIỆU AI (SAU LẦN CHẠY THẬT ĐẦU TIÊN)

> **File này sẽ được `scraper/sample_check.py` ghi đè** sau lần chạy thật đầu tiên,
> với 10 dòng được chọn ngẫu nhiên từ dữ liệu thật (bỏ qua dữ liệu mẫu).

## Cách kiểm tra

1. Chạy scraper thật: `python scraper/main.py` (kết thúc không lỗi, có dữ liệu thật).
2. Chạy: `python scraper/sample_check.py`
3. Mở lại file này — mỗi dòng gồm: tên văn bản, ngày hiệu lực AI ghi, tóm tắt VI/KO/EN, link gốc.
4. Mở link gốc, đối chiếu, tick `[x]` vào ô **Dùng** hoặc **Sai** (ghi rõ chỗ sai).

## Trạng thái hiện tại

**CHƯA CÓ DỮ LIỆU THẬT** — các file trong `data/` đang là dữ liệu mẫu (có cờ `mau: true`).
Chạy scraper thật xong rồi chạy `python scraper/sample_check.py` để tạo danh sách 10 dòng ngẫu nhiên.
