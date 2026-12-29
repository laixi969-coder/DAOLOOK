'use strict';
// Deterministic application-level regressions; no server, provider, or browser.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {createDraftStore} = require('../web/draft-store.js');
const CreationTools = require('../web/creation-tools.js');
function context(admin = false) {
  const values=new Map();
  const storage={getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k),key:i=>[...values.keys()][i],get length(){return values.size;}};
  const ctx=vm.createContext({assert,console,createDraftStore,CreationTools,URL,URLSearchParams,structuredClone,
    localStorage:storage,sessionStorage:storage,setTimeout(){},clearTimeout(){},
    document:{handlers:{},querySelector:()=>null,querySelectorAll:()=>[],addEventListener(type,handler){(this.handlers[type]||=[]).push(handler);}},
    window:{addEventListener(){},scrollTo(){}},location:{hash:''}});
  function load(file) { vm.runInContext(fs.readFileSync(require.resolve(file),'utf8'),ctx); }
  load('../web-shared/ui.js');
  if (admin) {
    load('../web-admin/console.js');
    load('../web-admin/admin-overview.js');
    load('../web-admin/admin-finance.js');
    vm.runInContext("S.boot={user:{id:'user',role:'admin'}}; render=()=>{};toast=()=>{};",ctx);
    return ctx;
  }
  load('../web/app.js');
  load('../web/overseas.js');
  load('../web/workbench.js');
  vm.runInContext(`
    S.boot={user:{id:'user'},projects:[{id:'project'}],rules:{},credits:{}};
    S.project='project';S.workspaceKey='user:project';S.workspacePages=1;
    S.original.assets=[];S.overseasForm=overseasDefaults();
    render=()=>{};toast=()=>{};
    globalThis.page=(sources=[],cursor=null)=>({sources,briefs:[],assets:[],creations:[],images:[],pagination:{more:!!cursor,cursor,limit:25}});
  `,ctx);
  return ctx;
}
async function test(name,code,admin = false) {
  await vm.runInContext(`(async()=>{${code}})()`,context(admin));
  console.log('PASS '+name);
}
const testAdmin = (name, code) => test(name, code, true);
(async()=>{
  await testAdmin('editing a facts prompt selects its own task type once',`
    S.admin={skills:[{id:'analysis',name:'xhs_analysis'}, {id:'facts',name:'asset_facts',version:2,prompt:'要点'},
      {id:'old',name:'asset_facts',version:1,prompt:'归档'}]};
    let markup;
    modal=(_title,html)=>{markup=html;};
    actions['edit-skill']({dataset:{id:'facts'}});
    assert.ok(markup.includes('<option selected>asset_facts</option>'));
    assert.equal(markup.split('asset_facts').length-1,1);
  `);
  await test('startup sends an expired MFA session to login and still admits a first demo visit',`
    const start = document.handlers.DOMContentLoaded[0];
    const nodes = {'#app':{}, '#login-error':{}, '#totp-field':{hidden:true}, '#totp':{focus(){}}};
    document.querySelector = selector => nodes[selector];
    const requests = [];
    let message = '管理员需要使用动态验证码重新登录', signedIn = false;
    const boot = {user:{id:'demo'},projects:[{id:'project'}],credits:{},rules:{}};
    api = async path => {
      requests.push(path);
      if (path === '/api/public') return {mode:'demo'};
      if (path === '/api/auth/demo') { signedIn = true; return {ok:true}; }
      if (path === '/api/bootstrap') {
        if (signedIn) return boot;
        throw Object.assign(new Error(message), {status:401});
      }
      if (path === '/api/tasks') return [];
      if (path.startsWith('/api/workspace?')) return page();
      throw new Error(path);
    };
    await start();
    assert.ok(nodes['#app'].innerHTML.includes('id="login-form"'));
    assert.equal(nodes['#totp-field'].hidden, false);
    assert.equal(nodes['#login-error'].textContent, message);
    assert.deepEqual(requests, ['/api/public','/api/bootstrap']);
    message = '请先登录';
    let landing;
    location.replace=url=>{landing=url;};
    await start();
    assert.equal(landing,'/examples.html');
    assert.equal(signedIn,false);
    location.hash='#discover';
    await start();
    assert.equal(signedIn, true);
    assert.equal(S.boot.user.id, 'demo');
  `);
  await test('image uploads keep original bytes when possible and resize oversized photos proportionally',`
    const limit=2*1024*1024;
    globalThis.FileReader=class {readAsDataURL(file){this.result=file.data;this.onload();}};
    const small={name:'原图.png',type:'image/png',size:limit,data:'data:image/png;base64,original'};
    assert.equal(await photoDataURL(small),small.data);
    const large={...small,size:limit+1,slice:()=>({arrayBuffer:async()=>new Uint8Array([137,80,78,71,13,10,26,10]).buffer})};
    let encodedSize=limit,dimensions;
    globalThis.createImageBitmap=async()=>({width:1200,height:1600,close(){}});
    document.createElement=()=>({
      getContext:()=>({drawImage:(img,x,y,w,h)=>{dimensions=[w,h];}}),
      toBlob(done,type){
        const size=Math.round(encodedSize*this.width*this.height/(1200*1600));
        done(size ? {type,size,data:'data:'+type+';base64,compressed'} : null);
      }
    });
    globalThis.Image=class {async decode(){}};
    let submitted;
    api=async(path,options)=>{submitted=JSON.parse(options.body);return {id:'photo'};};
    saveDraft=()=>{};
    await uploadProjectPhotos({id:'original-photo-file',files:[large]});
    assert.equal(submitted.content,'data:image/webp;base64,compressed');
    assert.equal(submitted.name,large.name);
    assert.deepEqual(dimensions,[1200,1600]);
    encodedSize=limit*3;
    assert.equal(await photoDataURL(large),submitted.content);
    assert.ok(dimensions[0]<1200 && Math.abs(dimensions[0]/dimensions[1]-0.75)<0.002);
    encodedSize=0;
    await assert.rejects(photoDataURL(large),/压缩/);
    await assert.rejects(photoDataURL({...large,type:'image/jpeg'}),/格式与内容不一致/);
    await assert.rejects(photoDataURL({...large,type:'image/svg+xml'}),/只支持/);
    createImageBitmap=async()=>{throw new Error('InvalidStateError');};
    await assert.rejects(photoDataURL(large),/无法解码/);
  `);
  await test('file imports apply only to the current project, form and selected file',`
    const fields = {'#asset-content':{value:''}, '#asset-name':{value:''}, '#asset-kind':{value:'产品信息'}};
    document.querySelector = selector => fields[selector];
    let reader;
    globalThis.FileReader = class {readAsDataURL() {reader = this;}};
    const photo = {name:'商品图.png', type:'image/png', size:8};
    const input = {id:'asset-file', dataset:{}, files:[photo], isConnected:true};
    const change = () => document.handlers.change[0]({target:input});
    const finishPhoto = () => {reader.result='data:image/png;base64,AAAA'; reader.onload();};
    const first = change();
    S.project = 'another-project';
    finishPhoto(); await first;
    assert.equal(fields['#asset-content'].value, '');
    const closed = change();
    input.isConnected = false;
    finishPhoto(); await closed;
    assert.equal(fields['#asset-content'].value, '');
    input.isConnected = true;
    const replaced = change();
    input.files = [{name:'要点.txt', type:'text/plain', size:8, text:async () => '当前文件'}];
    await change();
    finishPhoto(); await replaced;
    assert.equal(fields['#asset-content'].value, '当前文件');
    assert.equal(fields['#asset-name'].value, '要点.txt');
    assert.equal(fields['#asset-kind'].value, '产品信息');
    input.files = [photo];
    const selected = change();
    finishPhoto(); await selected;
    assert.equal(fields['#asset-content'].value, 'data:image/png;base64,AAAA');
    assert.equal(fields['#asset-kind'].value, '图片');
    assert.equal(fields['#asset-name'].value, '商品图.png');
    fields['#asset-name'].value = '自定义名称';
    input.files = [{name:'说明.txt', type:'text/plain', size:8, text:async () => '更新说明'}];
    await change();
    assert.equal(fields['#asset-content'].value, '更新说明');
    assert.equal(fields['#asset-name'].value, '自定义名称');
    assert.equal(fields['#asset-kind'].value, '产品信息');
  `);
  await testAdmin('finance trend displays negative net receipts and preserves a missing supplier cost',`
    const html=financeTrend({start:'2025-02-01',end:'2025-02-01',daily:[{day:'2025-02-01',net:-120000,cost:0,bills:0}]});
    assert.ok(html.includes('−$0.12') && html.includes('已入账成本 —'));
    assert.ok(!html.includes('NaN'));
    assert.equal(financeMoney(0),'$0.00');
    assert.equal(financePercent(null),'—');
    assert.equal(decimalMicros(-1),'-0.000001');
  `);
  await testAdmin('model comparisons distinguish a recorded zero, partial coverage and missing history',`
    const model={operation:'model:p/example',calls:2,measured:2,estimated:0,reserved:10};
    const report={models:[{...model,estimated:400}],previous_models:[model]};
    assert.ok(modelComparison(report).includes('+$0.0004'));
    report.models[0].measured=1;
    assert.ok(modelComparison(report).includes('<td>估算覆盖不足</td>'));
    S.adminCompareBasis='average';
    assert.ok(modelComparison(report).includes('+$0.0004'));
    report.previous_models=[];
    assert.ok(modelComparison(report).includes('<td>上期无记录</td>'));
  `);
  await testAdmin('quiet customer project, task and call drilldowns stay in the prior period',`
    S.page='admin'; S.adminTab='overview'; S.boot.user.role='admin';
    S.adminOverview={daily:Array(7),end:'2025-02-10',previous_end:'2025-02-03',
      followup:{segment:'quiet',data:{customers:[{id:'u',email:'u@example.test'}]}}};
    const queries=[];
    api=async path=>{
      const q=new URL(path,'http://localhost').searchParams;
      queries.push(q);
      return {groups:[{id:q.get('dimension')==='project'?'p':'original',name:'group'}],summary:{models:[]}};
    };
    await openFollowupCost(0);
    await openCostGroup(0);
    await openCostGroup(0);
    await openCostAncestor(1);
    assert.deepEqual(queries.map(q=>q.get('dimension')),['project','kind','calls','project']);
    assert.ok(queries.every(q=>q.get('end')==='2025-02-03'));
    assert.deepEqual(JSON.parse(queries[2].get('scope')),{user:'u',project:'p',kind:'original'});
    await actions['cost-current']();
    assert.equal(queries.at(-1).get('end'),'2025-02-10');
  `);
  await test('initial workspace stays bounded; refresh replays only loaded pages',`
    let requests=[];let changed=false;
    api=async path=>{
      requests.push(path);
      if(path==='/api/tasks')return [];
      if(path==='/api/bootstrap')return S.boot;
      if(path.includes('cursor=second'))return page([{id:'older',saved:changed?1:0}],'third');
      return page([{id:'newer',saved:0}],'second');
    };
    await refresh();assert.equal(requests.filter(p=>p.startsWith('/api/workspace')).length,1);
    await loadMoreWorkspace();assert.equal(S.workspacePages,2);
    changed=true;requests=[];await refresh();
    assert.equal(S.workspace.sources.length,2);
    assert.equal(S.workspace.sources.find(r=>r.id==='older').saved,1);
    assert.equal(requests.filter(p=>p.startsWith('/api/workspace')).length,2);
    assert.equal(S.workspace.pagination.cursor,'third');
  `);
  await test('active historical source survives mutation refresh outside loaded pages',`
    S.page='detail';S.detail='older';
    api=async path=>path.startsWith('/api/workspace')?page([{id:'newer'}],'second'):
      path==='/api/tasks'?[]:path==='/api/bootstrap'?S.boot:
      {id:'older',saved:1,data:{kind:'source'}};
    await refresh();assert.equal(S.workspace.sources.find(r=>r.id==='older').saved,1);
    assert.equal(S.workspacePages,1);
  `);
  await test('stale load-more cannot overwrite refreshed data or cursor',`
    S.workspace=page([{id:'before'}],'old');let finish;
    api=()=>new Promise(resolve=>finish=resolve);
    const pending=loadMoreWorkspace();
    api=async path=>path.startsWith('/api/workspace')?page([{id:'fresh'}],'current'):path==='/api/tasks'?[]:S.boot;
    await refresh();finish(page([{id:'stale'}],'wrong'));await pending;
    assert.equal(JSON.stringify(S.workspace.sources.map(r=>r.id)),JSON.stringify(['fresh']));
    assert.equal(S.workspace.pagination.cursor,'current');assert.equal(S.loadingWorkspace,false);
  `);
  await test('slower same-project refresh cannot replace newest refresh',`
    let finish;
    api=path=>path.startsWith('/api/workspace')?new Promise(resolve=>finish=resolve):Promise.resolve(path==='/api/tasks'?[]:S.boot);
    const pending=refresh();
    api=async path=>path.startsWith('/api/workspace')?page([{id:'latest'}]):path==='/api/tasks'?[]:S.boot;
    await refresh();finish(page([{id:'obsolete'}]));await pending;
    assert.equal(S.workspace.sources[0].id,'latest');
  `);
  await test('off-page assets survive changes while visible unchecked assets are removed',`
    document.querySelectorAll=()=>[{value:'visible-on',checked:true},{value:'visible-off',checked:false}];
    assert.equal(JSON.stringify(selectedAssetIDs('original-asset',['off-page','visible-off'])),JSON.stringify(['off-page','visible-on']));
    const fields={'#original-goal':'leads','#original-platform':'xhs','#original-topic':'product','#original-keyword':'','#original-requirements':'','#original-temporary':'real facts'};
    document.querySelector=s=>({value:fields[s]});
    S.original.assets=['off-page','visible-off'];let submitted;
    api=async(path,options)=>{submitted=JSON.parse(options.body);throw Error('stop after capture');};
    await startOriginal();assert.equal(JSON.stringify(submitted.assets),JSON.stringify(['off-page','visible-on']));
    for(const key of ['platform','goal','topic','market','language','temporary','requirements','duration'])fields['#overseas-'+key]=key==='duration'?'24':'value';
    S.overseasForm={assets:['off-page','visible-off']};
    assert.equal(JSON.stringify(overseasFormValues().assets),JSON.stringify(['off-page','visible-on']));
  `);
  await test('creation context hydrates its source and compact images on demand',`
    let requests=[];
    api=async path=>{
      requests.push(path);
      if(path.includes('/creations/old/images'))return [{id:'cover',creation_id:'old',data:{url:'/api/media/images/cover?project_id=project'}}];
      if(path.includes('/creations/old'))return {id:'old',source_id:'brief',data:{}};
      return {id:'brief',data:{kind:'brief'}};
    };
    const creation=await ensureCreationContext('old',true);
    assert.equal(creation.id,'old');assert.equal(S.workspace.briefs[0].id,'brief');assert.equal(S.workspace.images[0].id,'cover');
    assert.equal(requests.length,3);assert.equal(requests.some(p=>p.startsWith('/api/workspace')),false);
  `);
  await test('stale creation detail cannot enter a different project',`
    let finish;api=()=>new Promise(resolve=>finish=resolve);
    const pending=ensureCreationContext('old',true);S.project='another';
    finish({id:'old',source_id:'brief',data:{}});await pending;
    assert.equal(S.workspace.creations.length,0);assert.equal(S.workspace.images.length,0);
  `);
  await test('a cover suggestion only changes the title and undo restores the last hand edit',`
    globalThis.Event=class { constructor(type){this.type=type;} };
    const undo={hidden:true,dataset:{}}, titles=['要先买工具吗？','现场提供工具'].map(title=>({dataset:{title}}));
    const changes=[],input={value:'手写标题',focus(){},dispatchEvent(e){changes.push([e.type,this.value]);}};
    document.querySelector=s=>s==='#cover-title'?input:undo;
    document.querySelectorAll=s=>titles;
    actions['cover-use'](titles[0]);
    actions['cover-use'](titles[1]);
    actions['cover-restore'](undo);
    assert.equal(input.value,'手写标题');
    assert.equal(undo.hidden,true);
    actions['cover-use'](titles[0]);
    input.value='第二次手写';
    actions['cover-use'](titles[1]);
    actions['cover-restore'](undo);
    assert.deepEqual(changes.at(-1),['input','第二次手写']);
    assert.equal(changes.length,6);
  `);
  await test('cover plan hydrates its off-page photo before building selector',`
    S.workspace.creations=[{id:'draft',source_id:'source',data:{}}];S.workspace.sources=[{id:'source',data:{}}];
    api=async path=>path.includes('/images?')?[]:{id:'old-photo',kind:'图片',name:'Old photo',content:'data:image/png;base64,AAAA'};
    const contextApi=api;api=async(path,options)=>path==='/api/cover/plan'?{brief:{asset_id:'old-photo',style:'brand',title:'Title',points:[],subtitle:'',brand:''},styles:[],recommended:'brand'}:contextApi(path,options);
    let markup='';modal=(title,html)=>{markup=html;};document.querySelector=()=>({classList:{add(){}}});previewCover=async()=>{};
    await coverStudio('draft');
    assert.equal(markup.includes('value="old-photo" selected'),true);
    assert.equal(S.workspace.assets[0].content,'/api/media/assets/old-photo?project_id=project');
  `);
  await test('historical remote covers open directly without cross-origin fetch',`
    S.workspace.images=[{id:'image',data:{url:'https://provider.example/private.png'}}];let opened;
    fetch=async()=>{throw Error('cross-origin fetch must not run');};
    window.open=(url)=>{opened=url;};await exportCover('image','png');
    assert.equal(opened,'https://provider.example/private.png');
  `);
  await test('private lazy cover export fetches on demand and produces canvas output',`
    S.workspace.images=[{id:'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',data:{url:'/api/media/images/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa?project_id=bbbb'}}];
    let fetched,drawn=false,downloaded=false;
    fetch=async url=>{fetched=url;return {ok:true,blob:async()=>({})};};
    FileReader=class {readAsDataURL(){this.result='data:image/png;base64,AAAA';this.onload();}};
    Image=class {async decode(){}};document.fonts={ready:Promise.resolve()};
    URL.createObjectURL=()=> 'blob:export';URL.revokeObjectURL=()=>{};
    document.createElement=tag=>tag==='canvas'?{getContext:()=>({fillRect(){},drawImage(){drawn=true;}}),toBlob:fn=>fn({})}:{click(){downloaded=true;}};
    await exportCover('aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','png');
    assert.equal(fetched,'/api/media/images/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa?project_id=bbbb');assert.equal(drawn,true);assert.equal(downloaded,true);
  `);
  await test('background search polling preserves foreground generation watcher and busy state',`
    const timers=[];setTimeout=fn=>timers.push(fn);
    S.busy=true;const foreground=['generation'];S.watching=foreground;
    api=async()=>[{id:'search',state:'SUCCEEDED',result:'{}'}];refresh=async()=>{};
    let completed=false;const pending=poll(['search'],async()=>{completed=true;},true);
    assert.equal(S.watching,foreground);await timers.shift()();await pending;
    assert.equal(completed,true);assert.equal(S.watching,foreground);assert.equal(S.busy,true);
  `);
  await test('older task responses are ignored after list replacement',`
    let finish;S.tasks=[{id:'old',created_at:'2026'}];api=()=>new Promise(resolve=>finish=resolve);
    const pending=actions['older-tasks']();S.tasks=[{id:'fresh'}];finish([{id:'stale'}]);await pending;
    assert.equal(S.tasks.length,1);assert.equal(S.tasks[0].id,'fresh');
  `);
  await testAdmin('older audit responses are ignored after list replacement',`
    let finish;api=()=>new Promise(resolve=>finish=resolve);
    S.admin={audit:[{id:'old',created_at:'2026'}]};const audit=actions['older-audit']();
    S.admin={audit:[{id:'fresh'}]};finish([{id:'stale'}]);await audit;
    assert.equal(S.admin.audit.length,1);assert.equal(S.admin.audit[0].id,'fresh');
  `);
  await test('live account controls exclude demo identities',`
    let markup='';modal=(title,html)=>{markup=html;};
    S.boot.user={id:'user',email:'real@example.com',live_access:false,demo_account:false};S.mail=true;
    actions.account();assert.equal(markup.includes('verify-access-form'),true);
    assert.equal(markup.includes('清零'),true);
    S.boot.user.demo_account=true;actions.account();assert.equal(markup.includes('verify-access-form'),false);
    assert.equal(markup.includes('演示身份不能开通'),true);
  `);
  await testAdmin('admin account activation defaults to clearing old balance',`
    let markup='';modal=(title,html)=>{markup=html;};
    S.admin={users:[{id:'target',email:'target@example.com',balance:100,live_access:0,demo_account:0}]};
    actions['activate-access']({dataset:{id:'target'}});
    assert.equal(markup.includes('preserve-live-balance'),true);
    assert.equal(markup.includes('type="checkbox" checked'),false);
    let sent;
    api=async(path,options)=>{
      if(path==='/api/admin/access'){sent=JSON.parse(options.body);return {ok:true};}
      if(path==='/api/admin')return S.admin;
      if(path==='/api/tasks')return [];
      if(path.startsWith('/api/workspace'))return page();
      return S.boot;
    };
    document.querySelector=()=>({checked:false,innerHTML:''});close=()=>{};
    await document.handlers.submit[0]({preventDefault(){},target:{id:'admin-access-form',querySelector:()=>({disabled:false})}});
    assert.equal(sent.user_id,'target');assert.equal(sent.preserve_balance,false);
  `);
  await test('mailbox ownership activation uses verify purpose and authenticated code endpoint',`
    S.boot.user={id:'user',email:'real@example.com',live_access:false};let calls=[];
    api=async(path,options)=>{
      if(options)calls.push({path,body:JSON.parse(options.body)});
      if(path==='/api/tasks')return [];
      if(path.startsWith('/api/workspace'))return page();
      return S.boot;
    };
    await actions['send-access-code']({disabled:false});
    assert.equal(calls[0].path,'/api/auth/code');assert.equal(calls[0].body.purpose,'verify');assert.equal(calls[0].body.email,'real@example.com');
    document.querySelector=()=>({value:'123456'});close=()=>{};
    await document.handlers.submit[0]({preventDefault(){},target:{id:'verify-access-form',querySelector:()=>({disabled:false})}});
    assert.equal(calls[1].path,'/api/auth/verify');assert.equal(calls[1].body.code,'123456');
  `);
  await test('production board renders full-project stats with today output and direction mix',`
    S.workspace={stats:{today:7,total:9,published:2,directions:{xhs:{'测评':4,'钓鱼帖':2},douyin:{'建立信任':6}},results:{recorded:2,views:300,leads:5,orders:1}},sources:[],briefs:[],assets:[],creations:[],images:[]};
    const card=productionBoard([
      {id:'1',created_at:new Date().toISOString(),data:{demo:true,direction:'测评'},tracking:{status:'draft'},results:{}},
      {id:'2',created_at:'2026-01-01T00:00:00+00:00',data:{},tracking:{status:'published',published_at:new Date().toISOString()},results:{}}
    ]);
    assert.ok(card.includes('今日产出'));
    assert.ok(card.includes('<strong>7'));
    assert.ok(card.includes('小红书图文 测评 4 · 钓鱼帖 2'));
    assert.ok(card.includes('抖音脚本 建立信任 6'));
    assert.ok(card.includes('提醒：不要整批只做一种岗位'));
    assert.ok(card.includes('<strong>2<small> / 9'));
    assert.ok(card.includes('<strong>300</strong>'));
    assert.ok(card.includes('不受列表分页影响'));
    // 旧响应没有 stats 时回退到已加载稿件口径，不抛错
    S.workspace={sources:[],briefs:[],assets:[],creations:[],images:[]};
    const fallback=productionBoard([{id:'3',created_at:new Date().toISOString(),data:{demo:false,direction:'测评'},tracking:{status:'draft'},results:{}}]);
    assert.ok(fallback.includes('今日产出'));
    assert.ok(fallback.includes('<strong>1'));
  `);
  await test('submitWithIntake asks once, merges answer and never loops',`
    S.intakeSkipped={};let calls=[];
    const submit=async d=>{calls.push(d);
      if(!d.answer&&!d.skip_question)return {ask:{id:'leads_missing',question:'q'}};
      if(d.answer)return {ask:{id:'price_conflict',question:'q2'}};  // 回答后仍命中，应自动跳过而不是再问
      return {task_ids:['t']};};
    modal=(t,h)=>{};close=()=>{};
    const pending=submitWithIntake({temporary:'x'},submit);
    await Promise.resolve();await Promise.resolve();await Promise.resolve();
    assert.ok(S.intakeResolve);
    document.querySelector=()=>({value:'私信我'});
    await actions['intake-answer']();
    const r=await pending;
    assert.equal(r.task_ids[0],'t');
    assert.equal(calls.length,3);
    assert.equal(calls[1].answer,'私信我');
    assert.equal(calls[2].skip_question,true);
  `);
  await test('skipping the question remembers dismissal per workspace',`
    S.intakeSkipped={};
    const submit=async d=>d.skip_question?{task_ids:['t2']}:{ask:{id:'sales_missing',question:'q'}};
    modal=()=>{};close=()=>{};
    const pending=submitWithIntake({},submit);
    await Promise.resolve();await Promise.resolve();await Promise.resolve();
    await actions['intake-skip']();
    const r=await pending;
    assert.equal(r.task_ids[0],'t2');
    assert.equal(S.intakeSkipped['user:project:sales_missing'],true);
    // 已跳过的问题不再弹窗
    let asked=0;modal=()=>{asked++;};
    const r2=await submitWithIntake({},async d=>d.skip_question?{task_ids:['t3']}:{ask:{id:'sales_missing',question:'q'}});
    assert.equal(r2.task_ids[0],'t3');
    assert.equal(asked,0);
  `);
  await test('optional observation form captures source and persists per project',`
    const fields={'#original-goal':'leads','#original-platform':'xhs','#original-topic':'写真', '#original-keyword':'', '#original-requirements':'', '#original-temporary':'业务资料',
      '#original-question-text':'底片全部给吗？','#original-question-source':'customer_quote', '#original-question-context':'首次拍摄','#original-question-reference':'咨询记录','#original-question-occurred_on':'2026-11-06'};
    document.querySelector=s=>({value:fields[s]});let submitted;
    api=async(path,options)=>{submitted=JSON.parse(options.body);throw Error('stop after capture');};
    await startOriginal();
    assert.equal(submitted.observation.text,'底片全部给吗？');assert.equal(submitted.observation.source,'customer_quote');
    assert.equal(drafts.read(workspaceKey()).observation.context,'首次拍摄');
    assert.equal(drafts.read('user:another'),null);
  `);
  await test('commercial mode survives draft recovery, platform transfers and reference creation',`
    const fields={'#original-goal':'leads','#original-platform':'xhs','#original-topic':'咖啡课','#original-keyword':'',
      '#original-requirements':'一人实拍','#original-temporary':'同一杯加奶前后各尝一口','#original-creative-mode':'commercial_follow'};
    document.querySelector=s=>({value:fields[s]});
    const requests={};
    api=async(path,opts)=>{requests[path]=JSON.parse(opts.body);return {task_ids:[]};};
    poll=async()=>{S.busy=false;};
    assert.ok(originalForm().includes('value="auto" selected'));
    await startOriginal();
    assert.equal(requests['/api/original'].creative_mode,'commercial_follow');
    assert.equal(drafts.read(workspaceKey()).creative_mode,'commercial_follow');
    await actions.transfer({dataset:{to:'overseas'}});
    assert.ok(overseasPage().includes('value="commercial_follow" selected>吸引关注'));
    for(const [key,value] of Object.entries(S.overseasForm)) fields['#overseas-'+key]=value;
    fields['#overseas-creative-mode']='commercial_idea';
    fields['#overseas-requirements']='Instagram 突出画面';
    await startOverseas();
    assert.equal(requests['/api/overseas/create'].creative_mode,'commercial_idea');
    assert.equal(requests['/api/overseas/create'].requirements,'Instagram 突出画面');
    assert.equal(drafts.read(workspaceKey()+':overseas').creative_mode,'commercial_idea');
    globalThis.confirm=()=>true;
    await actions.transfer({dataset:{to:'discover'}});
    assert.ok(originalForm().includes('value="commercial_idea" selected>突出创意'));
    S.workspace=page([{id:'s',platform:'xhs',data:{title:'参考'},analysis:{}}]);
    S.detail='s';
    fields['#create-creative-mode']='commercial_twist';
    fields['#temporary']='同一杯加奶前后各尝一口';
    fields['#requirements']='一人实拍';
    for (const handler of document.handlers.input) handler({target:{id:'create-creative-mode',value:'commercial_twist',closest:()=>null}});
    await openSource('s');
    assert.ok(detail().includes('value="commercial_twist" selected>剧情反转'));
    await startCreate();
    assert.equal(requests['/api/create'].creative_mode,'commercial_twist');
    await startOriginal('orig');
    await startOverseas('abroad');
    await startCreate('s');
    assert.equal(requests['/api/original'].brief_id,'orig');
    assert.equal(requests['/api/overseas/create'].brief_id,'abroad');
    assert.equal(requests['/api/create'].again,true);
    for(const request of Object.values(requests)) assert.equal(request.creative_mode,undefined);
    S.workspace.sources[0].data.demo=true;
    assert.ok(detail().includes('<optgroup label="广告方向预览">'));
    S.boot.mode='demo';
    for(const html of [originalForm(),overseasPage(),detail()]){
      assert.ok(html.includes('广告方向预览') && html.includes('无模型评分'));
      assert.ok(html.includes('广告预览 · 按平台'));
      assert.ok(html.includes('-creative-mode">'));
    }
    fields['#original-creative-mode']='commercial_click';
    await startOriginal();
    assert.equal(requests['/api/original'].creative_mode,'commercial_click');
    assert.equal(drafts.read(workspaceKey()).creative_mode,'commercial_click');
  `);
  await test('ad modes are grouped without replacing business goals and restore the chosen mode on continuation',`
    S.workspace=page([{id:'s',platform:'douyin',data:{title:'参考'},analysis:{}}]);
    S.workspace.briefs=[
      {id:'x',platform:'xhs',data:{topic:'课程',creative_mode:'commercial'}},
      {id:'o',platform:'overseas',data:{topic:'课程',requirements:'YouTube 做反转',creative_mode:'commercial'}},
    ];
    S.detail='s';
    for(const html of [originalForm(),overseasPage(),detail()]){
      assert.ok(html.includes('创作目标') && html.includes('<optgroup label="商业广告">'));
      assert.ok(html.includes('商业广告 · 按平台'));
      for(const mode of ['commercial_idea','commercial_click','commercial_follow','commercial_twist'])
        assert.ok(html.includes('value="'+mode+'"'));
    }
    assert.ok(originalForm().includes('小红书侧重点击，抖音侧重反转'));
    assert.ok(overseasPage().includes('TikTok 首秒留人，Instagram 突出创意，YouTube 侧重反转'));
    S.workspace.creations=[
      {id:'domestic',source_id:'x',data:{goal:'sales',ad_idea:{creative_mode:'commercial_follow',focus:'follow'}}},
      {id:'abroad',source_id:'o',data:{ad_idea:{creative_mode:'commercial',focus:'twist'}}},
      {id:'reference',source_id:'s',data:{ad_idea:{creative_mode:'auto',focus:'click'}}},
      {id:'demo',source_id:'s',data:{demo:true,ad_preview:[{creative_mode:'commercial_click',focus:'click'}]}},
    ];
    const resume=id=>actions['improve-draft']({dataset:{id}});
    await resume('domestic');
    assert.equal(S.original.goal,'sales');
    assert.equal(S.original.creative_mode,'commercial_follow');
    await resume('abroad');
    assert.equal(S.overseasForm.creative_mode,'commercial');
    assert.equal(S.overseasForm.requirements,'YouTube 做反转');
    await resume('reference');
    assert.equal(S.creative_mode,'auto');
    await resume('demo');
    assert.equal(S.creative_mode,'commercial_click');
  `);
  await test('demo ad directions show the retrieved questions and examples separately from templates',`
    S.workspace=page([{id:'s',platform:'xhs'}]);
    const ad_preview=['极简','反转','声音'].map(name=>({name:name+'<x>',questions:['换个视角呢？','换种材质呢？<script>'],example:'包装折痕<img src=x>'}));
    for(const route of ad_preview) Object.assign(route,{focus:'idea',approach:'突出创意。让手冲壶入画<img src=x>'});
    const data={title:'模板',body:'模板正文',tags:[],demo:true,ad_preview};
    const overseas={...data,overseas:{platform:'tiktok',duration:10}};
    for(const d of [data,overseas]) {
      const card=draftCard({id:'c',source_id:'s',data:d});
      assert.ok(card.includes('广告创意方向 · 演示') && card.includes('演示稿仍使用模板') && !card.includes('初稿创意评分'));
      assert.equal(card.split('跨行业灵感').length,4);
      assert.equal(card.split('突出创意').length,2);
      assert.equal(card.split('让手冲壶入画&lt;img').length,2);
      assert.ok(card.includes('3. 声音&lt;x&gt;') && card.includes('换个视角呢？') && card.includes('换种材质呢？&lt;script&gt;'));
      assert.ok(card.includes('包装折痕&lt;img') && !card.includes('<script>') && !card.includes('<img src=x>'));
    }
    assert.equal(CreationTools.publicCopy(data),'模板\\n\\n模板正文');
    assert.ok(!overseasPlanText(overseas).includes('包装折痕'));
    assert.equal(adIdeaDetails({data:{...data,demo:false}}),'');
  `);
  await test('commercial review stays private, escapes text and identifies scores from the original draft',`
    S.workspace=page([{id:'s',platform:'xhs'}]);
    const ad_idea={name:'视觉转折',idea:'一杯喝两次',focus:'follow',anchor:'手冲壶',leap:'牛奶划出两道线',hook:'猜一猜',operators:['错位','倒放'],
      blacklist:['甩杯','空镜','夸张慢镜头'],score:83,judges:[98,99,97],rank:2,penalties:['概念空心 −15'],
      rejections:[{idea:'夕阳<img src=x>',reason:'套话<script>'}]};
    const c={id:'c',source_id:'s',revision:1,data:{title:'标题',body:'正文',tags:[],ad_idea}};
    const overseas={...c.data,overseas:{platform:'tiktok',duration:10}};
    for(const card of [draftCard(c),draftCard({...c,data:overseas})]) {
      assert.ok(card.includes('广告创意 · 一杯喝两次') && card.includes('83 / 100') && card.includes('概念空心 −15'));
      assert.ok(card.includes('吸引关注') && card.includes('关注理由'));
      assert.ok(card.includes('评分仅对应初稿') && card.includes('模型模拟评审'));
      assert.ok(card.includes('夕阳&lt;img') && card.includes('套话&lt;script&gt;'));
      assert.ok(!card.includes('<img src=x>') && !card.includes('<script>'));
    }
    assert.equal(CreationTools.publicCopy(c.data),'标题\\n\\n正文');
    for(const [focus,reason] of [['click','点击理由'],['twist','回看理由'],['idea','分享理由'],[undefined,'分享理由']]) {
      const details=adIdeaDetails({data:{ad_idea:{...ad_idea,focus}}});
      assert.ok(details.includes(reason));
    }
    assert.ok(!overseasPlanText(overseas).includes('套话'));
    assert.ok(!draftCard({...c,data:{...c.data,demo:true}}).includes('广告创意'));
  `);
  await test('topic provenance escapes user content and never enters public copy',`
    S.workspace.assets=[];
    const data={title:'标题',body:'正文',tags:[],topic_plan:{problem:'<script>bad</script>',relevance:'人群',answer:'回答',takeaway:'收获',approach:'答疑'},topic_basis:{status:'sourced',sources:[{source_label:'客户原话',quote:'<img src=x>',reference:'javascript:alert(1)'}],answer_sources:[]}};
    const html=topicBasis(data);
    assert.equal(html.includes('<script>'),false);assert.equal(html.includes('<img src=x>'),false);
    assert.equal(html.includes('href="javascript:'),false);assert.equal(html.includes('来源证明记录存在'),true);
    assert.equal(CreationTools.publicCopy(data),'标题\\n\\n正文');
    assert.equal(topicBasis({...data,topic_basis:{...data.topic_basis,status:'hypothesis'}}).includes('待验证'),true);
    assert.equal(topicBasis({...data,topic_basis:{...data.topic_basis,status:'clue'}}).includes('市场线索'),true);
    assert.equal(topicBasis({...data,topic_basis:{...data.topic_basis,review_required:true}}).includes('稿件已修改'),true);
  `);
  await test('draft cards expose existing publish and result workflows',`
    S.workspace={sources:[{id:'s',platform:'xhs'}],assets:[],images:[]};
    const html=draftCard({id:'c',source_id:'s',created_at:'2026-11-07',data:{title:'标题',body:'正文',tags:[]}});
    assert.equal(html.includes('data-action="publish"'),true);
    assert.equal(html.includes('data-action="record-results"'),true);
    assert.equal(html.includes('发布与反馈'),true);
  `);
  await test('question library discards late responses after switching projects',`
    let finish,shown=false;api=()=>new Promise(resolve=>finish=resolve);modal=()=>{shown=true;};
    const pending=questionLibrary();S.project='different';finish({items:[{text:'private'}],feedback:[]});await pending;
    assert.equal(shown,false);assert.equal(S.questionLibrary,undefined);
  `);
  await test('reference creation submits observation separately from business facts',`
    S.detail='source';S.selectedAssets=[];
    const fields={'#requirements':'语气自然','#temporary':'业务事实','#create-question-text':'真实问题','#create-question-source':'field_observation'};
    document.querySelector=s=>({value:fields[s]});let submitted;
    api=async(path,options)=>{submitted=JSON.parse(options.body);throw Error('stop after capture');};
    await startCreate();assert.equal(submitted.observation.source,'field_observation');
    assert.equal(submitted.temporary,'业务事实');
  `);
  await test('accepted creation clears submitted observation without clearing business draft',`
    const fields={'#original-goal':'leads','#original-platform':'xhs','#original-topic':'写真', '#original-keyword':'', '#original-requirements':'', '#original-temporary':'真实资料', '#original-question-text':'底片给吗？','#original-question-source':'customer_quote'};
    document.querySelector=s=>({value:fields[s]});api=async()=>({task_ids:['task'],brief_id:'brief'});poll=async()=>{};
    await startOriginal();assert.equal(S.original.temporary,'真实资料');
    assert.equal(JSON.stringify(S.original.observation),'{}');
    assert.equal(JSON.stringify(drafts.read(workspaceKey()).observation),'{}');
  `);
  await test('overseas shares optional evidence and published feedback without changing creative format',`
    S.overseasForm={...overseasDefaults(),topic:'charger',observation:{text:'Too many cables',source:'field_observation'}};
    S.workspace={assets:[],images:[],sources:[]};
    const html=overseasPage();assert.equal(html.includes('overseas-question-text'),true);
    assert.equal(html.includes('Too many cables'),true);
    const card=overseasCard({id:'c',data:{title:'Story',body:'Copy',tags:[],overseas:{platform:'tiktok'}}});
    assert.equal(card.includes('data-action="publish"'),true);
    assert.equal(card.includes('data-action="record-results"'),true);
  `);
  await test('closing the question dialog settles as skip',`
    S.intakeSkipped={};
    const submit=async d=>d.skip_question?{task_ids:['t']}:{ask:{id:'leads_missing',question:'q'}};
    modal=()=>{};close=()=>{};
    const pending=submitWithIntake({},submit);
    await Promise.resolve();await Promise.resolve();await Promise.resolve();
    actions.close();
    const r=await pending;
    assert.equal(r.task_ids[0],'t');
    assert.equal(S.intakeSkipped['user:project:leads_missing'],true);
  `);
  await test('batch view never mixes generations or changes a pick by previewing',`
    S.workspace=page([{id:"reference",platform:"xhs",data:{title:"示例"}}]);
    const item=(id,task_id)=>({id,source_id:"reference",task_id,created_at:"2026-01-01",revision:0,data:{title:id,body:"正文",angle:id}});
    const first=item("first","a"),picked=item("picked","a"),other=item("unrelated","b");
    picked.picked_at="2026-01-01";
    S.workspace.creations=[first,picked,other];
    S.page="draft";S.focusCreation=first.id;
    const html=focusPage();
    assert.ok(html.includes("核对并编辑") && html.includes("picked") && !html.includes("unrelated"));
    assert.ok(html.indexOf("核对并编辑")<html.indexOf("正文与话题"));
    assert.equal(preferred([first,picked]).id,"picked");
    assert.equal(projectRows().length,2);
    const change={value:"99 元",suggestion:"69 元",sentence:"价格为99 元"};
    assert.equal(canFix(change,"价格为99 元"),true);
    assert.equal(canFix(change,"价格为99 元，另一个99 元"),false);
    assert.equal(canFix(change,"价格为199 元"),false);
  `);
  await test('ranked batches show the local three together and keep the final choice explicit on all five platforms',`
    for (const platform of ["xhs","douyin","tiktok","instagram","youtube"]) {
      const domestic=["xhs","douyin"].includes(platform);
      S.workspace=page([{id:"s",platform,data:{title:"简报"}}]);
      const draft=n=>({id:"稿件"+n,source_id:"s",task_id:"batch",revision:0,created_at:"2026-01-01",ready_at:n===3?"today":null,
        platform_review:{source:"rules",rank:n,reason:"依据"+n+" <script>"},
        data:{title:"稿件"+n,body:"正文"+n,angle:"同角度",quality:{blockers:[],issues:[]},
          ...(domestic?{}:{overseas:{platform,duration:12},target_platform:platform,first_second:"镜头"+n,shots:[]})}});
      const [a,b,c,d,e]=[1,2,3,4,5].map(draft);
      e.task_id="another";
      const group=domestic?[d,c,b,a]:[c,b,a];
      S.workspace.creations=[e,...group];
      S.page="draft"; S.focusCreation=a.id;
      await showBatch("batch","s");
      assert.equal(S.focusCreation,a.id);
      const panel=()=>focusPage().split('class="wb-reading')[0];
      const titles=()=>Array.from(panel().matchAll(/<h3>(.*?)<\\/h3>/g),m=>m[1]).join(",");
      assert.equal(titles(),"稿件1,稿件2,稿件3");
      assert.ok(panel().includes("本批前三") && panel().includes("依据3") && panel().includes("查看原稿 · 稿件3"));
      assert.doesNotMatch(panel(),/已选用|本批首推|稿件5|<script>/);
      assert.equal((panel().match(/data-action="pick"/g)||[]).length,3);
      assert.equal(panel().includes("其余 1 篇"),domestic);
      S.page="creations";
      const lib=creationSelection(group);
      assert.ok(lib.indexOf("稿件1")<lib.indexOf("稿件2") && lib.indexOf("稿件2")<lib.indexOf("稿件3"));
      assert.ok(lib.includes("查看本批"));
      S.page="draft";
      let writes=0;
      changeDesk=async args=>{
        assert.equal(args.action,"pick");assert.equal(args.revision,0);
        for(const row of group) row.picked_at=args.id===row.id?"today":null;
        writes++;
      };
      await actions["read-choice"]({dataset:{id:b.id}});
      assert.equal(S.focusCreation,b.id);assert.equal(writes,0);
      const picked=domestic?d:c;
      await actions.pick({dataset:{id:picked.id}});
      assert.equal(S.focusCreation,picked.id);
      assert.equal(titles(),"稿件1,稿件2,稿件3");
      assert.ok(panel().includes("已选用"));
      assert.equal(projectRows().find(r=>r.work.task_id==="batch").work.id,picked.id);
      await actions["read-choice"]({dataset:{id:a.id}});
      assert.equal(preferred(group).id,picked.id);
      await showBatch("batch","s");
      assert.equal(S.focusCreation,picked.id);assert.equal(writes,1);
      await actions.pick({dataset:{id:b.id}});
      assert.equal(preferred(group).id,b.id);assert.equal(writes,2);
      assert.equal(titles(),"稿件1,稿件2,稿件3");
      assert.ok(!CreationTools.publicCopy(b.data).includes("依据"));
      a.revision=1; b.data.quality.blockers=["冲突"];
      assert.equal(titles(),"稿件3");
      assert.doesNotMatch(panel(),/本批前三|依据1|依据2/);
    }
  `);
  await test('a batch crossing a page boundary opens the stored first draft only after all candidates arrive',`
    S.workspace=page([{id:"s",platform:"xhs",data:{title:"简报"}}],"more");
    const group=[3,2,1].map(rank=>({id:"row"+rank,task_id:"batch",source_id:"s",revision:0,
      platform_review:{source:"rules",rank,reason:"原因"},data:{title:"稿件"+rank,body:"正文"}}));
    S.workspace.creations=[group[0]];
    let count=0;
    api=async path=>{
      if(path.startsWith("/api/batches/")){count++;return group;}
      if(path.includes("/images?"))return [];
      throw Error(path);
    };
    await showBatch("batch","s");
    assert.equal(S.focusCreation,"row1");
    assert.equal(count,1);
    assert.ok(focusPage().includes("本批前三"));
  `);
  await test('automatic picks are batch-local, survive shuffled order, and respect manual choices',`
    S.workspace={creations:[],sources:[{id:"s",platform:"xhs"}],assets:[],images:[],briefs:[]};
    const draft=(title,tid,rank)=>({id:title,source_id:"s",task_id:tid,platform_review:{rank,source:"rules",
      focus:"click",goal:"reach",reason:"开场有证据 <script>bad()</script>"},
      data:{title,body:"正文",angle:title,quality:{issues:[],blockers:[]}}});
    const [a,b,c,d]=[draft("甲二","one",2),draft("甲一","one",1),draft("乙二","two",2),draft("乙一","two",1)];
    S.workspace.creations=[a,b,c,d];
    const html=creationSelection(S.workspace.creations);
    assert.ok(html.indexOf("甲一")<html.indexOf("甲二") && html.indexOf("乙一")<html.indexOf("乙二"));
    assert.ok(html.includes("本地第 1 名") && html.includes("开场有证据") && !html.includes("<script>"));
    assert.equal(preferred([a,b]).id,"甲一");
    let markup="";
    modal=(_title,html)=>{markup=html;};document.querySelector=()=>({classList:{add(){}}});
    compareDrafts(b,true);
    assert.ok(markup.includes("甲一") && markup.includes("甲二") && !markup.includes("本批首推"));
    a.data.overseas=b.data.overseas={platform:"youtube",duration:12};
    assert.equal(preferred([a,b]).id,"甲一");
    a.picked_at="now";
    assert.equal(preferred([b,a]).id,"甲二");
    assert.equal(CreationTools.publicCopy(a.data).includes("开场有证据"),false);
  `);
  await test('result list restores the domestic shortlist and preserves every card',`
    S.workspace={sources:[{id:"s",platform:"xhs"}],assets:[],images:[],briefs:[]};
    const draft=(id,angle,status)=>({id,source_id:"s",task_id:"batch",data:{title:id,body:"真实正文",angle,quality:{status,issues:status==="needs_input"?["请核对价格"]:[]},shooting_list:["手机"],image_suggestions:["实物图"],comment_layout:{knowledge:["回复顾客"]}}});
    const items=[draft("未核对稿","展示","needs_input"),draft("优先稿","对比","checked"),draft("另一种说法","解答","checked"),draft("同切角稿","对比","checked")];
    const html=creationSelection(items);
    assert.match(html,/draft-featured/);assert.ok(html.indexOf("<h3>优先稿")<html.indexOf("<h3>未核对稿"));
    assert.equal((html.match(/<article /g)||[]).length,4);
    assert.match(html,/备选稿/);assert.match(html,/拍摄清单/);assert.match(html,/可用的评论回复/);
    assert.match(html,/发布前需核对/);assert.match(html,/复制待核对稿/);assert.match(html,/确认可发布/);
    items[0].ready_at="2026-01-01";assert.ok(creationSelection(items).includes("这版稿件已由你确认可发布"));
    const calls=[];api=async(path,opt)=>{if(!opt)return {...items[0]};calls.push([path,JSON.parse(opt.body)]);return {};};refresh=async()=>{};
    items[0].source_digest="reviewed-source-version";
    S.workspace.creations=items;await actions["confirm-ready"]({dataset:{id:items[0].id}});
    assert.equal(calls[0][0],"/api/creations/未核对稿/ready");assert.equal(calls[0][1].revision,0);
    assert.equal(calls[0][1].source_digest,items[0].source_digest);
    const newer={...items[0],source_digest:"changed-price"};
    api=async(path,opt)=>{assert.equal(opt,undefined);return newer;};
    await actions["confirm-ready"]({dataset:{id:items[0].id}});
    assert.equal(items[0].source_digest,"changed-price");
  `);
  await test('board shows an explicit zero only for a measured metric and uses matched views',`
    S.workspace={sources:[],briefs:[],assets:[{kind:"账号",id:"acc",name:"总店"}],images:[],stats:{
      results:{recorded:1,views:0,leads:0,orders:0},metric_counts:{views:1,leads:0,orders:0},account_published:{acc:25},
      delivery:{formal:4,published:1,confirmed_batches:2,first_ready_seconds:120},
      goal_windows:[{platform:"instagram",goal:"leads",window:"7d",total:8,posts:3,paired_posts:2,paired_views:400,paired_actions:2}]
    }};
    const html=productionBoard([{data:{},tracking:{status:"draft"}}]);
    assert.ok(html.includes("浏览次数</p><strong>0</strong>"));assert.ok(html.includes("订单数</p><strong>—</strong>"));
    assert.ok(html.includes("25%"));assert.ok(html.includes("2 分钟"));assert.ok(html.includes("5.0 咨询/千次浏览（2 篇）"));
    assert.ok(html.includes("已发 25"));
  `);
  await test('mature release cohorts and comparable accounts display their denominators',`
    const c={batches:4,published_batches:1,confirmed_batches:2,confirmed_drafts:3,
      seven_day_posts:2,seven_day_filled:0,manual_revisions:2,timed_revisions:1,median_edit_minutes:0,
      unknown_batches:1,model:{calls:2,retries:1,input_tokens:25,output_tokens:10,
      usage_calls:1,metered_tasks:3,tasks:4,per_confirmed_microusd:null}};
    const html=cohortOverview(c);
    assert(cohortOverview({...c,first_batches:3,first_published_in_week:1}).includes("33%（1/3）"));
    assert.ok(html.includes("25%（1/4）") && html.includes("0%（0/2）") && html.includes("0 分钟"));
    assert.ok(html.includes("估算模型费</p><strong>—"));
    const group={account_id:"account",account_name:"分店<一>",platform:"xhs",goal:"sales",window:"7d",
      traffic_type:"paid",posts:2,total:2,paired_views:90,paired_actions:2,paired_posts:1};
    const table=goalWindowTable([group],true);
    assert.ok(table.includes("2 次订单 ÷ 90 次浏览 × 1000"));
    assert.ok(goalWindowTable([{...group,paired_actions:0}]).includes("0.0 订单/千次浏览"));
    assert.ok(!goalWindowTable([{...group,paired_views:0}]).includes("÷ 0"));
    assert.ok(table.includes("分店&lt;一&gt;") && table.includes("含付费流量"));
  `);
  await test('effects filters agree with loaded rows, including zero metrics and the first hour',`
    const items=Array.from({length:16},(_,i)=>({id:String(i),created_at:new Date().toISOString(),
      data:{title:"门店 "+i,goal:"leads",comment_layout:{}},tracking:{status:"draft"}}));
    S.workspace={...page([], "cursor"),creations:items}; S.page="effects";
    const check=(stage,label,n)=>{
      S.stage=stage;
      const html=effectsPage();
      assert.equal((html.match(/class="wb-row"/g)||[]).length,n);
      assert.ok(html.includes(label+" "+n+"</button>"));
    };
    check("all","全部",16);check("published","已发布",0);
    items[0].data.quality={blockers:["价格有冲突"]};
    assert.match(pipeline(items[0]),/data-action="edit-draft"[^>]+data-checks="1"/);
    items[0].tracking={status:"published",published_at:new Date().toISOString()};
    items[0].results={recorded_at:"test",note:"客户追问",views:0};
    assert.equal(workStatus(items[0]),"待回填");
    check("pending-results","待回填",1);
    items[0].results.windows={"7d":{leads:0}};
    assert.equal(workStatus(items[0]),"已回填");
    check("pending-results","待回填",0);
    assert.match(resultSummary(items[0]),/7 天 · 有效咨询 0/);
    check("all","全部",16);check("draft","待发布",15);check("firsthour","第一小时进行中",1);
    check("published","已发布",1);
    for (const item of items) item.tracking=items[0].tracking;
    check("draft","待发布",0);check("published","已发布",16);
  `);
  await test('feedback picker uses the selected window, matched goal and comparable traffic only',`
    S.workspace={...page(),assets:[{id:"a",kind:"账号",name:"总店"}],feedback_accounts:{windows:[
      {account_id:"a",platform:"xhs",goal:"leads",period:"7d",groups:[
        {platform:"xhs",traffic_type:"organic",posts:2,used:2,total:0},
        {platform:"xhs",traffic_type:"paid",posts:1,used:0,total:null}]}
    ]}};
    const html=feedbackAccountPicker("original","a","xhs","leads");
    assert.ok(html.includes("7 天 · 有效咨询") && html.includes("可引用 2/3 篇"));
    assert.ok(html.includes("自然流量 2/2 篇，合计 0") && html.includes("含付费流量 0/1 篇"));
    assert.match(feedbackCount("a","xhs","leads","24h"),/24 小时.*本次不引用/);
    assert.match(feedbackCount("a","xhs","sales","7d"),/订单.*本次不引用/);
  `);
  await test('results editor preserves unknowns, prevents accidental loss and saves the selected window',`
    const pub="2020-01-01T12:00:00Z";const draft={id:"c",tracking:{status:"published",published_at:pub},
      results:{views:100,note:"记录",recorded_at:"v1",windows:{"24h":{views:30,leads:0}}}};
    S.workspace={creations:[draft]};let form, payload;modal=(title,html)=>{form=html;};close=()=>{};refresh=async()=>{};
    actions["record-results"]({dataset:{id:"c"}});assert.match(form,/统计截至/);
    const inputs={};for (const [k,v] of Object.entries({views:"100",leads:"",orders:"",spend:"",note:"记录"}))inputs["#result-"+k]={value:v};
    document.querySelector=id=>inputs[id];const select={id:"result-window",value:"24h",dataset:{}};
    const change=()=>document.handlers.change[0]({target:select});
    await change();assert.equal(inputs["#result-leads"].value,0);assert.equal(inputs["#result-orders"].value,"");
    for (const inp of Object.values(inputs))inp.value=String(inp.value);
    inputs["#result-views"].value="31";select.value="7d";await change();assert.equal(select.value,"24h");
    api=async(path,opt)=>{payload=JSON.parse(opt.body);return {};};
    await document.handlers.submit[0]({preventDefault(){},target:{id:"results-form",querySelector:()=>({disabled:false})}});
    assert.equal(payload.window,"24h");assert.equal(payload.results.leads,0);assert.equal(payload.results.views,31);
    assert.equal("orders" in payload.results,false);assert.equal(payload.expected_updated_at,"v1");assert.equal(payload.expected_published_at,pub);
  `);
  await test('daily and archived players carry the displayed reference to a free, recoverable project draft',`
    let dialog, closed=false, posted;
    modal=(title,html)=>{dialog=html;}; close=()=>{closed=true;};
    S.workspace=page(); S.overseasForm={...overseasDefaults(),topic:'柜台活动',goal:'sales',assets:['photo']};
    for (const edition of ['today','archive']) {
      S.page='overseas-ideas';
      const ref='edition_'+edition, item={id:'same-video',creation_reference_id:ref,title_zh:'柜台翻牌',url:'https://www.youtube.com/shorts/E8rFu6YYzsw'};
      S.overseasLibrary={items:[item]};
      assert.ok(overseasDailyCard(item).includes('用这条拍法创作') && overseasDailyCard(item).includes('data-reference="'+ref+'"'));
      actions['play-overseas-video']({dataset:{id:item.id,reference:ref}});
      assert.ok(dialog.includes('用这条拍法创作') && dialog.includes('data-reference="'+ref+'"'));
      // A subsequent library refresh must not change the reference in an already open player.
      S.overseasLibrary.items=[];
      await actions['use-overseas-idea']({dataset:{reference:ref,title:item.title_zh,workspace:workspaceKey()},closest:()=>true});
      assert.equal(closed,true);assert.equal(S.page,'overseas');
      const saved=drafts.read(workspaceKey()+':overseas');
      assert.equal(saved.reference_id,ref);assert.equal(saved.reference_title,'柜台翻牌');
      assert.equal(saved.goal,'sales');assert.deepEqual(Array.from(saved.assets),['photo']);
      assert.ok(overseasPage().includes('柜台翻牌'));
    }
    assert.ok(overseasDailyCard({id:'old',creation_reference_id:'legacy-ref',title:'往期短片'}).includes('data-reference="legacy-ref"'));
    await actions['use-overseas-idea']({dataset:{reference:'wrong',title:'别的项目',workspace:'other:project'}});
    assert.equal(S.overseasForm.reference_id,'edition_archive');
    api=async(path,opts)=>{posted=JSON.parse(opts.body);return {task_ids:[]};};poll=async()=>{};
    await startOverseas();
    assert.equal(posted.reference_id,'edition_archive');assert.equal(posted.reference_title,undefined);
    actions['clear-overseas-reference']();assert.equal(drafts.read(workspaceKey()+':overseas').reference_id,'');
  `);
  await test('editor shows fact conflicts beside source text and escapes both',`
    S.workspace=page();S.workspace.assets=[{id:'a',name:'门店价目表'}];
    const html=editorFactChecks({claim_checks:[{status:'review',value:'99元',sentence:'现价99元<x>',reason:'价格不符',source:{asset_id:'a',quote:'售价199元<y>'}}]});
    assert.ok(html.includes('1 项待核对') && html.includes('99元&lt;x&gt;') && html.includes('售价199元&lt;y&gt;'));
    assert.ok(html.includes('门店价目表') && html.includes('价格不符'));
    assert.equal(editorFactChecks({}), '');
  `);
  await test('candidate with no metrics opens manual analysis with its exact link and no charge',`
    S.workspace=page();S.transcript='上一条字幕';S.entry='keyword';
    let html,visits=[],payments=0;const url='https://www.xiaohongshu.com/explore/test';
    modal=(title,body)=>{html=body;};close=()=>{};navigate=async view=>visits.push(view);
    api=async()=>{payments++;};
    await actions['prepare-reference']({dataset:{url,workspace:'another-project'}});
    assert.equal(S.entry,'keyword');
    showReferenceCandidates([],[{title:'原片<x>',url},{title:'假的',url:'https://example.org/video/x'}]);
    assert.ok(html.includes('待核实') && html.includes('带入单条拆解') && html.includes('原片&lt;x&gt;') && !html.includes('假的'));
    await actions['prepare-reference']({dataset:{url,workspace:workspaceKey()}});
    assert.equal(S.entry,'single');assert.equal(S.entryText,url);assert.equal(S.transcript,'');
    assert.deepEqual(visits,['discover']);assert.equal(payments,0);
  `);
  await test('redteam review renders escaped scores and issues without entering public copy',`
    const review={version:'2.0',scores:{hook:6,emotion:8,meme:5,sharpness:9,fit:8},fatal_issues:['开头偏平<script>'],summary:'已重构<img src=x>',note:'仅作自审',edited_after:true};
    const html=redteamReviewBox(review,true);
    assert.ok(html.includes('红队爆款精修') && html.includes('redteam-score low') && html.includes('6/10') && html.includes('此后有新修改'));
    assert.equal(html.includes('<script>'),false);assert.equal(html.includes('<img src=x>'),false);
    assert.equal(CreationTools.publicCopy({title:'标题',body:'正文',tags:[],redteam_review:review}),'标题\\n\\n正文');
    S.workspace={sources:[{id:'s',platform:'xhs'}],assets:[],images:[],briefs:[]};
    const card=draftCard({id:'c',source_id:'s',created_at:'2026-11-27',data:{title:'标题',body:'正文',tags:[],redteam_review:review}});
    assert.ok(card.includes('红队爆款精修'));
    S.editSession={id:'c',revision:1,readonly:false,dirty:false};
    document.querySelector=()=>({value:''});
    let sent;api=async(path,opts)=>{sent={path,body:JSON.parse(opts.body)};return {task_ids:['t']};};
    poll=async()=>{};
    await actions['redteam-draft']();
    assert.equal(sent.path,'/api/creations/c/rewrite');
    assert.equal(sent.body.mode,'redteam');assert.equal(sent.body.revision,1);assert.equal(sent.body.instruction,'');
  `);
  await test('brand memory renders escaped inside metadata, aids batch picking, and never leaks into public copy',`
    const bm={claim:'同一杯加奶前后试喝<script>',visual_anchor:'桌面无出镜近景<img src=x>',shoot_mode:'手机固定机位',gap:'缺口<b>'};
    const draft={id:'c1',source_id:'s',task_id:'t1',created_at:'2026-12-24',data:{title:'咖啡课怎么试',cover_text:'喝不懂黑咖？',body:'正文内容',tags:['咖啡'],direction:'测评',role:'建立信任',angle:'标准对比',brand_memory:bm,image_suggestions:['桌面近景实拍']}};
    const alt={id:'c2',source_id:'s',task_id:'t1',created_at:'2026-12-24',data:{title:'周末值不值得去',cover_text:'一杯分两次喝？',body:'另一篇正文',tags:[],direction:'钓鱼帖',role:'提问截流',angle:'提问截流',brand_memory:bm,storyboard:['0-3s：桌面近景倒奶']}};
    assert.equal(CreationTools.publicCopy(draft.data),'咖啡课怎么试\\n\\n正文内容\\n\\n#咖啡');
    S.workspace={sources:[{id:'s',platform:'xhs'}],assets:[],images:[],briefs:[],creations:[draft,alt],workbench:{movies:[],reviews:[],members:[]}};
    const card=draftCard(draft);
    assert.ok(card.includes('品牌主张') && card.includes('共用识别画面') && card.includes('同一杯加奶前后试喝&lt;script&gt;'));
    assert.equal(card.includes('<script>'),false);assert.equal(card.includes('<img src=x>'),false);
    const aside=alternatives([draft,alt],draft);
    assert.ok(aside.includes('钓鱼帖 · 提问截流') && aside.includes('一杯分两次喝？') && aside.includes('0-3s：桌面近景倒奶'));
  `);
  await test('scope is preserved, previews are inert until confirmed and stale proposals cannot open',`
    const original={id:"c",revision:3,data:{title:"旧标题",body:"原文"}};
    const task={id:"t",result:JSON.stringify({revision:3,preview:{title:"<新标题>"}})};
    let proposals=0, requests=0, html="";
    modal=(name,markup)=>{proposals++;html=markup;};
    document.querySelector=s=>s==="#rewrite-field"?{value:"title"}:s==="#rewrite-instruction"?{value:"更直接"}:
       s===".dialog"?{classList:{add(){}}}:null;
    S.editSession={id:"c",revision:3,dirty:true,sourceDigest:"seen"};
    api=async(url,opts)=>{
      const payload=JSON.parse(opts.body);
      requests++;assert.equal(url,"/api/creations/c/rewrite");
      assert.equal(payload.field,"title");assert.equal(payload.revision,3);assert.equal(payload.preview,true);
      assert.equal(payload.source_digest,"seen");
      return {task_ids:["t"]};
    };
    poll=async(ids,done)=>done([task]); ensureCreationContext=async()=>original;
    await requestRewrite(false);assert.equal(requests,0);
    S.editSession.dirty=false;
    await requestRewrite(true);assert.equal(requests,0);
    await Promise.all([requestRewrite(false),requestRewrite(false)]);
    assert.equal(requests,1);assert.equal(proposals,1);
    assert(html.includes("&lt;新标题&gt;") && html.includes("旧标题") && html.includes("应用为新版本"));
    assert(!html.includes("原文"));assert.equal(original.data.title,"旧标题");
    showRewritePreview(task,{...original,revision:4});
    showRewritePreview(task,{...original,tracking:{status:"published"}});
    assert.equal(proposals,1);
  `);
  await test('each unresolved claim presents the source once, with an exact jump back to the body',`
    S.workspace=page();
    const check={sentence:"两人共128元",reason:"计价人数不符",status:"review",source:{asset_id:"temporary",quote:"每人128元"}};
    const text="本场两人共128元。";
    S.editSession={key:workspaceKey(),body:text,checks:[check]};
    const html=editorFactChecks({claim_checks:[check],blockers:["「两人共128元」计价人数不符","缺少评价"]});
    assert.equal(html.split("计价人数不符").length,2);
    assert(html.includes("每人128元") && html.includes("定位原句") && html.includes("缺少评价"));
    let range="";
    document.querySelector=()=>({value:text,focus(){},scrollIntoView(){},setSelectionRange:(a,b)=>range=text.slice(a,b)});
    actions["locate-claim"]({dataset:{index:"0"}});assert.equal(range,check.sentence);
  `);
  console.log('Frontend review regressions passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
