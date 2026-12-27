# GsSpeechRank · GsCore 发言榜插件

一个零额外依赖的 [GsCore](https://github.com/Genshin-bots/gsuid_core) 群发言统计插件：被动记录每条群消息，按 **群 / 用户 / 日期 / Bot** 累计发言数，提供本群榜、全服总榜、群排行与个人统计；多 Bot 场景下每条发言计入实际接收它的 Bot，并在榜单里标注所属 Bot。榜单默认渲染为 PNG 图片发送（Pillow 随 GsCore 自带），缺少依赖或渲染异常时自动回退为纯文本。

## 功能一览

| 命令 | 说明 | 默认时间范围 |
| --- | --- | --- |
| `发言榜` / `发言榜 时间范围` | **本群榜**：当前群内成员的发言排行（分用户，标注所属 Bot） | 配置项「发言榜默认时间范围」（默认今日） |
| `发言总榜` / `发言总榜 时间范围` | **总排行**：全服用户发言总排行（跨群汇总到用户，标注所属 Bot） | 总榜（全部历史） |
| `发言群榜` / `群发言榜` / `[时间范围]` | **分群排行**：各群发言总量排行 | 总榜（全部历史） |
| `我的发言` | 查看自己在当前群、当前 Bot 下的 今日 / 本周 / 本月 / 总计 发言数 | — |
| `发言榜 帮助` | 输出使用说明（`帮助` / `help` / `说明` / `?` 均可） | — |
| `清空发言榜 确认` | 清空全部发言统计（仅主人可用，需带 `确认` 二次确认） | — |

**时间范围参数**：`今日` / `昨日` / `本周` / `本月` / `总榜`（也接受 `今天`、`昨天`、`周`、`月`、`总`、`全部`、`历史` 等别名；`日榜`、`周榜`、`月榜` 同样识别）。

输出效果：`发言榜` / `发言总榜` / `发言群榜` / `我的发言` 默认发送一张 760px 宽的 PNG 卡片图（`preview/` 目录内有样例）：

| 本群发言榜 | 发言总榜 |
| --- | --- |
| ![本群发言榜](preview/group_board_today.png) | ![发言总榜](preview/global_board_all.png) |

| 发言群榜 | 我的发言 |
| --- | --- |
| ![发言群榜](preview/group_rank_week.png) | ![我的发言](preview/my_counts.png) |


- **榜单卡片**：纯白底 + 统一的蓝色几何点缀（角落柔光圆、左上 / 右上同心圆环、标题右侧星芒簇、标题右上与页脚右侧加号阵列、左下与右下点阵、页脚星点、左右边缘斜向短线）；条目为带轻微投影的圆角卡片；前三名金 / 银 / 铜徽章 + 浅色描边高亮，其余为浅灰序号；昵称超长自动截断；下方 chip 标注 `Bot 平台 · 机器人ID`，右侧显示条数，底部进度条按第一名的条数比例展示；页脚汇总人数与总条数。本群榜、总榜、群榜、我的发言四类卡片统一使用同一套蓝色主题。
- **我的发言**：四格统计卡（今日 / 本周 / 本月 / 总计），标题下标注当前群与 Bot。
- **空榜**：同样出图，显示「这个时间段本群还没有人发言…」等空态提示。
- 图片用 2 倍超采样后缩小，圆角与文字边缘干净；中文字体优先使用 GsCore 自带 `MiSans`（`gsuid_core.utils.fonts.fonts.core_font`），其次自动寻找系统 CJK 字体，也可在配置里指定字体文件。

回退文本示例（关闭 `use_image`、缺少 Pillow 或渲染异常时）：

```
📊 本群发言榜 · 本周
🗓 2026-12-21 ~ 2026-12-27
─────────────
🥇 李四（Bot OneBot · 200000001） —— 12 条
🥈 王五（Bot OneBot · 200000002） —— 6 条
🥉 张三（Bot OneBot · 200000001） —— 4 条
─────────────
共 3 人发言 · 合计 22 条
```

## 安装

1. 把整个 `GsSpeechRank/` 目录放到 `gsuid_core/plugins/` 下（**目录名保持 `GsSpeechRank`**，与 `Plugins(name=...)`、配置名一致）。
2. 重启 GsCore，或用主人账号在群里发送 `core重载插件GsSpeechRank`（也可在 Web 控制台重载插件）。
3. 在群里正常聊天即可开始统计，发送 `发言榜` 查看效果；若发 `发言榜` 毫无回应，先看启动日志里有没有 `{GsSpeechRank} 就绪`，确认插件真的装进了正在运行的那个 GsCore 的 `plugins/` 目录。

插件不需要额外 pip 依赖（图片渲染用的 Pillow 是 GsCore 自身的依赖）。数据表 `speechrank_daily` 在启动时由 `create_all` 自动创建；**运行中热安装/重载**（未重启）时，插件会在重载后的启动钩子里补建表并跑结构迁移，所以首次装载后直接发命令即可，无需重启。

## 配置项

Web 控制台 → 插件配置 → `GsSpeechRank`：

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `enable` | 开关 | 开 | 关闭后不再记录新的群发言，已有数据保留 |
| `rank_size` | 整数（≤30） | `10` | 发言榜 / 发言总榜 / 发言群榜 展示前 N 名 |
| `default_period` | 枚举 | `今日` | 只发 `发言榜` 不带参数时的默认时间范围，可选 `今日 / 本周 / 本月 / 总榜` |
| `use_image` | 开关 | 开 | 榜单以图片发送；关闭后改为纯文本 |
| `font_path` | 字符串 | 空 | 可选，支持中文的 ttf/ttc/otf 绝对路径；留空自动选择（GsCore 自带 MiSans → 系统 CJK 字体） |

配置文件位于 `data/GsSpeechRank/config.json`。

## 数据表

`speechrank_daily`：一行 = 某天 / 某群 / 某用户 / 某 Bot 的发言条数，已注册到 Web 控制台「发言榜数据」页，可直接筛选查看。

| 字段 | 说明 |
| --- | --- |
| `stat_date` | 统计日期 `YYYY-MM-DD`（服务器本地时区） |
| `group_id` | 群 ID |
| `user_id` | 用户 ID |
| `bot_id` | 接收消息的 Bot 平台 / 适配器标识（`ev.bot_id`） |
| `bot_self_id` | 接收消息的 Bot 账号标识（`ev.bot_self_id`） |
| `nickname` | 最近一次发言时记录的群名片 / 昵称（最多 96 字） |
| `count` | 当天发言条数 |
| `last_time` | 最后一次发言的 Unix 时间戳 |

唯一约束 `(stat_date, group_id, user_id, bot_id, bot_self_id)`，写入使用 `INSERT ... ON CONFLICT / ON DUPLICATE KEY UPDATE` 原子累加，兼容 SQLite / MySQL / PostgreSQL（按 GsCore 数据库配置 `database_config` 的 `db_type` 切换方言）。

从旧版（唯一键只有 `stat_date / group_id / user_id`）升级时，插件会在 `on_core_start_before` 阶段自动补 `bot_id`、`bot_self_id` 两列并重建唯一键：旧数据保留并归入「未知 Bot」；SQLite 通过重建表完成，MySQL / PostgreSQL 通过 `ALTER TABLE` 完成，重复启动不会重复迁移。

## 说明与注意

- **只统计群消息**：私聊消息不计入统计；本群榜与 `我的发言` 必须在群内使用，`发言总榜` / `发言群榜` 支持私聊查询。
- **机器人自身消息与空用户 ID** 会被忽略；昵称优先取群名片 `card`，其次 `nickname`，取不到时显示 `用户 <ID>`。
- **展示昵称**：本群榜取该群内最近一次记录到的昵称，总榜取全局最近一次记录到的昵称；同一时间段出现多名用户时按「发言数降序、用户 ID 升序、Bot 标识升序」稳定排序。
- **多 Bot 归属**：每条消息按收到它的 Bot（`ev.bot_id` + `ev.bot_self_id`）分别计数，本群榜与总榜按「用户 + Bot」分行展示，形如 `（Bot OneBot · 200000001）`；`发言群榜` 仍按群汇总所有 Bot；`我的发言` 只统计当前接待命令的 Bot。若 Bot 标识缺失（如旧数据），展示为「Bot 未知」；仅有 `bot_id` 时展示该平台标识。
- **图片渲染**：所有榜单在后台线程里绘制，不阻塞事件循环；行数 1~30、昵称超长、六位数以上的条数都能正常出图。渲染失败只记录警告并回退文本，不会让命令报错。`帮助` 与错误提示（如时间范围看不懂、私聊查询本群榜）仍为文本。
- **周起始为周一**，日期边界按服务器本地时间 `00:00` 划分。
- 消息计数走 `on_message` 被动监听：所有群消息（包括触发其他插件的命令）都会计 1 条，且不会回复或打断任何命令。
- 同一群接入多个 Bot 时，每条消息会计入实际接收它的 Bot 名下，用户在不同 Bot 下分别排行；如果多个 Bot 都同时收到同一条群消息，各自榜单都会计入这条消息，但不会再混进同一个 Bot 的计数。
- 清空操作不可恢复，仅 `user_pm == 0`（主人）可触发。

## 目录结构

```
GsSpeechRank/
├── __init__.py / __nest__.py          # 外层标记（嵌套加载）
├── pyproject.toml / ruff.toml / README.md
└── GsSpeechRank/
    ├── __init__.py                     # Plugins(name="GsSpeechRank", allow_empty_prefix=True)
    ├── __full__.py / version.py
    ├── speechrank_config/              # CONFIG_DEFAULT + StringConfig
    ├── speechrank_record/              # on_message 被动统计
    ├── speechrank_board/               # 命令处理 / 时间范围解析 / 文本渲染 render.py / 图片渲染 image.py
    └── utils/database/models.py        # SpeechRankDaily 表 + 查询 + WebConsole 管理页
```
