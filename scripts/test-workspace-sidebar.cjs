const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/workspace-sidebar.js', 'utf8');

function setup({embedded = false, prefix = '/hospital/', page = '', method = 'GET'} = {}) {
  const listeners = {}, windowListeners = {}, assignments = [], shellCalls = [], topAssignments = [];
  const location = {href: `http://hospital.test${prefix}patients-registration`,
    origin: 'http://hospital.test', pathname: `${prefix}patients-registration`, search: ''};
  const classes = {add() {}, remove() {}, toggle() {}, contains: () => embedded};
  const menu = {dataset: {workspaceGroup: 'hospital', workspaceMethod: method, workspacePage: page},
    scrollTop: 0, addEventListener() {}, querySelectorAll: () => []};
  const sidebar = {querySelector: selector => selector === '.ws-navigation' ? menu : {href: `${location.origin}${prefix}dashboard`}};
  const host = {classList: classes, setAttribute() {}, replaceChildren(frame) { host.frame = frame; }};
  const frame = {name: '', className: '', setAttribute() {}, addEventListener(name, callback) { frame[name] = callback; }};
  const document = {documentElement: {classList: classes}, body: {classList: classes, hasAttribute: () => false},
    querySelector: selector => selector === '#ws-sidebar' ? sidebar : selector === '.ws-page' ? host : null,
    querySelectorAll: () => [], addEventListener: (name, callback) => { listeners[name] = callback; },
    createElement: () => frame};
  const window = {location: {...location, assign: url => assignments.push(url)},
    matchMedia: () => ({matches: false}), scrollTo() {},
    addEventListener: (name, callback) => { windowListeners[name] = callback; },
    frameElement: {hasAttribute: () => true},
    top: {location: {assign: url => topAssignments.push(url)}},
    parent: {WorkspaceShell: {accepts: () => false, navigate: url => shellCalls.push(url)}}};
  const context = {window, location, document, URL,
    history: {replaceState() {}, pushState() {}},
    sessionStorage: {getItem: () => null, setItem() {}}};
  vm.runInNewContext(source, context);
  function click(url, options = {}) {
    let prevented = false;
    const anchor = {href: url, target: '', hasAttribute: () => false, closest: () => true};
    listeners.click({button: 0, defaultPrevented: false, target: {closest: () => anchor},
      preventDefault() { prevented = true; }, ...options});
    return prevented;
  }
  return {window, location, assignments, shellCalls, topAssignments, host, frame, windowListeners, click};
}

test('Patients Profile owns the whole window instead of the sidebar frame', () => {
  const app = setup();
  const url = 'http://hospital.test/hospital/patients-info?keyword=AJH1';
  assert.equal(app.window.WorkspaceShell.accepts(new URL(url)), false);
  // A sidebar link is left to the browser's normal document navigation.
  assert.equal(app.click(url), false);
  assert.equal(app.host.frame, undefined);
  // A form or redirect inside the frame that lands on the profile leaves the shell.
  app.window.WorkspaceShell.navigate('http://hospital.test/hospital/patients-registration');
  app.frame.contentWindow = {location: {href: `${url}&_workspace=content`}};
  app.frame.load();
  assert.deepEqual(app.assignments, [url]);
});

test('embedded links to Patients Profile replace the whole window', () => {
  const app = setup({embedded: true});
  assert.equal(app.click('http://hospital.test/hospital/patients-info?keyword=AJH1&_workspace=content'), true);
  assert.deepEqual(app.topAssignments, ['http://hospital.test/hospital/patients-info?keyword=AJH1']);
  assert.deepEqual(app.shellCalls, []);
});

test('Dashboard links use the full page from both hospital URL layouts', () => {
  for (const prefix of ['/', '/hospital/']) {
    const app = setup({prefix});
    const url = `http://hospital.test${prefix}dashboard`;
    assert.equal(app.window.WorkspaceShell.accepts(new URL(url)), false);
    // A top-level link is left to the browser's normal document navigation.
    assert.equal(app.click(url), false);
    assert.deepEqual(app.assignments, []);
    app.window.WorkspaceShell.navigate(url);
    assert.deepEqual(app.assignments, [url]);
    assert.equal(app.host.frame, undefined);
  }
});

test('embedded Dashboard links reach the parent even when it rejects framing', () => {
  const app = setup({embedded: true});
  const url = 'http://hospital.test/hospital/dashboard#today-appointments';
  assert.equal(app.click(url), true);
  assert.deepEqual(app.shellCalls, [url]);
});

test('normal modules stay framed but a redirect to Dashboard leaves the frame', () => {
  const app = setup();
  app.window.WorkspaceShell.navigate('http://hospital.test/hospital/test-billing');
  assert.match(app.host.frame.src, /test-billing\?_workspace=content$/);
  app.frame.contentWindow = {location: {href: 'http://hospital.test/hospital/dashboard?_workspace=content'}};
  app.frame.load();
  assert.deepEqual(app.assignments, ['http://hospital.test/hospital/dashboard']);
});

test('Back navigation to Dashboard restores its full page', () => {
  const app = setup();
  app.window.WorkspaceShell.navigate('http://hospital.test/hospital/test-billing');
  const url = 'http://hospital.test/hospital/dashboard';
  app.windowListeners.popstate({state: {workspace: true, url}});
  assert.deepEqual(app.assignments, [url]);
});

test('modified clicks retain normal browser behavior', () => {
  const app = setup();
  assert.equal(app.click('http://hospital.test/hospital/dashboard', {ctrlKey: true}), false);
  assert.deepEqual(app.assignments, []);
});

test('standalone Service Usage reloads rebuild the content frame', () => {
  const app = setup({page: 'service_usage_report'});
  assert.match(app.host.frame.src, /_workspace=content$/);
  assert.equal(setup({page: 'service_usage_report', method: 'POST'}).host.frame, undefined);
  assert.equal(setup({embedded: true, page: 'service_usage_report'}).host.frame, undefined);
});


test('legacy receipts and reports open outside the navigation frame', () => {
  const app = setup();
  for (const path of ['test-bill/1', 'admission-form/2', 'pathology/report/3', 'discharge-bill/saved/4', 'certificates/demo/birth']) {
    const url = `http://hospital.test/hospital/${path}`;
    assert.equal(app.window.WorkspaceShell.accepts(new URL(url)), false);
    assert.equal(app.click(url), false);
  }
  assert.equal(app.host.frame, undefined);
});
