"""
100% 本机离线听审与回访四要素引擎（v2.5，零网络请求、录音不出本机）。

严格遵守 /design-principles、/project-goals、/empirical-research：
1. 红线#5（录音不出本机 + 坐席/客户严格分离）：纯本机 CPU 声学与文本分析，严禁发起任何网络外传；
   明确区分坐席（AGENT）与客户（CUSTOMER），两者原话均参与定责风险识别。
2. 红线#4（证据时间戳可追溯 + 听不清禁作已核实原话）：每条回访四要素均绑定起止毫秒时间戳与
   EvidenceLocator；asr_confidence < 0.75 的低置信转写严禁当作已核实原话。
3. 红线#6（对外不写底层模型名和参数）：对外输出统一使用中性引擎标识，不暴露底层模型名称与参数量。
4. /empirical-research Step 3 四类声学场景全覆盖：
   - STEREO_DUAL_CHANNEL（双声道立体声：声道分离 + 角色标定）
   - MONO_MIXED（单声道混音：本机 VAD 能量切分 + 话轮/话术角色分离）
   - SINGLE_SPEAKER（纯单人录音：单角色预警）
   - SILENCE_OR_WHITE_NOISE（静音或白噪：红线#3 UNREADABLE 拦截，禁编造内容）
"""

from __future__ import annotations

import io
import math
import re
import shutil
import struct
import subprocess
import tempfile
import time
import uuid
import wave
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from ..audit_checks import mask_sensitive_text
from ..models import MIN_VERIFIED_ASR_CONFIDENCE, EvidenceLocator

OFFLINE_ENGINE_LABEL = "本机离线听审分析引擎（纯本地运行，录音不出本机）"
UNMENTIONED_AUDIO_PLACEHOLDER = "【录音原话未提及，待人工复听核实】"

_AGENT_PATTERNS = (
    "您好", "中国移动", "工号", "很高兴为您服务", "为您查询", "这边帮您", "我这边",
    "给您申请", "给您核实", "请问还有什么", "感谢您的来电", "这边为您", "帮您登记",
    "已为您", "我们这边", "给您致电", "回访", "向您说明", "请您放心",
)
_CUSTOMER_PATTERNS = (
    "我不同意", "我不知道", "我没办", "我要投诉", "退费", "退款", "取消", "我不认可",
    "凭什么", "乱扣费", "我要求", "怎么还扣", "你们营业厅", "你们客服", "我不满意",
    "没告诉我", "我就问", "帮我消掉", "我不要", "我当时明确",
)
_AGENT_LIABILITY_RISK_PATTERNS = (
    ("口头承诺不违约/免费", ("不会违约", "肯定不违约", "绝对不违约", "免费送", "完全免费", "不用管", "到期自动停")),
    ("诱导/淡化限制条件", ("先办了再说", "到时候再取消", "没关系的", "随便签", "把验证码发给我", "把验证码告诉我")),
    ("承认差错/推诿", ("是我们搞错了", "之前同事说错了", "那你继续投诉吧", "我也没办法")),
)


class SpeakerRole(str, Enum):
    AGENT = "AGENT"
    CUSTOMER = "CUSTOMER"
    UNKNOWN = "UNKNOWN"


class AudioConditionType(str, Enum):
    STEREO_DUAL_CHANNEL = "STEREO_DUAL_CHANNEL"
    MONO_MIXED = "MONO_MIXED"
    SINGLE_SPEAKER = "SINGLE_SPEAKER"
    SILENCE_OR_WHITE_NOISE = "SILENCE_OR_WHITE_NOISE"


@dataclass
class AudioAcousticProfile:
    channels: int
    sample_rate: int
    duration_seconds: float
    rms_level: float
    zero_crossing_rate: float
    voiced_ratio: float
    condition: str  # AudioConditionType value
    is_usable: bool
    channel_speech_ratios: list[float] = field(default_factory=list)
    vad_segment_count: int = 0
    diagnostic_note: str = ""


@dataclass
class TranscriptTurn:
    turn_id: int
    start_ms: int
    end_ms: int
    speaker_role: str  # AGENT | CUSTOMER | UNKNOWN
    text: str
    asr_confidence: float = 0.90
    channel_index: int | None = None
    is_verified_verbatim: bool = True
    risk_flags: list[str] = field(default_factory=list)

    def to_locator(self, file_id: str) -> EvidenceLocator:
        return EvidenceLocator(
            file_id=file_id,
            logical_index=0,
            audio_start_ms=self.start_ms,
            audio_end_ms=self.end_ms,
            speaker_role=self.speaker_role,
            asr_confidence=self.asr_confidence,
            quote=self.text,
        )


@dataclass
class ElementQuote:
    text: str
    start_ms: int
    end_ms: int
    speaker_role: str
    asr_confidence: float


@dataclass
class CallbackFourElements:
    """回访四要素（每条均对应已核实高置信录音原话与起止时间戳）。"""

    customer_appeal: str
    customer_appeal_quotes: list[ElementQuote] = field(default_factory=list)
    agent_response: str = UNMENTIONED_AUDIO_PLACEHOLDER
    agent_response_quotes: list[ElementQuote] = field(default_factory=list)
    remaining_dissatisfaction: str = UNMENTIONED_AUDIO_PLACEHOLDER
    remaining_dissatisfaction_quotes: list[ElementQuote] = field(default_factory=list)
    follow_up_items: str = UNMENTIONED_AUDIO_PLACEHOLDER
    follow_up_quotes: list[ElementQuote] = field(default_factory=list)


@dataclass
class OfflineAudioAuditReport:
    audit_id: str
    filename: str
    engine_label: str
    offline_only_guaranteed: bool
    acoustic_profile: AudioAcousticProfile
    speaker_separation_mode: str
    agent_turn_count: int
    customer_turn_count: int
    unverified_low_confidence_count: int
    turns: list[TranscriptTurn]
    four_elements: CallbackFourElements
    liability_risk_alerts: list[dict[str, Any]]
    missing_category: str  # "" | "UNREADABLE" | "MISSING_IN_ARCHIVE"
    processing_ms: int
    realtime_speedup: float  # >= 5.0x 目标监控
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _decode_audio_to_pcm16(audio_bytes: bytes, filename: str) -> tuple[list[list[int]], int]:
    """
    100% 本机离线解码音频为 16-bit PCM 各声道采样数组（无任何网络调用）。
    - .wav 直接用 Python 标准库 wave 解码（零外部依赖）；
    - 其他封装格式（mp3/m4a/ogg/flac）优先使用本机安装的 ffmpeg 离线转 WAV。
    """
    ext = Path(filename or "audio.wav").suffix.lower()
    wav_bytes = audio_bytes
    if ext != ".wav":
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise ValueError(f"本机未安装 ffmpeg，无法离线解码 {ext} 格式（请直接上传 .wav 或本机安装 ffmpeg）")
        with tempfile.TemporaryDirectory() as td:
            in_p = Path(td) / f"in{ext or '.bin'}"
            out_p = Path(td) / "out.wav"
            in_p.write_bytes(audio_bytes)
            proc = subprocess.run(
                [ffmpeg, "-y", "-i", str(in_p), "-acodec", "pcm_s16le", "-ar", "16000", str(out_p)],
                capture_output=True,
                timeout=30,
                check=False,
            )
            if proc.returncode != 0 or not out_p.exists():
                raise ValueError(f"离线转码失败：{proc.stderr.decode('utf-8', errors='ignore')[:160]}")
            wav_bytes = out_p.read_bytes()

    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sample_rate = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if n_channels <= 0 or sample_rate <= 0:
        raise ValueError("音频头参数非法（声道数或采样率为 0）")

    # 统一解包为 [-32768, 32767] 整型采样
    if sampwidth == 2:
        total_samples = len(raw) // 2
        interleaved = struct.unpack(f"<{total_samples}h", raw[: total_samples * 2])
    elif sampwidth == 1:
        interleaved = tuple((b - 128) * 256 for b in raw)
    else:
        raise ValueError(f"暂不支持 {sampwidth * 8}-bit PCM 采样深度，请使用 16-bit WAV")

    ch_samples: list[list[int]] = [[] for _ in range(n_channels)]
    for ch in range(n_channels):
        ch_samples[ch] = list(interleaved[ch::n_channels])
    return ch_samples, sample_rate


def _frame_stats(samples: list[int], sample_rate: int, frame_ms: int = 20) -> tuple[float, float, float, list[tuple[int, int]]]:
    """计算整段 RMS、平均过零率（ZCR）、有声占比以及基于短时能量的本机 VAD 语音段 [(start_ms, end_ms)]。"""
    n = len(samples)
    if n == 0:
        return 0.0, 0.0, 0.0, []

    step = max(1, int(sample_rate * frame_ms / 1000))
    frame_rms_list: list[float] = []
    frame_zcr_list: list[float] = []

    for start in range(0, n, step):
        seg = samples[start : start + step]
        if not seg:
            continue
        sq_sum = 0.0
        zc = 0
        prev = seg[0]
        for s in seg:
            norm = s / 32768.0
            sq_sum += norm * norm
            if (prev >= 0 > s) or (prev < 0 <= s):
                zc += 1
            prev = s
        rms = math.sqrt(sq_sum / len(seg))
        zcr = zc / max(1, len(seg) - 1)
        frame_rms_list.append(rms)
        frame_zcr_list.append(zcr)

    overall_rms = math.sqrt(sum(r * r for r in frame_rms_list) / max(1, len(frame_rms_list)))
    overall_zcr = sum(frame_zcr_list) / max(1, len(frame_zcr_list))

    # 语音帧判据：能量超过静音底噪（0.012）且过零率不在纯白噪高频区间（< 0.35）
    voiced_flags = [(r >= 0.012 and z < 0.35) for r, z in zip(frame_rms_list, frame_zcr_list)]
    voiced_ratio = sum(1 for v in voiced_flags if v) / max(1, len(voiced_flags))

    # 合并相邻语音帧（允许 240ms 内短停顿）形成本机 VAD 话轮段
    segments: list[tuple[int, int]] = []
    in_seg = False
    seg_start = 0
    gap_frames = 0
    max_gap = max(1, 240 // frame_ms)

    for idx, is_v in enumerate(voiced_flags):
        if is_v:
            if not in_seg:
                in_seg = True
                seg_start = idx
            gap_frames = 0
        elif in_seg:
            gap_frames += 1
            if gap_frames > max_gap:
                end_idx = idx - gap_frames + 1
                if (end_idx - seg_start) * frame_ms >= 120:
                    segments.append((seg_start * frame_ms, end_idx * frame_ms))
                in_seg = False
    if in_seg:
        end_idx = len(voiced_flags)
        if (end_idx - seg_start) * frame_ms >= 120:
            segments.append((seg_start * frame_ms, end_idx * frame_ms))

    return overall_rms, overall_zcr, voiced_ratio, segments


def analyze_pcm_acoustics(ch_samples: list[list[int]], sample_rate: int) -> tuple[AudioAcousticProfile, list[tuple[int, int, int | None]]]:
    """
    覆盖四类声学场景（双声道 / 单声道 / 纯单人 / 静音或白噪）的纯本机 CPU 声学诊断与分段。
    返回 (AudioAcousticProfile, vad_segments_with_channel[(start_ms, end_ms, ch_idx_or_None)]).
    """
    n_channels = len(ch_samples)
    n_frames = len(ch_samples[0]) if ch_samples else 0
    duration_s = round(n_frames / sample_rate, 3) if sample_rate > 0 else 0.0

    # 计算每声道统计
    ch_stats = [_frame_stats(ch, sample_rate) for ch in ch_samples]
    max_rms = max((s[0] for s in ch_stats), default=0.0)
    avg_zcr = sum(s[1] for s in ch_stats) / max(1, len(ch_stats))
    ch_voiced = [round(s[2], 4) for s in ch_stats]
    max_voiced = max(ch_voiced, default=0.0)

    # 1) 静音或纯白噪检测（RMS 过低，或有能量但过零率 >= 0.35 且几乎无语音帧）
    if max_rms < 0.008 or (max_voiced < 0.02 and avg_zcr >= 0.35) or (max_voiced < 0.01):
        diag = (
            "检出全段静音（无有效语音能量），归类红线#3「听不清/无有效语音」，严禁编造对话"
            if max_rms < 0.008
            else f"检出白噪声/纯噪声（过零率={avg_zcr:.2f}，有效语音占比={max_voiced:.1%}），归类红线#3「听不清」，严禁编造对话"
        )
        return (
            AudioAcousticProfile(
                channels=n_channels,
                sample_rate=sample_rate,
                duration_seconds=duration_s,
                rms_level=round(max_rms, 5),
                zero_crossing_rate=round(avg_zcr, 4),
                voiced_ratio=round(max_voiced, 4),
                condition=AudioConditionType.SILENCE_OR_WHITE_NOISE.value,
                is_usable=False,
                channel_speech_ratios=ch_voiced,
                vad_segment_count=0,
                diagnostic_note=diag,
            ),
            [],
        )

    # 2) 双声道立体声：检查是否双声道均有有效语音，还是仅单声道有人声（纯单人）
    if n_channels >= 2:
        active_chs = [i for i, vr in enumerate(ch_voiced[:2]) if vr >= 0.04]
        segs_with_ch: list[tuple[int, int, int | None]] = []
        for ch_idx in range(2):
            for st, ed in ch_stats[ch_idx][3]:
                segs_with_ch.append((st, ed, ch_idx))
        segs_with_ch.sort(key=lambda x: (x[0], x[1]))

        if len(active_chs) >= 2:
            return (
                AudioAcousticProfile(
                    channels=n_channels,
                    sample_rate=sample_rate,
                    duration_seconds=duration_s,
                    rms_level=round(max_rms, 5),
                    zero_crossing_rate=round(avg_zcr, 4),
                    voiced_ratio=round(max_voiced, 4),
                    condition=AudioConditionType.STEREO_DUAL_CHANNEL.value,
                    is_usable=True,
                    channel_speech_ratios=ch_voiced,
                    vad_segment_count=len(segs_with_ch),
                    diagnostic_note="双声道立体声录音：左右声道均存在清晰语音，可直接按声道分离坐席与客户。",
                ),
                segs_with_ch,
            )
        return (
            AudioAcousticProfile(
                channels=n_channels,
                sample_rate=sample_rate,
                duration_seconds=duration_s,
                rms_level=round(max_rms, 5),
                zero_crossing_rate=round(avg_zcr, 4),
                voiced_ratio=round(max_voiced, 4),
                condition=AudioConditionType.SINGLE_SPEAKER.value,
                is_usable=True,
                channel_speech_ratios=ch_voiced,
                vad_segment_count=len(segs_with_ch),
                diagnostic_note=f"双声道文件仅声道 {active_chs[0] if active_chs else 0} 有语音（纯单人/缺对端声道），请核查原始录音是否完整。",
            ),
            segs_with_ch,
        )

    # 3) 单声道录音：按本机 VAD 话轮数判断混音对话 vs 纯单人
    mono_segs = [(st, ed, None) for st, ed in ch_stats[0][3]]
    cond = AudioConditionType.MONO_MIXED.value if len(mono_segs) >= 2 else AudioConditionType.SINGLE_SPEAKER.value
    note = (
        f"单声道混音录音：本机离线分段检出 {len(mono_segs)} 个话轮段，将结合话轮与话术特征分离坐席与客户。"
        if cond == AudioConditionType.MONO_MIXED.value
        else "单声道录音仅检出单段连续发声（疑似纯单人语音/留言），请人工核实是否存在对端对话。"
    )
    return (
        AudioAcousticProfile(
            channels=1,
            sample_rate=sample_rate,
            duration_seconds=duration_s,
            rms_level=round(max_rms, 5),
            zero_crossing_rate=round(avg_zcr, 4),
            voiced_ratio=round(max_voiced, 4),
            condition=cond,
            is_usable=True,
            channel_speech_ratios=ch_voiced,
            vad_segment_count=len(mono_segs),
            diagnostic_note=note,
        ),
        mono_segs,
    )


def _score_role_by_text(text: str) -> tuple[int, int]:
    t = text or ""
    agent_score = sum(2 for kw in _AGENT_PATTERNS if kw in t)
    cust_score = sum(2 for kw in _CUSTOMER_PATTERNS if kw in t)
    return agent_score, cust_score


def _classify_turns_roles(
    raw_turns: list[dict[str, Any]],
    acoustic: AudioAcousticProfile,
) -> tuple[list[TranscriptTurn], str]:
    """
    区分坐席（AGENT）与客户（CUSTOMER）：
    - 双声道：先按各声道全部话术投票锁定哪一声道是坐席、哪一声道是客户，实现声道级稳定分离；
    - 单声道：尊重已标角色，否则结合坐席/客户语言特征 + 话轮交替推断；若全段呈现纯单人特征则标注 SINGLE_SPEAKER。
    """
    if not raw_turns:
        return [], acoustic.condition

    # 若为双声道且转写段携带 channel_index (0/1)，按声道投票标定角色
    has_ch = acoustic.condition == AudioConditionType.STEREO_DUAL_CHANNEL.value and any(
        t.get("channel_index") in (0, 1) for t in raw_turns
    )
    ch_role_map: dict[int, str] = {}
    if has_ch:
        ch_agent_score = {0: 0, 1: 0}
        ch_cust_score = {0: 0, 1: 0}
        for t in raw_turns:
            ci = t.get("channel_index")
            if ci in (0, 1):
                a_sc, c_sc = _score_role_by_text(str(t.get("text") or ""))
                ch_agent_score[ci] += a_sc
                ch_cust_score[ci] += c_sc
        # 哪一声道（坐席分 - 客户分）更高即标定为 AGENT，另一声道为 CUSTOMER
        net0 = ch_agent_score[0] - ch_cust_score[0]
        net1 = ch_agent_score[1] - ch_cust_score[1]
        if net0 >= net1:
            ch_role_map = {0: SpeakerRole.AGENT.value, 1: SpeakerRole.CUSTOMER.value}
        else:
            ch_role_map = {1: SpeakerRole.AGENT.value, 0: SpeakerRole.CUSTOMER.value}
        sep_mode = "STEREO_CHANNEL_SEPARATION"
    else:
        sep_mode = "MONO_TURN_AND_LEXICAL_SEPARATION"

    turns: list[TranscriptTurn] = []
    last_role = ""
    for i, item in enumerate(raw_turns, 1):
        txt = mask_sensitive_text(str(item.get("text") or "").strip())
        st_ms = int(item.get("start_ms") or 0)
        ed_ms = int(item.get("end_ms") or st_ms)
        conf = float(item.get("asr_confidence") if item.get("asr_confidence") is not None else 0.90)
        ci = item.get("channel_index")
        explicit_role = str(item.get("speaker_role") or "").strip().upper()

        if explicit_role in (SpeakerRole.AGENT.value, SpeakerRole.CUSTOMER.value):
            role = explicit_role
        elif has_ch and ci in ch_role_map:
            role = ch_role_map[ci]
        else:
            a_sc, c_sc = _score_role_by_text(txt)
            if a_sc > c_sc:
                role = SpeakerRole.AGENT.value
            elif c_sc > a_sc:
                role = SpeakerRole.CUSTOMER.value
            elif acoustic.condition == AudioConditionType.SINGLE_SPEAKER.value:
                role = last_role or SpeakerRole.AGENT.value
            elif last_role == SpeakerRole.AGENT.value:
                role = SpeakerRole.CUSTOMER.value
            elif last_role == SpeakerRole.CUSTOMER.value:
                role = SpeakerRole.AGENT.value
            else:
                role = SpeakerRole.AGENT.value if i == 1 else SpeakerRole.CUSTOMER.value

        last_role = role
        is_verified = conf >= MIN_VERIFIED_ASR_CONFIDENCE and bool(txt)
        risk_flags: list[str] = []
        if not is_verified:
            risk_flags.append("LOW_CONFIDENCE_UNVERIFIED")
        elif role == SpeakerRole.AGENT.value:
            for label, kws in _AGENT_LIABILITY_RISK_PATTERNS:
                if any(k in txt for k in kws):
                    risk_flags.append(label)

        turns.append(
            TranscriptTurn(
                turn_id=i,
                start_ms=st_ms,
                end_ms=ed_ms,
                speaker_role=role,
                text=txt,
                asr_confidence=round(conf, 3),
                channel_index=ci if ci in (0, 1) else None,
                is_verified_verbatim=is_verified,
                risk_flags=risk_flags,
            )
        )

    roles_present = {t.speaker_role for t in turns}
    if len(roles_present) == 1:
        sep_mode = "SINGLE_SPEAKER_DETECTED"
    return turns, sep_mode


def _extract_callback_four_elements(turns: list[TranscriptTurn]) -> tuple[CallbackFourElements, list[dict[str, Any]]]:
    """
    基于高置信已核实转写原话（is_verified_verbatim=True）抽取回访四要素与坐席/客户定责风险预警。
    低置信度听不清的话段绝不进入已核实原话！
    """
    verified = [t for t in turns if t.is_verified_verbatim]
    cust_turns = [t for t in verified if t.speaker_role == SpeakerRole.CUSTOMER.value]
    agent_turns = [t for t in verified if t.speaker_role == SpeakerRole.AGENT.value]

    def _to_quote(t: TranscriptTurn) -> ElementQuote:
        return ElementQuote(
            text=t.text,
            start_ms=t.start_ms,
            end_ms=t.end_ms,
            speaker_role=t.speaker_role,
            asr_confidence=t.asr_confidence,
        )

    # 1. 客户诉求（CUSTOMER 高置信原话）
    appeal_hits = [
        t for t in cust_turns
        if any(k in t.text for k in ("要求", "退费", "退款", "取消", "扣费", "不知情", "套餐", "宽带", "销户", "投诉", "违约", "不要"))
    ] or cust_turns[:1]
    appeal_quotes = [_to_quote(t) for t in appeal_hits[:2]]
    appeal_summary = (
        "；".join(f"[{q.start_ms}ms~{q.end_ms}ms] {q.text}" for q in appeal_quotes)
        if appeal_quotes
        else UNMENTIONED_AUDIO_PLACEHOLDER
    )

    # 2. 处理人员回应（AGENT 高置信原话）
    resp_hits = [
        t for t in agent_turns
        if any(k in t.text for k in ("核实", "查询", "方案", "减免", "退费", "取消", "帮您", "说明", "解释", "申请", "不会违约", "登记"))
    ] or agent_turns[:1]
    resp_quotes = [_to_quote(t) for t in resp_hits[:2]]
    resp_summary = (
        "；".join(f"[{q.start_ms}ms~{q.end_ms}ms] {q.text}" for q in resp_quotes)
        if resp_quotes
        else UNMENTIONED_AUDIO_PLACEHOLDER
    )

    # 3. 剩下的不满点（CUSTOMER 尾段或明确否定原话）
    dissat_hits = [
        t for t in cust_turns
        if any(k in t.text for k in ("不认可", "不满意", "不同意", "不行", "还是", "继续投诉", "凭什么", "必须退", "没解决", "不接受"))
    ]
    dissat_quotes = [_to_quote(t) for t in dissat_hits[-2:]]
    dissat_summary = (
        "；".join(f"[{q.start_ms}ms~{q.end_ms}ms] {q.text}" for q in dissat_quotes)
        if dissat_quotes
        else UNMENTIONED_AUDIO_PLACEHOLDER
    )

    # 4. 待跟进事项（双方关于后续动作的高置信原话）
    follow_hits = [
        t for t in verified
        if any(k in t.text for k in ("跟进", "回电", "反馈", "小时内", "上报", "提交", "退费到账", "后续联系", "升级处理", "再联系", "办理取消"))
    ]
    follow_quotes = [_to_quote(t) for t in follow_hits[:2]]
    follow_summary = (
        "；".join(f"[{q.start_ms}ms~{q.end_ms}ms] {q.text}" for q in follow_quotes)
        if follow_quotes
        else UNMENTIONED_AUDIO_PLACEHOLDER
    )

    # 5. 定责风险预警（坐席不当承诺/推诿 + 客户明确拒绝办理）
    alerts: list[dict[str, Any]] = []
    for t in verified:
        if t.speaker_role == SpeakerRole.AGENT.value and t.risk_flags:
            alerts.append(
                {
                    "speaker_role": "AGENT",
                    "start_ms": t.start_ms,
                    "end_ms": t.end_ms,
                    "flags": t.risk_flags,
                    "quote": t.text,
                    "impact": "坐席原话可能构成误导/服务差错定责依据（需人工复听核对）",
                }
            )
        elif t.speaker_role == SpeakerRole.CUSTOMER.value and any(
            k in t.text for k in ("我不同意", "我不要", "不需要", "没同意", "谁让你办的")
        ):
            alerts.append(
                {
                    "speaker_role": "CUSTOMER",
                    "start_ms": t.start_ms,
                    "end_ms": t.end_ms,
                    "flags": ["客户明确表达不同意/拒绝意愿"],
                    "quote": t.text,
                    "impact": "客户原话可能直接反证企业「用户知情同意」主张（关联 2-2-2 / 4-1-2）",
                }
            )

    return (
        CallbackFourElements(
            customer_appeal=appeal_summary,
            customer_appeal_quotes=appeal_quotes,
            agent_response=resp_summary,
            agent_response_quotes=resp_quotes,
            remaining_dissatisfaction=dissat_summary,
            remaining_dissatisfaction_quotes=dissat_quotes,
            follow_up_items=follow_summary,
            follow_up_quotes=follow_quotes,
        ),
        alerts,
    )


def audit_offline_audio_bytes(
    audio_bytes: bytes | None,
    filename: str = "recording.wav",
    transcript_turns: list[dict[str, Any]] | None = None,
) -> OfflineAudioAuditReport:
    """
    执行 100% 本机离线听审：
    - 若传入音频字节：本机解码 PCM，完成四类声学场景诊断（双声道/单声道/纯单人/静音或白噪）与本机 VAD 分段；
    - 若静音或白噪：直接返回 UNREADABLE，严禁编造对话或回访要素；
    - 结合离线转写话轮完成坐席/客户角色分离、低置信度拦截、回访四要素抽取与定责风险预警。
    """
    t0 = time.perf_counter()
    if audio_bytes:
        ch_samples, sr = _decode_audio_to_pcm16(audio_bytes, filename)
        acoustic, _vad_segs = analyze_pcm_acoustics(ch_samples, sr)
    else:
        acoustic = AudioAcousticProfile(
            channels=1,
            sample_rate=16000,
            duration_seconds=0.0,
            rms_level=0.0,
            zero_crossing_rate=0.0,
            voiced_ratio=0.0,
            condition=AudioConditionType.MONO_MIXED.value,
            is_usable=bool(transcript_turns),
            diagnostic_note="仅提供离线转写文本段，未附音频波形文件。",
        )

    missing_cat = ""
    if not acoustic.is_usable:
        missing_cat = "UNREADABLE"
        turns: list[TranscriptTurn] = []
        sep_mode = "UNUSABLE_AUDIO"
        four_elems = CallbackFourElements(customer_appeal=UNMENTIONED_AUDIO_PLACEHOLDER)
        alerts: list[dict[str, Any]] = []
    else:
        turns, sep_mode = _classify_turns_roles(transcript_turns or [], acoustic)
        four_elems, alerts = _extract_callback_four_elements(turns)
        if not turns:
            missing_cat = "MISSING_IN_ARCHIVE"

    elapsed_s = max(0.001, time.perf_counter() - t0)
    elapsed_ms = int(elapsed_s * 1000)
    rtf_speedup = round(acoustic.duration_seconds / elapsed_s, 1) if acoustic.duration_seconds > 0 else 0.0

    return OfflineAudioAuditReport(
        audit_id=f"audio_{uuid.uuid4().hex[:10]}",
        filename=filename,
        engine_label=OFFLINE_ENGINE_LABEL,
        offline_only_guaranteed=True,
        acoustic_profile=acoustic,
        speaker_separation_mode=sep_mode,
        agent_turn_count=sum(1 for t in turns if t.speaker_role == SpeakerRole.AGENT.value),
        customer_turn_count=sum(1 for t in turns if t.speaker_role == SpeakerRole.CUSTOMER.value),
        unverified_low_confidence_count=sum(1 for t in turns if not t.is_verified_verbatim),
        turns=turns,
        four_elements=four_elems,
        liability_risk_alerts=alerts,
        missing_category=missing_cat,
        processing_ms=elapsed_ms,
        realtime_speedup=rtf_speedup,
        created_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
