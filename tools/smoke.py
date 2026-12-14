"""Run a trusted, unpacked build against a local test endpoint through Dify's SDK."""

import argparse
import json
import os
import socket
import subprocess
import sys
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
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        assert b"_price_per_" not in body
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
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg" if isinstance(result, bytes) else "application/json")
        self.end_headers()
        self.wfile.write(result if isinstance(result, bytes) else json.dumps(result).encode())


def exercise(url, endpoint):
    def invoke(kind, action, **payload):
        data = dict(type="model", model_type=kind, model="sample", provider="openai_compatible_pricing",
                    credentials={"endpoint_url": endpoint, **RATES[kind]}, action=action, user_id="test", **payload)
        req = dict(event="request", session_id=str(uuid.uuid4()), data=data)
        response = requests.post(url + "/invoke", json=req, timeout=15)
        response.raise_for_status()
        events = [json.loads(line)["data"] for line in response.text.splitlines() if line.strip()]
        assert events and events[-1]["type"] == "end", events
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


def run(directory: Path):
    os.environ["NO_PROXY"] = HOST
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    url = f"http://{HOST}:{port}"
    with ThreadingHTTPServer((HOST, 0), Fixture) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        env = dict(os.environ, INSTALL_METHOD="serverless", SERVERLESS_HOST=HOST, SERVERLESS_PORT=str(port))
        proc = subprocess.Popen([sys.executable, "-B", "-u", "-m", "main"], cwd=directory, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
        try:
            for _ in range(200):
                if proc.poll() is not None:
                    raise RuntimeError(proc.stdout.read())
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
            output, _ = proc.communicate(timeout=10)
            server.shutdown()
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
