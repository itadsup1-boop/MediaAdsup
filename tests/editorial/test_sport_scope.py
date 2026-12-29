import unittest

from shared.core.channels.router import route_vnego_video
from shared.core.editorial.domestic_scope import evaluate_domestic_life_scope, evaluate_final_publish_scope
from shared.core.editorial.prompt_builder import get_content_profile, build_channel_instruction
from shared.core.learning.source_ranker import score_candidate


class InternationalSports(unittest.TestCase):
    def test_eligible_stories(self):
        for title in ["Arsenal ngược dòng đánh bại Liverpool", "Giải tennis tại Mỹ có nhà vô địch mới",
                      "Cầu thủ Việt Nam ghi bàn tại Hà Nội", "Messi ghi bàn ở Mỹ trong trận đấu mới"]:
            for stage in ["pre_download", "pre_render", "hermes_learning"]:
                self.assertTrue(evaluate_domestic_life_scope(title=title, channel_id="adsup_sport", stage=stage).passed, title)
            self.assertTrue(evaluate_final_publish_scope(title=title, channel_id="@adsup_sport").passed, title)

    def test_scope_isolation(self):
        title = "Arsenal ngược dòng hạ Man City ở vòng 30 Premier League"
        for channel in ["Adsupnews", "gbn.car.24h", "tintucthammy24h", ""]:
            self.assertFalse(evaluate_domestic_life_scope(channel_id=channel, title=title).passed)
        self.assertTrue(route_vnego_video(title=title, enabled_channels=["Adsupnews"], use_ai=False)["should_skip"])
        profile = get_content_profile("adsup_sport", include_runtime=False)
        self.assertNotEqual(score_candidate({"title": title, "url": "https://example.com/shorts/1"}, profile, source_type="tiktok").status, "reject")
        self.assertIn("adsup_sport", build_channel_instruction("adsup_sport"))

    def test_other_guards(self):
        for title in ["Cầu thủ tại Mỹ bị khởi tố vì lừa đảo", "Giá ô tô tại Mỹ giảm mạnh",
                      "Đêm chung kết hoa hậu tại Mỹ thu hút khán giả", "bóng đá"]:
            self.assertFalse(evaluate_final_publish_scope(channel_id="adsup_sport", title=title).passed, title)
        self.assertFalse(evaluate_final_publish_scope(
            title="Bóng đá tại Mỹ có nhiều bất ngờ", channel_id="adsup_sport", is_community_source=True
        ).passed)
