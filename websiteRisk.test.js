import assert from 'node:assert/strict'
import test from 'node:test'
import {websiteRisk} from './websiteRisk.js'

const time = 1000
const outcomes = {time, requests: 8, score: 0, login: 0, limited: 0, invalid: 0}
const actors = {'account-2': [{ended: time, scores: [.32]}]}
const network = {issued: time, outlook: [{minute: 1, score: .2}, {minute: 5, score: .9}]}

test('anonymous responses can drive the single index', () => {
  for (const [key, label] of [['login', 'failed sign-ins'], ['limited', 'quota rejections']]) {
    const point = websiteRisk({outcomes: {...outcomes, [key]: 8, score: .986}}, time)
    assert.equal(point.risk, .986)
    assert.ok(point.driver.includes(label))
  }
  assert.equal(websiteRisk({outcomes}, time).risk, 0)
  assert.ok(websiteRisk({outcomes: {...outcomes, invalid: 4}}, time).risk > .7)
})

test('selects the strongest current source and expires old signals', () => {
  assert.equal(websiteRisk({actors, network, outcomes}, time).risk, .32)
  assert.equal(websiteRisk({network}, time).risk, .2)
  assert.equal(websiteRisk({outcomes, network}, time + 60).risk, null)
  assert.equal(websiteRisk({actors}, time + 300).risk, null)
  assert.equal(websiteRisk({backlog: 4, actors, network, outcomes}, time).risk, .2)
  assert.equal(websiteRisk({network: {...network, error: 'stopped'}}, time).risk, null)
})

test('one-minute probability uses only current HTTP outcomes, independently of the index', () => {
  const sample = {actors, network, outcomes}
  assert.equal(websiteRisk(sample, time).rejectionProbability, 0)
  assert.equal(websiteRisk({...sample, outcomes: {...outcomes, score: .986}}, time).rejectionProbability, .986)
  for (const snapshot of [{network}, {...sample, error: 'unavailable'}, {...sample, backlog: 1},
    {...sample, outcomes: {...outcomes, requests: 0}}]) {
    assert.equal(websiteRisk(snapshot, time).rejectionProbability, null)
  }
  assert.equal(websiteRisk(sample, time + 60).rejectionProbability, null)
})
