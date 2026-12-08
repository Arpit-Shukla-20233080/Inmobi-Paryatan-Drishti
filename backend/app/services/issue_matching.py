"""Conservative issue identity rules for already accepted blocker transitions."""
import re

from app.services.evidence_linking import normalize

REFERENCE = re.compile(r"\b(?:issue|blocker)\s+(?:(?:id|reference)\s*[:#]?\s*|#)([\w-]+)", re.I)
OPEN_CLAUSE = re.compile(r"\b(?:blocks?|blocking|prevents?|preventing|obstructs?|obstructing)\b")
CLEARANCE = r"(?:was |is |has been |had been )?(?:resolved|cleared|fixed|removed|enclosed|repaired|replaced)"
GENERIC = re.compile(r"\b(?:the )?(?:earlier|previous|previously reported|prior) (?:handover )?(?:blocker|issue|obstruction)\b")
ARTICLES = {"a", "an", "the"}
UNSPECIFIC = {"", "issue", "problem", "blocker", "handover blocker", "earlier blocker", "obstruction",
              "work", "works", "something", "it", "this", "that"}
FAULT = re.compile(r"^(?:blocked|missing|unfinished|broken|damaged|exposed|obstructed) ")


def issue_key(phrase):
    words = normalize(phrase).split()
    if words and words[0] in ARTICLES:
        words = words[1:]
    value = " ".join(words)
    return "" if value in UNSPECIFIC else value


def source_clause(quote, milestone):
    if milestone:
        marker = re.escape(milestone)
        quote = re.sub(r"^\s*(?:\d+[ \t]*\r?\n)?[ \t]*" + marker
                       + r"(?:[ \t]*:[ \t]*|[ \t]*/[^\r\n]*\r?\n|[ \t]*\r?\n)", "", quote)
    return re.sub(r"^\s*\d+[ \t]*\r?\n", "", quote)


def opening_issue(observation):
    clause = source_clause(observation.citation.quotation, observation.milestone)
    reference = REFERENCE.search(clause)
    if reference:
        subject = f"issue id {reference[1].casefold()}"
        return subject
    first = re.split(r"[.!?]", clause, maxsplit=1)[0]
    # A comma introducing a different subject is ambiguous.
    verb = OPEN_CLAUSE.search(normalize(first))
    if verb is None or "," in first:
        return ""
    subject = normalize(first)[:verb.start()].strip()
    subject = re.sub(r"\b(?:is|are|was|were|still|currently)(?: (?:still|currently))?$", "", subject).strip()
    return issue_key(subject)


def resolution_issue(observation):
    """Return a named issue or an explicit antecedent and optional exact local context."""
    quote = source_clause(observation.citation.quotation, observation.milestone)
    reference = REFERENCE.search(quote)
    if reference:
        return f"issue id {reference[1].casefold()}", "EXPLICIT_REFERENCE", None
    # Take the text before the explicit clearance, including a parenthetical notice.
    # A full sentence immediately preceding the clearance can identify the issue.
    antecedent = False
    parts = re.split(r"[.!?]\s*", quote)
    clearance = re.compile(r"\b" + CLEARANCE + r"\b")
    for index, part in enumerate(parts):
        normalized = normalize(part)
        match = clearance.search(normalized)
        if not match:
            continue
        subject = normalized[:match.start()].strip()
        if GENERIC.fullmatch(subject):
            antecedent = True
            if index:
                previous = normalize(parts[index - 1])
                repair = clearance.search(previous)
                if repair and (key := issue_key(previous[:repair.start()])):
                    return key, "NAMED_RESOLUTION", None  # Already inside the primary quote.
            continue
        original_subject = re.split(r"\b" + CLEARANCE + r"\b", part, maxsplit=1, flags=re.I)[0]
        subject = normalize(original_subject.rsplit("(", 1)[-1])
        subject = re.sub(r" (?:issue|blocker|obstruction)$", "", subject)
        if key := issue_key(subject):
            return key, "NAMED_RESOLUTION", None
    if not antecedent:
        return "", None, None
    # Examine only the same physical line immediately before the quoted antecedent.
    # This avoids inheriting a sibling observation across a heading or numbered entry.
    source, offset = observation.source_text, observation.citation.start
    line_start = source.rfind("\n", 0, offset) + 1
    preceding = source[line_start:offset].rstrip()
    span = re.search(r"([^.!?]+[.!?])$", preceding)
    if span:
        phrase = span[1].strip()
        subject = normalize(source_clause(phrase, observation.milestone))
        repair = clearance.search(subject)
        if repair and (key := issue_key(subject[:repair.start()])):
            start = line_start + span.start(1) + len(span[1]) - len(span[1].lstrip())
            return key, "LOCAL_ANTECEDENT", observation.citation.model_copy(update={"start": start, "quotation": phrase})
        # An adjacent statement was present but the service cannot establish an antecedent.
        return "", None, None
    return "", "EARLIER_BLOCKER", None


def component_key(issue):
    """Compare a named clearance with the named component of an existing fault."""
    return FAULT.sub("", issue)

