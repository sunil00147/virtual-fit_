import html
import json


def dashboard_html() -> str:
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>VTON Processing Dashboard</title>
  <style>
    :root { color-scheme: light; --ink:#172033; --muted:#667085; --line:#e4e7ec; --panel:#fff; --bg:#f5f7fa; --blue:#2563eb; --green:#15803d; --red:#b42318; --amber:#b54708; }
    * { box-sizing:border-box; }
    body { margin:0; font-family:Inter,ui-sans-serif,system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--ink); }
    header { background:#fff; border-bottom:1px solid var(--line); padding:20px 28px; }
    h1 { margin:0; font-size:22px; }
    main { max-width:1400px; margin:0 auto; padding:24px 28px 40px; }
    .cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:14px; margin-bottom:18px; }
    .card { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:16px; }
    .card .label { color:var(--muted); font-size:13px; }
    .card .value { font-size:28px; font-weight:700; margin-top:5px; }
    .toolbar { display:flex; gap:10px; align-items:center; margin:16px 0; flex-wrap:wrap; }
    input,select { border:1px solid #cfd4dc; border-radius:8px; padding:9px 11px; background:#fff; }
    input { width:min(360px,100%); }
    .table-wrap { background:#fff; border:1px solid var(--line); border-radius:12px; overflow:auto; }
    table { width:100%; border-collapse:collapse; min-width:1050px; }
    th,td { border-bottom:1px solid var(--line); padding:11px 12px; text-align:left; vertical-align:top; font-size:13px; }
    th { background:#fafafa; position:sticky; top:0; z-index:1; }
    tr:last-child td { border-bottom:0; }
    .status { display:inline-block; border-radius:999px; padding:4px 8px; font-weight:700; font-size:12px; text-transform:capitalize; }
    .approved { background:#dcfce7; color:var(--green); }
    .rejected { background:#fee4e2; color:var(--red); }
    .pending { background:#fef0c7; color:var(--amber); }
    .error { color:var(--red); max-width:430px; }
    .muted { color:var(--muted); }
    img.thumb { width:72px;height:72px;object-fit:cover;border-radius:8px;background:#eee; }
    #message { color:var(--muted); margin:8px 0; }
  </style>
</head>
<body>
<header><h1>VTON Image Processing Dashboard</h1></header>
<main>
  <section class="cards" id="cards"></section>
  <div class="toolbar">
    <input id="search" placeholder="Search item, title, store, garment...">
    <select id="statusFilter">
      <option value="">All VTON statuses</option>
      <option value="approved">Approved</option>
      <option value="rejected">Rejected</option>
      <option value="pending">Pending</option>
    </select>
    <select id="storeFilter"><option value="">All stores</option></select>
  </div>
  <div id="message"></div>
  <div class="table-wrap">
    <table>
      <thead><tr>
        <th>Image</th><th>Item</th><th>Store / App user</th><th>Metadata</th><th>Technical</th>
        <th>Analysis</th><th>VTON status</th><th>Reason / Error</th>
      </tr></thead>
      <tbody id="rows"></tbody>
    </table>
  </div>
</main>
<script>
let allRows=[];
const $=id=>document.getElementById(id);
const esc=v=>String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function cards(stats){
  const data=[['Total',stats.total],['Approved',stats.approved],['Rejected',stats.rejected],['Pending',stats.pending],['Analysis run',stats.analysis_run],['Analysis error',stats.analysis_error]];
  $('cards').innerHTML=data.map(([label,value])=>`<div class="card"><div class="label">${esc(label)}</div><div class="value">${esc(value)}</div></div>`).join('');
}
function displayJson(v){ if(v==null||v==='') return '<span class="muted">-</span>'; if(typeof v==='object') return esc(JSON.stringify(v)); return esc(v); }
function render(){
  const q=$('search').value.toLowerCase(), status=$('statusFilter').value, store=$('storeFilter').value;
  const filtered=allRows.filter(r=>{
    const hay=[r.item_id,r.store_id,r.app_user_id,r.title,r.item_name,r.brand,r.analysis?.predicted_garment,r.rejection_reason,r.error].join(' ').toLowerCase();
    return (!q||hay.includes(q)) && (!status||r.vton_status===status) && (!store||String(r.store_id||'')===store);
  });
  $('message').textContent=`Showing ${filtered.length} of ${allRows.length} records`;
  $('rows').innerHTML=filtered.map(r=>{
    const tech=r.technical || {};
    const analysis=r.analysis || {};
    const reason=r.rejection_reason || r.error || (analysis.rejection_reason) || '-';
    return `<tr>
      <td>${r.item_image?`<img class="thumb" src="${esc(r.item_image)}" loading="lazy" referrerpolicy="no-referrer" onerror="this.style.display='none'">`:'-'}</td>
      <td><b>${esc(r.item_id)}</b><br><span class="muted">${esc(r.title||'-')}</span></td>
      <td>Store ${esc(r.store_id||'-')}<br><span class="muted">User ${esc(r.app_user_id||'-')}</span></td>
      <td>${esc(r.item_name||'-')}<br>${esc(r.brand||'-')}<br>${esc(r.color||'-')}</td>
      <td>${esc(tech.width||'-')} × ${esc(tech.height||'-')}<br>${esc(tech.format||'-')}<br><span class="muted">${esc(r.technical_status||'-')}</span></td>
      <td>${esc(analysis.predicted_garment||'-')}<br>${esc(analysis.predicted_category||'-')}<br>${esc(analysis.vton_suitability||'-')}</td>
      <td><span class="status ${esc(r.vton_status)}">${esc(r.vton_status||'-')}</span><br><span class="muted">${esc(r.analysis_status||'-')}</span></td>
      <td class="error">${esc(reason)}</td>
    </tr>`;
  }).join('');
}
async function load(){
  const response=await fetch('/dashboard/data');
  if(!response.ok) throw new Error(await response.text());
  const data=await response.json(); allRows=data.items; cards(data.stats);
  const stores=[...new Set(allRows.map(r=>String(r.store_id||'')).filter(Boolean))].sort();
  $('storeFilter').innerHTML='<option value="">All stores</option>'+stores.map(s=>`<option value="${esc(s)}">${esc(s)}</option>`).join('');
  render();
}
$('search').addEventListener('input',render); $('statusFilter').addEventListener('change',render); $('storeFilter').addEventListener('change',render);
load().catch(e=>{$('message').textContent='Dashboard load failed: '+e.message});
</script>
</body>
</html>"""
