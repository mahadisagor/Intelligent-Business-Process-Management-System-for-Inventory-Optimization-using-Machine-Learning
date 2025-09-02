document.addEventListener('DOMContentLoaded', () => {
  let products = [];
  let selectedCode = null;
  const charts = {};
  const state = { rows: [], onlyAtRisk: false };

  function showEmptyState(){
    const canvas = document.getElementById('forecastChart');
    if(canvas){
      const ctx = canvas.getContext('2d');
      ctx.clearRect(0,0,canvas.width,canvas.height);
      ctx.font = '16px sans-serif';
      ctx.fillText('No forecast',10,20);
    }
  }

  function baseFetch(url, opts={}){
    const sep = url.includes('?') ? '&' : '?';
    return fetch(`${url}${sep}t=${Date.now()}`, {...opts, cache:'no-store'});
  }

  function renderLineChart(canvasId, dates, values, label){
    if(charts[canvasId]) charts[canvasId].destroy();
    const ctx = document.getElementById(canvasId).getContext('2d');
    const lbls = dates && dates.length ? dates : [''];
    const vals = values && values.length ? values : [0];
    charts[canvasId] = new Chart(ctx, {
      type: 'line',
      data: { labels: lbls, datasets: [{ label, data: vals, borderWidth: 2, pointRadius: 0, tension: 0.2 }]},
      options: {
        maintainAspectRatio: false,
        responsive: true,
        interaction: { mode: 'nearest', axis: 'x', intersect: false },
        plugins: {
          tooltip: { enabled: true },
          legend: { display: true, labels: { usePointStyle: true } }
        },
        scales: { y: { beginAtZero: true } }
      }
    });
  }

  // tab navigation
  const links = document.querySelectorAll('.tab-link');
  function showTab(name){
    links.forEach(l => l.classList.toggle('active', l.dataset.tab===name));
    document.querySelectorAll('.tab-content').forEach(sec => sec.classList.toggle('visible', sec.id===`tab-${name}`));
    if((name==='sales' || name==='forecast') && selectedCode) refreshCharts();
    if(name==='inventory') loadInventory();
    if(name==='recommendations') loadRecommendations();
    if(name==='alerts') loadAlerts();
  }
  links.forEach(l => l.addEventListener('click', e => {e.preventDefault(); showTab(l.dataset.tab);}));

  const productSelect = document.getElementById('productSelect');

  function loadProducts(){
    if(!productSelect) return;
    baseFetch('/api/products').then(r=>r.json()).then(list=>{
      products = list;
      productSelect.innerHTML='';
      list.forEach(p=>{
        const opt=document.createElement('option');
        const name = p.name && p.name !== 'nan' ? p.name : '';
        opt.value=p.code;
        opt.textContent=name?`${p.code} — ${name}`:p.code;
        productSelect.appendChild(opt);
      });
      if(list.length){
        selectedCode = list[0].code;
        productSelect.value = selectedCode;
        loadSnapshot(selectedCode);
      } else {
        selectedCode = null;
      }
      refreshCharts();
      loadInventory();
      loadRecommendations();
      loadAlerts();
    });
  }

  if(productSelect){
    productSelect.addEventListener('change', e=>{
      selectedCode = e.target.value;
      loadSnapshot(selectedCode);
      refreshCharts();
    });
  }
  const leadTimeInput = document.getElementById('leadTime');
  const serviceLevelInput = document.getElementById('serviceLevel');
  const lookbackDaysInput = document.getElementById('lookbackDays');

  function recalcSafetyStock({silent=false}={}){
    if(!selectedCode) return;
    const sl = parseFloat(serviceLevelInput && serviceLevelInput.value ? serviceLevelInput.value : '95');
    const window = parseInt(lookbackDaysInput && lookbackDaysInput.value ? lookbackDaysInput.value : '56', 10);
    baseFetch(`/api/product/${selectedCode}/safety_stock/calc?sl=${encodeURIComponent(sl)}&window=${encodeURIComponent(window)}`)
      .then(r=>r.json()).then(resp=>{
        if(resp && typeof resp.safety_stock !== 'undefined'){
          return baseFetch(`/api/product/${selectedCode}/safety_stock`, {
            method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ safety_stock: resp.safety_stock })
          }).then(r=>r.json());
        }
        return { ok: false };
      }).then(resp=>{
        if(resp && resp.ok){
          if(!silent) alert(`Safety Stock updated to ${resp.safety_stock}`);
          loadSnapshot(selectedCode);
          loadInventory();
          loadRecommendations();
          loadAlerts();
        }
      });
  }

  if(leadTimeInput){
    // Persist lead time changes to backend and refresh, then auto-recalc safety stock
    leadTimeInput.addEventListener('change', ()=>{
      if(!selectedCode) return;
      const val = parseInt(leadTimeInput.value, 10);
      if(isNaN(val) || val < 0) return;
      baseFetch(`/api/product/${selectedCode}/lead_time`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ lead_time: val })
      }).then(r=>r.json()).then(resp=>{
        if(resp && resp.ok){
          recalcSafetyStock({silent:true});
          loadSnapshot(selectedCode);
          loadInventory();
          loadRecommendations();
          loadAlerts();
          refreshCharts();
        }
      });
    });
  }

  function loadSnapshot(pid){
    baseFetch(`/api/product/${pid}/snapshot`).then(r=>r.json()).then(data => {
      const header=document.getElementById('productHeader');
      const name = data.product_name && data.product_name !== 'nan' ? data.product_name : '';
      header.textContent = name?`${data.product} — ${name}`:data.product;
      document.getElementById('snapshotInfo').textContent = `Stock ${data.current_stock}, ROP ${data.reorder_point}, Recommend ${data.recommended_order_qty}`;
      if(leadTimeInput && typeof data.lead_time !== 'undefined' && data.lead_time !== null){
        leadTimeInput.value = data.lead_time;
      }
      loadTransactions(pid);
      refreshCharts();
    });
  }

  function loadSalesSeries(){
    if(!selectedCode) return;
    baseFetch(`/api/sales?product=${selectedCode}`).then(r=>r.json()).then(series => {
      renderLineChart('salesChart', series.dates || [], series.values || [], 'Sales');
    });
  }

  function loadForecastSeries(){
    if(!selectedCode) return;
    baseFetch(`/api/forecast?product=${selectedCode}&method=stats`).then(r=>r.json()).then(({series})=>{
      const canvasId='forecastChart';
      if(charts[canvasId]) charts[canvasId].destroy();
      if(!series || series.length===0){
        showEmptyState();
        return;
      }
      const labels = series.map(p=>p.date);
      const data = series.map(p=>p.forecast);
      const ctx = document.getElementById(canvasId).getContext('2d');
      charts[canvasId] = new Chart(ctx, {
        type: 'line',
        data: { labels, datasets: [{ label: 'Forecast', data, borderWidth: 2, pointRadius: 0 }] },
        options: {
          responsive:true,
          interaction:{mode:'nearest',axis:'x',intersect:false},
          plugins:{ tooltip:{enabled:true}, legend:{display:true,labels:{usePointStyle:true}} }
        }
      });
    });
  }

  function refreshCharts(){
    loadSalesSeries();
    loadForecastSeries();
  }

  baseFetch('/health').then(r=>r.json()).then(h=>{
    if(!h.ready){
      const msg=document.getElementById('notReady');
      if(msg) msg.style.display='block';
      document.querySelectorAll('.tab-link').forEach(l=>{
        if(l.dataset.tab!=='settings'){l.style.pointerEvents='none';l.style.opacity='0.5';}
      });
      showTab('settings');
      return;
    }
    loadProducts();
  });

  function sendAction(action, qty){
    if(!productSelect) return;
    const pid = productSelect.value;
    baseFetch(`/api/action/${action}`,{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({product:pid, qty:qty})
    }).then(r=>r.json()).then(resp=>{
      if(resp.ok){loadSnapshot(pid);loadInventory();loadRecommendations();loadAlerts();}
      else alert(resp.error||'error');
    });
  }

  const sellBtn = document.getElementById('sellBtn');
  if (sellBtn) {
    sellBtn.addEventListener('click',()=>{
      const q=parseInt(document.getElementById('sellQty').value,10); if(isNaN(q)||q<0) return; sendAction('sell',q);
    });
  }
  const restockBtn = document.getElementById('restockBtn');
  if (restockBtn) {
    restockBtn.addEventListener('click',()=>{
      const q=parseInt(document.getElementById('restockQty').value,10); if(isNaN(q)||q<0) return; sendAction('restock',q);
    });
  }
  // Set initial removed

  function loadInventory(){
    baseFetch('/api/inventory').then(r=>r.json()).then(rows=>{
      const tbody=document.querySelector('#inventoryTable tbody'); tbody.innerHTML='';
      rows.forEach(r=>{
        const tr=document.createElement('tr');
        const name = r.product_name && r.product_name !== 'nan' ? r.product_name : '';
        const ropRounded = Math.round(Number(r.rop) || 0);
        tr.innerHTML=`<td>${r.product}</td><td>${name}</td><td>${r.current_stock}</td><td>${r.safety_stock}</td><td>${ropRounded}</td><td>${r.recommended}</td>`;
        tbody.appendChild(tr);
      });
    });
  }

  function renderTable(rows){
    const tbody=document.querySelector('#recsTable tbody');
    if(!tbody) return;
    tbody.innerHTML='';
    rows.forEach(r=>{
      const tr=document.createElement('tr');
      const name = r.name && r.name !== 'nan' ? r.name : '';
      const atRisk = r.at_risk ? 'Yes' : 'No';
      tr.innerHTML=`<td>${r.code}</td><td>${name}</td><td>${r.current_stock}</td><td>${Math.round(r.rop)}</td><td>${r.recommended}</td><td>${atRisk}</td>`;
      tbody.appendChild(tr);
    });
  }

  function loadRecommendations(){
    baseFetch('/api/recommendations').then(r=>r.json()).then(rows=>{
      state.rows = Array.isArray(rows) ? rows : [];
      renderTable(state.onlyAtRisk ? state.rows.filter(r=>r.at_risk===true) : state.rows);
    });
  }
  const onlyAtRisk = document.getElementById('onlyAtRisk');
  if (onlyAtRisk) {
    onlyAtRisk.addEventListener('change', e=>{
      state.onlyAtRisk = e.target.checked;
      renderTable(state.onlyAtRisk ? state.rows.filter(r=>r.at_risk===true) : state.rows);
    });
  }

  function loadAlerts(){
    baseFetch('/api/alerts').then(r=>r.json()).then(rows=>{
      const ul=document.getElementById('alertsList'); ul.innerHTML='';
      rows.forEach(r=>{
        const name = r.product_name && r.product_name !== 'nan' ? r.product_name : '';
        const label=name?`${r.product} — ${name}`:r.product;
        const li=document.createElement('li');
        li.textContent=`${label}: ${r.message}`;
        ul.appendChild(li);
      });
    });
  }

  function loadTransactions(pid){
    baseFetch(`/api/activity?product=${pid}&limit=5`).then(r=>r.json()).then(rows=>{
      const ul=document.getElementById('activityList'); ul.innerHTML='';
      rows.forEach(r=>{const li=document.createElement('li'); li.textContent=`${r.ts}: ${r.action} ${r.qty}`; ul.appendChild(li);});
    });
  }

  // Export buttons
  const exportInventoryBtn = document.getElementById('exportInventoryBtn');
  if (exportInventoryBtn) exportInventoryBtn.addEventListener('click',()=>{window.location=`/api/inventory?download=1&t=${Date.now()}`;});
  const recalcSSBtn = document.getElementById('recalcSSBtn');
  if (recalcSSBtn) {
    recalcSSBtn.addEventListener('click', ()=>{ recalcSafetyStock({silent:false}); });
  }
  const exportRecsBtn = document.getElementById('exportRecsBtn');
  if (exportRecsBtn) exportRecsBtn.addEventListener('click',()=>{const atRisk=document.getElementById('onlyAtRisk').checked?'&only_at_risk=1':'';window.location=`/api/recommendations?download=1${atRisk}&t=${Date.now()}`;});
  const exportAlertsBtn = document.getElementById('exportAlertsBtn');
  if (exportAlertsBtn) exportAlertsBtn.addEventListener('click',()=>{window.location=`/api/recommendations?only_at_risk=1&download=1&t=${Date.now()}`;});

  // ---------------------------------------------------------------------
  // Upload wizard
  const wizard = document.getElementById('uploadWizard');
  if (wizard) {
    const fileInput = document.getElementById('fileInput');
    const btnInspect = document.getElementById('btnInspect');
    const btnProcess = document.getElementById('btnProcess');
    const inspectPanel = document.getElementById('inspectPanel');
    const mappingPanel = document.getElementById('mappingPanel');
    const statusPanel = document.getElementById('statusPanel');
    const successPanel = document.getElementById('successPanel');
    const errToast = document.getElementById('errToast');

    function showError(msg){
      errToast.textContent = msg;
      errToast.style.display = 'block';
    }

    const mapFields = ['date','product','quantity','product_name','current_stock','safety_stock','supplier_lead_time_days','holding_cost','ordering_cost','category','unit'];
    btnProcess.disabled = true;

    btnInspect.addEventListener('click', () => {
      const file = fileInput.files[0];
      if (!file) { showError('No file selected'); return; }
      const fd = new FormData();
      fd.append('file', file);
      fetch('/api/upload/inspect', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(resp => {
          if (!resp.ok) { showError(resp.error || 'inspect failed'); return; }
          mapFields.forEach(k => {
            const sel = document.getElementById('map_' + k);
            if (!sel) return;
            sel.innerHTML = '';
            if(['product_name','current_stock','safety_stock','supplier_lead_time_days','holding_cost','ordering_cost','category','unit'].includes(k)){
              const blank=document.createElement('option');
              blank.value=''; blank.textContent='(ignore)';
              sel.appendChild(blank);
            }
            resp.columns.forEach(c => {
              const o = document.createElement('option');
              o.value = c; o.textContent = c;
              if (resp.suggested_map && resp.suggested_map[k] === c) o.selected = true;
              sel.appendChild(o);
            });
          });
          inspectPanel.style.display = 'none';
          mappingPanel.style.display = '';
          btnProcess.disabled = false;
        })
        .catch(err => { console.log(err); showError('inspect failed'); });
    });

    btnProcess.addEventListener('click', () => {
      const file = fileInput.files[0];
      if (!file) { showError('No file selected'); return; }
      const mapping = {};
      mapFields.forEach(k => {
        const v = document.getElementById('map_' + k).value;
        if (v) mapping[k] = v;
      });
      const fd = new FormData();
      fd.append('file', file);
      fd.append('mapping', JSON.stringify(mapping));
      statusPanel.style.display = '';
      statusPanel.querySelector('#statusText').textContent = 'Processing...';
      fetch('/api/upload/process', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(resp => {
          statusPanel.style.display = 'none';
          if (!resp.ok) { showError(resp.error || 'process failed'); return; }
          successPanel.style.display = '';
          document.getElementById('successInfo').textContent = `Processed ${resp.products.length} products`;
          if (typeof loadProducts === 'function') { loadProducts(); }
          alert('Upload successful');
        })
        .catch(err => { statusPanel.style.display='none'; console.log(err); showError(err.message || String(err)); });
    });
  }
});
