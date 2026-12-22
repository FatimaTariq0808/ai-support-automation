from app.services.chunking import chunk_text


def test_sections_become_separate_chunks_with_context_prefix() -> None:
    text = "# Refunds\n\n## Window\n\nRefunds within 14 days.\n\n## Processing\n\nTakes 5 to 10 days."

    chunks = chunk_text("Refund Policy", text)

    assert chunks == [
        "Refund Policy > Window\n\nRefunds within 14 days.",
        "Refund Policy > Processing\n\nTakes 5 to 10 days.",
    ]


def test_long_text_is_split_under_the_limit() -> None:
    paragraphs = "\n\n".join(f"Paragraph {i} " + "x" * 300 for i in range(10))

    chunks = chunk_text("Doc", paragraphs, max_chars=1000)

    assert len(chunks) > 1
    assert all(len(c) <= 1000 + len("Doc\n\n") + 10 for c in chunks)
    assert "Paragraph 9" in chunks[-1]


def test_single_huge_paragraph_is_cut() -> None:
    chunks = chunk_text("Doc", "y" * 2500, max_chars=1000)
    assert len(chunks) == 3
