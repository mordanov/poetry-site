"""AI critic with a rolling summary of the author's whole body of work."""
import json

from sqlalchemy import select

from ai import client
from ai.budget import estimate_text_cost
from ai.config import get_settings
from ai.jobs import Outcome, Worker
from ai.prompts import CRITIC_SYSTEM, SUMMARY_BATCH_SYSTEM, SUMMARY_MERGE_SYSTEM
from models import AiJob, CriticSummary, Poem, PoemCritique

MAX_OUT_TOKENS = 3000
BATCH_CHARS = 30000
_SCORE_KEYS = ("structure", "style", "imagery")


def batch_poems(poems: list[tuple[int, str, str]], max_chars: int = BATCH_CHARS) -> list[list[tuple[int, str, str]]]:
    """Greedy batches by size; a poem bigger than max_chars gets a batch of its own."""
    batches: list[list[tuple[int, str, str]]] = []
    current: list[tuple[int, str, str]] = []
    size = 0
    for p in poems:
        n = len(p[1]) + len(p[2])
        if current and size + n > max_chars:
            batches.append(current)
            current, size = [], 0
        current.append(p)
        size += n
    if current:
        batches.append(current)
    return batches


async def latest_summary(db) -> CriticSummary | None:
    return (await db.execute(select(CriticSummary).order_by(CriticSummary.version.desc()).limit(1))).scalars().first()


def covered_ids(summary: CriticSummary | None) -> list[int]:
    return json.loads(summary.covered_poem_ids) if summary else []


async def uncovered_published(db, summary: CriticSummary | None) -> list[tuple[int, str, str]]:
    covered = set(covered_ids(summary))
    rows = (await db.execute(select(Poem).where(Poem.is_draft == False).order_by(Poem.id))).scalars().all()  # noqa: E712
    return [(p.id, p.title, p.body) for p in rows if p.id not in covered]


def _cost(res: client.ChatResult) -> float:
    s = get_settings()
    return res.input_tokens * s.price_critic_in / 1e6 + res.output_tokens * s.price_critic_out / 1e6


def _poem_block(p: tuple[int, str, str]) -> str:
    return f'<poem title="{p[1]}">\n{p[2]}\n</poem>'


def _add_summary(db, previous: CriticSummary | None, text: str, covered: list[int], job_id: int) -> int:
    version = (previous.version + 1) if previous else 1
    db.add(CriticSummary(version=version, summary=text, covered_poem_ids=json.dumps(sorted(set(covered))), job_id=job_id))
    return version


def estimate_bootstrap(poems: list[tuple[int, str, str]], summary: CriticSummary | None) -> float:
    chars = sum(len(p[1]) + len(p[2]) for p in poems) + (len(summary.summary) if summary else 0)
    return estimate_text_cost("critic", chars, MAX_OUT_TOKENS * (len(batch_poems(poems)) + 1))


def estimate_critique(poem: Poem, summary: CriticSummary) -> float:
    return estimate_text_cost("critic", len(poem.title) + len(poem.body) + len(summary.summary), MAX_OUT_TOKENS)


def make_bootstrap_worker() -> Worker:
    async def worker(db, job: AiJob) -> Outcome:
        s = get_settings()
        job_id = job.id
        previous = await latest_summary(db)
        poems = await uncovered_published(db, previous)
        if not poems:
            raise ValueError("Nothing to analyze")
        tokens_in = tokens_out = 0
        cost = 0.0
        partials = []
        for batch in batch_poems(poems):
            res = await client.chat_json(s.model_critic, SUMMARY_BATCH_SYSTEM, "\n\n".join(_poem_block(p) for p in batch))
            tokens_in, tokens_out, cost = tokens_in + res.input_tokens, tokens_out + res.output_tokens, cost + _cost(res)
            partials.append(_summary_text(res.data))
        if len(partials) == 1 and not previous:
            text = partials[0]
        else:
            parts = ([f"<previous_summary>\n{previous.summary}\n</previous_summary>"] if previous else [])
            parts += [f"<partial_summary>\n{t}\n</partial_summary>" for t in partials]
            res = await client.chat_json(s.model_critic, SUMMARY_MERGE_SYSTEM, "\n\n".join(parts))
            tokens_in, tokens_out, cost = tokens_in + res.input_tokens, tokens_out + res.output_tokens, cost + _cost(res)
            text = _summary_text(res.data)
        version = _add_summary(db, previous, text, covered_ids(previous) + [p[0] for p in poems], job_id)
        return Outcome(result={"summary_version": version, "added_poems": len(poems)},
                       input_tokens=tokens_in, output_tokens=tokens_out, cost_usd=cost)
    return worker


def make_critique_worker(poem_id: int) -> Worker:
    async def worker(db, job: AiJob) -> Outcome:
        s = get_settings()
        job_id = job.id
        poem = await db.get(Poem, poem_id)
        summary = await latest_summary(db)
        if not poem:
            raise ValueError("Poem not found")
        if not summary:
            raise ValueError("No critic summary yet")
        update = (not poem.is_draft) and poem.id not in covered_ids(summary)
        user = f"update_summary: {'true' if update else 'false'}\n\n<summary>\n{summary.summary}\n</summary>\n\n{_poem_block((poem.id, poem.title, poem.body))}"
        res = await client.chat_json(s.model_critic, CRITIC_SYSTEM, user)
        d = res.data
        if not all(isinstance(d.get(k), dict) and "score" in d[k] for k in _SCORE_KEYS):
            raise client.AiError("critic reply has no structure/style/imagery scores")
        # fresh column query, not the identity map: the poem may have been deleted while the model worked
        if not (await db.execute(select(Poem.id).where(Poem.id == poem_id))).first():
            raise ValueError("Poem was deleted while the critique was generated")
        critique = {k: v for k, v in d.items() if k != "updated_summary"}
        db.add(PoemCritique(poem_id=poem_id, summary_version=summary.version, text=json.dumps(critique, ensure_ascii=False)))
        if update:
            new_text = d.get("updated_summary")
            if not isinstance(new_text, str) or not new_text.strip():
                raise client.AiError("critic reply has no updated_summary")
            _add_summary(db, summary, new_text, covered_ids(summary) + [poem_id], job_id)
        return Outcome(result=critique, input_tokens=res.input_tokens, output_tokens=res.output_tokens, cost_usd=_cost(res))
    return worker


def _summary_text(data: dict) -> str:
    text = data.get("summary")
    if not isinstance(text, str) or not text.strip():
        raise client.AiError("model reply has no summary")
    return text
