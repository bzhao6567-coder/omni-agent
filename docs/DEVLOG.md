# 开发日志

按时间倒序。每条只记：做了什么、动了哪些文件、契约是否变更。

## 2026-12-09 · M0 完成

- 初始化仓库与设计文档
- 实现 CLI 聊天客户端：流式输出、思考内容分离、JSONL 留痕
- 验证本机 llama-server（Qwen4-35B-A3B，8081）兼容 OpenAI 协议，思考内容经 `reasoning_content` 返回
- 新增文件：`omni/config.py` `omni/llm.py` `omni/render.py` `omni/trace.py` `omni/cli.py`
- 契约变更：无（M1 引入工具清单后才建立 `contract/`）
