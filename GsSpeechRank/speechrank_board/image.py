"""发言榜图片渲染（Pillow）。

所有公开函数返回 PNG 字节；缺少 Pillow 或中文字体时返回 None，由调用方回退到文本版本。
全部榜单统一使用白底 + 蓝色几何点缀（柔光圆、同心圆环、星芒、点阵、加号阵列、斜向短线），
条目卡片带轻微投影；排名条目展示用户头像与发言所属 Bot 的名称 / 头像，
头像下载失败或平台无法按账号取头像时以名字首字作为占位头像。
"""

from __future__ import annotations

import io
import os
from typing import Sequence
from pathlib import Path
from functools import lru_cache
from dataclasses import dataclass
from collections.abc import Mapping

from . import avatar as avatars
from .period import Period
from .render import UserCounts, _clean, bot_tag, _display_name
from ..speechrank_config import get_font_path
from ..utils.database.models import RankItem, GroupRankItem

try:
    from PIL import Image, ImageDraw, ImageFont, ImageFilter

    _HAS_PIL = True
except Exception:  # pragma: no cover - 取决于运行环境
    Image = ImageDraw = ImageFilter = ImageFont = None  # type: ignore[assignment]
    _HAS_PIL = False

_W = 760
_SCALE = 2

_WHITE = (255, 255, 255)
_TEXT = (30, 35, 48)
_TEXT_SUB = (104, 115, 140)
_TEXT_MUTED = (150, 159, 180)

_PANEL = (247, 249, 253)
_PANEL_BORDER = (232, 236, 245)
_TRACK = (233, 237, 245)

_MEDALS = ((240, 166, 34), (144, 158, 184), (200, 126, 76))

_ROW_H = 92
_ROW_GAP = 10
_BODY_TOP = 150
_FOOTER_H = 92
_EMPTY_H = 132
_STAT_TILE_H = 138

_BRAND = "GsSpeechRank · 发言榜"

Color = tuple[int, int, int]


@dataclass(frozen=True)
class _Theme:
    """accent 用于装饰 / 进度条，deep 用于需要对比度的彩色文字。"""

    accent: Color
    deep: Color


# 所有榜单统一使用蓝色点缀
_BLUE = _Theme((70, 148, 246), (24, 90, 184))
_GROUP = _BLUE
_GLOBAL = _BLUE
_RANK = _BLUE
_MINE = _BLUE


def _mix(fg: Color, bg: Color, alpha: float) -> Color:
    r, g, b = (int(round(f * alpha + s * (1 - alpha))) for f, s in zip(fg, bg))
    return (r, g, b)


def _font_candidates(bold: bool) -> tuple[str, ...]:
    paths: list[str] = []
    if os.name == "nt":
        font_dir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        names = (
            ("msyhbd.ttc", "Dengb.ttf", "msyh.ttc", "simhei.ttf")
            if bold
            else ("msyh.ttc", "Deng.ttf", "simhei.ttf", "simsun.ttc")
        )
        paths.extend(str(font_dir / name) for name in names)
    paths.extend(
        (
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
            if bold
            else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc"
            if bold
            else "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        )
    )
    return tuple(paths)


@lru_cache(maxsize=96)
def _font(size: int, weight: int = 500):
    """按字号 / 字重取字体：配置字体 → GsCore 自带 MiSans → 系统 CJK 字体。"""
    if not _HAS_PIL:
        return None
    custom = get_font_path()
    if custom:
        try:
            return ImageFont.truetype(custom, size)
        except Exception:
            pass
    try:
        from gsuid_core.utils.fonts.fonts import core_font

        return core_font(size, weight)
    except Exception:
        pass
    for path in _font_candidates(weight >= 600):
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return None


def _fit_text(font, text: str, max_width_scaled: float) -> str:
    """超出宽度时按字符截断并补省略号，宽度按缩放后的像素计算。"""
    if font.getlength(text) <= max_width_scaled:
        return text
    ellipsis = "…"
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if font.getlength(text[:mid] + ellipsis) <= max_width_scaled:
            low = mid
        else:
            high = mid - 1
    return (text[:low] + ellipsis) if low > 0 else ellipsis


def _wrap_text(font, text: str, max_width_scaled: float) -> list[str]:
    """按宽度逐字换行（适配中英混排，优先不在行首留空格）。"""
    lines: list[str] = []
    for para in text.split("\n"):
        if not para:
            lines.append("")
            continue
        current = ""
        for ch in para:
            if not current and ch == " ":
                continue
            if font.getlength(current + ch) <= max_width_scaled:
                current += ch
            else:
                lines.append(current.rstrip())
                current = "" if ch == " " else ch
        if current:
            lines.append(current.rstrip())
    return lines


def _period_text(period: Period) -> str:
    if period.start is None or period.end is None:
        return "全部历史记录"
    if period.start == period.end:
        return period.start
    return f"{period.start} ~ {period.end}"


class _Board:
    """按 2 倍超采样绘制、最后缩小回 760px 宽，保证圆角与文字边缘干净。"""

    def __init__(self, logical_h: int, theme: _Theme) -> None:
        self.s = _SCALE
        self.logical_h = logical_h
        self.w = _W * _SCALE
        self.h = logical_h * _SCALE
        self.img = Image.new("RGBA", (self.w, self.h), (255, 255, 255, 255))
        self._draw_decor(theme.accent)
        self.draw = ImageDraw.Draw(self.img)

    def _layer(self):
        return Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))

    def _composite(self, layer, blur: float = 0.0) -> None:
        if blur > 0:
            layer = layer.filter(ImageFilter.GaussianBlur(blur))
        self.img = Image.alpha_composite(self.img, layer)
        self.draw = ImageDraw.Draw(self.img)

    def _draw_decor(self, accent: Color) -> None:
        """纯白底上的蓝色几何点缀：柔光圆、同心圆环、星芒、点阵、加号阵列与边缘斜线。"""
        s = self.s
        h = self.logical_h
        body_bottom = h - _FOOTER_H
        # 柔光圆先合成，细节再叠加，避免圆环 / 点阵与圆形相互覆盖
        blobs = self._layer()
        blob_draw = ImageDraw.Draw(blobs)
        blob_draw.ellipse(self._scaled(624, -140, 980, 216), fill=(*accent, 30))
        blob_draw.ellipse(self._scaled(-110, h - 150, 120, h + 80), fill=(*accent, 24))
        blob_draw.ellipse(self._scaled(-70, -86, 96, 80), fill=(*accent, 18))
        blob_draw.ellipse(self._scaled(648, h - 110, 820, h + 60), fill=(*accent, 20))
        blob_draw.ellipse(self._scaled(470, -96, 610, 44), fill=(*accent, 14))
        self._composite(blobs)

        details = self._layer()
        draw = ImageDraw.Draw(details)
        # 右上同心圆环
        draw.ellipse(self._scaled(672, 22, 758, 108), outline=(*accent, 64), width=int(3 * s))
        draw.ellipse(self._scaled(692, 42, 738, 88), outline=(*accent, 44), width=int(2 * s))
        # 左上小圆环
        draw.ellipse(self._scaled(18, 26, 54, 62), outline=(*accent, 42), width=int(2 * s))
        draw.ellipse(self._scaled(31, 39, 41, 49), fill=(*accent, 80))
        # 右下圆环 + 小圆点
        draw.ellipse(self._scaled(692, h - 100, 762, h - 30), outline=(*accent, 54), width=int(3 * s))
        draw.ellipse(self._scaled(672, h - 68, 686, h - 54), fill=(*accent, 92))
        # 左下小圆环
        draw.ellipse(self._scaled(10, h - 64, 46, h - 28), outline=(*accent, 46), width=int(2 * s))

        # 星芒：标题右侧一簇 + 左上 / 页脚散点
        self._star(draw, 592, 56, 10.0, (*accent, 170))
        self._star(draw, 616, 80, 5.5, (*accent, 140))
        self._star(draw, 564, 88, 4.2, (*accent, 120))
        self._star(draw, 30, 104, 5.0, (*accent, 120))
        self._star(draw, 666, h - 84, 8.0, (*accent, 150))
        self._star(draw, 686, h - 104, 4.0, (*accent, 120))
        self._star(draw, 510, h - 46, 4.4, (*accent, 110))

        # 左下点阵（4 行 × 5 列）
        for row in range(4):
            for col in range(5):
                cx = 56 + col * 20
                cy = h - 96 + row * 20
                draw.ellipse(self._scaled(cx - 2.4, cy - 2.4, cx + 2.4, cy + 2.4), fill=(*accent, 66))
        # 右下点阵（3 行 × 4 列）
        for row in range(3):
            for col in range(4):
                cx = 566 + col * 18
                cy = h - 52 + row * 14
                draw.ellipse(self._scaled(cx - 2.0, cy - 2.0, cx + 2.0, cy + 2.0), fill=(*accent, 52))

        # 加号阵列：标题右上 2×4、页脚右侧 2×3
        for row in range(2):
            for col in range(4):
                self._plus(draw, 560 + col * 22, 28 + row * 20, 4.6, (*accent, 118))
        for row in range(2):
            for col in range(3):
                self._plus(draw, 562 + col * 22, h - 88 + row * 18, 4.2, (*accent, 96))

        # 左右边缘的斜向短线，给长榜单的侧边留一点节奏
        tick_y = 168
        while tick_y < body_bottom - 24:
            draw.line(self._scaled(16, tick_y, 26, tick_y + 8), fill=(*accent, 64), width=int(2 * s))
            draw.line(self._scaled(744, tick_y, 734, tick_y + 8), fill=(*accent, 54), width=int(2 * s))
            tick_y += 34
        self._composite(details)

    def _plus(self, draw, cx: float, cy: float, size: float, fill) -> None:
        """小加号：横竖两条圆角短条交叉。"""
        half = size
        arm = max(1.0, size * 0.36)
        radius = int(round(arm * self.s))
        draw.rounded_rectangle(self._scaled(cx - half, cy - arm, cx + half, cy + arm), radius=radius, fill=fill)
        draw.rounded_rectangle(self._scaled(cx - arm, cy - half, cx + arm, cy + half), radius=radius, fill=fill)

    def _star(self, draw, cx: float, cy: float, radius: float, fill) -> None:
        """四角星：外顶点在正方向，内凹点在对角线方向。"""
        inner = radius * 0.34
        points = [
            (cx, cy - radius),
            (cx + inner, cy - inner),
            (cx + radius, cy),
            (cx + inner, cy + inner),
            (cx, cy + radius),
            (cx - inner, cy + inner),
            (cx - radius, cy),
            (cx - inner, cy - inner),
        ]
        draw.polygon([self._scaled(px, py) for px, py in points], fill=fill)

    def _scaled(self, *values: float) -> tuple[int, ...]:
        return tuple(int(round(v * self.s)) for v in values)

    def rrect(self, box, radius: float, fill=None, outline=None, width: float = 1.0) -> None:
        self.draw.rounded_rectangle(
            self._scaled(*box),
            radius=int(round(radius * self.s)),
            fill=fill,
            outline=outline,
            width=max(1, int(round(width * self.s))),
        )

    def circle(self, cx: float, cy: float, r: float, fill=None) -> None:
        self.draw.ellipse(self._scaled(cx - r, cy - r, cx + r, cy + r), fill=fill)

    def text(self, x: float, y: float, content: str, font, fill, anchor: str = "la") -> None:
        self.draw.text(self._scaled(x, y), content, font=font, fill=fill, anchor=anchor)

    def shadow(self, panels: Sequence[tuple[tuple[float, float, float, float], float]]) -> None:
        """给一组圆角面板加统一的柔和投影（一次模糊）。"""
        layer = self._layer()
        draw = ImageDraw.Draw(layer)
        for box, radius in panels:
            x0, y0, x1, y1 = box
            draw.rounded_rectangle(
                self._scaled(x0, y0 + 5, x1, y1 + 5),
                radius=int(round(radius * self.s)),
                fill=(24, 36, 68, 34),
            )
        self._composite(layer, blur=7 * self.s)

    def to_png(self) -> bytes:
        out = self.img.convert("RGB").resize((_W, self.logical_h), Image.LANCZOS)
        buffer = io.BytesIO()
        out.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()

    def paste_avatar(
        self,
        img,
        cx: float,
        cy: float,
        r: float,
        fallback_text: str,
        theme: _Theme,
        ring: float = 2.6,
    ) -> None:
        """绘制圆形头像：有图贴图，无图用名字首字占位；外圈白边 + 淡蓝描边。"""
        if ring > 0:
            self.circle(cx, cy, r + ring, fill=_WHITE)
        if img is not None:
            px = max(2, int(round(2 * r * self.s)))
            resized = img.resize((px, px), Image.LANCZOS)
            self.img.paste(resized, self._scaled(cx - r, cy - r), resized)
        else:
            self.circle(cx, cy, r, fill=_mix(theme.accent, _WHITE, 0.22))
            initial = _avatar_initial(fallback_text)
            font = _font(max(10, int(round(r * 1.15 * self.s))), 650)
            self.text(cx, cy + 1, initial, font, theme.deep, "mm")
        if ring > 0:
            self.draw.ellipse(
                self._scaled(cx - r - ring, cy - r - ring, cx + r + ring, cy + r + ring),
                outline=_mix(theme.accent, _WHITE, 0.55),
                width=max(1, int(round(1.1 * self.s))),
            )


def _avatar_initial(text: str) -> str:
    """占位头像上的首字：取名字第一个非空字符，空名用问号。"""
    clean = "".join(str(text or "").split())
    return clean[0].upper() if clean else "?"


def _draw_header(
    board: _Board,
    title: str,
    subtitle: str,
    badge: str | None,
    theme: _Theme,
    *,
    title_avatar: tuple[object, str] | None = None,
    subtitle_avatar: tuple[object, str] | None = None,
) -> None:
    if title_avatar is not None:
        board.paste_avatar(title_avatar[0], 78, 69, 24, title_avatar[1], theme)
        title_x = 112
    else:
        board.rrect((40, 40, 47, 96), 3.5, fill=theme.accent)
        title_x = 62
    board.text(title_x, 42, title, _font(38 * board.s, 700), _TEXT, "la")
    if subtitle_avatar is not None:
        board.paste_avatar(subtitle_avatar[0], 75, 111, 11, subtitle_avatar[1], theme, ring=2.0)
        board.text(96, 100, subtitle, _font(17 * board.s, 500), _TEXT_SUB, "la")
    else:
        board.text(62, 100, subtitle, _font(17 * board.s, 500), _TEXT_SUB, "la")
    if not badge:
        return
    font = _font(18 * board.s, 600)
    width = font.getlength(badge) / board.s + 32
    cx0, cx1, cy = 720 - width, 720, 63
    board.rrect(
        (cx0, cy - 17, cx1, cy + 17),
        17,
        fill=_mix(theme.accent, _WHITE, 0.15),
        outline=_mix(theme.accent, _WHITE, 0.6),
        width=1.2,
    )
    board.text((cx0 + cx1) / 2, cy + 1, badge, font, theme.deep, "mm")


def _draw_footer(board: _Board, content_bottom: int, footer: str) -> None:
    board.text(_W / 2, content_bottom + 32, footer, _font(18 * board.s, 550), _TEXT_SUB, "mm")
    board.text(_W / 2, content_bottom + 64, _BRAND, _font(13 * board.s, 500), _TEXT_MUTED, "mm")


@dataclass(frozen=True)
class _Row:
    name: str
    count: int
    avatar_url: str = ""
    bot_name: str = ""
    bot_avatar_url: str = ""
    note: str = ""


def _render_rank_card(
    *,
    title: str,
    subtitle: str,
    badge: str | None,
    theme: _Theme,
    rows: Sequence[_Row],
    footer: str,
    empty_text: str,
) -> bytes | None:
    if not _HAS_PIL:
        return None
    body_h = len(rows) * (_ROW_H + _ROW_GAP) - _ROW_GAP if rows else _EMPTY_H
    content_bottom = _BODY_TOP + body_h
    board = _Board(content_bottom + _FOOTER_H, theme)

    if not rows:
        box = (40, _BODY_TOP, 720, _BODY_TOP + _EMPTY_H)
        board.shadow([(box, 20)])
        board.rrect(box, 20, fill=_PANEL, outline=_PANEL_BORDER, width=1.0)
        board.text(_W / 2, _BODY_TOP + _EMPTY_H / 2 + 1, empty_text, _font(21 * board.s, 500), _TEXT_SUB, "mm")
        _draw_header(board, title, subtitle, badge, theme)
        _draw_footer(board, content_bottom, footer)
        return board.to_png()

    row_boxes = [
        (40, _BODY_TOP + index * (_ROW_H + _ROW_GAP), 720, _BODY_TOP + index * (_ROW_H + _ROW_GAP) + _ROW_H)
        for index in range(len(rows))
    ]
    board.shadow([(box, 20) for box in row_boxes])
    _draw_header(board, title, subtitle, badge, theme)

    avatar_urls: list[str] = []
    for row in rows:
        avatar_urls.append(row.avatar_url)
        avatar_urls.append(row.bot_avatar_url)
    avatar_images = avatars.load_avatars(avatar_urls)

    s = board.s
    f_name = _font(26 * s, 650)
    f_chip = _font(15 * s, 500)
    f_num = _font(28 * s, 700)
    f_unit = _font(16 * s, 500)
    f_badge_top = _font(17 * s, 700)
    f_badge_other = _font(14 * s, 650)
    max_count = max(item.count for item in rows) or 1
    right = 696

    for index, row in enumerate(rows):
        top = _BODY_TOP + index * (_ROW_H + _ROW_GAP)
        cy = top + _ROW_H / 2
        top3 = index < 3
        if top3:
            medal = _MEDALS[index]
            panel = _mix(medal, _WHITE, 0.1)
            board.rrect((40, top, 720, top + _ROW_H), 20, fill=panel, outline=_mix(medal, _WHITE, 0.52), width=1.2)
        else:
            panel = _PANEL
            board.rrect((40, top, 720, top + _ROW_H), 20, fill=panel, outline=_PANEL_BORDER, width=1.0)

        # 用户头像 + 叠在右下角的排名徽标
        board.paste_avatar(avatar_images.get(row.avatar_url), 76, top + 46, 29, row.name, theme)
        badge_cx, badge_cy, badge_r = 99, top + 69, 13
        board.circle(badge_cx, badge_cy, badge_r + 1.8, fill=_WHITE)
        if top3:
            board.circle(badge_cx, badge_cy, badge_r, fill=_MEDALS[index])
            board.text(badge_cx, badge_cy + 1, str(index + 1), f_badge_top, _WHITE, "mm")
        else:
            board.circle(badge_cx, badge_cy, badge_r, fill=(226, 232, 244))
            board.text(badge_cx, badge_cy + 1, str(index + 1), f_badge_other, _TEXT_SUB, "mm")

        num_text = str(row.count)
        num_w = f_num.getlength(num_text) / s
        unit_w = f_unit.getlength(" 条") / s
        x_num = right - unit_w - num_w
        board.text(x_num, cy, num_text, f_num, _TEXT, "lm")
        board.text(right, cy + 5, " 条", f_unit, _TEXT_SUB, "rm")

        name_x = 122
        name = _fit_text(f_name, row.name, max(40.0, x_num - name_x - 14) * s)
        board.text(name_x, top + 12, name, f_name, _TEXT, "la")

        chip_top, chip_bottom, chip_cy = top + 47, top + 71, top + 59
        if row.bot_name:
            # Bot 标签：迷你头像 + Bot 名称（不展示 QQ 号）
            chip_max_w = max(40.0, right - name_x - 8)
            avail_text_w = max(24.0, chip_max_w - 39)
            chip_text = _fit_text(f_chip, row.bot_name, avail_text_w * s)
            chip_text_w = f_chip.getlength(chip_text) / s
            chip_x1 = name_x + 39 + chip_text_w + 10
            board.rrect((name_x, chip_top, chip_x1, chip_bottom), 12, fill=_mix(theme.accent, _WHITE, 0.13))
            board.paste_avatar(
                avatar_images.get(row.bot_avatar_url),
                name_x + 14,
                chip_cy,
                9,
                row.bot_name,
                theme,
                ring=1.5,
            )
            board.text(name_x + 29, chip_cy + 1, chip_text, f_chip, theme.deep, "lm")
        elif row.note:
            chip_max_w = max(40.0, right - name_x - 8)
            chip_text = _fit_text(f_chip, row.note, max(20.0, chip_max_w - 20) * s)
            chip_text_w = f_chip.getlength(chip_text) / s
            chip_x1 = name_x + min(chip_max_w, chip_text_w + 20)
            board.rrect((name_x, chip_top, chip_x1, chip_bottom), 12, fill=_mix(theme.accent, _WHITE, 0.13))
            board.text(name_x + 10, chip_cy + 1, chip_text, f_chip, theme.deep, "lm")

        track_y = top + 81
        board.rrect((name_x, track_y, right, track_y + 6), 3, fill=_TRACK)
        if row.count > 0:
            ratio = min(1.0, row.count / max_count)
            fill_color = _MEDALS[index] if top3 else theme.accent
            board.rrect(
                (name_x, track_y, name_x + max(10.0, (right - name_x) * ratio), track_y + 6), 3, fill=fill_color
            )

    _draw_footer(board, content_bottom, footer)
    return board.to_png()


def _user_row(item: RankItem, names: Mapping[str, str], avatar_urls: Mapping[str, str]) -> _Row:
    return _Row(
        name=_display_name(item.key, names),
        count=item.count,
        avatar_url=avatars.user_avatar_url(item.key, avatar_urls.get(item.key, "")),
        bot_name=bot_tag(item.bot_id, item.bot_self_id, item.bot_name),
        bot_avatar_url=avatars.bot_avatar_url(item.bot_self_id),
    )


def render_group_board_image(
    period: Period,
    rows: Sequence[RankItem],
    names: Mapping[str, str],
    total: int,
    speakers: int,
    avatar_urls: Mapping[str, str] | None = None,
) -> bytes | None:
    """本群成员发言排行图片。"""
    known_avatars = avatar_urls or {}
    cards = [_user_row(item, names, known_avatars) for item in rows]
    return _render_rank_card(
        title="本群发言榜",
        subtitle=_period_text(period),
        badge=period.label,
        theme=_GROUP,
        rows=cards,
        footer=f"共 {speakers} 人发言 · 合计 {total} 条",
        empty_text="这个时间段本群还没有人发言，快来抢第一句话吧～",
    )


def render_global_board_image(
    period: Period,
    rows: Sequence[RankItem],
    names: Mapping[str, str],
    total: int,
    speakers: int,
    avatar_urls: Mapping[str, str] | None = None,
) -> bytes | None:
    """全服用户发言总排行图片。"""
    known_avatars = avatar_urls or {}
    cards = [_user_row(item, names, known_avatars) for item in rows]
    return _render_rank_card(
        title="发言总榜",
        subtitle=_period_text(period),
        badge=period.label,
        theme=_GLOBAL,
        rows=cards,
        footer=f"全服共 {speakers} 人发言 · 合计 {total} 条",
        empty_text="这个时间段还没有任何发言记录～",
    )


def render_group_rank_image(period: Period, rows: Sequence[GroupRankItem]) -> bytes | None:
    """各群发言总量排行图片。"""
    cards = [
        _Row(name=f"群 {_clean(item.group_id)}", count=item.count, note=f"{item.speakers} 人发言")
        for item in rows
    ]
    return _render_rank_card(
        title="发言群榜",
        subtitle=_period_text(period),
        badge=period.label,
        theme=_RANK,
        rows=cards,
        footer=f"共 {len(rows)} 个群上榜",
        empty_text="这个时间段还没有任何群发言记录～",
    )


def render_my_counts_image(
    group_id: str,
    counts: UserCounts,
    bot_id: str = "",
    bot_self_id: str = "",
    bot_name: str = "",
    user_id: str = "",
    user_avatar_url: str = "",
) -> bytes | None:
    """个人在当前群、当前 Bot 下的发言统计图片。"""
    if not _HAS_PIL:
        return None
    theme = _MINE
    content_bottom = 146 + _STAT_TILE_H
    board = _Board(content_bottom + _FOOTER_H, theme)

    s = board.s
    tiles = (("今日", counts.today), ("本周", counts.week), ("本月", counts.month), ("总计", counts.total))
    gap = 14.0
    tile_w = (680 - gap * 3) / 4
    tile_boxes = [
        (40 + index * (tile_w + gap), 146, 40 + index * (tile_w + gap) + tile_w, 146 + _STAT_TILE_H)
        for index in range(4)
    ]
    board.shadow([(box, 20) for box in tile_boxes])

    bot_display = bot_tag(bot_id, bot_self_id, bot_name)
    shown_bot_avatar = avatars.bot_avatar_url(bot_self_id)
    shown_user_avatar = avatars.user_avatar_url(user_id, user_avatar_url) if user_id or user_avatar_url else ""
    shown_avatars = avatars.load_avatars([shown_user_avatar, shown_bot_avatar])
    _draw_header(
        board,
        "我的发言",
        f"群 {_clean(group_id)} · Bot {bot_display}",
        None,
        theme,
        title_avatar=(shown_avatars.get(shown_user_avatar), "我") if shown_user_avatar else None,
        subtitle_avatar=(shown_avatars.get(shown_bot_avatar), bot_display),
    )

    f_label = _font(17 * s, 500)
    f_unit = _font(16 * s, 500)
    for (x0, top, x1, _), (label, value) in zip(tile_boxes, tiles):
        board.rrect((x0, top, x1, top + _STAT_TILE_H), 20, fill=_PANEL, outline=_PANEL_BORDER, width=1.0)
        board.text(x0 + 18, top + 20, label, f_label, _TEXT_SUB, "la")
        value_text = str(value)
        value_font = _font(44 * s, 700)
        for size in (44, 34, 26):
            value_font = _font(size * s, 700)
            if value_font.getlength(value_text) / s <= tile_w - 58:
                break
        board.text(x0 + 18, top + 56, value_text, value_font, theme.deep, "la")
        value_w = value_font.getlength(value_text) / s
        baseline = top + 56 + value_font.getmetrics()[0] / s
        board.text(x0 + 18 + value_w + 4, baseline, "条", f_unit, _TEXT_SUB, "ls")

    _draw_footer(board, content_bottom, "多说几句，榜上就有你的名字了～")
    return board.to_png()


_HELP_COMMANDS = (
    ("发言榜 [时间范围]", "本群成员发言排行（分用户，标注所属 Bot）"),
    ("发言总榜 [时间范围]", "全服用户发言总排行（跨群汇总到用户，标注所属 Bot）"),
    ("发言群榜 [时间范围]", "各群发言总量排行（别名：群发言榜）"),
    ("我的发言", "自己在当前群、当前 Bot 的今日 / 本周 / 本月 / 总计"),
    ("发言榜 帮助", "查看本使用说明（别名：help / 说明 / ?）"),
    ("清空发言榜 确认", "清空全部发言统计（仅主人可用，不可恢复）"),
)

_HELP_TIPS = (
    "时间范围：今日 / 昨日 / 本周 / 本月 / 总榜（今天、昨天、周、月、全部 等别名同样识别）",
    "不带时间范围时，本群榜用配置的默认范围；总榜与群榜默认看全部历史",
    "多 Bot 时分别统计，榜单展示所属 Bot 的名称与头像；可在插件配置「Bot 显示名称」里自定义（如 onebot:123456=小鲸）",
    "榜单默认渲染为图片（含用户与 Bot 头像），可在插件配置关闭 use_image 改回纯文本",
)


def render_help_image() -> bytes | None:
    """使用说明卡片图片：命令列表 + 注意事项。"""
    if not _HAS_PIL:
        return None
    theme = _BLUE
    s = _SCALE
    cmd_top = _BODY_TOP
    cmd_h = 88
    cmd_gap = 12
    cmd_boxes = [
        (40, cmd_top + index * (cmd_h + cmd_gap), 720, cmd_top + index * (cmd_h + cmd_gap) + cmd_h)
        for index in range(len(_HELP_COMMANDS))
    ]
    list_bottom = cmd_boxes[-1][3]

    pad_x = 24
    bullet_indent = 24
    text_x0 = 40 + pad_x + bullet_indent
    text_x1 = 720 - pad_x
    tips_top = list_bottom + 16
    f_tip = _font(17 * s, 500)
    line_h = 32
    tip_gap = 10
    y = float(tips_top + 20)
    tip_layout: list[tuple[float, list[str]]] = []
    max_tip_w = (text_x1 - text_x0) * s
    for item in _HELP_TIPS:
        lines = _wrap_text(f_tip, item, max_tip_w)
        tip_layout.append((y, lines))
        y += len(lines) * line_h + tip_gap
    tips_bottom = int(y - tip_gap + 20)
    content_bottom = tips_bottom
    footer_h = 76

    board = _Board(content_bottom + footer_h, theme)
    board.shadow([(box, 18) for box in cmd_boxes] + [((40, tips_top, 720, tips_bottom), 20)])
    _draw_header(board, "发言榜 · 使用说明", "在群里发送以下命令，即可查看本群 / 全服发言排行", "帮助", theme)

    f_cmd = _font(24 * s, 700)
    f_desc = _font(18 * s, 500)
    for box, (cmd, desc) in zip(cmd_boxes, _HELP_COMMANDS):
        x0, top, x1, bottom = box
        board.rrect(box, 18, fill=_PANEL, outline=_PANEL_BORDER, width=1.0)
        # 左侧蓝色短条，标明这是一条命令
        board.rrect((x0 + 16, top + 20, x0 + 20, bottom - 20), 2, fill=theme.accent)
        board.text(x0 + 34, top + 13, cmd, f_cmd, theme.deep, "la")
        board.text(x0 + 34, top + 50, desc, f_desc, _TEXT_SUB, "la")
        # 右侧小箭头，暗示可直接发送
        cx, cy = x1 - 30, (top + bottom) / 2
        arrow = _mix(theme.accent, _WHITE, 0.45)
        board.draw.line(board._scaled(cx - 5, cy - 9, cx + 5, cy), fill=arrow, width=int(2 * s))
        board.draw.line(board._scaled(cx - 5, cy + 9, cx + 5, cy), fill=arrow, width=int(2 * s))

    board.rrect((40, tips_top, 720, tips_bottom), 20, fill=_PANEL, outline=_PANEL_BORDER, width=1.0)
    for y_top, lines in tip_layout:
        board.circle(40 + pad_x + 7, y_top + 15, 3.8, fill=theme.accent)
        for index, line in enumerate(lines):
            board.text(text_x0, y_top + index * line_h, line, f_tip, _TEXT_SUB, "la")

    board.text(_W / 2, content_bottom + footer_h / 2, _BRAND, _font(14 * s, 500), _TEXT_MUTED, "mm")
    return board.to_png()
