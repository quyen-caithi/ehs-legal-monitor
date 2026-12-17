# EHS Legal & Incident Monitor

Website theo dõi tuần tự: văn bản pháp luật EHS Việt Nam, xu hướng EHS, tai nạn lao động,
sự cố môi trường & cháy nổ — tóm tắt & dịch tự động sang **3 ngôn ngữ (VI / KO / EN)** bằng
Claude API, hiển thị qua GitHub Pages kèm trợ lý chat (proxy qua Cloudflare Worker).

> ⚠️ **Hiện trạng:** các file trong `data/` là **DỮ LIỆU MẪU** (ghi rõ trong trường `ghi_chu`)
> để chạy thử giao diện. Chúng sẽ được thay thế bằng dữ liệu thật ở lần chạy scraper đầu tiên.

## Kiến trúc

```
GitHub Actions (cron 00:00 UTC thứ Hai = 07:00 VN)
        │
        ▼
scraper/main.py ──► fetchers.py (tải nguồn công khai, tuân thủ robots.txt)
        │        └──► summarize.py (Claude API: tóm tắt + dịch VI/KO/EN, JSON thuần)
        ▼
data/*.json (4 file: legal, trends, accidents, incidents)  ──►  archive khi > 12 tháng
        │
        ▼
GitHub Pages (site/ tĩnh: tab + bảng + tìm kiếm/lọc/sắp xếp + xuất CSV + chat)
        │
        └── chat ──► Cloudflare Worker (giữ ANTHROPIC_API_KEY, không lộ key ở frontend)
```

**Không có API key nào nằm trong repo hay trong code frontend.** Key Claude chỉ tồn tại ở:
- GitHub Secret `ANTHROPIC_API_KEY` (cho scraper chạy trong Actions)
- Cloudflare Worker secret `ANTHROPIC_API_KEY` (cho chat)

## Cấu trúc thư mục

| Đường dẫn | Nội dung |
|---|---|
| `scraper/main.py` | Điều phối: đọc `sources.yaml` → thu thập → lọc từ khóa → khử trùng lặp → tóm tắt AI → ghi JSON → archive 12 tháng → ghi lỗi nguồn |
| `scraper/fetchers.py` | HTTP client: robots.txt, User-Agent, giãn cách 2s/domain, retry 3 lần, tắt SSL verify **chỉ** cho `atld.bando.com.vn`, trích danh sách (RSS / selector / heuristic) |
| `scraper/summarize.py` | Gọi Claude API, bắt buộc JSON đủ 3 ngôn ngữ; sai định dạng → thử lại tối đa 2 lần → bỏ qua + ghi log |
| `scraper/requirements.txt` | requests, PyYAML, beautifulsoup4 |
| `sources.yaml` | Danh sách 17 nguồn (15 hoạt động + 2 không dùng), từ khóa lọc `tu_khoa_loc` |
| `data/*.json` | 4 file dữ liệu; mỗi bản ghi bắt buộc có `link_goc` + `ngay_thu_thap` |
| `data/archive/` | Dữ liệu cũ hơn 12 tháng (file `<nhom>-<nam>.json`) |
| `site/` | Giao diện tĩnh: `index.html`, `style.css`, `app.js`, `config.js`, `i18n.js` |
| `worker/` | Cloudflare Worker: `index.js`, `wrangler.toml` |
| `.github/workflows/weekly.yml` | Chạy scraper + deploy Pages + tạo Issue khi nguồn lỗi |

## Giao diện (site/)

- Thanh đầu trang full-width, một bộ chọn ngôn ngữ (VI/KO/EN), lưu `localStorage`, mặc định VI.
- Bố cục 2/3 bảng + tab / 1/3 chat; màn hình <900px chuyển bố cục dọc.
- 4 tab: Văn bản pháp luật / Xu hướng EHS / Tai nạn lao động / Sự cố môi trường & cháy nổ.
- Tìm kiếm, lọc lĩnh vực + thời gian, sắp xếp theo ngày, nhãn **MỚI** (trong 7 ngày).
- Xuất CSV theo ngôn ngữ hiện tại (có BOM UTF-8, mở được bằng Excel).
- Chuyển ngôn ngữ: chữ UI từ `i18n.js`, dữ liệu từ `{vi,ko,en}` trong JSON — không gọi API.
  Trường thiếu bản dịch → hiển thị bản gốc tiếng Việt kèm nhãn "(bản gốc tiếng Việt)".
- Cảnh báo nguồn lỗi hiển thị theo 3 ngôn ngữ (từ `nguon_loi` trong JSON).
- Dòng "Cập nhật lần cuối" + miễn trừ AI cố định.

### Chạy thử giao diện tại máy

Python scraper chưa cần cài để xem UI:

```bash
# từ thư mục gốc repo
python -m http.server 8080
# mở: http://localhost:8080/site/
```

## Deploy

### 1. GitHub + Pages
1. Tạo repo, push toàn bộ thư mục này.
2. Repo **Settings → Secrets and variables → Actions**: thêm secret `ANTHROPIC_API_KEY`.
3. Repo **Settings → Pages → Source: GitHub Actions**.
4. Chạy tay lần đầu: tab **Actions → Weekly EHS update → Run workflow**. Sau đó tự chạy
   mỗi thứ Hai 07:00 giờ VN. Nếu có nguồn lỗi, workflow tự tạo GitHub Issue.

### 2. Cloudflare Worker (chat)
```bash
cd worker
npx wrangler login
npx wrangler secret put ANTHROPIC_API_KEY     # dán key Claude
npx wrangler deploy
```
Sau đó:
- Sửa `worker/wrangler.toml` → `DATA_URL` = URL GitHub Pages thật (vd
  `https://<user>.github.io/<repo>/data`).
- Sửa `site/config.js` → `WORKER_URL` = URL Worker vừa deploy.
- `npx wrangler deploy` lại một lần nữa.

## Cách thêm / sửa nguồn (sources.yaml)

```yaml
- ten: "Tên nguồn hiển thị"
  url: "https://.../trang-danh-sach"
  loai: rss | html_list | khong_dung
  rss_url: "https://.../home.rss"        # chỉ khi loai: rss
  nhom: [legal]                          # legal | trends | accidents | incidents
  selector: "div.list li a"              # tùy chọn; để trống -> heuristic tự tìm link
  ghi_chu: "ghi chú kiểm tra ngày ..."
```

- `loai: khong_dung` → scraper bỏ qua nguồn.
- Không có `selector` → fetchers tự tìm các link văn bản dài ≥15 ký tự (heuristic).
  Khi một nguồn trả về nhiễu, hãy xác định selector thật trên trang và điền vào.
- Thêm/bớt từ khóa lọc ở mục `tu_khoa_loc` (tiêu đề phải chứa ≥1 từ khóa).

## Quy tắc dữ liệu

- Mỗi bản ghi: bắt buộc `link_goc` + `ngay_thu_thap`; khử trùng lặp theo URL / số hiệu.
- Trường mô tả lưu dạng `{"vi","ko","en"}`; tên văn bản, cơ quan, địa danh giữ tiếng Việt.
- Không có thông tin trong nguồn → `"Không nêu trong nguồn"`, AI bị cấm suy đoán
  (đặc biệt ngày hiệu lực, con số, mức phạt).
- Giữ lịch sử 12 tháng; dữ liệu cũ hơn tự chuyển vào `data/archive/<nhom>-<nam>.json`.
- JSON AI sai định dạng → thử lại tối đa 2 lần → bỏ qua item, không chết cả lượt chạy.
- Nguồn lỗi → nguồn khác vẫn chạy; lỗi ghi vào `data/*.json` (`nguon_loi`) hiển thị
  trên UI + tự tạo GitHub Issue.

## Chat (Cloudflare Worker)

- Frontend gửi `{question, lang, history}` — `lang` ngoài vi/ko/en sẽ bị ép về `vi`.
- Worker kiểm soát: rate limit 10 req/phút/IP, câu hỏi ≤1000 ký tự, lịch sử ≤8 tin.
- Worker tải 4 file JSON từ `DATA_URL` làm ngữ cảnh, nhét vào prompt kèm quy tắc:
  chỉ trả lời từ dữ liệu, dẫn nguồn (`link_goc`), không có dữ liệu → câu cố định
  "Chưa có trong dữ liệu / 데이터에 없습니다 / Not in the data", trả lời đúng ngôn ngữ.
- Key Claude chỉ nằm trong secret của Worker — frontend không bao giờ thấy key.

## Vận hành & lưu ý

- **Chi phí Claude API:** 1 lần gọi/tuần (cron). Chi phí chat tăng theo số câu hỏi người dùng.
  Muốn giảm nguồn quốc tế, đặt `loai: khong_dung` cho nguồn tương ứng trong `sources.yaml`.
- **Nguồn biết trước dễ lỗi** (đã ghi trong `sources.yaml`): UNFCCC là SPA render bằng JS
  (có thể cần selector riêng hoặc bị bỏ qua); WRI chứa chuỗi ký tự "captcha" trong HTML.
- Chỉnh giờ chạy: sửa `cron` trong `.github/workflows/weekly.yml` (giờ UTC; VN = UTC+7).
- Chỉnh mọi chữ giao diện 3 ngôn ngữ: chỉ sửa `site/i18n.js`.
- Test scraper không tải mạng: `python scraper/main.py --dry-run`.
- Xem log: `scraper/scraper.log` (chạy cục bộ) hoặc tab Actions trên GitHub.
- Giới hạn số mục mỗi nguồn để tiết kiệm chi phí AI: `python scraper/main.py --limit 5`
  (mặc định 5; tăng lên khi cần).

## PHỤ LỤC 1 — Người quản lý hệ thống

| Vai trò | Họ tên | Liên hệ | Phạm vi |
|---|---|---|---|
| Người quản lý chính | _điền vào_ | _điền vào_ | Kiểm tra Issue nguồn lỗi, đối chiếu dữ liệu AI hàng tuần |
| Người dự phòng | _điền vào_ | _điền vào_ | Thay thế khi người chính vắng |

## PHỤ LỤC 2 — Lịch kiểm tra nguồn mỗi 3 tháng

Mỗi quý (tháng 3, 6, 9, 12), người quản lý thực hiện:

1. Mở tab **Actions** → chạy workflow "Weekly EHS update" tay 1 lần → xem Issue nguồn lỗi.
2. Mở `sources.yaml`, với nguồn nào ghi `LỖI ĐÃ XÁC MINH` → truy cập lại bằng trình duyệt:
   - Trang còn hoạt động và có tin mới → tìm selector đúng, cập nhật nguồn.
   - Trang chết / vẫn chặn bot → đổi `loai: khong_dung` và tìm nguồn thay thế
     (danh sách nguồn bị loại kèm lý do đã ghi ở cuối `sources.yaml`).
3. Chạy `python scraper/sample_check.py` và đối chiếu 10 dòng trong `kiem_tra_mau.md`.
4. Cập nhật ngày kiểm tra vào ghi chú `sources.yaml`.

## PHỤ LỤC 3 — Chi phí API cụ thể (ước tính 16/12/2026)

**Tóm tắt dữ liệu (scraper, model Sonnet, chạy 1 lần/tuần):**
- Giả định: 8 nguồn hoạt động tốt, mỗi nguồn tối đa 5 mục mới (`--limit 5`), sau lọc từ khóa
  còn ~30–60 mục/tuần thực tế gọi API.
- Mỗi mục ~1.200 token đầu vào + ~600 token đầu ra → ~0,4M token/tháng.
- Chi phí ≈ **$1–3/tháng** (Claude Sonnet: $3/M token đầu vào, $15/M token đầu ra).
- Tăng `--limit` lên 15 → tối đa ~$3–8/tháng.

**Chat (Worker, model Haiku — rẻ hơn ~3 lần):**
- Mỗi câu hỏi gửi ~20k token ngữ cảnh (30 mục/file × 4 file) + ~0,5k token trả lời
  → ≈ $0,02/câu hỏi.
- 100 câu hỏi/tháng ≈ **$2/tháng**; 500 câu/tháng ≈ **$10/tháng**.
- Muốn giảm: giảm `MAX_ITEMS_PER_FILE` trong `worker/index.js` (30 → 15) hoặc đặt
  thêm rate limit chặt hơn (`RATE_LIMIT`).

**GitHub Actions + Pages: miễn phí** cho repo public ở mức sử dụng hiện tại.

## PHỤ LỤC 4 — Deploy Cloudflare Worker bằng giao diện web (không cần dòng lệnh)

1. Đăng nhập https://dash.cloudflare.com
2. Menu trái: **Workers & Pages** → nút **Create application** → **Create Worker**
   → đặt tên `ehs-chat` → **Deploy** (deploy code mặc định trước).
3. Bấm **Edit code** → xóa toàn bộ code mặc định → dán nội dung file `worker/index.js`
   → **Deploy** (nút màu xanh bên phải).
4. Quay lại trang Worker → tab **Settings** → **Variables and Secrets**:
   - **Add variable** → type *Text*: tên `DATA_URL`, giá trị
     `https://quyen-caithi.github.io/ehs-legal-monitor/data`
   - **Add variable** → type *Text*: tên `CLAUDE_MODEL`, giá trị `claude-haiku-4-5`
   - **Add variable** → type *Text*: tên `ALLOWED_ORIGIN`, giá trị
     `https://quyen-caithi.github.io`
   - **Add variable** → type **Secret**: tên `ANTHROPIC_API_KEY`, giá trị = key Claude của bạn
5. Tab **Settings → Domains & Routes → Add → Custom domain** (tùy chọn) hoặc dùng
   URL mặc định `https://ehs-chat.<tên-tài-khoản>.workers.dev` hiển thị ở trang Worker.
6. Kiểm tra: mở URL Worker bằng trình duyệt → hiện `OK - POST /chat` là đúng.
7. Lấy URL Worker ở bước 5/6, mở file `site/config.js`, dán vào `WORKER_URL`, commit + push.

