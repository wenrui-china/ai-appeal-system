// AI+有责申诉预审与判责工作台 — 交互原型（支持 FastAPI 同端口实算 + 离线零构建降级）

const UI_VERSION = "20261227a";

const STATE = {
  view: "intake",
  rev: 1,
  track: "liability",
  scene: "MIIT_FOUR_ELEMENTS",
  auditMode: "MIIT_EXTERNAL",
  activeArtifactId: "art_1",
  activeTurnIdx: 0,
  playing: false,
  apiOnline: false,
  liveRuleMeta: null,
  liveEvalByRev: {}, // rev -> { deterministic_audit, liability_report }
  liveGoldenSet: null,
  overrides: {}, // clause_code -> { reasonTag, detail }
  // Real intake upload & 3-step result state
  intakeStep: "upload", // 'upload' | 'result'
  intakeAuditTab: "audit", // 'report' | 'audit' | 'liability'
  intakeReportFile: null,
  intakeArchiveFile: null,
  intakeAttachments: [], // [{ file, overrideType }]
  intakeAttTypes: [], // [{ code, label }]
  intakeResult: null,
  intakeAttFilter: "ALL",
  overrideTargetContext: "preaudit", // 'preaudit' | 'intake'
  switches: {
    policy_39_downgrade_4_2_1_with_substantive_liable: true,
    policy_04_sms_require_contract_and_penalty_inferred: true,
    policy_40_four_step_missing_evidence: true,
    enable_nanchang_custom_audit_rules: false,
  },
};

const CASE_PAYLOADS = {
  1: {
    case_id: "SD-202605-0088",
    province_code: "SD",
    rev_no: 1,
    business_handle_date: "2026-03-25",
    appeal_submitted_date: "2026-05-08",
    reinspection_loop: 2,
    extra_recalled: {
      "4-4-9": ["CHA:A-11", "CHB:B-14"],
      "4-4-6": ["CHA:A-11", "CHB:B-17"],
    },
    declared_indices: [1, 2, 3, 4, 5],
    report_text:
      "一、用户申诉原文：用户称 2026年3月25日办理副卡时，营业厅未经本人充分告知将原套餐由 2500 分钟更改为 1500 分钟新套餐，且无法改回。二、核查情况：经核查，用户号码 13812345678 于 2026-03-25 在中心营业厅办理业务，系统留存有电子协议（见附件1）、验证码确认记录（见附件2）及办理成功告知短信（见附件5）。另经查询快速投诉管理平台（见附件4），门店现场陈列告知书（见附件3）。",
    artifacts: [
      {
        artifact_id: "art_1",
        logical_index: 1,
        declared_name: "业务受理单与电子服务协议",
        status: "RECOGNIZED",
        content_types: ["ATT-AGR"],
        typography: "NOT_PROMINENT",
        has_typography_section: true,
        signature_state: "masked",
        extracted_elements: {
          agreement_name: "5G副卡与主套餐变更电子服务协议",
          signed_time: "2026-03-25 14:20:56",
          validity_period: "24个月",
        },
      },
      {
        artifact_id: "art_2",
        logical_index: 2,
        declared_name: "用户短信验证码确认记录",
        status: "RECOGNIZED",
        content_types: ["ATT-VER"],
        extracted_elements: {
          confirm_evidence_fulltext: "用户于2026-03-25 14:21:08通过短信验证码确认办理",
          user_confirm_voucher: "短信验证码确认回执（2026-03-25 14:21:08，完整匹配）",
        },
      },
      {
        artifact_id: "art_3",
        logical_index: 3,
        declared_name: "金融业务专席与告知书陈列照",
        status: "RECOGNIZED",
        content_types: ["ATT-FIN-SCENE"],
        extracted_elements: {
          notice_display: "柜台右侧可见蓝色封皮金融告知书",
        },
      },
      {
        artifact_id: "art_4",
        logical_index: 4,
        declared_name: "快速投诉管理平台短信截图",
        status: "RECOGNIZED",
        content_types: ["ATT-CON"],
        full_verbatim_text: "快速投诉管理平台内部工单轨迹截图，不含办理成功告知正文",
      },
      {
        artifact_id: "art_5",
        logical_index: 5,
        declared_name: "办理成功告知短信截图",
        status: "NOT_EXIST",
        content_types: ["ATT-SMS-OK"],
      },
    ],
    external_verifications: {
      SMS_COMPREHENSIVE_PLATFORM: {
        status: "HIT_MATCH",
        platform_name: "快速投诉管理平台",
        detail: "企业仅提供快速投诉管理平台截图，不可等同综合管理平台",
      },
      TARIFF_PUBLICITY: {
        status: "HIT_MATCH",
        platform_name: "省分资费报送库",
        detail: "2026年春季5G套餐资费公示已命中一致",
      },
    },
    observe_items: [
      {
        item: "首次回访未接通即登记阶段完成",
        weak_clue: "联系记录仅外呼1次未接通",
        reason_not_in_risk: "未进四通道召回集，按口径10暂非工信部抓手",
      },
    ],
  },
  2: {
    case_id: "SD-202605-0088",
    province_code: "SD",
    rev_no: 2,
    business_handle_date: "2026-03-25",
    appeal_submitted_date: "2026-05-08",
    reinspection_loop: 2,
    extra_recalled: {
      "4-4-9": ["CHA:A-11", "CHB:B-14"],
      "4-4-6": ["CHA:A-11", "CHB:B-17"],
    },
    declared_indices: [1, 2, 3, 4, 5],
    report_text:
      "一、用户申诉原文：用户称 2026年3月25日办理副卡时，营业厅未经本人充分告知将原套餐由 2500 分钟更改为 1500 分钟新套餐，且无法改回。二、核查情况：经核查，用户号码 138****5678 于 2026年3月25日 在中心营业厅办理业务，系统留存有电子协议（见附件1）、验证码确认记录（见附件2）及办理成功告知短信（见附件5）。另经查询省分综合管理平台（见附件4），下行告知短信完整可查；门店现场按规范设置金融专席并陈列告知书（见附件3）。",
    artifacts: [
      {
        artifact_id: "art_1",
        logical_index: 1,
        declared_name: "业务受理单与电子服务协议 (缓存复用)",
        status: "RECOGNIZED",
        content_types: ["ATT-AGR"],
        typography: "NOT_PROMINENT",
        has_typography_section: true,
        signature_state: "masked",
        extracted_elements: {
          agreement_name: "5G副卡与主套餐变更电子服务协议",
          signed_time: "2026-03-25 14:20:56",
          validity_period: "24个月",
        },
      },
      {
        artifact_id: "art_2",
        logical_index: 2,
        declared_name: "用户短信验证码确认记录 (缓存复用)",
        status: "RECOGNIZED",
        content_types: ["ATT-VER"],
        extracted_elements: {
          confirm_evidence_fulltext: "用户于2026-03-25 14:21:08通过短信验证码确认办理",
          user_confirm_voucher: "短信验证码确认回执（2026-03-25 14:21:08，完整匹配）",
        },
      },
      {
        artifact_id: "art_3",
        logical_index: 3,
        declared_name: "金融业务专席全景照与承诺书 (已补传)",
        status: "RECOGNIZED",
        content_types: ["ATT-FIN-SCENE"],
        extracted_elements: {
          finance_desk_sign: "营业厅金融业务专席标识牌清晰可见",
          notice_display: "柜台统一陈列金融风险告知书",
          channel_commitment: "渠道商合规营销承诺书已归档",
        },
      },
      {
        artifact_id: "art_4",
        logical_index: 4,
        declared_name: "省分综合管理平台短信查询截图 (已替换)",
        status: "RECOGNIZED",
        content_types: ["ATT-CON"],
        full_verbatim_text: "省分综合管理平台查得2026-03-25下行办理成功告知短信记录",
      },
      {
        artifact_id: "art_5",
        logical_index: 5,
        declared_name: "办理成功告知短信完整截图 (已补传)",
        status: "RECOGNIZED",
        content_types: ["ATT-SMS-OK"],
        extracted_elements: {
          enterprise_name: "中国移动通信集团山东有限公司",
          business_name: "5G畅享副卡及主套餐变更",
          tariff_standard: "59元/月（含1500分钟语音）",
          handle_time: "2026-03-25 14:21:12",
          channel: "中心营业厅",
          effective_expire_time: "2026-04-01生效，合约期24个月",
          unsubscribe_method: "发0000至10086或至营业厅办理",
          contract_period: "24个月",
          penalty_terms: "提前解约按剩余月数缴纳对应违约金",
        },
      },
    ],
    external_verifications: {
      SMS_COMPREHENSIVE_PLATFORM: {
        status: "HIT_MATCH",
        platform_name: "省分综合管理平台",
        detail: "综合管理平台查得下行告知短信且与附件5一致",
      },
      TARIFF_PUBLICITY: {
        status: "HIT_MATCH",
        platform_name: "省分资费报送库",
        detail: "2026年春季5G套餐资费公示已命中一致",
      },
    },
    observe_items: [
      {
        item: "首次回访未接通即登记阶段完成",
        weak_clue: "联系记录仅外呼1次未接通",
        reason_not_in_risk: "未进四通道召回集，按口径10暂非工信部抓手",
      },
    ],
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

function getEffectivePreAuditData(rev) {
  const fallback = REVISIONS[rev];
  const live = STATE.liveEvalByRev[rev];
  if (!live || !live.liability_report) {
    return { ...fallback, isLive: false };
  }
  const rep = live.liability_report;
  const fixByCode = {};
  [...fallback.liable, ...fallback.risk].forEach((x) => {
    fixByCode[x.code] = x.fix || x.gap || "";
  });

  const liable = (rep.liable_list || []).map((x) => ({
    code: x.clause_code,
    title: x.clause_text,
    channels: x.recall_channels || [],
    policies: x.policies_applied || [],
    facts: x.trigger_point || "",
    fix: fixByCode[x.clause_code] || "请对照条款缺失要素补传证明材料或评估内部整改。",
  }));

  const risk = (rep.risk_list || []).map((x) => ({
    code: x.clause_code,
    title: x.clause_text,
    channels: x.recall_channels || [],
    policies: x.policies_applied || [],
    facts: x.trigger_fact || "",
    gap: x.external_query_path || x.current_gap || "请人工复核补充核验依据。",
  }));

  const downgraded = (rep.process_log || [])
    .filter((p) => (p.policies_applied || []).some((tag) => tag.includes("POLICY-39")))
    .map((p) => ({
      code: p.clause_code,
      title: p.clause_text,
      policies: p.policies_applied || [],
      facts: p.trigger_facts || "",
    }));

  const observe = (rep.observe_pool || []).map((o) => ({
    item: o.item,
    clue: o.weak_clue,
    reason: o.reason_not_in_risk,
  }));

  const detAudit = (live.deterministic_audit || []).map((a) => ({
    id: a.rule_id,
    dim: "报告稽核 (API实时)",
    result: a.result,
    sev: a.rule_id === "RPT-09" ? "LOW" : "HIGH",
    summary: a.summary,
    fix: a.fix_suggestion || "",
  }));
  const detIds = new Set(detAudit.map((a) => a.id));
  const mergedAudit = [...detAudit, ...fallback.audit.filter((a) => !detIds.has(a.id))];

  return {
    ...fallback,
    isLive: true,
    overallSummaryLine: rep.overall_summary_line,
    liable,
    risk,
    downgraded,
    observe,
    audit: mergedAudit,
    directives: rep.reinspection_directives || [],
  };
}

function renderPreAudit() {
  const data = getEffectivePreAuditData(STATE.rev);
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
  const engineSourceNote = data.isLive
    ? `FastAPI 引擎实算 · ${STATE.liveRuleMeta?.version || "v3.0.0-sd"} · 契约校验通过 · 计数与表格行数 100% 一致`
    : "离线静态演示 · 契约校验通过 · 计数与表格行数 100% 一致 · 无「规则N」越权输出";
  banner.innerHTML = `
    <div>
      <strong>整体责任倾向：</strong>${tendency}
      <div style="font-size:11.5px;color:var(--text-sub);margin-top:2px">${engineSourceNote}</div>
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
      if (STATE.apiOnline) {
        evaluateCaseLive(STATE.rev, { withSse: false, silent: true });
      }
    });
  });

  const liveTiers = STATE.liveRuleMeta?.tier_distribution;
  const tiers = [
    { label: "S 级", count: liveTiers?.S ?? 10, color: "#b91c1c" },
    { label: "A 级", count: liveTiers?.A ?? 22, color: "#ea580c" },
    { label: "B 级", count: liveTiers?.B ?? 35, color: "#d97706" },
    { label: "C 级", count: liveTiers?.C ?? 6, color: "#2563eb" },
    { label: "D 级", count: liveTiers?.D ?? 43, color: "#0f766e" },
    { label: "E 级", count: liveTiers?.E ?? 23, color: "#94a3b8" },
  ];
  const maxTier = Math.max(...tiers.map((t) => t.count), 1);
  document.getElementById("tierBars").innerHTML = tiers
    .map(
      (t) => `
    <div class="tier-row">
      <strong class="mono">${t.label}</strong>
      <div class="tier-track"><div class="tier-fill" style="width:${Math.round((t.count / maxTier) * 100)}%;background:${t.color}"></div></div>
      <span class="mono" style="text-align:right">${t.count} 条</span>
    </div>`
    )
    .join("");

  const gs = STATE.liveGoldenSet;
  if (gs) {
    const passedCount = gs.case_results.filter((c) => c.passed).length;
    const gateBadge = document.getElementById("evalGateBadge");
    gateBadge.textContent = `CI/CD 门禁：${gs.gate_passed ? "PASS" : "BLOCKED"} (${passedCount}/${gs.total_cases})`;
    gateBadge.className = `badge ${gs.gate_passed ? "badge-jade" : "badge-crimson"}`;
    document.getElementById("kpiSaRecall").textContent = `${(gs.sa_recall * 100).toFixed(2)}%`;
    document.getElementById("kpiSaSub").textContent = `门禁阈值 ≥ 98.00% · 通道0 漏召回 ${gs.channel_0_misses}`;
    document.getElementById("kpiFpr").textContent = `${(gs.liable_fpr * 100).toFixed(2)}%`;
    document.getElementById("kpiFprSub").textContent = `门禁阈值 ≤ 10.00% · 报告契约违规 ${gs.contract_violations}`;
    document.getElementById("kpiRegPass").textContent = `${(gs.regression_pass_rate * 100).toFixed(2)}%`;
    document.getElementById("evalDatasetBadge").textContent = `${gs.dataset_version} (API实时)`;
  }

  const evalRows = gs
    ? gs.case_results.map((r) => ({
        id: r.eval_case_id,
        type: r.category === "REAL_SD" ? "真实山东" : "口径防回归",
        desc: r.description,
        liable: (r.predicted_liable || []).join(", ") || "—",
        risk: (r.predicted_risk || []).join(", ") || "—",
        ok: r.passed,
      }))
    : EVAL_CASES_PREVIEW;

  document.getElementById("evalTableWrap").innerHTML = `
    <table class="check-table">
      <thead><tr><th>用例 ID</th><th>类型</th><th>场景说明</th><th>实测有责</th><th>实测风险</th><th>状态</th></tr></thead>
      <tbody>
        ${evalRows
          .map(
            (r) => `
          <tr>
            <td class="mono">${r.id}</td>
            <td><span class="badge ${r.type === "真实山东" ? "badge-cobalt" : "badge-amber"}">${r.type}</span></td>
            <td>${r.desc}</td>
            <td class="mono">${r.liable}</td>
            <td class="mono">${r.risk}</td>
            <td><span class="badge ${r.ok ? "badge-jade" : "badge-crimson"}">${r.ok ? "PASS" : "FAIL"}</span></td>
          </tr>`
          )
          .join("")}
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

// ==================== LIVE FASTAPI + SSE INTEGRATION ====================
let activeSse = null;

function setApiStatusUi(online, meta = null) {
  STATE.apiOnline = online;
  const dot = document.getElementById("apiDot");
  const statusLine = document.getElementById("apiStatusLine");
  const verEl = document.getElementById("ruleVersionLabel");
  const shaEl = document.getElementById("ruleShaLine");
  if (online && meta) {
    dot.classList.remove("dot-offline");
    statusLine.textContent = "后端：FastAPI 实时联调 (同源)";
    verEl.textContent = meta.version || meta.rule_version || "v3.0.0-sd";
    const sha = meta.checksum_sha256 || "";
    if (sha.length >= 12) {
      shaEl.textContent = `SHA256: ${sha.slice(0, 8)}…${sha.slice(-4)}`;
    }
  } else {
    dot.classList.add("dot-offline");
    statusLine.textContent = "后端：离线演示模式 (Mock)";
  }
}

function runSseProgress(caseId, revNo) {
  return new Promise((resolve) => {
    if (activeSse) {
      activeSse.close();
      activeSse = null;
    }
    const bar = document.getElementById("sseProgressBar");
    const stageEl = document.getElementById("sseStageText");
    const pctEl = document.getElementById("ssePctText");
    const fillEl = document.getElementById("sseBarFill");
    bar.classList.remove("hidden");
    stageEl.textContent = `SSE 连接中 · ${caseId} (Rev ${revNo})…`;
    pctEl.textContent = "10%";
    fillEl.style.width = "10%";

    if (typeof EventSource === "undefined") {
      bar.classList.add("hidden");
      resolve();
      return;
    }

    const es = new EventSource(`/api/v1/cases/${encodeURIComponent(caseId)}/revisions/${revNo}/stream`);
    activeSse = es;

    const handleStage = (evt) => {
      try {
        const d = JSON.parse(evt.data);
        stageEl.textContent = `SSE [${evt.type}] · ${d.stage || ""}`;
        pctEl.textContent = `${d.progress ?? 0}%`;
        fillEl.style.width = `${d.progress ?? 0}%`;
      } catch (_) {}
    };

    es.addEventListener("evidence_ready", handleStage);
    es.addEventListener("audit_ready", handleStage);
    es.addEventListener("reinspection_triggered", handleStage);
    es.addEventListener("completed", (evt) => {
      handleStage(evt);
      es.close();
      activeSse = null;
      setTimeout(() => bar.classList.add("hidden"), 700);
      resolve();
    });
    es.onerror = () => {
      es.close();
      activeSse = null;
      bar.classList.add("hidden");
      resolve();
    };
  });
}

async function evaluateCaseLive(rev, { withSse = true, silent = false } = {}) {
  const basePayload = CASE_PAYLOADS[rev];
  if (!basePayload) return;
  const payload = {
    ...basePayload,
    audit_mode: STATE.auditMode,
    policy_switches_override: { ...STATE.switches },
  };
  try {
    const ssePromise = withSse ? runSseProgress(payload.case_id, rev) : Promise.resolve();
    const res = await fetch("/api/v1/cases/evaluate-deterministic", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    await ssePromise;
    STATE.liveEvalByRev[rev] = data;
    renderPreAudit();
    if (!silent) {
      const c = data.liability_report.counts;
      toast(`FastAPI 实算完成 (Rev ${rev})：有责 ${c.liable} · 风险 ${c.risk} · 观察 ${c.observe}`);
    }
  } catch (err) {
    if (!silent) toast(`实时引擎调用失败，已保持本地视图 (${err.message})`);
  }
}

async function loadGoldenSetLive({ silent = false } = {}) {
  try {
    const res = await fetch("/api/v1/eval/golden-set");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    STATE.liveGoldenSet = await res.json();
    renderRules();
    if (!silent) {
      toast(
        `Golden Set 门禁实测完成：${STATE.liveGoldenSet.total_cases} 案 · ${
          STATE.liveGoldenSet.gate_passed ? "PASS" : "BLOCKED"
        }`
      );
    }
  } catch (err) {
    if (!silent) toast(`离线门禁接口不可用 (${err.message})`);
  }
}

async function bootstrapLiveBackend() {
  if (window.location.protocol === "file:") {
    setApiStatusUi(false);
    return;
  }
  try {
    const res = await fetch("/api/v1/rules/active", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const meta = await res.json();
    if (meta.ui_version && meta.ui_version !== UI_VERSION && !sessionStorage.getItem("reloaded_" + meta.ui_version)) {
      sessionStorage.setItem("reloaded_" + meta.ui_version, "1");
      window.location.reload();
      return;
    }
    STATE.liveRuleMeta = meta;
    if (meta.policy_switches) {
      Object.keys(STATE.switches).forEach((k) => {
        if (k in meta.policy_switches) STATE.switches[k] = Boolean(meta.policy_switches[k]);
      });
    }
    setApiStatusUi(true, meta);
    const enabledCnt = meta.stats?.audit_rules_enabled_count ?? 188;
    const totalCnt = meta.stats?.audit_rules_count ?? 200;
    document.getElementById("kpiAuditEnabled").textContent = `${enabledCnt} / ${totalCnt}`;
    renderRules();
    await Promise.all([
      evaluateCaseLive(STATE.rev, { withSse: false, silent: true }),
      loadGoldenSetLive({ silent: true }),
      loadIntakeInitData(),
    ]);
  } catch (_) {
    setApiStatusUi(false);
  }
}

document.querySelectorAll(".rev-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    STATE.rev = Number(btn.dataset.rev);
    document.querySelectorAll(".rev-btn").forEach((b) => b.classList.toggle("active", b === btn));
    if (STATE.apiOnline) {
      evaluateCaseLive(STATE.rev, { withSse: true });
    } else {
      renderPreAudit();
      toast(STATE.rev === 2 ? "已切换至 Rev 2 补证增量重跑视图" : "已切换至 Rev 1 初稿视图");
    }
  });
});

document.getElementById("btnRunLiveEval").addEventListener("click", () => {
  if (!STATE.apiOnline) {
    toast("当前为离线静态模式，请通过 FastAPI 端口访问以启用实时引擎");
    return;
  }
  evaluateCaseLive(STATE.rev, { withSse: true });
});

document.getElementById("btnRunEvalGate").addEventListener("click", () => {
  if (!STATE.apiOnline) {
    toast("当前为离线静态模式，请通过 FastAPI 端口访问以实时重跑 18 案门禁");
    return;
  }
  loadGoldenSetLive();
});

document.querySelectorAll("#view-preaudit .mini-tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    STATE.track = btn.dataset.track;
    document.querySelectorAll("#view-preaudit .mini-tab").forEach((b) => b.classList.toggle("active", b === btn));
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
  STATE.auditMode = e.target.value;
  toast(`已切换审理口径模式：${e.target.value === "MIIT_EXTERNAL" ? "工信部外部直判" : "省内自查质检"}`);
  if (STATE.apiOnline) {
    evaluateCaseLive(STATE.rev, { withSse: false, silent: true });
  }
});

document.getElementById("closeOverrideModal").addEventListener("click", closeOverrideModal);
document.getElementById("cancelOverride").addEventListener("click", closeOverrideModal);
document.getElementById("confirmOverride").addEventListener("click", async () => {
  const detail = document.getElementById("overrideReasonDetail").value.trim();
  const reasonTag = document.getElementById("overrideReasonTag").value;
  if (!detail) {
    toast("请填写核实依据后再提交覆写留痕");
    return;
  }
  const targetCode = currentOverrideClause;
  if (STATE.overrideTargetContext === "intake" && STATE.intakeResult) {
    try {
      const cid = STATE.intakeResult.case_id;
      const res = await fetch(`/api/v1/cases/${encodeURIComponent(cid)}/overrides`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target_code: targetCode, reason_tag: reasonTag, reason_detail: detail }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const saved = await res.json();
      STATE.intakeResult.overrides = [saved, ...(STATE.intakeResult.overrides || [])];
      closeOverrideModal();
      renderIntakeResult();
      toast(`条款 ${targetCode} 人工覆写已持久化写入 SQLite`);
    } catch (err) {
      toast(`保存覆写失败：${err.message}`);
    }
    return;
  }
  STATE.overrides[targetCode] = { reasonTag, detail };
  closeOverrideModal();
  renderPreAudit();
  toast(`条款 ${targetCode} 已完成人工覆写并写入审计留痕`);
});

// ==================== REAL CASE UPLOAD & PER-ATTACHMENT AUDIT UI ====================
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

function renderStagedFiles() {
  const rptChip = document.getElementById("selectedReportChip");
  if (STATE.intakeReportFile) {
    rptChip.classList.remove("hidden");
    rptChip.innerHTML = `已选正文：<span>${escHtml(STATE.intakeReportFile.name)}</span> <span class="mono">(${fmtSize(STATE.intakeReportFile.size)})</span>`;
  } else {
    rptChip.classList.add("hidden");
  }

  const arcChip = document.getElementById("selectedArchiveChip");
  if (STATE.intakeArchiveFile) {
    arcChip.classList.remove("hidden");
    arcChip.innerHTML = `已选压缩包：<span>${escHtml(STATE.intakeArchiveFile.name)}</span> <span class="mono">(${fmtSize(STATE.intakeArchiveFile.size)})</span>`;
  } else {
    arcChip.classList.add("hidden");
  }

  const wrap = document.getElementById("stagedAttWrap");
  const list = document.getElementById("stagedAttList");
  const hint = document.getElementById("attCountHint");
  if (STATE.intakeAttachments.length === 0) {
    wrap.classList.add("hidden");
    hint.textContent = "";
    return;
  }
  hint.textContent = `已额外补充 ${STATE.intakeAttachments.length} 个散件`;
  wrap.classList.remove("hidden");
  const typeOpts = [
    `<option value="AUTO">自动识别类型 (推荐)</option>`,
    ...STATE.intakeAttTypes.map((t) => `<option value="${escHtml(t.code)}">${escHtml(t.code)} · ${escHtml(t.label)}</option>`),
  ].join("");

  list.innerHTML = STATE.intakeAttachments
    .map(
      (item, idx) => `
      <div class="staged-row">
        <div><strong>${idx + 1}. ${escHtml(item.file.name)}</strong> <span class="mono" style="color:var(--text-faint)">(${fmtSize(item.file.size)})</span></div>
        <select data-att-type-idx="${idx}">${typeOpts}</select>
        <button type="button" class="override-btn" data-att-del-idx="${idx}">移除</button>
      </div>`
    )
    .join("");

  list.querySelectorAll("select[data-att-type-idx]").forEach((sel) => {
    const idx = Number(sel.dataset.attTypeIdx);
    sel.value = STATE.intakeAttachments[idx].overrideType || "AUTO";
    sel.addEventListener("change", () => {
      STATE.intakeAttachments[idx].overrideType = sel.value;
    });
  });
  list.querySelectorAll("button[data-att-del-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      STATE.intakeAttachments.splice(Number(btn.dataset.attDelIdx), 1);
      renderStagedFiles();
    });
  });
}

function addAttachmentFiles(fileList) {
  Array.from(fileList || []).forEach((f) => {
    STATE.intakeAttachments.push({ file: f, overrideType: "AUTO" });
  });
  renderStagedFiles();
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
      ${r.fix_suggestion ? `<div style="margin-top:4px;color:var(--ink-rail)"><strong>整改建议：</strong>${escHtml(r.fix_suggestion)}</div>` : ""}
      ${r.status === "FAIL" || r.status === "PENDING_VERIFY" ? clausesHtml : ""}
    </div>`;
}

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
  document.getElementById("auditTabLiability").classList.toggle("hidden", tab !== "liability");
}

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
  document.getElementById("auditResultCasePill").textContent = `${data.case_id} · ${data.rule_package_version || "v3.0.0-sd"}`;

  // 1. Hero Conclusion Card (Reference Top Banner)
  const concCls =
    agg.conclusion === "FAIL"
      ? "audit-conclusion-fail"
      : agg.conclusion === "PENDING"
      ? "audit-conclusion-pending"
      : "audit-conclusion-pass";
  const concIcon = agg.conclusion === "FAIL" ? "✕" : agg.conclusion === "PENDING" ? "!" : "✓";
  const heroSub =
    agg.core_issue_count > 0
      ? `基于规则引擎与本地解析双重核验，发现 <strong>${agg.core_issue_count} 项核心问题</strong>`
      : agg.pending_count > 0
      ? `未检出阻断性违规，但存在 <strong style="color:#d97706">${agg.pending_count} 项待人工复核</strong>`
      : `基于规则引擎与本地解析双重核验，<strong style="color:#16a34a">全部核验项均正常通过</strong>`;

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
          <ellipse cx="36" cy="64" rx="20" ry="4" fill="#bfdbfe" opacity="0.65"/>
          <rect x="14" y="14" width="44" height="40" rx="18" fill="url(#botBody)" stroke="#93c5fd" stroke-width="2"/>
          <rect x="21" y="23" width="30" height="20" rx="10" fill="url(#botScreen)"/>
          <circle cx="30" cy="33" r="3.5" fill="#38bdf8"/>
          <circle cx="42" cy="33" r="3.5" fill="#38bdf8"/>
          <circle cx="36" cy="10" r="3.5" fill="#1677ff"/>
          <path d="M36 13.5V15" stroke="#1677ff" stroke-width="2"/>
        </svg>
      </div>
      <div>
        <div class="audit-hero-title-row">
          <span>AI稽核结论：</span>
          <span class="${concCls}">${escHtml(agg.conclusion_label)} <span class="audit-conclusion-icon">${concIcon}</span></span>
        </div>
        <div class="audit-hero-sub">${heroSub}</div>
        <div class="audit-hero-hint">请按下方 A/B/C/D 聚合问题清单与处理建议完善举证后重新提交</div>
      </div>
    </div>
    <div class="audit-hero-metrics">
      <div class="audit-metric-item">
        <span class="audit-metric-icon am-red">!</span>
        <div>
          <div class="audit-metric-label">核心问题</div>
          <div class="audit-metric-val">${agg.core_issue_count} 项</div>
        </div>
      </div>
      <div class="audit-metric-item">
        <span class="audit-metric-icon am-green">☎</span>
        <div>
          <div class="audit-metric-label">关联号码</div>
          <div class="audit-metric-val mono">${escHtml(agg.related_phone || "-")}</div>
        </div>
      </div>
      <div class="audit-metric-item">
        <span class="audit-metric-icon am-teal">📅</span>
        <div>
          <div class="audit-metric-label">涉及月份</div>
          <div class="audit-metric-val">${escHtml(agg.involved_month || "-")}</div>
        </div>
      </div>
      <div class="audit-metric-item">
        <span class="audit-metric-icon am-blue">✓</span>
        <div>
          <div class="audit-metric-label">报告置信度</div>
          <div class="audit-metric-val">${agg.confidence_score ?? 87}% <span class="conf-tag">${escHtml(agg.confidence_label || "较高")}</span></div>
        </div>
      </div>
    </div>
  `;

  // 2. Aggregated Summary Callout Box (稽核结果)
  document.getElementById("auditSummaryCallout").innerHTML = `
    <div class="audit-summary-head">
      <span class="audit-sec-icon">▤</span>
      <span>稽核结果</span>
    </div>
    <div class="audit-summary-headline">${escHtml(agg.headline)}</div>
    <ul class="audit-summary-list">
      ${(agg.summary_bullets || [])
        .map(
          (b) => `
        <li>
          <span class="summary-dot ${b.count > 0 ? "has-err" : ""}"></span>
          <div><strong>${escHtml(b.title)}：</strong>${escHtml(b.text)}</div>
        </li>`
        )
        .join("")}
    </ul>
  `;

  // 3. Section A: 报告稽核结果
  const rpt = data.report_audit || {};
  const rptRules = rpt.rules || [];
  const rptFailCnt = rptRules.filter((r) => r.status === "FAIL").length;
  document.getElementById("secABadge").textContent = `共 ${rptRules.length} 项 · 异常 ${rptFailCnt} 项`;
  document.getElementById("sectionABody").innerHTML = rptRules
    .map((r, idx) => {
      let resHtml = `<span class="status-pill status-ok">✓ 正常</span>`;
      if (r.status === "FAIL") {
        resHtml = `
          <span class="status-pill status-err">✕ 异常</span>
          <ul class="audit-issue-list">
            <li><span class="issue-dot-err">•</span><div>${escHtml(r.reason)}${r.fix_suggestion ? ` <span style="color:#64748b">（建议：${escHtml(r.fix_suggestion)}）</span>` : ""}</div></li>
          </ul>`;
      } else if (r.status === "PENDING_VERIFY") {
        resHtml = `
          <span class="status-pill status-warn">! 待核</span>
          <ul class="audit-issue-list">
            <li><span class="issue-dot-warn">•</span><div>${escHtml(r.reason)}</div></li>
          </ul>`;
      }
      return `
        <tr>
          <td class="audit-td-num">${idx + 1}</td>
          <td><strong>${escHtml(r.rule_name)}</strong> <span class="mono" style="font-size:11px;color:#94a3b8">${escHtml(r.rule_id)}</span></td>
          <td class="audit-td-center">${prioChipHtml(r.severity)}</td>
          <td>${resHtml}</td>
        </tr>`;
    })
    .join("");

  // 4. Section B: 单个附件稽核结果 (Aggregated 1 Row Per Attachment!)
  const allAtts = data.attachment_audits || [];
  const attById = {};
  allAtts.forEach((a) => { attById[a.file_id] = a; });
  const filteredAtts = allAtts.filter((a) =>
    STATE.intakeAttFilter === "ALL" ? true : a.overall_status === STATE.intakeAttFilter
  );
  const attFailTotal = allAtts.filter((a) => a.overall_status === "NON_COMPLIANT").length;
  const attPendingTotal = allAtts.filter((a) => a.overall_status === "RISK_PENDING").length;
  document.getElementById("secBBadge").textContent = `共 ${allAtts.length} 份附件 · 异常 ${attFailTotal} · 待核 ${attPendingTotal}`;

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
          iconHtml = `<span class="att-file-badge att-badge-pdf" data-lightbox-src="${prevUrl}" data-lightbox-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-lightbox-meta="${escHtml(metaTxt)}" title="点击放大预览 PDF 首页">PDF</span>`;
          nameBtnHtml = `<button type="button" class="att-link-btn" data-lightbox-src="${prevUrl}" data-lightbox-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-lightbox-meta="${escHtml(metaTxt)}" title="点击放大预览 PDF 首页">${escHtml(a.original_filename)}</button>`;
        } else if (isAudio) {
          iconHtml = `<span class="att-file-badge att-badge-audio" data-audio-src="${rawUrl}" data-audio-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-audio-meta="${escHtml(a.audio_info?.summary || "")}" data-audio-text="${escHtml(a.extracted_text || "")}" title="点击试听录音">🔊</span>`;
          nameBtnHtml = `<button type="button" class="att-link-btn" data-audio-src="${rawUrl}" data-audio-title="${escHtml(`附件${a.logical_index} · ${a.original_filename}`)}" data-audio-meta="${escHtml(a.audio_info?.summary || "")}" data-audio-text="${escHtml(a.extracted_text || "")}" title="点击试听录音">${escHtml(a.original_filename)}</button>`;
        } else {
          iconHtml = `<span class="att-file-badge att-badge-doc">DOC</span>`;
          nameBtnHtml = `<span style="font-weight:600;color:#1d4ed8">${escHtml(a.original_filename)}</span>`;
        }

        // Aggregated issues (fallback to rules for old SQLite cases)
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

        let resultCellHtml = `<span class="status-pill status-ok">✓ 正常</span>`;
        if (a.overall_status === "NON_COMPLIANT") {
          resultCellHtml = `
            <span class="status-pill status-err">✕ 异常</span>
            <ul class="audit-issue-list">
              ${failIssues
                .map((iss) => {
                  const clauseTags = (iss.mapped_clauses || [])
                    .map((c) => `<span class="badge badge-crimson mono" style="margin-left:4px;font-size:10.5px">${escHtml(c.clause_code)}</span>`)
                    .join("");
                  return `<li><span class="issue-dot-err">•</span>${sevMiniHtml(iss.severity)}<div>${escHtml(iss.summary)}${clauseTags}</div></li>`;
                })
                .join("")}
            </ul>`;
        } else if (a.overall_status === "RISK_PENDING") {
          resultCellHtml = `
            <span class="status-pill status-warn">! 待核</span>
            <ul class="audit-issue-list">
              ${pendingIssues
                .slice(0, 4)
                .map((iss) => `<li><span class="issue-dot-warn">•</span>${sevMiniHtml(iss.severity)}<div>${escHtml(iss.summary)}</div></li>`)
                .join("")}
              ${pendingIssues.length > 4 ? `<li style="color:#64748b">… 另有 ${pendingIssues.length - 4} 项待核要点（展开下方详情查看）</li>` : ""}
            </ul>`;
        }

        // Compact collapsible drawer for OCR text / audio / all rules
        const detailMeta = [
          `${a.att_type} · ${a.att_type_label}`,
          `引擎：${a.parse_engine}`,
          a.image_quality ? `${a.image_quality.width}×${a.image_quality.height}px` : fmtSize(a.size_bytes),
        ].join(" ｜ ");
        const drawerHtml = `
          <details class="att-detail-disclosure">
            <summary>查看识别内容与全部规则 (${a.counts?.total ?? (a.rules || []).length} 条)</summary>
            <div class="att-detail-drawer">
              <div class="mono" style="font-size:11px;color:#64748b">${escHtml(detailMeta)}</div>
              ${a.extracted_text ? `<pre class="parsed-text-box" style="max-height:140px">${escHtml(a.extracted_text)}</pre>` : ""}
              ${(a.notes || []).length ? `<div class="att-note-list">${a.notes.map((n) => `<div>• ${escHtml(n)}</div>`).join("")}</div>` : ""}
              <div style="display:flex;flex-direction:column;gap:5px">${(a.rules || []).map(renderRuleItemHtml).join("")}</div>
            </div>
          </details>`;

        return `
          <tr>
            <td class="audit-td-num">${a.logical_index}</td>
            <td>
              <div class="att-name-cell">
                ${iconHtml}
                <div>
                  ${nameBtnHtml}
                  <div class="mono" style="font-size:10.5px;color:#94a3b8;margin-top:2px">${escHtml(a.att_type)} · ${escHtml(a.att_type_label)}</div>
                </div>
              </div>
            </td>
            <td class="att-proof-dir">${escHtml(inferFallbackProofDir(a))}</td>
            <td>${resultCellHtml}${drawerHtml}</td>
          </tr>`;
      })
      .join("");
    bindPreviewTriggers(secBBody);
  }

  // 5. Section C: 附件一致性稽核
  const consList = data.cross_consistency_audits || [];
  const consFailCnt = consList.filter((c) => c.status === "FAIL").length;
  document.getElementById("secCBadge").textContent = `共 ${consList.length} 项 · 异常 ${consFailCnt} 项`;
  const secCBody = document.getElementById("sectionCBody");
  if (!consList.length) {
    secCBody.innerHTML = `<tr><td colspan="5" style="text-align:center;color:var(--text-sub);padding:18px">当前工单暂无跨附件一致性比对项（重新上传可触发全量跨附件一致性核验）。</td></tr>`;
  } else {
    secCBody.innerHTML = consList
      .map((item, idx) => {
        let resHtml = `<span class="status-pill status-ok">✓ 正常</span>`;
        if (item.status === "FAIL") {
          const issLines = (item.issues && item.issues.length ? item.issues : [item.detail])
            .map((t) => `<li><span class="issue-dot-err">•</span><div>${escHtml(t)}</div></li>`)
            .join("");
          resHtml = `<span class="status-pill status-err">✕ 异常</span><ul class="audit-issue-list">${issLines}</ul>`;
        } else if (item.status === "PENDING_VERIFY") {
          resHtml = `<span class="status-pill status-warn">! 待核</span><ul class="audit-issue-list"><li><span class="issue-dot-warn">•</span><div>${escHtml(item.detail)}</div></li></ul>`;
        }
        return `
          <tr>
            <td class="audit-td-num">${item.seq || idx + 1}</td>
            <td><strong>${escHtml(item.check_point)}</strong></td>
            <td>${renderInvolvedAttachmentsHtml(item.involved_attachments, data.case_id, attById)}</td>
            <td class="audit-td-center">${prioChipHtml(item.priority)}</td>
            <td>${resHtml}</td>
          </tr>`;
      })
      .join("");
    bindPreviewTriggers(secCBody);
  }

  // 6. Section D: 跨附件逻辑检查
  const logicList = data.cross_logic_audits || [];
  const logicFailCnt = logicList.filter((d) => d.status === "FAIL").length;
  document.getElementById("secDBadge").textContent = `共 ${logicList.length} 项 · 异常 ${logicFailCnt} 项`;
  const secDBody = document.getElementById("sectionDBody");
  if (!logicList.length) {
    secDBody.innerHTML = `<tr><td colspan="5" style="text-align:center;color:var(--text-sub);padding:18px">当前工单暂无跨附件逻辑检查项（重新上传可触发全量跨附件逻辑校验）。</td></tr>`;
  } else {
    secDBody.innerHTML = logicList
      .map((item, idx) => {
        let resHtml = `<span class="status-pill status-ok">✓ 正常</span>`;
        if (item.status === "FAIL") {
          const issLines = (item.issues && item.issues.length ? item.issues : [item.detail])
            .map((t) => `<li><span class="issue-dot-err">•</span><div>${escHtml(t)}</div></li>`)
            .join("");
          resHtml = `<span class="status-pill status-err">✕ 异常</span><ul class="audit-issue-list">${issLines}</ul>`;
        } else if (item.status === "PENDING_VERIFY") {
          resHtml = `<span class="status-pill status-warn">! 待核</span><ul class="audit-issue-list"><li><span class="issue-dot-warn">•</span><div>${escHtml(item.detail)}</div></li></ul>`;
        }
        return `
          <tr>
            <td class="audit-td-num">${item.seq || idx + 1}</td>
            <td><strong>${escHtml(item.check_point)}</strong></td>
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

  // 8. Tab 3: M3 139条款 AI判责详情 + persistent overrides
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
          <button class="override-btn" data-intake-override="${escHtml(x.clause_code)}">${ov ? "追加覆写" : "人工覆写"}</button>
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
    btn.addEventListener("click", () => {
      STATE.overrideTargetContext = "intake";
      openOverrideModal(btn.dataset.intakeOverride);
    });
  });
}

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

async function loadIntakeInitData() {
  try {
    const [typesRes] = await Promise.all([
      fetch("/api/v1/intake/attachment-types"),
      refreshHistoryCases(),
    ]);
    if (typesRes.ok) {
      const td = await typesRes.json();
      STATE.intakeAttTypes = td.types || [];
      renderStagedFiles();
    }
  } catch (_) {}
}

// Wire upload drag & drop + click handlers
(function wireIntakeControls() {
  const rptInput = document.getElementById("inputReportFile");
  const arcInput = document.getElementById("inputArchiveFile");
  const attInput = document.getElementById("inputAttFiles");
  const rptZone = document.getElementById("reportDropzone");
  const arcZone = document.getElementById("archiveDropzone");

  document.getElementById("btnPickReport").addEventListener("click", () => rptInput.click());
  document.getElementById("btnPickArchive").addEventListener("click", () => arcInput.click());
  document.getElementById("btnPickAtts").addEventListener("click", () => attInput.click());
  document.getElementById("btnClearAtts").addEventListener("click", () => {
    STATE.intakeAttachments = [];
    renderStagedFiles();
  });

  rptInput.addEventListener("change", () => {
    if (rptInput.files && rptInput.files[0]) {
      STATE.intakeReportFile = rptInput.files[0];
      renderStagedFiles();
    }
  });
  arcInput.addEventListener("change", () => {
    if (arcInput.files && arcInput.files[0]) {
      STATE.intakeArchiveFile = arcInput.files[0];
      renderStagedFiles();
    }
  });
  attInput.addEventListener("change", () => {
    addAttachmentFiles(attInput.files);
    attInput.value = "";
  });

  const isArchiveName = (name) => /\.(zip|rar|7z|tar|tgz|tar\.gz|gz)$/i.test(name || "");

  [
    [rptZone, (files) => { if (files[0]) { STATE.intakeReportFile = files[0]; renderStagedFiles(); } }],
    [
      arcZone,
      (files) => {
        const arr = Array.from(files || []);
        const arc = arr.find((f) => isArchiveName(f.name));
        if (arc) {
          STATE.intakeArchiveFile = arc;
          const rest = arr.filter((f) => f !== arc);
          if (rest.length) addAttachmentFiles(rest);
          renderStagedFiles();
        } else {
          addAttachmentFiles(arr);
        }
      },
    ],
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

  document.getElementById("btnGotoLiabilityTab").addEventListener("click", () => {
    switchAuditTab("liability");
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

  document.getElementById("closeAudioPreviewModal").addEventListener("click", closeAudioPreviewModal);
  document.getElementById("audioPreviewModal").addEventListener("click", (e) => {
    if (e.target.id === "audioPreviewModal") closeAudioPreviewModal();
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

  // Restore saved VLM/ASR endpoints from localStorage
  ["cfgVlmUrl", "cfgVlmModel", "cfgAsrUrl", "cfgAsrModel"].forEach((id) => {
    const saved = localStorage.getItem(`appeal_${id}`);
    if (saved) document.getElementById(id).value = saved;
  });

  let progressTimer = null;
  let progressStartMs = 0;

  document.getElementById("btnCloseProgressModal").addEventListener("click", () => {
    document.getElementById("intakeProgressModal").classList.add("hidden");
  });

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

  async function consumeUploadSseStream(fd) {
    const res = await fetch("/api/v1/cases/upload-and-audit-stream", { method: "POST", body: fd });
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

  document.getElementById("btnSubmitUpload").addEventListener("click", async () => {
    if (!STATE.apiOnline) {
      toast("请通过 FastAPI 服务端口访问以启用真实文件解析");
      return;
    }
    if (!STATE.intakeReportFile) {
      toast("请先选择 1 份 Word 申诉正文文档");
      return;
    }
    if (!STATE.intakeArchiveFile && STATE.intakeAttachments.length === 0) {
      toast("请先选择 1 份全部凭证压缩包（ZIP/RAR/7Z）");
      return;
    }
    const btn = document.getElementById("btnSubmitUpload");
    btn.disabled = true;
    btn.textContent = "解析进行中…";

    const archiveDesc = STATE.intakeArchiveFile ? ` + ${STATE.intakeArchiveFile.name}` : "";
    resetIntakeProgress(`正在上传「${STATE.intakeReportFile.name}${archiveDesc}」至预审引擎…`);

    try {
      const fd = new FormData();
      fd.append("report_file", STATE.intakeReportFile);
      if (STATE.intakeArchiveFile) {
        fd.append("evidence_archive", STATE.intakeArchiveFile);
      }
      const typeOverrides = {};
      STATE.intakeAttachments.forEach((item) => {
        fd.append("attachments", item.file);
        if (item.overrideType && item.overrideType !== "AUTO") {
          typeOverrides[item.file.name] = item.overrideType;
        }
      });
      fd.append("attachment_types_json", JSON.stringify(typeOverrides));
      fd.append("case_id", document.getElementById("inputCaseId").value.trim());
      fd.append("business_handle_date", document.getElementById("inputHandleDate").value);
      fd.append("appeal_submitted_date", document.getElementById("inputAppealDate").value);
      fd.append("audit_mode", STATE.auditMode);

      const vlmUrl = document.getElementById("cfgVlmUrl").value.trim();
      const vlmModel = document.getElementById("cfgVlmModel").value.trim();
      const vlmKey = document.getElementById("cfgVlmKey").value.trim();
      const asrUrl = document.getElementById("cfgAsrUrl").value.trim();
      const asrModel = document.getElementById("cfgAsrModel").value.trim();
      const asrKey = document.getElementById("cfgAsrKey").value.trim();
      localStorage.setItem("appeal_cfgVlmUrl", vlmUrl);
      localStorage.setItem("appeal_cfgVlmModel", vlmModel);
      localStorage.setItem("appeal_cfgAsrUrl", asrUrl);
      localStorage.setItem("appeal_cfgAsrModel", asrModel);

      fd.append("vlm_base_url", vlmUrl);
      fd.append("vlm_model", vlmModel);
      fd.append("vlm_api_key", vlmKey);
      fd.append("asr_base_url", asrUrl);
      fd.append("asr_model", asrModel);
      fd.append("asr_api_key", asrKey);

      STATE.intakeResult = await consumeUploadSseStream(fd);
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
      btn.textContent = "开始读取分析并生成稽核报告";
    }
  });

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
    if (e.key === "Escape" && !modal.classList.contains("hidden")) {
      closeImageLightbox();
    }
  });
})();

// Ensure PreAudit override sets context back to preaudit
const _origOpenOverride = openOverrideModal;
openOverrideModal = function (clauseCode) {
  if (STATE.view !== "intake") STATE.overrideTargetContext = "preaudit";
  _origOpenOverride(clauseCode);
};

// Initial Render + Live Backend Bootstrap
renderPreAudit();
renderCallback();
renderRules();
bootstrapLiveBackend();
