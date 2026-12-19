import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import { parse, compileScript } from '@vue/compiler-sfc'
import { transformSync } from 'esbuild'
import * as vue from 'vue'
import * as money from '../src/utils/money.js'
import * as orders from '../src/pages/member-orders/model.js'
import { detailPresentation } from '../src/pages/member-orders/detail-state.js'
import * as navigation from '../src/pages/member-orders/navigation.js'
import { safeMemberTarget } from '../src/utils/session.js'

function mount(page, api, session, config = { development: true, memberDevPreview: true }) {
  let show, hide, load
  const { descriptor } = parse(fs.readFileSync(new URL(`../src/pages/${page}/index.vue`, import.meta.url), 'utf8'))
  const code = transformSync(compileScript(descriptor,{ id:'member' }).content,{ loader:'js',format:'cjs' }).code
  const module = { exports:{} }
  new Function('require','module','exports',code)(name => {
    if (name === 'vue') return vue
    if (name === '@dcloudio/uni-app') return { onShow:f => { show=f },onLoad:f => { load=f },onHide:f => { hide=f },onUnload(){} }
    if (name.endsWith('/api') || name.endsWith('/api.js')) return api
    if (name.endsWith('/session.js')) return session
    if (name.endsWith('/model.js')) return orders
    if (name.endsWith('/navigation.js')) return navigation
    if (name.endsWith('/examples.js')) return { getOrderExamples:()=>[] }
    if (name.endsWith('/money')) return money
    if (name.endsWith('/config')) return config
    return {}
  },module,module.exports)
  return { state:module.exports.default.setup({}, { expose(){} }),show:()=>show(),hide:()=>hide(),load:options=>load(options) }
}
function env() {
  const storage = new Map(), moves=[], calls=[]; let token='real-token'
  globalThis.uni = { setStorageSync:(k,v)=>storage.set(k,v),getStorageSync:k=>storage.get(k),removeStorageSync:k=>storage.delete(k),navigateTo:o=>moves.push(o.url),switchTab:o=>moves.push(o.url),setNavigationBarTitle(){},showToast(){},showModal:o=>o.success({confirm:true}) }
  const session={
    getToken: () => token,
    clearSession: () => { token = '' },
    resumeAfterLogin: url => moves.push(url),
    saveSession: result => { token = result.access_token },
    redirectToLogin: url => moves.push('login:' + url),
    safeMemberTarget,
  }
  const api={loginMemberPreview:async()=>({access_token:'preview-token'}),request:async(path)=>{calls.push(path); if(path==='/members/me')return{nickname:'真实昵称',phone_masked:'138****1234'}; if(path==='/wallet/balance')return{available_cents:7400}; return{}},showError(){}}
  return { storage,moves,calls,session,api,setToken:v=>{token=v} }
}

test('guests can read multiline contact text and fall back to local instructions offline', async () => {
  const e = env()
  e.setToken('')
  const text = '前台咨询\n每日 09:00–21:00'
  e.api.request = async (path, options) => {
    e.calls.push([path, options.auth])
    return { text }
  }
  const page = mount('member-service', e.api, e.session)
  await page.load({ section: 'contact' })
  assert.deepEqual(e.calls, [['/catalog/contact', false]])
  assert.equal(page.state.contactText.value, text)
  e.api.request = async () => { throw new Error('offline') }
  const offline = mount('member-service', e.api, e.session)
  await offline.load({ section: 'contact' })
  assert.equal(offline.state.contactText.value, '')
  assert.equal(offline.state.loading.value, false)
  assert.deepEqual(e.moves, [])
})

test('member center keeps the member number inside personal information', () => {
  const page = fs.readFileSync(new URL('../src/pages/mine/index.vue', import.meta.url), 'utf8')
  const { descriptor } = parse(page)
  assert.doesNotMatch(descriptor.template.content, /member_no|copyMemberNo|会员号/)
})

test('guest card keeps its agreement links and hides demo access outside preview', async () => {
  const { descriptor } = parse(fs.readFileSync(new URL('../src/pages/mine/index.vue', import.meta.url), 'utf8'))
  assert.match(descriptor.template.content, /登录 \/ 注册/)
  assert.match(descriptor.template.content, /登录后享受蜀南温泉会员服务/)
  assert.match(descriptor.template.content, /微信快捷登录' \}\}<\/text>\s*<\/button>\s*<template v-if="config\.memberDevPreview">/)
  assert.match(descriptor.template.content, /<template v-if="config\.memberDevPreview">\s*<button[^>]* @tap="devLogin">开发预览：直接进入<\/button>\s*<text[^>]*>仅开发环境使用<\/text>/)
  assert.doesNotMatch(descriptor.template.content, /开启你的温泉会员之旅/)

  const e = env()
  e.setToken('')
  let preview = false
  e.api.loginMemberPreview = async () => { preview = true }
  const p = mount('mine', e.api, e.session, { development: true, memberDevPreview: false })
  await p.show()
  await p.state.devLogin()
  assert.equal(preview, false)
  p.state.showAgreement()
  assert.equal(e.moves.pop(), '/pages/account-info/index?document=agreement')
  p.state.showPrivacy()
  assert.equal(e.moves.pop(), '/pages/account-info/index')
})

test('one tap signs into the dining app and keeps the result when the page is shown again', async () => {
  const e = env()
  e.setToken('')
  let taps = 0
  uni.login = options => {
    taps++
    assert.equal(options.provider, 'weixin')
    options.success({ code: 'dining-code' })
  }
  const request = e.api.request
  const started = Promise.withResolvers()
  const response = Promise.withResolvers()
  e.api.request = (route, options) => {
    if (route !== '/auth/wechat/login?client=dining') return request(route, options)
    assert.deepEqual(options, { method: 'POST', auth: false, data: { code: 'dining-code' } })
    started.resolve()
    return response.promise
  }
  const p = mount('mine', e.api, e.session)
  await p.show()
  const login = p.state.goLogin()
  await p.state.goLogin()
  assert.equal(taps, 1)
  await started.promise
  p.hide()
  await p.show()
  response.resolve({ status: 'AUTHENTICATED', access_token: 'dining-session' })
  await login
  assert.equal(e.session.getToken(), 'dining-session')
  assert.equal(p.state.loggedIn.value, true)
  assert.deepEqual(e.moves, [])
})

test('first dining sign-in verifies the phone in place and returns to the original page', async () => {
  const e = env()
  e.setToken('')
  e.storage.set('dining_member_return', '/pages/wallet/transactions')
  uni.login = options => options.success({ code: 'first-dining-code' })
  const registrations = []
  e.api.request = async (route, options) => {
    if (route === '/auth/wechat/login?client=dining') {
      return { status: 'REGISTER_REQUIRED', registration_token: 'pending-dining' }
    }
    assert.equal(route, '/auth/wechat/register?client=dining')
    assert.equal(options.auth, false)
    registrations.push(options.data)
    return { status: 'AUTHENTICATED', access_token: 'dining-session' }
  }
  const p = mount('mine', e.api, e.session)
  await p.show()
  assert.equal(e.storage.has('dining_member_return'), false)
  await p.state.goLogin()
  assert.equal(p.state.registrationToken.value, 'pending-dining')
  assert.deepEqual(e.moves, [])
  await p.state.register({ detail: { code: 'phone-code' } })
  assert.equal(registrations.length, 0)
  p.state.consent.value = true
  await p.state.register({ detail: { errMsg: 'getPhoneNumber:fail user deny' } })
  assert.equal(registrations.length, 0)
  assert.equal(p.state.registrationToken.value, 'pending-dining')
  await p.state.register({ detail: { code: 'phone-code' } })
  assert.deepEqual(registrations, [{
    registration_token: 'pending-dining', phone_code: 'phone-code',
    nickname: '', consent: true, link_existing: true,
  }])
  assert.equal(e.session.getToken(), 'dining-session')
  assert.deepEqual(e.moves, ['/pages/wallet/transactions'])
})

test('personal information shows the account fields without extra actions', async () => {
  const page = fs.readFileSync(new URL('../src/pages/member-service/index.vue', import.meta.url), 'utf8')
  const { descriptor } = parse(page)
  const profileSection = descriptor.template.content.match(/section === 'profile'">([\s\S]*?)<\/template>/)?.[1] ?? ''
  assert.match(profileSection, /会员号/)
  assert.match(profileSection, /昵称/)
  assert.match(profileSection, /手机号/)
  assert.doesNotMatch(profileSection, /复制|会员身份|使用说明|资料修改/)
  assert.match(profileSection, /hover-class="profile-logout-pressed"/)

  const e = env()
  e.api.request = async () => ({ member_no: '10000001', nickname: '会员' })
  const p = mount('member-service', e.api, e.session)
  await p.load({ section: 'profile' })
  assert.equal(p.state.profile.value.member_no, '10000001')
})
test('member center uses real profile and wallet; guest requests no protected data and hides balance',async()=>{
  const e=env(),p=mount('mine',e.api,e.session); await p.show()
  assert.equal(p.state.profile.value.nickname,'真实昵称'); assert.equal(p.state.balance.value,'74.00')
  e.setToken('');e.calls.length=0;await p.show()
  assert.equal(p.state.loggedIn.value,false);assert.equal(p.state.balance.value,null);assert.equal(e.calls.length,0)
})
test('balance failure never displays a fake zero and expired auth removes member display',async()=>{
  const e=env(); e.api.request=async path=>{if(path==='/wallet/balance')throw Error('网络中断');return{nickname:'真实昵称'}}
  const p=mount('mine',e.api,e.session);await p.show();assert.equal(p.state.balance.value,null);assert.match(p.state.balanceError.value,/网络中断/)
  e.api.request=async()=>{e.setToken('');throw Error('expired')};await p.show();assert.equal(p.state.loggedIn.value,false)
})
test('member entries retain category, wallet details and login return destinations',async()=>{
  const e=env(),p=mount('mine',e.api,e.session)
  await p.show()
  assert.deepEqual(p.state.orderEntries.map(({ key, label }) => [key, label]), [
    ['DINING', '点餐订单'],
    ['RECHARGE', '储值记录'],
    ['REFUND', '退款记录'],
  ])
  const page = fs.readFileSync(new URL('../src/pages/mine/index.vue', import.meta.url), 'utf8')
  const template = parse(page).descriptor.template.content
  assert.match(template, /<entry-grid :items="orderEntries" :columns="3" @select="goOrders"/)
  assert.doesNotMatch(template, /<button[^>]*>(?:点餐订单|全部订单) ›<\/button>/)
  const tabCalls = []
  const originalSwitchTab = uni.switchTab
  uni.switchTab = options => { tabCalls.push(options.url); originalSwitchTab(options) }
  p.state.goOrders('DINING')
  assert.equal(e.storage.get('dining_order_filter'), 'ALL')
  assert.deepEqual(tabCalls, ['/pages/orders/index'])
  assert.equal(e.moves.pop(), '/pages/orders/index')
  for (const category of ['RECHARGE','REFUND','ALL']) {
    p.state.goOrders(category)
    assert.equal(e.storage.get('member_order_filter'),category)
    assert.equal(e.moves.pop(),'/pages/member-orders/index')
  }
  p.state.goWallet(true);assert.equal(e.moves.pop(),'/pages/wallet/transactions')
  e.setToken('')
  uni.login = options => options.success({ code: 'dining-code' })
  e.api.request = async () => ({ status: 'AUTHENTICATED', access_token: 'dining-session' })
  await p.state.goService('security')
  assert.equal(e.moves.pop(), '/pages/member-service/index?section=security')
  e.setToken('')
  await p.state.goOrders('REFUND')
  assert.equal(e.storage.get('member_order_filter'), 'REFUND')
  assert.equal(e.moves.pop(), '/pages/member-orders/index')
  p.state.goService('notice');assert.equal(e.moves.pop(),'/pages/member-service/index?section=notice')
})
test('personal information offers logout with confirmation and server-side session revocation',async()=>{
  const page = fs.readFileSync(new URL('../src/pages/member-service/index.vue', import.meta.url), 'utf8')
  const { descriptor } = parse(page)
  const profileSection = descriptor.template.content.match(/section === 'profile'">([\s\S]*?)<\/template>/)?.[1] ?? ''
  assert.match(profileSection, /<button\b[^>]*@tap="logout"[^>]*>退出登录<\/button>/)

  const e=env(),p=mount('member-service',e.api,e.session);await p.load({section:'profile'})
  uni.showModal=o=>o.success({confirm:false});await p.state.logout();assert.equal(e.calls.includes('/auth/logout'),false)
  uni.showModal=o=>o.success({confirm:true});e.api.request=async()=>{throw Error('offline')};await p.state.logout();assert.equal(e.session.getToken(),'real-token')
  e.api.request=async()=>({});await p.state.logout();assert.equal(e.session.getToken(),'');assert.equal(e.moves.pop(),'/pages/mine/index')
})
test('order entry consumes category and refund/card filters without changing status meanings',async()=>{
  const ticketOrder = { id: 't', order_no: 'T', order_type: 'TICKET', status: 'PAID' }
  const ticketDetail = { tickets: [{ status: 'UNUSED', category: 'CHILD', ticket_no: 'TV' }] }
  const e=env();e.api.request=async path=>path==='/orders'?[
    ticketOrder,
    {id:'p',order_no:'P',order_type:'PRIVATE',business_id:'B',status:'PAID'},
    {id:'r',order_no:'R',order_type:'RECHARGE',status:'REFUNDED'},
    {id:'d',order_no:'D',order_type:'DINING',status:'PAID'},
  ]:path.startsWith('/tickets/')?ticketDetail:{voucher_status:'USED',booking_status:'COMPLETED'}
  const p=mount('member-orders',e.api,e.session)
  e.storage.set('member_order_filter','TICKET');await p.show();assert.deepEqual(p.state.cards.value.map(o=>o.order_no),['T'])
  assert.equal(p.state.cards.value[0].summary, '儿童、老人票 × 1')
  assert.equal(detailPresentation({ ...ticketOrder, ...ticketDetail }).tickets[0].categoryLabel, '儿童、老人票')
  e.storage.set('member_order_filter','PRIVATE');await p.show();assert.equal(p.state.cards.value.length,1);assert.equal(p.state.cards.value[0].order_no,'P')
  e.storage.set('member_order_filter','REFUND');await p.show();assert.deepEqual(p.state.cards.value.map(o=>o.order_no),['R'])
  e.storage.set('member_order_filter','VOUCHERS');await p.show();assert.deepEqual(p.state.cards.value.map(o=>o.order_no),['T'])
  p.state.selectCategory('ALL');assert.equal(p.state.cards.value.length,3)
})
