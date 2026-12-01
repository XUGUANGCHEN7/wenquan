(() => {
  const root = document.getElementById('hallmark-venue-preview');
  const source = JSON.parse(root.querySelector('.preview-source').textContent);
  const money = cents => (cents / 100).toFixed(2);
  function setView(view) {
    for (const app of root.querySelectorAll('.venue-app')) {
      app.querySelector('.view-merchants').hidden = view !== 'merchants';
      app.querySelector('.view-rooms').hidden = view !== 'rooms';
      for (const button of app.querySelectorAll('[data-view]')) {
        const current = button.dataset.view === view;
        button.classList.toggle('is-current', current);
        button.setAttribute('aria-pressed', String(current));
      }
    }
  }
  for (const app of root.querySelectorAll('.venue-app')) {
    let merchantId = source.merchants[0].id;
    let selectedProduct = '';
    const q = selector => app.querySelector(selector);
    const tell = message => { q('.interaction-result').textContent = message; };
    const productData = () => source.items.filter(item => item.merchant_id === merchantId);
    const localNotice = '仅为风格预览，未保存或提交任何业务数据。';
    for (const button of app.querySelectorAll('[data-view]')) button.addEventListener('click', () => setView(button.dataset.view));
    function editProduct(item) {
      selectedProduct = item?.id || '';
      q('.editor-heading').textContent = item ? '编辑商品' : '新增商品';
      q('.product-name').value = item?.name || '';
      q('.product-category').value = item?.category || '热销推荐';
      q('.product-price').value = item ? money(item.price_cents) : '0.00';
      q('.product-stock').value = item?.stock ?? 0;
      q('.unlimited-stock').checked = item ? item.stock === null : false;
      q('.product-stock').disabled = q('.unlimited-stock').checked;
      q('.product-image-url').value = item?.image_url || '';
      q('.product-available').checked = item ? !!item.available : true;
    }
    function renderProducts() {
      const list = q('.product-list');
      list.replaceChildren();
      const items = productData();
      if (!items.length) {
        const empty = document.createElement('p');
        empty.className = 'help-text';
        empty.textContent = '该商家暂无商品，可在下方新增。';
        list.append(empty);
      }
      for (const [index, item] of items.entries()) {
        const row = document.createElement('div');
        row.className = 'product-row';
        const photo = document.createElement('img');
        photo.src = source.images[item.image_url] || source.images[source.merchants[0].image_url];
        photo.alt = ''; photo.width = 48; photo.height = 48;
        const copy = document.createElement('div');
        const title = document.createElement('span');
        title.className = 'product-name-display'; title.textContent = item.name;
        const meta = document.createElement('span');
        meta.className = 'product-meta'; meta.textContent = `${item.category} / ¥${money(item.price_cents)} / ${item.stock === null ? '不限库存' : `库存 ${item.stock}`}`;
        copy.append(title, meta);
        const status = document.createElement('span');
        status.className = 'status settled'; status.textContent = item.available ? '可售' : '已下架';
        const controls = document.createElement('div'); controls.className = 'product-controls';
        for (const [label, mode] of [['上移', 'up'], ['下移', 'down'], ['编辑', 'edit'], ['删除', 'delete']]) {
          const button = document.createElement('button');
          button.type = 'button'; button.className = 'text-button'; button.textContent = label;
          button.setAttribute('aria-label', item.name + label);
          button.disabled = (mode === 'up' && index === 0) || (mode === 'down' && index === items.length - 1);
          button.addEventListener('click', () => {
            if (mode === 'edit') { editProduct(item); tell('已在下方载入商品信息，修改仅用于预览。'); }
            else tell(localNotice);
          });
          controls.append(button);
        }
        row.append(photo, copy, status, controls); list.append(row);
      }
      editProduct(items[0]);
    }
    function chooseMerchant(id) {
      const merchant = source.merchants.find(row => row.id === id);
      merchantId = id;
      q('.merchant-name').value = merchant.name;
      q('.merchant-description').value = merchant.description;
      q('.merchant-photo').src = source.images[merchant.image_url];
      q('.merchant-active').checked = !!merchant.active;
      q('.current-merchant').textContent = merchant.name;
      for (const button of app.querySelectorAll('.merchant-choice')) button.setAttribute('aria-pressed', String(button.dataset.merchant === id));
      renderProducts();
      q('.interaction-result').textContent = '';
    }
    for (const button of app.querySelectorAll('.merchant-choice')) button.addEventListener('click', () => chooseMerchant(button.dataset.merchant));
    q('.new-product').addEventListener('click', () => editProduct(null));
    q('.new-merchant').addEventListener('click', () => {
      q('.merchant-name').value = ''; q('.merchant-description').value = '';
      q('.merchant-active').checked = true;
      for (const button of app.querySelectorAll('.merchant-choice')) button.setAttribute('aria-pressed', 'false');
      tell('可预览填写新商家，保存不会写入后台。');
      q('.merchant-name').focus();
    });
    q('.unlimited-stock').addEventListener('change', () => { q('.product-stock').disabled = q('.unlimited-stock').checked; });
    q('.merchant-form').addEventListener('submit', event => { event.preventDefault(); tell(localNotice); });
    q('.product-form').addEventListener('submit', event => { event.preventDefault(); tell(localNotice); });
    q('.delete-merchant').addEventListener('click', () => tell(localNotice));
    for (const selector of ['.merchant-upload', '.product-upload']) q(selector).addEventListener('change', () => tell('图片仅作本地选择演示，未上传到后台。'));
    const selectedRoom = q('.room-select');
    const check = q('.confirm-check');
    function updateConfirm() {
      const start = q('.start-time').value, end = q('.end-time').value;
      const invalid = !start || !end || end <= start;
      q('.time-error').textContent = invalid ? '结束时间必须晚于开始时间。' : '';
      q('.confirm-private').disabled = invalid || !selectedRoom.value || !check.checked;
      q('.private-result').textContent = '';
    }
    selectedRoom.addEventListener('change', updateConfirm);
    check.addEventListener('change', updateConfirm);
    for (const selector of ['.start-time', '.end-time']) q(selector).addEventListener('change', () => {
      selectedRoom.value = ''; check.checked = false; updateConfirm();
    });
    q('.refresh-rooms').addEventListener('click', () => { selectedRoom.value = ''; check.checked = false; updateConfirm(); q('.private-result').textContent = '预览中已重置房间选择，未请求或修改后台。'; });
    q('.order-search').addEventListener('submit', event => { event.preventDefault(); selectedRoom.value = ''; check.checked = false; updateConfirm(); q('.private-result').textContent = '当前展示脱敏订单快照，未查询新的真实订单。'; });
    q('.confirm-private').addEventListener('click', () => { q('.private-result').textContent = '仅为风格预览，未核销订单或绑定房间。'; });
    for (const button of app.querySelectorAll('.preview-action')) button.addEventListener('click', () => {
      const region = button.closest('.maintenance-region, .purchase-region, .room-cell');
      if (!region) { q('.private-result').textContent = localNotice; return; }
      let result = region.querySelector('.action-result');
      if (!result) {
        result = document.createElement('p');
        result.className = 'action-result';
        result.setAttribute('role', 'status');
        result.setAttribute('aria-live', 'polite');
        region.append(result);
      }
      result.textContent = localNotice;
    });
    renderProducts(); updateConfirm();
  }
})();
