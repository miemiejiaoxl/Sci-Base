import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import api from '../api'
import { useWebSocket } from '../useWebSocket'

const STATUS_CN = {
  pending: '等待中',
  processing: '处理中',
  completed: '已完成',
  failed: '失败',
  skipped: '已跳过',
}

export default function BatchDetailPage() {
  const { id } = useParams()
  const [batch, setBatch] = useState(null)
  const [files, setFiles] = useState([])
  const [preview, setPreview] = useState(null)
  const wsMsg = useWebSocket(`/ws/batches/${id}`)

  const load = async () => {
    const [b, f] = await Promise.all([
      api.get(`/batches/${id}`),
      api.get(`/batches/${id}/files`),
    ])
    setBatch(b.data)
    setFiles(f.data)
  }

  useEffect(() => { load() }, [id])
  useEffect(() => { if (wsMsg) load() }, [wsMsg])

  const showPreview = async (fileId) => {
    const res = await api.get(`/files/${fileId}/markdown`)
    setPreview(res.data.content)
  }

  const downloadFile = async (fileId) => {
    const res = await api.get(`/files/${fileId}/download-url`)
    if (res.data.original) window.open(res.data.original, '_blank')
  }

  if (!batch) return <p className="text-gray-500">加载中...</p>

  const progress = batch.total_files > 0
    ? Math.round(((batch.processed_files + batch.skipped_files + batch.failed_files) / batch.total_files) * 100)
    : 0

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold">{batch.name}</h1>
        <span className="text-sm px-3 py-1 rounded bg-blue-100 text-blue-800">
          {STATUS_CN[batch.status] || batch.status}
        </span>
      </div>

      <div className="bg-white rounded-lg shadow p-4">
        <div className="flex items-center gap-4 mb-2">
          <span className="text-sm text-gray-600">进度: {progress}%</span>
          <span className="text-sm text-gray-600">
            完成 {batch.processed_files} / 跳过 {batch.skipped_files} / 失败 {batch.failed_files} / 总计 {batch.total_files}
          </span>
        </div>
        <div className="bg-gray-200 rounded-full h-2">
          <div className="bg-blue-500 h-2 rounded-full transition-all" style={{ width: `${progress}%` }} />
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-lg shadow overflow-hidden">
          <h2 className="p-3 bg-gray-50 font-medium text-sm">文件列表</h2>
          <div className="max-h-96 overflow-y-auto">
            {files.map(f => (
              <div key={f.id} className="border-t px-3 py-2 flex items-center justify-between text-sm">
                <div className="flex-1 truncate">{f.filename}</div>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-gray-500">{STATUS_CN[f.status]}</span>
                  {f.file_id && (
                    <>
                      <button onClick={() => showPreview(f.file_id)} className="text-blue-500 text-xs hover:underline">预览</button>
                      <button onClick={() => downloadFile(f.file_id)} className="text-green-500 text-xs hover:underline">下载</button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-white rounded-lg shadow overflow-hidden">
          <h2 className="p-3 bg-gray-50 font-medium text-sm">Markdown 预览</h2>
          <div className="p-4 max-h-96 overflow-y-auto prose prose-sm">
            {preview ? <ReactMarkdown>{preview}</ReactMarkdown> : <p className="text-gray-400">点击文件"预览"查看解析结果</p>}
          </div>
        </div>
      </div>
    </div>
  )
}
