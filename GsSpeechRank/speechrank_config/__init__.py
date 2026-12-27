"""GsSpeechRank 配置读取入口。"""

from gsuid_core.data_store import get_res_path
from gsuid_core.utils.plugins_config.gs_config import StringConfig

from .config_default import CONFIG_DEFAULT

CONFIG_PATH = get_res_path("GsSpeechRank") / "config.json"

speechrank_config = StringConfig("GsSpeechRank", CONFIG_PATH, CONFIG_DEFAULT)

_PERIOD_LABELS: dict[str, str] = {
    "今日": "today",
    "本周": "week",
    "本月": "month",
    "总榜": "all",
}


def is_record_enabled() -> bool:
    """是否开启发言统计。"""
    return bool(speechrank_config.get_config("enable").data)


def get_rank_size() -> int:
    """榜单展示人数，限制在 1 ~ 30。"""
    value = int(speechrank_config.get_config("rank_size").data)
    return max(1, min(value, 30))


def get_group_default_period() -> str:
    """「发言榜」不带参数时的默认时间范围 key。"""
    label = str(speechrank_config.get_config("default_period").data)
    return _PERIOD_LABELS.get(label, "today")


def get_use_image() -> bool:
    """榜单是否以图片形式发送。"""
    return bool(speechrank_config.get_config("use_image").data)


def get_font_path() -> str:
    """自定义字体文件路径，留空表示自动选择。"""
    return str(speechrank_config.get_config("font_path").data or "").strip()


__all__ = [
    "CONFIG_DEFAULT",
    "CONFIG_PATH",
    "get_font_path",
    "get_group_default_period",
    "get_rank_size",
    "get_use_image",
    "is_record_enabled",
    "speechrank_config",
]
