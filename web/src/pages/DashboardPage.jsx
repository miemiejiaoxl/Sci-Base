import { useEffect, useState } from 'react'
import api from '../api'
import { useWebSocket } from '../useWebSocket'

const STATUS_CN = {
  pending: '等待中',
  processing: '处理中',
  completed: '已完成',
  failed: '失败',
}

export default function DashboardPage() {
  const [metrics, setMetrics] = useState(null)
  const [quota, setQuota] = useState(null)
  const wsMsg = useWebSocket('/ws/global')

  const load = async () => {
    const [m, q] = await Promise.all([
      api.get('/metrics'),
      api.get('/metrics/quota'),
    ])
    setMetrics(m.data)
    setQuota(q.data)
  }

  useEffect(() => { load() }, [])
  useEffect(() => { if (wsMsg) load() }, [wsMsg])

  if (!metrics) return <p className="text-gray-500">加载中...</p>

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold">仪表盘</h1>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <Card label="总批次" value={metrics.total_batches} />
        <Card label="处理中" value={metrics.active_batches} />
        <Card label="待处理文件" value={metrics.pending_files} />
        <Card label="处理速度" value={`${metrics.rate_per_minute} 文件/分`} />
      </div>
      {quota && (
        <div className="bg-white rounded-lg shadow p-4">
          <h2 className="font-medium mb-2">云端配额 ({quota.date})</h2>
          <div className="flex items-center gap-4">
            <div className="flex-1 bg-gray-200 rounded-full h-3">
              <div
                className="bg-blue-500 h-3 rounded-full transition-all"
                style={{ width: `${Math.min(100, (quota.pages_used / quota.pages_limit) * 100)}%` }}
              />
            </div>
            <span className="text-sm text-gray-600">
              {quota.pages_used} / {quota.pages_limit} 页
            </span>
          </div>
        </div>
      )}
      {metrics.eta_seconds && (
        <p className="text-sm text-gray-600">
          预计剩余时间: {Math.round(metrics.eta_seconds / 60)} 分钟
        </p>
      )}
    </div>
  )
}

function Card({ label, value }) {
  return (
    <div className="bg-white rounded-lg shadow p-4">
      <p className="text-sm text-gray-500">{label}</p>
      <p className="text-2xl font-bold mt-1">{value}</p>
    </div>
  )
}
