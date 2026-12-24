"""
Sync CHANGELOG.md → ormica-web/src/app/releases/page.tsx

Parses every release from CHANGELOG.md and rewrites the TypeScript
`releases` array in page.tsx so the website always reflects the latest.

Required env:
  DOCS_DEPLOY_TOKEN  GitHub PAT with write access to Ranzim/ormica-web
Optional env:
  RELEASE_TAG        set by the release workflow (e.g. "v0.13.0")
"""
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from github import Github

ORMICA_ROOT = Path(__file__).parent.parent
WEB_REPO = "Ranzim/ormica-web"
RELEASES_PAGE = "src/app/releases/page.tsx"

TYPE_MAP = {
    "added":       "feat",
    "fixed":       "fix",
    "changed":     "chore",
    "removed":     "removed",
    "deprecated":  "deprecated",
    "security":    "security",
    "performance": "feat",
    "breaking":    "chore",
}


def parse_changelog(text: str) -> list[dict]:
    releases = []

    block_re = re.compile(
        r"## \[([^\]]+)\][^\n]*?(\d{4}-\d{2}-\d{2})?\n(.*?)(?=\n## \[|\Z)",
        re.DOTALL,
    )

    for m in block_re.finditer(text):
        version = m.group(1).strip()
        raw_date = m.group(2) or ""
        body = m.group(3).strip()

        if version.lower() == "unreleased":
            continue

        date_str = ""
        if raw_date:
            try:
                dt = datetime.strptime(raw_date, "%Y-%m-%d")
                date_str = dt.strftime("%b %Y")
            except ValueError:
                date_str = raw_date

        # First paragraph before any ### heading = summary
        summary_match = re.match(r"^([^#\n][^\n]*(?:\n(?!###)[^#\n][^\n]*)*)", body)
        summary = summary_match.group(1).strip().replace("\n", " ") if summary_match else ""

        changes = []
        for section in re.finditer(r"### ([^\n]+)\n(.*?)(?=\n### |\Z)", body, re.DOTALL):
            section_key = section.group(1).strip().lower()
            section_body = section.group(2)
            change_type = TYPE_MAP.get(section_key, "chore")

            for bullet in re.finditer(
                r"^[-*] (.+?)(?=\n[-*] |\n\n|\n###|\Z)", section_body, re.DOTALL | re.MULTILINE
            ):
                raw = bullet.group(1)
                raw = re.sub(r"\n\s+", " ", raw).strip()
                raw = re.sub(r"\*\*([^*]+)\*\*", r"\1", raw)   # strip **bold**
                raw = raw.replace("\\", "\\\\").replace('"', '\\"')
                if raw:
                    changes.append({"type": change_type, "text": raw})

        releases.append({
            "version": version,
            "date": date_str,
            "latest": False,
            "summary": summary.replace("\\", "\\\\").replace('"', '\\"'),
            "changes": changes,
        })

    if releases:
        releases[0]["latest"] = True

    return releases


def releases_to_ts(releases: list[dict]) -> str:
    lines = ["const releases = ["]
    for r in releases:
        lines.append("  {")
        lines.append(f'    version: "{r["version"]}",')
        lines.append(f'    date: "{r["date"]}",')
        lines.append(f'    latest: {"true" if r["latest"] else "false"},')
        lines.append(f'    summary: "{r["summary"]}",')
        lines.append("    changes: [")
        for c in r["changes"]:
            lines.append(f'      {{ type: "{c["type"]}", text: "{c["text"]}" }},')
        lines.append("    ],")
        lines.append("  },")
    lines.append("];")
    return "\n".join(lines)


def update_page(page_content: str, new_releases_ts: str) -> str:
    return re.sub(
        r"const releases = \[.*?\];",
        new_releases_ts,
        page_content,
        flags=re.DOTALL,
    )


def main():
    token = os.environ.get("DOCS_DEPLOY_TOKEN")
    if not token:
        print("DOCS_DEPLOY_TOKEN not set", file=sys.stderr)
        sys.exit(1)

    release_tag = os.environ.get("RELEASE_TAG", "").strip().lstrip("v")

    changelog_path = ORMICA_ROOT / "CHANGELOG.md"
    if not changelog_path.exists():
        print("CHANGELOG.md not found", file=sys.stderr)
        sys.exit(1)

    releases = parse_changelog(changelog_path.read_text(encoding="utf-8"))
    if not releases:
        print("No releases found in CHANGELOG.md")
        sys.exit(0)

    latest = releases[0]["version"]
    print(f"Parsed {len(releases)} releases, latest: v{latest}")

    repo = Github(token).get_repo(WEB_REPO)
    file_obj = repo.get_contents(RELEASES_PAGE)
    current = file_obj.decoded_content.decode("utf-8")

    new_ts = releases_to_ts(releases)
    updated = update_page(current, new_ts)

    if updated == current:
        print("No changes — releases page is already up to date")
        return

    label = f"v{release_tag}" if release_tag else f"v{latest}"
    repo.update_file(
        path=RELEASES_PAGE,
        message=f"docs: sync releases page ({label})",
        content=updated,
        sha=file_obj.sha,
        branch="main",
    )
    print(f"✓ Updated {RELEASES_PAGE} in {WEB_REPO}")
    print("Vercel will auto-deploy ormica-web from the new commit.")


if __name__ == "__main__":
    main()
