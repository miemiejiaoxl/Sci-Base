import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import api from '../api'

export default function UploadPage() {
  const [mode, setMode] = useState('upload')
  const [files, setFiles] = useState([])
  const [path, setPath] = useState('')
  const [tag, setTag] = useState('')
  const [loading, setLoading] = useState(false)
  const navigate = useNavigate()

  const handleUpload = async () => {
    if (mode === 'upload' && files.length === 0) return
    if (mode === 'path' && !path.trim()) return
    setLoading(true)

    try {
      if (mode === 'upload') {
        const form = new FormData()
        files.forEach(f => form.append('files', f))
        if (tag) form.append('tag', tag)
        const res = await api.post('/batches/upload', form)
        navigate(`/batches/${res.data.batch_id}`)
      } else {
        const form = new FormData()
        form.append('path', path)
        if (tag) form.append('tag', tag)
        const res = await api.post('/batches/path-input', form)
        navigate(`/batches/${res.data.batch_id}`)
      }
    } catch (e) {
      alert(e.response?.data?.detail || '提交失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold">上传解析</h1>

      <div className="flex gap-4">
        <button
          onClick={() => setMode('upload')}
          className={`px-4 py-2 rounded ${mode === 'upload' ? 'bg-blue-600 text-white' : 'bg-gray-200'}`}
        >
          文件上传
        </button>
        <button
          onClick={() => setMode('path')}
          className={`px-4 py-2 rounded ${mode === 'path' ? 'bg-blue-600 text-white' : 'bg-gray-200'}`}
        >
          路径输入
        </button>
      </div>

      <div className="bg-white rounded-lg shadow p-6 space-y-4">
        {mode === 'upload' ? (
          <div>
            <label className="block text-sm font-medium mb-2">选择 PDF 文件</label>
            <input
              type="file"
              multiple
              accept=".pdf"
              onChange={e => setFiles(Array.from(e.target.files))}
              className="block w-full text-sm border rounded p-2"
            />
            {files.length > 0 && (
              <p className="text-sm text-gray-500 mt-2">已选择 {files.length} 个文件</p>
            )}
          </div>
        ) : (
          <div>
            <label className="block text-sm font-medium mb-2">服务器路径（目录或单文件）</label>
            <input
              type="text"
              value={path}
              onChange={e => setPath(e.target.value)}
              placeholder="例: D:\papers\batch01"
              className="block w-full border rounded p-2"
            />
          </div>
        )}

        <div>
          <label className="block text-sm font-medium mb-2">标签（可选）</label>
          <input
            type="text"
            value={tag}
            onChange={e => setTag(e.target.value)}
            placeholder="用于标记本批次"
            className="block w-full border rounded p-2"
          />
        </div>

        <button
          onClick={handleUpload}
          disabled={loading}
          className="bg-blue-600 text-white px-6 py-2 rounded hover:bg-blue-700 disabled:opacity-50"
        >
          {loading ? '提交中...' : '开始解析'}
        </button>
      </div>
    </div>
  )
}
