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
  return new Date(value).toLocaleTimeString();
}

function showStatus(next) {
  if (status?.epoch === next.epoch && status.cursor >= next.cursor) return;
  status = next;
  byId("agent").replaceChildren(...(status.agents || [status.agent]).map((agent) =>
    text("span", `${agent.hostname || "Local agent"} · ${agent.agent_id} · ${agent.revoked ? "Revoked" : agent.connected === false ? "Disconnected" : "Connected"} `, "mono")));
  const previousTarget = target.value;
  setOptions(target, status.panels.map((panel) => [JSON.stringify(panel.display_ref), panel.name]), "Choose a display");
  const rows = status.panels.map((panel) => {
    const node = document.createElement("li");
    const mode = { dashboard: "Dashboard assigned", mosaic: "Mosaic assigned" }[panel.assignment] || "Idle";
    node.append(text("strong", panel.name), text("span", `${panel.attached ? "Attached" : "Disconnected"} · ${mode}`));
    node.append(text("span", panel.display_ref.device_key, "mono"));
    if (panel.backlight !== undefined) node.append(text("span", `Brightness ${panel.backlight}% · ${panel.orientation}°`));
    if (panel.last_write) node.append(text("span", `Last write ${localTime(panel.last_write)}`));
    if (panel.write_error) node.append(text("span", panel.write_error, "warn"));
    return node;
  });
  byId("panels").replaceChildren(...(rows.length ? rows : [text("li", "No saved displays.")]));
  if (target.value !== previousTarget) updatePreview();
  document.dispatchEvent(new CustomEvent("studio-status", { detail: status }));
  buttons();
}

function showSources(readings, forceStale = false) {
  const hosts = byId("source-agent");
  const choice = byId("source-choice");
  setOptions(hosts, (status?.agents || [status.agent]).map((agent) =>
    [agent.agent_id, `${agent.hostname || "This computer"} · ${agent.agent_id.slice(0, 8)}`]), "All hosts");
  const available = readings.sources.filter((source) => !hosts.value || source.source_ref.agent_id === hosts.value);
  setOptions(choice, available.map((source) => [JSON.stringify(source.source_ref),
    `${source.label} · ${source.source_ref.agent_id.slice(0, 8)}`]), "All sources");
  const rows = available.filter((source) => !choice.value || JSON.stringify(source.source_ref) === choice.value).map((source) => {
    const row = document.createElement("div");
    const hasValue = source.value !== null && source.value !== undefined && source.value !== "";
    const value = hasValue ? [source.value, source.unit].filter((part) => part !== "").join(" ") : "—";
    const state = forceStale && hasValue ? "stale" : source.state;
    const reading = text("dd", value);
    if (state !== "fresh") reading.append(text("small", state === "stale" ? "Stale" : "Unavailable"));
    row.append(text("dt", `${source.label} · ${source.source_ref.agent_id.slice(0, 8)}`), reading);
    return row;
  });
  byId("sample-time").textContent = readings.observed_at ? `Sampled ${localTime(readings.observed_at)}` : "";
  byId("sources").replaceChildren(...rows.slice(0, 8));
  byId("more-sources").replaceChildren(...rows.slice(8));
  byId("source-details").hidden = rows.length <= 8;
  if (!rows.length) byId("sources").replaceChildren(text("div", "No enabled sources."));
}

async function listDesigns() {
  const { designs } = await json("designs");
  const previous = design.value;
  setOptions(design, designs.map((entry) => [entry.id, entry.name]), "Choose a design");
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
  sessionStorage.removeItem("ax206-studio-session");
  previewRequest?.abort();
  workspace.hidden = true;
  access.hidden = false;
  document.dispatchEvent(new Event("studio-locked"));
  connection("Locked", false);
  notice(byId("access-result"), message, Boolean(message));
}

async function openStudio(focus) {
  showStatus(await json("status"));
  await listDesigns();
  workspace.hidden = false;
  access.hidden = true;
  if (focus) byId("output-title").focus();
  connection("Service online", true);
  poll();
}

let latestSources;
for (const id of ["source-agent", "source-choice"]) {
  byId(id).addEventListener("change", () => { if (latestSources) showSources(latestSources, !connected); });
}
async function poll() {
  if (!token || !status) return;
  const params = new URLSearchParams({ epoch: status.epoch, after: status.cursor });
  try {
    const [changes, samples] = await Promise.all([json(`events?${params}`), json("sources")]);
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

async function command(action) {
  if (busy || !connected) return;
  const body = { epoch: status.epoch, revision: status.revision };
  if (action === "push") {
    body.display_ref = status.panels.find((panel) => JSON.stringify(panel.display_ref) === target.value)?.display_ref;
    body.design_id = design.value;
    if (!body.display_ref || !body.design_id) return;
  }
  const options = { body, key: crypto.randomUUID() };
  busy = true;
  buttons();
  notice(byId("action-status"), action === "push" ? "Saving dashboard assignment…" : "Stopping output…");
  try {
    try {
      await json(action, options);
    } catch (error) {
      if (error instanceof RequestError && error.status !== 503) throw error;
      await json(action, options);
    }
    showStatus(await json("status"));
    notice(byId("action-status"), action === "push" ? "Dashboard assigned. Check the display for its last write." : "All output stopped.");
  } catch (error) {
    if (error.status === 401) return lock("The browser session expired. Unlock Studio again.");
    if (error.status === 409) await json("status").then(showStatus).catch(() => {});
    if (error.code === "design_not_found") await listDesigns().catch(() => {});
    notice(byId("action-status"), error instanceof RequestError ? error.message : "Studio lost its connection. Check output before retrying.", true);
  } finally {
    busy = false;
    buttons();
  }
}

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
