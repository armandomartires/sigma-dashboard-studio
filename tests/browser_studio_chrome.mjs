import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { setTimeout as delay } from "node:timers/promises";

const viewports = [
  { width: 1440, columns: 12 },
  { width: 820, columns: 8 },
  { width: 390, columns: 4 },
  { width: 320, columns: 4 },
];
const breakpoints = [
  { width: 1073, columns: 12 },
  { width: 1072, columns: 8 },
  { width: 689, columns: 8 },
  { width: 688, columns: 4 },
];
const pageRows = {
  "output-title": "#panels",
  "designer-title": "#designer-editor > .editor-main",
  "mosaic-title": ".mosaic-workspace",
  "telemetry-title": ".sources-workspace",
};

async function waitFor(description, check) {
  const deadline = Date.now() + 12000;
  while (Date.now() < deadline) {
    const result = await check();
    if (result) return result;
    await delay(50);
  }
  throw new Error(`Timed out waiting for ${description}`);
}

function connect(socket) {
  let sequence = 0;
  const pending = new Map();
  const errors = [];
  const outputRequests = [];
  socket.addEventListener("message", ({ data }) => {
    const event = JSON.parse(data);
    if (event.method === "Runtime.exceptionThrown") {
      errors.push(event.params.exceptionDetails.exception?.description ?? event.params.exceptionDetails.text);
    }
    if (event.method === "Network.requestWillBeSent") {
      const { method, url } = event.params.request;
      const path = new URL(url).pathname;
      if (method === "POST" && /^\/api\/v1\/(push(?:-[a-z]+)?|stop|retry-slice|remove-display|configure-display|identify-display)$/.test(path)) {
        outputRequests.push(path);
      }
    }
    pending.get(event.id)?.(event);
  });
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence;
    const timeout = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`No Chrome response to ${method}`));
    }, 10000);
    pending.set(id, ({ result, error }) => {
      clearTimeout(timeout);
      pending.delete(id);
      if (error) reject(new Error(error.message));
      else resolve(result);
    });
    socket.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const { result, exceptionDetails } = await send("Runtime.evaluate", {
      expression, returnByValue: true, awaitPromise: true,
    });
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
    return result.value;
  };
  return { send, evaluate, errors, outputRequests };
}

async function visit(evaluate, page) {
  await evaluate(`document.querySelector('nav a[href="#${page}"]').click(); true`);
  await waitFor(page, () => evaluate(`
    !document.querySelector('[data-studio-view="${page}"]').hidden &&
    document.activeElement?.id === "${page}"`));
}

function resize(send, width) {
  return send("Emulation.setDeviceMetricsOverride", {
    width, height: 900, deviceScaleFactor: 1, mobile: false,
  });
}

async function checkFormName({ evaluate, send }) {
  const issues = await evaluate(`(() => {
    const ids = [...document.querySelectorAll("[id]")].map(node => node.id);
    const form = document.getElementById("controls");
    const targets = document.querySelectorAll("#" + CSS.escape(form.getAttribute("aria-labelledby")));
    return {
      duplicates: [...new Set(ids.filter((id, index) => ids.indexOf(id) !== index))],
      formLabels: [...targets].map(node => node.tagName)
    };
  })()`);
  assert.deepEqual(issues.duplicates, [], "Document IDs must be unique");
  assert.deepEqual(issues.formLabels, ["H3"], "Saved output form must reference its heading");
  await evaluate('document.getElementById("display-output").open = true; true');
  const { root } = await send("DOM.getDocument");
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector: "#controls" });
  const { nodes } = await send("Accessibility.getPartialAXTree", { nodeId, fetchRelatives: false });
  assert.match(nodes[0]?.name?.value ?? "", /^dashboard output$/i);
  await evaluate('document.getElementById("display-output").open = false; true');
}

async function checkNoOverflow(evaluate, page, width) {
  const layout = await evaluate(`({
    viewport: document.documentElement.clientWidth, document: document.documentElement.scrollWidth
  })`);
  assert.equal(layout.document, layout.viewport, `${page} overflows at ${width}px`);
}

async function checkGrid(evaluate, page, { width, columns }) {
  const layout = await evaluate(`(() => {
    const rect = node => {
      const { left, right, top, bottom } = node.getBoundingClientRect();
      return { left, right, top, bottom };
    };
    const view = document.querySelector('[data-studio-view="${page}"]');
    const style = getComputedStyle(view);
    const row = view.querySelector(${JSON.stringify(pageRows[page])});
    return {
      tracks: style.gridTemplateColumns.split(" ").map(parseFloat),
      gutter: parseFloat(style.columnGap), rowGap: parseFloat(style.rowGap),
      padding: parseFloat(style.paddingLeft), outer: rect(view),
      heading: rect(view.querySelector(".view-heading")),
      row: rect(row),
      sections: [...row.children].map(rect),
      summary: [...view.querySelectorAll(".display-summary > section")].map(rect),
    };
  })()`);
  const context = `${page} at ${width}px`;
  const close = (actual, expected, label) => {
    assert(Math.abs(actual - expected) <= 1, `${context}, ${label}: expected ${expected}, got ${actual}`);
  };
  assert.equal(layout.tracks.length, columns, context);
  assert.equal(layout.gutter, 16, context);
  assert.equal(layout.rowGap, 16, context);
  const left = layout.outer.left + layout.padding;
  const right = layout.outer.right - layout.padding;
  for (const section of [layout.heading, layout.row]) {
    close(section.left, left, "left grid edge");
    close(section.right, right, "right grid edge");
  }
  const [first, second, third] = layout.sections;
  const spans = columns === 4 ? layout.sections.map(() => 4)
    : page === "output-title" ? [columns / 2, columns / 2]
    : page === "telemetry-title" ? (columns === 12 ? [4, 8] : [3, 5])
    : columns === 12 ? [3, 6, 3] : [3, 5, 8];
  assert.equal(layout.sections.length, spans.length, context);
  for (const [index, section] of layout.sections.entries()) {
    const span = spans[index];
    const expectedWidth = layout.tracks.slice(0, span).reduce((sum, track) => sum + track, 0) + (span - 1) * 16;
    close(section.right - section.left, expectedWidth, `section ${index + 1} width`);
  }
  close(first.left, left, "first section edge");
  if (columns === 4) {
    close(second.left, left, "stacked left edge");
    close(second.top - first.bottom, 16, "stacked gutter");
    if (third) close(third.top - second.bottom, 16, "last stacked gutter");
  } else {
    close(second.top, first.top, "row alignment");
    close(second.left - first.right, 16, "column gutter");
    if (third && columns === 12) close(third.left - second.right, 16, "last column gutter");
    if (third && columns === 8) {
      close(third.top - Math.max(first.bottom, second.bottom), 16, "second row gutter");
      close(third.left, left, "second row edge");
    }
  }
  close((third || second).right, right, "last section edge");
  if (layout.summary.length) {
    close(layout.summary[0].left, left, "summary left edge");
    close(layout.summary[1].left, second.left, "activity alignment");
    close(layout.summary[0].top - second.bottom, 16, "summary gutter");
  }
}

async function checkDataSources({ send, evaluate }) {
  await resize(send, 1440);
  await visit(evaluate, "telemetry-title");
  await waitFor("the grouped source list", () => evaluate('!!document.querySelector("#source-catalog button")'));
  await waitFor("local health and telemetry time", () => evaluate(`
    document.querySelector("#source-health-list span")?.textContent === "Connected" &&
    !!document.querySelector("#source-health-list time")?.dateTime`));
  assert.equal(await evaluate('document.querySelector("#source-overview").getAttribute("aria-pressed")'), "true");
  assert.equal(await evaluate('document.querySelectorAll("#sources > div").length'), 8);
  assert.equal(await evaluate('document.querySelector("#source-details").hidden'), false);

  const search = (value) => evaluate(`(() => {
    const search = document.querySelector("#source-search");
    search.value = ${JSON.stringify(value)};
    search.dispatchEvent(new Event("input"));
    return [...document.querySelectorAll("#source-catalog h4")].map(node => node.textContent);
  })()`);
  assert.deepEqual(await search("no matching metric"), []);
  assert.match(await evaluate('document.querySelector("#source-catalog").textContent'), /No sources match/);
  assert.deepEqual(await search("processor cpu temp"), ["PROCESSOR"]);
  await evaluate(`(() => {
    const choice = document.querySelector("#source-catalog button");
    choice.focus();
    choice.click();
  })()`);
  await waitFor("settings next to CPU temperature", () => evaluate(`
    document.querySelector("#selected-source-title").textContent === "CPU TEMP" &&
    document.querySelector('#selected-source-settings input[type="text"]')?.value === "CPU TEMP"`));
  await waitFor("the one-minute CPU trend and sensor metadata", () => evaluate(`
    document.querySelector("#source-trend-plot")?.hidden === false &&
    document.querySelector("#source-min").textContent === new Intl.NumberFormat().format(42.5) + " °C" &&
    document.querySelector("#source-max").textContent === document.querySelector("#source-min").textContent &&
    document.querySelector("#source-hardware").textContent === "Fixture CPU" &&
    document.querySelector("#source-path").textContent === "/fixture/cpu/temp" &&
    document.querySelector("#source-provider").textContent === "Fixture provider"`));
  await waitFor("the saved dashboard and widget in Used By", () => evaluate(`
    document.querySelector("#source-usage-list h4")?.textContent === "Thermal dashboard" &&
    document.querySelector("#source-usage-list").textContent.includes("Temperature gauge") &&
    document.querySelector("#source-usage-count").textContent === "1 widget"`));
  assert.equal(await evaluate('document.querySelector("#source-readings").hidden'), true);

  const active = await evaluate(`(async () => {
    const choice = document.activeElement;
    await new Promise(resolve => document.addEventListener("studio-sources", resolve, {once: true}));
    return document.activeElement === choice && choice.getAttribute("aria-pressed") === "true";
  })()`);
  assert.equal(active, true, "Polling must preserve focus on the selected source row");
  const retained = await evaluate(`(async () => {
    const field = document.querySelector('#selected-source-settings input[type="text"]');
    field.focus();
    field.value = "CPU temp inline";
    await new Promise(resolve => document.addEventListener("studio-sources", resolve, {once: true}));
    const retained = document.activeElement === field && field.value === "CPU temp inline";
    field.dispatchEvent(new Event("change"));
    return retained;
  })()`);
  assert.equal(retained, true, "Polling must preserve an unfinished source setting");
  await waitFor("a saved inline change", () => evaluate(
    'document.querySelector("#selected-source-title").textContent === "CPU temp inline"'));
  await resize(send, 320);
  await checkNoOverflow(evaluate, "selected source with inline settings", 320);
  await evaluate('document.querySelector("#source-overview").click(); true');
  assert.equal(await evaluate('document.querySelector("#source-readings").hidden'), false);
  assert.equal(await evaluate('document.querySelector("#selected-source").hidden'), true);
  await search("");
  await evaluate(`[...document.querySelectorAll("#source-catalog button")]
    .find(row => row.firstElementChild.textContent === "CPU LOGICAL THREADS").click(); true`);
  await waitFor("the empty Used By state", () => evaluate(`
    document.querySelector("#source-usage-list").children.length === 0 &&
    document.querySelector("#source-usage-status").textContent.includes("No saved or pushed dashboard")`));
  assert.equal(await evaluate('document.querySelector("#source-trend-plot").hidden'), true);
  assert.equal(await evaluate('document.querySelector("#source-hardware").textContent'), "—");
  await evaluate('document.querySelector("#source-overview").click(); true');

  const peerReading = await evaluate(`(() => {
    const inventory = status;
    const samples = latestSources;
    const peer = { ...inventory.agent, agent_id: "peer-host", hostname: "Peer workstation", connected: true,
      last_telemetry_at: "2026-11-24T11:00:00+00:00" };
    const inactive = { ...peer, agent_id: "inactive-host", connected: false };
    const outputOnly = { ...peer, agent_id: "output-only", last_telemetry_at: null };
    const revoked = { ...peer, agent_id: "revoked-host", connected: false, revoked: true, last_telemetry_at: null };
    const sensor = samples.sources.find(row => row.field_id === "cpu-temp");
    try {
      status = { ...inventory, agents: [...inventory.agents, peer, inactive, outputOnly, revoked] };
      latestSources = { ...samples, sources: [...samples.sources, ...[peer, inactive, revoked].map(agent => ({
        ...sensor, source_ref: { ...sensor.source_ref, agent_id: agent.agent_id },
        state: agent === peer ? "fresh" : "stale", value: 42, unit: "°C",
      }))] };
      showSources(latestSources);
      const hosts = [...sourceHost.options].map(option => option.value);
      const visibleHosts = [...document.querySelectorAll("#source-catalog button")].map(row => JSON.parse(row.dataset.sourceKey)[0]);
      const readHealth = () => [...document.querySelectorAll("#source-health-list li")].slice(1).map(row => ({
        name: row.querySelector("h4").textContent,
        connection: row.querySelector("span").textContent,
        report: row.querySelector("time")?.dateTime ?? row.querySelector("small").textContent,
      }));
      const health = readHealth();
      showSources(latestSources, true);
      const offlineState = readHealth()[0].connection;
      sourceHost.value = peer.agent_id;
      sourceHost.dispatchEvent(new Event("change"));
      document.querySelector("#source-catalog button").click();
      return {
        health, offlineState,
        hosts: hosts.filter(id => id !== inventory.agent.agent_id),
        hiddenRows: visibleHosts.filter(id => id !== inventory.agent.agent_id && id !== peer.agent_id),
        count: document.querySelectorAll("#source-catalog button").length,
        host: document.querySelector("#selected-source-host").textContent,
        value: document.querySelector("#selected-source-value").textContent,
        settings: document.querySelector("#selected-source-settings").textContent,
        editable: Boolean(document.querySelector("#selected-source-settings input")),
      };
    } finally {
      status = inventory;
      latestSources = samples;
      sourceHost.value = "";
      chooseSource("");
    }
  })()`);
  assert.equal(peerReading.offlineState, "Unknown");
  assert.deepEqual(peerReading.health, [
    { name: "Peer workstation · peer-hos", connection: "Connected", report: "2026-11-24T11:00:00+00:00" },
    { name: "Peer workstation · inactive", connection: "Disconnected", report: "2026-11-24T11:00:00+00:00" },
    { name: "Peer workstation · output-o", connection: "Connected", report: "Last telemetry · No report since service start" },
    { name: "Peer workstation · revoked-", connection: "Revoked", report: "Last telemetry · No report available" },
  ]);
  const { health, offlineState, ...sourceSelection } = peerReading;
  assert.deepEqual(sourceSelection, { hosts: ["", "peer-host"], hiddenRows: [], count: 1, host: "Peer workstation", value: "42 °C",
    settings: "Manage this source on its host.", editable: false });

  await evaluate('location.hash = "plugin-settings"; true');
  await waitFor("the tray plugin settings link", () => evaluate(`
    document.querySelector("#plugin-settings").open &&
    document.activeElement === document.querySelector("#plugin-settings summary") &&
    !!document.querySelector('#plugin-editor [data-plugin="system-monitor"]')`));
  await evaluate('document.querySelector("#plugin-settings").open = false; true');
}

async function checkDevicePreview({ send, evaluate }) {
  await resize(send, 1440);
  await visit(evaluate, "designer-title");
  await evaluate('document.getElementById("designer-device-view").click(); true');
  await waitFor("full-width Designer preview", () => evaluate(`(() => {
    const row = document.querySelector("#designer-editor > .editor-main");
    const canvas = row.querySelector(".editor-artwork").getBoundingClientRect();
    return row.dataset.readOnly === "true" && Math.abs(canvas.width - row.getBoundingClientRect().width) <= 1;
  })()`));
  await checkNoOverflow(evaluate, "Designer device preview", 1440);
  await evaluate('document.getElementById("designer-device-view").click(); true');
  await checkGrid(evaluate, "designer-title", viewports[0]);
}

async function checkStudioSettings({ send, evaluate }) {
  await resize(send, 1440);
  await visit(evaluate, "settings-title");
  assert.equal(await evaluate('document.querySelector("#settings-navigation [aria-current]").textContent'), "Appearance");
  assert.equal(await evaluate(`(() => {
    const controls = [...document.querySelectorAll('#settings-content input[type="checkbox"]')];
    return controls.length > 0 && controls.every(input => input.getAttribute("role") === "switch" &&
      input.labels.length === 1 && input.nextElementSibling.querySelector(".settings-switch-track"));
  })()`), true);
  const motionState = `getComputedStyle(document.querySelector("#setting-reduce_motion + .settings-switch-face .settings-switch-state"), "::after").content`;
  assert.equal(await evaluate(motionState), '"OFF"');
  await evaluate('document.querySelector("#setting-reduce_motion").focus(); true');
  await send("Input.dispatchKeyEvent", { type: "keyDown", key: " ", code: "Space", windowsVirtualKeyCode: 32 });
  await send("Input.dispatchKeyEvent", { type: "keyUp", key: " ", code: "Space", windowsVirtualKeyCode: 32 });
  await waitFor("motion switch saved", () => evaluate('studioPreferences.reduce_motion === true'));
  assert.equal(await evaluate(motionState), '"ON"');
  await evaluate('document.querySelector(\'input[name=theme][value=light]\').click(); true');
  await waitFor("Daylight saved", () => evaluate('document.documentElement.dataset.theme === "light"'));
  await evaluate('document.querySelector("#settings-appearance-heading").closest("section").querySelector(".settings-reset").click(); true');
  await waitFor("Night ops restored", () => evaluate('document.documentElement.dataset.theme === "dark"'));
  await evaluate(`(() => {
    const search = document.getElementById("settings-search");
    search.value = "crash reports";
    search.dispatchEvent(new Event("input"));
    return true;
  })()`);
  assert.equal(await evaluate('document.querySelector("#setting-send_crash_reports").disabled'), true);
  assert.deepEqual(await evaluate('[...document.querySelectorAll(".settings-panel:not([hidden]) h3")].map(node => node.textContent)'),
    ["Data & privacy"]);
  for (const width of [1440, 820, 390, 320]) {
    await resize(send, width);
    for (const section of ["appearance", "general", "displays", "privacy", "logging", "developer", "about"]) {
      await evaluate(`document.querySelector('#settings-navigation a[href="#settings/${section}"]').click(); true`);
      await waitFor(section + " settings", () => evaluate(`
        !document.getElementById("settings-${section}-heading").closest("section").hidden`));
      await checkNoOverflow(evaluate, section + " settings", width);
    }
  }
  await evaluate('document.querySelector(\'#settings-navigation a[href="#settings/displays"]\').click(); true');
  await waitFor("display settings", () => evaluate('!document.querySelector("#setting-default_backlight").closest("section").hidden'));
  assert.equal(await evaluate('document.querySelector("#setting-default_backlight").getAttribute("aria-valuetext")'), "Per display");
  assert.equal(await evaluate('document.querySelector("#setting-night_start").type'), "time");
  assert.equal(await evaluate('document.querySelector("#setting-night_start").value'), "23:00");
  assert.equal(await evaluate('document.querySelector("#setting-night_end").value'), "07:00");
  const nightTimes = '[...document.querySelectorAll("#setting-night_start, #setting-night_end")]';
  assert.equal(await evaluate(`${nightTimes}.every(input => input.disabled)`), true);
  assert.equal(await evaluate('document.querySelector("#setting-night_brightness_cap").disabled'), false);
  const toggleNight = async enabled => {
    await evaluate('document.querySelector("#setting-night_schedule").click(); true');
    await waitFor("night schedule switch", () => evaluate(`studioPreferences.night_schedule === ${enabled} && !settingsBusy &&
      ${nightTimes}.every(input => input.disabled === ${!enabled})`));
  };
  await toggleNight(true);
  for (const [key, value] of [["default_backlight", 65], ["frame_rate_cap", 4],
    ["night_start", "21:30"], ["night_end", "06:45"], ["night_brightness_cap", 18]]) {
    await evaluate(`(() => {
      const input = document.getElementById("setting-${key}");
      if (input.disabled) throw new Error("Display setting is disabled");
      input.value = ${JSON.stringify(value)};
      input.dispatchEvent(new Event("change"));
      return true;
    })()`);
    await waitFor(key + " saved", () => evaluate(`studioPreferences.${key} === ${JSON.stringify(value)} && !settingsBusy`));
  }
  await toggleNight(false);
  assert.deepEqual(await evaluate(`${nightTimes}.map(input => input.value)`), ["21:30", "06:45"]);
  await toggleNight(true);
  assert.deepEqual(await evaluate(`${nightTimes}.map(input => input.value)`), ["21:30", "06:45"]);
  assert.equal(await evaluate('document.querySelector("#setting-sleep_behavior option[value=clock]").textContent'), "Show ‘Sleeping since’");
  await waitFor("shutdown control", () => evaluate('!document.querySelector("#setting-shutdown_timestamp").disabled'));
  await evaluate('document.querySelector("#setting-shutdown_timestamp").click(); true');
  await waitFor("shutdown timestamp saved", () => evaluate('studioPreferences.shutdown_timestamp === true && !settingsBusy'));
  await evaluate('document.querySelector("#settings-displays-heading").closest("section").querySelector(".settings-reset").click(); true');
  await waitFor("display defaults", () => evaluate(`studioPreferences.default_backlight === -1 && studioPreferences.frame_rate_cap === 1 &&
    studioPreferences.shutdown_timestamp === false && !studioPreferences.night_schedule && studioPreferences.night_start === "23:00" &&
    studioPreferences.night_end === "07:00" && studioPreferences.night_brightness_cap === 10 && !settingsBusy &&
    ${nightTimes}.every(input => input.disabled)`));
  await evaluate('document.querySelector(\'#settings-navigation a[href="#settings/logging"]\').click(); true');
  await waitFor("live log", () => evaluate('document.querySelector(".settings-tail").textContent.includes("Service initialized")'));
  assert.deepEqual(await evaluate(`(async () => {
    const tail = document.querySelector(".settings-tail");
    const buttons = [...tail.closest("fieldset").querySelectorAll("button")];
    const clipboard = navigator.clipboard;
    let copied;
    clipboard.writeText = async value => { copied = value; };
    try {
      buttons[0].click();
      return { actions: buttons.map(button => button.textContent), copiedTail: copied === tail.textContent };
    } finally {
      delete clipboard.writeText;
    }
  })()`), { actions: ["Copy log"], copiedTail: true });
  const logLevel = 'document.querySelector("#setting-logging_level")';
  const enabledLevels = `[...${logLevel}.options].filter(option => !option.disabled).map(option => option.value)`;
  assert.equal(await evaluate(`${logLevel}.disabled`), false);
  assert.deepEqual(await evaluate(enabledLevels), ["ERROR", "WARNING", "INFO"]);
  async function selectLevel(level) {
    await evaluate(`${logLevel}.value = ${JSON.stringify(level)}; ${logLevel}.dispatchEvent(new Event("change")); true`);
    await waitFor(`${level} log level`, () => evaluate(`${logLevel}.value === ${JSON.stringify(level)} &&
      settingsSnapshot.effective_logging_level === ${JSON.stringify(level)} && !settingsBusy`));
  }
  await selectLevel("WARNING");
  await evaluate('document.querySelector(\'#settings-navigation a[href="#settings/developer"]\').click(); true');
  await waitFor("developer settings", () => evaluate('!document.querySelector("#setting-developer_mode").closest("section").hidden'));
  await evaluate('document.querySelector("#setting-developer_mode").click(); true');
  await waitFor("developer tools", () => evaluate('!document.querySelector("#setting-widget_bounds").closest("fieldset").hidden'));
  await checkNoOverflow(evaluate, "enabled Developer settings", 320);
  await evaluate('document.querySelector(\'#settings-navigation a[href="#settings/logging"]\').click(); true');
  await waitFor("verbose log options", () => evaluate(`!${logLevel}.closest("section").hidden && !settingsBusy`));
  assert.deepEqual(await evaluate(enabledLevels), ["ERROR", "WARNING", "INFO", "DEBUG", "TRACE"]);
  await selectLevel("TRACE");
  await evaluate('document.querySelector(\'#settings-navigation a[href="#settings/developer"]\').click(); true');
  await waitFor("developer settings", () => evaluate('!document.querySelector("#setting-developer_mode").closest("section").hidden'));
  await evaluate('document.querySelector("#settings-developer-heading").closest("section").querySelector(".settings-reset").click(); true');
  await waitFor("developer defaults", () => evaluate('!document.querySelector("#setting-developer_mode").checked'));
  await evaluate('document.querySelector(\'#settings-navigation a[href="#settings/logging"]\').click(); true');
  await waitFor("INFO fallback", () => evaluate(`!${logLevel}.closest("section").hidden && ${logLevel}.value === "INFO" && !settingsBusy`));
  assert.deepEqual(await evaluate(enabledLevels), ["ERROR", "WARNING", "INFO"]);
  await selectLevel("ERROR");
  await resize(send, 1440);
  await evaluate('document.querySelector(\'#settings-navigation a[href="#settings/general"]\').click(); true');
  await waitFor("General settings", () => evaluate('!document.querySelector("#setting-library_profile").closest("section").hidden'));
  await evaluate(`(() => {
    const folder = document.getElementById("setting-library_profile");
    folder.value = "chrome-test";
    folder.dispatchEvent(new Event("change"));
    return true;
  })()`);
  await waitFor("pending library", () =>
    evaluate('document.querySelector(".settings-library-status").textContent.includes("Switch pending")'));
  if (await evaluate("settingsSnapshot.desktop_available")) {
    await waitFor("Windows startup field", () => evaluate('!document.querySelector("#setting-start_with_os").disabled'));
    await evaluate('document.querySelector("#setting-start_with_os").click(); true');
    await waitFor("Manual startup requested", () =>
      evaluate('document.querySelector("#settings-startup-status").textContent.includes("Pending")'));
    await evaluate('document.querySelector("#setting-start_with_os").click(); true');
    await waitFor("Pending request cancelled", () =>
      evaluate('!document.querySelector("#settings-startup-status").textContent.includes("Pending")'));
    await evaluate('document.querySelector("#setting-start_minimized").click(); true');
    await waitFor("Tray on launch saved", () => evaluate('studioPreferences.start_minimized === true'));
    await evaluate('document.querySelector("#setting-keep_in_tray").click(); true');
    await waitFor("Tray close saved", () => evaluate('studioPreferences.keep_in_tray === false'));
  }
  await evaluate('document.querySelector("#settings-general-heading").closest("section").querySelector(".settings-reset").click(); true');
  await waitFor("General defaults", () =>
    evaluate('studioPreferences.library_profile === "default" && studioPreferences.start_minimized === false && studioPreferences.keep_in_tray === true'));
}

async function checkMosaicDraft({ send, evaluate }) {
  await visit(evaluate, "output-title");
  await waitFor("engine Mosaic layouts", () => evaluate(`
    document.getElementById("mosaic-layout").options.length > 0 &&
    [...document.querySelectorAll("[data-include-mosaic]")].every(box => !box.disabled)`));
  const keys = await evaluate(`[...document.querySelectorAll("[data-include-mosaic]")].map(control =>
    JSON.parse(control.dataset.includeMosaic).device_key)`);
  assert.deepEqual([...keys].sort(), ["port:2:8.1", "port:2:8.4"]);
  await evaluate(`[...document.querySelectorAll("[data-include-mosaic]")].forEach(box => box.click());
    document.getElementById("merge-displays").click(); true`);
  await waitFor("two-tile Mosaic preview", () => evaluate(`
    !document.getElementById("mosaic-frame").hidden &&
    document.getElementById("mosaic-image").naturalWidth === 984 &&
    document.getElementById("mosaic-image").naturalHeight === 320`));
  assert.equal(await evaluate('document.getElementById("mosaic-layout").value'), "2x1");
  assert.deepEqual(await evaluate(`[...document.querySelectorAll("#mosaic-slots select")]
    .map(select => JSON.parse(select.value).device_key)`), keys);
  assert.equal(await evaluate('document.getElementById("mosaic-dimensions").textContent'), "984 × 320 px · 24 px bezel gap");
  for (const viewport of [...viewports, ...breakpoints]) {
    await resize(send, viewport.width);
    await checkGrid(evaluate, "mosaic-title", viewport);
    const bezel = await evaluate(`(() => {
      const [left, right] = [...document.querySelectorAll(".mosaic-cell")].map(cell => cell.getBoundingClientRect());
      const image = document.getElementById("mosaic-image").getBoundingClientRect();
      return (right.left - left.right) / image.width * 984;
    })()`);
    assert(Math.abs(bezel - 24) < .1, `24px Mosaic bezel at ${viewport.width}px, got ${bezel}`);
    await checkNoOverflow(evaluate, "mosaic-title", viewport.width);
  }

  await evaluate(`(() => {
    const grid = document.getElementById("mosaic-layout");
    grid.value = "1x2";
    grid.dispatchEvent(new Event("change"));
    const gap = document.getElementById("mosaic-gap");
    gap.value = "40";
    gap.dispatchEvent(new Event("input"));
    return true;
  })()`);
  for (const [height, gap] of [[680, 40], [640, 0]]) {
    if (!gap) await evaluate('document.getElementById("mosaic-compensate").click(); true');
    await waitFor(`${gap}px draft dimensions`, () => evaluate(`
      document.getElementById("mosaic-dimensions").textContent === "480 × ${height} px · ${gap} px bezel gap"`));
    await evaluate('document.getElementById("mosaic-preview").click(); true');
    await waitFor(`${gap}px stacked preview`, () => evaluate(`
      !document.getElementById("mosaic-frame").hidden &&
      document.getElementById("mosaic-image").naturalWidth === 480 &&
      document.getElementById("mosaic-image").naturalHeight === ${height}`));
    const measured = await evaluate(`(() => {
      const [top, bottom] = [...document.querySelectorAll(".mosaic-cell")].map(cell => cell.getBoundingClientRect());
      const image = document.getElementById("mosaic-image").getBoundingClientRect();
      return (bottom.top - top.bottom) / image.height * ${height};
    })()`);
    assert(Math.abs(measured - gap) < .1, `Stacked bezel: expected ${gap}px, got ${measured}`);
  }
}

async function checkScreenOverlay({ send, evaluate }) {
  await waitFor("available overlay monitor", () => evaluate('status?.overlay_monitors?.length === 1 && !document.getElementById("add-screen-overlay").disabled'));
  await resize(send, 320);
  await evaluate('document.querySelector("#add-screen-overlay").click(); true');
  assert.equal(await evaluate('document.getElementById("screen-overlay-dialog").open'), true);
  await checkNoOverflow(evaluate, "Add Screen Overlay", 320);
  await evaluate(`(() => {
    const monitor = document.getElementById("screen-overlay-monitor");
    monitor.selectedIndex = 1;
    monitor.dispatchEvent(new Event("change"));
    document.getElementById("confirm-screen-overlay").click();
    return true;
  })()`);
  const overlay = 'status.panels.find(panel => panel.overlay)';
  await waitFor("overlay card added", () => evaluate(`${overlay}?.overlay.enabled && !document.getElementById("screen-overlay-dialog").open`));
  await checkNoOverflow(evaluate, "overlay card", 320);
  const firstPanel = 'status.panels.find(panel => panel.display_ref.device_key === "port:2:8.1")';
  await waitFor("live firmware and frame rate on the AX206 card", () => evaluate(`
    (${firstPanel})?.firmware === "2.10" && (${firstPanel})?.fps > 0 &&
    [...document.querySelectorAll(".display-specs")].some(spec => spec.textContent.includes("Firmware2.10") && spec.textContent.includes("FPS"))`));
  await evaluate(`(() => {
    const key = JSON.stringify(${firstPanel}.display_ref);
    const card = [...document.querySelectorAll(".display-card")].find(node => node.dataset.displayKey === key);
    card.querySelector("[data-reconnect-display]").click();
    return true;
  })()`);
  await waitFor("AX206 reconnect acknowledgement", () => evaluate(
    '!busy && document.getElementById("display-action-status").textContent.startsWith("Display found.")'));
  const previousRevision = await evaluate(`${firstPanel}.assignment_revision`);
  assert.equal(await evaluate('document.querySelectorAll("[data-display-design]").length'), 3);
  await evaluate(`(() => {
    const key = JSON.stringify(${firstPanel}.display_ref);
    const card = [...document.querySelectorAll(".display-card")].find(node => node.dataset.displayKey === key);
    const picker = card.querySelector("[data-display-design]");
    picker.selectedIndex = 1;
    picker.dispatchEvent(new Event("change"));
    card.querySelector("[data-display-assign]").click();
    return true;
  })()`);
  await waitFor("AX206 card assigned a saved design", () => evaluate(`${firstPanel}.assignment_revision > ${previousRevision} && !busy`));
  await evaluate(`(() => {
    const key = JSON.stringify(${overlay}.display_ref);
    const card = [...document.querySelectorAll(".display-card")].find(node => node.dataset.displayKey === key);
    const picker = card.querySelector("[data-display-design]");
    picker.selectedIndex = 1;
    picker.dispatchEvent(new Event("change"));
    card.querySelector("[data-display-assign]").click();
    return true;
  })()`);
  await waitFor("card assigned a saved design", () => evaluate(`${overlay}?.assignment === "dashboard" && !busy`));
  assert.equal(await evaluate('document.querySelector(\'[data-display-setting="corner"]\').options.length'), 8);
  for (const [field, value] of [["corner", "Right center"], ["size", 125], ["transparency", 40]]) {
    await evaluate(`(() => {
      const field = document.querySelector('[data-display-setting="${field}"]');
      field.value = ${JSON.stringify(value)};
      field.dispatchEvent(new Event("change"));
      return true;
    })()`);
    await waitFor(`${field} changed from the card`, () => evaluate(`${overlay}?.overlay.${field} === ${JSON.stringify(value)} && !busy`));
  }
  for (const enabled of [false, true]) {
    await evaluate('document.querySelector(\'[data-display-setting="drawer_mode"]\').click(); true');
    await waitFor(`drawer mode ${enabled}`, () => evaluate(`${overlay}?.overlay.drawer_mode === ${enabled} && !busy`));
    assert.equal(await evaluate(`${overlay}.assignment`), "dashboard");
    assert.equal(await evaluate('Boolean(document.querySelector(\'[data-display-setting="drawer_full_edge"]\'))'), enabled);
  }
  for (const enabled of [true, false]) {
    await evaluate('document.querySelector(\'[data-display-setting="drawer_full_edge"]\').click(); true');
    await waitFor(`full edge ${enabled}`, () => evaluate(`${overlay}?.overlay.drawer_full_edge === ${enabled} && !busy`));
    assert.equal(await evaluate(`${overlay}.assignment`), "dashboard");
    if (enabled) {
      const reservation = 'document.querySelector(\'[data-display-setting="reserve_desktop_space"]\')';
      assert.equal(await evaluate(`${reservation}.disabled`), false);
      for (const reserve of [true, false]) {
        await evaluate(`${reservation}.click(); true`);
        await waitFor(`desktop reservation ${reserve}`, () => evaluate(`${overlay}?.overlay.reserve_desktop_space === ${reserve} && !busy`));
      }
      const depth = 'document.querySelector(\'[data-display-setting="drawer_depth"]\')';
      const size = 'document.querySelector(\'[data-display-setting="size"]\')';
      assert.equal(await evaluate(`Boolean(${size})`), false);
      assert.equal(await evaluate(`${depth}.valueAsNumber`), 600);
      for (const [position, fixed, label, maximum, pixels] of [
        ["Right center", "1440 px · Full monitor height", "Width", 3440, 517],
        ["Top center", "3440 px · Full monitor width", "Height", 1440, 283],
      ]) {
        await evaluate(`(() => {
          const position = document.querySelector('[data-display-setting="corner"]');
          position.value = ${JSON.stringify(position)};
          position.dispatchEvent(new Event("change"));
          return true;
        })()`);
        await waitFor(`${position} selected`, () => evaluate(`${overlay}?.overlay.corner === ${JSON.stringify(position)} && !busy`));
        assert.equal(await evaluate(`${depth}.disabled`), false);
        assert.equal(await evaluate(`${depth}.max`), String(maximum));
        assert.match(await evaluate(`${depth}.getAttribute("aria-label")`), new RegExp(`^${label} \\(px\\)`));
        assert.equal(await evaluate(`${depth}.closest(".display-settings").textContent.includes(${JSON.stringify(fixed)})`), true);
        await evaluate(`(() => { const input = ${depth}; input.value = ${pixels}; input.dispatchEvent(new Event("change")); return true; })()`);
        await waitFor(`${pixels}px drawer dimension saved`, () => evaluate(`${overlay}?.overlay.drawer_depth === ${pixels} && !busy`));
        const dimensions = position === "Right center" ? [517, 1440] : [3440, 283];
        await evaluate(`document.querySelector('.display-card:has([data-display-setting="drawer_depth"]) .display-design').click(); true`);
        await waitFor("overlay-sized editable Designer and rendered preview", () => evaluate(`(() => {
          const image = document.querySelector('#designer-editor .layout-board img');
          return !document.querySelector('[data-studio-view="designer-title"]').hidden &&
            canvasBody().size.join(',') === ${JSON.stringify(dimensions.join(","))} &&
            image.naturalWidth === ${dimensions[0]} && image.naturalHeight === ${dimensions[1]};
        })()`));
        await evaluate('document.getElementById("designer-device-view").click(); true');
        for (const viewport of [1440, 390]) {
          await resize(send, viewport);
          const fit = await evaluate(`(() => {
            const board = document.querySelector('#designer-editor .layout-board');
            const viewport = board.closest('.editor-viewport');
            const image = board.querySelector('img');
            const { width, height } = image.getBoundingClientRect();
            return { width, height, objectFit: getComputedStyle(image).objectFit,
              zoom: document.getElementById('designer-zoom').value,
              horizontalOverflow: viewport.scrollWidth - viewport.clientWidth,
              verticalOverflow: viewport.scrollHeight - viewport.clientHeight };
          })()`);
          assert.ok(fit.height > 0 && Math.abs(fit.width * dimensions[1] / dimensions[0] - fit.height) < 0.12,
            `${position} at ${viewport}px: ${JSON.stringify(fit)}`);
          assert.equal(fit.objectFit, "contain");
          assert.equal(fit.zoom, "0");
          assert.ok(fit.horizontalOverflow <= 1 && fit.verticalOverflow <= 1);
        }
        await evaluate('document.getElementById("designer-device-view").click(); true');
        await resize(send, 1440);
        await visit(evaluate, "output-title");
      }
    }
  }
  for (const enabled of [false, true]) {
    await evaluate('document.querySelector(\'[data-display-setting="enabled"]\').click(); true');
    await waitFor(`overlay enabled ${enabled}`, () => evaluate(`${overlay}?.overlay.enabled === ${enabled} && !busy`));
    assert.equal(await evaluate(`${overlay}.assignment`), "dashboard");
    await evaluate('document.getElementById("add-screen-overlay").click(); true');
    assert.match(await evaluate('document.getElementById("screen-overlay-help").textContent'), /All connected monitors already have a screen overlay/);
    assert.equal(await evaluate('document.getElementById("screen-overlay-monitor").hidden'), true);
    assert.match(await evaluate('document.querySelector("#existing-screen-overlays button").textContent'), /View overlay for Display 1/);
    await checkNoOverflow(evaluate, "Existing overlay dialog", 320);
    await evaluate('document.querySelector("#existing-screen-overlays button").click(); true');
    assert.equal(await evaluate('document.getElementById("screen-overlay-dialog").open'), false);
    assert.equal(await evaluate('document.activeElement.textContent'), "Screen overlay · Display 1 [fixture]");
  }
  await evaluate(`(() => {
    const original = window.confirm;
    window.confirm = () => true;
    try { document.querySelector('[aria-label^="Remove overlay for"]').click(); }
    finally { window.confirm = original; }
    return true;
  })()`);
  await waitFor("only the overlay was removed", () => evaluate(`!(${overlay}) && status.panels.length === 2`));
}

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const fixture = JSON.parse(Buffer.concat(chunks).toString("utf8"));
assert(typeof WebSocket === "function", "Node.js 22 or later is required");
const chrome = spawn(fixture.chrome, [
  ...(fixture.noSandbox ? ["--no-sandbox"] : []),
  "--headless", "--disable-gpu", "--incognito", "--disable-background-networking",
  "--no-first-run", "--no-default-browser-check",
  "--remote-debugging-port=0", `--user-data-dir=${fixture.profile}`, "about:blank",
], { windowsHide: true, stdio: ["ignore", "ignore", "inherit"] });
let socket;
let startupError;
chrome.on("error", (error) => { startupError = error; });
try {
  const port = await waitFor("Chrome to start", async () => {
    if (startupError) throw startupError;
    // On Windows a successful launcher can hand off to another Chrome process.
    if (chrome.exitCode) throw new Error(`Chrome exited with code ${chrome.exitCode}`);
    try {
      return (await readFile(join(fixture.profile, "DevToolsActivePort"), "utf8")).split("\n")[0];
    } catch (error) {
      if (!["ENOENT", "EBUSY", "EPERM"].includes(error.code)) throw error;
      return null;
    }
  });
  const [tab] = await fetch(`http://127.0.0.1:${port}/json/list`).then(response => response.json());
  socket = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener("open", resolve, { once: true });
    socket.addEventListener("error", () => reject(new Error("Could not connect to Chrome")), { once: true });
  });
  const session = connect(socket);
  const { send, evaluate } = session;
  await send("Runtime.enable");
  await send("Page.enable");
  await send("Network.enable");
  await resize(send, 1440);
  await send("Page.navigate", { url: `${fixture.url}/#output-title` });
  await waitFor("the unlock form", () => evaluate('document.readyState === "complete" && !!document.querySelector("#unlock")'));
  await evaluate(`document.getElementById("code").value = ${JSON.stringify(fixture.code)};
    document.querySelector("#unlock button").click(); true`);
  if (fixture.overlay) {
    await checkScreenOverlay(session);
  } else {
    await waitFor("two display previews and the saved Mosaic", () => evaluate(`
      document.querySelectorAll(".display-screen img").length === 2 &&
      !document.getElementById("display-mosaic-table").hidden`));
    await waitFor("Displays ready", () => evaluate('!document.getElementById("add-screen-overlay").disabled'));
    await evaluate('document.getElementById("add-screen-overlay").click(); true');
    assert.match(await evaluate('document.getElementById("screen-overlay-help").textContent'), /connect the helper/);
    assert.equal(await evaluate('document.getElementById("existing-screen-overlays").hidden'), true);
    await evaluate('document.getElementById("cancel-screen-overlay").click(); true');
    await checkFormName(session);
    for (const viewport of [...viewports, ...breakpoints]) {
      await resize(send, viewport.width);
      for (const page of Object.keys(pageRows)) {
        await visit(evaluate, page);
        await checkNoOverflow(evaluate, page, viewport.width);
        await checkGrid(evaluate, page, viewport);
      }
    }
    await checkDataSources(session);
    await checkDevicePreview(session);
    await checkStudioSettings(session);
    await checkMosaicDraft(session);
    assert.deepEqual(session.outputRequests, [], "Opening a draft must issue no output commands");
  }
  assert.deepEqual(session.errors, [], "Browser Studio reported JavaScript errors");
  await send("Page.navigate", { url: "about:blank" });
  await waitFor("leave Studio", () => evaluate('location.href === "about:blank"'));
  await delay(350);
  console.log("Chrome passed form labeling, workspace focus and reflow, grid gutters, and the 24 px Mosaic draft seam.");
} finally {
  if (socket?.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ id: 1000000, method: "Browser.close" }));
  }
  socket?.close();
  chrome.kill();
}
