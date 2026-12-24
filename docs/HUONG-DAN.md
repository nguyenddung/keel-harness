# Hướng dẫn sử dụng Keel trong Claude Code CLI

Tài liệu đầy đủ: cài đặt, từng skill, hook, cấu hình, CLI, audit log, các kịch bản làm việc thật và mẹo để khai thác hết sức mạnh của Keel.

> Phiên bản: Keel 1.3.0 · Claude Code ≥ 2.1 · Python ≥ 3.9 (chỉ thư viện chuẩn)

## Mục lục

1. [Keel là gì, trong 30 giây](#1-keel-là-gì-trong-30-giây)
2. [Cài đặt](#2-cài-đặt)
3. [Bức tranh tổng thể](#3-bức-tranh-tổng-thể)
4. [Từng skill: khi nào dùng, gõ gì, được gì](#4-từng-skill-khi-nào-dùng-gõ-gì-được-gì)
5. [Bốn subagent](#5-bốn-subagent)
6. [Hook: lưới an toàn chạy ngầm](#6-hook-lưới-an-toàn-chạy-ngầm)
7. [Evidence: bằng chứng test](#7-evidence-bằng-chứng-test)
8. [Cấu hình và nút bật/tắt](#8-cấu-hình)
9. [CLI `keel`](#9-cli-keel)
10. [Audit log](#10-audit-log)
11. [Kịch bản làm việc thật](#11-kịch-bản-làm-việc-thật)
12. [Mẹo khai thác tối đa](#12-mẹo-khai-thác-tối-đa)
13. [Sửa, mở rộng và cập nhật Keel](#13-sửa-mở-rộng-và-cập-nhật-keel)
14. [Giới hạn và xử lý sự cố](#14-giới-hạn-và-xử-lý-sự-cố)
15. [Gỡ cài đặt](#15-gỡ-cài-đặt)

---

## 1. Keel là gì, trong 30 giây

Keel là một **plugin Claude Code** biến Claude thành một kỹ sư có quy trình:

- **Hỏi cho rõ trước khi làm** (`grill`) → **chọn cách làm** (`brainstorm`) → **viết plan thành file** (`plan`) → **code theo TDD** (`cook`) → **chạy test và lưu bằng chứng** (`test`) → **review hai lăng kính** (`review`) → **push và mở MR** (`ship`).
- **Hook chạy ngầm**:
  - *chặn* lệnh thật sự nguy hiểm, như `rm -rf ~` hay force push lên `main`;
  - *cảnh báo* khi bạn push hoặc mở MR mà chưa có bằng chứng test pass cho commit hiện tại;
  - *ghi* mọi hoạt động vào audit log trên máy.
- **Mọi thứ là file trong repo** (`.keel/plans/…`) nên sống sót qua `/clear`, qua compact và qua ngày hôm sau.

Keel **không khoá tay bạn**. Gate quy trình mặc định chỉ cảnh báo; chỉ những lệnh có thể phá hỏng dữ liệu mới bị chặn hẳn.

---

## 2. Cài đặt

### 2.1. Thêm marketplace và cài plugin

Repo `nguyenddung/keel-harness` là **private**, nên khi cài từ GitHub phải dùng URL SSH (máy cần SSH key đã thêm vào GitHub):

```bash
claude plugin marketplace add git@github.com:nguyenddung/keel-harness.git
claude plugin install keel@keel
```

Trên máy bạn đang phát triển Keel, cài thẳng từ thư mục local:

```bash
claude plugin marketplace add ~/code/keel
claude plugin install keel@keel
```

`keel@keel` nghĩa là plugin `keel` trong marketplace `keel`.

### 2.2. Chọn phạm vi (scope)

| Lệnh | Keel bật ở đâu |
|---|---|
| `claude plugin install keel@keel` | mọi project (scope `user`, mặc định) |
| `claude plugin install keel@keel -s project` | chỉ project hiện tại; ghi vào `.claude/settings.json` của repo (commit được, cả team dùng) |
| `claude plugin install keel@keel -s local` | chỉ project hiện tại, chỉ máy bạn (`.claude/settings.local.json`) |

Khuyên dùng: **`user`**, để Keel đi theo bạn ở mọi repo.

### 2.3. Kiểm tra đã cài đúng

```bash
claude plugin list                 # thấy keel@keel, enabled
```

Mở một phiên mới trong một repo git (`cd ~/code/my-service && claude`), rồi:

- gõ `/keel:` thì danh sách 18 skill hiện ra;
- hỏi Claude "Keel đang báo trạng thái gì?". Claude sẽ đọc được dòng `Keel harness is active…` và `Repo: … · branch: … · gate_mode: warn` mà hook đầu phiên đưa vào.

Kiểm tra môi trường:

```bash
python3 ~/code/keel/plugins/keel/scripts/keel.py doctor
```

### 2.4. Tránh đụng hàng với harness `hs`

Nếu một repo đã cài harness khác, ví dụ plugin `hs` của sdlc-harness, thì bật cả hai sẽ có hai bộ `plan`/`cook`/`test` và hai lớp hook. Khi muốn dùng Keel ở đó, tắt `hs`:

```bash
cd ~/code/my-service
claude plugin disable hs@hs-local
```

Muốn bật lại: `claude plugin enable hs@hs-local`.

### 2.5. Bớt hỏi quyền khi skill gọi CLI của Keel

Skill gọi `python3 …/keel/scripts/keel.py …`. Để Claude không hỏi quyền mỗi lần, thêm vào `permissions.allow` trong `~/.claude/settings.json`:

```json
"Bash(python3 */keel/scripts/keel.py *)",
"Bash(keel *)"
```

### 2.6. Thiết lập từng repo: `keel init`

Một lệnh cho mỗi repo:

```bash
cd ~/code/my-service
keel init --dry-run      # xem trước, chưa ghi gì
keel init                # ghi .keel/config.json + cài git pre-push hook
```

`keel init`:
- **Đoán lệnh test** theo stack: `uv.lock` → `uv run pytest -q`; `poetry.lock` → `poetry run pytest -q`; `package.json` → `pnpm`/`yarn`/`bun`/`npm test` theo lockfile; `go.mod` → `go test ./...`; `Cargo.toml` → `cargo test`; Makefile có target `test` → `make test`. Nó cũng in ra lệnh test mà `.gitlab-ci.yml` đang chạy để bạn đối chiếu.
- **Thêm nhánh bảo vệ** theo remote: nhánh mặc định của `origin`; `release-*` nếu remote có nhánh dạng `release-…`.
- **Chỉ ghi khoá còn thiếu.** Giá trị bạn đã đặt được giữ nguyên, trừ khi thêm `--force`.
- **Cài git pre-push hook** (mục 6.5). Repo đã có hook khác thì dùng `--chain`; không muốn cài hook thì dùng `--no-prepush`.
- Cài luôn lệnh ngắn `keel` vào `~/.local/bin`.
- *(0.8.0)* **`--private`:** ghi `/.keel/` vào `.git/info/exclude` của bản clone này. Plan, evidence và ghi chú vẫn hoạt động như thường nhưng không bao giờ hiện trong `git status`, nên đồng nghiệp không dùng Keel cũng không thấy gì. Hợp với repo của team chưa thống nhất dùng Keel. `keel state` trả về `"private": true`.

Repo chưa `init` thì đầu mỗi phiên Claude sẽ gợi ý bạn chạy nó.

### 2.7. Keel CLI: gõ `keel` thay cho `claude`

```bash
keel                    # mở Claude Code với giao diện Keel (banner, thanh trạng thái, spinner, output style)
keel -c                 # tiếp tục phiên trước; mọi tham số khác chuyển thẳng cho claude
keel -P sonnet          # chọn profile model: default · opus · sonnet · haiku · fable · deepseek · ccs
keel --dry-run          # chỉ in lệnh và settings sẽ dùng, không mở
```

Khi mở, Keel in một banner dạng khung (1.0.0), viền theo màu theme:

```
╭───────────────────────────────────────────────────────╮
│ ⚓ K E E L   1.0.0                                    │
│                                                       │
│ repo   my-service ⎇ feat/http-retry    gate ◆ warn    │
│ test   ✓ 1a2b3c4                                      │
│ plan   261203-http-retry  ▰▰▰▰▰▰▱▱▱▱ 3/5              │
│ tiếp   T4 — retry on timeout                          │
│ model  Claude (theo cài đặt của bạn)                  │
│                                                       │
│ /keel:go <việc>  ·  keel upgrade  ·  keel cli theme   │
╰───────────────────────────────────────────────────────╯
```

Trong phiên, thanh trạng thái ở cuối màn hình là một dãy **khối màu**, mỗi khối một thông tin; màu của khối cho biết trạng thái:

```
 ⚓ KEEL  my-service ⎇ feat/http-retry  ✓ test 1a2b3c4  ◆ warn  plan ▰▰▰▱▱ 3/5  Opus 5.5  ctx ▰▰▱▱▱▱ 34%  $0.12
```

- Test: khối xanh lá `✓ test <sha>` khi evidence đúng commit HEAD; khối đỏ `✗ chưa test` / `✗ test fail`.
- Gate: `◆ warn` vàng, `◆ block` màu thương hiệu, `◇ khám phá` trên nhánh `spike/*`.
- `plan` có thanh tiến độ; `ctx` chuyển vàng khi dùng quá 80% context, đỏ từ 90%.
- Thanh trạng thái chỉ đọc file, không gọi `git`, nên chạy khoảng 40ms.
- `NO_COLOR` hoặc `"statusline": {"style": "classic"}` trở về dòng chữ cũ (`⚓ keel │ … │ …`).

**Theme:** 4 bảng màu: `ocean` (Biển, mặc định), `forest` (Rừng), `sunset` (Hoàng hôn), `mono` (Đơn sắc).

```bash
keel cli theme            # liệt kê, xem trước từng theme ngay trong terminal
keel cli theme forest     # đặt theme mặc định (ghi vào ~/.config/keel/cli.json)
```

Màu ghi dạng truecolor khi terminal báo `COLORTERM=truecolor`, còn lại dùng 256 màu gần nhất. Khung banner và thanh tiến độ tự chọn sắc đậm hay nhạt theo nền terminal (đoán từ `COLORFGBG`); đoán sai thì đặt `"background": "light"` hoặc `"dark"` trong `cli.json`. `"color_depth": "256"` ép dùng 256 màu.

**Bảng plan trực tiếp và gợi ý lệnh (`keel-panel`, thử nghiệm):** một plugin riêng trong cùng marketplace, cài thêm bằng `claude plugin install keel-panel@keel`. Cần Claude Code ≥ 2.1.287 (dùng tính năng mod).

- Plan đang mở hiện **phía trên ô nhập**, mặc định 1 dòng (`⚓ <plan> ▰▰▱▱ 3/5 ▸ <task đang làm>`). `/keel-panel` chuyển gọn → đầy đủ (checklist bên dưới) → ẩn. Tự cập nhật sau mỗi lần Claude sửa file.
- Khi ô nhập bắt đầu bằng `/`, bảng tự ẩn: dải này và danh sách gợi ý dùng chung khoảng trống ở đáy màn hình (tối đa nửa số dòng terminal), nên nhường hết chỗ cho danh sách.
- **Gợi ý theo từ khoá:** `/loi` hay `/lỗi` → `/keel:debug`, `/chay` → `/keel:test`, `/pr` → `/keel:ship`, `/len` → `/keel:plan`, `/soat` → `/keel:review`… (bỏ dấu khi so khớp). Các dòng này nằm dưới gợi ý của Claude Code. Lệnh Keel có mô tả tiếng Việt ngắn trong danh sách.

```
╭ ⚓ plan · 261203-http-retry  ▰▰▰▰▰▰▱▱▱▱ 3/5 ─╮
│ ✔ T1 — parse config                         │
│ ✔ T2 — backoff                              │
│ ✔ T3 — jitter                               │
│ ▸ T4 — retry on timeout                     │
│ ○ T5 — docs                                 │
╰─────────────────────────────────────────────╯
```

**Thông báo của hook** (1.0.0) có cùng một dạng: dòng nhãn `⚓ KEEL ▸ CHẶN | GATE | CẢNH BÁO | HỎI | TEST | LỖI`, mỗi ý một dòng, rồi dòng `→` nói cách xử lý.

Spinner nói tiếng Việt ("Đang thả neo", "Đang dò luồng"…), mẹo trong spinner là mẹo dùng Keel. **Output style `keel`** trả lời ngắn gọn bằng tiếng Việt, đưa kết quả và bằng chứng lên trước, mỗi bước một dòng trạng thái. Style này đi kèm plugin; trong `claude` thường cũng chọn được bằng `/output-style keel`.

Mọi thứ trên chỉ áp dụng cho phiên mở bằng `keel` (qua `claude --settings <file tạm>`). `~/.claude/settings.json` của bạn không bị sửa. Gõ `claude` như bình thường thì vẫn là giao diện gốc, kèm hook và skill của Keel.

**Profile dùng API tương thích Anthropic** (ví dụ DeepSeek): Keel đọc API key từ biến môi trường và không bao giờ lưu key.

```bash
export DEEPSEEK_API_KEY=...          # key của bạn
export DEEPSEEK_MODEL=...            # tên model theo docs DeepSeek
keel -P deepseek
```

**Profile qua CCS** (`keel -P ccs`): mở `ccs claude` với giao diện Keel. CCS vẫn lo định tuyến (proxy, key, MCP ảnh và web search), Keel chỉ thêm banner, thanh trạng thái, spinner và output style. Vì `ccs` bỏ mọi `--settings` người dùng truyền vào và tự chèn file của nó, Keel đặt `CCS_CLAUDE_PATH` trỏ vào một shim (`scripts/ccs_shim.py`). Shim ghép settings của Keel **dưới** file của ccs (khoá nào ccs đặt thì ccs thắng), ghi file ghép với quyền 600 trong `~/.local/state/keel/` và xoá khi claude thoát, vì file này có token proxy. File của ccs không bị sửa. Lệnh con (`keel -P ccs doctor`) đi thẳng, không ghép.

```bash
keel -P ccs             # = ccs claude, giao diện Keel
keel -P ccs -c          # tham số khác chuyển qua ccs tới claude
```

**Menu khi gõ `keel` trần:** trên terminal, `keel` không kèm `-P` hỏi mở phiên nào. Danh sách là khoá `picker` trong `cli.json`. Mỗi mục là tên profile, `{"profile": …, "label": …}`, hoặc `{"run": "<lệnh>", "label": …}` để chạy một launcher riêng của bạn (một script trong PATH) với các tham số còn lại. Enter chọn mục 1, `q` thoát. Có `-P`, `-p`, hoặc `KEEL_PICKER=0` thì không hỏi; danh sách ít hơn 2 mục cũng không hỏi.

```json
"picker": [
  {"profile": "default", "label": "Keel bình thường (Claude)"},
  {"run": "my-launcher", "label": "Launcher riêng của bạn"},
  {"profile": "ccs", "label": "Claude qua CCS (ccs claude)"}
]
```

Muốn dùng profile ccs khác thì thêm vào `cli.json`: `"ccs-gemini": {"label": "…", "via": "ccs", "ccs_profile": "gemini"}`. Một profile `via: "ccs"` không được có `base_url`.

**Tuỳ biến:** `keel cli init` ghi `~/.config/keel/cli.json`. Sửa file đó rồi gõ lại `keel`. `keel cli show` in cấu hình đang dùng.

| Khoá | Ý nghĩa |
|---|---|
| `banner` · `accent` | bật/tắt banner; màu nhấn (`cyan`, `blue`, `green`, `magenta`, `yellow`, `red`) |
| `profile` · `profiles` | profile mặc định; mỗi profile có `model`, hoặc `base_url` + `key_env` + `model`/`model_env` (+ `small_model`, `env`), hoặc `via: "ccs"` + `ccs_profile` |
| `statusline.items` | thứ tự các mục: `brand`, `repo`, `evidence`, `gate`, `plan`, `model`, `context`, `cost`, `effort` |
| `statusline.brand` · `color` · `refresh_seconds` | chữ thương hiệu, bật/tắt màu, tự làm mới sau N giây |
| `spinner_verbs` · `spinner_tips` | câu chữ trong spinner và mẹo |
| `output_style` | `keel`, hoặc `null` để giữ style của bạn |
| `picker` | menu của `keel` trần: tên profile, `{profile, label}` hoặc `{run, label}`; ít hơn 2 mục thì không hỏi |
| `append_system_prompt` · `claude_args` | thêm chỉ dẫn hệ thống; tham số luôn truyền cho claude |

Lưu ý: lần đầu mở `keel` trong một thư mục mới, Claude Code vẫn hỏi bạn có tin cậy thư mục đó không. Đó là hộp thoại của Claude Code, bạn tự trả lời.

### 2.8. Quản lý CCS / CLIProxy: `keel ccs`

Chưa có [CCS](https://docs.ccs.kaitran.ca) thì cài bằng `keel ccs install` (hoặc `keel install-cli --with-ccs` khi cài lệnh `keel`); Keel chạy `npm install -g @kaitranntt/ccs@latest`, cần Node.js 18+. `keel ccs update` để cập nhật, và `keel ccs` (menu) tự hỏi có cài không khi máy chưa có. Keel không đăng nhập tài khoản giúp bạn: bước đó vẫn là `keel ccs auth <provider>`. CCS là CLI bọc ngoài CLIProxyAPI, một proxy chạy local (mặc định `http://127.0.0.1:8317`) giữ phiên đăng nhập OAuth của các provider. Máy chưa có lệnh `ccs` thì `keel ccs` hỏi có cài không (chạy trong terminal), còn các lệnh thẳng như `keel ccs status` chỉ báo chưa cài và chỉ lệnh `keel ccs install`.

Bản HTML của mục này: `keel ccs guide`. Trang có ô báo proxy đang chạy hay không, nút mở trang quản lý, chỗ chọn provider để ghép lệnh và nút copy.

`keel ccs` là menu mỏng bọc các lệnh của chính ccs. Keel chạy lệnh dạng danh sách tham số, không qua shell, và **không đọc, lưu hay in token/key nào**: key nằm trong trang quản lý và `ccs tokens`. Dòng đầu menu cho biết proxy có đang nghe không (Keel đọc `host`/`port` trong `~/.ccs/cliproxy/config.yaml`).

```
$ keel ccs
⚓ CCS / CLIProxy  ·  proxy: ● đang chạy (127.0.0.1:8317)

  1  Mở trang quản lý (ccs config)
  2  Trạng thái + quota
  3  Danh sách tài khoản
  4  Đăng nhập provider…  (claude · codex · gemini …)
  5  Bật / tắt / khởi động lại proxy
  6  Sửa lỗi (ccs doctor --fix)
```

Mỗi mục đều có lệnh gõ thẳng, không cần mở menu:

| Lệnh | Chạy | Dùng khi |
|---|---|---|
| `keel ccs install` · `update` | `npm install -g @kaitranntt/ccs@latest` | cài hoặc cập nhật CCS (cần Node.js 18+) |
| `keel ccs ui` | `ccs config` | mở trang quản lý (dashboard) |
| `keel ccs status` | `ccs cliproxy status` rồi `ccs cliproxy quota` | xem proxy, URL trang quản lý, quota |
| `keel ccs accounts [provider]` | `ccs <provider> --accounts` (mặc định `claude`) | xem tài khoản đã link |
| `keel ccs auth <provider>` | `ccs <provider> --auth` | link tài khoản của bạn cho một provider |
| `keel ccs auth <provider> --paste` | `ccs <provider> --auth --paste-callback` | máy không có trình duyệt (SSH) |
| `keel ccs start` · `stop` · `restart` | `ccs cliproxy <…>` | bật, tắt, khởi động lại proxy |
| `keel ccs doctor` | `ccs doctor --fix` | agent báo 401 sau khi đổi key, cấu hình lệch |
| `keel ccs guide` | mở trang hướng dẫn HTML (`plugins/keel/docs/ccs.html`) | xem hướng dẫn này kèm ô trạng thái proxy, nút copy lệnh |

Provider: `claude` · `codex` · `gemini` · `agy` · `xai` · `kimi` · `iflow` · `kiro`.

**Lần đầu (đặt key, một lần):** đây là lệnh của ccs, Keel không bọc lại vì chúng in key ra màn hình.

```bash
ccs tokens --regenerate-secret                   # secret đăng nhập trang quản lý
ccs tokens --api-key "$(openssl rand -hex 24)"   # API key cho agent dùng proxy
keel ccs restart
ccs tokens --show                                # xem lại 2 key; đừng dán vào chat, issue hay log
```

**Đăng nhập trên máy không có trình duyệt** (`keel ccs auth claude --paste`):
1. Lệnh in ra một URL `https://…/oauth/authorize?…`.
2. Mở URL đó trên máy có trình duyệt, đăng nhập **tài khoản của bạn**, bấm Authorize.
3. Trình duyệt chuyển tới `http://localhost:…/callback?code=…&state=…`. Trang có thể báo lỗi kết nối, không sao.
4. Copy **nguyên URL** đó và dán về terminal. Proxy đổi code lấy token rồi lưu lại.

**Dùng:**
- `keel -P ccs`: mở `ccs claude` với giao diện Keel (mục 2.7). Đây là cách nên dùng.
- Agent khác trỏ vào proxy: Base URL `http://127.0.0.1:8317` (chuẩn OpenAI thì thêm `/v1`), API key là key đặt ở bước "Lần đầu". Trong Keel, một profile `base_url` + `key_env` (mục 2.7) làm được việc này; key đọc từ biến môi trường, không ghi vào `cli.json`.

**Khi lỗi:**

| Triệu chứng | Làm |
|---|---|
| menu báo `○ chưa chạy`, trang quản lý không lên | `keel ccs start` |
| agent báo 401 sau khi đổi key | `keel ccs doctor` |
| thẻ tài khoản báo `token has been revoked` / `invalid grant` | `keel ccs auth <provider>` để đăng nhập lại |
| proxy không tự chạy lại sau khi khởi động máy | `keel ccs start` |

**Một tài khoản cho mỗi provider.** `keel ccs` không có lệnh link thêm tài khoản (`--add`) hay đổi chế độ xoay vòng (`routing`, `pool`). Gộp nhiều tài khoản rồi xoay vòng là cách lách giới hạn sử dụng của từng tài khoản. Điều khoản của các nhà cung cấp không cho phép làm vậy, và token dễ bị thu hồi.

---

## 3. Bức tranh tổng thể

```mermaid
flowchart LR
    G["/keel:grill<br/>làm rõ yêu cầu<br/>→ brief.md"] --> B["/keel:brainstorm<br/>2–4 phương án<br/>→ decision.md"]
    B --> P["/keel:plan<br/>→ plan.md<br/>(duyệt)"]
    G -.yêu cầu đã rõ.-> P
    P --> C["/keel:cook<br/>TDD từng task<br/>(implementer)"]
    C --> T["/keel:test<br/>chạy test<br/>→ evidence"]
    T --> R["/keel:review<br/>spec + standards"]
    R -->|có lỗi| C
    R --> S["/keel:ship<br/>push + MR/PR"]
    F["/keel:fix<br/>sửa nhỏ"] --> T
    D["/keel:debug<br/>tìm nguyên nhân"] --> F
```

Chạy ngầm suốt quá trình:

- `tdd`: kỷ luật viết test trước;
- `verify`: chỉ nói "xong" khi có output chứng minh;
- hook `pre-bash`: chặn lệnh nguy hiểm, cảnh báo ship thiếu evidence;
- hook `audit`: ghi log.

Tiện ích:

- `worktree`: làm trên nhánh riêng;
- `handoff`: bàn giao giữa các phiên;
- `retro`: rút kinh nghiệm;
- `research`: tra cứu có nguồn.

**Không phải lúc nào cũng đi hết chuỗi.** Quy tắc chọn:

| Tình huống | Đường đi |
|---|---|
| Đổi 1 dòng, biết rõ phải sửa gì | `/keel:fix` |
| Có lỗi, chưa biết nguyên nhân | `/keel:debug` → `/keel:fix` |
| Tính năng vừa (vài file) | `/keel:plan` → `/keel:cook` → `/keel:test` → `/keel:review` → `/keel:ship` |
| Tính năng lớn, yêu cầu mơ hồ | `/keel:grill` → `/keel:brainstorm` → `/keel:plan` (chia phase) → … |

---

## 4. Từng skill: khi nào dùng, gõ gì, được gì

Mọi skill gọi được bằng `/keel:<tên>` kèm mô tả, ví dụ `/keel:plan thêm retry cho client HTTP`. Bạn cũng có thể **nói bình thường** ("lên plan cho…", "chạy test đi", "tạo MR"); Claude tự nhận ra skill phù hợp qua phần mô tả của nó.

Ba skill **kỷ luật** (`tdd`, `verify`, `debug`) được Claude tự kích hoạt khi phù hợp, bạn hiếm khi phải gọi tay.

### 4.0. `/keel:go`: một lệnh cho mọi việc

Không cần nhớ skill nào. Gõ `/keel:go <yêu cầu>` (hoặc nói "làm đi", "xử lý giúp"):

1. Keel đọc trạng thái repo bằng **một** lệnh (`keel state`): nhánh, chế độ, evidence, plan đang mở, đã `init` chưa.
2. Chọn **đường nhẹ nhất đủ dùng**, và báo lựa chọn trong một dòng:

   | Dấu hiệu | Đường đi |
   |---|---|
   | chỉ hỏi, không cần sửa | trả lời thẳng |
   | nhánh `spike/*` hoặc bạn nói "thử", "prototype" | **explore**: làm nhanh nhất để trả lời câu hỏi, không plan, test tuỳ chọn |
   | lỗi chưa rõ nguyên nhân | `debug` → `fix` |
   | sửa nhỏ, đã rõ | `fix` |
   | tính năng rõ ràng | `plan` → duyệt → `cook` → `test` → `review` → `ship` |
   | lớn hoặc mơ hồ | `grill` → (`brainstorm`) → `plan` → … |

3. **Chạy hết chuỗi**, mỗi bước báo một dòng (`✔ T2 xong (3 test pass) → T3`). Việc độc lập thì chạy song song.
4. **Chỉ dừng ở các điểm bạn phải quyết:** duyệt plan, việc ngoài phạm vi, thao tác phá huỷ hoặc ảnh hưởng chung (push, MR, migration, xoá dữ liệu), lựa chọn có đánh đổi thật sự.

`/keel:go` không kèm yêu cầu thì Keel cho biết **bước tiếp theo** (cook tiếp, chạy test, ship…) và đề nghị làm luôn.

Skill là hướng dẫn chứ không phải luật: Claude được bỏ một bước không đem lại gì cho thay đổi này (ví dụ không cần plan cho 5 dòng sửa), miễn nói lý do trong một dòng. Hai thứ không bao giờ bỏ: kiểm chứng trước khi nói xong, và các điểm dừng của bạn.

### 4.1. `/keel:grill`: phỏng vấn làm rõ yêu cầu

**Dùng khi:** yêu cầu mơ hồ, lớn, hoặc có nhiều cách hiểu.

**Claude làm:**
- đọc code trước, để không hỏi điều repo đã trả lời được;
- hỏi **từng câu một**, mỗi câu kèm đáp án đề xuất (bạn chỉ cần "ok");
- đi lần lượt: mục tiêu → ai bị ảnh hưởng → phạm vi → tiêu chí Done → ràng buộc → rủi ro;
- tóm tắt lại để bạn xác nhận.

**Kết quả:** `.keel/plans/<YYMMDD>-<slug>/brief.md`.

```
/keel:grill Muốn đồng bộ đơn hàng sang hệ thống kho theo lô thay vì từng bản ghi
```

Mẹo: muốn dừng sớm thì nói "đủ rồi". Claude sẽ ghi các câu hỏi còn mở vào brief.

### 4.2. `/keel:brainstorm`: so sánh phương án

**Dùng khi:** đã rõ *làm gì* nhưng chưa rõ *làm thế nào* (chọn thư viện, kiến trúc, cách migrate…).

**Claude làm:**
- đưa ra 2–4 phương án *thật sự khác nhau*, kể cả phương án "nhàm chán";
- mỗi phương án nêu: cách hoạt động, chi phí, rủi ro, có quay lui được không (one-way hay two-way door);
- đề xuất một phương án, kèm điều gì sẽ khiến nó đổi ý;
- đề xuất spike ≤ 30 phút nếu một ẩn số quyết định cả lựa chọn.

**Kết quả:** `decision.md` trong thư mục plan.

```
/keel:brainstorm Gửi batch: dùng Celery, asyncio.gather có giới hạn, hay endpoint bulk của hệ thống kho?
```

### 4.3. `/keel:plan`: kế hoạch thành file

**Dùng khi:** thay đổi lớn hơn khoảng 1 file / 30 dòng, tính năng mới, refactor, migration.

**Claude làm:**
1. Làm rõ (gọi `grill` nếu cần), đọc code liên quan và cách project chạy test.
2. Chạy `keel plan new <slug>`, điền template:
   - **Goal**
   - **Done when**: mỗi dòng kèm lệnh kiểm chứng
   - **Out of scope**, **Context**, **Approach**
   - **Tasks**: mỗi task 2–10 phút, gồm file, *test viết trước*, lệnh verify
   - **Risks**, **Log**
3. Tự red-team 2 phút: cái gì có thể vỡ (caller, dữ liệu, hiệu năng, bảo mật, deploy).
4. Cho bạn xem Goal, Done và tên các task, rồi xin duyệt. Duyệt xong thì đánh dấu `approved`.

**Kết quả:** `.keel/plans/<YYMMDD>-<slug>/plan.md`. Đây là file nên commit để review được.

```
/keel:plan Thêm retry có backoff cho clients/partner_api.py khi API đối tác trả 429/503
```

Plan được viết cho một kỹ sư không có ngữ cảnh, nên subagent hoặc phiên sau có thể làm tiếp chỉ bằng cách đọc file.

### 4.4. `/keel:cook`: triển khai plan theo TDD

**Dùng khi:** plan đã được duyệt.

**Claude làm:**
- **Trước khi bắt đầu:**
  - tìm plan (`keel plan list`);
  - kiểm tra bạn **không** đứng trên nhánh được bảo vệ;
  - chạy test một lần để biết baseline (lỗi có sẵn được ghi vào Log, không giấu đi);
  - đặt trạng thái plan là `in-progress`.
- **Với mỗi task:**
  1. **Red:** viết test, chạy, thấy nó fail đúng lý do.
  2. **Green:** viết code tối thiểu cho test pass.
  3. **Refactor** khi đang xanh.
  4. Chạy lệnh verify của task, tick `- [x]`, ghi Log nếu lệch plan.
- **Plan lớn:** giao các task độc lập cho subagent `implementer`, mỗi subagent một task. Claude xem diff trước khi tick, vì "xong" của subagent chỉ là lời nói, chưa phải bằng chứng.
- **Dừng lại hỏi bạn** khi task sai hoặc phình to, khi không viết được test fail trước, hoặc khi cần đụng file ngoài phạm vi.

```
/keel:cook
/keel:cook 261130-http-retry, làm từ T3
```

**Plan dài hoặc bạn định rời máy: dùng `keel run`.** Gõ trong terminal, trên nhánh feature, cây làm việc sạch:

```bash
keel run 261130-http-retry --dry-run     # xem task, lệnh kiểm, và plan còn thiếu gì; không gọi Claude
keel run 261130-http-retry --max-usd 5   # chạy thật
keel run 261130-http-retry --status      # tiến độ, số phiên, chi phí
```

Keel đứng ngoài làm trọng tài, Claude chỉ làm bài:

1. Mỗi task là một phiên `claude -p` mới, đọc plan từ đầu nên không mang theo context cũ.
2. Phiên xong, Keel tự chạy lệnh `Verify:` của task. Qua thì tick và commit; chưa qua thì mở phiên mới kèm output lỗi, tối đa `--attempts` lần (mặc định 3). Lệnh chạy được 0 test tính là chưa qua.
3. Hết task, Keel chạy lại mọi lệnh kiểm, mọi lệnh của tiêu chí Done và `test_command`. Sau đó một phiên evaluator chỉ có Read, Grep, Glob chấm toàn bộ diff. Tiêu chí không đạt hoặc lỗi `blocker`/`major` được giao cho một phiên sửa, rồi kiểm lại từ đầu.
4. Đạt hết thì Keel tick mục Done và ghi evidence cho commit cuối. Bạn xem lại rồi `/keel:ship`.

| Mã thoát | Nghĩa | Làm gì tiếp |
|---|---|---|
| 0 | mọi task và tiêu chí Done đều đạt | xem diff, ship |
| 1 | chưa chạy: plan chưa duyệt, thiếu `Verify:`, cây có thay đổi chưa commit, đang ở nhánh bảo vệ… | sửa theo thông báo |
| 2 | cần bạn: task vẫn đỏ sau số lần thử, Claude báo `BLOCKED`, hoặc còn tiêu chí chỉ người xem được | xử lý rồi chạy lại đúng lệnh cũ |
| 3 | hết tiền | tăng `--max-usd` rồi chạy lại |
| 4 | phiên Claude không chạy được (hết hạn mức, mất mạng) | chờ rồi chạy lại |

Cần biết trước khi dùng:
- **Lệnh trong plan chạy bằng quyền của bạn.** Đọc các lệnh `Verify:` và `verified by:` trước khi duyệt. Guard chỉ từ chối những lệnh phá hoại rõ ràng.
- **Trần tiền là ước tính** của Claude Code, tính gộp mọi lần chạy của plan, và có thể vượt một chút ở response cuối. Dùng gói thuê bao thì con số đó không phải hoá đơn.
- Phiên làm việc chạy `--permission-mode auto`; thao tác nào cần hỏi sẽ bị từ chối. Chọn chặt hơn bằng `--permission-mode acceptEdits` hoặc `dontAsk` kèm allow rule trong settings. Không có lựa chọn bypass.
- `--model` chọn model làm bài, `--judge-model` chọn model chấm, `--no-review` bỏ bước chấm khi plan nhỏ và lệnh kiểm đã đủ chặt.
- Event log nằm ở `~/.local/state/keel/runs/`, ngoài repo. Log có lý do dừng và lệnh kiểm, không có nội dung prompt.

**Muốn giữ trong phiên đang mở thì dùng `/goal`.** `keel plan goal <thư-mục>` in ra một dòng `/goal …` ghép từ mục "Done when" của plan. Mỗi tiêu chí đi kèm lệnh `verified by:` của nó, cộng thêm trần số lượt (`--turns`, mặc định 30). Bạn dán dòng đó vào phiên. Từ đó, mỗi lần Claude định dừng, một model nhỏ kiểm tra điều kiện; chưa đạt thì đẩy Claude làm tiếp, cho tới khi đạt hoặc chạm trần lượt. Evaluator của `/goal` chỉ đọc hội thoại, không chạy lệnh, nên điều kiện yêu cầu Claude dán output của từng lệnh kiểm chứng. Tiêu chí nào thiếu `verified by:` thì `keel plan goal` cảnh báo. Claude không tự bật `/goal` được, bạn phải tự dán dòng đó.

```bash
keel plan goal 261130-http-retry --turns 20
# /goal Every Done item of plan 261130-http-retry holds: … (`pytest tests/test_retry.py` passes); … stop after 20 turns.
```

### 4.5. `/keel:tdd`: kỷ luật red–green–refactor *(tự kích hoạt)*

Nằm sau `cook` và `fix`. Các điểm chính:

- Test chưa từng thấy fail thì không chứng minh được gì.
- Test hành vi qua interface công khai; chỉ dùng fake ở biên thật (mạng, đồng hồ, file, API ngoài).
- **Cấm:** mock chính thứ đang test; test tautology; sửa assertion cho khớp output sai; `skip`/`xfail` cho xanh.
- Với Python: `uv run pytest path::test -x -q` khi đang code, test cả module trước khi tick, cả suite trước khi ship.

### 4.6. `/keel:test`: chạy test và lưu bằng chứng

**Dùng khi:** code xong, trước review/ship, hoặc khi hook báo "no test evidence".

**Claude làm:**
1. Tìm **đúng lệnh test mà CI chạy**: từ `test_command` trong config, `.gitlab-ci.yml`, Makefile hoặc pyproject.
2. Nhắc bạn commit trước. Evidence ghi lúc còn thay đổi chưa commit thì không được tính.
3. Chạy `keel evidence record -- <lệnh test>`. Lệnh này chạy test ở gốc repo và ghi `.keel/evidence/latest.json` (exit code, SHA của HEAD, nhánh, cờ dirty, đuôi output) cùng `log.jsonl`.
4. Báo số pass/fail/skip, chỉ ra từng test fail (file:dòng + assertion).
5. Fail thì chuyển sang `debug`, không chạy lại cầu may.

```
/keel:test
/keel:test chỉ cần chạy tests/clients
```

Lưu ý: muốn hook ship coi là "đủ" thì evidence phải pass, ghi trên **đúng HEAD hiện tại**, và **không dirty**.

**Vòng lặp nhanh:** trong lúc code, Claude dùng `keel affected --run` để chỉ chạy những file test có import (trực tiếp hoặc gián tiếp) module vừa sửa. Cả suite chỉ chạy một lần trước khi review/ship. Chi tiết ở mục 9.2.

### 4.7. `/keel:verify`: có bằng chứng mới nói "xong" *(tự kích hoạt)*

Trước mỗi câu "đã xong", "đã fix", "test pass", Claude phải chạy lại kiểm chứng **trong phiên này** và trích output quyết định. Nếu chưa kiểm được (thiếu DB, thiếu secret), Claude phải nói thẳng phần nào chưa được kiểm.

### 4.8. `/keel:review`: review hai lăng kính, rồi chứng minh

**Dùng khi:** trước khi ship, hoặc khi review MR của người khác.

**Claude làm:**
1. Lấy diff của nhánh so với base (hỏi base nếu không rõ: `main`/`develop`…).
2. Chạy **song song 2 subagent**, đồng thời chạy `keel mutate` trên các dòng vừa sửa:
   - `spec-reviewer`: mọi mục *Done when* đã làm và có test chưa? Có làm thừa (scope creep) không?
   - `standards-reviewer`: bug logic, edge case, lỗi bị nuốt, test yếu, bảo mật (injection, secret, authz), migration, N+1, quy ước của repo.
3. **Chứng minh:** mọi finding về *hành vi* được giao cho `bug-prover`. Agent này viết một test fail cho từng finding trong `.keel/proofs/`, rồi chạy `keel proof run`:
   - **CONFIRMED** (test fail đúng lý do): giữ finding, và proof chính là regression test cho bản sửa;
   - **NOT REPRODUCED** (test pass): bỏ finding;
   - **NOT TESTABLE** (race, DB, UI…): chỉ giữ nếu có kịch bản cụ thể, và đánh dấu "unproven".
4. Báo cáo theo nhóm: bug đã xác nhận → thiếu sót so với spec → **thay đổi chưa được test giữ** (mutant sống sót) → lo ngại chưa chứng minh được. Xếp theo mức `blocker` > `major` > `minor`/`nit`. Bỏ những gì linter đã lo.
5. Đề nghị sửa ngay: chuyển proof vào `tests/`, sửa code cho proof pass, chạy `keel affected --run`, rồi `/keel:test` cả suite.

Nhờ bước chứng minh, báo cáo review gần như không có báo động giả: thứ gì bị gọi là bug đều đi kèm một test đỏ.

```
/keel:review
/keel:review so với origin/develop
/keel:review MR !123 (dán link hoặc tên nhánh)
```

Khi **nhận** review từ người khác: Claude kiểm từng comment với code trước khi đồng ý, phản biện (có bằng chứng) những comment sai.

### 4.9. `/keel:debug`: tìm nguyên nhân gốc

**Dùng khi:** có lỗi, traceback, log lạ, test fail bất ngờ, hành vi flaky.

**Bốn pha:**
1. **Tái hiện:** tốt nhất là một test fail, không được thì một lệnh. Không tái hiện được thì thu thêm dữ liệu, không sửa mò.
2. **Thu hẹp:** cái gì đã đổi (`git log -p`, `git bisect`), rút gọn input, so với trường hợp đang chạy đúng.
3. **Giả thuyết → kiểm chứng:** mỗi lần một giả thuyết, kèm phép thử có thể bác bỏ nó; truy ngược từ triệu chứng về nơi giá trị sai *được tạo ra*. Sau 3 giả thuyết sai thì dừng và đọc lại bằng chứng.
4. **Sửa ở gốc:** viết regression test trước, sửa, gỡ log tạm, rồi verify.

```
/keel:debug  (dán traceback)
/keel:debug job đồng bộ kho thỉnh thoảng gửi trùng bản ghi
```

### 4.10. `/keel:fix`: lối nhanh cho sửa nhỏ

**Đủ điều kiện:** biết nguyên nhân, khoảng 1 file / dưới 30 dòng, không đổi schema/API/migration. Không đủ điều kiện thì Claude chuyển sang `debug` hoặc `plan` và nói lý do.

**Các bước:** test fail trước → sửa nhỏ nhất → test module → ghi evidence → báo cáo 3 dòng (sai gì, sửa ở đâu, cái gì chứng minh).

```
/keel:fix template_id rỗng thì đang trả 500, phải trả 422
```

### 4.11. `/keel:ship`: push và mở MR/PR

**Kiểm tra trước khi đi** (thiếu gì Claude báo nấy):
- không đứng trên nhánh bảo vệ, base đã rõ;
- task trong plan đã tick, review xong, blocker đã sửa;
- code đã commit, `keel evidence status` báo OK cho HEAD;
- không bị tụt sau base đến mức conflict (rebase/merge phải có bạn đồng ý).

**Ship:**
1. `git push -u origin <nhánh>`. Không bao giờ `--force` nhánh chung; `--force-with-lease` chỉ trên nhánh của bạn và khi bạn đồng ý.
2. Mở MR/PR. Bạn xác nhận title, target và reviewer trước:
   - **GitLab:** `glab mr create …` nếu có `glab`; không có thì dùng GitLab API bằng token của bạn, hoặc đưa link mà git in ra.
   - **GitHub:** `gh pr create …`.
3. Mô tả MR theo khung **Why / What changed / How it was verified / Risks**. Phần verified lấy từ evidence (lệnh test, số test pass, SHA).
4. Đặt plan thành `done` và báo URL.

**Không bao giờ** tự merge, xoá nhánh remote hay `--no-verify`, trừ khi bạn yêu cầu rõ.

```
/keel:ship target develop
```

### 4.12. `/keel:worktree`: làm trên nhánh riêng

Từ 1.1.0 skill này chỉ chạy khi bạn gõ `/keel:worktree` (Claude không tự gọi), để mô tả của nó không chiếm context mỗi phiên. Khi đang đứng trên checkout bận, `/keel:go` tự tạo worktree bằng `git worktree add`.

Tạo worktree bên cạnh repo, ví dụ `git worktree add ../my-service-wt-http-retry -b feat/http-retry origin/develop`. Sau đó setup giống CI (`uv sync`), hỏi bạn trước khi copy `.env`, và chạy test lấy baseline.

Dùng khi checkout chính đang dở việc khác, khi đang đứng trên nhánh bảo vệ, hoặc khi muốn **chạy nhiều phiên Claude song song**, mỗi phiên một worktree.

### 4.13. `/keel:handoff`: bàn giao giữa các phiên

Ghi `.keel/handoff/<YYMMDD-HHMM>-<slug>.md`, gồm: goal, plan, nhánh@SHA, đã xong gì, đang dở gì (chính xác), evidence, các bước tiếp theo, quyết định đã chốt, ngõ cụt (đừng thử lại), câu hỏi mở, file và lệnh quan trọng.

Dùng trước `/clear`, khi context dài, hoặc cuối ngày. Sáng hôm sau: "đọc handoff mới nhất trong .keel/handoff rồi làm tiếp".

### 4.14. `/keel:retro`: rút kinh nghiệm

Đọc Log của plan, audit log trong ngày (tool lỗi, gate đã kích hoạt, skill và subagent đã dùng) và những chỗ trong cuộc hội thoại Claude phải đoán, thử lại, bị bạn sửa, hay phải chờ cấp quyền.

**Kết quả:** tối đa 7 đề xuất cải thiện *môi trường*, ví dụ:
- một dòng cho CLAUDE.md;
- `test_command` trong config;
- một rule allow cho lệnh an toàn hay dùng;
- một test hoặc script mới.

Claude chỉ áp dụng những đề xuất bạn duyệt.

### 4.15. `/keel:research`: tra cứu có nguồn

Thứ tự tìm: code của repo và **mã nguồn thư viện đúng phiên bản đang cài** (`uv pip show -f`) → docs chính thức của đúng phiên bản → changelog/issue. Blog chỉ dùng để lần manh mối. Nếu rẻ thì chạy thử 10 dòng script.

**Kết quả:** `.keel/research/<YYMMDD>-<slug>.md` gồm câu trả lời, bằng chứng kèm link/đường dẫn, thí nghiệm, điều chưa chắc, và hệ quả với dự án.

```
/keel:research httpx 0.28 xử lý timeout của stream thế nào?
```

### 4.16. `/keel:artifact`: trang HTML trên claude.ai

Tạo, sửa và publish artifact: dashboard, landing page, công cụ nhỏ, trang giải thích. Claude lấy luật trang và hướng dẫn thiết kế từ server artifact, viết một file HTML, tự kiểm (theme sáng/tối, màn hình 360px, escape dữ liệu, không có secret) rồi publish. Trang mới chỉ mình bạn xem được cho tới khi bạn chia sẻ.

**Kết quả:** link claude.ai. Phiên không có server artifact thì nhận file HTML trên máy.

```
/keel:artifact trang giải thích cơ chế retry cho team, có hình minh hoạ
```

---

## 5. Bốn subagent

| Agent | Ai gọi | Quyền | Việc |
|---|---|---|---|
| `keel:implementer` | `cook` | đầy đủ | làm **đúng một task** theo TDD, không commit, không sửa plan; báo `DONE / BLOCKED / NEEDS_DECISION` kèm output verify |
| `keel:spec-reviewer` | `review` | chỉ đọc | đối chiếu diff với plan/issue: Done nào MET/PARTIAL/MISSING, làm thừa gì |
| `keel:standards-reviewer` | `review` | chỉ đọc | bug, test yếu, bảo mật, dữ liệu, hiệu năng, quy ước repo |
| `keel:bug-prover` | `review` | chỉ ghi vào `.keel/proofs/` | biến mỗi nghi vấn bug thành **một test fail**; finding chỉ được giữ khi proof fail đúng lý do (mục 9.2) |

Bạn cũng có thể gọi thẳng, ví dụ: "dùng agent keel:standards-reviewer review file clients/partner_api.py".

---

## 6. Hook: lưới an toàn chạy ngầm

### 6.1. `pre-bash`: chạy trước **mọi** lệnh Bash Claude định chạy

**Chặn luôn** (bất kể `gate_mode`):

| Ví dụ lệnh | Lý do |
|---|---|
| `rm -rf /`, `rm -rf ~`, `rm -rf $HOME`, `rm -rf .`, `rm -rf /etc` | xoá đệ quy thư mục gốc, home, thư mục hiện tại hoặc thư mục hệ thống |
| `rm --no-preserve-root …` | |
| `git push --force origin main`, `git push -f` (khi đang ở `main`), `git push origin +develop` | force push nhánh bảo vệ |
| `git push origin :main`, `git push --delete origin develop` | xoá nhánh bảo vệ trên remote |
| `git push --mirror` | ghi đè toàn bộ remote |
| `git branch -D main` | xoá nhánh bảo vệ |
| `dd of=/dev/sda`, `mkfs.*`, `> /dev/sda` | ghi đè ổ đĩa |
| `:(){ :\|:& };:` | fork bomb |
| `bash -c 'rm -rf ~'`, `eval '…'`, `echo $(rm -rf ~)`, `` `…` ``, `xargs rm -rf /` | lệnh nguy hiểm giấu một tầng bên trong (0.7.0: Keel đọc vào trong, tối đa 3 tầng) |
| `find / -delete`, `find ~ -exec rm -rf {} +` | xoá hàng loạt từ thư mục gốc/home/hệ thống |
| `git commit` / `git push` mà diff **thêm** một secret (private key, AWS `AKIA…`, `ghp_…`, `glpat-…`, `xox…`, `sk-ant-…`, `sk-proj-…`, `AIza…`, `sk_live_…`) | lộ secret là lỗi không rút lại được sau khi push. Chỉ báo `file:dòng` và loại secret, không in giá trị. Dòng có `keel:allow-secret` hoặc giá trị chứa `EXAMPLE` được bỏ qua |
| `KEEL_GATE_MODE=off git push`, `export KEEL_GATE_MODE=warn` | Claude tự nới gate qua biến môi trường (giữ cả khi guard tắt) |
| `echo … > .keel/evidence/latest.json`, `cp/mv/tee/sed -i/rm` vào `.keel/evidence`, `python -c` ghi vào đó | làm giả evidence. Chỉ `keel evidence record` được ghi (giữ cả khi guard tắt) |

Khi bị chặn, Claude nhận lý do bằng tiếng Việt và phải tìm cách khác.

**Cảnh báo, vẫn cho chạy:**

| Ví dụ | Nhắc gì |
|---|---|
| `git reset --hard` | mất thay đổi chưa commit |
| `git clean -fdx` | xoá file chưa track |
| `git checkout -- .`, `git restore .` | huỷ mọi thay đổi |
| `curl … \| sh` | tải rồi chạy script từ mạng |
| `git commit --no-verify` | bỏ qua pre-commit hook |
| `git push --force origin feat/x` | nên dùng `--force-with-lease` |
| `git add .env`, `git add prod.pem`, `id_rsa`, `credentials.json` | file nhạy cảm sắp vào git (`.env.example` thì không nhắc) |

**Gate quy trình** (theo `gate_mode`):

| Tình huống | `warn` (mặc định) | `block` | `off` |
|---|---|---|---|
| `git commit` khi đang ở nhánh bảo vệ | cảnh báo | chặn | im lặng |
| `git push` thẳng lên nhánh bảo vệ (không force) | cảnh báo | chặn | im lặng |
| `git push --no-verify` (bỏ qua git pre-push hook) | cảnh báo | chặn | im lặng |
| `git push`, `glab mr create`, `gh pr create` **khi chưa có evidence pass cho HEAD** | cảnh báo | chặn | im lặng |

Cảnh báo hiện cho bạn dưới dạng `[keel] …` và cũng được đưa vào context của Claude, nên Claude biết để xử lý (thường là đề nghị chạy `/keel:test`).

### 6.2. `session-start`: đầu mỗi phiên

Đưa vào context vài dòng:
- quy trình Keel;
- nhắc "chạy rồi mới nói xong";
- "trả lời bằng tiếng Việt" (theo `language`);
- tên repo, nhánh, nhánh đó có được bảo vệ không, `gate_mode`;
- trạng thái evidence và các plan đang mở.

Nhờ vậy Claude **biết ngay bối cảnh** mà không cần bạn kể.

Từ 0.7.0, nếu có plan đang mở, Claude còn được biết **task kế tiếp** (`next: T3 — …`, `2/5 done`). Sau khi context bị **compact** hoặc phiên được **resume**, Claude được nhắc đọc lại plan và `git status` trước khi làm tiếp, để không làm lại task đã tick.

Từ 0.9.0, nếu repo có `.keel/learnings.md` (sổ bài học của repo), Claude được chỉ tới file đó kèm số mục, **không dán nội dung** vào context. Claude tự đọc khi cần và thêm một dòng khi học được điều code không cho thấy (vd. "test phải chạy từ thư mục gốc"). Skill `retro` và `debug` ghi vào file này; file nằm trong git nên cả nhóm dùng chung. Theo bài "The components of agent memory" của Anthropic: để model tự chọn điều đáng nhớ hiệu quả hơn luật cứng kiểu "chỉ ghi lỗi".

### 6.2b. `pre-edit`: trước khi Claude sửa file (Edit/Write)

| File | Quyết định | Vì sao |
|---|---|---|
| `.keel/evidence/*` | **chặn** | evidence chỉ được ghi bởi `keel evidence record` |
| `.keel/config.json`, `~/.config/keel/config.json` | hỏi bạn | có thể tắt sự giám sát của Keel |
| `.claude/settings.json`, `.claude/settings.local.json` (repo hoặc `~`) | hỏi bạn | Claude có thể tự nới quyền hoặc gỡ hook |
| bất cứ gì trong `.git/` (vd. `.git/hooks/pre-push`) | hỏi bạn | hook git chạy với mọi lệnh git của bạn |
| `~/.ssh/*`, `~/.bashrc`, `~/.zshrc`, `~/.profile`… | hỏi bạn | ảnh hưởng ngoài repo |
| `.keel/plans/*/plan.md` đang `approved`/`in-progress`, khi thao tác **xoá hoặc đổi chữ** một mục trong "Done when" | hỏi bạn (0.9.0) | không cho agent lặng lẽ dời đích. Tick `[x]`, thêm mục mới, sửa phần khác, hay plan còn `draft` thì không hỏi |

### 6.2c. `stop`: verify-on-stop (0.7.0)

Lỗi hay gặp nhất của agent là sửa code xong rồi nói "xong" mà **không chạy test**. Keel theo dõi trong phiên (file `~/.local/state/keel/sessions/<phiên>.jsonl`, chỉ ghi đường dẫn tương đối của file code và thời điểm):

- mỗi lần Claude sửa **file code trong repo** (`.py`, `.ts`, `.go`…, không tính `docs/`, `.keel/`, `.md`, file ngoài repo);
- mỗi lần Claude **chạy test** (`pytest`, `unittest`, `npm test`, `go test`, `cargo test`, `make test`, `keel affected --run`, `keel evidence record`… hoặc đúng `test_command`).

Khi Claude kết thúc một lượt mà còn file code được sửa **sau lần chạy test cuối**, hook `Stop` trả về `decision: block` **một lần** kèm danh sách file. Claude phải chạy test và báo kết quả, hoặc nói một dòng vì sao không cần (vd. "chỉ đổi comment", "chưa xong, còn T3"). Hook cũng soi diff chưa commit của các file đó để tìm **dấu hiệu làm yếu test**: thêm `@pytest.mark.skip`/`xfail`, `it.skip`, `.only`, `t.Skip`, `#[ignore]`, `assert True`, hoặc xoá một hàm `test_…`. Dấu hiệu này được báo kể cả khi test đã chạy xanh.

Muốn được nhắc mà không tốn lượt của Claude: đặt `"verify_on_stop": "notify"`. Khi đó hook chỉ hiện dòng nhắc cho **bạn** (không chặn, không tốn token); bạn tự quyết có bảo Claude chạy test hay không.

Không bao giờ lặp vô hạn: lần dừng thứ hai trong cùng lượt (`stop_hook_active`) luôn được cho qua, và một lần nhắc đã bao luôn các sửa đổi trước đó. Tắt trên nhánh khám phá (`spike/*`…) và khi gate là `off`. Công tắc: `verify` (Claude không được tự tắt).

### 6.3. `audit`: ghi log (chạy nền, không làm chậm)

Sau mỗi tool, mỗi prompt, mỗi subagent kết thúc và cuối phiên, hook ghi một dòng JSON. Chi tiết ở [mục 10](#10-audit-log).

### 6.4. Nguyên tắc an toàn của chính hook

- **Fail-open:** nếu hook lỗi (bug, payload lạ), nó in một dòng `keel: … error (ignored)` rồi cho phiên chạy tiếp. Keel không bao giờ khoá phiên của bạn vì lỗi của chính nó.
- **…nhưng không lặng lẽ** *(0.8.0)*: mỗi lỗi được ghi vào `~/.local/state/keel/hook-errors.jsonl`. Nếu có lỗi trong 24h, đầu phiên bạn thấy `[keel] ⚠ N lỗi hook…`, Claude cũng được báo, và `keel doctor` liệt kê chi tiết (exit 1).
- Bộ phân tích lệnh là **best-effort**: tách theo `;`, `&&`, `||`, `|`, xuống dòng, và đọc từng đoạn bằng `shlex`; chữ trong dấu nháy không bị tính là lệnh (`echo "rm -rf /"` không bị chặn). Từ 0.8.0, **thân heredoc và chuỗi trong nháy đơn là dữ liệu**: `cat > f <<EOF`, `python3 - <<EOF`, `git commit -F - <<EOF`, `git commit -m '… $(rm -rf ~) …'` không còn bị chặn nhầm. Ngoại lệ: dòng mở heredoc có shell (`bash <<EOF`, `cat <<EOF | sh`, `bash -c "$(cat <<EOF`) thì thân vẫn bị soi như lệnh. Từ 0.7.0 nó đọc vào trong `bash|sh|zsh -c '…'`, `eval`, `$(…)`, backtick, `xargs <lệnh>` và `find … -exec <lệnh>` (tối đa 3 tầng). Nó **không** đọc script được gọi hay chương trình `python -c`, và không biết `xargs` nhận gì từ stdin. Đây là lưới an toàn, không phải sandbox, nên vẫn giữ các rule permission (`ask`/`deny`) trong `settings.json`.

### 6.5. Git pre-push hook: chặn cả lệnh push bạn tự gõ

Các hook ở trên là hook của Claude Code, nên chỉ thấy lệnh **Claude** chạy. Git pre-push hook của Keel được cài vào từng clone (`.git/hooks/pre-push`) và chạy với **mọi** `git push` từ clone đó: lệnh bạn gõ trong terminal, nút Push của IDE, hay lệnh Claude chạy.

**Cài cho một repo** (cài một lần cho mỗi clone):

```bash
cd ~/code/my-service
keel prepush install          # cài hook (tự cài lệnh `keel` nếu chưa có)
keel prepush status           # xem đã cài chưa
keel prepush uninstall        # gỡ
```

Nếu repo **đã có** pre-push hook khác, Keel không ghi đè mà báo lỗi. Dùng `keel prepush install --chain` để giữ hook cũ: hook cũ chạy trước, nếu nó fail thì push dừng luôn. `uninstall` sẽ khôi phục hook cũ về chỗ cũ.

Nếu repo đặt `core.hooksPath` (husky, pre-commit, harness `hs`…), Keel không tự ghi vào thư mục đó. Dùng `--force` nếu bạn chắc chắn.

**Hook kiểm tra từng nhánh đang được push:**

| Tình huống | `warn` (mặc định) | `block` |
|---|---|---|
| Commit được push chưa có evidence test pass và sạch (tìm trong `.keel/evidence/log.jsonl`, theo đúng SHA được push, không chỉ HEAD) | cảnh báo, vẫn push | **chặn** |
| Push thẳng lên nhánh được bảo vệ | cảnh báo | **chặn** |
| Force push (không fast-forward) hoặc xoá nhánh được bảo vệ | **chặn** | **chặn** |
| Force push nhánh thường | cảnh báo | cảnh báo |
| Tag | không kiểm | không kiểm |

Ví dụ khi bị chặn:

```
[keel pre-push] CHẶN push:
  ✘ 'feat/http-retry' @ 1a2b3c4d chưa có evidence test pass (chạy /keel:test hoặc: keel evidence record -- <lệnh test>)
  (gate_mode=block; bỏ qua một lần: git push --no-verify)
```

**Lưu ý:**
- Hook đọc cùng config với phần còn lại của Keel: công tắc tổng `all off` tắt luôn hook này, `guard off` bỏ phần chặn force/xoá, `gate off` bỏ phần evidence và nhánh bảo vệ.
- `git push --no-verify` bỏ qua hook (đây là cơ chế của git). Nếu **Claude** chạy `git push --no-verify`, hook `pre-bash` coi đó là gate: cảnh báo ở `warn`, chặn ở `block`.
- Hook gọi `~/.local/bin/keel`. Lệnh này tự trỏ sang bản plugin mới khi phiên Claude mới bắt đầu. Nếu không thấy nó, hook dùng đường dẫn dự phòng; không có cả hai thì hook bỏ qua kiểm tra (fail-open).
- Đây vẫn là chốt chặn **trên máy bạn**. Muốn chặn cho cả team thì cần một bước kiểm tra trên CI.

### 6.6. Chặn cứng trên CI: `keel ci`

Hook của Claude Code và git pre-push đều chạy trên máy bạn, nên vẫn bỏ qua được (`--no-verify`, tắt hook…). **`keel ci check`** chạy trong pipeline của MR/PR, trên máy chủ CI, và làm **job fail** khi thay đổi vi phạm policy. Kết hợp với thiết lập "pipeline phải xanh mới được merge", không gì merge qua được nó.

**Thiết lập cho một repo** (một lần):

```bash
cd ~/code/my-service
keel init                     # nếu chưa: test_command, nhánh bảo vệ
keel ci init                  # đóng gói Keel vào .keel/ci/keel/ + viết job CI
```

- **GitLab**: `keel ci init` tạo `.keel/ci/keel.gitlab-ci.yml`. Bạn thêm vào `.gitlab-ci.yml` của repo:
  ```yaml
  include:
    - local: .keel/ci/keel.gitlab-ci.yml
  ```
  Đặt biến CI/CD `KEEL_CI_IMAGE` thành image có `git` và môi trường test của repo (mặc định là `python:3.12`).
- **GitHub**: tạo `.github/workflows/keel.yml`.
- Keel **không tự sửa** file CI sẵn có của bạn; nó chỉ in ra dòng cần thêm.
- Keel được *đóng gói vào repo* (`.keel/ci/keel/`, chỉ dùng thư viện chuẩn), nên CI không cần truy cập repo Keel private. Muốn cập nhật bản đóng gói: `keel ci init --force`.

**Để thành chặn cứng thật** (thiết lập của nền tảng, maintainer làm một lần):

| GitLab | GitHub |
|---|---|
| Settings → Merge requests → Merge checks → **Pipelines must succeed** | Settings → Branches/Rulesets → `main` → **Require status checks to pass** → chọn `keel-gate` |
| Settings → Repository → Protected branches → `main`/`develop`: Allowed to push = **No one** | Rule chặn push thẳng lên `main` |
| (nên) approval rule hoặc CODEOWNERS cho `.gitlab-ci.yml` và `.keel/**` | (nên) CODEOWNERS cho `.github/workflows/**` và `.keel/**` |

Lưu ý: trên GitHub, branch protection cho repo **private** cần gói trả phí (Pro/Team). Gói Free chỉ có cho repo public.

**Các kiểm tra** (mặc định; chỉnh trong khối `"ci"` của `.keel/config.json`):

| Kiểm tra | Chặn khi | Khoá cấu hình |
|---|---|---|
| `tests` | `test_command` fail, quá thời gian, hoặc **không chạy test nào** ("Ran 0 tests", "collected 0 items"…) | `run_tests`, `no_tests_is_failure`, `test_timeout` |
| `forbidden` | diff thêm hoặc sửa `.env`, `*.pem`, `id_rsa*`, `.keel/evidence/*`… (xoá chúng thì không sao) | `forbid_paths` |
| `secrets` | các dòng **thêm mới** chứa secret độ tin cậy cao (private key, token AWS, GitHub, GitLab, Slack, Anthropic/OpenAI, Google). Dòng có `keel:allow-secret` được bỏ qua | `scan_secrets` |
| `policy` | MR sửa `.keel/config.json`, `.keel/ci/**`, `.gitlab-ci.yml`, `.github/workflows/**` mà **không có nhãn** `keel-policy-change` (GitHub: file mẫu chạy lại gate khi gắn/bỏ nhãn) | `protect_paths`, `policy_change_label` |
| `plan` | nhánh khớp `require_plan` (ví dụ `["feat/*"]`) mà không có plan Keel (`Branch: <nhánh>`), hoặc plan chưa `done` hay còn mục chưa tick | `require_plan`, `plan_must_be_done` |
| `mutation` | điểm mutation trên các dòng đổi thấp hơn ngưỡng | `min_mutation_score` (ví dụ `0.6`), `max_mutants`, `mutation_timeout` |

**Chống tự nới luật:** policy được đọc từ **commit base** (nhánh đích), không phải từ code trong MR. Ví dụ: MR nào đặt `"run_tests": false` thì test vẫn chạy theo policy của nhánh đích, và kiểm tra `policy` báo MR đó đã sửa file policy.

**Fail-closed:** gate gặp lỗi nội bộ (base không tìm thấy vì clone nông, config hỏng…) thì job **fail** (exit 2), không cho qua. CI cần clone đủ lịch sử: `GIT_DEPTH: "0"` (GitLab) hoặc `fetch-depth: 0` (GitHub); file mẫu đã đặt sẵn.

**Thử trên máy trước khi đẩy:**

```bash
keel ci check --base origin/develop          # chạy đủ các kiểm tra như CI
keel ci check --only tests --only policy     # chỉ vài kiểm tra
keel ci check --junit report.xml --json      # báo cáo JUnit + JSON
```

Trên GitLab, báo cáo JUnit (`keel-gate.xml`) hiện trong tab Tests của MR.

**Giới hạn thật:** gate chạy code nằm trong chính repo. Một MR có thể sửa `.gitlab-ci.yml` để bỏ job, hoặc sửa `.keel/ci/keel/`. Khi đó kiểm tra `policy` sẽ báo, nhưng thứ thật sự chặn được việc này là **review bắt buộc** (CODEOWNERS/approval rule) cho các file đó. Đây là giới hạn chung của mọi gate CI nằm trong repo.

---

## 7. Evidence: bằng chứng test

**Ghi ở đâu:** `.keel/evidence/latest.json` và `.keel/evidence/log.jsonl`. Keel tự tạo `.keel/.gitignore` để **không commit** evidence, vì nó chỉ đúng trên máy bạn.

```json
{
  "command": "uv run pytest -q",
  "exit_code": 0,
  "head": "27bbff96…",
  "branch": "feat/http-retry",
  "dirty": false,
  "duration_s": 41.2,
  "recorded_at": "2026-11-30T15:02:11+07:00",
  "output_tail": "… 312 passed in 40.8s",
  "plan": "261130-http-retry"
}
```

**Khi nào được coi là OK** (`keel evidence status` trả về `OK`):
1. có `latest.json`;
2. `exit_code == 0`;
3. `head` trùng với HEAD hiện tại;
4. lúc ghi, tree không dirty (bỏ qua file chưa track và `.keel/`);
5. *(0.7.0)* nếu repo có `test_command` thì evidence phải chạy **đúng lệnh đó** (so sau khi gộp khoảng trắng). Chạy `keel evidence record -- true` hay một lệnh hẹp hơn không qua được gate;
6. *(0.7.0)* số test đã chạy (đọc từ dòng tổng kết của pytest, unittest, jest/vitest, cargo) không bằng 0. Không đọc được số thì bỏ qua điều kiện này.

Bản ghi có thêm `tests` (số test) và `config_command`. Claude không thể tự viết `latest.json`: cả `pre-bash` lẫn `pre-edit` đều chặn.

**Vì sao evidence hết hạn:** bạn commit thêm thì HEAD đổi và evidence cũ không còn đúng. Hook sẽ báo `evidence is for commit X, HEAD is Y`. Chạy lại `/keel:test`.

**Thói quen đúng:** code → commit → `/keel:test` → `/keel:review` → (sửa → commit → `/keel:test`) → `/keel:ship`.

---

## 8. Cấu hình

### 8.1. Thứ tự ưu tiên (sau ghi đè trước)

1. Mặc định trong code
2. `~/.config/keel/config.json`: cấu hình cá nhân, áp dụng mọi repo
3. `<repo>/.keel/config.json`: cấu hình riêng repo, nên commit
4. Biến môi trường `KEEL_GATE_MODE=warn|block|off`: cho một phiên

### 8.2. Các khoá

| Khoá | Mặc định | Ý nghĩa |
|---|---|---|
| `enabled` | `true` | công tắc tổng; `false` thì mọi hook nghỉ (mục 8.5) |
| `guard.enabled` | `true` | chặn và cảnh báo lệnh Bash nguy hiểm |
| `session_context` | `true` | đưa trạng thái vào context lúc đầu phiên |
| `gate_mode` | `"warn"` | `warn`: cảnh báo · `block`: chặn · `off`: tắt gate quy trình. Lệnh nguy hiểm luôn bị chặn. |
| `protected_branches` | `["main","master","develop","production","release/*"]` | pattern kiểu glob (`*`, `?`) |
| `audit.enabled` | `true` | tắt audit log |
| `audit.log_commands` | `false` | `true` thì ghi cả lệnh Bash (cắt ở 300 ký tự). Cẩn thận: lệnh có thể chứa secret. |
| `language` | `"vi"` | `vi` thì Claude trả lời tiếng Việt |
| `test_command` | `null` | lệnh test mặc định cho `keel evidence record` khi không truyền lệnh. Khi đã đặt, evidence chỉ được tính nếu chạy đúng lệnh này |
| `verify_on_stop` | `true` | hook `Stop` nhắc Claude chạy test khi kết thúc lượt trên code chưa test (mục 6.2c). `"notify"`: chỉ báo cho bạn, không bắt Claude làm thêm lượt. `false`: tắt |

### 8.3. Ví dụ cho `my-service`

Tạo `~/code/my-service/.keel/config.json`:

```json
{
  "test_command": "uv run pytest -q",
  "protected_branches": ["main", "master", "develop", "production", "release/*", "release-*"]
}
```

`release/*` **không** khớp với `release-2026-q4`. Nếu các nhánh `release-…` của team là nhánh chung, hãy thêm `"release-*"` như trên.

### 8.4. Một phiên làm việc "nghiêm"

```bash
KEEL_GATE_MODE=block claude
```

Trong phiên này, push hoặc mở MR mà thiếu evidence sẽ bị chặn thật.

### 8.5. Nút bật/tắt

Keel có 6 công tắc. Thay đổi có hiệu lực ngay ở lệnh tiếp theo, vì hook đọc lại config mỗi lần chạy (riêng `context` áp dụng từ phiên sau).

| Công tắc | Bật | Tắt |
|---|---|---|
| `all` | công tắc tổng: mọi hook Keel chạy | mọi hook nghỉ (skill vẫn dùng được) |
| `guard` | chặn lệnh nguy hiểm, cảnh báo lệnh rủi ro | không chặn, không cảnh báo |
| `gate` | `warn` (mặc định) hoặc `block` | `off`: không gate quy trình |
| `audit` | ghi audit log | không ghi |
| `context` | trạng thái đầu phiên | không đưa trạng thái vào context |
| `verify` | nhắc chạy test trước khi dừng (hook `Stop`) | không nhắc |

**Xem trạng thái:**

```text
/keel:toggle            (trong Claude Code)
keel status             (trong terminal)
```

```
Keel BẬT
  ● guard    on           Guard chặn lệnh nguy hiểm
  ● gate     on (warn)    Gate quy trình (evidence, nhánh bảo vệ)
  ● audit    on           Audit log
  ● context  on           Trạng thái đầu phiên
```

**Bật/tắt:**

| Muốn | Trong Claude Code | Trong terminal |
|---|---|---|
| tắt toàn bộ Keel | `! keel toggle all off` | `keel toggle all off` |
| bật lại | `/keel:toggle all on` | `keel toggle all on` |
| tắt guard | `! keel toggle guard off` | `keel toggle guard off` |
| đảo trạng thái (đang bật thì tắt và ngược lại) | `! keel toggle audit` | `keel toggle audit` |
| gate chặn thật | `/keel:toggle gate block` | `keel gate block` |
| gate về cảnh báo | `! keel gate warn` | `keel gate warn` |
| chỉ áp dụng cho repo hiện tại | thêm `--repo` | thêm `--repo` |

Không có `--repo`, công tắc ghi vào `~/.config/keel/config.json` và áp dụng cho mọi repo. Có `--repo`, nó ghi vào `<repo>/.keel/config.json` và chỉ áp dụng cho repo đó (ghi đè cấu hình chung).

**Vì sao có lệnh phải gõ kèm `!`?** Dấu `!` ở đầu ô chat chạy lệnh thẳng trong shell của bạn, không qua Claude. Keel cố ý **không cho Claude tự tắt** `all`, `guard`, `gate`, `audit`, hay hạ `gate` về `warn`/`off`. Nếu Claude chạy những lệnh đó, hook sẽ chặn. Claude sửa file config của Keel thì Claude Code sẽ hỏi bạn trước. Lý do: một agent không được tự gỡ lớp giám sát chính nó. Bật lên, hay chuyển sang `block`, thì Claude được làm.

Lệnh `keel` ngắn được cài vào `~/.local/bin/keel` khi bạn dùng `/keel:toggle` lần đầu, hoặc khi chạy `python3 …/scripts/keel.py install-cli`. Sau mỗi lần cập nhật plugin, nó tự trỏ sang bản mới khi phiên kế tiếp bắt đầu.

**Tắt hẳn cả plugin trong Claude Code:** gõ `/plugin`, chọn keel rồi Disable, hoặc chạy `claude plugin disable keel@keel` (bật lại: `claude plugin enable keel@keel`). Cách này tắt luôn cả skill.

### 8.6. Chế độ theo tên nhánh: tự do khi khám phá, chặt khi phát hành

Không cần bật/tắt gì, chỉ cần đặt tên nhánh:

| Nhánh | Chế độ gate mặc định | Ý nghĩa |
|---|---|---|
| `spike/*`, `explore/*`, `experiment/*` | `off` | thử ý tưởng thoải mái: không gate quy trình, không bắt plan hay TDD; Claude được nhắc là đang ở chế độ khám phá |
| mọi nhánh khác | theo `gate_mode` (mặc định `warn`) | |

Guard (chặn lệnh nguy hiểm) **vẫn chạy** ở mọi nhánh. Ý tưởng đáng giữ thì chuyển sang nhánh `feat/*`, viết test, rồi ship.

Tự thêm hoặc đổi trong `.keel/config.json` hay `~/.config/keel/config.json`:

```json
{
  "branch_modes": {
    "spike/*": "off",
    "hotfix/*": "block",
    "release-*": "block"
  }
}
```

**Thứ tự ưu tiên:** biến môi trường `KEEL_GATE_MODE` → mẫu đầu tiên khớp trong `branch_modes` → `gate_mode`. Lệnh `keel state` cho biết chế độ đang áp dụng và lấy từ đâu (`gate_mode_source`).

---

## 9. CLI `keel`

Lệnh `keel` được cài vào `~/.local/bin/keel` khi chạy `keel init`, `/keel:toggle`, hoặc `python3 …/scripts/keel.py install-cli`. Nó luôn trỏ tới bản plugin đang cài.

| Lệnh | Việc |
|---|---|
| `keel plan new <slug> [--title "…"]` | tạo `.keel/plans/<YYMMDD>-<slug>/plan.md` từ template, in ra đường dẫn |
| `keel plan list` | liệt kê plan và trạng thái |
| `keel plan status <thư-mục> <trạng-thái>` | `draft` · `approved` · `in-progress` · `done` · `abandoned` |
| `keel plan goal <thư-mục> [--turns N]` | in một dòng `/goal` từ các tiêu chí Done của plan, để dán vào phiên (mục 4.4) |
| `keel plan check <thư-mục> [--json]` | chạy lệnh kiểm của từng tiêu chí Done; exit 1 nếu có cái đỏ |
| `keel run <thư-mục> [--dry-run\|--status] [--max-usd N] [--attempts N] [--minutes N] [--model M] [--judge-model M] [--permission-mode auto\|acceptEdits\|dontAsk] [--no-review]` | làm hết plan đã duyệt không cần người trông; chạy lại để tiếp tục (mục 4.4) |
| `keel evidence record [--plan <dir>] -- <lệnh test>` | chạy test, in output, ghi evidence; exit code = exit code của test |
| `keel evidence record` | dùng `test_command` trong config |
| `keel evidence status` | `OK: …` (exit 0) hoặc `MISSING: …` (exit 1) |
| `keel audit [--days N] [--project <tên>]` | thống kê audit log |
| `keel doctor` | kiểm Python, git, config đang có hiệu lực, chỗ lưu audit, pre-push hook |
| `keel status` | trạng thái các công tắc |
| `keel toggle <part> [on\|off] [--repo]` · `keel gate <mode>` | bật/tắt (mục 8.5) |
| `keel prepush install [--chain] [--force]` · `uninstall` · `status` | git pre-push hook (mục 6.5) |
| `keel install-cli [--with-ccs]` | cài lệnh `keel` vào `~/.local/bin`; `--with-ccs` cài luôn proxy CCS |
| `keel upgrade [--dry-run]` | cập nhật Keel ở mọi scope đang cài (marketplace + user/project/local), trỏ lệnh `keel` sang bản mới (mục 13.5) |
| `keel init [--dry-run] [--force] [--chain] [--no-prepush]` | thiết lập repo (mục 2.6) |
| `keel state` | trạng thái repo dạng JSON: nhánh, chế độ, evidence, plan… (`/keel:go` dùng lệnh này) |
| `keel [-P PROFILE] [--dry-run] [tham số claude…]` | mở Keel CLI (mục 2.7) |
| `keel cli init` · `keel cli show` | tuỳ biến giao diện Keel CLI (mục 2.7) |
| `keel ccs [ui\|status\|accounts\|auth <provider> [--paste]\|start\|stop\|restart\|doctor\|guide]` | menu quản lý CCS / CLIProxy; không tham số thì mở menu (mục 2.8) |
| `keel cli theme [tên]` | liệt kê và xem trước theme, hoặc đặt theme mặc định: `ocean` · `forest` · `sunset` · `mono` (mục 2.7) |
| `keel ci check [--base REF] [--junit F] [--json] [--only X]` · `keel ci init [--platform gitlab\|github] [--force]` | chặn cứng trên CI (mục 6.6) |
| `keel bench [-n N] [--compare CMD] [--tokens] [--json]` | đo độ trễ hook và token luôn nạp (mục 9.1) |
| `keel affected [--base REF] [--run] [--json]` | test bị ảnh hưởng bởi thay đổi; `--run` chỉ chạy chúng (mục 9.2) |
| `keel mutate [--base REF] [--max N] [--timeout S] [--file F]` | mutation test trên các dòng vừa sửa (mục 9.2) |
| `keel proof run [--json]` | chạy các proof bug trong `.keel/proofs/` (mục 9.2) |

Ví dụ:

```bash
cd ~/code/my-service
keel evidence record -- uv run pytest -q tests/clients
keel evidence status && git push
keel audit --days 7 --project my-service
```

### 9.1. Đo hiệu năng: `keel bench`

`keel bench` chạy hook của Keel đúng như Claude Code gọi (mỗi lần một process mới, payload qua stdin) trong một repo tạm, rồi báo độ trễ p50/p95. Dòng `python3 -c pass` là **mức sàn**: thời gian khởi động Python mà hook viết bằng Python nào cũng không thể thấp hơn.

Kết quả trên máy này (40 lần mỗi kịch bản, ms):

| Kịch bản | 0.3.0 | 0.4.0 | Chi phí riêng của Keel (trên mức sàn ~19ms) |
|---|---|---|---|
| `ls -la`, `uv run pytest`, `git status` (đa số lệnh) | ~82–85 | ~25 | ~62–65 → **~6** (giảm ~10 lần) |
| `git push` (ship gate), `rm -rf ~` (bị chặn) | ~84 | ~54 | ~65 → ~35 |
| Edit file thường | ~72 | ~22 | ~53 → **~3** (giảm ~17 lần) |
| audit (chạy nền) · session-start | ~77–83 | ~53 | ~60 → ~34 |

Lý do: lệnh Bash không chứa từ khoá nào có luật kiểm tra (`rm`, `git push/commit/reset/…`, `dd`, `curl`, `keel`…) thì hook trả lời ngay mà không cần import gì. `.git/HEAD` được đọc thẳng từ file thay vì gọi `git`. `dataclasses`, `typing`, `subprocess` chỉ được import khi thật sự cần.

So với một hook khác dùng cùng payload:

```bash
keel bench --compare "python3 /đường/dẫn/hook_khác.py"
```

`--tokens` đo thêm số token luôn nạp vào mỗi phiên (cần `claude` CLI).

### 9.2. Vòng lặp nhanh, mutation và proof

**`keel affected`: chỉ chạy test bị ảnh hưởng**

```bash
keel affected            # liệt kê
keel affected --run      # chạy chỉ những test đó
keel affected --base origin/develop --json
```

- Lấy các file thay đổi so với điểm rẽ nhánh (`merge-base` với `origin/HEAD`, `main`…), cộng thay đổi chưa commit và file mới chưa track.
- Đọc **đồ thị import Python** của repo (`import a.b`, `from .x import y`, layout `src/`), rồi đi ngược từ file đã sửa tới mọi file test import nó, trực tiếp hay gián tiếp. Một `conftest.py` phụ thuộc vào module đã sửa sẽ kéo theo cả thư mục test của nó. Kết quả phân tích được cache theo mtime trong `.keel/cache/imports.json`.
- **Chạy cả suite** khi thay đổi chạm vào thứ mọi test đều dùng: `pyproject.toml`, file lock, `requirements*.txt`, `pytest.ini`/`tox.ini`/`setup.cfg`, `conftest.py` ở gốc.
- Thu hẹp được lệnh `pytest` và `unittest`. Lệnh khác (`npm test`…) thì chạy cả suite.
- **Không ghi evidence**, vì import động (`importlib`), file dữ liệu hay fixture có thể che mất liên kết. Trước khi ship vẫn phải chạy `/keel:test` với cả suite.

**`keel mutate`: test có thật sự giữ được code mới không?**

```bash
keel mutate                       # tối đa 25 mutant trên các dòng vừa sửa
keel mutate --file pkg/age.py --max 10
```

Với mỗi dòng Python (không phải test) đã sửa, Keel tạo một phiên bản sai nhỏ của code (mutant): `>=`↔`<`, `==`↔`!=`, `and`↔`or`, `not x`→`x`, `+`↔`-`, `*`↔`/`, `True`↔`False`, `n`→`n+1`, `return x`→`return None`. Rồi nó chỉ chạy những test bị ảnh hưởng:

- test fail → mutant **bị bắt** (tốt);
- test vẫn pass → mutant **sống sót**: test chưa chốt hành vi đó.

Ví dụ thật: với `return age >= 18` và test chỉ thử tuổi 30 và 5, mutant `18 → 19` sống sót, vì không test nào thử đúng tuổi 18. Thêm `assert is_adult(18)` thì nó bị bắt.

An toàn:
- file gốc được sao lưu trước mỗi mutant và **luôn được khôi phục**, đúng từng byte, kể cả comment;
- nếu lần chạy trước bị ngắt giữa chừng, bản sao lưu được khôi phục ở lần chạy sau;
- bytecode đi vào một cache tạm, để mutant không bao giờ bị chạy từ file `.pyc` cũ;
- file không có test nào phủ, hoặc test đang fail sẵn, thì được báo và bỏ qua.

Có những mutant "tương đương": đổi code mà hành vi không đổi. Mutant loại đó sống sót là bình thường; hãy ghi lý do rồi bỏ qua.

**`keel proof run`: bug phải có test đỏ**

Agent `keel:bug-prover` viết mỗi nghi vấn bug thành một test trong `.keel/proofs/test_proof_*.py`, khẳng định hành vi **đúng**. `keel proof run` chạy từng file:

| Kết quả | Nghĩa |
|---|---|
| `✘ BUG XÁC NHẬN` | test fail vì assertion: bug có thật |
| `○ không tái hiện` | test pass: bỏ finding |
| `? proof lỗi` | lỗi import, cú pháp hay fixture: proof hỏng chứ không chứng minh được gì, cần sửa proof |

`.keel/proofs/` nằm trong gitignore. Khi sửa bug, chuyển proof vào `tests/` để nó thành regression test.

---

## 10. Audit log

**Ở đâu:** `~/.local/state/keel/audit/<YYYY-MM-DD>.jsonl`. Đổi chỗ bằng `KEEL_STATE_DIR` hoặc `XDG_STATE_HOME`.

**Ghi gì:**

| event | trường |
|---|---|
| `PostToolUse` / `PostToolUseFailure` | `tool`, `detail` (tên skill · loại subagent · đường dẫn file · với Bash chỉ "chương trình + subcommand", ví dụ `git push`), `ok` |
| `gate` | `rule`, `level` (`deny`/`gate`/`warn`), `verdict` (`deny`/`warn`/`off`) |
| `UserPromptSubmit` | `prompt_chars`: chỉ **độ dài**, không bao giờ ghi nội dung |
| `SubagentStop` | `agent` |
| `SessionStart` / `SessionEnd` | `source` |
| `evidence`, `plan_status` | ghi bởi CLI |

Mọi dòng đều có `ts`, `session`, `cwd`.

**Xem nhanh:**

```bash
keel audit --days 7
# skill nào dùng nhiều nhất tuần này
cat ~/.local/state/keel/audit/*.jsonl | jq -r 'select(.tool=="Skill") | .detail' | sort | uniq -c | sort -rn
# mọi lần Keel chặn lệnh
cat ~/.local/state/keel/audit/*.jsonl | jq -c 'select(.event=="gate" and .verdict=="deny")'
# tool hay lỗi
cat ~/.local/state/keel/audit/*.jsonl | jq -r 'select(.ok==false) | .tool' | sort | uniq -c
```

Đây chính là nguyên liệu cho `/keel:retro`.

---

## 11. Kịch bản làm việc thật

### 11.1. Tính năng mới, từ yêu cầu đến MR GitLab

```text
cd ~/code/my-service && claude

> /keel:grill Cần đồng bộ đơn hàng sang hệ thống kho theo lô 50 bản ghi, có retry
  (trả lời 5–6 câu hỏi; Claude ghi brief.md)

> /keel:brainstorm
  (chọn phương án; decision.md)

> /keel:worktree
  (tạo ../my-service-wt-batch-sync trên feat/batch-sync từ origin/develop)

> /keel:plan
  (đọc plan, sửa nếu cần) > ok duyệt

> /keel:cook
  (Claude làm T1…Tn theo TDD, tick từng task; plan lớn thì giao implementer)

> commit đi
> /keel:test
  → keel evidence: PASS exit=0 head=1a2b3c4d

> /keel:review so với origin/develop
  (sửa blocker) > commit > /keel:test

> /keel:ship target develop
  → push + MR, mô tả có "How it was verified"
```

### 11.2. Bug từ traceback production

```text
> /keel:debug
  (dán traceback + log)
  → Claude tái hiện bằng một test fail, thu hẹp, kiểm từng giả thuyết, tìm ra nguyên nhân gốc
> sửa đi
  → regression test fail → sửa → pass → cả suite xanh
> commit, /keel:test, /keel:ship target develop
```

### 11.3. Sửa nhỏ trong 5 phút

```text
> /keel:fix endpoint /samples trả 500 khi template_id rỗng, phải là 422
```

### 11.4. Review MR của đồng nghiệp

```text
> git fetch && git switch feat/their-branch
> /keel:review so với origin/develop, đối chiếu với mô tả MR: (dán mô tả)
```

### 11.5. Cuối ngày / người khác làm tiếp

```text
> /keel:handoff
> /clear
> đọc handoff mới nhất trong .keel/handoff rồi làm tiếp
```

Phiên chỉ dài thôi thì không cần handoff: auto-compact giữ mạch làm việc. Handoff dành cho lúc bắt đầu lại từ đầu: sang ngày mới, đổi người, hoặc `/clear` để bỏ một hướng đã sai. Sau 2 lần sửa mà vẫn sai, `/clear` rồi viết lại một prompt gộp những gì đã học thường hiệu quả hơn tiếp tục sửa.

### 11.6. Chạy song song 2–3 việc

Mỗi việc một worktree (`/keel:worktree`), mỗi worktree một phiên Claude riêng (mỗi terminal một `claude`). Plan và evidence nằm riêng trong từng worktree nên không giẫm chân nhau.

### 11.7. Retro hằng tuần

```text
> /keel:retro dựa trên audit 7 ngày của my-service
  → đề xuất: thêm test_command, allow rule cho "uv run pytest *", một dòng CLAUDE.md…
> áp dụng 1 và 3
```

---

## 12. Mẹo khai thác tối đa

1. **Để Claude tự chọn skill.** Nói tự nhiên: "lỗi này là sao", "lên kế hoạch", "chạy test rồi tạo MR". Mô tả của skill đã có sẵn từ khoá tiếng Việt.
2. **Commit nhỏ và thường xuyên.** Evidence gắn với SHA, commit nhỏ giúp review và bisect dễ hơn.
3. **Đặt `test_command`** trong `.keel/config.json` của mỗi repo. `/keel:test` và `keel evidence record` sẽ dùng đúng lệnh mà không phải đoán.
4. **Commit `.keel/plans/` và `.keel/research/`.** Đó là tài liệu thiết kế miễn phí; MR có link tới plan thì người review hiểu nhanh hơn.
5. **Plan mode của Claude Code + Keel:** `Shift+Tab` hai lần để vào plan mode, rồi `/keel:plan`. Claude chỉ đọc và lập plan, không sửa code.
6. **Chạy headless:** `claude -p "/keel:test"` trong script, hoặc kiểm nhanh trước khi push: `keel evidence status || echo "chưa có evidence"`.
7. **Phiên nghiêm khi sắp release:** `KEEL_GATE_MODE=block claude`.
8. **Skill riêng để ngoài repo Keel:** skill chứa thông tin nội bộ (URL, token, tên dự án, tên người) giữ ở `~/.claude/skills` trên máy bạn. Chỉ đưa vào `plugins/keel/skills/` những skill dùng chung được (xem mục 13).
9. **Cài `glab`** để `/keel:ship` mở MR GitLab bằng một lệnh: `glab auth login` với GitLab của bạn.
10. **Định kỳ `/keel:retro`.** Harness tốt dần lên nhờ các đề xuất đến từ chính dữ liệu làm việc của bạn.

---

## 13. Sửa, mở rộng và cập nhật Keel

### 13.1. Cấu trúc

```
~/code/keel/
  .claude-plugin/marketplace.json     marketplace "keel"
  plugins/keel/
    .claude-plugin/plugin.json        tên, version
    skills/<tên>/SKILL.md             18 skill
    agents/*.md                       4 subagent
    hooks/hooks.json                  đăng ký hook
    hooks/keel_hook.py                pre-bash | audit | session-start
    scripts/guard_rules.py            luật chặn/cảnh báo lệnh Bash
    scripts/keel_lib.py               config, git, evidence, plan, audit
    scripts/keel.py                   CLI
    scripts/prepush.py                git pre-push hook
    scripts/ci_gate.py                keel ci (gate trên CI)
    scripts/fastpath.py               bộ lọc nhanh không import (hook Bash)
    scripts/init_repo.py              keel init / keel state
    scripts/bench.py                  keel bench
    scripts/affected.py               keel affected (đồ thị import Python)
    scripts/mutate.py                 keel mutate
    scripts/run_plan.py               keel run / keel plan check
    scripts/cli_launch.py             keel (Keel CLI): banner, profile, settings phiên
    scripts/statusline.py             thanh trạng thái
  output-styles/keel.md             output style keel
    templates/plan.md                 template plan
    tests/test_keel.py                231 test
  docs/HUONG-DAN.md                   tài liệu này
```

### 13.2. Thêm một skill mới

```bash
mkdir -p ~/code/keel/plugins/keel/skills/<tên>
$EDITOR ~/code/keel/plugins/keel/skills/<tên>/SKILL.md
```

```markdown
---
name: <tên>
description: <Làm gì. Dùng khi nào: liệt kê tình huống và từ khoá, cả tiếng Việt.>
---

# <Tiêu đề>
<hướng dẫn cho Claude: các bước, quy tắc, đầu ra>
```

`description` quyết định khi nào Claude tự gọi skill, nên hãy viết rõ "dùng khi…". Trong nội dung skill có thể dùng `${CLAUDE_PLUGIN_ROOT}` để trỏ tới thư mục plugin.

### 13.3. Thêm hoặc sửa một luật chặn

Sửa `scripts/guard_rules.py`: thêm `Finding(DENY|GATE|WARN, "<rule-id>", "<thông điệp>")` vào hàm `check_*` phù hợp. **Viết test trước** trong `tests/test_keel.py`.

### 13.4. Kiểm tra trước khi phát hành

```bash
cd ~/code/keel
python3 -m unittest discover -s plugins/keel/tests -v
claude plugin validate --strict .
claude plugin validate --strict plugins/keel
claude --plugin-dir plugins/keel plugin details keel     # thành phần + chi phí token
claude --plugin-dir plugins/keel                         # thử ngay, không cần cài
```

**Đo skill có kích hoạt không: `claude plugin eval`** (Claude Code ≥ 2.1.269). `plugins/keel/evals/` có các case viết bằng câu người dùng thật ("xử lý giúp tôi" kèm traceback, "soát code nhánh này", "hết ngày rồi", "thêm hàm…", "xác nhận giúp là nó chạy đúng chưa", "đẩy nhánh này lên rồi tạo merge request"…). Mỗi case chạy hai lần, một lần **có** Keel và một lần **không có** Keel. Grader `tool_used: Skill` cho biết skill Keel có được gọi không; grader `llm` chấm hành vi. Case `plain-question` là đối chứng: một câu hỏi kiến thức thuần không được khởi động quy trình nào. Mỗi lần chạy và mỗi grader `llm` là một model call thật trên tài khoản của bạn, nên chạy thử với `--runs 1` trước.

```bash
claude plugin eval plugins/keel --runs 1 -j 4 --max-cost-usd 4 --no-publish
claude plugin eval plugins/keel --case 'debug-*'        # một case
/skill-doctor                                          # trong phiên: skill nào chưa từng được gọi, tốn bao nhiêu context
```

Khi sửa `description` của skill, chạy lại eval trước và sau khi sửa. Không đo thì không biết bản sửa có tốt hơn không.

### 13.5. Phát hành phiên bản mới

1. Tăng `version` trong **cả** `plugins/keel/.claude-plugin/plugin.json` và `.claude-plugin/marketplace.json` (ví dụ `0.1.0` → `0.2.0`). Claude Code dựa vào version để biết có bản mới.
2. `git commit` rồi `git push`.
3. Trên mỗi máy, **một lệnh**:
   ```bash
   keel upgrade            # --dry-run: chỉ in các lệnh sẽ chạy
   ```
   Nó chạy `claude plugin marketplace update keel`, rồi `claude plugin update <plugin> --scope …` cho **mọi** chỗ `keel@keel` và `keel-panel@keel` đang cài (scope `user`, và `project`/`local` thì chạy ngay trong thư mục project đó; project đã bị xoá thì bỏ qua), in version cũ → mới, và trỏ lệnh `keel` sang bản mới. Máy còn bản cũ chưa có lệnh này thì chạy hai lệnh `claude plugin …` ở trên một lần.
4. Mở phiên mới hoặc gõ `/reload-plugins` (plugin chỉ nạp lại khi khởi động).
5. Gắn tag và push: `git tag -a v1.0.0 -m "Keel 1.0.0" && git push origin v1.0.0`. Workflow `release` tự tạo trang **Release** trên GitHub, ghi chú lấy từ mục "Mới ở 1.0.0" trong README kèm cách cài/cập nhật (script `tools/release_notes.py`). Tag cũ chưa có trang Release cũng được tạo luôn trong lần chạy đó.

### 13.6. Bot bảo trì hằng ngày

Repo Keel có hai bot chạy trên GitHub, không cần máy bạn bật:

**1. `maintenance` (GitHub Actions, `.github/workflows/maintenance.yml`)**: chạy lúc 08:00 giờ Việt Nam mỗi ngày, hoặc bấm *Actions → maintenance → Run workflow*:

1. Chạy test của chính bot (`tools/test_maintain.py`).
2. `tools/maintain.py --fix`:
   - đồng bộ các con số trong README, hướng dẫn, trang kiến trúc và README của plugin (số skill, agent, test, version) với code thật;
   - nâng version trong `marketplace.json` lên bằng `plugin.json`. **Không bao giờ hạ version**: nếu `marketplace.json` cao hơn thì bot báo lỗi để bạn sửa tay;
   - gỡ file rác bị track (`__pycache__/`, `*.pyc`, `.DS_Store`) khỏi git (file trên đĩa giữ nguyên);
   - báo các file `.json` hỏng.
3. Nếu có thay đổi: commit `chore(maintenance): …` dưới tên `github-actions[bot]`, chạy **`keel ci check`** (test, file cấm, secret) trên chính commit đó, và chỉ push lên `main` khi gate qua.
4. Xoá các nhánh trên remote **đã merge vào main** và không có commit mới trong 3 ngày. Không bao giờ đụng `main`, `master`, `develop`, `release*` hay tag.

Kết quả mỗi lần chạy hiện ở trang tóm tắt của run. Bot chỉ sửa số liệu và metadata, không sửa code plugin, và không ghi đè số đo lịch sử (ms, token) hay các mục "Mới ở 0.x".

Chạy thử trên máy:

```bash
python3 tools/maintain.py --check                   # báo lệch, exit 1 nếu cần sửa
python3 tools/maintain.py --fix                     # sửa trong working tree
python3 tools/maintain.py --prune-branches --dry-run
python3 -m unittest tools/test_maintain.py -v
```

**2. Dependabot (`.github/dependabot.yml`)**: mỗi thứ Hai mở PR `chore(deps): …` để nâng phiên bản các action trong `.github/workflows` (`actions/checkout`, `actions/setup-python`…). Keel không có thư viện Python bên ngoài, nên chỉ cần theo dõi mục này. Vì PR của Dependabot sửa `.github/workflows`, kiểm tra `policy` của gate sẽ báo fail cho tới khi bạn xem PR và gắn nhãn `keel-policy-change`. Gắn nhãn chính là bước bạn xác nhận đã duyệt. Từ 0.9.0 workflow lắng nghe cả sự kiện `labeled`, nên gắn nhãn là gate tự chạy lại (trước đó phải đóng rồi mở lại PR, vì "Re-run" dùng lại dữ liệu sự kiện cũ chưa có nhãn).

**Muốn bot thông minh hơn** (đọc issue, tự sửa lỗi nhỏ, viết changelog): có thể dùng Claude Code GitHub Action hoặc một tác vụ Claude chạy theo lịch. Cả hai cần bạn cấp quyền (API key, hoặc kết nối GitHub với Claude), nên chưa được bật sẵn.

---

## 14. Giới hạn và xử lý sự cố

| Triệu chứng | Nguyên nhân / cách xử lý |
|---|---|
| Gõ `/keel:` không thấy gì | Plugin chưa bật: `claude plugin list`. Mở **phiên mới** sau khi cài. |
| Không thấy dòng `Keel harness is active` | Không ở trong repo git (Keel vẫn chạy nhưng bỏ phần repo), hoặc plugin bị tắt. |
| Lúc nào cũng báo "no test evidence" | Chạy `/keel:test` **sau** commit cuối. Kiểm bằng `keel evidence status`. |
| "evidence was recorded with uncommitted changes" | Commit trước, rồi ghi lại evidence. |
| Hook chặn một lệnh bạn thật sự cần | Bạn tự chạy lệnh đó trong terminal (hook `pre-bash` chỉ áp dụng cho lệnh Claude chạy), hoặc sửa luật ở mục 13.3. |
| Git pre-push hook chặn push của bạn | Chạy `/keel:test` sau commit cuối; hoặc `git push --no-verify` một lần; hoặc `keel prepush uninstall`. |
| Muốn tắt cảnh báo quy trình tạm thời | `KEEL_GATE_MODE=off claude`, hoặc `! keel gate off` (nhớ bật lại) |
| Claude báo "không được tự tắt …" | Đúng thiết kế: bạn tự gõ lệnh với dấu `!` ở đầu (mục 8.5). |
| Thấy `keel: hook '…' error (ignored)` | Bug của Keel, phiên vẫn chạy. Chạy `keel doctor` và các test, rồi sửa. |
| Trùng skill với `hs` | Tắt `hs` ở repo đó (mục 2.4). |
| Cài từ GitHub bị lỗi quyền | Repo private: dùng URL SSH (`git@github.com:nguyenddung/keel-harness.git`) và kiểm `ssh -T git@github.com`. |

**Giới hạn đã biết:**
- Bộ phân tích Bash không đọc bên trong `$(…)`, `eval`, alias hay script.
- Gate kiểm "có bằng chứng hay không", không chống được việc cố ý gian lận (ví dụ ghi evidence bằng lệnh `true`).
- Evidence là theo máy, không thay thế CI.
- Hook của Claude Code chỉ áp dụng cho lệnh **Claude** chạy. Riêng việc push thì git pre-push hook (mục 6.5) áp dụng cho mọi lệnh, nhưng chỉ ở những clone đã cài nó, và `--no-verify` bỏ qua được.

---

## 15. Gỡ cài đặt

```bash
claude plugin uninstall keel@keel
claude plugin marketplace remove keel
rm -rf ~/.local/state/keel ~/.config/keel     # (tuỳ chọn) xoá audit log và config cá nhân
```

Thư mục `.keel/` trong các repo là của bạn: giữ lại làm tài liệu, hoặc xoá tuỳ ý.
