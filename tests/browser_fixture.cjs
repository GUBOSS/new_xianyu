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
      card(101,'4,900.25')+card(101,'4900')+card(102,'99','hidden')+card(103,'面议')+card(104,'2万起')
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
    assert.deepEqual(results.items.map(x=>[x.id,x.price]),[['200','12800.50'],['201','8800'],['202','7600'],['203','4200'],['206','20000']]);
    assert.equal(results.skipped,2);
    const batch = Array.from({length:30}, (_,i)=>`
      <a href="/item?id=${500+i}"><h3>闪600 2024款</h3>
        <div class="priceWrap--a"><span class="symbol">￥</span>
        <span class="number--b">${(1.5+i/100).toFixed(2)}</span><span>万</span><span>${i+1}人想要</span></div></a>`);
    await page.setContent(batch.join(''));
    const parsed = await page.evaluate(code);
    assert.equal(parsed.items.length,30);
    assert.equal(parsed.items[0].price,'15000');
    assert.equal(parsed.items[29].price,'17900');
    await page.setContent(`
      <a href="/item?id=801"><h3>闪600</h3><div class="price"><span>１８</span><span>８００</span><span>包邮</span><span>22人想要</span></div></a>
      <a href="/item?id=802"><h3>闪600</h3><div class="number--xxx">16800</div></a>
      <a href="/item?id=803"><h3>闪600</h3><div class="price"><span>￥1</span><span>.88万</span><del>21800</del></div></a>
      <a href="/item?id=804"><h3>闪600</h3><div class="price">12000-16000</div></a>
      <a href="/item?id=805"><h3>闪600</h3><div class="price">30人想要</div></a>
      <a href="/item?id=806"><h3>闪600</h3><span class="number--a">2.18</span><span>万</span></a>`);
    assert.deepEqual((await page.evaluate(code)).items.map(x=>x.price),['18800','16800','18800','21800']);
    await page.setContent('<a href="/item?id=900"><h3>闪600</h3>面议</a>');
    assert.match((await page.evaluate(code)).error,/有效编号 1.*价格不明确 1/);
    await page.evaluate(()=>{globalThis.xyPriceEditor.fields.get('900').value='19500'});
    assert.equal((await page.evaluate(code)).items[0].price,'19500');
    assert.equal(await page.evaluate(()=>!!globalThis.xyPriceEditor),false);
    const pager=fs.readFileSync('extension/collect.js','utf8')+'\n'+fs.readFileSync('extension/pager.js','utf8');
    const inspect=(advance=false, expected=0)=>page.evaluate(pager+'; inspectSearch('+advance+','+expected+')');
    await page.setContent(Array.from({length:220},(_,i)=>card(i,'1200')).join('')+card(220,'面议')+
      '<div class="search-pagination"><button disabled>‹</button><div><b>1</b>/50</div><button onclick="window.nextPage=true"><svg></svg></button></div>');
    const first=await inspect();
    assert.equal(first.items.length,221);
    assert.equal(first.items[220].price,null);
    assert.equal(first.items[220].area,'杭州');
    assert.deepEqual([first.index,first.total,first.more,first.stalled],[1,50,true,false]);
    assert.ok((await inspect(true,2)).stalled);
    assert.ok((await inspect(true,1)).clicked);
    assert.equal(await page.evaluate(()=>window.nextPage),true);
    await page.setContent(card(1,'1000')+'<nav><button>‹</button><span>2/3</span><button disabled>›</button></nav>');
    assert.ok((await inspect()).stalled);
    assert.ok((await inspect(true,2)).stalled);
    await page.setContent(card(1,'1000')+'<div class="pager"><span>3/3</span><button disabled>下一页</button></div>');
    assert.equal((await inspect()).more,false);
    await page.setContent('<p>暂无相关商品</p>');
    assert.equal((await inspect()).empty,true);
    await page.setContent(card(1,'1000')+'<nav><button aria-current="page">1</button><button>2</button></nav>');
    assert.ok((await inspect()).more);
    await page.setContent(card(1,'1000')+'<a href="https://example.org/">下一页</a>');
    assert.ok((await inspect(true,1)).stalled);
    for (const msg of ['请先登录','访问过于频繁','请完成安全验证']) {
      await page.setContent(card(1,'1000')+'<p>'+msg+'</p><button>下一页</button>');
      assert.ok((await inspect()).blocked);
      assert.ok((await inspect(true,1)).blocked);
    }
    await page.goto('https://example.org/search?q=test');
    assert.ok((await page.evaluate(code)).error);
    console.log('DOM fixture passed');
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
