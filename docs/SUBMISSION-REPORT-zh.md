# 阅读14｜Nanopublication — 提交说明

## 一句话

交付一个可被 Agent 加载的 Skill `nanopublication-claims` v1.0.0：把论文 PDF 变成**原子断言 + 最小证据片段 + 可回溯来源**的结构化出口（`result.json` / `claims.jsonl` / TriG / JSON-LD），并已在真实论文上跑通、完成平台正式提交。

## 交付物

| 内容 | 路径 |
|---|---|
| Skill 包（提交物） | [submission/](submission) — 20 个文件，237 KB（限制：≤50 文件 / 单文件 500 KB / 总 2 MB） |
| 平台 API 包（记录用，未达 worker） | [submission-package.zip](submission-package.zip) — 34 条目，98 KB |
| Harbor 正式提交 | [harbor-submission/](harbor-submission) — CLI 打包，含 `outputs/SKILL.md` 与真实会话 trace；回执见 `submit-receipt.json` |
| 真实论文演示运行（非正式案例） | [runs/demo](runs/demo) — 7 条断言 / 6 条 direct 支撑 / 0 error |
| GitHub 公开仓库 | https://github.com/Sumnesoon/bohrium-reading-14-nanopublication |
| 平台挑战 | https://play.bohrium.com/challenge/product-arena-09-0e8befd4 |
| 正式提交 attempt | **`130909`**（已进 worker，`evaluating`）与 **`130913`**（同内容修复版，排队）；`129862` 因 `VERSION` 无扩展名被预检拒绝，`129468` 走平台 API 未达 worker |

## 预检修复记录

- 第 1 次（平台 API，attempt 129468）：worker 从未收到包。
- 第 2 次（CLI，attempt 129862）：预检报 `outputs/VERSION`、`results/VERSION` 属于不支持的 Skill resource 类型（无扩展名的文件）。
- 修复：`VERSION` → `VERSION.txt`、`LICENSE` → `LICENSE.txt`，同步更新 `SKILL.md`/`check_package.py`/`self_test.py`/`README` 与 `manifest.json`；重新跑 50 项自测（50/50）与包检查（0 error）。
- 第 3 次（CLI，attempt 130909 / 130913）：`outputs/` 下全部为 `.md`/`.json`/`.py`/`.txt`，bundle sha256 `428f4ebd…f3ca57a`，已进入 worker 评测。

> 经验：提交目录里所有文件都必须带受支持的扩展名；`VERSION`、`LICENSE` 这类无扩展名文件会被预检直接拒绝。

## 提交路线（重要）

第一次用平台 API（`POST /api/challenges/{id}/attempts` → `/bundle` → `/submit`）创建了 attempt 129468，平台侧 `bundleStatus=ready`，但**评测 worker 没收到包**，回执为「bundle missing / 未评测」。原因是本题是 Harbor 技能题：平台 API 只登记平台侧 bundle，只有 `playground submit`（CLI）才会把包上传给 Harbor evaluation worker。

第二次改用 CLI 正式提交：用真实 DeepSeek Harness 会话导出的 conversation-record JSONL（335 事件，`playground trace validate` 通过）作为 trace，`--outputs submission` 打包，得到 attempt **129862**，平台返回 `scoringState.workerStatus=queued`、`scoringQueue.stage=queued`，包已进入 worker 队列（位次约 920，异步接收）。

## Skill 解决什么

题面四个考核点 → 四个机制：

| 考核点 | 机制 |
|---|---|
| 拆得细 | 一条记录一个命题（subject/relation/object/qualifiers）；`atomicity_flags` 用可复现判据抓复合断言（两个结果动词、对照连词、>45 词、≥4 个结果数值） |
| 对得上 | 句子级检索 + 数字/主体/客体加权覆盖 → 收缩到**最小子句**；`quote == pages[page].text[char_start:char_end]` 逐字校验 |
| 追得回 | 证据偏移 → 页 → `pdf_sha256` → 论文标识/版本/作者/年份；TriG provenance 图；缺字段只报 `provenance_incomplete`，不编造 DOI |
| 读得懂 | 固定 claim schema；`result.json` 顶层平铺 output_contract 字段 + `case_id`；TriG/JSON-LD；契约 JSON-Schema 子集校验 |

## 端到端流程（7 步，全部有 CLI）

```
doctor → init（先落诚实 partial result）→ extract（pymupdf/pypdf/pdftotext/builtin/平台 ingest）
→ candidates（候选句 + 拆分提示）→ [Agent 写 claims_draft.jsonl] → bind（绑最小证据 + 状态）
→ validate（契约/证据/粒度/来源）→ [contract_values.json] → export → check
```

## 真实运行证据

`runs/demo`：arXiv:2411.05787v2（RefreshKV），pypdf 抽取 16 页 / 59,723 字符 / 136 段落块；7 条断言中 6 条为 direct（数字逐字命中），1 条故意写成复合断言的被 `compound_predicate` + `contrast_bundled` + `no_evidence` 拦下并保留 `unsupported`（未升级为 supported），导出状态 `partial` 并写明原因。

## 自检

- `python submission/scripts/self_test.py` → **50 项通过 / 0 失败**（合成夹具，无论文内容）
- `python submission/scripts/check_package.py submission` → 0 error、0 warning，限额通过
- bundle 入口 `src/reproduce.py`：sha256 完整性 + 50 项回归 + 包限额，`results/selfcheck.json` 中 `ok=true`
- 平台 bundle 校验：`valid=true`、`errors=[]`、completeness `1.0`、executability/packaging/trace_quality 均 1.0

## 诚实边界

1. 提交的是 Skill，不是平台三案例的预制答案；三案例结果由平台运行 Skill 产生。
2. `characterization.json` 的 `deviations_from_paper` 为空：本作品不是论文数值复现，因此不声称任何论文指标复现分。
3. 扫描版 PDF 无文本层时：OCR / 平台 pdf-text-tool ingest 或 `status=unable`，不猜测内容。
4. 表格/图中数值只作 `table_region` 证据并标注需目视复核；作者/DOI 解析失败只标 `provenance_incomplete`。
5. 演示运行只用于证明流程可跑通，不用于证明相对基线的增益；增益由平台同条件对照测量。
