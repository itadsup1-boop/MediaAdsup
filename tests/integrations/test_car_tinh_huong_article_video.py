"""Unit & FFmpeg integration tests for VnExpress Ôtô - Tình huống video article pipeline (gbn.car.24h)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from bs4 import BeautifulSoup

from apps.creator_article.article_crawler import ArticleCrawler
from apps.creator_article.category_crawler import CategoryCrawler
from apps.creator_article.final_video import apply_real_timeline
from apps.creator_article.media_planner import plan_media_for_job
from apps.creator_article.video_renderer import (
    build_render_plan,
    load_content_safe_zone,
    probe_video,
    render_segment_files,
)


SAMPLE_TINH_HUONG_CATEGORY_HTML = """
<div class="layout-xe-2025__left">
  <div class="list-stream" data-campaign="Stream">
    <div class="item-new">
      <article class="article-new">
        <div class="article-thumb">
          <a data-medium="Item-5" href="https://vnexpress.net/lai-oto-dam-nguoi-di-xe-may-o-vong-xoay-ai-sai-5160017.html" title="Lái ôtô đâm người đi xe máy ở vòng xoay - ai sai?">
            <video class="lazy thumb-gif" src="https://i1-vnexpress.vnecdn.net/2026/12/25/test.gif?w=300&amp;h=180&amp;t=video"></video>
          </a>
        </div>
        <div class="article-content">
          <h3 class="title-news">
            <a data-medium="Item-5" href="https://vnexpress.net/lai-oto-dam-nguoi-di-xe-may-o-vong-xoay-ai-sai-5160017.html">Lái ôtô đâm người đi xe máy ở vòng xoay - ai sai?</a>
          </h3>
          <p class="description">
            <a data-medium="Item-5" href="https://vnexpress.net/lai-oto-dam-nguoi-di-xe-may-o-vong-xoay-ai-sai-5160017.html">
              <span class="location-stamp">TP HCM</span>Lái xe ôtô đi thẳng qua gần hết vòng xoay thì xe máy phóng ngang cắt mặt.
            </a>
          </p>
          <ul class="sub">
            <li>
              <h3 class="title">
                <a data-medium="Item-5_rel-5072053" href="https://vnexpress.net/oto-dam-bay-nguoi-di-xe-may-tai-vong-xuyen-ai-sai-5072052.html">Ôtô đâm bay người đi xe máy tại vòng xuyến - ai sai?</a>
              </h3>
            </li>
          </ul>
        </div>
      </article>
    </div>

    <div class="item-new eclick_ad_holder">
      <article class="article-new zone-ads">
        <h3 class="title-news"><a href="https://t.eclick.vn/web_click_t?link=https://example.com/ad-1234567890.html">Quảng cáo nhà mẫu</a></h3>
      </article>
    </div>

    <div class="item-new">
      <article class="article-new">
        <div class="article-thumb">
          <a data-medium="Item-6" href="https://vnexpress.net/oto-con-tra-gia-vi-nhap-lan-au-5157904.html" title="Ôtô con trả giá vì nhập làn ẩu">
            <video class="lazy thumb-gif" src="https://i1-vnexpress.vnecdn.net/2026/12/19/test2.gif?w=300&amp;h=180&amp;t=video"></video>
          </a>
        </div>
        <div class="article-content">
          <h3 class="title-news">
            <a data-medium="Item-6" href="https://vnexpress.net/oto-con-tra-gia-vi-nhap-lan-au-5157904.html">Ôtô con trả giá vì nhập làn ẩu</a>
          </h3>
          <p class="description">
            <a data-medium="Item-6" href="https://vnexpress.net/oto-con-tra-gia-vi-nhap-lan-au-5157904.html">
              <span class="location-stamp">Hà Nội</span>Ôtô con bị xe tải quẹt trúng phần đầu khi từ đường nhánh nhập vào đường chính.
            </a>
          </p>
        </div>
      </article>
      <ul class="article-no-thumb">
        <li><h3 class="title"><a data-medium="Item-6_rel-1" href="https://vnexpress.net/pha-nhap-lan-mac-ke-mang-song-5143250.html">Bài liên quan cũ</a></h3></li>
      </ul>
    </div>
  </div>
</div>
"""


SAMPLE_TINH_HUONG_ARTICLE_HTML = """
<html>
<body>
  <div class="sidebar">
    <video class="lazy thumb-gif" src="https://i1-vnexpress.vnecdn.net/2026/12/25/thumb.gif?w=300&amp;h=180&amp;t=video"></video>
  </div>
  <article class="fck_detail">
    <p>Tình huống giao thông: Trời tối, xe ôtô gắn camera hành trình đi qua vòng xoay thì xe máy cắt mặt đột ngột.</p>
    <div id="video_parent_448371" class="box_embed_video_parent embed_video_new" data-articleoriginal="5085733" data-vwidth="1280" data-vheight="720" data-duration="14" data-vorientation="landscape">
      <video id="media-video-448371" src="https://d1.vnecdn.net/vnexpress/video/2026/06/15/old-related/vne/master.m3u8"></video>
    </div>
    <div id="video_parent_461481" class="box_embed_video_parent embed_video_new" data-articleoriginal="5160017" data-vwidth="1704" data-vheight="956" data-duration="19" data-vorientation="landscape">
      <video id="media-video-461481" src="https://d1.vnecdn.net/vnexpress/video/2026/12/25/main-article-clip/vne/master.m3u8"></video>
    </div>
    <p>Kỹ năng lái xe: Cần giảm tốc độ và quan sát kỹ hai bên trước khi băng qua giao lộ đông phương tiện.</p>
  </article>
</body>
</html>
"""


class TestCarTinhHuongArticleVideo(unittest.TestCase):
    def test_category_crawler_skips_ads_and_related_sublinks_and_detects_video_thumbs(self) -> None:
        fake_resp = SimpleNamespace(
            text=SAMPLE_TINH_HUONG_CATEGORY_HTML,
            raise_for_status=lambda: None,
        )
        crawler = CategoryCrawler()
        with patch("apps.creator_article.category_crawler.requests.get", return_value=fake_resp):
            cands = crawler.get_latest_article_candidates(
                "https://vnexpress.net/oto-xe-may/dien-dan/tinh-huong",
                max_links=10,
            )

        urls = [c["url"] for c in cands]
        self.assertEqual(
            urls,
            [
                "https://vnexpress.net/lai-oto-dam-nguoi-di-xe-may-o-vong-xoay-ai-sai-5160017.html",
                "https://vnexpress.net/oto-con-tra-gia-vi-nhap-lan-au-5157904.html",
            ],
        )
        for cand in cands:
            self.assertTrue(cand["has_video"])
            self.assertTrue(cand["has_image"])
            self.assertNotIn("Ôtô đâm bay", cand["description"])

    def test_article_crawler_prioritizes_primary_article_video_over_related_and_gif_thumbs(self) -> None:
        soup = BeautifulSoup(SAMPLE_TINH_HUONG_ARTICLE_HTML, "html.parser")
        container = ArticleCrawler._article_container(soup)
        cands = ArticleCrawler._extract_article_video_candidates(
            soup,
            container,
            SAMPLE_TINH_HUONG_ARTICLE_HTML,
            "https://vnexpress.net/lai-oto-dam-nguoi-di-xe-may-o-vong-xoay-ai-sai-5160017.html",
        )
        self.assertGreaterEqual(len(cands), 1)
        # Video matching data-articleoriginal="5160017" MUST rank first (priority 0), NOT old video 5085733!
        self.assertIn("main-article-clip/vne/master.m3u8", cands[0]["url"])
        self.assertEqual(cands[0]["width"], 1704)
        self.assertEqual(cands[0]["height"], 956)
        self.assertEqual(cands[0]["duration"], 19.0)
        # Preview .gif?t=video must NEVER appear
        self.assertFalse(any(".gif" in c["url"] for c in cands))

    def test_media_planner_and_video_renderer_use_article_situation_video_continuously(self) -> None:
        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg không có trong PATH")

        with tempfile.TemporaryDirectory() as tmpdir:
            src_mp4 = os.path.join(tmpdir, "dashcam_source.mp4")
            # Tạo video tình huống ngang 16:9 dài 6 giây (1280x720)
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi",
                    "-i", "testsrc2=size=1280x720:rate=30:duration=6",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    src_mp4,
                ],
                check=True,
                capture_output=True,
            )

            jobs_dir = os.path.join(tmpdir, "jobs")
            job_id = "prod_a1b2c3d4e5f6"
            job_dir = os.path.join(jobs_dir, job_id)
            os.makedirs(job_dir, exist_ok=True)
            storyboard = {
                "title_tiktok": "Ôtô con trả giá vì nhập làn ẩu tại Hà Nội",
                "hook": "Nhập làn kiểu này tài xế nào né cho kịp?",
                "script_voice": "Chiếc ôtô con lao từ đường nhánh ra rồi bị xe tải quẹt trúng phần đầu.",
                "beats": [
                    {
                        "beat_number": 1,
                        "role": "hook",
                        "start_sec": 0.0,
                        "end_sec": 2.5,
                        "visual_query": "ô tô con nhập làn bị xe tải quẹt ở Hà Nội",
                        "on_screen_text": "Nhập làn ẩu",
                    },
                    {
                        "beat_number": 2,
                        "role": "development",
                        "start_sec": 2.5,
                        "end_sec": 5.5,
                        "visual_query": "camera hành trình ghi lại khoảnh khắc va chạm",
                        "on_screen_text": "Khoảnh khắc va chạm",
                    },
                    {
                        "beat_number": 3,
                        "role": "payoff",
                        "start_sec": 5.5,
                        "end_sec": 8.0,
                        "visual_query": "người lái xe cần quan sát gương khi nhập làn",
                        "on_screen_text": "Bài học lái xe",
                    },
                ],
            }
            Path(job_dir, "meta.json").write_text(
                json.dumps({"job_id": job_id, "channel_id": "gbn.car.24h"}, ensure_ascii=False),
                encoding="utf-8",
            )
            Path(job_dir, "storyboard.json").write_text(
                json.dumps(storyboard, ensure_ascii=False), encoding="utf-8"
            )
            Path(job_dir, "source.json").write_text(
                json.dumps(
                    {
                        "source_url": "https://vnexpress.net/oto-con-tra-gia-vi-nhap-lan-au-5157904.html",
                        "source_name": "VnExpress",
                        "title": storyboard["title_tiktok"],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            # Plan media WITH article_video_assets and NO Pexels key -> must succeed using the real article video!
            plan_res = plan_media_for_job(
                job_id,
                jobs_dir=jobs_dir,
                api_key="",
                article_video_assets=[
                    {
                        "path": src_mp4,
                        "asset_url": "https://d1.vnecdn.net/vnexpress/video/demo/master.m3u8",
                        "source_url": "https://vnexpress.net/oto-con-tra-gia-vi-nhap-lan-au-5157904.html",
                        "source_name": "VnExpress",
                        "width": 1280,
                        "height": 720,
                        "duration_seconds": 6.0,
                    }
                ],
            )
            plan = plan_res["plan"]
            manifest = plan_res["manifest"]
            self.assertEqual(plan["job_status"], "ready")
            self.assertFalse(plan["requires_media_action"])
            self.assertEqual(len(manifest), 1)
            self.assertEqual(manifest[0]["provider"], "article_source")
            self.assertEqual(manifest[0]["media_type"], "video")
            self.assertEqual(manifest[0]["rights_status"], "editorial_video")
            self.assertEqual(manifest[0]["crop_mode"], "fit_blur_bg")

            # Build render plan (with strict visual + provenance gates!)
            safe = load_content_safe_zone()
            render_plan = build_render_plan(
                storyboard,
                plan,
                manifest,
                job_dir=job_dir,
                safe=safe,
                enforce_media_required=True,
                validate_schema=True,
            )
            segments = render_plan["segments"]
            self.assertEqual(len(segments), 3)
            for seg in segments:
                self.assertEqual(seg["visual"]["type"], "video")
                # Even beat 3 mentioning "người lái xe" MUST keep fit_blur_bg for 16:9 dashcam!
                self.assertEqual(seg["visual_plan"]["crop_mode"], "fit_blur_bg")

            # Simulate real audio timeline exceeding 6s clip length -> continuous trim_start + safe loop!
            fake_timeline = SimpleNamespace(
                segments=[
                    SimpleNamespace(start=0.0, duration=2.5, transition="cut"),
                    SimpleNamespace(start=2.5, duration=3.0, transition="cut"),
                    SimpleNamespace(start=5.5, duration=2.5, transition="cut"),
                ]
            )
            apply_real_timeline(segments, fake_timeline)
            self.assertEqual(segments[0]["visual"]["trim_start"], 0.0)
            self.assertEqual(segments[1]["visual"]["trim_start"], 2.5)
            # 5.5s on a 6.0s source clip with 2.5s beat -> wraps seamlessly via -stream_loop -1!
            self.assertEqual(segments[2]["visual"]["trim_start"], 5.5)

            render_dir = os.path.join(job_dir, "render")
            os.makedirs(render_dir, exist_ok=True)
            seg_paths = render_segment_files(segments, render_dir=render_dir, safe=safe)
            self.assertEqual(len(seg_paths), 3)
            for seg_path, expected_dur in zip(seg_paths, (2.5, 3.0, 2.5)):
                self.assertTrue(os.path.isfile(seg_path))
                info = probe_video(seg_path)
                self.assertEqual(info["width"], 1080)
                self.assertEqual(info["height"], 1920)
                self.assertAlmostEqual(float(info["duration"]), expected_dur, delta=0.35)

    def test_domestic_scope_allows_traffic_situation_footnotes_and_still_blocks_real_oos(self) -> None:
        from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope

        # 3 exact real VnExpress Tình huống articles whose body appends 1 rule/fine footnote sentence
        allow_cases = [
            {
                "title": "'Hung thần' xe tải đe dọa loạt phương tiện khi đường hẹp",
                "description": "Lâm Đồng Lấn làn vượt ẩu, xe tải phanh cháy đường để tránh một xe tải khác.",
                "body": (
                    "Tình huống giao thông: Xe tải vượt ẩu rồi phanh gấp trên Quốc lộ 20. "
                    "Nghị định 168/2024, lỗi vượt sai quy định đối với ôtô phạt tiền 10-14 triệu đồng "
                    "và trừ 10 điểm trên giấy phép lái xe."
                ),
                "url": "https://vnexpress.net/hung-than-xe-tai-de-doa-loat-phuong-tien-khi-duong-hep-5153988.html",
            },
            {
                "title": "Lái ôtô đâm người đi xe máy ở vòng xoay - ai sai?",
                "description": "TP HCM Lái xe ôtô đi thẳng qua gần hết vòng xoay thì xe máy cắt mặt.",
                "body": (
                    "Tình huống giao thông: Xe có gắn camera hành trình đi qua vòng xuyến. "
                    "Theo quy định của luật giao thông Việt Nam, quy tắc nhường đường tại vòng xuyến là "
                    "nhường cho xe đi tới từ bên trái."
                ),
                "url": "https://vnexpress.net/lai-oto-dam-nguoi-di-xe-may-o-vong-xoay-ai-sai-5160017.html",
            },
            {
                "title": "Hai người đi xe máy bị xe tải húc khi qua ngã tư - ai sai?",
                "description": "Ninh Bình Xe máy chở hai người chuyển hướng giữa giao lộ cùng lúc xe tải đi tới.",
                "body": (
                    "Tình huống giao thông: Hai xe va chạm giữa ngã tư. Người gây tai nạn khiến hai người "
                    "bị thương sẽ bị xử phạt 21 triệu đồng, trừ 10 điểm giấy phép lái xe. Ngoài ra phải "
                    "chịu trách nhiệm bồi thường thiệt hại về mặt dân sự."
                ),
                "url": "https://vnexpress.net/hai-nguoi-di-xe-may-bi-xe-tai-huc-khi-qua-nga-tu-ai-sai-5159360.html",
            },
        ]
        for case in allow_cases:
            with self.subTest(allow=case["title"]):
                dec = evaluate_domestic_life_scope(
                    channel_id="gbn.car.24h",
                    title=case["title"],
                    description=case["description"],
                    body=case["body"],
                    url=case["url"],
                    source_type="article",
                    stage="pre_render",
                )
                self.assertEqual(dec.decision, "ALLOW", msg=dec.to_dict())
                self.assertTrue(dec.passed)

        # Real policy / CSGT / crime articles on traffic MUST still be REJECTED!
        reject_cases = [
            {
                "title": "Mức phạt mới theo Nghị định 168 khi lái xe vượt đèn đỏ",
                "description": "Mức phạt tăng gấp nhiều lần từ năm nay.",
                "body": "Tình huống giao thông thường gặp tại Hà Nội.",
            },
            {
                "title": "Lái ôtô đâm người đi xe máy ở vòng xoay",
                "description": "TP HCM vụ việc xảy ra tối 23/12.",
                "body": "Công an đã khởi tố vụ án, bắt tạm giam tài xế để điều tra.",
            },
            {
                "title": "Xe tải lấn làn vượt ẩu trên đường hẹp",
                "description": "Lâm Đồng vụ việc gây xôn xao.",
                "body": "Cục CSGT đã triệu tập tài xế và chỉ đạo xử lý nghiêm theo chỉ thị của Bộ Công an.",
            },
        ]
        for case in reject_cases:
            with self.subTest(reject=case["title"]):
                dec = evaluate_domestic_life_scope(
                    channel_id="gbn.car.24h",
                    title=case["title"],
                    description=case["description"],
                    body=case["body"],
                    url="https://vnexpress.net/demo-5999999.html",
                    source_type="article",
                    stage="pre_render",
                )
                self.assertEqual(dec.decision, "REJECT", msg=dec.to_dict())
                self.assertFalse(dec.passed)

    def test_select_category_candidates_backfills_unprocessed_articles_below_last_article_url(self) -> None:
        from apps.creator_article.pipeline.crawl_stage import select_category_candidates

        fake_candidates = [
            {
                "url": "https://vnexpress.net/nguoi-di-xe-may-truot-nhu-bay-vao-oto-quay-dau-5160854.html",
                "title": "Người đi xe máy trượt như bay vào ôtô quay đầu",
                "description": "TP HCM tình huống giao thông trên đường trơn.",
                "has_video": True,
                "has_image": True,
            },
            {
                "url": "https://vnexpress.net/vuot-nhanh-phanh-gap-xe-may-nga-vao-dau-oto-5160821.html",
                "title": "Vượt nhanh phanh gấp, xe máy ngã vào đầu ôtô",
                "description": "Hà Nội camera hành trình ghi lại tình huống xe máy phanh gấp.",
                "has_video": True,
                "has_image": True,
            },
            {
                "url": "https://vnexpress.net/xe-may-vuot-au-dam-nga-nguoi-sang-duong-5160172.html",
                "title": "Xe máy vượt ẩu đâm ngã người sang đường",
                "description": "Đà Nẵng người đi bộ bất ngờ bị xe máy va chạm khi băng qua đường.",
                "has_video": True,
                "has_image": True,
            },
        ]

        class _FakeCatCrawler:
            def get_latest_article_candidates(self, _url, max_links=25):
                return list(fake_candidates)

        processed = {fake_candidates[0]["url"]}
        with (
            patch(
                "apps.creator_article.pipeline.crawl_stage.check_duplicate_story",
                return_value=SimpleNamespace(is_duplicate=False, reason="", matched_title="", matched_url="", similarity=0.0),
            ),
            patch(
                "apps.creator_article.pipeline.crawl_stage.guard_source_rights",
                return_value=SimpleNamespace(passed=True, errors=[], requires_review=False, warnings=[]),
            ),
        ):
            _batch_urls, _handled, links_to_process = select_category_candidates(
                _FakeCatCrawler(),
                id_tiktok="gbn.car.24h",
                source={
                    "id": 19,
                    "category_url": "https://vnexpress.net/oto-xe-may/dien-dan/tinh-huong",
                    "last_article_url": fake_candidates[0]["url"],
                },
                is_processed_fn=lambda u: u in processed,
                mark_processed_fn=lambda _u: None,
            )

        selected_urls = [c["url"] for c in links_to_process]
        self.assertEqual(len(selected_urls), 2)
        self.assertIn(fake_candidates[1]["url"], selected_urls)
        self.assertIn(fake_candidates[2]["url"], selected_urls)

    def test_source_ranker_accepts_car_video_articles_with_short_xe_oto_tokens(self) -> None:
        from shared.core.learning.source_ranker import score_candidate
        from shared.core.prompt_builder import get_content_profile

        profile = get_content_profile("gbn.car.24h", include_runtime=False)
        cand = {
            "url": "https://vnexpress.net/vuot-nhanh-phanh-gap-xe-may-nga-vao-dau-oto-5160824.html",
            "title": "Vượt nhanh phanh gấp, xe máy ngã vào đầu ôtô",
            "description": "Hà Nội người đi xe máy phanh gấp trên mặt đường trơn trượt.",
            "has_video": True,
            "has_image": True,
        }
        res = score_candidate(cand, profile, source_type="article")
        self.assertNotEqual(res.status, "reject", msg=res.to_dict())
        self.assertGreaterEqual(res.total_score, 55, msg=res.to_dict())


if __name__ == "__main__":
    unittest.main()
