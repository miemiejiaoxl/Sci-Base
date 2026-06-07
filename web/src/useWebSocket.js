import { useEffect, useRef, useState } from 'react'

export function useWebSocket(url) {
  const [lastMessage, setLastMessage] = useState(null)
  const wsRef = useRef(null)
  const closedRef = useRef(false)

  useEffect(() => {
    closedRef.current = false
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const wsUrl = `${protocol}//${window.location.host}${url}`

    function connect() {
      if (closedRef.current) return
      const ws = new WebSocket(wsUrl)

      ws.onmessage = (e) => {
        try {
          setLastMessage(JSON.parse(e.data))
        } catch {}
      }

      ws.onclose = () => {
        if (!closedRef.current) {
          setTimeout(connect, 3000)
        }
      }

      wsRef.current = ws
    }

    connect()

    return () => {
      closedRef.current = true
      if (wsRef.current) {
        wsRef.current.close()
      }
    }
  }, [url])

  return lastMessage
}
