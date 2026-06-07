import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../api'
import { useWebSocket } from '../useWebSocket'

const STATUS_CN = {
  pending: '等待中',
  processing: '处理中',
  completed: '已完成',
  failed: '失败',
}

const STATUS_COLOR = {
  pending: 'bg-yellow-100 text-yellow-800',
  processing: 'bg-blue-100 text-blue-800',
  completed: 'bg-green-100 text-green-800',
  failed: 'bg-red-100 text-red-800',
}

export default function BatchesPage() {
  const [batches, setBatches] = useState([])
  const wsMsg = useWebSocket('/ws/global')

  const load = async () => {
    const res = await api.get('/batches')
    setBatches(res.data)
  }

  useEffect(() => { load() }, [])
  useEffect(() => { if (wsMsg) load() }, [wsMsg])

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">批次列表</h1>
      <div className="bg-white rounded-lg shadow overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-gray-50">
            <tr>
              <th className="text-left p-3">名称</th>
              <th className="text-left p-3">状态</th>
              <th className="text-left p-3">来源</th>
              <th className="text-left p-3">进度</th>
              <th className="text-left p-3">创建时间</th>
            </tr>
          </thead>
          <tbody>
            {batches.map(b => (
              <tr key={b.id} className="border-t hover:bg-gray-50">
                <td className="p-3">
                  <Link to={`/batches/${b.id}`} className="text-blue-600 hover:underline">
                    {b.name}
                  </Link>
                  {b.tag && <span className="ml-2 text-xs bg-gray-100 px-2 py-0.5 rounded">{b.tag}</span>}
                </td>
                <td className="p-3">
                  <span className={`px-2 py-0.5 rounded text-xs ${STATUS_COLOR[b.status] || ''}`}>
                    {STATUS_CN[b.status] || b.status}
                  </span>
                </td>
                <td className="p-3 text-gray-600">{b.source_type}</td>
                <td className="p-3">
                  {b.processed_files}/{b.total_files}
                  {b.skipped_files > 0 && <span className="text-gray-400 ml-1">(跳过{b.skipped_files})</span>}
                  {b.failed_files > 0 && <span className="text-red-400 ml-1">(失败{b.failed_files})</span>}
                </td>
                <td className="p-3 text-gray-500">{b.created_at?.slice(0, 16).replace('T', ' ')}</td>
              </tr>
            ))}
            {batches.length === 0 && (
              <tr><td colSpan={5} className="p-6 text-center text-gray-400">暂无批次</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
