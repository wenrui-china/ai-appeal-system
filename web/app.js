// 5G+ 凭证中心 · AI报告判责（独立上传页 -> 实时分析进度 -> A/B/C/D 四维聚合 AI稽核结果页）

const UI_VERSION = "20270102c";

const STATE = {
  apiOnline: false,
  auditMode: "MIIT_EXTERNAL",
  activeView: "ai-audit", // 'ai-audit' | 'auto-report'
  intakeStep: "upload", // 'upload' | 'result'
  intakeAuditTab: "audit", // 'report' | 'audit'
  intakeReportFile: null,
  intakeArchiveFile: null,
  detectedCaseId: "",
  intakePreview: null, // { preview_id, detected_case_id, is_showcase_preset, report, attachments }
  intakeResult: null,
  intakeAttFilter: "ALL",
  draftType: "DETERMINATION", // 'DETERMINATION' | 'TRANSFER'
  currentDraft: null,
};

let toastTimer = null;
function toast(msg) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 2800);
}

function escHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtSize(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

// ==================== LEFT SIDEBAR (EXACT REFERENCE MENU) ====================
function switchMainView(menu) {
  STATE.activeView = menu;
  document.querySelectorAll(".rail .nav-item").forEach((b) => {
    const isAct = b.dataset.menu === menu;
    b.classList.toggle("active", isAct);
    if (isAct) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  const intakeEl = document.getElementById("view-intake");
  const draftEl = document.getElementById("view-draft-studio");
  const precheckEl = document.getElementById("view-front-precheck");
  const audioEl = document.getElementById("view-offline-audio");
  const hq80El = document.getElementById("view-hq80-studio");
  intakeEl.classList.toggle("hidden", menu !== "ai-audit");
  draftEl.classList.toggle("hidden", menu !== "auto-report");
  if (precheckEl) precheckEl.classList.toggle("hidden", menu !== "front-helper");
  if (audioEl) audioEl.classList.toggle("hidden", menu !== "smart-check");
  if (hq80El) hq80El.classList.toggle("hidden", menu !== "complaint-helper");
  if (menu === "auto-report") syncDraftCaseOptions();
  if (menu === "front-helper") syncPrecheckOptions();
}

document.querySelectorAll(".rail .nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    const menu = btn.dataset.menu;
    if (menu === "ai-audit") {
      switchMainView("ai-audit");
      showIntakeStep("upload");
      return;
    }
    if (menu === "auto-report" || menu === "front-helper" || menu === "smart-check" || menu === "complaint-helper") {
      switchMainView(menu);
      return;
    }
    const label = btn.textContent.trim();
    toast(`「${label}」为凭证中心菜单项，当前已开放「AI报告判责」「自动生成申诉报告」「前置助手平台」「智检中心」「投理助手(80渠道)」`);
  });
});

// ==================== STEP & TAB NAVIGATION ====================
function showIntakeStep(step) {
  STATE.intakeStep = step;
  const uploadEl = document.getElementById("intakeStepUpload");
  const resultEl = document.getElementById("intakeStepResult");
  if (step === "result" && STATE.intakeResult) {
    uploadEl.classList.add("hidden");
    resultEl.classList.remove("hidden");
    window.scrollTo({ top: 0, behavior: "smooth" });
  } else {
    resultEl.classList.add("hidden");
    uploadEl.classList.remove("hidden");
  }
}

function switchAuditTab(tab) {
  STATE.intakeAuditTab = tab;
  document.querySelectorAll("#auditResultTabs .audit-utab").forEach((b) => {
    const active = b.dataset.audittab === tab;
    b.classList.toggle("active", active);
    b.setAttribute("aria-selected", String(active));
  });
  document.getElementById("auditTabReport").classList.toggle("hidden", tab !== "report");
  document.getElementById("auditTabAudit").classList.toggle("hidden", tab !== "audit");
}

// ==================== UPLOAD FILE STAGING ====================
function renderStagedFiles() {
  const rptChip = document.getElementById("selectedReportChip");
  if (STATE.intakeReportFile) {
    rptChip.classList.remove("hidden");
    rptChip.innerHTML = `✓ <span>${escHtml(STATE.intakeReportFile.name)}</span> <span class="mono">(${fmtSize(STATE.intakeReportFile.size)})</span>`;
  } else {
    rptChip.classList.add("hidden");
  }

  const arcChip = document.getElementById("selectedArchiveChip");
  if (STATE.intakeArchiveFile) {
    arcChip.classList.remove("hidden");
    arcChip.innerHTML = `✓ <span>${escHtml(STATE.intakeArchiveFile.name)}</span> <span class="mono">(${fmtSize(STATE.intakeArchiveFile.size)})</span>`;
  } else {
    arcChip.classList.add("hidden");
  }

  const readyHint = document.getElementById("uploadReadyHint");
  const readyDot = document.getElementById("uploadReadyDot");
  if (readyHint) {
    if (STATE.intakeReportFile && STATE.intakeArchiveFile) {
      const cidTxt = STATE.detectedCaseId ? `（工单 ${STATE.detectedCaseId}）` : "";
      readyHint.textContent = `材料已就绪${cidTxt}，点击右侧「开始解析」生成 AI稽核结果`;
      readyHint.classList.add("ready");
      if (readyDot) readyDot.classList.add("ready");
    } else if (STATE.intakeReportFile || STATE.intakeArchiveFile) {
      readyHint.textContent = STATE.intakeReportFile
        ? "已选择 Word 申诉正文，请继续上传全部附件压缩包"
        : "已选择附件压缩包，请继续上传 Word 申诉正文";
      readyHint.classList.remove("ready");
      if (readyDot) readyDot.classList.remove("ready");
    } else {
      readyHint.textContent = "请上传 1 份 Word 申诉正文与 1 份全部附件压缩包，上传后下方将即时呈现申诉正文与附件缩略图";
      readyHint.classList.remove("ready");
      if (readyDot) readyDot.classList.remove("ready");
    }
  }
}

function formatAppealBodyHtml(rawText) {
  const lines = String(rawText || "")
    .split(/\r?\n/)
    .map((ln) => ln.trim())
    .filter(Boolean);
  if (!lines.length) {
    return `<p class="appeal-paper-para">（未检测到申诉正文）</p>`;
  }
  const headingRe = /^(?:[一二三四五六七八九十]+[、.．\s]*.*|(?:用户)?申诉(?:原文|内容|诉求)[：:]?)$/;
  return lines
    .map((ln, idx) => {
      if (idx === 0 && headingRe.test(ln) && ln.length <= 28) {
        return `<h3 class="appeal-paper-heading">${escHtml(ln)}</h3>`;
      }
      return `<p class="appeal-paper-para">${escHtml(ln)}</p>`;
    })
    .join("");
}

let previewReqSeq = 0;
async function triggerUploadPreview() {
  if (!STATE.apiOnline) return;
  if (!STATE.intakeReportFile && !STATE.intakeArchiveFile) {
    STATE.intakePreview = null;
    STATE.detectedCaseId = "";
    document.getElementById("uploadPreviewSection").classList.add("hidden");
    return;
  }

  const reqSeq = ++previewReqSeq;
  const sec = document.getElementById("uploadPreviewSection");
  const statusEl = document.getElementById("uploadPreviewStatus");
  const wordBox = document.getElementById("uploadPreviewWordBox");
  const attBox = document.getElementById("uploadPreviewAttBox");
  sec.classList.remove("hidden");
  statusEl.textContent = "正在解包并读取 Word 正文与全部附件缩略图…";

  try {
    const fd = new FormData();
    if (STATE.intakeReportFile) fd.append("report_file", STATE.intakeReportFile);
    if (STATE.intakeArchiveFile) fd.append("evidence_archive", STATE.intakeArchiveFile);

    const res = await fetch("/api/v1/cases/preview-upload", { method: "POST", body: fd });
    if (!res.ok) {
      const errBody = await res.json().catch(() => ({}));
      throw new Error(errBody.detail || `HTTP ${res.status}`);
    }
    const data = await res.json();
    if (reqSeq !== previewReqSeq) return;

    STATE.intakePreview = data;
    STATE.detectedCaseId = data.detected_case_id || "";
    const cidInput = document.getElementById("inputCaseIdInline");
    if (cidInput && !cidInput.value.trim() && STATE.detectedCaseId) {
      cidInput.value = STATE.detectedCaseId;
    }
    renderStagedFiles();

    const rpt = data.report;
    const atts = data.attachments || [];
    const pid = encodeURIComponent(data.preview_id);

    statusEl.textContent = `已读取：${rpt ? "Word 正文" : "待选 Word"}${atts.length ? ` · 附件 ${atts.length} 份` : ""}${data.detected_case_id ? ` · 工单 ${data.detected_case_id}` : ""}`;

    if (rpt) {
      const appealBody = rpt.appeal_body || rpt.full_text || "(未检测到申诉正文)";
      wordBox.classList.remove("hidden");
      document.getElementById("uploadPreviewWordMeta").innerHTML = `
        <span class="preview-meta-pill">${escHtml(rpt.filename)}</span>
        <span class="preview-meta-pill">共 ${appealBody.length} 字</span>
      `;
      document.getElementById("uploadPreviewWordText").innerHTML = formatAppealBodyHtml(appealBody);
    } else {
      wordBox.classList.add("hidden");
    }

    if (atts.length > 0) {
      attBox.classList.remove("hidden");
      document.getElementById("uploadPreviewAttMeta").textContent = `共 ${atts.length} 份`;
      const grid = document.getElementById("uploadPreviewThumbGrid");
      grid.innerHTML = atts
        .map((a) => {
          const prevUrl = a.preview_file_id ? `/api/v1/cases/${pid}/files/${encodeURIComponent(a.preview_file_id)}` : "";
          const rawUrl = `/api/v1/cases/${pid}/files/${encodeURIComponent(a.file_id)}`;
          const metaTxt = a.image_quality
            ? `${a.image_quality.width}×${a.image_quality.height} px`
            : a.media_kind === "pdf"
            ? `PDF 第1页 · 共 ${a.page_count} 页`
            : fmtSize(a.size_bytes);

          let mediaHtml = `<span class="preview-thumb-type-icon preview-thumb-type-doc">DOC</span>`;
          let triggerAttr = "";
          if ((a.media_kind === "image" || a.media_kind === "pdf") && prevUrl) {
            mediaHtml = `<img src="${prevUrl}" alt="${escHtml(a.original_filename)}" loading="lazy" />`;
            triggerAttr = `data-lightbox-src="${prevUrl}" data-lightbox-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-lightbox-meta="${escHtml(metaTxt)}"`;
          } else if (a.media_kind === "pdf") {
            mediaHtml = `<span class="preview-thumb-type-icon preview-thumb-type-pdf">PDF</span>`;
          } else if (a.media_kind === "audio") {
            mediaHtml = `<span class="preview-thumb-type-icon preview-thumb-type-audio">♪</span>`;
            triggerAttr = `data-audio-src="${rawUrl}" data-audio-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-audio-meta="${escHtml(a.audio_info?.summary || fmtSize(a.size_bytes))}" data-audio-text=""`;
          }

          return `
            <div class="preview-thumb-card" ${triggerAttr} title="${escHtml(a.original_filename)}">
              <div class="preview-thumb-media">
                <span class="preview-thumb-idx">附件${a.logical_index}</span>
                ${mediaHtml}
              </div>
              <div class="preview-thumb-name">${escHtml(a.original_filename)}</div>
            </div>`;
        })
        .join("");
      bindPreviewTriggers(grid);
    } else {
      attBox.classList.add("hidden");
    }
  } catch (err) {
    if (reqSeq !== previewReqSeq) return;
    statusEl.textContent = `预览读取失败：${err.message}`;
    toast(`预览读取失败：${err.message}`);
  }
}

// ==================== BADGES & AGGREGATED MODEL HELPERS ====================
function prioChipHtml(sev) {
  const s = String(sev || "MEDIUM").toUpperCase();
  if (s === "HIGH" || s === "高") return `<span class="prio-chip prio-high">高</span>`;
  if (s === "LOW" || s === "低") return `<span class="prio-chip prio-low">低</span>`;
  return `<span class="prio-chip prio-med">中</span>`;
}

function sevMiniHtml(sev) {
  const s = String(sev || "MEDIUM").toUpperCase();
  if (s === "HIGH" || s === "高") return `<span class="issue-sev-mini high">高</span>`;
  if (s === "LOW" || s === "低") return `<span class="issue-sev-mini low">低</span>`;
  return `<span class="issue-sev-mini med">中</span>`;
}

function inferFallbackProofDir(att) {
  if (att.proof_direction) return att.proof_direction;
  const map = {
    "ATT-AGR": "用于证明业务办理确认过程及用户确认",
    "ATT-SMS-OK": "用于证明业务办理、订购或生效结果",
    "ATT-REC": "用于证明客户与客服的沟通内容",
    "ATT-BILL": "用于证明用户资费账单、套餐构成及费用明细",
    "ATT-TAR": "用于证明资费标准、套餐规则及官方公示情况",
    "ATT-FIN-SCENE": "用于证明金融业务专席受理及现场告知情况",
    "ATT-VER": "用于证明二次确认、验证码交互及用户确认过程",
    "ATT-CRM": "用于证明业务办理、变更、订购或受理记录",
    "ATT-CON": "用于证明客户投诉、处理过程及回访记录",
  };
  return map[att.att_type] || "用于证明该附件所载业务事实";
}

function renderRuleItemHtml(r) {
  const statusMap = {
    FAIL: { cls: "r-fail", badge: "badge-crimson", label: "不符合" },
    PENDING_VERIFY: { cls: "r-pending", badge: "badge-amber", label: "待核验" },
    PASS: { cls: "r-pass", badge: "badge-jade", label: "符合" },
    NOT_APPLICABLE: { cls: "r-na", badge: "badge-muted", label: "不适用" },
  };
  const st = statusMap[r.status] || statusMap.PENDING_VERIFY;
  const clausesHtml = (r.mapped_clauses || []).length
    ? `<div class="rule-clause-box">
        <strong>关联工信部判责条款：</strong>
        ${r.mapped_clauses
          .map(
            (c) =>
              `<div style="margin-top:2px"><span class="badge badge-crimson mono">${escHtml(c.clause_code)}</span> ${
                c.severity_tier ? `<span class="badge badge-muted mono">${escHtml(c.severity_tier)}级</span> ` : ""
              }${escHtml(c.clause_text)}</div>`
          )
          .join("")}
      </div>`
    : "";
  return `
    <div class="rule-item ${st.cls}">
      <div class="rule-item-top">
        <div class="rule-item-title"><span class="mono">${escHtml(r.rule_id)}</span> · ${escHtml(r.rule_name)}</div>
        <div style="display:flex;gap:5px;flex-shrink:0">
          <span class="badge badge-muted mono">${escHtml(r.severity || "")}</span>
          <span class="badge ${st.badge}">${st.label}</span>
        </div>
      </div>
      <div>${escHtml(r.reason)}</div>
      ${r.fix_suggestion ? `<div style="margin-top:4px;color:#1d2939"><strong>整改建议：</strong>${escHtml(r.fix_suggestion)}</div>` : ""}
      ${r.status === "FAIL" || r.status === "PENDING_VERIFY" ? clausesHtml : ""}
    </div>`;
}

function ensureAggregatedModel(data) {
  const rptRules = data.report_audit?.rules || [];
  const atts = data.attachment_audits || [];
  const cons = data.cross_consistency_audits || [];
  const logics = data.cross_logic_audits || [];
  if (data.aggregated_summary) return data.aggregated_summary;

  const rptFails = rptRules.filter((r) => r.status === "FAIL");
  const attFailRows = atts.filter((a) => a.overall_status === "NON_COMPLIANT");
  const attPendingRows = atts.filter((a) => a.overall_status === "RISK_PENDING");
  const consFails = cons.filter((c) => c.status === "FAIL");
  const logicFails = logics.filter((d) => d.status === "FAIL");
  const coreCount = rptFails.length + attFailRows.length + consFails.length + logicFails.length;
  const liableCnt = data.liability_report?.counts?.liable || 0;
  const conclusion = coreCount > 0 || liableCnt > 0 ? "FAIL" : attPendingRows.length > 0 ? "PENDING" : "PASS";
  const conclusionLabel = conclusion === "FAIL" ? "稽核不通过" : conclusion === "PENDING" ? "存在待核风险" : "稽核通过";
  const refDate = data.business_handle_date || data.appeal_submitted_date || "";
  const ymMatch = refDate.match(/^(\d{4})-(\d{1,2})/);
  const involvedMonth = ymMatch ? `${ymMatch[1]}年${Number(ymMatch[2])}月` : "-";
  const totalChecks = rptRules.length + atts.reduce((acc, a) => acc + (a.rules || []).length, 0) + cons.length + logics.length;

  return {
    conclusion,
    conclusion_label: conclusionLabel,
    core_issue_count: coreCount,
    pending_count: attPendingRows.length,
    total_check_points: totalChecks,
    related_phone: "-",
    involved_month: involvedMonth,
    confidence_score: 85,
    confidence_label: "较高",
    headline: `本次共稽核 ${atts.length} 个附件，覆盖 ${totalChecks} 个规则稽核点，核心发现汇总如下：`,
    summary_bullets: [
      {
        key: "report",
        title: `报告规范问题（${rptFails.length}项）`,
        count: rptFails.length,
        text: rptFails.length ? rptFails.map((r) => `${r.rule_name}：${r.reason}`).join("；") : "报告正文结构、脱敏、时间格式与附件引用均正常。",
      },
      {
        key: "single_att",
        title: `单个附件稽核问题（${attFailRows.length}项）`,
        count: attFailRows.length,
        text: attFailRows.length
          ? attFailRows.map((a) => `附件${a.logical_index}(${a.original_filename})存在 ${a.counts?.fail || 1} 项违规`).join("；")
          : "未检出单个附件硬性违规。",
      },
      {
        key: "consistency",
        title: `附件一致性问题（${consFails.length}项）`,
        count: consFails.length,
        text: consFails.length ? consFails.map((c) => `${c.check_point}：${c.detail}`).join("；") : "跨附件核心要素一致。",
      },
      {
        key: "logic",
        title: `跨附件逻辑校验问题（${logicFails.length}项）`,
        count: logicFails.length,
        text: logicFails.length ? logicFails.map((d) => `${d.check_point}：${d.detail}`).join("；") : "跨附件时序与闭环逻辑校验正常。",
      },
    ],
  };
}

// ==================== STEP 3: AI稽核结果 RENDERER ====================
function renderInvolvedAttachmentsHtml(involved, caseId, attById) {
  if (!involved || !involved.length) return `<span style="color:var(--text-faint)">—</span>`;
  const cid = encodeURIComponent(caseId);
  return `<div class="involved-att-stack">${involved
    .map((item) => {
      if (item.media_kind === "report") {
        return `<div class="involved-att-item"><span class="involved-tag-ico" style="background:#eff6ff;color:#1677ff">文</span><span>${escHtml(item.original_filename)}</span></div>`;
      }
      const fullAtt = attById[item.file_id];
      const prevId = item.preview_file_id || fullAtt?.preview_file_id;
      const isVisual = (item.media_kind === "image" || item.media_kind === "pdf") && prevId;
      const url = isVisual ? `/api/v1/cases/${cid}/files/${encodeURIComponent(prevId)}` : "";
      const audioUrl = item.media_kind === "audio" && item.file_id ? `/api/v1/cases/${cid}/files/${encodeURIComponent(item.file_id)}` : "";
      let iconHtml = `<span class="involved-tag-ico" style="background:#e0e7ff;color:#4338ca">档</span>`;
      if (item.media_kind === "image" && url) {
        iconHtml = `<img class="involved-mini-ico" src="${url}" alt="" />`;
      } else if (item.media_kind === "pdf") {
        iconHtml = `<span class="involved-tag-ico" style="background:#fee2e2;color:#dc2626">PDF</span>`;
      } else if (item.media_kind === "audio") {
        iconHtml = `<span class="involved-tag-ico" style="background:#dbeafe;color:#1d4ed8">音</span>`;
      }
      if (isVisual) {
        return `<div class="involved-att-item">${iconHtml}<button type="button" class="involved-att-clickable" data-lightbox-src="${url}" data-lightbox-title="${escHtml(`附件${item.logical_index} · ${item.original_filename}`)}" data-lightbox-meta="">${escHtml(item.original_filename)}</button></div>`;
      }
      if (audioUrl) {
        return `<div class="involved-att-item">${iconHtml}<button type="button" class="involved-att-clickable" data-audio-src="${audioUrl}" data-audio-title="${escHtml(`附件${item.logical_index} · ${item.original_filename}`)}" data-audio-meta="${escHtml(fullAtt?.audio_info?.summary || "")}" data-audio-text="${escHtml(fullAtt?.extracted_text || "")}">${escHtml(item.original_filename)}</button></div>`;
      }
      return `<div class="involved-att-item">${iconHtml}<span>${escHtml(item.original_filename)}</span></div>`;
    })
    .join("")}</div>`;
}

function bindPreviewTriggers(rootEl) {
  rootEl.querySelectorAll("[data-lightbox-src]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.preventDefault();
      openImageLightbox(el.dataset.lightboxSrc, el.dataset.lightboxTitle, el.dataset.lightboxMeta);
    });
  });
  rootEl.querySelectorAll("[data-audio-src]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.preventDefault();
      openAudioPreviewModal(el.dataset.audioSrc, el.dataset.audioTitle, el.dataset.audioMeta, el.dataset.audioText);
    });
  });
}

function statusPillHtml(kind) {
  if (kind === "FAIL") {
    return `<span class="status-pill status-err"><svg viewBox="0 0 14 14" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="7" cy="7" r="5.5"/><path d="M5 5l4 4M9 5l-4 4" stroke-linecap="round"/></svg>异常</span>`;
  }
  if (kind === "PENDING") {
    return `<span class="status-pill status-warn"><svg viewBox="0 0 14 14" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="7" cy="7" r="5.5"/><path d="M7 4.2v3.2M7 9.6v.4" stroke-linecap="round"/></svg>待核</span>`;
  }
  return `<span class="status-pill status-ok"><svg viewBox="0 0 14 14" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="7" cy="7" r="5.5"/><path d="M4.6 7.1l1.6 1.6 3.2-3.4" stroke-linecap="round" stroke-linejoin="round"/></svg>正常</span>`;
}

function openAttachmentDetailModal(att) {
  const modal = document.getElementById("attDetailModal");
  document.getElementById("attDetailModalTitle").textContent = `附件${att.logical_index} · ${att.original_filename}（解析与规则明细）`;
  const metaLine = [
    `${att.att_type} · ${att.att_type_label}`,
    `解析引擎：${att.parse_engine}`,
    att.image_quality ? `${att.image_quality.width}×${att.image_quality.height}px（清晰度 ${att.image_quality.sharpness_score}）` : fmtSize(att.size_bytes),
  ].join(" ｜ ");
  document.getElementById("attDetailModalBody").innerHTML = `
    <div class="mono" style="font-size:11.5px;color:#64748b;margin-bottom:10px">${escHtml(metaLine)}</div>
    ${att.extracted_text ? `<div class="subhead" style="margin-top:0">识别文本原文</div><pre class="parsed-text-box" style="margin-bottom:12px">${escHtml(att.extracted_text)}</pre>` : ""}
    ${(att.notes || []).length ? `<div class="att-note-list" style="margin-bottom:12px">${att.notes.map((n) => `<div>• ${escHtml(n)}</div>`).join("")}</div>` : ""}
    <div class="subhead" style="margin-top:0">工信部单附件规则逐条结果 (${(att.rules || []).length} 条)</div>
    <div style="display:flex;flex-direction:column;gap:7px">${(att.rules || []).map(renderRuleItemHtml).join("")}</div>
  `;
  modal.classList.remove("hidden");
}

function renderIntakeResult() {
  const data = STATE.intakeResult;
  if (!data) {
    showIntakeStep("upload");
    return;
  }
  showIntakeStep("result");
  switchAuditTab(STATE.intakeAuditTab || "audit");

  const agg = ensureAggregatedModel(data);
  const cid = encodeURIComponent(data.case_id);

  // 1. Hero Conclusion Banner (Exact Screenshot 3 Visual)
  const concCls =
    agg.conclusion === "FAIL"
      ? "audit-conclusion-fail"
      : agg.conclusion === "PENDING"
      ? "audit-conclusion-pending"
      : "audit-conclusion-pass";
  const concIcon = agg.conclusion === "FAIL" ? "×" : agg.conclusion === "PENDING" ? "!" : "✓";
  const heroSub =
    agg.core_issue_count > 0
      ? `基于规则引擎与大模型双重校验，发现 <strong>${agg.core_issue_count} 项核心问题</strong>`
      : agg.pending_count > 0
      ? `未检出阻断性违规，发现 <strong style="color:#e67e22">${agg.pending_count} 项待核要点</strong>`
      : `基于规则引擎与大模型双重校验，<strong style="color:#16a34a">全部稽核项均正常通过</strong>`;

  document.getElementById("auditHeroBanner").innerHTML = `
    <div class="audit-hero-left">
      <div class="audit-hero-bot" aria-hidden="true">
        <svg viewBox="0 0 72 72" width="66" height="66" fill="none">
          <defs>
            <linearGradient id="botBody" x1="12" y1="8" x2="60" y2="64" gradientUnits="userSpaceOnUse">
              <stop stop-color="#ffffff"/>
              <stop offset="1" stop-color="#dbeafe"/>
            </linearGradient>
            <linearGradient id="botScreen" x1="18" y1="22" x2="54" y2="46" gradientUnits="userSpaceOnUse">
              <stop stop-color="#0f172a"/>
              <stop offset="1" stop-color="#1e3a8a"/>
            </linearGradient>
          </defs>
          <ellipse cx="36" cy="63" rx="22" ry="4.5" fill="#bfdbfe" opacity="0.7"/>
          <rect x="14" y="14" width="44" height="39" rx="18" fill="url(#botBody)" stroke="#93c5fd" stroke-width="1.8"/>
          <rect x="21" y="23" width="30" height="19" rx="9.5" fill="url(#botScreen)"/>
          <circle cx="30" cy="32.5" r="3.2" fill="#38bdf8"/>
          <circle cx="42" cy="32.5" r="3.2" fill="#38bdf8"/>
          <circle cx="36" cy="9.5" r="3.2" fill="#1d7dfa"/>
          <path d="M36 12.5V14.5" stroke="#1d7dfa" stroke-width="2"/>
        </svg>
      </div>
      <div>
        <div class="audit-hero-title-row">
          <span>AI稽核结论：</span>
          <span class="${concCls}">${escHtml(agg.conclusion_label)} <span class="audit-conclusion-badge-sq">${concIcon}</span></span>
        </div>
        <div class="audit-hero-sub">${heroSub}</div>
        <div class="audit-hero-hint">请根据问题清单与处理建议完善报告后重新判责</div>
      </div>
    </div>
    <div class="audit-hero-metrics">
      <div class="audit-metric-item">
        <span class="audit-metric-icon am-red">
          <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="8" cy="8" r="6"/><path d="M8 4.8v3.6M8 10.8v.4" stroke-linecap="round"/></svg>
        </span>
        <div>
          <div class="audit-metric-label">核心问题</div>
          <div class="audit-metric-val">${agg.core_issue_count} 项</div>
        </div>
      </div>
      <div class="audit-metric-item">
        <span class="audit-metric-icon am-green">
          <svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M5.2 3.2h2l.8 2.4-1.3 1a7.2 7.2 0 0 0 2.7 2.7l1-1.3 2.4.8v2a1 1 0 0 1-1 1A8.8 8.8 0 0 1 4.2 4.2a1 1 0 0 1 1-1z" stroke-linejoin="round"/></svg>
        </span>
        <div>
          <div class="audit-metric-label">关联号码</div>
          <div class="audit-metric-val mono">${escHtml(agg.related_phone || "-")}</div>
        </div>
      </div>
      <div class="audit-metric-item">
        <span class="audit-metric-icon am-teal">
          <svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2.5" y="3.5" width="11" height="10" rx="1.5"/><path d="M5.5 2v2.5M10.5 2v2.5M2.5 6.8h11" stroke-linecap="round"/></svg>
        </span>
        <div>
          <div class="audit-metric-label">涉及月份</div>
          <div class="audit-metric-val">${escHtml(agg.involved_month || "-")}</div>
        </div>
      </div>
      <div class="audit-metric-item">
        <span class="audit-metric-icon am-blue">
          <svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M8 2l5 2v4c0 3.2-2.2 5.3-5 6-2.8-.7-5-2.8-5-6V4l5-2z"/><path d="M5.8 8l1.5 1.5 3-3" stroke-linecap="round" stroke-linejoin="round"/></svg>
        </span>
        <div>
          <div class="audit-metric-label">${escHtml(agg.confidence_title || "综合置信度")}</div>
          <div class="audit-metric-val">${agg.confidence_score ?? 97}% <span class="conf-tag">${escHtml(agg.confidence_label || "很高")}</span></div>
        </div>
      </div>
    </div>
  `;

  // 2. Aggregated Summary Callout (稽核结果 + Pale Blue Document/Loupe Watermark)
  document.getElementById("auditSummaryCallout").innerHTML = `
    <div class="audit-summary-head">
      <span class="audit-sec-svg-box" style="width:20px;height:20px">
        <svg viewBox="0 0 18 18" width="12" height="12" fill="none" stroke="#fff" stroke-width="1.6"><rect x="3" y="2.5" width="12" height="13" rx="1.5"/><path d="M6 6.5h6M6 9.5h6M6 12.5h4" stroke-linecap="round"/></svg>
      </span>
      <span>稽核结果</span>
    </div>
    <div class="audit-summary-headline">${escHtml(agg.headline)}</div>
    <ul class="audit-summary-list">
      ${(agg.summary_bullets || [])
        .map(
          (b) => `
        <li>
          <span class="summary-dot"></span>
          <div class="summary-item-body">
            <strong>${escHtml(b.title)}：</strong>
            ${b.text ? `<span class="summary-item-desc">${escHtml(b.text)}</span>` : ""}
          </div>
        </li>`
        )
        .join("")}
    </ul>
    <svg class="audit-summary-watermark" viewBox="0 0 90 84" fill="none" aria-hidden="true">
      <rect x="10" y="10" width="54" height="64" rx="6" fill="#ffffff" stroke="#c8ddff" stroke-width="2"/>
      <rect x="20" y="22" width="34" height="5" rx="2.5" fill="#dbeafe"/>
      <rect x="20" y="33" width="24" height="5" rx="2.5" fill="#dbeafe"/>
      <rect x="20" y="44" width="28" height="5" rx="2.5" fill="#dbeafe"/>
      <circle cx="58" cy="54" r="15" fill="#eff6ff" stroke="#60a5fa" stroke-width="2.5"/>
      <path d="M52 54l4 4 7-8" stroke="#1d7dfa" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M69 65l10 10" stroke="#60a5fa" stroke-width="3.5" stroke-linecap="round"/>
    </svg>
  `;

  // 3. A. 报告稽核结果 (Exact Clean 4-Column Table)
  const rpt = data.report_audit || {};
  const rptRules = rpt.rules || [];
  document.getElementById("sectionABody").innerHTML = rptRules
    .map((r, idx) => {
      let resHtml = statusPillHtml("PASS");
      if (r.status === "FAIL") {
        resHtml = `
          ${statusPillHtml("FAIL")}
          <ul class="audit-issue-list">
            <li><span class="issue-dot-err">•</span><div>${escHtml(r.reason)}</div></li>
          </ul>`;
      } else if (r.status === "PENDING_VERIFY") {
        resHtml = `
          ${statusPillHtml("PENDING")}
          <ul class="audit-issue-list">
            <li><span class="issue-dot-warn">•</span><div>${escHtml(r.reason)}</div></li>
          </ul>`;
      }
      return `
        <tr>
          <td class="audit-td-num">${idx + 1}</td>
          <td>${escHtml(r.rule_name)}</td>
          <td class="audit-td-center">${prioChipHtml(r.severity)}</td>
          <td>${resHtml}</td>
        </tr>`;
    })
    .join("");

  // 4. B. 单个附件稽核结果 (Exact Clean Screenshot 1 & 2 Table!)
  const allAtts = data.attachment_audits || [];
  const attById = {};
  allAtts.forEach((a) => { attById[a.file_id] = a; });
  const filteredAtts = allAtts.filter((a) =>
    STATE.intakeAttFilter === "ALL" ? true : a.overall_status === STATE.intakeAttFilter
  );

  const secBBody = document.getElementById("sectionBBody");
  if (!filteredAtts.length) {
    secBBody.innerHTML = `<tr><td colspan="4" style="text-align:center;color:var(--text-sub);padding:24px">当前筛选条件下无附件记录。</td></tr>`;
  } else {
    secBBody.innerHTML = filteredAtts
      .map((a) => {
        const isImg = a.media_kind === "image" && a.preview_file_id;
        const isPdf = a.media_kind === "pdf";
        const isAudio = a.media_kind === "audio";
        const prevUrl = a.preview_file_id ? `/api/v1/cases/${cid}/files/${encodeURIComponent(a.preview_file_id)}` : "";
        const rawUrl = `/api/v1/cases/${cid}/files/${encodeURIComponent(a.file_id)}`;
        const metaTxt = a.image_quality
          ? `${a.image_quality.width}×${a.image_quality.height} px · 清晰度 ${a.image_quality.sharpness_score}`
          : isPdf
          ? `PDF 第1页预览 · 共 ${a.page_count} 页`
          : fmtSize(a.size_bytes);

        let iconHtml = "";
        let nameBtnHtml = "";
        if (isImg) {
          iconHtml = `<img class="att-mini-thumb" src="${prevUrl}" alt="${escHtml(a.original_filename)}" data-lightbox-src="${prevUrl}" data-lightbox-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-lightbox-meta="${escHtml(metaTxt)}" title="点击放大原图预览" />`;
          nameBtnHtml = `<button type="button" class="att-link-btn" data-lightbox-src="${prevUrl}" data-lightbox-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-lightbox-meta="${escHtml(metaTxt)}" title="点击放大原图预览">${escHtml(a.original_filename)}</button>`;
        } else if (isPdf && prevUrl) {
          iconHtml = `<span class="att-file-badge att-badge-pdf" data-lightbox-src="${prevUrl}" data-lightbox-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-lightbox-meta="${escHtml(metaTxt)}" title="点击放大预览 PDF">PDF</span>`;
          nameBtnHtml = `<button type="button" class="att-link-btn" data-lightbox-src="${prevUrl}" data-lightbox-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-lightbox-meta="${escHtml(metaTxt)}" title="点击放大预览 PDF">${escHtml(a.original_filename)}</button>`;
        } else if (isAudio) {
          iconHtml = `<span class="att-file-badge att-badge-audio" data-audio-src="${rawUrl}" data-audio-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-audio-meta="${escHtml(a.audio_info?.summary || "")}" data-audio-text="${escHtml(a.extracted_text || "")}" title="点击试听录音">♪</span>`;
          nameBtnHtml = `<button type="button" class="att-link-btn" data-audio-src="${rawUrl}" data-audio-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-audio-meta="${escHtml(a.audio_info?.summary || "")}" data-audio-text="${escHtml(a.extracted_text || "")}" title="点击试听录音">${escHtml(a.original_filename)}</button>`;
        } else {
          iconHtml = `<span class="att-file-badge att-badge-doc">DOC</span>`;
          nameBtnHtml = `<button type="button" class="att-link-btn" data-att-detail-id="${escHtml(a.file_id)}">${escHtml(a.original_filename)}</button>`;
        }

        const issues =
          a.aggregated_issues ||
          (a.rules || [])
            .filter((r) => r.status === "FAIL" || r.status === "PENDING_VERIFY")
            .map((r) => ({
              rule_id: r.rule_id,
              rule_name: r.rule_name,
              status: r.status,
              severity: r.severity,
              summary: `${a.original_filename}（${r.rule_name}）：${r.reason}`,
              mapped_clauses: r.mapped_clauses || [],
            }));
        const failIssues = issues.filter((x) => x.status === "FAIL");
        const pendingIssues = issues.filter((x) => x.status === "PENDING_VERIFY");

        let resultInnerHtml = statusPillHtml("PASS");
        if (a.overall_status === "NON_COMPLIANT") {
          resultInnerHtml = `
            ${statusPillHtml("FAIL")}
            <ul class="audit-issue-list">
              ${failIssues
                .map((iss) => `<li><span class="issue-dot-err">•</span>${sevMiniHtml(iss.severity)}<div>${escHtml(iss.summary)}</div></li>`)
                .join("")}
            </ul>`;
        } else if (a.overall_status === "RISK_PENDING") {
          resultInnerHtml = `
            ${statusPillHtml("PENDING")}
            <ul class="audit-issue-list">
              ${pendingIssues
                .slice(0, 3)
                .map((iss) => `<li><span class="issue-dot-warn">•</span>${sevMiniHtml(iss.severity)}<div>${escHtml(iss.summary)}</div></li>`)
                .join("")}
            </ul>`;
        }

        return `
          <tr>
            <td class="audit-td-num">${a.logical_index}</td>
            <td><div class="att-name-cell">${iconHtml}${nameBtnHtml}</div></td>
            <td class="att-proof-dir">${escHtml(inferFallbackProofDir(a))}</td>
            <td>
              <div class="result-cell-wrap">
                ${resultInnerHtml}
                <button type="button" class="row-detail-btn" data-att-detail-id="${escHtml(a.file_id)}">明细</button>
              </div>
            </td>
          </tr>`;
      })
      .join("");
    bindPreviewTriggers(secBBody);
    secBBody.querySelectorAll("[data-att-detail-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = attById[btn.dataset.attDetailId];
        if (target) openAttachmentDetailModal(target);
      });
    });
  }

  // 5. C. 附件一致性稽核
  const consList = data.cross_consistency_audits || [];
  const secCBody = document.getElementById("sectionCBody");
  if (!consList.length) {
    secCBody.innerHTML = `<tr><td colspan="5" style="text-align:center;color:var(--text-sub);padding:18px">当前工单暂无跨附件一致性比对项。</td></tr>`;
  } else {
    secCBody.innerHTML = consList
      .map((item, idx) => {
        let resHtml = statusPillHtml("PASS");
        if (item.status === "FAIL") {
          const issLines = (item.issues && item.issues.length ? item.issues : [item.detail])
            .map((t) => `<li><span class="issue-dot-err">•</span><div>${escHtml(t)}</div></li>`)
            .join("");
          resHtml = `${statusPillHtml("FAIL")}<ul class="audit-issue-list">${issLines}</ul>`;
        } else if (item.status === "PENDING_VERIFY") {
          resHtml = `${statusPillHtml("PENDING")}<ul class="audit-issue-list"><li><span class="issue-dot-warn">•</span><div>${escHtml(item.detail)}</div></li></ul>`;
        }
        return `
          <tr>
            <td class="audit-td-num">${item.seq || idx + 1}</td>
            <td>${escHtml(item.check_point)}</td>
            <td>${renderInvolvedAttachmentsHtml(item.involved_attachments, data.case_id, attById)}</td>
            <td class="audit-td-center">${prioChipHtml(item.priority)}</td>
            <td>${resHtml}</td>
          </tr>`;
      })
      .join("");
    bindPreviewTriggers(secCBody);
  }

  // 6. D. 跨附件逻辑检查
  const logicList = data.cross_logic_audits || [];
  const secDBody = document.getElementById("sectionDBody");
  if (!logicList.length) {
    secDBody.innerHTML = `<tr><td colspan="5" style="text-align:center;color:var(--text-sub);padding:18px">当前工单暂无跨附件逻辑检查项。</td></tr>`;
  } else {
    secDBody.innerHTML = logicList
      .map((item, idx) => {
        let resHtml = statusPillHtml("PASS");
        if (item.status === "FAIL") {
          const issLines = (item.issues && item.issues.length ? item.issues : [item.detail])
            .map((t) => `<li><span class="issue-dot-err">•</span><div>${escHtml(t)}</div></li>`)
            .join("");
          resHtml = `${statusPillHtml("FAIL")}<ul class="audit-issue-list">${issLines}</ul>`;
        } else if (item.status === "PENDING_VERIFY") {
          resHtml = `${statusPillHtml("PENDING")}<ul class="audit-issue-list"><li><span class="issue-dot-warn">•</span><div>${escHtml(item.detail)}</div></li></ul>`;
        }
        return `
          <tr>
            <td class="audit-td-num">${item.seq || idx + 1}</td>
            <td>${escHtml(item.check_point)}</td>
            <td>${renderInvolvedAttachmentsHtml(item.involved_attachments, data.case_id, attById)}</td>
            <td class="audit-td-center">${prioChipHtml(item.priority)}</td>
            <td>${resHtml}</td>
          </tr>`;
      })
      .join("");
    bindPreviewTriggers(secDBody);
  }

  // 7. Tab 1: 报告内容
  document.getElementById("auditDocMeta").innerHTML = `
    <span><strong>文档名称：</strong>${escHtml(rpt.filename || "—")}</span>
    <span><strong>解析引擎：</strong><span class="mono">${escHtml(rpt.parse_engine || "—")}</span></span>
    <span><strong>声明附件清单：</strong>${(rpt.declared_indices || []).length ? rpt.declared_indices.map((i) => `附件${i}`).join("、") : "未检出显式声明"}</span>
    <span><strong>推断办理日：</strong>${escHtml(data.business_handle_date || "未识别")}</span>
  `;
  document.getElementById("intakeReportText").textContent = rpt.full_text || "(空)";

  // 8. AI判责 Modal (M3 139条款)
  renderLiabilityModalBody(data);
}

function renderLiabilityModalBody(data) {
  const rep = data.liability_report || {};
  const ovMap = {};
  (data.overrides || []).forEach((o) => {
    if (!ovMap[o.target_code]) ovMap[o.target_code] = o;
  });
  const liableItems = rep.liable_list || [];
  const riskItems = rep.risk_list || [];
  const downgradedItems = (rep.process_log || []).filter((p) =>
    (p.policies_applied || []).some((tag) => tag.includes("POLICY-39"))
  );

  const sumBanner = document.getElementById("intakeLiabilitySummary");
  sumBanner.className = "summary-banner " + (liableItems.length > 0 ? "" : riskItems.length > 0 ? "medium" : "low");
  sumBanner.innerHTML = `
    <div><strong>${escHtml(rep.overall_summary_line || "模拟判责已完成")}</strong></div>
    <div class="summary-counts">
      <span class="badge badge-crimson">正式有责 ${liableItems.length}</span>
      <span class="badge badge-amber">风险待核 ${riskItems.length}</span>
    </div>`;

  let lHtml = `<div class="subhead" style="margin-top:0">正式有责列表 (${liableItems.length})</div>`;
  if (!liableItems.length) {
    lHtml += `<div class="finding-card downgraded"><div class="finding-body">当前未检出确定有责条款。</div></div>`;
  }
  lHtml += liableItems
    .map((x) => {
      const ov = ovMap[x.clause_code];
      return `
      <div class="finding-card ${ov ? "overridden" : "liable"}">
        <div class="finding-top">
          <span class="finding-title"><span class="mono">${escHtml(x.clause_code)}</span> · ${escHtml(x.clause_text)}</span>
          <span class="badge ${ov ? "badge-cobalt" : "badge-crimson"}">${ov ? `已覆写 (${escHtml(ov.reason_tag)})` : "成立(有责)"}</span>
        </div>
        <div class="finding-body">${escHtml(x.trigger_point)}</div>
        ${ov ? `<div class="finding-body"><strong>审核覆写留痕：</strong>${escHtml(ov.reason_detail)}</div>` : ""}
        <div class="finding-foot">
          <div class="tag-row">
            ${(x.recall_channels || []).map((c) => `<span class="badge badge-muted mono">${escHtml(c)}</span>`).join("")}
            ${(x.policies_applied || []).map((p) => `<span class="badge badge-cobalt mono">${escHtml(p)}</span>`).join("")}
          </div>
          <button type="button" class="override-btn" data-intake-override="${escHtml(x.clause_code)}">${ov ? "追加覆写" : "人工覆写"}</button>
        </div>
      </div>`;
    })
    .join("");

  lHtml += `<div class="subhead">风险待核列表 (${riskItems.length})</div>`;
  lHtml += riskItems
    .map(
      (x) => `
      <div class="finding-card risk">
        <div class="finding-top">
          <span class="finding-title"><span class="mono">${escHtml(x.clause_code)}</span> · ${escHtml(x.clause_text)}</span>
          <span class="badge badge-amber">风险待核</span>
        </div>
        <div class="finding-body">${escHtml(x.trigger_fact)}</div>
        <div class="finding-body"><strong>补证/核查路径：</strong>${escHtml(x.external_query_path || x.current_gap)}</div>
      </div>`
    )
    .join("");

  if (downgradedItems.length) {
    lHtml += `<div class="subhead">口径39 自动降级 (${downgradedItems.length})</div>`;
    lHtml += downgradedItems
      .map(
        (x) => `
        <div class="finding-card downgraded">
          <div class="finding-top">
            <span class="finding-title"><span class="mono">${escHtml(x.clause_code)}</span> · ${escHtml(x.clause_text)}</span>
            <span class="badge badge-jade">降级不成立</span>
          </div>
          <div class="finding-body">${escHtml(x.trigger_facts)}</div>
        </div>`
      )
      .join("");
  }

  const lBody = document.getElementById("intakeLiabilityBody");
  lBody.innerHTML = lHtml;
  lBody.querySelectorAll("button[data-intake-override]").forEach((btn) => {
    btn.addEventListener("click", () => openOverrideModal(btn.dataset.intakeOverride));
  });
}

// ==================== HISTORY & API BOOTSTRAP ====================
async function refreshHistoryCases(selectedId = "") {
  try {
    const res = await fetch("/api/v1/cases?limit=30");
    if (!res.ok) return;
    const data = await res.json();
    const opts = [
      `<option value="">历史案例（已存 ${data.cases.length} 件）…</option>`,
      ...data.cases.map(
        (c) =>
          `<option value="${escHtml(c.case_id)}">${escHtml(c.case_id)} · 附件异常 ${c.non_compliant_att_count}/${c.attachment_count} · 有责 ${c.liable_count}</option>`
      ),
    ].join("");
    ["historyCaseSelect", "resultHistorySelect"].forEach((id) => {
      const sel = document.getElementById(id);
      if (sel) {
        sel.innerHTML = opts;
        if (selectedId) sel.value = selectedId;
      }
    });
  } catch (_) {}
}

async function loadHistoryCaseById(caseId) {
  if (!caseId) return;
  try {
    const res = await fetch(`/api/v1/cases/${encodeURIComponent(caseId)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    STATE.intakeResult = await res.json();
    STATE.intakeAttFilter = "ALL";
    STATE.intakeAuditTab = "audit";
    document.querySelectorAll("#attFilterTabs .audit-filter-pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.attfilter === "ALL");
    });
    renderIntakeResult();
    ["historyCaseSelect", "resultHistorySelect"].forEach((id) => {
      const sel = document.getElementById(id);
      if (sel) sel.value = caseId;
    });
    toast(`已加载历史稽核报告 ${caseId}`);
  } catch (err) {
    toast(`加载工单失败：${err.message}`);
  }
}

async function bootstrapLiveBackend() {
  if (window.location.protocol === "file:") return;
  try {
    const res = await fetch("/api/v1/rules/active", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const meta = await res.json();
    if (meta.ui_version && meta.ui_version !== UI_VERSION && !sessionStorage.getItem("reloaded_" + meta.ui_version)) {
      sessionStorage.setItem("reloaded_" + meta.ui_version, "1");
      window.location.reload();
      return;
    }
    STATE.apiOnline = true;
    await refreshHistoryCases();

    // 支持外部系统通过 /yzss/<case_id> 或 /yzss?case=<case_id> 直接打开指定工单
    const pathMatch = window.location.pathname.match(/^\/(?:yzss|bgpz)\/([^/?#]+)$/);
    const queryCase = new URLSearchParams(window.location.search).get("case");
    const targetCase = (pathMatch && decodeURIComponent(pathMatch[1])) || queryCase;
    if (targetCase) {
      await loadHistoryCaseById(targetCase);
    }
  } catch (_) {
    STATE.apiOnline = false;
  }
}

// ==================== OVERRIDE & LIABILITY MODALS ====================
let currentOverrideClause = null;
function openOverrideModal(clauseCode) {
  currentOverrideClause = clauseCode;
  document.getElementById("overrideTargetClause").textContent = clauseCode;
  document.getElementById("overrideReasonDetail").value = "";
  document.getElementById("overrideModal").classList.remove("hidden");
}
function closeOverrideModal() {
  document.getElementById("overrideModal").classList.add("hidden");
}
document.getElementById("closeOverrideModal").addEventListener("click", closeOverrideModal);
document.getElementById("cancelOverride").addEventListener("click", closeOverrideModal);
document.getElementById("confirmOverride").addEventListener("click", async () => {
  const detail = document.getElementById("overrideReasonDetail").value.trim();
  const reasonTag = document.getElementById("overrideReasonTag").value;
  if (!detail) {
    toast("请填写核实依据后再提交覆写留痕");
    return;
  }
  if (!STATE.intakeResult) return;
  try {
    const cid = STATE.intakeResult.case_id;
    const res = await fetch(`/api/v1/cases/${encodeURIComponent(cid)}/overrides`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_code: currentOverrideClause, reason_tag: reasonTag, reason_detail: detail }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const saved = await res.json();
    STATE.intakeResult.overrides = [saved, ...(STATE.intakeResult.overrides || [])];
    closeOverrideModal();
    renderLiabilityModalBody(STATE.intakeResult);
    toast(`条款 ${currentOverrideClause} 人工覆写已写入 SQLite`);
  } catch (err) {
    toast(`保存覆写失败：${err.message}`);
  }
});

document.getElementById("btnOpenLiabilityModal").addEventListener("click", () => {
  document.getElementById("liabilityModal").classList.remove("hidden");
});
document.getElementById("floatingAssistantBtn").addEventListener("click", () => {
  if (STATE.intakeResult) {
    document.getElementById("liabilityModal").classList.remove("hidden");
  } else {
    toast("请先上传工信部 Word 正文和附件压缩包，或选择历史案例");
  }
});
document.getElementById("closeAttDetailModal").addEventListener("click", () => {
  document.getElementById("attDetailModal").classList.add("hidden");
});
document.getElementById("attDetailModal").addEventListener("click", (e) => {
  if (e.target.id === "attDetailModal") document.getElementById("attDetailModal").classList.add("hidden");
});
document.getElementById("closeLiabilityModal").addEventListener("click", () => {
  document.getElementById("liabilityModal").classList.add("hidden");
});
document.getElementById("liabilityModal").addEventListener("click", (e) => {
  if (e.target.id === "liabilityModal") document.getElementById("liabilityModal").classList.add("hidden");
});

// ==================== AUDIO PREVIEW MODAL ====================
function openAudioPreviewModal(src, title, meta, transcript) {
  const modal = document.getElementById("audioPreviewModal");
  const player = document.getElementById("audioPreviewPlayer");
  const textEl = document.getElementById("audioPreviewText");
  document.getElementById("audioPreviewTitle").textContent = title || "语音凭证试听";
  document.getElementById("audioPreviewMeta").textContent = meta || "";
  player.src = src;
  if (transcript && transcript.trim()) {
    textEl.textContent = transcript;
    textEl.classList.remove("hidden");
  } else {
    textEl.classList.add("hidden");
  }
  modal.classList.remove("hidden");
}
function closeAudioPreviewModal() {
  const modal = document.getElementById("audioPreviewModal");
  const player = document.getElementById("audioPreviewPlayer");
  player.pause();
  player.src = "";
  modal.classList.add("hidden");
}
document.getElementById("closeAudioPreviewModal").addEventListener("click", closeAudioPreviewModal);
document.getElementById("audioPreviewModal").addEventListener("click", (e) => {
  if (e.target.id === "audioPreviewModal") closeAudioPreviewModal();
});

// ==================== INTAKE CONTROLS & LIVE SSE PROGRESS ====================
(function wireIntakeControls() {
  const rptInput = document.getElementById("inputReportFile");
  const arcInput = document.getElementById("inputArchiveFile");
  const rptZone = document.getElementById("reportDropzone");
  const arcZone = document.getElementById("archiveDropzone");

  document.getElementById("btnPickReport").addEventListener("click", () => rptInput.click());
  document.getElementById("btnPickArchive").addEventListener("click", () => arcInput.click());

  rptInput.addEventListener("change", () => {
    if (rptInput.files && rptInput.files[0]) {
      STATE.intakeReportFile = rptInput.files[0];
      renderStagedFiles();
      triggerUploadPreview();
    }
  });
  arcInput.addEventListener("change", () => {
    if (arcInput.files && arcInput.files[0]) {
      STATE.intakeArchiveFile = arcInput.files[0];
      renderStagedFiles();
      triggerUploadPreview();
    }
  });

  [
    [rptZone, (files) => { if (files[0]) { STATE.intakeReportFile = files[0]; renderStagedFiles(); triggerUploadPreview(); } }],
    [arcZone, (files) => { if (files[0]) { STATE.intakeArchiveFile = files[0]; renderStagedFiles(); triggerUploadPreview(); } }],
  ].forEach(([zone, onDrop]) => {
    zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("dragover"); });
    zone.addEventListener("dragleave", () => zone.classList.remove("dragover"));
    zone.addEventListener("drop", (e) => {
      e.preventDefault();
      zone.classList.remove("dragover");
      if (e.dataTransfer?.files?.length) onDrop(e.dataTransfer.files);
    });
  });

  ["historyCaseSelect", "resultHistorySelect"].forEach((id) => {
    const sel = document.getElementById(id);
    if (sel) {
      sel.addEventListener("change", (e) => {
        if (e.target.value) loadHistoryCaseById(e.target.value);
      });
    }
  });

  ["btnBackToUpload", "btnReturnUpload"].forEach((id) => {
    const btn = document.getElementById(id);
    if (btn) btn.addEventListener("click", () => showIntakeStep("upload"));
  });

  document.querySelectorAll("#auditResultTabs .audit-utab").forEach((btn) => {
    btn.addEventListener("click", () => switchAuditTab(btn.dataset.audittab));
  });

  document.querySelectorAll("#attFilterTabs .audit-filter-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      STATE.intakeAttFilter = btn.dataset.attfilter;
      document.querySelectorAll("#attFilterTabs .audit-filter-pill").forEach((b) => b.classList.toggle("active", b === btn));
      renderIntakeResult();
    });
  });

  let progressTimer = null;
  let progressStartMs = 0;

  document.getElementById("btnCloseProgressModal").addEventListener("click", () => {
    document.getElementById("intakeProgressModal").classList.add("hidden");
  });

  function updateProgressMilestones(stage) {
    const order = ["report", "parse", "audit", "done"];
    let activeKey = "report";
    if (["unpacking", "parsing_attachment", "parsed_attachment"].includes(stage)) activeKey = "parse";
    else if (["auditing_rules", "aggregated"].includes(stage)) activeKey = "audit";
    else if (["saving", "completed"].includes(stage)) activeKey = "done";
    const activeIdx = order.indexOf(activeKey);
    document.querySelectorAll("#progressMilestones .pm-pill").forEach((el) => {
      const idx = order.indexOf(el.dataset.pm);
      el.classList.toggle("done", idx < activeIdx || stage === "completed");
      el.classList.toggle("active", idx === activeIdx && stage !== "completed");
    });
  }

  function resetIntakeProgress(initialMsg) {
    const modal = document.getElementById("intakeProgressModal");
    const closeBtn = document.getElementById("btnCloseProgressModal");
    const spinner = document.getElementById("intakeProgressSpinner");
    const headline = document.getElementById("intakeProgressHeadline");
    const pctEl = document.getElementById("intakeProgressPct");
    const fill = document.getElementById("intakeProgressFill");
    const elapsedEl = document.getElementById("intakeProgressElapsed");
    const logEl = document.getElementById("intakeProgressLog");

    modal.classList.remove("hidden");
    closeBtn.classList.add("hidden");
    spinner.className = "progress-dot-pulse";
    headline.textContent = initialMsg || "正在上传文件…";
    pctEl.textContent = "1%";
    fill.style.width = "1%";
    elapsedEl.textContent = "0.0s";
    logEl.innerHTML = "";
    updateProgressMilestones("parse_report");

    clearInterval(progressTimer);
    progressStartMs = performance.now();
    progressTimer = setInterval(() => {
      const sec = ((performance.now() - progressStartMs) / 1000).toFixed(1);
      elapsedEl.textContent = `${sec}s`;
    }, 100);
    appendProgressLog(initialMsg || "正在上传文件…", "active");
  }

  function appendProgressLog(msg, state = "active") {
    const logEl = document.getElementById("intakeProgressLog");
    logEl.querySelectorAll(".progress-log-row.active").forEach((row) => {
      row.classList.remove("active");
      row.classList.add("done");
      const icon = row.querySelector(".progress-log-icon");
      if (icon) icon.textContent = "✓";
    });
    const sec = ((performance.now() - progressStartMs) / 1000).toFixed(1);
    const iconTxt = state === "done" ? "✓" : state === "err" ? "✕" : "▸";
    const row = document.createElement("div");
    row.className = `progress-log-row ${state}`;
    row.innerHTML = `<span class="progress-log-ts mono">${sec}s</span><span class="progress-log-icon">${iconTxt}</span><span>${escHtml(msg)}</span>`;
    logEl.appendChild(row);
    logEl.scrollTop = logEl.scrollHeight;
  }

  function finishIntakeProgress(msg, isError = false) {
    clearInterval(progressTimer);
    const modal = document.getElementById("intakeProgressModal");
    const closeBtn = document.getElementById("btnCloseProgressModal");
    const spinner = document.getElementById("intakeProgressSpinner");
    const headline = document.getElementById("intakeProgressHeadline");
    const pctEl = document.getElementById("intakeProgressPct");
    const fill = document.getElementById("intakeProgressFill");
    spinner.className = `progress-dot-pulse ${isError ? "err" : "done"}`;
    headline.textContent = msg;
    closeBtn.classList.remove("hidden");
    if (!isError) {
      pctEl.textContent = "100%";
      fill.style.width = "100%";
      setTimeout(() => modal.classList.add("hidden"), 650);
    }
    appendProgressLog(msg, isError ? "err" : "done");
  }

  async function consumeUploadSseStream(url, fd) {
    const res = await fetch(url, { method: "POST", body: fd });
    if (!res.ok) {
      const errBody = await res.json().catch(() => ({}));
      throw new Error(errBody.detail || `HTTP ${res.status}`);
    }
    if (!res.body || !res.body.getReader) {
      throw new Error("当前浏览器不支持流式进度读取");
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let finalResult = null;
    let streamError = null;

    const handleFrame = (rawFrame) => {
      const lines = rawFrame.split(/\r?\n/);
      let evtName = "message";
      const dataLines = [];
      for (const ln of lines) {
        if (ln.startsWith("event:")) evtName = ln.slice(6).trim();
        else if (ln.startsWith("data:")) dataLines.push(ln.slice(5).trim());
      }
      if (!dataLines.length) return;
      const payload = JSON.parse(dataLines.join("\n"));

      if (evtName === "progress") {
        const pct = Math.min(Math.max(Number(payload.progress ?? 0), 1), 99);
        updateProgressMilestones(payload.stage || "");
        document.getElementById("intakeProgressHeadline").textContent = payload.message || "处理中…";
        document.getElementById("intakeProgressPct").textContent = `${pct}%`;
        document.getElementById("intakeProgressFill").style.width = `${pct}%`;
        appendProgressLog(payload.message || payload.stage, payload.stage === "parsed_attachment" ? "done" : "active");
      } else if (evtName === "completed") {
        updateProgressMilestones("completed");
        finalResult = payload.result;
        finishIntakeProgress(payload.message || "全部解析与聚合稽核完成，正在展示结果页…", false);
      } else if (evtName === "error") {
        streamError = new Error(payload.message || "解析失败");
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (value) {
        buffer += decoder.decode(value, { stream: true });
        let sepIdx;
        while ((sepIdx = buffer.indexOf("\n\n")) !== -1) {
          const frame = buffer.slice(0, sepIdx).trim();
          buffer = buffer.slice(sepIdx + 2);
          if (frame) handleFrame(frame);
        }
      }
      if (done) {
        const tail = buffer.trim();
        if (tail) handleFrame(tail);
        break;
      }
    }

    if (streamError) throw streamError;
    if (!finalResult) throw new Error("未收到完整判责结果");
    return finalResult;
  }

  async function runParseAction() {
    if (!STATE.apiOnline) {
      toast("请通过 FastAPI 服务端口访问以启用真实文件解析");
      return;
    }
    if (!STATE.intakeReportFile) {
      toast("请先选择 1 份工信部 Word 申诉文档");
      return;
    }
    if (!STATE.intakeArchiveFile) {
      toast("请先选择 1 份全部附件压缩包（ZIP/RAR/7Z）");
      return;
    }
    const btn = document.getElementById("btnSubmitUpload");
    const origBtnHtml = btn.innerHTML;
    btn.disabled = true;
    btn.textContent = "解析中…";

    resetIntakeProgress(`正在启动「${STATE.intakeReportFile.name} + ${STATE.intakeArchiveFile.name}」实时解析…`);

    try {
      const manualCid = (document.getElementById("inputCaseIdInline")?.value || "").trim();
      const fd = new FormData();
      fd.append("case_id", manualCid || STATE.detectedCaseId || "");
      fd.append("audit_mode", STATE.auditMode);

      let endpoint = "/api/v1/cases/upload-and-audit-stream";
      if (STATE.intakePreview && STATE.intakePreview.preview_id && STATE.intakePreview.report) {
        endpoint = "/api/v1/cases/parse-preview-stream";
        fd.append("preview_id", STATE.intakePreview.preview_id);
      } else {
        fd.append("report_file", STATE.intakeReportFile);
        fd.append("evidence_archive", STATE.intakeArchiveFile);
      }

      STATE.intakeResult = await consumeUploadSseStream(endpoint, fd);
      STATE.intakeAttFilter = "ALL";
      STATE.intakeAuditTab = "audit";
      document.querySelectorAll("#attFilterTabs .audit-filter-pill").forEach((b) => {
        b.classList.toggle("active", b.dataset.attfilter === "ALL");
      });
      renderIntakeResult();
      await refreshHistoryCases(STATE.intakeResult.case_id);
      const aggSum = ensureAggregatedModel(STATE.intakeResult);
      toast(`AI稽核完成（${aggSum.conclusion_label}）：发现 ${aggSum.core_issue_count} 项核心问题`);
    } catch (err) {
      finishIntakeProgress(`上传解析失败：${err.message}`, true);
      toast(`上传解析失败：${err.message}`);
    } finally {
      btn.disabled = false;
      btn.innerHTML = origBtnHtml;
    }
  }

  document.getElementById("btnSubmitUpload").addEventListener("click", runParseAction);

  document.getElementById("btnRunDemoUpload").addEventListener("click", async () => {
    if (!STATE.apiOnline) {
      toast("请通过 FastAPI 服务端口访问");
      return;
    }
    const btn = document.getElementById("btnRunDemoUpload");
    btn.disabled = true;
    btn.textContent = "正在生成示例 Word+ZIP 并实测…";
    try {
      const res = await fetch("/api/v1/cases/demo-upload", { method: "POST" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      STATE.intakeResult = await res.json();
      STATE.intakeAttFilter = "ALL";
      STATE.intakeAuditTab = "audit";
      document.querySelectorAll("#attFilterTabs .audit-filter-pill").forEach((b) => {
        b.classList.toggle("active", b.dataset.attfilter === "ALL");
      });
      renderIntakeResult();
      await refreshHistoryCases(STATE.intakeResult.case_id);
      toast(`示例 Word + 凭证ZIP 聚合稽核完成（${STATE.intakeResult.case_id}）`);
    } catch (err) {
      toast(`示例实测失败：${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = "一键生成示例 Word+ZIP 实测";
    }
  });
})();

// ==================== IN-PAGE IMAGE LIGHTBOX (ZOOM + PAN, ZERO DOWNLOAD) ====================
const LB = { scale: 1, tx: 0, ty: 0, dragging: false, startX: 0, startY: 0, fitScale: 1 };

function applyLightboxTransform() {
  const img = document.getElementById("lightboxImg");
  img.style.transform = `translate(${LB.tx}px, ${LB.ty}px) scale(${LB.scale})`;
  document.getElementById("lbZoomLabel").textContent = `${Math.round(LB.scale * 100)}%`;
}

function fitLightboxImage() {
  const stage = document.getElementById("lightboxStage");
  const img = document.getElementById("lightboxImg");
  if (!img.naturalWidth || !img.naturalHeight) return;
  const padW = Math.max(stage.clientWidth - 48, 200);
  const padH = Math.max(stage.clientHeight - 48, 200);
  LB.fitScale = Math.min(padW / img.naturalWidth, padH / img.naturalHeight, 1);
  LB.scale = LB.fitScale;
  LB.tx = 0;
  LB.ty = 0;
  applyLightboxTransform();
}

function openImageLightbox(src, title, meta) {
  const modal = document.getElementById("imageLightboxModal");
  const img = document.getElementById("lightboxImg");
  document.getElementById("lightboxTitle").textContent = title || "原图预览";
  document.getElementById("lightboxMeta").textContent = meta || "";
  LB.scale = 1;
  LB.tx = 0;
  LB.ty = 0;
  modal.classList.remove("hidden");
  img.onload = () => fitLightboxImage();
  img.src = src;
  if (img.complete && img.naturalWidth) fitLightboxImage();
}

function closeImageLightbox() {
  document.getElementById("imageLightboxModal").classList.add("hidden");
  document.getElementById("lightboxImg").src = "";
}

(function wireImageLightbox() {
  const modal = document.getElementById("imageLightboxModal");
  const stage = document.getElementById("lightboxStage");
  const img = document.getElementById("lightboxImg");

  document.getElementById("lbClose").addEventListener("click", closeImageLightbox);
  document.getElementById("lbFit").addEventListener("click", fitLightboxImage);
  document.getElementById("lbActual").addEventListener("click", () => {
    LB.scale = 1;
    LB.tx = 0;
    LB.ty = 0;
    applyLightboxTransform();
  });
  document.getElementById("lbZoomIn").addEventListener("click", () => {
    LB.scale = Math.min(LB.scale * 1.25, 6);
    applyLightboxTransform();
  });
  document.getElementById("lbZoomOut").addEventListener("click", () => {
    LB.scale = Math.max(LB.scale / 1.25, 0.2);
    applyLightboxTransform();
  });

  stage.addEventListener("wheel", (e) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    LB.scale = Math.min(Math.max(LB.scale * factor, 0.2), 6);
    applyLightboxTransform();
  }, { passive: false });

  stage.addEventListener("mousedown", (e) => {
    if (e.target === stage) {
      closeImageLightbox();
      return;
    }
    LB.dragging = true;
    LB.startX = e.clientX - LB.tx;
    LB.startY = e.clientY - LB.ty;
    stage.classList.add("dragging");
  });
  window.addEventListener("mousemove", (e) => {
    if (!LB.dragging) return;
    LB.tx = e.clientX - LB.startX;
    LB.ty = e.clientY - LB.startY;
    applyLightboxTransform();
  });
  window.addEventListener("mouseup", () => {
    LB.dragging = false;
    stage.classList.remove("dragging");
  });
  img.addEventListener("dblclick", () => {
    if (Math.abs(LB.scale - 1) < 0.05) {
      fitLightboxImage();
    } else {
      LB.scale = 1;
      LB.tx = 0;
      LB.ty = 0;
      applyLightboxTransform();
    }
  });
  window.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!modal.classList.contains("hidden")) closeImageLightbox();
    else if (!document.getElementById("audioPreviewModal").classList.contains("hidden")) closeAudioPreviewModal();
    else if (!document.getElementById("attDetailModal").classList.contains("hidden")) document.getElementById("attDetailModal").classList.add("hidden");
    else if (!document.getElementById("overrideModal").classList.contains("hidden")) closeOverrideModal();
    else if (!document.getElementById("liabilityModal").classList.contains("hidden")) document.getElementById("liabilityModal").classList.add("hidden");
  });
})();

// ==================== v2.3 定责与转办报告初稿工作台 ====================
async function syncDraftCaseOptions() {
  const sel = document.getElementById("draftCaseSelect");
  if (!sel) return;
  try {
    const resp = await fetch("/api/v1/cases?limit=40");
    if (!resp.ok) return;
    const data = await resp.json();
    const cases = data.cases || [];
    const preferredId = STATE.intakeResult?.case_id || sel.value || (cases[0]?.case_id || "");
    sel.innerHTML = `<option value="">选择已解析工单（共 ${cases.length} 件）…</option>` + cases
      .map((c) => `<option value="${escHtml(c.case_id)}">${escHtml(c.case_id)} · ${escHtml((c.title || "").slice(0, 26))}</option>`)
      .join("");
    if (preferredId && cases.some((c) => c.case_id === preferredId)) {
      sel.value = preferredId;
    }
  } catch {
    // ignore offline
  }
}

function renderReportDraft(draft) {
  STATE.currentDraft = draft;
  document.getElementById("draftEmptyState").classList.add("hidden");
  document.getElementById("draftWorkspace").classList.remove("hidden");

  const val = draft.validation || {};
  const tracePct = Math.round((val.traceability_rate ?? 1) * 100);
  const diffPct = Math.round((draft.edit_diff_ratio ?? 0) * 100);
  const statusMap = {
    AI_DRAFT_PENDING_HUMAN_REVIEW: "AI 初稿（待经办人核实）",
    HANDLER_EDITED: `经办人已编辑（${draft.handler_name || "一线经办人"}）`,
    INTERNAL_APPROVED: `已内部审核确认（${draft.reviewer_name || "审核人"} · 仅限手工报送）`,
  };

  document.getElementById("draftGuardrailStrip").innerHTML = `
    <span class="draft-metric-chip ${val.traceability_rate >= 1 ? "ok" : "warn"}">原件可回溯率 ${tracePct}%</span>
    <span class="draft-metric-chip ${val.privacy_passed ? "ok" : "warn"}">${val.privacy_passed ? "隐私脱敏 0 漏检" : "脱敏待修正"}</span>
    <span class="draft-metric-chip ${val.tariff_code_missing_detected ? "warn" : "ok"}">${val.tariff_code_missing_detected ? "资费编码缺失提醒" : "已检出方案编码"}</span>
    <span class="draft-metric-chip">经办人修改量 ${diffPct}%（目标 ≤20%）</span>
    <span class="draft-metric-chip">生成耗时 ${draft.generation_ms ?? 0} ms</span>
    <span class="draft-metric-chip">${escHtml(draft.province_code)} / ${escHtml(draft.source_channel)}</span>
  `;

  const fw = draft.four_way_separation || {};
  document.getElementById("draftFourWayGrid").innerHTML = `
    <div class="draft-fw-card"><small>① 客户是否认可</small><strong>${escHtml(fw.customer_acceptance_status || "-")}</strong><p>${escHtml(fw.customer_acceptance_note || "")}</p></div>
    <div class="draft-fw-card"><small>② 申诉是否有效</small><strong>以监管方认定为准</strong><p>${escHtml(fw.appeal_validity_statement || "")}</p></div>
    <div class="draft-fw-card"><small>③ 建议提交报告</small><strong>${fw.recommended_report_type === "TRANSFER" ? "转办报告" : "定责报告"}</strong><p>${escHtml(fw.recommended_report_reason || "")}</p></div>
    <div class="draft-fw-card"><small>④ 企业有责预判</small><strong>${escHtml(fw.liability_preliminary_view || "-")}</strong><p>${escHtml(fw.liability_preliminary_note || "")}</p></div>
  `;

  const ts = draft.three_stage_resolution || {};
  document.getElementById("draftThreeStageGrid").innerHTML = `
    <div class="draft-ts-box"><strong>1. 方案提出</strong><p>${escHtml(ts.proposal_offered || "")}</p></div>
    <div class="draft-ts-box"><strong>2. 客户认可情况</strong><p>${escHtml(ts.customer_acceptance || "")}</p></div>
    <div class="draft-ts-box"><strong>3. 业务或退费实际执行</strong><p>${escHtml(ts.actual_execution || "")}</p></div>
  `;

  document.getElementById("draftTraceBadge").textContent = `原件回溯 ${tracePct}%`;
  const dps = draft.dispute_points || [];
  document.getElementById("draftDisputeList").innerHTML = dps
    .map((dp) => {
      const citesHtml = (dp.evidence_citations || []).length
        ? `<ul class="draft-cite-list">${dp.evidence_citations
            .map((c) => `<li><strong>附件${c.attachment_index}</strong>《${escHtml(c.filename)}》(${escHtml(c.location_hint)})：${escHtml(c.excerpt)}</li>`)
            .join("")}</ul>`
        : `<div class="draft-dispute-body" style="color:#dc2626">无匹配原件，请经办人补证后再定稿。</div>`;
      return `
        <div class="draft-dispute-item">
          <div class="draft-dispute-title">争议点 ${dp.point_no}：${escHtml(dp.dispute_summary)}</div>
          <div class="draft-dispute-body">${escHtml(dp.factual_finding)}</div>
          ${citesHtml}
        </div>`;
    })
    .join("");

  const miss = draft.missing_evidence_list || [];
  document.getElementById("draftMissingList").innerHTML = miss.length
    ? miss
        .map(
          (m) => `
          <div class="draft-missing-item">
            <div style="margin-bottom:4px">
              <span class="draft-cat-badge ${m.category === "UNCONNECTED_DATA" ? "unconnected" : ""}">${escHtml(m.category_label)}</span>
              <strong>${escHtml(m.item_name)}</strong>
            </div>
            <div class="draft-dispute-body" style="margin-bottom:3px">${escHtml(m.reason)}</div>
            <div style="font-size:12px;color:#1d4ed8">补证建议：${escHtml(m.action_hint)}</div>
          </div>`
        )
        .join("")
    : `<div class="draft-dispute-body">未检出显著证据缺口，请结合原件做最终复核。</div>`;

  document.getElementById("draftEditorTitle").textContent = draft.title || "可编辑报告初稿正文";
  document.getElementById("draftStatusLine").textContent = `状态：${statusMap[draft.review_status] || draft.review_status} ｜ 草稿号：${draft.draft_id}`;
  document.getElementById("draftMarkdownEditor").value = draft.edited_markdown || draft.draft_markdown || "";
}

async function triggerGenerateReportDraft(caseIdOverride) {
  const sel = document.getElementById("draftCaseSelect");
  const cid = (caseIdOverride || sel?.value || STATE.intakeResult?.case_id || "").trim();
  if (!cid) {
    toast("请先选择或上传解析一份工单");
    return;
  }
  const btn = document.getElementById("btnGenerateDraft");
  if (btn) btn.disabled = true;
  try {
    const resp = await fetch(`/api/v1/cases/${encodeURIComponent(cid)}/drafts/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ report_type: STATE.draftType, source_channel: "MIIT" }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "初稿生成失败");
    renderReportDraft(data);
    toast(`已生成${data.report_type_label}（原件回溯 ${Math.round((data.validation?.traceability_rate ?? 1) * 100)}%）`);
  } catch (err) {
    toast(err.message || "初稿生成失败");
  } finally {
    if (btn) btn.disabled = false;
  }
}

(function wireDraftStudio() {
  document.querySelectorAll(".draft-type-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      STATE.draftType = btn.dataset.drafttype;
      document.querySelectorAll(".draft-type-btn").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  document.getElementById("btnDraftBackAudit")?.addEventListener("click", () => {
    switchMainView("ai-audit");
  });

  document.getElementById("btnGenerateDraft")?.addEventListener("click", () => {
    triggerGenerateReportDraft();
  });

  document.getElementById("btnJumpToDraftFromModal")?.addEventListener("click", async () => {
    document.getElementById("liabilityModal")?.classList.add("hidden");
    switchMainView("auto-report");
    await syncDraftCaseOptions();
    if (STATE.intakeResult?.case_id) {
      await triggerGenerateReportDraft(STATE.intakeResult.case_id);
    }
  });

  document.getElementById("btnSaveDraftEdit")?.addEventListener("click", async () => {
    if (!STATE.currentDraft) return;
    const edited = document.getElementById("draftMarkdownEditor").value;
    const handler = document.getElementById("draftOperatorInput").value.trim() || "一线经办人";
    const resp = await fetch(`/api/v1/drafts/${encodeURIComponent(STATE.currentDraft.draft_id)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ edited_markdown: edited, handler_name: handler }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      toast(data.detail || "保存失败");
      return;
    }
    renderReportDraft(data);
    toast(`已保存修改（实质性修改量 ${Math.round((data.edit_diff_ratio || 0) * 100)}%）`);
  });

  document.getElementById("btnApproveDraft")?.addEventListener("click", async () => {
    if (!STATE.currentDraft) return;
    const reviewer = document.getElementById("draftOperatorInput").value.trim();
    const note = document.getElementById("draftReviewNoteInput").value.trim();
    if (!reviewer) {
      toast("请先填写内部审核人姓名");
      return;
    }
    const resp = await fetch(`/api/v1/drafts/${encodeURIComponent(STATE.currentDraft.draft_id)}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reviewer_name: reviewer, review_note: note }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      toast(data.detail || "内部审核确认失败");
      return;
    }
    renderReportDraft(data);
    toast("已完成内部人工审核确认（请导出 Word 后手工报送）");
  });

  document.getElementById("btnExportDraftDocx")?.addEventListener("click", () => {
    if (!STATE.currentDraft) return;
    window.location.href = `/api/v1/drafts/${encodeURIComponent(STATE.currentDraft.draft_id)}/export.docx`;
  });
})();

// ==================== v2.4 前置无效举证复核工作台 ====================
async function syncPrecheckOptions() {
  const caseSel = document.getElementById("precheckCaseSelect");
  const provSel = document.getElementById("precheckProvinceSelect");
  try {
    const [cResp, pResp] = await Promise.all([fetch("/api/v1/cases?limit=40"), fetch("/api/v1/provinces")]);
    if (cResp.ok && caseSel) {
      const cData = await cResp.json();
      const cases = cData.cases || [];
      const pref = STATE.intakeResult?.case_id || caseSel.value || (cases[0]?.case_id || "");
      caseSel.innerHTML = `<option value="">选择已解析工单（共 ${cases.length} 件）…</option>` + cases
        .map((c) => `<option value="${escHtml(c.case_id)}">${escHtml(c.case_id)} · ${escHtml((c.title || "").slice(0, 24))}</option>`)
        .join("");
      if (pref && cases.some((c) => c.case_id === pref)) caseSel.value = pref;
    }
    if (pResp.ok && provSel) {
      const pData = await pResp.json();
      const provs = pData.provinces || [];
      if (provs.length) {
        const cur = provSel.value || "SD";
        provSel.innerHTML = provs
          .map((p) => `<option value="${escHtml(p.province_code)}">${escHtml(p.province_label)} (${escHtml(p.province_code)} · ${p.audit_rules_enabled}规则)</option>`)
          .join("");
        if (provs.some((p) => p.province_code === cur)) provSel.value = cur;
      }
    }
  } catch {
    // ignore offline
  }
}

(function wireFrontPrecheckStudio() {
  document.getElementById("btnPrecheckBackAudit")?.addEventListener("click", () => {
    switchMainView("ai-audit");
  });

  document.querySelectorAll('#precheckClaimRadios input[name="invalidClaimType"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      document.querySelectorAll("#precheckClaimRadios .precheck-radio-card").forEach((card) => {
        card.classList.toggle("active", card.contains(radio));
      });
    });
  });

  document.getElementById("btnRunInvalidPrecheck")?.addEventListener("click", async () => {
    const cid = (document.getElementById("precheckCaseSelect")?.value || STATE.intakeResult?.case_id || "").trim();
    if (!cid) {
      toast("请先选择或上传解析一份工单");
      return;
    }
    const prov = document.getElementById("precheckProvinceSelect")?.value || "SD";
    const claimType = document.querySelector('#precheckClaimRadios input[name="invalidClaimType"]:checked')?.value || "INVALID_NO_PRIOR_COMPLAINT";
    const sixElements = {
      phone_number: document.getElementById("sePhone")?.value || "",
      complaint_date: document.getElementById("seDate")?.value || "",
      business_involved: document.getElementById("seBiz")?.value || "",
      complainant_name: document.getElementById("seName")?.value || "",
      appeal_request: document.getElementById("seRequest")?.value || "",
      claim_reason_note: document.getElementById("seReason")?.value || "",
    };
    try {
      const resp = await fetch(`/api/v1/cases/${encodeURIComponent(cid)}/precheck/invalid-appeal`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          claim_type: claimType,
          province_code: prov,
          source_channel: "MIIT",
          six_elements: sixElements,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "复核失败");

      document.getElementById("precheckEmptyCard").classList.add("hidden");
      document.getElementById("precheckResultPanel").classList.remove("hidden");

      const advBox = document.getElementById("precheckAdvisoryBox");
      advBox.className = "precheck-advisory-box " + (
        data.advisory === "SUGGEST_SUBMIT_INVALID_PROOF"
          ? "ok"
          : data.advisory === "SUGGEST_REJECT_INVALID_CLAIM_USE_NORMAL_REPORT"
          ? "err"
          : "warn"
      );
      advBox.textContent = `辅助建议：${data.advisory_label}`;
      document.getElementById("precheckStatsBadge").textContent = `${data.province_code} · 通过 ${data.passed_count} / 异常 ${data.fail_count} / 待核 ${data.pending_count}`;
      document.getElementById("precheckBoundaryNote").textContent = data.regulatory_boundary_notice || "";

      document.getElementById("precheckChecksList").innerHTML = (data.checks || [])
        .map((c) => {
          const pill = c.status === "PASS" ? statusPillHtml("PASS") : c.status === "FAIL" ? statusPillHtml("FAIL") : statusPillHtml("PENDING");
          return `
            <div class="draft-missing-item">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px">
                <strong>${escHtml(c.title)}</strong>
                ${pill}
              </div>
              <div class="draft-dispute-body" style="margin-bottom:3px">${escHtml(c.detail)}</div>
              ${c.action_hint ? `<div style="font-size:12px;color:#1d4ed8">建议动作：${escHtml(c.action_hint)}</div>` : ""}
            </div>`;
        })
        .join("");

      const notes = data.expert_escalation_notes || [];
      document.getElementById("precheckExpertNotes").innerHTML = notes.length
        ? `<div class="draft-redline-banner" style="margin-top:10px;margin-bottom:0">${notes.map((n) => escHtml(n)).join("<br/>")}</div>`
        : "";
      toast("前置无效举证复核完成");
    } catch (err) {
      toast(err.message || "复核失败");
    }
  });
})();

// ==================== v2.5 智检中心·本机离线听审工作台 ====================
(function wireOfflineAudioStudio() {
  let stagedAudioFile = null;

  document.getElementById("btnAudioBackAudit")?.addEventListener("click", () => {
    switchMainView("ai-audit");
  });

  const fileInput = document.getElementById("inputOfflineAudioFile");
  document.getElementById("btnPickOfflineAudio")?.addEventListener("click", () => fileInput?.click());
  fileInput?.addEventListener("change", () => {
    stagedAudioFile = fileInput.files?.[0] || null;
    const chip = document.getElementById("offlineAudioFileChip");
    if (chip && stagedAudioFile) {
      chip.textContent = `✓ ${stagedAudioFile.name} (${fmtSize(stagedAudioFile.size)})`;
      chip.classList.remove("hidden");
    }
  });

  document.getElementById("btnFillSampleAudioTurns")?.addEventListener("click", () => {
    const sample = [
      { start_ms: 0, end_ms: 4800, channel_index: 0, asr_confidence: 0.96, text: "您好，中国移动10086回访，关于您反映的59元套餐更改后扣费问题给您说明一下。" },
      { start_ms: 5100, end_ms: 11200, channel_index: 1, asr_confidence: 0.94, text: "我当时明确说了不需要办那个领手机活动，要求取消并退费。" },
      { start_ms: 11500, end_ms: 16800, channel_index: 0, asr_confidence: 0.95, text: "这边帮您核实之前同事说错了，之前说不会违约，我们24小时内给您申请减免并回电跟进。" },
      { start_ms: 17100, end_ms: 20500, channel_index: 1, asr_confidence: 0.58, text: "（信号模糊听不清）……行不行……" },
      { start_ms: 20900, end_ms: 25600, channel_index: 1, asr_confidence: 0.93, text: "我不认可只减免一半，必须把多扣的费用全部退回，不然我继续投诉。" },
    ];
    const ta = document.getElementById("inputOfflineTurnsJson");
    if (ta) ta.value = JSON.stringify(sample, null, 2);
    toast("已填入离线双角色回访样例（含 1 条低置信度听不清话段）");
  });

  document.getElementById("btnRunOfflineAudio")?.addEventListener("click", async () => {
    const turnsText = document.getElementById("inputOfflineTurnsJson")?.value?.trim() || "";
    if (!stagedAudioFile && !turnsText) {
      toast("请先选择本地录音文件或填入离线转写话轮");
      return;
    }
    const fd = new FormData();
    if (stagedAudioFile) fd.append("audio_file", stagedAudioFile);
    if (turnsText) fd.append("transcript_turns_json", turnsText);
    try {
      const resp = await fetch("/api/v1/audio/offline-audit", { method: "POST", body: fd });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "离线听审失败");

      document.getElementById("audioEmptyCard").classList.add("hidden");
      document.getElementById("audioResultPanel").classList.remove("hidden");

      const ap = data.acoustic_profile || {};
      document.getElementById("audioMetricsStrip").innerHTML = `
        <span class="draft-metric-chip ok">100% 本机离线运行</span>
        <span class="draft-metric-chip ${ap.is_usable ? "ok" : "warn"}">声学态：${escHtml(ap.condition || "-")}</span>
        <span class="draft-metric-chip">分离模式：${escHtml(data.speaker_separation_mode || "-")}</span>
        <span class="draft-metric-chip">坐席 ${data.agent_turn_count} 段 / 客户 ${data.customer_turn_count} 段</span>
        <span class="draft-metric-chip ${data.unverified_low_confidence_count > 0 ? "warn" : "ok"}">低置信拦截 ${data.unverified_low_confidence_count} 段</span>
        ${data.realtime_speedup > 0 ? `<span class="draft-metric-chip ok">纯CPU实时速 ${data.realtime_speedup}x</span>` : ""}
      `;

      const fe = data.four_elements || {};
      document.getElementById("audioFourElementsGrid").innerHTML = `
        <div class="draft-ts-box"><strong>① 客户诉求</strong><p>${escHtml(fe.customer_appeal || "")}</p></div>
        <div class="draft-ts-box"><strong>② 处理人员回应</strong><p>${escHtml(fe.agent_response || "")}</p></div>
        <div class="draft-ts-box"><strong>③ 剩下的不满点</strong><p>${escHtml(fe.remaining_dissatisfaction || "")}</p></div>
        <div class="draft-ts-box"><strong>④ 待跟进事项</strong><p>${escHtml(fe.follow_up_items || "")}</p></div>
      `;

      const alerts = data.liability_risk_alerts || [];
      document.getElementById("audioAlertsBox").innerHTML = alerts.length
        ? alerts
            .map(
              (a) => `
              <div class="draft-missing-item">
                <div style="margin-bottom:4px">
                  <span class="draft-cat-badge">${a.speaker_role === "AGENT" ? "坐席风险" : "客户反证"}</span>
                  <strong>${escHtml((a.flags || []).join(" / "))}</strong>
                  <span class="mono" style="font-size:11.5px;color:#64748b;margin-left:6px">[${a.start_ms}ms~${a.end_ms}ms]</span>
                </div>
                <div class="draft-dispute-body" style="margin-bottom:2px">原话：「${escHtml(a.quote)}」</div>
                <div style="font-size:12px;color:#b45309">${escHtml(a.impact)}</div>
              </div>`
            )
            .join("")
        : `<div class="draft-dispute-body">未检出高危不当承诺或明确拒绝办理原话。</div>`;

      const turns = data.turns || [];
      document.getElementById("audioTimelineBox").innerHTML = turns.length
        ? turns
            .map((t) => {
              const roleCls = t.speaker_role === "AGENT" ? "agent" : "customer";
              const roleTxt = t.speaker_role === "AGENT" ? "坐席" : "客户";
              const verTag = t.is_verified_verbatim ? `置信度 ${Math.round(t.asr_confidence * 100)}%` : `⚠️ 低置信(${Math.round(t.asr_confidence * 100)}%) 禁作已核实原话`;
              return `
                <div class="audio-turn-row ${t.is_verified_verbatim ? "" : "unverified"}">
                  <span class="audio-role-badge ${roleCls}">${roleTxt}</span>
                  <div>
                    <div class="audio-time-tag mono">[${t.start_ms}ms ~ ${t.end_ms}ms] ｜ ${verTag}</div>
                    <div class="draft-dispute-body" style="margin:0">${escHtml(t.text)}</div>
                  </div>
                </div>`;
            })
            .join("")
        : `<div class="draft-dispute-body">${escHtml(ap.diagnostic_note || "无可用转写话轮")}</div>`;

      toast("本机离线听审完成");
    } catch (err) {
      toast(err.message || "离线听审失败");
    }
  });
})();

// ==================== v3.0 投理助手·总部80践诺5日独立闭环工作台 ====================
(function wireHq80Studio() {
  let currentHq80 = null;

  document.getElementById("btnHq80BackAudit")?.addEventListener("click", () => {
    switchMainView("ai-audit");
  });

  function renderHq80Bundle(data) {
    currentHq80 = data;
    document.getElementById("hq80EmptyCard").classList.add("hidden");
    document.getElementById("hq80ResultPanel").classList.remove("hidden");
    document.getElementById("hq80ChecksCard").classList.remove("hidden");

    const slaCls = data.sla_status === "ON_TRACK" ? "ok" : "warn";
    document.getElementById("hq80MetricsStrip").innerHTML = `
      <span class="draft-metric-chip ${slaCls}">5日截止：${escHtml(data.deadline_date)}（剩余 ${data.days_remaining} 天 · ${escHtml(data.sla_status)}）</span>
      <span class="draft-metric-chip ok">已隔离工信部六要素</span>
      <span class="draft-metric-chip ok">无论满意均须5日反馈</span>
      <span class="draft-metric-chip">${escHtml(data.origin_type_label)}</span>
      <span class="draft-metric-chip">修改量 ${Math.round((data.edit_diff_ratio || 0) * 100)}%</span>
    `;

    document.getElementById("hq80ChecksList").innerHTML = (data.checks || [])
      .map((c) => {
        const pill = c.status === "PASS" ? statusPillHtml("PASS") : c.status === "FAIL" ? statusPillHtml("FAIL") : statusPillHtml("PENDING");
        return `
          <div class="draft-missing-item">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px">
              <strong>${escHtml(c.title)}</strong>
              ${pill}
            </div>
            <div class="draft-dispute-body" style="margin-bottom:2px">${escHtml(c.detail)}</div>
            ${c.action_hint ? `<div style="font-size:12px;color:#1d4ed8">建议：${escHtml(c.action_hint)}</div>` : ""}
          </div>`;
      })
      .join("");

    document.getElementById("hq80EditorTitle").textContent = data.title || "总部80践诺5日反馈初稿";
    document.getElementById("hq80StatusLine").textContent = `状态：${data.review_status} ｜ 工单号：${data.ticket_id} ｜ 关联承诺：${(data.pledge_clauses_matched || []).join("、")}`;
    document.getElementById("hq80MarkdownEditor").value = data.edited_markdown || data.draft_markdown || "";
  }

  document.getElementById("btnFillHq80Sample")?.addEventListener("click", () => {
    const d = new Date();
    d.setDate(d.getDate() - 4); // 模拟已过 4 天，临近 5 日截止预警
    document.getElementById("hq80DispatchDate").value = d.toISOString().slice(0, 10);
    document.getElementById("hq80OriginType").value = "WITH_10086_HISTORY";
    document.getElementById("hq80Satisfaction").value = "SATISFIED";
    document.getElementById("hq80Complaint").value = "用户反映此前10086承诺48小时内取消59元套餐附加活动并退费，但超期未回电仍扣费。";
    document.getElementById("hq80Prior10086").value = "前期10086工单20261229001曾答复帮用户申请减免，但承诺未兑现且未按时回电。";
    document.getElementById("hq80Evidence").value = "已核查CRM订购日志与前期10086通话录音，确认前期坐席未及时跟进。";
    document.getElementById("hq80Proposal").value = "提出全额退还争议月费59元并立即取消附加活动方案";
    document.getElementById("hq80Execution").value = "";
    toast("已填入临期总部80工单样例（含10086前期未兑现风险 + 客户满意仍须5日反馈提醒）");
  });

  document.getElementById("btnRunHq80Draft")?.addEventListener("click", async () => {
    const dispatchDate = document.getElementById("hq80DispatchDate")?.value || "";
    const complaint = document.getElementById("hq80Complaint")?.value?.trim() || "";
    if (!dispatchDate || !complaint) {
      toast("请填写派单日期与客户反映核心问题");
      return;
    }
    try {
      const resp = await fetch("/api/v1/hq80/tickets/evaluate-and-draft", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          province_code: document.getElementById("hq80ProvinceSelect")?.value || "SD",
          origin_type: document.getElementById("hq80OriginType")?.value || "WITH_10086_HISTORY",
          dispatch_date: dispatchDate,
          customer_satisfaction: document.getElementById("hq80Satisfaction")?.value || "UNKNOWN",
          ticket_id: document.getElementById("hq80TicketId")?.value || "",
          customer_complaint: complaint,
          prior_10086_record: document.getElementById("hq80Prior10086")?.value || "",
          evidence_summary: document.getElementById("hq80Evidence")?.value || "",
          proposal_offered: document.getElementById("hq80Proposal")?.value || "",
          actual_execution: document.getElementById("hq80Execution")?.value || "",
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "生成失败");
      renderHq80Bundle(data);
      toast("已生成总部80践诺5日反馈初稿");
    } catch (err) {
      toast(err.message || "生成失败");
    }
  });

  document.getElementById("btnSaveHq80Edit")?.addEventListener("click", async () => {
    if (!currentHq80) return;
    const edited = document.getElementById("hq80MarkdownEditor").value;
    const handler = document.getElementById("hq80OperatorInput").value.trim() || "80渠道经办人";
    const resp = await fetch(`/api/v1/hq80/tickets/${encodeURIComponent(currentHq80.ticket_id)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ edited_markdown: edited, handler_name: handler }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      toast(data.detail || "保存失败");
      return;
    }
    renderHq80Bundle(data);
    toast(`已保存修改（修改量 ${Math.round((data.edit_diff_ratio || 0) * 100)}%）`);
  });

  document.getElementById("btnApproveHq80")?.addEventListener("click", async () => {
    if (!currentHq80) return;
    const reviewer = document.getElementById("hq80OperatorInput").value.trim();
    const note = document.getElementById("hq80ReviewNoteInput").value.trim();
    if (!reviewer) {
      toast("请填写审核人姓名");
      return;
    }
    const resp = await fetch(`/api/v1/hq80/tickets/${encodeURIComponent(currentHq80.ticket_id)}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reviewer_name: reviewer, review_note: note }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      toast(data.detail || "审核失败");
      return;
    }
    renderHq80Bundle(data);
    toast("已完成内部审核确认（请导出 Word 后手工反馈总部80平台）");
  });

  document.getElementById("btnExportHq80Docx")?.addEventListener("click", () => {
    if (!currentHq80) return;
    window.location.href = `/api/v1/hq80/tickets/${encodeURIComponent(currentHq80.ticket_id)}/export.docx`;
  });
})();

bootstrapLiveBackend();
