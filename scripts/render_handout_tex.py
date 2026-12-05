"""Render teach-your-self Markdown handouts/errorbooks into XeLaTeX (.tex).

A single Markdown source can be rendered into two identical-content PDF layouts:
- compact: clean screen-reading layout without large handwriting blanks
- loose:   print-friendly layout that adds question-type-aware writing space
           only after independent practice questions (never after worked examples)
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


# Inline token pattern: display math, inline math, bold, inline code, links,
# checkboxes, and fill-in-the-blank underscore runs.
INLINE_TOKEN = re.compile(
    r"(\$\$[\s\S]*?\$\$"
    r"|\$[^$\n]+?\$"
    r"|\*\*[^*]+?\*\*"
    r"|`[^`\n]+?`"
    r"|\[[^\]]+\]\([^)]*\)"
    r"|\[[ xX]\]"
    r"|(?:\\_){3,}|_{3,})"
)

HEADING_RE = re.compile(r"^(#{1,3})\s+(.*)$")
ORDERED_RE = re.compile(r"^\d+[.)]\s+(.*)$")
SPACE_COMMENT_RE = re.compile(r"^<!--\s*space:\s*([0-9]+(?:\.[0-9]+)?)\s*(cm|mm)\s*-->$", re.I)
IMAGE_LINE_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")
TIKZ_CAPTION_RE = re.compile(r"^%\s*caption:\s*(.+)$", re.I)

# Matches exercise questions such as:
#   **【选择】Q1-1.** ...
#   **【大题】4.** ...
#   **Q1-1.** ...
#   **1.** ...
QUESTION_RE = re.compile(
    r"^\*\*(?:【([^】]+)】\s*)?([A-Za-z]?\d+(?:-\d+)?|题\s*\d+)[.．:：]\*\*\s*(.*)$"
)

SMALL_TAGS = ("选择", "单选", "多选", "填空", "判断", "默写")
LARGE_TAGS = ("大题", "解答", "计算", "实验", "阅读", "材料", "写作", "证明", "综合", "作文")

EXERCISE_H2_KEYWORDS = ("综合练习", "综合强化练习", "错题回炉巩固", "专项练习", "分层练习")
EXERCISE_H3_KEYWORDS = ("即时巩固", "巩固练习", "再做一题", "基础理解", "进阶应用", "高分突破")
ANSWER_H2_KEYWORDS = ("参考答案", "答案与解析", "巩固练习参考答案")
NON_EXERCISE_H3_KEYWORDS = ("严谨定义", "大白话", "常见易错", "踩分点", "典型例题", "例题")


def escape_tex(text: str) -> str:
    # Normalize escaped markdown underscores before escaping
    text = text.replace(r"\_", "_")
    replacements = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
        "①": r"{\circledfont ①}",
        "②": r"{\circledfont ②}",
        "③": r"{\circledfont ③}",
        "④": r"{\circledfont ④}",
        "⑤": r"{\circledfont ⑤}",
        "⑥": r"{\circledfont ⑥}",
        "→": r"$\rightarrow$",
        "⇒": r"$\Rightarrow$",
        "×": r"$\times$",
        "÷": r"$\div$",
        "≥": r"$\ge$",
        "≤": r"$\le$",
        "≠": r"$\ne$",
    }
    return "".join(replacements.get(ch, ch) for ch in text)


def render_inline(text: str) -> str:
    out: list[str] = []
    pos = 0
    for m in INLINE_TOKEN.finditer(text):
        out.append(escape_tex(text[pos : m.start()]))
        tok = m.group()
        if tok.startswith("$$"):
            out.append(r"\[" + tok[2:-2].strip() + r"\]")
        elif tok.startswith("$"):
            out.append(tok)
        elif tok.startswith("**"):
            out.append(r"\textbf{" + render_inline(tok[2:-2]) + "}")
        elif tok.startswith("`"):
            out.append(r"\texttt{" + escape_tex(tok[1:-1]) + "}")
        elif tok == "[ ]":
            out.append(r"$\square$")
        elif tok in ("[x]", "[X]"):
            out.append(r"$\boxtimes$")
        elif tok.startswith("_") or tok.startswith(r"\_"):
            out.append(r"\underline{\hspace{2.6em}}")
        else:
            link = re.fullmatch(r"\[([^\]]+)\]\(([^)]*)\)", tok)
            if link:
                out.append(r"\href{" + link.group(2) + "}{" + render_inline(link.group(1)) + "}")
            else:
                out.append(escape_tex(tok))
        pos = m.end()
    out.append(escape_tex(text[pos:]))
    return "".join(out)


def render_table(lines: list[str]) -> str:
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    if len(rows) < 2 or not all(re.fullmatch(r":?-+:?", cell) for cell in rows[1]):
        return "\n".join(render_inline(line) + r"\\" for line in lines)
    headers, data = rows[0], rows[2:]
    col_count = len(headers)
    width = 0.92 / max(col_count, 1)
    col_spec = "".join(f"P{{{width:.2f}\\linewidth}}" for _ in range(col_count))

    def fmt_row(cells: list[str]) -> str:
        padded = (cells + [""] * col_count)[:col_count]
        return " & ".join(render_inline(c) for c in padded) + r" \\"

    tex = [
        r"{\small\renewcommand{\arraystretch}{1.32}\setlength{\tabcolsep}{4pt}",
        r"\begin{longtable}{" + col_spec + "}",
        r"\toprule",
        r"\bfseries " + fmt_row(headers).replace(" & ", r" & \bfseries "),
        r"\midrule",
        r"\endfirsthead",
        r"\toprule",
        r"\bfseries " + fmt_row(headers).replace(" & ", r" & \bfseries "),
        r"\midrule",
        r"\endhead",
    ]
    for cells in data:
        tex.append(fmt_row(cells))
        tex.append(r"\addlinespace[.3em]")
    tex.extend([r"\bottomrule", r"\end{longtable}", "}"])
    return "\n".join(tex)


def infer_space_mm(tag: str | None, override_mm: int | None) -> int:
    if override_mm is not None:
        return override_mm
    if tag:
        if any(k in tag for k in SMALL_TAGS):
            return 28
        if any(k in tag for k in LARGE_TAGS):
            return 72
    return 44


def render_callout(lines: list[str]) -> str:
    body = r"\par\vspace{.35em}".join(render_inline(line) for line in lines if line.strip())
    return (
        r"\par\vspace{.45em}\noindent"
        r"\begin{tabular}{|p{0.95\linewidth}}"
        r"\setlength{\parskip}{.35em}"
        + body
        + r"\end{tabular}\par\vspace{.55em}"
    )


def render_tikz_block(code_lines: list[str], inline_in_question: bool = False) -> str:
    caption = ""
    body_lines: list[str] = []
    for idx, ln in enumerate(code_lines):
        if idx == 0:
            cm = TIKZ_CAPTION_RE.match(ln.strip())
            if cm:
                caption = cm.group(1).strip()
                continue
        body_lines.append(ln)
    code = "\n".join(body_lines).strip()
    for ch in "①②③④⑤⑥":
        code = code.replace(ch, r"{\circledfont " + ch + "}")
    if r"\begin{tikzpicture}" not in code:
        code = "\\begin{tikzpicture}[>=Stealth,line cap=round,line join=round]\n" + code + "\n\\end{tikzpicture}"
    cap_tex = (
        r"\par\vspace{.25em}{\sffamily\footnotesize\color{black!65}" + render_inline(caption) + "}"
        if caption
        else ""
    )
    if inline_in_question:
        return r"\par\vspace{.4em}{\centering\fitdiagram{" + code + "}" + cap_tex + r"\par}\vspace{.3em}"
    return r"\begin{center}\fitdiagram{" + code + "}" + cap_tex + r"\end{center}"


def render_image_block(caption: str, raw_path: str, base_dir: Path, inline_in_question: bool = False) -> str:
    img_path = Path(raw_path.strip())
    if not img_path.is_absolute():
        img_path = (base_dir / img_path).resolve()
    # XeLaTeX \includegraphics does not natively embed .svg; prefer sibling .pdf or .png if available.
    if img_path.suffix.lower() == ".svg":
        for alt_ext in (".pdf", ".png"):
            alt_path = img_path.with_suffix(alt_ext)
            if alt_path.is_file():
                img_path = alt_path
                break
    posix_path = img_path.as_posix()
    gfx = r"\includegraphics[width=0.88\linewidth,height=7.5cm,keepaspectratio]{" + posix_path + "}"
    cap_tex = (
        r"\par\vspace{.25em}{\sffamily\footnotesize\color{black!65}" + render_inline(caption.strip()) + "}"
        if caption.strip()
        else ""
    )
    if inline_in_question:
        return r"\par\vspace{.4em}{\centering " + gfx + cap_tex + r"\par}\vspace{.3em}"
    return r"\begin{center}" + gfx + cap_tex + r"\end{center}"


def is_question_continuation(line: str) -> bool:
    """Return True if a line belongs to the current exercise question (e.g., choices A/B/C/D, sub-questions, or diagrams)."""
    if not line:
        return False
    if HEADING_RE.match(line) or QUESTION_RE.match(line):
        return False
    if line.startswith("|") or line.startswith(">") or line.startswith("---"):
        return False
    if SPACE_COMMENT_RE.match(line):
        return True
    if line.lower().startswith("```tikz") or IMAGE_LINE_RE.match(line):
        return True
    if re.match(r"^[A-D][.．、]\s*", line):
        return True
    if re.match(r"^[（(][1-9一二三四][)）]", line):
        return True
    return False


def render_body(markdown: str, kind: str, layout: str, has_map: bool, base_dir: Path) -> str:
    lines = markdown.lstrip("\ufeff").splitlines()
    out: list[str] = []
    paragraph: list[str] = []
    list_kind: str | None = None
    in_exercise_zone = False
    in_answer_zone = False
    unit_seen = False
    error_seen = False

    def flush_paragraph() -> None:
        if paragraph:
            out.append(render_inline(" ".join(paragraph)) + "\n")
            paragraph.clear()

    def close_list() -> None:
        nonlocal list_kind
        if list_kind:
            out.append(r"\end{" + list_kind + "}")
            list_kind = None

    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()

        if not line:
            flush_paragraph()
            i += 1
            continue

        # Standalone space comment outside question block -> ignore gracefully
        if SPACE_COMMENT_RE.match(line):
            i += 1
            continue

        # Fenced TikZ diagram block (```tikz ... ```)
        if line.lower().startswith("```tikz"):
            flush_paragraph()
            close_list()
            tikz_lines: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                tikz_lines.append(lines[i])
                i += 1
            if i < len(lines):
                i += 1  # skip closing ```
            out.append(render_tikz_block(tikz_lines, inline_in_question=False))
            continue

        # Standalone Markdown image line ![caption](path)
        im = IMAGE_LINE_RE.match(line)
        if im:
            flush_paragraph()
            close_list()
            out.append(render_image_block(im.group(1), im.group(2), base_dir, inline_in_question=False))
            i += 1
            continue

        # Horizontal rule
        if re.fullmatch(r"-{3,}|\*{3,}", line):
            flush_paragraph()
            close_list()
            out.append(r"\vspace{.4em}\noindent\rule{\linewidth}{.4pt}\par\vspace{.6em}")
            i += 1
            continue

        # Blockquote callout
        if line.startswith(">"):
            flush_paragraph()
            close_list()
            quote_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(render_callout(quote_lines))
            continue

        # Markdown table
        if line.startswith("|"):
            flush_paragraph()
            close_list()
            table_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i].strip())
                i += 1
            out.append(render_table(table_lines))
            continue

        # Multi-line display math
        if line.startswith("$$"):
            flush_paragraph()
            math_lines = [line]
            while (len(math_lines) == 1 and math_lines[0].count("$$") == 1) or (
                len(math_lines) > 1 and not math_lines[-1].endswith("$$")
            ):
                i += 1
                if i >= len(lines):
                    raise ValueError("Unclosed $$ display math block")
                math_lines.append(lines[i].strip())
            expr = "\n".join(math_lines).removeprefix("$$").removesuffix("$$").strip()
            out.append(r"\[" + expr + r"\]")
            i += 1
            continue

        # Headings
        hm = HEADING_RE.match(line)
        if hm:
            flush_paragraph()
            close_list()
            level = len(hm.group(1))
            title = hm.group(2).strip()
            if level == 1:
                badge = "留白手写版" if layout == "loose" else "紧凑阅读版"
                display_title = title if has_map else f"{title}（{badge}）"
                out.append(r"\handouttitle{" + render_inline(display_title) + "}")
            elif level == 2:
                if any(k in title for k in ANSWER_H2_KEYWORDS):
                    in_answer_zone = True
                    in_exercise_zone = False
                    out.append(r"\clearpage")
                elif any(k in title for k in EXERCISE_H2_KEYWORDS):
                    in_answer_zone = False
                    in_exercise_zone = True
                    out.append(r"\Needspace{8\baselineskip}")
                elif title.startswith("单元"):
                    in_answer_zone = False
                    in_exercise_zone = False
                    if unit_seen:
                        out.append(r"\clearpage")
                    unit_seen = True
                elif kind == "errorbook" and (title.startswith("错题") or re.match(r"^E\d+", title)):
                    in_answer_zone = False
                    in_exercise_zone = False
                    if error_seen:
                        out.append(r"\clearpage")
                    error_seen = True
                else:
                    in_answer_zone = False
                    in_exercise_zone = False
                out.append(r"\section{" + render_inline(title) + "}")
            else:
                if not in_answer_zone:
                    if any(k in title for k in EXERCISE_H3_KEYWORDS):
                        in_exercise_zone = True
                    elif any(k in title for k in NON_EXERCISE_H3_KEYWORDS):
                        in_exercise_zone = False
                need_lines = 16 if (layout == "loose" and in_exercise_zone) else 5
                out.append(rf"\Needspace{{{need_lines}\baselineskip}}\subsection{{" + render_inline(title) + "}")
            i += 1
            continue

        # Exercise question block (in exercise zone)
        qm = QUESTION_RE.match(line) if in_exercise_zone else None
        if qm:
            flush_paragraph()
            close_list()
            tag = qm.group(1)
            qnum = qm.group(2)
            qbody_first = qm.group(3)
            label = f"【{tag}】{qnum}" if tag else qnum

            rendered_parts = [render_inline(qbody_first)]
            override_mm: int | None = None
            i += 1
            while i < len(lines):
                nxt = lines[i].strip()
                if not nxt:
                    # Peek past a single blank line for options (A. B. C. D.), diagrams, or space hint
                    if i + 1 < len(lines) and is_question_continuation(lines[i + 1].strip()):
                        i += 1
                        continue
                    break
                sm = SPACE_COMMENT_RE.match(nxt)
                if sm:
                    val = float(sm.group(1))
                    override_mm = int(round(val * 10 if sm.group(2).lower() == "cm" else val))
                    i += 1
                    continue
                if nxt.lower().startswith("```tikz"):
                    tikz_lines: list[str] = []
                    i += 1
                    while i < len(lines) and not lines[i].strip().startswith("```"):
                        tikz_lines.append(lines[i])
                        i += 1
                    if i < len(lines):
                        i += 1
                    rendered_parts.append(render_tikz_block(tikz_lines, inline_in_question=True))
                    continue
                im_q = IMAGE_LINE_RE.match(nxt)
                if im_q:
                    rendered_parts.append(
                        render_image_block(im_q.group(1), im_q.group(2), base_dir, inline_in_question=True)
                    )
                    i += 1
                    continue
                if is_question_continuation(nxt):
                    rendered_parts.append(r"\par\vspace{.3em}\noindent\hspace{1.2em}" + render_inline(nxt))
                    i += 1
                    continue
                break

            full_q = "".join(rendered_parts)

            if layout == "loose":
                space_mm = infer_space_mm(tag, override_mm)
                out.append(
                    r"\LooseQuestion{" + render_inline(label) + "}{" + full_q + f"}}{{{space_mm}}}"
                )
            else:
                out.append(r"\CompactQuestion{" + render_inline(label) + "}{" + full_q + "}")
            continue

        # Unordered list
        if line.startswith("- ") or line.startswith("* "):
            flush_paragraph()
            if list_kind != "itemize":
                close_list()
                list_kind = "itemize"
                out.append(r"\begin{itemize}")
            out.append(r"\item " + render_inline(line[2:].strip()))
            i += 1
            continue

        # Ordered list
        om = ORDERED_RE.match(line)
        if om:
            flush_paragraph()
            if list_kind != "enumerate":
                close_list()
                list_kind = "enumerate"
                out.append(r"\begin{enumerate}")
            out.append(r"\item " + render_inline(om.group(1).strip()))
            i += 1
            continue

        # Regular paragraph line
        close_list()
        paragraph.append(line)
        i += 1

    flush_paragraph()
    close_list()
    return "\n".join(out)


def render_mindmap_page(info: dict, layout: str) -> str:
    """Draw a clean 2-to-6 node monochrome learning map on page 1 using TikZ."""
    nodes = info.get("nodes", [])
    if not (2 <= len(nodes) <= 6):
        raise ValueError(f"Mindmap requires 2 to 6 nodes, got {len(nodes)}")

    badge = "留白手写版" if layout == "loose" else "紧凑阅读版"
    caption = info.get("caption", "Teach Your Self · 知识点导图")
    title = info.get("title", "本节学习讲义")
    subtitle = info.get("subtitle", "清晰脉络 · 学练结合")
    footnote = info.get("footnote", "先独立思考作答，再对照末尾解析复盘")

    out = [
        r"\thispagestyle{empty}",
        r"\noindent{\sffamily\footnotesize "
        + escape_tex(caption)
        + r"}\hfill{\sffamily\footnotesize "
        + escape_tex(badge)
        + r"}\par",
        r"\vspace{6mm}",
        r"\noindent{\sffamily\fontsize{22}{27}\selectfont\bfseries "
        + escape_tex(title)
        + r"}\par",
        r"\vspace{2.5mm}\noindent{\sffamily\small\color{black!65} "
        + escape_tex(subtitle)
        + r"}\par",
        r"\vspace{4mm}\noindent\rule{\linewidth}{.85pt}\par\vspace{6mm}",
        r"\begin{center}",
        r"\begin{tikzpicture}[x=1cm,y=1cm,>=stealth,every node/.style={font=\sffamily}]",
    ]

    count = len(nodes)
    if count <= 4:
        # Clean vertical flow cards (ideal for 2-4 middle/high school units)
        step = 3.9 if count <= 4 else 3.2
        total_h = step * count + 1.2
        out.append(rf"\path[use as bounding box] (-7.8,-{total_h:.1f}) rectangle (7.8,0.4);")
        for idx, node in enumerate(nodes):
            y = -0.6 - idx * step
            lines_tex = r"\\[.3em]".join(escape_tex(t) for t in node.get("lines", [])[:3])
            out.extend([
                rf"\node[circle,draw=black,line width=.8pt,minimum size=9mm,fill=white,font=\sffamily\small\bfseries] at (-6.4,{y-0.75:.2f}) {{{idx+1:02d}}};",
                rf"\draw[rounded corners=3pt,draw=black!55,line width=.65pt] (-5.4,{y:.2f}) rectangle (7.2,{y-2.5:.2f});",
                rf"\node[anchor=north west,text width=11.8cm,align=left,font=\sffamily\large\bfseries] at (-5.0,{y-0.25:.2f}) "
                + "{" + escape_tex(node.get("title", "")) + "};",
                rf"\node[anchor=north west,text width=11.8cm,align=left,font=\sffamily\small,text=black!80] at (-5.0,{y-1.05:.2f}) "
                + "{" + lines_tex + "};",
            ])
            if idx < count - 1:
                out.append(rf"\draw[->,black!60,line width=.8pt] (-6.4,{y-1.25:.2f}) -- (-6.4,{y-step+0.25:.2f});")
        out.append(
            rf"\node[font=\sffamily\small,text=black!55] at (0,-{total_h-0.4:.1f}) "
            + "{" + escape_tex(footnote) + "};"
        )
    else:
        # Clean two-column grid for 5-6 nodes
        out.append(r"\path[use as bounding box] (-8.0,-17.8) rectangle (8.0,0.4);")
        for idx, node in enumerate(nodes):
            col = idx % 2
            row = idx // 2
            x = -7.6 if col == 0 else 0.4
            y = -0.5 - row * 5.2
            lines_tex = r"\\[.3em]".join(escape_tex(t) for t in node.get("lines", [])[:3])
            out.extend([
                rf"\draw[rounded corners=3pt,draw=black!55,line width=.65pt] ({x},{y}) rectangle ({x+7.2},{y-4.2});",
                rf"\node[anchor=north west,font=\sffamily\fontsize{{18}}{{20}}\selectfont\bfseries,text=black!45] at ({x+0.3},{y-0.28}) {{{idx+1:02d}}};",
                rf"\node[anchor=north west,text width=5.6cm,align=left,font=\sffamily\normalsize\bfseries] at ({x+1.35},{y-0.3}) "
                + "{" + escape_tex(node.get("title", "")) + "};",
                rf"\node[anchor=north west,text width=6.4cm,align=left,font=\sffamily\small,text=black!80] at ({x+0.4},{y-1.35}) "
                + "{" + lines_tex + "};",
            ])
        out.append(
            r"\node[font=\sffamily\small,text=black!55] at (0,-17.1) {" + escape_tex(footnote) + "};"
        )

    out.extend([r"\end{tikzpicture}", r"\end{center}", r"\clearpage"])
    return "\n".join(out)


PREAMBLE = r"""\documentclass[UTF8,a4paper,11pt]{ctexart}
\usepackage[margin=21mm,headheight=14pt,footskip=12mm]{geometry}
\usepackage{amsmath,amssymb,array,longtable,booktabs,graphicx,tikz,needspace,enumitem,fancyhdr,hyperref}
\usetikzlibrary{arrows.meta,calc,patterns}
\usepackage{microtype}
\hypersetup{colorlinks=false,pdfborder={0 0 0},pdfauthor={Teach Your Self},bookmarks=false}
\newfontfamily\circledfont{Segoe UI Symbol}
\newcolumntype{P}[1]{>{\raggedright\arraybackslash}p{#1}}
\setlength{\LTleft}{0pt}\setlength{\LTright}{0pt}
\setlength{\parindent}{0pt}\setlength{\parskip}{.6em}
\linespread{1.2}
\raggedbottom
\setcounter{secnumdepth}{0}
\setlist{leftmargin=2.1em,itemsep=.38em,topsep=.45em}
\ctexset{
  section={format=\Large\bfseries\sffamily,beforeskip=1.3em,afterskip=.6em},
  subsection={format=\large\bfseries\sffamily,beforeskip=.95em,afterskip=.42em}
}
\newcommand{\fitdiagram}[1]{\sbox0{#1}\ifdim\wd0>\linewidth\resizebox{\linewidth}{!}{\usebox0}\else\usebox0\fi}
\newcommand{\handouttitle}[1]{\Needspace{6\baselineskip}\noindent{\LARGE\bfseries\sffamily #1}\par\vspace{3.5mm}\hrule\vspace{5.5mm}}
\newcommand{\CompactQuestion}[2]{\par\Needspace{3\baselineskip}\noindent\textbf{#1.}\ #2\par\vspace{.75em}}
\newcommand{\LooseQuestion}[3]{\par\Needspace{5\baselineskip}\noindent\begin{minipage}{\linewidth}\textbf{#1.}\ #2\par\noindent\rule{0pt}{#3mm}\par\end{minipage}\par\vspace{.35em}}
\pagestyle{fancy}\fancyhf{}\fancyfoot[C]{\thepage}\renewcommand{\headrulewidth}{0pt}
\begin{document}
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Render teach-your-self Markdown to XeLaTeX.")
    parser.add_argument("source", type=Path, help="Input Markdown file")
    parser.add_argument("output", type=Path, help="Output .tex file")
    parser.add_argument(
        "--kind",
        choices=["handout", "review", "errorbook", "plan"],
        default="handout",
        help="Document category",
    )
    parser.add_argument(
        "--layout",
        choices=["compact", "loose"],
        default="compact",
        help="compact (screen reading) or loose (printable with handwriting blanks)",
    )
    parser.add_argument("--map-config", type=Path, help="Optional JSON config for Page-1 mindmap")
    args = parser.parse_args()

    md_text = args.source.read_text(encoding="utf-8")
    map_tex = ""
    if args.map_config and args.kind != "errorbook":
        cfg = json.loads(args.map_config.read_text(encoding="utf-8"))
        map_tex = render_mindmap_page(cfg, args.layout) + "\n"

    body = render_body(md_text, args.kind, args.layout, has_map=bool(map_tex), base_dir=args.source.parent)
    tex = PREAMBLE + map_tex + body + "\n\\end{document}\n"

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(tex, encoding="utf-8")
    print(f"Rendered {args.output} ({args.kind}, {args.layout})")


if __name__ == "__main__":
    main()
