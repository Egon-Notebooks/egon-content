"""Demo journal generation and the journal entry formats, with the model mocked."""

from datetime import date
from unittest.mock import MagicMock, patch

from egon_content.demo import journal_generator as jg
from egon_content.demo.personas import PERSONAS_BY_SLUG
from egon_content.generators.journal_entry import format_logseq, format_obsidian

LENA = PERSONAS_BY_SLUG["lena-fischer"]
JAN = [date(2025, 1, 2), date(2025, 1, 5)]


def test_obsidian_entry_has_journal_frontmatter():
    name, content = format_obsidian(JAN[0], "One.\n\nTwo.", "4/5", "high", ["work", "calm"])
    assert name == "Journal — 2025-01-02.md"
    assert "type: journal" in content and "  - calm" in content and 'egon_version: "1"' in content
    assert content.rstrip().endswith("Two.")
    assert "tags: []" in format_obsidian(JAN[0], "x", "3/5", "low", [])[1]


def test_logseq_entry_uses_properties_and_bullets():
    name, content = format_logseq(JAN[0], "One.\n\nTwo.", "4/5", "high", ["work"])
    assert name == "2025_01_02.md"
    assert "mood:: 4/5" in content and "tags:: [[work]]" in content
    assert "- One.\n- Two." in content
    assert "tags::" not in format_logseq(JAN[0], "x", "3/5", "low", [])[1]


def test_parse_response_handles_fences_repairs_and_unknown_dates():
    raw = (
        "```json\n"
        '[{"date": "2025-01-05", "mood": "2/5", "energy": "low", "tags": ["rain"], "body": "B"},\n'
        ' {"date": "2025-01-02", "body": "A"},\n'
        ' {"date": "2025-02-30", "body": "not expected"},\n'
        ' {"date": "2025-01-03", "body": "not asked for"},]\n'
        "```"
    )
    entries = jg._parse_response(raw, JAN)
    assert [e.date for e in entries] == JAN
    assert entries[0].mood == "3/5" and entries[1].tags == ["rain"]


def test_generate_month_asks_for_each_planned_date():
    client = MagicMock()
    stream = client.messages.stream.return_value.__enter__.return_value
    dates = jg._select_entry_dates(2025, 1, LENA, jg._month_seed(LENA.slug, 2025, 1))
    body = ",".join(f'{{"date": "{d.isoformat()}", "body": "x"}}' for d in dates)
    stream.get_final_message.return_value.content = [MagicMock(text=f"[{body}]")]
    entries = jg.generate_month(client, LENA, 2025, 1)
    assert [e.date for e in entries] == dates
    prompt = client.messages.stream.call_args.kwargs["messages"][0]["content"]
    assert "January 2025" in prompt and dates[0].isoformat() in prompt


def test_months_cross_the_new_year_and_plans_match_generation():
    assert list(jg._months(date(2024, 11, 20), date(2025, 2, 1))) == [
        (2024, 11),
        (2024, 12),
        (2025, 1),
        (2025, 2),
    ]
    with patch.object(jg, "generate_month", return_value=[]) as month:
        jg.generate_persona_entries(MagicMock(), LENA, date(2024, 12, 1), date(2025, 1, 31))
    assert [c.args[2:4] for c in month.call_args_list] == [(2024, 12), (2025, 1)]
    planned = jg.plan_persona_entries(LENA, date(2025, 1, 1), date(2025, 1, 31))
    assert planned == jg._select_entry_dates(2025, 1, LENA, jg._month_seed(LENA.slug, 2025, 1))
