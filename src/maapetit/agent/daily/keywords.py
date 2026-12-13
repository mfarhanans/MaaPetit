"""Per-module keyword tables for the daily modules (Chinese first, then English).

Follows the #122 pattern: one bilingual table per module step, no model swap.

* ``NAME``: Chinese text from upstream, plus English text that was seen on the real English client.
* ``NAME_GUESS``: English text that has NOT been seen on the client (best guess, UNVERIFIED).
  Calibrate it from the ``[ocr]`` log lines of a supervised run, then move confirmed entries into ``NAME``.

Match through ``ui.find_kw`` / ``kw_in``: ASCII keywords match whole words, case-insensitively,
Chinese keywords match as substrings.

Some steps are deliberately Chinese-only (marked ``CHINESE_ONLY``): they spend currency, touch the
gacha-adjacent wheel or interact with other players, so they must not become reachable on the English
client until the owner decides otherwise.
"""
from __future__ import annotations

import re


def kw_in(keyword: str, text: str) -> bool:
    """Substring match for Chinese keywords; whole-word, case-insensitive match for ASCII ones."""
    if keyword.isascii():
        return re.search(rf"(?<![A-Za-z]){re.escape(keyword)}(?![A-Za-z])", text, re.IGNORECASE) is not None
    return keyword in text


# --- shared -------------------------------------------------------------------------------------
CONFIRM = ("确认", "确定")
CONFIRM_GUESS = ("Confirm", "OK")

# Never click these while claiming. The "Go, Buy, Top Up, Unlock, Redeem, Draw" set was named in PLAN.md.
FORBID_EN = (
    "Claimed", "Checked In", "Buy", "Purchase", "Purchased", "Sold Out",
    "Go", "Go to", "Top Up", "Recharge", "Unlock", "Redeem", "Draw",
)
MAKEUP_EN = ("Make-up", "Makeup")

# --- vip_card -----------------------------------------------------------------------------------
VIP_BANNER = ("种星月卡", "月卡", "露芽", "每日福利")
VIP_BANNER_GUESS = ("Monthly Card", "Daily Benefits", "Daily Rewards")  # UNVERIFIED
VIP_CLAIM = ("领取", "立即领取", "确定", "确认")
VIP_CLAIM_GUESS = ("Claim", "Claim Now", "Confirm", "OK")  # UNVERIFIED

# --- activity_center ----------------------------------------------------------------------------
ACTIVITY_ALIASES = ("活动中心", "活动", "Event Center")  # "Event Center" verified (phone label)
# Event pill names read on the real client (run 3). The Chinese pairing of the last one is unknown.
# Short fragments: the left tab labels wrap over two OCR lines ("A Letter to" / "Planet Tenders") and carry commas.
ACTIVITY_TABS_EN = ("Seven Cups", "Planet Growth", "Planet Tenders", "Letter to", "Besties")
ACTIVITY_TABS_GUESS = ("Snowfall",)  # UNVERIFIED, from the "Season of Snowfall" name (暖冬集雪签)
ACTIVITY_CLAIM = ("一键领取", "全部领取", "签到", "领取", "立即领取", "免费领取", "刮奖")
ACTIVITY_CLAIM_GUESS = ("Claim All", "Claim", "Check In", "Check-in", "Scratch")  # UNVERIFIED

# --- lemi_footprints / footprint_router ---------------------------------------------------------
FOOTPRINT_ALIASES = ("络米足迹", "足迹", "每日足迹", "Footprints", "Daily Footprints")  # verified
FOOTPRINT_TABS = ("每日足迹", "限时", "奇季", "成就", "络米成就", "Daily", "Ongoing")  # Daily/Ongoing verified
FOOTPRINT_TABS_GUESS = ("Achievements", "Limited")  # UNVERIFIED
# English mission titles are unknown. Loose cues for the routable missions only. UNVERIFIED.
DAILY_MISSION_TITLES_GUESS = {
    "Wheel": "好运转盘",
    "Photo": "摄影达人",
    "Photography": "摄影达人",
    "Delivery": "送货达人",
    "Seed": "种子购物",
    "Seeds": "种子购物",
    "Jelly": "街乐果冻",
}
SHUTTER = ("拍照", "拍摄", "快门")
SHUTTER_GUESS = ("Take Photo", "Shutter")  # UNVERIFIED (the Space key fallback is language independent)

# --- letter_box ---------------------------------------------------------------------------------
LETTER_BOX_ENTRY = ("飞件箱", "飞件", "邮箱", "PuffPost Box", "PuffPost")  # "PuffPost Box" verified (header)
LETTER_BOX_PROMPT = ("查看飞件箱", "打开飞件箱", "飞件箱", "PuffPost Box")
MAIL_CLAIM_ALL = ("一键领取", "全部领取")
MAIL_CLAIM_ALL_GUESS = ("Claim All", "Collect All")  # UNVERIFIED
MAIL_DELETE_READ = ("删除已读",)
MAIL_DELETE_READ_GUESS = ("Delete Read",)  # UNVERIFIED

# --- star_express (accept path only) ------------------------------------------------------------
STAR_CLAIM = ("领取", "一键领取", "查看评价", "确认")
STAR_CLAIM_GUESS = ("Claim", "Claim All", "View Rating", "Confirm")  # UNVERIFIED
STAR_FORBID = ("刷新", "放弃", "取消", "购买")
STAR_FORBID_GUESS = ("Refresh", "Abandon", "Give Up", "Cancel", "Buy", "Purchase", "Pay")  # refresh may cost currency
STAR_LOCAL_TAB = ("本星订单", "本星")
STAR_LOCAL_TAB_GUESS = ("Local Orders", "Local")  # UNVERIFIED
STAR_LIMIT = ("今日接单次数已达上限", "已全部送达", "已达上限")
STAR_LIMIT_GUESS = ("limit reached", "reached the limit", "All delivered")  # UNVERIFIED
STAR_ACCEPT = ("立即配送", "开始配送", "接单", "接取订单", "接取")
STAR_ACCEPT_GUESS = ("Accept Order", "Accept", "Start Delivery", "Deliver Now")  # UNVERIFIED

# --- daily_shop (free items only) ---------------------------------------------------------------
SHOP_TABS = ("每日", "推荐", "礼包", "特惠", "兑换")
SHOP_TABS_GUESS = ("Daily", "Recommended")  # UNVERIFIED. Bundle/Exchange tabs left out on purpose.
SHOP_FREE = ("免费领取", "免费", "0元", "礼帽魔术大转盘券")
SHOP_FREE_GUESS = ("Free", "Claim Free")  # UNVERIFIED
SHOP_FORBID = ("已领取", "已售罄", "已购买", "充值", "¥", "￥")
SHOP_FORBID_GUESS = (
    "Claimed", "Sold Out", "Purchased", "Top Up", "Recharge", "Buy", "Purchase", "Exchange", "$",
)
# CHINESE_ONLY: buying Star Anchors spends currency, so there is no English counterpart on purpose.
ANCHOR_ITEM = ("星锚", "流光电池")
ANCHOR_LIMIT = ("今日购买次数已用完", "已售罄", "已达上限")
ANCHOR_BUY = ("兑换", "购买", "确认", "确定")

# --- little_corner ------------------------------------------------------------------------------
LITTLE_CORNER_ALIASES = ("小街角", "MiniCorner")  # "MiniCorner" verified (phone label)
LITTLE_LIKE = ("点赞", "赞", "收藏")
LITTLE_LIKE_GUESS = ("Like", "Favorite", "Favourite")  # UNVERIFIED (the real button may be an icon only)
LITTLE_REWARDS = ("奖励", "等级", "任务")
LITTLE_REWARDS_GUESS = ("Rewards", "Tasks")  # UNVERIFIED

# --- scarecrow_farm -----------------------------------------------------------------------------
SCARECROW_PROMPT = ("守耕稻草人", "田地管理", "作物园管理", "稻草人")
SCARECROW_PROMPT_GUESS = ("Scarecrow", "Field Management", "Farm Management")  # UNVERIFIED
SCARECROW_PANEL = ("田地管理", "作物园管理")
SCARECROW_PANEL_GUESS = ("Field Management", "Farm Management")  # UNVERIFIED
SCARECROW_WATER = ("邀请云果", "请云果帮忙", "委托浇水", "一键浇水", "协助浇水")
SCARECROW_WATER_GUESS = ("Water All", "Delegate Watering", "Auto Water")  # UNVERIFIED, no "Invite" on purpose
SCARECROW_ENABLE = ("启用作物园",)
SCARECROW_ENABLE_GUESS = ("Enable Garden", "Enable Crop Garden")  # UNVERIFIED
SCARECROW_HARVEST = ("一键收获", "收取", "领取")
SCARECROW_HARVEST_GUESS = ("Harvest All", "Harvest", "Collect", "Claim")  # UNVERIFIED

# --- luca_tree ----------------------------------------------------------------------------------
LUCA_PROMPT = ("浇灌露卡树", "露卡树", "浇灌")
LUCA_PROMPT_GUESS = ("Luca Tree", "Water the Luca Tree", "Irrigate")  # UNVERIFIED
LUCA_WATER = ("浇灌露卡树", "浇灌")
LUCA_WATER_GUESS = ("Water the Luca Tree", "Water Luca Tree", "Irrigate")  # UNVERIFIED
LUCA_NOT_READY = ("无法升级露卡树", "不足", "没有露卡")
LUCA_NOT_READY_GUESS = ("Not enough", "Insufficient", "Unable to upgrade")  # UNVERIFIED

# --- crop_market --------------------------------------------------------------------------------
CROP_MARKET_ENTRY = ("格连菜市", "今日菜市", "菜市")
CROP_MARKET_ENTRY_GUESS = ("Glenn's Market", "Greenmarket", "Crop Market")  # UNVERIFIED (upstream docs and fan guides)
CROP_MARKET_TELEPORT = ("格连商店", "格连菜市", "格连")
CROP_MARKET_TELEPORT_GUESS = ("Glenn's Market", "Glenn")  # UNVERIFIED
CROP_MARKET_TALK = ("格连", "菜市", "交谈", "对话")
CROP_MARKET_TALK_GUESS = ("Glenn", "Market", "Talk")  # UNVERIFIED
CROP_MARKET_CAP = ("已达到今日售卖上限", "收购次数已达上限")
CROP_MARKET_CAP_GUESS = ("limit reached", "reached the limit")  # UNVERIFIED
CROP_SELL = ("全部出售", "一键出售", "出售", "卖出")
CROP_SELL_GUESS = ("Sell All", "Sell")  # UNVERIFIED
# English crop names (UNVERIFIED, natural translations of the 14 market crops).
CROP_NAMES_GUESS: dict[str, tuple[str, ...]] = {
    "小麦": ("Wheat",),
    "番茄": ("Tomato",),
    "甜瓜": ("Melon", "Sweet Melon"),
    "水稻": ("Rice",),
    "百香果": ("Passion Fruit",),
    "土豆": ("Potato",),
    "菠萝": ("Pineapple",),
    "卷心菜": ("Cabbage",),
    "辣椒": ("Chili", "Chilli", "Pepper"),
    "玉米": ("Corn",),
    "草莓": ("Strawberry",),
    "黄瓜": ("Cucumber",),
    "胡萝卜": ("Carrot",),
    "茄子": ("Eggplant",),
}
# Map teleport confirm. A bare "Go" is left out because it is on the forbidden-button list.
MAP_TELEPORT_CONFIRM = ("传送", "前往", "出发", "确认", "确定")
MAP_TELEPORT_CONFIRM_GUESS = ("Teleport", "Travel", "Depart", "Confirm")  # UNVERIFIED

# --- galactic_bazaar ----------------------------------------------------------------------------
BAZAAR_ARRIVED = ("星空街市", "每日交游", "街乐果冻")
BAZAAR_ARRIVED_GUESS = ("Galactic Bazaar", "Daily Social", "Jelly")  # UNVERIFIED (upstream docs and guides)
BAZAAR_TELEPORT = ("星空街市", "街市")
BAZAAR_TELEPORT_GUESS = ("Galactic Bazaar", "Bazaar")  # UNVERIFIED
BAZAAR_BULLETIN = ("每日交游", "公告栏")
BAZAAR_BULLETIN_GUESS = ("Daily Social", "Bazaar Guide")  # UNVERIFIED
BAZAAR_CLAIM = ("一键领取", "全部领取", "领取")
BAZAAR_CLAIM_GUESS = ("Claim All", "Claim")  # UNVERIFIED
# CHINESE_ONLY: the Fortune Wheel is gacha-adjacent and the chat/emote step talks to other players.
BAZAAR_WHEEL = ("礼帽魔术大转盘", "星空转转盘", "转转盘")
BAZAAR_WHEEL_START = ("免费", "转一次", "开始", "抽奖")
BAZAAR_CHAT = ("我在", "打招呼", "发送")

# --- rebel_stone --------------------------------------------------------------------------------
REBEL_PRESENT = ("热贝尔", "开石", "猜石")
REBEL_PRESENT_GUESS = ("Rebel", "Open Stone")  # UNVERIFIED (NPC English name unknown)
REBEL_TELEPORT = ("热贝尔的家", "热贝尔家", "热贝尔")
REBEL_TELEPORT_GUESS = ("Rebel's House", "Rebel")  # UNVERIFIED
REBEL_AFTER_TALK = ("开石", "热贝尔", "聊一聊")
REBEL_AFTER_TALK_GUESS = ("Open Stone", "Rebel")  # UNVERIFIED
REBEL_LIMIT = ("今日可开石次数", "已达上限", "明天再来")
REBEL_LIMIT_GUESS = ("Come back tomorrow", "limit reached")  # UNVERIFIED
REBEL_LIMIT_ZERO = ("0/3", "已达上限", "明天再来")
REBEL_LIMIT_ZERO_GUESS = ("Come back tomorrow", "limit reached")  # UNVERIFIED
REBEL_OPEN = ("开石", "开始开石")
REBEL_OPEN_GUESS = ("Open Stone", "Start Opening")  # UNVERIFIED, never "Guess Stone"
REBEL_CONFIRM = ("确认", "确定", "打开")
REBEL_CONFIRM_GUESS = ("Confirm", "OK", "Open")  # UNVERIFIED

# --- npc_social ---------------------------------------------------------------------------------
NPC_CHAT_AVAILABLE = ("聊一聊", "闲聊", "交谈", "送礼", "赠礼")
NPC_CHAT_AVAILABLE_GUESS = ("Talk", "Have a Chat")  # UNVERIFIED; bare "Chat" is the multiplayer chat button
NPC_CHAT = ("聊一聊", "闲聊")
NPC_CHAT_GUESS = ("Talk", "Have a Chat")  # UNVERIFIED
# CHINESE_ONLY: gifting needs English neighbor names and gift tags first (ToS-sensitive, default off).
NPC_GIFT_BUTTON = ("送礼", "赠礼", "赠送礼物")
NPC_GIFT_LIMIT = ("今日送礼次数已达上限", "已达上限")
NPC_GIFT_SEND = ("赠送", "送出", "确认", "确定")
