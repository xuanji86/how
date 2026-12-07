// Synthetic stand-in for the self-test fixture; not real application code.
import { beforeUpdate, afterUpdate } from "./editing"
import { renderIncremental, renderResult } from "../render/incremental"
import { splitBlocks, alignSegments, planPatch, shiftLines } from "./dom-patch"

interface Segment { key: string; html: string }
interface State { options: string; keys: string[] }
let state: State | null = null

export function update(markdown: string, optionsJSON: string) {
  const deferred = beforeUpdate()
  if (deferred) return deferred
  const result = state ? renderIncremental(markdown) : renderResult(markdown)
  const segments = result.segments ?? alignSegments(splitBlocks(result.html))
  let mode: string
  if (segments === null) {
    replaceAll(result.html, null)
    mode = "full-unsplit"
  } else if (state && state.options === optionsJSON) {
    try {
      patch(segments)
      mode = "patch"
    } catch {
      replaceAll(result.html, segments)
      mode = "full"
    }
  } else {
    replaceAll(result.html, segments)
    state = { options: optionsJSON, keys: segments.map((s: Segment) => s.key) }
    mode = "full"
  }
  afterUpdate()
  return { mode }
}

function patch(segments: Segment[]): void {
  const plan = planPatch(state, segments)
  shiftLines(plan)
}

function replaceAll(html: string, segments: Segment[] | null): void {
  document.getElementById("doc")!.innerHTML = html
}
