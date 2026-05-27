from __future__ import annotations

from typing import Any, Dict

import requests

LAST_ERROR = ""


def _set_error(message: str) -> None:
    global LAST_ERROR
    LAST_ERROR = message


def get_last_error() -> str:
    return LAST_ERROR


def _extract_text(data: Dict[str, Any]) -> str:
    if "response" in data and isinstance(data["response"], str):
        return data["response"]
    if "text" in data and isinstance(data["text"], str):
        return data["text"]
    if "choices" in data and isinstance(data["choices"], list) and data["choices"]:
        choice = data["choices"][0]
        if isinstance(choice, dict):
            if "text" in choice:
                return choice.get("text", "")
            if "message" in choice and isinstance(choice["message"], dict):
                return choice["message"].get("content", "")
    return ""


def generate(prompt: str, settings: Dict[str, Any]) -> str:
    llm = settings.get("llm", {})
    provider = llm.get("provider", "stub")
    model = llm.get("model", "")
    temperature = float(llm.get("temperature", 0.2))

    if provider == "stub":
        _set_error("stub provider")
        return ""

    if provider == "ollama":
        url = llm.get("http", {}).get("url") or "http://localhost:11434/api/generate"
        payload = {
            "model": model or "llama3",
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": temperature},
        }
        resp = requests.post(url, json=payload, timeout=60)
        resp.raise_for_status()
        _set_error("")
        return _extract_text(resp.json())

    if provider == "http":
        http_cfg = llm.get("http", {})
        url = http_cfg.get("url", "")
        if not url:
            return ""
        headers = http_cfg.get("headers", {})
        api_key_env = http_cfg.get("api_key_env", "")
        if api_key_env:
            api_key = __import__("os").environ.get(api_key_env, "")
            if api_key:
                headers = {**headers, "Authorization": f"Bearer {api_key}"}
        mode = http_cfg.get("mode", "completion")
        max_tokens = http_cfg.get("max_tokens", None)
        timeout_seconds = http_cfg.get("timeout_seconds", 60)
        base_payload = {"model": model} if model else {}
        if max_tokens is not None:
            base_payload["max_tokens"] = max_tokens
        if mode == "chat":
            response_format = http_cfg.get("response_format", None)
            strict_json = http_cfg.get("strict_json", False)
            payload = {
                "messages": [{"role": "user", "content": prompt}],
                "temperature": temperature,
                **base_payload,
            }
            if response_format:
                payload["response_format"] = response_format
            if strict_json:
                payload["response_format"] = {"type": "json_object"}
        else:
            payload = {
                "prompt": prompt,
                "temperature": temperature,
                **base_payload,
            }
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=timeout_seconds)
            if resp.status_code >= 400:
                message = f"HTTP {resp.status_code}: {resp.text[:500]}"
                print(f"[llm] {message}")
                _set_error(message)
                return ""
            _set_error("")
            return _extract_text(resp.json())
        except requests.exceptions.ReadTimeout:
            message = f"HTTP timeout after {timeout_seconds}s"
            print(f"[llm] {message}")
            _set_error(message)
            return ""
        except requests.exceptions.ConnectionError:
            message = "HTTP connection error"
            print(f"[llm] {message}")
            _set_error(message)
            return ""
        except requests.exceptions.RequestException:
            message = "HTTP request error"
            print(f"[llm] {message}")
            _set_error(message)
            return ""

    return ""
