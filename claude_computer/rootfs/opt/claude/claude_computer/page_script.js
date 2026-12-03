// Injected into every page the browser toolset reads. Builds a compact accessibility
// tree with stable element references (ref_N), resolves references to points, and
// fills form fields. Re-running it on the same document is a no-op.
(() => {
  if (window.__cc && window.__cc.version === 3) return;

  const refs = new Map(); // ref -> WeakRef(element)
  const ids = new WeakMap(); // element -> ref
  const state = { counter: 0 };

  const INTERACTIVE_ROLES = new Set([
    "button", "link", "checkbox", "radio", "textbox", "searchbox", "combobox", "listbox",
    "option", "menuitem", "menuitemcheckbox", "menuitemradio", "tab", "switch", "slider",
    "spinbutton", "treeitem",
  ]);
  const LANDMARK_TAGS = {
    HEADER: "banner", NAV: "navigation", MAIN: "main", FOOTER: "contentinfo",
    ASIDE: "complementary", FORM: "form", ARTICLE: "article", DIALOG: "dialog",
  };
  const STRUCTURE_ROLES = new Set([
    "banner", "navigation", "main", "contentinfo", "complementary", "form", "article",
    "dialog", "alertdialog", "region", "list", "listitem", "table", "row", "cell",
    "columnheader", "rowheader", "heading", "img", "menu", "menubar", "tablist", "tabpanel",
    "toolbar", "group", "radiogroup", "alert", "status", "tree", "grid",
  ]);
  const SKIP_TAGS = new Set([
    "SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "META", "LINK", "HEAD", "TITLE", "BASE", "PARAM",
    "SOURCE", "TRACK", "PATH", "DEFS", "CLIPPATH", "SYMBOL", "USE", "G",
  ]);
  const LEAF_ROLES = new Set([
    "button", "link", "checkbox", "radio", "textbox", "searchbox", "combobox", "option",
    "menuitem", "menuitemcheckbox", "menuitemradio", "tab", "switch", "slider", "spinbutton",
    "heading", "img",
  ]);

  function refOf(el) {
    let ref = ids.get(el);
    if (!ref) {
      ref = "ref_" + (++state.counter);
      ids.set(el, ref);
    }
    refs.set(ref, new WeakRef(el));
    return ref;
  }

  function get(ref) {
    const weak = refs.get(ref);
    const el = weak && weak.deref();
    return el && el.isConnected ? el : null;
  }

  function clean(text, max) {
    if (!text) return "";
    let out = String(text).replace(/\s+/g, " ").trim();
    if (out.length > max) out = out.slice(0, max - 1) + "…";
    return out;
  }

  function quote(text) {
    return '"' + text.replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"';
  }

  function inputRole(el) {
    const type = (el.getAttribute("type") || "text").toLowerCase();
    if (type === "hidden") return null;
    if (["button", "submit", "reset", "image"].includes(type)) return "button";
    if (type === "checkbox") return "checkbox";
    if (type === "radio") return "radio";
    if (type === "range") return "slider";
    if (type === "number") return "spinbutton";
    if (type === "search") return "searchbox";
    if (type === "file") return "button";
    return "textbox";
  }

  function roleOf(el) {
    const explicit = (el.getAttribute("role") || "").trim().split(/\s+/)[0];
    if (explicit && explicit !== "presentation" && explicit !== "none") return explicit;
    const tag = el.tagName;
    switch (tag) {
      case "A": return el.hasAttribute("href") ? "link" : null;
      case "BUTTON": case "SUMMARY": return "button";
      case "INPUT": return inputRole(el);
      case "SELECT": return el.multiple || (el.size || 0) > 1 ? "listbox" : "combobox";
      case "TEXTAREA": return "textbox";
      case "IMG": return (el.getAttribute("alt") || "").trim() ? "img" : null;
      case "H1": case "H2": case "H3": case "H4": case "H5": case "H6": return "heading";
      case "UL": case "OL": return "list";
      case "LI": return "listitem";
      case "TABLE": return "table";
      case "TR": return "row";
      case "TH": return "columnheader";
      case "TD": return "cell";
      case "SECTION":
        return el.hasAttribute("aria-label") || el.hasAttribute("aria-labelledby") ? "region" : null;
      case "OPTION": return "option";
      default:
        if (LANDMARK_TAGS[tag]) return LANDMARK_TAGS[tag];
    }
    if (el.isContentEditable && el.getAttribute("contenteditable") !== null) return "textbox";
    return null;
  }

  function labelText(el) {
    const by = el.getAttribute("aria-labelledby");
    if (by) {
      const text = by.split(/\s+/).map((id) => {
        const target = el.ownerDocument.getElementById(id);
        return target ? target.innerText || target.textContent : "";
      }).join(" ");
      if (text.trim()) return text;
    }
    const aria = el.getAttribute("aria-label");
    if (aria && aria.trim()) return aria;
    if (el.labels && el.labels.length) {
      const text = Array.from(el.labels).map((l) => l.innerText || l.textContent).join(" ");
      if (text.trim()) return text;
    }
    return "";
  }

  function nameOf(el, role) {
    let name = labelText(el);
    if (!name) {
      const tag = el.tagName;
      if (tag === "IMG" || (tag === "INPUT" && (el.type || "") === "image")) name = el.getAttribute("alt") || "";
      else if (tag === "INPUT" && ["button", "submit", "reset"].includes((el.type || "").toLowerCase())) name = el.value || "";
      else if (tag === "SELECT") name = "";
      else if (role === "textbox" || role === "searchbox" || role === "spinbutton") name = el.getAttribute("placeholder") || "";
      else if (LEAF_ROLES.has(role) || role === "listitem" || role === "cell" || role === "columnheader" || role === "option") name = el.innerText || el.textContent || "";
      if (!name) {
        const img = role === "link" || role === "button" ? el.querySelector("img[alt]") : null;
        if (img) name = img.getAttribute("alt") || "";
      }
      if (!name) name = el.getAttribute("title") || "";
    }
    return clean(name, role === "listitem" || role === "cell" ? 160 : 120);
  }

  function styleHidden(el) {
    const style = el.ownerDocument.defaultView.getComputedStyle(el);
    return style.display === "none" || style.visibility === "hidden" || style.visibility === "collapse" ||
      (parseFloat(style.opacity) === 0 && el.tagName !== "INPUT");
  }

  function frameOffset(el) {
    let x = 0, y = 0;
    let view = el.ownerDocument.defaultView;
    while (view && view !== window && view.frameElement) {
      const rect = view.frameElement.getBoundingClientRect();
      x += rect.left + (view.frameElement.clientLeft || 0);
      y += rect.top + (view.frameElement.clientTop || 0);
      view = view.parent;
    }
    return { x, y };
  }

  function boxOf(el) {
    const rect = el.getBoundingClientRect();
    const off = frameOffset(el);
    return { left: rect.left + off.x, top: rect.top + off.y, width: rect.width, height: rect.height };
  }

  function intersectsViewport(box) {
    return box.left + box.width > 0 && box.top + box.height > 0 &&
      box.left < window.innerWidth && box.top < window.innerHeight;
  }

  function isInteractive(el, role) {
    if (role && INTERACTIVE_ROLES.has(role)) return true;
    if (el.hasAttribute("onclick")) return true;
    const tabindex = el.getAttribute("tabindex");
    if (tabindex !== null && parseInt(tabindex, 10) >= 0 && el.tagName !== "DIV" && el.tagName !== "SPAN") return true;
    return false;
  }

  function looksClickable(el) {
    if (el.tagName !== "DIV" && el.tagName !== "SPAN" && el.tagName !== "LI" && el.tagName !== "IMG") return false;
    const style = el.ownerDocument.defaultView.getComputedStyle(el);
    if (style.cursor !== "pointer") return false;
    const parent = el.parentElement;
    if (parent && parent.ownerDocument.defaultView.getComputedStyle(parent).cursor === "pointer") return false;
    return true;
  }

  function attrsOf(el, role) {
    const parts = [];
    if (role === "heading") parts.push("level=" + (parseInt(el.tagName.slice(1), 10) || el.getAttribute("aria-level") || 2));
    if (role === "link") {
      const href = el.getAttribute("href") || "";
      if (href && !href.startsWith("javascript:")) parts.push("href=" + quote(clean(el.href || href, 140)));
    }
    if (el.tagName === "INPUT" || el.tagName === "TEXTAREA") {
      const type = (el.getAttribute("type") || "").toLowerCase();
      if (type && !["text", "checkbox", "radio", "submit", "button"].includes(type)) parts.push("type=" + type);
      if (role === "checkbox" || role === "radio" || role === "switch") parts.push(el.checked ? "checked" : "unchecked");
      else if (type === "password") { if (el.value) parts.push('value="••••"'); }
      else if (el.value) parts.push("value=" + quote(clean(el.value, 80)));
      const ph = el.getAttribute("placeholder");
      if (ph && clean(ph, 80) !== nameOf(el, role)) parts.push("placeholder=" + quote(clean(ph, 80)));
    }
    if (el.tagName === "SELECT") {
      const selected = Array.from(el.selectedOptions || []).map((o) => clean(o.text, 60)).join(", ");
      parts.push("value=" + quote(selected));
    }
    if (el.isContentEditable && role === "textbox" && el.tagName !== "INPUT" && el.tagName !== "TEXTAREA") {
      const text = clean(el.innerText, 80);
      if (text) parts.push("value=" + quote(text));
    }
    for (const [attr, label] of [["aria-checked", "checked"], ["aria-pressed", "pressed"], ["aria-expanded", "expanded"], ["aria-selected", "selected"]]) {
      const value = el.getAttribute(attr);
      if (value === "true") parts.push(label);
      else if (value === "false" && attr !== "aria-selected") parts.push("not " + label);
    }
    if (el.disabled || el.getAttribute("aria-disabled") === "true") parts.push("disabled");
    if (el.required || el.getAttribute("aria-required") === "true") parts.push("required");
    return parts;
  }

  function childrenOf(el) {
    if (el.tagName === "SLOT") {
      const assigned = el.assignedElements ? el.assignedElements({ flatten: true }) : [];
      return assigned.length ? assigned : Array.from(el.children);
    }
    if (el.tagName === "IFRAME" || el.tagName === "FRAME") {
      try {
        const doc = el.contentDocument;
        return doc && doc.body ? [doc.body] : [];
      } catch (e) {
        return [];
      }
    }
    if (el.shadowRoot) return Array.from(el.shadowRoot.children);
    return Array.from(el.children);
  }

  function directText(el) {
    let text = "";
    for (const node of el.childNodes) {
      if (node.nodeType === Node.TEXT_NODE) text += node.textContent;
    }
    return clean(text, 300);
  }

  function walk(el, depth, out, opts) {
    if (out.chars > opts.maxChars) return;
    if (!el || el.nodeType !== Node.ELEMENT_NODE || SKIP_TAGS.has(el.tagName.toUpperCase())) return;
    if (el.getAttribute("aria-hidden") === "true") return;
    if (styleHidden(el)) return;
    const box = boxOf(el);
    const zeroSize = box.width === 0 && box.height === 0;
    const inView = intersectsViewport(box);
    if (!opts.all && !inView && !zeroSize && el.tagName !== "BODY" && el.tagName !== "HTML") return;

    let role = roleOf(el);
    let interactive = isInteractive(el, role);
    if (!role && !interactive && opts.mode !== "interactive" && looksClickable(el)) {
      role = "clickable";
      interactive = true;
    } else if (!role && opts.mode === "interactive" && looksClickable(el)) {
      role = "clickable";
      interactive = true;
    }
    if (!role && interactive) role = "generic";

    const include = !zeroSize && role && (opts.mode === "interactive" ? interactive : (STRUCTURE_ROLES.has(role) || interactive));
    let childDepth = depth;
    if (include) {
      const name = nameOf(el, role);
      const ref = refOf(el);
      if (opts.mode !== "interactive" || interactive) {
        let line = "  ".repeat(opts.mode === "interactive" ? 0 : depth) + "- " + role;
        if (name) line += " " + quote(name);
        line += " [" + ref + "]";
        const attrs = attrsOf(el, role);
        if (opts.all && !inView) attrs.push("offscreen");
        if (attrs.length) line += " " + attrs.join(" ");
        out.lines.push(line);
        out.chars += line.length + 1;
        if (opts.collect) opts.collect.push({ ref, line: line.trim(), role, name, interactive, inView, hay: (role + " " + name + " " + attrs.join(" ") + " " + (el.getAttribute("placeholder") || "") + " " + (el.getAttribute("title") || "") + " " + (el.getAttribute("name") || "") + " " + (el.id || "")).toLowerCase() });
      }
      childDepth = depth + 1;
      if (el.tagName === "SELECT" && opts.mode !== "interactive") {
        const options = Array.from(el.options || []).slice(0, 25);
        for (const option of options) {
          const line = "  ".repeat(childDepth) + "- option " + quote(clean(option.text, 80)) + (option.selected ? " selected" : "");
          out.lines.push(line);
          out.chars += line.length + 1;
        }
        if ((el.options || []).length > 25) out.lines.push("  ".repeat(childDepth) + "- … " + (el.options.length - 25) + " more options");
        return;
      }
      if (LEAF_ROLES.has(role)) return;
      if (childDepth > opts.depth) return;
    }

    if (opts.mode !== "interactive" && !include) {
      const text = directText(el);
      if (text && text.length > 1 && !zeroSize) {
        const line = "  ".repeat(depth) + "- text " + quote(text);
        out.lines.push(line);
        out.chars += line.length + 1;
      }
    } else if (opts.mode !== "interactive" && include && !LEAF_ROLES.has(role)) {
      const text = directText(el);
      if (text && text !== nameOf(el, role)) {
        const line = "  ".repeat(childDepth) + "- text " + quote(text);
        out.lines.push(line);
        out.chars += line.length + 1;
      }
    }
    for (const child of childrenOf(el)) walk(child, childDepth, out, opts);
  }

  function tree(options) {
    const opts = {
      mode: options.filter === "interactive" ? "interactive" : "default",
      all: options.filter === "all",
      depth: Math.max(1, options.depth || 15),
      maxChars: 50000,
      collect: options.collect || null,
    };
    if (opts.mode === "interactive") opts.depth = 1000;
    let root = document.body || document.documentElement;
    if (options.ref) {
      root = get(options.ref);
      if (!root) return { error: "stale" };
    }
    const out = { lines: [], chars: 0 };
    walk(root, 0, out, opts);
    const scrollMax = Math.max(0, (document.documentElement.scrollHeight || 0) - window.innerHeight);
    const header = "[viewport " + window.innerWidth + "x" + window.innerHeight + ", scrolled to y=" + Math.round(window.scrollY) + " of " + scrollMax + "]";
    let text = out.lines.join("\n");
    let truncated = false;
    if (text.length > opts.maxChars) {
      text = text.slice(0, opts.maxChars);
      text = text.slice(0, text.lastIndexOf("\n"));
      truncated = true;
    }
    return { header, text, truncated, counter: state.counter, count: out.lines.length };
  }

  function candidates() {
    const collect = [];
    tree({ filter: "all", depth: 60, collect });
    return collect.slice(0, 4000);
  }

  function point(ref) {
    const el = get(ref);
    if (!el) return null;
    let box = boxOf(el);
    const fullyVisible = box.top >= 0 && box.left >= 0 && box.top + box.height <= window.innerHeight && box.left + box.width <= window.innerWidth;
    if (!fullyVisible || box.width === 0) {
      el.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
      box = boxOf(el);
    }
    if (box.width === 0 && box.height === 0) return { error: "invisible" };
    const left = Math.max(0, box.left), top = Math.max(0, box.top);
    const right = Math.min(window.innerWidth, box.left + box.width), bottom = Math.min(window.innerHeight, box.top + box.height);
    if (right <= left || bottom <= top) return { error: "offscreen" };
    const x = Math.round((left + right) / 2), y = Math.round((top + bottom) / 2);
    let covered = "";
    if (el.ownerDocument === document) {
      const hit = document.elementFromPoint(x, y);
      if (hit && hit !== el && !el.contains(hit) && !hit.contains(el)) {
        const role = roleOf(hit) || hit.tagName.toLowerCase();
        covered = role + (nameOf(hit, role) ? " " + quote(nameOf(hit, role)) : "");
      }
    }
    return { x, y, covered };
  }

  function scrollTo(ref) {
    const el = get(ref);
    if (!el) return false;
    el.scrollIntoView({ block: "center", inline: "nearest", behavior: "instant" });
    return true;
  }

  function nativeSetter(el, value) {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    const desc = Object.getOwnPropertyDescriptor(proto, "value");
    if (desc && desc.set) desc.set.call(el, value);
    else el.value = value;
  }

  function fire(el, types) {
    for (const type of types) el.dispatchEvent(new Event(type, { bubbles: true }));
  }

  function setValue(ref, value) {
    const el = get(ref);
    if (!el) return { error: "stale" };
    const role = roleOf(el);
    el.scrollIntoView({ block: "center", behavior: "instant" });
    if (el.disabled) return { error: "disabled" };
    if (el.tagName === "SELECT") {
      const wanted = String(value).trim().toLowerCase();
      const options = Array.from(el.options);
      const match = options.find((o) => o.value === String(value)) ||
        options.find((o) => clean(o.text, 500).toLowerCase() === wanted) ||
        options.find((o) => clean(o.text, 500).toLowerCase().includes(wanted));
      if (!match) return { error: "no_option", options: options.slice(0, 30).map((o) => clean(o.text, 60)) };
      nativeSetter(el, match.value);
      match.selected = true;
      fire(el, ["input", "change"]);
      return { ok: true, value: clean(match.text, 80) };
    }
    if (el.tagName === "INPUT" && (role === "checkbox" || role === "radio")) {
      const want = value === true || String(value).toLowerCase() === "true" || value === 1;
      if (el.checked !== want) {
        el.click();
        if (el.checked !== want) {
          el.checked = want;
          fire(el, ["input", "change"]);
        }
      }
      return { ok: true, value: el.checked ? "checked" : "unchecked" };
    }
    if (el.tagName === "INPUT" || el.tagName === "TEXTAREA") {
      el.focus();
      nativeSetter(el, String(value));
      fire(el, ["input", "change"]);
      return { ok: true, value: (el.type || "") === "password" ? "••••" : clean(String(value), 80) };
    }
    if (el.isContentEditable) {
      el.focus();
      const selection = el.ownerDocument.getSelection();
      const range = el.ownerDocument.createRange();
      range.selectNodeContents(el);
      selection.removeAllRanges();
      selection.addRange(range);
      el.ownerDocument.execCommand("insertText", false, String(value));
      return { ok: true, value: clean(String(value), 80) };
    }
    if (el.getAttribute("role") === "checkbox" || el.getAttribute("role") === "switch") {
      const want = value === true || String(value).toLowerCase() === "true";
      if ((el.getAttribute("aria-checked") === "true") !== want) el.click();
      return { ok: true, value: want ? "checked" : "unchecked" };
    }
    return { error: "not_a_field" };
  }

  function pageText() {
    const pick = document.querySelector("main, article, [role=main]");
    const usePick = pick && (pick.innerText || "").trim().length > 400;
    const root = usePick ? pick : document.body;
    let text = root ? root.innerText || "" : "";
    text = text.replace(/ /g, " ").replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
    return { title: document.title, url: location.href, scope: usePick ? pick.tagName.toLowerCase() : "body", text };
  }

  function describe(ref) {
    const el = get(ref);
    if (!el) return "";
    const role = roleOf(el) || el.tagName.toLowerCase();
    const name = nameOf(el, role);
    return role + (name ? " " + quote(name) : "");
  }

  function init(start) {
    if (typeof start === "number" && start > state.counter) state.counter = start;
    return state.counter;
  }

  window.__cc = { version: 3, init, tree, candidates, point, scrollTo, setValue, pageText, describe, element: get };
})();
