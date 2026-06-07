import { Routes, Route, NavLink } from 'react-router-dom'
import DashboardPage from './pages/DashboardPage'
import UploadPage from './pages/UploadPage'
import BatchesPage from './pages/BatchesPage'
import BatchDetailPage from './pages/BatchDetailPage'

const NAV = [
  { to: '/', label: '仪表盘' },
  { to: '/upload', label: '上传解析' },
  { to: '/batches', label: '批次列表' },
]

export default function App() {
  return (
    <div className="min-h-screen bg-gray-50">
      <nav className="bg-white shadow px-6 py-3 flex gap-6 items-center">
        <span className="font-bold text-lg text-blue-700">MinerU 批处理</span>
        {NAV.map(n => (
          <NavLink
            key={n.to}
            to={n.to}
            end
            className={({ isActive }) =>
              `text-sm ${isActive ? 'text-blue-600 font-medium' : 'text-gray-600 hover:text-blue-500'}`
            }
          >
            {n.label}
          </NavLink>
        ))}
      </nav>
      <main className="max-w-6xl mx-auto p-6">
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/upload" element={<UploadPage />} />
          <Route path="/batches" element={<BatchesPage />} />
          <Route path="/batches/:id" element={<BatchDetailPage />} />
        </Routes>
      </main>
    </div>
  )
}
