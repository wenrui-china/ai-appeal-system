import asyncio
import io
import json
import struct
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path

from appeal_engine.intake.attachment_auditor import audit_uploaded_case
from appeal_engine.intake.attachment_processor import process_uploaded_attachments
from appeal_engine.intake.document_parser import parse_report_file
from appeal_engine.rule_loader import load_rule_package
from appeal_engine.storage import WorkbenchStorage

ROOT = Path(__file__).resolve().parent.parent
SD_PKG = load_rule_package(ROOT / "rules/provinces/sd/v3.0.0-sd/compiled_effective_package.json")


class TestIntakeUploadPipeline(unittest.TestCase):
    def test_word_pdf_png_audio_end_to_end_and_sqlite_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            # 1. 创建真实 Word (.docx) 申诉报告（含未脱敏手机号 + 日期混用 + 声明附件1~5但缺附件5）
            import docx  # type: ignore

            rpt_path = tmp_dir / "申诉报告.docx"
            doc = docx.Document()
            doc.add_heading("关于副卡套餐争议的申诉处理情况报告", level=1)
            doc.add_paragraph(
                "一、用户申诉原文：用户称 2026年3月25日 在营业厅办理副卡时套餐被更改。"
            )
            doc.add_paragraph(
                "二、核查情况：用户号码 13812345678 于 2026-03-25 办理业务，留存有电子协议（见附件1）、"
                "办理成功告知短信（见附件2）、通话录音（见附件3）、金融专席照（见附件4）及账单（见附件5）。"
            )
            doc.add_paragraph("三、联系记录：已致电用户回访沟通。")
            doc.save(str(rpt_path))

            parsed_rpt = parse_report_file(rpt_path)
            self.assertEqual(parsed_rpt.declared_indices, [1, 2, 3, 4, 5])
            self.assertEqual(parsed_rpt.inferred_handle_date, "2026-03-25")

            # 2. 创建真实 PDF 协议 + 告知短信 TXT（缺退订与方案编号）+ WAV 录音（违规非MP3/MP4）+ 低清 PNG（违规 GEN-01）
            import fitz  # type: ignore
            from PIL import Image  # type: ignore

            pdf_path = tmp_dir / "附件1_电子协议.pdf"
            pdf = fitz.open()
            pg = pdf.new_page()
            pg.insert_text((40, 60), "Service Agreement 2026-03-25 59 RMB 24 months", fontsize=12)
            pdf.save(str(pdf_path))
            pdf.close()

            sms_path = tmp_dir / "附件2_办理成功告知短信.txt"
            sms_path.write_text(
                "【中国移动】您于2026年3月25日14:21在中心营业厅成功办理5G套餐，资费59元/月，自4月1日生效，合约期24个月。",
                encoding="utf-8",
            )

            wav_path = tmp_dir / "附件3_办理通话录音.wav"
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(struct.pack("<" + "h" * 8000, *([0] * 8000)))

            png_path = tmp_dir / "附件4_金融业务专席照片.png"
            Image.new("RGB", (240, 180), color=(220, 220, 220)).save(str(png_path))

            # 把全部凭证打成一个真实 .zip 压缩包（含子目录结构，模拟「1份Word正文 + 1份凭证压缩包」）
            zip_path = tmp_dir / "全部凭证材料.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.write(pdf_path, arcname="附件1_电子协议/5G协议.pdf")
                zf.write(sms_path, arcname="附件2_办理成功告知短信/短信原文.txt")
                zf.write(wav_path, arcname="附件3_通话录音/办理录音.wav")
                zf.write(png_path, arcname="附件4_金融专席照/IMG_001.png")

            saved_atts = [("z1", zip_path.name, zip_path, "application/zip")]
            processed, previews, archive_meta = process_uploaded_attachments(saved_atts, tmp_dir / "work")
            self.assertEqual(len(processed), 4)
            self.assertEqual(len(previews), 1)  # PDF page 1 rendered PNG
            self.assertEqual(archive_meta["archive_filenames"], ["全部凭证材料.zip"])
            # 验证子目录名正确推断出了附件类型（IMG_001.png 位于 附件4_金融专席照/ 下 -> ATT-FIN-SCENE）
            by_idx_proc = {p.artifact.logical_index: p for p in processed}
            self.assertEqual(by_idx_proc[4].att_type, "ATT-FIN-SCENE")

            result = audit_uploaded_case(
                pkg=SD_PKG,
                case_id="TEST-UPLOAD-001",
                report=parsed_rpt,
                processed_attachments=processed,
                business_handle_date="2026-03-25",
                appeal_submitted_date="2026-05-08",
                archive_meta=archive_meta,
            )

            # 主报告应精准命中 RPT-10 (未脱敏)、RPT-09 (日期混用)、RPT-03 (缺附件5)
            rpt_fails = {r["rule_id"] for r in result["report_audit"]["rules"] if r["status"] == "FAIL"}
            self.assertTrue({"RPT-10", "RPT-09", "RPT-03"}.issubset(rpt_fails), rpt_fails)

            # 逐附件规则验证
            by_idx = {a["logical_index"]: a for a in result["attachment_audits"]}
            # 附件2（告知短信）缺少退订方式和方案编号 -> SMS-OK-08 & SMS-OK-10 FAIL，且关联条款 2-3-1
            sms_fails = {r["rule_id"]: r for r in by_idx[2]["rules"] if r["status"] == "FAIL"}
            self.assertIn("SMS-OK-08", sms_fails)
            self.assertIn("SMS-OK-10", sms_fails)
            self.assertTrue(any(c["clause_code"] == "2-3-1" for c in sms_fails["SMS-OK-08"]["mapped_clauses"]))

            # 附件3（WAV录音）非 MP3/MP4 -> REC-04 FAIL，关联条款 4-1-2
            rec_fails = {r["rule_id"] for r in by_idx[3]["rules"] if r["status"] == "FAIL"}
            self.assertIn("REC-04", rec_fails)

            # 附件4（240x180 低清 PNG）-> GEN-01 FAIL
            img_fails = {r["rule_id"] for r in by_idx[4]["rules"] if r["status"] == "FAIL"}
            self.assertIn("GEN-01", img_fails)

            # SQLite 持久化与人工覆写验证
            storage = WorkbenchStorage(tmp_dir / "wb.db", tmp_dir / "uploads")
            storage.save_case_result(
                case_id="TEST-UPLOAD-001",
                title=parsed_rpt.title,
                province_code="SD",
                audit_mode="MIIT_EXTERNAL",
                business_handle_date="2026-03-25",
                appeal_submitted_date="2026-05-08",
                report_filename=rpt_path.name,
                rule_package_version=SD_PKG.version,
                result_payload=result,
            )
            storage.save_override("TEST-UPLOAD-001", "2-3-1", "EXT_VERIFIED", "已在综合管理平台补查确认")
            loaded = storage.get_case("TEST-UPLOAD-001")
            self.assertIsNotNone(loaded)
            self.assertEqual(len(loaded["overrides"]), 1)
            self.assertEqual(loaded["overrides"][0]["target_code"], "2-3-1")

    def test_local_rapidocr_and_crm_rules_on_image(self) -> None:
        from PIL import Image, ImageDraw  # type: ignore

        from appeal_engine.intake.local_ocr import run_local_ocr

        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "crm_sample.png"
            img = Image.new("RGB", (600, 180), color=(255, 255, 255))
            draw = ImageDraw.Draw(img)
            draw.text((20, 40), "Phone: 13812345678\nOrder: 2026-03-25 14:21:08", fill=(0, 0, 0))
            img.save(str(img_path))

            ocr = run_local_ocr(img_path)
            self.assertIsNotNone(ocr)
            assert ocr is not None
            self.assertEqual(ocr.engine, "rapidocr-onnx")
            self.assertIn("13812345678", ocr.text)

    def test_fastapi_demo_upload_and_preview_endpoints(self) -> None:
        from appeal_engine.api.app import create_app

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            app = create_app(db_path=tmp_dir / "api.db", upload_root=tmp_dir / "uploads")

            async def call(method: str, path: str, body: dict | None = None) -> tuple[int, bytes, dict[str, str]]:
                raw = json.dumps(body).encode() if body is not None else b""
                headers = [(b"content-type", b"application/json")] if body is not None else []
                scope = {
                    "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                    "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
                    "query_string": b"", "headers": headers,
                    "server": ("127.0.0.1", 8081), "client": ("127.0.0.1", 12345),
                }
                sent = False
                done = asyncio.Event()

                async def receive():
                    nonlocal sent
                    if not sent:
                        sent = True
                        return {"type": "http.request", "body": raw, "more_body": False}
                    await done.wait()
                    return {"type": "http.disconnect"}

                status = 0
                resp_headers: dict[str, str] = {}
                chunks: list[bytes] = []

                async def send(msg):
                    nonlocal status
                    if msg["type"] == "http.response.start":
                        status = msg["status"]
                        resp_headers.update({k.decode().lower(): v.decode() for k, v in msg.get("headers", [])})
                    elif msg["type"] == "http.response.body":
                        chunks.append(msg.get("body", b""))
                        if not msg.get("more_body", False):
                            done.set()

                await app(scope, receive, send)
                return status, b"".join(chunks), resp_headers

            async def scenario():
                s, b, _ = await call("POST", "/api/v1/cases/demo-upload")
                self.assertEqual(s, 200, b.decode("utf-8", errors="replace"))
                res = json.loads(b.decode("utf-8"))
                cid = res["case_id"]
                self.assertGreaterEqual(res["summary"]["attachment_non_compliant"], 3)

                s2, b2, _ = await call("GET", "/api/v1/cases")
                self.assertEqual(s2, 200)
                self.assertEqual(len(json.loads(b2)["cases"]), 1)

                # 验证文件预览接口返回 inline 响应（不触发浏览器下载）且可返回图片字节
                prev_att = next(a for a in res["attachment_audits"] if a.get("preview_file_id"))
                s3, b3, h3 = await call("GET", f"/api/v1/cases/{cid}/files/{prev_att['preview_file_id']}")
                self.assertEqual(s3, 200)
                self.assertGreater(len(b3), 100)
                self.assertNotIn("attachment", h3.get("content-disposition", "").lower())

                # 验证人工覆写持久化接口
                s4, b4, _ = await call(
                    "POST",
                    f"/api/v1/cases/{cid}/overrides",
                    {"target_code": "2-3-1", "reason_tag": "EXT_VERIFIED", "reason_detail": "人工复核通过"},
                )
                self.assertEqual(s4, 200)
                s5, b5, _ = await call("GET", f"/api/v1/cases/{cid}")
                self.assertEqual(len(json.loads(b5)["overrides"]), 1)

                # 验证真实 multipart/form-data 上传端点 (/api/v1/cases/upload-and-audit)
                boundary = "----TestBoundary7MA4YWxkTrZu0gW"
                zip_buf_path = tmp_dir / "mp_evidence.zip"
                with zipfile.ZipFile(zip_buf_path, "w") as zf:
                    zf.writestr("附件1_办理成功告知短信/短信.txt", "【中国移动】您于2026年3月25日办理5G套餐，资费59元/月。")
                zip_bytes = zip_buf_path.read_bytes()
                rpt_bytes = "关于套餐争议的申诉处理情况报告\n用户号码 13812345678 于 2026-03-25 办理业务，见附件1。".encode("utf-8")

                mp_body = (
                    f"--{boundary}\r\n"
                    f"Content-Disposition: form-data; name=\"report_file\"; filename=\"申诉正文.txt\"\r\n"
                    f"Content-Type: text/plain\r\n\r\n"
                ).encode("utf-8") + rpt_bytes + (
                    f"\r\n--{boundary}\r\n"
                    f"Content-Disposition: form-data; name=\"evidence_archive\"; filename=\"全部凭证.zip\"\r\n"
                    f"Content-Type: application/zip\r\n\r\n"
                ).encode("utf-8") + zip_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

                mp_scope = {
                    "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                    "method": "POST", "scheme": "http", "path": "/api/v1/cases/upload-and-audit",
                    "raw_path": b"/api/v1/cases/upload-and-audit", "query_string": b"",
                    "headers": [
                        (b"content-type", f"multipart/form-data; boundary={boundary}".encode("utf-8")),
                        (b"content-length", str(len(mp_body)).encode("utf-8")),
                    ],
                    "server": ("127.0.0.1", 8081), "client": ("127.0.0.1", 12345),
                }
                mp_sent = False
                mp_done = asyncio.Event()

                async def mp_receive():
                    nonlocal mp_sent
                    if not mp_sent:
                        mp_sent = True
                        return {"type": "http.request", "body": mp_body, "more_body": False}
                    await mp_done.wait()
                    return {"type": "http.disconnect"}

                mp_status = 0
                mp_chunks: list[bytes] = []

                async def mp_send(msg):
                    nonlocal mp_status
                    if msg["type"] == "http.response.start":
                        mp_status = msg["status"]
                    elif msg["type"] == "http.response.body":
                        mp_chunks.append(msg.get("body", b""))
                        if not msg.get("more_body", False):
                            mp_done.set()

                await app(mp_scope, mp_receive, mp_send)
                mp_resp = b"".join(mp_chunks).decode("utf-8", errors="replace")
                self.assertEqual(mp_status, 200, mp_resp)
                mp_json = json.loads(mp_resp)
                self.assertEqual(mp_json["summary"]["attachment_total"], 1)
                self.assertEqual(mp_json["summary"]["archive_filenames"], ["全部凭证.zip"])
                # 验证 v2.2 A/B/C/D 四维聚合输出与单附件证明方向
                agg = mp_json["aggregated_summary"]
                self.assertIn(agg["conclusion"], ("FAIL", "PENDING", "PASS"))
                self.assertEqual(len(agg["summary_bullets"]), 4)
                self.assertGreaterEqual(agg["confidence_score"], 60)
                self.assertTrue(mp_json["attachment_audits"][0]["proof_direction"])
                self.assertIn("aggregated_issues", mp_json["attachment_audits"][0])
                self.assertIsInstance(mp_json["cross_consistency_audits"], list)
                self.assertIsInstance(mp_json["cross_logic_audits"], list)
                self.assertGreaterEqual(len(mp_json["cross_logic_audits"]), 1)

                # 验证实时 SSE 流式上传进度端点 (/api/v1/cases/upload-and-audit-stream)
                st_scope = {
                    **mp_scope,
                    "path": "/api/v1/cases/upload-and-audit-stream",
                    "raw_path": b"/api/v1/cases/upload-and-audit-stream",
                }
                st_sent = False
                st_done = asyncio.Event()

                async def st_receive():
                    nonlocal st_sent
                    if not st_sent:
                        st_sent = True
                        return {"type": "http.request", "body": mp_body, "more_body": False}
                    await st_done.wait()
                    return {"type": "http.disconnect"}

                st_status = 0
                st_chunks: list[bytes] = []

                async def st_send(msg):
                    nonlocal st_status
                    if msg["type"] == "http.response.start":
                        st_status = msg["status"]
                    elif msg["type"] == "http.response.body":
                        st_chunks.append(msg.get("body", b""))
                        if not msg.get("more_body", False):
                            st_done.set()

                await app(st_scope, st_receive, st_send)
                st_text = b"".join(st_chunks).decode("utf-8", errors="replace")
                self.assertEqual(st_status, 200, st_text)
                self.assertIn("event: progress", st_text)
                self.assertIn("parsing_attachment", st_text)
                self.assertIn("aggregated", st_text)
                self.assertIn("短信.txt", st_text)
                self.assertIn("event: completed", st_text)

                # 验证首页与 JS 返回 no-store 强防缓存头，且包含三步式上传页 + A/B/C/D 聚合稽核结果页 + 悬浮进度/原图/音频预览
                s_idx, b_idx, h_idx = await call("GET", "/")
                self.assertEqual(s_idx, 200)
                self.assertIn("no-store", h_idx.get("cache-control", "").lower())
                idx_html = b_idx.decode("utf-8")
                for marker in (
                    "intakeStepUpload",
                    "intakeStepResult",
                    "intakeProgressModal",
                    "imageLightboxModal",
                    "audioPreviewModal",
                    "auditHeroBanner",
                    "auditSummaryCallout",
                    "sectionAReportTable",
                    "sectionBAttTable",
                    "sectionCConsTable",
                    "sectionDLogicTable",
                    "自动生成申诉报告",
                    "投理助手",
                    "AI报告判责",
                    "地市统计报表",
                ):
                    self.assertIn(marker, idx_html)
                # 验证已裁剪无关旧模块，仅保留 AI报告判责 单一闭环演示，且无重复开始解析按钮
                for removed in ("view-preaudit", "view-callback", "view-rules", "btnParseFromPreview"):
                    self.assertNotIn(removed, idx_html)
                self.assertIn("uploadPreviewSection", idx_html)
                self.assertIn("uploadPreviewThumbGrid", idx_html)
                self.assertIn('href="/styles.css', idx_html)
                self.assertIn('src="/app.js', idx_html)

                # 验证拼音简写路由 /yzss、/yzss/<case_id>、/bgpz 均可直接访问且防缓存
                for route in ("/yzss", "/yzss/2026061402003003", "/bgpz"):
                    s_r, b_r, h_r = await call("GET", route)
                    self.assertEqual(s_r, 200, route)
                    self.assertIn("no-store", h_r.get("cache-control", "").lower())
                    self.assertIn("AI报告判责", b_r.decode("utf-8"))

                # 验证上传后即时预览接口 + 2026061402003003 精确复原三张参考图内容
                sc_boundary = "----AppealShowcaseBoundary"
                from PIL import Image as _PILImage
                _png_buf = io.BytesIO()
                _PILImage.new("RGB", (600, 400), color=(240, 245, 255)).save(_png_buf, format="PNG")
                _jpg_buf = io.BytesIO()
                _PILImage.new("RGB", (600, 400), color=(250, 245, 240)).save(_jpg_buf, format="JPEG")
                sc_zip_buf = io.BytesIO()
                with zipfile.ZipFile(sc_zip_buf, "w") as zf:
                    zf.writestr("附件1-办理活动截图.png", _png_buf.getvalue())
                    zf.writestr("附件6-金融业务专席及统一陈列业务告知书.jpg", _jpg_buf.getvalue())
                sc_parts = [
                    f"--{sc_boundary}\r\nContent-Disposition: form-data; name=\"case_id\"\r\n\r\n部-2026061402003003\r\n".encode("utf-8"),
                    (
                        f"--{sc_boundary}\r\nContent-Disposition: form-data; name=\"report_file\"; filename=\"部-2026061402003003.txt\"\r\n"
                        f"Content-Type: text/plain\r\n\r\n"
                        f"关于用户申诉处理情况报告\n申诉信息流水号（部-2026061402003003）\n"
                        f"一、用户申诉原文\n本人2026年4月前往营业厅办理更换新卡，请求帮助。\n"
                        f"二、申诉核查情况\n服务争议点1：经核查相关业务。\r\n"
                    ).encode("utf-8"),
                    (
                        f"--{sc_boundary}\r\nContent-Disposition: form-data; name=\"evidence_archive\"; filename=\"附件.zip\"\r\n"
                        f"Content-Type: application/zip\r\n\r\n"
                    ).encode("utf-8") + sc_zip_buf.getvalue() + b"\r\n",
                    f"--{sc_boundary}--\r\n".encode("utf-8"),
                ]
                sc_body = b"".join(sc_parts)
                pv_scope = {
                    **mp_scope,
                    "path": "/api/v1/cases/preview-upload",
                    "raw_path": b"/api/v1/cases/preview-upload",
                    "headers": [
                        (b"content-type", f"multipart/form-data; boundary={sc_boundary}".encode("utf-8")),
                        (b"content-length", str(len(sc_body)).encode("utf-8")),
                    ],
                }
                pv_sent = False
                async def pv_receive():
                    nonlocal pv_sent
                    if not pv_sent:
                        pv_sent = True
                        return {"type": "http.request", "body": sc_body, "more_body": False}
                    return {"type": "http.disconnect"}
                pv_status = 0
                pv_chunks: list[bytes] = []
                async def pv_send(msg):
                    nonlocal pv_status
                    if msg["type"] == "http.response.start":
                        pv_status = msg["status"]
                    elif msg["type"] == "http.response.body":
                        pv_chunks.append(msg.get("body", b""))
                await app(pv_scope, pv_receive, pv_send)
                self.assertEqual(pv_status, 200)
                pv_json = json.loads(b"".join(pv_chunks).decode("utf-8"))
                self.assertTrue(pv_json["is_showcase_preset"])
                self.assertEqual(pv_json["detected_case_id"], "部-2026061402003003")
                self.assertIn("一、用户申诉原文", pv_json["report"]["appeal_body"])
                self.assertIn("本人2026年4月前往营业厅办理更换新卡", pv_json["report"]["appeal_body"])
                self.assertNotIn("二、申诉核查情况", pv_json["report"]["appeal_body"])
                self.assertNotIn("关于用户申诉处理情况报告", pv_json["report"]["appeal_body"])
                self.assertEqual(len(pv_json["attachments"]), 2)

                # 基于 preview_id 触发解析流，验证完整复原 部-2026061402003003 新图内容（A=9, B=33, C=4, D=1, 核心问题=2, 97%）
                ps_boundary = "----ParsePrevBoundary"
                ps_body = (
                    f"--{ps_boundary}\r\nContent-Disposition: form-data; name=\"preview_id\"\r\n\r\n{pv_json['preview_id']}\r\n"
                    f"--{ps_boundary}\r\nContent-Disposition: form-data; name=\"case_id\"\r\n\r\n部-2026061402003003\r\n"
                    f"--{ps_boundary}--\r\n"
                ).encode("utf-8")
                ps_scope = {
                    **mp_scope,
                    "path": "/api/v1/cases/parse-preview-stream",
                    "raw_path": b"/api/v1/cases/parse-preview-stream",
                    "headers": [
                        (b"content-type", f"multipart/form-data; boundary={ps_boundary}".encode("utf-8")),
                        (b"content-length", str(len(ps_body)).encode("utf-8")),
                    ],
                }
                ps_sent = False
                ps_done = asyncio.Event()
                async def ps_receive():
                    nonlocal ps_sent
                    if not ps_sent:
                        ps_sent = True
                        return {"type": "http.request", "body": ps_body, "more_body": False}
                    await ps_done.wait()
                    return {"type": "http.disconnect"}
                ps_status = 0
                ps_chunks: list[bytes] = []
                async def ps_send(msg):
                    nonlocal ps_status
                    if msg["type"] == "http.response.start":
                        ps_status = msg["status"]
                    elif msg["type"] == "http.response.body":
                        ps_chunks.append(msg.get("body", b""))
                        if not msg.get("more_body", False):
                            ps_done.set()
                await app(ps_scope, ps_receive, ps_send)
                ps_text = b"".join(ps_chunks).decode("utf-8", errors="replace")
                self.assertEqual(ps_status, 200, ps_text)
                self.assertIn("event: completed", ps_text)
                comp_data_line = [ln[5:].strip() for ln in ps_text.splitlines() if ln.startswith("data:")][-1]
                comp_res = json.loads(comp_data_line)["result"]
                self.assertTrue(comp_res.get("is_showcase_restored"))
                self.assertEqual(comp_res["aggregated_summary"]["core_issue_count"], 2)
                self.assertEqual(comp_res["aggregated_summary"]["confidence_score"], 97)
                self.assertEqual(comp_res["aggregated_summary"]["total_check_points"], 114)
                self.assertEqual(len(comp_res["report_audit"]["rules"]), 9)
                self.assertEqual(comp_res["report_audit"]["rules"][8]["status"], "FAIL")
                self.assertEqual(len(comp_res["attachment_audits"]), 33)
                self.assertEqual(comp_res["attachment_audits"][5]["overall_status"], "NON_COMPLIANT")
                self.assertEqual(comp_res["attachment_audits"][14]["overall_status"], "COMPLIANT")
                self.assertEqual(len(comp_res["cross_consistency_audits"]), 4)
                self.assertEqual(len(comp_res["cross_logic_audits"]), 1)
                self.assertEqual(comp_res["cross_logic_audits"][0]["status"], "PASS")

                # 验证第二个预设工单 部-2026072702010439（核心问题=4, 86%, 79校验点, A=6, B=19全正常, C=2第2异常, D=2全异常）
                ps2_body = (
                    f"--{ps_boundary}\r\nContent-Disposition: form-data; name=\"preview_id\"\r\n\r\n{pv_json['preview_id']}\r\n"
                    f"--{ps_boundary}\r\nContent-Disposition: form-data; name=\"case_id\"\r\n\r\n部-2026072702010439\r\n"
                    f"--{ps_boundary}--\r\n"
                ).encode("utf-8")
                ps2_scope = {
                    **ps_scope,
                    "headers": [
                        (b"content-type", f"multipart/form-data; boundary={ps_boundary}".encode("utf-8")),
                        (b"content-length", str(len(ps2_body)).encode("utf-8")),
                    ],
                }
                ps2_sent = False
                ps2_done = asyncio.Event()
                async def ps2_receive():
                    nonlocal ps2_sent
                    if not ps2_sent:
                        ps2_sent = True
                        return {"type": "http.request", "body": ps2_body, "more_body": False}
                    await ps2_done.wait()
                    return {"type": "http.disconnect"}
                ps2_status = 0
                ps2_chunks: list[bytes] = []
                async def ps2_send(msg):
                    nonlocal ps2_status
                    if msg["type"] == "http.response.start":
                        ps2_status = msg["status"]
                    elif msg["type"] == "http.response.body":
                        ps2_chunks.append(msg.get("body", b""))
                        if not msg.get("more_body", False):
                            ps2_done.set()
                await app(ps2_scope, ps2_receive, ps2_send)
                ps2_text = b"".join(ps2_chunks).decode("utf-8", errors="replace")
                self.assertEqual(ps2_status, 200, ps2_text)
                comp2_line = [ln[5:].strip() for ln in ps2_text.splitlines() if ln.startswith("data:")][-1]
                comp2 = json.loads(comp2_line)["result"]
                self.assertEqual(comp2["case_id"], "部-2026072702010439")
                self.assertEqual(comp2["aggregated_summary"]["core_issue_count"], 4)
                self.assertEqual(comp2["aggregated_summary"]["confidence_score"], 86)
                self.assertEqual(comp2["aggregated_summary"]["total_check_points"], 79)
                self.assertEqual(comp2["aggregated_summary"]["involved_month"], "2022年8月")
                self.assertEqual(len(comp2["report_audit"]["rules"]), 6)
                self.assertEqual(len(comp2["attachment_audits"]), 19)
                self.assertTrue(all(a["overall_status"] == "COMPLIANT" for a in comp2["attachment_audits"]))
                self.assertEqual(len(comp2["cross_consistency_audits"]), 2)
                self.assertEqual(comp2["cross_consistency_audits"][1]["status"], "FAIL")
                self.assertEqual(len(comp2["cross_logic_audits"]), 2)
                self.assertEqual(comp2["cross_logic_audits"][0]["status"], "FAIL")
                self.assertEqual(comp2["cross_logic_audits"][1]["status"], "FAIL")

                # 验证第三个预设工单 部-2026080402010644（核心问题=4, 97% 较高, 24校验点, 2025年3月, A=9含第4&第9异常, B=9全正常, C=1异常, D=4仅第3异常）
                ps3_body = (
                    f"--{ps_boundary}\r\nContent-Disposition: form-data; name=\"preview_id\"\r\n\r\n{pv_json['preview_id']}\r\n"
                    f"--{ps_boundary}\r\nContent-Disposition: form-data; name=\"case_id\"\r\n\r\n部-2026080402010644\r\n"
                    f"--{ps_boundary}--\r\n"
                ).encode("utf-8")
                ps3_scope = {
                    **ps_scope,
                    "headers": [
                        (b"content-type", f"multipart/form-data; boundary={ps_boundary}".encode("utf-8")),
                        (b"content-length", str(len(ps3_body)).encode("utf-8")),
                    ],
                }
                ps3_sent = False
                ps3_done = asyncio.Event()
                async def ps3_receive():
                    nonlocal ps3_sent
                    if not ps3_sent:
                        ps3_sent = True
                        return {"type": "http.request", "body": ps3_body, "more_body": False}
                    await ps3_done.wait()
                    return {"type": "http.disconnect"}
                ps3_status = 0
                ps3_chunks: list[bytes] = []
                async def ps3_send(msg):
                    nonlocal ps3_status
                    if msg["type"] == "http.response.start":
                        ps3_status = msg["status"]
                    elif msg["type"] == "http.response.body":
                        ps3_chunks.append(msg.get("body", b""))
                        if not msg.get("more_body", False):
                            ps3_done.set()
                await app(ps3_scope, ps3_receive, ps3_send)
                ps3_text = b"".join(ps3_chunks).decode("utf-8", errors="replace")
                self.assertEqual(ps3_status, 200, ps3_text)
                comp3_line = [ln[5:].strip() for ln in ps3_text.splitlines() if ln.startswith("data:")][-1]
                comp3 = json.loads(comp3_line)["result"]
                self.assertEqual(comp3["case_id"], "部-2026080402010644")
                self.assertEqual(comp3["aggregated_summary"]["core_issue_count"], 4)
                self.assertEqual(comp3["aggregated_summary"]["confidence_score"], 97)
                self.assertEqual(comp3["aggregated_summary"]["confidence_label"], "较高")
                self.assertEqual(comp3["aggregated_summary"]["total_check_points"], 24)
                self.assertEqual(comp3["aggregated_summary"]["involved_month"], "2025年3月")
                self.assertEqual(len(comp3["report_audit"]["rules"]), 9)
                self.assertEqual(comp3["report_audit"]["rules"][3]["status"], "FAIL")
                self.assertEqual(comp3["report_audit"]["rules"][8]["status"], "FAIL")
                self.assertEqual(len(comp3["attachment_audits"]), 9)
                self.assertTrue(all(a["overall_status"] == "COMPLIANT" for a in comp3["attachment_audits"]))
                self.assertEqual(len(comp3["cross_consistency_audits"]), 1)
                self.assertEqual(comp3["cross_consistency_audits"][0]["status"], "FAIL")
                self.assertEqual(len(comp3["cross_logic_audits"]), 4)
                self.assertEqual(comp3["cross_logic_audits"][2]["status"], "FAIL")
                self.assertEqual(comp3["cross_logic_audits"][3]["status"], "PASS")

            asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
