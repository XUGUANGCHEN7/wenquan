import puppeteer from 'puppeteer-core';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const root = resolve('work/hallmark-preview');
const browser = await puppeteer.launch({ executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe', headless:true });
try {
  for (const theme of ['coral','refract','atelier']) {
    const page = await browser.newPage();
    const errors = [], requests = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('request', r => { if (r.url().startsWith('http')) requests.push(r.url()); });
    await page.goto(pathToFileURL(resolve(root,theme,'login.html')).href);
    for (const role of ['frontdesk','merchant','finance','admin']) {
      await page.click(`button[data-role="${role}"]`);
      const selected = await page.$$eval('.role-entry[data-selected="true"]', els => els.map(e => e.dataset.role));
      if (selected.length !== 1 || selected[0] !== role) throw Error(`${theme}: selection failed ${role}`);
      const message = await page.$eval('.role-feedback', e => e.textContent);
      if (!message.includes('未登录或跳转')) throw Error(`${theme}: missing preview feedback`);
    }
    for (const width of [320,390,736,1024,1440,1920]) {
      await page.setViewport({width,height:900});
      const overflow = await page.evaluate(() => [...document.querySelectorAll('.role-landing *')].filter(e => {
        if (!e.getClientRects().length) return false;
        const r=e.getBoundingClientRect(); return r.left < -1 || r.right > innerWidth+1;
      }).map(e => e.className));
      if (overflow.length) throw Error(JSON.stringify({theme,width,overflow}));
    }
    if (errors.length || requests.length) throw Error(JSON.stringify({theme,errors,requests}));
    console.log(`${theme}: four role selections, six viewport widths, no runtime errors or network requests.`);
    await page.close();
  }
} finally { await browser.close(); }
