import { ActionButton } from "@react-spectrum/s2/ActionButton"
import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ListMusic, Pause, Play, Square, Terminal } from "lucide-react"
import { actions, active, api, type Action, type Job } from "./api"
import { ErrorNotice, Loading, libraryUrl, projectUrl } from "./common"

const kinds: Record<string, string> = {
  render: "Generate speech", assemble: "Assemble chapters", partial: "Build playback", scan: "Scan recordings",
  headings: "Chapter announcements", benchmark: "Benchmark", master: "Master export", preview: "Mix preview", design: "Voice design", clone: "Test clone",
}
const controls = { pause: Pause, resume: Play, cancel: Square }

export function JobCard({ job }: { job: Job }) {
  const [showLog, setShowLog] = useState(false)
  const client = useQueryClient()
  const live = active(job.state)
  const log = useQuery({
    queryKey: ["log", job.id, job.state], queryFn: () => api.log(job.id),
    enabled: showLog, refetchInterval: live ? 3000 : false,
  })
  const control = useMutation({
    mutationFn: (action: Action) => api.control(job.id, action),
    onSettled: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  })
  const stats = job.stats
  const chapter = stats.chapter || (job.opts.chapters.length === 1 && job.opts.chapters[0])
  return <article className="panel stack">
    <div className="between wrap">
      <a href={projectUrl(job.p)}><h3>{job.title}</h3></a>
      <span className={"badge " + job.state}>{job.state}</span>
    </div>
    <div className="between wrap">
      <strong>#{job.id} · {kinds[job.kind] || job.kind}{chapter && " · Chapter " + chapter}</strong>
      <small>{new Date(job.created * 1000).toLocaleString()}</small>
    </div>
    {live && stats.phase && <p>{stats.phase}</p>}
    {!!stats.total && <div>
      <small>{stats.done || 0} / {stats.total} processed</small>
      <progress max={stats.total} value={stats.done || 0} aria-label="Job progress" />
    </div>}
    {job.error && <p className="notice error">{job.error}</p>}
    <ErrorNotice error={control.error} />
    <div className="row wrap">
      {actions(job.state).map(action => {
        const Icon = controls[action]
        return <ActionButton key={action} isDisabled={control.isPending} onPress={() => {
          if (action !== "cancel" || window.confirm("Cancel job #" + job.id + "? Completed takes will be kept.")) control.mutate(action)
        }}><Icon />{action[0].toUpperCase() + action.slice(1)}</ActionButton>
      })}
      <ActionButton onPress={() => setShowLog(!showLog)} aria-expanded={showLog}><Terminal />{showLog ? "Hide log" : "View log"}</ActionButton>
    </div>
    {showLog && (log.isPending ? <Loading /> : log.error ? <ErrorNotice error={log.error} /> : <pre>{log.data || "No output yet."}</pre>)}
  </article>
}

export function Jobs({ jobs }: { jobs: Job[] }) {
  const [limit, setLimit] = useState(20)
  const current = jobs.filter(j => active(j.state)).sort((a, b) => a.id - b.id)
  const history = jobs.filter(j => !active(j.state))
  return <>
    <h1>Job queue</h1>
    {current.length ? <>
      <p>One job runs at a time. Pausing and cancelling take effect between steps.</p>
      {current.map(job => <JobCard job={job} key={job.id} />)}
    </> : <div className="panel row"><ListMusic />No active jobs. <a className="textlink" href={libraryUrl}>Open library</a></div>}
    {!!history.length && <>
      <h2>History</h2>
      {history.slice(0, limit).map(job => <JobCard key={job.id} job={job} />)}
      {limit < history.length && <ActionButton onPress={() => setLimit(limit + 20)}>Show older jobs</ActionButton>}
    </>}
  </>
}
