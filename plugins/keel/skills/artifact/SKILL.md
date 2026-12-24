---
name: artifact
description: Build, edit and publish a well-designed artifact (a self-contained HTML page on claude.ai) — dashboard, landing page, small tool, explainer. Use for "tạo artifact", "làm trang", "làm dashboard", "trang giải thích", "publish lên claude.ai". Not for pages of the app in this repo.
---

# Artifact — trang HTML đẹp, đúng luật, publish được

Artifact là một trang HTML do claude.ai host; mới tạo thì chỉ chủ sở hữu xem được.

**Hướng dẫn sống là nguồn chính.** Luật trang và API đổi theo phiên bản, nên đọc từ server artifact thay vì nhớ lại. Tên tool dưới đây có tiền tố `mcp__claude-artifacts__`; chưa thấy thì tìm bằng ToolSearch trước khi kết luận là không có.

| Khi | Gọi |
|---|---|
| Bắt đầu một trang mới | `guide` với `intent`: `slides`, `design` hoặc `other` |
| Trước lần publish đầu tiên trong phiên | `guide` với `topic: "pages"` |
| Viết trang mới hoặc đổi giao diện | `topic: "design"` |
| Landing page, game, công cụ dùng lâu dài | thêm `topic: "editorial"` |
| Trang có sơ đồ | `topic: "diagrams"` |
| Hiện artifact khác trong trang | `topic: "embedding"` |
| Cần lưu dữ liệu, gọi connector, hỏi Claude, cho tải file, biết ai đang xem | `describe_capabilities`, không đoán API |

Không có server artifact: đọc [references/du-phong.md](references/du-phong.md), viết file HTML theo đó rồi đưa đường dẫn file. Không tự đưa lên dịch vụ host khác.

## Quy trình

1. **Chọn điểm xuất phát.** `guide` với `intent` cho biết có type hợp không (slide, bảng tính, dashboard…). Có thì `create_from_type` rồi làm theo hướng dẫn nó trả về, bỏ qua các bước sau.
2. **Chốt một ý thiết kế** trong một câu: trang này về cái gì, người xem phải thấy gì trong giây đầu tiên. Màu, chữ và hình chính lấy từ chủ đề đó, không lấy từ mẫu quen tay.
3. **Viết** một file HTML hoàn chỉnh trong thư mục làm việc: `<!DOCTYPE html>`, `<title>` 2–4 từ, viewport, CSS và JS nội tuyến.
4. **Tự kiểm** theo danh sách dưới. Xem được trang thì xem một lần, sửa một lần.
5. **Publish** bằng `publish_files` (`as: "index.html"`, `path` tuyệt đối, `title`, `icon`). Không có thì `publish_version`.
6. **Trả lời** một câu nói trang là gì, kèm link. Không dán lại nội dung trang.

**Sửa artifact đã có:** lấy `version` bằng `get_artifact` hoặc `read_artifact`. Sửa nhỏ dùng `edit_version`; thay cả trang thì publish lại với `slug` và `base_version`. Trang đã chia sẻ thì truyền thêm `shared_live`. Gặp conflict thì đọc lại bản mới rồi sửa trên đó, không ghi đè.

## Kiểm trước khi publish

- [ ] Script, CSS, font chỉ tải từ host được phép; ảnh nhúng `data:` hoặc `blob:`; không `fetch` sang host khác.
- [ ] Đọc tốt khi `data-theme` là `light`, là `dark`, và khi không có. `body` có nền rõ ràng.
- [ ] Rộng 360–400px không cuộn ngang cả trang; bảng, code, sơ đồ rộng có khung cuộn riêng.
- [ ] Không dùng `alert`, `confirm`, `prompt`, `window.print`; không tự tải file khi chưa khai `downloads`.
- [ ] Dữ liệu từ ngoài chèn bằng `textContent` hoặc đã escape.
- [ ] Trang có ô nhập thì không mất nội dung đang gõ khi trang tải lại.
- [ ] Số liệu khớp nguồn; dữ liệu mẫu ghi rõ là mẫu.
- [ ] Không có secret, token hay dữ liệu khách hàng: ai mở được trang đều đọc được toàn bộ mã nguồn.
