# AI+有责申诉预审与判责智能系统

面向中国移动各省分公司客体部与投诉处理中心的 **提交前材料合规预审 + 工信部口径模拟判责 + 一线回访四要素提质** 核心工程仓库。

## 目录结构

```text
├── docs/
│   ├── AI+有责申诉预审与判责系统_需求分析与架构设计文档.md   # v2.0 需求与架构设计基线
│   ├── 系统架构与技术详设.md                               # v1.0 研发实施详设 (DDL/API/DAG/Eval/迁移)
│   └── 规则库映射与冲突体检报告.md                         # 自动生成的两表映射与冲突体检报告
├── migrations/
│   ├── 0001_init_core_schema.sql                          # PostgreSQL 12 张核心业务与规则表 DDL
│   └── 0002_generate_seed_sql.py                          # 将编译后 JSON 规则包生成幂等入库 SQL
├── rules/
│   ├── schemas/                                           # JSON Schema (Draft 2020-12) 强约束契约
│   ├── national/v2.0.0/                                   # L1 全国通用法规底座 (139条款/200稽核/21豁免/识别与报告契约)
│   └── provinces/sd/v3.0.0-sd/                            # L2 山东策略包与 L1+L2 编译合并运行时快照 (SHA-256)
├── scripts/
│   ├── compile_rules.py                                   # 源 Excel -> L1/L2 JSON 规则包编译器与体检报告生成器
│   └── validate_rules.py                                  # 规则包 CI/CD 8项强校验器
├── src/appeal_engine/                                     # 确定性规则引擎、口径护栏、五态契约校验器与 FastAPI 入口
└── tests/                                                 # 口径 29/33/34/37/39/40/41 与契约防回归单元测试
```

## 快速验证（零第三方依赖）

```bash
# 1. 校验编译后的规则包完整性 (SHA-256 / 双主键 / 口径护栏)
python3 scripts/validate_rules.py

# 2. 运行全量单元测试与口径专项防回归集
PYTHONPATH=src python3 -m unittest discover -s tests -v

# 3. 从编译规则包生成 PostgreSQL 幂等入库 SQL
python3 migrations/0002_generate_seed_sql.py --output /tmp/seed_sd_rules.sql
```

## 启动 API 服务（需安装可选依赖 `pip install -e ".[api]"`）

```bash
PYTHONPATH=src uvicorn appeal_engine.api.app:app --reload --port 8080
```
