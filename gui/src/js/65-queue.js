// ---------------------------------------------------------------- the queue (jobqueue.py)
let queue = { items: [], active: false };
const QSTATES = { waiting: "Waiting", running: "Running", done: "Done", attention: "Needs a look" };
const QRESULTS = { ready: "ready", done: "already done", held: "held", stopped: "stopped", review: "ready, check timing",
                   "not embedded": "ready, not embedded" };

function updateQueueButton() {
  const todo = videos.some((v) => v.state !== "ready");
  $("queueAddBtn").disabled = !videos.length || !todo || (running && !queue.active);
}
async function addToQueue() {
  if (!confirm("Add this to the queue?\n\nAdding it is your yes to sending it to Claude: when the queue runs it, you "
      + "won't be asked again and won't see a cost first. It uses your Claude plan only, never API credits. A video "
      + "whose subtitle timing needs a decision is held for you, and the timing check only reports. Subtitle files that "
      + "need a rebuild are rebuilt without a preview (the old ones are kept)."
      + ($("offline").checked ? "" : " Subtitles may be downloaded, using your OpenSubtitles daily downloads."))) return;
  const r = await api("/api/queue/add", options());
  if (r.error) { note("left", "Not added", r.error); showScreen(); return; }
  await loadQueue();
  $("queueSection").scrollIntoView({ block: "nearest" });
}
async function queueDo(action, id) {
  const r = await api(`/api/queue/${action}`, id ? { id } : {});
  if (r.error) { note("left", "Queue", r.error); showScreen(); }
  await loadQueue();
}
async function loadQueue() {
  const r = await api("/api/queue");
  if (r.error || !r.items) return;
  const was = queue.active;
  queue = r;
  renderQueue();
  if (was !== queue.active && running) setRunning(true);        // the form opens or closes with the queue
  else updateRunButton();
  // job_running: an item still says "running" for a moment after its run ends, and following it then would replay it
  if (queue.active && queue.job_running !== false && !polling && queue.items.some((i) => i.state === "running")) {
    $("log").dataset.fresh = "yes";
    startPolling(true);                                           // show the item that's running
  }
}
function queueStateText() {            // how it's going, then anything the queue's file had that couldn't be used
  return [queueRunText(), queue.problem].filter(Boolean).join(" ");
}
function queueRunText() {
  if (!queue.items.length) return "";
  if (queue.active) {
    let t = queue.pausing ? "Pausing after this one." : "Running. Keep the app's window open; this page can be closed.";
    if (queue.awake) t += " This Mac is being kept awake: leave it plugged in, with the lid open.";
    else if (!queue.can_stay_awake) t += " Set this computer not to sleep: the app can't do that here.";
    return t;
  }
  if (queue.paused_why) return `Paused. ${queue.paused_why}`;
  return queue.items.some((i) => i.state === "waiting") ? "Not running. Press Start the queue when you're ready." : "";
}
function queueRow(item) {
  const acts = [];
  if (item.state === "attention") acts.push(el("button", { type: "button", class: "btn", onclick: () => queueDo("retry", item.id) }, "Try again"));
  if (item.state !== "running") acts.push(el("button", { type: "button", class: "btn quiet", onclick: () => queueDo("remove", item.id) }, "Remove"));
  return el("li", {},
    el("div", { class: "name", title: item.path }, baseName(item.path)),
    el("div", { class: `state ${item.state}` }, QSTATES[item.state] || item.state),
    el("div", { class: "meta" }, item.label),
    item.message ? el("div", { class: "meta" }, item.message) : null,
    ...(item.videos || []).filter((v) => v.reason).map((v) => el("div", { class: "meta" },
      `${baseName(v.path)} (${QRESULTS[v.result] || v.result}): ${v.reason}`)),
    item.videos && item.videos.length ? el("div", { class: "meta" }, queueCounts(item.videos)) : null,
    acts.length ? el("div", { class: "acts" }, acts) : null);
}
function queueCounts(list) {
  const counts = {};
  for (const v of list) counts[v.result] = (counts[v.result] || 0) + 1;
  return Object.entries(counts).map(([k, n]) => `${n} ${QRESULTS[k] || k}`).join(", ");
}
function renderQueue() {
  $("queueSection").hidden = !queue.items.length && !queue.problem;
  $("queueList").replaceChildren(...queue.items.map(queueRow));
  $("queueState").textContent = queueStateText();
  $("queueStartBtn").hidden = queue.active && !queue.pausing;
  $("queueStartBtn").textContent = queue.pausing ? "Keep going" : "Start the queue";
  $("queueStartBtn").disabled = !queue.active && !queue.items.some((i) => i.state === "waiting");
  $("queuePauseBtn").hidden = !queue.active || queue.pausing;
  $("queueClearBtn").hidden = !queue.items.some((i) => i.state === "done");
}
async function watchQueue() {
  for (;;) {
    await sleep(3000);
    if (queue.active || queue.items.length) await loadQueue();
  }
}
