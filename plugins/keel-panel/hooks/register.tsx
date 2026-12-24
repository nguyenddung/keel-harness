import { atom, read, update } from 'claude-code'
import type { Hook, Register } from 'claude-code'

import type { PanelMode, PlanTask, PlanView } from '../types'

// Keel panel:
// - the open plan in .keel/plans/<dir>/plan.md above the prompt (one line by default,
//   /keel-panel cycles compact → full → hidden), stepping aside while a slash command
//   is typed so the typeahead keeps the room;
// - keyword rows in the slash typeahead ("/loi" → /keel:debug), accents optional;
// - short Vietnamese descriptions for Keel's commands in the typeahead.
const plan = atom({ plugin: 'keel-panel', key: 'plan' } as const, null, { shape: 'plan-1' })
const mode = atom({ plugin: 'keel-panel', key: 'mode' } as const, 'compact', { shape: 'mode-1' })
const slash = atom({ plugin: 'keel-panel', key: 'slash' } as const, false)

type Dollar = Parameters<Hook<'turn.complete'>>[0]

const ACCENT = '#5ad1c9'
const CHANGING = new Set(['Edit', 'Write', 'MultiEdit', 'NotebookEdit', 'Bash'])
const CLOSED = new Set(['done', 'abandoned'])
const RANK: Record<string, number> = { 'in-progress': 0, approved: 1 }
const NEXT_MODE: Record<PanelMode, PanelMode> = { compact: 'full', full: 'hidden', hidden: 'compact' }
const MODE_TEXT: Record<PanelMode, string> = {
  compact: 'Bảng plan Keel: dạng gọn (1 dòng).',
  full: 'Bảng plan Keel: dạng đầy đủ.',
  hidden: 'Bảng plan Keel: đã ẩn. Gõ /keel-panel để hiện lại.',
}

// command → [short Vietnamese line, keywords (folded: no accents, no spaces)]
const COMMANDS: Record<string, [string, string[]]> = {
  'keel:go': ['Làm việc bất kỳ, Keel tự chọn đường đi', ['go', 'lamdi', 'xuly', 'tieptheo', 'next', 'viec']],
  'keel:plan': ['Lên kế hoạch trước khi code', ['plan', 'lenplan', 'kehoach', 'lapkehoach']],
  'keel:cook': ['Làm theo plan đã duyệt, test trước', ['cook', 'trienkhai', 'lamtheoplan', 'implement']],
  'keel:debug': ['Tìm nguyên nhân lỗi trước khi sửa', ['debug', 'loi', 'bug', 'crash', 'khongchay', 'error', 'traceback']],
  'keel:fix': ['Sửa nhanh một thay đổi nhỏ', ['fix', 'suanhanh', 'suanho', 'quickfix', 'sua']],
  'keel:test': ['Chạy test và ghi evidence', ['test', 'chaytest', 'kiemthu']],
  'keel:review': ['Review code, bug nào cũng có test chứng minh', ['review', 'soatcode', 'codereview', 'kiemtra']],
  'keel:ship': ['Push và mở PR / MR', ['ship', 'push', 'pr', 'mr', 'taomr', 'mopr', 'merge']],
  'keel:verify': ['Kiểm chứng trước khi báo xong', ['verify', 'daxong', 'xong', 'kiemchung']],
  'keel:tdd': ['Viết test trước (TDD)', ['tdd', 'viettesttruoc', 'testtruoc']],
  'keel:grill': ['Hỏi kỹ để làm rõ yêu cầu', ['grill', 'hoiky', 'lamro', 'yeucau']],
  'keel:brainstorm': ['So sánh phương án trước khi làm', ['brainstorm', 'phuongan', 'sosanh', 'cachlam']],
  'keel:research': ['Tra cứu từ nguồn gốc, có trích dẫn', ['research', 'timhieu', 'tracuu']],
  'keel:handoff': ['Ghi chú bàn giao cho phiên sau', ['handoff', 'bangiao', 'tomtat']],
  'keel:retro': ['Rút kinh nghiệm sau một việc', ['retro', 'rutkinhnghiem', 'nhinlai']],
  'keel:artifact': ['Tạo trang HTML đẹp, publish lên claude.ai', ['artifact', 'taotrang', 'lamtrang', 'dashboard', 'landing']],
  'keel:worktree': ['Làm trên nhánh riêng (worktree)', ['worktree', 'nhanhrieng', 'songsong', 'branch']],
  'keel:toggle': ['Bật / tắt các phần của Keel', ['toggle', 'battat', 'bat', 'tat']],
  'keel-panel': ['Bảng plan: gọn → đầy đủ → ẩn', ['panel', 'bangplan', 'an', 'hien']],
}

export function fold(text: string): string {
  return text
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[đĐ]/g, 'd')
    .toLowerCase()
    .replace(/[^a-z0-9]/g, '')
}

export function keywordRows(token: string): { text: string; label: string; description: string }[] {
  const q = fold(token.replace(/^\//, ''))
  if (q.length < 2) {
    return []
  }
  const scored: [number, string][] = []
  for (const [name, [, words]] of Object.entries(COMMANDS)) {
    let best = 0
    for (const w of words) {
      if (w === q) best = Math.max(best, 3)
      else if (w.startsWith(q)) best = Math.max(best, 2)
      else if (q.length >= 3 && w.includes(q)) best = Math.max(best, 1)
    }
    if (best > 0) {
      scored.push([best, name])
    }
  }
  scored.sort((a, b) => b[0] - a[0] || a[1].localeCompare(b[1]))

  return scored.slice(0, 6).map(([, name]) => ({
    text: `/${name}`,
    label: `/${name}`,
    description: COMMANDS[name]![0],
  }))
}

export function parsePlan(name: string, text: string): PlanView {
  let status = 'unknown'
  let section = ''
  let heading: string | null = null
  const tasks: PlanTask[] = []
  for (const raw of text.split('\n')) {
    const line = raw.trim()
    if (status === 'unknown' && /^status:/i.test(line)) {
      status = line.slice(line.indexOf(':') + 1).trim().toLowerCase()
    } else if (line.startsWith('## ')) {
      section = line.slice(3).trim().toLowerCase()
      heading = null
    } else if (section === 'tasks' && line.startsWith('### ')) {
      heading = line.slice(4).trim()
      tasks.push({ title: heading, done: false })
    } else if (section === 'tasks' && /^[-*] \[[ xX]\]/.test(line)) {
      const done = /^[-*] \[[xX]\]/.test(line)
      const last = tasks[tasks.length - 1]
      if (heading !== null && last) {
        last.done = done
      } else {
        tasks.push({ title: line.slice(5).trim(), done })
      }
    }
  }

  return { name, status, tasks }
}

async function loadPlan($: Dollar): Promise<PlanView | null> {
  const root: string = await $.session.root()
  const dir = `${root}/.keel/plans`
  if (!(await $.fs.exists(dir))) {
    return null
  }
  const entries = await $.fs.list(dir)
  const open: PlanView[] = []
  for (const entry of entries) {
    if (entry.kind !== 'dir') {
      continue
    }
    const text = await $.fs.read(`${dir}/${entry.name}/plan.md`).catch(() => null)
    if (typeof text !== 'string') {
      continue
    }
    const view = parsePlan(entry.name, text)
    if (!CLOSED.has(view.status) && view.tasks.length > 0) {
      open.push(view)
    }
  }
  open.sort((a, b) => (RANK[a.status] ?? 2) - (RANK[b.status] ?? 2) || b.name.localeCompare(a.name))

  return open[0] ?? null
}

async function refresh($: Dollar): Promise<void> {
  const view = await loadPlan($).catch(() => null)
  await update($, plan, () => view)
}

// Written only when it flips, so typing costs no state write per key.
let slashNow = false

async function setSlash($: Dollar, text: string): Promise<void> {
  const isSlash = text.trimStart().startsWith('/')
  if (isSlash !== slashNow) {
    slashNow = isSlash
    await update($, slash, () => isSlash)
  }
}

function progress(view: PlanView): { done: number; total: number; bar: string; current: number } {
  const done = view.tasks.filter(t => t.done).length
  const total = view.tasks.length
  const cells = 8
  const filled = Math.round((cells * done) / total)

  return { done, total, bar: '▰'.repeat(filled) + '▱'.repeat(cells - filled), current: view.tasks.findIndex(t => !t.done) }
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'keel-panel',
      description: COMMANDS['keel-panel']![0],
    })
    const ran = await next(e)
    await refresh($)

    return ran
  })

  on('command.run', { command: 'keel-panel' }, async $ => {
    const now = await update($, mode, value => NEXT_MODE[(value ?? 'compact') as PanelMode] ?? 'compact')

    return { text: MODE_TEXT[now as PanelMode] }
  })

  // Nothing waits on autocomplete, so watching the draft here adds no typing latency.
  on('prompt.autocomplete', async ($, e, next) => {
    await setSlash($, e.text)
    const below = await next(e)
    if (e.start !== 0 || !e.token.startsWith('/')) {
      return below
    }

    return { suggestions: [...below.suggestions, ...keywordRows(e.token)] }
  })

  on('prompt.change', async ($, e, next) => {
    await setSlash($, e.text)

    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    await setSlash($, '').catch(() => undefined)

    return next(e)
  })

  on('command.describe', { command: /^keel[:-]/ }, async ($, e, next) => {
    const described = await next(e)
    const mine = COMMANDS[e.command]

    return mine ? { ...described, description: mine[0] } : described
  })

  on('tool.call', async ($, e, next) => {
    const ran = await next(e)
    if (CHANGING.has(e.tool)) {
      await refresh($).catch(() => undefined)
    }

    return ran
  })

  on('turn.complete', async ($, e, next) => {
    const ran = await next(e)
    await refresh($).catch(() => undefined)

    return ran
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const view = await read($, plan)
    const shown = (await read($, mode)) ?? 'compact'
    if (e.props.hasSurvey || view === null || shown === 'hidden' || (await read($, slash))) {
      return next(e)
    }
    const { Box, Text } = $.ui.resolve(e)
    const p = progress(view)
    const working = e.props.isWorking ? ' · đang làm' : ''
    const task = p.current >= 0 ? `  ▸ ${view.tasks[p.current]!.title}${working}` : '  ✔ xong hết'

    if (shown === 'compact') {
      return (
        <Text color={ACCENT} wrap="truncate-end">
          ⚓ {view.name}  {p.bar} {p.done}/{p.total}{task}
        </Text>
      )
    }

    const room = Math.max(1, Math.min(7, e.props.maxRows - 2))
    const start = Math.max(0, Math.min(p.current < 0 ? p.total - room : p.current - 1, p.total - room))

    return (
      <Box flexDirection="column">
        <Text color={ACCENT} bold wrap="truncate-end">
          ⚓ plan · {view.name}  {p.bar} {p.done}/{p.total}
        </Text>
        {view.tasks.slice(start, start + room).map((t, i) => {
          if (t.done) {
            return <Text dimColor wrap="truncate-end">✔ {t.title}</Text>
          }
          if (start + i === p.current) {
            return <Text bold wrap="truncate-end">▸ {t.title}{working}</Text>
          }

          return <Text dimColor wrap="truncate-end">○ {t.title}</Text>
        })}
      </Box>
    )
  })
}
