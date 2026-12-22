import { useEffect } from "react"
import { useQuery } from "@tanstack/react-query"
import { Provider } from "@react-spectrum/s2/Provider"
import { ActionButton } from "@react-spectrum/s2/ActionButton"
import { ArrowLeft, BookOpen, Cpu, HardDrive, LibraryBig, ListMusic, Settings } from "lucide-react"
import { active, api, disk } from "./api"
import { Books } from "./Books"
import { ProjectPage } from "./ProjectPage"
import { Jobs } from "./Jobs"
import { SettingsPage } from "./Settings"
import { Brand } from "./Shell"
import { ErrorNotice, Loading, libraryUrl, projectUrl, queueUrl, settingsUrl, systemUrl, trashUrl } from "./common"

const nav = [
  [libraryUrl, "Library", LibraryBig],
  [queueUrl, "Job queue", ListMusic],
  [settingsUrl, "Settings", Settings],
] as const

export function Studio() {
  const query = new URLSearchParams(window.location.search)
  const book = query.get("book")
  const view = query.get("view")
  const library = useQuery({ queryKey: ["library"], queryFn: api.library })
  const preferences = useQuery({ queryKey: ["preferences"], queryFn: api.preferences })
  const light = preferences.data?.theme === "light"
  useEffect(() => { document.documentElement.classList.toggle("light", light) }, [light])
  const system = useQuery({ queryKey: ["system"], queryFn: api.system, refetchInterval: 10_000 })
  const jobs = useQuery({
    queryKey: ["jobs"], queryFn: api.jobs,
    refetchInterval: ({ state }) => state.data?.some(j => active(j.state)) ? 1800 : 12_000,
  })
  const running = jobs.data?.filter(j => active(j.state)) ?? []
  const info = system.data
  const page = book ? projectUrl(book) : view === "queue" ? queueUrl : ["settings", "system", "trash"].includes(view ?? "") ? settingsUrl : libraryUrl
  const title = book ? library.data?.books.find(b => b.id === book)?.title || "Project" : nav.find(([url]) => page === url)?.[1]
  useEffect(() => { document.title = title + " • Audiobook Studio" }, [title])

  return <Provider colorScheme={light ? "light" : "dark"}>
    <div className="studio">
      {!book && <div className="rail">
        <Brand />
        <div className="rail-scroll">
          <nav className="rail-nav" aria-label="Workspace">
            {nav.map(([url, label, Icon]) => <a key={url} href={url} aria-current={url === page ? "page" : undefined}>
              <Icon />{label}{url === queueUrl && running.length > 0 && <span className="count">{running.length}</span>}
            </a>)}
          </nav>
          {!!library.data?.books.length && <nav className="rail-nav" aria-label="Projects">
            <div className="rail-label">Projects</div>
            {library.data.books.map(b => <a key={b.id} href={projectUrl(b.id)}>
              <BookOpen /><span className="truncate" title={b.title}>{b.title}</span>
            </a>)}
          </nav>}
        </div>
        <a className="device" href={systemUrl}>
          <div className="row"><Cpu />{info?.gpu?.name || "Voice setup"}</div>
          {info?.gpu && <progress aria-label="GPU memory used" max={info.gpu.total} value={info.gpu.used} />}
          {info && <small className="row"><HardDrive />{disk(info.free)} free</small>}
        </a>
      </div>}
      <main>
        <header className="appbar">
          <div className="crumb">
            {book ? <><a className="row" href={libraryUrl}><ArrowLeft />Library</a> / <span>{title}</span></> : "Workspace"}
          </div>
          <a href={queueUrl} className="row status">
            <span className={'dot ' + (jobs.isError ? 'danger' : 'green')} />
            {jobs.isError ? "Queue unavailable" : running.length ? running.length + " active" : "Queue idle"}
          </a>
        </header>
        <div className={"content" + (book ? " project" : "")}>
          {info?.queue_error && <p className="notice error" role="alert">{info.queue_error}</p>}
          {(jobs.error || library.error) && <div className="between wrap">
            <ErrorNotice error={jobs.error || library.error} />
            <ActionButton onPress={() => { jobs.refetch(); library.refetch() }}>Retry</ActionButton>
          </div>}
          {book ? <ProjectPage id={book} jobs={jobs.data ?? []} />
            : page === queueUrl ? jobs.data ? <Jobs jobs={jobs.data} /> : jobs.isPending && <Loading />
            : page === settingsUrl ? <SettingsPage section={view === "system" ? systemUrl : view === "trash" ? trashUrl : settingsUrl}
                library={library.data} info={info} error={system.error} />
            : library.data ? <Books library={library.data} refresh={library.refetch} /> : library.isPending && <Loading />}
        </div>
      </main>
    </div>
  </Provider>
}
