"use strict";
const $ = (id) => document.getElementById(id);
let db,
  items = [],
  tab = "My files",
  parentId = null,
  revision,
  login;
async function api(url, data) {
  const res = await fetch(
    url,
    data
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Folio": "1" },
          body: JSON.stringify(data),
        }
      : {},
  );
  if (res.status === 401) {
    if (db) location.reload();
    return null;
  }
  if (!res.ok) {
    const error = await res.json().catch(() => ({}));
    throw Error(error.error || "Request failed. Please reload.");
  }
  return res.json();
}
window.addEventListener("unhandledrejection", (e) => toast(e.reason.message));
function unpack(x) {
  if (x.file) x.file.source = x.id;
  return x;
}
async function readFile(item) {
  const response = await fetch("/content/" + encodeURIComponent(item.id));
  if (!response.ok) throw Error("File unavailable. Reload your workspace.");
  return new File([await response.blob()], item.name, { type: item.file.type });
}
async function load() {
  const data = await api("/state");
  if (!data) return;
  if (login && login !== data.login) return location.reload();
  db = true;
  revision = data.revision;
  login = data.login;
  transferOrigin = data.transferOrigin;
  items = data.items.map(unpack);
  if (!items.some((x) => x.id === parentId && !x.locked)) parentId = null;
  $("location").onclick = () => showLocation(data.storageFolder);
  $("profile").textContent = data.display;
  $("profile").title = "Profile · " + data.display;
  $("meter").value = (data.used / data.limit) * 100;
  $("usage").textContent = bytes(data.used) + " of 1 GiB";
  document.body.classList.remove("signedOut");
  render();
}
async function pack(x) {
  if (!x.file || x.file.source) return x;
  const bytes = new Uint8Array(await x.file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 32768)
    binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
  return { ...x, file: { type: x.file.type, data: btoa(binary) } };
}
async function mutate(payload) {
  await api("/change", { login, revision, ...payload });
  await load();
  toast("Changes saved");
}
async function save(records, remove = false) {
  if (!records.length) return;
  if (
    !remove &&
    records.reduce(
      (sum, x) => sum + (x.file instanceof Blob ? x.file.size : 0),
      0,
    ) > 33554432
  )
    return toast("Selection exceeds 32 MB");
  const version = revision;
  const rows = remove
    ? records.map((x) => ({ id: x.id }))
    : await Promise.all(records.map(pack));
  return mutate({
    action: remove ? "remove" : "save",
    records: rows,
    revision: version,
  });
}
let register = false;
$("toggle").onclick = () => {
  register = !register;
  const label = register ? "Create account" : "Sign in";
  $("auth").querySelector("h1").textContent = label;
  $("auth").querySelector(".primary").textContent = label;
  $("toggle").textContent = register ? "Back to sign in" : "Create account";
  $("password").autocomplete = register ? "new-password" : "current-password";
  $("error").textContent = "";
};
$("auth").onsubmit = async (e) => {
  e.preventDefault();
  try {
    await api(register ? "/auth/register" : "/auth/login", {
      login: $("login").value,
      password: $("password").value,
    });
    $("password").value = "";
    await load();
  } catch (error) {
    $("error").textContent = error.message;
  }
};
$("profile").onclick = () => {
  const modal = $("modal");
  modal.replaceChildren(
    element("h2", $("profile").textContent),
    element("p", "@" + login),
    action("Storage folder", () => $("location").click()),
    action("Import browser files", importLegacy),
    action("Edit display name", async () => {
      modal.close();
      const display = await ask("Display name", $("profile").textContent);
      if (display) {
        await api("/auth/profile", { display });
        await load();
      }
    }),
    action("Sign out", async () => {
      await api("/auth/logout", {});
      location.reload();
    }),
  );
  modal.showModal();
};
async function protect(item, action) {
  const password = ["unlock", "protect"].includes(action)
    ? await ask(
        action === "unlock"
          ? "Folder password"
          : "Set folder password (8+ characters)",
        "",
        "password",
        "Continue",
      )
    : "";
  if (password === null) return;
  await mutate({ action, id: item.id, password });
  if (action === "unlock") go("My files", item.id);
}
load();
function make(name, file = null) {
  return { id: crypto.randomUUID(), name, file, parentId, time: Date.now() };
}
function ancestors(item) {
  const chain = [];
  while (item?.parentId) {
    item = items.find((x) => x.id === item.parentId);
    if (item) chain.unshift(item);
  }
  return chain;
}
function go(view, id = null) {
  tab = view;
  if (view === "Recent") $("sort").value = "Newest";
  parentId = id;
  $("search").value = "";
  render();
}
function bytes(n) {
  if (n < 1024) return n + " B";
  return n < 1048576
    ? (n / 1024).toFixed(1) + " KB"
    : (n / 1048576).toFixed(1) + " MB";
}
function element(tag, label, cls = "") {
  const el = document.createElement(tag);
  el.textContent = label;
  el.className = cls;
  return el;
}
function action(label, fn, cls = "plain", title = label) {
  const button = element("button", label, cls);
  button.title = title;
  button.setAttribute("aria-label", title);
  button.onclick = fn;
  return button;
}
function tool(title, fn) {
  const button = action(
    "",
    fn,
    title.endsWith("star") || title === "Star" ? "tool star" : "tool",
    title,
  );
  button.append(icon(title === "Unstar" ? "Star" : title));
  return button;
}
function download(item) {
  const a = document.createElement("a");
  a.href = "/content/" + encodeURIComponent(item.id);
  a.download = item.name;
  a.click();
}
async function edit(item) {
  const name = (
    await ask(item ? "Rename" : "New folder", item?.name || "")
  )?.trim();
  if (!name) return;
  if (/[\\/]/.test(name)) return alert("Choose a name without slashes.");
  save([item ? { ...item, name } : make(name)]);
}
async function erase(item) {
  const group = items.filter((x) => x === item || ancestors(x).includes(item));
  if (
    await ask(
      "Permanently delete " +
        item.name +
        " (" +
        group.length +
        " items including contents)?",
      null,
      "text",
      "Delete forever",
    )
  )
    save(group, true);
}
function row(item) {
  const el = element("article", "");
  dragItem(el, item);
  const file = item.file;
  const ext = item.name.includes(".")
    ? item.name.split(".").pop().slice(0, 4)
    : "FILE";
  el.append(
    element("span", file ? ext.toUpperCase() : "", file ? "file" : "folder"),
  );
  if (file) el.firstChild.dataset.kind = file.type.split("/")[0];
  if (tab !== "Trash") el.oncontextmenu = (e) => context(e, item);
  const name =
    tab === "Trash"
      ? element("div", item.name, "name")
      : action(
          item.name,
          () =>
            file
              ? preview(item)
              : item.locked
                ? protect(item, "unlock")
                : go("My files", item.id),
          "plain name",
        );
  const detail = item.locked
    ? "Locked"
    : item.protected
      ? "Unlocked"
      : file
        ? (item.shared ? "Shared · " : "") + bytes(file.size)
        : items.filter((x) => x.parentId === item.id && !x.deleted).length +
          " items";
  name.append(
    element(
      "small",
      detail + "  ·  " + new Date(item.time).toLocaleDateString(),
    ),
  );
  if (item.shared && tab === "Shared") {
    const link = item.shared;
    name.append(
      element(
        "small",
        [
          link.password ? "Password required" : "No password",
          link.remaining ? link.remaining + " left" : "Unlimited",
          "Expires " + new Date(link.expires * 1000).toLocaleString(),
        ].join(" · "),
      ),
    );
  }
  el.append(name);
  if (tab !== "Trash") selectable(el, item);
  if (tab === "Trash") {
    el.append(
      action("Restore", () => save([{ ...item, deleted: false }])),
      action("Delete forever", () => erase(item)),
    );
  } else {
    if (item.locked) return el;
    el.append(
      tool(item.star ? "Unstar" : "Star", () =>
        save([{ ...item, star: !item.star }]),
      ),
    );
    if (file) el.append(tool("Download", () => download(item)));
    el.append(
      tool("Rename", () => edit(item)),
      tool("Trash", () => save([{ ...item, deleted: true }])),
    );
  }
  return el;
}
function render() {
  selected.clear();
  const query = $("search").value.trim().toLowerCase();
  const home = tab === "My files" && !query;
  $("title").textContent = query ? "Search results" : tab;
  $("note").hidden =
    $("upload").hidden =
    $("create").hidden =
    $("hint").hidden =
      !home;
  document
    .querySelectorAll("nav button")
    .forEach((btn) => btn.classList.toggle("active", btn.dataset.tab === tab));
  const crumbs = $("crumbs");
  crumbs.replaceChildren();
  if (home && parentId) {
    crumbs.append(action("My files", () => go("My files")));
    for (const folder of ancestors({ parentId }))
      crumbs.append(
        " / ",
        action(folder.name, () => go(tab, folder.id)),
      );
  }
  const visible = items.filter((x) => {
    if (ancestors(x).some((a) => a.deleted)) return false;
    if (query && !x.name.toLowerCase().includes(query)) return false;
    if (tab === "Trash") return x.deleted;
    if (x.deleted) return false;
    if (tab === "Recent") return !!x.file;
    if (tab === "Shared") return x.shared;
    if (tab === "Starred") return x.star;
    if (tab === "Images") return x.file?.type.startsWith("image/");
    if (tab === "Media") return /^(audio|video)\//.test(x.file?.type);
    if (tab === "Documents")
      return (
        x.file && /\.(txt|md|pdf|docx?|xlsx?|pptx?|csv|rtf|odt)$/i.test(x.name)
      );
    return query || x.parentId === parentId;
  });
  if (tab === "Recent") {
    visible.sort((a, b) => b.time - a.time);
    visible.splice(30);
  }
  visible.sort((a, b) => {
    if ($("sort").value === "Newest") return b.time - a.time;
    if ($("sort").value === "Size")
      return (b.file?.size || 0) - (a.file?.size || 0);
    return Number(!!a.file) - Number(!!b.file) || a.name.localeCompare(b.name);
  });
  $("count").textContent =
    visible.length + " item" + (visible.length === 1 ? "" : "s");
  shown = visible;
  batch();
  $("list").replaceChildren(...visible.map(row));
  $("hint").classList.toggle("empty", !visible.length);
  if (!visible.length && !home) {
    const message = query
      ? "No matches found"
      : tab === "Trash"
        ? "Trash is empty"
        : tab === "Starred"
          ? "Star a file or folder to see it here"
          : "No " + tab.toLowerCase() + " yet";
    $("list").append(element("article", message, "notice"));
  }
  if (home && !visible.length) {
    $("hint").replaceChildren(
      element("b", "Drop your files here"),
      element("span", "or click to browse your device"),
    );
  } else {
    $("hint").replaceChildren(
      icon("upload"),
      "Drop files here or click to browse",
    );
  }
}
function upload(files) {
  if (db && !$("upload").hidden && files.length)
    save(Array.from(files, (f) => make(f.name, f)));
}
$("picker").onchange = (e) => {
  upload(e.target.files);
  e.target.value = "";
};
$("upload").onclick = () => $("picker").click();
$("create").onclick = () => edit();
$("sort").onchange = $("search").oninput = render;
document
  .querySelectorAll("nav button")
  .forEach((btn) => (btn.onclick = () => go(btn.dataset.tab)));
document.ondragover = (e) => {
  e.preventDefault();
  document.body.classList.add("drag");
};
document.ondragleave = () => document.body.classList.remove("drag");
document.ondrop = (e) => {
  e.preventDefault();
  document.body.classList.remove("drag");
  upload(e.dataTransfer.files);
};

const paths = {
  phone: "M6 2H18V22H6ZM11 18H13",
  clock: "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M12 6V12L16 14",
  link: "M9 15L15 9M7 12L5 14A4 4 0 0 0 11 20L14 17M10 7L13 4A4 4 0 0 1 19 10L17 12",
  folder: "M3 6Q3 4 5 4H10L13 7H21V19H3Z",
  Star: "M12 2L15 9L22 10L17 15L18 22L12 18L6 22L7 15L2 10L9 9Z",
  Trash: "M3 6H21M9 6V3H15V6M5 6L6 21H18L19 6M10 10V17M14 10V17",
  doc: "M5 3H14L19 8V21H5ZM14 3V8H19M9 12H15M9 16H14",
  image: "M3 4H21V20H3ZM3 17L9 11L14 16L17 13L21 17M15 8H16",
  media: "M9 7L17 12L9 17ZM22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12",
  disk: "M3 14L6 5H18L21 14V20H3ZM3 14H21M16 17H17",
  search: "M17 17L22 22M19 11A8 8 0 1 1 3 11A8 8 0 1 1 19 11",
  plus: "M5 12H19M12 5V19",
  upload: "M12 15V3M6 9L12 3L18 9M4 15V20H20V15",
  Download: "M12 3V15M6 9L12 15L18 9M4 15V20H20V15",
  Rename: "M4 16L16 4L20 8L8 20L3 21ZM13 7L17 11",
  list: "M4 6H5M4 12H5M4 18H5M9 6H20M9 12H20M9 18H20",
  grid: "M4 4H10V10H4ZM14 4H20V10H14ZM4 14H10V20H4ZM14 14H20V20H14Z",
};
function icon(key) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", paths[key]);
  svg.append(path);
  return svg;
}
document
  .querySelectorAll("[data-icon]")
  .forEach((el) => el.prepend(icon(el.dataset.icon)));
function setView(view) {
  $("list").classList.toggle("grid", view === "grid");
  document.querySelectorAll(".switch button").forEach((btn) => {
    btn.setAttribute("aria-pressed", btn.dataset.icon === view);
    btn.onclick = () => setView(btn.dataset.icon);
  });
}
setView("list");
$("hint").onclick = () => $("picker").click();
document.addEventListener("keydown", (e) => {
  if (
    db &&
    !$("modal").open &&
    e.key === "/" &&
    document.activeElement !== $("search")
  ) {
    e.preventDefault();
    $("search").focus();
  }
});

let toastTimer;
function toast(message) {
  $("toast").textContent = message;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 3000);
}
function ask(title, value = null, type = "text", submit = "Save") {
  return new Promise((resolve) => {
    const modal = $("modal");
    const form = element("form", "");
    const input = element("input", "");
    input.type = type;
    input.value = value ?? "";
    input.required = true;
    input.setAttribute("aria-label", title);
    form.append(element("h2", title));
    if (value !== null) form.append(input);
    const buttons = element("div", "", "actions");
    const cancel = action("Cancel", () => modal.close());
    cancel.type = "button";
    buttons.append(cancel, element("button", submit, "primary"));
    form.append(buttons);
    modal.replaceChildren(form);
    modal.onclose = () => {
      if (!modal.open) resolve(null);
    };
    form.onsubmit = (e) => {
      e.preventDefault();
      resolve(value === null ? true : input.value);
      modal.close();
    };
    modal.showModal();
    if (value !== null) input.select();
  });
}
function context(e, item) {
  e.preventDefault();
  const menu = $("menu");
  menu.replaceChildren(
    action("Rename", () => edit(item)),
    action(item.star ? "Unstar" : "Star", () =>
      save([{ ...item, star: !item.star }]),
    ),
    action("Move to trash", () => save([{ ...item, deleted: true }])),
  );
  menu.append(
    action("Copy", () => clip(false, [item])),
    action("Cut", () => clip(true, [item])),
    action("Compress", () => compress([item])),
  );
  if (item.file && item.name.toLowerCase().endsWith(".zip"))
    menu.append(action("Extract", () => extract(item)));
  if (!item.file) {
    if (item.locked)
      menu.replaceChildren(action("Unlock", () => protect(item, "unlock")));
    else if (item.protected)
      menu.append(
        action("Lock all", () => protect(item, "lock")),
        action("Remove password", () => protect(item, "unprotect")),
      );
    else menu.append(action("Set password", () => protect(item, "protect")));
  }
  if (item.file) {
    menu.append(
      action("File location", () => showLocation(item.diskPath, true)),
      action(item.shared ? "Replace link" : "Share link", () => share(item)),
    );
    if (item.shared)
      menu.append(action("Revoke link", () => share(item, true)));
  }
  menu.hidden = false;
  menu.style.left =
    Math.max(0, Math.min(e.clientX, innerWidth - menu.offsetWidth)) + "px";
  menu.style.top =
    Math.max(0, Math.min(e.clientY, innerHeight - menu.offsetHeight)) + "px";
}
document.addEventListener("click", () => ($("menu").hidden = true));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") $("menu").hidden = true;
});
function theme(dark) {
  document.body.classList.toggle("dark", dark);
  $("theme").textContent = dark ? "☀ Light" : "☾ Dark";
  localStorage.theme = dark ? "dark" : "light";
}
$("theme").onclick = () => theme(localStorage.theme !== "dark");
theme(localStorage.theme === "dark");

let clipboard,
  shown = [];
const selected = new Set();
function selectable(el, item) {
  const check = element("input", "");
  check.type = "checkbox";
  check.disabled = !!item.locked;
  check.setAttribute("aria-label", "Select " + item.name);
  check.onchange = () => {
    if (check.checked) selected.add(item.id);
    else selected.delete(item.id);
    batch();
  };
  el.prepend(check);
  el.append(
    action(
      "•••",
      (e) => {
        e.stopPropagation();
        context(e, item);
      },
      "tool",
      "More actions",
    ),
  );
}
function roots(list = shown.filter((x) => selected.has(x.id))) {
  const ids = new Set(list.map((x) => x.id));
  return list.filter((x) => !ancestors(x).some((a) => ids.has(a.id)));
}
function batch() {
  const bar = $("batch");
  bar.replaceChildren();
  if (clipboard && !$("upload").hidden)
    bar.append(
      action("Paste (" + clipboard.ids.length + ")", paste, "primary"),
      action("Cancel", () => {
        clipboard = null;
        batch();
      }),
    );
  if (!selected.size) return;
  bar.append(
    selected.size + " selected",
    action("Copy", () => clip(false)),
    action("Cut", () => clip(true)),
    action("Compress", () => compress()),
    action("Trash", trashSelected),
    action("Clear", render),
  );
  if (selected.size === 1 && roots()[0].file && /\.zip$/i.test(roots()[0].name))
    bar.append(action("Extract", () => extract(roots()[0])));
}
function trashSelected() {
  if (selected.size) save(roots().map((x) => ({ ...x, deleted: true })));
}
function clip(cut, list = roots()) {
  if (!list.length) return;
  clipboard = { cut, ids: list.map((x) => x.id) };
  toast("Open a destination folder and paste");
  render();
}
function tree(list) {
  return list.flatMap((x) => [
    x,
    ...tree(items.filter((y) => y.parentId === x.id && !y.deleted)),
  ]);
}
async function paste() {
  if (!clipboard || $("upload").hidden) return;
  const list = items.filter(
    (x) =>
      clipboard.ids.includes(x.id) &&
      !x.deleted &&
      !ancestors(x).some((a) => a.deleted),
  );
  const all = tree(list);
  if (all.some((x) => x.locked)) return toast("Unlock folders before moving");
  if (!clipboard.cut && all.some((x) => x.protected))
    return toast("Remove folder protection before copying");
  if (
    list.length !== clipboard.ids.length ||
    !list.length ||
    all.some((x) => x.id === parentId)
  )
    return toast("Choose another destination");
  const ids = new Map(all.map((x) => [x.id, crypto.randomUUID()]));
  const records = clipboard.cut
    ? list.map((x) => ({ ...x, parentId }))
    : all.map((x) => ({
        ...x,
        id: ids.get(x.id),
        parentId: ids.get(x.parentId) || parentId,
        time: Date.now(),
      }));
  clipboard = null;
  save(records);
}
$("note").onclick = async () => {
  const name = (await ask("New text file", "Notes.txt"))?.trim();
  if (name && !/[\\/]/.test(name))
    save([make(name, new File([], name, { type: "text/plain" }))]);
};
async function preview(item) {
  const modal = $("modal"),
    file = await readFile(item);
  const url = URL.createObjectURL(file);
  const buttons = element("div", "", "actions");
  let view;
  if (/^(image|video|audio)\//.test(file.type)) {
    view = element(
      file.type.startsWith("image") ? "img" : file.type.split("/")[0],
      "",
    );
    view.controls = true;
    view.src = url;
  } else if (file.type === "application/pdf") {
    view = element("iframe", "");
    view.title = item.name;
    view.src = url;
    view.setAttribute("referrerpolicy", "no-referrer");
  } else if (
    (file.type.startsWith("text/") ||
      /\.(txt|md|json|csv)$/i.test(item.name)) &&
    file.size <= 1048576
  ) {
    view = element("textarea", "");
    view.value = await file.text();
    buttons.append(
      action(
        "Save changes",
        async () => {
          try {
            await save([
              {
                ...item,
                file: new File([view.value], item.name, { type: file.type }),
                time: Date.now(),
              },
            ]);
            modal.close();
          } catch (error) {
            view.setCustomValidity(error.message);
            view.reportValidity();
            view.oninput = () => view.setCustomValidity("");
          }
        },
        "primary",
      ),
    );
  } else view = element("p", "Download this file to open it on your device.");
  buttons.append(
    action("Download", () => download(item)),
    action("Close", () => modal.close()),
  );
  modal.replaceChildren(element("h2", item.name), view, buttons);
  modal.classList.add("wide");
  modal.onclose = () => {
    URL.revokeObjectURL(url);
    if (modal.open) return;
    modal.onclose = null;
    modal.classList.remove("wide");
    modal.replaceChildren();
  };
  modal.showModal();
}
async function compress(list = roots()) {
  if (tree(list).some((x) => x.protected))
    return toast("Remove folder protection before archiving");
  if (tree(list).reduce((n, x) => n + (x.file?.size || 0), 0) > 20 * 1024 ** 2)
    return toast("Compress up to 20 MiB at once");
  const entries = Object.create(null),
    paths = new Map();
  for (const x of tree(list)) {
    const base = paths.get(x.parentId) || "";
    let path = base + x.name,
      n = 1;
    while (Object.hasOwn(entries, path) || Object.hasOwn(entries, path + "/"))
      path = base + ++n + "-" + x.name;
    if (!x.file) {
      path += "/";
      paths.set(x.id, path);
    }
    entries[path] = x.file
      ? new Uint8Array(await (await readFile(x)).arrayBuffer())
      : new Uint8Array();
  }
  const name = "Archive.zip";
  save([
    make(
      name,
      new File([fflate.zipSync(entries)], name, { type: "application/zip" }),
    ),
  ]);
}
async function extract(item) {
  try {
    const entries = await api("/extract", { id: item.id });
    const root = make(item.name.slice(0, -4) || "Archive"),
      records = [root],
      dirs = new Map();
    for (const [path, encoded] of entries) {
      const data = Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0));
      const parts = path.split("/"),
        name = parts.pop();
      let folder = root;
      for (const part of parts) {
        if (!part || part === ".." || part === "." || part.includes("\\"))
          throw Error();
        const key = folder.id + "/" + part;
        if (!dirs.has(key)) {
          const dir = { ...make(part), parentId: folder.id };
          dirs.set(key, dir);
          records.push(dir);
        }
        folder = dirs.get(key);
      }
      if (name) {
        const type =
          {
            png: "image/png",
            jpg: "image/jpeg",
            jpeg: "image/jpeg",
            pdf: "application/pdf",
            mp4: "video/mp4",
            txt: "text/plain",
          }[name.split(".").pop().toLowerCase()] || "";
        records.push({
          ...make(name, new File([data], name, { type })),
          parentId: folder.id,
        });
      }
    }
    save(records);
  } catch {
    toast("Invalid ZIP or extraction limit exceeded");
  }
}
document.addEventListener("keydown", (e) => {
  if (
    !db ||
    $("modal").open ||
    e.target.matches("input:not([type=checkbox]),textarea,select") ||
    tab === "Trash"
  )
    return;
  if (e.key === "Delete") trashSelected();
  if (e.key === "Escape") render();
  if (!(e.ctrlKey || e.metaKey)) return;
  const fn = {
    a: () =>
      document.querySelectorAll("article input:not(:disabled)").forEach((c) => {
        c.checked = true;
        c.onchange();
      }),
    x: () => clip(true),
    c: () => clip(false),
    v: paste,
  }[e.key];
  if (fn) {
    e.preventDefault();
    fn();
  }
});

let transferOrigin = "";
function showLink(result, receive = false) {
  const modal = $("modal"),
    field = element("input", "");
  field.value = result.url;
  field.readOnly = true;
  field.setAttribute("aria-label", receive ? "Upload link" : "Download link");
  const description = receive
    ? "One file · 32 MiB maximum · 10 minutes. Save to My files."
    : "Anyone with access to this link can download the current version, subject to your limits.";
  modal.replaceChildren(
    element("h2", receive ? "Receive a file" : "Download link"),
    element("p", description),
  );
  if (result.qr) {
    const img = element("img", "", "qr");
    img.src = result.qr;
    img.alt = "Scan this link on a trusted device";
    modal.append(
      img,
      element("p", "Scan on a device connected to your private network."),
    );
  } else {
    modal.append(
      element(
        "p",
        "Local only. Configure FOLIO_TRANSFER_URL for phone access.",
      ),
    );
  }
  const status = element("p", "");
  modal.append(
    field,
    action(
      "Copy link",
      async () => {
        try {
          await navigator.clipboard.writeText(field.value);
          status.textContent = "Copied";
        } catch {
          field.select();
          status.textContent = "Copy the selected address manually.";
        }
      },
      "primary",
    ),
    status,
    action(receive ? "Cancel transfer" : "Close", () => modal.close()),
  );
  modal.showModal();
  field.select();
  if (receive) {
    let finished = false;
    const check = setInterval(async () => {
      const data = await api("/transfer");
      if (!modal.open || !data || data.active) return;
      finished = true;
      modal.close();
      await load();
      if (data.received) go("My files");
      toast(data.received ? "File received" : "Invitation expired");
    }, 2000);
    modal.onclose = () => {
      clearInterval(check);
      modal.onclose = null;
      if (!finished) api("/transfer", { cancel: true, token: result.token });
    };
  }
}
$("receive").onclick = async () => showLink(await api("/transfer", {}), true);
async function share(item, revoke = false) {
  if (revoke) {
    await api("/share", { id: item.id, revoke: true });
    await load();
    return toast("Link revoked");
  }
  const modal = $("modal"),
    form = element("form", "", "sharing");
  const password = element("input", "");
  password.type = "password";
  password.minLength = 8;
  password.maxLength = 128;
  password.autocomplete = "new-password";
  password.placeholder = "Optional · at least 8 characters";
  function choice(values) {
    const select = element("select", "");
    for (const [value, text] of values) select.add(new Option(text, value));
    return select;
  }
  const hours = choice([
    [24, "24 hours"],
    [1, "1 hour"],
    [168, "7 days"],
  ]);
  const count = choice([
    [0, "Unlimited"],
    [1, "Once"],
    [5, "5 downloads"],
    [10, "10 downloads"],
  ]);
  form.append(
    element("h2", "Share " + item.name),
    element(
      "p",
      transferOrigin
        ? "Available through " + transferOrigin
        : "Local link · this computer only",
    ),
  );
  for (const [label, input] of [
    ["Expires after", hours],
    ["Download limit", count],
    ["Password", password],
  ]) {
    const title = element("label", label);
    title.append(input);
    form.append(title);
  }
  const cancel = action("Cancel", () => modal.close());
  cancel.type = "button";
  const buttons = element("div", "", "actions");
  buttons.append(
    cancel,
    element("button", item.shared ? "Replace link" : "Create link", "primary"),
  );
  const error = element("p", "");
  form.append(error, buttons);
  form.onsubmit = async (e) => {
    e.preventDefault();
    try {
      const result = await api("/share", {
        id: item.id,
        hours: Number(hours.value),
        count: Number(count.value),
        password: password.value,
      });
      modal.close();
      await load();
      showLink(result);
    } catch (err) {
      error.textContent = err.message;
    }
  };
  modal.replaceChildren(form);
  modal.showModal();
}
$("history").onclick = async () => {
  const rows = await api("/activity"),
    modal = $("modal");
  modal.replaceChildren(
    element("h2", "Activity"),
    action("Close", () => modal.close()),
  );
  if (!rows.length) modal.append(element("p", "No changes yet"));
  for (const row of rows) {
    modal.append(
      element("p", new Date(row.stamp * 1000).toLocaleString()),
      element("b", row.event),
    );
  }
  modal.showModal();
};
function importLegacy() {
  $("modal").close();
  const req = indexedDB.open("folio");
  req.onerror = () => toast("Browser storage unavailable");
  req.onsuccess = () => {
    const old = req.result;
    if (!old.objectStoreNames.contains("items")) {
      old.close();
      return toast("No old files here");
    }
    const read = old.transaction("items").objectStore("items").getAll();
    read.onsuccess = async () => {
      old.close();
      const rows = read.result;
      if (!rows.length) return toast("No old files here");
      if (
        !(await ask(
          "Copy " +
            rows.length +
            " browser items including trash into " +
            login +
            "? Only import your own files.",
          null,
          "text",
          "Import",
        ))
      )
        return;
      const folder = { ...make("Browser import"), parentId: null };
      const ids = new Map(rows.map((x) => [x.id, crypto.randomUUID()]));
      await save([
        folder,
        ...rows.map((x) => ({
          ...x,
          id: ids.get(x.id),
          parentId: ids.get(x.parentId) || folder.id,
        })),
      ]);
      go("My files", folder.id);
    };
  };
}

function dragItem(el, item) {
  if (item.locked || tab === "Trash") return;
  el.draggable = true;
  el.ondragstart = (e) =>
    e.dataTransfer.setData("application/x-folio", item.id);
  if (item.file) return;
  el.ondragover = (e) => {
    if (e.dataTransfer.types.includes("application/x-folio")) {
      e.preventDefault();
      e.stopPropagation();
      el.classList.add("target");
    }
  };
  el.ondragleave = () => el.classList.remove("target");
  el.ondrop = (e) => {
    el.classList.remove("target");
    const id = e.dataTransfer.getData("application/x-folio");
    if (!id) return;
    e.preventDefault();
    e.stopPropagation();
    const list = selected.has(id) ? roots() : items.filter((x) => x.id === id);
    if (!list.length || tree(list).some((x) => x.id === item.id))
      return toast("Choose another folder");
    save(list.map((x) => ({ ...x, parentId: item.id })));
  };
}

function showLocation(path, file = false) {
  const modal = $("modal"),
    field = element("input", "");
  field.readOnly = true;
  field.value = path;
  field.setAttribute("aria-label", "Local path");
  const copy = action(
    "Copy path",
    async () => {
      try {
        await navigator.clipboard.writeText(path);
        copy.textContent = "Copied";
      } catch {
        field.select();
        copy.textContent = "Select and copy manually";
      }
    },
    "primary",
  );
  const controls = element("div", "", "actions");
  controls.append(
    action("Close", () => modal.close()),
    copy,
  );
  modal.replaceChildren(
    element("h2", file ? "File location" : "Storage folder"),
    element(
      "p",
      file
        ? "This is the original storage path on the server. Folio names may differ."
        : "On the server computer, paste this path into File Explorer. New phone uploads appear in Incoming.",
    ),
    field,
    element(
      "p",
      "Manage files in Folio. Moving or editing them on disk can break access.",
    ),
    controls,
  );
  if (!modal.open) modal.showModal();
  field.select();
}
