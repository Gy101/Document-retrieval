import axios from 'axios'

const client = axios.create({
  baseURL: '/agent-api',
  timeout: 120000
})

client.interceptors.response.use(
  response => response.data,
  error => {
    const message = error.response?.data?.detail || error.message || 'Agent 服务请求失败'
    return Promise.reject(new Error(message))
  }
)

export function createAgentRun(formData) {
  return client.post('/api/runs', formData)
}

export function getAgentRun(runId) {
  return client.get(`/api/runs/${runId}`)
}

export function listAgentRuns(limit = 20) {
  return client.get('/api/runs', { params: { limit } })
}

export function approveAgentRun(runId, payload) {
  return client.post(`/api/runs/${runId}/approve`, payload)
}

export function getAgentHealth() {
  return client.get('/health')
}
