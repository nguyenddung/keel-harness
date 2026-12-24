# Dự phòng: khi không có server artifact

Bản tóm tắt do Keel tự viết, đối chiếu lần cuối 24/12/2026. Có tool `guide` thì dùng `guide`, vì luật có thể đã đổi.

## Giới hạn của trang

| Việc | Được | Không được |
|---|---|---|
| Script | nội tuyến; cdnjs, jsDelivr (npm), unpkg | host khác |
| CSS | nội tuyến; Google Fonts, cdnjs, jsDelivr (npm), unpkg | host khác |
| Ảnh, media | `data:`, `blob:`, SVG nội tuyến | ảnh từ URL ngoài (không hiện, không báo lỗi) |
| Mạng | file đi kèm trang | `fetch`, XHR, WebSocket sang host khác |
| Hộp thoại | tự dựng bằng HTML | `alert`, `confirm`, `prompt`, `window.print` |
| Thiết bị | chọn file, kéo thả file | camera, micro, vị trí khi chưa khai capability |
| Mở trang ngoài | thẻ `<a href>` thường | `window.open` |
| Clipboard | ghi, trong lúc xử lý một cú bấm | đọc |

- Ghim phiên bản chính xác cho thư viện ngoài và đặt font dự phòng.
- `localStorage` chỉ nằm trong trình duyệt của một người và có thể lỗi: bọc `try/catch`, chỉ dùng cho nháp và tuỳ chọn nhỏ. Dữ liệu cần giữ lâu hoặc dùng chung thì cần capability `db`.
- Form không có nơi gửi: bắt `submit`, gọi `preventDefault()`, xử lý bằng script.

## Khung khởi đầu

Đổi màu và font theo chủ đề; giữ cách xử lý theme và bề rộng.

```html
<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<title>Tên trang</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  :root { color-scheme: light; --nen: #ffffff; --chu: #17191c; --nhan: #b3261e; --vien: #d4d7db; }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) { color-scheme: dark; --nen: #14161a; --chu: #eceef1; --nhan: #ff8a80; --vien: #3a3f47; }
  }
  :root[data-theme="dark"] { color-scheme: dark; --nen: #14161a; --chu: #eceef1; --nhan: #ff8a80; --vien: #3a3f47; }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--nen); color: var(--chu); font: 1rem/1.6 system-ui, sans-serif; }
  main { max-width: 72rem; margin: 0 auto; padding: 2rem 1.25rem; }
  h1 { font-size: clamp(1.9rem, 5vw, 3.2rem); line-height: 1.1; text-wrap: balance; }
  p { max-width: 65ch; }
  img, svg { max-width: 100%; height: auto; }
  .cuon { overflow-x: auto; }
  :focus-visible { outline: 3px solid var(--nhan); outline-offset: 2px; }
  @media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }
</style>
</head>
<body>
<main>
  <h1>Điều người xem cần biết nhất</h1>
  <div class="cuon"><!-- bảng, code, sơ đồ rộng --></div>
</main>
</body>
</html>
```

## Thiết kế

- **Một điểm nhấn.** Màn hình đầu có một thứ đáng nhìn: con số chính kèm biểu đồ, công cụ đang chạy, hoặc một hình vẽ của chính chủ đề. Mọi thứ quanh nó giữ yên.
- **Kết luận trước.** Tiêu đề trang số liệu là điều rút ra được ("Độ trễ giảm một nửa sau khi bật cache"), không phải tên bảng ("Báo cáo độ trễ").
- **Ít màu, mỗi màu một việc.** Một nền, một màu chữ, một màu nhấn. Màu trạng thái luôn đi kèm chữ. Tương phản chữ thường tối thiểu 4,5:1 ở cả hai theme.
- **Chữ tạo tính cách.** Tối đa hai họ chữ, kiểm cả dấu tiếng Việt. Cỡ chữ theo thang rõ ràng, chữ đọc từ 16px.
- **Khoảng cách thay cho khung.** Nhóm bằng khoảng trắng và đường kẻ trước; chỉ đóng khung khi thứ bên trong là một đối tượng riêng.
- **Tránh vẻ làm sẵn:** gradient tím, lưới thẻ giống hệt nhau, emoji làm icon, câu khẩu hiệu chung chung, số liệu hay lời khen bịa.
- **Công cụ mở ra là dùng được:** có sẵn dữ liệu ví dụ (ghi rõ là ví dụ), nút tối thiểu 44px, dùng được bằng bàn phím.

## Sơ đồ

SVG nội tuyến với `viewBox`, nét và chữ dùng `currentColor` để hợp cả hai theme. Mỗi hình nói một ý, mũi tên có nhãn động từ ("ghi", "đọc mỗi 30 giây"). Thêm `role="img"`, `aria-label` và một câu chú thích. Câu văn nói nhanh hơn thì không vẽ.
