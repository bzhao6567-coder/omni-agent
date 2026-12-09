# OmniAgent

接入任意 **OpenAI 兼容接口** 的本地 Agent 运行时。同一套能力契约，覆盖 **Windows x64** 与 **Android arm64**。

> 它不是聊天客户端。模型只负责决策，真正干活的是被它调用的工具。

**当前进度：M0 已完成** —— 可以对话的命令行客户端，流式输出、思考过程分离、调用留痕。工具调用从 M1 开始。

## 快速开始

零第三方依赖，Python 3.11+ 直接跑：

```bash
python -m omni                          # 进入交互会话
python -m omni run "解释这段报错"         # 单次执行
python -m omni models                   # 列出服务端模型
python -m omni config                   # 打印生效配置
```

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
show_reasoning = false
```

## 设计原则

1. **只接 API，端上不推理** —— 两端都不承担推理，因此不需要 tokenizer、embedding 或推理运行时。
2. **协议优先，双端原生** —— 共享消息模型、工具清单、存储 schema 与黄金用例，不共享 UI。
3. **单端先行，迁移留痕** —— 先在 Windows 写完整，模块按 `pure / thin / native` 标注耦合度。
4. **零依赖起步** —— M0 只用标准库，避免多 Python 环境下的安装摩擦。

## 目录

```
omni/            内核：配置、协议客户端、渲染、日志、入口
docs/            需求、模块台账、开发日志、双端对齐表
```

## 路线图

- [x] M0 聊天 CLI：流式、思考分离、JSONL 留痕
- [ ] M1 工具调用：读文件、列目录、执行命令，权限分级
- [ ] M2 会话持久化与回放
- [ ] M3 代码库理解：检索、补丁
- [ ] M4 Android 端迁移

详细需求见 [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md)。

## 关于

个人项目，用于验证一个工程问题：**同一套 Agent 内核，能否在桌面与移动端保持可验证的一致行为？**

## 许可证

[MIT](LICENSE) © 2026 Vkbn (bzhao6567-coder)
