"""Split documents into chunks small enough to embed and to quote in a prompt.

Strategy: keep paragraphs whole and pack them into chunks of up to `max_chars`.
Each chunk starts with the document title (and the nearest Markdown heading),
so a chunk still makes sense on its own when retrieved out of context.
"""

import re

_HEADING = re.compile(r"^#{1,6}\s+(.*)$")


def chunk_text(title: str, text: str, max_chars: int = 1200) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    heading = ""

    def flush() -> None:
        nonlocal current, current_len
        if current:
            prefix = f"{title}" + (f" > {heading}" if heading else "")
            chunks.append(prefix + "\n\n" + "\n\n".join(current))
            current, current_len = [], 0

    for paragraph in paragraphs:
        match = _HEADING.match(paragraph)
        if match:
            flush()  # a new section starts a new chunk
            heading = match.group(1).strip()
            continue
        # Very long paragraphs are cut hard so no chunk exceeds the limit.
        pieces = [paragraph[i : i + max_chars] for i in range(0, len(paragraph), max_chars)]
        for piece in pieces:
            if current_len + len(piece) > max_chars:
                flush()
            current.append(piece)
            current_len += len(piece)
    flush()
    return chunks
