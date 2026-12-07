/* Library, Designer, compound, Mosaic and plugin workflows for Browser Studio. */
const canvasName = byId("canvas-name");
const canvasLibrary = byId("canvas-library");
const designerTarget = byId("designer-target");
const designerMessage = byId("designer-message");
const compoundDialog = byId("compound-dialog");
const newCanvas = () => ({
  format: "ax206-canvas", version: 1, name: "Untitled", size: [480, 320],
  widgets: [], selected: null, zoom: 125, grid: studioPreferences.show_canvas_grid ?? true, snap: true, guides: true,
});
let draft = newCanvas();
let activeCanvas;
let savedDraft = JSON.stringify(draft);
let deviceView = false;
let previewZoom = 0;
let loading;
let fileBusy = false;
let authoringEpoch;
let compoundStack = [];
let authoringSources = [];

const targetPanel = () => status?.panels.find((panel) => JSON.stringify(panel.display_ref) === designerTarget.value);
const designerSize = () => targetPanel()?.overlay?.canvas_size ?? draft.size;
const designerBoardSize = () => {
  const target = targetPanel();
  return deviceView && target && !target.overlay ? [480, 320] : designerSize();
};
for (const zoom of [75, 50, 25]) byId("designer-zoom").add(new Option(`${zoom}%`, zoom), 0);
byId("designer-zoom").add(new Option("Fit", 0), 0);

async function action(message, operation, control) {
  if (control?.disabled) return;
  if (control) control.disabled = true;
  try {
    await operation();
  } catch (error) {
    notice(message, error.message, true);
  } finally {
    if (control) control.disabled = false;
  }
}

async function fileAction(operation) {
  if (fileBusy) return;
  fileBusy = true;
  const controls = ["canvas-open", "canvas-new", "canvas-save", "canvas-copy"].map(byId);
  controls.forEach((control) => { control.disabled = true; });
  try {
    await action(designerMessage, operation);
  } finally {
    controls.forEach((control) => { control.disabled = false; });
    fileBusy = false;
  }
}

function canvasBody(editor = designer) {
  return { ...draft, size: designerSize(), name: canvasName.value.trim(), selected: editor.single()?.id || null };
}

function canvasSignature() {
  return JSON.stringify({ ...canvasBody(), selected: null });
}

function replaceDraft(document, reference) {
  draft = clone(document);
  activeCanvas = reference;
  canvasName.value = draft.name;
  designer.reset(draft.selected);
  savedDraft = canvasSignature();
  reflectView();
}

async function refreshCanvasLibrary() {
  const { canvases } = await json("library/canvases");
  setOptions(canvasLibrary, canvases.map((entry) => [
    entry.id, entry.kind === "template" ? `${entry.name} · template` : entry.name,
  ]), "Choose a canvas or template");
}

editSettings.refreshWidgets = async () => {
  editSettings.widgets = (await json("library/widgets")).widgets;
  designer.refreshCatalog();
  compoundEditor.refreshCatalog();
};

async function loadAuthoring() {
  if (loading) return loading;
  loading = Promise.all([refreshCanvasLibrary(), editSettings.refreshWidgets(),
    json("library/defaults").then((result) => { editSettings.defaults = result; }),
    loadMosaicLayouts().then(loadMosaics)]).then(() => designer.preview.schedule()).finally(() => { loading = undefined; });
  return loading;
}

async function editOutput(resource, data) {
  const body = { ...data, epoch: status.epoch, revision: status.revision };
  const options = { body, key: crypto.randomUUID() };
  try {
    try {
      await json(resource, options);
    } catch (error) {
      if (error instanceof RequestError && error.status !== 503) throw error;
      await json(resource, options);
    }
  } finally {
    await json("status").then(showStatus).catch(() => {});
  }
}

function reflectView() {
  byId("designer-device-view").setAttribute("aria-pressed", deviceView);
  byId("designer-zoom").value = deviceView ? previewZoom : draft.zoom;
  for (const key of ["grid", "snap", "guides"]) byId(`designer-${key}`).setAttribute("aria-pressed", draft[key]);
}

async function saveWidget(widget) {
  if (!widget) return;
  await action(designerMessage, async () => {
    const name = window.prompt("Saved widget name", widget.label || "Compound")?.trim();
    if (!name) return;
    await editSettings.refreshWidgets();
    const existing = editSettings.widgets.find((entry) => entry.name.toLowerCase() === name.toLowerCase());
    if (existing && !window.confirm(`Replace saved widget “${existing.name}”?`)) return;
    await json("library/widgets", { body: { name, widget, ...existing && {
      id: existing.id, revision: existing.revision,
    } } });
    await editSettings.refreshWidgets();
    notice(designerMessage, "Widget saved to the library.");
  });
}

async function saveDefault(widget, reset = false) {
  if (!widget) return;
  await action(designerMessage, async () => {
    const body = {
      revision: editSettings.defaults.revision, kind: widget.kind,
      preset: reset ? null : { w: widget.w, h: widget.h, ...(widget.style ? { style: widget.style } : {}) },
    };
    try {
      editSettings.defaults = await json("library/defaults", { body });
    } catch (error) {
      if (error.status === 409) editSettings.defaults = await json("library/defaults");
      throw error;
    }
    notice(designerMessage, reset ? `Factory default restored for ${widget.kind}.` : `Creation default saved for ${widget.kind}.`);
  });
}

const designer = new LayoutEditor(byId("designer-editor"), {
  pageGrid: true,
  canvasTools: byId("designer-canvas-tools"),
  get: () => draft.widgets, set: (items) => {
    draft.widgets = items;
    if (!mosaicFrame.hidden || status?.mosaic) invalidateMosaic();
  },
  size: designerBoardSize, depth: () => 0, capacity: 256,
  zoom: () => deviceView ? previewZoom : draft.zoom,
  snap: () => draft.snap, grid: () => draft.grid, guides: () => draft.guides, readOnly: () => deviceView,
  openCompound: (item) => openCompound(designer, item), saveWidget, saveDefault,
  preview: () => workspace.hidden || byId("designer-title").closest("[hidden]") ? undefined : {
    document: { ...canvasBody(), name: canvasName.value.trim() || "Untitled" },
    ...((deviceView || targetPanel()?.overlay?.canvas_size) && designerTarget.value
      ? { display_ref: JSON.parse(designerTarget.value) } : {}),
  },
});

document.addEventListener("studio-view", ({ detail }) => {
  if (detail === "designer-title") designer.preview.schedule();
  else designer.cancelPointer();
});

document.addEventListener("studio-preferences", () => {
  const grid = studioPreferences.show_canvas_grid;
  if (draft.grid !== grid && !draft.widgets.length && !activeCanvas && canvasSignature() === savedDraft) {
    draft.grid = grid;
    savedDraft = canvasSignature();
    designer.board.dataset.grid = grid;
    reflectView();
  }
  designer.drawPreviewDecorations(designer.items);
  if (compoundDialog.open) compoundEditor.drawPreviewDecorations(compoundEditor.items);
});

function activeCompound() { return compoundStack.at(-1)?.item; }

const compoundEditor = new LayoutEditor(byId("compound-editor"), {
  get: () => activeCompound()?.compound.children || [],
  set: (items) => { activeCompound().compound.children = items; },
  size: () => activeCompound()?.compound.size || [480, 320],
  zoom: () => Number(byId("compound-zoom").value),
  depth: () => compoundStack.length, capacity: 32,
  snap: () => draft.snap, grid: () => draft.grid, guides: () => false, readOnly: () => false,
  openCompound: (item) => openCompound(compoundEditor, item), saveWidget, saveDefault,
  preview: () => compoundDialog.open && activeCompound() ? { compound: activeCompound() } : undefined,
});

function openCompound(owner, item) {
  if (!item || item.kind !== "COMPOUND" || compoundStack.length >= 4) return;
  compoundStack.push({ owner, item: clone(item), selected: [...owner.selected], past: owner.past, future: owner.future });
  if (!compoundDialog.open) compoundDialog.showModal();
  compoundHeading();
  compoundEditor.reset();
}

function compoundHeading() {
  byId("compound-title").textContent = compoundStack.map(({ item }) => item.label || "Compound").join(" / ");
}

function closeCompound(apply) {
  const current = compoundStack.pop();
  if (!current) return;
  const { owner, item, selected, past, future } = current;
  owner.past = past;
  owner.future = future;
  owner.selected = new Set(selected);
  if (apply) owner.change((items) => items.map((row) => row.id === item.id ? item : row));
  else {
    owner.draw();
    owner.preview.schedule();
  }
  if (!compoundStack.length) compoundDialog.close();
  else compoundHeading();
}

compoundDialog.addEventListener("cancel", (event) => {
  event.preventDefault();
  closeCompound(false);
});
byId("compound-apply").addEventListener("click", () => closeCompound(true));
byId("compound-cancel").addEventListener("click", () => closeCompound(false));
byId("compound-zoom").addEventListener("change", () => { compoundEditor.cancelPointer(); compoundEditor.draw(false); });
byId("designer-zoom").addEventListener("change", () => {
  const zoom = Number(byId("designer-zoom").value);
  if (deviceView) previewZoom = zoom;
  else draft.zoom = zoom;
  designer.cancelPointer();
  designer.draw(false);
});

byId("canvas-open").addEventListener("click", () => fileAction(async () => {
  if (!canvasLibrary.value) return;
  if (savedDraft !== canvasSignature() && !window.confirm("Discard the unsaved canvas edits?")) return;
  const record = await json(`library/canvas?${new URLSearchParams({ id: canvasLibrary.value })}`);
  replaceDraft(record.document, record.kind === "canvas" ? record : undefined);
  notice(designerMessage, record.kind === "template" ? "Template opened as a draft copy." : "Canvas opened.");
}));
byId("canvas-new").addEventListener("click", () => fileAction(() => {
  if (savedDraft !== canvasSignature() && !window.confirm("Discard the unsaved canvas edits?")) return;
  replaceDraft(newCanvas());
  canvasLibrary.value = "";
  notice(designerMessage, "");
}));
for (const [id, copy] of [["canvas-save", false], ["canvas-copy", true]]) {
  byId(id).addEventListener("click", () => fileAction(async () => {
    const current = !copy && activeCanvas;
    const submitted = canvasBody();
    const signature = canvasSignature();
    const body = { document: submitted, ...current && { id: current.id, revision: current.revision } };
    const saved = await json("library/canvases", { body });
    activeCanvas = saved;
    if (signature === canvasSignature()) {
      // The server gives independent compound editor identities to new copies.
      draft = saved.document;
      savedDraft = canvasSignature();
      designer.draw();
    } else {
      savedDraft = JSON.stringify({ ...saved.document, selected: null });
    }
    await Promise.all([refreshCanvasLibrary(), listDesigns()]);
    canvasLibrary.value = saved.id;
    notice(designerMessage, `Saved “${saved.name}”.`);
  }));
}
byId("designer-device-view").addEventListener("click", () => {
  deviceView = !deviceView;
  designer.cancelPointer();
  reflectView();
  designer.draw();
  designer.preview.schedule();
});
for (const key of ["grid", "snap", "guides"]) byId(`designer-${key}`).addEventListener("click", () => {
  draft[key] = !draft[key];
  reflectView();
  designer.draw(false);
});
function refreshDesignerTarget() {
  refreshDesignerTarget.last = JSON.stringify([designerTarget.value, designerSize()]);
  designer.cancelPointer();
  designer.draw();
  designer.preview.schedule();
}
designerTarget.addEventListener("change", refreshDesignerTarget);
byId("designer-push").addEventListener("click", (event) => action(designerMessage, async () => {
  if (!designerTarget.value) throw new Error("Choose a target display.");
  await editOutput("push-draft", { document: canvasBody(), display_ref: JSON.parse(designerTarget.value) });
  notice(designerMessage, "Draft assigned. Check Displays for the last write.");
}, event.currentTarget));

const mosaicLibrary = byId("mosaic-library");
const mosaicGrid = byId("mosaic-layout");
const mosaicMessage = byId("mosaic-message");
const mosaicImage = byId("mosaic-image");
const mosaicFrame = byId("mosaic-frame");
const mosaicGap = byId("mosaic-gap");
const mosaicCompensate = byId("mosaic-compensate");
let mosaicCatalog;
let mosaicUrl;
let mosaicPushedSignature;
let mosaicRequest = 0;
let mosaicLayouts = new Map();
let cachedMosaicGeometry;
let dimensionsRequest = 0;
let panelChoices = [];

async function loadMosaicLayouts() {
  const { layouts, merge_layouts, defaults, bezel_limits } = await json("mosaic/layouts");
  const previous = mosaicGrid.value;
  mosaicLayouts = new Map(layouts.map((layout) => [layout.id, layout]));
  mosaicGrid.replaceChildren(...layouts.map(({ id, label }) => new Option(label, id)));
  mosaicGrid.value = mosaicLayouts.has(previous) ? previous : defaults.layout_id;
  [mosaicGap.min, mosaicGap.max] = bezel_limits;
  mosaicGap.defaultValue = defaults.bezel_gap;
  if (!previous) {
    mosaicGap.value = defaults.bezel_gap;
    mosaicCompensate.checked = defaults.compensate;
  }
  cachedMosaicGeometry = undefined;
  mosaicRequest++;
  mosaicFrame.hidden = true;
  drawSlots();
  showMosaicDimensions();
  mosaicMergeLayouts = merge_layouts;
  updateMosaicSelection();
}

async function loadMosaics() {
  try {
    if (!mosaicLayouts.size) await loadMosaicLayouts();
    mosaicCatalog = await json("library/mosaics");
  } catch (error) {
    savedDisplayMosaics = undefined;
    showDisplayMosaics();
    throw error;
  }
  setOptions(mosaicLibrary, mosaicCatalog.arrangements.map(({ name }) => [name, name]), "Choose a calibration");
  showDisplayMosaics(mosaicCatalog.arrangements);
}

function slotValues() {
  return [...byId("mosaic-slots").querySelectorAll("select")].map((select) => select.value);
}

function drawSlots(values = slotValues(), names = []) {
  const layout = mosaicLayouts.get(mosaicGrid.value);
  if (!layout) return;
  byId("mosaic-slots").replaceChildren(...Array.from({ length: layout.tile_count }, (_, index) => {
    const value = panelChoices.some(([key]) => key === values[index]) ? values[index] : "";
    const savedUnavailable = !value && names[index];
    const placeholder = savedUnavailable ? `${names[index]} · unavailable` : "Empty slot";
    const select = selectControl([["", placeholder], ...panelChoices], value, invalidateMosaic);
    return labeled(`Tile ${index + 1}`, select);
  }));
}

function mosaicShape() {
  return { layout_id: mosaicGrid.value,
    compensate: mosaicCompensate.checked, bezel_gap: mosaicGap.valueAsNumber };
}

function mosaicBody() {
  if (!mosaicLayouts.has(mosaicGrid.value)) throw new Error("Mosaic layouts are unavailable.");
  if (!mosaicGap.reportValidity() || !Number.isInteger(mosaicGap.valueAsNumber)) {
    throw new Error(`Choose a bezel gap from ${mosaicGap.min} to ${mosaicGap.max} pixels.`);
  }
  return { ...mosaicShape(), slots: slotValues().map((value) => value ? JSON.parse(value) : null) };
}

function requestMosaicGeometry(shape) {
  const key = JSON.stringify(shape);
  if (cachedMosaicGeometry?.key === key) return cachedMosaicGeometry.result;
  const result = json("mosaic/geometry", { body: shape }).catch((error) => {
    if (cachedMosaicGeometry?.result === result) cachedMosaicGeometry = undefined;
    throw error;
  });
  cachedMosaicGeometry = { key, result };
  return result;
}

async function showMosaicDimensions() {
  const dimensions = byId("mosaic-dimensions");
  const identity = ++dimensionsRequest;
  dimensions.textContent = "";
  if (!mosaicLayouts.has(mosaicGrid.value) || !mosaicGap.validity.valid || !Number.isInteger(mosaicGap.valueAsNumber)) return;
  try {
    const { size: [width, height], gap } = await requestMosaicGeometry(mosaicShape());
    if (identity === dimensionsRequest) dimensions.textContent = `${width} × ${height} px · ${gap} px bezel gap`;
  } catch {
    if (identity === dimensionsRequest) dimensions.textContent = "Mosaic dimensions unavailable.";
  }
}

function invalidateMosaic() {
  mosaicRequest++;
  mosaicFrame.hidden = true;
  showMosaicDimensions();
  notice(mosaicMessage, "Draft changed. Push Mosaic to apply it to the displays.");
}

function drawMosaicBoxes(slots, { size: [width, height], boxes }) {
  byId("mosaic-boxes").replaceChildren(...boxes.map(([left, top, right, bottom], index) => {
    const reference = slots[index];
    const name = reference ? panelChoices.find(([key]) => key === JSON.stringify(reference))?.[1] : undefined;
    const cell = text("span", [`Tile ${index + 1}`, name || (reference ? "" : "Empty")].filter(Boolean).join(" · "), "mosaic-cell");
    cell.style.left = `${100 * left / width}%`;
    cell.style.top = `${100 * top / height}%`;
    cell.style.width = `${100 * (right - left) / width}%`;
    cell.style.height = `${100 * (bottom - top) / height}%`;
    return cell;
  }));
}

function drawPushed(mosaic) {
  byId("mosaic-pushed").replaceChildren(...(mosaic ? mosaic.slots.map((slot, index) => {
    const row = document.createElement("li");
    const [left, top, right, bottom] = mosaic.boxes[index];
    row.append(text("strong", slot.name || "Empty"), text("span", `Tile ${index + 1} · ${slot.status}`),
      text("span", `(${left}, ${top}) · ${right - left} × ${bottom - top} px`));
    if (slot.status === "failed" && slot.display_ref) {
      row.append(button("Retry slice", (event) => action(mosaicMessage, async () => {
        await editOutput("retry-slice", { display_ref: slot.display_ref });
        notice(mosaicMessage, "Slice retry requested.");
      }, event.currentTarget)));
    }
    return row;
  }) : [text("li", "No Mosaic has been pushed.")]));
}

mosaicGrid.addEventListener("change", () => { drawSlots(); invalidateMosaic(); });
mosaicGap.addEventListener("input", invalidateMosaic);
mosaicGap.addEventListener("change", invalidateMosaic);
mosaicCompensate.addEventListener("change", invalidateMosaic);
byId("merge-displays").addEventListener("click", () => {
  const layout = mosaicMergeLayouts[mosaicSelection.size];
  if (!layout) return;
  mosaicGrid.value = layout;
  if (!mosaicGap.validity.valid || !Number.isInteger(mosaicGap.valueAsNumber)) mosaicGap.value = mosaicGap.defaultValue;
  mosaicLibrary.value = "";
  byId("mosaic-name").value = "";
  drawSlots([...mosaicSelection]);
  invalidateMosaic();
  location.hash = "mosaic-title";
  action(mosaicMessage, renderMosaicDraft);
});
byId("mosaic-open").addEventListener("click", () => {
  const saved = mosaicCatalog?.arrangements.find(({ name }) => name === mosaicLibrary.value);
  if (!saved || !mosaicLayouts.has(saved.arrangement.layout_id)) return;
  const { arrangement, name, slot_names: names } = saved;
  mosaicGrid.value = arrangement.layout_id;
  mosaicGap.value = arrangement.bezel_gap;
  mosaicCompensate.checked = arrangement.compensate;
  byId("mosaic-name").value = name;
  drawSlots(arrangement.slots.map((ref) => ref ? JSON.stringify(ref) : ""), names);
  invalidateMosaic();
});
byId("mosaic-save").addEventListener("click", (event) => action(mosaicMessage, async () => {
  if (!mosaicCatalog) await loadMosaics();
  const name = byId("mosaic-name").value.trim();
  const match = mosaicCatalog.arrangements.some((row) => row.name.toLowerCase() === name.toLowerCase());
  if (match && !window.confirm(`Replace calibration “${name}”?`)) return;
  try {
    await json("library/mosaics", { body: { revision: mosaicCatalog.revision, name, arrangement: mosaicBody(), replace: match } });
  } catch (error) {
    if (error.status === 409) await loadMosaics();
    throw error;
  }
  await loadMosaics();
  mosaicLibrary.value = name;
  notice(mosaicMessage, "Calibration saved.");
}, event.currentTarget));
async function renderMosaicDraft() {
  const identity = ++mosaicRequest;
  const arrangement = mosaicBody();
  const body = { document: { ...canvasBody(), size: draft.size }, arrangement };
  const { slots, ...shape } = arrangement;
  let image, coordinates;
  try {
    [image, coordinates] = await Promise.all([
      request("preview-draft", { body }).then((response) => response.blob()),
      requestMosaicGeometry(shape),
    ]);
  } catch (error) {
    if (identity === mosaicRequest) throw error;
    return;
  }
  if (identity !== mosaicRequest) return;
  if (mosaicUrl) URL.revokeObjectURL(mosaicUrl);
  mosaicUrl = URL.createObjectURL(image);
  mosaicImage.src = mosaicUrl;
  drawMosaicBoxes(slots, coordinates);
  mosaicFrame.hidden = false;
  notice(mosaicMessage, mosaicPushedSignature === JSON.stringify(body) ? "Preview rendered." : "Draft preview · Push Mosaic to apply.");
}
byId("mosaic-preview").addEventListener("click", (event) => action(mosaicMessage, renderMosaicDraft, event.currentTarget));
byId("mosaic-push").addEventListener("click", (event) => action(mosaicMessage, async () => {
  const body = { document: { ...canvasBody(), size: draft.size }, arrangement: mosaicBody() };
  await editOutput("push-mosaic", body);
  mosaicPushedSignature = JSON.stringify(body);
  notice(mosaicMessage, "Mosaic assigned. Check the pushed slices for delivery status.");
}, event.currentTarget));

let pluginSettings;
let pluginLoad;
let selectedReading;
const pluginPanel = byId("plugin-settings");
const pluginMessage = byId("plugin-message");
const sourceSettings = byId("selected-source-settings");

async function loadPlugins() {
  if (!pluginLoad) {
    pluginLoad = json("library/plugins").then((settings) => {
      pluginSettings = settings;
      drawPlugins();
    }).finally(() => {
      pluginLoad = undefined;
      drawSourceSettings();
    });
  }
  await pluginLoad;
}

function savePlugin(kind, changes) {
  return action(pluginMessage, async () => {
    try {
      pluginSettings = await json("library/plugins", { body: { revision: pluginSettings.revision, action: kind, changes } });
    } catch (error) {
      await loadPlugins();
      throw error;
    }
    drawPlugins();
    drawSourceSettings();
    notice(pluginMessage, "Plugin settings saved.");
  });
}

function pluginControls(plugin) {
  const controls = text("div", "", "editor-fields");
  controls.append(labeled("Enabled", inputControl("checkbox", plugin.enabled,
    (enabled) => savePlugin("enabled", { id: plugin.id, enabled }))));
  if (plugin.id === "system-monitor") controls.append(labeled("Include IPv6", inputControl("checkbox",
    pluginSettings.include_ipv6, (enabled) => savePlugin("ipv6", { enabled }))));
  return controls;
}

function sourceFieldControls(plugin, item) {
  const controls = text("div", "", "editor-fields");
  const update = (key, value) => savePlugin("field", { id: plugin.id, field_id: item.field.id, [key]: value });
  controls.append(
    labeled("Display name", inputControl("text", item.display, (value) => update("display", value), { maxlength: 32, required: true })),
    labeled("Show in widget catalog", inputControl("checkbox", item.picker, (value) => update("picker", value))),
  );
  if (plugin.id !== "weather") controls.append(labeled("Smoothing", selectControl(
    ["OFF", "AVERAGE OF 3", "AVERAGE OF 5"].map((value) => [value, value]), item.smoothing,
    (value) => update("smoothing", value))), labeled("Sample interval (ms)", inputControl("number", item.sample_ms,
    (value) => update("sample_ms", value), { min: plugin.id === "system-monitor" ? 1000 : 100, max: 60000, required: true })));
  return controls;
}

function selectedSourceConfig() {
  const plugin = pluginSettings?.plugins.find(({ id }) => id === selectedReading?.source_ref.plugin_id);
  const field = plugin?.fields.find((item) => item.field.id === selectedReading.field_id);
  return { plugin, field };
}

function drawSourceSettings() {
  if (!selectedReading) {
    sourceSettings.replaceChildren();
    return;
  }
  if (selectedReading.source_ref.agent_id !== status.agent.agent_id) {
    sourceSettings.replaceChildren(text("p", "Manage this source on its host."));
    return;
  }
  const { plugin, field } = selectedSourceConfig();
  if (!field) {
    sourceSettings.replaceChildren(text("p", pluginLoad ? "Loading source settings…" : "Source settings are unavailable."));
    if (!pluginLoad) sourceSettings.append(button("Reload source settings", () => {
      void action(pluginMessage, loadPlugins);
      drawSourceSettings();
    }));
    return;
  }
  sourceSettings.replaceChildren(
    text("h4", "Source settings"),
    sourceFieldControls(plugin, field),
    text("h4", plugin.name),
    pluginControls(plugin),
  );
  if (plugin.id === "weather") sourceSettings.append(weatherControls(pluginSettings.weather));
}

function drawPlugins() {
  const editor = byId("plugin-editor");
  const controls = pluginSettings.plugins.map((plugin) => {
    const fold = document.createElement("details");
    fold.dataset.plugin = plugin.id;
    fold.open = Boolean([...editor.querySelectorAll("details[open]")].find((row) => row.dataset.plugin === plugin.id));
    fold.append(text("summary", plugin.name), pluginControls(plugin));
    if (plugin.id === "weather") fold.append(weatherControls(pluginSettings.weather));
    if (plugin.fields.length) {
      const select = selectControl(plugin.fields.map((item) => [item.field.id, item.display]), "", showField);
      const previous = [...editor.querySelectorAll("details")].find((row) => row.dataset.plugin === plugin.id);
      select.value = previous?.querySelector("select[data-field-choice]")?.value || plugin.fields[0].field.id;
      select.dataset.fieldChoice = "";
      const settings = document.createElement("div");
      function showField() {
        const item = plugin.fields.find((field) => field.field.id === select.value);
        settings.replaceChildren(...(item ? [sourceFieldControls(plugin, item)] : []));
      }
      showField();
      fold.append(labeled("Field", select), settings);
    }
    return fold;
  });
  editor.replaceChildren(...controls);
}

function weatherControls(weather) {
  const frame = text("div", "", "editor-fields");
  const city = inputControl("text", "", () => {}, { maxlength: 100 });
  const country = inputControl("text", "", () => {}, { maxlength: 2 });
  const results = document.createElement("select");
  let places = [];
  frame.append(labeled("Fetch live weather", inputControl("checkbox", weather.enabled,
    (enabled) => savePlugin("weather", { enabled }))),
    labeled("Use approximate automatic location", inputControl("checkbox", weather.automatic,
      (automatic) => savePlugin("weather", { automatic }))),
    text("p", weather.location ? `Saved city: ${weather.location.name}, ${weather.location.country}` : "No manual city saved."),
    labeled("City search", city), labeled("Country code", country),
    button("Search cities", (event) => action(pluginMessage, async () => {
      const params = new URLSearchParams({ query: city.value.trim(), country_code: country.value.trim() });
      places = (await json(`weather/places?${params}`, { signal: AbortSignal.timeout(10000) })).places;
      setOptions(results, places.map((place, index) => [String(index), [place.name, place.admin1, place.country].filter(Boolean).join(", ")]),
        places.length ? "Choose a city" : "No matching cities");
    }, event.currentTarget)),
    labeled("Matching cities", results), button("Use this city", () => {
      if (results.value !== "" && places[Number(results.value)]) savePlugin("weather", {
        automatic: false, location: places[Number(results.value)],
      });
    }));
  const attribution = text("a", "Weather data by Open-Meteo");
  attribution.href = "https://open-meteo.com/";
  attribution.target = "_blank";
  attribution.rel = "noopener noreferrer";
  frame.append(attribution);
  return frame;
}

pluginPanel.addEventListener("toggle", () => { if (pluginPanel.open) action(pluginMessage, loadPlugins); });
document.addEventListener("studio-source-selected", ({ detail }) => {
  selectedReading = detail;
  if (detail?.source_ref.agent_id === status.agent.agent_id && !selectedSourceConfig().field) {
    void action(pluginMessage, loadPlugins);
  }
  drawSourceSettings();
});

document.addEventListener("studio-locked", () => {
  authoringEpoch = undefined;
  dimensionsRequest++;
  mosaicRequest++;
  mosaicFrame.hidden = true;
  if (compoundDialog.open) compoundDialog.close();
});
document.addEventListener("studio-status", ({ detail: next }) => {
  panelChoices = next.panels.map((panel) => [JSON.stringify(panel.display_ref), panel.name]);
  setOptions(designerTarget, next.panels.map((panel) => {
    const size = panel.overlay?.canvas_size;
    const name = size ? `Screen overlay · ${panel.display_ref.device_key} · ${size.join(" × ")} px` : panel.name;
    return [JSON.stringify(panel.display_ref), name];
  }), "Choose a display");
  if (refreshDesignerTarget.last !== JSON.stringify([designerTarget.value, designerSize()])) refreshDesignerTarget();
  const current = JSON.stringify(panelChoices);
  if (current !== drawSlots.last) {
    const previousSlots = slotValues();
    drawSlots();
    const currentSlots = slotValues();
    if (previousSlots.some((value, index) => value && !currentSlots[index])) invalidateMosaic();
    drawSlots.last = current;
  }
  const nextMosaic = JSON.stringify(next.mosaic);
  if (nextMosaic !== drawPushed.last) {
    drawPushed(next.mosaic);
    drawPushed.last = nextMosaic;
  }
  if (next.epoch !== authoringEpoch) {
    authoringEpoch = next.epoch;
    action(designerMessage, async () => {
      await loadAuthoring();
      if (compoundStack.length && !compoundDialog.open) compoundDialog.showModal();
    });
  }
});

document.addEventListener("studio-sources", ({ detail: { sources, catalog: savedCatalog } }) => {
  const catalog = sources.map(({ source_ref, label, unit, kind, picker, accent, field_id }) => ({
    source_ref, label, unit, kind, picker, accent, field_id,
  }));
  if (JSON.stringify(catalog) !== JSON.stringify(authoringSources)) {
    authoringSources = catalog;
    editSettings.sources = catalog;
    designer.refreshCatalog();
    compoundEditor.refreshCatalog();
    if (!designer.inspector.contains(document.activeElement)) designer.drawInspector();
    if (!compoundEditor.inspector.contains(document.activeElement)) compoundEditor.drawInspector();
  }
  const definitions = savedCatalog.map((entry) => {
    const live = entry.catalog_id === "basic/host" && catalog.find((source) =>
      source.source_ref.agent_id === status.agent.agent_id && source.source_ref.source_id === entry.source_id);
    return live ? { ...entry, source_ref: live.source_ref } : entry;
  });
  if (JSON.stringify(definitions) !== JSON.stringify(editSettings.catalog)) {
    editSettings.catalog = definitions;
    designer.refreshCatalog();
    compoundEditor.refreshCatalog();
  }
  const visible = byId("designer-editor").getBoundingClientRect();
  if (compoundDialog.open) compoundEditor.preview.schedule();
  else if (visible.bottom > 0 && visible.top < innerHeight) designer.preview.schedule();
});

designer.reset();
reflectView();
drawSlots();
showMosaicDimensions();
drawPushed(null);
if (status) document.dispatchEvent(new CustomEvent("studio-status", { detail: status }));
