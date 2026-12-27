"""发言榜命令：本群榜、总榜、群榜、我的发言与清空数据。"""

import asyncio
from typing import Callable
from datetime import date, timedelta

from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.logger import logger
from gsuid_core.models import Event
from gsuid_core.segment import MessageSegment

from .image import (
    render_help_image,
    render_my_counts_image,
    render_group_rank_image,
    render_group_board_image,
    render_global_board_image,
)
from .period import PERIOD_ALL, resolve_period
from .render import (
    UserCounts,
    detect_bot_name,
    render_my_counts,
    render_group_rank,
    render_group_board,
    render_global_board,
)
from ..speechrank_config import get_rank_size, get_use_image, get_group_default_period
from ..utils.database.models import SpeechRankDaily, get_user_avatar_urls

sv_board = SV("发言榜", pm=6, priority=5, area="ALL")
sv_admin = SV("发言榜管理", pm=0, priority=5, area="ALL")

_PERIOD_HINT = "今日 / 昨日 / 本周 / 本月 / 总榜"


async def _send_board(bot: Bot, image_builder: Callable[[], bytes | None], text: str) -> None:
    """优先发送渲染好的榜单图片；关闭图片、渲染失败或缺少依赖时回退文本。"""
    if get_use_image():
        try:
            data = await asyncio.to_thread(image_builder)
        except Exception as err:  # 渲染异常不应让命令失效
            logger.warning(f"[GsSpeechRank] 榜单图片渲染失败，已回退文本: {err!r}")
            data = None
        if data:
            await bot.send(MessageSegment.image(data))
            return
    await bot.send(text)


HELP_TEXT = "\n".join(
    [
        "📖 发言榜 · 使用说明",
        "• 发言榜 [时间范围] —— 本群成员发言排行（分用户，标注所属 Bot）",
        f"  时间范围：{_PERIOD_HINT}，不带参数时看配置的默认范围",
        "• 发言总榜 [时间范围] —— 全服用户发言总排行（跨群汇总，标注所属 Bot）",
        "• 发言群榜 [时间范围] —— 各群发言总量排行（分群）",
        "• 我的发言 —— 查看自己在当前群、当前 Bot 的今日 / 本周 / 本月 / 总计发言数",
        "• 清空发言榜 确认 —— 清空全部发言统计（仅主人可用）",
        "• 多 Bot 时按接收到消息的 Bot 分别计数，榜单展示所属 Bot 的名称与头像（可在插件配置「Bot 显示名称」自定义）",
        "• 榜单以图片发送（含用户 / Bot 头像），可在插件配置中关闭图片改为纯文本",
    ]
)


def _group_id_of(ev: Event) -> str | None:
    if ev.user_type == "direct":
        return None
    if not ev.group_id:
        return None
    return ev.group_id


@sv_board.on_command("发言榜")
async def show_group_board(bot: Bot, ev: Event) -> None:
    raw = ev.text.strip()
    if raw in ("帮助", "help", "说明", "?"):
        await _send_board(bot, render_help_image, HELP_TEXT)
        return
    group_id = _group_id_of(ev)
    if group_id is None:
        await bot.send("发言榜要在群里才能用哦～")
        return

    period = resolve_period(raw, get_group_default_period(), date.today())
    if period is None:
        await bot.send(f"🤔 没看懂时间范围「{raw}」，支持：{_PERIOD_HINT}")
        return

    rows = await SpeechRankDaily.get_group_user_rank(group_id, period.start, period.end, get_rank_size())
    if not rows:
        await _send_board(
            bot,
            lambda: render_group_board_image(period, rows, {}, 0, 0),
            render_group_board(period, rows, {}, 0, 0),
        )
        return
    summary = await SpeechRankDaily.get_group_summary(group_id, period.start, period.end)
    names = await SpeechRankDaily.get_latest_nicknames([item.key for item in rows], group_id=group_id)
    avatar_urls = await get_user_avatar_urls([item.key for item in rows])
    await _send_board(
        bot,
        lambda: render_group_board_image(period, rows, names, summary.total, summary.speakers, avatar_urls),
        render_group_board(period, rows, names, summary.total, summary.speakers),
    )


@sv_board.on_command("发言总榜")
async def show_global_board(bot: Bot, ev: Event) -> None:
    raw = ev.text.strip()
    period = resolve_period(raw, PERIOD_ALL, date.today())
    if period is None:
        await bot.send(f"🤔 没看懂时间范围「{raw}」，支持：{_PERIOD_HINT}")
        return

    rows = await SpeechRankDaily.get_global_user_rank(period.start, period.end, get_rank_size())
    if not rows:
        await _send_board(
            bot,
            lambda: render_global_board_image(period, rows, {}, 0, 0),
            render_global_board(period, rows, {}, 0, 0),
        )
        return
    summary = await SpeechRankDaily.get_global_summary(period.start, period.end)
    names = await SpeechRankDaily.get_latest_nicknames([item.key for item in rows])
    avatar_urls = await get_user_avatar_urls([item.key for item in rows])
    await _send_board(
        bot,
        lambda: render_global_board_image(period, rows, names, summary.total, summary.speakers, avatar_urls),
        render_global_board(period, rows, names, summary.total, summary.speakers),
    )


@sv_board.on_command(("发言群榜", "群发言榜"))
async def show_group_rank(bot: Bot, ev: Event) -> None:
    raw = ev.text.strip()
    period = resolve_period(raw, PERIOD_ALL, date.today())
    if period is None:
        await bot.send(f"🤔 没看懂时间范围「{raw}」，支持：{_PERIOD_HINT}")
        return

    rows = await SpeechRankDaily.get_group_rank(period.start, period.end, get_rank_size())
    await _send_board(
        bot,
        lambda: render_group_rank_image(period, rows),
        render_group_rank(period, rows),
    )


@sv_board.on_command("我的发言")
async def show_my_counts(bot: Bot, ev: Event) -> None:
    group_id = _group_id_of(ev)
    if group_id is None:
        await bot.send("我的发言要在群里才能查哦～")
        return

    today = date.today()
    today_str = today.isoformat()
    week_start = (today - timedelta(days=today.weekday())).isoformat()
    month_start = today.replace(day=1).isoformat()
    bot_id = (ev.bot_id or "").strip()
    bot_self_id = (ev.bot_self_id or "").strip()
    bot_name = detect_bot_name(ev)
    counts = UserCounts(
        today=await SpeechRankDaily.get_user_count(
            group_id, ev.user_id, today_str, today_str, bot_id=bot_id, bot_self_id=bot_self_id
        ),
        week=await SpeechRankDaily.get_user_count(
            group_id, ev.user_id, week_start, today_str, bot_id=bot_id, bot_self_id=bot_self_id
        ),
        month=await SpeechRankDaily.get_user_count(
            group_id, ev.user_id, month_start, today_str, bot_id=bot_id, bot_self_id=bot_self_id
        ),
        total=await SpeechRankDaily.get_user_count(group_id, ev.user_id, bot_id=bot_id, bot_self_id=bot_self_id),
    )
    avatar_urls = await get_user_avatar_urls([ev.user_id]) if ev.user_id else {}
    user_avatar = avatar_urls.get(ev.user_id, "")
    await _send_board(
        bot,
        lambda: render_my_counts_image(
            group_id, counts, bot_id, bot_self_id, bot_name, ev.user_id, user_avatar
        ),
        render_my_counts(group_id, counts, bot_id, bot_self_id, bot_name),
    )


@sv_admin.on_command("清空发言榜")
async def clear_speech_rank(bot: Bot, ev: Event) -> None:
    if ev.text.strip() not in ("确认", "confirm"):
        await bot.send("⚠️ 此操作会清空所有群、所有用户的发言统计且不可恢复。\n确定要清空请发送：清空发言榜 确认")
        return
    deleted = await SpeechRankDaily.clear_all()
    await bot.send(f"🧹 已清空发言榜数据，共删除 {deleted} 条每日统计记录。")
