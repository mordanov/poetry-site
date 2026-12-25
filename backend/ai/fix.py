"""Grammar/punctuation fix: the job only proposes changes, /apply writes them as a new version."""
import hashlib

from ai import client
from ai.budget import CHARS_PER_TOKEN, estimate_text_cost
from ai.config import get_settings
from ai.jobs import Outcome, Worker
from ai.prompts import FIX_SYSTEM
from models import AiJob, Poem


def source_hash(title: str, body: str) -> str:
    return hashlib.sha256(f"{title}\n\n{body}".encode()).hexdigest()


def estimate(poem: Poem) -> float:
    chars = len(poem.title) + len(poem.body)
    return estimate_text_cost("fix", chars, int(chars / CHARS_PER_TOKEN * 1.5))


def make_worker(poem_id: int) -> Worker:
    async def worker(db, job: AiJob) -> Outcome:
        s = get_settings()
        poem = await db.get(Poem, poem_id)
        if not poem:
            raise ValueError("Poem not found")
        res = await client.chat_json(s.model_fix, FIX_SYSTEM, f"<title>{poem.title}</title>\n<poem>\n{poem.body}\n</poem>")
        d = res.data
        if not isinstance(d.get("corrected_body"), str) or not isinstance(d.get("changes"), list):
            raise client.AiError("model reply has no corrected_body/changes")
        return Outcome(
            result={
                "corrected_title": d.get("corrected_title") if isinstance(d.get("corrected_title"), str) else poem.title,
                "corrected_body": d["corrected_body"],
                "changes": d["changes"],
                "source_hash": source_hash(poem.title, poem.body),
                "applied": False,
            },
            input_tokens=res.input_tokens, output_tokens=res.output_tokens,
            cost_usd=res.input_tokens * s.price_fix_in / 1e6 + res.output_tokens * s.price_fix_out / 1e6,
        )
    return worker
