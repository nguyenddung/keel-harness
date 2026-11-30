# Keel 0.8.0: bớt cản Claude, dùng được rộng rãi

Status: done
Created: 2026-11-30
Branch: feat/less-friction

## Goal
Keel chỉ can thiệp khi thật sự có rủi ro: không chặn nhầm text trong heredoc/nháy đơn, không tốn lượt khi không cần,
không lặng lẽ mất bảo vệ, không để lại dấu vết trong repo team, và ít token cố định hơn.

## Done when
- [x] Probe: 5 lệnh vô hại (heredoc python/cat, nháy đơn chứa `$()`, chuỗi fork bomb trong nháy/heredoc) không bị chặn; 3 lệnh nguy hiểm (heredoc vào bash, `"$(…)"`, fork bomb thật) vẫn bị chặn — verified by: GuardRulesTest
- [x] Hook lỗi được ghi lại; session-start và `keel doctor` báo khi có lỗi trong 24h — verified by: HookHealthTest
- [x] `keel init --private`: `.keel/` vào `.git/info/exclude`, không file nào của Keel hiện trong `git status` — verified by: CliTest
- [x] `verify_on_stop: "notify"`: chỉ báo người dùng (systemMessage), không bắt Claude làm thêm lượt — verified by: StopHookTest
- [x] Token cố định (mô tả skill + agent) giảm ≥ 30% mà vẫn giữ từ khoá kích hoạt — verified by: đo trước/sau
- [x] Suite xanh, `keel ci check` QUA

## Out of scope
- Dịch toàn bộ thông báo hook sang tiếng Anh (i18n): việc lớn, làm riêng.

## Tasks
### T1 — guard hiểu heredoc và nháy đơn
- [x] done
### T2 — hook health: ghi lỗi, báo ở session-start/doctor
- [x] done
### T3 — keel init --private
- [x] done
### T4 — verify_on_stop notify mode
- [x] done
### T5 — gọn mô tả skill/agent, docs, 0.8.0
- [x] done

## Log
- 2026-11-30 — probe: 4/5 lệnh vô hại bị chặn nhầm (heredoc cat, nháy đơn `$()`, chuỗi fork bomb ×2). Chính lệnh probe đầu tiên bị guard chặn.
- 2026-11-30 — sau T1: probe 0/5 chặn nhầm, 3/3 lệnh nguy hiểm vẫn bị chặn; thêm lối lách `cat <<EOF | bash` vào test và chặn nó.
- 2026-11-30 — T5: token cố định ~2.075 → ~1.286 (−38%, ước lượng bytes/3.5). Chưa đo lại độ chính xác kích hoạt skill bằng model thật.
