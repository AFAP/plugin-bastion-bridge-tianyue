"""控制面板辅助逻辑、配置保存与独立启动路径测试（不创建 Tk 窗口）。"""

import json
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
import main
import panel
from connection import ConnectionParams


def _params():
    return ConnectionParams(
        host="127.0.0.1",
        port=59757,
        username="nanjj",
        password="panel-secret",
        protocol="ssh2",
        extra={"session_name": "nanjj(SSH)@198.17.189.35"},
    )


class ConnectionRowsTests(unittest.TestCase):
    def test_standalone_has_no_connection_fields(self):
        rows = panel.connection_rows(None, False)

        self.assertEqual([("状态", "未连接（单独打开）")], rows)

    def test_connected_rows_include_session_and_api_without_password(self):
        rows = dict(
            panel.connection_rows(_params(), True, "127.0.0.1:8765")
        )

        self.assertEqual("已连接", rows["状态"])
        self.assertEqual("127.0.0.1", rows["目标服务器"])
        self.assertEqual("59757", rows["SSH 端口"])
        self.assertEqual("nanjj", rows["登录用户"])
        self.assertEqual("nanjj(SSH)@198.17.189.35", rows["会话"])
        self.assertEqual("http://127.0.0.1:8765", rows["本机 API"])
        self.assertNotIn("panel-secret", json.dumps(rows))

    def test_disconnected_session_keeps_target_but_marks_status(self):
        rows = dict(panel.connection_rows(_params(), False))

        self.assertEqual("未连接", rows["状态"])
        self.assertEqual("127.0.0.1", rows["目标服务器"])


class LogAnsiStateTests(unittest.TestCase):
    def _stub(self):
        stub = panel.ControlPanel.__new__(panel.ControlPanel)
        stub._log_fg_code = None
        stub._log_bold = False
        stub._log_underline = False
        return stub

    def test_sgr_colors_and_styles_apply_and_reset(self):
        stub = self._stub()

        stub._apply_sgr("1;96")
        self.assertEqual(96, stub._log_fg_code)
        self.assertTrue(stub._log_bold)
        self.assertFalse(stub._log_underline)

        stub._apply_sgr("4")
        self.assertTrue(stub._log_underline)

        stub._apply_sgr("0")
        self.assertIsNone(stub._log_fg_code)
        self.assertFalse(stub._log_bold)
        self.assertFalse(stub._log_underline)

    def test_extended_sgr_is_ignored(self):
        stub = self._stub()

        stub._apply_sgr("38;5;208;39")

        self.assertIsNone(stub._log_fg_code)


class ConfigUpdateTests(unittest.TestCase):
    def test_update_only_touches_requested_keys(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "filezilla_path": r"%ProgramFiles%\FileZilla FTP Client\filezilla.exe",
                        "custom_key": "keep-me",
                    }
                ),
                encoding="utf-8",
            )

            saved = config.update_user_config(
                {
                    "filezilla_path": r"D:\Tools\FileZilla\filezilla.exe",
                    "filezilla_auto_open": True,
                },
                path,
            )

            self.assertTrue(saved)
            written = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(r"D:\Tools\FileZilla\filezilla.exe", written["filezilla_path"])
            self.assertIs(True, written["filezilla_auto_open"])
            self.assertEqual("keep-me", written["custom_key"])

    def test_placeholders_in_untouched_keys_are_not_expanded(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text(
                json.dumps({"filezilla_path": r"%ProgramFiles%\FileZilla"}),
                encoding="utf-8",
            )

            self.assertTrue(
                config.update_user_config({"filezilla_auto_open": False}, path)
            )

            written = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(r"%ProgramFiles%\FileZilla", written["filezilla_path"])

    def test_malformed_config_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text("{not-json", encoding="utf-8")

            self.assertFalse(
                config.update_user_config({"filezilla_auto_open": True}, path)
            )
            self.assertEqual("{not-json", path.read_text(encoding="utf-8"))


class StandaloneStartupTests(unittest.TestCase):
    def test_standalone_helper_runs_only_the_panel(self):
        calls = []

        class FakePanel:
            def __init__(self, **kwargs):
                calls.append(kwargs)

            def run(self):
                calls.append({"run": True})

        fake_module = types.ModuleType("panel")
        fake_module.ControlPanel = FakePanel

        with patch.dict(sys.modules, {"panel": fake_module}), patch.object(
            main, "logger", MagicMock(), create=True
        ):
            code = main._run_standalone_panel({"filezilla_auto_open": False})

        self.assertEqual(0, code)
        self.assertEqual(
            {"filezilla_auto_open": False}, calls[0]["config_values"]
        )
        self.assertEqual({"run": True}, calls[1])

    def test_no_arguments_opens_panel_without_starting_api(self):
        with patch("main.load_config", return_value={}), patch(
            "main.setup_logging"
        ), patch("main.get_logger", return_value=MagicMock()), patch(
            "main._run_standalone_panel", return_value=0
        ) as run_panel, patch("main.start_api") as start_api:
            code = main.main([])

        self.assertEqual(0, code)
        run_panel.assert_called_once()
        start_api.assert_not_called()


class SessionModeIntegrationTests(unittest.TestCase):
    def test_session_mode_starts_api_thread_and_runs_panel(self):
        api_started = threading.Event()
        api_calls = []
        panel_calls = []
        bridge_instances = []

        class FakePanel:
            def __init__(self, **kwargs):
                panel_calls.append(kwargs)

            def run(self):
                panel_calls.append({"ran": True})

        class FakeBridge:
            def __init__(self, params, **kwargs):
                self.params = params
                self.closed = False
                bridge_instances.append(self)

            def is_connected(self):
                return True

            def close(self):
                self.closed = True

        def fake_start_api(**kwargs):
            api_calls.append(kwargs)
            api_started.set()

        with tempfile.TemporaryDirectory() as temp:
            base_config = dict(config.DEFAULT_CONFIG)
            params = _params()

            with patch("main.load_config", return_value=base_config), patch(
                "main.setup_logging"
            ), patch("main.get_logger", return_value=MagicMock()), patch.object(
                main.CommandGuard, "from_config", return_value=MagicMock()
            ), patch("main._display_startup"), patch(
                "main._display_connection_params"
            ), patch(
                "main.parse_command_line", return_value=(params, {}, None)
            ), patch.object(
                main, "SSHBridge", FakeBridge
            ), patch(
                "main.connect_with_retries", return_value=True
            ), patch(
                "main._find_available_port", return_value=18765
            ), patch(
                "main.get_app_dir", return_value=Path(temp)
            ), patch(
                "main._display_api_endpoint"
            ), patch(
                "main.start_api", side_effect=fake_start_api
            ), patch("main.log_console"), patch(
                "main.log_blank_line"
            ), patch("panel.ControlPanel", FakePanel):
                code = main.main(["/S", "nanjj(SSH)@198.17.189.35"])
                api_ready = api_started.wait(2)

        self.assertEqual(0, code)
        self.assertTrue(api_ready)
        self.assertEqual(2, len(panel_calls))
        self.assertEqual({"ran": True}, panel_calls[1])
        panel_kwargs = panel_calls[0]
        self.assertEqual(params, panel_kwargs["params"])
        self.assertIs(True, panel_kwargs["connected"])
        self.assertEqual("127.0.0.1:18765", panel_kwargs["api_endpoint"])
        self.assertIsNotNone(panel_kwargs["filezilla_launcher"])
        self.assertTrue(panel_kwargs["connection_check"]())
        self.assertEqual(1, len(api_calls))
        self.assertIs(bridge_instances[0], api_calls[0]["bridge"])
        self.assertTrue(bridge_instances[0].closed)


if __name__ == "__main__":
    unittest.main()
