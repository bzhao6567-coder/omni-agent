# OmniAgent 项目说明：结构、功能与算法

> 版本 0.5.0 ｜ 最近更新：2026-12-19 ｜ 配套文档：
>
> [REQUIREMENTS.md](REQUIREMENTS.md)
>
> （需求唯一来源）、
>
> [SPRINT.md](SPRINT.md)
>
> （执行顺序）、
>
> [MODULES.md](MODULES.md)
>
> （平台耦合等级）、
>
> [DEVLOG.md](DEVLOG.md)
>
> （变更记录）

OmniAgent 是一个接入任意 **OpenAI 兼容接口** 的本地 Agent 运行时。内核（`omni/` 除 `tui/` 外）只用 Python 标准库，TUI 层可选依赖 textual；同一套工具契约预留 Windows x64 与 Android arm64 双端实现。

## 1. 分层结构



```
界面层      omni/cli.py（chat / run / models / config / tools）
            omni/tui/   （全屏终端界面，textual）
              │ 调 run_turn()，接 Sink 协议
              ▼
循环层      omni/loop.py        模型 → 工具 → 模型，直到给出答案或用完步数
              ├─ omni/llm.py        OpenAI 兼容 SSE 客户端（流式 / 重试 / 错误分类）
              ├─ omni/registry.py   工具注册表 + JSON Schema
              ├─ omni/executor.py   权限闸门（allow / ask / deny + 二次确认）
              │      └─ omni/platform.py  工作区锁定 / 编码兜底 / shell 执行
              │      └─ omni/tools/       内置工具（read_file / list_dir / run_command / search_cases）
              ├─ omni/trace.py      JSONL 调用留痕
              └─ omni/render.py     终端 ANSI 渲染状态机
基础层      omni/config.py        默认值 < TOML 文件 < 环境变量 < 命令行参数
```

**一次&#x20;**`omni run "列出目录"`**&#x20;的完整数据流**：



1. `cli.main()` 把 stdout/stderr 设为 UTF-8，`parse_args` 解析参数。

2. `config.load()` 读 `~/.omni/config.toml` 并叠加 `OMNI_*` 环境变量，`apply_overrides()` 再叠命令行参数。

3. `build_runtime()` 导入 `omni.tools`（导入即注册 4 个工具），构造 `Workspace` 与 `Executor` 并挂上 trace 和确认回调。

4. `cmd_run()` 建 `history`（可选 system + user），调用 `loop.run_turn()`。

5. `run_turn()` 每个 step 调用 `LLMClient.chat_stream()`：SSE 增量拼成 `content` / `reasoning` / `tool_calls`，写一条 `reply` trace。

6. 若有 `tool_calls`：参数 JSON 解析 → `Executor.run()` 过权限策略 → 执行工具 → 结果文本作为 `role=tool` 消息追加回 `history` → 进入下一个 step。

7. 没有工具调用时把 assistant 正文追加回 `history` 并返回；`trace` 落在 `~/.omni/traces/<时间>-<6位hex>.jsonl`。

## 2. 目录结构（全量文件）



```
omni-agent/
├─ omni/                     内核（零第三方依赖）
│  ├─ __init__.py            版本号 0.5.0
│  ├─ __main__.py            支持 python -m omni
│  ├─ cli.py                 命令行入口：chat / tui / run / tools / models / config
│  ├─ config.py              配置 dataclass 与加载、URL 归一化
│  ├─ llm.py                 OpenAI 兼容客户端：SSE 流式、重试、模型探测
│  ├─ loop.py                Agent 单循环：工具调用增量合并、步数上限、取消
│  ├─ registry.py            工具注册表、@tool 装饰器、Schema 生成
│  ├─ executor.py            权限闸门：策略判定、二次确认、异常转错误文本
│  ├─ platform.py            工作区锁定、编码兜底、子进程执行
│  ├─ render.py              CLI 渲染：思考 / 正文分流与 ANSI 状态机
│  ├─ trace.py               JSONL 留痕（不记 API Key）
│  ├─ tools/
│  │  ├─ __init__.py         导入即注册内置工具
│  │  ├─ files.py            read_file、list_dir
│  │  ├─ shell.py            run_command
│  │  └─ search.py           search_cases（BM25 用例检索）
│  └─ tui/
│     ├─ __init__.py         launch 导出（缺 textual 时 ImportError 由 cli 提示）
│     ├─ app.py              ChatApp：转录区 + 输入框 + 补全 + 状态栏 + 线程桥
│     └─ screens.py          ConfirmScreen：y/n 模态确认弹窗
├─ tests/                    27 个单测（全部不调用真实模型）
│  ├─ test_retry.py          等量抖动、Retry-After、错误分类（本地 stub HTTP 服务）
│  ├─ test_stream.py         SSE 解析、reasoning 双字段兼容
│  ├─ test_tools.py          工作区锁定、文件工具、权限闸门、Schema 形状
│  ├─ test_cli.py            tools --out 的 UTF-8 / 无 U+FFFD / 纯 LF
│  └─ test_tui.py            Textual 无头测试：挂载、流式回填、/reset、补全与 Tab 遍历
├─ contract/
│  └─ tool.schema.json       工具契约（由 omni tools --json --out 生成，双端同步点）
├─ docs/
│  ├─ md/                    Markdown 原始文档
│  │  ├─ ARCHITECTURE.md     项目说明：结构、功能与算法
│  │  ├─ REQUIREMENTS.md     需求条目（唯一来源）+ 里程碑 + 约定
│  │  ├─ SPRINT.md           路线图：核心线（P0）+ 扩展线（P1–P3）
│  │  ├─ MODULES.md          模块平台耦合台账（pure / thin / native）
│  │  ├─ PARITY.md           双端对齐表与判据
│  │  └─ DEVLOG.md           开发日志（倒序）
│  └─ html/
│     └─ index.html          由 md 内容整理的阅读版 HTML（统一目录 + 可跳转）
├─ omni*.bat / omni*.ps1     便携启动脚本（omni / omni-tui / omni-chat / omni-setup 各两份）
├─ pyproject.toml            包信息；可选依赖 tui = textual>=1.0；入口 omni = omni.cli:main
└─ README.md / LICENSE / .gitattributes / .gitignore
```

## 3. 逐文件说明

### 3.1 入口与配置



| 文件                 | 行数  | 职责与关键点                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ------------------ | --- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `omni/__init__.py` | 5   | 只放 `__version__`，与 pyproject 保持一致（0.5.0）                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `omni/__main__.py` | 8   | `python -m omni` 转发到 `cli.main()`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `omni/cli.py`      | 362 | `build_parser()` 定义全局参数（`--base-url` / `--model` / `--key` / `--system` / `--show-reasoning` / `--no-reasoning` / `--no-color` / `--no-trace` / `--workspace` / `--yes` / `--no-tools` / `--max-steps`）与六个子命令；`apply_overrides()` 叠加命令行参数；`make_confirm()` 生成二次确认回调（`--yes` 恒真、非交互直接拒、交互问 `[y/N]`）；`build_runtime()` 装配 Workspace + Executor；`handle_command()` 处理 `/help /exit /reset /system /model /tools /reasoning`；`cmd_chat()` 是 REPL（Ctrl+C / APIError 时回滚本轮 history）；`cmd_run()` 单次执行；`cmd_config()` 打印配置（key 打码）；`cmd_tools()` 可 `--json` / `--out` 导出契约；`main()` 统一把流设 UTF-8 |
| `omni/config.py`   | 120 | `Config` dataclass 承载全部运行参数；`load()` 读 `~/.omni/config.toml`（`OMNI_HOME` 可换目录）再叠 `OMNI_*` 环境变量；`api_root()` 归一化：去掉尾部 `/`，不以 `/v1` 结尾就补 `/v1`，再派生 `chat_url`、`models_url`；`DEFAULT_POLICY = read=allow, write=ask, exec=ask, network=deny`                                                                                                                                                                                                                                                                                                                                               |

### 3.2 协议与循环



| 文件             | 行数  | 职责与关键点                                                                                                                                                                                                                                                                                                |
| -------------- | --- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `omni/llm.py`  | 243 | `Chunk` dataclass 统一承载 content /reasoning/finish\_reason /usage/tool\_calls；`reasoning_text()` 同时认 `reasoning_content`（优先）与 `reasoning`；`retry_delay()` 等量抖动；`parse_retry_after()` 支持秒数和 HTTP-date；`LLMClient._open()` 分类重试 + 总预算；`chat_stream()` 逐行解析 SSE 并 yield `Chunk`；`model` 属性懒探测 `/v1/models` |
| `omni/loop.py` | 153 | `Sink` Protocol（`reasoning` / `content` / `end` / `note`）解耦界面；`_merge_calls()` 按 index 拼流式 `tool_calls`；`_parse_arguments()` 校验 JSON 对象；`run_turn()` 是唯一的 Agent 循环：每步写 `reply` trace、处理工具调用、把 `role=tool` 消息回喂、`max_steps` 截断、`cancel` 事件抛 `KeyboardInterrupt`、通过 `stats` 回传 usage/elapsed\_s/steps   |

### 3.3 工具与安全



| 文件                     | 行数  | 职责与关键点                                                                                                                                                                                                                        |
| ---------------------- | --- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `omni/registry.py`     | 96  | `Tool` frozen dataclass（name / description / permission / parameters / func）；`Tool.schema()` 生成 OpenAI tools 元素；`Registry` 负责增查与校验（重名、未知权限级）；`@tool` 装饰器写入模块级 `GLOBAL`；`ToolContext` 只暴露 workspace 与 trace                    |
| `omni/executor.py`     | 74  | `Executor.run(name, args)` 返回 `(结果文本, 动作)`：查工具 → 读 `policy[permission]` → allow / ask（`confirm(preview)`，无回调或拒绝即 deny）/deny → 执行；越界、文件不存在及其他异常统统转成 `错误：...` 文本记 trace 并回喂模型，不向上抛                                              |
| `omni/platform.py`     | 75  | `Workspace.resolve()` 路径锁定；`read_text()` 上限 200000 字节；`run()` 用 `subprocess.run(shell=True, cwd=root, capture_output=True, timeout=...)` 合并 stdout+stderr；`decode_output()` utf-8 → gbk → utf-8 replace；`OutsideWorkspace` 异常 |
| `omni/tools/files.py`  | 88  | `read_file`：带 `行号\|` 的切片读取，默认 200 行、最多 2000 行，超出给续读 offset 提示；`list_dir`：目录在前、按名排序，最多 500 项，标注 `[目录]/` 或 `[文件] 大小 B`                                                                                                          |
| `omni/tools/shell.py`  | 48  | `run_command`：permission=exec；timeout 默认 30s、夹在 1–120s；输出 trim 后超 8000 字符截断；返回 `退出码 N` + 输出；工具描述明说继承用户全部权限                                                                                                                    |
| `omni/tools/search.py` | 187 | `Case` dataclass；`tokenize()` 英文按词、中文按单字 + 相邻双字；`load_cases()` 读 `cases/` 下 md 与 jsonl 并按 id 去重（最多 500 条）；`BM25` 类建内存索引并打分；`rank()` 是对外唯一排序入口；`search_cases` 工具做参数清洗（k 默认 5、最多 20）并输出带分数的片段                                   |

### 3.4 记录与渲染



| 文件               | 行数 | 职责与关键点                                                                                                                                                                    |
| ---------------- | -- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `omni/trace.py`  | 35 | `Trace(enabled)` 在 `~/.omni/traces/` 新建 `<时间>-<uuid前6位>.jsonl`；`record(event, **fields)` 追加一行 `{ts, event, ...}`；API Key 不进白名单字段                                          |
| `omni/render.py` | 74 | `enable_ansi()` 用 `os.system("")` 打开 Windows 控制台 VT 模式；`Printer` 维护 `_thinking` / `_reasoning_open` 两个状态位，分别处理「隐藏思考时只显示 思考中…」「显示思考时用 DIM 包住并在切正文时 RESET」；每次 write 都 flush |

### 3.5 TUI



| 文件                    | 行数  | 职责与关键点                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| --------------------- | --- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `omni/tui/app.py`     | 539 | `COMMANDS` 命令表（同时驱动补全与 /help）；`HELP_TEXT`；`copy_windows()` ctypes 调 Win32 剪贴板；`PromptInput` 输入历史（↑↓）；`StreamSink` 50ms 节流 + `call_from_thread` 回 UI 线程；`ChatApp` 布局 Header / VerticalScroll 转录区 / 补全浮层 / 输入框 / 状态栏，`@work(thread=True, exclusive=True, group="turn")` 跑一轮，`_confirm` 用 `push_screen` + `threading.Event.wait(300)` 跨线程等确认；`on_input_changed` + `_completed_value` 处理补全自触发；`action_interrupt` Ctrl+C 有选区先复制、忙时置 cancel、空闲退出；`launch()` 组装内核并 `app.run()` |
| `omni/tui/screens.py` | 42  | `ConfirmScreen(ModalScreen[bool])`：y /n/ Esc 与按钮，`dismiss(bool)` 返回确认结果                                                                                                                                                                                                                                                                                                                                                                                                 |

### 3.6 测试、契约与工程文件



| 文件                              | 职责                                                                                                                                                                     |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `tests/test_retry.py`           | 用本地 `http.server` 伪造可重试 / 不可重试响应，验证抖动下界、Retry-After（秒与日期）、4xx 不重试、重试耗尽                                                                                                 |
| `tests/test_stream.py`          | stub SSE 服务验证 `reasoning_content` 优先、`reasoning` 兜底、usage 收集                                                                                                           |
| `tests/test_tools.py`           | `Workspace.resolve` 越界拦截；read\_file 行号与切片；list\_dir；Executor 四种决策；未知工具；越界转错误；Schema 形状                                                                                 |
| `tests/test_cli.py`             | 调 `omni tools --out` 写出文件，断言合法 UTF-8、中文完整、无 U+FFFD、纯 LF                                                                                                                |
| `tests/test_tui.py`             | Textual `run_test` 无头：挂载、提交一条消息流式回填、`/reset` 保留 system、补全列表与 Tab 遍历                                                                                                    |
| `contract/tool.schema.json`     | 4 个工具的 OpenAI tools JSON Schema，作为双端共享契约                                                                                                                               |
| `omni.bat` / `omni.ps1` 等 8 个脚本 | 便携启动：优先 `.venv\Scripts\python.exe`，回退 `py -3` / `python`；设 `PYTHONUTF8=1` 与 `PYTHONPATH=仓库根`；`.bat` 双击结束时 pause（`OMNI_NO_PAUSE=1` 关闭）；`omni-setup` 建 venv 并安装 `.[tui]` |
| `pyproject.toml`                | 包名 omni-agent、requires-python >=3.11、零强制依赖、`[tui]` 可选 textual>=1.0、控制台入口 `omni = omni.cli:main`                                                                        |
| `.gitattributes`                | `* text=auto eol=lf`，但 `*.bat` / `*.cmd` / `*.ps1` 固定 CRLF                                                                                                             |

## 4. 核心算法与设计思想

### 4.1 SSE 流式解析与 chunk 归一化（`llm.py`）



* 请求 `stream: true`，`urlopen` 返回的响应对象可直接逐行迭代，天然流式、无缓冲阻塞。

* 只认 `data:` 行：跳过空行与 `:` 注释行，`data: [DONE]` 结束；`json.loads` 失败则跳过该行（容忍非标准帧）。

* 把各家差异收敛到 `Chunk` 一个入参：


  * 思考字段：`reasoning_content` → `reasoning` 二选一；

  * 用量字段：优先标准 `usage`，没有就用 llama.cpp 的 `timings`（`prompt_n` / `predicted_n` 换算成 prompt/completion/total tokens）。

* 这一层刻意不认识 Agent，只做「送 messages，吐增量」，方便单测与替换传输层。

### 4.2 `tool_calls` 的流式增量合并（`loop.py · _merge_calls`）



* 模型把一次函数调用的 `arguments` 拆成多个 delta 片段，片段用 `index` 标识属于第几个调用。

* 用 `pending: dict[int, dict]` 做「槽位累加」：`id`、`name` 只接受非空值，`arguments` 用字符串拼接；流结束后按 `index` 升序还原列表，空 id 用 `call_{step}_{index}` 兜底。

* 拼完再 `json.loads` 校验为 dict；解析失败不抛异常，而是把「参数不是合法 JSON」作为工具结果回喂给模型，让它自己重试或换工具。

### 4.3 重试：错误分类 + 等量抖动 + Retry-After + 总预算（`llm.py`）



* **错误分类**：仅 `408 / 425 / 429 / 500 / 502 / 503 / 504` 与连接类异常可重试；其余 4xx 直接抛 `APIError`（不浪费重试）。

* **等量抖动（equal jitter）**：

$ 
  \text{nominal} = \min(\text{cap},\ \text{base} \times 2^{\text{attempt}}), \qquad
  \text{delay} = \frac{\text{nominal}}{2} + \text{uniform}\!\left(0,\ \frac{\text{nominal}}{2}\right)
   $

下界固定为标称值一半，避免 full jitter 抽到接近 0 导致「瞬间重试」；上界为标称值。默认 `base=0.5s`、`cap=8s`、`retry_max=3`。



* **Retry-After**：支持纯秒数与 HTTP-date（无时区按 UTC），取 `min(hint, cap)`；有头时优先于退避公式。

* **总预算**：进入 `_open` 时记 `deadline = monotonic() + 30s`，每次睡之前检查 `now + delay > deadline` 就放弃，保证失败场景总耗时可控。

* 一旦开始返回流就不再重试（由 `_open` 返回响应对象的时机决定）。

### 4.4 工具注册表与契约驱动（`registry.py`）



* 装饰器 `@tool(...)` 把普通函数包装成 `Tool` 并存进模块级 `GLOBAL` 注册表；`omni/tools/__init__.py` 导入四个工具模块即完成注册。加工具不改 `loop.py`。

* `Registry.schemas()` 从 `Tool.parameters` 直接生成 OpenAI `tools` 数组；`omni tools --json --out contract/tool.schema.json` 落盘成契约，跨端以它为准。

* 权限等级固定四档（read /write/exec /network），注册时校验；`ToolContext` 只给 workspace 和 trace，工具拿不到配置和网络凭证。

### 4.5 工作区锁定（`platform.py · Workspace.resolve`）



* 相对路径拼到 root；绝对路径原样；`Path.resolve()` 归一化 `..` 和符号链接后再判定：`resolved == root` 或 `root in resolved.parents`，否则抛 `OutsideWorkspace`。

* 只覆盖路径型工具（`read_file` / `list_dir` / `search_cases`）。`run_command` 走 `subprocess.run(shell=True, cwd=root)`，继承当前用户全部权限，可访问工作区外（T-08 已知边界，exec 确认是唯一闸门）。

* 命令输出编码兜底：`utf-8` → `gbk` → `utf-8 replace`，解决中文 Windows 控制台代码页不一致。

### 4.6 权限闸门与错误回喂（`executor.py`）



* 决策表：`policy.get(permission, "deny")`；`ask` 时拼 `name(k=v, ...)` 预览交给 `confirm` 回调。CLI 是 `[y/N]` 输入，TUI 是模态弹窗，非交互场景默认拒绝。

* 工具结果统一以字符串回喂；**异常也是结果**：越界、不存在、超时、工具内部错误都转成 `错误：...`，模型看到的是可读文本而不是崩溃栈，可以自行换路。

* 每次调用写 `tool` trace：工具名、参数、动作（allow/ask/deny/error）、结果前 500 字。

### 4.7 Agent 单循环（`loop.py · run_turn`）



```
schemas = registry.schemas()            # use_tools 关闭时为空
for step in 1 .. max_steps:
    流式请求 chat_stream(history, tools=schemas)
        累计 content / thoughts / usage / pending tool_calls
    写 trace("reply", model, content, reasoning, usage, elapsed_s, step)
    if 没有 tool_calls:
        history += assistant(content)
        return content
    history += assistant(content, tool_calls)
    for call in calls:
        args = parse(arguments)            # 失败 → 错误文本
        result, action = executor.run(name, args)
        history += {"role": "tool", "tool_call_id": id, "content": result}
    if step == max_steps: 提示并返回
```



* `history` 是唯一会话状态；每轮增量写回，因此「工具调用 → 结果 → 再次请求」自然串起来。

* `cancel` 事件在每个 chunk 检查一次，置位即抛 `KeyboardInterrupt`；调用方（cli /tui）负责回滚本轮新加的 history（`del history[mark:]`），保证中断后上下文干净。

* `stats` 是调用方传入的字典，回传 usage /elapsed\_s/steps 给 TUI 状态栏。

### 4.8 CLI 渲染状态机（`render.py · Printer`）



* 两个布尔位描述状态：`_thinking`（是否正在显示「思考中…」占位）、`_reasoning_open`（是否已进入 DIM 的思考输出段）。

* 隐藏思考时：首个 reasoning 只打 `\r思考中…`，等真正正文或 `end()` 时用 `\r\033[K` 擦掉占位再写正文。

* 显示思考时：首次输出进入 DIM，切正文先 RESET 并空一行，`end()` 保证样式复位并换行。

* 每次写都 `flush()`，保证流式可见；不开颜色时退化为纯文本。

### 4.9 BM25 用例检索（`tools/search.py`）



* **分词**：英文数字按 `[a-zA-Z0-9_]+`；中文连续段拆成「单字 + 相邻双字 bigram」—— 不引入分词库也能兼顾单字命中与词组相关性。

* **索引**：内存里对每条用例建词频 `Counter`，算平均文档长度 `avgdl` 与词项文档频率 `df`。

* **打分**：

$ 
  \text{idf}(t) = \ln\!\left(1 + \frac{N - df(t) + 0.5}{df(t) + 0.5}\right)
   $

$ 
  \text{score}(q, d) = \sum_{t \in q} \text{idf}(t) \cdot \frac{f(t, d)\,(k_1 + 1)}{f(t, d) + k_1 \left(1 - b + b\,\frac{|d|}{\text{avgdl}}\right)}
   $

取 `k1 = 1.5`、`b = 0.75`；同分按文档下标稳定排序。



* 用例来源：`cases/` 下 `*.md`（每文件一条，首行非空行当标题）与 `*.jsonl`（`{id,title,body}`），按 id 去重，上限 500 条；每次查询重建索引（语料小，省掉持久化复杂度）。

* `rank(base, query, k)` 是唯一排序入口：将来换向量召回只改这个函数，工具契约与上层不变。

### 4.10 TUI 线程模型与流式节流（`tui/app.py`）



* UI 主线程只做渲染；一轮对话通过 `@work(thread=True, exclusive=True, group="turn")` 丢到工作线程跑 `run_turn()`，exclusive 保证同一时刻只有一轮生成。

* `StreamSink` 实现 `Sink` 协议做「工作线程 → UI 线程」的桥：


  * 文本先在 sink 内累加（不可变字符串替换，避免跨线程共享可变状态）；

  * `_flush` 以 50ms（约 20fps）节流，`end()` 强制刷最后一帧；

  * 通过 `app.call_from_thread(app.render_stream, reason, content)` 在 UI 线程更新 `Static`（思考）与 `Markdown`（正文）并滚到底。

* 确认弹窗跨线程：工作线程调用 `call_from_thread(push_screen, ConfirmScreen(preview), callback)`，然后在 `threading.Event.wait(300)` 上阻塞；弹窗 `dismiss(bool)` 触发 callback 置结果并 `set()` 唤醒工作线程。超时 300s 视为拒绝。

* 取消：`_cancel` 事件传给 `run_turn`；Ctrl+C 先看 `screen.get_selected_text()`，有选区走剪贴板（Windows 用 ctypes 调 Win32 `OpenClipboard` / `SetClipboardData`，其它平台回落 OSC 52），无选区且忙时置 cancel，空闲时退出。

* 补全状态机：`/` 开头且不含空格时对 `COMMANDS` 做前缀匹配，渲染浮层；`move_suggest(±1)` 取模循环；Tab 把当前项写回输入框并让高亮下移一格（连续按即遍历）；Esc `hide_suggest(mute=True)` 收起直到内容再变。**自触发陷阱**：写回输入框会触发 `Input.Changed` 再次计算匹配，用 `_completed_value` 比对并跳过那一次事件，否则候选列表被截成一项、Tab 遍历断裂。

* `PromptInput` 自带输入历史与游标，↑↓ 只有在补全浮层未激活时才翻历史。

### 4.11 配置优先级、编码与契约导出（`config.py` / `cli.py`）



* 配置来源优先级：dataclass 默认值 → `~/.omni/config.toml` → `OMNI_*` 环境变量 → 命令行参数。

* `api_root()` 归一化：任一形式 `http://host:8081`、`http://host:8081/v1`、带尾斜杠都能得到 `/v1/chat/completions` 与 `/v1/models`。

* 编码处理链：入口 `sys.stdout/stderr.reconfigure(encoding="utf-8", errors="replace")`；Windows 开启 VT 序列；`omni tools --out` 由 Python 以 UTF-8 + LF 直接写文件，**不经过 PowerShell 管道**（管道会用控制台代码页解码原生 stdout，把中文变成 U+FFFD）。

### 4.12 无头测试思想（`tests/`）



* 协议层不连真模型：用标准库 `http.server` 起本地 stub，按预设脚本返回 SSE / 错误状态，验证重试次数、等待区间、字段兼容。

* 工具与闸门用临时目录与假 `confirm` 回调，直接断言返回值与 trace 动作。

* TUI 用 `App.run_test()` 无头驱动，注入 StubClient，不依赖终端也不花 token。

## 5. 当前状态与阅读建议



* **已完成**：M0 聊天 CLI（流式、思考双字段、重试退避）、M1 工具循环与权限（4 个工具、工作区锁定、allow/ask/deny、JSONL trace）、Textual 全屏 TUI（命令补全、Ctrl+C 选区复制、默认显示思考、`/reasoning` 无参数切换）。版本 0.5.0，27 个单测通过。

* **接下来**：按 [SPRINT.md](SPRINT.md) 核心线（P0）依次做 `O-02`（trace 增加 trace\_id /step/ 工具耗时）→ `O-01`（`omni stats`）→ `E-01`（评测集与 `omni eval`）→ `P-03` → `R-01` → `T-09`；扩展线按 P1 → P2 → P3 记录在案。

* **建议阅读顺序**：`config.py` → `llm.py` → `loop.py` → `registry.py` → `executor.py` → `platform.py` → `tools/*` → `cli.py` → `tui/app.py`。