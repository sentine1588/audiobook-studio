export type LibraryBook = { id: string; title: string; rev: number }
export type Preferences = { theme: "light" | "dark" | ""; batch: number }
export const batchSizes = [1, 2, 4, 8, 0]
export const folders = ["books", "scripts", "voices", "music", "sound_effects", "output"] as const
export type Library = {
  root: string
  books: LibraryBook[]
  trash: (LibraryBook & { at: number })[]
  shelf: { key: string; name: string; file: string }[]
  existing: boolean
  explorer: boolean
}
export type SystemInfo = {
  root: string
  python: string
  cpu: number | null
  free: number
  ram: number | null
  queue_error?: string
  gpu: { name: string; usage: number; used: number; total: number } | null
  tools: Record<string, boolean>
  modules: Record<string, boolean>
}
export type Setup = {
  available: boolean
  state: "idle" | "running" | "failed" | "complete"
  message: string
  runtime: boolean
  models: string
  installed: string[]
  damaged: string[]
  verified: string[]
}
export type Chapter = {
  n: number
  name: string
  total: number
  done: number
  bad: number
  inferred: number
  estimated: number
  unassigned?: string[]
}
export type Project = {
  id: string
  title: string
  author: string
  cover: string
  rev: number
  attention: string
  skipped: unknown[]
  roles: string[]
  cast: Record<string, string>
  voices: { id: string; available: boolean }[]
  chapters: Chapter[]
}
export type JobState =
  | "queued" | "running" | "pausing" | "paused" | "stopping"
  | "cancelled" | "failed" | "interrupted" | "review" | "complete"
export type Job = {
  id: number
  p: string
  title: string
  kind: string
  state: JobState
  created: number
  error: string
  opts: { chapters: number[] }
  stats: { current?: string; phase?: string; chapter?: number; done?: number; total?: number }
}
export type Action = "pause" | "resume" | "cancel"

class ApiError extends Error {
  constructor(readonly status: number, message: string) { super(message) }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}))
    throw new ApiError(response.status, typeof detail === "string" ? detail : detail?.[0]?.msg || "Studio request failed (" + response.status + ")")
  }
  return response.json()
}

let pendingWrites = 0
if (typeof window !== "undefined") {
  window.addEventListener("beforeunload", event => {
    if (pendingWrites) event.preventDefault()
  })
}

function post<T>(url: string, body: object = {}) {
  const headers = new Headers({ "x-studio": "local" })
  if (!(body instanceof FormData)) headers.set("Content-Type", "application/json")
  pendingWrites++
  return request<T>(url, {
    method: "POST", headers,
    body: body instanceof FormData ? body : JSON.stringify(body),
  }).finally(() => { pendingWrites-- })
}

type Imported = { id: string }
export type Backup = { id: string; path: string; bytes: number; count: number; created: number }
export type Backups = { root: string; backups: Backup[] }

export const api = {
  setup: () => request<Setup>("/api/desktop/setup").catch(error => {
    // The legacy development server has no GPU installer.
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }),
  install: (models: boolean) => post<Setup>("/api/desktop/setup", { models }),
  repair: () => post<Setup>("/api/desktop/setup", { models: true, repair: true }),
  library: () => request<Library>("/api/library"),
  backups: () => request<Backups>("/api/backups"),
  backup: () => post<Backup>("/api/backups"),
  restoreBackup: (id: string) => post<{ path: string }>("/api/backups/restore", { id, confirm: true }),
  preferences: () => request<Preferences>("/api/preferences"),
  savePreferences: (change: Partial<Preferences>) => post<Preferences>("/api/preferences", change),
  trash: (id: string) => post("/api/books/" + encodeURIComponent(id) + "/trash"),
  restore: (id: string) => post("/api/books/" + encodeURIComponent(id) + "/restore"),
  project: (id: string) => request<Project>("/api/books/" + encodeURIComponent(id)),
  system: () => request<SystemInfo>("/api/system"),
  jobs: () => request<Job[]>("/api/jobs"),
  log: (id: number) => request<string>("/api/jobs/" + id + "/log"),
  control: (id: number, action: Action) => post("/api/jobs/" + id + "/" + action),
  folder: (name: typeof folders[number]) => post("/api/folders/" + name),
  legacy: () => post<Imported>("/api/existing"),
  shelf: (key: string) => post<Imported>("/api/shelf/" + encodeURIComponent(key)),
  import: (data: FormData) => post<Imported>("/api/import", data),
  enqueue: (id: string, opts: { kind: "render" | "assemble" | "benchmark"; chapters: number[]; batch: number }) =>
    post<{ id: number }>("/api/books/" + encodeURIComponent(id) + "/jobs", opts),
}

export function active(state: JobState) {
  return ["queued", "running", "pausing", "stopping"].includes(state)
}

export function actions(state: JobState): Action[] {
  if (state === "paused") return ["resume", "cancel"]
  if (state === "queued" || state === "running") return ["pause", "cancel"]
  if (state === "pausing") return ["cancel"]
  if (["failed", "interrupted", "review", "cancelled"].includes(state)) return ["resume"]
  return []
}

export function unassigned(chapters: Chapter[]) {
  return [...new Set(chapters.flatMap(ch => ch.unassigned || []))]
}

export function summary(chapters: Chapter[]) {
  return chapters.reduce((total, ch) => ({
    done: total.done + ch.done,
    total: total.total + ch.total,
    bad: total.bad + ch.bad,
    inferred: total.inferred + ch.inferred,
    estimated: total.estimated + ch.estimated,
  }), { done: 0, total: 0, bad: 0, inferred: 0, estimated: 0 })
}

export function editor(id: string, view: string, chapter?: number, selection?: number[]) {
  const params = new URLSearchParams({ book: id, view })
  if (chapter !== undefined) params.set("chapter", String(chapter))
  if (selection) params.set("selected", selection.join(","))
  return "/?" + params
}

export const disk = (bytes: number) => bytes >= 2 ** 30
  ? (bytes / 2 ** 30).toFixed(1) + " GiB"
  : Math.ceil(bytes / 2 ** 20) + " MiB"
