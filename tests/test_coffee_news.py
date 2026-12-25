"""咖啡來源被首頁洗出、標籤換行及舊文回退的回歸測試。"""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import coffee_news as c


class CoffeeNewsTests(unittest.TestCase):
    def test_old_or_undated_articles_are_not_extracted(self):
        for raw in ['<article>咖啡優惠</article>', '"datePublished":"2025-10-25T08:00:00+08:00"']:
            with patch.object(c, "_get", return_value=raw.encode()):
                self.assertIsNone(c.article_document("https://www.nownews.com/news/6886284"))
        stamp = (datetime.now(c.TAIPEI) - timedelta(days=2)).isoformat()
        with patch.object(c, "_get", return_value=f'"datePublished":"{stamp}"<article><p>咖啡優惠</p></article>'.encode("utf-8")):
            result = c.article_document("https://www.nownews.com/news/6886284")
        self.assertEqual(result["text"], "咖啡優惠")
        self.assertEqual(result["published"], stamp)

    def test_tag_multiline_and_attribute_order(self):
        page = '''<a aria-label="咖啡優惠 &amp; 買1送1\n"
        class="card" href="https://www.nownews.com/news/6885855\n"><div>圖片</div></a>
        <a href="https://evil.test/news/9999999" aria-label="咖啡優惠">忽略</a>'''
        with patch.object(c, "_get", return_value=page.encode()), patch.object(c, "_refresh_log"):
            rows = c._from_tags()
        self.assertEqual(len(rows), 2)  # 兩個標籤，各一筆；合併時才去重。
        self.assertEqual(rows[0]["url"], "https://www.nownews.com/news/6885855")
        self.assertEqual(rows[0]["title"], "咖啡優惠 & 買1送1")

    def test_one_broken_tag_does_not_hide_other_tag(self):
        page = b'<a href="https://www.nownews.com/news/6885855" aria-label="coffee">'
        with patch.object(c, "_get", side_effect=[OSError("offline"), page]), patch.object(c, "_refresh_log") as log:
            self.assertEqual(len(c._from_tags()), 1)
            log.assert_called_once()

    def test_empty_tag_is_logged(self):
        with patch.object(c, "_get", return_value=b"<html>changed</html>"), patch.object(c, "_refresh_log") as log:
            self.assertEqual(c._from_tags(), [])
            self.assertEqual(log.call_count, 2)

    def test_tags_find_news_missing_from_homepages_and_deduplicate(self):
        older = {"title": "咖啡優惠", "url": "https://www.nownews.com/news/6882560"}
        newer = {"title": "全家咖啡買2送2", "url": "https://www.nownews.com/news/6885855"}
        with patch.object(c, "_from_rss", return_value=[]), patch.object(c, "_from_category", return_value=[]), patch.object(c, "_from_tags", return_value=[older, newer, newer]):
            self.assertEqual(c.find_latest(), newer)

    def test_same_article_does_not_spend_api_calls(self):
        previous = {"article": {"url": "https://www.nownews.com/news/6885855"}}
        with patch.object(c, "find_articles", return_value=[previous["article"]]), patch.object(c, "extract") as extract:
            self.assertIs(c.build(previous), previous)
            extract.assert_not_called()

    def test_new_article_updates_but_extraction_failure_keeps_previous(self):
        previous = {"article": {"url": "https://www.nownews.com/news/6882560"}}
        latest = {"title": "咖啡優惠", "url": "https://www.nownews.com/news/6885855"}
        with patch.object(c, "find_articles", return_value=[latest]), patch.object(c, "article_document", return_value={"text": "source", "published": "2026-10-25T08:00:00+08:00"}), patch.object(c, "extract", return_value={"活動期間": "10/23-10/27", "通路": [{"名稱": "全家", "優惠": [{"品項": "拿鐵"}]}]}), patch.object(c, "_refresh_log"):
            result = c.build(previous)
            self.assertEqual(result["article"]["url"], latest["url"])
            self.assertEqual(result["通路"][0]["名稱"], "全家")
            self.assertEqual(len(result["articles"]), 2)
        with patch.object(c, "find_articles", return_value=[latest]), patch.object(c, "article_document", return_value={"text": "source", "published": "2026-10-25T08:00:00+08:00"}), patch.object(c, "extract", return_value=None), patch.object(c, "_refresh_log"):
            self.assertIs(c.build(previous), previous)

    def test_brand_news_and_older_roundup_are_added_without_losing_channels(self):
        previous = {"article": {"url": "https://www.nownews.com/news/6886549"},
                    "通路": [{"名稱": "星巴克", "期間": "10月31日", "優惠": [{"品項": "美式"}]}]}
        older = {"title": "咖啡優惠", "url": "https://www.nownews.com/news/6885855"}
        data = {"通路": [{"名稱": name, "管道": "APP", "期間": "10月31日", "優惠": [{"品項": "拿鐵"}]}
                         for name in ["全家", "7-ELEVEN", "85度C"]]}
        with patch.object(c, "find_articles", return_value=[older]), patch.object(c, "article_document", return_value={"text": "source", "published": "2026-10-25T08:00:00+08:00"}), patch.object(c, "extract", return_value=data), patch.object(c, "_refresh_log"):
            result = c.build(previous)
        self.assertEqual({ch["名稱"] for ch in result["通路"]}, {"星巴克", "85度C", "全家", "7-ELEVEN"})
        self.assertEqual(result["article"], previous["article"])
        with patch.object(c, "find_articles", return_value=[older]), patch.object(c, "extract") as extract:
            self.assertIs(c.build(result), result)
            extract.assert_not_called()

    def test_exact_duplicates_removed_but_different_channels_and_periods_kept(self):
        channel = {"名稱": "全家", "管道": "APP", "期間": "10月31日", "優惠": [{"品項": "拿鐵", "說明": "買1送1"}]}
        sources = [{"article": {"url": f"https://www.nownews.com/news/{n}"}, "通路": [channel]}
                   for n in [6885855, 6886549]]
        sources[0]["通路"] += [dict(channel, 管道="門市"), dict(channel, 期間="11月1日")]
        result = c.merge_articles(sources)
        self.assertEqual(len(result["通路"]), 3)
        self.assertEqual(sum(len(ch["優惠"]) for ch in result["通路"]), 3)
        self.assertEqual(len(sources[1]["通路"][0]["優惠"]), 1)

    def test_convenience_stores_stay_first_when_mixed_article_is_newest(self):
        def source(n, names):
            return {"article": {"url": f"https://www.nownews.com/news/{n}"},
                    "通路": [{"名稱": x, "期間": "12月", "優惠": [{"品項": "拿鐵"}]} for x in names]}
        result = c.merge_articles([
            source(6903521, ["85度C", "星巴克", "麗寶樂園", "麥當勞", "CoCo都可"]),
            source(6900000, ["路易莎咖啡", "全聯福利中心", "美廉社", "OKmart", "萊爾富", "全家便利商店", "7-11"])])
        self.assertEqual([ch["名稱"] for ch in result["通路"]],
                         ["7-ELEVEN", "全家", "萊爾富", "OKmart", "美廉社", "全聯福利中心", "路易莎咖啡",
                          "麥當勞", "CoCo都可", "麗寶樂園", "星巴克", "85度C"])

    def merged(self, *sources):
        """sources 由新到舊；每個是 [(名稱, 管道, 期間, [(品項, 說明, 原價, 優惠價)])]。"""
        arts = [{"article": {"url": f"https://www.nownews.com/news/{6900000 - i}"}, "通路": [
            {"名稱": n, "管道": v, "期間": p, "優惠": [dict(zip(("品項", "說明", "原價", "優惠價"), o)) for o in offers]}
            for n, v, p, offers in chans]} for i, chans in enumerate(sources)]
        return c.merge_articles(arts)["通路"]

    def test_line_gift_belongs_to_711_and_undated_keeps_newest_only(self):
        rows = self.merged([("7-ELEVEN", "LINE禮物", "", [("拿鐵", "買1送1", "85元", "42元")])],
                           [("LINE禮物（7-11電子票券）", "LINE禮物", "", [("拿鐵", "買1送1", "85元", "43元"), ("舊品", "買1送1", "", "")])])
        self.assertEqual([(r["名稱"], [o["優惠價"] for o in r["優惠"]]) for r in rows], [("7-ELEVEN", ["平均每杯42.5元"])])

    def test_dates_are_written_so_expiry_can_be_read(self):
        for raw, want in {"即日起至12/30": "即日起至12月30日", "12/1-2027/1/3": "12月1日-2027年1月3日",
                          "12月20日、25日、26日": "12月20日、12月25日、12月26日", "12月18日至22日": "12月18日至12月22日",
                          "12月": "12月1日至12月31日", "每周一、二": "每周一、二",
                          "11月25日至12月22日（21:00~24:00）": "11月25日至12月22日（21:00~24:00）"}.items():
            self.assertEqual(c.coffee_rules.period_text(raw), want)

    def test_reworded_duplicates_collapse_but_real_differences_stay(self):
        rows = self.merged(
            [("全家", "APP", "12月9日至2027年1月5日", [("美式", "買5送5", "", ""), ("美式", "買10送10", "", "")])],
            [("全家", "", "12月9日至1月5日", [("美式", "買5送5，5折", "45元", "23元"), ("可可", "買1送1", "", "")]),
             ("全家", "門市", "12月1日至12月2日", [("美式", "買5送5", "", "")])])
        self.assertEqual([(r["管道"], [o["說明"] for o in r["優惠"]]) for r in rows],
                         [("APP", ["買5送5", "買10送10", "買1送1"]), ("門市", ["買5送5"])])

    def test_display_shows_amount_paid_and_average(self):
        def show(item, note, orig, price):
            o = c.coffee_rules.show_offer(c.coffee_rules.offer_price(dict(zip(("品項", "說明", "原價", "優惠價"), (item, note, orig, price)))))
            return o["說明"], o["優惠價"]
        for given, want in {
            ("熱特選拿鐵", "買1送1", "80元", "40元"): ("買1送1・共80元 > 2杯", "平均每杯40元"),
            ("大杯拿鐵", "買5送5，5折", "55元", "28元"): ("買5送5・共275元 > 10杯", "平均每杯27.5元"),
            ("特大杯拿鐵", "第2杯10元", "70元", "40元"): ("第2杯10元・共80元 > 2杯", "平均每杯40元"),
            ("特濃美式", "67杯2027元，5.5折（平均每杯約30.3元）", "55元", "2027元"): ("共2,027元 > 67杯", "平均每杯30.3元"),
            ("特濃美式", "39元，7.1折", "55元", "39元"): ("單杯特價", "39元"),
            ("熱鮮露紅茶", "29元", "40元", ""): ("單杯特價", "29元"),
            ("中杯美式", "第2杯28元", "", "28元"): ("第2杯28元", ""),
            ("那堤", "買一送一", "", "70元"): ("買一送一・共140元 > 2杯", "平均每杯70元"),
            ("聖誕餐", "買大送大", "", "799元起"): ("買大送大", "799元起"),
            ("大薯", "買一送一", "", ""): ("買一送一", ""),
            ("霜淇淋", "6元多吃一支", "", ""): ("6元多吃一支", ""),
            ("Let's Tea 40元系列", "買5送5", "40元", "20元"): ("買5送5・共200元 > 10杯", "平均每杯20元"),
            ("壽星門票", "650元（親友799元）", "", "650元"): ("特價（親友799元）", "650元"),
            ("拿鐵", "買1送1", "80元", "55元"): ("買1送1", "平均每杯55元"),
        }.items():
            self.assertEqual(show(*given), want)

    def test_single_day_differs_from_until_and_remaining_days_merge(self):
        rows = self.merged(
            [("85度C", "", "即日起至12月25日", [("蛋糕", "2入359元", "", "359元")]),
             ("全家", "門市", "12月25日、12月26日", [("熱茶", "29元", "40元", "")])],
            [("85度C", "", "12月25日", [("美式", "第2杯半價", "", "56元")]),
             ("全家", "門市", "12月20日、25日、26日", [("熱茶", "29元，7.3折", "40元", "29元")])])
        self.assertEqual([(r["名稱"], r["期間"], len(r["優惠"])) for r in rows],
                         [("全家", "12月25日、12月26日", 1), ("85度C", "即日起至12月25日", 1), ("85度C", "12月25日", 1)])

    def test_bundle_total_becomes_price_per_cup(self):
        price = lambda note, orig, p: c.coffee_rules.offer_price({"品項": "x", "說明": note, "原價": orig, "優惠價": p})["優惠價"]
        self.assertEqual(price("67杯2027元，5.5折", "55元", "2027元"), "30.3元")
        self.assertEqual(price("第二杯30元", "75元", "105元"), "52.5元")
        self.assertEqual(price("2杯99元", "80元", "45元"), "45元")
        self.assertEqual(price("第2杯28元", "", "28元"), "28元")
        self.assertEqual(price("買大送大", "", "799元起"), "799元起")

    def test_one_failure_does_not_drop_other_source(self):
        candidates = [{"url": f"https://www.nownews.com/news/{n}", "title": "咖啡優惠"} for n in [6886549, 6885855]]
        with patch.object(c, "find_articles", return_value=candidates), patch.object(c, "article_document", side_effect=[OSError("offline"), {"text": "source", "published": "2026-10-25T08:00:00+08:00"}]), patch.object(c, "extract", return_value={"通路": [{"名稱": "全家", "優惠": [{"品項": "拿鐵"}]}]}), patch.object(c, "_refresh_log"):
            result = c.build()
        self.assertEqual(len(result["articles"]), 1)
        self.assertEqual(result["article"]["url"], candidates[1]["url"])


if __name__ == "__main__":
    unittest.main()
