"""Run a trusted, unpacked build against a local test endpoint through Dify's SDK."""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

HOST = "127.0.0.1"
RATES = {
    "llm": {"input_price_per_1m": "2.5", "output_price_per_1m": "10", "mode": "chat"},
    "text-embedding": {"embedding_price_per_1m": "1.5"},
    "rerank": {"rerank_price_per_1m": "1.2"},
    "speech2text": {"speech_price_per_minute": "0.06"},
    "tts": {"tts_price_per_1m_chars": "100"},
}


class Fixture(BaseHTTPRequestHandler):
    def send_body(self, content_type, body):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def respond(self, request):
        status = request["model"]
        result = {
            "id": "resp_test", "object": "response", "model": status, "status": status,
            "created_at": 1, "output": [{"type": "message", "role": "assistant", "id": "msg_test",
                "content": [{"type": "output_text", "text": "OK", "annotations": []}]}],
            "usage": {"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100},
        }
        if status == "failed":
            result.update(usage=None, error={"code": "server_error", "message": "synthetic failure"})
        if status == "incomplete":
            result["incomplete_details"] = {"reason": "max_output_tokens"}
        if not request.get("stream"):
            return self.send_body("application/json", json.dumps(result).encode())
        events = [
            {"type": "response.output_text.delta", "sequence_number": 1, "delta": "OK",
             "item_id": "msg_test", "output_index": 0, "content_index": 0, "logprobs": []},
            {"type": "response.output_item.done", "sequence_number": 2, "output_index": 1,
             "item": {"type": "function_call", "name": "sample", "call_id": "call_test", "arguments": "{}"}},
        ]
        if status != "absent":
            events.append({"type": f"response.{status}", "sequence_number": 3, "response": result})
        data = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        self.send_body("text/event-stream", data.encode())

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        assert b"_price_per_" not in body
        if self.path == "/v1/responses":
            return self.respond(json.loads(body))
        if self.path == "/v1/chat/completions" and json.loads(body).get("stream"):
            events = [
                {"choices": [{"delta": {"content": "42"}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                {"choices": [], "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100}},
            ]
            data = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
            return self.send_body("text/event-stream", data.encode())
        result = {
            "/v1/chat/completions": {
                "model": "sample",
                "choices": [{"message": {"role": "assistant", "content": "OK"}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100},
            },
            "/v1/embeddings": {"data": [{"embedding": [1.0]}], "usage": {"total_tokens": 400}},
            "/v1/rerank": {"results": [{"index": 0, "relevance_score": 0.9}], "usage": {"total_tokens": 2000}},
            "/v1/audio/transcriptions": {"text": "sample", "usage": {"type": "duration", "seconds": 30}},
            "/v1/audio/speech": b"sample audio",
        }[self.path]
        if isinstance(result, bytes):
            self.send_body("audio/mpeg", result)
        else:
            self.send_body("application/json", json.dumps(result).encode())


def exercise(url, endpoint):
    def invoke(kind, action, *, model="sample", options=None, expect_error=False, **payload):
        data = dict(type="model", model_type=kind, model=model, provider="openai_compatible_pricing",
                    credentials={"endpoint_url": endpoint, **RATES[kind], **(options or {})},
                    action=action, user_id="test", **payload)
        req = dict(event="request", session_id=str(uuid.uuid4()), data=data)
        response = requests.post(url + "/invoke", json=req, timeout=15)
        response.raise_for_status()
        events = [json.loads(line)["data"] for line in response.text.splitlines() if line.strip()]
        assert events and events[-1]["type"] == "end", events
        if expect_error:
            error = events.pop(-2)
            assert error["type"] == "error" and error["data"]["error_type"] == "InvokeError", error
            assert "Responses API" in error["data"]["message"], error
        assert all(e["type"] == "stream" for e in events[:-1]), events
        return [e["data"] for e in events[:-1]]

    for kind in RATES:
        schema = invoke(kind, "get_ai_model_schemas")[0]["model_schema"]
        assert schema["pricing"]["currency"] == "RMB"
        print(kind, schema["pricing"])
    chunks = invoke("llm", "invoke_llm", prompt_messages=[{"role": "user", "content": "Hi"}],
                    model_parameters={}, stream=False, tools=None, stop=None)
    bills = [c["delta"]["usage"] for c in chunks if c["delta"].get("usage")]
    assert len(bills) == 1 and Decimal(bills[0]["total_price"]) == Decimal("0.0035")
    embedding = invoke("text-embedding", "invoke_text_embedding", texts=["A", "B"], input_type="document")[0]
    assert Decimal(embedding["usage"]["total_price"]) == Decimal("0.0012")
    rerank = invoke("rerank", "invoke_rerank", query="A", docs=["A", "B"], top_n=1, score_threshold=None)[0]
    assert rerank["docs"][0]["index"] == 0
    assert invoke("speech2text", "invoke_speech2text", file=b"test".hex()) == [{"result": "sample"}]
    tts = invoke("tts", "invoke_tts", tenant_id="test", content_text="Test", voice="alloy")
    assert b"".join(bytes.fromhex(c["result"]) for c in tts) == b"sample audio"
    print("LLM 0.0035, two embedding batches 0.0012, rerank and speech payloads preserved.")

    common = dict(prompt_messages=[{"role": "user", "content": "Hi"}], tools=None, stop=None)
    chat = invoke("llm", "invoke_llm", options={"agent_thought_support": "supported"},
                  model_parameters={"enable_thinking": True}, stream=True, **common)
    assert "".join(c["delta"]["message"]["content"] or "" for c in chat) == "42"
    assert [Decimal(c["delta"]["usage"]["total_price"]) for c in chat if c["delta"].get("usage")] == [Decimal("0.0035")]
    for stream in (True, False):
        for status in ("completed", "incomplete", "failed", "absent"):
            if status == "absent" and not stream:
                continue
            completed = status == "completed"
            reply = invoke("llm", "invoke_llm", model=status, options={"api_type": "responses"},
                           expect_error=not completed, model_parameters={}, stream=stream, **common)
            deltas = [c["delta"] for c in reply]
            calls = [t["id"] for d in deltas for t in (d["message"].get("tool_calls") or [])]
            assert calls == (["call_test"] if completed and stream else [])
            costs = [Decimal(d["usage"]["total_price"]) for d in deltas if d.get("usage")]
            assert costs == ([Decimal("0.0035")] if completed else [])
            if not completed:
                assert not any(d.get("finish_reason") for d in deltas)
    print("Plain thinking-enabled chat and seven Responses completion/error cases passed.")


def run(directory: Path):
    os.environ["NO_PROXY"] = HOST
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    url = f"http://{HOST}:{port}"
    with ThreadingHTTPServer((HOST, 0), Fixture) as server, tempfile.TemporaryFile() as log:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        env = dict(os.environ, INSTALL_METHOD="serverless", SERVERLESS_HOST=HOST, SERVERLESS_PORT=str(port))
        proc = subprocess.Popen([sys.executable, "-B", "-u", "-m", "main"], cwd=directory, env=env,
                                stdout=log, stderr=subprocess.STDOUT,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            for _ in range(200):
                if proc.poll() is not None:
                    log.seek(0)
                    raise RuntimeError(log.read().decode(errors="replace"))
                try:
                    if requests.get(url + "/health", timeout=1).ok:
                        break
                except requests.ConnectionError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("SDK did not become ready")
            exercise(url, f"http://{HOST}:{server.server_port}/v1")
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            server.shutdown()
        log.seek(0)
        output = log.read().decode(errors="replace")
    costs = []
    for line in output.splitlines():
        if line.startswith("{") and "pricing " in line:
            message = json.loads(line)["data"]["message"]
            if message.startswith("pricing "):
                event = json.loads(message.removeprefix("pricing "))
                costs.append((event["model_type"], event["total_price"]))
    print("Plugin cost records", costs)
    assert costs == [("rerank", "0.0024000"), ("speech2text", "0.0300000"), ("tts", "0.0004000")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    run(parser.parse_args().directory)
