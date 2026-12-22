"""Runtime paths, defaults and constants (no third-party dependencies)."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from . import APP_NAME, APP_ID, __version__

APP_VERSION = __version__
ORG_NAME = "SibaNewsDesk"


def assets_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "assets"
    return Path(__file__).resolve().parent.parent / "assets"


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        return True
    except OSError:
        return False


def data_dir() -> Path:
    override = os.environ.get("SIBA_NEWS_DATA_DIR")
    if override:
        p = Path(override).expanduser()
    else:
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            p = Path(base) / APP_ID
        else:
            p = Path.home() / ".siba_news_desk"
    if not _writable(p):
        p = Path(tempfile.gettempdir()) / APP_ID
        p.mkdir(parents=True, exist_ok=True)
    for sub in ("cache/images", "logs"):
        (p / sub).mkdir(parents=True, exist_ok=True)
    return p


def log_path() -> Path:
    return data_dir() / "logs" / "app.log"


def default_download_dir() -> str:
    pictures = Path.home() / "Pictures"
    if not pictures.exists():
        pictures = Path.home()
    return str(pictures / "丝芭热点播报")


PLATFORMS = [
    ("news360", "360资讯", "#D9682C"),
    ("xiaohongshu", "小红书", "#FF2442"),
    ("bilibili", "B站", "#FB7299"),
    ("news", "综合资讯", "#4C7CF3"),
    # Legacy labels remain for records imported before the source refresh.
    ("douyin", "抖音", "#3B4259"),
    ("toutiao", "今日头条", "#F05243"),
    ("weibo", "微博", "#F58A2E"),
]
PLATFORM_LABEL = dict((k, v) for k, v, _ in PLATFORMS)
PLATFORM_COLOR = dict((k, c) for k, _, c in PLATFORMS)

PROVIDER_PRESETS = {
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
    },
    "zhipu": {
        "label": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4-flash",
    },
    "custom": {
        "label": "自定义（OpenAI 兼容）",
        "base_url": "",
        "model": "",
    },
}

DEFAULT_PROMPT = """你是一位严谨、专业的文娱编辑，熟悉 SNH48 GROUP 及粉丝文化。请根据提供的素材撰写一篇中文新闻稿。

写作要求：
1. 标题简洁准确、有吸引力，不夸大、不做“标题党”；正文结构清晰，包含导语、核心事实与必要背景。
2. 严格区分“已确认的事实”和“传闻 / 网友讨论”。传闻必须明确标注“据……报道 / 网传，尚待确认”，不得把传闻写成既定事实。
3. 只使用素材中可核实的信息，不编造人物、数字、时间、引语或事件因果；素材不足时，宁可简要说明，也不猜测或补全。
4. 保留素材涉及的核心成员、所属团体/队伍与关键时间信息；如不同来源存在冲突，应如实指出。
5. 语体客观、克制，尊重每位成员。默认在文末附“信息来源”，列出用到的素材标题与链接。
6. 全文使用简体中文。

请仅返回一个 JSON 对象，不要使用 Markdown 代码块，也不要添加额外说明：
{
  "title": "新闻稿标题",
  "body": "Markdown 格式的新闻稿正文（含文末信息来源）"
}"""

DEFAULT_SETTINGS = {
    "theme": "light",
    "font_family": "Noto Sans SC",
    # 0 lets existing v1.0.11 profiles migrate once on startup; new profiles
    # are moved to the current bundled typography at the same point.
    "typography_revision": "0",
    "mono_font": "Cascadia Mono",
    "font_size": "standard",
    "motion": "1",
    "auto_collect": "1",
    "interval_hours": "12",
    "concurrency": "3",
    "rate_limit": "36",
    "notify_on_finish": "1",
    "default_sort": "heat",
    "default_range": "all",
    "default_copy": "plain",
    "download_dir": default_download_dir(),
    "naming_pattern": "{member}/{date}_{source}_{id}",
    "prompt": DEFAULT_PROMPT,
    "active_provider": "deepseek",
    "ai_temperature": "0.7",
    "ai_max_words": "900",
    "last_refresh": "0",
    "last_success": "0",
    "initialized": "0",
    "seed_built_at": "",
}

FONT_SCALES = {"small": 12, "standard": 14, "large": 16, "xlarge": 18}
FONT_SCALE_LABEL = {"small": "小", "standard": "标准", "large": "大", "xlarge": "特大"}
SORT_LABEL = {"heat": "热度优先", "time": "最新发布"}
RANGE_LABEL = {"today": "今天", "3d": "近3天", "7d": "近一周", "all": "全部"}
STATUS_LIST = ["全部", "在团", "毕业", "暂休", "未知"]

DEFAULT_RULES = [
    # (name, type, pattern, note, enabled)
    ("购物引流", "regex", r"优惠券|领券|立减|满减|下单|拍下|购买链接|商品链接|购物车|淘口令|带货|限时折扣|秒杀", "商品带货、购物链接、折扣优惠类内容", 1),
    ("票务转卖", "regex", r"转票|出票|收票|求票|票务转卖|加价出|代抢|内部票|演出票转让", "非官方票务转卖信息", 1),
    ("集资打投", "regex", r"应援集资|集资链接|集资通道|集资群|集资平台|集资冲榜|打投链接|投票链接|冲榜单|花钱投票|集资款|集资打投", "集资链接、打投冲榜、诱导付费投票等营销内容（不拦截客观讨论粉丝经济的新闻）", 1),
    ("私域导流", "regex", r"加[薇微vV]|加我.*(?:微信|好友)|扫码|二维码|加群|QQ群|进群|加粉丝群|粉丝群.*(?:福利|领取)|私信领取|主页联系|联系方式|引流", "联系方式、私域导流、二维码相关", 1),
    ("返利推广", "regex", r"代购|返利|佣金|招募代理|兼职日结|免费领取|点击领取|福利资源", "代购返利及营销推广", 1),
    ("标题党模板", "regex", r"震惊[！!]|不看后悔|速看[！!]|全网都在传|疯传[！!].*真相|刚刚[！!].*炸了", "夸张失实、诱导点击的标题模板（可按需启停）", 0),
]


def platform_label(key: str) -> str:
    return PLATFORM_LABEL.get(key, key or "综合资讯")
