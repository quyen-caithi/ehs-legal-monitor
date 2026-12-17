# -*- coding: utf-8 -*-
"""
fetchers.py - Tải trang & trích danh sách bài viết cho EHS Legal & Incident Monitor.

Quy tắc bắt buộc:
- Chỉ nguồn công khai, không đăng nhập, không vượt CAPTCHA.
- Tuân thủ robots.txt (kiểm tra trước mỗi request).
- User-Agent rõ ràng, giãn cách giữa các request theo domain.
- Ngoại lệ SSL đã kiểm tra (atld.bando.com.vn) được liệt kê trong NO_VERIFY_DOMAINS.
"""
import re
import time
import xml.etree.ElementTree as ET
from datetime import timezone
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

USER_AGENT = (
    "EHS-Legal-Monitor/1.0 "
    "(bot tuan su; lien he qua GitHub Issues cua repository ehs-legal-monitor)"
)
DEFAULT_DELAY = 2.0          # giây giữa 2 request cùng domain
TIMEOUT = 25
MAX_RETRY = 3

# Domain có chứng chỉ SSL tự ký / lỗi chain (đã kiểm tra ngày 2026-12-16)
NO_VERIFY_DOMAINS = ("atld.bando.com.vn",)


class SourceError(Exception):
    """Nguồn lỗi (mạng, HTTP, robots...) - bỏ qua nguồn này, chạy tiếp nguồn khác."""


class Fetcher:
    """HTTP client dùng chung: robots.txt, throttle, retry, trích danh sách."""

    def __init__(self, delay: float = DEFAULT_DELAY):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml,"
                      "application/rss+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "vi,en,ko;q=0.8",
        })
        self.delay = delay
        self._last_hit = {}   # domain -> timestamp request gần nhất
        self._robots = {}     # domain -> RobotFileParser | None

    # ------------------------------------------------------------------ robots
    def _robots_parser(self, domain: str, scheme: str = "https"):
        if domain in self._robots:
            return self._robots[domain]
        rp = RobotFileParser()
        try:
            rp.set_url(f"{scheme}://{domain}/robots.txt")
            rp.read()
            self._robots[domain] = rp
        except Exception:
            # Không đọc được robots.txt => mặc định cho phép (chuẩn robots)
            self._robots[domain] = None
        return self._robots[domain]

    def _robots_ok(self, url: str) -> bool:
        p = urlparse(url)
        rp = self._robots_parser(p.netloc, p.scheme or "https")
        if rp is None:
            return True
        try:
            return rp.can_fetch(USER_AGENT, url) or rp.can_fetch("*", url)
        except Exception:
            return True

    # ---------------------------------------------------------------- throttle
    def _throttle(self, domain: str):
        now = time.monotonic()
        elapsed = now - self._last_hit.get(domain, 0)
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        self._last_hit[domain] = time.monotonic()

    # ------------------------------------------------------------------- fetch
    def fetch(self, url: str) -> str:
        """Tải URL, trả về text. Lỗi -> raise SourceError."""
        if not self._robots_ok(url):
            raise SourceError(f"robots.txt khong cho phep: {url}")
        p = urlparse(url)
        verify = not any(d in p.netloc for d in NO_VERIFY_DOMAINS)
        last_err = None
        for attempt in range(1, MAX_RETRY + 1):
            self._throttle(p.netloc)
            try:
                resp = self.session.get(url, timeout=TIMEOUT, verify=verify)
                if resp.status_code == 200:
                    resp.encoding = resp.encoding or "utf-8"
                    return resp.text
                if resp.status_code in (403, 401):
                    raise SourceError(f"HTTP {resp.status_code} (bi chan): {url}")
                last_err = SourceError(f"HTTP {resp.status_code}: {url}")
            except requests.RequestException as exc:
                last_err = SourceError(f"{type(exc).__name__}: {url}")
            time.sleep(attempt * 2)
        raise last_err

    # -------------------------------------------------------- danh sách bài viết
    def lay_danh_sach(self, src: dict):
        """Trả về list (tieu_de, url, ngay_iso_hoac_rong) theo cấu hình nguồn."""
        loai = (src.get("loai") or "html_list").strip()
        if loai == "rss":
            return self._tu_rss(src.get("rss_url") or src["url"])
        return self._tu_html(src)

    def _tu_rss(self, url: str):
        text = self.fetch(url)
        items = []
        try:
            root = ET.fromstring(
                text.encode("utf-8") if isinstance(text, str) else text)
            for item in root.iter():
                if not item.tag.lower().endswith("item"):
                    continue
                title = link = pub = ""
                for child in item:
                    tag = child.tag.split("}")[-1].lower()
                    if tag == "title":
                        title = (child.text or "").strip()
                    elif tag == "link":
                        link = (child.text or "").strip()
                    elif tag in ("pubdate", "date", "published"):
                        pub = (child.text or "").strip()
                if link:
                    items.append((title, link, _chuan_hoa_ngay(pub)))
        except ET.ParseError as exc:
            raise SourceError(f"RSS sai dinh dang: {url} ({exc})")
        return items

    def _tu_html(self, src: dict):
        html = self.fetch(src["url"])
        soup = BeautifulSoup(html, "html.parser")
        base = src["url"]
        selector = (src.get("selector") or "").strip()
        if selector and "TBD" not in selector and "tbd" not in selector.lower():
            return self._tu_selector(soup, base, selector)
        return self._tu_heuristic(soup, base)

    @staticmethod
    def _tu_selector(soup, base, selector):
        items = []
        for node in soup.select(selector):
            a = node if node.name == "a" else node.find("a", href=True)
            if not a:
                continue
            tieu_de = a.get_text(" ", strip=True)
            href = urljoin(base, a.get("href", ""))
            if tieu_de and href.startswith("http"):
                items.append((tieu_de, href, ""))
        return _bo_trung(items)

    @staticmethod
    def _tu_heuristic(soup, base):
        """Không có selector: lấy link văn bản dài đủ nghĩa trong khu nội dung."""
        bo_quoc = ("javascript:", "#", "mailto:", "tel:")
        items = []
        seen = set()
        for a in soup.find_all("a", href=True):
            href = a.get("href", "")
            if any(href.startswith(p) for p in bo_quoc):
                continue
            tieu_de = a.get_text(" ", strip=True)
            if len(tieu_de) < 15 or len(tieu_de) > 300:
                continue
            full = urljoin(base, href)
            if not full.startswith("http"):
                continue
            key = full.split("#")[0]
            if key in seen:
                continue
            seen.add(key)
            items.append((tieu_de, key, ""))
        return _bo_trung(items)

    # ------------------------------------------------------------------ tiện ích
    @staticmethod
    def gon_text(html: str, gioi_han: int = 6000) -> str:
        """HTML -> text gọn để gửi AI."""
        if not html:
            return ""
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
            tag.decompose()
        text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
        return text[:gioi_han]


def _bo_trung(items):
    seen, out = set(), []
    for it in items:
        if it[1] not in seen:
            seen.add(it[1])
            out.append(it)
    return out


def _chuan_hoa_ngay(raw: str) -> str:
    """Đưa pubDate/RSS về yyyy-mm-dd nếu parse được, ngược lại rỗng."""
    if not raw:
        return ""
    from email.utils import parsedate_to_datetime
    try:
        dt = parsedate_to_datetime(raw)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        pass
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
    return m.group(0) if m else ""
