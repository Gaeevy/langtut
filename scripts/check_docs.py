"""Check repository links and GitHub-style heading fragments in project guides."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt


def check_docs(root: Path) -> list[str]:
    """Return broken references with their source locations."""
    root = root.resolve()
    parser = MarkdownIt().enable("table")
    headings: dict[Path, set[str]] = {}
    links: list[tuple[Path, int, str]] = []
    guides = [root / "README.md", root / "AGENTS.md", *sorted(root.glob("docs/**/*.md"))]
    for guide in guides:
        if guide.name in {"operations.local.md", "credentials.md"}:
            continue
        ids = headings[guide] = set()
        tokens = parser.parse(guide.read_text())
        for index, token in enumerate(tokens):
            if token.type != "inline":
                continue
            if tokens[index - 1].type == "heading_open":
                title = "".join(child.content for child in token.children or [])
                slug = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
                anchor = slug
                suffix = 0
                while anchor in ids:
                    suffix += 1
                    anchor = f"{slug}-{suffix}"
                ids.add(anchor)
            for child in token.children or []:
                url = child.attrGet("href") or child.attrGet("src")
                if isinstance(url, str) and token.map:
                    links.append((guide, token.map[0] + 1, url))

    errors = []
    for guide, line, url in links:
        parts = urlsplit(url)
        if parts.scheme or parts.netloc:
            continue
        target = (guide.parent / unquote(parts.path)).resolve() if parts.path else guide
        if (
            not target.is_relative_to(root)
            or not target.exists()
            or (
                target.suffix == ".md"
                and unquote(parts.fragment) not in headings.get(target, set())
                and parts.fragment
            )
        ):
            errors.append(f"{guide.relative_to(root)}:{line}: broken link {url}")
    return errors


if __name__ == "__main__":
    if errors := check_docs(Path.cwd()):
        raise SystemExit("\n".join(errors))
