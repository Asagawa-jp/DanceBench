'use strict';
const $=id=>document.getElementById(id), token=document.querySelector('[name=session]').content;
const error=e=>{$('error').textContent=e.message||String(e);$('error').hidden=false};
$('error').onclick=()=>$('error').hidden=true;
window.onunhandledrejection=e=>error(e.reason);
async function post(path,data={}){
 const r=await fetch('/'+path,{method:'POST',headers:{'X-Session':token,'Content-Type':'application/json'},body:JSON.stringify(data)});
 const v=await r.json(); if(!r.ok)throw Error(v.message||'请求失败');return v
}
let phase='ready',selected={},result,video,info,frame=0,area,drag,rev=0,polling=false;
const player=$('player'),layer=$('overlay'),seek=$('timeline');
function btn(parent,label,fn){const el=document.createElement('button');el.textContent=label;el.onclick=fn;parent.append(el);return el}
function tab(review){
 $('make').hidden=review;$('watch').hidden=!review;
 $('create').classList.toggle('selected',!review);$('review').classList.toggle('selected',review);
 if(!review)player.pause();else $('thumb').pause();resize()
}
$('create').onclick=()=>tab(false);$('review').onclick=()=>tab(true);
$('files').onclick=()=>post('files');
async function pick(kind){$('error').hidden=true;let v=await post('pick',{kind});return v.key?v:null}
function role(model,cover){
 selected.model=model.key;selected.cover=cover?.key;
 $('pmx').textContent=model.name;$('poster').hidden=!cover;
 $('model').querySelector('div').hidden=!!cover;
 if(cover)$('poster').src=cover.url;
 else{$('modelTitle').textContent='已选角色模型';$('modelTip').textContent=model.name+' · 点击更换'}
 highlight('model',model.name);
}
function highlight(kind,name){
 if(phase==='ready'&&selected.movie&&selected.model)$('stage').textContent='可以生成';
 for(const el of $('shelf').children)if(el.dataset.kind===kind)el.classList.toggle('used',el.title===name);
}
function background(f){
 const img=$('backdrop');img.hidden=!f;$('unbg').hidden=!f;
 if(f){selected.background=f.key;img.src=f.url}
 else{delete selected.background;img.removeAttribute('src')}
 $('bgname').textContent=f?f.name+' · 居中裁切':'留空为纯白 · PNG、JPG、WebP';
 $('background').querySelector('.pickbg').textContent=f?'更换图片':'＋ 上传背景';
 highlight('background',f?.name)
}
$('background').onclick=async()=>{const f=await pick('background');if(f)background(f)};
$('unbg').onclick=()=>background(null);
function acceptAsset(f){
 if(f.kind==='movie') useMovie(f);else if(f.kind==='background')background(f);else role(f,f.cover);
 $('error').hidden=true;
}
function cardEvents(card,item){
 let start,ghost;
 const dest=$(item.kind);
 const inside=e=>{const r=dest.getBoundingClientRect();return e.clientX>=r.left&&e.clientX<=r.right&&e.clientY>=r.top&&e.clientY<=r.bottom};
 function clear(){
  start=null;if(ghost)ghost.remove();ghost=null;
  dest.classList.remove('target','over');card.classList.remove('moving')
 }
 card.onpointerdown=e=>{
  if(e.button||!e.isPrimary)return;
  start=[e.clientX,e.clientY];card.setPointerCapture(e.pointerId)
 };
 card.onpointermove=e=>{
  if(!start)return;
  if(!ghost&&Math.hypot(e.clientX-start[0],e.clientY-start[1])>6){
   ghost=card.cloneNode(true);ghost.classList.add('ghost');document.body.append(ghost);
   card.classList.add('moving');dest.classList.add('target')
  }
  if(ghost){
   ghost.style.transform='translate('+(e.clientX+14)+'px,'+(e.clientY+12)+'px) rotate(-4deg)';
   dest.classList.toggle('over',inside(e))
  }
 };
 card.onpointerup=e=>{
  if(start&&(!ghost||inside(e)))acceptAsset(item);
  clear()
 };
 card.onpointercancel=card.onlostpointercapture=clear;
 card.onclick=e=>{if(!e.detail)acceptAsset(item)}
}
async function shelf(){
 const items=await post('shelf');$('shelf').replaceChildren();

 for(const f of items){
  let card=document.createElement('button');card.className='asset';card.dataset.kind=f.kind;card.title=f.name;
  const tag=document.createElement('b');tag.textContent={movie:'MP4',model:'PMX',background:'背景'}[f.kind];
  if(f.cover||f.kind!=='model'){
   const pic=document.createElement(f.kind==='movie'?'video':'img');pic.muted=true;pic.draggable=false;
   pic.src=f.cover?.url||(f.kind==='movie'?f.url+'#t=0.5':f.url);tag.append(pic)
  }
  const name=document.createElement('div');name.textContent=f.name;
  const hint=document.createElement('small');hint.textContent=f.kind==='movie'?'MP4  /  '+(f.frames/f.fps).toFixed(1)+' s':(f.kind==='model'?'PMX':'背景图')+'  /  '+(f.bytes/1048576).toFixed(1)+' MB';
  name.append(hint);card.append(tag,name);$('shelf').append(card);cardEvents(card,f)
 }
 return items
}
$('asset').onclick=async()=>{await pick('asset');await init()};
for(const id of ['size','looks','length']){
 $(id).onclick=e=>{
  const value=e.target.dataset.v;if(!value)return;
  for(const el of $(id).children)el.classList.toggle('on',e.target===el);
  if(id==='size'){$('quality').value=value;$('dimensions').textContent=value+' × '+value*5/4+' px'}
  if(id==='length')$('duration').value=value;
  if(id==='looks')selected.style=value;
  updateGo()
 }
}
$('reset').onclick=()=>{
 for(const [id,v] of [['looks','signal'],['size','320'],['length','5']])$(id).querySelector('[data-v="'+v+'"]').click();
 $('start').value=0;$('clear').click();
};
let aiMode=false,watchJob;
function chooseMode(enabled){
 aiMode=enabled;
 $('localMode').classList.toggle('on',!enabled);$('aiMode').classList.toggle('on',enabled);updateGo()
}
$('aiMode').onclick=()=>chooseMode(true);
$('localMode').onclick=()=>chooseMode(false);
$('recall').onclick=()=>$('handoff').showModal();
$('sendAI').onclick=async()=>{
 try{await navigator.clipboard.writeText($('sentence').value);$('sendAI').textContent='已复制，去 AI 客户端发送'}
 catch{$('sentence').select();$('sendAI').textContent='请按 Ctrl + C 复制'}
};
async function watchAI(job){
 watchJob=job;$('monitor').hidden=false;
 const span=job.seconds?job.seconds+' 秒':'全段';
 $('sentence').value='用 $dancebench 检查任务 '+job.job+' 的舞蹈动作，自动修正穿模、平衡表情并让双眼直视镜头，复查全身与面部特写后渲染出 '+span+' MMD 成片。';
 $('aiSee').hidden=true;
 async function tick(){
  if(watchJob!==job)return;
  let s;
  try{s=await post('ai_status',{job:job.job})}catch(e){return error(e)}
  if(watchJob!==job)return;
  const label={new:'等待 AI 接手',running:'处理中',prepare:'等待审片',repair:s.passed?'已复核，等待渲染':'请人工复核',finish:'成片已导出',error:'任务中止'};
  $('aiProgress').textContent=job.job+' · '+label[s.phase]+(s.progress?' · '+s.progress.join(' / '):'');
  if(s.result){$('aiSee').hidden=false;$('aiSee').onclick=()=>loadVideo(s.result);return}
  if(s.phase==='error')return error(Error(s.error));
  if(s.phase==='repair'&&!s.passed)return;
  setTimeout(tick,4000)
 }
 tick()
}
function updateGo(){
 if(aiMode){$('go').textContent='创建 AI 精修任务';return}
 const s=+$('duration').value;
 $('go').textContent='生成'+(s?' '+s+' 秒':'全段')+'动画'
}
async function init(){
 updateGo();
 const items=await shelf();
 let {roles,doctor:d}=await post('init');
 $('env').textContent=d.blender&&d.mmd_tools&&d.flow&&d.ffmpeg?(d.missing.length?'缺少动捕文件 · '+d.missing.length+' 项，可复用 NPZ':'运行环境就绪'):'请先运行 Setup.cmd';
 $('env').classList.toggle('ok',$('env').textContent.includes('就绪'));
 $('library').replaceChildren();
 for(let entry of roles){
   if(items.some(it=>it.cover&&it.name===entry.model.name))continue;
   let el=btn($('library'),entry.model.name,()=>role(entry.model,entry.cover));
   if(entry.cover){let pic=new Image();pic.src=entry.cover.url;el.prepend(pic)}
 }
}
function useMovie(f){
 selected.movie=f.key;highlight('movie',f.name);$('movie').querySelector('.prompt').hidden=true;$('clear').click();$('thumb').hidden=false;$('thumb').src=f.url;
 $('clip').textContent=f.name+' · '+(f.frames/f.fps).toFixed(1)+' 秒';
 $('thumb').onloadedmetadata=()=>{$('thumb').currentTime=Math.min(.5,$('thumb').duration*.5)};
 $('thumb').onerror=()=>{$('thumb').hidden=true;$('movie').querySelector('.prompt').hidden=false;$('clip').textContent+=' · 当前浏览器无法预览此编码'}
};
$('movie').onclick=async()=>{const f=await pick('movie');if(f)useMovie(f)};
$('model').onclick=async()=>{let f=await pick('model');if(f)role(f,f.cover||null)};
$('cover').onclick=async()=>{
 if(!selected.model)throw Error('先选择已绑定的 PMX 角色，再为它添加图片。');
 let f=await pick('cover');if(!f)return;
 selected.cover=f.key;$('poster').src=f.url;$('poster').hidden=false;$('model').querySelector('div').hidden=true;
 await post('bind',{model:selected.model,cover:f.key});await init()
};
$('motion').onclick=async()=>{let f=await pick('motion');if(f){selected.motion=f.key;$('auto').textContent='复用 NPZ 手势 · 兼容骨骼启用碰撞';$('motion').textContent=f.name;$('clear').hidden=false}};
$('clear').onclick=()=>{delete selected.motion;$('auto').textContent='自动识别手指 · 兼容骨骼启用碰撞';$('motion').textContent='自动提取 · 可选已有 NPZ';$('clear').hidden=true};
const phases={prepare:'准备工程',ready:'等待素材',capture:'FlowHMR 提取动作',vmd:'转换 VMD',render:'Blender 渲染',encode:'合成与校验',done:'动画已导出',error:'任务停止'};
async function poll(){
 if(polling)return;polling=true;
 try{
 const s=await post('status');phase=s.phase;$('go').disabled=s.busy;$('stage').textContent=phase==='ready'&&selected.movie&&selected.model?'可以生成':phases[s.phase];
 const step=['capture','vmd','render','encode','done'].indexOf(s.phase);
 [...$('steps').children].forEach((el,i)=>el.className=i===step?'current':i<step?'passed':'');
 $('prog').hidden=!s.busy;$('see').hidden=!s.result;
 if(s.phase==='render'&&s.detail[0]===0){$('prog').removeAttribute('value');$('hint').textContent=s.detail[2]||'绑定手指、检查碰撞与设置机位'}
 else if(s.phase==='render'){$('prog').value=s.detail[0]/s.detail[1];$('hint').textContent=s.detail.join(' / ')+' 帧'}
 else{$('prog').removeAttribute('value');$('hint').textContent=s.phase==='capture'?({detect:'定位舞者',sam:'提取体态与手势',generate:'重建三维动作'}[s.detail[0]]||s.detail.join(' ')):s.phase==='done'?'MP4 · VMD · BLEND':s.busy?'请保留工作台窗口':'素材只在本机处理'}
 $('report').hidden=!s.quality;
 if(s.quality){
  const {fingers,skirt,warnings,arm_frames,arm_clearance,hand_mesh}=s.quality;
  const pairs=hand_mesh?.enabled?'双手相交 '+Object.keys(hand_mesh.before).length+' → '+Object.keys(hand_mesh.after).length+' 帧':'双手未检测';
  $('score').textContent='首轮检查　手指轨道 '+fingers.bound+'/'+fingers.expected+'　·　'+pairs+'　·　'+(skirt.enabled?'裙摆碰撞 '+skirt.panels+' 片':'裙摆未启用')+(warnings.length?'　·　'+warnings.length+' 条提醒':'');
  $('warnings').textContent='有变化的手指关节 '+fingers.moving+' 个。'+(arm_clearance?'已调整手臂避让 '+arm_frames+' 帧。':'')+warnings.join('。')+(skirt.check_frames?.length?'，请复看 F'+skirt.check_frames.slice(0,10).join('、F')+'。':'')+' 详细结果见工程中的 quality.json。双手检查蒙皮表面，裙摆依据骨骼近似体积，仍需审片。';
 }
 if(s.error)error(Error(s.error));if(s.result)result=s.result;
 if(s.busy)setTimeout(poll,1100)
 }finally{polling=false}
}
$('go').onclick=async()=>{
 if(!selected.model||!selected.movie)throw Error('请选择舞蹈 MP4 和 PMX 角色。');
 $('error').hidden=true;$('thumb').pause();$('go').disabled=true;
 try{
  const args={...selected,width:$('quality').value,start:$('start').value,seconds:$('duration').value};
  if(aiMode){
   const job=await post('ai',args);
   $('go').disabled=false;$('sendAI').textContent='复制指令';watchAI(job);$('handoff').showModal();return
  }
  await post('run',args);await poll()
 }
 catch(e){$('go').disabled=false;throw e}
};
$('see').onclick=()=>loadVideo(result);
$('open').onclick=async()=>{const f=await pick('review');if(f)await loadVideo(f)};
function resize(){
 if(!info||$('watch').hidden)return;
 const b=$('stagebox'),s=Math.min(b.clientWidth/info.width,b.clientHeight/info.height);
 $('screen').style.width=info.width*s+'px';$('screen').style.height=info.height*s+'px'
}
window.onresize=resize;
async function loadVideo(v){
 player.pause();video=v;info=await post('comments',{keyVideo:v.key});
 $('empty').hidden=true;$('screen').hidden=false;tab(true);player.src=v.url;seek.max=info.frames-1;
 $('note').value='';refresh();await jump(0)
}
function time(n){const t=n/info.fps;return String(Math.floor(t/60)).padStart(2,'0')+':'+(t%60).toFixed(3).padStart(6,'0')}
function label(){seek.value=frame;$('time').textContent=time(frame)+'  ·  F'+(frame+1)+' / '+info.frames}
function mark(box){
 const [x,y,w,h]=box,el=document.createElement('i');
 el.style.left=x*100+'%';el.style.top=y*100+'%';
 if(!w&&!h)el.className='dot';else{el.style.width=w*100+'%';el.style.height=h*100+'%'}
 layer.append(el)
}
function paint(){
 layer.replaceChildren();
 if(!info)return;
 for(let n of info.comments)if(n.frame===frame&&n.status==='open')mark(n.xywh);
 if(area)mark(area);
 $('where').textContent=area?'已选中第 '+(frame+1)+' 帧的区域':'点击画面标记位置，拖动可框选'
}
async function jump(n,box=null){
 if(!info)return;player.pause();$('play').textContent='播放';
 frame=Math.max(0,Math.min(info.frames-1,Math.round(n)));area=null;label();paint();
 const id=++rev;
 if(player.readyState)player.currentTime=frame/info.fps;
 $('still').hidden=true;
 const f=await post('frame',{key:video.key,frame});
 if(rev!==id)return;
 $('still').src=f.data;$('still').hidden=false;
 if(box){layer.replaceChildren();mark(box)}
}
let timer;
seek.oninput=()=>{if(!info)return;player.pause();rev++;frame=+seek.value;area=null;label();paint();$('still').hidden=true;player.currentTime=frame/info.fps;clearTimeout(timer);timer=setTimeout(()=>jump(frame),130)};
$('back').onclick=()=>jump(frame-1);$('next').onclick=()=>jump(frame+1);
$('play').onclick=async()=>{
 if(!info)return;if(!player.paused)return jump(player.currentTime*info.fps);
 rev++;$('still').hidden=true;area=null;layer.replaceChildren();player.currentTime=frame>=info.frames-1?0:frame/info.fps;
 await player.play();$('play').textContent='暂停'
};
player.ontimeupdate=()=>{if(!player.paused&&info){frame=Math.min(info.frames-1,Math.floor(player.currentTime*info.fps));label()}};
player.onended=()=>jump(info.frames-1);
function xy(e){const r=layer.getBoundingClientRect();return [(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height].map(n=>Math.min(1,Math.max(0,n)))}
layer.onpointerdown=e=>{
 if(!player.paused){jump(player.currentTime*info.fps);return}
 if($('still').hidden)return;
 layer.setPointerCapture(e.pointerId);drag=xy(e);area=[...drag,0,0];paint()
};
layer.onpointermove=e=>{
 if(!drag)return;
 const [x,y]=xy(e),[a,b]=drag;
 area=[Math.min(a,x),Math.min(b,y),Math.abs(a-x),Math.abs(b-y)];paint()
};
layer.onpointerup=()=>{if(!drag)return;if(area[2]<.008||area[3]<.008)area=[...drag,0,0];drag=null;paint();$('note').focus()};
layer.onpointercancel=()=>{drag=null};
function refresh(){
 $('notes').replaceChildren();$('pins').replaceChildren();
 const all=info.comments.filter(n=>n.status!=='archived').sort((a,b)=>a.frame-b.frame);
 $('num').textContent=all.filter(n=>n.status==='open').length+' 待处理';
 for(const n of all){
   const row=document.createElement('div'),p=document.createElement('p'),pin=document.createElement('b');
   const go=()=>jump(n.frame,n.xywh);
   btn(row,time(n.frame)+' · F'+(n.frame+1),go);
   btn(row,n.status==='done'?'已完成 · 重开':'标记完成',()=>change(n,n.status==='open'?'done':'open'));
   p.textContent=n.text;row.append(p);
   btn(row,'编辑',()=>{const s=prompt('修改评论',n.text);if(s?.trim())change(n,n.status,s)});
   btn(row,'归档',()=>change(n,'archived'));
   $('notes').append(row);pin.style.left=100*n.frame/Math.max(1,info.frames-1)+'%';pin.textContent='';pin.onclick=go;pin.title=n.text;$('pins').append(pin)
 }paint()
}
async function change(n,status,text=''){info=await post('comments',{action:'update',keyVideo:video.key,key:n.id,status,text});refresh()}
$('add').onclick=async()=>{
 if(!area||!info)throw Error('暂停视频后，请先点击或框选画面。');
 const text=$('note').value.trim();if(!text)throw Error('请写下要修改的内容。');
 $('add').disabled=true;try{info=await post('comments',{action:'add',keyVideo:video.key,frame,box:area,text});area=null;$('note').value='';refresh();$('error').hidden=true}finally{$('add').disabled=false}
};
async function syncNotes(){
 if(!video||!info)return;
 const source=video.key,snapshot=await post('comments',{keyVideo:source});
 if(video.key===source&&JSON.stringify(snapshot.comments)!==JSON.stringify(info.comments)){
   info=snapshot;refresh()
 }
}
window.addEventListener('focus',()=>{if(!$('watch').hidden)syncNotes()});
const copy=btn($('where').parentElement,'复制给 AI 的指令',async()=>{
 if(!video||!info)throw Error('请先打开视频并标注。');
 const notes=info.comments.filter(n=>n.status==='open');
 if(!notes.length)throw Error('还没有待处理批注。');
 const msg='请按 DanceBench 的 AI.md 读取 '+video.name+'.review/comments.json 和对应截图，在工程副本里处理下列批注。每项检查前后至少 5 帧，另存新版，保留原件。\n'+notes.map(n=>'['+n.id+'] F'+n.blender_frame+' '+time(n.frame)+' xywh='+n.xywh.map(x=>x.toFixed(4)).join(',')+' '+n.text).join('\n');
 await navigator.clipboard.writeText(msg);
 copy.textContent='已复制 '+notes.length+' 条批注';
 setTimeout(()=>copy.textContent='复制给 AI 的指令',2500)
});
$('notes').before(copy);
init();poll();
