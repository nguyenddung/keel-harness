# Kiến trúc harness mới của Anthropic (đến 12/2026) và Keel thiếu gì so với Agent SDK?
Answer: Keel đã mạnh ở lớp chặn lệnh, evidence và review; thiếu đúng một lớp: vòng chạy dài bền vững, nơi chương trình ngoài model giữ trạng thái, chạy lệnh kiểm và gọi evaluator riêng. 1.2.0 thêm lớp đó (`keel run`) bằng `claude -p`, tức cùng engine với Agent SDK. Không thêm hook hay chỉ dẫn luôn nạp.

Evidence (nguồn đọc 2026-12-22):
- Mỗi phiên một việc, bắt đầu bằng context sạch, trạng thái trong file + git; agent chỉ được lật cờ `passes`; hai lỗi hay gặp là ôm cả app một lượt và tuyên bố xong quá sớm. https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents
- Tách planner / generator / evaluator vì model khen bài của chính nó. Evaluator đáng tiền khi việc vượt mức model làm chắc một mình. Mỗi thành phần là một giả định về điều model chưa làm được, model mới thì phải thử bỏ. Số đo: một mình 20 phút / $9 (game hỏng) so với harness đủ 6 giờ / $200 (chơi được). https://www.anthropic.com/engineering/harness-design-long-running-apps
- Tách "não" khỏi "tay"; session là event log chỉ ghi thêm nằm ngoài harness, harness chết thì đọc log chạy tiếp. https://www.anthropic.com/engineering/managed-agents
- Auto mode: người dùng bấm đồng ý 93% câu hỏi quyền; classifier hai tầng còn bỏ sót 17% hành động quá tay. Vì thế runner không dùng bypassPermissions và không push. https://www.anthropic.com/research/claude-code-auto-mode
- Bộ nhớ: luật "chỉ ghi thất bại" làm giảm lợi ích của memory (Opus 5: −0,234). `learnings.md` của Keel đã ghi cả điều làm đúng, giữ nguyên. https://www.anthropic.com/research/components-of-agent-memory
- SDK: lỗi API vẫn có `subtype: success`, phải xem `is_error`; thiếu `structured_output` là thất bại; `total_cost_usd` là ước tính, có thể vượt trần một response; phiên bị kill có thể mất số chi phí. https://code.claude.com/docs/en/agent-sdk/agent-loop, …/structured-outputs, …/cost-tracking
- File checkpoint của SDK không hoàn tác được thay đổi do Bash hay subagent, nên dùng git. https://code.claude.com/docs/en/agent-sdk/file-checkpointing
- Plugin `workflows/*.js` điều phối được nhiều agent nhưng script không có shell, nên không tự chạy lệnh kiểm được. https://code.claude.com/docs/en/workflows

Đối chiếu:
| Năng lực | Agent SDK | Keel 1.2.0 |
|---|---|---|
| Vòng agent, tool, MCP, subagent, quyền | có | dùng của Claude Code |
| Hook chặn, output có schema, trần tiền mỗi phiên | có, bạn tự viết phần dùng | có sẵn |
| Tách generator / evaluator, chạy lệnh kiểm ngoài model, commit từng task, chạy tiếp | tự viết | `keel run` |
| Trần tiền cho cả plan qua nhiều lần chạy | tự cộng | có |
| Nhúng vào sản phẩm, callback quyền bằng code, chạy nhiều người dùng | có | không, ngoài phạm vi |

Caveats:
- Trang hooks, skills, plugin-evals, permission-modes và changelog chỉ đọc được một phần, phần còn lại là tóm tắt.
- Chưa đo A/B `keel run` với `/keel:cook` trên bộ task lớn, nên chưa có số để nói cái nào ra code tốt hơn.
