// 只使用本地测试卡片，浏览器不访问闲鱼。需 Node.js、Playwright 和 Chromium。
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM || '/usr/bin/chromium'});
  try {
    const page = await browser.newPage();
    const card=(id,price,extra='')=>`<a href="/item?id=${id}&trace=abc" ${extra}>
      <div class="main-title--123">电脑 Air 13寸</div>
      <div class="main-price--abc"><span>¥</span><span>${price}</span></div>
      <div class="area--abc">杭州</div><span>20人想要</span></a>`;
    await page.route('**/*', r=>r.fulfill({contentType:'text/html; charset=utf-8',body:
      card(101,'4,900.25')+card(101,'4900')+card(102,'99','hidden')+card(103,'面议')+card(104,'2万')
      +'<a href="/item?id=105">平板电脑<br>￥800<br>￥900</a>'}));
    const code=fs.readFileSync('extension/collect.js','utf8')+'; collect()';
    await page.goto('https://www.goofish.com/search?q=test');
    const data=await page.evaluate(code);
    assert.deepEqual(data.items,[{id:'101',title:'电脑 Air 13寸',price:'4900.25',area:'杭州'}]);
    if(process.env.XY_FIXTURE)fs.writeFileSync(process.env.XY_FIXTURE,JSON.stringify(data.items));
    await page.goto('https://example.org/search?q=test');
    assert.ok((await page.evaluate(code)).error);
    console.log('DOM fixture passed');
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
