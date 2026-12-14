// 注入函数必须自包含。只在用户点击时处理当前搜索页已渲染的内容。
function collect() {
  if (location.origin !== 'https://www.goofish.com' || !/^\/search\/?$/.test(location.pathname))
    return {error: '请先打开闲鱼网页版搜索结果页'};

  const clean = (s, limit) => Array.from((s || '').replace(/[\p{C}\p{Z}]+/gu, ' ').trim()).slice(0, limit).join('');
  const visible = el => el.getClientRects().length && getComputedStyle(el).visibility === 'visible';
  const priceSelector = '[class*="price" i], [itemprop="price"], [class*="amount" i]';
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

  function priceOf(card) {
    // 货币符号可能是 CSS 图标；仅在明确的价格节点内接受无符号数字。
    const prices = new Set();
    const nodes = [...card.querySelectorAll(priceSelector)].filter(visible);
    const excluded = 's,del,strike,[class*="oldPrice" i],[class*="originalPrice" i],[class*="originPrice" i]';
    for (const node of nodes) {
      if (node.closest(excluded) || node.querySelector(excluded)
          || /old|origin|lineThrough|discount|deposit|shipping/i.test(node.className)
          || getComputedStyle(node).textDecorationLine.includes('line-through')) continue;
      const raw = (node.innerText || '').trim();
      if (/面议|起售|[0-9]\s*(万|千|起|元起)/.test(raw)) return '';
      // 独立小数、货币标识等子节点不单独作为价格。
      const outer = node.parentElement?.closest(priceSelector);
      if (outer && !outer.querySelector(excluded)
          && !/wrap|row|container|box/i.test(outer.className)) continue;
      if (/wrap|row|container|box/i.test(node.className) && node.querySelector(priceSelector)) continue;
      const value = raw.replace(/[\u200b-\u200f\ufeff]/g, '')
        .replace(/\s*([.,])\s*/g, '$1').replace(/\s+\d+\s*人想要.*$/s, '').trim();
      const m = value.match(/^(?:现价|售价|到手价)?\s*[¥￥]?\s*(\d{1,9}|\d{1,3}(?:,\d{3})+)(\.\d{1,2})?\s*元?\s*(?:包邮)?$/);
      if (m) prices.add(m[1].replace(/,/g, '') + (m[2] || ''));
    }
    if (prices.size) return prices.size === 1 ? [...prices][0] : '';
    if (card.querySelector(excluded) || nodes.some(n => /old|origin|deposit|shipping/i.test(n.className)
        || getComputedStyle(n).textDecorationLine.includes('line-through'))) return '';
    const raw = card.innerText || '';
    if (/面议|[0-9]\s*(?:元)?起/.test(raw)) return '';
    const found = [...raw.matchAll(/[¥￥]\s*(\d+(?:,\d{3})*(?:\.\d{1,2})?)(?![0-9.,]|\s*[万千])/g)];
    return found.length === 1 ? found[0][1].replace(/,/g, '') : '';
  }

  const selector = 'a[href],[data-item-id],[data-itemid]';
  const nodes = document.querySelectorAll(selector);
  const entries = new Map();
  const ids = new Set();
  let missingTitle = 0, missingPrice = 0;
  for (const node of nodes) {
    const id = itemId(node);
    if (!/^\d{1,30}$/.test(id || '') || entries.has(id) || node.closest('[hidden]')) continue;
    if (!visible(node) && getComputedStyle(node).display !== 'contents') continue;
    ids.add(id);
    const card = findCard(node, id);
    const lines = (card.innerText || '').split(/\n+/).map(s => s.trim());
    const title = clean(text(card, titleSelector) || node.getAttribute('title')
      || lines.find(s => s.length >= 2 && !/[¥￥]|想要|包邮$|^[\d.,]+$/.test(s))
      || card.querySelector('img[alt]')?.alt, 300);
    if (!title) { missingTitle++; continue; }
    const price = priceOf(card);
    if (!/^\d{1,9}(?:\.\d{1,2})?$/.test(price) || Number(price) === 0) { missingPrice++; continue; }
    entries.set(id, {id, title, price, area:clean(text(card, areaSelector), 40)});
    if (entries.size === 200) break;
  }
  const error = entries.size ? '' : '未识别商品 · 候选节点 ' + nodes.length + '，有效编号 ' + ids.size
    + '，缺标题 ' + missingTitle + '，价格不明确 ' + missingPrice;
  return {items:[...entries.values()], skipped:ids.size - entries.size, error};
}
