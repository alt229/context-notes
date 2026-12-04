// ---------------------------------------------------------------- tidy (tidy.py)
function tidyTarget() { return { path: $("path").value.trim(), recursive: $("recursive").checked }; }
async function openTidy() {
  $("tidyIntro").textContent = "Looking…";
  $("tidyList").replaceChildren();
  $("tidyMsg").textContent = "";
  $("tidyMsg").className = "msg";
  $("tidyBtn").hidden = false;
  $("tidyBtn").disabled = true;
  $("tidyNo").textContent = "Not now";
  $("tidySubs").hidden = true;
  $("tidy").showModal();
  const r = await api("/api/tidy", tidyTarget());
  if (r.error) { $("tidyIntro").textContent = r.error; $("tidyBtn").hidden = true; return; }
  showDamagedSubs(r.subs || []);
  const items = r.videos.reduce((n, v) => n + v.items.length, 0);
  const renames = r.renames || [];
  if (!items && !renames.length) { $("tidyIntro").textContent = "Nothing to tidy here."; $("tidyBtn").hidden = true; return; }
  // the working-files folder's old name (before 0.2.0): Tidy renames it, and the button is the yes to that
  $("tidyBtn").textContent = !renames.length ? "Move them" : items ? "Rename and move" : "Rename";
  const renaming = renames.length ? `The working-files folder is now called context-notes-files. ${plural(renames.length, "folder")} here still `
    + `${renames.length === 1 ? "has" : "have"} the old name, context-notes, and will be renamed: nothing inside changes, and the notes keep working. ` : "";
  const moving = items ? `${plural(items, "item")} for ${plural(r.videos.length, "video")} ${items === 1 ? "moves" : "move"} into a `
    + "context-notes-files folder beside the videos, one folder for each video. They're moved as they are: nothing is "
    + "changed or deleted, and the notes keep working. Beside each video stay the notes for VLC and Plex and its "
    + "subtitles." : "";
  $("tidyIntro").textContent = renaming + moving;
  $("tidyList").replaceChildren(...renames.map((n) => el("li", {},
    el("p", { class: "tidyvideo" }, "Rename the folder"),
    el("p", { class: "tidyfiles" }, `${n.from} (becomes ${baseName(n.to)}${n.merge ? ": that folder is already there, so what's inside moves into it" : ""})`))),
    ...r.videos.map((v) => el("li", {},
    el("p", { class: "tidyvideo" }, baseName(v.video)),
    el("p", { class: "tidyfiles" }, v.items.map((i) => i.folder ? `${i.from}/ (becomes ${i.to}/)`
      : i.to !== i.from ? `${i.from} (becomes ${i.to}: that name is taken)` : i.from).join(" · ")))));
  if (r.skipped.length) $("tidyMsg").textContent = "Staying where they are: "
    + r.skipped.map((s) => `${baseName(s.path)} (${s.reason})`).join("; ");
  $("tidyBtn").disabled = false;
  $("tidyBtn").focus();
}
// subcheck.py's findings (subs-check events): one entry per damaged file, each kind of damage with an example
function showDamagedSubs(subs) {
  $("tidySubs").hidden = !subs.length;
  $("tidySubsList").replaceChildren(...subs.map((s) => el("li", {},
    el("p", { class: "tidyvideo" }, `${baseName(s.video)}: ${s.where}`),
    el("p", { class: "tidyfiles" }, Object.entries(s.problems).map(([kind, p]) =>
      `${DAMAGE[kind] || kind}: ${p.count}${p.examples.length ? ` (e.g. ${p.examples[0]})` : ""}`).join(" · ")))));
}
const DAMAGE = {
  mangled: "mangled characters", lookalike: "look-alike letters", broken: "words broken by spaces",
  "l-for-I": "a small L for a capital I", unreadable: "unreadable characters", mislabeled: "mislabeled or corrupted",
};
async function doTidy() {
  $("tidyBtn").disabled = true;
  $("tidyMsg").className = "msg";
  $("tidyMsg").textContent = "Working…";
  const r = await api("/api/tidy", { ...tidyTarget(), move: true });
  const d = { moved: 0, renamed: 0, problems: [], ...(r.done || {}) };
  if (r.error) { $("tidyMsg").textContent = r.error; $("tidyMsg").className = "msg bad"; $("tidyBtn").disabled = false; return; }
  $("tidyMsg").textContent = (d.renamed ? `Renamed ${plural(d.renamed, "folder")}. ` : "")
    + (d.moved || !d.renamed ? `Moved ${plural(d.moved, "item")}.` : "") + (d.problems.length ? " Left where they are: "
    + d.problems.map((p) => `${baseName(p.path)} (${p.reason})`).join("; ") : "");
  $("tidyMsg").className = d.problems.length ? "msg bad" : "msg ok";
  $("tidyBtn").hidden = true;
  $("tidyNo").textContent = "Done";
  refresh();
}

