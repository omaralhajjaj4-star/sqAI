import re
from pathlib import Path


_PROMPTS_PATH = Path(__file__).parent / "prompts.md"


def _load_prompts() -> dict[str, str]:
    """Parse prompts.md into {HEADER_NAME: prompt_text}.

    Splits the file on level-2 markdown headers (## NAME). Runs once,
    at import time; not called again after that.
    """
    raw = _PROMPTS_PATH.read_text()

    # Every prompt block starts with "## ". Splitting on that string
    # breaks the file into chunks, one per prompt (plus an empty
    # first chunk before the first "##", which [1:] drops).
    chunks = raw.split("## ")[1:]

    prompts = {}
    for chunk in chunks:
        name, _, body = chunk.partition("\n")
        prompts[name.strip()] = body.strip()

    return prompts


PROMPTS = _load_prompts()