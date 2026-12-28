import { ActionButton } from "@react-spectrum/s2/ActionButton"
import { Badge } from "@react-spectrum/s2/Badge"
import { Button } from "@react-spectrum/s2/Button"
import { Picker, PickerItem } from "@react-spectrum/s2/Picker"
import { ProgressBar } from "@react-spectrum/s2/ProgressBar"
import { SearchField } from "@react-spectrum/s2/SearchField"
import { ToggleButton } from "@react-spectrum/s2/ToggleButton"
import { Check, CirclePlay, FileText, Library, Mic, Pause, Play, Plus, RefreshCw,
  Scissors, Settings2, SlidersHorizontal, Sparkles, Star, Upload, X } from "lucide-react"
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react"
import type { Project, Job } from "./api"
import { IconAction } from "./Shell"
import "./casting.css"

type Voice = {
  id: string; name: string; script: string; at: number; available: boolean
  meta: { peaks: number[]; seconds: number; rate: number; rms: number; job?: number
    option?: string; prompt?: string; seed?: number; heard?: string; reason?: string }
}
type Book = Omit<Project, "voices"> & {
  voices: Voice[]
  speakerColors: Record<string, string>
  auditionLines: Record<string, { text: string; chapter: number }[]>
  assets: { id: string; kind: string; meta: { voice?: string; text?: string; reason?: string; heard?: string } }[]
}
export type CastingProps = {
  book: Book
  jobs: (Job & { opts: { name?: string } })[]
  initialRole?: string
  canReuse: boolean
  initialVoice?: string
  run: (action: string, role: string, voice?: string) => void
  design: (opts: { name: string; prompt: string; text: string; count: number }) => Promise<number>
  saveReference: (data: FormData) => Promise<string | undefined>
  fail: (error: unknown) => void
}

const samples = [
  "The rain had stopped. Beyond the harbor, a single light was moving slowly across the water.",
  "Wait. Did you hear that? I thought we were the only ones left in the building.",
  "We made it! I told you this old ship had one more flight in her.",
]
const presets = {
  Narrator: "Warm, resonant storyteller with clear consonants, easy pacing and subtle shifts of emotion.",
  Adventurer: "Bright, youthful voice with a quick conversational rhythm, curious and quietly confident.",
  Mentor: "Mature, steady voice in a lower register. Calm authority, with gentle warmth and thoughtful pauses.",
  Commander: "Firm, focused voice with crisp diction, restrained intensity and short, deliberate pauses.",
}
const defaults = { prompt: "", delivery: "Natural", count: 3, clone: false, transcript: "" }
type Draft = typeof defaults & { text?: string; file?: File; selected?: string; job?: number; name?: string }
const display = (role: string) => role.replaceAll("_", " ").replace(/\b[a-z]/g, c => c.toUpperCase())
function initials(name: string) {
  const words = name.trim().split(/[\s_]+/)
  return (words.length > 1 ? words[0][0] + words.at(-1)![0] : name.slice(0, 2)).toUpperCase()
}
const voiceName = (v: Voice) => display(v.name) + (v.meta.option ? " · Take " + v.meta.option : "")
const tint = (color: string) => ({ "--speaker": color } as CSSProperties)

function Avatar({ name }: { name: string }) {
  return <span className="cast-avatar" aria-hidden="true">{initials(name)}</span>
}

function TextBox({ label, value, update, limit, children, fail, source }: {
  label: string; value: string; update: (s: string) => void; limit: number
  children?: ReactNode; fail: CastingProps["fail"]; source?: string
}) {
  const input = useRef<HTMLInputElement>(null)
  async function read(file?: File) {
    if (!file) return
    try {
      if (!/\.txt$/i.test(file.name) || file.size > limit * 4) throw Error("Choose a short TXT file.")
      const text = (await file.text()).trim()
      if (text.length > limit) throw Error(`Use up to ${limit} characters.`)
      update(text)
    } catch (error) { fail(error) }
  }
  return <div onDragOver={e => e.preventDefault()} onDrop={e => {
    if (e.dataTransfer.files.length) { e.preventDefault(); void read(e.dataTransfer.files[0]) }
  }}>
    <div className="cast-row">
      <strong className="cast-grow">{label}</strong>{children}
      <IconAction label={`Load TXT for ${label}`} onPress={() => input.current?.click()}><FileText /></IconAction>
      <input type="file" hidden ref={input} accept=".txt" onChange={e => {
        void read(e.target.files?.[0]); e.target.value = ""
      }} />
    </div>
    <div className="cast-text">
      <textarea aria-label={label} value={value} onChange={e => update(e.target.value)} maxLength={limit}
        placeholder={label === "Voice description" ? "Describe tone, accent and delivery, or choose a preset." : "Type or drop a TXT file"} />
      <small>{source && source + " · "}Drop TXT here</small><small>{value.length} / {limit}</small>
    </div>
  </div>
}

function Reference({ draft, change, fail }: {
  draft: Draft; change: (patch: Partial<Draft>) => void; fail: CastingProps["fail"]
}) {
  const picker = useRef<HTMLInputElement>(null)
  const [preview, setPreview] = useState("")
  useEffect(() => {
    const url = draft.file && URL.createObjectURL(draft.file)
    setPreview(url || "")
    return () => { if (url) URL.revokeObjectURL(url) }
  }, [draft.file])
  async function load(files: File[]) {
    const audio = files.filter(f => /\.(wav|flac|ogg|mp3|m4a|aac|aiff?|webm)$/i.test(f.name))
    const txt = files.filter(f => /\.txt$/i.test(f.name))
    if (audio.length > 1 || txt.length > 1 || audio.length + txt.length !== files.length)
      return fail(Error("Choose one supported recording and an optional TXT transcript."))
    const patch: Partial<Draft> = {}
    if (audio[0]) {
      if (draft.file && draft.file !== audio[0] && !txt[0] && draft.transcript) {
        if (!window.confirm("Replace the recording and clear its transcript?")) return
        patch.transcript = ""
      }
      patch.file = audio[0]
    }
    if (txt[0]) {
      if (draft.transcript && !window.confirm("Replace the current reference transcript?")) return
      if (txt[0].size > 40000) return fail(Error("Choose a short reference transcript."))
      patch.transcript = (await txt[0].text()).trim()
      if (patch.transcript.length > 10000) return fail(Error("Use up to 10000 characters."))
    }
    change(patch)
  }
  return <>
    <div className="cast-row">
      <strong className="cast-grow">Reference audio</strong>
      {draft.file && <ActionButton isQuiet onPress={() => change({ file: undefined })}>Remove</ActionButton>}
    </div>
    <input ref={picker} hidden type="file" multiple accept=".wav,.flac,.ogg,.mp3,.m4a,.aac,.aif,.aiff,.webm,.txt"
      onChange={e => { load(Array.from(e.target.files || [])).catch(fail); e.target.value = "" }} />
    <button className="cast-drop" onClick={() => picker.current?.click()} onDragOver={e => e.preventDefault()}
      onDrop={e => { e.preventDefault(); load(Array.from(e.dataTransfer.files)).catch(fail) }}>
      <Upload /><b>{draft.file?.name || "Drop audio and transcript here"}</b><small>Browse audio or TXT · 5–15 seconds recommended</small>
    </button>
    {preview && <audio controls src={preview} />}
    <TextBox label="Reference transcript" value={draft.transcript} update={transcript => change({ transcript })} limit={10000} fail={fail} />
  </>
}

function Wave({ peaks, width }: { peaks: number[]; width: number }) {
  const max = Math.max(.001, ...peaks)
  return <svg aria-hidden="true" className="cast-wave" style={{ width: width + "%" }}
    viewBox={`0 0 ${peaks.length * 3} 60`} preserveAspectRatio="none">
    <path stroke="currentColor" strokeWidth="1.8" d={peaks.map((peak, i) => {
      const h = 1 + 27 * peak / max
      return `M${3*i+1} ${30-h}v${2*h}`
    }).join("")} />
  </svg>
}

function Auditions({ book, takes, role, selected, choose, run, fail, speed, setSpeed, favorites, star }: {
  book: Book; takes: Voice[]; role: string; selected?: Voice; choose: (id: string) => void
  run: CastingProps["run"]; fail: CastingProps["fail"]; speed: number; setSpeed: (s: number) => void
  favorites: string[]; star: (id: string) => void
}) {
  const player = useRef<HTMLAudioElement>(null)
  const queue = useRef<Voice[]>([])
  const [playing, setPlaying] = useState("")
  useEffect(() => {
    const audio = player.current!
    return () => audio.pause()
  }, [])
  useEffect(() => { player.current!.playbackRate = speed }, [speed])
  function play(list: Voice[]) {
    const audio = player.current!
    const [v, ...more] = list
    queue.current = more
    if (!v) return
    audio.src = "/media/voice/" + v.id
    audio.playbackRate = speed
    audio.play().catch(error => { if (error.name !== "AbortError") fail(error) })
  }
  const longest = Math.max(...takes.map(v => v.meta.seconds))
  const assigned = book.cast[role] === selected?.id
  const meta = selected?.meta
  return <div className="cast-auditions">
    <audio ref={player} onPlay={e => setPlaying(e.currentTarget.src.split("/").pop()!)}
      onPause={() => setPlaying("")} onEnded={() => play(queue.current)} />
    <div className="cast-row cast-track-head">
      <h2 className="cast-grow">Auditions</h2>
      <ActionButton isQuiet aria-label="Change playback speed"
        onPress={() => setSpeed(speed === 1.5 ? .75 : speed + .25)}>{speed}×</ActionButton>
      <ActionButton isQuiet isDisabled={!takes.length} onPress={() => playing ? player.current?.pause() : play(takes)}>
        {playing ? <Pause /> : <CirclePlay />}{playing ? "Stop" : "Play all"}
      </ActionButton>
    </div>
    {!takes.length && <p className="cast-empty">Generate takes, import a recording or choose a voice from the library.</p>}
    {takes.map((v, i) => {
      const label = v.meta.option ? "Take " + v.meta.option : display(v.name)
      const favorite = favorites.includes(v.id)
      return <div key={v.id} className="cast-track" data-selected={selected?.id === v.id}
        style={tint(["#78b8ff", "#cd9bff", "#78dec4", "#ffbb75", "#f998ba"][i%5])}>
        <IconAction label={(playing === v.id ? "Pause " : "Play ") + label} onPress={() => {
          choose(v.id)
          if (playing === v.id) player.current?.pause()
          else play([v])
        }}>{playing === v.id ? <Pause /> : <Play />}</IconAction>
        <button className="cast-select" aria-pressed={selected?.id === v.id} onClick={() => choose(v.id)}>
          <span><b>{label}</b><small>{v.meta.seconds.toFixed(1)} s</small></span>
          <span><Wave peaks={v.meta.peaks} width={100*v.meta.seconds/longest} /></span>
        </button>
        <IconAction label={(favorite ? "Unfavorite " : "Favorite ") + label} onPress={() => star(v.id)}>
          <Star className={favorite ? "cast-star" : ""} />
        </IconAction>
      </div>
    })}
    {selected && meta && <>
      <div className="cast-row cast-assign">
        <a className="cast-save" href={`/api/voices/${selected.id}/export`} title="Download recording and transcript as ZIP">Save voice</a>
        <Button variant="accent" isDisabled={assigned} onPress={() => run("assign", role, selected.id)}>
          {assigned ? "Assigned" : meta.option ? "Assign take " + meta.option : "Assign voice"}
        </Button>
      </div>
      {meta.reason && <p className="cast-warning">{meta.reason}</p>}
      <details key={selected.id} className="cast-details">
        <summary>Reference details · {voiceName(selected)}</summary>
        <p>{selected.script}</p>
        <small>{meta.rate/1000} kHz mono · {meta.rms} dBFS RMS · {new Date(selected.at * 1000).toLocaleString()}</small>
        {meta.prompt && <p>{meta.prompt} · Seed {meta.seed}</p>}
        {meta.heard && <p>Whisper · {meta.heard}</p>}
        <div className="cast-row">
          <ActionButton onPress={() => run("clone", role, selected.id)}><Mic />Test clone</ActionButton>
          <ActionButton onPress={() => run("trim", role, selected.id)}><Scissors />Trim or correct transcript</ActionButton>
        </div>
        {book.assets.filter(a => a.kind === "clone" && a.meta.voice === selected.id).map(a =>
          <div key={a.id}><p>Clone test · {a.meta.text}</p><audio controls preload="none" src={"/media/asset/" + a.id} />
            <small>{a.meta.reason || "Passed"} · {a.meta.heard}</small></div>)}
      </details>
    </>}
  </div>
}

function VoiceLibrary({ voices, choose, close, favorites, fail }: {
  voices: Voice[]; choose: (id: string) => void; close: () => void; favorites: string[]; fail: CastingProps["fail"]
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [query, setQuery] = useState("")
  const [stars, setStars] = useState(false)
  const [comparison, setComparison] = useState<string[]>([])
  const players = useRef(new Map<string, HTMLAudioElement>())
  const queue = useRef<string[]>([])
  useEffect(() => {
    const element = dialog.current!
    element.showModal()
    return () => {
      element.querySelectorAll("audio").forEach(a => a.pause())
      element.close()
    }
  }, [])
  function play(ids: string[]) {
    queue.current = ids.slice(1)
    const audio = players.current.get(ids[0])
    if (audio) { audio.currentTime = 0; audio.play().catch(fail) }
  }
  const visible = new Set(voices.filter(v => (!stars || favorites.includes(v.id)) &&
    voiceName(v).toLowerCase().includes(query.toLowerCase())))
  return <dialog ref={dialog} aria-label="Voice library" className="cast-library" onCancel={close}>
    <div className="cast-row">
      <h2 className="cast-grow">Voice library</h2>
      <IconAction label="Close library" onPress={close}><X /></IconAction>
    </div>
    <div className="cast-row">
      <SearchField placeholder="Search voices" aria-label="Search voices" value={query} onChange={setQuery} />
      <ToggleButton isSelected={stars} onChange={setStars}><Star />Favorites</ToggleButton>
      <ActionButton isDisabled={!comparison.length} onPress={() => play(comparison)}><CirclePlay />Play selected</ActionButton>
    </div>
    <div className="cast-results">
      {!visible.size && <p>{voices.length ? "No matching voices." : "Your saved voices will appear here."}</p>}
      {voices.map(v => <div key={v.id} hidden={!visible.has(v)}>
        <div className="cast-row">
          <strong className="cast-grow">{voiceName(v)}</strong>
          <small>{new Date(v.at * 1000).toLocaleString()} · {v.meta.seconds.toFixed(1)} s</small>
          {v.available ? <ActionButton onPress={() => choose(v.id)}>Audition</ActionButton> : <Badge variant="neutral">Unavailable</Badge>}
        </div>
        {v.available && <div className="cast-row">
          <audio controls preload="none" src={"/media/voice/" + v.id} onEnded={() => play(queue.current)}
            ref={audio => { if (audio) players.current.set(v.id, audio); else players.current.delete(v.id) }} />
          <label><input type="checkbox" checked={comparison.includes(v.id)} aria-label={"Compare " + voiceName(v)}
            onChange={e => setComparison(e.target.checked ? [...comparison, v.id] : comparison.filter(id => id !== v.id))} /> Compare</label>
        </div>}
      </div>)}
    </div>
  </dialog>
}

export function Casting({ book, initialRole, initialVoice, canReuse, jobs, run, design, saveReference, fail }: CastingProps) {
  const [role, setRole] = useState(book.roles.find(r => r === initialRole) || book.roles[0])
  const [drafts, setDrafts] = useState<Record<string, Draft>>({})
  const [filter, setFilter] = useState("All")
  const [query, setQuery] = useState("")
  const [library, setLibrary] = useState(false)
  const [settings, setSettings] = useState(false)
  const [showPresets, setShowPresets] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [busy, setBusy] = useState(false)
  const [favorites, setFavorites] = useState<string[]>(() => {
    try { return JSON.parse(localStorage.getItem("voiceFavorites") || "[]") }
    catch { return [] }
  })
  const draft: Draft = Object.hasOwn(drafts, role) ? drafts[role] : defaults
  // Derive the initial line without writing over a typed, dropped or cleared draft.
  const lines = Object.hasOwn(book.auditionLines, role) ? book.auditionLines[role] : []
  const options = lines.length ? lines.map(line => line.text) : samples
  const audition = draft.text ?? options[0]
  const index = options.indexOf(audition)
  const source = lines[index] ? "Chapter " + lines[index].chapter : index >= 0 ? "Sample" : undefined
  function change(patch: Partial<Draft>, target = role) {
    setDrafts(all => ({ ...all, [target]: { ...defaults, ...all[target], ...patch } }))
  }
  // An existing editor modal can return a new role or a trimmed reference.
  useEffect(() => {
    if (initialRole && book.roles.includes(initialRole)) {
      setRole(initialRole)
      if (initialVoice) change({ selected: initialVoice }, initialRole)
    }
  }, [initialRole, initialVoice, book.rev])

  const available = book.voices.filter(v => v.available)
  const byId = new Map(available.map(v => [v.id, v]))
  const hasVoice = (r: string) => byId.has(book.cast[r])
  const assigned = book.roles.filter(hasVoice).length
  const current = byId.get(book.cast[role])
  const matches = book.roles.filter(r => display(r).toLowerCase().includes(query.replaceAll("_", " ").trim().toLowerCase()) &&
    (filter === "All" || hasVoice(r) === (filter === "Assigned")))
  const job = jobs.find(j => j.kind === "design" && (draft.job ? j.id === draft.job : j.opts.name === (draft.name?.trim() || role)))
  const generating = job && ["queued", "running", "pausing", "stopping"].includes(job.state)
  const owned = available.filter(v => v.name === role)
  const selected = byId.get(draft.selected || "") || (draft.job && available.find(v => v.meta.job === draft.job)) || current || owned[0]
  // Keep rows in place during playback, including when a library reference
  // belongs to a different role or is older than the newest five recordings.
  const recordings = owned.filter(v => !v.meta.job).slice(0, 5)
  if (selected && !selected.meta.job && !recordings.includes(selected)) recordings.unshift(selected)
  const takes = selected?.meta.job
    ? available.filter(v => v.meta.job === selected.meta.job).sort((a, b) => (a.meta.option || "").localeCompare(b.meta.option || ""))
    : recordings
  function choose(id: string) { change({ selected: id }); setLibrary(false) }
  function star(id: string) {
    const next = favorites.includes(id) ? favorites.filter(x => x !== id) : [...favorites, id]
    setFavorites(next)
    localStorage.setItem("voiceFavorites", JSON.stringify(next))
  }
  const name = draft.name?.trim() || role
  const prompt = draft.prompt.trim() + (draft.delivery === "Natural" ? "" : `\n${draft.delivery} delivery.`)
  async function submit() {
    setBusy(true)
    try {
      if (draft.clone) {
        if (!draft.file) return
        const data = new FormData()
        data.set("file", draft.file)
        data.set("name", name)
        data.set("script", draft.transcript)
        const id = await saveReference(data)
        if (id) change({ selected: id, file: undefined, transcript: "" })
      } else {
        const job = await design({ name, prompt, text: audition.trim(), count: draft.count })
        change({ job, selected: undefined })
      }
    } catch (error) { fail(error) }
    finally { setBusy(false) }
  }
  return <div className="casting">
    <section className="cast-room">
      <div className="cast-tools">
        <div className="cast-row cast-head">
          <span className="cast-book" aria-hidden="true">{initials(book.title)}</span>
          <div className="cast-grow"><h1>{book.title}</h1><small>{book.chapters.length} chapters</small></div>
          <ActionButton onPress={() => setLibrary(true)}><Library />Voice library</ActionButton>
        </div>
        <div className="cast-row cast-meter">
          <h2>Characters</h2>
          <IconAction label="New role" onPress={() => run("addRole", role)}><Plus /></IconAction>
          {canReuse && <ActionButton isQuiet onPress={() => run("reuseCast", role)}>Reuse previous cast</ActionButton>}
          <div className="cast-grow" />
          <small>{assigned} of {book.roles.length} assigned</small>
          <ProgressBar size="S" aria-label="Characters assigned" value={assigned} maxValue={book.roles.length || 1} valueLabel="" />
        </div>
        <div className="cast-row cast-find">
          <SearchField value={query} onChange={setQuery} aria-label="Search characters" placeholder="Search characters" />
          <div className="cast-row" role="group" aria-label="Filter characters">
            {["All", "Unassigned", "Assigned"].map(f =>
              <ToggleButton key={f} isQuiet={filter !== f} isEmphasized isSelected={filter === f} onPress={() => setFilter(f)}>{f}</ToggleButton>)}
          </div>
        </div>
      </div>
      <div className="cast-grid">
        {matches.map(r => <button key={r} className="cast-card" aria-pressed={r === role}
          style={tint(book.speakerColors[r])} onClick={() => { setRole(r); setSettings(false); setShowPresets(false) }}>
          <span className="cast-art"><Avatar name={r} />
            {hasVoice(r) && <Check aria-label="Assigned" />}</span>
          <b>{display(r)}</b>
        </button>)}
      </div>
      {!matches.length && <p>{book.roles.length ? "No matching characters." : "Add a role to begin casting."}</p>}
    </section>
    {role && <section className="cast-editor" key={role}>
      <div className="cast-row cast-head" style={tint(book.speakerColors[role])}>
        <Avatar name={role} />
        <div className="cast-grow">
          <h1>{display(role)}</h1>
          <div className="cast-row">
            <Badge size="S" variant={current ? "positive" : "neutral"}>{current ? "Assigned" : book.cast[role] ? "Unavailable" : "Unassigned"}</Badge>
            {current && <small>{voiceName(current)}</small>}
          </div>
        </div>
        <IconAction label="Preview settings" onPress={() => setSettings(!settings)}><Settings2 /></IconAction>
      </div>
      <div className="cast-form">
        {settings && <div className="cast-row">
          <label className="cast-grow">Voice name<input value={draft.name ?? role} maxLength={90} onChange={e => change({ name: e.target.value })} /></label>
          <ActionButton onPress={() => run("reference", role)}>Import with trim</ActionButton>
        </div>}
        <div className="cast-row cast-modes">
          <ToggleButton isSelected={!draft.clone} isEmphasized onPress={() => change({ clone: false })}><Sparkles />Design voice</ToggleButton>
          <ToggleButton isSelected={draft.clone} isEmphasized onPress={() => change({ clone: true })}><Mic />Clone voice</ToggleButton>
        </div>
        {draft.clone ? <>
          <Reference draft={draft} change={change} fail={fail} />
          <Button size="L" variant="accent" isDisabled={busy || !draft.file || !draft.transcript.trim()} onPress={submit}>
            {busy ? "Saving…" : "Save reference"}
          </Button>
        </> : <>
          <TextBox label="Voice description" value={draft.prompt} update={prompt => change({ prompt })} limit={4000} fail={fail}>
            <ActionButton isQuiet onPress={() => setShowPresets(!showPresets)}><SlidersHorizontal />Presets</ActionButton>
          </TextBox>
          {showPresets && <div className="cast-row cast-presets">
            {Object.entries(presets).map(([label, prompt]) => <ActionButton key={label} onPress={() => {
              change({ prompt }); setShowPresets(false)
            }}>{label}</ActionButton>)}
          </div>}
          <TextBox label="Audition text" value={audition} source={source} update={text => change({ text })} limit={2500} fail={fail}>
            {(options.length > 1 || index < 0) && <ActionButton isQuiet onPress={() => change({ text: options[(index+1)%options.length] })}>
              <RefreshCw />{index < 0 && lines.length ? "Use script" : "Try another"}
            </ActionButton>}
          </TextBox>
          <div className="cast-params">
            <Picker label="Delivery" value={draft.delivery} onChange={key => change({ delivery: String(key) })}>
              {["Natural", "Measured", "Expressive"].map(d => <PickerItem key={d} id={d}>{d}</PickerItem>)}
            </Picker>
            <Picker label="Variations" value={draft.count} onChange={key => change({ count: Number(key) })}>
              {[3,4,5].map(n => <PickerItem key={n} id={n}>{n} takes</PickerItem>)}
            </Picker>
          </div>
          {prompt.length > 4000 && <small>Shorten the description to leave room for the delivery direction.</small>}
          <Button variant="accent" size="L" isDisabled={busy || generating || !draft.prompt.trim() || prompt.length > 4000 || !audition.trim()}
            onPress={submit}>{generating || busy ? "Generating…" : `Generate ${draft.count} takes`}</Button>
          {job && job.state !== "complete" && <small role="status">Job #{job.id} · {job.state} · {job.error || job.stats.phase}</small>}
        </>}
      </div>
      <Auditions {...{ book, takes, role, selected, choose, run, fail, speed, setSpeed, favorites, star }} />
    </section>}
    {library && <VoiceLibrary voices={book.voices} choose={choose} close={() => setLibrary(false)} favorites={favorites} fail={fail} />}
  </div>
}
