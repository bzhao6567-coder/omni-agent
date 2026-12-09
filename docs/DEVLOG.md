# 开发日志

按时间倒序。每条只记：做了什么、动了哪些文件、契约是否变更。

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
