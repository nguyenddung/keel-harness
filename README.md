<p align="center"><img src="assets/keel-banner.svg" alt="KEEL — harness SDLC cho Claude Code" width="100%"></p>

# Keel

**Harness SDLC cá nhân cho Claude Code**: plan → cook → test → ship. Có hook chặn lệnh thật sự nguy hiểm, gate quy trình ở chế độ cảnh báo, và một audit log JSONL nằm trên máy bạn.

> *Keel* (sống thuyền) là phần giữ cho con thuyền đi thẳng. Harness này giữ cho agent đi đúng quy trình mà không khoá tay bạn.

Toàn bộ được viết mới, chỉ dùng thư viện chuẩn của Python ≥ 3.9 nên không cần `pip install`. Phân phối dưới dạng **plugin Claude Code** (repo này là một marketplace chứa 1 plugin).

📘 **Hướng dẫn đầy đủ:** [docs/HUONG-DAN.md](docs/HUONG-DAN.md) gồm cài đặt, từng skill, hook, cấu hình, CLI, audit log, kịch bản làm việc thật, mẹo, cách mở rộng và cập nhật.

🏗️ **Kiến trúc:** [docs/kien-truc.html](docs/kien-truc.html) (tải về rồi mở bằng trình duyệt): sơ đồ các lớp, luồng hook, evidence, vòng lặp test, cấu hình, hiệu năng, dùng với model khác, danh mục skill.

## Cài đặt

Từ GitHub (repo private nên dùng URL SSH; máy cần SSH key đã thêm vào GitHub):

```bash
claude plugin marketplace add git@github.com:nguyenddung/keel-harness.git
claude plugin install keel@keel
```

Hoặc từ bản clone trên máy:

```bash
claude plugin marketplace add ~/code/keel
claude plugin install keel@keel
```

Trong phiên Claude Code cũng có thể gõ `/plugin marketplace add ~/code/keel` rồi `/plugin install keel@keel`.

Muốn thử mà chưa cài: `claude --plugin-dir ~/code/keel/plugins/keel`.

**Lệnh `keel` và proxy CCS** (một lần trên mỗi máy, cần Node.js 18+):

```bash
keel install-cli --with-ccs   # chưa có lệnh keel: python3 <plugin>/scripts/keel.py install-cli --with-ccs
keel ccs ui              # cấu hình CCS lần đầu
keel ccs auth claude     # đăng nhập tài khoản của bạn
keel -P ccs              # mở Claude Code qua proxy, giao diện Keel
```

`--with-ccs` cài [CCS](https://docs.ccs.kaitran.ca) (`npm install -g @kaitranntt/ccs@latest`). Đã có lệnh `keel` thì chỉ cần `keel ccs install`; `keel ccs update` để cập nhật.

## Cập nhật

Mỗi khi Keel có bản mới, **một lệnh** cập nhật mọi chỗ Keel đang cài (scope `user`, và `project`/`local` của từng project):

```bash
keel upgrade              # xem trước: keel upgrade --dry-run
```

Rồi mở phiên Claude Code mới, hoặc gõ `/reload-plugins` trong phiên đang mở.

Lệnh này chạy `claude plugin marketplace update keel`, rồi `claude plugin update … --scope …` cho từng chỗ cài `keel@keel` và `keel-panel@keel` (bản cài theo project thì chạy ngay trong thư mục project đó, project đã xoá thì bỏ qua), in version cũ → mới, và trỏ lệnh `keel` sang bản mới.

**Xem đang chạy bản nào:**

```bash
claude plugin list | grep -A3 keel@keel     # version của từng scope
cat ~/.local/bin/keel                       # lệnh keel đang trỏ vào bản nào
```

**Lần đầu (máy đang ở bản cũ hơn 0.9.1, chưa có `keel upgrade`):**

```bash
claude plugin marketplace update keel
claude plugin update keel@keel --scope user
cd ~/code/keel && claude plugin update keel@keel --scope local   # nếu có cài scope local ở repo này
```

Từ đó về sau chỉ cần `keel upgrade`.

**Khi cập nhật không ăn:**

| Triệu chứng | Nguyên nhân | Cách xử lý |
|---|---|---|
| `marketplace update` báo `Connection closed` / `Connection refused` | mạng chặn SSH tới GitHub (hay gặp ở mạng công ty có proxy) | đổi mạng (vd. 4G) rồi chạy lại; thử `ssh -T git@github.com` phải thấy `Hi <user>!` |
| chạy xong vẫn báo "đã mới nhất" dù repo có code mới | người phát hành quên tăng `version` (Claude Code nhận bản mới theo version) | tăng version rồi push lại (xem [Phát hành bản mới](#phát-hành-bản-mới)) |
| phiên đang mở vẫn chạy bản cũ | plugin chỉ nạp khi khởi động | mở phiên mới hoặc `/reload-plugins` |
| lệnh `keel` trong terminal vẫn là bản cũ | `~/.local/bin/keel` chưa trỏ lại | `keel upgrade` tự trỏ lại; hoặc mở một phiên Claude Code (hook đầu phiên cũng trỏ lại) |

## Bắt đầu nhanh

```bash
cd ~/code/<repo> && keel init     # một lần cho mỗi repo: lệnh test, nhánh bảo vệ, pre-push hook
keel                               # Keel CLI: Claude Code + banner, thanh trạng thái, spinner, style Keel
> /keel:go thêm retry cho client HTTP   # Keel tự chọn đường đi và chạy hết chuỗi
> /keel:go                             # "bước tiếp theo là gì?"
```

Gõ `keel` thay cho `claude` để có giao diện Keel: banner dạng khung, thanh trạng thái khối màu, spinner tiếng Việt, output style `keel`, và profile model (`keel -P sonnet`, `keel -P deepseek`). Xem mục [Giao diện](#giao-diện).

Ba công cụ cho độ kỹ và tốc độ:
- `keel affected --run`: chỉ chạy test bị ảnh hưởng (theo đồ thị import Python), thay vì cả suite.
- `keel mutate`: kiểm xem test có bắt được phiên bản sai của chính các dòng vừa sửa không.
- `/keel:review`: mọi bug phải có một **test đỏ chứng minh** (agent `bug-prover`), nên không có báo động giả.

**Mới ở 1.3.0 (`/keel:artifact`: tạo trang HTML đẹp):**
- **`/keel:artifact`:** tạo, sửa và publish artifact trên claude.ai: dashboard, landing page, công cụ nhỏ, trang giải thích. Gọi bằng lệnh hoặc nói "tạo artifact", "làm trang". Skill lấy luật trang và hướng dẫn thiết kế trực tiếp từ server artifact, nên luôn theo bản mới nhất.
- **Kiểm trước khi publish:** theme sáng/tối, màn hình 360px, host được phép, escape dữ liệu, không lộ secret, dữ liệu mẫu phải ghi là mẫu.
- **Không có server artifact vẫn làm được:** skill kèm bản tóm tắt giới hạn của trang, khung HTML khởi đầu và nguyên tắc thiết kế; kết quả là một file HTML trên máy bạn.
- **Thanh trạng thái powerline (tuỳ chọn):** đặt `"statusline": {"powerline": true}` trong `~/.config/keel/cli.json`. Terminal cần một Nerd Font; không bật thì giao diện giữ nguyên.
- **keel-panel 1.1.2:** gõ `/taotrang` hoặc `/dashboard` để thấy gợi ý `/keel:artifact`.

**Mới ở 1.2.0 (`keel run`: chạy plan dài không cần người trông):**
- **`keel run <plan>`:** làm hết một plan đã duyệt theo kiến trúc harness mới của Anthropic. Mỗi task là một phiên Claude mới với context sạch. Task chỉ được tick khi lệnh `Verify:` của nó qua, và lệnh đó do Keel chạy, không phải do Claude báo. Xong task nào commit task đó.
- **Evaluator riêng:** cuối plan, Keel chạy lại mọi lệnh kiểm và cả suite, rồi một phiên khác chỉ có quyền đọc chấm toàn bộ diff với thái độ nghi ngờ. Lỗi `blocker`/`major` được đưa sang một phiên sửa rồi chấm lại. Tiêu chí nào không ai kiểm được thì để trống và báo bạn.
- **Dừng và chạy tiếp:** có trần tiền cho cả plan (`--max-usd`, mặc định 10, theo ước tính của Claude Code), trần số lần thử và số phút. Kẹt, hết tiền, lỗi API hay Ctrl-C đều chạy tiếp được bằng đúng lệnh cũ.
- **Không tự nới quyền:** phiên làm việc dùng `auto` mode, không bao giờ `bypassPermissions`, không push. Claude sửa plan hay config thì Keel khôi phục; commit chứa secret bị từ chối.
- **`keel plan check <plan>`:** chạy ngay lệnh kiểm của từng tiêu chí Done.
- Không thêm hook, không thêm token luôn nạp cho phiên thường. Nghiên cứu và nguồn: `.keel/research/261222-anthropic-harness-architecture.md`.

**Mới ở 1.1.0 (gọn hơn cho Claude Code 2.1.353, cài CCS cùng Keel, logo mới):**
- **Logo và banner mới:** tàu cướp biển lao thẳng tới, sống tàu là lưỡi kiếm đỏ, Kraken một mắt phía sau. Icon plugin dùng bản rút gọn để rõ ở cỡ nhỏ.
- **`research` chạy `context: fork`:** tài liệu tra cứu nằm trong một agent riêng, context chính chỉ nhận câu trả lời, nguồn và đường dẫn note.
- **Ít token hơn mỗi phiên:** `worktree` chỉ chạy khi gõ `/keel:worktree` (`/keel:go` tự tạo `git worktree` khi cần); mô tả của `verify`, `tdd`, `debug`, `fix` gọn hơn, giữ nguyên các cụm từ kích hoạt. Token luôn nạp thực tế giảm khoảng 10%.
- **Hook `Interrupt`:** audit log ghi lại những lượt bạn phải dừng Claude (chỉ ghi ai dừng, không ghi nội dung); `/keel:retro` dùng tín hiệu này để tìm chỗ tốn công nhất.
- **Cài proxy CCS cùng Keel:** `keel install-cli --with-ccs`, `keel ccs install`, `keel ccs update` (npm `@kaitranntt/ccs`, cần Node.js 18+); menu `keel ccs` tự hỏi cài khi máy chưa có.
- **keel-panel 1.1.1:** có icon, lỗi của panel không còn chặn prompt hay lệnh, test theo API mod mới; `claude plugin validate --strict` xanh lại sau 10 ngày đỏ.
- **Không ghi công Claude Code** trong commit và PR của repo này (`.claude/settings.json`).
- **Đo chất lượng:** 19 case eval chạy mô phỏng, chấm mù 2 lần mỗi bản: 1.0.5 và 1.1.0 cùng đạt 38/38, gọi đúng skill 24/24, điểm hữu ích 4,47/5 như nhau. 192 test.

**Mới ở 1.0.4 (eval cho tdd, verify, ship):**
- **3 case eval mới** (11 case tất cả): "thêm hàm slugify…", "xác nhận giúp là nó chạy đúng chưa", "đẩy nhánh này lên rồi tạo merge request". Chạy cả bộ có Keel và không có Keel: lần đầu tiên eval cho thấy Keel tạo khác biệt thật. Ở case `tdd`, có Keel thì đạt, không có Keel thì không.
- **`tdd` và `fix` khi không chạy được test** (không có shell, hoặc bạn tự áp code): Claude vẫn giữ đúng thứ tự, đưa test trước, nói rõ test phải fail thế nào, rồi mới đến code và lệnh chạy. Eval cho thấy trước đây Claude đưa code trước.
- **Description của `tdd` và `verify` rõ hơn:** `tdd` bắt được "thêm hàm", "viết hàm" (trigger 4/5, behaviour 5/5); `verify` bắt được "xác nhận giúp", "chạy đúng chưa" (trigger 5/5).

**Mới ở 1.0.3 (học từ docs và bài viết mới của Anthropic, 12/2026; `keel ccs`):**
- **`keel ccs`:** menu quản lý CCS / CLIProxy: mở trang quản lý, trạng thái + quota, tài khoản, đăng nhập một tài khoản cho mỗi provider (`--paste` khi không có trình duyệt), bật/tắt proxy, `ccs doctor --fix`. Keel chỉ gọi lệnh của ccs, không đọc hay in token. Hướng dẫn: `keel ccs guide` (trang HTML) hoặc docs/HUONG-DAN.md mục 2.8.
- **`keel plan goal <plan>`:** in một dòng `/goal` ghép từ các tiêu chí Done của plan, kèm lệnh `verified by:` của từng tiêu chí và trần số lượt. Dán vào phiên rồi rời máy: mỗi lần Claude định dừng, evaluator của `/goal` kiểm tra; chưa đạt thì Claude làm tiếp. Evaluator chỉ đọc hội thoại, nên điều kiện buộc Claude dán output kiểm chứng.
- **Đo skill bằng `claude plugin eval`:** `plugins/keel/evals/` có 8 case viết bằng câu người dùng thật, chạy có Keel và không có Keel. Lần đo đầu, `debug` chỉ được gọi 1/3 lần và `fix` 0/3. Sau khi viết lại description (ngôi thứ ba, nói rõ làm gì và khi nào dùng, từ khoá thật như "đổi", "chỉnh", traceback dán vào), cả hai lên 3/3. Cả bộ: trigger 7/7, case đối chứng (câu hỏi thuần) vẫn được trả lời thẳng.
- **Bỏ giả định lỗi thời:** `handoff` không còn dùng vì "context dài" (auto-compact lo việc đó) mà cho lúc bắt đầu lại từ đầu; `research` và `debug` dùng subagent để chạy song song hoặc lấy góc nhìn mới, không phải để "giữ context".
- **Reviewer có ví dụ hiệu chỉnh:** `standards-reviewer` có ví dụ thế nào là blocker, major, minor, và thế nào không phải finding, để không duyệt bừa cũng không bắt lỗi vặt.

**Mới ở 1.0.2 (menu khi mở, profile qua CCS):**
- **`keel` trần hỏi mở phiên nào:** trên terminal, gõ `keel` không kèm `-P` hiện một menu đánh số (Enter = mục 1, `q` = thoát). Danh sách là khoá `picker` trong `~/.config/keel/cli.json`: tên profile, hoặc `{"run": "<lệnh>"}` để chạy một launcher riêng. Có `-P`, `-p` hoặc `KEEL_PICKER=0` thì không hỏi.
- **Profile `ccs`:** `keel -P ccs` mở `ccs claude` với giao diện Keel; ccs vẫn lo định tuyến. Keel đi qua `CCS_CLAUDE_PATH` và một shim ghép settings giao diện dưới file của ccs (ccs thắng mọi khoá nó đặt); file ghép quyền 600, xoá khi claude thoát. Profile ccs khác: `{"via": "ccs", "ccs_profile": "<tên>"}`.

**Mới ở 1.0.1 (gợi ý lệnh `/`, keel-panel 1.1.0):**
- **Gợi ý theo từ khoá, có dấu hay không dấu đều được:** gõ `/loi`, `/lỗi`, `/bug` → `/keel:debug`; `/chay` → `/keel:test`; `/pr`, `/mr`, `/push` → `/keel:ship`; `/len`, `/kehoach` → `/keel:plan`; `/soat` → `/keel:review`… Các dòng này hiện ngay dưới gợi ý của Claude Code.
- **Lệnh Keel có mô tả tiếng Việt ngắn** trong danh sách gợi ý (vd. `/keel:debug  Tìm nguyên nhân lỗi trước khi sửa`).
- **Danh sách gợi ý không còn bị che:** bảng plan tự ẩn khi ô nhập bắt đầu bằng `/`, và mặc định chỉ còn **1 dòng**. Gõ `/keel-panel` để chuyển gọn → đầy đủ → ẩn.
- Việc theo dõi ô nhập dùng sự kiện không chặn bàn phím, nên gõ không chậm thêm.

**Mới ở 1.0.0 (giao diện):**
- **Thanh trạng thái khối màu:** mỗi thông tin một khối nền màu; màu cho biết trạng thái (test fail đỏ, context quá 80% vàng, từ 90% đỏ), plan và context có thanh tiến độ `▰▰▱▱▱`. `NO_COLOR` hoặc `style: "classic"` vẫn ra dòng chữ cũ.
- **4 theme:** `ocean` (mặc định), `forest`, `sunset`, `mono`. Xem trước và đổi bằng `keel cli theme [tên]`; truecolor khi terminal hỗ trợ, không thì 256 màu; khung và thanh tiến độ tự chọn sắc theo nền sáng/tối.
- **Banner dạng khung** khi gõ `keel`: repo, nhánh, gate, test, plan với thanh tiến độ, task kế tiếp, gợi ý lệnh; thẳng hàng cả với chữ Việt.
- **Thông báo hook cùng một dạng:** `⚓ KEEL ▸ CHẶN | GATE | HỎI | TEST…`, mỗi ý một dòng, dòng `→` cách xử lý.
- **`keel-panel` (thử nghiệm):** plugin mod hiện checklist plan đang mở ngay trên ô nhập, tự cập nhật; `/keel-panel` ẩn/hiện. Cài: `claude plugin install keel-panel@keel`.
- **Trang Release tự động:** push tag `v*` là GitHub tạo Release kèm ghi chú; `keel upgrade` cập nhật cả `keel-panel`.

**Mới ở 0.9.1:** `keel upgrade`: một lệnh cập nhật Keel ở mọi scope đang cài.

**Mới ở 0.9.0 (học từ các bài harness của Anthropic, 2025–2026):**
- **Không dời đích:** plan đã duyệt mà Claude định xoá hoặc đổi chữ một tiêu chí "Done when" thì hook hỏi bạn. Tick `[x]` vẫn tự do.
- **Sổ bài học `.keel/learnings.md`:** đầu phiên Claude được chỉ tới (chỉ đường dẫn và số mục, không tốn token cho nội dung). `retro` và `debug` ghi vào đó, cả nhóm dùng chung qua git.
- **Hội tụ nhanh hơn:** review chỉ xem lại phần diff mới, không lặp ý cũ, tối đa 3 vòng rồi chuyển cho bạn, tách riêng lỗi có sẵn (pre-existing), đọc `REVIEW.md` từ nhánh đích. Check fail 3 vòng liền thì dừng hỏi bạn. Cấm "chữa" test chập chờn bằng skip, sleep hay retry.
- **Gate chạy lại khi gắn nhãn:** workflow GitHub nghe thêm sự kiện `labeled`/`unlabeled`, nên gắn `keel-policy-change` là gate tự chạy lại.

**Mới ở 0.8.0 (bớt cản Claude):**
- **Ít chặn nhầm:** thân heredoc (`cat > f <<EOF`, `python3 - <<EOF`, `git commit -F - <<EOF`) và chuỗi trong nháy đơn là dữ liệu, không còn bị đọc như lệnh. Heredoc đưa vào shell (`bash <<EOF`, `… | sh`) vẫn bị soi.
- **Không hỏng lặng lẽ:** hook lỗi thì vẫn cho phiên chạy tiếp, nhưng lỗi được ghi lại. Đầu phiên và `keel doctor` sẽ báo khi có lỗi trong 24h.
- **`keel init --private`:** `.keel/` nằm trong `.git/info/exclude`, đồng nghiệp không thấy file nào của Keel.
- **`verify_on_stop: "notify"`:** chỉ báo cho bạn, không bắt Claude làm thêm lượt (không tốn token).
- **Ít token cố định hơn khoảng 38%:** mô tả skill và agent gọn lại (khoảng 2.075 → 1.286 token).

**Mới ở 0.7.0:**
- **verify-on-stop:** Claude sửa code rồi định dừng mà chưa chạy test thì bị nhắc đúng một lần, kèm cảnh báo nếu test vừa bị skip/xfail/`.only` hoặc bị xoá.
- **Chặn secret:** commit/push có private key, token AWS/GitHub/GitLab/Slack/Anthropic/OpenAI/Google/Stripe bị chặn, ở cả hook Claude lẫn git pre-push.
- **Guard kín hơn:** đọc vào trong `bash -c`, `eval`, `$(…)`, backtick, `xargs` và `find -exec`/`-delete`.
- **Evidence không làm giả được:** phải chạy đúng `test_command`, phải có ít nhất 1 test. Claude không ghi được `.keel/evidence` và không tự đặt được `KEEL_GATE_MODE`.
- **pre-edit:** hỏi bạn trước khi Claude sửa `.claude/settings*.json`, `.git/`, `~/.ssh`, shell rc.

Nhánh `spike/*`, `explore/*` hay `experiment/*` là **chế độ khám phá**: không gate, không bắt plan hay TDD; guard vẫn chạy. Hook đi đường nhanh: phần lớn lệnh Bash chỉ tốn khoảng **6ms** trên thời gian khởi động Python (0.3.0 tốn khoảng 65ms); đo bằng `keel bench`.

## Giao diện

Thanh trạng thái (cuối màn hình, luôn hiện), theme `ocean`:

```
 ⚓ KEEL  keel ⎇ main  ✓ test 996197c  ◆ warn  plan ▰▰▰▱▱ 3/5  Opus 5.5  ctx ▰▰▱▱▱▱ 34%  $0.42
```

Mỗi đoạn là một khối nền màu: khối test xanh lá khi evidence khớp HEAD, đỏ khi chưa test hoặc fail; khối context vàng khi quá 80%, đỏ từ 90%; gate `◆ warn` vàng, `◇ khám phá` trên nhánh `spike/*`.

Banner khi gõ `keel`:

```
╭───────────────────────────────────────────────────────╮
│ ⚓ K E E L   1.0.0                                    │
│                                                       │
│ repo   keel ⎇ main    gate ◆ warn                     │
│ test   ✓ 996197c                                      │
│ plan   261203-ui-1.0  ▰▰▰▰▰▰▱▱▱▱ 4/6                  │
│ tiếp   T5 — plugin keel-panel (mod)                   │
│ model  Claude (theo cài đặt của bạn)                  │
│                                                       │
│ /keel:go <việc>  ·  keel upgrade  ·  keel cli theme   │
╰───────────────────────────────────────────────────────╯
```

**Đổi theme:**

```bash
keel cli theme            # xem trước cả 4 theme ngay trong terminal
keel cli theme sunset     # ocean · forest · sunset · mono
```

Tuỳ chỉnh trong `~/.config/keel/cli.json` (`keel cli init` tạo file mẫu):

| Khoá | Giá trị | Tác dụng |
|---|---|---|
| `theme` | `ocean` · `forest` · `sunset` · `mono` | bảng màu |
| `background` | `auto` · `dark` · `light` | sắc của khung và thanh tiến độ; `auto` đoán từ `COLORFGBG` |
| `color_depth` | `auto` · `truecolor` · `256` | `auto` dùng truecolor khi `COLORTERM=truecolor` |
| `statusline.style` | `blocks` · `classic` | `classic` là dòng chữ cũ `⚓ keel │ … │ …` |
| `statusline.items` | `brand, repo, evidence, gate, plan, model, context, cost, effort` | chọn và sắp xếp các khối |

**Bảng plan trên ô nhập (`keel-panel`, thử nghiệm):**

```bash
claude plugin install keel-panel@keel     # một lần; keel upgrade sẽ cập nhật nó cùng Keel
```

Mở phiên mới, plan đang mở hiện ngay trên ô nhập, gọn trong **1 dòng**:

```
⚓ 261203-http-retry  ▰▰▰▰▱▱▱▱ 3/5  ▸ T4 — retry on timeout
```

- `/keel-panel` chuyển vòng: **gọn** (1 dòng) → **đầy đủ** (checklist `✔` xong, `▸` đang làm, `○` chưa làm) → **ẩn**.
- Khi bạn gõ lệnh bắt đầu bằng `/`, bảng tự ẩn để danh sách gợi ý có đủ chỗ; gửi lệnh xong bảng hiện lại.
- Tự cập nhật sau mỗi lần Claude sửa file hoặc kết thúc lượt.

**Gợi ý lệnh theo từ khoá** (cũng nằm trong `keel-panel`): gõ `/` rồi một từ, có dấu hay không dấu đều được, Keel thêm các lệnh khớp vào cuối danh sách gợi ý:

| Gõ | Gợi ý |
|---|---|
| `/loi` `/lỗi` `/bug` `/crash` | `/keel:debug` |
| `/chay` `/test` | `/keel:test` |
| `/pr` `/mr` `/push` `/merge` | `/keel:ship` |
| `/len` `/kehoach` `/plan` | `/keel:plan` |
| `/soat` `/review` | `/keel:review` |
| `/sua` `/fix` | `/keel:fix` |
| `/bangiao` `/handoff` | `/keel:handoff` |
| `/timhieu` `/tracuu` | `/keel:research` |
| `/taotrang` `/dashboard` | `/keel:artifact` |

Lệnh Keel trong danh sách cũng có mô tả tiếng Việt ngắn. Cần Claude Code ≥ 2.1.287.

**Thông báo của hook** cùng một dạng:

```
⚓ KEEL ▸ GATE
  ! Keel ship gate: no test evidence for HEAD.
  → gate warn theo default: vẫn cho chạy
```

## Quy trình

| Bước | Skill | Kết quả |
|---|---|---|
| Làm rõ yêu cầu | `/keel:grill` | `brief.md`: mục tiêu, Done, phạm vi, ràng buộc |
| Chọn cách làm | `/keel:brainstorm` | `decision.md`: 2–4 phương án, chọn một, lý do |
| Lên kế hoạch | `/keel:plan` | `.keel/plans/<ngày>-<slug>/plan.md`: các task nhỏ, viết test trước |
| Triển khai | `/keel:cook` | làm từng task theo TDD, tick task, ghi Log; có thể giao cho subagent `implementer` |
| Triển khai không người trông | `keel run <plan>` (gõ trong terminal) | mỗi task một phiên mới, kiểm bằng lệnh, evaluator chấm cuối, commit từng task |
| Kiểm thử | `/keel:test` | chạy test suite và ghi evidence cho commit HEAD |
| Review | `/keel:review` | 2 subagent song song: `spec-reviewer` + `standards-reviewer` |
| Ship | `/keel:ship` | push, mở MR (GitLab) hoặc PR (GitHub), mô tả kèm evidence |

Skill bổ trợ:
- **`/keel:fix`**: lối nhanh cho thay đổi nhỏ, vẫn viết test trước.
- **`/keel:debug`**: tìm nguyên nhân gốc theo 4 pha.
- **`/keel:tdd`**: kỷ luật red–green–refactor.
- **`/keel:verify`**: không tuyên bố "xong" khi chưa có bằng chứng chạy trong phiên.
- **`/keel:worktree`**: làm việc trên nhánh riêng trong git worktree.
- **`/keel:handoff`**: ghi chú bàn giao để phiên khác làm tiếp.
- **`/keel:retro`**: rút kinh nghiệm, đề xuất cải thiện môi trường.
- **`/keel:research`**: tra cứu từ nguồn gốc và lưu ghi chú có trích dẫn.
- **`/keel:artifact`**: tạo, sửa và publish trang HTML trên claude.ai (dashboard, landing page, công cụ nhỏ, trang giải thích).

Các skill kỷ luật (`tdd`, `verify`, `debug`) được Claude tự gọi khi phù hợp. Những skill còn lại bạn gọi bằng `/keel:<tên>` hoặc nói bằng lời ("lên plan", "chạy test", "tạo MR"…).

## Hook

| Hook | Khi nào | Làm gì |
|---|---|---|
| `pre-bash` | trước mỗi lệnh Bash | **Chặn luôn**: `rm -rf` trên `/`, `~`, `.` hoặc thư mục hệ thống; force push, xoá hay `--mirror` nhánh được bảo vệ; `dd`/`mkfs` vào ổ đĩa; fork bomb. **Cảnh báo**: `git reset --hard`, `git clean -f`, `curl … \| sh`, `commit --no-verify`, force push nhánh thường không có `--force-with-lease`. **Gate quy trình**: commit hoặc push thẳng lên nhánh được bảo vệ; `git push --no-verify`; `git push`, `glab mr create`, `gh pr create` khi chưa có evidence test pass cho HEAD. |
| `pre-edit` | trước Edit/Write | **Chặn** ghi `.keel/evidence`. **Hỏi bạn** trước khi sửa config Keel, `.claude/settings*.json`, `.git/`, `~/.ssh`, shell rc, hoặc khi xoá/đổi tiêu chí "Done when" của plan đã duyệt. |
| `session-start` | đầu phiên, sau compact/resume | thêm vài dòng trạng thái vào context: quy trình, nhánh, evidence, plan đang mở và task kế tiếp, đường dẫn sổ bài học `.keel/learnings.md` |
| `stop` | Claude kết thúc một lượt | **verify-on-stop**: còn file code được sửa sau lần chạy test cuối, hoặc test vừa bị skip/xoá, thì nhắc Claude **một lần** (chạy test hoặc nói vì sao không cần). Không lặp, tắt trên nhánh khám phá. |
| `audit` | sau mỗi tool, prompt, subagent, cuối phiên | ghi một dòng JSONL vào `~/.local/state/keel/audit/<ngày>.jsonl` (chạy nền, không làm chậm phiên) |
| **CI gate** (`keel ci check`, mỗi repo) | mỗi MR/PR trên GitLab CI hoặc GitHub Actions | **chặn cứng, fail-closed**: test phải pass và thật sự chạy; không file cấm (`.env`, key…); không secret trong dòng thêm mới; không tự sửa policy/CI nếu thiếu nhãn `keel-policy-change`; (tuỳ chọn) bắt buộc plan xong, ngưỡng mutation. Policy đọc từ nhánh đích nên MR không tự nới được. Cài: `keel ci init`. Xem [mục 6.6](docs/HUONG-DAN.md#66-chặn-cứng-trên-ci-keel-ci). |
| **git pre-push** (tuỳ chọn, mỗi clone) | **mọi** `git push`, kể cả lệnh bạn tự gõ hay IDE | chặn force push hoặc xoá nhánh được bảo vệ; gate khi commit được push chưa có evidence pass, hoặc khi push thẳng lên nhánh bảo vệ. Cài: `keel prepush install` (`--chain` nếu repo đã có hook). Xem [mục 6.5](docs/HUONG-DAN.md#65-git-pre-push-hook-chặn-cả-lệnh-push-bạn-tự-gõ). |

Gate quy trình theo `gate_mode`:
- `warn` (mặc định): in cảnh báo rồi vẫn cho chạy.
- `block`: chặn.
- `off`: tắt gate.

Lệnh nguy hiểm luôn bị chặn dù `gate_mode` là gì. Nếu chính hook gặp lỗi, nó bỏ qua và để phiên chạy tiếp (fail-open), nên lỗi của Keel không bao giờ khoá phiên của bạn.

**Giới hạn:** bộ phân tích lệnh chỉ là best-effort. Nó tách lệnh theo `;`, `&&`, `||`, `|` và đọc vào trong `bash -c`, `eval`, `$(…)`, backtick, `xargs`, `find -exec` (tối đa 3 tầng), nhưng không đọc script hay `python -c`. Đây là lưới an toàn, không phải sandbox.

**Riêng tư:** audit log không ghi nội dung prompt (chỉ độ dài), và với Bash chỉ ghi tên chương trình + subcommand (ví dụ `git push`), không ghi tham số. Muốn ghi đủ lệnh thì đặt `audit.log_commands: true`.

## Nút bật/tắt

`/keel:toggle` (trong Claude Code) hoặc `keel status` (trong terminal) để xem trạng thái. Có 6 công tắc: `all` (tổng), `guard`, `gate`, `audit`, `context`, `verify` (nhắc chạy test trước khi dừng).

```text
keel toggle all off          # tắt toàn bộ hook Keel
keel toggle guard            # đảo trạng thái guard
keel gate block              # gate chặn thật (warn | block | off)
keel toggle audit off --repo # chỉ cho repo hiện tại
```

Claude **không được tự tắt** `all`/`guard`/`gate`/`audit`/`verify`, hay tự đặt `KEEL_GATE_MODE`: hook sẽ chặn. Bạn tự gõ với dấu `!`, ví dụ `! keel toggle guard off`. Chi tiết ở [mục 8.5 của hướng dẫn](docs/HUONG-DAN.md#85-nút-bậttắt).

## Cấu hình

Thứ tự ưu tiên tăng dần: mặc định → `~/.config/keel/config.json` → `<repo>/.keel/config.json` → biến môi trường `KEEL_GATE_MODE`.

```json
{
  "gate_mode": "warn",
  "protected_branches": ["main", "master", "develop", "production", "release/*"],
  "audit": { "enabled": true, "log_commands": false },
  "language": "vi",
  "test_command": "uv run pytest -q"
}
```

Xem [`examples/config.json`](examples/config.json).

## Dữ liệu trong repo dự án

```
.keel/
  plans/<YYMMDD-slug>/plan.md, brief.md, decision.md   ← nên commit (review được)
  research/*.md                                       ← nên commit
  learnings.md                                        ← nên commit: sổ bài học của repo, cả nhóm dùng chung
  evidence/latest.json, log.jsonl                     ← gitignore (theo máy)
  handoff/*.md                                        ← gitignore
  config.json                                         ← tuỳ chọn, nên commit
```

Keel tự tạo `.keel/.gitignore` để loại `evidence/` và `handoff/`.

**Sổ bài học `.keel/learnings.md`:** mỗi dòng `- …` là một điều về repo mà đọc code không thấy (lệnh test phải chạy từ đâu, môi trường cần gì, chỗ dễ nhầm…). Đầu phiên Claude chỉ được báo đường dẫn và số mục, tự đọc khi cần. `/keel:retro` và `/keel:debug` ghi thêm; bạn cũng có thể tự viết. Giữ dưới khoảng 60 dòng, gộp dòng trùng, xoá dòng đã cũ.

## CLI

Lệnh `keel` nằm ở `~/.local/bin/keel` (cài bằng `keel init`, `/keel:toggle`, hoặc `python3 <plugin>/scripts/keel.py install-cli`). Hay dùng:

```bash
keel upgrade                         # cập nhật Keel ở mọi scope
keel init                            # thiết lập Keel cho repo hiện tại
keel status                          # trạng thái các công tắc
keel doctor                          # kiểm tra cài đặt, lỗi hook 24h qua
keel plan list                       # các plan và trạng thái
keel plan check <plan>               # chạy lệnh kiểm của từng tiêu chí Done
keel run <plan> --dry-run            # xem trước; bỏ --dry-run để chạy plan không cần người trông
keel evidence record -- uv run pytest -q   # chạy test và ghi evidence cho HEAD
keel evidence status                 # evidence có còn khớp HEAD không
keel affected --run                  # chỉ chạy test bị ảnh hưởng
keel audit --days 7                  # tóm tắt audit log
keel bench                           # đo độ trễ của hook
```

Đầy đủ ở [mục 9 của hướng dẫn](docs/HUONG-DAN.md#9-cli-keel).

## Phát triển

```bash
python3 -m unittest discover -s plugins/keel/tests -v   # test (stdlib, không cần pytest)
claude plugin validate --strict .                       # kiểm marketplace
claude plugin validate --strict plugins/keel            # kiểm plugin
claude --plugin-dir plugins/keel plugin details keel    # thành phần + chi phí token
```

### Phát hành bản mới

1. Code trên nhánh riêng, test xanh: `python3 -m unittest discover -s plugins/keel/tests -q`.
2. Tăng `version` ở **cả hai** file `plugins/keel/.claude-plugin/plugin.json` và `.claude-plugin/marketplace.json` (2 chỗ). Không tăng thì máy khác chạy `keel upgrade` sẽ không thấy bản mới.
3. `python3 tools/maintain.py --fix`: đồng bộ số test/skill và version trong docs.
4. Thêm mục "Mới ở x.y.z" trong README, commit, merge vào `main`, push.
5. Gắn tag và push: `git tag -a vX.Y.Z -m "Keel X.Y.Z" && git push origin vX.Y.Z`. Workflow `release` tự tạo trang Release trên GitHub, ghi chú lấy từ mục "Mới ở X.Y.Z" của README.
6. Trên mỗi máy: `keel upgrade`.

Cấu trúc:

```
.claude-plugin/marketplace.json
plugins/keel/
  .claude-plugin/plugin.json
  skills/<tên>/SKILL.md      18 skill
  agents/*.md                implementer, spec-reviewer, standards-reviewer, bug-prover
  hooks/hooks.json           đăng ký hook
  hooks/keel_hook.py         entry point: pre-bash | pre-edit | session-start | stop | audit
  scripts/themes.py          bảng màu, truecolor/256, đo độ rộng chữ
  scripts/guard_rules.py     luật đánh giá lệnh Bash
  scripts/keel_lib.py        config, git, evidence, plan, audit
  scripts/keel.py            CLI
  scripts/prepush.py         git pre-push hook
  scripts/ci_gate.py         keel ci (gate trên CI)
  scripts/fastpath.py        bộ lọc nhanh không import
  scripts/init_repo.py       keel init / keel state
  scripts/bench.py           keel bench
  scripts/affected.py        keel affected (đồ thị import)
  scripts/mutate.py          keel mutate
  scripts/run_plan.py        keel run / keel plan check
  scripts/cli_launch.py      keel (Keel CLI)
  scripts/statusline.py      thanh trạng thái
  output-styles/keel.md      output style
  templates/plan.md
  tests/test_keel.py
plugins/keel-panel/          mod: bảng plan trên ô nhập (hooks/register.tsx, test: claude plugin test)
tools/maintain.py            bot bảo trì (đồng bộ docs, dọn nhánh)
tools/health.py              nhật ký sức khoẻ hằng ngày (docs/health/YYYY-MM.md)
tools/release_notes.py       ghi chú Release từ README (workflow release)
.keel/learnings.md           sổ bài học của chính repo Keel
```

## Bảo trì tự động

- **`maintenance`** (GitHub Actions, 08:00 mỗi ngày): đồng bộ số skill/agent/test/version trong docs, nâng version trong `marketplace.json` (không bao giờ hạ), gỡ file rác bị track, chạy `keel ci check`, rồi commit `chore(maintenance): …` lên `main`. Bot cũng xoá các nhánh đã merge quá 3 ngày. Code của bot nằm ở `tools/maintain.py`, có test riêng.
  Mỗi ngày bot còn cài **bản Claude Code mới nhất** từ npm, chạy test và `claude plugin validate --strict` (marketplace · keel · keel-panel), rồi ghi một dòng vào `docs/health/YYYY-MM.md`, commit `chore(health): <ngày> · Claude Code <bản> · <số> test ✔ · validate ✔`. Mỗi ngày là một dòng mới, nên ngày nào bot chạy thành công cũng có một commit. Commit đó cho biết Keel còn chạy được với Claude Code hôm nay hay không. Test hoặc gate fail thì bot không push, và tab Actions báo đỏ. Code nằm ở `tools/health.py` (test: `tools/test_health.py`).
- **`stale`** (thứ Hai hằng tuần): gắn nhãn `stale` cho issue im lặng 60 ngày và PR im lặng 30 ngày, rồi đóng sau 14 ngày nếu vẫn không ai động tới. Nhãn `pinned`, `security`, `keel-policy-change` và PR của Dependabot không bị đụng tới.
- **Dependabot**: mỗi thứ Hai mở PR `chore(deps): …` để nâng phiên bản các GitHub Action.
- **`release`**: push tag `v*` → trang Release trên GitHub, ghi chú lấy từ README; tag cũ chưa có Release được tạo bù.

**Duyệt PR của Dependabot:** PR sửa `.github/workflows`, nên `keel-gate` báo đỏ ở mục `policy` cho tới khi bạn duyệt:
1. Đọc release notes của action (link có trong PR), nhất là các bản lên số lớn (v4 → v7).
2. Gắn nhãn `keel-policy-change`. Gate tự chạy lại (workflow nghe sự kiện `labeled`) và phải xanh.
3. Merge. GitHub tự xoá nhánh của Dependabot; nhánh còn sót thì bot `maintenance` dọn sau 3 ngày.

GitHub hay chạy lịch tự động trễ vài giờ, nên bot 08:00 có thể chạy lúc 00:00–06:00. Đó không phải lỗi. Xem lần chạy ở tab **Actions → maintenance**.

Xem [mục 13.6](docs/HUONG-DAN.md#136-bot-bảo-trì-hằng-ngày).

## Cảm hứng

Ý tưởng (không phải code) học từ: kiến trúc hook ba hạng và gate theo artifact của [sdlc-harness](https://github.com/hieubui2409/sdlc-harness-release); chuỗi brainstorm → plan → subagent-driven development và quy tắc "evidence over claims" của [obra/superpowers](https://github.com/obra/superpowers); grill-me, review hai lăng kính và handoff/retro của [mattpocock/skills](https://github.com/mattpocock/skills); định dạng skill của [anthropics/skills](https://github.com/anthropics/skills); khoá tiêu chí hoàn thành, sổ bài học do model tự chọn và luật hội tụ review/verify từ các bài [Effective harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents), [The components of agent memory](https://www.anthropic.com/engineering/components-of-agent-memory), [How the Claude Code team thinks about verification](https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/) và [How the Claude Code team does code review](https://claude.dev/blog/solving-code-review-at-anthropic/).

## License

MIT, xem [LICENSE](LICENSE).
