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
    await page.setContent(`
      <section>
        <article><a href="/item?id=200"><img alt="图片"></a>
          <h3>闪600 个人闲置</h3><div class="price--xyz"><span>12,800</span><span>.50</span></div></article>
        <a href="//goofish.com/item?itemId=201"><h3>闪600</h3>
          <span class="price--x">8800</span><s>￥9900</s></a>
        <div data-item-id="202"><h2>闪600 新款</h2><span class="amount">￥7600</span></div>
        <a href="/item/203"><h3>闪600 低配</h3><span class="price">4200 元</span></a>
        <a href="/item?id=204"><h3>闪600</h3><span>100人想要</span></a>
        <a href="/item?id=205"><h3>闪600</h3><del>￥8888</del></a>
        <a href="/item?id=206"><h3>闪600</h3><div class="price">2 万</div></a>
        <a href="https://example.org/item?id=207"><h3>其他来源</h3>￥555</a>
      </section>`);
    const results = await page.evaluate(code);
    assert.deepEqual(results.items.map(x=>[x.id,x.price]),[['200','12800.50'],['201','8800'],['202','7600'],['203','4200']]);
    assert.equal(results.skipped,3);
    await page.setContent('<a href="/item?id=900"><h3>闪600</h3>面议</a>');
    assert.match((await page.evaluate(code)).error,/有效编号 1.*价格不明确 1/);
    await page.goto('https://example.org/search?q=test');
    assert.ok((await page.evaluate(code)).error);
    console.log('DOM fixture passed');
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
