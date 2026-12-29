import unittest
from datetime import datetime

from apps.creator_vnego.channel_router import route_tiktok_video, route_vnego_video
from apps.creator_vnego.config import VN_TZ
from apps.creator_vnego.dt360_crawler import _parse_iso_vn, build_dt360_hls_urls
from apps.creator_vnego.vnego_crawler import (
    _pick_best_m3u8,
    _to_hd_m3u8,
    parse_vnego_time_post,
)


class TestVneGoModule(unittest.TestCase):
    def test_parse_time_post_same_day_filter(self):
        now = datetime(2026, 11, 30, 16, 10, tzinfo=VN_TZ)

        _, is_today, age = parse_vnego_time_post("10 phút trước", now=now)
        self.assertTrue(is_today)
        self.assertAlmostEqual(age, 0.17, places=1)

        _, is_today, _ = parse_vnego_time_post("2 giờ trước", now=now)
        self.assertTrue(is_today)

        # 15 giờ trước từ 16:10 là 01:10 hôm nay → vẫn trong ngày
        _, is_today, _ = parse_vnego_time_post("15 giờ trước", now=now)
        self.assertTrue(is_today)

        # 18 giờ trước từ 16:10 là 22:10 hôm qua → KHÔNG phải trong ngày
        _, is_today, _ = parse_vnego_time_post("18 giờ trước", now=now)
        self.assertFalse(is_today)

        _, is_today, _ = parse_vnego_time_post("1 ngày trước", now=now)
        self.assertFalse(is_today)

        _, is_today, _ = parse_vnego_time_post("29/11/2026", now=now)
        self.assertFalse(is_today)

        _, is_today, _ = parse_vnego_time_post("30/11/2026", now=now)
        self.assertTrue(is_today)

    def test_m3u8_slug_matching_and_hd_upgrade(self):
        master = (
            "https://d1.vnecdn.net/vnexpress/video/video/web/mp4/,240p,360p,480p,,/"
            "2026/11/30/nguoi-dan-ong-om-cay-cau-giua-dong-lu-cho-gan-2-gio-de-duoc--1796028210/vne/master.m3u8"
        )
        hd = _to_hd_m3u8(master)
        self.assertEqual(
            hd,
            "https://d1.vnecdn.net/vnexpress/video/video/web/mp4//"
            "2026/11/30/nguoi-dan-ong-om-cay-cau-giua-dong-lu-cho-gan-2-gio-de-duoc--1796028210/index-v1-a1.m3u8",
        )
        thumb = (
            "https://iv1.vnecdn.net/vnexpress/images/web/2026/11/30/"
            "nguoi-dan-ong-om-cay-cau-giua-dong-lu-cho-gan-2-gio-de-duoc--1796028205.jpg"
        )
        picked_hd, picked_master = _pick_best_m3u8(thumb, "", [master])
        self.assertEqual(picked_master, master)
        self.assertEqual(picked_hd, hd)

    def test_channel_router_all_6_channels(self):
        cases = [
            (
                "Để có lương hưu, đóng BHXH tự nguyện hay gửi tiết kiệm lợi hơn?",
                "News Explainer",
                "taichinh24444h",
            ),
            (
                "CLB Hà Nội thắng kịch tính ở V-League nhờ bàn thắng phút bù giờ",
                "Thể thao",
                "adsup_sport",
            ),
            (
                "Đánh giá nhanh SUV điện VinFast giá mới và hệ thống trạm sạc",
                "Công nghệ",
                "gbn.car.24h",
            ),
            (
                "Ca sĩ Mỹ Tâm gây sốt trên thảm đỏ concert cuối năm",
                "Giải trí",
                "showbiz124h",
            ),
            (
                "Cảnh báo biến chứng sau tiêm filler và nâng mũi tại cơ sở thẩm mỹ chui",
                "Đời sống",
                "tintucthammy24h",
            ),
            (
                "Gần hai giờ ôm cây cau giữa dòng lũ chờ cứu hộ",
                "Trong nước",
                "Adsupnews",
            ),
        ]
        for title, cat, expected in cases:
            res = route_vnego_video(title=title, category=cat, use_ai=False)
            self.assertFalse(res["should_skip"], msg=title)
            self.assertEqual(res["channel_id"], expected, msg=f"Failed for: {title} -> {res}")

        skip_res = route_vnego_video(
            title="Quảng cáo mở bán căn hộ ưu đãi độc quyền cuối năm",
            category="Đời sống",
            use_ai=False,
        )
        self.assertTrue(skip_res["should_skip"])

    def test_dt360_hls_urls_iso_and_routing(self):
        hd, master = build_dt360_hls_urls("/vod/2026/12/01/shark-thuy-1796087509602/playlist.m3u8")
        self.assertEqual(
            hd,
            "https://vcdn.dantri.com.vn/vod/2026/12/01/shark-thuy-1796087509602/1080p.m3u8",
        )
        self.assertEqual(
            master,
            "https://vcdn.dantri.com.vn/vod/2026/12/01/shark-thuy-1796087509602/playlist.m3u8",
        )

        dt = _parse_iso_vn("2026-12-01T08:29:52.15")
        self.assertIsNotNone(dt)
        self.assertEqual((dt.year, dt.month, dt.day, dt.hour), (2026, 12, 1, 8))

        dt360_cases = [
            (
                "Người dân miền Trung chung tay hỗ trợ bữa cơm ấm cho học sinh vùng cao",
                "Đời sống",
                "Adsupnews",
            ),
            (
                "Doanh nghiệp bán lẻ tăng tốc mở chuỗi cuối năm",
                "Thương trường",
                "taichinh24444h",
            ),
            (
                "Đội tuyển bóng rổ Việt Nam thắng kịch tính tại giải châu Á",
                "Thể thao",
                "adsup_sport",
            ),
        ]
        for title, cat, expected in dt360_cases:
            res = route_vnego_video(title=title, category=cat, use_ai=False)
            self.assertFalse(res["should_skip"], msg=title)
            self.assertEqual(res["channel_id"], expected, msg=f"DT360 route failed: {title} -> {res}")

        # P0 Domestic Life Scope: court/trial items MUST be rejected globally (never routed to Adsupnews)
        blocked_court = route_vnego_video(
            title="Diện mạo Shark Thủy khi hầu tòa sau 2 năm 8 tháng tạm giam",
            category="Thời sự",
            use_ai=False,
        )
        self.assertTrue(blocked_court["should_skip"])
        self.assertEqual(blocked_court.get("decision"), "REJECT")

    def test_strict_tiktok_and_showbiz_routing_guards(self):
        # P0: Court/trial & foreign events MUST be rejected globally (never rerouted to Adsupnews)
        blocked_cases = [
            (
                "KHÔNG CÒN VẺ NGOÀI BẢNH BAO VÀ QUYỀN LỰC, SHARK THỦY XUẤT HIỆN TẠI TÒA SÁNG NAY #theanh28 #theanh28news",
                "Sáng 1/12, TAND TP Hà Nội mở phiên sơ thẩm xét xử bị cáo Nguyễn Ngọc Thủy Shark Thủy với cáo buộc lừa đảo hơn 8.460 tỷ đồng.",
                "https://www.tiktok.com/@theanh28entertainment",
            ),
            (
                "Shark Thủy ra tòa sau hai năm tám tháng tạm giam #adsupmedia #gbngr",
                "Từng nổi tiếng trên truyền hình, Shark Thủy hầu tòa cùng 28 bị cáo và hơn 10.000 bị hại.",
                "https://www.tiktok.com/@theanh28entertainment",
            ),
            (
                "Những chú chó tỏa sáng trên thảm đỏ liên hoan phim ở Argentina",
                "Hàng chục chú chó được chủ đưa đi sự kiện vui nhộn tại Argentina.",
                "",
            ),
        ]
        for caption, transcript, src_url in blocked_cases:
            blocked_res = route_tiktok_video(
                caption=caption,
                transcript=transcript,
                source_url=src_url,
                default_channel="showbiz124h",
                use_ai=False,
            )
            self.assertTrue(blocked_res["should_skip"], msg=caption)
            self.assertEqual(blocked_res.get("decision"), "REJECT", msg=caption)

        cases = [
            # Giao thông / hạ tầng đời sống → Adsupnews (không vào showbiz124h hay gbn.car.24h)
            (
                "CẦU MAI LĨNH MỚI DẦN HOÀN THIỆN, DỰ KIẾN THÔNG XE MỘT PHẦN VÀO THÁNG 12/2026 #theanh28news",
                "Sau hơn một năm thi công, cầu Mai Lĩnh mới chuẩn bị thông xe giúp giảm ùn tắc giao thông cửa ngõ Hà Nội.",
                "https://www.tiktok.com/@theanh28entertainment",
                "Adsupnews",
            ),
            # Động vật trên thảm đỏ sự kiện trong nước → Adsupnews (không vào showbiz124h)
            (
                "Những chú chó tỏa sáng trên thảm đỏ ngày hội thú cưng ở Đà Lạt",
                "Hàng chục chú chó được chủ đưa đi sự kiện vui nhộn tại Đà Lạt cuối tuần.",
                "",
                "Adsupnews",
            ),
            # Showbiz Việt thật sự (ca sĩ / diễn viên Việt) → showbiz124h
            (
                "HẬU TRƯỜNG PHIM VIỆT GÂY XÚC ĐỘNG #theanh28 #28showbiz",
                "Ca sĩ Mỹ Tâm và dàn diễn viên Việt chia sẻ khoảnh khắc đáng nhớ sau cánh gà đêm nhạc tại Hà Nội.",
                "https://www.tiktok.com/@theanh28.showbiz",
                "showbiz124h",
            ),
            # Kinh tế / Tài chính → taichinh24444h
            (
                "MADAM NGUYỄN THỊ PHƯƠNG THẢO ĐI TỚI ĐÂU, SÀN 'XANH' TỚI ĐÓ: CHUẨN VÍA THẦN TÀI CỦA THỊ TRƯỜNG CHỨNG KHOÁN #theanh28news",
                "Cổ phiếu và thị trường chứng khoán bật tăng mạnh thu hút giới đầu tư.",
                "https://www.tiktok.com/@theanh28entertainment",
                "taichinh24444h",
            ),
            (
                "Giá vàng giảm xuống 13,49 triệu đồng mỗi chỉ sáng nay",
                "Theo bảng giá sáng nay, giá vàng SJC và vàng nhẫn đồng loạt điều chỉnh.",
                "https://www.tiktok.com/@kienthuckinhte28",
                "taichinh24444h",
            ),
            (
                "Bắc Ninh: Chi phí chênh 700 tỷ đồng khiến doanh nghiệp lo lắng",
                "Theo đại diện Hiệp hội doanh nghiệp, mức chênh lệch chi phí đầu tư gây áp lực lớn cho hoạt động kinh doanh.",
                "https://www.tiktok.com/@thongtinkinhte.vn",
                "taichinh24444h",
            ),
            # Thể thao → adsup_sport
            (
                "Cậu bé bình luận trên đồi và bước ra sân bóng đá chuyên nghiệp",
                "Niềm đam mê bóng đá và khoảnh khắc ghi bàn trên sân vận động.",
                "https://www.tiktok.com/@thethao247.vn",
                "adsup_sport",
            ),
        ]
        for caption, transcript, src_url, expected in cases:
            res = route_tiktok_video(
                caption=caption,
                transcript=transcript,
                source_url=src_url,
                default_channel="showbiz124h",
                use_ai=False,
            )
            self.assertFalse(res["should_skip"], msg=caption)
            self.assertEqual(
                res["channel_id"],
                expected,
                msg=f"Failed for '{caption[:50]}': got {res['channel_id']} ({res['reason']}), expected {expected}",
            )

    def test_tuoitre_video_crawler_helpers_and_routing(self):
        from apps.creator_vnego.tuoitre_crawler import (
            build_tuoitre_mp4_url,
            parse_tuoitre_duration,
            parse_tuoitre_video_detail_html,
        )

        self.assertEqual(
            build_tuoitre_mp4_url("tuoitre/471584752817336320/2026/12/2/thuong-tet-123.mp4"),
            "https://cdn2.tuoitre.vn/471584752817336320/2026/12/2/thuong-tet-123.mp4",
        )
        self.assertEqual(build_tuoitre_mp4_url("tuoitre/471584/2026/12/2/anim.gif.mp4"), "")
        self.assertEqual(parse_tuoitre_duration("00:02:38.63"), 159)
        self.assertEqual(parse_tuoitre_duration("PT5M0.200S"), 300)
        self.assertEqual(parse_tuoitre_duration("PT45S"), 45)

        sample_html = """
        <html><head>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "VideoObject",
          "name": "Bộ Nội vụ thông tin về mức thưởng Tết Nguyên đán cao nhất năm 2027",
          "description": "Mức thưởng Tết bình quân đạt 8,91 triệu đồng.",
          "thumbnailUrl": ["https://cdn2.tuoitre.vn/thumb.jpg"],
          "uploadDate": "2026-12-02T14:45+07:00",
          "duration": "PT2M15S",
          "contentUrl": "https://cdn2.tuoitre.vn/471584752817336320/2026/12/2/thuong-tet.mp4"
        }
        </script>
        </head><body></body></html>
        """
        meta = parse_tuoitre_video_detail_html(sample_html)
        self.assertEqual(meta["duration"], 135)
        self.assertEqual(meta["upload_date"], "2026-12-02T14:45+07:00")
        self.assertEqual(
            meta["mp4_url"],
            "https://cdn2.tuoitre.vn/471584752817336320/2026/12/2/thuong-tet.mp4",
        )
        self.assertIn("8,91 triệu đồng", meta["description"])

        r_showbiz = route_vnego_video(
            title="Mỹ Tâm, Tùng Dương và dàn sao diễn bùng nổ trong concert",
            category="Giải trí",
            use_ai=False,
        )
        self.assertEqual(r_showbiz["channel_id"], "showbiz124h")

    def test_vnego_seen_retry_failed_and_checker(self):
        import os
        import tempfile
        from unittest.mock import patch

        from apps.creator_vnego import config as vnego_cfg

        with tempfile.TemporaryDirectory() as tmpdir:
            hist_path = os.path.join(tmpdir, "vnego_history.json")
            with patch.object(vnego_cfg, "HISTORY_PATH", hist_path):
                # 1st transient failure -> still eligible for 1 retry
                vnego_cfg.record_vnego_history(
                    {"vid": "v1", "aid": "a1", "url": "https://vnexpress.net/1.html", "status": "failed"}
                )
                self.assertFalse(vnego_cfg.is_vnego_seen("v1", "a1", "https://vnexpress.net/1.html"))
                self.assertFalse(vnego_cfg.build_vnego_seen_checker()("v1", "a1", "https://vnexpress.net/1.html"))

                # 2nd consecutive failure -> permanently seen (no infinite retry loop)
                vnego_cfg.record_vnego_history(
                    {"vid": "v1", "aid": "a1", "url": "https://vnexpress.net/1.html", "status": "failed"}
                )
                self.assertTrue(vnego_cfg.is_vnego_seen("v1", "a1", "https://vnexpress.net/1.html"))
                self.assertTrue(vnego_cfg.build_vnego_seen_checker()("v1", "a1", "https://vnexpress.net/1.html"))

                # Done row -> seen immediately
                vnego_cfg.record_vnego_history(
                    {"vid": "v2", "aid": "a2", "url": "https://vnexpress.net/2.html", "status": "done"}
                )
                self.assertTrue(vnego_cfg.is_vnego_seen("v2", "a2", "https://vnexpress.net/2.html"))

    def test_crawlers_skip_seen_without_consuming_max_items_and_survive_vnego_step3_pause(self):
        from datetime import datetime
        from types import SimpleNamespace
        from unittest.mock import patch

        from apps.creator_vnego import dt360_crawler, tuoitre_crawler, vnego_crawler

        now_iso = datetime.now(VN_TZ).isoformat()

        # 1) DT360 skips seen items and still collects max_items=1 unseen item
        fake_rows = [
            {
                "id": "101",
                "title": "Bài đã làm",
                "distributionDate": now_iso,
                "localPath": "/dt360/a-101.htm",
                "category": {"id": 1, "name": "Đời sống"},
                "videoInNews": {"id": 901, "streamLocalPath": "/vod/a/playlist.m3u8", "durationInSeconds": 60},
            },
            {
                "id": "102",
                "title": "Bài mới chưa làm",
                "distributionDate": now_iso,
                "localPath": "/dt360/b-102.htm",
                "category": {"id": 1, "name": "Đời sống"},
                "videoInNews": {"id": 902, "streamLocalPath": "/vod/b/playlist.m3u8", "durationInSeconds": 65},
            },
        ]
        fake_resp = SimpleNamespace(status_code=200, json=lambda: fake_rows)
        with patch.object(dt360_crawler.requests, "get", return_value=fake_resp):
            dt_res = dt360_crawler.crawl_dt360_feed(
                only_today=False,
                max_age_days=5,
                max_items=1,
                max_pages=1,
                is_seen_fn=lambda vid, aid, _url: aid == "dt360_101",
            )
        self.assertEqual([x["aid"] for x in dt_res], ["dt360_102"])

        # 2) Tuổi Trẻ skips seen items BEFORE fetching detail metadata
        today_path = datetime.now(VN_TZ).strftime("%Y/%m/%d")
        fake_html = f"""
        <div class="box-category-item">
          <a class="thumb-trailer" data-id="20001" data-trailer="tuoitre/1/{today_path}/old.mp4"
             data-duration="00:01:00" href="/video/old-20001.htm" title="Bài cũ">Bài cũ</a>
        </div>
        <div class="box-category-item">
          <a class="thumb-trailer" data-id="20002" data-trailer="tuoitre/1/{today_path}/new.mp4"
             data-duration="00:01:10" href="/video/new-20002.htm" title="Bài mới">Bài mới</a>
        </div>
        """
        detail_calls: list[str] = []

        class _FakeSession:
            def get(self, url, **_kwargs):
                return SimpleNamespace(status_code=200, text=fake_html)

        def _fake_detail(url, _session):
            detail_calls.append(url)
            return {"upload_date": now_iso, "duration": 70, "description": "Mô tả"}

        with (
            patch.object(tuoitre_crawler.requests, "Session", return_value=_FakeSession()),
            patch.object(tuoitre_crawler, "_fetch_detail_meta", side_effect=_fake_detail),
        ):
            tt_res = tuoitre_crawler.crawl_tuoitre_video_feed(
                only_today=False,
                max_age_days=5,
                max_items=1,
                feeds=[("/video/moi-nhat.htm", "Mới nhất")],
                enrich_detail=True,
                is_seen_fn=lambda vid, aid, _url: vid == "ttv_20001",
            )
        self.assertEqual([x["vid"] for x in tt_res], ["ttv_20002"])
        self.assertEqual(len(detail_calls), 1)

        # 3) VNE-GO survives a 1-step pause at step=3 (new_in_step == 0) and collects cards at step=4
        def _card(idx: int) -> dict:
            return {
                "vid": str(5000 + idx),
                "aid": str(6000 + idx),
                "category": "Đời sống",
                "vcate": "1",
                "duration": 60,
                "ratio": "9:16",
                "is_live": 0,
                "title": f"Video đời sống {idx}",
                "time_post": "2 giờ trước",
                "author": "VNE",
                "url": f"https://vnexpress.net/video-{idx}.html",
                "thumb": "",
            }

        step_batches = [
            [_card(0), _card(1), _card(2), _card(3)],  # step 0
            [_card(4)],  # step 1
            [_card(5)],  # step 2
            [],  # step 3: VNE-GO Swiper pause (previously broke here!)
            [_card(6)],  # step 4: must still be collected!
            [_card(7)],  # step 5: must still be collected!
        ]
        eval_idx = {"i": 0}

        class _FakePage:
            keyboard = SimpleNamespace(press=lambda _k: None)
            mouse = SimpleNamespace(wheel=lambda _x, _y: None)

            def on(self, *_a, **_k):
                pass

            def goto(self, *_a, **_k):
                pass

            def wait_for_timeout(self, *_a, **_k):
                pass

            def evaluate(self, *_a, **_k):
                idx = eval_idx["i"]
                eval_idx["i"] += 1
                # Return cumulative mounted cards up to idx
                out = []
                for b in step_batches[: idx + 1]:
                    out.extend(b)
                return out

        class _FakeCtx:
            def new_page(self):
                return _FakePage()

            def close(self):
                pass

        class _FakeBrowser:
            def new_context(self, **_k):
                return _FakeCtx()

            def close(self):
                pass

        class _FakePW:
            chromium = SimpleNamespace(launch=lambda **_k: _FakeBrowser())

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

        import playwright.sync_api as pw_sync

        with patch.object(pw_sync, "sync_playwright", return_value=_FakePW()):
            vne_res = vnego_crawler.crawl_vnego_feeds(
                categories=["discover"],
                max_scrolls_per_feed=6,
                only_today=False,
                max_age_days=5,
                max_items=20,
                is_seen_fn=lambda vid, _aid, _url: vid == "5000",
            )
        got_vids = {x["vid"] for x in vne_res}
        self.assertNotIn("5000", got_vids)  # skipped seen
        self.assertIn("5006", got_vids)  # survived step 3 pause -> collected step 4!
        self.assertIn("5007", got_vids)  # collected step 5!


if __name__ == "__main__":
    unittest.main()
