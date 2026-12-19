"""Source-packet selection with actual checkpoint tokenizer counts; no Gold input."""

from .answer_contract_v4 import prompt_for_query


def prompt_tokens(query, packets, tokenizer, wrapper_tokens=8):
    return (
        len(
            tokenizer.encode(
                prompt_for_query(query, packets)[0], add_special_tokens=False
            ).ids
        )
        + wrapper_tokens
    )


def select_safe_packets(
    query, packets, tokenizer, max_prompt_tokens=7400, wrapper_tokens=8
):
    expected = prompt_tokens(query, [], tokenizer, wrapper_tokens)
    if expected > max_prompt_tokens:
        raise ValueError("question and instructions alone exceed prompt budget")
    chosen = set()
    groups = {}
    for i, packet in enumerate(packets):
        groups.setdefault(tuple(packet.get("query_bucket", ["*", "*"])), []).append(i)

    def try_add(i):
        nonlocal expected
        trial = [packets[j] for j in sorted(chosen | {i})]
        tokens = prompt_tokens(query, trial, tokenizer, wrapper_tokens)
        if tokens <= max_prompt_tokens:
            expected = tokens
            chosen.add(i)
            return True
        return False

    # Preserve one complete packet per query-declared issuer/period bucket first.
    for indexes in groups.values():
        for i in indexes:
            if try_add(i):
                break
    for i in range(len(packets)):
        if i not in chosen:
            try_add(i)
    selected = [p for i, p in enumerate(packets) if i in chosen]
    return selected, {
        "expected_prompt_tokens": expected,
        "original_prompt_tokens": expected
        if len(selected) == len(packets)
        else prompt_tokens(query, packets, tokenizer, wrapper_tokens),
        "selected_indexes": sorted(chosen),
        "omitted_indexes": [i for i in range(len(packets)) if i not in chosen],
        "missing_query_buckets": [
            list(key)
            for key, indexes in groups.items()
            if not chosen.intersection(indexes)
        ],
        "policy": "actual_token_budget_complete_packets_bucket_first_no_gold",
    }
