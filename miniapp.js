// Launch hints choose a public tab only. They never identify or authorize a user.
const app = window.Telegram?.WebApp;
const tabs = Array.from(document.querySelectorAll('[role=tab]'));
const statusLine = document.getElementById('status');
const back = app?.isVersionAtLeast('6.1') ? app.BackButton : null;
const frames = new Map();
let active;

function groupFor(view) {
  return view === 'explorer' || view === 'cocktails' ? 'drinks' : 'groceries';
}
function selectTab(tab) {
  active = tab;
  const group = groupFor(tab.id);
  for (const button of tabs) {
    const selected = button === tab;
    button.setAttribute('aria-selected', String(selected));
    button.tabIndex = selected ? 0 : -1;
    const panel = document.getElementById(button.getAttribute('aria-controls'));
    panel.hidden = groupFor(button.id) !== group;
    if (selected) panel.setAttribute('aria-labelledby', tab.id);
  }
  const drinks = group === 'drinks';
  const brand = drinks ? 'Tipsy Toad' : 'Greedy Toad';
  const [groceriesLogo, drinksLogo] = document.querySelectorAll('.wordmark img');
  groceriesLogo.hidden = drinks;
  drinksLogo.hidden = !drinks;
  document.querySelector('.wordmark span').textContent = brand.replace(' ', '\n');
  document.title = brand + ' · ' + tab.textContent;
  if (back) tab === tabs[0] ? back.hide() : back.show();

  // Load each catalog once, preserving selections when switching sections.
  let frame = frames.get(group);
  if (!frame) {
    frame = document.createElement('iframe');
    frames.set(group, frame);
    frame.addEventListener('load', () => {
      frame.dataset.ready = 'true';
      if (groupFor(active.id) === group) display(frame);
    });
    frame.src = '/ui/' + group;
    document.getElementById(tab.getAttribute('aria-controls')).append(frame);
  }
  frame.title = tab.textContent;
  statusLine.hidden = false;
  statusLine.textContent = 'Загружаем данные…';
  if (frame.dataset.ready) display(frame);
}
function display(frame) {
  frame.contentWindow.postMessage(active.id, location.origin);
  statusLine.hidden = true;
}
function navigate(tab) {
  const url = new URL(location.href);
  url.searchParams.set('tab', tab.id);
  history.replaceState(null, '', url);
  selectTab(tab);
}
for (const tab of tabs) {
  const id = 'panel-' + groupFor(tab.id);
  tab.setAttribute('aria-controls', id);
  if (!document.getElementById(id)) {
    const panel = document.createElement('div');
    panel.id = id;
    panel.setAttribute('role', 'tabpanel');
    document.body.append(panel);
  }
  tab.onclick = () => navigate(tab);
  tab.onkeydown = event => {
    const i = tabs.indexOf(tab);
    const target = {ArrowRight: (i+1)%tabs.length, ArrowLeft: (i+tabs.length-1)%tabs.length,
                    Home: 0, End: tabs.length-1}[event.key];
    if (target === undefined) return;
    event.preventDefault();
    tabs[target].focus();
    navigate(tabs[target]);
  };
}
function start() {
  const params = new URLSearchParams(location.search);
  const target = params.get('tab') || params.get('tgWebAppStartParam') ||
                 app?.initDataUnsafe?.start_param || location.hash.slice(1);
  selectTab(tabs.find(tab => tab.id === target || tab.dataset.command === target) || tabs[0]);
  if (!app) return;
  back?.onClick(() => navigate(tabs[0]));
  const resize = () => {
    if (app.viewportHeight > 0) document.body.style.height = app.viewportHeight + 'px';
  };
  app.onEvent('viewportChanged', resize);
  app.ready();
  app.expand();
  resize();
}
start();
