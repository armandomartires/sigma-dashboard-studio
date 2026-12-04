/* Browser Studio settings, using the authenticated service preferences. */
const settingsSections = [
  ["appearance", "Appearance", "menu"],
  ["general", "General", "settings"],
  ["displays", "Displays & USB", "monitor"],
  ["privacy", "Data & privacy", "database"],
  ["logging", "Logging", "frame-select"],
  ["developer", "Developer", "edit-pencil"],
  ["about", "About", "settings"],
];
const settingsNav = byId("settings-navigation");
const settingsContent = byId("settings-content");
const settingsSearch = byId("settings-search");
const settingsMessage = byId("settings-status");
const settingsPanels = new Map();
const settingsControls = new Map();
let settingsSnapshot;
let settingsLoad;
let settingsBusy = false;
let settingsSession = 0;
let settingsLogRequest;
let settingsAboutRequest;
let startupState;
let startupRequest;
const trayTab = crypto.randomUUID().replaceAll("-", "");
let traySequence = 0;
const settingsView = () => !workspace.hidden && !byId("settings-title").closest("[hidden]");
const settingsSection = () => {
  const key = location.hash.split("/")[1];
  return settingsPanels.has(key) ? key : "appearance";
};

function settingsButton(caption, handler) {
  const control = text("button", caption);
  control.type = "button";
  if (handler) control.addEventListener("click", handler);
  else control.disabled = true;
  return control;
}

function settingsGroup(section, title, ...rows) {
  const group = text("fieldset", "", "settings-group");
  group.append(text("legend", title), ...rows);
  settingsPanels.get(section).body.append(group);
  return group;
}

function paintSettingsRange(input, readout, key, value, unit) {
  const label = key === "default_backlight" && Number(value) === -1 ? "Per display" : value + " " + unit;
  readout.textContent = label;
  input.setAttribute("aria-valuetext", label);
}

function settingRow(key, label, options = {}) {
  const { choices, range, hint, initial, fixed, tiles, capability, inputType, onChange } = options;
  const row = text("div", "", "setting-row");
  const inputs = [];
  function commit(value) {
    if (onChange) onChange(value);
    else saveStudioSettings({ action: "save", changes: { [key]: value } });
  }
  if (tiles) {
    const choicesGroup = text("fieldset", "", "settings-choices");
    choicesGroup.append(text("legend", label));
    const cards = text("div", "", "settings-choice-list");
    for (const [value, caption] of choices) {
      const option = text("label", "", "settings-theme");
      const input = document.createElement("input");
      input.type = "radio";
      input.name = key;
      input.value = value;
      input.addEventListener("change", () => { if (input.checked) commit(value); });
      const swatch = text("span", "", "settings-swatch");
      swatch.dataset.palette = value;
      option.append(input, swatch, text("span", caption));
      cards.append(option);
      inputs.push(input);
    }
    choicesGroup.append(cards);
    row.append(choicesGroup);
  } else {
    const input = document.createElement(choices ? "select" : "input");
    input.id = "setting-" + key;
    const caption = text("label", label);
    caption.htmlFor = input.id;
    inputs.push(input);
    let readout;
    if (choices) {
      for (const [value, name] of choices) input.add(new Option(name, value));
    } else if (range) {
      input.type = "range";
      [input.min, input.max] = range;
      readout = text("span", "", "settings-range-value");
      caption.append(readout);
      input.addEventListener("input", () => paintSettingsRange(input, readout, key, input.value, range[2]));
    } else if (inputType === "time") {
      input.type = "time";
      input.required = true;
    } else {
      input.type = typeof initial === "string" ? "text" : "checkbox";
      if (input.type === "text") {
        input.readOnly = Boolean(fixed);
        if (!fixed) input.maxLength = 40;
      } else {
        row.classList.add("setting-toggle");
        input.setAttribute("role", "switch");
      }
    }
    input.addEventListener("change", () => commit(input.type === "checkbox" ? input.checked
      : range ? input.valueAsNumber : input.value));
    row.append(caption);
    if (input.type === "checkbox") {
      const control = text("span", "", "settings-switch");
      const face = text("span", "", "settings-switch-face");
      face.setAttribute("aria-hidden", "true");
      face.append(text("span", "", "settings-switch-track"), text("span", "", "settings-switch-state"));
      control.append(input, face);
      row.append(control);
    } else row.append(input);
    if (readout) row.readout = readout;
  }
  if (hint) {
    const detail = text("p", hint, "settings-hint");
    detail.id = "setting-hint-" + key;
    row.append(detail);
    for (const input of inputs) input.setAttribute("aria-describedby", detail.id);
  }
  settingsControls.set(key, { inputs, row, initial, fixed, range, capability });
  return row;
}

const pairingManaged = "Managed by the service configuration.";
const noFeed = "No release feed is configured.";
const noProvider = "Unavailable in this installation.";
const unavailable = (key, label, hint, options = {}) => settingRow(key, label, { ...options, fixed: true, hint });

for (const [key, title, icon] of settingsSections) {
  const link = text("a", "");
  const image = document.createElement("img");
  image.src = "/brand/" + icon + ".svg";
  image.alt = "";
  link.href = "#settings/" + key;
  link.append(image, text("span", title));
  if (key === "developer") {
    const flag = text("small", "On", "settings-flag");
    flag.id = "settings-developer-flag";
    flag.hidden = true;
    link.append(flag);
  }
  link.addEventListener("click", () => {
    if (settingsSearch.value) {
      settingsSearch.value = "";
      if (location.hash === link.hash) showSettingsPanels();
    }
  });
  settingsNav.append(link);
  const panel = text("section", "", "card settings-panel");
  const head = text("div", "", "section-header");
  const heading = text("h3", title);
  heading.id = "settings-" + key + "-heading";
  panel.setAttribute("aria-labelledby", heading.id);
  head.append(heading);
  const body = text("div", "", "settings-panel-body");
  panel.append(head, body);
  if (key !== "about") {
    const reset = settingsButton("Reset this section to defaults", () => saveStudioSettings({ action: "reset", section: key }));
    reset.className = "settings-reset";
    panel.append(reset);
  }
  panel.hidden = true;
  settingsContent.append(panel);
  settingsPanels.set(key, { panel, body, link, title });
}

settingsGroup("appearance", "Theme",
  settingRow("theme", "Studio colour scheme", { tiles: true, choices: [
    ["system", "Auto"], ["dark", "Night ops"], ["light", "Daylight"], ["contrast", "High contrast"],
  ], hint: "Auto follows your system. These colours apply to the Studio interface." }));
settingsGroup("appearance", "Regional preferences",
  settingRow("density", "Density", { choices: [["comfortable", "Comfortable"], ["compact", "Compact"]] }),
  settingRow("language", "Language", { choices: [["en", "English"]], hint: "English is the available interface language." }),
  settingRow("units", "Temperature units", { choices: [["metric", "Metric"], ["imperial", "Imperial"]],
    hint: "Applies to temperature readings on Data sources. Canvas widgets keep their configured units." }),
  settingRow("time_format", "Time format", { choices: [["24", "24-hour"], ["12", "12-hour"]] }));
settingsGroup("appearance", "Editor and accessibility",
  settingRow("reduce_motion", "Reduce motion"),
  settingRow("show_canvas_grid", "Show canvas grid by default", { hint: "Applies to new canvases." }),
  settingRow("mark_example_data", "Mark example data in editors"));

settingsGroup("general", "Startup",
  settingRow("start_with_os", "Start with the operating system", {
    capability: "desktop", onChange: requestStartup,
    hint: "Approve a startup change from the Browser Studio tray on the Windows host.",
  }),
  settingRow("start_minimized", "Start minimised to tray", { capability: "desktop",
    hint: "Applies the next time you launch Studio with studio.cmd." }),
  settingRow("keep_in_tray", "Keep tray companion open after Studio closes", { capability: "desktop",
    hint: "Controls whether the tray companion stays open after the last unlocked Studio tab closes. Closing Browser Studio leaves the Windows service and both AX206 dashboards running." }),
  settingRow("restore_dashboards", "Restore last dashboards on start", {
    hint: "Applies on the next service start. Starting with this off clears active assignments from the service session.",
  }));
const generalStorage = settingsGroup("general", "Updates and storage",
  unavailable("update_channel", "Update channel", noFeed, { choices: [["stable", "Stable"], ["beta", "Beta"]], initial: "stable" }),
  unavailable("download_updates", "Download updates automatically", noFeed),
  settingRow("library_profile", "Library folder name", { initial: "default",
    hint: "Use default or enter a name to open or create a folder in the service library. Applies on the next service start." }));
const libraryFolderStatus = text("p", "", "settings-hint settings-library-status");
generalStorage.append(libraryFolderStatus);
const startupNote = text("p", "", "settings-hint");
startupNote.setAttribute("role", "status");
settingsControls.get("start_with_os").row.append(startupNote);

settingsGroup("displays", "Output",
  settingRow("default_backlight", "Default backlight", { range: [-1, 100, "%"],
    hint: "Applies to local AX206 panels. Brightness overrides in Displays take priority. At the far left, Per display uses the saved panel brightness." }),
  settingRow("frame_rate_cap", "Frame rate cap", { range: [1, 30, "FPS"],
    hint: "Maximum scheduled dashboard output rate. Rendering and transfers can run slower. Sensor readings keep their own refresh rate." }),
  settingRow("dim_after_minutes", "Dim when idle after", { range: [0, 60, "min"],
    hint: "0 disables dimming. Caps local AX206 brightness at 25% after Windows console inactivity. Keep the Studio tray running if Windows does not supply the idle reading directly." }),
  settingRow("sleep_behavior", "When the computer sleeps", {
    choices: [["clock", "Show ‘Sleeping since’"], ["off", "Turn off"], ["keep", "Keep current dashboard"]],
    capability: "sleep_available",
    hint: "Sends the local date and time before Windows sleeps. The image stays visible if the panel retains USB power. Turn off sends a black frame. Dashboards resume when Windows wakes." }),
  settingRow("shutdown_timestamp", "Show ‘Shut down since’", { capability: "shutdown_available",
    hint: "On Windows shutdown, sends the local date and time if USB is still available. The image can stay visible on powered USB ports." }));
settingsGroup("displays", "USB behaviour",
  settingRow("reconnect_displays", "Reconnect displays automatically", { hint: "Retry assigned displays when the engine finds them again." }),
  settingRow("changed_frames_only", "Only send changed frames", {
    hint: "Reduces USB writes to local AX206 panels. A periodic full write checks the connection.",
  }));
settingsGroup("displays", "Night schedule",
  settingRow("night_schedule", "Enable night schedule", {
    hint: "Uses the service host’s local time. If the end is earlier than the start, the schedule runs overnight. Equal times leave it inactive." }),
  settingRow("night_start", "Start time", { inputType: "time" }),
  settingRow("night_end", "End time", { inputType: "time" }),
  settingRow("night_brightness_cap", "Brightness cap", { range: [0, 100, "%"],
    hint: "Caps local AX206 brightness during the schedule. Lower panel or idle brightness still applies." }));
const displayPowerNote = text("p", "", "settings-hint");
displayPowerNote.setAttribute("role", "status");
settingsPanels.get("displays").body.append(displayPowerNote);

settingsGroup("privacy", "Network and reporting",
  settingRow("allow_remote_sources", "Allow remote API sources", {
    hint: "Controls Weather requests and location search. Paired agent connections are managed separately.",
  }),
  unavailable("send_usage_statistics", "Send anonymous usage statistics", "Studio has no usage reporting service."),
  unavailable("send_crash_reports", "Send crash reports", "Studio has no crash reporting service."),
  settingRow("proxy_mode", "Proxy", { choices: [["system", "System proxy"], ["none", "Direct connection"]],
    hint: "Applies to Weather requests. A custom proxy can be configured at the operating-system level." }),
  unavailable("host_agent_port", "Host agent port", "Local agent runs in-process. Remote pairing is managed by the service.", { initial: "In-process" }));
const privacyActions = settingsGroup("privacy", "Local data");
privacyActions.append(text("p", "Stored secrets are managed by the service. The browser has no Studio cache to clear.", "settings-hint"));
privacyActions.append(settingsButton("Clear cache"), settingsButton("Remove all secrets"));

settingsGroup("logging", "Engine logging",
  settingRow("logging_level", "Log level", { choices: ["ERROR", "WARNING", "INFO", "DEBUG", "TRACE"].map((level) => [level, level]),
    hint: "DEBUG and TRACE require Developer mode and can produce large logs." }),
  unavailable("log_folder", "Log folder", pairingManaged, { initial: "" }),
  settingRow("max_file_mb", "Max file size", { range: [1, 50, "MB"], hint: "Applies on the next service start." }),
  settingRow("keep_days", "Keep logs for", { range: [1, 90, "days"], hint: "Applies on the next service start." }),
  settingRow("log_usb_traffic", "Log USB traffic", { hint: "Records local frame transfer sizes at Info level." }));
const logGroup = settingsGroup("logging", "Live tail");
const settingsTail = text("pre", "Loading log…", "settings-tail");
settingsTail.tabIndex = 0;
settingsTail.setAttribute("aria-label", "Engine log");
const logActions = text("div", "", "settings-actions");
logActions.append(settingsButton("Copy log", copySettingsLog));
logGroup.append(logActions, settingsTail);

settingsGroup("developer", "Developer mode",
  settingRow("developer_mode", "Developer mode", { hint: "Unlocks DEBUG and TRACE logging and preview diagnostics." }));
const devOff = text("p", "Turn on developer mode to show developer tools.", "settings-disabled-message");
settingsPanels.get("developer").body.append(devOff);
const developerGroups = [
  settingsGroup("developer", "Overlays",
    unavailable("show_fps", "FPS and frame time on device", noProvider),
    settingRow("highlight_redraw", "Highlight preview redraws", { hint: "Highlights the preview surface after a render." }),
    settingRow("widget_bounds", "Widget bounds in preview")),
  settingsGroup("developer", "Features and automation",
    unavailable("code_widgets", "Code-mode widgets", noProvider),
    unavailable("experimental", "Experimental features", noProvider),
    unavailable("virtual_displays", "Virtual displays", noProvider, { range: [0, 8, "displays"], initial: 0 }),
    unavailable("automation_api", "Local automation API", "The separate automation listener is unavailable."),
    unavailable("automation_endpoint", "Endpoint", noProvider, { initial: "Unavailable" }),
    unavailable("access_token", "Access token", "Browser access uses the service-provisioned access code.", { initial: "Unavailable" })),
  settingsGroup("developer", "Diagnostics"),
];
const devActions = text("div", "", "settings-actions");
devActions.append(settingsButton("Export diagnostic bundle", () => settingsReport("ax206-diagnostics.json")));
for (const caption of ["Open USB console", "Restart host agent", "Re-flash firmware"]) {
  devActions.append(settingsButton(caption));
}
developerGroups.at(-1).append(devActions, text("p", "The browser cannot open native tools or restart the host agent. Use the service manager to restart the engine.", "settings-hint"));

const aboutBody = settingsPanels.get("about").body;
const settingsFacts = text("dl", "", "settings-facts");
const aboutActions = text("div", "", "settings-actions");
const licences = document.createElement("details");
const licenceList = document.createElement("ul");
licences.append(text("summary", "Licences"), licenceList);
aboutActions.append(settingsButton("Check for updates"), settingsButton("Report a problem", () => settingsReport("ax206-problem-report.json")));
aboutBody.append(settingsFacts, aboutActions, text("p", noFeed + " A problem report downloads a file for you to share.", "settings-hint"), licences);

function applyStudioSettings(snapshot) {
  const announceTray = snapshot.desktop_available && !settingsSnapshot?.desktop_available;
  settingsSnapshot = snapshot;
  studioPreferences = snapshot.preferences;
  const root = document.documentElement;
  root.dataset.theme = studioPreferences.theme;
  root.dataset.density = studioPreferences.density;
  root.dataset.reduceMotion = studioPreferences.reduce_motion;
  root.lang = studioPreferences.language;
  syncSettingsControls();
  if (announceTray) trayPresence(true);
  document.dispatchEvent(new CustomEvent("studio-preferences", { detail: studioPreferences }));
}

function syncSettingsControls({ updateValues = true } = {}) {
  const prefs = settingsSnapshot?.preferences || {};
  for (const [key, { inputs, row, initial, fixed, range, capability }] of settingsControls) {
    if (key === "start_with_os") continue;
    const value = key === "logging_level" ? settingsSnapshot?.effective_logging_level
      : prefs[key] ?? settingsSnapshot?.[key] ?? initial;
    const nightTimeDisabled = (key === "night_start" || key === "night_end") && !prefs.night_schedule;
    for (const input of inputs) {
      input.disabled = (fixed && !input.readOnly) || settingsBusy || !settingsSnapshot || nightTimeDisabled ||
        (capability === "desktop" && !settingsSnapshot?.desktop_available) ||
        (capability && capability !== "desktop" && !status?.display_power?.[capability]);
      if (key === "logging_level") {
        for (const option of input.options) {
          option.disabled = !prefs.developer_mode && (option.value === "DEBUG" || option.value === "TRACE");
        }
      }
      if (!updateValues) continue;
      if (input.type === "radio") input.checked = value === input.value;
      else if (input.type === "checkbox") input.checked = Boolean(value);
      else input.value = value ?? "";
      if (range && value !== undefined) paintSettingsRange(input, row.readout, key, value, range[2]);
    }
  }
  paintStartup();
  libraryFolderStatus.textContent = settingsSnapshot ? "Active folder · " + settingsSnapshot.library_folder +
    (prefs.library_profile !== settingsSnapshot.active_library_profile ? " · Switch pending service restart." : "") : "";
  byId("settings-developer-flag").hidden = !prefs.developer_mode;
  devOff.hidden = Boolean(prefs.developer_mode);
  for (const group of developerGroups) group.hidden = !prefs.developer_mode;
  byId("settings-import").disabled = byId("settings-export").disabled = settingsBusy || !settingsSnapshot;
  for (const reset of settingsContent.querySelectorAll(".settings-reset")) reset.disabled = settingsBusy || !settingsSnapshot;
  showSettingsPanels();
}

function paintStartup() {
  const input = settingsControls.get("start_with_os").inputs[0];
  input.disabled = !startupState?.mode || Boolean(startupRequest) || settingsBusy;
  input.setAttribute("aria-describedby", "setting-hint-start_with_os settings-startup-status");
  input.checked = startupState?.pending?.enabled ?? (startupState?.mode === "automatic");
  startupNote.id = "settings-startup-status";
  const modes = { automatic: "Automatic", manual: "Manual", disabled: "Disabled" };
  const current = "Windows startup · " + (modes[startupState?.mode] || "Unavailable");
  const message = startupState?.pending ? current + " · Pending. Choose Apply Windows Startup Setting in the tray." : current;
  if (startupNote.textContent !== message) startupNote.textContent = message;
}

async function updateStartup(body) {
  if (!settingsSnapshot?.desktop_available || startupRequest) return;
  const generation = settingsSession;
  startupRequest = json("settings/startup", { body });
  paintStartup();
  try {
    const result = await startupRequest;
    if (generation === settingsSession) startupState = result;
  } catch (error) {
    if (generation === settingsSession && body) notice(settingsMessage, error.message, true);
  } finally {
    if (generation === settingsSession) {
      startupRequest = undefined;
      paintStartup();
    }
  }
}

function requestStartup(enabled) {
  return updateStartup({ enabled });
}

function trayPresence(open) {
  if (!token || !settingsSnapshot?.desktop_available) return;
  fetch("/api/v1/settings/presence", {
    method: "POST", cache: "no-store", keepalive: !open,
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
    body: JSON.stringify({ tab: trayTab, open, sequence: ++traySequence }),
    signal: open ? AbortSignal.timeout(5000) : undefined,
  }).catch(() => {});
}

setInterval(() => {
  if (!workspace.hidden) trayPresence(true);
}, 15000);
window.addEventListener("pagehide", () => trayPresence(false));
window.addEventListener("pageshow", () => { if (!workspace.hidden) trayPresence(true); });

function showSettingsPanels() {
  const query = settingsSearch.value.trim().toLowerCase();
  const chosen = settingsSection();
  let matches = 0;
  for (const [key, { panel, body, link, title }] of settingsPanels) {
    const titleMatch = title.toLowerCase().includes(query);
    let hasHit = titleMatch || key === "about" && body.textContent.toLowerCase().includes(query);
    for (const group of body.querySelectorAll(".settings-group")) {
      const groupMatch = titleMatch || [...group.children].some((child) =>
        !child.classList.contains("setting-row") && child.tagName !== "PRE" &&
        child.textContent.toLowerCase().includes(query));
      let groupHasHit = groupMatch;
      for (const row of group.querySelectorAll(".setting-row")) {
        const hit = groupMatch || row.textContent.toLowerCase().includes(query);
        row.hidden = !hit;
        groupHasHit ||= hit;
      }
      group.classList.toggle("settings-filtered", !groupHasHit);
      hasHit ||= groupHasHit && !group.hidden;
    }
    panel.hidden = !settingsSnapshot || (query ? !hasHit : key !== chosen);
    if (!panel.hidden) matches++;
    if (!query && key === chosen) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  byId("settings-empty").hidden = !settingsSnapshot || !query || matches > 0;
  if (settingsView() && !settingsPanels.get("logging").panel.hidden) refreshSettingsLog();
  if (settingsView() && !settingsPanels.get("about").panel.hidden && !settingsFacts.children.length) loadSettingsAbout();
}

async function loadStudioSettings() {
  if (settingsLoad) return settingsLoad;
  const generation = settingsSession;
  byId("settings-retry").hidden = true;
  settingsLoad = json("settings").then((snapshot) => {
    if (generation === settingsSession) applyStudioSettings(snapshot);
  }).catch((error) => {
    if (generation !== settingsSession) return;
    notice(settingsMessage, error.message, true);
    byId("settings-retry").hidden = false;
  }).finally(() => { if (generation === settingsSession) settingsLoad = undefined; });
  return settingsLoad;
}

async function saveStudioSettings(change) {
  if (settingsBusy || !settingsSnapshot) return;
  const generation = settingsSession;
  const focused = document.activeElement;
  const revision = settingsSnapshot.revision;
  settingsBusy = true;
  syncSettingsControls({ updateValues: false });
  notice(settingsMessage, "Saving preferences…");
  try {
    const snapshot = await json("settings", { body: { revision, ...change } });
    if (generation !== settingsSession) return;
    applyStudioSettings(snapshot);
    notice(settingsMessage, change.action === "reset" ? "Section reset to defaults."
      : change.action === "import" ? "Preferences imported." : "Preferences saved.");
  } catch (error) {
    if (generation !== settingsSession) return;
    if (error.status === 409) await loadStudioSettings();
    if (generation === settingsSession) notice(settingsMessage, error.message, true);
  } finally {
    if (generation === settingsSession) {
      settingsBusy = false;
      syncSettingsControls();
      if (settingsView() && document.activeElement === document.body && !focused.closest("[hidden]")) focused.focus();
    }
  }
}

function downloadSettings(filename, value) {
  const link = document.createElement("a");
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2) + "\n"], { type: "application/json" }));
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function copySettingsLog() {
  try {
    await navigator.clipboard.writeText(settingsTail.textContent);
    notice(settingsMessage, "Log copied.");
  } catch {
    notice(settingsMessage, "Clipboard unavailable. Select the text to copy it.", true);
  }
}

async function refreshSettingsLog() {
  if (settingsLogRequest) return;
  const generation = settingsSession;
  settingsLogRequest = json("settings/log");
  try {
    const { lines } = await settingsLogRequest;
    if (generation !== settingsSession) return;
    const tail = lines.join("\n") || "No engine log entries yet.";
    if (settingsTail.textContent !== tail) {
      const follow = settingsTail.scrollHeight - settingsTail.scrollTop - settingsTail.clientHeight < 16;
      settingsTail.textContent = tail;
      if (follow) settingsTail.scrollTop = settingsTail.scrollHeight;
    }
  } catch (error) {
    if (generation === settingsSession) settingsTail.textContent = error.message;
  } finally {
    if (generation === settingsSession) settingsLogRequest = undefined;
  }
}

async function loadSettingsAbout() {
  if (settingsAboutRequest) return;
  const generation = settingsSession;
  settingsAboutRequest = json("settings/about");
  try {
    const { facts, licences: entries } = await settingsAboutRequest;
    if (generation !== settingsSession) return;
    for (const [key, caption] of Object.entries({
      version: "Version", build: "Build", platform: "Platform", host_agent: "Host agent",
      usb_driver: "USB driver", sensor_provider: "Sensor provider",
    })) {
      const item = text("div", "");
      item.append(text("dt", caption), text("dd", facts[key]));
      settingsFacts.append(item);
    }
    licenceList.replaceChildren(...entries.map((entry) => text("li", entry)));
  } catch (error) {
    if (generation === settingsSession) notice(settingsMessage, error.message, true);
  } finally {
    if (generation === settingsSession) settingsAboutRequest = undefined;
  }
}

async function settingsReport(filename) {
  try {
    const [about, preferences] = await Promise.all([json("settings/about"), json("settings/export")]);
    downloadSettings(filename, { format: "ax206-browser-diagnostics", version: 1, about: about.facts,
      preferences: preferences.preferences });
    notice(settingsMessage, "Diagnostic report downloaded.");
  } catch (error) {
    notice(settingsMessage, error.message, true);
  }
}

byId("settings-import").addEventListener("click", () => byId("settings-file").click());
byId("settings-file").addEventListener("change", async (event) => {
  const [file] = event.target.files;
  event.target.value = "";
  if (!file) return;
  try {
    if (file.size > 7000) throw new Error("Choose a browser settings export smaller than 7 KB.");
    const imported = JSON.parse(await file.text());
    if (window.confirm("Replace your current Browser Studio preferences with this file?")) {
      await saveStudioSettings({ action: "import", document: imported });
    }
  } catch (error) {
    notice(settingsMessage, error instanceof SyntaxError ? "Choose a valid JSON settings file." : error.message, true);
  }
});
byId("settings-export").addEventListener("click", async () => {
  try {
    downloadSettings("ax206-browser-settings.json", await json("settings/export"));
    notice(settingsMessage, "Preferences exported.");
  } catch (error) {
    notice(settingsMessage, error.message, true);
  }
});
byId("settings-retry").addEventListener("click", loadStudioSettings);
settingsSearch.addEventListener("input", showSettingsPanels);
document.addEventListener("studio-settings-loaded", ({ detail }) => applyStudioSettings(detail));
document.addEventListener("studio-status", ({ detail }) => {
  const power = detail.display_power;
  if (!power) return;
  const modes = { normal: "Normal brightness", idle: "Idle dimming active", night: "Night schedule active",
    "sleep-clock": "Showing when Windows went to sleep", "sleep-off": "Sleep blanking", "sleep-keep": "Holding the last frame",
    "shutdown-clock": "Showing when Windows shut down", "shutdown-keep": "Holding the last frame" };
  const message = modes[power.mode] + (power.idle_available ? "" : " · Windows console idle reading unavailable");
  if (displayPowerNote.textContent !== message) displayPowerNote.textContent = message;
  for (const key of ["sleep_behavior", "shutdown_timestamp"]) {
    const { inputs: [input], capability } = settingsControls.get(key);
    input.disabled = settingsBusy || !settingsSnapshot || !power[capability];
  }
});
document.addEventListener("studio-view", ({ detail }) => {
  if (detail !== "settings-title") return;
  if (!settingsSnapshot) loadStudioSettings();
  showSettingsPanels();
  if (settingsSection() === "general") updateStartup();
});
setInterval(() => {
  if (settingsView() && !settingsPanels.get("logging").panel.hidden) refreshSettingsLog();
  if (settingsView() && !settingsPanels.get("general").panel.hidden) updateStartup();
}, 2500);
document.addEventListener("studio-locked", () => {
  settingsSession++;
  settingsSnapshot = settingsLoad = settingsLogRequest = settingsAboutRequest = undefined;
  startupState = startupRequest = undefined;
  settingsBusy = false;
  settingsFacts.replaceChildren();
  licenceList.replaceChildren();
  settingsTail.textContent = "Loading log…";
  notice(settingsMessage, "");
  syncSettingsControls();
});
syncSettingsControls();
