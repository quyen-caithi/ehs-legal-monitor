# -*- coding: utf-8 -*-
"""
sample_check.py - Tao file kiem_tra_mau.md de doi chieu tay du lieu AI voi nguon goc.

Dung sau LAN CHAY THAT DAU TIEN:
    python scraper/sample_check.py            # chon ngau nhien 10 dong (tren toan bo 4 tab)
    python scraper/sample_check.py --so-dong 15 --seed 42   # tuy chon

Chon ngau nhien 10 muc DU LIEU THAT (bo qua du lieu mau co mau: true),
ghi ra kiem_tra_mau.md gom: ten van ban, ngay hieu luc AI ghi, tom tat vi/ko/en,
link goc, va o trong de nguoi kiem tra tick "dung/sai".

Khong goi mang, khong goi API - chi doc cac file JSON trong data/.
"""
import argparse
import random
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT_PATH = ROOT / "kiem_tra_mau.md"

FILE_MAP = {
    "legal": "legal.json",
    "trends": "trends.json",
    "accidents": "accidents.json",
    "incidents": "incidents.json",
}

TEN_FIELD = {
    "legal": "ten_van_ban",
    "trends": "tieu_de",
    "accidents": "tieu_de",
    "incidents": "tieu_de",
}

NGAY_FIELD = {
    "legal": "ngay_hieu_luc",
    "trends": "ngay_thu_thap",
    "accidents": "ngay",
    "incidents": "ngay",
}


def load_real_items():
    muc = []
    con_mau = {}
    for nhom, ten in FILE_MAP.items():
        path = DATA_DIR / ten
        if not path.exists():
            continue
        try:
            data = __import__("json").loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"CANH BAO: khong doc duoc {ten}: {exc}")
            continue
        items = data.get("muc", [])
        thuc = [it for it in items if it.get("mau") is not True]
        con_mau[nhom] = sum(1 for it in items if it.get("mau") is True)
        for it in thuc:
            muc.append((nhom, it))
    return muc, con_mau


def tao_dong(stt, nhom, it):
    ten_field = TEN_FIELD.get(nhom, "tieu_de")
    ten = it.get(ten_field) or it.get("ten_van_ban") or "(khong co ten)"
    ngay = it.get(NGAY_FIELD.get(nhom, "ngay_thu_thap"), "") or "(khong co)"
    tom_tat = it.get("tom_tat") or {}
    vi = (tom_tat.get("vi") or "(khong co)").replace("\n", " ")
    ko = (tom_tat.get("ko") or "(khong co)").replace("\n", " ")
    en = (tom_tat.get("en") or "(khong co)").replace("\n", " ")
    link = it.get("link_goc") or "(khong co link)"
    return (
        f"### {stt}. [{nhom.upper()}] {ten}\n\n"
        f"| Muc | Gia tri AI ghi |\n|---|---|\n"
        f"| Ngay hieu luc | {ngay} |\n\n"
        f"**Tom tat VI:** {vi}\n\n**Tom tat KO:** {ko}\n\n**Tom tat EN:** {en}\n\n"
        f"**Link goc:** {link}\n\n"
        f"**Doi chieu voi nguon goc (mo link, so sanh ngay hieu luc + noi dung):**\n\n"
        f"- [ ] Dung\n- [ ] Sai (ghi ro cho nao sai: ...........)\n\n---\n"
    )


def main():
    parser = argparse.ArgumentParser(description="Tao kiem_tra_mau.md")
    parser.add_argument("--so-dong", type=int, default=10,
                        help="so muc chon ngau nhien (mac dinh 10)")
    parser.add_argument("--seed", type=int, default=None,
                        help="seed ngau nhien (de lap lai cung ket qua)")
    args = parser.parse_args()

    muc, con_mau = load_real_items()
    for nhom, n in con_mau.items():
        if n:
            print(f"CANH BAO: tab {nhom} van con {n} du lieu MAU - da bo qua")

    if not muc:
        OUT_PATH.write_text(
            "# KIEM TRA DU LIEU AI - CHUA CO DU LIEU THAT\n\n"
            "Chua chay scraper that hoan thanh. Hay chay `python scraper/main.py` "
            "(hoan tat, co du lieu that) roi chay lai:\n\n"
            "    python scraper/sample_check.py\n",
            encoding="utf-8")
        print("CHUA CO DU LIEU THAT - da ghi khung trong ra kiem_tra_mau.md")
        return

    rng = random.Random(args.seed)
    chon = rng.sample(muc, min(args.so_dong, len(muc)))

    dong = [
        "# KIEM TRA DU LIEU AI (SAU LAN CHAY THAT DAU TIEN)",
        "",
        f"So muc du lieu that: {len(muc)}. Chon ngau nhien: {len(chon)} dong.",
        "Cach lam: mo tung link goc, doi chieu ngay hieu luc + noi dung tom tat",
        "voi van ban goc, roi tick [x] vao o Dung hoac Sai.",
        "",
        "---",
        "",
    ]
    for i, (nhom, it) in enumerate(chon, 1):
        dong.append(tao_dong(i, nhom, it))

    OUT_PATH.write_text("\n".join(dong), encoding="utf-8")
    print(f"OK - da ghi {len(chon)} dong vao {OUT_PATH}")


if __name__ == "__main__":
    main()
