"""发言榜文本渲染。"""

from dataclasses import dataclass
from collections.abc import Mapping, Sequence

from .period import Period
from ..speechrank_config import get_bot_names
from ..utils.database.models import RankItem, GroupRankItem

DIVIDER = "─────────────"
_MEDALS = ("🥇", "🥈", "🥉")
_BOT_WS_IGNORE = frozenset({"HTTP"})


@dataclass(frozen=True)
class UserCounts:
    today: int
    week: int
    month: int
    total: int


def _rank_prefix(index: int) -> str:
    if index < len(_MEDALS):
        return _MEDALS[index]
    return f"{index + 1}."


def _clean(text: str) -> str:
    return " ".join(text.split())


def _period_line(period: Period) -> str:
    if period.start is None or period.end is None:
        return "🗓 全部历史记录"
    if period.start == period.end:
        return f"🗓 {period.start}"
    return f"🗓 {period.start} ~ {period.end}"


def _display_name(user_id: str, names: Mapping[str, str]) -> str:
    name = names.get(user_id)
    if name:
        return _clean(name)
    return f"用户 {user_id}"


def detect_bot_name(ev) -> str:
    """从事件里推断 Bot 显示名作为记录值：非纯数字账号本身就是名称（如官方 Bot 名），
    其次用 WS 连接名（如 NoneBot2），最后退回平台标识。"""
    self_id = _clean(str(getattr(ev, "bot_self_id", "") or ""))
    if self_id and not self_id.isdigit():
        return self_id
    ws_name = _clean(str(getattr(ev, "WS_BOT_ID", "") or ""))
    if ws_name and ws_name.upper() not in _BOT_WS_IGNORE:
        return ws_name
    return _clean(str(getattr(ev, "bot_id", "") or ""))


def resolve_bot_name(
    bot_id: str,
    bot_self_id: str,
    bot_name: str = "",
    custom: Mapping[str, str] | None = None,
) -> str:
    """Bot 展示名的优先级：配置映射 → 记录下来的名称 → 非数字账号 → 平台标识。"""
    custom_map = get_bot_names() if custom is None else custom
    bid = _clean(str(bot_id or ""))
    sid = _clean(str(bot_self_id or ""))
    for key in (f"{bid}:{sid}" if bid and sid else "", sid, f"{bid}:*" if bid else ""):
        if key and key in custom_map:
            return custom_map[key]
    recorded = _clean(str(bot_name or ""))
    if recorded:
        return recorded
    if sid and not sid.isdigit():
        return sid
    return bid or "未知"


def bot_tag(bot_id: str, bot_self_id: str, bot_name: str = "") -> str:
    """发言所属 Bot 的展示名称（不再直接展示 QQ 号 / 账号）。"""
    return resolve_bot_name(bot_id, bot_self_id, bot_name)


def _rank_line(index: int, item: RankItem, name: str) -> str:
    bot = bot_tag(item.bot_id, item.bot_self_id, item.bot_name)
    return f"{_rank_prefix(index)} {name}（Bot {bot}） —— {item.count} 条"


def render_group_board(
    period: Period,
    rows: Sequence[RankItem],
    names: Mapping[str, str],
    total: int,
    speakers: int,
) -> str:
    """本群成员发言排行。"""
    lines = [f"📊 本群发言榜 · {period.label}", _period_line(period), DIVIDER]
    if not rows:
        lines.append("这个时间段本群还没有人发言，快来抢第一句话吧～")
        return "\n".join(lines)
    for index, item in enumerate(rows):
        lines.append(_rank_line(index, item, _display_name(item.key, names)))
    lines.append(DIVIDER)
    lines.append(f"共 {speakers} 人发言 · 合计 {total} 条")
    return "\n".join(lines)


def render_global_board(
    period: Period,
    rows: Sequence[RankItem],
    names: Mapping[str, str],
    total: int,
    speakers: int,
) -> str:
    """全服用户总排行（跨群汇总）。"""
    lines = [f"🌐 发言总榜 · {period.label}", _period_line(period), DIVIDER]
    if not rows:
        lines.append("这个时间段还没有任何发言记录～")
        return "\n".join(lines)
    for index, item in enumerate(rows):
        lines.append(_rank_line(index, item, _display_name(item.key, names)))
    lines.append(DIVIDER)
    lines.append(f"全服共 {speakers} 人发言 · 合计 {total} 条")
    return "\n".join(lines)


def render_group_rank(period: Period, rows: Sequence[GroupRankItem]) -> str:
    """各群发言总量排行。"""
    lines = [f"🏘️ 发言群榜 · {period.label}", _period_line(period), DIVIDER]
    if not rows:
        lines.append("这个时间段还没有任何群发言记录～")
        return "\n".join(lines)
    for index, item in enumerate(rows):
        lines.append(f"{_rank_prefix(index)} 群 {_clean(item.group_id)} —— {item.count} 条 · {item.speakers} 人")
    return "\n".join(lines)


def render_my_counts(
    group_id: str,
    counts: UserCounts,
    bot_id: str = "",
    bot_self_id: str = "",
    bot_name: str = "",
) -> str:
    """个人在当前群、当前 Bot 下的发言统计。"""
    return "\n".join(
        [
            f"📊 我的发言 · 本群（{_clean(group_id)}） · Bot {bot_tag(bot_id, bot_self_id, bot_name)}",
            DIVIDER,
            f"今日：{counts.today} 条",
            f"本周：{counts.week} 条",
            f"本月：{counts.month} 条",
            f"总计：{counts.total} 条",
            DIVIDER,
            "多说几句，榜上就有你的名字了～",
        ]
    )
