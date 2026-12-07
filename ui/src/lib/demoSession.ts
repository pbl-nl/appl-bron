// This state is deliberately memory-only. Cloudflare Access supplies the identity.
let demoMode = false
let invalidated = false

export function setDemoMode(enabled: boolean) {
  demoMode = enabled
  invalidated = false
}
export const isDemoMode = () => demoMode
export const isDemoSessionValid = () => !invalidated
export function invalidateDemoSession() {
  if (!demoMode || invalidated) return
  invalidated = true
}
