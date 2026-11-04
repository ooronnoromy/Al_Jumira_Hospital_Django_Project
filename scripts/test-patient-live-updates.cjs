const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/patient-live-updates.js', 'utf8');

function setup(mode = 'registration') {
    const listeners = {};
    const current = {innerHTML: 'old', contains: () => false};
    const incoming = {innerHTML: 'new'};
    let calls = 0, events = 0, tick, lastEvent;
    const document = {
        body: {dataset: {patientLive: mode}}, hidden: false, activeElement: null,
        querySelector: () => current,
        dispatchEvent: event => { events++; lastEvent = event; },
        addEventListener: (name, callback) => { listeners[name] = callback; }
    };
    const fresh = {body: {dataset: {patientLive: mode}}, querySelector: () => incoming};
    const window = {
        setInterval: callback => { tick = callback; return 1; }, clearInterval() {},
        setTimeout: () => 1, clearTimeout() {},
        addEventListener: (name, callback) => { listeners[name] = callback; }
    };
    const context = {
        window, document, location: {href: 'https://hospital.test/patients-registration?view=list&date=2026-11-04'},
        navigator: {onLine: true}, URL, AbortController,
        CustomEvent: class {constructor(type, options) { this.type = type; this.detail = options?.detail; }},
        DOMParser: class {parseFromString() { return fresh; }},
        fetch: async url => {
            calls++;
            assert.equal(url.searchParams.get('date'), '2026-11-04');
            assert.equal(url.searchParams.get('_workspace'), 'content');
            return {ok: true, status: 200, text: async () => ''};
        }
    };
    vm.runInNewContext(source, context);
    return {context, current, incoming, fresh, listeners, tick, refresh: window.PatientLiveUpdates.refresh,
        calls: () => calls, events: () => events, lastEvent: () => lastEvent};
}

test('updates list regions without navigation; unchanged responses preserve client filtering', async () => {
    const app = setup();
    await app.tick();
    assert.equal(app.current.innerHTML, 'new');
    assert.equal(app.events(), 1);
    app.current.innerHTML = 'new with search filter applied';
    await app.tick();
    assert.equal(app.current.innerHTML, 'new with search filter applied');
    assert.equal(app.events(), 1);
});

test('does not replace focused controls and updates them after focus leaves', async () => {
    const app = setup('samples');
    app.current.contains = () => true;
    await app.refresh();
    assert.equal(app.current.innerHTML, 'old');
    app.current.contains = () => false;
    await app.refresh();
    assert.equal(app.current.innerHTML, 'new');
});

test('hidden/offline pages pause requests; focus resumes and failures retry', async () => {
    const app = setup();
    app.context.document.hidden = true;
    await app.tick();
    assert.equal(app.calls(), 0);
    app.context.document.hidden = false;
    app.context.navigator.onLine = false;
    await app.tick();
    assert.equal(app.calls(), 0);
    app.context.navigator.onLine = true;
    const original = app.context.fetch;
    app.context.fetch = async () => { throw Error('offline'); };
    await app.refresh();
    assert.equal(app.current.innerHTML, 'old');
    app.context.fetch = original;
    await app.listeners.focus();
    assert.equal(app.current.innerHTML, 'new');
});

test('overlapping ticks share one active request; login/permission changes stop polling', async () => {
    const app = setup('prescription');
    let release;
    const original = app.context.fetch;
    let count = 0;
    app.context.fetch = async url => { count++; await new Promise(resolve => {release = resolve;}); return original(url); };
    const pending = app.refresh();
    await app.refresh();
    assert.equal(count, 1);
    release();
    await pending;
    app.context.fetch = async () => ({ok: false, status: 403});
    await app.refresh();
    app.context.fetch = original;
    await app.refresh();
    assert.equal(app.calls(), 1);
});

test('pathology delegates live data to its selection-aware handler without replacing the result editor', async () => {
    const app = setup('pathology');
    await app.tick();
    assert.equal(app.current.innerHTML, 'old');
    assert.equal(app.lastEvent().type, 'pathology-live-response');
    assert.equal(app.lastEvent().detail, app.fresh);
});
