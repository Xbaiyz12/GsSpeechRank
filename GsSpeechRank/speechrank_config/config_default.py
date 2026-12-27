"""GsSpeechRank 配置默认值。"""

from typing import Dict

from gsuid_core.utils.plugins_config.models import (
    GSC,
    GsIntConfig,
    GsStrConfig,
    GsBoolConfig,
)

CONFIG_DEFAULT: Dict[str, GSC] = {
    "enable": GsBoolConfig(
        "开启发言统计",
        "关闭后不再记录新的群发言，已有统计数据不受影响",
        True,
    ),
    "rank_size": GsIntConfig(
        "榜单显示人数",
        "发言榜 / 发言总榜 / 发言群榜 默认展示前多少名",
        10,
        max_value=30,
    ),
    "default_period": GsStrConfig(
        "发言榜默认时间范围",
        "在群里只发「发言榜」不带参数时，默认统计的时间范围",
        "今日",
        options=["今日", "本周", "本月", "总榜"],
    ),
    "use_image": GsBoolConfig(
        "榜单以图片显示",
        "开启后榜单渲染为图片发送；关闭、缺少 Pillow 或中文字体时自动回退为纯文本",
        True,
    ),
    "font_path": GsStrConfig(
        "自定义字体文件路径",
        "可选，需填写支持中文的 ttf/ttc/otf 绝对路径；留空时优先使用 GsCore 自带字体，其次系统字体",
        "",
        options=[],
    ),
}
