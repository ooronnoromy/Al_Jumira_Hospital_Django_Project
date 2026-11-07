const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/workspace-back.js', 'utf8');
function setup({path='/hospital/dashboard', stored=new Map(), referrer='', account='admin:1', blocked=false, shell=false}={}) {
  const events={}, buttonEvents={}, assigned=[], navigated=[];
  const location = {href:'http://hospital.test'+path,origin:'http://hospital.test'};
  const button={dataset:{workspaceHome:'/hospital/dashboard',workspaceAccount:account}, disabled:false,
    addEventListener:(name,callback)=>{buttonEvents[name]=callback;}};
  const window={location:{assign:url=>assigned.push(url)},addEventListener:(name,callback)=>{events[name]=callback;}};
  if(shell) window.WorkspaceShell={navigate:(...args)=>navigated.push(args)};
  const sessionStorage={getItem:key=>{if(blocked)throw Error();return stored.get(key)||null;},setItem:(key,value)=>{if(blocked)throw Error();stored.set(key,value);}};
  const document={referrer,querySelectorAll:()=>[button],documentElement:{classList:{contains:()=>false}}};
  vm.runInNewContext(source,{window,location,document,sessionStorage,URL});
  return {nav:window.WorkspaceNavigation,button,events,assigned,navigated,stored,back:()=>buttonEvents.click()};
}
test('Back walks previous workspace pages in order, preserving filters',()=>{
  const app=setup({shell:true});
  app.nav.visit('/hospital/test-billing?bill_date=2026-11-07&keyword=CBC&_workspace=content');
  app.nav.visit('/hospital/patients-info?keyword=AJH30');
  app.back();
  assert.deepEqual(app.navigated[0],['http://hospital.test/hospital/test-billing?bill_date=2026-11-07&keyword=CBC',false]);
  app.back();
  assert.deepEqual(app.navigated[1],['http://hospital.test/hospital/dashboard',false]);
  assert.equal(app.button.disabled,true);
});
test('full page navigation and reload retain the previous page without duplicate entries',()=>{
  const stored=new Map();
  setup({stored}).nav.visit('/hospital/test-billing?bill_date=2026-11-07');
  setup({stored,path:'/hospital/test-billing?bill_date=2026-11-07'});
  const app=setup({stored,path:'/hospital/test-billing?bill_date=2026-11-07'});
  app.back();
  assert.deepEqual(app.assigned,['http://hospital.test/hospital/dashboard']);
});
test('first visit uses a same-workspace referrer and avoids external or sign-in pages',()=>{
  const app=setup({path:'/hospital/test-billing',referrer:'http://hospital.test/hospital/patients-info?keyword=AJH30'});
  app.back();
  assert.deepEqual(app.assigned,['http://hospital.test/hospital/patients-info?keyword=AJH30']);
  for(const referrer of ['https://external.test/page','http://hospital.test/hospital/login','http://hospital.test/hospital/']) {
    const first=setup({path:'/hospital/test-billing',referrer});
    first.back();
    assert.deepEqual(first.assigned,['http://hospital.test/hospital/dashboard']);
  }
});
test('browser Back restores the history position and future Back uses the earlier page',()=>{
  const app=setup({shell:true});
  app.nav.visit('/hospital/test-billing');
  app.nav.visit('/hospital/patients-info');
  app.nav.restore('/hospital/test-billing');
  app.back();
  assert.deepEqual(app.navigated,[['http://hospital.test/hospital/dashboard',false]]);
});
test('history belongs to each account within the tab',()=>{
  const stored=new Map();
  setup({stored}).nav.visit('/hospital/test-billing');
  const staff=setup({stored,account:'user:1',path:'/hospital/patients-info'});
  staff.back();
  assert.deepEqual(staff.assigned,['http://hospital.test/hospital/dashboard']);
});
test('Back still works when session storage is unavailable',()=>{
  const app=setup({blocked:true,shell:true});
  app.nav.visit('/hospital/test-billing');
  app.back();
  assert.deepEqual(app.navigated,[['http://hospital.test/hospital/dashboard',false]]);
});
test('form result messages do not add duplicate page entries or replay POST actions',()=>{
  const app=setup({shell:true});
  app.nav.visit('/hospital/registered_users');
  app.nav.visit('/hospital/registered_users?success=Saved');
  app.nav.visit('/hospital/delete_user');
  app.back();
  assert.deepEqual(app.navigated,[['http://hospital.test/hospital/dashboard',false]]);
});

test('the Pathology back control inside a frame uses the parent navigation history',()=>{
  let handler, calls=0;
  const button={addEventListener:(name,callback)=>{handler=callback;}};
  vm.runInNewContext(source,{
    document:{querySelectorAll:()=>[button],documentElement:{classList:{contains:()=>true}}},
    window:{parent:{WorkspaceNavigation:{back:()=>{calls++;}}}}
  });
  handler();
  assert.equal(calls,1);
});
