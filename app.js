'use strict';
const $ = id => document.getElementById(id);
let db, items = [], tab = 'My files', parentId = null;
const openDB = indexedDB.open('folio', 1);
openDB.onupgradeneeded = () => openDB.result.createObjectStore('items', {keyPath:'id'});
openDB.onerror = () => alert('Enable browser storage and reload Folio.');
openDB.onsuccess = () => {
  db = openDB.result;
  load();
};
function load() {
  const request = db.transaction('items').objectStore('items').getAll();
  request.onsuccess = () => {
    items = request.result;
    render();
  };
}
function save(records, remove = false) {
  const tx = db.transaction('items','readwrite');
  const store = tx.objectStore('items');
  for (const item of records) {
    if (remove) store.delete(item.id);
    else store.put(item);
  }
  tx.oncomplete = ()=>{load();toast('Changes saved')};
  tx.onabort = () => alert('Could not save changes. Check available browser storage.');
}
function make(name, file = null) {
  return {id:crypto.randomUUID(), name, file, parentId, time:Date.now()};
}
function ancestors(item) {
  const chain = [];
  while (item?.parentId) {
    item = items.find(x => x.id === item.parentId);
    if (item) chain.unshift(item);
  }
  return chain;
}
function go(view, id = null) {
  tab = view;
  parentId = id;
  $('search').value = '';
  render();
}
function bytes(n) {
  if (n < 1024) return n + ' B';
  return n < 1048576 ? (n/1024).toFixed(1)+' KB' : (n/1048576).toFixed(1)+' MB';
}
function element(tag, label, cls = '') {
  const el = document.createElement(tag);
  el.textContent = label;
  el.className = cls;
  return el;
}
function action(label, fn, cls = 'plain', title = label) {
  const button = element('button', label, cls);
  button.title = title;
  button.setAttribute('aria-label', title);
  button.onclick = fn;
  return button;
}
function tool(title, fn) {
  const button = action('',fn,title.endsWith('star') || title === 'Star' ? 'tool star' : 'tool',title);
  button.append(icon(title === 'Unstar' ? 'Star' : title));
  return button;
}
function download(item) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(item.file);
  a.download = item.name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
async function edit(item) {
  const name = (await ask(item ? 'Rename' : 'New folder', item?.name || ''))?.trim();
  if (!name) return;
  if (/[\\/]/.test(name)) return alert('Choose a name without slashes.');
  save([item ? {...item,name} : make(name)]);
}
async function erase(item) {
  const group = items.filter(x => x === item || ancestors(x).includes(item));
  if (await ask('Permanently delete '+item.name+' ('+group.length+' items including contents)?',null,'text','Delete forever')) save(group,true);
}
function row(item) {
  const el = element('article','');
  const file = item.file;
  const ext = item.name.includes('.') ? item.name.split('.').pop().slice(0,4) : 'FILE';
  el.append(element('span',file ? ext.toUpperCase() : '',file ? 'file' : 'folder'));
  if (file) el.firstChild.dataset.kind = file.type.split('/')[0];
  if (tab !== 'Trash') el.oncontextmenu = e=>context(e,item);
  const name = tab === 'Trash' ? element('div',item.name,'name') :
    action(item.name, () => file ? download(item) : go('My files',item.id),'plain name');
  const detail = file ? bytes(file.size) : items.filter(x => x.parentId === item.id && !x.deleted).length+' items';
  name.append(element('small',detail+'  ·  '+new Date(item.time).toLocaleDateString()));
  el.append(name);
  if (tab === 'Trash') {
    el.append(action('Restore',()=>save([{...item,deleted:false}])),action('Delete forever',()=>erase(item)));
  } else {
    el.append(tool(item.star?'Unstar':'Star',()=>save([{...item,star:!item.star}])));
    if (file) el.append(tool('Download',()=>download(item)));
    el.append(tool('Rename',()=>edit(item)),tool('Trash',()=>save([{...item,deleted:true}])));
  }
  return el;
}
function render() {
  const query = $('search').value.trim().toLowerCase();
  const home = tab === 'My files' && !query;
  $('title').textContent = query ? 'Search results' : tab;
  $('upload').hidden = $('create').hidden = $('hint').hidden = !home;
  document.querySelectorAll('nav button').forEach(btn => btn.classList.toggle('active',btn.dataset.tab === tab));
  const crumbs = $('crumbs');
  crumbs.replaceChildren();
  if (home && parentId) {
    crumbs.append(action('My files',()=>go('My files')));
    for (const folder of ancestors({parentId})) crumbs.append(' / ',action(folder.name,()=>go(tab,folder.id)));
  }
  const visible = items.filter(x => {
    if (ancestors(x).some(a => a.deleted)) return false;
    if (query && !x.name.toLowerCase().includes(query)) return false;
    if (tab === 'Trash') return x.deleted;
    if (x.deleted) return false;
    if (tab === 'Starred') return x.star;
    if (tab === 'Images') return x.file?.type.startsWith('image/');
    if (tab === 'Media') return /^(audio|video)\//.test(x.file?.type);
    if (tab === 'Documents') return x.file && /\.(txt|md|pdf|docx?|xlsx?|pptx?|csv|rtf|odt)$/i.test(x.name);
    return query || x.parentId === parentId;
  });
  visible.sort((a,b) => {
    if ($('sort').value === 'Newest') return b.time-a.time;
    if ($('sort').value === 'Size') return (b.file?.size||0)-(a.file?.size||0);
    return Number(!!a.file)-Number(!!b.file) || a.name.localeCompare(b.name);
  });
  navigator.storage.estimate().then(({usage,quota})=>$('meter').value=usage/quota*100);
  $('usage').textContent = bytes(items.reduce((sum,x)=>sum+(x.file?.size||0),0))+' used on this device';
  $('count').textContent = visible.length+' item'+(visible.length===1?'':'s');
  $('list').replaceChildren(...visible.map(row));
  $('hint').classList.toggle('empty',!visible.length);
  if (!visible.length && !home) {
    const message = query ? 'No matches found' : tab === 'Trash' ? 'Trash is empty' :
      tab === 'Starred' ? 'Star a file or folder to see it here' : 'No '+tab.toLowerCase()+' yet';
    $('list').append(element('article',message,'notice'));
  }
  if (home && !visible.length) {
    $('hint').replaceChildren(element('b','Drop your files here'),element('span','or click to browse your device'));
  } else {
    $('hint').replaceChildren(icon('upload'),'Drop files here or click to browse');
  }
}
function upload(files) {
  if (db && !$('upload').hidden && files.length) save(Array.from(files,f=>make(f.name,f)));
}
$('picker').onchange = e => { upload(e.target.files); e.target.value = ''; };
$('upload').onclick = () => $('picker').click();
$('create').onclick = () => edit();
$('sort').onchange = $('search').oninput = render;
document.querySelectorAll('nav button').forEach(btn => btn.onclick = () => go(btn.dataset.tab));
document.ondragover = e => { e.preventDefault(); document.body.classList.add('drag'); };
document.ondragleave = () => document.body.classList.remove('drag');
document.ondrop = e => {
  e.preventDefault();
  document.body.classList.remove('drag');
  upload(e.dataTransfer.files);
};

const paths = {
  folder:'M3 6Q3 4 5 4H10L13 7H21V19H3Z',
  Star:'M12 2L15 9L22 10L17 15L18 22L12 18L6 22L7 15L2 10L9 9Z',
  Trash:'M3 6H21M9 6V3H15V6M5 6L6 21H18L19 6M10 10V17M14 10V17',
  doc:'M5 3H14L19 8V21H5ZM14 3V8H19M9 12H15M9 16H14',
  image:'M3 4H21V20H3ZM3 17L9 11L14 16L17 13L21 17M15 8H16',
  media:'M9 7L17 12L9 17ZM22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12',
  disk:'M3 14L6 5H18L21 14V20H3ZM3 14H21M16 17H17',
  search:'M17 17L22 22M19 11A8 8 0 1 1 3 11A8 8 0 1 1 19 11',
  plus:'M5 12H19M12 5V19',
  upload:'M12 15V3M6 9L12 3L18 9M4 15V20H20V15',
  Download:'M12 3V15M6 9L12 15L18 9M4 15V20H20V15',
  Rename:'M4 16L16 4L20 8L8 20L3 21ZM13 7L17 11',
  list:'M4 6H5M4 12H5M4 18H5M9 6H20M9 12H20M9 18H20',
  grid:'M4 4H10V10H4ZM14 4H20V10H14ZM4 14H10V20H4ZM14 14H20V20H14Z'
};
function icon(key) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 24 24');
  svg.setAttribute('aria-hidden','true');
  const path = document.createElementNS(svg.namespaceURI,'path');
  path.setAttribute('d',paths[key]);
  svg.append(path);
  return svg;
}
document.querySelectorAll('[data-icon]').forEach(el=>el.prepend(icon(el.dataset.icon)));
function setView(view) {
  $('list').classList.toggle('grid',view === 'grid');
  document.querySelectorAll('.switch button').forEach(btn=>{
    btn.setAttribute('aria-pressed',btn.dataset.icon === view);
    btn.onclick = () => setView(btn.dataset.icon);
  });
}
setView('list');
$('hint').onclick = () => $('picker').click();
document.addEventListener('keydown',e=>{
  if (!$('modal').open && e.key === '/' && document.activeElement !== $('search')) {
    e.preventDefault();
    $('search').focus();
  }
});

let toastTimer;
function toast(message) {
  $('toast').textContent = message;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(()=>$('toast').hidden=true,3000);
}
function ask(title, value=null, type='text', submit='Save') {
  return new Promise(resolve=>{
    const modal = $('modal');
    const form = element('form','');
    const input = element('input','');
    input.type = type;
    input.value = value ?? '';
    input.required = true;
    input.setAttribute('aria-label',title);
    form.append(element('h2',title));
    if (value !== null) form.append(input);
    const buttons = element('div','','actions');
    const cancel = action('Cancel',()=>modal.close());
    cancel.type = 'button';
    buttons.append(cancel,element('button',submit,'primary'));
    form.append(buttons);
    modal.replaceChildren(form);
    modal.onclose = ()=>resolve(null);
    form.onsubmit = e=>{
      e.preventDefault();
      resolve(value===null ? true : input.value);
      modal.close();
    };
    modal.showModal();
    if (value!==null) input.select();
  });
}
function context(e,item) {
  e.preventDefault();
  const menu = $('menu');
  menu.replaceChildren(action('Rename',()=>edit(item)),action(item.star?'Unstar':'Star',()=>save([{...item,star:!item.star}])),action('Move to trash',()=>save([{...item,deleted:true}])));
  menu.hidden = false;
  menu.style.left = Math.max(0,Math.min(e.clientX,innerWidth-menu.offsetWidth))+'px';
  menu.style.top = Math.max(0,Math.min(e.clientY,innerHeight-menu.offsetHeight))+'px';
}
document.addEventListener('click',()=>$('menu').hidden=true);
document.addEventListener('keydown',e=>{if(e.key==='Escape') $('menu').hidden=true});
function theme(dark) {
  document.body.classList.toggle('dark',dark);
  $('theme').textContent = dark?'☀ Light':'☾ Dark';
  localStorage.theme = dark?'dark':'light';
}
$('theme').onclick = ()=>theme(localStorage.theme!=='dark');
theme(localStorage.theme==='dark');
