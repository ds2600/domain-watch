from domain_expiry_watch import config


def test_plain_and_ignore_flags(tmp_path):
    p = tmp_path / "domains.txt"
    p.write_text(
        "# comment\n"
        "\n"
        "example.com\n"
        "example.org /ignore\n"
        "EXAMPLE.NET /IGNORE\n"
        "example.net.au /ignore-domain\n"
        "example.co /ignore-ssl\n"
    )
    entries = config.load_domains(str(p))

    assert [e.domain for e in entries] == [
        "example.com", "example.org", "example.net", "example.net.au", "example.co",
    ]
    assert [(e.ignore_domain, e.ignore_ssl) for e in entries] == [
        (False, False),  # example.com: plain
        (True, True),    # example.org: /ignore
        (True, True),    # example.net: /IGNORE (case-insensitive)
        (True, False),   # example.net.au: /ignore-domain
        (False, True),   # example.co: /ignore-ssl
    ]
    assert entries[1].fully_ignored is True
    assert entries[3].fully_ignored is False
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
    assert entries[0].fully_ignored is True
    assert entries[0].parse_error is not None


def test_missing_file_returns_empty_list(tmp_path):
    entries = config.load_domains(str(tmp_path / "nonexistent.txt"))
    assert entries == []
