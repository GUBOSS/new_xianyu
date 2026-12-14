// 仅由工具栏点击触发，在隔离环境读取已经渲染的商品卡片。
function collect() {
  if (location.origin !== 'https://www.goofish.com' || !/^\/search\/?$/.test(location.pathname))
    return {error: '请先打开闲鱼网页版搜索结果页'};
  const visible = el => el.getClientRects().length && getComputedStyle(el).visibility === 'visible';
  const clean = (s,limit) => Array.from(s.replace(/[\p{C}\p{Z}]+/gu,' ').trim()).slice(0,limit).join('');
  const entries = new Map();
  let skipped = 0;
  for (const card of document.querySelectorAll('a[href]')) {
    if (!URL.canParse(card.href,location.href)) continue;
    const url = new URL(card.href, location.href);
    const id = url.searchParams.get('id');
    if (url.origin !== location.origin || !/^\/item\/?$/.test(url.pathname)
        || !/^\d{1,30}$/.test(id || '') || !visible(card)) continue;
    if (entries.has(id)) continue;
    const lines = card.innerText.split(/\n+/).map(s => s.trim()).filter(Boolean);
    const text = selector => [...card.querySelectorAll(selector)].filter(visible)
      .map(e => e.innerText.replace(/\s+/g, ' ').trim()).find(Boolean) || '';
    const title = text('[class*="title" i], [class*="mainDesc" i], h3, h2')
      || lines.find(s => s.length > 2 && !/[¥￥]|想要|包邮$/.test(s)) || '';
    const area = text('[class*="area" i], [class*="location" i], [class*="region" i]');
    // 只接受带货币符号的明码价格，避免把想要人数、年份、划线价当成当前价。
    const priceNode = [...card.querySelectorAll('[class*="price" i]')].find(el =>
      visible(el) && !el.closest('del,s,strike') && !/old|origin|lineThrough/i.test(el.className)
      && /[¥￥]/.test(el.innerText));
    const priceText = priceNode ? priceNode.innerText.trim() : lines.join('\n');
    const numeric = priceText.match(/[¥￥]\s*([0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)(?![0-9.,万千])/g);
    if (!clean(title,300) || (!priceNode && card.querySelector('del,s,strike')) || /[0-9]\s*[万千]/.test(priceText) || numeric?.length !== 1 || /面议|[0-9]\s*起/.test(priceText)) {
      skipped++; continue;
    }
    const price = numeric[0].replace(/[¥￥,\s]/g, '');
    if (!/^\d{1,9}(?:\.\d{1,2})?$/.test(price) || Number(price) === 0) { skipped++; continue; }
    entries.set(id, {id,title:title.slice(0,300),price,area:area.slice(0,40)});
    if (entries.size === 200) break;
  }
  return {items:[...entries.values()],skipped};
}
