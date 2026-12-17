<script setup>
import { ElMessageBox, ElTooltip } from 'element-plus'
import { QuestionFilled } from '@element-plus/icons-vue'
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

import { createShot, getScenePage, getShotPage, updateShot } from '@/api/shot-grid/shots'
import { episodeTitle, secondsToDurationMs, shotErrorState } from '@/views/shot/shotPresentation'
import ReviewReferenceInput from '@/components/review/ReviewReferenceInput.vue'
import { useReviewReferenceAttachments } from '@/composables/useReviewReferenceAttachments'
import ProjectDrawer from '@/views/project/components/ProjectDrawer.vue'
import ProjectModal from '@/views/project/components/ProjectModal.vue'

const props = defineProps({
  projectId: { type: Number, required: true },
  operationGeneration: { type: Number, required: true },
  episodes: { type: Array, required: true },
  initialEpisodeId: { type: [Number, String], default: '' },
  initialSceneId: { type: [Number, String], default: '' },
  shot: { type: Object, default: null },
  field: { type: String, default: '' },
  embedded: { type: Boolean, default: false }
})
const emit = defineEmits(['close', 'saved', 'refresh'])
const operationContext = Object.freeze({
  projectId: Number(props.projectId),
  shotId: props.shot?.shotId ? Number(props.shot.shotId) : null,
  operationGeneration: Number(props.operationGeneration)
})
const shotFormRef = ref(null)
const identityEditable = computed(() => !props.shot || props.shot.allowedActions?.includes('shot.editIdentity'))
const shows = key => !props.field || props.field === key
const fieldTitles = { shotNo: '镜头号', scene: '场次', durationSeconds: '时长', description: '制作内容', parameters: '镜头参数', dialogue: '台词 / 对白', soundEffect: '音效', colorReference: '色调参考', remark: '备注', references: '参考内容' }
const busy = ref(false)
const scenesLoading = ref(false)
const scenes = ref([])
const validationMessage = ref('')
const requestError = ref(null)
let scenesController = null

const { referenceAttachments, addReferenceFile, removeReferenceFile, resetReferenceAttachments, uploadPendingReferenceFiles } = useReviewReferenceAttachments({
  canEdit: () => !busy.value,
  isCurrent: () => Number(props.projectId) === operationContext.projectId && Number(props.operationGeneration) === operationContext.operationGeneration
})
resetReferenceAttachments((props.shot?.shotReferenceFiles || []).map(file => ({ ...file })))

const form = reactive({
  referenceDescription: props.shot?.shotReferenceDescription || '',
  referenceFileIds: referenceAttachments,
  episodeId: props.shot?.episodeId
    ? String(props.shot.episodeId)
    : (props.initialEpisodeId ? String(props.initialEpisodeId) : ''),
  sceneId: props.shot?.sceneId
    ? String(props.shot.sceneId)
    : (props.initialSceneId ? String(props.initialSceneId) : ''),
  durationSeconds: props.shot ? Number(props.shot.durationMs || 0) / 1000 : 0,
  shotSize: props.shot?.shotSize || '',
  cameraPosition: props.shot?.cameraPosition || '',
  cameraMovement: props.shot?.cameraMovement || '',
  focalLength: props.shot?.focalLength || '',
  description: props.shot?.description || '',
  dialogue: props.shot?.dialogue || '',
  soundEffect: props.shot?.soundEffect || '',
  colorReference: props.shot?.colorReference || '',
  remark: props.shot?.remark || '',
  shotNo: props.shot?.shotNo ? String(props.shot.shotNo) : ''
})

// 仅比较可编辑字段，避免场次选项异步加载被误判为用户修改。
function editSnapshot() {
  return JSON.stringify(form)
}
let savedSnapshot = editSnapshot()
let closeConfirmationPending = false

async function confirmDiscardChanges() {
  if (busy.value || closeConfirmationPending) return false
  if (!isEdit.value || editSnapshot() === savedSnapshot) return true
  closeConfirmationPending = true
  try {
    await ElMessageBox.confirm('编辑内容尚未保存，关闭后将丢失本次修改。', '放弃未保存的修改？', {
      confirmButtonText: '放弃修改',
      cancelButtonText: '继续编辑',
      type: 'warning',
      closeOnClickModal: false,
      distinguishCancelAndClose: true
    })
    return !busy.value
  } catch {
    return false
  } finally {
    closeConfirmationPending = false
  }
}

async function requestClose() {
  if (await confirmDiscardChanges()) closeDialog()
}

const isEdit = computed(() => Boolean(props.shot?.shotId))
const duplicate = ref(false)
const canSubmit = computed(() => !busy.value && !scenesLoading.value && !duplicate.value)
const currentEpisode = computed(() => props.episodes.find(item => String(item.episodeId) === form.episodeId))
const currentScene = computed(() => scenes.value.find(item => String(item.sceneId) === form.sceneId))
const sceneTitle = scene => `场 ${scene.sceneNo ?? Number(scene.sceneCode)} · ${scene.sceneName || '未命名'}`
const MAX_SHOT_NO = 214748364
const shotCode = computed(() => {
  const raw = String(form.shotNo ?? '').trim()
  const number = Number(raw)
  return /^[0-9]+$/.test(raw) && number > 0 && number <= MAX_SHOT_NO ? String(number).padStart(4, '0') : ''
})

// 只查询当前场次的一个编号。归档记录与并发冲突仍由创建接口校验。
watch([() => form.sceneId, shotCode], ([sceneId, code], _, onCleanup) => {
  if (isEdit.value) return
  duplicate.value = false
  if (requestError.value?.status === 409) requestError.value = null
  if (!sceneId || !code) return
  const controller = new AbortController()
  const timer = setTimeout(async () => {
    if (busy.value) return
    try {
      const result = await getShotPage(operationContext.projectId, {
        sceneId: Number(sceneId), shotNoStart: Number(code), shotNoEnd: Number(code), pageNum: 1, pageSize: 1
      }, { signal: controller.signal })
      if (controller.signal.aborted || busy.value) return
      duplicate.value = Boolean(result.rows?.some(row => Number(row.sceneId) === Number(sceneId) && Number(row.shotNo) === Number(code)))
    } catch {
      // 查询失败时仍可提交，由服务端执行最终查重。
    }
  }, 350)
  onCleanup(() => {
    clearTimeout(timer)
    controller.abort()
  })
})

const positiveIdRule = message => ({
  validator: (_rule, value, callback) => {
    const id = Number(value)
    if (!Number.isSafeInteger(id) || id <= 0) {
      callback(new Error(message))
      return
    }
    callback()
  },
  trigger: 'change'
})
const shotFormRules = {
  referenceDescription: [{ max: 10000, message: '参考说明不能超过 10000 字', trigger: 'blur' }],
  episodeId: [positiveIdRule('请选择有效集')],
  sceneId: [positiveIdRule('请选择有效场次')],
  shotNo: [{
    validator: (_rule, value, callback) => {
      if (isEdit.value && !identityEditable.value) { callback(); return }
      const shotNo = Number(value)
      if (!/^[0-9]+$/.test(String(value).trim()) || !Number.isSafeInteger(shotNo) || shotNo <= 0 || shotNo > MAX_SHOT_NO) {
        callback(new Error('镜头号须为 1 至 214748364 的整数'))
        return
      }
      callback()
    },
    trigger: 'change'
  }],
  durationSeconds: [{
    validator: (_rule, value, callback) => {
      try {
        secondsToDurationMs(value)
        callback()
      } catch (error) {
        callback(new Error(error.message))
      }
    },
    trigger: 'change'
  }],
  shotSize: [{ max: 500, message: '景别不能超过 500 个字符', trigger: 'blur' }],
  cameraPosition: [{ max: 500, message: '机位不能超过 500 个字符', trigger: 'blur' }],
  cameraMovement: [{ max: 500, message: '镜头运动不能超过 500 个字符', trigger: 'blur' }],
  focalLength: [{ max: 500, message: '焦段不能超过 500 个字符', trigger: 'blur' }],
  remark: [{ max: 2000, message: '备注不能超过 2000 个字符', trigger: 'blur' }]
}

async function loadScenes(resetScene = false) {
  scenesController?.abort()
  scenes.value = []
  if (resetScene) {
    form.sceneId = ''
    if (!isEdit.value) form.shotNo = ''
    shotFormRef.value?.clearValidate('sceneId')
    shotFormRef.value?.clearValidate('shotNo')
  }
  const episodeId = Number(form.episodeId)
  if (!Number.isSafeInteger(episodeId) || episodeId <= 0) return
  const controller = new AbortController()
  scenesController = controller
  scenesLoading.value = true
  try {
    const loaded = []
    for (let pageNum = 1; ; pageNum++) {
      const response = await getScenePage(operationContext.projectId, episodeId,
        { pageNum, pageSize: 100, lifecycleStatus: 'active', orderByColumn: 'sceneNo', isAsc: 'ascending' },
        { signal: controller.signal })
      if (controller.signal.aborted || scenesController !== controller) return
      loaded.push(...(response.rows || []))
      if (!response.hasNext) break
    }
    scenes.value = loaded
    if (form.sceneId && !scenes.value.some(scene => String(scene.sceneId) === String(form.sceneId))) {
      form.sceneId = ''
      if (!isEdit.value) form.shotNo = ''
    }
    if (!form.sceneId && scenes.value.length === 1) form.sceneId = String(scenes.value[0].sceneId)
  } catch (error) {
    if (error?.code !== 'ERR_CANCELED') requestError.value = shotErrorState(error, '场次选项加载失败')
  } finally {
    if (scenesController === controller) scenesLoading.value = false
  }
}

function changeScene() {
  if (!isEdit.value) form.shotNo = ''
  shotFormRef.value?.clearValidate('shotNo')
}

function optionalText(value) {
  const normalized = String(value || '').trim()
  return normalized || null
}

function buildPayload() {
  const sceneId = Number(form.sceneId)
  const durationSeconds = Number(form.durationSeconds)
  const shotNo = Number(form.shotNo)
  if (!Number.isSafeInteger(sceneId) || sceneId <= 0) throw new Error('请选择有效场次')
  const durationMs = secondsToDurationMs(durationSeconds)
  if ((!isEdit.value || identityEditable.value) && (!Number.isSafeInteger(shotNo) || shotNo <= 0 || shotNo > MAX_SHOT_NO)) throw new Error('镜头号须为 1 至 214748364 的整数')
  const description = form.description.trim()
  const payload = {
    sceneId,
    durationMs,
    shotSize: optionalText(form.shotSize),
    cameraPosition: optionalText(form.cameraPosition),
    cameraMovement: optionalText(form.cameraMovement),
    focalLength: optionalText(form.focalLength),
    description,
    referenceDescription: optionalText(form.referenceDescription),
    dialogue: optionalText(form.dialogue),
    soundEffect: optionalText(form.soundEffect),
    colorReference: optionalText(form.colorReference),
    remark: optionalText(form.remark),
    assetIds: isEdit.value ? (props.shot.assets || []).map(asset => asset.assetId) : []
  }
  if (!isEdit.value || identityEditable.value) payload.shotNo = shotNo
  if (isEdit.value) payload.lockVersion = props.shot.lockVersion
  return payload
}

async function submit() {
  if (!canSubmit.value) return
  busy.value = true
  validationMessage.value = ''
  requestError.value = null
  const valid = shotFormRef.value
    ? await shotFormRef.value.validate().catch(() => false)
    : false
  if (!valid) {
    busy.value = false
    return
  }
  let payload
  try { payload = buildPayload() } catch (error) { validationMessage.value = error.message; busy.value = false; return }
  try {
    payload.referenceFileIds = await uploadPendingReferenceFiles()
    const response = isEdit.value
      ? await updateShot(operationContext.projectId, operationContext.shotId, payload)
      : await createShot(operationContext.projectId, payload)
    savedSnapshot = editSnapshot()
    emit('saved', response.data, operationContext)
  } catch (error) {
    requestError.value = shotErrorState(error, isEdit.value ? '镜头修改失败' : '镜头创建失败')
  } finally { busy.value = false }
}

function closeDialog() {
  if (busy.value) return
  shotFormRef.value?.resetFields()
  shotFormRef.value?.clearValidate()
  validationMessage.value = ''
  requestError.value = null
  emit('close')
}

watch(() => form.episodeId, () => loadScenes(true))
onMounted(() => {
  if (!props.field || props.field === 'scene') loadScenes(false)
  if (props.embedded) nextTick(() => shotFormRef.value?.$el.querySelector('input, textarea')?.focus())
})
onBeforeUnmount(() => {
  scenesController?.abort()
})
</script>

<template>
  <component
    :is="embedded ? 'div' : isEdit ? ProjectDrawer : ProjectModal"
    :title="isEdit ? `编辑 ${[shot.episodeCode, shot.sceneCode, shot.shotCode].filter(Boolean).join(' / ')}` : '新建镜头'"
    :description="isEdit ? '点击字段修改；目录已冻结的镜头不能改号或换场次。' : '选好集和场次，再填写镜头号。可以跳号，例如输入 10 会显示为 0010。'"
    :busy="busy"
    v-bind="isEdit ? { closeGuard: confirmDiscardChanges } : {}"
    wide
    @close="closeDialog"
  >
    <strong v-if="embedded" class="shot-form__inline-title">编辑{{ fieldTitles[field] }}</strong>
    <el-form ref="shotFormRef" :class="{ 'shot-form--inline': embedded }" :model="form" :rules="shotFormRules" class="shot-form" size="default" label-position="top" aria-label="镜头信息表单">
      <el-card v-if="!field || ['shotNo', 'scene', 'durationSeconds'].includes(field)" shadow="never" class="shot-form__section">
        <template #header><div class="shot-form__section-heading"><strong>基本信息</strong><span>{{ !isEdit ? '同一场次的镜头号不能重复，时长可稍后填写' : identityEditable ? '确定镜头归属与编号' : '已有制作目录，编号和场次已冻结' }}</span></div></template>
      <div class="shot-form__grid shot-form__grid--identity">
        <el-form-item v-if="shows('scene')" label="所属集" prop="episodeId" required><el-select v-model="form.episodeId" class="sg-select" placeholder="请选择集" :disabled="!identityEditable || busy"><el-option label="请选择集" value="" /><el-option v-for="episode in episodes" :key="episode.episodeId" :label="isEdit ? `${episode.episodeCode} ${episode.episodeName || ''}` : `${episodeTitle(episode)}（${episode.episodeCode}）`" :value="String(episode.episodeId)" /></el-select></el-form-item>
        <el-form-item v-if="shows('scene')" label="所属场次" prop="sceneId" required><el-select v-model="form.sceneId" class="sg-select" :placeholder="scenesLoading ? '正在加载…' : '请选择场次'" :disabled="!identityEditable || !form.episodeId || scenesLoading || busy" @change="changeScene"><el-option :label="scenesLoading ? '正在加载…' : '请选择场次'" value="" /><el-option v-for="scene in scenes" :key="scene.sceneId" :label="isEdit ? `${scene.sceneCode} ${scene.sceneName || ''}` : `${sceneTitle(scene)}（${scene.sceneCode}）`" :value="String(scene.sceneId)" /></el-select></el-form-item>
        <el-form-item v-if="shows('shotNo') || field === 'scene'" label="镜头号" prop="shotNo" required>
          <template #label>
            <span class="shot-form__label-help">镜头号<el-tooltip v-if="!isEdit" placement="top" :show-after="200" content="镜头号可跳号，无需从 0001 开始，同场次不可重复；显示时自动补齐至少四位，创建不会改变其他镜头编号。"><el-icon tabindex="0" aria-label="镜头号填写说明" class="shot-form__help-icon"><QuestionFilled /></el-icon></el-tooltip></span>
          </template>
          <el-input v-model="form.shotNo" inputmode="numeric" maxlength="9" placeholder="例如：0010、0030" :disabled="!identityEditable || !form.sceneId || busy" @keyup.enter="submit" /></el-form-item>
        <el-form-item v-if="shows('durationSeconds')" label="时长（秒）" prop="durationSeconds"><el-input-number v-model="form.durationSeconds" :min="0" :step="0.001" :precision="3" controls-position="right" :disabled="busy" /></el-form-item>
      </div>
      <section v-if="!isEdit" class="shot-location" aria-live="polite">
        <span v-if="!episodes.length">请先新建集，再添加场次和镜头。</span>
        <span v-else-if="!currentEpisode">请选择镜头所属的集和场次</span>
        <span v-else-if="scenesLoading">正在加载场次…</span>
        <span v-else-if="!scenes.length && !requestError">本集还没有场次，请先新建场次。</span>
        <template v-else>
          <span>镜头位置预览</span>
          <div>{{ episodeTitle(currentEpisode) }}</div>
          <div class="shot-location__scene">{{ currentScene ? sceneTitle(currentScene) : '请选择场次' }}</div>
          <strong v-if="currentScene" :class="{ 'is-duplicate': duplicate }">{{ shotCode ? `镜头 ${shotCode}` : '请填写镜头号' }}{{ duplicate ? ' 已存在，请换一个编号' : '' }}</strong>
        </template>
      </section>
      </el-card>
      <el-card v-if="shows('description')" shadow="never" class="shot-form__section shot-form__section--content">
        <template #header><div class="shot-form__section-heading"><strong>制作内容</strong><span>选填，可在制作过程中补充</span></div></template>
      <el-form-item class="shot-form__full" label="制作内容描述" prop="description"><el-input v-model="form.description" type="textarea" :autosize="{ minRows: 4, maxRows: 8 }" placeholder="描述画面主体、动作与场景，让制作人明确本镜头要完成什么" :disabled="busy" /></el-form-item>
      </el-card>
      <el-card v-if="shows('parameters')" shadow="never" class="shot-form__section">
        <template #header><div class="shot-form__section-heading"><strong>镜头参数</strong><span>选填，补充画面与拍摄要求</span></div></template>
      <div class="shot-form__grid shot-form__grid--parameters">
        <el-form-item label="景别" prop="shotSize"><el-input v-model="form.shotSize" maxlength="500" placeholder="如：近景" :disabled="busy" /></el-form-item>
        <el-form-item label="机位" prop="cameraPosition"><el-input v-model="form.cameraPosition" maxlength="500" :disabled="busy" /></el-form-item>
        <el-form-item label="焦段" prop="focalLength"><el-input v-model="form.focalLength" maxlength="500" placeholder="支持 35/25 等文本" :disabled="busy" /></el-form-item>
      <el-form-item label="镜头运动" prop="cameraMovement"><el-input v-model="form.cameraMovement" maxlength="500" :disabled="busy" /></el-form-item>

      </div>
      </el-card>
      <el-card v-if="!field || ['dialogue', 'soundEffect', 'colorReference', 'remark'].includes(field)" shadow="never" class="shot-form__section">
        <template #header><div class="shot-form__section-heading"><strong>补充说明</strong><span>选填，提供声音、色调及其他要求</span></div></template>
      <div class="shot-form__grid shot-form__grid--text">
        <el-form-item v-if="shows('dialogue')" label="台词 / 对白" prop="dialogue"><el-input v-model="form.dialogue" type="textarea" :rows="3" :disabled="busy" /></el-form-item>
        <el-form-item v-if="shows('soundEffect')" label="音效" prop="soundEffect"><el-input v-model="form.soundEffect" type="textarea" :rows="3" :disabled="busy" /></el-form-item>
        <el-form-item v-if="shows('colorReference')" label="色调参考" prop="colorReference"><el-input v-model="form.colorReference" type="textarea" :rows="3" :disabled="busy" /></el-form-item>
        <el-form-item v-if="shows('remark')" label="备注" prop="remark"><el-input v-model="form.remark" type="textarea" :rows="3" maxlength="2000" show-word-limit :disabled="busy" /></el-form-item>
      </div>
      </el-card>
      <el-card v-if="shows('references')" shadow="never" class="shot-form__section">
        <template #header><div class="shot-form__section-heading"><strong>参考内容</strong><span>选填，供制作人查阅</span></div></template>
        <div class="shot-form__references">
          <el-form-item label="参考说明" prop="referenceDescription"><el-input v-model="form.referenceDescription" type="textarea" :rows="4" maxlength="10000" show-word-limit placeholder="填写画面风格、参考链接或素材使用说明" :disabled="busy" /></el-form-item>
          <el-form-item label="参考附件" prop="referenceFileIds"><ReviewReferenceInput :files="referenceAttachments" :disabled="busy" @add="addReferenceFile" @remove="removeReferenceFile" /></el-form-item>
        </div>
      </el-card>
      <p v-if="isEdit && !embedded && shot.assets?.length" class="shot-form__hint">当前 {{ shot.assets.length }} 项关联资产将保持不变；如需调整，请前往资产管理。</p>
      <el-alert v-if="validationMessage || requestError" class="shot-form__alert" :type="requestError ? 'error' : 'warning'" :closable="false" show-icon :title="requestError?.title || '请检查表单'"><div class="form-alert-content"><p>{{ requestError?.message || validationMessage }}</p><el-button v-if="requestError?.status === 409" link type="primary" @click="emit('refresh')">刷新镜头后重试</el-button></div></el-alert>
      <footer v-if="!isEdit || embedded"><el-button :disabled="busy" @click="requestClose">取消</el-button><el-button type="primary" :loading="busy" :disabled="!canSubmit" @click="submit">{{ isEdit ? '保存修改' : '创建镜头' }}</el-button></footer>
    </el-form>
    <template v-if="isEdit && !embedded" #footer>
      <footer><el-button :disabled="busy" @click="requestClose">取消</el-button><el-button type="primary" :loading="busy" :disabled="!canSubmit" @click="submit">保存修改</el-button></footer>
    </template>
  </component>
</template>

<style scoped>
.shot-location{display:grid;gap:5px;margin-top:22px;padding:12px 16px;background:var(--sg-surface-soft);border:1px solid var(--sg-border);border-radius:10px;font-size:14px;overflow-wrap:anywhere}
.shot-location span{color:var(--sg-text-secondary);font-size:13px}
.shot-location__scene,.shot-location strong{margin-left:8px;padding-left:16px;border-left:1px solid var(--sg-border)}
.shot-location strong{margin-left:24px;color:var(--el-color-primary)}
.shot-location .is-duplicate{color:var(--el-color-danger)}

.shot-form__inline-title { display: block; margin-bottom: 12px; color: var(--sg-text); }
.shot-form--inline { max-height: 65vh; overflow: auto; }
.shot-form--inline .shot-form__grid { grid-template-columns: 1fr; gap: 12px; }
.shot-form--inline :deep(.el-card__header) { display: none; }
.shot-form--inline .shot-form__section { border: 0; }
.shot-form--inline :deep(.el-card__body) { padding: 0; }

.shot-form__references{display:grid;gap:16px}
.shot-form__section { --el-card-padding: 16px; border-color: var(--sg-border); border-radius: 10px; }
.shot-form__section :deep(.el-card__header) { padding: 12px 16px; background: var(--sg-surface-soft); }
.shot-form__section-heading { display: flex; align-items: baseline; flex-wrap: wrap; gap: 6px 12px; }
.shot-form__section-heading strong { font-size: 14px; color: var(--sg-text); }
.shot-form__section-heading span { font-size: 12px; color: var(--sg-text-muted); }
.shot-form__section--content :deep(.el-textarea__inner) { line-height: 1.7; }
.shot-form :deep(.el-input__inner), .shot-form :deep(.el-textarea__inner), .shot-form :deep(.el-select__wrapper) { font-size: 12px; }

.shot-form{display:grid;gap:16px}.shot-form__grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.shot-form__grid--text{align-items:start}.shot-form:deep(.el-form-item){margin-bottom:0}.shot-form:deep(.el-form-item__label){height:auto;margin-bottom:0;padding-bottom:6px;color:var(--sg-text);font-size:12px;font-weight:650;line-height:1.2}.shot-form:deep(.el-select),.shot-form:deep(.el-input-number){width:100%}.shot-form__hint{margin:0;padding:12px;color:var(--sg-text-muted);font-size:12px;background:rgba(255,255,255,.025);border-radius:9px}.form-alert-content{display:grid;gap:5px}.form-alert-content p{margin:0}.form-alert-content code,.form-alert-content small{color:var(--sg-text-muted);font-size:11px}.form-alert-content:deep(.el-button){width:max-content;margin:0;padding:0}footer{display:flex;gap:10px;justify-content:flex-end}@media(max-width:700px){.shot-form__grid{grid-template-columns:1fr}}
.shot-form__grid--identity{grid-template-columns:repeat(4,minmax(0,1fr));align-items:start}
@media(max-width:700px){.shot-form__grid--identity{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:420px){.shot-form__grid--identity{grid-template-columns:1fr}}
.shot-form__label-help{display:inline-flex;align-items:center;gap:5px}.shot-form__help-icon{color:var(--sg-text-muted);cursor:help}
.shot-form__grid--parameters{grid-template-columns:repeat(2,minmax(0,1fr))}
@media(max-width:700px){.shot-form__grid--parameters{grid-template-columns:1fr}}
</style>
