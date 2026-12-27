"""发言榜文本渲染。"""

from dataclasses import dataclass
from collections.abc import Mapping, Sequence

from .period import Period
from ..utils.database.models import RankItem, GroupRankItem

DIVIDER = "─────────────"
_MEDALS = ("🥇", "🥈", "🥉")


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


def bot_tag(bot_id: str, bot_self_id: str) -> str:
    """发言所属 Bot 的展示文本：平台标识 · 机器人账号，缺省时回退可用的那一项。"""
    parts: list[str] = []
    for value in (bot_id, bot_self_id):
        clean = _clean(str(value or ""))
        if clean and clean not in parts:
            parts.append(clean)
    return " · ".join(parts) if parts else "未知"


def _rank_line(index: int, item: RankItem, name: str) -> str:
    return f"{_rank_prefix(index)} {name}（Bot {bot_tag(item.bot_id, item.bot_self_id)}） —— {item.count} 条"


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
) -> str:
    """个人在当前群、当前 Bot 下的发言统计。"""
    return "\n".join(
        [
            f"📊 我的发言 · 本群（{_clean(group_id)}） · Bot {bot_tag(bot_id, bot_self_id)}",
            DIVIDER,
            f"今日：{counts.today} 条",
            f"本周：{counts.week} 条",
            f"本月：{counts.month} 条",
            f"总计：{counts.total} 条",
            DIVIDER,
            "多说几句，榜上就有你的名字了～",
        ]
    )
