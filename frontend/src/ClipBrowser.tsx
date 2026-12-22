import { ActionButton } from "@react-spectrum/s2/ActionButton"
import { Checkbox } from "@react-spectrum/s2/Checkbox"
import { Picker, PickerItem } from "@react-spectrum/s2/Picker"
import { SearchField } from "@react-spectrum/s2/SearchField"
import { Play } from "lucide-react"
import { IconAction } from "./Shell"

type Clip = {
  id: string
  role: string
  text: string
  flag?: string
  replacement_failed?: boolean
  inferred?: boolean
  take?: number
  status: string
}

export type BrowserProps = {
  clips: Clip[]
  active: string
  roles: string[]
  chosen: Set<string>
  search: string
  speaker: string
  filter: string
  update: (search: string, speaker: string, filter: string) => void
  pick: (ids: string[], checked: boolean) => void
  inspect: (id: string) => void
  play: (id: number) => void
}

const filters = [
  ["*", "All clips"], ["review", "Needs review"], ["missing", "Missing"],
  ["verified", "Verified"], ["flag", "Flagged"], ["diff", "Text changed"], ["inferred", "Check speaker"],
]

export function ClipBrowser({ clips, active, roles, chosen, search, speaker, filter, update, pick, inspect, play }: BrowserProps) {
  const checked = clips.filter(c => chosen.has(c.id)).length
  return <>
    <div className="clip-tools">
      <SearchField aria-label="Search clips" placeholder="Search clip ID, text or transcript" value={search}
        onChange={value => update(value, speaker, filter)} />
      <div className="wrap">
        <Picker aria-label="Role filter" value={speaker || "*"}
          onChange={key => update(search, key === "*" ? "" : String(key), filter)}>
          <PickerItem id="*">All roles</PickerItem>
          {roles.map(role => <PickerItem id={role} key={role}>{role}</PickerItem>)}
        </Picker>
        <Picker aria-label="Clip status" value={filter || "*"}
          onChange={key => update(search, speaker, key === "*" ? "" : String(key))}>
          {filters.map(([key, label]) => <PickerItem id={key} key={key}>{label}</PickerItem>)}
        </Picker>
        {(search || speaker || filter) && <ActionButton isQuiet onPress={() => update("", "", "")}>Reset filters</ActionButton>}
      </div>
      <div className="between">
        <Checkbox isEmphasized isDisabled={!clips.length} isSelected={!!checked && checked === clips.length}
          isIndeterminate={checked > 0 && checked < clips.length} onChange={value => pick(clips.map(c => c.id), value)}>
          Select visible ({clips.length})
        </Checkbox>
        <small role="status">{chosen.size} selected</small>
      </div>
    </div>
    <div className="cliplist" id="rows">
      {clips.map(clip => {
        const warning = clip.flag ? "Flagged" : clip.replacement_failed ? "Take failed" : clip.inferred ? "Check role" : null
        return <div key={clip.id} className={"cliprow" + (clip.id === active ? " selected" : "")} data-clip={clip.id}>
          <Checkbox aria-label={"Select " + clip.id} isEmphasized isSelected={chosen.has(clip.id)}
            onChange={value => pick([clip.id], value)} />
          <button type="button" className="clip-content" aria-current={clip.id === active ? "true" : undefined}
            onClick={() => inspect(clip.id)}>
            <span className="between">
              <span className="row"><span className="mono quiet">{clip.id}</span><strong className="teal">{clip.role}</strong></span>
              <span className={"badge " + (warning || clip.status === "review" ? "warn" : clip.take ? "teal" : "muted")}>{warning || clip.status}</span>
            </span>
            <span className="spoken-line">{clip.text}</span>
          </button>
          {clip.take && <IconAction label={"Listen to " + clip.id} onPress={() => play(clip.take!)}><Play /></IconAction>}
        </div>
      })}
      {!clips.length && <p className="empty">No matching clips. Try another search or reset filters.</p>}
    </div>
  </>
}
