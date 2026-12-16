"""Single source of truth for the bridge version and its bastion compatibility.

The bridge is launched by a bastion client (currently ``OMClientPlus``) that
passes SecureCRT-style session arguments; ``params.py`` implements that format.
A bridge build is therefore only known-good for the client version it was
actually verified against, so the version string carries both halves::

    1.4.0-om6.0.7.0
    └─┬─┘└─────┬─────┘
   bridge   bastion client

The main-window log pane, ``GET /health`` and the release tag all read
from this module, so a version bump or a re-target stays a one-file change.
"""

from __future__ import annotations

from typing import Any, Dict, List

#: Bridge version. Bump this whenever the bridge code or behaviour changes.
BRIDGE_VERSION = "1.4.0"

#: Bastion client this build was verified against.
BASTION_CLIENT_NAME = "OMClientPlus"
BASTION_CLIENT_VERSION = "6.0.7.0"

#: Support statement shown in the main-window log pane and repeated in the documentation.
BASTION_CLIENT_STATUS = "已验证稳定运行"

#: ``OMClientPlus 6.0.7.0`` — for prose and log output.
BASTION_TARGET = f"{BASTION_CLIENT_NAME} {BASTION_CLIENT_VERSION}"

#: Full version marker, e.g. ``1.4.0-om6.0.7.0``.
VERSION = f"{BRIDGE_VERSION}-om{BASTION_CLIENT_VERSION}"

# 备注（2026-10-31）：1.1.0 = 危险操作兜底（command_guard.py）+ 执行通道修复——
# 空输出不再被当成登录横幅重跑、先读完输出再取退出码、shell 包装改「临时文件 + 单行
# 收尾」（read 不再误读内部行）、输入不再被命令锁阻塞、统一 sendall 防截断、标记跨包
# 完整解析；流式路径同样识别登录横幅但按总长度判定，且用增量解码器保证中文不跨包损坏。
# 客户端 6.0.7.0 传参形态未变，参数解析未改动。
#
# 备注（2026-12-16）：1.2.0 = 用当前会话的隧道地址与凭据拉起本机 FileZilla
# （filezilla.py + POST /open_filezilla），解决桥接器没有文件传输界面的问题。
#
# 备注（2026-12-16）：1.3.0 = 新增可单独打开的图形化控制面板（panel.py），
# 面板内选择 FileZilla 路径、设置是否自动打开、手动打开，以及展示连接信息；
# 双击 EXE / 无参数启动时只打开面板，不建立 SSH 和本地 API。
#
# 备注（2026-12-16）：1.4.0 = 改为窗口化 EXE（取消独立 CMD 控制台），
# 主窗口底部新增黑色日志区，捕获启动日志、AI 指令日志与 Flask/Werkzeug 输出。


def version_lines() -> List[str]:
    """Return the human-readable version block used by ``--version``."""
    return [
        f"桥接器版本   : {BRIDGE_VERSION}",
        f"完整版本号   : {VERSION}",
        f"适用堡垒机   : {BASTION_TARGET}（{BASTION_CLIENT_STATUS}）",
    ]


def health_fields() -> Dict[str, Any]:
    """Return the version fields added to the ``GET /health`` response."""
    return {
        "version": VERSION,
        "bridge_version": BRIDGE_VERSION,
        "bastion": {
            "client": BASTION_CLIENT_NAME,
            "version": BASTION_CLIENT_VERSION,
        },
    }
