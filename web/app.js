// AI+有责申诉预审与判责工作台 — 交互原型（支持离线零构建演示，契约与后端 API 一致）

const STATE = {
  view: "preaudit",
  rev: 1,
  track: "liability",
  scene: "MIIT_FOUR_ELEMENTS",
  activeArtifactId: "art_1",
  activeTurnIdx: 0,
  playing: false,
  overrides: {}, // clause_code -> { reasonTag, detail }
  switches: {
    policy_39_downgrade_4_2_1_with_substantive_liable: true,
    policy_04_sms_require_contract_and_penalty_inferred: true,
    policy_40_four_step_missing_evidence: true,
    enable_nanchang_custom_audit_rules: false,
  },
};

const REVISIONS = {
  1: {
    gateScore: "96.3%",
    diffBadge: "Rev 1 · 初稿基准",
    artifacts: [
      { id: "art_1", idx: 1, name: "业务受理单与电子服务协议", type: "ATT-AGR", status: "RECOGNIZED", model: "Qwen2.5-VL-72B", note: "排版强调：未突出明示 (NOT_PROMINENT) · 签名：masked" },
      { id: "art_2", idx: 2, name: "用户短信验证码确认记录", type: "ATT-VER", status: "RECOGNIZED", model: "Qwen2.5-VL-72B", note: "要素完整 · 时间 2026-03-25 14:21:08" },
      { id: "art_3", idx: 3, name: "金融业务专席与告知书陈列照", type: "ATT-FIN-SCENE", status: "RECOGNIZED", model: "Qwen2.5-VL-72B", note: "声称核对：可见告知书；图中未见金融业务专席标识牌" },
      { id: "art_4", idx: 4, name: "快速投诉管理平台短信截图", type: "ATT-CON", status: "RECOGNIZED", model: "Qwen2.5-VL-72B", note: "口径31预警：快速投诉平台 ≠ 综合管理平台" },
      { id: "art_5", idx: 5, name: "办理成功告知短信截图", type: "ATT-SMS-OK", status: "NOT_EXIST", model: "—", note: "报告声明了附件5但压缩包未归档 (status=NOT_EXIST)" },
    ],
    reinspection: {
      loop: "Loop 1 / 2 · 已执行局部裁剪放大重检",
      target: "附件3（金融业务专席与告知书陈列照）",
      clause: "4-4-9",
      result: "高分辨率局部放大确认：柜台右侧可见蓝色封皮告知书，但画面内确无「金融业务专席」字样台卡/标识牌 → 依据口径29（倒置4条）转入正式有责。",
    },
    reportHtml: `
      <h3>关于用户反映变更套餐及合约争议的申诉处理情况报告（初稿）</h3>
      <p><strong>一、用户申诉原文：</strong>用户称 2026年3月25日办理副卡时，营业厅未经本人充分告知将原套餐由 2500 分钟更改为 1500 分钟新套餐，且无法改回。</p>
      <p><strong>二、核查情况：</strong>经核查，用户号码 <span class="hl-err" title="RPT-10 未脱敏手机号">13812345678</span> 于 <span class="hl-risk" title="RPT-09 日期格式混用">2026-03-25</span> 在中心营业厅办理业务，系统留存有电子协议（见附件1）、验证码确认记录（见附件2）及 <span class="hl-err" title="口径40第①步：附件5归档缺失 -> 2-3-1举证不能">办理成功告知短信（见附件5）</span>。</p>
      <p>另经查询 <span class="hl-risk" title="口径31：快速投诉管理平台 ≠ 综合管理平台">快速投诉管理平台（见附件4）</span>，系统存在短信下发记录；门店现场按规范设置金融专席并陈列告知书（见附件3）。</p>
      <div class="annotation-tip">点击红色/黄色高亮段落可对照右侧双轨结论：共检出 <strong>2 条正式有责</strong>、<strong>2 条风险待核</strong>、<strong>1 条口径39自动降级</strong>、<strong>3 条材料稽核 FAIL</strong>。</div>
    `,
    liable: [
      {
        code: "2-3-1",
        title: "办理成功后未发送告知短信或短信要素缺失",
        channels: ["CH0:0-1"],
        policies: ["POLICY-40-STEP1"],
        facts: "报告声明了附件5（办理成功告知短信），但归档包内 status=NOT_EXIST，全案检索未见告知短信原文，属举证不能。",
        fix: "立即从综合管理平台/业务平台导出办理成功告知短信原文补传为附件5，并核对 6 要素及合约/违约责任。",
      },
      {
        code: "4-4-9",
        title: "未按要求设置金融业务专席、统一陈列告知书或留存承诺书",
        channels: ["CHA:A-11", "CHB:B-14"],
        policies: ["POLICY-27", "POLICY-29", "定向复核 Loop1"],
        facts: "附件3 经局部放大定向复核确认「图中未见金融业务专席标识牌」，4-4-9 属口径29窄范围举证责任倒置条款，未见即未完成举证。",
        fix: "核实该厅是否有金融专席全景照片及渠道商营销承诺书，如无则存在实质有责风险，建议优先和解撤诉并评估内部整改。",
      },
    ],
    risk: [
      {
        code: "2-3-2",
        title: "2025-05-01后新办业务告知短信在综合管理平台不可查或不一致",
        channels: ["CH0:0-5"],
        policies: ["POLICY-31", "POLICY-33"],
        facts: "办理日期 2026-03-25 晚于 2025-05-01；附件4提交的是「快速投诉管理平台」截图，不可等同综合管理平台。",
        gap: "请登录省分「综合管理平台」按涉诉号码查询 2026-03-25 下行告知短信留存截图并补传。",
      },
      {
        code: "4-4-6",
        title: "金融告知书四项内容逐项核验及用户手写知悉签字",
        channels: ["CHA:A-11", "CHB:B-17"],
        policies: ["POLICY-34"],
        facts: "附件1 签名区域状态为 masked（脱敏），单凭图片无法核验是否本人亲签。",
        gap: "签名身份不可核验，风险待核，提示人工审核原件及办理录像。",
      },
    ],
    downgraded: [
      {
        code: "4-2-1",
        title: "限制性条款未以突出形式明示（加粗/标红/下划线）",
        policies: ["POLICY-39-DOWNGRADE", "POLICY-41-TIER2"],
        facts: "VLM 观测渲染页图判定 NOT_PROMINENT，但同案已存在 2-3-1 / 4-4-9 实质有责条款，受口径39强制降级为「不成立」（记入检查过程，不进有责表与观察池）。",
      },
    ],
    observe: [
      { item: "首次回访未接通即登记阶段完成", clue: "联系记录仅外呼1次未接通", reason: "未进四通道召回集，按口径10暂非工信部抓手" },
    ],
    audit: [
      { id: "RPT-10", dim: "报告稽核", result: "FAIL", sev: "HIGH", summary: "报告正文检出 1 处未脱敏 11 位手机号（138****5678）", fix: "改为 138****5678 脱敏格式" },
      { id: "RPT-09", dim: "报告稽核", result: "FAIL", sev: "LOW", summary: "正文混用 CN_CHAR(2026年3月25日) 与 ISO_DASH(2026-03-25)", fix: "全文统一日期格式" },
      { id: "RPT-03", dim: "报告稽核", result: "FAIL", sev: "HIGH", summary: "报告声明附件 1~5，实际归档缺失编号 [5]", fix: "补传附件5 办理成功告知短信" },
      { id: "CERT-09A", dim: "单附件", result: "FAIL", sev: "MEDIUM", summary: "附件3 画面中未见「金融业务专席」或信用购专席标识", fix: "补传带专席标识牌现场照" },
      { id: "CONS-04", dim: "跨一致性", result: "PASS", sev: "HIGH", summary: "协议办理时间与验证码时间链一致（间隔 12 秒）", fix: "" },
    ],
  },
  2: {
    gateScore: "100.0%",
    diffBadge: "Rev 2 · 补证增量重跑 (消除 2 项有责/风险)",
    artifacts: [
      { id: "art_1", idx: 1, name: "业务受理单与电子服务协议 (缓存复用)", type: "ATT-AGR", status: "RECOGNIZED", model: "SHA256-CACHE", note: "SHA256 未变更，直接复用 Rev1 证据快照" },
      { id: "art_2", idx: 2, name: "用户短信验证码确认记录 (缓存复用)", type: "ATT-VER", status: "RECOGNIZED", model: "SHA256-CACHE", note: "要素完整 · 时间 2026-03-25 14:21:08" },
      { id: "art_3", idx: 3, name: "金融业务专席全景照与承诺书 (已补传)", type: "ATT-FIN-SCENE", status: "RECOGNIZED", model: "Qwen2.5-VL-72B", note: "声称核对通过：可见金融业务专席牌 + 告知书 + 承诺书" },
      { id: "art_4", idx: 4, name: "省分综合管理平台短信查询截图 (已替换)", type: "ATT-SMS-OK", status: "RECOGNIZED", model: "Qwen2.5-VL-72B", note: "综合管理平台可查且与告知短信 6 要素一致" },
      { id: "art_5", idx: 5, name: "办理成功告知短信完整截图 (已补传)", type: "ATT-SMS-OK", status: "RECOGNIZED", model: "Qwen2.5-VL-72B", note: "6 要素 + 合约期 + 违约责任齐全" },
    ],
    reinspection: {
      loop: "增量重跑完成 · 复用了 2 份未变更附件缓存（耗时 19.4s）",
      target: "附件3 / 附件4 / 附件5（新增补传）",
      clause: "2-3-1 / 2-3-2 / 4-4-9",
      result: "Diff 对比：已消除有责项 [2-3-1, 4-4-9] 与风险项 [2-3-2]；注意因实质有责已清零，4-2-1 需重新审视是否单独触发。",
    },
    reportHtml: `
      <h3>关于用户反映变更套餐及合约争议的申诉处理情况报告（Rev 2 修订稿）</h3>
      <p><strong>一、用户申诉原文：</strong>用户称 2026年3月25日办理副卡时，营业厅未经本人充分告知将原套餐由 2500 分钟更改为 1500 分钟新套餐，且无法改回。</p>
      <p><strong>二、核查情况：</strong>经核查，用户号码 <span class="hl-fixed" title="RPT-10 已修复脱敏">138****5678</span> 于 <span class="hl-fixed" title="RPT-09 日期格式已统一">2026年3月25日</span> 在中心营业厅办理业务，系统留存有电子协议（见附件1）、验证码确认记录（见附件2）及 <span class="hl-fixed" title="附件5已补传，2-3-1 已消除">办理成功告知短信（见附件5）</span>。</p>
      <p>另经查询 <span class="hl-fixed" title="已替换为省分综合管理平台截图，2-3-2 已通过">省分综合管理平台（见附件4）</span>，下行告知短信完整可查；门店现场按规范设置金融专席并陈列告知书（见附件3）。</p>
      <div class="annotation-tip">Rev 2 Diff 变化：已消除 <strong>2-3-1 / 4-4-9 / 2-3-2 / RPT-10 / RPT-09 / RPT-03</strong>；但按 <strong>口径39</strong>，实质有责归零后，协议未突出明示（<code>4-2-1</code>）自动恢复为唯一待整改项！</div>
    `,
    liable: [
      {
        code: "4-2-1",
        title: "限制性条款未以突出形式明示（实质有责清零后恢复提示）",
        channels: ["CHB:4-2-1"],
        policies: ["POLICY-39-RESTORE", "POLICY-41-TIER2"],
        facts: "同案实质缺失条款均已补证消除，当前仅剩附件1 协议限制性条款未加粗/标红（VLM 渲染态 NOT_PROMINENT），按口径39/41 恢复提示风险。",
        fix: "核实协议原件是否存在加粗/下划线渲染丢失，或补充办理录音证明已口头主动提醒用户注意违约责任。",
      },
    ],
    risk: [
      {
        code: "4-4-6",
        title: "金融告知书用户手写知悉签字核验",
        channels: ["CHA:A-11", "CHB:B-17"],
        policies: ["POLICY-34"],
        facts: "附件1 签名区域仍为脱敏态（masked），保留人工核验提示。",
        gap: "审核员线下核对签字原件后可点击「人工覆写」留痕放行。",
      },
    ],
    downgraded: [],
    observe: [
      { item: "首次回访未接通即登记阶段完成", clue: "联系记录仅外呼1次未接通", reason: "未进四通道召回集，按口径10暂非工信部抓手" },
    ],
    audit: [
      { id: "RPT-10", dim: "报告稽核", result: "PASS", sev: "HIGH", summary: "已修复：全文手机号均已合规脱敏", fix: "" },
      { id: "RPT-09", dim: "报告稽核", result: "PASS", sev: "LOW", summary: "已修复：全文日期统一为 YYYY年M月D日", fix: "" },
      { id: "RPT-03", dim: "报告稽核", result: "PASS", sev: "HIGH", summary: "已修复：附件 1~5 一一对应完整", fix: "" },
      { id: "CERT-09A", dim: "单附件", result: "PASS", sev: "MEDIUM", summary: "已修复：新传全景照可见金融业务专席标识牌", fix: "" },
      { id: "CONS-04", dim: "跨一致性", result: "PASS", sev: "HIGH", summary: "办理时间与验证码时间链一致", fix: "" },
    ],
  },
};

const CALLBACK_TRANSCRIPT = [
  { ts: "00:00:18", speaker: "客服", text: "您好，这里是山东移动越级投诉处理专席，就您反映的 59 元套餐超套流量费和取消合约问题向您回访。" },
  { ts: "00:00:46", speaker: "用户", text: "我上次去营业厅办副卡，你们也没跟我说会把原 2500 分钟套餐改成 1500 分钟，现在超套扣了我 86 块钱，我要全部退掉并改回老套餐！" },
  { ts: "00:01:35", speaker: "客服", text: "王先生非常抱歉，我刚核查了系统，1 月 13 日确实通过营业厅做了套餐变更，超套的 86 元我们可以先为您申请减免退还，但原 2500 分钟老套餐已经下线，系统里确实无法直接恢复。" },
  { ts: "00:02:28", speaker: "用户", text: "那是你们营业厅自己弄错的，凭什么让我承担？而且我那个 <span class='low-conf' title='ASR 方言低置信度 0.68 · 点击核听原声'>爱家豆合约</span> 根本没听人讲过有违约金，我现在就要马上取消，不能收我违约金！" },
  { ts: "00:03:54", speaker: "客服", text: "您消消气，关于爱家豆合约违约金减免和老套餐替代档位补偿方案，我这边权限不够，需要马上上报客服组长为您核查办理录音并申请特批，最晚今天下午 5 点前给您回复。" },
  { ts: "00:04:49", speaker: "用户", text: "行，反正不退 86 块、不免违约金取消合约、不给我同等语音分钟数，我是不可能满意的，我继续找工信部。" },
];

const BATCH_INSIGHTS = [
  { title: "1. 副卡/促销升级连带变更主套餐未明示", count: "14 通 (29%)", badge: "badge-crimson", desc: "一线办理副卡或宽带提速时替换老套餐，但未在确认前口头说明通话分钟数缩减与老套餐下线不可恢复，高发 2-3-1 / 1-1-5。" },
  { title: "2. 套餐超套前逐月接近限量提醒缺失", count: "11 通 (23%)", badge: "badge-crimson", desc: "仅关注当月超套提醒，遗漏近 6 个月内前序月份的接近限量提醒核对，直接命中 3-4-2（口径7）。" },
  { title: "3. 营销赠送/爱家豆类附加隐性合约期", count: "8 通 (17%)", badge: "badge-amber", desc: "客户误以为免费领权益，退订时才发现存在 12/24 个月合约及违约金，易触发 2-1-1 / 5-1-2。" },
  { title: "4. 一线回访权限不足导致二次升级", count: "7 通 (15%)", badge: "badge-amber", desc: "涉及退费 > 50 元或免违约金拆合约时，一线只能口头承诺上报组长，且汇报缺少关键时间点依据。" },
  { title: "5. 10086 下派地市承诺口径断层", count: "5 通 (10%)", badge: "badge-cobalt", desc: "省客服已口头承诺减免部分费用，地市接单后未看到已有承诺记录再次拒绝用户，引发工信部越级。" },
  { title: "6. 建议：建立组长特批直通卡 + 营业厅确认话术质检", count: "落地动作", badge: "badge-jade", desc: "本周班组复盘聚焦：回访前强制弹出历史承诺摘要；对副卡/合约工单优先调取办理录音与近 6 个月提醒日志。" },
];

const EVAL_CASES_PREVIEW = [
  { id: "SD-REAL-01", type: "真实山东", desc: "2603 59元改套餐超套费缺告知短信", liable: "2-3-1", risk: "—", ok: true },
  { id: "SD-REAL-02", type: "真实山东", desc: "2603 29元新飞享缺接近限量提醒", liable: "3-4-2", risk: "2-2-2, 2-2-3", ok: true },
  { id: "SD-REAL-04", type: "真实山东", desc: "2604 无机顶盒扣高清费系统差错", liable: "4-3-1", risk: "2-2-2, 2-2-3", ok: true },
  { id: "SD-REAL-05", type: "真实山东", desc: "2605 副卡改套餐缺告知短信+未查综管", liable: "2-3-1", risk: "2-3-2", ok: true },
  { id: "SD-REAL-06", type: "真实山东", desc: "2606 29元流量副卡凭证与公示不符", liable: "2-3-3", risk: "—", ok: true },
  { id: "SD-REAL-08", type: "真实山东", desc: "2604 未经同意改套餐缺确认与告知短信", liable: "2-2-2, 2-3-1", risk: "2-4-2", ok: true },
  { id: "SD-REAL-10", type: "真实山东", desc: "2605 不知情绑副卡缺确认+缺近5月账单", liable: "2-2-2, 3-5-1, 4-1-1", risk: "2-3-2", ok: true },
  { id: "SD-REAL-11", type: "真实山东", desc: "2604 手机分期购报告遗漏解冻花呗诉求", liable: "4-3-3", risk: "—", ok: true },
  { id: "REG-P39-421", type: "口径防回归", desc: "口径39：有实质有责时 4-2-1 强制降级", liable: "2-3-1 (禁4-2-1)", risk: "2-3-2", ok: true },
  { id: "REG-P40-BLUR", type: "口径防回归", desc: "口径40②：短信模糊识别失败落风险待核", liable: "— (禁2-3-1)", risk: "2-3-1, 2-3-2", ok: true },
  { id: "REG-P40-MISP", type: "口径防回归", desc: "口径40③：错传其他附件全文检出落风险", liable: "— (禁2-3-1)", risk: "2-3-1, 2-3-2", ok: true },
  { id: "REG-P29-FIN", type: "口径防回归", desc: "口径29：4-4-9 倒置有责 vs 4-4-1 仅风险", liable: "4-4-9 (禁4-4-1)", risk: "4-4-1", ok: true },
  { id: "REG-P31-PLAT", type: "口径防回归", desc: "口径31/33：快速投诉平台≠综合管理平台", liable: "2-3-1 (禁2-3-2)", risk: "2-3-2", ok: true },
  { id: "REG-P34-SIGN", type: "口径防回归", desc: "口径34：4-4-6 脱敏签名只能进风险待核", liable: "— (禁4-4-6)", risk: "4-4-6", ok: true },
  { id: "REG-P13-EXMP", type: "口径防回归", desc: "口径13：超半年豁免2-3-1不豁免4-1-1/账单", liable: "3-5-1, 4-1-1", risk: "—", ok: true },
];

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.add("hidden"), 2600);
}

function renderPreAudit() {
  const data = REVISIONS[STATE.rev];
  const effectiveLiable = data.liable.filter((x) => !STATE.overrides[x.code]);
  const overriddenItems = data.liable.filter((x) => STATE.overrides[x.code]);
  const n = effectiveLiable.length;
  const m = data.risk.length;
  const k = data.observe.length;

  const banner = document.getElementById("summaryBanner");
  banner.className = "summary-banner " + (n > 0 ? "" : m > 0 ? "medium" : "low");
  const tendency = n > 0
    ? "高风险（存在确定有责项，建议补证整改后再报送）"
    : m > 0
    ? "中风险（确定有责已清零，存在待核缺口需人工确认）"
    : "低风险（符合提交前合规标准）";
  banner.innerHTML = `
    <div>
      <strong>整体责任倾向：</strong>${tendency}
      <div style="font-size:11.5px;color:var(--text-sub);margin-top:2px">强约束报告契约校验通过 · 计数与表格行数 100% 一致 · 无「规则N」越权输出</div>
    </div>
    <div class="summary-counts">
      <span class="badge badge-crimson">正式有责 ${n} 条</span>
      <span class="badge badge-amber">风险待核 ${m} 条</span>
      <span class="badge badge-muted">观察 ${k} 条</span>
    </div>
  `;

  document.getElementById("gateBadge").textContent = `27项质检 · ${data.gateScore}`;
  document.getElementById("diffBadge").textContent = data.diffBadge;

  // Artifacts
  const artList = document.getElementById("artifactList");
  artList.innerHTML = data.artifacts
    .map((a) => {
      const stCls = a.status === "RECOGNIZED" ? "badge-jade" : "badge-crimson";
      const stTxt = a.status === "RECOGNIZED" ? "已识别" : "归档缺失";
      return `
        <div class="artifact-card ${STATE.activeArtifactId === a.id ? "active" : ""}" data-art="${a.id}">
          <div class="art-top">
            <span class="art-name">附件${a.idx} · ${a.name}</span>
            <span class="badge ${stCls}">${stTxt}</span>
          </div>
          <div class="art-meta">
            <span class="mono">${a.type}</span>
            <span class="mono">${a.model}</span>
          </div>
          <div style="font-size:11.5px;color:var(--text-sub);margin-top:4px">${a.note}</div>
        </div>
      `;
    })
    .join("");
  artList.querySelectorAll(".artifact-card").forEach((el) => {
    el.addEventListener("click", () => {
      STATE.activeArtifactId = el.dataset.art;
      renderPreAudit();
    });
  });

  // Reinspection box
  const r = data.reinspection;
  document.getElementById("reinspectionBox").innerHTML = `
    <div style="font-weight:700;margin-bottom:4px">${r.loop}</div>
    <div><strong>目标：</strong>${r.target} · <span class="mono">${r.clause}</span></div>
    <div style="margin-top:4px;color:#78350f">${r.result}</div>
  `;

  // Report Paper
  document.getElementById("reportPaper").innerHTML = data.reportHtml;

  // Dual-Track Content
  const trackEl = document.getElementById("trackContent");
  if (STATE.track === "liability") {
    let html = `<div class="subhead" style="margin-top:0">正式有责列表 (${n})</div>`;
    if (effectiveLiable.length === 0) {
      html += `<div class="finding-card downgraded"><div class="finding-body">当前无未处理的确定有责条款。</div></div>`;
    }
    html += effectiveLiable
      .map(
        (x) => `
      <div class="finding-card liable">
        <div class="finding-top">
          <span class="finding-title"><span class="mono">${x.code}</span> · ${x.title}</span>
          <span class="badge badge-crimson">成立(有责)</span>
        </div>
        <div class="finding-body">${x.facts}</div>
        <div class="finding-body" style="color:var(--ink-rail)"><strong>整改建议：</strong>${x.fix}</div>
        <div class="finding-foot">
          <div class="tag-row">
            ${x.channels.map((c) => `<span class="badge badge-muted mono">${c}</span>`).join("")}
            ${x.policies.map((p) => `<span class="badge badge-cobalt mono">${p}</span>`).join("")}
          </div>
          <button class="override-btn" data-override="${x.code}">人工覆写</button>
        </div>
      </div>`
      )
      .join("");

    if (overriddenItems.length > 0) {
      html += `<div class="subhead">已人工覆写留痕 (${overriddenItems.length})</div>`;
      html += overriddenItems
        .map((x) => {
          const ov = STATE.overrides[x.code];
          return `
            <div class="finding-card overridden">
              <div class="finding-top">
                <span class="finding-title"><span class="mono">${x.code}</span> · ${x.title}</span>
                <span class="badge badge-cobalt">已覆写 (${ov.reasonTag})</span>
              </div>
              <div class="finding-body">审核说明：${ov.detail}</div>
            </div>`;
        })
        .join("");
    }

    html += `<div class="subhead">风险待核列表 (${m})</div>`;
    html += data.risk
      .map(
        (x) => `
      <div class="finding-card risk">
        <div class="finding-top">
          <span class="finding-title"><span class="mono">${x.code}</span> · ${x.title}</span>
          <span class="badge badge-amber">风险待核</span>
        </div>
        <div class="finding-body">${x.facts}</div>
        <div class="finding-body"><strong>当前缺口 / 补证路径：</strong>${x.gap}</div>
        <div class="tag-row">
          ${x.channels.map((c) => `<span class="badge badge-muted mono">${c}</span>`).join("")}
          ${x.policies.map((p) => `<span class="badge badge-cobalt mono">${p}</span>`).join("")}
        </div>
      </div>`
      )
      .join("");

    if (data.downgraded.length > 0) {
      html += `<div class="subhead">检查过程 · 口径自动降级 (${data.downgraded.length})</div>`;
      html += data.downgraded
        .map(
          (x) => `
        <div class="finding-card downgraded">
          <div class="finding-top">
            <span class="finding-title"><span class="mono">${x.code}</span> · ${x.title}</span>
            <span class="badge badge-jade">口径39 降级不成立</span>
          </div>
          <div class="finding-body">${x.facts}</div>
        </div>`
        )
        .join("");
    }

    html += `<div class="subhead">观察池 (${k} · 严禁混入召回条款)</div>`;
    html += data.observe
      .map(
        (o) => `
      <div class="finding-card">
        <div class="finding-title">${o.item}</div>
        <div class="finding-body">弱线索：${o.clue} ｜ 暂不进风险原因：${o.reason}</div>
      </div>`
      )
      .join("");

    trackEl.innerHTML = html;
    trackEl.querySelectorAll(".override-btn").forEach((btn) => {
      btn.addEventListener("click", () => openOverrideModal(btn.dataset.override));
    });
  } else {
    trackEl.innerHTML = data.audit
      .map((a) => {
        const cls = a.result === "FAIL" ? "liable" : "downgraded";
        const bCls = a.result === "FAIL" ? "badge-crimson" : "badge-jade";
        return `
          <div class="finding-card ${cls}">
            <div class="finding-top">
              <span class="finding-title"><span class="mono">${a.id}</span> · ${a.dim}</span>
              <span class="badge ${bCls}">${a.result} · ${a.sev}</span>
            </div>
            <div class="finding-body">${a.summary}</div>
            ${a.fix ? `<div class="finding-body"><strong>修改建议：</strong>${a.fix}</div>` : ""}
          </div>`;
      })
      .join("");
  }
}

function renderCallback() {
  // Waveform
  const wave = document.getElementById("waveform");
  const heights = [10, 18, 24, 15, 28, 22, 12, 26, 20, 14, 29, 25, 16, 11, 23, 27, 19, 13, 26, 21, 17, 28, 20, 14];
  wave.innerHTML = heights
    .map((h, i) => {
      const played = i <= Math.round((STATE.activeTurnIdx + 1) * (heights.length / CALLBACK_TRANSCRIPT.length)) - 1;
      return `<div class="wave-bar ${played ? "played" : ""}" style="height:${h}px" data-bar="${i}"></div>`;
    })
    .join("");
  document.getElementById("currentTimestamp").textContent = CALLBACK_TRANSCRIPT[STATE.activeTurnIdx].ts;

  // Transcript
  const list = document.getElementById("transcriptList");
  list.innerHTML = CALLBACK_TRANSCRIPT.map(
    (t, idx) => `
    <div class="turn ${idx === STATE.activeTurnIdx ? "active" : ""}" data-turn="${idx}">
      <div class="turn-head">
        <span class="${t.speaker === "客服" ? "speaker-agent" : "speaker-user"}">${t.speaker}</span>
        <span class="mono" style="color:var(--text-faint)">${t.ts}</span>
      </div>
      <div>${t.text}</div>
    </div>`
  ).join("");
  list.querySelectorAll(".turn").forEach((el) => {
    el.addEventListener("click", () => {
      STATE.activeTurnIdx = Number(el.dataset.turn);
      renderCallback();
    });
  });

  // Dynamic Scene Body
  const titleEl = document.getElementById("sceneTitle");
  const bodyEl = document.getElementById("sceneCardBody");

  if (STATE.scene === "MIIT_FOUR_ELEMENTS") {
    titleEl.textContent = "工信部渠道投诉回访 · 四要素上报卡";
    bodyEl.innerHTML = `
      <div class="quad-grid">
        <div class="quad-card">
          <h4>① 客户诉求</h4>
          <ul class="quad-list">
            <li>退还套餐变更后产生的 86 元超套流量费 <span class="ts-chip" data-jump="1">00:00:46</span></li>
            <li>恢复原 2500 分钟通话老套餐 <span class="ts-chip" data-jump="1">00:00:46</span></li>
            <li>免违约金取消「爱家豆」合约 <span class="ts-chip" data-jump="3">00:02:28</span></li>
          </ul>
        </div>
        <div class="quad-card q-resp">
          <h4>② 处理人员的回应</h4>
          <ul class="quad-list">
            <li>同意申请减免退还 86 元超套流量费 <span class="ts-chip" data-jump="2">00:01:35</span></li>
            <li>解释原 2500 分钟老套餐已下线，系统无法直接恢复 <span class="ts-chip" data-jump="2">00:01:35</span></li>
            <li>承诺上报客服组长并于当日 17:00 前反馈 <span class="ts-chip" data-jump="4">00:03:54</span></li>
          </ul>
        </div>
        <div class="quad-card q-unsat">
          <h4>③ 剩下的不满点</h4>
          <ul class="quad-list">
            <li>不接受老套餐无法恢复的解释，坚持同等语音分钟数补偿 <span class="ts-chip" data-jump="5">00:04:49</span></li>
            <li>主张「爱家豆合约」未口头告知违约金，拒绝赔付 <span class="ts-chip" data-jump="3">00:02:28</span></li>
          </ul>
        </div>
        <div class="quad-card q-next">
          <h4>④ 待跟进事项（需组长拍板）</h4>
          <ul class="quad-list">
            <li>调取 1 月 13 日营业厅办理录音，核查是否口头告知限制条件（防 1-1-5）</li>
            <li>审批「爱家豆」免违约金拆约 + 1000 分钟语音补偿包特批方案</li>
            <li>同步核查省分综合管理平台告知短信留存（防 2-3-1 / 2-3-2）</li>
          </ul>
        </div>
      </div>`;
  } else if (STATE.scene === "HQ_80_CHECKLIST") {
    titleEl.textContent = "移动总部 80 端口投诉 · 逐项核对表";
    bodyEl.innerHTML = `
      <table class="check-table">
        <thead><tr><th>投诉事项</th><th>回复覆盖</th><th>关键原话与时间点</th><th>待补证据</th></tr></thead>
        <tbody>
          <tr><td>86元超套流量费退费</td><td><span class="badge badge-jade">已覆盖</span></td><td>“超套的 86 元我们可以先为您申请减免退还” <span class="ts-chip" data-jump="2">00:01:35</span></td><td>近 6 个月接近限量提醒短信</td></tr>
          <tr><td>恢复原 2500 分钟套餐</td><td><span class="badge badge-amber">部分覆盖</span></td><td>“原老套餐已下线，系统无法恢复” <span class="ts-chip" data-jump="2">00:01:35</span></td><td>老套餐下线公示依据 + 替代补偿方案</td></tr>
          <tr><td>爱家豆合约免违约金取消</td><td><span class="badge badge-crimson">未解决/待批</span></td><td>“权限不够，需上报组长申请特批” <span class="ts-chip" data-jump="4">00:03:54</span></td><td>办理时录音与签字协议原件</td></tr>
        </tbody>
      </table>`;
  } else {
    titleEl.textContent = "省内 10086 疑难下派地市 · 接单摘要";
    bodyEl.innerHTML = `
      <div class="quad-grid">
        <div class="quad-card"><h4>原始诉求</h4><p style="margin:0;font-size:12.5px">办副卡导致原 2500 分钟套餐被更换、产生 86 元超套费，并要求免违约金取消爱家豆合约。</p></div>
        <div class="quad-card q-resp"><h4>省客服已有处理与承诺（防口径打架）</h4><p style="margin:0;font-size:12.5px"><strong>已承诺：</strong>86 元超套费申请减免；承诺当日 17:00 前反馈特批结果 <span class="ts-chip" data-jump="4">00:03:54</span>。地市接单切勿推翻 86 元退费承诺。</p></div>
        <div class="quad-card q-unsat"><h4>未解决事项</h4><p style="margin:0;font-size:12.5px">语音分钟数缺口补偿方案尚未达成一致；爱家豆违约金减免待地市/营业厅核实归责。</p></div>
        <div class="quad-card q-next"><h4>地市接手应先查材料</h4><p style="margin:0;font-size:12.5px">1) 营业厅 1 月 13 日办理监控/录音；2) 副卡受理单签字原件；3) 爱家豆活动是否属免费赠送附合约（防 2-1-1）。</p></div>
      </div>`;
  }

  bodyEl.querySelectorAll(".ts-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      STATE.activeTurnIdx = Number(chip.dataset.jump);
      renderCallback();
      toast(`已跳转至原声时间点 ${CALLBACK_TRANSCRIPT[STATE.activeTurnIdx].ts}`);
    });
  });

  // Batch insights
  document.getElementById("batchInsightsGrid").innerHTML = BATCH_INSIGHTS.map(
    (b) => `
    <div class="batch-card">
      <div class="batch-card-head">
        <strong>${b.title}</strong>
        <span class="badge ${b.badge}">${b.count}</span>
      </div>
      <p>${b.desc}</p>
    </div>`
  ).join("");
}

function renderRules() {
  const switchDefs = [
    { key: "policy_39_downgrade_4_2_1_with_substantive_liable", title: "口径39：同案有实质有责时自动降级 4-2-1", desc: "防止形式瑕疵条款与实质缺失并列定责造成误报" },
    { key: "policy_04_sms_require_contract_and_penalty_inferred", title: "口径4 [推断]：告知短信缺合约期/违约责任按 2-3-1 有责", desc: "推断级口径，支持各省按本地通管局尺度独立开关" },
    { key: "policy_40_four_step_missing_evidence", title: "口径40：举证不能 vs 事实不清四步判据", desc: "区分归档缺失(有责)与模糊/错位上传(风险待核)" },
    { key: "enable_nanchang_custom_audit_rules", title: "启用 12 条「南昌客户建议」省分定制稽核规则", desc: "山东基线默认关闭，开启后生效稽核规则由 188 增至 200 条" },
  ];

  const swEl = document.getElementById("policySwitchList");
  swEl.innerHTML = switchDefs
    .map(
      (s) => `
    <div class="switch-row">
      <div><strong>${s.title}</strong><small>${s.desc}</small></div>
      <input type="checkbox" data-sw="${s.key}" ${STATE.switches[s.key] ? "checked" : ""} />
    </div>`
    )
    .join("");
  swEl.querySelectorAll("input[type=checkbox]").forEach((cb) => {
    cb.addEventListener("change", () => {
      STATE.switches[cb.dataset.sw] = cb.checked;
      const enabledCnt = STATE.switches.enable_nanchang_custom_audit_rules ? 200 : 188;
      document.getElementById("kpiAuditEnabled").textContent = `${enabledCnt} / 200`;
      toast(`已更新沙箱策略开关：${cb.dataset.sw} = ${cb.checked}`);
    });
  });

  const tiers = [
    { label: "S 级", count: 10, color: "#b91c1c" },
    { label: "A 级", count: 22, color: "#ea580c" },
    { label: "B 级", count: 35, color: "#d97706" },
    { label: "C 级", count: 6, color: "#2563eb" },
    { label: "D 级", count: 43, color: "#0f766e" },
    { label: "E 级", count: 23, color: "#94a3b8" },
  ];
  document.getElementById("tierBars").innerHTML = tiers
    .map(
      (t) => `
    <div class="tier-row">
      <strong class="mono">${t.label}</strong>
      <div class="tier-track"><div class="tier-fill" style="width:${Math.round((t.count / 45) * 100)}%;background:${t.color}"></div></div>
      <span class="mono" style="text-align:right">${t.count} 条</span>
    </div>`
    )
    .join("");

  document.getElementById("evalTableWrap").innerHTML = `
    <table class="check-table">
      <thead><tr><th>用例 ID</th><th>类型</th><th>场景说明</th><th>实测有责</th><th>实测风险</th><th>状态</th></tr></thead>
      <tbody>
        ${EVAL_CASES_PREVIEW.map(
          (r) => `
          <tr>
            <td class="mono">${r.id}</td>
            <td><span class="badge ${r.type === "真实山东" ? "badge-cobalt" : "badge-amber"}">${r.type}</span></td>
            <td>${r.desc}</td>
            <td class="mono">${r.liable}</td>
            <td class="mono">${r.risk}</td>
            <td><span class="badge badge-jade">PASS</span></td>
          </tr>`
        ).join("")}
      </tbody>
    </table>`;
}

// Modal Controls
let currentOverrideClause = null;
function openOverrideModal(clauseCode) {
  currentOverrideClause = clauseCode;
  document.getElementById("overrideTargetClause").textContent = clauseCode;
  document.getElementById("overrideReasonDetail").value = "";
  document.getElementById("overrideModal").classList.remove("hidden");
}
function closeOverrideModal() {
  document.getElementById("overrideModal").classList.add("hidden");
  currentOverrideClause = null;
}

// Wire Events
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    STATE.view = btn.dataset.view;
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${STATE.view}`));
  });
});

document.querySelectorAll(".rev-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    STATE.rev = Number(btn.dataset.rev);
    document.querySelectorAll(".rev-btn").forEach((b) => b.classList.toggle("active", b === btn));
    renderPreAudit();
    toast(STATE.rev === 2 ? "已切换至 Rev 2 补证增量重跑视图" : "已切换至 Rev 1 初稿视图");
  });
});

document.querySelectorAll(".mini-tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    STATE.track = btn.dataset.track;
    document.querySelectorAll(".mini-tab").forEach((b) => b.classList.toggle("active", b === btn));
    renderPreAudit();
  });
});

document.querySelectorAll(".scene-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    STATE.scene = btn.dataset.scene;
    document.querySelectorAll(".scene-btn").forEach((b) => b.classList.toggle("active", b === btn));
    renderCallback();
  });
});

document.getElementById("btnPlayToggle").addEventListener("click", (e) => {
  STATE.playing = !STATE.playing;
  e.target.textContent = STATE.playing ? "❚❚" : "▶";
  toast(STATE.playing ? "正在播放回访录音（模拟音轨联动）" : "已暂停播放");
});

document.getElementById("btnPushLeader").addEventListener("click", () => {
  toast("已通过企微/OA 卡片将《四要素上报卡》推送至越级投诉组长");
});

document.getElementById("btnReleaseCase").addEventListener("click", () => {
  toast("已记录审核放行留痕（Operator: 客体部审核员 · 规则快照 v3.0.0-sd）");
});

document.getElementById("auditModeSelect").addEventListener("change", (e) => {
  toast(`已切换审理口径模式：${e.target.value === "MIIT_EXTERNAL" ? "工信部外部直判" : "省内自查质检"}`);
});

document.getElementById("closeOverrideModal").addEventListener("click", closeOverrideModal);
document.getElementById("cancelOverride").addEventListener("click", closeOverrideModal);
document.getElementById("confirmOverride").addEventListener("click", () => {
  const detail = document.getElementById("overrideReasonDetail").value.trim();
  const reasonTag = document.getElementById("overrideReasonTag").value;
  if (!detail) {
    toast("请填写核实依据后再提交覆写留痕");
    return;
  }
  STATE.overrides[currentOverrideClause] = { reasonTag, detail };
  closeOverrideModal();
  renderPreAudit();
  toast(`条款 ${currentOverrideClause} 已完成人工覆写并写入审计留痕`);
});

// Initial Render
renderPreAudit();
renderCallback();
renderRules();
