# Codex Proxy — OpenAI Responses API → Chat Completions streaming proxy

[English](#english) | [中文](#chinese)

---

## English

A WebSocket streaming proxy that lets [Codex CLI](https://github.com/openai/codex) (v0.142.2+) talk to any OpenAI-compatible Chat Completions endpoint with true per-token streaming.

### Problem

Codex CLI v0.142.2+ requires the OpenAI Responses API (`/v1/responses`) with WebSocket streaming (`wss://`). Most custom API providers (new-api, one-api, vLLM, OpenRouter, DeepSeek, etc.) only expose `/v1/chat/completions`. Codex attempts WSS → fails → retries 5× → HTTP fallback → each session wastes 5-10 seconds on failed handshakes.

### Solution

A local proxy written in pure Python (`aiohttp` + `websockets`) that:

1. Accepts Codex's WebSocket connection on `ws://127.0.0.1:8877/v1/responses`
2. Translates Responses API requests to streaming Chat Completions SSE
3. Emits proper Responses API WebSocket events back to Codex in real time

### Quick Start

```bash
# Install dependencies
pip install aiohttp websockets

# Store your API key
echo "sk-your-key" > ~/.codex/proxy-key

# Start proxy
python3 proxy.py

# Configure Codex (~/.codex/config.toml)
# model = "gpt-5.5"
# openai_base_url = "http://127.0.0.1:8877/v1"

# Use Codex normally
codex exec "fix the bug"
```

### Environment Variables

| Variable | Default | Description |
|---|---|---|
| `PROXY_UPSTREAM` | `https://qingzhouai.xyz/v1` | Upstream API base URL |
| `PROXY_KEY_FILE` | `~/.codex/proxy-key` | File containing API key |
| `OPENAI_API_KEY` | (fallback) | API key if file not found |

### Architecture

```
Codex CLI
  │
  ▼  WebSocket (ws://127.0.0.1:8877/v1/responses)
proxy.py
  │  aiohttp streaming SSE
  ▼  POST /v1/chat/completions
Upstream API (qingzhouai / DX001 / vLLM / ...)
```

### Protocol Events

The proxy follows the full OpenAI Responses API streaming protocol:

```
response.created → output_item.added → content_part.added
→ output_text.delta (×N) → content_part.done → output_item.done
→ response.completed
```

### Requirements

- Python 3.11+
- `aiohttp >= 3.8`
- `websockets >= 12.0`

---

## 中文

一个 WebSocket 流式代理，让 [Codex CLI](https://github.com/openai/codex) (v0.142.2+) 能对接任何 OpenAI 兼容的 Chat Completions 端点，实现逐 token 真流式传输。

### 问题

Codex CLI v0.142.2+ 强制要求 OpenAI Responses API (`/v1/responses`) + WebSocket 流式 (`wss://`)。但绝大多数自定义 API 提供商（new-api、one-api、vLLM、OpenRouter、DeepSeek 等）只提供 `/v1/chat/completions`。Codex 每次启动都会先尝试 WSS → 失败 → 重试 5 次 → HTTP fallback → 浪费 5-10 秒。

### 解决方案

用纯 Python（`aiohttp` + `websockets`）写的本地代理，实现：

1. 在 `ws://127.0.0.1:8877/v1/responses` 接收 Codex 的 WebSocket 连接
2. 将 Responses API 请求转为流式 Chat Completions SSE 请求
3. 逐 chunk 向 Codex 发送符合规范的 Responses API WebSocket 事件

### 快速开始

```bash
# 安装依赖
pip install aiohttp websockets

# 保存 API key
echo "sk-your-key" > ~/.codex/proxy-key

# 启动代理
python3 proxy.py

# 配置 Codex (~/.codex/config.toml)
# model = "gpt-5.5"
# openai_base_url = "http://127.0.0.1:8877/v1"

# 正常使用 Codex
codex exec "修一下那个 bug"
```

### 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PROXY_UPSTREAM` | `https://qingzhouai.xyz/v1` | 上游 API 地址 |
| `PROXY_KEY_FILE` | `~/.codex/proxy-key` | API key 文件路径 |
| `OPENAI_API_KEY` | (备用) | 当文件不存在时的备选 key |

### 架构

```
Codex CLI
  │
  ▼  WebSocket (ws://127.0.0.1:8877/v1/responses)
proxy.py
  │  aiohttp 流式 SSE
  ▼  POST /v1/chat/completions
上游 API (qingzhouai / DX001 / vLLM / ...)
```

### 协议事件序列

代理严格遵循 OpenAI Responses API 流式协议：

```
response.created → output_item.added → content_part.added
→ output_text.delta (×N) → content_part.done → output_item.done
→ response.completed
```

### 依赖

- Python 3.11+
- `aiohttp >= 3.8`
- `websockets >= 12.0`

### License

MIT
