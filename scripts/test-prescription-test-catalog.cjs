const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

test('test suggestions use the active catalog spelling and exclude obsolete template names', () => {
    const source = fs.readFileSync('static/prescription-shortcuts.js', 'utf8');
    const context = vm.createContext({
        tests: [{name: 'Complete Blood Count'}, {name: 'Urine R/E'}],
        unique: items => [...new Set(items)], sameText: (a, b) => a.toLowerCase() === b.toLowerCase(),
        state: {suggestions: {tests: ['CBC', 'urine r/e', 'Inactive test']}},
        allTemplates: () => [{fields: {investigations: 'Obsolete test\ncomplete blood count'}}],
        linesOf: value => value.split('\n').filter(Boolean), field: () => ({value: 'Old prescribed test'}),
    });
    vm.runInContext(source.slice(source.indexOf('    function testLists()'), source.indexOf('    function renderTestChips()')), context);
    const lists = JSON.parse(JSON.stringify(context.testLists()));
    assert.deepEqual(lists.frequent, ['Urine R/E', 'Complete Blood Count']);
    assert.deepEqual(lists.all, ['Complete Blood Count', 'Urine R/E']);
    assert.deepEqual(lists.added, ['Old prescribed test']);
});

function catalog(fetcher) {
    const tests = [{id: 1, name: 'Old name'}], events = {}, calls = [];
    const window = {addEventListener: (name, callback) => { events[name] = callback; }};
    const select = {replaceChildren: (...options) => calls.push(['options', options])};
    const document = {currentScript: {dataset: {optionsUrl: '/catalog'}}, hidden: false,
        getElementById: id => id === 'testSelect' ? select : {dataset: {section: 'investigations'}},
        addEventListener: (name, callback) => { events[name] = callback; },
        dispatchEvent: event => calls.push(['event', event.type])};
    const context = vm.createContext({window, document, tests, fetch: fetcher,
        filterTests: () => calls.push(['filter']), showDraftToast: text => calls.push(['toast', text]),
        Option: function (text, value) { return {text, value}; },
        CustomEvent: function (type) { this.type = type; }});
    vm.runInContext(fs.readFileSync('static/prescription-test-catalog.js', 'utf8'), context);
    return {tests, calls, events, refresh: window.refreshPrescriptionTestCatalog};
}

test('refresh replaces renamed and deactivated choices and updates the open picker', async () => {
    let options;
    const ui = catalog(async (_, opts) => {
        options = opts;
        return {ok: true, json: async () => ({success: true, tests: [{id: 1, name: 'New name'}, {id: 2, name: 'New test'}]})};
    });
    const reference = ui.tests;
    await ui.refresh();
    assert.equal(reference, ui.tests);
    assert.deepEqual(Array.from(ui.tests, item => item.name), ['New name', 'New test']);
    assert.equal(options.cache, 'no-store');
    assert.deepEqual(ui.calls.at(-1), ['event', 'prescription-tests-updated']);
    assert.equal(typeof ui.events.focus, 'function');
    assert.equal(typeof ui.events.visibilitychange, 'function');
});

test('an offline refresh preserves the last catalog and reports the failure', async () => {
    const ui = catalog(async () => { throw new Error('Offline'); });
    assert.equal(await ui.refresh(), false);
    assert.equal(ui.tests[0].name, 'Old name');
    assert.equal(ui.calls[0][0], 'toast');
});
