#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""咖啡優惠的整理規則：統一店名、日期、價格寫法，並去掉重複優惠。

AI 每篇新聞抽出來的寫法都略有不同（「12/30」與「12月30日」、「買2送2」與「買2送2，5折」），
不統一就會重複顯示、或讓前端認不出結束日而永遠不過期。純函式，不連網。
"""
from __future__ import annotations

import re

ALIASES = [(re.compile(p, re.I), name) for p, name in (
    (r"7-?11|7-?ELEVEN|統一超商|小七", "7-ELEVEN"), (r"^全家(便利商店)?$|FamilyMart", "全家"),
    (r"^萊爾富|Hi-?Life", "萊爾富"), (r"^OK\s*(mart|超商|便利商店)?$", "OKmart"),
    (r"^全聯", "全聯福利中心"), (r"^美廉社", "美廉社"), (r"^路易莎", "路易莎咖啡"),
    (r"^星巴克|Starbucks", "星巴克"), (r"^85\s*(度|°)\s*[CＣ]", "85度C"), (r"^CoCo", "CoCo都可"),
)]
DATE_RE = re.compile(r"(\d{1,2})月(\d{1,2})日")


def store_name(name: str) -> str:
    """同一家店只留一個名字；「LINE禮物（7-11電子票券）」是 7-ELEVEN 的管道，不是店。"""
    name = name.strip()
    return next((std for pattern, std in ALIASES if pattern.search(name)), name)


def period_text(text: str) -> str:
    """日期一律寫成「M月D日」（前端只認這種），省略的月份補齊。"""
    text = (text or "").strip()
    text = re.sub(r"(?<!\d)(?:(20\d\d)/)?(\d{1,2})/(\d{1,2})(?!\d)",
                  lambda m: (f"{m[1]}年" if m[1] else "") + f"{int(m[2])}月{int(m[3])}日", text)
    # 「12月20日、25日、26日」「12月18日至22日」：後面的日子補上月份，否則結束日會認成第一天
    short = re.compile(r"(\d{1,2})(月\d{1,2}日(?:起)?\s*[、,，至到~～\-–]\s*)(\d{1,2}日)")
    while (new := short.sub(r"\1\2\1月\3", text)) != text:
        text = new
    if (m := re.fullmatch(r"(?:20\d\d年)?(\d{1,2})月(?:份)?", text)):
        last = {2: 28, 4: 30, 6: 30, 9: 30, 11: 30}.get(int(m[1]), 31)
        text = f"{m[1]}月1日至{m[1]}月{last}日"
    return text


def period_key(text: str) -> str:
    """比對用：忽略年份與「起／至／止」這類不影響意思的字，保留付款或時段限制。"""
    text = re.sub(r"即日起?|即起", "即", text)   # 「即日起至25日」與「25日當天」不同，要留記號
    return re.sub(r"20\d\d年|限定|截止|（[一二三四五六日]）|[起至止到限~～\-–\s]", "", text)


def _single_days(text: str) -> set:
    """「12月25日、12月26日」這種逐日列舉的日期；有範圍的回空集合。"""
    return set(DATE_RE.findall(text)) if re.fullmatch(r"(\d{1,2}月\d{1,2}日、?)+", text) else set()


def offer_price(offer: dict) -> dict:
    """優惠價統一成「平均一杯多少」，組合總價與兩杯合計都換算。"""
    offer = {k: str(v or "").strip() for k, v in offer.items()}
    note, price = offer.get("說明", ""), offer.get("優惠價", "")
    if (m := re.match(r"(?:單杯價|平均特價|平均單支|單件平均只要)(\d+(?:\.\d+)?元)", price)):
        price = m[1]
    number = lambda s: float(m[1].replace(",", "")) if (m := re.fullmatch(r"([\d,]+(?:\.\d+)?)元", s)) else None
    total, original = number(price), number(offer.get("原價", ""))
    bundle = re.search(r"(?<![第\d])(\d+)\s*[杯支瓶包]\s*([\d,]+)元", note)
    second = re.search(r"第[2二]杯(\d+)元", note)
    if total and bundle and int(bundle[1]) > 1 and float(bundle[2].replace(",", "")) == total:
        price = f"{total / int(bundle[1]):.1f}".removesuffix(".0") + "元"
    elif total and original and second and total == original + int(second[1]):
        price = f"{total / 2:.1f}".removesuffix(".0") + "元"
    offer["優惠價"] = price
    return offer


DRINK_RE = re.compile(r"杯|飲|Tea|美式|拿鐵|咖啡|茶|歐蕾|那堤|可可|摩卡|卡布|星冰樂|星沁爽|奶青|撞奶|濃湯|"
                      r"瑪奇朵|馥芮白|酷繽|冰磚|檸|柳丁|繽球|纖球|戀乳|芋仔|如蕉")
FOOD_RE = re.compile(r"雪糕|威化|餅|甜筒|泡芙|大福|茶葉蛋|葡萄杯|麵包|蛋糕|雞塊|薯|堡|披薩|套餐|熱狗")


def _money(value: float) -> str:
    return f"{value:.1f}".removesuffix(".0") + "元"


def _yuan(text: str) -> float | None:
    m = re.fullmatch(r"([\d,]+(?:\.\d+)?)元", text or "")
    return float(m[1].replace(",", "")) if m else None


def show_offer(offer: dict) -> dict:
    """顯示用寫法：說明寫「實際要付多少、拿幾杯」，優惠價寫「平均每杯」；買一杯就有的特價不寫平均。

    只在算得出來時才改寫；新聞沒給原價、或算出來和新聞寫的對不上，就照原文，不硬算。
    """
    offer = dict(offer)
    item, original, price = offer.get("品項", ""), _yuan(offer.get("原價")), _yuan(offer.get("優惠價"))
    note = re.sub(r"[，,]\s*\d(?:\.\d+)?折(?=$|[，,（ ])", "", offer.get("說明", ""))
    note = re.sub(r"（平均每[杯支].*?）|（特價為2杯均價）|，特價為2杯均價", "", note).strip()
    unit = "支" if "霜淇淋" in item else "份" if FOOD_RE.search(item) or not DRINK_RE.search(item) else "杯"
    paid = count = None
    if (m := re.search(r"(?<![第\d])(\d+)\s*([杯支瓶包])\s*([\d,]+)元", note)) and int(m[1]) > 1:
        paid, count, unit = _yuan(m[3] + "元"), int(m[1]), m[2]
        if m.start() == 0:
            note = f"共{_money(paid)} > {count}{unit}" + note[m.end():]
    elif (m := re.search(r"雙杯組([\d,]+)元", note)):
        paid, count, unit = _yuan(m[1] + "元"), 2, "杯"
        note = f"共{_money(paid)} > 2杯"
    else:
        if (m := re.search(r"買\s*([\d一二兩]+)\s*送\s*([\d一二兩]+)", note)):
            buy, free = (int({"一": 1, "二": 2, "兩": 2}.get(x, x)) for x in m.groups())
            count = buy + free
            paid = original * buy if original else price * 2 if price and count == 2 else None
        elif original and (m := re.search(r"第[2二]杯(\d+)元|(\d+)元多一杯", note)):
            paid, count = original + int(m[1] or m[2]), 2
        if paid and price and abs(paid / count - price) > 1:
            paid = None                          # 和新聞寫的對不上，不硬算
        if paid:
            note = f"{note[:m.end()]}・共{_money(paid)} > {count}{unit}{note[m.end():]}"
    if paid:
        offer["優惠價"] = f"平均每{unit}{_money(paid / count)}"
    elif (m := re.fullmatch(r"(?:單[杯支]|特價|優惠價|組合價|(?:特大杯)?單一價)?([\d,]+)元([，（ ].*)?", note)) \
            and (price is None or price == _yuan(m[1] + "元")) and not offer.get("優惠價", "").endswith("起"):
        offer["優惠價"] = m[1] + "元"             # 單買就有的特價
        rest = (m[2] or "").strip("， ")
        note = ("單杯特價" if unit == "杯" else "特價") + ("，" if rest and rest[0] != "（" else "") + rest
    elif price and re.search(r"第[2二]杯\d+元", note):
        offer["優惠價"] = ""                      # 這是第 2 杯的價錢，不是一杯的價錢
    elif price and unit == "杯" and re.search(r"第[2二]杯(半價|\d折)|買\s*\S+\s*送", note):
        offer["優惠價"] = f"平均每杯{_money(price)}"
    offer["說明"] = note
    for key in ("說明", "原價", "優惠價"):        # 千位以上的金額加千分號
        offer[key] = re.sub(r"(?<![\d,.])\d{4,}(?=(?:\.\d+)?元)", lambda m: f"{int(m[0]):,}", offer.get(key, ""))
    return offer


def _item(offer: dict) -> str:
    return re.sub(r"（.*?）|\(.*?\)|任選|[\s／/、]", "", offer.get("品項", ""))


def same_offer(old: dict, new: dict) -> bool:
    """同店、同管道、同期間下，舊新聞這筆是不是新新聞已經寫過的。"""
    a, b = _item(old), _item(new)
    if a == b:
        return True
    prices_match = all(old.get(k) == new.get(k) or (k == "原價" and not (old.get(k) and new.get(k)))
                       for k in ("優惠價", "原價"))
    return bool(a and b and old.get("優惠價")) and prices_match and (a in b or b in a)


def tidy(channels: list[tuple[int, dict]]) -> list[dict]:
    """輸入（新聞順位，通路）且新聞由新到舊；同一優惠只留最新一篇的寫法。"""
    rows = []
    for source, ch in channels:
        rows.append((source, store_name(ch.get("名稱", "")), (ch.get("管道") or "").strip(),
                     period_text(ch.get("期間", "")), [offer_price(o) for o in ch.get("優惠", [])]))
    known: dict[tuple, set] = {}
    for _, name, via, period, _ in rows:
        if via:
            known.setdefault((name, period_key(period)), set()).add(via)
    groups, newest = {}, {}
    for source, name, via, period, offers in rows:
        labels = known.get((name, period_key(period)), set())
        parts = [p.strip() for p in via.split("、")]
        if not via and len(labels) == 1:
            vias = list(labels)                  # 沒標管道、但別篇有標
        elif len(parts) > 1 and all(p in labels for p in parts):
            vias = parts                         # 「門市、APP」且別篇已分開列
        else:
            vias = [via]
        for v in vias:
            if not DATE_RE.search(period):
                # 沒寫期限就無從判斷過期，只信最新一篇
                if newest.setdefault((name, v, period), source) != source:
                    continue
            key = (name, v, period_key(period))
            days = _single_days(period)
            if len(days) > 1:                    # 新一篇只列剩下的日子時，視為同一檔
                key = next((k for k, g in groups.items() if k[:2] == key[:2]
                            and len(_single_days(g["期間"])) > 1 and _single_days(g["期間"]) <= days), key)
            group = groups.setdefault(key,
                                      {"名稱": name, "管道": v, "期間": period, "優惠": [], "_src": []})
            for offer in offers:
                if any((o == offer) if s == source else same_offer(offer, o)
                       for s, o in zip(group["_src"], group["優惠"])):
                    continue
                group["優惠"].append(offer)
                group["_src"].append(source)
    out = [g for g in groups.values() if g["優惠"]]
    for g in out:
        del g["_src"]
        g["優惠"] = [show_offer(o) for o in g["優惠"]]
    return out
