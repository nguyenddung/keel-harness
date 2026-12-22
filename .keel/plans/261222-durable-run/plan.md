# keel run: chạy plan dài bền vững, kiểm bằng máy, chấm bằng context khác

Status: done
Created: 2026-12-22
Branch: feat/harness-next (worktree; checkout chính có thay đổi chưa commit, không đụng)

## Goal
Một plan đã duyệt chạy được không cần người trông: mỗi task một phiên Claude mới, chỉ lệnh kiểm chạy ngoài model mới được đánh dấu xong, một evaluator chỉ đọc chấm lại toàn bộ diff, có trần tiền và chạy tiếp được sau khi bị ngắt.

## Done when
- [x] `keel run` làm hết plan, dừng đúng khi kẹt / hết tiền / lỗi API, chạy tiếp được — verified by: `python3 -m unittest discover -s plugins/keel/tests -q -k run_plan`
- [x] `keel plan check` chạy lệnh của từng tiêu chí Done — verified by: `python3 -m unittest discover -s plugins/keel/tests -q -k plan_check`
- [x] Cả suite xanh — verified by: `python3 -m unittest discover -s plugins/keel/tests -q`
- [x] Số liệu và version trong tài liệu khớp code — verified by: `python3 tools/maintain.py --check`
- [x] Chạy thật với Claude Code trên repo mẫu: plan xong, evaluator bắt được code gian lận (kết quả ở Log)

## Out of scope
- Chạy nhiều task song song, chạy trên cloud, đổi hook hay thêm chỉ dẫn luôn nạp.
- `bypassPermissions`: không bao giờ hỗ trợ.

## Context
- Nguồn và lý do: `.keel/research/261222-anthropic-harness-architecture.md`.
- `cook` để model tự tick task; `keel plan goal` nhờ `/goal`, evaluator của nó chỉ đọc hội thoại.

## Approach
Runner là chương trình tất định đứng ngoài model, gọi `claude -p` (cùng engine với Agent SDK). Trạng thái = plan.md + git + event log chỉ ghi thêm ở ngoài repo.
Loại: plugin workflow JS (script không có shell nên không tự chạy được lệnh kiểm); Agent SDK Python (cần pip, Keel chỉ dùng thư viện chuẩn).

## Tasks
### T1 — Runner, evaluator, plan check
- Files: `plugins/keel/scripts/run_plan.py`, `plugins/keel/scripts/keel.py`
- Test first: `plugins/keel/tests/test_run_plan.py` với một `claude` giả
- Verify: `python3 -m unittest discover -s plugins/keel/tests -q -k run_plan`
- [x] done

### T2 — Skill, tài liệu, version 1.2.0
- Files: `skills/{cook,go,plan}/SKILL.md`, README, docs/HUONG-DAN.md, docs/kien-truc.html, plugin.json, marketplace.json
- Verify: `python3 tools/maintain.py --check`
- [x] done

## Risks
- Chi phí chạy không người trông: trần tiền mặc định, trần số lần thử, trần phút mỗi phiên.
- Claude sửa plan hoặc config để "đạt": runner giữ bản gốc và khôi phục.
- Lệnh kiểm rỗng nghĩa (pass sẵn từ đầu): runner báo cho generator và evaluator.

## Log
- 2026-12-22 — người dùng yêu cầu nghiên cứu kiến trúc mới của Anthropic, nâng Keel, rồi push và release.
- 2026-12-22 — test an toàn hơn: plan mẫu không chứa lệnh phá hoại thật, vì bug ở bước từ chối sẽ chạy nó.
- 2026-12-22 — chạy thật (sonnet, repo mẫu slugify). Lần 1: hai task xong ngay lần thử đầu ($0.34), kiểm cuối đỏ vì runner dùng `sh` còn plan dùng `<(…)`; phiên sửa báo BLOCKED đúng nguyên nhân. Đã đổi sang bash và kiểm cú pháp trước khi chạy.
- 2026-12-22 — chạy lại: kiểm cuối xanh, evaluator chấm đạt với 2 góp ý minor ($0.13), evidence ghi cho HEAD.
- 2026-12-22 — cài code hard-code "Đường" qua hết test: evaluator chỉ đúng dòng, nêu `slugify("Đà Nẵng")` → `a-nang`; phiên sửa khắc phục; vòng 2 tìm thêm lỗi dấu gạch en dash rồi dừng vì hết 2 lần ($2.43).
- 2026-12-22 — chưa đo A/B với /keel:cook trên bộ task lớn.
