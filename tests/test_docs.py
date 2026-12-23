"""Documentation checks use the same local link syntax as the project guides."""

from pathlib import Path

from scripts.check_docs import check_docs


def test_local_links_and_duplicate_heading_ids(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("[setup](README.md#setup-1)")
    (tmp_path / "README.md").write_text(
        "# Setup\n# Setup\n[guide](docs/api.md#api-usage)\n"
        "`[sample](ignored.md)`\n[external](https://example.test/)\n"
    )
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "api.md").write_text(
        "# API usage\n\n| Topic |\n|---|\n| [missing](#removed) |\n\n![image](missing.png)"
    )
    assert check_docs(tmp_path) == [
        "docs/api.md:5: broken link #removed",
        "docs/api.md:7: broken link missing.png",
    ]
