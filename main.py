"""Entry point for the TianYue SSH Bridge executable.

Workflow:
    1. Parse the command line arguments passed by the TianYue gateway.
    2. Load the JSON configuration (listening port, log level, etc.).
    3. Initialize the logger so every argument and decision is recorded.
    4. Connect to the target Linux server through Paramiko.
    5. Start the local Flask/SocketIO API so the AI assistant can drive the shell.
    6. Keep the process alive until the user closes it.

The module is deliberately defensive: malformed arguments from 天玥 are logged
and reported, but the process stays alive long enough for the health endpoint
to explain what happened.
"""

from __future__ import annotations

import json
import os
import re
import socket
import sys
import threading
import time
import traceback
import warnings
from typing import Any, Dict, List, Optional, Tuple

# Suppress noisy deprecation warnings from older Paramiko / cryptography
# combinations (e.g. TripleDES warnings).  They do not affect functionality.
warnings.filterwarnings("ignore", category=DeprecationWarning)
try:
    from cryptography.utils import CryptographyDeprecationWarning
    warnings.filterwarnings("ignore", category=CryptographyDeprecationWarning)
except ImportError:
    pass

from command_guard import CommandGuard
from connection import ConnectionParams
from config import as_bool, load_config
from filezilla import FileZillaLaunchError, FileZillaLauncher
from logger import (
    get_app_dir,
    get_log_path,
    get_logger,
    log_blank_line,
    log_console,
    setup_logging,
)
from params import parse_args
from ssh_client import SSHBridge
from version import (
    BASTION_CLIENT_STATUS,
    BASTION_TARGET,
    BRIDGE_VERSION,
    VERSION,
    version_lines,
)
from api_server import start_api
import ui_log


# Default configuration values.  These are overridden by %LOCALAPPDATA%\sshbridge\TianYueSSHBridge\config.json.
DEFAULT_CONFIG: Dict[str, Any] = {
    "api_host": "127.0.0.1",
    "api_port": 8765,
    "ssh_connect_timeout": 15,
    "retry_connect": True,
    "retry_max_attempts": 3,
    "retry_delay_seconds": 2,
    "exit_on_connect_failure": False,
    "log_level": "INFO",
    "console_log": True,
    "console_verbose": False,
    "console_output_limit": 12000,
}


#: Local-only flags answered before the gateway parser runs, so a maintainer can
#: ask the EXE which bastion version it was built for.  The gateway never passes
#: them, and they are only honoured as the sole argument.
VERSION_FLAGS = {"--version", "-V"}


def merge_config(user_config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge user config over defaults."""
    merged = dict(DEFAULT_CONFIG)
    if user_config:
        merged.update(user_config)
    return merged


def _mask_password(value: Any) -> Any:
    """Replace password-like strings with a mask for safe logging."""
    if isinstance(value, str) and value:
        return "***"
    return value


def _mask_inline_secret(value: str) -> str:
    """Redact credentials embedded in an option or SSH-style URL."""
    option_match = re.match(
        r"(?i)^(--(?:password|passwd|pass|token|secret|api[-_]?key)"
        r"|/(?:password|pass|token|secret|p))=(.*)$",
        value,
    )
    if option_match:
        return f"{option_match.group(1)}=***"

    credential_match = re.match(
        r"(?i)^(ssh://)?([^/@:\s]+):([^@\s]*)@(.+)$",
        value,
    )
    if credential_match:
        scheme = credential_match.group(1) or ""
        return f"{scheme}{credential_match.group(2)}:***@{credential_match.group(4)}"
    return value


def _mask_argv(argv: List[str]) -> List[str]:
    """Mask values that follow known password-like flags in argv."""
    masked: List[str] = []
    skip_next = False
    for token in argv:
        if skip_next:
            masked.append("***")
            skip_next = False
            continue
        lower = token.lower()
        if lower in {
            "/p", "/password", "/pass", "/token", "/secret",
            "--password", "--passwd", "--pass", "--token", "--secret",
            "--api-key", "--api_key", "--apikey",
        }:
            masked.append(token)
            skip_next = True
        else:
            masked.append(_mask_inline_secret(token))
    return masked


def _sanitize_diagnostics(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Return a recursively sanitized copy of parser diagnostics."""

    def sanitize(value: Any, key: str = "") -> Any:
        key_lower = key.lower()
        sensitive_key = key_lower in {"p", "pass", "pwd", "api_key", "apikey"} or any(
            marker in key_lower
            for marker in ("password", "passwd", "secret", "token", "credential")
        )
        if sensitive_key:
            return _mask_password(value)
        if isinstance(value, dict):
            return {
                item_key: sanitize(item_value, str(item_key))
                for item_key, item_value in value.items()
            }
        if isinstance(value, list):
            if key_lower.endswith("argv"):
                return _mask_argv([str(item) for item in value])
            return [sanitize(item) for item in value]
        if isinstance(value, str):
            return _mask_inline_secret(value)
        return value

    return sanitize(raw)


def _display_value(value: Any) -> str:
    """Format a value for the live log pane without exposing credentials."""
    if value is None or value == "" or value == {} or value == []:
        return "（未提供）"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _version_text() -> str:
    lines = ["天玥堡垒机 SSH 桥接器"]
    lines.extend(f"    {line}" for line in version_lines())
    return "\n".join(lines) + "\n"


def _ancestor_process_ids(limit: int = 16) -> List[int]:
    """Return this process's ancestor PIDs on Windows, nearest first."""
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        from ctypes import wintypes

        class _ProcessEntry32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_ProcessEntry32W),
        ]
        kernel32.Process32FirstW.restype = wintypes.BOOL
        kernel32.Process32NextW.argtypes = kernel32.Process32FirstW.argtypes
        kernel32.Process32NextW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
        invalid = ctypes.c_void_p(-1).value
        if not snapshot or snapshot == invalid:
            return []

        parents: Dict[int, int] = {}
        entry = _ProcessEntry32W()
        entry.dwSize = ctypes.sizeof(_ProcessEntry32W)
        try:
            if kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
                while True:
                    pid = int(entry.th32ProcessID)
                    parents[pid] = int(entry.th32ParentProcessID)
                    if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                        break
        finally:
            kernel32.CloseHandle(snapshot)

        ancestors: List[int] = []
        seen = {os.getpid()}
        pid = os.getpid()
        for _ in range(limit):
            parent = parents.get(pid, 0)
            if not parent or parent in seen:
                break
            seen.add(parent)
            ancestors.append(parent)
            pid = parent
        return ancestors
    except Exception:
        return []


def _write_version_to_parent_console(text: str) -> bool:
    """Best-effort Unicode output for a windowed build started from a shell."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.AttachConsole.argtypes = [wintypes.DWORD]
        kernel32.AttachConsole.restype = wintypes.BOOL
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        kernel32.WriteConsoleW.argtypes = [
            wintypes.HANDLE,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.c_void_p,
        ]
        kernel32.WriteConsoleW.restype = wintypes.BOOL

        # A one-file PyInstaller windowed build has a bootloader parent with
        # no console.  Walk up the parent chain so a terminal ancestor can
        # still receive ``--version`` output.
        candidates = _ancestor_process_ids() or [0xFFFFFFFF]
        for candidate in candidates:
            if not kernel32.AttachConsole(candidate):
                continue
            try:
                handle = kernel32.CreateFileW(
                    "CONOUT$", 0x40000000, 0x00000002, None, 3, 0, None
                )
                invalid = ctypes.c_void_p(-1).value
                if not handle or handle == invalid:
                    continue
                written = wintypes.DWORD(0)
                try:
                    if kernel32.WriteConsoleW(
                        handle, text, len(text), ctypes.byref(written), None
                    ):
                        return True
                finally:
                    kernel32.CloseHandle(handle)
            finally:
                kernel32.FreeConsole()
        return False
    except Exception:
        return False


def print_version() -> None:
    """Print the version marker used by ``--version`` and support tickets."""
    text = _version_text()
    stream = sys.stdout
    if stream is not None:
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
        try:
            stream.write(text)
            stream.flush()
            return
        except Exception:
            pass
    _write_version_to_parent_console(text)


def _display_startup(argv: List[str], guard_enabled: bool = True) -> None:
    """Show the bridge banner, version marker, and sanitized gateway arguments."""
    log_blank_line()
    log_console("╔══════════════════════════════════════════════════════════╗")
    log_console("║              天玥堡垒机 SSH 桥接器                       ║")
    log_console("║     TianYue Bastion SSH Bridge · 本机安全桥接模式        ║")
    log_console("╚══════════════════════════════════════════════════════════╝")
    log_console("    桥接器版本   : %s", BRIDGE_VERSION)
    log_console("    完整版本号   : %s", VERSION)
    log_console("    适用堡垒机   : %s（%s）", BASTION_TARGET, BASTION_CLIENT_STATUS)
    log_console("    危险操作     : 本地拦截%s", "已开启" if guard_enabled else "已关闭")
    log_blank_line()
    log_console(">>> 天玥传入参数（敏感字段已脱敏） | 共 %d 项", len(argv))
    safe_argv = _mask_argv(argv)
    if not safe_argv:
        log_console("    （未收到命令行参数）")
    else:
        for index, value in enumerate(safe_argv, start=1):
            log_console("    [%02d] %s", index, value)
    log_blank_line()


def _display_connection_params(params: ConnectionParams) -> None:
    """Show parsed connection fields with passwords represented by status only."""
    auth_methods: List[str] = []
    if params.password:
        auth_methods.append("密码（已接收，内容已隐藏）")
    if params.key_path:
        auth_methods.append("私钥")
    if not auth_methods:
        auth_methods.append("未提供凭证")

    safe_extra = _sanitize_diagnostics({"extra": params.extra}).get("extra", {})
    log_console(">>> 已解析连接参数")
    log_console("    目标服务器 : %s", _display_value(params.host))
    log_console("    SSH 端口   : %s", _display_value(params.port))
    log_console("    登录用户   : %s", _display_value(params.username))
    log_console("    连接协议   : %s", _display_value(params.protocol))
    log_console("    认证方式   : %s", " + ".join(auth_methods))
    log_console("    私钥路径   : %s", _display_value(params.key_path))
    log_console("    堡垒地址   : %s", _display_value(params.bastion_host))
    log_console("    扩展参数   : %s", _display_value(safe_extra))
    log_blank_line()


def _display_api_endpoint(host: str, port: int, filezilla_available: bool = False) -> None:
    """Show the local endpoint and useful discovery locations."""
    endpoint = f"http://{host}:{port}"
    log_console("✓ 本地桥接 API 已配置")
    log_console("    服务地址   : %s", endpoint)
    log_console("    健康检查   : %s/health", endpoint)
    if filezilla_available:
        log_console("    打开 FileZilla : POST %s/open_filezilla", endpoint)
    log_console("    端口文件   : %s", get_app_dir() / "active_port.txt")
    log_console("    文件日志   : %s", get_log_path())
    log_console("    当前状态   : 等待 AI 或脚本发送指令")
    log_blank_line()


def parse_command_line(argv: List[str]) -> Tuple[Optional[ConnectionParams], Dict[str, Any], Optional[str]]:
    """Parse the gateway arguments and return (params, raw_args, error_message).

    Any exception is caught and returned as an error string so the process can
    log diagnostics instead of crashing silently.
    """
    try:
        params, raw = parse_args(argv)
        return params, raw, None
    except Exception as exc:
        return None, {}, f"parse_args failed: {exc}\n{traceback.format_exc()}"


def _find_available_port(host: str, start_port: int, max_attempts: int = 10) -> int:
    """Return the first available port starting from ``start_port``.

    If the configured port is already in use (e.g. another bridge instance is
    running), increment the port until a free one is found.
    """
    for port in range(start_port, start_port + max_attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    logger.warning(
        "Could not find a free port in range %d-%d; falling back to %d",
        start_port,
        start_port + max_attempts - 1,
        start_port,
    )
    return start_port


def connect_with_retries(
    bridge: SSHBridge,
    timeout: int,
    max_attempts: int,
    delay: int,
) -> bool:
    """Try to establish the SSH connection with a small retry loop."""
    for attempt in range(1, max_attempts + 1):
        logger.info("SSH connect attempt %d/%d (timeout=%d)", attempt, max_attempts, timeout)
        log_console(">>> 正在连接 SSH | 第 %d/%d 次 | 超时 %d 秒", attempt, max_attempts, timeout)
        try:
            if bridge.connect(timeout=timeout):
                logger.info("SSH connected successfully")
                log_console(
                    "✓ SSH 连接成功 | %s@%s:%s",
                    bridge.params.username,
                    bridge.params.host,
                    bridge.params.port,
                )
                log_blank_line()
                return True
        except Exception as exc:
            logger.exception("SSH connect attempt %d failed: %s", attempt, exc)
        if attempt < max_attempts:
            logger.info("Retrying SSH connection in %d seconds...", delay)
            time.sleep(delay)
    logger.error("SSH connection failed after %d attempts", max_attempts)
    log_console(
        "! SSH 连接失败 | 已尝试 %d 次，API 将以诊断模式继续启动",
        max_attempts,
        level=40,
    )
    log_blank_line()
    return False


def _auto_open_filezilla(launcher: FileZillaLauncher) -> None:
    """Open FileZilla once after the SSH tunnel is established.

    A missing/unlaunchable FileZilla must never stop the bridge or its API.
    """
    try:
        result = launcher.launch()
    except FileZillaLaunchError as exc:
        logger.warning("FileZilla auto-open failed: %s", exc)
        log_console("! 自动打开 FileZilla 失败 | %s", exc, level=30)
        return
    except Exception as exc:  # noqa: BLE001 - never break the bridge
        logger.exception("Unexpected error while opening FileZilla: %s", exc)
        log_console("! 自动打开 FileZilla 失败 | %s", exc, level=30)
        return
    log_console(
        "✓ 已自动打开本机 FileZilla | %s@%s",
        result.get("username") or "?",
        result.get("endpoint") or "?",
    )
    log_blank_line()


def _run_standalone_panel(config: Dict[str, Any]) -> int:
    """Open the control panel by itself (double-click / no gateway args)."""
    try:
        from panel import ControlPanel

        ControlPanel(config_values=config).run()
    except Exception as exc:  # noqa: BLE001 - report instead of silent exit
        logger.exception("Control panel failed: %s", exc)
        log_console("! 控制面板启动失败 | %s", exc, level=40)
        return 1
    return 0


def _run_api_server(**kwargs: Any) -> None:
    """Thread target around ``start_api`` so API failures are logged."""
    try:
        start_api(**kwargs)
    except Exception as exc:  # noqa: BLE001
        logger.exception("API server exited with error: %s", exc)


def _run(argv: List[str]) -> int:
    """Run the bridge/panel after the console-mode early exits."""
    # Load config before setting up logging because it may contain log_level.
    user_config = load_config()
    config = merge_config(user_config)

    # Initialize logging to %LOCALAPPDATA%\sshbridge\TianYueSSHBridge\logs\bridge.log.
    setup_logging(
        level=config.get("log_level", "INFO"),
        max_bytes=int(config.get("log_max_bytes", 10 * 1024 * 1024)),
        backup_count=int(config.get("log_backup_count", 5)),
        console=bool(config.get("console_log", True)),
        console_verbose=bool(config.get("console_verbose", False)),
        console_colors=True,
    )
    global logger
    logger = get_logger(__name__)

    # No gateway arguments means the EXE was opened by itself (for example by
    # double-clicking it).  Show the control panel only: no SSH connection and
    # no local API should be created in this mode.
    if not argv:
        logger.info("No gateway arguments; opening standalone control panel")
        return _run_standalone_panel(config)

    # 内部危险操作兜底：桥接器与 API 共用同一实例（见 command_guard.py）。
    command_guard = CommandGuard.from_config(config)

    _display_startup(argv, command_guard.enabled)

    logger.info("=" * 60)
    logger.info("TianYue SSH Bridge started")
    logger.info("Bridge version: %s | bastion: %s", VERSION, BASTION_TARGET)
    logger.info("Python version: %s", sys.version.replace("\n", " "))
    logger.info("Command line argument count: %d", len(argv))
    for idx, arg in enumerate(_mask_argv(argv), start=1):
        logger.info("  argv[%d] = %r", idx, arg)

    # Parse arguments passed by the TianYue gateway.
    params, raw_args, parse_error = parse_command_line(argv)
    if parse_error:
        logger.error("Failed to parse gateway arguments:\n%s", parse_error)
        # Still start the API server so diagnostics are reachable, but mark SSH as not connected.
        params = None

    if params is not None:
        _display_connection_params(params)
        safe_extra = _sanitize_diagnostics({"extra": params.extra}).get("extra", {})
        logger.info(
            "Parsed connection params: host=%s port=%s username=%s protocol=%s "
            "key_path=%s bastion=%s extra=%r",
            params.host,
            params.port,
            params.username,
            params.protocol,
            params.key_path,
            params.bastion_host,
            safe_extra,
        )
        for key, value in _sanitize_diagnostics(raw_args).items():
            logger.info("Raw/unknown argument: %s = %r", key, value)

    # Bridge and connect.
    bridge: Optional[SSHBridge] = None
    filezilla_launcher: Optional[FileZillaLauncher] = None
    connected = False
    if params is not None:
        try:
            bridge = SSHBridge(
                params,
                keepalive_enabled=bool(config.get("keepalive_enabled", True)),
                keepalive_interval_seconds=int(config.get("keepalive_interval_seconds", 60)),
                keepalive_command=str(config.get("keepalive_command", "ls")),
                command_guard=command_guard,
                prefer_shell=bool(config.get("ssh_prefer_shell", False)),
            )
            connected = connect_with_retries(
                bridge,
                timeout=int(config["ssh_connect_timeout"]),
                max_attempts=int(config["retry_max_attempts"]),
                delay=int(config["retry_delay_seconds"]),
            )
            if not connected and config.get("exit_on_connect_failure", False):
                logger.error("exit_on_connect_failure is true; shutting down")
                return 1
        except Exception as exc:
            logger.exception("Unexpected error creating SSH bridge: %s", exc)
            bridge = None
            connected = False

        if connected:
            try:
                filezilla_launcher = FileZillaLauncher(
                    params,
                    executable_path=config.get("filezilla_path", ""),
                    local_dir=config.get("filezilla_local_dir", ""),
                    remote_path=config.get("filezilla_remote_path", ""),
                    include_password=as_bool(
                        config.get("filezilla_include_password"), True
                    ),
                )
                if as_bool(config.get("filezilla_auto_open"), False):
                    _auto_open_filezilla(filezilla_launcher)
            except Exception as exc:  # noqa: BLE001 - FileZilla is optional
                logger.warning("FileZilla setup failed: %s", exc)
                filezilla_launcher = None

    if bridge is None:
        # Create a dummy bridge so the API can still expose /health diagnostics.
        logger.warning("Creating no-op bridge for diagnostic mode")
        bridge = SSHBridge(
            ConnectionParams(
                host="127.0.0.1",
                port=22,
                username="unknown",
            ),
            command_guard=command_guard,
        )
        log_console("! 当前为诊断模式：未建立目标 SSH 连接", level=30)
        log_blank_line()

    # Choose the local API endpoint.
    api_host = str(config["api_host"])
    desired_api_port = int(config["api_port"])
    api_port = _find_available_port(api_host, desired_api_port)
    if api_port != desired_api_port:
        logger.warning(
            "Configured API port %d is in use; using fallback port %d",
            desired_api_port,
            api_port,
        )
    else:
        logger.info("Using configured API port %d", api_port)

    # Write the active API endpoint to a well-known file so an AI assistant can
    # discover it even when a fallback port was chosen.
    try:
        port_file = get_app_dir() / "active_port.txt"
        port_file.write_text(f"{api_host}:{api_port}\n", encoding="utf-8")
        logger.info("Active API endpoint written to %s", port_file)
    except Exception as exc:
        logger.warning("Could not write active port file: %s", exc)

    api_kwargs: Dict[str, Any] = {
        "bridge": bridge,
        "host": api_host,
        "port": api_port,
        "console_output_limit": int(config.get("console_output_limit", 12000)),
        "command_guard": command_guard,
        "filezilla_launcher": filezilla_launcher,
    }
    try:
        from panel import ControlPanel
    except Exception as exc:  # noqa: BLE001 - headless API fallback remains usable
        logger.warning("Control panel unavailable; using headless API mode: %s", exc)
        ControlPanel = None  # type: ignore[assignment]

    try:
        _display_api_endpoint(
            api_host,
            api_port,
            filezilla_available=filezilla_launcher is not None,
        )

        panel = None
        if ControlPanel is not None:
            try:
                panel = ControlPanel(
                    config_values=config,
                    params=params,
                    connected=connected,
                    connection_check=(
                        bridge.is_connected if params is not None else None
                    ),
                    filezilla_launcher=filezilla_launcher,
                    api_endpoint=f"{api_host}:{api_port}",
                )
            except Exception as exc:  # noqa: BLE001
                logger.exception("Control panel could not start: %s", exc)
                log_console("! 控制面板启动失败，改用无界面 API 模式 | %s", exc, level=30)
                panel = None

        if panel is None:
            # Fallback mode: without a GUI, the API server blocks the main thread.
            start_api(**api_kwargs)
        else:
            # The API owns a background thread while Tk owns the main thread.
            api_thread = threading.Thread(
                target=_run_api_server,
                kwargs=api_kwargs,
                daemon=True,
                name="BridgeAPI",
            )
            api_thread.start()
            panel.run()
    except KeyboardInterrupt:
        logger.info("Interrupted by user, shutting down")
    except Exception as exc:
        logger.exception("Bridge UI/API exited with error: %s", exc)
        return 1
    finally:
        try:
            bridge.close()
        except Exception as exc:
            logger.debug("Error closing bridge: %s", exc)
        logger.info("TianYue SSH Bridge stopped")
        log_console("! 天玥桥接器已停止", level=30)

    return 0


def main(argv: Optional[List[str]] = None) -> int:
    """Application entry point."""
    if argv is None:
        argv = sys.argv[1:]

    # ``--version``/``-V`` is answered before GUI capture; a windowed build
    # writes to its parent console when one is available.
    if len(argv) == 1 and argv[0] in VERSION_FLAGS:
        print_version()
        return 0

    with ui_log.capture_console():
        return _run(argv)


if __name__ == "__main__":
    sys.exit(main())
