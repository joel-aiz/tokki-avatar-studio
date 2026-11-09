// Avatar Studio (설정: the AI connection of 모션 만들기 — the team's API key or the Claude Code on this Mac).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // GET/POST api/motion-ai/settings (tools/studio_server.py, local_settings.ai_settings): {"mode", "keySet", "keyTail",
  // "claudeFound", "model", "effort", "dailyUsd", "maxTokens", "spentTodayUsd", "spentTotalUsd"}. The key itself
  // never comes back: once sent it is only in .env.local and the server; the page shows its last four characters
  // (keyTail) and clears its box.
  let aiSettings = null;
  async function loadAiSettings() {
    aiSettings = await fetchJson("api/motion-ai/settings");
    return aiSettings;
  }
  const usd = (v) => `$${Number(v || 0).toFixed(2)}`;
  const AI_MODE_TEXT = { api: "API 키", "claude-code": "이 맥의 Claude Code", fake: "시험용 가짜 연결" };

  function fillSettings(s) {
    const cc = s.claudeFound;
    document.querySelectorAll('#settings-form input[name="ai-mode"]').forEach((r) => {
      r.checked = r.value === s.mode;
      r.disabled = r.value === "claude-code" && !cc;
    });
    $("settings-cc").title = cc ? "" : "이 맥에서 claude(Claude Code)를 찾지 못해 고를 수 없습니다";
    $("settings-mode-note").textContent = [
      s.mode === "fake" ? "지금은 시험용 가짜 연결(MOTION_AI=fake)입니다. 고르고 저장하면 그 방식으로 바뀝니다." : "",
      cc ? "" : "이 맥에서 claude(Claude Code)를 찾지 못했습니다. 설치하고 로그인한 뒤 스튜디오를 다시 켜면 고를 수 있습니다.",
    ].filter(Boolean).join(" ");
    const key = $("settings-key");
    key.value = "";
    key.placeholder = s.keySet ? "바꿀 때만 새 키를 넣습니다" : "sk-ant-…";
    $("settings-key-note").textContent = !s.keySet ? "저장된 키가 없습니다."
      : s.keyTail ? `저장된 키: …${s.keyTail}` : "저장된 키가 있습니다(짧은 키라 끝자리를 보이지 않습니다).";
    $("settings-model").value = s.model || "";
    $("settings-effort").value = s.effort || "high";
    $("settings-daily").value = String(s.dailyUsd ?? "");
    $("settings-max-tokens").value = String(s.maxTokens ?? "");
    $("settings-spent").textContent = `오늘 쓴 금액: 약 ${usd(s.spentTodayUsd)} / 하루 상한 ${usd(s.dailyUsd)}` +
      ` · 이 스튜디오에서 쓴 누적: 약 ${usd(s.spentTotalUsd)} (API 키 방식만 셉니다)` +
      (s.mode === "claude-code" ? " · Claude Code는 구독 사용 한도를 쓰므로 금액은 참고용입니다" : "");
  }

  function closeSettings() {
    $("settings").hidden = true;
    $("settings-key").value = "";
  }
  async function openSettings() {
    if (!SERVER) return;
    noteBox("settings-fail", "");
    $("settings").hidden = false;
    $("settings-cancel").focus();  // (in the box: Esc closes it)
    $("settings-save").disabled = true;  // (till the settings are here)
    try {
      fillSettings(await loadAiSettings());
      $("settings-save").disabled = false;
      (document.querySelector('#settings-form input[name="ai-mode"]:checked:not(:disabled)') || $("settings-key")).focus();
    } catch (e) { noteBox("settings-fail", "설정을 읽지 못했습니다: " + e.message); }
  }
  $("settings-cancel").onclick = closeSettings;
  $("settings").onmousedown = (e) => { if (e.target === $("settings")) closeSettings(); };
  $("settings").onkeydown = (e) => { if (e.key === "Escape" && !e.isComposing) { e.preventDefault(); closeSettings(); } };

  // only what was changed is sent (an empty key box keeps the key)
  $("settings-form").onsubmit = async (e) => {
    e.preventDefault();
    const s = aiSettings;
    if (!s) return;
    const body = {};
    const picked = document.querySelector('#settings-form input[name="ai-mode"]:checked')?.value;
    if (picked && picked !== s.mode) body.mode = picked;
    const model = $("settings-model").value.trim();
    if (model && model !== s.model) body.model = model;
    if ($("settings-effort").value !== s.effort) body.effort = $("settings-effort").value;
    const daily = Number($("settings-daily").value);
    if (!(daily > 0)) { noteBox("settings-fail", "하루 상한은 0보다 큰 달러 금액으로 적어 주세요"); return; }
    if (daily !== s.dailyUsd) body.dailyUsd = daily;
    const most = Number($("settings-max-tokens").value);
    if (!(Number.isInteger(most) && most >= 1000 && most <= 21000)) {
      noteBox("settings-fail", "최대 토큰은 1,000~21,000 사이의 정수로 적어 주세요"); return;
    }
    if (most !== s.maxTokens) body.maxTokens = most;
    const key = $("settings-key").value.trim();
    $("settings-key").value = "";  // (never kept in the page, sent or not)
    if (key) body.apiKey = key;
    if (!Object.keys(body).length) { closeSettings(); toast("바뀐 설정이 없습니다"); return; }
    $("settings-save").disabled = true;
    try {
      aiSettings = await fetchJson("api/motion-ai/settings", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      closeSettings();
      toast(`설정을 저장했습니다 · ${AI_MODE_TEXT[aiSettings.mode] || aiSettings.mode}`);
      if (mode === "create") renderCreateSend();
    } catch (err) {
      noteBox("settings-fail", "저장하지 못했습니다: " + err.message + (key ? " (키는 다시 넣어 주세요)" : ""));
    } finally {
      $("settings-save").disabled = false;
    }
  };
