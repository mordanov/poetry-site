"""Poem illustration: generate with OpenAI, compress, save, attach to the poem."""
import io
import os

from PIL import Image
from sqlalchemy import select

import database
from ai import client
from ai.budget import estimate_image_cost
from ai.config import get_settings
from ai.jobs import Outcome, Worker
from ai.prompts import IMAGE_PROMPT
from models import AiJob, Poem
from routers.poems import snapshot_poem


def make_worker(poem_id: int) -> Worker:
    async def worker(db, job: AiJob) -> Outcome:
        s = get_settings()
        job_id = job.id  # read before expire_all below
        poem = await db.get(Poem, poem_id)
        if not poem:
            raise ValueError("Poem not found")
        prompt = f"{IMAGE_PROMPT}\n\n{poem.title}\n\n{poem.body}"
        res = await client.generate_image(s.model_image, prompt)

        img = Image.open(io.BytesIO(res.image_bytes)).convert("RGB")
        img = img.resize((max(1, img.width // 2), max(1, img.height // 2)), Image.Resampling.LANCZOS)

        db.expire_all()  # the poem may have been deleted or edited while OpenAI worked
        poem = (await db.execute(select(Poem).where(Poem.id == poem_id))).scalar_one_or_none()
        if not poem:
            raise ValueError("Poem was deleted while the image was generated")

        # unique name: the snapshot of the old image must keep pointing at an existing file
        filename = f"{poem.uuid}-{job_id}.jpg"
        os.makedirs(database.UPLOADS_DIR, exist_ok=True)
        img.save(os.path.join(database.UPLOADS_DIR, filename), "JPEG", quality=75, optimize=True)

        await snapshot_poem(db, poem)
        poem.image_filename = filename
        return Outcome(
            result={"image_filename": filename},
            input_tokens=res.input_tokens or 0, output_tokens=res.output_tokens or 0,
            cost_usd=s.price_image,
        )
    return worker


def estimate() -> float:
    return estimate_image_cost()
