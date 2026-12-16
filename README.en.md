# TianYue Bastion SSH Bridge · 天玥堡垒机 SSH 桥接器

<div align="center">
  <a href="README.md">中文</a> · <b>English</b>
</div>

> **Let AI operate servers behind a TianYue bastion through a local RESTful API.**
> Turn desktop-only SSH operations into HTTP, SSE, and Socket.IO interfaces.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![GitHub release](https://img.shields.io/github/v/release/AFAP/plugin-bastion-bridge-tianyue)](https://github.com/AFAP/plugin-bastion-bridge-tianyue/releases)
[![Build](https://github.com/AFAP/plugin-bastion-bridge-tianyue/actions/workflows/release.yml/badge.svg)](https://github.com/AFAP/plugin-bastion-bridge-tianyue/actions/workflows/release.yml)

| Audience | Integration |
|---|---|
| **DeepSeek Harness users** | Install the skill in one line, then explicitly invoke `/bastion-tianyue` when server access is needed |
| **Other AI agents or scripts** | Call the local REST, SSE, or Socket.IO API directly, independent of language or framework |

## 0. Version and bastion compatibility

| Item | Current value |
|---|---|
| Bridge version | `1.4.0` |
| Full version marker | `1.4.0-om6.0.7.0` |
| Supported bastion client | `OMClientPlus 6.0.7.0` |
| Status | ✅ Verified against the upgraded client |

The bridge depends on the SecureCRT-style session arguments produced by the bastion client, and
those can change between client versions. Every build therefore records the client version it was
**actually verified against**, using the version scheme `<bridge version>-om<client version>`.

### 0.1 SecureCRT version check

The upgraded bastion client reads the file version of the configured "SecureCRT" tool and refuses
to start anything below 6.X:

```text
SecureCRT工具版本太低，请升级到6.X及以上版本。
```

A stock PyInstaller build writes no Windows version resource, so the check reads `0.0.0.0` and the
session never starts. [version_info.txt](version_info.txt) stamps the EXE with `9.0.0.0` to satisfy
that gate; the bridge still speaks SSH through Paramiko, and its **real version remains the table
above, the main-window log pane, and `/health`**. Therefore Windows file properties show
`9.0.0.0` for "File version"/"Product version": this is a compatibility value and must not be
replaced with the bridge version (for example `1.4.0`), or TianYue may reject the tool as too old.
If the client raises its minimum, only `version_info.txt` needs to change.

Confirm the running version in any of these ways:

- the startup information in the main-window log pane (bridge version plus supported bastion version);
- the bridge version in the main-window title;
- the `version`, `bridge_version`, and `bastion` fields returned by `GET /health`.

After upgrading the bastion client, use a new version number (for example
`1.5.0-om<new client version>`) and re-verify. Do not point the current build at an unverified client.

## 1. Problem solved

TianYue Operations Security Gateway can launch local terminals such as SecureCRT for SSH resources,
but those interfaces are designed for people. AI cannot reliably send commands and receive structured results.
This project provides a single-file bridge that can be configured as TianYue's local SSH tool:

1. Receive SecureCRT-style connection arguments from TianYue;
2. Parse the host, port, account, and temporary credential, then connect through Paramiko;
3. Start an API on the local loopback interface;
4. Let authorized AI agents or scripts execute commands, consume streaming output, and send interactive input.
5. Show a graphical control panel for choosing the FileZilla path, toggling automatic opening, and launching local FileZilla manually.
6. Keep everything in one window: there is no separate CMD console; logs are rendered in a dark pane at the bottom.

```text
┌────────────────┐ launch + args ┌──────────────────────────┐    SSH    ┌──────────────┐
│ TianYue gateway │ ────────────▶ │ tianyue_ssh_bridge.exe   │ ────────▶ │ target server│
└────────────────┘               └────────────┬─────────────┘          └──────────────┘
                                              │ 127.0.0.1:<port>
                                              │ HTTP / SSE / Socket.IO
                                     ┌────────▼────────┐
                                     │ AI agent / script│
                                     └─────────────────┘
```

## 2. Features

- ✅ **Single-file EXE**: PyInstaller Windows build; no Python installation required on the operator workstation
- ✅ **TianYue argument support**: observed SecureCRT session arguments plus GNU options, SSH URLs, and positional input
- ✅ **Legacy SSH compatibility**: Paramiko 2.12.0 remains compatible with selected older gateways and devices
- ✅ **Complete local API**: health, one-shot execution, SSE streaming, interactive input, and Socket.IO
- ✅ **Control panel**: double-click the EXE to open the panel alone; FileZilla settings and session details share the top two-column layout, and the version sits beside the title
- ✅ **Single window**: no separate CMD console window; runtime logs are built into the main window with colors, larger text, and a one-click expand/restore view
- ✅ **FileZilla transfers**: opens the local FileZilla Client with the current session's tunnel endpoint and credentials (not automatic by default), and can also be opened through `POST /open_filezilla`
- ✅ **Automatic port discovery**: defaults to `8765`, increments when busy, and writes `active_port.txt`
- ✅ **Connection keepalive**: runs a configurable harmless command after an idle interval
- ✅ **Dangerous-command backstop**: high-risk commands are **never sent** to the server; every entry point returns the prompt with `exit_code: 126`
- ✅ **Secure defaults**: loopback-only binding; command/result bodies are previewed only in the main-window log pane, never in log files
- ✅ **Automated releases**: tags trigger GitHub Actions builds, checksums, and Release publication

## 3. Repository layout

```text
plugin-bastion-bridge-tianyue/
├── main.py                         # Entry point: parse, connect, start API
├── params.py                       # TianYue/SecureCRT argument parser
├── ssh_client.py                   # Paramiko SSH engine
├── filezilla.py                    # Local FileZilla launcher (reuses the current SFTP tunnel)
├── panel.py                        # Graphical control panel (Tkinter, with dark log pane)
├── ui_log.py                       # Thread-safe GUI log capture
├── api_server.py                   # Flask, SSE, and Socket.IO API
├── command_guard.py                # Dangerous-command backstop (local, never sent)
├── connection.py                   # Connection data model
├── config.py                       # Local configuration
├── logger.py                       # Rotating logs
├── version.py                      # Version marker and supported bastion version
├── version_info.txt                # EXE version resource (satisfies the SecureCRT check)
├── requirements.txt                # Fully pinned dependencies
├── tianyue_ssh_bridge.spec         # PyInstaller definition
├── skill/bastion-tianyue/          # DeepSeek Harness skill bundle
├── scripts/install.ps1             # Skill installer and optional EXE download
├── scripts/uninstall.ps1           # Skill and optional EXE removal
├── docs/通用桥接器使用说明.md          # Full usage guide in Chinese
├── SECURITY.md                     # Security policy
└── .github/workflows/release.yml   # Automated build and Release
```

Build output, logs, virtual environments, and local configuration are excluded by `.gitignore`.

## 4. Quick start

### 4.1 Install the DeepSeek Harness skill in one line

```powershell
powershell -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/AFAP/plugin-bastion-bridge-tianyue/main/scripts/install.ps1 | iex"
```

The skill is installed to `%USERPROFILE%\.dsh\skills\bastion-tianyue\`, or under `DSH_HOME` when set.
Invoke `/bastion-tianyue` explicitly. The skill stays out of model-facing catalogs and context until then.

### 4.2 Download the bridge

Download both files from [Releases](https://github.com/AFAP/plugin-bastion-bridge-tianyue/releases):

- `tianyue_ssh_bridge.exe`
- `tianyue_ssh_bridge.exe.sha256`

From a local clone, you can install the skill and download the latest bridge together:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -InstallBridge
```

## 5. Deployment and use

### 5.1 Verify the artifact

```powershell
Get-FileHash -Algorithm SHA256 .\tianyue_ssh_bridge.exe
Get-Content .\tianyue_ssh_bridge.exe.sha256
```

Use the EXE only after the hashes match.

### 5.2 Configure TianYue's local tool

In TianYue's local tool settings, point the SSH/SecureCRT executable path to a stable full path for
`tianyue_ssh_bridge.exe`. The installer downloads it to the following location by default:

```text
%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\bin\tianyue_ssh_bridge.exe
```

The UI label can vary between TianYue versions. Follow your organization's existing external SecureCRT tool process.

### 5.3 Connect and verify

Click an authorized SSH resource. After the bridge starts, read:

```text
%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\active_port.txt
```

Its default content is `127.0.0.1:8765`. Use the actual port from the file:

```bash
curl http://127.0.0.1:8765/health
```

The API is ready when it returns `{"status":"ok","connected":true}`. The same response carries
`version`, `bridge_version`, and `bastion`, which identify the exact bridge build and the bastion
client version it was verified against.

### 5.4 Control panel and FileZilla

The bridge includes a graphical control panel. When TianYue launches the bridge, the panel appears
with the current session details on the right. Double-clicking `tianyue_ssh_bridge.exe` opens the
panel alone: no SSH connection and no local API are created, and the right side shows "not connected".
The main window also has a dark "Run log" pane at the bottom; see 5.5.

- **FileZilla path**: type a path or click Browse. When empty, common install locations such as
  `C:\Program Files\FileZilla FTP Client\filezilla.exe` are probed.
- **Enable automatic opening**: when checked, the next successful SSH connection automatically opens
  FileZilla with the current session. It is unchecked by default, so nothing opens by itself.
- **Open FileZilla now**: with an SSH session, starts FileZilla using the current tunnel endpoint,
  port, account, and password (`sftp://...`). Without a session, it only opens FileZilla's main window.
- Changes made in the panel are saved automatically to
  `%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\config.json`; no manual config editing is required.
- Transfers still use the same authorized SSH session. If an administrator explicitly prohibits
  file transfers, confirm authorization first; do not use this to bypass management policy.
- FileZilla opens a second SFTP connection through the same TianYue tunnel using the same
  credentials. Xshell can run Xftp alongside, so the tunnel usually allows this; if authentication
  keeps failing, verify the session's concurrency and authorization policy.
- `POST /open_filezilla` or `bridge.py filezilla` in the DSH skill can still open it on demand;
  optional `local_dir` and `remote_path` fields in the request body set the initial directories.
- By default the password is passed to FileZilla in the SFTP URL and is visible in the local process
  command line. Bridge logs and API responses are masked. Set `filezilla_include_password` to
  `false` to make FileZilla prompt for the password instead.

### 5.5 Single window and run log

Starting with `1.4.0`, the EXE is a windowed application and no longer opens a separate CMD console.
Launch parameters, connection state, AI command/response previews, and Flask/Werkzeug startup and
request logs are shown in the dark "Run log" pane at the bottom of the main window. The version sits
beside the title, and FileZilla settings and connection details share the top two-column layout.
The log pane keeps the console color scheme with a larger default font. "Expand log" hides the top
settings area and increases the font; "Restore" or `Esc` returns to the normal layout. "Clear log"
clears the on-screen text.

- The visible live-log scope is still controlled by `console_log`, `console_verbose`, and
  `console_output_limit`.
- The rotating file log still lives at `%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\logs\bridge.log`;
  command and response bodies are shown only in the window and never written to that file.

## 6. API quick reference

| Operation | Request |
|---|---|
| Health | `GET /health` |
| Execute | `POST /execute` `{"command":"df -h","timeout":30}` |
| Stream | `GET /stream?command=...` |
| Interactive input | `POST /input` `{"data":"y\n"}` |
| Open local FileZilla | `POST /open_filezilla` (optional `local_dir` / `remote_path`) |
| Socket.IO | Same Origin, default `/socket.io/` path, events `execute` / `stream` / `input` |

`GET /health` response (the version fields are additive; `status` and `connected` are unchanged):

```json
{
  "status": "ok",
  "connected": true,
  "version": "1.4.0-om6.0.7.0",
  "bridge_version": "1.4.0",
  "bastion": {"client": "OMClientPlus", "version": "6.0.7.0"}
}
```

```bash
curl -X POST http://127.0.0.1:8765/execute \
  -H "Content-Type: application/json" \
  -d '{"command":"uname -a","timeout":30}'
```

```json
{"stdout":"Linux ...\n","stderr":"","exit_code":0}
```

See [docs/通用桥接器使用说明.md](docs/通用桥接器使用说明.md) for the full interface guide.

## 7. Configuration

Create `%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\config.json` when customization is needed;
built-in defaults are used when it is absent.
The FileZilla path and automatic-open switch are normally changed in the control panel and saved
automatically; advanced keys such as `filezilla_include_password` can still be set in the file.

| Key | Default | Description |
|---|---|---|
| `api_host` | `127.0.0.1` | **Never set this to `0.0.0.0`** |
| `api_port` | `8765` | Increments to `8766`, `8767`, and so on when busy |
| `ssh_connect_timeout` | `15` | SSH handshake timeout in seconds |
| `retry_max_attempts` | `3` | Connection attempts |
| `retry_delay_seconds` | `2` | Delay between attempts in seconds |
| `ssh_prefer_shell` | `false` | Fallback channel when exec is unusable (`/execute` and keepalive only; `/stream` still uses exec) |
| `keepalive_enabled` | `true` | Enable idle keepalive |
| `keepalive_interval_seconds` | `60` | Idle seconds before keepalive |
| `keepalive_command` | `ls` | Must be harmless |
| `log_level` | `INFO` | Logging level |
| `console_log` | `true` | Show status, command, and response previews in the main-window log pane (legacy key name) |
| `console_verbose` | `false` | Also show detailed INFO/DEBUG technical records in the log pane |
| `console_output_limit` | `12000` | Per-command or output-field preview limit in the log pane; full API responses are unaffected |
| `dangerous_command_guard_enabled` | `true` | Local dangerous-command backstop (on by default); rules live in `command_guard.py` |
| `filezilla_auto_open` | `false` | Set to `true` when "Enable automatic opening" is checked in the panel; opens FileZilla after the SSH connection succeeds |
| `filezilla_path` | empty | Full path to the FileZilla executable; when empty, common install locations are probed |
| `filezilla_local_dir` | empty | Initial FileZilla local directory; empty leaves FileZilla's own default |
| `filezilla_remote_path` | empty | Initial FileZilla remote directory; empty means `/` |
| `filezilla_include_password` | `true` | Pass the session password to FileZilla for automatic login; `false` makes FileZilla prompt |

## 8. Logs and troubleshooting

Logs are stored at `%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\logs\bridge.log`.

The log pane at the bottom of the main window uses `>>>` for received parameters or commands and `<<<` for server responses,
including source, duration, exit code, and stdout/stderr sizes. Passwords and interactive-input
bodies remain hidden. Command and response bodies appear only in the window log pane; `bridge.log` keeps
metadata such as lengths, exit codes, and connection status.

| Symptom | Check |
|---|---|
| No port file after clicking a resource | Verify the local tool path and TianYue invocation arguments |
| API connection refused | Read `active_port.txt` again; do not assume a fixed port |
| `connected: false` | Inspect authentication, network, or parsing errors in the log |
| `exit_code: -1` | SSH is unavailable or disconnected; run health again |
| `exit_code: 126` | Blocked by the local dangerous-command backstop and **never sent**; ask an authorized operator to run it manually if truly needed |
| FileZilla did not open automatically | Automatic opening is off by default; check "Enable automatic opening" in the panel, or click "Open FileZilla now" / call `POST /open_filezilla` |
| Control panel did not appear | Check the log for a Control panel error; when Tk is unavailable the bridge falls back to a headless API mode (log file only) |
| FileZilla authentication fails | Confirm the TianYue tunnel allows another SFTP connection and the credentials are valid; try `filezilla_include_password: false` and enter the password manually |
| FileZilla asks for the host key | The local tunnel exposes the target host key; confirm it belongs to the target server before accepting |
| Antivirus warning | Verify SHA-256 and follow organizational allowlisting, or run from source |

## 9. Security and compliance

- The bridge receives session credentials from TianYue. Use it only in an **authorized environment**.
- The unauthenticated API binds only to loopback, but **any local process may still call it**.
- Passwords remain in process memory only; arguments are redacted, and command/output bodies are never written to log files.
- The bridge blocks some high-risk commands locally (no execution, `exit_code: 126`). This is a
  best-effort backstop, **not a sandbox**: authorization and bastion auditing remain the boundary.
- The main-window log pane can display sensitive server output. Close the window after use and do not share screenshots containing business data.
- The first connection automatically accepts the host key. Confirm this meets your security baseline.
- FileZilla is not opened automatically by default. Once "Enable automatic opening" is checked, the
  session password is passed to FileZilla on its command line when connecting. Logs and API responses
  are masked, but local process listings can briefly see it. Set `filezilla_include_password: false`
  if that exposure is unacceptable.
- The control panel only stores the FileZilla path and the automatic-open switch in `config.json`; it
  never writes the session password there.
- See [SECURITY.md](SECURITY.md) for the full risk and hardening guidance.

## 10. FAQ

**Q: What is the default port?** `8765`. If it is busy, the bridge increments it; trust `active_port.txt`.

**Q: Which TianYue versions are supported?** This build is verified against `OMClientPlus 6.0.7.0`
(version marker `1.4.0-om6.0.7.0`); for the older `6.0.4.16603` client use the
`1.0.0-om6.0.4.16603` package. The parser implements the SecureCRT session style the client
produces and several generic formats. Other client versions need re-verification and their own
version marker.

**Q: FileZilla is not offered as a tool in TianYue. How can the bridge open it?** The bridge only
consumes the SSH session parameters that TianYue passes to it, then starts local FileZilla with the
same tunnel endpoint and credentials. FileZilla is a child process of the bridge, so TianYue does not
need to expose a FileZilla icon; the session must allow one more SFTP connection.

**Q: Why is there no connection information after double-clicking the EXE?** Without TianYue arguments
there is no session, so the bridge only opens the control panel: no SSH connection and no local API
are created. The right side shows "not connected"; the panel can still change FileZilla settings and open
the FileZilla main window.

**Q: Is DeepSeek Harness required?** No. Any AI agent or script that can access the local HTTP API can integrate.

**Q: Why is no EXE committed?** Build artifacts stay out of Git. GitHub Actions publishes the EXE and SHA-256 in Releases.

## 11. Development and build

Local verification:

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m PyInstaller tianyue_ssh_bridge.spec --clean --noconfirm
```

The result is `dist\tianyue_ssh_bridge.exe`, which Git ignores. Its window title and bottom log pane
should show the bridge version from [version.py](version.py), and no separate CMD console should
appear.
The build also bundles Python's built-in Tkinter (for the control panel); use the official Windows
Python distribution that includes Tk.

CI flow: push a `v*` tag (for example `v1.4.0-om6.0.7.0`, matching `VERSION` in `version.py`) →
install pinned dependencies on a Windows runner → build with PyInstaller → generate SHA-256 →
publish a GitHub Release. `workflow_dispatch` supports a build without a tag.

## 12. Related documents

- [docs/通用桥接器使用说明.md](docs/通用桥接器使用说明.md) — API use and troubleshooting
- [SECURITY.md](SECURITY.md) — security design, risks, and reporting
- [README.md](README.md) — Chinese version

## 13. License

[MIT](LICENSE) © plugin-bastion-bridge-tianyue contributors

> Disclaimer: this tool is for authorized operations, security testing, and research only. Users are responsible for ensuring legal authorization for the bastion and target systems. The maintainers are not liable for misuse.
