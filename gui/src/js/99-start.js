// ---------------------------------------------------------------- start
for (const d of document.querySelectorAll("dialog")) {
  d.querySelector("[data-close]").addEventListener("click", () => { if (d.id !== "settings" || leaveSettings()) d.close(); });
}
$("settings").addEventListener("cancel", (e) => { if (!leaveSettings()) e.preventDefault(); });   // Esc
for (const kind of ["input", "change"]) {
  $("settings").addEventListener(kind, (e) => {
    if ((e.target.id || "").startsWith("d_") || e.target.name === "d_route") settingsDirty = true;
  });
}
$("s_save").addEventListener("click", saveSettings);
$("settingsBtn").addEventListener("click", async () => { await reloadInfo(); $("settings").showModal(); });
$("bannerKeyBtn").addEventListener("click", async () => {
  await reloadInfo();
  $("settings").showModal();
  (onPlan() ? $("claudeCheckBtn") : $("keyInput")).focus();
});
$("saveKeyBtn").addEventListener("click", saveKey);
$("keyInput").addEventListener("keydown", (e) => { if (e.key === "Enter") saveKey(); });
$("testKeyBtn").addEventListener("click", testKey);
$("saveOsBtn").addEventListener("click", saveOs);
$("saveTmdbBtn").addEventListener("click", saveTmdb);
$("saveCreditBtn").addEventListener("click", saveCredit);
$("creditInput").addEventListener("keydown", (e) => { if (e.key === "Enter") saveCredit(); });
$("apiMeter").addEventListener("click", async () => { await reloadInfo(); $("settings").showModal(); $("creditInput").focus(); });
$("sessionMeter").addEventListener("click", refreshPlan);
$("installVlcBtn").addEventListener("click", installVlc);
$("tidyBtn").addEventListener("click", doTidy);
$("tidyNo").addEventListener("click", () => $("tidy").close());
$("embedBtn").addEventListener("click", doEmbed);
$("embedNo").addEventListener("click", () => $("embed").close());
$("embedConvert").addEventListener("change", listEmbed);
$("dangerBtn").addEventListener("click", openDanger);
$("backupsGo").addEventListener("click", backupsGo);
$("redoGo").addEventListener("click", redoGo);
$("rebuildGo").addEventListener("click", rebuildGo);
$("rebuildNo").addEventListener("click", () => $("rebuild").close());
$("d_offline").addEventListener("change", () => {
  $("d_download_subs").disabled = $("d_offline").checked;
  $("d_replace_bad_subs").disabled = $("d_offline").checked || !$("d_check_subs").checked;
});
$("d_check_subs").addEventListener("change", () => {
  $("d_replace_bad_subs").disabled = $("d_offline").checked || !$("d_check_subs").checked;
});
$("claudeCheckBtn").addEventListener("click", checkClaude);
$("claudeLoginBtn").addEventListener("click", startClaudeLogin);
$("claudeLoginDone").addEventListener("click", finishClaudeLogin);
$("claudeLoginCode").addEventListener("keydown", (e) => { if (e.key === "Enter") finishClaudeLogin(); });
$("claudeLoginCancel").addEventListener("click", cancelClaudeLogin);
$("claudeLoginCopy").addEventListener("click", copyLoginLink);
$("claudeLogoutBtn").addEventListener("click", claudeLogout);
$("d_api_fallback").addEventListener("change", () => { $("d_api_fallback_usd").disabled = !$("d_api_fallback").checked; });
$("d_at_once").addEventListener("change", () => { $("d_at_once_videos").disabled = !$("d_at_once").checked; });
$("api_fallback").addEventListener("change", showFallback);
$("d_reset").addEventListener("click", resetDefaults);
$("pickFile").addEventListener("click", () => pick("file"));
$("pickFolder").addEventListener("click", () => pick("folder"));
$("browseBtn").addEventListener("click", openBrowser);
$("useFolderBtn").addEventListener("click", () => { $("browser").close(); setPath(browsing); });
$("path").addEventListener("change", () => refresh());
$("path").addEventListener("keydown", (e) => { if (e.key === "Enter") refresh(); });
$("note_background").addEventListener("change", showOpacity);
for (const r of document.querySelectorAll("input[name=track]")) {
  r.addEventListener("change", () => { showTrack(); refresh(); });
}
$("spoilers").addEventListener("change", () => refresh());
$("research_again").addEventListener("change", () => refresh());
for (const id of ["recursive", "film_language", "subs_language", "show_subs", "limit", "refine", "redo", "spw",
                  "note_background", "opacity"]) {
  $(id).addEventListener("change", () => refresh());
}
$("runBtn").addEventListener("click", run);
$("cancelBtn").addEventListener("click", cancel);
$("queueAddBtn").addEventListener("click", addToQueue);
$("queueStartBtn").addEventListener("click", () => queueDo("start"));
$("queuePauseBtn").addEventListener("click", () => queueDo("pause"));
$("queueClearBtn").addEventListener("click", () => queueDo("clear"));

(async () => {
  if (!(await reloadInfo())) return;
  showVersion();
  fillLanguages();
  applySettings();
  showOpacity();
  showTrack();
  await loadQueue();
  watchQueue();
  if (polling) { await refresh(); return; }          // loadQueue found the queue's item running
  if (info.running) {
    await refresh();
    $("log").dataset.fresh = "yes";
    startPolling(true);
    return;
  }
  refresh();
})();
