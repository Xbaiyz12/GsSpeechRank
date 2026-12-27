"""GsSpeechRank 配置默认值。"""

from typing import Dict

from gsuid_core.utils.plugins_config.models import (
    GSC,
    GsIntConfig,
    GsStrConfig,
    GsBoolConfig,
    GsListStrConfig,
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
    "avatar_fetch": GsBoolConfig(
        "加载头像",
        "开启后尝试下载用户与 Bot 头像并渲染到榜单；关闭或下载失败时使用首字占位头像",
        True,
    ),
    "bot_names": GsListStrConfig(
        "Bot 显示名称",
        "自定义榜单里 Bot 的显示名称，每项格式为「平台:Bot账号=名称」，如 onebot:123456=小鲸；"
        "可省略平台（123456=小鲸）或用 * 通配该平台所有 Bot（qq_official:*=官机）。"
        "不配置时优先用事件里的 Bot 名称 / 连接名，再退回平台标识",
        [],
    ),
    "font_path": GsStrConfig(
        "自定义字体文件路径",
        "可选，需填写支持中文的 ttf/ttc/otf 绝对路径；留空时优先使用 GsCore 自带字体，其次系统字体",
        "",
        options=[],
    ),
}
