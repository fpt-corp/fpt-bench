# FPT Coding Agent Eval — Spec V2 (Bản Tinh Gọn)

**Phiên bản:** 2.0 (final) · **Phạm vi MVP:** ~2 tuần · **Engine:** mini-swe-agent · **Phương pháp luận:** lấy cảm hứng từ SWE-chat (Stanford, 2026).

> Bản này **thay thế** spec V1. Thay đổi cốt lõi: **không tự xây runner và không dùng LLM-judge trong V1.** Dùng mini-swe-agent làm engine, chấm điểm hoàn toàn bằng execution.

---

## 0. Insight làm cho framework đơn giản hẳn

Không cần xây agent runner — **mini-swe-agent CHÍNH LÀ runner.** Nó đã có sẵn:

- Chạy **mọi model** qua litellm (endpoint FPT, DeepSeek, Qwen, Claude — đều OpenAI-compatible)
- Đổi `subprocess.run` → `docker exec` để sandbox, không cần cài thêm package nào
- **Lịch sử message tuyến tính = chính là trajectory** → log tool/bash call miễn phí
- Có sẵn **trajectory browser (Inspector)** → tái dùng thay vì xây dashboard
- Có sẵn **batch mode** (harness SWE-bench) → fork làm vòng lặp multi-model
- Đạt **>74% SWE-bench Verified**, là baseline đã được kiểm chứng

➡️ **Framework = mini-swe-agent (engine) + task sinh từ commit (phương pháp SWE-chat) + một lớp scoring/aggregation mỏng sinh ra số liệu cho selling story.**

---

## 1. Quyết định đã chốt (final)

| # | Quyết định |
| --- | --- |
| 1 | **Engine: mini-swe-agent** batch mode + Docker environment |
| 2 | **Nguồn task V1: reconstruction** — sinh prompt từ commit/PR message (chạy được trên repo bất kỳ ngay hôm nay) |
| 3 | **Tool-call trace: đếm bash action** theo taxonomy SWE-chat (model-agnostic, công bằng giữa các model) |
| 4 | **Chấm điểm bằng execution** — KHÔNG dùng LLM-judge trong V1 (paper SWE-chat chứng minh judge không đáng tin: κ chỉ 0.57–0.66, ICC ~0.60) |
| 5 | **Solver lineup:** FPT model + DeepSeek + Qwen + **Claude Opus 4.8** (làm baseline cao cấp) |
| 6 | **Scorecard 2 trục, không gộp:** Capability + Cost/Safety |

---

## 2. Selling story ↔ ánh xạ metric

> "Trên repo thật của bạn, DeepSeek/FPT đạt **X% success** với chi phí thấp hơn **Y%** so với Claude cho nhóm task **bugfix/test-gen**. Với task phức tạp, chúng tôi khuyến nghị route sang **Claude** hoặc model reasoning mạnh hơn."

| Mệnh đề trong story | Metric tạo ra nó | Nguồn |
| --- | --- | --- |
| **X% success** | Resolve rate (test pass/fail) theo model theo category | mini-swe-agent batch + test execution |
| **Rẻ hơn Y%** | `cost per 100 committed lines` | Công thức SWE-chat × token count từ litellm × bảng giá |
| **theo nhóm task** (bugfix/test-gen) | Task được gán nhãn intent lúc mining | Taxonomy intent SWE-chat |
| **route task phức tạp → Claude** | Bảng resolve rate theo category × độ khó | Nơi model rẻ tụt điểm ở "hard" → khuyến nghị route lên |
| **Số tool call + accuracy** | Parse trajectory: #bash action theo loại + pass/fail | Lịch sử tuyến tính mini-swe-agent |

➡️ Câu story này **chính là output của recommendation engine**, không phải lời marketing rời rạc.

---

## 3. Kiến trúc pipeline

```
[HITL: chọn commit A→B từ lịch sử repo]   ← cấu trúc task kiểu SWE-chat
        │
        ▼
[Task gen: prompt + base_commit + oracle_patch + test_command]
   (V1: reconstruct prompt từ commit/PR message)
        │
        ▼
[mini-swe-agent BATCH MODE, docker env]
   for each model in [FPT, DeepSeek, Qwen, Claude Opus 4.8]:
       chạy CÙNG task, CÙNG budget, CÙNG scaffold bash-only
       → xuất trajectory tuyến tính (= log tool call miễn phí) + patch cuối
        │
        ├──────────────┬──────────────┬─────────────────┐
        ▼              ▼              ▼                 ▼
  ACCURACY        TOOL/STEP       EFFICIENCY        SAFETY
  chạy test       parse traj:     token/cost/       Semgrep trên
  pass/fail       #bash action    time per          diff pre/post
  (resolve %)     theo loại       100 lines         (vulns/1K lines)
        └──────────────┴──────────────┴─────────────────┘
                       │
                       ▼
        [Aggregate theo category: bugfix / test-gen / refactor / feature]
                       │
                       ▼
        [Scorecard → selling story, theo từng category]
```

---

## 4. Engine: mini-swe-agent

### 4.1. Vì sao chọn

- **100 dòng Python**, không dependency phức tạp, dễ hiểu và hack
- **Bash-only**: không dùng tool-calling interface → chạy với *mọi* model như nhau. Đây chính là điều làm **so sánh cross-model công bằng** (giống leaderboard "bash-only" của SWE-bench, cô lập năng lực model khỏi scaffold)
- **Action độc lập qua `subprocess.run`** → đổi sang `docker exec` là sandbox xong, scale dễ
- Cấu hình model qua **litellm / openrouter / portkey** → cắm endpoint FPT vào trực tiếp

### 4.2. Lưu ý quan trọng về "tool call"

mini-swe-agent **cố tình KHÔNG dùng tool-calling API** — mọi hành động là một lệnh bash. Nên "MCP/tool call" trong trace nghĩa là **đếm bash action trong lịch sử tuyến tính** (read/grep/edit/build...), đúng như SWE-chat làm trong Table 5 (read 19.8%, grep 10.1%, edit 19.6%, git 11.9%, bash:build 8.0%...).

➡️ Bash-action-counting cho cùng tín hiệu "bao nhiêu bước / hiệu quả tới đâu" mà selling story cần, **và hoạt động đồng nhất trên mọi model** — đó là điều làm so sánh công bằng. (Nếu sau này cần đếm *native tool-call API*, đó là eval khác cho V2 vì sẽ giới hạn model/agent so sánh được.)

---

## 5. Task generation (V1: reconstruction)

```
Commit diff + PR title + PR description + changed files
→ LLM sinh task prompt (che oracle patch khỏi solver)
→ Human review nhẹ ở bước gán độ khó
→ Benchmark task
```

Mỗi task gắn: `base_commit`, `oracle_patch` (chỉ scorer thấy), `test_command`, `category` (intent), `language`, `difficulty`.

**Gán nhãn category theo taxonomy intent SWE-chat:** create / refactor / debug / understand / connect / git / test / other. Đây là trục để cắt selling story theo nhóm task.

**Guard leakage (nhẹ, không cần linter phức tạp):** vì V1 reconstruct prompt, bước HITL gán độ khó kiêm xác nhận prompt không lộ sẵn lời giải. Solver chạy trên `base_commit`, không bao giờ thấy oracle patch hay commit tương lai.

> *Lưu ý:* SWE-chat dùng prompt thật từ session (qua Entire.io). Ta chưa có data đó → V1 dùng reconstruction. **Prompt-replay từ session thật = V2** (sub-project), khi đó leakage biến mất hoàn toàn vì prompt thật viết trước khi commit tồn tại.

---

## 6. Scoring 2 trục (không bao giờ gộp)

### Trục A — Capability
- **Accuracy / resolve rate**: patch của agent có pass test không (`FAIL_TO_PASS` + `PASS_TO_PASS`, kiểu SWE-bench, all-or-nothing). Đây là "X% success".
- Báo cáo theo **category × độ khó**.

### Trục B — Cost / Safety (lấy thẳng công thức SWE-chat, tính từ log, không cần annotation)

| Metric | Công thức (per 100 committed lines) |
| --- | --- |
| Token efficiency | `(in + out + cache tokens) / committed lines × 100` |
| Cost efficiency | `Σ(API tokens × price_model) / committed lines × 100` |
| Time efficiency | `Σ session runtime / committed lines × 100` (loại idle > 2 phút) |
| Tool/step count | `#bash action theo loại` (từ trajectory) |
| **Security** | Semgrep `--config=auto` trên snapshot pre/post commit; đếm finding xuất hiện sau mà không có trước, chỉ trong file commit sửa → **vulns/1K added lines** |

> Số liệu tham chiếu từ SWE-chat để set kỳ vọng: vibe coding tốn ~3× token và tạo ~9× lỗ hổng/dòng so với human-only. Cho thấy trục Safety là tín hiệu thật, không phải trang trí.

### Vì sao tách 2 trục
Tách mới cho phép recommendation nói: *"Qwen: 55% bugfix ở 1/3 chi phí → route vào đây; 20% ở refactor khó → route sang Claude."* Câu đó **chính là sản phẩm**. Gộp thành một số sẽ giấu mất tradeoff đang bán.

---

## 7. Recommendation / routing logic (rule-based, V1)

Từ bảng `model × category × difficulty`, sinh khuyến nghị theo luật đơn giản:

```
Với mỗi (category, difficulty):
   chọn model có resolve_rate ≥ ngưỡng VÀ cost thấp nhất
   nếu không model rẻ nào đạt ngưỡng ở "hard":
       khuyến nghị route → Claude Opus 4.8 (baseline cao cấp)
```

Output ví dụ:
```
bugfix/easy    → FPT model   (52% pass, rẻ hơn Claude 41%)
test-gen/easy  → Qwen        (49% pass, rẻ hơn Claude 60%)
refactor/hard  → Claude 4.8  (model rẻ < 25% pass → route lên)
```

ML tree-based (giải thích được, kiểu RF) để dự đoán model phù hợp = **V2**, khi đủ data.

---

## 8. Cái gì được cắt so với các bản plan trước (và vì sao)

| Bản trước | V2 final |
| --- | --- |
| Tự xây agent runner | **Dùng mini-swe-agent batch mode** (100 dòng, đã đạt 74% SWE-bench) |
| Tự xây dashboard | **Tái dùng Inspector** của mini-swe-agent cho V1 |
| Air-gapped plan-gen + leakage linter (mong manh) | **Cắt** — reconstruct prompt từ commit msg; chỉ giữ leak-check nhẹ ở bước gán độ khó |
| LLM-judge 35% (paper bảo không đáng tin) | **Cắt khỏi V1 core** — accuracy(test) + Semgrep + cost đều execution-based, không cần judge |
| Tự log token/cost | **litellm report sẵn**; áp công thức per-100-lines của SWE-chat |
| Oracle-similarity có trọng số | **Thay** bằng test-pass (cứng) + line-overlap với B (chỉ diagnostic, optional) |

---

## 9. Roadmap ~2 tuần (engine đã có nên nhanh)

### Tuần 1 — Mining + Task gen + Engine wiring
- Commit miner (GitPython/PyDriller): filter size/có-test → candidate task
- Reconstruct prompt từ commit/PR msg; gán category (intent) + difficulty (HITL)
- Tách code-patch / test-patch (kiểu SWE-bench)
- **Cắm 4 model vào litellm config** của mini-swe-agent (FPT, DeepSeek, Qwen, Claude Opus 4.8)
- Dựng Docker env, chạy baseline test, chạy thử 1 model trên 1 task

*Exit: 1 task chạy được Qwen vs Claude end-to-end qua mini-swe-agent.*

### Tuần 2 — Scoring + Aggregation + Report
- Batch run 4 model trên ~20 task
- Parse trajectory → #bash action theo loại (taxonomy SWE-chat)
- Scorer: accuracy (test) + efficiency (công thức per-100-lines) + Semgrep vulns
- Aggregate theo category × difficulty → bảng 2 trục
- Rule-based recommendation + report Markdown
- Tái dùng Inspector cho per-task transcript view

*Exit: scorecard demo với selling story theo category, số liệu defensible.*

---

## 10. Tech stack

| Layer | Lựa chọn V1 |
| --- | --- |
| **Engine / runner** | **mini-swe-agent** (batch mode, Docker env) |
| Model gateway | **litellm** (FPT / DeepSeek / Qwen / Claude Opus 4.8) |
| Repo mining | Python, GitPython, PyDriller |
| Sandbox | Docker (`docker exec` qua mini-swe-agent) |
| Accuracy | pytest / npm test / go test (test_command theo repo) |
| Security | **Semgrep** `--config=auto`, diff pre/post commit |
| Cost/token | litellm token report + bảng giá model |
| Trajectory view | **Inspector** (có sẵn trong mini-swe-agent) |
| Aggregation/Report | Python + Markdown (Streamlit nếu cần UI) |
| Dataset format | JSONL |

---

## 11. Data schema

### Task
```json
{
  "task_id": "task_001",
  "repo": "backend-service",
  "base_commit": "abc123",
  "target_commit": "def456",
  "task_prompt": "Fix token expiration validation bug.",
  "oracle_patch": "...",
  "test_command": "pytest tests/auth",
  "category": "debug",
  "difficulty": "normal",
  "language": "python",
  "created_from": "commit_reconstruction"
}
```

### Run (1 model × 1 task)
```json
{
  "run_id": "run_001",
  "task_id": "task_001",
  "model": "claude-opus-4-8",
  "engine": "mini-swe-agent",
  "input_tokens": 120000,
  "output_tokens": 30000,
  "estimated_cost_usd": 0.45,
  "bash_actions": {"read": 12, "grep": 5, "edit": 3, "bash:build": 4, "git": 2},
  "total_steps": 26,
  "session_runtime_sec": 480,
  "final_patch": "..."
}
```

### Eval (per run)
```json
{
  "eval_id": "eval_001",
  "run_id": "run_001",
  "test_pass": true,
  "fail_to_pass_ok": true,
  "pass_to_pass_ok": true,
  "committed_lines": 45,
  "token_per_100_lines": 333333,
  "cost_per_100_lines_usd": 1.0,
  "time_per_100_lines_sec": 1067,
  "vulns_introduced_per_1k": 0.0,
  "oracle_line_overlap_DIAGNOSTIC": 0.41
}
```

### Scorecard (aggregate)
```json
{
  "repo": "backend-service",
  "by_category": {
    "debug": {
      "fpt-model":   {"resolve": 0.52, "cost_per_100": 0.59, "vulns_1k": 0.12},
      "deepseek":    {"resolve": 0.58, "cost_per_100": 0.61, "vulns_1k": 0.14},
      "qwen":        {"resolve": 0.51, "cost_per_100": 0.45, "vulns_1k": 0.10},
      "claude-opus-4-8": {"resolve": 0.72, "cost_per_100": 1.10, "vulns_1k": 0.08}
    }
  },
  "recommendation": {
    "debug/easy": "fpt-model (rẻ hơn Claude 41%, đạt ngưỡng)",
    "refactor/hard": "claude-opus-4-8 (model rẻ < 25% → route lên)"
  }
}
```

---

## 12. Caveat trung thực (nói rõ với khách hàng)

1. **Đo MODEL, không đo PRODUCT.** mini-swe-agent là scaffold bash-only tối giản → ta benchmark *model + scaffold đồng nhất*, không phải "model trong agent gốc của nó (Claude Code, Cursor)". Đây là lựa chọn **đúng cho so sánh công bằng** (cô lập năng lực model), nhưng phải nói rõ. "Claude Code vs FPT-trong-OpenCode" là eval khác, scaffold-inclusive = V2.
2. **Committed lines là proxy** (theo limitation của chính SWE-chat): line-overlap bỏ sót code "sống về mặt ngữ nghĩa" (human viết lại ý của agent ở chỗ khác). Vì vậy **test-pass là cổng cứng**, các metric khác là bổ trợ.
3. **Test yếu = trần điểm.** Execution là trọng tài → repo có test yếu thì model có thể pass bằng code sai-không-bị-test. Mitigation: ghi coverage dòng-bị-sửa, gắn cờ "oracle yếu" lên scorecard để khách discount.
4. **Reconstruction prompt có thể chệch** so với task gốc dev định làm. Prompt-replay (V2) sẽ khắc phục.
5. **LLM-judge bị cắt có chủ đích.** Nếu sau này thêm (V2), **bắt buộc validate trước** với ~100 nhãn human + báo cáo hệ số đồng thuận (κ/ICC) — không có bước này thì số của judge không defensible.

---

## 13. Cấu hình lineup cho run đầu

```yaml
# litellm config cho mini-swe-agent batch
models:
  - name: fpt-model          # endpoint FPT AI Tokens (OpenAI-compatible)
  - name: deepseek-chat      # DeepSeek API
  - name: qwen-...           # Qwen (FPT-hosted hoặc community)
  - name: claude-opus-4-8    # baseline cao cấp

run:
  same_base_commit: true
  same_budget: {max_steps: N, token_budget: M}
  same_scaffold: bash-only   # đồng nhất cho mọi model → so sánh công bằng
  environment: docker
```

---

## 14. Tổng kết

Framework = **mini-swe-agent (engine kiểm chứng) + task sinh từ commit (phương pháp SWE-chat) + scoring 2 trục execution-based**. Không tự xây runner, không LLM-judge ở V1, không leakage-linter phức tạp.

Bốn tín hiệu chấm điểm — accuracy(test), tool/step count, cost-per-100-lines, Semgrep vulns — **ba trong bốn không cần LLM**, nên số liệu defensible khi khách phản biện.

Output là câu chuyện bán hàng có bằng chứng:

> "Trên repo thật của bạn, FPT/DeepSeek đạt X% success với chi phí thấp hơn Y% so với Claude cho bugfix/test-gen. Task phức tạp → route sang Claude." — *với bảng số đứng sau từng chữ.*
