import os
import hashlib
import re
import requests
import shutil
from bs4 import BeautifulSoup
from urllib.parse import urljoin


def _resolve_ffmpeg_binary():
    """Return a usable FFmpeg executable on Windows and Unix.

    The Web Hub may be started from a GUI process whose PATH does not contain
    the system FFmpeg installation.  ``imageio-ffmpeg`` is already a project
    dependency and provides a bundled executable as a reliable fallback.
    """
    configured = os.getenv("FFMPEG_BINARY", "").strip()
    candidates = [configured, shutil.which("ffmpeg")]
    for candidate in candidates:
        if not candidate:
            continue
        if os.path.isabs(candidate):
            if os.path.isfile(candidate):
                return candidate
            continue
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    try:
        import imageio_ffmpeg

        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled and os.path.exists(bundled):
            return bundled
    except Exception as exc:
        print(f"   ⚠️ Không tìm thấy FFmpeg hệ thống/bundled: {exc}")
    return "ffmpeg"

class ArticleCrawler:
    MAX_CLEAN_CONTENT_CHARS = 8000
    _ARTICLE_SELECTORS = (
        "#article_body",
        ".singular-content",
        "article",
        ".detail-content",
        ".article-body",
        ".article-content",
    )
    _NOISE_HINTS = (
        "nav", "menu", "sidebar", "related", "recommend", "quang cao",
        "advertisement", "ads", "banner", "footer", "header", "breadcrumb",
        "comment", "social", "share", "newsletter", "subscribe", "cookie",
        "popup", "modal", "login", "pagination", "tag-list",
    )
    # Ảnh trang trí/không liên quan thường nhận diện được ngay từ URL.
    _JUNK_IMAGE_URL_PATTERNS = (
        "logo", "icon", "avatar", "/thumb", "banner", "/ads", "ads/",
        "quangcao", "quang-cao", "adserver", "sponsor", "newsletter",
        "placeholder", "no-image", "noimage", "loading.", "doubleclick",
        "googlesyndication",
    )
    _THUMB_DIMENSIONS_RE = re.compile(r"(\d{2,4})x(\d{2,4})")

    def __init__(self):
        # Tránh bị web báo chặn chặn Bot
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }

    @staticmethod
    def _normalize_text(value):
        return re.sub(r"\s+", " ", str(value or "")).strip()

    @classmethod
    def _is_noise_element(cls, element):
        values = [str(element.get("id") or "")]
        classes = element.get("class") or []
        values.extend(str(item) for item in classes)
        marker = " ".join(values).lower().replace("-", " ").replace("_", " ")
        return any(hint in marker for hint in cls._NOISE_HINTS)

    @classmethod
    def _article_container(cls, soup):
        for selector in cls._ARTICLE_SELECTORS:
            container = soup.select_one(selector)
            if container:
                return container
        return soup

    @classmethod
    def _in_noise_block(cls, img) -> bool:
        """True nếu ảnh nằm trong khối có dấu hiệu sidebar/ads/bài liên quan."""
        depth = 0
        for ancestor in img.parents:
            name = getattr(ancestor, "name", None)
            if not name or name in ("html", "body", "[document]"):
                break
            if depth >= 6:
                break
            depth += 1
            if cls._is_noise_element(ancestor):
                return True
        return False

    @classmethod
    def _is_tiny_thumbnail_url(cls, lower_src: str) -> bool:
        """Thumbnail thường kèm kích thước trong URL (vd _120x90.jpg, 74x50.png)."""
        for match in cls._THUMB_DIMENSIONS_RE.finditer(lower_src):
            width = int(match.group(1))
            height = int(match.group(2))
            if 1 <= width <= 320 and 1 <= height <= 320:
                return True
        return False

    @classmethod
    def _near_body_text(cls, img, minimum_length: int = 60) -> bool:
        """Ảnh đáng tin khi khối chứa nó (trong vòng 3 cấp) có đoạn văn dài."""
        block = img.find_parent(["figure", "td", "div", "section", "article"])
        for _ in range(3):
            if block is None:
                return False
            for p in block.find_all("p", limit=12):
                if len(p.get_text(" ", strip=True)) >= minimum_length:
                    return True
            block = block.find_parent(["figure", "td", "div", "section", "article"])
        return False

    @staticmethod
    def _fetch_rendered_html(url, timeout_ms=20000):
        """Render the page with a real browser for sites that inject the
        article body via JavaScript (requests+BeautifulSoup only sees the
        pre-hydration shell, which yields 0 characters for those sites)."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return None
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
                try:
                    page = browser.new_page(user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                    ))
                    page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                    page.wait_for_timeout(2500)
                    return page.content()
                finally:
                    browser.close()
        except Exception as e:
            print(f"   ⚠️ Không render được trang bằng trình duyệt: {e}")
            return None

    @classmethod
    def _extract_lines(cls, root, minimum_length=20):
        lines = []
        seen = set()
        for node in root.find_all(["h2", "h3", "p"]):
            text = cls._normalize_text(node.get_text(" ", strip=True))
            if len(text) < minimum_length:
                continue
            key = text.casefold()
            if key in seen:
                continue
            seen.add(key)
            lines.append(text)
        return lines

    @staticmethod
    def _split_sections(lines):
        if not lines:
            return {"intro": "", "body": "", "conclusion": ""}
        if len(lines) == 1:
            return {"intro": lines[0], "body": "", "conclusion": ""}
        if len(lines) == 2:
            return {"intro": lines[0], "body": lines[1], "conclusion": ""}
        return {
            "intro": lines[0],
            "body": "\n".join(lines[1:-1]),
            "conclusion": lines[-1],
        }

    @staticmethod
    def _truncate_content(value, maximum):
        value = str(value or "")
        if len(value) <= maximum:
            return value
        # Giữ cả phần mở đầu và kết luận; chỉ lấy đầu bài sẽ dễ mất payoff.
        head_size = int(maximum * 0.72)
        tail_size = maximum - head_size
        return (
            value[:head_size]
            + "\n\n[...NỘI DUNG GIỮA ĐÃ ĐƯỢC RÚT GỌN...]\n\n"
            + value[-tail_size:]
        )

    @staticmethod
    def _extract_article_numeric_id(url: str) -> str:
        match = re.search(r"-(\d{5,12})\.html?(?:$|[?#])", str(url or "").strip(), re.IGNORECASE)
        return match.group(1) if match else ""

    @staticmethod
    def _is_preview_gif_video(video_url: str, video_tag=None) -> bool:
        """Loại bỏ các video thumbnail GIF nhỏ 300x180 (vd `.gif?...&t=video` của VnExpress)."""
        lower_u = str(video_url or "").lower()
        if not lower_u:
            return True
        if ".gif?" in lower_u or lower_u.endswith(".gif") or "t=video" in lower_u:
            return True
        if video_tag is not None:
            cls_str = " ".join(str(c) for c in (video_tag.get("class") or [])).lower()
            if "thumb-gif" in cls_str:
                return True
        return False

    @classmethod
    def _extract_article_video_candidates(cls, soup, article_container, html_text: str, url: str) -> list[dict]:
        """Trích xuất danh sách video chính trong bài báo (ưu tiên video khớp đúng ID bài trên VnExpress).

        Tránh nhầm với video thumbnail GIF 300x180 ở sidebar hoặc video cũ ở mục 'Tình huống tương tự'.
        """
        article_id = cls._extract_article_numeric_id(url)
        candidates: list[dict] = []
        seen_urls: set[str] = set()

        def _add_candidate(
            v_url: str,
            *,
            priority: int,
            width: int = 0,
            height: int = 0,
            duration: float = 0.0,
            orientation: str = "",
            video_tag=None,
        ) -> None:
            clean = str(v_url or "").strip()
            if not clean.startswith("http") or clean in seen_urls:
                return
            if cls._is_preview_gif_video(clean, video_tag=video_tag):
                return
            seen_urls.add(clean)
            candidates.append(
                {
                    "url": clean,
                    "priority": priority,
                    "width": width,
                    "height": height,
                    "duration": duration,
                    "orientation": orientation,
                }
            )

        scope = article_container if article_container is not None else soup

        # 1) Ưu tiên khối embed video chuẩn của VnExpress (.box_embed_video_parent / .embed_video_new)
        for box in scope.select(".box_embed_video_parent, .embed_video_new, [data-vid]"):
            if cls._in_noise_block(box):
                continue
            orig_id = str(box.get("data-articleoriginal") or "").strip()
            try:
                v_w = int(box.get("data-vwidth") or 0)
            except (TypeError, ValueError):
                v_w = 0
            try:
                v_h = int(box.get("data-vheight") or 0)
            except (TypeError, ValueError):
                v_h = 0
            try:
                v_dur = float(box.get("data-duration") or 0.0)
            except (TypeError, ValueError):
                v_dur = 0.0
            orient = str(box.get("data-vorientation") or "").strip().lower()
            # Khớp đúng data-articleoriginal với ID bài viết -> ưu tiên cao nhất (priority=0).
            # Video nhúng liên quan ("Tình huống tương tự") có data-articleoriginal khác -> priority=3.
            if article_id and orig_id:
                prio = 0 if orig_id == article_id else 3
            else:
                prio = 1
            for v in box.find_all("video"):
                for attr in ("src", "data-src"):
                    _add_candidate(
                        v.get(attr),
                        priority=prio,
                        width=v_w,
                        height=v_h,
                        duration=v_dur,
                        orientation=orient,
                        video_tag=v,
                    )
                for s in v.find_all("source"):
                    for attr in ("src", "data-src"):
                        _add_candidate(
                            s.get(attr),
                            priority=prio,
                            width=v_w,
                            height=v_h,
                            duration=v_dur,
                            orientation=orient,
                            video_tag=v,
                        )

        # 2) Quét các thẻ <video> trực tiếp nằm trong khung bài báo
        for v in scope.find_all("video"):
            if cls._in_noise_block(v):
                continue
            for attr in ("src", "data-src"):
                _add_candidate(v.get(attr), priority=2, video_tag=v)
            for s in v.find_all("source"):
                for attr in ("src", "data-src"):
                    _add_candidate(s.get(attr), priority=2, video_tag=v)

        # 3) Fallback: quét <video> toàn trang và regex m3u8/mp4 nếu trong khung bài chưa có
        if not candidates:
            for v in soup.find_all("video"):
                if cls._in_noise_block(v):
                    continue
                for attr in ("src", "data-src"):
                    _add_candidate(v.get(attr), priority=4, video_tag=v)
                for s in v.find_all("source"):
                    for attr in ("src", "data-src"):
                        _add_candidate(s.get(attr), priority=4, video_tag=v)
            m3u8_matches = re.findall(r'https?://[^\s"\'<>\\]+\.m3u8[^\s"\'<>\\]*', html_text)
            mp4_matches = re.findall(r'https?://[^\s"\'<>\\]+\.mp4[^\s"\'<>\\]*', html_text)
            for m in m3u8_matches + mp4_matches:
                _add_candidate(m, priority=5)

        candidates.sort(key=lambda item: item["priority"])
        return candidates

    @staticmethod
    def _probe_video_meta(video_path: str, fallback: dict | None = None) -> dict:
        meta = dict(fallback or {})
        width = int(meta.get("width") or 0)
        height = int(meta.get("height") or 0)
        duration = float(meta.get("duration") or 0.0)
        try:
            import json as _json
            import subprocess
            from shared.core.ffmpeg_utils import ffprobe_command

            res = subprocess.run(
                [
                    *ffprobe_command(),
                    "-v", "error",
                    "-show_entries", "stream=width,height:format=duration",
                    "-of", "json",
                    video_path,
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if res.returncode == 0 and res.stdout.strip():
                info = _json.loads(res.stdout)
                for st in info.get("streams") or []:
                    if int(st.get("width") or 0) > 0 and int(st.get("height") or 0) > 0:
                        width = int(st["width"])
                        height = int(st["height"])
                        break
                fmt_dur = float((info.get("format") or {}).get("duration") or 0.0)
                if fmt_dur > 0:
                    duration = round(fmt_dur, 3)
        except Exception:
            pass
        orientation = meta.get("orientation") or ("landscape" if width > height else ("portrait" if height > width else ""))
        return {
            "width": width,
            "height": height,
            "duration": duration,
            "orientation": orientation,
        }

    @classmethod
    def _clean_article_lines(cls, container, *, article_id: str = ""):
        # Làm sạch trên bản sao để không ảnh hưởng tới việc lấy ảnh/video bên dưới.
        cloned = BeautifulSoup(str(container), "html.parser")
        for tag in cloned.find_all(["script", "style", "noscript", "svg", "nav", "header", "footer", "aside", "form", "button", "iframe"]):
            tag.decompose()
        if article_id:
            # Loại bỏ khối video liên quan cũ ("Tình huống tương tự") của VnExpress để AI không trộn 2 vụ việc khác nhau
            for box in list(cloned.select(".box_embed_video_parent, .embed_video_new")):
                orig_id = str(box.get("data-articleoriginal") or "").strip()
                if orig_id and orig_id != article_id:
                    box.decompose()
        for element in list(cloned.find_all(True)):
            if element.parent and cls._is_noise_element(element):
                element.decompose()
        return cls._extract_lines(cloned)

    def crawl(self, url, save_dir):
        print(f"🕷️ Đang cào bài báo từ: {url}")
        try:
            res = requests.get(url, headers=self.headers, timeout=15)
            res.raise_for_status()
            html_text = res.text
            soup = BeautifulSoup(html_text, "html.parser")

            # Một số trang (vd: dantri.com.vn) render nội dung bài bằng JS, nên
            # HTML tĩnh chỉ là khung rỗng. Thử render bằng trình duyệt thật khi
            # nội dung tĩnh quá mỏng, trước khi trích xuất tiêu đề/nội dung/ảnh.
            probe_text = " ".join(self._extract_lines(soup, minimum_length=20))
            if len(probe_text) < 200:
                print("   ℹ️ Nội dung tĩnh quá mỏng, thử render bằng trình duyệt (trang có thể dùng JavaScript)...")
                rendered_html = self._fetch_rendered_html(url)
                if rendered_html:
                    rendered_soup = BeautifulSoup(rendered_html, "html.parser")
                    rendered_text = " ".join(self._extract_lines(rendered_soup, minimum_length=20))
                    if len(rendered_text) > len(probe_text):
                        html_text = rendered_html
                        soup = rendered_soup
                        print(f"   ✅ Render bằng trình duyệt lấy được nội dung ({len(rendered_text)} ký tự thô).")

            # Giữ lại metadata nguồn để bước viết kịch bản dùng đúng bài đã crawl,
            # thay vì yêu cầu AI tự mở lại URL và có nguy cơ đọc nhầm phiên bản.
            canonical_url = url
            canonical_tag = soup.find("link", rel=lambda value: value and "canonical" in value)
            if canonical_tag and canonical_tag.get("href"):
                canonical_url = urljoin(url, canonical_tag["href"].strip())

            def _meta_content(*names):
                for name in names:
                    tag = soup.find("meta", attrs={"property": name}) or soup.find(
                        "meta", attrs={"name": name}
                    )
                    if tag and tag.get("content"):
                        return tag["content"].strip()
                return ""

            source_name = _meta_content("og:site_name", "application-name")
            author = _meta_content("author", "article:author", "byl")
            category = _meta_content("article:section", "section", "category")
            description = _meta_content("description", "og:description")
            published_at = _meta_content(
                "article:published_time",
                "datePublished",
                "publishdate",
                "pubdate",
            )
            
            # 1. Trích xuất Tiêu đề
            title = _meta_content("og:title")
            if not title and soup.h1:
                title = soup.h1.get_text(" ", strip=True)
            elif not title and soup.title:
                title = soup.title.get_text(" ", strip=True)
                
            # 2. Trích xuất Text Content (bỏ qua các đoạn quá ngắn)
            article_numeric_id = self._extract_article_numeric_id(canonical_url or url)
            raw_lines = self._extract_lines(soup, minimum_length=20)
            raw_content = "\n".join(raw_lines)
            article_container = self._article_container(soup)
            clean_lines = self._clean_article_lines(article_container, article_id=article_numeric_id)
            if len(" ".join(clean_lines)) < 200 and raw_lines:
                clean_lines = raw_lines
            clean_full_content = "\n".join(clean_lines)
            sections = self._split_sections(clean_lines)
            
            # 3. Trích xuất Hình ảnh
            img_urls = []
            
            # Xử lý đặc thù cho Báo Mới (baomoi.com) vì họ giấu ảnh trong script __NEXT_DATA__
            next_data = soup.find('script', id='__NEXT_DATA__')
            if next_data:
                try:
                    import json
                    data = json.loads(next_data.text)
                    images = data.get('props', {}).get('pageProps', {}).get('resp', {}).get('data', {}).get('content', {}).get('images', [])
                    for img_url in images:
                        if img_url and img_url.startswith("http"):
                            img_urls.append(img_url)
                except Exception as e:
                    print(f"   ⚠️ Lỗi phân tích JSON của Báo Mới: {e}")
            
            # Nếu chưa có ảnh (không phải Báo Mới), thì bắt thẻ <img> thường
            if not img_urls:
                # Tìm khu vực chứa nội dung chính của bài viết để tránh lấy nhầm ảnh sidebar, quảng cáo
                article_container = self._article_container(soup)
                whole_page_fallback = article_container is soup

                def _best_url_from_srcset(srcset_val: str) -> str:
                    best_u = ""
                    best_rank = -1.0
                    for part in str(srcset_val or "").split(","):
                        tokens = part.strip().split()
                        if not tokens:
                            continue
                        u = tokens[0].strip()
                        if not u.startswith("http"):
                            continue
                        rank = 1.0
                        if len(tokens) > 1:
                            desc = tokens[1].strip().lower()
                            try:
                                if desc.endswith("x"):
                                    rank = float(desc[:-1]) * 1000.0
                                elif desc.endswith("w"):
                                    rank = float(desc[:-1])
                            except ValueError:
                                rank = 1.0
                        if rank >= best_rank:
                            best_rank = rank
                            best_u = u
                    return best_u

                def _candidate_img_url(img_tag) -> str:
                    for attr in ("data-original", "data-src", "data-lazy-src", "src"):
                        val = str(img_tag.get(attr) or "").strip()
                        if val.startswith("http"):
                            return val
                    for attr in ("data-srcset", "srcset"):
                        u = _best_url_from_srcset(img_tag.get(attr) or "")
                        if u:
                            return u
                    # VnExpress và nhiều báo hiện đại đặt URL ảnh thật trong <picture><source data-srcset="...">
                    parent = getattr(img_tag, "parent", None)
                    if parent is not None and getattr(parent, "name", "") == "picture":
                        for source_tag in parent.find_all("source"):
                            for attr in ("data-srcset", "srcset", "data-src", "src"):
                                val = str(source_tag.get(attr) or "").strip()
                                u = _best_url_from_srcset(val) if "srcset" in attr else (val if val.startswith("http") else "")
                                if u:
                                    return u
                    return ""

                # Bắt cả src, data-src, data-original, data-srcset và <picture><source> (VnExpress, Dân Trí, 24h...)
                for img in article_container.find_all("img"):
                    src = _candidate_img_url(img)
                    if not src or not src.startswith("http"):
                        continue
                    lower_src = src.lower()
                    # Loại bỏ ảnh logo/icon/banner quảng cáo và thumbnail có
                    # kích thước bé in ngay trong URL (vd _120x90.jpg, 74x50.png)
                    if any(x in lower_src for x in self._JUNK_IMAGE_URL_PATTERNS):
                        continue
                    if self._is_tiny_thumbnail_url(lower_src):
                        continue
                    # Bỏ qua ảnh nằm trong khối sidebar/ads/bài liên quan
                    if self._in_noise_block(img):
                        continue
                    if whole_page_fallback and not self._near_body_text(img):
                        # Không định vị được khung bài viết: chỉ nhận ảnh đứng
                        # cạnh đoạn văn dài, tránh banner/thumb "tin nổi bật"
                        # xuất hiện y nguyên ở mọi trang của site.
                        continue
                    img_urls.append(src)

                # Nếu vẫn còn < 2 ảnh (vd bài video/ngắn trên VnExpress), bổ sung ảnh đại diện og:image của chính bài báo
                if len(img_urls) < 2:
                    og_img = _meta_content("og:image", "twitter:image")
                    if (
                        og_img
                        and og_img.startswith("http")
                        and not any(x in og_img.lower() for x in self._JUNK_IMAGE_URL_PATTERNS)
                        and not self._is_tiny_thumbnail_url(og_img.lower())
                        and og_img not in img_urls
                    ):
                        img_urls.append(og_img)
            
            # Xóa trùng lặp và chỉ lấy tối đa 5-7 ảnh đầu tiên của bài báo
            img_urls = list(dict.fromkeys(img_urls))[:7]
            
            # --- EXTRACT VIDEOS ---
            # Ưu tiên video chính nằm trong bài (khớp data-articleoriginal trên VnExpress),
            # loại bỏ thumbnail GIF 300x180 và video liên quan cũ ở cuối bài.
            video_candidates = self._extract_article_video_candidates(
                soup, article_container, html_text, canonical_url or url
            )[:1]
            
            # 4. Tải ảnh và video về thư mục
            downloaded_images = []
            image_assets = []
            downloaded_videos = []
            video_assets = []
            os.makedirs(save_dir, exist_ok=True)
            
            for idx, img_url in enumerate(img_urls):
                try:
                    img_res = requests.get(img_url, headers=self.headers, timeout=10)
                    if img_res.status_code == 200:
                        img_path = os.path.join(save_dir, f"img_{idx + 1}.jpg")
                        with open(img_path, "wb") as f:
                            f.write(img_res.content)
                        downloaded_images.append(img_path)
                        image_assets.append({
                            "path": img_path,
                            "asset_url": img_url,
                            "source_url": canonical_url,
                            "source_name": source_name,
                            "alt": "",
                            "grounding_text": "",
                            "rights_status": "unknown",
                        })
                except Exception as e:
                    print(f"   ⚠️ Lỗi tải ảnh {idx}: {e}")
                    
            if video_candidates:
                import subprocess
                from urllib.parse import urlparse
                ffmpeg_binary = _resolve_ffmpeg_binary()
                if ffmpeg_binary != "ffmpeg":
                    print(f"   ℹ️ Sử dụng FFmpeg: {ffmpeg_binary}")
                for idx, v_cand in enumerate(video_candidates):
                    v_url = v_cand["url"]
                    v_path = os.path.join(save_dir, f"video_{idx + 1}.mp4")
                    print(f"   🎥 Phát hiện video chính trong bài báo, đang tải: {v_url[:90]}...")
                    downloaded = False
                    
                    # Lấy domain gốc để làm referer
                    parsed = urlparse(url)
                    referer = f"{parsed.scheme}://{parsed.netloc}/"
                    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                    
                    # Ưu tiên 1: Dùng ffmpeg với user-agent + referer (xử lý HLS/m3u8 của VnExpress rất tốt)
                    try:
                        cmd = [ffmpeg_binary, "-y", "-user_agent", ua, "-referer", referer, "-i", v_url, "-c", "copy", "-bsf:a", "aac_adtstoasc", v_path]
                        res_ff = subprocess.run(cmd, capture_output=True, timeout=120)
                        if res_ff.returncode == 0 and os.path.exists(v_path) and os.path.getsize(v_path) > 10000:
                            downloaded_videos.append(v_path)
                            print("   ✅ Tải video bài báo thành công!")
                            downloaded = True
                    except Exception as e:
                        print(f"   ⚠️ ffmpeg copy thất bại: {e}")
                    
                    # Fallback 2: Dùng yt-dlp
                    if not downloaded:
                        try:
                            cmd_yt = ["yt-dlp", "-f", "best[height<=720]", "--no-warnings", "-o", v_path, v_url]
                            res_yt = subprocess.run(cmd_yt, capture_output=True, text=True, timeout=120)
                            if res_yt.returncode == 0 and os.path.exists(v_path) and os.path.getsize(v_path) > 10000:
                                downloaded_videos.append(v_path)
                                print("   ✅ Tải video bài báo thành công (yt-dlp)!")
                                downloaded = True
                        except Exception as e:
                            print(f"   ⚠️ yt-dlp thất bại: {e}")
                    
                    # Fallback 3: Re-encode
                    if not downloaded:
                        try:
                            cmd2 = [ffmpeg_binary, "-y", "-user_agent", ua, "-referer", referer, "-i", v_url, "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-c:a", "aac", v_path]
                            res_ff2 = subprocess.run(cmd2, capture_output=True, timeout=180)
                            if res_ff2.returncode == 0 and os.path.exists(v_path) and os.path.getsize(v_path) > 10000:
                                downloaded_videos.append(v_path)
                                print("   ✅ Tải video bài báo thành công (re-encode)!")
                                downloaded = True
                        except Exception as e:
                            print(f"   ⚠️ ffmpeg re-encode thất bại: {e}")

                    if downloaded:
                        v_meta = self._probe_video_meta(v_path, fallback=v_cand)
                        video_assets.append({
                            "path": v_path,
                            "asset_url": v_url,
                            "source_url": canonical_url,
                            "source_name": source_name or "VnExpress",
                            "width": v_meta["width"],
                            "height": v_meta["height"],
                            "duration_seconds": v_meta["duration"],
                            "orientation": v_meta["orientation"],
                            "is_primary_article_video": True,
                            "rights_status": "editorial_video",
                        })
                    
            # Nội dung này được truyền trực tiếp cho AI. Giới hạn để prompt ổn định,
            # đồng thời giữ cả phần mở đầu và kết luận/payoff của bài.
            source_content = self._truncate_content(
                clean_full_content,
                self.MAX_CLEAN_CONTENT_CHARS,
            )
            content_hash = hashlib.sha256(
                clean_full_content.encode("utf-8")
            ).hexdigest() if clean_full_content else ""
            print(f"✅ Đã cào xong: Tiêu đề + {len(source_content)} ký tự sạch / {len(raw_content)} ký tự thô + {len(downloaded_images)} ảnh + {len(downloaded_videos)} video.")
            return {
                "title": title,
                "description": description,
                "author": author,
                "category": category,
                "content": source_content,
                "raw_content": raw_content,
                "clean_content": source_content,
                "clean_content_full": clean_full_content,
                "content_sections": sections,
                "content_hash": content_hash,
                "content_truncated": len(clean_full_content) > len(source_content),
                "source_url": canonical_url,
                "source_name": source_name,
                "published_at": published_at,
                "images": downloaded_images,
                "image_assets": image_assets,
                "videos": downloaded_videos,
                "video_assets": video_assets,
            }
            
        except Exception as e:
            print(f"❌ Lỗi khi cào bài báo: {e}")
            return None

# Test thử nếu chạy file này trực tiếp
if __name__ == "__main__":
    crawler = ArticleCrawler()
    test_dir = os.path.join(os.path.dirname(__file__), "test_article_images")
    res = crawler.crawl("https://kenh14.vn/can-canh-hien-truong-vu-chay-lon-tai-xuong-go-o-ha-noi-cot-khoi-den-boc-cao-hang-chuc-met-20240312080512345.chn", test_dir)
    if res:
        print("Tiêu đề:", res["title"])
        print("Số lượng ảnh:", len(res["images"]))
