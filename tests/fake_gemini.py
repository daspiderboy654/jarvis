"""A stand-in for the Gemini API on localhost, so the whole loop can be tested without a key."""
import json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

requests = []       # every interaction body received

def last_text(body): return body["contents"][-1]["parts"][0].get("text", "")

def reply_for(body):
    """Returns (text, function call or None)."""
    last = body["contents"][-1]["parts"][0]
    if "functionResponse" in last:
        return ("I couldn't find that one, sir." if "FAILED" in json.dumps(last) else "Your timer is running, sir."), None
    text = last["text"].split("</context>")[-1].lower()
    if "timer" in text:
        return "", {"name": "set_timer", "args": {"seconds": 3, "label": "tea timer"}}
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
    def do_GET(self): self.send_json(200, {"name": "models/gemini", "displayName": "x"})
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        body["model"] = self.path.split("/models/")[1].split(":")[0]
        requests.append(body)
        main, asked = body["model"] == "gemini-3.1-flash-lite", last_text(body)
        if "busy" in asked and main:
            return self.send_json(429, {"error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}})
        if "sluggish" in asked and main:
            time.sleep(8)
        if "stuck" in asked:
            time.sleep(30)
        text, call = reply_for(body)
        self.send_response(200); self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close"); self.end_headers(); self.close_connection = True
        def send(part, **more):
            data = {"candidates": [{"index": 0, "content": {"role": "model", "parts": [part]}, **more}]}
            self.wfile.write(f"data: {json.dumps(data)}\r\n\r\n".encode()); self.wfile.flush()
        try:
            time.sleep(0.4)     # stands in for the real model's time to first word
            for w in text.split(" ") if text else []:
                send({"text": w + " "}); time.sleep(0.01)
            if call:
                send({"functionCall": call, "thoughtSignature": "YWJjZA=="})
            send({"text": ""}, finishReason="STOP")
        except OSError: pass

def start():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler); server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"
