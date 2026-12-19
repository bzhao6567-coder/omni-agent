# OmniAgent

接入任意 **OpenAI 兼容接口** 的本地 Agent 运行时。同一套能力契约，覆盖 **Windows x64** 与 **Android arm64**。

> 它不是聊天客户端。模型只负责决策，真正干活的是被它调用的工具。

**当前进度：M1 主体完成** —— 模型可以自己决定读文件、列目录、跑命令：工具循环、工作区锁定、权限分级与二次确认都已可用；另有一套全屏 TUI（`omni tui`）供人工操作。工具调用回放留到 M2。

## 快速开始

内核零第三方依赖，Python 3.11+ 直接跑：

```bash
python -m omni                          # 进入交互会话
python -m omni run "解释这段报错"         # 单次执行
python -m omni models                   # 列出服务端模型
python -m omni tools                    # 列出可用工具
python -m omni config                   # 打印生效配置
```

想要更适合人工操作的全屏界面，再装一个可选依赖 `textual`：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[tui]"
.\.venv\Scripts\python.exe -m omni tui
```

TUI 里 `Enter` 发送、`↑/↓` 翻历史、`Ctrl+C` 中断生成（空闲时退出；**有选中文字时先复制**）、`Ctrl+L` 清屏、`Ctrl+R` 切思考显示；输入 `/` 会在输入框上方弹出命令列表，`↑/↓` 选择、`Tab` 补全并继续遍历、`Esc` 收起；`/help` 看全部斜杠命令。工具要确认时会弹窗，`y` 放行、`n` 拒绝。

### 启动脚本（免激活虚拟环境）

仓库根目录带一套便携脚本，自动选用 `.venv` 里的 Python（没有就回退到 `py -3` / `python`），并设好 UTF-8：

| 脚本（.bat / .ps1 各一份） | 作用 |
| --- | --- |
| `omni.bat` / `omni.ps1` | 通用入口，参数原样传给 `python -m omni` |
| `omni-tui.bat` / `omni-tui.ps1` | 全屏 TUI（等同 `omni tui`） |
| `omni-chat.bat` / `omni-chat.ps1` | 交互会话（等同 `omni chat`） |
| `omni-setup.bat` / `omni-setup.ps1` | 首次使用或换机器：建 `.venv` 并 `pip install -e ".[tui]"` |

```powershell
.\omni config
.\omni.bat --workspace D:\code\demo run "列出目录"
.\omni-tui.ps1
```

`.bat` 双击运行时窗口会停下来等按键；在终端里调用不会。脚本都可以从任意目录调用，`PYTHONPATH` 会指向仓库根目录。

文件工具（`read_file` / `list_dir`）锁定在 `--workspace` 内，路径越界直接当工具错误回喂：

```bash
python -m omni --workspace D:\code\demo run "列出目录，找出最大的三个文件"
```

`run_command` 是例外：它在真实 shell 里以工作目录为 cwd 执行，继承你账户的全部权限，`dir D:\别的目录` 一样读得到——它唯一的边界就是 `exec` 确认。**shell 不是沙箱**，需要真隔离得另外做白名单或容器。

`read` 级操作直接放行，`write` / `exec` 每次都要你按 `y`；`network` 默认禁止。`--yes` 可以一次性放行全部确认（自己清楚在做什么时再用）。模型的思考过程默认显示，用 `--no-reasoning` 或 `/reasoning` 可随时关掉。

默认连接 `http://127.0.0.1:8081/v1`（llama.cpp 的 llama-server）。接公网服务时：

```powershell
$env:OMNI_BASE_URL = "https://api.example.com/v1"
$env:OMNI_API_KEY  = "sk-..."
$env:OMNI_MODEL    = "gpt-4o-mini"
python -m omni chat
```

或写进 `~/.omni/config.toml`：

```toml
[server]
base_url = "https://api.example.com/v1"
api_key  = "sk-..."
model    = "gpt-4o-mini"
timeout  = 300

[chat]
system      = "你是一名简洁的编程助手"
temperature = 0.7

[ui]
show_reasoning = true   # 默认显示思考过程；不想看就设 false，或命令行加 --no-reasoning

[policy]
read    = "allow"
write   = "ask"
exec    = "ask"
network = "deny"
```

## 设计原则

1. **只接 API，端上不推理** —— 两端都不承担推理，因此不需要 tokenizer、embedding 或推理运行时。
2. **协议优先，双端原生** —— 共享消息模型、工具清单、存储 schema 与黄金用例，不共享 UI。
3. **单端先行，迁移留痕** —— 先在 Windows 写完整，模块按 `pure / thin / native` 标注耦合度。
4. **零依赖起步** —— 内核只用标准库，避免多 Python 环境下的安装摩擦；界面层（TUI）允许可选依赖。

## 目录

```
omni/            内核：配置、协议客户端、工具注册表、执行闸门、循环、渲染、日志
omni/tools/      内置工具：读文件、列目录、执行命令、用例检索
omni/tui/        全屏界面（可选依赖 textual）
contract/        工具契约（JSON Schema），双端迁移的同步点
tests/           单元测试（协议解析、重试、工作区与权限）
docs/md/         Markdown 文档：项目说明、需求、路线图、模块台账、双端对齐表、开发日志
docs/html/       HTML 阅读版：docs/html/index.html（统一目录、可点击跳转）
omni*.bat/.ps1   便携启动脚本（通用 / TUI / chat / setup）
```

## 路线图

- [x] M0 聊天 CLI：流式、思考分离、JSONL 留痕
- [x] M1 工具调用：读文件、列目录、执行命令，权限分级（回放留到 M2）
- [ ] M2 会话持久化与回放
- [ ] M3 代码库理解：检索、补丁
- [ ] M4 Android 端迁移

详细需求见 [`docs/md/REQUIREMENTS.md`](docs/md/REQUIREMENTS.md)，或打开 [`docs/html/index.html`](docs/html/index.html) 阅读 HTML 版。

## 关于

个人项目，用于验证一个工程问题：**同一套 Agent 内核，能否在桌面与移动端保持可验证的一致行为？**

## 许可证

[MIT](LICENSE) © 2026 Vkbn (bzhao6567-coder)
