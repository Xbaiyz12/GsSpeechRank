"""发言榜时间范围解析。"""

from datetime import date, timedelta
from dataclasses import dataclass

PERIOD_TODAY = "today"
PERIOD_YESTERDAY = "yesterday"
PERIOD_WEEK = "week"
PERIOD_MONTH = "month"
PERIOD_ALL = "all"

_ALIASES: dict[str, str] = {
    "今日": PERIOD_TODAY,
    "今天": PERIOD_TODAY,
    "本日": PERIOD_TODAY,
    "日": PERIOD_TODAY,
    "日榜": PERIOD_TODAY,
    "昨日": PERIOD_YESTERDAY,
    "昨天": PERIOD_YESTERDAY,
    "周": PERIOD_WEEK,
    "本周": PERIOD_WEEK,
    "这周": PERIOD_WEEK,
    "周榜": PERIOD_WEEK,
    "月": PERIOD_MONTH,
    "本月": PERIOD_MONTH,
    "这月": PERIOD_MONTH,
    "月榜": PERIOD_MONTH,
    "总": PERIOD_ALL,
    "总榜": PERIOD_ALL,
    "全部": PERIOD_ALL,
    "所有": PERIOD_ALL,
    "历史": PERIOD_ALL,
}


@dataclass(frozen=True)
class Period:
    key: str
    label: str
    start: str | None
    end: str | None


def resolve_period(raw: str, default_key: str, today: date | None = None) -> Period | None:
    """把用户输入的时间范围转成 Period；无法识别时返回 None。

    raw 为空时使用 default_key；start / end 为 None 表示不限日期（全部历史）。
    """
    current = today if today is not None else date.today()
    text = raw.strip()
    key = default_key if not text else _ALIASES.get(text)
    if key is None:
        return None

    if key == PERIOD_TODAY:
        day = current.isoformat()
        return Period(key, "今日", day, day)
    if key == PERIOD_YESTERDAY:
        day = (current - timedelta(days=1)).isoformat()
        return Period(key, "昨日", day, day)
    if key == PERIOD_WEEK:
        monday = current - timedelta(days=current.weekday())
        return Period(key, "本周", monday.isoformat(), current.isoformat())
    if key == PERIOD_MONTH:
        first_day = current.replace(day=1)
        return Period(key, "本月", first_day.isoformat(), current.isoformat())
    return Period(PERIOD_ALL, "总榜", None, None)
