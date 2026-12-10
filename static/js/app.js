(() => {
  const rows = document.getElementById('lineRows');
  const selectOptionCache = new WeakMap();
  // Live search in each invoice item selector: typing "t" shows every matching item.
  rows?.addEventListener('input', e => {
    if (!e.target.classList.contains('item-search')) return;
    const row=e.target.closest('tr');
    const select=row.querySelector('.item-select');
    const q=e.target.value.trim().toLowerCase();
    const current=select.value;
    if(!selectOptionCache.has(select)) selectOptionCache.set(select,[...select.options].filter(o=>o.value).map(o=>o.cloneNode(true)));
    const all=selectOptionCache.get(select);
    select.innerHTML='<option value="">Choose item / Manual item</option>';
    all.filter(o=>{
      const hay=(o.dataset.search || (o.dataset.name+' '+o.dataset.hsn+' '+o.textContent)).toLowerCase();
      return !q || hay.includes(q);
    }).forEach(o=>select.appendChild(o));
    if(current && [...select.options].some(o=>o.value===current)) select.value=current;
    select.size = q ? Math.min(Math.max(select.options.length,2),6) : 1;
    if(q && select.options.length===2){select.selectedIndex=1;select.dispatchEvent(new Event('change',{bubbles:true}));}
  });
  rows?.addEventListener('focusout', e => {
    if(e.target.classList.contains('item-search')){
      const select=e.target.closest('tr').querySelector('.item-select');
      select.size=1;
    }
  });
  // Customer picker search
  const partySearch=document.getElementById('partySearch');
  const partySelect=document.getElementById('partySelect');
  partySearch?.addEventListener('input',()=>{
    const q=partySearch.value.trim().toLowerCase(), current=partySelect.value;
    if(!selectOptionCache.has(partySelect)) selectOptionCache.set(partySelect,[...partySelect.options].slice(1).map(o=>o.cloneNode(true)));
    const all=selectOptionCache.get(partySelect);
    partySelect.innerHTML='<option value="">-- Walk-in / manual --</option>';
    all.filter(o=>(o.textContent+' '+o.dataset.phone).toLowerCase().includes(q)).forEach(o=>partySelect.appendChild(o));
    if(current && [...partySelect.options].some(o=>o.value===current)) partySelect.value=current;
    partySelect.size=q?Math.min(Math.max(partySelect.options.length,2),6):1;
    if(q && partySelect.options.length===2){partySelect.selectedIndex=1;partySelect.dispatchEvent(new Event('change',{bubbles:true}));}
  });
  const money = n => (Number.isFinite(n) ? n : 0).toFixed(2);
  function recalcRow(row) {
    const qty = Math.max(0, parseInt(row.querySelector('.qty-field')?.value || '0', 10) || 0);
    const rate = Math.max(0, parseFloat(row.querySelector('.rate-field')?.value || '0') || 0);
    const tax = Math.max(0, parseFloat(row.querySelector('.tax-field')?.value || '0') || 0);
    const discount = Math.max(0, parseFloat(row.querySelector('.discount-field')?.value || '0') || 0);
    const basic = qty * rate / (1 + tax / 100);
    const discountAmount = basic * discount / 100;
    row.querySelector('.basic-field').value = money(basic);
    row.querySelector('.discount-amt-field').value = money(discountAmount);
  }
  function recalcAll() { rows?.querySelectorAll('tr').forEach(recalcRow); }
  function cleanQty(input) { input.value = input.value.replace(/[^0-9]/g, ''); }
  rows?.addEventListener('input', e => {
    if (e.target.classList.contains('qty-field')) cleanQty(e.target);
    if (e.target.closest('tr')) recalcRow(e.target.closest('tr'));
  });
  rows?.addEventListener('change', e => {
    if (!e.target.classList.contains('item-select')) return;
    const row = e.target.closest('tr');
    const option = e.target.selectedOptions[0];
    // Keep the user's typed search query intact so typing 't', then 'tn',
    // continues filtering instead of replacing the query with the item name.
    row.querySelector('[name="line_item_id[]"]').value = option.value || '';
    if (option.value) {
      row.querySelector('[name="line_name[]"]').value = option.dataset.name || '';
      row.querySelector('[name="line_hsn[]"]').value = option.dataset.hsn || '';
      const unitInput = row.querySelector('[name="line_unit[]"]');
      if (unitInput) unitInput.value = option.dataset.unit || 'Pcs';
      row.querySelector('.rate-field').value = option.dataset.price || '0';
      row.querySelector('.tax-field').value = option.dataset.gst || '18';
      recalcRow(row);
    }
  });
  document.getElementById('addLine')?.addEventListener('click', () => {
    const tr = document.createElement('tr');
    const itemCell = document.createElement('td');
    const itemSearch=document.createElement('input'); itemSearch.type='search'; itemSearch.className='item-search'; itemSearch.placeholder='Search item / HSN...'; itemSearch.autocomplete='off';
    const sourceSelect=rows.querySelector('.item-select');
    const itemSelect = sourceSelect?.cloneNode(true) || document.createElement('select');
    itemSelect.className = 'item-select'; itemSelect.selectedIndex = 0; itemSelect.size=1;
    if(sourceSelect && selectOptionCache.has(sourceSelect)){
      itemSelect.innerHTML='<option value="">Choose item / Manual item</option>';
      selectOptionCache.get(sourceSelect).forEach(o=>itemSelect.appendChild(o.cloneNode(true)));
    }
    selectOptionCache.set(itemSelect,[...itemSelect.options].filter(o=>o.value).map(o=>o.cloneNode(true)));
    const itemId = document.createElement('input'); itemId.type = 'hidden'; itemId.name = 'line_item_id[]';
    const unit = document.createElement('input'); unit.type = 'hidden'; unit.name = 'line_unit[]'; unit.value = 'Pcs';
    const name = document.createElement('input'); name.name = 'line_name[]'; name.required = true;
    itemCell.append(itemSearch, itemSelect, itemId, unit, name);
    const cell = (html) => { const td=document.createElement('td'); td.innerHTML=html; return td; };
    tr.append(itemCell,
      cell('<input name="line_hsn[]">'),
      cell('<input class="qty-field" name="line_qty[]" type="text" inputmode="numeric" pattern="[0-9]*" value="1" required>'),
      cell('<input class="rate-field" name="line_price[]" type="text" inputmode="decimal" value="0">'),
      cell('<input class="basic-field" type="text" value="0.00" readonly>'),
      cell('<input class="discount-field" name="line_discount[]" type="text" inputmode="decimal" value="0">'),
      cell('<input class="discount-amt-field" type="text" value="0.00" readonly>'),
      cell('<input class="tax-field" name="line_gst[]" type="text" inputmode="decimal" value="18">'),
      cell('<button type="button" class="remove btn danger">×</button>'));
    rows.appendChild(tr); recalcRow(tr);
  });
  document.addEventListener('click', e => {
    if (e.target.classList.contains('remove')) {
      const all = rows.querySelectorAll('tr');
      if (all.length > 1) { e.target.closest('tr').remove(); }
    }
  });
  document.getElementById('partySelect')?.addEventListener('change', e => {
    const o = e.target.selectedOptions[0]; if (!o.value) return;
    for (const [id, key] of [['partyName','name'],['partyPhone','phone'],['partyAddress','address'],['partyGstin','gstin'],['partyState','state'],['partyCode','code']]) document.getElementById(id).value = o.dataset[key] || '';
  });
  function updateInvoiceNumber() {
    const series = (document.getElementById('invoiceSeries')?.value || 'MP/B').trim().replace(/\/+$/, '');
    const dateValue = document.getElementById('invoiceDate')?.value;
    let fy = '';
    if (dateValue) { const d = new Date(dateValue + 'T00:00:00'); const y = d.getFullYear(); const start = d.getMonth() >= 3 ? y : y - 1; fy = String(start).slice(-2) + '-' + String(start + 1).slice(-2); }
    const no = (document.getElementById('billNo')?.value || '').replace(/[^0-9]/g, '');
    document.getElementById('fullInvoiceNo').value = series + '/' + fy + '/' + String(no || '0').padStart(4, '0');
  }
  ['invoiceSeries','invoiceDate','billNo'].forEach(id => document.getElementById(id)?.addEventListener('input', updateInvoiceNumber));
  recalcAll(); updateInvoiceNumber();
})();
