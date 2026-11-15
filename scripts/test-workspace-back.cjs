const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/workspace-back.js', 'utf8');
function setup({path='/hospital/dashboard', stored=new Map(), referrer='', account='admin:1', blocked=false, shell=false, embedded=false, parent={}, opener=null, popup=false, controls=true}={}) {
  const events={}, documentEvents={}, assigned=[], navigated=[], focused=[];
  const location = {href:'http://hospital.test'+path,origin:'http://hospital.test'};
  const button={tagName:'BUTTON', dataset:{workspaceHome:'/hospital/dashboard',workspaceAccount:account}, disabled:false,
    setAttribute(name,value){this[name]=value;}, getAttribute(name){return this[name] || null;}, hasAttribute(){return false;}};
  const move=url=>{assigned.push(url);location.href=url;};
  const window={location:{assign:move,replace:move},parent,opener,closed:false,
    close(){if(popup)this.closed=true;},setTimeout:callback=>callback(),
    addEventListener:(name,callback)=>{events[name]=callback;}};
  if(shell) window.WorkspaceShell={navigate:(...args)=>{navigated.push(args);location.href=args[0];}};
  const sessionStorage={getItem:key=>{if(blocked)throw Error();return stored.get(key)||null;},setItem:(key,value)=>{if(blocked)throw Error();stored.set(key,value);}};
  const document={referrer,querySelector:()=>button,querySelectorAll:()=>controls?[button]:[],
    addEventListener:(name,callback)=>{documentEvents[name]=callback;},documentElement:{classList:{contains:()=>embedded}}};
  vm.runInNewContext(source,{window,location,document,sessionStorage,URL});
  const nav=window.WorkspaceNavigation;
  const realVisit=nav.visit;
  nav.visit=value=>{realVisit(value);location.href=new URL(value,location.href).href;};
  const realRestore=nav.restore;
  nav.restore=value=>{realRestore(value);location.href=new URL(value,location.href).href;};
  const click=(control=button,options={})=>{
    let prevented=false;
    documentEvents.click({target:{closest:()=>control},button:0,preventDefault(){prevented=true;},stopImmediatePropagation(){},...options});
    return prevented;
  };
  return {nav,button,events,assigned,navigated,stored,window,location,click,back:()=>nav.back()};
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
  // An action redirects back to the form page; it is never a displayed destination.
  app.location.href='http://hospital.test/hospital/registered_users?success=Saved';
  app.back();
  assert.deepEqual(app.navigated,[['http://hospital.test/hospital/dashboard',false]]);
});

test('the Pathology back control inside a frame uses the parent navigation history',()=>{
  let calls=0;
  const app=setup({embedded:true,parent:{WorkspaceNavigation:{back:()=>calls++}}});
  app.click();
  assert.equal(calls,1);
});

test('search and date changes keep the latest filters in one history entry',()=>{
  const app=setup({shell:true});
  app.nav.visit('/hospital/test-billing?keyword=CBC&bill_date=2026-11-07');
  app.nav.visit('/hospital/test-billing?bill_date=2026-11-08&keyword=ABO');
  app.nav.visit('/hospital/patients-info');
  app.back();
  assert.match(app.navigated[0][0],/bill_date=2026-11-08&keyword=ABO$/);
  app.back();
  assert.equal(app.navigated[1][0],'http://hospital.test/hospital/dashboard');
});

test('a print page returns to the last normal page without popping it',()=>{
  const stored=new Map();
  const prior=setup({stored});
  prior.nav.visit('/hospital/test-billing?bill_date=2026-11-08');
  const receipt=setup({stored,path:'/hospital/test-bill/10'});
  receipt.nav.back('/hospital/test-billing',true);
  assert.deepEqual(receipt.assigned,['http://hospital.test/hospital/test-billing?bill_date=2026-11-08']);
});

test('print popups close and focus the opener without changing its page',()=>{
  let focus=0;
  const opener={location:{origin:'http://hospital.test'},focus:()=>focus++};
  const app=setup({path:'/hospital/test-bill/10',opener,popup:true});
  app.nav.back('/hospital/test-billing',true);
  assert.equal(focus,1);
  assert.equal(app.window.closed,true);
  assert.deepEqual(app.assigned,[]);
});

test('a refused popup close uses the safe explicit fallback',()=>{
  const opener={location:{origin:'http://hospital.test'},focus(){}};
  const app=setup({path:'/hospital/test-bill/10',opener});
  app.nav.back('/hospital/test-billing?bill_date=2026-11-08',true);
  assert.deepEqual(app.assigned,['http://hospital.test/hospital/test-billing?bill_date=2026-11-08']);
});

test('direct receipts use their module fallback and reject unsafe destinations',()=>{
  for(const fallback of ['https://external.test/page','javascript:alert(1)','/hospital/delete_user']) {
    const app=setup({path:'/hospital/test-bill/10'});
    app.nav.back(fallback);
    assert.deepEqual(app.assigned,['http://hospital.test/hospital/dashboard']);
  }
  const app=setup({path:'/hospital/test-bill/10'});
  app.nav.back('/hospital/test-billing?bill_date=2026-11-08');
  assert.deepEqual(app.assigned,['http://hospital.test/hospital/test-billing?bill_date=2026-11-08']);
});

test('history records pages without a visible Back button',()=>{
  const stored=new Map();
  setup({stored,controls:false,path:'/hospital/test-billing'});
  const app=setup({stored,path:'/hospital/patients-info'});
  app.back();
  assert.deepEqual(app.assigned,['http://hospital.test/hospital/test-billing']);
});

test('modified clicks retain normal browser behavior',()=>{
  const app=setup({path:'/hospital/test-billing'});
  assert.equal(app.click(undefined,{ctrlKey:true}),false);
  assert.deepEqual(app.assigned,[]);
});

test('embedded Back falls back when the parent navigation is absent',()=>{
  const app=setup({path:'/hospital/test-billing',embedded:true});
  app.click();
  assert.deepEqual(app.assigned,['http://hospital.test/hospital/dashboard']);
});

test('print settings remain a normal destination but actions and auto-print pages are skipped',()=>{
  const app=setup({shell:true});
  app.nav.visit('/hospital/administration/pathology-print');
  app.nav.visit('/hospital/test-billing');
  app.back();
  assert.equal(app.navigated[0][0],'http://hospital.test/hospital/administration/pathology-print');
  const stored=new Map([['al-jumira-page-history:admin:1',JSON.stringify([
    'https://external.test/page','http://hospital.test/hospital/delete_user',
    'http://hospital.test/hospital/test-billing?auto_print=1','http://hospital.test/hospital/dashboard'])]]);
  const safe=setup({stored,path:'/hospital/patients-info'});
  safe.back();
  assert.deepEqual(safe.assigned,['http://hospital.test/hospital/dashboard']);
});


test('legacy report and receipt URLs never enter the navigation trail',()=>{
  const stored=new Map();
  const app=setup({stored});
  app.nav.visit('/hospital/patients-info?keyword=AJH30');
  for(const path of ['/hospital/test-bill/1','/hospital/admission-form/2','/hospital/pathology/report/3','/hospital/discharge-bill/saved/4','/hospital/certificates/demo/birth']) app.nav.visit(path);
  const entries=JSON.parse(stored.get('al-jumira-page-history:admin:1'));
  assert.deepEqual(entries,['http://hospital.test/hospital/dashboard','http://hospital.test/hospital/patients-info?keyword=AJH30']);
});
