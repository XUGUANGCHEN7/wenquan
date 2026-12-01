import puppeteer from 'puppeteer-core';
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

// Isolated browser-only fixtures. No request reaches a backend or payment/device service.
const out = resolve('work/hallmark-preview/coral-rollout');
await mkdir(out, {recursive:true});
const exceptions = {refunds:[],paid_exceptions:[],device_unknown:[],room_conflicts:[],food_delivery:[]};
const rooms = ['FREE','IN_USE','MAINTENANCE','FREE'].map((status,i) => ({id:`room-${i}`,number:`0${i+1}`,status,maintenance:status==='MAINTENANCE',room_use_id:null,booking_id:null,actual_end_at:null}));
const lockers = ['FREE','IN_USE','RESERVED','UNKNOWN','DISABLED','CLEAR_FAILED'].map((status,i) => ({id:`locker-${i}`,number:`M00${i+1}`,zone:'MALE',status,manual_use_id:null,ticket_no:status==='IN_USE'?'TC-DEMO-2026120100000000000001':null}));
const access = {cards:[],lockers,deposits:[],bindings:[],device_tasks:[]};
const merchants = [{id:'m1',name:'测试商家',description:'仅用于界面检查',image_url:null,active:true,item_count:1,sort_order:1}];
const menu = [{id:'i1',merchant_id:'m1',merchant_name:'测试商家',merchant_active:true,name:'测试商品',description:'仅用于界面检查',category:'热销推荐',image_url:'',price_cents:2900,stock:null,available:true,sort_order:1}];
const ticket = {order_no:'TK-DEMO-20261201000000000000000000001',order_type:'TICKET',status:'PAID',amount_cents:2900,payment_method:'WECHAT',created_at:'2026-12-01T02:00:00',paid_at:'2026-12-01T02:00:00',member:{nickname:'测试会员',phone_masked:'138****0000'},contact_phone:'138****0000',tickets:[{ticket_no:'TC-DEMO-20261201000000000000000000001',category:'ADULT',price_cents:2900,status:'UNUSED',can_admit:true}],day_type:'WEEKDAY',valid_until:'2026-12-31T02:00:00'};
const privateOrder = {...ticket,order_no:'PRIVATE-DEMO-20261201000000000001',order_type:'PRIVATE',amount_cents:36000,private_booking:{booking_id:'b1',ticket_no:'PV-DEMO-2026120100000000000000000001',voucher_status:'UNUSED',booking_status:'CONFIRMED',visit_date:'2026-12-01',start_at:'2026-12-01T02:00:00',end_at:'2026-12-01T10:00:00',contact_phone:'138****0000'}};
const report = {period:'day',period_start:'2026-12-01',period_end:'2026-12-01',ticket_revenue_cents:2900,private_revenue_cents:36000,dining_revenue_cents:5000,recharge_principal_cents:100000,recharge_gift_cents:20000,unrefunded_deposit_cents:2000,deposit_is_revenue:false};
const fixtures = {
 '/operations/status':{payment_mode:'mock',device_mode:'mock'},
 '/operations/exceptions':exceptions, '/operations/refund-applications':[],
 '/operations/verification-summary':{ticket_verifications:1,private_verifications:1},
 '/operations/rooms/board':rooms, '/operations/access/overview':access,
 '/operations/rooms/purchases':{items:[],total:0,page:1,page_size:20},
 '/operations/reports/summary':report, '/operations/dining/orders':[],
 '/admin/merchants':merchants, '/admin/menu-items':menu,
 '/admin/config':[{key:'ticket_weekday_cents',value:2900,description:'工作日成人票'}],
 '/catalog/business-hours':{opens_at:'10:00',closes_at:'22:00',rest_today:false,business_date:'2026-12-01'},
 '/catalog/recharge-activities':[],
};
const browser = await puppeteer.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const errors=[], writes=[], missing=[], results=[];
let mode='full';
try {
 const page=await browser.newPage();
 page.on('pageerror',e=>errors.push(e.message));
 await page.setRequestInterception(true);
 page.on('request',async req=>{
  const url=new URL(req.url());
  if(url.pathname.startsWith('/api/v1/')) {
   const path=url.pathname.slice(7); const headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'*','Content-Type':'application/json'};
   if(req.method()==='OPTIONS') return req.respond({status:200,headers,body:'{}'});
   let data=fixtures[path];
   if(path==='/auth/dev') {const role=JSON.parse(req.postData()).role;data={access_token:'isolated-qa-token',role,member_id:null,mode:'mock'};}
   else if(req.method()!=='GET') {writes.push(path);return req.respond({status:409,headers,body:JSON.stringify({message:'隔离检查不执行业务写入'})});}
   if(path.startsWith('/operations/orders/')) data=path.includes('PRIVATE')?privateOrder:ticket;
   if(path.includes('/available-rooms')) data={rooms:[{id:'room-0',number:'01'}],actual_start:'2026-12-01T02:00:00',actual_end_at:'2026-12-01T04:00:00'};
   if(mode==='error' && path==='/operations/rooms/board') return req.respond({status:500,headers,body:JSON.stringify({message:'测试读取失败'})});
   if(mode==='loading' && path==='/operations/rooms/board') await new Promise(r=>setTimeout(r,1800));
   if(data===undefined) {missing.push(path);data={};}
   return req.respond({status:200,headers,body:JSON.stringify(data)});
  }
  if(url.origin!=='http://127.0.0.1:5183') return req.abort();
  return req.continue();
 });
 await page.setViewport({width:1440,height:900});
 await page.goto('http://127.0.0.1:5183/login',{waitUntil:'networkidle0'});
 for(const [i,role,path] of [[0,'frontdesk','/'],[1,'merchant','/dining'],[2,'finance','/reports'],[3,'admin','/']]) {
  await page.click(`.role-card:nth-child(${i+1})`); await page.waitForSelector('.app-shell');
  if(new URL(page.url()).pathname!==path) throw Error(`Wrong ${role} landing`);
  if(await page.$eval('.operator',e=>e.textContent.includes('退出'))!==true) throw Error('Missing logout');
  if(role!=='admin') {await page.click('.operator button');await page.waitForSelector('.role-card');}
 }
 for(const path of ['/','/merchants','/rooms','/tickets','/access','/reports','/wallet','/settings','/recharge-activities','/dining','/exceptions']) {
  await page.goto('http://127.0.0.1:5183'+path,{waitUntil:'networkidle0'});
  await page.waitForSelector('.page-header h1');
  if(path==='/rooms'||path==='/tickets') {
   const selector=path==='/rooms'?'.private-order-lookup':'.ticket-order-lookup';
   await page.type(selector+' input',path==='/rooms'?'PRIVATE-DEMO':'TK-DEMO');
   await page.click(selector+' button');
   await page.waitForSelector(path==='/rooms'?'.private-order-columns':'.ticket-order-columns');
  }
  const title=await page.$eval('.page-header h1',e=>e.textContent);
  for(const width of [320,390,834,1280,1440,1920]) {
   await page.setViewport({width,height:900});
   if(path==='/reports') {
    const splitAmounts=await page.$$eval('.metric-card strong',els=>els.filter(e=>{const range=document.createRange();range.selectNodeContents(e);return range.getClientRects().length>1;}).map(e=>e.textContent));
    if(splitAmounts.length) throw Error(`Monetary figures wrapped at ${width}px: ${splitAmounts.join(', ')}`);
   }
   const overflow=await page.evaluate(()=>[...document.querySelectorAll('.main-panel *')].filter(e=>{
    if(!e.getClientRects().length)return false;
    if(e.closest('.table-wrap,.room-strip'))return false;
    const r=e.getBoundingClientRect();return r.right>innerWidth+1||r.left< -1;
   }).map(e=>({tag:e.tagName,cls:e.className,text:e.textContent.slice(0,30)})));
   if(overflow.length) results.push({path,width,overflow});
   if([390,1440].includes(width)&&['/','/merchants','/rooms','/tickets','/access','/reports'].includes(path)) await page.screenshot({path:resolve(out,`${path==='/'?'dashboard':path.slice(1)}-${width}.png`),fullPage:true});
  }
  if(path==='/reports') {const total=await page.$eval('.income-total strong',e=>e.textContent);if(total!=='439.00')throw Error('Income total changed: '+total);}
  console.log(`Checked ${title}: six viewport widths.`);
 }
 await page.goto('http://127.0.0.1:5183/rooms',{waitUntil:'networkidle0'});
 mode='error';await page.reload({waitUntil:'networkidle0'});await page.waitForSelector('.data-state.error');
 mode='full';await page.click('.data-state.error button');await page.waitForSelector('.room-board');
 mode='loading';await page.reload({waitUntil:'domcontentloaded'});await page.waitForSelector('.spinner');
 mode='full';await page.waitForSelector('.room-board');
 await page.goto('http://127.0.0.1:5183/merchants',{waitUntil:'networkidle0'});
 await page.focus('input');const focus=await page.$eval('input',e=>getComputedStyle(e).outlineStyle);if(focus!=='solid')throw Error('No visible input focus');
 await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
 const transition=await page.$eval('.button',e=>getComputedStyle(e).transitionDuration);if(transition!=='0s')throw Error('Reduced motion not honored');
 await writeFile(resolve(out,'qa-results.json'),JSON.stringify({errors,writes,missing,overflow:results},null,2));
 console.log(JSON.stringify({errors,writes,missing,overflow:results},null,2));
 if(errors.length||writes.length||missing.length||results.length) process.exitCode=1;
} finally {await browser.close();}
