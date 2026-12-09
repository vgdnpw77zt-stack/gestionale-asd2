"""BodyMind CSEN 2026: verify real new silver and presentation on mobile.
Read-only against isolated Flask preview with disposable local data.
"""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

URL="http://127.0.0.1:8765/"
OUT=Path("evidence/csen-silver")
OUT.mkdir(parents=True,exist_ok=True)
EXPECTED="Argento agli Internazionali CSEN"

async def check_page(browser,width,height):
    context=await browser.new_context(viewport={"width":width,"height":height},
      is_mobile=width<500,has_touch=width<500,device_scale_factor=2,locale="it-IT")
    page=await context.new_page()
    res=await page.goto(URL,wait_until="domcontentloaded",timeout=60000)
    assert res and res.status==200,(width,"HTTP",res.status if res else None)
    await page.locator(".competition-csen").scroll_into_view_if_needed()
    state=await page.evaluate("""() => {
       const e=s=>document.querySelector(s),box=s=>e(s).getBoundingClientRect();
       return {
         w:innerWidth,scrollWidth:document.documentElement.scrollWidth,
         aria:e('.achievement-marquee').getAttribute('aria-label'),
         strip:[...document.querySelectorAll('.achievement-set')].map(x=>x.textContent.replace(/\\s+/g,' ').trim()),
         totals:e('.competition-palmares').textContent.replace(/\\s+/g,' ').trim(),
         palmaresAria:e('.competition-palmares').getAttribute('aria-label'),
         headline:e('.competition-csen-title').textContent.replace(/\\s+/g,' ').trim(),
         label:e('.competition-csen-kicker').textContent,
         spotlightRight:box('.competition-csen').right,spotlightLeft:box('.competition-csen').left,
         spotlightBg:getComputedStyle(e('.competition-csen')).backgroundImage,
         spotFont:getComputedStyle(e('.competition-csen-title strong')).fontSize,
         competitionImage:e('#competition .act-image').getAttribute('src'),
         originalVideo:e('[data-hero-video]')?.querySelector('source')?.getAttribute('src'),
         kids:!!e('#kids'),family:[...document.querySelectorAll('a[href*="area-famiglie"]')].length,
         csenCount:document.querySelectorAll('.competition-csen').length
       };
    }""")
    assert state["scrollWidth"]<=width+2,(width,"horizontal overflow",state)
    assert "11 podi" in state["aria"] and "4 d’argento" in state["aria"],(width,state)
    assert len(state["strip"])==2 and all("4ARGENTI" in t.replace(" ","") and "11 podi" in t and "Internazionali CSEN" in t for t in state["strip"]),(width,state["strip"])
    assert "11PODI" in state["totals"].replace(" ","") and "4 argenti" in state["totals"],(width,state["totals"])
    assert "11 podi" in state["palmaresAria"] and "4 argenti" in state["palmaresAria"]
    assert "Argento agli" in state["headline"] and "Internazionali CSEN" in state["headline"] and "2026" in state["label"],(width,state)
    assert "Chiara Testa" in await page.locator(".competition-csen p").inner_text() and "Virginia D’Angelo" in await page.locator(".competition-csen p").inner_text(),(width,"attribution missing")
    assert state["csenCount"]==1,(width,"spotlight duplicated")
    assert state["spotlightLeft"]>=-2 and state["spotlightRight"]<=width+2,(width,"spotlight clipped",state)
    assert "linear-gradient" in state["spotlightBg"],(width,"spotlight visual lost")
    assert float(state["spotFont"][:-2])>=27,(width,"mobile headline tiny")
    assert state["originalVideo"] and "bodymind" in state["originalVideo"],(width,"original film missing")
    assert state["competitionImage"],(width,"competition original photo lost")
    assert state["kids"] and state["family"]>=2,(width,"unrelated site section lost")
    if width in (390,1440):
      await page.locator("#competition").screenshot(path=str(OUT/f"competition-{width}.png"),animations="disabled")
      await page.locator(".achievement-marquee").screenshot(path=str(OUT/f"medals-{width}.png"),animations="disabled")
    print("CSEN SILVER / WEBKIT PASS",width,height)
    await context.close()

async def main():
  async with async_playwright() as p:
    browser=await p.webkit.launch()
    for w,h in [(320,700),(390,844),(430,932),(1440,900)]:
      await check_page(browser,w,h)
    await browser.close()
    print("ALL CSEN 2026 WEBKIT TESTS PASS")
asyncio.run(main())
