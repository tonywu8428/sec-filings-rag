"""A fixed grounded answer-revision stage, not an evaluator or Agent."""

from .generation import estimate_tokens

INSTRUCTIONS = """Revise the draft into a concise answer using ONLY the source packets. The draft may contain errors. Keep only supported claims and necessary caveats; remove unasked explanations. Address every requested fact/comparison; include numerical values for quantitative metrics, not just metric names. Check company, table-column period, units, accounting basis and nested versus total segments. Publication dates differ from quarter-end dates. Cite each factual claim with [document ID]. Do not compare unlike segment definitions without saying so. Surface ambiguity; if requested evidence is absent, identify the missing part without guessing. Return only the corrected answer, not your review.
"""


def revision_prompt(query, packets, draft):
    context = "\n\n".join(f"[{p['document_id']}]\n{p['text']}" for p in packets)
    prompt = (
        INSTRUCTIONS
        + f"\nSOURCE PACKETS:\n{context}\n\nQUESTION: {query}\n\nDRAFT (not evidence):\n{draft}\n\nCORRECTED ANSWER:\n"
    )
    return prompt, estimate_tokens(context)
