"""Local server for the Avatar Studio: serves catalog/ and runs rigging jobs.

usage: .venv/bin/python tools/studio_server.py [--port 8765]
then open http://127.0.0.1:8765/viewer.html
A studio server already on the port is stopped first (another program there is left alone).

The viewer's 모션 tab needs it: a page opened from file:// can neither run
the rigging pipeline nor load the rigged fragments. Listens on 127.0.0.1 only.

API (JSON)
  GET  /api/catalogs          {"current": the version this server runs on or null, "versions": [meta.json + "name",
                              ...] newest first} (pipeline/catalog_store.py: catalogs/<name>/, one folder a loaded
                              catalog)
  POST /api/catalogs/load     {"master": a master catalog json (an object with version, slots and tabs, up to 10 MB)}
                              -> {"same": name} when that very master is loaded already, else checked (400 in Korean:
                              catalog_store.check_master) and {"job": id} (202): a job (action "catalog", the general
                              queue; the master never in the job) downloading it into a version folder of its own,
                              its "result" {"name"}; a load that fails leaves nothing in the list. Loading does not
                              switch. 409 while a load is going
  POST /api/catalogs/switch   {"name"} -> {"restarting": true}: catalogs/current written, the answer sent and the server
                              run again, its pin taken off (every module reads the catalog's paths as it is
                              imported); 409 "작업이 끝나면 바꿀 수 있습니다" while a job is queued or running (either
                              queue), 400 for a name not in the list
  POST /api/catalogs/delete   {"name"} -> {"versions"}: that version's folder removed with its settings and work; 409 as
                              the switch, 400 for a name not in the list, the version in use or the one current names
                              (the three POSTs as 모션 만들기's: JSON only, from this server's page only)
  With no catalog loaded an API that needs one answers 409 {"error": "카탈로그를 먼저 불러오세요", "noCatalog": true},
  /viewer-data.js a stub with no catalog in it (the page shows its load screen) and /assets/... 404. As it starts the
  server clears a load cut off (catalogs/.incoming-*), moves this Mac's work of before versions into catalogs/0.52.5/
  once (catalog_store.migrate_legacy) and pins the version in use, or none, for its whole life (catalog_store.pin:
  AVATAR_CATALOG_DIR with AVATAR_CATALOG_PINNED, which its jobs inherit), then runs itself again. "current" is the
  version it runs on: a switch from the terminal (catalog_store.py use, fetch_catalog.sh) waits for a restart; the
  switch above takes the pin off before it runs itself again. An AVATAR_CATALOG_DIR given from outside is used as it is.
  GET  /api/manifest          the rigged store (format 4): motions (hash, face span), items
                              (+ "ready": the motions each item has up to date) (+ "motionsNow")
                              (+ "catalog": the version in use and what it changed, from its meta.json's "diff":
                              {"name" (None: none), "from" (the version it was loaded after, None: no diff),
                              "added": ["slot/id", ...], "changed" (drawn differently), "realign": {"slot/id": why}}:
                              the changed items and the ones the version before left to look at (the diff's "pending")
                              that have settings (accessory_parts.json, a hair's hair_motion.json) not saved in this
                              version yet (catalog_store.reviewed: a save, a 「삭제」 too, marks the item), why being
                              "설정이 그림과 맞지 않습니다" when the settings do not fit the new drawing
                              (accessories.errors), else "그림이 바뀌었습니다. 움직임을 확인해 주세요". Everything but
                              "name" (the folder's name, None with none in use) is empty for a folder that is no
                              version folder (the tests' catalog))
  POST /api/jobs              {"selection": {...}} or {"items": [["slot","item"], ...]},
                              optional "action": "generate" (default) | "delete",
                              "motions": [...] (default all; required for delete),
                              "force": bool (make existing motions again: overwrite), "label": "..."
                              -> {"id": ...}; jobs run one at a time, in order, so a
                              delete never races a generation on the manifest
  GET  /api/jobs              recent jobs
  GET  /api/jobs/<id>         {"state": queued|running|done|failed, "done", "total", "message", "log", "failures"}
                              (+ "fraction" for a check-all job: the run's share done, into the group going)
  GET  /api/sets              {"sets": [...]}: the saved sets (sets/<id>.json), oldest first
  PUT  /api/sets/<id>         {"name", "createdAt", "catalogVersion", "selection"} -> written to sets/<id>.json
  DELETE /api/sets/<id>       -> {"deleted": bool}
  GET  /api/motion-types      {"types": {id: name}, "default", "assigned": {special item: type}}
                              (also in /api/manifest as "motionTypes")
  PUT  /api/motion-types/<id> {"type"}: a special item's motion type -> catalog/motion_types.json
  GET  /api/rig-test/hips     {"saved": {item: mode}, "canSave": bool}: the 리깅 테스트 page's 엉덩이 폭 chosen for each
                              parts v2 bottom
  GET  /api/rig-test/parts    {"saved": {item: {index: {"from", "paths"}}}, "canSave": bool}: the 리깅 테스트 page's
                              조각 card's replaced pieces (tools/pose_rig_lab/part_overrides.json)
  PUT  /api/rig-test/parts    {"item", "index", "override": {"from", "paths": [{"d", "fill"?, ...}]} | null} -> written
                              to that file (the app's own: outfit_values), all of them back
                              (or {"item", "pieces": {index: override}}: all of the item's at once)
  GET  /api/rig-test/part-history?item=<item> [{"at", "pieces"}]: its replaced pieces before each of its last saves
  GET  /api/rig-test/adjusted {item: {"fit": [words], "pieces": n}}: the outfits with a 의상 조정 or replaced pieces
  POST /api/rig-test/parts/check {"facts", "images": {"piece", "poses"}} -> 202 a job (the AI's queue, one at a time:
                              409 meanwhile; run_part_check): the 조각 card's piece checked by Claude, its result
                              {"report": {verdict, summary, issues: [{severity, title, detail, fix}]}, "dropped", "usage"}
                              (pipeline/part_check.py). Not in the app
  GET  /api/rig-test/rules    {"saved": {bone: [lo, hi]} | null, "canSave": bool}: the 리깅 테스트's 관절 허용 범위 (파츠 v2's
                              joints' ranges, degrees from the rest pose, tools/pose_rig_lab/joint_rules_v2.json; null:
                              none saved, every joint free)
  PUT  /api/rig-test/rules    {"rules": {bone: [lo, hi]} | null} -> written there (null or {} takes the file's rules away);
                              the app: 404, another site's page: 403
  GET  /api/rig-test/item-rules {"saved": {"bottom/<id>": {bone: [lo, hi]}}, "canSave": bool}: each skirt's own 다리
                              허용 범위 (thighL · calfL · thighR · calfR, degrees from rest; tools/pose_rig_lab/item_rules.json),
                              a skirt not in it takes the page's default
  PUT  /api/rig-test/item-rules {"item": "bottom/<id>", "rules": {bone: [lo, hi]} | null} -> written there (null: back to
                              the default), all of them back; another site's page: 403
  GET  /api/rig-test/top-fits {"saved": {"top/<id>": {"length"?: "normal" | "tuck", "width"?: "drawn" | "bottom"}}, "canSave": bool}:
                              each top's own 길이 · 밑단 폭 (tools/pose_rig_lab/top_fits.json); a top not in it: as drawn
  PUT  /api/rig-test/top-fits {"item": "top/<id>", "fit": as above ("": as drawn)} -> written there (none:
                              back to as drawn), all of them back; another site's page: 403
  GET  /api/rig/reflect       {"engine": {"checked", "changed": [file]}, "rigTest": {"stale": [file]}}: the 리깅 tab's 반영:
                              the sources the engine's references were made from that changed since (engine/fixtures/
                              out/sources.json's hashes), and the files saved on the 리깅 테스트 that its page has not got
  POST /api/rig-test/build    {} -> {"stale": []}: the 리깅 테스트's page made again (build.py --page-only); the app: 404
  POST /api/rig-test/export   {"motion", "frames": [the page's drawing of each, SVG]} -> as /api/export/lottie: the
                              리깅 테스트's motion on the v2 outfits worn there, output/<YYYY-MM-DD_NN>/v2_<motion>.json
                              (export_rig_test; some seconds, up to 512 MB of body; the app has it too)
  POST /api/rig-test/export-data {"motion", "data"} -> as /api/export/lottie: the motion as data (v2_<motion>_data.json)
  POST /api/rig-test/avatar   {"selection", "motion"} -> {"frames", "skin", "layers"}: the face, hair, hats, glasses and
                              what is on the back and in the hands of 편집's avatar, by that motion, for the page to lay
                              on its bones (parts_v2_avatar; under a second)
  GET  /api/outfit-drafts     [시안: the tops, bottoms, shoes and socks uploaded as SVG (pipeline/outfit_drafts.py saved)]
  GET  /api/outfit-drafts/<key>?v=<version>  one version (the newest with no v): its state, its drawing, the places to look at
                              (a catalog's outfit made parts v2, "top001": its memos; /note, /memos and the page take it too)
  GET  /api/outfit-drafts/items  {"top/top001": how many memos}, the catalog's outfits with one
  POST /api/outfit-drafts     {"slot", "name", "svg"} | {"key", "svg"} (the next version) -> 202 a job with "key", "v": made
                              parts v2 and checked; /again {"key", "v"}: the same for a version cut off; /trash {"key"} -> the list
                              /note {"key", "v", "pose", "with", "ok"?, "memo"?} -> {"notes"}: a picture fine as it is, a memo on it;
                              /parts {"key", "v", "item", "pieces"} -> 202: its pieces changed (as PUT /api/rig-test/parts), checked again;
                              /confirm {"key", "v", "on"}: 확정, or taken back; /adopt {"key"} -> {"item"}: put in as the catalog's item
                              drawn the same (adopt_draft: git files written);
                              GET /memos?key=<key>: the memos and their drawings, a zip
                              (the app: 404; GET /rig_test/index.html?draft=<key>&v=<version>: the page with it in)
  GET  /api/motion-v2         [the 파츠 v2 motions made by words (motion_v2.saved)]
  POST /api/motion-v2/create  {"request", "previous"?: the motion on show} -> 202 a job (the AI's queue): its "result" is
                              {"motion", "fixes", "usage", "mode"}
  POST /api/motion-v2/save    {"motion", "label", "request", "name"?: over that one} -> its record, kept in user_motions/v2/
  GET  /api/motion-v2/trash   [{"id", "label", "trashed"}]
  POST /api/motion-v2/trash   {"do": "trash", "name"} | {"do": "restore" | "purge", "id"} -> {"motions", "trash"}
  PUT  /api/rig-test/hips     {"item": "bottom/<id>", "mode": "" | "match" | "half" | "orig"} -> written to
                              tools/pose_rig_lab/hip_widths.json (git: the page is built from it, docs/parts-v2.md);
                              the app answers it as a left-out feature's (the file is in its bundle)
  POST /api/checks            {"kind": "motions", "selection": {...}, "motions"?: [...]} or
                              {"kind": "acting", "selection": {...}, "script": {...}} -> a job (as /api/jobs) whose
                              "result" is pipeline/checks.py's: {"kind", "checked", "missing", "issues": [...]}
  POST /api/check-runs        {"groups": ["parts", "arm", "motions", "acting", "outline", "combo", "same"], "quick": bool, "items"?: [v2 outfit]} -> a job running
                              tools/check_all.py (the 점검 tab); its "result": {"run": id, ...}
  GET  /api/check-runs        [{"id", "started", "finished", "quick", "groups", "kept"}], newest first: the runs
                              (build/check_runs) and the ones kept (check_kept)
  GET  /api/check-runs/<id>   the run's summary.json, "ignored" as catalog/check_ignores.json says now; its pictures
                              are at /check-runs/<id>/images/<n>.png
  PUT  /api/check-runs/<id>/keep {"name"?} -> the run copied to check_kept/<id>/ under that name; DELETE: removed
  DELETE /api/check-kept      every kept run's copy removed -> {"removed": how many}
  PUT  /api/check-ignores     {"id": issue id, "ignored": bool, "note"?, "run"?} -> catalog/check_ignores.json (and
                              docs/check-checklist.md written again)
  PUT  /api/check-base        {"run": id, "id"?: issue id} -> {"saved": how many outfits}: the pictures the run drew of that
                              issue's outfit (no id: of every open one) kept as right (check_base/, tools/check_all.py approve)
  POST /api/engine-package    {"platforms": ["ios", "android"], "model": bool, "modelFile"?: bool} -> a job running
                              tools/engine_package.py (the 패키지 tab): the engine built for the apps and collected
                              into build/engine_package ("model": the acting model on iOS, the package that runs it
                              and, unless "modelFile" is false, its file); the job has "step" (its name) and
                              "fraction" as it goes, and the one already going is given back instead of a second
  GET  /api/engine-package    {"path", "platforms": {platform: {"at", "commit", "items", "seconds", "files"}}}: the
                              package as it was last made
  POST /api/acting            {"selection": {...}, "script": {"lines": [{"speaker": "bot", "text"}]},
                               "stream"?: {"cps": chars a second the answers come in}}; a line may carry
                              "voice": {"words": [{"start", "end"}], "levels": {"fps", "values"}} (a TTS: acting.voice_plan)
                              -> {"lottie", "beats", "lines", "duration", "missing", "emotions", "gestures"}: the script
                              acted by the avatar
                              (pipeline/acting.py), made on the spot; the items need their static fragments
  POST /api/acting/write      {"sample": id} -> {"lines": [{"speaker", "text"}], "tagged"}: a new monologue on the
                              sample's theme, written by the on-device model at $WRITER_URL (llama-server, the base
                              Qwen3.5-2B) and tagged by the acting model at $ACTING_URL (dialogue_writer.py); 503
                              without the writer
  POST /api/chat              {"me": selection, "other": selection, "messages": [{"who": "me"|"other", "text"}],
                               "rate"?: syllables a second} -> both avatars acting the chat, one saying a message
                              while the other listens: {"me": {"lottie", "missing"}, "other": {...}, "duration",
                              "lines": [{"who", "text", "blocked", "label", "t0", "t1", "chars"}]}; messages classified
                              by the acting model at $ACTING_URL (llama-server), else by the actor's rules.
                              A message may be a direction instead of a text ({"who", "direct": {...}}: acted
                              without words, acting.clean_direction).
                              Or a wait ({"wait": s}: no message for that long; both avatars do idle presets by
                              themselves, told as "idle": {who: [[s, preset]]}).
                              "gains"?: {"gaze", "head", "follow"}: the eyes and the head going farther, to compare
                              (acting.clean_gains; none: the acting as it is), told back as "gains".
                              "interruptAt"?: s the acting is interrupted at (both avatars go over to waiting over
                              "interruptBlend"? s; the animations are the moments around the cut alone:
                              "interrupted": {"at", "blend", "from"} too)
  GET  /api/chat/options     what a direction of the 채팅 tab is put together from: {"feelings", "looks", "heads",
                              "gestures", "marks"}, each {name: its name in Korean}; "places": each named look's
                              [x, y]; and the presets to start from
                              ("presets": catalog/direction_presets.json, "groups": their groups' names)
  GET  /api/rig/options      what the 리깅 tab offers (rig_pose.options): channels, feelings, marks, effects, gestures
  POST /api/rig               {"selection", "face", "feel", "look", "marks", "effects", "arms", "legs", "leg_limits",
                              "heart", "gesture",
                              "mode": "play" | "hold"} -> {"lottie", "missing", "frames", "made"}: a pose put
                              together by hand, played from rest into it and back (or held), on the avatar (rig_pose)
  POST /api/rig/package       {"selection"} -> the avatar's rig package (rig_package.build): the engine prototype
                              (catalog/rig_engine.js) draws and moves it in the browser
  GET  /api/rig/channels      the face's answer to each channel and feeling, sampled (rig_package.channel_tables)
  POST /api/chat/prepare      {"me": selection, "other": selection} -> {"made", "missing"}: both avatars' items made
                              (static look + talk) and rigged for the chat, back when ready (the 채팅 tab on entering)
  POST /api/export/lottie     {"motion": name, "lottie": {...}, "folder"?, "draftId"?} -> {"path", "folder",
                              "folderName", "bytes"}: a motion as
                              the 모션 tab plays it, saved as output/<YYYY-MM-DD_NN>/<motion>.json (the 모션 tab's
                              내보내기: its first motion makes the day's next folder, the rest name it in "folder"; at
                              most 64 MB); refused when iOS / Android would play it otherwise (lottie_compat).
                              The file's meta carries the motion it was made of: {"g": "avatar-studio",
                              "avatarStudio": {"format": 1, "name", "label", "kind", "motion": motion_data}}, found
                              by the server: the studio's motion of that name (none: no marker), or with "draftId"
                              the kept draft's motion ("name" null, its "label" the request's first 16 characters,
                              its "kind" the base's, else 동작; 400 for a draft not kept) and "motion" only a file name
  POST /api/timing            {"what", "ms", ...}: a step the page timed, into build/studio_timing.jsonl with the
                              server's own (every API request and its steps, every job): tools/timing_report.py
  GET  /api/motion-ai/settings the AI connection of 모션 만들기 (local_settings.ai_settings: {"mode", "keySet", "keyTail",
                              "claudeFound", "model", "effort", "maxTokens", "spentTodayUsd",
                              "spentTotalUsd"}; never the key)
  POST /api/motion-ai/settings {"mode"?, "apiKey"?, "model"?, "effort"?, "maxTokens"?} -> written to
                              .env.local and set in the server's environment (an empty apiKey keeps the key) -> the
                              settings as GET gives them
  POST /api/motion-create     {"request" (at most 2000 characters), "base"?: a motion's name, "images"?: [{"mediaType",
                              "data": base64, at most 5 MB}, at most 3], "style"?: "reuse" (default) | "new" (the designer's way
                              with graphics: motion_ai.STYLES), "fromDraft"?: a kept draft's id to go on from (its
                              own base is the base, a "base" sent with it is not read; its kept edit layer, never one
                              the body carries, is what the AI changes, its reasons emptied; 400 for a draft not
                              kept), "plan"?: the plan the designer settled on the card (motion_plan.clean_plan with
                              the base and the scope; 400 for one it refuses, and with motion_plan.plan_block's
                              sentence for one that cannot be made as it is: nothing to make, an ask with no way
                              picked, a way picked that adds a graphic; before the AI is paid), "scope"?:
                              {"mode": "all"} | {"mode": "parts", "parts": [...]} (motion_brief.clean_scope; 400
                              likewise), "area"?: {"anchor", "box"} (사용자 설정: the area the designer drew, in r
                              from the anchor; motion_brief.clean_area, 400 likewise; without a plan the AI is told
                              of it and the make's new graphics are brought into it), "mark"?: a mark of the 기호 box
                              (motion_brief.IMPORTABLE)}; a body with "brief" (the form before plans) is a 400 of
                              motion_plan.OLD_PLAN
                              -> a job (action "create", as /api/jobs: run
                              by a worker of its own, so the other jobs never wait behind it; 409 while a make or a
                              plan is going) asking the AI for the motion; its "result": {"draftId", "edit",
                              "fixes", "warnings", "usage", "note", "mode" (the connection's), "base", "style", "from"
                              (the draft it went on from or null), "graphics": [{"name", "anchor", "svg"}] (the
                              motion's graphics, drawn by the studio from the cleaned numbers; [] when none), "plan"
                              (the plan it was made from, with the designer's picks, removals and comments: what
                              이어서 고치기 opens as the card; null without one and for a draft kept before plans),
                              "candidates" and "checks" (of that plan, as /api/motion-plan gives them; {} without one),
                              "scope" (the parts compared in: the plan's items', else the scope's; [] the whole
                              motion), "outside": [{"part", "label", "why"}] (the parts changed outside them; [] when
                              none or no scope), "compare": {"draft": id} | {"base": name} | null (what it is
                              compared with), "area" (the area or null), "mark"}, the draft kept in
                              build/motion_drafts/<draftId>.json (the 50 newest;
                              one kept before these fields has none of them); "usage" on the job when the AI answered
                              (paid for) even if the answer could not be used
  POST /api/motion-plan       {"request", "base"?, "images"?, "style"?, "scope"?, "area"?, "mark"?, "fromDraft"? (as
                              /api/motion-create; the plan's new graphics seated in the area), "plan"? (the card's
                              plan to refine, with the designer's picks, removals and comments: 400 for one
                              clean_plan refuses), "planRequest"? (the request that plan was asked with; when it is
                              given and differs from "request" the AI is told it with the new one and the refined
                              plan is the AI's whole, else what has no comment comes back as the designer left it),
                              "selection"} -> a job (action "plan", the
                              make's queue: 409 while a make or a plan is going) asking the AI for the plan; its
                              "result": {"plan" (cleaned: its items those of the scope's parts), "fixes" (may carry
                              the AI's words: the page escapes them), "usage", "mode", "face": {"canvas", "r",
                              "anchors", "sizes"} (the selection's face, px; the sizes in r) or null, "fresh" (the
                              plan's graphics the base and the draft have not got), "checks": {graphic: [line]}
                              (motion_plan.plan_checks), "candidates": {graphic: [a data URL of an SVG per shape
                              candidate]} (motion_graphics.candidate_svg)}
  POST /api/motion-create/revert {"draftId", "part"} -> a new draft with that part put back as the draft compared
                              with had it (no AI, no job): a make's result with "usage" 0, "from" the draft,
                              "revertOf" the part; 400 "비교할 이전 시안이 없습니다" when there is nothing to compare
  POST /api/motion-create/face {"selection"} -> {"face" (as /api/motion-plan's), "parts": {part: [[x0, y0, x1, y1],
                              ...] canvas px}, "marks"}: the avatar's parts (motion_parts.FIXED) where they are drawn
                              at rest, each its pieces (the two eyes apart), for the area of 사용자 설정 (the parts it
                              covers); the marks the 기호 box brings in ({mark: {"label", "name", "anchor",
                              "shapes", "part"}}); 400 for a selection that is none or a face
                              the catalog has not got
  POST /api/motion-create/base-marks {"base"} -> {"marks": [mark, ...]}: the marks of motion_brief.IMPORTABLE the base
                              plays (in that order), for 편집 to pick one in the 기호 box; 400 for a base that is none
  GET  /api/export/work       {"motions": [{"name", "label"}], "groups": {"catalog": bool, "types": bool, "sets": n}}:
                              what 작업 내보내기 can hold, for its dialog to pick from (work_export_list)
  POST /api/export/work       {} or {"motions": [names], "groups": [catalog|types|sets]} (what was picked: work_pick) ->
                              {"path": "output/work-<YYYY-MM-DD_NN>.zip", "files": [the names in the zip]}: the
                              designer's work in one zip for the developers (the 「작업 내보내기」 button beside 「설정」,
                              the app and the repository's studio alike; the day's next number, taken by creating the file
                              so two at once take two): manifest.json {"app": $APP_VERSION, else the repository's short
                              commit hash, "" with none, "made": ISO time, "catalog": {"name": the version's folder,
                              "version"} or null with no version in use, "files": the names in the zip}, catalog/
                              accessory_parts.json, hair_motion.json and reviewed.json of the version in use (those
                              there), settings/motion_types.json (when saved: the data folder's copy), user_motions/*.json
                              and v2/*.json (not .trash/), sets/*.json. Never the API key or .env.local, the catalog and its assets,
                              the motions' pieces (rigged/) or the drafts (build/): what it reads is settings and motions
                              only. 400 in Korean for a file that cannot be read or written; JSON from this server's own
                              page only, as 모션 만들기's POSTs
  POST /api/import/work/check {"zip": a work zip in base64} -> {"manifest": {"app", "made"}, "catalog": {"zip",
                              "current", "same"}, "entries": [{"group": accessory|hair|type|motion|set, "key", "name",
                              "state": new|same|differs|copy|skip, "note"; a motion's copy of a file here that can be read also
                              "replaceable": true, "mine": my label}], "skipped": [names no work has]}: what
                              작업 가져오기 would take (work_import_plan), nothing written. Item settings only from a zip
                              made on the catalog version in use; 400 in Korean for a file that is no work zip
  POST /api/import/work       {"zip", "take": [keys of "differs" pieces to take], "skip": [motion keys to leave out],
                              "replace": [motion keys of "replaceable" copies]} -> {"added": {group: n}, "renamed":
                              [{"group", "from", "to"}], "replaced": [{"name", "trashId"}], "job": the items rigged
                              again or null, "deleteJob": the replaced motions' pieces deleted or null, "plan"}: the new
                              pieces and the copies (a motion or a set whose name is taken: u_x_2, id-2) written but the
                              motions skipped, the "differs" taken, a copy replaced comes in under its name with mine in
                              the trash (and my release mark); nothing else deleted or replaced (work_import_apply).
                              Both JSON from this server's own page only, as 모션 만들기's POSTs
  POST /api/motion-reimport/check {"lottie": a motion Lottie handed back (edited in After Effects)} -> {"label",
                              "kind", "name", "frames", "read": {"bones", "morphs", "opacity", "tints"}, "skipped",
                              "fixes", "notes", "changed", "replaceable": [{"name", "label"}], "changedSince"}: what
                              Lottie 다시 가져오기 reads of it (pipeline/lottie_reimport.py: compared with the avatar's
                              pieces composed again when the marker names them, else its bones alone), nothing written
  POST /api/motion-reimport/save  {"lottie", "as": "new" | "replace", "target"} -> {"name", "label", "trashId",
                              "deleteJob"}: kept as a new motion of mine or in place of mine (to the trash, its label,
                              kind kept, marked 테스트); 400 for nothing changed or no such motion of mine. Both JSON
                              from this server's own page only
  GET  /api/export/recent     {"exports": [{"path", "kind": folder|work, "at"}]}: the newest 10 exports (dated folders
                              and work zips), for 작업 ▾ (the path is what POST /api/export/reveal takes)
  POST /api/export/reveal     {"path": an export's "path" or "folder"} -> {"revealed": path}: that file shown selected in
                              the Finder (open -R), or that folder opened; only output/<YYYY-MM-DD_NN>, a <motion>.json /
                              .gif in it and output/work-<YYYY-MM-DD_NN>.zip, there (400 in Korean for any other path, one
                              gone, a computer that is no Mac);
                              JSON from this server's own page only, as 모션 만들기's POSTs. AVATAR_REVEAL_LOG (tests): the
                              command written to that file, not run
  POST /api/motion-create/import {"lottie": a Lottie} -> a Lottie that carries no studio marker (meta.avatarStudio) is
                              only for reference: {"reference": true, "label"}; one that carries its motion is a base:
                              {"base", "label", "known", "frames"?}: "known" true when it is a motion of the studio's
                              (the base is its name, nothing written), else the base is "import:<id>", kept in
                              build/motion_imports/<id>.json (the 20 newest) and taken as a "base" (or the base of a
                              kept draft) by every request above; a draft over it is saved as a motion made over none;
                              400 for a body that is no Lottie and a marker that cannot be read (body up to 24 MB)
  POST /api/motion-create/export-gif {"motion": name, "lottie": {...}, "folder"?} -> {"path", "folder", "folderName",
                              "bytes", "frames"}: the Lottie the maker's 「Lottie 내보내기」 sends, drawn frame by frame
                              (rlottie) and written as an animated GIF, output/<YYYY-MM-DD_NN>/<motion>.gif: at the
                              Lottie's frame rate (up to 50), looping for ever, on the preview's white, 400 px wide at most
                              (up to 300 frames); to share, with no motion in it (up to 64 MB of body; 400 in Korean for
                              a Lottie that cannot be a GIF)
  POST /api/lottie-release/check {"motions": [name, ...]} -> {"ok": [name], "blocked": [{"motion", "reason"}],
                              "unsupported": [{"motion", "reason"}], "items": n, "unsupportedItems": n, "toGenerate": n}:
                              which motions a Lottie 릴리즈 can make (lottie_release.check_motions: the definitions' verdict
                              alone; blocked: an arm comes in front of the body, unsupported: a designer's motion), how many
                              items it makes parts of and lists as not released, and how many of the first have pieces to
                              make (not current in the store: information for the confirmation, no verdict); 400 for a
                              motion that is no motion's or a list that is none. JSON from this server's own page only, as
                              모션 만들기's POSTs
  POST /api/lottie-release    {"motions": [name, ...]} -> a job (as /api/jobs, action "release", on the general queue) that
                              makes the motions' pieces for every item released (a generation: what is current is skipped,
                              the ones that fail are the job's "failures" and the list's "stale" / "failed"; message
                              「생성 n/m」) and then the folder (message 「조립 n/m」): its "result" {"path":
                              "output/<YYYY-MM-DD_NN>/lottie-release", "folder": "output/<YYYY-MM-DD_NN>", "folderName",
                              "summary": lottie_release.build_release's}, in a new dated folder each time (the one a
                              release.json is in is never written again). 400 (in Korean, a line for each motion, no job
                              made) when a motion is not "ok" in the check, 409 while a release is queued or running. The
                              environment variable AVATAR_RELEASE_ITEMS ("slot/item,slot/item", tests only) limits the items
  POST /api/export/data       {"items": [[slot, item], ...] | "all": true, "motions": [name, ...]} -> a job (action "data", the general
                              queue): the motions as the engine reads them, for those items alone (engine_bundle.py
                              --items, the designer motions whatever their mark), into a new output/<YYYY-MM-DD_NN>/data;
                              its "result" {"path", "folder", "folderName", "leftOut", "notRigged"}. 400 for a motion that
                              is none, 409 while one is going (the motion tab's 데이터 내보내기: run_data_export)
  POST /api/motion-create/preview {"draftId", "selection"} -> {"lottie", "frames", "missing", "made"}: the draft played on
                              the avatar (as /api/rig: its items made first); {"base", "selection"} with no draft: the
                              base as it is (the maker plays the base chosen while no draft is shown)
  GET  /api/motion-drafts     the 히스토리 tab's list of the kept drafts: {"works": [{"drafts": [{"id", "created",
                              "request" (its first 120 characters, one line), "base", "baseLabel", "plan" (whether it
                              was made from a plan), "savedAs" (the name it was saved as, or null), "graphics" (their
                              names), "from"}, ...]}, ...], "kept": DRAFTS_KEPT}: a work a first draft and every kept
                              draft gone on from it (by "from"; one whose "from" is not kept starts a work of its
                              own), its drafts in make order, the works newest first (by their newest draft); a file
                              that cannot be read is left out
  GET  /api/motion-drafts/<id> a kept draft's result as a make gives it (draft_result), with its "request", "savedAs"
                              and "created": what the 히스토리 tab opens in the maker's 이력; 400 for an id that is
                              none, 404 for a draft not kept or a file that cannot be read (read_draft's sentence)
  POST /api/item-motion/item  {"item"} -> what the 악세사리 · 바디템 tabs edit the item's own secondary motion with: its
                              saved settings as a plan among them (item_motion_info)
  POST /api/item-motion/preview {"item", "plan" or "rules", "selection", "alone"?} -> {"lottie", ..., "box"}: the item
                              moving by those settings on the face, skin and hair of the selection, or with "alone":
                              true by itself, cut to its area ("box", canvas px: item_box) (item_motion_preview)
  POST /api/item-motion/save  {"item", "plan" or "rules", "request"?, "from"?} -> the settings written to
                              the version folder's accessory_parts.json (a plan kept as a version of kind "save": "draftId")
                              and the item rigged again (item_motion_save); a plan with an ask whose way is not picked,
                              or a picked way that adds a part, is refused (item_plan.plan_block's sentence)
  POST /api/item-motion/plan  {"item", "request", "plan"?, "planRequest"?, "from"?} -> a job (one at a time with 모션
                              만들기's) asking the AI once for the item's plan (연출안), to refine the plan given
                              (run_item_plan); its result's "draftId" the version it was kept as (going on from "from")
  GET  /api/item-drafts       the item editor's versions by work (list_item_drafts: {"works": [{"drafts": [{"id",
                              "created", "request", "item", "slot", "slotLabel", "from", "kind", "catalogVersion"}]}],
                              "kept"}; "catalogVersion": the catalog version it was made in, None for one kept before)
  GET  /api/item-drafts/<id>  a kept version with its plan (read_item_draft); 400 for an id that is none, 404 for one
                              not kept (both GETs: 403 for an Origin that is not this server's own)
  POST /api/user-motions      {"action": "save", "draftId", "name": "u_...", "label", "kind": "동작"|"감정", "replace"?}
                              -> {"name", "label", "kind"} (the draft's file notes the name: "savedAs", its time
                              kept, so the drafts kept stay the same); {"action": "delete", "name"} -> {"deleted", "trashId", "job":
                              the delete job of its rigged fragments or null} (the file goes to the trash);
                              {"action": "trashed"} -> {"items": [{"id", "name", "label", "kind", "trashed"}]};
                              {"action": "restore", "id"} -> {"name"}; {"action": "purge", "id"} -> {"purged"};
                              {"action": "import", "data"} -> {"name"}; {"action": "mark", "names", "stage": "test"|"release"}
                              -> {"marked", "refused"} (태깅: mark_motions)
  GET  /api/user-motions/<name>/export  the motion's file (user_motions.export), for import elsewhere
                              (모션 만들기's requests above and the drafts' GETs: 403 for an Origin that is not this server's own, and their
                              POSTs 415 unless the body is said to be application/json: a page of another site must
                              not spend the team's key, delete a motion or write .env.local)
  GET  /lab/joints/           the 모아보기 tab's page (tools/joint_split/page.html), in a frame
  POST /api/lab/joints/package {"selection"} -> its rig package (tools/joint_split/export.package: every item rigged
                              on the spot, the limb joints)
  GET  /app-mode.js           `window.AVATAR_APP = {"version": $APP_VERSION or ""};` in the app (AVATAR_APP=1), else
                              `window.AVATAR_APP = null;`, and `window.AVATAR_ENGINE_BUILD = true|false;` (ENGINE_BUILD):
                              the page (catalog/viewer.html) reads it before its scripts

The 릴리즈 tab's 엔진 빌드 (GET/POST /api/engine-package) is hidden and refused (404 {"error": ENGINE_BUILD_OFF}) unless
AVATAR_ENGINE_BUILD=1 (./studio.sh --engine-build, or the line in .env.local); never in the app (no Rust build there).

The Mac app (AVATAR_APP=1, APP_MODE: read once, as the module is imported) leaves some features out: the 연기 group (액팅,
채팅), the 출시 group's 점검 (its 릴리즈 stays, without the 엔진 빌드), and the 움직임 group's 모아보기 (they need Node and
Chrome, the model servers or the Rust build). The page does not draw them (catalog/studio/main.js) and app_blocked answers their requests, whatever the method, 404
{"error": "앱에 없는 기능입니다"} before anything else is read (APP_LEFT_OUT):
  /api/acting*            액팅 (POST /api/acting, /api/acting/write)
  /api/chat*              채팅 (POST /api/chat, /api/chat/prepare, GET /api/chat/options)
  /api/models             the model servers' addresses, which 액팅 and 채팅 show and nothing else asks
  POST /api/joint-rules   {foldL, raiseL, raiseR, foldR, hipOut, hipIn, knee} (degrees: joint_rules.EDITABLE) -> the
                              리깅 tab's 관절 허용 범위 written to catalog/joint_rules.json and the server run again (restart) to
                              read them; 400 for a value out of range, 409 while a job goes. Not in the app (its bundle's file)
  POST /api/models/acting {"model", "adapter"?} -> 202: the acting model loading on a llama-server this studio starts
                              (액팅 · 채팅 「엔진 불러오기」, tools/model_loader.py; GET /api/models "load" says how it went);
                              400 for no such file, 409 while one loads or for a model the studio was started with
  /api/checks             the 점검 of the 아바타 tab and of the 액팅 tab (POST)
  /api/check-runs*, /api/check-kept, /api/check-ignores, /api/check-base, /check-runs/*   the 점검 tab and its pictures
  /api/engine-package     the 릴리즈 tab's 엔진 빌드
  /api/lab/*, /lab/*      모아보기 (POST /api/lab/joints/package, GET /lab/joints/)
and a POST /api/jobs of a kind of job the page would queue only from them (APP_LEFT_OUT_ACTIONS: "check", "checkall",
"package"). What the tabs that stay call is never refused: /api/jobs (generate, delete), /api/manifest, /api/sets,
/api/motion-types, /api/rig*, /api/motion-*, /api/item-*, /api/user-motions*, /api/export/*, /api/import/work*, /api/lottie-release*, /api/catalogs*, /api/timing
and the pages and files. Without AVATAR_APP nothing here is refused: the studio is as it was.
"""
import argparse
import base64
import binascii
import copy
import dataclasses
import datetime
import errno
import hashlib
import io
import json
import math
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
import uuid
import zipfile
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import numpy as np  # noqa: E402
from svgpathtools import parse_path  # noqa: E402

import accessories  # noqa: E402
import app_paths  # noqa: E402
import catalog_art  # noqa: E402
import catalog_rig  # noqa: E402
import catalog_store  # noqa: E402
import hair_motion  # noqa: E402
import hair_plan  # noqa: E402
import item_brief  # noqa: E402
import item_plan  # noqa: E402
import check_all  # noqa: E402
import engine_package  # noqa: E402
import face_channels  # noqa: E402
import local_settings  # noqa: E402
import lottie_compat  # noqa: E402
import lottie_release  # noqa: E402
import motion_ai  # noqa: E402
import motion_brief  # noqa: E402
import motion_data  # noqa: E402
import motion_edit  # noqa: E402
import motion_graphics  # noqa: E402
import motion_parts  # noqa: E402
import motion_plan  # noqa: E402
import motion_style  # noqa: E402
import motion_types  # noqa: E402
import motion_v2  # noqa: E402
import outfit_drafts  # noqa: E402
import regions  # noqa: E402
import user_motions  # noqa: E402
from catalog_model import Catalog  # noqa: E402
from svg_to_lottie import cubic_at, load_svg_paths, segment_to_cubic  # noqa: E402

CATALOG_DIR = ROOT / "catalog"
PIPELINE_DIR = ROOT / "pipeline"
SETS_DIR = Path(os.environ.get("AVATAR_SETS_DIR") or app_paths.data_path("sets"))  # env: a separate folder (tests)
SET_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
SET_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
MAX_BODY = 1 << 20
LOG_LINES = 200
OUTPUT_DIR = Path(os.environ.get("AVATAR_OUTPUT_DIR") or app_paths.data_path("output"))  # env: a separate folder (tests)
RIG_TEST_FRAMES = 301  # a motion of the 리깅 테스트 (10 seconds; its longest is far under)
RIG_TEST_EXPORT_MAX = 512 << 20  # its frames as the page draws them (a checked skirt: 1 MB a frame)
MAX_EXPORT = 64 << 20  # a Lottie exported (a knit skirt flaring with the legs was 18 MB)
MOTION_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
# 모션 만들기: the drafts (each one the AI made, before it is saved) and what a request may carry
DRAFTS_DIR = Path(os.environ.get("AVATAR_MOTION_DRAFTS_DIR") or app_paths.data_path("build", "motion_drafts"))
DRAFTS_KEPT = 50
# the item editor's versions (이력): each plan asked, refined or saved of an item (keep_item_draft), the newest kept
ITEM_DRAFTS_DIR = Path(os.environ.get("AVATAR_ITEM_DRAFTS_DIR") or app_paths.data_path("build", "item_drafts"))
ITEM_DRAFTS_KEPT = 50
DRAFT_ID = re.compile(r"[0-9a-f]{12}")
# a Lottie handed in that carries its motion (MARKER_KEY) is the base of a make: kept here under `import:<id>`, the
# IMPORTS_KEEP newest (import_lottie, base_motion)
IMPORTS_DIR = Path(os.environ.get("AVATAR_MOTION_IMPORTS_DIR") or app_paths.data_path("build", "motion_imports"))
IMPORTS_KEEP = 20
IMPORT_BASE = re.compile(r"import:[0-9a-f]{16}")
IMPORT_LABEL_MAX = user_motions.LABEL_MAX   # a marker's label's characters (a motion saved is held to it: studio_marker)
IMPORT_FRAMES_MAX = 600        # a marker's motion's frames (the longest motion of the studio's has 120)
CREATE_REQUEST_MAX = 2000      # a request's characters
CREATE_BODY_MAX = 24 << 20     # a request with its reference images (3 of 5 MB, base64)
USER_MOTION_BODY_MAX = 16 << 20  # a motion file imported (every frame in it)
LOGGED_REQUEST = 80            # a request's characters a job's label (and so its log and timing line) shows

# ---------------------------------------------------------------- timing: how long each thing took
# One JSON line per request, job and step of the page ({"at", "what", "ms", ...}) in build/studio_timing.jsonl, and
# on the console: where the time goes when a motion, an acting or a pose is made (tools/timing_report.py reads it).
TIMING_LOG = Path(os.environ.get("AVATAR_TIMING_LOG") or app_paths.data_path("build", "studio_timing.jsonl"))
timing_lock = threading.Lock()
_stages = threading.local()  # the steps of the request this thread is answering: {name: ms}


def timing(what, ms, **info):
    line = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "what": what, "ms": round(ms, 1), **info}
    try:
        with timing_lock:
            TIMING_LOG.parent.mkdir(parents=True, exist_ok=True)
            with TIMING_LOG.open("a") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass  # (the log is a help, not the work)
    print(f"[timing] {what} {ms / 1000:.2f}s " + " ".join(f"{k}={v}" for k, v in info.items()), flush=True)


class stage:
    """with stage("compose"): ... adds the block's time to the request's steps (logged with the request)."""

    def __init__(self, name):
        self.name = name

    def __enter__(self):
        self.t = time.time()

    def __exit__(self, *exc):
        steps = getattr(_stages, "steps", None)
        if steps is not None:
            steps[self.name] = round(steps.get(self.name, 0) + (time.time() - self.t) * 1000, 1)


jobs = {}                 # id -> job dict
job_order = []            # ids, oldest first
work = queue.Queue()
# 모션 만들기's jobs: a queue and a worker of their own (create_worker), as asking the AI may take minutes (claude -p up
# to 15) and the other tabs' jobs (a generation, the items the acting or a pose needs) must not wait behind it
create_work = queue.Queue()
lock = threading.Lock()

store_info_lock = threading.Lock()
_store_info_cache = {"mtime": None, "data": None}
sets_lock = threading.Lock()
motion_types_lock = threading.Lock()


# ---------------------------------------------------------------- saved sets: sets/<id>.json
def clean_set(set_id, body):
    """A saved set as it is kept in sets/<id>.json; ValueError when it is not one."""
    if not isinstance(set_id, str) or not SET_ID.fullmatch(set_id):
        raise ValueError("set id: letters, digits, - and _ only (at most 64)")
    if not isinstance(body, dict):
        raise ValueError("a set must be a JSON object")
    selection = body.get("selection")
    if not isinstance(selection, dict) or not all(
            isinstance(k, str) and len(k) <= 64 and (v is None or (isinstance(v, str) and len(v) <= 128))
            for k, v in selection.items()):
        raise ValueError("selection must be {slot: item id or null}")
    created = body.get("createdAt")
    if not isinstance(created, (int, float)) or isinstance(created, bool):
        created = int(time.time() * 1000)
    return {"id": set_id, "name": str(body.get("name") or "").strip()[:40] or "세트", "createdAt": created,
            "catalogVersion": str(body.get("catalogVersion") or "")[:32], "selection": selection}


def list_sets():
    """Every readable set in sets/, oldest first (a broken file is skipped)."""
    out = []
    for path in SETS_DIR.glob("*.json") if SETS_DIR.exists() else []:
        try:
            out.append(clean_set(path.stem, json.loads(path.read_text())))
        except (OSError, ValueError):  # json.JSONDecodeError is a ValueError
            continue
    return sorted(out, key=lambda s: (s["createdAt"], s["id"]))


def save_set(set_id, body):
    data = clean_set(set_id, body)
    with sets_lock:
        SETS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = SETS_DIR / f".{set_id}.json.tmp"
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
        tmp.replace(SETS_DIR / f"{set_id}.json")
    return data


def delete_set(set_id):
    if not isinstance(set_id, str) or not SET_ID.fullmatch(set_id):
        raise ValueError("set id: letters, digits, - and _ only (at most 64)")
    with sets_lock:
        path = SETS_DIR / f"{set_id}.json"
        if not path.exists():
            return False
        path.unlink()
        return True


# ---------------------------------------------------------------- 내보내기: a motion saved as a Lottie
EXPORT_FOLDER = re.compile(r"\d{4}-\d{2}-\d{2}_\d{2,3}")  # 2026-11-10_01: a day's exports numbered
# Every Lottie the studio writes carries the motion it was made of, in its "meta" (next to "g": "avatar-studio"), so a
# file exported earlier can be the base of a new motion. The page never says which motion that is: the server finds it
# (by the file's name, or by the kept draft the page names) and writes it.
MARKER_KEY = "avatarStudio"
MARKER_FORMAT = 1
DRAFT_LABEL_MAX = 16  # a draft's characters in the marker's label: the start of its request
LABEL_BARRED = ("Cc", "Cs", "Zl", "Zp")  # the categories of the characters a marker's label may not have (read_marker)


def export_denied():
    """What an export the Mac does not let the studio write answers (a PermissionError: the app's exports are in
    ~/Documents, which macOS has the user allow, EPERM till then): what to turn on and where. The folder only is named."""
    return (f"내보내기 폴더({OUTPUT_DIR})에 쓸 수 없습니다. 시스템 설정 → 개인정보 보호 및 보안 → 파일 및 폴더에서 "
            "Avatar Studio의 '문서 폴더'를 켜 주세요.")


def make_output_dir():
    """OUTPUT_DIR made if it is not there. ValueError, Korean: export_denied for a folder the Mac does not let the studio
    make, the reason for another failure (a full disk)."""
    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        raise ValueError(export_denied()) from None
    except OSError as e:
        raise ValueError(f"내보내기 폴더({OUTPUT_DIR})를 만들지 못했습니다: {e.strerror or e}") from None


def export_folder(folder=None, today=None):
    """The output/ folder a 내보내기 writes into: the one named (an earlier motion of the same 내보내기 made it; it
    must be one of these names and be there), else a new one, today's date and the day's next number (_01, _02...).
    ValueError for a name that is not one, and for a folder that cannot be made (make_output_dir's)."""
    if folder is not None:
        if not isinstance(folder, str) or not EXPORT_FOLDER.fullmatch(folder) or not (OUTPUT_DIR / folder).is_dir():
            raise ValueError("folder: 이번 내보내기에서 먼저 만든 폴더(YYYY-MM-DD_NN)가 아닙니다")
        return folder
    day = (today or datetime.date.today()).isoformat()
    make_output_dir()
    for n in range(1, 1000):
        name = f"{day}_{n:02d}"
        try:
            (OUTPUT_DIR / name).mkdir()  # (made, not checked: two 내보내기 at once take two numbers)
            return name
        except FileExistsError:
            continue
        except PermissionError:
            raise ValueError(export_denied()) from None
        except OSError as e:
            raise ValueError(f"내보내기 폴더({OUTPUT_DIR / name})를 만들지 못했습니다: {e.strerror or e}") from None
    raise ValueError(f"{day}: 오늘 내보내기 폴더가 너무 많습니다")


def import_label(label):
    """`label` as read_marker takes a label, or "" when nothing is left of it: a line break or a tab a blank, any other
    control character gone (LABEL_BARRED), the blanks at the ends cut off, at most IMPORT_LABEL_MAX characters. A label of a
    motion saved before the length was held to, or a draft's (the start of its request, which may have a control
    character in it), is not the studio's to refuse when it hands the motion out."""
    if not isinstance(label, str):
        return ""
    kept = "".join((" " if c.isspace() else "") if unicodedata.category(c) in LABEL_BARRED else c for c in label)
    return kept.strip()[:IMPORT_LABEL_MAX].strip()


def studio_marker(motion, name, label, kind, avatar=None):
    """What a Lottie carries in meta[MARKER_KEY]: the motion as plain data (motion_data), under the name it has in the
    studio (None for a draft, which has none yet), its label and its kind (동작 | 감정). The label is one the import
    takes (import_label): the motion's name, else "모션", when nothing is left of it. Whatever the studio writes, it reads.
    avatar: {"selection", "stamp"} of a 모션 탭 export (the avatar it was composed for and catalog_rig.compose_stamp),
    so Lottie 다시 가져오기 can compose the original again; no key without one (MARKER_FORMAT stays: a key more)."""
    label = import_label(label) or import_label(name) or import_label(motion.name) or "모션"
    marker = {"format": MARKER_FORMAT, "name": name, "label": label, "kind": kind,
              "motion": motion_data.motion_to_data(motion)}
    if avatar is not None:
        marker["avatar"] = avatar
    return marker


AVATAR_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")   # a slot's or an item's id in a marker's avatar
STAMP = re.compile(r"[0-9a-f]{16}")


def read_marker_avatar(marker):
    """The marker's avatar ({"selection": {slot: item id or None}, "stamp"}: studio_marker), or None when it has none
    or one of another shape (then the Lottie is read as an older one, its bones alone: never refused for it)."""
    avatar = marker.get("avatar") if isinstance(marker, dict) else None
    if not isinstance(avatar, dict) or set(avatar) != {"selection", "stamp"}:
        return None
    selection, stamp = avatar["selection"], avatar["stamp"]
    if not isinstance(stamp, str) or not STAMP.fullmatch(stamp) or not isinstance(selection, dict) \
            or not all(isinstance(k, str) and AVATAR_ID.fullmatch(k)
                       and (v is None or isinstance(v, str) and AVATAR_ID.fullmatch(v))
                       for k, v in selection.items()):
        return None
    return {"selection": dict(selection), "stamp": stamp}


def export_avatar(body, motion_name):
    """The avatar of a 모션 탭 export's marker: the body's "selection" (ValueError for one that is no {slot: id or
    null}) and the stamp of its pieces; None for no selection, or when the motion is not made for it (no stamp).
    An avatar the marker cannot carry (an id read_marker_avatar would refuse) or whose stamp cannot be made is left
    out of the marker, never the export: the file is then read back as an older one."""
    if "selection" not in body:
        return None
    selection = clean_selection(body["selection"], "selection")
    if not all(AVATAR_ID.fullmatch(k) and (v is None or AVATAR_ID.fullmatch(v)) for k, v in selection.items()):
        return None
    try:
        stamp = catalog_rig.compose_stamp(Catalog(), selection, motion_name)
    except (KeyError, ValueError, TypeError, OSError):
        return None
    return None if stamp is None else {"selection": dict(selection), "stamp": stamp}


def export_marker(body, file_name):
    """The marker for an export body, from what the studio has (never from what the page sent): the kept draft named by
    "draftId" (ValueError, Korean, for one that is not a draft kept: read_draft), else the studio's motion of the name
    `file_name`, or None when there is none (the endpoint has always taken any name). A draft's label is the start of
    its request (its blanks one space, its control characters gone; the file name when it has no words) and its kind its
    base motion's, else 동작. Every label is one read_marker takes (studio_marker)."""
    labels = catalog_rig.motion_labels()
    if "draftId" in body:
        draft, made = read_draft(body["draftId"])
        base, request = draft.get("base"), draft.get("request")
        kind = labels[base][0] if isinstance(base, str) and base in labels else "동작"
        words = import_label(" ".join(request.split()))[:DRAFT_LABEL_MAX].strip() if isinstance(request, str) else ""
        return studio_marker(made, None, words or file_name, kind)
    made = catalog_rig.all_motions().get(file_name)
    if made is None:
        return None
    kind, label = labels.get(file_name, ("동작", file_name))
    return studio_marker(made, file_name, label, kind, export_avatar(body, file_name))


def export_body(body):
    """(motion, Lottie) of the body of an export (a Lottie file's or a GIF's), ValueError for one that has a name that is
    no file name or a Lottie that is none."""
    if not isinstance(body, dict):
        raise ValueError("JSON object expected")
    motion, data = body.get("motion"), body.get("lottie")
    if not isinstance(motion, str) or not MOTION_NAME.fullmatch(motion):
        raise ValueError("motion: letters, digits, - and _ only (at most 64)")
    if not isinstance(data, dict) or not isinstance(data.get("layers"), list) or not data["layers"] \
            or not all(isinstance(data.get(k), (int, float)) for k in ("fr", "op", "w", "h")):
        raise ValueError("lottie: a Lottie animation (fr, op, w, h and its layers) expected")
    return motion, data


def export_lottie(body):
    """A motion the 모션 tab composed (as it plays it), written to output/<YYYY-MM-DD_NN>/<motion>.json: the first motion
    of a 내보내기 makes the folder (export_folder), the rest of it name that folder. The file carries the motion it was
    made of in its meta (studio_marker, found by export_marker: the studio's motion of that name, or the kept draft
    "draftId" names, whose file name is then only a name); a name that is no motion's is written as it came, without
    a marker (one the page made up is left out)."""
    motion, data = export_body(body)
    off = lottie_compat.problems(data)  # (what iOS / Android would play otherwise: not written)
    if off:
        raise ValueError("iOS·Android에서 다르게 재생될 부분이 있어 저장하지 않았습니다: " + "; ".join(off))
    marker = export_marker(body, motion)  # (before the folder is made: a draft that is none leaves no empty one)
    lottie = {**data, "nm": motion}
    meta = data.get("meta")
    if marker is not None:  # (the page's meta kept; its "g" and its own marker are replaced)
        lottie["meta"] = {**(meta if isinstance(meta, dict) else {}), "g": "avatar-studio", MARKER_KEY: marker}
    elif isinstance(meta, dict) and MARKER_KEY in meta:
        lottie["meta"] = {k: v for k, v in meta.items() if k != MARKER_KEY}
    return write_lottie(motion, lottie, body.get("folder"))


def write_lottie(motion, lottie, folder=None):
    """The Lottie written to output/<folder>/<motion>.json (no folder: the day's next one, export_folder) -> {"path",
    "folder", "folderName", "bytes"}."""
    made = folder is None
    folder = export_folder(folder)
    out = OUTPUT_DIR / folder
    text = json.dumps(lottie, ensure_ascii=False, separators=(",", ":"))
    tmp = out / f".{motion}.json.tmp"
    try:
        tmp.write_text(text)
        tmp.replace(out / f"{motion}.json")
    except OSError as e:  # (no half file, and no empty dated folder of a 내보내기 that wrote nothing)
        tmp.unlink(missing_ok=True)
        if made:
            try:
                out.rmdir()  # (only when empty)
            except OSError:
                pass
        raise ValueError(export_denied() if isinstance(e, PermissionError)
                         else f"{motion}.json을 {OUTPUT_DIR.name}/{folder}에 쓰지 못했습니다") from None
    return {"path": f"{OUTPUT_DIR.name}/{folder}/{motion}.json", "folder": f"{OUTPUT_DIR.name}/{folder}",
            "folderName": folder, "bytes": len(text.encode())}


rig_test_state, rig_test_lock = {"rigs": {}, "head_box": None}, threading.Lock()


def rig_test_avatar(body):
    """POST /api/rig-test/avatar {"selection", "motion"} -> parts_v2_avatar.avatar."""
    if not isinstance(body, dict):
        raise ValueError("요청은 JSON 객체여야 합니다")
    selection, name = clean_draft_selection(body.get("selection")), body.get("motion")
    motion = catalog_rig.all_motions().get(name) if isinstance(name, str) else None
    if motion is None:
        raise ValueError("motion: 모르는 모션입니다")
    import parts_v2_avatar
    catalog = Catalog()
    with rig_test_lock:
        if rig_test_state["head_box"] is None:
            rig_test_state["head_box"] = catalog_rig.reference_head_box(catalog)
        return parts_v2_avatar.avatar(catalog, selection, motion, rig_test_state["head_box"], rig_test_state["rigs"])


def export_rig_test(body):
    """POST /api/rig-test/export {"motion", "frames"}: a motion of the 리깅 테스트 page (파츠 v2), each frame as the
    page draws it, made one Lottie (parts_v2_lottie) and written as v2_<motion>.json -> as write_lottie. It carries no
    marker: the studio's own motions are v1's, and one of the same name is not what is drawn here."""
    if not isinstance(body, dict):
        raise ValueError("JSON object expected")
    motion, frames = body.get("motion"), body.get("frames")
    if not isinstance(motion, str) or not MOTION_NAME.fullmatch(f"v2_{motion}"):
        raise ValueError("motion: letters, digits, - and _ only (at most 61)")
    if not isinstance(frames, list) or not 2 <= len(frames) <= RIG_TEST_FRAMES \
            or not all(isinstance(f, str) for f in frames):
        raise ValueError(f"frames: 2 to {RIG_TEST_FRAMES} of them expected")
    import parts_v2_lottie
    lottie = parts_v2_lottie.build(frames, f"v2_{motion}")
    off = lottie_compat.problems(lottie)
    if off:
        raise ValueError("iOS·Android에서 다르게 재생될 부분이 있어 저장하지 않았습니다: " + "; ".join(off))
    return write_lottie(f"v2_{motion}", lottie)


def export_rig_test_data(body):
    """POST /api/rig-test/export-data {"motion", "data"}: the same motion as the engine's worn body (the page's motionData:
    the body's drawing a frame, where the head goes; parts_v2_body), written as v2_<motion>_data.json -> as write_lottie."""
    motion, data = (body.get("motion"), body.get("data")) if isinstance(body, dict) else (None, None)
    if not isinstance(motion, str) or not MOTION_NAME.fullmatch(f"v2_{motion}_data"):
        raise ValueError("motion: letters, digits, - and _ only (at most 56)")
    import parts_v2_body
    return write_lottie(f"v2_{motion}_data", parts_v2_body.build(data))


# ---------------------------------------------------------------- 내보내기: a motion saved as a GIF to share
GIF_BACKGROUND = (255, 255, 255)  # what the avatar is laid on: the preview's own background (.frame in viewer.html, #fff); a GIF has no see-through
GIF_MAX_WIDTH = 400   # px: a wider canvas is scaled down to this (aspect kept), a GIF to share being small
GIF_MAX_FRAMES = 300  # the maker's longest motion has 120
GIF_MAX_FPS = 50      # a GIF's delay is whole 1/100 s: above this a frame gets 1/100 s, which a browser plays as 1/10
GIF_MAX_SIDE = 4096   # px of the Lottie's canvas (it is drawn at that size before it is scaled)
GIF_NOT_DRAWN = "Lottie를 그리지 못했습니다"  # what the page is told when drawing fails (the cause is in the server's log)


def gif_delays(frames, fr):
    """The delay of each of `frames` frames at `fr` a second, in ms. A GIF counts in whole 1/100 s, so the frame ends are
    rounded to them and the delays are the differences (30 fps runs 30 30 40 ms...): every frame at 1/100 s rounded
    would run 10 % fast at 30 fps."""
    ends = [round(100 * i / fr) for i in range(frames + 1)]
    return [10 * (ends[i + 1] - ends[i]) for i in range(frames)]


def gif_frames(data):
    """Every frame of the Lottie, 0 .. op-1, as the GIF shows it: drawn by rlottie at the Lottie's canvas, laid on
    GIF_BACKGROUND, scaled to GIF_MAX_WIDTH if wider (LANCZOS), each with a palette of its own (Pillow's adaptive one).
    ValueError, in Korean, for a Lottie that cannot be a GIF."""
    ip, op, fr = data.get("ip", 0), data["op"], data["fr"]
    if not isinstance(ip, (int, float)) or not 0 < fr <= GIF_MAX_FPS \
            or not all(isinstance(data[k], (int, float)) and 0 < data[k] <= GIF_MAX_SIDE for k in ("w", "h")):
        raise ValueError(f"lottie: GIF로 만들 수 없는 Lottie입니다 (초당 {GIF_MAX_FPS}프레임, 캔버스 {GIF_MAX_SIDE}px까지)")
    if not 1 <= op - ip < GIF_MAX_FRAMES + 0.5:  # (rounds to 1..GIF_MAX_FRAMES; a number that is none, NaN or infinite fails it too)
        raise ValueError(f"lottie: GIF는 1~{GIF_MAX_FRAMES}프레임까지 만들 수 있습니다 (이 모션은 {op - ip:g}프레임)")
    frames = round(op - ip)
    try:
        from PIL import Image, ImageChops
        from rlottie_python import LottieAnimation
    except ImportError:
        raise ValueError("GIF를 그리는 도구(rlottie_python, Pillow)가 설치되어 있지 않습니다") from None
    try:
        animation = LottieAnimation.from_data(json.dumps(data, separators=(",", ":")))
    except Exception:  # noqa: BLE001 - what the page is told is below: the trace goes to the server's log only
        traceback.print_exc()
        raise ValueError(GIF_NOT_DRAWN) from None
    if not animation.animation_p:  # (a Lottie rlottie cannot read gives no error, only an empty picture: nothing to trace)
        raise ValueError(GIF_NOT_DRAWN)
    try:
        out = []
        for n in range(frames):
            drawn = animation.render_pillow_frame(frame_num=n)  # (premultiplied: its colours are as strong as their alpha lets them be)
            r, g, b, alpha = drawn.split()
            behind = Image.new("RGB", drawn.size, GIF_BACKGROUND)
            see_through = ImageChops.invert(alpha)
            flat = ImageChops.add(Image.merge("RGB", (r, g, b)),
                                  ImageChops.multiply(behind, Image.merge("RGB", (see_through,) * 3)))
            if flat.width > GIF_MAX_WIDTH:
                flat = flat.resize((GIF_MAX_WIDTH, max(1, round(flat.height * GIF_MAX_WIDTH / flat.width))), Image.LANCZOS)
            out.append(flat.convert("P", palette=Image.Palette.ADAPTIVE))
    except Exception:  # noqa: BLE001 - not a thing the designer can fix: no trace or path for the page, the trace in the log
        traceback.print_exc()
        raise ValueError(GIF_NOT_DRAWN) from None
    return out


def export_gif(body):
    """A motion the 모션 tab composed (as it plays it), written as an animated GIF to output/<YYYY-MM-DD_NN>/<motion>.gif
    (the folder as export_lottie makes it): every frame of the Lottie at its frame rate, looping for ever, on
    GIF_BACKGROUND. It is only to share and to look at: it carries no motion, so the studio cannot take it in again. The
    Lottie is what the page sent for export_lottie, but need not be what iOS / Android play (lottie_compat is not asked).
    -> {"path", "folder", "folderName", "bytes", "frames"}."""
    motion, data = export_body(body)
    made = body.get("folder") is None
    folder = None if made else export_folder(body["folder"])  # (a folder that is none is refused before any frame is drawn)
    drawn = gif_frames(data)  # (before a new folder is made: a Lottie that cannot be drawn leaves no empty one)
    delays = gif_delays(len(drawn), data["fr"])
    folder = folder or export_folder()
    out = OUTPUT_DIR / folder
    tmp = out / f".{motion}.gif.tmp"
    try:
        drawn[0].save(tmp, format="GIF", save_all=True, append_images=drawn[1:], loop=0, optimize=True,
                      duration=delays if len(delays) > 1 else delays[0])
        size = tmp.stat().st_size
        tmp.replace(out / f"{motion}.gif")
    except (OSError, ValueError) as e:  # (no half file, and no empty dated folder of a 내보내기 that wrote nothing)
        tmp.unlink(missing_ok=True)
        if made:
            try:
                out.rmdir()  # (only when empty)
            except OSError:
                pass
        raise ValueError(export_denied() if isinstance(e, PermissionError)
                         else f"{motion}.gif를 {OUTPUT_DIR.name}/{folder}에 쓰지 못했습니다") from None
    return {"path": f"{OUTPUT_DIR.name}/{folder}/{motion}.gif", "folder": f"{OUTPUT_DIR.name}/{folder}",
            "folderName": folder, "bytes": size, "frames": len(drawn)}


# ---------------------------------------------------------------- 작업 내보내기: the designer's work in one zip
WORK_ZIP = re.compile(r"work-\d{4}-\d{2}-\d{2}_\d{2,3}\.zip")  # work-2026-11-24_01.zip: a day's work exports numbered


def repository_commit():
    """The repository's short commit hash; "" when it has none to say: the app has no .git (a git above its folder is
    not its own), and a computer may have no git program."""
    if not (ROOT / ".git").exists():
        return ""
    try:
        done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def work_files(version):
    """[(name in the zip, file)] of the designer's work that is there, in the zip's order: the item settings of the
    catalog version folder `version` (None: no version in use), the motion-type setting the studio saved (motion_types:
    with an AVATAR_DATA_DIR the data folder's copy, there once a save made it), the motions made (user_motions/*.json,
    파츠 v2's in v2/: the trash is a folder of its own) and the sets. Settings and motions only: nothing here can hold the API key. A
    motion's or a set's file that is a symbolic link is left out (it may point at any file, .env.local among them)."""
    found = []
    if version is not None:
        found += [(f"catalog/{name}", version / name) for name in (*catalog_store.SETTINGS, catalog_store.REVIEWED)]
    found.append(("settings/motion_types.json", motion_types._files()[1]))  # (the file the studio saves it to)
    if app_paths.in_app_data():  # (from a checkout the outfits' values are git's own files)
        found.append(("outfits/outfit_values.json", outfits_file()))
    found += [(f"user_motions/{path.name}", path) for path in sorted(user_motions.USER_MOTIONS_DIR.glob("*.json"))
              if not path.is_symlink()]
    found += [(f"user_motions/v2/{path.name}", path) for path in sorted(motion_v2.folder().glob("*.json"))
              if motion_v2.NAME.fullmatch(path.stem) and not path.is_symlink()]
    found += [(f"sets/{path.name}", path) for path in sorted(SETS_DIR.glob("*.json")) if not path.is_symlink()]
    return [(name, path) for name, path in found if path.is_file()]


def version_number(version):
    """The catalog version (meta.json's "version", as the master catalog names it) of a version folder; "" when unknown."""
    try:
        number = json.loads((version / "meta.json").read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        number = None
    return number if isinstance(number, str) else ""


def work_zip_file(today=None):
    """(name, the file open for writing) of the day's next work zip: work-<YYYY-MM-DD>_01.zip, _02... Created, not
    checked for (export_folder's rule): two exports at once take two numbers. ValueError, Korean, when the day has 999,
    and for a folder the zip cannot be made in (export_denied when the Mac does not let the studio write there)."""
    day = (today or datetime.date.today()).isoformat()
    make_output_dir()
    for n in range(1, 1000):
        name = f"work-{day}_{n:02d}.zip"
        try:
            return name, open(OUTPUT_DIR / name, "xb")
        except FileExistsError:
            continue
        except PermissionError:
            raise ValueError(export_denied()) from None
        except OSError:
            raise ValueError(f"{name}을(를) {OUTPUT_DIR.name}에 쓰지 못했습니다") from None
    raise ValueError(f"{day}: 오늘 작업 내보내기가 너무 많습니다")


WORK_PICK_GROUPS = {"catalog": "catalog/", "types": "settings/", "outfits": "outfits/", "sets": "sets/"}  # a group picked -> its files' folder


def work_version():
    """The catalog version folder in use whose item settings the work holds; None for none (a folder that is no loaded
    version, as the tests' own catalog: there is none to name)."""
    version = catalog_store.active()
    return version if version is not None and catalog_store.is_version(version) else None


def work_export_list():
    """GET /api/export/work: what 작업 내보내기 can hold (work_files), for its dialog: {"motions": [{"name", "label"}] in the
    zip's order (label: the file's, "" when it has none or cannot be read), "groups": {"catalog": any item setting,
    "types": the motion-type setting, "outfits": the outfits' values the app saved, "sets": how many}}."""
    files = work_files(work_version())
    motions = []
    for name, path in files:
        if not name.startswith("user_motions/"):
            continue
        try:
            label = json.loads(path.read_text(encoding="utf-8")).get("label")
        except (OSError, ValueError, AttributeError):
            label = None
        motions.append({"name": path.stem, "label": label.strip()[:40] if isinstance(label, str) else ""})
    return {"motions": motions, "groups": {"catalog": any(n.startswith("catalog/") for n, _ in files),
                                           "types": any(n.startswith("settings/") for n, _ in files),
                                           "outfits": any(n.startswith("outfits/") for n, _ in files),
                                           "sets": sum(n.startswith("sets/") for n, _ in files)}}


def work_pick(body):
    """What the export dialog picked ({"motions": [names], "groups": [WORK_PICK_GROUPS' keys]}), or None for everything
    (a body with neither, as before the dialog). ValueError, Korean, for a list of the wrong form and for nothing picked."""
    if not isinstance(body, dict) or ("motions" not in body and "groups" not in body):
        return None
    motions, groups = body.get("motions", []), body.get("groups", [])
    if not isinstance(motions, list) or not all(isinstance(m, str) for m in motions):
        raise ValueError("motions: 모션 이름의 목록이어야 합니다")
    if not isinstance(groups, list) or not all(isinstance(g, str) and g in WORK_PICK_GROUPS for g in groups):
        raise ValueError("groups: catalog, types, outfits, sets 중에서 고른 목록이어야 합니다")
    if not motions and not groups:
        raise ValueError("내보낼 것을 하나 이상 고르세요")
    return {"motions": motions, "groups": groups}


def picked_files(files, pick):
    """work_files' [(name, file)] with what was picked only (pick None: all). ValueError, Korean, for a motion picked that
    is not among them (a name is said only when it is a motion's name, never a path)."""
    if pick is None:
        return files
    there, keep = {name for name, _ in files}, set()
    for motion in pick["motions"]:
        v2 = bool(motion_v2.NAME.fullmatch(motion))
        file, is_name = f"user_motions/{'v2/' if v2 else ''}{motion}.json", v2 or user_motions.is_user_name(motion)
        if file not in there or not is_name:
            said = f"{motion}: " if is_name else ""
            raise ValueError(f"{said}내보낼 수 있는 모션이 아닙니다")
        keep.add(file)
    folders = tuple(WORK_PICK_GROUPS[g] for g in pick["groups"])
    return [(name, path) for name, path in files if name in keep or (folders and name.startswith(folders))]


def export_work(today=None, pick=None):
    """POST /api/export/work: the designer's work (work_files; only what was picked when `pick` is given: work_pick) in
    OUTPUT_DIR/work-<YYYY-MM-DD_NN>.zip with a manifest.json that says which app (APP_VERSION, else the repository's
    commit), when, which catalog version and what files.
    -> {"path": "<OUTPUT_DIR's name>/work-<YYYY-MM-DD_NN>.zip", "files": [the names in the zip]}. What was picked is
    checked and every file is read before the zip is made, and one that cannot be written leaves no zip: ValueError,
    Korean, for any."""
    version = work_version()
    contents = {}
    for name, path in picked_files(work_files(version), pick):
        try:
            contents[name] = path.read_bytes()
        except FileNotFoundError:  # (taken away since the list was made: no longer part of the work)
            continue
        except OSError:
            raise ValueError(f"{name}을(를) 읽지 못했습니다") from None
    catalog = None if version is None else {"name": version.name, "version": version_number(version)}
    names = ["manifest.json", *contents]
    manifest = {"app": os.environ.get("APP_VERSION") or repository_commit(),
                "made": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "catalog": catalog,
                "files": names}
    zip_name, out = work_zip_file(today)
    try:
        with out, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
            for name, data in contents.items():
                z.writestr(name, data)
    except OSError as e:
        (OUTPUT_DIR / zip_name).unlink(missing_ok=True)  # (no half zip)
        raise ValueError(export_denied() if isinstance(e, PermissionError)
                         else f"{zip_name}을(를) {OUTPUT_DIR.name}에 쓰지 못했습니다") from None
    return {"path": f"{OUTPUT_DIR.name}/{zip_name}", "files": names}


# ---------------------------------------------------------------- 작업 가져오기: another designer's work zip taken in
# The zip 작업 내보내기 wrote (on this Mac or another), sent by the page as base64 in JSON. Asked first (check): what is in
# it and how each piece stands against this studio's; then taken (apply) with the pieces the person chose. Nothing is
# ever deleted, and a motion or a set is never replaced: one whose name is taken comes in as a copy (u_x_2, id-2). An item
# setting both sides have and that differs stays as it is here unless the person chose the zip's. Item settings come in
# only when the zip was made on the catalog version in use (they fit the drawings of that version). A piece that cannot
# be taken (an item the catalog has not got, a motion this studio cannot read) is left out with its reason; a zip that
# is none, or a file in it that is not JSON, refuses it all, nothing written.
WORK_IMPORT_ZIP_MAX = 32 << 20     # the zip itself
WORK_IMPORT_BODY_MAX = 44 << 20    # {"zip": its base64, "take": [...]}
WORK_IMPORT_FILES_MAX = 2000       # files in it
WORK_IMPORT_FILE_MAX = 16 << 20    # one file unpacked (a motion: USER_MOTION_BODY_MAX)
WORK_IMPORT_TOTAL_MAX = 128 << 20  # all unpacked
WORK_GROUPS = {"accessory": "악세사리·바디템 모션 설정", "hair": "헤어 모션 설정", "type": "스페셜 아이템 모션 타입", "outfit": "의상 조정 · 조각 수정",
               "motion": "내가 만든 모션", "set": "세트"}
WORK_NOT_ZIP = "작업 zip이 아닙니다. 「작업 내보내기」로 만든 work-날짜_번호.zip을 골라 주세요"


def work_zip_of(body):
    """The zip's bytes of a check's or an apply's body ({"zip": base64}); ValueError (Korean) otherwise."""
    data = body.get("zip") if isinstance(body, dict) else None
    if not isinstance(data, str) or not data:
        raise ValueError("zip: 작업 zip 파일(base64)이 없습니다")
    try:
        raw = base64.b64decode(data, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError(WORK_NOT_ZIP) from None
    if len(raw) > WORK_IMPORT_ZIP_MAX:
        raise ValueError(f"작업 zip이 너무 큽니다 ({WORK_IMPORT_ZIP_MAX >> 20} MB까지)")
    return raw


def read_work_zip(raw):
    """What a work zip holds: {"manifest", "accessory", "hair", "types", "outfits" (dicts or None), "reviewed" (["slot/item"]),
    "motions" ({name: record}), "sets" ({id: record}), "skipped" (names in it that are no part of a work)}. Only the
    names 작업 내보내기 writes are read (no path is ever made of a name); ValueError (Korean) for a file that is no zip
    of a work, one too big, and a file in it that is not JSON."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, ValueError):
        raise ValueError(WORK_NOT_ZIP) from None
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > WORK_IMPORT_FILES_MAX:
            raise ValueError(f"작업 zip에 파일이 너무 많습니다 ({WORK_IMPORT_FILES_MAX}개까지)")
        if sum(i.file_size for i in infos) > WORK_IMPORT_TOTAL_MAX:
            raise ValueError(f"작업 zip을 풀면 너무 큽니다 ({WORK_IMPORT_TOTAL_MAX >> 20} MB까지)")

        def read(info):
            if info.file_size > WORK_IMPORT_FILE_MAX:
                raise ValueError(f"{info.filename[:80]}: 파일이 너무 큽니다 ({WORK_IMPORT_FILE_MAX >> 20} MB까지)")
            try:
                with z.open(info) as f:
                    data = f.read(WORK_IMPORT_FILE_MAX + 1)  # (the size the zip says is not trusted)
            except (zipfile.BadZipFile, OSError, RuntimeError, ValueError, EOFError):
                raise ValueError(f"{info.filename[:80]}을(를) 풀지 못했습니다") from None
            if len(data) > WORK_IMPORT_FILE_MAX:
                raise ValueError(f"{info.filename[:80]}: 파일이 너무 큽니다 ({WORK_IMPORT_FILE_MAX >> 20} MB까지)")
            try:
                return json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                raise ValueError(f"{info.filename[:80]}이(가) JSON이 아닙니다") from None

        work = {"manifest": None, "accessory": None, "hair": None, "types": None, "outfits": None, "reviewed": [], "motions": {},
                "sets": {}, "skipped": []}
        single = {"manifest.json": "manifest", "catalog/accessory_parts.json": "accessory",
                  "catalog/hair_motion.json": "hair", "settings/motion_types.json": "types",
                  "outfits/outfit_values.json": "outfits"}
        for info in infos:
            name = info.filename
            folder, _, file = name.partition("/")
            stem = file[:-5] if file.endswith(".json") else None
            if name in single:
                work[single[name]] = read(info)
            elif name == f"catalog/{catalog_store.REVIEWED}":
                items = read(info)
                items = items.get("items") if isinstance(items, dict) else None
                work["reviewed"] = [i for i in items if isinstance(i, str)] if isinstance(items, list) else []
            elif folder == "user_motions" and stem and user_motions.is_user_name(stem):
                work["motions"][stem] = read(info)
            elif folder == "user_motions" and stem and stem.startswith("v2/") and motion_v2.NAME.fullmatch(stem[3:]):
                work["motions"][stem[3:]] = read(info)
            elif folder == "sets" and stem and SET_ID.fullmatch(stem):
                work["sets"][stem] = read(info)
            else:
                work["skipped"].append(name[:120])
    if not isinstance(work["manifest"], dict):
        raise ValueError(WORK_NOT_ZIP)
    for key in ("accessory", "hair", "types", "outfits"):
        if work[key] is not None and not isinstance(work[key], dict):
            raise ValueError(f"{key}: 설정 파일이 JSON 객체가 아닙니다")
    return work


def work_entry(group, key, name, state, note=""):
    """One piece of a work: its group (WORK_GROUPS), its key (what the person's choice names), its name, and its state:
    "new" (this studio has none), "same" (this studio has it as it is), "differs" (an item setting both have, not the
    same: taken only when chosen), "copy" (a motion or a set whose name is taken: comes in under another) or "skip"
    (cannot be taken: the note says why)."""
    return {"group": group, "key": key, "name": name, "state": state, "note": note}


def work_import_plan(work):
    """{"manifest", "catalog": {"zip", "current", "same"}, "entries": [work_entry], "skipped"}: a work zip's pieces
    against this studio's (work_import_check's answer, and what work_import_apply takes from)."""
    catalog = Catalog()
    manifest = work["manifest"]
    zip_catalog = manifest.get("catalog") if isinstance(manifest.get("catalog"), dict) else {}
    zip_version = zip_catalog.get("version") if isinstance(zip_catalog.get("version"), str) else ""
    active = catalog_store.active()
    current = version_number(active) if active is not None and catalog_store.is_version(active) else ""
    same_catalog = bool(zip_version) and zip_version == current
    other_catalog = (f"카탈로그 버전이 달라 가져오지 않습니다 (zip {zip_version or '모름'}, 지금 {current or '모름'}). "
                     "zip과 같은 버전으로 바꾼 뒤 다시 가져오세요")
    entries = []

    def settings(group, got, here, slot_of, check, same):
        for item, value in (got or {}).items():
            key = f"{group}/{item}"
            if not same_catalog:
                entries.append(work_entry(group, key, item, "skip", other_catalog))
                continue
            slot = slot_of(item)
            if slot is None:
                entries.append(work_entry(group, key, item, "skip", "이 카탈로그에 없는 아이템입니다"))
                continue
            problems = check(item, value)
            if problems:
                entries.append(work_entry(group, key, item, "skip", f"설정을 읽을 수 없습니다: {problems[0][:120]}"))
                continue
            state = "new" if item not in here else "same" if same(here[item], value) else "differs"
            entries.append({**work_entry(group, key, item, state), "slot": slot})

    accessory_slot = lambda item: next((s for s in ITEM_SLOTS if catalog.item(s, item)), None)  # noqa: E731
    settings("accessory", work["accessory"], accessories.load(accessories.ACCESSORY_PARTS), accessory_slot,
             lambda item, rules: accessories.errors({item: rules}, catalog) if isinstance(rules, dict) and rules
             else ["설정이 비어 있습니다"], lambda a, b: a == b)

    def hair_check(item, value):
        try:
            hair_motion.clean_settings(value)
        except ValueError as e:
            return [str(e)]
        return []

    def hair_same(a, b):
        try:
            return hair_motion.clean_settings(a) == hair_motion.clean_settings(b)
        except ValueError:
            return False
    settings("hair", work["hair"], hair_motion.load(hair_motion.HAIR_MOTION),
             lambda item: hair_motion.HAIR_SLOT if catalog.item(hair_motion.HAIR_SLOT, item) else None,
             hair_check, hair_same)
    types_here = motion_types.load()
    for item, value in (work["types"] or {}).items():  # (the data folder's: not of a catalog version, but of its items)
        key = f"type/{item}"
        problems = motion_types.errors({item: value}, catalog)
        if problems:
            entries.append(work_entry("type", key, item, "skip", problems[0][:160]))
        else:
            state = "new" if item not in types_here else "same" if types_here[item] == value else "differs"
            entries.append(work_entry("type", key, item, state))
    entries += outfit_entries(work["outfits"] or {})
    for name, record in work["motions"].items():
        key = f"motion/{name}"
        label = record.get("label") if isinstance(record, dict) and isinstance(record.get("label"), str) else ""
        shown = f"{label.strip()[:40]} ({name})" if label.strip() else name
        if motion_v2.NAME.fullmatch(name):  # (파츠 v2's: a store of its own)
            shown = f"파츠 v2 · {shown}"
            try:
                record = motion_v2.record_of(record, name)
            except (ValueError, TypeError) as e:
                entries.append(work_entry("motion", key, shown, "skip", f"모션을 읽을 수 없습니다: {str(e)[:120]}"))
                continue
            mine = motion_v2.mine(name)
            taken = (motion_v2.folder() / f"{name}.json").exists()
            entry = work_entry("motion", key, shown, "new" if not taken else "same" if mine == record else "copy")
            if entry["state"] == "copy" and mine:
                entry.update(replaceable=True, mine=mine["label"])
            entries.append(entry)
            continue
        try:
            if not isinstance(record, dict) or record.get("name") != name:
                raise ValueError("파일 이름과 모션 이름이 맞지 않습니다")
            user_motions.check_import(record)
        except ValueError as e:
            entries.append(work_entry("motion", key, shown, "skip", f"모션을 읽을 수 없습니다: {str(e)[:120]}"))
            continue
        path = user_motions.USER_MOTIONS_DIR / f"{name}.json"
        try:
            here = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
        except (OSError, ValueError):
            here = {}  # (a file of that name this studio cannot read: the zip's comes in beside it)
        # (the release mark is this Mac's choice of what its engine package holds, not the motion: one that differs by
        # it alone is the same, and this studio's mark stays)
        unmarked = lambda r: {k: v for k, v in r.items() if k != "release"} if isinstance(r, dict) else r  # noqa: E731
        same = here is not None and unmarked(here) == unmarked(record)
        entry = work_entry("motion", key, shown, "new" if here is None else "same" if same else "copy")
        mine = readable_user_motion(path, name) if entry["state"] == "copy" else None
        if mine is not None:  # (a file of mine that reads as a motion: it can go to the trash for the zip's)
            entry.update(replaceable=True, mine=mine["label"].strip()[:40] or name)
        entries.append(entry)
    sets_here = {s["id"]: s for s in list_sets()}
    for set_id, record in work["sets"].items():
        key = f"set/{set_id}"
        try:
            clean = clean_set(set_id, record)
        except ValueError as e:
            entries.append(work_entry("set", key, set_id, "skip", f"세트를 읽을 수 없습니다: {str(e)[:120]}"))
            continue
        here = sets_here.get(set_id)
        shown = f"{clean['name']} ({set_id})"
        if here is None and (SETS_DIR / f"{set_id}.json").exists():
            here = {}  # (a file this studio cannot read: not replaced)
        entries.append(work_entry("set", key, shown, "new" if here is None else "same" if here == clean else "copy"))
    return {"manifest": {"app": str(manifest.get("app") or "")[:40], "made": str(manifest.get("made") or "")[:40]},
            "catalog": {"zip": zip_version, "current": current, "same": same_catalog},
            "entries": entries, "skipped": work["skipped"][:50]}


def work_import_check(body):
    """POST /api/import/work/check {"zip": base64} -> work_import_plan's answer: nothing written."""
    return work_import_plan(read_work_zip(work_zip_of(body)))


def free_set_id(set_id):
    """set_id, or set_id-2, set_id-3, ... (the first no set has), within SET_ID's length."""
    n, candidate = 1, set_id
    while (SETS_DIR / f"{candidate}.json").exists():
        n += 1
        suffix = f"-{n}"
        candidate = set_id[:64 - len(suffix)] + suffix
    return candidate


def work_motion_choices(body, plan):
    """(skip, replace): the sets of motion keys the import dialog chose to leave out ("skip": a motion new here or a copy)
    and to replace mine with ("replace": a copy that is "replaceable"). Checked before anything is written: ValueError,
    Korean, for a list of the wrong form, a key that is no such motion and a key in both."""
    lists = {}
    for field, said in (("skip", "가져오지 않을 모션의 키 목록이어야 합니다"), ("replace", "대체할 모션의 키 목록이어야 합니다")):
        keys = body.get(field, []) if isinstance(body, dict) else []
        if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
            raise ValueError(f"{field}: {said}")
        lists[field] = keys
    motions = {e["key"]: e for e in plan["entries"] if e["group"] == "motion"}
    for key in lists["skip"]:
        if motions.get(key, {}).get("state") not in ("new", "copy"):
            raise ValueError(f"{key[:80]}: 가져오지 않을 수 있는 모션이 아닙니다")
    for key in lists["replace"]:
        if not motions.get(key, {}).get("replaceable"):
            raise ValueError(f"{key[:80]}: 대체할 수 있는 모션이 아닙니다")
        if key in lists["skip"]:
            raise ValueError(f"{key[:80]}: 가져오지 않기와 대체를 함께 고를 수 없습니다")
    return set(lists["skip"]), set(lists["replace"])


WORK_REPLACE_UNREADABLE = "내 모션 파일을 읽지 못해 대체하지 못했습니다. 다시 가져와 주세요"


def readable_user_motion(path, name):
    """My motion's record when its file reads as a motion as user_motions.trash reads it (user_motions._read), else None:
    only such a file can go to the trash for a zip's motion."""
    try:
        return user_motions._read(path, name)
    except (ValueError, OSError):
        return None


def replace_user_motions(entries, work):
    """The copies chosen to replace mine (`entries`, of work_import_plan's), done before anything else is written: every
    one of mine is read again under user_motions_lock (taken away or broken since the plan: ValueError "<name>:
    WORK_REPLACE_UNREADABLE", a sentence of its own, never the file's words, and nothing written), then each goes to the
    trash for the zip's. -> [{"name", "trashId"}]."""
    names = [e["key"].split("/", 1)[1] for e in entries]
    with user_motions_lock:
        for name in names:
            v2 = motion_v2.NAME.fullmatch(name)
            if (motion_v2.mine(name) if v2 else readable_user_motion(user_motions.USER_MOTIONS_DIR / f"{name}.json", name)) is None:
                raise ValueError(f"{name}: {WORK_REPLACE_UNREADABLE}")
        replaced = []
        for name in names:
            try:
                replaced.append({"name": name, "trashId": replace_user_motion(name, work["motions"][name])})
            except ValueError:  # (its sentence may quote the file: not sent back)
                raise ValueError(f"{name}: {WORK_REPLACE_UNREADABLE}") from None
    return replaced


def replace_user_motion(name, record):
    """Mine of `name` to the trash and the zip's record kept under that name, with my release mark (the mark is this
    Mac's choice: 4단계). -> the trash id. The caller holds user_motions_lock."""
    if motion_v2.NAME.fullmatch(name):
        return motion_v2.take_in(record, name, replace=True)[1]
    marked = name in user_motions.release_marks()
    motion = user_motions.check_import(record)
    trash_id = user_motions.trash(name)
    user_motions.save(name, record["label"], record["kind"], dataclasses.replace(motion, name=name),
                      record.get("edit", {}), record.get("request", ""), record.get("base"), release=marked)
    return trash_id


def work_import_apply(body):
    """POST /api/import/work {"zip": base64, "take": [the keys of "differs" pieces to take the zip's], "skip": [motion keys
    to leave out], "replace": [motion keys whose copy replaces mine]} -> {"added": {group: count}, "renamed": [{"group",
    "from", "to"}], "replaced": [{"name", "trashId"}], "job" (the items whose settings came in rigged again, a generate
    job as a save's; None for none), "deleteJob" (the pieces of the motions replaced, deleted as 모션 탭's 삭제 does; None
    for none), "plan" (work_import_plan's answer, read again now)}. The pieces new here and the copies come in but the
    motions skipped; "same" and "skip" do not; "differs" only when taken; a copy replaced comes in under its own name,
    mine going to the trash."""
    take = body.get("take", []) if isinstance(body, dict) else []
    if not isinstance(take, list) or not all(isinstance(k, str) for k in take):
        raise ValueError("take: 가져올 항목의 키 목록이어야 합니다")
    work = read_work_zip(work_zip_of(body))
    plan = work_import_plan(work)
    skip, replace = work_motion_choices(body, plan)
    taken = [e for e in plan["entries"] if e["key"] not in skip and (
        e["state"] in ("new", "copy") or (e["state"] == "differs" and e["key"] in take))]
    # (the replacements first: the one step that may find this studio changed since the plan, so it fails before any
    # other piece is written)
    replaced = replace_user_motions([e for e in taken if e["key"] in replace], work)
    added, renamed, items = {g: 0 for g in WORK_GROUPS}, [], []
    reviewed = set(work["reviewed"])
    picked = lambda group: [e for e in taken if e["group"] == group]  # noqa: E731
    if picked("accessory") or picked("hair"):
        with item_motion_lock:
            if picked("accessory"):
                config = accessories.load(accessories.ACCESSORY_PARTS)
                for e in picked("accessory"):
                    config[e["name"]] = work["accessory"][e["name"]]
                write_accessory_parts(config)
            for e in picked("hair"):
                hair_motion.save_settings(e["name"], work["hair"][e["name"]])
            for e in picked("accessory") + picked("hair"):
                key = f"{e['slot']}/{e['name']}"
                if key in reviewed:
                    mark_item_reviewed(key)
                items.append((e["slot"], e["name"]))
                added[e["group"]] += 1
    if picked("type"):
        with motion_types_lock:
            config = motion_types.load()
            for e in picked("type"):
                config[e["name"]] = work["types"][e["name"]]
                added["type"] += 1
            motion_types.save(config)
    for e in picked("outfit"):
        _, kind, item = e["key"].split("/", 2)
        OUTFIT_KINDS[kind][4](item, work["outfits"][kind][item])
        added["outfit"] += 1
    for e in picked("motion"):
        name = e["key"].split("/", 1)[1]
        if e["key"] in replace:  # (done first: replace_user_motions)
            added["motion"] += 1
            continue
        got = (motion_v2.take_in(work["motions"][name], name)[0] if motion_v2.NAME.fullmatch(name)
               else user_motions.import_(work["motions"][name]))
        added["motion"] += 1
        if got != name:
            renamed.append({"group": "motion", "from": name, "to": got})
    for e in picked("set"):
        set_id = e["key"].split("/", 1)[1]
        got = free_set_id(set_id)
        save_set(got, {**work["sets"][set_id], "id": got})
        added["set"] += 1
        if got != set_id:
            renamed.append({"group": "set", "from": set_id, "to": got})
    job = new_job(items, None, True, f"작업 가져오기: 아이템 {len(items)}개") if items else None
    gone = [r["name"] for r in replaced]  # (their pieces are of the motions trashed: deleted, made again by the designer)
    stale = [tuple(key.split("/", 1)) for key, entry in catalog_rig.load_manifest()["items"].items()
             if any(name in entry.get("motions", {}) for name in gone)] if gone else []
    delete_job = new_job(stale, gone, False, f"가져온 모션으로 대체: {', '.join(gone)}", "delete") if stale else None
    return {"added": added, "renamed": renamed, "replaced": replaced, "job": summary(job) if job else None,
            "deleteJob": summary(delete_job) if delete_job else None, "plan": work_import_plan(work)}


# 내보내기: the exports there are, newest first (GET /api/export/recent), for 작업 ▾'s 「최근 내보낸 것」: the dated folders
# (Lottie · GIF · Lottie 릴리즈) and the work zips, each by the path POST /api/export/reveal takes
RECENT_EXPORTS = 10


def recent_exports():
    """{"exports": [{"path", "kind": "folder" | "work", "at": seconds}]}, RECENT_EXPORTS at most; none when the folder is
    not there or cannot be read."""
    found = []
    try:
        children = list(OUTPUT_DIR.iterdir()) if OUTPUT_DIR.is_dir() else []
    except OSError:
        children = []
    for child in children:
        if child.is_symlink():
            continue
        kind = "folder" if child.is_dir() and EXPORT_FOLDER.fullmatch(child.name) else \
            "work" if child.is_file() and WORK_ZIP.fullmatch(child.name) else None
        if kind is None:
            continue
        try:
            at = child.stat().st_mtime
        except OSError:
            continue
        found.append({"path": f"{OUTPUT_DIR.name}/{child.name}", "kind": kind, "at": at})
    found.sort(key=lambda e: (e["at"], e["path"]), reverse=True)
    return {"exports": found[:RECENT_EXPORTS]}


# 내보내기's notice pressed: what was exported shown in the Finder (POST /api/export/reveal). Only what the exports write:
# output/<YYYY-MM-DD_NN> (the 모션 tab's 내보내기, many files), a <motion>.json / .gif in it (the maker's) or a
# work-<YYYY-MM-DD_NN>.zip of output/ itself (작업 내보내기)
REVEAL_FILE = re.compile(r"[A-Za-z0-9_-]{1,64}\.(json|gif)")
REVEAL_REFUSED = "path: 내보낸 파일이나 폴더(output/날짜_번호)의 경로가 아닙니다"
CAN_REVEAL = sys.platform == "darwin"  # (the Finder is the Mac's: elsewhere the notice only goes away)


def reveal_command(target):
    """The Mac's open (an argument list, no shell): a file shown selected in its folder, a folder opened."""
    return ["open", "-R", str(target)] if target.is_file() else ["open", str(target)]


def open_in_finder(target):
    """reveal_command run. With AVATAR_REVEAL_LOG set (tests) the command is added to that file as a JSON line instead and
    nothing opens. ValueError, in Korean, when it fails."""
    command = reveal_command(target)
    log = os.environ.get("AVATAR_REVEAL_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps(command, ensure_ascii=False) + "\n")
        return
    try:
        subprocess.run(command, check=True, capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Finder를 열지 못했습니다") from None


def reveal_export(body):
    """{"path": an export's "path" or "folder" as the export answered it} -> {"revealed": path}, shown in the Finder.
    ValueError, in Korean, for any other path (another folder, "..", a name no export writes), one no longer there, and
    on a computer with no Finder."""
    path = body.get("path") if isinstance(body, dict) else None
    parts = path.split("/") if isinstance(path, str) else []
    if not (len(parts) in (2, 3) and parts[0] == OUTPUT_DIR.name):
        raise ValueError(REVEAL_REFUSED)
    if len(parts) == 2 and WORK_ZIP.fullmatch(parts[1]):  # (a work zip: a file of output/ itself)
        folder = False
    elif EXPORT_FOLDER.fullmatch(parts[1]) and (len(parts) == 2 or REVEAL_FILE.fullmatch(parts[2])):
        folder = len(parts) == 2
    else:
        raise ValueError(REVEAL_REFUSED)
    target = OUTPUT_DIR.joinpath(*parts[1:])
    there = target.is_dir() if folder else target.is_file()
    if not there or not target.resolve().is_relative_to(OUTPUT_DIR.resolve()):
        raise ValueError(f"{path}이(가) 없습니다. 지워졌거나 옮겨졌습니다")
    if not CAN_REVEAL:
        raise ValueError("이 컴퓨터에서는 Finder를 열 수 없습니다")
    open_in_finder(target)
    return {"revealed": path}


# ---------------------------------------------------------------- acting: a script played on the spot
acting_lock = threading.Lock()  # one performance at a time: they share the rigs
acting_state = {"rigs": {}, "head_box": None}  # rigged with the code the server started with
MAX_LINES, MAX_TEXT = 40, 400


def clean_voice(voice):
    """A line's voice (acting.voice_plan): {"words": [{"start", "end"}], "levels": {"fps", "values"}}, or None."""
    if not isinstance(voice, dict):
        return None
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    out = {}
    for key in ("words", "sentences"):
        spans = voice.get(key)
        if isinstance(spans, list) and len(spans) <= 400 and all(
                isinstance(w, dict) and num(w.get("start")) and num(w.get("end")) for w in spans):
            out[key] = [{"start": float(w["start"]), "end": float(max(w["end"], w["start"]))} for w in spans]
    levels = voice.get("levels")
    if isinstance(levels, dict) and num(levels.get("fps")) and isinstance(levels.get("values"), list) \
            and len(levels["values"]) <= 20000 and all(num(v) for v in levels["values"]):
        out["levels"] = {"fps": float(levels["fps"]), "values": [max(0.0, min(1.0, float(v))) for v in levels["values"]]}
    return out or None


def clean_script(body):
    """(selection, script) of a POST /api/acting body; ValueError when it is not one."""
    selection = body.get("selection") if isinstance(body, dict) else None
    if not isinstance(selection, dict) or not all(isinstance(k, str) and (v is None or isinstance(v, str))
                                                  for k, v in selection.items()):
        raise ValueError("selection must be {slot: item id or null}")
    lines = (body.get("script") or {}).get("lines") if isinstance(body.get("script"), dict) else None
    if not isinstance(lines, list) or not 0 < len(lines) <= MAX_LINES:
        raise ValueError(f"script.lines: 1 to {MAX_LINES} lines")
    clean = []
    for line in lines:
        if not isinstance(line, dict) or not isinstance(line.get("text"), str):
            raise ValueError('each line: {"speaker": "bot", "text": "..."}')
        if line.get("speaker", "bot") != "bot":
            raise ValueError("the acting is one avatar's: a talk between two is POST /api/chat")
        out = {"speaker": "bot", "text": line["text"][:MAX_TEXT]}
        if isinstance(line.get("emotion"), str):
            out["emotion"] = line["emotion"]
        voice = clean_voice(line.get("voice"))
        if voice:
            out["voice"] = voice
        clean.append(out)
    script = {"lines": clean}
    if body.get("atOnce") is True:  # the lines' text shown whole: a long one is acted in short (acting.AT_ONCE_*)
        script["at_once"] = True
    stream = body.get("stream")
    if isinstance(stream, dict) and isinstance(stream.get("cps"), (int, float)) and not isinstance(stream["cps"], bool):
        script["stream"] = {"cps": max(2.0, min(60.0, float(stream["cps"])))}  # the answer streams in (acting.STREAM_*)
    return selection, script


FACE_WAIT = 600  # s a face made for the acting may take (a job in the queue, behind others)


def ensure_face(catalog, selection):
    """A face picked in the 액팅 tab (인상 1-4 to try) may not be made yet: make it for the acting (its static look
    and the talk, which rigs it live), as a job in the queue so it never runs alongside another. Not on a store of
    an older format: making anything clears it, which only the 모션 tab's generate should do."""
    face = selection.get(catalog_rig.FACE_SLOT)
    manifest = catalog_rig.load_manifest()
    if not face or "previousFormat" in manifest:
        return
    slot, item = catalog_rig.rig_source(catalog_rig.shared_rigs(catalog), catalog_rig.FACE_SLOT, face)
    entry = manifest["items"].get(f"{slot}/{item}", {})
    if catalog_rig.static_path(slot, item).exists() and any(
            entry.get("motions", {}).get(m, {}).get("own") for m in catalog_rig.LIVE_REFERENCE):
        return
    job = new_job([(slot, item)], ["talk"], False, f"액팅 얼굴 {face}")
    deadline = time.time() + FACE_WAIT
    while job["state"] in ("queued", "running") and time.time() < deadline:
        time.sleep(0.2)


def model_lines(lines):
    """(the script's lines with the acting model's labels, whether any has them). With the acting model on (ACTING_URL:
    ./studio.sh --model=NAME) each line is read as the chat reads a message, the lines
    before it as what the same one said: its sentences' feelings ("beats") and what it hides. A line with its emotion
    given keeps it, and tags written in the text win in their sentences (acting.parse_line). Without the model, or a
    line it does not answer: the actor's word rules, as before."""
    import acting
    import chat_classify
    if not os.environ.get("ACTING_URL") or chat_classify.fmt_of() not in chat_classify.V2_FORMATS:
        return lines, False
    out, said, used = [], [], False
    for line in lines:
        text = acting.TAG.sub("", line["text"]).strip()
        if text and "emotion" not in line:
            label = chat_classify.classify_message(text, context=[(True, t) for t in said])
            if label.get("source") == "model":
                got = chat_classify.to_line_v2({"who": "bot", "text": text}, label)
                line = {**line, **{k: got[k] for k in ("beats", "hidden") if k in got}, "label": label}
                used = True
        out.append(line)
        said.append(text)
    return out, used


def perform(body):
    """{"lottie", "beats", "duration", "missing", "model"} of a script acted by the selection's avatar (its face made
    first if it was not: ensure_face); "model": the acting model read its lines (model_lines)."""
    import acting
    selection, script = clean_script(body)
    script["lines"], modeled = model_lines(script["lines"])
    catalog = Catalog()
    with stage("ensure"):
        ensure_face(catalog, selection)
    with stage("wait"):
        acting_lock.acquire()
    try:
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        mtype, _, _ = motion_types.type_of_selection(catalog, selection)  # a special item gestures its own way
        with stage("motion"):
            motion, perf = acting.performance_motion(script, motion_type=mtype)
        with stage("compose"):
            lottie, missing = catalog_rig.live_compose(catalog, selection, motion, acting_state["head_box"],
                                                       acting_state["rigs"], acting=True)
    finally:
        acting_lock.release()
    said = [{**line, **({"label": script["lines"][line["line"]]["label"]}  # (what the model said of it: model_lines)
                        if "label" in script["lines"][line["line"]] else {})} for line in perf.lines]
    return {"lottie": lottie, "missing": missing, "duration": perf.duration,
            "beats": [vars(b) for b in perf.beats], "lines": said, "model": modeled,
            "emotions": acting.LABELS, "gestures": gesture_names(), "marks": mark_names(), "acts": acting.ACT_LABELS,
            "minP": sure_from()}


def model_info(url, fmt=None):
    """What a model server is: {"state": "none" (no URL) | "down" | "on", "url", "format", "name", "path", "where",
    "size" (bytes), "modified" (ISO date)}. The model's file is the llama-server's own (GET /props: "model_path"; a
    server without it: no name). "where": in this repository ("repo"), build/ ("build") or elsewhere ("outside");
    "path" relative to the repository when it is in it."""
    import urllib.request
    if not url:
        return {"state": "none"}
    info = {"state": "down", "url": url, **({"format": fmt} if fmt else {})}
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/health", timeout=1.5):
            info["state"] = "on"
        with urllib.request.urlopen(f"{url.rstrip('/')}/props", timeout=1.5) as r:
            path = json.loads(r.read()).get("model_path")
    except (OSError, ValueError):
        return info
    if not path:
        return info
    file = Path(path) if Path(path).is_absolute() else ROOT / path
    info.update(name=file.name, path=str(file), where="outside")
    try:
        info["path"] = str(file.resolve().relative_to(ROOT))
        info["where"] = "build" if info["path"].startswith("build/") else "repo"
    except ValueError:
        pass
    if file.exists():
        stat = file.stat()
        info.update(size=stat.st_size, modified=time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime)))
    return info


def models_info():
    """{"acting": the acting model that reads the lines' feelings (ACTING_URL, ACTING_FORMAT), "writer": the one
    that writes 새 대사 (WRITER_URL)}: model_info of each, for the 액팅 and 채팅 tabs to say what acts them; "load":
    the 「엔진 불러오기」's state and the files it offers (model_loader.info)."""
    import chat_classify
    import model_loader
    url = os.environ.get("ACTING_URL", "")
    return {"acting": model_info(url, chat_classify.fmt_of() if url else None),
            "writer": model_info(os.environ.get("WRITER_URL", "")), "load": model_loader.info()}


def mark_names():
    """{mark or effect: its name in Korean}, for the acting and the chat to show a line as acted."""
    import rig_pose
    return {**rig_pose.MARK_LABELS, **rig_pose.EFFECT_LABELS, "gloom": "무서움 선"}


def sure_from():
    """The sureness the model's labels are acted as said from (chat_classify: a face, by face, a cue), for the labels."""
    import chat_classify
    return {"face": chat_classify.FACE_MIN_P, "faces": chat_classify.FACE_MIN_P_FOR, "cue": chat_classify.CUE_MIN_P}


def gesture_names():
    """{gesture: its first tag} (the actor's name of it in Korean), for the acting and the chat to show a line as acted."""
    import acting
    whole = {parts["motion"]: f"{acting.LABELS[acting.JOIN.get((face, 'none')) or acting.ACT_FEEL[face]]} 모션"
             for kind in ("faces", "acts") for face, parts in acting.RECIPES[kind].items() if "motion" in parts}
    return {**whole, **{g: tag for tag, g in reversed(acting.GESTURE_TAGS.items())}}  # (a recipe's motion played whole)


def ensure_arm_fragments(catalog, selection):
    """The live acting rigs an item only when a stored motion moved it (catalog_rig.LIVE_REFERENCE): a held item made
    with the talk alone stays still, and would not go while the arms move. The think (the arm in front, the held items
    going) made for the items that have not had it, as a job in the queue."""
    manifest = catalog_rig.load_manifest()
    if "previousFormat" in manifest:
        return []
    shared = catalog_rig.shared_rigs(catalog)
    todo = []
    for slot, item in catalog.selected_items(selection):
        src = catalog_rig.rig_source(shared, slot, item)
        if "think" not in manifest["items"].get("/".join(src), {}).get("motions", {}) and src not in todo:
            todo.append(src)
    if todo:
        job = new_job(todo, ["think"], False, "리깅 탭 준비: 팔 조각")
        deadline = time.time() + FACE_WAIT
        while job["state"] in ("queued", "running") and time.time() < deadline:
            time.sleep(0.2)
    return todo


def rig_pose_play(body):
    """POST /api/rig: {"lottie", "missing", "frames", "made"} of a pose put together in the 리깅 tab (rig_pose), on the
    selection's avatar (the items it needs made first: ensure_items, ensure_arm_fragments)."""
    import rig_pose
    selection = body.get("selection") if isinstance(body, dict) else None
    if not isinstance(selection, dict) or not all(isinstance(k, str) and (v is None or isinstance(v, str))
                                                  for k, v in selection.items()):
        raise ValueError("selection must be {slot: item id or null}")
    req = rig_pose.clean(body)
    catalog = Catalog()
    with stage("ensure"):
        made = ensure_items(catalog, [selection], "리깅 탭 준비") + ensure_arm_fragments(catalog, selection)
    with acting_lock, stage("compose"):
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        rigs, geo, brows = acting_state["rigs"], None, False
        face = selection.get(catalog_rig.FACE_SLOT)
        if face:  # the arms' geometry (the hand's heart follows the hand): any face's rig has the body's
            src = catalog_rig.rig_source(catalog_rig.shared_rigs(catalog), catalog_rig.FACE_SLOT, face)
            if src not in rigs:
                rigs[src] = catalog_rig.item_rig(catalog, *src, acting_state["head_box"])
            geo = rigs[src][1].geometry["arms"]["R"]
            from auto_rig import BROWS_PART
            brows = any(p["name"] == BROWS_PART for p in rigs[src][1].parts)  # drawn brows (인상 2)
        # (a special item or an animal suit: the arms stay put, as in its motions)
        mtype = motion_types.type_of_selection(catalog, selection)[0]
        if req["motion"]:  # (모션: one of the avatar's played whole, as the motion tab plays it: its type's version)
            whole = catalog_rig.all_motions().get(req["motion"])
            if whole is None:
                raise ValueError(f"그런 모션이 없습니다: {req['motion']}")
            motion = motion_types.variant(rig_pose.sized(whole, req["motion_size"]), mtype)
        else:
            motion = motion_types.stripped(rig_pose.pose_motion(req, geo, mtype), mtype)
        lottie, missing = catalog_rig.live_compose(catalog, selection, motion, acting_state["head_box"], rigs)
    from auto_rig import CHEEK_PART
    return {"lottie": lottie, "missing": missing, "frames": motion.frames, "made": ["/".join(s) for s in made],
            "face": {"brows": brows, "cheeks": bool(selection.get(CHEEK_PART))}}  # cheeks: a 볼 꾸미기 to raise


# ---------------------------------------------------------------- 모션 만들기: the AI connection, drafts, saving
# The designer asks for a plan first if they like (a job: motion_ai.ask_plan -> motion_plan.clean_plan), then for a
# motion (a job: motion_ai.generate -> motion_edit.clean_edit -> held to the plan -> build -> style_warnings, the parts
# changed outside the scope listed), the draft is kept in DRAFTS_DIR, a part outside put back without the AI
# (revert_draft), played on the avatar (create_preview) and saved as a motion of the studio's (user_motions). The
# request and its images (and a plan, a scope) go to the job through create_inputs, never into the job itself: the
# job is shown to the page, printed and timed, and those carry at most LOGGED_REQUEST characters of the request. The
# API key is written to .env.local and os.environ and never answered, printed or timed.
settings_lock = threading.Lock()
user_motions_lock = threading.Lock()
imports_lock = threading.Lock()  # a Lottie handed in: written and the old ones pruned as one step (import_lottie)
create_lock = threading.Lock()  # a make asked for: checked against the one going and queued as one step
# job id -> what a create job (clean_create) or a plan job (clean_plan_request) not yet run needs: the request whole,
# the images, the edit layer to go on from, the plan, the scope (as private as the request: never in the job)
create_inputs = {}
SETTING_NAMES = {"mode": "MOTION_AI", "apiKey": "ANTHROPIC_API_KEY", "model": "MOTION_AI_MODEL",
                 "effort": "MOTION_AI_EFFORT", "maxTokens": "MOTION_AI_MAX_TOKENS"}
# what the app's server takes from the data folder's .env.local as it starts (load_app_settings): the settings screen's and
# the catalog download address. A checkout has ./studio.sh, which exports the whole file
APP_ENV_NAMES = (*SETTING_NAMES.values(), "AVATAR_ASSET_BASE_URL")
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@-]{0,99}")
API_KEY_MAX = 400
DRAFT_MOTION = "u_draft"  # a draft's motion's name until it is saved under its own
NO_SUCH_TRASHED = "휴지통에 그런 모션이 없습니다"  # (user_motions' answer for an id the trash has not got: sent as it is)
# 모션 만들기's POSTs (and 내보내기's 「Finder에서 열기」: it runs a command on this Mac; 작업 내보내기 writes a file; Lottie 릴리즈
# writes a folder of many files): JSON only, and from this server's own page only (Handler.motion_post)
MOTION_POSTS = ("/api/motion-ai/settings", "/api/motion-create", "/api/motion-create/preview", "/api/user-motions",
                "/api/motion-plan", "/api/motion-create/revert", "/api/motion-create/face",
                "/api/motion-create/import", "/api/motion-create/base-marks", "/api/motion-create/export-gif",
                "/api/item-motion/item", "/api/item-motion/preview", "/api/item-motion/save", "/api/item-motion/plan",
                "/api/export/reveal", "/api/export/work", "/api/catalogs/load", "/api/catalogs/switch",
                "/api/catalogs/delete", "/api/lottie-release/check", "/api/lottie-release", "/api/export/data", "/api/import/work/check",
                "/api/import/work", "/api/motion-reimport/check", "/api/motion-reimport/save", "/api/models/acting",
                "/api/joint-rules", "/api/rig-test/parts/check", "/api/rig-test/build", "/api/rig-test/export", "/api/rig-test/export-data", "/api/rig-test/avatar",
                "/api/motion-v2/create", "/api/motion-v2/save", "/api/motion-v2/trash",
                "/api/outfit-drafts", "/api/outfit-drafts/again", "/api/outfit-drafts/note", "/api/outfit-drafts/parts",
                "/api/outfit-drafts/trash", "/api/outfit-drafts/confirm", "/api/outfit-drafts/adopt")
CREATE_ACTIONS = ("create", "plan", "itemplan", "partcheck", "motionv2")  # the jobs that ask the AI: a queue of their own, one at a time
CATALOG_POSTS = ("/api/catalogs/load", "/api/catalogs/switch", "/api/catalogs/delete")
# the Mac app (see the head's last section): the features it leaves out, answered 404 (app_blocked) and not drawn by the page
APP_MODE = os.environ.get("AVATAR_APP") == "1"
# the 릴리즈 tab's 엔진 빌드, shown and served only when asked for (./studio.sh --engine-build or AVATAR_ENGINE_BUILD=1 in
# .env.local); never in the app
ENGINE_BUILD = os.environ.get("AVATAR_ENGINE_BUILD") == "1" and not APP_MODE
ENGINE_BUILD_OFF = "엔진 빌드가 꺼져 있습니다. ./studio.sh --engine-build로 켜거나 .env.local에 AVATAR_ENGINE_BUILD=1을 둡니다"
APP_VERSION = os.environ.get("APP_VERSION", "")  # (the app's own, `<YYYYMMDD>-<git short hash>`; none from a checkout)
APP_LEFT_OUT = ("/api/outfit-drafts", "/api/joint-rules", "/api/rig-test/parts/check", "/api/rig-test/build", "/api/rig/reflect", "/api/acting", "/api/chat", "/api/models", "/api/checks", "/api/check-runs", "/api/check-kept",
                "/api/check-ignores", "/api/check-base", "/api/engine-package", "/api/lab", "/lab", "/check-runs")
# (of the 시안's, the app keeps what looks at an outfit of the catalog and its memos: pipeline/outfit_drafts.py ITEM)
APP_KEPT = re.compile(r"/api/outfit-drafts/(items|memos|note|(top|bottom|setup|shoes|socks|spitem)[0-8]\d\d)")
APP_LEFT_OUT_ACTIONS = ("check", "checkall", "package")  # the jobs of the 점검 and 패키지 tabs (new_job's action)
APP_REFUSAL = {"error": "앱에 없는 기능입니다"}


# ---------------------------------------------------------------- catalogs: the versions loaded, one in use
# (pipeline/catalog_store.py). A master catalog is loaded by a job (action "catalog", the general queue: its master
# through create_inputs, never in the job); a switch writes CATALOGS/current and runs the server again (restart:
# every module reads its catalog's paths as it is imported; the server's pin taken off first, main pins the new one);
# a version not in use can be deleted. Switching and deleting wait for the jobs going (a job runs on the version in
# use, and a restart would cut it).
CATALOG_BODY_MAX = catalog_store.MAX_MASTER_BYTES + 1000  # a master catalog json and its {"master": ...}
RESTART_DELAY = 0.3  # s: the switch's answer sent before the server stops
catalog_lock = threading.Lock()  # a load asked for: checked against the one going and queued as one step
NO_VIEWER_DATA = b"window.AVATAR_CATALOG = null; window.AVATAR_FILES = {}; window.AVATAR_THUMBS = {};\n"
JOBS_GOING = "작업이 끝나면 바꿀 수 있습니다"


def restart(server=None, unpin=False):
    """Run this server again as it was started (the same python, the same arguments), so every module reads the
    catalog in use anew. With the server running: from a thread, after RESTART_DELAY (the answer that asked for it is
    sent), the server stopped and its port let go first; before there is one (main), at once. unpin (a switch): the
    server's own pin taken off first (catalog_store.unpin), so the run again pins the version current names now."""
    def again():
        if server is not None:
            time.sleep(RESTART_DELAY)
            server.shutdown()
            server.server_close()
        if unpin:
            catalog_store.unpin()
        print("Avatar Studio: 다시 시작합니다", flush=True)
        os.execv(sys.executable, [sys.executable, *sys.argv])
    if server is None:
        return again()
    # (not a daemon, said outright: the process waits for it as serve_forever returns. A thread takes it from the one
    # starting it, and the switch's request is answered on a daemon thread: the process ended before running again)
    threading.Thread(target=again, daemon=False).start()


def jobs_going():
    """A job queued or running in either queue (the general one or the make's), or None."""
    with lock:
        return next((j for j in jobs.values() if j["state"] in ("queued", "running")), None)


def catalog_name(body):
    """The version a switch or a delete names: one in the list (catalog_store.check_version); ValueError otherwise."""
    if not isinstance(body, dict) or not isinstance(body.get("name"), str):
        raise ValueError("name: 불러온 카탈로그의 이름(글)이어야 합니다")
    catalog_store.check_version(body["name"])
    return body["name"]


def catalogs_info():
    """GET /api/catalogs: the version in use (None: none) and the ones loaded, newest first."""
    return {"current": catalog_store.active_name(), "versions": catalog_store.versions()}


REALIGN_NOT_FITTING = "설정이 그림과 맞지 않습니다"  # (a redrawn accessory whose settings name what its drawing no longer has)
REALIGN_REDRAWN = "그림이 바뀌었습니다. 움직임을 확인해 주세요"


def catalog_diff_info():
    """/api/manifest's "catalog": {"name": the version in use (None: none), "from": the version it was loaded after (its
    meta.json's "diff"; None when it has none: the first version, a plain folder), "added": ["slot/id", ...],
    "changed": [...] (drawn differently), "realign": {"slot/id": why}}. The realign is the "changed" items and the
    diff's "pending" ones (redrawn in the version before this and never looked at there: drawn as in it here, so not
    "changed", yet the settings still fit the drawing of the version before that) that have settings in this version (an
    accessory or body item in accessory_parts.json, a hair in hair_motion.json) and are not in catalog_store.reviewed()
    (a save in this version marks the item): the why is REALIGN_NOT_FITTING when the item's settings are wrong for the
    drawing it has now (accessories.errors, run for these items alone), else REALIGN_REDRAWN (a hair's always: its
    settings name no element)."""
    folder = catalog_store.active()
    diff = {}
    if folder is not None and catalog_store.is_version(folder):
        try:
            got = json.loads((folder / "meta.json").read_text(encoding="utf-8")).get("diff")
        except (OSError, ValueError, AttributeError):
            got = None
        diff = got if isinstance(got, dict) else {}

    def keys(name):
        listed = diff.get(name)
        return [key for key in listed if isinstance(key, str)] if isinstance(listed, list) else []
    changed = keys("changed")
    return {"name": catalog_store.active_name(), "from": diff.get("from"), "added": keys("added"), "changed": changed,
            "realign": realign_reasons(changed + [key for key in keys("pending") if key not in changed])}


def realign_reasons(changed):
    """{"slot/id": why} of the changed or pending items to look at again (catalog_diff_info), in the order given."""
    if not changed:
        return {}
    done = catalog_store.reviewed()
    accessory_settings, hair_settings = accessories.load(), hair_motion.load()
    catalog, found = None, {}
    for key in changed:
        slot, _, item = key.partition("/")
        if key in done:
            continue
        if slot == hair_motion.HAIR_SLOT:
            if item in hair_settings:
                found[key] = REALIGN_REDRAWN
        elif item in accessory_settings:
            catalog = Catalog() if catalog is None else catalog
            try:
                wrong = accessories.errors({item: accessory_settings[item]}, catalog)
            except Exception:  # noqa: BLE001 - a drawing the checker cannot read is one the settings do not fit
                wrong = True
            found[key] = REALIGN_NOT_FITTING if wrong else REALIGN_REDRAWN
    return found


def load_catalog(body):
    """POST /api/catalogs/load {"master"} -> ({"same": name}, 200) when that master is loaded already; else checked
    (catalog_store.check_master: ValueError, Korean) and a job queued -> ({"job": id}, 202). 409 while a load is going
    (a second would make the same version again)."""
    if not isinstance(body, dict) or "master" not in body:
        raise ValueError('내용은 {"master": 카탈로그 json}이어야 합니다')
    master = body["master"]
    if isinstance(master, dict):
        same = catalog_store.find_same(master)
        if same:
            return {"same": same}, HTTPStatus.OK
    catalog_store.check_master(master)
    with catalog_lock:  # (the check and the queuing as one: two at once never both go)
        with lock:
            going = any(j["action"] == "catalog" and j["state"] in ("queued", "running") for j in jobs.values())
        if going:
            return {"error": "이미 카탈로그를 불러오고 있습니다. 끝난 뒤에 다시 해 주세요."}, HTTPStatus.CONFLICT
        job = new_job([], None, False, f"카탈로그 불러오기: {master['version']}", "catalog", inputs={"master": master})
    return {"job": job["id"]}, HTTPStatus.ACCEPTED


def run_catalog(job, progress):
    """A load job: the master loaded into a version folder of its own (catalog_store.load_master: nothing is left in
    the list when it fails) -> {"name", "diff"}. It is not switched to. "diff" is None for a load with no version in use
    to compare with, else the counts of meta.json's diff: {"from", "added", "removed", "changed", "carried", "sameBase"}."""
    inputs = create_inputs.pop(job["id"], None)
    if inputs is None:
        raise JobFailed("불러올 카탈로그를 찾지 못했습니다. 다시 불러와 주세요")
    try:
        # (the step after the assets has no count: the page shows a job's message when it has no total)
        name = catalog_store.load_master(inputs["master"], lambda done, total: progress(done, total, f"에셋 {done}/{total}"),
                                         say=lambda text: progress(0, 0, text))
    except Exception as e:  # noqa: BLE001 - a master the bundler cannot read fails in its own words: said in Korean
        raise JobFailed(f"카탈로그를 불러오지 못했습니다: {e}") from None
    return {"name": name, "diff": loaded_diff(name)}


def loaded_diff(name):
    """The counts of the diff in the meta.json of the version folder `name` (None without one); the lists stay in the
    file. "carried" counts items: the base body's fragments (catalog_art.BASE_KEY) are in the list but not in the count."""
    try:
        diff = json.loads((catalog_store.catalogs_dir() / name / "meta.json").read_text(encoding="utf-8")).get("diff")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(diff, dict):
        return None
    counts = {key: len(diff.get(key) or []) for key in ("added", "removed", "changed")}
    counts["carried"] = sum(1 for key in diff.get("carried") or [] if key != catalog_art.BASE_KEY)
    return {"from": diff.get("from"), **counts, "sameBase": bool(diff.get("sameBase"))}


class JobFailed(Exception):
    """A job that could not be done for a reason the designer can act on (the message, Korean): failed without a
    traceback in its log."""


def load_app_settings():
    """In the app (AVATAR_DATA_DIR given) the settings saved in its data folder's .env.local, set in os.environ as the
    server starts: no ./studio.sh exports them there, and the settings screen's would be gone at every start. Only
    APP_ENV_NAMES, a variable the environment has already winning; nothing from a checkout (./studio.sh's). -> the names
    set (never their values: the key is one)."""
    if not app_paths.in_app_data():
        return []
    return local_settings.load_env_names(local_settings.ENV_FILE, APP_ENV_NAMES)


def clean_ai_settings(body):
    """{variable: value} of a POST /api/motion-ai/settings body to write. A field left out, or an empty apiKey, keeps
    what is set. ValueError (Korean, never with the key in it) for a value that cannot be one."""
    if not isinstance(body, dict):
        raise ValueError("설정은 JSON 객체여야 합니다")
    unknown = set(body) - set(SETTING_NAMES)
    if unknown:
        raise ValueError(f"모르는 설정: {', '.join(sorted(str(k)[:40] for k in unknown))}")
    out = {}
    if body.get("mode") is not None:
        if body["mode"] not in local_settings.MODES:
            raise ValueError(f"연결 방식은 {', '.join(local_settings.MODES)} 중 하나여야 합니다")
        out["MOTION_AI"] = body["mode"]
    key = body.get("apiKey")
    if key is not None:
        if not isinstance(key, str):
            raise ValueError("API 키는 글이어야 합니다")
        key = key.strip()
        if key and (len(key) > API_KEY_MAX or not key.isprintable() or any(c.isspace() for c in key)):
            raise ValueError("API 키에는 공백·줄바꿈·제어 문자를 넣을 수 없습니다")
        if key:
            out["ANTHROPIC_API_KEY"] = key
    if body.get("model") is not None:
        if not isinstance(body["model"], str) or not MODEL_ID.fullmatch(body["model"]):
            raise ValueError("모델 이름은 영문·숫자·.-_:@ 100자까지여야 합니다")
        out["MOTION_AI_MODEL"] = body["model"]
    if body.get("effort") is not None:
        if body["effort"] not in local_settings.EFFORTS:
            raise ValueError(f"effort는 {', '.join(local_settings.EFFORTS)} 중 하나여야 합니다")
        out["MOTION_AI_EFFORT"] = body["effort"]
    most = body.get("maxTokens")
    if most is not None:
        lo, hi = local_settings.MAX_TOKENS_RANGE
        if isinstance(most, bool) or not isinstance(most, int) or not lo <= most <= hi:
            raise ValueError(f"최대 토큰은 {lo:,}~{hi:,} 사이의 정수여야 합니다")
        out["MOTION_AI_MAX_TOKENS"] = str(most)
    return out


def save_ai_settings(body):
    """POST /api/motion-ai/settings: the values written to .env.local (local_settings.ENV_FILE) and set in os.environ,
    which the AI connection reads -> the settings as the screen shows them (local_settings.ai_settings: no key)."""
    values = clean_ai_settings(body)
    with settings_lock:
        for name, value in values.items():
            local_settings.write_env_value(local_settings.ENV_FILE, name, value)
            os.environ[name] = value
    return local_settings.ai_settings()


def _clean_ask(body):
    """{"request", "style", "baseName", "base", "images", "fromId", "draft", "draftMotion", "area", "had"} of a body
    that asks the AI (a make or a plan); ValueError (Korean) when it is not one: an empty or too long request, a base
    that is no motion, images the AI cannot take (motion_ai's types, sizes and count), a style there is none of, a
    draft not kept, an area (사용자 설정) motion_brief.clean_area refuses. With "fromDraft" the base is that draft's own
    (a "base" sent with it is not read) and "draft" its kept record. "had" the graphics' names of the base and that
    draft (a graphic of none of them is new)."""
    if not isinstance(body, dict):
        raise ValueError("요청은 JSON 객체여야 합니다")
    request = body.get("request")
    if not isinstance(request, str) or not request.strip():
        raise ValueError("요청을 적어 주세요")
    request = request.strip()
    if len(request) > CREATE_REQUEST_MAX:
        raise ValueError(f"요청은 {CREATE_REQUEST_MAX}자까지 쓸 수 있습니다")
    style = "reuse" if body.get("style") is None else body["style"]
    if not isinstance(style, str) or style not in motion_ai.STYLES:
        raise ValueError(f"방식은 {', '.join(motion_ai.STYLES)} 중 하나여야 합니다")
    draft = draft_motion = from_id = None
    base_name, base = body.get("base") or None, None
    if body.get("fromDraft") is not None:
        from_id = body["fromDraft"]
        draft, draft_motion = read_draft(from_id)  # (ValueError, Korean, for an id that is not one or a draft not kept)
        base_name = draft.get("base") or None
        gone = "이어서 고칠 시안의 베이스 모션을 찾지 못했습니다"
    else:
        gone = "베이스 모션을 찾지 못했습니다"
    if base_name is not None:
        if not isinstance(base_name, str):  # (a list or an object is no motion's name, nor a key to look up)
            raise ValueError("베이스는 모션 이름(글)이어야 합니다")
        base = base_motion(base_name)
        if base is None:
            raise ValueError(f"{gone}: {base_name[:64]}")
    images = body.get("images") or None
    try:
        motion_ai.image_blocks(images)  # (the checks the AI's request makes of them, before a job is queued)
    except motion_ai.MotionAIError as e:
        raise ValueError(str(e)) from None
    area = motion_brief.clean_area(body.get("area"))  # (ValueError, Korean: the screen's own value, never fitted)
    mark = motion_brief.clean_mark(body.get("mark"))  # (likewise: a mark that cannot be brought in is refused)
    had = {g["name"] for m in (base, draft_motion) if m is not None for g in m.graphics or []}
    return {"request": request, "style": style, "baseName": base_name, "base": base, "images": images,
            "fromId": from_id, "draft": draft, "draftMotion": draft_motion, "area": area, "had": had, "mark": mark}


def mark_tracks(base, mark):
    """The base's tracks that play the shape of the mark brought in (motion_parts.part_of_track as the mark's own part:
    `mark:<clip>`), sorted; [] with no base or no mark. These are left out of the make (drop) so the mark shows once."""
    if base is None or mark is None:
        return []
    part = motion_parts.part_of_track(mark)
    return sorted(t for t in {*base.bones, *base.morphs, *base.opacity, *base.tints}
                  if motion_parts.part_of_track(t) == part)


def unpicked_marks(base, mark):
    """The marks of the 기호 box (motion_brief.IMPORTABLE) the base plays other than the one picked (`mark`, or None:
    none picked), each with the base's tracks of it (mark_tracks): {mark: [tracks]}. The made motion shows only the mark
    the designer picked, so these are left out of it (and out of the base as the maker previews it). Marks the box has
    not got (관자놀이 땀, 입김, 가슴 두근, 윙크 별) are the base's as they are."""
    return {m: got for m in motion_brief.IMPORTABLE if m != mark and (got := mark_tracks(base, m))}


def without_unpicked_marks(motion, unpicked):
    """A copy of the Motion without the tracks of `unpicked` (unpicked_marks), or the Motion itself when there are
    none: what the maker previews a base as."""
    tracks = {t for got in unpicked.values() for t in got}
    if not tracks:
        return motion
    return dataclasses.replace(motion, **{field: {k: v for k, v in getattr(motion, field).items() if k not in tracks}
                                          for field in ("bones", "morphs", "opacity", "tints")})


def with_mark_shown(motion, mark):
    """A copy of the base Motion that plays the mark picked (`mark`, or None: none) as a make starts it where the base
    does not play it (mark_tracks): its graphic (motion_brief.imported_graphic, drawn as the mark is, shown through
    the base's face span; with_imported) added. The Motion itself when there is no mark, the base plays it, or the
    base's graphics fill the motion (motion_graphics.MAX_GRAPHICS: a make has no room for it either)."""
    if mark is None or mark_tracks(motion, mark) or len(motion.graphics or []) >= motion_graphics.MAX_GRAPHICS:
        return motion
    graphics = motion_graphics.clean_graphics([motion_brief.imported_graphic(mark, motion.frames, motion.face_span)],
                                              motion.frames, [])
    bones, opacity = motion_graphics.graphic_tracks(graphics, motion.frames)
    return dataclasses.replace(motion, bones={**motion.bones, **bones}, opacity={**motion.opacity, **opacity},
                               graphics=copy.deepcopy(motion.graphics or []) + motion_graphics.defs(graphics))


def drop_unpicked_marks(answer, unpicked, fixes):
    """The AI's answer (before clean_edit) with the base's tracks of the marks not picked (unpicked_marks) in its "drop"
    too, each mark said in `fixes`. An answer that is no object or whose drop is no list is left for clean_edit to
    refuse; the answer given is not changed."""
    if not unpicked or not isinstance(answer, dict) or not isinstance(answer.get("drop", []), list):
        return answer
    had = answer.get("drop", [])
    more = [t for got in unpicked.values() for t in got if t not in had]
    if not more:
        return answer
    for m, got in unpicked.items():
        if any(t not in had for t in got):
            fixes.append(f"베이스의 기호 {motion_brief.mark_label(m)}: 뺌 (기호 칸에서 고르지 않음)")
    return {**answer, "drop": list(had) + more}


def without_unpicked_clips(edit, mark, fixes):
    """The cleaned edit layer without the marks it plays (edit["marks"]) that are the clip of a mark of the 기호 box
    other than the one picked (`mark`, or None): only the mark picked shows. Each said in `fixes`; the edit given is
    not changed."""
    keep = motion_brief.mark_clip(mark) if mark is not None else None
    barred = {motion_brief.mark_clip(m) for m in motion_brief.IMPORTABLE} - {keep}
    gone = [x for x in edit.get("marks") or [] if x["name"] in barred]
    if not gone:
        return edit
    for name in dict.fromkeys(x["name"] for x in gone):
        fixes.append(f"{motion_parts.label(f'mark:{name}')}: 뺌 (기호 칸에서 고르지 않음)")
    return {**edit, "marks": [x for x in edit["marks"] if x["name"] not in barred]}


def _with_parts(parts, more):
    """The parts with each of `more` not in them (motion_parts.in_scope) added; [] (the whole motion) stays []."""
    if not parts:
        return parts
    return list(parts) + [p for p in more if not motion_parts.in_scope(p, parts)]


def _compare_of(ask):
    """(the compare record of a make: {"draft": id} | {"base": name} | None, the Motion it is compared with or None):
    the draft it goes on from, else its base, else none (made from rest)."""
    if ask["fromId"] is not None:
        return {"draft": ask["fromId"]}, ask["draftMotion"]
    if ask["base"] is not None:
        return {"base": ask["baseName"]}, ask["base"]
    return None, None


PLAN_UNREADABLE = "연출안을 읽지 못했습니다"


def _clean_body_plan(given, base, scope):
    """(the cleaned plan, what cleaning fixed) of a plan a body carries (the card's: motion_plan.clean_plan with the
    base and the scope's parts); ValueError (Korean: PLAN_UNREADABLE and why) for one it refuses."""
    try:
        return motion_plan.clean_plan(given, base, scope or None)
    except ValueError as e:
        raise ValueError(f"{PLAN_UNREADABLE}: {e}") from None


def plan_parts(plan):
    """The parts a plan's items name (motion_parts' ids, in the items' order, each once): what a make of it is compared
    in (outside_of). [] when none."""
    return list(dict.fromkeys(p for item in plan["items"] for p in item["parts"]))


def clean_create(body):
    """What a create job needs (create_inputs) from a POST /api/motion-create body: {"request", "baseName", "base",
    "images", "style", "previous", "fromId", "plan", "planFixes", "scope", "parts", "compare", "compareMotion",
    "area", "had"}; ValueError (Korean) when it is not one (_clean_ask; a body with "brief", the form before the plan:
    motion_plan.OLD_PLAN; a plan motion_plan.clean_plan refuses, PLAN_UNREADABLE and why; a scope clean_scope refuses;
    a plan motion_plan.plan_block says cannot be made: that sentence, before the AI is paid). The plan is cleaned with
    the base and the scope (what cleaning fixed in "planFixes"); size own on a graphic of it other than the mark brought
    in's is a mark's size (motion_brief.own_only_imported, said there too); the base's items of the 기호 칸's marks are
    removed exactly when the mark picked is none of theirs (motion_plan.held_to_mark, as the card shows them). With "fromDraft" previous is that draft's
    kept, cleaned edit layer, its reasons emptied (the draft keeps its own): the AI is never given an edit layer the
    body carries (a field the make does not take is not read at all). "scope" the parts the body chose, "parts" those
    the made motion is compared in (the plan's items' parts when there is a plan and they name any, else the scope's;
    [] the whole motion); "area" the area the designer drew (사용자 설정) or None, "had" the graphics of the base and
    the draft gone on from. "mark" the existing mark the designer brought in (기호 가져와서 고치기: a key of
    motion_brief.IMPORTABLE) or None; "markOwned" whether the base or that draft has its graphic already (then that
    one is changed: the AI is not told to bring another in), "markDrop" the base's tracks that play the mark
    (mark_tracks: left out of the make), "unpicked" the base's other marks of the 기호 box with their tracks
    (unpicked_marks: left out too). With a mark its graphic is in the scope told (when one is chosen) and its graphic
    and the base's mark left out are in the parts compared."""
    ask = _clean_ask(body)
    if body.get("brief") is not None:   # (the brief's card is gone: the screen asks for a plan anew)
        raise ValueError(motion_plan.OLD_PLAN)
    previous = None
    if ask["draft"] is not None:
        previous = ask["draft"].get("edit")
        if not isinstance(previous, dict):
            raise ValueError("시안 파일을 읽지 못했습니다. 다시 만들어 주세요")
        if previous.get("reasons"):
            previous = {**previous, "reasons": []}
    mark = ask["mark"]
    name = motion_brief.IMPORTABLE[mark] if mark is not None else None
    owned = name in ask["had"]
    scope = motion_brief.clean_scope(body.get("scope"))
    if mark is not None:   # (before the plan is cleaned with it, as clean_plan_request does)
        scope = _with_parts(scope, [f"graphic:{name}"])
    plan, plan_fixes = None, []
    if body.get("plan") is not None:
        plan, plan_fixes = _clean_body_plan(body["plan"], ask["base"], scope)
        plan, more = motion_brief.own_only_imported(plan, mark)   # (own: the mark brought in's alone)
        plan_fixes = plan_fixes + more
        blocked = motion_plan.plan_block(plan, mark)   # (no AI paid for a motion at rest or a pick not made)
        if blocked:
            raise ValueError(blocked)
        plan, more = motion_plan.held_to_mark(plan, mark)   # (the base's marks: the 기호 칸 decides, as on the card)
        plan_fixes = plan_fixes + more
    drop = mark_tracks(ask["base"], mark)
    parts = (plan_parts(plan) if plan is not None else []) or scope
    if mark is not None:
        parts = _with_parts(parts, [f"graphic:{name}"] + ([motion_parts.part_of_track(mark)] if drop else []))
    compare, compare_motion = _compare_of(ask)
    return {"request": ask["request"], "baseName": ask["baseName"], "base": ask["base"], "images": ask["images"],
            "style": ask["style"], "previous": previous, "fromId": ask["fromId"], "plan": plan,
            "planFixes": plan_fixes, "scope": scope, "parts": parts,
            "compare": compare, "compareMotion": compare_motion, "area": ask["area"], "had": ask["had"],
            "mark": mark, "markOwned": owned, "markDrop": drop, "unpicked": unpicked_marks(ask["base"], mark)}


def clean_draft_selection(selection):
    """The selection of a body ({slot: item id or None}); ValueError (Korean) otherwise."""
    if not isinstance(selection, dict) or not all(isinstance(k, str) and (v is None or isinstance(v, str))
                                                  for k, v in selection.items()):
        raise ValueError("selection은 {슬롯: 아이템 id 또는 null}이어야 합니다")
    return selection


def clean_plan_request(body):
    """What a plan job needs (create_inputs) from a POST /api/motion-plan body: {"request", "base", "images", "style",
    "scope", "previousPlan", "keep", "selection", "had", "area", "mark"}; ValueError (Korean) when it is not one
    (_clean_ask, a scope clean_scope refuses, a plan clean_plan refuses: PLAN_UNREADABLE and why, a "planRequest" that
    is no text, a selection that is none). "previousPlan" the card's plan to refine (the body's "plan", cleaned with
    the base and the scope; None: a plan asked anew, a draft's own plan is not read here: the screen opens it as the
    card and sends it back to refine it); "keep" whether the refined plan keeps what the designer left uncommented
    (motion_plan.keep_uncommented): True when the request is the one that plan was asked with, which the body says in
    "planRequest" (the text the screen asked it with; left out: the same), False when it changed (the plan is then the
    AI's whole); "planRequest" that request when it changed (the AI is told it with the new one; an empty or too long
    one is refused), else None; "continuing" whether that changed request goes on from a draft ("fromDraft" with the
    plan: the AI is told the plan made the motion gone on from, motion_ai.CONTINUE_TEXT, in place of
    REQUEST_CHANGED_TEXT). "had" the graphics' names of the base and the draft gone on from (a plan's graphic of none of them is
    new); "area" the area the designer drew (사용자 설정) or None; "mark" the existing mark the designer brought in or
    None (its graphic is in the scope told, when one is chosen)."""
    ask = _clean_ask(body)
    scope = motion_brief.clean_scope(body.get("scope"))
    if ask["mark"] is not None:
        scope = _with_parts(scope, [f"graphic:{motion_brief.IMPORTABLE[ask['mark']]}"])
    previous = keep = plan_request = None
    if body.get("plan") is not None:
        previous, _ = _clean_body_plan(body["plan"], ask["base"], scope)
        asked = body.get("planRequest")
        if asked is not None and not isinstance(asked, str):
            raise ValueError("planRequest는 글이어야 합니다")
        keep = asked is None or asked.strip() == ask["request"]
        if not keep:
            if not asked.strip() or len(asked.strip()) > CREATE_REQUEST_MAX:
                raise ValueError(f"planRequest는 {CREATE_REQUEST_MAX}자까지의 글이어야 합니다")
            plan_request = asked.strip()
    selection = clean_draft_selection(body.get("selection"))
    return {"request": ask["request"], "base": ask["base"], "images": ask["images"], "style": ask["style"],
            "scope": scope, "previousPlan": previous, "keep": bool(keep), "planRequest": plan_request,
            "continuing": plan_request is not None and ask["fromId"] is not None,
            "selection": selection, "had": ask["had"], "area": ask["area"], "mark": ask["mark"]}


def create_label(request, what="모션 만들기"):
    return f"{what}: " + " ".join(request.split())[:LOGGED_REQUEST]


def prune_drafts():
    """Only the DRAFTS_KEPT newest drafts are kept."""
    try:
        drafts = sorted(DRAFTS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in drafts[DRAFTS_KEPT:]:
            path.unlink(missing_ok=True)
    except OSError:
        pass  # (one removed while we looked: the next draft prunes again)


def write_draft(draft):
    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    path = DRAFTS_DIR / f"{draft['id']}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(draft, ensure_ascii=False))
    tmp.replace(path)
    prune_drafts()


def read_draft(draft_id):
    """(the draft's record, its Motion); ValueError (Korean) for an id that is not one or a draft not kept."""
    if not isinstance(draft_id, str) or not DRAFT_ID.fullmatch(draft_id):
        raise ValueError("시안 id가 올바르지 않습니다")
    try:
        draft = json.loads((DRAFTS_DIR / f"{draft_id}.json").read_text())
        return draft, motion_data.motion_from_data(draft["motion"])
    except FileNotFoundError:
        raise ValueError(f"시안을 찾지 못했습니다 (최근 {DRAFTS_KEPT}개만 남습니다)") from None
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("시안 파일을 읽지 못했습니다. 다시 만들어 주세요") from None


drafts_lock = threading.Lock()  # (a save noting its name on a draft's file: one at a time)


def note_saved(draft_id, name):
    """The kept draft's file with "savedAs": the name it was just saved as (the 히스토리 tab shows it), its time as it
    was (prune_drafts keeps the newest by it: a save does not make an old draft new). A file that cannot be read or
    written is left as it is: the motion is saved all the same."""
    path = DRAFTS_DIR / f"{draft_id}.json"
    with drafts_lock:
        try:
            was = path.stat()
            draft = json.loads(path.read_text())
            if not isinstance(draft, dict):
                return
            draft["savedAs"] = name
            tmp = path.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps(draft, ensure_ascii=False))
                # (its time set before it takes the draft's place: pruning never sees it as the newest, even briefly)
                os.utime(tmp, ns=(was.st_atime_ns, was.st_mtime_ns))
                tmp.replace(path)
            except OSError:
                tmp.unlink(missing_ok=True)   # (the draft's file left as it was)
                raise
        except (OSError, ValueError):
            pass


DRAFT_LIST_REQUEST = 120  # a draft's request's characters in the 히스토리 list (one line)


def base_label(base, labels):
    """A draft's base as the 히스토리 list names it: None for none (made from scratch), 가져온 Lottie for one handed
    in, a motion by its label (`labels`: catalog_rig.motion_labels), else its name."""
    if not isinstance(base, str) or not base:
        return None
    if IMPORT_BASE.fullmatch(base):
        return "가져온 Lottie"
    return labels[base][1] if base in labels else base


def listed_draft(path):
    """{"id", "created", "request", "base", "from", "plan", "savedAs", "graphics"} of a kept draft's file for the
    히스토리 list, or None for one that cannot be read (not JSON, not a draft's record). Its words are as kept: the page
    escapes them."""
    try:
        draft = json.loads(path.read_text())
        created = draft.get("created")
        if not isinstance(created, (int, float)) or isinstance(created, bool):
            created = path.stat().st_mtime   # (a draft kept before its time was)
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(draft.get("motion"), dict):
        return None
    request, base, saved = draft.get("request"), draft.get("base"), draft.get("savedAs")
    graphics = draft.get("graphics") if isinstance(draft.get("graphics"), list) else []
    return {"id": path.stem, "created": created,
            "request": " ".join(request.split())[:DRAFT_LIST_REQUEST] if isinstance(request, str) else "",
            "base": base if isinstance(base, str) and base else None,
            "from": draft["from"] if isinstance(draft.get("from"), str) else None,
            "plan": isinstance(draft.get("plan"), dict), "savedAs": saved if isinstance(saved, str) else None,
            "graphics": [g["name"] for g in graphics if isinstance(g, dict) and isinstance(g.get("name"), str)]}


def list_drafts():
    """GET /api/motion-drafts -> {"works": [{"drafts": [...]}], "kept": DRAFTS_KEPT}: the kept drafts (listed_draft:
    only DRAFTS_DIR is read, and the motions' labels) by work, a first draft and every draft gone on from it ("from",
    through the drafts kept: one whose "from" is not kept starts a work of its own), each work's drafts in make order
    (by "created"), the works newest first (by their newest draft's)."""
    try:
        paths = [p for p in DRAFTS_DIR.glob("*.json") if DRAFT_ID.fullmatch(p.stem)]
    except OSError:
        paths = []
    labels = catalog_rig.motion_labels()
    drafts = [{**d, "baseLabel": base_label(d["base"], labels)} for d in map(listed_draft, paths) if d is not None]
    return {"works": works_of(drafts), "kept": DRAFTS_KEPT}


def works_of(drafts):
    """[{"drafts": [...]}] of listed drafts ({"id", "created", "from", ...}) by work: a first draft and every draft gone
    on from it ("from", through the drafts given: one whose "from" is not among them starts a work of its own), each
    work's drafts in make order (by "created"), the works newest first (by their newest draft's)."""
    by_id = {d["id"]: d for d in drafts}

    def first(d):
        seen = {d["id"]}
        while d["from"] in by_id and d["from"] not in seen:
            d = by_id[d["from"]]
            seen.add(d["id"])
        return d["id"]

    works = {}
    for d in by_id.values():
        works.setdefault(first(d), []).append(d)
    listed = [sorted(w, key=lambda d: (d["created"], d["id"])) for w in works.values()]
    listed.sort(key=lambda w: (w[-1]["created"], w[-1]["id"]), reverse=True)
    return [{"drafts": w} for w in listed]


def opened_draft(draft_id):
    """GET /api/motion-drafts/<id>: the kept draft's result as a make gives it (draft_result) with its "request",
    "savedAs" and "created", for the 히스토리 tab to put in 이력. ValueError (read_draft's Korean) otherwise."""
    draft, _ = read_draft(draft_id)
    if not isinstance(draft, dict):
        raise ValueError("시안 파일을 읽지 못했습니다. 다시 만들어 주세요")
    request, saved, created = draft.get("request"), draft.get("savedAs"), draft.get("created")
    return {**draft_result({**draft, "id": draft_id}), "request": request if isinstance(request, str) else "",
            "savedAs": saved if isinstance(saved, str) else None,
            "created": created if isinstance(created, (int, float)) and not isinstance(created, bool) else None}


def base_motion(name):
    """The Motion a make's base `name` names, or None when there is none: a motion of the studio's (the code's and the
    designer's: catalog_rig.all_motions), or `import:<id>`, a Lottie handed in (import_lottie) that is still kept. Every
    place that reads a base by its name asks here, so a name is understood the same everywhere."""
    if not isinstance(name, str):   # (a list or an object is no motion's name, nor a key to look up)
        return None
    if IMPORT_BASE.fullmatch(name):
        try:
            record = json.loads((IMPORTS_DIR / f"{name.split(':', 1)[1]}.json").read_text(encoding="utf-8"))
            return motion_data.motion_from_data(record["motion"])
        except Exception:  # noqa: BLE001 - not there (the newest IMPORTS_KEEP stay) or not a motion: no base
            return None
    return catalog_rig.all_motions().get(name)


def prune_imports(newest=None):
    """Only the IMPORTS_KEEP newest imported files are kept (`newest`, the one just written, is the newest all the same
    when the clock of the files cannot tell it from the others)."""
    try:
        kept = sorted(IMPORTS_DIR.glob("*.json"), key=lambda p: (p == newest, p.stat().st_mtime_ns), reverse=True)
        for path in kept[IMPORTS_KEEP:]:
            path.unlink(missing_ok=True)
    except OSError:
        pass  # (one removed while we looked: the next import prunes again)


UNREADABLE_MARKER = "가져온 Lottie의 모션 데이터를 읽을 수 없습니다"


def read_marker(marker):
    """(label, kind, name, Motion) of the marker (what export_lottie writes in a Lottie's meta[MARKER_KEY]) of a Lottie
    handed in; ValueError (UNREADABLE_MARKER and why, Korean) unless it is a marker of this format: its label not blank,
    at most IMPORT_LABEL_MAX characters and with no line break or control character, its name none or a motion's name
    (MOTION_NAME), its motion one motion_data.check_motion_data passes (its name, frames, names, keys, eases and colors:
    what reaches the AI's prompt and the screen is as the studio's own motions are; at most IMPORT_FRAMES_MAX frames)
    whose graphics are as the maker leaves them (user_motions._check_graphics: a file is not a paid answer, nothing is
    fixed). A kind that is none of user_motions.KINDS is 동작. What the file holds is never quoted back."""
    def unreadable(why):
        return ValueError(f"{UNREADABLE_MARKER}: {why}")
    if not isinstance(marker, dict):
        raise unreadable("표식이 객체가 아닙니다")
    version = marker.get("format")
    if type(version) is not int or version != MARKER_FORMAT:   # (not True, nor 1.0)
        raise unreadable("지원하지 않는 표식 형식입니다")
    label = marker.get("label")
    if not isinstance(label, str) or not label.strip() or len(label) > IMPORT_LABEL_MAX \
            or any(unicodedata.category(c) in LABEL_BARRED for c in label):
        raise unreadable(f"표시 이름은 공백이 아닌 {IMPORT_LABEL_MAX}자 이하여야 하고 줄바꿈·제어 문자는 넣을 수 없습니다")
    name = marker.get("name")
    if name is not None and (not isinstance(name, str) or not MOTION_NAME.fullmatch(name)):
        raise unreadable("모션 이름이 맞지 않습니다")
    data = marker.get("motion")
    if not isinstance(data, dict):
        raise unreadable("모션 데이터가 없습니다")
    try:
        motion_data.check_motion_data(data, IMPORT_FRAMES_MAX)
    except ValueError as e:   # (a fixed sentence: it never has what the file holds in it)
        raise unreadable(str(e)) from None
    try:
        motion = motion_data.motion_from_data(data)
    except Exception:  # noqa: BLE001 - whatever is wrong with the data, it is one answer
        raise unreadable("모션 데이터의 모양이 맞지 않습니다") from None
    try:
        user_motions._check_graphics(motion, data.get("graphics"))
    except Exception:  # noqa: BLE001 - its sentences quote the file's own words: not sent back
        raise unreadable("모션의 그림이 맞지 않습니다") from None
    kind = marker["kind"] if marker.get("kind") in user_motions.KINDS else "동작"
    return label.strip(), kind, name, motion


def import_lottie(body):
    """POST /api/motion-create/import {"lottie": a Lottie} (what the maker's 「Lottie 가져오기」 hands in):
    - a Lottie that carries no marker is only for reference -> {"reference": True, "label": its "nm" (40 characters, or "")};
    - one that carries its motion (read_marker) whose name is a motion of the studio's, the very motion -> {"base": that
      name, "label", "known": True}, nothing written;
    - any other is written to IMPORTS_DIR as the base `import:<id>` (id: the first 16 characters of the sha256 of its label,
      kind and motion, so the same one handed in twice is one base, and the newest again), the IMPORTS_KEEP newest kept
      -> {"base", "label", "known": False, "frames"}.
    ValueError (Korean) for a body that is no Lottie and a marker that cannot be read (read_marker)."""
    lottie = body.get("lottie") if isinstance(body, dict) else None
    if not isinstance(lottie, dict):
        raise ValueError("Lottie(JSON)가 아닙니다")
    meta = lottie.get("meta")
    if not isinstance(meta, dict) or MARKER_KEY not in meta:
        nm = lottie.get("nm")
        return {"reference": True, "label": nm[:IMPORT_LABEL_MAX] if isinstance(nm, str) else ""}
    label, kind, name, motion = read_marker(meta[MARKER_KEY])
    data = motion_data.motion_to_data(motion)
    known = catalog_rig.all_motions().get(name) if name is not None else None
    if known is not None and json.loads(json.dumps(motion_data.motion_to_data(known))) == json.loads(json.dumps(data)):
        return {"base": name, "label": label, "known": True}
    record = {"label": label, "kind": kind, "motion": data}
    try:
        sorted_text = json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        import_id = hashlib.sha256(sorted_text.encode("utf-8")).hexdigest()[:16]
        text = json.dumps(record, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:   # (a lone surrogate in a name: its message quotes it)
        raise ValueError(f"{UNREADABLE_MARKER}: 글자를 읽을 수 없습니다") from None
    path = IMPORTS_DIR / f"{import_id}.json"
    with imports_lock:
        try:
            IMPORTS_DIR.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(text)
            tmp.replace(path)   # (written again when it is there: the file's time is the base's, and it is the newest)
        except OSError:
            raise ValueError("가져온 Lottie를 보관하지 못했습니다") from None
        prune_imports(path)
    return {"base": f"import:{import_id}", "label": label, "known": False, "frames": motion.frames}


# ---------------------------------------------------------------- Lottie 다시 가져오기
REIMPORT_BODY_MAX = 32 * 1024 * 1024   # bytes: a Lottie handed back (the studio's biggest exports are a few MB)
REIMPORT_REQUEST = "Lottie 다시 가져오기"
REIMPORT_NO_TARGET = "대체할 내 모션을 찾지 못했습니다"
REIMPORT_UNCHANGED = "바뀐 것이 없습니다"


def reimport_original(catalog, name, avatar):
    """(the original Lottie, the items' rigs, the motion type) of a marker's motion composed again for the avatar it
    names, when its pieces are still those it was made of (catalog_rig.compose_stamp equal to the marker's); else
    (None, None, "human"): the Lottie is read as an older one, its bones alone."""
    if avatar is None or name is None or name not in catalog_rig.all_motions():
        return None, None, "human"
    selection = avatar["selection"]
    try:
        if catalog_rig.compose_stamp(catalog, selection, name) != avatar["stamp"]:
            return None, None, "human"
        original, missing = catalog_rig.compose(catalog, selection, name)
        motion_type, _, _ = motion_types.type_of_selection(catalog, selection)
    except Exception:  # noqa: BLE001 - an avatar this catalog cannot make (another version's items): an older file's way
        return None, None, "human"
    if original is None or missing:
        return None, None, "human"
    shared = catalog_rig.shared_rigs(catalog)
    with acting_lock:
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        rigs = []
        for slot, item in catalog.selected_items(selection):
            src = catalog_rig.rig_source(shared, slot, item)
            if src not in acting_state["rigs"]:
                acting_state["rigs"][src] = catalog_rig.item_rig(catalog, *src, acting_state["head_box"])
            rigs.append(acting_state["rigs"][src][1])
    return original, rigs, motion_type


def reimport_read(body):
    """(lottie_reimport.Result, {"label", "kind", "name", "motion": the marker's or None}) of a Lottie handed back:
    with the studio's marker (read_marker; its avatar: read_marker_avatar) what was edited in it, without one the bones
    alone (reimport_unmarked). ValueError (Korean, fixed sentences) for a body that is no Lottie or one that cannot be
    read."""
    import lottie_reimport
    lottie = body.get("lottie") if isinstance(body, dict) else None
    if not isinstance(lottie, dict) or not isinstance(lottie.get("layers"), list):
        raise ValueError("Lottie(JSON)가 아닙니다")
    meta = lottie.get("meta")
    try:
        if not isinstance(meta, dict) or MARKER_KEY not in meta:
            nm = lottie.get("nm")
            label = (import_label(nm) if isinstance(nm, str) else "") or "Lottie"
            return lottie_reimport.reimport_unmarked(lottie), {"label": label, "kind": "동작", "name": None,
                                                               "motion": None}
        label, kind, name, motion = read_marker(meta[MARKER_KEY])
        catalog = Catalog()
        original, rigs, motion_type = reimport_original(catalog, name, read_marker_avatar(meta[MARKER_KEY]))
        result = lottie_reimport.reimport(lottie, motion, original, rigs, motion_type)
    except lottie_reimport.Unreadable as e:
        raise ValueError(f"가져온 Lottie를 읽을 수 없습니다: {e}") from None
    except (TypeError, KeyError, AttributeError, IndexError):  # (a shape the reader did not expect: one answer)
        raise ValueError("가져온 Lottie를 읽을 수 없습니다: 레이어의 모양이 맞지 않습니다") from None
    return result, {"label": label, "kind": kind, "name": name, "motion": motion}


def reimport_mine():
    """[{"name", "label"}] of my motions that read as motions (only those can be replaced), by name."""
    out = []
    for path in sorted(user_motions.USER_MOTIONS_DIR.glob("u_*.json")):
        record = readable_user_motion(path, path.stem)
        if record is not None:
            out.append({"name": path.stem, "label": record["label"]})
    return out


def reimport_check(body):
    """POST /api/motion-reimport/check {"lottie"} -> {"label", "kind", "name" (the marker's motion's, or null),
    "frames", "read": {"bones", "morphs", "opacity", "tints": how many were read}, "skipped", "fixes", "notes" (fixed
    sentences), "changed", "replaceable": [{"name", "label"}] my motions (the marker's first when it is one of them),
    "changedSince": that motion of mine is no longer the marker's (replacing it loses what was done since)}. Nothing
    written."""
    result, info = reimport_read(body)
    replaceable = reimport_mine()
    replaceable.sort(key=lambda r: r["name"] != info["name"])
    since = False
    if info["motion"] is not None and any(r["name"] == info["name"] for r in replaceable):
        record = readable_user_motion(user_motions.USER_MOTIONS_DIR / f"{info['name']}.json", info["name"])
        since = record is not None and json.loads(json.dumps(record["motion"])) != \
            json.loads(json.dumps(motion_data.motion_to_data(info["motion"])))
    return {"label": info["label"], "kind": info["kind"], "name": info["name"], "frames": result.motion.frames,
            "read": result.read, "skipped": result.skipped, "fixes": result.fixes, "notes": result.notes,
            "changed": result.changed, "replaceable": replaceable, "changedSince": since}


def reimport_new_name(name):
    """u_<the marker's motion's name> (letters, digits and _ only), else u_lottie: the first free of it (_2, _3, ...)."""
    stem = name[2:] if isinstance(name, str) and name.startswith("u_") else name or "lottie"
    stem = re.sub(r"[^a-z0-9_]", "_", stem.lower()).strip("_")[:40] or "lottie"
    return user_motions._free_name(f"u_{stem}")


def reimport_save(body):
    """POST /api/motion-reimport/save {"lottie", "as": "new" | "replace", "target": my motion's name (replace)} ->
    {"name", "label", "trashId" (replace), "deleteJob" (replace: the replaced motion's pieces deleted, as 작업
    가져오기 does; null for none)}. The Lottie is read again (what the page sent of it is not taken). new: a motion of
    mine under u_<name> (its label and kind the marker's, made over the marker's motion); replace: mine of "target"
    to the trash and this in its place, its label and kind kept, marked 테스트 (a change). 400 for nothing changed, a target that
    is none of mine (REIMPORT_NO_TARGET) and an "as" that is neither."""
    how = body.get("as") if isinstance(body, dict) else None
    if how not in ("new", "replace"):
        raise ValueError('as: "new" 또는 "replace"여야 합니다')
    result, info = reimport_read(body)
    if not result.changed:
        raise ValueError(REIMPORT_UNCHANGED)
    base = info["name"]
    if how == "new":
        with user_motions_lock:
            name = reimport_new_name(info["name"])
            label = info["label"][:user_motions.LABEL_MAX].strip() or "Lottie"
            user_motions.save(name, label, info["kind"], dataclasses.replace(result.motion, name=name), {},
                              REIMPORT_REQUEST, base)
        return {"name": name, "label": label}
    target = body.get("target")
    if not isinstance(target, str) or not user_motions.is_user_name(target):
        raise ValueError(REIMPORT_NO_TARGET)
    with user_motions_lock:
        record = readable_user_motion(user_motions.USER_MOTIONS_DIR / f"{target}.json", target)
        if record is None:
            raise ValueError(REIMPORT_NO_TARGET)
        trash_id = user_motions.trash(target)
        # (a change of the motion: 테스트, as any save, user_motions.save)
        user_motions.save(target, record["label"], record["kind"], dataclasses.replace(result.motion, name=target),
                          {}, REIMPORT_REQUEST, base)
    stale = [tuple(key.split("/", 1)) for key, entry in catalog_rig.load_manifest()["items"].items()
             if target in entry.get("motions", {})]
    delete_job = new_job(stale, [target], False, f"Lottie로 대체: {target}", "delete") if stale else None
    return {"name": target, "label": record["label"], "trashId": trash_id,
            "deleteJob": summary(delete_job) if delete_job else None}


def drop_plan_layers(answer, plan, base, fixes):
    """The AI's answer (before clean_edit) with the base's layers the designer removed (✕ on an item the base has:
    motion_plan.plan_drop) in its "drop" too, each item said in `fixes` (its title and how many names it drops). An
    answer that is no object or whose drop is no list is left for clean_edit to refuse; the answer given is not
    changed."""
    if base is None or not isinstance(answer, dict) or not isinstance(answer.get("drop", []), list):
        return answer
    had = list(answer.get("drop", []))
    more = []
    for item in plan["items"]:
        if not (item["removed"] and item["base"]):
            continue
        names = [n for n in motion_plan.plan_drop({**plan, "items": [item]}, base) if n not in had + more]
        if names:
            more += names
            fixes.append(f"항목 {item['title'] or item['id']}: 베이스의 층을 뺌 (연출안에서 뺀 항목, {len(names)}개)")
    return {**answer, "drop": had + more} if more else answer


def drop_redrawn(answer, plan, base, fixes):
    """The AI's answer (before clean_edit) with each graphic of the base named as a graphic the plan draws
    (motion_plan.kept_graphics) in its "drop" too, said in `fixes`: the plan's graphic redraws it, so the motion holds
    one of that name (the plan's, its picked shape locked) and clean_edit does not rename the answer's. An answer that
    is no object or whose drop is no list is left for clean_edit to refuse; the answer given is not changed."""
    if base is None or not isinstance(answer, dict) or not isinstance(answer.get("drop", []), list):
        return answer
    had = list(answer.get("drop", []))
    theirs = {g["name"] for g in base.graphics or []}
    more = [g["name"] for g in motion_plan.kept_graphics(plan) if g["name"] in theirs and g["name"] not in had]
    for name in more:
        fixes.append(f"새 그림 {name}: 베이스의 같은 이름의 그림을 빼고 연출안의 그림으로 다시 그림")
    return {**answer, "drop": had + more} if more else answer


def base_graphics_kept(edit, base):
    """How many of the base's graphics the edit layer keeps (those not in its drop): they count toward the cap."""
    return len({g["name"] for g in (base.graphics or [])} - set(edit["drop"])) if base is not None else 0


def make_room(graphics, kept, keep, need, fixes, said):
    """(the graphics with room for `need` more within motion_graphics.MAX_GRAPHICS, `kept` of the base's counted too;
    whether there is that room): the one way a make makes room. A graphic whose name is in `keep` (the plan's, whose
    shapes the designer picked, and the 기호 box's mark) is never left out; the others (the answer's own) are, from the
    back, each said in `fixes` as `said` (a sentence of {name}). Where leaving all those out would not make the room,
    nothing is left out (nor said). The list given is not changed."""
    graphics = list(graphics)
    fixed = sum(1 for g in graphics if g["name"] in keep)
    if kept + fixed + need > motion_graphics.MAX_GRAPHICS:
        return graphics, kept + len(graphics) + need <= motion_graphics.MAX_GRAPHICS
    while kept + len(graphics) + need > motion_graphics.MAX_GRAPHICS:
        gone = next((g for g in reversed(graphics) if g["name"] not in keep), None)
        if gone is None:
            break
        graphics.remove(gone)
        fixes.append(said.format(name=gone["name"]))
    return graphics, kept + len(graphics) + need <= motion_graphics.MAX_GRAPHICS


def plan_keeps(plan, mark):
    """The names of the graphics a make never leaves out to make room: the plan's (None: none) and the mark's."""
    names = {g["name"] for g in plan["graphics"]} if plan is not None else set()
    return names | ({motion_brief.IMPORTABLE[mark]} if mark is not None else set())


def room_for_plan(edit, plan, base, mark, fixes):
    """The cleaned edit layer with room made, before motion_plan.lock_shapes, for each graphic the plan draws that the
    answer has not got (within motion_graphics.MAX_GRAPHICS with the base's kept: make_room, so lock_shapes never
    leaves one out itself): the answer's own graphics are left out from the back, never the plan's nor the 기호 box's
    mark (an answer's graphic of it keeps its own shape); said. The graphics of items the designer removed are not
    counted (lock_shapes leaves them out, said). The edit given is not changed."""
    gone = {i["graphic"] for i in plan["items"] if i["kind"] == "graphic" and i["removed"]}
    graphics = edit.get("graphics") or []
    stay = [g for g in graphics if g["name"] not in gone]
    have = {g["name"] for g in stay}
    missing = sum(1 for g in motion_plan.kept_graphics(plan) if g["name"] not in have)
    if not missing:
        return edit
    said = f"새 그림 {{name}}: 뺌 (상한 {motion_graphics.MAX_GRAPHICS}개에 연출안의 그림 자리를 냄)"
    left, _ = make_room(stay, base_graphics_kept(edit, base), plan_keeps(plan, mark), missing, fixes, said)
    left = {id(g) for g in left}
    return {**edit, "graphics": [g for g in graphics if id(g) in left or g["name"] in gone]}


def within_graphics_cap(edit, plan, base, mark, fixes):
    """The cleaned edit layer with no more graphics than motion_graphics.MAX_GRAPHICS counting the base's it keeps
    (base_graphics_kept): motion_plan.lock_shapes adds the plan's graphics knowing only the edit's. Past the cap the
    answer's own graphics are left out from the back (make_room: never the plan's nor the 기호 box's mark); only where
    that is not enough (the plan's graphics and the base's alone are past it) the plan's from the back; the mark's
    never; each said. The edit given is not changed."""
    kept = base_graphics_kept(edit, base)
    said = f"새 그림 {{name}}: 뺌 (베이스의 그림 {kept}개와 함께 상한 {motion_graphics.MAX_GRAPHICS}개를 넘어서)"
    if kept + len(edit.get("graphics") or []) <= motion_graphics.MAX_GRAPHICS:
        return edit
    graphics, room = make_room(edit.get("graphics") or [], kept, plan_keeps(plan, mark), 0, fixes, said)
    planned, ours = plan_keeps(plan, None), plan_keeps(None, mark)
    while not room:   # (the plan's and the base's alone are past it: the answer's own first, then the plan's)
        free = [g for g in graphics if g["name"] not in ours]
        if not free:
            break
        gone = next((g for g in reversed(free) if g["name"] not in planned), free[-1])
        graphics.remove(gone)
        fixes.append(said.format(name=gone["name"]))
        room = kept + len(graphics) <= motion_graphics.MAX_GRAPHICS
    return {**edit, "graphics": graphics}


def run_create(job, progress):
    """A create job: the AI asked once (never again by itself), with the plan and the scope if any; its answer
    checked (with a plan: given the plan's length and its graphics' anchors first, motion_brief.prepare of
    motion_plan.plan_frame; the base's layers the designer removed dropped: drop_plan_layers, and the base's graphics
    a graphic of the plan is named as: drop_redrawn), the picked shapes
    locked (motion_plan.lock_shapes, within the cap with the base's graphics: within_graphics_cap), held to the plan's
    places and spans (motion_brief.apply_brief of plan_frame: the canvas fit last) and made into a motion, the draft
    kept (keep_draft) -> {"draftId", DRAFT_RESULT...}: "from" the draft it went on from or None, "plan" the plan or
    None, "outside" the parts changed outside the plan's parts (else the scope) from the draft gone on from (else the
    base), "compare" which one that was, "area" the area the designer drew or None. With an area and no plan the AI
    is told of the area and the make's new graphics (not the base's or the draft's) are brought into it
    (motion_brief.area_brief: made smaller to fit and put in its middle, never bigger), what that changed said in the
    fixes; with a plan the plan's places are followed (seated in the area when the plan was asked: the area is not
    told again). With an existing mark brought in its graphic is kept in the make (with_imported, or the base's or
    the draft's: kept_owned) and shown once (the base's tracks of it dropped: drop_base_mark; its own part left out
    where the layer plays its clip: without_played_mark); in an area it alone may grow, unless the plan places it.
    JobFailed (Korean) when the AI could not be asked or its answer cannot be used (cleaned or built: the usage on the
    job all the same)."""
    inputs = create_inputs.pop(job["id"], None)
    if inputs is None:
        raise JobFailed("요청 내용을 찾지 못했습니다. 다시 만들어 주세요")
    base, plan = inputs["base"], inputs["plan"]
    frame = motion_plan.plan_frame(plan) if plan is not None else None
    steps = job["timing"] = {"mode": local_settings.mode()}
    started = time.time()
    progress(0, 2, "Claude에게 모션을 묻는 중")
    # (the plan when there is one, and the scope if parts were chosen; a make with neither asks as before)
    told = {"plan": plan} if plan is not None else {}
    if inputs["scope"]:
        told["scope"] = inputs["scope"]
    area = inputs["area"]
    if plan is None and area is not None:  # (with a plan its new graphics were seated in the area when it was asked)
        told["area"] = area
    mark = inputs["mark"]
    imported = mark is not None and not inputs["markOwned"]   # (one the base or the draft has is changed as it is)
    if imported:
        told["mark"] = mark
    try:
        got = motion_ai.generate(inputs["request"], base, inputs["images"], inputs["style"], inputs["previous"], **told)
    except motion_ai.MotionAIError as e:
        raise JobFailed(f"Claude에게 모션을 받지 못했습니다: {e}") from None
    steps["ask"] = round(time.time() - started, 2)
    job["usage"] = got["usage"]  # (paid for, even when the answer cannot be used)
    progress(1, 2, "받은 모션을 검사하고 만드는 중")
    started = time.time()
    answer, fixes = got["edit"], list(inputs["planFixes"])
    if plan is not None:
        answer, more = motion_brief.prepare(answer, frame)
        fixes += more
    # (only the mark picked shows: before the plan's removed layers, so a base's mark item the 기호 칸 left out is said
    # as the 기호 칸's)
    answer = drop_unpicked_marks(answer, inputs["unpicked"], fixes)
    if plan is not None:
        answer = drop_plan_layers(answer, plan, base, fixes)
        answer = drop_redrawn(answer, plan, base, fixes)
    if inputs["markDrop"]:
        answer = drop_base_mark(answer, inputs["markDrop"], mark, fixes)
    try:
        edit, more = motion_edit.clean_edit(answer, base)
    except ValueError as e:
        raise JobFailed(f"AI가 준 모션 데이터를 쓸 수 없습니다: {str(e)[:300]}") from None
    fixes += more
    edit = without_unpicked_clips(edit, mark, fixes)
    seated = []  # the graphics brought into the area: sized by the designer, as a plan's are
    name = motion_brief.IMPORTABLE[mark] if mark is not None else None
    try:
        if plan is not None:   # (the picked shapes first: the mark brought in then has its room among them)
            edit = motion_plan.lock_shapes(room_for_plan(edit, plan, base, mark, fixes), plan, fixes)
        if imported:
            edit = with_imported(edit, mark, base, fixes, keep=plan_keeps(plan, None))
        elif mark is not None:  # (the base's or the draft's graphic of it: kept)
            edit = kept_owned(edit, mark, base, inputs["previous"] if inputs["fromId"] is not None else None, fixes,
                              keep=plan_keeps(plan, None))
        if plan is not None:
            edit = within_graphics_cap(edit, plan, base, mark, fixes)
            edit, more = motion_brief.apply_brief(edit, frame)   # (the canvas fit last)
            fixes += more
            ours = [g for g in edit.get("graphics") or [] if g["name"] == name
                    and g["name"] not in {b["name"] for b in frame["graphics"]}]
            if area is not None and ours:   # (the mark brought in, not placed by the plan: it fills the box)
                held = motion_brief.area_brief(ours, area, edit["frames"])
                edit, more = motion_brief.apply_brief(edit, held, motion_brief.AREA_WORDS, grow=True)
                fixes += more
                seated.append(name)
        elif area is not None:  # (the new graphics of this make alone into the area: not the base's or the draft's)
            fresh = [g for g in edit.get("graphics") or [] if g["name"] not in inputs["had"] and g["name"] != name]
            held = motion_brief.area_brief(fresh, area, edit["frames"])
            edit, more = motion_brief.apply_brief(edit, held, motion_brief.AREA_WORDS, grow=False)
            fixes += more
            seated = [g["name"] for g in held["graphics"]]
            # the mark brought in (or the graphic of it the make goes on from): the designer sized it by the box, so
            # it is made bigger to fill it too
            ours = [g for g in edit.get("graphics") or [] if g["name"] == name]
            if ours:
                held = motion_brief.area_brief(ours, area, edit["frames"])
                edit, more = motion_brief.apply_brief(edit, held, motion_brief.AREA_WORDS, grow=True)
                fixes += more
                seated.append(name)
        motion = without_played_mark(motion_edit.build(edit, base, DRAFT_MOTION), edit, mark, fixes)
    except Exception as e:  # noqa: BLE001 - the usage is on the job already; the page shows the reason as it is
        traceback.print_exc()
        raise JobFailed(f"받은 모션 데이터로 모션을 만들지 못했습니다: {str(e)[:300]}") from None
    result = keep_draft(edit, fixes, motion, request=inputs["request"], base_name=inputs["baseName"], base=base,
                        style=inputs["style"], usage=got["usage"], mode=got["mode"], from_id=inputs["fromId"],
                        plan=plan, parts=inputs["parts"], compare=inputs["compare"],
                        compare_motion=inputs["compareMotion"],
                        compare_edit=inputs["previous"] if inputs["fromId"] is not None else None, area=area,
                        seated=seated, mark=mark)
    steps["build"] = round(time.time() - started, 2)
    progress(2, 2, f"시안 완료 (고친 곳 {len(fixes)}개, 경고 {len(result['warnings'])}개)")
    return result


# (a draft's "plan": the plan it was made from, with the designer's picks, removals and comments, for 이어서 고치기 to
# open as the card; None for one made without a plan, and for one kept before plans, whose "brief" is read no more)
DRAFT_RESULT = ("edit", "fixes", "warnings", "usage", "note", "mode", "base", "style", "from", "graphics", "plan",
                "scope", "outside", "compare", "area", "mark")


def drop_base_mark(answer, tracks, mark, fixes):
    """The AI's answer (before clean_edit) with the base's tracks that play the mark brought in (mark_tracks) in its
    "drop" too, so the made motion shows the mark once: its new graphic. What it adds is said in `fixes`. An answer
    that is no object or whose drop is no list is left for clean_edit to refuse; the answer given is not changed."""
    if not isinstance(answer, dict) or not isinstance(answer.get("drop", []), list):
        return answer
    had = answer.get("drop", [])
    more = [t for t in tracks if t not in had]
    if not more:
        return answer
    fixes.append(f"베이스의 기호 {motion_brief.mark_label(mark)}: 뺌 ({', '.join(more)}; 가져온 기호와 겹쳐 두 번 "
                 "보이지 않게)")
    return {**answer, "drop": list(had) + more}


def with_imported(edit, mark, base, fixes, keep=()):
    """The cleaned edit layer with the graphic of the mark brought in (motion_brief.imported_graphic: its shape as it
    is drawn, shown through the layer's face span) added where the answer has none of that name, said in `fixes`;
    the designer picked it, so it is not left out: where the motion is full (motion_graphics.MAX_GRAPHICS with the
    base's graphics kept) the answer's last own graphic is left out for it (make_room: never one named in `keep`, the
    plan's whose shapes the designer picked; said), and only with none to leave out is it not added (said). The edit
    given is not changed."""
    name, label = motion_brief.IMPORTABLE[mark], motion_brief.mark_label(mark)
    graphics = list(edit.get("graphics") or [])
    if any(g["name"] == name for g in graphics):
        return edit
    said = f"새 그림 {{name}}: 뺌 (상한 {motion_graphics.MAX_GRAPHICS}개에 디자이너가 가져온 기호 {label}의 자리를 냄)"
    graphics, room = make_room(graphics, base_graphics_kept(edit, base), set(keep) | {name}, 1, fixes, said)
    if not room:
        fixes.append(f"새 그림 {name}: 그림이 상한 {motion_graphics.MAX_GRAPHICS}개라 가져온 기호 {label}을 더하지 못함")
        return edit
    # (cleaned as the answer's are: an opacity on each shape, a line's width in two decimals; nothing to say)
    graphics += motion_graphics.clean_graphics([motion_brief.imported_graphic(mark, edit["frames"], edit["face_span"])],
                                               edit["frames"], [])
    fixes.append(f"새 그림 {name}: 답에 없어 디자이너가 가져온 기호 {label}의 모양 그대로 더함 (얼굴 구간 동안 보임)")
    return {**edit, "graphics": graphics}


def kept_owned(edit, mark, base, previous, fixes, keep=()):
    """The cleaned edit layer with the graphic of the mark brought in that the make goes on from (the draft's, in
    `previous`, its cleaned edit layer, or the base's) kept where the answer left it out: the designer chose it. The
    draft's is put back (cleaned again for this layer's length; where the base has one of that name too, the base's
    is dropped as the draft did) and the base's is taken out of the drop; each said in `fixes`. Where the motion is
    full, the answer's last own graphic is left out for it (make_room: never one named in `keep`, the plan's; said);
    where there is still no room, that is said. The edit given is not changed."""
    name, label = motion_brief.IMPORTABLE[mark], motion_brief.mark_label(mark)
    graphics = list(edit.get("graphics") or [])
    if any(g["name"] == name for g in graphics):
        return edit
    in_base = base is not None and any(g["name"] == name for g in base.graphics or [])
    old = next((g for g in (previous or {}).get("graphics") or [] if isinstance(g, dict) and g.get("name") == name),
               None)
    said = f"새 그림 {{name}}: 뺌 (상한 {motion_graphics.MAX_GRAPHICS}개에 디자이너가 고른 기호 {label}의 자리를 냄)"
    full = f"새 그림 {name}: 그림이 상한 {motion_graphics.MAX_GRAPHICS}개라 이어서 고친 시안의 그림을 되돌리지 못함"
    if old is not None:
        drop = list(edit["drop"]) + ([name] if in_base and name not in edit["drop"] else [])
        taken = {g["name"] for g in (base.graphics or [])} - set(drop) if base is not None else set()
        graphics, room = make_room(graphics, len(taken), set(keep) | {name}, 1, fixes, said)
        if not room:
            fixes.append(full)
            return edit
        if previous.get("frames") == edit["frames"]:   # (cleaned for this length already: as the draft has it)
            got = [copy.deepcopy(old)]
        else:
            got = motion_graphics.clean_graphics([old], edit["frames"], [], taken, kept=len(taken) + len(graphics))
        if not got:
            fixes.append(full)
            return edit
        fixes.append(f"새 그림 {name}: 답에 없어 이어서 고친 시안의 그림을 되돌림 (디자이너가 고른 기호 {label})")
        return {**edit, "graphics": graphics + got, "drop": drop}
    if in_base and name in edit["drop"]:
        # (the base's back: one more of the base's kept, so room for it among the answer's own)
        graphics, room = make_room(graphics, base_graphics_kept(edit, base), set(keep), 1, fixes, said)
        if not room:
            fixes.append(f"새 그림 {name}: 그림이 상한 {motion_graphics.MAX_GRAPHICS}개라 베이스의 그림을 되돌리지 못함")
            return edit
        fixes.append(f"새 그림 {name}: 답이 베이스의 그림을 빼서 되돌림 (디자이너가 고른 기호 {label})")
        return {**edit, "graphics": graphics, "drop": [d for d in edit["drop"] if d != name]}
    return edit


def without_played_mark(motion, edit, mark, fixes):
    """The built motion without the tracks of the parts the mark brought in is drawn from (motion_brief.drawn_parts:
    anger; the thought and its dots, the bulb and its rays; star_a but not star_b, twinkle_a but not twinkle_b/c)
    where the edit layer plays its clip (mark_clip) as well: its new graphic takes their place, so the mark shows
    once. Said in `fixes`. The motion is changed in place and given back."""
    if mark is None or motion_brief.mark_clip(mark) not in {x["name"] for x in edit.get("marks") or []}:
        return motion
    gone = [tracks.pop(part) for part in motion_brief.drawn_parts(mark)
            for tracks in (motion.bones, motion.morphs, motion.opacity, motion.tints) if part in tracks]
    if gone:
        fixes.append(f"기호 {motion_brief.mark_label(mark)}: 가져온 기호와 겹쳐 원래 기호는 뺌")
    return motion


def outside_of(motion, edit, parts, compare_motion, compare_edit, base):
    """[{"part", "label", "why"}] of the parts the made motion (built from its cleaned layer `edit` over `base`) changed
    outside `parts` (motion_parts.in_scope) from the one it is compared with (motion_parts.edit_changed_parts:
    compare_motion, built from compare_edit, the draft's cleaned layer, or the base itself when that is None), "why"
    the edit layer's reason for the part or "". [] when parts is [] (the whole motion) or there is nothing to compare
    with."""
    if not parts or compare_motion is None:
        return []
    why = {}
    for line in edit.get("reasons") or []:
        why.setdefault(line["part"], line["why"])
    changed = motion_parts.edit_changed_parts(compare_motion, motion, edit, compare_edit, base)
    return [{"part": p, "label": motion_parts.label(p), "why": why.get(p, "")}
            for p in changed if not motion_parts.in_scope(p, parts)]


NOT_ALL_BACK = "{label}: 다른 부위와 함께 움직여 다 되돌리지 못했습니다"


def plan_warnings(edit, plan):
    """What the made motion's graphics do off the plan, in Korean (only said): of each graphic the plan draws
    (motion_plan.plan_frame), never seen within its span, smaller than its size or its box (the canvas won), another
    move, fewer pieces seen at once than its count (motion_brief.graphic_warnings)."""
    wanted = {g["name"]: g for g in motion_plan.plan_frame(plan)["graphics"]}
    out = []
    for g in edit.get("graphics") or []:
        if g["name"] in wanted:
            out += motion_brief.graphic_warnings(g, wanted[g["name"]], edit["frames"])
    return out


def keep_draft(edit, fixes, motion, *, request, base_name, base, style, usage, mode, from_id, parts, compare,
               compare_motion, compare_edit, plan=None, brief=None, revert_of=None, area=None, seated=(), mark=None):
    """The draft of a made motion (its cleaned edit layer over `base`, held to the plan if any, and built) written to
    DRAFTS_DIR -> its result: {"draftId", DRAFT_RESULT..., "revertOf" (a part put back: revert_draft)}: "plan" the
    plan it was made from (with the designer's picks, removals and comments) or None, "area" the area the designer
    drew (사용자 설정) or None, "mark" the existing mark the designer brought in or None, the warnings (the style's, the
    plan's graphics' when there is a plan: plan_warnings, and NOT_ALL_BACK when the part put back is still changed
    outside; the graphics the plan draws, those brought into the area (`seated`, kept on the draft as "areaSeated")
    and the graphic of the mark brought in are the designer's size, not warned of as bigger than the marks),
    "graphics" each of the motion's graphics as {"name", "anchor", "svg"} (motion_graphics.preview_svg: drawn by the
    studio from the cleaned numbers, never the AI's own markup; [] when none), "scope" the parts compared in, "outside"
    the parts changed outside them (outside_of, compare_edit the layer of the draft compared with or None). `brief`:
    the brief of a draft kept before plans, put back on the record of a revert of it as it was (read no more). What
    only shows the draft failing keeps the draft (the answer is paid for), with a warning line saying so."""
    seated = [name for name in seated or [] if isinstance(name, str)]
    try:
        drawn = {g["name"] for g in motion_plan.plan_frame(plan)["graphics"]} if plan is not None else set()
    except Exception:  # noqa: BLE001 - (a plan of a draft's record: read as it was kept)
        drawn = set()
    sized = frozenset(drawn) | frozenset(seated)
    if mark is not None:
        sized |= {motion_brief.IMPORTABLE[mark]}
    try:
        warnings = motion_style.style_warnings(motion, sized=sized)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        warnings = ["스타일 경고를 검사하지 못했습니다"]
    if plan is not None:
        try:
            warnings = warnings + plan_warnings(edit, plan)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            warnings = warnings + ["연출안과 다른 곳을 검사하지 못했습니다"]
    try:
        graphics = [{"name": g["name"], "anchor": g["anchor"], "svg": motion_graphics.preview_svg(g, motion)}
                    for g in motion.graphics or []]
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        graphics = []
        warnings = warnings + ["새 그림 미리보기를 만들지 못했습니다"]
    try:
        # (the base's marks not picked, left out by the 기호 box, are no change outside the parts)
        unpicked = [motion_parts.part_of_track(m) for m in unpicked_marks(base, mark)]
        outside = outside_of(motion, edit, _with_parts(parts, unpicked), compare_motion, compare_edit, base)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        outside = []
        warnings = warnings + ["범위 밖 변경을 검사하지 못했습니다"]
    if revert_of is not None and any(o["part"] == revert_of for o in outside):
        warnings = warnings + [NOT_ALL_BACK.format(label=motion_parts.label(revert_of))]
    draft = {"id": uuid.uuid4().hex[:12], "request": request, "base": base_name, "edit": edit, "fixes": fixes,
             "warnings": warnings, "usage": usage, "mode": mode, "note": edit.get("note", ""),
             "style": style, "from": from_id, "graphics": graphics, "plan": plan, "scope": list(parts),
             "outside": outside, "compare": compare, "area": area, "mark": mark, "created": time.time(),
             "motion": motion_data.motion_to_data(motion)}
    if brief is not None:
        draft["brief"] = brief
    if revert_of is not None:
        draft["revertOf"] = revert_of
    if seated:
        draft["areaSeated"] = seated
    write_draft(draft)
    return draft_result(draft)


DRAFT_LISTS = ("fixes", "warnings", "graphics", "scope", "outside")  # (none on a draft kept before them: [])


def draft_result(draft):
    """The result the page gets of a kept draft's record: {"draftId", DRAFT_RESULT..., "candidates", "checks"
    (plan_pictures of its plan), "revertOf" (a part put back: revert_draft)}. A make, a revert (keep_draft) and the
    히스토리 tab opening a draft (opened_draft) all give it so; a field a draft was kept before is none ([] for a list)."""
    plan = draft.get("plan") if isinstance(draft.get("plan"), dict) else None
    revert_of = draft.get("revertOf")
    return {"draftId": draft["id"],
            **{k: draft.get(k, [] if k in DRAFT_LISTS else None) for k in DRAFT_RESULT}, **plan_pictures(plan),
            **({"revertOf": revert_of} if isinstance(revert_of, str) else {})}


def plan_pictures(plan):
    """{"candidates", "checks"} of a draft's plan, as the plan job gives them (candidate_pictures, motion_plan.
    plan_checks), so 이어서 고치기 opens the card with its shapes drawn and what was said of them; {} each with no plan.
    Drawn anew from the kept plan, not kept on the draft's file; one that cannot be drawn is none (the draft is made)."""
    if plan is None:
        return {"candidates": {}, "checks": {}}
    try:
        candidates = candidate_pictures(plan, [])
    except Exception:  # noqa: BLE001 - (the draft is made: its card without pictures)
        traceback.print_exc()
        candidates = {}
    try:
        checks = motion_plan.plan_checks(plan)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        checks = {}
    return {"candidates": candidates, "checks": checks}


def face_of(catalog, selection):
    """{"canvas": [w, h], "r", "anchors": {anchor: [x, y]}, "sizes": {size: motion_brief.size_target}} of the
    selection's face (the sample face when none is chosen): its rig's marks (geometry["marks"], canvas px) with the head
    box the preview composes with (catalog_rig.reference_head_box), so the screen draws a plan's places on the avatar
    it shows. The sizes are in r (those of SIZES_IN_R: a mark's own size, motion_brief.OWN, has none). ValueError
    (Korean) for a face the catalog has not got."""
    face = selection.get(catalog_rig.FACE_SLOT) or catalog_rig.SAMPLE_FACE
    if catalog.item(catalog_rig.FACE_SLOT, face) is None:
        raise ValueError("selection의 얼굴 아이템을 카탈로그에서 찾지 못했습니다")
    with acting_lock:
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        src = catalog_rig.rig_source(catalog_rig.shared_rigs(catalog), catalog_rig.FACE_SLOT, face)
        rigs = acting_state["rigs"]
        if src not in rigs:
            rigs[src] = catalog_rig.item_rig(catalog, *src, acting_state["head_box"])
        _, rig, canvas, _ = rigs[src]
    marks = rig.geometry["marks"]
    return {"canvas": [int(v) for v in canvas], "r": float(marks["r"]),
            "anchors": {a: [float(v) for v in marks[a]] for a in motion_graphics.ANCHORS},
            "sizes": {s: motion_brief.size_target(s) for s in motion_brief.SIZES_IN_R}}


EYE_BONES = ("eyes", "pupils")  # the bones of the eyes drawn at rest (part_of_track takes any bone it does not know
# for the eyes: a hood's sniffing nose, a cat suit's paw)
ARM_REGIONS = {regions.ARM_L: "arm_L", regions.ARM_R: "arm_R"}  # a cut part's arm pieces (splitting: data-region)
CURVE_SAMPLES = 24  # points along each curve of a part for its box (the handles overshoot)
# the parts drawn only by a motion (hidden at rest, an effect: the cheeks' flush), whose place is that of their drawing
REST_HIDDEN_PARTS = ("cheeks",)


def rest_part(rig, name, bone):
    """The part (motion_parts.FIXED) a rig part not cut into regions is drawn for at rest, or None: a part the face
    names (face_channels.REGION_OF: the brows, the mouth, the teeth...), else its bone's part, else its parent bone's
    (a hood's sniffing nose is the head's, a held prop the body's)."""
    if name in face_channels.REGION_OF:
        return face_channels.REGION_OF[name]
    while bone:
        if bone in EYE_BONES:
            return "eyes"
        part = motion_parts.part_of_track(bone)
        if part in motion_parts.FIXED and part != "eyes":
            return part
        bone = rig.bones[bone].parent if bone in rig.bones else None
    return None


def _subpath_points(d, shift):
    """[the points along a subpath's curves (CURVE_SAMPLES each), in canvas px] of each subpath of a path (one path
    may draw both eyes)."""
    ts = np.linspace(0.0, 1.0, CURVE_SAMPLES)
    out = []
    for sub in parse_path(d).continuous_subpaths():
        curves = [cubic_at([np.array([z.real, z.imag]) for z in segment_to_cubic(seg)], ts) for seg in sub]
        if curves:
            out.append(np.concatenate(curves) + shift)
    return out


def part_boxes(catalog, selection):
    """{part: [[x0, y0, x1, y1], ...]} (canvas px, one decimal, within the canvas) of the selection's avatar at rest:
    each part's pieces, the boxes of its drawn subpaths put together where they overlap (_blobs: the left and the right
    eye apart), those under MIN_PIECE of its largest left out. What is drawn: each rig part of its items drawn at rest
    (not hidden, no effect, a layer the catalog shows: as the preview stacks them) by its outline, by the part it is
    drawn for (motion_parts.FIXED only): a part cut into regions (the body, an outfit) its arm pieces for the arms and
    the rest for the body, any other rest_part's. The parts of REST_HIDDEN_PARTS (the cheeks: a flush a motion shows)
    are where their drawing is, hidden or an effect as they are. The rigs are the preview's (the same head box and kept
    rigs)."""
    visible = {}
    for layer in catalog.layers(selection):
        visible.setdefault((layer.slot, layer.item), set()).add(layer.layer_key)
    shared = catalog_rig.shared_rigs(catalog)
    drawn, canvas = [], catalog_rig.CANVAS  # (rig, part, cut into regions) of what is drawn at rest
    with acting_lock:
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        rigs = acting_state["rigs"]
        for slot, item in catalog.selected_items(selection):
            src = catalog_rig.rig_source(shared, slot, item)
            if src not in rigs:
                rigs[src] = catalog_rig.item_rig(catalog, *src, acting_state["head_box"])
            _, rig, canvas, owned = rigs[src]
            shown = visible.get((slot, item), set())
            for p in rig.parts:
                if p["name"] not in owned:
                    continue
                cut = p["name"] in rig.skins
                whole = None if cut else rest_part(rig, p["name"], p.get("bone"))
                if whole in REST_HIDDEN_PARTS and owned[p["name"]][0] in (*shown, "effect"):
                    drawn.append((rig, p, cut, whole))   # (hidden at rest, an effect: at its place all the same)
                elif (cut or whole in motion_parts.FIXED) and owned[p["name"]][0] in shown and not p.get("hidden") \
                        and p.get("role") != "generated":
                    drawn.append((rig, p, cut, whole))
    boxes = {}
    for rig, p, cut, whole in drawn:
        shift = np.array([p["x"], p["y"]], float)
        for path in load_svg_paths(ROOT / p["svg"]):
            region = path["attrs"].get("data-region", "")
            part = ((ARM_REGIONS.get(int(region)) if region.isdigit() else None) or "body") if cut else whole
            for pts in _subpath_points(path["d"], shift):
                lo, hi = pts.min(axis=0), pts.max(axis=0)
                boxes.setdefault(part, []).append([float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1])])
    w, h = canvas
    out = {}
    for part in motion_parts.FIXED:
        pieces = [[round(min(max(v, 0.0), lim), 1) for v, lim in zip(b, (w, h, w, h))]
                  for b in _blobs(boxes.get(part, []))]
        pieces = [b for b in pieces if b[0] < b[2] and b[1] < b[3]]
        largest = max((_area(b) for b in pieces), default=0.0)
        pieces = [b for b in pieces if _area(b) >= MIN_PIECE * largest]
        if pieces:
            out[part] = pieces
    return out


MIN_PIECE = 0.1  # a piece of a part smaller than this share of the part's largest piece is left out (a dot on a cheek
# would light the cheeks under any box around it)


def _area(b):
    return (b[2] - b[0]) * (b[3] - b[1])


def _blobs(boxes):
    """The boxes ([x0, y0, x1, y1]) put together where they overlap or touch, again till none do (the two eyes, the two
    cheeks come out apart): their boxes, left to right (then top to bottom)."""
    out = []
    for b in boxes:
        b = list(b)
        while True:
            hit = next((o for o in out if b[0] <= o[2] and o[0] <= b[2] and b[1] <= o[3] and o[1] <= b[3]), None)
            if hit is None:
                break
            out.remove(hit)
            b = [min(b[0], hit[0]), min(b[1], hit[1]), max(b[2], hit[2]), max(b[3], hit[3])]
        out.append(b)
    return sorted(out, key=lambda b: (b[0], b[1]))


def importable_marks():
    """{mark: {"label", "name", "anchor", "shapes", "part"}} of each existing mark that can be brought in
    (motion_brief.IMPORTABLE, in its order): its name on the screen, the new graphic's name, the anchor and the shapes
    (in r from the anchor, from the reference face's record: motion_brief.imported_shapes, as the AI is given them),
    for the screen to draw it on the preview, and its part (motion_plan.MARK_PARTS: the plan card shows a base's item
    of it as the 기호 칸 decides, motion_plan.item_marks)."""
    parts = {m: p for p, m in motion_plan.MARK_PARTS.items()}
    return {mark: {"label": motion_brief.mark_label(mark), "name": name,
                   "anchor": motion_graphics.reference()["marks"][mark]["anchor"],
                   "shapes": motion_brief.imported_shapes(mark), "part": parts[mark]}
            for mark, name in motion_brief.IMPORTABLE.items()}


def face_places(body):
    """POST /api/motion-create/face {"selection"} -> {"face": face_of, "parts": part_boxes, "marks": importable_marks}
    of the avatar shown: where the screen draws the area (사용자 설정), which parts it covers and the marks it can
    bring in. ValueError (Korean) for a selection that is none."""
    if not isinstance(body, dict):
        raise ValueError("요청은 JSON 객체여야 합니다")
    selection = clean_draft_selection(body.get("selection"))
    catalog = Catalog()
    return {"face": face_of(catalog, selection), "parts": part_boxes(catalog, selection), "marks": importable_marks()}


def base_marks(body):
    """POST /api/motion-create/base-marks {"base"} -> {"marks": [...]}: the marks a base plays that the 기호 box can bring
    in (motion_brief.IMPORTABLE, in its order: a mark whose clip the base has tracks of, mark_tracks), for 편집 of a motion
    to pick its mark. ValueError (Korean) for a base that is no motion (base_motion: an imported one too)."""
    if not isinstance(body, dict):
        raise ValueError("요청은 JSON 객체여야 합니다")
    name = body.get("base")
    base = base_motion(name) if isinstance(name, str) else None
    if base is None:
        raise ValueError(f"베이스 모션을 찾지 못했습니다: {name[:64]}" if isinstance(name, str)
                         else "베이스는 모션 이름(글)이어야 합니다")
    return {"marks": [m for m in motion_brief.IMPORTABLE if mark_tracks(base, m)]}


def candidate_pictures(plan, fixes):
    """{graphic name: [a picture of each of its shape candidates]} of a cleaned plan (motion_graphics.candidate_svg:
    data URLs drawn by the studio from the cleaned numbers, never the AI's markup). The plan is paid for: a graphic
    whose pictures cannot be drawn gets none ([]), said in `fixes`."""
    out = {}
    for g in plan["graphics"]:
        try:
            out[g["name"]] = [motion_graphics.candidate_svg(c["pieces"], g["anchor"]) for c in g["candidates"]]
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            out[g["name"]] = []
            fixes.append(f"새 그림 {g['name']}: 모양 후보 그림을 그리지 못함")
    return out


KEEP_FAILED = "코멘트 없는 항목을 그대로 두지 못해 받은 연출안을 그대로 씀"


def run_plan(job, progress):
    """A plan job: the AI asked once for the plan of the request (to refine: with the card's plan as the designer left
    it), the answer cleaned (motion_plan.clean_plan: with the base, and its items held to the parts chosen, if any) ->
    {"plan", "fixes", "usage", "mode", "face" (face_of the avatar shown; None when it could not be rigged), "fresh"
    (the plan's graphics the base and the draft gone on from have not got: the ones the screen shows on the preview),
    "checks" (motion_plan.plan_checks: {graphic: lines said before the make}), "candidates" (candidate_pictures)}. A
    refine of the request the card's plan was asked with keeps what the designer did not comment on as they left it
    (motion_plan.keep_uncommented, then cleaned again: the stages' indices fitted, said, and an ask whose picked way
    adds a graphic left out once one is drawn, else left unpicked, said; where that cleaning refuses it, the AI's
    cleaned plan as it is, KEEP_FAILED said); one of a changed request is asked with the request the plan was asked
    with too (motion_ai.REQUEST_CHANGED_TEXT; going on from a draft, motion_ai.CONTINUE_TEXT: what the new request
    does not touch kept as it is) and is the AI's plan whole. With an area the designer drew (사용자 설정) the AI is told of it and the answer's fresh
    graphics are seated in it (motion_brief.seat_in_area, before what is kept is put back), what that changed in the
    fixes. With an existing mark the designer brought in the AI is told of it, unless the base or the draft has that
    graphic already; the make adds its graphic where the plan has none (with_imported). Size own is the mark brought
    in's alone: another mark of it is made a mark's size (motion_brief.own_only_imported, said). The fixes may carry
    the AI's words (an item's title): the screen escapes them. JobFailed (Korean) when the AI could not be asked or
    its answer is no plan (the usage on the job all the same; the answer's values not said)."""
    inputs = create_inputs.pop(job["id"], None)
    if inputs is None:
        raise JobFailed("요청 내용을 찾지 못했습니다. 다시 만들어 주세요")
    base, scope = inputs["base"], inputs["scope"] or None
    steps = job["timing"] = {"mode": local_settings.mode()}
    started = time.time()
    progress(0, 2, "Claude에게 연출안을 묻는 중")
    area, mark, previous = inputs["area"], inputs["mark"], inputs["previousPlan"]
    name = motion_brief.IMPORTABLE[mark] if mark is not None else None
    owned = name in inputs["had"]
    told = {"area": area} if area is not None else {}
    if mark is not None and not owned:
        told["mark"] = mark
    if inputs["planRequest"] is not None:   # (the request changed: the AI is told the one the plan was asked with)
        told["previous_request"] = inputs["planRequest"]
        if inputs["continuing"]:   # (going on from a draft: what the new request does not touch kept as it is)
            told["continuing"] = True
    try:
        got = motion_ai.ask_plan(inputs["request"], base, inputs["images"], inputs["style"], scope=scope,
                                 previous_plan=previous, **told)
    except motion_ai.MotionAIError as e:
        raise JobFailed(f"Claude에게 연출안을 받지 못했습니다: {e}") from None
    steps["ask"] = round(time.time() - started, 2)
    job["usage"] = got["usage"]  # (paid for, even when the answer cannot be used)
    progress(1, 2, "받은 연출안을 검사하는 중")
    try:
        plan, fixes = motion_plan.clean_plan(got["plan"], base, scope)
    except ValueError:  # (not said here: the plan's values stay out of the job's message and log)
        raise JobFailed("AI가 준 연출안을 쓸 수 없습니다. 다시 물어 주세요") from None
    plan, more = motion_brief.own_only_imported(plan, mark)   # (own: the mark brought in's alone)
    fixes += more
    if area is not None:  # (the AI's new graphics: those the designer left as they were are put back after)
        fresh = [g["name"] for g in plan["graphics"] if g["name"] not in inputs["had"]]
        plan, more = motion_brief.seat_in_area(plan, area, fresh, mark)   # (the mark's graphic: an effect of it)
        fixes += more
    if previous is not None and inputs["keep"]:
        said = []   # (an ask whose picked way adds a graphic: drawn and gone, or to be picked again)
        try:
            kept, more = motion_plan.clean_plan(motion_plan.keep_uncommented(previous, plan, said), base, scope)
        except ValueError:   # (not said with its values: they stay out of the job's message and log)
            fixes.append(KEEP_FAILED)
        else:
            plan, fixes = kept, fixes + said + more
    try:
        face = face_of(Catalog(), inputs["selection"])
    except Exception:  # noqa: BLE001 - the plan is paid for: kept, the screen without the avatar's places
        traceback.print_exc()
        face = None
    try:
        checks = motion_plan.plan_checks(plan)
    except Exception:  # noqa: BLE001 - (paid for: kept, nothing said before the make)
        traceback.print_exc()
        checks = {}
    candidates = candidate_pictures(plan, fixes)
    fresh = [g["name"] for g in plan["graphics"] if g["name"] not in inputs["had"]]
    progress(2, 2, f"연출안 완료 (고친 곳 {len(fixes)}개)")
    return {"plan": plan, "fixes": fixes, "usage": got["usage"], "mode": got["mode"], "face": face, "fresh": fresh,
            "checks": checks, "candidates": candidates}


NOTHING_TO_COMPARE = "비교할 이전 시안이 없습니다"


def compared(compare):
    """(the cleaned edit layer of the draft compared with, or None for a base; the Motion compared with) of a draft's
    compare record; ValueError (NOTHING_TO_COMPARE) when there is none (made from rest, a draft kept before it, that
    draft no longer kept, the base gone)."""
    if isinstance(compare, dict) and isinstance(compare.get("draft"), str):
        try:
            previous, motion = read_draft(compare["draft"])
        except ValueError:
            raise ValueError(NOTHING_TO_COMPARE) from None
        if isinstance(previous.get("edit"), dict):
            return previous["edit"], motion
    elif isinstance(compare, dict) and isinstance(compare.get("base"), str):
        motion = base_motion(compare["base"])
        if motion is not None:
            return None, motion
    raise ValueError(NOTHING_TO_COMPARE)


def revert_draft(body):
    """POST /api/motion-create/revert {"draftId", "part"} -> a new draft with that one part put back as the one the
    draft was compared with had it (motion_parts.revert_part on its edit layer, cleaned and built, not held to the plan
    again; the AI not asked): the result of a make (keep_draft) with "usage" 0, "from" the draft and "revertOf" the
    part; its plan (None for a draft kept before plans: its brief kept on the record as it was), scope, compare, base,
    style and area the draft's (no area for a draft kept before areas), its
    parts changed outside counted again (a warning when
    the part is still among them). ValueError (Korean) for a part that is none, a draft not kept, or nothing to compare
    with."""
    if not isinstance(body, dict):
        raise ValueError("요청은 JSON 객체여야 합니다")
    part = body.get("part")
    if not motion_parts.known(part):
        raise ValueError("되돌릴 부위를 알 수 없습니다")
    draft_id = body.get("draftId")
    draft, _ = read_draft(draft_id)
    edit = draft.get("edit")
    if not isinstance(edit, dict):
        raise ValueError("시안 파일을 읽지 못했습니다. 다시 만들어 주세요")
    previous, compare_motion = compared(draft.get("compare"))
    base_name, base = draft.get("base") or None, None
    if base_name is not None:  # (the base gone: nothing to put a part back over, as compared says)
        base = base_motion(base_name)
        if base is None:
            raise ValueError(NOTHING_TO_COMPARE)
    reverted = motion_parts.revert_part(edit, part, previous, base)
    reverted["reasons"] = [r for r in reverted.get("reasons") or [] if r.get("part") != part]  # (put back: no why)
    edit, fixes = motion_edit.clean_edit(reverted, base)
    # (not held to the plan again: what is put back is as it was, and the rest was held already; the plan's
    # warnings are said all the same)
    mark = draft.get("mark")
    mark = mark if isinstance(mark, str) and mark in motion_brief.IMPORTABLE else None  # (none on a draft before marks)
    motion = without_played_mark(motion_edit.build(edit, base, DRAFT_MOTION), edit, mark, fixes)
    kept = draft.get("areaSeated")
    # (the graphics brought into the area stay the designer's size; one put back is as it was before, not the area's)
    seated = [n for n in kept if isinstance(n, str) and f"graphic:{n}" != part] if isinstance(kept, list) else []
    return keep_draft(edit, fixes, motion, request=draft.get("request", ""), base_name=base_name, base=base,
                      style=draft.get("style", "reuse"), usage={"inputTokens": 0, "outputTokens": 0, "costUsd": 0.0},
                      mode=draft.get("mode"), from_id=draft_id,
                      plan=draft["plan"] if isinstance(draft.get("plan"), dict) else None,
                      brief=draft["brief"] if isinstance(draft.get("brief"), dict) else None,
                      parts=draft.get("scope") or [], compare=draft.get("compare"), compare_motion=compare_motion,
                      compare_edit=previous, revert_of=part, area=draft.get("area"), seated=seated, mark=mark)


def clean_preview(body):
    """(the Motion, the selection) of a POST /api/motion-create/preview body: a draft's ("draftId"), or with "base" and no
    draft a base's (the maker plays the base chosen while no draft is shown: base_motion, an imported one too) as a make
    of it will keep it: without its marks of the 기호 box other than "mark", the one picked (absent or "": none;
    without_unpicked_marks), and the one picked shown where the base does not play it (with_mark_shown); ValueError
    (Korean) otherwise."""
    if not isinstance(body, dict):
        raise ValueError("요청은 JSON 객체여야 합니다")
    if body.get("draftId") is None and body.get("base") is not None:
        name = body["base"]
        motion = base_motion(name) if isinstance(name, str) else None
        if motion is None:
            raise ValueError(f"베이스 모션을 찾지 못했습니다: {name[:64]}" if isinstance(name, str)
                             else "베이스는 모션 이름(글)이어야 합니다")
        mark = motion_brief.clean_mark(body.get("mark") or None)
        motion = with_mark_shown(without_unpicked_marks(motion, unpicked_marks(motion, mark)), mark)
        return motion, clean_draft_selection(body.get("selection"))
    _, motion = read_draft(body.get("draftId"))
    return motion, clean_draft_selection(body.get("selection"))


def create_preview(motion, selection):
    """POST /api/motion-create/preview {"draftId", "selection"} (clean_preview): the draft played on the selection's
    avatar, as the motion tab will play it once saved (its motion type's version: motion_types.variant), the items it
    needs made first (as rig_pose_play) -> {"lottie", "frames", "missing", "made"}."""
    catalog = Catalog()
    with stage("ensure"):
        made = ensure_items(catalog, [selection], "모션 만들기 준비") + ensure_arm_fragments(catalog, selection)
    with acting_lock, stage("compose"):
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        mtype = motion_types.type_of_selection(catalog, selection)[0]
        lottie, missing = catalog_rig.live_compose(catalog, selection, motion_types.variant(motion, mtype),
                                                   acting_state["head_box"], acting_state["rigs"])
    return {"lottie": lottie, "frames": motion.frames, "missing": missing, "made": ["/".join(s) for s in made]}


# ---------------------------------------------------------------- 악세사리 · 바디템 tabs: an item's own secondary motion
ITEM_SLOTS = ("bditem", "bddeco", "headwear", "headitem", "faceitem")  # the slots whose items move on their own
ITEM_EDIT_SLOTS = ITEM_SLOTS + (hair_motion.HAIR_SLOT,)  # and the hair, which bends (hair_motion): the 헤어 tab
HAIR_PREVIEW_MOTION = "tease"  # the motion a hair is previewed in till the designer picks another (its head turns)
# the avatar an item is previewed on: the face, its skin colour and the hair of 편집's avatar (the client fills the
# required slots' defaults), and the item
ITEM_AVATAR_SLOTS = ("faceexpression", "faceexpression_palette", "hair", "hair_palette")
ITEM_RULE_KEYS = ("ids", "side", "layer", "hand", "piece", "cut", "move", "from", "of", "around")
ITEM_IDS_MAX = 60
ITEM_PREVIEW_WORK = app_paths.data_path("build", "item_motion_preview")  # its scenes: apart from what a generate reads
item_motion_lock = threading.Lock()  # one item rigged for a preview, or one save, at a time


def item_slot(catalog, item):
    """The slot (ITEM_EDIT_SLOTS) of an item of the catalog; ValueError (Korean) otherwise."""
    if not isinstance(item, str):
        raise ValueError("item은 아이템 id(글)여야 합니다")
    slot = next((s for s in ITEM_EDIT_SLOTS if catalog.item(s, item)), None)
    if slot is None:
        raise ValueError(f"움직임을 넣을 수 있는 아이템이 아닙니다: {item[:64]} (헤어·악세사리·바디템만)")
    return slot


def clean_item_rules(catalog, item, rules):
    """(the item's accessory settings checked, what was fitted: a line each, Korean). Each kind's rule is an object
    of ITEM_RULE_KEYS; an item's own kind (accessories.is_custom) has its move fitted to its limits
    (accessories.clean_move); then accessories.errors must find nothing. ValueError (Korean) otherwise."""
    if not isinstance(rules, dict):
        raise ValueError("rules는 {종류: 규칙} 객체여야 합니다")
    out, fixes = {}, []
    for kind, rule in rules.items():
        if not isinstance(kind, str) or not isinstance(rule, dict):
            raise ValueError("rules는 {종류: 규칙} 객체여야 합니다")
        unknown = [k for k in rule if k not in ITEM_RULE_KEYS]
        if unknown:
            raise ValueError(f"{kind}: 모르는 항목 {', '.join(map(str, unknown))[:120]}")
        ids = rule.get("ids")
        if ids is not None and (not isinstance(ids, list) or len(ids) > ITEM_IDS_MAX
                                or not all(isinstance(i, str) and 0 < len(i) <= 120 for i in ids)):
            raise ValueError(f"{kind}: ids는 요소 id 목록이어야 합니다 ({ITEM_IDS_MAX}개까지)")
        rule = copy.deepcopy(rule)
        if accessories.is_custom(kind):
            rule["move"] = accessories.clean_move(rule.get("move"), fixes, f"{item_kind_label(kind)}: ")
        out[kind] = rule
    clash = item_brief.clash(out)
    if clash:
        raise ValueError(clash)
    errors = accessories.errors({item: out}, catalog) if out else []
    if errors:
        raise ValueError("설정을 쓸 수 없습니다: " + "; ".join(errors)[:600])
    return out, fixes


def item_kind_label(kind):
    """The name the 악세사리 · 바디템 tabs give a kind: 움직임 <n> for an item's own, else its id."""
    m = accessories.CUSTOM.fullmatch(kind)
    return f"움직임 {m.group(2)}" if m else kind


def item_layers(catalog, slot, item):
    """[{"layer", "elements": [{"id", "box": [x0, y0, x1, y1], "across", "group", "members"?}]}] of an item: the ids of
    its drawing's id chains in canvas px (a group's too: "group", with the ids of the elements under it, "members";
    a rule may pick a group), "across" when one spans both sides of the middle (a side picks one)."""
    from svgpathtools import parse_path as _parse
    from catalog_scene import FRAME, SCALE
    from svg_flatten import flatten
    layers = []
    for layer in catalog.item_layers(slot, item):
        boxes, groups = {}, {}  # (a group: the ids of the elements under it)
        for p in flatten(layer.svg.read_text(), SCALE, frame=FRAME)[0]:
            chain = p.get("ids") or []  # (the first is the item's own root: a group of all of it)
            if not chain or not p.get("d"):
                continue
            try:  # (svgpathtools gives numpy numbers for some paths: plain floats, so the answer is JSON)
                x0, x1, y0, y1 = (float(v) for v in _parse(p["d"]).bbox())
            except Exception:  # noqa: BLE001 - a path svgpathtools cannot measure: no box
                continue
            for g in chain[:-1] if len(chain) > 1 else []:
                groups.setdefault(g, set()).add(chain[-1])
            for i in chain:
                b = boxes.get(i)
                boxes[i] = [min(x0, b[0]), min(y0, b[1]), max(x1, b[2]), max(y1, b[3])] if b else [x0, y0, x1, y1]
        layers.append({"layer": layer.layer_key, "elements": [
            {"id": i, "box": [round(v, 1) for v in b], "across": bool(b[0] < accessories.MID_X < b[2]),
             "group": i in groups, **({"members": sorted(groups[i])} if i in groups else {})}
            for i, b in boxes.items()]})
    return layers


def item_motion_info(body):
    """POST /api/item-motion/item {"item"} -> {"item", "slot", "rules" (saved), "layers" (item_layers), "elements"
    (item_brief.elements_of: the drawn ones numbered), "plan" (the saved settings as a plan: item_plan.plan_of_rules,
    cleaned), "box" (item_box of its layers: its still picture's area while its preview is made),
    "moves", "strengths", "pivots", "period", "once", "kinds", "mid"}: what the 악세사리 · 바디템 tabs edit an item with; "kinds"
    the drawn kinds of the code (accessories.KINDS but the generated ones) with their pivots."""
    if not isinstance(body, dict):
        raise ValueError("요청은 JSON 객체여야 합니다")
    catalog = Catalog()
    item = body.get("item")
    slot = item_slot(catalog, item)
    if slot == hair_motion.HAIR_SLOT:
        return hair_motion_info(catalog, item)
    layers = item_layers(catalog, slot, item)
    rules = accessories.load().get(item, {})
    generated = {k for ks in accessories.GENERATED.values() for k in ks}
    elements = item_brief.elements_of(layers)
    plan, _ = item_plan.clean_plan(item_plan.plan_of_rules(rules, layers), elements, rules)
    return {"item": item, "slot": slot, "rules": rules, "layers": layers, "elements": elements, "plan": plan,
            "box": item_box(layers),  # (its still picture's area while its preview is made: the page's drawItemStill)
            "moves": {k: {f: v[f] for f in ("label", "max", "default", "unit", "pivot", "span")}
                      for k, v in accessories.MOVES.items()},
            "strengths": {k: {"label": item_brief.STRENGTH_LABELS[k], "times": v} for k, v in item_brief.STRENGTHS.items()},
            "pivots": list(accessories.MOVE_PIVOTS), "period": accessories.PERIOD, "once": accessories.ONCE_FRAMES,
            "kinds": [{"id": k, "pivot": accessories.PIVOTS[k]} for k in accessories.KINDS if k not in generated],
            "generated": sorted(accessories.GENERATED) + list(accessories.TRACK_KINDS), "mid": accessories.MID_X}


def item_rules_of_body(catalog, slot, item, body, saving=False):
    """(the settings of a preview's or a save's body, what was fitted): its "plan" turned into settings
    (item_plan.clean_plan, then brief_of_plan, item_brief.clean_brief and rules_of, over the item's saved settings),
    else its "rules" (clean_item_rules). A plan saved must have every ask's way picked and none that adds a part
    (item_plan.plan_block: ValueError with its sentence). -> (rules, fixes, the plan as these settings are: its parts
    kept, each its source the kind it was written as (an own move's u_<item>_<n>), cleaned over them; None for
    "rules"). A card saved goes on as that plan: a second save keeps what its parts hang on (hand, piece, cut). A
    hair's: hair_settings_of_body."""
    if slot == hair_motion.HAIR_SLOT:
        return hair_settings_of_body(catalog, item, body, saving)
    if "plan" in body:
        layers = item_layers(catalog, slot, item)
        elements = item_brief.elements_of(layers)
        saved = accessories.load().get(item, {})
        plan, fixes = item_plan.clean_plan(body["plan"], elements, saved)
        stop = item_plan.plan_block(plan) if saving else ""
        if stop:
            raise ValueError(stop)
        brief, more = item_brief.clean_brief(item_plan.brief_of_plan(plan), elements, saved)
        written = []
        rules, again = item_brief.rules_of(item, brief, layers, saved, written)
        rules, last = clean_item_rules(catalog, item, rules)
        kept = [i for i in plan["items"] if not i["removed"]]
        if len(kept) == len(written):   # (each part kept is a part of the brief, in order: clean_plan dropped the rest)
            kept = [{**i, "source": {**i["source"], "kind": kind}} if kind else i for i, kind in zip(kept, written)]
        as_saved, _ = item_plan.clean_plan({**plan, "items": kept}, elements, rules)
        return rules, fixes + more + again + last, as_saved
    return (*clean_item_rules(catalog, item, body.get("rules")), None)


def clean_item_plan_request(body):
    """What an item plan job needs from a POST /api/item-motion/plan body ({"item", "request", "plan"?: the card open,
    to refine, with "planRequest"?: the request it was asked with}); ValueError (Korean) otherwise."""
    if not isinstance(body, dict):
        raise ValueError("요청은 JSON 객체여야 합니다")
    catalog = Catalog()
    item = body.get("item")
    slot = item_slot(catalog, item)
    request = body.get("request")
    if not isinstance(request, str) or not request.strip():
        raise ValueError("요청을 써 주세요")
    if len(request) > CREATE_REQUEST_MAX:
        raise ValueError(f"요청은 {CREATE_REQUEST_MAX}자까지 쓸 수 있습니다")
    card, card_request = body.get("plan"), body.get("planRequest")
    if card is not None and slot == hair_motion.HAIR_SLOT:
        card, _ = hair_plan.clean_plan(card, hair_places(catalog, item), hair_motion.settings_for(item))
    elif card is not None:
        layers = item_layers(catalog, slot, item)
        card, _ = item_plan.clean_plan(card, item_brief.elements_of(layers), accessories.load().get(item, {}))
    if card is not None:
        if card_request is not None and (not isinstance(card_request, str) or len(card_request) > CREATE_REQUEST_MAX):
            raise ValueError("planRequest는 그 연출안을 받은 요청 글이어야 합니다")
    elif card_request is not None:
        raise ValueError("planRequest는 다듬을 연출안(plan)과 함께 보냅니다")
    return {"item": item, "slot": slot, "request": request.strip(), "card": card,
            "cardRequest": card_request.strip() if isinstance(card_request, str) else None,
            "from": clean_version_from(body)}


def clean_part_check(body):
    """POST /api/rig-test/parts/check {"facts", "images": {"piece", "poses"}}: what the 조각 card measured of a piece and
    its two pictures, checked (part_check.clean_facts, clean_images). ValueError (Korean) otherwise."""
    import part_check
    if not isinstance(body, dict):
        raise ValueError("본문: {facts, images}")
    return {"facts": part_check.clean_facts(body.get("facts")), "images": part_check.clean_images(body.get("images"))}


def run_part_check(job, progress):
    """A piece checked by Claude (part_check.ask), the answer made the report card (part_check.clean_report) ->
    {"report", "dropped": fixes left out, "usage", "mode"}. JobFailed (Korean) when it could not ask or the answer is
    no report (the usage on the job all the same)."""
    import part_check
    inputs = create_inputs.pop(job["id"], None)
    if inputs is None:
        raise JobFailed("요청 내용을 찾지 못했습니다. 다시 해 주세요")
    progress(0, 2, "Claude가 조각을 보는 중")
    try:
        got = part_check.ask(inputs["facts"], inputs["images"])
    except motion_ai.MotionAIError as e:
        raise JobFailed(f"Claude에게 검사를 받지 못했습니다: {e}") from None
    job["usage"] = got["usage"]
    progress(1, 2, "받은 검사를 정리하는 중")
    try:
        report, dropped = part_check.clean_report(got["report"])
    except ValueError:
        raise JobFailed("AI가 준 검사 결과를 쓸 수 없습니다. 다시 해 주세요") from None
    progress(2, 2, "검사 완료")
    return {"report": report, "dropped": dropped, "usage": got["usage"], "mode": got["mode"]}


def run_motion_v2(job, progress):
    """A 파츠 v2 motion made by words (motion_v2.ask), the answer held to what the rig can show (motion_v2.clean_motion)
    -> {"motion", "fixes": what was changed, "usage", "mode"}. JobFailed (Korean) when it could not ask or the answer is
    no motion (the usage on the job all the same)."""
    inputs = create_inputs.pop(job["id"], None)
    if inputs is None:
        raise JobFailed("요청 내용을 찾지 못했습니다. 다시 해 주세요")
    progress(0, 2, "Claude가 모션을 만드는 중")
    try:
        got = motion_v2.ask(inputs["request"], inputs["previous"])
    except motion_ai.MotionAIError as e:
        raise JobFailed(f"Claude에게 모션을 받지 못했습니다: {e}") from None
    job["usage"] = got["usage"]
    progress(1, 2, "받은 모션을 맞추는 중")
    try:
        motion, fixes = motion_v2.clean_motion(got["motion"])
    except ValueError as e:
        raise JobFailed(f"AI가 준 모션을 쓸 수 없습니다({e}). 다시 해 주세요") from None
    progress(2, 2, "시안 완료")
    return {"motion": motion, "fixes": fixes, "usage": got["usage"], "mode": got["mode"]}


def save_motion_v2(body):
    """POST /api/motion-v2/save -> motion_v2.save."""
    return motion_v2.save(body)


def trash_motion_v2(body):
    """POST /api/motion-v2/trash -> motion_v2.trash."""
    return motion_v2.trash(body)


def run_item_plan(job, progress):
    """An item plan job: the item drawn with its elements numbered (item_brief.item_picture), the AI asked once
    (motion_ai.ask_item_plan, with the card to refine and its request), the answer cleaned (item_plan.clean_plan) and,
    to refine with the same request, what the designer did not comment on put back (item_plan.keep_uncommented) ->
    {"item", "plan", "fixes", "usage", "mode", "request", "draftId"} (the plan kept as a version: keep_item_draft, from
    the version the body named). JobFailed (Korean) when the AI could not be asked or its answer is no plan (the usage
    on the job all the same)."""
    inputs = create_inputs.pop(job["id"], None)
    if inputs is None:
        raise JobFailed("요청 내용을 찾지 못했습니다. 다시 해 주세요")
    catalog = Catalog()
    item, slot, card = inputs["item"], inputs["slot"], inputs["card"]
    progress(0, 2, "Claude에게 아이템 연출안을 묻는 중")
    layers = item_layers(catalog, slot, item)
    elements = item_brief.elements_of(layers)
    hair = slot == hair_motion.HAIR_SLOT
    rules = hair_motion.settings_for(item) if hair else accessories.load().get(item, {})
    places = hair_places(catalog, item, layers) if hair else None
    picture = item_brief.item_picture(catalog, slot, item, elements)
    try:
        if hair:
            got = motion_ai.ask_hair_plan(inputs["request"], item, places, rules, picture, card, inputs["cardRequest"])
        else:
            got = motion_ai.ask_item_plan(inputs["request"], item, layers, rules, picture, card, inputs["cardRequest"])
    except motion_ai.MotionAIError as e:
        raise JobFailed(f"Claude에게 연출안을 받지 못했습니다: {e}") from None
    job["usage"] = got["usage"]
    progress(1, 2, "받은 연출안을 검사하는 중")
    try:
        plan, fixes = hair_plan.clean_plan(got["plan"], places, rules) if hair else \
            item_plan.clean_plan(got["plan"], elements, rules)
    except ValueError:
        raise JobFailed("AI가 준 연출안을 쓸 수 없습니다. 다시 물어 주세요") from None
    if card is not None:
        same = (inputs["cardRequest"] or inputs["request"]).strip() == inputs["request"].strip()
        plan = item_plan.keep_uncommented(plan, card, same)
    draft_id = keep_item_draft(item, slot, plan, request=inputs["request"], kind="plan", from_id=inputs.get("from"))
    progress(2, 2, "연출안 완료")
    return {"item": item, "plan": plan, "fixes": fixes, "usage": got["usage"], "mode": got["mode"],
            "request": inputs["request"], "draftId": draft_id}


# 편집 탭's names of the item slots (catalog tabs), as the history tab says an item's work
ITEM_SLOT_LABELS = {"bditem": "백아이템", "bddeco": "아이템", "headwear": "헤드웨어", "headitem": "헤드템", "faceitem": "페이스템",
                    "hair": "헤어"}
ITEM_DRAFT_KINDS = ("plan", "save")
item_drafts_lock = threading.Lock()  # (a version written and the oldest pruned: one at a time)


def keep_item_draft(item, slot, plan, *, request, kind, from_id):
    """An item's version written to ITEM_DRAFTS_DIR: {"id", "item", "slot", "created", "request", "plan" (cleaned),
    "from", "kind": "plan" (asked or refined) | "save", "catalogVersion": the catalog version in use (the versions
    are shared by all of them: 이력 says one made in another)} -> its id, or None when it could not be written (what it
    keeps goes on all the same). "from" is from_id when that is a version kept of the same item, else None (a work never
    mixes items). Only the ITEM_DRAFTS_KEPT newest are kept."""
    was = None
    if isinstance(from_id, str) and DRAFT_ID.fullmatch(from_id):
        try:
            was = json.loads((ITEM_DRAFTS_DIR / f"{from_id}.json").read_text())
        except (OSError, ValueError):
            was = None
    draft_id = uuid.uuid4().hex[:12]
    record = {"id": draft_id, "item": item, "slot": slot, "created": time.time(), "request": request, "plan": plan,
              "from": from_id if isinstance(was, dict) and was.get("item") == item else None, "kind": kind,
              "catalogVersion": catalog_store.active_name()}
    try:
        with item_drafts_lock:
            ITEM_DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
            path = ITEM_DRAFTS_DIR / f"{draft_id}.json"
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(record, ensure_ascii=False))
            tmp.replace(path)
            kept = sorted(ITEM_DRAFTS_DIR.glob("*.json"), key=lambda q: q.stat().st_mtime, reverse=True)
            for old in kept[ITEM_DRAFTS_KEPT:]:
                old.unlink(missing_ok=True)
    except OSError:
        traceback.print_exc()
        return None
    return draft_id


def listed_item_draft(path):
    """{"id", "created", "request", "item", "slot", "slotLabel", "from", "kind", "catalogVersion"} of a kept version
    for the history list, or None for a file that is not one ("catalogVersion" None for one kept without it or with
    what is not a name). Its words are as kept: the page escapes them."""
    try:
        draft = json.loads(path.read_text())
        created = draft.get("created")
        if not isinstance(created, (int, float)) or isinstance(created, bool):
            created = path.stat().st_mtime
    except (OSError, ValueError, AttributeError):
        return None
    item, slot, request = draft.get("item"), draft.get("slot"), draft.get("request")
    if not isinstance(item, str) or slot not in ITEM_SLOT_LABELS or not isinstance(draft.get("plan"), dict) \
            or draft.get("kind") not in ITEM_DRAFT_KINDS:
        return None
    return {"id": path.stem, "created": created, "item": item, "slot": slot, "slotLabel": ITEM_SLOT_LABELS[slot],
            "request": " ".join(request.split())[:DRAFT_LIST_REQUEST] if isinstance(request, str) else "",
            "from": draft["from"] if isinstance(draft.get("from"), str) else None, "kind": draft["kind"],
            "catalogVersion": draft["catalogVersion"] if isinstance(draft.get("catalogVersion"), str) else None}


def list_item_drafts():
    """GET /api/item-drafts -> {"works": [{"drafts": [...]}], "kept": ITEM_DRAFTS_KEPT}: the kept versions
    (listed_item_draft) by work, as list_drafts lists the maker's drafts (works_of)."""
    try:
        paths = [q for q in ITEM_DRAFTS_DIR.glob("*.json") if DRAFT_ID.fullmatch(q.stem)]
    except OSError:
        paths = []
    return {"works": works_of([d for d in map(listed_item_draft, paths) if d is not None]), "kept": ITEM_DRAFTS_KEPT}


def read_item_draft(draft_id):
    """GET /api/item-drafts/<id>: a kept version as it was written. ValueError (Korean) for an id that is not one (400)
    and a version not kept or not read (404)."""
    if not isinstance(draft_id, str) or not DRAFT_ID.fullmatch(draft_id):
        raise ValueError("버전 id가 올바르지 않습니다")
    try:
        draft = json.loads((ITEM_DRAFTS_DIR / f"{draft_id}.json").read_text())
    except FileNotFoundError:
        raise ValueError(f"버전을 찾지 못했습니다 (최근 {ITEM_DRAFTS_KEPT}개만 남습니다)") from None
    except (OSError, ValueError):
        raise ValueError("버전 파일을 읽지 못했습니다") from None
    if not isinstance(draft, dict) or not isinstance(draft.get("plan"), dict):
        raise ValueError("버전 파일을 읽지 못했습니다")
    return draft


def clean_version_from(body):
    """A body's "from" (the version the card came from): None, or a string (a version not kept is noted as none)."""
    got = body.get("from")
    if got is not None and not isinstance(got, str):
        raise ValueError("from은 버전 id(글)여야 합니다")
    return got


ITEM_BOX_MARGIN, ITEM_BOX_MARGIN_MIN = 0.25, 40   # the item alone's area: around its elements, a quarter of its longer side (40 px at least)


ITEM_BOX_STEP = 2  # every other frame drawn to find how far the item goes (its moves are slow: none slips between)


def drawn_box(lottie, step=ITEM_BOX_STEP):
    """[x0, y0, x1, y1] (canvas px) around all the Lottie draws over its frames (every `step`th, by rlottie: what the
    GIF export draws), None when it draws nothing or cannot be drawn: how far an item alone goes while it moves (a
    whirl, a swing reach past its elements' boxes at rest)."""
    try:
        from rlottie_python import LottieAnimation
        animation = LottieAnimation.from_data(json.dumps(lottie, separators=(",", ":")))
        if not animation.animation_p:
            return None
        ip, op = int(lottie.get("ip", 0)), int(lottie["op"])
        box = None
        for n in range(0, max(op - ip, 1), step):
            got = animation.render_pillow_frame(frame_num=n).split()[3].getbbox()
            if got:
                box = list(got) if box is None else [min(box[0], got[0]), min(box[1], got[1]),
                                                     max(box[2], got[2]), max(box[3], got[3])]
        return box
    except Exception:  # noqa: BLE001 - only the area is lost (the elements' boxes are used): the trace in the log
        traceback.print_exc()
        return None


def item_box(layers, drawn=None):
    """The area the item editor shows the item alone in: the box around its drawn elements (item_layers; a group's own
    box is not drawn) and around what it draws while it moves (`drawn`: drawn_box), each side out by ITEM_BOX_MARGIN
    of its longer side (ITEM_BOX_MARGIN_MIN px at least), kept in the canvas -> [x0, y0, x1, y1] in whole px."""
    from catalog_scene import CANVAS
    boxes = [e["box"] for layer in layers for e in layer["elements"] if not e.get("group")] + ([drawn] if drawn else [])
    if not boxes:
        return [0, 0, *CANVAS]
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    pad = max(ITEM_BOX_MARGIN * max(x1 - x0, y1 - y0), ITEM_BOX_MARGIN_MIN)
    return [max(0, math.floor(x0 - pad)), max(0, math.floor(y0 - pad)),
            min(CANVAS[0], math.ceil(x1 + pad)), min(CANVAS[1], math.ceil(y1 + pad))]


def _shifted(prop, d):
    """A position property moved by d (x, y): a fixed value, keyframes (their "s" and "e"), or one axis' own (d a number)."""
    def move(v):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return v + d
        if isinstance(v, list) and v and not isinstance(d, (list, tuple)):
            return [v[0] + d, *v[1:]]
        if isinstance(v, list) and len(v) >= 2:
            return [v[0] + d[0], v[1] + d[1], *v[2:]]
        return v
    if prop.get("a") == 1:
        return {**prop, "k": [{**k, **{key: move(k[key]) for key in ("s", "e") if key in k}} if isinstance(k, dict) else k
                              for k in prop.get("k", [])]}
    return {**prop, "k": move(prop.get("k"))}


def crop_lottie(lottie, box):
    """A new Lottie of `lottie` cut to box [x0, y0, x1, y1] (canvas px): its size the box's, and the layers with no
    parent (the bones the rest hang on) moved by (-x0, -y0), their position fixed, keyframed or split in x and y. No
    precomp (lottie_compat would refuse it at the export)."""
    out = copy.deepcopy(lottie)
    x0, y0, x1, y1 = box
    out["w"], out["h"] = x1 - x0, y1 - y0
    for layer in out.get("layers", []):
        if "parent" in layer or not isinstance(layer.get("ks"), dict) or not isinstance(layer["ks"].get("p"), dict):
            continue
        p = layer["ks"]["p"]
        if p.get("s") is True:
            layer["ks"]["p"] = {**p, "x": _shifted(p["x"], -x0), "y": _shifted(p["y"], -y0)}
        else:
            layer["ks"]["p"] = _shifted(p, (-x0, -y0))
    return out


def item_motion_preview(body):
    """POST /api/item-motion/preview {"item", "plan" or "rules", "selection", "alone"?} -> {"lottie", "frames",
    "missing", "made", "fixes", "rules", "box"}: the selection's face, skin and hair (ITEM_AVATAR_SLOTS) and the
    required slots it fills, with the item alone, the item moving by those settings (saved or not:
    catalog_rig.item_preview), the rest at rest; the avatar's other items made first when they are not (as the maker's
    preview), "box" the whole canvas. With "alone": true the item by itself, nothing made, cut to its area (item_box,
    crop_lottie), "box" that area."""
    if not isinstance(body, dict):
        raise ValueError("요청은 JSON 객체여야 합니다")
    alone = body.get("alone", False)
    if not isinstance(alone, bool):
        raise ValueError("alone은 true 또는 false여야 합니다")
    catalog = Catalog()
    item = body.get("item")
    slot = item_slot(catalog, item)
    if slot == hair_motion.HAIR_SLOT:
        return hair_motion_preview(catalog, item, body, alone)
    rules, fixes, _ = item_rules_of_body(catalog, slot, item, body)
    selection = clean_draft_selection(body.get("selection"))
    avatar = {k: v for k, v in selection.items() if k not in ITEM_SLOTS}
    made = []
    if not alone:
        with stage("ensure"):
            made = ensure_items(catalog, [avatar], "아이템 모션 준비")
    with item_motion_lock, stage("compose"):
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        lottie, missing = catalog_rig.item_preview(catalog, {**avatar, slot: item}, slot, item, rules,
                                                   acting_state["head_box"], ITEM_PREVIEW_WORK, alone=alone)
    from catalog_scene import CANVAS
    box = [0, 0, *CANVAS]
    if alone:
        box = item_box(item_layers(catalog, slot, item), drawn_box(lottie) if lottie else None)
        if lottie:
            lottie = crop_lottie(lottie, box)
    return {"lottie": lottie, "frames": catalog_rig.ITEM_PREVIEW_FRAMES, "missing": missing,
            "made": ["/".join(s) for s in made], "fixes": fixes, "rules": rules, "box": box}


def write_accessory_parts(config):
    """The version folder's accessory_parts.json (accessories.ACCESSORY_PARTS) written as it is kept: an item a line,
    in the order given."""
    lines = [f" {json.dumps(item)}: {json.dumps(rules, ensure_ascii=False)}" for item, rules in config.items()]
    path = accessories.ACCESSORY_PARTS
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text("{\n" + ",\n".join(lines) + "\n}\n")
    tmp.replace(path)


def mark_item_reviewed(key):
    """catalog_store.mark_reviewed for a save whose settings are written already (the caller holds item_motion_lock): a
    mark that cannot be written (a full disk) is said in the log and the save goes on to its generate job, never a 500
    over settings that are kept. The item then shows 「다시 맞춰야 함」 once more, till its next save."""
    try:
        catalog_store.mark_reviewed(key)
    except OSError:
        traceback.print_exc()


def item_motion_save(body):
    """POST /api/item-motion/save {"item", "plan" or "rules", "request"?, "from"?} -> {"item", "rules", "fixes", "job",
    "draftId", "plan" (the card as saved: item_rules_of_body's; None for "rules")}: the item's settings (item_rules_of_body) written
    to the version folder's accessory_parts.json as cleaned (clean_item_rules; {} takes the item out of it), and the item rigged
    again for every motion (a generate job, forced: its bones are not what its fragments were made with; the
    manifest's accessories and their tracks are written again by it). A plan saved is kept as a version of kind "save"
    (keep_item_draft: the request it was asked with, the version it came from; "draftId" None when it was not written,
    and for "rules")."""
    if not isinstance(body, dict):
        raise ValueError("요청은 JSON 객체여야 합니다")
    catalog = Catalog()
    item = body.get("item")
    slot = item_slot(catalog, item)
    request, from_id = body.get("request", ""), clean_version_from(body)
    if not isinstance(request, str) or len(request) > CREATE_REQUEST_MAX:
        raise ValueError(f"request는 그 연출안을 받은 요청 글이어야 합니다 ({CREATE_REQUEST_MAX}자까지)")
    if slot == hair_motion.HAIR_SLOT:
        return hair_motion_save(catalog, item, body, request, from_id)
    rules, fixes, plan = item_rules_of_body(catalog, slot, item, body, saving=True)
    with item_motion_lock:
        config = accessories.load(accessories.ACCESSORY_PARTS)
        if rules:
            config[item] = rules
        else:
            config.pop(item, None)
        write_accessory_parts(config)
        mark_item_reviewed(f"{slot}/{item}")  # (settings saved, or taken out: looked at in this version)
    with rig_test_lock:
        rig_test_state["rigs"].pop((slot, item), None)  # (파츠 v2's: rigged with the settings before; a hair's are read a call)
    job = new_job([(slot, item)], None, True, f"아이템 모션 저장: {item}")
    draft_id = keep_item_draft(item, slot, plan, request=request.strip(), kind="save", from_id=from_id) \
        if plan is not None else None
    return {"item": item, "rules": rules, "fixes": fixes, "job": summary(job), "draftId": draft_id, "plan": plan}


# ---------------------------------------------------------------- 헤어 tab: a hair's bending (hair_motion, hair_plan)
def hair_places(catalog, item, layers=None):
    """{"front" / "back": [element numbers]} of the hair's parts that bend (hair_motion.parts_of): the elements of
    their layers, numbered as item_brief.elements_of numbers the hair's (the preview's boxes, the AI's picture)."""
    elements = item_brief.elements_of(layers if layers is not None else item_layers(catalog, hair_motion.HAIR_SLOT, item))
    out = {}
    for part, keys in hair_motion.parts_of(hair_motion.catalog_points(catalog, item)).items():
        numbers = [e["n"] for e in elements if e["layer"] in keys]
        if numbers:
            out[part] = numbers
    return out


def hair_motion_info(catalog, item):
    """POST /api/item-motion/item for a hair -> {"item", "slot": "hair", "settings" (hair_motion.settings_for),
    "saved" (whether the file has it), "places" (hair_places: none for a hair too short to bend), "layers",
    "elements", "plan" (its settings as a plan: hair_plan.plan_of_settings, cleaned), "box" (item_box of its layers: its
    still picture's area while its preview is made), "motions" ([{"name", "label"}]
    the studio's: what it may be previewed in), "motion" (HAIR_PREVIEW_MOTION), "mid"}."""
    layers = item_layers(catalog, hair_motion.HAIR_SLOT, item)
    places = hair_places(catalog, item, layers)
    settings = hair_motion.settings_for(item)
    plan, _ = hair_plan.clean_plan(hair_plan.plan_of_settings(settings, places), places, settings)
    labels = catalog_rig.motion_labels()
    motions = [{"name": name, "label": str(labels[name][1]) if labels.get(name) else name}
               for name in catalog_rig.all_motions()]
    return {"item": item, "slot": hair_motion.HAIR_SLOT, "settings": settings, "saved": item in hair_motion.load(),
            "places": places, "layers": layers, "elements": item_brief.elements_of(layers), "plan": plan,
            "box": item_box(layers),
            "motions": motions, "motion": HAIR_PREVIEW_MOTION, "mid": accessories.MID_X}


def hair_settings_of_body(catalog, item, body, saving=False):
    """(the hair's settings of a preview's or a save's body, what was fitted, the plan as these settings are or None):
    its "plan" turned into settings (hair_plan.clean_plan over the hair's saved settings, then settings_of_plan; a
    plan saved must have every ask's way picked: item_plan.plan_block), else its "settings" (hair_motion.clean_settings).
    ValueError (Korean) otherwise."""
    if "plan" in body:
        places = hair_places(catalog, item)
        plan, fixes = hair_plan.clean_plan(body["plan"], places, hair_motion.settings_for(item))
        stop = item_plan.plan_block(plan) if saving else ""
        if stop:
            raise ValueError(stop)
        settings = hair_plan.settings_of_plan(plan, places)
        # (what was taken out goes, but a follow turned off: it stays on the card, taken out, to turn on again)
        kept = [i for i in plan["items"] if not i["removed"] or i["kind"] == "follow"]
        as_saved, _ = hair_plan.clean_plan({**plan, "items": kept}, places, settings)
        return settings, fixes, as_saved
    return hair_motion.clean_settings(body.get("settings")), [], None


def hair_motion_preview(catalog, item, body, alone):
    """POST /api/item-motion/preview for a hair {"item", "plan" or "settings", "motion"? (a motion of the studio's,
    HAIR_PREVIEW_MOTION when none), "selection", "alone"?} -> {"lottie", "frames", "missing", "made", "fixes",
    "settings", "box"}: the selection's face, skin and hair slots with this hair, moving by the motion, the hair bending
    by those settings (catalog_rig.hair_preview: live, as acting composes); the avatar's items made first when they
    are not. With "alone" the hair by itself, cut to its area (item_box, crop_lottie)."""
    settings, fixes, _ = hair_settings_of_body(catalog, item, body)
    name = body.get("motion", HAIR_PREVIEW_MOTION)
    motions = catalog_rig.all_motions()
    if not isinstance(name, str) or name not in motions:
        raise ValueError("프리뷰 모션을 찾지 못했습니다: 스튜디오의 모션 이름이어야 합니다")
    motion = motions[name]
    selection = clean_draft_selection(body.get("selection"))
    chosen = {**{k: v for k, v in selection.items() if k not in ITEM_EDIT_SLOTS}, hair_motion.HAIR_SLOT: item}
    with stage("ensure"):
        made = ensure_items(catalog, [chosen], "헤어 모션 준비")
    with acting_lock, stage("compose"):
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        lottie, missing = catalog_rig.hair_preview(catalog, chosen, item, settings, motion, acting_state["head_box"],
                                                   acting_state["rigs"], alone=alone)
    from catalog_scene import CANVAS
    box = [0, 0, *CANVAS]
    if alone:
        box = item_box(item_layers(catalog, hair_motion.HAIR_SLOT, item), drawn_box(lottie) if lottie else None)
        if lottie:
            lottie = crop_lottie(lottie, box)
    return {"lottie": lottie, "frames": motion.frames, "missing": missing, "made": ["/".join(s) for s in made],
            "fixes": fixes, "settings": settings, "box": box}


def hair_motion_save(catalog, item, body, request, from_id):
    """POST /api/item-motion/save for a hair -> {"item", "settings", "fixes", "job", "draftId", "plan"}: its settings
    (hair_settings_of_body) written to the version folder's hair_motion.json (hair_motion.save_settings: the defaults take it out),
    the hair rigged again for every motion (a generate job, forced), a plan saved kept as a version of kind "save"."""
    settings, fixes, plan = hair_settings_of_body(catalog, item, body, saving=True)
    with item_motion_lock:
        hair_motion.save_settings(item, settings)
        mark_item_reviewed(f"{hair_motion.HAIR_SLOT}/{item}")
    job = new_job([(hair_motion.HAIR_SLOT, item)], None, True, f"헤어 모션 저장: {item}")
    draft_id = keep_item_draft(item, hair_motion.HAIR_SLOT, plan, request=request.strip(), kind="save",
                               from_id=from_id) if plan is not None else None
    return {"item": item, "settings": settings, "fixes": fixes, "job": summary(job), "draftId": draft_id, "plan": plan}


def user_motion_action(body):
    """POST /api/user-motions:
    {"action": "save", "draftId", "name", "label", "kind", "replace"?} -> {"name", "label", "kind"}: the draft kept as
        a motion of the studio's (a name already kept only with "replace": true; a label of at most
        user_motions.LABEL_MAX characters: a Lottie exported carries it);
    {"action": "delete", "name"} -> {"deleted", "trashId", "job"}: the motion's file moved to the trash (user_motions.trash:
        it waits there under "trashId") and its rigged fragments removed (a delete job over the items the manifest has it
        for; "job" its summary, None when none had it);
    {"action": "trashed"} -> {"items": [{"id", "name", "label", "kind", "trashed"}, ...]}: the trash, the latest first;
    {"action": "restore", "id"} -> {"name"}: a trashed motion a motion again, under its name or name_2... when that is
        taken (its rigged fragments were removed with the delete: they are made again like any motion's);
    {"action": "purge", "id"} -> {"purged": id}: a trashed motion removed for good;
    {"action": "import", "data": a motion file} -> {"name"}: kept under its name, or name_2... when that is taken;
    {"action": "mark", "names": [name, ...], "stage": "test" | "release"} -> {"marked": [name], "refused": [{"name",
        "reason"}]}: 태깅's mark of motions, the code's (user_motions.set_code_stage) and the designers' (set_release:
        the engine bundle takes the 릴리즈 ones); one that draws a graphic of its own is refused 릴리즈, the rest go on.
    ValueError (Korean) otherwise; for a file of the trash or of the motions' folder that cannot be read a fixed sentence
    (what the file holds, which the checks quote, is never sent back)."""
    if not isinstance(body, dict):
        raise ValueError("요청은 JSON 객체여야 합니다")
    action = body.get("action")
    if action == "save":
        draft, motion = read_draft(body.get("draftId"))
        name = body.get("name")
        if not user_motions.is_user_name(name):
            raise ValueError("모션 이름은 u_로 시작하는 영문 소문자·숫자·밑줄이어야 합니다 (u_ 뒤 1~40자)")
        with user_motions_lock:
            if (user_motions.USER_MOTIONS_DIR / f"{name}.json").exists() and body.get("replace") is not True:
                raise ValueError(f"{name}: 이미 있는 이름입니다. 다른 이름을 쓰거나 덮어쓰기를 골라 주세요")
            base = draft["base"]   # (a base handed in as a Lottie is not a motion of the studio's: made over none)
            was_released = name in user_motions.release_marks()
            record = user_motions.save(name, body.get("label"), body.get("kind"),
                                       dataclasses.replace(motion, name=name), draft["edit"], draft["request"],
                                       None if isinstance(base, str) and IMPORT_BASE.fullmatch(base) else base)
        note_saved(body["draftId"], name)  # (the 히스토리 tab's row says it was saved, and as what)
        # a save is a motion made or changed: 테스트 (user_motions.save). One that was 릴리즈 says it is no more
        return {**{k: record[k] for k in ("name", "label", "kind")},
                **({"releaseDropped": True} if was_released else {})}
    if action == "delete":
        name = body.get("name")
        if not user_motions.is_user_name(name):
            raise ValueError("스튜디오에서 만든 모션(u_로 시작)만 지울 수 있습니다")
        with user_motions_lock:
            if not (user_motions.USER_MOTIONS_DIR / f"{name}.json").is_file():
                raise ValueError(f"{name}: 그런 모션이 없습니다")
            try:
                trash_id = user_motions.trash(name)
            except ValueError:  # (the file cannot be read: what it holds, which the check quotes, is not sent back)
                raise ValueError("모션 파일을 읽지 못해 휴지통으로 옮기지 못했습니다") from None
        items = [tuple(key.split("/", 1)) for key, entry in catalog_rig.load_manifest()["items"].items()
                 if name in entry.get("motions", {})]
        job = new_job(items, [name], False, f"만든 모션 삭제: {name}", "delete") if items else None
        return {"deleted": name, "trashId": trash_id, "job": summary(job) if job else None}
    if action == "trashed":
        with user_motions_lock:  # (read each time: a purge or a restore moves no folder time to key a cache on)
            return {"items": user_motions.trashed()}
    if action == "restore":
        with user_motions_lock:
            try:
                return {"name": user_motions.restore(body.get("id"))}
            except ValueError as e:
                if str(e) == NO_SUCH_TRASHED:
                    raise
                raise ValueError("휴지통의 모션 파일을 읽지 못했습니다") from None  # (as above: the file's content not echoed)
    if action == "purge":
        trash_id = body.get("id")
        with user_motions_lock:
            user_motions.purge(trash_id)  # (ValueError NO_SUCH_TRASHED for an id that is none or not in the trash)
        return {"purged": trash_id}
    if action == "import":
        with user_motions_lock:
            return {"name": user_motions.import_(body.get("data"))}
    if action == "mark":
        return mark_motions(body.get("names"), body.get("stage"))
    raise ValueError('action은 "save", "delete", "trashed", "restore", "purge", "import", "mark" 중 하나여야 합니다')


def mark_motions(names, stage):
    """태깅: motions marked 테스트 ("test") or 릴리즈 ("release") -> {"marked": [name], "refused": [{"name", "reason"}]}.
    A name that is no motion of the code's nor a designer's file is a ValueError before anything is marked; a designer
    motion that draws a graphic of its own is refused 릴리즈 (the engine cannot draw it yet) and the others go on."""
    if stage not in user_motions.STAGES:
        raise ValueError('stage는 "test" 또는 "release"여야 합니다')
    if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
        raise ValueError("names: 표시할 모션 이름의 목록이어야 합니다")
    code = lottie_release.code_motion_names()
    marked, refused = [], []
    with user_motions_lock:
        unknown = [n for n in names if n not in code and not (user_motions.is_user_name(n)
                                                              and (user_motions.USER_MOTIONS_DIR / f"{n}.json").is_file())]
        if unknown:
            raise ValueError(f"그런 모션이 없습니다: {', '.join(unknown[:5])}")
        for name in dict.fromkeys(names):
            if name in code:
                user_motions.set_code_stage(name, stage)
                marked.append(name)
                continue
            try:
                user_motions.set_release(name, stage == "release")
                marked.append(name)
            except ValueError as e:
                # (a file that cannot be read: what it holds, which the checks quote, is not sent back)
                refused.append({"name": name, "reason": str(e) if str(e) == user_motions.RELEASE_GRAPHICS
                                else user_motions.RELEASE_UNREADABLE})
    return {"marked": marked, "refused": refused}


def rig_package(body):
    """POST /api/rig/package: the rig package of the selection's avatar (rig_package.build), for the engine prototype
    to draw and move in the browser (the items it needs made first, as for /api/rig)."""
    import rig_package as package
    selection = body.get("selection") if isinstance(body, dict) else None
    if not isinstance(selection, dict) or not all(isinstance(k, str) and (v is None or isinstance(v, str))
                                                  for k, v in selection.items()):
        raise ValueError("selection must be {slot: item id or null}")
    catalog = Catalog()
    with stage("ensure"):
        ensure_items(catalog, [selection], "리깅 탭 준비")
        ensure_arm_fragments(catalog, selection)
    with acting_lock, stage("build"):
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        return package.build(catalog, selection, acting_state["head_box"], acting_state["rigs"])


JOINT_LAB = ROOT / "tools" / "joint_split"  # the 모아보기 tab (its page, its package)


def lab_joint_package(body):
    """POST /api/lab/joints/package: the selection's rig package for 모아보기 (tools/joint_split:
    every item rigged on the spot, outfits skinned too, and the limb joints), from the rigs the 리깅 tab keeps."""
    selection = body.get("selection") if isinstance(body, dict) else None
    if not isinstance(selection, dict) or not all(isinstance(k, str) and (v is None or isinstance(v, str))
                                                  for k, v in selection.items()):
        raise ValueError("selection must be {slot: item id or null}")
    if str(JOINT_LAB) not in sys.path:
        sys.path.insert(0, str(JOINT_LAB))
    import export as joint_export
    catalog = Catalog()
    with acting_lock:
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        return joint_export.package(catalog, selection, acting_state["rigs"], acting_state["head_box"])


def write_lines(body):
    """POST /api/acting/write: a new monologue on an acting sample's theme by the on-device models
    (dialogue_writer: WRITER_URL writes, ACTING_URL tags) -> {"lines", "tagged"}; ValueError for an unknown
    sample, dialogue_writer.WriterUnavailable without the writer."""
    import dialogue_writer
    sample_id = body.get("sample") if isinstance(body, dict) else None
    samples = json.loads((ROOT / "catalog" / "acting_samples.json").read_text())["samples"]
    sample = next((s for s in samples if s["id"] == sample_id), None)
    if not sample:
        raise ValueError(f"unknown sample: {sample_id!r}")
    got = dialogue_writer.write(sample)
    return {"lines": [{"speaker": l["speaker"], "text": l["text"]} for l in got["lines"]], "tagged": got["tagged"]}


CHAT_RATES = (5.0, 20.0)  # syllables a second a chat may be said at


def unmade_items(catalog, selections, manifest):
    """The items of the selections the live acting cannot draw yet: no static fragment, or a face not rigged to
    talk (catalog_rig.live_compose leaves them out)."""
    shared = catalog_rig.shared_rigs(catalog)
    out = []
    for selection in selections:
        for slot, item in catalog.selected_items(selection):
            src = catalog_rig.rig_source(shared, slot, item)
            entry = manifest["items"].get("/".join(src), {})
            unmade = not catalog_rig.static_path(*src).exists() or "error" in entry or not entry.get("static")
            if slot == catalog_rig.FACE_SLOT and not any(entry.get("motions", {}).get(m, {}).get("own")
                                                         for m in catalog_rig.LIVE_REFERENCE):
                unmade = True
            if unmade and src not in out:
                out.append(src)
    return out


def ensure_items(catalog, selections, label):
    """Make what the avatars need for the live acting (every item's static look, and the talk: it rigs the face
    live), as a job in the queue so it never runs alongside another; back when done. Not on a store of an older
    format: making anything clears it, which only the 모션 tab's generate should do. -> the items it made."""
    manifest = catalog_rig.load_manifest()
    if "previousFormat" in manifest:
        return []
    todo = unmade_items(catalog, selections, manifest)
    if not todo:
        return []
    job = new_job(todo, ["talk"], False, label)
    deadline = time.time() + FACE_WAIT
    while job["state"] in ("queued", "running") and time.time() < deadline:
        time.sleep(0.2)
    return todo


def prepare_chat(body):
    """POST /api/chat/prepare: both avatars made for the chat (ensure_items) and rigged for the live acting (a word
    acted once: the rigs stay in the server), so the first message plays at once. -> {"made", "missing"}."""
    import acting
    if not isinstance(body, dict):
        raise ValueError("a JSON object")
    avatars = {who: clean_selection(body.get(who), who) for who in ("me", "other")}
    catalog = Catalog()
    made = ensure_items(catalog, list(avatars.values()), "채팅 아바타 준비")
    missing = []
    with acting_lock:
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        motions = acting.chat_motions({"lines": [{"who": "me", "text": "음"}]})
        for who, (motion, _) in motions.items():
            _, got = catalog_rig.live_compose(catalog, avatars[who], motion, acting_state["head_box"],
                                              acting_state["rigs"], acting=True)
            missing += [m for m in got if m not in missing]
    return {"made": ["/".join(i) for i in made], "missing": missing}


def clean_selection(selection, name):
    if not isinstance(selection, dict) or not all(isinstance(k, str) and (v is None or isinstance(v, str))
                                                  for k, v in selection.items()):
        raise ValueError(f"{name} must be {{slot: item id or null}}")
    return selection


def clean_chat(body):
    """({"me": selection, "other": selection}, [(who, text or None, direction or None)], rate) of a POST /api/chat
    body; ValueError if not one. A message is a text, a direction ({"who", "direct"}: acted without words), or a
    wait ({"wait": s}: no message for that long; told as (None, None, {"wait": s}))."""
    import acting
    if not isinstance(body, dict):
        raise ValueError("a JSON object")
    avatars = {who: clean_selection(body.get(who), who) for who in ("me", "other")}
    messages = body.get("messages")
    if not isinstance(messages, list) or not 0 < len(messages) <= MAX_LINES:
        raise ValueError(f"messages: 1 to {MAX_LINES}")
    clean, shape = [], 'each message: {"who": "me" | "other", "text": "..."} or {"who", "direct": {...}}'
    for m in messages:
        if isinstance(m, dict) and "wait" in m:  # no message for a while: both avatars wait (acting.clean_wait)
            if set(m) != {"wait"}:
                raise ValueError('a wait is {"wait": seconds} alone')
            clean.append((None, None, {"wait": acting.clean_wait(m["wait"])}))
            continue
        if not isinstance(m, dict) or m.get("who") not in ("me", "other"):
            raise ValueError(shape)
        if "direct" in m:  # (acting.clean_direction says what a direction may be)
            if "text" in m:
                raise ValueError("a message is a text or a direction, not both")
            acting.clean_direction(m["direct"])
            clean.append((m["who"], None, m["direct"]))
            continue
        if not isinstance(m.get("text"), str):
            raise ValueError(shape)
        clean.append((m["who"], m["text"][:MAX_TEXT], None))
    rate = body.get("rate")
    rate = max(CHAT_RATES[0], min(CHAT_RATES[1], float(rate))) if isinstance(rate, (int, float)) \
        and not isinstance(rate, bool) else None
    return avatars, clean, rate


LOOK_LABELS = {"front": "정면", "up": "위", "down": "아래", "left": "왼쪽", "right": "오른쪽", "up_left": "왼쪽위",
               "up_right": "오른쪽위", "down_left": "왼쪽아래", "down_right": "오른쪽아래", "other": "상대"}


HEAD_LABELS = {"nod": "끄덕임", "shake": "도리도리", "bow": "꾸벅", "tilt": "갸웃", "tilt_left": "갸웃(왼쪽)",
               "tilt_right": "갸웃(오른쪽)"}
PRESET_GROUPS = {"idle": "대기", "event": "이벤트", "motion": "모션"}


def chat_options():
    """GET /api/chat/options: what a direction of the 채팅 tab is put together from (acting.clean_direction), each
    with its name in Korean: {"feelings", "looks", "heads", "gestures", "marks"}; where each named look is
    ("places": name -> [x, y], acting.DIRECT_LOOKS); and the presets to start from
    (catalog/direction_presets.json: "presets", their groups' names in "groups")."""
    import acting
    labels = mark_names()
    return {"feelings": {k: v for k, v in acting.LABELS.items() if k != "neutral"}, "looks": LOOK_LABELS,
            "heads": {h: HEAD_LABELS[h] for h in acting.DIRECT_HEADS},
            "gestures": {g: name for g, name in gesture_names().items() if g in acting.DIRECT_GESTURES},  # (with the motions whole)
            "marks": {m: labels.get(m, m) for m in acting.MARK_CLIPS},
            "places": {name: list(xy) for name, xy in acting.DIRECT_LOOKS.items()},  # (where on the page's pad)
            "presets": acting.DIRECT_PRESETS, "groups": PRESET_GROUPS}


def interrupt_at(body):
    """The time (s) a POST /api/chat body interrupts the chat at, or None; ValueError if it is no time."""
    import math
    at = body.get("interruptAt") if isinstance(body, dict) else None
    if at is None:
        return None
    if isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at) or at < 0:
        raise ValueError("interruptAt: seconds into the chat")
    return float(at)


def interrupt_blend(body):
    """The time (s) a POST /api/chat body blends an interrupted chat into waiting over, or None (the rules' own);
    ValueError if it is no time (chat_interrupt.interrupted says what it may be)."""
    blend = body.get("interruptBlend") if isinstance(body, dict) else None
    if blend is not None and (isinstance(blend, bool) or not isinstance(blend, (int, float))):
        raise ValueError("interruptBlend: seconds")
    return blend


def chat(body):
    """Both avatars of a chat acting it (acting.chat_motions): {"me": {"lottie", "missing"}, "other": {...},
    "duration", "lines": [{"who", "text", "blocked", "label", "t0", "t1", "chars"}]}. Each message is classified
    first (chat_classify: the acting model at ACTING_URL, else the actor's rules); a message the filter holds
    back is shown, not acted.

    With "interruptAt" (s): the acting interrupted there, both avatars going over to waiting over "interruptBlend" s
    (else the rules' INTERRUPT_BLEND). Only the moments around the cut are made (chat_interrupt.interrupted with
    LEAD: a second of the acting, the blend, the waiting), and the chat is not classified or acted again when it is
    the one acted last: the studio shows a held frame while it waits. {"interrupted": {"at", "blend", "from": s on
    the chat's clock the animations begin at}} too, and the duration is where they end on that clock."""
    import acting
    import chat_classify
    import chat_interrupt
    avatars, messages, rate = clean_chat(body)
    at, blend = interrupt_at(body), interrupt_blend(body)
    gains = acting.clean_gains(body.get("gains"))  # (larger looks and head moves, to compare: none by default)
    key = json.dumps([messages, rate, body.get("atOnce") is True, gains], ensure_ascii=False)
    known = acting_state.get("chat")  # (the chat acted last: its labels and both avatars' motions)
    known = known if known and known["key"] == key else None
    # (each with the messages before it: the v2 model reads a plain "응." after a confession as it is meant. A
    # direction is no message: never classified, and no message's context)
    before = lambda n: [(w, t) for w, t, _ in messages[:n] if t is not None]  # noqa: E731
    labels = known["labels"] if known else [
        None if text is None else chat_classify.classify_message(text, context=[(w == who, t) for w, t in before(n)])
        for n, (who, text, _) in enumerate(messages)]
    lines = [dict(direct) if who is None else {"who": who, "direct": direct} if text is None else
             chat_classify.to_line(who, text, label) for (who, text, direct), label in zip(messages, labels)]
    acted = [n for n, line in enumerate(lines) if not line.get("blocked")]
    script = {"lines": [lines[n] for n in acted], "rate": rate,
              "at_once": body.get("atOnce") is True,  # (each message's text shown whole: a long one acted in short)
              **({"gains": gains} if gains else {})}
    catalog = Catalog()
    ensure_items(catalog, list(avatars.values()), "채팅 아바타 준비")
    out, timed, idled = {}, {}, {}
    with acting_lock:
        if acting_state["head_box"] is None:
            acting_state["head_box"] = catalog_rig.reference_head_box(catalog)
        mtypes = {who: motion_types.type_of_selection(catalog, sel)[0] for who, sel in avatars.items()}
        start = 0  # the chat's frame the animations begin at
        if not acted:
            motions = {}
        else:
            whole = known["motions"] if known and known["mtypes"] == mtypes else \
                acting.chat_motions(script, motion_types=mtypes)
            if any(text is not None for _, text, _ in messages):  # (not a chat of no words: the waiting the page
                # shows once a chat has played through must not take the place of that chat, which may be interrupted)
                acting_state["chat"] = {"key": key, "labels": labels, "mtypes": mtypes, "motions": whole}
            motions = whole
            if at is not None:  # (ValueError: a time outside the chat, a blend that is no length)
                motions = chat_interrupt.interrupted(script, at, motion_types=mtypes, blend=blend,
                                                     lead=chat_interrupt.LEAD, acted=whole)
                start = chat_interrupt.clip_start(at, chat_interrupt.LEAD)
        for who, (motion, perf) in motions.items():
            lottie, missing = catalog_rig.live_compose(catalog, avatars[who], motion, acting_state["head_box"],
                                                       acting_state["rigs"], acting=True)
            out[who] = {"lottie": lottie, "missing": missing}
            out["duration"] = perf.duration if at is None else (start + motion.frames) / motion.fps
            for line in perf.lines:  # each line as its speaker acted it (the times are the same on both sides)
                if line["speaker"] == "bot":
                    timed[acted[line["line"]]] = line
                if line.get("wait"):  # (what this avatar did by itself while it waited)
                    idled.setdefault(acted[line["line"]], {})[who] = line["idle"]
    said = []
    for n, ((who, text, direct), label) in enumerate(zip(messages, labels)):
        line = timed.get(n, {}) if acted else {}
        if who is None:  # a wait: its times, and what each avatar did by itself ({who: [[s, idle preset]]})
            said.append({"who": None, "wait": direct["wait"], "text": "", "blocked": False, "label": None, "ruled": [],
                         "idle": idled.get(n, {}), **{k: line[k] for k in ("t0", "t1") if k in line}})
            continue
        if text is None:  # a direction: told with its times (no words to say: no "chars")
            said.append({"who": who, "direct": direct, "text": "", "blocked": False, "label": None, "ruled": [],
                         **{k: line[k] for k in ("t0", "t1") if k in line}})
            continue
        said.append({"who": who, "text": line.get("text", text.strip()), "blocked": bool(lines[n].get("blocked")),
                     "label": label, "ruled": acting.rule_gestures(text),  # (what the word rules would gesture)
                     **{k: line[k] for k in ("t0", "t1", "chars", "acted") if k in line}})
    cut = {"interrupted": {"at": at, "blend": acting.INTERRUPT_BLEND if blend is None else blend,
                           "from": start / acting.FPS}} if at is not None and acted else {}
    return {**out, **cut, **({"gains": gains} if gains else {}), "lines": said, "emotions": acting.LABELS,
            "cues": acting.CUE_TAGS,
            "gestures": gesture_names(), "marks": mark_names(), "acts": acting.ACT_LABELS, "minP": sure_from()}


# ---------------------------------------------------------------- motion types (special items)
def motion_types_info():
    return {"types": motion_types.TYPES, "default": motion_types.DEFAULT, "assigned": motion_types.load(),
            "suits": sorted(motion_types.suits()),  # (outfits whose arms stay put: catalog/fixes.json)
            "legFixed": motion_types.leg_fixed_items(Catalog())}  # (of too many points: the legs stay still)


def save_motion_type(item, body, catalog=None):
    """(status, payload) of PUT /api/motion-types/<item>: {"type"} -> catalog/motion_types.json."""
    catalog = catalog or Catalog()
    if not catalog.item(motion_types.SPITEM_SLOT, item):
        return HTTPStatus.NOT_FOUND, {"error": f"{item} is not a special item"}
    t = body.get("type") if isinstance(body, dict) else None
    with motion_types_lock:
        config = {**motion_types.load(), item: t}
        errs = motion_types.errors(config, catalog)
        if errs:
            return HTTPStatus.BAD_REQUEST, {"error": "; ".join(errs)}
        motion_types.save(config)
    return HTTPStatus.OK, motion_types_info()


# The outfits' values (each top's fit, each bottom's hip width and leg ranges, the pieces replaced) are git files, written
# where they are by the studio from a checkout. The app's are in its bundle: it keeps what it saves in one file of its
# data folder, {file's stem: {item: value, null for back to the default}}, over the bundle's item by item, so an outfit
# never touched there follows the app's next version; 작업 내보내기 takes that file out
outfit_values_lock = threading.Lock()


def outfits_file():
    return app_paths.data_path("outfit_values.json")


def outfits_saved():
    """Whether this studio may save them: not in the app when it has no data folder (it would write in its bundle)."""
    return not APP_MODE or app_paths.in_app_data()


def json_object(path):
    """The JSON object in a file; {} when there is no file or it is not one."""
    try:
        got = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def outfit_values(path):
    """{item: value} of a git file of the outfits' values, with the app's own over it."""
    own = json_object(outfits_file()).get(path.stem) if app_paths.in_app_data() else None
    return {k: v for k, v in {**json_object(path), **(own if isinstance(own, dict) else {})}.items() if v is not None}


def write_outfit(path, saved, item):
    """`saved`, all of a file's values, with `item`'s just changed: written whole in git's file, or that item's alone in the
    app's own (none there once it is as the bundle's)."""
    if not app_paths.in_app_data():
        return write_json(path, dict(sorted(saved.items())))
    with outfit_values_lock:
        file, base = outfits_file(), json_object(path)
        own = json_object(file)
        mine = own.pop(path.stem, None)
        mine = mine if isinstance(mine, dict) else {}
        if saved.get(item) == base.get(item):
            mine.pop(item, None)
        else:
            mine[item] = saved.get(item)
        if mine:
            own[path.stem] = dict(sorted(mine.items()))
        if own:
            file.parent.mkdir(parents=True, exist_ok=True)
            write_json(file, own)
        else:
            file.unlink(missing_ok=True)


HIP_WIDTHS = ROOT / "tools" / "pose_rig_lab" / "hip_widths.json"  # (written by write_outfit, as the three below)
HIP_MODES = ("now", "match", "half", "orig")  # (none written: the page's default, half)
HIP_ITEM = re.compile(r"bottom/[A-Za-z0-9_]{1,40}")
hip_widths_lock = threading.Lock()


def hip_widths():
    """GET /api/rig-test/hips: {bottom: mode} as saved ({} when there is no file or it is not one)."""
    return {k: v for k, v in outfit_values(HIP_WIDTHS).items() if HIP_ITEM.fullmatch(k) and v in HIP_MODES}


def save_hip_width(body):
    """PUT /api/rig-test/hips {"item", "mode"}: a bottom's 엉덩이 폭 ("" takes it out: the default) -> all of them."""
    item, mode = (body.get("item"), body.get("mode")) if isinstance(body, dict) else (None, None)
    if not isinstance(item, str) or not HIP_ITEM.fullmatch(item):
        raise ValueError('item: "bottom/<아이템>"')
    if mode not in ("", *HIP_MODES):
        raise ValueError('mode: "", "now", "match", "half", "orig" 중 하나')
    with hip_widths_lock:
        saved = hip_widths()
        if mode:
            saved[item] = mode
        else:
            saved.pop(item, None)
        write_outfit(HIP_WIDTHS, saved, item)
    return saved


# the 리깅 테스트's 의상 조정 of each top: its length (normal: a long one to most tops' hem; tuck: into the bottom's waist) and
# its hem's width (bottom: as wide as the bottom), as the page saves them (the top's own, as the hips are the bottom's)
TOP_FITS = ROOT / "tools" / "pose_rig_lab" / "top_fits.json"
TOP_FIT_MODES = {"length": ("normal", "tuck"), "width": ("drawn", "bottom"), "skirt": ("out",)}  # ("" or none: length as drawn, width fitted by itself; not written)
TOP_ITEM = re.compile(r"top/[A-Za-z0-9_]{1,40}")
top_fits_lock = threading.Lock()


def top_fits():
    """GET /api/rig-test/top-fits: {top: {"length", "width", "skirt"}} as saved ({} when there is no file or it is not one)."""
    out = {}
    for item, fit in outfit_values(TOP_FITS).items():
        one = {k: fit[k] for k, modes in TOP_FIT_MODES.items() if isinstance(fit, dict) and fit.get(k) in modes}
        if TOP_ITEM.fullmatch(item) and one:
            out[item] = one
    return out


def clean_top_fit(fit):
    """A top's fit, checked, without what is as drawn. ValueError with the reason."""
    if not isinstance(fit, dict) or any(k not in TOP_FIT_MODES or v not in ("", *TOP_FIT_MODES[k]) for k, v in fit.items()):
        raise ValueError('fit: {"length": "" | "normal" | "tuck", "width": "" | "drawn" | "bottom", "skirt": "" | "out"}')
    return {k: fit[k] for k in TOP_FIT_MODES if fit.get(k)}


def save_top_fit(body):
    """PUT /api/rig-test/top-fits {"item", "fit"}: a top's own fit (none: back to as drawn) -> all of them."""
    item, fit = (body.get("item"), body.get("fit")) if isinstance(body, dict) else (None, None)
    if not isinstance(item, str) or not TOP_ITEM.fullmatch(item):
        raise ValueError('item: "top/<아이템>"')
    one = clean_top_fit({} if fit is None else fit)
    with top_fits_lock:
        saved = top_fits()
        if one:
            saved[item] = one
        else:
            saved.pop(item, None)
        write_outfit(TOP_FITS, saved, item)
    return saved


# the 리깅 테스트's 관절 허용 범위: each v2 joint's range, degrees turned from the rest pose (기본 대기), as the page saves it (② 공통 규칙). Read by
# the page only, for now: the v2 port to the pipeline and the engine will read this file (docs/parts-v2.md)
JOINT_RULES_V2 = ROOT / "tools" / "pose_rig_lab" / "joint_rules_v2.json"  # (every outfit's: the app only reads it)
RULE_BONES_V2 = ("torso", "head", "upperL", "foreL", "upperR", "foreR", "thighL", "calfL", "thighR", "calfR")
joint_rules_v2_lock = threading.Lock()


def clean_joint_rules_v2(rules):
    """{bone: [lo, hi]} of the v2 joints, degrees from the rest pose, checked (-180 ≤ lo ≤ hi ≤ 180, rounded to 0.5);
    None or {} for none. ValueError with the reason."""
    if rules is None or rules == {}:
        return None
    if not isinstance(rules, dict):
        raise ValueError("rules: {뼈: [최소, 최대]}")
    out = {}
    for bone, r in rules.items():
        if bone not in RULE_BONES_V2:
            raise ValueError(f"모르는 관절: {str(bone)[:40]}")
        if not (isinstance(r, list) and len(r) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in r)):
            raise ValueError(f"{bone}: [최소, 최대] 숫자 둘")
        lo, hi = (round(float(v) * 2) / 2 for v in r)
        if not -180 <= lo <= hi <= 180:
            raise ValueError(f"{bone}: -180 ≤ 최소 ≤ 최대 ≤ 180")
        out[bone] = [lo, hi]
    return {b: out[b] for b in RULE_BONES_V2 if b in out}


def joint_rules_v2():
    """GET /api/rig-test/rules: {bone: [lo, hi]} as saved, or None (no file, or not one)."""
    try:
        return clean_joint_rules_v2(json.loads(JOINT_RULES_V2.read_text()))
    except (OSError, ValueError):
        return None


def save_joint_rules_v2(body):
    """PUT /api/rig-test/rules {"rules"}: written (none: the file taken away) -> the rules now."""
    if not isinstance(body, dict) or "rules" not in body:
        raise ValueError("rules: {뼈: [최소, 최대]} 또는 null")
    rules = clean_joint_rules_v2(body["rules"])
    with joint_rules_v2_lock:
        if rules is None:
            JOINT_RULES_V2.unlink(missing_ok=True)
        else:
            tmp = JOINT_RULES_V2.with_suffix(".tmp")
            tmp.write_text(json.dumps(rules, ensure_ascii=False, indent=1) + "\n")
            tmp.replace(JOINT_RULES_V2)
    return rules


# the 리깅 테스트's 다리 허용 범위 of each skirt (의상 조정): its legs' ranges, degrees from the rest pose, as the page saves them;
# a skirt without its own takes the page's default (SKIRT_RULES)
ITEM_RULES_V2 = ROOT / "tools" / "pose_rig_lab" / "item_rules.json"
ITEM_RULE_BONES_V2 = ("thighL", "calfL", "thighR", "calfR")
item_rules_v2_lock = threading.Lock()


def item_rules_v2():
    """GET /api/rig-test/item-rules: {"bottom/<id>": {bone: [lo, hi]}} as saved ({} when there is no file or it is not one)."""
    out = {}
    for item, rules in outfit_values(ITEM_RULES_V2).items():
        try:
            one = clean_joint_rules_v2(rules)
        except ValueError:
            continue
        if HIP_ITEM.fullmatch(item) and one and set(one) <= set(ITEM_RULE_BONES_V2):
            out[item] = one
    return out


def clean_item_rules_v2(rules):
    """A bottom's leg ranges, checked (None for none). ValueError with the reason."""
    one = clean_joint_rules_v2(rules)
    if one and not set(one) <= set(ITEM_RULE_BONES_V2):
        raise ValueError("다리 관절만: " + ", ".join(ITEM_RULE_BONES_V2))
    return one


def save_item_rules_v2(body):
    """PUT /api/rig-test/item-rules {"item", "rules"}: a bottom's own leg ranges (null or {}: back to the default) -> all."""
    item, rules = (body.get("item"), body.get("rules")) if isinstance(body, dict) else (None, None)
    if not isinstance(item, str) or not HIP_ITEM.fullmatch(item):
        raise ValueError('item: "bottom/<아이템>"')
    one = clean_item_rules_v2(rules)
    with item_rules_v2_lock:
        saved = item_rules_v2()
        if one:
            saved[item] = one
        else:
            saved.pop(item, None)
        write_outfit(ITEM_RULES_V2, saved, item)
    return saved


# 반영 (the 리깅 tab): what is to be made again after a save. The engine's references note each source's hash (sources.json:
# every module and data file they were made from); the 리깅 테스트's page holds each saved file's text as it was built
ENGINE_SOURCES = ROOT / "engine" / "fixtures" / "out" / "sources.json"
RIG_TEST_PAGE = ROOT / "catalog" / "rig_test" / "index.html"
RIG_TEST_BUILD = ROOT / "tools" / "pose_rig_lab" / "build.py"
rig_test_build_lock = threading.Lock()


def reflect_info():
    """GET /api/rig/reflect: the engine's references' sources changed since they were made, and the 리깅 테스트's saved
    files its page has not got (each as build.py puts it in: the file's text, or its stand-in when there is none)."""
    import hashlib
    engine = {"checked": ENGINE_SOURCES.exists(), "changed": []}
    if engine["checked"]:
        try:
            files = json.loads(ENGINE_SOURCES.read_text()).get("files", {})
        except (OSError, ValueError):
            files, engine["checked"] = {}, False
        for name, noted in files.items():
            path = ROOT / name
            try:
                now = hashlib.sha1(path.read_bytes()).hexdigest()
            except OSError:
                now = None
            if now != noted:
                engine["changed"].append(name)
    try:
        page = RIG_TEST_PAGE.read_text()
    except OSError:
        page = ""
    stale = []
    for path, var, none in ((HIP_WIDTHS, "HIP_WIDTHS", None), (PART_OVERRIDES, "PART_OVERRIDES", "{}"),
                            (JOINT_RULES_V2, "JOINT_RULES_V2", "null"), (ITEM_RULES_V2, "ITEM_RULES", None),
                            (TOP_FITS, "TOP_FITS", None)):
        text = path.read_text() if path.exists() else none
        if text is not None and f"const {var} = {text}" not in page:
            stale.append(str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name)
    return {"engine": engine, "rigTest": {"stale": stale}}


def build_rig_test():
    """POST /api/rig-test/build: the 리깅 테스트's page made again with the files saved (a few seconds) -> reflect's rigTest."""
    with rig_test_build_lock:
        done = subprocess.run([sys.executable, str(RIG_TEST_BUILD), "--page-only"], cwd=ROOT, capture_output=True,
                              text=True, timeout=600)
    if done.returncode:
        raise RuntimeError("페이지를 만들지 못했습니다: " + (done.stderr.strip().splitlines() or ["?"])[-1][:300])
    return reflect_info()["rigTest"]


PART_OVERRIDES = ROOT / "tools" / "pose_rig_lab" / "part_overrides.json"
PART_ITEM = re.compile(r"(?:top|bottom|setup|base)/[A-Za-z0-9_]{1,40}(?:#(?:half|orig))?")  # (#: a bottom's pieces in that hip width)
PART_D = re.compile(r"[MmLlHhVvCcSsQqTtAaZz0-9eE.,+\- \n]{1,400000}")
PART_COLOR = re.compile(r"#[0-9A-Fa-f]{3,8}")
PART_SLOT = re.compile(r"[a-z]{1,20}")
PART_HASH = re.compile(r"[0-9a-f]{8}")
PART_BODY = 4_000_000  # (a piece replaced by an SVG of many faces: more than MAX_BODY)
PART_HISTORY = app_paths.data_path("build", "part_history.json")  # each item's pieces before each of its last saves (this Mac's; git has the rest)
PART_HISTORY_KEEP = 20
part_overrides_lock = threading.Lock()


def part_overrides():
    """GET /api/rig-test/parts: {item: {index: {"from", "paths"}}} as saved ({} when there is no file or it is not one)."""
    out = {}
    for item, pieces in outfit_values(PART_OVERRIDES).items():
        if not (isinstance(item, str) and PART_ITEM.fullmatch(item) and isinstance(pieces, dict)):
            continue
        for i, o in pieces.items():
            try:
                out.setdefault(item, {})[str(int(i))] = clean_part_override(o)
            except (ValueError, TypeError):
                continue
    return out


def clean_part_override(o):
    """A replaced piece as the page sends it, checked: {"from": its hash as converted, "paths": [{"d", "fill"?,
    "fill-opacity"?, "data-color"?}]} (at most 50 paths; [] takes the piece out). ValueError with the reason."""
    if not isinstance(o, dict) or not isinstance(o.get("from"), str) or not PART_HASH.fullmatch(o["from"]):
        raise ValueError("override: {from: 변환한 조각의 해시(16진 8자리), paths: [...]}")
    paths = o.get("paths")
    if not isinstance(paths, list) or len(paths) > 50:
        raise ValueError("paths: 면 50개까지의 목록")
    out = []
    for q in paths:
        if not isinstance(q, dict) or set(q) - {"d", "fill", "fill-opacity", "data-color"}:
            raise ValueError("path: d, fill, fill-opacity, data-color만")
        if not isinstance(q.get("d"), str) or not PART_D.fullmatch(q["d"]):
            raise ValueError("d: SVG 경로 글자만")
        if "fill" in q and not (isinstance(q["fill"], str) and PART_COLOR.fullmatch(q["fill"])):
            raise ValueError("fill: #RRGGBB")
        if "data-color" in q and not (isinstance(q["data-color"], str) and PART_SLOT.fullmatch(q["data-color"])):
            raise ValueError("data-color: 슬롯 이름")
        if "fill-opacity" in q:
            try:
                ok = 0 <= float(q["fill-opacity"]) <= 1
            except (TypeError, ValueError):
                ok = False
            if not ok:
                raise ValueError("fill-opacity: 0~1")
            q = {**q, "fill-opacity": str(q["fill-opacity"])}
        out.append(dict(q))
    return {"from": o["from"], "paths": out}


def save_draft_parts(body):
    """POST /api/outfit-drafts/parts {"key", "v", "item", "pieces": {index: override}}: a 시안's changed pieces, checked as the
    catalog's outfits' are and kept with it (outfit_drafts.set_parts) -> all of them."""
    body = body if isinstance(body, dict) else {}
    pieces = body.get("pieces")
    if not isinstance(pieces, dict) or not all(re.fullmatch(r"\d{1,3}", i) for i in pieces):
        raise ValueError("pieces: {조각 번호: override}")
    return outfit_drafts.set_parts(body.get("key"), body.get("v"), body.get("item"),
                                   {str(int(i)): clean_part_override(o) for i, o in pieces.items()})


def part_history(item=None):
    """GET /api/rig-test/part-history?item=<item>: [{"at", "pieces"}], newest first: its replaced pieces before each save."""
    try:
        past = json.loads(PART_HISTORY.read_text())
    except (OSError, ValueError):
        past = {}
    past = past if isinstance(past, dict) else {}
    return past if item is None else past.get(item, [])


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    tmp.replace(path)


def part_index(i):
    if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < 500:
        raise ValueError("index: 조각 번호(0~499)")
    return str(i)


def clean_part_pieces(pieces):
    """An item's replaced pieces, {index: override}, checked. ValueError with the reason."""
    if not isinstance(pieces, dict):
        raise ValueError("pieces: {조각 번호: override}")
    return {part_index(int(i)): clean_part_override(o) for i, o in pieces.items()}


def save_part_override(body):
    """PUT /api/rig-test/parts {"item", "index", "override"}: a piece of a converted v2 outfit replaced (override null
    takes it back to as converted), or {"item", "pieces": {index: override}}: all its replaced pieces at once ({}: the
    outfit as converted) -> all of them. What they were before is kept (part_history)."""
    item = body.get("item") if isinstance(body, dict) else None
    if not isinstance(item, str) or not PART_ITEM.fullmatch(item):
        raise ValueError('item: "top/<아이템>" 같은 v2 옷')
    if "pieces" in body:
        change = clean_part_pieces(body["pieces"])
    else:
        index, override = part_index(body.get("index")), body.get("override")
        override = None if override is None else clean_part_override(override)
    with part_overrides_lock:
        saved = part_overrides()
        before = saved.get(item, {})
        after = change if "pieces" in body else {k: o for k, o in {**before, index: override}.items() if o}
        if after == before:
            return saved
        past = part_history()
        past[item] = [{"at": int(time.time()), "pieces": before}, *past.get(item, [])][:PART_HISTORY_KEEP]
        PART_HISTORY.parent.mkdir(parents=True, exist_ok=True)
        write_json(PART_HISTORY, past)
        saved[item] = dict(sorted(after.items(), key=lambda kv: int(kv[0])))
        if not after:
            del saved[item]
        write_outfit(PART_OVERRIDES, saved, item)
    return saved


def clean_hip_width(mode):
    if mode not in HIP_MODES:
        raise ValueError("엉덩이 폭이 아닙니다")
    return mode


# the kinds of the outfits' values as a work zip has them (by their files' stems): its name, the items it is of, all of it
# read, one item's checked, one item's saved (None: back to the default)
OUTFIT_KINDS = {
    "top_fits": ("상의 맞춤", TOP_ITEM, top_fits, clean_top_fit, lambda item, v: save_top_fit({"item": item, "fit": v})),
    "hip_widths": ("엉덩이 폭", HIP_ITEM, hip_widths, clean_hip_width, lambda item, v: save_hip_width({"item": item, "mode": v or ""})),
    "item_rules": ("다리 허용 범위", HIP_ITEM, item_rules_v2, clean_item_rules_v2, lambda item, v: save_item_rules_v2({"item": item, "rules": v})),
    "part_overrides": ("조각 수정", PART_ITEM, part_overrides, clean_part_pieces, lambda item, v: save_part_override({"item": item, "pieces": v or {}})),
}


def outfit_entries(got):
    """A work zip's outfits' values ({kind: {item: value}}) against this studio's: work_import_plan's entries."""
    entries = []
    there = {key.split("/")[1] for key in json.loads(outfit_drafts.V2_LIST.read_text())}
    for kind, items in got.items():
        if kind not in OUTFIT_KINDS or not isinstance(items, dict):
            entries.append(work_entry("outfit", f"outfit/{kind[:40]}", kind[:40], "skip", "이 스튜디오가 모르는 항목입니다"))
            continue
        label, of, read, clean, _ = OUTFIT_KINDS[kind]
        here = read()
        for item, value in items.items():
            key = f"outfit/{kind}/{item[:80]}"
            if not of.fullmatch(item) or not (item.startswith("base/") or item.split("/")[1].split("#")[0] in there):
                entries.append(work_entry("outfit", key, item[:80], "skip", "파츠 v2에 없는 옷입니다"))
                continue
            name = f"{item.split('/')[1]} · {label}" + (" (기본값으로)" if value is None else "")
            try:
                value = None if value is None else clean(value)
            except (ValueError, TypeError) as e:
                entries.append(work_entry("outfit", key, name, "skip", f"값을 읽을 수 없습니다: {str(e)[:120]}"))
                continue
            mine = here.get(item)
            entries.append(work_entry("outfit", key, name, "same" if (value or None) == mine else "new" if mine is None else "differs"))
    return entries


V2_FEET = ROOT / "tools" / "pose_rig_lab"  # shoes_v2/ and socks_v2/: the shoes and socks from the front
V2_ADDED = ROOT / "tools" / "pose_rig_lab" / "v2_added.json"  # the items made parts v2 besides build.py's own list
V2_MADE = app_paths.data_path("build", "rig_test_parts_v2.json")  # the outfits converted, as build.py last did
adopt_lock = threading.Lock()


def piece_hash(d):
    """A piece's path data as the page's pieceHash names it (FNV-1a over its characters)."""
    h = 0x811c9dc5
    for c in d:
        h = ((h ^ ord(c)) * 0x01000193) & 0xffffffff
    return f"{h:08x}"


def adopt_draft(body):
    """POST /api/outfit-drafts/adopt {"key"}: a 시안 확정 whose drawing the catalog now has put in as that item: an item with
    no parts v2 yet gets the draft's pieces (the ones checked; no other outfit is converted again) and is kept in V2_ADDED;
    the designer's changes to its pieces go to PART_OVERRIDES; the page made again -> {"item"}. Nothing is written when the
    item's own pieces differ or it has changes of its own."""
    key = body.get("key") if isinstance(body, dict) else None
    with adopt_lock:
        item, items, parts = outfit_drafts.adoptable(key)
        if item.startswith(("shoes/", "socks/")):  # (one drawing: the page reads it from its folder)
            slot, name = item.split("/")
            to = V2_FEET / f"{slot}_v2" / f"{name}.svg"
            if to.exists() and to.read_text() != items[0]["svg"]:
                raise ValueError(f"{item}에 이미 v2 그림이 있어 덮어쓰지 않았습니다. 개발자에게 알려 주세요")
            to.write_text(items[0]["svg"])
            build_rig_test()
            outfit_drafts.adopted(key, item)
            return {"item": item}
        try:
            made = json.loads(V2_MADE.read_text())
        except (OSError, ValueError):
            raise ValueError("이 맥에 v2 조각을 만든 결과가 없습니다. 개발자가 tools/pose_rig_lab/build.py를 한 번 실행해야 합니다") from None
        there, saved = {i["id"]: i for i in made}, part_overrides()
        new = item not in there
        for k, pieces in parts.items():
            if saved.get(k, pieces) != pieces:
                raise ValueError(f"{item}에 이미 저장한 조각 수정이 있어 덮어쓰지 않았습니다. 개발자에게 알려 주세요")
            now = [] if new else there.get(k, {}).get("pieces", [])
            if not new and any(int(i) >= len(now) or piece_hash(now[int(i)]["d"]) != p["from"] for i, p in pieces.items()):
                raise ValueError(f"{item}의 v2 조각이 시안과 달라 고친 조각을 옮기지 못했습니다. 개발자에게 알려 주세요")
        added = json.loads(V2_ADDED.read_text()) if V2_ADDED.exists() else []
        if new and item not in added:
            write_json(V2_ADDED, sorted([*added, item]))
        if new:
            tmp = V2_MADE.with_suffix(".tmp")
            tmp.write_text(json.dumps(made + items, ensure_ascii=False))  # (on one line, as parts_v2.py's: it goes in the page)
            tmp.replace(V2_MADE)
        for k, pieces in parts.items():
            save_part_override({"item": k, "pieces": pieces})
        build_rig_test()
        outfit_drafts.adopted(key, item)
    return {"item": item}


ADJUST_TEXT = {"length": {"normal": "길이: 보통 상의 길이로 줄임", "tuck": "길이: 하의 허리까지"},
               "width": {"drawn": "밑단 폭: 그린 그대로", "bottom": "밑단 폭: 하의 폭에 맞춤"}, "skirt": {"out": "치마와 입을 때: 밖으로"}}
HIP_TEXT = {"now": "지금", "match": "상의 밑단과 맞춤", "orig": "원본 폭"}  # (half: the default, no adjustment)


def adjusted():
    """GET /api/rig-test/adjusted: {item: {"fit": [what 의상 조정 set for it, in words], "pieces": how many replaced}}, the
    outfits as they are by default left out (편집's list and the 리깅 테스트's pickers say so)."""
    out = {}

    def at(item):
        return out.setdefault(item, {"fit": [], "pieces": 0})
    for item, fit in top_fits().items():
        at(item)["fit"] += [ADJUST_TEXT[k][v] for k, v in fit.items()]
    for item, mode in hip_widths().items():
        if mode in HIP_TEXT:
            at(item)["fit"].append("엉덩이 폭: " + HIP_TEXT[mode])
    for item in item_rules_v2():
        at(item)["fit"].append("다리 허용 범위")
    for item, pieces in part_overrides().items():
        at(item.split("#")[0])["pieces"] += len(pieces)
    return out


def pipeline_mtime():
    """Max mtime of pipeline/*.py: changes whenever a rig or motion edit is saved."""
    return max((p.stat().st_mtime for p in PIPELINE_DIR.glob("*.py")), default=0.0)


def hair_settings_mtime():
    """The time the version folder's hair_motion.json was written (0 when there is none): the 헤어 tab's saves."""
    try:
        return hair_motion.HAIR_MOTION.stat().st_mtime_ns
    except OSError:
        return 0


def accessory_parts_mtime():
    """The time the version folder's accessory_parts.json was written (0 when there is none): the 악세사리 · 바디템 tabs' saves and
    「삭제」 (the manifest's "accessories": the lists' badges, 생성 or 수정)."""
    try:
        return accessories.ACCESSORY_PARTS.stat().st_mtime_ns
    except OSError:
        return 0


def get_store_info(run=subprocess.run, mtime_fn=pipeline_mtime):
    """catalog_rig.store_info(), from a fresh subprocess (pipeline/catalog_rig.py --store-info),
    so edits to the rig or the motions apply without restarting the server. Cached until a
    pipeline file's mtime changes, a motion made in the studio is saved, replaced or deleted (the user_motions
    folder's time), a hair's settings are saved (its fragments are made from them: catalog_rig.wanted_hash) or an
    item's (accessory_parts.json: the manifest's "accessories"), so a repeated /api/manifest does not re-run the
    pipeline."""
    mtime = (mtime_fn(), user_motions.dir_mtime(), hair_settings_mtime(), accessory_parts_mtime())
    with store_info_lock:
        if _store_info_cache["data"] is not None and _store_info_cache["mtime"] == mtime:
            return _store_info_cache["data"]
    proc = run([sys.executable, str(ROOT / "pipeline" / "catalog_rig.py"), "--store-info"],
               cwd=str(ROOT), capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or "").strip()
        raise RuntimeError(err.splitlines()[-1] if err else f"exit {proc.returncode}")
    data = json.loads(proc.stdout)
    with store_info_lock:
        _store_info_cache["mtime"] = mtime
        _store_info_cache["data"] = data
    return data


def new_job(items, motions, force, label, action="generate", check=None, inputs=None):
    """A job queued. inputs: what a create job needs that the job never shows (create_inputs: the request whole, the
    images, the draft to go on from)."""
    job = {"id": uuid.uuid4().hex[:12], "label": label, "action": action, "state": "queued", "created": time.time(),
           "items": [list(i) for i in items], "motions": motions, "force": force,
           "done": 0, "total": 0, "message": "대기 중", "log": [], "failures": []}
    if check is not None:  # a check (pipeline/checks.py): its request, and its "result" when done
        job["check"] = check
    if inputs is not None:
        create_inputs[job["id"]] = inputs
    with lock:
        jobs[job["id"]] = job
        job_order.append(job["id"])
        while len(job_order) > 50:
            jobs.pop(job_order.pop(0), None)
    (create_work if action in CREATE_ACTIONS else work).put(job["id"])
    return job


def create_going():
    """The create or plan job queued or running, or None (one at a time: POST /api/motion-create and
    /api/motion-plan answer 409 meanwhile)."""
    with lock:
        return next((j for j in jobs.values() if j["action"] in CREATE_ACTIONS and j["state"] in ("queued", "running")),
                    None)


def create_worker():
    """The worker of the create jobs (create_work), beside the one of every other job."""
    worker(create_work)


def worker(source=None):
    source = work if source is None else source
    while True:
        job_id = source.get()
        job = jobs.get(job_id)
        if not job:
            create_inputs.pop(job_id, None)  # (dropped from the list before it ran)
            continue
        job.update(state="running", started=time.time(), message="시작")
        action = {"delete": "삭제", "create": "모션 만들기", "plan": "모션 연출안",
                  "itemplan": "아이템 연출안", "partcheck": "조각 검사", "motionv2": "v2 모션 만들기", "catalog": "카탈로그 불러오기",
                  "release": "Lottie 릴리즈", "outfitdraft": "시안 점검"}.get(job["action"], "생성")
        print(f"[job {job_id}] {action} 시작: {job['label']} ({len(job['items'])}개 아이템)", flush=True)

        def progress(done, total, message):
            job.update(done=done, total=total, message=message)
            job["log"] = (job["log"] + [message])[-LOG_LINES:]
            print(f"[job {job_id}] {done}/{total} {message}", flush=True)

        try:
            if job["action"] == "create":
                job["result"] = run_create(job, progress)
                job.update(state="done", finished=time.time(), message="시안 완료")
                print(f"[job {job_id}] 모션 만들기 완료 ({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "partcheck":
                job["result"] = run_part_check(job, progress)
                job.update(state="done", finished=time.time(), message="검사 완료")
                print(f"[job {job_id}] 조각 검사 완료 ({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "outfitdraft":
                outfit_drafts.make(**create_inputs.pop(job_id), progress=progress)
                job.update(state="done", finished=time.time(), message="점검 완료")
                print(f"[job {job_id}] 시안 점검 완료 ({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "motionv2":
                job["result"] = run_motion_v2(job, progress)
                job.update(state="done", finished=time.time(), message="시안 완료")
                print(f"[job {job_id}] v2 모션 만들기 완료 ({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "itemplan":
                job["result"] = run_item_plan(job, progress)
                job.update(state="done", finished=time.time(), message="연출안 완료")
                print(f"[job {job_id}] 아이템 연출안 완료 ({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "plan":
                job["result"] = run_plan(job, progress)
                job.update(state="done", finished=time.time(), message="연출안 완료")
                print(f"[job {job_id}] 모션 연출안 완료 ({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "catalog":
                job["result"] = run_catalog(job, progress)
                job.update(state="done", finished=time.time(), message="카탈로그 불러오기 완료")
                print(f"[job {job_id}] 카탈로그 불러오기 완료: {job['result']['name']} "
                      f"({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "checkall":
                job["result"] = run_check_all(job, progress)
                job.update(state="done", finished=time.time(), message="전체 점검 완료")
                print(f"[job {job_id}] 전체 점검 완료 ({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "package":
                job["result"] = run_package(job, progress)
                job.update(state="done", finished=time.time(), fraction=1, message="패키지 완료")
                print(f"[job {job_id}] 패키지 완료 ({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "data":
                job["result"] = run_data_export(job, progress)
                left = len(job["result"]["leftOut"]) + len(job["result"]["notRigged"])
                job.update(state="done", finished=time.time(), message="완료" if not left else f"완료 (빠진 것 {left}개)")
                print(f"[job {job_id}] 데이터 내보내기 완료: 빠진 것 {left}개 ({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "release":
                job["result"] = run_release(job, progress)
                failed = {(f["slot"], f["item"]) for f in job["result"]["summary"]["failed"]}
                job.update(state="done", finished=time.time(),
                           message="완료" if not failed else f"완료 (생성 못 한 아이템 {len(failed)}개)")
                print(f"[job {job_id}] Lottie 릴리즈 완료: 생성 못 한 아이템 {len(failed)}개 "
                      f"({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "check":
                job["result"] = run_check(job, progress)
                n = len(job["result"].get("issues", []))
                job.update(state="done", finished=time.time(), message=f"점검 완료 (문제 {n}개)" if n else "점검 완료 (문제 없음)")
                print(f"[job {job_id}] 점검 완료: 문제 {n}개 ({time.time() - job['started']:.1f}s)", flush=True)
                continue
            if job["action"] == "delete":
                removed = catalog_rig.delete([tuple(i) for i in job["items"]], job["motions"], progress)
                job.update(state="done", finished=time.time(), message=f"삭제 완료 (파일 {removed}개)")
                print(f"[job {job_id}] 삭제 완료: 파일 {removed}개 "
                      f"({time.time() - job['started']:.1f}s)", flush=True)
                continue
            failures = run_generate(job, progress)
            job["failures"] = failures
            job.update(state="done", finished=time.time(),
                       message="완료" if not failures else f"완료 (실패 {len(failures)}개)")
            print(f"[job {job_id}] 완료: 실패 {len(failures)}개 "
                  f"({time.time() - job['started']:.1f}s)", flush=True)
        except JobFailed as e:  # (a reason the page shows as it is: no traceback)
            job.update(state="failed", finished=time.time(), message=f"실패: {e}")
            job["log"].append(str(e))
            print(f"[job {job_id}] 실패: {e}", flush=True)
        except Exception as e:  # noqa: BLE001 - report to the page
            job.update(state="failed", finished=time.time(), message=f"실패: {e}")
            job["log"].append(traceback.format_exc(limit=5))
            print(f"[job {job_id}] 실패: {e}", flush=True)
            traceback.print_exc()
        finally:  # how long it waited behind other jobs, how long it ran, and (a generation) its steps
            ran = job.get("finished", time.time()) - job["started"]
            timing(f"job:{job['action']}", ran * 1000, label=job["label"], state=job["state"],
                   waited=round(job["started"] - job["created"], 2), items=len(job["items"]),
                   motions=len(job["motions"]) if job["motions"] else "all", **job.get("timing", {}))


def run_check(job, progress):
    """pipeline/checks.py in a fresh process (the code on disk, as run_generate): the result it prints last."""
    check = job["check"]
    what = check["selection"] if check["kind"] == "motions" else \
        {"selection": check["selection"], "script": check["script"]}
    cmd = [sys.executable, str(ROOT / "pipeline" / "checks.py"), check["kind"], json.dumps(what, ensure_ascii=False),
           "--progress-json"]
    if check.get("motions"):
        cmd += ["--motions", *check["motions"]]
    proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    result = None
    for line in proc.stdout:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "result" in msg:
            result = msg["result"]
        else:
            progress(msg["done"], msg["total"], msg["message"])
    err = proc.stderr.read()
    if proc.wait() != 0 or result is None:
        raise RuntimeError(err.strip().splitlines()[-1] if err.strip() else f"exit {proc.returncode}")
    return result


def run_check_all(job, progress):
    """tools/check_all.py in a fresh process: the run it made (its summary is in check_all.RUNS)."""
    request = job["check"]
    cmd = [sys.executable, str(ROOT / "tools" / "check_all.py"), "--progress-json", "--groups", *request["groups"]]
    if request.get("quick"):
        cmd.append("--quick")
    if request.get("items"):
        cmd += ["--items", *request["items"]]
    proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    result = None
    for line in proc.stdout:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "result" in msg:
            result = msg["result"]
        else:
            job["run"] = msg.get("run")
            # the whole run's share done: the groups done, and how far into the one going (the bar moves item by item)
            job["fraction"] = (msg["done"] + msg.get("part", 0)) / msg["total"] if msg["total"] else 0
            progress(msg["done"], msg["total"], msg["message"])
    err = proc.stderr.read()
    if proc.wait() != 0 or result is None:
        raise RuntimeError(err.strip().splitlines()[-1] if err.strip() else f"exit {proc.returncode}")
    return result


def clean_package(body):
    """(package request, label) of a POST /api/engine-package body; ValueError when it is not one."""
    body = body if isinstance(body, dict) else {}
    platforms, model = body.get("platforms"), bool(body.get("model"))
    model_file = bool(body.get("modelFile", model))  # (the model: with its file, unless the request says not)
    engine_package.steps(platforms, model, model_file)  # (raises: no platform, one unknown, the model without iOS)
    platforms = [p for p in engine_package.PLATFORMS if p in platforms]
    names = [engine_package.PLATFORMS[p] for p in platforms] + \
        (["연기 모델(파일 포함)" if model_file else "연기 모델"] if model else [])
    return {"platforms": platforms, "model": model, "modelFile": model_file}, "엔진 패키지: " + ", ".join(names)


def run_package(job, progress, popen=subprocess.Popen):
    """tools/engine_package.py in a fresh process: what it made (engine_package.info). Each line a build prints is
    a line of the job's log, with the step going ("step") and the whole package's share done ("fraction")."""
    request = job["check"]
    cmd = [sys.executable, str(ROOT / "tools" / "engine_package.py"), "--progress-json", "--platforms", *request["platforms"]]
    if request.get("model"):
        cmd += ["--model"] if request.get("modelFile") else ["--model", "--no-model-file"]
    proc = popen(cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    result = None
    for line in proc.stdout:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "result" in msg:
            result = msg["result"]
        else:
            job["step"] = msg.get("step") or ""
            job["fraction"] = (msg["done"] + msg.get("part", 0)) / msg["total"] if msg["total"] else 0
            progress(msg["done"], msg["total"], msg["message"])
    err = proc.stderr.read()
    if proc.wait() != 0 or result is None:
        raise RuntimeError(err.strip().splitlines()[-1] if err.strip() else f"exit {proc.returncode}")
    return result


def check_runs():
    """[{"id", "started", "finished", "quick", "groups", "running", "kept"}] of the runs and the kept ones
    (check_all.KEPT; "kept": {"name", "at"}, else None), newest first: one still going has the groups done so far
    ("running": a check-all job of this server is making it; else it was stopped)."""
    going = {j.get("run") for j in jobs.values() if j.get("action") == "checkall" and j["state"] in ("queued", "running")}
    paths = {}
    for folder in (check_all.KEPT, check_all.RUNS):  # (a run in both: read where it is being made)
        paths.update({p.parent.name: p for p in folder.glob("*/summary.json")})
    out = []
    for run_id in sorted(paths, reverse=True):
        try:
            data = json.loads(paths[run_id].read_text())
        except (OSError, ValueError):
            continue
        if data.get("items"):
            continue  # (one outfit's, by its 조각 수정's save: shown there)
        if isinstance(data.get("issues"), list):  # (counted as the run is shown: the same problems once)
            data["issues"] = check_all.mark(check_all.fold(data["issues"]), run_id)
            check_all.tally(data)
        row = {k: data.get(k) for k in ("id", "started", "finished", "quick", "groups")}
        row["running"] = not data.get("finished") and data.get("id") in going
        row["kept"] = check_all.kept_info(run_id)
        if data.get("finished") or row["running"] or data.get("groups"):
            out.append(row)
    return out


def check_run(run_id):
    """A run's summary (a kept one's too), the same problems folded into one (check_all.fold: a run of before they
    were), each issue marked against the checklist as it is now (check_all.mark: ignored, hidden before, fixed
    before; None: no such run), with "kept"."""
    if not SET_ID.fullmatch(run_id or ""):
        return None
    folder = check_all.run_dir(run_id)
    if not folder:
        return None
    data = json.loads((folder / "summary.json").read_text())
    data["issues"] = check_all.mark(check_all.fold(data["issues"]), run_id)
    check_all.tally(data)
    data["kept"] = check_all.kept_info(run_id)
    return data


def keep_run(run_id, body, keep=True):
    """PUT /api/check-runs/<id>/keep {"name"?}: the run copied to check_all.KEPT under that name (kept already:
    named again); DELETE: its copy removed. -> {"kept": {"name", "at"} | None}"""
    if not SET_ID.fullmatch(run_id or ""):
        raise ValueError("no such run")
    if not keep:
        check_all.unkeep(run_id)
        return {"kept": None}
    if any(r["id"] == run_id and r["running"] for r in check_runs()):
        raise ValueError("점검이 끝난 뒤에 보관할 수 있습니다")
    name = body.get("name") if isinstance(body, dict) else ""
    return {"kept": check_all.keep(run_id, name if isinstance(name, str) else "")}


check_ignores_lock = threading.Lock()


def set_ignored(body):
    """PUT /api/check-ignores {"id", "ignored", "note"?, "run"?}: an issue dismissed as no problem (or shown again)
    -> the ignores, with what it was (its case and message, from its run) and the run it was hidden in; the
    checklist (docs/check-checklist.md) written again."""
    if not isinstance(body, dict) or not isinstance(body.get("id"), str) or not 0 < len(body["id"]) <= 400:
        raise ValueError('{"id": issue id, "ignored": bool}')
    run_id = body.get("run") if isinstance(body.get("run"), str) and SET_ID.fullmatch(body["run"]) else None
    run = check_run(run_id) if run_id else None
    issue = next((i for i in (run or {}).get("issues", []) if i["id"] == body["id"]), None)
    with check_ignores_lock:
        ignores = check_all.load_ignores()
        if body.get("ignored", True):
            entry = {"note": str(body.get("note") or "")[:200], "at": int(time.time())}
            if issue:
                entry.update(run=run_id, case=check_all.case_of(issue), message=str(issue.get("message", ""))[:300])
                if issue.get("also"):  # (one folded: hidden on every target it was found on)
                    entry["cases"] = [check_all.case_of(m) for m in check_all.members(issue)]
            ignores[body["id"]] = entry
        else:
            ignores.pop(body["id"], None)
        check_all.save_ignores(ignores)
        check_all.write_checklist()
    return {"ignored": sorted(ignores)}


def approve_check(body):
    """PUT /api/check-base {"run", "id"?}: check_all.approve."""
    if not isinstance(body, dict) or not isinstance(body.get("run"), str) or not SET_ID.fullmatch(body["run"]) or \
            not isinstance(body.get("id"), (str, type(None))) or body.get("id") == "":
        raise ValueError('{"run": run id, "id"?: issue id}')
    with check_ignores_lock:
        return {"saved": check_all.approve(body["run"], body.get("id"))}


def clean_check(body):
    """(check request, label) of a POST /api/checks body; ValueError when it is not one."""
    kind = body.get("kind") if isinstance(body, dict) else None
    if kind not in ("motions", "acting"):
        raise ValueError('kind must be "motions" or "acting"')
    if kind == "acting":
        selection, script = clean_script(body)
        return {"kind": kind, "selection": selection, "script": script}, "액팅 점검"
    selection = body.get("selection")
    if not isinstance(selection, dict) or not all(isinstance(k, str) and (v is None or isinstance(v, str))
                                                  for k, v in selection.items()):
        raise ValueError("selection must be {slot: item id or null}")
    motions = body.get("motions")
    known = set(catalog_rig.load_manifest().get("motions", {}))
    if motions is not None and (not isinstance(motions, list) or not all(m in known for m in motions)):
        raise ValueError("motions: names of stored motions")
    return {"kind": kind, "selection": selection, "motions": motions}, f"모션 점검 · {str(body.get('label') or '')[:60]}"


def run_generate(job, progress):
    """Rig the job's items in a fresh Python process (pipeline/catalog_rig.py), so a
    job always runs the pipeline code on disk: edits to the rig or the motions apply
    without restarting the server. Progress comes back as JSON lines."""
    cmd = [sys.executable, str(ROOT / "pipeline" / "catalog_rig.py"), "--progress-json",
           "--items", *[f"{slot}/{item}" for slot, item in job["items"]]]
    if job["motions"]:
        cmd += ["--motions", *job["motions"]]
    if job["force"]:
        cmd.append("--force")
    failures = []
    started, last = time.time(), None
    # startup: till the process says what it will rig (Python, the pipeline, the manifest); rigged: the items
    # themselves (their own times are in the job's log); the rest of the run is after the last item
    steps = job["timing"] = {"startup": None, "rigged": 0.0, "rig_items": 0}
    proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for line in proc.stdout:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        now = time.time()
        if last is None:
            steps["startup"] = round(now - started, 2)
        else:
            steps["rigged"] = round(steps["rigged"] + now - last, 2)
            steps["rig_items"] += 1
        last = now
        progress(msg["done"], msg["total"], msg["message"])
        item, sep, error = msg["message"].partition(" failed: ")
        if sep:
            failures.append({"item": item, "error": error})
    err = proc.stderr.read()
    if proc.wait() not in (0, 1):  # 1: some items failed (listed above)
        raise RuntimeError(err.strip().splitlines()[-1] if err.strip() else f"exit {proc.returncode}")
    return failures


# ---------------------------------------------------------------- Lottie 릴리즈: the parts of every item, for the service
# (pipeline/lottie_release.py). POST /api/lottie-release/check answers on the spot; POST /api/lottie-release queues a job on
# the general queue (action "release"): the pieces of the motions made for the items released (run_generate: what is
# current is skipped), then the folder (build_release) in output/<YYYY-MM-DD_NN>/lottie-release. build_release refuses a
# folder that has a release.json already, so every release makes a dated folder of its own (export_folder), never one named.
RELEASE_DIR = "lottie-release"
RELEASE_MARK_NEW, RELEASE_MARK_REALIGN = "신규", "다시 맞춰야 함"  # (the catalog diff's words, catalog_diff_info)
release_lock = threading.Lock()  # a release asked for: checked against the one going and queued as one step


def clean_release(body):
    """The motion names of a POST /api/lottie-release(/check) body {"motions": [name, ...]}: one or more, each once, in the
    form of a motion's name (MOTION_NAME). ValueError, Korean, for anything else. That the studio has a motion of that name
    is lottie_release.check_motions' to say (it raises the same ValueError for one it has not)."""
    names = body.get("motions") if isinstance(body, dict) else None
    if not isinstance(names, list) or not names:
        raise ValueError('motions: 릴리즈할 모션 이름의 목록이어야 합니다. 예: {"motions": ["smile"]}')
    if not all(isinstance(name, str) and MOTION_NAME.fullmatch(name) for name in names):
        raise ValueError("motions: 모션 이름(영문 · 숫자 · _ · -, 64자까지)이어야 합니다")
    if len(set(names)) != len(names):
        raise ValueError("motions: 같은 모션이 두 번 있습니다")
    return names


def release_scope(catalog):
    """([(slot, item)] the pieces are made for, [(slot, item)] the folder lists or None for all of them): the items
    lottie_release.release_items says (the folder lists the ones it does not release too, as unsupported). The environment
    variable AVATAR_RELEASE_ITEMS is for the tests only (a release of every item takes minutes): "slot/item,slot/item", and
    then only those items are made and listed."""
    only = os.environ.get("AVATAR_RELEASE_ITEMS")
    if not only:
        return lottie_release.release_items(catalog), None
    listed = [tuple(part.strip().partition("/")[::2]) for part in only.split(",") if part.strip()]
    return [i for i in listed if lottie_release.item_supported(catalog, *i)[0]], listed


def release_to_generate(catalog, make, names):
    """How many of the items `make` (release_scope's: each counted once) have a piece to make for one of the motions
    `names`: the store has none of the motion for the item, or one made from an older motion, hair setting or tail sway
    (catalog_rig.is_current: the decision a generation skips what is current by, so this is what the release job would
    make). Read-only and quick. What cannot be told counts as to be made, never an error: a manifest that cannot be read,
    a store of an older format, a motion the manifest has no entry of."""
    items = list(dict.fromkeys(make))
    try:
        manifest = catalog_rig.load_manifest()
        shared = catalog_rig.shared_rigs(catalog)
    except (OSError, ValueError):
        return len(items)
    return sum(1 for slot, item in items
               if not all(catalog_rig.is_current(manifest, "/".join(catalog_rig.rig_source(shared, slot, item)), motion)
                          for motion in names))


def release_check(body):
    """POST /api/lottie-release/check {"motions": [name, ...]} -> {"ok": [name], "blocked": [{"motion", "reason"}],
    "unsupported": [{"motion", "reason"}], "items": how many items a release makes parts of, "unsupportedItems": how many
    it lists as not released, "toGenerate": how many of the items it makes parts of it has pieces to make for first
    (release_to_generate: for the person's confirmation, the minutes)}. The verdict is the motions' definitions' alone
    (lottie_release.check_motions): what a Mac has made does not change it, "toGenerate" alone tells."""
    names = clean_release(body)
    verdict = lottie_release.check_motions(names)
    catalog = Catalog()
    make, listed = release_scope(catalog)
    return {**verdict, "items": len(make),
            "unsupportedItems": len(lottie_release.unsupported_items(catalog)) if listed is None else len(listed) - len(make),
            "toGenerate": release_to_generate(catalog, make, names)}


def start_release(body):
    """POST /api/lottie-release {"motions": [name, ...]} -> (the job's summary, 202): a release job queued. ValueError (400),
    Korean, with a line for each motion that cannot be released: then nothing is started (no motion goes on alone). 409 while
    a release is queued or running (one at a time: both would make the same pieces)."""
    names = clean_release(body)
    refused = lottie_release.refusal(names, lottie_release.check_motions(names))
    if refused:
        raise ValueError(refused)
    with release_lock:  # (the check and the queuing as one: two at once never both go)
        with lock:
            going = any(j["action"] == "release" and j["state"] in ("queued", "running") for j in jobs.values())
        if going:
            return {"error": "이미 Lottie 릴리즈를 만들고 있습니다. 끝난 뒤에 다시 해 주세요."}, HTTPStatus.CONFLICT
        job = new_job([], names, False, f"Lottie 릴리즈: {len(names)}개 모션", "release")
    return summary(job), HTTPStatus.ACCEPTED


def release_marks():
    """{"slot/item": ["신규" | "다시 맞춰야 함"]} for build_release: the items the catalog version in use added, and the ones
    to look at again (catalog_diff_info: an item in both has both)."""
    diff = catalog_diff_info()
    marks = {}
    for key in diff["added"]:
        marks.setdefault(key, []).append(RELEASE_MARK_NEW)
    for key in diff["realign"]:
        marks.setdefault(key, []).append(RELEASE_MARK_REALIGN)
    return marks


def run_release(job, progress):
    """A release job: the pieces of the job's motions made for the items released (as a generate job's: what is current is
    skipped, one that cannot be made is in the job's "failures" and goes on), then the folder, in a new dated folder.
    -> {"path": "output/<YYYY-MM-DD_NN>/lottie-release", "folder": "output/<YYYY-MM-DD_NN>" (what POST /api/export/reveal
    opens), "folderName", "summary": build_release's}. The progress is 「생성 n/m」, then 「조립 n/m」. What stops the folder
    (build_release's ValueError, a ReleaseMismatch: the check and the pieces disagree) fails the job in its own words, and the
    folders made for it are not left empty."""
    catalog = Catalog()
    make, listed = release_scope(catalog)
    job["items"] = [list(item) for item in make]
    if make:
        made = dict(job, force=False)  # (a copy of its own: run_generate writes its "timing")
        job["failures"] = run_generate(made, lambda done, total, message: progress(done, total, f"생성 {done}/{total}"))
        job["timing"] = made["timing"]
    folder, began = None, time.time()
    try:
        folder = export_folder()  # (a new one each time: build_release refuses a folder that has its release.json)
        built = lottie_release.build_release(
            catalog, job["motions"], OUTPUT_DIR / folder / RELEASE_DIR, items=listed, marks=release_marks(),
            progress=lambda done, total, message: progress(done, total, f"조립 {done}/{total}"))
    except (ValueError, lottie_release.ReleaseMismatch) as e:
        if folder:
            release_dir = OUTPUT_DIR / folder / RELEASE_DIR
            for empty in (release_dir / "lottie", release_dir, release_dir.parent):
                try:
                    empty.rmdir()  # (only when empty)
                except OSError:
                    pass
        raise JobFailed(str(e)) from None
    job.setdefault("timing", {})["assembled"] = round(time.time() - began, 2)
    return {"path": f"{OUTPUT_DIR.name}/{folder}/{RELEASE_DIR}", "folder": f"{OUTPUT_DIR.name}/{folder}",
            "folderName": folder, "summary": built}


# ---------------------------------------------------------------- 데이터 내보내기 (the 아바타 tab's 내보내기 bar) and 데이터 릴리즈
# The picked motions as the engine reads them: pipeline/engine_bundle.py --items (the avatar being edited's items; the
# 릴리즈 tab's: --all, every item) --motions (the code's picked) --user (the designers' picked, whatever their mark) in a
# fresh process, into a new output/<YYYY-MM-DD_NN>/data (a job on the general queue, action "data").
DATA_DIR = "data"
DATA_ITEMS_MAX = 64
DATA_PROGRESS = re.compile(r"^\s+(\d+)/(\d+) (\S+)")


def clean_data_export(body):
    """([(slot, item)] or None, [motion name]) of a POST /api/export/data body {"items": [[slot, item], ...], "motions":
    [name, ...]} (the 아바타 tab's) or {"all": true, "motions"} (the 릴리즈 tab's: every item, None): the avatar's items
    (each a pair of names) and one or more motions of the studio's (the code's or a designer motion's file), each once.
    ValueError, Korean, otherwise."""
    body = body if isinstance(body, dict) else {}
    items, names = body.get("items"), body.get("motions")
    name_ok = lambda x: isinstance(x, str) and MOTION_NAME.fullmatch(x)  # noqa: E731
    if body.get("all") is True and items is None:
        pass
    elif not isinstance(items, list) or not items or len(items) > DATA_ITEMS_MAX or not all(
            isinstance(i, list) and len(i) == 2 and all(name_ok(x) for x in i) for i in items):
        raise ValueError(f'items: 아바타의 아이템 [슬롯, 아이템] 목록이어야 합니다({DATA_ITEMS_MAX}개까지)')
    if not isinstance(names, list) or not names or not all(name_ok(n) for n in names) or len(set(names)) != len(names):
        raise ValueError("motions: 내보낼 모션 이름의 목록이어야 합니다(같은 모션은 한 번)")
    code = lottie_release.code_motion_names()
    unknown = [n for n in names if n not in code and not (user_motions.is_user_name(n)
                                                          and (user_motions.USER_MOTIONS_DIR / f"{n}.json").is_file())]
    if unknown:
        raise ValueError(f"그런 모션이 없습니다: {', '.join(unknown[:5])}")
    return (None if items is None else [tuple(i) for i in dict.fromkeys(tuple(i) for i in items)]), names


def start_data_export(body):
    """POST /api/export/data -> (the job's summary, 202). 409 while one is queued or running."""
    items, names = clean_data_export(body)
    with release_lock:
        with lock:
            going = any(j["action"] == "data" and j["state"] in ("queued", "running") for j in jobs.values())
        if going:
            return {"error": "이미 데이터를 내보내고 있습니다. 끝난 뒤에 다시 해 주세요."}, HTTPStatus.CONFLICT
        job = new_job(items or [], names, False, f"데이터 {'릴리즈' if items is None else '내보내기'}: {len(names)}개 모션",
                      "data")
        job["all"] = items is None
    return summary(job), HTTPStatus.ACCEPTED


def run_data_export(job, progress, popen=subprocess.Popen):
    """A 데이터 내보내기 job: engine_bundle.py in a fresh process into a new dated folder. -> {"path", "folder",
    "folderName", "leftOut": [{"motion", "reason"}] (a designer motion the engine cannot play yet), "notRigged": [key]}.
    The progress is the bundle's items. A bundle that stops (a code other than 0, or 1 for items not rigged) fails the
    job with its last line, and the folders made for it are not left empty."""
    code = lottie_release.code_motion_names()
    names = job["motions"]
    keys = [f"{slot}/{item}" for slot, item in job["items"]]
    folder = export_folder()
    out = OUTPUT_DIR / folder / DATA_DIR
    cmd = [sys.executable, str(ROOT / "pipeline" / "engine_bundle.py"), *(["--all"] if job.get("all") else ["--items", *keys]),
           "--motions", *[n for n in names if n in code], "--user", *[n for n in names if n not in code],
           "--out", str(out)]
    proc = popen(cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    left, not_rigged = [], []
    for line in proc.stdout:
        found = DATA_PROGRESS.match(line)
        if found:
            progress(int(found[1]), int(found[2]), f"아이템 {found[1]}/{found[2]}")
        elif line.startswith("  left out: "):
            motion, _, reason = line[len("  left out: "):].rstrip("\n").partition(": ")
            left.append({"motion": motion, "reason": reason})
        elif line.startswith("  not rigged: "):
            not_rigged.append(line[len("  not rigged: "):].partition(": ")[0])
    err = proc.stderr.read()
    if proc.wait() not in (0, 1):  # (1: items not rigged, listed above)
        for empty in (out, out.parent):
            try:
                empty.rmdir()  # (only when empty)
            except OSError:
                pass
        raise JobFailed(err.strip().splitlines()[-1] if err.strip() else f"exit {proc.returncode}")
    return {"path": f"{OUTPUT_DIR.name}/{folder}/{DATA_DIR}", "folder": f"{OUTPUT_DIR.name}/{folder}",
            "folderName": folder, "leftOut": left, "notRigged": not_rigged}


def served_inside(base, rel):
    """The file a request's path (rel, still %-quoted) names under base, when it stays there: a .., an absolute path
    (%2F..., a leading //) or a link out of base names base/__invalid__ instead (not found)."""
    base = Path(base)
    try:
        target = (base / unquote(rel)).resolve()
        if target.is_relative_to(base.resolve()):
            return str(target)
    except (OSError, ValueError):  # (a %00: no file has it)
        pass
    return str(base / "__invalid__")


def app_blocked(method, path):
    """Whether the app (APP_MODE) leaves this request out: its path is one of a left-out feature's (APP_LEFT_OUT, the
    path alone or what is under it, APP_KEPT aside; the query is not read). The method does not matter: a feature is left out whole.
    Never outside the app."""
    if not APP_MODE:
        return False
    clean = path.split("?", 1)[0].split("#", 1)[0]
    return not APP_KEPT.fullmatch(clean) and any(clean == left or clean.startswith(left + "/") for left in APP_LEFT_OUT)


def app_blocked_job(body):
    """Whether a POST /api/jobs asks the app for a kind of job it has not got (APP_LEFT_OUT_ACTIONS)."""
    return APP_MODE and isinstance(body, dict) and body.get("action") in APP_LEFT_OUT_ACTIONS


def app_mode_script():
    """GET /app-mode.js: how the page learns it is the app's (the version) or not (null)."""
    return (f"window.AVATAR_APP = {json.dumps({'version': APP_VERSION}) if APP_MODE else 'null'};\n"
            f"window.AVATAR_ENGINE_BUILD = {'true' if ENGINE_BUILD else 'false'};\n").encode()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(CATALOG_DIR), **kwargs)

    def log_message(self, fmt, *args):  # quiet: only API errors are printed
        pass

    def translate_path(self, path):
        # /rigged/... comes from the store catalog_rig writes (AVATAR_RIGGED_DIR can move it)
        clean = path.split("?", 1)[0].split("#", 1)[0]
        if clean.startswith("/check-runs/"):  # the 점검 tab's pictures (tools/check_all.py)
            rel = clean[len("/check-runs/"):]
            found = served_inside(check_all.RUNS, rel)
            if not os.path.exists(found):  # (a kept run's, once build/ was cleared)
                return served_inside(check_all.KEPT, rel)
            return found
        if clean.startswith("/rigged/"):
            return served_inside(catalog_rig.RIGGED, clean[len("/rigged/"):])
        # the catalog's data and pictures come from the version in use (catalog_store), the page beside them from
        # catalog/; with none, not found (get answers /viewer-data.js with NO_VIEWER_DATA first)
        if clean == "/viewer-data.js" or clean.startswith("/assets/"):
            if catalog_store.active() is None:
                return str(CATALOG_DIR / "__invalid__")
            if clean == "/viewer-data.js":
                return str(catalog_store.viewer_data())
            return served_inside(catalog_store.assets(), clean[len("/assets/"):])
        return super().translate_path(path)

    def end_headers(self):
        # the page, its scripts and its data files change as the studio is worked on (a new sample dialogue, a
        # pull): never from the browser's cache, or a page would run old scripts with new ones (the pictures and
        # vendor/ may be)
        clean = self.path.split("?", 1)[0]
        if (clean.startswith(("/rigged/", "/api/")) or clean.endswith((".html", ".json")) or clean == "/"
                or (clean.endswith(".js") and not clean.startswith("/vendor/"))):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, data, status=HTTPStatus.OK):
        with stage("json"):
            body = json.dumps(data, ensure_ascii=False).encode()
        self._sent = len(body)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        with stage("send"):
            self.wfile.write(body)

    def send_refusal(self, error):
        """A request refused for the reason a check raised (ValueError, Korean): 400, or 409 with "noCatalog" when it
        needs the catalog and none is loaded (catalog_store.NoCatalog: the page shows its load screen)."""
        if isinstance(error, catalog_store.NoCatalog):
            return self.send_json({"error": str(error), "noCatalog": True}, HTTPStatus.CONFLICT)
        return self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

    def timed(self, serve):
        """An API request answered, and how long it took with its steps (timing). Not a job's progress asked over and
        over, nor the page's own reports."""
        path = self.path.split("?", 1)[0]
        if not path.startswith("/api/") or path.startswith("/api/jobs/") or path == "/api/timing":
            return serve()
        _stages.steps, self._sent, started = {}, 0, time.time()
        try:
            return serve()
        except catalog_store.NoCatalog as e:  # (an API that needs the catalog, asked with none loaded)
            return self.send_refusal(e)
        finally:
            steps, _stages.steps = _stages.steps, None
            timing(f"{self.command} {path}", (time.time() - started) * 1000, kb=self._sent // 1024, **steps)

    def app_refused(self):
        """True when this request is for a feature the app leaves out (app_blocked): answered 404 here, before the
        request is read any further."""
        if not app_blocked(self.command, self.path):
            return False
        try:  # (a body on its way is read first: an answer sent over it can be lost to the connection's reset)
            self.rfile.read(min(int(self.headers.get("Content-Length") or 0), MAX_BODY))
        except (ValueError, OSError):
            pass
        self.send_json(APP_REFUSAL, HTTPStatus.NOT_FOUND)
        return True

    def do_GET(self):
        return self.app_refused() or self.timed(self.get)

    def do_POST(self):
        return self.app_refused() or self.timed(self.post)

    def page_timing(self):
        """POST /api/timing {"what", "ms", ...}: a step the page timed (a request with its answer read, an animation
        put up), into the same log."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length)) if 0 < length <= MAX_BODY else None
            ms = body.pop("ms")
            if not isinstance(ms, (int, float)) or isinstance(ms, bool):
                raise ValueError("ms: a number")
            info = {str(k)[:24]: (v if isinstance(v, (int, float)) else str(v)[:120]) for k, v in list(body.items())[:12]
                    if k != "what"}
            timing("page:" + str(body.get("what") or "")[:80], float(ms), **info)
        except (ValueError, TypeError, AttributeError, KeyError) as e:
            return self.send_json({"error": str(e)}, HTTPStatus.BAD_REQUEST)
        return self.send_json({})

    def get(self):
        path = self.path.split("?", 1)[0]
        if path == "/rig_test/index.html" and "draft=" in self.path:  # (the page with a 시안 in it)
            asked = parse_qs(self.path.partition("?")[2])
            try:
                body = outfit_drafts.page(asked["draft"][0], int(asked["v"][0]) if "v" in asked else None).encode()
            except (KeyError, ValueError):
                return self.send_error(HTTPStatus.NOT_FOUND)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if path == "/app-mode.js":  # (the page reads it before the catalog's data; served with a catalog loaded or not)
            script = app_mode_script()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(script)))
            self.end_headers()  # (no-store: a .js)
            return self.wfile.write(script)
        if path == "/viewer-data.js" and catalog_store.active() is None:  # (no catalog: the page shows its load screen)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(NO_VIEWER_DATA)))
            self.end_headers()  # (no-store: a .js)
            return self.wfile.write(NO_VIEWER_DATA)
        if path == "/api/catalogs":
            return self.send_json(catalogs_info())
        if path == "/api/manifest":
            catalog_store.require()  # (none: 409, before the store's subprocess fails on it)
            manifest = catalog_rig.load_manifest()
            manifest.update(get_store_info())  # the motions as they are now (a fresh subprocess):
            for key, entry in manifest["items"].items():  # stale fragments show, even after edits
                entry["ready"] = catalog_rig.ready_motions(manifest, key)
            manifest["motionsNow"] = list(manifest["motions"])
            manifest["sharedRigs"] = catalog_rig.shared_rigs(Catalog())  # a face's colorings share one rig
            manifest["motionTypes"] = motion_types_info()  # read each time: the studio changes it
            manifest["catalog"] = catalog_diff_info()  # (what the version in use changed; read each time: a save marks)
            return self.send_json(manifest)
        if path == "/api/jobs":
            with lock:
                listed = [summary(jobs[i]) for i in reversed(job_order) if i in jobs]
            return self.send_json(listed)
        if path.startswith("/api/jobs/"):
            job = jobs.get(path.rsplit("/", 1)[-1])
            return self.send_json(job) if job else self.send_json({"error": "no such job"}, HTTPStatus.NOT_FOUND)
        if path == "/api/sets":
            return self.send_json({"sets": list_sets()})
        if path == "/api/export/recent":
            return self.send_json(recent_exports())
        if path == "/api/export/work":
            return self.send_json(work_export_list())
        if path == "/api/chat/options":
            return self.send_json(chat_options())
        if path == "/api/motion-types":
            return self.send_json(motion_types_info())
        if path == "/api/rig-test/hips":
            return self.send_json({"saved": hip_widths(), "canSave": outfits_saved()})
        if path == "/api/rig-test/top-fits":
            return self.send_json({"saved": top_fits(), "canSave": outfits_saved()})
        if path == "/api/rig-test/parts":
            return self.send_json({"saved": part_overrides(), "canSave": outfits_saved(), "canCheck": not APP_MODE})
        if path == "/api/rig-test/part-history":
            return self.send_json(part_history((parse_qs(urlsplit(self.path).query).get("item") or [""])[0]))
        if path == "/api/rig-test/adjusted":
            return self.send_json(adjusted())
        if path == "/api/rig-test/rules":
            return self.send_json({"saved": joint_rules_v2(), "canSave": not APP_MODE})
        if path == "/api/rig-test/item-rules":
            return self.send_json({"saved": item_rules_v2(), "canSave": outfits_saved()})
        if path == "/api/rig/reflect":
            return self.send_json(reflect_info())
        if path == "/api/rig/options":
            import rig_pose
            return self.send_json(rig_pose.options())
        if path == "/api/rig/channels":
            import rig_package
            return self.send_json(rig_package.channel_tables())
        if path == "/api/models":
            return self.send_json(models_info())
        if path == "/api/check-runs":
            return self.send_json(check_runs())
        if path == "/api/engine-package":
            if not ENGINE_BUILD:
                return self.send_json({"error": ENGINE_BUILD_OFF}, HTTPStatus.NOT_FOUND)
            return self.send_json(engine_package.info())
        if path in MOTION_POSTS or path.startswith(("/api/motion-v2", "/api/user-motions/", "/api/motion-drafts", "/api/item-drafts", "/api/outfit-drafts")):
            refused = self.foreign_origin()
            if refused:
                return self.send_json({"error": refused}, HTTPStatus.FORBIDDEN)
        if path == "/api/motion-ai/settings":
            return self.send_json(local_settings.ai_settings())
        if path == "/api/outfit-drafts":
            return self.send_json(outfit_drafts.saved())
        if path == "/api/outfit-drafts/items":
            return self.send_json(outfit_drafts.item_memos())
        if path == "/api/outfit-drafts/memos":
            try:
                name, data = outfit_drafts.memo_file(parse_qs(self.path.partition("?")[2]).get("key", [""])[0])
            except ValueError as e:
                return self.send_json({"error": str(e)}, HTTPStatus.NOT_FOUND)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
        if path.startswith("/api/outfit-drafts/"):
            asked = parse_qs(self.path.partition("?")[2])
            try:
                got = outfit_drafts.read(path.rsplit("/", 1)[1], int(asked["v"][0]) if "v" in asked else None)
            except ValueError as e:
                return self.send_json({"error": str(e)}, HTTPStatus.NOT_FOUND)
            return self.send_json({k: v for k, v in got.items() if k not in ("items", "parts")} | {"converted": bool(got["items"] or got.get("catalog")), "fixed": sum(map(len, got["parts"].values()))})
        if path == "/api/motion-v2":
            return self.send_json(motion_v2.saved())
        if path == "/api/motion-v2/trash":
            return self.send_json(motion_v2.trashed())
        if path == "/api/motion-drafts":
            return self.send_json(list_drafts())
        if path == "/api/item-drafts":
            return self.send_json(list_item_drafts())
        if path.startswith("/api/item-drafts/"):
            draft_id = unquote(path[len("/api/item-drafts/"):])
            try:
                return self.send_json(read_item_draft(draft_id))
            except ValueError as e:
                return self.send_json({"error": str(e)}, HTTPStatus.NOT_FOUND if DRAFT_ID.fullmatch(draft_id)
                                      else HTTPStatus.BAD_REQUEST)
        if path.startswith("/api/motion-drafts/"):
            draft_id = unquote(path[len("/api/motion-drafts/"):])
            try:
                return self.send_json(opened_draft(draft_id))
            except ValueError as e:   # (read_draft's sentence: an id that is none, or a draft not kept or not read)
                return self.send_json({"error": str(e)}, HTTPStatus.NOT_FOUND if DRAFT_ID.fullmatch(draft_id)
                                      else HTTPStatus.BAD_REQUEST)
        if path.startswith("/api/user-motions/") and path.endswith("/export"):
            name = unquote(path[len("/api/user-motions/"):-len("/export")])
            if not user_motions.is_user_name(name):
                return self.send_json({"error": "스튜디오에서 만든 모션(u_로 시작)만 내보낼 수 있습니다"},
                                      HTTPStatus.BAD_REQUEST)
            try:
                return self.send_json(user_motions.export(name))
            except ValueError as e:
                return self.send_json({"error": str(e)}, HTTPStatus.NOT_FOUND)
        if path.startswith("/api/check-runs/"):
            data = check_run(unquote(path.rsplit("/", 1)[-1]))
            return self.send_json(data) if data else self.send_json({"error": "no such run"}, HTTPStatus.NOT_FOUND)
        if path in ("/lab/joints", "/lab/joints/"):  # the 모아보기 tab's page (in a frame)
            page = (JOINT_LAB / "page.html").read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(page)
        if path.startswith("/api/"):
            return self.send_json({"error": "unknown endpoint"}, HTTPStatus.NOT_FOUND)
        return super().do_GET()

    def foreign_origin(self):
        """The reason (Korean) to refuse a request of 모션 만들기 sent by a page of another site, or None. A browser
        says where a cross-site request comes from (Origin); the studio page's own requests come from this server's
        http://127.0.0.1:<port> or http://localhost:<port>, or carry no Origin (a same-origin GET)."""
        origin = self.headers.get("Origin")
        if origin is None:
            return None
        port = self.server.server_address[1]
        if origin in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return None
        return "다른 사이트에서 보낸 요청은 받지 않습니다. 스튜디오 화면(http://127.0.0.1:포트)에서 해 주세요"

    def motion_post(self):
        """POST of 모션 만들기: /api/motion-ai/settings, /api/motion-create and /api/motion-plan (jobs),
        /api/motion-create/preview, /api/motion-create/revert, /api/motion-create/face, /api/motion-create/import,
        /api/motion-create/export-gif, /api/user-motions, /api/export/reveal, /api/export/work, /api/catalogs/* (catalog_post),
        /api/lottie-release/check and /api/lottie-release (release_check, start_release). They
        spend the team's key, delete a
        designer's motion, write .env.local and open the Finder, so a page of another site open in the browser must not reach them: 403
        for an Origin not this server's own (foreign_origin) and 415 for a body that is not said to be JSON (a
        cross-site POST of JSON needs a preflight, which this server never answers; a text/plain one needs none). 400
        with the reason in Korean for a request that is not one (the checks raise ValueError: the reason only in the
        answer, never logged); 409 for a make or a plan while one of them is going, and for a release while one is going;
        anything else, the preview's composing too, 500 with its traceback printed."""
        refused = self.foreign_origin()
        if refused:
            return self.send_json({"error": refused}, HTTPStatus.FORBIDDEN)
        if self.headers.get_content_type() != "application/json":
            return self.send_json({"error": "내용은 JSON(Content-Type: application/json)이어야 합니다"},
                                  HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        limit = {"/api/motion-create": CREATE_BODY_MAX, "/api/motion-plan": CREATE_BODY_MAX,
                 "/api/motion-create/import": CREATE_BODY_MAX,   # (a Lottie is often over 1 MB)
                 "/api/rig-test/export": RIG_TEST_EXPORT_MAX, "/api/rig-test/export-data": RIG_TEST_EXPORT_MAX,
                 "/api/motion-create/export-gif": MAX_EXPORT,    # (the Lottie the Lottie export takes)
                 "/api/user-motions": USER_MOTION_BODY_MAX,
                 "/api/import/work/check": WORK_IMPORT_BODY_MAX, "/api/import/work": WORK_IMPORT_BODY_MAX,
                 "/api/motion-reimport/check": REIMPORT_BODY_MAX, "/api/motion-reimport/save": REIMPORT_BODY_MAX,
                 "/api/outfit-drafts": PART_BODY, "/api/outfit-drafts/parts": PART_BODY,
                 "/api/catalogs/load": CATALOG_BODY_MAX}.get(self.path, MAX_BODY)  # (a master catalog: 10 MB)
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > limit:
            most = (f"{catalog_store.MAX_MASTER_BYTES // 1_000_000} MB" if self.path == "/api/catalogs/load"
                    else f"{limit >> 20} MB")
            return self.send_json({"error": f"내용이 없거나 너무 큽니다 (최대 {most})"}, HTTPStatus.BAD_REQUEST)
        try:
            body = json.loads(self.rfile.read(length))
            if self.path in CATALOG_POSTS:
                return self.catalog_post(body)
            if self.path == "/api/lottie-release/check":
                return self.send_json(release_check(body))
            if self.path == "/api/lottie-release":
                answer, status = start_release(body)
                return self.send_json(answer, status)
            if self.path == "/api/export/data":
                answer, status = start_data_export(body)
                return self.send_json(answer, status)
            if self.path == "/api/joint-rules":  # (리깅 tab 관절 허용 범위: a git file written, the server run again)
                if jobs_going():
                    return self.send_json({"error": JOBS_GOING}, HTTPStatus.CONFLICT)
                import joint_rules
                rules = joint_rules.clean_rules(body)
                joint_rules.save_rules(rules)
                self.send_json({"restarting": True, "rules": rules})
                return restart(self.server)
            if self.path in ("/api/outfit-drafts", "/api/outfit-drafts/again", "/api/outfit-drafts/parts"):  # (시안: made and checked as a job)
                more = {"parts": save_draft_parts(body)} if self.path.endswith("/parts") else {}
                key, v = (outfit_drafts.add if self.path == "/api/outfit-drafts" else outfit_drafts.again)(body)
                job = new_job([], None, False, f"시안: {outfit_drafts.read(key, v)['name']} v{v}", "outfitdraft",
                              inputs={"key": key, "v": v})
                return self.send_json({**summary(job), "key": key, "v": v, **more}, HTTPStatus.ACCEPTED)
            if self.path == "/api/outfit-drafts/adopt":  # (시안 → 반영: git files written, the page made again)
                try:
                    return self.send_json(adopt_draft(body))
                except (RuntimeError, subprocess.TimeoutExpired) as e:
                    return self.send_json({"error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            if self.path == "/api/rig-test/build":  # (반영: a git file written, the page as build.py makes it)
                try:
                    return self.send_json(build_rig_test())
                except (RuntimeError, subprocess.TimeoutExpired) as e:
                    return self.send_json({"error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            if self.path == "/api/models/acting":  # (「엔진 불러오기」: it starts a program on this Mac)
                import model_loader
                try:
                    return self.send_json(model_loader.load(body), HTTPStatus.ACCEPTED)
                except model_loader.Busy as e:
                    return self.send_json({"error": str(e)}, HTTPStatus.CONFLICT)
            if self.path in ("/api/motion-create", "/api/motion-plan", "/api/item-motion/plan", "/api/rig-test/parts/check",
                             "/api/motion-v2/create"):
                with create_lock:  # (the check and the queuing as one: two at once never both go)
                    going = create_going()
                    if going:
                        busy = {"plan": "이미 연출안을 받고 있습니다", "itemplan": "이미 아이템 연출안을 받고 있습니다",
                                "partcheck": "이미 조각을 검사하고 있습니다"}.get(
                            going["action"], "이미 모션을 만들고 있습니다")
                        return self.send_json({"error": f"{busy}. 끝난 뒤에 다시 해 주세요."}, HTTPStatus.CONFLICT)
                    if self.path == "/api/rig-test/parts/check":
                        inputs = clean_part_check(body)
                        job = new_job([], None, False, f"조각 검사: {inputs['facts'].get('item', '')}", "partcheck",
                                      inputs=inputs)
                    elif self.path == "/api/motion-v2/create":
                        inputs = motion_v2.clean_request(body)
                        job = new_job([], None, False, create_label(inputs["request"], "v2 모션"), "motionv2", inputs=inputs)
                    elif self.path == "/api/item-motion/plan":
                        inputs = clean_item_plan_request(body)
                        job = new_job([], None, False, create_label(inputs["request"], "아이템 연출안"), "itemplan",
                                      inputs=inputs)
                    elif self.path == "/api/motion-create":
                        inputs = clean_create(body)
                        job = new_job([], None, False, create_label(inputs["request"]), "create", inputs=inputs)
                    else:
                        inputs = clean_plan_request(body)
                        job = new_job([], None, False, create_label(inputs["request"], "모션 연출안"), "plan",
                                      inputs=inputs)
                return self.send_json(summary(job), HTTPStatus.ACCEPTED)
            if self.path == "/api/motion-create/preview":
                motion, selection = clean_preview(body)
            else:
                act = {"/api/motion-ai/settings": save_ai_settings, "/api/user-motions": user_motion_action,
                       "/api/motion-create/revert": revert_draft, "/api/motion-create/face": face_places,
                       "/api/motion-create/import": import_lottie, "/api/motion-create/base-marks": base_marks,
                       "/api/motion-create/export-gif": export_gif, "/api/export/reveal": reveal_export,
                       "/api/rig-test/export": export_rig_test, "/api/rig-test/export-data": export_rig_test_data,
                       "/api/rig-test/avatar": rig_test_avatar,
                       "/api/outfit-drafts/trash": outfit_drafts.trash, "/api/outfit-drafts/note": outfit_drafts.note,
                       "/api/outfit-drafts/confirm": outfit_drafts.confirm,
                       "/api/motion-v2/save": save_motion_v2, "/api/motion-v2/trash": trash_motion_v2,
                       "/api/export/work": lambda body: export_work(pick=work_pick(body)),
                       "/api/import/work/check": work_import_check, "/api/import/work": work_import_apply,
                       "/api/motion-reimport/check": reimport_check, "/api/motion-reimport/save": reimport_save,
                       "/api/item-motion/item": item_motion_info, "/api/item-motion/preview": item_motion_preview,
                       "/api/item-motion/save": item_motion_save}[self.path]
                return self.send_json(act(body))
        except ValueError as e:  # (json.JSONDecodeError is one; NoCatalog too: 409)
            return self.send_refusal(e)
        except Exception as e:  # noqa: BLE001 - the studio shows it
            traceback.print_exc()
            return self.send_json({"error": f"{type(e).__name__}: {e}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
        try:
            return self.send_json(create_preview(motion, selection))
        except catalog_store.NoCatalog as e:
            return self.send_refusal(e)
        except Exception as e:  # noqa: BLE001 - not the request's fault: shown, and its traceback printed
            traceback.print_exc()
            return self.send_json({"error": f"{type(e).__name__}: {e}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def catalog_post(self, body):
        """POST /api/catalogs/load, /switch, /delete (through motion_post: this server's page only, JSON only). A switch
        or a delete waits for the jobs going (409); a name not in the list is a 400; a switch writes current, answers
        and runs the server again (restart)."""
        if self.path == "/api/catalogs/load":
            answer, status = load_catalog(body)
            return self.send_json(answer, status)
        if jobs_going():
            return self.send_json({"error": JOBS_GOING}, HTTPStatus.CONFLICT)
        name = catalog_name(body)
        if self.path == "/api/catalogs/delete":
            catalog_store.delete_version(name)
            return self.send_json({"versions": catalog_store.versions()})
        catalog_store.set_current(name)
        self.send_json({"restarting": True})
        restart(self.server, unpin=True)

    def post(self):
        if self.path == "/api/timing":
            return self.page_timing()
        if self.path in MOTION_POSTS:
            return self.motion_post()
        if self.path == "/api/export/lottie":  # (its own limit: a motion is often over 1 MB)
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_EXPORT:
                return self.send_json({"error": "body required (at most 64 MB)"}, HTTPStatus.BAD_REQUEST)
            try:
                return self.send_json(export_lottie(json.loads(self.rfile.read(length))))
            except (ValueError, TypeError) as e:
                return self.send_refusal(e)
        if self.path not in ("/api/jobs", "/api/acting", "/api/acting/write", "/api/chat", "/api/chat/prepare",
                             "/api/checks", "/api/check-runs", "/api/rig", "/api/rig/package",
                             "/api/lab/joints/package", "/api/engine-package"):
            return self.send_json({"error": "unknown endpoint"}, HTTPStatus.NOT_FOUND)
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            return self.send_json({"error": "body required (at most 1 MB)"}, HTTPStatus.BAD_REQUEST)
        if self.path == "/api/check-runs":
            try:
                body = json.loads(self.rfile.read(length))
                groups = body.get("groups") or list(check_all.GROUPS)
                if not isinstance(groups, list) or not groups or not all(g in check_all.GROUPS for g in groups):
                    raise ValueError(f"groups: some of {', '.join(check_all.GROUPS)}")
                items = body.get("items") or []
                if not isinstance(items, list) or (items and (set(groups) - {"outline", "combo", "same"} or not set(items) <= set(check_all.v2_outfits()))):
                    raise ValueError('items: v2 옷의 목록, groups는 "outline", "combo", "same"만')
            except (ValueError, TypeError, AttributeError) as e:
                return self.send_refusal(e)
            quick = bool(body.get("quick"))
            label = ("빠른 " if quick else "") + "전체 점검: " + ", ".join(check_all.GROUPS[g] for g in groups)
            if items:
                label = f"옷 점검: {', '.join(items)}"[:80]
            job = new_job([], None, False, label, "checkall", {"groups": groups, "quick": quick, "items": items})
            return self.send_json(summary(job), HTTPStatus.ACCEPTED)
        if self.path == "/api/engine-package":
            if not ENGINE_BUILD:
                return self.send_json({"error": ENGINE_BUILD_OFF}, HTTPStatus.NOT_FOUND)
            try:
                request, label = clean_package(json.loads(self.rfile.read(length)))
            except (ValueError, TypeError) as e:
                return self.send_refusal(e)
            with lock:  # (one at a time: a second would build over the first's folders)
                going = next((j for j in jobs.values() if j["action"] == "package" and j["state"] in ("queued", "running")), None)
            job = going or new_job([], None, False, label, "package", request)
            return self.send_json(summary(job), HTTPStatus.ACCEPTED)
        if self.path == "/api/checks":
            try:
                check, label = clean_check(json.loads(self.rfile.read(length)))
            except (ValueError, TypeError) as e:  # json.JSONDecodeError is a ValueError
                return self.send_refusal(e)
            return self.send_json(summary(new_job([], None, False, label, "check", check)), HTTPStatus.ACCEPTED)
        if self.path in ("/api/acting", "/api/acting/write", "/api/chat", "/api/chat/prepare", "/api/rig",
                         "/api/rig/package", "/api/lab/joints/package"):
            import dialogue_writer
            try:
                act = {"/api/acting": perform, "/api/acting/write": write_lines, "/api/chat": chat,
                       "/api/chat/prepare": prepare_chat, "/api/rig": rig_pose_play,
                       "/api/rig/package": rig_package, "/api/lab/joints/package": lab_joint_package}[self.path]
                return self.send_json(act(json.loads(self.rfile.read(length))))
            except (ValueError, TypeError) as e:  # json.JSONDecodeError is a ValueError
                return self.send_refusal(e)
            except dialogue_writer.WriterUnavailable as e:
                return self.send_json({"error": str(e)}, HTTPStatus.SERVICE_UNAVAILABLE)
            except Exception as e:  # noqa: BLE001 - the studio shows it
                traceback.print_exc()
                return self.send_json({"error": f"{type(e).__name__}: {e}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
        try:
            body = json.loads(self.rfile.read(length))
            if app_blocked_job(body):  # (a job of a left-out feature: before its selection is read)
                return self.send_json(APP_REFUSAL, HTTPStatus.NOT_FOUND)
            items, motions = validate(body)
        except (ValueError, TypeError, json.JSONDecodeError) as e:
            return self.send_refusal(e)
        action = body.get("action", "generate")
        if action not in ("generate", "delete"):
            return self.send_json({"error": 'action must be "generate" or "delete"'}, HTTPStatus.BAD_REQUEST)
        if action == "delete" and not motions:
            return self.send_json({"error": "delete needs motions"}, HTTPStatus.BAD_REQUEST)
        job = new_job(items, motions, bool(body.get("force")), str(body.get("label") or "")[:80], action)
        return self.send_json(summary(job), HTTPStatus.ACCEPTED)

    def do_PUT(self):
        if self.app_refused():
            return
        path = self.path.split("?", 1)[0]
        if path in ("/api/check-ignores", "/api/check-base"):
            length = int(self.headers.get("Content-Length") or 0)
            try:
                if length <= 0 or length > MAX_BODY:
                    raise ValueError("body required")
                return self.send_json((set_ignored if path == "/api/check-ignores" else approve_check)(json.loads(self.rfile.read(length))))
            except (ValueError, TypeError) as e:
                return self.send_refusal(e)
        puts = {"/api/rig-test/hips": save_hip_width, "/api/rig-test/parts": save_part_override,
                "/api/rig-test/top-fits": lambda body: {"saved": save_top_fit(body)},
                "/api/rig-test/item-rules": lambda body: {"saved": save_item_rules_v2(body)},
                "/api/rig-test/rules": lambda body: {"saved": save_joint_rules_v2(body)}}
        if path in puts:  # (what the 리깅 테스트's page saves)
            if APP_MODE if path == "/api/rig-test/rules" else not outfits_saved():
                return self.send_json(APP_REFUSAL, HTTPStatus.NOT_FOUND)
            refused = self.foreign_origin()
            if refused:
                return self.send_json({"error": refused}, HTTPStatus.FORBIDDEN)
            length = int(self.headers.get("Content-Length") or 0)
            try:
                if length <= 0 or length > (PART_BODY if path == "/api/rig-test/parts" else MAX_BODY):
                    raise ValueError("body required")
                return self.send_json(puts[path](json.loads(self.rfile.read(length))))
            except (ValueError, TypeError) as e:
                return self.send_refusal(e)
        if path.startswith("/api/check-runs/") and path.endswith("/keep"):
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length)) if 0 < length <= MAX_BODY else {}
                return self.send_json(keep_run(unquote(path.split("/")[-2]), body))
            except (ValueError, TypeError) as e:
                return self.send_refusal(e)
        if not path.startswith(("/api/sets/", "/api/motion-types/")):
            return self.send_json({"error": "unknown endpoint"}, HTTPStatus.NOT_FOUND)
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            return self.send_json({"error": "body required (at most 1 MB)"}, HTTPStatus.BAD_REQUEST)
        try:
            body = json.loads(self.rfile.read(length))
        except json.JSONDecodeError as e:
            return self.send_json({"error": str(e), "errors": []}, HTTPStatus.BAD_REQUEST)
        if path.startswith("/api/motion-types/"):
            status, payload = save_motion_type(unquote(path[len("/api/motion-types/"):]), body)
            return self.send_json(payload, status)
        try:
            return self.send_json(save_set(unquote(path[len("/api/sets/"):]), body))
        except ValueError as e:
            return self.send_refusal(e)

    def do_DELETE(self):
        if self.app_refused():
            return
        path = self.path.split("?", 1)[0]
        if path == "/api/check-kept":
            return self.send_json({"removed": check_all.unkeep_all()})
        if path.startswith("/api/check-runs/") and path.endswith("/keep"):
            try:
                return self.send_json(keep_run(unquote(path.split("/")[-2]), None, keep=False))
            except ValueError as e:
                return self.send_refusal(e)
        if not path.startswith("/api/sets/"):
            return self.send_json({"error": "unknown endpoint"}, HTTPStatus.NOT_FOUND)
        try:
            return self.send_json({"deleted": delete_set(unquote(path[len("/api/sets/"):]))})
        except ValueError as e:
            return self.send_refusal(e)


def validate(body):
    """(items, motions) from a job request; only known slots, items and motions pass."""
    if not isinstance(body, dict):
        raise ValueError("JSON object expected")
    catalog = Catalog()
    if isinstance(body.get("selection"), dict):
        selection = {str(k): (None if v is None else str(v)) for k, v in body["selection"].items()}
        items = catalog.selected_items(selection)
    elif isinstance(body.get("items"), list):
        items = []
        for entry in body["items"]:
            slot, item = (str(x) for x in entry)
            if slot != "base" and not catalog.item(slot, item):
                raise ValueError(f"unknown item {slot}/{item}")
            items.append((slot, item))
    else:
        raise ValueError('"selection" or "items" required')
    known = set(catalog_rig.all_motions())
    motions = body.get("motions")
    if motions is not None:
        if not isinstance(motions, list) or not set(map(str, motions)) <= known:
            raise ValueError(f"motions must be a subset of {sorted(known)}")
        motions = [str(m) for m in motions]
    return items, motions


def summary(job):
    out = {k: job[k] for k in ("id", "label", "action", "state", "done", "total", "message", "created")}
    if job.get("run"):
        out["run"] = job["run"]
    return out


def listeners(port):
    """PIDs of the processes listening on the port (lsof; none when it cannot tell)."""
    try:
        out = subprocess.run(["lsof", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout
    except FileNotFoundError:
        return []
    return [int(p) for p in out.split()]


def is_studio_server(pid):
    """Is the process an Avatar Studio server (this script, not e.g. its tests)?"""
    cmd = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout.split()
    return pid != os.getpid() and any(Path(arg).name == Path(__file__).name for arg in cmd)


class StudioHTTPServer(ThreadingHTTPServer):
    """The viewer opens with dozens of requests at once (the thumbnails, an avatar's parts): they wait in the queue
    till the server takes them. Python's own queue holds 5, and the ones over it were reset (a part gone missing)."""
    request_queue_size = 128


def stop_earlier(port, wait=5.0):
    """An earlier studio server on the port stopped, and the port let go, before this one touches the catalogs: it may
    still be writing its work or loading a catalog (main clears what a load left and moves the old work next). Exits
    when another program holds the port, or the port is still held after `wait` s."""
    pids = listeners(port)
    if not pids:
        return
    if not all(map(is_studio_server, pids)):
        sys.exit(f"port {port} is in use by another program (see: lsof -iTCP:{port} -sTCP:LISTEN)")
    for pid in pids:
        os.kill(pid, signal.SIGTERM)
    print(f"stopped the studio server already on port {port} (pid {', '.join(map(str, pids))})", flush=True)
    deadline = time.time() + wait
    while listeners(port):
        if time.time() > deadline:
            sys.exit(f"port {port} is still in use after stopping the earlier studio server")
        time.sleep(0.1)


def bind(port, wait=5.0):
    """The server on the port. An earlier studio server there is stopped first: it would keep
    rigging with the pipeline as it was when it started. Exits when another program holds the port."""
    deadline = None
    while True:
        try:
            return StudioHTTPServer(("127.0.0.1", port), Handler)
        except OSError as e:
            if e.errno != errno.EADDRINUSE:
                raise
            if deadline is None:
                pids = listeners(port)
                if not pids or not all(map(is_studio_server, pids)):
                    sys.exit(f"port {port} is in use by another program (see: lsof -iTCP:{port} -sTCP:LISTEN)")
                for pid in pids:
                    os.kill(pid, signal.SIGTERM)
                print(f"stopped the studio server already on port {port} (pid {', '.join(map(str, pids))})",
                      flush=True)
                deadline = time.time() + wait
            elif time.time() > deadline:
                sys.exit(f"port {port} is still in use after stopping the earlier studio server")
            time.sleep(0.1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    load_app_settings()  # (first: what the app saved, as ./studio.sh's .env.local is for a checkout)
    stop_earlier(args.port)  # (first: an earlier server may still be writing its work or loading a catalog)
    catalog_store.clear_incoming()  # (what a load cut off by a stop left)
    moved = catalog_store.migrate_legacy()  # (this Mac's work of before versions, once)
    if moved:
        print(f"카탈로그 {moved}와 그 작업(rigged, 점검 기록)을 {catalog_store.catalogs_dir() / moved}로 옮겼습니다",
              flush=True)
    # the version in use (or none) fixed for this server's life and its jobs': a switch from the terminal waits for a
    # restart instead of mixing the new catalog's files with the old one's work (catalog_store.pin)
    pinned = catalog_store.pin()
    if moved or pinned:
        return restart()  # (every module read its paths as it was imported: run again to read the pinned folder's)
    server = bind(args.port)
    # (a stop by signal is an exit: the acting model this studio loaded stops with it, model_loader's atexit)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=create_worker, daemon=True).start()
    print(f"Avatar Studio: http://127.0.0.1:{args.port}/viewer.html  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
