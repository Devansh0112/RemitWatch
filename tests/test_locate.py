from remitwatch.extractor.locate import count_tokens, find_quote, label_for, label_lines, line_bounds

SRC = "HDR\n1  | 99213 | $150.00 | $0.00 | $0.00 | CO-45 450.00\nPAYER — X\n"


def test_label_lines_pads_and_keeps_text():
    assert label_lines("a\nb\n") == "L01  a\nL02  b\n"
    assert label_for(0, 3) == "L01"
    assert label_for(9, 120) == "L010"


def test_line_bounds_exclude_line_break():
    bounds = line_bounds(SRC)
    assert len(bounds) == 3
    assert SRC[bounds[0][0]:bounds[0][1]] == "HDR"
    assert SRC[bounds[2][0]:bounds[2][1]] == "PAYER — X"


def test_find_quote_whole_token():
    s = find_quote(SRC, "L02", "45", 1)
    assert s is not None and SRC[s.start:s.end] == "45" and SRC[s.start - 3:s.start] == "CO-"
    assert find_quote(SRC, "L02", "50", 1) is None  # only inside 150.00 and 450.00
    assert find_quote(SRC, "L02", "5.00", 1) is None


def test_count_tokens_joining_punctuation():
    assert count_tokens("1,50.00 and 50", "50") == [12]
    assert count_tokens("paid 67.00.", "67.00") == [5]


def test_find_quote_occurrence():
    first, second = find_quote(SRC, "L02", "$0.00", 1), find_quote(SRC, "L02", "$0.00", 2)
    assert first.start < second.start and second.verify(SRC)
    assert find_quote(SRC, "L02", "$0.00", 3) is None
    assert find_quote(SRC, "L02", "$0.00", 0) is None


def test_find_quote_bad_labels_and_whitespace():
    for label in ["L99", "13", "line 2", "L00", "", "L"]:
        assert find_quote(SRC, label, "99213", 1) is None
    assert find_quote(SRC, "L02", "", 1) is None
    assert find_quote("A  B\n", "L01", "A B", 1) is None


def test_find_quote_non_ascii_offsets():
    s = find_quote(SRC, "L03", "X", 1)
    assert s is not None and s.verify(SRC)


def test_find_quote_last_line_without_newline():
    src = "a\nCLM-0001"
    s = find_quote(src, "L02", "CLM-0001", 1)
    assert s.verify(src)


def test_occurrence_counted_either_way():
    # Live Opus run: the model counts occurrences both ways. Every candidate is the same
    # text, so either reading gives the same value; only the span's column differs.
    # CLM-0012: it counted the 45 inside 45.00, so CO-45 was its occurrence 2.
    src = "0000000101  0525 052525 11   1 85025   45.00   10.00  CO-45   35.00   10.00\n"
    s = find_quote(src, "L01", "45", 2)
    assert s is not None and src[s.start - 3:s.end] == "CO-45"
    # CLM-0003: it skipped the 0.00 inside 1,450.00, so the allowed 0.00 was occurrence 1.
    src = "0000000102  0211 021125 11   1 73721  1,450.00   0.00   0.00   0.00  CO-197  1,450.00   0.00\n"
    s = find_quote(src, "L01", "0.00", 1)
    assert s is not None and src[s.start - 3:s.start] == "   " and src[s.start - 8:s.start - 3] == "50.00"
    assert find_quote(src, "L01", "0.00", 5) is None
