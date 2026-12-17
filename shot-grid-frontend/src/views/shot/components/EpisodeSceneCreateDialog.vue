<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

import { createEpisode, createScene, getEpisodePage, getScenePage } from '@/api/shot-grid/shots'
import ProjectModal from '@/views/project/components/ProjectModal.vue'
import { episodeTitle, shotErrorState } from '@/views/shot/shotPresentation'

const props = defineProps({
  projectId: { type: Number, required: true },
  projectName: { type: String, default: '' },
  mode: { type: String, required: true, validator: value => ['episode', 'scene'].includes(value) },
  episodes: { type: Array, default: () => [] },
  initialEpisodeId: { type: [Number, String], default: '' }
})
const emit = defineEmits(['close', 'saved'])
const formRef = ref(null)
const busy = ref(false)
const loadingSuggestion = ref(false)
const requestError = ref(null)
let suggestionController = null

const form = reactive({
  episodeId: props.initialEpisodeId ? String(props.initialEpisodeId) : '',
  number: null,
  name: '',
  description: '',
  sortOrder: 0,
  remark: ''
})
const isEpisode = computed(() => props.mode === 'episode')
const title = computed(() => isEpisode.value ? '新建集' : '新建场次')
const numberLabel = computed(() => isEpisode.value ? '集号' : '场次号')
const numberKey = computed(() => isEpisode.value ? 'episodeNo' : 'sceneNo')
const episodePreview = computed(() => episodeTitle({ episodeNo: form.number, episodeName: form.name }))
const showDetails = ref(false)
const selectedEpisode = computed(() => props.episodes.find(row => String(row.episodeId) === form.episodeId))
const siblings = ref([])
const occupied = computed(() => new Set(siblings.value.map(row => Number(row[numberKey.value]))))
const nextNumber = ref(1)
const gaps = computed(() => {
  const result = []
  for (let n = 1; n < nextNumber.value && result.length < 5; n++) {
    if (!occupied.value.has(n)) result.push(n)
  }
  return result
})
const duplicate = computed(() => occupied.value.has(form.number))
const code = number => String(number).padStart(3, '0')

function suggestedSortOrder() {
  if (isEpisode.value && form.number === 0) return form.sortOrder
  const before = siblings.value.filter(row => row[numberKey.value] < form.number).at(-1)
  const after = siblings.value.find(row => row[numberKey.value] > form.number)
  if (!after) return form.sortOrder
  const low = Number(before?.sortOrder || 0)
  const high = Number(after.sortOrder || 0)
  return high > low ? Math.floor((low + high) / 2) : high
}

const rules = {
  episodeId: [{
    validator: (_rule, value, callback) => {
      const id = Number(value)
      if (!isEpisode.value && (!Number.isSafeInteger(id) || id <= 0)) callback(new Error('请选择所属集'))
      else callback()
    },
    trigger: 'change'
  }],
  number: [{
    validator: (_rule, value, callback) => {
      const number = Number(value)
      const minimum = 0
      if (value === null || value === undefined || value === '' || !Number.isSafeInteger(number) || number < minimum) {
        callback(new Error(isEpisode.value ? '集号必须为非负整数，0 表示预告片' : '场次号必须为非负整数'))
      } else if (occupied.value.has(number)) {
        callback(new Error(`${numberLabel.value} ${number} 已存在，请更换编号`))
      } else callback()
    },
    trigger: 'change'
  }],
  name: [
    { max: 200, message: '名称不能超过 200 个字符', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (isEpisode.value) {
          callback()
          return
        }
        const name = String(value || '').trim()
        if (form.number === 0 && name !== '序') callback(new Error('000 序场的名称必须为“序”'))
        else if (Number(form.number) > 0 && name === '序') callback(new Error('非 000 场次不能使用“序”作为名称'))
        else callback()
      },
      trigger: ['blur', 'change']
    }
  ],
  description: [{ max: 10000, message: '说明不能超过 10000 个字符', trigger: 'blur' }],
  remark: [{ max: 500, message: '备注不能超过 500 个字符', trigger: 'blur' }]
}

function optionalText(value) {
  const normalized = String(value || '').trim()
  return normalized || null
}

async function fetchAllPages(loader, signal) {
  const rows = []
  for (let pageNum = 1; pageNum <= 100; pageNum += 1) {
    const response = await loader(pageNum, signal)
    rows.push(...(Array.isArray(response.rows) ? response.rows : []))
    if (!response.hasNext) break
  }
  return rows
}

async function loadSuggestion() {
  suggestionController?.abort()
  requestError.value = null
  siblings.value = []
  nextNumber.value = 1
  const episodeId = Number(form.episodeId)
  if (!isEpisode.value && (!Number.isSafeInteger(episodeId) || episodeId <= 0)) {
    form.number = null
    form.sortOrder = 0
    return
  }
  const controller = new AbortController()
  suggestionController = controller
  loadingSuggestion.value = true
  try {
    const rows = isEpisode.value
      ? await fetchAllPages(
        (pageNum, signal) => getEpisodePage(props.projectId, { pageNum, pageSize: 100, orderByColumn: 'episodeNo', isAsc: 'ascending' }, { signal }),
        controller.signal
      )
      : await fetchAllPages(
        (pageNum, signal) => getScenePage(props.projectId, episodeId, { pageNum, pageSize: 100, orderByColumn: 'sceneNo', isAsc: 'ascending' }, { signal }),
        controller.signal
      )
    if (controller.signal.aborted) return
    const maxNumber = rows.reduce((max, row) => Math.max(max, Number(row[numberKey.value]) || 0), 0)
    const maxSortOrder = rows.reduce((max, row) => Math.max(max, Number(row.sortOrder) || 0), 0)
    siblings.value = rows
    nextNumber.value = Math.max(1, maxNumber + 1)
    form.number = gaps.value[0] ?? nextNumber.value
    form.sortOrder = maxSortOrder + 10
    formRef.value?.clearValidate(['number', 'episodeId'])
  } catch (error) {
    if (error?.code !== 'ERR_CANCELED') requestError.value = shotErrorState(error, `${title.value}编号建议加载失败`)
  } finally {
    if (suggestionController === controller) loadingSuggestion.value = false
  }
}

async function submit() {
  if (busy.value || loadingSuggestion.value) return
  requestError.value = null
  const valid = formRef.value ? await formRef.value.validate().catch(() => false) : false
  if (!valid || busy.value || loadingSuggestion.value) return
  busy.value = true
  try {
    const common = {
      description: optionalText(form.description),
      sortOrder: suggestedSortOrder(),
      remark: optionalText(form.remark)
    }
    const response = isEpisode.value
      ? await createEpisode(props.projectId, {
        episodeNo: Number(form.number),
        episodeName: optionalText(form.name),
        ...common
      })
      : await createScene(props.projectId, Number(form.episodeId), {
        sceneNo: Number(form.number),
        sceneName: optionalText(form.name),
        ...common
      })
    emit('saved', { type: props.mode, entity: response.data, episodeId: Number(form.episodeId) || response.data?.episodeId })
  } catch (error) {
    requestError.value = shotErrorState(error, `${title.value}失败`)
  } finally {
    busy.value = false
  }
}

function closeDialog() {
  if (busy.value) return
  emit('close')
}

watch(() => form.episodeId, () => {
  if (!isEpisode.value) loadSuggestion()
})
watch(() => form.number, (number, previousNumber) => {
  if (isEpisode.value) return
  if (number === 0 && !String(form.name || '').trim()) form.name = '序'
  else if (Number(previousNumber) === 0 && Number(number) > 0 && form.name === '序') form.name = ''
  formRef.value?.validateField('name').catch(() => {})
})
onMounted(() => {
  if (!isEpisode.value && !form.episodeId && props.episodes.length === 1) {
    form.episodeId = String(props.episodes[0].episodeId)
    return
  }
  loadSuggestion()
})
onBeforeUnmount(() => suggestionController?.abort())
</script>

<template>
  <ProjectModal
    :title="title"
    :description="isEpisode ? '正片从第 1 集开始，预告片使用集号 0。创建后就可以在这一集下添加场次。' : '选择要添加到哪一集，再填写新场次的编号和名称。不会修改已有场次。'"
    :busy="busy"
    @close="closeDialog"
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" size="large" class="hierarchy-form" :aria-label="`${title}表单`">
      <el-form-item v-if="!isEpisode" label="添加到哪一集" prop="episodeId" required>
        <el-select v-model="form.episodeId" placeholder="请选择集" :disabled="busy || loadingSuggestion">
          <el-option v-for="episode in episodes" :key="episode.episodeId" :label="`${episodeTitle(episode)}（${episode.episodeCode}）`" :value="String(episode.episodeId)" />
        </el-select>
      </el-form-item>
      <div class="hierarchy-form__grid">
        <el-form-item :label="numberLabel" prop="number" required>
          <el-input-number v-model="form.number" :min="0" :step="1" step-strictly controls-position="right" :disabled="busy || loadingSuggestion || (!isEpisode && !selectedEpisode)" />
        </el-form-item>
        <el-form-item :label="isEpisode ? '集名称（选填）' : '场次名称（选填）'" prop="name">
          <el-input v-model="form.name" maxlength="200" :placeholder="isEpisode ? '例如：初次相遇' : '例如：控制室'" :disabled="busy" />
        </el-form-item>
      </div>
      <div v-if="(isEpisode || selectedEpisode) && !loadingSuggestion && !requestError" class="scene-choices">
        <template v-if="gaps.length">
          <span>补空号</span>
          <el-button v-for="n in gaps" :key="n" size="small" :type="form.number === n ? 'primary' : 'default'" :disabled="busy" @click="form.number = n">{{ isEpisode ? `第 ${n} 集` : `场 ${n}` }}</el-button>
        </template>
        <el-button size="small" :type="form.number === nextNumber ? 'primary' : 'default'" :disabled="busy" @click="form.number = nextNumber">{{ isEpisode ? `新增第 ${nextNumber} 集` : `新增场 ${nextNumber}` }}</el-button>
        <el-button v-if="!occupied.has(0)" size="small" :type="form.number === 0 ? 'primary' : 'default'" :disabled="busy" @click="form.number = 0">{{ isEpisode ? '预告片（0）' : '场 0 · 序' }}</el-button>
      </div>
      <section v-if="isEpisode" class="scene-preview" aria-live="polite">
        <span v-if="loadingSuggestion">正在查询已有集号…</span>
        <span v-else-if="form.number == null">请输入集号，预览左侧目录</span>
        <span v-else-if="duplicate">本项目已有{{ form.number === 0 ? '预告片' : `第 ${form.number} 集` }}，请换一个集号。</span>
        <template v-else>
          <span>创建后的左侧目录 · EP{{ code(form.number) }}</span>
          <div>{{ projectName || '当前项目' }} / 镜头管理</div>
          <strong>{{ episodePreview }}</strong>
        </template>
      </section>
      <section v-else class="scene-preview" aria-live="polite">
        <span v-if="!selectedEpisode">请先选择所属集</span>
        <span v-else-if="loadingSuggestion">正在查询本集场次…</span>
        <span v-else-if="form.number == null">请输入场次号，预览左侧目录</span>
        <span v-else-if="duplicate">{{ episodeTitle(selectedEpisode) }} 已有场 {{ form.number }}，请换一个场次号。</span>
        <template v-else>
          <span>创建后的左侧目录</span>
          <div>{{ episodeTitle(selectedEpisode) }}</div>
          <strong>场 {{ form.number }} · {{ String(form.name || '').trim() || '未命名' }}</strong>
        </template>
      </section>
      <el-button class="scene-details" link :aria-expanded="showDetails" @click="showDetails = !showDetails">
        {{ showDetails ? '收起说明和备注' : '添加说明和备注（选填）' }}
      </el-button>
      <div v-if="showDetails" class="hierarchy-form">
        <el-form-item label="说明" prop="description"><el-input v-model="form.description" type="textarea" :rows="3" maxlength="10000" :disabled="busy" /></el-form-item>
        <el-form-item label="备注" prop="remark"><el-input v-model="form.remark" type="textarea" :rows="2" maxlength="500" show-word-limit :disabled="busy" /></el-form-item>
      </div>
      <el-alert v-if="requestError" type="error" show-icon :closable="false" :title="requestError.title" :description="requestError.message" />
      <footer><el-button :disabled="busy" @click="closeDialog">取消</el-button><el-button type="primary" :loading="busy" :disabled="loadingSuggestion || duplicate || form.number == null || (!isEpisode && !selectedEpisode)" @click="submit">{{ title }}</el-button></footer>
    </el-form>
  </ProjectModal>
</template>

<style scoped>
.scene-preview{display:grid;gap:6px;padding:12px 16px;border:1px solid var(--sg-border);background:var(--sg-surface-soft);border-radius:10px;font-size:14px;overflow-wrap:anywhere}
.scene-preview span{font-size:13px;color:var(--sg-text-secondary)}
.scene-preview strong{position:relative;padding-left:30px;color:var(--el-color-primary);font-weight:600}
.scene-preview strong::before{content:"";position:absolute;left:8px;top:-3px;width:12px;height:13px;border-left:1px solid var(--sg-text-muted);border-bottom:1px solid var(--sg-text-muted);border-radius:0 0 0 4px}
.scene-details{justify-self:start}

.scene-choices{display:flex;align-items:center;gap:8px;flex-wrap:wrap;color:var(--sg-text-muted);font-size:13px}
.scene-choices :deep(.el-button){margin:0}
.hierarchy-form{display:grid;gap:18px}.hierarchy-form__grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.hierarchy-form:deep(.el-form-item){margin-bottom:0}.hierarchy-form:deep(.el-select),.hierarchy-form:deep(.el-input-number){width:100%}.hierarchy-form small{display:block;margin-top:7px;color:var(--sg-text-muted);font-size:11px;line-height:1.5}footer{display:flex;gap:10px;justify-content:flex-end}@media(max-width:700px){.hierarchy-form__grid{grid-template-columns:1fr}}
</style>
