import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import { parse, compileScript } from '@vue/compiler-sfc'
import { transformSync } from 'esbuild'
import * as vue from 'vue'
import * as money from '../src/utils/money.js'
import * as orders from '../src/pages/orders/model.js'
import * as navigation from '../src/pages/orders/navigation.js'
import { safeReturnTo } from '../src/utils/session.js'

function mount(page, api, session, config = { development: true }) {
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
    saveSession: result => { token = result.access_token },
    redirectToLogin: url => moves.push('login:' + url),
    resumeAfterLogin: url => moves.push(url),
    takeLoginReturnTo: () => '',
    safeReturnTo,
  }
  const api={request:async(path)=>{calls.push(path); if(path==='/members/me')return{nickname:'真实昵称',phone_masked:'138****1234'}; if(path==='/wallet/balance')return{available_cents:7400}; return{}},showError(){}}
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

test('guest member center keeps login and agreement entry points separate', async () => {
  const e = env()
  e.setToken('')
  const page = fs.readFileSync(new URL('../src/pages/mine/index.vue', import.meta.url), 'utf8')
  const { descriptor } = parse(page)
  assert.match(descriptor.template.content, /登录 \/ 注册/)
  assert.match(descriptor.template.content, /登录后享受蜀南温泉会员服务/)
  assert.doesNotMatch(descriptor.template.content, /开启你的温泉会员之旅/)
  const p = mount('mine', e.api, e.session)
  await p.show()
  p.state.showAgreement()
  assert.equal(e.moves.pop(), '/pages/account-info/index?document=agreement')
  p.state.showPrivacy()
  assert.equal(e.moves.pop(), '/pages/account-info/index')
  await p.state.devLogin()
  assert.deepEqual(e.calls, [])
})

test('the member center logs in with a single tap without opening a login page', async () => {
  const e = env()
  e.setToken('')
  let loginCalls = 0
  uni.login = options => {
    loginCalls++
    assert.equal(options.provider, 'weixin')
    options.success({ code: 'wechat-code' })
  }
  const request = e.api.request
  e.api.request = async (route, options) => {
    if (route !== '/auth/wechat/login') return request(route)
    assert.deepEqual(options, { method: 'POST', auth: false, data: { code: 'wechat-code' } })
    return { status: 'AUTHENTICATED', access_token: 'wechat-session' }
  }
  const p = mount('mine', e.api, e.session)
  await p.show()
  await Promise.all([p.state.goLogin(), p.state.goLogin()])
  assert.equal(loginCalls, 1)
  assert.deepEqual(e.moves, [])
  assert.equal(e.session.getToken(), 'wechat-session')
  assert.equal(p.state.loggedIn.value, true)
})

test('returning to the member center while WeChat login is pending keeps the result', async () => {
  const e = env()
  e.setToken('')
  uni.login = options => options.success({ code: 'wechat-code' })
  const request = e.api.request
  const started = Promise.withResolvers()
  const response = Promise.withResolvers()
  e.api.request = (route, options) => {
    if (route !== '/auth/wechat/login') return request(route, options)
    started.resolve()
    return response.promise
  }
  const p = mount('mine', e.api, e.session)
  await p.show()
  const login = p.state.goLogin()
  await started.promise
  assert.equal(p.state.loginBusy.value, true)
  p.hide()
  await p.show()
  response.resolve({ status: 'AUTHENTICATED', access_token: 'wechat-session' })
  await login
  assert.equal(e.session.getToken(), 'wechat-session')
  assert.equal(p.state.loggedIn.value, true)
  assert.equal(p.state.loginBusy.value, false)
})

test('first login requests phone consent in place and returns to the original destination', async () => {
  const e = env()
  e.setToken('')
  e.session.takeLoginReturnTo = () => '/pages/wallet/index'
  uni.login = options => options.success({ code: 'first-login' })
  const registrations = []
  e.api.request = async (route, options) => {
    if (route === '/auth/wechat/login') {
      return { status: 'REGISTER_REQUIRED', registration_token: 'pending-registration' }
    }
    assert.equal(route, '/auth/wechat/register')
    registrations.push(options.data)
    return { status: 'AUTHENTICATED', access_token: 'new-session' }
  }
  const p = mount('mine', e.api, e.session, { memberDevPreview: true })
  await p.show()
  await p.state.goLogin()
  assert.equal(p.state.registrationToken.value, 'pending-registration')
  assert.equal(e.session.getToken(), '')
  assert.deepEqual(e.moves, [])
  await p.state.register({ detail: { code: 'phone-code' } })
  assert.equal(registrations.length, 0)
  p.state.consent.value = true
  await p.state.register({ detail: { errMsg: 'getPhoneNumber:fail user deny' } })
  assert.match(p.state.loginError.value, /取消手机号授权/)
  await p.state.register({ detail: { errno: 123, errMsg: 'getPhoneNumber:fail no permission' } })
  assert.match(p.state.loginError.value, /errno 123/)
  assert.match(p.state.loginError.value, /no permission/)
  assert.equal(registrations.length, 0)
  assert.equal(p.state.registrationToken.value, 'pending-registration')
  await p.state.register({ detail: { code: 'phone-code' } })
  assert.deepEqual(registrations, [{
    registration_token: 'pending-registration', phone_code: 'phone-code',
    nickname: '', consent: true, link_existing: true,
  }])
  assert.equal(e.session.getToken(), 'new-session')
  assert.deepEqual(e.moves, ['/pages/wallet/index'])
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
  p.state.goOrders('PRIVATE');assert.equal(e.storage.get('member_order_filter'),'PRIVATE');assert.equal(e.moves.pop(),'/pages/orders/index')
  p.state.goWallet(true);assert.equal(e.moves.pop(),'/pages/wallet/transactions')
  e.setToken('')
  uni.login = options => options.success({ code: 'wechat-code' })
  e.api.request = async () => ({ status: 'AUTHENTICATED', access_token: 'new-session' })
  await p.state.goService('security')
  assert.equal(e.moves.pop(), '/pages/member-service/index?section=security')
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
  const e=env();e.api.request=async path=>path==='/orders'?[
    {id:'t',order_no:'T',order_type:'TICKET',status:'PAID'},
    {id:'p',order_no:'P',order_type:'PRIVATE',business_id:'B',status:'PAID'},
    {id:'r',order_no:'R',order_type:'RECHARGE',status:'REFUNDED'},
    {id:'a',order_no:'A',order_type:'TICKET',status:'PAID',refund_application:{status:'PENDING'}},
  ]:path.startsWith('/tickets/')?{tickets:[{status:'UNUSED',ticket_no:'TV'}]}:{voucher_status:'USED',booking_status:'COMPLETED'}
  const p=mount('orders',e.api,e.session)
  e.storage.set('member_order_filter','PRIVATE');await p.show();assert.equal(p.state.cards.value.length,1);assert.equal(p.state.cards.value[0].order_no,'P')
  assert.equal(orders.categories.find(category => category.value === 'REFUND')?.label, '退款')
  p.state.selectCategory('REFUND')
  assert.deepEqual(p.state.cards.value.map(o=>o.statusLabel),['已退款','退款审核中'])
  const member=mount('mine',e.api,e.session)
  assert.notEqual(member.state.orderEntries.find(entry=>entry.key==='REFUND').icon,
    member.state.orderEntries.find(entry=>entry.key==='RECHARGE').icon)
  member.state.goOrders('REFUND')
  await p.show()
  assert.equal(p.state.state.category,'REFUND')
  assert.deepEqual(p.state.cards.value.map(o=>o.order_no),['R','A'])
  e.storage.set('member_order_filter','VOUCHERS');await p.show();assert.deepEqual(p.state.cards.value.map(o=>o.order_no),['T'])
  p.state.selectCategory('REFUND');assert.deepEqual(p.state.cards.value.map(o=>o.order_no),['R','A'])
  p.state.selectCategory('ALL');assert.equal(p.state.cards.value.length,4)
})
