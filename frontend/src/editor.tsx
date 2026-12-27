import { Provider } from "@react-spectrum/s2/Provider"
import { createRoot } from "react-dom/client"
import { ClipBrowser, type BrowserProps } from "./ClipBrowser"
import { Casting, type CastingProps } from "./Casting"
import { EditorShell } from "./Shell"
import type { ComponentProps } from "react"

declare global {
  interface Window {
    renderCasting: (props: CastingProps | null) => void
    renderClips: (props: BrowserProps | null) => void
    renderEditorShell: (state: ComponentProps<typeof EditorShell>) => void
  }
}

// Keep the audio engine and its unsaved forms mounted when job telemetry changes.
const root = createRoot(document.getElementById("editor-shell")!)
window.renderEditorShell = state => {
  document.title = state.title + " • Audiobook Studio"
  root.render(<Provider colorScheme={state.light ? "light" : "dark"}>
    <EditorShell {...state} />
  </Provider>)
}
// The controller owns the chapter lifetime. Release the old root before it
// replaces the chapter DOM, keeping subsequent searches in the same React tree.
let clips: ReturnType<typeof createRoot> | undefined
window.renderClips = props => {
  if (!props) {
    clips?.unmount()
    clips = undefined
    return
  }
  clips ??= createRoot(document.getElementById("clip-browser")!)
  clips.render(<Provider colorScheme={document.documentElement.classList.contains("light") ? "light" : "dark"}>
    <ClipBrowser {...props} />
  </Provider>)
}

let casting: ReturnType<typeof createRoot> | undefined
window.renderCasting = props => {
  if (!props) {
    casting?.unmount()
    casting = undefined
    return
  }
  casting ??= createRoot(document.getElementById("casting")!)
  casting.render(<Provider colorScheme={document.documentElement.classList.contains("light") ? "light" : "dark"}>
    <Casting key={props.book.id} {...props} />
  </Provider>)
}

const controller = document.createElement("script")
controller.src = "/web/studio.js"
controller.onerror = () => {
  document.getElementById("page")!.textContent = "The editor could not load. Reopen Audiobook Studio."
}
document.body.append(controller)
