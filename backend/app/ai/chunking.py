"""Token-aware slicing with conservative scoping at explicit page headings."""
from hashlib import sha256
import json
import re


def sections(text, milestones):
    ids = "|".join(map(re.escape, sorted(milestones, key=len, reverse=True))) or r"(?!)"
    marker = re.compile(r"(?<![\w-])(?:" + ids + r")(?![\w-])")
    entries = list(re.finditer(r"(?m)^[ \t]*\d{1,3}[ \t]*\r?\n", text))
    identifier = "(?:" + ids + r"|[A-Za-z][\w.-]*-[\w.-]+)(?![\w.-])"
    headings = re.compile(r"(?m)^[ \t]*(?:Milestone (?:ID|reference):[ \t]*)?(" + identifier +
                          r"(?:(?:[ \t]*(?:,|&|/)[ \t]*|[ \t]+and[ \t]+)" + identifier +
                          r")*)(?=[ \t]*[:/]|[ \t]*$)")
    # Numbered entries delimit independent observations. A bare milestone heading
    # may introduce the following numbered entry, which stays with that heading.
    boundaries = sorted({0, len(text), *(m.start() for m in entries), *(m.start() for m in headings.finditer(text)
                       if not entries or not any(not text[e.end():m.start()].strip() and e.end() <= m.start()
                                                 for e in entries))})
    start = boundaries[0]
    for index, end in enumerate(boundaries[1:]):
        if not text[start:end].strip():
            start = end
            continue
        body = re.sub(r"^\s*\d{1,3}\s*\n", "", text[start:end]).strip()
        first = body.splitlines()[0] if body else ""
        heading = headings.match(first)
        written = re.findall(identifier, heading[1]) if heading else []
        scope = sorted(set(written)) if written and all(item in milestones for item in written) else []
        if heading and len(body.splitlines()) == 1 and index < len(boundaries) - 2 and (
            "/" in first or first.endswith(":") or heading.end() == len(first)
        ):
            continue
        unresolved = bool(heading and not scope) or bool(marker.search(body) and not scope)
        yield start, end, scope, unresolved
        start = end


def chunks(text, milestones, encoder):
    tokenizer = encoder.tokenizer
    settings = encoder.settings
    limit = settings.chunk_max_tokens - tokenizer.num_special_tokens_to_add(pair=False)
    for start, end, scope, unresolved in sections(text, milestones):
        offsets = tokenizer(text[start:end], add_special_tokens=False, truncation=False,
                            return_offsets_mapping=True)["offset_mapping"]
        cursor = 0
        while cursor < len(offsets):
            stop = min(len(offsets), cursor + limit)
            if stop < len(offsets):
                for candidate in range(stop, cursor + max(limit // 2, settings.chunk_overlap_tokens) , -1):
                    if re.search(r"[.!?]\s*$|\n\s*\n", text[start + offsets[candidate - 1][1] - 1:
                                                           start + offsets[candidate][0]]):
                        stop = candidate
                        break
            left = start if cursor == 0 else start + offsets[cursor][0]
            right = end if stop == len(offsets) else start + offsets[stop - 1][1]
            while len(tokenizer(text[left:right], truncation=False)["input_ids"]) > settings.chunk_max_tokens:
                stop -= 1
                right = start + offsets[stop - 1][1]
            yield left, right, scope, unresolved
            if stop == len(offsets):
                break
            cursor = max(cursor + 1, stop - settings.chunk_overlap_tokens)


def chunk_id(evidence_id, checksum, start, end, fingerprint):
    return sha256(json.dumps([evidence_id, checksum, start, end, fingerprint]).encode()).hexdigest()

