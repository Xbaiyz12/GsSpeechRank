"""发言榜数据表与查询方法。"""

from typing import Optional, Sequence, NamedTuple

from sqlmodel import Field, SQLModel
from sqlalchemy import Index, UniqueConstraint, func, text, delete, select, inspect
from sqlalchemy.ext.asyncio import AsyncSession

from gsuid_core.logger import logger
from gsuid_core.server import on_core_start, on_core_start_before
from gsuid_core.webconsole.mount_app import PageSchema, GsAdminModel, site
from gsuid_core.utils.database.base_models import with_session, with_read_session
from gsuid_core.utils.plugins_config.gs_config import database_config

BOT_FIELD_MAX_LEN = 64
BOT_NAME_MAX_LEN = 96
UNIQUE_KEY_NAME = "uq_speechrank_daily_key"
_UNIQUE_KEY_COLUMNS = ("stat_date", "group_id", "user_id", "bot_id", "bot_self_id")


class RankItem(NamedTuple):
    """用户维度排行项：同一用户在不同 Bot 下分别排名。"""

    key: str
    count: int
    bot_id: str = ""
    bot_self_id: str = ""
    bot_name: str = ""


class GroupRankItem(NamedTuple):
    """群维度排行项。"""

    group_id: str
    count: int
    speakers: int


class RankSummary(NamedTuple):
    """汇总：发言总条数与发言人数。"""

    total: int
    speakers: int


def _date_conditions(column, start_date: Optional[str], end_date: Optional[str]) -> list:
    conditions = []
    if start_date is not None and end_date is not None:
        conditions.append(column >= start_date)
        conditions.append(column <= end_date)
    return conditions


class SpeechRankDaily(SQLModel, table=True):
    """发言榜每日统计表：一行 = 某天 / 某群 / 某用户 / 某 Bot 的发言条数。"""

    __tablename__ = "speechrank_daily"
    __table_args__ = (
        UniqueConstraint(
            "stat_date",
            "group_id",
            "user_id",
            "bot_id",
            "bot_self_id",
            name=UNIQUE_KEY_NAME,
        ),
        Index("ix_speechrank_group_date", "group_id", "stat_date"),
        Index("ix_speechrank_user_date", "user_id", "stat_date"),
        {"extend_existing": True},
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    stat_date: str = Field(title="统计日期", max_length=10)
    group_id: str = Field(title="群ID", max_length=64)
    user_id: str = Field(title="用户ID", max_length=64)
    bot_id: str = Field(default="", title="Bot 平台标识", max_length=BOT_FIELD_MAX_LEN)
    bot_self_id: str = Field(default="", title="Bot 账号", max_length=BOT_FIELD_MAX_LEN)
    bot_name: str = Field(default="", title="Bot 名称", max_length=BOT_NAME_MAX_LEN)
    nickname: str = Field(default="", title="昵称", max_length=96)
    count: int = Field(default=0, title="发言条数")
    last_time: float = Field(default=0.0, title="最后发言时间")

    @classmethod
    @with_session
    async def record_message(
        cls,
        session: AsyncSession,
        stat_date: str,
        group_id: str,
        user_id: str,
        nickname: str,
        timestamp: float,
        bot_id: str = "",
        bot_self_id: str = "",
        bot_name: str = "",
    ) -> None:
        """原子累加一条发言：同日同群同用户同 Bot 的 count + 1，并刷新昵称与最后发言时间。"""
        values = {
            "stat_date": stat_date,
            "group_id": group_id,
            "user_id": user_id,
            "bot_id": (bot_id or "").strip()[:BOT_FIELD_MAX_LEN],
            "bot_self_id": (bot_self_id or "").strip()[:BOT_FIELD_MAX_LEN],
            "bot_name": (bot_name or "").strip()[:BOT_NAME_MAX_LEN],
            "nickname": nickname,
            "count": 1,
            "last_time": timestamp,
        }
        db_type = str(database_config.get_config("db_type").data).strip().lower()

        if db_type == "mysql":
            from sqlalchemy.dialects.mysql import insert as mysql_insert

            stmt = mysql_insert(cls).values(**values)
            stmt = stmt.on_duplicate_key_update(
                nickname=stmt.inserted.nickname,
                bot_id=stmt.inserted.bot_id,
                bot_self_id=stmt.inserted.bot_self_id,
                bot_name=func.coalesce(func.nullif(stmt.inserted.bot_name, ""), cls.bot_name),
                count=cls.count + 1,
                last_time=stmt.inserted.last_time,
            )
        else:
            if db_type == "postgresql":
                from sqlalchemy.dialects.postgresql import insert as pg_insert

                stmt = pg_insert(cls).values(**values)
            else:
                from sqlalchemy.dialects.sqlite import insert as sqlite_insert

                stmt = sqlite_insert(cls).values(**values)
            stmt = stmt.on_conflict_do_update(
                index_elements=list(_UNIQUE_KEY_COLUMNS),
                set_={
                    "nickname": stmt.excluded.nickname,
                    "bot_id": stmt.excluded.bot_id,
                    "bot_self_id": stmt.excluded.bot_self_id,
                    "bot_name": func.coalesce(func.nullif(stmt.excluded.bot_name, ""), cls.bot_name),
                    "count": cls.count + 1,
                    "last_time": stmt.excluded.last_time,
                },
            )

        await session.execute(stmt)

    @classmethod
    @with_read_session
    async def get_group_user_rank(
        cls,
        session: AsyncSession,
        group_id: str,
        start_date: Optional[str],
        end_date: Optional[str],
        limit: int,
    ) -> list[RankItem]:
        """群内用户发言排行（分用户 · 分 Bot · 单群）。"""
        total = func.sum(cls.count).label("total")
        bot_name = func.max(cls.bot_name).label("bot_name")
        conditions = [cls.group_id == group_id, *_date_conditions(cls.stat_date, start_date, end_date)]
        stmt = (
            select(cls.user_id, cls.bot_id, cls.bot_self_id, total, bot_name)
            .where(*conditions)
            .group_by(cls.user_id, cls.bot_id, cls.bot_self_id)
            .order_by(total.desc(), cls.user_id.asc(), cls.bot_id.asc(), cls.bot_self_id.asc())
            .limit(limit)
        )
        rows = (await session.execute(stmt)).all()
        return [
            RankItem(str(row[0]), int(row[3]), str(row[1]), str(row[2]), str(row[4] or ""))
            for row in rows
        ]

    @classmethod
    @with_read_session
    async def get_group_summary(
        cls,
        session: AsyncSession,
        group_id: str,
        start_date: Optional[str],
        end_date: Optional[str],
    ) -> RankSummary:
        """群内发言汇总：发言人数与发言总条数。"""
        conditions = [cls.group_id == group_id, *_date_conditions(cls.stat_date, start_date, end_date)]
        stmt = select(
            func.count(func.distinct(cls.user_id)),
            func.coalesce(func.sum(cls.count), 0),
        ).where(*conditions)
        row = (await session.execute(stmt)).one()
        return RankSummary(total=int(row[1]), speakers=int(row[0]))

    @classmethod
    @with_read_session
    async def get_global_user_rank(
        cls,
        session: AsyncSession,
        start_date: Optional[str],
        end_date: Optional[str],
        limit: int,
    ) -> list[RankItem]:
        """总排行：所有群汇总后的用户发言排行（分用户 · 分 Bot）。"""
        total = func.sum(cls.count).label("total")
        bot_name = func.max(cls.bot_name).label("bot_name")
        conditions = _date_conditions(cls.stat_date, start_date, end_date)
        stmt = (
            select(cls.user_id, cls.bot_id, cls.bot_self_id, total, bot_name)
            .where(*conditions)
            .group_by(cls.user_id, cls.bot_id, cls.bot_self_id)
            .order_by(total.desc(), cls.user_id.asc(), cls.bot_id.asc(), cls.bot_self_id.asc())
            .limit(limit)
        )
        rows = (await session.execute(stmt)).all()
        return [
            RankItem(str(row[0]), int(row[3]), str(row[1]), str(row[2]), str(row[4] or ""))
            for row in rows
        ]

    @classmethod
    @with_read_session
    async def get_global_summary(
        cls,
        session: AsyncSession,
        start_date: Optional[str],
        end_date: Optional[str],
    ) -> RankSummary:
        """全局发言汇总：发言人数与发言总条数。"""
        conditions = _date_conditions(cls.stat_date, start_date, end_date)
        stmt = select(
            func.count(func.distinct(cls.user_id)),
            func.coalesce(func.sum(cls.count), 0),
        ).where(*conditions)
        row = (await session.execute(stmt)).one()
        return RankSummary(total=int(row[1]), speakers=int(row[0]))

    @classmethod
    @with_read_session
    async def get_group_rank(
        cls,
        session: AsyncSession,
        start_date: Optional[str],
        end_date: Optional[str],
        limit: int,
    ) -> list[GroupRankItem]:
        """分群排行：各群发言总量排行。"""
        total = func.sum(cls.count).label("total")
        speakers = func.count(func.distinct(cls.user_id)).label("speakers")
        conditions = _date_conditions(cls.stat_date, start_date, end_date)
        stmt = (
            select(cls.group_id, total, speakers)
            .where(*conditions)
            .group_by(cls.group_id)
            .order_by(total.desc(), cls.group_id.asc())
            .limit(limit)
        )
        rows = (await session.execute(stmt)).all()
        return [GroupRankItem(str(row[0]), int(row[1]), int(row[2])) for row in rows]

    @classmethod
    @with_read_session
    async def get_user_count(
        cls,
        session: AsyncSession,
        group_id: str,
        user_id: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        bot_id: Optional[str] = None,
        bot_self_id: Optional[str] = None,
    ) -> int:
        """某用户在某群的发言条数；不传日期即全部历史，传 Bot 条件时只统计该 Bot。"""
        conditions = [cls.group_id == group_id, cls.user_id == user_id]
        if bot_id is not None:
            conditions.append(cls.bot_id == bot_id)
        if bot_self_id is not None:
            conditions.append(cls.bot_self_id == bot_self_id)
        conditions.extend(_date_conditions(cls.stat_date, start_date, end_date))
        stmt = select(func.coalesce(func.sum(cls.count), 0)).where(*conditions)
        return int((await session.execute(stmt)).scalar_one())

    @classmethod
    @with_read_session
    async def get_latest_nicknames(
        cls,
        session: AsyncSession,
        user_ids: Sequence[str],
        group_id: Optional[str] = None,
    ) -> dict[str, str]:
        """取每个用户最近一次被记录到的昵称；传 group_id 时只看该群内的记录。"""
        if not user_ids:
            return {}
        conditions = [cls.user_id.in_(list(dict.fromkeys(user_ids)))]
        if group_id is not None:
            conditions.append(cls.group_id == group_id)
        stmt = select(cls.user_id, cls.nickname).where(*conditions).order_by(cls.stat_date.desc(), cls.last_time.desc())
        rows = (await session.execute(stmt)).all()
        names: dict[str, str] = {}
        for row in rows:
            uid = str(row[0])
            name = str(row[1])
            if uid not in names and name:
                names[uid] = name
        return names

    @classmethod
    @with_session
    async def clear_all(cls, session: AsyncSession) -> int:
        """清空全部发言统计，返回删除的每日统计行数。"""
        result = await session.execute(delete(cls))
        return int(result.rowcount or 0)


async def get_user_avatar_urls(user_ids: Sequence[str]) -> dict[str, str]:
    """从 GsCore 的 CoreUser 表读取用户头像 URL（取最近一条）。

    CoreUser 不可用或查询失败时返回空字典，调用方自行退回按 QQ 号拼接头像地址。
    """
    ids = [str(uid) for uid in dict.fromkeys(user_ids) if str(uid or "").strip()]
    if not ids:
        return {}
    try:
        from gsuid_core.utils.database import base_models
        from gsuid_core.utils.database.models import CoreUser
    except Exception:
        return {}

    maker = getattr(base_models, "async_maker", None)
    if maker is None:
        return {}
    try:
        async with maker() as session:
            stmt = (
                select(CoreUser.user_id, CoreUser.user_icon)
                .where(CoreUser.user_id.in_(ids), CoreUser.user_icon.is_not(None))
                .order_by(CoreUser.id.desc())
            )
            rows = (await session.execute(stmt)).all()
    except Exception:
        return {}

    urls: dict[str, str] = {}
    for row in rows:
        uid = str(row[0])
        icon = str(row[1] or "").strip()
        if icon and icon != "1" and icon.startswith(("http://", "https://")):
            urls.setdefault(uid, icon)
    return urls


@site.register_admin
class SpeechRankDailyAdmin(GsAdminModel):
    pk_name = "id"
    page_schema = PageSchema(label="发言榜数据", icon="fa fa-bar-chart")
    model = SpeechRankDaily


def _schema_snapshot(sync_conn) -> Optional[dict]:
    """读取当前表结构；表不存在时返回 None。"""
    inspector = inspect(sync_conn)
    table_name = SpeechRankDaily.__tablename__
    if not inspector.has_table(table_name):
        return None

    columns = {column["name"] for column in inspector.get_columns(table_name)}
    constraints: list[tuple[str, tuple[str, ...]]] = []
    indexes: list[tuple[str, tuple[str, ...]]] = []
    seen: set[tuple[str, tuple[str, ...]]] = set()

    for item in inspector.get_unique_constraints(table_name):
        name = str(item.get("name") or "")
        cols = tuple(str(c) for c in (item.get("column_names") or ()))
        if cols and (name, cols) not in seen:
            seen.add((name, cols))
            constraints.append((name, cols))
    for item in inspector.get_indexes(table_name):
        if not item.get("unique"):
            continue
        name = str(item.get("name") or "")
        cols = tuple(str(c) for c in (item.get("column_names") or ()))
        if cols and (name, cols) not in seen:
            seen.add((name, cols))
            indexes.append((name, cols))
    return {"columns": columns, "constraints": constraints, "indexes": indexes}


def _has_target_unique(snapshot: dict) -> bool:
    expected = set(_UNIQUE_KEY_COLUMNS)
    for _, cols in [*snapshot["constraints"], *snapshot["indexes"]]:
        if set(cols) == expected:
            return True
    return False


def _plain_identifier(name: str) -> str:
    """迁移仅使用自建/框架生成的索引名，过滤掉异常字符后再拼进 DDL。"""
    return "".join(ch for ch in name if ch.isalnum() or ch == "_")


async def _migrate_sqlite(session: AsyncSession, columns: set[str], snapshot: dict) -> None:
    """SQLite 无法删除表级唯一约束，按「旧表改名 -> 建新表 -> 拷贝 -> 删旧表」重建。"""
    conn = await session.connection()
    if "bot_id" in columns and "bot_self_id" in columns and _has_target_unique(snapshot):
        # 唯一键已是新版，只缺新增的 bot_name 列时直接补列即可
        if "bot_name" not in columns:
            await conn.execute(
                text(
                    f"ALTER TABLE speechrank_daily ADD COLUMN bot_name VARCHAR({BOT_NAME_MAX_LEN}) NOT NULL DEFAULT ''"
                )
            )
        return

    await conn.execute(text("DROP INDEX IF EXISTS ix_speechrank_group_date"))
    await conn.execute(text("DROP INDEX IF EXISTS ix_speechrank_user_date"))
    await conn.execute(text("ALTER TABLE speechrank_daily RENAME TO speechrank_daily_legacy"))
    await conn.run_sync(lambda sync_conn: SpeechRankDaily.__table__.create(sync_conn, checkfirst=False))
    bot_id_expr = "bot_id" if "bot_id" in columns else "''"
    bot_self_id_expr = "bot_self_id" if "bot_self_id" in columns else "''"
    bot_name_expr = "bot_name" if "bot_name" in columns else "''"
    await conn.execute(
        text(
            "INSERT INTO speechrank_daily "
            "(stat_date, group_id, user_id, nickname, count, last_time, bot_id, bot_self_id, bot_name) "
            f"SELECT stat_date, group_id, user_id, nickname, count, last_time, "
            f"{bot_id_expr}, {bot_self_id_expr}, {bot_name_expr} "
            "FROM speechrank_daily_legacy"
        )
    )
    await conn.execute(text("DROP TABLE speechrank_daily_legacy"))


async def _migrate_alter(session: AsyncSession, db_type: str, snapshot: dict) -> None:
    """MySQL / PostgreSQL：补列并替换唯一键。"""
    conn = await session.connection()
    columns: set[str] = snapshot["columns"]
    if "bot_id" not in columns:
        await conn.execute(
            text(f"ALTER TABLE speechrank_daily ADD COLUMN bot_id VARCHAR({BOT_FIELD_MAX_LEN}) NOT NULL DEFAULT ''")
        )
    if "bot_self_id" not in columns:
        await conn.execute(
            text(
                f"ALTER TABLE speechrank_daily ADD COLUMN bot_self_id VARCHAR({BOT_FIELD_MAX_LEN}) NOT NULL DEFAULT ''"
            )
        )
    if "bot_name" not in columns:
        await conn.execute(
            text(f"ALTER TABLE speechrank_daily ADD COLUMN bot_name VARCHAR({BOT_NAME_MAX_LEN}) NOT NULL DEFAULT ''")
        )

    if _has_target_unique(snapshot):
        return

    for name, cols in snapshot["constraints"]:
        if set(cols) == set(_UNIQUE_KEY_COLUMNS):
            continue
        safe = _plain_identifier(name)
        if not safe:
            continue
        if db_type == "postgresql":
            await conn.execute(text(f'ALTER TABLE speechrank_daily DROP CONSTRAINT IF EXISTS "{safe}"'))
        else:
            await conn.execute(text(f"ALTER TABLE speechrank_daily DROP INDEX {safe}"))
    for name, cols in snapshot["indexes"]:
        if set(cols) == set(_UNIQUE_KEY_COLUMNS):
            continue
        safe = _plain_identifier(name)
        if not safe:
            continue
        if db_type == "postgresql":
            await conn.execute(text(f'DROP INDEX IF EXISTS "{safe}"'))
        else:
            await conn.execute(text(f"ALTER TABLE speechrank_daily DROP INDEX {safe}"))

    column_sql = ", ".join(_UNIQUE_KEY_COLUMNS)
    if db_type == "postgresql":
        await conn.execute(text(f"ALTER TABLE speechrank_daily ADD CONSTRAINT {UNIQUE_KEY_NAME} UNIQUE ({column_sql})"))
    else:
        await conn.execute(text(f"ALTER TABLE speechrank_daily ADD UNIQUE INDEX {UNIQUE_KEY_NAME} ({column_sql})"))


@on_core_start_before(priority=0)
@on_core_start(priority=5)
async def migrate_speechrank_schema() -> None:
    """启动 / 热重载时自动建表，并补齐新版结构（Bot 归属列、Bot 名称列、新唯一键）。"""
    from gsuid_core.utils.database import base_models

    maker = getattr(base_models, "async_maker", None)
    if maker is None:
        return

    db_type = str(database_config.get_config("db_type").data).strip().lower()
    try:
        async with maker() as session:
            conn = await session.connection()
            snapshot = await conn.run_sync(_schema_snapshot)
            if snapshot is None:
                # 运行中首次安装 / 热重载：建表钩子不会自动重跑，这里补建
                await conn.run_sync(lambda sync_conn: SpeechRankDaily.__table__.create(sync_conn, checkfirst=True))
                await session.commit()
                logger.info("[GsSpeechRank] 发言榜数据表已自动创建")
                return
            columns: set[str] = snapshot["columns"]
            if {"bot_id", "bot_self_id", "bot_name"} <= columns and _has_target_unique(snapshot):
                return

            if db_type in ("mysql", "postgresql"):
                await _migrate_alter(session, db_type, snapshot)
            else:
                await _migrate_sqlite(session, columns, snapshot)
            await session.commit()
            logger.info("[GsSpeechRank] 发言榜数据表已升级（Bot 归属列 / Bot 名称列 / 唯一键）")
    except Exception as exc:
        logger.warning(f"[GsSpeechRank] 发言榜数据表初始化失败，请检查数据库结构: {exc}")
