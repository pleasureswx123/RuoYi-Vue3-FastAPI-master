import { watch } from 'vue'
import { ElMessage } from 'element-plus'
import { listTargetPurges } from '@/api/shot-grid/targetPurges'

// 只跟踪当前会话主动删除的镜头，历史记录由文件中心按需加载。
export function useShotPurgeNotifications(session) {
  watch(() => [session.activeProjectId, ...session.pendingShotPurges], ([projectId, ...ids], _, onCleanup) => {
    if (!projectId || !ids.length) return
    const controller = new AbortController()
    const { signal } = controller
    let timer
    onCleanup(() => {
      clearTimeout(timer)
      controller.abort()
    })
    const outstanding = new Set(ids)
    let failed = false
    async function check() {
      try {
        for (let pageNum = 1; outstanding.size; pageNum++) {
          const result = await listTargetPurges(projectId, { targetKind: 'shot', unfinishedOnly: false, pageNum, pageSize: 100 }, signal)
          if (signal.aborted) return
          for (const row of result.rows || []) {
            if (!outstanding.has(row.purgeId)) continue
            if (row.purgeStatus === 'succeeded') outstanding.delete(row.purgeId)
            else if (row.purgeStatus === 'failed') {
              outstanding.delete(row.purgeId)
              if (!failed) ElMessage.error('镜头文件清理失败，请到「文件与 NAS」查看原因并重试。')
              failed = true
            } else if (row.workerEnabled === false && row.purgeStatus !== 'processing') {
              ElMessage.warning('当前环境未启用清理服务，NAS 文件尚未清理。请联系管理员。')
              session.pendingShotPurges = []
              return
            }
          }
          if (!result.hasNext || !result.rows?.length) break
        }
        if (!outstanding.size) {
          if (!failed) ElMessage.success('镜头及关联的独占文件已永久删除，原镜头编号可重新使用。')
          session.pendingShotPurges = []
          return
        }
      } catch {
        if (signal.aborted) return
      }
      if (++attempts < 60) timer = setTimeout(check, 5000)
      else session.pendingShotPurges = []
    }
    let attempts = 0
    timer = setTimeout(check, 1500)
  })
}
