"""Yerel model LLM (Ollama). build(cfg) -> LLM

complete() iki biçimde çalışır:
- on_event verilmezse tek istek, tek yanıt (eski davranış).
- on_event verilirse yanıt akış olarak okunur ve her parça bildirilir:
  {"type": "thinking" | "content", "text": ...}, bittiğinde {"type": "done", "prompt_tokens", "output_tokens", ...}.
think=True modelin düşünme (CoT) metnini de üretir; bu metin doğrulanmaz ve süreyi uzatır.
"""
import json
from typing import Callable

import requests

DEFAULT_MODEL = "qwen3:8b"
DEFAULT_URL = "http://localhost:11434"
DEFAULT_NUM_PREDICT = 2000
THINK_NUM_PREDICT = 5000  # düşünme token'ları da bu sınıra sayılır


class LocalLLM:
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        url: str = DEFAULT_URL,
        timeout: int = 600,
        num_predict: int | None = None,
    ):
        self.model = model
        self.url = url
        self.timeout = timeout
        self.num_predict = num_predict

    def _payload(self, prompt: str, system: str | None, json_schema: dict | None, think: bool, stream: bool) -> dict:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        default_predict = THINK_NUM_PREDICT if think else DEFAULT_NUM_PREDICT
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": stream,
            "think": think,
            "options": {
                "temperature": 0,
                "num_ctx": 16384,
                "num_predict": self.num_predict if self.num_predict is not None else default_predict,
            },
        }
        if json_schema is not None:
            payload["format"] = json_schema  # Ollama çıktıyı şemaya zorlar
        return payload

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        json_schema: dict | None = None,
        think: bool = False,
        on_event: Callable[[dict], None] | None = None,
    ) -> str:
        if on_event is None:
            response = requests.post(
                f"{self.url}/api/chat", json=self._payload(prompt, system, json_schema, think, False),
                timeout=self.timeout,
            )
            response.raise_for_status()
            return response.json()["message"]["content"]

        content: list[str] = []
        with requests.post(
            f"{self.url}/api/chat", json=self._payload(prompt, system, json_schema, think, True),
            timeout=self.timeout, stream=True,
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                data = json.loads(line)
                message = data.get("message") or {}
                if message.get("thinking"):
                    on_event({"type": "thinking", "text": message["thinking"]})
                if message.get("content"):
                    content.append(message["content"])
                    on_event({"type": "content", "text": message["content"]})
                if data.get("done"):
                    on_event({
                        "type": "done",
                        "prompt_tokens": data.get("prompt_eval_count"),
                        "output_tokens": data.get("eval_count"),
                        "prompt_seconds": round((data.get("prompt_eval_duration") or 0) / 1e9, 1),
                        "output_seconds": round((data.get("eval_duration") or 0) / 1e9, 1),
                        "done_reason": data.get("done_reason"),
                    })
        return "".join(content)


def build(cfg: dict) -> LocalLLM:
    return LocalLLM(model=cfg.get("model", DEFAULT_MODEL), url=cfg.get("url", DEFAULT_URL))
