import { useEffect, useRef, useState, type FormEvent } from "react"
import { useMutation } from "@tanstack/react-query"
import { ActionButton } from "@react-spectrum/s2/ActionButton"
import { Button } from "@react-spectrum/s2/Button"
import { LinkButton } from "@react-spectrum/s2/LinkButton"
import { ToggleButton } from "@react-spectrum/s2/ToggleButton"
import { SearchField } from "@react-spectrum/s2/SearchField"
import { TextField } from "@react-spectrum/s2/TextField"
import { TextArea } from "@react-spectrum/s2/TextArea"
import { FileText, FolderOpen, LayoutGrid, List, Plus, RefreshCw, Trash2, Upload, X } from "lucide-react"
import { api, type Library } from "./api"
import { ErrorNotice, projectUrl, systemUrl, trashUrl } from "./common"
import { IconAction } from "./Shell"
import { SoundArt } from "./SoundArt"
import { scriptGenerationPrompt } from "./scriptGuide"

function ScriptGuide() {
  const prompt = useRef<HTMLTextAreaElement>(null)
  const [status, setStatus] = useState("")
  async function copy() {
    try {
      await navigator.clipboard.writeText(scriptGenerationPrompt)
      setStatus("Prompt copied.")
    } catch {
      prompt.current?.focus()
      prompt.current?.select()
      setStatus("Prompt selected. Press Ctrl+C to copy.")
    }
  }
  return <details className="script-guide">
    <summary>Generate a voice script with ChatGPT</summary>
    <ol>
      <li>Open ChatGPT separately and attach a readable EPUB or PDF that you have permission to process.</li>
      <li>Copy the prompt below and send it with the book. If EPUB upload is unavailable, use a text-selectable PDF or UTF-8 text with chapter headings. Ask for the complete book, not one chapter.</li>
      <li>Download Voice_Script.json, return here, and choose that JSON file.</li>
      <li>Review the script and any uncertain speakers before assigning voices or generating audio.</li>
    </ol>
    <p>No extra local AI model or API key is needed. Studio never uploads your manuscript automatically. PDF files go to ChatGPT, not directly into Studio.</p>
    <label className="script-prompt-label" htmlFor="script-generation-prompt">ChatGPT prompt</label>
    <textarea id="script-generation-prompt" ref={prompt} readOnly value={scriptGenerationPrompt} rows={8} />
    <div className="row wrap">
      <Button type="button" variant="secondary" fillStyle="outline" onPress={copy}>Copy prompt</Button>
      <small role="status">{status}</small>
    </div>
  </details>
}

function ImportBook({ close, initial }: { close: () => void; initial: "paste" | "file" | File }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const submitted = useRef(false)
  const [paste, setPaste] = useState(initial === "paste")
  const [file, setFile] = useState<File | null>(initial instanceof File ? initial : null)
  const [title, setTitle] = useState("")
  const [text, setText] = useState("")
  const [message, setMessage] = useState("")
  const create = useMutation({
    mutationFn: api.import,
    onSuccess: result => {
      submitted.current = true
      window.location.assign(projectUrl(result.id))
    },
  })
  const draft = !!(title || text || file)
  function cancel() {
    if (!create.isPending && (!draft || window.confirm("Discard this book import?"))) close()
  }
  useEffect(() => {
    const el = dialog.current!
    el.showModal()
    return () => el.close()
  }, [])
  useEffect(() => {
    function beforeUnload(event: BeforeUnloadEvent) {
      if (!submitted.current && draft) event.preventDefault()
    }
    window.addEventListener("beforeunload", beforeUnload)
    return () => window.removeEventListener("beforeunload", beforeUnload)
  }, [draft])

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (create.isPending) return
    if (paste && (!title.trim() || !text.trim())) return setMessage("Enter a title and manuscript.")
    if (!paste && !file) return setMessage("Choose an EPUB or a JSON voice plan.")
    const data = new FormData()
    data.set("title", title.trim())
    if (paste) data.set("text", text)
    else if (file) data.set("file", file)
    setMessage("")
    create.mutate(data)
  }
  function changeMode(value: boolean) {
    setPaste(value)
    setMessage("")
    create.reset()
  }
  return <dialog aria-labelledby="import-title" ref={dialog} onCancel={e => {
    e.preventDefault()
    cancel()
  }}>
    <form className="stack import" onSubmit={submit}>
      <div className="between">
        <h2 id="import-title">Import book</h2>
        <IconAction label="Close import" disabled={create.isPending} onPress={cancel}><X /></IconAction>
      </div>
      <div className="row">
        <ToggleButton isSelected={!paste} isDisabled={create.isPending} onPress={() => changeMode(false)}><Upload />From file</ToggleButton>
        <ToggleButton isSelected={paste} isDisabled={create.isPending} onPress={() => changeMode(true)}><FileText />Paste text</ToggleButton>
      </div>
      <TextField label={paste ? "Book title" : "Book title (optional)"} isRequired={paste} maxLength={180}
        value={title} onChange={setTitle} isDisabled={create.isPending} autoFocus />
      {paste ? <TextArea label="Manuscript" value={text} onChange={setText} isRequired isDisabled={create.isPending}
        description="One paragraph per line. You can add more chapters in Script." />
      : <label className="file-field">EPUB or Studio voice plan (.json)
        {file && <strong>{file.name}</strong>}
        <input type="file" accept=".epub,.json" disabled={create.isPending}
          onChange={e => { setFile(e.target.files?.[0] ?? null); setMessage("") }} />
      </label>}
      {!paste && <ScriptGuide />}
      <ErrorNotice error={create.error} />
      {message && <p role="alert" className="notice error">{message}</p>}
      <div className="row end">
        <Button variant="secondary" fillStyle="outline" isDisabled={create.isPending} onPress={cancel}>Cancel</Button>
        <Button variant="accent" type="submit" isPending={create.isPending}>Create project</Button>
      </div>
    </form>
  </dialog>
}

export function Books({ library, refresh }: { library: Library; refresh: () => void }) {
  const [show, setShow] = useState<"paste" | "file" | File>()
  const [drag, setDrag] = useState(false)
  const [dropError, setDropError] = useState("")
  const [search, setSearch] = useState("")
  const [list, setList] = useState(() => localStorage.libraryLayout === "list")
  const folder = useMutation({ mutationFn: () => api.folder("books") })
  const trash = useMutation({ mutationFn: api.trash, onSuccess: () => refresh() })
  const add = useMutation({
    mutationFn: (key: string) => key === "existing" ? api.legacy() : api.shelf(key),
    onSuccess: result => window.location.assign(projectUrl(result.id)),
  })
  useEffect(() => {
    localStorage.libraryLayout = list ? "list" : "grid"
  }, [list])
  const empty = !library.books.length
  const found = library.books.filter(book => book.title.toLowerCase().includes(search.trim().toLowerCase()))
  const legacy = library.existing && !library.books.some(book => book.id === "existing")
  const button = <Button size="L" variant="accent" isDisabled={add.isPending} onPress={() => setShow("file")}><Plus />Import book</Button>
  return <div className={"library stack" + (drag ? " drop" : "")}
    onDragOver={e => { e.preventDefault(); if (!show) setDrag(true) }}
    onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDrag(false) }}
    onDrop={e => {
      e.preventDefault()
      setDrag(false)
      if (show) return
      const files = e.dataTransfer.files
      if (files.length !== 1 || !/\.(epub|json)$/i.test(files[0].name)) {
        return setDropError("Drop one EPUB or JSON voice plan at a time.")
      }
      setDropError("")
      setShow(files[0])
    }}>
    <div className="between">
      <h1>Library</h1>
      <div className="row">
        {!!library.trash.length && <a href={trashUrl} className="textlink row"><Trash2 />Trash ({library.trash.length})</a>}
        {!empty && button}
      </div>
    </div>
    <ErrorNotice error={trash.error} />
    {dropError && <p className="notice error" role="alert">{dropError}</p>}
    {empty ? <section className="welcome">
      <SoundArt />
      <div>
        <h2>{library.trash.length ? "Your library is empty" : "Create your first audiobook"}</h2>
        <p>Drop an EPUB or JSON voice plan here, or start with a chapter of text.</p>
        <div className="row wrap">
          {button}
          <Button size="L" staticColor="white" variant="secondary" fillStyle="outline" onPress={() => setShow("paste")}><FileText />Paste text</Button>
        </div>
      </div>
    </section> : <>
      <div className="between wrap">
        <h2>Projects <span className="muted">{library.books.length}</span></h2>
        <div className="row">
          <SearchField aria-label="Search library" placeholder="Search library" value={search} onChange={setSearch} />
          <ToggleButton aria-label="Grid view" isQuiet isSelected={!list} onPress={() => setList(false)}><LayoutGrid /></ToggleButton>
          <ToggleButton aria-label="List view" isQuiet isSelected={list} onPress={() => setList(true)}><List /></ToggleButton>
        </div>
      </div>
      <div className={list ? "books list" : "books"}>
        {found.map(book => <article className="book" key={book.id}>
          <a href={projectUrl(book.id)} aria-label={book.title}>
            <SoundArt seed={book.title} />
            <div><h3>{book.title}</h3><small>{book.id === "existing" ? "Linked project" : "Local project"} · Revision {book.rev}</small></div>
          </a>
          <IconAction label={"Move " + book.title + " to Trash"} disabled={trash.isPending} onPress={() => {
            if (window.confirm("Move “" + book.title + "” to Trash? You can restore it in Settings. All files will be kept."))
              trash.mutate(book.id)
          }}><Trash2 /></IconAction>
        </article>)}
      </div>
      {!found.length && <div className="row">No matching projects. <ActionButton onPress={() => setSearch("")}>Clear search</ActionButton></div>}
    </>}
    <section className="stack shelf">
      <div className="between wrap">
        <h2>Available to import</h2>
        <div className="row">
          {library.explorer && <ActionButton onPress={() => folder.mutate()}><FolderOpen />Books folder</ActionButton>}
          <IconAction label="Refresh library" onPress={refresh}><RefreshCw /></IconAction>
        </div>
      </div>
      <ErrorNotice error={add.error || folder.error} />
      {legacy && <div className="between wrap panel">
        <span className="row"><FolderOpen />Existing voice plan & recordings</span>
        <ActionButton isDisabled={add.isPending} onPress={() => add.mutate("existing")}>Import existing project</ActionButton>
      </div>}
      {library.shelf.map(item => <div className="between wrap panel" key={item.key}>
        <span className="row"><FileText />{item.name} / {item.file}</span>
        <ActionButton isDisabled={add.isPending} onPress={() => add.mutate(item.key)}>Import</ActionButton>
      </div>)}
      {!library.shelf.length && !legacy && <p>Place an EPUB or script.json in a subfolder of <code>{library.root}/books</code> to see it here.</p>}
      {empty && <div className="row setup-link">Ready to generate speech? <LinkButton href={systemUrl} variant="secondary" fillStyle="outline" size="S">Set up voices</LinkButton></div>}
    </section>
    {show && <ImportBook initial={show} close={() => setShow(undefined)} />}
  </div>
}
