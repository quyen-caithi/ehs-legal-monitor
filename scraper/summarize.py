# -*- coding: utf-8 -*-
"""
summarize.py - Gọi Claude API tóm tắt & dịch item sang 3 ngôn ngữ (vi/ko/en).

Yêu cầu bắt buộc:
- Claude trả JSON thuần, tuyệt đối không bịa. Trường thiếu -> "Không nêu trong nguồn".
- Các trường mô tả có đủ 3 bản {"vi","ko","en"}. Ngày hiệu lực / con số lấy đúng từ văn bản.
- JSON sai định dạng hoặc thiếu bản ngôn ngữ -> thử lại tối đa 2 lần, sau đó bỏ qua item.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

import requests

API_URL = "https://api.anthropic.com/v1/messages"
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-5")
MAX_TOKENS = 1500
SO_LAN_THU = 3  # lần đầu + 2 lần thử lại

# Các trường mô tả PHẢI dịch 3 ngôn ngữ
TRUONG_DICH = {
    "legal": ["tom_tat", "anh_huong_vendor"],
    "trends": ["mo_ta"],
    "accidents": ["thiet_hai", "nguyen_so_bo", "bai_hoc"],
    "incidents": ["mo_ta", "muc_do", "nguyen_so_bo", "bai_hoc"],
}

# Các trường KHÔNG dịch, giữ nguyên tiếng Việt gốc trong nguồn
TRUONG_GIU_GOC = {
    "legal": ["ten_van_ban", "so_hieu", "co_quan_ban_hanh",
              "ngay_ban_hanh", "ngay_hieu_luc"],
    "trends": ["tieu_de", "moc_thoi_gian"],
    "accidents": ["ngay", "dia_diem", "nganh"],
    "incidents": ["ngay", "dia_diem", "loai"],
}

MO_TA_TRUONG = {
    "legal": (
        "ten_van_ban: ten day du cua van ban (giu tieng Viet goc); "
        "so_hieu: so hieu van ban; co_quan_ban_hanh: co quan phat hanh; "
        "ngay_ban_hanh: ngay ban hanh dinh dang YYYY-MM-DD lay DUNG tu van ban; "
        "ngay_hieu_luc: ngay co hieu luc dinh dang YYYY-MM-DD lay DUNG tu van ban, "
        "neu van ban khong neu ro thi ghi 'Khong neu trong nguon', "
        "TUYET DOI khong suy doan; "
        "tom_tat: tom tat 2 cau; "
        "anh_huong_vendor: anh huong den nha cung cap/vendor"
    ),
    "trends": (
        "tieu_de: tieu de xu huong (giu tieng Viet goc); "
        "mo_ta: mo ta ngan ve xu huong / du thao luat / thay doi chinh sach; "
        "moc_thoi_gian: moc thoi gian du kien nhu trong nguon, khong suy doan"
    ),
    "accidents": (
        "ngay: ngay xay ra tai nan YYYY-MM-DD; dia_diem: dia diem; "
        "nganh: nganh / ten doanh nghiep neu nguon cong bo cong khai, "
        "khong co thi 'Khong neu trong nguon'; "
        "thiet_hai: thiet hai so bo; nguyen_so_bo: nguyen nhan so bo; "
        "bai_hoc: bai hoc rut ra"
    ),
    "incidents": (
        "ngay: ngay xay ra su co YYYY-MM-DD; dia_diem: dia diem; "
        "loai: BAT BUOC la 'moi_truong' hoac 'chay_no' (chon 1 trong 2); "
        "mo_ta: mo ta su co; muc_do: muc do nghiem trung; "
        "nguyen_so_bo: nguyen nhan so bo; bai_hoc: bai hoc rut ra"
    ),
}

CAM_SYS = (
    "Ban la tro ly thu thap du lieu EHS. CHI tra ve mot doi tuong JSON thuan, "
    "khong markdown, khong code fence, khong giai thich. "
    "Tuyet doi khong bia thong tin: truong khong co trong nguon thi "
    "ghi 'Khong neu trong nguon'. "
    "Ngay hieu luc, con so, muc phat phai lay dung tu nguon, khong suy doan."
)


class SummarizeError(Exception):
    """Không tạo được item (API lỗi, JSON sai, thiếu bản ngôn ngữ) sau các lần thử."""


class ClaudeSummarizer:
    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    # ------------------------------------------------------------------ gọi API
    def _goi_claude(self, prompt: str) -> str:
        resp = requests.post(
            API_URL,
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": MODEL,
                "max_tokens": MAX_TOKENS,
                "system": CAM_SYS,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=90,
        )
        if resp.status_code != 200:
            raise SummarizeError(
                f"Claude API HTTP {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        try:
            return "".join(b.get("text", "") for b in data.get("content", []))
        except Exception as exc:
            raise SummarizeError(f"Khong doc duoc phan hoi Claude: {exc}")

    # ------------------------------------------------------------------ tạo item
    def tao_muc(self, nhom: str, nguon_ten: str, tieu_de: str,
                url: str, noi_dung: str) -> dict:
        """Trả về dict item hoàn chỉnh (đủ 3 ngôn ngữ) hoặc raise SummarizeError."""
        if not self.enabled:
            raise SummarizeError("Thieu ANTHROPIC_API_KEY - khong the tom tat AI")

        truong_dich = ", ".join(TRUONG_DICH[nhom])
        prompt = (
            f"Nguon: {nguon_ten}\nTieu de: {tieu_de}\nLink goc: {url}\n"
            f"Noi dung tho:\n\"\"\"\n{noi_dung}\n\"\"\"\n\n"
            f"Doc noi dung tren va tra ve JSON thuan chinh xac cac truong sau:\n"
            f"{MO_TA_TRUONG[nhom]}\n\n"
            f"Quy tac dich: cac truong mo ta ({truong_dich}) phai la doi tuong "
            f'co du 3 ban {{"vi": "...", "ko": "...", "en": "..."}}, '
            f"ban dich bam sat nguon, khong them thong tin. "
            f"Cac truong ten van ban / so hieu / co quan / dia danh / "
            f"ten doanh nghiep giu nguyen tieng Viet goc. "
            f"Con so, ngay lay dung tu nguon."
        )

        last_err = None
        for _ in range(SO_LAN_THU):
            try:
                raw = self._goi_claude(prompt)
                data = _tach_json(raw)
                _kiem_tra(nhom, data)
                return data
            except (SummarizeError, ValueError) as exc:
                last_err = exc
        raise SummarizeError(f"Bo qua item ({url}): {last_err}")


# --------------------------------------------------------------------------- tiện ích
def _tach_json(raw: str) -> dict:
    """Tách JSON thuần khỏi phản hồi (phòng khi model vẫn bọc code fence)."""
    text = raw.strip()
    m = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.S)
    if m:
        text = m.group(1)
    return json.loads(text)


def _kiem_tra(nhom: str, data: dict):
    if not isinstance(data, dict):
        raise ValueError("Khong phai JSON doi tuong")
    for key in TRUONG_GIU_GOC[nhom]:
        if not isinstance(data.get(key), str) or not data.get(key, "").strip():
            raise ValueError(f"Thieu/hong truong {key}")
    for key in TRUONG_DICH[nhom]:
        v = data.get(key)
        if not isinstance(v, dict) or not all(
            isinstance(v.get(lg), str) and v.get(lg, "").strip()
            for lg in ("vi", "ko", "en")
        ):
            raise ValueError(f"Truong {key} thieu ban ngon ngu (vi/ko/en)")
    if nhom == "legal":
        for key in ("ngay_ban_hanh", "ngay_hieu_luc"):
            val = data[key]
            if val != "Khong nêu trong nguồn" and not re.match(
                    r"^\d{4}-\d{2}-\d{2}$", val):
                raise ValueError(f"{key} sai dinh dang YYYY-MM-DD: {val}")
    if nhom == "incidents" and data["loai"] not in ("moi_truong", "chay_no"):
        raise ValueError(f"loai khong hop le: {data['loai']}")


def ngay_iso_vn() -> str:
    """Thời điểm hiện tại giờ VN, định dạng ISO 8601 có múi giờ +07:00."""
    tz_vn = timezone(timedelta(hours=7))
    return datetime.now(tz_vn).strftime("%Y-%m-%dT%H:%M:%S+07:00")
