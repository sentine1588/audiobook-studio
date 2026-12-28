import { ActionButton } from "@react-spectrum/s2/ActionButton"
import { Button } from "@react-spectrum/s2/Button"
import { ToggleButton } from "@react-spectrum/s2/ToggleButton"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  Check, Cpu, Download, FolderOpen, HardDrive, LoaderCircle, Moon, RotateCcw,
  SlidersHorizontal, Sun, Trash2, X,
} from "lucide-react"
import { api, batchSizes, disk, folders, type Library, type SystemInfo } from "./api"
import { ErrorNotice, Loading, settingsUrl, systemUrl, trashUrl } from "./common"

export function SettingsPage({ section, library, info, error }: {
  section: string; library?: Library; info?: SystemInfo; error: Error | null
}) {
  return <>
    <h1>Settings</h1>
    <nav className="settings-nav row wrap" aria-label="Settings sections">
      <a href={settingsUrl} aria-current={section === settingsUrl ? "page" : undefined}><SlidersHorizontal />General</a>
      <a href={systemUrl} aria-current={section === systemUrl ? "page" : undefined}><Cpu />System & GPU</a>
      <a href={trashUrl} aria-current={section === trashUrl ? "page" : undefined}><Trash2 />Trash
        {!!library?.trash.length && <span className="count">{library.trash.length}</span>}
      </a>
    </nav>
    {section === systemUrl ? <SystemPage info={info} error={error} />
      : section === trashUrl ? library && <Trash library={library} />
      : <General library={library} />}
  </>
}

function General({ library }: { library?: Library }) {
  const client = useQueryClient()
  const prefs = useQuery({ queryKey: ["preferences"], queryFn: api.preferences })
  const save = useMutation({
    mutationFn: api.savePreferences,
    onSuccess: data => client.setQueryData(["preferences"], data),
  })
  const folder = useMutation({ mutationFn: api.folder })
  const light = prefs.data?.theme === "light"
  return <>
    <ErrorNotice error={prefs.error || save.error} />
    {prefs.isPending && <Loading />}
    {prefs.isError && <ActionButton onPress={() => prefs.refetch()}>Retry</ActionButton>}
    {prefs.data && <section className="panel stack">
      <div className="between wrap">
        <h2>Workspace defaults</h2>
        <small role="status">{save.isPending ? "Saving…" : save.isSuccess ? "Saved" : "Changes save automatically"}</small>
      </div>
      <div className="setting between wrap">
        <div><h3>Appearance</h3><p>Use the same theme in the workspace and editor.</p></div>
        <div className="row" role="group" aria-label="Appearance">
          <ToggleButton isSelected={!light} isDisabled={save.isPending} onPress={() => save.mutate({ theme: "dark" })}><Moon />Dark</ToggleButton>
          <ToggleButton isSelected={light} isDisabled={save.isPending} onPress={() => save.mutate({ theme: "light" })}><Sun />Light</ToggleButton>
        </div>
      </div>
      <div className="setting between wrap">
        <div><h3><label htmlFor="default-batch">Qwen batch size</label></h3>
          <p>Clips generated together with SDPA. Auto benchmarks your GPU before rendering.</p></div>
        <select id="default-batch" value={prefs.data.batch} disabled={save.isPending}
          onChange={event => save.mutate({ batch: Number(event.target.value) })}>
          {batchSizes.map(n => <option value={n} key={n}>{n === 0 ? "Auto" : n === 1 ? "1 clip" : n + " clips"}</option>)}
        </select>
      </div>
    </section>}
    {library && <section className="panel stack">
      <h2>Workspace folders</h2>
      <code>{library.root}</code>
      {library.explorer ? <div className="row wrap">
        {folders.map(name => <ActionButton key={name} isDisabled={folder.isPending} onPress={() => folder.mutate(name)}>
          <FolderOpen />{name === "sound_effects" ? "Sound effects" : name[0].toUpperCase() + name.slice(1)}
        </ActionButton>)}
      </div> : <p>This folder contains your books, recordings, and exports.</p>}
      <ErrorNotice error={folder.error} />
    </section>}
    {library && <LibraryBackup />}
  </>
}

function LibraryBackup() {
  const client = useQueryClient()
  const backups = useQuery({ queryKey: ["backups"], queryFn: api.backups, retry: false })
  const backup = useMutation({
    mutationFn: api.backup,
    onSuccess: () => client.invalidateQueries({ queryKey: ["backups"] }),
  })
  const restore = useMutation({ mutationFn: api.restoreBackup })
  const working = backup.isPending || restore.isPending
  return <section className="panel stack">
    <div className="between wrap"><h2>Library backup &amp; recovery</h2>
      <Button variant="accent" isDisabled={working || !backups.data} onPress={() => {
        restore.reset()
        backup.mutate()
      }}><HardDrive />Create verified backup</Button>
    </div>
    <p>Save all projects, voices, approved takes, original files and exports, including hidden library history. Pause or finish jobs and stop external renderers first. Models and the application are stored separately.</p>
    {backups.data && <><small>Backup location (copy this folder to another drive for protection)</small><code>{backups.data.root}</code></>}
    {working && <p role="status" className="row"><LoaderCircle className="spin" />{backup.isPending ? "Copying and verifying the entire library…" : "Verifying and restoring to a new folder…"}</p>}
    <ErrorNotice error={backups.error || backup.error || restore.error} />
    {backups.isError && <ActionButton onPress={() => backups.refetch()}>Retry</ActionButton>}
    {backup.isSuccess && <p role="status" className="green">Verified backup complete · {backup.data.count} files · {disk(backup.data.bytes)}</p>}
    {restore.isSuccess && <div role="status" className="stack">
      <p className="green">Restored copy verified. Your current library has not changed.</p>
      <code>{restore.data.path}</code>
      <p>To open the restored library, close Studio, set the Windows user environment variable STUDIO_ROOT to this folder, and launch Studio again.</p>
    </div>}
    {backups.data?.backups.map(item => <div key={item.id} className="setting between wrap">
      <div><h3>{new Date(item.created * 1000).toLocaleString()}</h3>
        <small>{item.count} files · {disk(item.bytes)}</small><br/><small>{item.path}</small></div>
      <ActionButton isDisabled={working} onPress={() => {
        if (window.confirm("Restore a verified copy into a new folder? Your current library, recordings and backups will not be overwritten.")) {
          backup.reset()
          restore.mutate(item.id)
        }
      }}><RotateCcw />Restore copy</ActionButton>
    </div>)}
    {backups.data?.backups.length === 0 && <p>No completed backups yet.</p>}
  </section>
}

function Trash({ library }: { library: Library }) {
  const client = useQueryClient()
  const restore = useMutation({
    mutationFn: api.restore,
    onSuccess: () => client.invalidateQueries({ queryKey: ["library"] }),
  })
  return <section className="panel stack">
    <h2>{library.trash.length ? "Deleted projects" : "Trash is empty"}</h2>
    <p>Projects stay here until you restore them. Recordings, exports and history remain on disk.</p>
    <ErrorNotice error={restore.error} />
    {restore.isSuccess && <p className="green" role="status">Project restored to the Library.</p>}
    {library.trash.map(book => <div className="setting between wrap" key={book.id}>
      <div><h3>{book.title}</h3><small>Revision {book.rev} · Moved {new Date(book.at * 1000).toLocaleString()}</small></div>
      <ActionButton isDisabled={restore.isPending} aria-label={"Restore " + book.title} onPress={() => restore.mutate(book.id)}>
        <RotateCcw />Restore
      </ActionButton>
    </div>)}
  </section>
}

const models = ["Qwen3-TTS-12Hz-1.7B-Base", "Qwen3-TTS-12Hz-1.7B-VoiceDesign", "whisper-base.en"]

function CheckRow({ label, ok }: { label: string; ok: boolean }) {
  return <div className="between checkrow">
    <span>{label}</span>
    {ok ? <span className="row green"><Check />Installed</span> : <span className="row amber"><X />Missing</span>}
  </div>
}

function VoiceSetup() {
  const setup = useQuery({
    queryKey: ["setup"], queryFn: api.setup, retry: false,
    refetchInterval: q => q.state.data?.state === "running" ? 2000 : false,
  })
  const install = useMutation({
    mutationFn: (mode: boolean | "repair") => mode === "repair" ? api.repair() : api.install(mode),
    onSettled: () => setup.refetch(),
  })
  const data = setup.data
  if (setup.isPending) return <Loading />
  if (!data && setup.error) return <div className="row wrap">
    <ErrorNotice error={setup.error} />
    <ActionButton onPress={() => setup.refetch()}>Check voice setup again</ActionButton>
  </div>
  if (!data?.available) return null
  const working = install.isPending || data.state === "running"
  const missing = models.some(name => !data.installed.includes(name))
  return <section className="panel stack">
    <div className="between"><h2>Voice generation setup</h2>{working && <LoaderCircle className="spin" />}</div>
    <div>
      <CheckRow label="Private GPU runtime" ok={data.runtime} />
      {models.map(name => <div key={name} className="between checkrow">
        <span>{name}</span>
        <span className={data.installed.includes(name) ? "green" : "amber"}>
          {data.verified.includes(name) ? "Loaded offline" : data.installed.includes(name) ? "Files verified"
            : data.damaged.includes(name) ? "Damaged or incompatible" : "Missing"}
        </span>
      </div>)}
    </div>
    <div><div className="label">Local models</div><code>{data.models}</code></div>
    {data.message && <p role="status" className={data.state === "failed" ? "notice error" : "notice"}>{data.message}</p>}
    <ErrorNotice error={setup.error || install.error} />
    {!working && data.runtime && <ActionButton onPress={() => install.mutate(false)}>
      {data.state === "failed" ? "Retry GPU check" : "Check GPU"}
    </ActionButton>}
    {!working && !missing && data.runtime && <ActionButton onPress={() => install.mutate(true)}>
      Verify offline model loading
    </ActionButton>}
    {!working && (missing || !data.runtime) && <>
      <p>Setup downloads several gigabytes over the internet. Keep Studio open until it finishes.</p>
      <div className="row wrap">
        {data.damaged.length > 0 && <Button variant="accent" onPress={() => {
          if (window.confirm("Download verified models and keep incompatible folders as backups alongside them?"))
            install.mutate("repair")
        }}>Repair models</Button>}
        {missing && !data.damaged.length && <Button variant="accent" onPress={() => install.mutate(true)}>
          <Download />{data.runtime ? "Download missing models" : "Install runtime & models"}
        </Button>}
        {!data.runtime && <ActionButton onPress={() => install.mutate(false)}><Download />Install runtime only</ActionButton>}
      </div>
    </>}
  </section>
}

function SystemPage({ info, error }: { info?: SystemInfo; error: Error | null }) {
  return <>
    <ErrorNotice error={error} />
    {info && <div className="panel stats">
      <div><div className="label">Graphics</div><strong>{info.gpu?.name || "No GPU data"}</strong></div>
      <div><div className="label">GPU load</div><strong>{info.gpu ? info.gpu.usage + "%" : "—"}</strong></div>
      <div><div className="label">RAM</div><strong>{info.ram ? disk(info.ram) : "—"}</strong></div>
      <div><div className="label">Storage free</div><strong>{disk(info.free)}</strong></div>
    </div>}
    <VoiceSetup />
    {info && <section className="panel stack">
      <h2>Environment · Python {info.python}</h2>
      <div>{Object.entries({...info.tools, ...info.modules}).map(([key, ok]) =>
        <CheckRow key={key} label={key === "flash_attn" ? "flash_attn (optional)" : key} ok={ok} />)}</div>
    </section>}
  </>
}
