export const historySeconds = 300

// Select the strongest available signal. The inputs have different targets and
// must not be interpreted as independent probabilities of a single event.
export function websiteRisk(snapshot, time) {
  let point = {time, risk: null, driver: null}
  let rejectionProbability = null
  function consider(risk, driver) {
    if (Number.isFinite(risk) && risk >= 0 && risk <= 1 && (point.risk === null || risk > point.risk)) {
      point = {time, risk, driver}
    }
  }

  const {outcomes, actors, network} = snapshot
  if (!snapshot.error && !snapshot.backlog) {
    if (outcomes?.requests > 0 && outcomes.time <= time && time - outcomes.time < 60) {
      if (Number.isFinite(outcomes.score) && outcomes.score >= 0 && outcomes.score <= 1) {
        rejectionProbability = outcomes.score
      }
      const evidence = []
      if (outcomes.login) evidence.push(outcomes.login + ' failed sign-ins')
      if (outcomes.limited) evidence.push(outcomes.limited + ' quota rejections')
      consider(outcomes.score, evidence.join(' and ') || 'No sign-in or quota rejections')
      // Same Poisson continuation assumption, applied separately to HTTP 422s.
      const count = outcomes.invalid
      if (count > 0) {
        const score = 1 - Math.exp(-count) * (1 + count + count * count / 2)
        consider(score, count + ' input validation rejections')
      }
    }
    for (const [id, rows] of Object.entries(actors || {})) {
      if (!id.startsWith('account-')) continue
      const latest = rows.find(row => row.ended <= time + 1 && row.ended > time - historySeconds && Number.isFinite(row.scores?.[0]))
      if (latest) consider(latest.scores[0], id + ' next-request forecast')
    }
  }
  if (!network?.error && network?.issued <= time && time - network.issued < 60) {
    consider(network.outlook?.find(row => row.minute === 1)?.score, 'One-minute network forecast')
  }
  return {...point, rejectionProbability}
}
