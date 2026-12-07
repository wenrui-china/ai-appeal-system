-- =============================================================================
-- Migration: 0001_init_core_schema.sql
-- Description: AI+有责申诉预审与判责系统 12 张核心 PostgreSQL 表结构
-- Dialect: PostgreSQL 15+ (兼容达梦 DM8 / 人大金仓 KingbaseES PG 模式)
-- =============================================================================

BEGIN;

-- =============================================================================
-- 一、三层多省规则中心表 (L1 全国底座 + L2 省分基线包)
-- =============================================================================

CREATE TABLE IF NOT EXISTS rule_baseline_package (
    package_id          VARCHAR(64) PRIMARY KEY,
    province_code       VARCHAR(16) NOT NULL,            -- 'NATIONAL' 为全国底座，如 'SD', 'JX'
    parent_package_id   VARCHAR(64) REFERENCES rule_baseline_package(package_id),
    version             VARCHAR(32) NOT NULL,            -- 如 'v2.0.0', 'v3.0.0-sd'
    status              VARCHAR(16) NOT NULL CHECK (status IN ('DRAFT','EVALUATING','CANARY','ACTIVE','ARCHIVED')),
    checksum_sha256     VARCHAR(64),
    eval_gate_passed    BOOLEAN NOT NULL DEFAULT FALSE,
    last_eval_run_id    VARCHAR(64),
    hotwords_json       JSONB NOT NULL DEFAULT '[]'::jsonb,
    policy_switches     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by          VARCHAR(64) NOT NULL,
    approved_by         VARCHAR(64),
    published_at        TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (province_code, version)
);

-- 139 条款主表（双主键：编号N + 子键解决编号29重号 + 展示条款码）
CREATE TABLE IF NOT EXISTS rule_clause_def (
    id                  BIGSERIAL PRIMARY KEY,
    package_id          VARCHAR(64) NOT NULL REFERENCES rule_baseline_package(package_id) ON DELETE CASCADE,
    clause_no_n         INT NOT NULL,
    clause_sub_key      VARCHAR(8) NOT NULL DEFAULT 'A', -- 编号29拆分: 29-A(4-4-6), 29-B(4-4-7)
    clause_code         VARCHAR(16) NOT NULL,
    l1_category         VARCHAR(32) NOT NULL,
    l2_category         VARCHAR(64) NOT NULL,
    clause_text         TEXT NOT NULL,
    severity_tier       CHAR(1) NOT NULL CHECK (severity_tier IN ('S','A','B','C','D','E')),
    ext_miit_freq       INT NOT NULL DEFAULT 0,          -- 仅外部工信部直判频次 (口径21)
    total_db_freq       INT NOT NULL DEFAULT 0,
    is_burden_reversed  BOOLEAN NOT NULL DEFAULT FALSE,  -- 口径29: 严格仅限 4-4-6/7/9/10
    is_compound_clause  BOOLEAN NOT NULL DEFAULT FALSE,  -- 口径27: 复合条款逐要素拆解
    policy_40_enabled   BOOLEAN NOT NULL DEFAULT FALSE,  -- 口径40: 四步判据适用6条
    sub_elements_json   JSONB NOT NULL DEFAULT '[]'::jsonb,
    time_threshold_dsl  JSONB NOT NULL DEFAULT '{}'::jsonb,
    mounted_rules_json  JSONB NOT NULL DEFAULT '[]'::jsonb,
    enabled             BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (package_id, clause_no_n, clause_sub_key),
    UNIQUE (package_id, clause_code)
);
CREATE INDEX IF NOT EXISTS idx_clause_pkg_tier ON rule_clause_def (package_id, severity_tier);

-- 200 条提交前材料/报告稽核规则表
CREATE TABLE IF NOT EXISTS rule_audit_item_def (
    id                  BIGSERIAL PRIMARY KEY,
    package_id          VARCHAR(64) NOT NULL REFERENCES rule_baseline_package(package_id) ON DELETE CASCADE,
    rule_id             VARCHAR(32) NOT NULL,
    dimension           VARCHAR(32) NOT NULL CHECK (dimension IN ('SINGLE_ATT','CROSS_LOGIC','CROSS_CONSISTENCY','REPORT')),
    layer_scope         VARCHAR(24) NOT NULL DEFAULT 'L1_NATIONAL' CHECK (layer_scope IN ('L1_NATIONAL','L2_PROVINCE_CUSTOM')),
    target_att_codes    JSONB NOT NULL DEFAULT '[]'::jsonb,
    rule_name           VARCHAR(256) NOT NULL,
    check_prompt        TEXT NOT NULL,
    check_detail        TEXT,
    execution_engine    VARCHAR(24) NOT NULL CHECK (execution_engine IN ('DETERMINISTIC','VLM_VISUAL','LLM_SEMANTIC','HYBRID')),
    deterministic_expr  TEXT,
    severity_raw        VARCHAR(16),
    severity_effective  VARCHAR(8) NOT NULL CHECK (severity_effective IN ('HIGH','MEDIUM','LOW')),
    source_raw          VARCHAR(64),
    mapped_clause_codes JSONB NOT NULL DEFAULT '[]'::jsonb,
    enabled             BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (package_id, rule_id)
);

-- 41 执行口径 + 21 豁免边界 + 四通道召回定义表
CREATE TABLE IF NOT EXISTS rule_policy_exemption_def (
    id                  BIGSERIAL PRIMARY KEY,
    package_id          VARCHAR(64) NOT NULL REFERENCES rule_baseline_package(package_id) ON DELETE CASCADE,
    entry_type          VARCHAR(24) NOT NULL CHECK (entry_type IN ('POLICY','EXEMPTION','CHANNEL_0','CHANNEL_A','CHANNEL_B','CHANNEL_C')),
    entry_code          VARCHAR(32) NOT NULL,
    title               VARCHAR(256) NOT NULL,
    content_dsl         JSONB NOT NULL,
    confidence_level    VARCHAR(16) CHECK (confidence_level IN ('CONFIRMED','INFERRED','OBSERVED')),
    affected_clauses    JSONB NOT NULL DEFAULT '[]'::jsonb,
    strict_boundary     TEXT,
    priority            INT NOT NULL DEFAULT 100,
    enabled             BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (package_id, entry_type, entry_code)
);

-- =============================================================================
-- 二、工单、多轮版本与统一证据层表
-- =============================================================================

CREATE TABLE IF NOT EXISTS appeal_case (
    case_id                 VARCHAR(64) PRIMARY KEY,
    external_ticket_no      VARCHAR(64),
    province_code           VARCHAR(16) NOT NULL,
    city_code               VARCHAR(32),
    team_id                 VARCHAR(64),
    owner_user_id           VARCHAR(64) NOT NULL,
    source_channel          VARCHAR(16) NOT NULL CHECK (source_channel IN ('MIIT','HQ_80','PROV_10086')),
    category_l1             VARCHAR(64),
    category_l2             VARCHAR(64),
    category_l3             VARCHAR(64),
    audit_mode              VARCHAR(20) NOT NULL DEFAULT 'MIIT_EXTERNAL' CHECK (audit_mode IN ('MIIT_EXTERNAL','PROV_SELF_CHECK')),
    key_timestamps          JSONB NOT NULL DEFAULT '{}'::jsonb,
    dispute_branches        JSONB NOT NULL DEFAULT '[]'::jsonb,  -- 口径35 六分支根节点与依赖图
    dispute_granularity     VARCHAR(32),                         -- 口径37 争议粒度
    enterprise_reply_type   VARCHAR(32),                         -- 口径37 企业答复类型
    latest_rev_no           INT NOT NULL DEFAULT 1,
    workflow_status         VARCHAR(32) NOT NULL DEFAULT 'DRAFT',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_case_tenant ON appeal_case (province_code, city_code, team_id, created_at DESC);

CREATE TABLE IF NOT EXISTS appeal_submission_rev (
    rev_id                  VARCHAR(64) PRIMARY KEY,
    case_id                 VARCHAR(64) NOT NULL REFERENCES appeal_case(case_id) ON DELETE CASCADE,
    rev_no                  INT NOT NULL,
    rule_package_id         VARCHAR(64) NOT NULL REFERENCES rule_baseline_package(package_id),
    report_file_uri         TEXT NOT NULL,
    report_sha256           VARCHAR(64) NOT NULL,
    overall_tendency        VARCHAR(128),
    liable_count            INT NOT NULL DEFAULT 0,
    risk_count              INT NOT NULL DEFAULT 0,
    observe_count           INT NOT NULL DEFAULT 0,
    diff_from_prev_json     JSONB,
    status                  VARCHAR(24) NOT NULL DEFAULT 'PENDING',
    started_at              TIMESTAMPTZ,
    finished_at             TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (case_id, rev_no)
);

CREATE TABLE IF NOT EXISTS evidence_artifact (
    artifact_id             VARCHAR(64) PRIMARY KEY,
    case_id                 VARCHAR(64) NOT NULL REFERENCES appeal_case(case_id) ON DELETE CASCADE,
    rev_id                  VARCHAR(64) NOT NULL REFERENCES appeal_submission_rev(rev_id) ON DELETE CASCADE,
    logical_index           INT NOT NULL,
    declared_name           VARCHAR(256) NOT NULL,
    file_uris               JSONB NOT NULL DEFAULT '[]'::jsonb,
    content_sha256          VARCHAR(64) NOT NULL,
    version                 INT NOT NULL DEFAULT 1,              -- 1=初识, 2+=定向复核追加版本
    status                  VARCHAR(16) NOT NULL CHECK (status IN ('RECOGNIZED','RECOG_FAILED','NOT_EXIST')),
    content_types           JSONB NOT NULL DEFAULT '[]'::jsonb,
    typography              VARCHAR(24) NOT NULL DEFAULT 'NOT_APPLICABLE'
                            CHECK (typography IN ('PROMINENT','NOT_PROMINENT','INDETERMINABLE','NOT_APPLICABLE')),
    signature_state         VARCHAR(24) NOT NULL DEFAULT 'NOT_APPLICABLE'
                            CHECK (signature_state IN ('clear_handwriting','masked','occluded','cropped','no_area','failed','NOT_APPLICABLE')),
    recognition_mode        VARCHAR(20) NOT NULL CHECK (recognition_mode IN ('MODE_A_PIPELINE','MODE_B_DIRECT')),
    model_name              VARCHAR(64) NOT NULL,
    extracted_payload       JSONB NOT NULL,
    quality_gate_passed     BOOLEAN NOT NULL DEFAULT FALSE,
    quality_gate_report     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_evd_case_rev ON evidence_artifact (case_id, rev_id, logical_index, version DESC);
CREATE INDEX IF NOT EXISTS idx_evd_sha256 ON evidence_artifact (content_sha256);

-- =============================================================================
-- 三、双轨审理结论与人工协作留痕表
-- =============================================================================

CREATE TABLE IF NOT EXISTS audit_finding (
    finding_id              VARCHAR(64) PRIMARY KEY,
    case_id                 VARCHAR(64) NOT NULL REFERENCES appeal_case(case_id) ON DELETE CASCADE,
    rev_id                  VARCHAR(64) NOT NULL REFERENCES appeal_submission_rev(rev_id) ON DELETE CASCADE,
    rule_id                 VARCHAR(32) NOT NULL,
    dimension               VARCHAR(32) NOT NULL,
    result                  VARCHAR(16) NOT NULL CHECK (result IN ('PASS','FAIL','NOT_CHECKED','NOT_APPLICABLE')),
    severity                VARCHAR(8) NOT NULL,
    summary                 TEXT NOT NULL,
    evidence_refs           JSONB NOT NULL DEFAULT '[]'::jsonb,
    fix_suggestion          TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audit_case_rev ON audit_finding (case_id, rev_id, result);

CREATE TABLE IF NOT EXISTS liability_assessment (
    assessment_id           VARCHAR(64) PRIMARY KEY,
    case_id                 VARCHAR(64) NOT NULL REFERENCES appeal_case(case_id) ON DELETE CASCADE,
    rev_id                  VARCHAR(64) NOT NULL REFERENCES appeal_submission_rev(rev_id) ON DELETE CASCADE,
    clause_no_n             INT,
    clause_sub_key          VARCHAR(8),
    clause_code             VARCHAR(16),
    recall_channels         JSONB NOT NULL DEFAULT '[]'::jsonb,
    verdict                 VARCHAR(16) NOT NULL CHECK (verdict IN ('LIABLE','RISK_PENDING','NOT_LIABLE','NOT_APPLICABLE','EXEMPTED','OBSERVE_ONLY')),
    report_bucket           VARCHAR(24) NOT NULL CHECK (report_bucket IN ('LIABLE_LIST','RISK_LIST','OBSERVE_POOL','PROCESS_LOG')),
    exemption_applied       VARCHAR(64),
    policies_applied        JSONB NOT NULL DEFAULT '[]'::jsonb,
    trigger_facts           TEXT NOT NULL,
    current_gap             TEXT,
    external_query_path     TEXT,
    evidence_refs           JSONB NOT NULL DEFAULT '[]'::jsonb,
    reinspection_count      INT NOT NULL DEFAULT 0,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_liab_case_rev ON liability_assessment (case_id, rev_id, report_bucket);

CREATE TABLE IF NOT EXISTS review_override_log (
    override_id             VARCHAR(64) PRIMARY KEY,
    province_code           VARCHAR(16) NOT NULL,
    case_id                 VARCHAR(64) NOT NULL REFERENCES appeal_case(case_id) ON DELETE CASCADE,
    rev_id                  VARCHAR(64) NOT NULL REFERENCES appeal_submission_rev(rev_id) ON DELETE CASCADE,
    target_type             VARCHAR(24) NOT NULL CHECK (target_type IN ('AUDIT_FINDING','LIABILITY_ASSESSMENT','CASE_APPROVAL')),
    target_id               VARCHAR(64) NOT NULL,
    original_verdict        VARCHAR(32) NOT NULL,
    overridden_verdict      VARCHAR(32) NOT NULL,
    reason_tag              VARCHAR(32) NOT NULL CHECK (reason_tag IN ('RECOG_ERROR','POLICY_DISPUTE','LOCAL_EXEMPTION','EXT_VERIFIED','RISK_ACCEPTED_RELEASE')),
    reason_detail           TEXT NOT NULL,
    operator_id             VARCHAR(64) NOT NULL,
    operator_role           VARCHAR(32) NOT NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_override_case ON review_override_log (province_code, case_id, created_at DESC);

-- =============================================================================
-- 四、一线回访四要素、批次共性复盘与离线评测门禁表
-- =============================================================================

CREATE TABLE IF NOT EXISTS callback_four_elements (
    record_id               VARCHAR(64) PRIMARY KEY,
    province_code           VARCHAR(16) NOT NULL,
    case_id                 VARCHAR(64) REFERENCES appeal_case(case_id) ON DELETE SET NULL,
    audio_file_uri          TEXT NOT NULL,
    scene_type              VARCHAR(32) NOT NULL CHECK (scene_type IN ('HQ_80_CHECKLIST','MIIT_FOUR_ELEMENTS','PROV_10086_SUMMARY')),
    asr_model_version       VARCHAR(64) NOT NULL,
    transcript_segments     JSONB NOT NULL,
    structured_elements     JSONB NOT NULL,
    pushed_to_leader_at     TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_cb_tenant ON callback_four_elements (province_code, scene_type, created_at DESC);

CREATE TABLE IF NOT EXISTS batch_insight_report (
    insight_id              VARCHAR(64) PRIMARY KEY,
    province_code           VARCHAR(16) NOT NULL,
    scope_filter            JSONB NOT NULL,
    sample_count            INT NOT NULL,
    common_issues_json      JSONB NOT NULL,
    improvement_actions     JSONB NOT NULL,
    created_by              VARCHAR(64) NOT NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS eval_run_record (
    eval_run_id             VARCHAR(64) PRIMARY KEY,
    province_code           VARCHAR(16) NOT NULL,
    candidate_package_id    VARCHAR(64) NOT NULL REFERENCES rule_baseline_package(package_id),
    dataset_version         VARCHAR(32) NOT NULL,
    metrics_json            JSONB NOT NULL,
    regression_cases_json   JSONB NOT NULL DEFAULT '[]'::jsonb,
    gate_passed             BOOLEAN NOT NULL,
    executed_by             VARCHAR(64) NOT NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMIT;
