"""The AI services Jarvis can think with. Gemini has its own library; the others share the OpenAI chat format,
so another service can be added with one more line in PROVIDERS."""
import base64
import http.client
import json
import queue
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import keyring
from google import genai
from google.genai import types

from . import config, startup

GEMINI = "Google Gemini"
# address, where to get a key ("" = runs on this PC and needs none), and a few words for the window
PROVIDERS = {
    GEMINI: ("", "https://aistudio.google.com/apikey", "Free tier. The recommended choice."),
    "Groq": ("https://api.groq.com/openai/v1", "https://console.groq.com/keys", "Very fast, with a free tier. Its free limits can be too small for Jarvis's long instructions."),
    "OpenRouter": ("https://openrouter.ai/api/v1", "https://openrouter.ai/settings/keys", "One key for hundreds of models, including Claude, GPT and Llama. Most cost money."),
    "OpenAI": ("https://api.openai.com/v1", "https://platform.openai.com/api-keys", "GPT models. Costs money."),
    "Ollama": ("http://localhost:11434/v1", "", "Free and private: runs on this PC. Install Ollama and download a model that supports tools first."),
    "LM Studio": ("http://localhost:1234/v1", "", "Free and private: runs on this PC. Load a model and start its local server first."),
}
SEARCH_SYSTEM = """Today is {0:%A} {0.day} {0:%B %Y}. You are the web search of a voice assistant. Always search Google before you \
answer; never rely on what you already know. Answer in under 70 words of plain speech from the results, with exact names, \
dates and numbers, and no markdown. Say so if the results don't settle it."""
AUTOMATIC = "Automatic (fastest)"       # Gemini only: the list in config.py
NOT_CHAT = re.compile(r"embed|whisper|tts|image|audio|realtime|moderation|transcri|sora|dall-e|live|robotics|guard|veo|imagen|omni|"
                      r"computer-use|banana|deep-research|instruct$|davinci|babbage", re.I)


class ProviderError(RuntimeError):
    def __init__(self, code: int, text: str):
        super().__init__(f"{code}: {text}")
        self.code = code


class ConnectFailed(ConnectionError):
    pass


# ---- what the user chose ----
def chosen() -> tuple[str, str]:
    """(service, model)"""
    saved = startup.load("brain", {})
    service = saved.get("service")
    return (service, saved.get("model") or AUTOMATIC) if service in PROVIDERS else (GEMINI, AUTOMATIC)


def choose(service: str, model: str, key: str | None):
    if key and PROVIDERS[service][1]:
        keyring.set_password("Jarvis", _key_name(service), key)
    startup.save("brain", {"service": service, "model": model})


def _key_name(service: str) -> str:
    return "gemini-api-key" if service == GEMINI else f"{service.lower().replace(' ', '-')}-api-key"


def saved_key(service: str) -> str | None:
    if service == GEMINI:
        from . import key
        return key.load()
    return keyring.get_password("Jarvis", _key_name(service)) if PROVIDERS[service][1] else "none"


def connect(service: str, key: str):
    return Gemini(key) if service == GEMINI else Compatible(service, key)


class Gemini:
    name, patience = GEMINI, config.GIVE_UP_AFTER

    def __init__(self, key: str):
        self.client = genai.Client(api_key=key, http_options={
            "timeout": 60_000, "retry_options": {"attempts": 1}})      # the next model takes over instead, which is quicker
        self.thinking: dict[str, str | None] = {}       # for models that don't allow the level asked for

    def check(self):
        """Proves the key works and opens the connection, without using up a request."""
        self.client.models.get(model=config.GEMINI_MODELS[0])

    def models(self) -> list[str]:
        found = [m.name.removeprefix("models/") for m in self.client.models.list() if "generateContent" in (m.supported_actions or [])]
        return [AUTOMATIC, *sorted((m for m in found if m.startswith(("gemini", "gemma")) and not NOT_CHAT.search(m)), reverse=True)]

    def stream(self, model: str, system: str, conversation: list, tools: list[dict], thinking: str):
        specs = [types.Tool(function_declarations=[types.FunctionDeclaration(
            name=t["name"], description=t["description"], parameters_json_schema=t["parameters"]) for t in tools])] if tools else []
        if tools and config.GOOGLE_SEARCH:
            specs.append(types.Tool(google_search=types.GoogleSearch()))
        levels = [self.thinking[model]] if model in self.thinking else list(dict.fromkeys((thinking, "low", None)))
        for level in levels:
            try:
                for chunk in self.client.models.generate_content_stream(model=model, contents=conversation, config=types.GenerateContentConfig(
                        system_instruction=system, tools=specs or None, max_output_tokens=8000,
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                        thinking_config=types.ThinkingConfig(thinking_level=level) if level else None)):
                    yield chunk
                if level != thinking:
                    self.thinking[model] = level
                return
            except genai.errors.ClientError as e:
                if e.code != 400 or "thinking" not in str(e).lower() or level == levels[-1]:
                    raise


    def search(self, question: str, pages: bool = False):
        """Google the answer. The models that may do this for free are often busy, so both are asked, again and again,
        until one answers or time runs out. pages: give the pages it used, as (title, address), instead of the answer."""
        answers, end = queue.Queue(), time.time() + config.SEARCH_FOR
        settings = types.GenerateContentConfig(
            system_instruction=SEARCH_SYSTEM.format(datetime.now()), tools=[types.Tool(google_search=types.GoogleSearch())],
            thinking_config=types.ThinkingConfig(thinking_level="minimal"))

        def ask(model):
            while time.time() < end and answers.empty():
                try:
                    found = self.client.models.generate_content(model=model, contents=question, config=settings).candidates[0]
                    text = "".join(p.text or "" for p in found.content.parts if not p.thought).strip()
                    if text and found.grounding_metadata and found.grounding_metadata.web_search_queries:
                        return answers.put(_pages(found, text) if pages else text)
                except genai.errors.APIError as e:
                    if e.code not in (500, 503, 504):
                        return answers.put(None)
                except Exception:       # an empty answer or a lost connection
                    pass
                time.sleep(0.7)

        for model in config.SEARCH_MODELS:
            threading.Thread(target=ask, args=(model,), daemon=True).start()
        for _ in config.SEARCH_MODELS:
            try:
                if text := answers.get(timeout=max(0.1, end - time.time())):
                    return text
            except queue.Empty:
                break
        return None


def _pages(found, text: str) -> list[tuple[str, str]]:
    """The web pages behind a search answer: named in it first, then its sources. Google gives those as addresses that lead to the real one."""
    named = [("", address.rstrip(".,;:")) for address in re.findall(r"https?://[^\s<>\"')\]]+", text)]
    def real(chunk):
        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *_):
                return None
        try:
            urllib.request.build_opener(Stay).open(urllib.request.Request(chunk.web.uri, method="HEAD"), timeout=5)
        except urllib.error.HTTPError as e:
            return (chunk.web.title or "", e.headers["Location"]) if e.headers.get("Location", "").startswith("http") else None
        except (OSError, ValueError):
            pass
        return None
    chunks = [c for c in found.grounding_metadata.grounding_chunks or [] if c.web and c.web.uri][:5]
    with ThreadPoolExecutor(5) as pool:
        return named + [page for page in pool.map(real, chunks) if page]


class Compatible:
    """Any service that speaks the OpenAI chat format."""

    def __init__(self, service: str, key: str):
        self.name, self.key = service, key
        self.address, self.key_page, _ = PROVIDERS[service]
        self.patience = config.GIVE_UP_AFTER if self.key_page else 120      # loading a model on this PC takes a while

    def _ask(self, path: str, body: dict | None = None):
        request = urllib.request.Request(self.address + path, json.dumps(body).encode() if body else None,
                                         {"Content-Type": "application/json", "User-Agent": "jarvis-voice-assistant"})
        if self.key_page:
            request.add_unredirected_header("Authorization", f"Bearer {self.key.strip()}")
        try:
            return urllib.request.urlopen(request, timeout=self.patience)
        except urllib.error.HTTPError as e:
            raise ProviderError(e.code, e.read(600).decode("utf-8", "replace")) from None
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise ConnectFailed(f"can't reach {self.name} ({type(e).__name__})") from None

    def check(self):
        self._ask("/key" if self.name == "OpenRouter" else "/models").close()       # OpenRouter's model list needs no key

    def models(self) -> list[str]:
        with self._ask("/models") as answer:
            found = json.load(answer).get("data") or []
        return sorted(m["id"] for m in found if not NOT_CHAT.search(m["id"]) and "tools" in m.get("supported_parameters", ["tools"]))

    def stream(self, model: str, system: str, conversation: list, tools: list[dict], thinking: str):
        body = {"model": model, "stream": True, "messages": to_messages(system, conversation)}
        if tools:
            body["tools"] = [{"type": "function", "function": {k: t[k] for k in ("name", "description", "parameters")}} for t in tools]
        calls, finished, hidden = {}, False, HideThoughts()
        with self._ask("/chat/completions", body) as answer:
            try:
                for line in answer:
                    if not line.startswith(b"data:") or (data := line[5:].strip()) == b"[DONE]":
                        continue
                    event = json.loads(data)
                    if event.get("error"):
                        problem = event["error"]
                        code = problem.get("code") if isinstance(problem, dict) else None
                        raise ProviderError(code if isinstance(code, int) else 500, str(problem)[:600])
                    for choice in (event.get("choices") or [])[:1]:
                        delta = choice.get("delta") or {}
                        if text := hidden(delta.get("content") or ""):
                            yield _chunk(types.Part(text=text))
                        for call in delta.get("tool_calls") or []:
                            so_far = calls.setdefault(call.get("index", len(calls)), {"id": "", "name": "", "arguments": ""})
                            so_far["id"] = call.get("id") or so_far["id"]
                            so_far["name"] += (call.get("function") or {}).get("name") or ""
                            so_far["arguments"] += (call.get("function") or {}).get("arguments") or ""
                        finished = finished or bool(choice.get("finish_reason"))
            except (OSError, ValueError, http.client.HTTPException) as e:
                raise ConnectFailed(f"{self.name}'s answer was cut short ({type(e).__name__})") from None
        if not finished:
            return
        parts = [types.Part(function_call=types.FunctionCall(id=c["id"] or uuid.uuid4().hex[:12], name=c["name"], args=_arguments(c["arguments"])))
                 for c in calls.values()]
        yield _chunk(*parts, end=True)


def _arguments(text: str) -> dict:
    try:
        found = json.loads(text or "{}")
        return found if isinstance(found, dict) else {"unreadable": text}
    except ValueError:
        return {"unreadable": text}     # the tool turns this down, and the model gets to try again


def _chunk(*parts, end=False):
    """The same shape as Gemini's answers, so brain.py needn't care who is talking."""
    return types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=list(parts)), finish_reason="STOP" if end else None)])


class HideThoughts:
    """Some models on this PC think out loud between <think> and </think> before they answer."""

    def __init__(self):
        self.held, self.state = "", "start"

    def __call__(self, text: str) -> str:
        if self.state == "answer":
            return text
        self.held += text
        if self.state == "start":
            begun = self.held.lstrip()
            if len(begun) < 7 and "<think>".startswith(begun):
                return ""       # can't tell yet
            if not begun.startswith("<think>"):
                self.state = "answer"
                return self.held
            self.state = "thinking"
        _, done, rest = self.held.partition("</think>")
        if done:
            self.state = "answer"
        return rest.lstrip()


def to_messages(system: str, conversation: list) -> list[dict]:
    messages = [{"role": "system", "content": system}]
    for content in conversation:
        words, pictures, calls = "", [], []
        for part in content.parts:
            if part.text and not part.thought:
                words += part.text
            elif part.inline_data:
                data = base64.b64encode(part.inline_data.data).decode()
                pictures.append({"type": "image_url", "image_url": {"url": f"data:{part.inline_data.mime_type};base64,{data}"}})
            elif part.function_call:
                call = part.function_call
                calls.append({"id": call.id, "type": "function", "function": {"name": call.name, "arguments": json.dumps(call.args or {})}})
            elif part.function_response:
                result = part.function_response
                messages.append({"role": "tool", "tool_call_id": result.id, "content": str(result.response["result"])})
        if words or pictures or calls:
            message = {"role": "assistant" if content.role == "model" else "user",
                       "content": [{"type": "text", "text": words}, *pictures] if pictures else words}
            messages.append({**message, "tool_calls": calls} if calls else message)
    return messages


def try_out(service: str, model: str, key: str):
    """One tiny real request, with a tool attached, so a model that can't be used is refused before it is saved."""
    model = config.GEMINI_MODELS[0] if model == AUTOMATIC else model
    tool = {"name": "get_time", "description": "The time now.", "parameters": {"type": "object", "properties": {}, "required": []}}
    hello = [types.Content(role="user", parts=[types.Part(text="Reply with just the word ready.")])]
    for chunk in connect(service, key).stream(model, "You are Jarvis.", hello, [tool], config.THINKING):
        if any(p.text or p.function_call for c in chunk.candidates or [] if c.content for p in c.content.parts or []):
            return
    raise ProviderError(500, "the model gave no answer")


def problem_in_words(service: str, error: Exception) -> str:
    code, local = getattr(error, "code", None), not PROVIDERS[service][1]
    if code in (401, 403) or "API key" in str(error) or "API_KEY" in str(error):
        return f"{service} didn't accept that key."
    if code == 402:
        return f"Your {service} account is out of credit."
    if code == 413:
        return f"Jarvis's instructions are too long for this model's limit on {service}. Pick another."
    if code == 429:
        return f"{service} says you've used up your requests for that model. Wait, or pick another."
    if code == 404:
        return "That model isn't available to you. Pick another."
    if "tool" in str(error).lower() and code == 400:
        return "That model can't use tools, which Jarvis needs. Pick another."
    if isinstance(error, OSError) or code is None:
        return f"I can't reach {service}." + (" Is it running?" if local else " Check the internet.")
    return f"{service} had a problem: {str(error)[:200]}"
