"""A stand-in for the Gemini API on localhost, so the whole loop can be tested without a key."""
import json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

requests = []       # every interaction body received

def reply_for(body):
    """Returns (text, function call or None)."""
    given = body["input"]
    if isinstance(given, list):
        failed = "FAILED" in json.dumps(given)
        return ("I couldn't find that one, sir." if failed else "Your timer is running, sir."), None
    text = given.split("</context>")[-1].lower()
    if "timer" in text:
        return "", {"name": "set_timer", "arguments": {"seconds": 3, "label": "tea timer"}}
    if "story" in text:
        return "Once upon a time there was a very patient butler. " * 12, None
    if "sluggish" in text:
        return "Quick as ever, sir.", None
    if "busy" in text:
        return "Your backup is speaking, sir.", None
    return "The capital of Australia is Canberra, sir. Would you like to know more?", None

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def send_json(self, code, data):
        data = json.dumps(data).encode()
        self.send_response(code); self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self): self.send_json(200, {"name": "models/gemini-helium", "displayName": "x"})
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        requests.append(body)
        if "busy" in str(body["input"]) and body["model"] == "gemini-3.5-flash-lite":
            return self.send_json(429, {"error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}})
        if "sluggish" in str(body["input"]) and body["model"] == "gemini-3.5-flash-lite":
            time.sleep(8)
        if "stuck" in str(body["input"]):
            time.sleep(30)
        text, call = reply_for(body)
        self.send_response(200); self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close"); self.end_headers(); self.close_connection = True
        def ev(kind, **d):
            self.wfile.write(f"event: {kind}\ndata: {json.dumps({**d, 'event_type': kind})}\n\n".encode()); self.wfile.flush()
        me = {"id": f"v1_{len(requests)}", "object": "interaction", "model": body["model"]}
        try:
            time.sleep(0.4)     # stands in for the real model's time to first word
            ev("interaction.created", interaction={**me, "status": "in_progress"})
            ev("step.start", index=0, step={"type": "thought"})
            ev("step.delta", index=0, delta={"type": "thought_signature", "signature": "abcd"}); ev("step.stop", index=0)
            if text:
                ev("step.start", index=1, step={"type": "model_output"})
                for w in text.split(" "):
                    ev("step.delta", index=1, delta={"type": "text", "text": w + " "}); time.sleep(0.01)
                ev("step.stop", index=1)
            if call:
                ev("step.start", index=2, step={"type": "function_call", "id": "call_1", "name": call["name"], "arguments": {}})
                ev("step.delta", index=2, delta={"type": "arguments_delta", "arguments": json.dumps(call["arguments"])})
                ev("step.stop", index=2)
            ev("interaction.completed", interaction={**me, "status": "requires_action" if call else "completed"})
            self.wfile.write(b"event: done\ndata: [DONE]\n\n")
        except OSError: pass

def start():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler); server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"
