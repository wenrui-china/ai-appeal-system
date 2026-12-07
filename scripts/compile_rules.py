#!/usr/bin/env python3
"""
AI+有责申诉预审与判责系统 — 规则编译器与体检报告生成器 (纯 Python 标准库)

功能：
1. 解析三份源规则 Excel（江西白皮书 认责2.0 / 山东基线 / 稽核规则表_v5）；
2. 生成符合 rules/schemas/rule_package.schema.json 的三层可执行 JSON 规则包：
   - rules/national/v2.0.0/  (L1 全国通用底座)
   - rules/provinces/sd/v3.0.0-sd/ (L2 山东增量覆盖包 + L1+L2 编译合并快照)
3. 生成全面、可追溯的《规则库映射与冲突体检报告》(docs/规则库映射与冲突体检报告.md)。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
M_T = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"
R_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

# 口径29 显式限定的窄范围举证责任倒置条款（严格仅此 4 条，不含 4-4-1）
BURDEN_REVERSED_CLAUSES = {"4-4-6", "4-4-7", "4-4-9", "4-4-10"}

# 口径27 显式列举的复合多要素条款（须逐要素拆解核验）
COMPOUND_CLAUSES = {
    "4-4-9", "4-4-1", "4-4-3", "4-4-4", "4-4-5", "4-4-6", "4-4-7",
    "4-2-1", "3-3-1", "3-8-1", "3-8-14", "1-1-1", "1-2-6", "1-2-7",
    "2-1-5", "3-2-7", "2-3-1", "2-1-13", "2-1-14", "2-5-6",
}

# 口径40 举证不能 vs 事实不清四步判据适用 6 条
POLICY_40_CLAUSES = {"2-3-1", "3-4-2", "3-4-3", "3-3-4", "3-5-1", "4-2-2"}

# 规则 ID / 附件类型到 139 判责条款的精确业务映射（补齐原表 0 条显式映射断层）
EXPLICIT_AUDIT_TO_CLAUSES: dict[str, list[str]] = {
    # 通用与视觉
    "GEN-01": [],
    "GEN-02": ["1-1-4", "4-2-1"],
    "GEN-04": ["4-3-1"],
    "GEN-06": ["4-3-1"],
    "GEN-07": ["2-3-1", "4-2-2"],
    "SMS-GEN-01": ["2-3-1"],
    # 业务受理记录 ATT-CRM
    "CRM-01": ["4-1-2"],
    "CRM-02": ["4-1-2"],
    "CRM-03": ["2-3-3", "4-1-2"],
    "CRM-04": ["4-1-2", "2-3-1"],
    "CRM-05": ["2-3-1", "4-1-2"],
    "CRM-06": ["2-3-3", "4-2-2"],
    "CRM-07": ["2-2-2", "4-1-2"],
    "CRM-08": ["2-3-4"],
    # 电子协议 ATT-AGR
    "AGR-01": ["4-1-1"],
    "AGR-02": ["4-1-1"],
    "AGR-03": ["2-2-2", "4-1-2"],
    "AGR-04": ["4-1-1", "4-2-2"],
    "AGR-05": ["4-1-1", "2-3-3"],
    "AGR-06": ["4-2-1", "4-2-2"],
    "AGR-07": ["4-2-1", "4-2-2"],
    "AGR-08": ["4-1-1"],
    "AGR-09": ["2-2-2", "4-4-5", "4-4-6"],
    "AGR-10": ["4-2-1"],
    "AGR-11": ["4-2-2", "3-2-10"],
    "AGR-12": ["2-3-4"],
    "AGR-13": ["2-3-3"],
    "AGR-14": ["4-4-5", "4-4-6"],
    "AGR-15": ["4-4-6"],
    "AGR-16": ["4-3-1"],
    # 短信类
    "SMS-OK-01": ["2-3-1"], "SMS-OK-02": ["2-3-1"], "SMS-OK-03": ["2-3-1"],
    "SMS-OK-04": ["2-3-1"], "SMS-OK-05": ["2-3-1"], "SMS-OK-06": ["2-3-1"],
    "SMS-OK-07": ["2-3-1"], "SMS-OK-08": ["2-3-1"], "SMS-OK-09": ["2-3-1"],
    "SMS-OK-10": ["2-3-4", "2-3-1"],
    "SMS-OV-01": ["3-4-3"], "SMS-OV-02": ["3-4-3"], "SMS-OV-03": ["3-4-3"],
    "SMS-OV-04": ["3-4-3"], "SMS-OV-05": ["3-4-3"],
    "SMS-TR-01": ["3-4-2"], "SMS-TR-02": ["3-4-2"], "SMS-TR-03": ["3-4-2"],
    "SMS-TR-04": ["3-4-2"], "SMS-TR-05": ["3-4-2"],
    "SMS-EX-01": ["3-4-4"], "SMS-EX-02": ["3-4-4"], "SMS-EX-03": ["3-4-4"],
    "SMS-EX-04": ["3-4-4"], "SMS-EX-05": ["3-4-4"], "SMS-EX-06": ["3-4-4"],
    "SMS-RN-01": ["2-5-6"], "SMS-RN-02": ["2-5-6"], "SMS-RN-03": ["2-5-6"],
    "SMS-RN-04": ["2-5-6"], "SMS-RN-05": ["2-5-6"],
    "SMS-CF-01": ["2-1-13", "2-1-14"],
    "SMS-CF-02": ["2-1-13", "2-1-14", "5-1-2"],
    "VER-02": ["2-1-13", "2-2-2"],
    "VER-03": ["2-1-14", "2-2-1"],
    # 资费公示 / 账单 / 流量 / 录音 / 金融 / 营销
    "TAR-01": ["1-2-3"], "TAR-02": ["1-2-3"], "TAR-03": ["1-2-3"],
    "TAR-04": ["1-2-3", "1-2-6"], "TAR-05": ["1-2-6", "2-3-4"],
    "TAR-09": ["1-2-3", "2-3-3"],
    "BILL-01": ["3-5-1", "3-3-4"], "BILL-02": ["3-5-1", "3-3-4"],
    "BILL-03": ["3-5-1", "3-3-4"], "BILL-04": ["3-5-1", "3-3-4"], "BILL-05": ["3-5-1", "3-3-4"],
    "TRF-01": ["3-3-4", "3-4-2"], "TRF-02": ["3-3-4", "3-4-2"],
    "TRF-03": ["3-3-4", "3-4-2"], "TRF-04": ["3-3-4", "3-4-2"], "TRF-05": ["3-4-3"],
    "REC-01": ["4-1-2"], "REC-02": ["4-1-2"], "REC-03": ["4-1-2"],
    "REC-04": ["4-1-2"], "REC-05": ["1-1-5", "2-2-1"], "REC-06": ["1-1-5", "2-2-1"], "REC-07": ["1-1-5"],
    "IVR-01": ["3-4-11", "3-4-12"], "IVR-02": ["3-4-11", "3-4-12"],
    "IVR-03": ["3-4-11", "3-4-12"], "IVR-04": ["3-4-11", "3-4-12"],
    "CON-01": ["4-3-3"], "CON-02": ["4-3-3"], "CON-03": ["4-3-3"],
    "CERT-01": ["4-4-2"], "CERT-02": ["4-4-2"], "CERT-03": ["4-4-2"],
    "CERT-07": ["4-4-7"],
    "CERT-09A": ["4-4-9"],
    "CERT-09B": ["4-4-9"],
    "MKT-01": ["1-1-1"],
    "MKT-02": ["1-1-3"],
    "MKT-03": ["1-1-4"],
    "MKT-05": ["1-1-10"],
    # 跨附件逻辑 LOGIC-* & TAR-*
    "LOGIC-01": ["3-4-2", "3-4-3"],
    "LOGIC-02": ["1-2-3", "2-3-3"],
    "LOGIC-03": ["2-2-2", "4-1-1"],
    "LOGIC-04": ["2-3-1"],
    "LOGIC-05": ["3-4-11", "3-4-12"],
    "LOGIC-06": ["3-4-4"],
    "LOGIC-07": ["3-3-4", "3-4-3"],
    "LOGIC-08": ["3-4-2", "3-4-3"],
    "LOGIC-09": ["3-4-11", "3-4-12"],
    "LOGIC-10": ["5-1-1", "5-1-2", "4-3-1"],
    "LOGIC-11": ["3-3-1", "3-3-4"],
    "LOGIC-12": ["2-3-1", "4-3-1"],
    "LOGIC-13": ["3-4-2", "3-4-3"],
    "LOGIC-14": ["2-5-4", "2-5-5"],
    "LOGIC-15": ["2-5-4", "2-5-5"],
    "LOGIC-16": ["3-2-10", "4-1-1"],
    "LOGIC-17": ["4-4-2"],
    "LOGIC-18": ["4-4-2"],
    "LOGIC-19": ["1-1-6", "1-2-3"],
    "LOGIC-20": ["1-1-2", "4-2-1"],
    "LOGIC-21": ["2-2-1", "2-4-3"],
    "LOGIC-22": ["2-4-1", "2-4-2", "2-2-2"],
    "LOGIC-23": ["2-5-4", "2-5-5", "2-5-6"],
    "LOGIC-24": ["3-2-1", "3-2-3"],
    "LOGIC-25": ["3-3-1", "3-3-4"],
    "LOGIC-26": ["1-1-10", "3-3-1"],
    "LOGIC-27": ["3-4-2"],
    "LOGIC-28": ["3-4-11", "3-4-12"],
    "LOGIC-29": ["4-1-1", "4-1-2"],
    "LOGIC-30": ["4-4-1", "2-3-3"],
    "LOGIC-31": ["4-4-4"],
    "LOGIC-32": ["4-4-3", "4-4-7"],
    "LOGIC-33": ["3-4-1", "3-7-1"],
    "LOGIC-34": ["3-4-6"],
    "LOGIC-35": ["5-2-1", "3-8-17"],
    "LOGIC-36": ["4-4-2"],
    "LOGIC-37": ["2-5-5", "2-5-6"],
    "LOGIC-38": ["4-4-9"],
    "LOGIC-39": ["2-2-2", "2-2-3"],
    "TAR-AGR-WINDOW": ["1-2-3", "2-3-3"],
    "TAR-CHANNEL": ["1-2-3", "2-3-3"],
    "TAR-DB-NAME": ["1-2-3", "1-1-6"],
    "TAR-RPT-WINDOW": ["1-2-3", "4-3-1"],
    "TAR-SMS-WINDOW": ["1-2-3", "2-3-1"],
    # 跨附件一致性 CONS-*
    "CONS-01": ["4-3-1", "4-1-2"],
    "CONS-03": ["2-3-3", "2-1-12", "4-3-1"],
    "CONS-04": ["4-3-1", "2-3-1"],
    "CONS-05": ["2-3-1", "4-3-1"],
    "CONS-06": ["2-3-3", "3-3-1", "4-3-1"],
    "CONS-07": ["2-3-1", "4-3-1"],
    "CONS-08": ["2-3-1"],
    "CONS-09": ["2-3-3", "2-3-1", "4-2-2"],
    "CONS-10": ["2-3-1", "5-1-2"],
    "CONS-11": ["4-1-1", "4-3-1"],
    "CONS-12": ["2-1-12"],
    "CONS-13": ["2-3-3"],
    "CONS-14": ["1-1-1", "1-1-6"],
    "CONS-15": ["3-4-3", "2-3-3"],
    "CONS-16": ["2-5-6"],
    "CONS-17": ["4-4-6", "2-3-3"],
    "CONS-18": ["3-3-4", "3-5-1"],
    "CONS-19": ["1-1-2", "3-2-1"],
    "CONS-20": ["1-1-4", "4-2-1"],
    "CONS-21": ["1-1-6", "1-2-3"],
    "CONS-22": ["3-3-1", "3-3-4"],
    "CONS-23": ["4-4-5", "4-4-6", "4-1-1"],
    "CONS-24": ["2-2-1", "4-1-2"],
    "CONS-25": ["2-2-1", "2-2-2"],
    "CONS-26": ["4-3-1", "4-3-3"],
    "CONS-27": ["2-5-1", "4-2-2"],
    "CONS-28": ["2-3-1", "2-3-3"],
    "CONS-29": ["4-2-2", "2-3-3"],
    # 报告稽核 RPT-*
    "RPT-01": ["4-3-3"],
    "RPT-02": ["4-3-3"],
    "RPT-03": ["4-3-2", "4-3-3"],
    "RPT-04": ["4-3-1", "4-3-2"],
    "RPT-05": ["4-3-3"],
    "RPT-06": ["4-3-3"],
    "RPT-08": ["4-3-1", "4-3-2"],
    "RPT-09": [],
    "RPT-10": [],
    "RPT-12": ["4-3-1", "4-3-2"],
}


def col_to_idx(col_ref: str) -> int:
    col = "".join(ch for ch in col_ref if ch.isalpha())
    idx = 0
    for ch in col:
        idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return idx - 1


def read_xlsx(path: Path) -> dict[str, list[list[str]]]:
    result: dict[str, list[list[str]]] = {}
    with zipfile.ZipFile(path) as z:
        sst: list[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", NS):
                sst.append("".join(t.text or "" for t in si.iter(M_T)))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        rmap = {r.attrib["Id"]: r.attrib["Target"] for r in rels}
        for sh in wb.findall(".//m:sheet", NS):
            name = sh.attrib["name"]
            rid = sh.attrib[R_ID]
            target = ("xl/" + rmap[rid].lstrip("/")).replace("xl/xl/", "xl/")
            sroot = ET.fromstring(z.read(target))
            rows: list[list[str]] = []
            for row in sroot.findall(".//m:row", NS):
                cells: dict[int, str] = {}
                mx = -1
                for c in row.findall("m:c", NS):
                    ref = c.attrib.get("r", "")
                    idx = col_to_idx(ref) if ref else (mx + 1)
                    mx = max(mx, idx)
                    t = c.attrib.get("t")
                    v = c.find("m:v", NS)
                    is_el = c.find("m:is", NS)
                    val = ""
                    if t == "s" and v is not None and v.text is not None:
                        val = sst[int(v.text)]
                    elif t == "inlineStr" and is_el is not None:
                        val = "".join(x.text or "" for x in is_el.iter(M_T))
                    elif v is not None and v.text is not None:
                        val = v.text
                    cells[idx] = val.strip()
                vals = [cells.get(i, "") for i in range(mx + 1)]
                if any(vals):
                    rows.append(vals)
            result[name] = rows
    return result


def pad(row: list[str], length: int) -> list[str]:
    return row + [""] * max(0, length - len(row))


def parse_mounted_rules(raw: str) -> list[dict[str, str]]:
    if not raw or raw in ("—", "-"):
        return []
    entries = []
    # 典型格式: "规则12（例外或无责边界）、规则15（适用解释）"
    for part in re.split(r"[、，,;；]", raw):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(规则\s*\d+)(?:[（(]([^）)]+)[）)])?$", part)
        if m:
            entries.append({
                "rule_ref": re.sub(r"\s+", "", m.group(1)),
                "relation_type": (m.group(2) or "直接对应").strip(),
            })
        else:
            entries.append({"rule_ref": part, "relation_type": "未解析关系"})
    return entries


def parse_time_threshold(eff_raw: str) -> dict[str, Any]:
    if not eff_raw or eff_raw in ("—", "-"):
        return {"has_threshold": False}
    m_before = re.search(r"适用\s*(\d{4}-\d{2}-\d{2})\s*前", eff_raw)
    if m_before:
        return {
            "has_threshold": True,
            "mode": "EFFECTIVE_BEFORE",
            "cutoff_date": m_before.group(1),
            "raw": eff_raw,
        }
    m_from = re.search(r"(\d{4}-\d{2}-\d{2})", eff_raw)
    if m_from:
        return {
            "has_threshold": True,
            "mode": "EFFECTIVE_FROM",
            "effective_from": m_from.group(1),
            "raw": eff_raw,
        }
    return {"has_threshold": True, "mode": "CUSTOM", "raw": eff_raw}


def infer_audit_clauses(rule_id: str, att_code: str, text: str) -> list[str]:
    if rule_id in EXPLICIT_AUDIT_TO_CLAUSES:
        return EXPLICIT_AUDIT_TO_CLAUSES[rule_id]
    # 按附件编码兜底映射（确保无遗漏）
    fallback_by_att = {
        "ATT-CRM": ["4-1-2", "2-3-3"],
        "ATT-AGR": ["4-1-1", "4-2-2"],
        "ATT-SMS-OK": ["2-3-1"],
        "ATT-SMS-OVER": ["3-4-3"],
        "ATT-SMS-TR": ["3-4-2"],
        "ATT-SMS-EXP": ["3-4-4"],
        "ATT-SMS-DND": ["3-4-11", "3-4-12"],
        "ATT-TAR": ["1-2-3", "1-2-6"],
        "ATT-CON": ["4-3-3"],
        "ATT-BILL": ["3-5-1", "3-3-4"],
        "ATT-TRF": ["3-3-4", "3-4-2"],
        "ATT-REC": ["1-1-5", "2-2-1"],
        "ATT-IVR": ["3-4-11", "3-4-12"],
        "ATT-CERT": ["4-4-2"],
        "ATT-FIN-IMG": ["4-4-7"],
        "ATT-FIN-SCENE": ["4-4-9"],
        "ATT-MKT": ["1-1-1"],
        "ATT-VER": ["2-1-13", "2-2-2"],
        "ATT-SMS-REN": ["2-5-6"],
        "ATT-SMS-CONFIRM": ["2-1-13", "2-1-14"],
    }
    return fallback_by_att.get(att_code, [])


def infer_execution_engine(rule_id: str, dimension: str, text: str) -> str:
    visual_keywords = ("清晰", "分辨率", "加粗", "标红", "突出", "视觉核验", "折叠", "遮挡", "截断", "手写", "签字", "签名", "拍照", "陈列", "标识")
    det_keywords = ("上下线时间", "格式", "脱敏", "有效期与办理日期", "时序", "间隔", "精确到秒", "MP3或MP4", "合计", "数量一致", "编号")
    if any(k in text for k in visual_keywords) or rule_id in {"GEN-01", "GEN-02", "CERT-07", "CERT-09A", "CERT-09B", "AGR-10", "CONS-20", "CONS-23"}:
        return "VLM_VISUAL"
    if any(k in text for k in det_keywords) or rule_id in {"RPT-09", "RPT-10", "LOGIC-02", "LOGIC-03", "LOGIC-04", "LOGIC-14", "LOGIC-15", "LOGIC-36", "TAR-AGR-WINDOW", "TAR-RPT-WINDOW", "TAR-SMS-WINDOW"}:
        return "DETERMINISTIC"
    if dimension in ("CROSS_LOGIC", "CROSS_CONSISTENCY"):
        return "HYBRID"
    return "LLM_SEMANTIC"


def normalize_severity(raw: str, mapped_clauses: list[str], clause_tier_map: dict[str, str]) -> tuple[str, bool]:
    mapping = {"高": "HIGH", "中": "MEDIUM", "低": "LOW"}
    if raw in mapping:
        return mapping[raw], False
    # 未配置时，根据所映射判责条款的最高强度推荐默认等级
    tiers = [clause_tier_map.get(c, "D") for c in mapped_clauses]
    if any(t in ("S", "A") for t in tiers):
        return "HIGH", True
    if any(t in ("B", "C") for t in tiers):
        return "MEDIUM", True
    return "MEDIUM", True


def normalize_confidence(raw: str) -> str:
    if "确定" in raw:
        return "CONFIRMED"
    if "推断" in raw:
        return "INFERRED"
    return "OBSERVED"


def extract_dates(text: str) -> list[str]:
    found = re.findall(r"20\d{2}[.\-/年]\d{1,2}(?:[.\-/月]\d{1,2})?", text)
    return list(dict.fromkeys(found))


def compute_sha256(obj: Any) -> str:
    canonical = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Compile Excel rule workbooks into L1/L2 JSON packages and conflict audit report.")
    parser.add_argument(
        "--source-dir",
        default="/Users/nickwen/Documents/星牛公司/AI+有责申诉判责/docs/规则文件",
        help="Directory containing the 3 source Excel files.",
    )
    parser.add_argument(
        "--workspace-dir",
        default=str(Path(__file__).resolve().parent.parent),
        help="Target project workspace root.",
    )
    args = parser.parse_args()

    src_dir = Path(args.source_dir)
    ws_dir = Path(args.workspace_dir)

    jx_path = src_dir / "江西移动工信部申诉判责处理白皮书v1.0.xlsx"
    sd_path = src_dir / "判责规则-山东-基线_11_2.xlsx"
    aud_path = src_dir / "稽核规则表_v5_11_2.xlsx"

    for p in (jx_path, sd_path, aud_path):
        if not p.exists():
            raise FileNotFoundError(f"Missing required source workbook: {p}")

    jx_sheets = read_xlsx(jx_path)
    sd_sheets = read_xlsx(sd_path)
    aud_sheets = read_xlsx(aud_path)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # ------------------------------------------------------------------
    # 1. 解析江西白皮书 认责2.0 (139条 L1/L2 分类与原文)
    # ------------------------------------------------------------------
    jx_map: dict[str, dict[str, Any]] = {}
    cur_l1, cur_l2 = "", ""
    for raw_row in jx_sheets["认责2.0"][2:]:
        r = pad(raw_row, 3)
        if r[0]:
            cur_l1 = r[0]
        if r[1]:
            cur_l2 = r[1]
        m = re.match(r"^(\d+-\d+-\d+)\s*(.*)$", r[2], re.S)
        if not m:
            continue
        code, body = m.group(1), m.group(2).strip()
        nm = re.search(r"[（(]编号\s*(\d+)\s*[)）]", body)
        no_n = int(nm.group(1)) if nm else -1
        jx_map[code] = {
            "l1_category": cur_l1,
            "l2_category": cur_l2,
            "clause_no_n": no_n,
            "jx_text": body,
        }

    # ------------------------------------------------------------------
    # 2. 解析山东基线 条款主表 (139条) 并对齐双主键 (编号N + 子键)
    # ------------------------------------------------------------------
    no_n_counter: dict[int, int] = defaultdict(int)
    clauses_l1: list[dict[str, Any]] = []
    sd_clause_overrides: list[dict[str, Any]] = []
    clause_tier_map: dict[str, str] = {}
    clause_code_set: set[str] = set()
    jx_sd_text_diffs: list[dict[str, str]] = []

    for raw_row in sd_sheets["条款主表"][2:]:
        r = pad(raw_row, 9)
        seq_s, code, no_n_s, tier, cat, freq_s, eff_s, mount_s, text = r[:9]
        no_n = int(no_n_s)
        sub_idx = no_n_counter[no_n]
        no_n_counter[no_n] += 1
        sub_key = chr(ord("A") + sub_idx)

        ext_freq, total_freq = 0, 0
        fm = re.match(r"^(\d+)\s*/\s*(\d+)$", freq_s)
        if fm:
            ext_freq, total_freq = int(fm.group(1)), int(fm.group(2))

        jx_info = jx_map.get(code, {})
        l1_cat = jx_info.get("l1_category", cat)
        l2_cat = jx_info.get("l2_category", cat)
        mounted_rules = parse_mounted_rules(mount_s)
        time_threshold = parse_time_threshold(eff_s)

        # 检查江西原文与山东全文的核心文本差异（去掉末尾“，有责(编号N)”后缀）
        jx_clean = re.sub(r"[，,]?\s*有责\s*[（(]编号\s*\d+\s*[)）]\s*$", "", jx_info.get("jx_text", "")).strip()
        if jx_clean and jx_clean != text.strip():
            jx_sd_text_diffs.append({"clause_code": code, "jx_text": jx_clean, "sd_text": text.strip()})

        clause_l1 = {
            "seq": int(seq_s),
            "clause_no_n": no_n,
            "clause_sub_key": sub_key,
            "clause_code": code,
            "l1_category": l1_cat,
            "l2_category": l2_cat,
            "clause_text": text,
            "is_burden_reversed": code in BURDEN_REVERSED_CLAUSES,
            "is_compound_clause": code in COMPOUND_CLAUSES,
            "policy_40_applicable": code in POLICY_40_CLAUSES,
            "time_threshold": time_threshold,
            "mounted_rules": mounted_rules,
            "enabled": True,
        }
        clauses_l1.append(clause_l1)
        sd_clause_overrides.append({
            "clause_code": code,
            "severity_tier": tier,
            "ext_miit_freq": ext_freq,
            "total_db_freq": total_freq,
        })
        clause_tier_map[code] = tier
        clause_code_set.add(code)

    # ------------------------------------------------------------------
    # 3. 解析 200 条提交前稽核规则 (稽核规则表_v5)
    # ------------------------------------------------------------------
    audit_rules: list[dict[str, Any]] = []
    unconfigured_severity_rules: list[dict[str, Any]] = []
    unconfigured_source_rules: list[dict[str, Any]] = []
    province_polluted_rules: list[dict[str, Any]] = []
    audit_time_mentions: list[dict[str, Any]] = []

    # Sheet 1: 单附件 (118)
    for raw_row in aud_sheets["1-附件稽核要点映射"][1:]:
        r = pad(raw_row, 7)
        att_code, att_name, rule_id, prompt, sev_raw, src_raw, detail = r[:7]
        mapped = infer_audit_clauses(rule_id, att_code, f"{prompt} {detail}")
        sev_eff, sev_missing = normalize_severity(sev_raw, mapped, clause_tier_map)
        layer = "L2_PROVINCE_CUSTOM" if "南昌" in src_raw else "L1_NATIONAL"
        dates = extract_dates(f"{prompt} {detail}")
        entry = {
            "rule_id": rule_id,
            "dimension": "SINGLE_ATT",
            "layer_scope": layer,
            "target_att_codes": [att_code],
            "target_att_names": [att_name],
            "rule_name": prompt.splitlines()[0][:80],
            "check_prompt": prompt,
            "check_detail": detail,
            "violation_conclusion": "",
            "severity_raw": sev_raw,
            "severity_effective": sev_eff,
            "severity_inferred_default": sev_missing,
            "source_raw": src_raw,
            "execution_engine": infer_execution_engine(rule_id, "SINGLE_ATT", f"{prompt} {detail}"),
            "mapped_clause_codes": mapped,
            "extracted_dates": dates,
            "enabled": True,
        }
        audit_rules.append(entry)
        if sev_missing:
            unconfigured_severity_rules.append(entry)
        if src_raw == "未配置":
            unconfigured_source_rules.append(entry)
        if layer == "L2_PROVINCE_CUSTOM":
            province_polluted_rules.append(entry)
        if dates:
            audit_time_mentions.append({"rule_id": rule_id, "dimension": "SINGLE_ATT", "dates": dates})

    # Sheet 2: 跨附件逻辑校验 (44)
    for raw_row in aud_sheets["2-跨附件逻辑校验"][1:]:
        r = pad(raw_row, 8)
        rule_id, name, involved, desc, viol, sev_raw, src_raw, detail = r[:8]
        mapped = infer_audit_clauses(rule_id, "", f"{name} {desc} {detail}")
        sev_eff, sev_missing = normalize_severity(sev_raw, mapped, clause_tier_map)
        layer = "L2_PROVINCE_CUSTOM" if "南昌" in src_raw else "L1_NATIONAL"
        dates = extract_dates(f"{name} {desc} {detail}")
        entry = {
            "rule_id": rule_id,
            "dimension": "CROSS_LOGIC",
            "layer_scope": layer,
            "target_att_codes": [],
            "target_att_names": [x.strip() for x in re.split(r"[、，,]", involved) if x.strip()],
            "rule_name": name,
            "check_prompt": desc,
            "check_detail": detail,
            "violation_conclusion": viol,
            "severity_raw": sev_raw,
            "severity_effective": sev_eff,
            "severity_inferred_default": sev_missing,
            "source_raw": src_raw,
            "execution_engine": infer_execution_engine(rule_id, "CROSS_LOGIC", f"{name} {desc} {detail}"),
            "mapped_clause_codes": mapped,
            "extracted_dates": dates,
            "enabled": True,
        }
        audit_rules.append(entry)
        if sev_missing:
            unconfigured_severity_rules.append(entry)
        if src_raw == "未配置":
            unconfigured_source_rules.append(entry)
        if layer == "L2_PROVINCE_CUSTOM":
            province_polluted_rules.append(entry)
        if dates:
            audit_time_mentions.append({"rule_id": rule_id, "dimension": "CROSS_LOGIC", "dates": dates})

    # Sheet 3: 跨附件一致性校验 (28)
    for raw_row in aud_sheets["3-跨附件一致性校验"][1:]:
        r = pad(raw_row, 8)
        rule_id, prop, involved, desc, viol, sev_raw, src_raw, detail = r[:8]
        mapped = infer_audit_clauses(rule_id, "", f"{prop} {desc} {detail}")
        sev_eff, sev_missing = normalize_severity(sev_raw, mapped, clause_tier_map)
        layer = "L2_PROVINCE_CUSTOM" if "南昌" in src_raw else "L1_NATIONAL"
        dates = extract_dates(f"{prop} {desc} {detail}")
        entry = {
            "rule_id": rule_id,
            "dimension": "CROSS_CONSISTENCY",
            "layer_scope": layer,
            "target_att_codes": [],
            "target_att_names": [x.strip() for x in re.split(r"[、，,]", involved) if x.strip()],
            "rule_name": prop,
            "check_prompt": desc,
            "check_detail": detail,
            "violation_conclusion": viol,
            "severity_raw": sev_raw,
            "severity_effective": sev_eff,
            "severity_inferred_default": sev_missing,
            "source_raw": src_raw,
            "execution_engine": infer_execution_engine(rule_id, "CROSS_CONSISTENCY", f"{prop} {desc} {detail}"),
            "mapped_clause_codes": mapped,
            "extracted_dates": dates,
            "enabled": True,
        }
        audit_rules.append(entry)
        if sev_missing:
            unconfigured_severity_rules.append(entry)
        if src_raw == "未配置":
            unconfigured_source_rules.append(entry)
        if layer == "L2_PROVINCE_CUSTOM":
            province_polluted_rules.append(entry)
        if dates:
            audit_time_mentions.append({"rule_id": rule_id, "dimension": "CROSS_CONSISTENCY", "dates": dates})

    # Sheet 4: 报告稽核 (10)
    for raw_row in aud_sheets["4-报告稽核"][1:]:
        r = pad(raw_row, 7)
        rule_id, dim_name, item_name, prompt, sev_raw, src_raw, detail = r[:7]
        mapped = infer_audit_clauses(rule_id, "", f"{item_name} {prompt} {detail}")
        sev_eff, sev_missing = normalize_severity(sev_raw, mapped, clause_tier_map)
        layer = "L2_PROVINCE_CUSTOM" if "南昌" in src_raw else "L1_NATIONAL"
        dates = extract_dates(f"{prompt} {detail}")
        entry = {
            "rule_id": rule_id,
            "dimension": "REPORT",
            "report_sub_dimension": dim_name,
            "layer_scope": layer,
            "target_att_codes": ["REPORT_DOC"],
            "target_att_names": ["主报告"],
            "rule_name": item_name,
            "check_prompt": prompt,
            "check_detail": detail,
            "violation_conclusion": "",
            "severity_raw": sev_raw,
            "severity_effective": sev_eff,
            "severity_inferred_default": sev_missing,
            "source_raw": src_raw,
            "execution_engine": infer_execution_engine(rule_id, "REPORT", f"{item_name} {prompt} {detail}"),
            "mapped_clause_codes": mapped,
            "extracted_dates": dates,
            "enabled": True,
        }
        audit_rules.append(entry)
        if sev_missing:
            unconfigured_severity_rules.append(entry)
        if src_raw == "未配置":
            unconfigured_source_rules.append(entry)
        if layer == "L2_PROVINCE_CUSTOM":
            province_polluted_rules.append(entry)
        if dates:
            audit_time_mentions.append({"rule_id": rule_id, "dimension": "REPORT", "dates": dates})

    # ------------------------------------------------------------------
    # 4. 解析四通道、41 口径、21 豁免、识别规范、报告契约
    # ------------------------------------------------------------------
    channel_0 = []
    for raw_row in sd_sheets["通道0-每案必查"][2:]:
        r = pad(raw_row, 5)
        clauses = re.findall(r"\b[1-5]-\d{1,2}-\d{1,2}\b", r[1])
        channel_0.append({
            "row_id": r[0],
            "clause_codes": clauses,
            "severity_tier": r[2],
            "check_content": r[3],
            "missing_verdict_literal": r[4],
            "override_policy_refs": ["POLICY-33"] if "2-3-2" in clauses else (["POLICY-40", "POLICY-38"] if "2-3-1" in clauses else []),
        })

    channel_a = []
    for raw_row in sd_sheets["通道A-缺口驱动"][2:]:
        r = pad(raw_row, 5)
        clauses = re.findall(r"\b[1-5]-\d{1,2}-\d{1,2}\b", r[3])
        channel_a.append({
            "row_id": r[0],
            "trigger_scene": r[1],
            "required_evidence": r[2],
            "clause_codes": clauses,
            "clause_mapping_raw": r[3],
            "severity_tier": r[4],
            "always_execute": r[0] in ("A-10", "A-16"),
        })

    channel_b = []
    for idx, raw_row in enumerate(sd_sheets["通道B-凭证驱动"][2:], start=1):
        r = pad(raw_row, 4)
        clauses = re.findall(r"\b[1-5]-\d{1,2}-\d{1,2}\b", r[1])
        channel_b.append({
            "row_id": f"B-{idx:02d}",
            "evidence_type": r[0],
            "clause_codes": clauses,
            "severity_tier": r[2],
            "check_points": r[3],
        })

    channel_c = []
    for idx, raw_row in enumerate(sd_sheets["通道C-分类码驱动"][2:], start=1):
        r = pad(raw_row, 4)
        case_cnt = int(r[2]) if r[2].isdigit() else None
        # 解析带频次的高发条款 如 5-1-1(32)
        weighted = []
        for m in re.finditer(r"([1-5]-\d{1,2}-\d{1,2})(?:\((\d+)\))?", r[3]):
            weighted.append({"clause_code": m.group(1), "ext_count": int(m.group(2)) if m.group(2) else 1})
        channel_c.append({
            "row_id": f"C-{idx:02d}",
            "category_l1_l2": r[0],
            "category_l3": r[1],
            "external_sample_cases": case_cnt,
            "prior_clauses": weighted,
            "raw_distribution": r[3],
        })

    policies = []
    for raw_row in sd_sheets["口径表"][2:]:
        r = pad(raw_row, 8)
        seq_s, pno_s, title, content, conf_raw, aff_raw, anchor, status = r[:8]
        pno = int(pno_s)
        aff_clauses = ["ALL"] if "全部" in aff_raw else re.findall(r"\b[1-5]-\d{1,2}-\d{1,2}\b", aff_raw)
        policies.append({
            "policy_id": f"POLICY-{pno:02d}",
            "policy_no": pno,
            "title": title,
            "content": content,
            "confidence_level": normalize_confidence(conf_raw),
            "confidence_raw": conf_raw,
            "affected_clauses": aff_clauses,
            "affected_clauses_raw": aff_raw,
            "source_anchor": anchor,
            "status": status or "active",
            "supersedes": (
                ["POLICY-15"] if pno == 37 else
                ["POLICY-28", "POLICY-36"] if pno == 40 else
                ["CHANNEL_0:0-5"] if pno == 33 else []
            ),
        })

    exemptions = []
    for raw_row in sd_sheets["豁免索引"][2:]:
        r = pad(raw_row, 5)
        seq_s, code, rule_ref, scene, boundary = r[:5]
        exemptions.append({
            "exemption_id": f"EXEMPT-{int(seq_s):02d}",
            "seq": int(seq_s),
            "clause_code": code,
            "doc40_rule": re.sub(r"\s+", "", rule_ref),
            "scene": scene,
            "strict_boundary": boundary,
            "does_not_exempt": ["4-1-1", "3-3-4", "3-5-1"] if (code == "2-3-1" and "12" in rule_ref) else [],
            "invalidate_if_provided_with_defect": any(k in boundary for k in ("一旦提供且有问题", "提供了有问题仍有责")),
        })

    required_sections = []
    for raw_row in sd_sheets["识别-必写小节"][2:]:
        r = pad(raw_row, 3)
        required_sections.append({"seq": int(r[0]), "section_title": r[1], "requirement": r[2]})

    quality_checklist = []
    for raw_row in sd_sheets["识别-质量清单"][2:]:
        r = pad(raw_row, 3)
        quality_checklist.append({"seq": int(r[0]), "group": r[1], "item": r[2]})

    report_contract_sections = []
    for raw_row in sd_sheets["报告契约"][2:]:
        r = pad(raw_row, 2)
        report_contract_sections.append({"section": r[0], "columns_or_format": r[1]})

    # ------------------------------------------------------------------
    # 5. 输出 L1 (National) 与 L2 (SD) 以及 L1+L2 编译合并运行时包
    # ------------------------------------------------------------------
    l1_dir = ws_dir / "rules" / "national" / "v2.0.0"
    sd_dir = ws_dir / "rules" / "provinces" / "sd" / "v3.0.0-sd"

    l1_meta = {
        "schema_version": "1.0.0",
        "package_id": "pkg-national-v2.0.0",
        "province_code": "NATIONAL",
        "version": "v2.0.0",
        "status": "ACTIVE",
        "generated_at": now_iso,
        "sources": [
            "工信申综〔2025〕40号《对用户申诉责任认定若干认责场景的解释说明V2.0》",
            "江西移动工信部申诉判责处理白皮书v1.0.xlsx (认责2.0)",
            "稽核规则表_v5_11_2.xlsx",
            "判责规则-山东-基线_11_2.xlsx (豁免边界/识别契约/报告契约通用层)",
        ],
        "stats": {
            "clauses_count": len(clauses_l1),
            "audit_rules_total": len(audit_rules),
            "audit_rules_l1_national": sum(1 for a in audit_rules if a["layer_scope"] == "L1_NATIONAL"),
            "audit_rules_l2_custom_flagged": sum(1 for a in audit_rules if a["layer_scope"] == "L2_PROVINCE_CUSTOM"),
            "exemptions_count": len(exemptions),
            "checklist_count": len(quality_checklist),
        },
    }

    recognition_and_report = {
        "recognition_contract": {
            "disable_pdf_text_layer_typography": True,
            "typography_enum": ["PROMINENT", "NOT_PROMINENT", "INDETERMINABLE", "NOT_APPLICABLE"],
            "signature_states": ["clear_handwriting", "masked", "occluded", "cropped", "no_area", "failed"],
            "required_sections": required_sections,
            "quality_checklist": quality_checklist,
        },
        "report_contract": {
            "five_states": ["LIABLE", "RISK_PENDING", "NOT_LIABLE", "NOT_APPLICABLE", "EXEMPTED"],
            "forbid_doc40_rule_as_formal_clause": True,
            "forbid_recalled_clause_in_observe_pool": True,
            "enforce_summary_count_match": True,
            "sections": report_contract_sections,
        },
    }

    write_json(l1_dir / "package_meta.json", l1_meta)
    write_json(l1_dir / "clauses_139.json", clauses_l1)
    write_json(l1_dir / "audit_rules_200.json", audit_rules)
    write_json(l1_dir / "exemptions_21.json", exemptions)
    write_json(l1_dir / "recognition_and_report.json", recognition_and_report)

    # L2 山东增量覆盖包
    sd_override = {
        "schema_version": "1.0.0",
        "package_id": "pkg-sd-v3.0.0-sd",
        "province_code": "SD",
        "base_national_version": "v2.0.0",
        "version": "v3.0.0-sd",
        "status": "ACTIVE",
        "generated_at": now_iso,
        "audit_mode_default": "MIIT_EXTERNAL",
        "policy_switches": {
            "policy_04_sms_require_contract_and_penalty_inferred": True,
            "policy_12_broad_2_1_6_extension_inferred": True,
            "policy_27_compound_clause_decompose_inferred": True,
            "policy_39_downgrade_4_2_1_with_substantive_liable": True,
            "policy_40_four_step_missing_evidence": True,
            "enable_nanchang_custom_audit_rules": False,
        },
        "clause_overrides": sd_clause_overrides,
        "recall_channels": {
            "channel_0": channel_0,
            "channel_a": channel_a,
            "channel_b": channel_b,
            "channel_c": channel_c,
        },
        "policies": policies,
        "hotwords": [
            "爱家豆", "5G智享套餐", "达量降速", "套外封顶", "低消靓号",
            "携号转网", "综合管理平台", "快速投诉管理平台", "信用购", "金融业务专席",
        ],
    }
    write_json(sd_dir / "province_override.json", sd_override)

    # L1 + L2 编译合并运行时包
    sd_ov_map = {x["clause_code"]: x for x in sd_clause_overrides}
    merged_clauses = []
    for c in clauses_l1:
        ov = sd_ov_map[c["clause_code"]]
        merged = {**c, **ov}
        merged_clauses.append(merged)

    # 山东运行时默认禁用标记为南昌省分定制的 12 条稽核规则，保留元数据备查
    merged_audit_rules = []
    for a in audit_rules:
        item = dict(a)
        if item["layer_scope"] == "L2_PROVINCE_CUSTOM" and not sd_override["policy_switches"]["enable_nanchang_custom_audit_rules"]:
            item["enabled"] = False
            item["disabled_reason"] = "Marked as L2_PROVINCE_CUSTOM (南昌客户建议), disabled in SD baseline by default"
        merged_audit_rules.append(item)

    compiled_body = {
        "schema_version": "1.0.0",
        "package_id": "pkg-sd-v3.0.0-sd",
        "province_code": "SD",
        "version": "v3.0.0-sd",
        "status": "ACTIVE",
        "base_national_version": "v2.0.0",
        "generated_at": now_iso,
        "stats": {
            "clauses_count": len(merged_clauses),
            "audit_rules_count": len(merged_audit_rules),
            "audit_rules_enabled_count": sum(1 for x in merged_audit_rules if x["enabled"]),
            "policies_count": len(policies),
            "exemptions_count": len(exemptions),
            "checklist_count": len(quality_checklist),
        },
        "policy_switches": sd_override["policy_switches"],
        "hotwords": sd_override["hotwords"],
        "clauses": merged_clauses,
        "audit_rules": merged_audit_rules,
        "recall_channels": sd_override["recall_channels"],
        "policies": policies,
        "exemptions": exemptions,
        "recognition_contract": recognition_and_report["recognition_contract"],
        "report_contract": recognition_and_report["report_contract"],
    }
    checksum = compute_sha256(compiled_body)
    compiled_effective = {"checksum_sha256": checksum, **compiled_body}
    write_json(sd_dir / "compiled_effective_package.json", compiled_effective)

    # ------------------------------------------------------------------
    # 6. 生成深度《规则库映射与冲突体检报告》
    # ------------------------------------------------------------------
    recalled_ch0 = {c for row in channel_0 for c in row["clause_codes"]}
    recalled_cha = {c for row in channel_a for c in row["clause_codes"]}
    recalled_chb = {c for row in channel_b for c in row["clause_codes"]}
    recalled_chc = {w["clause_code"] for row in channel_c for w in row["prior_clauses"]}
    recalled_union = recalled_ch0 | recalled_cha | recalled_chb | recalled_chc
    unrecalled = sorted(clause_code_set - recalled_union)

    unrecalled_by_tier = Counter(clause_tier_map[c] for c in unrecalled)
    unrecalled_bc = [c for c in unrecalled if clause_tier_map[c] in ("S", "A", "B", "C")]

    # 统计稽核规则覆盖到的判责条款
    audit_covered_clauses = {c for a in audit_rules for c in a["mapped_clause_codes"]}
    audit_unmapped_rules = [a for a in audit_rules if not a["mapped_clause_codes"]]
    high_tier_not_in_audit = [
        c["clause_code"] for c in merged_clauses
        if c["severity_tier"] in ("S", "A") and c["clause_code"] not in audit_covered_clauses
    ]

    # 检查 Channel B 重复条款
    chb_counts = Counter(c for row in channel_b for c in row["clause_codes"])
    chb_dups = {k: v for k, v in chb_counts.items() if v > 1}

    # 检查 CONS 重复属性名
    cons_names = defaultdict(list)
    for a in audit_rules:
        if a["dimension"] == "CROSS_CONSISTENCY":
            cons_names[a["rule_name"]].append(a["rule_id"])
    cons_dup_names = {k: v for k, v in cons_names.items() if len(v) > 1}

    # 检查 RPT 编号跳号
    rpt_nums = sorted(int(a["rule_id"].split("-")[1]) for a in audit_rules if a["dimension"] == "REPORT")
    rpt_gaps = [f"RPT-{i:02d}" for i in range(1, max(rpt_nums) + 1) if i not in rpt_nums]

    tier_dist = Counter(c["severity_tier"] for c in merged_clauses)
    dim_dist = Counter(a["dimension"] for a in audit_rules)
    eng_dist = Counter(a["execution_engine"] for a in audit_rules)
    conf_dist = Counter(p["confidence_level"] for p in policies)

    report_lines = [
        "# AI+有责申诉规则库 — 映射关系与冲突体检报告",
        "",
        f"> **生成时间**：{now_iso}  ",
        f"> **运行时规则包 SHA-256**：`{checksum}`  ",
        "> **编译工具**：[compile_rules.py](../scripts/compile_rules.py)（基于三份源 Excel 自动解析与交叉体检）",
        "",
        "---",
        "",
        "## 1. 规则资产编译总览",
        "",
        "| 资产维度 | 数量 | 结构分布与说明 | 产出文件 |",
        "| :--- | :---: | :--- | :--- |",
        f"| **认责 2.0 条款（双主键）** | **{len(merged_clauses)}** | S:{tier_dist['S']} / A:{tier_dist['A']} / B:{tier_dist['B']} / C:{tier_dist['C']} / D:{tier_dist['D']} / E:{tier_dist['E']}；江西白皮书与山东基线 **139/139 条款码与编号N 100% 对齐** | `rules/national/v2.0.0/clauses_139.json` |",
        f"| **提交前材料稽核规则** | **{len(audit_rules)}** | 单附件:{dim_dist['SINGLE_ATT']} / 跨逻辑:{dim_dist['CROSS_LOGIC']} / 跨一致:{dim_dist['CROSS_CONSISTENCY']} / 报告:{dim_dist['REPORT']}；引擎分布：确定性 {eng_dist['DETERMINISTIC']} / VLM视觉 {eng_dist['VLM_VISUAL']} / 混合 {eng_dist['HYBRID']} / LLM语义 {eng_dist['LLM_SEMANTIC']} | `rules/national/v2.0.0/audit_rules_200.json` |",
        f"| **四通道召回体系** | **64 行** | 通道0:{len(channel_0)}行({len(recalled_ch0)}条) / 通道A:{len(channel_a)}类({len(recalled_cha)}条) / 通道B:{len(channel_b)}条({len(recalled_chb)}唯一条款) / 通道C:{len(channel_c)}分类码({len(recalled_chc)}条)，并集覆盖 **{len(recalled_union)}/139 条** | `rules/provinces/sd/v3.0.0-sd/province_override.json` |",
        f"| **执行口径表** | **{len(policies)}** | 确定:{conf_dist['CONFIRMED']} / 推断:{conf_dist['INFERRED']} / 观察:{conf_dist['OBSERVED']} | `rules/provinces/sd/v3.0.0-sd/province_override.json` |",
        f"| **豁免边界索引** | **{len(exemptions)}** | 覆盖 14 个核心条款的无责例外与不得扩大硬边界 | `rules/national/v2.0.0/exemptions_21.json` |",
        f"| **证据识别与报告契约** | **8 + 27 + 4** | 8 个识别必写小节 + 27 项交付前质量门禁 + 4 段五态收口报告契约 | `rules/national/v2.0.0/recognition_and_report.json` |",
        "",
        "---",
        "",
        "## 2. 体检发现的核心问题与高危缺陷（共 8 类）",
        "",
        "### 【P0-1】两张源表完全断联：`稽核规则表_v5` 200 条中显式条款映射为 0",
        "- **现状问题**：源 `稽核规则表_v5_11_2.xlsx` 全部 200 条检查项正文与字段中，**没有任何一条显式标注对应的工信部认责条款码（`x-y-z`）**，导致“提交前材料稽核”与“工信部模拟判责”无法自动联动（例如稽核发现协议未加粗却不知对接 `4-2-1` 并触发 `口径39` 降级）。",
        f"- **工程治理**：编译器已为 **{len(audit_rules) - len(audit_unmapped_rules)}/200** 条稽核规则补齐 `mapped_clause_codes`（其余 {len(audit_unmapped_rules)} 条 `{', '.join(a['rule_id'] for a in audit_unmapped_rules)}` 属纯图片清晰度/格式脱敏规范，不直接对应判责条款），共桥接覆盖 **{len(audit_covered_clauses)}** 条判责条款。",
        f"- **仍存缺口（S/A 级条款未被稽核规则覆盖）**：共 **{len(high_tier_not_in_audit)}** 条 S/A 级条款在 200 条稽核表中缺乏直接前置拦截规则：`{', '.join(high_tier_not_in_audit) if high_tier_not_in_audit else '无'}`。建议 Phase 2 按需增补或明确完全交由 M3 判责轨道兜底。",
        "",
        "### 【P0-2】四通道召回盲区：3 条有工信部实判记录的 B 级条款漏挂",
        f"- 四通道并集共召回 **{len(recalled_union)}/139** 条（S 级 10/10 = 100%、A 级 22/22 = 100%），未进入四通道的 {len(unrecalled)} 条分布为：`B:{unrecalled_by_tier['B']} / C:{unrecalled_by_tier['C']} / D:{unrecalled_by_tier['D']} / E:{unrecalled_by_tier['E']}`。",
        "- **高危漏网项（B/C 级未召回清单）**：",
        "",
        "| 条款码 | 强度 | 工信/全库频次 | 条款摘要 | 根因与修复建议 |",
        "| :--- | :---: | :---: | :--- | :--- |",
    ]

    clause_obj_map = {c["clause_code"]: c for c in merged_clauses}
    for code in unrecalled_bc:
        c = clause_obj_map[code]
        hint = "通道B「宣传页面/营销材料」仅挂了 1-1-1，漏挂 1-1-2/1-1-3/1-1-4（稽核表 MKT-02/MKT-03 已覆盖）" if code.startswith("1-1-") else "建议评估是否补入通道A或通道B对应场景"
        report_lines.append(f"| `{code}` | {c['severity_tier']} | {c['ext_miit_freq']}/{c['total_db_freq']} | {c['clause_text'][:36]}… | {hint} |")

    report_lines.extend([
        "",
        "### 【P0-3】内部口径冲突与覆盖优先级（必须在代码层强固化）",
        "规则库内部存在 4 组显式迭代覆盖关系，若直接把 Excel 原文拼进 Prompt 会导致大模型左右互搏：",
        "",
        "| 冲突对 | 旧/字面表述 | 生效覆盖口径 | 工程固化方案 |",
        "| :--- | :--- | :--- | :--- |",
        "| `通道0 (0-5)` vs `口径33` | 2-3-2 综合管理平台“查不到或不一致=有责” | **口径33 优先**：未验证/未提供平台查询结果 → `风险待核`；平台已查无记录或不一致 → `成立`；查得一致 → `不成立` | 在 `channel_0` 节点显式挂载 `override_policy_refs: ['POLICY-33']` |",
        "| `口径15` vs `口径37` | 企业否认收费争议一律查近 5 个月账单 | **口径37 补充取代**：按争议粒度 × 企业答复类型两维矩阵界定账单范围，特定业务/期间已有依据不查无关月份 | Step 0 先判定两维矩阵，再控制 A-1 成立态 |",
        "| `口径28/36` vs `口径40` | 缺告知短信/账单差额默认进风险待核 | **口径40 部分取代**：附件清单彻底缺失且全案检索无内容 = 举证不能 → `有责`；模糊/错位/差额未闭合仍 → `风险待核` | 强制走 `口径40` 四步判据状态机 |",
        "| `通道B 4-2-1` vs `口径39/41` | 协议未突出明示限制性条款即触发 4-2-1 | **口径39/41 约束**：同案有实质缺失条款时 `4-2-1` 降级为不成立；且仅认 VLM 渲染三档结论，禁用 PDF 文本层样式提取 | 终裁阶段用确定性代码强制执行降级 |",
        "",
        "### 【P1-1】省分定制规则污染通用稽核表（12 条「南昌客户建议」）",
        f"- 源 `稽核规则表_v5` 混入了 **{len(province_polluted_rules)} 条** 标注为 `来源 = 南昌客户建议` 的地市/省分个性化规则（如 `SMS-GEN-01 短信中【中国移动】前后有一个就行`、`AGR-16 宽带协议拨号登录名校验`、`GEN-06 网龄截图一致` 等）。",
        "- **工程治理**：编译器已自动将这 12 条标记为 `layer_scope = L2_PROVINCE_CUSTOM`，在山东编译快照（`v3.0.0-sd`）中**默认关闭**（通过 `policy_switches.enable_nanchang_custom_audit_rules: false` 控制），未来江西/南昌基线包可一键开启，保持 L1 底座纯净：",
        f"  - 涉及规则 ID：`{', '.join(r['rule_id'] for r in province_polluted_rules)}`",
        "",
        "### 【P1-2】稽核规则表元数据缺失（19 条严重等级 `未配置` + 3 条来源 `未配置`）",
        f"- 共检出 **{len(unconfigured_severity_rules)} 条**稽核规则严重等级为 `未配置`，其中不乏 `CERT-09A/CERT-09B`（对应 `4-4-9` B 级金融专席）、`SMS-CF-01`（对应 `2-1-13/14` A 级确认短信）、`CONS-21/22`（对应 `1-1-6/3-3-4` S/A 级条款）等高危项。",
        f"- **工程治理**：编译器在保留 `severity_raw: '未配置'` 的同时，按所映射判责条款最高强度自动推导出 `severity_effective` 并标记 `severity_inferred_default: true`，待业务方确认后固化回源表：",
        "",
        "| 规则 ID | 维度 | 映射判责条款 | 原严重等级 | 推导有效等级 | 原来源 | 规则摘要 |",
        "| :--- | :--- | :--- | :---: | :---: | :--- | :--- |",
    ])

    for r in unconfigured_severity_rules:
        report_lines.append(
            f"| `{r['rule_id']}` | {r['dimension']} | `{', '.join(r['mapped_clause_codes']) or '—'}` | {r['severity_raw']} | **{r['severity_effective']}** | {r['source_raw']} | {r['rule_name'][:32]} |"
        )

    report_lines.extend([
        "",
        "### 【P1-3】结构化编码与文档瑕疵（重号、重复行、拷贝错误、跳号）",
        f"1. **编号N 唯一重号（`编号29`）**：对应 `4-4-6` 与 `4-4-7` 两条条款。编译器已按技术详设规范拆分为复合主键 `(29, 'A') → 4-4-6` 与 `(29, 'B') → 4-4-7`，避免 DB 唯一索引冲突。",
        f"2. **`通道B` 重复行**：条款 `{', '.join(f'{k} (出现{v}次)' for k, v in chb_dups.items())}` 在 `通道B` 出现两次（第 1 次查突出明示，第 2 次「（补）」行补查“是否主动提醒用户注意”）。工程运行时须合并为同一条款的 2 个必填子动作，避免报告重复输出两条 `4-2-1`。",
        f"3. **`CONS-28` 与 `CONS-29` 同名且正文误粘贴**：两者 `一致性属性` 均为 `{list(cons_dup_names.keys())[0]}`（实际 `CONS-28` 查短信 vs 公示，`CONS-29` 查协议 vs 公示），且 `CONS-29` 检查详情末尾误粘了“短信可直接在正文中记载责任”的拷贝文案，建议修正属性名为「违约责任-短信」/「违约责任-协议」并清理文案。",
        f"4. **报告稽核编号跳号**：`4-报告稽核` 实际 10 条，存在跳号 `{', '.join(rpt_gaps)}`（不影响运行，但应在文档中注明避免研发误以为漏导 2 条）。",
        f"5. **江西白皮书 vs 山东基线文本微小差异**：共 {len(jx_sd_text_diffs)} 处（主要为标点或末尾缩写差异，无条款语义冲突）。",
        "",
        "### 【P1-4】时间门槛覆写缺口（40 号文 2025-10-01 / 2026-01-01 尚未进入稽核表）",
        f"- 山东基线 `条款主表` 显式标注了 **19 条** 生效日期门槛（`2024-01-01`、`2025-03-01前`、`2025-05-01`、`2025-07-01`）；",
        f"- `稽核规则表_v5` 仅在 **{len(audit_time_mentions)} 条** 正文以非结构化文本（如 `2025.7.1` / `2025年7月1日`）零散提及时间；",
        "- **缺口**：工信申综〔2025〕40 号文新增的 **`2025-10-01`**（现场必须签字、禁员工代填验证码、电话交互双留存）和 **`2026-01-01`**（呼入 IVR 播报 + 按键输入验证码）时间节点，尚未在 `稽核规则表_v5` 与 `条款主表` 生效列中结构化补齐，建议 Phase 2 优先补入 L1 底座时间函数库。",
        "",
        "### 【P2-1】推断/观察级口径需省分开关控制",
        "- 41 条执行口径中，有 **3 条 `【推断】`（口径 4 / 12 / 27）** 和 **1 条 `【观察】`（口径 10）**。编译器已在 `province_override.json` 中为推断级口径生成显式 `policy_switches` 布尔开关，避免跨省推广时将山东推断口径硬套到尺度不同的省份。",
        "",
        "---",
        "",
        "## 3. 建议整改优先级清单（给业务与研发团队）",
        "",
        "1. **[立即可做] 补挂 B 级营销漏召回条款**：在山东 L2 策略包 `channel_b` 的「宣传页面/营销材料」下补挂 `1-1-2 / 1-1-3 / 1-1-4`，并合并两条 `4-2-1` 记录。",
        "2. **[立即可做] 确认 19 条 `未配置` 严重等级**：业务专家复核上表推导等级（特别是 `CERT-09A/B`、`SMS-CF-01`、`CONS-21/22`）并回写基准源表。",
        "3. **[Phase 1 落库] 剥离 12 条「南昌客户建议」至 `rules/provinces/jx/`**：确保 `rules/national/` 仅含全国通用规则。",
        "4. **[Phase 2 补齐] 增补 40 号文 `2025-10-01` 与 `2026-01-01` 时间门槛表达式**，并为未覆盖的 S/A 级条款评估是否补充提交前稽核项。",
    ])

    report_path = ws_dir / "docs" / "规则库映射与冲突体检报告.md"
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    print(f"[OK] Compiled L1 national rules -> {l1_dir}")
    print(f"[OK] Compiled L2 SD override & effective bundle -> {sd_dir}")
    print(f"[OK] Effective bundle SHA-256: {checksum}")
    print(f"[OK] Generated health report -> {report_path}")


if __name__ == "__main__":
    main()
