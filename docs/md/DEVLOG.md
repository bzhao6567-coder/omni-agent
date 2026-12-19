# 开发日志

按时间倒序。每条只记：做了什么、动了哪些文件、契约是否变更。

## 2026-12-19 · 文档目录分层：md 与 html 分开放置，新增 HTML 阅读版

- `docs/` 下新建 `docs/md/` 与 `docs/html/`；原 `docs/*.md` 六个文件全部移入 `docs/md/`
- 新增 `docs/html/index.html`：单文件自包含的 HTML 阅读版，内容由 `docs/md/` 整理而来——统一侧边目录（可点击跳转 + 滚动高亮）、按「概览 → 架构 → 目录 → 文件 → 算法 → 需求 → 路线图 → 工程 → 日志」由浅入深组织；需求表支持状态/优先级筛选与搜索，开发日志可折叠
- README 与 ARCHITECTURE.md 的目录说明同步更新（链接指向 `docs/md/…` 与 `docs/html/index.html`）
- 契约变更：无

## 2026-12-18 · 弃用 INTERVIEW.md，新增项目说明 ARCHITECTURE.md

- 按用户决定删除 `docs/INTERVIEW.md`（面试材料弃用）；README 的 docs 目录说明同步更新
- 新增 `docs/ARCHITECTURE.md`：分层结构、一次调用的完整数据流、全量文件清单（含行数）、逐文件职责、12 条核心算法与设计思想（SSE 解析与 chunk 归一化、tool_calls 增量合并、等量抖动重试 + Retry-After + 总预算、注册表与契约、工作区锁定、权限闸门与错误回喂、Agent 单循环、渲染状态机、BM25、TUI 线程模型与节流、补全状态机、配置优先级与编码处理、无头测试）
- 实测本机 8081 llama-server 可用：`omni models` 返回 `Qwen4-35B-A3B-Q4_K_M`；`omni --no-tools run` 冒烟 1.83s / 52 tok，思考过程正常显示
- 契约变更：无

## 2026-12-16 · 便携启动脚本；取消砍线，计划改为核心线 + 扩展线

- 仓库根目录新增 8 个启动脚本：`omni` / `omni-tui` / `omni-chat` / `omni-setup` 各一份 `.bat` 与 `.ps1`。自动选 `.venv\Scripts\python.exe`，没有则回退 `py -3` / `python`；设 `PYTHONUTF8=1` 并把仓库根目录放进 `PYTHONPATH`，可从任意目录调用；`.bat` 双击运行时结束后暂停（`OMNI_NO_PAUSE=1` 可关）
- `.gitattributes` 追加 `*.bat` / `*.cmd` / `*.ps1` 固定 CRLF
- REQUIREMENTS：取消 M4 / M5 冻结；新增 E-02（压测基准 → `docs/BENCH.md`，原砍线项「压测细节」）与 C-03（代码库检索 RAG，原砍线项「RAG」）；约定写明 P0 核心线 / P1–P3 扩展线，不再砍线；共 56 条
- SPRINT.md 重写：删掉砍线节，拆成核心线（P0，阶段一至三）与扩展线（P1 → P2 → P3，共 30 项）；原砍线 6 项全部归位并标注
- README 增加「启动脚本」小节；契约变更：无

## 2026-12-16 · 按岗位 JD 补齐需求；排期改为顺序制

- 按新石器慧通「AI Agent 开发实习生」JD 对表，REQUIREMENTS 新增 M2.5「基础设施与评测」14 条：O-01/O-02（指标与链路）、E-01（评测）、R-01/R-02（并发 / 检查点）、SK-01（Skill）、MCP-01/MCP-02、MA-01（最小多 Agent）、T-09/T-10（HTTP 工具层与 GitLab/Jira 适配）、SVC-01（omni serve）、CI-01（CI/Docker）、LANG-01（Go 样例）
- 边界「多智能体不引入编排层」改为「只做最小双角色（MA-01）」；M4 / M5 标注岗位主线期间冻结；P-03 升为 P0
- SPRINT.md 去掉日期，改为按先后顺序的执行清单（阶段一至六），砍线同步重排
- 修正需求表头部统计（此前写已实现 23 / 部分 1，实际 22 / 2）；共 54 条
- 契约变更：无

## 2026-12-13 · 契约导出改为 Python 直接落盘

- 新增 `search_cases` 工具（BM25，纯标准库）：`tokenize` 英文按词、中文按单字 + 相邻双字；`rank()` 是换向量召回的唯一切换点
- `omni tools` 新增 `--out PATH`：由 Python 以 UTF-8 + LF 直接写文件，不再经过 shell 管道
- 起因：`python -m omni tools --json | Set-Content` 在中文 Windows 上出乱码。`Set-Content -Encoding utf8` 本身没错，坏在管道——PowerShell 用控制台代码页解码原生进程的 stdout，遇到 UTF-8 字节就产生 U+FFFD，再编码落盘就固化成乱码
- 契约重新生成：4 个工具，`json.load` 通过，无替换字符
- 新增 `tests/test_cli.py`：断言导出文件是合法 UTF-8、含中文、无 U+FFFD、纯 LF
- 版本 0.5.0；27 个测试通过

## 2026-12-11 · 默认显示思考过程 + 面试材料

- `Config.show_reasoning` 默认改 True：模型一开口就能看到思考，不用每次加 `--show-reasoning`
- CLI 新增 `--no-reasoning`（`--show-reasoning` 保留为兼容别名，文案标注"已默认开启"）；`/reasoning` 仍可随时切换
- 新增 `docs/INTERVIEW.md`：技术栈总表、10 个可深讲的技术点、15 个高频问答、能力边界与 30 天补齐计划、5 分钟演示脚本
- NFR-02 改为「部分」：`tui/app.py` 539 行超过自定的 400 行上限，记入待拆分
- 契约变更：无

## 2026-12-10 · /reasoning 改为切换式

- `/reasoning` 不带参数即取反；`/reasoning on|off` 仍可显式指定，CLI 与 TUI 行为一致
- 需求新增 A-02（shell 真隔离），按用户要求搁置到 M4；T-08 备注同步
- 新增 1 个无头用例：两次 `/reasoning` 往返、带参数显式设置
- 契约变更：无

## 2026-12-10 · 选区复制与 shell 边界澄清

- `Ctrl+C` 改成「有选区就先复制」：`screen.get_selected_text()` 非空则写剪贴板并清选区，否则才是中断/退出
- Windows 走 Win32 剪贴板（ctypes 调 `OpenClipboard` / `SetClipboardData`，UTF-16LE），不依赖终端是否支持 OSC 52；其他平台回落 `App.copy_to_clipboard`
- 需求新增 T-08：shell 不是沙箱。`run_command` 以工作目录为 cwd，但继承用户全部权限，`dir D:\其它目录` 可读；T-04 的锁定只覆盖 `read_file` / `list_dir`
- `run_command` 的工具描述补上这一点（模型据描述向用户解释，不会再按"只能在工作目录"来回答）；`contract/tool.schema.json` 重新生成
- 新增 1 个无头用例：`Ctrl+C` 在有选区时走复制、不打断空闲状态
- 契约变更：`contract/tool.schema.json`（描述文案）

## 2026-12-10 · 全屏 TUI（FR-18）

- 技术栈选 `textual`（三选一里唯一自带输入历史、弹窗与布局的）；内核仍零依赖，textual 进 `[project.optional-dependencies] tui`
- 新增 `omni/tui/app.py`：`ChatApp` = Header + 转录区 + 输入框 + 状态栏；`StreamSink` 把内核增量按 20fps 搬到 UI 线程
- 工作线程用 `@work(thread=True, exclusive=True)` 跑 `run_turn`；`_confirm` 用 `push_screen` + `threading.Event` 阻塞工作线程等确认结果
- 快捷键：Ctrl+C 中断生成（空闲时退出）、Ctrl+L 清屏、Ctrl+R 切思考；斜杠命令 `/help /reset /clear /model /tools /reasoning /exit`
- 新增 `omni/tui/screens.py`：`ConfirmScreen(ModalScreen[bool])`，y / n / Esc 与按钮
- 输入 `/` 在输入框上方浮出命令列表：`↑`/`↓` 选择、`Tab` 补全并把高亮下移（连按即遍历）、`Esc` 收起；命令表 `COMMANDS` 同时驱动 `/help` 文案，避免两处漂移
- 补全写回输入框时用「值比对」跳过自己触发的那次 `Changed`，否则列表会被重算成只剩一项，遍历断掉
- `omni/loop.py` 抽出 `Sink` Protocol（`reasoning` / `content` / `end` / `note`），新增 `stats` 出参与 `cancel` 事件
- `omni/cli.py` 加 `tui` 子命令；缺 textual 时提示 `pip install -e ".[tui]"`
- 踩坑：`StreamSink` 的实例属性 `self.content` 遮蔽了同名方法，`run_turn` 调用时抛 `'str' object is not callable`，改名为 `content_text` / `reason_text`
- 新增 `tests/test_tui.py`（4 个无头用例）：挂载状态、提交流式回填、`/reset` 保留 system、补全列表与 Tab 遍历
- 实测：真机模型在 TUI 内自行 `read_file` 并作答，状态栏显示 17 tok / 1.5s / 2 步
- 契约变更：无

## 2026-12-10 · M1 工具循环与权限

- 新增 `omni/registry.py`：工具 = 名字 + 描述 + 权限等级 + JSON Schema + 函数，装饰器注册
- 新增 `omni/platform.py`：`Workspace` 锁定根目录，`resolve()` 越界即抛；命令输出按 UTF-8 / GBK 兜底解码
- 新增 `omni/executor.py`：`allow` 放行、`ask` 逐次确认、`deny` 直接拒；被拒也回喂给模型
- 新增 `omni/tools/`：`read_file`（带行号、可 offset/limit）、`list_dir`、`run_command`（30s 超时、输出截断）
- 新增 `omni/loop.py`：流式 tool_calls 增量按 index 合并，多步循环，`--max-steps` 默认 8
- `omni/llm.py`：`chat_stream` 支持 `tools` 参数，`Chunk` 带 `tool_calls`
- `omni/config.py`：新增 `workspace` / `max_steps` / `auto_approve` / `use_tools` / `[policy]`
- `omni/cli.py`：`--workspace` `--yes` `--no-tools` `--max-steps`，新增 `tools` 子命令与 `/tools`
- 新增 `contract/tool.schema.json`：`python -m omni tools --json` 生成，双端同步点
- 新增 `tests/test_tools.py`（13 个用例）：越界拦截、行号、状态码、ask/deny/allow 三条路径
- 实测：模型自行调用 `list_dir` + `read_file` 并总结；`exec` 在非交互下按拒绝处理；越界路径返回错误而非崩溃
- 契约变更：新增 `contract/tool.schema.json`

## 2026-12-10 · 思考内容兼容 reasoning 字段（Q-02）

- `omni/llm.py` 新增 `reasoning_text()`：`reasoning_content` 与 `reasoning` 都认，前者优先
- 新增 `tests/test_stream.py`：本地 SSE 服务模拟两种字段名混流，验证拼接结果与优先级
- 需求表 FR-03 备注同步为「两种字段名都认」；Q-02 从决策落到实现
- 契约变更：无

## 2026-12-09 · 需求表改用 Markdown

- `docs/requirements.csv` 换成 `docs/REQUIREMENTS.md`：背景、边界、里程碑与 37 条条目收进一个文件，条目按版本分组
- 原 `REQUIREMENTS.md` 里与条目重复的 FR/NFR 清单删除，避免两份清单漂移
- 保留大写文件名：Windows 大小写不敏感，`requirements.md` 与 `REQUIREMENTS.md` 会指向同一个文件
- 契约变更：无

## 2026-12-09 · 重试策略（FR-05）

- `_open()` 改为错误分类 + 指数退避 + 等量抖动，尊重 `Retry-After`，并加总预算
- 可重试状态码：408 / 425 / 429 / 5xx；其余 4xx 立即失败，不浪费时间等待
- 抖动用等量抖动（下界为标称值一半），避免 full jitter 退化成瞬间重试
- 配置项换成 `retry_max` / `retry_base` / `retry_cap` / `retry_budget`，移除 `connect_retries`
- 重试时在 CLI 打一行提示：`↻ HTTP 429，1.8s 后重试（1/3）`
- 新增 `tests/test_retry.py`：抖动边界、Retry-After 解析、429 后成功、401 不重试、重试耗尽
- 需求表同步：FR-05 转「已实现」，Q-01～Q-04 转「已定」，新增 FR-17 多模态与 P-05 内网同步
- 契约变更：无

## 2026-12-09 · 需求条目化

- 新增 `docs/requirements.csv`：35 条需求，含版本、实现位置、状态、优先级
- `REQUIREMENTS.md` 降级为背景与决策说明，条目以 CSV 为准
- 后续开发以该 CSV 为需求来源

## 2026-12-09 · 仓库基建

- 添加 MIT 许可证，源码文件补 SPDX 标识
- 统一换行符为 LF（`.gitattributes`）
- 本地仓库接入 SSH 部署密钥，推送改用 `git push`

## 2026-12-09 · M0 完成

- 初始化仓库与设计文档
- 实现 CLI 聊天客户端：流式输出、思考内容分离、JSONL 留痕
- 验证本机 llama-server（Qwen4-35B-A3B，8081）兼容 OpenAI 协议，思考内容经 `reasoning_content` 返回
- 新增文件：`omni/config.py` `omni/llm.py` `omni/render.py` `omni/trace.py` `omni/cli.py`
- 契约变更：无（M1 引入工具清单后才建立 `contract/`）
