"""L1+L2 编译规则包加载器（带 SHA-256 防篡改校验与双主键索引）。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class RulePackageIntegrityError(ValueError):
    """规则包完整性或 SHA-256 校验失败。"""


class ProvinceChannelRuleNotConfiguredError(ValueError):
    """原则#2：先定省份和渠道再选规则；严禁跨省或跨渠道静默套用未配置的规则包。"""


SUPPORTED_CHANNELS = frozenset({"MIIT", "HQ80", "10086"})


def resolve_province_rule_package(
    rules_root: str | Path,
    province_code: str,
    source_channel: str = "MIIT",
) -> Path:
    """
    严格按 (province_code, source_channel) 解析对应的编译规则包路径。
    - 严禁将山东工信部规则默认静默套用到江西/贵州或总部 80/10086 渠道。
    - 若目标省分/渠道尚未编译专属规则包，显式抛出 ProvinceChannelRuleNotConfiguredError。
    """
    prov = (province_code or "").strip().lower()
    ch = (source_channel or "MIIT").strip().upper()
    if ch not in SUPPORTED_CHANNELS:
        raise ProvinceChannelRuleNotConfiguredError(
            f"不支持的申诉渠道 '{source_channel}'，仅支持 {sorted(SUPPORTED_CHANNELS)}"
        )
    if ch != "MIIT":
        raise ProvinceChannelRuleNotConfiguredError(
            f"渠道 '{ch}'（如总部80践诺/10086难单）须使用独立规则与流程，严禁套用工信部(MIIT)规则包（原则#2）"
        )
    prov_dir = Path(rules_root) / "provinces" / prov
    if not prov_dir.exists():
        raise ProvinceChannelRuleNotConfiguredError(
            f"省份 '{province_code}' 尚未配置专属规则包目录 ({prov_dir})，严禁默认跨省套用其他省份规则（原则#2）"
        )
    candidates = sorted(prov_dir.glob("*/compiled_effective_package.json"))
    if not candidates:
        raise ProvinceChannelRuleNotConfiguredError(
            f"省份 '{province_code}' 目录下未找到已编译规则包 compiled_effective_package.json"
        )
    return candidates[-1]


def _compute_sha256(obj: Any) -> str:
    canonical = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CompiledRulePackage:
    package_id: str
    province_code: str
    version: str
    checksum_sha256: str
    policy_switches: dict[str, bool]
    clauses_by_code: dict[str, dict[str, Any]]
    clauses_by_dual_pk: dict[tuple[int, str], dict[str, Any]]
    audit_rules_by_id: dict[str, dict[str, Any]]
    policies_by_no: dict[int, dict[str, Any]]
    exemptions_by_clause: dict[str, list[dict[str, Any]]]
    recall_channels: dict[str, list[dict[str, Any]]]
    recognition_contract: dict[str, Any]
    report_contract: dict[str, Any]
    raw: dict[str, Any]

    def get_clause(self, clause_code: str) -> dict[str, Any]:
        if clause_code not in self.clauses_by_code:
            raise KeyError(f"Unknown clause_code: {clause_code}")
        return self.clauses_by_code[clause_code]

    def get_clause_by_dual_pk(self, clause_no_n: int, sub_key: str = "A") -> dict[str, Any]:
        pk = (clause_no_n, sub_key)
        if pk not in self.clauses_by_dual_pk:
            raise KeyError(f"Unknown dual primary key: {pk}")
        return self.clauses_by_dual_pk[pk]

    def switch_enabled(self, switch_name: str, default: bool = False) -> bool:
        return bool(self.policy_switches.get(switch_name, default))


def load_rule_package(path: str | Path, verify_checksum: bool = True) -> CompiledRulePackage:
    pkg_path = Path(path)
    if not pkg_path.exists():
        raise FileNotFoundError(f"Rule package not found: {pkg_path}")

    raw = json.loads(pkg_path.read_text(encoding="utf-8"))
    stored_hash = raw.get("checksum_sha256", "")
    if verify_checksum:
        body = {k: v for k, v in raw.items() if k != "checksum_sha256"}
        actual_hash = _compute_sha256(body)
        if stored_hash != actual_hash:
            raise RulePackageIntegrityError(
                f"SHA-256 mismatch for {pkg_path}: stored={stored_hash}, actual={actual_hash}"
            )

    clauses_by_code: dict[str, dict[str, Any]] = {}
    clauses_by_dual_pk: dict[tuple[int, str], dict[str, Any]] = {}
    for c in raw.get("clauses", []):
        code = c["clause_code"]
        pk = (int(c["clause_no_n"]), str(c["clause_sub_key"]))
        if code in clauses_by_code or pk in clauses_by_dual_pk:
            raise RulePackageIntegrityError(f"Duplicate clause definition: {code} / {pk}")
        clauses_by_code[code] = c
        clauses_by_dual_pk[pk] = c

    audit_rules_by_id = {a["rule_id"]: a for a in raw.get("audit_rules", [])}
    policies_by_no = {int(p["policy_no"]): p for p in raw.get("policies", [])}

    exemptions_by_clause: dict[str, list[dict[str, Any]]] = {}
    for ex in raw.get("exemptions", []):
        exemptions_by_clause.setdefault(ex["clause_code"], []).append(ex)

    return CompiledRulePackage(
        package_id=raw["package_id"],
        province_code=raw["province_code"],
        version=raw["version"],
        checksum_sha256=stored_hash,
        policy_switches=dict(raw.get("policy_switches", {})),
        clauses_by_code=clauses_by_code,
        clauses_by_dual_pk=clauses_by_dual_pk,
        audit_rules_by_id=audit_rules_by_id,
        policies_by_no=policies_by_no,
        exemptions_by_clause=exemptions_by_clause,
        recall_channels=raw.get("recall_channels", {}),
        recognition_contract=raw.get("recognition_contract", {}),
        report_contract=raw.get("report_contract", {}),
        raw=raw,
    )


class MultiProvinceRuleRegistry:
    """原则#2：多省独立编译规则包动态路由与缓存注册表（严禁跨省/跨渠道静默套用）。"""

    def __init__(self, rules_root: str | Path, verify_checksum: bool = True) -> None:
        self.rules_root = Path(rules_root)
        self.verify_checksum = verify_checksum
        self._cache: dict[tuple[str, str], CompiledRulePackage] = {}

    def get_package(self, province_code: str, source_channel: str = "MIIT") -> CompiledRulePackage:
        prov = (province_code or "").strip().upper()
        ch = (source_channel or "MIIT").strip().upper()
        key = (prov, ch)
        if key not in self._cache:
            pkg_path = resolve_province_rule_package(self.rules_root, prov, ch)
            self._cache[key] = load_rule_package(pkg_path, verify_checksum=self.verify_checksum)
        return self._cache[key]

    def list_configured_provinces(self) -> list[dict[str, Any]]:
        prov_root = self.rules_root / "provinces"
        if not prov_root.is_dir():
            return []
        out: list[dict[str, Any]] = []
        for sub in sorted(prov_root.iterdir()):
            if not sub.is_dir():
                continue
            code = sub.name.upper()
            try:
                pkg = self.get_package(code, "MIIT")
            except (ProvinceChannelRuleNotConfiguredError, FileNotFoundError):
                continue
            enabled_rules = sum(1 for r in pkg.audit_rules_by_id.values() if r.get("enabled", True))
            out.append(
                {
                    "province_code": pkg.province_code,
                    "province_label": pkg.raw.get("province_label") or pkg.province_code,
                    "deployment_stage": pkg.raw.get("deployment_stage") or "TRIAL",
                    "version": pkg.version,
                    "package_id": pkg.package_id,
                    "checksum_sha256": pkg.checksum_sha256,
                    "audit_rules_enabled": enabled_rules,
                    "policy_switches": pkg.policy_switches,
                    "supported_channels": ["MIIT"],
                }
            )
        return out
