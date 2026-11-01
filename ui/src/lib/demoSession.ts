// This state is deliberately memory-only. Cloudflare Access supplies the identity.
let demoMode = false
let invalidated = false
const listeners = new Set<() => void>()

export function setDemoMode(enabled: boolean) {
  demoMode = enabled
  invalidated = false
}
export const isDemoMode = () => demoMode
export const isDemoSessionValid = () => !invalidated
export function invalidateDemoSession() {
  if (!demoMode || invalidated) return
  invalidated = true
  listeners.forEach(listener => listener())
}
export function onDemoSessionInvalidated(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}
