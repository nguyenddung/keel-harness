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

Trong phiên Claude Code cũng có thể gõ `/plugin marketplace add ~/code/keel` rồi `/plugin install keel@keel`. **Cập nhật khi có bản mới:** một lệnh, cho mọi chỗ Keel đang cài (user, project, local):

```bash
keel upgrade            # thêm --dry-run để xem trước các lệnh
```

Rồi mở phiên mới hoặc gõ `/reload-plugins`. Máy đang ở bản cũ hơn 0.9.1 thì lần đầu chạy tay: `claude plugin marketplace update keel && claude plugin update keel@keel`.

Muốn thử mà chưa cài: `claude --plugin-dir ~/code/keel/plugins/keel`.

## Bắt đầu nhanh

```bash
cd ~/code/<repo> && keel init     # một lần cho mỗi repo: lệnh test, nhánh bảo vệ, pre-push hook
keel                               # Keel CLI: Claude Code + banner, thanh trạng thái, spinner, style Keel
> /keel:go thêm retry cho client HTTP   # Keel tự chọn đường đi và chạy hết chuỗi
> /keel:go                             # "bước tiếp theo là gì?"
```

Gõ `keel` thay cho `claude` để có giao diện Keel: banner trạng thái repo, thanh trạng thái `⚓ keel │ repo ⎇ nhánh │ ✓ test │ gate │ plan 2/5 │ model │ ctx%`, spinner tiếng Việt, output style `keel`, và profile model (`keel -P sonnet`, `keel -P deepseek`). Tuỳ biến bằng `keel cli init` (xem [mục 2.7](docs/HUONG-DAN.md#27-keel-cli-gõ-keel-thay-cho-claude)).

Ba công cụ cho độ kỹ và tốc độ:
- `keel affected --run`: chỉ chạy test bị ảnh hưởng (theo đồ thị import Python), thay vì cả suite.
- `keel mutate`: kiểm xem test có bắt được phiên bản sai của chính các dòng vừa sửa không.
- `/keel:review`: mọi bug phải có một **test đỏ chứng minh** (agent `bug-prover`), nên không có báo động giả.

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

## Quy trình

| Bước | Skill | Kết quả |
|---|---|---|
| Làm rõ yêu cầu | `/keel:grill` | `brief.md`: mục tiêu, Done, phạm vi, ràng buộc |
| Chọn cách làm | `/keel:brainstorm` | `decision.md`: 2–4 phương án, chọn một, lý do |
| Lên kế hoạch | `/keel:plan` | `.keel/plans/<ngày>-<slug>/plan.md`: các task nhỏ, viết test trước |
| Triển khai | `/keel:cook` | làm từng task theo TDD, tick task, ghi Log; có thể giao cho subagent `implementer` |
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
  evidence/latest.json, log.jsonl                     ← gitignore (theo máy)
  handoff/*.md                                        ← gitignore
  config.json                                         ← tuỳ chọn, nên commit
```

Keel tự tạo `.keel/.gitignore` để loại `evidence/` và `handoff/`.

## CLI

Skill gọi `plugins/keel/scripts/keel.py`. Bạn cũng có thể gọi trực tiếp:

```bash
python3 ~/code/keel/plugins/keel/scripts/keel.py plan list
python3 ~/code/keel/plugins/keel/scripts/keel.py evidence record -- uv run pytest -q
python3 ~/code/keel/plugins/keel/scripts/keel.py evidence status
python3 ~/code/keel/plugins/keel/scripts/keel.py audit --days 7
python3 ~/code/keel/plugins/keel/scripts/keel.py doctor
```

## Phát triển

```bash
python3 -m unittest discover -s plugins/keel/tests -v   # test (stdlib, không cần pytest)
claude plugin validate --strict .                       # kiểm marketplace
claude plugin validate --strict plugins/keel            # kiểm plugin
claude --plugin-dir plugins/keel plugin details keel    # thành phần + chi phí token
```

Cấu trúc:

```
.claude-plugin/marketplace.json
plugins/keel/
  .claude-plugin/plugin.json
  skills/<tên>/SKILL.md      17 skill
  agents/*.md                implementer, spec-reviewer, standards-reviewer, bug-prover
  hooks/hooks.json           đăng ký hook
  hooks/keel_hook.py         entry point: pre-bash | audit | session-start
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
  scripts/cli_launch.py      keel (Keel CLI)
  scripts/statusline.py      thanh trạng thái
  output-styles/keel.md      output style
  templates/plan.md
  tests/test_keel.py
```

## Bảo trì tự động

- **`maintenance`** (GitHub Actions, 08:00 mỗi ngày): đồng bộ số skill/agent/test/version trong docs, nâng version trong `marketplace.json` (không bao giờ hạ), gỡ file rác bị track, chạy `keel ci check`, rồi commit `chore(maintenance): …` lên `main`. Bot cũng xoá các nhánh đã merge quá 3 ngày. Code của bot nằm ở `tools/maintain.py`, có test riêng.
- **Dependabot**: mỗi thứ Hai mở PR `chore(deps): …` để nâng phiên bản các GitHub Action.

Xem [mục 13.6](docs/HUONG-DAN.md#136-bot-bảo-trì-hằng-ngày).

## Cảm hứng

Ý tưởng (không phải code) học từ: kiến trúc hook ba hạng và gate theo artifact của [sdlc-harness](https://github.com/hieubui2409/sdlc-harness-release); chuỗi brainstorm → plan → subagent-driven development và quy tắc "evidence over claims" của [obra/superpowers](https://github.com/obra/superpowers); grill-me, review hai lăng kính và handoff/retro của [mattpocock/skills](https://github.com/mattpocock/skills); định dạng skill của [anthropics/skills](https://github.com/anthropics/skills); khoá tiêu chí hoàn thành, sổ bài học do model tự chọn và luật hội tụ review/verify từ các bài [Effective harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents), [The components of agent memory](https://www.anthropic.com/engineering/components-of-agent-memory), [How the Claude Code team thinks about verification](https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/) và [How the Claude Code team does code review](https://claude.dev/blog/solving-code-review-at-anthropic/).

## License

MIT, xem [LICENSE](LICENSE).
