"""Exercise the actual preparation and all ten CLI dry-runs with networking denied."""

import json
import socket
from pathlib import Path
from unittest.mock import patch

from typer import echo
from typer.testing import CliRunner

from planning.cli import app
from planning.store import Store


def denied(*args: object, **kwargs: object) -> None:
    """Fail on credential, provider or network access during offline inspection."""
    raise AssertionError(
        "Offline readiness reached a credential, provider or network boundary"
    )


def inspect_all(runtime: Path) -> dict[str, object]:
    """Use the real corpus and portable knowledge; do not simulate decision accuracy."""
    cases = []
    runner = CliRunner()
    with (
        patch("planning.cli.create_model", side_effect=denied),
        patch("planning.config.AsyncOpenAI", side_effect=denied),
        patch("planning.config.dotenv_values", side_effect=denied),
        patch("planning.config.requests.get", side_effect=denied),
        patch.object(socket.socket, "connect", denied),
        patch("socket.create_connection", side_effect=denied),
    ):
        result = runner.invoke(app, ["prepare-knowledge", "--runtime", str(runtime)])
        if result.exit_code:
            raise RuntimeError(str(result.exception))
        preparation = json.loads(result.output)
        for number in range(1, 11):
            result = runner.invoke(
                app,
                [
                    "assess",
                    f"case-{number:03d}",
                    "--dry-run",
                    "--runtime",
                    str(runtime),
                ],
            )
            if result.exit_code:
                raise RuntimeError(str(result.exception))
            cases.append(json.loads(result.output))
    store = Store(runtime / "planning.sqlite3")
    assert store.db.execute("SELECT count(*) FROM calls").fetchone()[0] == 0
    assert not list(runtime.glob("runs/*/decision.json"))
    return {
        "network_denied": True,
        "credentials_denied": True,
        "provider_calls": 0,
        "preparation": preparation,
        "cases": cases,
        "missing_document_reviews": sum(
            len(c["missing_document_distillations"]) for c in cases
        ),
        "fresh_accuracy_measured": False,
    }


if __name__ == "__main__":
    runtime = Path("runtime/readiness")
    report = inspect_all(runtime)
    target = runtime / "offline-readiness.json"
    target.write_text(json.dumps(report, indent=2) + "\n")
    echo(
        json.dumps(
            {
                "cases": len(report["cases"]),
                "provider_calls": 0,
                "missing_document_reviews": report["missing_document_reviews"],
                "report": str(target),
            }
        )
    )
