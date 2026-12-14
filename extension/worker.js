importScripts('collect.js');

async function sendPage(tab) {
  const target = {tabId: tab.id};
  if (!/^https:\/\/www\.goofish\.com\/search(?:[/?#]|$)/.test(tab.url || ''))
    return {error:'请在闲鱼网页版搜索结果页点击扩展'};
  const [page] = await chrome.scripting.executeScript({target,func:collect});
  const data = page?.result;
  if (!data?.items?.length)
    return {error:data?.error || '没有识别到商品，请检查登录状态、页面加载和商品价格'};
  const response = await fetch('http://127.0.0.1:38471/items', {
    method:'POST', headers:{'Content-Type':'application/json'}, credentials:'omit',
    redirect:'error', signal:AbortSignal.timeout(10000), body:JSON.stringify(data.items)
  });
  if (!response.ok) return {error:'助手拒绝接收，请检查网页任务及运行日志'};
  const {count} = await response.json();
  return {count, message:'识别 '+data.items.length+' 件，关键词匹配 '+count+' 件，跳过 '+data.skipped+' 张卡片'};
}

chrome.action.onClicked.addListener(async tab => {
  const tabId = tab.id;
  const result = await sendPage(tab).catch(() => ({error:'请启动桌面助手的「闲鱼网页」任务，再点一次扩展'}));
  const title = result.error || result.message;
  await chrome.action.setTitle({tabId,title});
  await chrome.action.setBadgeBackgroundColor({tabId,color:result.error?'#be493c':'#087c70'});
  await chrome.action.setBadgeText({tabId,text:result.error?'!':String(result.count)});
  if (tab.url?.startsWith('https://www.goofish.com/')) {
    await chrome.scripting.executeScript({target:{tabId},args:[title],func:message=>{
      const box=document.createElement('div');
      box.textContent='闲鱼助手 · '+message;
      box.style.cssText='position:fixed;top:24px;right:20px;z-index:2147483647;background:#153e3a;color:white;padding:14px 20px;border-radius:10px;font:15px sans-serif;pointer-events:none';
      document.body.appendChild(box);
      setTimeout(()=>box.remove(),5000);
    }}).catch(()=>{});
  }
});
