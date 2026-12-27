"""被动监听群消息，按「日期 / 群 / 用户」累计发言数。"""

import time
from datetime import datetime

from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event

from ..speechrank_config import is_record_enabled
from ..utils.database.models import SpeechRankDaily
from ..speechrank_board.render import detect_bot_name

sv_record = SV("发言榜统计", pm=6, priority=5, area="ALL")

NICKNAME_MAX_LEN = 96


def _sender_name(ev: Event) -> str:
    """优先取群名片，其次昵称，都取不到则退回用户 ID。"""
    sender = ev.sender
    if isinstance(sender, dict):
        for key in ("card", "nickname"):
            if key in sender:
                value = sender[key]
                if isinstance(value, str) and value.strip():
                    return value.strip()[:NICKNAME_MAX_LEN]
    return ev.user_id


@sv_record.on_message(block=False)
async def record_group_message(bot: Bot, ev: Event) -> None:
    """每条群消息都会被动进入这里；只做计数，不做任何回复。"""
    if not is_record_enabled():
        return
    if ev.user_type == "direct":
        return
    group_id = ev.group_id
    if not group_id or not ev.user_id:
        return
    if ev.user_id == ev.bot_self_id:
        return

    now = time.time()
    stat_date = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
    await SpeechRankDaily.record_message(
        stat_date=stat_date,
        group_id=group_id,
        user_id=ev.user_id,
        nickname=_sender_name(ev),
        timestamp=now,
        bot_id=ev.bot_id or "",
        bot_self_id=ev.bot_self_id or "",
        bot_name=detect_bot_name(ev),
    )
