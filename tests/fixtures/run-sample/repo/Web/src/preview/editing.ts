// Synthetic stand-in for the self-test fixture; not real application code.
export interface Deferred { deferred: true }

let composing = false
let pendingEdits = 0

export function setComposing(value: boolean): void {
  composing = value
}

export function beforeUpdate(): Deferred | null {
  if (composing || pendingEdits > 0) return { deferred: true }
  return null
}

export function afterUpdate(): void {
  pendingEdits = 0
}
