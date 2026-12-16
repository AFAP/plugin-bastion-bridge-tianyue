"""Open the locally installed FileZilla Client for the current bridge session.

The 天玥 client starts the bridge with a local tunnel endpoint plus one-time
session credentials (SecureCRT-style arguments).  Xshell has a built-in
file-transfer button that starts Xftp with the same session; the headless
bridge has no such button.  This module reuses the already-parsed endpoint and
credentials to start FileZilla Client on the same SFTP tunnel.

FileZilla has no environment/stdin mechanism for automatic login, so the
password is passed through the SFTP URL when ``include_password`` is enabled.
Logs and API responses always use a masked URL; the Windows process command
line is the only place where the password is visible.  See SECURITY.md.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlsplit, urlunsplit

from connection import ConnectionParams
from logger import get_logger

logger = get_logger(__name__)

#: Folder names used by the FileZilla installer under Program Files and the
#: per-user Programs directory.  Both have been used by different releases.
_INSTALL_DIR_NAMES = ("FileZilla FTP Client", "FileZilla Client")


class FileZillaLaunchError(RuntimeError):
    """A user-facing FileZilla launch failure that contains no session secret."""


def _clean_path(value: Any) -> str:
    """Return a stripped path string; tolerate None and surrounding quotes."""
    if value is None:
        return ""
    return str(value).strip().strip('"')


def _common_filezilla_candidates() -> List[Path]:
    """Return likely FileZilla executable locations for the current user."""
    candidates: List[Path] = []
    for env_name in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        base = os.environ.get(env_name)
        if not base:
            continue
        for folder in _INSTALL_DIR_NAMES:
            candidates.append(Path(base) / folder / "filezilla.exe")

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        for folder in _INSTALL_DIR_NAMES:
            candidates.append(
                Path(local_app_data) / "Programs" / folder / "filezilla.exe"
            )
    return candidates


def locate_filezilla(configured_path: str = "") -> Optional[str]:
    """Resolve the FileZilla executable.

    An explicit ``configured_path`` (with ``%VAR%`` and ``~`` expanded) wins.
    When it is empty, a small set of standard Windows install locations is
    checked.  The function never falls back to auto-detection when an explicit
    path was configured but is wrong, so a typo is reported instead of silently
    opening a different installation.
    """
    configured = _clean_path(configured_path)
    if configured:
        expanded = os.path.expandvars(os.path.expanduser(configured))
        candidate = Path(expanded)
        if candidate.is_file():
            return str(candidate)
        resolved = shutil.which(expanded)
        if resolved and Path(resolved).is_file():
            return resolved
        return None

    for candidate in _common_filezilla_candidates():
        if candidate.is_file():
            return str(candidate)
    return None


def _normalize_remote_path(remote_path: Any) -> str:
    """Return an SFTP URL path (leading slash, percent-encoded)."""
    raw = "" if remote_path is None else str(remote_path).strip()
    if not raw:
        return "/"
    if not raw.startswith("/"):
        raw = "/" + raw
    return quote(raw, safe="/") or "/"


def build_filezilla_url(
    params: ConnectionParams,
    remote_path: Any = "",
    include_password: bool = True,
) -> str:
    """Build ``sftp://user[:pass]@host:port/path`` for the current session."""
    host = (params.host or "").strip()
    if not host:
        raise FileZillaLaunchError("当前会话缺少主机地址，无法打开 FileZilla")
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"

    userinfo = ""
    username = (params.username or "").strip()
    if username:
        userinfo = quote(username, safe="")
        if include_password and params.password:
            userinfo += ":" + quote(params.password, safe="")
        userinfo += "@"

    port = int(params.port or 22)
    path = _normalize_remote_path(remote_path)
    return f"sftp://{userinfo}{host}:{port}{path}"


def mask_filezilla_url(url: str) -> str:
    """Hide the password in an SFTP URL for logs and API responses."""
    try:
        parts = urlsplit(url)
        netloc = parts.netloc
        if "@" in netloc:
            userinfo, hostinfo = netloc.rsplit("@", 1)
            if ":" in userinfo:
                netloc = f"{userinfo.split(':', 1)[0]}:***@{hostinfo}"
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    except ValueError:
        return "sftp://***"


def resolve_filezilla_executable(configured_path: Any = "") -> str:
    """Return a runnable FileZilla path or raise a user-facing error."""
    configured = _clean_path(configured_path)
    executable = locate_filezilla(configured)
    if executable:
        return executable
    if configured:
        expanded = os.path.expandvars(os.path.expanduser(configured))
        raise FileZillaLaunchError(
            f"配置的 FileZilla 路径不存在或无法执行：{expanded}"
            "（请检查 filezilla_path）"
        )
    raise FileZillaLaunchError(
        "未找到 FileZilla。请在控制面板选择 FileZilla 路径，或设置 "
        "config.json 的 filezilla_path"
        r"（例如 C:\Program Files\FileZilla FTP Client\filezilla.exe）"
    )


def _spawn_filezilla(args: List[str]) -> Any:
    """Start a detached FileZilla process and return the Popen object."""
    popen_kwargs: Dict[str, Any] = {
        "close_fds": True,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
        if flags:
            popen_kwargs["creationflags"] = flags
    try:
        return subprocess.Popen(args, **popen_kwargs)
    except OSError as exc:
        raise FileZillaLaunchError(f"启动 FileZilla 失败：{exc}") from exc


def open_filezilla_client(executable_path: Any = "") -> Dict[str, Any]:
    """Open FileZilla's main window without an SSH session.

    Used by the standalone control panel when no TianYue session is attached;
    no URL or credential is passed to the process.
    """
    executable = resolve_filezilla_executable(executable_path)
    process = _spawn_filezilla([executable])
    pid = getattr(process, "pid", None)
    logger.info(
        "FileZilla client opened without a session: pid=%s executable=%s",
        pid,
        executable,
    )
    return {
        "status": "ok",
        "launched": True,
        "pid": pid,
        "filezilla": executable,
        "mode": "standalone",
    }


class FileZillaLauncher:
    """Launch FileZilla for one bridge session, optionally on demand."""

    def __init__(
        self,
        params: ConnectionParams,
        executable_path: Any = "",
        local_dir: Any = "",
        remote_path: Any = "",
        include_password: bool = True,
    ) -> None:
        self.params = params
        self.configured_path = _clean_path(executable_path)
        self.default_local_dir = _clean_path(local_dir)
        self.default_remote_path = "" if remote_path is None else str(remote_path).strip()
        self.include_password = bool(include_password)

    def set_executable_path(self, executable_path: Any) -> None:
        """Apply a path chosen in the control panel to this live session."""
        self.configured_path = _clean_path(executable_path)

    def _resolve_executable(self) -> str:
        return resolve_filezilla_executable(self.configured_path)

    def _resolve_local_dir(self, local_dir: Optional[str]) -> str:
        raw = self.default_local_dir if local_dir is None else local_dir
        raw = _clean_path(raw)
        if not raw:
            return ""
        expanded = os.path.expandvars(os.path.expanduser(raw))
        candidate = Path(expanded)
        if not candidate.is_dir():
            raise FileZillaLaunchError(f"本地目录不存在：{expanded}")
        return str(candidate)

    def _resolve_remote_path(self, remote_path: Optional[str]) -> str:
        raw = self.default_remote_path if remote_path is None else remote_path
        return "" if raw is None else str(raw).strip()

    def launch(
        self,
        local_dir: Optional[str] = None,
        remote_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Start FileZilla and return a sanitized description of the launch."""
        protocol = (self.params.protocol or "ssh2").strip().lower()
        if protocol not in ("ssh", "ssh2"):
            raise FileZillaLaunchError(
                f"当前会话协议为 {protocol}，FileZilla 只能通过 SFTP(SSH) 打开"
            )

        executable = self._resolve_executable()
        resolved_local_dir = self._resolve_local_dir(local_dir)
        resolved_remote_path = self._resolve_remote_path(remote_path)
        url = build_filezilla_url(
            self.params,
            remote_path=resolved_remote_path,
            include_password=self.include_password,
        )

        args: List[str] = [executable]
        if resolved_local_dir:
            args.append(f"--local={resolved_local_dir}")
        if not (self.params.username and self.params.password and self.include_password):
            # Let FileZilla prompt for any missing username/password instead of
            # failing the connection with an incomplete URL.
            args.append("--logontype=ask")
        args.append(url)

        process = _spawn_filezilla(args)

        endpoint = f"{self.params.host}:{self.params.port}"
        masked_url = mask_filezilla_url(url)
        pid = getattr(process, "pid", None)
        logger.info(
            "FileZilla launched: pid=%s endpoint=%s user=%s executable=%s",
            pid,
            endpoint,
            self.params.username,
            executable,
        )
        return {
            "status": "ok",
            "launched": True,
            "pid": pid,
            "filezilla": executable,
            "endpoint": endpoint,
            "username": self.params.username,
            "url": masked_url,
            "local_dir": resolved_local_dir or None,
            "remote_path": resolved_remote_path or "/",
        }
