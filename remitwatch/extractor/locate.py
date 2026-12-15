"""Line labels and finding a quoted value on a named line.

The model never counts characters. It names a line label (L01, L02, ...) and
copies the text it read. This module finds that text on that line, as a whole
token, and returns a Span with offsets into the original (unlabelled) source.
"""

from __future__ import annotations

import re

from remitwatch.extraction import Span

_LABEL = re.compile(r"^L(\d+)$")


def label_for(index: int, total: int) -> str:
    """Zero-based line index to a label such as L01."""
    width = max(2, len(str(total)))
    return f"L{index + 1:0{width}d}"


def _lines(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def label_lines(text: str) -> str:
    lines = _lines(text)
    return "".join(f"{label_for(i, len(lines))}  {line}" for i, line in enumerate(lines))


def line_bounds(text: str) -> list[tuple[int, int]]:
    """(start, end) of each line's content, excluding its line break."""
    bounds: list[tuple[int, int]] = []
    pos = 0
    for line in _lines(text):
        content = line.rstrip("\r\n")
        bounds.append((pos, pos + len(content)))
        pos += len(line)
    return bounds


def _joins(line: str, i: int, step: int) -> bool:
    """True if the character at i glues the match to a neighbouring token."""
    if not 0 <= i < len(line):
        return False
    ch = line[i]
    if ch.isalnum():
        return True
    if ch in ".,":
        nxt = i + step
        return 0 <= nxt < len(line) and line[nxt].isdigit()
    return False


def appearances(line_text: str, text: str) -> list[int]:
    """Start offsets (within the line) of every appearance of text, token or not.

    The model sometimes counts occurrences this way. The one picked must still
    be a whole token.
    """
    if not text:
        return []
    starts: list[int] = []
    i = line_text.find(text)
    while i != -1:
        starts.append(i)
        i = line_text.find(text, i + 1)
    return starts


def is_token(line_text: str, start: int, text: str) -> bool:
    return not _joins(line_text, start - 1, -1) and not _joins(line_text, start + len(text), 1)


def count_tokens(line_text: str, text: str) -> list[int]:
    """Start offsets (within the line) of whole-token matches of text."""
    if not text:
        return []
    starts: list[int] = []
    i = line_text.find(text)
    while i != -1:
        end = i + len(text)
        if not _joins(line_text, i - 1, -1) and not _joins(line_text, end, 1):
            starts.append(i)
        i = line_text.find(text, i + 1)
    return starts


def find_quote(source: str, line: str, text: str, occurrence: int) -> Span | None:
    """Find the occurrence-th match of text on the labelled line, as a whole token."""
    m = _LABEL.match(line or "")
    if m is None or not text or occurrence < 1:
        return None
    index = int(m.group(1)) - 1
    bounds = line_bounds(source)
    if not 0 <= index < len(bounds):
        return None
    start, end = bounds[index]
    line_text = source[start:end]
    # Models count occurrences two ways: among whole tokens only, or among every
    # appearance. Every candidate is the same text, so both give the same value;
    # only the span's column can differ. Try whole tokens first, then every appearance.
    tokens = count_tokens(line_text, text)
    if occurrence <= len(tokens):
        pos = tokens[occurrence - 1]
    else:
        every = appearances(line_text, text)
        if occurrence > len(every) or not is_token(line_text, every[occurrence - 1], text):
            return None
        pos = every[occurrence - 1]
    return Span(start=start + pos, end=start + pos + len(text), text=text)
