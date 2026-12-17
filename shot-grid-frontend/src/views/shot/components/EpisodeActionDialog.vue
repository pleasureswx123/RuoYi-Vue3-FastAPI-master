<script setup>
import { onBeforeUnmount, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { deleteEpisode, deleteScene, forceDeleteScene, updateEpisode } from '@/api/shot-grid/shots'

const props = defineProps({ target: { type: Object, required: true }, canViewChildren: Boolean, canForceDelete: Boolean })
const emit = defineEmits(['saved', 'close', 'stale', 'children'])
const { projectId, episode, scene, action } = props.target
const deleting = action !== 'edit'
const kind = scene ? '场次' : '集'
const blocked = ref(false)
const label = episode.episodeName || `第 ${episode.episodeNo} 集`
const force = ref(false)
const form = reactive({ reason: '', name: episode.episodeName || '' })
const rules = {
  reason: [{ required: true, whitespace: true, message: '请填写删除原因' }, { max: 500, message: '原因不能超过 500 字' }],
  name: [{ required: true, whitespace: true, message: '请输入集名称' }, { max: 200, message: '集名称最多 200 个字符' }] }
const formRef = ref(null)
const saving = ref(false)
const error = ref('')
const stale = ref(false)
let disposed = false
onBeforeUnmount(() => { disposed = true })
function close() {
  if (!saving.value) emit('close')
}
async function save() {
  if (saving.value || stale.value) return
  saving.value = true
  try {
    if ((!deleting || force.value) && !await formRef.value.validate().catch(() => false)) return
    if (disposed || (force.value && !props.canForceDelete)) return
    error.value = ''
    const data = { lockVersion: (scene || episode).lockVersion }
    let savedEpisode = episode
    let deletion
    if (force.value) deletion = await forceDeleteScene(projectId, scene.sceneId, { ...data, reason: form.reason.trim() })
    else if (scene) await deleteScene(projectId, scene.sceneId, data)
    else if (deleting) await deleteEpisode(projectId, episode.episodeId, data)
    else savedEpisode = (await updateEpisode(projectId, episode.episodeId, { ...data, episodeName: form.name.trim() })).data
    if (disposed) return
    const purges = deletion?.data?.purges || []
    if (purges.length) ElMessage.info('场次和镜头已删除，已提交文件清理。进度可在「文件与 NAS」查看。')
    else ElMessage.success(deleting ? `${kind}已删除` : '集名称已更新')
    emit('saved', { projectId, action, episode: savedEpisode, scene, forced: force.value, purges })
  } catch (failure) {
    if (disposed) return
    error.value = failure.message || '操作失败，请重试'
    blocked.value = ['SG_EPISODE_NOT_EMPTY', 'SG_SCENE_NOT_EMPTY'].includes(failure.errorKey || failure.code)
    if (failure.errorKey === 'SG_OPTIMISTIC_LOCK_CONFLICT' || failure.code === 'SG_OPTIMISTIC_LOCK_CONFLICT') {
      stale.value = true
      emit('stale')
    }
  } finally { saving.value = false }
}
</script>

<template>
  <el-dialog :model-value="true" :title="deleting ? `删除${kind}` : '重命名集'" width="min(420px, 92vw)" append-to-body destroy-on-close
    :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" @close="close">
    <p>{{ episode.episodeCode }} · {{ label }}<template v-if="scene"> / 场 {{ scene.sceneNo }} · {{ scene.sceneName || '未命名' }}</template></p>
    <p v-if="deleting">确认删除这个{{ kind }}？删除后可以重新使用{{ scene ? '场次号' : '集号' }}。</p>
    <el-form v-else ref="formRef" :model="form" :rules="rules" label-position="top">
      <el-form-item label="集名称" prop="name"><el-input v-model="form.name" maxlength="200" :disabled="saving || stale" @keydown.enter.prevent="save" /></el-form-item>
    </el-form>
    <template v-if="scene && deleting && canForceDelete">
      <el-checkbox v-model="force" :disabled="saving || stale" @change="error = ''; blocked = false">强制删除场次及全部镜头</el-checkbox>
      <el-form v-if="force" ref="formRef" :model="form" :rules="rules" label-position="top">
        <el-alert type="warning" :closable="false" title="将永久删除本场全部镜头、任务、制作历史及其独占的 NAS 和平台文件，包括已完成的任务，无法恢复。" />
        <p>其他场次编号不变。原场次号可立即重建，同名镜头目录需等待文件清理完成。</p>
        <el-form-item label="删除原因" prop="reason">
          <el-input v-model="form.reason" type="textarea" :rows="3" maxlength="500" show-word-limit :disabled="saving || stale" />
        </el-form-item>
      </el-form>
    </template>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <template #footer>
      <el-button v-if="blocked && canViewChildren" type="primary" plain @click="emit('children')">{{ scene ? '查看场内镜头' : '查看集内场次' }}</el-button>
      <el-button :disabled="saving" @click="close">取消</el-button>
      <el-button :type="deleting ? 'danger' : 'primary'" :loading="saving" :disabled="stale" @click="save">{{ force ? '确认强制删除' : deleting ? '确认删除' : '保存名称' }}</el-button>
    </template>
  </el-dialog>
</template>
