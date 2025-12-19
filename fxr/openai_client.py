from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import requests


@dataclass(frozen=True)
class OpenAiResponse:
    raw: dict[str, Any]
    output_text: str


class OpenAiClient:
    def __init__(self, api_key: str, *, base_url: str = "https://api.openai.com/v1") -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    def generate_text(
        self,
        *,
        model: str,
        input_text: str,
        json_schema: Optional[dict[str, Any]] = None,
        timeout_s: int = 120,
    ) -> OpenAiResponse:
        url = f"{self._base_url}/responses"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        payload: dict[str, Any] = {"model": model, "input": input_text}
        if json_schema is not None:
            payload["text"] = {"format": {"type": "json_schema", "name": "report", "schema": json_schema}}

        resp = requests.post(url, headers=headers, json=payload, timeout=timeout_s)
        resp.raise_for_status()
        raw: dict[str, Any] = resp.json()

        output_text = ""
        for item in raw.get("output", []):
            if item.get("type") != "message":
                continue
            for c in item.get("content", []):
                if c.get("type") == "output_text":
                    output_text += c.get("text", "")

        return OpenAiResponse(raw=raw, output_text=output_text.strip())

