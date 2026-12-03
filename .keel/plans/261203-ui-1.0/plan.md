# Keel 1.0.0 — giao diện khối màu, theme, bảng plan

Status: done
Created: 2026-12-03
Branch: feat/ui-1.0

## Goal
Giao diện Keel đẹp và dễ đọc hơn theo lựa chọn người dùng duyệt trên artifact "Duyệt giao diện Keel"
(review/ui v3): phong cách khối màu, theme mặc định Biển, làm đủ 5 phần. Sau đó phát hành bản mới
trên GitHub (tag + trang Release tự động) và cài lên máy.

## Done when
- [x] Thanh trạng thái kiểu khối màu (ô nền màu, thanh tiến độ plan và context; test fail → đỏ, context > 80% → vàng, ≥ 90% → đỏ); NO_COLOR hoặc `style: "classic"` vẫn ra dòng cũ — verified by: StatuslineBlocksTest
- [x] 4 theme (ocean, forest, sunset, mono), truecolor khi COLORTERM báo, 256 màu nếu không; `keel cli theme [tên]` liệt kê/xem trước/đặt theme — verified by: ThemeTest
- [x] Banner dạng khung: repo, nhánh, gate, test, plan + thanh tiến độ, task kế tiếp, gợi ý lệnh; khung thẳng hàng cả với chữ Việt và ⚓; không phải TTY thì ra chữ thường — verified by: BannerTest
- [x] Thông báo hook cùng một kiểu: `⚓ KEEL ▸ <NHÃN>` + từng ý + dòng `→` cách xử lý — verified by: NoticeTest + test cũ vẫn xanh
- [x] Plugin `keel-panel` (mod): dải trên ô nhập hiện checklist plan đang mở, tự cập nhật, lệnh `/keel-panel` bật/tắt; `claude plugin validate` sạch, `claude plugin test` xanh — verified by: `claude plugin test plugins/keel-panel`
- [x] `keel upgrade` cập nhật cả keel-panel nếu đã cài — verified by: UpgradeTest
- [x] Workflow `release.yml`: push tag `v*` → GitHub Release kèm ghi chú "Mới ở x.y.z" trong README — verified by: lần chạy thật khi push tag v1.0.0

## Out of scope
- Đổi màu chữ trong câu trả lời của Claude (do Claude Code vẽ).
- Pane bên cạnh chat (chỉ làm dải trên ô nhập).

## Approach
- `scripts/themes.py`: bảng màu + chuyển hex → SGR truecolor/256; nền terminal tự đoán từ COLORFGBG hoặc `background` trong cli.json.
- Status line/banner dùng themes.py; kiểu cũ giữ nguyên khi NO_COLOR hoặc style classic.
- Mod là plugin riêng `plugins/keel-panel` trong cùng marketplace (hooks.json của mod có định dạng `modules`, khác plugin chính).

## Tasks
### T1 — themes.py + keel cli theme
- [x] done
### T2 — status line khối màu
- [x] done
### T3 — banner khung
- [x] done
### T4 — thông báo hook thống nhất
- [x] done
### T5 — plugin keel-panel (mod)
- [x] done
### T6 — keel upgrade biết keel-panel, release.yml, docs, 1.0.0
- [x] done

## Log
- 2026-12-03 — Người dùng duyệt qua artifact: style blocks, theme ocean, parts statusline/banner/themes/notices/panel, ghi chú "đồng ý duyệt và update cho tôi".
- 2026-12-03 — Xong. 160 test Keel + 3 test mod (claude plugin test) + release notes tests OK; validate --strict sạch;
  tsc sạch cho mod. Bench edit p50 ~26 ms (không đổi). Mod đóng gói thành plugin riêng keel-panel vì hooks.json
  của mod dùng định dạng `modules`. release.yml lấy script/README từ main nên tag cũ cũng có notes.
