export type PlanTask = { title: string; done: boolean }
export type PlanView = { name: string; status: string; tasks: PlanTask[] }

declare module 'claude-code' {
  interface PluginState {
    'keel-panel': { plan: Shaped<PlanView | null>; hidden: boolean }
  }
}
