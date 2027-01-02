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

                CREATE TABLE IF NOT EXISTS report_drafts (
                    draft_id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    province_code TEXT NOT NULL DEFAULT 'SD',
                    source_channel TEXT NOT NULL DEFAULT 'MIIT',
                    report_type TEXT NOT NULL DEFAULT 'DETERMINATION',
                    review_status TEXT NOT NULL DEFAULT 'AI_DRAFT_PENDING_HUMAN_REVIEW',
                    title TEXT NOT NULL,
                    original_markdown TEXT NOT NULL,
                    edited_markdown TEXT NOT NULL,
                    edit_diff_ratio REAL NOT NULL DEFAULT 0.0,
                    handler_name TEXT NOT NULL DEFAULT '',
                    reviewer_name TEXT NOT NULL DEFAULT '',
                    review_note TEXT NOT NULL DEFAULT '',
                    draft_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (case_id) REFERENCES uploaded_cases(case_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS hq80_tickets (
                    ticket_id TEXT PRIMARY KEY,
                    province_code TEXT NOT NULL DEFAULT 'SD',
                    origin_type TEXT NOT NULL DEFAULT 'DIRECT_ESCALATION',
                    dispatch_date TEXT NOT NULL,
                    deadline_date TEXT NOT NULL,
                    sla_status TEXT NOT NULL DEFAULT 'ON_TRACK',
                    customer_satisfaction TEXT NOT NULL DEFAULT 'UNKNOWN',
                    review_status TEXT NOT NULL DEFAULT 'AI_DRAFT_PENDING_HUMAN_REVIEW',
                    title TEXT NOT NULL,
                    original_markdown TEXT NOT NULL,
                    edited_markdown TEXT NOT NULL,
                    edit_diff_ratio REAL NOT NULL DEFAULT 0.0,
                    handler_name TEXT NOT NULL DEFAULT '',
                    reviewer_name TEXT NOT NULL DEFAULT '',
                    review_note TEXT NOT NULL DEFAULT '',
                    ticket_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_case_files_case_id ON case_files(case_id);
                CREATE INDEX IF NOT EXISTS idx_overrides_case_id ON human_overrides(case_id);
                CREATE INDEX IF NOT EXISTS idx_report_drafts_case_id ON report_drafts(case_id);
                CREATE INDEX IF NOT EXISTS idx_hq80_deadline ON hq80_tickets(deadline_date);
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

    def save_report_draft(self, draft_payload: dict[str, Any]) -> None:
        now = self._now_iso()
        with self._connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO report_drafts (
                        draft_id, case_id, province_code, source_channel,
                        report_type, review_status, title,
                        original_markdown, edited_markdown, edit_diff_ratio,
                        handler_name, reviewer_name, review_note,
                        draft_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        draft_payload["draft_id"],
                        draft_payload["case_id"],
                        draft_payload.get("province_code", "SD"),
                        draft_payload.get("source_channel", "MIIT"),
                        draft_payload.get("report_type", "DETERMINATION"),
                        draft_payload.get("review_status", "AI_DRAFT_PENDING_HUMAN_REVIEW"),
                        draft_payload.get("title", ""),
                        draft_payload.get("draft_markdown", ""),
                        draft_payload.get("edited_markdown", draft_payload.get("draft_markdown", "")),
                        float(draft_payload.get("edit_diff_ratio", 0.0)),
                        str(draft_payload.get("handler_name", "")),
                        str(draft_payload.get("reviewer_name", "")),
                        str(draft_payload.get("review_note", "")),
                        json.dumps(draft_payload, ensure_ascii=False),
                        draft_payload.get("created_at") or now,
                        now,
                    ),
                )

    def list_report_drafts(self, case_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if case_id:
                rows = conn.execute(
                    """
                    SELECT draft_id, case_id, province_code, source_channel, report_type,
                           review_status, title, edit_diff_ratio, handler_name, reviewer_name,
                           created_at, updated_at
                    FROM report_drafts
                    WHERE case_id = ?
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (case_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT draft_id, case_id, province_code, source_channel, report_type,
                           review_status, title, edit_diff_ratio, handler_name, reviewer_name,
                           created_at, updated_at
                    FROM report_drafts
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def get_report_draft(self, draft_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM report_drafts WHERE draft_id = ?", (draft_id,)
            ).fetchone()
        if not row:
            return None
        payload = json.loads(row["draft_json"])
        payload["review_status"] = row["review_status"]
        payload["edited_markdown"] = row["edited_markdown"]
        payload["edit_diff_ratio"] = float(row["edit_diff_ratio"])
        payload["handler_name"] = row["handler_name"]
        payload["reviewer_name"] = row["reviewer_name"]
        payload["review_note"] = row["review_note"]
        payload["updated_at"] = row["updated_at"]
        return payload

    def update_report_draft_edit(
        self,
        draft_id: str,
        edited_markdown: str,
        edit_diff_ratio: float,
        handler_name: str,
    ) -> dict[str, Any] | None:
        existing = self.get_report_draft(draft_id)
        if not existing:
            return None
        now = self._now_iso()
        existing["edited_markdown"] = edited_markdown
        existing["edit_diff_ratio"] = round(float(edit_diff_ratio), 4)
        existing["review_status"] = "HANDLER_EDITED"
        existing["handler_name"] = handler_name
        existing["updated_at"] = now
        with self._connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE report_drafts
                    SET edited_markdown = ?, edit_diff_ratio = ?,
                        review_status = 'HANDLER_EDITED', handler_name = ?,
                        draft_json = ?, updated_at = ?
                    WHERE draft_id = ?
                    """,
                    (
                        edited_markdown,
                        existing["edit_diff_ratio"],
                        handler_name,
                        json.dumps(existing, ensure_ascii=False),
                        now,
                        draft_id,
                    ),
                )
        return existing

    def approve_report_draft(
        self,
        draft_id: str,
        reviewer_name: str,
        review_note: str = "",
    ) -> dict[str, Any] | None:
        existing = self.get_report_draft(draft_id)
        if not existing:
            return None
        now = self._now_iso()
        existing["review_status"] = "INTERNAL_APPROVED"
        existing["reviewer_name"] = reviewer_name
        existing["review_note"] = review_note
        existing["updated_at"] = now
        with self._connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE report_drafts
                    SET review_status = 'INTERNAL_APPROVED', reviewer_name = ?,
                        review_note = ?, draft_json = ?, updated_at = ?
                    WHERE draft_id = ?
                    """,
                    (
                        reviewer_name,
                        review_note,
                        json.dumps(existing, ensure_ascii=False),
                        now,
                        draft_id,
                    ),
                )
        return existing

    # ==================== v3.0 总部 80 践诺独立台账（与工信部表完全隔离） ====================
    def save_hq80_ticket(self, payload: dict[str, Any]) -> None:
        now = self._now_iso()
        with self._connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO hq80_tickets (
                        ticket_id, province_code, origin_type, dispatch_date, deadline_date,
                        sla_status, customer_satisfaction, review_status, title,
                        original_markdown, edited_markdown, edit_diff_ratio,
                        handler_name, reviewer_name, review_note, ticket_json,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        payload["ticket_id"],
                        payload.get("province_code", "SD"),
                        payload.get("origin_type", "DIRECT_ESCALATION"),
                        payload.get("dispatch_date", ""),
                        payload.get("deadline_date", ""),
                        payload.get("sla_status", "ON_TRACK"),
                        payload.get("customer_satisfaction", "UNKNOWN"),
                        payload.get("review_status", "AI_DRAFT_PENDING_HUMAN_REVIEW"),
                        payload.get("title", ""),
                        payload.get("draft_markdown", ""),
                        payload.get("edited_markdown", payload.get("draft_markdown", "")),
                        float(payload.get("edit_diff_ratio", 0.0)),
                        str(payload.get("handler_name", "")),
                        str(payload.get("reviewer_name", "")),
                        str(payload.get("review_note", "")),
                        json.dumps(payload, ensure_ascii=False),
                        payload.get("created_at") or now,
                        now,
                    ),
                )

    def list_hq80_tickets(self, province_code: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if province_code:
                rows = conn.execute(
                    """
                    SELECT ticket_id, province_code, origin_type, dispatch_date, deadline_date,
                           sla_status, customer_satisfaction, review_status, title,
                           edit_diff_ratio, handler_name, reviewer_name, created_at, updated_at
                    FROM hq80_tickets
                    WHERE province_code = ?
                    ORDER BY deadline_date ASC, updated_at DESC
                    LIMIT ?
                    """,
                    (province_code.upper(), limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT ticket_id, province_code, origin_type, dispatch_date, deadline_date,
                           sla_status, customer_satisfaction, review_status, title,
                           edit_diff_ratio, handler_name, reviewer_name, created_at, updated_at
                    FROM hq80_tickets
                    ORDER BY deadline_date ASC, updated_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def get_hq80_ticket(self, ticket_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM hq80_tickets WHERE ticket_id = ?", (ticket_id,)
            ).fetchone()
        if not row:
            return None
        payload = json.loads(row["ticket_json"])
        payload["review_status"] = row["review_status"]
        payload["edited_markdown"] = row["edited_markdown"]
        payload["edit_diff_ratio"] = float(row["edit_diff_ratio"])
        payload["handler_name"] = row["handler_name"]
        payload["reviewer_name"] = row["reviewer_name"]
        payload["review_note"] = row["review_note"]
        payload["updated_at"] = row["updated_at"]
        return payload

    def update_hq80_edit(
        self,
        ticket_id: str,
        edited_markdown: str,
        edit_diff_ratio: float,
        handler_name: str,
    ) -> dict[str, Any] | None:
        existing = self.get_hq80_ticket(ticket_id)
        if not existing:
            return None
        now = self._now_iso()
        existing["edited_markdown"] = edited_markdown
        existing["edit_diff_ratio"] = round(float(edit_diff_ratio), 4)
        existing["review_status"] = "HANDLER_EDITED"
        existing["handler_name"] = handler_name
        existing["updated_at"] = now
        with self._connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE hq80_tickets
                    SET edited_markdown = ?, edit_diff_ratio = ?,
                        review_status = 'HANDLER_EDITED', handler_name = ?,
                        ticket_json = ?, updated_at = ?
                    WHERE ticket_id = ?
                    """,
                    (
                        edited_markdown,
                        existing["edit_diff_ratio"],
                        handler_name,
                        json.dumps(existing, ensure_ascii=False),
                        now,
                        ticket_id,
                    ),
                )
        return existing

    def approve_hq80_ticket(
        self,
        ticket_id: str,
        reviewer_name: str,
        review_note: str = "",
    ) -> dict[str, Any] | None:
        existing = self.get_hq80_ticket(ticket_id)
        if not existing:
            return None
        now = self._now_iso()
        existing["review_status"] = "INTERNAL_APPROVED"
        existing["reviewer_name"] = reviewer_name
        existing["review_note"] = review_note
        existing["updated_at"] = now
        with self._connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE hq80_tickets
                    SET review_status = 'INTERNAL_APPROVED', reviewer_name = ?,
                        review_note = ?, ticket_json = ?, updated_at = ?
                    WHERE ticket_id = ?
                    """,
                    (
                        reviewer_name,
                        review_note,
                        json.dumps(existing, ensure_ascii=False),
                        now,
                        ticket_id,
                    ),
                )
        return existing
