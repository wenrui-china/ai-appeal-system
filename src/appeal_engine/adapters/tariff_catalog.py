"""
按「办理日期＋方案编码」回溯的历史资费公示库适配器（严格对齐 /design-principles 原则#2/#4 与红线#3）。

核心原则：
1. 先定省份再查库：严禁跨省混查（SD/JX/GZ 严格隔离）。
2. 先还原办理当时的事实：按「办理日期＋方案编码」命中当时有效的历史公示版本，严禁拿现行公示核查旧受理单。
3. 同一张受理单上的多项业务逐项核对，输出逐项结论。
4. 区分「未接入数据 (CATALOG_UNAVAILABLE)」与「确认不存在 (NOT_FOUND)」——未接入严禁误判公示缺失。
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from ..audit_checks import check_tariff_online_window
from ..models import ExternalVerifyResult, ExternalVerifyStatus

SCHEME_CODE_EXTRACT_RE = re.compile(
    r"(?:方案编号|资费编码|产品编码|资费编号)[：:\s“\"「]*([A-Za-z0-9_-]{5,24})"
    r"|(?<![A-Za-z0-9])(\d{2}[A-Z]{2}\d{5,10}|[A-Z]{2,4}\d{6,12})(?![A-Za-z0-9])"
)
QUOTED_TARIFF_NAME_RE = re.compile(
    r"[“\"「【]((?:【省】)?[\u4e00-\u9fa5A-Za-z0-9\-+()（）]{4,40}(?:套餐|档|宽带|组网包|回馈|活动|流量包|语音包|合约|智家包)[\u4e00-\u9fa5A-Za-z0-9\-+()（）]{0,20})[”\"」】]"
)
FEE_EXTRACT_RE = re.compile(r"(\d+(?:\.\d{1,2})?)\s*元(?:/月|每月|月费)?")


def _norm_code(code: str) -> str:
    return re.sub(r"\s+", "", (code or "").strip()).upper()


def _norm_name(name: str) -> str:
    s = re.sub(r"\s+", "", (name or "").strip())
    return s.replace("（", "(").replace("）", ")")


def _parse_optional_date(val: Any) -> date | None:
    if val is None or val == "":
        return None
    if isinstance(val, date):
        return val
    return date.fromisoformat(str(val).strip()[:10])


@dataclass(frozen=True)
class TariffCatalogRecord:
    """历史资费公示库单条版本快照记录。"""

    province_code: str
    scheme_code: str
    tariff_name: str
    online_date: date
    offline_date: date | None = None
    monthly_fee: float | None = None
    contract_months: int | None = None
    version_tag: str = "v1"
    source_ref: str = ""

    def covers_date(self, handle_date: date) -> bool:
        if handle_date < self.online_date:
            return False
        if self.offline_date is not None and handle_date > self.offline_date:
            return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "province_code": self.province_code,
            "scheme_code": self.scheme_code,
            "tariff_name": self.tariff_name,
            "online_date": self.online_date.isoformat(),
            "offline_date": self.offline_date.isoformat() if self.offline_date else None,
            "monthly_fee": self.monthly_fee,
            "contract_months": self.contract_months,
            "version_tag": self.version_tag,
            "source_ref": self.source_ref,
        }


@dataclass
class TariffLookupResult:
    """单项业务的历史资费公示核验结果。"""

    province_code: str
    handle_date: date | None
    query_code: str
    query_name: str
    query_monthly_fee: float | None
    # MATCH | TIME_WINDOW_VIOLATION | CODE_NAME_MISMATCH | FEE_MISMATCH | NOT_FOUND | CATALOG_UNAVAILABLE
    status: str
    detail: str
    matched_record: TariffCatalogRecord | None = None
    alternative_records: list[TariffCatalogRecord] = field(default_factory=list)
    rule_ids_triggered: list[str] = field(default_factory=list)

    @property
    def external_verify_status(self) -> ExternalVerifyStatus:
        if self.status == "MATCH":
            return ExternalVerifyStatus.HIT_MATCH
        if self.status == "CATALOG_UNAVAILABLE":
            return ExternalVerifyStatus.ADAPTER_UNAVAILABLE
        if self.status == "NOT_FOUND":
            return ExternalVerifyStatus.NOT_FOUND
        return ExternalVerifyStatus.HIT_MISMATCH

    def to_dict(self) -> dict[str, Any]:
        return {
            "province_code": self.province_code,
            "handle_date": self.handle_date.isoformat() if self.handle_date else None,
            "query_code": self.query_code,
            "query_name": self.query_name,
            "query_monthly_fee": self.query_monthly_fee,
            "status": self.status,
            "external_verify_status": self.external_verify_status.value,
            "detail": self.detail,
            "rule_ids_triggered": list(self.rule_ids_triggered),
            "matched_record": self.matched_record.to_dict() if self.matched_record else None,
            "alternative_records": [r.to_dict() for r in self.alternative_records],
        }


def extract_business_tariff_items(text: str) -> list[dict[str, Any]]:
    """从报告或凭证文本中确定性抽取可能涉及的多项业务（方案编号 / 资费名称 / 月费）。"""
    raw_text = text or ""
    codes: list[str] = []
    for m1, m2 in SCHEME_CODE_EXTRACT_RE.findall(raw_text):
        c = _norm_code(m1 or m2)
        if c and c not in codes:
            codes.append(c)

    names: list[str] = []
    for nm in QUOTED_TARIFF_NAME_RE.findall(raw_text):
        clean = nm.strip()
        if clean and clean not in names:
            names.append(clean)

    items: list[dict[str, Any]] = []
    if codes and names:
        max_len = max(len(codes), len(names))
        for i in range(max_len):
            code = codes[i] if i < len(codes) else (codes[0] if len(codes) == 1 else "")
            name = names[i] if i < len(names) else ""
            items.append({"scheme_code": code, "tariff_name": name, "monthly_fee": None})
    elif codes:
        for c in codes:
            items.append({"scheme_code": c, "tariff_name": "", "monthly_fee": None})
    elif names:
        for nm in names:
            fee_m = FEE_EXTRACT_RE.search(nm)
            items.append(
                {
                    "scheme_code": "",
                    "tariff_name": nm,
                    "monthly_fee": float(fee_m.group(1)) if fee_m else None,
                }
            )
    return items


class HistoricalTariffCatalog:
    """支持 JSON/CSV 快照加载与按（省份 + 办理日期 + 方案编码）精确历史回溯的资费公示库适配器。"""

    def __init__(self, records: list[TariffCatalogRecord] | None = None) -> None:
        self._records: list[TariffCatalogRecord] = list(records or [])

    @classmethod
    def from_json_file(cls, path: str | Path) -> HistoricalTariffCatalog:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        rows = raw.get("records", raw) if isinstance(raw, dict) else raw
        records = [
            TariffCatalogRecord(
                province_code=str(r["province_code"]).upper(),
                scheme_code=_norm_code(r["scheme_code"]),
                tariff_name=str(r["tariff_name"]).strip(),
                online_date=_parse_optional_date(r["online_date"]) or date(2020, 1, 1),
                offline_date=_parse_optional_date(r.get("offline_date")),
                monthly_fee=float(r["monthly_fee"]) if r.get("monthly_fee") is not None else None,
                contract_months=int(r["contract_months"]) if r.get("contract_months") is not None else None,
                version_tag=str(r.get("version_tag") or "v1"),
                source_ref=str(r.get("source_ref") or ""),
            )
            for r in rows
        ]
        return cls(records)

    @classmethod
    def from_csv_file(cls, path: str | Path) -> HistoricalTariffCatalog:
        records: list[TariffCatalogRecord] = []
        with Path(path).open("r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                records.append(
                    TariffCatalogRecord(
                        province_code=str(r["province_code"]).upper(),
                        scheme_code=_norm_code(r["scheme_code"]),
                        tariff_name=str(r["tariff_name"]).strip(),
                        online_date=_parse_optional_date(r["online_date"]) or date(2020, 1, 1),
                        offline_date=_parse_optional_date(r.get("offline_date")),
                        monthly_fee=float(r["monthly_fee"]) if r.get("monthly_fee") else None,
                        contract_months=int(r["contract_months"]) if r.get("contract_months") else None,
                        version_tag=str(r.get("version_tag") or "v1"),
                        source_ref=str(r.get("source_ref") or ""),
                    )
                )
        return cls(records)

    def has_province_data(self, province_code: str) -> bool:
        prov = (province_code or "").strip().upper()
        return any(r.province_code.upper() == prov for r in self._records)

    def _province_records(self, province_code: str) -> list[TariffCatalogRecord]:
        prov = (province_code or "").strip().upper()
        return [r for r in self._records if r.province_code.upper() == prov]

    @staticmethod
    def _pick_historical_version(
        candidates: list[TariffCatalogRecord],
        handle_date: date | None,
    ) -> tuple[TariffCatalogRecord | None, TariffCatalogRecord | None]:
        """
        优先返回覆盖 handle_date 的历史公示版本；
        若均未覆盖 handle_date，返回 (None, 最近上线版本) 供时间窗违规诊断。
        """
        if not candidates:
            return None, None
        ordered = sorted(candidates, key=lambda r: r.online_date)
        if handle_date is None:
            return ordered[-1], None
        covering = [r for r in ordered if r.covers_date(handle_date)]
        if covering:
            return covering[-1], None
        # 寻找与 handle_date 最邻近的历史版本以便输出精确上线/下线日对比
        closest = min(ordered, key=lambda r: abs((handle_date - r.online_date).days))
        return None, closest

    def verify_single_item(
        self,
        province_code: str,
        handle_date: date | None,
        scheme_code: str = "",
        tariff_name: str = "",
        monthly_fee: float | None = None,
    ) -> TariffLookupResult:
        prov = (province_code or "").strip().upper()
        q_code = _norm_code(scheme_code)
        q_name = (tariff_name or "").strip()
        prov_rows = self._province_records(prov)

        # 红线#3：该省份未接入历史公示库数据 -> 返回 CATALOG_UNAVAILABLE（绝不误判为公示未找到）
        if not prov_rows:
            return TariffLookupResult(
                province_code=prov,
                handle_date=handle_date,
                query_code=q_code,
                query_name=q_name,
                query_monthly_fee=monthly_fee,
                status="CATALOG_UNAVAILABLE",
                detail=f"省份 {prov} 尚未接入历史资费公示库快照（未接入数据，保留待核，不得直接判公示不存在）",
                rule_ids_triggered=["TAR-DB-NAME"],
            )

        code_hits = [r for r in prov_rows if q_code and _norm_code(r.scheme_code) == q_code]
        name_hits = [r for r in prov_rows if q_name and _norm_name(r.tariff_name) == _norm_name(q_name)]

        # 1) 编码与名称双向对应校验（优先检出“名称查得的编码 != 报告/凭证填写编码”）
        if q_code and q_name:
            if not code_hits and name_hits:
                name_valid, name_closest = self._pick_historical_version(name_hits, handle_date)
                ref_rec = name_valid or name_closest
                assert ref_rec is not None
                return TariffLookupResult(
                    province_code=prov,
                    handle_date=handle_date,
                    query_code=q_code,
                    query_name=q_name,
                    query_monthly_fee=monthly_fee,
                    status="CODE_NAME_MISMATCH",
                    detail=(
                        f"“{q_name}”按名称查得历史公示方案编号为“{ref_rec.scheme_code}”，"
                        f"与所填方案编号“{q_code}”不一致"
                    ),
                    matched_record=None,
                    alternative_records=[ref_rec],
                    rule_ids_triggered=["CONS-TAR-CODE"],
                )
            if code_hits and not any(_norm_name(r.tariff_name) == _norm_name(q_name) for r in code_hits):
                code_valid, code_closest = self._pick_historical_version(code_hits, handle_date)
                ref_rec = code_valid or code_closest
                assert ref_rec is not None
                return TariffLookupResult(
                    province_code=prov,
                    handle_date=handle_date,
                    query_code=q_code,
                    query_name=q_name,
                    query_monthly_fee=monthly_fee,
                    status="CODE_NAME_MISMATCH",
                    detail=(
                        f"方案编号“{q_code}”在历史公示库中对应资费名称为“{ref_rec.tariff_name}”，"
                        f"与所填名称“{q_name}”不一致"
                    ),
                    matched_record=ref_rec,
                    alternative_records=name_hits[:3],
                    rule_ids_triggered=["CONS-TAR-CODE"],
                )

        # 2) 按「办理日期＋编码（优先）/名称」锁定当时的历史公示版本
        candidates = code_hits if code_hits else name_hits
        if not candidates:
            label = f"方案编号“{q_code}”" if q_code else f"“{q_name}”"
            return TariffLookupResult(
                province_code=prov,
                handle_date=handle_date,
                query_code=q_code,
                query_name=q_name,
                query_monthly_fee=monthly_fee,
                status="NOT_FOUND",
                detail=f"{label}在 {prov} 省历史资费公示库中未找到对应公示记录",
                rule_ids_triggered=["TAR-DB-NAME"],
            )

        valid_rec, closest_rec = self._pick_historical_version(candidates, handle_date)
        if valid_rec is None and closest_rec is not None:
            win = check_tariff_online_window(
                "TAR-TIME-WINDOW",
                handle_date,
                closest_rec.online_date,
                closest_rec.offline_date,
            )
            return TariffLookupResult(
                province_code=prov,
                handle_date=handle_date,
                query_code=q_code,
                query_name=q_name or closest_rec.tariff_name,
                query_monthly_fee=monthly_fee,
                status="TIME_WINDOW_VIOLATION",
                detail=(
                    f"「{closest_rec.tariff_name}」（编号 {closest_rec.scheme_code}，版本 {closest_rec.version_tag}）"
                    f"核验未通过：{win.summary}"
                ),
                matched_record=None,
                alternative_records=[closest_rec],
                rule_ids_triggered=["TAR-TIME-WINDOW"],
            )

        assert valid_rec is not None
        # 3) 历史版本月费一致性核验（仅与办理当时生效版本比较，绝不与现行新版混淆）
        if monthly_fee is not None and valid_rec.monthly_fee is not None:
            if abs(float(monthly_fee) - float(valid_rec.monthly_fee)) > 0.01:
                return TariffLookupResult(
                    province_code=prov,
                    handle_date=handle_date,
                    query_code=q_code or valid_rec.scheme_code,
                    query_name=q_name or valid_rec.tariff_name,
                    query_monthly_fee=monthly_fee,
                    status="FEE_MISMATCH",
                    detail=(
                        f"办理当时（{handle_date.isoformat() if handle_date else '未指定日期'}）生效历史公示版本"
                        f"（{valid_rec.scheme_code}/{valid_rec.version_tag}）月费为 {valid_rec.monthly_fee:g} 元，"
                        f"与申报月费 {monthly_fee:g} 元不一致"
                    ),
                    matched_record=valid_rec,
                    rule_ids_triggered=["TAR-09"],
                )

        return TariffLookupResult(
            province_code=prov,
            handle_date=handle_date,
            query_code=q_code or valid_rec.scheme_code,
            query_name=q_name or valid_rec.tariff_name,
            query_monthly_fee=monthly_fee,
            status="MATCH",
            detail=(
                f"命中 {prov} 省历史公示版本 {valid_rec.scheme_code}（{valid_rec.version_tag}，"
                f"公示区间 {valid_rec.online_date.isoformat()} ~ "
                f"{valid_rec.offline_date.isoformat() if valid_rec.offline_date else '在售'}），要素一致"
            ),
            matched_record=valid_rec,
        )

    def verify_multi_business_items(
        self,
        province_code: str,
        handle_date: date | None,
        items: list[dict[str, Any]],
    ) -> list[TariffLookupResult]:
        """原则#4：同一张受理单上的多项业务逐项按「办理日期＋编码」核对历史公示。"""
        results: list[TariffLookupResult] = []
        for item in items:
            item_dt = _parse_optional_date(item.get("handle_date")) or handle_date
            fee_raw = item.get("monthly_fee")
            fee_val = float(fee_raw) if fee_raw is not None and fee_raw != "" else None
            results.append(
                self.verify_single_item(
                    province_code=province_code,
                    handle_date=item_dt,
                    scheme_code=str(item.get("scheme_code") or ""),
                    tariff_name=str(item.get("tariff_name") or ""),
                    monthly_fee=fee_val,
                )
            )
        return results

    def build_external_verify_result(
        self,
        province_code: str,
        handle_date: date | None,
        items: list[dict[str, Any]],
    ) -> tuple[ExternalVerifyResult, list[TariffLookupResult]]:
        """聚合多项业务核验结果为 M3 判责引擎（2-3-3）可直接消费的 ExternalVerifyResult。"""
        if not self.has_province_data(province_code):
            return (
                ExternalVerifyResult(
                    adapter_type="TARIFF_PUBLICITY",
                    status=ExternalVerifyStatus.ADAPTER_UNAVAILABLE,
                    platform_name=f"{province_code.upper()}省历史资费公示库",
                    detail=f"省份 {province_code.upper()} 暂未接入历史资费公示库数据",
                ),
                [],
            )
        if not items:
            return (
                ExternalVerifyResult(
                    adapter_type="TARIFF_PUBLICITY",
                    status=ExternalVerifyStatus.ADAPTER_UNAVAILABLE,
                    platform_name=f"{province_code.upper()}省历史资费公示库",
                    detail="材料中未抽取出明确的方案编号或资费名称，无法自动回溯历史公示",
                ),
                [],
            )

        item_results = self.verify_multi_business_items(province_code, handle_date, items)
        mismatches = [r for r in item_results if r.status in ("TIME_WINDOW_VIOLATION", "CODE_NAME_MISMATCH", "FEE_MISMATCH")]
        not_founds = [r for r in item_results if r.status == "NOT_FOUND"]

        if mismatches:
            return (
                ExternalVerifyResult(
                    adapter_type="TARIFF_PUBLICITY",
                    status=ExternalVerifyStatus.HIT_MISMATCH,
                    platform_name=f"{province_code.upper()}省历史资费公示库",
                    detail="；".join(r.detail for r in mismatches),
                ),
                item_results,
            )
        if not_founds:
            return (
                ExternalVerifyResult(
                    adapter_type="TARIFF_PUBLICITY",
                    status=ExternalVerifyStatus.NOT_FOUND,
                    platform_name=f"{province_code.upper()}省历史资费公示库",
                    detail="；".join(r.detail for r in not_founds),
                ),
                item_results,
            )
        return (
            ExternalVerifyResult(
                adapter_type="TARIFF_PUBLICITY",
                status=ExternalVerifyStatus.HIT_MATCH,
                platform_name=f"{province_code.upper()}省历史资费公示库",
                detail="；".join(r.detail for r in item_results),
            ),
            item_results,
        )
