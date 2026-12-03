import { atom, read, update } from 'claude-code'
import type { Hook, Register } from 'claude-code'

import type { PlanTask, PlanView } from '../types'

// Keel plan panel: the open plan in .keel/plans/<dir>/plan.md as a checklist
// above the prompt. Re-read after every file-changing tool call and each turn.
const plan = atom({ plugin: 'keel-panel', key: 'plan' } as const, null, { shape: 'plan-1' })
const hidden = atom({ plugin: 'keel-panel', key: 'hidden' } as const, false)

type Dollar = Parameters<Hook<'turn.complete'>>[0]

const ACCENT = '#5ad1c9'
const CHANGING = new Set(['Edit', 'Write', 'MultiEdit', 'NotebookEdit', 'Bash'])
const CLOSED = new Set(['done', 'abandoned'])
const RANK: Record<string, number> = { 'in-progress': 0, approved: 1 }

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

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'keel-panel',
      description: 'Bật/tắt bảng plan Keel phía trên ô nhập',
    })
    const ran = await next(e)
    await refresh($)

    return ran
  })

  on('command.run', { command: 'keel-panel' }, async $ => {
    const now = await update($, hidden, value => !value)

    return { text: now ? 'Đã ẩn bảng plan Keel.' : 'Đã hiện bảng plan Keel.' }
  })

  on('tool.call', async ($, e, next) => {
    const ran = await next(e)
    if (CHANGING.has(e.tool)) {
      await refresh($)
    }

    return ran
  })

  on('turn.complete', async ($, e, next) => {
    const ran = await next(e)
    await refresh($)

    return ran
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const view = await read($, plan)
    if (e.props.hasSurvey || view === null || (await read($, hidden))) {
      return next(e)
    }
    const { Box, Text } = $.ui.resolve(e)
    const done = view.tasks.filter(t => t.done).length
    const total = view.tasks.length
    const cells = 10
    const filled = Math.round((cells * done) / total)
    const bar = '▰'.repeat(filled) + '▱'.repeat(cells - filled)
    const current = view.tasks.findIndex(t => !t.done)
    const room = Math.max(1, Math.min(7, e.props.maxRows - 4))
    const start = Math.max(0, Math.min(current < 0 ? total - room : current - 1, total - room))
    const shown = view.tasks.slice(start, start + room)

    return (
      <Box flexDirection="column" borderStyle="round" borderColor={ACCENT} paddingX={1}>
        <Text color={ACCENT} bold>
          ⚓ plan · {view.name}  {bar} {done}/{total}
        </Text>
        {shown.map((task, i) => {
          const index = start + i
          if (task.done) {
            return <Text dimColor>✔ {task.title}</Text>
          }
          if (index === current) {
            return (
              <Text bold>
                ▸ {task.title}
                {e.props.isWorking ? '  · đang làm' : ''}
              </Text>
            )
          }

          return <Text dimColor>○ {task.title}</Text>
        })}
      </Box>
    )
  })
}
