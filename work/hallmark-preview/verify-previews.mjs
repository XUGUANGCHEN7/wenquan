import puppeteer from 'puppeteer-core';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { writeFile } from 'node:fs/promises';

const root = resolve('work/hallmark-preview');
const browser = await puppeteer.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const results = [];
try {
  for (const theme of ['coral','refract','atelier']) {
    const page = await browser.newPage();
    await page.setViewport({width:1024,height:900});
    const errors = [], writes = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => { if (['POST','PUT','PATCH','DELETE'].includes(request.method())) writes.push(request.url()); });
    await page.goto(pathToFileURL(resolve(root,theme,'merchants.html')).href);
    const before = await page.$eval('.merchant-name', element => element.value);
    await page.click('.merchant-choice:nth-child(2)');
    const after = await page.$eval('.merchant-name', element => element.value);
    if (before === after) throw Error(theme + ' merchant selection did not update form');
    if (await page.$$eval('.product-row', rows => rows.length) !== 4) throw Error(theme + ' wrong product list');
    await page.click('.product-row:nth-child(2) .product-controls button:nth-child(3)');
    const product = await page.$eval('.product-name', element => element.value);
    if (product !== '杂酱面') throw Error(theme + ' product editor did not update');
    await page.click('.unlimited-stock');
    if (await page.$eval('.product-stock', element => element.disabled)) throw Error(theme + ' stock input remains disabled');
    await page.$eval('.product-form', form => form.requestSubmit());
    if (!(await page.$eval('.interaction-result', element => element.textContent)).includes('未保存')) throw Error('Unclear preview-only notice');
    await page.click('[data-view="rooms"]');
    if (await page.$eval('.view-rooms', element => element.hidden)) throw Error('Private-room view did not open');
    await page.select('.room-select','02');
    await page.click('.confirm-check');
    if (await page.$eval('.confirm-private', element => element.disabled)) throw Error(theme + ' valid confirmation stays disabled');
    await page.click('.confirm-private');
    if (!(await page.$eval('.private-result', element => element.textContent)).includes('未核销')) throw Error('Preview falsely reports a real verification');
    await page.$eval('.end-time', element => {element.value='2026-11-30T09:00';element.dispatchEvent(new Event('change',{bubbles:true}));});
    if (!(await page.$eval('.confirm-private', element => element.disabled))) throw Error('Invalid time permits confirmation');
    await page.$eval('.maintenance-region .preview-action', element => element.click());
    if (!(await page.$eval('.maintenance-region .action-result', element => element.textContent)).includes('未保存')) throw Error('Maintenance preview feedback is not adjacent to its action');
    if (errors.length || writes.length) throw Error(JSON.stringify({theme,errors,writes}));
    for (const width of [320,390,736,1024,1440,1920]) {
      await page.setViewport({width,height:900});
      const overflow = await page.evaluate(() => [...document.querySelectorAll('.venue-app *')].filter(element => {
        if (!element.getClientRects().length) return false;
        const r=element.getBoundingClientRect();
        return r.right > innerWidth+1 || r.left < -1;
      }).map(element => element.className).filter(Boolean));
      if (overflow.length) throw Error(JSON.stringify({theme,width,overflow}));
    }
    results.push({theme,merchantSelection:true,productEditor:true,stockToggle:true,timeValidation:true,confirmationGuard:true,noBusinessWrites:true,responsiveWidths:[320,390,736,1024,1440,1920]});
    await page.close();
  }
  await writeFile(resolve(root,'interaction-results.json'),JSON.stringify(results,null,2));
  console.log('Verified all three themes: merchant and product editing, stock control, private-room selection and validation, six viewport widths, no business writes.');
} finally {await browser.close();}
