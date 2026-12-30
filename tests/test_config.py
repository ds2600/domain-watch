from domain_expiry_watch import config


def test_plain_and_ignored_domains(tmp_path):
    p = tmp_path / "domains.txt"
    p.write_text(
        "# comment\n"
        "\n"
        "example.com\n"
        "example.org /ignore\n"
        "EXAMPLE.NET /IGNORE\n"
    )
    entries = config.load_domains(str(p))

    assert [e.domain for e in entries] == ["example.com", "example.org", "example.net"]
    assert [e.ignored for e in entries] == [False, True, True]
    assert all(e.parse_error is None for e in entries)


def test_blank_and_comment_lines_skipped(tmp_path):
    p = tmp_path / "domains.txt"
    p.write_text("# just a comment\n\n   \nexample.com\n")
    entries = config.load_domains(str(p))
    assert len(entries) == 1
    assert entries[0].domain == "example.com"


def test_unrecognized_trailing_token_is_parse_error(tmp_path):
    p = tmp_path / "domains.txt"
    p.write_text("example.com bogus-flag\n")
    entries = config.load_domains(str(p))
    assert len(entries) == 1
    assert entries[0].ignored is True
    assert entries[0].parse_error is not None


def test_missing_file_returns_empty_list(tmp_path):
    entries = config.load_domains(str(tmp_path / "nonexistent.txt"))
    assert entries == []
