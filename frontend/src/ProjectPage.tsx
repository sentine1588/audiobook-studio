import { useEffect, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ActionButton } from "@react-spectrum/s2/ActionButton"
import { Button } from "@react-spectrum/s2/Button"
import { LinkButton } from "@react-spectrum/s2/LinkButton"
import { Checkbox } from "@react-spectrum/s2/Checkbox"
import { SearchField } from "@react-spectrum/s2/SearchField"
import { AudioLines, BookOpen, Headphones, ListMusic, Settings } from "lucide-react"
import { active, api, batchSizes, disk, editor, summary, unassigned, type Job, type Project } from "./api"
import { ErrorNotice, Loading, settingsUrl } from "./common"
import { Brand, ProjectRail } from "./Shell"
import { JobCard } from "./Jobs"

export function ProjectPage({ id, jobs }: { id: string; jobs: Job[] }) {
  const project = useQuery({ queryKey: ["book", id], queryFn: () => api.project(id) })
  const mine = jobs.filter(j => j.p === id)
  const state = mine.map(j => j.id + j.state).join(",")
  const { refetch } = project
  // Reading chapter status checks audio on disk. Only refresh on job transitions.
  useEffect(() => {
    if (state) refetch()
  }, [state, refetch])
  return <>
    <ErrorNotice error={project.error} />
    {project.isPending && <Loading />}
    {project.isError && <ActionButton onPress={() => refetch()}>Retry</ActionButton>}
    {project.data && <Overview book={project.data} jobs={mine} />}
  </>
}

function Overview({ book, jobs }: { book: Project; jobs: Job[] }) {
  const client = useQueryClient()
  const [selected, setSelected] = useState(() => {
    const value = new URLSearchParams(window.location.search).get("selected")
    return new Set(value === null ? book.chapters.map(ch => ch.n) : value.split(",").map(Number))
  })
  const [search, setSearch] = useState("")
  const [jobId, setJobId] = useState<number>()
  const [override, setOverride] = useState<number>()
  const preferences = useQuery({ queryKey: ["preferences"], queryFn: api.preferences })
  const chapters = book.chapters.filter(ch => selected.has(ch.n))
  const numbers = chapters.map(ch => ch.n)
  const tool = (view: string, chapter = numbers[0]) => editor(book.id, view, chapter, numbers)
  const chosen = summary(chapters)
  const count = summary(book.chapters)
  const missing = unassigned(chapters)
  const remaining = chosen.total - chosen.done
  const all = chapters.length === book.chapters.length
  const sdpa = book.attention === "sdpa"
  const batch = sdpa ? override ?? preferences.data?.batch ?? 8 : 1
  const assigned = book.roles.filter(role => book.voices.some(v => v.id === book.cast[role] && v.available)).length
  const running = jobs.find(j => active(j.state))
  const job = running ?? jobs.find(j => j.id === jobId)
  const queue = useMutation({
    mutationFn: (kind: "render" | "benchmark" | "assemble") => api.enqueue(book.id, { kind, chapters: numbers, batch }),
    onSuccess: result => {
      setJobId(result.id)
      return client.invalidateQueries({ queryKey: ["jobs"] })
    },
  })
  const disabled = !chapters.length || !!running || queue.isPending
  const ready = !!chosen.total && !remaining && !chosen.bad && !chosen.inferred
  const visible = book.chapters.filter(ch => ("chapter " + ch.n + " " + ch.name).toLowerCase().includes(search.trim().toLowerCase()))
  function select(next: Set<number>) {
    setSelected(next)
    const url = new URL(window.location.href)
    url.searchParams.set("selected", book.chapters.filter(ch => next.has(ch.n)).map(ch => ch.n).join(","))
    window.history.replaceState(null, "", url)
  }
  function toggle(n: number) {
    const next = new Set(selected)
    if (!next.delete(n)) next.add(n)
    select(next)
  }
  return <>
    <div className="rail">
      <Brand />
      <div className="rail-scroll"><ProjectRail view="overview" title={book.title} href={tool} /></div>
      <div className="rail-nav rail-bottom"><a href={settingsUrl}><Settings />Workspace settings</a></div>
    </div>
    <div className="row heading">
      {book.cover ? <img alt="" className="cover" src={"/media/asset/" + book.cover} /> : <span className="cover"><BookOpen /></span>}
      <div>
        <h1>{book.title}</h1>
        <p>{book.author && book.author + " · "}Revision {book.rev} · {count.done} of {count.total} clips verified · {assigned} of {book.roles.length} voices assigned</p>
      </div>
    </div>
    {!!book.skipped?.length && <p className="notice">{book.skipped.length} EPUB entries had no readable text. Check the manuscript before generation.</p>}
    <div className="production">
      <section id="chapters" className="chapters panel">
        <div className="between wrap">
          <h2>Chapters <span className="muted">· {chapters.length} selected</span></h2>
          <SearchField aria-label="Search chapters" placeholder="Search chapters" value={search} onChange={setSearch} />
        </div>
        <div className="row wrap selection-tools">
          <ActionButton onPress={() => select(new Set(all ? [] : book.chapters.map(ch => ch.n)))}>{all ? "Clear selection" : "Select all"}</ActionButton>
          <ActionButton onPress={() => select(new Set(book.chapters.filter(ch => ch.done < ch.total).map(ch => ch.n)))}>Select incomplete</ActionButton>
          <ActionButton onPress={() => select(new Set(book.chapters.filter(ch => ch.bad || ch.inferred).map(ch => ch.n)))}>Select for review</ActionButton>
        </div>
        {visible.map(ch => <div key={ch.n} className={"chapter" + (selected.has(ch.n) ? " selected" : "")}>
          <Checkbox isSelected={selected.has(ch.n)} isEmphasized onChange={() => toggle(ch.n)} aria-label={"Select chapter " + ch.n} />
          <div>
            <a href={tool("script", ch.n)} aria-label={"Edit chapter " + ch.n}>Chapter {ch.n}</a>
            {ch.name && <small>{ch.name}</small>}
          </div>
          <div>
            <small>{ch.done} / {ch.total} verified</small>
            <progress aria-label={"Chapter " + ch.n} max={ch.total} value={ch.done} />
          </div>
          <div>
            {!!ch.inferred && <a href={tool("script", ch.n)} className="amber">{ch.inferred} speaker checks</a>}
            {!!ch.bad && <a href={tool("review", ch.n)} className="amber">{ch.bad} need review</a>}
            {!ch.inferred && !ch.bad && (ch.total === ch.done ? <small className="green">Ready</small> : <small>{ch.done ? "In progress" : "Not started"}</small>)}
          </div>
          <a className="row textlink" href={tool("review", ch.n)} aria-label={"Review chapter " + ch.n}><Headphones />Review</a>
        </div>)}
        {!visible.length && <p className="notice">No chapters match this search.</p>}
      </section>
      <div className="inspector stack">
        <section className="panel stack">
          <h2>Selection</h2>
          <p>{chapters.length} of {book.chapters.length} chapters · {remaining} missing clips</p>
          <progress aria-label="Verified clips in selection" max={chosen.total || 1} value={chosen.done} />
          {!chapters.length ? <p role="status">Select a chapter to begin.</p>
            : missing.length ? <div className="stack">
              <p>Assign a voice to {missing.slice(0, 3).join(", ")}{missing.length > 3 && " and " + (missing.length - 3) + " more"}.</p>
              <LinkButton variant="accent" href={tool("voices")}>Assign voices</LinkButton>
            </div>
            : remaining > 0 && <Button variant="accent" isDisabled={disabled} onPress={() => queue.mutate("render")}>
              <AudioLines />Generate missing
            </Button>}
          {chosen.estimated > 0 && <small>Estimated new audio · {disk(chosen.estimated)}</small>}
          {!!chosen.inferred && <a className="textlink" href={tool("script", chapters.find(c => c.inferred)?.n)}>Check speaker assignments ({chosen.inferred})</a>}
          {!!chosen.bad && <a className="textlink" href={tool("review", chapters.find(c => c.bad)?.n)}>Review flagged clips ({chosen.bad})</a>}
          {ready && <>
            <LinkButton variant="accent" href={tool("master")}>Export settings</LinkButton>
            <ActionButton isDisabled={disabled} onPress={() => queue.mutate("assemble")}><ListMusic />Assemble</ActionButton>
          </>}
          <details>
            <summary>Generation settings</summary>
            <div className="stack">
              <label className="between">Batch size
                <select disabled={!sdpa} value={batch} onChange={e => setOverride(Number(e.target.value))}>
                  {batchSizes.map(value => <option key={value} value={value}>{value || "Auto"}</option>)}
                </select>
              </label>
              {sdpa && <ActionButton isDisabled={disabled || !!missing.length} onPress={() => queue.mutate("benchmark")}>Benchmark</ActionButton>}
            </div>
          </details>
          <ErrorNotice error={queue.error} />
        </section>
        {job && <JobCard job={job} />}
      </div>
    </div>
  </>
}
