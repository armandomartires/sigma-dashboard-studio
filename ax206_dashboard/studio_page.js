const byId = (id) => document.getElementById(id);
const access = byId("access");
const workspace = byId("workspace");
const design = byId("design");
const target = byId("target");
const picture = byId("preview");
let token = sessionStorage.getItem("ax206-studio-session");
let status;
let busy = false;
let connected = false;
let previewRequest;
let previewUrl;
let studioPreferences = {};
const mosaicSelection = new Set();
let mosaicMergeLayouts = {};
const mergeDisplays = byId("merge-displays");

function eligibleForMosaic(panel) {
  return panel.mosaic_eligible;
}

function updateMosaicSelection() {
  const count = mosaicSelection.size;
  const counts = Object.keys(mosaicMergeLayouts).map(Number);
  const maximum = Math.max(0, ...counts);
  const canMerge = Boolean(mosaicMergeLayouts[count]);
  const label = canMerge ? `Merge ${count} into Mosaic`
    : maximum ? `Select ${Math.min(...counts)}–${maximum} to merge` : "Merge into Mosaic";
  if (mergeDisplays.textContent !== label) mergeDisplays.textContent = label;
  mergeDisplays.disabled = !connected || !canMerge;
  const countLabel = byId("mosaic-selected-count");
  if (countLabel.textContent !== String(count)) countLabel.textContent = count;
  for (const control of byId("panels").querySelectorAll("[data-include-mosaic]")) {
    control.checked = mosaicSelection.has(control.dataset.includeMosaic);
    control.disabled = !connected || control.dataset.eligible !== "true" || (!control.checked && count >= maximum);
    control.closest(".display-card").dataset.mosaicSelected = control.checked;
  }
}

class RequestError extends Error {
  constructor(statusCode, detail) {
    super(detail?.message || "Studio did not complete the request.");
    this.status = statusCode;
    this.code = detail?.code;
  }
}

async function request(path, { body, key, signal = AbortSignal.timeout(6500) } = {}) {
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (body) headers.set("Content-Type", "application/json");
  if (key) headers.set("Idempotency-Key", key);
  const response = await fetch(`/api/v1/${path}`, {
    method: body ? "POST" : "GET",
    headers,
    body: body ? JSON.stringify(body) : undefined,
    signal,
    cache: "no-store",
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new RequestError(response.status, payload.error);
  }
  return response;
}

async function json(path, options) {
  return (await request(path, options)).json();
}

function notice(element, message, error = false) {
  element.textContent = message;
  element.dataset.error = error;
}

function connection(label, online) {
  connected = online;
  byId("connection").textContent = label;
  byId("connection").dataset.state = online ? "online" : "offline";
  buttons();
}

function buttons() {
  byId("push").disabled = busy || !connected || !design.value || !target.value;
  byId("stop").disabled = busy || !connected || !status?.panels.some((panel) => panel.assignment);
  byId("refresh-displays").disabled = refreshingDisplays || !connected;
  byId("add-screen-overlay").disabled = busy || !connected;
  byId("confirm-screen-overlay").disabled = busy || !connected || !byId("screen-overlay-monitor").value;
  updateMosaicSelection();
  for (const control of byId("panels").querySelectorAll("[data-remove-display]")) {
    control.setAttribute("aria-disabled", busy || !connected);
  }
  for (const control of byId("panels").querySelectorAll("[data-identify-display]")) {
    control.setAttribute("aria-disabled", busy || !connected || control.dataset.available !== "true");
  }
  for (const control of byId("panels").querySelectorAll("[data-reconnect-display]")) {
    control.disabled = busy || !connected || control.dataset.enabled === "false";
  }
  for (const control of byId("panels").querySelectorAll("[data-display-setting]")) {
    control.disabled = !connected || control.dataset.attached === "false";
    control.setAttribute("aria-disabled", control.disabled || busy);
  }
  for (const picker of byId("panels").querySelectorAll("[data-display-design]")) {
    picker.nextElementSibling.disabled = busy || !connected || !picker.value;
  }
}

function setOptions(select, rows, placeholder) {
  const entries = [["", placeholder], ...rows];
  if (entries.length === select.length && entries.every(([value, label], index) => {
    return select.options[index].value === value && select.options[index].textContent === label;
  })) return;
  const previous = select.value;
  select.replaceChildren(...entries.map(([value, label]) => new Option(label, value)));
  if (entries.some(([value]) => value === previous)) select.value = previous;
}

function text(tag, value, className) {
  const node = document.createElement(tag);
  node.textContent = value;
  if (className) node.className = className;
  return node;
}

function localTime(value) {
  return new Date(value).toLocaleTimeString(undefined, { hourCycle: studioPreferences.time_format === "12" ? "h12" : "h23" });
}

const navigation = byId("studio-navigation");
const navToggle = byId("nav-toggle");
const views = [...workspace.querySelectorAll("[data-studio-view]")];

function showView(focus = false) {
  if (workspace.hidden) return;
  const fragment = location.hash.slice(1);
  const destination = fragment === "plugin-settings" ? "telemetry-title"
    : fragment.startsWith("settings/") ? "settings-title" : fragment;
  const selected = views.find((view) => view.dataset.studioView === destination) || views[0];
  for (const view of views) view.hidden = view !== selected;
  for (const link of navigation.querySelectorAll("a")) {
    if (link.hash === `#${selected.dataset.studioView}`) {
      link.setAttribute("aria-current", "page");
      byId("studio-location").textContent = link.querySelector("span").textContent;
    } else {
      link.removeAttribute("aria-current");
    }
  }
  if (fragment === "plugin-settings") byId("plugin-settings").open = true;
  const heading = byId(selected.dataset.studioView);
  if (focus) {
    if (fragment === "plugin-settings") {
      byId("plugin-settings").querySelector("summary").focus();
    } else {
      heading.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
  }
  document.dispatchEvent(new CustomEvent("studio-view", { detail: selected.dataset.studioView }));
}

navToggle.addEventListener("click", () => {
  const expanded = navToggle.getAttribute("aria-expanded") === "false";
  navToggle.setAttribute("aria-expanded", expanded);
  navToggle.setAttribute("aria-label", expanded ? "Hide navigation labels" : "Show navigation labels");
});
window.addEventListener("hashchange", () => showView(true));
navigation.addEventListener("click", (event) => {
  const link = event.target.closest("a");
  if (link?.hash === location.hash && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
    event.preventDefault();
    showView(true);
  }
});

const displayCards = new Map();
let displayPreviewQueue = Promise.resolve();
let refreshingDisplays = false;
let savedDisplayMosaics;

function deviceLink(label, destination, selection) {
  const link = text("a", label);
  link.href = `#${destination}`;
  link.addEventListener("click", (event) => {
    if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) selection();
  });
  return link;
}

function displayPreview(panel, screen) {
  const caption = text("span", panel.overlay?.enabled === false ? "Overlay disabled" : !panel.attached ? "No signal" :
    panel.assignment ? "Rendering preview…" : "No dashboard assigned");
  screen.replaceChildren(caption);
  if (!panel.attached || !panel.assignment) return;
  const { agent_id, driver, device_key } = panel.display_ref;
  const query = new URLSearchParams({ agent_id, driver, device_key });
  displayPreviewQueue = displayPreviewQueue.then(async () => {
    if (!caption.isConnected) return;
    let url;
    try {
      const response = await request(`display-preview?${query}`);
      if (!caption.isConnected) return;
      url = URL.createObjectURL(await response.blob());
      const image = new Image();
      image.alt = `Assigned dashboard preview for ${panel.name}`;
      image.src = url;
      await image.decode();
      caption.replaceWith(image);
    } catch {
      caption.textContent = "Preview unavailable";
    } finally {
      if (url) URL.revokeObjectURL(url);
    }
  });
}

const displayRotations = { 0: "Landscape", 90: "Portrait", 180: "Landscape flipped", 270: "Portrait flipped", 360: "Landscape flipped" };

function displaySettings(panel) {
  const settings = text("div", "", "display-settings");
  function add(label, field, control, reflect = () => {}) {
    control.value = panel[field];
    control.dataset.displaySetting = field;
    control.dataset.attached = panel.attached;
    control.setAttribute("aria-label", `${label} for ${panel.name}`);
    control.addEventListener("change", async () => {
      if (Number(control.value) !== panel[field]) {
        await command("configure-display", panel, { [field]: Number(control.value) });
      }
      if (control.isConnected) {
        control.value = panel[field];
        reflect();
      }
    });
    const row = text("label", "", "display-setting");
    const caption = text("span", label, "display-caption");
    row.append(caption, control);
    settings.append(row);
    return caption;
  }

  if (panel.backlight !== undefined) {
    if (panel.settings_editable) {
      const range = document.createElement("input");
      range.type = "range";
      range.min = 0;
      range.max = 100;
      const level = text("span", "", "display-level");
      level.setAttribute("aria-hidden", "true");
      const reflect = () => { level.textContent = `${range.value}%`; };
      add("Backlight", "backlight", range, reflect).append(level);
      reflect();
      range.addEventListener("input", reflect);
    } else {
      settings.append(text("p", `Backlight · ${panel.backlight}%`));
    }
  }
  if (panel.orientation !== undefined) {
    if (panel.settings_editable) {
      const select = document.createElement("select");
      for (const [angle, label] of Object.entries(displayRotations)) {
        if (angle === "360" && panel.orientation !== 360) continue;
        const option = new Option(`${angle}° · ${label}`, angle);
        option.disabled = panel.assignment === "mosaic" && (angle === "90" || angle === "270");
        select.add(option);
      }
      add("Orientation", "orientation", select);
      if (panel.assignment === "mosaic") {
        const help = text("small", "Mosaic requires landscape orientation.", "display-muted");
        help.id = `mosaic-orientation-${crypto.randomUUID()}`;
        settings.append(help);
        select.setAttribute("aria-describedby", help.id);
      }
    } else {
      settings.append(text("p", `Orientation · ${panel.orientation}° · ${displayRotations[panel.orientation] ?? "Custom"}`));
    }
  }
  return settings;
}

function overlaySettings(panel) {
  const settings = text("div", "", "display-settings");
  const legacyHelper = panel.overlay.available && panel.overlay.controls_version === 1;
  const supportsFullEdge = !panel.overlay.available || panel.overlay.controls_version >= 3;
  function add(label, field, control, content = control, initial = panel.overlay[field]) {
    const row = text("label", "", "display-setting");
    const caption = text("span", label, "display-caption");
    row.append(caption, content);
    settings.append(row);
    control.dataset.displaySetting = field;
    control.setAttribute("aria-label", `${label} for ${panel.display_ref.device_key}`);
    const read = () => control.type === "checkbox" ? control.checked
      : ["range", "number"].includes(control.type) ? control.valueAsNumber : control.value;
    function reflect() {
      if (control.type === "range") caption.textContent = `${label} · ${control.value}%`;
    }
    function reset() {
      if (control.type === "checkbox") control.checked = initial;
      else control.value = initial;
      reflect();
    }
    control.addEventListener("input", reflect);
    control.addEventListener("change", async () => {
      if (!control.reportValidity()) return;
      await command("configure-screen-overlay", panel, { [field]: read() });
      if (control.isConnected) reset();
    });
    reset();
    return row;
  }
  function addSwitch(label, field) {
    const toggle = document.createElement("input");
    toggle.type = "checkbox";
    toggle.setAttribute("role", "switch");
    const switchControl = text("span", "", "settings-switch");
    const face = text("span", "", "settings-switch-face");
    face.setAttribute("aria-hidden", "true");
    face.append(text("span", "", "settings-switch-track"), text("span", "", "settings-switch-state"));
    switchControl.append(toggle, face);
    add(label, field, toggle, switchControl).classList.add("overlay-switch");
    return toggle;
  }
  addSwitch("Show overlay", "enabled");
  const corner = document.createElement("select");
  for (const position of ["Top left", "Top center", "Top right", "Left center", "Right center",
    "Bottom left", "Bottom center", "Bottom right"]) {
    const option = new Option(position, position);
    option.disabled = legacyHelper && position.endsWith(" center");
    corner.add(option);
  }
  add("Position", "corner", corner);
  const fullEdge = panel.overlay.drawer_mode && panel.overlay.drawer_full_edge && !legacyHelper;
  if (fullEdge) {
    const screen = panel.overlay.screen;
    const edge = screen?.drawer_edge ?? panel.overlay.corner.split(" ")[0].toLowerCase();
    const side = edge === "left" || edge === "right";
    const fixedName = side ? "Height" : "Width";
    const fixed = panel.overlay.dock_size?.[side ? 1 : 0] ?? screen?.[side ? "height" : "width"];
    const maximum = screen?.[side ? "width" : "height"];
    const locked = text("div", "", "display-setting");
    const extent = panel.overlay.dock_size ? "Docked" : "Full monitor";
    locked.append(text("span", fixedName, "display-caption"),
      text("span", fixed ? `${fixed} px · ${extent} ${fixedName.toLowerCase()}` : "Monitor resolution unavailable"));
    settings.append(locked);

    const depth = document.createElement("input");
    depth.type = "number";
    depth.required = true;
    depth.min = 1;
    depth.max = maximum ?? 65535;
    depth.dataset.attached = Boolean(panel.overlay.available && maximum && panel.overlay.controls_version >= 4);
    const pixels = panel.overlay.drawer_depth ?? Math.round((side ? 480 : 320) * panel.overlay.size / 100);
    add(`${side ? "Width" : "Height"} (px)`, "drawer_depth", depth, depth, Math.min(Number(depth.max), pixels));
  }
  const ranges = fullEdge ? [] : [["Size", "size", 25, 300]];
  ranges.push(["Transparency", "transparency", 0, 70]);
  for (const [label, field, min, max] of ranges) {
    const range = document.createElement("input");
    range.type = "range";
    range.min = min;
    range.max = max;
    add(label, field, range);
  }
  addSwitch("Drawer mode", "drawer_mode").dataset.attached = !legacyHelper;
  if (panel.overlay.drawer_mode && !legacyHelper) {
    addSwitch("Full edge", "drawer_full_edge").dataset.attached = supportsFullEdge;
    settings.append(text("small", supportsFullEdge
      ? "Full edge spans the monitor height on the left or right, and the width at the top or bottom."
      : "Update the Windows overlay helper to use Full edge.", "display-muted"));
    if (fullEdge && panel.overlay.available && panel.overlay.controls_version < 4) {
      settings.append(text("small", "Update the Windows overlay helper to edit the drawer dimension in pixels.", "display-muted"));
    }
    if (fullEdge) {
      const supportsReservation = !panel.overlay.available || panel.overlay.controls_version >= 6;
      addSwitch("Reserve desktop space", "reserve_desktop_space").dataset.attached = supportsReservation;
      settings.append(text("small", supportsReservation
        ? "Reserves room for the open drawer. Tuck it to restore the work area. Drag the drawer’s inner grip to resize it."
        : "Update the Windows overlay helper to reserve desktop space.", "display-muted"));
    }
  }
  if (legacyHelper) settings.append(text("small", "Update the Windows overlay helper to use edge positions and drawer controls.", "display-muted"));
  else if (panel.overlay.drawer_mode) settings.append(text("small", "Hover over the overlay to tuck it to an edge. Click the edge handle to reopen it.", "display-muted"));
  if (!panel.overlay.available) settings.append(text("small", "Changes apply when the overlay helper reconnects.", "display-muted"));
  return settings;
}

function dashboardAssignment(panel) {
  const assignment = text("div", "", "display-assignment");
  const picker = document.createElement("select");
  picker.dataset.displayDesign = "";
  picker.setAttribute("aria-label", `Saved dashboard for ${panel.display_ref.device_key}`);
  setDisplayDesigns(picker);
  const assign = text("button", "Assign dashboard");
  assign.type = "button";
  assign.dataset.displayAssign = "";
  assign.setAttribute("aria-label", `Assign dashboard to ${panel.display_ref.device_key}`);
  picker.addEventListener("change", buttons);
  assign.addEventListener("click", () => command("push", panel, picker.value));
  assignment.append(picker, assign);
  return assignment;
}

function setDisplayDesigns(picker) {
  setOptions(picker, [...design.options].slice(1).map(option => [option.value, option.textContent]), "Choose a saved dashboard");
}

function createDisplayCard(panel, key, host) {
  const node = text("li", "", "card display-card");
  node.dataset.displayKey = key;
  const header = text("div", "", "section-header display-card-header");
  const heading = text("h3", panel.overlay ? `Screen overlay · ${panel.display_ref.device_key}` : panel.name);
  if (panel.overlay) heading.tabIndex = -1;
  header.append(heading, text("span", host, "display-caption"));
  const state = text("div", "", "display-card-state");
  const badge = text("span", panel.overlay?.enabled === false ? "Disabled" : panel.attached ? "Connected" : "Offline", "panel-state");
  badge.dataset.attached = panel.attached;
  const mode = { dashboard: "Dashboard assigned", mosaic: "Mosaic assigned" }[panel.assignment] || "Unassigned";
  state.append(badge, text("span", mode, "display-caption"));
  const frame = text("div", "", "display-frame");
  const screen = text("div", "", "display-screen");
  screen.dataset.portrait = panel.height > panel.width;
  const flash = text("div", panel.name, "display-screen display-flash");
  flash.dataset.portrait = screen.dataset.portrait;
  flash.hidden = true;
  flash.setAttribute("aria-hidden", "true");
  frame.append(screen, flash);
  displayPreview(panel, screen);

  const specs = text("dl", "", "display-specs");
  const isAx206 = panel.display_ref.driver === "ax206";
  const values = [
    [isAx206 ? "USB path" : "Device key", panel.display_ref.device_key],
    ["Resolution", panel.width && panel.height ? `${panel.width} × ${panel.height}` : "Unavailable"],
    ["Panel", isAx206 ? "AX206 · RGB565" : panel.display_ref.driver],
    ["Firmware", panel.firmware ?? "Unavailable"],
  ];
  for (const [label, value] of values) {
    const field = document.createElement("div");
    field.append(text("dt", label, "display-caption"), text("dd", value));
    if (label === "Firmware" && panel.firmware) field.title = "USB device release";
    specs.append(field);
  }
  const fps = text("dd", "");
  const rate = document.createElement("div");
  rate.append(text("dt", "FPS", "display-caption"), fps);
  specs.append(rate);
  const settings = panel.overlay ? overlaySettings(panel) : displaySettings(panel);
  const include = document.createElement("input");
  include.type = "checkbox";
  include.dataset.includeMosaic = key;
  include.dataset.eligible = eligibleForMosaic(panel);
  include.setAttribute("aria-label", `Include ${panel.name} in Mosaic`);
  include.addEventListener("change", () => {
    if (include.checked) mosaicSelection.add(key);
    else mosaicSelection.delete(key);
    updateMosaicSelection();
  });
  const selection = text("label", "", "toggle display-mosaic-selection");
  selection.append(include, text("span", "Include in Mosaic", "display-caption"));
  if (!eligibleForMosaic(panel)) selection.title = "Mosaic requires a connected landscape AX206";
  const error = text("p", "", "display-error warn");
  error.hidden = true;
  const identifyStatus = text("p", "", "display-identify-status");
  identifyStatus.setAttribute("role", "status");

  const actions = text("div", "", "display-card-actions");
  if (panel.attached || panel.overlay) {
    const link = deviceLink("Design", "designer-title", () => {
      const select = byId("designer-target");
      select.value = key;
      select.dispatchEvent(new Event("change"));
    });
    link.className = "display-design";
    link.setAttribute("aria-label", `Design for ${panel.name}`);
    actions.append(link);
  }
  const identify = text("button", "Identify");
  identify.type = "button";
  identify.dataset.identifyDisplay = key;
  identify.setAttribute("aria-label", `Identify ${panel.name}`);
  identify.addEventListener("click", () => {
    if (identify.getAttribute("aria-disabled") === "false") command("identify-display", panel);
  });
  const remove = text("button", panel.overlay ? "Remove overlay" : "Remove display");
  remove.type = "button";
  remove.dataset.removeDisplay = key;
  remove.setAttribute("aria-label", panel.overlay ? `Remove overlay for ${panel.display_ref.device_key}` : `Remove display ${panel.name}`);
  remove.addEventListener("click", () => {
    if (busy || !connected) return;
    const name = panel.overlay ? `the overlay for ${panel.display_ref.device_key}` : `“${panel.name}”`;
    if (window.confirm(`Remove ${name} from Studio? This stops its dashboard updates and clears its assignment.`)) {
      command("remove-display", panel);
    }
  });
  if (!panel.overlay) actions.append(identify);
  const reconnect = text("button", "Reconnect");
  reconnect.type = "button";
  reconnect.dataset.reconnectDisplay = key;
  reconnect.dataset.enabled = panel.overlay?.enabled !== false;
  reconnect.setAttribute("aria-label", `Reconnect ${panel.name}`);
  reconnect.addEventListener("click", () => command("reconnect-display", panel));
  actions.append(reconnect);
  actions.append(remove);
  node.append(header, state, frame, specs, settings, dashboardAssignment(panel));
  if (!panel.overlay) node.append(selection);
  node.append(error, actions, identifyStatus);
  return { node, screen, error, remove, identify, identifyStatus, flash, include, fps, reconnect };
}

function showIdentification(card, panel) {
  const phase = panel.identification?.phase;
  const active = phase === "queued" || phase === "flashing";
  card.identify.dataset.available = panel.identify_available && !active;
  card.identify.title = panel.identify_available ? "Flash this display briefly"
    : "Identify is available after a connected local AX206 receives a frame";
  card.flash.hidden = phase !== "flashing";
  const message = {
    queued: "Identify queued…", flashing: "Identifying…", restored: "Display restored.",
    failed: "Identify failed.", cancelled: "Identify cancelled.",
  }[phase] || "";
  if (card.identifyStatus.textContent !== message) {
    notice(card.identifyStatus, message, phase === "failed");
  }
}

function showDisplayActivity(agents, panels) {
  const rows = [...panels].filter((panel) => panel.last_write || panel.write_error)
    .sort((left, right) => (right.last_write || "").localeCompare(left.last_write || ""));
  const activity = rows.slice(0, 4).map((panel) => {
    const row = text("li", "");
    if (panel.last_write) {
      const timestamp = text("time", localTime(panel.last_write));
      timestamp.dateTime = panel.last_write;
      if (panel.write_error) timestamp.title = "Last successful write";
      row.append(timestamp);
    }
    row.append(text("span", `${panel.name} · ${panel.write_error || "Frame delivered"}`, panel.write_error ? "warn" : ""));
    return row;
  });
  for (const agent of agents) {
    const state = agent.revoked ? "Revoked" : agent.connected === false ? "Disconnected" : "Connected";
    const row = text("li", "");
    row.append(text("span", "Host", "display-caption"),
      text("span", `${agent.hostname || agent.agent_id || "Local agent"} · ${state}`));
    activity.push(row);
  }
  byId("display-activity").replaceChildren(...activity);
}

function showDisplayMosaics(arrangements = savedDisplayMosaics) {
  savedDisplayMosaics = arrangements;
  const message = byId("display-mosaic-message");
  const table = byId("display-mosaic-table");
  if (!arrangements) {
    table.hidden = true;
    message.hidden = false;
    message.textContent = "Saved mosaics are unavailable.";
    return;
  }
  const rows = arrangements.map(({ name, arrangement, size, slot_names: names }) => {
    const offline = names.filter((label, index) => label && !status?.panels.some((panel) =>
      panel.attached && JSON.stringify(panel.display_ref) === JSON.stringify(arrangement.slots[index]))).length;
    const active = status?.mosaic?.name === name && status.mosaic.size.join() === size.join() &&
      status.mosaic.slots.length === arrangement.slots.length &&
      status.mosaic.slots.every((slot, index) => slot.status === "empty" && !names[index] ||
        slot.status === "delivered" && JSON.stringify(slot.display_ref) === JSON.stringify(arrangement.slots[index]));
    return { name, layout: arrangement.layout_id.replace("x", " × "), size: size.join(" × "),
      displays: names.filter(Boolean).join(" · "), state: offline ? `${offline} offline` : active ? "Live" : "Saved" };
  });
  const signature = JSON.stringify(rows);
  if (signature !== showDisplayMosaics.signature) {
    showDisplayMosaics.signature = signature;
    byId("display-mosaics").replaceChildren(...rows.map(({ name, layout, size, displays, state }) => {
      const row = document.createElement("tr");
      const heading = document.createElement("th");
      heading.scope = "row";
      heading.append(deviceLink(name, "mosaic-title", () => {
        byId("mosaic-library").value = name;
        byId("mosaic-open").click();
      }));
      row.append(heading, text("td", layout), text("td", `${size} px`), text("td", displays), text("td", state));
      return row;
    }));
  }
  table.hidden = !rows.length;
  message.hidden = Boolean(rows.length);
  message.textContent = "No saved mosaics.";
}

function showStatus(next) {
  if (status?.epoch === next.epoch && status.cursor >= next.cursor) return;
  const previousEpoch = status?.epoch;
  const previousPowerMode = status?.display_power?.mode;
  const previousTarget = target.value;
  const previousPanel = status?.panels.find((panel) => JSON.stringify(panel.display_ref) === previousTarget);
  status = next;
  if (byId("screen-overlay-dialog").open) showOverlayMonitors();
  const agents = status.agents || [status.agent];
  const panels = status.panels;
  const inventory = byId("panels");
  const focused = document.activeElement;
  const focusedSetting = focused?.dataset.displaySetting;
  const focusedIdentify = focused?.dataset.identifyDisplay;
  const focusedInclude = focused?.dataset.includeMosaic;
  const focusedReconnect = focused?.dataset.reconnectDisplay;
  const focusedAssignment = ["[data-display-design]", "[data-display-assign]"].find(selector => focused?.matches(selector));
  const focusedDisplay = focused?.dataset.removeDisplay || focusedIdentify || focusedInclude || focusedReconnect ||
    ((focusedSetting || focusedAssignment) && focused.closest(".display-card")?.dataset.displayKey);
  byId("display-count").textContent = panels.filter((panel) => panel.attached).length;
  byId("display-total").textContent = ` / ${panels.length}`;
  byId("display-bus").textContent = panels.length && panels.every((panel) => panel.display_ref.driver === "ax206")
    ? "USB bus · AX206 · VID 1908 PID 0102" : "Display inventory";
  setOptions(target, panels.map((panel) => [JSON.stringify(panel.display_ref), panel.name]), "Choose a display");
  const keep = new Set();
  const eligible = new Set(panels.filter(eligibleForMosaic).map((panel) => JSON.stringify(panel.display_ref)));
  for (const key of mosaicSelection) if (!eligible.has(key)) mosaicSelection.delete(key);
  let index = 0;
  for (const panel of panels) {
    const key = JSON.stringify(panel.display_ref);
    keep.add(key);
    const host = agents.find((agent) => agent.agent_id === panel.display_ref.agent_id)?.hostname ||
      (panel.display_ref.agent_id === status.agent.agent_id ? "Local" : "Paired");
    const { write_error, fps, last_write: _lastWrite, identify_available: _canIdentify,
      identification: _identification, ...stablePanel } = panel;
    const signature = JSON.stringify([status.epoch, stablePanel, host]);
    let card = displayCards.get(key);
    if (card?.signature !== signature) {
      const selectedDesign = card?.node.querySelector("[data-display-design]")?.value;
      card?.node.remove();
      card = createDisplayCard(panel, key, host);
      const picker = card.node.querySelector("[data-display-design]");
      if (picker && selectedDesign && [...picker.options].some(option => option.value === selectedDesign)) picker.value = selectedDesign;
      card.signature = signature;
      displayCards.set(key, card);
    } else if (previousPowerMode !== status.display_power?.mode && panel.settings_editable && panel.attached && panel.assignment) {
      displayPreview(panel, card.screen);
    }
    card.error.textContent = write_error || "";
    card.error.hidden = !write_error;
    const reportedRate = typeof fps === "number" ? fps.toFixed(1) : "Unavailable";
    if (card.fps.textContent !== reportedRate) card.fps.textContent = reportedRate;
    showIdentification(card, panel);
    const atPosition = inventory.children[index];
    if (card.node !== atPosition) inventory.insertBefore(card.node, atPosition || null);
    index++;
  }
  for (const [key, card] of displayCards) {
    if (!keep.has(key)) {
      card.node.remove();
      displayCards.delete(key);
    }
  }
  inventory.querySelector(".display-empty")?.remove();
  if (!panels.length) inventory.append(text("li", "No saved displays.", "display-empty"));
  if (focusedDisplay && !inventory.contains(document.activeElement)) {
    const card = displayCards.get(focusedDisplay);
    const replacement = focusedAssignment ? card?.node.querySelector(focusedAssignment)
      : focusedSetting ? card?.node.querySelector(`[data-display-setting="${focusedSetting}"]`)
      : focusedIdentify ? card?.identify : focusedInclude ? card?.include : focusedReconnect ? card?.reconnect : card?.remove;
    ((replacement && !replacement.disabled) ? replacement : byId("output-title")).focus({ preventScroll: true });
  }
  showDisplayActivity(agents, panels);
  if (previousEpoch && previousEpoch !== status.epoch) savedDisplayMosaics = undefined;
  if (savedDisplayMosaics) showDisplayMosaics();
  const selectedPanel = panels.find((panel) => JSON.stringify(panel.display_ref) === target.value);
  if (target.value !== previousTarget || selectedPanel?.backlight !== previousPanel?.backlight ||
      selectedPanel?.orientation !== previousPanel?.orientation) updatePreview();
  document.dispatchEvent(new CustomEvent("studio-status", { detail: status }));
  buttons();
}

const sourceHost = byId("source-agent");
const sourceSearch = byId("source-search");
const sourceCatalog = byId("source-catalog");
const sourceOverview = byId("source-overview");
const sourceRows = new Map();
const sourcePluginNames = new Map([["system-monitor", "System Monitor"], ["weather", "Weather API"], ["basic", "System Info"]]);
let sourceCatalogSignature;
let selectedSourceKey = "";
let sourceSettingsKey = "";
let selectedSourceRef;
let usageRevision;
let usageRequest;
const sourceUsageList = byId("source-usage-list");
const sourceUsageStatus = byId("source-usage-status");
const sourceUsageCount = byId("source-usage-count");
const sourceUsageRetry = byId("source-usage-retry");

async function showSourceUsage() {
  usageRequest?.abort();
  if (!selectedSourceRef || workspace.hidden || byId("telemetry-title").closest(".telemetry").hidden) return;
  const controller = new AbortController();
  usageRequest = controller;
  usageRevision = `${status.epoch}/${status.revision}`;
  const { agent_id, plugin_id, source_id } = selectedSourceRef;
  sourceUsageList.replaceChildren();
  sourceUsageCount.textContent = "";
  sourceUsageRetry.hidden = true;
  notice(sourceUsageStatus, "Looking up dashboards…");
  try {
    const query = new URLSearchParams({ agent_id, plugin_id, source_id });
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(6500)]);
    const { dashboards } = await json(`sources/used-by?${query}`, { signal });
    if (controller.signal.aborted) return;
    for (const { kind, name, outputs, widgets } of dashboards) {
      const location = kind === "saved" ? "Saved canvas" : kind === "mosaic" ? "Pushed Mosaic" : "Pushed dashboard";
      const row = document.createElement("li");
      row.append(text("h4", name || outputs[0]), text("small", [location, ...(name ? outputs : [])].join(" · ")));
      const list = document.createElement("ul");
      list.setAttribute("role", "list");
      for (const { path, kind: widgetKind, bindings } of widgets) {
        const widget = text("li", path.join(" / "));
        const role = bindings.includes("secondary") ? (bindings.length === 2 ? "Primary and secondary" : "Secondary") : "";
        widget.append(text("small", [widgetKind, role].filter(Boolean).join(" · ")));
        list.append(widget);
      }
      row.append(list);
      sourceUsageList.append(row);
    }
    if (dashboards.length) {
      const count = dashboards.reduce((total, dashboard) => total + dashboard.widgets.length, 0);
      sourceUsageCount.textContent = `${count} ${count === 1 ? "widget" : "widgets"}`;
    }
    notice(sourceUsageStatus, dashboards.length ? "" : "No saved or pushed dashboard uses this source.");
  } catch {
    if (controller.signal.aborted) return;
    notice(sourceUsageStatus, "Dashboard usage could not be loaded.", true);
    sourceUsageRetry.hidden = false;
  }
}

sourceUsageRetry.addEventListener("click", showSourceUsage);
document.addEventListener("studio-view", showSourceUsage);
document.addEventListener("studio-status", () => {
  if (usageRevision !== `${status.epoch}/${status.revision}`) showSourceUsage();
});
document.addEventListener("studio-locked", () => {
  usageRequest?.abort();
  selectedSourceRef = undefined;
  sourceSettingsKey = "";
});

function chooseSource(key) {
  selectedSourceKey = key;
  if (latestSources) showSources(latestSources, !connected);
}

function sourceReading(source, forceStale) {
  const hasValue = source.value !== null && source.value !== undefined && source.value !== "";
  let { value, unit } = source;
  if (hasValue && studioPreferences.units === "imperial" && unit === "°C" && Number.isFinite(Number(value))) {
    value = Math.round((Number(value) * 1.8 + 32) * 10) / 10;
    unit = "°F";
  }
  const state = forceStale && hasValue ? "stale" : source.state;
  return {
    value: hasValue ? [value, unit].filter((part) => part !== "").join(" ") : "—",
    state: state === "fresh" ? "Live" : state === "stale" ? "Stale" : "Unavailable",
  };
}

function drawSourceTrend(detail, source, stale) {
  const points = stale ? [] : detail?.points || [];
  byId("source-trend-plot").hidden = !points.length;
  const empty = byId("source-trend-empty");
  empty.hidden = Boolean(points.length);
  empty.textContent = stale ? "Telemetry is stale."
    : detail ? "No numeric samples in the last 60 seconds." : "Waiting for diagnostics…";
  for (const [field, id] of [["hardware", "source-hardware"], ["path", "source-path"], ["provider", "source-provider"]]) {
    byId(id).textContent = detail?.[field] || "—";
  }
  if (!points.length) return;

  const fahrenheit = studioPreferences.units === "imperial" && source.unit === "°C";
  const unit = fahrenheit ? "°F" : source.unit;
  const values = points.map(([, value]) => fahrenheit ? value * 1.8 + 32 : value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const format = (value) => [new Intl.NumberFormat(undefined, { maximumSignificantDigits: 7 }).format(value), unit]
    .filter(Boolean).join(" ");
  byId("source-min").textContent = format(min);
  byId("source-max").textContent = format(max);
  const canvas = byId("source-trend");
  const context = canvas.getContext("2d");
  if (!context) return;
  canvas.setAttribute("aria-label", `Last 60 seconds, ${points.length} ${points.length === 1 ? "sample" : "samples"}.`);
  const palette = getComputedStyle(canvas);
  const width = canvas.width, height = canvas.height;
  context.clearRect(0, 0, width, height);
  context.lineWidth = 1;
  context.strokeStyle = palette.getPropertyValue("--line");
  context.beginPath();
  for (let quarter = 0; quarter <= 4; quarter++) {
    const x = 4 + quarter * (width - 8) / 4;
    context.moveTo(x, 0);
    context.lineTo(x, height);
  }
  context.stroke();
  const coordinates = points.map(([age], index) => [
    4 + (1 - age / 60) * (width - 8),
    min === max ? height / 2 : 5 + (max - values[index]) / (max - min) * (height - 10),
  ]);
  context.strokeStyle = context.fillStyle = palette.getPropertyValue("--accent");
  context.lineWidth = 2;
  context.beginPath();
  context.moveTo(...coordinates[0]);
  for (const point of coordinates.slice(1)) context.lineTo(...point);
  context.stroke();
  context.beginPath();
  context.arc(...coordinates.at(-1), 3, 0, Math.PI * 2);
  context.fill();
}

function showSourceCatalog(entries, showHosts) {
  const terms = sourceSearch.value.toLowerCase().trim().split(/\s+/);
  const matches = entries.filter(({ source, host, group, plugin }) => {
    const searchable = [source.label, source.source_ref.source_id, host, group, plugin].join(" ").toLowerCase();
    return terms.every((term) => searchable.includes(term));
  });
  const signature = JSON.stringify([Boolean(entries.length), matches.map(({ key, source, group, host }) =>
    [key, source.label, group, showHosts ? host : ""])]);
  if (signature !== sourceCatalogSignature) {
    const focusedKey = document.activeElement?.dataset.sourceKey;
    const groups = new Map();
    sourceRows.clear();
    for (const { key, source, group, host } of matches) {
      if (!groups.has(group)) groups.set(group, text("ul", "", "source-group"));
      const row = document.createElement("button");
      row.type = "button";
      row.dataset.sourceKey = key;
      row.setAttribute("aria-controls", "selected-source");
      const name = text("span", source.label);
      if (showHosts) name.append(text("small", host));
      const value = text("span", "", "source-row-value");
      row.append(name, value);
      row.addEventListener("click", () => chooseSource(key));
      const item = document.createElement("li");
      item.append(row);
      groups.get(group).append(item);
      sourceRows.set(key, { row, value });
    }
    sourceCatalog.replaceChildren(...[...groups].map(([group, list]) => {
      const section = document.createElement("section");
      section.append(text("h4", group), list);
      return section;
    }));
    if (!matches.length) sourceCatalog.append(text("p", entries.length ? "No sources match your search." : "No enabled sources."));
    sourceCatalogSignature = signature;
    if (focusedKey) (sourceRows.get(focusedKey)?.row || sourceOverview).focus({ preventScroll: true });
  }
  for (const { key, reading } of matches) {
    const { row, value } = sourceRows.get(key);
    const pressed = String(key === selectedSourceKey);
    if (row.getAttribute("aria-pressed") !== pressed) row.setAttribute("aria-pressed", pressed);
    const caption = reading.state === "Live" ? reading.value : reading.state;
    if (value.textContent !== caption) value.textContent = caption;
    if (value.dataset.state !== reading.state) value.dataset.state = reading.state;
  }
}

function agentLabels(agents) {
  const names = agents.map((agent) => agent.hostname || "This computer");
  return new Map(agents.map(({ agent_id }, index) => {
    const name = names[index];
    return [agent_id, names.indexOf(name) === names.lastIndexOf(name) ? name : `${name} · ${agent_id.slice(0, 8)}`];
  }));
}

let agentHealthSignature;
function showAgentHealth(agents, observedAt, offline) {
  const labels = agentLabels(agents);
  const rows = agents.map((agent) => {
    const local = agent.agent_id === status.agent.agent_id;
    const connection = agent.revoked ? "Revoked" : offline ? "Unknown"
      : local || agent.connected ? "Connected" : "Disconnected";
    const reported = local ? observedAt : agent.last_telemetry_at;
    return { id: agent.agent_id, name: labels.get(agent.agent_id), connection, reported };
  });
  const signature = JSON.stringify([rows, studioPreferences.time_format]);
  if (signature === agentHealthSignature) return;
  const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium",
    hourCycle: studioPreferences.time_format === "12" ? "h12" : "h23" });
  byId("source-health-list").replaceChildren(...rows.map(({ id, name, connection, reported }) => {
    const row = document.createElement("li");
    row.dataset.agentId = id;
    const heading = text("div", "", "source-health-heading");
    const badge = text("span", connection);
    badge.dataset.connected = connection === "Connected";
    heading.append(text("h4", name), badge);
    const validTime = reported && Number.isFinite(Date.parse(reported));
    const lastReport = text("small", "Last telemetry · ");
    if (validTime) {
      const time = text("time", dateFormat.format(new Date(reported)));
      time.dateTime = reported;
      lastReport.append(time);
    } else {
      lastReport.append(connection === "Revoked" ? "No report available" : "No report since service start");
    }
    row.append(heading, lastReport);
    return row;
  }));
  agentHealthSignature = signature;
}

function showSources(readings, forceStale = false) {
  const inventory = status.agents || [status.agent];
  const telemetryHosts = new Set(readings.sources.map(({ source_ref }) => source_ref.agent_id));
  const agents = inventory.filter((agent) => agent.agent_id === status.agent.agent_id ||
    (agent.connected && !agent.revoked && telemetryHosts.has(agent.agent_id)));
  const hostNames = agentLabels(agents);
  setOptions(sourceHost, [...hostNames], "All hosts");
  showAgentHealth(inventory, readings.observed_at, forceStale);
  const entries = readings.sources
    .filter(({ source_ref }) => hostNames.has(source_ref.agent_id) &&
      (!sourceHost.value || source_ref.agent_id === sourceHost.value))
    .map((source) => {
      const { plugin_id, agent_id } = source.source_ref;
      const plugin = sourcePluginNames.get(plugin_id) || plugin_id.replaceAll("-", " ");
      return {
        key: sourceKey(source.source_ref), source, plugin, group: source.group || plugin,
        host: hostNames.get(agent_id), reading: sourceReading(source, forceStale),
      };
    });
  const selected = entries.find(({ key }) => key === selectedSourceKey);
  if (!selected) selectedSourceKey = "";
  const showHosts = !sourceHost.value && new Set(entries.map(({ source }) => source.source_ref.agent_id)).size > 1;
  showSourceCatalog(entries, showHosts);
  sourceOverview.setAttribute("aria-pressed", String(!selected));
  byId("source-readings").hidden = Boolean(selected);
  byId("selected-source").hidden = !selected;
  byId("source-usage").hidden = !selected;
  const settingsKey = selected ? JSON.stringify([selected.key, selected.source.field_id]) : "";
  if (settingsKey !== sourceSettingsKey) {
    sourceSettingsKey = settingsKey;
    selectedSourceRef = selected?.source.source_ref;
    showSourceUsage();
    document.dispatchEvent(new CustomEvent("studio-source-selected", { detail: selected?.source }));
  }
  if (selected) {
    const { source, host, reading } = selected;
    const observed = source.observed_at || (source.source_ref.agent_id === status.agent.agent_id ? readings.observed_at : null);
    byId("selected-source-title").textContent = source.label;
    byId("selected-source-host").textContent = host;
    byId("selected-source-value").textContent = reading.value;
    byId("selected-source-state").textContent = reading.state;
    byId("selected-source-time").textContent = observed ? localTime(observed) : "—";
    const detail = readings.diagnostics;
    drawSourceTrend(detail && sourceKey(detail.source_ref) === selected.key ? detail : null, source,
      forceStale || reading.state === "Stale");
    return;
  }
  const rows = entries.map(({ source, reading, host }) => {
    const row = document.createElement("div");
    const value = text("dd", reading.value);
    if (reading.state !== "Live") value.append(text("small", reading.state));
    row.append(text("dt", showHosts ? `${source.label} · ${host}` : source.label), value);
    return row;
  });
  byId("sample-time").textContent = readings.observed_at ? `Sampled ${localTime(readings.observed_at)}` : "";
  byId("sources").replaceChildren(...rows.slice(0, 8));
  byId("more-sources").replaceChildren(...rows.slice(8));
  byId("source-details").hidden = rows.length <= 8;
  byId("source-readings-empty").hidden = Boolean(rows.length);
}

async function listDesigns() {
  const { designs } = await json("designs");
  const previous = design.value;
  setOptions(design, designs.map((entry) => [entry.id, entry.name]), "Choose a design");
  for (const picker of byId("panels").querySelectorAll("[data-display-design]")) setDisplayDesigns(picker);
  if (previous !== design.value) updatePreview();
  buttons();
}

async function updatePreview() {
  previewRequest?.abort();
  const controller = new AbortController();
  previewRequest = controller;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = undefined;
  picture.hidden = true;
  picture.removeAttribute("src");
  const label = byId("preview-status");
  label.hidden = false;
  label.textContent = "Choose a saved design and a display.";
  if (!design.value || !target.value) return;
  label.textContent = "Rendering preview…";
  const reference = JSON.parse(target.value);
  const params = new URLSearchParams({ design_id: design.value, device_key: reference.device_key,
    agent_id: reference.agent_id, driver: reference.driver });
  const timeout = setTimeout(() => controller.abort(), 6500);
  try {
    const result = await request(`preview?${params}`, { signal: controller.signal });
    const image = await result.blob();
    if (previewRequest !== controller) return;
    previewUrl = URL.createObjectURL(image);
    picture.src = previewUrl;
    picture.hidden = false;
    label.hidden = true;
  } catch (error) {
    if (previewRequest === controller) label.textContent = error instanceof RequestError ? error.message : "Preview unavailable.";
  } finally {
    clearTimeout(timeout);
  }
}

function lock(message = "") {
  token = null;
  status = undefined;
  mosaicSelection.clear();
  savedDisplayMosaics = undefined;
  displayCards.clear();
  byId("panels").replaceChildren();
  sessionStorage.removeItem("ax206-studio-session");
  previewRequest?.abort();
  workspace.hidden = true;
  navToggle.hidden = true;
  byId("studio-location").textContent = "Dashboard Studio";
  access.hidden = false;
  document.dispatchEvent(new Event("studio-locked"));
  connection("Locked", false);
  notice(byId("access-result"), message, Boolean(message));
}

async function openStudio(focus) {
  const [inventory, preferences] = await Promise.all([
    json("status"), json("settings").catch(() => undefined),
  ]);
  if (preferences) document.dispatchEvent(new CustomEvent("studio-settings-loaded", { detail: preferences }));
  showStatus(inventory);
  await listDesigns();
  workspace.hidden = false;
  access.hidden = true;
  navToggle.hidden = false;
  showView(focus);
  connection("Service online", true);
  poll();
}

let latestSources;
sourceHost.addEventListener("change", () => { if (latestSources) showSources(latestSources, !connected); });
sourceSearch.addEventListener("input", () => { if (latestSources) showSources(latestSources, !connected); });
sourceOverview.addEventListener("click", () => chooseSource(""));
async function poll() {
  if (!token || !status) return;
  const params = new URLSearchParams({ epoch: status.epoch, after: status.cursor });
  try {
    let sources = "sources";
    if (selectedSourceRef && !byId("telemetry-title").closest(".telemetry").hidden) {
      const { agent_id, plugin_id, source_id } = selectedSourceRef;
      sources += `?${new URLSearchParams({ agent_id, plugin_id, source_id })}`;
    }
    const [changes, samples] = await Promise.all([json(`events?${params}`), json(sources)]);
    const event = changes.events.at(-1);
    if (event) showStatus({ ...event.status, cursor: event.id });
    latestSources = samples;
    showSources(samples);
    document.dispatchEvent(new CustomEvent("studio-sources", { detail: samples }));
    connection("Service online", true);
  } catch (error) {
    if (error.status === 401) return lock("The browser session expired. Unlock Studio again.");
    if (latestSources) showSources(latestSources, true);
    connection("Reconnecting…", false);
  }
  setTimeout(poll, 1000);
}

async function command(action, panel, changes) {
  if (busy || !connected) return;
  const body = { epoch: status.epoch, revision: status.revision };
  const removing = action === "remove-display";
  const configuring = action === "configure-display";
  const identifying = action === "identify-display";
  const reconnecting = action === "reconnect-display";
  const addingOverlay = action === "add-screen-overlay";
  const configuringOverlay = action === "configure-screen-overlay";
  const displayAction = removing || configuring || identifying || reconnecting || configuringOverlay || (action === "push" && panel);
  const feedback = byId(addingOverlay ? "screen-overlay-status" : displayAction ? "display-action-status" : "action-status");
  if (removing || configuring || identifying || reconnecting || addingOverlay || configuringOverlay) body.display_ref = panel.display_ref;
  if (configuring || configuringOverlay) body.changes = changes;
  if (action === "push") {
    body.display_ref = panel?.display_ref || status.panels.find((row) => JSON.stringify(row.display_ref) === target.value)?.display_ref;
    body.design_id = panel ? changes : design.value;
    if (!body.display_ref || !body.design_id) return;
  }
  const options = { body, key: crypto.randomUUID() };
  busy = true;
  buttons();
  const messages = {
    push: ["Saving dashboard assignment…", "Dashboard assigned. Check the display for its last write."],
    stop: ["Stopping output…", "All output stopped."],
    "remove-display": ["Removing display…", `Removed “${panel?.name}”.`],
    "configure-display": ["Saving display settings…", `Saved settings for “${panel?.name}”.`],
    "identify-display": ["Requesting Identify…", ""],
    "reconnect-display": ["Checking display connection…", "Display found. Any interrupted assignment has been queued to retry."],
    "add-screen-overlay": ["Adding screen overlay…", "Screen overlay added."],
    "configure-screen-overlay": ["Saving overlay settings…", "Overlay settings saved."],
  };
  notice(feedback, messages[action][0]);
  try {
    try {
      await json(action, options);
    } catch (error) {
      if (error instanceof RequestError && error.status !== 503) throw error;
      await json(action, options);
    }
    showStatus(await json("status"));
    notice(feedback, messages[action][1]);
    return true;
  } catch (error) {
    if (error.status === 401) return lock("The browser session expired. Unlock Studio again.");
    if (error.status === 409) await json("status").then(showStatus).catch(() => {});
    if (error.code === "design_not_found") await listDesigns().catch(() => {});
    notice(feedback, error instanceof RequestError ? error.message : "Studio lost its connection. Check the display status before retrying.", true);
  } finally {
    busy = false;
    buttons();
  }
}

function showOverlayMonitors() {
  const monitor = byId("screen-overlay-monitor");
  const available = status?.overlay_monitors || [];
  const existing = available.length ? [] : (status?.panels || []).filter(panel => panel.overlay?.available);
  const options = available.map(ref => {
    const host = status.agents?.find(agent => agent.agent_id === ref.agent_id)?.hostname || ref.agent_id.slice(0, 8);
    return [JSON.stringify(ref), `${ref.device_key} · ${host}`];
  });
  setOptions(monitor, options, "Choose a monitor");
  monitor.disabled = !available.length;
  monitor.hidden = monitor.labels[0].hidden = byId("confirm-screen-overlay").hidden = Boolean(existing.length);
  const help = byId("screen-overlay-help");
  const message = available.length ? "Choose a Windows monitor." : existing.length
    ? "All connected monitors already have a screen overlay. Open an existing overlay card to manage it."
    : "No monitor is available to add. Choose Open Overlay Controls from the Windows tray to connect the helper.";
  if (help.textContent !== message) help.textContent = message;
  showExistingOverlayLinks(existing);
  buttons();
}

const overlayDialog = byId("screen-overlay-dialog");
function showExistingOverlayLinks(panels) {
  const links = byId("existing-screen-overlays");
  const keys = panels.map(panel => JSON.stringify(panel.display_ref));
  links.hidden = !keys.length;
  if (keys.length === links.children.length && keys.every((key, index) => links.children[index].dataset.displayKey === key)) return;
  links.replaceChildren(...panels.map((panel, index) => {
    const key = keys[index];
    const control = text("button", `View overlay for ${panel.display_ref.device_key}`);
    control.type = "button";
    control.dataset.displayKey = key;
    control.addEventListener("click", () => {
      const heading = displayCards.get(key)?.node.querySelector("h3");
      if (!heading) return;
      overlayDialog.close();
      heading.focus();
    });
    return control;
  }));
}

byId("add-screen-overlay").addEventListener("click", () => {
  notice(byId("screen-overlay-status"), "");
  showOverlayMonitors();
  overlayDialog.showModal();
});
byId("cancel-screen-overlay").addEventListener("click", () => overlayDialog.close());
byId("screen-overlay-monitor").addEventListener("change", buttons);
byId("screen-overlay-form").addEventListener("submit", async event => {
  event.preventDefault();
  const selected = byId("screen-overlay-monitor").value;
  if (selected && await command("add-screen-overlay", { display_ref: JSON.parse(selected) })) {
    overlayDialog.close();
    displayCards.get(selected)?.node.querySelector("[data-display-design]")?.focus();
  }
});

design.addEventListener("change", () => { buttons(); updatePreview(); });
byId("copy-access-command").addEventListener("click", async () => {
  const command = byId("access-command");
  const feedback = byId("command-copy-status");
  try {
    await navigator.clipboard.writeText(command.textContent);
    notice(feedback, "Command copied.");
  } catch {
    const range = document.createRange();
    range.selectNodeContents(command);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    command.parentElement.focus();
    notice(feedback, "Command selected. Press Ctrl+C to copy.");
  }
});
target.addEventListener("change", () => { buttons(); updatePreview(); });
byId("refresh-displays").addEventListener("click", async () => {
  const feedback = byId("display-action-status");
  refreshingDisplays = true;
  buttons();
  notice(feedback, "Refreshing display inventory…");
  try {
    showStatus(await json("status"));
    for (const [key, card] of displayCards) {
      const panel = status.panels.find((entry) => JSON.stringify(entry.display_ref) === key);
      if (panel?.attached && panel.assignment) displayPreview(panel, card.screen);
    }
    await loadMosaics();
    notice(feedback, "Display inventory refreshed.");
  } catch (error) {
    if (error.status === 401) return lock("The browser session expired. Unlock Studio again.");
    notice(feedback, error instanceof RequestError ? error.message : "Display inventory is unavailable.", true);
  } finally {
    refreshingDisplays = false;
    buttons();
  }
});
byId("controls").addEventListener("submit", (event) => { event.preventDefault(); command("push"); });
byId("stop").addEventListener("click", () => command("stop"));
byId("unlock").addEventListener("submit", async (event) => {
  event.preventDefault();
  const code = byId("code");
  const button = event.submitter;
  button.disabled = true;
  try {
    const session = await json("session", { body: { access_code: code.value.trim() } });
    code.value = "";
    token = session.token;
    sessionStorage.setItem("ax206-studio-session", token);
    await openStudio(true);
    code.removeAttribute("aria-invalid");
  } catch (error) {
    lock(error instanceof RequestError ? error.message : "The service is unavailable.");
    if (error.code === "invalid_access_code") code.setAttribute("aria-invalid", "true");
  } finally {
    button.disabled = false;
  }
});
byId("code").addEventListener("input", () => byId("code").removeAttribute("aria-invalid"));
if (token) openStudio(false).catch(() => lock("Unlock Studio to reconnect."));
