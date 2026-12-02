"""CLI paths not covered elsewhere: API errors, illustrations and the demo commands."""

from datetime import date
from unittest.mock import MagicMock, patch

import anthropic
import pytest
import typer
from openai import OpenAIError
from typer.testing import CliRunner

from egon_content import cli
from egon_content.cli import app
from egon_content.demo.journal_generator import EntryData

runner = CliRunner()


def _bare(exc_type):
    """An instance of an SDK error without building a full HTTP response."""
    return exc_type.__new__(exc_type)


@pytest.mark.parametrize(
    ("exc_type", "message"),
    [
        (anthropic.RateLimitError, "rate limit"),
        (anthropic.AuthenticationError, "Invalid API key"),
        (anthropic.APIConnectionError, "Could not reach"),
        (anthropic.APIError, "API request failed"),
    ],
)
def test_api_errors_become_a_message_and_exit_1(exc_type, message, capsys):
    with pytest.raises(typer.Exit) as info, cli._api_errors():
        raise _bare(exc_type)
    assert info.value.exit_code == 1
    assert message in capsys.readouterr().err


def test_unknown_persona_exits_for_every_demo_command():
    for command in ("demo-journals", "demo-health", "demo-portraits"):
        args = [command, "--persona", "nobody"] + (
            ["--app", "obsidian"] if command == "demo-journals" else []
        )
        result = runner.invoke(app, args)
        assert result.exit_code == 1, command
        assert "Unknown persona" in result.output


@pytest.mark.parametrize(
    ("app_name", "folder", "name"),
    [("obsidian", "obsidian", "Journal — 2025-"), ("logseq", "journals", "2025_")],
)
def test_demo_journals_dry_run_lists_files_per_app(tmp_path, app_name, folder, name):
    with patch.object(cli, "OUTPUT_ROOT", tmp_path):
        result = runner.invoke(
            app, ["demo-journals", "--app", app_name, "--persona", "lena-fischer", "--dry-run"]
        )
    assert result.exit_code == 0
    assert f"/{folder}/{name}" in result.output and "(new)" in result.output


def test_demo_journals_writes_entries_and_keeps_existing_ones(tmp_path, monkeypatch):
    entries = [EntryData(date(2025, 1, d), "3/5", "medium", ["work"], f"Day {d}.") for d in (1, 2)]
    out = tmp_path / "demo" / "lena-fischer" / "obsidian"
    out.mkdir(parents=True)
    (out / "Journal — 2025-01-01.md").write_text("Already written.")
    monkeypatch.setattr(cli, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(cli, "_get_client", MagicMock())
    monkeypatch.setattr(cli, "generate_persona_entries", MagicMock(return_value=entries))
    result = runner.invoke(app, ["demo-journals", "--app", "obsidian", "--persona", "lena-fischer"])
    assert result.exit_code == 0
    assert "1 entries written, 1 skipped" in result.output
    assert (out / "Journal — 2025-01-01.md").read_text() == "Already written."
    assert "Day 2." in (out / "Journal — 2025-01-02.md").read_text()


def test_demo_health_skips_personas_without_journals(tmp_path):
    with patch.object(cli, "OUTPUT_ROOT", tmp_path):
        result = runner.invoke(app, ["demo-health", "--persona", "lena-fischer"])
    assert result.exit_code == 0
    assert "no journal entries" in result.output


def test_illustrate_saves_and_reports_errors(tmp_path):
    out = tmp_path / "sketch.webp"
    with patch.object(cli, "generate_illustration") as generate:
        ok = runner.invoke(
            app, ["illustrate", "-d", "a lighthouse", "-o", str(out), "--transparent"]
        )
        generate.side_effect = EnvironmentError("OPENAI_API_KEY is not set.")
        missing_key = runner.invoke(app, ["illustrate", "-d", "a lighthouse", "-o", str(out)])
        generate.side_effect = OpenAIError("server error")
        failed = runner.invoke(app, ["illustrate", "-d", "a lighthouse", "-o", str(out)])
    assert ok.exit_code == 0 and "Illustration saved" in ok.output
    assert generate.call_args_list[0].kwargs["transparent"] is True
    assert missing_key.exit_code == 1 and "OPENAI_API_KEY" in missing_key.output
    assert failed.exit_code == 1 and "Image generation failed" in failed.output


def test_illustrate_default_path_is_slug_and_timestamp(tmp_path):
    with (
        patch.object(cli, "OUTPUT_ROOT", tmp_path),
        patch.object(cli, "generate_illustration") as generate,
    ):
        runner.invoke(app, ["illustrate", "-d", "Calm ocean, at dawn!"])
    path = generate.call_args.args[1]
    assert path.parent == tmp_path / "illustrations"
    assert path.name.startswith("calm-ocean-at-dawn_") and path.suffix == ".webp"


def test_article_is_saved_without_an_image_when_image_generation_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "OUTPUT_ROOT", tmp_path)
    client = MagicMock()
    client.messages.create.return_value.content = [MagicMock(text="Body.\nTAGS: sleep")]
    for error in (EnvironmentError("no key"), OpenAIError("down")):
        with patch.object(cli, "generate_image", side_effect=error):
            path = cli._generate_and_save(
                client, cli.App.obsidian, f"Topic {error}", with_image=True
            )
        assert path.exists()


def test_existing_article_is_kept_when_overwrite_is_declined(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "OUTPUT_ROOT", tmp_path)
    node = tmp_path / "obsidian" / "nodes" / "Sadness.md"
    node.parent.mkdir(parents=True)
    node.write_text("Mine.")
    with patch.object(cli.typer, "confirm", return_value=False):
        assert cli._generate_and_save(MagicMock(), cli.App.obsidian, "Sadness") is None
    assert node.read_text() == "Mine."


def test_install_questionnaires_leaves_existing_files(tmp_path):
    with patch.object(cli, "OUTPUT_ROOT", tmp_path):
        runner.invoke(app, ["install-questionnaires", "--app", "logseq"])
        result = runner.invoke(app, ["install-questionnaires", "--app", "logseq"])
    assert result.output.count("[exists]") == 6
