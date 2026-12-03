export type PlanTask = { title: string; done: boolean }
export type PlanView = { name: string; status: string; tasks: PlanTask[] }
export type PanelMode = 'compact' | 'full' | 'hidden'

declare module 'claude-code' {
  interface PluginState {
    'keel-panel': { plan: Shaped<PlanView | null>; mode: Shaped<PanelMode>; slash: boolean }
  }
}
