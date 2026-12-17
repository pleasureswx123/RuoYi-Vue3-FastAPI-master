// 单页测试注入新的项目上下文，实际导航的卸载隔离由布局测试覆盖。
async function switchProjectContext(wrapper, id) {
  useSessionStore().selectProject(id)
  wrapper.find('.project-context').findComponent(ElForm).props('model').projectId = String(id)
  await flushPromises()
}

import { ElAlert, ElButton, ElCard, ElDatePicker, ElDescriptions, ElDescriptionsItem, ElDialog, ElDrawer, ElForm, ElFormItem, ElIcon, ElInput, ElInputNumber, ElMessageBox, ElOption, ElPagination, ElRadioButton, ElRadioGroup, ElSelect, ElTable, ElTableColumn, ElTag, ElUpload } from 'element-plus'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { getProjectDetail, getProjectPage } from '@/api/shot-grid/projects'
import { startTask, getTaskDetail } from '@/api/shot-grid/tasks'
import { getVersionReviewContext } from '@/api/shot-grid/reviews'
import {
  batchAssignShotTasks,
  batchDeleteShots,
  commitShotImport,
  createEpisode,
  createScene,
  createShot,
  getEpisodePage,
  getScenePage,
  getShotDetail,
  getShotPage,
  listShotAssignees,
  previewShotImport,
  assignShotTask,
  reorderShot,
  updateShot
} from '@/api/shot-grid/shots'
import { useSessionStore } from '@/store/modules/session'
import { buttonLabel, setElSelectValue } from '../helpers/elementPlus'
import ShotDetailView from '@/views/shot/ShotDetailView.vue'
import { shotFeatures } from '@/views/shot/shotFeatures'
import ShotListView from '@/views/shot/ShotListView.vue'
import { getVersionDetail } from '@/api/shot-grid/versions'
vi.mock('@/api/shot-grid/versions', async importOriginal => ({ ...await importOriginal(), getVersionDetail: vi.fn() }))
import ShotAssignDialog from '@/views/shot/components/ShotAssignDialog.vue'
import EpisodeSceneCreateDialog from '@/views/shot/components/EpisodeSceneCreateDialog.vue'
import ShotFormDialog from '@/views/shot/components/ShotFormDialog.vue'
import ShotImportDialog from '@/views/shot/components/ShotImportDialog.vue'

vi.mock('@/views/shot/shotFeatures', () => ({ shotFeatures: { manualSortEnabled: false } }))

const sortableCreate = vi.hoisted(() => vi.fn(() => ({ destroy: vi.fn() })))
const openWorkDrawer = vi.fn(() => true)
const workDrawerStub = { name: 'RelatedDetailDrawer', emits: ['closed'], setup: (_, { expose }) => { expose({ open: openWorkDrawer }); return {} }, template: '<div />' }

// 履历面板独立测试覆盖；本文件不向真实服务发送后台请求。
vi.mock('@/api/shot-grid/productionHistory', () => ({ getProductionHistory: vi.fn().mockRejectedValue({ status: 403, message: '当前测试不提供履历权限' }) }))
vi.mock('@/api/shot-grid/targetPurges', () => ({ listTargetPurges: vi.fn().mockResolvedValue({ rows: [], total: 0 }), retryTargetPurge: vi.fn() }))

vi.mock('sortablejs', () => ({ default: { create: sortableCreate } }))
vi.mock('@/views/schedule/ScheduleBoard.vue', () => ({
  default: {
    name: 'ScheduleBoard',
    props: ['projectId', 'targetKind', 'initialMode', 'initialFilters', 'editableAllowed', 'actionLoader', 'actionFactory', 'taskOpener', 'browseState'],
    template: '<section data-testid="schedule-board-entry" :data-target-kind="targetKind" :data-mode="initialMode" />'
  }
}))
vi.mock('@/api/shot-grid/tasks', () => ({ startTask: vi.fn(), getTaskDetail: vi.fn().mockResolvedValue({ data: { lockVersion: 3, referenceFiles: [] } }) }))
vi.mock('@/api/shot-grid/reviews', async importOriginal => ({ ...await importOriginal(), getVersionReviewContext: vi.fn(), getTaskIssues: vi.fn().mockResolvedValue({ data: [] }) }))
vi.mock('@/api/shot-grid/projects', () => ({
  assertPositiveId: value => {
    const result = Number(value)
    if (!Number.isSafeInteger(result) || result <= 0) throw new TypeError('ID 无效')
    return result
  },
  getProjectDetail: vi.fn(),
  getProjectPage: vi.fn()
}))
vi.mock('@/api/shot-grid/shots', () => ({
  archiveShot: vi.fn(),
  assignShotTask: vi.fn(),
  batchAssignShotTasks: vi.fn(),
  batchDeleteShots: vi.fn(),
  commitShotImport: vi.fn(),
  createEpisode: vi.fn(),
  createScene: vi.fn(),
  createShot: vi.fn(),
  downloadProtectedThumbnail: vi.fn(),
  getEpisodePage: vi.fn(),
  getScenePage: vi.fn(),
  getShotDetail: vi.fn(),
  getShotPage: vi.fn(),
  listShotAssignees: vi.fn(),
  previewShotImport: vi.fn(),
  reorderShot: vi.fn(),
  updateShot: vi.fn()
}))

const projectRow = { projectId: 8, projectCode: 'LCFR', projectName: '罗刹夫人' }
const shotRow = {
  shotId: 41,
  projectId: 8,
  episodeId: 21,
  episodeNo: 1,
  episodeCode: 'EP001',
  sceneId: 31,
  sceneNo: 1,
  sceneCode: '001',
  sceneName: '动力舱',
  shotNo: 1,
  shotCode: '0001',
  storageDirName: '001_0001',
  directoryStatus: 'ready',
  durationMs: 3500,
  shotSize: '近景',
  cameraPosition: '平视',
  cameraMovement: '推进',
  focalLength: '35/25',
  description: '镜头缓慢推进动力舱',
  dialogue: '动力系统恢复了吗？',
  soundEffect: '设备低频轰鸣声',
  colorReference: '冷蓝色调',
  remark: '保持画面压迫感',
  environmentAssets: [{ assetId: 2, assetName: '动力舱', assetType: 'Environment' }],
  characterAssets: [],
  sortOrder: 1,
  sequencePosition: 1,
  status: 'in_progress',
  assignee: { userId: 7, nickName: 'YJF', producerCode: 'YJF' },
  thumbnail: null,
  latestVersion: null,
  latestFeedback: null,
  assetCount: 1,
  lockVersion: 0,
  taskLockVersion: 4,
  allowedActions: []
}

const assignableShotRow = { ...shotRow, status: 'not_started', allowedActions: ['task.assign'] }

const formComponents = { ElAlert, ElButton, ElDatePicker, ElDescriptions, ElDescriptionsItem, ElForm, ElFormItem, ElIcon, ElInput, ElInputNumber, ElOption, ElSelect, ElUpload }
const scheduleBoardStub = {
  name: 'ScheduleBoard',
  props: ['projectId', 'targetKind', 'initialMode', 'initialFilters', 'editableAllowed', 'actionLoader', 'actionFactory', 'taskOpener', 'browseState'],
  template: '<section data-testid="schedule-board-entry" :data-target-kind="targetKind" :data-mode="initialMode" />'
}
const projectModalStub = {
  name: 'ProjectModal',
  emits: ['close'],
  template: '<section><slot /></section>'
}

async function mountView(permissions = ['shotgrid:shot:list', 'shotgrid:shot:add', 'shotgrid:shot:import', 'shotgrid:member:list'], configureRouter = null, { closedMenus = false, resultsStub = false, existingPinia = null, routed = false, resultsCanLeave = () => Promise.resolve(true) } = {}) {
  const pinia = existingPinia || createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.user = { userId: 1, userName: 'admin', nickName: '管理员' }
  session.permissions = permissions
  session.selectProject(8)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/shots', component: ShotListView },
      { path: '/projects/:projectId/shots/:shotId', component: { template: '<div>镜头详情</div>' } }
    ]
  })
  configureRouter?.(router)
  await router.push('/shots?projectId=8')
  await router.isReady()
  const wrapper = mount(routed ? { template: '<router-view />' } : ShotListView, {
    global: { plugins: [pinia, router], stubs: { ScheduleBoard: scheduleBoardStub, RelatedDetailDrawer: workDrawerStub, ...(resultsStub ? { ShotResultsPanel: { name: 'ShotResultsPanel', props: ['projectId', 'shotId'], methods: { canLeave: resultsCanLeave, reload: vi.fn() }, emits: ['close', 'work'], template: '<section data-testid="results-panel" />' } } : {}) }, components: { ...formComponents, ElCard, ElDialog, ElDrawer, ElPagination, ElRadioButton, ElRadioGroup, ElTable, ElTableColumn, ElTag } }
  })
  await flushPromises()
  await flushPromises()
  if (!closedMenus) await openRowMenus(wrapper)
  return { wrapper, router, pinia }
}



async function openRowMenus(wrapper) {
  for (const button of wrapper.findAllComponents(ElButton).filter(button => /镜头状态操作|镜头 .+ 更多/.test(button.attributes('aria-label') || ''))) {
    await button.trigger('click')
  }
  if (vi.isFakeTimers()) await vi.advanceTimersByTimeAsync(20)
  else await new Promise(resolve => setTimeout(resolve, 20))
  await flushPromises()
}

async function mountDetailView(path = '/projects/8/shots/41') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/shots', component: { template: '<div>镜头列表</div>' } },
      { path: '/projects/:projectId/shots/:shotId', component: ShotDetailView }
    ]
  })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(ShotDetailView, {
    global: {
      plugins: [router],
      components: { ...formComponents, ElDialog, ElTag },
      stubs: { ProductionHistoryPanel: true }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

function findTag(wrapper, text) {
  return wrapper.findAllComponents(ElTag).find(tag => tag.text() === text)
}

function shotRowCheckboxes(wrapper) {
  return wrapper.find('.shot-data-table').findAll('.el-table__body-wrapper tbody tr')
    .map(row => row.find('input[type="checkbox"]'))
}

function shotHeaderCheckbox(wrapper) {
  return wrapper.find('.shot-data-table .el-table__header-wrapper input[type="checkbox"]')
}

function selectedTableShots(wrapper) {
  return wrapper.findComponent(ElTable).vm.$.exposed.getSelectionRows()
}

async function setShotHeaderSelection(wrapper, selected) {
  const table = wrapper.findComponent(ElTable)
  const previousEvents = table.emitted('select-all')?.length || 0
  await shotHeaderCheckbox(wrapper).setValue(selected)
  // Element Plus 表头全选有 10ms 防抖，等待真实选择事件而不是只等待 Vue 更新。
  if (vi.isFakeTimers()) await vi.advanceTimersByTimeAsync(10)
  await vi.waitFor(() => expect(table.emitted('select-all')?.length).toBe(previousEvents + 1))
  await flushPromises()
}

function shotDetail(projectId, shotId, shotCode, description) {
  return {
    ...shotRow,
    projectId,
    shotId,
    shotCode,
    description,
    dialogue: null,
    soundEffect: null,
    colorReference: null,
    remark: null,
    assets: [],
    task: null,
    status: 'unassigned',
    createBy: 'director',
    createTime: '2026-08-11T10:00:00',
    updateBy: 'director',
    updateTime: '2026-08-11T10:00:00',
    allowedActions: ['shot.edit', 'shot.archive', 'task.assign']
  }
}

describe('镜头管理真实列表页', () => {
  it('镜头定稿筛选使用服务器分页范围，重置恢复全部', async () => {
    const { wrapper } = await mountView()
    try {
      const form = wrapper.findAllComponents(ElForm).find(item => item.classes().includes('shot-filters'))
      const select = form.findAllComponents(ElFormItem).find(item => item.props('prop') === 'hasFinal').getComponent(ElSelect)
      await setElSelectValue(select, 'yes'); await flushPromises()
      expect(getShotPage.mock.lastCall[1]).toMatchObject({ hasFinal: true, pageNum: 1 })
      await form.findAllComponents(ElButton).find(item => item.text() === '重置').trigger('click'); await flushPromises()
      expect(getShotPage.mock.lastCall[1].hasFinal).toBeUndefined()
    } finally { wrapper.unmount() }
  })

  it.each(['编辑镜头号', '编辑制作内容', '编辑时长', '编辑制作人'])('点击%s所在单元格的正文打开当前镜头成果', async label => {
    const { wrapper } = await mountView(['*:*:*'], null, { resultsStub: true })
    try {
      const field = wrapper.get(`[aria-label="${label} 0001"]`).element.parentElement
      field.querySelector('.shot-table-field__value').click()
      await flushPromises()
      expect(wrapper.getComponent({ name: 'ShotResultsPanel' }).props('shotId')).toBe(41)
    } finally { wrapper.unmount() }
  })

  it('镜头侧栏未保存时取消切项目、切模块及切视图，确认后可离开', async () => {
    const leave = vi.fn().mockResolvedValue(false)
    const { wrapper, router } = await mountView(['*:*:*'], null, { routed: true, resultsStub: true, resultsCanLeave: leave })
    try {
      const table = wrapper.getComponent(ElTable)
      table.vm.$emit('row-click', shotRow, {}, { target: document.body }); await flushPromises()
      expect(wrapper.findComponent({ name: 'ShotResultsPanel' }).props('shotId')).toBe(41)
      await router.push('/shots?projectId=9'); expect(router.currentRoute.value.query.projectId).toBe('8')
      await router.push('/projects/8/shots/41'); expect(router.currentRoute.value.path).toBe('/shots')
      await wrapper.findAllComponents(ElRadioButton).find(item => buttonLabel(item) === '故事板').find('input').setValue(true); await flushPromises()
      expect(wrapper.findComponent({ name: 'ShotResultsPanel' }).exists()).toBe(true)
      expect(wrapper.findComponent(ElTable).exists()).toBe(true)
      leave.mockResolvedValue(true)
      await router.push('/projects/8/shots/41'); await flushPromises()
      expect(wrapper.text()).toBe('镜头详情')
    } finally { wrapper.unmount() }
  })

  beforeEach(() => {
    localStorage.clear()
    getTaskDetail.mockReset().mockResolvedValue({ data: { lockVersion: 3, referenceFiles: [] } })
    shotFeatures.manualSortEnabled = false
    sortableCreate.mockClear()
    getProjectPage.mockResolvedValue({ rows: [projectRow], total: 1, hasNext: false })
    getProjectDetail.mockResolvedValue({ data: { ...projectRow, projectTypeName: 'AI 影视短片', aspectRatio: '16:9', projectStatus: 'active', storageStatus: 'ready', myProjectRole: 'director' } })
    getEpisodePage.mockResolvedValue({ rows: [{ episodeId: 21, episodeNo: 1, episodeCode: 'EP001', episodeName: '第一集', sortOrder: 10 }], total: 1, hasNext: false })
    getScenePage.mockResolvedValue({ rows: [{ sceneId: 31, sceneNo: 1, sceneCode: '001', sceneName: '动力舱', sortOrder: 10 }], total: 1, hasNext: false })
    listShotAssignees.mockResolvedValue({ rows: [{ userId: 7, userName: '杨景锋', nickName: 'YJF', projectRole: 'creator', producerCode: 'YJF' }], total: 1, hasNext: false })
    getShotPage.mockResolvedValue({ rows: [shotRow], total: 1, hasNext: false })
    getShotDetail.mockResolvedValue({ data: shotDetail(8, 41, '0001', '镜头缓慢推进动力舱') })
    batchAssignShotTasks.mockResolvedValue({ data: { assignedShotIds: [41], assignedCount: 1 } })
    batchDeleteShots.mockResolvedValue({ data: { deletedShotIds: [41], deletedCount: 1 } })
    createEpisode.mockReset()
    createScene.mockReset()
    createEpisode.mockResolvedValue({ data: { episodeId: 22, episodeNo: 2, episodeCode: 'EP002' } })
    createScene.mockResolvedValue({ data: { sceneId: 32, episodeId: 21, sceneNo: 2, sceneCode: '002' } })
    reorderShot.mockResolvedValue({ data: { shotId: 41, sequencePosition: 1, lockVersion: 1 } })
  })

  it('故事板按场次分组、切换大小、多选并打开同一成果侧栏', async () => {
    const rows = [assignableShotRow, { ...assignableShotRow, shotId: 42, shotCode: '0002', sceneId: 32, sceneCode: '002' }]
    getShotPage.mockResolvedValue({ rows, total: 2, hasNext: false })
    const { wrapper } = await mountView(['*:*:*'], null, { resultsStub: true })
    wrapper.find('.shot-list-toolbar__views').findComponent(ElRadioGroup).vm.$emit('update:modelValue', 'storyboard')
    await flushPromises()
    expect(wrapper.findAll('.storyboard .el-collapse-item')).toHaveLength(2)
    expect(wrapper.findAll('.story-frame')).toHaveLength(2)
    await wrapper.get('.story-frame input[type="checkbox"]').setValue(true)
    expect(wrapper.get('.shot-batch-toolbar').text()).toContain('已选 1 个镜头')
    const selectAll = wrapper.find('.shot-batch-toolbar').findAllComponents(ElButton).find(button => button.text() === '全选当前结果')
    await selectAll.trigger('click')
    expect(wrapper.get('.shot-batch-toolbar').text()).toContain('已选 2 个镜头')
    wrapper.get('.storyboard__tools').findComponent(ElRadioGroup).vm.$emit('update:modelValue', 'small')
    await flushPromises()
    expect(wrapper.get('.storyboard').classes()).toContain('storyboard--small')
    await wrapper.findAll('.story-frame h3 button')[1].trigger('click')
    await flushPromises()
    expect(wrapper.findComponent({ name: 'ShotResultsPanel' }).props('shotId')).toBe(42)
    await wrapper.get('.storyboard .el-collapse-item__header').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.story-frame')).toHaveLength(1)
    expect(wrapper.get('.shot-batch-toolbar').text()).toContain('已选 2 个镜头')
    wrapper.unmount()
  })

  it('表格列编辑：八个基础列顺序固定，取消操作列并提供添加列入口', async () => {
    const { wrapper } = await mountView(undefined, null, { closedMenus: true })
    const labels = wrapper.findAllComponents(ElTableColumn).map(column => column.props('label')).filter(Boolean)
    expect(labels.slice(0, 8)).toEqual(['镜头', '镜头号', '场次', '时长', '制作内容', '计划时间', '制作人', '镜头状态'])
    expect(labels).not.toContain('操作')
    expect(wrapper.find('[aria-label="添加表格列"]').exists()).toBe(true)
    expect(wrapper.find('[aria-label="编辑镜头号 0001"]').attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('镜头成果：提交成果打开对应任务，关闭后刷新当前镜头', async () => {
    const { wrapper } = await mountView(['*:*:*'], null, { resultsStub: true })
    try {
      await wrapper.get('[aria-label="查看镜头成果 0001"]').trigger('click')
      await flushPromises()
      const panel = wrapper.getComponent({ name: 'ShotResultsPanel' })
      const reload = vi.spyOn(panel.vm, 'reload')
      openWorkDrawer.mockClear()
      panel.vm.$emit('work', 71)
      expect(openWorkDrawer).toHaveBeenCalledExactlyOnceWith('/tasks/71')
      wrapper.getComponent({ name: 'RelatedDetailDrawer' }).vm.$emit('closed')
      await flushPromises()
      expect(reload).toHaveBeenCalledOnce()
    } finally { wrapper.unmount() }
  })

  it('镜头成果：仅在右侧抽屉显示，表格不缩高，切换镜头更新侧栏', async () => {
    getShotPage.mockResolvedValue({ rows: [shotRow, { ...shotRow, shotId: 42, shotCode: '0002' }], total: 2, hasNext: false })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query'], null, { closedMenus: true, resultsStub: true })
    try {
      await wrapper.find('[aria-label="查看镜头成果 0001"]').trigger('click'); await flushPromises()
      expect(wrapper.findComponent({ name: 'ShotResultsPanel' }).props('shotId')).toBe(41)
      expect(wrapper.find('.el-splitter').exists()).toBe(false)
      expect(wrapper.findComponent(ElTable).props('height')).toBeUndefined()
      const drawer = wrapper.findAllComponents(ElDrawer).find(item => item.props('title') === '镜头')
      expect(drawer.props()).toMatchObject({ modal: false, modalPenetrable: true, resizable: true })
      await wrapper.find('[aria-label="查看镜头成果 0002"]').trigger('click'); await flushPromises()
      expect(wrapper.findComponent({ name: 'ShotResultsPanel' }).props('shotId')).toBe(42)
      const done = vi.fn(); await drawer.props('beforeClose')(done); await flushPromises()
      expect(done).toHaveBeenCalledOnce()
      expect(drawer.props('modelValue')).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('镜头浏览：上下键切换当前镜头，输入框按键不切换，侧栏按钮可返回', async () => {
    getShotPage.mockResolvedValue({ rows: [shotRow, { ...shotRow, shotId: 42, shotCode: '0002' }], total: 2, hasNext: false })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query'], null, { closedMenus: true, resultsStub: true })
    try {
      await wrapper.get('[aria-label="查看镜头成果 0001"]').trigger('click'); await flushPromises()
      document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true, cancelable: true })); await flushPromises()
      expect(wrapper.findComponent({ name: 'ShotResultsPanel' }).props('shotId')).toBe(42)
      const input = wrapper.find('.shot-filters input')
      await input.trigger('keydown', { key: 'ArrowUp' }); await flushPromises()
      expect(wrapper.findComponent({ name: 'ShotResultsPanel' }).props('shotId')).toBe(42)
      await wrapper.findAllComponents(ElButton).find(button => button.text() === '上一镜头').trigger('click'); await flushPromises()
      expect(wrapper.findComponent({ name: 'ShotResultsPanel' }).props('shotId')).toBe(41)
    } finally { wrapper.unmount() }
  })

  it('镜头浏览：返回列表重读已加载范围，恢复筛选和当前镜头，不缓存业务行', async () => {
    const rows = [shotRow, { ...shotRow, shotId: 42, shotCode: '0002' }]
    getShotPage.mockImplementation((_project, params) => Promise.resolve({ rows: [rows[params.pageNum === 2 ? 1 : 0]], total: 2, hasNext: params.pageNum !== 2 }))
    const permissions = ['shotgrid:shot:list', 'shotgrid:shot:query']
    const first = await mountView(permissions, null, { closedMenus: true, resultsStub: true })
    const form = first.wrapper.find('.shot-filters').findComponent(ElForm)
    form.props('model').keyword = '动力舱'
    await first.wrapper.findAllComponents(ElButton).find(button => button.text() === '查询').trigger('click'); await flushPromises()
    await first.wrapper.findAllComponents(ElButton).find(button => button.text().includes('加载更多镜头')).trigger('click'); await flushPromises()
    await first.wrapper.get('[aria-label="查看镜头成果 0002"]').trigger('click'); await flushPromises()
    first.wrapper.findComponent(ElTable).vm.$emit('scroll', { scrollTop: 180, scrollLeft: 90 })
    first.wrapper.unmount()
    const saved = useSessionStore(first.pinia).shotBrowseState
    expect(saved).toMatchObject({ projectId: 8, pages: 2, shotId: 42, query: { keyword: '动力舱' }, scroll: { top: 180, left: 90 } })
    expect(saved).not.toHaveProperty('shots')
    getShotPage.mockClear()
    const second = await mountView(permissions, null, { closedMenus: true, resultsStub: true, existingPinia: first.pinia })
    try {
      expect(getShotPage.mock.calls.map(call => call[1].pageNum)).toEqual([1, 2])
      expect(getShotPage.mock.calls.every(call => call[1].keyword === '动力舱')).toBe(true)
      expect(second.wrapper.findComponent({ name: 'ShotResultsPanel' }).props('shotId')).toBe(42)
      expect(second.wrapper.find('.shot-filters').findComponent(ElForm).props('model').keyword).toBe('动力舱')
    } finally { second.wrapper.unmount() }
  })

  it('紧凑表格：行高滑块实时生效且可恢复默认', async () => {
    const { wrapper } = await mountView(undefined, null, { closedMenus: true })
    try {
      await wrapper.find('[aria-label="调整镜头行高"]').trigger('click')
      await flushPromises()
      const form = wrapper.findAllComponents(ElForm).find(item => item.attributes('aria-label') === '表格行高设置')
      const slider = form.findComponent({ name: 'ElSlider' })
      expect(slider.props()).toMatchObject({ min: 72, max: 240, modelValue: 88 })
      slider.vm.$emit('update:modelValue', 144)
      await flushPromises()
      expect(wrapper.find('.shot-data-table').attributes('style')).toContain('--shot-row-height: 144px')
      await form.findComponent(ElButton).trigger('click')
      await flushPromises()
      expect(slider.props('modelValue')).toBe(88)
    } finally { wrapper.unmount() }
  })

  it('场次表头：草稿不改变列表，应用和清除同步顶部与侧边栏', async () => {
    const { wrapper } = await mountView(undefined, null, { closedMenus: true })
    const findForm = () => wrapper.findAllComponents(ElForm).find(item => item.attributes('aria-label') === '表头筛选表单')
    try {
      await wrapper.find('[aria-label="筛选场次"]').trigger('click')
      await flushPromises()
      let form = findForm()
      getShotPage.mockClear()
      await setElSelectValue(form.findAllComponents(ElSelect)[0], '21')
      await flushPromises()
      await setElSelectValue(form.findAllComponents(ElSelect)[1], '31')
      expect(getShotPage).not.toHaveBeenCalled()
      await form.findAll('button').find(item => item.text() === '应用').trigger('click')
      await flushPromises()
      expect(getShotPage).toHaveBeenCalledTimes(1)
      expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ episodeId: '21', sceneId: '31', pageNum: 1 }), expect.anything())
      expect(useSessionStore().workspaceFilters).toMatchObject({ episodeId: '21', sceneId: '31' })
      expect(wrapper.find('.shot-filters').findAllComponents(ElSelect)[1].props('modelValue')).toBe('31')
      await wrapper.find('[aria-label="筛选场次"]').trigger('click')
      await flushPromises()
      form = findForm()
      await form.findAll('button').find(item => item.text() === '清除').trigger('click')
      await flushPromises()
      expect(useSessionStore().workspaceFilters).toMatchObject({ episodeId: '', sceneId: '' })
      expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ episodeId: undefined, sceneId: undefined }), expect.anything())
    } finally { wrapper.unmount() }
  })

  it('场次表头：选项加载失败可重试，取消不应用草稿', async () => {
    const { wrapper } = await mountView(undefined, null, { closedMenus: true })
    try {
      getScenePage.mockRejectedValueOnce(new Error('场次暂不可用'))
      await wrapper.find('[aria-label="筛选场次"]').trigger('click')
      await flushPromises()
      const form = wrapper.findAllComponents(ElForm).find(item => item.attributes('aria-label') === '表头筛选表单')
      await setElSelectValue(form.findAllComponents(ElSelect)[0], '21')
      await flushPromises()
      expect(form.text()).toContain('场次暂不可用')
      expect(form.findAllComponents(ElButton).find(button => buttonLabel(button) === '应用').props('disabled')).toBe(true)
      await form.findAllComponents(ElButton).find(button => buttonLabel(button) === '重试').trigger('click')
      await flushPromises()
      expect(form.text()).not.toContain('场次暂不可用')
      await setElSelectValue(form.findAllComponents(ElSelect)[1], '31')
      getShotPage.mockClear()
      await form.findAll('button').find(item => item.text() === '取消').trigger('click')
      await flushPromises()
      expect(getShotPage).not.toHaveBeenCalled()
      expect(useSessionStore().workspaceFilters.sceneId).toBe('')
    } finally { wrapper.unmount() }
  })

  it('连续加载：滚动触底追加、失败保留已有行及选择、重试去重并完成', async () => {
    getShotPage.mockResolvedValue({ rows: [assignableShotRow], total: 2, hasNext: true })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:task:assign'], null, { closedMenus: true })
    try {
      await shotRowCheckboxes(wrapper)[0].setValue(true)
      await flushPromises()
      const table = wrapper.findComponent(ElTable)
      const viewport = table.find('.el-scrollbar__wrap').element
      Object.defineProperties(viewport, { clientHeight: { value: 400 }, scrollHeight: { value: 900 } })
      getShotPage.mockRejectedValueOnce(new Error('暂时断开连接'))
      table.vm.$emit('scroll', { scrollTop: 450 })
      await flushPromises()
      expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ pageNum: 2, pageSize: 100 }), expect.anything())
      expect(table.props('data')).toHaveLength(1)
      expect(selectedTableShots(wrapper).map(row => row.shotId)).toEqual([41])
      expect(wrapper.find('.shot-load-more').text()).toContain('暂时断开连接')
      getShotPage.mockResolvedValueOnce({ rows: [assignableShotRow, { ...assignableShotRow, shotId: 42 }], total: 2, hasNext: false })
      await wrapper.find('.shot-load-more').findComponent(ElButton).trigger('click')
      await flushPromises()
      expect(table.props('data').map(row => row.shotId)).toEqual([41, 42])
      expect(selectedTableShots(wrapper).map(row => row.shotId)).toEqual([41])
      expect(wrapper.find('.shot-load-more').exists()).toBe(false)
      expect(wrapper.findComponent(ElPagination).exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it.each(['筛选', '项目'])('连续加载：%s切换取消后续请求，迟到数据不混入新列表', async change => {
    getProjectPage.mockResolvedValue({ rows: [projectRow, { projectId: 9, projectCode: 'NEW', projectName: '新项目' }], total: 2 })
    getShotPage.mockResolvedValue({ rows: [shotRow], total: 2, hasNext: true })
    const { wrapper } = await mountView(undefined, null, { closedMenus: true })
    let resolveMore
    try {
      getShotPage.mockImplementationOnce(() => new Promise(resolve => { resolveMore = resolve }))
      await wrapper.find('.shot-load-more').findComponent(ElButton).trigger('click')
      const oldSignal = getShotPage.mock.calls.at(-1)[2].signal
      getShotPage.mockResolvedValue({ rows: [{ ...shotRow, shotId: 99, projectId: change === '项目' ? 9 : 8 }], total: 1, hasNext: false })
      if (change === '项目') await switchProjectContext(wrapper, '9')
      else {
        await wrapper.find('.shot-filters input').setValue('新筛选')
        await wrapper.find('.shot-filters').findAllComponents(ElButton).find(button => buttonLabel(button) === '查询').trigger('click')
      }
      await flushPromises()
      expect(oldSignal.aborted).toBe(true)
      resolveMore({ rows: [{ ...shotRow, shotId: 42 }], total: 2, hasNext: false })
      await flushPromises()
      expect(wrapper.findComponent(ElTable).props('data').map(row => row.shotId)).toEqual([99])
    } finally { resolveMore?.({ rows: [], total: 0, hasNext: false }); wrapper.unmount() }
  })

  it('连续加载：后台状态刷新保留已经展开的后续批次', async () => {
    vi.useFakeTimers()
    getShotPage.mockImplementation((_id, params) => Promise.resolve({ rows: [{ ...assignableShotRow, shotId: params.pageNum === 1 ? 41 : 42 }], total: 2, hasNext: params.pageNum === 1 }))
    const { wrapper } = await mountView(['shotgrid:shot:list'], null, { closedMenus: true })
    try {
      await wrapper.find('.shot-load-more').findComponent(ElButton).trigger('click')
      await flushPromises()
      expect(wrapper.findComponent(ElTable).props('data')).toHaveLength(2)
      getShotPage.mockClear()
      await vi.advanceTimersByTimeAsync(5000)
      await flushPromises()
      expect(getShotPage.mock.calls.map(call => call[1].pageNum)).toEqual([1, 2])
      expect(wrapper.findComponent(ElTable).props('data').map(row => row.shotId)).toEqual([41, 42])
    } finally { wrapper.unmount(); vi.useRealTimers() }
  })

  it('表格列编辑：镜头号校验失败不提交，成功保留其他字段与版本锁', async () => {
    const detail = { ...shotDetail(8, 41, '0001', '保留原制作内容'), storageDirName: null, directoryStatus: 'not_created', assets: [{ assetId: 2 }], allowedActions: ['shot.edit', 'shot.editIdentity'] }
    getShotPage.mockResolvedValue({ rows: [detail], total: 1, hasNext: false })
    getShotDetail.mockResolvedValue({ data: detail })
    let finish
    updateShot.mockImplementation(() => new Promise(resolve => { finish = resolve }))
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:shot:edit'], null, { closedMenus: true })
    await wrapper.find('[aria-label="编辑镜头号 0001"]').trigger('click')
    await flushPromises()
    const editor = wrapper.findComponent(ShotFormDialog)
    expect(editor.props('embedded')).toBe(true)
    const input = editor.find('input')
    await input.setValue('0')
    await editor.findAll('button').find(button => button.text() === '保存修改').trigger('click')
    await flushPromises()
    expect(updateShot).not.toHaveBeenCalled()
    await vi.waitFor(() => expect(editor.text()).toContain('镜头号须为'))
    await input.setValue('0012')
    await editor.findAll('button').find(button => button.text() === '保存修改').trigger('click')
    await flushPromises()
    expect(updateShot).toHaveBeenCalledWith(8, 41, expect.objectContaining({ shotNo: 12, sceneId: 31, description: '保留原制作内容', assetIds: [2], lockVersion: 0 }))
    expect(editor.findAll('button').find(button => button.text() === '保存修改').classes()).toContain('is-loading')
    finish({ data: { ...detail, shotNo: 12, lockVersion: 1 } })
    await flushPromises()
    expect(wrapper.findComponent(ShotFormDialog).exists()).toBe(false)
    wrapper.unmount()
  })

  it('表格列编辑：制作内容保存失败保留输入，取消放弃后重新打开恢复服务端值', async () => {
    const detail = { ...shotDetail(8, 41, '0001', '原制作内容') }
    getShotPage.mockResolvedValue({ rows: [detail], total: 1, hasNext: false })
    getShotDetail.mockResolvedValue({ data: detail })
    updateShot.mockRejectedValue({ httpStatus: 409, message: '镜头已被其他用户修改' })
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm')
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:shot:edit'], null, { closedMenus: true })
    await wrapper.find('[aria-label="编辑制作内容 0001"]').trigger('click')
    await flushPromises()
    let editor = wrapper.findComponent(ShotFormDialog)
    await editor.find('textarea').setValue('尚未保存的修改')
    await editor.findAll('button').find(button => button.text() === '保存修改').trigger('click')
    await flushPromises()
    expect(editor.find('textarea').element.value).toBe('尚未保存的修改')
    expect(editor.text()).toContain('镜头已被其他用户修改')
    await editor.findAll('button').find(button => button.text() === '取消').trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalled()
    await wrapper.find('[aria-label="编辑制作内容 0001"]').trigger('click')
    await flushPromises()
    editor = wrapper.findComponent(ShotFormDialog)
    expect(editor.find('textarea').element.value).toBe('原制作内容')
    wrapper.unmount()
  })

  it('表格列编辑：表头制作人和日期同步侧边栏，多状态传给服务端分页筛选', async () => {
    const { wrapper } = await mountView(undefined, null, { closedMenus: true })
    await wrapper.find('[aria-label="筛选制作人"]').trigger('click')
    await flushPromises()
    let form = wrapper.findAllComponents(ElForm).find(item => item.attributes('aria-label') === '表头筛选表单')
    await setElSelectValue(form.findComponent(ElSelect), '7')
    await form.findAll('button').find(item => item.text() === '应用').trigger('click')
    await flushPromises()
    expect(useSessionStore().workspaceFilters.assigneeUserId).toBe('7')
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ assigneeUserId: '7' }), expect.anything())
    await wrapper.find('[aria-label="筛选计划时间"]').trigger('click')
    await flushPromises()
    form = wrapper.findAllComponents(ElForm).find(item => item.attributes('aria-label') === '表头筛选表单')
    form.findComponent(ElDatePicker).vm.$emit('update:modelValue', ['2026-10-27', '2026-10-31'])
    await form.findAll('button').find(item => item.text() === '应用').trigger('click')
    await flushPromises()
    expect(useSessionStore().workspaceFilters.productionFrom).toBe('2026-10-27')
    await wrapper.find('[aria-label="筛选镜头状态"]').trigger('click')
    await flushPromises()
    form = wrapper.findAllComponents(ElForm).find(item => item.attributes('aria-label') === '表头筛选表单')
    await setElSelectValue(form.findComponent(ElSelect), ['unassigned', 'in_progress'])
    await form.findAll('button').find(item => item.text() === '应用').trigger('click')
    await flushPromises()
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ shotStatuses: 'unassigned,in_progress', productionFrom: '2026-10-27', productionTo: '2026-10-31' }), expect.anything())
    Object.assign(useSessionStore().workspaceFilters, { assigneeUserId: '', productionFrom: '', productionTo: '' })
    await flushPromises()
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ shotStatuses: 'unassigned,in_progress', assigneeUserId: undefined, productionFrom: undefined }), expect.anything())
    wrapper.unmount()
  })

  it('表格列编辑：制作人入口读取最新详情并保留分配弹窗契约', async () => {
    const detail = { ...shotDetail(8, 41, '0001', '制作内容'), task: null }
    getShotPage.mockResolvedValue({ rows: [detail], total: 1, hasNext: false })
    getShotDetail.mockResolvedValue({ data: detail })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:task:assign'], null, { closedMenus: true })
    await wrapper.find('[aria-label="编辑制作人 0001"]').trigger('click')
    await flushPromises()
    expect(wrapper.findComponent(ShotAssignDialog).props('shot').shotId).toBe(41)
    wrapper.unmount()
  })

  it.each([{ projectId: 9 }, { shotId: 42 }])('表格列编辑：拒绝错误归属详情 %o', async mismatch => {
    const detail = shotDetail(8, 41, '0001', '制作内容')
    getShotPage.mockResolvedValue({ rows: [detail], total: 1, hasNext: false })
    getShotDetail.mockResolvedValue({ data: { ...detail, ...mismatch } })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:shot:edit'], null, { closedMenus: true })
    await wrapper.find('[aria-label="编辑制作内容 0001"]').trigger('click')
    await flushPromises()
    expect(wrapper.findComponent(ShotFormDialog).exists()).toBe(false)
    wrapper.unmount()
  })

  it('侧边栏场次、制作人与预期周期随请求传入当前项目，排期视图沿用条件', async () => {
    const { wrapper } = await mountView(undefined, () => {
      Object.assign(useSessionStore().workspaceFilters, { episodeId: '21', sceneId: '31', assigneeUserId: '7', productionFrom: '2026-10-01', productionTo: '2026-10-31' })
    })
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ episodeId: '21', sceneId: '31', assigneeUserId: '7', productionFrom: '2026-10-01', productionTo: '2026-10-31' }), expect.anything())
    wrapper.findComponent(ElRadioGroup).vm.$emit('update:modelValue', 'gantt')
    await flushPromises()
    expect(wrapper.findComponent({ name: 'ScheduleBoard' }).props('initialFilters')).toMatchObject({ productionFrom: '2026-10-01', productionTo: '2026-10-31', assigneeUserIds: [7] })
    wrapper.unmount()
  })

  it('排期操作读取对应镜头详情，以服务端动作权限显示审核按钮并校验归属', async () => {
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:reviewList:query', 'shotgrid:version:query'])
    try {
      wrapper.findComponent(ElRadioGroup).vm.$emit('update:modelValue', 'gantt')
      await flushPromises()
      const board = wrapper.findComponent({ name: 'ScheduleBoard' })
      const scheduleTask = { projectId: 8, taskId: 69, target: { targetKind: 'shot', targetId: 999 } }
      const detail = { ...shotRow, projectId: 8, shotId: 999, taskId: 69, status: 'reviewing', latestVersion: { versionId: 31 }, allowedActions: ['task.review'] }
      getShotDetail.mockResolvedValue({ data: detail })
      const target = await board.props('actionLoader')(scheduleTask, {})
      expect(getShotDetail).toHaveBeenLastCalledWith(8, 999, {})
      expect(board.props('actionFactory')(target).some(action => action.button.label === '审核任务')).toBe(true)
      expect(board.props('actionFactory')({ ...target, allowedActions: [] }).some(action => action.button.label === '审核任务')).toBe(false)
      getShotDetail.mockResolvedValue({ data: { ...detail, taskId: 70 } })
      await expect(board.props('actionLoader')(scheduleTask, {})).rejects.toThrow('任务与镜头信息已变化')
    } finally { wrapper.unmount() }
  })

  it.each([['in_progress', '去做任务'], ['revision', '去修改'], ['reviewing', '追加审核文件']])('本人任务入口 %s 在抽屉打开并保留路由', async (status, label) => {
    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, taskId: 69, status, allowedActions: ['task.work'] }], total: 1 })
    const { wrapper, router } = await mountView(['shotgrid:shot:list', 'shotgrid:task:query'])
    openWorkDrawer.mockClear()
    const button = wrapper.findAllComponents(ElButton).find(item => item.text() === label)
    expect(button).toBeTruthy()
    await button.trigger('click')
    expect(openWorkDrawer).toHaveBeenCalledWith('/tasks/69')
    expect(router.currentRoute.value.fullPath).toBe('/shots?projectId=8')
    wrapper.unmount()
  })

  it.each([['storyboard', true], ['storyboard', false]])('%s 操作按权限显示且不冒泡打开履历：查询权限=%s', async (viewMode, permitted) => {
    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, taskId: 69, status: 'reviewing', allowedActions: ['task.work'] }], total: 1 })
    const { wrapper } = await mountView(['shotgrid:shot:list', ...(permitted ? ['shotgrid:task:query'] : [])])
    try {
      wrapper.findComponent(ElRadioGroup).vm.$emit('update:modelValue', viewMode)
      await flushPromises()
      const card = wrapper.find('.story-frame')
      const actions = card.find('.shot-row-actions')
      expect(actions.exists()).toBe(true)
      expect(actions.text()).toContain('制作履历')
      expect(actions.text().includes('查看任务')).toBe(permitted)
      expect(actions.text().includes('追加审核文件')).toBe(permitted)
      if (permitted) {
        const button = actions.findAll('button').find(item => item.text() === '追加审核文件')
        openWorkDrawer.mockClear()
        getShotDetail.mockClear()
        await button.trigger('keydown', { key: 'Enter' })
        await button.trigger('click')
        await flushPromises()
        expect(openWorkDrawer).toHaveBeenCalledWith('/tasks/69')
        expect(getShotDetail).not.toHaveBeenCalled()
        expect(wrapper.findComponent(ShotDetailView).exists()).toBe(false)
      }
    } finally { wrapper.unmount() }
  })

  it.each([
    ['completed', 69, true, true],
    ['revision', 69, true, true],
    ['unassigned', null, true, false],
    ['completed', 69, false, false]
  ])('任务入口按查询权限和任务存在性显示：%s / %s / %s', async (status, taskId, permitted, visible) => {
    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, status, taskId, allowedActions: [] }], total: 1 })
    const { wrapper, router } = await mountView(['shotgrid:shot:list', ...(permitted ? ['shotgrid:task:query'] : [])])
    openWorkDrawer.mockClear()
    const button = wrapper.findAllComponents(ElButton).find(item => item.text() === '查看任务')
    expect(Boolean(button)).toBe(visible)
    if (visible) {
      await button.trigger('click')
      expect(openWorkDrawer).toHaveBeenCalledWith('/tasks/69')
      expect(router.currentRoute.value.fullPath).toBe('/shots?projectId=8')
    }
    wrapper.unmount()
  })

  it.each([['reviewing', 'task.review', '审核任务'], ['revision', 'task.appendIssue', '追加发送问题']])('审核入口 %s 使用真实审核单编号在抽屉打开', async (status, action, label) => {
    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, taskId: 69, status, latestVersion: { versionId: 31 }, allowedActions: [action] }], total: 1 })
    getVersionDetail.mockResolvedValue({ data: { versionId: 31, taskId: 69, autoReviewList: { reviewListId: 87 } } })
    const { wrapper, router } = await mountView(['shotgrid:shot:list', 'shotgrid:reviewList:query', 'shotgrid:version:query', 'shotgrid:note:add'])
    openWorkDrawer.mockClear()
    await wrapper.findAllComponents(ElButton).find(item => item.text() === label).trigger('click')
    await flushPromises()
    expect(openWorkDrawer).toHaveBeenCalledWith('/reviews/87')
    expect(router.currentRoute.value.fullPath).toBe('/shots?projectId=8')
    wrapper.unmount()
  })

  it('镜头表格向只读制作人显示双时间与独立时间状态，空时间不伪造', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-08-28T12:00:00'))
    getProjectDetail.mockResolvedValue({ data: { ...projectRow, projectStatus: 'active', storageStatus: 'ready', myProjectRole: 'creator' } })
    getShotPage.mockResolvedValue({ rows: [
      { ...shotRow, expectedStartTime: '2026-08-28T09:30:00', expectedEndTime: '2026-08-30T18:00:00' },
      { ...shotRow, shotId: 42, expectedStartTime: '2026-08-28T10:00:00', expectedEndTime: '2026-08-29T12:00:00' },
      { ...shotRow, shotId: 43, expectedStartTime: '2026-08-27T09:00:00', expectedEndTime: '2026-08-28T12:00:00' },
      { ...shotRow, shotId: 44, expectedStartTime: null, expectedEndTime: null },
      { ...shotRow, shotId: 45, status: 'completed', expectedStartTime: '2026-08-27T09:00:00', expectedEndTime: '2026-08-28T10:00:00' }
    ], total: 5 })
    let wrapper
    try {
      ;({ wrapper } = await mountView(['shotgrid:shot:list']))
      const headers = wrapper.findAll('.el-table__header-wrapper th').map(cell => cell.text())
      expect(headers).toContain('计划时间')
      expect(headers).not.toContain('时间状态')
      const rows = wrapper.findAll('.shot-data-table .el-table__body-wrapper tbody tr')
      expect(rows[0].find('.task-expected-start').text()).toBe('2026/08/28 09:30')
      expect(rows[0].find('.task-expected-end').text()).toBe('2026/08/30 18:00')
      expect(rows.map(row => row.find('.task-time-state').text())).toEqual(['正常', '临近结束', '已延期', '未设置时间', ''])
      expect(rows[3].find('.task-expected-start').text()).toBe('—')
      expect(rows[3].find('.task-expected-end').text()).toBe('—')
    } finally { wrapper?.unmount(); vi.useRealTimers() }
  })

  it.each([false, true])('镜头行直接进入分配表单并保留任务锁版本：已有任务=%s', async withTask => {
    const row = { ...assignableShotRow, status: withTask ? 'not_started' : 'unassigned', taskLockVersion: withTask ? 6 : null, assignee: withTask ? shotRow.assignee : null }
    const task = withTask ? { taskId: 71, lockVersion: 6, assignee: { userId: 7 }, priority: 'normal' } : null
    getShotPage.mockResolvedValue({ rows: [row], total: 1 })
    getShotDetail.mockResolvedValue({ data: { ...row, task, allowedActions: ['task.assign'] } })
    assignShotTask.mockReset().mockResolvedValue({ data: { taskId: 71 } })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:task:assign'])
    try {
      const button = wrapper.find('[aria-label="编辑制作人 0001"]')
      expect(button.attributes('disabled')).toBeUndefined()
      await button.trigger('click')
      await flushPromises()
      const dialog = wrapper.findComponent(ShotAssignDialog)
      expect(dialog.exists()).toBe(true)
      expect(dialog.props('shot').shotId).toBe(41)
      expect(wrapper.findComponent(ShotDetailView).exists()).toBe(false)
      await setElSelectValue(dialog.findComponent(ElSelect), [7])
      await dialog.findAllComponents(ElButton).find(item => buttonLabel(item) === (withTask ? '确认改派' : '确认分配制作人')).trigger('click')
      await flushPromises()
      expect(assignShotTask).toHaveBeenCalledWith(8, 41, withTask ? { assigneeUserIds: [7], taskLockVersion: 6 } : { assigneeUserIds: [7] })
      expect(wrapper.findComponent(ShotAssignDialog).exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('未排期镜头从状态栏不能开工，可由计划时间栏进入排期', async () => {
    const row = { ...shotRow, status: 'not_started', taskId: 71, taskLockVersion: 3, lockVersion: 2, allowedActions: ['task.start'] }
    getShotPage.mockResolvedValue({ rows: [row], total: 1 })
    startTask.mockReset()
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:task:start', 'shotgrid:task:schedule'])
    expect(wrapper.findAllComponents(ElButton).map(buttonLabel)).not.toContain('确认开工')
    expect(wrapper.find('[aria-label="编辑计划时间 0001"]').attributes('disabled')).toBeUndefined()
    expect(startTask).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('镜头行分配操作重新检查服务端权限并隔离切换项目后的迟到详情', async () => {
    getShotPage.mockResolvedValue({ rows: [assignableShotRow], total: 1 })
    getProjectPage.mockResolvedValue({ rows: [projectRow, { ...projectRow, projectId: 9, projectName: '新项目' }], total: 2 })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:task:assign'])
    getShotDetail.mockResolvedValueOnce({ data: { ...shotRow, allowedActions: [] } })
    try {
      const button = wrapper.find('[aria-label="编辑制作人 0001"]')
      expect(button).toBeDefined()
      await button.trigger('click')
      await flushPromises()
      expect(wrapper.findComponent(ShotAssignDialog).exists()).toBe(false)
      let finish
      getShotDetail.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
      await wrapper.find('[aria-label="编辑制作人 0001"]').trigger('click')
      const signal = getShotDetail.mock.calls.at(-1)[2].signal
      await switchProjectContext(wrapper, '9')
      await flushPromises()
      finish({ data: { ...shotRow, allowedActions: ['task.assign'] } })
      await flushPromises()
      expect(signal.aborted).toBe(true)
      expect(wrapper.findComponent(ShotAssignDialog).exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('只有可审核镜头能进入批量整体反馈，并展示退回确认表单', async () => {
    getVersionReviewContext.mockImplementation(versionId => Promise.resolve({ data: {
      currentVersion: { versionId, versionStatus: 'pending_review', lockVersion: 0 },
      carriedIssues: [], currentVersionDrafts: []
    } }))
    getShotPage.mockResolvedValue({ rows: [
      { ...shotRow, taskId: 71, status: 'reviewing', allowedActions: ['task.review'], latestVersion: { versionId: 31, versionNumber: 'V001', status: 'pending_review' } },
      { ...shotRow, shotId: 42, status: 'completed', allowedActions: [] }
    ], total: 2 })
    getTaskDetail.mockResolvedValue({ data: { taskId: 71, project: { projectId: 8 }, taskKind: 'shot_video', taskStatus: 'pending_review', allowedActions: ['task.feedback'], target: { shotId: 41 }, latestVersion: { versionId: 31 } } })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:note:add', 'shotgrid:version:review', 'shotgrid:version:query', 'shotgrid:task:query'])
    expect(shotRowCheckboxes(wrapper).map(item => item.element.disabled)).toEqual([false, true])
    await setShotHeaderSelection(wrapper, true)
    await wrapper.findAllComponents(ElButton).find(button => button.text() === '批量添加反馈（1）').trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('共同反馈（适用于全部所选镜头）')
    wrapper.unmount()
  })

  it('固定批量栏：未选禁用，全选只选可操作镜头，清空后保留三个入口', async () => {
    getShotPage.mockResolvedValue({ rows: [assignableShotRow, { ...assignableShotRow, shotId: 42, sceneCode: '002' }, { ...shotRow, shotId: 43, status: 'completed', allowedActions: [] }], total: 3, hasNext: false })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:task:assign'])
    try {
      const bar = wrapper.get('[aria-label="镜头批量操作"]')
      const button = name => bar.findAllComponents(ElButton).find(item => item.text().startsWith(name))
      for (const label of ['批量添加反馈', '批量修改周期', '批量分配制作人']) expect(button(label).props('disabled')).toBe(true)
      await button('全选当前结果').trigger('click'); await flushPromises()
      expect(selectedTableShots(wrapper).map(row => row.shotId)).toEqual([41, 42])
      expect(bar.text()).toContain('已选 2 个镜头')
      expect(button('批量分配制作人').props('disabled')).toBe(false)
      expect(button('批量修改周期').props('disabled')).toBe(true)
      expect(button('批量添加反馈').props('disabled')).toBe(true)
      await button('清空选择').trigger('click'); await flushPromises()
      expect(selectedTableShots(wrapper)).toEqual([])
      expect(bar.text()).toContain('已选 0 个镜头')
      expect(button('批量分配制作人').props('disabled')).toBe(true)
    } finally { wrapper.unmount() }
  })

  it('批量结果：刷新失败仍取消已成功镜头，保留未完成项；旧项目结果不影响选择', async () => {
    const rows = [41, 42].map(shotId => ({ ...assignableShotRow, shotId }))
    getShotPage.mockResolvedValue({ rows, total: 2, hasNext: false })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:task:assign'], null, { closedMenus: true })
    try {
      await setShotHeaderSelection(wrapper, true)
      const dialog = wrapper.findComponent({ name: 'ShotTaskFeedbackDialog' })
      dialog.vm.$emit('closed', { projectId: 9, changed: true, completedShotIds: [41] }); await flushPromises()
      expect(selectedTableShots(wrapper).map(row => row.shotId)).toEqual([41, 42])
      getShotPage.mockRejectedValueOnce(new Error('暂时无法刷新'))
      dialog.vm.$emit('closed', { projectId: 8, changed: true, uncertain: true, completedShotIds: [41] }); await flushPromises()
      expect(selectedTableShots(wrapper).map(row => row.shotId)).toEqual([42])
    } finally { wrapper.unmount() }
  })

  it('制作中镜头从批量分配制作人直接进入负责人调整，保持原锁版本', async () => {
    const rows = [41, 42].map(shotId => ({ ...shotRow, shotId, taskId: shotId + 100, taskLockVersion: 3, lockVersion: 2, status: 'in_progress', allowedActions: ['task.adjust'] }))
    getShotPage.mockResolvedValue({ rows, total: 2, hasNext: false })
    getShotDetail.mockImplementation((_project, shotId) => Promise.resolve({ data: { ...rows.find(row => row.shotId === shotId), task: { taskId: shotId + 100, lockVersion: 3, assignee: { userId: 7 } } } }))
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:task:query', 'shotgrid:task:edit', 'shotgrid:task:assign'])
    try {
      await setShotHeaderSelection(wrapper, true)
      const button = wrapper.findAllComponents(ElButton).find(item => item.text().startsWith('批量分配制作人'))
      expect(button.props('disabled')).toBe(false)
      await button.trigger('click'); await flushPromises()
      const context = wrapper.getComponent({ name: 'ProductionAdjustmentDialog' }).props('context')
      expect(context.initialFields).toEqual(['assigneeUserIds'])
      expect(context.shots.map(row => [row.taskId, row.taskLockVersion, row.lockVersion])).toEqual([[141, 3, 2], [142, 3, 2]])
      expect(batchAssignShotTasks).not.toHaveBeenCalled()
    } finally { wrapper.unmount() }
  })

  it('原生表格选择同步批量操作，表头全选跳过不能操作的镜头', async () => {
    getShotPage.mockResolvedValue({ rows: [
      assignableShotRow,
      { ...assignableShotRow, shotId: 42, shotCode: '0002' },
      { ...shotRow, shotId: 43, shotCode: '0003', status: 'completed' }
    ], total: 3 })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:task:assign'])
    try {
      const checkboxes = shotRowCheckboxes(wrapper)
      expect(checkboxes.map(checkbox => checkbox.element.disabled)).toEqual([false, false, true])
      await checkboxes[0].setValue(true)
      await flushPromises()
      expect(selectedTableShots(wrapper).map(row => row.shotId)).toEqual([41])
      expect(wrapper.text()).toContain('批量分配制作人（1）')
      expect(shotHeaderCheckbox(wrapper).element.indeterminate).toBe(true)

      await setShotHeaderSelection(wrapper, true)
      expect(selectedTableShots(wrapper).map(row => row.shotId)).toEqual([41, 42])
      expect(wrapper.text()).toContain('批量分配制作人（2）')
      expect(checkboxes[2].element.checked).toBe(false)

      await setShotHeaderSelection(wrapper, false)
      expect(selectedTableShots(wrapper)).toEqual([])
      expect(wrapper.text()).not.toContain('批量分配制作人（')
    } finally {
      wrapper.unmount()
    }
  })

  it.each([
    ['preparing', []], ['in_progress', []], ['reviewing', []], ['revision', []], ['completed', []],
    ['not_started', undefined]
  ])('镜头 %s 缺少改派权限投影时不显示入口且不能批量选择', async (status, allowedActions) => {
    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, status, allowedActions }], total: 1 })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:task:assign'])
    try {
      expect(wrapper.find('[aria-label="编辑制作人 0001"]').attributes('disabled')).toBeDefined()
      expect(shotRowCheckboxes(wrapper)[0].element.disabled).toBe(true)
      await setShotHeaderSelection(wrapper, true)
      expect(selectedTableShots(wrapper)).toEqual([])
    } finally { wrapper.unmount() }
  })

  it('没有批量操作权限时行选择禁用，表头全选不会选中镜头', async () => {
    const { wrapper } = await mountView(['shotgrid:shot:list'])
    expect(shotRowCheckboxes(wrapper)[0].element.disabled).toBe(true)
    await setShotHeaderSelection(wrapper, true)
    expect(selectedTableShots(wrapper)).toEqual([])
    wrapper.unmount()
  })

  it('表格刷新使用加载遮罩，空结果由表格空态展示', async () => {
    const { wrapper } = await mountView()
    let resolvePage
    try {
      getShotPage.mockImplementationOnce(() => new Promise(resolve => { resolvePage = resolve }))
      await wrapper.find('button[aria-label="刷新镜头"]').trigger('click')
      await flushPromises()
      expect(wrapper.find('.shot-data-table .el-loading-mask').exists()).toBe(true)
      resolvePage({ rows: [], total: 0 })
      await flushPromises()
      expect(wrapper.find('.shot-data-table .el-table__empty-text').text()).toContain('当前筛选没有镜头')
      expect(wrapper.find('.shot-data-table .el-table__empty-text').text()).toContain('可以调整集、场次、状态或制作人筛选')
    } finally {
      resolvePage?.({ rows: [], total: 0 })
      wrapper.unmount()
    }
  })

  it('列表自动刷新移除已开工和消失的选择，待开工镜头继续低频查询', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    getShotPage.mockResolvedValueOnce({ rows: [
      { ...shotRow, status: 'preparing' },
      { ...assignableShotRow, shotId: 42, shotCode: '0002' },
      { ...assignableShotRow, shotId: 43, shotCode: '0003' }
    ], total: 3 })
    getShotPage.mockResolvedValue({ rows: [
      { ...shotRow, description: '轮询后的最新镜头内容' },
      { ...assignableShotRow, shotId: 42, shotCode: '0002' }
    ], total: 2 })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:task:assign'])
    try {
      expect(findTag(wrapper, '目录准备中')).toBeDefined()
      await setShotHeaderSelection(wrapper, true)
      expect(wrapper.text()).toContain('批量分配制作人（2）')
      const calls = getShotPage.mock.calls.length
      await vi.advanceTimersByTimeAsync(1500)
      await flushPromises()
      expect(wrapper.find('.shot-data-table .el-loading-mask').exists()).toBe(false)
      expect(getShotPage).toHaveBeenCalledTimes(calls + 1)
      expect(findTag(wrapper, '制作中')).toBeDefined()
      expect(findTag(wrapper, '目录准备中')).toBeUndefined()
      expect(shotRowCheckboxes(wrapper).map(checkbox => checkbox.element.checked)).toEqual([false, true])
      expect(selectedTableShots(wrapper)).toEqual([
        expect.objectContaining({ shotId: 42 })
      ])
      expect(wrapper.text()).toContain('批量分配制作人（1）')
      await vi.advanceTimersByTimeAsync(5000)
      await flushPromises()
      expect(getShotPage).toHaveBeenCalledTimes(calls + 2)
    } finally {
      wrapper.unmount()
      vi.useRealTimers()
    }
  })

  it.each(['查询', '项目', '视图'])('%s 切换立即清空表格选择，响应返回后不恢复旧选择', async (changeType) => {
    getProjectPage.mockResolvedValue({ rows: [projectRow, { projectId: 9, projectCode: 'NEW', projectName: '新项目' }], total: 2 })
    getShotPage.mockResolvedValue({ rows: [assignableShotRow], total: 201, hasNext: true })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:task:assign'])
    let resolvePage
    try {
      await shotRowCheckboxes(wrapper)[0].setValue(true)
      await flushPromises()
      expect(wrapper.text()).toContain('批量分配制作人（1）')
      getShotPage.mockImplementationOnce(() => new Promise(resolve => { resolvePage = resolve }))
      if (changeType === '查询') {
        await wrapper.find('.shot-filters input').setValue('动力舱')
        await wrapper.find('.shot-filters').findAllComponents(ElButton).find(button => buttonLabel(button) === '查询').trigger('click')

      } else if (changeType === '项目') {
        await switchProjectContext(wrapper, '9')
      } else {
        await wrapper.findAllComponents(ElRadioButton).find(button => buttonLabel(button) === '故事板').find('input[type="radio"]').setValue(true)
      }
      await flushPromises()
      expect(wrapper.text()).not.toContain('批量分配制作人（')
      if (wrapper.findComponent(ElTable).exists()) {
        expect(selectedTableShots(wrapper)).toEqual([])
      }
      resolvePage({ rows: [{ ...assignableShotRow, projectId: changeType === '项目' ? 9 : 8 }], total: 201, hasNext: true })
      await flushPromises()
      if (changeType === '视图') {
        await wrapper.findAllComponents(ElRadioButton).find(button => buttonLabel(button) === '表格').find('input[type="radio"]').setValue(true)
        await flushPromises()
      }
      expect(shotRowCheckboxes(wrapper)[0].element.checked).toBe(false)
      expect(selectedTableShots(wrapper)).toEqual([])
      expect(wrapper.text()).not.toContain('批量分配制作人（')
    } finally {
      resolvePage?.({ rows: [], total: 0 })
      wrapper.unmount()
    }
  })

  it('列表自动刷新不会提交未确认的搜索词，查询后沿用当前筛选', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, status: 'preparing' }], total: 1 })
    const { wrapper } = await mountView()
    try {
      const form = wrapper.find('.shot-filters')
      await form.find('input').setValue('动力舱')
      const calls = getShotPage.mock.calls.length
      await vi.advanceTimersByTimeAsync(5000)
      expect(getShotPage).toHaveBeenCalledTimes(calls)
      await form.findAllComponents(ElButton).find(button => buttonLabel(button) === '查询').trigger('click')
      await flushPromises()
      getShotPage.mockResolvedValue({ rows: [shotRow], total: 1 })
      await vi.advanceTimersByTimeAsync(1500)
      await flushPromises()
      expect(getShotPage).toHaveBeenCalledTimes(calls + 2)
      expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ keyword: '动力舱', pageNum: 1 }), expect.anything())
      expect(form.find('input').element.value).toBe('动力舱')
      expect(findTag(wrapper, '制作中')).toBeDefined()
    } finally {
      wrapper.unmount()
      vi.useRealTimers()
    }
  })

  it('列表自动刷新在开始加载编辑弹窗时即中止，不替换编辑快照', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, status: 'not_started' }], total: 1 })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:edit'])
    let resolvePoll
    let resolveDetail
    try {
      getShotPage.mockImplementationOnce(() => new Promise(resolve => { resolvePoll = resolve }))
      await vi.advanceTimersByTimeAsync(5000)
      const signal = getShotPage.mock.lastCall[2].signal
      getShotDetail.mockImplementationOnce(() => new Promise(resolve => { resolveDetail = resolve }))
      await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button).startsWith('编辑制作内容')).trigger('click')
      expect(signal.aborted).toBe(true)
      resolveDetail({ data: { ...shotDetail(8, 41, '0001', '正在编辑的内容'), status: 'not_started', lockVersion: 3 } })
      await flushPromises()
      const calls = getShotPage.mock.calls.length
      resolvePoll({ rows: [{ ...shotRow, lockVersion: 4 }], total: 1 })
      await vi.advanceTimersByTimeAsync(10000)
      await flushPromises()
      expect(getShotPage).toHaveBeenCalledTimes(calls)
      expect(wrapper.findComponent(ShotFormDialog).props('shot')).toMatchObject({ description: '正在编辑的内容', lockVersion: 3 })
      expect(findTag(wrapper, '历史任务待恢复')).toBeDefined()
    } finally {
      wrapper.unmount()
      vi.useRealTimers()
    }
  })

  it('列表自动刷新切项目再返回时丢弃旧响应，卸载后中止请求', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const project9 = { projectId: 9, projectCode: 'NEW', projectName: '新项目' }
    getProjectPage.mockResolvedValue({ rows: [projectRow, project9], total: 2 })
    getProjectDetail.mockImplementation(projectId => Promise.resolve({ data: {
      ...(Number(projectId) === 8 ? projectRow : project9), projectStatus: 'active', storageStatus: 'ready', myProjectRole: 'director'
    } }))
    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, status: 'preparing' }], total: 1 })
    const { wrapper } = await mountView()
    let resolveOld
    let resolveUnmounted
    try {
      getShotPage.mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve }))
      await vi.advanceTimersByTimeAsync(1500)
      const oldSignal = getShotPage.mock.lastCall[2].signal
      await switchProjectContext(wrapper, '9')
      await flushPromises()
      await switchProjectContext(wrapper, '8')
      await flushPromises()
      expect(oldSignal.aborted).toBe(true)
      resolveOld({ rows: [{ ...shotRow, description: '迟到的旧项目内容' }], total: 1 })
      await flushPromises()
      expect(wrapper.text()).not.toContain('迟到的旧项目内容')
      expect(findTag(wrapper, '目录准备中')).toBeDefined()
      getShotPage.mockImplementationOnce(() => new Promise(resolve => { resolveUnmounted = resolve }))
      await vi.advanceTimersByTimeAsync(1500)
      const signal = getShotPage.mock.lastCall[2].signal
      wrapper.unmount()
      expect(signal.aborted).toBe(true)
      const calls = getShotPage.mock.calls.length
      resolveUnmounted({ rows: [shotRow], total: 1 })
      await vi.advanceTimersByTimeAsync(10000)
      expect(getShotPage).toHaveBeenCalledTimes(calls)
    } finally {
      if (wrapper.exists()) wrapper.unmount()
      vi.useRealTimers()
    }
  })

  it.each(['table', 'storyboard'])('%s 视图镜头无需排期或确认开工', async viewMode => {
    startTask.mockClear()
    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, taskId: 71, status: 'in_progress', description: '', expectedStartTime: null, expectedEndTime: null, allowedActions: ['task.start', 'task.work'] }], total: 1, hasNext: false })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:task:start', 'shotgrid:task:query', 'shotgrid:version:add'])
    try {
      wrapper.findComponent(ElRadioGroup).vm.$emit('update:modelValue', viewMode)
      await flushPromises()
      expect(wrapper.findAllComponents(ElButton).map(buttonLabel)).not.toContain('确认开工')
      expect(wrapper.text()).not.toContain('编辑镜头')
      expect(wrapper.findComponent({ name: 'TaskStartDialog' }).exists()).toBe(false)
      expect(startTask).not.toHaveBeenCalled()
    } finally { wrapper.unmount() }
  })

  it.each(['platform', 'backend', 'creator'])('缺少 %s 开工授权时不显示镜头开始按钮', async missing => {
    getShotPage.mockResolvedValue({ rows: [{
      ...shotRow, taskId: 71, status: 'not_started',
      allowedActions: missing === 'backend' ? [] : ['task.start']
    }], total: 1, hasNext: false })
    if (missing === 'creator') getProjectDetail.mockResolvedValue({ data: {
      ...projectRow, projectStatus: 'active', storageStatus: 'ready', myProjectRole: 'creator'
    } })
    const { wrapper } = await mountView(missing === 'platform'
      ? ['shotgrid:shot:list'] : ['shotgrid:shot:list', 'shotgrid:task:start'])
    try {
      expect(wrapper.findAllComponents(ElButton).map(buttonLabel)).not.toContain('确认开工')
    } finally {
      wrapper.unmount()
    }
  })

  it('镜头列表展开制作要求时展示已有参考内容', async () => {
    const row = { ...shotRow, referenceFiles: [{ fileId: '11111111-1111-4111-8111-111111111111', originalName: '镜头参考.pdf', contentType: 'application/pdf', fileSize: 100, downloadUrl: '/shot-grid/tasks/31/reference-files/11111111-1111-4111-8111-111111111111/download' }] }
    getShotPage.mockResolvedValue({ rows: [row], total: 1 })
    const { wrapper } = await mountView()
    try {
      await wrapper.find('.el-table__expand-icon').trigger('click')
      await flushPromises()
      expect(wrapper.find('.shot-expanded-details').text()).toContain('参考内容')
      expect(wrapper.find('.shot-expanded-details').text()).toContain('镜头参考.pdf')
    } finally { wrapper.unmount() }
  })

  it('制作中镜头显示单条和批量调整入口，冻结双锁并在取消后保留选择', async () => {
    const rows = [41, 42].map(shotId => ({ ...shotRow, shotId, taskId: shotId + 100, taskLockVersion: 3, lockVersion: 2, status: 'in_progress', allowedActions: ['task.adjust'] }))
    getShotPage.mockResolvedValue({ rows, total: 2, hasNext: false })
    getShotDetail.mockImplementation((_project, shotId) => Promise.resolve({ data: { ...rows.find(row => row.shotId === shotId), task: { taskId: shotId+100, lockVersion: 3, assignee: { userId: 7 }, priority: 'normal' } } }))
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:task:query', 'shotgrid:task:edit'])
    try {
      expect(wrapper.findAllComponents(ElButton).filter(item => buttonLabel(item).startsWith('编辑制作内容'))).toHaveLength(2)
      await setShotHeaderSelection(wrapper, true)
      const button = wrapper.findAllComponents(ElButton).find(item => buttonLabel(item).startsWith('批量编辑制作任务'))
      await button.trigger('click'); await flushPromises()
      const dialog = wrapper.findComponent({ name: 'ProductionAdjustmentDialog' })
      expect(dialog.props('context').shots.map(shot => [shot.taskId, shot.taskLockVersion, shot.lockVersion])).toEqual([[141, 3, 2], [142, 3, 2]])
      await dialog.findAllComponents(ElButton).find(item => buttonLabel(item) === '关闭').trigger('click'); await flushPromises()
      expect(wrapper.findComponent({ name: 'ProductionAdjustmentDialog' }).exists()).toBe(false)
      expect(selectedTableShots(wrapper)).toHaveLength(2)
    } finally { wrapper.unmount() }
  })

  it.each([['revision', 'rejected'], ['completed', 'final']])('跨场次镜头 %s 通过表格选择直接反馈，冻结版本，取消时保留选择', async (status, versionStatus) => {
    const rows = [41, 42].map((shotId, index) => ({ ...shotRow, shotId, taskId: shotId, sceneCode: `00${index + 1}`, status, allowedActions: ['task.appendIssue'],
      latestVersion: { versionId: 31 + index, versionNumber: 'V001', status: versionStatus }
    }))
    getShotPage.mockResolvedValue({ rows, total: 2, hasNext: false })
    getVersionReviewContext.mockImplementation(versionId => Promise.resolve({ data: {
      canAppendIssues: true, currentVersion: { versionId, versionStatus, lockVersion: 2 }
    } }))
    getTaskDetail.mockImplementation(taskId => Promise.resolve({ data: { taskId, project: { projectId: 8 }, taskKind: 'shot_video', taskStatus: status, allowedActions: ['task.feedback'], target: { shotId: taskId }, latestVersion: { versionId: taskId - 10 } } }))
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:task:query', 'shotgrid:version:review', 'shotgrid:version:query', 'shotgrid:reviewList:query', 'shotgrid:note:add'])
    try {
      await setShotHeaderSelection(wrapper, true)
      const button = wrapper.findAllComponents(ElButton).find(item => buttonLabel(item).startsWith('批量添加反馈'))
      expect(buttonLabel(button)).toContain('2')
      await button.trigger('click')
      await flushPromises()
      const dialog = wrapper.findComponent({ name: 'ShotTaskFeedbackDialog' })
      expect(dialog.getComponent(ElTable).props('data').map(target => target.versionId)).toEqual([31, 32])
      expect(document.body.textContent).toContain('EP001 / 002')
      expect(dialog.findAllComponents(ElInput).length).toBeGreaterThan(0)
      await dialog.findAllComponents(ElButton).find(item => buttonLabel(item) === '取消').trigger('click')
      await flushPromises()
      expect(dialog.getComponent(ElDialog).props('modelValue')).toBe(false)
      expect(selectedTableShots(wrapper)).toHaveLength(2)
    } finally { wrapper.unmount() }
  })

  it.each(['permission', 'action', 'state', 'role'])('缺少 %s 时不开放批量追加问题', async missing => {
    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, status: missing === 'state' ? 'reviewing' : 'revision',
      allowedActions: missing === 'action' ? [] : ['task.appendIssue'],
      latestVersion: { versionId: 31, versionNumber: 'V001', status: 'rejected' }
    }], total: 1, hasNext: false })
    if (missing === 'role') getProjectDetail.mockResolvedValue({ data: { ...projectRow, projectStatus: 'active', storageStatus: 'ready', myProjectRole: 'creator' } })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:version:review', 'shotgrid:version:query', 'shotgrid:reviewList:query', ...(missing === 'permission' ? [] : ['shotgrid:note:add'])])
    try {
      expect(shotRowCheckboxes(wrapper)[0].element.disabled).toBe(true)
      expect(wrapper.findAllComponents(ElButton).some(item => buttonLabel(item).startsWith('批量追加发送问题'))).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('镜头可以选填排期，已有排期也不显示确认开工', async () => {
    const row = { ...shotRow, taskId: 71, status: 'not_started', allowedActions: ['task.start'] }
    getShotPage.mockResolvedValue({ rows: [row, { ...row, shotId: 42, taskId: 72, expectedStartTime: '2026-10-01', expectedEndTime: '2026-10-02' }], total: 2, hasNext: false })
    getShotDetail.mockResolvedValue({ data: { ...row, task: { taskId: 71, lockVersion: row.taskLockVersion } } })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:task:schedule', 'shotgrid:task:start'])
    try {
      const buttons = wrapper.findAllComponents(ElButton)
      expect(buttons.filter(item => buttonLabel(item) === '确认开工')).toHaveLength(0)
      await wrapper.find('[aria-label="编辑计划时间 0001"]').trigger('click'); await flushPromises()
      expect(wrapper.findComponent({ name: 'BatchShotStartDialog' }).props('context').single).toBe(true)
      expect(document.body.textContent).toContain('排期原因')
      expect(document.body.textContent).not.toContain('确认镜头开工')
    } finally { wrapper.unmount() }
  })

  it('仅有排期权限可选择待开工任务并打开独立批量排期入口', async () => {
    const row = { ...shotRow, taskId: 71, status: 'not_started', allowedActions: [] }
    getShotPage.mockResolvedValue({ rows: [row], total: 1, hasNext: false })
    getShotDetail.mockResolvedValue({ data: { ...row, task: { taskId: 71, lockVersion: row.taskLockVersion } } })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:task:schedule'])
    try {
      await setShotHeaderSelection(wrapper, true)
      const button = wrapper.findAllComponents(ElButton).find(item => buttonLabel(item).startsWith('批量修改周期'))
      await button.trigger('click'); await flushPromises()
      expect(wrapper.findComponent({ name: 'BatchShotStartDialog' }).props('context').mode).toBe('schedule')
      expect(wrapper.findAllComponents(ElButton).some(item => buttonLabel(item).startsWith('确认开工（'))).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('选中含不可开工镜头时不显示批量开工，不偷偷跳过选中项', async () => {
    getShotPage.mockResolvedValue({ rows: [
      { ...shotRow, taskId: 71, status: 'not_started', expectedStartTime: '2026-10-01T09:00:00', expectedEndTime: '2026-10-02T18:00:00', allowedActions: ['task.start'] },
      { ...shotRow, shotId: 42, taskId: null, status: 'unassigned', allowedActions: ['task.assign'] }
    ], total: 2, hasNext: false })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:query', 'shotgrid:task:start', 'shotgrid:task:assign'])
    try {
      await setShotHeaderSelection(wrapper, true)
      expect(selectedTableShots(wrapper)).toHaveLength(1)
      expect(wrapper.findAllComponents(ElButton).some(item => buttonLabel(item).startsWith('批量确认开工'))).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('镜头卡片整合为故事板并保留表格与排期视图', async () => {
    const { wrapper } = await mountView()
    const projectForm = wrapper.findAllComponents(ElForm).find(form => form.classes().includes('project-context'))
    const filterForm = wrapper.findAllComponents(ElForm).find(form => form.classes().includes('shot-filters'))
    expect(projectForm.props('model')).toMatchObject({ projectId: '8', scope: '' })
    expect(projectForm.props('rules')).toHaveProperty('projectId')
    expect(projectForm.findComponent(ElSelect).exists()).toBe(false)
    expect(filterForm.props('model')).toMatchObject({ keyword: '', episodeId: '', sceneId: '', shotStatus: '', assigneeUserId: '' })
    expect(filterForm.props('rules')).toMatchObject({
      keyword: expect.any(Array),
      episodeId: expect.any(Array),
      sceneId: expect.any(Array),
      shotStatus: expect.any(Array),
      assigneeUserId: expect.any(Array)
    })
    expect(filterForm.findAllComponents(ElFormItem).map(item => item.props('prop'))).toEqual(expect.arrayContaining(['keyword', 'episodeId', 'sceneId', 'shotNoStart', 'shotNoEnd']))
    const queryButton = filterForm.findAllComponents(ElButton).find(button => buttonLabel(button) === '查询')
    expect(queryButton.props('nativeType')).toBe('button')
    getShotPage.mockClear()
    await queryButton.trigger('click')
    await flushPromises()
    expect(getShotPage).toHaveBeenCalledWith(8, expect.objectContaining({ pageNum: 1 }), expect.anything())
    expect(wrapper.text()).toContain('LCFR · 罗刹夫人')
    expect(wrapper.find('[aria-label="编辑镜头号 0001"]').element.parentElement.textContent.trim()).toBe('0001')
    expect(wrapper.find('[aria-label="编辑时长 0001"]').element.parentElement.textContent.trim()).toBe('3.5 秒')
    expect(wrapper.text()).toContain('镜头缓慢推进动力舱')
    await wrapper.find('.el-table__expand-icon').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('台词 / 对白')
    expect(wrapper.text()).toContain('动力系统恢复了吗？')
    expect(wrapper.text()).toContain('设备低频轰鸣声')
    expect(wrapper.text()).toContain('冷蓝色调')
    expect(wrapper.text()).toContain('保持画面压迫感')
    expect(wrapper.find('.shot-table-wrap').text()).toContain('杨景锋')
    const tableColumns = wrapper.findAllComponents(ElTableColumn)
    const rightFixedColumns = tableColumns.filter(column => column.props('fixed') === 'right')
    expect(rightFixedColumns.map(column => column.props('columnKey'))).toEqual(['addColumn'])
    expect(tableColumns.slice(-3).map(column => column.props('columnKey'))).toEqual(['assignee', 'status', 'addColumn'])
    expect(wrapper.text()).toContain('导入 Excel')
    expect(wrapper.text()).toContain('新建镜头')
    expect(wrapper.find('.shot-table-wrap').text()).not.toContain('场景 / 角色')
    expect(Number(rightFixedColumns[0].props('width'))).toBe(104)
    expect(findTag(wrapper, '制作中').props()).toMatchObject({ type: 'primary', effect: 'light', round: true })
    expect(findTag(wrapper, '制作中').classes()).toContain('shot-status-tag--in_progress')
    expect(wrapper.find('.shot-table-wrap').text()).not.toContain('目录已就绪')
    expect(wrapper.find('.shot-chip').exists()).toBe(false)
    const viewLabels = wrapper.find('.shot-list-toolbar__views').findAllComponents(ElRadioButton).map(button => buttonLabel(button))
    expect(viewLabels).toEqual(['表格', '故事板', '人员任务', '制作排期'])
    wrapper.find('.shot-list-toolbar__views').findComponent(ElRadioGroup).vm.$emit('update:modelValue', 'swimlane')
    await flushPromises()
    expect(wrapper.get('[data-testid="schedule-board-entry"]').attributes()).toMatchObject({
      'data-target-kind': 'shot',
      'data-mode': 'swimlane'
    })
    expect(wrapper.find('.shot-pagination').exists()).toBe(false)
    expect(wrapper.find('.shot-list-toolbar__summary').text()).toBe('任务排期')
    expect(wrapper.findComponent({ name: 'ScheduleBoard' }).props('initialFilters')).toMatchObject({
      keyword: '', assigneeUserIds: [], episodeIds: [], sceneIds: [], taskStatuses: []
    })

    const viewSwitch = wrapper.findComponent(ElRadioGroup)
    expect(wrapper.find('.shot-card').exists()).toBe(false)
    viewSwitch.vm.$emit('update:modelValue', 'storyboard')
    await flushPromises()
    expect(wrapper.find('.story-frame').exists()).toBe(true)
    expect(wrapper.find('.story-frame h3').text()).toBe('EP001 / 001 / 0001')
    expect(wrapper.find('.story-frame__summary').text()).toContain('3.5 秒')
    expect(wrapper.find('.story-frame__index').exists()).toBe(false)
    expect(wrapper.find('.story-frame__actions').text()).toContain('制作履历')
    wrapper.unmount()
  })

  it('项目存储状态使用统一映射并覆盖迁移中标签', async () => {
    getProjectDetail.mockResolvedValue({ data: {
      ...projectRow,
      projectTypeName: 'AI 影视短片',
      aspectRatio: '16:9',
      projectStatus: 'active',
      storageStatus: 'migrating',
      myProjectRole: 'director'
    } })

    const { wrapper } = await mountView()
    expect(findTag(wrapper, '存储迁移中').props()).toMatchObject({
      type: 'warning',
      size: 'small',
      effect: 'plain',
      round: true
    })
    wrapper.unmount()
  })

  it('本期隐藏排序入口和引导，场次连续显示且无分页控件', async () => {
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:edit', 'shotgrid:member:list'])
    const selects = wrapper.find('.shot-filters').findAllComponents(ElSelect)
    await setElSelectValue(selects[0], '21')
    await flushPromises()
    await setElSelectValue(selects[1], '31')
    await flushPromises()
    expect(wrapper.text()).not.toContain('排序模式')
    expect(wrapper.text()).not.toContain('后可排序')
    expect(wrapper.findComponent(ElPagination).exists()).toBe(false)
    expect(sortableCreate).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('单场无附加筛选时通过表格拖拽调用专用场内重排接口', async () => {
    shotFeatures.manualSortEnabled = true
    const mutableShot = {
      ...shotRow,
      status: 'unassigned',
      assignee: null,
      storageDirName: null,
      directoryStatus: 'not_created',
      latestVersion: null
    }
    const secondShot = { ...mutableShot, shotId: 42, shotNo: 2, shotCode: '0002', sequencePosition: 2 }
    getShotPage.mockResolvedValue({ rows: [mutableShot, secondShot], total: 2, hasNext: false })
    const { wrapper } = await mountView([
      'shotgrid:shot:list',
      'shotgrid:shot:edit',
      'shotgrid:member:list'
    ])
    const filterSelects = wrapper.find('.shot-filters').findAllComponents(ElSelect)

    await setElSelectValue(filterSelects[0], '21')
    await flushPromises()
    expect(wrapper.text()).toContain('请选择具体场次后可排序')
    expect(sortableCreate).not.toHaveBeenCalled()

    await setElSelectValue(filterSelects[1], '31')
    await flushPromises()
    expect(wrapper.findComponent(ElPagination).exists()).toBe(false)
    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '排序模式').trigger('click')
    await flushPromises()
    await flushPromises()
    await flushPromises()

    expect(sortableCreate).toHaveBeenCalled()
    const options = sortableCreate.mock.calls.at(-1)[1]
    expect(options).toMatchObject({
      forceFallback: true,
      fallbackOnBody: true,
      fallbackTolerance: 3
    })
    await options.onEnd({ oldIndex: 0, newIndex: 1 })

    expect(reorderShot).toHaveBeenCalledWith(8, 41, {
      lockVersion: 0,
      sequencePosition: 2
    })
    wrapper.unmount()
  })

  it('历史镜头号不连续时失败关闭排序入口', async () => {
    shotFeatures.manualSortEnabled = true
    getShotPage.mockResolvedValue({
      rows: [
        { ...shotRow, status: 'unassigned', shotNo: 2, shotCode: '0002', sequencePosition: 2 },
        { ...shotRow, shotId: 42, status: 'unassigned', shotNo: 4, shotCode: '0004', sequencePosition: 4 }
      ],
      total: 2,
      hasNext: false
    })
    const { wrapper } = await mountView([
      'shotgrid:shot:list',
      'shotgrid:shot:edit',
      'shotgrid:member:list'
    ])
    const filterSelects = wrapper.find('.shot-filters').findAllComponents(ElSelect)

    await setElSelectValue(filterSelects[0], '21')
    await flushPromises()
    await setElSelectValue(filterSelects[1], '31')
    await flushPromises()
    expect(wrapper.findComponent(ElPagination).exists()).toBe(false)
    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '排序模式').trigger('click')
    await flushPromises()
    await flushPromises()
    await flushPromises()

    expect(wrapper.text()).toContain('当前场次镜头号不连续，请先完成历史数据治理后再排序')
    expect(wrapper.find('.shot-drag-handle').exists()).toBe(false)
    expect(sortableCreate).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('移动区间存在冻结目录时不提交重排', async () => {
    shotFeatures.manualSortEnabled = true
    const firstShot = {
      ...shotRow,
      status: 'unassigned',
      assignee: null,
      storageDirName: null,
      directoryStatus: 'not_created',
      latestVersion: null
    }
    const frozenShot = {
      ...firstShot,
      shotId: 42,
      shotNo: 2,
      shotCode: '0002',
      sequencePosition: 2,
      storageDirName: '001_0002',
      directoryStatus: 'ready'
    }
    const thirdShot = { ...firstShot, shotId: 43, shotNo: 3, shotCode: '0003', sequencePosition: 3 }
    getShotPage.mockResolvedValue({ rows: [firstShot, frozenShot, thirdShot], total: 3, hasNext: false })
    const { wrapper } = await mountView([
      'shotgrid:shot:list',
      'shotgrid:shot:edit',
      'shotgrid:member:list'
    ])
    const filterSelects = wrapper.find('.shot-filters').findAllComponents(ElSelect)

    await setElSelectValue(filterSelects[0], '21')
    await flushPromises()
    await setElSelectValue(filterSelects[1], '31')
    await flushPromises()
    expect(wrapper.findComponent(ElPagination).exists()).toBe(false)
    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '排序模式').trigger('click')
    await flushPromises()
    await flushPromises()
    await flushPromises()

    const options = sortableCreate.mock.calls.at(-1)[1]
    await options.onEnd({ oldIndex: 0, newIndex: 2 })

    expect(reorderShot).not.toHaveBeenCalled()
    expect(document.body.textContent).toContain('0002：该镜头目录已冻结，不能调整顺序')
    expect(wrapper.findAll('button[aria-label^="编辑镜头号"]').map(row => row.element.parentElement.textContent.trim())).toEqual([
      expect.stringContaining('0001'),
      expect.stringContaining('0002'),
      expect.stringContaining('0003')
    ])
    wrapper.unmount()
  })

  // 保留 25 行真实表格与跨页拖拽断言，给多次整表渲染留出独立预算。
  it('具体场次超过一页时先加载整场，再按整场位置拖拽', async () => {
    shotFeatures.manualSortEnabled = true
    const sceneShots = Array.from({ length: 25 }, (_value, index) => ({
      ...shotRow,
      shotId: 100 + index,
      shotNo: index + 1,
      shotCode: String(index + 1).padStart(4, '0'),
      sequencePosition: index + 1,
      sortOrder: (index + 1) * 10,
      storageDirName: null,
      directoryStatus: 'not_created',
      status: 'unassigned',
      assignee: null,
      lockVersion: index
    }))
    getShotPage.mockImplementation((_projectId, params) => {
      if (!params.sceneId) return Promise.resolve({ rows: [shotRow], total: 1, hasNext: false })
      if (params.pageSize === 100) return Promise.resolve({ rows: sceneShots, total: 25, hasNext: false })
      return Promise.resolve({ rows: sceneShots.slice(0, 20), total: 25, hasNext: true })
    })
    const { wrapper } = await mountView([
      'shotgrid:shot:list',
      'shotgrid:shot:edit',
      'shotgrid:member:list'
    ])
    const filterSelects = wrapper.find('.shot-filters').findAllComponents(ElSelect)

    await setElSelectValue(filterSelects[0], '21')
    await flushPromises()
    await setElSelectValue(filterSelects[1], '31')
    await flushPromises()
    expect(wrapper.findComponent(ElPagination).exists()).toBe(false)
    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '排序模式').trigger('click')
    await flushPromises()
    await flushPromises()
    await flushPromises()

    expect(wrapper.findAll('button[aria-label^="编辑镜头号"]')).toHaveLength(25)
    expect(wrapper.findComponent(ElPagination).exists()).toBe(false)
    expect(sortableCreate).toHaveBeenCalled()
    const options = sortableCreate.mock.calls.at(-1)[1]
    await options.onEnd({ oldIndex: 0, newIndex: 24 })

    expect(reorderShot).toHaveBeenCalledWith(8, 100, {
      lockVersion: 0,
      sequencePosition: 25
    })
    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '退出排序').trigger('click')
    await flushPromises()
    expect(wrapper.findComponent(ElPagination).exists()).toBe(false)
    expect(wrapper.findAll('button[aria-label^="编辑镜头号"]')).toHaveLength(25)
    wrapper.unmount()
  }, 30_000)

  it('具体场次只保留拖拽排序，不再暴露独立重编号动作', async () => {
    shotFeatures.manualSortEnabled = true
    const { wrapper } = await mountView([
      'shotgrid:shot:list',
      'shotgrid:shot:edit',
      'shotgrid:member:list'
    ])
    const filterSelects = wrapper.find('.shot-filters').findAllComponents(ElSelect)

    await setElSelectValue(filterSelects[0], '21')
    await flushPromises()
    expect(wrapper.findAllComponents(ElButton).some(button => buttonLabel(button) === '按当前顺序重新编号')).toBe(false)

    await setElSelectValue(filterSelects[1], '31')
    await flushPromises()
    expect(wrapper.findComponent(ElPagination).exists()).toBe(false)
    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '排序模式').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(wrapper.findAllComponents(ElButton).some(button => buttonLabel(button) === '按当前顺序重新编号')).toBe(false)
    expect(wrapper.text()).toContain('当前场次无需排序')
    wrapper.unmount()
  })

  it('新建集支持补空号、顺延、预告片及目录预览，拦截已有集号', async () => {
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:episode:add', 'shotgrid:member:list'])
    const rows = [1, 3].map(episodeNo => ({ episodeNo, episodeId: 20 + episodeNo, episodeCode: `EP00${episodeNo}`, sortOrder: episodeNo * 10 }))
    getEpisodePage.mockResolvedValue({ rows, total: 2, hasNext: false })
    await wrapper.findAllComponents(ElButton).find(item => buttonLabel(item) === '新建集').trigger('click')
    await flushPromises()
    const dialog = wrapper.getComponent(EpisodeSceneCreateDialog)
    const form = dialog.getComponent(ElForm)
    const preview = () => form.get('.scene-preview').text()
    const button = label => dialog.findAllComponents(ElButton).find(item => buttonLabel(item) === label)
    expect(form.findAll('textarea')).toHaveLength(0)
    expect(preview()).toContain('第 2 集')
    expect(preview()).toContain('EP002')
    await button('新增第 4 集').trigger('click')
    expect(preview()).toContain('第 4 集')
    await button('预告片（0）').trigger('click')
    expect(preview()).toContain('预告片')
    expect(preview()).toContain('EP000')
    await dialog.getComponent({ name: 'ElInputNumber' }).setValue(1)
    await flushPromises()
    expect(button('新建集').props('disabled')).toBe(true)
    expect(preview()).toContain('已有第 1 集')
    await button('第 2 集').trigger('click')
    await form.get('.hierarchy-form__grid .el-form-item:last-child input').setValue('初次相遇')
    expect(preview()).toContain('初次相遇')
    await button('添加说明和备注（选填）').trigger('click')
    await form.get('textarea').setValue('开场')
    await button('收起说明和备注').trigger('click')
    await button('新建集').trigger('click')
    await flushPromises()
    expect(createEpisode).toHaveBeenCalledWith(8, expect.objectContaining({ episodeNo: 2, episodeName: '初次相遇', sortOrder: 20, description: '开场' }))
    wrapper.unmount()
  })

  it.each([0, 2])('项目管理人可新建集号 %s 和当前集下一场', async (episodeNo) => {
    const permissions = [
      'shotgrid:shot:list',
      'shotgrid:episode:add',
      'shotgrid:scene:add',
      'shotgrid:member:list'
    ]
    const { wrapper } = await mountView(permissions)

    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '新建集').trigger('click')
    await flushPromises()
    let hierarchyDialog = wrapper.findComponent(EpisodeSceneCreateDialog)
    expect(hierarchyDialog.props('mode')).toBe('episode')
    expect(hierarchyDialog.findComponent(ElForm).props('model').number).toBe(2)
    await hierarchyDialog.findComponent({ name: 'ElInputNumber' }).setValue(episodeNo)
    await hierarchyDialog.findAllComponents(ElButton).find(button => buttonLabel(button) === '新建集').trigger('click')
    await flushPromises()
    expect(createEpisode).toHaveBeenCalledWith(8, expect.objectContaining({ episodeNo, sortOrder: 20 }))

    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '新建场次').trigger('click')
    await flushPromises()
    hierarchyDialog = wrapper.findComponent(EpisodeSceneCreateDialog)
    expect(hierarchyDialog.props('mode')).toBe('scene')
    expect(hierarchyDialog.findComponent(ElForm).props('model')).toMatchObject({ episodeId: '21', number: 2 })
    await hierarchyDialog.findAllComponents(ElButton).find(button => buttonLabel(button) === '新建场次').trigger('click')
    await flushPromises()
    expect(createScene).toHaveBeenCalledWith(8, 21, expect.objectContaining({ sceneNo: 2, sortOrder: 20 }))
    wrapper.unmount()
  })

  it('表格只限制最大高度，不撑高少量镜头，并使用可拖动的固定列宽', async () => {
    const { wrapper } = await mountView()
    const originalHeight = window.innerHeight
    try {
      const table = wrapper.findComponent(ElTable)
      vi.spyOn(table.element, 'getBoundingClientRect').mockReturnValue({ top: 240, height: 320 })
      window.innerHeight = 900
      window.dispatchEvent(new Event('resize'))
      await vi.waitFor(() => expect(table.props('maxHeight')).toBe(900 - 240 - window.scrollY - 18))
      window.innerHeight = 700
      window.dispatchEvent(new Event('resize'))
      await vi.waitFor(() => expect(table.props('maxHeight')).toBe(700 - 240 - window.scrollY - 18))
      expect(table.props('height')).toBeUndefined()
      expect(table.props('fit')).toBe(false)
      expect(table.props('border')).toBe(true)
      const content = wrapper.findAllComponents(ElTableColumn).find(column => column.props('columnKey') === 'description')
      expect(content.props('width')).toBe(300)
      table.vm.$emit('header-dragend', 360, 300, { columnKey: 'description' })
      await flushPromises()
      expect(content.props('width')).toBe(360)
    } finally {
      wrapper.unmount()
      window.innerHeight = originalHeight
    }
  })

  it('镜头号区间查询校验上下限，连续加载保留筛选并可重置', async () => {
    const { wrapper } = await mountView()
    const filter = wrapper.find('.shot-filters')
    const field = prop => filter.findAllComponents(ElFormItem).find(item => item.props('prop') === prop).findComponent(ElInput)
    const button = text => filter.findAllComponents(ElButton).find(item => buttonLabel(item) === text)
    expect(field('shotNoStart').props('disabled')).toBe(true)
    expect(field('shotNoEnd').props('disabled')).toBe(true)
    await setElSelectValue(filter.findAllComponents(ElSelect)[0], '21')
    await flushPromises()
    await setElSelectValue(filter.findAllComponents(ElSelect)[1], '31')
    await flushPromises()
    expect(field('shotNoStart').props('disabled')).toBe(false)
    expect(field('shotNoEnd').props('disabled')).toBe(false)
    getShotPage.mockClear()
    field('shotNoStart').vm.$emit('update:modelValue', '0050')
    field('shotNoEnd').vm.$emit('update:modelValue', '0010')
    await button('查询').trigger('click')
    await flushPromises()
    expect(getShotPage).not.toHaveBeenCalled()
    await vi.waitFor(() => expect(filter.text()).toContain('起始镜头号不能大于结束镜头号'))
    field('shotNoStart').vm.$emit('update:modelValue', '0010')
    field('shotNoEnd').vm.$emit('update:modelValue', '0050')
    getShotPage.mockResolvedValue({ rows: [shotRow], total: 25, hasNext: true })
    await button('查询').trigger('click')
    await flushPromises()
    expect(getShotPage).toHaveBeenCalledTimes(1)
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({
      shotNoStart: 10, shotNoEnd: 50, sceneId: '31', pageNum: 1, pageSize: 100
    }), expect.anything())
    const pagination = wrapper.findComponent(ElPagination)
    expect(pagination.exists()).toBe(false)
    getShotPage.mockResolvedValueOnce({ rows: [{ ...shotRow, shotId: 42 }], total: 2, hasNext: false })
    await wrapper.find('.shot-load-more').findComponent(ElButton).trigger('click')
    await flushPromises()
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ shotNoStart: 10, shotNoEnd: 50, pageNum: 2 }), expect.anything())
    field('shotNoStart').vm.$emit('update:modelValue', '')
    await button('查询').trigger('click')
    await flushPromises()
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ shotNoStart: undefined, shotNoEnd: 50 }), expect.anything())
    await setElSelectValue(filter.findAllComponents(ElSelect)[1], '')
    await flushPromises()
    expect(field('shotNoEnd').props('modelValue')).toBe('')
    expect(field('shotNoEnd').props('disabled')).toBe(true)
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ sceneId: undefined, shotNoStart: undefined, shotNoEnd: undefined }), expect.anything())
    await button('重置').trigger('click')
    await flushPromises()
    expect(field('shotNoStart').props('modelValue')).toBe('')
    expect(field('shotNoEnd').props('modelValue')).toBe('')
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ shotNoStart: undefined, shotNoEnd: undefined, pageNum: 1 }), expect.anything())
    wrapper.unmount()
  })

  it('从具体场次打开新建镜头时继承当前集场并等待手填编号', async () => {
    const { wrapper } = await mountView([
      'shotgrid:shot:list',
      'shotgrid:shot:add',
      'shotgrid:member:list'
    ])
    const filterSelects = wrapper.find('.shot-filters').findAllComponents(ElSelect)

    await setElSelectValue(filterSelects[0], '21')
    await flushPromises()
    await setElSelectValue(filterSelects[1], '31')
    await flushPromises()
    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '新建镜头').trigger('click')
    await flushPromises()
    await flushPromises()

    const dialog = wrapper.findComponent(ShotFormDialog)
    expect(getScenePage).toHaveBeenLastCalledWith(8, 21, expect.objectContaining({
      orderByColumn: 'sceneNo', isAsc: 'ascending'
    }), expect.anything())
    expect(dialog.props()).toMatchObject({
      initialEpisodeId: '21',
      initialSceneId: '31'
    })
    expect(dialog.findComponent(ElForm).props('model')).toMatchObject({
      episodeId: '21',
      sceneId: '31',
      shotNo: ''
    })
    wrapper.unmount()
  })

  it('新建场次优先补 002，可切换顺延 008，拒绝重复并保持相邻排序', async () => {
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:scene:add', 'shotgrid:member:list'])
    const rows = [0, 1, 3, 4, 5, 6, 7].map(sceneNo => ({ sceneId: 30 + sceneNo, sceneNo, sortOrder: (sceneNo + 1) * 10 }))
    getScenePage.mockResolvedValue({ rows, total: rows.length, hasNext: false })
    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '新建场次').trigger('click')
    await flushPromises()
    const dialog = wrapper.getComponent(EpisodeSceneCreateDialog)
    const button = label => dialog.findAllComponents(ElButton).find(item => buttonLabel(item) === label)
    const input = dialog.getComponent({ name: 'ElInputNumber' })
    expect(input.props('modelValue')).toBe(2)
    const sceneForm = dialog.getComponent(ElForm)
    const preview = () => sceneForm.get('.scene-preview').text()
    expect(preview()).toContain('第一集')
    expect(preview()).toContain('场 2 · 未命名')
    await sceneForm.get('.hierarchy-form__grid .el-form-item:last-child input').setValue('控制室')
    expect(preview()).toContain('场 2 · 控制室')
    await button('添加说明和备注（选填）').trigger('click')
    expect(sceneForm.findAll('textarea')).toHaveLength(2)
    await button('新增场 8').trigger('click')
    expect(input.props('modelValue')).toBe(8)
    expect(preview()).toContain('场 8 · 控制室')
    await input.setValue(3)
    await flushPromises()
    expect(button('新建场次').props('disabled')).toBe(true)
    expect(createScene).not.toHaveBeenCalled()
    await button('场 2').trigger('click')
    await flushPromises()
    await button('新建场次').trigger('click')
    await flushPromises()
    expect(createScene).toHaveBeenCalledWith(8, 21, expect.objectContaining({ sceneNo: 2, sceneName: '控制室', sortOrder: 30 }))
    wrapper.unmount()
  })

  it('新建场次允许创建 000 序场并自动使用规范名称', async () => {
    const { wrapper } = await mountView([
      'shotgrid:shot:list',
      'shotgrid:scene:add',
      'shotgrid:member:list'
    ])

    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '新建场次').trigger('click')
    await flushPromises()
    const hierarchyDialog = wrapper.findComponent(EpisodeSceneCreateDialog)
    const form = hierarchyDialog.findComponent(ElForm)
    form.props('model').number = 0
    await flushPromises()

    expect(form.props('model').name).toBe('序')
    await hierarchyDialog.findAllComponents(ElButton).find(button => buttonLabel(button) === '新建场次').trigger('click')
    await flushPromises()

    expect(createScene).toHaveBeenCalledWith(8, 21, expect.objectContaining({
      sceneNo: 0,
      sceneName: '序'
    }))
    wrapper.unmount()
  })

  it('镜头下拉筛选 change 后立即查询，并在切换集时清空旧场次', async () => {
    const { wrapper } = await mountView()
    wrapper.findComponent(ElRadioGroup).vm.$emit('update:modelValue', 'storyboard')
    await flushPromises()
    const filterForm = wrapper.findAllComponents(ElForm).find(form => form.classes().includes('shot-filters'))
    const filterSelects = filterForm.findAllComponents({ name: 'ElSelect' })
    getShotPage.mockClear()
    getScenePage.mockClear()

    await setElSelectValue(filterSelects[0], '21')
    await flushPromises()
    expect(getScenePage).toHaveBeenLastCalledWith(8, 21, expect.anything(), expect.anything())
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ episodeId: '21', sceneId: undefined, pageNum: 1 }), expect.anything())

    await setElSelectValue(filterSelects[1], '31')
    await flushPromises()
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ episodeId: '21', sceneId: '31', pageNum: 1 }), expect.anything())

    await setElSelectValue(filterSelects[2], 'in_progress')
    await flushPromises()
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ shotStatus: 'in_progress', pageNum: 1 }), expect.anything())

    await setElSelectValue(filterSelects[3], '7')
    await flushPromises()
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ assigneeUserId: '7', pageNum: 1 }), expect.anything())

    await setElSelectValue(filterSelects[0], '')
    await flushPromises()
    expect(filterForm.props('model')).toMatchObject({ episodeId: '', sceneId: '' })
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({ episodeId: undefined, sceneId: undefined, pageNum: 1 }), expect.anything())
    wrapper.unmount()
  })

  it('通过 Element Plus Form 重置全部筛选并重新查询第一页', async () => {
    const { wrapper } = await mountView()
    wrapper.findComponent(ElRadioGroup).vm.$emit('update:modelValue', 'storyboard')
    await flushPromises()
    const filterForm = wrapper.findAllComponents(ElForm).find(form => form.classes().includes('shot-filters'))
    await filterForm.find('input[aria-label="搜索镜头"]').setValue('动力舱')
    const filterSelects = filterForm.findAllComponents({ name: 'ElSelect' })
    await setElSelectValue(filterSelects[0], '21')
    await setElSelectValue(filterSelects[2], 'in_progress')
    await setElSelectValue(filterSelects[3], '7')
    await flushPromises()
    getShotPage.mockClear()

    await filterForm.findAllComponents(ElButton).find(button => buttonLabel(button) === '重置').trigger('click')
    await flushPromises()

    expect(filterForm.props('model')).toMatchObject({ keyword: '', episodeId: '', sceneId: '', shotStatus: '', assigneeUserId: '', pageNum: 1 })
    expect(getShotPage).toHaveBeenLastCalledWith(8, expect.objectContaining({
      keyword: undefined,
      episodeId: undefined,
      sceneId: undefined,
      shotStatus: undefined,
      assigneeUserId: undefined,
      pageNum: 1
    }), expect.anything())
    wrapper.unmount()
  })

  it('点击制作履历在当前列表右侧打开可销毁的镜头详情抽屉', async () => {
    const { wrapper, router } = await mountView(['shotgrid:shot:list'])

    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '制作履历').trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.path).toBe('/shots')
    expect(document.body.textContent).toContain('制作履历 · 0001')
    expect(document.body.textContent).toContain('制作信息')
    const productionSection = document.body.querySelector('.shot-overview .shot-overview__production')
    expect(productionSection).not.toBeNull()
    expect(productionSection.textContent).toContain('制作内容')
    expect(productionSection.textContent).toContain('镜头缓慢推进动力舱')
    expect(document.body.querySelector('.shot-hero__main').textContent).not.toContain('镜头缓慢推进动力舱')
    expect(document.body.querySelector('.detail-grid .shot-overview__production')).toBeNull()
    expect(getShotDetail).toHaveBeenCalledWith(8, 41, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    wrapper.unmount()
  })

  it('勾选制作中和已完成镜头可批量强删', async () => {
    const rows = ['in_progress', 'completed'].map((status, i) => ({ ...shotRow, shotId: 41 + i, status, allowedActions: ['shot.forceDelete'] }))
    getShotPage.mockResolvedValue({ rows, total: 2, hasNext: false })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:forceDelete'])
    const click = label => wrapper.find('.shot-batch-toolbar').findAllComponents(ElButton).find(item => item.text() === label).trigger('click')
    await click('全选当前结果')
    await flushPromises()
    await click('强制删除镜头（2）')
    await flushPromises()
    expect(document.body.textContent).toContain('将永久删除 2 个镜头')
    wrapper.unmount()
  })

  it('不勾选镜头即可从更多菜单打开强制删除确认', async () => {
    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, status: 'in_progress', allowedActions: ['shot.forceDelete'] }], total: 1, hasNext: false })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:shot:archive', 'shotgrid:shot:forceDelete'])
    expect(selectedTableShots(wrapper)).toEqual([])
    const buttons = wrapper.findAllComponents(ElButton)
    const labels = buttons.map(buttonLabel)
    expect(labels).toEqual(expect.arrayContaining(['删除', '强制删除镜头']))
    await buttons.find(button => buttonLabel(button) === '强制删除镜头').trigger('click')
    await flushPromises()
    const dialog = wrapper.findAllComponents(ElDialog).find(item => item.props('title') === '强制删除镜头')
    expect(dialog.props('modelValue')).toBe(true)
    expect(document.body.textContent).toContain('删除原因')
    expect(document.body.textContent).toContain('确认强制删除')
    expect(selectedTableShots(wrapper)).toEqual([])
    wrapper.unmount()
  })

  it('未开始镜头可勾选、编辑和批量删除，已开始镜头禁止编辑和删除', async () => {
    const notStartedShot = { ...shotRow, status: 'not_started' }
    getShotPage.mockResolvedValue({ rows: [notStartedShot], total: 1, hasNext: false })
    getShotDetail.mockResolvedValue({ data: shotDetail(8, 41, '0001', '镜头缓慢推进动力舱') })
    const confirmSpy = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm')
    const { wrapper } = await mountView([
      'shotgrid:shot:list',
      'shotgrid:shot:edit',
      'shotgrid:shot:archive'
    ])

    const checkbox = shotRowCheckboxes(wrapper)[0]
    expect(checkbox.element.disabled).toBe(false)
    expect(wrapper.find('[aria-label="编辑制作内容 0001"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.findAllComponents(ElButton).map(buttonLabel)).toContain('删除')
    expect(wrapper.find('.shot-row-actions .el-dropdown').exists()).toBe(false)
    await checkbox.setValue(true)
    await flushPromises()
    let resolveDelete
    batchDeleteShots.mockImplementationOnce(() => new Promise(resolve => { resolveDelete = resolve }))
    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('批量删除')).trigger('click')
    await flushPromises()
    expect(batchDeleteShots).toHaveBeenCalledWith(8, [{ shotId: 41, lockVersion: 0 }])
    expect(shotRowCheckboxes(wrapper)[0].element.disabled).toBe(true)
    await setShotHeaderSelection(wrapper, false)
    expect(selectedTableShots(wrapper).map(row => row.shotId)).toEqual([41])
    expect(batchDeleteShots).toHaveBeenCalledTimes(1)
    resolveDelete({ data: { deletedShotIds: [41], deletedCount: 1 } })
    await flushPromises()
    expect(selectedTableShots(wrapper)).toEqual([])

    getShotPage.mockResolvedValue({ rows: [{ ...shotRow, status: 'in_progress' }], total: 1, hasNext: false })
    await wrapper.find('button[aria-label="刷新镜头"]').trigger('click')
    await flushPromises()
    expect(shotRowCheckboxes(wrapper)[0].element.disabled).toBe(true)
    expect(wrapper.find('[aria-label="编辑制作内容 0001"]').attributes('disabled')).toBeDefined()
    confirmSpy.mockRestore()
    wrapper.unmount()
  })

  it('可将当前页选中的镜头批量分配给项目制作人', async () => {
    getShotPage.mockResolvedValue({ rows: [assignableShotRow], total: 1 })
    const confirmSpy = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm')
    const { wrapper } = await mountView([
      'shotgrid:shot:list',
      'shotgrid:task:assign'
    ])

    await shotRowCheckboxes(wrapper)[0].setValue(true)
    await flushPromises()
    const batchAssignButton = wrapper.findAllComponents(ElButton).find(button => button.text().includes('批量分配制作人'))
    expect(batchAssignButton.element.disabled).toBe(false)
    expect(wrapper.find('[aria-label="批量分配制作人"]').exists()).toBe(false)
    await batchAssignButton.trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('拟分配制作人')
    const batchAssignForm = wrapper.findAllComponents(ElForm).find(form => form.attributes('aria-label') === '镜头批量分配表单')
    expect(batchAssignForm.props('rules')).toHaveProperty('assigneeUserIds')
    const confirmButton = [...document.body.querySelectorAll('button')]
      .find(button => button.textContent.includes('确认重新分配'))
    confirmButton.click()
    await flushPromises()
    expect(batchAssignShotTasks).not.toHaveBeenCalled()

    await setElSelectValue(batchAssignForm.findComponent(ElSelect), ['7'])
    await batchAssignForm.findAllComponents(ElButton).find(button => button.text() === '应用到勾选项').trigger('click')
    await flushPromises()
    let resolveAssignment
    batchAssignShotTasks.mockImplementationOnce(() => new Promise(resolve => { resolveAssignment = resolve }))
    confirmButton.click()
    await flushPromises()

    expect(batchAssignShotTasks).toHaveBeenCalledWith(8, [7], [
      { shotId: 41, taskLockVersion: 4 }
    ])
    expect(shotRowCheckboxes(wrapper)[0].element.disabled).toBe(true)
    await setShotHeaderSelection(wrapper, false)
    expect(selectedTableShots(wrapper).map(row => row.shotId)).toEqual([41])
    expect(batchAssignShotTasks).toHaveBeenCalledTimes(1)
    resolveAssignment({ data: { assignedShotIds: [41], assignedCount: 1 } })
    await flushPromises()
    expect(selectedTableShots(wrapper)).toEqual([])
    confirmSpy.mockRestore()
    wrapper.unmount()
  })

  it.each([false, true])('批量分配逐行指定多人，分组失败=%s 时停止并保留结果', async failSecond => {
    const rows = [41, 42, 43].map(shotId => ({ ...assignableShotRow, shotId, shotCode: String(shotId) }))
    getShotPage.mockResolvedValue({ rows, total: 3 })
    listShotAssignees.mockResolvedValue({ rows: [7, 8, 9].map(userId => ({ userId, userName: `制作人${userId}`, projectRole: 'creator' })), total: 3, hasNext: false })
    const { wrapper } = await mountView(['shotgrid:shot:list', 'shotgrid:task:assign'])
    try {
      await setShotHeaderSelection(wrapper, true)
      await flushPromises()
      await wrapper.findAllComponents(ElButton).find(button => button.text().includes('批量分配制作人')).trigger('click')
      await flushPromises()
      const form = wrapper.findAllComponents(ElForm).find(item => item.attributes('aria-label') === '镜头批量分配表单')
      const selects = form.findAllComponents(ElSelect)
      for (let i = 0; i < 3; i++) await setElSelectValue(selects[i + 1], [String(i + 7)])
      expect(form.text()).toContain('制作人7 1 项')
      expect(batchAssignShotTasks).not.toHaveBeenCalled()
      batchAssignShotTasks.mockImplementation((_project, userId) => userId[0] === 8 && failSecond ? Promise.reject({ httpStatus: 409, message: '版本冲突' }) : Promise.resolve({ data: {} }))
      const confirm = [...document.body.querySelectorAll('button')].find(button => button.textContent.includes('确认重新分配'))
      confirm.click()
      await flushPromises()
      expect(batchAssignShotTasks).toHaveBeenNthCalledWith(1, 8, [7], [{ shotId: 41, taskLockVersion: 4 }])
      expect(batchAssignShotTasks).toHaveBeenNthCalledWith(2, 8, [8], [{ shotId: 42, taskLockVersion: 4 }])
      expect(batchAssignShotTasks).toHaveBeenCalledTimes(failSecond ? 2 : 3)
      if (failSecond) {
        expect(document.body.textContent).toContain('已分配')
        expect(document.body.textContent).toContain('未分配，请刷新核对')
        expect(document.body.textContent).toContain('未提交')
        expect(confirm.disabled).toBe(true)
        const close = wrapper.findAllComponents(ElButton).find(button => button.text() === '关闭并刷新')
        await close.trigger('click'); await flushPromises()
        expect(selectedTableShots(wrapper).map(row => row.shotId)).toEqual([42, 43])
      }
    } finally { wrapper.unmount() }
  })

  it('服务端 403 不会伪装成空镜头列表', async () => {
    getShotPage.mockRejectedValue({ httpStatus: 403, message: '不是项目成员' })
    const { wrapper } = await mountView(['shotgrid:shot:list'])
    expect(wrapper.text()).toContain('没有镜头访问权限')
    expect(wrapper.text()).toContain('不是项目成员')
    expect(wrapper.text()).not.toContain('当前筛选没有镜头')
    wrapper.unmount()
  })

  it('项目切换会中止并丢弃旧项目导入后的集选项刷新结果', async () => {
    getProjectPage.mockResolvedValue({ rows: [projectRow, { projectId: 9, projectCode: 'NEW', projectName: '新项目' }], total: 2, hasNext: false })
    getProjectDetail.mockImplementation(projectId => Promise.resolve({ data: {
      projectId,
      projectCode: projectId === 8 ? 'LCFR' : 'NEW',
      projectName: projectId === 8 ? '罗刹夫人' : '新项目',
      projectTypeName: 'AI 影视短片', aspectRatio: '16:9', projectStatus: 'active', storageStatus: 'ready', myProjectRole: 'director'
    } }))
    let project8EpisodeCalls = 0
    let resolveStaleRefresh
    getEpisodePage.mockImplementation(projectId => {
      if (projectId === 8) {
        project8EpisodeCalls += 1
        if (project8EpisodeCalls === 1) return Promise.resolve({ rows: [{ episodeId: 21, episodeCode: 'EP001' }], total: 1, hasNext: false })
        return new Promise(resolve => { resolveStaleRefresh = resolve })
      }
      return Promise.resolve({ rows: [{ episodeId: 91, episodeCode: 'EP002' }], total: 1, hasNext: false })
    })
    const { wrapper } = await mountView()
    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('导入 Excel')).trigger('click')
    await flushPromises()
    const importDialog = wrapper.findComponent(ShotImportDialog)
    importDialog.vm.$emit('imported', { createdShots: 1 }, {
      projectId: 8,
      operationGeneration: importDialog.props('operationGeneration')
    })
    await flushPromises()

    await switchProjectContext(wrapper, '9')
    await flushPromises()
    resolveStaleRefresh({ rows: [{ episodeId: 999, episodeCode: 'EP999' }], total: 1, hasNext: false })
    await flushPromises()

    const episodeLabels = wrapper.find('.shot-filters').findComponent({ name: 'ElSelect' }).findAllComponents({ name: 'ElOption' }).map(option => option.props('label'))
    expect(episodeLabels).toContain('EP002 ')
    expect(episodeLabels).not.toContain('EP999 ')
    wrapper.unmount()
  })

  it('项目切换会取消尚在路由同步阶段的旧上下文请求', async () => {
    getProjectPage.mockResolvedValue({ rows: [projectRow, { projectId: 9, projectCode: 'NEW', projectName: '新项目' }], total: 2, hasNext: false })
    getProjectDetail.mockImplementation(projectId => Promise.resolve({ data: {
      projectId,
      projectCode: projectId === 8 ? 'LCFR' : 'NEW',
      projectName: projectId === 8 ? '罗刹夫人' : '新项目',
      projectTypeName: 'AI 影视短片', aspectRatio: '16:9', projectStatus: 'active', storageStatus: 'ready', myProjectRole: 'director'
    } }))
    getEpisodePage.mockImplementation(projectId => Promise.resolve({
      rows: [{ episodeId: projectId === 8 ? 21 : 91, episodeCode: projectId === 8 ? 'EP001' : 'EP002' }],
      total: 1,
      hasNext: false
    }))
    let releaseProject8Navigation
    const { wrapper } = await mountView(undefined, router => {
      const originalReplace = router.replace.bind(router)
      vi.spyOn(router, 'replace').mockImplementation(location => {
        if (String(location.query?.projectId) === '8') {
          return new Promise(resolve => { releaseProject8Navigation = resolve })
        }
        return originalReplace(location)
      })
    })

    await switchProjectContext(wrapper, '9')
    await flushPromises()
    releaseProject8Navigation()
    await flushPromises()

    expect(getProjectDetail).not.toHaveBeenCalledWith(8, expect.anything())
    expect(getProjectDetail).toHaveBeenCalledWith(9, expect.anything())
    expect(wrapper.find('.shot-filters').findComponent({ name: 'ElSelect' }).findAllComponents({ name: 'ElOption' }).map(option => option.props('label'))).toContain('EP002 ')
    wrapper.unmount()
  })

  it('项目切换会销毁绑定弹窗，并忽略旧创建与导入完成事件', async () => {
    getProjectPage.mockResolvedValue({ rows: [projectRow, { projectId: 9, projectCode: 'NEW', projectName: '新项目' }], total: 2, hasNext: false })
    getProjectDetail.mockImplementation(projectId => Promise.resolve({ data: {
      projectId,
      projectCode: projectId === 8 ? 'LCFR' : 'NEW',
      projectName: projectId === 8 ? '罗刹夫人' : '新项目',
      projectTypeName: 'AI 影视短片', aspectRatio: '16:9', projectStatus: 'active', storageStatus: 'ready', myProjectRole: 'director'
    } }))
    previewShotImport.mockResolvedValue({ data: {
      batchId: 6,
      importToken: 'old-project-token',
      expiresAt: '2026-08-11T14:00:00',
      summary: { totalRows: 1, validRows: 1, warningRows: 0, errorRows: 0, distinctEpisodes: 1, distinctScenes: 1, distinctShots: 1 },
      workbookWarnings: [],
      rows: [{ sheetName: 'EP001', rowNumber: 2, canImport: true, warnings: [], errors: [], normalized: { sceneCode: '001', shotCode: '0001', durationMs: 3000, description: '旧项目镜头', assetRequirements: [] } }]
    } })
    const { wrapper } = await mountView()

    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('新建镜头')).trigger('click')
    const oldCreateDialog = wrapper.findComponent(ShotFormDialog).vm
    const oldCreateGeneration = oldCreateDialog.$props.operationGeneration
    expect(document.body.querySelector('.shot-form')).not.toBeNull()
    await switchProjectContext(wrapper, '9')
    await flushPromises()
    expect(document.body.querySelector('.shot-form')).toBeNull()
    const callsAfterCreateSwitch = getShotPage.mock.calls.length
    oldCreateDialog.$emit('saved', { projectId: 8, shotId: 42 }, {
      projectId: 8,
      shotId: null,
      operationGeneration: oldCreateGeneration
    })
    await flushPromises()
    expect(getShotPage).toHaveBeenCalledTimes(callsAfterCreateSwitch)

    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('导入 Excel')).trigger('click')
    await flushPromises()
    const oldImportDialog = wrapper.findComponent(ShotImportDialog).vm
    const oldImportGeneration = oldImportDialog.$props.operationGeneration
    const fileInput = document.body.querySelector('.import-flow input[type="file"]')
    const file = new File(['xlsx'], '旧项目镜头.xlsx', { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
    Object.defineProperty(fileInput, 'files', { configurable: true, value: [file] })
    fileInput.dispatchEvent(new Event('change', { bubbles: true }))
    await flushPromises()
    Array.from(document.body.querySelectorAll('.import-flow button'))
      .find(button => button.textContent.includes('预览导入内容'))
      .click()
    await flushPromises()
    expect(previewShotImport).toHaveBeenCalledWith(9, file, expect.anything())
    expect(document.body.textContent).toContain('旧项目镜头')
    expect(document.body.textContent).toContain('确认导入 1 条')

    await switchProjectContext(wrapper, '8')
    await flushPromises()
    expect(document.body.querySelector('.import-flow')).toBeNull()
    expect(document.body.textContent).not.toContain('旧项目镜头')
    expect(document.body.textContent).not.toContain('确认导入 1 条')
    const callsAfterImportSwitch = getShotPage.mock.calls.length
    oldImportDialog.$emit('imported', { createdShots: 1 }, {
      projectId: 9,
      operationGeneration: oldImportGeneration
    })
    await flushPromises()
    expect(getShotPage).toHaveBeenCalledTimes(callsAfterImportSwitch)
    expect(commitShotImport).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('返回同一项目重开弹窗后旧创建与导入事件不能关闭新实例或刷新', async () => {
    getProjectPage.mockResolvedValue({ rows: [projectRow, { projectId: 9, projectCode: 'NEW', projectName: '新项目' }], total: 2, hasNext: false })
    getProjectDetail.mockImplementation(projectId => Promise.resolve({ data: {
      projectId,
      projectCode: projectId === 8 ? 'LCFR' : 'NEW',
      projectName: projectId === 8 ? '罗刹夫人' : '新项目',
      projectTypeName: 'AI 影视短片', aspectRatio: '16:9', projectStatus: 'active', storageStatus: 'ready', myProjectRole: 'director'
    } }))
    const { wrapper } = await mountView()
    const switchProject = async projectId => {
      await switchProjectContext(wrapper, String(projectId))
      await flushPromises()
    }

    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('新建镜头')).trigger('click')
    const oldCreateDialog = wrapper.findComponent(ShotFormDialog)
    const oldCreateGeneration = oldCreateDialog.props('operationGeneration')
    await switchProject(9)
    await switchProject(8)
    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('新建镜头')).trigger('click')
    const newCreateDialog = wrapper.findComponent(ShotFormDialog)
    const newCreateGeneration = newCreateDialog.props('operationGeneration')
    expect(newCreateGeneration).not.toBe(oldCreateGeneration)
    const createRefreshCalls = getShotPage.mock.calls.length
    oldCreateDialog.vm.$emit('saved', { projectId: 8, shotId: 42 }, {
      projectId: 8,
      shotId: null,
      operationGeneration: oldCreateGeneration
    })
    await flushPromises()
    expect(wrapper.findComponent(ShotFormDialog).exists()).toBe(true)
    expect(wrapper.findComponent(ShotFormDialog).props('operationGeneration')).toBe(newCreateGeneration)
    expect(getShotPage).toHaveBeenCalledTimes(createRefreshCalls)
    newCreateDialog.vm.$emit('close')
    await flushPromises()

    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('导入 Excel')).trigger('click')
    const oldImportDialog = wrapper.findComponent(ShotImportDialog)
    const oldImportGeneration = oldImportDialog.props('operationGeneration')
    await switchProject(9)
    await switchProject(8)
    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('导入 Excel')).trigger('click')
    const newImportDialog = wrapper.findComponent(ShotImportDialog)
    const newImportGeneration = newImportDialog.props('operationGeneration')
    expect(newImportGeneration).not.toBe(oldImportGeneration)
    const importRefreshCalls = getShotPage.mock.calls.length
    oldImportDialog.vm.$emit('imported', { createdShots: 1 }, {
      projectId: 8,
      operationGeneration: oldImportGeneration
    })
    await flushPromises()
    expect(wrapper.findComponent(ShotImportDialog).exists()).toBe(true)
    expect(wrapper.findComponent(ShotImportDialog).props('operationGeneration')).toBe(newImportGeneration)
    expect(getShotPage).toHaveBeenCalledTimes(importRefreshCalls)
    wrapper.unmount()
  })
})

describe('镜头 Element Plus 表单契约', () => {
  beforeEach(() => {
    getScenePage.mockResolvedValue({ rows: [{ sceneId: 31, sceneCode: '001', sceneName: '动力舱' }], total: 1, hasNext: false })
    getShotPage.mockReset()
    getShotPage.mockResolvedValue({
      rows: [{ ...shotRow, status: 'unassigned', assignee: null, storageDirName: null, directoryStatus: 'not_created' }],
      total: 1,
      hasNext: false
    })
    createShot.mockReset()
    createShot.mockResolvedValue({ data: { ...shotRow, shotId: 45, shotCode: '0005' } })
    updateShot.mockReset()
    assignShotTask.mockReset()
    assignShotTask.mockResolvedValue({ data: { taskId: 71 } })
  })

  it('新建镜头预览集场位置，提示同场重号并直接展示制作信息', async () => {
    vi.useFakeTimers()
    const wrapper = mount(ShotFormDialog, {
      props: {
        projectId: 8, operationGeneration: 1, initialEpisodeId: 21, initialSceneId: 31,
        episodes: [{ episodeId: 21, episodeNo: 1, episodeCode: 'EP001' }]
      },
      global: { components: formComponents, stubs: { ProjectModal: projectModalStub } }
    })
    try {
      await flushPromises()
      const preview = () => wrapper.get('.shot-location').text()
      const field = prop => wrapper.findAllComponents(ElFormItem).find(item => item.props('prop') === prop).getComponent(ElInput)
      const submit = wrapper.findAllComponents(ElButton).find(item => buttonLabel(item) === '创建镜头')
      expect(preview()).toContain('第 1 集')
      expect(preview()).toContain('场 1 · 动力舱')
      expect(wrapper.find('.shot-details-toggle').exists()).toBe(false)
      for (const key of ['description', 'shotSize', 'dialogue', 'referenceDescription']) {
        expect(field(key).isVisible()).toBe(true)
      }
      await field('description').setValue('镜头向前推进')
      await field('shotNo').setValue('1')
      await vi.advanceTimersByTimeAsync(400)
      await flushPromises()
      expect(getShotPage).toHaveBeenCalledWith(8, expect.objectContaining({ sceneId: 31, shotNoStart: 1, shotNoEnd: 1, pageSize: 1 }), expect.anything())
      expect(preview()).toContain('镜头 0001 已存在')
      expect(submit.props('disabled')).toBe(true)
      expect(createShot).not.toHaveBeenCalled()
      await field('shotNo').setValue('10')
      await flushPromises()
      expect(preview()).toContain('镜头 0010')
      await submit.trigger('click')
      await flushPromises()
      expect(createShot).toHaveBeenCalledWith(8, expect.objectContaining({ shotNo: 10, description: '镜头向前推进' }))
    } finally { wrapper.unmount(); vi.useRealTimers() }
  })

  it('新建镜头由按钮点击触发 Form 校验，失败时拦截请求，通过后提交并可重置', async () => {
    const wrapper = mount(ShotFormDialog, {
      props: {
        projectId: 8,
        operationGeneration: 1,
        episodes: [{ episodeId: 21, episodeCode: 'EP001', episodeName: '第一集' }]
      },
      global: { components: formComponents, stubs: { ProjectModal: projectModalStub } }
    })
    const form = wrapper.findComponent(ElForm)
    const formItems = form.findAllComponents(ElFormItem)
    const formItem = prop => formItems.find(item => item.props('prop') === prop)
    const submitButton = wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '创建镜头')

    expect(form.props('model')).toMatchObject({ episodeId: '', sceneId: '', shotNo: '', durationSeconds: 0 })
    expect(form.props('rules')).toMatchObject({
      episodeId: expect.any(Array),
      sceneId: expect.any(Array),
      shotNo: expect.any(Array),
      durationSeconds: expect.any(Array)
    })
    expect(formItems.every(item => Boolean(item.props('prop')))).toBe(true)
    expect(submitButton.props('nativeType')).toBe('button')

    await submitButton.trigger('click')
    await flushPromises()
    expect(createShot).not.toHaveBeenCalled()

    await setElSelectValue(formItem('episodeId').findComponent(ElSelect), '21')
    await flushPromises()
    formItem('shotNo').findComponent(ElInput).vm.$emit('update:modelValue', '0030')
    formItem('durationSeconds').findComponent(ElInputNumber).vm.$emit('update:modelValue', 1.25)
    formItem('description').findComponent(ElInput).vm.$emit('update:modelValue', '  动力舱推进镜头  ')
    await flushPromises()
    await submitButton.trigger('click')
    await flushPromises()

    expect(createShot).toHaveBeenCalledWith(8, expect.objectContaining({
      sceneId: 31,
      durationMs: 1250,
      description: '动力舱推进镜头',
      shotNo: 30,
      assetIds: []
    }))
    const createPayload = createShot.mock.calls[0][1]
    expect(createPayload).not.toHaveProperty('sequencePosition')
    expect(createPayload).not.toHaveProperty('assigneeUserId')
    expect(createPayload).not.toHaveProperty('taskDescription')
    expect(wrapper.text()).not.toContain('创建后状态：未分配')
    expect(wrapper.emitted('saved')).toHaveLength(1)

    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '取消').trigger('click')
    await flushPromises()
    expect(form.props('model')).toMatchObject({ episodeId: '', sceneId: '', shotNo: '', durationSeconds: 0, description: '' })
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('编辑抽屉未保存时取消关闭保留输入，确认后才关闭', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm')
    confirm.mockRejectedValueOnce('cancel').mockResolvedValueOnce('confirm')
    const wrapper = mount(ShotFormDialog, {
      props: { projectId: 8, operationGeneration: 1, shot: shotRow, episodes: [{ episodeId: 21, episodeCode: 'EP001' }] },
      global: { components: formComponents }
    })
    await flushPromises()
    const form = wrapper.findComponent(ElForm)
    const description = form.findAllComponents(ElFormItem).find(item => item.props('prop') === 'description').findComponent(ElInput)
    description.vm.$emit('update:modelValue', '尚未保存的修改')
    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '取消').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('close')).toBeUndefined()
    expect(form.props('model').description).toBe('尚未保存的修改')
    const done = vi.fn()
    await wrapper.findComponent(ElDrawer).props('beforeClose')(done)
    expect(done).toHaveBeenCalledOnce()
    expect(confirm).toHaveBeenCalledTimes(2)
    wrapper.unmount()
    confirm.mockRestore()
  })

  it('编辑导入镜头可留空制作内容并按新上限分次补充，超限时 Form 拦截', async () => {
    updateShot.mockResolvedValue({ data: { ...shotRow, description: '' } })
    const wrapper = mount(ShotFormDialog, {
      props: {
        projectId: 8,
        operationGeneration: 1,
        shot: { ...shotRow, description: '', durationMs: 0, status: 'unassigned', storageDirName: null, shotReferenceDescription: '原参考说明' },
        episodes: [{ episodeId: 21, episodeCode: 'EP001' }]
      },
      global: { components: formComponents, stubs: { ProjectModal: projectModalStub } }
    })
    await flushPromises()
    expect(wrapper.findComponent(ElDrawer).exists()).toBe(true)
    expect(wrapper.findComponent(ElDialog).exists()).toBe(false)
    expect(wrapper.findComponent(ElDrawer).props('direction')).toBe('rtl')
    expect(wrapper.findComponent(ElForm).find('footer').exists()).toBe(false)
    expect(document.querySelector('.project-drawer .el-drawer__footer')?.textContent).toContain('保存修改')
    const form = wrapper.findComponent(ElForm)
    const field = prop => form.findAllComponents(ElFormItem).find(item => item.props('prop') === prop).findComponent(ElInput)
    const submit = wrapper.findAllComponents(ElButton).find(button => buttonLabel(button).includes('保存'))
    expect(document.querySelector('.project-drawer__heading h2')?.textContent).toContain([shotRow.episodeCode, shotRow.sceneCode, shotRow.shotCode].join(' / '))
    expect(field('referenceDescription').props('modelValue')).toBe('原参考说明')
    field('referenceDescription').vm.$emit('update:modelValue', '新的参考说明')
    field('shotSize').vm.$emit('update:modelValue', '景'.repeat(501))
    await submit.trigger('click')
    await flushPromises()
    expect(updateShot).not.toHaveBeenCalled()
    field('shotSize').vm.$emit('update:modelValue', '景'.repeat(500))
    field('remark').vm.$emit('update:modelValue', '注'.repeat(2000))
    await submit.trigger('click')
    await flushPromises()
    expect(updateShot).toHaveBeenCalledWith(8, shotRow.shotId, expect.objectContaining({
      description: '', durationMs: 0, shotSize: '景'.repeat(500), remark: '注'.repeat(2000), referenceDescription: '新的参考说明', referenceFileIds: []
    }))
    expect(wrapper.emitted('saved')).toHaveLength(1)
    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '取消').trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('手填镜头号不依赖整场连续性，重号提示后可更正并重试', async () => {
    createShot.mockRejectedValueOnce({ httpStatus: 409, errorKey: 'SG_SHOT_NO_CONFLICT', message: '该场次镜头号已存在，请填写其他编号' })
    const wrapper = mount(ShotFormDialog, {
      props: {
        projectId: 8, operationGeneration: 2,
        episodes: [{ episodeId: 21, episodeCode: 'EP001' }],
        initialEpisodeId: '21', initialSceneId: '31'
      },
      global: { components: formComponents, stubs: { ProjectModal: projectModalStub } }
    })
    await flushPromises()
    const input = wrapper.findAllComponents(ElFormItem).find(item => item.props('prop') === 'shotNo').findComponent(ElInput)
    const submit = wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '创建镜头')
    for (const invalid of ['', '0', '-1', '1.5', 'S001']) {
      input.vm.$emit('update:modelValue', invalid)
      await submit.trigger('click')
      await flushPromises()
      expect(createShot).not.toHaveBeenCalled()
    }
    input.vm.$emit('update:modelValue', '0010')
    await submit.trigger('click')
    await flushPromises()
    expect(createShot).toHaveBeenCalledWith(8, expect.objectContaining({ shotNo: 10 }))
    expect(wrapper.emitted('saved')).toBeUndefined()
    expect(wrapper.find('.shot-form__alert').text()).toContain('该场次镜头号已存在，请填写其他编号')
    input.vm.$emit('update:modelValue', '0030')
    await submit.trigger('click')
    await flushPromises()
    expect(createShot).toHaveBeenLastCalledWith(8, expect.objectContaining({ shotNo: 30 }))
    expect(wrapper.emitted('saved')).toHaveLength(1)
    expect(getShotPage).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('镜头任务分配由按钮点击触发 Form 校验，并保留加载与重置契约', async () => {
    const wrapper = mount(ShotAssignDialog, {
      props: {
        projectId: 8,
        operationGeneration: 2,
        shot: { ...shotRow, task: null },
        members: [{ userId: 7, nickName: '杨景锋', projectRole: 'creator' }]
      },
      global: { components: formComponents, stubs: { ProjectModal: projectModalStub } }
    })
    const form = wrapper.findComponent(ElForm)
    const formItems = form.findAllComponents(ElFormItem)
    const formItem = prop => formItems.find(item => item.props('prop') === prop)
    const submitButton = wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '确认分配制作人')

    expect(form.props('rules')).toMatchObject({ assigneeUserIds: expect.any(Array) })
    expect(formItems.map(item => item.props('prop'))).toEqual(['assigneeUserIds'])
    expect(wrapper.find('textarea').exists()).toBe(false)
    const productionInfo = wrapper.find('.assign-form__production')
    expect(productionInfo.text()).toContain('完整制作信息')
    expect(wrapper.findComponent({ name: 'ShotProductionInfo' }).exists()).toBe(false)
    await productionInfo.find('.el-collapse-item__header').trigger('click')
    await flushPromises()
    expect(productionInfo.text()).toContain(shotRow.description)
    expect(productionInfo.text()).toContain(shotRow.shotSize)
    expect(productionInfo.text()).toContain(shotRow.cameraPosition)
    expect(productionInfo.text()).toContain(shotRow.cameraMovement)
    expect(productionInfo.text()).toContain(shotRow.focalLength)
    expect(productionInfo.text()).toContain(shotRow.dialogue)
    expect(productionInfo.text()).toContain(shotRow.soundEffect)
    expect(productionInfo.text()).toContain(shotRow.colorReference)
    expect(productionInfo.text()).toContain(shotRow.remark)
    expect(submitButton.props('nativeType')).toBe('button')

    await submitButton.trigger('click')
    await flushPromises()
    expect(assignShotTask).not.toHaveBeenCalled()

    await setElSelectValue(formItem('assigneeUserIds').findComponent(ElSelect), [7])
    await flushPromises()
    await submitButton.trigger('click')
    await flushPromises()

    expect(assignShotTask).toHaveBeenCalledWith(8, 41, {
      assigneeUserIds: [7]
    })
    expect(wrapper.emitted('assigned')).toHaveLength(1)

    await wrapper.findAllComponents(ElButton).find(button => buttonLabel(button) === '取消').trigger('click')
    await flushPromises()
    expect(form.props('model')).toMatchObject({ assigneeUserIds: [] })
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('镜头任务改派仍完整展示只读制作信息，并只保留制作人字段', () => {
    const wrapper = mount(ShotAssignDialog, {
      props: {
        projectId: 8,
        operationGeneration: 4,
        shot: {
          ...assignableShotRow,
          task: {
            assignee: { userId: 7, nickName: '杨景锋' },
            priority: 'high',
            dueDate: '2026-09-01',
            lockVersion: 3
          }
        },
        members: [{ userId: 7, nickName: '杨景锋', projectRole: 'creator' }]
      },
      global: { components: formComponents, stubs: { ProjectModal: projectModalStub } }
    })

    expect(wrapper.findAllComponents(ElFormItem).map(item => item.props('prop'))).toEqual(['assigneeUserIds'])
    expect(wrapper.find('.assign-form__production').exists()).toBe(false)
    expect(wrapper.find('.assign-form__summary').text()).toContain(shotRow.description)
    expect(wrapper.find('.assign-form__current').text()).toContain('杨景锋')
    expect(wrapper.find('.assign-form__warning').exists()).toBe(false)
    expect(wrapper.findComponent(ElFormItem).props('label')).toBe('新制作人')
    expect(wrapper.find('textarea').exists()).toBe(false)
    wrapper.unmount()
  })
})

describe('镜头详情跨项目请求隔离', () => {
  beforeEach(() => {
    getEpisodePage.mockResolvedValue({ rows: [{ episodeId: 21, episodeCode: 'EP001' }], total: 1, hasNext: false })
    getScenePage.mockResolvedValue({ rows: [{ sceneId: 31, sceneCode: '001' }], total: 1, hasNext: false })
    listShotAssignees.mockResolvedValue({ rows: [{ userId: 7, userName: '杨景锋', nickName: 'YJF', projectRole: 'creator', producerCode: 'YJF' }], total: 1, hasNext: false })
  })

  it('任务与版本摘要合入履历后不再重复展示独立卡片', async () => {
    getShotDetail.mockResolvedValueOnce({ data: shotDetail(8, 41, '0001', '动力舱推进镜头') })
    const { wrapper } = await mountDetailView()
    expect(wrapper.find('.task-person').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('最新版本与反馈')
    expect(wrapper.text()).not.toContain('审计摘要')
    wrapper.unmount()
  })
  it('镜头详情状态与保留的关联资产使用 ElTag 动态类型', async () => {
    getShotDetail.mockResolvedValueOnce({ data: {
      ...shotDetail(8, 41, '0001', '动力舱推进镜头'),
      status: 'revision',
      directoryStatus: 'failed',
      task: {
        assignee: { userId: 7, nickName: 'YJF' },
        taskStatus: 'pending_review',
        priority: 'urgent',
        dueDate: '2026-09-01',
        lockVersion: 3
      },
      latestVersion: { versionNumber: 'V002', businessFileName: 'LCFR_0001_V002.mp4', status: 'rejected' },
      assets: [
        { assetId: 2, assetName: '动力舱', assetType: 'Environment' },
        { assetId: 3, assetName: '女主', assetType: 'Character' },
        { assetId: 4, assetName: '手电筒', assetType: 'Prop' }
      ]
    } })

    const { wrapper } = await mountDetailView()
    expect(findTag(wrapper, '反馈').props()).toMatchObject({ type: 'danger', effect: 'light', round: true })
    expect(findTag(wrapper, '目录处理异常').props()).toMatchObject({ type: 'danger', effect: 'plain', round: true })
    expect(findTag(wrapper, '场景 · 动力舱').props()).toMatchObject({ type: 'primary', effect: 'plain', round: true })
    expect(findTag(wrapper, '角色 · 女主').props()).toMatchObject({ type: 'warning', effect: 'plain', round: true })
    expect(findTag(wrapper, '道具 · 手电筒').props()).toMatchObject({ type: 'success', effect: 'plain', round: true })
    expect(wrapper.find('.status-chip').exists()).toBe(false)
    wrapper.unmount()
  })

  it('快速切换项目和镜头时立即清理旧详情并丢弃过期响应', async () => {
    let resolveProject9
    getShotDetail.mockImplementation((projectId, _shotId) => {
      if (projectId === 8) return Promise.resolve({ data: shotDetail(8, 41, '0001', '旧项目镜头') })
      if (projectId === 9) return new Promise(resolve => { resolveProject9 = resolve })
      return Promise.resolve({ data: shotDetail(10, 61, '0003', '当前项目镜头') })
    })
    const { wrapper, router } = await mountDetailView()
    expect(wrapper.text()).toContain('旧项目镜头')

    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('编辑镜头')).trigger('click')
    await flushPromises()
    expect(document.body.querySelector('.shot-form')).not.toBeNull()

    await router.push('/projects/9/shots/51')
    await flushPromises()
    expect(wrapper.find('.detail-loading').attributes('aria-busy')).toBe('true')
    expect(wrapper.text()).not.toContain('旧项目镜头')
    expect(wrapper.findComponent(ShotFormDialog).exists()).toBe(false)
    expect(wrapper.text()).not.toContain('编辑镜头')

    await router.push('/projects/10/shots/61')
    await flushPromises()
    expect(wrapper.text()).toContain('当前项目镜头')

    resolveProject9({ data: shotDetail(9, 51, '0002', '过期项目镜头') })
    await flushPromises()
    expect(wrapper.text()).toContain('当前项目镜头')
    expect(wrapper.text()).not.toContain('过期项目镜头')
    wrapper.unmount()
  })

  it('空内容镜头可以打开分配，保留完善入口并提示内容可选', async () => {
    setActivePinia(createPinia())
    getShotDetail.mockResolvedValue({ data: { ...shotDetail(8, 41, '0001', ''), description: '', status: 'pending_info', allowedActions: ['shot.edit', 'task.assign'] } })
    const { wrapper } = await mountDetailView()
    try {
      expect(wrapper.text()).toContain('编辑镜头')
      expect(wrapper.text()).toContain('不影响分配制作人和自动准备目录')
      await wrapper.findAll('button').find(button => button.text().includes('分配制作人')).trigger('click')
      expect(wrapper.findComponent(ShotAssignDialog).exists()).toBe(true)
    } finally { wrapper.unmount() }
  })

  it('旧镜头分配完成事件不会刷新或覆盖新路由上下文', async () => {
    getShotDetail.mockImplementation((projectId, shotId) => Promise.resolve({ data: shotDetail(
      projectId,
      shotId,
      projectId === 8 ? '0001' : '0002',
      projectId === 8 ? '旧镜头' : '当前镜头'
    ) }))
    const { wrapper, router } = await mountDetailView()
    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('分配制作人')).trigger('click')
    const oldAssignDialog = wrapper.findComponent(ShotAssignDialog).vm
    const oldAssignGeneration = oldAssignDialog.$props.operationGeneration

    await router.push('/projects/9/shots/51')
    await flushPromises()
    expect(wrapper.text()).toContain('当前镜头')
    const callsAfterRouteSwitch = getShotDetail.mock.calls.length

    oldAssignDialog.$emit(
      'assigned',
      { projectId: 8, taskId: 71 },
      { projectId: 8, shotId: 41, operationGeneration: oldAssignGeneration, wasReassign: false }
    )
    await flushPromises()
    expect(getShotDetail).toHaveBeenCalledTimes(callsAfterRouteSwitch)
    expect(wrapper.text()).toContain('当前镜头')
    expect(wrapper.text()).not.toContain('旧镜头')
    wrapper.unmount()
  })

  it('返回同一镜头重开分配弹窗后旧完成事件不能关闭新实例或刷新', async () => {
    getShotDetail.mockImplementation((targetProjectId, targetShotId) => Promise.resolve({ data: shotDetail(
      targetProjectId,
      targetShotId,
      targetProjectId === 8 ? '0001' : '0002',
      targetProjectId === 8 ? '同一目标镜头' : '中转镜头'
    ) }))
    const { wrapper, router } = await mountDetailView()
    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('分配制作人')).trigger('click')
    const oldAssignDialog = wrapper.findComponent(ShotAssignDialog)
    const oldAssignGeneration = oldAssignDialog.props('operationGeneration')

    await router.push('/projects/9/shots/51')
    await flushPromises()
    await router.push('/projects/8/shots/41')
    await flushPromises()
    await wrapper.findAllComponents(ElButton).find(button => button.text().includes('分配制作人')).trigger('click')
    const newAssignDialog = wrapper.findComponent(ShotAssignDialog)
    const newAssignGeneration = newAssignDialog.props('operationGeneration')
    expect(newAssignGeneration).not.toBe(oldAssignGeneration)
    const detailRefreshCalls = getShotDetail.mock.calls.length

    oldAssignDialog.vm.$emit(
      'assigned',
      { projectId: 8, taskId: 71 },
      { projectId: 8, shotId: 41, operationGeneration: oldAssignGeneration, wasReassign: false }
    )
    await flushPromises()
    expect(wrapper.findComponent(ShotAssignDialog).exists()).toBe(true)
    expect(wrapper.findComponent(ShotAssignDialog).props('operationGeneration')).toBe(newAssignGeneration)
    expect(getShotDetail).toHaveBeenCalledTimes(detailRefreshCalls)
    expect(wrapper.text()).toContain('同一目标镜头')
    wrapper.unmount()
  })
})
