# 天玥堡垒机 SSH 桥接器 · TianYue Bastion SSH Bridge

<div align="center">
  <b>中文</b> · <a href="README.en.md">English</a>
</div>

> **让 AI 通过本地 RESTful API 操作天玥堡垒机中的服务器。**
> 把只能由桌面终端完成的 SSH 运维，转换成 HTTP、SSE 与 Socket.IO 接口。

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![GitHub release](https://img.shields.io/github/v/release/AFAP/plugin-bastion-bridge-tianyue)](https://github.com/AFAP/plugin-bastion-bridge-tianyue/releases)
[![Build](https://github.com/AFAP/plugin-bastion-bridge-tianyue/actions/workflows/release.yml/badge.svg)](https://github.com/AFAP/plugin-bastion-bridge-tianyue/actions/workflows/release.yml)

| 使用者 | 接入方式 |
|---|---|
| **DeepSeek Harness 用户** | 一行安装技能；需要操作服务器时输入 `/bastion-tianyue` 手动唤起 |
| **其他 AI、Agent 或脚本** | 直接调用本机 REST、SSE 或 Socket.IO API，不绑定语言与框架 |

## 0. 版本与适用堡垒机

| 项目 | 当前值 |
|---|---|
| 桥接器版本 | `1.4.0` |
| 完整版本号 | `1.4.0-om6.0.7.0` |
| 适用堡垒机客户端 | `OMClientPlus 6.0.7.0` |
| 状态 | ✅ 已在升级后的客户端上验证通过 |

桥接器依赖堡垒机客户端传出的 SecureCRT 会话参数工作，客户端升级后参数形态可能变化，
因此每个版本都标注其**实测通过**的客户端版本。版本号规则为
`<桥接器版本>-om<堡垒机客户端版本>`。

### 0.1 与 SecureCRT 版本校验的关系

新版堡垒机客户端在启动前会读取「SecureCRT 工具」的**可执行文件版本**，低于 6.X 直接拒绝：

```text
SecureCRT工具版本太低，请升级到6.X及以上版本。
```

PyInstaller 默认不写 Windows 版本资源，读到的是 `0.0.0.0`，所以会话根本不会启动。
本项目通过 [version_info.txt](version_info.txt) 给 EXE 写入 `9.0.0.0` 的版本资源来满足该
校验；桥接器本身仍是用 Paramiko 直连 SSH，**真实版本号以上面的表格、主窗口日志区和
`/health` 为准**。因此 Windows 文件属性里的“文件版本/产品版本”会显示 `9.0.0.0`，这是
兼容校验用的值，不要改成桥接器版本（如 `1.4.0`），否则可能被天玥判定为 SecureCRT 工具
版本过低。若客户端将来提高最低版本要求，只需改 `version_info.txt`。

运行时可用以下任一方式确认当前版本：

- 主窗口日志区中的启动信息（显示桥接器版本与适用堡垒机版本）；
- 主窗口标题中的桥接器版本；
- `GET /health` 返回的 `version`、`bridge_version` 与 `bastion` 字段。

堡垒机客户端升级后，请新建版本号（例如 `1.5.0-om<新客户端版本>`）并重新验证，
不要把当前版本直接用于未验证的客户端。

## 1. 它解决了什么问题

天玥运维安全网关可把 SSH 资源交给 SecureCRT 等本地终端，但这类界面主要面向人工交互，
AI 难以稳定发送命令并获得结构化结果。本项目提供一个可配置为天玥本地 SSH 工具的单文件桥接器：

1. 接收天玥传入的 SecureCRT 风格连接参数；
2. 解析主机、端口、账号与临时凭证，通过 Paramiko 建立 SSH 会话；
3. 在本机回环地址启动 API；
4. 让获授权的 AI 或脚本执行命令、查看流式输出并发送交互输入。
5. 同时显示图形化控制面板；在面板上选择 FileZilla 路径、启用自动打开或手动打开本机 FileZilla。
6. 所有运行日志与 AI 指令预览都集中在主窗口底部的黑色日志区，不再弹出独立 CMD 控制台。

```text
┌──────────────┐   唤起并传参   ┌──────────────────────────┐    SSH    ┌──────────────┐
│ 天玥运维安全网关 │ ───────────▶ │ tianyue_ssh_bridge.exe   │ ────────▶ │ 目标服务器      │
└──────────────┘               └────────────┬─────────────┘          └──────────────┘
                                            │ 127.0.0.1:<端口>
                                            │ HTTP / SSE / Socket.IO
                                   ┌────────▼────────┐
                                   │ AI 助手 / 脚本    │
                                   └─────────────────┘
```

## 2. 功能特性

- ✅ **单文件 EXE**：PyInstaller Windows 单文件构建，无需在目标终端安装 Python
- ✅ **天玥参数适配**：支持已观察到的 SecureCRT 会话参数，以及 GNU 参数、SSH URL、位置参数
- ✅ **旧 SSH 算法兼容**：锁定 Paramiko 2.12.0，兼容部分旧堡垒机与网络设备
- ✅ **完整本地接口**：健康检查、单次执行、SSE 流式输出、交互输入与 Socket.IO
- ✅ **图形化控制面板**：双击 EXE 可单独打开面板；顶部左右两列分别放 FileZilla 设置和连接信息，版本号紧跟内嵌标题
- ✅ **FileZilla 文件传输**：用当前会话的本地隧道地址与凭据打开本机 FileZilla（默认不自动弹窗），也可通过 `POST /open_filezilla` 按需打开
- ✅ **单窗口内置日志**：去掉独立 CMD 控制台；启动日志、AI 指令预览和 Flask/Werkzeug 输出统一进入底部黑色日志区，恢复彩色显示，支持字号放大与一键展开/还原
- ✅ **端口自动发现**：默认 `8765`，占用时顺延并写入 `active_port.txt`
- ✅ **连接保活**：空闲时执行可配置的无害命令，降低会话超时概率
- ✅ **危险操作兜底**：命中高危指令时**不下发到目标服务器**，各入口统一返回提示与 `exit_code: 126`
- ✅ **安全默认**：仅监听 `127.0.0.1`；命令与返回正文只在主窗口日志区预览，不写入日志文件
- ✅ **自动发布**：tag 触发 GitHub Actions 构建、校验和生成与 Release 发布

## 3. 目录结构

```text
plugin-bastion-bridge-tianyue/
├── main.py                         # 入口：解析参数、建连、启动 API
├── params.py                       # 天玥/SecureCRT 参数解析
├── ssh_client.py                   # Paramiko SSH 引擎
├── filezilla.py                    # 本机 FileZilla 启动器（复用当前 SFTP 隧道）
├── panel.py                        # 图形化控制面板（Tkinter，含黑色日志区）
├── ui_log.py                       # 线程安全的 GUI 日志采集通道
├── api_server.py                   # Flask、SSE 与 Socket.IO API
├── command_guard.py                # 危险操作兜底（本地拦截，不下发）
├── connection.py                   # 连接参数数据类
├── config.py                       # 本地配置
├── logger.py                       # 滚动日志
├── version.py                      # 版本标记与堡垒机适用版本号
├── version_info.txt                # EXE 的版本资源（满足客户端 SecureCRT 版本校验）
├── requirements.txt                # 全量锁版依赖
├── tianyue_ssh_bridge.spec         # PyInstaller 配置
├── skill/bastion-tianyue/          # DeepSeek Harness 技能包
├── scripts/install.ps1             # 技能安装与可选 EXE 下载
├── scripts/uninstall.ps1           # 技能与可选 EXE 卸载
├── docs/通用桥接器使用说明.md          # 完整使用说明
├── SECURITY.md                     # 安全策略
└── .github/workflows/release.yml   # 自动构建与 Release
```

构建产物、日志、虚拟环境与本地配置均由 `.gitignore` 排除，不进入仓库。

## 4. 快速开始

### 4.1 一行安装 DeepSeek Harness 技能

```powershell
powershell -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/AFAP/plugin-bastion-bridge-tianyue/main/scripts/install.ps1 | iex"
```

技能安装到 `%USERPROFILE%\.dsh\skills\bastion-tianyue\`；设置了 `DSH_HOME` 时改用该目录。
安装后输入 `/bastion-tianyue` 手动唤起。该技能不会自动进入模型目录或上下文。

### 4.2 下载桥接器

从 [Releases](https://github.com/AFAP/plugin-bastion-bridge-tianyue/releases) 下载：

- `tianyue_ssh_bridge.exe`
- `tianyue_ssh_bridge.exe.sha256`

也可在本地克隆仓库后安装技能并下载最新桥接器：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -InstallBridge
```

## 5. 部署与使用

### 5.1 校验文件

```powershell
Get-FileHash -Algorithm SHA256 .\tianyue_ssh_bridge.exe
Get-Content .\tianyue_ssh_bridge.exe.sha256
```

确认两边哈希一致后再使用。

### 5.2 配置天玥本地工具

在天玥运维安全网关的本地工具配置中，把 SSH/SecureCRT 工具路径指向
`tianyue_ssh_bridge.exe` 的稳定完整路径。若用安装脚本下载，默认路径为：

```text
%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\bin\tianyue_ssh_bridge.exe
```

界面名称可能因天玥版本不同而变化；请按组织现有的 SecureCRT 外部工具配置流程操作。

### 5.3 建立连接并验证

点击已授权的 SSH 资源。桥接器启动后读取：

```text
%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\active_port.txt
```

默认内容为 `127.0.0.1:8765`。按文件中的实际端口执行：

```bash
curl http://127.0.0.1:8765/health
```

返回 `{"status":"ok","connected":true}` 即可调用命令接口。响应中的 `version`、
`bridge_version` 与 `bastion` 字段即当前版本标记，可用于确认本机运行的是哪一版
桥接器、它对应的堡垒机客户端版本是多少。

### 5.4 用控制面板设置和打开 FileZilla

桥接器带有一个图形化控制面板。天玥拉起桥接器时，面板会自动出现，右侧显示本次会话信息；
直接双击 `tianyue_ssh_bridge.exe` 时，面板会单独打开，不建立 SSH 连接和本地 API，右侧显示
未连接。主窗口底部还有一块黑色「运行日志」区，详见 5.5。

- **FileZilla 路径**：直接输入或点「浏览…」选择 `filezilla.exe`；留空时自动探测常见安装
  位置（如 `C:\Program Files\FileZilla FTP Client\filezilla.exe`）。
- **启用自动打开**：勾选后，**下次** SSH 建连成功时自动用当前会话打开 FileZilla；默认
  未勾选，桥接器不会自行弹窗。
- **立即打开 FileZilla**：已连接 SSH 会话时，用本次会话的本地隧道地址、端口、账号和密码
  打开 FileZilla（`sftp://...`）；单独打开面板、没有会话时，只打开 FileZilla 主界面。
- 面板里修改的路径和开关会自动保存到
  `%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\config.json`，不需要手工改配置。
- 文件传输仍走同一已授权 SSH 会话，不需要在天玥里额外配置 FileZilla 图标；如果管理员明确
  禁止文件传输，请先确认授权策略，不要用本功能绕过管理限制。
- FileZilla 通过天玥隧道再建立一条 SFTP 连接，账号密码与桥接器相同；Xshell 能同时打开
  Xftp 通常说明隧道允许多连接，若一直认证失败先确认当前会话的隧道策略。
- 仍可通过 `POST /open_filezilla` 或 DSH 技能中的 `bridge.py filezilla` 按需打开，并可传
  `local_dir` / `remote_path` 指定初始目录，例如：

```http
POST <BASE>/open_filezilla
Content-Type: application/json

{"local_dir": "D:\\work\\target", "remote_path": "/home/ai-deploy/server-aiassistant"}
```

- 密码默认通过 FileZilla 命令行中的 URL 传入，本机进程列表可见；桥接器日志与 API
  返回中的 URL 均会脱敏。不希望密码出现在进程命令行时，把
  `filezilla_include_password` 设为 `false`，FileZilla 会提示输入密码。
- FileZilla 命令行 URL 与目录参数含义见 [官方文档](https://wiki.filezilla-project.org/Command-line_arguments_(Client))。

### 5.5 单窗口与运行日志

`1.4.0` 起 EXE 是窗口化程序，不再打开独立的 CMD 控制台。启动参数、连接状态、AI 指令与
服务器返回预览，以及 Flask/Werkzeug 的启动与请求日志，都显示在主窗口底部的黑色
「运行日志」区。版本号显示在顶部标题后；FileZilla 设置与连接信息在顶部左右两列显示。
日志区保留原控制台的彩色样式，默认字号更大；点「放大日志」会隐藏顶部设置区并将日志字号
进一步放大，点「还原」或按 `Esc` 恢复布局；「清空日志」用于清空窗口里的日志内容。

- 日志区的显示范围仍受 `console_log`、`console_verbose`、`console_output_limit` 控制。
- 完整运行日志仍写入 `%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\logs\bridge.log`；
  命令和返回正文只显示在窗口日志区，不写入日志文件。

## 6. API 速查

| 操作 | 请求 |
|---|---|
| 健康检查 | `GET /health` |
| 执行命令 | `POST /execute` `{"command":"df -h","timeout":30}` |
| 流式输出 | `GET /stream?command=...` |
| 交互输入 | `POST /input` `{"data":"y\n"}` |
| 打开本机 FileZilla | `POST /open_filezilla`（`local_dir`、`remote_path` 可选） |
| Socket.IO | 同一 Origin，默认路径 `/socket.io/`，事件 `execute` / `stream` / `input` |

`GET /health` 响应示例（版本字段为新增，`status`、`connected` 保持不变）：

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

完整接口见 [docs/通用桥接器使用说明.md](docs/通用桥接器使用说明.md)。

## 7. 配置项

可按需创建 `%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\config.json`；缺失时使用默认值。
FileZilla 路径和自动打开开关可直接在控制面板中修改并自动保存；`filezilla_include_password`
等高级项仍可在配置文件中设置。

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `api_host` | `127.0.0.1` | **切勿设为 `0.0.0.0`** |
| `api_port` | `8765` | 占用时自动顺延 `8766`、`8767` 等 |
| `ssh_connect_timeout` | `15` | SSH 握手超时秒数 |
| `retry_max_attempts` | `3` | 连接重试次数 |
| `retry_delay_seconds` | `2` | 重试间隔秒数 |
| `ssh_prefer_shell` | `false` | exec 通道不可用时的备用执行通道（仅 `/execute` 与保活；`/stream` 仍走 exec） |
| `keepalive_enabled` | `true` | 是否启用空闲保活 |
| `keepalive_interval_seconds` | `60` | 触发保活前的空闲秒数 |
| `keepalive_command` | `ls` | 保活命令，必须无副作用 |
| `log_level` | `INFO` | 日志级别 |
| `console_log` | `true` | 是否在主窗口日志区显示状态、指令与返回预览（配置键名保留旧称） |
| `console_verbose` | `false` | 是否在主窗口日志区同时显示详细 INFO/DEBUG 技术日志 |
| `console_output_limit` | `12000` | 单个指令或输出字段的窗口日志预览上限；不影响 API 返回的完整数据 |
| `dangerous_command_guard_enabled` | `true` | 本地危险操作兜底开关，默认开启；规则细节见 `command_guard.py` |
| `filezilla_auto_open` | `false` | 在面板勾选「启用自动打开」后会改为 `true`；SSH 建连成功后自动打开 FileZilla |
| `filezilla_path` | 空 | FileZilla 可执行文件完整路径；留空自动探测常见安装位置 |
| `filezilla_local_dir` | 空 | FileZilla 初始本地目录；留空使用 FileZilla 自带默认 |
| `filezilla_remote_path` | 空 | FileZilla 初始远端目录；留空为 `/` |
| `filezilla_include_password` | `true` | 是否用当前会话密码让 FileZilla 自动登录；设为 `false` 时由 FileZilla 提示输入 |

## 8. 日志与排错

日志位置：`%LOCALAPPDATA%\sshbridge\TianYueSSHBridge\logs\bridge.log`。

主窗口底部的日志区用 `>>>` 标识收到的参数或指令，用 `<<<` 标识服务器返回，并展示来源、
耗时、退出码以及 stdout/stderr 字符数。密码和交互输入正文始终隐藏；指令与返回正文仅显示在
当前窗口日志区，`bridge.log` 仍只记录长度、退出码和连接状态等元数据。

| 现象 | 排查方向 |
|---|---|
| 点击资源后无端口文件 | 检查本地工具路径与天玥调用参数 |
| API 连接被拒 | 重新读取 `active_port.txt`，不要假定端口固定 |
| `connected: false` | 查看日志中的认证、网络或参数解析错误 |
| `exit_code: -1` | SSH 未连接或已断开，重新健康检查 |
| `exit_code: 126` | 命中本地危险操作兜底，命令**未下发**；如确需执行请由授权人员手动完成 |
| 未自动打开 FileZilla | 默认不会自动打开；在面板勾选「启用自动打开」，或直接点「立即打开 FileZilla」/调用 `POST /open_filezilla` |
| 控制面板没有出现 | 查看日志中的 Control panel 错误；Tk 不可用时退回无界面 API 模式（日志写入 bridge.log） |
| FileZilla 认证失败 | 确认当前天玥隧道允许额外 SFTP 连接、账号密码有效；必要时设置 `filezilla_include_password: false` 后手工输入 |
| FileZilla 提示未知主机密钥 | 本地隧道端口会对应目标主机密钥；确认属于目标服务器后再接受 |
| 杀毒软件误报 | 核对 SHA-256 后按组织流程处理，或从源码运行 |

## 9. 安全与合规

- 桥接器会接收天玥传入的会话凭证，仅可在**已授权环境**使用。
- API 无鉴权但只监听回环地址；**本机任意进程仍可能调用**。
- 密码只存在于进程内存；参数会脱敏，命令与输出正文不写入日志文件。
- 桥接器会对部分高危指令做**本地拦截**（不下发、返回 `exit_code: 126`）。这是尽力而为
  的兜底，**不是沙箱**：不要据此放宽授权边界，安全边界仍是操作授权与堡垒机审计。
- 主窗口日志区可能展示服务器业务输出；操作结束后请关闭窗口，不要截图或转发敏感内容。
- 主机密钥首次连接使用自动接受策略，请确认符合组织安全基线。
- 默认不自动打开 FileZilla。在面板勾选「启用自动打开」后，建连时密码会通过 FileZilla
  命令行传入；桥接器日志和 API 返回已脱敏，但本机进程列表可短暂看到。对进程可见性敏感时请设置
  `filezilla_include_password: false`。
- 控制面板只会把 FileZilla 路径和自动打开开关写入 `config.json`，不会把密码写入配置。
- 详细风险与加固建议见 [SECURITY.md](SECURITY.md)。

## 10. FAQ

**Q：默认端口是多少？** `8765`。端口占用时自动顺延，以 `active_port.txt` 为准。

**Q：支持哪些天玥版本？** 当前版本已在 `OMClientPlus 6.0.7.0` 上验证通过，版本标记
`1.4.0-om6.0.7.0`；旧客户端 `6.0.4.16603` 请使用 `1.0.0-om6.0.4.16603` 包。解析器按客户
端传出的 SecureCRT 会话风格实现，同时兼容多种通用格式；其他客户端版本需重新验证后再标注
对应版本号。

**Q：天玥里没有 FileZilla 图标，为什么桥接器能打开它？** 桥接器只使用天玥下发的 SSH
会话参数建立连接，再由桥接器以同一隧道地址和凭据启动本机 FileZilla。FileZilla 是桥接器
的子进程，不需要天玥在工具列表里提供图标；前提是该会话允许再建立一条 SFTP 连接。

**Q：双击 EXE 为什么没有连接信息？** 直接双击时没有天玥会话，桥接器只打开控制面板，
不会建立 SSH 连接或本地 API。面板右侧会显示“未连接（单独打开）”；此时仍可设置
FileZilla 路径和自动打开开关，或打开 FileZilla 主界面。

**Q：是否必须使用 DeepSeek Harness？** 不需要。任何能访问本机 HTTP 接口的 AI、Agent 或脚本都可接入。

**Q：仓库为什么没有 EXE？** 构建产物不提交到 Git；GitHub Actions 会在 Release 中提供 EXE 与 SHA-256。

## 11. 开发与构建

本地验证：

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m PyInstaller tianyue_ssh_bridge.spec --clean --noconfirm
```

产物位于 `dist\tianyue_ssh_bridge.exe`，不会被 Git 跟踪。启动后窗口标题和底部日志区应显示
与 [version.py](version.py) 一致的桥接器版本，且不应再出现独立的 CMD 控制台。
构建会一并打包 Python 自带的 Tkinter（控制面板），请使用包含 Tk 的 Windows 官方 Python。

CI 发布流程：推送 `v*` tag（例如 `v1.4.0-om6.0.7.0`，与 `version.py` 中的
`VERSION` 一致）→ Windows runner 安装锁定依赖 → PyInstaller 构建 →
生成 SHA-256 → 发布 GitHub Release。`workflow_dispatch` 可用于无 tag 的手动构建验证。

## 12. 相关文档

- [docs/通用桥接器使用说明.md](docs/通用桥接器使用说明.md) —— API 使用与排错
- [SECURITY.md](SECURITY.md) —— 安全设计、风险与报告方式
- [README.en.md](README.en.md) —— English version

## 13. License

[MIT](LICENSE) © plugin-bastion-bridge-tianyue contributors

> 免责声明：本工具仅供授权运维、安全测试与学习研究使用。使用者须保证对目标服务器及堡垒机环境拥有合法操作权限，因滥用造成的后果与项目维护者无关。
