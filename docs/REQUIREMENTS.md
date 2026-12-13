# omni-agent 需求

最后更新：2026-12-10 ｜ 共 40 条 ｜ 当前分布：已实现 23、计划 10、未开始 1、已定 4、部分 1、未验证 1。

本文是需求的唯一来源：开工前查这里，改需求改这里，改完在 [`DEVLOG.md`](DEVLOG.md) 记一条。

## 1. 定位

面向开发者本人的开发助手。先做 Windows CLI，再按同一套契约移植 Android；早期形态是“会调 API 的聊天助手”，工具能力随后长出来。

## 2. 边界

- 端上推理：不打包模型、不内置 embedding，推理一律走 OpenAI 兼容接口
- 多智能体编排：单人单机场景，不引入编排层
- 一套代码跑两端：协议层共享，实现层各写各的

## 3. 计算位置

开发期接本机 llama-server（`127.0.0.1:8081`），生产可切公网 HTTPS，切换只改配置。

## 4. 里程碑

| 编号 | 目标 | 完成判据 |
| --- | --- | --- |
| M0 | 聊天 CLI | 连续对话 20 轮不崩；流式输出；Ctrl+C 可中断；每次请求有 JSONL |
| M1 | 工具调用 | 三个只读工具可用；危险操作二次确认；工具调用可回放 |
| M2 | 持久化 | 会话可恢复；历史可检索 |
| M3 | 代码理解 | 能在仓库内检索并给出补丁 |
| M4 | Android | 黄金用例双端回放，工具序列一致 |
| M5 | 跨设备同步 | 会话与工作区可在局域网内同步 |

## 5. 需求条目

**状态**：已实现 / 部分（有已知缺口）/ 未开始（本版该做）/ 计划（后续版本）/ 已定（决策已拍板）。**优先级**：P0 阻塞主流程，P1 重要，P2 有用可延后，P3 有空再说。

### M0 · 聊天 CLI 基线

能跑、能聊、能中断，行为可观测。

| 编号 | 类型 | 需求 | 实现位置 | 状态 | 优先级 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| FR-01 | 功能 | 支持任意 OpenAI 兼容的 /v1/chat/completions | omni/llm.py · chat_stream() | 已实现 | P0 | — |
| FR-02 | 功能 | base_url 可配；http 与 https 均可；默认校验证书 | omni/config.py · api_root()；ssl 默认上下文 | 已实现 | P0 | insecure 仅配置文件可开 |
| FR-03 | 功能 | 流式输出；思考内容与正文分开渲染（兼容 reasoning_content 与 reasoning） | omni/llm.py · reasoning_text()；omni/render.py 分流 | 已实现 | P0 | 两种字段名都认，reasoning_content 优先（Q-02） |
| FR-04 | 安全 | 密钥不写入日志 | omni/config.py 读环境变量与 TOML；omni/trace.py 白名单字段 | 已实现 | P0 | 配置文件内为明文 |
| FR-05 | 功能 | 请求失败重试：错误分类（408/425/429/5xx 重试，4xx 不重试）+ 指数退避 + 尊重 Retry-After；已开始输出后不重试 | omni/llm.py · _open() / retry_delay() / parse_retry_after() | 已实现 | P1 | 等量抖动，下界为标称值一半；最多重试 3 次，总预算 30 秒 |
| FR-06 | 功能 | 超时可配置 | omni/config.py · timeout | 已实现 | P1 | — |
| FR-07 | 功能 | 子命令 chat / run / models / config | omni/cli.py · build_parser() | 已实现 | P0 | — |
| FR-08 | 功能 | 会话内命令 /reset /system /model /reasoning | omni/cli.py · handle_command() | 已实现 | P1 | — |
| FR-09 | 功能 | Ctrl+C 中断生成但不退出会话 | omni/cli.py · cmd_chat() | 已实现 | P1 | 中断时本轮用户消息会出栈 |
| FR-10 | 功能 | 中文输入输出不乱码 | omni/cli.py 重设编码；omni/render.py | 已实现 | P0 | 实测通过 |
| FR-15 | 记录 | 每次请求写一行 JSONL（模型、耗时、用量） | omni/trace.py | 部分 | P1 | 未记录完整 messages |
| FR-16 | 记录 | 会话可回放 | — | 未开始 | P2 | 归入 M2 |
| NFR-01 | 非功能 | Python 3.11+；内核零第三方依赖（TUI 层除外） | pyproject.toml · optional-dependencies | 已实现 | P0 | TUI 用 textual，不带它也能跑 CLI |
| NFR-02 | 非功能 | 单模块不超过 400 行 | — | 部分 | P2 | `tui/app.py` 539 行超限，待按「补全/渲染/确认」拆分；其余最大 cli.py 353 行 |
| NFR-03 | 非功能 | 内核不 import 平台专有库 | omni/* | 已实现 | P1 | — |
| M0-ACE | 验收 | 连续对话 20 轮不崩 | — | 未验证 | P1 | 目前只跑过单轮与两轮 |
| EXT-01 | 功能 | 模型自动探测（读取 /v1/models） | omni/llm.py · model 属性 | 已实现 | P2 | 原需求之外 |

### M1 · 工具循环与权限

从聊天助手变成开发助手的关键一步。

| 编号 | 类型 | 需求 | 实现位置 | 状态 | 优先级 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| FR-17 | 功能 | 多模态输入：图片以 URL 或 base64 传入，按模型能力自动启用 | omni/llm.py · content 组装；omni/config.py · multimodal | 计划 | P2 | 默认开，可配置关闭；模型不支持时降级为纯文本 |
| FR-18 | 功能 | 全屏 TUI：转录区、输入历史、状态栏、确认弹窗、Ctrl+C 中断、`/` 命令补全（↑↓ 选择 / Tab 遍历 / Esc 收起） | omni/tui/（可选依赖 textual） | 已实现 | P1 | 与 CLI 共用同一内核；无 textual 时提示安装 |
| T-01 | 功能 | 工具调用循环：多步、最大步数、错误回喂 | omni/loop.py | 已实现 | P0 | 最多 8 步，可用 --max-steps 调；每步写 trace |
| T-02 | 功能 | 工具注册表与 JSON Schema 生成 | omni/registry.py | 已实现 | P0 | 装饰器注册，加工具不改内核 |
| T-03 | 功能 | read_file / list_dir / run_command / search_cases 四个工具 | omni/tools/ | 已实现 | P0 | 只读优先；写与执行走权限层；search_cases 用 BM25，`rank()` 是换向量召回的唯一切换点 |
| T-04 | 安全 | 工作区锁定：路径解析后必须落在 workspace 内 | omni/platform.py · Workspace.resolve() | 已实现 | P0 | 只覆盖路径型工具（read_file / list_dir）；越界作为工具错误回喂；shell 见 T-08 |
| T-05 | 安全 | 权限等级 + 策略文件 + 二次确认 | omni/executor.py；omni/config.py · [policy] | 已实现 | P0 | read 放行；write/exec 逐次确认；network 默认 deny |
| T-06 | 记录 | 工具调用写入 trace | omni/executor.py · _log() | 已实现 | P1 | 记录 action、参数与结果摘要 |
| T-07 | 契约 | 工具契约文件 | contract/tool.schema.json | 已实现 | P1 | 由 python -m omni tools --json 生成 |
| T-08 | 安全 | shell 不是沙箱：run_command 以工作目录为 cwd，但继承用户全部权限，可访问工作区之外 | omni/platform.py · Workspace.run()；omni/tools/shell.py | 已实现 | P0 | 已知边界而非缺陷；exec 确认是唯一闸门，真隔离留到 M4（A-02）再定 |

### M2 · 持久化与回放

会话不再是内存里的一次性对象。

| 编号 | 类型 | 需求 | 实现位置 | 状态 | 优先级 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| P-01 | 功能 | 会话持久化（SQLite） | — | 计划 | P1 | 断点续聊、历史检索 |
| P-02 | 功能 | replay 子命令：逐步回放某次会话 | — | 计划 | P1 | — |
| P-03 | 功能 | 上下文截断：按 token 预算裁剪 | — | 计划 | P1 | 溢出后再上摘要 |
| P-04 | 记录 | 完整请求日志，支持离线重建 | — | 计划 | P1 | — |

### M3 · 代码理解

能在仓库里找东西、改东西。

| 编号 | 类型 | 需求 | 实现位置 | 状态 | 优先级 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| C-01 | 功能 | search_text / apply_patch | — | 计划 | P2 | 代码库理解的基础 |
| C-02 | 功能 | 代码库索引与定位 | — | 计划 | P3 | — |

### M4 · Android 迁移

同一份契约的第二个实现。

| 编号 | 类型 | 需求 | 实现位置 | 状态 | 优先级 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| A-01 | 功能 | Android 端按契约迁移 | — | 计划 | P3 | 黄金用例双端回放一致 |
| A-02 | 安全 | shell 真隔离（Windows Job Object / 低权限账户；Android 限制在 app 私有目录） | — | 计划 | P2 | 用户 2026-12-10 决定暂搁置，M4 时再定；当前只有 exec 确认（见 T-08） |

### M5 · 跨设备同步

工作区与会话跟着人走，但只在局域网。

| 编号 | 类型 | 需求 | 实现位置 | 状态 | 优先级 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| P-05 | 功能 | 工作区文件内网同步（局域网直连，不经公网） | — | 计划 | P3 | 配合会话跨设备同步使用 |

### 全局 · 决策记录

跨版本的取舍，已定的留结论，未定的留问题。

| 编号 | 类型 | 需求 | 实现位置 | 状态 | 优先级 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| Q-01 | 决策 | FR-05 退避策略选型与抖动方式 | — | 已定 | P1 | 选 B+C：指数退避 + 等量抖动，尊重 Retry-After；不做熔断 |
| Q-02 | 决策 | 是否兼容 reasoning 字段名（OpenRouter 系） | — | 已定 | P1 | 是：同时识别 reasoning_content 与 reasoning |
| Q-03 | 决策 | 会话是否跨设备同步 | — | 已定 | P3 | 放到 M5 之后；同时新增内网同步工作区文件（P-05） |
| Q-04 | 决策 | 是否启用当前模型的多模态能力 | — | 已定 | P2 | 依 API 而定：尽最大可能启用并给开关（FR-17） |

## 6. 约定

- 编号一经分配不复用；删除只影响本表，不影响 git 历史。
- 实现位置写「文件 · 函数」；未动工写 `—`。
- 验收类条目的状态只有「未验证 / 通过」，不写「已实现」。
- 双端迁移以本表的契约为准，Android 侧不另建需求表。
