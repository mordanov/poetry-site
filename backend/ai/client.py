"""The only module that talks to OpenAI. Tests replace chat_json / generate_image."""
import base64
import json
import re
from dataclasses import dataclass

import httpx
from openai import AsyncOpenAI

from ai.config import get_settings


class AiError(Exception):
    pass


@dataclass
class ChatResult:
    data: dict
    input_tokens: int
    output_tokens: int


@dataclass
class ImageResult:
    image_bytes: bytes
    input_tokens: int | None
    output_tokens: int | None


def parse_json_text(text: str) -> dict:
    """Parse a model reply as a JSON object, tolerating a ```json fence."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    try:
        data = json.loads(cleaned)
    except ValueError as e:
        raise AiError("model returned invalid JSON") from e
    if not isinstance(data, dict):
        raise AiError("model returned invalid JSON")
    return data


def _client(timeout: float) -> AsyncOpenAI:
    return AsyncOpenAI(api_key=get_settings().api_key, timeout=timeout)


async def chat_json(model: str, system: str, user: str, timeout: float = 90) -> ChatResult:
    res = await _client(timeout).chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
    )
    usage = res.usage
    return ChatResult(
        data=parse_json_text(res.choices[0].message.content),
        input_tokens=usage.prompt_tokens if usage else 0,
        output_tokens=usage.completion_tokens if usage else 0,
    )


async def generate_image(model: str, prompt: str, timeout: float = 120) -> ImageResult:
    res = await _client(timeout).images.generate(model=model, prompt=prompt, n=1)
    item = res.data[0]
    if getattr(item, "b64_json", None):
        raw = base64.b64decode(item.b64_json)
    elif getattr(item, "url", None):
        async with httpx.AsyncClient(timeout=timeout) as http:
            r = await http.get(item.url)
            r.raise_for_status()
            raw = r.content
    else:
        raise AiError("image response had no data")
    usage = getattr(res, "usage", None)
    return ImageResult(
        image_bytes=raw,
        input_tokens=getattr(usage, "input_tokens", None),
        output_tokens=getattr(usage, "output_tokens", None),
    )
