"""多模态附件解析引擎（支持图片截图 / PDF / 语音录音 / Word / TXT / ZIP 自动解包 + 可选 VLM/ASR 接入）。"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import struct
import subprocess
import urllib.request
import uuid
import wave
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..evidence.image_quality import ImageQualityReport, assess_image_quality
from ..evidence.pdf_renderer import ALLOW_PDF_TEXT_LAYER_TYPOGRAPHY, render_pdf_to_pngs
from ..evidence.vlm_client import OpenAICompatibleVLMClient, VLMConfig
from ..models import EvidenceArtifact, EvidenceStatus, SignatureState, TypographyConclusion
from .document_parser import extract_plain_text_from_file
from .local_ocr import run_local_ocr

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
PDF_EXTS = {".pdf"}
AUDIO_EXTS = {".mp3", ".mp4", ".wav", ".m4a", ".amr", ".ogg", ".flac", ".aac"}
DOC_EXTS = {".docx", ".doc", ".txt", ".md", ".csv", ".log"}
ARCHIVE_EXTS = {".zip", ".rar", ".7z", ".tar", ".tgz", ".gz"}

ATT_TYPE_LABELS: dict[str, str] = {
    "ATT-AGR": "电子协议/合同/受理单",
    "ATT-SMS-OK": "办理成功告知短信",
    "ATT-REC": "通话/办理录音",
    "ATT-BILL": "月度账单",
    "ATT-TAR": "套餐资费公示",
    "ATT-FIN-SCENE": "金融业务专席/告知书现场照",
    "ATT-VER": "验证码/二次确认凭证",
    "ATT-CRM": "业务受理记录/CRM日志",
    "ATT-CON": "联系/回访/平台查询记录",
    "ATT-SMS-TR": "流量接近限量提醒短信",
    "ATT-SMS-OVER": "超套费用提醒短信",
    "ATT-SMS-EXP": "到期/失效提醒短信",
    "ATT-SMS-REN": "续费提醒短信",
    "ATT-MKT": "营销宣传材料",
    "ATT-CERT": "业务人员资格证",
}

FILENAME_INDEX_RE = re.compile(r"(?:^|[/\\])(?:附件\s*)?(\d{1,2})(?:\s*[-_.\s、：:/\\]|$)")
SCHEME_CODE_RE = re.compile(r"(?:方案编号|资费编码|产品编码|编号)[：:\s]*([A-Za-z0-9_-]{4,24})|([A-Z]{1,4}\d{5,12})")
PHONE_ANY_RE = re.compile(r"(?<!\d)1[3-9]\d(?:\*{4}|\d{4})\d{4}(?!\d)")
TIME_STAMP_RE = re.compile(r"20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2}日?(?:\s*\d{1,2}:\d{2}(?::\d{2})?)?")
MONEY_RE = re.compile(r"\d+(?:\.\d{1,2})?\s*元(?:/月|/次|/GB)?")


@dataclass(frozen=True)
class ASRConfig:
    base_url: str = ""
    api_key: str = "EMPTY"
    model_name: str = "whisper-1"
    timeout_seconds: int = 90


@dataclass
class AudioInspection:
    extension: str
    format_valid_mp3_mp4: bool
    playable_header: bool
    size_bytes: int
    duration_seconds: float | None = None
    summary: str = ""


@dataclass
class ProcessedAttachment:
    file_id: str
    artifact: EvidenceArtifact
    original_filename: str
    stored_path: str
    media_kind: str  # image | pdf | audio | document
    media_type: str
    size_bytes: int
    att_type: str
    att_type_label: str
    parse_engine: str
    preview_file_id: str | None = None
    preview_path: str | None = None
    page_count: int = 1
    image_quality: dict[str, Any] | None = None
    audio_info: dict[str, Any] | None = None
    extracted_text: str = ""
    archive_rel_path: str = ""
    notes: list[str] = field(default_factory=list)
    needs_ai_deep_parse: bool = False


def infer_logical_index(name_or_rel_path: str, fallback_index: int) -> int:
    # 优先从文件名开头或父目录名（如 附件1_协议/page1.png）中提取逻辑附件编号
    parts = [p for p in re.split(r"[/\\]", name_or_rel_path) if p]
    for candidate in reversed(parts):
        m = re.search(r"附件\s*(\d{1,2})", candidate)
        if m:
            idx = int(m.group(1))
            if 1 <= idx <= 50:
                return idx
    for candidate in reversed(parts):
        m = re.match(r"^(\d{1,2})\s*[-_.\s、：:]", Path(candidate).stem)
        if m:
            idx = int(m.group(1))
            if 1 <= idx <= 50:
                return idx
    return fallback_index


def classify_attachment_type(filename: str, media_kind: str, text: str = "") -> str:
    """根据文件名与解析文本特征自动归类到标准 ATT-* 附件编码。"""
    joined = f"{filename} {text[:1200]}".lower()
    if media_kind == "audio":
        return "ATT-REC"
    if any(k in joined for k in ("金融专席", "金融业务专席", "信用购专席", "陈列", "告知书照片", "三合一")):
        return "ATT-FIN-SCENE"
    if any(k in joined for k in ("办理成功", "告知短信", "成功短信", "下行短信", "开通成功", "变更成功")):
        return "ATT-SMS-OK"
    if any(k in joined for k in ("接近限量", "流量提醒", "流量预警", "双封顶")):
        return "ATT-SMS-TR"
    if any(k in joined for k in ("超套", "套餐外费用")):
        return "ATT-SMS-OVER"
    if any(k in joined for k in ("到期提醒", "即将到期", "失效提醒")):
        return "ATT-SMS-EXP"
    if any(k in joined for k in ("续费提醒", "自动续费")):
        return "ATT-SMS-REN"
    if any(k in joined for k in ("验证码", "二次确认", "上行确认", "短信确认")):
        return "ATT-VER"
    if any(k in joined for k in ("月度账单", "话费账单", "消费合计", "账单", "月费")):
        return "ATT-BILL"
    if any(k in joined for k in ("资费公示", "套餐公示", "报送库", "资费标准表")):
        return "ATT-TAR"
    if any(k in joined for k in ("协议", "合同", "受理单", "入网协议", "信用购协议", "承诺书")):
        return "ATT-AGR"
    if any(k in joined for k in ("快速投诉", "综合管理平台", "联系记录", "回访记录", "外呼记录", "工单轨迹")):
        return "ATT-CON"
    if any(k in joined for k in ("crm", "业务受理记录", "boss", "工单日志", "办理记录")):
        return "ATT-CRM"
    if any(k in joined for k in ("录音", "通话记录", "mp3", "mp4")):
        return "ATT-REC"
    if any(k in joined for k in ("宣传", "海报", "营销页面", "活动页")):
        return "ATT-MKT"
    if any(k in joined for k in ("资格证", "上岗证", "执业证")):
        return "ATT-CERT"
    return "ATT-CRM"


def extract_deterministic_elements(att_type: str, text: str, filename: str) -> dict[str, Any]:
    """从已解析文本中确定性抽取常见举证要素（供规则引擎与单附件核验使用）。"""
    if not text.strip():
        return {}
    elems: dict[str, Any] = {}
    t = text

    if any(k in t for k in ("中国移动", "移动通信", "移动公司", "山东移动", "10086")):
        elems["enterprise_name"] = "中国移动"
    m_biz = re.search(r"(?:办理|开通|变更|订购|业务名称)[：:\s]*([^\n，。,；;]{2,30})", t)
    if m_biz:
        elems["business_name"] = m_biz.group(1).strip()
    elif any(k in t for k in ("套餐", "副卡", "宽带", "合约", "流量包", "信用购", "爱家")):
        elems["business_name"] = Path(filename).stem

    m_money = MONEY_RE.search(t)
    if m_money or any(k in t for k in ("资费", "月费", "元/月", "免费")):
        elems["tariff_standard"] = m_money.group(0) if m_money else "已记载资费表述"

    m_code = SCHEME_CODE_RE.search(t)
    if m_code:
        elems["scheme_code"] = (m_code.group(1) or m_code.group(2) or "").strip()

    m_ts = TIME_STAMP_RE.search(t)
    if m_ts:
        elems["handle_time"] = m_ts.group(0)
        elems["signed_time"] = m_ts.group(0)

    if any(k in t for k in ("营业厅", "手厅", "掌厅", "APP", "中国移动APP", "10086", "线上", "线下", "短信渠道", "渠道")):
        elems["channel"] = "已记载办理渠道"

    if any(k in t for k in ("生效", "立即生效", "次月生效", "有效期", "到期", "失效", "合约期")):
        elems["effective_expire_time"] = "已记载生效/有效期"
        elems["validity_period"] = "已记载有效期"

    if any(k in t for k in ("退订", "取消", "0000", "解约", "携号转网", "销户")):
        elems["unsubscribe_method"] = "已记载退订/解约方式"

    if any(k in t for k in ("合约期", "协议期", "在网", "12个月", "24个月", "36个月", "最低消费")):
        elems["contract_period"] = "已记载合约期"

    if any(k in t for k in ("违约金", "违约责任", "提前解约", "赔付", "赔偿")):
        elems["penalty_terms"] = "已记载违约责任"

    if any(k in t for k in ("协议", "合同", "受理单", "服务条款")):
        elems["agreement_name"] = Path(filename).stem

    if any(k in t for k in ("验证码", "确认办理", "签字", "签名", "同意办理", "回复Y", "点击确认")):
        elems["user_confirm_voucher"] = "已记载用户确认方式"
        elems["confirm_evidence_fulltext"] = t[:120]

    if att_type == "ATT-BILL":
        m_month = re.search(r"20\d{2}\s*[-/.年]\s*\d{1,2}\s*月?", t)
        if m_month:
            elems["bill_month"] = m_month.group(0)
        m_phone = PHONE_ANY_RE.search(t)
        if m_phone:
            elems["phone_number"] = m_phone.group(0)
        if any(k in t for k in ("合计", "总费用", "消费总额", "本期费用", "应付")):
            elems["total_amount"] = m_money.group(0) if m_money else "已记载总费用"

    if att_type == "ATT-FIN-SCENE":
        if any(k in t for k in ("金融业务专席", "信用购专席", "金融专席")):
            elems["finance_desk_sign"] = "识别到金融专席标识"
        if any(k in t for k in ("告知书", "风险告知")):
            elems["notice_display"] = "识别到告知书"
        if any(k in t for k in ("承诺书", "合规承诺")):
            elems["channel_commitment"] = "识别到承诺书"

    if att_type == "ATT-SMS-TR":
        if any(k in t for k in ("已使用", "已用流量")):
            elems["used_traffic"] = "已记载已用流量"
        if any(k in t for k in ("限量", "总量", "套内", "封顶")):
            elems["quota_limit"] = "已记载限量阈值"

    return elems


def inspect_audio_file(path: Path) -> AudioInspection:
    """校验音频格式（REC-04：MP3/MP4 优先）及文件头可播放性。"""
    ext = path.suffix.lower()
    size = path.stat().st_size
    header = path.read_bytes()[:64]
    format_ok = ext in (".mp3", ".mp4")
    playable = False
    duration: float | None = None

    if size >= 16:
        if ext == ".mp3":
            # ID3v2 tag 或 MPEG sync word (0xFF 0xE0..0xFF)
            playable = header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0)
            if playable and size > 4096:
                duration = round(size / (16000.0), 1)  # ~128kbps 粗估
        elif ext in (".mp4", ".m4a"):
            playable = b"ftyp" in header[:24]
        elif ext == ".wav":
            if header.startswith(b"RIFF") and b"WAVE" in header[:16]:
                playable = True
                try:
                    with wave.open(str(path), "rb") as wf:
                        frames = wf.getnframes()
                        rate = wf.getframerate()
                        if rate > 0:
                            duration = round(frames / float(rate), 2)
                except Exception:
                    playable = False
        elif ext == ".amr":
            playable = header.startswith(b"#!AMR")
        elif ext == ".ogg":
            playable = header.startswith(b"OggS")
        elif ext == ".flac":
            playable = header.startswith(b"fLaC")
        else:
            playable = size > 128

    if format_ok and playable:
        summary = f"录音格式为 {ext.upper().lstrip('.')}，文件头校验可正常播放（{round(size / 1024, 1)} KB）"
    elif not format_ok and playable:
        summary = f"录音格式为 {ext.upper().lstrip('.')}（非工信部推荐的 MP3/MP4 格式），文件头可解析"
    else:
        summary = f"录音文件 {path.name} 文件头校验异常或文件损坏（size={size}B），无法确保正常播放"

    return AudioInspection(
        extension=ext,
        format_valid_mp3_mp4=format_ok,
        playable_header=playable,
        size_bytes=size,
        duration_seconds=duration,
        summary=summary,
    )


def transcribe_audio_via_openai_asr(path: Path, cfg: ASRConfig) -> str:
    """调用 OpenAI 兼容 /audio/transcriptions 接口（支持 Whisper / FunASR OpenAI 包装层）。"""
    boundary = f"----AppealBoundary{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    file_bytes = path.read_bytes()

    parts: list[bytes] = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n{cfg.model_name}\r\n".encode("utf-8"),
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"language\"\r\n\r\nzh\r\n".encode("utf-8"),
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n"
        ).encode("utf-8"),
        file_bytes,
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)

    req = urllib.request.Request(
        url=f"{cfg.base_url.rstrip('/')}/audio/transcriptions",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {cfg.api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=cfg.timeout_seconds) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    return str(raw.get("text", "")).strip()


def _decode_zip_filename(info: zipfile.ZipInfo) -> str:
    """修复 Windows 压缩包中非 UTF-8 标志位的 GBK 中文文件名乱码问题。"""
    raw = info.filename
    if info.flag_bits & 0x800:
        return raw
    try:
        raw_bytes = raw.encode("cp437")
    except UnicodeEncodeError:
        return raw
    for enc in ("utf-8", "gb18030", "gbk"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw


def _is_archive_path(path: Path) -> bool:
    name_l = path.name.lower()
    return path.suffix.lower() in ARCHIVE_EXTS or name_l.endswith(".tar.gz")


def _extract_single_archive(archive_path: Path, dest_dir: Path) -> list[tuple[str, Path]]:
    """解压单个压缩包（ZIP 含 GBK 修复；RAR/7Z/TAR 走 bsdtar/7z/unar），返回 [(rel_path, extracted_path)]。"""
    dest_dir.mkdir(parents=True, exist_ok=True)
    ext = archive_path.suffix.lower()
    extracted_pairs: list[tuple[str, Path]] = []

    if ext == ".zip":
        with zipfile.ZipFile(archive_path, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                decoded = _decode_zip_filename(info).replace("\\", "/").lstrip("/")
                if not decoded or "__MACOSX" in decoded or Path(decoded).name.startswith("."):
                    continue
                safe_parts = [p for p in Path(decoded).parts if p not in ("", ".", "..")]
                if not safe_parts:
                    continue
                rel_path = "/".join(safe_parts)
                safe_name = f"u_{uuid.uuid4().hex[:8]}_{safe_parts[-1]}"
                target = dest_dir / safe_name
                with zf.open(info, "r") as src_f, target.open("wb") as dst_f:
                    dst_f.write(src_f.read())
                extracted_pairs.append((rel_path, target))
        return extracted_pairs

    # RAR / 7Z / TAR.GZ：优先使用系统内置 bsdtar，其次 7z / unar
    bsdtar = shutil.which("bsdtar") or shutil.which("tar")
    seven_z = shutil.which("7z") or shutil.which("7zz")
    unar = shutil.which("unar")
    if bsdtar:
        res = subprocess.run(
            [bsdtar, "-xf", str(archive_path), "-C", str(dest_dir)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"压缩包 {archive_path.name} 解压失败（{res.stderr.strip() or '格式不支持或已加密'}），建议转为 .zip 后上传。")
    elif seven_z:
        subprocess.run([seven_z, "x", "-y", f"-o{dest_dir}", str(archive_path)], check=True, capture_output=True)
    elif unar:
        subprocess.run([unar, "-o", str(dest_dir), str(archive_path)], check=True, capture_output=True)
    else:
        raise RuntimeError(f"当前环境不支持 {ext} 格式解压，请使用 .zip 压缩包上传。")

    for p in sorted(dest_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(dest_dir).as_posix()
        if "__MACOSX" in rel or p.name.startswith("."):
            continue
        extracted_pairs.append((rel, p))
    return extracted_pairs


def expand_uploaded_files(
    saved_files: list[tuple[str, str, Path, str]],
    extract_dir: Path,
    max_depth: int = 2,
) -> tuple[list[tuple[str, str, Path, str, str]], dict[str, Any]]:
    """
    展开上传的压缩包（支持 ZIP/RAR/7Z/TAR.GZ 及嵌套压缩包，自动修复 GBK 中文文件名）。
    返回 ([(file_id, orig_name, path, media_type, archive_rel_path)], archive_meta)。
    """
    expanded: list[tuple[str, str, Path, str, str]] = []
    archive_names: list[str] = []
    nested_count = 0

    def _walk(items: list[tuple[str, str, Path, str, str]], depth: int) -> None:
        nonlocal nested_count
        for file_id, orig_name, path, media_type, rel_prefix in items:
            if _is_archive_path(path) and depth < max_depth:
                if depth == 0:
                    archive_names.append(orig_name)
                else:
                    nested_count += 1
                sub_dir = extract_dir / f"unzip_d{depth}_{file_id}"
                pairs = _extract_single_archive(path, sub_dir)
                child_items: list[tuple[str, str, Path, str, str]] = []
                for rel_path, extracted_path in pairs:
                    full_rel = f"{rel_prefix}/{rel_path}" if rel_prefix else rel_path
                    leaf_name = Path(rel_path).name
                    safe_id = f"att_{uuid.uuid4().hex[:10]}"
                    mt = mimetypes.guess_type(leaf_name)[0] or "application/octet-stream"
                    child_items.append((safe_id, leaf_name, extracted_path, mt, full_rel))
                _walk(child_items, depth + 1)
            else:
                expanded.append((file_id, orig_name, path, media_type, rel_prefix or orig_name))

    _walk([(fid, name, p, mt, "") for fid, name, p, mt in saved_files], 0)
    meta = {
        "archive_filenames": archive_names,
        "extracted_file_count": len(expanded),
        "nested_archives_unpacked": nested_count,
    }
    return expanded, meta


def process_uploaded_attachments(
    saved_files: list[tuple[str, str, Path, str]],
    work_dir: Path,
    type_overrides: dict[str, str] | None = None,
    vlm_config: VLMConfig | None = None,
    asr_config: ASRConfig | None = None,
    progress_cb: Callable[[dict[str, Any]], None] | None = None,
    skip_ocr: bool = False,
) -> tuple[list[ProcessedAttachment], list[tuple[str, str, Path, str]], dict[str, Any]]:
    """
    对每个上传附件（含压缩包解包后的全部凭证）执行格式识别、质量门检、文本/视觉/语音解析与 ATT-* 归类。
    返回 (processed_list, extra_preview_files_to_register, archive_meta)。
    """
    def _emit(payload: dict[str, Any]) -> None:
        if progress_cb is not None:
            try:
                progress_cb(payload)
            except Exception:
                pass

    type_overrides = type_overrides or {}
    arc_names_in = [name for _, name, p, _ in saved_files if _is_archive_path(p)]
    if arc_names_in:
        _emit({
            "stage": "extract_archive",
            "progress": 14,
            "message": f"正在解压凭证压缩包：{', '.join(arc_names_in)}…",
        })
    expanded, archive_meta = expand_uploaded_files(saved_files, work_dir)
    vlm_enabled = bool(vlm_config and vlm_config.base_url.strip())
    asr_enabled = bool(asr_config and asr_config.base_url.strip())
    vlm_client = OpenAICompatibleVLMClient(vlm_config) if (vlm_enabled and vlm_config is not None) else None

    # 如果压缩包内为某个录音/图片附带了同名 .txt 转写文件，自动关联
    companion_texts: dict[str, str] = {}
    non_companion_files: list[tuple[str, str, Path, str, str]] = []
    audio_or_img_stems = {
        Path(orig).stem.lower()
        for _, orig, p, _, _ in expanded
        if p.suffix.lower() in (AUDIO_EXTS | IMAGE_EXTS)
    }
    for item in expanded:
        _, orig_name, path, _, _ = item
        if path.suffix.lower() == ".txt" and Path(orig_name).stem.lower() in audio_or_img_stems:
            companion_texts[Path(orig_name).stem.lower()] = path.read_text(encoding="utf-8", errors="replace").strip()
        else:
            non_companion_files.append(item)

    total_atts = len(non_companion_files)
    _emit({
        "stage": "archive_ready",
        "progress": 20,
        "total": total_atts,
        "message": f"解包完成：共发现 {total_atts} 份凭证文件，开始逐件解析",
    })

    processed: list[ProcessedAttachment] = []
    extra_previews: list[tuple[str, str, Path, str]] = []

    for seq, (file_id, orig_name, path, media_type, rel_path) in enumerate(non_companion_files, start=1):
        ext = path.suffix.lower()
        size_bytes = path.stat().st_size
        logical_idx = infer_logical_index(rel_path or orig_name, seq)

        if ext in IMAGE_EXTS:
            action_desc = "GEN-01 清晰度门检 + " + ("VLM 视觉识别" if vlm_enabled else "本地离线 OCR 文字识别")
        elif ext in PDF_EXTS:
            action_desc = "PDF 高清页图渲染（口径39）+ 文本/OCR 提取"
        elif ext in AUDIO_EXTS:
            action_desc = "REC-04 音频格式校验" + (" + ASR 语音转写" if asr_enabled else "")
        else:
            action_desc = "文档全文提取"

        start_pct = 20 + int(((seq - 0.7) / max(total_atts, 1)) * 60)
        _emit({
            "stage": "parsing_attachment",
            "current": seq,
            "total": total_atts,
            "filename": orig_name,
            "logical_index": logical_idx,
            "action": action_desc,
            "progress": min(start_pct, 79),
            "message": f"[{seq}/{total_atts}] 正在解析「{orig_name}」— {action_desc}",
        })
        notes: list[str] = []
        image_quality_dict: dict[str, Any] | None = None
        audio_info_dict: dict[str, Any] | None = None
        preview_file_id: str | None = None
        preview_path: str | None = None
        page_count = 1
        extracted_text = companion_texts.get(Path(orig_name).stem.lower(), "")
        typography = TypographyConclusion.NOT_APPLICABLE
        has_typo_section = False
        signature_state = SignatureState.NOT_APPLICABLE
        ev_status = EvidenceStatus.RECOGNIZED
        parse_engine = "local-inspector"
        model_name = "local-deterministic"
        vlm_elements: dict[str, Any] = {}
        needs_ai = False

        if ext in IMAGE_EXTS:
            media_kind = "image"
            preview_file_id = file_id
            preview_path = str(path)
            try:
                q_res: ImageQualityReport = assess_image_quality(path)
                image_quality_dict = {
                    "passed": q_res.passed,
                    "width": q_res.width,
                    "height": q_res.height,
                    "min_edge": min(q_res.width, q_res.height),
                    "file_size_bytes": size_bytes,
                    "sharpness_score": q_res.laplacian_variance if q_res.laplacian_variance is not None else "N/A",
                    "failure_reasons": [] if q_res.passed else [q_res.reason],
                }
                if not q_res.passed:
                    notes.append(f"GEN-01 清晰度未通过：{q_res.reason}")
                    ev_status = EvidenceStatus.RECOG_FAILED
            except Exception as exc:
                q_res = ImageQualityReport(passed=False, width=0, height=0, laplacian_variance=None, reason=f"图像读取异常: {exc}")
                image_quality_dict = {
                    "passed": False,
                    "width": 0,
                    "height": 0,
                    "min_edge": 0,
                    "file_size_bytes": size_bytes,
                    "sharpness_score": "N/A",
                    "failure_reasons": [q_res.reason],
                }
                notes.append(f"图像解析异常：{exc}")
            if skip_ocr:
                parse_engine = "preview-fast"
            elif vlm_client is not None:
                try:
                    art_vlm = vlm_client.recognize_image(
                        image_path=path,
                        artifact_id=file_id,
                        logical_index=logical_idx,
                        declared_name=orig_name,
                    )
                    extracted_text = art_vlm.full_verbatim_text or extracted_text
                    typography = art_vlm.typography
                    has_typo_section = art_vlm.has_typography_section
                    signature_state = art_vlm.signature_state
                    vlm_elements = dict(art_vlm.extracted_elements)
                    if q_res.passed:
                        ev_status = art_vlm.status
                    parse_engine = "vlm-openai-compatible"
                    model_name = vlm_client.config.model_name
                except Exception as exc:
                    notes.append(f"VLM 视觉调用失败，尝试本地 RapidOCR 兜底：{exc}")
                    ocr_res = run_local_ocr(path)
                    if ocr_res and ocr_res.text:
                        extracted_text = ocr_res.text
                        parse_engine = ocr_res.engine
                        model_name = "PP-OCRv4-ONNX"
                    else:
                        needs_ai = True
            else:
                if not extracted_text:
                    ocr_res = run_local_ocr(path)
                    if ocr_res and ocr_res.text:
                        extracted_text = ocr_res.text
                        parse_engine = ocr_res.engine
                        model_name = "PP-OCRv4-ONNX"
                        notes.append(
                            f"已通过本地离线 OCR（PP-OCRv4）识别 {ocr_res.line_count} 行文本（平均置信度 {ocr_res.avg_confidence:.1%}）"
                        )
                    else:
                        needs_ai = True
                        notes.append("本地 OCR 未识别出有效文字，建议检查图片清晰度或配置 VLM 视觉模型接口。")

        elif ext in PDF_EXTS:
            media_kind = "pdf"
            parse_engine = "pymupdf-render"
            render_dir = work_dir / f"pdf_pages_{file_id}"
            try:
                pages = render_pdf_to_pngs(path, render_dir, dpi=200)
                page_count = len(pages)
                if pages:
                    p0 = pages[0]
                    preview_file_id = f"prev_{file_id}"
                    preview_path = str(p0.image_path)
                    extra_previews.append((preview_file_id, f"{Path(orig_name).stem}_page1.png", p0.image_path, "image/png"))
                    q_res = assess_image_quality(p0.image_path)
                    image_quality_dict = {
                        "passed": q_res.passed,
                        "width": q_res.width,
                        "height": q_res.height,
                        "min_edge": min(q_res.width, q_res.height),
                        "file_size_bytes": p0.image_path.stat().st_size,
                        "sharpness_score": q_res.laplacian_variance if q_res.laplacian_variance is not None else "N/A",
                        "failure_reasons": [] if q_res.passed else [q_res.reason],
                    }
                    if not skip_ocr and vlm_client is not None:
                        try:
                            art_vlm = vlm_client.recognize_image(
                                image_path=p0.image_path,
                                artifact_id=file_id,
                                logical_index=logical_idx,
                                declared_name=orig_name,
                            )
                            extracted_text = art_vlm.full_verbatim_text or extracted_text
                            typography = art_vlm.typography
                            has_typo_section = art_vlm.has_typography_section
                            signature_state = art_vlm.signature_state
                            vlm_elements = dict(art_vlm.extracted_elements)
                            parse_engine = "pymupdf+vlm"
                            model_name = vlm_client.config.model_name
                        except Exception as exc:
                            notes.append(f"PDF 首页 VLM 视觉解析失败：{exc}")
            except Exception as exc:
                notes.append(f"PDF 页图渲染异常：{exc}")

            # 提取非排版文本用于要素核对（严守口径39：绝不据此判定 4-2-1 排版突出明示）
            if not extracted_text:
                try:
                    pdf_lines, _ = extract_plain_text_from_file(path)
                    extracted_text = "\n".join(pdf_lines)
                except Exception as exc:
                    notes.append(f"PDF 文本提取失败：{exc}")

            # 若为纯扫描版 PDF（无文本层），自动对首页渲染图跑本地 RapidOCR
            if not skip_ocr and not extracted_text and preview_path:
                ocr_res = run_local_ocr(preview_path)
                if ocr_res and ocr_res.text:
                    extracted_text = ocr_res.text
                    parse_engine = "pymupdf+rapidocr"
                    model_name = "PP-OCRv4-ONNX"
                    notes.append(f"扫描版 PDF 已通过本地离线 OCR 提取 {ocr_res.line_count} 行文本（置信度 {ocr_res.avg_confidence:.1%}）")

            if not ALLOW_PDF_TEXT_LAYER_TYPOGRAPHY and typography == TypographyConclusion.NOT_APPLICABLE:
                # 留待视觉确认，不越权用 PDF 字体属性判断
                typography = TypographyConclusion.INDETERMINABLE
                if not vlm_enabled and not extracted_text:
                    needs_ai = True
                    notes.append("按口径39已禁用 PDF 文本层字体样式判断，已渲染高清页图；排版加粗/标红与手写签名需 VLM 视觉核验。")

        elif ext in AUDIO_EXTS:
            media_kind = "audio"
            preview_file_id = file_id
            preview_path = str(path)
            aud = inspect_audio_file(path)
            audio_info_dict = {
                "extension": aud.extension,
                "format_valid_mp3_mp4": aud.format_valid_mp3_mp4,
                "playable_header": aud.playable_header,
                "size_bytes": aud.size_bytes,
                "duration_seconds": aud.duration_seconds,
                "summary": aud.summary,
            }
            if not aud.playable_header:
                ev_status = EvidenceStatus.RECOG_FAILED
                notes.append(aud.summary)
            elif not aud.format_valid_mp3_mp4:
                notes.append(aud.summary)

            if asr_enabled and asr_config is not None and aud.playable_header:
                try:
                    extracted_text = transcribe_audio_via_openai_asr(path, asr_config)
                    parse_engine = "asr-openai-compatible"
                    model_name = asr_config.model_name
                except Exception as exc:
                    notes.append(f"ASR 语音转写调用失败：{exc}")
                    needs_ai = True
            elif extracted_text:
                parse_engine = "companion-transcript"
                notes.append("已自动关联同名转写文本进行内容核验。")
            else:
                needs_ai = True
                notes.append("未配置 ASR 语音转写接口：已完成 REC-04 格式与可播放性校验，通话内容核验需接入 Whisper/FunASR。")

        else:
            media_kind = "document"
            try:
                lines, doc_engine = extract_plain_text_from_file(path)
                extracted_text = "\n".join(lines)
                parse_engine = doc_engine
            except Exception as exc:
                ev_status = EvidenceStatus.RECOG_FAILED
                notes.append(f"文档解析失败：{exc}")

        # 确定附件类型：优先用户手动指定的编码，否则结合包内相对路径（含子目录名）与文本自动识别
        user_override = (
            type_overrides.get(rel_path)
            or type_overrides.get(orig_name)
            or type_overrides.get(str(seq))
            or type_overrides.get(str(logical_idx))
        )
        if user_override and user_override != "AUTO" and user_override in ATT_TYPE_LABELS:
            att_type = user_override
        else:
            att_type = classify_attachment_type(rel_path or orig_name, media_kind, extracted_text)

        # 确定性要素抽取 + 合并 VLM 抽取要素
        det_elems = extract_deterministic_elements(att_type, extracted_text, rel_path or orig_name)
        merged_elems = {**det_elems, **vlm_elements}

        # 若属于协议类，标记 typography 状态（无 VLM 观测时严禁误判）
        if att_type == "ATT-AGR" and typography == TypographyConclusion.NOT_APPLICABLE:
            typography = TypographyConclusion.INDETERMINABLE

        artifact = EvidenceArtifact(
            artifact_id=file_id,
            logical_index=logical_idx,
            declared_name=orig_name,
            status=ev_status,
            content_types=[att_type],
            full_verbatim_text=extracted_text,
            typography=typography,
            has_typography_section=has_typo_section,
            signature_state=signature_state,
            recognition_mode="MODE_B_VLM" if vlm_enabled and media_kind in ("image", "pdf") else "MODE_A_PIPELINE",
            model_name=model_name,
            extracted_elements=merged_elems,
        )

        processed.append(
            ProcessedAttachment(
                file_id=file_id,
                artifact=artifact,
                original_filename=orig_name,
                stored_path=str(path),
                media_kind=media_kind,
                media_type=media_type,
                size_bytes=size_bytes,
                att_type=att_type,
                att_type_label=ATT_TYPE_LABELS.get(att_type, att_type),
                parse_engine=parse_engine,
                preview_file_id=preview_file_id,
                preview_path=preview_path,
                page_count=page_count,
                image_quality=image_quality_dict,
                audio_info=audio_info_dict,
                extracted_text=extracted_text,
                archive_rel_path=rel_path,
                notes=notes,
                needs_ai_deep_parse=needs_ai,
            )
        )
        done_pct = 20 + int((seq / max(total_atts, 1)) * 60)
        _emit({
            "stage": "parsed_attachment",
            "current": seq,
            "total": total_atts,
            "filename": orig_name,
            "logical_index": logical_idx,
            "att_type": att_type,
            "parse_engine": parse_engine,
            "progress": min(done_pct, 80),
            "message": f"[{seq}/{total_atts}] 完成「{orig_name}」→ 归类 {att_type}（{ATT_TYPE_LABELS.get(att_type, att_type)} · {parse_engine}）",
        })

    return processed, extra_previews, archive_meta
