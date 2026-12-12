import assert from 'node:assert/strict'
import test from 'node:test'
import {websiteRisk, deniedReadRisk, pressureRisk, activityRisk} from './websiteRisk.js'

const network = {issued: 1000, outlook: [{minute: 5, score: .9}, {minute: 1, score: .12}]}

test('only fresh, healthy activity telemetry can display the idle floor', () => {
  const activity = {issued:110, expires:113, requests:0, score:.01}
  assert.equal(activityRisk({activity},111).risk,.01)
  assert.equal(activityRisk({activity:null},111).risk,null)
  assert.equal(activityRisk({activity},113).risk,null)
  assert.equal(activityRisk({activity,backlog:1},111).risk,null)
})

test('website mode uses the current pressure forecast from the monitor', () => {
  const pressure = {issued: 110, expires: 170, score: .7}
  assert.equal(pressureRisk({pressure, network}, 112).risk, .7)
  assert.equal(pressureRisk({network}, 112).risk, null)
  assert.equal(pressureRisk({pressure, backlog: 1}, 112).risk, null)
  assert.equal(pressureRisk({pressure}, 170).risk, null)
})

test('bank mode uses only an unexpired live denied-read score', () => {
  const denial = {issued: 1000.5, expires: 1060.5, score: 0.7, actor: 'account-2'}
  assert.equal(deniedReadRisk({network, denial}, 1000.6).risk, 0.7)
  for (const time of [1000.4, 1060.5]) assert.equal(deniedReadRisk({denial}, time).risk, null)
  for (const partial of [{backlog: 1}, {error: 'offline'}, {denial: null}])
    assert.equal(deniedReadRisk({network, denial, ...partial}, 1001).risk, null)
})
const activity = {actors: {'account-2': [{ended: 1000, scores: [.97]}]},
  outcomes: {time: 1000, score: .986, requests: 8, login: 8, invalid: 5, limited: 4}}

test('plots only the network model forecast for minute one', () => {
  assert.equal(websiteRisk({network, ...activity}, 1059).risk, .12)
  assert.equal(websiteRisk(activity, 1000).risk, null)
  assert.equal(websiteRisk({network: {...network, outlook: [{minute: 1, score: 0}]}}, 1000).risk, 0)
})

test('leaves gaps for missing, stale, future or invalid forecasts', () => {
  for (const time of [999, 1060]) assert.equal(websiteRisk({network}, time).risk, null)
  for (const partial of [{error: 'capture stopped'}, {issued: null}, {outlook: []},
    {outlook: [{minute: 1, score: 1.1}]}, {outlook: [{minute: 5, score: .6}]}]) {
    assert.equal(websiteRisk({network: {...network, ...partial}}, 1000).risk, null)
  }
})
