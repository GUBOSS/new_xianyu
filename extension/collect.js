// 注入函数必须自包含。只处理当前搜索页已渲染的内容，不主动请求数据。
function collect(embedded = false, fullPage = false) {
  if (location.origin !== 'https://www.goofish.com' || !/^\/search\/?$/.test(location.pathname))
    return {error: '请先打开闲鱼网页版搜索结果页'};

  const clean = (s, limit) => Array.from((s || '').replace(/[\p{C}\p{Z}]+/gu, ' ').trim()).slice(0, limit).join('');
  const visible = el => el.getClientRects().length && getComputedStyle(el).visibility === 'visible';
  const priceSelector = '[class^="number--"], [class*="money" i], [class*="price" i], [itemprop="price"], [class*="amount" i]';
  const titleSelector = '[class*="title" i], [class*="mainDesc" i], h3, h2';
  const areaSelector = '[class*="area" i], [class*="location" i], [class*="region" i]';
  const text = (el, selector) => [...el.querySelectorAll(selector)]
    .filter(visible).map(node => clean(node.innerText, 300)).find(Boolean) || '';

  // 只保留详情地址中的数字编号，不传递分享参数。
  function itemId(node) {
    const href = node.getAttribute('href');
    if (href) {
      let url;
      try { url = new URL(href, location.href); } catch { return null; }
      if (!['www.goofish.com', 'goofish.com'].includes(url.hostname)
          || !['http:', 'https:'].includes(url.protocol)) return null;
      const match = url.pathname.match(/^\/item(?:\/(\d+))?\/?$/);
      if (!match) return null;
      return match[1] || url.searchParams.get('id') || url.searchParams.get('itemId');
    }
    return node.getAttribute('data-item-id') || node.getAttribute('data-itemid');
  }

  // 有些版式把链接放在图片或透明覆盖层，商品文本在兄弟节点。
  // 只向上找包含同一编号的容器，避免错配相邻商品。
  function findCard(node, id) {
    let card = node;
    for (let i = 0; i < 4; i++) {
      const content = card.innerText || '';
      if ((card.querySelector(priceSelector) || /[¥￥]/.test(content))
          && (card.querySelector(titleSelector) || /[\p{L}]{2}/u.test(content)
              || card.querySelector('img[alt]'))) break;
      const parent = card.parentElement;
      if (!parent || parent === document.body || parent.childElementCount > 24) break;
      const links = parent.querySelectorAll(selector);
      if (links.length > 10 || [...links].some(link => {
        const other = itemId(link);
        return other && other !== id;
      })) break;
      card = parent;
    }
    return card;
  }

  const excluded = 's,del,strike,[class*="oldPrice" i],[class*="originalPrice" i],[class*="originPrice" i],[class*="priceOld" i]';
  const blocked = el => el.matches(excluded) || /^(old|origin|discount|deposit|shipping|want|freight|tag|badge|postage)/i.test(el.className)
      || getComputedStyle(el).textDecorationLine.includes('line-through');

  // 只拼接可见的价格文字。原价、运费、想要人数和标签不能混入金额。
  function priceText(root) {
    function parts(node) {
      if (node.nodeType === Node.TEXT_NODE) return node.data;
      if (node.nodeType !== Node.ELEMENT_NODE || blocked(node)
          || (!visible(node) && getComputedStyle(node).display !== 'contents')) return '';
      if (node !== root && /^(?:[\d.]+万?人想要|包邮|可小刀|含运费|刚刚发布)$/.test((node.innerText || '').trim())) return '';
      if (node.tagName === 'BR') return ' ';
      return [...node.childNodes].map(parts).join('');
    }
    return parts(root).normalize('NFKC').replace(/[\p{C}]/gu,'').trim()
      .replace(/\s*([.,])\s*/g,'$1');
  }

  function parseAmount(value) {
    const m = value.match(/^(?:现价|售价|到手价)?\s*[¥￥]?\s*(\d{1,9}|\d{1,3}(?:,\d{3})+)(\.\d{1,2})?\s*(万|千)?\s*元?\s*(?:包邮|含运费)?$/);
    if (!m) return '';
    const whole = m[1].replace(/,/g,'');
    const fraction = m[2] || '';
    if (!m[3]) return whole + fraction;
    const cents = Number(whole) * 100 + Number(fraction.slice(1).padEnd(2,'0'));
    return String(cents * (m[3] === '万' ? 100 : 10));
  }

  function priceOf(card) {
    const prices = new Set();
    const nodes = [...card.querySelectorAll(priceSelector)].filter(visible);
    for (const node of nodes) {
      if (node.closest(excluded) || blocked(node)) continue;
      const parent = node.parentElement?.closest(priceSelector);
      if (parent && card.contains(parent) && !blocked(parent)) continue;
      let raw = priceText(node);
      const sibling = node.nextSibling;
      const suffix = sibling?.nodeType === Node.TEXT_NODE ? sibling.data.trim()
        : sibling && visible(sibling) ? clean(sibling.innerText, 30) : '';
      if (/^(?:万|千)元?(?:起)?$|^元起$|^起$/.test(suffix)) raw += suffix;
      if (/^\d+\s*人想要$/.test(raw) || /^(人想要|人看过|人付款)$/.test(suffix)) continue;
      if (/面议|起售|[0-9]\s*(?:万|千|元)?起|[0-9]\s*[-~至]/.test(raw)) return '';
      const amount = parseAmount(raw);
      if (amount) {
        prices.add(amount);
        continue;
      }
      // 外层价格栏可能还包含地点或徽标，优先取独立的金额子树。
      const leaves = [...node.children].filter(el => visible(el) && !blocked(el)
        && !/decimal|fraction|symbol|unit/i.test(el.className));
      const candidates = leaves.map(priceText).filter(s=>!/^\./.test(s)).map(parseAmount).filter(Boolean);
      if (candidates.length === 1 && !/\d\s*\.\d|\d\s*[万千]/.test(raw)) prices.add(candidates[0]);
    }
    if (prices.size) return prices.size === 1 ? [...prices][0] : '';
    if (card.querySelector(excluded) || nodes.some(blocked)) return '';
    const raw = (card.innerText || '').normalize('NFKC').replace(/\s*([.,])\s*/g,'$1');
    if (/面议|[0-9]\s*(?:万|千|元)?起|[0-9]\s*[-~至]\s*¥?\d/.test(raw)) return '';
    const found = raw.match(/¥\s*\d+(?:,\d{3})*(?:\.\d{1,2})?(?:\s*[万千])?(?![0-9.,]|\s*[万千])/g);
    return found?.length === 1 ? parseAmount(found[0]) : '';
  }

  const selector = 'a[href],[data-item-id],[data-itemid]';
  const nodes = document.querySelectorAll(selector);
  const entries = new Map();
  const missed = new Map();
  const areas = new Map();
  const previous = globalThis.xyPriceEditor;
  const current = previous?.host.isConnected && previous.page === location.href;
  let priceNodes = 0;
  const ids = new Set();
  let missingTitle = 0, missingPrice = 0;
  for (const node of nodes) {
    const id = itemId(node);
    if (!/^\d{1,30}$/.test(id || '') || entries.has(id) || node.closest('[hidden]')) continue;
    if (!visible(node) && getComputedStyle(node).display !== 'contents') continue;
    ids.add(id);
    const card = findCard(node, id);
    if (fullPage) areas.set(id, clean(text(card, areaSelector), 40));
    const lines = (card.innerText || '').split(/\n+/).map(s => s.trim());
    const title = clean(text(card, titleSelector) || node.getAttribute('title')
      || lines.find(s => s.length >= 2 && !/[¥￥]|想要|包邮$|^[\d.,]+$/.test(s))
      || card.querySelector('img[alt]')?.alt, 300);
    if (!title) { missingTitle++; continue; }
    const manual = !embedded && current && previous.fields.get(id)?.value.trim();
    const price = manual || priceOf(card);
    if (!/^\d{1,9}(?:\.\d{1,2})?$/.test(price) || Number(price) === 0) {
      missingPrice++;
      if (card.querySelector(priceSelector)) priceNodes++;
      if (fullPage || missed.size < 200) missed.set(id, title);
      continue;
    }
    entries.set(id, {id, title, price, area:clean(text(card, areaSelector), 40)});
    if (!fullPage && entries.size === 200) break;
  }
  // 自动解析全部失败时，仅在当前页面允许用户核对并填写看得见的报价。
  // 不跨导航存储，不自动发送；下次点击时重新校验页面商品编号。
  if (!embedded && !entries.size && missed.size && !current) {
    previous?.host.remove();
    const host = document.createElement('div');
    const panel = host.attachShadow({mode:'closed'});
    const fields = new Map();
    globalThis.xyPriceEditor = {host, fields, page:location.href};
    const el = (tag, content, parent = panel) => {
      const element = document.createElement(tag);
      element.textContent = content;
      parent.appendChild(element);
      return element;
    };
    el('style', `
      :host {all:initial; position:fixed; right:16px; bottom:22px; z-index:2147483646;
        width:min(380px,90vw); max-height:55vh; overflow:auto; border:1px solid #89b3ad;
        background:white; color:#153e3a; border-radius:12px; box-shadow:0 4px 24px #0002;
        font:14px/1.5 system-ui; padding:16px;}
      label {display:flex; align-items:center; gap:10px; border-top:1px solid #ddd; padding:8px 0;}
      span {flex:1; overflow-wrap:anywhere;} input {width:85px; padding:6px;}
      button {float:right; cursor:pointer; border:none; background:#eee; padding:5px 10px;}
    `);
    el('button','关闭').onclick = () => { host.remove(); delete globalThis.xyPriceEditor; };
    el('strong','闲鱼助手 · 核对标价');
    el('p','未读到明确标价。可只填感兴趣的商品（单位元），再点击扩展图标发送。空白跳过。');
    for (const [id, title] of missed) {
      const label = el('label','');
      el('span',title,label);
      const input = el('input','',label);
      input.placeholder = '价格（元）';
      input.inputMode = 'decimal';
      input.maxLength = 12;
      input.autocomplete = 'off';
      fields.set(id,input);
    }
    document.body.appendChild(host);
  }
  if (entries.size || !missed.size) {
    previous?.host.remove();
    delete globalThis.xyPriceEditor;
  }
  // 后台全页扫描保留可识别编号；无可靠标价时不猜测、不触发价格提醒。
  if (fullPage) {
    for (const id of ids) {
      if (!entries.has(id)) entries.set(id,{id,title:missed.get(id) || '标题待核',price:null,area:areas.get(id) || ''});
    }
  }
  const error = entries.size ? '' : '未识别商品 · 候选节点 ' + nodes.length + '，有效编号 ' + ids.size
    + '，缺标题 ' + missingTitle + '，价格不明确 ' + missingPrice + '，含价格节点 ' + priceNodes;
  return {items:[...entries.values()], skipped:ids.size - entries.size, error};
}
