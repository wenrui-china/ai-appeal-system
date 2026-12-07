"""OpenAI-Compatible VLM 视觉解析客户端（零外部依赖，严格对齐识别-必写小节契约）。"""

from __future__ import annotations

import base64
import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..models import (
    EvidenceArtifact,
    EvidenceStatus,
    SignatureState,
    TargetedReinspectionDirective,
    TypographyConclusion,
)


@dataclass(frozen=True)
class VLMConfig:
    base_url: str = "http://localhost:8000/v1"
    api_key: str = "EMPTY"
    model_name: str = "Qwen2.5-VL-72B-Instruct"
    timeout_seconds: int = 60
    temperature: float = 0.0


def build_vlm_recognition_prompt(declared_name: str, reinspection: TargetedReinspectionDirective | None = None) -> str:
    """生成严格对齐《识别-必写小节》与口径34/39/40/41 的结构化 VLM 提示词。"""
    base_prompt = (
        f"你正在执行中国移动工信部申诉举证材料视觉识别任务。附件声明名称：「{declared_name}」。\n"
        "严格遵循以下硬性规范，输出合法 JSON 对象：\n"
        "1. 【红框/标注强调内容】(red_box_notes)：若画面存在红框、红圈、高亮、箭头、手写批注，必须逐处列明。\n"
        "2. 【排版强调】(typography)：仅针对画面实际渲染视觉（严禁猜测文件属性），对协议/受理单限制性条款输出 "
        "PROMINENT(已突出明示：加粗/标红/着重号/下划线) / NOT_PROMINENT(未突出明示) / INDETERMINABLE(无法判断) / NOT_APPLICABLE。\n"
        "3. 【全文字转写】(full_verbatim_text)：逐字照录含错别字，不概括、不智能修正。\n"
        "4. 【证据要素】(extracted_elements)：提取业务名称、方案编号、资费、办理时间(精确到秒)、渠道、有效/失效期、违约责任、退订方式等。\n"
        "5. 【声称要素核对】(claimed_vs_visible)：门店照片/陈列类必写，逐项比对文件名声称要素 vs 画面实际可见要素，未见必须写「图中未见XX」。\n"
        "6. 【签名六态】(signature_state)：clear_handwriting / masked / occluded / cropped / no_area / failed / NOT_APPLICABLE。\n"
        "7. 【模糊数位候选】(uncertain_digits)：模糊数字须给出候选列表（如 1?3800 -> ['103800','183800']），不得只留问号。\n"
    )
    if reinspection is not None:
        base_prompt += (
            f"\n【定向复核指令 Loop {reinspection.loop_index}】\n"
            f"- 关联条款：{reinspection.clause_code}\n"
            f"- 重点核查缺失要素：{', '.join(reinspection.missing_elements)}\n"
            f"- 聚焦问题：{reinspection.focus_question}\n"
            "请仔细观察当前高清局部/整页图像并给出明确可见性结论。"
        )
    return base_prompt


def parse_vlm_json_to_artifact(
    raw_json: dict[str, Any],
    artifact_id: str,
    logical_index: int,
    declared_name: str,
    model_name: str,
    version: int = 1,
) -> EvidenceArtifact:
    """将 VLM 返回的结构化 JSON 强类型解析为 EvidenceArtifact，自动注入口径34/41护栏。"""
    status_raw = str(raw_json.get("status", "RECOGNIZED"))
    try:
        status = EvidenceStatus(status_raw)
    except ValueError:
        status = EvidenceStatus.RECOG_FAILED

    typo_raw = str(raw_json.get("typography", "NOT_APPLICABLE"))
    has_typo_section = "typography" in raw_json and typo_raw != "NOT_APPLICABLE"
    try:
        typography = TypographyConclusion(typo_raw)
    except ValueError:
        typography = TypographyConclusion.INDETERMINABLE

    sig_raw = str(raw_json.get("signature_state", "NOT_APPLICABLE"))
    try:
        signature_state = SignatureState(sig_raw)
    except ValueError:
        signature_state = SignatureState.FAILED

    extracted = dict(raw_json.get("extracted_elements", {}))
    # 口径34 自动注入签名不可核验提示
    if signature_state not in (SignatureState.CLEAR_HANDWRITING, SignatureState.NOT_APPLICABLE):
        extracted["signature_audit_warning"] = "签名身份不可核验，风险待核，提示人工审核"

    if raw_json.get("red_box_notes"):
        extracted["red_box_notes"] = raw_json["red_box_notes"]
    if raw_json.get("claimed_vs_visible"):
        extracted["claimed_vs_visible"] = raw_json["claimed_vs_visible"]
    if raw_json.get("uncertain_digits"):
        extracted["uncertain_digits"] = raw_json["uncertain_digits"]

    return EvidenceArtifact(
        artifact_id=artifact_id,
        logical_index=logical_index,
        declared_name=declared_name,
        status=status,
        content_types=list(raw_json.get("content_types", [])),
        full_verbatim_text=str(raw_json.get("full_verbatim_text", "")),
        typography=typography,
        has_typography_section=has_typo_section,
        signature_state=signature_state,
        recognition_mode="MODE_A_PIPELINE",
        model_name=model_name,
        version=version,
        extracted_elements=extracted,
        has_defect=bool(raw_json.get("has_defect", False)),
    )


class OpenAICompatibleVLMClient:
    """兼容 vLLM / SGLang / 昇腾 MindIE 的零依赖 VLM 客户端。"""

    def __init__(self, config: VLMConfig) -> None:
        self.config = config

    def recognize_image(
        self,
        image_path: str | Path,
        artifact_id: str,
        logical_index: int,
        declared_name: str,
        reinspection: TargetedReinspectionDirective | None = None,
        version: int = 1,
    ) -> EvidenceArtifact:
        img_bytes = Path(image_path).read_bytes()
        b64 = base64.b64encode(img_bytes).decode("ascii")
        prompt = build_vlm_recognition_prompt(declared_name, reinspection=reinspection)

        body = {
            "model": self.config.model_name,
            "temperature": self.config.temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    ],
                }
            ],
        }
        req = urllib.request.Request(
            url=f"{self.config.base_url.rstrip('/')}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.config.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.config.timeout_seconds) as resp:
            resp_json = json.loads(resp.read().decode("utf-8"))
        content_text = resp_json["choices"][0]["message"]["content"]
        parsed = json.loads(content_text)
        return parse_vlm_json_to_artifact(
            raw_json=parsed,
            artifact_id=artifact_id,
            logical_index=logical_index,
            declared_name=declared_name,
            model_name=self.config.model_name,
            version=version,
        )
