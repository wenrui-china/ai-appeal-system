"""轻量级 SQLite 持久化层（存储上传工单、解析结果、逐附件规则判定、模拟判责与人工覆写留痕）。"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class WorkbenchStorage:
    """线程安全的轻量 SQLite 存储（单文件即开即用，表语义与 PostgreSQL DDL 对齐）。"""

    def __init__(self, db_path: str | Path, upload_root: str | Path) -> None:
        self.db_path = Path(db_path)
        self.upload_root = Path(upload_root)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.upload_root.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return closing(conn)

    def _init_schema(self) -> None:
        with self._connect() as conn:
            with conn:
                conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS uploaded_cases (
                    case_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    province_code TEXT NOT NULL DEFAULT 'SD',
                    audit_mode TEXT NOT NULL DEFAULT 'MIIT_EXTERNAL',
                    business_handle_date TEXT,
                    appeal_submitted_date TEXT,
                    report_filename TEXT NOT NULL DEFAULT '',
                    attachment_count INTEGER NOT NULL DEFAULT 0,
                    compliant_att_count INTEGER NOT NULL DEFAULT 0,
                    non_compliant_att_count INTEGER NOT NULL DEFAULT 0,
                    liable_count INTEGER NOT NULL DEFAULT 0,
                    risk_count INTEGER NOT NULL DEFAULT 0,
                    is_demo_preset INTEGER NOT NULL DEFAULT 0,
                    source_channel TEXT NOT NULL DEFAULT 'MIIT',
                    rule_package_version TEXT NOT NULL DEFAULT '',
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS case_files (
                    file_id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    original_filename TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (case_id) REFERENCES uploaded_cases(case_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS human_overrides (
                    override_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    case_id TEXT NOT NULL,
                    target_type TEXT NOT NULL DEFAULT 'CLAUSE',
                    target_code TEXT NOT NULL,
                    reason_tag TEXT NOT NULL,
                    reason_detail TEXT NOT NULL,
                    operator TEXT NOT NULL DEFAULT '客体部审核员',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (case_id) REFERENCES uploaded_cases(case_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_case_files_case_id ON case_files(case_id);
                CREATE INDEX IF NOT EXISTS idx_overrides_case_id ON human_overrides(case_id);
                """
            )
                # 兼容既有历史 DB：幂等补齐 is_demo_preset 与 source_channel 列（红线#6 真假数据硬隔离）
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(uploaded_cases)").fetchall()}
                if "is_demo_preset" not in cols:
                    conn.execute("ALTER TABLE uploaded_cases ADD COLUMN is_demo_preset INTEGER NOT NULL DEFAULT 0")
                if "source_channel" not in cols:
                    conn.execute("ALTER TABLE uploaded_cases ADD COLUMN source_channel TEXT NOT NULL DEFAULT 'MIIT'")

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def save_case_result(
        self,
        case_id: str,
        title: str,
        province_code: str,
        audit_mode: str,
        business_handle_date: str | None,
        appeal_submitted_date: str | None,
        report_filename: str,
        rule_package_version: str,
        result_payload: dict[str, Any],
    ) -> None:
        now = self._now_iso()
        att_audits = result_payload.get("attachment_audits", [])
        compliant_cnt = sum(1 for a in att_audits if a.get("overall_status") == "COMPLIANT")
        non_compliant_cnt = sum(1 for a in att_audits if a.get("overall_status") == "NON_COMPLIANT")
        counts = result_payload.get("liability_report", {}).get("counts", {})
        liable_cnt = int(counts.get("liable", 0))
        risk_cnt = int(counts.get("risk", 0))
        is_demo_preset = 1 if result_payload.get("is_showcase_restored") else 0
        source_channel = str(result_payload.get("source_channel") or "MIIT")

        with self._connect() as conn:
            with conn:
                existing = conn.execute(
                    "SELECT created_at FROM uploaded_cases WHERE case_id = ?", (case_id,)
                ).fetchone()
                created_at = existing["created_at"] if existing else now
                conn.execute(
                    """
                    INSERT INTO uploaded_cases (
                        case_id, title, province_code, audit_mode,
                        business_handle_date, appeal_submitted_date,
                        report_filename, attachment_count,
                        compliant_att_count, non_compliant_att_count,
                        liable_count, risk_count, is_demo_preset, source_channel,
                        rule_package_version, result_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(case_id) DO UPDATE SET
                        title = excluded.title,
                        province_code = excluded.province_code,
                        audit_mode = excluded.audit_mode,
                        business_handle_date = excluded.business_handle_date,
                        appeal_submitted_date = excluded.appeal_submitted_date,
                        report_filename = excluded.report_filename,
                        attachment_count = excluded.attachment_count,
                        compliant_att_count = excluded.compliant_att_count,
                        non_compliant_att_count = excluded.non_compliant_att_count,
                        liable_count = excluded.liable_count,
                        risk_count = excluded.risk_count,
                        is_demo_preset = excluded.is_demo_preset,
                        source_channel = excluded.source_channel,
                        rule_package_version = excluded.rule_package_version,
                        result_json = excluded.result_json,
                        updated_at = excluded.updated_at
                    """,
                    (
                        case_id,
                        title,
                        province_code,
                        audit_mode,
                        business_handle_date,
                        appeal_submitted_date,
                        report_filename,
                        len(att_audits),
                        compliant_cnt,
                        non_compliant_cnt,
                        liable_cnt,
                        risk_cnt,
                        is_demo_preset,
                        source_channel,
                        rule_package_version,
                        json.dumps(result_payload, ensure_ascii=False),
                        created_at,
                        now,
                    ),
                )

    def register_file(
        self,
        file_id: str,
        case_id: str,
        role: str,
        original_filename: str,
        media_type: str,
        stored_path: str | Path,
        size_bytes: int,
    ) -> None:
        now = self._now_iso()
        with self._connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO case_files (
                        file_id, case_id, role, original_filename,
                        media_type, stored_path, size_bytes, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        file_id,
                        case_id,
                        role,
                        original_filename,
                        media_type,
                        str(stored_path),
                        int(size_bytes),
                        now,
                    ),
                )

    def get_file_record(self, case_id: str, file_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM case_files WHERE case_id = ? AND file_id = ?",
                (case_id, file_id),
            ).fetchone()
        return dict(row) if row else None

    def list_cases(self, limit: int = 30, include_demo: bool = True) -> list[dict[str, Any]]:
        where_sql = "" if include_demo else "WHERE is_demo_preset = 0"
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT case_id, title, province_code, source_channel, audit_mode,
                       business_handle_date, appeal_submitted_date,
                       report_filename, attachment_count,
                       compliant_att_count, non_compliant_att_count,
                       liable_count, risk_count, is_demo_preset,
                       rule_package_version, created_at, updated_at
                FROM uploaded_cases
                {where_sql}
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_real_case_metrics_summary(
        self,
        province_code: str | None = None,
        source_channel: str | None = None,
    ) -> dict[str, Any]:
        """红线#6：统计汇总严格排除 is_demo_preset=1 的复原演示工单，且强制输出省/渠道/样本量元数据。"""
        clauses = ["is_demo_preset = 0"]
        params: list[Any] = []
        if province_code:
            clauses.append("province_code = ?")
            params.append(province_code.upper())
        if source_channel:
            clauses.append("source_channel = ?")
            params.append(source_channel.upper())
        where_sql = " AND ".join(clauses)
        with self._connect() as conn:
            row = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS real_case_count,
                    SUM(CASE WHEN liable_count > 0 THEN 1 ELSE 0 END) AS liable_case_count,
                    SUM(CASE WHEN liable_count = 0 THEN 1 ELSE 0 END) AS non_liable_case_count,
                    COALESCE(SUM(attachment_count), 0) AS total_attachments
                FROM uploaded_cases
                WHERE {where_sql}
                """,
                params,
            ).fetchone()
            demo_cnt = conn.execute(
                "SELECT COUNT(*) AS cnt FROM uploaded_cases WHERE is_demo_preset = 1"
            ).fetchone()["cnt"]
        return {
            "province_code": (province_code or "ALL").upper(),
            "source_channel": (source_channel or "ALL").upper(),
            "real_case_count": int(row["real_case_count"] or 0),
            "liable_case_count": int(row["liable_case_count"] or 0),
            "non_liable_case_count": int(row["non_liable_case_count"] or 0),
            "total_attachments": int(row["total_attachments"] or 0),
            "excluded_demo_preset_count": int(demo_cnt or 0),
        }

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM uploaded_cases WHERE case_id = ?", (case_id,)
            ).fetchone()
            if not row:
                return None
            overrides = conn.execute(
                """
                SELECT override_id, target_type, target_code, reason_tag,
                       reason_detail, operator, created_at
                FROM human_overrides
                WHERE case_id = ?
                ORDER BY created_at DESC
                """,
                (case_id,),
            ).fetchall()
        payload = json.loads(row["result_json"])
        payload["overrides"] = [dict(o) for o in overrides]
        payload["created_at"] = row["created_at"]
        payload["updated_at"] = row["updated_at"]
        return payload

    def save_override(
        self,
        case_id: str,
        target_code: str,
        reason_tag: str,
        reason_detail: str,
        target_type: str = "CLAUSE",
        operator: str = "客体部审核员",
    ) -> dict[str, Any]:
        now = self._now_iso()
        with self._connect() as conn:
            with conn:
                cur = conn.execute(
                    """
                    INSERT INTO human_overrides (
                        case_id, target_type, target_code, reason_tag,
                        reason_detail, operator, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (case_id, target_type, target_code, reason_tag, reason_detail, operator, now),
                )
                override_id = cur.lastrowid
        return {
            "override_id": override_id,
            "case_id": case_id,
            "target_type": target_type,
            "target_code": target_code,
            "reason_tag": reason_tag,
            "reason_detail": reason_detail,
            "operator": operator,
            "created_at": now,
        }

    def delete_case(self, case_id: str) -> bool:
        with self._connect() as conn:
            with conn:
                cur = conn.execute("DELETE FROM uploaded_cases WHERE case_id = ?", (case_id,))
                return cur.rowcount > 0
