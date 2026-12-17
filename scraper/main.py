# -*- coding: utf-8 -*-
"""
main.py - Trình điều phối thu thập hàng tuần của EHS Legal & Incident Monitor.

Cách chạy:
    python scraper/main.py              # chạy thu thập thật
    python scraper/main.py --dry-run    # chỉ kiểm tra cấu hình sources.yaml

Biến môi trường:
    ANTHROPIC_API_KEY   (bắt buộc để tóm tắt AI 3 ngôn ngữ)
    CLAUDE_MODEL        (tùy chọn, mặc định claude-sonnet-4-5)

Hành vi khi nguồn lỗi: ghi log, bỏ qua nguồn đó, nguồn khác vẫn chạy;
danh sách nguồn lỗi được ghi vào scraper/errors.flag để GitHub Actions tạo Issue.
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

# Windows: stdout mặc định cp1252 -> lỗi khi in tiếng Việt. Ép UTF-8.
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetchers import Fetcher, SourceError
from summarize import ClaudeSummarizer, SummarizeError, ngay_iso_vn

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
ARCHIVE_DIR = DATA_DIR / "archive"
SOURCES_YAML = ROOT / "sources.yaml"
LOG_PATH = ROOT / "scraper" / "scraper.log"
ERROR_FLAG = ROOT / "scraper" / "errors.flag"

FILE_MAP = {
    "legal": "legal.json",
    "trends": "trends.json",
    "accidents": "accidents.json",
    "incidents": "incidents.json",
}
SO_THANG_GIU = 12
MAX_MOI_MOI_NGUON = 15


# --------------------------------------------------------------------------- log
def log(msg: str):
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


# --------------------------------------------------------------------------- dữ liệu
def load_json(path: Path) -> dict:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            data.setdefault("cap_nhat_lan_cuoi", None)
            data.setdefault("nguon_loi", [])
            data.setdefault("muc", [])
            return data
        except (json.JSONDecodeError, OSError) as exc:
            log(f"CANH BAO: doc loi {path.name}: {exc} - tao moi")
    return {"cap_nhat_lan_cuoi": None, "nguon_loi": [], "muc": []}


def save_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def ngay_item(item: dict, nhom: str) -> str:
    """Ngày đại diện của item dùng để sắp xếp / lọc lịch sử."""
    if nhom == "legal":
        return item.get("ngay_ban_hanh") or item.get("ngay_thu_thap") or ""
    if nhom in ("accidents", "incidents"):
        return item.get("ngay") or item.get("ngay_thu_thap") or ""
    return item.get("ngay_thu_thap") or ""


def khoa_trung(item: dict):
    url = re.sub(r"[#/]+$", "", (item.get("link_goc") or "").strip().lower())
    so_hieu = (item.get("so_hieu") or "").strip().lower()
    return url or so_hieu


def khop_tu_khoa(text: str, tu_khoa: list) -> bool:
    if not tu_khoa:
        return True
    low = text.lower()
    return any(k.lower() in low for k in tu_khoa)


def make_id(nhom: str, url: str) -> str:
    return f"{nhom}-{hashlib.sha1(url.encode('utf-8')).hexdigest()[:12]}"


# --------------------------------------------------------------------------- thu thập
def thu_hoach_muc(nhom, src, tu_khoa, fetcher, summarizer, da_co,
                  ngay_hom_nay, max_moi=MAX_MOI_MOI_NGUON):
    """Thu thập các mục mới của 1 nguồn cho 1 nhóm. Trả về list item mới."""
    ket_qua = fetcher.lay_danh_sach(src)
    moi = []
    for tieu_de, url, _ in ket_qua:
        if len(moi) >= max_moi:
            break
        if not url or not khop_tu_khoa(f"{tieu_de} {url}", tu_khoa):
            continue
        if khoa_trung({"link_goc": url}) in da_co:
            continue
        try:
            html_chi_tiet = fetcher.fetch(url)
            noi_dung = fetcher.gon_text(html_chi_tiet)
        except SourceError as exc:
            log(f"  Bo qua chi tiet ({url}): {exc}")
            noi_dung = tieu_de
        if not noi_dung:
            noi_dung = tieu_de
        try:
            item = summarizer.tao_muc(nhom, src["ten"], tieu_de, url, noi_dung)
        except SummarizeError as exc:
            log(f"  {exc}")
            continue
        item["id"] = make_id(nhom, url)
        item["link_goc"] = url
        item["ngay_thu_thap"] = ngay_hom_nay
        if khoa_trung(item) not in da_co:
            da_co.add(khoa_trung(item))
            moi.append(item)
            log(f"  + {nhom}: {tieu_de[:70]}")
    return moi


# --------------------------------------------------------------------------- archive
def chuyen_archive(nhom, data, moc_giu):
    """Chuyển item cũ hơn 12 tháng vào data/archive/<nhom>-<nam>.json."""
    giu, di = [], {}
    for item in data["muc"]:
        ng = ngay_item(item, nhom)
        if ng and ng < moc_giu:
            di.setdefault(ng[:4], []).append(item)
        else:
            giu.append(item)
    for nam, items in di.items():
        path = ARCHIVE_DIR / f"{nhom}-{nam}.json"
        old = load_json(path)
        cu_da_co = {khoa_trung(x) for x in old["muc"]}
        them = [x for x in items if khoa_trung(x) not in cu_da_co]
        old["muc"].extend(them)
        old["cap_nhat_lan_cuoi"] = ngay_iso_vn()
        save_json(path, old)
        log(f"Archive {nhom}-{nam}: +{len(them)} muc")
    data["muc"] = giu


# --------------------------------------------------------------------------- main
def main():
    parser = argparse.ArgumentParser(
        description="EHS Legal & Incident Monitor - scraper")
    parser.add_argument("--dry-run", action="store_true",
                        help="chi kiem tra cau hinh, khong tai")
    parser.add_argument("--limit", type=int, default=5,
                        help="so muc moi toi da moi nguon (mac dinh 5 - "
                             "tang len neu can) - tiet kiem chi phi AI")
    args = parser.parse_args()

    cfg = yaml.safe_load(SOURCES_YAML.read_text(encoding="utf-8"))
    nguon_list = [s for s in cfg.get("nguon", [])
                  if s.get("loai") != "khong_dung"]
    tu_khoa = cfg.get("tu_khoa_loc", [])
    log(f"sources.yaml: {len(nguon_list)} nguon hoat dong, "
        f"{len(tu_khoa)} tu khoa loc")

    if args.dry_run:
        for s in nguon_list:
            print(f"  [{','.join(s.get('nhom', []))}] {s['ten']} - {s['url']}")
        log("dry-run OK - cau hinh hop le")
        return

    summarizer = ClaudeSummarizer()
    if not summarizer.enabled:
        log("CANH BAO: chua co ANTHROPIC_API_KEY - se khong them muc moi")
    fetcher = Fetcher()

    ngay_hom_nay = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d")
    buckets = {nhom: load_json(DATA_DIR / ten)
               for nhom, ten in FILE_MAP.items()}
    da_co = set()
    for nhom, data in buckets.items():
        for it in data["muc"]:
            if it.get("mau") is True:  # dữ liệu mẫu không chặn URL thật
                continue
            k = khoa_trung(it)
            if k:
                da_co.add(k)

    loi_nguon = []
    for src in nguon_list:
        nhoms = [n for n in src.get("nhom", []) if n in FILE_MAP]
        if not nhoms:
            continue
        log(f"Nguon: {src['ten']}")
        for nhom in nhoms:
            try:
                moi = thu_hoach_muc(nhom, src, tu_khoa, fetcher,
                                    summarizer, da_co, ngay_hom_nay,
                                    max_moi=max(args.limit, 0) or 5)
                buckets[nhom]["muc"].extend(moi)
                log(f"  -> {nhom}: {len(moi)} muc moi")
            except SourceError as exc:
                log(f"  LOI nguon {src['ten']} ({nhom}): {exc}")
                loi_nguon.append({"nguon": src["ten"], "url": src["url"],
                                  "ly_do": str(exc), "ngay": ngay_hom_nay,
                                  "nhom": nhom})
            except Exception as exc:  # noqa: BLE001 - 1 nguồn lỗi không được chết cả lượt
                log(f"  LOI khong xac dinh {src['ten']} ({nhom}): "
                    f"{type(exc).__name__}: {exc}")
                loi_nguon.append({"nguon": src["ten"], "url": src["url"],
                                  "ly_do": f"{type(exc).__name__}: {exc}",
                                  "ngay": ngay_hom_nay, "nhom": nhom})

    moc_giu = (datetime.now(timezone.utc)
               - timedelta(days=SO_THANG_GIU * 30)).strftime("%Y-%m-%d")
    for nhom, data in buckets.items():
        # Tự xóa dữ liệu mẫu khi lần chạy thật đầu tiên có >= 1 mục thật
        mau = [it for it in data["muc"] if it.get("mau") is True]
        thuc = [it for it in data["muc"] if it.get("mau") is not True]
        if thuc and mau:
            log(f"{nhom}: co {len(thuc)} muc that - xoa {len(mau)} du lieu mau")
            data["muc"] = thuc
            if "DU LIEU MAU" in (data.get("ghi_chu") or ""):
                data["ghi_chu"] = ("Du lieu that thu thap tu dong - "
                                   "cap nhat hang tuan (kiem tra chuan bi)")
        data["muc"].sort(key=lambda it: ngay_item(it, nhom), reverse=True)
        chuyen_archive(nhom, data, moc_giu)
        data["nguon_loi"] = [e for e in loi_nguon if nhom in e["nhom"]]
        data["cap_nhat_lan_cuoi"] = ngay_iso_vn()
        save_json(DATA_DIR / FILE_MAP[nhom], data)
        log(f"{FILE_MAP[nhom]}: {len(data['muc'])} muc, "
            f"{len(data['nguon_loi'])} nguon loi")

    if loi_nguon:
        dong = [f"Nguon loi trong lan chay {ngay_hom_nay}:", ""]
        for e in loi_nguon:
            dong.append(f"- **{e['nguon']}** ({e['nhom']}): {e['ly_do']}")
        dong += ["", "_Tu dong tao boi GitHub Actions - ehs-legal-monitor_"]
        ERROR_FLAG.write_text("\n".join(dong), encoding="utf-8")
    elif ERROR_FLAG.exists():
        ERROR_FLAG.unlink()
    log(f"Hoan tat. Nguon loi: {len(loi_nguon)}")


if __name__ == "__main__":
    main()
