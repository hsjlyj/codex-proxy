#!/usr/bin/env python3
"""Codex Responses API -> Chat Completions streaming proxy (aiohttp + websockets).

Problem: Codex CLI v0.142.2+ requires OpenAI Responses API with WebSocket streaming.
Most custom API endpoints (new-api, one-api, vLLM, etc.) only provide /chat/completions.

Solution: This proxy accepts Codex's WebSocket connection, translates to streaming
Chat Completions upstream, and emits Responses API events back with true token streaming.
"""

import asyncio, json, os, sys, aiohttp
from uuid import uuid4
import websockets

UPSTREAM = os.environ.get("PROXY_UPSTREAM", "https://qingzhouai.xyz/v1")
API_KEY_FILE = os.path.expanduser(os.environ.get("PROXY_KEY_FILE", "~/.codex/proxy-key"))

def _load_key():
    if os.path.exists(API_KEY_FILE):
        return open(API_KEY_FILE).read().strip()
    return os.environ.get("OPENAI_API_KEY", "")

AK = _load_key()
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"

def responses_to_chat(body):
    ms = []
    ins = body.get("instructions", "")
    inp = body.get("input", "")
    if isinstance(inp, str):
        ms = [{"role": "user", "content": inp}]
    elif isinstance(inp, list):
        for it in inp:
            if not isinstance(it, dict):
                continue
            t = it.get("type", "")
            if t == "message":
                r = it.get("role", "user")
                c = it.get("content", [])
                if isinstance(c, str):
                    ms.append({"role": r, "content": c})
                elif isinstance(c, list):
                    txt = "".join(
                        p.get("text", "") for p in c
                        if isinstance(p, dict) and p.get("type") in ("output_text", "input_text")
                    )
                    ms.append({"role": r, "content": txt})
            elif t == "function_call_output":
                ms.append({"role": "tool", "tool_call_id": it.get("call_id", ""), "content": it.get("output", "")})
            elif t == "function_call":
                ms.append({"role": "assistant", "content": None, "tool_calls": [{
                    "id": it.get("call_id", ""), "type": "function",
                    "function": {"name": it.get("name", ""), "arguments": it.get("arguments", "")},
                }]})
    if ins:
        ms.insert(0, {"role": "system", "content": ins})
    chat = {"model": body.get("model", "gpt-5.5"), "messages": ms}
    for s, d in (("max_output_tokens", "max_tokens"), ("temperature", "temperature"), ("top_p", "top_p")):
        if s in body:
            chat[d] = body[s]
    for k in ("tools", "tool_choice"):
        if k in body:
            chat[k] = body[k]
    return chat

async def handle(ws):
    rid = "resp_" + uuid4().hex[:12]
    try:
        raw = await asyncio.wait_for(ws.recv(), timeout=60)
        req = json.loads(raw)
    except:
        await ws.close(1011, "bad request")
        return

    model = req.get("model", "gpt-5.5")
    chat = responses_to_chat(req)
    chat["stream"] = True

    await ws.send(json.dumps({
        "type": "response.created",
        "response": {"id": rid, "object": "response", "model": model, "status": "in_progress", "output": []},
    }, ensure_ascii=False))

    headers = {
        "Authorization": "Bearer " + AK,
        "Content-Type": "application/json",
        "User-Agent": UA,
    }

    async with aiohttp.ClientSession(headers=headers) as sess:
        try:
            async with sess.post(UPSTREAM + "/chat/completions", json=chat, timeout=aiohttp.ClientTimeout(total=300)) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    await ws.send(json.dumps({"type": "error", "message": body}, ensure_ascii=False))
                else:
                    item_id = "item_" + uuid4().hex[:8]
                    part_sent = False
                    full_text = ""

                    await ws.send(json.dumps({
                        "type": "response.output_item.added",
                        "output_index": 0,
                        "item": {"id": item_id, "type": "message", "role": "assistant", "content": [], "status": "in_progress"},
                    }, ensure_ascii=False))

                    async for line in resp.content:
                        line = line.decode("utf-8", errors="replace").strip()
                        if not line or line.startswith(":"):
                            continue
                        if not line.startswith("data: "):
                            continue
                        pld = line[6:]
                        if pld == "[DONE]":
                            break
                        try:
                            cd = json.loads(pld)
                            for ch in cd.get("choices") or []:
                                delta = ch.get("delta") or {}
                                txt = delta.get("content", "")
                                if txt:
                                    if not part_sent:
                                        await ws.send(json.dumps({
                                            "type": "response.content_part.added",
                                            "item_id": item_id, "output_index": 0, "content_index": 0,
                                            "part": {"type": "output_text", "text": "", "annotations": []},
                                        }, ensure_ascii=False))
                                        part_sent = True
                                    full_text += txt
                                    await ws.send(json.dumps({
                                        "type": "response.output_text.delta",
                                        "delta": txt, "item_id": item_id, "output_index": 0, "content_index": 0,
                                    }, ensure_ascii=False))
                        except:
                            pass

                    if part_sent:
                        await ws.send(json.dumps({
                            "type": "response.content_part.done",
                            "item_id": item_id, "output_index": 0, "content_index": 0,
                            "part": {"type": "output_text", "text": full_text, "annotations": []},
                        }, ensure_ascii=False))

                    await ws.send(json.dumps({
                        "type": "response.output_item.done",
                        "output_index": 0,
                        "item": {"id": item_id, "type": "message", "role": "assistant",
                                 "content": [{"type": "output_text", "text": full_text, "annotations": []}],
                                 "status": "completed"},
                    }, ensure_ascii=False))
        except Exception as e:
            await ws.send(json.dumps({"type": "error", "message": str(e)}, ensure_ascii=False))

    await ws.send(json.dumps({
        "type": "response.completed",
        "response": {"id": rid, "object": "response", "model": model, "status": "completed"},
    }, ensure_ascii=False))

    try:
        await ws.close()
    except:
        pass

async def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8877
    async with websockets.serve(handle, "127.0.0.1", port, ping_interval=None):
        print("[proxy] ws://127.0.0.1:" + str(port) + " -> " + UPSTREAM, flush=True)
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())
