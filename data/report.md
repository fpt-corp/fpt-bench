# FPT-bench Report — Phase 1 (Accuracy + Tool/Step)

> **Accuracy = code-change similarity**: how close each model's patch is to the human commit B's diff (no tests run, no gate). **Tool/Step** = bash-action count, normalized per 100 committed lines of B. Efficiency and Safety: Phase 2.

> `match rate` = fraction of tasks where similarity ≥ threshold. `sim` ∈ [0,1] blends line-F1 (0.7) and changed-file overlap (0.3) vs B.

## Overall (all tasks)

| model | n | match rate | mean sim | mean steps | steps/100L |
| --- | --: | --: | --: | --: | --: |
| claude-sonnet | 1 | 100% | 0.50 | 26 | 17.6 |
| deepseek-v4-flash | 1 | 0% | 0.46 | 43 | 29.1 |

## By category x difficulty

### Category: `debug`

| difficulty | model | n | match rate | mean sim | mean steps | steps/100L |
| --- | --- | --: | --: | --: | --: | --: |
| hard | claude-sonnet | 1 | 100% | 0.50 | 26 | 17.6 |
| hard | deepseek-v4-flash | 1 | 0% | 0.46 | 43 | 29.1 |

## Recommendation (rule-based)

```
debug/hard         -> claude-sonnet (match 100%, sim 0.50, 18 steps/100L)
```

---
**Caveats:** similarity to B is a proxy — a model can solve a task a different (valid) way and score low, or match text without being correct. Reconstructed prompts may drift from the original intent. No execution means no hard correctness guarantee (that was the gate, dropped by design here).