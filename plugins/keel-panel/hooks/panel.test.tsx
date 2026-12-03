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
}

test('the band shows the open plan with the current task', async ($, on) => {
  engine(on, { '261203-ui': PLAN, '261130-old': PLAN.replace('in-progress', 'done') })
  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /plan · 261203-ui/ }))?.text).toContain('1/3')
  expect((await ui.find({ type: 'Text', text: /T1/ }))?.text).toBe('✔ T1 — theme tokens')
  expect((await ui.find({ type: 'Text', text: /T2/ }))?.text).toBe('▸ T2 — status line')
  expect((await ui.find({ type: 'Text', text: /T3/ }))?.text).toBe('○ T3 — banner')
  await ui.unmount()
})

test('no open plan leaves the band to the engine', async ($, on) => {
  engine(on, { '261130-old': PLAN.replace('in-progress', 'done') })
  on('ui.render', ($: any, e: any) => {
    const { Text } = $.ui.resolve(e)
    return <Text>engine</Text>
  })
  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /engine/ }))?.text).toBe('engine')
  await ui.unmount()
})

test('/keel-panel hides and shows the band', async ($, on) => {
  engine(on, { '261203-ui': PLAN })
  on('ui.render', ($: any, e: any) => {
    const { Text } = $.ui.resolve(e)
    return <Text>engine</Text>
  })
  await $.session.start({ cwd: '/repo', surface: 'terminal', isInteractive: true })

  const hiddenRun = await $.command.run({ command: 'keel-panel', args: '' })
  expect(hiddenRun.text).toBe('Đã ẩn bảng plan Keel.')
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /engine/ }))?.text).toBe('engine')
  await ui.unmount()
  expect((await $.command.run({ command: 'keel-panel', args: '' })).text).toBe('Đã hiện bảng plan Keel.')
})
