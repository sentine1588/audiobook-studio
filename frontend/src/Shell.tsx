import { ActionButton } from "@react-spectrum/s2/ActionButton"
import { Tooltip, TooltipTrigger } from "@react-spectrum/s2/Tooltip"
import {
  ArrowLeft, AudioLines, BookOpen, Disc3, FileText, FolderOpen, Headphones,
  Keyboard, ListMusic, Mic, Moon, Music, Settings, SlidersHorizontal, Sun, Timer,
} from "lucide-react"
import type { ReactNode } from "react"
import "./shell.css"

export const tools = [
  ["script", "Script", FileText],
  ["voices", "Voice Studio", Mic],
  ["generate", "Generation", AudioLines],
  ["review", "Audio review", Headphones],
  ["pace", "Pacing", Timer],
  ["sound", "Music & SFX", Music],
  ["master", "Mastering", Disc3],
  ["settings", "Book settings", SlidersHorizontal],
] as const

export function Brand() {
  return <div className="wordmark"><span><AudioLines size={21} /></span>Audiobook Studio</div>
}

export function IconAction({ label, children, onPress, disabled }: {
  label: string; children: ReactNode; onPress: () => void; disabled?: boolean
}) {
  return <TooltipTrigger delay={350}>
    <ActionButton isQuiet aria-label={label} isDisabled={disabled} onPress={onPress}>{children}</ActionButton>
    <Tooltip>{label}</Tooltip>
  </TooltipTrigger>
}

export function ProjectRail({ title, view, run, href }: {
  title: string; view: string; run?: (action: string) => void; href?: (view: string) => string
}) {
  return <nav className="rail-nav" aria-label="Production tools">
    <div className="rail-label" title={title}>{title}</div>
    {run ? <ActionButton isQuiet onPress={() => run("workspace")} aria-label="Back to workspace">
      <ArrowLeft />Overview
    </ActionButton> : <a aria-current="page" href="#chapters"><BookOpen />Overview</a>}
    {tools.map(([key, name, Icon]) => run
      ? <ActionButton key={key} isQuiet aria-current={view === key ? "page" : undefined}
          onPress={() => run("nav:" + key)}><Icon />{name}</ActionButton>
      : <a key={key} href={href?.(key)}><Icon />{name}</a>)}
  </nav>
}

export function EditorShell({ title, view, light, active, error, run }: {
  title: string; view: string; light: boolean; active: number; error?: string; run: (action: string) => void
}) {
  const label = tools.find(([key]) => key === view)?.[1]
  return <>
    <div className="rail">
      <Brand />
      <div className="rail-scroll"><ProjectRail title={title} view={view} run={run} /></div>
      <div className="rail-nav rail-bottom">
        <ActionButton isQuiet onPress={() => run("workspaceSettings")}><Settings />Workspace settings</ActionButton>
      </div>
    </div>
    <div className="appbar">
      <div className="crumb"><span>{title}</span> / <strong>{label}</strong></div>
      {error && <span role="alert">{error}</span>}
      <IconAction label="Keyboard shortcuts" onPress={() => run("shortcuts")}><Keyboard /></IconAction>
      <IconAction label="Project folders" onPress={() => run("folder")}><FolderOpen /></IconAction>
      <IconAction label="Switch appearance" onPress={() => run("theme")}>{light ? <Moon /> : <Sun />}</IconAction>
      <ActionButton isQuiet onPress={() => run("nav:generate")}><ListMusic />{active ? active + " active" : "Job queue"}</ActionButton>
    </div>
  </>
}
