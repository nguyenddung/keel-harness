# Anthropic nói gì mới (đến 12/2026) về dùng coding agent tốt hơn, và Keel nên đổi gì?
Answer: Keel đã khớp phần lõi (Done criteria trước khi code, verify bằng output, reviewer context mới, chặn bằng hook cho luật không ngoại lệ, learnings ngắn). Khoảng trống chính: (1) chưa đo được skill có kích hoạt và có ích không (`claude plugin eval`, `/skill-doctor`); (2) chưa nối Done criteria với vòng lặp goal-based `/goal`; (3) vài chỗ còn lý do "giữ context" mà docs giờ gọi là lỗi thời; (4) theo kịp thay đổi CLI 2.1.334–2.1.341 (status line %, hook Interrupt, `background`).

Evidence:
- Bảng "What you can stop doing": quản context gắt, IMPORTANT/ALL CAPS, subagent để giữ context, subagent cho câu trả lời tốt hơn, "think harder", "keep going/don't be lazy", mô tả kiến trúc trong CLAUDE.md — https://code.claude.com/docs/en/best-practices (accessed 2026-12-10)
- Chạy không người trông: 5 câu hỏi (done là gì, tự kiểm được không, được đụng gì, cái gì dừng nó: --max-turns/--max-budget-usd, ai ký duyệt) — cùng trang
- Hook chỉ cho luật không ngoại lệ; Stop hook exit 2 chặn dừng, bị override sau 8 lần liên tiếp — cùng trang
- Goal-based loop `/goal …, stop after N tries`: evaluator model kiểm điều kiện mỗi lần Claude định dừng; tiêu chí tất định (số test pass, ngưỡng điểm) hiệu quả nhất; "encode it to improve the system" — https://claude.com/resources/articles/getting-started-with-loops (2026-06-30)
- Evaluator riêng, chỉnh cho hoài nghi + few-shot dễ hơn bắt generator tự phê; "every component in a harness encodes an assumption about what the model can't do" — bỏ từng phần để thử; sprint contract bị bỏ với Opus 4.6 — https://www.anthropic.com/engineering/harness-design-long-running-apps (2026-03-24)
- "Static first, dynamic last", cập nhật bằng message chứ không sửa prompt, không đổi model giữa phiên (cache theo model) — https://claude.com/resources/articles/harnessing-claudes-intelligence (2026-04-02)
- Feature list dạng JSON (model ít ghi đè hơn Markdown), chỉ được lật `passes`; đầu phiên chạy kiểm tra e2e cơ bản trước khi làm mới — https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents (2025-11-26)
- Skill: description nói cả "làm gì" + "khi nào", ngôi thứ ba, từ khoá người dùng thật sự gõ; SKILL.md < 500 dòng; `when_to_use`, `effort`, `model`, `context: fork`, `background`, `paths` — https://code.claude.com/docs/en/skills, https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices
- `claude plugin eval`: case `evals/<case>/prompt.md` + `graders/*.md` (regex, tool_used, tool_order, file_exists, llm, baseline), chạy có/không plugin, báo Δ; cần ≥ 2.1.269 — https://code.claude.com/docs/en/plugin-evals
- CLI: status line `used_percentage` tính theo cửa sổ auto-compact từ 2.1.336; hook `Interrupt` 2.1.335; skill `background: false` 2.1.337; status line có `prompt_cache` (w36) — https://code.claude.com/docs/en/changelog, https://code.claude.com/docs/en/whats-new/2026-w36

Experiment: `claude -p "/skill-doctor"` (CLI 2.1.318) → 14/17 skill Keel "0× never"; chỉ go 1×, test 1×, research 1×. Chi phí listing mỗi skill Keel < 20 token (rẻ). Nghĩa là: model gần như không tự gọi skill Keel — hoặc trigger yếu, hoặc người dùng không gõ chúng. Chưa phân biệt được nếu không có eval.

Caveats / unknowns:
- whats-new không có digest sau w37; tháng 10–11 chỉ có changelog 2.1.334+.
- Một phần changelog 2.1.334–2.1.336 do model tóm tắt, chưa đọc nguyên văn.
- Máy đang ở 2.1.318: Interrupt hook, `background: false`, đổi ngữ nghĩa `used_percentage` chưa có hiệu lực tới khi nâng cấp.
- Số "uses" của skill-doctor là lịch sử trên máy này, không phải toàn bộ người dùng Agensi.

Implication for us: xem đề xuất trong câu trả lời phiên 2026-12-10; ưu tiên eval trigger trước khi sửa description, vì không đo thì không biết sửa có giúp không.
