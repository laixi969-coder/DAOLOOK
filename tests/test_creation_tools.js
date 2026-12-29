const assert = require('node:assert/strict');
const tools = require('../web/creation-tools.js');
const workspace = {images:[{creation_id:'photo'}], assets:[{id:'product',kind:'图片'}]};
const make = (id, quality, angle, extra={}) => ({id, task_id:'latest', tracking:{status:'draft'}, data:{title:id,body:'正文',quality,angle,...extra}});
const checked = {status:'checked',issues:[]};
const items = [
  make('missing',{status:'needs_input',issues:['缺少事实']},'角度A'),
  make('ready',checked,'角度B'),
  make('photo',checked,'角度C'),
  make('repeat',checked,'角度C'),
  {...make('old',checked,'角度D'),task_id:'old'},
  {...make('published',checked,'角度E'),tracking:{status:'published'}},
];
const picked = tools.shortlist(items,workspace);
assert.equal(picked.main.id,'photo');
assert.equal(picked.alternatives.length,2);
assert.equal(picked.alternatives.some(c=>c.id==='repeat'),false);
assert.equal(picked.alternatives.some(c=>c.id==='old'),false);
assert.equal(new Set([picked.main,...picked.alternatives,...picked.rest].map(c=>c.id)).size,items.length);
assert.equal(picked.reasons.includes('已保存封面，可在下方下载'),true);
assert.equal(tools.shortlist([items.at(-1)],workspace),null);
assert.equal(tools.shortlist([],workspace),null);
assert.equal(tools.shortlist([make("待补",{blockers:["需要核实"]},"待补")],workspace),null);
assert.equal(tools.shortlist([make('legacy',undefined,'')],workspace).main.id,'legacy');
const onlyOneAngle = tools.shortlist([make('a',checked,'同一角度'),make('b',checked,'同一角度')],workspace);
assert.equal(onlyOneAngle.alternatives.length,0);
assert.equal(onlyOneAngle.rest.length,1);
const question = {problem:"第一次来要带壶吗？",answer:"店里备好器具。"};
const newCustomer = make("新手",checked,"第一次来",{topic_plan:question});
const rephrased = make("另一种语气",checked,"省钱",{topic_plan:{...question,problem:"第一次来要带壶吗！"},image_suggestions:["拍一张桌面照片"]});
const budget = make("预算",checked,"两人总价",{topic_plan:{problem:"两个人来怎么算？",answer:"按每人价格计算。"}});
const travel = make("到店",checked,"到店前确认",{topic_plan:{problem:"坐得下吗？",answer:"先问余位。"}});
assert.deepEqual(new Set(tools.contrasts(newCustomer,[rephrased,budget,travel])),new Set([budget,travel]));
assert.equal(tools.contrasts(newCustomer,[rephrased]).length,0);
const ad = (entry, key) => ({...entry, data:{...entry.data, ad_idea:{key}}});
const compared = tools.contrasts(ad(newCustomer,"A"), [ad(budget,"A"),ad(travel,"B"),ad(rephrased,"D")]);
assert.deepEqual(new Set(compared.map(c=>c.data.ad_idea.key)),new Set(["B","D"]));
const scored = (key, score) => make(key,checked,key,{ad_idea:{key,score}});
const ads = [scored("A",84),scored("B",90),scored("C",89)];
const [lead, second] = ads.slice(0,2).map((c,i)=>({...c,platform_review:{rank:i+1,reason:"成稿依据"}}));
assert.equal(tools.shortlist([second,lead],workspace).main.id,"A");
assert.equal(tools.shortlist([{...lead,revision:1},second],workspace).main.id,"B");
assert.equal(tools.shortlist([lead,{...second,picked_at:"today"}],workspace).main.id,"B");
assert.equal(tools.shortlist([{...lead,data:{...lead.data,quality:{blockers:["冲突"]}}},second],workspace).main.id,"B");
assert.equal(tools.shortlist(ads,workspace).main.id,"B");
ads[1].data.quality={...checked, blockers:["待核对"]};
assert.equal(tools.shortlist(ads,workspace).main.id,"C");
assert.equal(tools.decision({body:"【演示稿】要带壶吗？\n店里已备好。",cover_text:"要带壶吗？"}).opening,"店里已备好。");
assert.equal(tools.shortlist([make("冲突",{...checked,blockers:["有冲突"]},"有封面"),newCustomer],workspace).main,newCustomer);
assert.equal(tools.publicCopy({title:'标题',body:'正文',tags:['咖啡'],hook:'内部镜头',quality:{note:'内部检查'}}),'标题\n\n正文\n\n#咖啡');
assert.equal(tools.publicCopy({tags:['#冷萃', '冷萃', '＃ 通勤咖啡', '##', 'C#']}),'#冷萃 #通勤咖啡 #C#');
const data = new Map();
const storage = {getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k),key:i=>[...data.keys()][i],get length(){return data.size;}};
let time=100;
const store = tools.createEditStore(storage,()=>time);
const changes = tools.editable({title:'稿件',body:'未保存的修改',tags:['话题'],comment_layout:{atmosphere:['问题'],knowledge:['说明'],pinned:{text:'置顶'}}});
assert.equal(tools.fingerprint(changes),tools.fingerprint(Object.fromEntries(Object.entries(changes).reverse())));
store.save('alice:project-a:draft',3,{...changes,password:'never-store'});
assert.deepEqual(store.read('alice:project-a:draft').changes,changes);
assert.equal(store.read('alice:project-a:draft').revision,3);
assert.equal(store.read('alice:project-b:draft'),null);
assert.equal(store.read('bob:project-a:draft'),null);
assert.equal(JSON.stringify([...data.values()]).includes('never-store'),false);
time += 86400001;
assert.equal(store.read('alice:project-a:draft'),null);
store.save('alice:project-a:draft',0,changes);store.save('bob:project-a:draft',0,changes);
store.clearUser('alice');
assert.equal(store.read('alice:project-a:draft'),null);
assert.notEqual(store.read('bob:project-a:draft'),null);
assert.equal(tools.createEditStore({setItem(){throw Error('full')}}).save('x',0,changes),false);
const {swatches, contrastP10, decodeSvgDataUrl, parseSvgMeta, stripSvgText} = require('../web/cover-palette.js');
const sample = [[248, 245, 233, 255], [248, 245, 233, 255], [250, 246, 234, 255],
  [26, 28, 30, 255], [180, 25, 55, 255], [0, 255, 0, 0]];
assert.deepEqual(swatches(sample.flat()), ['#f9f5e9', '#1a1c1e', '#b41937']);
assert.throws(() => swatches([255,255,255,0]), /全透明/);
const grays = [245, 195, 145, 95, 45].flatMap(v => Array(50).fill([v,v,v,255]).flat());
assert.ok(swatches([...grays, 190,24,30,255]).includes('#be181e'));
// P10 local contrast check (space.py algorithm): dark bg + white text passes; mid-gray + white fails.
const makeRect = (r, g, b, w = 20, h = 20) => Uint8ClampedArray.from(Array(w * h).fill([r, g, b, 255]).flat());
const passStat = contrastP10(makeRect(20, 22, 24), 20, 20, {x: 0, y: 0, w: 20, h: 20}, '#ffffff');
assert.equal(passStat.level, 'pass');
assert.ok(passStat.p10 > 15);
const failStat = contrastP10(makeRect(180, 180, 180), 20, 20, {x: 0, y: 0, w: 20, h: 20}, '#ffffff');
assert.equal(failStat.level, 'fail');
assert.equal(failStat.suggestedInk, '#000000');
// Noisy box: 20% bright spots inside dark box pull P10 down when testing white ink.
const noisy = makeRect(15, 15, 15, 20, 20);
for (let i = 0; i < 80 * 4; i += 4) noisy.set([245, 245, 245, 255], i);
const noisyStat = contrastP10(noisy, 20, 20, {x: 0, y: 0, w: 20, h: 20}, '#ffffff');
assert.equal(noisyStat.level, 'fail');
// UTF-8 base64 SVG decoding, metadata parsing, and text stripping for true background sampling.
const rawSvg = '<svg width="1080" height="1440" data-overlay="1" data-text-box="76,800,928,180" data-text-ink="#f5f1e6"><rect data-bg="1" width="1080" height="1440" fill="#161a17"/><text x="76" y="890">中文标题</text></svg>';
const b64Url = 'data:image/svg+xml;base64,' + Buffer.from(rawSvg, 'utf8').toString('base64');
const decoded = decodeSvgDataUrl(b64Url);
assert.equal(decoded, rawSvg);
assert.deepEqual(parseSvgMeta(decoded), {box: {x: 76, y: 800, w: 928, h: 180}, ink: '#f5f1e6', overlay: true});
assert.equal(stripSvgText(decoded).includes('中文标题'), false);
assert.equal(stripSvgText(decoded).includes('data-bg="1"'), true);
console.log('Creation workflow, reference color sampling and P10 readability checks passed');
