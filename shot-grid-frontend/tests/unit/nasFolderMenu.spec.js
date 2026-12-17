import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import NasFolderMenu from '@/components/NasFolderMenu.vue'
import { getVersionDetail, getNasOpenTicket, getProjectNasOpenTicket } from '@/api/shot-grid/versions'
import { getProjectStorage } from '@/api/shot-grid/projects'
vi.mock('@/api/shot-grid/projects', () => ({ getProjectStorage: vi.fn() }))
vi.mock('@/api/shot-grid/versions', () => ({ getVersionDetail: vi.fn(), getNasOpenTicket: vi.fn(), getNasOpenerPublicKey: vi.fn(), getProjectNasOpenTicket: vi.fn() }))
const row = { rowKind: 'item', task: { taskId: 2 }, latestVersion: { versionId: 3 } }
function render(canQuery = true) {
  return mount(NasFolderMenu, { props: { projectId: 7, canQuery }, global: { directives: { loading: {} }, stubs: {
    ElPopover: { props: ['visible'], template: '<div v-if="visible"><slot /></div>' },
    ElDialog: { props: ['modelValue'], template: '<section v-if="modelValue"><slot /><slot name="footer" /></section>' },
    ElButton: { template: '<button><slot /></button>' }, ElAlert: { props: ['title'], template: '<p>{{ title }}</p>' },
    ElSelect: { template: '<div><slot /></div>' }, ElOption: true, ElInput: true, ElLink: true
  } } })
}
function context(wrapper, value = row) {
  const event = { preventDefault: vi.fn(), clientX: 10, clientY: 20 }
  wrapper.vm.open(value, null, event)
  return event
}
beforeEach(() => { vi.clearAllMocks(); getNasOpenTicket.mockImplementation(() => Promise.resolve({ data: { folder: '\\\\192.168.10.64\\share\\project', uri: 'shotgrid-nas://open-v1/YQ.Yg' } })) })
describe('列表 NAS 右键入口', () => {
  it('真实菜单单目录直接发起签名请求且不显示浮动提示', async () => {
    const path = '\\\\192.168.10.64\\share\\project'
    getVersionDetail.mockResolvedValue({ data: { projectId: 7, taskId: 2, versionId: 3, files: [{ fileId: '00000000-0000-4000-8000-000000000001', nasPath: path + '\\a.jpg' }] } })
    const wrapper = mount(NasFolderMenu, { attachTo: document.body, props: { projectId: 7, canQuery: true } })
    context(wrapper)
    await flushPromises()
    const button = document.querySelector('.nas-folder-popover button')
    expect(button).not.toBeNull()
    button.click()
    await flushPromises()
    expect(getNasOpenTicket).toHaveBeenCalled()
    expect(document.querySelector('.nas-open-fallback')).toBeNull()
    expect(document.querySelector('.el-dialog')).toBeNull()
    wrapper.unmount()
  })
  it('桌面端将签名请求直接传给本机工具', async () => {
    const postMessage = vi.fn()
    vi.stubGlobal('__SHOTGRID_DESKTOP__', true)
    vi.stubGlobal('chrome', { webview: { postMessage } })
    const wrapper = render()
    try {
      getProjectStorage.mockResolvedValue({ data: { projectId: 7, storageStatus: 'ready', projectPathSnapshot: '\\\\192.168.10.64\\share\\project' } })
      getProjectNasOpenTicket.mockResolvedValue({ data: { folder: '\\\\192.168.10.64\\share\\project', uri: 'shotgrid-nas://open-v1/YQ.Yg' } })
      await wrapper.vm.openTarget({ kind: 'project' })
      expect(postMessage).toHaveBeenCalledExactlyOnceWith('shotgrid-nas://open-v1/YQ.Yg')
    } finally {
      wrapper.unmount()
      vi.unstubAllGlobals()
    }
  })
  it('无查询权限与资产父行不接管右键', () => {
    const wrapper = render(false)
    expect(context(wrapper).preventDefault).not.toHaveBeenCalled()
    wrapper.unmount()
    const allowed = render()
    expect(context(allowed, { rowKind: 'asset' }).preventDefault).not.toHaveBeenCalled()
    allowed.unmount()
  })
  it.each([row, { taskId: 2, latestVersion: { versionId: 3 } }])('镜头和分项点击菜单后才请求鉴权路径', async value => {
    getVersionDetail.mockResolvedValue({ data: { projectId: 7, taskId: 2, versionId: 3, files: [{ fileId: '00000000-0000-4000-8000-000000000001', nasPath: '\\\\192.168.10.64\\share\\project\\a.jpg' }] } })
    const wrapper = render()
    context(wrapper, value)
    await flushPromises()
    expect(getVersionDetail).not.toHaveBeenCalled()
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(getVersionDetail).toHaveBeenCalledWith(3, { signal: expect.any(AbortSignal) })
    expect(wrapper.find('aside').exists()).toBe(false)
    expect(wrapper.find('section').exists()).toBe(false)
    wrapper.unmount()
  })
  it('切换项目后取消请求并隔离迟到响应', async () => {
    let resolve
    getVersionDetail.mockReturnValue(new Promise(done => { resolve = done }))
    const wrapper = render()
    context(wrapper)
    await flushPromises()
    await wrapper.get('button').trigger('click')
    const signal = getVersionDetail.mock.calls[0][1].signal
    await wrapper.setProps({ projectId: 8 })
    expect(signal.aborted).toBe(true)
    resolve({ data: { projectId: 7, taskId: 2, versionId: 3, files: [] } })
    await flushPromises()
    expect(wrapper.find('section').exists()).toBe(false)
    wrapper.unmount()
  })
  it('没有版本时不请求不存在的版本', async () => {
    const wrapper = render()
    context(wrapper, { taskId: 2 })
    await flushPromises()
    await wrapper.get('button').trigger('click')
    expect(wrapper.text()).toContain('尚无已发布版本')
    expect(getVersionDetail).not.toHaveBeenCalled()
    wrapper.unmount()
  })
  it('多个目录只选择，不自动发起打开', async () => {
    getVersionDetail.mockResolvedValue({ data: { projectId: 7, taskId: 2, versionId: 3, files: [
      { fileId: 'a', nasPath: '\\\\192.168.10.64\\share\\one\\a.png' },
      { fileId: 'b', nasPath: '\\\\192.168.10.64\\share\\two\\b.png' }
    ] } })
    const wrapper = render()
    context(wrapper)
    await flushPromises()
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(getNasOpenTicket).not.toHaveBeenCalled()
    expect(wrapper.find('section').exists()).toBe(true)
    wrapper.unmount()
  })
  it('签名接口失败仍提供目录复制和安装入口', async () => {
    getVersionDetail.mockResolvedValue({ data: { projectId: 7, taskId: 2, versionId: 3, files: [{ fileId: 'a', nasPath: '\\\\192.168.10.64\\share\\project\\a.png' }] } })
    getNasOpenTicket.mockRejectedValue(new Error('签名服务未配置'))
    const wrapper = render()
    context(wrapper)
    await flushPromises()
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('签名服务未配置')
    expect(wrapper.text()).toContain('复制目录')
    expect(wrapper.text()).toContain('下载 Windows 安装工具')
    wrapper.unmount()
  })
  it('定稿入口按当前文件请求归档目录，缺少定稿路径时不回退到源文件', async () => {
    const root = '\\\\192.168.10.64\\share\\V001'
    const folder = root + '\\FINAL\\T2-V001-R001'
    const file = { fileId: 'b', nasPath: root + '\\b.png', finalNasPath: folder + '\\b.png' }
    const detail = { projectId: 7, taskId: 2, versionId: 3, files: [file] }
    getVersionDetail.mockResolvedValue({ data: detail })
    getNasOpenTicket.mockResolvedValue({ data: { folder, uri: 'shotgrid-nas://open-v1/YQ.Yg' } })
    const wrapper = render()
    const target = { kind: 'final', taskId: 2, versionId: 3, fileId: 'b' }
    try {
      await wrapper.vm.openTarget(target)
      expect(getNasOpenTicket).toHaveBeenCalledWith(3, { projectId: 7, taskId: 2, fileId: 'b', location: 'final' }, { signal: expect.any(AbortSignal) })
      file.finalNasPath = null
      await wrapper.vm.openTarget(target)
      expect(getNasOpenTicket).toHaveBeenCalledTimes(1)
      expect(wrapper.text()).toContain('暂无可用的 NAS 文件路径')
    } finally { wrapper.unmount() }
  })
  it('签名返回其他目录时拒绝启动', async () => {
    getVersionDetail.mockResolvedValue({ data: { projectId: 7, taskId: 2, versionId: 3, files: [{ fileId: 'a', nasPath: '\\\\192.168.10.64\\share\\project\\a.png' }] } })
    getNasOpenTicket.mockResolvedValue({ data: { folder: 'other', uri: 'shotgrid-nas://open-v1/YQ.Yg' } })
    const wrapper = render()
    context(wrapper)
    await flushPromises()
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('打开凭证不符合安全规则')
    expect(wrapper.find('aside').exists()).toBe(false)
    wrapper.unmount()
  })

  it('右键帮助仍可展示安装与复制入口，不自动启动工具', async () => {
    getVersionDetail.mockResolvedValue({ data: { projectId: 7, taskId: 2, versionId: 3, files: [{ fileId: 'a', nasPath: '\\\\192.168.10.64\\share\\project\\a.png' }] } })
    const wrapper = render()
    context(wrapper)
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '安装／打开帮助').trigger('click')
    await flushPromises()
    expect(wrapper.find('section').exists()).toBe(true)
    expect(wrapper.text()).toContain('复制目录')
    expect(wrapper.text()).toContain('下载 Windows 安装工具')
    expect(getNasOpenTicket).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})


describe('NAS 显式按钮目标', () => {
  it('指定文件只签发该文件的父目录', async () => {
    getVersionDetail.mockResolvedValue({ data: { projectId: 7, taskId: 2, versionId: 3, files: [
      { fileId: 'a', nasPath: '\\\\192.168.10.64\\share\\other\\a.png' },
      { fileId: 'b', nasPath: '\\\\192.168.10.64\\share\\project\\b.png' }
    ] } })
    const wrapper = render()
    await wrapper.vm.openTarget({ taskId: 2, versionId: 3, fileId: 'b' })
    expect(getNasOpenTicket).toHaveBeenCalledWith(3, { projectId: 7, taskId: 2, fileId: 'b' }, expect.any(Object))
    wrapper.unmount()
  })
  it('项目入口使用项目签名接口且不读取版本', async () => {
    getProjectStorage.mockResolvedValue({ data: { projectId: 7, storageStatus: 'ready', projectPathSnapshot: '\\\\192.168.10.64\\share\\project' } })
    getProjectNasOpenTicket.mockResolvedValue({ data: { folder: '\\\\192.168.10.64\\share\\project', uri: 'shotgrid-nas://open-v1/YQ.Yg' } })
    const wrapper = render()
    await wrapper.vm.openTarget({ kind: 'project' })
    expect(getProjectNasOpenTicket).toHaveBeenCalledWith(7, expect.any(Object))
    expect(getVersionDetail).not.toHaveBeenCalled()
    wrapper.unmount()
  })
  it('未就绪项目不能签发打开请求', async () => {
    getProjectStorage.mockResolvedValue({ data: { projectId: 7, storageStatus: 'initializing' } })
    const wrapper = render()
    await wrapper.vm.openTarget({ kind: 'project' })
    expect(getProjectNasOpenTicket).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('尚未就绪')
    wrapper.unmount()
  })
})
