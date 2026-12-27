"""申诉处理情况报告（Word .docx/.doc / .txt / .pdf）解析与元数据抽取器。"""

from __future__ import annotations

import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any


DATE_EXTRACT_RE = re.compile(
    r"(?<!\d)(20\d{2})\s*(?:[-/.年])\s*(\d{1,2})\s*(?:[-/.月])\s*(\d{1,2})\s*日?(?!\d)"
)
ATT_RANGE_RE = re.compile(r"附件\s*(\d{1,2})\s*(?:[-~～至到])\s*(?:附件\s*)?(\d{1,2})")
ATT_SINGLE_RE = re.compile(r"附件\s*(\d{1,2})(?:\s*[：:（(【\[]\s*([^）)】\]\n，。,；;]{2,36}))?")
HANDLE_DATE_CTX_RE = re.compile(
    r"(?:办理(?:日期|时间)|于|在|开通(?:日期|时间)|变更(?:日期|时间))[^。\n]{0,20}?"
    r"(20\d{2})\s*(?:[-/.年])\s*(\d{1,2})\s*(?:[-/.月])\s*(\d{1,2})\s*日?"
)
APPEAL_DATE_CTX_RE = re.compile(
    r"(?:申诉(?:日期|时间)|投诉(?:日期|时间)|受理(?:日期|时间)|工信部转办)[^。\n]{0,20}?"
    r"(20\d{2})\s*(?:[-/.年])\s*(\d{1,2})\s*(?:[-/.月])\s*(\d{1,2})\s*日?"
)


APPEAL_SECTION_START_RE = re.compile(
    r"(?:^|\n)\s*(?:一[、.．\s]*(?:用户)?申诉(?:原文|内容|情况|诉求)|(?:用户)?申诉(?:原文|内容)[：:]?)",
    re.MULTILINE,
)
APPEAL_SECTION_END_RE = re.compile(
    r"\n\s*(?:二[、.．\s]|（二）|\(二\)|2[、.．]\s*(?:申诉)?(?:核查|调查|处理|基本|经查))",
    re.MULTILINE,
)


def extract_appeal_body(full_text: str) -> str:
    """从工信部申诉处理情况报告中仅提取「一、用户申诉原文」段落正文，剔除文头与「二、申诉核查情况」及后续内容。"""
    text = (full_text or "").strip()
    if not text:
        return ""
    m_start = APPEAL_SECTION_START_RE.search(text)
    if not m_start:
        return text
    start_pos = m_start.start()
    if text[start_pos : start_pos + 1] == "\n":
        start_pos += 1
    m_end = APPEAL_SECTION_END_RE.search(text, pos=m_start.end())
    end_pos = m_end.start() if m_end else len(text)
    extracted = text[start_pos:end_pos].strip()
    return extracted or text


@dataclass
class ParsedReportDocument:
    filename: str
    title: str
    full_text: str
    paragraphs: list[str]
    declared_indices: list[int]
    declared_names: dict[int, str]
    appeal_body: str = ""
    inferred_handle_date: str | None = None
    inferred_appeal_date: str | None = None
    parse_engine: str = "unknown"
    warnings: list[str] = field(default_factory=list)


def _safe_date(y: str, m: str, d: str) -> date | None:
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def _extract_docx_text(path: Path) -> tuple[list[str], str]:
    """优先使用 python-docx（保序读取段落与表格），无依赖时降级为标准库 XML 解析。"""
    try:
        import docx  # type: ignore

        doc = docx.Document(str(path))
        blocks: list[str] = []
        # 按文档正文 XML 顺序遍历段落和表格，保证顺序准确
        from docx.document import Document as _Doc
        from docx.oxml.table import CT_Tbl
        from docx.oxml.text.paragraph import CT_P
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        if isinstance(doc, _Doc):
            for child in doc.element.body.iterchildren():
                if isinstance(child, CT_P):
                    txt = Paragraph(child, doc).text.strip()
                    if txt:
                        blocks.append(txt)
                elif isinstance(child, CT_Tbl):
                    tbl = Table(child, doc)
                    for row in tbl.rows:
                        cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                        line = " | ".join(c for c in cells if c)
                        if line:
                            blocks.append(line)
        return blocks, "python-docx"
    except ImportError:
        pass

    # 零依赖兜底：直接解压 word/document.xml 读取 w:t
    with zipfile.ZipFile(path, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    blocks = []
    for p in root.findall(".//w:p", ns):
        texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
        line = "".join(texts).strip()
        if line:
            blocks.append(line)
    return blocks, "stdlib-docx-xml"


def _extract_doc_text(path: Path) -> tuple[list[str], str]:
    """解析旧版二进制 .doc（macOS textutil 兜底）。"""
    textutil = shutil.which("textutil")
    if textutil:
        res = subprocess.run(
            [textutil, "-convert", "txt", "-stdout", str(path)],
            check=True,
            capture_output=True,
            text=True,
        )
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        return lines, "macos-textutil"
    raise RuntimeError("当前环境不支持旧版 .doc 文件解析，请另存为 .docx 后上传。")


def _extract_pdf_text(path: Path) -> tuple[list[str], str]:
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(path))
        lines: list[str] = []
        for page in doc:
            for ln in page.get_text("text").splitlines():
                s = ln.strip()
                if s:
                    lines.append(s)
        doc.close()
        return lines, "pymupdf-text"
    except ImportError as exc:
        raise RuntimeError("解析 PDF 报告需要安装 pymupdf。") from exc


def extract_plain_text_from_file(path: Path) -> tuple[list[str], str]:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return _extract_docx_text(path)
    if suffix == ".doc":
        return _extract_doc_text(path)
    if suffix == ".pdf":
        return _extract_pdf_text(path)
    if suffix in (".txt", ".md", ".csv", ".log", ".json"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        return lines, "plain-text"
    raise ValueError(f"不支持的申诉报告文件格式：{suffix}（支持 .docx / .doc / .pdf / .txt）")


def parse_report_file(path: str | Path, original_filename: str | None = None) -> ParsedReportDocument:
    src = Path(path)
    filename = original_filename or src.name
    paragraphs, engine = extract_plain_text_from_file(src)
    full_text = "\n".join(paragraphs)
    title = paragraphs[0][:80] if paragraphs else Path(filename).stem

    # 抽取报告中声明的全部附件编号及名称
    declared_set: set[int] = set()
    declared_names: dict[int, str] = {}

    for m in ATT_RANGE_RE.finditer(full_text):
        start_i, end_i = int(m.group(1)), int(m.group(2))
        if 1 <= start_i <= end_i <= 50:
            for idx in range(start_i, end_i + 1):
                declared_set.add(idx)

    for m in ATT_SINGLE_RE.finditer(full_text):
        idx = int(m.group(1))
        if 1 <= idx <= 50:
            declared_set.add(idx)
            if m.group(2) and idx not in declared_names:
                declared_names[idx] = m.group(2).strip(" ：:()（）[]【】")

    # 推断业务办理日期 & 申诉日期
    handle_dt: date | None = None
    appeal_dt: date | None = None

    m_h = HANDLE_DATE_CTX_RE.search(full_text)
    if m_h:
        handle_dt = _safe_date(m_h.group(1), m_h.group(2), m_h.group(3))
    m_a = APPEAL_DATE_CTX_RE.search(full_text)
    if m_a:
        appeal_dt = _safe_date(m_a.group(1), m_a.group(2), m_a.group(3))

    all_dates = [
        d for m in DATE_EXTRACT_RE.finditer(full_text)
        if (d := _safe_date(m.group(1), m.group(2), m.group(3))) is not None
    ]
    if handle_dt is None and all_dates:
        handle_dt = min(all_dates)
    if appeal_dt is None and len(all_dates) >= 2:
        appeal_dt = max(all_dates)

    warnings: list[str] = []
    if not full_text.strip():
        warnings.append("申诉报告正文为空，请确认文件是否为纯扫描图片。")
    if not declared_set:
        warnings.append("正文中未识别到「附件1」「附件2」等编号声明，建议在报告中显式列明证明材料清单。")

    return ParsedReportDocument(
        filename=filename,
        title=title,
        full_text=full_text,
        paragraphs=paragraphs,
        declared_indices=sorted(declared_set),
        declared_names=declared_names,
        appeal_body=extract_appeal_body(full_text),
        inferred_handle_date=handle_dt.isoformat() if handle_dt else None,
        inferred_appeal_date=appeal_dt.isoformat() if appeal_dt else None,
        parse_engine=engine,
        warnings=warnings,
    )
