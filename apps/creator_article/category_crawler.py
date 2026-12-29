import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


class CategoryCrawler:
    _AD_CLASS_HINTS = (
        "zone-ads",
        "eclick_ad_holder",
        "ad_frame_protection",
        "adsbyeclick",
        "native-ads",
        "sponsored",
    )

    def __init__(self):
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }

    @classmethod
    def _is_ad_node(cls, node) -> bool:
        if node is None:
            return False
        classes = " ".join(str(c) for c in (node.get("class") or [])).lower()
        el_id = str(node.get("id") or "").lower()
        marker = f"{classes} {el_id}"
        return any(hint in marker for hint in cls._AD_CLASS_HINTS)

    @classmethod
    def _is_related_sublink(cls, a_tag) -> bool:
        medium = str(a_tag.get("data-medium") or "").lower()
        if "_rel-" in medium:
            return True
        for parent in a_tag.parents:
            name = getattr(parent, "name", None)
            if not name or name in ("article", "body", "html", "[document]"):
                break
            if name == "ul":
                p_classes = {str(c).lower() for c in (parent.get("class") or [])}
                if p_classes & {"sub", "article-no-thumb", "list-news-subfolder", "related"}:
                    return True
        return False

    def get_latest_article_candidates(self, category_url: str, max_links=5) -> list:
        """Return article URLs with free listing metadata for pre-AI ranking."""
        print(f"📡 Đang quét danh mục: {category_url}")
        try:
            res = requests.get(category_url, headers=self.headers, timeout=15)
            res.raise_for_status()
            soup = BeautifulSoup(res.text, "html.parser")

            candidates_by_url = {}

            # Ưu tiên tìm trong thẻ <article> (chuẩn báo chí), loại bỏ khối quảng cáo native (eclick/zone-ads)
            raw_containers = soup.find_all("article")
            containers = [
                el
                for el in raw_containers
                if not self._is_ad_node(el) and not self._is_ad_node(el.parent)
            ]
            if not containers:
                # Fallback: tìm các <div> có class phổ biến chứa tin tức
                containers = [
                    el
                    for el in soup.find_all(
                        "div",
                        class_=re.compile(r"article|story|item-news|item-new|post|news-item", re.I),
                    )
                    if not self._is_ad_node(el)
                ]

            # Nếu vẫn không có, quét toàn trang
            elements_to_scan = containers if containers else [soup]

            # Quét tất cả thẻ <a> trong các vùng nội dung đã lọc
            for element in elements_to_scan:
                primary_title_tag = element.select_one("h3.title-news a, h2.title-news a, .title-news a")
                primary_desc_tag = element.select_one("p.description a, p.description")
                card_has_video = bool(element.find("video"))
                card_has_image = bool(element.find("img") or card_has_video)

                for a_tag in element.find_all("a", href=True):
                    if self._is_related_sublink(a_tag):
                        continue
                    href = a_tag["href"]
                    if any(ad_dom in href.lower() for ad_dom in ("eclick.vn", "smartads.tech", "doubleclick")):
                        continue
                    # Chuẩn hóa link tương đối thành tuyệt đối
                    full_url = urljoin(category_url, href)

                    # Cắt bỏ các đoạn đuôi #box_comment hoặc ?tracking
                    if "#" in full_url:
                        full_url = full_url.split("#")[0]
                    if "?" in full_url:
                        full_url = full_url.split("?")[0]

                    # Loại bỏ link không hợp lệ hoặc link ảnh
                    if full_url.endswith((".jpg", ".png", ".webp", ".gif")):
                        continue

                    is_article = False
                    filename = full_url.split("/")[-1]

                    if (".html" in full_url or ".chn" in full_url or ".htm" in full_url) and len(filename) > 15:
                        is_article = True
                        # Loại trừ các link danh mục của 24h, hoặc event/video của Dân trí
                        if re.search(r"-c\d+\.html?$", filename):
                            is_article = False
                        if any(
                            seg in full_url
                            for seg in (
                                "/event/",
                                "/video/",
                                "/tac-gia/",
                                "/dt360/",
                                "/vne-go/",
                                "/photo-story/",
                                "/infographic/",
                            )
                        ):
                            is_article = False

                    # BaoMoi format: bài báo kết thúc bằng -c + số + .epi
                    if ".epi" in full_url and re.search(r"-c\d+\.epi$", full_url):
                        is_article = True

                    if is_article:
                        title = " ".join(a_tag.get_text(" ", strip=True).split())
                        if not title:
                            title = str(a_tag.get("title") or "").strip()
                        if not title and a_tag.find("img"):
                            title = str(a_tag.find("img").get("alt") or "").strip()
                        if (
                            primary_title_tag is not None
                            and urljoin(category_url, primary_title_tag.get("href") or "").split("#")[0].split("?")[0]
                            == full_url
                        ):
                            p_title = " ".join(primary_title_tag.get_text(" ", strip=True).split()) or str(
                                primary_title_tag.get("title") or ""
                            ).strip()
                            if p_title:
                                title = p_title
                        description = ""
                        if primary_desc_tag is not None:
                            desc_href = primary_desc_tag.get("href") if primary_desc_tag.name == "a" else ""
                            desc_url = (
                                urljoin(category_url, desc_href).split("#")[0].split("?")[0]
                                if desc_href
                                else full_url
                            )
                            if desc_url == full_url:
                                description = " ".join(primary_desc_tag.get_text(" ", strip=True).split())[:500]
                        if not description:
                            context_node = a_tag.find_parent(["article", "li", "div"])
                            context_node = context_node or element
                            container_text = " ".join(context_node.get_text(" ", strip=True).split())
                            description = container_text[:500] if container_text != title else ""
                        has_video = bool(a_tag.find("video") or card_has_video)
                        has_image = bool(a_tag.find("img") or card_has_image or has_video)
                        existing = candidates_by_url.get(full_url)
                        if existing:
                            if len(title) > len(existing.get("title", "")):
                                existing["title"] = title
                            if len(description) > len(existing.get("description", "")):
                                existing["description"] = description
                            existing["has_image"] = existing.get("has_image") or has_image
                            existing["has_video"] = existing.get("has_video") or has_video
                            continue
                        candidates_by_url[full_url] = {
                            "url": full_url,
                            "title": title,
                            "description": description,
                            "has_image": has_image,
                            "has_video": has_video,
                            "position": len(candidates_by_url),
                        }

            # Lấy số bài báo mới nhất theo yêu cầu
            return list(candidates_by_url.values())[:max_links]

        except Exception as e:
            print(f"❌ Lỗi quét danh mục {category_url}: {e}")
            return []

    def get_latest_articles(self, category_url: str, max_links=5) -> list:
        """Backward-compatible URL-only API."""
        return [
            item["url"]
            for item in self.get_latest_article_candidates(category_url, max_links)
        ]


if __name__ == "__main__":
    crawler = CategoryCrawler()
    links = crawler.get_latest_articles("https://vnexpress.net/oto-xe-may/dien-dan/tinh-huong")
    for link in links:
        print("Bắt được link:", link)
