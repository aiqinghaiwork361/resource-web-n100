(function (root) {
  'use strict';

  function create(dependencies) {
    const { api, fmtN, show, esc, getSourceColor } = dependencies;

// 仪表盘
async function loadDashboard(){
  try{
    const [stats,dash,queue]=await Promise.all([api('/api/stats'),api('/api/admin/stats/dashboard'),api('/api/admin/import_queue?status=pending')]);
    const o=dash?.overview||{};
    document.getElementById('sTotal').textContent=fmtN(o.resources||stats?.total||0);
    document.getElementById('sTotalSub').textContent=(o.source_count||0)+' 来源 · '+(o.keyword_count||0)+' 关键词';
    document.getElementById('sVisits').textContent=fmtN(dash?.total_visits||0);
    document.getElementById('sSearches').textContent=fmtN((dash?.daily_searches||[]).length?(dash.daily_searches[dash.daily_searches.length-1].count||0):0);
    document.getElementById('sSearchesSub').textContent='今日搜索';
    document.getElementById('sQueue').textContent=fmtN((queue?.items||[]).length);
    const todayAdd=(dash?.daily_resources||[]).length?dash.daily_resources[dash.daily_resources.length-1].count:0;
    document.getElementById('sTodayAdd').textContent=fmtN(todayAdd);
    document.getElementById('sDead').textContent='-';
    document.getElementById('sDeadSub').textContent='加载中…';
    // deadlink count
    const dl=await api('/api/admin/deadlinks/unchecked_count');
    const deadRes=await api('/api/admin/resources?per_page=1&link_status=dead');
    document.getElementById('sDead').textContent=fmtN((deadRes?.total||0));
    document.getElementById('sDeadSub').textContent=(dl?.total||0)+' 未检测';
    renderTrendChart(dash?.daily_resources||[],dash?.daily_searches||[]);
    renderPieList('sourceChart',dash?.source_dist||[],true);
    renderPieList('typeChart',dash?.type_dist||[],false);
    renderPieList('searchChart',dash?.top_searches||[].map(x=>({source:x.keyword,count:x.count})),false);
    renderGrowth(dash?.growth);
  }catch(e){console.error('dashboard',e);show('仪表盘加载失败','error')}
}

function renderGrowth(g){
  if(!g || g.error){
    document.getElementById('gHint').textContent=g&&g.error?('监测失败：'+g.error):'暂无增长数据';
    return;
  }
  const goal=g.goal||10000;
  const members=g.members;
  document.getElementById('gChat').textContent=g.chat||'未配置必加群';
  document.getElementById('gProgressLbl').textContent=(members==null?'—':fmtN(members))+' / '+fmtN(goal);
  const pct=Math.round((g.progress||0)*100);
  const bar=document.getElementById('gBar');
  bar.style.width=pct+'%';
  bar.classList.toggle('warn', !!g.watery);
  document.getElementById('gMembers').textContent=members==null?'—':fmtN(members);
  document.getElementById('gMembersSub').textContent=g.members_error?g.members_error:(members==null?'无法读取':'距目标还差 '+fmtN(Math.max(0,goal-(members||0))));
  document.getElementById('gChatters').textContent=fmtN(g.group_chatters_7d);
  document.getElementById('gLogins').textContent=fmtN(g.site_logins_7d);
  document.getElementById('gLoginsSub').textContent='今日 '+fmtN(g.site_logins_today);
  document.getElementById('gSearches').textContent=fmtN(g.searches_7d);
  document.getElementById('gSearchesSub').textContent='独立用户 '+fmtN(g.searchers_7d)+' · 今日 '+fmtN(g.searches_today);
  const hint=document.getElementById('gHint');
  hint.classList.remove('warn','ok');
  if(g.members_error && members==null){
    hint.textContent='人数读不到：Bot 需在必加群里且为管理员。7 日群活跃需在 BotFather 关闭隐私模式（/setprivacy → Disable），否则只能看到命令。';
    hint.classList.add('warn');
  }else if(g.watery){
    hint.textContent='人数看起来不少，但近 7 天群发言不到 300 人，水分可能偏大。先清僵尸、养打开率，继续免费引流。';
    hint.classList.add('warn');
  }else if(members!=null && members>=goal){
    hint.textContent='群已过 1 万。现阶段仍只做引流：进群和搜索继续免费，不加锁、不收费、不接广告。';
    hint.classList.add('ok');
  }else{
    const left=Math.max(0,goal-(members||0));
    hint.textContent='内测免费引流中，目标先把群养到 1 万（还差 '+fmtN(left)+'）。搜索保持开放。群活跃从 Bot 收到的群消息统计，需关闭隐私模式。';
  }
}

function renderTrendChart(res,searches){
  const el=document.getElementById('trendChart'); if(!res.length&&!searches.length){el.innerHTML='<div class="empty">暂无数据</div>';return}
  const dates=new Set(); res.forEach(r=>dates.add(r.date)); searches.forEach(s=>dates.add(s.date));
  const labels=Array.from(dates).sort().slice(-14);
  const rdata=labels.map(d=>(res.find(x=>x.date===d)||{}).count||0);
  const sdata=labels.map(d=>(searches.find(x=>x.date===d)||{}).count||0);
  const max=Math.max(...rdata,...sdata,1);
  el.innerHTML='<div style="display:flex;justify-content:space-between;font-size:0.7rem;color:var(--text-muted);margin-bottom:4px"><span>入库</span><span>搜索</span></div>'+
    '<div class="mini-bar" style="height:140px">'+rdata.map((v,i)=>{
      const h1=Math.round(v/max*100); const h2=Math.round(sdata[i]/max*100);
      return '<div style="flex:1;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;gap:2px"><div style="width:6px;background:var(--green);border-radius:2px 2px 0 0;height:'+h1+'%"></div><div style="width:6px;background:var(--amber);border-radius:2px 2px 0 0;height:'+h2+'%"></div><div style="font-size:0.55rem;color:var(--text-muted);transform:rotate(-45deg);margin-top:8px;white-space:nowrap">'+labels[i].slice(5)+'</div></div>';
    }).join('')+'</div>';
}

function renderPieList(id,data,useSourceColor){
  const el=document.getElementById(id); if(!data.length){el.innerHTML='<div class="empty">暂无数据</div>';return}
  const total=data.reduce((a,b)=>a+(b.count||0),0);
  const colors=['#2dd4bf','#fbbf24','#58a6ff','#f87171','#a78bfa','#34d399','#fb923c','#60a5fa','#f472b6','#94a3b8'];
  el.innerHTML=data.slice(0,10).map((it,i)=>{
    const name=it.source||it.type||it.keyword||it.name||'其他';
    const c=useSourceColor?getSourceColor(name):colors[i%colors.length];
    const pct=total?Math.round((it.count||0)/total*100)+'%':'0%';
    return '<div class="pie-row"><span class="pie-dot" style="background:'+c+'"></span><span class="pie-name">'+esc(name)+'</span><span class="pie-count">'+fmtN(it.count||0)+'</span><span class="pie-pct">'+pct+'</span></div>';
  }).join('');
}

    return { loadDashboard, renderGrowth, renderTrendChart, renderPieList };
  }

  root.AdminDashboard = Object.freeze({ create });
})(globalThis);
