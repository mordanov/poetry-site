"""AI settings read from env on every call (tests change env with monkeypatch)."""
import os
from dataclasses import dataclass


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, default))


@dataclass(frozen=True)
class AiSettings:
    api_key: str
    model_image: str
    model_fix: str
    model_critic: str
    price_fix_in: float
    price_fix_out: float
    price_critic_in: float
    price_critic_out: float
    price_image: float
    daily_budget_usd: float
    daily_max_calls: int


def get_settings() -> AiSettings:
    return AiSettings(
        api_key=os.getenv("OPENAI_API_KEY", ""),
        model_image=os.getenv("OPENAI_MODEL_IMAGE", "gpt-image-2.6-flare"),
        model_fix=os.getenv("OPENAI_MODEL_FIX", "gpt-6.1-terra"),
        model_critic=os.getenv("OPENAI_MODEL_CRITIC", "gpt-6.1-terra"),
        price_fix_in=_f("AI_PRICE_FIX_IN_PER_1M", 1.0),
        price_fix_out=_f("AI_PRICE_FIX_OUT_PER_1M", 4.0),
        price_critic_in=_f("AI_PRICE_CRITIC_IN_PER_1M", 2.0),
        price_critic_out=_f("AI_PRICE_CRITIC_OUT_PER_1M", 8.0),
        price_image=_f("AI_PRICE_IMAGE_EACH", 0.05),
        daily_budget_usd=_f("AI_DAILY_BUDGET_USD", 1.0),
        daily_max_calls=int(os.getenv("AI_DAILY_MAX_CALLS", 30)),
    )
