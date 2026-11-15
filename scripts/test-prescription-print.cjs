const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/prescription-print.js', 'utf8');

function page(options = {}) {
    const calls = [], events = {};
    let click;
    const location = {origin: 'https://hospital.example', pathname: '/hospital/prescription/1',
        search: options.auto ? '?auto_print=1' : '', replace: url => calls.push(['replace', url])};
    const window = {location, closed: false, history: {length: 2, back: () => calls.push(['back'])},
        close() { calls.push(['close']); if (options.closeThrows) throw new Error('Refused'); if (options.popup) window.closed = true; },
        print: () => calls.push(['print']), setTimeout: callback => callback(),
        requestAnimationFrame: callback => callback(), addEventListener: (name, callback) => { events[name] = callback; }};
    window.parent = options.parent || window;
    window.frameElement = options.frame;
    const document = {readyState: 'loading', referrer: options.referrer ?? 'https://hospital.example/hospital/doctor-prescription',
        fonts: {ready: options.fonts || Promise.resolve()}, images: [],
        getElementById: () => ({dataset: {fallback: '/hospital/prescriptions'},
            addEventListener: (_, callback) => { click = callback; }})};
    vm.runInNewContext(source, {window, document, URL, URLSearchParams});
    return {click: () => click(), events, calls, window};
}

test('Close closes a script-opened print tab', () => {
    const ui = page({popup: true}); ui.click();
    assert.deepEqual(ui.calls, [['close']]);
});
test('Close returns to the editor even if the browser throws on window.close', () => {
    const ui = page({closeThrows: true}); ui.click();
    assert.deepEqual(ui.calls, [['close'], ['replace', 'https://hospital.example/hospital/doctor-prescription']]);
});
test('Close avoids returning to an auto-print page or an external referrer', () => {
    for (const referrer of ['', 'https://other.example/', 'https://hospital.example/hospital/other?auto_print=1']) {
        const ui = page({referrer}); ui.click();
        assert.deepEqual(ui.calls.at(-1), ['replace', '/hospital/prescriptions']);
    }
});
test('Close navigates the parent workspace instead of closing its window', () => {
    const calls = [];
    const ui = page({parent: {WorkspaceShell: {navigate: url => calls.push(url)}}}); ui.click();
    assert.deepEqual(calls, ['/hospital/prescriptions']);
    assert.deepEqual(ui.calls, []);
});
test('the fallback print frame is removed on Close and after printing', () => {
    for (const action of ['close', 'afterprint']) {
        let removed = false;
        const ui = page({parent: {}, frame: {id: 'prescriptionPrintFrame', remove() { removed = true; }}});
        if (action === 'close') ui.click(); else ui.events.afterprint();
        assert.equal(removed, true);
        assert.deepEqual(ui.calls, []);
    }
});
test('automatic printing waits for fonts and is cancelled when Close is pressed', async () => {
    let ready;
    const ui = page({auto: true, fonts: new Promise(resolve => { ready = resolve; })});
    const printing = ui.events.load();
    assert.deepEqual(ui.calls, []);
    ready(); await printing;
    assert.deepEqual(ui.calls, [['print']]);
    const cancelled = page({auto: true});
    cancelled.click(); await cancelled.events.load();
    assert.equal(cancelled.calls.some(call => call[0] === 'print'), false);
});


test('Close uses shared navigation when available without replaying browser history', () => {
    const ui = page();
    const calls = [];
    ui.window.WorkspaceNavigation = {back: (...args) => calls.push(args)};
    ui.click();
    assert.deepEqual(calls, [['/hospital/prescriptions', true]]);
    assert.deepEqual(ui.calls, []);
});
