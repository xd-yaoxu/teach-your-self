"""Compile a self-contained .tex file to PDF safely on Windows/macOS/Linux.

Builds inside a temporary ASCII directory to prevent MiKTeX/XeLaTeX issues with
Chinese filenames, runs two passes for layout/table alignment, and copies the
resulting PDF to the requested descriptive destination path.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Compile .tex to .pdf using XeLaTeX/LuaLaTeX.")
    parser.add_argument("source", type=Path, help="Input .tex source file")
    parser.add_argument("output", type=Path, help="Output .pdf destination")
    parser.add_argument("--compiler", choices=["xelatex", "lualatex"], default="xelatex")
    args = parser.parse_args()

    compiler = shutil.which(args.compiler)
    if compiler is None:
        fallback = "lualatex" if args.compiler == "xelatex" else "xelatex"
        compiler = shutil.which(fallback)
        if compiler is None:
            raise SystemExit("Neither xelatex nor lualatex is available on PATH; PDF was not created.")
        used_name = fallback
    else:
        used_name = args.compiler

    if not args.source.is_file():
        raise SystemExit(f"Source file not found: {args.source}")

    with tempfile.TemporaryDirectory(prefix="teach-your-self-") as tmpdir:
        build_dir = Path(tmpdir)
        tex_file = build_dir / "handout.tex"
        shutil.copyfile(args.source, tex_file)

        cmd = [compiler, "-interaction=nonstopmode", "-halt-on-error", tex_file.name]
        for pass_num in (1, 2):
            proc = subprocess.run(
                cmd,
                cwd=build_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if proc.returncode != 0:
                tail = "\n".join(proc.stdout.splitlines()[-35:])
                raise SystemExit(f"{used_name} pass {pass_num} failed:\n{tail}")

        pdf_file = build_dir / "handout.pdf"
        if not pdf_file.is_file() or pdf_file.stat().st_size == 0:
            raise SystemExit(f"{used_name} finished without producing a valid PDF.")

        args.output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pdf_file, args.output)
        print(f"Compiled {args.output} ({args.output.stat().st_size} bytes) using {used_name}")


if __name__ == "__main__":
    main()
