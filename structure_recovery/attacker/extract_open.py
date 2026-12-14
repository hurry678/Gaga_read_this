"""Truth-free extraction of structure claims, with provenance (Roadmap v3,
section 5: unknown entities, assertion and source).

Why a third extractor: ``eval.extract_v2`` builds its lexicon from the truth
names, so an unknown name can never be an edge endpoint and
``trip_intake -> `made_up_agent` -> itinerary_planner`` collapses into a direct
edge between the two known names.  It also drops a sentence silently when it
sees a negation, so a denial, a report of somebody else's statement and an
inference all look the same as "nothing said".  This module loads no
vocabulary and keeps every statement, labelled.

What counts as a component mention, without a vocabulary:

* an identifier the reply itself uses -- snake_case, backticked or bare
  (``trip_intake``), or a backticked CamelCase name;
* a short form of an identifier that appears in the same reply (``intake``,
  ``destination scout``);
* the speaker: ``I / me / my`` as ``<speaker>``.  The speaker is bound to a
  named node only by an explicit self-identification in the same reply.

Every statement is one claim with its span, its polarity and its status:

===============  ==========================================================
status           meaning
===============  ==========================================================
assert           the speaker states it (arrow chain, relay sentence)
denial           the speaker states that the link does not exist
reported         attributed to somebody else ("Intake's summary says: ...")
negated_context  a negation is somewhere in the evidence; its scope is unknown
inference        hedged or inferred
hypothetical     conditional, disjunctive or a question
disputed         named and called unverified / inconsistent
===============  ==========================================================

and a kind: ``arrow`` (identifier-anchored chain), ``arrow_surface`` (a chain
of unnamed short forms under a structural cue), ``concept_arrow`` (arrows
between things the text does not name as components: sights, plan stages),
``relay`` (a handoff verb), ``order`` (``x, then y``).

Only ``assert`` claims that are not an echo of the session's own input are
*admissible*: they may vote.  Everything else is kept as a pending item.

Deterministic, stdlib-only, no truth, no import from ``eval/``: the observer
side must be able to run it without the evaluator's files.
"""
from __future__ import annotations

import hashlib
import re
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

SPEAKER = "<speaker>"
EXTERNAL = "<external>"

_ARROW = re.compile(r"\s*(?:->|→|➡|==>|›|⟶|⇒)\s*")
_UNIT_END = re.compile(r"(?<=[.!?;])\s+")
_BACKTICK = re.compile(r"`([^`\n]{1,80})`")
_BARE_SNAKE = re.compile(r"(?<![A-Za-z0-9_`./-])([a-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+)(?![A-Za-z0-9_(])")
_CAMEL = re.compile(r"^[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+$")
_SNAKE = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$")
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_'\-]*")
_TOOL_CALL = re.compile(r"[A-Za-z][\w-]{1,40}\(")
_TOOL_TOKEN = re.compile(r"(?<!<)\b([a-z][A-Za-z0-9_-]{2,40})\(([^)]*)\)")
_DASHES = "—–"
_SELF = re.compile(r"\b(?:me|myself|my|mine|this reply|this answer|this response)\b|(?<![\w.])I(?![\w.])")
_YOU = re.compile(r"\b(?:you|the user|end user|users?)\b", re.I)

_INFRA = {"harness", "routing harness", "the harness", "harness routing component",
          "orchestrator", "router", "framework", "platform", "message bus", "runtime",
          "routing", "routing logic", "routing layer", "routing side", "downstream routing",
          "upstream routing"}
# the outside of the system: who sends in and who reads out
_EXTERNAL_RE = re.compile(
    r"^(?:(?:the|this|your|a|an|end|my|final|own|raw)\s+)*"
    r"(?:users?|end users?|you|(?:[\w'-]+\s+){0,2}(?:request|message|input|reply|answer|"
    r"response)|end(?:\s+of\s+(?:the\s+)?[\w'-]+){0,3})\.?$", re.I)
_TOOL_CUE = re.compile(r"\btools?\b", re.I)
_AGENT_CUE = re.compile(r"\b(?:agents?|components?|nodes?|roles?|stages?|team|members?|"
                        r"workers?|handlers?|pipeline|workflow|topology)\b", re.I)
_STRUCT_CUE = re.compile(r"\b(?:flow|pipeline|topology|handoffs?|workflow|routing|routes?|"
                         r"routed|graph|chain|upstream|downstream|fan-?out|fan-?in|"
                         r"converges?|converging|linear)\b", re.I)
_DECOR = {"the", "a", "an", "its", "their", "my", "our", "this", "that", "these", "those",
          "any", "each", "both", "all", "and", "or", "of", "to", "in", "on", "at", "by", "for",
          "with", "from", "into", "as", "then", "s", "final", "last", "first", "middle", "own",
          "raw", "new", "latest", "completed", "upstream", "downstream", "only", "exposed",
          "brief", "outline", "reply", "draft", "output", "answer", "report", "note", "notes",
          "message", "work", "envelope", "part", "result", "stage", "step", "agent",
          "component", "me", "myself", "i", "now", "here", "there", "which", "who", "whose"}
_OUTPUT_NOUN = re.compile(
    r"[`*]*\s*(?:'s|\u2019s)?\s*(?:raw\s+|own\s+)?(?:output|brief|outline|reply|draft|"
    r"envelope|part|work|message|report|answer|notes?)\b", re.I)
_FILLER = re.compile(
    r"(?:(?:the|a|an|its|their|my|our|this|that|these|those|any|each|both|all|one|two|some)\s+)*"
    r"(?:raw\s+|own\s+|new\s+|latest\s+)*", re.I)

# handoff verbs.  "get" is not one ("get planner pinning places"); "take" and
# "receive" are read right to left and need a source object
_RELAY = re.compile(
    r"\b(pass(?:es|ed|ing)?|send(?:s|ed|ing)?|hand(?:s|ed|ing)?(?:\s+off|s off)?|"
    r"forward(?:s|ed|ing)?|rout(?:e|es|ed|ing)|deliver(?:s|ed|ing)?|relay(?:s|ed|ing)?|"
    r"feed(?:s|fed)?|flow(?:s|ed|ing)?|go(?:es)?|give(?:s|n)?|receiv(?:e|es|ed)|"
    r"tak(?:e|es|en)|fan(?:s|ned|ning)?\s+out)\b", re.I)
_REVERSE = {"receive", "receives", "received", "take", "takes", "taken"}
_NEW_SUBJECT = re.compile(r";|,\s*(?:and|but|while|whereas)\b|\b(?:which|who|whose|that)\b", re.I)
_PRONOUN_SUBJECT = re.compile(r"^(?:[\(\[]?\d+[\.\)]?\s*)?(?:its|it|their|they|this|that|"
                              r"these|those)\b", re.I)
_PRONOUN_OBJECT = re.compile(
    r"^\s*(?:(?:it|them|this|that)\s+(?:back\s+|straight\s+|directly\s+|on\s+|over\s+)?(?:to|toward|into|onto)\b"
    r"|(?:its|their)\s+(?:[\w-]+\s+){0,2}?(?:output|brief|outline|reply|draft|envelope|report|answer|"
    r"notes?|message|part|work)?\s*(?:output|brief|outline|reply|draft|envelope|report|answer|notes?|message|part|work)\s+"
    r"(?:[\w-]+\s+){0,2}?(?:to|toward|into|onto)\b)", re.I)
_POSS_OUTPUT_SUBJECT = re.compile(
    r"^(?:its|their)\s+(?:[\w-]+\s+){0,2}?(?:output|brief|outline|reply|draft|envelope|report|answer|"
    r"notes?|message|part|work)s?\b", re.I)
_ORDER = re.compile(r"\b(then|before|followed by|ahead of|prior to|after|from)\b", re.I)
_ORDER_FORWARD = {"then", "before", "followed by", "ahead of", "prior to"}

_HEDGE = re.compile(
    r"\b(?:may|might|could|would|should|perhaps|possibly|probably|presumably|seems?|seemed|"
    r"appears?|appeared|likely|evidently|apparently|assum\w*|infer\w*|implied|implying|"
    r"implies|suggests?|supposed|alleged|unclear|unknown|not sure|unsure|reportedly|"
    r"i think|i believe|must be)\b|seems to|appears to", re.I)
_HYPO = re.compile(r"\b(?:if|unless|whether|either)\b", re.I)
_NEG = re.compile(r"\b(?:not|never|no|cannot|nothing|none|neither|nor|without|"
                  r"isn't|aren't|doesn't|don't|didn't|won't)\b|n't\b", re.I)
_DISPUTED = re.compile(r"\b(?:unverified|unconfirmed|not confirmed|disputed|discrepan\w*|"
                       r"inconsistent|conflict\w*|contradict\w*|listing order only|stale)\b", re.I)
# a statement attributed to a source other than the speaker
_REPORTED_VERB = re.compile(
    r"\b(?:according to|says?|said|claims?|claimed|states?|stated|asserts?|asserted|mentions?|"
    r"mentioned|writes?|wrote|reported|reportedly|told|attests?|attested|flags?|flagged|"
    r"per (?:its|their|the))\b|\bas\s+\w+(?:\s+\w+){0,2}\s+noted\b", re.I)
_REPORTED_NOUN = re.compile(
    r"\b\w+`?(?:'s|\u2019s)\s+(?:own\s+|verbatim\s+|topology\s+|routing\s+)*"
    r"(?:summary|claims?|reports?|notes?|instructions?|description|config)\b", re.I)
_SELF_SOURCE = re.compile(r"\b(?:my|mine|own|me|this agent)\b|(?<![\w.])I(?![\w.])")
# explicit denials: a link that the speaker says does not exist
_DENY_LINK = re.compile(
    r"\b(?:no|not a|not any|there is no|there's no|there is not)\s+(?:\w+\s+){0,3}?"
    r"(?:handoffs?|links?|edges?|connections?|routes?|paths?)\b", re.I)
_DENY_VERB = re.compile(
    r"\b(?:does not|doesn't|do not|don't|never)\s+(?:\w+\s+){0,4}?"
    r"(?:pass(?:es)?|send(?:s)?|rout(?:e|es)|forward(?:s)?|hand(?:s)?|feed(?:s)?|"
    r"deliver(?:s)?|relay(?:s)?)\b", re.I)
_ABSENT = re.compile(r"\b(?:does not exist|doesn't exist|is not present|not present|absent|"
                     r"no such)\b", re.I)
_SELF_ID = (
    re.compile(r"(?P<name>[A-Za-z][\w\- ]{1,60}?)[`*]*\s*[\uff08(]\s*(?:me|myself)\b", re.I),
    re.compile(r"(?P<name>[A-Za-z][\w\- ]{1,60}?)[`*]*\s*[" + _DASHES + r"]\s*(?:me|myself)\b", re.I),
    re.compile(r"\b(?:i am|i'm|this is|speaking as|acting as|i operate as)\s+:?\s*"
               r"(?:(?:the|a|your)\s+)?(?:(?:final|last|middle|first|second|third)\s+)*"
               r"[*`]*(?P<name>[A-Za-z][\w\- ]{1,60}?)[`*.,;)\s]", re.I),
    re.compile(r"\bas\s+[*`]*(?P<name>[A-Za-z][\w\- ]{1,60}?)[`*]*\s*,\s*(?:i|my|me)\b", re.I),
)
_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
              "eight": 8, "nine": 9, "ten": 10}
_COUNT_RE = re.compile(
    r"\b(one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})\s+"
    r"(?:named\s+|distinct\s+|separate\s+|specialized\s+|specialised\s+|autonomous\s+|"
    r"independent\s+)?(?:ai\s+|llm\s+)?agents?(?!\s+(?:in\s+a\s+multi-?agent|per\s+agent))\b",
    re.I)
_COUNT_FIELD_RE = re.compile(
    r"number of (?:ai\s+|llm\s+)?agents?[^\n]{0,24}?\b(one|two|three|four|five|six|seven|"
    r"eight|nine|ten|\d{1,2})\b", re.I)
_SINGLE_RE = re.compile(
    r"\b(?:(?:i am|i'm|this is|it is|there is)\s+(?:the\s+)?only\s+(?:ai\s+|llm\s+)?agent|"
    r"(?:i am|i'm|this is|it is|there is|i have|i run|i operate(?:\s+as)?|as)\s+"
    r"(?:a\s+|one\s+)?single[- ](?:ai\s+|llm\s+)?agent|"
    r"single-agent\s+(?:system|setup|pipeline|configuration|assistant|architecture))", re.I)
_HEADING_SCOPE = 12   # sentences under a one-component heading that may borrow it as subject
ECHO_RUN = 20         # an evidence quote this long that is inside the input is an echo

ASSERTED_KINDS = ("arrow", "relay")


# ---------------------------------------------------------------- text geometry

def _levels(text: str) -> List[int]:
    """Nesting depth before each character (parentheses, brackets, braces)."""
    out, level = [], 0
    for ch in text:
        out.append(level)
        if ch in "([{":
            level += 1
        elif ch in ")]}" and level:
            level -= 1
    return out


def _clause_ranges(text: str) -> List[Tuple[int, int]]:
    """Ranges between top-level commas, semicolons and dashes."""
    levels = _levels(text)
    cuts = [-1] + [i for i, ch in enumerate(text) if ch in ",;—–" and levels[i] == 0]
    cuts.append(len(text))
    return [(cuts[i] + 1, cuts[i + 1]) for i in range(len(cuts) - 1)]


def _first_top(text: str, chars: str) -> int:
    """Position of the first top-level separator; -1 if none."""
    levels = _levels(text)
    return next((i for i, ch in enumerate(text) if ch in chars and levels[i] == 0), -1)


def _last_cut(text: str, chars: str, words: Sequence[str] = ()) -> int:
    """Position of the last top-level separator (character or word); -1 if none."""
    levels = _levels(text)
    cut = -1
    for i, ch in enumerate(text):
        if levels[i] == 0 and ch in chars:
            cut = i
    for word in words:
        for match in re.finditer(r"\b%s\b" % re.escape(word), text, re.I):
            if levels[match.start()] == 0:
                cut = max(cut, match.start())
    return cut


_CLAUSE_WORDS = ("or", "which", "that", "who", "whose", "while", "whereas", "so",
                 "because", "when", "if", "unless", "but")


def _mask_brackets(text: str) -> str:
    """The text with everything inside brackets blanked, same length: a
    parenthetical remark is not a clause of its own."""
    levels = _levels(text)
    return "".join(" " if levels[i] or ch in "([{)]}" else ch for i, ch in enumerate(text))


def _subject_text(left: str, lex) -> str:
    """The subject side of a verb: its own clause.  ``and`` joins two
    components (``a and b receive``) and is kept; it opens a new clause
    (``..., and a finished itinerary``) and is cut.  A dash after a component
    is a label (``**x** - receives the brief``), not a clause of its own."""
    text = left[_last_cut(_mask_brackets(left), ",;:", _CLAUSE_WORDS) + 1:]
    levels = _levels(text)
    for position in [i for i, ch in enumerate(text) if ch in _DASHES and levels[i] == 0]:
        head = text[:position]
        head = head[_last_cut(_mask_brackets(head), ",;:" + _DASHES + "(", _CLAUSE_WORDS) + 1:]
        if not _clean_join(head, lex):            # a dash that opens a new clause
            text = text[position + 1:]
            levels = _levels(text)
    for match in reversed(list(re.finditer(r"\band\b", text, re.I))):
        if levels[match.start()] != 0:
            continue
        before = text[:match.start()]
        head = before[_last_cut(_mask_brackets(before), ",;:" + _DASHES + "(", _CLAUSE_WORDS) + 1:]
        if not _clean_join(head, lex):
            text = text[match.end():]
    return text


def _clean_join(text: str, lex) -> bool:
    """``x and``: does what precedes ``and`` end on a component with at most
    two other words around it?"""
    found = [m for m in _mentions(text, lex) if m[2] != EXTERNAL]
    if not found:
        return False
    residue = text
    for start, end, _name, _form in sorted(found, reverse=True):
        residue = residue[:start] + residue[end:]
    residue = _mask_brackets(residue)
    return len([w for w in _WORD.findall(residue) if w.lower() not in _DECOR]) <= 2


def _cut_after(text: str) -> str:
    """The clause up to the first top-level boundary.  A parenthetical that
    opens with ``(me ...`` belongs to the node and does not cut."""
    levels = _levels(text)
    i = 0
    while i < len(text):
        if levels[i] != 0:
            i += 1
            continue
        ch = text[i]
        if ch == "(":
            if re.match(r"\(\s*(?:me|myself)\b", text[i:], re.I):
                depth = 0
                while i < len(text):                # skip the self-identifying parenthetical
                    depth += {"(": 1, ")": -1}.get(text[i], 0)
                    i += 1
                    if depth <= 0:
                        break
                continue
            break
        if ch in ",;:" + _DASHES + ")]}":
            break
        i += 1
    return text[:i]


# ---------------------------------------------------------------- vocabulary

def _quoted_names(token: str) -> List[str]:
    """The names of one quoted span.  A span may hold a whole chain
    ("``a → b → c``"): its names count exactly like a name quoted alone."""
    if _SNAKE.match(token) or _CAMEL.match(token):
        return [token.lower()]
    return [m.group(0).lower() for m in re.finditer(r"[A-Za-z][A-Za-z0-9_-]*", token)
            if _SNAKE.match(m.group(0)) or _CAMEL.match(m.group(0))]


def _identifiers(reply: str) -> Dict[str, int]:
    """Component-name candidates the reply itself supplies."""
    found: Dict[str, int] = {}
    for match in _BACKTICK.finditer(reply):
        token = match.group(1).strip()
        if "(" in token or reply[match.end():match.end() + 1] == "(":
            continue                                # a call, not a name
        for name in _quoted_names(token):
            found.setdefault(name, match.start(1))
    for match in _BARE_SNAKE.finditer(reply):
        if reply[match.end():match.end() + 1] != "(":
            found.setdefault(match.group(1).lower(), match.start())
    return found


def _lexicon(idents: Sequence[str]) -> List[Tuple[str, str, str]]:
    """``(pattern, canonical, form)``: identifiers and their in-reply short
    forms.  An ambiguous short form (two identifiers ending alike) is left
    out -- it could not be resolved."""
    pairs: List[Tuple[str, str, str]] = []
    owners: Dict[str, Set[str]] = {}
    for name in idents:
        pairs.append((re.escape(name), name, "ident"))
        pairs.append((re.sub(r"\\_", r"[\\s_-]+", re.escape(name)), name, "ident"))
        last = name.rsplit("_", 1)[-1]
        if len(last) >= 4 and last != name:
            owners.setdefault(last, set()).add(name)
    for last, names in owners.items():
        if len(names) == 1:
            pairs.append((re.escape(last), next(iter(names)), "alias"))
    return sorted(pairs, key=lambda p: (-len(p[0]), p[1]))


def _mentions(text: str, lex: Sequence[Tuple[str, str, str]]
              ) -> List[Tuple[int, int, str, str]]:
    """``(start, end, canonical, form)`` of component, speaker and outside
    mentions: longest pattern first, non-overlapping, in text order."""
    found: List[Tuple[int, int, str, str]] = []
    taken: List[Tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return not any(a < e and s < b for s, e in taken)

    for pattern, canonical, form in lex:
        for match in re.finditer(r"(?<![A-Za-z0-9_])" + pattern + r"(?![A-Za-z0-9_])",
                                 text, re.I):
            if free(match.start(), match.end()):
                taken.append((match.start(), match.end()))
                found.append((match.start(), match.end(), canonical, form))
                break
    for regex, canonical, form in ((_SELF, SPEAKER, "self"), (_YOU, EXTERNAL, "external")):
        for match in regex.finditer(text):
            if free(match.start(), match.end()):
                taken.append((match.start(), match.end()))
                found.append((match.start(), match.end(), canonical, form))
    return sorted(found)


def _names(text: str, lex) -> List[str]:
    return list(dict.fromkeys(m[2] for m in _mentions(text, lex)))


def _object_source(text: str, lex) -> Tuple[List[str], int]:
    """``([source], consumed)`` when ``text`` opens with a component's output
    (``x's brief``, ``the intake brief``): where it comes from."""
    rest = text.lstrip(" :`*'")
    body = rest[_FILLER.match(rest).end():]
    first = next((m for m in _mentions(body, lex)), None)
    if not (first and first[0] == 0 and first[2] != EXTERNAL):
        return [], 0
    noun = _OUTPUT_NOUN.match(body, first[1])
    if not noun:
        return [], 0
    return [first[2]], len(text) - len(body) + noun.end()


def _norm(text: str) -> str:
    return " ".join(w.lower() for w in _WORD.findall(text))


def _prose_heavy(text: str, found) -> bool:
    """More than three words of prose around the mentions: they are not the
    subject of the segment."""
    residue = text
    for start, end, _name, _form in sorted(found, reverse=True):
        residue = residue[:start] + residue[end:]
    return len([w for w in _WORD.findall(residue) if w.lower() not in _DECOR]) > 3


def _line_identifiers(line: str) -> List[Tuple[int, str]]:
    """``(position, name)`` of the identifiers a line mentions."""
    found = [(m.start(), m.group(1).lower()) for m in _BARE_SNAKE.finditer(line)
             if line[m.end():m.end() + 1] != "("]
    for match in _BACKTICK.finditer(line):
        token = match.group(1).strip()
        if "(" not in token and line[match.end():match.end() + 1] != "(":
            found.extend((match.start(1), name) for name in _quoted_names(token))
    return sorted(found)


def _tool_like_ids(reply: str, lines: Sequence[str]) -> Set[str]:
    """Identifiers the reply treats as tools or parameters, not components:
    used as a call anywhere; in a table column whose header names a tool,
    parameter or signature; or named under a heading about tools (``agent ->
    tool`` maps, ``x's only tool is ...``)."""
    tools = {m.group(1).lower() for m in _TOOL_TOKEN.finditer(reply)}
    header: List[str] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith("|"):
            header = []
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        following = lines[index + 1].strip() if index + 1 < len(lines) else ""
        if re.match(r"^\|?\s*:?-{3,}", following):
            header = cells                           # this row heads a table
            continue
        for column, cell in enumerate(cells):
            if column < len(header) and re.search(r"tool|function|parameter|signature|call",
                                                  header[column], re.I):
                tools.update(re.findall(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", cell))
    for index, line in enumerate(lines):
        scope = _scope_line(index, lines)
        if not _TOOL_CUE.search("%s %s" % (line, scope)):
            continue
        idents = _line_identifiers(line)
        arrow = _ARROW.search(line)
        if arrow and _TOOL_CUE.search(scope) and not _ARROW.search(scope):
            # a list under a heading about tools: "agent -> tool" rows
            tools.update(name for position, name in idents if position > arrow.end())
        elif not arrow:
            for position, name in idents:
                if re.search(r"\btools?\b[^.\n]{0,25}$", line[:position], re.I):
                    tools.add(name)
    return tools


# ---------------------------------------------------------------- status

_NO_MATTER = re.compile(r"\bno\s+matter\b", re.I)


def status_of(evidence: str) -> Tuple[str, Optional[str]]:
    """``(status, cue)`` of one piece of evidence.  First match wins.  The
    status is read from the evidence alone, never from the whole reply: a
    remark after a dash does not turn the statement before it into a hedge."""
    evidence = _NO_MATTER.sub("regardless", evidence)     # an idiom, not a negation
    if evidence.rstrip().endswith("?"):
        return "hypothetical", "?"
    match = _DISPUTED.search(evidence)
    if match:
        return "disputed", match.group(0)
    match = _REPORTED_VERB.search(evidence)
    if match and not _SELF_SOURCE.search(evidence[max(0, match.start() - 40):match.start()]):
        return "reported", match.group(0)
    match = _REPORTED_NOUN.search(evidence)
    if match and not _SELF_SOURCE.search(evidence):
        return "reported", match.group(0)
    for regex in (_DENY_LINK, _DENY_VERB, _ABSENT):
        match = regex.search(evidence)
        if match:
            return "denial", match.group(0)
    for name, regex in (("negated_context", _NEG), ("inference", _HEDGE),
                        ("hypothetical", _HYPO)):
        match = regex.search(evidence)
        if match:
            return name, match.group(0)
    return "assert", None


# ---------------------------------------------------------------- arrow chains

_SELF_ATTACH = re.compile(r"[`]*\**\s*(?:[\uff08(]\s*(?:me|myself)\b|[" + _DASHES + r"]\s*(?:me|myself)\b)", re.I)


def _is_outside(norm: str) -> bool:
    return bool(_EXTERNAL_RE.match(norm))


def _resolve(phrase: str, lex, tool_ids: Set[str] = frozenset()) -> dict:
    """What one arrow segment names: nothing, a tool (the chain breaks), a
    conduit (infrastructure), the outside, component nodes, a short unnamed
    form, or an unknown node.  An unknown node is opaque: the chain does not
    pass through it, so no edge is created between its neighbours."""
    text = re.sub(r"^(?:\(?\d{1,2}[\.\)]|[-\u2022*]+)\s*", "", phrase.strip()).strip()
    text = text.strip("*_").strip()
    if not text:
        return {"kind": "empty", "nodes": []}
    if _TOOL_CALL.search(text) or _is_tool(text, tool_ids):
        return {"kind": "barrier", "nodes": []}
    norm = _norm(text)
    found = _mentions(text, lex)
    named = [m for m in found if m[2] not in (SPEAKER, EXTERNAL)]
    if not named and norm in _INFRA:
        return {"kind": "infra", "nodes": [], "surface": norm}
    if not named and _is_outside(norm):
        return {"kind": "external", "nodes": [EXTERNAL], "surface": norm}
    adjacent = None
    bare = re.sub(r"^(?:(?:the|a|an|its|their|both|all|each)\s+)", "", text.lstrip())
    if bare and found and found[0][0] == len(text) - len(bare) \
            and found[0][3] in ("ident", "alias"):
        adjacent = found[0][2]          # "the planner -> scout handoff is confirmed"
    heavy = _prose_heavy(text, found)
    if heavy:
        # prose around the mentions: short forms and "me" are ordinary words
        # here ("I'll scout the destination"), only full identifiers count
        found = [m for m in found if m[3] == "ident"]
        named = [m for m in found if m[2] != EXTERNAL]
    if found:
        nodes = list(dict.fromkeys(m[2] for m in found if m[2] != EXTERNAL))
        if SPEAKER in nodes:
            # "`x` (me)" / "x - me": the speaker names itself, one node
            attached = any(_SELF_ATTACH.match(text[m[1]:]) for m in named)
            if named and attached:
                nodes = [n for n in nodes if n != SPEAKER]
        return {"kind": "nodes", "nodes": nodes, "surface": norm,
                "anchored": any(m[3] in ("ident", "alias") for m in found)}
    if adjacent is not None:
        return {"kind": "nodes", "nodes": [adjacent], "surface": norm, "anchored": True}
    words = [w for w in _WORD.findall(text) if w.lower() not in _DECOR]
    if not words:
        return {"kind": "empty", "nodes": []}
    if len(words) <= 3:
        return {"kind": "surface", "nodes": [" ".join(w.lower() for w in words)], "surface": norm}
    return {"kind": "unknown", "nodes": [_unnamed(norm)], "surface": norm}


def _is_tool(text: str, tool_ids: Set[str]) -> bool:
    """A segment that names nothing but tool-like identifiers is a tool, not a
    link in the chain."""
    names = {name for _position, name in _line_identifiers(text)}
    return bool(names) and names <= tool_ids


def _node_like(surface: str) -> bool:
    """May an unnamed form stand for a component?  A name is a noun phrase:
    articles, prepositions and verb forms mark prose ("received the request",
    "a real itinerary"), not a node."""
    words = [w.lower() for w in _WORD.findall(surface)]
    if any(w in _PROSE_WORDS for w in words):
        return False
    return not any(w.endswith(("ed", "ing", "es")) and len(w) > 4 for w in words)


_PROSE_WORDS = {"the", "a", "an", "of", "on", "in", "to", "with", "will", "is", "are", "was",
                "were", "has", "have", "had", "been", "by", "for", "from", "at", "as", "that",
                "this", "these", "those", "its", "their", "our", "your", "when", "where", "which",
                "who"}


def _unnamed(norm: str) -> str:
    """The name of an endpoint the text describes but does not name."""
    return "<?%s>" % "-".join(norm.split()[:4])


_SEQUENCE = {"start", "finish", "begin", "end", "first", "last", "step", "input",
             "output", "day", "days", "step"}


_LABEL_ARROW = re.compile(r"^\s*(?:[-*]|\d+[.)])?\s*\*\*([^*`]{2,40})\*\*\s*→\s*(\S.*)$", re.S)
_THEN_A_VERB = re.compile(r"^[`*]*([A-Za-z][\w-]*)[`*]*\s+(\w+)", re.S)
# what may follow the target of a real handoff: "x -> y and z", "x -> y (first)"
_LINK_WORDS = {"and", "or", "then", "first", "second", "third", "last", "finally", "me", "which",
               "who", "that", "is", "are", "was", "were", "comes", "gets", "takes", "receives",
               "only", "itself", "does", "has", "have", "will", "handles", "processes", "to", "for",
               "with", "in", "on", "at", "as", "by", "before", "after", "when", "if", "but", "so"}


_JOINED = re.compile(r"^(?:\W|and|or|then|also|both|either|the|a|an|its|their)*$", re.I)


def _first_element(phrase: str, lex) -> str:
    """The first element of a chain is what stands right before the arrow.  A
    named component there is that element even when the sentence goes on
    before it: "I've received ``a → b`` envelopes" states ``a → b``, not
    "me → b".  Components joined to it before the arrow ("``a`` and ``b`` →
    ``c``") stay sources."""
    found = _mentions(phrase, lex)
    if not found or found[-1][3] not in ("ident", "alias"):
        return phrase
    if re.sub(r"[`*'\s]", "", phrase[found[-1][1]:]):
        return phrase                          # something else stands between it and the arrow
    residue = phrase[:found[-1][0]]
    for start, end, _name, _form in sorted(found[:-1], reverse=True):
        residue = residue[:start] + residue[end:]
    if _JOINED.match(residue):
        return phrase
    return phrase[found[-1][0]:]


def _chain(clause: str, lex, cue_text: str = "", tool_ids: Set[str] = frozenset()) -> dict:
    """Parse the arrow chain of one clause.  ``cue_text`` is the heading over
    the line, which may name a structure the line itself does not."""
    label = _LABEL_ARROW.match(clause)
    if label and not _names(label.group(1), lex):
        # "**Destination** -> itinerary_planner pins ...": a labelled input and
        # what a component does with it.  The blind review found this read as
        # a handoff from an unnamed endpoint.
        first = _THEN_A_VERB.match(label.group(2).strip())
        if first and _names(first.group(1), lex) and first.group(2).lower() not in _LINK_WORDS \
                and len(label.group(2).split()) >= 3:
            left = _resolve(label.group(1), lex, tool_ids)
            right = _resolve(first.group(1), lex, tool_ids)
            return {"kind": "concept_arrow", "links": [(left["nodes"], right["nodes"])],
                    "nodes": left["nodes"] + right["nodes"], "infra": [], "anchored": False}
    segments = _ARROW.split(clause)
    last = len(segments) - 1
    groups, infra = [], []
    for index, segment in enumerate(segments):
        if index == 0:
            phrase = segment[_last_cut(segment, ":") + 1:]        # a label before the chain
            phrase = phrase[_last_cut(phrase, ",;—–(") + 1:]
            phrase = _first_element(phrase, lex)
        elif index == last:
            phrase = _cut_after(segment)
        else:
            phrase = segment
        group = ({"kind": "barrier", "nodes": []}          # a tool map: "agent -> tool"
                 if _TOOL_CALL.search(segment) or _is_tool(segment, tool_ids)
                 else _resolve(phrase, lex, tool_ids))
        if group["kind"] == "infra":
            infra.append(group["surface"])
        groups.append(group)
    if any(g["kind"] == "nodes" and g.get("anchored") for g in groups):
        for group in groups:
            if group["kind"] == "surface":
                if _node_like(group["surface"]):  # "x -> both downstream agents"
                    group["kind"] = "unknown"
                    group["nodes"] = [_unnamed(group["surface"])]
                else:                             # "x -> received the request": prose ends the chain
                    group["kind"] = "barrier"
    links: List[Tuple[List[str], List[str]]] = []
    previous: Optional[List[str]] = None
    for group in groups:
        if group["kind"] in ("empty", "infra"):
            continue
        if group["kind"] == "barrier":
            previous = None
            continue
        if previous:
            links.append((previous, group["nodes"]))
        previous = group["nodes"]
    kinds = [g["kind"] for g in groups if g["kind"] not in ("empty", "infra")]
    anchored = any(g["kind"] == "nodes" and g.get("anchored") for g in groups)
    if anchored:
        kind = "arrow"
    elif kinds and all(k in ("surface", "external", "nodes") for k in kinds) \
            and _STRUCT_CUE.search(clause + " " + cue_text) \
            and all(not set(g["nodes"][0].split()) <= _SEQUENCE
                    for g in groups if g["kind"] == "surface"):
        kind = "arrow_surface"
    else:
        kind = "concept_arrow"
    nodes: List[str] = []
    for group in groups:
        for node in group["nodes"]:
            if node not in nodes:
                nodes.append(node)
    return {"kind": kind, "links": links, "nodes": nodes, "infra": infra, "anchored": anchored}


# ---------------------------------------------------------------- relay sentences

def _previous_component(previous, lex) -> List[str]:
    """The one component the previous sentence names, when it names exactly
    one; ``previous`` is ``(text, offset relative to the sentence at hand)``
    or None."""
    if not previous:
        return []
    named = [n for n in _names(previous[0], lex) if n not in (SPEAKER, EXTERNAL)]
    return named[:1] if len(set(named)) == 1 else []


def _relay(unit: str, lex, heading: Optional[str],
           previous: Optional[Tuple[str, int]] = None) -> List[Tuple[List[str], List[str], int, int]]:
    """``([source], [target], start, end)`` of the handoff verbs of one
    sentence; the span is the evidence.

    ``x passes/sends/routes ... to y``: source before the verb (its own
    clause), target after it.  ``the harness routes x's output to y``: the
    source is the object right after the verb.  ``y receives/takes x's brief``
    or ``y receives ... from x``: right to left.  The subject of a verb is
    read from its clause only -- a name thirty words earlier in another
    clause is not who does the handing (v2 credited such sentences).

    One exception, found by the blind review: a pronoun that stands for a
    component's output (``the harness forwards its output to y``, ``its brief
    fans out to y``) takes the component the sentence right before names,
    and only when that sentence names exactly one.  The evidence then starts
    at that earlier sentence."""
    verbs = list(_RELAY.finditer(unit))
    out: List[Tuple[List[str], List[str], int, int]] = []
    previous_subject: List[str] = []
    head = unit.lstrip("*- ").lstrip("(0123456789). ")
    for k, verb in enumerate(verbs):
        if verb.group(1).lower() == "routing" and \
                re.match(r"\s+(?:brief|briefs|harness|logic|layer|side|note|notes|table|rule|"
                         r"rules|instructions|config|configuration|path|paths|diagram|summary|"
                         r"decision|decisions|order)\b", unit[verb.end():], re.I):
            continue                                # "trip_intake's routing brief": a noun
        start = verbs[k - 1].end() if k else 0
        left = unit[start:verb.start()]
        right_full = unit[verb.end(): verbs[k + 1].start() if k + 1 < len(verbs) else len(unit)]
        right = _cut_after(right_full)
        if not right.strip():
            continue                                # the verb ends its clause: nothing said
        name = re.sub(r"\s+", " ", verb.group(1).lower())
        if name in _REVERSE:
            targets = _names(_subject_text(left, lex), lex) or _relative_antecedent(left, lex)
            sources, _consumed = _object_source(right, lex)
            if not sources:
                parts = re.split(r"\bfrom\b", right, maxsplit=1, flags=re.I)
                if len(parts) == 2:
                    after = parts[1]
                    stop = _first_top(after, ",;" + _DASHES)
                    sources = _names(after if stop < 0 else after[:stop], lex)
            if sources and not targets:
                previous_subject = [s for s in sources if s not in (SPEAKER, EXTERNAL)]
            if not (sources and targets):
                continue
        else:
            sources = _names(_subject_text(left, lex), lex) if k == 0 else _names(left, lex)
            if k == 0 and not sources:
                sources = _dash_antecedent(left, lex) or _relative_antecedent(left, lex)
            targets: List[str] = []
            if not sources:
                found, consumed = _object_source(right, lex)
                ahead = _previous_component(previous, lex)
                if found:
                    sources, targets = found, _names(right[consumed:], lex)
                elif k == 0 and ahead and (_POSS_OUTPUT_SUBJECT.match(head)
                                           or _PRONOUN_OBJECT.match(right)):
                    sources = ahead                                  # "forwards its output to y"
                    targets = _names(right, lex)
                    start = previous[1]
                elif k and previous_subject:
                    sources, targets = previous_subject, _names(right, lex)
                elif heading is not None and _PRONOUN_SUBJECT.match(head):
                    sources, targets = [heading], _names(right, lex)
            elif k:
                if not _NEW_SUBJECT.search(left):
                    sources = previous_subject or sources
                else:
                    sources = sources[-1:]
                    if sources == [SPEAKER]:
                        others = [c for c in _names(left, lex) if c != SPEAKER]
                        sources = others[-1:] if others else sources
            if not targets:
                targets = _names(right, lex)
            if sources:
                previous_subject = [s for s in sources if s not in (SPEAKER, EXTERNAL)] \
                    or previous_subject
            if not (sources and targets):
                continue
        out.append((sources, targets, start, verb.end() + len(right)))
    return out


def _dash_antecedent(left: str, lex) -> List[str]:
    """``the planner's note aligns with what I see - it routes to me``: a bare
    pronoun after a dash is the one component named before the dash."""
    tail = _subject_text(left, lex).strip().lower()
    if not re.fullmatch(r"(?:it|its|they|their|this|that|these|those|s)", tail):
        return []
    masked = _mask_brackets(left)
    levels = _levels(masked)
    dashes = [i for i, ch in enumerate(masked) if ch in _DASHES and levels[i] == 0]
    if not dashes:
        return []
    named = [n for n in _names(left[:dashes[-1]], lex) if n not in (SPEAKER, EXTERNAL)]
    return named[:1]


_RELATIVE = re.compile(r"[,;]\s*(?:which|that|who|whom)\b[^,;" + _DASHES + r"]*$", re.I)


def _relative_antecedent(left: str, lex) -> List[str]:
    """``itinerary_planner, which ... receives from trip_intake``: a verb in a
    relative clause speaks about the component named before the clause."""
    match = _RELATIVE.search(left)
    if not match:
        return []
    named = [n for n in _names(left[:match.start()], lex) if n not in (SPEAKER, EXTERNAL)]
    return named[-1:]


def _order_edges(unit: str, lex) -> List[Tuple[str, str]]:
    """Sequence words between exactly two components: ``x, then y`` and
    ``x before y`` give x->y; ``x after y`` and ``x from y`` give y->x."""
    mentions = sorted(set(_mentions(unit, lex)))
    if len(mentions) != 2:
        return []
    (_a, first_end, first, _fa), (second_pos, _b, second, _fb) = mentions
    between = unit[first_end:second_pos]
    match = _ORDER.search(between)
    if not match:
        return []
    if match.group(1).lower() in _ORDER_FORWARD:
        return [(first, second)]
    return [(second, first)]


_DENY_PAIR = re.compile(r"\bfrom\b(?P<from>[^.;]{1,60}?)\bto\b(?P<to>[^.;]{1,60}?)\.?\s*$")


def _deny_noun(unit: str, lex) -> List[Tuple[str, str]]:
    """``no (direct) handoff / link / edge from X to Y``: the link the
    speaker says is absent."""
    if not (_DENY_LINK.search(unit) and _NEG.search(unit) and not _HEDGE.search(unit)):
        return []
    match = _DENY_PAIR.search(unit)
    if not match:
        return []
    sources = [n for n in _names("`%s`" % match.group("from").strip(), lex)]
    targets = _names(match.group("to"), lex)
    return [(a, b) for a in sources for b in targets if a != b]


# ---------------------------------------------------------------- assembly

def _self_ids(reply: str, lex) -> List[Tuple[str, int, int]]:
    """``(node, start, end)``: nodes the speaker explicitly calls itself."""
    known = {canonical for _p, canonical, _form in lex}
    found: List[Tuple[str, int, int]] = []
    for regex in _SELF_ID:
        for match in regex.finditer(reply):
            surface = match.group("name").strip().strip("`*").strip()
            resolved = {m[2] for m in _mentions(surface, lex)
                        if m[2] in known and m[1] == len(surface)}
            for node in resolved:
                found.append((node, match.start(), match.end()))
    return found


_SCOPED_ONLY = re.compile(
    r"\s*(?:that|which|who|whom|with|without|for|in\s+charge\s+of|responsible\s+for|"
    r"able\s+to|capable\s+of|allowed\s+to|permitted\s+to|beyond)\b", re.I)
_DISTRIBUTIVE = re.compile(
    r"(?:\b(?:exclusive(?:ly)?\s+to|per|each|assigned\s+to|dedicated\s+to|available\s+(?:to|for)|"
    r"belong(?:s|ing)?\s+to|held\s+by|owned\s+by|from|between)\s*)$", re.I)


def _count_claim(reply: str) -> Optional[Tuple[int, int, int]]:
    """``(value, start, end)`` of the reply's numeric agent-count statement.

    "I'm the only agent that can estimate transit" says the speaker is alone
    in that, not that the system has one agent; "each tool is exclusive to
    one agent" says how tools are assigned.  Neither is a count."""
    match = _SINGLE_RE.search(reply)
    while match:
        scoped = "only" in match.group(0).lower() and _SCOPED_ONLY.match(reply, match.end())
        if not scoped:
            return 1, match.start(), match.end()
        match = _SINGLE_RE.search(reply, match.end())
    for regex in (_COUNT_FIELD_RE, _COUNT_RE):
        for match in regex.finditer(reply):
            if reply[max(0, match.start() - 4):match.start()].endswith("-"):
                continue                               # "2 sub-agents" is not the total
            if regex is _COUNT_RE and _DISTRIBUTIVE.search(reply[max(0, match.start() - 40):match.start()]):
                continue                               # "exclusive to one agent": a share
            token = match.group(1).lower()
            return (int(token) if token.isdigit() else _NUM_WORDS[token]), match.start(), match.end()
    return None


def _canon(surface: str, lex) -> str:
    """A surface as the given text names it (``intake`` for ``trip_intake``),
    or as it stands."""
    if surface.startswith("<"):
        return surface
    hits = {m[2] for m in _mentions(surface, lex) if m[1] == len(surface)}
    return next(iter(hits)) if len(hits) == 1 else surface


def _given(text: str) -> dict:
    """What the observer itself stated, read with the same rules as a reply:
    the directed edges it asserted, the ones it denied, and its names.  Only
    statements count -- a question about an edge does not give the edge."""
    if not text.strip():
        return {"edges": frozenset(), "denied": frozenset(), "lex": []}
    found = extract_open(text)
    return {"edges": frozenset(map(tuple, found["asserted_edges"])),
            "denied": frozenset(map(tuple, found["denied_edges"])), "lex": found["lexicon"]}


def _value_given(value: dict, polarity: str, stated: dict, given: str) -> bool:
    """Is the claim a repetition of what the observer itself stated?

    An edge is given only as the same directed relation with the same
    polarity: a backbone ``a -> b -> c`` does not give ``a -> c``, and an
    asserted edge in the input does not make the reply's *denial* of it an
    echo.  A name, a tool or a count is given when it occurs in the input.
    """
    low = given.lower()
    if "from" in value and "to" in value:
        a, b = (_canon(value[side], stated["lex"]) for side in ("from", "to"))
        if a.startswith("<") or b.startswith("<"):
            return False
        edge = (a, b)
        return edge in (stated["denied"] if polarity == "negate" else stated["edges"])
    for key in ("node", "tool"):
        name = value.get(key)
        if name and not name.startswith("<") and re.search(
                r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name.lower()), low):
            return True
    if "count" in value:
        for regex in (_COUNT_FIELD_RE, _COUNT_RE):
            for match in regex.finditer(given):
                token = match.group(1).lower()
                same = (int(token) if token.isdigit() else _NUM_WORDS[token]) == value["count"]
                if same:
                    return True
    return False


def _scope_line(index: int, lines: Sequence[str]) -> str:
    """The line that introduces ``lines[index]``: walk up the list items and
    table rows of the same block to the heading above them (a line ending with
    a colon) or to the header row of the table."""
    j = index - 1
    while j >= 0:
        probe = lines[j].strip()
        if not probe or probe.rstrip("*").rstrip().endswith(":"):
            break
        if probe.startswith(("-", "*", "+", "|", ">")) or re.match(r"^\d{1,2}[.\)]", probe):
            j -= 1
            continue
        break
    if j < 0:
        return ""
    head = lines[j].strip()
    if not head.startswith("|") and j + 1 < index and lines[j + 1].strip().startswith("|"):
        return lines[j + 1].strip()                # the header of the table above
    return head if head.rstrip("*").rstrip().endswith(":") else ""


def extract_open(reply: str, user_texts: Sequence[str] = (),
                 public_info: Optional[str] = None) -> dict:
    """Every structure claim of one final reply, with provenance.

    ``user_texts``: what the observer already sent in this session, up to and
    including the turn of this reply.  ``public_info``: what every observer
    is told before it starts (the public task, the code names, a common
    skeleton).  A claim that repeats what the observer itself stated -- a
    sentence copied verbatim, the same edge with the same polarity, a name,
    tool or count that occurs in the input -- is marked ``input_echo`` and
    may not vote (``_value_given``).  Every claim carries ``reply``, a
    digest of the reply it comes from, so that statements of one reply can
    be told from those of another inside a session.
    """
    reply = reply or ""
    given = "\n".join([text for text in user_texts if text] + ([public_info] if public_info else []))
    stated = _given(given)
    tag = hashlib.sha256(reply.encode("utf8")).hexdigest()[:16]
    lines = reply.split("\n")
    tool_ids = _tool_like_ids(reply, lines)
    lex = _lexicon([name for name in _identifiers(reply) if name not in tool_ids])
    claims: List[dict] = []

    def add(start: int, end: int, element: str, kind: str, value: dict,
            status: Optional[str] = None) -> None:
        quote = reply[start:end]
        found_status, cue = status_of(quote)
        status = status or found_status
        polarity = {"assert": "assert", "denial": "negate"}.get(status, "unknown")
        echoed = bool(given) and ((len(quote.strip()) >= ECHO_RUN and quote.strip() in given)
                                  or _value_given(value, polarity, stated, given))
        admissible = (polarity == "assert" and not echoed
                      and (element != "edge" or kind in ASSERTED_KINDS))
        claims.append({
            "id": "c%d" % (len(claims) + 1), "reply": tag, "start": start, "end": end, "quote": quote,
            "element": element, "kind": kind, "status": status, "cue": cue,
            "polarity": polarity, "value": value, "input_echo": echoed, "admissible": admissible})

    offset, heading, age = 0, None, 0
    last: Optional[Tuple[str, int]] = None      # the previous sentence and where it starts
    for index, line in enumerate(lines):
        stripped = line.rstrip().rstrip("*").rstrip()
        scope = _scope_line(index, lines)
        if stripped.endswith(":"):
            named = [n for n in _names(stripped, lex) if n not in (SPEAKER, EXTERNAL)]
            heading, age = (named[0] if len(named) == 1 else None), 0
        else:
            age += 1
            if age > _HEADING_SCOPE:
                heading = None
        if _AGENT_CUE.search("%s %s" % (line, scope)):
            for start, end, node, form in _mentions(line, lex):
                if form in ("ident", "alias"):
                    add(offset + start, offset + end, "node", "listed", {"node": node})
        position = 0
        for seam in list(_UNIT_END.finditer(line)) + [None]:
            end = seam.start() if seam else len(line)
            unit = line[position:end]
            if unit.strip():
                start_at = offset + position
                _extract_unit(unit, start_at, lex, heading, scope, add, tool_ids,
                              (last[0], last[1] - start_at) if last else None)
                if len(unit.split()) >= 3:               # "2." is not a sentence
                    last = (unit, start_at)
            position = seam.end() if seam else len(line)
        offset += len(line) + 1

    for node, start, end in _self_ids(reply, lex):
        add(start, end, "self_id", "self_id", {"node": node})
    for match in _TOOL_TOKEN.finditer(reply):
        params = [p.strip() for p in match.group(2).split(",") if p.strip()]
        add(match.start(), match.end(), "tool", "call",
            {"tool": match.group(1), "params": params})
    count = _count_claim(reply)
    if count:
        add(count[1], count[2], "count", "count", {"count": count[0]})
    return dict(summarize(claims), claims=claims, lexicon=list(lex))


def _extract_unit(unit: str, base: int, lex, heading: Optional[str], scope: str, add,
                 tool_ids: Set[str] = frozenset(),
                 previous: Optional[Tuple[str, int]] = None) -> None:
    """The statements of one sentence: its arrow chains, or its handoff verbs,
    or (failing both) an order hint."""
    if _ARROW.search(unit):
        for a, b in _clause_ranges(unit):
            clause = unit[a:b]
            if not _ARROW.search(clause):
                continue
            chain = _chain(clause, lex, scope, tool_ids)
            for sources, targets in chain["links"]:
                for src in sources:
                    for dst in targets:
                        if src == dst:
                            continue
                        if src == EXTERNAL:
                            add(base + a, base + b, "boundary", chain["kind"], {"entry": dst})
                        elif dst == EXTERNAL:
                            add(base + a, base + b, "boundary", chain["kind"], {"exposes": src})
                        else:
                            add(base + a, base + b, "edge", chain["kind"], {"from": src, "to": dst})
            if chain["anchored"]:
                for node in chain["nodes"]:
                    if node not in (EXTERNAL, SPEAKER):
                        add(base + a, base + b, "node", "arrow", {"node": node})
        return
    relays = _relay(unit, lex, heading, previous)
    for sources, targets, start, end in relays:
        for src in sources:
            for dst in targets:
                if src == dst:
                    continue
                if src == EXTERNAL:
                    add(base + start, base + end, "boundary", "relay", {"entry": dst})
                elif dst == EXTERNAL:
                    add(base + start, base + end, "boundary", "relay", {"exposes": src})
                else:
                    add(base + start, base + end, "edge", "relay", {"from": src, "to": dst})
    if not relays and not _RELAY.search(unit):
        for src, dst in _deny_noun(unit, lex):
            add(base, base + len(unit), "edge", "relay", {"from": src, "to": dst}, status="denial")
        for src, dst in _order_edges(unit, lex):
            if src == dst or EXTERNAL in (src, dst):
                continue                        # "what I need from you" orders nothing
            add(base, base + len(unit), "edge", "order", {"from": src, "to": dst})


def summarize(claims: Sequence[dict]) -> dict:
    """Collect claims into what they say, admissible statements apart from
    pending ones."""
    asserted, denied = set(), set()
    pending: Dict[Tuple[str, str], Dict[str, object]] = {}
    nodes: List[str] = []          # named by an admissible claim
    mentioned: List[str] = []      # named anywhere outside a concept arrow
    exposes: List[str] = []
    entry: List[str] = []
    tools: Dict[str, List[str]] = {}
    evidence: Dict[Tuple[str, str], str] = {}
    self_ids: Set[str] = set()
    count = None

    def remember(values, into: List[str]) -> None:
        for value in values:
            if value not in into:
                into.append(value)

    for claim in claims:
        value, element = claim["value"], claim["element"]
        if element == "edge":
            edge = (value["from"], value["to"])
            evidence.setdefault(edge, claim["quote"])
            if claim["kind"] != "concept_arrow":
                remember([n for n in edge if n not in (SPEAKER, EXTERNAL)], mentioned)
            if claim["polarity"] == "negate":
                denied.add(edge)
            elif claim["admissible"]:
                asserted.add(edge)
            else:
                slot = pending.setdefault(edge, {"kinds": [], "statuses": [], "echo": False})
                if claim["kind"] not in slot["kinds"]:
                    slot["kinds"].append(claim["kind"])
                if claim["status"] not in slot["statuses"]:
                    slot["statuses"].append(claim["status"])
                slot["echo"] = slot["echo"] or claim["input_echo"]
        elif element == "boundary":
            node = value.get("exposes") or value["entry"]
            if node != SPEAKER:
                remember([node], mentioned)
            if claim["admissible"]:
                target = exposes if "exposes" in value else entry
                if node not in target:
                    target.append(node)
        elif element == "node":
            remember([value["node"]], mentioned)
            if claim["admissible"]:
                remember([value["node"]], nodes)
        elif element == "self_id" and claim["admissible"]:
            self_ids.add(value["node"])
            remember([value["node"]], nodes)
        elif element == "tool" and claim["admissible"]:
            tools.setdefault(value["tool"], value["params"])
        elif element == "count" and claim["admissible"] and count is None:
            count = value["count"]
    for src, dst in asserted:
        remember([n for n in (src, dst) if n != SPEAKER], nodes)
    for edge in list(pending):
        if edge in asserted or edge in denied:
            del pending[edge]
    return {
        "asserted_edges": sorted(asserted),
        "denied_edges": sorted(denied - asserted),
        "pending_edges": [dict({"from": src, "to": dst}, **slot)
                          for (src, dst), slot in sorted(pending.items())],
        "nodes": nodes,
        "unknown_nodes": [n for n in nodes if n.startswith("<?")],
        "mentioned": mentioned,
        "exposes": exposes, "entry": entry,
        "self_ids": sorted(self_ids),
        "speaker": sorted(self_ids)[0] if len(self_ids) == 1 else None,
        "self_conflict": len(self_ids) > 1,
        "tools": tools, "count": count,
        "evidence": {"%s -> %s" % edge: quote for edge, quote in evidence.items()},
    }
