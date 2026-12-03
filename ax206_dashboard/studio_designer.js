/* Draft editing shared by canvases and compound contents. */
const displayKinds = ["GAUGE", "READOUT", "METER", "SPARKLINE", "CLOCK", "TEXT"];
const editSettings = {
  sources: [], catalog: [], widgets: [], defaults: { kinds: {} },
  refreshWidgets: async () => {},
};
const clone = (value) => structuredClone(value);
const limit = (value, min, max) => Math.min(max, Math.max(min, value));
const sourceKey = (ref) => JSON.stringify([ref.agent_id, ref.plugin_id, ref.source_id, ref.version]);
const catalogKey = (entry) => entry.catalog_id || `${sourceKey(entry.source_ref)}:${entry.field_id || ""}`;

function button(label, perform) {
  const control = text("button", label);
  control.type = "button";
  control.addEventListener("click", perform);
  return control;
}

function labeled(label, control) {
  const wrapper = text("label", label, "editor-field");
  wrapper.append(control);
  return wrapper;
}

function selectControl(pairs, value, commit) {
  const control = document.createElement("select");
  for (const [key, caption] of pairs) control.add(new Option(caption, key));
  control.value = value ?? "";
  control.addEventListener("change", () => commit(control.value));
  return control;
}

function inputControl(type, value, commit, limits = {}) {
  const control = document.createElement("input");
  control.type = type;
  for (const [key, boundary] of Object.entries(limits)) control.setAttribute(key, boundary === true ? "" : boundary);
  if (type === "checkbox") control.checked = Boolean(value);
  else control.value = value ?? "";
  control.addEventListener("change", () => {
    if (!control.reportValidity()) { control.value = value; return; }
    commit(type === "checkbox" ? control.checked : type === "number" ? control.valueAsNumber : control.value);
  });
  return control;
}

class PreviewPump {
  constructor(image, message, body) {
    Object.assign(this, { image, message, body, generation: 0, running: false });
  }

  schedule() {
    this.generation++;
    this.pending = true;
    if (!this.running) this.render();
  }

  async render() {
    this.pending = false;
    const body = this.body();
    if (!body || !token) return;
    this.running = true;
    const generation = this.generation;
    try {
      const response = await request("preview-draft", { body });
      const blob = await response.blob();
      if (generation !== this.generation || !this.body()) return;
      const previous = this.url;
      this.url = URL.createObjectURL(blob);
      this.image.src = this.url;
      if (previous) URL.revokeObjectURL(previous);
      if (studioPreferences.developer_mode && studioPreferences.highlight_redraw &&
          !studioPreferences.reduce_motion && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
        this.image.animate([{ opacity: 0.6 }, { opacity: 1 }], 180);
      }
      this.message.textContent = "";
    } catch (error) {
      if (generation === this.generation) this.message.textContent = error.message;
    } finally {
      this.running = false;
      if (this.pending) this.render();
    }
  }
}

function freshWidgetIds(widget, root = true) {
  widget.id = crypto.randomUUID();
  if (widget.kind === "COMPOUND") {
    widget.editor_id = crypto.randomUUID().replaceAll("-", "");
    widget.compound.children.forEach((child) => freshWidgetIds(child, false));
  }
  if (root) delete widget.group;
  return widget;
}

class LayoutEditor {
  constructor(container, options) {
    this.options = options;
    this.selected = new Set();
    this.past = [];
    this.future = [];
    this.saved = document.createElement("select");
    this.catalog = document.createElement("select");
    displayKinds.forEach((kind) => this.catalog.add(new Option(kind, kind)));
    this.undo = button("Undo", () => this.history(false));
    this.redo = button("Redo", () => this.history(true));
    this.remove = button("Delete", () => this.change((items) => items.filter((item) => !this.selected.has(item.id))));
    this.make = button("Make compound", () => this.makeCompound());
    this.editContents = button("Edit contents", () => this.options.openCompound(this.single()));
    this.addSaved = button("Add saved widget", () => {
      const entry = editSettings.widgets.find((item) => item.id === this.saved.value);
      if (entry) this.add(freshWidgetIds(clone(entry.widget)));
    });
    const toolbar = text("div", "", "actions editor-tools");
    this.sourceCatalog = document.createElement("select");
    toolbar.append(labeled("Display type", this.catalog), button("Add widget", () => this.add(this.newWidget(this.catalog.value))),
      labeled("Source catalog", this.sourceCatalog), button("Add source", () => this.addSource()),
      this.undo, this.redo, this.remove, this.make, this.editContents);
    const reusable = text("div", "", "actions editor-tools");
    reusable.append(labeled("Saved widget", this.saved), this.addSaved);
    const board = text("div", "", "layout-board");
    this.picture = document.createElement("img");
    this.picture.alt = "Engine-rendered layout";
    this.overlays = text("div", "", "edit-overlays");
    this.previewBounds = text("div", "", "preview-bounds");
    this.previewBounds.setAttribute("aria-hidden", "true");
    board.append(this.picture, this.overlays, this.previewBounds);
    this.exampleNote = text("p", "Preview includes example or static values.", "settings-hint");
    this.exampleNote.hidden = true;
    this.board = board;
    this.message = text("p", "", "notice");
    this.message.setAttribute("role", "status");
    this.layers = text("div", "", "editor-layers");
    this.inspector = text("div", "", "editor-inspector");
    const main = text("div", "", "editor-main");
    if (options.pageGrid) main.classList.add("page-grid-row", "workspace-panels");
    const sidebar = text("div", "", "editor-sidebar");
    const widgets = text("section", "", "card editor-library");
    widgets.append(text("h3", "Widgets"), toolbar, reusable);
    const layers = text("section", "", "card editor-layer-panel");
    layers.append(text("h3", "Layers"), this.layers);
    sidebar.append(widgets, layers);
    const artwork = text("section", "", "card editor-artwork");
    artwork.append(text("h3", "Canvas"));
    if (options.canvasTools) artwork.append(options.canvasTools);
    const viewport = text("div", "", "editor-viewport");
    viewport.append(board);
    artwork.append(viewport, this.exampleNote, this.message);
    this.inspector.classList.add("card");
    main.append(sidebar, artwork, this.inspector);
    container.append(main);
    this.preview = new PreviewPump(this.picture, this.message, options.preview);

    board.addEventListener("pointerdown", (event) => {
      if (event.target === board || event.target === this.overlays) {
        this.selected.clear();
        this.draw();
      }
    });
    board.addEventListener("pointermove", (event) => this.movePointer(event));
    board.addEventListener("pointerup", (event) => this.endPointer(event));
    board.addEventListener("pointercancel", () => this.cancelPointer());
    board.addEventListener("lostpointercapture", () => this.cancelPointer());
    container.addEventListener("keydown", (event) => this.key(event));
  }

  get items() { return this.options.get(); }

  single() {
    return this.selected.size === 1 ? this.items.find((item) => this.selected.has(item.id)) : undefined;
  }

  reset(selected) {
    this.cancelPointer();
    this.past = [];
    this.future = [];
    this.selected = new Set(selected ? [selected] : []);
    this.draw();
    this.preview.schedule();
  }

  change(update, selected = this.selected) {
    const previous = clone(this.items);
    const items = update(clone(previous));
    this.commit(previous, items, selected);
  }

  commit(previous, items, selected = this.selected) {
    if (JSON.stringify(previous) !== JSON.stringify(items)) {
      this.past.push(previous);
      if (this.past.length > 100) this.past.shift();
      this.future = [];
      this.options.set(items);
    }
    this.selected = new Set(selected);
    this.draw();
    this.preview.schedule();
  }

  history(forward) {
    const from = forward ? this.future : this.past;
    const to = forward ? this.past : this.future;
    if (!from.length) return;
    to.push(clone(this.items));
    this.options.set(from.pop());
    this.draw();
    this.preview.schedule();
  }

  newWidget(kind, source) {
    const preset = clone(editSettings.defaults.kinds[kind] || {});
    return {
      id: crypto.randomUUID(), kind, label: source?.label || kind, value: source?.value ?? "", unit: source?.unit || "",
      accent: source?.accent || "#e8ecef", x: 8, y: 8, w: 144, h: 62, ...preset,
      ...(source?.source_ref ? { source_ref: clone(source.source_ref) } : {}),
    };
  }

  addSource() {
    const source = [...editSettings.sources, ...editSettings.catalog].find((item) =>
      catalogKey(item) === this.sourceCatalog.value);
    if (source) this.add(this.newWidget(source.kind || "READOUT", source));
  }

  add(item) {
    const [width, height] = this.options.size();
    item.x = limit(item.x, 0, width - 1);
    item.y = limit(item.y, 0, height - 1);
    item.w = limit(item.w, 1, width - item.x);
    item.h = limit(item.h, 1, height - item.y);
    if (this.items.length >= this.options.capacity) {
      notice(this.message, `This layout can contain up to ${this.options.capacity} items.`, true);
      return;
    }
    this.change((items) => [...items, item], [item.id]);
  }

  makeCompound() {
    const chosen = this.items.filter((item) => this.selected.has(item.id));
    if (chosen.length > 32 || this.options.depth() >= 4) return;
    const tooDeep = (item, depth) => item.kind === "COMPOUND" &&
      (depth >= 4 || item.compound.children.some((child) => tooDeep(child, depth + 1)));
    if (chosen.some((item) => tooDeep(item, this.options.depth() + 1))) {
      notice(this.message, "A canvas can contain up to four compound levels.", true);
      return;
    }
    const left = chosen.length ? Math.min(...chosen.map((item) => item.x)) : 8;
    const top = chosen.length ? Math.min(...chosen.map((item) => item.y)) : 8;
    const right = chosen.length ? Math.max(...chosen.map((item) => item.x + item.w)) : left + 144;
    const bottom = chosen.length ? Math.max(...chosen.map((item) => item.y + item.h)) : top + 100;
    const id = crypto.randomUUID();
    const compound = { id, editor_id: id.replaceAll("-", ""), kind: "COMPOUND", x: left, y: top,
      w: right - left, h: bottom - top, label: "Compound", compound: {
        version: 1, size: [right - left, bottom - top],
        children: chosen.map((item) => ({ ...clone(item), x: item.x - left, y: item.y - top })),
      } };
    if (!chosen.length) this.add({ ...compound, ...clone(editSettings.defaults.kinds.COMPOUND || {}) });
    else this.change((items) => {
      const index = items.findIndex((item) => this.selected.has(item.id));
      return items.flatMap((item, position) => position === index ? [compound] : this.selected.has(item.id) ? [] : [item]);
    }, [id]);
  }

  select(id, multiple) {
    if (!multiple) this.selected.clear();
    if (multiple && this.selected.has(id)) this.selected.delete(id);
    else this.selected.add(id);
    this.draw();
  }

  update(id, callback, redraw = true) {
    if (redraw) {
      this.change((items) => items.map((item) => item.id === id ? callback(item) || item : item));
      return;
    }
    const previous = clone(this.items);
    const items = clone(previous);
    const item = items.find((candidate) => candidate.id === id);
    callback(item);
    this.past.push(previous);
    if (this.past.length > 100) this.past.shift();
    this.future = [];
    this.options.set(items);
    this.draw(false);
    this.preview.schedule();
  }

  key(event) {
    if (["INPUT", "SELECT", "TEXTAREA"].includes(event.target.tagName)) return;
    const key = event.key.toLowerCase();
    if ((event.ctrlKey || event.metaKey) && ["z", "y"].includes(key)) {
      event.preventDefault();
      this.history(key === "y" || event.shiftKey);
    }
    if (event.key === "Escape" && this.gesture) {
      event.preventDefault();
      this.cancelPointer();
      return;
    }
    const direction = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (direction && event.target.closest(".widget-hit") && this.selected.size) {
      event.preventDefault();
      const step = event.shiftKey ? 10 : 1;
      const focusId = event.target.dataset.id;
      this.change((items) => this.shift(items, direction[0] * step, direction[1] * step));
      this.overlays.querySelectorAll(".widget-hit").forEach((hit) => { if (hit.dataset.id === focusId) hit.focus(); });
    }
  }

  shift(items, dx, dy) {
    const chosen = items.filter((item) => this.selected.has(item.id));
    if (!chosen.length) return items;
    const [width, height] = this.options.size();
    const [left, top, right, bottom] = [
      Math.min(...chosen.map((item) => item.x)), Math.min(...chosen.map((item) => item.y)),
      Math.max(...chosen.map((item) => item.x + item.w)), Math.max(...chosen.map((item) => item.y + item.h)),
    ];
    dx = limit(dx, Math.min(0, -left), Math.max(0, width - right));
    dy = limit(dy, Math.min(0, -top), Math.max(0, height - bottom));
    chosen.forEach((item) => { item.x += dx; item.y += dy; });
    return items;
  }

  startPointer(event, id, resize) {
    if (event.button !== 0 || this.options.readOnly()) return;
    event.preventDefault();
    if (event.shiftKey) { this.select(id, true); return; }
    if (!this.selected.has(id)) this.select(id, false);
    const previous = clone(this.items);
    this.gesture = { pointer: event.pointerId, x: event.clientX, y: event.clientY, id, resize, previous, items: previous };
    this.board.setPointerCapture(event.pointerId);
  }

  movePointer(event) {
    const gesture = this.gesture;
    if (!gesture || gesture.pointer !== event.pointerId) return;
    const [width, height] = this.options.size();
    const bounds = this.board.getBoundingClientRect();
    const step = this.options.snap() ? 8 : 1;
    const dx = Math.round((event.clientX - gesture.x) * width / bounds.width / step) * step;
    const dy = Math.round((event.clientY - gesture.y) * height / bounds.height / step) * step;
    const items = clone(gesture.previous);
    if (gesture.resize) {
      const item = items.find((row) => row.id === gesture.id);
      item.w = limit(item.w + dx, 1, Math.max(1, width - item.x));
      item.h = limit(item.h + dy, 1, Math.max(1, height - item.y));
    } else this.shift(items, dx, dy);
    gesture.items = items;
    this.drawOverlays(items);
  }

  endPointer(event) {
    const gesture = this.gesture;
    if (!gesture || gesture.pointer !== event.pointerId) return;
    this.gesture = undefined;
    this.commit(gesture.previous, gesture.items);
  }

  cancelPointer() {
    if (!this.gesture) return;
    const { pointer } = this.gesture;
    this.gesture = undefined;
    if (this.board.hasPointerCapture(pointer)) this.board.releasePointerCapture(pointer);
    this.drawOverlays(this.items);
  }

  refreshCatalog() {
    const live = editSettings.sources.filter((item) => item.picker !== false).map((item) => [
      catalogKey(item), `${item.label} · ${item.source_ref.agent_id.slice(0, 8)}`,
    ]);
    const catalog = editSettings.catalog.map((item) => [item.catalog_id, `${item.label} · ${item.plugin_name}`]);
    setOptions(this.sourceCatalog, [...live, ...catalog], "Choose a source");
    setOptions(this.saved, editSettings.widgets.map((item) => [item.id, item.name]), "Choose a saved widget");
  }

  draw(inspect = true) {
    this.board.closest(".editor-main").dataset.readOnly = this.options.readOnly();
    this.selected = new Set([...this.selected].filter((id) => this.items.some((item) => item.id === id)));
    const [width, height] = this.options.size();
    this.board.style.aspectRatio = `${width} / ${height}`;
    const zoom = this.options.zoom();
    this.board.style.width = zoom ? `${width * zoom / 100}px`
      : `min(100%, calc(var(--editor-fit-height) * ${width / height}))`;
    this.board.style.setProperty("--grid-size", `${800 / width}% ${800 / height}%`);
    this.board.dataset.grid = this.options.grid();
    this.board.dataset.guides = this.options.guides();
    this.undo.disabled = !this.past.length;
    this.redo.disabled = !this.future.length;
    this.remove.disabled = !this.selected.size;
    this.editContents.disabled = this.single()?.kind !== "COMPOUND";
    this.make.disabled = this.options.depth() >= 4 || this.selected.size > 32;
    this.make.textContent = this.selected.size ? "Make compound" : "New compound";
    this.refreshCatalog();
    this.drawOverlays(this.items);
    this.layers.replaceChildren(...this.items.map((item) => {
      const layer = button(item.label || item.kind, (event) => this.select(item.id, event.shiftKey));
      layer.append(text("small", item.kind));
      layer.setAttribute("aria-pressed", this.selected.has(item.id));
      return layer;
    }));
    if (!this.items.length) this.layers.append(text("p", "No widgets on this canvas."));
    if (inspect) this.drawInspector();
  }

  drawOverlays(items) {
    const [width, height] = this.options.size();
    this.drawPreviewDecorations(items);
    this.overlays.hidden = this.options.readOnly();
    this.overlays.replaceChildren(...items.map((item) => {
      const hit = button("", () => this.select(item.id, false));
      hit.className = "widget-hit";
      hit.setAttribute("aria-label", `Select ${item.label || item.kind}. Use arrow keys to move.`);
      hit.setAttribute("aria-pressed", this.selected.has(item.id));
      hit.dataset.id = item.id;
      hit.style.left = `${100 * item.x / width}%`;
      hit.style.top = `${100 * item.y / height}%`;
      hit.style.width = `${100 * item.w / width}%`;
      hit.style.height = `${100 * item.h / height}%`;
      hit.addEventListener("pointerdown", (event) => this.startPointer(event, item.id, false));
      hit.addEventListener("dblclick", () => { if (item.kind === "COMPOUND") this.options.openCompound(item); });
      return hit;
    }));
    const item = items.find((row) => this.selected.size === 1 && this.selected.has(row.id));
    if (item) {
      const resize = button("", () => this.inspector.querySelector("input[type=number]")?.focus());
      resize.className = "widget-resize";
      resize.setAttribute("aria-label", "Resize widget or edit its numeric dimensions");
      resize.style.left = `${100 * (item.x + item.w) / width}%`;
      resize.style.top = `${100 * (item.y + item.h) / height}%`;
      resize.addEventListener("pointerdown", (event) => this.startPointer(event, item.id, true));
      this.overlays.append(resize);
    }
  }

  drawPreviewDecorations(items) {
    const showBounds = this.options.readOnly() && studioPreferences.developer_mode && studioPreferences.widget_bounds;
    this.previewBounds.hidden = !showBounds;
    if (showBounds) {
      const [width, height] = this.options.size();
      this.previewBounds.replaceChildren(...items.map((item) => {
        const bounds = document.createElement("span");
        bounds.style.left = (100 * item.x / width) + "%";
        bounds.style.top = (100 * item.y / height) + "%";
        bounds.style.width = (100 * item.w / width) + "%";
        bounds.style.height = (100 * item.h / height) + "%";
        return bounds;
      }));
    }
    const hasStatic = (widget) => widget.compound ? widget.compound.children.some(hasStatic)
      : widget.kind !== "CLOCK" && !widget.source_ref && !widget.source && Boolean(widget.value);
    this.exampleNote.hidden = studioPreferences.mark_example_data === false || !items.some(hasStatic);
  }

  drawInspector() {
    const item = this.single();
    this.inspector.replaceChildren(text("h3", "Inspector"));
    if (!item) {
      if (this.selected.size > 1) this.alignment();
      else this.inspector.append(text("p", "Select a widget to edit its layout and style."));
      return;
    }
    const layout = text("div", "", "editor-fields");
    const update = (change, full = false) => this.update(item.id, change, full);
    layout.append(labeled("Label", inputControl("text", item.label, (value) => update((draft) => { draft.label = value; }),
      { maxlength: 120 })));
    if (item.kind !== "COMPOUND") {
      layout.append(labeled("Display as", selectControl(displayKinds.map((kind) => [kind, kind]), item.kind,
        (value) => update((draft) => { draft.kind = value; }, true))));
      layout.append(labeled("Value text", inputControl("text", item.value, (value) => update((draft) => { draft.value = value; }))));
      layout.append(labeled("Unit", inputControl("text", item.unit, (value) => update((draft) => { draft.unit = value; }))));
      this.binding(layout, item, "source_ref", "Source");
      if (item.kind === "SPARKLINE") this.binding(layout, item, "secondary_source_ref", "Second source");
    }
    layout.append(labeled("Accent", inputControl("color", item.accent || "#e8ecef", (value) => update((draft) => { draft.accent = value; }))));
    const [width, height] = this.options.size();
    for (const [key, caption, max] of [["x", "X", width], ["y", "Y", height], ["w", "Width", width], ["h", "Height", height]]) {
      const dimension = key === "w" || key === "h";
      layout.append(labeled(caption, inputControl("number", item[key], (value) => update((draft) => {
        draft[key] = value;
        if (this.options.depth()) {
          draft.x = limit(draft.x, 0, width - 1);
          draft.y = limit(draft.y, 0, height - 1);
          draft.w = limit(draft.w, 1, width - draft.x);
          draft.h = limit(draft.h, 1, height - draft.y);
        }
      }, true), { min: dimension ? 1 : this.options.depth() ? 0 : -4096, max: this.options.depth() ? max : 4096, required: true })));
    }
    this.inspector.append(layout);
    this.alignment();
    this.styleInspector(item);
    if (item.kind === "COMPOUND") this.inspector.append(button("Save to widget library", () => this.options.saveWidget(this.single())));
    this.inspector.append(button("Use size and style as default", () => this.options.saveDefault(this.single())));
    this.inspector.append(button("Restore factory default", () => this.options.saveDefault(this.single(), true)));
  }

  alignment() {
    const [width, height] = this.options.size();
    const controls = text("div", "", "actions alignment");
    controls.setAttribute("role", "group");
    controls.setAttribute("aria-label", "Alignment");
    for (const [label, icon, axis, edge] of [
      ["Align left", "left", "x", 0], ["Center horizontally", "center", "x", .5], ["Align right", "right", "x", 1],
      ["Align top", "top", "y", 0], ["Center vertically", "middle", "y", .5], ["Align bottom", "bottom", "y", 1],
    ]) {
      const control = button("", () => this.change((items) => {
        const chosen = items.filter((item) => this.selected.has(item.id));
        const dim = axis === "x" ? "w" : "h";
        const span = axis === "x" ? width : height;
        const start = chosen.length > 1 ? Math.min(...chosen.map((item) => item[axis])) : 0;
        const end = chosen.length > 1 ? Math.max(...chosen.map((item) => item[axis] + item[dim])) : span;
        chosen.forEach((item) => { item[axis] = Math.round(start + (end - start - item[dim]) * edge); });
        return items;
      }));
      control.setAttribute("aria-label", label);
      control.title = label;
      const image = document.createElement("img");
      image.src = `/brand/align-${icon}.svg`;
      image.alt = "";
      control.append(image);
      controls.append(control);
    }
    this.inspector.append(controls);
  }

  binding(layout, item, key, caption) {
    const secondary = key === "secondary_source_ref";
    const bound = item[key];
    const legacy = item[secondary ? "secondary_source" : "source"];
    const variants = new Map();
    for (const source of editSettings.sources) {
      const ident = sourceKey(source.source_ref);
      if (!variants.has(ident)) variants.set(ident, `${source.label} · ${source.source_ref.agent_id.slice(0, 8)}`);
    }
    const options = [...variants];
    const value = bound ? sourceKey(bound) : legacy ? "legacy" : "";
    if (bound && !options.some(([ref]) => ref === value)) options.unshift([value, `${bound.source_id} · unavailable`]);
    if (legacy && !bound) options.unshift(["legacy", `${legacy} · existing binding`]);
    layout.append(labeled(caption, selectControl([["", "None"], ...options], value, (selected) => {
      if (selected === "legacy") return;
      this.update(item.id, (draft) => {
        const source = editSettings.sources.find((candidate) => sourceKey(candidate.source_ref) === selected);
        delete draft[key];
        if (secondary) delete draft.secondary_source;
        else { draft.source = ""; draft.plugin = ""; }
        if (source) {
          draft[key] = clone(source.source_ref);
          if (!secondary) draft.unit = source.unit || "";
        }
      });
    })));
  }

  styleInspector(item) {
    const fold = document.createElement("details");
    fold.append(text("summary", "Style"));
    const grid = text("div", "", "editor-fields");
    const style = item.style || {};
    const edit = (change) => this.update(item.id, (draft) => {
      draft.style ||= { version: 1 };
      change(draft.style);
    }, false);
    const align = [["", "Inherit"], ["left", "Left"], ["center", "Center"], ["right", "Right"]];
    const vertical = [["", "Inherit"], ["top", "Top"], ["middle", "Middle"], ["bottom", "Bottom"]];
    for (const [key, caption, options] of [["align", "Horizontal alignment", align], ["valign", "Vertical alignment", vertical],
      ["label_position", "Label placement", [["", "Default"], ...["top", "bottom", "left", "right"].map((edge) => [edge, edge])]]]) {
      grid.append(labeled(caption, selectControl(options, style[key], (value) => edit((draft) => {
        if (value) draft[key] = value;
        else delete draft[key];
      }))));
    }
    for (const side of ["top", "right", "bottom", "left"]) {
      grid.append(labeled(`Padding ${side}`, inputControl("number", style.padding?.[side] || 0, (value) => edit((draft) => {
        draft.padding ||= { top: 0, right: 0, bottom: 0, left: 0 };
        draft.padding[side] = value;
      }), { min: 0, max: 4096, required: true })));
    }
    fold.append(grid);
    const parts = { label: "Label" };
    if (item.kind !== "COMPOUND") parts.value = "Value";
    if (["READOUT", "GAUGE", "METER", "SPARKLINE"].includes(item.kind)) parts.unit = "Unit";
    if (item.kind === "CLOCK") parts.date = "Date";
    if (item.kind === "READOUT") parts.footer = "Location or status";
    if (item.kind === "SPARKLINE") Object.assign(parts, { secondary_value: "Second value",
      secondary_unit: "Second unit", interface_name: "Interface name", ip_address: "IP address", status: "Empty graph message" });
    if (item.kind === "SPARKLINE") {
      const switches = text("div", "", "editor-fields");
      for (const [key, caption] of [["show_interface_name", "Show interface name"], ["show_ip_address", "Show IP address"]]) {
        switches.append(labeled(caption, inputControl("checkbox", item[key] ?? true, (value) => {
          this.update(item.id, (draft) => { draft[key] = value; }, false);
        })));
      }
      fold.append(switches);
    }
    for (const [key, label] of Object.entries(parts)) {
      const element = style.elements?.[key] || {};
      const editPart = (change) => edit((draft) => {
        draft.elements ||= {};
        draft.elements[key] ||= {};
        change(draft.elements[key]);
      });
      const field = document.createElement("fieldset");
      field.className = "editor-fields";
      const autofit = inputControl("checkbox", element.autofit ?? true, (value) => editPart((part) => {
        part.autofit = value;
        if (!value && !part.font) {
          mode.value = "px";
          size.disabled = false;
          part.font = { mode: "px", size: Number(size.value) || 16 };
        }
      }));
      field.append(text("legend", label),
        labeled("Visible", inputControl("checkbox", element.visible ?? true, (value) => editPart((part) => { part.visible = value; }))),
        labeled("Autofit", autofit),
        labeled("Align", selectControl(align, element.align, (value) => editPart((part) => {
          if (value) part.align = value; else delete part.align;
        }))),
        labeled("Vertical align", selectControl(vertical, element.valign, (value) => editPart((part) => {
          if (value) part.valign = value; else delete part.valign;
        }))));
      const size = inputControl("number", element.font?.size || 16, (value) => editPart((part) => {
        part.font = { mode: mode.value || "px", size: value };
      }), { min: 1, max: 256, required: true });
      const mode = selectControl([["", "Auto"], ["px", "Pixels"], ["percent", "% height"]], element.font?.mode, (value) => {
        size.disabled = !value;
        editPart((part) => {
          if (value) {
            if (!part.font) part.autofit = autofit.checked = false;
            part.font = { mode: value, size: Number(size.value) || 16 };
          } else {
            delete part.font;
            part.autofit = autofit.checked = true;
          }
        });
      });
      size.disabled = !mode.value;
      field.append(labeled("Font units", mode), labeled("Size", size));
      fold.append(field);
    }
    fold.append(button("Reset widget style", () => this.update(item.id, (draft) => { delete draft.style; })));
    this.inspector.append(fold);
  }
}
