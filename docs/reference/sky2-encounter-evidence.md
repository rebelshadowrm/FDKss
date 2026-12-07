# Sky 2 encounter evidence, offline

`tools/sky2_encounter_evidence.py` reads copied reports only. It does not import
process readers, execute native code, launch a game, send input or interpret
images. It separates four questions:

- **Expected from map data:** the saved approach's table index selects the
  MonsterSettingParam template and area. Matching the saved approach target
  does not establish visibility, friendliness, hostility or indoor placement.
- **Manually observed visuals:** operator setting and subject descriptions,
  optional screenshot identity, or explicit not-captured/inconclusive status.
  A screenshot attachment alone has no automatic visual classification.
- **Delivered input:** the saved input receipt's request and observed-edge
  flags. A request alone is not reception. An observed edge is not combat.
- **Observed battle transition:** ordered inactive-to-active activity samples
  with a nonempty roster on an advancing, unchanged owner thread. Initial
  activity, missing samples, regressed updates or input flags cannot supply
  that transition. Failure to observe it is limited to the saved samples.

```powershell
python tools/sky2_encounter_evidence.py --monster-map COPIES/monster-map.json --approach COPIES/candidate-approach.json --input-trial COPIES/encount-key-tap.json --manifest COPIES/approach-manifest.json --manifest COPIES/input-manifest.json --root REPOSITORY_ROOT --output NEW-report.json
```

The command accepts the saved Sky2 table-inspection, approach and input receipt
formats for the pinned build. Paths and SHA-256 values identify its inputs.
`--manifest` can repeat. The audit checks explicit artifact lists and their
listed JSON/JSONL attachments for image references; it checks listed JSON hashes
where supplied. Missing or unreadable attachments are recorded and leave visuals
inconclusive. It never searches the game
installation or assumes a screenshot from successful injection, a visible
window flag, a log, a candidate address or a passing trial status. This limited
audit is not verification of every historical attachment or nested manifest.
Image references retain availability and unverified-content status.

The approach and input receipt can describe different processes and trials.
Their saved identities/maps remain separate in the report. Even a positive
transition does not identify its cause or prove that the approach's expected
enemy participated. Roster counts and activity are sampled, non-atomic evidence.
No screenshot means visual evidence was not captured, not that an enemy was absent.

## Optional operator observation

Pass `--observation operator.json` to preserve a human observation, for example:

```json
{
  "setting": "inconclusive",
  "subject": "inconclusive",
  "notes": "Manual test-save check, date and map/landmark; creature occluded. This is a new check, not a frame from the historical input trial.",
  "screenshot": "game-only.png"
}
```

Screenshot paths resolve relative to the observation JSON. The file must exist
when supplied and is hashed; its content is not interpreted or certified as
game-only. Omit `screenshot` when unavailable. `setting` accepts `indoors`,
`outdoors`, `inconclusive`, or `not_captured`. `subject` accepts
`hostile_visible`, `friendly_visible`, `no_enemy_visible`, `inconclusive`, or
`not_captured`. Notes are required. All supplied descriptions remain operator
claims, even with an image. `no_enemy_visible` describes the frame and view,
not absence from the map. A hostile appearance does not establish an active
eligible encounter candidate. Use inconclusive when identity or behavior is unclear.

## Ordinary manual verification, not performed by this command

1. In the game's normal UI, make/load a throwaway test-save slot separate from
   the usual save. Record the slot, date, language, location and visible landmark.
   Reach Krone Trail using ordinary in-game navigation. Do not edit coordinates,
   actors, flags, saves or engine state to reproduce the old probe position.
2. Observe the location using the game's camera and movement controls. Record
   whether the view is indoors/outdoors and whether a creature is visibly hostile,
   friendly, absent from that view, or unclear. Note whether the creature moves or
   reacts. Do not identify `mon5041` solely from proximity or a similar appearance.
3. Capture a **game-only** screenshot through an ordinary game/platform capture
   facility. Check that it shows the actual game view, landmark and subject, not
   a desktop, tool panel, JSON report or terminal. Keep a frame even when the
   result is inconclusive; record obstructions and uncertainty in the notes.
4. Check the current in-game bindings. Use the configured encounter/field-attack
   control once through normal gameplay. Record the action attempted and any
   visible response separately. Do not call a physical press or input animation
   proof of turn-battle entry.
5. Separately record whether the game visibly enters its turn-battle UI, with
   participants and turn controls. Capture a second game-only frame if it does.
   If it does not, record the observation interval and say no transition was
   observed. Do not generalize that result to all encounters or the historical trial.
6. Preserve the frames and notes with this manual check's context; leave the usual
   save untouched. They can be attached as an operator observation. The command's
   structured transition conclusion still comes from the supplied saved trial;
   manual UI notes do not manufacture a native receipt or replace its samples.

This workflow is documentation for a human to perform later. No launch, input,
save operation or screenshot capture is part of the offline reporting pass.
