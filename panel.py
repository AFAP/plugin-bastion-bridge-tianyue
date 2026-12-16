"""Standalone-capable control panel for the TianYue SSH Bridge.

The gateway normally starts the EXE with SecureCRT-style arguments, so the
process owns an SSH session and a local API.  The same EXE can also be started
without arguments (for example by double-clicking it): in that mode this panel
opens alone, with no SSH session and no API, for adjusting FileZilla settings
and opening the local FileZilla client.

The API server runs in a background thread (see ``main.py``) so Tk can own the
main thread.  This module only touches Tk from the thread that created it.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import config as config_module
from connection import ConnectionParams
from filezilla import (
    FileZillaLaunchError,
    FileZillaLauncher,
    locate_filezilla,
    open_filezilla_client,
)
from logger import get_logger
from version import BRIDGE_VERSION, VERSION

logger = get_logger(__name__)


def connection_rows(
    params: Optional[ConnectionParams],
    connected: bool,
    api_endpoint: str = "",
) -> List[Tuple[str, str]]:
    """Return sanitized (label, value) rows for the connection-info section."""
    if params is None:
        return [("状态", "未连接（单独打开）")]

    rows: List[Tuple[str, str]] = [
        ("状态", "已连接" if connected else "未连接"),
        ("目标服务器", params.host or "（未提供）"),
        ("SSH 端口", str(params.port)),
        ("登录用户", params.username or "（未提供）"),
        ("连接协议", params.protocol or "ssh2"),
    ]

    session_name = ""
    if params.extra:
        session_name = str(params.extra.get("session_name", "")).strip()
    if session_name:
        rows.append(("会话", session_name))

    endpoint = (api_endpoint or "").strip()
    if endpoint:
        if not endpoint.startswith(("http://", "https://")):
            endpoint = "http://" + endpoint
        rows.append(("本机 API", endpoint))
    return rows


class ControlPanel:
    """Small Tkinter window with FileZilla controls and session information."""

    def __init__(
        self,
        *,
        config_values: Dict[str, Any],
        params: Optional[ConnectionParams] = None,
        connected: bool = False,
        connection_check: Optional[Callable[[], bool]] = None,
        filezilla_launcher: Optional[FileZillaLauncher] = None,
        api_endpoint: str = "",
        config_path: Optional[Path] = None,
    ) -> None:
        self._config_values = config_values
        self.params = params
        self._connected = bool(connected and params is not None)
        self._connection_check = connection_check if params is not None else None
        self.filezilla_launcher = filezilla_launcher
        self.api_endpoint = api_endpoint
        self.config_path = config_path
        self._closed = False
        self._poll_after_id: Optional[str] = None
        self._raise_after_id: Optional[str] = None
        self._topmost_after_id: Optional[str] = None
        self._status_var: Optional[tk.StringVar] = None
        self._status_label: Optional[ttk.Label] = None

        configured_path = "" if self._config_values.get("filezilla_path") is None else str(
            self._config_values.get("filezilla_path")
        )
        self._last_saved_path = configured_path.strip().strip('"')
        self._auto_open_value = config_module.as_bool(
            self._config_values.get("filezilla_auto_open"), False
        )

        self.root = tk.Tk()
        self._configure_styles()
        self._build_ui()

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    def _configure_styles(self) -> None:
        family = "Microsoft YaHei UI" if os.name == "nt" else "TkDefaultFont"
        style = ttk.Style(self.root)
        style.configure("Title.TLabel", font=(family, 13, "bold"))
        style.configure("Subtitle.TLabel", foreground="#666666")
        style.configure("Hint.TLabel", foreground="#666666")
        style.configure("Error.TLabel", foreground="#b00020")
        style.configure("Success.TLabel", foreground="#1b7f3b")

    def _build_ui(self) -> None:
        self.root.title(self._window_title())
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.geometry(self._centered_geometry(760, 560))
        self.root.minsize(680, 500)

        container = ttk.Frame(self.root, padding=16)
        container.pack(fill="both", expand=True)

        header = ttk.Frame(container)
        header.pack(fill="x")
        ttk.Label(header, text="天玥堡垒机 SSH 桥接器", style="Title.TLabel").pack(
            anchor="w"
        )
        ttk.Label(header, text=f"版本 {VERSION}", style="Subtitle.TLabel").pack(
            anchor="w", pady=(2, 0)
        )

        self._build_filezilla_frame(container)

        self.connection_frame = ttk.LabelFrame(container, text="连接信息", padding=12)
        self.connection_frame.pack(side="bottom", fill="x", pady=(16, 0))
        self._build_connection_info()

    def _centered_geometry(self, width: int, height: int) -> str:
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        left = max((screen_width - width) // 2, 0)
        top = max((screen_height - height) // 2, 0)
        return f"{width}x{height}+{left}+{top}"

    def _build_filezilla_frame(self, parent: tk.Misc) -> None:
        frame = ttk.LabelFrame(parent, text="FileZilla 文件传输", padding=12)
        frame.pack(fill="x", pady=(16, 0))
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="FileZilla 路径").grid(
            row=0, column=0, sticky="w", padx=(0, 8)
        )
        self.path_var = tk.StringVar(value=self._last_saved_path)
        self.path_entry = ttk.Entry(frame, textvariable=self.path_var)
        self.path_entry.grid(row=0, column=1, sticky="ew")
        ttk.Button(frame, text="浏览…", command=self._browse_filezilla).grid(
            row=0, column=2, padx=(8, 0)
        )

        self.path_hint_var = tk.StringVar()
        self.path_hint_label = ttk.Label(
            frame,
            textvariable=self.path_hint_var,
            style="Hint.TLabel",
            wraplength=560,
            justify="left",
        )
        self.path_hint_label.grid(
            row=1, column=1, columnspan=2, sticky="w", pady=(4, 0)
        )

        self.auto_open_var = tk.BooleanVar(value=self._auto_open_value)
        ttk.Checkbutton(
            frame,
            text="启用自动打开（SSH 建连成功后）",
            variable=self.auto_open_var,
            command=self._on_auto_open_toggled,
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(12, 0))

        action_frame = ttk.Frame(frame)
        action_frame.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        action_frame.columnconfigure(1, weight=1)
        ttk.Button(
            action_frame,
            text="立即打开 FileZilla",
            command=self._open_filezilla,
        ).grid(row=0, column=0, sticky="w")
        self.launch_hint_var = tk.StringVar()
        ttk.Label(
            action_frame,
            textvariable=self.launch_hint_var,
            style="Hint.TLabel",
        ).grid(row=0, column=1, sticky="w", padx=(12, 0))

        self.settings_status_var = tk.StringVar(
            value="设置会自动保存；勾选后下次 SSH 连接生效。"
        )
        self.settings_status_label = ttk.Label(
            frame,
            textvariable=self.settings_status_var,
            style="Hint.TLabel",
        )
        self.settings_status_label.grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(10, 0)
        )

        self.path_entry.bind("<FocusOut>", self._on_path_focus_out)
        self.path_entry.bind("<Return>", self._on_path_focus_out)
        self._refresh_path_hint()
        self._refresh_launch_hint()

    def _build_connection_info(self) -> None:
        for child in self.connection_frame.winfo_children():
            child.destroy()

        if self.params is None:
            ttk.Label(
                self.connection_frame,
                text="未连接（单独打开）。要使用当前会话打开 FileZilla，"
                "请在天玥中点击 SSH 资源。",
                style="Hint.TLabel",
                wraplength=680,
                justify="left",
            ).pack(anchor="w")
            return

        grid = ttk.Frame(self.connection_frame)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)

        rows = connection_rows(self.params, self._connected, self.api_endpoint)
        for row_index, (label, value) in enumerate(rows):
            ttk.Label(grid, text=label, style="Hint.TLabel").grid(
                row=row_index,
                column=0,
                sticky="nw",
                padx=(0, 16),
                pady=2,
            )
            if label == "状态":
                self._status_var = tk.StringVar(value=value)
                self._status_label = ttk.Label(
                    grid,
                    textvariable=self._status_var,
                    style="Success.TLabel" if self._connected else "Error.TLabel",
                )
                self._status_label.grid(
                    row=row_index, column=1, sticky="w", pady=2
                )
            else:
                ttk.Label(
                    grid,
                    text=value,
                    wraplength=560,
                    justify="left",
                ).grid(row=row_index, column=1, sticky="w", pady=2)

    # ------------------------------------------------------------------
    # FileZilla controls
    # ------------------------------------------------------------------
    def _browse_filezilla(self) -> None:
        current = self.path_var.get().strip().strip('"')
        resolved = locate_filezilla(current)
        initial_dir: Optional[str] = None
        if resolved:
            candidate = os.path.dirname(resolved)
            if os.path.isdir(candidate):
                initial_dir = candidate
        if initial_dir is None:
            program_files = os.environ.get("ProgramFiles")
            if program_files:
                candidate = str(Path(program_files) / "FileZilla FTP Client")
                if os.path.isdir(candidate):
                    initial_dir = candidate

        options: Dict[str, Any] = {
            "parent": self.root,
            "title": "选择 FileZilla 程序",
            "filetypes": [
                ("FileZilla 程序", "filezilla.exe"),
                ("可执行文件", "*.exe"),
                ("所有文件", "*.*"),
            ],
        }
        if initial_dir:
            options["initialdir"] = initial_dir
        selected = filedialog.askopenfilename(**options)
        if not selected:
            return
        self.path_var.set(selected)
        self._commit_path()

    def _on_path_focus_out(self, _event: Any = None) -> None:
        self._commit_path()

    def _commit_path(self) -> bool:
        raw = self.path_var.get().strip().strip('"')
        resolved = locate_filezilla(raw)
        if raw and not resolved:
            self._set_path_hint(f"路径不存在或无法执行：{raw}", error=True)
            return False

        if raw != self.path_var.get():
            self.path_var.set(raw)
        if raw != self._last_saved_path:
            if config_module.update_user_config(
                {"filezilla_path": raw}, self.config_path
            ):
                self._last_saved_path = raw
                self._config_values["filezilla_path"] = raw
                self._set_settings_status("已保存 FileZilla 路径。")
            else:
                self._set_settings_status(
                    "保存设置失败，请检查 config.json 的格式或权限。", error=True
                )

        if self.filezilla_launcher is not None:
            self.filezilla_launcher.set_executable_path(raw)
        self._set_path_hint_from_resolution(raw, resolved)
        return True

    def _refresh_path_hint(self) -> None:
        raw = self.path_var.get().strip().strip('"')
        self._set_path_hint_from_resolution(raw, locate_filezilla(raw))

    def _set_path_hint_from_resolution(
        self, raw: str, resolved: Optional[str]
    ) -> None:
        if raw:
            if resolved:
                self._set_path_hint(f"使用指定路径：{resolved}")
            else:
                self._set_path_hint(f"路径不存在或无法执行：{raw}", error=True)
            return

        if resolved:
            self._set_path_hint(f"留空自动检测：{resolved}")
        else:
            self._set_path_hint(
                "未检测到 FileZilla，请点击“浏览…”选择 filezilla.exe", error=True
            )

    def _set_path_hint(self, text: str, error: bool = False) -> None:
        self.path_hint_var.set(text)
        self.path_hint_label.configure(
            style="Error.TLabel" if error else "Hint.TLabel"
        )

    def _set_settings_status(self, text: str, error: bool = False) -> None:
        self.settings_status_var.set(text)
        self.settings_status_label.configure(
            style="Error.TLabel" if error else "Hint.TLabel"
        )

    def _on_auto_open_toggled(self) -> None:
        enabled = bool(self.auto_open_var.get())
        if config_module.update_user_config(
            {"filezilla_auto_open": enabled}, self.config_path
        ):
            self._auto_open_value = enabled
            self._config_values["filezilla_auto_open"] = enabled
            self._set_settings_status(
                "已启用自动打开；下次 SSH 建连后生效。"
                if enabled
                else "已关闭自动打开。"
            )
        else:
            # Keep the visible state consistent with what was actually saved.
            self.auto_open_var.set(not enabled)
            self._set_settings_status(
                "保存设置失败，请检查 config.json 的格式或权限。", error=True
            )

    def _open_filezilla(self) -> None:
        if not self._commit_path():
            messagebox.showerror(
                "FileZilla",
                "请先选择有效的 FileZilla 程序路径。",
                parent=self.root,
            )
            return

        executable_path = self.path_var.get().strip().strip('"')
        use_session = (
            self.params is not None
            and self._connected
            and self.filezilla_launcher is not None
        )
        try:
            if use_session:
                self.filezilla_launcher.set_executable_path(executable_path)
                self.filezilla_launcher.launch()
            else:
                open_filezilla_client(executable_path)
        except FileZillaLaunchError as exc:
            messagebox.showerror("FileZilla", str(exc), parent=self.root)
        except Exception as exc:  # noqa: BLE001 - GUI boundary
            logger.exception("Could not open FileZilla from the control panel: %s", exc)
            messagebox.showerror(
                "FileZilla", f"打开 FileZilla 失败：{exc}", parent=self.root
            )

    def _refresh_launch_hint(self) -> None:
        if self.params is None:
            text = "未连接：点击后仅打开 FileZilla 主界面"
        elif self._connected and self.filezilla_launcher is not None:
            text = "已连接：将使用当前会话打开 SFTP"
        elif self._connected:
            text = "已连接：仅打开 FileZilla 主界面"
        else:
            text = "当前会话未连接：点击后仅打开 FileZilla 主界面"
        self.launch_hint_var.set(text)

    # ------------------------------------------------------------------
    # Connection state
    # ------------------------------------------------------------------
    def _window_title(self) -> str:
        base = f"天玥桥接器 {BRIDGE_VERSION}"
        if self.params is not None and self._connected:
            return f"{base} - {self.params.username}@{self.params.host}:{self.params.port}"
        return f"{base}（未连接）"

    def _poll_connection(self) -> None:
        if self._closed or self._connection_check is None:
            return
        try:
            current = bool(self._connection_check())
        except Exception as exc:  # noqa: BLE001 - status is best effort
            logger.debug("Connection status check failed: %s", exc)
            current = False
        if current != self._connected:
            self._connected = current
            self.root.title(self._window_title())
            if self._status_var is not None:
                self._status_var.set("已连接" if current else "未连接")
            if self._status_label is not None:
                self._status_label.configure(
                    style="Success.TLabel" if current else "Error.TLabel"
                )
            self._refresh_launch_hint()
        self._poll_after_id = self.root.after(2000, self._poll_connection)

    # ------------------------------------------------------------------
    # Window lifecycle
    # ------------------------------------------------------------------
    def _bring_to_front(self) -> None:
        if self._closed:
            return
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        try:
            self.root.attributes("-topmost", True)
        except tk.TclError:
            return
        self._topmost_after_id = self.root.after(400, self._drop_topmost)

    def _drop_topmost(self) -> None:
        if self._closed:
            return
        try:
            self.root.attributes("-topmost", False)
        except tk.TclError:
            pass

    def _on_close(self) -> None:
        if self._closed:
            return
        self._commit_path()
        self._closed = True
        for after_id in (
            self._poll_after_id,
            self._raise_after_id,
            self._topmost_after_id,
        ):
            if after_id:
                try:
                    self.root.after_cancel(after_id)
                except tk.TclError:
                    pass
        self.root.destroy()

    def run(self) -> None:
        """Show the window and block until it is closed."""
        self._raise_after_id = self.root.after(120, self._bring_to_front)
        if self._connection_check is not None:
            self._poll_after_id = self.root.after(2000, self._poll_connection)
        self.root.mainloop()
