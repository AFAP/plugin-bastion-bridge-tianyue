"""FileZilla 启动器与 /open_filezilla 接口测试。"""

import json
import logging
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import api_server
import config
import filezilla
import main
from connection import ConnectionParams


class _FakeProcess:
    pid = 4321


def _params(**overrides):
    data = {
        "host": "127.0.0.1",
        "port": 60939,
        "username": "nanjj",
        "password": "p@ss:word#1",
    }
    data.update(overrides)
    return ConnectionParams(**data)


class BuildFileZillaUrlTests(unittest.TestCase):
    def test_credentials_and_remote_path_are_percent_encoded(self):
        url = filezilla.build_filezilla_url(
            _params(username="nan jj@corp", password="p@ss:/?#%"),
            remote_path="/home/ai deploy/应用 target",
        )

        self.assertTrue(url.startswith("sftp://"))
        self.assertIn(
            "nan%20jj%40corp:p%40ss%3A%2F%3F%23%25@127.0.0.1:60939/",
            url,
        )
        self.assertTrue(
            url.endswith("/home/ai%20deploy/%E5%BA%94%E7%94%A8%20target")
        )

    def test_password_can_be_omitted_for_filezilla_prompt(self):
        url = filezilla.build_filezilla_url(
            _params(password="p@ss:word#1"),
            include_password=False,
        )

        self.assertEqual("sftp://nanjj@127.0.0.1:60939/", url)
        self.assertNotIn("p@ss", url)

    def test_ipv6_host_is_bracketed(self):
        url = filezilla.build_filezilla_url(
            _params(host="2001:db8::1", port=22, username="operator")
        )

        self.assertIn("@[2001:db8::1]:22/", url)

    def test_mask_hides_password(self):
        url = filezilla.build_filezilla_url(_params(), remote_path="/srv/app")

        masked = filezilla.mask_filezilla_url(url)

        self.assertNotIn("p@ss", masked)
        self.assertIn("nanjj:***@127.0.0.1:60939/srv/app", masked)


class LocateFileZillaTests(unittest.TestCase):
    def test_configured_existing_path_wins(self):
        with tempfile.TemporaryDirectory() as temp:
            executable = Path(temp) / "filezilla.exe"
            executable.write_bytes(b"fake")

            self.assertEqual(
                str(executable),
                filezilla.locate_filezilla(f'"{executable}"'),
            )

    def test_missing_configured_path_does_not_fall_back(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.dict(
                os.environ,
                {
                    "ProgramFiles": temp,
                    "ProgramFiles(x86)": "",
                    "ProgramW6432": "",
                    "LOCALAPPDATA": "",
                },
            ):
                self.assertIsNone(
                    filezilla.locate_filezilla(str(Path(temp) / "missing.exe"))
                )

    def test_auto_detects_standard_program_files_install(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            executable = base / "FileZilla FTP Client" / "filezilla.exe"
            executable.parent.mkdir(parents=True)
            executable.write_bytes(b"fake")

            with patch.dict(
                os.environ,
                {
                    "ProgramFiles": str(base),
                    "ProgramFiles(x86)": "",
                    "ProgramW6432": "",
                    "LOCALAPPDATA": "",
                },
            ):
                self.assertEqual(str(executable), filezilla.locate_filezilla(""))


class FileZillaLauncherTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.temp = self._temp.name
        self.executable = Path(self.temp) / "filezilla.exe"
        self.executable.write_bytes(b"fake")

    def _launcher(self, **kwargs):
        return filezilla.FileZillaLauncher(
            _params(),
            executable_path=str(self.executable),
            **kwargs,
        )

    def test_launch_passes_encoded_url_but_never_logs_or_returns_password(self):
        launcher = self._launcher()
        with patch.object(
            filezilla.subprocess, "Popen", return_value=_FakeProcess()
        ) as popen:
            with self.assertLogs("TianYueSSHBridge.filezilla", level=logging.INFO) as logs:
                result = launcher.launch(
                    local_dir=self.temp,
                    remote_path="/srv/app",
                )

        args = popen.call_args.args[0]
        url = next(argument for argument in args if argument.startswith("sftp://"))

        self.assertEqual(str(self.executable), args[0])
        self.assertIn(f"--local={self.temp}", args)
        self.assertIn("nanjj:p%40ss%3Aword%231@127.0.0.1:60939/srv/app", url)
        self.assertNotIn("--logontype=ask", args)
        self.assertEqual("ok", result["status"])
        self.assertEqual(4321, result["pid"])
        self.assertNotIn("p@ss", json.dumps(result, ensure_ascii=False))
        self.assertNotIn("p@ss", "\n".join(logs.output))

    def test_prompt_mode_omits_password_from_url(self):
        launcher = self._launcher(include_password=False)
        with patch.object(
            filezilla.subprocess, "Popen", return_value=_FakeProcess()
        ) as popen:
            result = launcher.launch()

        args = popen.call_args.args[0]
        self.assertIn("--logontype=ask", args)
        url = next(argument for argument in args if argument.startswith("sftp://"))
        self.assertEqual("sftp://nanjj@127.0.0.1:60939/", url)
        self.assertNotIn("p@ss", json.dumps(result, ensure_ascii=False))

    def test_missing_local_dir_is_rejected_before_spawn(self):
        missing = str(Path(self.temp) / "missing-dir")
        with patch.object(filezilla.subprocess, "Popen") as popen:
            with self.assertRaises(filezilla.FileZillaLaunchError):
                self._launcher().launch(local_dir=missing)

        popen.assert_not_called()

    def test_missing_configured_executable_mentions_the_config_key(self):
        launcher = filezilla.FileZillaLauncher(
            _params(),
            executable_path=str(Path(self.temp) / "missing.exe"),
        )

        with self.assertRaises(filezilla.FileZillaLaunchError) as raised:
            launcher.launch()

        self.assertIn("filezilla_path", str(raised.exception))

    def test_non_ssh_session_is_rejected(self):
        launcher = filezilla.FileZillaLauncher(
            _params(protocol="telnet"),
            executable_path=str(self.executable),
        )

        with self.assertRaises(filezilla.FileZillaLaunchError):
            launcher.launch()

    def test_set_executable_path_applies_to_the_live_launcher(self):
        other = Path(self.temp) / "other-filezilla.exe"
        other.write_bytes(b"fake")
        launcher = self._launcher()
        launcher.set_executable_path(f'"{other}"')

        with patch.object(
            filezilla.subprocess, "Popen", return_value=_FakeProcess()
        ) as popen:
            launcher.launch()

        self.assertEqual(str(other), popen.call_args.args[0][0])


class FileZillaPlainLaunchTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.temp = self._temp.name
        self.executable = Path(self.temp) / "filezilla.exe"
        self.executable.write_bytes(b"fake")

    def test_plain_launch_uses_only_the_executable(self):
        with patch.object(
            filezilla.subprocess, "Popen", return_value=_FakeProcess()
        ) as popen:
            result = filezilla.open_filezilla_client(str(self.executable))

        self.assertEqual([str(self.executable)], popen.call_args.args[0])
        self.assertEqual("standalone", result["mode"])
        self.assertEqual(4321, result["pid"])

    def test_plain_launch_reports_a_missing_filezilla(self):
        with self.assertRaises(filezilla.FileZillaLaunchError):
            filezilla.open_filezilla_client(str(Path(self.temp) / "missing.exe"))


class FakeBridge:
    def is_connected(self):
        return True


class FakeLauncher:
    def __init__(self, result=None, error=None):
        self.result = result or {"status": "ok", "launched": True}
        self.error = error
        self.calls = []

    def launch(self, local_dir=None, remote_path=None):
        self.calls.append((local_dir, remote_path))
        if self.error is not None:
            raise self.error
        return self.result


class OpenFileZillaRouteTests(unittest.TestCase):
    def test_route_launches_with_optional_paths(self):
        launcher = FakeLauncher(
            result={
                "status": "ok",
                "launched": True,
                "pid": 4321,
                "endpoint": "127.0.0.1:60939",
                "username": "nanjj",
                "url": "sftp://nanjj:***@127.0.0.1:60939/",
            }
        )
        api = api_server.BridgeAPI(FakeBridge(), filezilla_launcher=launcher)

        with patch("api_server.log_blank_line"), patch("api_server.log_console"):
            response = api.app.test_client().post(
                "/open_filezilla",
                json={"local_dir": "D:/work", "remote_path": "/srv/app"},
            )

        self.assertEqual(200, response.status_code)
        self.assertEqual("ok", response.get_json()["status"])
        self.assertEqual([("D:/work", "/srv/app")], launcher.calls)

    def test_route_accepts_an_empty_body(self):
        launcher = FakeLauncher()
        api = api_server.BridgeAPI(FakeBridge(), filezilla_launcher=launcher)

        with patch("api_server.log_blank_line"), patch("api_server.log_console"):
            response = api.app.test_client().post("/open_filezilla")

        self.assertEqual(200, response.status_code)
        self.assertEqual([(None, None)], launcher.calls)

    def test_route_rejects_invalid_field_types(self):
        launcher = FakeLauncher()
        api = api_server.BridgeAPI(FakeBridge(), filezilla_launcher=launcher)

        response = api.app.test_client().post(
            "/open_filezilla",
            json={"local_dir": ["D:/work"]},
        )

        self.assertEqual(400, response.status_code)
        self.assertEqual([], launcher.calls)

    def test_route_returns_503_without_an_active_session(self):
        api = api_server.BridgeAPI(FakeBridge())

        response = api.app.test_client().post("/open_filezilla")

        self.assertEqual(503, response.status_code)

    def test_route_maps_launch_errors_to_503(self):
        launcher = FakeLauncher(
            error=filezilla.FileZillaLaunchError("未找到 FileZilla")
        )
        api = api_server.BridgeAPI(FakeBridge(), filezilla_launcher=launcher)

        with patch("api_server.log_blank_line"), patch("api_server.log_console"):
            response = api.app.test_client().post("/open_filezilla")

        self.assertEqual(503, response.status_code)
        self.assertIn("FileZilla", response.get_json()["error"])


class AutoOpenTests(unittest.TestCase):
    def test_auto_open_failure_does_not_escape(self):
        launcher = FakeLauncher(
            error=filezilla.FileZillaLaunchError("not found")
        )

        with patch.object(main, "logger", MagicMock(), create=True), \
                patch("main.log_console") as console:
            main._auto_open_filezilla(launcher)

        self.assertIn("FileZilla", console.call_args.args[0])

    def test_auto_open_is_disabled_by_default(self):
        self.assertFalse(config.DEFAULT_CONFIG["filezilla_auto_open"])

    def test_legacy_string_booleans_are_understood(self):
        self.assertFalse(config.as_bool("false", True))
        self.assertTrue(config.as_bool("true", False))
        self.assertTrue(config.as_bool("1", False))
        self.assertFalse(config.as_bool("off", True))
        self.assertTrue(config.as_bool(None, True))


class SkillFileZillaCommandTests(unittest.TestCase):
    def test_command_posts_optional_paths(self):
        import importlib.util

        script = (
            Path(__file__).resolve().parents[1]
            / "skill"
            / "bastion-tianyue"
            / "scripts"
            / "bridge.py"
        )
        spec = importlib.util.spec_from_file_location("tianyue_skill_bridge_fz", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        args = SimpleNamespace(
            base="127.0.0.1:8765",
            local_dir="D:/work",
            remote_path="/srv/app",
        )

        with patch.object(
            module,
            "http_json",
            return_value=(200, {"status": "ok"}),
        ) as http_json, patch("sys.stdout"):
            code = module.cmd_filezilla(args)

        self.assertEqual(0, code)
        http_json.assert_called_once_with(
            "http://127.0.0.1:8765/open_filezilla",
            {"local_dir": "D:/work", "remote_path": "/srv/app"},
            timeout=30,
        )


if __name__ == "__main__":
    unittest.main()
