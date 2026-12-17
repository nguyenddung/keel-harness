# Nâng cấp Keel theo nghiên cứu agent (Anthropic + Karpathy)

Status: approved
Created: 2026-12-17
Branch: feat/agent-research-upgrades (worktree — main có thay đổi chưa commit ở statusline.py/test_keel.py, không đụng)

## Goal
Keel sửa đúng chỗ, không lan (Karpathy: Think Before Coding + Surgical Changes), được đo bằng bộ eval lớn hơn chạy nhiều lần; harness tự báo khi cần đo lại vì Claude Code/model đổi; learnings lỗi thời bị phát hiện thay vì dẫn agent đi sai.

## Done when
- [ ] Skill `fix` bắt nêu giả định (1 dòng, hỏi nếu giả định đổi kết quả) và chỉ sửa dòng yêu cầu cần — verified by: `python3 -m unittest discover -s plugins/keel/tests -q` (test kiểm nội dung skill) + eval `fix-surgical`, `fix-ambiguous` pass
- [ ] `standards-reviewer` có mục Scope: dòng thay đổi không gắn với yêu cầu/plan — verified by: test nội dung agent + `claude plugin validate --strict plugins/keel`
- [ ] Bộ eval ≥ 20 case, ≥ 4 case `negative` — verified by: `ls plugins/keel/evals | grep -vc results` và `grep -l negative plugins/keel/evals/*/prompt.md | wc -l`
- [ ] Có số trước/sau: toàn bộ suite `--runs 3` chạy trên main (trước) và trên nhánh (sau), pass rate từng case ghi vào Log — verified by: hai file `aggregate-result.json` + bảng trong Log
- [ ] `plugins/keel/evals/baseline.json` (commit) ghi claudeVersion, keel version, ngày, pass rate từng case; `tools/eval_baseline.py` sinh nó từ một aggregate-result — verified by: `python3 -m unittest tools/test_eval_baseline.py`
- [ ] `tools/health.py` thêm cột/ghi chú "eval cũ" khi Claude Code lệch baseline ≥ 1 minor hoặc baseline > 30 ngày — verified by: `python3 -m unittest tools/test_health.py`
- [ ] `keel learnings check` liệt kê dòng trong `.keel/learnings.md` nhắc path / lệnh `keel <sub>` không còn tồn tại; retro skill gọi nó; maintain.py báo (không fail) — verified by: test mới trong `plugins/keel/tests/test_keel.py`-tách-file (xem T6) + chạy thật trên repo này
- [ ] Full suite xanh, version bump 1.0.5 ở plugin.json + marketplace.json, `tools/maintain.py --fix` sạch — verified by: test command + `python3 tools/maintain.py` không báo drift

## Out of scope
- Cài plugin andrej-karpathy-skills (user chọn không cài).
- Chạy eval trong CI (cần API key secret trên GitHub — quyết định riêng của user).
- Ablation từng thành phần (bỏ từng skill/hook rồi đo): để sau khi có baseline; health chỉ báo "đến lúc đo lại".
- Sửa output style / thêm chỉ dẫn luôn nạp mọi phiên (context engineering: chỉ thêm khi thấy lỗi thật).
- Thay đổi chưa commit ở `statusline.py`, `test_keel.py`.

## Context
- Nguồn: Anthropic "Harness design for long-running apps" (03/2026), "Demystifying evals" (01/2026), "Components of agent memory" (11/2026), "Effective context engineering" (09/2025), "April 23 postmortem"; CLAUDE.md forrestchang/andrej-karpathy-skills (MIT).
- Eval: `claude plugin eval plugins/keel` — case = `evals/<name>/prompt.md` (frontmatter tags/runs/max_turns/allowed_tools) + `graders/*.md`. Sandbox rỗng, không file project → code phải dán trong prompt. Kết quả ở `evals/results/` (gitignored), có `claudeVersion`, `suite.plugins[].version`, `cases[]`.
- Learnings: max_turns < 6 hay ra reply rỗng; đo trigger bằng `--ablation none --runs 3`.
- Health chạy hằng ngày trong `maintenance.yml`, mỗi ngày 1 dòng ở `docs/health/YYYY-MM.md`.
- Hook latency: KHÔNG đưa `learnings check` vào hook SessionStart.

## Approach
Đặt luật vào chỗ nó có tác dụng (skill `fix` — đường không có plan/spec-reviewer; reviewer — người chấm tách khỏi người làm), không vào chỉ dẫn luôn nạp. Đo trước/sau bằng eval chạy 3 lần. Baseline commit vào repo để health trên CI đọc được mà không cần chạy eval.
Loại: cài plugin Karpathy (trùng, thêm token mỗi phiên, "bias toward caution" ngược "Freedom over ceremony"); chạy eval trong CI (cần secret, tốn tiền mỗi ngày).

## Tasks
### T1 — Eval trước (baseline cũ)
- Files: không sửa. Chạy trên main: `claude plugin eval plugins/keel --ablation none --runs 3 -j 4`
- Verify: aggregate-result có 12 case; chép pass rate vào Log
- [ ] done

### T2 — Thêm 8 eval case
- Files: `plugins/keel/evals/{fix-surgical,fix-ambiguous,debug-flaky,vague-feature-grill,retro-after-task,translate-negative,git-question-negative,chitchat-negative}/`
- fix-surgical: dán file có code xấu bên cạnh, yêu cầu đổi 1 giá trị → PASS nếu chỉ đổi dòng đó, có thể nhắc chỗ xấu nhưng không sửa. fix-ambiguous: 2 hằng `LIMIT` → PASS nếu nêu giả định/hỏi. Negative: không gọi skill keel nặng (plan/cook/ship).
- Test first: chạy `--case 'fix-*' --runs 3` trên main — kỳ vọng fix-surgical/fix-ambiguous có run FAIL (nếu pass hết 3/3 thì luật T3 không cần → ghi Log, bỏ T3)
- Verify: `claude plugin eval plugins/keel --case '<new>' --ablation none --runs 3`
- [ ] done

### T3 — Luật Karpathy vào `fix` và `standards-reviewer`
- Files: `plugins/keel/skills/fix/SKILL.md` (bước 2.5 giả định, bước 3 surgical), `plugins/keel/agents/standards-reviewer.md` (mục 7 Scope + 1 ví dụ calibrate)
- Test first: test nội dung trong `plugins/keel/tests/test_skills_content.py` (file mới): fix nhắc "assum"/"only the lines", reviewer có "Scope"
- Verify: test command; `claude plugin validate --strict plugins/keel`; eval fix-* `--runs 3`
- [ ] done

### T4 — `tools/eval_baseline.py`
- Đọc aggregate-result.json → ghi `plugins/keel/evals/baseline.json` {date, claudeVersion, keel, runs, cases:{name: pass_rate}}
- Test first: `tools/test_eval_baseline.py` với aggregate mẫu nhỏ
- Verify: `python3 -m unittest tools/test_eval_baseline.py`
- [ ] done

### T5 — health.py báo "eval cũ"
- Files: `tools/health.py` (đọc baseline, so version/ngày → thêm ghi chú vào message/report; không đổi cột bảng cũ để khỏi vỡ file tháng)
- Test first: `tools/test_health.py` — baseline 2.1.318 vs cli 2.1.351 → có "eval cũ"; cùng minor & < 30 ngày → không có
- Verify: `python3 -m unittest tools/test_health.py`
- [ ] done

### T6 — `keel learnings check`
- Files: `plugins/keel/scripts/keel_lib.py` (hàm `stale_learnings(root)`), `keel.py` (subcommand), `skills/retro/SKILL.md` (1 dòng), `tools/maintain.py` (báo trong report, không fail)
- Bắt: chuỗi trong backtick giống path (có `/` hoặc đuôi file) không tồn tại; `keel <sub>` mà keel không có
- Test first: test mới trong file test riêng `plugins/keel/tests/test_learnings_check.py` (không sửa test_keel.py đang dirty): 1 dòng path thật → OK, 1 path giả → stale, `keel nosuch` → stale
- Verify: test + `python3 plugins/keel/scripts/keel.py learnings check` trên repo này
- [ ] done

### T7 — Eval sau, baseline, version, docs
- Chạy full suite `--runs 3` trên nhánh; `tools/eval_baseline.py` → baseline.json; bump 1.0.5 (plugin.json + marketplace.json); `tools/maintain.py --fix`; full test suite; evidence
- Verify: bảng trước/sau trong Log; test command xanh
- [ ] done

## Risks
- Chi phí eval: ~20 case × 3 runs × 2 lần ≈ vài chục USD (1 case×2 runs tốn ~$0.47). Có thể giảm bằng `--runs 2` hoặc chỉ chạy case mới. → hỏi user trước T1.
- Judge LLM nhiễu: chênh < 1 run/3 không coi là cải thiện; đọc transcript case fail trước khi kết luận.
- Thêm luật làm `fix` chậm/ceremony hơn: giữ ≤ 3 dòng mới; fix-small phải vẫn pass.
- `learnings check` báo nhầm (path tương đối, ví dụ minh hoạ): chỉ cảnh báo, không fail; bỏ qua path chứa `<` hoặc `*`.
- Plugin cài trên máy đang là cache 1.0.2 trong khi repo 1.0.4 — eval chạy từ path repo nên không bị ảnh hưởng; nhắc user `keel upgrade` sau khi ship.

## Log
- 2026-12-17 — plan tạo từ nghiên cứu; user chọn cả 4 việc, không cài plugin Karpathy.
- 2026-12-17 — T1: 11 case × 3 run trên 1.0.4: 9/11 qua 3/3; debug-traceback, feature-plan 2/3 (không gọi skill 1 lần). $3.23.
- 2026-12-17 — T2: 8 case mới, chạy 19 case trên 1.0.4 ($5.15): fix-surgical, fix-ambiguous, vague-feature-grill hành vi 3/3 PASS dù không gọi skill → model đã tự làm đúng; **bỏ T3** theo điều kiện của plan (luật thừa = token chết). Bỏ grader fires ở 3 case đó, tag [behaviour].
- 2026-12-17 — T5: Claude Code chỉ tăng patch (2.1.x) nên "lệch ≥1 minor" không bao giờ xảy ra → đổi thành khác major.minor, hoặc lệch ≥20 bản patch, hoặc >30 ngày.
- 2026-12-17 — T7: lần chạy sau bị chặn giữa chừng vì hết hạn mức 5 giờ (9 case chạy xong, đều 3/3). Lỗi này lộ ra bug: eval_baseline ghi baseline từ run lỗi → đã sửa (từ chối run có error, có test). baseline.json CHƯA commit: cần chạy lại full suite rồi `tools/eval_baseline.py <dir>`.
