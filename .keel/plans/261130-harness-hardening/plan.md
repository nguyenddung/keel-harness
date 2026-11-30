# Keel 0.7.0: guard kín hơn, chống gian lận evidence, verify-on-stop, quét secret

Status: done
Created: 2026-11-30
Branch: feat/harness-hardening

## Goal
Keel bắt được những gì một harness mạnh phải bắt: lệnh nguy hiểm giấu trong `bash -c`/`eval`/`$(…)`/`find`/`xargs`,
Claude tự nới gate hoặc làm giả evidence, secret lọt vào commit/push, và agent dừng lại "xong rồi" khi đã sửa code
mà chưa chạy test. Vẫn fail-open, vẫn nhanh.

## Done when
- [x] `bash -c 'rm -rf ~'`, `sh -c`, `eval`, `$(…)`, backtick, `find / -delete`, `find ~ -exec rm -rf`, `xargs rm -rf /` bị chặn — verified by: GuardRulesTest
- [x] `KEEL_GATE_MODE=off …` / `export KEEL_GATE_MODE=warn` do Claude chạy bị chặn (self-disable) — verified by: GuardRulesTest
- [x] Claude ghi/xoá `.keel/evidence/*` (Bash redirect/cp/mv/tee/rm, Edit/Write) bị chặn — verified by: GuardRulesTest + HookTest
- [x] Evidence chạy lệnh khác `test_command` đã cấu hình hoặc 0 test → không qua ship gate — verified by: HookTest
- [x] Secret mức tin cậy cao (private key, AWS, GitHub, GitLab, Slack, Anthropic/OpenAI, Google) trong commit/push → chặn (Claude hook + pre-push) — verified by: SecretsTest, PrePushTest
- [x] Stop hook: sửa file code sau lần chạy test cuối trong phiên → nhắc 1 lần (block-once), kèm dấu hiệu làm yếu test (skip/xfail/.only/xoá test) — verified by: StopHookTest
- [x] Sửa `.claude/settings*.json`, `.git/hooks/*`, `~/.ssh/*`, shell rc → hỏi người dùng — verified by: HookTest
- [x] Session-start sau compact/resume nêu task kế tiếp của plan đang làm — verified by: HookTest
- [x] Fast path vẫn đúng (superset) và bench không tệ hơn đáng kể — verified by: test fast path + `keel bench`
- [x] Toàn bộ suite xanh — verified by: `keel evidence record`

## Out of scope
- Affected-tests cho JS/TS/Go (chỉ Python như cũ).
- Phân tích `python -c` / script tuỳ ý (guard vẫn là lưới an toàn, không phải sandbox).

## Approach
- guard_rules: hàm `_inner_commands` lấy chuỗi lệnh lồng (`-c`, `eval`, `$(…)`, backtick, `xargs`, `find -exec`) rồi `analyze` đệ quy (độ sâu ≤ 3).
- secrets.py mới: regex độ tin cậy cao trên các dòng `+` của diff; dùng chung cho hook Claude (commit: staged, push: base..HEAD) và pre-push.
- Session tracking: hook audit (async) ghi `state/sessions/<id>.json` (lần sửa code cuối, lần chạy test cuối); hook `Stop` (đồng bộ) đọc nó.
- Evidence: ghi `matches_config`, `tests` (đếm từ output); verdict từ chối khi lệch cấu hình hoặc 0 test.

## Tasks
### T1 — guard: lệnh lồng + find/xargs + KEEL_GATE_MODE + evidence tamper
- [x] done
### T2 — secrets.py + gate commit/push + pre-push
- [x] done
### T3 — evidence integrity (matches_config, test count)
- [x] done
### T4 — session tracking + Stop hook (verify-on-stop, test-weakening scan)
- [x] done
### T5 — pre-edit sensitive paths, session-start next task
- [x] done
### T6 — docs, version 0.7.0, bench
- [x] done

## Risks
- Stop hook gây phiền: chỉ block một lần mỗi lượt (stop_hook_active), tắt được bằng `verify_on_stop: false`, tắt trên nhánh khám phá.
- Regex secret báo nhầm: chỉ mẫu có tiền tố đặc trưng; người dùng tự `! git commit` để vượt.

## Log
- 2026-11-30 — probe xác nhận các lỗ: bash -c/eval/$()/find/xargs lọt, KEEL_GATE_MODE=off vô hiệu pre-push, ghi tay latest.json qua ship gate.
- 2026-11-30 — xong T1–T6, suite 115 test xanh. Bench: fast path không đổi (~24ms); `git push` 45→78ms vì quét secret.
- 2026-11-30 — e2e hook Stop với `claude -p` thật: bỏ qua theo yêu cầu người dùng (tốn token). Hook Stop mới chỉ kiểm bằng payload giả lập trong StopHookTest.
- 2026-11-30 — còn lọt (ngoài phạm vi): `xargs rm -rf < list` (đích trong stdin), `python -c` tuỳ ý.
