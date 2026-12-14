// 内置网页专用。只使用搜索页中可见、可以操作的分页控件。
function inspectSearch(advance, expected) {
  if (location.origin !== 'https://www.goofish.com' || !/^\/search\/?$/.test(location.pathname))
    return {blocked:true};
  const visible = el => el && el.getClientRects().length
    && getComputedStyle(el).visibility === 'visible' && getComputedStyle(el).opacity !== '0';
  const shown = selector => [...document.querySelectorAll(selector)].filter(visible);
  const content = document.body?.innerText || '';
  if (shown('iframe[src*="captcha" i],iframe[src*="login" i],[role="dialog"] input[type="password"],[class*="captcha" i]').length
      || /访问过于频繁|操作太频繁|访问受限|访问被拒绝|请完成安全验证|滑动.*验证|请先登录|登录后(继续|查看|浏览)|账号存在风险|验证后继续|请登录后重试|请稍后再试|请求过于频繁|扫码登录|验证码登录|当前访问存在风险|安全校验|人机验证/.test(content))
    return {blocked:true};

  const disabled = el => !el || !visible(el) || !!el.closest(':disabled,[aria-disabled="true"],[class*="disabled" i]')
    || getComputedStyle(el).pointerEvents === 'none';
  const label = el => (el.innerText || '').trim().replace(/\s+/g,'');
  const inCard = el => el.closest('a[href*="/item"],[data-item-id],[data-itemid]');
  const arrows = shown('a,button,[role="button"],[aria-label],[title],[class*="next" i]');
  let next = arrows.find(el => !inCard(el) && (el.rel === 'next'
    || [el.title,el.getAttribute('aria-label'),label(el)].some(t=>/^(下一页|下页|next( page)?)$/i.test(t || ''))
    || /(?:pagination|pager|page)[-_]*next/i.test(el.className)));
  // 搜索栏常用无文字箭头，页码在两个按钮中间，例如「‹ 1/50 ›」。
  const arrow = el => visible(el) && (el.matches('button,a,[role="button"],[class*="arrow" i],[class*="next" i]')
    || el.querySelector('svg,img,button') || /^[›>→》]$/.test(label(el)));
  let index = 0, total = 0;
  for (const el of shown('[class*="pagin" i],[class*="pager" i],[class*="page" i],nav,span,div')) {
    if (inCard(el) || el.childElementCount > 6) continue;
    const match = (el.textContent || '').replace(/\s/g,'').match(/^(\d{1,5})[／/](\d{1,5})$/);
    if (!match || +match[1]<1 || +match[1]>+match[2]) continue;
    const isPager = el.closest('[class*="pag" i],nav');
    const right = el.previousElementSibling && el.nextElementSibling;
    if (!isPager && !arrow(right)) continue;
    index = +match[1]; total = +match[2];
    if (arrow(right)) next = right;
    else if (isPager && el.childElementCount >= 3 && arrow(el.lastElementChild)) next = el.lastElementChild;
    if (next) break;
  }
  if (!index) {
    const active = shown('[aria-current="page"],[class*="pagination" i] [class*="active" i]')
      .find(el => /^\d+$/.test(label(el)));
    if (active) {
      index = Number(label(active));
      // 数字页签也可以作为下一页入口，但只在同一分页栏内使用相邻页。
      const pager = active.closest('nav,[class*="pagin" i],[class*="pager" i]');
      if (!next && pager) next = arrows.find(el => pager.contains(el) && label(el)===String(index+1));
    }
  }
  const more = total ? index < total : !!next && !disabled(next);
  if (advance) {
    if (!more || disabled(next) || (index && index !== expected) || inCard(next)) return {stalled:true};
    const link = next.closest('a[href]');
    if (link && (link.origin !== location.origin || !/^\/search\/?$/.test(link.pathname))) return {stalled:true};
    next.click();
    return {clicked:true};
  }
  const data = collect(true, true);
  const empty = /没有找到相关|没有搜索到|没有符合条件|暂无相关|未找到相关|暂无商品/.test(content);
  return {items:data.items || [], index, total, more, empty, stalled: more && disabled(next)};
}
