"""GsSpeechRank 发言榜插件。

- 声明插件级配置（前缀 / 别名）
- 依次导入各业务子包，触发命令、配置、数据库模型的注册
"""

from gsuid_core.sv import Plugins

Plugins(
    name="GsSpeechRank",
    force_prefix=[],
    allow_empty_prefix=True,
)

from . import speechrank_board, speechrank_config, speechrank_record  # noqa: E402, F401
