"""v2.5 本机离线听审与回访四要素全覆盖测试（覆盖四类声学样本 + 红线#4/#5/#6）。"""

from __future__ import annotations

import asyncio
import io
import json
import math
import random
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from appeal_engine.api.app import create_app  # noqa: E402
from appeal_engine.audio import (  # noqa: E402
    UNMENTIONED_AUDIO_PLACEHOLDER,
    AudioConditionType,
    audit_offline_audio_bytes,
)


def _synth_wav(
    channels: int,
    duration_s: float,
    sample_rate: int = 16000,
    channel_tones: list[list[tuple[float, float, float]]] | None = None,
    white_noise: bool = False,
) -> bytes:
    """用纯标准库合成可控测试 WAV（双声道/单声道/纯单人/静音/白噪）。"""
    n_frames = int(duration_s * sample_rate)
    rng = random.Random(42)
    frames = bytearray()
    tones = channel_tones or [[] for _ in range(channels)]
    for i in range(n_frames):
        t = i / sample_rate
        for ch in range(channels):
            if white_noise:
                val = rng.randint(-12000, 12000)
            else:
                acc = 0.0
                for start_s, end_s, freq in tones[ch]:
                    if start_s <= t <= end_s:
                        acc += 12000.0 * math.sin(2.0 * math.pi * freq * t)
                val = max(-32767, min(32767, int(acc)))
            frames.extend(struct.pack("<h", val))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class TestV25OfflineAudioAuditor(unittest.TestCase):
    def test_1_stereo_dual_channel_separation_four_elements_and_low_conf_guard(self) -> None:
        # 2 秒双声道：左声道 0.1~0.8s，右声道 1.0~1.8s
        wav_bytes = _synth_wav(
            channels=2,
            duration_s=2.0,
            channel_tones=[[(0.1, 0.8, 320.0)], [(1.0, 1.8, 460.0)]],
        )
        turns = [
            {"start_ms": 100, "end_ms": 800, "channel_index": 0, "asr_confidence": 0.95, "text": "您好，中国移动10086回访，号码13812345678，这边帮您核实之前同事说不会违约，24小时内回电跟进。"},
            {"start_ms": 1000, "end_ms": 1500, "channel_index": 1, "asr_confidence": 0.92, "text": "我当时明确说我不同意办那个活动，要求退费，我不认可只退一半。"},
            {"start_ms": 1550, "end_ms": 1850, "channel_index": 1, "asr_confidence": 0.55, "text": "（听不清杂音）同意扣费"},
        ]
        rep = audit_offline_audio_bytes(wav_bytes, "stereo_callback.wav", turns)
        self.assertTrue(rep.offline_only_guaranteed)
        self.assertEqual(rep.acoustic_profile.condition, AudioConditionType.STEREO_DUAL_CHANNEL.value)
        self.assertEqual(rep.speaker_separation_mode, "STEREO_CHANNEL_SEPARATION")
        self.assertEqual(rep.agent_turn_count, 1)
        self.assertEqual(rep.customer_turn_count, 2)
        # 红线#4：低置信度 0.55 话段必须被标记为未核实且不得混入已核实四要素
        self.assertEqual(rep.unverified_low_confidence_count, 1)
        self.assertNotIn("同意扣费", rep.four_elements.customer_appeal)
        # 红线#5：号码自动脱敏
        self.assertNotIn("13812345678", rep.turns[0].text)
        self.assertIn("138****5678", rep.turns[0].text)
        # 回访四要素均成功定位到对应角色时间戳原话
        self.assertNotEqual(rep.four_elements.customer_appeal, UNMENTIONED_AUDIO_PLACEHOLDER)
        self.assertNotEqual(rep.four_elements.agent_response, UNMENTIONED_AUDIO_PLACEHOLDER)
        self.assertNotEqual(rep.four_elements.remaining_dissatisfaction, UNMENTIONED_AUDIO_PLACEHOLDER)
        self.assertNotEqual(rep.four_elements.follow_up_items, UNMENTIONED_AUDIO_PLACEHOLDER)
        # 坐席“不会违约”与客户“我不同意”均触发定责风险预警
        alert_roles = {a["speaker_role"] for a in rep.liability_risk_alerts}
        self.assertEqual(alert_roles, {"AGENT", "CUSTOMER"})
        # /project-goals：纯 CPU 实时速 >= 5x
        self.assertGreaterEqual(rep.realtime_speedup, 5.0)

    def test_2_mono_mixed_and_3_single_speaker_detection(self) -> None:
        # 单声道两段对话（中间留 0.5s 静音间隔）
        mono_wav = _synth_wav(
            channels=1,
            duration_s=2.0,
            channel_tones=[[(0.1, 0.7, 340.0), (1.2, 1.8, 420.0)]],
        )
        mono_rep = audit_offline_audio_bytes(
            mono_wav,
            "mono_call.wav",
            [
                {"start_ms": 100, "end_ms": 700, "text": "您好，中国移动工号8812为您服务。"},
                {"start_ms": 1200, "end_ms": 1800, "text": "我要取消这个套餐并退费。"},
            ],
        )
        self.assertEqual(mono_rep.acoustic_profile.condition, AudioConditionType.MONO_MIXED.value)
        self.assertEqual(mono_rep.agent_turn_count, 1)
        self.assertEqual(mono_rep.customer_turn_count, 1)

        # 纯单人录音（双声道右声道静音）
        single_wav = _synth_wav(
            channels=2,
            duration_s=1.5,
            channel_tones=[[(0.1, 1.2, 360.0)], []],
        )
        single_rep = audit_offline_audio_bytes(
            single_wav,
            "single_channel.wav",
            [{"start_ms": 100, "end_ms": 1200, "text": "您好，中国移动10086无人接听语音留言。"}],
        )
        self.assertEqual(single_rep.acoustic_profile.condition, AudioConditionType.SINGLE_SPEAKER.value)
        self.assertEqual(single_rep.speaker_separation_mode, "SINGLE_SPEAKER_DETECTED")

    def test_4_silence_and_white_noise_blocked_as_unreadable(self) -> None:
        silence_wav = _synth_wav(channels=1, duration_s=1.0, channel_tones=[[]])
        rep_sil = audit_offline_audio_bytes(silence_wav, "silence.wav", [{"start_ms": 0, "end_ms": 500, "text": "不应使用"}])
        self.assertEqual(rep_sil.acoustic_profile.condition, AudioConditionType.SILENCE_OR_WHITE_NOISE.value)
        self.assertFalse(rep_sil.acoustic_profile.is_usable)
        self.assertEqual(rep_sil.missing_category, "UNREADABLE")
        self.assertEqual(rep_sil.turns, [])

        noise_wav = _synth_wav(channels=1, duration_s=1.0, white_noise=True)
        rep_noise = audit_offline_audio_bytes(noise_wav, "white_noise.wav")
        self.assertEqual(rep_noise.acoustic_profile.condition, AudioConditionType.SILENCE_OR_WHITE_NOISE.value)
        self.assertFalse(rep_noise.acoustic_profile.is_usable)
        self.assertEqual(rep_noise.missing_category, "UNREADABLE")

    def test_redlines_5_and_6_zero_network_and_no_model_names_exposed(self) -> None:
        # 红线#5：离线听审源码严禁引入任何网络请求模块
        src = (ROOT / "src/appeal_engine/audio/offline_auditor.py").read_text(encoding="utf-8")
        for forbidden_imp in ("import urllib", "import requests", "import httpx", "import socket"):
            self.assertNotIn(forbidden_imp, src)

        # 红线#6：对外接口输出与 v2.5 需求文档严禁暴露底层模型名与参数
        doc = (ROOT / "docs/requirements/v2.5_本机离线听审与回访四要素需求文档.md").read_text(encoding="utf-8").lower()
        rep_json = json.dumps(audit_offline_audio_bytes(_synth_wav(1, 1.0, channel_tones=[[(0.1, 0.8, 350.0)]]), "t.wav").to_dict(), ensure_ascii=False).lower()
        for forbidden_tok in ("whisper", "funasr", "paraformer", "sensevoice", "pyannote", "cam++", "qwen", "72b"):
            self.assertNotIn(forbidden_tok, doc)
            self.assertNotIn(forbidden_tok, rep_json)

    def test_fastapi_offline_audio_endpoint_multipart(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            app = create_app(
                web_dir=None,
                db_path=td_path / "test.db",
                upload_root=td_path / "uploads",
                tariff_catalog_path=None,
            )
            wav_bytes = _synth_wav(2, 1.5, channel_tones=[[(0.1, 0.6, 320.0)], [(0.8, 1.3, 440.0)]])
            turns_json = json.dumps(
                [
                    {"start_ms": 100, "end_ms": 600, "channel_index": 0, "asr_confidence": 0.96, "text": "您好，中国移动为您查询方案。"},
                    {"start_ms": 800, "end_ms": 1300, "channel_index": 1, "asr_confidence": 0.93, "text": "我要求取消并退费。"},
                ],
                ensure_ascii=False,
            )
            boundary = "----OfflineAudioTestBoundary"
            body = (
                f"--{boundary}\r\n"
                f"Content-Disposition: form-data; name=\"audio_file\"; filename=\"cb.wav\"\r\n"
                f"Content-Type: audio/wav\r\n\r\n"
            ).encode("utf-8") + wav_bytes + (
                f"\r\n--{boundary}\r\n"
                f"Content-Disposition: form-data; name=\"transcript_turns_json\"\r\n\r\n"
                f"{turns_json}\r\n--{boundary}--\r\n"
            ).encode("utf-8")

            async def run_req() -> tuple[int, dict]:
                scope = {
                    "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                    "method": "POST", "scheme": "http", "path": "/api/v1/audio/offline-audit",
                    "raw_path": b"/api/v1/audio/offline-audit", "query_string": b"",
                    "headers": [
                        (b"content-type", f"multipart/form-data; boundary={boundary}".encode("utf-8")),
                        (b"content-length", str(len(body)).encode("utf-8")),
                    ],
                    "server": ("127.0.0.1", 8081), "client": ("127.0.0.1", 12345),
                }
                sent = False
                done = asyncio.Event()

                async def receive():
                    nonlocal sent
                    if not sent:
                        sent = True
                        return {"type": "http.request", "body": body, "more_body": False}
                    await done.wait()
                    return {"type": "http.disconnect"}

                status = 0
                chunks: list[bytes] = []

                async def send(msg):
                    nonlocal status
                    if msg["type"] == "http.response.start":
                        status = msg["status"]
                    elif msg["type"] == "http.response.body":
                        chunks.append(msg.get("body", b""))
                        if not msg.get("more_body", False):
                            done.set()

                await app(scope, receive, send)
                return status, json.loads(b"".join(chunks).decode("utf-8"))

            status, data = asyncio.run(run_req())
            self.assertEqual(status, 200, data)
            self.assertTrue(data["offline_only_guaranteed"])
            self.assertEqual(data["acoustic_profile"]["condition"], "STEREO_DUAL_CHANNEL")
            self.assertEqual(data["agent_turn_count"], 1)
            self.assertEqual(data["customer_turn_count"], 1)


if __name__ == "__main__":
    unittest.main()
