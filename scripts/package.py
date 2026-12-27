"""Build a source-only archive. Do not package the working directory as a whole."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "bluekatt-rag"
NAME = f"{PROJECT}-0.4.2"
INCLUDE = (
    ".dockerignore", ".env.example", ".gitattributes", ".gitignore", "Dockerfile", "compose.yaml", "compose.domain.yaml",
    "deploy/*.conf.template", "deploy/*.sh", "docs/HTTPS.md",
    "README.md", "README.en.md", "CONTRIBUTING.md", "CHANGELOG.md", "THIRD_PARTY.md",
    "LICENSE", "NOTICE", "requirements.txt", "app/*.py", "app/static/*.js", "app/static/*.css",
    "app/static/*.svg", "app/static/index.html", "scripts/*.py", "tests/test_*.py",
    "docs/API.md", "docs/MCP.md", "docs/preview.jpg", "docs/preview.en.jpg", "docs/setup.jpg", "docs/setup.en.jpg",
    "examples/client.py", "examples/mcp_client.py", "examples/mcp_stdio.py", "examples/示例手册.txt",
)


def package():
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    filename = out / (NAME + ".zip")
    with ZipFile(filename, "w") as archive:
        for rule in INCLUDE:
            matches = sorted(ROOT.glob(rule))
            if not matches:
                raise ValueError(f"Missing release file: {rule}")
            for src in matches:
                if not src.is_file() or src.resolve() != src:
                    raise ValueError(f"Invalid release file: {src}")
                entry = ZipInfo(f"{PROJECT}/{src.relative_to(ROOT).as_posix()}")
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, src.read_bytes(), compress_type=ZIP_DEFLATED)
    with ZipFile(filename) as archive:
        if archive.testzip():
            raise ValueError("Damaged source archive")
    checksum = sha256(filename.read_bytes()).hexdigest()
    filename.with_suffix(".zip.sha256").write_text(f"{checksum}  {filename.name}\n")
    print(filename, checksum)


if __name__ == "__main__":
    package()
