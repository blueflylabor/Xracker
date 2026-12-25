(() => {
 const words={
 '归档时间线':'Archive timeline','档案库':'Profiles','目标管理':'Target management','浏览已保存的帖子、评论与媒体。':'Browse saved posts, comments and media.',
 '查看资料快照、历史与备注。':'View profile snapshots, history and notes。','管理追踪目标与同步状态。':'Manage tracked targets and sync status.',
 '添加追踪目标':'Add targets','输入目标':'Enter a target','添加并抓取':'Add & sync','全量回溯':'Full history','同步任务':'Sync tasks','空闲':'Idle','运行中':'Running','同步全部':'Sync all','继续上次':'Resume','任务日志':'Task log',
 '配置凭据':'Configure credentials','你的 Reddit 用户名（UA）':'Your Reddit username (UA)','用户 Refresh Token（可选）':'User refresh token (optional)','保存凭据':'Save credentials','凭据已配置':'Credentials configured','尚未配置凭据':'Credentials missing',
 '智能定时':'Scheduler','按活跃度自动调整':'Smart interval','固定间隔':'Custom interval','每天定时':'Daily at time','启用':'Enable','停用':'Disable','定时已启用（服务运行时生效）':'Enabled while server runs','定时已停用':'Schedule disabled',
 '追踪目标':'Targets','帖子':'Posts','评论':'Comments','媒体':'Media','最新优先':'Newest first','最早优先':'Oldest first','加载更多':'Load more','搜索归档内容…':'Search archive…','追踪目标':'Targets',
 'u/username 或 r/subreddit\n支持链接和批量输入':'u/username or r/subreddit\nURLs and batches supported',
 '从左侧添加 u/username 或 r/subreddit 开始归档。':'Add a user or subreddit to start archiving.',
 '暂无匹配的归档。':'No matching archive items.','刷新全部档案':'Refresh all profiles','导入订阅社区':'Import subscriptions','获取指定档案':'Fetch profiles','获取档案':'Fetch profiles','获取':'Fetch','历史':'History','备注':'Notes','暂无追踪目标。':'No targets yet.','同步':'Sync','暂停追踪':'Pause tracking','启用追踪':'Enable tracking','移除':'Remove','选择目标':'Select target','全选 / 取消':'Select / clear','同步选中':'Sync selected','暂无匹配的档案。':'No profiles yet。','同步目标后会保存档案。':'Sync targets to save profiles.',
 '关闭':'Close','确认移除':'Confirm removal','从追踪列表移除目标。':'Remove this target from tracking.','同时删除数据库中的归档与档案':'Also delete database archive and profile','档案备注':'Profile notes','标签，逗号分隔':'Tags, comma separated','保存':'Save','操作已提交':'Submitted','请选择目标':'Select a target','请输入目标':'Enter a target','获取评论':'Fetch comments','Reddit 原帖 ↗':'Reddit post ↗','归档媒体':'Archived media','历史版本':'Versions','上次':'Last','下次':'Next','选择目标':'Select target'
 };
 const originals=new WeakMap();
 let lang=localStorage.getItem('reddit-lang')||'en';
 const translate=s=>{
  if(words[s])return words[s];
  if(s.startsWith('评论 · '))return s.replace('评论 · ','Comment · ');
  if(s.startsWith('获取评论'))return s.replace('获取评论','Fetch comments');
  return s;
 };
 function walk(root){
  if(root.nodeType===3){
   if(root.parentElement?.closest('pre, article p, article h2, dialog pre'))return;
   if(!originals.has(root)) originals.set(root,root.data);
   const original=originals.get(root), trimmed=original.trim();
   const out=lang==='en'?original.replace(trimmed,translate(trimmed)):original;
   if(root.data!==out)root.data=out;
  } else if(root.nodeType===1){
   if(['SCRIPT','STYLE'].includes(root.tagName))return;
   if(root.hasAttribute('placeholder')){
    if(!originals.has(root))originals.set(root,root.placeholder);
    const original=originals.get(root);
    root.placeholder=lang==='en'?translate(original):original;
   }
   [...root.childNodes].forEach(walk);
  }
 }
 function apply(){document.documentElement.lang=lang==='en'?'en':'zh-CN';walk(document.body)}
 const select=document.getElementById('lang');select.value=lang;
 select.onchange=()=>{lang=select.value;localStorage.setItem('reddit-lang',lang);apply()};
 apply();
 new MutationObserver(records=>records.forEach(r=>r.addedNodes.forEach(walk))).observe(document.body,{childList:true,subtree:true});
})();
