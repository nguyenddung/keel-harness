import { expect, test } from 'claude-code/testing'

const PLAN = `# UI

Status: in-progress

## Done when
- [ ] status line in blocks

## Tasks
### T1 — theme tokens
- [x] done
### T2 — status line
- [ ] done
### T3 — banner
- [ ] done
`

const BAND = {
  plugin: 'keel-panel',
  component: 'AbovePrompt',
  props: {
    hasSurvey: false,
    isCollapsed: false,
    isWorking: false,
    maxRows: 20,
    bodyColumns: 80,
    scroll: { offset: 0, bodyRows: 20 },
    view: {},
  },
} as const

function engine(on: any, plans: Record<string, string>) {
  on('command.register', () => ({ value: { command: 'keel-panel' } }))
  on('session.start', (_: unknown, e: any) => ({ cwd: e.cwd }))
  on('session.root', () => ({ value: '/repo' }))
  on('fs.exists', () => ({ value: true }))
  on('fs.list', () => ({
    value: Object.keys(plans).map(name => ({ name, kind: 'dir', size: 0, mtimeMs: 0, isLink: false })),
  }))
  on('fs.read', (_: unknown, e: any) => {
    const name = Object.keys(plans).find(n => String(e.path ?? e).includes(`/${n}/`))
    return name ? { value: plans[name] } : { error: 'ENOENT' }
  })
  on('prompt.autocomplete', () => ({ suggestions: [] }))
  on('ui.render', ($: any, e: any) => {
    const { Text } = $.ui.resolve(e)
    return <Text>engine</Text>
  })
}

async function start($: any) {
  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })
}

// Helpers take `$: any` like start(): the engine fills origin/presentation for a test run.
function panelCommand($: any) {
  return $.command.run({ command: 'keel-panel', args: '' })
}

function complete($: any, text: string) {
  return $.prompt.autocomplete({ text, cursor: text.length, token: text.split(' ').pop(), start: text.lastIndexOf(' ') + 1 })
}

test('compact band: one line with progress and the current task', async ($, on) => {
  engine(on, { '261203-ui': PLAN, '261130-old': PLAN.replace('in-progress', 'done') })
  await start($)

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  const line = await ui.find({ type: 'Text', text: /261203-ui/ })
  expect(line?.text).toContain('1/3')
  expect(line?.text).toContain('▸ T2 — status line')
  expect(await ui.find({ type: 'Text', text: /T3/ })).toBeUndefined()
  await ui.unmount()
})

test('/keel-panel cycles compact → full → hidden → compact', async ($, on) => {
  engine(on, { '261203-ui': PLAN })
  await start($)

  expect((await panelCommand($)).text).toContain('đầy đủ')
  let ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /T1/ }))?.text).toBe('✔ T1 — theme tokens')
  expect((await ui.find({ type: 'Text', text: /T3/ }))?.text).toBe('○ T3 — banner')
  await ui.unmount()

  expect((await panelCommand($)).text).toContain('ẩn')
  ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /engine/ }))?.text).toBe('engine')
  await ui.unmount()

  expect((await panelCommand($)).text).toContain('gọn')
})

test('the band steps aside while a slash command is typed', async ($, on) => {
  engine(on, { '261203-ui': PLAN })
  await start($)

  await complete($, '/ke')
  let ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /engine/ }))?.text).toBe('engine')
  await ui.unmount()

  await complete($, 'sửa lỗi')
  ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /261203-ui/ }))?.text).toContain('▸ T2')
  await ui.unmount()
})

test('no open plan leaves the band to the engine', async ($, on) => {
  engine(on, { '261130-old': PLAN.replace('in-progress', 'done') })
  await start($)

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /engine/ }))?.text).toBe('engine')
  await ui.unmount()
})

test('slash keywords suggest Keel commands, with or without accents', async ($, on) => {
  engine(on, {})
  await start($)

  const texts = async (typed: string) => (await complete($, typed)).suggestions.map((s: any) => s.text)
  expect(await texts('/lỗi')).toContain('/keel:debug')
  expect(await texts('/loi')).toContain('/keel:debug')
  expect(await texts('/chay')).toContain('/keel:test')
  expect(await texts('/pr')).toContain('/keel:ship')
  expect(await texts('/len')).toContain('/keel:plan')
  expect(await texts('/xyzq')).toEqual([])
  expect(await texts('hello')).toEqual([])
  const row = (await complete($, '/bug')).suggestions[0]
  expect(row.label).toBe('/keel:debug')
  expect(row.description).toContain('lỗi')
})

test('Keel commands get a short Vietnamese line in the typeahead', async ($, on) => {
  on('command.describe', (_: unknown, e: any) => ({ description: e.description, isHidden: false }))
  const plan = await $.command.describe({
    command: 'keel:plan', description: 'Write .keel/plans/...', isHidden: false, immediate: false,
    provider: { plugin: 'keel', tier: 'user' },
  })
  expect(plan.description.startsWith('Lên kế hoạch')).toBe(true)
  const other = await $.command.describe({
    command: 'review', description: 'Review a PR', isHidden: false, immediate: false,
    provider: { plugin: 'engine', tier: 'core' },
  })
  expect(other.description).toBe('Review a PR')
})
