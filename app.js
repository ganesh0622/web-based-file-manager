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
  tx.oncomplete = load;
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
function download(item) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(item.file);
  a.download = item.name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
function edit(item) {
  const name = prompt(item ? 'Rename' : 'New folder', item?.name || '')?.trim();
  if (!name) return;
  if (/[\\/]/.test(name)) return alert('Choose a name without slashes.');
  save([item ? {...item,name} : make(name)]);
}
function erase(item) {
  const group = items.filter(x => x === item || ancestors(x).includes(item));
  if (confirm('Permanently delete '+item.name+' ('+group.length+' items including contents)?')) save(group,true);
}
function row(item) {
  const el = element('article','');
  const file = item.file;
  const ext = item.name.includes('.') ? item.name.split('.').pop().slice(0,4) : 'FILE';
  el.append(element('span',file ? ext.toUpperCase() : '',file ? 'file' : 'folder'));
  const name = tab === 'Trash' ? element('div',item.name,'name') :
    action(item.name, () => file ? download(item) : go('My files',item.id),'plain name');
  const detail = file ? bytes(file.size) : items.filter(x => x.parentId === item.id && !x.deleted).length+' items';
  name.append(element('small',detail+'  ·  '+new Date(item.time).toLocaleDateString()));
  el.append(name);
  if (tab === 'Trash') {
    el.append(action('Restore',()=>save([{...item,deleted:false}])),action('Delete forever',()=>erase(item)));
  } else {
    el.append(action(item.star?'★':'☆',()=>save([{...item,star:!item.star}]),'plain star',item.star?'Unstar':'Star'));
    if (file) el.append(action('↓',()=>download(item),'plain','Download'));
    el.append(action('Rename',()=>edit(item)),action('Trash',()=>save([{...item,deleted:true}])));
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
    return query || x.parentId === parentId;
  });
  visible.sort((a,b) => {
    if ($('sort').value === 'Newest') return b.time-a.time;
    if ($('sort').value === 'Size') return (b.file?.size||0)-(a.file?.size||0);
    return Number(!!a.file)-Number(!!b.file) || a.name.localeCompare(b.name);
  });
  $('usage').textContent = bytes(items.reduce((sum,x)=>sum+(x.file?.size||0),0))+' used on this device';
  $('count').textContent = visible.length+' item'+(visible.length===1?'':'s');
  $('list').replaceChildren(...visible.map(row));
  if (!visible.length) $('list').append(element('article',home?'Create a folder or upload your first file.':query?'No matches found.':tab==='Trash'?'Trash is empty.':'Star a file or folder to see it here.'));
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
