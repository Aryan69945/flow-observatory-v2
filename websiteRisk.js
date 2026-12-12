export const historySeconds = 300

export function deniedReadRisk({denial, error, backlog}, now) {
  return timedRisk(denial, error || backlog, now)
}

export function pressureRisk({pressure, error, backlog}, now) {
  return timedRisk(pressure, error || backlog, now)
}

function timedRisk(forecast, unavailable, now) {
  const valid = !unavailable && forecast && forecast.issued <= now && now < forecast.expires &&
    Number.isFinite(forecast.score) && forecast.score >= 0 && forecast.score <= 1
  return {time: Math.floor(now), risk: valid ? forecast.score : null,
    issued: valid ? forecast.issued : null, actor: valid ? forecast.actor ?? null : null}
}

export function activityRisk({activity, error, backlog}, now) {
  const point = timedRisk(activity, error || backlog, now)
  return {...point, requests: point.risk == null ? null : activity.requests}
}

export function websiteRisk({network}, time) {
  const issued = network?.issued
  const score = network?.outlook?.find(row => row.minute === 1)?.score
  const current = !network?.error && Number.isFinite(issued) && issued <= time && time < issued + 60
  const risk = current && Number.isFinite(score) && score >= 0 && score <= 1 ? score : null
  return {time, risk, issued: risk === null ? null : issued}
}
