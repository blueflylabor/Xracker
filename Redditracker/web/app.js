const $ = id => document.getElementById(id);
const esc = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const date = n => n ? new Date(n*1000).toLocaleString() : '—';
let state={targets:[],settings:{},task:{}}, page='archive', view='posts', offset=0, selected='', requestId=0, timer;
const post = async (path, data) => {
  const r=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
  const j=await r.json(); if(!r.ok) throw Error(j.error); return j;
};
const get = async path => {const r=await fetch('/api/'+path);const j=await r.json();if(!r.ok)throw Error(j.error);return j};
function toast(s){$('toast').textContent=s;$('toast').style.display='block';clearTimeout(timer);timer=setTimeout(()=>$('toast').style.display='none',3500)}
async function action(path,data){try{await post(path,data);toast('操作已提交');await poll();return true}catch(e){toast(e.message);return false}}
function renderState(){
 const {targets,settings:c,task}=state;
 $('badge').textContent=task.running?'运行中':'空闲';
 $('logs').textContent=(task.logs||[]).join('\n');
 $('resume').disabled=task.running||!task.pending?.length;
 $('apiStatus').textContent=(c.auth_method==='cookie'?c.has_cookie:(c.has_secret&&c.client_id))?'凭据已配置':'尚未配置凭据';
 $('scheduleStatus').textContent=c.enabled?'定时已启用（服务运行时生效）':'定时已停用';
 $('metrics').innerHTML=[['追踪目标',targets.length],['帖子',targets.reduce((a,t)=>a+t.posts,0)],['评论',targets.reduce((a,t)=>a+t.comments,0)],['定时',c.enabled?'启用':'停用']].map(([l,n])=>'<div class="metric"><small>'+l+'</small><strong>'+n+'</strong></div>').join('');
 const signature=JSON.stringify(targets.map(t=>t.key));
 if($('target').dataset.signature!==signature){
  $('target').dataset.signature=signature;
  if(!targets.some(t=>t.key===selected))selected=targets[0]?.key||'';
  $('target').innerHTML=targets.map(t=>'<option value="'+esc(t.key)+'">'+esc(t.key)+'</option>').join('');
  $('target').value=selected;
 }
}
let lastRunning=false, initialized=false;
async function poll(){
 try{
  state=await get('state');renderState();
  if(!initialized){
   const c=state.settings;
   $('client').value=c.client_id;$('username').value=c.username;
   $('authMethod').value=c.auth_method;showAuthFields();
   $('mode').value=c.mode;$('hours').value=c.hours;$('daily').value=c.daily;$('autoComments').checked=c.fetch_comments;
   initialized=true;await renderPage();
  } else if(lastRunning&&!state.task.running) await renderPage();
  lastRunning=state.task.running;
 }catch(e){toast(e.message)}
}
function openDialog(html){$('dialogBody').innerHTML=html;$('dialog').showModal()}
$('close').onclick=()=>$('dialog').close();
function media(d){return (d.local_media||[]).map(f=>/^[a-f0-9]{64}\.(jpg|png|webp|gif|mp4)$/.test(f)?(f.endsWith('.mp4')?'<video controls preload="metadata" src="/media/'+f+'"></video>':'<img loading="lazy" data-image="'+f+'" src="/media/'+f+'" alt="归档媒体">'):'').join('')}
function card(d){
 const isComment=!!d.body;
 const title=isComment?'评论 · u/'+(d.author||'[deleted]'):d.title||'帖子';
 const permalink=/^\/r\/[A-Za-z0-9_\/.-]+$/.test(d.permalink||'')?'https://www.reddit.com'+d.permalink:'';
 return '<article class="card"><div class="meta"><span>r/'+esc(d.subreddit)+'</span><span>u/'+esc(d.author||'[deleted]')+'</span><span>'+date(d.created_utc)+'</span><span>↑ '+esc(d.score)+'</span></div>'+
 '<h2>'+esc(title)+'</h2><p>'+esc(d.selftext||d.body||'')+'</p><div class="media">'+media(d)+'</div><div class="actions">'+
 (permalink?'<a target="_blank" rel="noopener noreferrer" href="'+esc(permalink)+'">Reddit 原帖 ↗</a>':'')+
 (!isComment?'<button data-comments="'+esc(d.id)+'">获取评论 ('+esc(d.num_comments||0)+')</button>':'')+'</div></article>';
}
async function renderArchive(append=false){
 const id=++requestId;
 if(!append){offset=0;$('content').innerHTML='';}
 if(!selected){$('content').innerHTML='<div class="empty">从左侧添加 u/username 或 r/subreddit 开始归档。</div>';$('more').hidden=true;return}
 const q=new URLSearchParams({key:selected,view,q:$('search').value,order:$('order').value,offset});
 try{
  const data=await get('archive?'+q);if(id!==requestId||page!=='archive')return;
  $('content').insertAdjacentHTML('beforeend',data.items.map(card).join('')||(!append?'<div class="empty">暂无匹配的归档。</div>':''));
  offset+=data.items.length;$('more').hidden=offset>=data.total;
 }catch(e){toast(e.message)}
}
async function renderProfiles(){
 const rows=await get('profiles');if(page!=='profiles')return;
 $('content').innerHTML='<div class="actions"><button id="refreshProfiles">刷新全部档案</button><button id="importSubs">导入订阅社区</button><button id="profileOnly">获取指定档案</button></div><div class="profilegrid">'+rows.map(r=>{
  const d=r.data;return '<article class="card"><div class="meta">'+esc(r.name)+'</div><h2>'+esc(d.title||d.display_name||d.name||r.name)+'</h2><p>'+esc(d.public_description||'')+'</p><div class="meta">历史版本 '+r.changes+'</div><p>'+esc(r.note)+'</p><div class="actions"><button data-history="'+esc(r.name)+'">历史</button><button data-note="'+esc(r.name)+'">备注</button></div></article>'
 }).join('')+'</div>'+(rows.length?'':'<div class="empty">同步目标后会保存档案。</div>');
 $('refreshProfiles').onclick=async()=>{if(await action('refresh',{}))toast('档案刷新已开始')};
 $('importSubs').onclick=()=>action('import',{});
 $('profileOnly').onclick=()=>{
  openDialog('<h2>获取档案</h2><textarea id="profileInput" placeholder="u/name 或 r/name，空格分隔"></textarea><button id="fetchProfile">获取</button>');
  $('fetchProfile').onclick=async()=>{
   const keys=$('profileInput').value.trim().split(/[\s,]+/).filter(Boolean);
   if(keys.length&&await action('refresh',{keys}))$('dialog').close();
  };
 };
}
function renderManage(){
 $('content').innerHTML='<div class="actions"><button id="selectAll">全选 / 取消</button><button id="syncSelected" class="primary">同步选中</button></div>'+(state.targets.map(t=>'<article class="card"><label><input type="checkbox" class="targetCheck" value="'+esc(t.key)+'"> 选择目标</label><h2>'+esc(t.key)+'</h2><div class="meta">'+t.posts+' 帖子 · '+t.comments+' 评论 · 上次 '+date(t.last_run)+' · 下次 '+date(t.next_run)+'</div><div class="actions"><button data-sync="'+esc(t.key)+'">同步</button><button data-active="'+esc(t.key)+'">'+(t.active?'暂停追踪':'启用追踪')+'</button><button class="danger" data-remove="'+esc(t.key)+'">移除</button></div></article>').join('')||'<div class="empty">暂无追踪目标。</div>');
 $('selectAll').onclick=()=>{const checks=[...document.querySelectorAll('.targetCheck')];const value=checks.some(c=>!c.checked);checks.forEach(c=>c.checked=value)};
 $('syncSelected').onclick=()=>{const keys=[...document.querySelectorAll('.targetCheck:checked')].map(c=>c.value);if(keys.length)action('sync',{keys,full:$('full').checked});else toast('请选择目标')};
}
async function renderPage(){
 const titles={archive:['归档时间线','浏览已保存的帖子、评论与媒体。'],profiles:['档案库','查看资料快照、历史与备注。'],manage:['目标管理','管理追踪目标与同步状态。']};
 $('heading').textContent=titles[page][0];$('subtitle').textContent=titles[page][1];
 $('toolbar').hidden=page!=='archive';$('tabs').hidden=page!=='archive';$('more').hidden=true;
 document.querySelectorAll('[data-page]').forEach(b=>b.classList.toggle('selected',b.dataset.page===page));
 if(page==='archive')await renderArchive();else if(page==='profiles')await renderProfiles();else renderManage();
}
$('nav').onclick=e=>{const b=e.target.closest('[data-page]');if(b){page=b.dataset.page;renderPage().catch(e=>toast(e.message))}};
$('tabs').onclick=e=>{const b=e.target.closest('[data-view]');if(!b)return;view=b.dataset.view;document.querySelectorAll('[data-view]').forEach(x=>x.classList.toggle('active',x===b));renderArchive()};
$('target').onchange=()=>{selected=$('target').value;renderArchive()};
$('order').onchange=()=>renderArchive();
let searchTimer;$('search').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>renderArchive(),250)};
$('more').onclick=()=>renderArchive(true);
$('add').onclick=async()=>{if(!$('input').value.trim())return toast('请输入目标');if(await action('add',{input:$('input').value,full:$('full').checked})){$('input').value='';page='manage';renderPage()}};
$('all').onclick=()=>action('sync',{full:$('full').checked});
$('resume').onclick=()=>action('resume',{});
function showAuthFields(){const cookie=$('authMethod').value==='cookie';$('cookieFields').hidden=!cookie;$('oauthFields').hidden=cookie}
$('authMethod').onchange=showAuthFields;
$('checkCookie').onclick=async()=>{try{const r=await post('check-cookie',{});toast('u/'+r.username)}catch(e){toast(e.message)}};
$('saveApi').onclick=async()=>{let d={auth_method:$('authMethod').value,client_id:$('client').value.trim(),username:$('username').value.trim()};if($('secret').value)d.client_secret=$('secret').value;if($('refresh').value)d.refresh_token=$('refresh').value;if($('cookieInput').value.trim())d.reddit_cookie=$('cookieInput').value.trim();if(await action('settings',d)){$('secret').value='';$('refresh').value='';$('cookieInput').value=''}};
function sched(){return {mode:$('mode').value,hours:Number($('hours').value||6),daily:$('daily').value||'03:00'}}
$('schedule').onclick=()=>action('settings',{...sched(),enabled:true});
$('disable').onclick=()=>action('settings',{...sched(),enabled:false});
$('autoComments').onchange=()=>action('settings',{fetch_comments:$('autoComments').checked});
$('due').onclick=()=>action('due',{});
$('content').onclick=async e=>{
 const b=e.target.closest('button,img');if(!b)return;
 const d=b.dataset;
 try{
  if(d.image)openDialog('<img src="/media/'+esc(d.image)+'" alt="归档媒体">');
  else if(d.comments)await action('comments',{key:selected,id:d.comments});
  else if(d.sync)await action('sync',{keys:[d.sync],full:$('full').checked});
  else if(d.active){let t=state.targets.find(t=>t.key===d.active);await action('target',{key:t.key,active:!t.active});renderPage()}
  else if(d.remove){
   openDialog('<h2>移除 '+esc(d.remove)+'</h2><p>从追踪列表移除目标。</p><label><input id="purge" type="checkbox"> 同时删除数据库中的归档与档案</label><button id="confirmRemove" class="danger">确认移除</button>');
   $('confirmRemove').onclick=async()=>{if(await action('remove',{key:d.remove,purge:$('purge').checked})){$('dialog').close();renderPage()}};
  }else if(d.history){
   const rows=await get('history?'+new URLSearchParams({key:d.history}));
   openDialog('<h2>'+esc(d.history)+' · 历史</h2>'+rows.map(r=>'<details><summary>'+date(r.stamp)+'</summary><pre>'+esc(JSON.stringify(r.data,null,2))+'</pre></details>').join(''));
  }else if(d.note){
   const r=(await get('profiles')).find(r=>r.name===d.note);
   openDialog('<h2>档案备注</h2><textarea id="noteText"></textarea><input id="tagText" placeholder="标签，逗号分隔"><button id="saveNote">保存</button>');
   $('noteText').value=r.note;$('tagText').value=r.tags.join(', ');
   $('saveNote').onclick=async()=>{if(await action('note',{key:d.note,note:$('noteText').value,tags:$('tagText').value.split(',').map(s=>s.trim()).filter(Boolean)})){$('dialog').close();renderPage()}};
  }
 }catch(err){toast(err.message)}
};
poll();setInterval(poll,4000);
