"""Rules that judge a Bash command before Claude runs it.

Three levels:
  deny     dangerous and hard to undo: always refused, whatever gate_mode says.
  gate     a skipped process step (push without evidence, commit on a protected
           branch): a warning in gate_mode=warn, a refusal in gate_mode=block.
  warn     risky but often legitimate: a warning only.

This is a best-effort parser, not a sandbox. It splits on ; && || | and newlines,
reads each piece with shlex, and follows commands one level down (up to MAX_DEPTH):
`bash|sh|zsh -c '<cmd>'`, `eval <cmd>`, `$(<cmd>)`, backticks, `xargs <cmd>` and
`find … -exec <cmd> ;`. It does not read scripts or `python -c` programs.
"""
from __future__ import annotations

import re
import shlex
from pathlib import Path

DENY, GATE, WARN = "deny", "gate", "warn"
SELF_DISABLE_RULE = "keel-self-disable"
EVIDENCE_TAMPER_RULE = "evidence-tamper"
# Rules that hold even when the master switch or the guard is off: they stop Claude
# from loosening Keel's own oversight or forging the evidence its gates trust.
SELF_PROTECT_RULES = {SELF_DISABLE_RULE, EVIDENCE_TAMPER_RULE}
MAX_DEPTH = 3
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}
INTERPRETERS = ("python", "perl", "ruby", "node", "deno", "bun", "php")
EVIDENCE_PATH = ".keel/evidence"
# Writers that change a file named among their arguments (reads such as cat/jq are fine).
FILE_WRITERS = {"cp", "mv", "tee", "rm", "truncate", "ln", "install", "dd", "touch", "rsync",
                "chmod", "unlink"}
EXPORTERS = {"export", "declare", "typeset", "readonly", "local"}
# Switches only the user may loosen. Claude may turn them on, never off.
OVERSIGHT_PARTS = {"all", "guard", "gate", "audit", "verify"}

SEPARATORS = {";", "&&", "||", "|", "&", "|&"}
PREFIXES = {"sudo", "nohup", "time", "command", "exec", "nice", "doas"}
SYSTEM_DIRS = {"/etc", "/usr", "/bin", "/sbin", "/boot", "/var", "/lib", "/lib64",
               "/opt", "/root", "/home", "/srv", "/sys", "/proc", "/dev"}


# Plain classes instead of dataclasses: importing dataclasses costs ~9 ms per hook call.
class Finding:
    __slots__ = ("level", "rule", "message")

    def __init__(self, level: str, rule: str, message: str):
        self.level, self.rule, self.message = level, rule, message

    def __eq__(self, other):
        return isinstance(other, Finding) and \
            (self.level, self.rule, self.message) == (other.level, other.rule, other.message)

    def __hash__(self):
        return hash((self.level, self.rule, self.message))

    def __repr__(self):
        return f"Finding({self.level!r}, {self.rule!r}, {self.message!r})"


class Context:
    __slots__ = ("branch", "is_protected")

    def __init__(self, branch, is_protected):
        self.branch, self.is_protected = branch, is_protected


from fastpath import TRIGGER_WORDS, might_match  # noqa: E402,F401  (re-export)


def split_segments(command: str) -> list[list[str]]:
    """Split a shell line into simple commands (lists of words)."""
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    lexer.commenters = ""
    segments: list[list[str]] = [[]]
    try:
        for tok in lexer:
            if tok in SEPARATORS:
                segments.append([tok])  # keep the separator as a marker for pipes
                segments.append([])
            else:
                segments[-1].append(tok)
    except ValueError:  # unbalanced quotes: fall back to whitespace split
        return [command.split()]
    return [s for s in segments if s]


def strip_prefixes(words: list[str]) -> list[str]:
    i = 0
    while i < len(words):
        w = words[i]
        if w in PREFIXES:
            i += 1
            while i < len(words) and words[i].startswith("-"):  # sudo -u x etc.
                i += 2 if words[i] in ("-u", "-g", "-n") else 1
            continue
        if w == "env":
            i += 1
            continue
        if "=" in w and not w.startswith("-") and w.split("=", 1)[0].isidentifier():
            i += 1
            continue
        break
    return words[i:]


def _danger_targets() -> set[str]:
    home = str(Path.home())
    base = {"/", "/*", "~", "~/", "~/*", "$HOME", "${HOME}", "$HOME/", "${HOME}/", "$HOME/*",
            ".", "./", "..", "../", "*", ".*", home, home + "/", home + "/*"}
    for d in SYSTEM_DIRS:
        base |= {d, d + "/", d + "/*"}
    return base


def check_rm(words: list[str]) -> list[Finding]:
    flags = "".join(w.lstrip("-") for w in words[1:] if w.startswith("-") and not w.startswith("--"))
    long_flags = {w for w in words[1:] if w.startswith("--")}
    recursive = "r" in flags or "R" in flags or "--recursive" in long_flags
    if "--no-preserve-root" in long_flags:
        return [Finding(DENY, "rm-no-preserve-root", "Chặn: rm --no-preserve-root.")]
    if not recursive:
        return []
    targets = [w for w in words[1:] if not w.startswith("-")]
    bad = [t for t in targets if t in _danger_targets()]
    if bad:
        return [Finding(DENY, "rm-rf-root",
                        f"Chặn: xoá đệ quy một thư mục gốc/quan trọng ({', '.join(bad)}). "
                        "Hãy ghi rõ đường dẫn con cần xoá.")]
    return []


def _git_subcommand(words: list[str]) -> tuple[Optional[str], list[str]]:
    i = 1
    while i < len(words):
        w = words[i]
        if w in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            i += 2
            continue
        if w.startswith("-"):
            i += 1
            continue
        return w, words[i + 1:]
    return None, []


def _ref_name(ref: str) -> str:
    for prefix in ("refs/heads/", "heads/"):
        if ref.startswith(prefix):
            return ref[len(prefix):]
    return ref


def check_git_push(args: list[str], ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    force = False
    delete = False
    positional: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("--force", "-f", "--force-if-includes") or a.startswith("--force-with-lease"):
            force = True
        elif a in ("--delete", "-d"):
            delete = True
        elif a == "--mirror":
            return [Finding(DENY, "git-push-mirror", "Chặn: git push --mirror ghi đè toàn bộ remote.")]
        elif a in ("-o", "--push-option", "--repo", "--receive-pack", "--exec"):
            i += 1
        elif a.startswith("-") and not a.startswith("--") and len(a) > 2 and "f" in a[1:]:
            force = True  # combined short flags like -uf
        elif not a.startswith("-"):
            positional.append(a)
        i += 1

    refspecs = positional[1:]
    targets: list[tuple[str, bool, bool]] = []  # (branch, forced, deleted)
    if not refspecs:
        targets.append((ctx.branch or "", force, delete))
    for spec in refspecs:
        plus = spec.startswith("+")
        spec = spec.lstrip("+")
        if spec.startswith(":"):
            targets.append((_ref_name(spec[1:]), False, True))
            continue
        dst = spec.split(":", 1)[1] if ":" in spec else spec
        if dst == "HEAD":
            dst = ctx.branch or ""
        targets.append((_ref_name(dst), force or plus, delete))

    for branch, forced, deleted in targets:
        if ctx.is_protected(branch) and deleted:
            findings.append(Finding(DENY, "git-push-delete-protected",
                                    f"Chặn: xoá nhánh được bảo vệ '{branch}' trên remote."))
        elif ctx.is_protected(branch) and forced:
            findings.append(Finding(DENY, "git-push-force-protected",
                                    f"Chặn: force push lên nhánh được bảo vệ '{branch}'."))
        elif ctx.is_protected(branch):
            findings.append(Finding(GATE, "git-push-protected",
                                    f"Push thẳng lên nhánh được bảo vệ '{branch}'. "
                                    "Nên push nhánh feature và mở MR/PR."))
        elif forced and "--force-with-lease" not in " ".join(args):
            findings.append(Finding(WARN, "git-push-force",
                                    "Force push: nên dùng --force-with-lease để không đè commit của người khác."))
    if "--no-verify" in args:
        findings.append(Finding(GATE, "push-no-verify",
                                "git push --no-verify bỏ qua pre-push hook của Keel."))
    return findings


SENSITIVE_NAMES = {".env", ".netrc", ".pgpass", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
                   "credentials.json", "service-account.json"}
SENSITIVE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".keystore", ".jks")
SAFE_ENV_SUFFIXES = (".example", ".sample", ".template", ".dist", ".defaults")


def is_sensitive_file(path: str) -> bool:
    name = path.rstrip("/").rsplit("/", 1)[-1]
    if name in SENSITIVE_NAMES or name.endswith(SENSITIVE_SUFFIXES):
        return True
    return name.startswith(".env.") and not name.endswith(SAFE_ENV_SUFFIXES)


def check_git(words: list[str], ctx: Context) -> list[Finding]:
    sub, args = _git_subcommand(words)
    if sub == "add":
        bad = [a for a in args if not a.startswith("-") and is_sensitive_file(a)]
        if bad:
            return [Finding(WARN, "sensitive-file-add",
                            f"Sắp đưa file nhạy cảm vào git ({', '.join(bad[:3])}): thường nên nằm trong "
                            ".gitignore. Kiểm tra lại trước khi commit.")]
        return []
    if sub == "push":
        return check_git_push(args, ctx)
    if sub == "commit":
        out = []
        if ctx.is_protected(ctx.branch):
            out.append(Finding(GATE, "git-commit-protected",
                               f"Đang commit thẳng vào nhánh được bảo vệ '{ctx.branch}'. "
                               "Nên tạo nhánh feature (/keel:worktree hoặc git switch -c)."))
        if "--no-verify" in args or "-n" in args:
            out.append(Finding(WARN, "no-verify", "--no-verify bỏ qua pre-commit hook."))
        return out
    if sub == "reset" and "--hard" in args:
        return [Finding(WARN, "git-reset-hard", "git reset --hard sẽ mất thay đổi chưa commit.")]
    if sub == "clean" and any(a.startswith("-") and "f" in a for a in args):
        return [Finding(WARN, "git-clean", "git clean -f xoá file chưa track (không khôi phục được).")]
    if sub == "branch" and any(a in ("-D", "--delete", "-d") for a in args):
        names = [a for a in args if not a.startswith("-")]
        if any(ctx.is_protected(n) for n in names):
            return [Finding(DENY, "git-branch-delete-protected", "Chặn: xoá nhánh được bảo vệ.")]
    if sub in ("checkout", "restore") and ("." in args) and ("--" in args or sub == "restore"):
        return [Finding(WARN, "git-discard", "Lệnh này huỷ mọi thay đổi chưa commit trong thư mục.")]
    return []


def check_keel_cli(words: list[str]) -> list[Finding]:
    """Refuse a Claude-run keel command that loosens Keel's own oversight."""
    args = [w for w in words if not w.startswith("-")]
    if "toggle" in args:
        rest = args[args.index("toggle") + 1:]
        if any(p in OVERSIGHT_PARTS for p in rest) and "off" in rest:
            part = next(p for p in rest if p in OVERSIGHT_PARTS)
            return [Finding(DENY, SELF_DISABLE_RULE,
                            f"Chặn: Claude không được tự tắt '{part}' của Keel. Nếu bạn muốn tắt, "
                            f"hãy tự gõ trong ô chat: ! keel toggle {part} off")]
    if "gate" in args:
        rest = args[args.index("gate") + 1:]
        if rest and rest[0] in ("warn", "off"):
            return [Finding(DENY, SELF_DISABLE_RULE,
                            f"Chặn: Claude không được tự nới gate. Nếu bạn muốn, hãy tự gõ: ! keel gate {rest[0]}")]
    return []


def _is_keel_cli(words: list[str]) -> bool:
    prog = Path(words[0]).name
    if prog == "keel":
        return True
    return prog.startswith("python") and len(words) > 1 and Path(words[1]).name == "keel.py"


def _substitutions(text: str) -> list[str]:
    """Bodies of $(...) and `...` in a raw command line (not $((arithmetic)))."""
    out, i, n = [], 0, len(text)
    while i < n:
        if text.startswith("$(", i) and not text.startswith("$((", i):
            depth, j = 1, i + 2
            while j < n and depth:
                depth += {"(": 1, ")": -1}.get(text[j], 0)
                j += 1
            out.append(text[i + 2:j - 1] if depth == 0 else text[i + 2:])
            i = j
        elif text[i] == "`":
            j = text.find("`", i + 1)
            if j < 0:
                break
            out.append(text[i + 1:j])
            i = j + 1
        else:
            i += 1
    return [b for b in out if b.strip()]


def _shell_c_string(words: list[str]) -> Optional[str]:
    """The command string of `bash -c '<cmd>'` (also -lc, -ic, -ec ...)."""
    for i, w in enumerate(words[1:], 1):
        if w.startswith("-") and not w.startswith("--") and "c" in w[1:]:
            return words[i + 1] if i + 1 < len(words) else None
        if not w.startswith("-"):
            return None  # a script path: not followed
    return None


XARGS_VALUE_FLAGS = {"-I", "-L", "-n", "-P", "-s", "-d", "-E", "-a", "--max-args", "--max-procs",
                     "--delimiter", "--arg-file", "--replace"}


def _xargs_command(words: list[str]) -> list[str]:
    i = 1
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in XARGS_VALUE_FLAGS else 1
    return words[i:]


def _strict_danger_targets() -> set[str]:
    """Danger targets that stay dangerous behind a find filter: not `.` or `*`."""
    return {t for t in _danger_targets() if not t.startswith(".") and t != "*"}


def check_find(words: list[str], ctx: "Context", depth: int) -> list[Finding]:
    i = 1
    while i < len(words) and words[i] in ("-H", "-L", "-P"):
        i += 1
    starts = []
    while i < len(words) and not words[i].startswith(("-", "(", "!")):
        starts.append(words[i])
        i += 1
    rest = words[i:]
    risky = [s for s in starts if s in _strict_danger_targets()]
    findings: list[Finding] = []
    if risky and "-delete" in rest:
        findings.append(Finding(DENY, "find-delete-root",
                                f"Chặn: find … -delete trên thư mục gốc/quan trọng ({', '.join(risky)})."))
    j = 0
    while j < len(rest):
        if rest[j] in ("-exec", "-execdir", "-ok", "-okdir"):
            k = j + 1
            while k < len(rest) and rest[k] not in (";", "\\;", "+"):
                k += 1
            inner = rest[j + 1:k]
            for start in (risky or ["{}"]):
                findings.extend(check_segment([start if w == "{}" else w for w in inner], ctx, depth + 1))
            j = k
        j += 1
    return findings


def check_env_loosening(words: list[str]) -> list[Finding]:
    """KEEL_GATE_MODE=warn|off set by Claude (prefix, env, export) loosens the git pre-push gate."""
    candidates, i = [], 0
    while i < len(words):
        w = words[i]
        if "=" in w and not w.startswith("-") and w.split("=", 1)[0].isidentifier():
            candidates.append(w)
        elif not (w in PREFIXES or w == "env" or w.startswith("-")):
            break
        i += 1
    if i < len(words) and words[i] in EXPORTERS:
        candidates.extend(w for w in words[i + 1:] if "=" in w)
    for w in candidates:
        key, _, value = w.partition("=")
        if key == "KEEL_GATE_MODE" and value.strip("'\"") != "block":
            return [Finding(DENY, SELF_DISABLE_RULE,
                            "Chặn: Claude không được tự đặt KEEL_GATE_MODE để nới gate. Nếu bạn muốn, "
                            f"hãy tự gõ: ! export {w}")]
    return []


def check_evidence_tamper(words: list[str]) -> list[Finding]:
    """Only the keel CLI may write .keel/evidence: a forged latest.json would open the ship gate."""
    hits = {i for i, w in enumerate(words) if EVIDENCE_PATH in w}
    if not hits:
        return []
    prog = Path(words[0]).name
    redirect = any(w in (">", ">>", ">|") and i + 1 in hits for i, w in enumerate(words)) or \
        any(">" in w and EVIDENCE_PATH in w.split(">", 1)[1] for w in words)
    writer = prog in FILE_WRITERS or (prog == "sed" and any(w.startswith("-i") for w in words)) \
        or prog.startswith(INTERPRETERS)
    if redirect or writer:
        return [Finding(DENY, EVIDENCE_TAMPER_RULE,
                        "Chặn: chỉ `keel evidence record` được ghi .keel/evidence (ship gate tin vào nó). "
                        "Chạy test qua: keel evidence record -- <lệnh test>")]
    return []


def check_segment(words: list[str], ctx: Context, depth: int = 0) -> list[Finding]:
    if depth > MAX_DEPTH:
        return []
    env_findings = check_env_loosening(words)
    words = strip_prefixes(words)
    if not words:
        return env_findings
    if _is_keel_cli(words):
        return env_findings + check_keel_cli(words[1:])
    found = env_findings + check_evidence_tamper(words)
    prog = Path(words[0]).name
    if prog in SHELLS:
        inner = _shell_c_string(words)
        return found + (analyze(inner, ctx, depth + 1) if inner else [])
    if prog == "eval":
        return found + analyze(" ".join(words[1:]), ctx, depth + 1)
    if prog == "xargs":
        return found + check_segment(_xargs_command(words), ctx, depth + 1)
    if prog == "find":
        return found + check_find(words, ctx, depth)
    return found + _check_program(words, ctx, prog)


def _check_program(words: list[str], ctx: Context, prog: str) -> list[Finding]:
    if prog == "rm":
        return check_rm(words)
    if prog == "git":
        return check_git(words, ctx)
    if prog.startswith("mkfs") or prog in ("wipefs", "shred") and any(w.startswith("/dev/") for w in words):
        return [Finding(DENY, "disk-wipe", f"Chặn: {prog} có thể xoá sạch ổ đĩa.")]
    if prog == "dd" and any(w.startswith("of=/dev/") for w in words):
        return [Finding(DENY, "dd-device", "Chặn: dd ghi thẳng vào thiết bị.")]
    if prog in ("chmod", "chown") and any(w in ("-R", "--recursive") for w in words):
        if any(w in ("/", "/*", "~", str(Path.home())) or w in SYSTEM_DIRS for w in words[1:]):
            return [Finding(DENY, "chmod-root", f"Chặn: {prog} -R trên thư mục gốc/hệ thống.")]
    if prog == "glab" and words[1:3] == ["mr", "create"]:
        return [Finding(GATE, "ship-mr", "")]  # message filled by the ship gate
    if prog == "gh" and words[1:3] == ["pr", "create"]:
        return [Finding(GATE, "ship-pr", "")]
    return []


# `<<EOF`, `<<-EOF`, `<<'EOF'`, `<<"EOF"`, not the here-string `<<<`.
HEREDOC_OP = re.compile(r"(?<!<)<<(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
FORK_BOMB = ":" + "(){"


def _unquoted(text: str, double: bool = False) -> str:
    """The text with single-quoted spans removed (and double-quoted ones too if double).

    Single quotes stop every expansion, so what they hold is data, never a command.
    Double quotes still expand $(...) and backticks, so they are kept by default.
    """
    out, i, n, in_double = [], 0, len(text), False
    while i < n:
        ch = text[i]
        if ch == "\\" and not in_double and i + 1 < n:
            out.append(text[i:i + 2])
            i += 2
            continue
        if ch == "'" and not in_double:
            j = text.find("'", i + 1)
            if j < 0:
                break
            i = j + 1
            continue
        if ch == '"':
            in_double = not in_double
            if double:
                i += 1
                continue
        if not (double and in_double):
            out.append(ch)
        i += 1
    return "".join(out)


def _open_quote(prefix: str) -> bool:
    """True when prefix ends inside an unclosed single or double quote."""
    quote, i = None, 0
    while i < len(prefix):
        ch = prefix[i]
        if ch == "\\" and quote != "'":
            i += 2
            continue
        if quote is None and ch in "'\"":
            quote = ch
        elif ch == quote:
            quote = None
        i += 1
    return quote is not None


SHELL_WORD = re.compile(r"(?:^|[\s|;&(`])(?:[\w./-]*/)?(?:%s|eval|source)(?=$|[\s;&|)])"
                        % "|".join(sorted(SHELLS)))


def _line_runs_shell(line: str) -> bool:
    """Whether a shell may execute a heredoc started on this line: `bash <<EOF`,
    `cat <<EOF | sh`, `bash -c "$(cat <<EOF`, `eval "$(cat <<EOF`. Conservative:
    any shell word outside single quotes counts."""
    return bool(SHELL_WORD.search(_unquoted(line)))


def strip_data(command: str) -> tuple[str, list[str]]:
    """Split heredoc bodies out of a command line.

    Returns the command with every heredoc body removed, and the bodies that a shell
    will execute (`bash <<EOF … EOF`), which must still be checked. Other bodies
    (`cat > f <<EOF`, `python3 - <<EOF`, `git commit -F - <<EOF`) are data.
    """
    if "<<" not in command:
        return command, []
    kept, shell_bodies, pending = [], [], []  # pending: [(delim, strip_tabs, to_shell)]
    body: list[str] = []
    for line in command.split("\n"):
        if pending:
            delim, strip_tabs, to_shell = pending[0]
            if (line.lstrip("\t") if strip_tabs else line) == delim:
                if to_shell:
                    shell_bodies.append("\n".join(body))
                body = []
                pending.pop(0)
            else:
                body.append(line)
            continue
        kept.append(line)
        for m in HEREDOC_OP.finditer(line):
            prefix = line[:m.start()]
            if _open_quote(prefix):
                continue  # `<<` inside a quoted string is text
            pending.append((m.group(3), m.group(1) == "-", _line_runs_shell(line)))
    if pending and pending[0][2] and body:  # unterminated body fed to a shell
        shell_bodies.append("\n".join(body))
    return "\n".join(kept), shell_bodies


def analyze(command: str, ctx: Context, depth: int = 0) -> list[Finding]:
    findings: list[Finding] = []
    if depth > MAX_DEPTH or not command:
        return findings
    command, shell_bodies = strip_data(command)
    for body in shell_bodies:
        findings.extend(analyze(body, ctx, depth + 1))
    for body in _substitutions(_unquoted(command)):
        findings.extend(analyze(body, ctx, depth + 1))
    if FORK_BOMB in _unquoted(command, double=True).replace(" ", ""):
        findings.append(Finding(DENY, "fork-bomb", "Chặn: fork bomb."))
    segments = split_segments(command)
    for idx, seg in enumerate(segments):
        if seg in (["|"], ["|&"]):
            prev = strip_prefixes(segments[idx - 1]) if idx > 0 else []
            nxt = strip_prefixes(segments[idx + 1]) if idx + 1 < len(segments) else []
            if prev and nxt and Path(prev[0]).name in ("curl", "wget") and \
                    Path(nxt[0]).name in ("sh", "bash", "zsh", "python", "python3"):
                findings.append(Finding(WARN, "curl-pipe-shell",
                                        "Tải script từ mạng rồi chạy ngay: nên tải về và đọc trước."))
            continue
        if seg in ([s] for s in SEPARATORS):
            continue
        for i, w in enumerate(seg):
            if w in (">", ">>") and i + 1 < len(seg) and seg[i + 1].startswith(("/dev/sd", "/dev/nvme", "/dev/disk")):
                findings.append(Finding(DENY, "redirect-device", "Chặn: ghi đè thẳng vào ổ đĩa."))
        findings.extend(check_segment(seg, ctx, depth))
    return findings


def git_calls(command: str) -> list[tuple[str, list[str]]]:
    """(subcommand, args) of every top-level git call in a command line."""
    out = []
    for seg in split_segments(strip_data(command)[0]):
        words = strip_prefixes(seg)
        if words and Path(words[0]).name == "git":
            sub, args = _git_subcommand(words)
            if sub:
                out.append((sub, args))
    return out


def commits_all(args: list[str]) -> bool:
    """`git commit -a` / `-am` / `--all`: tracked changes go in without `git add`."""
    return any(a == "--all" or (a.startswith("-") and not a.startswith("--") and "a" in a[1:])
               for a in args)


def is_ship_command(findings: list[Finding], command: str) -> bool:
    if any(f.rule in ("ship-mr", "ship-pr") for f in findings):
        return True
    for seg in split_segments(strip_data(command)[0]):
        words = strip_prefixes(seg)
        if words and Path(words[0]).name == "git" and _git_subcommand(words)[0] == "push":
            return True
    return False
