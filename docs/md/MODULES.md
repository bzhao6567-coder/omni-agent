# 模块台账

记录每个模块的**平台耦合等级**，迁移时按等级决定动作。新增模块必须在此登记。

| 等级 | 含义 | 迁移动作 |
| --- | --- | --- |
| `pure` | 纯逻辑，不碰平台 API | 直接复制或跨语言照抄 |
| `thin` | 依赖注入的薄封装 | 替换实现，接口不变 |
| `native` | 依赖平台专有能力 | 必须重写 |

## 当前模块

| 模块 | 路径 | 等级 | Android 迁移动作 | 备注 |
| --- | --- | --- | --- | --- |
| 配置 | `omni/config.py` | thin | TOML 解析换 `kotlinx.serialization`，字段不变 | 环境变量在移动端改为应用设置 |
| 协议客户端 | `omni/llm.py` | pure | urllib 换 OkHttp，SSE 逻辑照搬 | 无平台 API |
| 平台边界 | `omni/platform.py` | native | 重写为 SAF + ProcessBuilder 等价物 | 工作目录锁定、编码兜底、命令执行 |
| 工具注册表 | `omni/registry.py` | pure | 直接照抄 | 只依赖 dataclass |
| 内置工具 | `omni/tools/` | thin | 文件工具走 SAF，命令工具换 `Runtime.exec` 或去掉 | 每个工具单独判断能否落地 |
| 执行闸门 | `omni/executor.py` | pure | 直接照抄，确认交互换成系统弹窗 | 权限策略与 trace 都在这里 |
| 循环 | `omni/loop.py` | pure | 直接照抄 | 工具调用增量合并、步数上限 |
| 渲染 | `omni/render.py` | thin | 整体替换为 Compose 渲染 | 只处理 ANSI |
| 入口 | `omni/cli.py` | thin | 替换为 Compose 导航 | 命令语义保留 |
| 全屏界面 | `omni/tui/` | native | 必须重写为 Compose | 可选依赖 textual，内核不感知 |
| 调用日志 | `omni/trace.py` | pure | 直接复用 | 路径改应用私有目录 |

## 变更规则

- 新增模块必须登记等级
- 等级从 `pure` 升到 `native` 需要在 DEVLOG 说明原因
