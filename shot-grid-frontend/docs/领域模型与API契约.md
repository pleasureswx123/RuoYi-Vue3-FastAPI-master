# Shot Grid 领域模型与 API 契约

集和场次支持按项目、权限与锁版本删除空项。DELETE 请求沿用对应 archive 权限；删除释放编号，保留审计。已有子项时逐级处理，镜头仍受制作状态和目录规则约束。

镜头任务分配与制作中调整支持 `assigneeUserIds`，需包含至少一位有效项目制作人，成员同权。原单人请求继续兼容。所有成员共享任务、排期与版本序列，提交记录和文件命名使用实际提交人。资产分项单项和批量分配也接受上述名单，资产详情与分项筛选包含全部受派人员。制作中的资产分项通过制作任务调整接口更新完整制作人名单，需同时具备任务编辑与分配权限；待修改仍走修改交接。

## 2026-11-16 交接合并后的现行规则

本节经用户确认，优先于本文后续历史记录中的冲突描述；历史测试记录仅说明当时环境，不是本次合并验收结果。

- 镜头与资产制作分项分配有效制作人后自动准备目录，不再以管理员确认开工、强制排期或完整制作信息作为额外门禁；目录成功后才能提交，提交和重试仍仅限当前有效制作人本人。
- 镜头待审核时允许继续提交新轮次；已完成镜头可由有权限的管理人发送正式反馈进入修改，普通评论不改变任务状态。资产同轮追加策略保持其独立契约。
- 保留主线独立的重新审核、审核周期、历史文件和撤销 Outbox。正式反馈遇到正在执行的最终交付时拒绝；撤销必须落入 Outbox，不得抢占 NAS I/O 或把失效终稿继续显示为有效。
- 新成果按版本目录隔离，FINAL 位于对应版本目录内，同时保留任务及审核周期子目录与 CURRENT 清单用于不可变历史和撤销；兼容历史路径。生产目录打开沿用签名 NAS 工具，交接包本地模拟工具不代表真实 NAS 验收。
- PostgreSQL 两侧迁移保留原编号，新增 `20261116_44` 汇合 `20261026_41` 与 `20261111_43`，不重写已执行历史。已在独立 PostgreSQL 实例验证两条历史升级路径和新库初始化；未升级现有业务库。正式升级前仍须验证生产备份恢复的隔离库。
- 任务详情 `allowedActions` 与镜头列表保持一致：符合管理范围与接口权限的已完成镜头可返回 `task.feedback`；不得因任务已完成而提前清空全部动作。该动作不能授权管理员代提交。
- 历史资产开工接口允许排期为空；如已有排期则校验当前计划及首版基线完整性，排期变更必须使用独立排期入口，不接受开工请求内联设置。
- 每日多平台记录与成果提交独立，实际积分 0 有效；统计积分按平台分开，提交轮次和期间曾通过任务独立计算。权限、项目隔离、乐观锁、文件安全和事务约束继续有效。


## 1. 文档状态

| 项目 | 内容 |
| --- | --- |
| 版本 | v2.5 |
| 状态 | 2026-08-31 在既有生产闭环上冻结项目排期扩展：镜头、资产和项目综合入口共用当前计划、首次基线和结构化改期历史；人员泳道与任务甘特按自然时间支持日/周/月，撞期二次确认，不增加工时容量、任务依赖、关键路径或自动调度 |
| 建立日期 | 2026-08-07 |
| 最近修订 | 2026-08-31 |
| 数据库 | PostgreSQL |
| 业务前端 | 独立 `shot-grid-frontend`，工程配置参考 `ruoyi-fastapi-frontend` |
| 管理后台 | `ruoyi-fastapi-frontend` |
| 后端基座 | `ruoyi-fastapi-backend` |
| 产品来源 | `项目需求规格与业务规则.md`、`需求.md` |
| 历史参考 | `参考项目评估.md` |

本契约冻结“真实登录 → 选择受控 NAS 根目录并创建项目 → 初始化项目目录 → 创建或导入未分配的集、场次、镜头/资产制作分项 → 项目管理人独立委派并生成唯一任务 → 镜头及资产制作分项分别由管理人确认开工 → 制作人员线下制作 → 上传产出物 → NAS 发布 → 自动生成不可变版本和审核单 → 审核人提出来源版本问题 → 退回后制作人随新版本逐条说明处理方式 → 审核人逐条确认历史问题并检查新问题 → 全部问题关闭后确认完成”的主闭环。

若后续代码与本文冲突，必须先评审并更新契约，不能由前端页面或临时数据库字段自行改变业务定义。

## 2. 已确认的基座事实

以下内容已经从当前代码确认：

- 用户主表是 `sys_user`。
- `sys_user.user_id` 是 BigInteger 自增主键。
- 当前用户通过 `CurrentUserModel.user.userId` 获取。
- `/getInfo` 的 `CurrentUserModel.user` 使用专用 `CurrentUserInfoModel`，该安全响应模型不包含 `password`；独立业务前端还会二次投影必要身份字段，不缓存完整用户对象。
- 接口权限使用 `UserInterfaceAuthDependency`。
- 登录认证使用 `PreAuthDependency`。
- API 模型使用 snake_case Python 字段和 camelCase JSON alias。
- 分页响应字段为 `rows`、`pageNum`、`pageSize`、`total`、`hasNext`。
- 受保护文件上传接口是 `POST /common/files/upload`。
- 文件主键 `fileId` 是 36 位字符串。
- 文件业务引用由 `sys_file_reference` 表达。
- 文件业务引用会阻止误删，但不会自动授予下载权限。
- 已登记文件下载支持 HTTP Range 和 206/416。
- 平台文件表分别保存 `original_name`、`stored_name` 和 `storage_key`；通用受保护文件上传会先独立提交文件记录。
- 当前主数据库是 PostgreSQL。
- PostgreSQL 初始基线中的审计时间使用 `timestamp(0)`；Shot Grid SQLAlchemy DO 使用 PostgreSQL 方言下编译为 `TIMESTAMP(0) WITHOUT TIME ZONE` 的统一类型。
- 常规业务异常默认由统一响应工具以 HTTP 200 返回；Shot Grid 的真实 HTTP 409 等语义属于本模块需要显式实现的扩展契约。
- RuoYi 平台基座本身没有通用 NAS 根目录配置、项目目录初始化、版本文件发布到 UNC 路径或跨数据库与文件系统补偿能力。Shot Grid 已新增项目目录 Outbox Worker、目录诊断/人工重试和独立版本发布 Worker，但两个 Worker 均默认关闭，物理补偿仍未实现；不得把 Shot Grid 领域扩展描述为平台通用能力，也不得以本地临时目录测试冒充真实 UNC 验收。
- 独立业务前端已实现 Vue 3/Vite/Pinia/Vue Router/Axios/Element Plus 应用基座、自有登录页、六项本地路由白名单、统一请求与错误分流；项目、镜头和资产页已接入真实 API，并分别完成生产 Nginx 形态下的隔离子集旅程。真实工作台使用 `/shot-grid/tasks/mine`，任务详情深链 `/tasks/:taskId` 支持详情、编辑、等待开工和版本工作区；版本工作区接入 private preflight → 私有上传 → create 202、`current` 恢复、失败重试、版本历史/详情和受保护下载，版本深链 `/versions/:versionId` 归属 `reviews` 路由范围。任务工作台/版本上传也已在 fresh PostgreSQL、Redis DB 15、真实平台登录和生产前端形态下完成隔离子集浏览器旅程，版本发布阶段使用显式 `allow_local_root=True` 的本地 TEMP 适配器。资产模板与资产需求人工处理均已交付；审核详情已接鉴权 Blob 图片/视频预览、视频时间点、点/矩形/箭头/涂抹/文字批注、同任务版本 A/B 对比和退回后版本工作区入口，文件与 NAS 页面也已接真实业务 API，但二者尚无隔离浏览器旅程。真实版本缩略图文件未造夹具，任何子集都不等于真实 UNC/NAS、Range 真分段或完整系统 E2E。

## 3. 领域边界

### 3.1 本领域负责

- 项目和项目成员；
- NAS 根目录配置、项目存储绑定和目录操作；
- 集；
- 场次；
- 镜头；
- 资产；
- 镜头与资产关系；
- 镜头和资产导入批次；
- 镜头先导入后形成的待匹配资产需求；
- 镜头视频任务和资产图片任务；
- 不可覆盖的版本；
- 版本提交暂存与 NAS 发布；
- 版本文件用途；
- 跨版本修改问题、结构化批注、逐版本处理说明和逐条确认；
- 审核动作历史；
- 审核单和有序版本列表；
- 镜头与资产生产履历的只读聚合投影。

### 3.2 复用平台能力

- 用户、部门、平台角色和登录；
- JWT、Redis 会话和账号状态；
- 菜单与接口权限；
- 受保护文件、ACL、业务引用、回收站和访问审计；
- 字典、参数、日志和统一异常；
- PostgreSQL 连接、Alembic 和 PostgreSQL 初始化 SQL。

### 3.3 不进入当前领域

- 第二套用户和密码；
- 独立 Cookie 会话；
- 客户门户；
- 部门聊天；
- 在线剪辑；
- 在线图片生成或视频生成；
- 自定义实体和自定义字段设计器；
- AI 模型直接调用；
- 工时、预算和成本结算。

## 4. 核心关系

```text
sys_user ──< sg_project_member >── sg_project ── sg_project_storage >── sg_storage_root
                                      │                    │
                                      │                    └──< sg_storage_operation
                                      │
                                      ├──< sg_episode ──< sg_scene ──< sg_shot
                                      │                                  ├──< sg_shot_asset_requirement
                                      │                                  │
                                      ├──< sg_asset <── sg_shot_asset ───┘
                                      │       └──< sg_asset_item ──< sg_task
                                      │
                                      ├──< sg_import_batch
                                      │
                                      └──< sg_task（镜头任务）
                                             │
                                             ├──< sg_version_submission ──< sg_version_submission_file
                                             └──< sg_version
                                                    │
                                                    ├──< sg_version_candidate ──< sg_version_file >── sys_file_info
                                                    │        └──< sg_media_derivation
                                                    ├──< sg_note（问题来源版本与候选）
                                                    │       ├──< sg_version_issue_response >── sg_version_submission ── sg_version
                                                    │       └──< sg_issue_verification >── sg_version_candidate（确认候选）
                                                    ├──< sg_review_action（含执行动作的候选）
                                                    ├──< sg_version_candidate_selection
                                                    └──< sg_review_list_version >── sg_review_list

sg_project / sg_shot / sg_asset / sg_version / sg_note
   └── sys_file_reference（业务引用与删除保护）
```

核心路径只有一个：

```text
镜头或资产
→ 分配制作人并创建唯一任务
→ 制作人员在线下制作
→ 上传主产出文件
→ 暂存提交并发布到 NAS
→ 版本
→ 自动审核单
→ 当前版本修改问题（文字和/或画面标注）
→ 退回后逐条填写问题处理说明并上传下一版本
→ 审核人逐条确认历史问题，并可提出当前版本新问题
→ 全部问题关闭后确认最终版本并完成任务
```

## 5. 通用数据规则

### 5.1 主键

- 新建 `sg_` 业务表默认使用 BigInteger 自增主键，与 `sys_user.user_id` 对齐。
- API 中业务主键使用整数。
- `fileId` 保持平台定义的 36 位字符串，不转换为业务整数。
- 导入预览令牌、请求幂等键等临时标识使用字符串 UUID。

### 5.2 审计字段

可变业务主表统一包含：

| 数据库字段 | API 字段 | 类型 | 说明 |
| --- | --- | --- | --- |
| `create_by` | `createBy` | varchar(64) | 创建账号 |
| `create_time` | `createTime` | timestamp(0) | 创建时间 |
| `update_by` | `updateBy` | varchar(64) | 更新账号 |
| `update_time` | `updateTime` | timestamp(0) | 更新时间 |
| `remark` | `remark` | varchar(500) | 备注 |
| `lock_version` | `lockVersion` | integer | 乐观锁版本 |
| `del_flag` | 不直接开放 | char(1) | `0` 正常，`2` 逻辑删除 |

时间字段与现有后端保持一致：

- SQLAlchemy DO 使用 `DateTime`。
- PostgreSQL 使用 `timestamp(0) without time zone`。
- 后端按项目配置时区生成和解释时间，API 使用 ISO 8601 字符串。
- 当前基座可能返回不带偏移量的时间字符串，前端不得自行把它当作 UTC；统一按平台时区工具解析和展示。
- 如果未来升级为带时区存储，必须作为全项目时间策略变更实施，不能只修改 Shot Grid 单表。

### 5.3 状态值

- 数据库和 API 使用稳定英文代码。
- 中文名称只由前端或字典映射展示。
- 不使用 PostgreSQL ENUM，使用 varchar + `CHECK`，避免状态升级被数据库枚举类型锁死。
- 状态修改必须通过动作接口或 Service 状态机，不能使用通用字段更新绕过。

### 5.4 删除与归档

- `del_flag = '2'` 只表示逻辑删除，不表示业务归档。
- 业务归档必须写入明确的业务状态字段，归档后 `del_flag` 仍为 `0`。
- 项目使用 `project_status = 'archived'`。
- 集、场次、镜头和资产使用 `lifecycle_status = 'archived'`。
- 新建集、场次、镜头和资产时 `lifecycle_status` 默认是 `active`。
- 任务通过任务状态机关闭，不直接用 `del_flag` 表达任务完成或归档。
- 审核单使用 `review_status = 'archived'`。
- 项目、集、场次、镜头、资产、任务和审核单不向普通用户提供物理删除。
- 已有关联任务、版本、审核或文件的对象不得直接级联物理删除。
- 已提交版本、修改问题、逐版本处理说明、逐版本确认结果和审核动作历史不得覆盖。
- 物理清理属于单独的管理员治理流程，不包含在普通 CRUD。

### 5.5 乐观并发

- 项目、集、场次、镜头、资产、任务和审核单的更新请求必须携带 `lockVersion`。
- 更新 SQL 必须包含 `WHERE id = :id AND lock_version = :lockVersion`。
- 更新成功后 `lock_version + 1`。
- 未命中时返回并发冲突，不允许最后写入者静默覆盖。

### 5.6 数据库实现与迁移交付

每次新增或修改 Shot Grid 表结构必须同时交付：

1. `module_shot_grid/entity/do/` 下的 SQLAlchemy DO；
2. 可升级、可回滚的 PostgreSQL Alembic revision；
3. 同步更新 `ruoyi-fastapi-backend/sql/ruoyi-fastapi-pg.sql`；
4. PostgreSQL 下的约束、索引、升级和回滚验证。

只新增 DO、只修改初始化 SQL 或只写设计文档，都不算数据库交付完成。JSONB、部分唯一索引等 PostgreSQL 专用实现必须明确限制在 PostgreSQL 路径，不得无意影响仓库保留的 MySQL 兼容模块。

当前 Shot Grid Alembic head 为 `20260831_25`。24 新增任务预期制作时间；25 增加不可变首版排期基线、只追加结构化改期历史、独立排期权限和项目/负责人/时间窗口索引，迁移时只为已有完整计划冻结基线，不伪造历史操作记录。06 至 23 的任务/版本/审核、媒体、NAS、镜头号、多候选和最终交付语义保持不变。媒体 Worker 默认关闭：图片使用 Pillow 生成 JPEG 缩略图和网页代理，视频使用显式配置的 FFmpeg 生成 JPEG 缩略图和 H.264/AAC faststart MP4；工具缺失或解码失败必须持久化安全错误并让前端降级原媒体，不得将原文件登记为代理。生成物继续进入 `sys_file_info`、`sys_file_reference` 和候选级 `sg_version_file`，成功提交前清理半成品。该增量链仍不是完整 RuoYi 空库 Alembic baseline。

媒体派生配置使用 `SHOT_GRID_MEDIA_WORKER_` 前缀；至少需要显式设置 `ENABLED=true` 才注册 Application Leader 内部任务，视频环境还需通过 `FFMPEG_PATH` 提供可执行文件。默认缩略图最长边 480、图片代理最长边 1920、视频代理最大宽度 1280；转换期间按 `HEARTBEAT_SECONDS` 续租，数据库回写继续使用 version + owner + attempt fencing。审核列表返回 `thumbnail` 和 `mediaDerivationStatus`，版本详情返回完整派生文件角色及同名状态；前端只能优先使用真实 `proxy_media`，代理加载失败时回退主 `review_media`。

> 升级到 `20260821_16` 若返回 `SG_SHOT_SEQUENCE_NOT_CONTIGUOUS`，表示旧数据仍不是场内连续编号。必须先备份并在克隆库核对镜头、任务、版本、文件和实际 NAS 目录，再通过受控场内重排与目录迁移治理；禁止直接 `stamp`、手改 `alembic_version` 或只改数据库编号绕过物理目录。

## 6. 数据表契约

### 6.1 `sg_project`

项目主表。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `project_id` | bigint | 是 | 主键 |
| `project_code` | varchar(12) | 是 | 项目代号及产出文件前缀，保存规范化大写值，例如 `LCFR` |
| `project_name` | varchar(200) | 是 | 项目名称 |
| `project_type` | varchar(50) | 是 | 项目类型代码，MVP 固定为 `ai_short_film` |
| `project_description` | text | 否 | 项目描述 |
| `aspect_ratio` | varchar(20) | 是 | 画幅，默认 `16:9` |
| `planned_duration_ms` | bigint | 否 | 计划总时长，整数毫秒 |
| `delivery_date` | date | 否 | 交付日期 |
| `project_status` | varchar(20) | 是 | 项目状态 |
| `current_phase` | varchar(50) | 是 | 当前阶段代码，默认 `planning` |
| 通用审计字段 |  | 是 | 见 5.2 |

项目状态：

| 代码 | 中文 |
| --- | --- |
| `preparing` | 筹备中 |
| `active` | 进行中 |
| `completed` | 已完成 |
| `archived` | 已归档 |

约束：

- `project_code` 只允许 2—12 位大写 ASCII 字母或数字，在 `project_status <> 'archived' AND del_flag = '0'` 的记录中大小写不敏感唯一。
- `project_code` 同时是业务文件名前缀；不再维护可与其漂移的第二个 `file_prefix` 业务字段。若从 v0.4 草案或历史数据迁移，必须先验证二者一致，再迁移到 `project_code`。
- 系统可以根据项目中文名称提供首字母建议，但创建人必须确认并保存，上传时不得临时重新推导。
- `project_type` 使用稳定代码；MVP 只接受 `ai_short_film`，中文显示和 NAS 目录快照为“AI影视短片”。
- `aspect_ratio` 只允许 `16:9`、`21:9`、`2.39:1`、`9:16`、`1:1`。
- `project_status` 只允许 `preparing`、`active`、`completed`、`archived`；`current_phase` 只允许第 7.6 节代码。
- `planned_duration_ms >= 0`。
- 创建项目时必须在同一数据库事务中创建项目、至少一名项目管理人成员、唯一项目存储绑定和项目目录初始化操作。
- 只有 `sg_project_storage.storage_status = 'ready'` 的项目可以创建正式业务数据或提交版本；初始化中和失败状态只允许查询、重试初始化或受控撤销。
- 项目统计字段不直接存储，镜头总数、完成数、待审核数等由查询聚合。

### 6.2 `sg_project_member`

项目成员与项目内角色。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `project_id` | bigint | 是 | 关联 `sg_project` |
| `user_id` | bigint | 是 | 关联 `sys_user.user_id` |
| `project_role` | varchar(20) | 是 | 项目角色 |
| `producer_code` | varchar(12) | 条件必填 | 制作人文件名缩写，例如 `YJF` |
| `member_status` | varchar(20) | 是 | `active` 或 `removed`，默认 `active` |
| `joined_time` | timestamp(0) | 是 | 加入时间 |
| `removed_by` | bigint | 条件必填 | 软移除操作用户；仅 `removed` 时存在 |
| `removed_time` | timestamp(0) | 条件必填 | 软移除时间；仅 `removed` 时存在 |
| `create_by` | varchar(64) | 是 | 创建账号 |
| `create_time` | timestamp(0) | 是 | 创建时间 |

主键：

```text
(project_id, user_id)
```

MVP 项目角色：

| 代码 | 中文 | 说明 |
| --- | --- | --- |
| `director` | 项目管理人 | 项目管理、任务分配、审核、锁版 |
| `creator` | 制作人员 | 执行任务、查看 open 问题、逐条说明处理方式并提交版本 |

规则：

- 用户必须处于 `sys_user.status = '0'` 且 `del_flag = '0'`。
- 可被分配制作任务的成员必须设置 2—12 位大写 ASCII 字母或数字 `producer_code`；同一项目内不允许重复。
- 系统可以根据成员姓名提供首字母建议，但必须由项目管理人或管理员确认并保存；成员改名不能改变历史版本文件名。
- 平台管理员不是项目角色；是否绕过成员限制由平台权限决定。
- 一个项目始终至少保留一名 `director`。
- 不允许移除最后一名活动项目管理人。
- 普通成员接口只做软移除：将 `member_status` 改为 `removed` 并记录 `removed_by`、`removed_time`；不得物理删除成员关系或破坏历史任务外键。
- 项目范围、成员列表、总监计数和任务委派候选只认 `member_status = 'active'` 的成员。
- 重新添加已移除用户时复用原 `(project_id, user_id)` 关系，清空移除字段并恢复为 `active`；活动成员重复添加仍返回冲突。
- 旧版数据库结构无法表达软移除状态；存在 `removed` 成员时，成员生命周期迁移必须拒绝降级，禁止静默恢复访问。
- MVP 不创建 `client` 项目角色。

### 6.2.1 `sg_managed_user_role`

Shot Grid 对平台 `sys_user_role` 增量的来源标记。该表不是第三层业务角色，也不保存项目权限；它只证明某一条平台角色关系由 Shot Grid 首次创建并允许在满足条件时由 Shot Grid 撤回。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `user_id` | bigint | 是 | 复合主键；对应 `sys_user_role.user_id` |
| `role_id` | bigint | 是 | 复合主键；对应 `sys_user_role.role_id` |
| `create_by` | varchar(64) | 是 | 创建来源标记的操作账号，默认空字符串 |
| `create_time` | timestamp(0) | 是 | 创建来源标记时间 |

约束与所有权规则：

- 主键为 `(user_id, role_id)`；同一字段组以复合外键引用 `sys_user_role(user_id, role_id)` 并使用 `ON DELETE CASCADE`，先删除受管平台角色关系时来源标记随之删除，不存在孤立来源行。
- 只有 Shot Grid 在同一事务中新建对应 `sys_user_role` 时才创建来源标记。若平台角色关系已存在而来源标记不存在，专用服务只复用该外部关系，不补写标记、不取得撤回权。
- 依赖数量不保存为可漂移计数器；每次同步都直接查询目标用户全部 `member_status='active'` 的 `sg_project_member.project_role`。查询不按项目状态过滤，因此归档项目仍计入历史只读依赖。
- 只有来源标记存在、对应 `sys_user_role` 仍一致且活动项目依赖为零时，才能在同一事务中删除该一条平台角色关系和来源标记。无标记关系、其他角色和其他业务来源的关系一律保留。
- 表不保存项目 ID、依赖计数、代理主键、角色键快照或来源类型；所有权只由复合来源行表达，依赖事实只由活动项目成员关系表达。
- PostgreSQL 迁移 `20260818_12`、初始化 SQL、SQLAlchemy DO 和 schema 注册保持上述结构一致；迁移只建来源表，不自动创建或猜测两个平台角色包。

### 6.3 `sg_episode`

集主表。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `episode_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `episode_no` | integer | 是 | 集号，镜头业务文件名格式化为 `EP001` |
| `storage_dir_name` | varchar(32) | 是 | NAS 集目录快照，例如 `EP01` |
| `episode_name` | varchar(200) | 否 | 集名称 |
| `description` | text | 否 | 集说明 |
| `sort_order` | integer | 是 | 项目内排序 |
| `lifecycle_status` | varchar(20) | 是 | `active` 或 `archived` |
| 通用审计字段 |  | 是 | 见 5.2 |

约束：

- `episode_no > 0`。
- `(project_id, episode_no)` 在 `del_flag='0'` 的记录中唯一；业务归档仍占用原集号，避免历史 NAS 路径被新集复用。
- 镜头业务文件名中的集号由 `episode_no` 左侧补零至至少 3 位并增加 `EP` 前缀，不在数据库重复保存 `EP001` 字符串。
- `storage_dir_name` 创建时由后端按 `EP{episode_no:至少2位}` 生成并保持不可变；NAS 目录示例 `EP01` 与业务文件名集代码 `EP001` 是两个明确概念。
- 集存在未归档场次时不能直接归档。

### 6.4 `sg_scene`

场次主表。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `scene_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `episode_id` | bigint | 是 | 所属集 |
| `scene_no` | integer | 是 | 集内场次号；正片场次从 1 开始，“序”固定为 0，文件名格式化为 `000` |
| `scene_name` | varchar(200) | 否 | 场次名称 |
| `description` | text | 否 | 场次描述 |
| `sort_order` | integer | 是 | 集内排序 |
| `lifecycle_status` | varchar(20) | 是 | `active` 或 `archived` |
| 通用审计字段 |  | 是 | 见 5.2 |

约束：

- `scene_no >= 0`；`0` 仅用于“序”，规范名称为“序”，API 派生代码为 `000`。
- `(episode_id, scene_no)` 在 `del_flag='0'` 的记录中唯一；业务归档仍占用原场次号，避免历史层级和路径产生歧义。
- `episode_id` 必须属于同一个 `project_id`。
- API 派生 `sceneCode = sceneNo 左侧补零至至少 3 位`。
- `(episode_id, sort_order)` 不强制唯一，但必须稳定排序。
- 场次存在未归档镜头时不能直接归档，除非明确执行级联归档方案。

### 6.5 `sg_shot`

镜头主表。状态、当前环节、负责人、最新版本和缩略图默认由任务与版本聚合，不作为多个可写事实字段重复保存。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `shot_id` | bigint | 是 | 稳定内部主键；不展示为镜头号，不参与 NAS 路径生成 |
| `project_id` | bigint | 是 | 所属项目，用于权限和高频查询 |
| `episode_id` | bigint | 是 | 所属集，用于目录唯一性和高频查询 |
| `scene_id` | bigint | 是 | 所属场次 |
| `shot_no` | integer | 是 | 场内连续镜序；第 1 镜派生 `0001`，第 2 镜派生 `0002` |
| `storage_dir_name` | varchar(32) | 否 | NAS 镜头目录快照；开始制作时才冻结为 `001_0001` |
| `duration_ms` | bigint | 是 | 镜头时长，整数毫秒 |
| `shot_size` | varchar(40) | 否 | 景别 |
| `camera_position` | varchar(100) | 否 | 机位 |
| `camera_movement` | varchar(100) | 否 | 运镜 |
| `focal_length` | varchar(50) | 否 | 焦段原始文本，例如 `135`、`35/25`、`24/18` |
| `description` | text | 是 | 镜头描述 |
| `dialogue` | text | 否 | 台词 |
| `sound_effect` | text | 否 | 音效说明 |
| `color_reference` | text | 否 | 色调参考说明，不保存临时文件 URL |
| `sort_order` | integer | 是 | 场内稳定排序键；Excel 导入和业务重排按 10 的倍数生成，业务界面不直接展示或编辑 |
| `lifecycle_status` | varchar(20) | 是 | `active` 或 `archived` |
| 通用审计字段 |  | 是 | 见 5.2 |

2026-08-28 编号规则变更：`shotCode` 为至少四位数字，`0001` 对应整数 `shot_no=1`，超过四位不截断。只修改新编号生成、模板及输入输出契约；不迁移旧记录、不重命名已冻结目录或已有业务文件。任务和文件的历史名称保持原样，读路径继续使用冻结快照。版本发布路径校验必须同时识别新数字目录（如 `000_0001`）与既有 S 前缀冻结目录（如 `001_S001`）；不得因编号展示变化拒绝合法发布，也不得放宽相对路径层级、临时文件归属、路径越界或禁止覆盖校验。

约束：

- `shot_no > 0`。
- `(scene_id, shot_no)` 在 `del_flag='0'` 的活动记录中唯一；同场活动镜头必须连续为 `1..N`，每个场次都重新从 `0001` 开始。符合安全删除条件的镜头设置 `del_flag='2'` 后释放编号，历史身份继续由不可复用的 `shot_id` 和审计记录追溯。
- API 派生 `shotCode = "S" + shotNo 左侧补零至至少 3 位`。
- `duration_ms >= 0`。
- `focal_length` 去除首尾空格后原样保存或为空，不把 `35/25` 等组合焦段强制换算为单一数值。
- `scene_id` 必须属于同一个 `project_id`。
- `episode_id`、`scene_id` 和 `project_id` 必须属于同一层级，建议使用组合外键保证一致。
- 新建和导入镜头的 `storage_dir_name` 为空。镜头任务开始时才按 `{scene_no:至少3位}_{shot_no:至少4位}` 冻结名称并投递 Outbox；`shot_id` 不嵌入路径。
- 排序只允许影响范围内全部镜头均未开始制作；已分配但仍为 `not_started` 可以排序，任一镜头为 `preparing/in_progress/pending_review/revision/completed` 或存在版本/文件时整个动作失败。
- 删除后必须保持场内活动镜头连续。服务端从最早删除位置到场尾重查与排序相同的制作门禁；受影响区间存在 `storage_dir_name` 时以 `SG_SHOT_DELETE_DIRECTORY_EXISTS` 拒绝，禁止隐式改名。通过后目标镜头、其 `not_started` 任务及剩余镜头重编号在同一事务提交。
- 镜头响应中的 `status`、`currentStage`、`assignee`、`latestVersion` 和 `thumbnail` 是只读聚合字段。
- 镜头列表和详情响应派生 `sequencePosition`：在同一场次、同一生命周期内按 `(sort_order, shot_no, shot_id)` 稳定排序后从 1 开始计数。筛选或分页不得改变该位置。

#### 6.5.1 界面镜头表字段映射

业务界面可以展示以下 20 个业务字段。它们不是 Excel 导入模板的固定列：数据库只保存镜头自身事实，任务、版本、审核和资产关系产生的展示值不得反写为重复事实字段。当前 Excel 导入模板以第 14.1 节确认的 A:O 15 列为准，且不含制作人。

| 顺序 | 表头 | API 字段 | 数据来源 | 编辑方式 |
| --- | --- | --- | --- | --- |
| 1 | 集 | `episodeNo`、`episodeCode` | `sg_episode`，通过场次关联 | 修改镜头所属场次 |
| 2 | 场次 | `sceneNo`、`sceneName` | `sg_scene`，通过 `scene_id` 关联 | 修改镜头所属场次 |
| 3 | 本场第 N 镜 | `sequencePosition` | 与 `shotNo` 同义，均由同场稳定顺序派生 | 单场表格拖拽；编辑表单只读 |
| 4 | 镜序代码 | `shotNo`、`shotCode` | `sg_shot.shot_no`；第 N 镜必为 `{N:04d}` | 不单独编辑，随场内顺序自动同步 |
| 5 | 时长(s) | `durationMs` | `sg_shot.duration_ms`，前端换算为秒显示 | 可编辑，后端保存整数毫秒 |
| 6 | 制作人 | `assignee` | 镜头任务的制作人名单和 `sys_user` | 通过任务分配动作修改 |
| 7 | 镜头缩略图 | `thumbnail` | 最新版本中 `file_role = 'thumbnail'` 的平台文件 | 只读 |
| 8 | 制作内容描述 | `description` | `sg_shot.description` | 可编辑 |
| 9 | 景别 | `shotSize` | `sg_shot.shot_size` | 可编辑 |
| 10 | 机位 | `cameraPosition` | `sg_shot.camera_position` | 可编辑 |
| 11 | 镜头运动 | `cameraMovement` | `sg_shot.camera_movement` | 可编辑 |
| 12 | 焦段(mm) | `focalLength` | `sg_shot.focal_length` | 可编辑，按文本保存 |
| 13 | 场景 | `environmentAssets` | `sg_shot_asset` 关联的 `Environment` 资产 | 通过镜头资产关系修改 |
| 14 | 角色 | `characterAssets` | `sg_shot_asset` 关联的 `Character` 资产 | 通过镜头资产关系修改 |
| 15 | 台词/对白 | `dialogue` | `sg_shot.dialogue` | 可编辑 |
| 16 | 音效 | `soundEffect` | `sg_shot.sound_effect` | 可编辑 |
| 17 | 色调参考 | `colorReference` | `sg_shot.color_reference` | 可编辑；参考图片另走文件关系 |
| 18 | 备注 | `remark` | 通用审计字段 `remark` | 可编辑 |
| 19 | 当前最新反馈 | `latestFeedback` | 当前任务最近一条 open 修改问题；没有 open 问题时为空 | 只读 |
| 20 | 镜头状态 | `status` | 按第 7.1 节从唯一任务和版本聚合 | 只读 |

补充规则：

- “场内镜头位置”是面向用户的连续序位，不是 `shot_id`、Excel 行号、版本号或内部 `sortOrder`。界面统一显示“本场第 N 镜”。
- 业务前端写入 `sequencePosition`，服务端在项目行锁和场内镜头行锁内统一重排内部 `sort_order`；兼容客户端可以继续提交 `sortOrder`，但两者不得同时出现。
- “集”和“场次”是父级业务实体；“场景”和“角色”是镜头关联的资产分类，不能共用数据库字段。
- `durationSec` 接受最多三位小数，后端使用十进制定点运算换算为 `duration_ms`，不得通过二进制浮点直接计算。
- “制作人”不存在直接的 `sg_shot.assignee_user_id`；显示镜头唯一视频任务的全部制作人。
- “当前最新版本”按镜头唯一任务中的 `version_no DESC` 确定。
- “当前最新反馈”从任务全部版本关联的 open 修改问题中按 `create_time DESC, note_id DESC` 取一条，并返回来源版本摘要；没有 open 问题时返回 `null`。完整问题列表必须走独立接口。
- 缩略图只取当前最新版本中 `file_role = 'thumbnail'` 且按 `sort_order ASC, file_id ASC` 排序的首个文件；`is_primary` 只用于 `review_media`，不用于缩略图。当前版本没有缩略图时返回 `null`，不得静默回退到旧版本图片。
- 缩略图返回稳定 `fileId` 和 Shot Grid 专用授权访问地址，不保存 Blob URL、本机路径或未经授权的公开 URL；访问时仍按第 17 节实时校验项目、任务和平台文件 deny 决策。

### 6.6 `sg_asset`

资产主表。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `asset_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `asset_name` | varchar(200) | 是 | 资产名称 |
| `asset_name_key` | varchar(200) | 是 | 统一空白、全半角和大小写后的匹配唯一键，不向前端展示 |
| `asset_type` | varchar(20) | 是 | 资产类型 |
| `storage_dir_name` | varchar(240) | 是 | NAS 资产子目录名快照 |
| `storage_path_key` | varchar(500) | 是 | 项目内规范化路径唯一键，不向前端展示 |
| `description` | text | 否 | 资产说明 |
| `sort_order` | integer | 是 | 项目内排序 |
| `lifecycle_status` | varchar(20) | 是 | `active` 或 `archived` |
| 通用审计字段 |  | 是 | 见 5.2 |

资产类型：

| 代码 | 中文 |
| --- | --- |
| `Character` | 角色 |
| `Environment` | 场景 |
| `Prop` | 道具 |

规则：

- MVP 只允许 `Character`、`Environment`、`Prop`，不接受 `other` 或任意自定义类型。
- 将来扩展类型时必须同步数据库约束、后端枚举/校验、字典、导入映射、目录与文件命名测试；不能只在字典管理中增加显示值。
- `asset_name_key` 必须由后端统一算法生成，手工创建和 Excel 导入共用同一实现；前端不得自行提交该值。
- 资产创建时按 Windows/SMB 安全规则生成并确认 `storage_dir_name`；`asset_type` 和目录快照创建后不可普通修改；`asset_name` 可通过资产编辑纠错，规范键同步更新并校验同项目同类型活动资产名称唯一。目录快照始终保留，不随改名迁移。
- 制作分项、任务描述、状态、制作人、缩略图、最新版本和批准版本来自 `sg_asset_item` 及其唯一任务；资产完成状态按全部活动制作分项聚合。
- 制作分项 `thumbnail` 只取其当前最新版本的首个 `file_role=thumbnail` 文件；最新版本没有缩略图时返回 `null`，不得回退旧版本。资产父级 `thumbnail` 按活动制作分项 `(sort_order, asset_item_id)` 升序选择第一张非空缩略图，保证列表、详情和不同前端视图的代表图一致。
- 资产列表的表格视图使用 Element Plus 原生树形懒加载（`lazy/load/row-key/tree-props`），父行为资产、子行为其活动制作分项；分页数量、筛选和批量选择仍以父资产为单位。子行不改变父资产的服务端聚合状态，不把某个分项状态作为整资产状态。
- 首次展开通过现有鉴权 `GET /shot-grid/projects/{projectId}/assets/{assetId}/items` 获取 `data: ShotGridAssetItemModel[]`，保留 `shotgrid:asset:query` 和项目访问依赖；前端过滤 `lifecycleStatus=active` 并按 `sortOrder/assetItemId` 排序，归档历史从详情查看。此变更不新增后端接口或数据库字段。
- 树节点键分别为 `asset:{projectId}:{assetId}` 和 `item:{projectId}:{assetItemId}`；`tree-props` 声明 `children/hasChildren`，并使用 `checkStrictly=true`。标准选择列只允许父资产进入原有批量业务链，分项行不能误传为资产或自动联动勾选。
- 子行展示自身 `productionItem/description/thumbnail/task/assetStatus/latestVersion`；制作人优先使用平台 `userName`，无任务为未分配。操作列按分项 `allowedActions` 与平台权限交集提供开始任务、分配/改派任务、编辑分项、删除分项和分项详情。写操作先重读原资产详情并冻结目标及锁版本，复用原表单和确认流程；开工仍逐分项提交三份锁版本。详情入口打开原资产抽屉并定位对应分项。
- 镜头、父资产及制作分项的操作列统一使用 `TableActionButton` 的 `element-palette` 和 `round=false`，复用 `ElButton size="small"` 的交互契约并显示图标、中文文字及 aria-label。确认开工绿色实底，分配和排期蓝色实底，改派与编辑警告色，详情蓝色朴素，删除危险色；支持明暗主题、加载、禁用和换行。资产父行展示服务端 assetStatus 聚合状态，下方保留 itemStatusCounts 分项计数；子行展示自己的 assetStatus。未分配分项优先分配，缺少排期优先设置排期，已排期待开工优先确认开工；前期编辑作为辅助动作，删除置后。所有按钮继续按现有平台权限和服务端 allowedActions 交集显示，列表与排期视图复用动作定义，不扩大父子权限；父资产不能直接整体开工。资产操作列 480px，镜头操作列 420px。该调整不改 API、数据库状态及事务契约。
- 制作人以主文字显示，无负责人时弱化；状态使用统一的七色主题变量和 `ElTag size="small" effect="light" round`，父资产计数与子分项、镜头同状态同色，目录失败另外显示红色异常标签。明亮模式为淡底深字，暗黑模式为深底亮字；状态名称和数量始终保留。资产状态列宽度为 200px，优先同排，空间不足时换行。
- `productionItem` 为空或全空白且允许 `assetItem.edit` 时，“补齐制作分项”替代“编辑分项”；可选说明、备注、缩略图及版本不属于该完整性门禁。保存后刷新父资产和已加载子分支，不修改其他分项；项目或查询切换使旧请求和回调失效。
- 资产删除沿用 `asset.archive` 及现有单个/批量删除接口；阻断查询涵盖全部 `del_flag='0'` 分项（含 `archived`），不能仅检查活动分项。任一任务状态不为 `not_started`、任一分项有版本或任务存在非 `committed` 提交时，父资产不可删除；无镜头引用及原权限、项目/存储状态要求继续有效。写事务使用项目→资产→分项/任务锁并再次复核，全部未开工时只软删除活动分项、其未开始任务与父资产，保留归档历史。分项进入 `preparing` 即计为开工，其自身删除也被禁止。
- 镜头行“分配任务/改派任务”复用既有分配 API 和 `ShotAssignDialog`；点击后重读镜头详情并核验 `task.assign`，首次分配不携带任务锁号，改派提交当前 `taskLockVersion`；不新增权限、接口或数据库字段。
- 表格“说明”按层级展示当前主数据：父行读取 `sg_asset.description`；子行隐藏资产描述，只展示自身 `sg_asset_item.description`，标为“分项补充要求”，没有补充要求时显示“—”。父字段为空显示“暂无资产描述”，不推断或回填。导入预览与详情卡片仍组合展示资产描述和分项补充要求，完全相同的可见文本只展示一次；隐藏仅作用于列表，不影响任务、分配、开工和审核的完整制作信息，不改写任务 `requirements` 或版本快照。长文本使用 `ElText.line-clamp=3`，实际溢出时提供明确的展开/收起按钮；分项数归入父名称，版本归入子缩略图，父行显示分项状态计数，不再同时重复聚合状态标签。父资产全部可用操作以 `ElButton` 直接展示，不再使用“更多”下拉菜单；仍复用原动作、权限和确认流程，按钮可换行排列。
- 懒加载失败必须呈现错误，不能伪装成零个分项；可重试错误提供“重试分项”，权限错误不自动重试。人工刷新失效成功缓存并重新读取已展开分项；后台轮询等待当前分项请求完成，再通过公开 `updateKeyChildren` 刷新已加载分支，保留有效勾选、展开、滚动和图片预览；原空分支新增分项时才重建懒加载入口。后台不反复请求失败分支，人工刷新可重新尝试。项目、筛选、分页变化或卸载必须取消旧请求、清除旧树上下文，迟到响应不得调用失效表格的 `resolve`。
- 资产与制作分项响应分别携带后端计算的 `allowedActions`。动作集合必须同时满足平台权限、项目访问/角色、项目非 `completed/archived`、项目存储 `ready`、资源活动状态以及任务/版本约束；前端不得自行合成。
- 资产列表与详情返回 `itemStatusCounts`，固定包含 `unassigned/not_started/preparing/in_progress/reviewing/revision/completed` 七个非负整数键，仅统计活动且未删除分项。父级状态按 `revision → reviewing → in_progress → preparing → unassigned → not_started` 聚合；至少有一个活动分项且全部完成才为 `completed`，无活动分项为 `unassigned`。父级 `task.start` 仅表示可进入分项选择，至少存在一个实际可开工分项才返回；真正 start 必须对选中分项任务提交，不能整资产开工。
- 资产详情普通刷新必须保留编辑草稿对应的父资产/分项快照与锁号，不能用新锁提交旧稿；409“刷新后重试”应显式关闭旧操作上下文、刷新详情并要求重新核对。开工后等待详情刷新结束，还须再次复核操作代次才能通知父列表，防止同ID往返接受迟到事件。
- 目录成功回写必须先锁项目，再锁目录操作及任务/存储行，与开工事务使用同一项目协调锁；等待后仍复核 owner + attempt fencing。该锁仅在 NAS I/O 结束后的短事务持有，保证共享目录完成与新分项开工交错时不会遗漏已开工分项。
- 参考图片使用平台文件引用，业务类型为 `shotgrid_asset_reference`。

#### 6.6.1 正式资产表头映射

| 顺序 | 表头 | API 字段 | 数据来源 | 编辑方式 |
| --- | --- | --- | --- | --- |
| 1 | 类型 | `assetType` | `sg_asset.asset_type` | 创建时选择，创建后普通编辑不可修改 |
| 2 | 名称 | `assetName` | `sg_asset.asset_name` | 创建时填写，可在编辑资产时纠错；已有目录及文件不改名 |
| 3 | 制作分项 | `productionItem` | `sg_asset_item.production_item` | 草稿可空；分配负责人前必须补齐 |
| 4 | 资产描述 | `description` | `sg_asset.description` | 全部分项未开工时可编辑；任一分项开工后只读 |
| 5 | 任务描述 | `taskDescription` | 当前制作分项唯一任务的 `requirements` | 通过任务分配或任务编辑动作修改 |
| 6 | 备注 | `remark` | 通用审计字段 `remark` | 可编辑 |
| 7 | 状态 | `status` | 当前制作分项唯一任务和版本聚合 | 只读 |
| 8 | 制作人 | `assignee` | 当前制作分项唯一任务和 `sys_user` | 通过任务分配动作修改；只允许一名主制作人 |

#### 6.6.2 `sg_asset_item`

资产制作分项表。一个资产可以包含多个制作分项，每个制作分项是独立分配、提交版本和审核的最小图片生产单元。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `asset_item_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目，用于权限和高频查询 |
| `asset_id` | bigint | 是 | 所属资产 |
| `production_item` | varchar(240) | 否 | 制作分项名称；允许以未分配草稿导入后补充，分配负责人前必填 |
| `production_item_key` | varchar(240) | 否 | 制作分项规范化匹配键，不向前端展示 |
| `description` | text | 否 | 制作分项描述 |
| `sort_order` | integer | 是 | 资产内稳定顺序，导入时按明细行生成 |
| `source_import_batch_id` | bigint | 否 | 来源资产导入批次；手工创建为空 |
| `source_row_no` | integer | 否 | 来源 Sheet 明细行号 |
| `import_row_key` | char(64) | 否 | 文件摘要、Sheet 和行号生成的来源行技术键，仅对相同字节工作簿稳定 |
| `lifecycle_status` | varchar(20) | 是 | `active` 或 `archived` |
| 通用审计字段 |  | 是 | 见 5.2 |

规则：

- 制作分项缺失时预检查返回警告而不是错误，正式提交仍创建 `sg_asset_item`，允许后续编辑补充。
- 空字符串或纯空白规范化为 `NULL`；数据库使用 `CHECK` 保证名称为空时规范键也为空，名称非空时规范键必填。
- `production_item` 有值时，`production_item_key` 必填；同一资产内活动制作分项名称大小写不敏感唯一。
- PostgreSQL 使用 `WHERE production_item_key IS NOT NULL AND lifecycle_status='active' AND del_flag='0'` 的部分唯一索引；未命名分项不参加名称唯一约束。
- 导入创建的分项必须保存 `import_row_key`，并在项目内建立非空部分唯一索引，用于阻止同一字节工作簿的同一来源行重复落库。
- `import_row_key` 由原文件 SHA-256、Sheet 和物理行号生成，只保证相同字节工作簿重试时稳定；工作簿重新保存后摘要会变化，尤其未命名分项仍可能被视为新来源行。当前 MVP 必须把这一点作为导入治理边界，长期跨文件幂等需在模板增加稳定 `rowUid` 或提供人工去重流程。
- 制作分项已有正式版本后不得普通修改；未产生版本时允许补充或纠正名称。
- 每个制作分项最多一个 `asset_image` 任务，任务只有一个 `assignee_user_id` 主制作人。
- 资产归档前必须先检查所有制作分项及其任务、版本和审核历史。

```sql
CHECK (
  (production_item IS NULL AND production_item_key IS NULL)
  OR
  (btrim(production_item) <> '' AND production_item_key IS NOT NULL)
)
```

### 6.7 `sg_shot_asset`

镜头与资产关系。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `project_id` | bigint | 是 | 项目 |
| `shot_id` | bigint | 是 | 镜头 |
| `asset_id` | bigint | 是 | 资产 |
| `usage_note` | varchar(500) | 否 | 使用说明 |
| `create_by` | varchar(64) | 是 | 创建账号 |
| `create_time` | timestamp(0) | 是 | 创建时间 |

主键：

```text
(shot_id, asset_id)
```

约束：

- 镜头和资产必须属于同一个项目。
- 通过组合外键或 Service 校验防止跨项目关联。

### 6.8 `sg_task`

任务主表。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `task_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `shot_id` | bigint | 条件必填 | 所属镜头 |
| `asset_item_id` | bigint | 条件必填 | 所属资产制作分项 |
| `task_name` | varchar(240) | 是 | 任务名称 |
| `task_kind` | varchar(20) | 是 | `shot_video` 或 `asset_image` |
| `assignee_user_id` | bigint | 是 | 负责人 |
| `task_status` | varchar(20) | 是 | 任务状态 |
| `priority` | varchar(10) | 是 | 优先级 |
| `due_date` | date | 否 | 兼容截止日期；填写预期范围时同步为结束日期，不限制提交 |
| `expected_start_time` | timestamp(0) without time zone | 否 | 管理员预期开始时间，仅供展示 |
| `expected_end_time` | timestamp(0) without time zone | 否 | 管理员预期结束时间，仅供展示 |
| `baseline_start_time` | timestamp(0) without time zone | 否 | 首次完整排期开始；冻结后不可修改 |
| `baseline_end_time` | timestamp(0) without time zone | 否 | 首次完整排期结束；冻结后不可修改 |
| `requirements` | text | 否 | 制作要求 |
| 通用审计字段 |  | 是 | 见 5.2 |

任务状态：

| 代码 | 中文 |
| --- | --- |
| `not_started` | 待开工 |
| `preparing` | 目录准备中 |
| `in_progress` | 制作中 |
| `pending_review` | 待审核 |
| `revision` | 待修改 |
| `completed` | 已完成 |

优先级：

| 代码 | 中文 |
| --- | --- |
| `high` | 高 |
| `normal` | 中 |
| `low` | 低 |
| `urgent` | 紧急 |

关键约束：

```sql
CHECK (
  (shot_id IS NOT NULL AND asset_item_id IS NULL AND task_kind = 'shot_video')
  OR
  (shot_id IS NULL AND asset_item_id IS NOT NULL AND task_kind = 'asset_image')
)
```

其他规则：

- 负责人必须是当前项目成员且账号有效。
- 负责人必须已设置当前项目唯一的 `producer_code`。
- 任务与目标对象必须属于同一个项目。
- 资产制作分项名称为空时只允许保存为未分配草稿；首次分配、改派、批量分配、开始任务和提交版本均失败关闭。
- 镜头或资产制作分项首次分配主制作人时创建任务；未分配的目标不提前创建空负责人任务。
- 每个镜头最多一个 `shot_video` 任务，每个资产制作分项最多一个 `asset_image` 任务，使用 PostgreSQL 部分唯一索引保证。
- `assignee_user_id` 保存兼容单人字段。镜头任务同时读取 `additional_assignee_ids`，两者共同构成同权制作人名单。
- 后续改派只更新现有任务负责人并记录操作日志，不创建第二个正式任务。
- 平台不执行图片或视频制作；任务仅承载制作要求、负责人、截止日期、上传版本和审核状态。
- `expected_start_time/expected_end_time` 是当前排期；首次完整排期同事务写入 `baseline_start_time/baseline_end_time`，以后只允许修改当前排期。当前与基线都不驱动任务状态机。
- 当前排期和基线均必须成对为空或成对有效，结束严格晚于开始；首版不提供把已有当前排期清空的动作。
- 当前排期结束时间变化时，`due_date` 同事务同步为结束日期，仅继续服务旧筛选/排序。

建议索引：

```sql
CREATE UNIQUE INDEX uk_sg_task_shot
ON sg_task(shot_id)
WHERE shot_id IS NOT NULL AND del_flag = '0';

CREATE UNIQUE INDEX uk_sg_task_asset_item
ON sg_task(asset_item_id)
WHERE asset_item_id IS NOT NULL AND del_flag = '0';
```

### 6.8.1 `sg_task_schedule_change`

任务排期结构化变更历史，只追加，不提供普通更新或删除 API。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `schedule_change_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 项目 ID |
| `task_id` | bigint | 是 | 任务 ID，与项目组成复合外键 |
| `operator_user_id` | bigint | 是 | 操作人用户 ID，用于稳定授权与幂等范围 |
| `from_start_time` | timestamp(0) without time zone | 否 | 修改前开始；初次排期时与结束同时为空 |
| `from_end_time` | timestamp(0) without time zone | 否 | 修改前结束 |
| `to_start_time` | timestamp(0) without time zone | 是 | 修改后开始 |
| `to_end_time` | timestamp(0) without time zone | 是 | 修改后结束 |
| `change_type` | varchar(20) | 是 | `initial/move/resize_start/resize_end/dialog`，由服务端规范化 |
| `operation_source` | varchar(20) | 是 | `start/swimlane/gantt/dialog` |
| `change_reason` | varchar(500) | 是 | 首次排期或改期原因 |
| `overlap_acknowledged` | boolean | 是 | 是否确认人员时间重叠 |
| `overlap_task_ids` | jsonb | 是 | 当次确认的冲突任务 ID 有序快照，默认空数组 |
| `task_lock_version_before` | integer | 是 | 修改前任务锁版本 |
| `task_lock_version_after` | integer | 是 | 修改后任务锁版本 |
| `idempotency_key` | varchar(128) | 是 | 命令幂等键 |
| `request_hash` | varchar(64) | 是 | 规范化命令 SHA-256 |
| `result_snapshot` | jsonb | 是 | 首次成功结果的安全快照，供原样重放 |
| `create_by` | varchar(64) | 是 | 操作账号 |
| `create_time` | timestamp(0) without time zone | 是 | 操作时间 |

约束与索引：

- 修改前时间成对为空或成对有效，修改后时间必须完整且结束严格晚于开始。
- `UNIQUE(task_id, operator_user_id, idempotency_key)`；相同键绑定不同命令返回幂等冲突。
- 任务和项目使用 `(task_id, project_id)` 复合外键，禁止跨项目历史。
- 查询索引为 `(project_id, task_id, create_time DESC, schedule_change_id DESC)` 和 `(project_id, create_time DESC)`。
- 项目永久删除在任务前显式删除该项目排期历史；普通业务生命周期不得删除或覆盖历史。

`SysOperLog` 继续保存平台统一操作审计；本表用于业务页面可查询的结构化时间历史，二者必须与任务改期同事务写入。迁移将已有完整当前排期复制为基线，但不创建本表记录，因为无法证明原操作人、原因和时间。

### 6.9 `sg_version`

提交版本主表。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `version_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `task_id` | bigint | 是 | 所属任务 |
| `submission_id` | bigint | 是 | 来源 `sg_version_submission`，一对一追溯 |
| `version_no` | integer | 是 | 任务范围内递增序号 |
| `version_status` | varchar(20) | 是 | 版本状态 |
| `changelog` | text | 是 | 修改说明 |
| `ai_params` | jsonb | 否 | AI 生成参数快照 |
| `submitted_by` | bigint | 是 | 提交用户 |
| `submitted_time` | timestamp(0) | 是 | 提交时间 |
| `generated_at_ms` | bigint | 是 | 服务端批次生成时间（Unix 毫秒），仅作元数据，不拼入新文件名 |
| `selected_candidate_id` | bigint | 否 | 本轮最佳候选；单候选由系统设置，多候选由审核人选择 |
| `selected_by` | bigint | 否 | 最近选择候选的审核用户；历史候选 01 回填可为空 |
| `selected_time` | timestamp(0) | 否 | 最近选择候选时间 |
| `lock_version` | integer | 是 | 审核并发控制 |

返回时派生：

```text
versionNumber = "V" + versionNo 左侧补零至至少 3 位
```

版本状态：

| 代码 | 中文 |
| --- | --- |
| `pending_review` | 待审核 |
| `rejected` | 已退回 |
| `final` | 最终版 |

约束：

- `UNIQUE(task_id, version_no)`。
- `UNIQUE(submission_id)`，一个提交最多形成一个正式版本。
- `version_no > 0`。
- 版本和任务必须属于同一个项目。
- 同一任务最多一个 `final`，通过 PostgreSQL 部分唯一索引保证。
- 创建后不可修改所属任务、序号、提交人、提交时间和已绑定文件。
- AI 参数是提交时快照，不随系统模型配置变化。
- 新版本号由后端在事务和行锁下分配，前端不计算。
- `generated_at_ms` 由后端生成，客户端不得传入或覆盖。
- 一个 `sg_version` 表示一个 V001/V002 审核与返修轮次，不表示单个候选文件；候选数量不参与版本计数。
- 单候选新提交轮次在正式版本事务内直接设置 `selected_candidate_id` 和主审核文件，`selected_by/selected_time` 保持为空且不写选择历史；多候选新轮次初始为空，审核人必须通过候选选择命令设置后，才能保存问题草稿、确认通过或退回。
- `selected_candidate_id` 必须引用同一 `version_id` 的候选。候选切换和版本 `lock_version + 1` 在同一事务完成。
- 镜头与资产只读投影使用统一“展示候选”：`selected_candidate_id` 非空时取该候选，否则按 `sort_order,candidate_no,candidate_id` 取首个候选。审核媒体业务文件名、缩略图和代理媒体都绑定该展示候选；多候选 `pending_review` 且尚未选择最佳候选是合法状态，不得返回 `SG_INVALID_STATE_TRANSITION`，也不得让资产缩略图退化为空。

建议索引：

```sql
CREATE UNIQUE INDEX uk_sg_version_task_final
ON sg_version(task_id)
WHERE version_status = 'final';
```

#### 6.9.1 `sg_version_candidate`

版本轮次内不可变的候选作品。候选展示号由 `version_no + candidate_no` 组成，例如 `V001_02`。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `candidate_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `version_id` | bigint | 是 | 所属版本轮次 |
| `submission_file_id` | bigint | 是 | 来源候选提交文件，一对一 |
| `candidate_no` | integer | 是 | 轮次内从 1 连续递增的小编号 |
| `candidate_note` | varchar(500) | 否 | 制作人对该候选的简短说明 |
| `sort_order` | integer | 是 | 冻结展示顺序 |
| `create_by` / `create_time` |  | 是 | 创建审计 |

约束：`UNIQUE(version_id,candidate_no)`、`UNIQUE(submission_file_id)`、`candidate_no>0`。一个轮次至少一个候选；正式版本事务必须按提交命令稳定顺序一次性创建全部候选，不允许后补候选或删除候选。历史版本统一回填候选 01，但不重命名既有 NAS 文件。

#### 6.9.2 `sg_final_delivery`

审核通过后的数据库真相和 NAS 异步交付 Outbox。每个最终版本最多一行；候选源文件保持原位，不改名、不覆盖。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `final_delivery_id` | bigint | 是 | 主键 |
| `project_id/task_id/version_id/candidate_id` | bigint | 是 | 最终版本及其最佳候选；项目、任务、版本必须一致 |
| `source_file_id` | varchar(36) | 是 | 最佳候选的平台文件身份 |
| `business_file_name` | varchar(255) | 是 | 最终文件沿用的不可变业务文件名 |
| `source_nas_relative_path` | varchar(1200) | 是 | 已发布候选源文件相对项目根路径 |
| `final_nas_relative_path` | varchar(1200) | 是 | `{源文件父目录}/FINAL/{businessFileName}` |
| `manifest_nas_relative_path` | varchar(1200) | 是 | `{源文件父目录}/FINAL/FINAL.json` |
| `source_sha256/source_file_size` | char(64)/bigint | 是 | 审核事务冻结的源内容身份 |
| `delivery_status` | varchar(20) | 是 | `pending/publishing/published/failed` |
| `attempt_count/lease_owner/lease_until` |  | 是/否 | Worker 租约与 owner + attempt fencing |
| `last_error_key/last_error_message` | varchar | 否 | 仅失败态保存的安全错误 |
| `publish_mode` | varchar(20) | 否 | 成功时为 `hardlink/copied/reused` |
| `approved_by/approved_time` |  | 是 | 审核通过身份和时间 |
| `published_time` | timestamp(0) | 否 | NAS 文件和清单均完成后的时间 |

约束与执行语义：

- `UNIQUE(version_id)`，并通过候选复合外键保证候选属于该版本；同一任务最终版本唯一性继续由 `sg_version` 的部分唯一索引保证。
- `approve` 在审核事务中冻结上述字段并写入 `pending`；审核接口不访问 NAS。
- Worker 按 `project → task → version → final_delivery` 锁序领取，使用有期限租约、`FOR UPDATE SKIP LOCKED` 和 owner + attempt fencing；领取、NAS I/O、结果回写必须是短事务、事务外 I/O、短事务。
- 目标固定是源文件同级 `FINAL/`，优先建立硬链接；文件系统不支持时复制到 attempt 唯一临时文件，重新校验摘要和大小后无覆盖原子发布。
- `FINAL.json` 至少记录版本、候选、业务文件名、源/最终相对路径、摘要、大小、审核人和审核时间，不记录 UNC 绝对路径、凭据或密钥。
- 文件与清单全部成功后才可写 `published`。同路径已有相同内容可重用，不同内容或不同清单返回不可重试冲突；源文件内容变化失败关闭。

### 6.10 `sg_version_file`

版本文件用途关系。它补充 `sys_file_reference` 无法表达的“文件用途、主文件和顺序”，但不能替代平台文件业务引用。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `version_id` | bigint | 是 | 所属版本 |
| `candidate_id` | bigint | 是 | 所属版本候选，且必须与 `version_id` 一致 |
| `file_id` | varchar(36) | 是 | 关联 `sys_file_info.file_id` |
| `file_role` | varchar(30) | 是 | 文件用途 |
| `business_file_name` | varchar(255) | 是 | 按 Shot Grid 规则生成的展示和下载文件名 |
| `nas_relative_path` | varchar(1200) | 条件必填 | 相对项目根目录的 NAS 文件路径；主审核文件必须填写 |
| `nas_sha256` | char(64) | 条件必填 | NAS 文件摘要；主审核文件必须填写 |
| `nas_file_size` | bigint | 条件必填 | NAS 文件字节数；主审核文件必须填写 |
| `published_time` | timestamp(0) | 条件必填 | NAS 发布完成时间 |
| `is_primary` | char(1) | 是 | 是否主文件：`1` 是、`0` 否 |
| `sort_order` | integer | 是 | 展示顺序 |
| `create_by` | varchar(64) | 是 | 创建账号 |
| `create_time` | timestamp(0) | 是 | 创建时间 |

文件用途：

| 代码 | 说明 |
| --- | --- |
| `review_media` | 主审核图片或视频 |
| `thumbnail` | 缩略图 |
| `proxy_media` | 网页审核代理 |
| `source_original` | 原始生成或制作文件 |
| `source_repaired` | 修复后文件 |
| `first_frame` | 首帧 |
| `last_frame` | 尾帧 |
| `reference` | 参考媒体 |

主键：

```text
(version_id, file_id, file_role)
```

规则：

- `is_primary` 只允许 `0` 或 `1`。
- 每个候选恰好一个 `is_primary='1' AND file_role='review_media'`；部分唯一索引以 `candidate_id` 为边界。
- `is_primary='1'` 时 `file_role` 必须为 `review_media`，且 `nas_relative_path`、`nas_sha256`、`nas_file_size`、`published_time` 全部必填；`nas_file_size >= 0`。
- 每个候选的主 `review_media` 必须具有唯一且不可变的 `business_file_name`。
- 主 `review_media` 只有在 NAS 临时写入、摘要校验和原子改名完成后才能写入本表，因此本表不存在 `publishing` 半成品状态。
- 创建版本和 `sg_version_file`、`sys_file_reference` 必须处于同一事务。
- 对应业务引用使用：

```text
businessType = shotgrid_version_candidate
businessId   = candidateId 的字符串形式
```

- `sys_file_info.original_name` 保留用户上传时的原始名称，`stored_name` 和 `storage_key` 继续由平台文件服务管理；不得改写平台受保护文件。NAS 发布是以业务文件名生成的一份受控副本或同内容存储映射，不得反向修改平台 `storage_key`。
- 版本接口按候选分组返回文件；文件项至少包含 `{ candidateId, fileId, originalName, businessFileName, url, role, isPrimary }`，不返回 `storageKey`。
- 通用文件下载当前使用 `sys_file_info.original_name` 作为下载名。需要按 `business_file_name` 下载时，必须由 Shot Grid 授权下载接口复用底层流式能力并设置业务文件名，不能假设通用下载接口已经支持。

#### 6.10.1 主产出物业务文件命名

镜头视频：

```text
{projectCode}_EP{episodeNo:至少3位}_{sceneNo:至少3位}_{shotNo:至少4位}_{producerNickName}_V{versionNo:至少3位}_{candidateNo:至少2位}.{extension}
```

示例：

```text
WGZR_EP001_001_0001_YJF_V001_01.mp4
```

镜头业务文件名同时包含 `versionNo` 与 `candidateNo`；前者必须与 `sg_version.version_no`、`sg_version_submission.reserved_version_no` 和审核轮次一致，后者必须与 `sg_version_candidate.candidate_no` 一致。

资产图片：

```text
{projectCode}_Asset_{assetType}_{safeAssetName}_{safeProductionItem}_{producerNickName}_V{versionNo:至少3位}_{candidateNo:至少2位}.{extension}
```

示例：

```text
WGZR_Asset_Environment_动力舱室内_动力舱恐怖气氛主视角_YJF_V001_01.jpg
```

生成规则：

1. `projectCode` 取版本提交暂存时项目已保存的 `sg_project.project_code`。
2. `producerNickName` 取任务负责人当前平台用户的 `sys_user.nick_name`；任务分配、Excel 匹配和版本文件名生成均使用该昵称，Shot Grid 不再采集项目级制作人缩写。兼容响应中的 `producerCode` 也由该昵称派生。
3. 镜头文件只允许 `.mp4`、`.mov`；资产文件只允许 `.jpg`、`.png`。扩展名根据服务端校验后的真实文件类型确定并转为小写，不能只相信客户端文件名。
4. 镜头文件名中的 `episodeNo`、`sceneNo` 和 `versionNo` 左侧补零至至少 3 位，`shotNo` 至少 4 位，超过位数时保留全部数字；候选号 `candidateNo` 左侧补零至至少 2 位。资产文件名使用相同的版本号和候选号规则。
5. 新业务文件名不包含时间戳，以版本号、候选号及扩展名结尾。`generatedAtMs` 仍是服务端 Unix 毫秒批次生成时间元数据，与 `sg_version.generated_at_ms` 一致；同一轮全部候选共享该值。
6. `safeAssetName` 和 `safeProductionItem` 都使用 Unicode NFC 规范化，去除首尾空白，把控制字符和 `<>:"/\|?*` 替换为 `_`，合并连续空白或下划线；制作分项允许在导入时为空，但版本提交时规范化后为空必须拒绝。
7. `safeProductionItem` 取版本提交时任务所属 `sg_asset_item.production_item`，不允许上传者临时输入另一个值。
8. 文件名超过平台或文件系统安全长度时，在保留可辨识前缀的前提下按确定性规则缩短 `safeAssetName` 和 `safeProductionItem`，并追加规范化资产名称与制作分项组合的 SHA-256 前 10 位摘要；不得截断项目、类型、制作人昵称、版本或候选部分。
9. 各候选业务文件名在提交暂存事务内只生成一次并保持不可变。项目名、成员名、资产名、制作分项或命名规则后续修改不追改历史版本文件名；已有带时间戳的提交（包括失败重试）继续使用冻结的业务名和目标路径。
10. 同一 `X-Idempotency-Key` 重试必须返回第一次创建的版本轮次、候选小编号和业务文件名，不得生成新版本号、新候选号或新时间戳。

#### 6.10.2 NAS 目标路径

镜头主产出物：

```text
VIDEO\{episode.storage_dir_name}\{shot.storage_dir_name}\{business_file_name}
```

资产主产出物：

```text
ASSET\{asset.asset_type}\{asset.storage_dir_name}\{business_file_name}
```

- 数据库保存相对项目根目录的 `nas_relative_path`，完整 UNC 路径由 `sg_project_storage.project_path_snapshot` 安全拼接；不接受客户端传入完整目标路径。
- 每个 `sg_version_submission_file.temporary_relative_path` 位于自身目标文件同一目录，每次领取 attempt 使用包含 `submissionId/submissionFileId/attempt/random` 的唯一保留名称，保证最终原子发布不跨卷且不同候选、迟到 Worker 不复用同一临时文件。
- 正式和临时路径每次使用前都要重新解析并验证仍位于项目根目录内。
- NAS 目标已存在且摘要、大小均一致时视为幂等发布成功；任一不一致都禁止覆盖并返回 `SG_NAS_TARGET_CONTENT_CONFLICT`。

### 6.11 `sg_note`

跨版本修改问题主表。面向用户的正式名称是“修改问题（Review Issue）”；为兼容当前表名、权限码和部分 API，协议迁移期继续使用 `note/sg_note`，但其业务语义不再是聊天评论。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `note_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `version_id` | bigint | 是 | 问题首次提出时的来源版本，创建后不可变 |
| `reviewer_user_id` | bigint | 是 | 审核人 |
| `content` | text | 否 | 文字问题；与 `annotations` 至少一项有效 |
| `media_time_ms` | bigint | 否 | 视频时间点 |
| `annotations` | jsonb | 否 | 结构化批注数组 |
| `note_status` | varchar(20) | 是 | 处理状态 |
| `resolved_in_version_id` | bigint | 否 | 审核人确认问题已修复的后续版本 |
| `create_time` | timestamp(0) | 是 | 创建时间 |
| `update_time` | timestamp(0) | 是 | 更新时间 |

意见状态：

| 代码 | 中文 |
| --- | --- |
| `open` | 待处理 |
| `resolved` | 已解决 |

规则：

- 问题和来源版本必须属于同一个项目；只能在当前 `pending_review` 版本上创建，审核动作完成后不得补写问题。
- `content` 规范化后非空，或 `annotations.items` 至少包含一项有效标注；两者都为空时返回 `SG_ISSUE_CONTENT_REQUIRED`。
- 新问题统一为阻塞审核的 `open` 问题。旧字段 `is_mandatory` 不进入新产品契约；迁移期如暂时保留该列，新写入统一为 `1`，通过门禁不得再按该列筛选。
- `media_time_ms >= 0` 且不能超过已知媒体时长。
- 版本切换后必须以请求中的 `versionId` 为准重新校验。
- 已提交问题不保存整张 Canvas Data URL。
- 已提交问题正文、来源版本、时间点和批注不可覆盖。
- 新建时必须为 `open` 且 `resolved_in_version_id IS NULL`；只有后续版本的审核确认结果为 `resolved` 时，才能在同一事务改为 `resolved` 并写入该确认版本。
- 问题详情 API 为 open 问题返回派生字段 `pendingVersionId/pendingVersionNumber`：无确认时等于来源版本，最近一次确认是 `still_present` 时等于该确认版本；resolved 问题返回空。该字段只表达当前工作归属，不修改 `sg_note.version_id`。
- `resolved` 问题不可重新打开。后续版本如果出现相似问题，应创建绑定该后续版本的新问题，不能篡改旧问题。

#### 6.11.1 `sg_version_issue_response`

制作人随修订版本提交的逐条问题处理说明。响应先绑定版本提交；只有该提交达到 `committed` 后，才通过 `sg_version.submission_id` 成为对业务用户可见的版本处理记录，避免在版本尚未创建时保存可空或重复的 `version_id`。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `response_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `submission_id` | bigint | 是 | 所属 `sg_version_submission` |
| `note_id` | bigint | 是 | 被处理的 open 修改问题 |
| `response_text` | text | 是 | 本版如何处理该问题 |
| `responded_by` | bigint | 是 | 实际提交人 |
| `create_time` | timestamp(0) | 是 | 创建时间 |

- `UNIQUE(submission_id, note_id)`；同一新版本对同一问题只有一条处理说明。
- `response_text` 规范化后必须非空，限制 2000 字符并按纯文本输出。
- create 锁定任务后，提交中的问题集合必须与该任务当时全部 open 问题精确一致：不得缺少、重复、夹带已关闭问题或跨任务引用。
- 首版提交没有历史 open 问题，不创建处理说明；修订提交至少存在一条 open 问题并为其逐条创建记录。
- 处理说明与 `sg_version_submission` 在同一短事务创建；正式版本事务不复制记录，只通过一对一 `submission_id` 关联。
- 提交达到 `committed` 后处理说明不可编辑或覆盖；提交失败时只在提交恢复界面内部可见，不作为正式版本历史展示。

#### 6.11.2 `sg_issue_verification`

审核人在后续版本上对历史 open 问题作出的逐条确认记录。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `verification_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `note_id` | bigint | 是 | 被确认的修改问题 |
| `checked_version_id` | bigint | 是 | 实际检查问题的后续版本 |
| `verification_result` | varchar(20) | 是 | `resolved` 或 `still_present` |
| `comment` | varchar(1000) | 条件必填 | `still_present` 时必须说明未解决原因；`resolved` 时为空 |
| `reviewer_user_id` | bigint | 是 | 审核人 |
| `create_time` | timestamp(0) | 是 | 确认时间 |

- `UNIQUE(note_id, checked_version_id)`；同一问题在同一被审核版本上只能确认一次。
- 问题来源版本、确认版本必须属于同一任务和项目，且确认版本序号必须大于来源版本序号。
- 确认记录创建后不可编辑或覆盖。
- `resolved` 必须在同一事务把问题改为 `resolved` 并写入 `resolved_in_version_id=checked_version_id`。
- `still_present` 必须携带非空 `comment`，保持问题为 `open`；退回后问题的派生 `pendingVersion` 等于 `checked_version_id`，来源版本只保留“已处理但未通过”历史。
- 当前版本新建的问题不在当前版本自我确认；它在下一次修订版本中才进入确认列表。

#### 6.11.3 旧 `sg_note_reply` 移除边界

旧回复表、旧意见数据与 `/notes/{noteId}/replies|reply|resolve` API 不属于新 MVP，迁移直接清理并删除，不提供兼容读写路径。制作人的处理说明只写入 `sg_version_issue_response`，审核人的逐条确认只写入 `sg_issue_verification`。

### 6.12 `sg_review_action`

审核动作不可变历史。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `action_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `version_id` | bigint | 是 | 审核版本 |
| `reviewer_user_id` | bigint | 是 | 操作人 |
| `action_type` | varchar(20) | 是 | 审核动作 |
| `from_status` | varchar(20) | 是 | 操作前状态 |
| `to_status` | varchar(20) | 是 | 操作后状态 |
| `reason` | varchar(1000) | 否 | 原因或说明 |
| `idempotency_key` | varchar(100) | 是 | 客户端审核动作幂等键 |
| `request_hash` | char(64) | 是 | 规范化审核命令 SHA-256 |
| `result_snapshot` | jsonb | 是 | 首次成功响应快照，用于耐久重放 |
| `create_time` | timestamp(0) | 是 | 操作时间 |

动作代码：

| 代码 | 中文 | 结果 |
| --- | --- | --- |
| `approve` | 确认通过 | `pending_review → final`，任务完成 |
| `reject` | 退回修改 | `pending_review → rejected` |
| `defer` | 稍后决定 | 状态保持 `pending_review` |

规则：

- 每次审核动作与版本、自动审核单、问题确认、问题状态和任务状态更新处于同一事务，并按 `project → task → version → auto_single review list → note → issue verification` 顺序加锁；`approve` 在同一事务追加唯一 `sg_final_delivery(pending)`，但不得执行 NAS I/O。
- 请求必须携带 `X-Idempotency-Key` 和版本 `lockVersion`；规范命令哈希必须包含按 `issueId` 稳定排序的完整 `issueVerifications`。`UNIQUE(version_id, reviewer_user_id, idempotency_key)` 防止重复动作。同键同一规范命令返回 `result_snapshot`，同键不同审核动作或不同逐条确认集合返回 `SG_IDEMPOTENCY_CONFLICT`。
- `approve` 必须确认所有带入当前版本的问题都已有 `resolved` 确认，并拒绝任务范围内任何 open 问题；不再按 `is_mandatory` 筛选。
- `reject` 必须确认所有带入当前版本的问题都已有 `resolved` 或 `still_present` 结果，并且至少存在一条 `still_present` 问题或绑定当前版本的新 open 问题。`reason` 只能作总述，不能替代结构化问题。
- `reject` 中确认 `resolved` 的问题也必须在本事务关闭；退回只继续携带 `still_present` 和当前版本新建的 open 问题。
- `defer` 记录动作但不伪造新状态。
- `approve` 同时把自动审核单改为 `completed`，把任务改为 `completed`。
- `reject` 同时把自动审核单改为 `completed`，把任务改为 `revision`；制作人员修改后上传下一不可覆盖版本。
- `final` 默认不可回退；如未来需要解锁，必须新增独立受控动作。

### 6.13 `sg_review_list`

审核单主表。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `review_list_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `review_list_name` | varchar(240) | 是 | 审核单名称 |
| `description` | text | 否 | 说明 |
| `review_date` | date | 否 | 审核日期 |
| `review_mode` | varchar(20) | 是 | `auto_single` 或 `manual_batch` |
| `auto_version_id` | bigint | 条件必填 | 自动单对应版本；`auto_single` 必填，`manual_batch` 必须为空 |
| `review_status` | varchar(20) | 是 | 审核单状态 |
| 通用审计字段 |  | 是 | 见 5.2 |

审核单状态：

| 代码 | 中文 |
| --- | --- |
| `draft` | 草稿 |
| `active` | 审核中 |
| `completed` | 已完成 |
| `archived` | 已归档 |

规则：

- 每次成功提交版本时自动创建一个 `auto_single` 审核单，并加入且只加入当前版本。
- `auto_single` 必须保存 `auto_version_id`，`manual_batch` 的该字段必须为空；数据库使用模式/字段一致性 `CHECK` 兜底。
- 自动审核单创建失败时，版本、版本文件关系、业务文件引用和任务状态全部回滚。
- 人工 `manual_batch` 审核单使用有序多版本关系，创建、编辑、增删/排序版本、激活、完成和归档 API 已实现；激活后版本集合冻结。
- `auto_version_id` 使用非空部分唯一索引，保证同一版本只能有一个自动审核单；该版本仍可按权限加入人工批量审核单。

### 6.14 `sg_review_list_version`

审核单的有序版本关系。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `review_list_id` | bigint | 是 | 审核单 |
| `version_id` | bigint | 是 | 版本 |
| `sort_order` | integer | 是 | 审核顺序 |
| `create_by` | varchar(64) | 是 | 创建账号 |
| `create_time` | timestamp(0) | 是 | 创建时间 |

主键：

```text
(review_list_id, version_id)
```

约束：

- `(review_list_id, sort_order)` 唯一。
- 审核单和版本必须属于同一个项目。
- 调整顺序在一个事务内完成。

### 6.15 `sg_storage_root`

管理员维护的 NAS/UNC 根目录白名单。它只保存路径和密钥引用，不保存用户名、密码或明文凭据。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `storage_root_id` | bigint | 是 | 主键 |
| `root_code` | varchar(50) | 是 | 稳定代码，例如 `planning_nas_01` |
| `root_name` | varchar(120) | 是 | 显示名称 |
| `protocol` | varchar(20) | 是 | MVP 固定为 `smb_unc` |
| `unc_root_path` | varchar(1000) | 是 | 规范化 UNC 根路径，例如 `\\192.168.10.64\策划部` |
| `root_path_key` | varchar(1000) | 是 | 大小写不敏感的规范化唯一键，不向普通前端返回 |
| `credential_ref` | varchar(200) | 否 | 外部密钥或服务账号配置引用，不是凭据本身 |
| `root_status` | varchar(20) | 是 | `enabled` 或 `disabled` |
| `last_probe_status` | varchar(20) | 是 | `unknown`、`healthy`、`unreachable`、`unwritable` |
| `last_probe_time` | timestamp(0) | 否 | 最近探测时间 |
| `last_error_key` | varchar(100) | 否 | 最近安全错误键 |
| `last_error_message` | varchar(500) | 否 | 已净化的错误摘要，不含凭据和堆栈 |
| 通用审计字段 |  | 是 | 见 5.2 |

约束：

- `root_code` 和 `root_path_key` 在活动记录中唯一。
- `unc_root_path` 必须是 UNC 根路径，不能包含 `..`、通配符、驱动器相对路径或 URL。
- 修改根路径不能静默改变既有项目；既有项目使用 `sg_project_storage` 中的快照。
- `disabled` 只禁止新项目选择，不能让既有项目路径自动失效。
- 根目录探测、添加、修改和停用只允许平台管理员，并记录操作日志。

### 6.16 `sg_project_storage`

项目与 NAS 的一对一存储绑定及不可变路径快照。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `project_id` | bigint | 是 | 主键并关联 `sg_project` |
| `storage_root_id` | bigint | 是 | 关联 `sg_storage_root` |
| `root_path_snapshot` | varchar(1000) | 是 | 创建项目时的 UNC 根路径快照 |
| `project_type_dir_snapshot` | varchar(120) | 是 | 项目类型目录快照，MVP 为 `AI影视短片` |
| `project_dir_name_snapshot` | varchar(240) | 是 | 经确认的项目目录名快照 |
| `project_relative_path` | varchar(1200) | 是 | 相对根目录路径 |
| `project_path_snapshot` | varchar(2000) | 是 | 完整 UNC 项目路径快照，用于授权后查看和复制 |
| `project_path_key` | varchar(2000) | 是 | 大小写不敏感规范化路径键 |
| `storage_status` | varchar(20) | 是 | 项目存储状态 |
| `initialized_time` | timestamp(0) | 否 | 初始目录全部就绪时间 |
| `last_error_key` | varchar(100) | 否 | 最近错误键 |
| `last_error_message` | varchar(500) | 否 | 已净化的错误摘要 |
| `lock_version` | integer | 是 | 重试和迁移的乐观锁 |
| `create_by` / `create_time` |  | 是 | 创建审计 |
| `update_by` / `update_time` |  | 是 | 更新审计 |

项目存储状态：

| 代码 | 中文 | 允许动作 |
| --- | --- | --- |
| `initializing` | 初始化中 | 查询状态、后台执行初始化 |
| `ready` | 可用 | 正常业务读写 |
| `failed` | 初始化失败 | 查询、重试、在无业务数据时受控撤销 |
| `migrating` | 迁移中 | 只读；MVP 不提供普通迁移入口 |

约束：

- `project_id` 唯一，一个项目在 MVP 中只有一个活动存储绑定。
- `(storage_root_id, project_path_key)` 唯一，防止大小写变体或重复请求指向同一目录。
- 路径快照创建后不得通过项目普通编辑接口修改。
- `storage_status = 'ready'` 必须意味着项目根目录及 `ASSET\Character`、`ASSET\Environment`、`ASSET\Prop`、`VIDEO` 已经幂等确认存在且可写。
- 平台不物理删除任何无法证明为“本次操作新建且为空”的目录。

### 6.17 `sg_storage_operation`

目录初始化与动态目录创建的持久化 Outbox/执行记录，用于跨 PostgreSQL 与 NAS 的重试、租约和补偿。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `operation_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `operation_type` | varchar(30) | 是 | 操作类型 |
| `aggregate_type` | varchar(20) | 是 | `project`、`episode`、`shot`、`asset` |
| `aggregate_id` | bigint | 是 | 目标业务对象 |
| `target_relative_path` | varchar(1200) | 是 | 目标相对路径；项目初始化/项目级对账相对存储根目录，其他操作相对项目根目录 |
| `operation_status` | varchar(30) | 是 | 执行状态 |
| `idempotency_key` | varchar(100) | 是 | 服务端生成的稳定幂等键 |
| `attempt_count` | integer | 是 | 已执行次数 |
| `next_retry_time` | timestamp(0) | 否 | 下次允许重试时间 |
| `lease_owner` | varchar(100) | 否 | Worker 租约持有者 |
| `lease_until` | timestamp(0) | 否 | 租约过期时间 |
| `started_time` | timestamp(0) | 否 | 开始时间 |
| `completed_time` | timestamp(0) | 否 | 成功或最终失败时间 |
| `last_error_key` | varchar(100) | 否 | 最近错误键 |
| `last_error_message` | varchar(500) | 否 | 已净化错误摘要 |
| `create_by` / `create_time` |  | 是 | 创建审计 |
| `update_time` | timestamp(0) | 是 | 更新时间 |

操作类型：

```text
initialize_project
ensure_episode_directory
ensure_shot_directory
ensure_asset_directory
reconcile_directory
```

当前 Worker 执行状态：

```text
pending → processing → succeeded
                    ├→ retry_wait → processing
                    └→ failed

processing 租约过期 → 由新 owner 重新领取 processing
failed ──人工重试──→ 新建 reconcile_directory(pending)
```

`compensation_pending`、`compensated`、`compensation_failed` 是数据库为后续受控补偿保留的终态，当前 Worker 不产生这些状态，也不自动删除物理目录。

规则：

- `idempotency_key` 唯一；重复消费返回原操作，不重复创建目录。
- Worker 只在 PostgreSQL、显式配置 `SHOT_GRID_STORAGE_WORKER_ENABLED=true` 且当前进程仍持有 Application Leader 时，由内部任务 `_shot_grid_storage_outbox` 消费；所有环境样例默认关闭。
- Worker 使用 PostgreSQL `FOR UPDATE SKIP LOCKED` 和有期限租约；每次领取生成唯一 owner，续租与终态回写同时校验 owner 和 attempt。进程退出或租约过期后可由其他 Worker 接管，旧持有者不能覆盖新结果。
- 领取并提交、事务外 NAS I/O、结果回写是三个边界；数据库事务内不得执行或等待 SMB I/O。
- 长 I/O 按配置心跳续租。`operation_timeout_seconds` 是软超时诊断阈值，不取消 `asyncio.to_thread` 中仍运行的文件系统调用；租约丢失时也先等待物理 I/O 退出，避免旧线程脱离受管任务。若租约已经被接管，旧、新 Worker 的物理 I/O 仍可能短暂重叠；当前执行器只允许幂等目录创建和随机 `O_EXCL` 写探针，owner + attempt fencing 只保证旧持有者不能覆盖数据库终态。
- 正常关机或 Application Leader 失锁时必须先停止新领取、取消 Scheduler Job，再显式 drain 已登记的 NAS Job；当前操作完成 I/O 与租约收尾前，不得提前关闭全局数据库引擎或在同一进程重新竞争 Leader。
- 当前单轮最多按 `batch_size` 串行消费，尚未提供批内并发配置；后续如引入并发必须单独冻结 NAS 限流和同聚合互斥规则。
- 每次执行都要重新规范化路径，并确认最终解析路径位于本操作的约束根内：项目初始化/项目级对账以 NAS 存储根为约束根，动态目录以项目根为约束根。
- `ensure_*` 对已存在且类型正确的目录视为幂等成功；路径被文件占用或越界必须失败。
- 项目初始化与项目级 `reconcile_directory` 的 `target_relative_path` 必须等于 `sg_project_storage.project_relative_path`，从 `sg_storage_root` 拼接；集、镜头和资产级 `ensure_*`/`reconcile_directory` 从项目根目录拼接目标。
- 初始化项目会幂等确认项目根、`ASSET`、`ASSET\Character`、`ASSET\Environment`、`ASSET\Prop` 和 `VIDEO`，并在项目根执行随机文件写探针；不会创建场次目录或资产制作分项目录。
- 每一级已存在路径都拒绝符号链接和 Windows reparse point，最终解析路径必须仍在配置根目录内；路径被普通文件占用时最终失败。
- 补偿仍是后续能力。未来只能处理有持久证据证明为本操作新建且仍为空的目录；预先存在目录永不自动删除。

### 6.18 `sg_version_submission`

上传完成到正式版本创建之间的暂存编排记录。大视频复制到 NAS 不占用长数据库事务，也不会提前生成对业务用户可见的半成品版本。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `submission_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `task_id` | bigint | 是 | 所属任务 |
| `source_file_id` | varchar(36) | 迁移兼容 | 候选 01 的平台源文件镜像；新业务读取 `sg_version_submission_file` |
| `reserved_version_no` | integer | 是 | 为本次提交保留的任务内版本号 |
| `generated_at_ms` | bigint | 是 | 批次生成时间元数据，只生成一次，不拼入新文件名 |
| `business_file_name` | varchar(255) | 迁移兼容 | 候选 01 业务文件名镜像 |
| `target_relative_path` | varchar(1200) | 迁移兼容 | 候选 01 NAS 目标路径镜像 |
| `temporary_relative_path` | varchar(1200) | 迁移兼容 | 候选 01 临时路径镜像 |
| `source_sha256` | char(64) | 迁移兼容 | 候选 01 摘要镜像 |
| `source_file_size` | bigint | 迁移兼容 | 候选 01 文件大小镜像 |
| `changelog` | text | 是 | 本轮修改说明 |
| `ai_params` | jsonb | 否 | 可选生成参数快照 |
| `submission_status` | varchar(20) | 是 | 提交编排状态 |
| `submitted_by` | bigint | 是 | 提交用户 |
| `idempotency_key` | varchar(100) | 是 | 客户端幂等键 |
| `attempt_count` | integer | 是 | NAS 发布尝试次数 |
| `lease_owner` / `lease_until` |  | 否 | Worker 租约 |
| `last_error_key` | varchar(100) | 否 | 最近错误键 |
| `last_error_message` | varchar(500) | 否 | 已净化错误摘要 |
| `create_time` / `update_time` |  | 是 | 时间审计 |

提交状态：

```text
pending → publishing → published → committing → committed
                     └→ failed ──重试──→ pending
```

约束与规则：

- `UNIQUE(task_id, reserved_version_no)`。
- `UNIQUE(task_id, submitted_by, idempotency_key)`；相同请求重试返回同一提交记录、版本号、时间戳和业务文件名。
- 每个提交至少有 1 个且不超过后端能力响应上限的 `sg_version_submission_file`；源文件唯一性和候选顺序由子表约束。
- 每个任务同时最多一个 `pending/publishing/published/committing/failed` 未解决提交，使用 PostgreSQL 部分唯一索引保证；失败后必须重试原提交，不能通过新建提交跳过保留版本号。
- `publishing/committing` 必须同时具有非空租约 owner 和到期时间，其余状态必须同时为空；`failed` 必须同时具有非空安全错误键和摘要，其余状态必须同时为空，由两个 `CHECK` 保证。
- 暂存创建时锁定任务并保留版本号；任务仍保持 `in_progress` 或 `revision`，直到正式版本提交成功。
- 首版任务不存在 open 问题；修订任务暂存时必须在同一事务为锁内重查的每条 open 问题创建一条 `sg_version_issue_response`，不得缺少或多出。问题集合或处理说明属于幂等命令哈希的一部分。
- 暂存事务同时为全部候选源文件创建 `businessType=shotgrid_version_submission` 临时平台文件引用；失败提交仍受引用保护，不作为无引用文件清理。正式版本事务把全部引用切换为 `businessType=shotgrid_version_candidate` 并分别绑定候选。
- 暂存和正式版本事务在锁任务、提交与版本资源前，必须先锁定所属项目行并复核项目未归档；统一锁序为 `project → task/submission → version`。这是防止首个版本与项目类型/画幅修改并发穿透冻结规则的上线门禁。
- 每次领取 `publishing` attempt 为尚未成功的每个候选生成含 `submissionId/submissionFileId/attempt/random` 的同目录唯一临时名；逐文件独占写入、校验真实大小和 SHA-256 后无覆盖原子发布。已发布候选在重试时只复核目标摘要和大小，不重复覆盖。
- 只有全部 `sg_version_submission_file.publish_status='published'`，父提交才能进入 `published/committing`。任一候选失败时不创建或暴露半个正式版本。
- `committing` 在一个短数据库事务中创建一个 `sg_version`、全部 `sg_version_candidate`、候选级 `sg_version_file`/`sys_file_reference`、一个自动审核单和关系，并把任务改为 `pending_review`。
- 只有 `committed` 产生通过 `sg_version.submission_id` 关联的正式版本并对业务列表可见；`sg_version_submission` 不保存重复的 `version_id`，状态响应通过该关系反查 `versionId/reviewListId`。`failed` 只在提交状态页和管理员诊断页可见。
- 数据库提交失败时保留已校验的 NAS 文件并重试 `committing`；不得重新分配版本号或覆盖目标文件。

#### 6.18.1 `sg_version_submission_file`

一次版本提交中的有序候选源文件和逐文件 NAS 发布状态。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `submission_file_id` | bigint | 是 | 主键 |
| `submission_id` | bigint | 是 | 所属提交批次 |
| `candidate_no` | integer | 是 | 轮次内连续候选号 |
| `source_file_id` | varchar(36) | 是 | 平台私有源文件 |
| `business_file_name` | varchar(255) | 是 | 含版本号与候选号的不可变业务文件名 |
| `target_relative_path` / `temporary_relative_path` | varchar(1200) | 是 | NAS 正式/临时相对路径 |
| `source_sha256` / `source_file_size` |  | 是 | 源文件摘要与大小快照 |
| `candidate_note` | varchar(500) | 否 | 制作人候选说明 |
| `sort_order` | integer | 是 | 创建命令冻结的展示顺序 |
| `publish_status` | varchar(20) | 是 | `pending/publishing/published/failed` |
| `published_time` | timestamp(0) | 条件必填 | 已发布时必填 |
| `last_error_key` / `last_error_message` |  | 条件必填 | 失败时必填 |
| `create_time` / `update_time` |  | 是 | 时间审计 |

约束：`UNIQUE(submission_id,candidate_no)`、`UNIQUE(source_file_id)`、`candidate_no>0`、`source_file_size>0`。候选号按 create 中 `sortOrder/clientFileKey` 的稳定有序列表分配，不按网络上传完成顺序分配；同一批次内容摘要重复必须在创建事务中拒绝。

### 6.19 `sg_import_batch`

镜头或资产 Excel 从预检查到正式提交的持久化批次摘要。逐行规范化数据和错误明细在提交前使用 Redis 短期保存；正式批次、来源摘要和提交结果进入 PostgreSQL。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `batch_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `import_type` | varchar(20) | 是 | `shot` 或 `asset` |
| `original_file_name` | varchar(255) | 是 | 原文件名，不含本地临时路径 |
| `file_sha256` | char(64) | 是 | 原文件摘要 |
| `template_version` | varchar(30) | 是 | 模板版本 |
| `batch_status` | varchar(20) | 是 | 批次状态 |
| `total_rows` | integer | 是 | 数据总行数 |
| `valid_rows` | integer | 是 | 可导入行数 |
| `warning_rows` | integer | 是 | 有警告行数 |
| `error_rows` | integer | 是 | 有错误行数 |
| `committed_rows` | integer | 是 | 已正式提交行数，默认 0 |
| `preview_token_hash` | char(64) | 否 | 预览 Token 哈希，不保存明文 Token |
| `preview_expires_time` | timestamp(0) | 否 | 预览数据到期时间 |
| `idempotency_key` | varchar(100) | 否 | 正式提交幂等键 |
| `selection_hash` | char(64) | 否 | 正式提交选中行及来源文件的稳定摘要 |
| `result_summary` | jsonb | 否 | 首次成功提交的结果快照，用于 Redis 过期后幂等重放 |
| `last_error_key` | varchar(100) | 否 | 最近失败错误键 |
| `last_error_message` | varchar(500) | 否 | 已净化的失败摘要 |
| `previewed_by` | bigint | 是 | 预检查用户 |
| `committed_by` | bigint | 否 | 正式提交用户 |
| `create_time` / `update_time` |  | 是 | 时间审计 |
| `committed_time` | timestamp(0) | 否 | 正式提交完成时间 |

状态：

```text
previewed → committing → committed
                    └──→ failed
previewed → expired
```

约束与规则：

- `CHECK(import_type IN ('shot', 'asset'))`；
- `CHECK(batch_status IN ('previewed', 'committing', 'committed', 'failed', 'expired'))`；
- 同一批次只能由预检查用户或有全项目权限的管理员提交；
- `UNIQUE(project_id, import_type, committed_by, idempotency_key)` 对非空幂等键生效；
- `previewed/expired` 不保存选择摘要或结果，`committing/failed` 保存选择摘要但不保存成功结果，`committed` 必须同时保存二者；
- 同一幂等键只有在 `selection_hash` 相同时才返回首次 `result_summary`；同键不同选择返回冲突；
- 明文导入 Token 和完整规范化行数据不写入普通日志；
- 若业务要求长期留存原始 Excel，应另存为平台受保护文件并建立业务引用，本表不能保存不受控临时路径。

### 6.20 `sg_shot_asset_requirement`

镜头表先于资产表导入时保存的资产需求。它不是正式资产，也不能自动产生资产任务。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `requirement_id` | bigint | 是 | 主键 |
| `project_id` | bigint | 是 | 所属项目 |
| `shot_id` | bigint | 是 | 来源镜头 |
| `asset_type` | varchar(20) | 是 | `Character`、`Environment`、`Prop` |
| `raw_name` | varchar(200) | 是 | Excel 原始名称 |
| `normalized_name` | varchar(200) | 是 | 规范化匹配名称 |
| `resolution_status` | varchar(20) | 是 | 解析状态 |
| `asset_id` | bigint | 否 | 唯一匹配的正式资产 |
| `source_import_batch_id` | bigint | 是 | 来源镜头导入批次 |
| `resolved_by` | bigint | 否 | 自动匹配为空，人工处理保存用户 |
| `resolved_time` | timestamp(0) | 否 | 解决时间 |
| `resolution_reason` | varchar(500) | 否 | 人工选择或忽略原因 |
| `create_by` / `create_time` |  | 是 | 创建审计 |
| `update_by` / `update_time` |  | 否 | 更新审计 |

状态：

```text
pending → matched
       ├→ conflict → matched | ignored
       └→ ignored
```

约束与规则：

- `UNIQUE(shot_id, asset_type, normalized_name)`；
- `matched` 时 `asset_id` 必填，且资产必须属于同一项目和相同资产类型；
- `pending`、`conflict`、`ignored` 时不建立正式 `sg_shot_asset`；
- 自动匹配仅允许唯一候选，多个候选不得按创建时间或主键静默选择；
- 人工解决和忽略必须使用动作接口并保留操作者、时间和原因；
- `raw_name` 是来源审计，不随资产改名被覆盖。

### 6.21 外键、唯一约束与查询索引总则

外键策略：

- 业务主表、任务、版本、审核、存储绑定和平台用户/文件引用默认 `ON DELETE RESTRICT`，不使用级联物理删除历史。
- 项目、集、场次、镜头和资产通过业务归档与 `del_flag` 管理生命周期；数据库外键不代替 Service 的归档前置校验。
- `sg_shot_asset`、`sg_review_list_version` 等关系表也不依赖普通接口的物理级联；管理员物理治理必须先生成影响清单并独立执行。
- 冗余保存的 `project_id`、`episode_id` 只用于权限、高频查询和组合约束，写入时必须通过组合外键或 Service 保证父级一致。

PostgreSQL 必须至少提供以下唯一性：

```sql
-- 有效项目代号大小写不敏感唯一
CREATE UNIQUE INDEX uk_sg_project_code_active
ON sg_project (lower(project_code))
WHERE project_status <> 'archived' AND del_flag = '0';

-- 历史项目内制作人缩写字段仍保留唯一索引，仅用于兼容存量数据
CREATE UNIQUE INDEX uk_sg_project_member_producer_code
ON sg_project_member (project_id, lower(producer_code))
WHERE producer_code IS NOT NULL AND member_status = 'active';

-- 同一根目录下项目路径唯一
CREATE UNIQUE INDEX uk_sg_project_storage_path
ON sg_project_storage (storage_root_id, project_path_key);

-- 场内镜头号唯一；物理目录通过 scene_no + shot_no 保持同集内唯一
CREATE UNIQUE INDEX uk_sg_shot_scene_no_active
ON sg_shot (scene_id, shot_no)
WHERE del_flag = '0';

-- 同类型资产规范化名称唯一
CREATE UNIQUE INDEX uk_sg_asset_name_active
ON sg_asset (project_id, asset_type, asset_name_key)
WHERE lifecycle_status = 'active' AND del_flag = '0';

CREATE UNIQUE INDEX uk_sg_asset_storage_path
ON sg_asset (project_id, storage_path_key)
WHERE del_flag = '0';

-- 同一资产内已命名制作分项唯一；未命名分项由主键和导入幂等关系识别
CREATE UNIQUE INDEX uk_sg_asset_item_name_active
ON sg_asset_item (asset_id, production_item_key)
WHERE production_item_key IS NOT NULL
  AND lifecycle_status = 'active'
  AND del_flag = '0';

CREATE UNIQUE INDEX uk_sg_asset_item_import_row
ON sg_asset_item (project_id, import_row_key)
WHERE import_row_key IS NOT NULL AND del_flag = '0';

-- 同一平台源文件只能作为一个提交候选
CREATE UNIQUE INDEX uk_sg_submission_file_source
ON sg_version_submission_file (source_file_id);

-- 一个版本轮次内候选号唯一
ALTER TABLE sg_version_candidate
ADD CONSTRAINT uk_sg_candidate_version_no UNIQUE (version_id, candidate_no);

-- 每任务最多一个未解决版本提交；failed 必须重试原记录
CREATE UNIQUE INDEX uk_sg_version_submission_active
ON sg_version_submission (task_id)
WHERE submission_status IN ('pending', 'publishing', 'published', 'committing', 'failed');

CREATE UNIQUE INDEX uk_sg_import_batch_idempotency
ON sg_import_batch (project_id, import_type, committed_by, idempotency_key)
WHERE idempotency_key IS NOT NULL;

CREATE UNIQUE INDEX uk_sg_shot_asset_requirement_key
ON sg_shot_asset_requirement (shot_id, asset_type, normalized_name);
```

高频索引至少覆盖：

- `sg_project_member(user_id, project_id)`；
- `sg_episode(project_id, lifecycle_status, sort_order)`；
- `sg_scene(episode_id, lifecycle_status, sort_order)`；
- `sg_shot(project_id, episode_id, scene_id, lifecycle_status, sort_order)`；
- `sg_asset(project_id, asset_type, lifecycle_status, sort_order)`；
- `sg_asset_item(project_id, asset_id, lifecycle_status, sort_order)`；
- `sg_task(project_id, assignee_user_id, task_status, due_date)`；
- `sg_version(task_id, version_no DESC)`；
- `sg_note(version_id, note_status, create_time DESC)`，按来源版本查询问题；
- `sg_note(project_id, note_status, note_id)`，按任务联结版本后查询全部 open 问题；
- `sg_version_issue_response(submission_id, note_id)` 唯一，并增加 `note_id` 查询索引；
- `sg_issue_verification(note_id, checked_version_id)` 唯一，并增加 `checked_version_id` 查询索引；
- `sg_review_list(project_id, review_status, create_time DESC)`；
- `sg_storage_operation(operation_status, next_retry_time, lease_until)`；
- `sg_storage_operation(project_id, aggregate_type, aggregate_id, operation_id DESC)`，用于按业务对象取得最新目录操作；
- `sg_storage_operation(project_id, create_time DESC, operation_id DESC)`，用于项目目录诊断分页；
- `sg_version_submission(submission_status, lease_until, update_time)`。
- `sg_import_batch(project_id, import_type, batch_status, create_time DESC)`；
- `sg_shot_asset_requirement(project_id, resolution_status, asset_type, normalized_name)`。

所有状态列、二选一任务归属、正数编号、非负时长/文件大小和归一化状态值必须使用 `CHECK` 约束兜底；不能只依赖 Pydantic 校验。

## 7. 聚合状态规则

### 7.1 镜头、制作分项和资产状态

镜头和资产制作分项状态不由普通成员手动设置，根据其唯一任务和版本聚合：

| 代码 | 中文 | 建议计算条件 |
| --- | --- | --- |
| `unassigned` | 未分配 | 尚未创建任务 |
| `not_started` | 待开工 | 唯一任务为 `not_started` |
| `preparing` | 目录准备中 | 已确认开工，等待目录成功 |
| `in_progress` | 制作中 | 唯一任务为 `in_progress` |
| `reviewing` | 审核中 | 唯一任务为 `pending_review` |
| `revision` | 待修改 | 唯一任务为 `revision` |
| `completed` | 已完成 | 唯一任务为 `completed` 且存在最终版本 |

资产列表与详情返回 `itemStatusCounts`，固定包含 `unassigned/not_started/preparing/in_progress/reviewing/revision/completed` 七个非负整数键，仅统计活动且未删除分项。父级状态按 `revision → reviewing → in_progress → preparing → unassigned → not_started` 聚合；至少有一个活动分项且全部完成才为 `completed`，无活动分项为 `unassigned`。父级 `task.start` 仅表示可进入分项选择，至少存在一个实际可开工分项才返回；真正 start 必须对选中分项任务提交，不能整资产开工。 普通成员不能直接写入任一聚合状态。

资产列表与详情另返回 `itemTimeGroups`，仅用于父资产时间状态汇总：

```json
[
  { "taskStatus": "in_progress", "expectedEndTime": "2026-08-30T18:00:00", "itemCount": 2 },
  { "taskStatus": null, "expectedEndTime": null, "itemCount": 1 }
]
```

仅统计活动且未删除的分项，按任务状态和预期结束时间分组；`itemCount` 为正整数，无分项时返回空数组。未分配或唯一任务已删除的分项计入空值分组，不遗漏。列表复用当前页的批量分项引用查询，详情复用已加载分项，不返回完整分项内容，也不增加逐资产请求。前端沿用任务时间提醒计算规则，将分组合并为已延期、临近结束、正常、未设置时间、已完成五类计数，按此前后次序显示；每 30 秒及恢复可见时重算，已完成不催办。此字段不存储时间提醒状态，不改变开工、提交或审核规则。

### 7.2 任务状态流转

```text
not_started
  ├─镜头：管理人确认资产齐备并开工─┐
  └─资产：管理人逐分项确认开工───┴→ preparing → 目录就绪 → in_progress
     （已有成功目录可直接进入 in_progress）

in_progress
  └─上传并提交版本──────→ pending_review

pending_review
  ├─确认通过────────────→ completed
  ├─退回修改────────────→ revision
  └─稍后决定────────────→ pending_review

revision
  └─上传并提交新版本────→ pending_review
```

规则：

- 上传文件成功不等于版本提交成功。
- 任务存在活动 `sg_version_submission` 时禁止创建第二次提交；NAS 发布期间任务仍保持原 `in_progress` 或 `revision`。
- 创建版本、业务文件名、文件引用、自动审核单和任务转为 `pending_review` 在同一业务事务完成。
- 审核确认通过后版本直接转为 `final`，任务转为 `completed`。
- 审核确认通过前必须逐条确认全部带入问题已在当前版本解决，且任务不存在任何 open 问题。
- 审核退回前必须逐条确认全部带入问题，并至少保留一条 `still_present` 问题或创建一条绑定当前版本的新问题；版本转为 `rejected`，任务转为 `revision`，旧版本不可覆盖。

### 7.3 版本状态流转

```text
pending_review
  ├─approve──────→ final
  ├─reject───────→ rejected
  └─defer────────→ pending_review

rejected
  └─不可改回；修订必须创建新版本

final
  └─MVP 中不可回退
```

### 7.3.1 修改问题跨版本状态机

```text
来源版本提出问题
  └─创建──────────────→ open（originVersionId 固定）

open
  └─制作人提交后续版本──→ open + 该版本处理说明
       ├─审核确认 resolved──────→ resolved（记录 resolvedInVersionId）
       └─审核确认 still_present─→ open（继续带入下一版本）

resolved
  └─不可重新打开；相似问题必须在当时版本新建问题
```

- 处理说明不会改变问题状态；制作人无权自行关闭问题。
- 一个问题跨 V001、V002、V003 仍是同一 `note_id`，通过不同版本的处理说明和确认记录展示过程，不复制问题主记录。
- 当前版本新建的问题不在同一版本自我确认；退回并形成下一版本后才进入历史问题确认列表。

### 7.4 版本提交与 NAS 发布状态机

```text
pending
  └─Worker 取得租约────────→ publishing

publishing
  ├─全部候选逐个临时写入、摘要校验、原子改名成功→ published
  └─可恢复或最终失败────────────→ failed

published
  └─开始短数据库事务────────────→ committing

committing
  ├─版本、引用、审核单、任务全部提交→ committed
  └─事务失败────────────────────→ published（等待重试）

failed
  └─授权重试且源文件仍有效────────→ pending
```

规则：

- `pending` 到 `published` 只处理 NAS 文件，不修改任务为待审核。
- `published` 要求本批全部候选文件均已按各自最终业务文件名存在，且摘要和大小与平台源文件一致；部分候选成功只能保留为可恢复发布证据，不能把父提交标为 `published`。
- `committed` 是唯一会生成一个正式版本轮次、全部候选并把任务改为 `pending_review` 的终态。
- 前端只能在 `committed` 显示提交成功；`pending/publishing/published/committing` 均为处理中，`failed` 仍占用该任务且只能重试原提交记录。
- MVP 不提供放弃失败提交并跳过保留版本号的普通入口；必须先重试成功或由管理员完成明确对账和清理。
- 用户页面将 `pending/publishing/published/committing` 统一显示为“正在提交”，将 `failed` 显示为“提交失败”，不能显示成版本待审核。
- 版本发布 Worker 默认关闭，只在 PostgreSQL、`SHOT_GRID_VERSION_WORKER_ENABLED=true` 且当前进程仍持有 Application Leader 时注册内部任务 `_shot_grid_version_publisher`；正常关机或失锁必须先停止新领取并 drain 活动 Job。
- 领取、NAS I/O、正式版本提交和结果回写保持“短事务 → 事务外 I/O → 短事务”；租约、心跳和 owner + attempt fencing 防止迟到结果覆盖新终态。软超时只用于诊断，不声称能够硬杀仍运行的 SMB 文件复制。
- 自动化测试只能显式 `allow_local_root=True` 使用临时本地目录；该路径不能冒充真实 Windows Worker 账号、NAS/AD/共享 ACL 和隔离 UNC E2E。

### 7.5 项目存储状态机

```text
initializing
  ├─初始目录全部确认可写──→ ready
  └─初始化失败──────────→ failed

failed
  └─项目管理人或管理员重试，新建项目级 reconcile_directory──→ initializing

ready
  └─受控迁移（后续能力）──→ migrating ──→ ready | failed
```

- 项目数据库记录可以在 `initializing` 时存在，但不能被描述为可正常使用。
- `ready` 前禁止创建集、场次、镜头、资产和版本提交。
- 初始化失败不自动删除项目；用户可查看净化错误、执行幂等重试，或在没有业务数据时由管理员受控撤销。
- 项目级初始化或对账成功才把 `sg_project_storage` 改为 `ready`，最终失败才改为 `failed`。动态集、镜头或资产目录失败只记录安全错误，不把已经就绪的项目根存储降级为初始化失败。
- 集、镜头和资产响应中的 `directoryStatus` 是最新目录操作的只读映射：尚未开始制作且不存在对象目录操作时为 `not_created`，`pending/processing/retry_wait → pending`，`succeeded → ready`，`failed → failed`。补偿状态当前未由 Worker 产生；`not_created` 不能默认解释为 `ready`。
- 人工重试不覆盖失败操作，也不创建第二条 `initialize_project`。项目及动态目录均创建新的 `reconcile_directory`，旧操作继续作为不可变执行历史。

### 7.6 项目生命周期与当前阶段

```text
preparing ──开始制作──→ active ──完成校验──→ completed ──归档──→ archived
     └──────────────────────归档────────────────────────────→ archived
active ─────────────────────归档────────────────────────────→ archived
```

- `preparing` 是项目创建后的默认业务状态，与存储 `initializing/ready` 分开。
- `completed` 必须通过动作接口设置；所有纳入交付的活动镜头和资产制作分项都必须存在已完成任务与唯一最终版本，资产完成状态由其全部活动分项聚合。
- `archived` 为只读终态，MVP 不提供恢复接口。
- 当前代码对 `completed`、`archived` 项目下的集、场次、镜头、资产和资产制作分项创建/修改/归档在锁内拒绝；镜头与资产 Excel preview 普通读取项目状态并拒绝，commit 再以 `FOR UPDATE` 锁定项目重检，稳定返回 HTTP 409 / `SG_INVALID_STATE_TRANSITION`。项目 `completed` 时 `allowedActions` 只可包含已授权的 `project.archive`，`archived` 时为空；镜头、资产和制作分项在两种状态下均不返回写动作。
- 上述终态镜像门禁确认了项目自身、集、场次、镜头、资产、资产制作分项及两类 Excel 导入。成员、任务、版本、审核、文件和目录操作等其余全域写接口尚未统一完成同一轮治理，文档和前端不得将本批门禁外推为全系统不可变保证。
- `current_phase` 只允许 `planning`、`asset_production`、`shot_production`、`review`、`delivery`、`completed`，对应展示文案固定为“制作规划、资产制作、镜头制作、版本审核、交付确认、项目完成”；由项目管理人或管理员显式调整，它不替代任务状态机。

### 7.7 审核单状态机

```text
自动单版本审核单：active ── approve | reject ──→ completed ──→ archived
                         └─ defer ─────────────→ active

人工批量审核单：draft ── activate ──→ active ── complete ──→ completed ──→ archived
```

- 自动审核单创建即为 `active`，只包含对应版本，不能手工增删或排序。
- 人工批量审核单只有 `draft` 可修改版本集合与顺序；`active` 后集合冻结。
- 人工批量审核单完成不直接改变其中版本状态；每个版本仍必须执行独立审核动作。

### 7.8 导入批次与资产需求状态机

导入批次：

```text
previewed ──确认提交──→ committing ──事务成功──→ committed
    │                         └─事务失败──────→ failed
    └─预览 TTL 到期且未提交───────────────→ expired
```

镜头资产需求：

```text
pending ──唯一资产自动匹配──→ matched
   ├─候选不唯一或历史数据冲突──→ conflict ──人工选择──→ matched
   └─项目管理人明确忽略─────────→ ignored
conflict ──明确忽略──────────→ ignored
```

- 正式提交使用 `SELECT ... FOR UPDATE` 锁定批次；`committing`、全部领域写入和 `committed` 在同一个数据库事务内完成。
- 任一选中行失败时该事务整体回滚；随后仅用独立短事务把批次记为 `failed` 并保存净化错误摘要，不得补写任何领域实体。
- `failed` 批次不保留半成功集、场次、镜头、资产、关系或目录操作，重新导入必须重新预检查；导入流程本身不得创建任务。
- `matched` 必须同时存在有效 `asset_id` 和幂等 `sg_shot_asset` 关系。
- 资产表导入只自动处理唯一匹配；冲突不能通过字典、前端排序或最早创建规则静默消解。

## 8. 权限模型

权限判断必须同时通过：

```text
已登录
AND 拥有平台接口权限
AND 是项目成员或拥有明确的全项目管理权限
AND 目标资源确实属于该项目
AND 当前项目角色允许该业务动作
```

独立业务前端还必须执行“当前账号平台权限 ∩ 详情响应 `allowedActions`”双门禁。`version.add`、`version.query`、`version.retry`、`version.list` 和 `file.download` 是独立能力，不能因用户能打开任务详情就推导其可上传、查询提交、重试、查看历史或下载文件；后端仍按实时项目角色、任务负责人、任务/项目状态和文件关系重新授权。

项目角色与平台角色保持两层事实，但成员生命周期通过专用服务维护以下固定映射：

```text
sg_project_member.project_role = director
  -> sys_role.role_key = shotgrid_admin

sg_project_member.project_role = creator
  -> sys_role.role_key = shotgrid_creator
```

该映射只确保用户具备候选平台接口权限，不扩大项目数据范围。平台角色存在不代表项目成员存在，项目成员存在也不代表平台接口权限存在；最终授权仍是两层交集及资源/状态门禁。

### 8.1 平台权限码

第一批权限码：

| 权限码 | 说明 |
| --- | --- |
| `shotgrid:storageRoot:list` | 查看可选 NAS 根目录 |
| `shotgrid:storageRoot:query` | 查看 NAS 根目录详情与健康状态 |
| `shotgrid:storageRoot:add` | 新增 NAS 根目录配置 |
| `shotgrid:storageRoot:edit` | 修改或停用 NAS 根目录配置 |
| `shotgrid:storageRoot:probe` | 执行 NAS 可达性和写权限探测 |
| `shotgrid:navigation:list` | 获取当前用户 Shot Grid 范围导航 |
| `shotgrid:project:list` | 查看项目列表 |
| `shotgrid:project:query` | 查看项目详情 |
| `shotgrid:project:add` | 创建项目 |
| `shotgrid:project:edit` | 修改项目 |
| `shotgrid:project:archive` | 归档项目 |
| `shotgrid:project:start` | 将筹备中项目转为进行中 |
| `shotgrid:project:complete` | 完成项目并执行完整性校验 |
| `shotgrid:project:overview` | 查看项目概览统计 |
| `shotgrid:storage:path` | 查看和复制所属项目 NAS 路径 |
| `shotgrid:storage:retry` | 重试项目或业务目录初始化 |
| `shotgrid:member:list` | 查看项目成员 |
| `shotgrid:member:add` | 添加成员 |
| `shotgrid:member:edit` | 修改项目角色 |
| `shotgrid:member:remove` | 移除成员 |
| `shotgrid:episode:list` | 查看集列表 |
| `shotgrid:episode:add` | 创建集 |
| `shotgrid:episode:edit` | 修改集 |
| `shotgrid:episode:archive` | 归档集 |
| `shotgrid:scene:list` | 查看场次 |
| `shotgrid:scene:query` | 查看场次详情 |
| `shotgrid:scene:add` | 创建场次 |
| `shotgrid:scene:edit` | 修改场次 |
| `shotgrid:scene:archive` | 归档场次 |
| `shotgrid:shot:list` | 查看镜头 |
| `shotgrid:shot:query` | 查看镜头详情 |
| `shotgrid:shot:add` | 创建镜头 |
| `shotgrid:shot:edit` | 修改镜头 |
| `shotgrid:shot:archive` | 归档镜头 |
| `shotgrid:shot:import` | 导入镜头表 |
| `shotgrid:asset:list` | 查看资产列表 |
| `shotgrid:asset:query` | 查看资产详情 |
| `shotgrid:asset:add` | 创建资产 |
| `shotgrid:asset:edit` | 修改资产 |
| `shotgrid:asset:archive` | 归档资产 |
| `shotgrid:asset:import` | 导入资产表 |
| `shotgrid:assetRequirement:list` | 查看镜头资产待匹配需求 |
| `shotgrid:assetRequirement:resolve` | 人工选择唯一正式资产并完成匹配 |
| `shotgrid:assetRequirement:ignore` | 有原因地忽略待匹配需求 |
| `shotgrid:assetRequirement:rematch` | 重新执行项目范围唯一匹配 |
| `shotgrid:import:list` | 查看所属项目导入批次 |
| `shotgrid:import:query` | 查看导入结果摘要 |
| `shotgrid:task:list` | 查看任务列表 |
| `shotgrid:task:query` | 查看任务详情 |
| `shotgrid:task:edit` | 修改任务要求、优先级和截止日期 |
| `shotgrid:task:assign` | 分配或改派制作任务 |
| `shotgrid:task:start` | 开始任务（管理人确认镜头或资产制作分项） |
| `shotgrid:task:schedule` | 创建或调整任务当前排期并记录改期历史 |
| `shotgrid:version:list` | 查看版本列表 |
| `shotgrid:version:query` | 查看版本详情 |
| `shotgrid:version:add` | 上传并提交任务版本 |
| `shotgrid:version:retry` | 重试本人失败的版本提交 |
| `shotgrid:version:review` | 审核版本 |
| `shotgrid:note:list` | 查看修改问题、处理说明和确认记录（兼容权限码） |
| `shotgrid:note:add` | 在当前待审核版本提出修改问题（兼容权限码） |
| `shotgrid:reviewList:list` | 查看审核单 |
| `shotgrid:reviewList:query` | 查看审核单详情 |
| `shotgrid:reviewList:add` | 创建人工批量审核单 |
| `shotgrid:reviewList:edit` | 修改草稿审核单和顺序 |
| `shotgrid:reviewList:activate` | 激活人工审核单 |
| `shotgrid:reviewList:complete` | 完成人工审核单 |
| `shotgrid:reviewList:archive` | 归档审核单 |
| `shotgrid:file:download` | 通过 Shot Grid 授权接口预览或下载版本文件 |
| `shotgrid:project:all` | 平台管理员跨项目管理 |

后续资源沿用：

```text
shotgrid:<resource>:list
shotgrid:<resource>:query
shotgrid:<resource>:add
shotgrid:<resource>:edit
shotgrid:<resource>:archive
shotgrid:<resource>:<domain-action>
```

### 8.2 项目角色矩阵

| 动作 | 平台管理员 | 项目管理人 | 制作人员 |
| --- | --- | --- | --- |
| 查看所属项目 | 允许 | 允许 | 允许 |
| 查看所有项目 | 需 `shotgrid:project:all` | 禁止 | 禁止 |
| 创建项目 | 需平台权限 | 需平台权限 | 禁止 |
| 修改项目 | 允许 | 允许 | 禁止 |
| 启动、完成或归档项目 | 允许 | 允许 | 禁止 |
| 配置 NAS 根目录 | 需存储根管理权限 | 禁止 | 禁止 |
| 查看/复制所属项目 NAS 路径 | 允许 | 允许 | 允许 |
| 重试项目目录初始化 | 允许 | 允许 | 禁止 |
| 管理项目成员 | 允许 | 允许 | 禁止 |
| 创建/修改集和场次 | 允许 | 允许 | 默认禁止 |
| 创建/修改镜头和资产 | 允许 | 允许 | 禁止 |
| 导入镜头和资产表 | 允许 | 允许 | 禁止 |
| 解决或忽略资产待匹配需求 | 允许 | 允许 | 禁止 |
| 分配任务 | 允许 | 允许 | 禁止 |
| 查看项目排期 | 通过项目访问与任务列表权限后允许 | 允许 | 允许只读查看授权项目 |
| 创建或调整任务排期 | 具备 `shotgrid:task:schedule` 和跨项目管理范围时允许 | 具备 `shotgrid:task:schedule` 时允许 | 禁止 |
| 查看所属项目任务、版本和修改问题 | 允许 | 允许 | 允许只读查看；本人任务可见完整来源标注与处理历史 |
| 确认镜头开工 | 具备对应接口权限及项目管理/跨项目管理范围时允许 | 具备接口权限并人工确认资产齐备后允许 | 禁止，等待管理人员确认 |
| 确认资产分项开工 | 具备对应接口权限及项目管理/跨项目管理范围时允许 | 具备接口权限并人工确认该分项开工条件后允许 | 禁止，等待管理人员确认 |
| 提交版本 | 管理员身份不授权；仅本人同时为当前委派的活动 `creator` 时允许 | `director` 禁止代提交 | 仅当前委派且活动的本人任务 |
| 重试失败提交 | 管理员身份不授权；仅本人同时为当前委派的活动 `creator` 时允许 | `director` 禁止代重试 | 仅本人创建的提交且仍为当前委派的活动制作人 |
| 提出修改问题 | 允许 | 允许 | 禁止 |
| 随新版本提交逐条处理说明 | 管理员身份不授权；仅随本人作为当前活动制作人的新版本提交 | `director` 禁止代提交 | 仅当前委派且活动的本人任务 |
| 在当前版本逐条确认问题 | 允许 | 允许 | 禁止 |
| 审核版本 | 允许 | 允许 | 禁止 |
| 确认版本并完成任务 | 允许 | 允许 | 禁止 |
| 创建和组织人工审核单 | 允许 | 允许 | 禁止 |
| 下载项目文件 | 通过项目及文件授权后允许 | 通过项目及文件授权后允许 | 通过所属项目及文件授权后允许 |

前端按钮根据同一矩阵显示，但后端是最终授权者。

### 8.3 后端权限依赖

Shot Grid 后端必须分层完成授权：

1. 路由组使用 `PreAuthDependency()` 校验登录态；
2. 接口使用 `UserInterfaceAuthDependency('shotgrid:...')` 校验平台权限码；
3. 项目资源使用 Shot Grid 自有的 `ProjectAccessDependency` 校验项目成员或 `shotgrid:project:all`；
4. 写操作再使用 `ProjectRoleDependency` 校验 `director`、`creator` 等项目内角色；
5. Service 和 DAO 继续校验目标资源的 `project_id`，不能只相信路径参数。

`shotgrid:project:all` 只扩大数据范围，不自动授予动作权限。镜头及资产分项开工均要求 `shotgrid:task:start` 和项目管理范围，并执行人工确认。排期写入要求独立 `shotgrid:task:schedule`，且操作者必须为当前项目 `director` 或具有 `has_all_scope` 管理范围；制作人员始终只读。版本 preflight/create 和失败提交重试仍必须满足“当前用户就是任务当前委派的活动 `creator` 本人”的业务门禁，平台超级管理员也不能代交或代重试。

任务动作与文件还要增加资源关系校验：

- 项目成员可以只读查看所属项目的镜头、资产、任务、版本、修改问题、处理说明、确认记录和文件，满足局域网项目协作；写动作仍按角色和任务负责人限制。
- 成员移除后立即失去项目读取和文件访问权；任务改派后旧负责人仍可作为项目成员只读查看，但立即失去提交和重试该任务的动作权，历史提交人身份和审计记录保留。
- 镜头及资产分项开工必须执行第 15.2 节的管理范围、人工确认及双/三版本门禁。版本 preflight/create 和重试提交仍执行 `TaskAssigneeDependency` 或等价 Service 校验，在写事务或正式创建锁内确认 当前用户属于任务制作人名单、项目成员为活动 `creator` 且平台账号有效；`director`、管理员、超级管理员和 `shotgrid:project:all` 均不得绕过本人提交要求。
- Shot Grid 文件下载接口在项目/任务授权通过后复用平台流式下载和 Range 能力；显式 deny ACL 仍优先，不能由项目权限绕过。

现有 `DataScopeDependency` 面向部门、用户和平台角色数据范围，不能代替项目成员关系。项目列表必须在查询中联结 `sg_project_member`；只有拥有 `shotgrid:project:all` 且显式请求全量范围时才能绕过成员过滤。

项目成员身份也不能自动授予平台文件下载权限。文件访问按第 17 节执行独立授权校验。

### 8.4 固定受管平台角色包

部署必须提供两个角色键唯一、启用且未删除的最小权限包；项目/成员专用服务只按角色键解析，不接受前端传入 `roleId` 或自定义角色键：

| `sys_role.role_key` | 项目角色映射 | 必需能力 | 角色包边界 |
| --- | --- | --- | --- |
| `shotgrid_admin` | `director` | 至少启用的 `shotgrid:navigation:list` 和一个启用的 Shot Grid 业务导航权限；按第 8.2 节为项目管理人配置所需 Shot Grid 项目/成员/业务对象/任务/审核权限 | 只是 Shot Grid 项目管理人接口包，不是平台超级管理员，也不授予跨项目范围 |
| `shotgrid_creator` | `creator` | 至少 `shotgrid:navigation:list`；按第 8.2 节配置项目只读、本人任务、版本提交/重试、文件下载等权限 | 只能结合活动项目成员和本人任务门禁使用 |

两个受管角色包都禁止包含：

- `*:*:*`；
- `shotgrid:project:all`；
- 任意 `system:*`；当前实现进一步拒绝所有不以 `shotgrid:` 开头的权限码；
- `shotgrid:storageRoot:add`、`shotgrid:storageRoot:edit`、`shotgrid:storageRoot:probe` 及后续等价的存储根管理写权限。

`shotgrid:storageRoot:list`、`shotgrid:storageRoot:query` 是受管角色包允许包含的只读例外；新增、修改、停用和探测仍由独立的 Shot Grid 存储管理员平台角色承担。跨项目平台管理员也必须使用独立、非受管角色；专用成员服务不得创建、修改或撤回这些角色。

后端必须在 `GET /shot-grid/project-role-options` 和每次项目创建、成员新增/恢复、项目角色变更及成员移除事务内重新校验：固定角色唯一、启用、未删除，至少包含启用的 `shotgrid:navigation:list` 和一个启用的 Shot Grid 业务导航权限，且不含上述禁用权限。配置不安全时失败关闭；不能因用户另有超级管理员角色就跳过固定角色包校验。项目归档不触发本轮角色同步，归档项目中的活动成员仍保留历史只读依赖。

某用户即使拥有 `shotgrid_admin`，在目标项目内不是活动 `director` 时仍不能执行总监写动作；某用户是 `director` 但平台包缺少对应接口权限时也必须拒绝。最终授权始终取“平台权限 ∩ 项目成员/项目角色 ∩ 资源归属/状态/`allowedActions`”。

### 8.5 菜单与独立业务端边界

`shot-grid-frontend` 是独立业务应用，不直接加载平台 `/getRouters` 返回的全部管理菜单。`sys_menu` 建立稳定 `route_name='ShotGrid'` 根目录，下设：

| 顺序 | 菜单 | 路由键 | 路径 |
| --- | --- | --- | --- |
| 1 | 工作台 | `workbench` | `/workbench` |
| 2 | 项目 | `projects` | `/projects` |
| 3 | 镜头管理 | `shots` | `/shots` |
| 4 | 资产库管理 | `assets` | `/assets` |
| 5 | 版本审核 | `reviews` | `/reviews` |
| 6 | 文件与 NAS | `files` | `/files` |

业务端通过以下专用接口获取当前用户有权看到的 Shot Grid 后代菜单：

```http
GET /shot-grid/navigation
Permission: shotgrid:navigation:list
```

- 后端继续复用 `sys_role_menu` 角色授权，只返回根节点 `ShotGrid` 范围内可见、启用的菜单；
- 响应返回稳定路由键，不向独立业务端注入任意 Vue 组件路径；
- 业务端使用白名单将路由键映射为本地异步组件；未知路由键拒绝注册并记录净化告警；
- 菜单管理负责标题、图标、顺序、显示、停用和角色授权；用户、角色、字典等系统管理菜单仍只由 `ruoyi-fastapi-frontend` 解析；
- 独立业务前端的项目创建和成员管理只调用 `/shot-grid/...` 专用接口；禁止调用 `/system/user/authRole`、`/system/role/*` 或任何其他 `/system/*` 读取/写入平台角色。平台用户、角色和菜单的通用管理仍留在 `ruoyi-fastapi-frontend`；
- MVP 不修改公共 `sys_menu` 增加应用字段；未来出现多个独立业务应用后再评审通用应用范围模型。

当前业务端已按上述六个 `routeKey` 建立固定本地注册表，并同时校验返回路径。未知键、重复键或路径不匹配项会被丢弃；后端返回值不能注入 Vue 组件。当前六个目标页面只展示“业务数据功能待接入、未使用 Mock 数据”的实施边界，不代表对应业务 CRUD 已完成。

### 8.6 平台字典种子与治理边界

首批平台字典：

| 字典类型 | 首批稳定值 | 用途 |
| --- | --- | --- |
| `sg_project_type` | `ai_short_film` | 项目类型，显示为 AI 影视短片 |
| `sg_aspect_ratio` | `16:9`、`21:9`、`2.39:1`、`9:16`、`1:1` | 项目画幅 |
| `sg_asset_type` | `Character`、`Environment`、`Prop` | 资产类型 |
| `sg_project_phase` | `planning`、`asset_production`、`shot_production`、`review`、`delivery`、`completed` | 项目当前阶段 |
| `sg_task_priority` | `low`、`normal`、`high`、`urgent` | 任务优先级 |

- 字典、菜单和按钮权限种子必须通过 PostgreSQL Alembic 数据迁移和 `sql/ruoyi-fastapi-pg.sql` 同步交付；
- 字典代码是 API 与数据库存储值，中文只用于显示；
- 任务、版本、提交、审核、存储和导入批次状态由 Service 状态机与数据库 `CHECK` 约束控制；如建立同名展示字典，也不得通过字典管理添加后端不支持的状态；
- 扩展项目类型或资产类型前必须同步评审目录、命名、Excel、数据库约束和前端映射，不能只在字典管理中增加一行。

## 9. API 通用契约

### 9.1 路由前缀

```text
/shot-grid
```

登录和平台用户信息继续使用：

```text
GET  /captchaImage
POST /login
GET  /getInfo
POST /logout
GET  /shot-grid/navigation
```

独立业务前端开发环境从 `/` 运行，并以 `/dev-api` 作为代理前缀；生产静态资源基路径固定为 `/shot-grid-app/`，API 前缀为 `/prod-api`。生产反向代理必须剥离 `/prod-api` 后再转发后端真实路径，例如浏览器请求 `/prod-api/getInfo` 时后端收到 `/getInfo`。`/shot-grid-app/` 是页面部署路径，不是后端 `/shot-grid` 业务 API 前缀。

### 9.2 请求与响应命名

- URL 路径使用 kebab-case 或资源复数名。
- 查询和 JSON 使用 camelCase。
- Python VO 使用 snake_case，通过 alias 输出 camelCase。
- 数据库使用 snake_case。
- 不在前端自行转换多套字段名称。

### 9.3 成功响应

单个资源：

```json
{
  "code": 200,
  "msg": "操作成功",
  "success": true,
  "time": "2026-08-07T16:00:00+08:00",
  "data": {}
}
```

分页列表：

```json
{
  "code": 200,
  "msg": "查询成功",
  "success": true,
  "time": "2026-08-07T16:00:00+08:00",
  "rows": [],
  "pageNum": 1,
  "pageSize": 20,
  "total": 0,
  "hasNext": false
}
```

### 9.4 失败响应

Shot Grid 失败响应继续保持平台统一 envelope，并在 `data` 中增加稳定 `errorKey`：

```json
{
  "code": 409,
  "msg": "数据已被其他用户修改，请刷新后重试",
  "success": false,
  "time": "2026-08-07T16:00:00+08:00",
  "data": {
    "errorKey": "SG_OPTIMISTIC_LOCK_CONFLICT"
  }
}
```

Shot Grid 模块内的错误响应遵守：

- Shot Grid 领域错误的 HTTP 状态与响应体 `code` 保持一致；
- `errorKey` 是前端业务分支的稳定依据；
- `msg` 是用户提示的兜底文本；
- `data.details` 可提供字段级错误等安全详情，但不得包含堆栈、SQL 或内部路径；
- 前端同时读取 HTTP 状态和响应体 `code`，兼容平台认证与接口授权以及其他模块仍可能存在的 HTTP 200 + body `code`。

`PreAuthDependency` 和 `UserInterfaceAuthDependency` 生成的平台认证、接口授权响应可以不包含 Shot Grid `errorKey`；前端应先执行平台统一错误处理，再处理 Shot Grid 领域错误。

独立业务前端统一把失败转换为 `ApiError`，并保留 `status`、`httpStatus`、`code`、`errorKey`、`data`、`details` 和原始响应。401 必须清除本地 `Admin-Token` 与身份/导航状态并回登录；403、404 和 5xx 分别进入无权限、页面不存在和服务异常路径，5xx 不得回退为空数据；409、413 和 416 保留为可区分的业务提示。

账号或导航初始化失败进入 `/service-unavailable?retry=...` 后，“重新加载”须使用既有站内地址校验和 Vue Router 返回原目标，再由路由守卫重试初始化；不能只刷新公开的异常页。保留目标的项目等查询参数，缺失、站外或异常页自身目标回退 `/`；重试期间禁止重复点击且不主动退出登录，服务持续失败仍保留恢复入口，401/403 继续按原权限规则处理。

现有 `ServiceException` 会进入平台通用异常处理并返回 HTTP 200，不能直接承载上述状态语义。后端实现必须新增 Shot Grid 领域异常及处理器，例如：

```text
ShotGridDomainException
├── httpStatus
├── errorKey
├── message
└── details
```

处理器必须生成完整统一 envelope，并设置真实 HTTP 状态；不得由各 Controller 重复拼装错误响应。

并发冲突、上传超限和 Range 错误必须保留真实 HTTP 409、413、416。`PreAuthDependency` 和 `UserInterfaceAuthDependency` 产生的认证、接口授权错误继续遵循平台现有响应方式；本阶段不改造全局认证契约。Shot Grid 自身的项目成员或项目角色拒绝访问，由领域异常处理器返回真实 HTTP 403。

### 9.5 分页查询

统一查询字段：

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `pageNum` | integer | 1 | 页码 |
| `pageSize` | integer | 20 | 每页数量，最大 100 |
| `orderByColumn` | string | 资源默认 | 白名单排序字段 |
| `isAsc` | string | `descending` | `ascending` 或 `descending` |
| `keyword` | string | 空 | 关键字 |

排序字段必须在后端白名单映射为 SQLAlchemy 列，不接受任意 SQL 字符串。

### 9.6 幂等性

以下写操作接受 `X-Idempotency-Key`：

- 创建项目；
- 重试项目或动态目录初始化；
- 镜头批量导入提交；
- 资产批量导入提交；
- 创建和重试版本提交；
- 审核动作；
- 创建审核单。

同一用户、同一业务动作、同一幂等键重复请求返回第一次结果，不重复创建记录。

幂等结果存储位置和 TTL 在后端实现设计时确定，默认使用 Redis。

### 9.7 独立业务前端认证与路由契约

- 自有登录页只提交账号、密码和按 `/captchaImage` 返回决定是否启用的验证码，不提供记住密码，不在 LocalStorage、SessionStorage 或 Pinia 中保存密码。
- Token 沿用平台 Cookie 名 `Admin-Token`，`path=/`，请求头使用 `Authorization: Bearer <token>`。同域不同路径部署可共享该 Cookie，但真实共享效果仍需在生产域、HTTPS 和浏览器策略下验收。
- 登录成功后必须依次完成 `/getInfo` 和 `/shot-grid/navigation` 初始化；刷新受保护路由时复用同一初始化流程，初始化并发请求只允许一个在途 Promise。
- 项目创建和成员新增/恢复、改角、移除的成功响应保持原有项目/成员模型，不增加权限刷新或跨会话推送字段。控制器在数据库事务成功提交后通过 `ApiCacheEvict(ApiGroup.USER_PERMISSION_MUTATION)` 清理平台身份、路由、用户、角色、菜单和数据范围相关接口缓存；项目创建只在业务响应码 202 时触发，成员写在业务成功码 200 时触发。
- `/shot-grid/navigation` 当前不使用接口缓存，但已打开的 SPA 会继续持有旧身份和导航 Pinia 快照，直到目标用户手动刷新页面、重新执行 `/getInfo` 与 `/shot-grid/navigation` 初始化或重新登录。数据库提交后的新请求必须按服务端最新授权结果执行；旧前端按钮显隐既不能继续授权已撤回动作，也不能证明新增权限尚未生效。
- `/getInfo` 后端只输出不含 `password` 的专用安全用户 VO；前端会话只保存 `userId`、`userName`、`nickName`、`avatar`、部门摘要、角色和权限列表。
- 范围导航只接受 `workbench`、`projects`、`shots`、`assets`、`reviews`、`files`，并映射到固定本地路径；无任何有效导航时进入 403，不得默认授予六项菜单。
- 退出无论后端调用是否成功都清理本地会话；后端错误仍向调用方报告，不能因本地清理而伪装退出接口成功。
- 项目、镜头与资产一级页已调用真实 API，均不包含失败回退 Mock；工作台已接入真实 `/tasks/mine`，`/tasks/:taskId` 已接入任务详情/编辑/等待开工和版本工作区，`/versions/:versionId` 使用 `reviews` 路由范围展示真实版本详情。版本审核一级页的审核列表/动作以及文件与 NAS 一级页仍是下一批真实 API 接入边界。
- 任务/版本列表、详情和异步操作必须使用 AbortController、请求/操作 generation 与任务/文件身份复核隔离迟到响应；同一 ID 切走再返回的 ABA 也不得覆盖新上下文。
- 版本上传的 `fileId`、幂等键、修改说明和 AI 参数只保存在当前组件内存，不写入 localStorage、sessionStorage 或持久 Pinia；相关写 API 设置 `repeatSubmit:false`，避免平台重复提交元数据持久化敏感命令。
- 二进制下载错误只在响应 Content-Type 为 JSON 且响应体不超过 64 KiB 时解析，并保留后端 `errorKey/details`；真实二进制不得被误当 JSON，临时 Object URL 使用后必须释放。
- 生产构建页面根路径固定为 `/shot-grid-app/`。仓库 Nginx 模板必须对该路径提供 SPA 深链回退，并将 `/prod-api/...` 剥离 `/prod-api` 后代理到后端。本批隔离运行已验证页面根路径和项目详情深链返回 200 `text/html`、`/prod-api/captchaImage` 返回 200 JSON；这只证明当前生产代理形态和项目管理子集，不代表完整部署或生产就绪。

## 10. 第一批项目 API

### 10.0 NAS 根目录选择与路径预览

平台管理端维护接口：

```http
GET  /shot-grid/admin/storage-roots
GET  /shot-grid/admin/storage-roots/{storageRootId}
POST /shot-grid/admin/storage-roots
PUT  /shot-grid/admin/storage-roots/{storageRootId}
POST /shot-grid/admin/storage-roots/{storageRootId}/probe
```

管理端只保存规范化 UNC 白名单，不保存用户名、密码或明文凭据。新增、路径变更或停用后重新启用时，健康状态必须回到 `unknown`；探测由 9099 后端服务账号在事务外创建、回读并删除随机临时文件，15 秒软超时后记录不可达。浏览器所在账号能打开共享目录不能替代后端探测。只有 `rootStatus=enabled` 且 `lastProbeStatus=healthy` 的根目录才能进入以下项目创建选项。

```http
GET  /shot-grid/storage-roots/options
POST /shot-grid/storage-roots/{storageRootId}/project-path-preview
Permissions:
  shotgrid:storageRoot:list
  shotgrid:project:add
```

普通项目创建人只能看到 `enabled` 且最近探测可用的根目录选项；响应包含规范化 `uncRootPath`，用于创建表单直接确认保存位置，但不返回 `credentialRef`、`rootPathKey` 或错误堆栈。

根目录选项响应只包含安全摘要：

```json
{
  "data": [
    {
      "storageRootId": 10,
      "rootCode": "PLAN_SMB",
      "rootName": "策划部",
      "protocol": "smb_unc",
      "uncRootPath": "\\\\192.168.10.64\\策划部",
      "lastProbeStatus": "healthy",
      "lastProbeTime": "2026-08-11T10:00:00"
    }
  ]
}
```

`lastProbeStatus=healthy` 是后端根目录配置与最近探测状态的筛选条件。仅在隔离数据库中写入该值的逻辑夹具不证明真实 SMB/UNC 已由正式 Windows Worker 账号访问或写入，不能作为 NAS/AD/共享 ACL 验收证据。

项目目录名称不单独采集，由项目名称唯一生成。前端在根目录或项目名称变化后自动防抖发起路径预览，不设置额外按钮。路径预览请求：

```json
{
  "projectType": "ai_short_film",
  "projectName": "罗刹夫人"
}
```

响应返回经规范化校验的目录名、完整路径预览和冲突状态：

```json
{
  "data": {
    "storageRootId": 10,
    "rootName": "策划部",
    "projectDirectoryName": "罗刹夫人",
    "projectRelativePath": "AI影视短片\\罗刹夫人",
    "projectPathPreview": "\\\\192.168.10.64\\策划部\\AI影视短片\\罗刹夫人",
    "pathConflict": false
  }
}
```

该 POST 是无副作用预览：不创建数据库记录、不创建目录，也不改变根目录探测状态。创建项目时必须重新锁定并校验根目录和路径冲突，不能信任旧预览结果。

管理员配置接口：

```http
GET  /shot-grid/admin/storage-roots
POST /shot-grid/admin/storage-roots
GET  /shot-grid/admin/storage-roots/{storageRootId}
PUT  /shot-grid/admin/storage-roots/{storageRootId}
POST /shot-grid/admin/storage-roots/{storageRootId}/probe
Permissions:
  shotgrid:storageRoot:list|query|add|edit|probe
```

探测必须在根目录下创建随机命名临时目录和小文件、完成读回后安全清理；清理目标必须经根路径校验。接口只返回净化诊断，不接受或返回明文凭据。

### 10.1 项目列表

```http
GET /shot-grid/projects
Permission: shotgrid:project:list
```

查询：

```text
pageNum
pageSize
keyword
projectStatus
orderByColumn = projectCode | projectName | deliveryDate | createTime
isAsc
```

普通用户只返回其成员项目。拥有 `shotgrid:project:all` 的平台管理员可以通过 `scope=all` 查看全部项目。

列表项最少返回：

```json
{
  "projectId": 1001,
  "projectCode": "LCFR",
  "projectName": "罗刹夫人",
  "projectType": "ai_short_film",
  "projectTypeName": "AI影视短片",
  "aspectRatio": "2.39:1",
  "plannedDurationMs": 510000,
  "deliveryDate": "2026-09-15",
  "projectStatus": "active",
  "currentPhase": "shot_production",
  "storageStatus": "ready",
  "myProjectRole": "director",
  "totalEpisodes": 2,
  "totalScenes": 8,
  "totalShots": 24,
  "totalAssets": 12,
  "totalAssetItems": 20,
  "completedShots": 11,
  "completedAssets": 5,
  "completedAssetItems": 8,
  "pendingReviewShots": 5,
  "pendingReviewAssets": 2,
  "pendingReviewAssetItems": 3,
  "revisionShots": 6,
  "revisionAssets": 3,
  "revisionAssetItems": 4,
  "unassignedShots": 2,
  "unassignedAssets": 4,
  "unassignedAssetItems": 5,
  "overallProgress": 43.2,
  "lockVersion": 0
}
```

统计字段为服务端聚合，只读。

### 10.2 创建项目

```http
POST /shot-grid/projects
Permission: shotgrid:project:add
Header: X-Idempotency-Key
```

请求：

```json
{
  "projectCode": "LCFR",
  "projectName": "罗刹夫人",
  "projectType": "ai_short_film",
  "projectDescription": "AI 影视短片项目",
  "aspectRatio": "2.39:1",
  "plannedDurationMs": 510000,
  "deliveryDate": "2026-09-15",
  "storageRootId": 10,
  "directorUserIds": [1],
  "members": [
    {"userId": 2, "projectRole": "creator"}
  ],
  "remark": ""
}
```

数据库事务：

1. 校验创建人平台权限。
2. 规范化并校验项目代号、类型、画幅，并使用项目名称生成目录名。
3. 锁定并重新校验 NAS 根目录已启用、路径未冲突。
4. 校验项目管理人和成员账号有效。
5. 创建 `sg_project` 和项目成员。
6. 锁定目标平台用户，按全部活动项目成员关系同步 `director -> shotgrid_admin`、`creator -> shotgrid_creator`；只为新建 `sys_user_role` 写 `sg_managed_user_role` 来源标记。
7. 创建 `sg_project_storage(initializing)` 和唯一 `initialize_project` 存储操作 Outbox。
8. 将 `platformRoleChanges` 写入操作日志并提交。

任何数据库步骤失败均回滚，不能产生没有项目管理人或没有存储绑定的项目。接口返回 HTTP 202：

```json
{
  "code": 202,
  "msg": "项目目录正在初始化",
  "success": true,
  "data": {
    "projectId": 1001,
    "projectStatus": "preparing",
    "storageStatus": "initializing",
    "statusUrl": "/shot-grid/projects/1001/storage"
  }
}
```

前端轮询或订阅存储状态；只有状态变为 `ready` 才显示“项目创建成功”并进入业务页面。初始化失败显示可重试错误，不得伪装成功。

控制器只在业务响应码 202 时清理 `ApiGroup.USER_PERMISSION_MUTATION`。响应不返回平台角色变化或权限刷新字段；目标成员已经打开的 SPA 仍需手动刷新或重新登录。

### 10.3 项目详情

```http
GET /shot-grid/projects/{projectId}
Permission: shotgrid:project:query
```

需要项目成员或 `shotgrid:project:all`。

返回项目基础信息、聚合统计、当前用户项目角色和允许动作集合。

建议响应包含：

```json
{
  "data": {
    "projectId": 1001,
    "projectCode": "LCFR",
    "projectName": "罗刹夫人",
    "projectDescription": "AI 影视短片项目",
    "projectStatus": "active",
    "storageStatus": "ready",
    "myProjectRole": "director",
    "allowedActions": [
      "project.edit",
      "member.manage",
      "scene.create",
      "shot.create",
      "version.review"
    ],
    "lockVersion": 0
  }
}
```

`allowedActions` 仅供界面体验，不能替代后端权限校验。

### 10.4 修改项目

```http
PUT /shot-grid/projects/{projectId}
Permission: shotgrid:project:edit
```

请求：

```json
{
  "projectName": "罗刹夫人",
  "projectDescription": "AI 影视短片项目",
  "projectType": "ai_short_film",
  "aspectRatio": "2.39:1",
  "plannedDurationMs": 510000,
  "deliveryDate": "2026-09-20",
  "currentPhase": "shot_production",
  "remark": "",
  "lockVersion": 0
}
```

项目状态不能通过本接口修改，只能使用独立的启动、完成和归档动作。项目代号、NAS 根目录、项目目录名和路径快照也不能通过本接口修改；请求携带这些额外字段时返回 422。项目已经存在正式版本时，项目类型和画幅也禁止普通修改；如确有需要，必须使用独立管理员动作、迁移方案和审计。

### 10.5 归档项目

```http
POST /shot-grid/projects/{projectId}/archive
Permission: shotgrid:project:archive
```

请求：

```json
{
  "reason": "项目已经交付",
  "lockVersion": 3
}
```

归档不物理删除项目、版本和文件。归档后默认只读。

归档成功时设置 `project_status = 'archived'`，保留 `del_flag = '0'`，并按 `lockVersion` 执行乐观锁更新。MVP 不提供恢复归档接口。

项目归档不在本轮平台角色同步触发链。归档项目中的 `member_status='active'` 成员仍保留历史只读访问，其项目角色继续计入受管平台角色依赖；归档接口不得据此撤回 `sys_user_role`。

### 10.6 项目概览

```http
GET /shot-grid/projects/{projectId}/overview
Permission: shotgrid:project:overview
```

返回《项目需求规格与业务规则》第 13 节冻结的全部统计。统计仅包含当前项目 `del_flag='0'` 且未归档的集、场次、镜头、资产和制作分项，由后端统一聚合；`overallProgress` 分母为 0 时返回 `0.0`。`completedAssets` 表示所有活动制作分项均已完成且至少存在一个制作分项的资产数；待审核、待修改资产表示至少一个制作分项处于对应状态。

```text
overallProgress =
  (completedShots + completedAssetItems)
  / (totalShots + totalAssetItems)
  * 100
```

结果保留一位小数；前端不得按当前分页数据重新计算。

### 10.7 项目存储状态、路径与重试

```http
GET  /shot-grid/projects/{projectId}/storage
POST /shot-grid/projects/{projectId}/storage/retry
GET  /shot-grid/projects/{projectId}/storage/operations
GET  /shot-grid/projects/{projectId}/storage/operations/{operationId}
POST /shot-grid/storage-operations/{operationId}/retry
Permissions:
  shotgrid:storage:path
  shotgrid:storage:retry
```

- 状态接口对项目成员或 `shotgrid:project:all` 返回 `storageStatus`、最近净化错误、`lockVersion` 和更新时间；不返回凭据、根路径键、租约或内部临时路径。项目管理人/管理员可在任一存储状态查看完整项目路径快照；制作人员只有在 `ready` 时获得该路径，初始化中或失败时返回 `projectPathSnapshot=null`。
- 制作人员不能执行目录重试。项目详情的 `allowedActions` 只有在存储状态确为 `failed`、项目未归档且当前用户同时满足项目角色与平台 `shotgrid:storage:retry` 权限时才包含 `storage.retry`。
- 项目重试只允许 `failed` 状态，请求必须携带 `X-Idempotency-Key`，正文固定为：

```json
{
  "lockVersion": 3,
  "reason": "NAS 权限已修复，重新确认项目目录"
}
```

- 项目重试在同一短事务锁定项目及存储绑定，校验项目未归档、乐观锁、没有活动项目目录操作后，新建项目级 `reconcile_directory(pending)`，把存储改回 `initializing`、清除旧错误并写操作日志。旧 `initialize_project`/失败操作不覆盖、不删除。
- 动态目录重试正文只包含非空 `reason`，同时要求 `X-Idempotency-Key`。它只接受最终 `failed` 且 `aggregateType` 为 `episode|shot|asset` 的来源操作；后端重新校验项目未归档、项目根存储仍 `ready`、业务对象仍存在、当前目录快照等于来源目标且不存在活动同聚合操作，再新建同聚合的 `reconcile_directory(pending)`。
- 两个重试接口均返回真实 HTTP 202，`data` 包含 `operationId`、`projectId`、`operationStatus`、`replayed` 和可查询详情的 `statusUrl`。同一用户、作用域、`X-Idempotency-Key` 和规范化命令重放首次受理结果；同键不同正文返回 `SG_IDEMPOTENCY_CONFLICT`。
- 操作分页和详情只对项目管理人或具有全项目范围且拥有接口权限的管理员开放。分页支持 `operationType`、`operationStatus`、`keyword`、`pageNum`、`pageSize`、`orderByColumn` 和 `isAsc`；`keyword` 只匹配相对路径快照、稳定错误键和净化错误摘要。排序字段白名单为 `operationId|createTime|updateTime|nextRetryTime`，默认 `orderByColumn=createTime`、`isAsc=descending`，相同创建时间再按 `operationId` 倒序。响应只返回操作类型、聚合目标、相对路径快照、状态、尝试次数、重试/开始/完成时间及净化错误，不返回 `leaseOwner`、`leaseUntil`、内部幂等键、凭据引用或服务器绝对路径。

### 10.8 启动与完成项目

```http
POST /shot-grid/projects/{projectId}/start
POST /shot-grid/projects/{projectId}/complete
Permissions:
  shotgrid:project:start
  shotgrid:project:complete
```

两者均携带 `lockVersion`。启动要求存储已 `ready`；完成要求所有纳入交付的活动镜头和资产制作分项均有 `completed` 任务及唯一 `final` 版本。失败返回尚未完成对象的安全汇总，不返回无界列表。

## 11. 第一批项目成员 API

### 11.0 项目角色选项

```http
GET /shot-grid/project-role-options
Permission: shotgrid:project:add

GET /shot-grid/projects/{projectId}/role-options
Permission: shotgrid:member:add OR shotgrid:member:edit
Project role: director
```

第一条供创建项目使用；第二条供已有项目的成员新增/恢复和角色修改使用，并校验当前用户对目标项目仍是 `director`。两个接口都实时解析并安全校验固定平台角色包，成功时按 `director`、`creator` 稳定顺序返回：

```json
{
  "code": 200,
  "msg": "操作成功",
  "success": true,
  "time": "2026-08-18T16:00:00+08:00",
  "data": [
    {
      "projectRole": "director",
      "projectRoleLabel": "项目管理人",
      "systemRoleId": 10,
      "systemRoleKey": "shotgrid_admin",
      "systemRoleName": "Shot Grid 项目管理人"
    },
    {
      "projectRole": "creator",
      "projectRoleLabel": "制作人员",
      "systemRoleId": 11,
      "systemRoleKey": "shotgrid_creator",
      "systemRoleName": "Shot Grid 制作人员"
    }
  ]
}
```

`systemRoleId/systemRoleKey/systemRoleName` 是安全投影，只供显示、诊断和固定映射完整性校验；项目创建和成员写请求仍只提交 `projectRole`。任一固定角色缺失、重复、停用/删除或权限包不安全时，接口以第 19 节稳定 503 错误失败关闭，不返回部分选项，前端禁用相关写表单且不得回退硬编码角色或调用 `/system/*`。

### 11.0.1 存量平台角色对账

```http
POST /shot-grid/platform-role-bindings/reconcile
Permissions: shotgrid:project:all AND system:user:edit
```

该接口只供平台管理员在 `20260818_12` 迁移完成并配置好两个固定角色后，对存量活动成员和历史来源标记执行一次全事务对账。服务按用户 ID 稳定加锁，复用成员写链的增量授权、外部关系保留和来源标记撤权规则；任一固定角色配置异常或任一用户同步失败时整体回滚。响应只返回处理用户数、变更用户数以及新增、撤回、依赖保留、外部保留的绑定计数，不返回用户清单或完整角色实体。成功提交后清理 `ApiGroup.USER_PERMISSION_MUTATION`，已打开的 SPA 仍需刷新或重新登录。

### 11.0.2 成员候选分页

```http
GET /shot-grid/member-candidates?pageNum=1&pageSize=20&keyword=杨景锋
Permission: shotgrid:project:add

GET /shot-grid/projects/{projectId}/member-candidates?pageNum=1&pageSize=20&keyword=杨景锋&deptId=100
Permission: shotgrid:member:add
Project role: director
```

第一条用于创建项目选择项目管理人和初始成员；第二条用于已创建项目的成员维护，并额外执行项目管理人角色校验。二者都不等于某个项目的活动成员列表，均通过 `DataScopeDependency(SysUser)` 约束候选范围，并支持可选的精确 `deptId` 过滤。创建项目页面必须提交当前登录账号的部门 ID，只展示同部门候选；计划总时长和交付日期不属于创建主流程输入。接口只返回未删除、未停用且当前操作者有权选择的 `sys_user` 安全投影。分页响应 `rows` 中单项为：

```json
{
  "userId": 2,
  "userName": "yangjingfeng",
  "nickName": "杨景锋",
  "avatar": "",
  "deptId": 100,
  "deptName": "制作部"
}
```

响应不得包含密码、手机号、邮箱、登录 IP、盐、Token 或其他认证字段。候选查询只解决安全选人；项目创建和添加/恢复成员事务继续应用同一 `DataScope(SysUser)`，重新校验账号状态与项目角色。成员添加、修改和移除在锁定项目行后还必须重新校验操作者仍为 `director`，不能只依赖 Controller 进入时的角色结果。

### 11.1 成员列表

```http
GET /shot-grid/projects/{projectId}/members
Permission: shotgrid:member:list
```

可选查询参数：`projectRole=director|creator`。传入时只返回指定项目角色的活动成员；不传时返回该项目全部活动成员。例如，制作人员列表使用：

```http
GET /shot-grid/projects/{projectId}/members?projectRole=creator
```

返回：

```json
{
  "rows": [
    {
      "userId": 1,
      "userName": "director",
      "nickName": "项目管理人",
      "avatar": "",
      "deptId": 100,
      "deptName": "导演组",
      "projectRole": "director",
      "producerCode": null,
      "joinedTime": "2026-08-07T16:00:00+08:00",
      "accountStatus": "0"
    }
  ]
}
```

### 11.2 添加成员

```http
POST /shot-grid/projects/{projectId}/members
Permission: shotgrid:member:add
```

请求：

```json
{
  "userId": 2,
  "projectRole": "creator"
}
```

重复添加同一用户返回冲突，不静默覆盖其项目角色。

新增或恢复成员时，服务在同一事务内按全部活动项目成员关系增量同步目标用户的平台角色。若当前需要的映射关系原已存在则记录为 `requiredPreservedRoleKeys`；无来源标记的外部关系仍不补标记、不取得撤回权。只有关系已不再被活动成员需要且没有来源标记时才记录为 `externalPreservedRoleKeys`。成功后控制器清理 `ApiGroup.USER_PERMISSION_MUTATION`。成员响应仍是 `ShotGridProjectMemberModel`，不暴露平台角色变更明细。

### 11.3 修改成员角色

```http
PUT /shot-grid/projects/{projectId}/members/{userId}
Permission: shotgrid:member:edit
```

请求：

```json
{
  "projectRole": "creator"
}
```

`projectRole` 显式 `null` 非法。当前 Shot Grid 前端不提交独立 `producerCode`；同名响应字段不得作为分配、匹配或文件命名依据。

角色确有变化时，服务先在未提交事务中更新成员角色，再按更新后的全部活动成员关系同步；同步同一用户时先建立仍需但缺失的新映射，再判断旧映射是否可撤回。仍被其他活动成员关系依赖时记录 `requiredPreservedRoleKeys`，无依赖但关系没有来源标记时记录 `externalPreservedRoleKeys`。`grantedRoleKeys/revokedRoleKeys/requiredPreservedRoleKeys/externalPreservedRoleKeys` 只进入领域审计 `platformRoleChanges`，不进入成员成功响应。

### 11.4 移除成员

```http
DELETE /shot-grid/projects/{projectId}/members/{userId}
Permission: shotgrid:member:remove
```

规则：

- 不能移除最后一名项目管理人。
- 用户仍负责活动任务时返回冲突，先完成任务转交。
- 成功后仅将成员关系软移除并保留历史任务引用；重新加入同一用户会复用并恢复原成员关系。
- 成员移除后立即失去项目查询和业务动作权限。
- 软移除后在同一事务内按目标用户全部活动项目成员关系重算固定角色依赖；只有关系带 `sg_managed_user_role` 来源标记且已无任何活动成员依赖时才撤回，外部平台角色和仍被其他项目依赖的角色保留。
- 领域审计记录 `platformRoleChanges`，数据库提交后控制器清理 `ApiGroup.USER_PERMISSION_MUTATION`；目标用户已打开的 SPA 仍需手动刷新身份和导航。
- 文件访问授权同步策略在 17.1 决策关闭后执行。

## 12. 第一批集与场次 API

### 12.1 集列表与创建

```http
GET  /shot-grid/projects/{projectId}/episodes
POST /shot-grid/projects/{projectId}/episodes
Permissions:
  shotgrid:episode:list
  shotgrid:episode:add
```

创建请求：

```json
{
  "episodeNo": 1,
  "episodeName": "第一集",
  "description": "",
  "sortOrder": 10
}
```

响应派生：

```text
episodeCode = "EP" + episodeNo 左侧补零至至少 3 位（镜头业务文件名使用）
storageDirName = "EP" + episodeNo 左侧补零至至少 2 位（NAS 目录使用）
```

创建集的数据库事务同时创建 `ensure_episode_directory` Outbox，接口返回目录状态。实体创建成功但目录尚未就绪时不得把 `directoryStatus` 伪装为 `ready`。

### 12.2 修改与归档集

```http
PUT  /shot-grid/projects/{projectId}/episodes/{episodeId}
POST /shot-grid/projects/{projectId}/episodes/{episodeId}/archive
Permissions:
  shotgrid:episode:edit
  shotgrid:episode:archive
```

修改和归档必须携带 `lockVersion`。存在活动场次时默认禁止归档。

### 12.3 场次列表

```http
GET /shot-grid/projects/{projectId}/episodes/{episodeId}/scenes
Permission: shotgrid:scene:list
```

支持：

```text
keyword
pageNum
pageSize
orderByColumn = sceneNo | sceneName | sortOrder | createTime
isAsc
```

返回集摘要和镜头数聚合字段。

### 12.4 创建场次

```http
POST /shot-grid/projects/{projectId}/episodes/{episodeId}/scenes
Permission: shotgrid:scene:add
```

请求：

```json
{
  "sceneNo": 1,
  "sceneName": "舱室惊醒",
  "description": "低温休眠舱液压阀爆开。",
  "sortOrder": 10
}
```

### 12.5 场次详情、修改与归档

```http
GET  /shot-grid/projects/{projectId}/scenes/{sceneId}
PUT  /shot-grid/projects/{projectId}/scenes/{sceneId}
POST /shot-grid/projects/{projectId}/scenes/{sceneId}/archive
Permissions:
  shotgrid:scene:query
  shotgrid:scene:edit
  shotgrid:scene:archive
```

修改和归档必须携带 `lockVersion`。存在活动镜头时默认返回冲突。归档成功时设置 `lifecycle_status = 'archived'`，保留 `del_flag = '0'`。

## 13. 第一批镜头 API

### 13.0 项目内镜头制作人选项

```http
GET /shot-grid/projects/{projectId}/shot-assignee-options
Permission: shotgrid:shot:list
Project access: required
```

查询：`pageNum`、`pageSize`、`keyword`。返回标准顶层分页字段 `rows/pageNum/pageSize/total/hasNext`；每行只包含：

```json
{
  "userId": 2,
  "userName": "xiaoliang",
  "nickName": "晓亮",
  "avatar": null,
  "deptId": 103,
  "deptName": "制作组",
  "projectRole": "creator",
  "producerCode": "XL"
}
```

服务端只返回 `projectRole=creator`、`memberStatus=active` 的项目成员以及状态正常且未删除的平台账号；`keyword` 只匹配登录账号和昵称。兼容字段 `producerCode` 由 `sys_user.nick_name` 派生。该接口是独立委派/改派的分页安全选项，不返回联系方式、认证字段或完整用户实体，也不替代任务分配事务内对账号、成员、项目角色和用户昵称的重新校验。镜头创建、编辑和 Excel 导入不调用该选项，也不接收制作人；项目管理人不能作为镜头制作人。

### 13.1 镜头列表

```http
GET /shot-grid/projects/{projectId}/shots
Permission: shotgrid:shot:list
```

- 2026-09-08 镜头列表新增 `shotNoStart/shotNoEnd` 数值闭区间筛选：位于场次后，两端均可空，单端表示无另一侧边界；填写值须为 PostgreSQL INTEGER 范围内的正整数，起始不能大于结束。前端使用 ElForm/ElFormItem 与 ElInput 校验、统一查询和重置，后端 VO 复核并在 DAO 用参数化 SQLAlchemy 条件 `shot_no >= start` / `shot_no <= end` 过滤；原项目范围、权限、分页及编号显示不变。区间查询禁止整场自动加载与拖拽排序，表格/卡片/故事板及排期查询均传递范围。无需表结构迁移。

查询：

```text
pageNum
pageSize
keyword
episodeId
sceneId
shotNoStart
shotNoEnd
shotStatus
assigneeUserId
assetId
orderByColumn = episodeNo | sceneNo | shotNo | sortOrder | durationMs | updateTime
isAsc
```

同一接口支持表格、卡片和故事板。前端不得为三种视图建立三套数据源。`orderByColumn=sortOrder` 时，服务端先按集编号 `episodeNo` 升序排列，再按场次编号 `sceneNo` 升序排列，最后按场内镜头 `(sortOrder, shotNo, shotId)` 排列，禁止仅按镜头排序键跨集或跨场交错。

列表项顶层返回可空的 `expectedStartTime`、`expectedEndTime`，直接投影唯一镜头任务的预期时间，无任务或未设置时为 `null`。镜头表在“制作内容”列后展示“开始时间”“结束时间”，管理人与制作人均可读取，不额外查询每行详情。资产树表在“说明”列后展示这两个时间，从懒加载分项的 `task.expectedStartTime/expectedEndTime` 读取。两表的独立“时间状态”列使用 Element Plus `fixed="right"` 固定在“制作人”列前；父资产开始、结束两列为空，不以子项时间代替，时间状态通过 `itemTimeGroups` 汇总所有活动分项，收起与展开保持一致。表格时间状态按预期结束时间复用第 15.2 节的 24 小时预警规则，未设置范围时不使用旧 `dueDate` 冒充精确结束时间；旧日期仍在详情明确标注。

列表项：

```json
{
  "shotId": 3001,
  "projectId": 1001,
  "episodeId": 1501,
  "episodeNo": 1,
  "episodeCode": "EP001",
  "sceneId": 2003,
  "sceneNo": 1,
  "sceneCode": "001",
  "sceneName": "舱室惊醒",
  "shotNo": 1,
  "shotCode": "0001",
  "storageDirName": null,
  "directoryStatus": "not_created",
  "durationMs": 6000,
  "shotSize": "中近景",
  "cameraPosition": "低机位",
  "cameraMovement": "缓慢推进",
  "focalLength": "35/25",
  "description": "舱室内主角惊醒",
  "environmentAssets": [
    {"assetId": 4001, "assetName": "动力舱室内"}
  ],
  "characterAssets": [
    {"assetId": 4002, "assetName": "主角"}
  ],
  "dialogue": "",
  "soundEffect": "警报声、蒸汽泄压声",
  "colorReference": "冷蓝主色，红色警报光",
  "remark": "面部需保持一致",
  "sortOrder": 100,
  "sequencePosition": 1,
  "status": "reviewing",
  "assignee": {
    "userId": 2,
    "nickName": "杨景锋",
    "producerCode": "YJF"
  },
  "thumbnail": {
    "fileId": "5ed39e04-2f29-45ab-a58c-4f8168f5131a",
    "name": "WGZR_EP001_001_0001_YJF_V004-thumbnail.jpg",
    "url": "/shot-grid/versions/9004/files/5ed39e04-2f29-45ab-a58c-4f8168f5131a/download"
  },
  "latestVersion": {
    "versionId": 9004,
    "versionNumber": "V004",
    "status": "pending_review",
    "businessFileName": "WGZR_EP001_001_0001_YJF_V004.mp4"
  },
  "latestFeedback": {
    "noteId": 12003,
    "content": "人物起身动作需要更快",
    "noteStatus": "open",
    "createTime": "2026-08-07T16:00:00"
  },
  "assetCount": 3,
  "lockVersion": 1
}
```

### 13.2 创建镜头

```http
POST /shot-grid/projects/{projectId}/shots
Permission: shotgrid:shot:add
```

请求：

```json
{
  "sceneId": 2003,
  "durationMs": 6000,
  "shotSize": "中近景",
  "cameraPosition": "低机位",
  "cameraMovement": "缓慢推进",
  "focalLength": "35/25",
  "description": "舱室内主角惊醒",
  "dialogue": "",
  "soundEffect": "警报声、蒸汽泄压声",
  "colorReference": "冷蓝主色，红色警报光",
  "remark": "面部需保持一致",
  "shotNo": 30,
  "assetIds": [4001, 4002]
}
```

事务：

1. 校验项目、集、场次和资产归属。
2. `shotNo` 必填且为 1..214748364 的整数（排序键为编号乘 10）。项目锁内校验同场次全部未删除记录不重号，冲突返回 409 / `SG_SHOT_NO_CONFLICT`；允许任意起号、跳号和乱序，不接受 `sequencePosition/sortOrder`，不重排其他镜头。
3. 新镜头的 `storageDirName` 保持为空，不创建 NAS 目录操作。
4. 创建镜头。
5. 创建镜头资产关系。
6. 将镜头聚合状态保持为 `unassigned`；创建接口不接受 `assigneeUserId`，也不创建任务。
7. 写操作日志并提交。

镜头或关系创建失败时必须整体回滚。响应返回 `storageDirName=null` 和 `directoryStatus=not_created`；项目管理人后续通过第 15.1 节独立委派，第一次委派才创建 `not_started` 的唯一任务。

### 13.3 镜头详情

```http
GET /shot-grid/projects/{projectId}/shots/{shotId}
Permission: shotgrid:shot:query
```

返回：

- 镜头基础字段；
- 场次摘要；
- 关联资产；
- 任务摘要；
- 最新版本摘要；
- 聚合状态；
- 当前用户允许动作。

完整历史版本、修改问题、逐版本处理说明和确认记录使用独立分页接口，不在一个详情请求中无界返回。

### 13.4 修改镜头

```http
PUT /shot-grid/projects/{projectId}/shots/{shotId}
Permission: shotgrid:shot:edit
```

请求包含可修改的制作字段、完整 `assetIds` 和 `lockVersion`。普通修改只允许目标未分配或唯一任务仍为 `not_started`；任务进入 `preparing/in_progress/pending_review/revision/completed` 后详情不再返回 `shot.edit`，列表隐藏编辑入口，直接调用接口返回 HTTP 409 / `SG_SHOT_EDIT_PRODUCTION_STARTED`。普通修改不允许变更 `sceneId`、`shotNo` 或 `sequencePosition`；镜序只通过下方场内重排动作修改，避免表单与拖拽出现两套心智模型。

表格拖拽使用独立动作，不得为了排序补齐并覆盖整份镜头表单：

```http
PUT /shot-grid/projects/{projectId}/shots/{shotId}/sequence
Permission: shotgrid:shot:edit
Project role: director
```

```json
{
  "sequencePosition": 2,
  "lockVersion": 1
}
```

服务端锁定项目和目标镜头所属场次的活动镜头，校验位置范围与目标镜头乐观锁，并计算被移动区间。区间内镜头只能是未分配或任务仍为 `not_started`；任一镜头已进入 `preparing/in_progress/pending_review/revision/completed` 或已有版本/文件时整个动作拒绝。校验通过后，服务端同步场内 `sequencePosition`、`shotNo` 和 `shotCode`，保证第 N 镜始终是 `{N:04d}`，被顺移镜头同时推进 `lockVersion`。无目录镜头在事务内直接改号；如区间内存在历史冻结目录，则投递受控 NAS 迁移 Outbox，迁移成功后再原子切换目录快照与编号。

拖拽只在主动进入“排序模式”且表格已筛选到具体集和具体场次、没有关键字/状态/制作人附加筛选、使用升序排序且已加载完整场次时启用。前端按每页最多 100 条读取全部结果，单场超过 2000 条或仍在加载时禁用拖拽；完整加载后隐藏分页，提交的 `sequencePosition` 必须是整场位置。成功或失败后都重新读取完整场次。不再向用户暴露与拖拽分离的“按当前顺序重新编号”常规动作；下列接口仅保留为历史客户端兼容和人工修复通道：

```http
POST /shot-grid/projects/{projectId}/shots/renumber
Permission: shotgrid:shot:edit
Project role: director
```

```json
{"sceneId": 2003}
```

兼容动作使用与拖拽相同的“未开始制作”门禁，`not_started` 任务不构成阻断。无目录镜头直接在事务内连续化；已有冻结目录时才进入 `migrating` 并执行两阶段 NAS 迁移。操作及映射写入审计，失败不得出现“数据库已改号但目录未迁移”的半完成状态。

### 13.5 删除镜头

```http
POST /shot-grid/projects/{projectId}/shots/{shotId}/archive
Permission: shotgrid:shot:archive
```

单条删除与批量删除先锁定所有目标镜头，再按场次锁定完整活动镜头集合。每场从最早删除位置到场尾只能包含尚无任务或唯一任务状态为 `not_started`、且没有版本/文件的镜头；任务一旦进入 `preparing`、`in_progress`、`pending_review`、`revision` 或 `completed` 就必须整批拒绝。受影响区间任一镜头已有 `storage_dir_name` 时以 `SG_SHOT_DELETE_DIRECTORY_EXISTS` 整体拒绝，删除链不得隐式迁移 NAS 目录。

删除采用逻辑归档，不物理删除镜头；存在的 `not_started` 任务在同一事务中软删除。目标镜头同时设置 `lifecycle_status = 'archived'` 和 `del_flag = '2'`，随后在同一事务中把该场剩余活动镜头连续化为 `0001..NNNN` 并推进受影响行 `lockVersion`，从而既释放活动唯一索引又不留下编号空洞。`20260813_09` 只回填没有活动任务且没有正式版本的历史误删镜头，已有制作历史的归档镜头不自动释放编号。

```http
POST /shot-grid/projects/{projectId}/shots/batch-delete
Permission: shotgrid:shot:archive
```

请求为 `items[{shotId,lockVersion}]`，最多 200 项，不允许重复镜头；服务端按镜头 ID 固定顺序加锁，任何一项不存在、锁版本冲突或任务已经开始时整批回滚。

### 13.6 批量分配镜头制作人

```http
POST /shot-grid/projects/{projectId}/shots/batch-assign
Permission: shotgrid:task:assign
Project role: director
```

请求：

```json
{
  "assigneeUserId": 2,
  "items": [
    {"shotId": 3001, "taskLockVersion": null},
    {"shotId": 3002, "taskLockVersion": 4}
  ]
}
```

`items` 最多 200 项且镜头 ID 不得重复。尚未创建任务的镜头传 `taskLockVersion=null`，已有任务必须提交列表响应中的当前 `taskLockVersion`。服务端按镜头 ID 固定顺序锁定目标，逐项复用单镜头分配的制作人员资格、任务状态、未完成版本提交和乐观锁规则；首次分配创建唯一 `shot_video` 任务，改派更新原任务。整批只写一条批量审计并在一个事务中提交，任一项失败时全部回滚。

响应返回 `assignedShotIds`、`assignedCount`、`createdTaskCount` 和 `reassignedTaskCount`。

### 13.7 独立业务端已实现交互边界

- `/shots` 先选择可访问项目，再加载项目详情、集列表和第 13.0 节制作人选项；集选择驱动场次分页。关键字、集、场次、聚合状态、制作人、排序和服务端分页统一传给第 13.1 节列表。
- 表格、卡片和故事板只切换同一批 `rows` 的表现形式，不发出三套语义不同的查询。项目切换、筛选变化、预检完成后的刷新和组件卸载会中止旧请求，迟到响应不得污染新项目上下文；切换项目还必须关闭创建/导入弹窗，清空旧项目的预检 Token、幂等键、选中行和问题明细。创建、导入、编辑和分配弹窗在项目/镜头 ID 之外还冻结单调递增的 `operationGeneration`；同一 ID 切走再返回并重开同类弹窗时，旧实例的迟到 `saved/imported/assigned/refresh` 事件不得关闭新弹窗或刷新当前上下文。
- `/projects/{projectId}/shots/{shotId}` 使用真实详情并保留独立深链。表格、卡片和故事板中的详情入口在当前列表右侧打开可调整宽度的抽屉，复用同一详情组件和接口；关闭抽屉销毁实例并中止详情请求，编辑、分配或删除成功后同步刷新列表，不丢失当前筛选与分页。表格行同时提供编辑和删除，首列可选择当前页中允许分配或删除的镜头；列表上方提供制作人下拉、批量分配和批量删除。批量分配只提交用户当前明确勾选的镜头，不隐式修改筛选结果的其他页；创建/编辑弹窗、分配/改派弹窗、批量分配和删除动作调用第 13.2、13.4、13.6、15.1、13.5 节接口。按钮同时参考平台权限、项目角色、存储状态、项目状态和后端 `allowedActions`，但不替代服务端授权。
- 镜头时长在界面按秒输入时最多保留三位小数，转换为安全整数毫秒后提交，不用浮点字符串或格式化文本作为持久值。
- `thumbnail.url` 只接受 `/shot-grid/versions/{versionId}/files/{fileId}/download` 形式的受保护相对路径。前端必须通过统一请求层获取 Blob 并创建临时 Object URL；403/404 显示安全占位，取消、项目/镜头切换和卸载时中止请求并释放 Object URL。禁止直接用 `<img src>` 绕过 Bearer Token，也禁止持久化 Blob。
- 导入弹窗下载本节冻结模板，上传 `.xlsx` 后展示工作簿级与行级错误/警告，并按 Sheet 管理 `selectedRows[{sheetName,rowNumber}]`。明文 `importToken` 与稳定 `X-Idempotency-Key` 只存在当前组件内存；同一次 commit 重试复用该键，重新选择文件会建立新预检会话。页面显示后端的创建/复用/任务/资产需求/目录操作统计，不从选中行数猜测结果。

## 14. 镜头导入契约

导入分为“预检查”和“正式提交”，不能读取 Excel 后由前端直接循环创建。

模板下载：

```http
GET /shot-grid/imports/shots/template
Permission: shotgrid:shot:import
```

成功响应为 `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` 二进制，不套统一 JSON envelope；响应包含下载文件名 `镜头导入模板-shot-v3.xlsx` 和 `X-Shot-Grid-Template-Version: shot-v3`。应用层传输加密中间件只精确放行该路径的 GET，以便浏览器按 Blob 下载；POST、子路径和镜头 preview/commit JSON 不得因共同前缀被放宽。资源缺失或摘要不一致时返回 HTTP 503 / `SG_IMPORT_TEMPLATE_UNAVAILABLE`。

部署资源固定为后端包内 `module_shot_grid/resources/templates/shot-v3.xlsx`，SHA-256 为：

```text
23FF46F60BD4E52A7C3B9350F89882BB18963C92823AC40AFE601AC1553204F8
```

当前 v2 模板为匿名业务模板，主数据区固定为 A:O 15 列且不含“制作人”；旧 `shot-v1.xlsx`、`shot-v2.xlsx` 只保留为历史资源，不再由服务下载。解析统计仍应为 total 24、valid 24、warning 0、error 0、2 集、8 场、24 镜头，但不会解析、匹配或返回制作人。摘要与内容测试同时扫描驱动器绝对路径、`file:` URI、UNC、个人/组织、应用属性和 `x15ac:absPath`，禁止部署模板重新泄露本地或网络环境信息。

### 14.1 预检查

```http
POST /shot-grid/projects/{projectId}/shots/import/preview
Content-Type: multipart/form-data
Permission: shotgrid:shot:import
```

输入与工作簿边界：

- MVP 正式模板和保证支持的格式为 `.xlsx`；当前契约以后端包内 v2 模板为准，不承诺 `.xls` 或 `.csv`；
- 镜头模板版本固定为 `shot-v3`；资产模板版本固定为 `asset-v2`。不能把 WPS 元数据当作模板版本；
- 单文件默认上限为 10 MiB、ZIP 条目 256、解压总量 64 MiB、单条目压缩比 200；单工作簿业务数据行默认上限为 10000 行，预览 Token 默认有效 1800 秒；
- `openpyxl` 前必须流式扫描全部 OOXML Sheet（含隐藏 Sheet）。默认上限为：物理行 12000、单元格/共享字符串条目 200000、XML 元素 1000000、单 Sheet 列号 128、合并区域 20000、合并展开单元格 200000、单格文本 10000 字符、共享字符串引用展开后的文本总量 8000000 字符；Redis Token 载荷和 HTTP 预览 JSON 的 UTF-8 大小均不得超过 16 MiB；这些阈值可由部署配置收紧，但不得由请求放宽；
- ZIP 条目默认最多 256 个、解压后总大小默认最多 64 MiB、单条目压缩比默认最多 200；必须拒绝目录穿越、外部链接、业务单元格公式和压缩炸弹；
- 上传文件只用于临时解析，不立即成为业务附件。
- preview 普通读取项目状态并拒绝 `projectStatus=completed|archived`，返回 HTTP 409 / `SG_INVALID_STATE_TRANSITION`；它不加项目行锁，前端隐藏入口只是体验优化。
- 每个可见 Sheet 表示一集，Sheet 名必须匹配 `^EP(\d{3,})$`，例如 `EP001`、`EP002`；解析后的集号必须大于 0。
- 导入器遍历全部可见业务 Sheet；规范化后集号重复、Sheet 名不合法或业务 Sheet 缺少主表头时，预检查失败。隐藏辅助 Sheet 可以忽略，但必须返回工作簿级警告。
- 主表从 `A1` 开始，只读取第一段连续非空表头；遇到首个空表头即停止。因此 v2 模板的正式数据区为 `A:O`，后续空白分隔的辅助内容不得被解析为镜头数据。
- 冻结窗格、筛选、样式、空白辅助区域等格式差异不得影响解析结果。

当前正式导入表头按顺序固定为 15 列：

| 列 | 表头 | 规范字段 | 导入规则 |
| --- | --- | --- | --- |
| A | 场次 | `sceneNo`、`sceneName` | `序` 固定映射为 `0`、`000`、`序`；`01场` 等映射为正整数场次号 |
| B | 镜头号 | `shotNo` | 文本编号如 `0001`，也接受正整数数值单元格及纯数字文本并规范化为整数；输出 `shotCode` 至少四位，超过四位不截断；拒绝 `S001`、零、负数、小数和越界值；在当前场次内唯一 |
| C | 时长(s) | `durationMs` | 可空；留空为 0，填写秒值精确换算为整数毫秒 |
| D | 镜头缩略图 | — | 只读列，导入忽略 |
| E | 制作内容描述 | `description` | 可空；留空为空字符串，后续编辑补充 |
| F | 景别 | `shotSize` | 文本 |
| G | 机位 | `cameraPosition` | 文本 |
| H | 镜头运动 | `cameraMovement` | 文本 |
| I | 焦段(mm) | `focalLength` | 去首尾空格后按文本保留，兼容 `135`、`35/25`、`24/18` |
| J | 场景 | `environmentAssetNames` | 只形成 `Environment` 资产关系或待匹配需求 |
| K | 台词/对白 | `dialogue` | 文本 |
| L | 音效 | `soundEffect` | 文本 |
| M | 色调参考 | `colorReference` | 文本；文件引用另走文件关系 |
| N | 备注 | `remark` | 文本 |
| O | 镜头状态 | — | 只读列，导入忽略 |

派生规则：

- `episodeNo`、`episodeCode` 从 Sheet 名派生，不从行数据读取。
- 解析结果的 `sortOrder` 按 Sheet 内有效数据行顺序生成；正式写入仍使用兼容排序键 `shotNo * 10`，列表保持现有按编号排序。输入行无需按编号递增，不把 Excel 行号保存为业务主键。
- 2026-09-08 新建镜头改为手填 `shotNo`：不从 0001 起号、不要求连续或递增；项目协调锁内按 `scene_id + shot_no` 查询全部未删除记录查重（含归档记录），数据库唯一索引兜底并发冲突，返回 `SG_SHOT_NO_CONFLICT`。创建只插入新镜头与关系/审计，不重排其他镜头、不创建任务或目录。创建必填 `shotNo`，不接受 `sequencePosition/sortOrder`；为保持现有 INTEGER 排序键 `shotNo * 10`，手填编号范围为 1..214748364。编辑页编号只读。列表默认每页 10 条。
- 2026-09-08 导入补充规则：仅场次和镜头号必填；时长留空按 0 毫秒、制作内容留空按空字符串保存，其他业务字段可空，并允许在编辑镜头中分次补充。已填写值继续校验格式与长度；景别、机位、镜头运动、焦段各最多 500 字符，镜头备注最多 2000 字符，场景资产名称仍最多 200 字符。PostgreSQL 新 head 为 `20260908_27`（接续 `20260831_26`），已有库必须先备份并执行迁移再使用放宽后的长度；只扩容 `sg_shot` 五列，不改变资产名称或公共审计备注上限。降级锁表后预检所有镜头（含历史记录），存在超旧上限文本则整体拒绝，禁止截断。
- 2026-09-08 起，导入保留 Excel 镜头编号，不要求从 `0001` 开始或连续，允许跳号、乱序和补号；提交只复核同场次重号冲突，不重新编号既有或新镜头。正整数格式、权限、项目锁、事务与幂等门禁保持不变。现有拖拽和删除的重排机制尚未解耦，不能把本次导入放宽视为这些操作也已支持自由编号。
- 当前模板没有“角色”和“道具”列，不从制作内容、台词或备注中猜测 Character/Prop；这两类关系由资产导入、镜头详情人工维护或后续模板版本提供。
- “镜头缩略图”和“镜头状态”作为只读列整表忽略，并返回一次工作簿级警告，不逐行产生重复警告。

返回：

```json
{
  "data": {
    "batchId": 9001,
    "importToken": "b1f84d62-...",
    "expiresAt": "2026-08-07T16:30:00+08:00",
    "summary": {
      "totalRows": 24,
      "validRows": 24,
      "warningRows": 0,
      "errorRows": 0,
      "distinctEpisodes": 2,
      "distinctScenes": 8,
      "distinctShots": 24
    },
    "rows": [
      {
        "rowKey": "4b8f4fa2b6b5c93c2a6f806e8b3f15e8399cd520ee7b5d2dd9dfad3cd6f0a7a1",
        "sheetName": "EP001",
        "rowNumber": 2,
        "normalized": {
          "episodeNo": 1,
          "sceneNo": 0,
          "sceneCode": "000",
          "sceneName": "序",
          "sortOrder": 10,
          "shotNo": 1,
          "description": "控制室红光警报",
          "durationMs": 5000,
          "shotSize": "中近景",
          "cameraPosition": "低机位",
          "cameraMovement": "缓慢推进",
          "focalLength": "35/25",
          "assetRequirements": [
            {"assetType": "Environment", "rawName": "控制室", "matchedAssetId": 4001}
          ],
          "dialogue": "立即撤离！",
          "soundEffect": "警报声、蒸汽泄压声",
          "colorReference": "冷蓝主色，红色警报光",
          "remark": "面部需保持一致"
        },
        "warnings": [],
        "errors": [],
        "canImport": true
      }
    ]
  }
}
```

规则：

- Sheet 名无法派生集号，或数据行缺少场次、镜头号时返回错误，不随机生成编号。
- `序` 规范化为 `sceneNo=0`、`sceneCode=000`、`sceneName=序`；`01场`、`1场`、`001` 等可规范化为正整数场次号，但无法识别的文本必须报错。
- `durationSec` 最多接受三位小数，并精确换算为整数 `durationMs`。
- 模板、预检响应和正式提交都不包含制作人；导入后的镜头固定为 `unassigned`，不创建任务。
- “场景”名称存在唯一 `Environment` 资产时解析为正式关系；尚不存在时形成 `pending` 待匹配需求，不作为行错误，也不在镜头导入事务中隐式创建正式资产。
- 规范化后出现多个资产候选或历史同名脏数据时返回冲突错误，禁止自动选择。
- 重复集和场次可以映射同一规范实体，但名称字段冲突必须报错。
- 同一场次内重复镜头号必须报错；不同场次可以使用相同镜头号。
- 总集数、总场次数和总镜头数按已生成 `normalized` 结构的行去重统计，分别使用 `episodeNo`、`(episodeNo, sceneNo)` 和 `(episodeNo, sceneNo, shotNo)`；资产数据库匹配产生的行错误只影响 `validRows/errorRows`，不得缩减结构统计，也不能使用 Excel 原始行数替代。
- Token 明文及完整规范化行数据只存入 Redis，具有短 TTL，并绑定用户、项目、导入类型、批次、模板版本、原文件摘要和可提交行集合；数据库只保存 Token 哈希。
- 预检查创建 `sg_import_batch(status=previewed)`，数据库只保存来源摘要和统计；逐行规范化数据与错误明细按短 TTL 存入 Redis。

### 14.2 正式提交

```http
POST /shot-grid/projects/{projectId}/shots/import/commit
Permission: shotgrid:shot:import
Header: X-Idempotency-Key
```

请求：

```json
{
  "importToken": "b1f84d62-...",
  "selectedRows": [
    {"sheetName": "EP001", "rowNumber": 2},
    {"sheetName": "EP002", "rowNumber": 2}
  ]
}
```

规则：

- 重新验证 Token 的用户、项目、TTL 和文件摘要。
- 锁定导入批次和项目后重新验证项目仍非 `completed/archived`；预检后状态变化也必须拒绝并回滚，不能依赖预检时的旧状态。
- 只允许提交 `canImport=true` 的行；不存在制作人匹配错误或前端制作人覆盖流程。
- `selectedRows` 不接受 `assigneeUserId`；出现该字段应按请求模型的额外字段策略拒绝，而不能静默创建任务。
- Sheet 内物理行号不是工作簿全局标识；服务端以 `sheetName + rowNumber` 定位选择，并据此计算 `selection_hash`。
- 提交前重新检查数据库唯一性，不能只相信预览结果。
- MVP 采用全选行事务：任一选中行失败，全部回滚。
- 锁定并更新导入批次、创建集、场次、未分配镜头、已匹配镜头资产关系和待匹配资产需求处于同一业务事务；导入不得创建镜头任务，并在事务末把批次改为 `committed`。
- 同事务为新集和新镜头创建幂等目录操作 Outbox；NAS I/O 在事务提交后由 Worker 执行。
- 同一 Token 成功提交后不能再次消费。
- 同一提交用户、项目、导入类型和幂等键重复请求，在选择摘要一致时从 PostgreSQL `result_summary` 返回首次结果；即使 Redis 已过期或服务已重启也不得重复创建数据。
- 业务事务失败时全部领域数据回滚，再由独立短事务将批次标记为 `failed`；该失败记录不构成半成功导入。

### 14.3 资产预检查

```http
POST /shot-grid/projects/{projectId}/assets/import/preview
Content-Type: multipart/form-data
Permission: shotgrid:asset:import
```

模板下载：

```http
GET /shot-grid/imports/assets/template
Permission: shotgrid:asset:import
```

该路径已交付固定 `asset-v2` 资源 `module_shot_grid/resources/templates/asset-v2.xlsx`，下载文件名为 `资产导入模板-asset-v2.xlsx`，响应头为 `X-Shot-Grid-Template-Version: asset-v2`。模板使用 `Sheet1!A:F`、黑底白字表头和合并父级结构，示例内容全部使用虚构名称且“类型”列带下拉约束；模板不含制作人。服务端校验冻结 SHA-256 `B551AC1D1D5EDC20A025B0ED90157412E1365006108816F08CB2C59AE4301696` 后才返回，资源缺失或摘要变化时以 `SG_IMPORT_TEMPLATE_UNAVAILABLE` 失败关闭。旧 `asset-v1.xlsx` 只保留为历史资源，不再由服务下载。

当前正式 v2 模板的主数据区为 `Sheet1!A:F`，表头依次为“类型、名称、描述、制作分项、备注、状态”。导入器只读取从 A1 开始的首段连续非空表头，后续空表头不参与解析。

模板结构为 12 个逻辑资产、20 个制作分项：Environment 2/4、Prop 4/4、Character 6/12。移除制作人列后，历史第 16 行的复合制作人不再产生错误；第 6—8 行缺少制作分项，仅产生警告。原始父级/分项结构统计、可导入行数和用户最终选择行数是三个不同口径，响应和页面不得混写。

样表使用合并单元格表达父子层级：合并区域内的“类型、名称、描述”必须取合并区域左上角值；不得对普通未合并空白单元格盲目前向填充。每个有效明细行创建一个制作分项，同一合并资产区域只创建一个 `sg_asset`。

支持字段：

| 标准字段 | 中文别名 | 必填 | 规则 |
| --- | --- | --- | --- |
| `assetType` | 类型、资产类型 | 是 | `Character`、`Environment`、`Prop` 或角色、场景、道具 |
| `assetName` | 名称、资产名称 | 是 | 项目内同类型规范化名称唯一 |
| `productionItem` | 制作分项 | 否 | 允许暂缺并返回警告；只能以未分配草稿导入，分配负责人前必须补齐 |
| `assetDescription` | 描述、资产描述 | 否 | 当前样表 C 列，写入 `sg_asset.description`；纵向合并时按左上角值解析，所属分项共用该字段 |
| `itemDescription` | 分项补充要求、制作分项描述 | 否 | 可选独立列，逐行写入 `sg_asset_item.description`，不得纵向合并；模板未提供该列时为空，不复制资产描述 |
| `taskDescription` | — | — | 不属于导入字段；由第一次委派时的任务分配命令填写 |
| `remark` | 备注 | 否 | 对应制作分项的备注，写入 `sg_asset_item.remark` |

规则：

- MVP 不静默更新已有字段；同一合并区域或连续规范化键相同的明细行映射为一个资产及多个制作分项，不按物理行重复创建资产。数据库已有同类型同名称资产时可复用父资产并新增尚不存在的分项，但资产字段冲突必须报错；
- 文件内同一资产的非空制作分项名称重复时返回所有相关行错误；数据库已有同资产同制作分项时返回冲突，不静默覆盖；
- 制作分项为空时返回行警告并允许按“未分配”提交，创建可后续编辑的 `sg_asset_item`；委派前必须补齐分项名称；
- “根据资产表决定有多少类型”只统计三种允许类型中本文件实际包含的类型和数量，不允许 Excel 创建新类型代码；
- 预检查返回每种类型的有效、警告、错误数量，以及预计可解决的镜头资产需求数量；
- “状态”、缩略图、最新版本和完成度等只读列不参与写入并返回忽略警告；
- 模板、预检响应和正式提交均不包含制作人；Token、TTL、来源摘要和数据库重新校验规则与镜头导入一致。
- 同一资产的非空资产描述必须一致，冲突返回行级错误，不静默选择其中一份。当前修改只作用于新预览及其后续正式导入，不回填历史数据；官方工作簿列结构及文件摘要不变。
- 任务查询的资产目标 `targetDescription` 同时投影资产描述和分项补充要求，保留中文标签并去重；不得因描述改存父资产导致制作人看不到制作信息。
- 当前实现只按原文件摘要、Sheet 和物理行生成技术行键，尚不能识别“工作簿重新保存或移动行后的同一未命名分项”；引入稳定 `rowUid` 前，这类跨文件疑似重复提示是明确的后续缺口。

### 14.4 资产正式提交与自动匹配

```http
POST /shot-grid/projects/{projectId}/assets/import/commit
Permission: shotgrid:asset:import
Header: X-Idempotency-Key
```

请求继续使用 `importToken` 和 `selectedRows[{sheetName,rowNumber}]`，不接受 `assigneeUserId`。合并单元格解析后每个预览行都是自包含记录，允许只选择同一父资产下的部分可导入分项；未选择行不落库。锁定批次后的一个业务事务包含：

`X-Idempotency-Key`、Token 和 `selection_hash` 保护同一预览与提交请求，不把语义相近但文件摘要已经变化的新工作簿视为同一请求；未命名分项的跨文件逻辑去重仍受上一节所述边界限制。

- `sg_import_batch` 从 `previewed` 进入 `committing` 并最终成为 `committed`；
- 按去重键创建资产和未分配制作分项，冻结稳定目录身份但不创建目录 Outbox；
- 不创建资产图片任务；第一次委派必须另行调用第 15.1 节任务分配接口；
- 按 `(project_id, asset_type, normalized_name)` 查询待匹配需求；
- 唯一匹配时幂等创建 `sg_shot_asset` 并将需求改为 `matched`；
- 无候选保持 `pending`，候选不唯一改为 `conflict`；
- 写入操作审计。

任一步骤失败时整个选中批次及其领域写入回滚，随后用独立短事务记录 `failed` 摘要；NAS I/O 仍由成功业务事务后的 Worker 执行。资产提交成功响应分别返回新增三类资产数、新增制作分项数、缺失制作分项警告数、自动匹配数、仍待匹配数和冲突数；兼容任务统计字段如仍保留，其值必须为 0。

### 14.5 导入批次与待匹配需求 API

```http
GET  /shot-grid/projects/{projectId}/imports
Permission: shotgrid:import:list

GET  /shot-grid/projects/{projectId}/imports/{batchId}
Permission: shotgrid:import:query

GET  /shot-grid/projects/{projectId}/asset-requirements
Permission: shotgrid:assetRequirement:list

POST /shot-grid/projects/{projectId}/asset-requirements/{requirementId}/resolve
Permission: shotgrid:assetRequirement:resolve

POST /shot-grid/projects/{projectId}/asset-requirements/{requirementId}/ignore
Permission: shotgrid:assetRequirement:ignore

POST /shot-grid/projects/{projectId}/asset-requirements/rematch
Permission: shotgrid:assetRequirement:rematch
```

人工解决请求必须携带唯一 `assetId`、原因和幂等键；后端重新校验项目、类型和资源归属。忽略需求必须填写原因。重新匹配只处理当前项目的 `pending/conflict`，不会覆盖人工 `ignored` 决策。

## 15. 任务、版本与自动审核契约

### 15.1 分配制作人并创建任务

```http
POST /shot-grid/projects/{projectId}/shots/{shotId}/assign
POST /shot-grid/projects/{projectId}/asset-items/{assetItemId}/assign
Permission: shotgrid:task:assign
```

请求：

```json
{
  "assigneeUserId": 2,
  "priority": "normal",
  "dueDate": "2026-08-15",
  "taskLockVersion": null
}
```

规则：

- 本节接口是普通业务链中唯一允许创建制作任务的入口；镜头、资产、制作分项的手工创建和 Excel 导入不得复用内部建任务函数。
- 负责人必须是有效项目制作人员且平台用户昵称非空；内部兼容字段 `producerCode` 由该昵称派生。
- 镜头创建 `taskKind=shot_video`，资产制作分项创建 `taskKind=asset_image`。
- 镜头首次分配不接收前端编辑的制作要求：首次分配和已有任务改派弹窗都只读展示当前镜头的制作内容、景别、机位、镜头运动、焦段、台词/对白、音效、色调参考和备注，且不提交 `taskDescription`；后端在锁定镜头后以 `sg_shot.description` 建立任务 `requirements` 快照，即使旧客户端传入该字段也不得覆盖。首次分配前调整内容走镜头编辑，任务建立后的要求调整走独立任务编辑动作。
- 镜头已有任务时，改派命令只保留制作人名单和 `taskLockVersion`，不得借改派修改制作要求、优先级或截止日期。
- 资产制作分项名称为空时不得首次分配或改派；后端返回 HTTP 422 / `SG_ASSET_PRODUCTION_ITEM_REQUIRED`，批量分配任一目标不完整时整批回滚。
- 目标尚无任务时创建 `not_started` 任务，此时 `taskLockVersion` 必须为空；已有任务只有仍为 `not_started` 时可普通改派，必须携带当前 `taskLockVersion`，更新原任务并记录审计，不创建第二个任务。
- 已有任务存在任何非 `committed` 版本提交时禁止改派，`failed` 也属于未解决提交；必须重试原提交或使用后续明确治理动作。
- `preparing/in_progress/pending_review/revision/completed` 均视为已开工，禁止普通改派，包括管理人员和全项目范围管理员；写入在锁内校验并返回 HTTP 409 / `SG_INVALID_STATE_TRANSITION`。不重置任务、不改变历史负责人或版本；任务交接与重新开启属于后续独立能力，不在本次提供。
- 镜头、制作分项和任务列表/详情的 `allowedActions` 必须与写入门禁一致：无任务时可返回首次分配；已有任务仅 `not_started` 且不存在非 `committed` 提交时可返回 `task.assign`。所有入口仍保留平台分配权限、项目管理范围、项目可写、NAS 就绪和资源生命周期门禁。前端按唯一任务是否存在区分“分配任务”和“改派任务”，缺少动作投影不得放行。
- 父资产仅在全部活动制作分项均可分配时返回 `task.assign`；镜头和制作分项批量分配必须复用相同的锁内校验，任一已开工目标导致整批回滚，不能自动跳过并部分成功。弹窗打开后开工或改派导致的过期锁版本仍按乐观锁冲突处理，即使提交最新锁版本也不能普通改派已开工任务。

### 15.2 开始任务

```http
POST /shot-grid/tasks/{taskId}/start
Permission: shotgrid:task:start
```

开工统一由管理人员确认，请求按任务类型区分；分配不自动开工：

两类命令共同支持 `priority`（省略保留）、`expectedStartTime` 与 `expectedEndTime`（成对，示例 `"2026-09-01T09:00:00"`、`"2026-09-02T18:00:00"`）。任务尚无当前排期时，新开工窗口要求完整时间范围；时间沿用业务本地时区和秒精度，不接收偏移时区或小数秒，结束必须严格晚于开始，服务端在取得项目/任务锁后拒绝新建的过去开始时间（HTTP 422 / `SG_TASK_EXPECTED_TIME_INVALID`）。任务已有当前排期时，开工窗口只读展示并省略时间，服务端保留原值且不得因计划开始已经过去而拒绝；已有计划的改变只能走第 15.7.1 节排期 API。无计划任务由开工首次写入时复用排期领域逻辑冻结基线并写结构化历史。开工优先级、首次时间/基线、状态、Outbox 与审计为同一事务；`dueDate` 是结束日期的兼容查询投影。任务列表/详情、镜头任务摘要、分项任务摘要均返回当前双时间。

**时间是期望，不是状态机门禁。** 确认开工依然立即进入原有 `preparing/in_progress` 流程，未来开始日期不延迟放行；到期不自动完成或关闭，早于预期开始和逾期均可按原权限、状态和文件条件提交/重试。分配窗口移除优先级和日期，只选择制作人并核对制作内容。现有任务不补造开始时间，也不据此重置状态。

制作人工作台和任务详情将时间单独标为正常（剩余大于 24 小时）、临近结束（0 至 24 小时，含 24 小时）、已延期（到达结束时间）；已完成停止催办，无日期显示未设置。提醒每 30 秒及页面恢复可见时本地重算，不新增调度器、推送或业务状态。旧 `dueDate` 按当地当天 23:59:59 兼容提醒。


| 任务类型 | 操作人 | 请求体 |
| --- | --- | --- |
| 镜头 `shot_video` | 有接口权限的项目 `director` 或 `has_all_scope` 管理人员 | `{ "lockVersion": 0, "shotLockVersion": 0, "assetsConfirmed": true }` |
| 资产 `asset_image` | 有接口权限的项目 `director` 或 `has_all_scope` 管理人员 | `{ "lockVersion": 0, "assetLockVersion": 0, "assetItemLockVersion": 0, "startConfirmed": true }` |

- 镜头与资产制作分项的 `not_started` 均显示“待开工”。资产是否齐备由管理人员线下确认，系统只记录人工确认，不自动判断依赖完成度，也不提供撤销、暂停；镜头列表支持下述逐项提交的批量开工，资产仍逐分项确认。
- 镜头列表返回 `taskId`、`taskLockVersion` 和 `allowedActions`；原 `lockVersion` 仍是镜头版本。列表和详情共用管理范围、接口权限、项目可写、NAS 就绪、目标活动、任务未开始等动作门禁；写接口还会复核当前负责人资格，失效时需先重新分配。
- 服务端先锁项目并重新解析访问权限，再锁任务和目标；镜头必须分别检查任务与镜头锁版本、`assetsConfirmed` 严格为布尔 `true`、当前负责人仍是活动且账号有效的 `creator`。缺少人工确认或镜头锁号返回 422 / `SG_SHOT_START_CONFIRMATION_REQUIRED`；过期版本返回 409；负责人失效返回 409 / `SG_TASK_ASSIGNEE_INVALID`。制作人即使有 `task:start` 权限也不能自行开工任一类型任务。
- 资产同样在项目锁内重查权限，再锁任务、父资产和选中分项，复核三份版本、活动生命周期、完整分项名称及有效负责人。缺少 `startConfirmed: true` 或资产/分项锁号返回 422 / `SG_ASSET_START_CONFIRMATION_REQUIRED`；确认字段严格为布尔值。版本过期返回 409。开工只递增任务版本，不递增未修改的父资产与分项元数据版本。
- 开工只接受 `not_started`。镜头在同一事务中冻结 `storageDirName` 并创建幂等 `ensure_shot_directory`；资产仍锁父资产并复用共享的 `ensure_asset_directory`。新目录未就绪时进入 `preparing`，Worker 在目录成功后以 owner + attempt fencing 回写 `in_progress`；已有成功目录可直接进入 `in_progress`。尚未开工的任务不会随共享目录成功而推进。
- 目录失败仍保持 `preparing`，通过原目录重试链恢复；请求事务中不执行 NAS I/O。现有已开工任务不回退、不要求重新确认。
- 两类人工确认与状态/Outbox 同事务记录审计：操作人、时间、项目、镜头或资产及分项、任务、负责人、双/三版本和 `confirmationMethod=manual`。确认时间表示管理人放行时间，不证明制作人员已在线下实际开工。
- 任务详情等待时自动查询状态；两类任务制作人均无需再次点击开始。未开工与目录准备中均不能 preflight/create 版本，进入制作中后仍只有当前受派制作人员可以提交，管理人不获得代提交权限。
- 镜头和资产列表原有三种视图、工作台及任务/资产详情复用有界状态查询：待开工每 5 秒，目录准备中每 1.5 秒且每轮最多 80 次；资产列表依据 `itemStatusCounts`，不能因父级为制作中而漏掉其他待开工/准备中分项。仅查询已确认的筛选、分页和排序；保留当前内容与有效勾选，列表及资产详情在筛选草稿、相关弹窗或写入期间暂停；任务详情保留编辑快照且不替换锁号，切项目/路由和卸载中止请求并隔离迟到响应。连续 3 次失败或归一化 401/403/404 停止并提示人工刷新；当前结果无待开工/准备中项时停止。轮询只读取服务端状态，不触发开工。排期双视图不复用该状态轮询，首版不增加 WebSocket；改期成功后只定向刷新任务与受影响泳道。

权限交付：PostgreSQL 增量 `20260827_23` 仅将标准权限菜单“开始本人任务”更名为“开始任务”，不修改既有角色授权、任务状态或历史审计。部署后由平台管理员显式为 `shotgrid_admin` 配置 `shotgrid:task:start`，刷新权限缓存/会话并核对实际按钮；不自动扩大角色授权，`shotgrid_creator` 即使仍有此权限也不能自行开工。


### 15.3 上传并自动提交版本

用户界面中的“上传并提交版本”是一个业务动作，基于现有文件基座严格按三步执行：

1. 完成本地候选数量、每文件类型/大小、整批大小、任务身份和当前动作校验，再调用私有 preflight；
2. preflight 成功且任务/权限/候选 generation 仍一致时，对每个候选调用 `POST /common/files/upload` 上传受保护文件并取得各自 `fileId`；
3. 按 preflight 的同一稳定顺序调用版本提交创建接口并处理 HTTP 202，等待 NAS 发布和正式版本事务完成；只有状态变为 `committed` 才向用户显示整个轮次提交成功。

私有预检接口：

```http
POST /shot-grid/tasks/{taskId}/version-submissions/preflight
Permission: shotgrid:version:add
```

请求：

```json
{
  "candidates": [
    {
      "clientFileKey": "local-01",
      "fileName": "shot-final-a.mp4",
      "fileSize": 10485760,
      "sortOrder": 0,
      "candidateNote": "动作节奏更快"
    },
    {
      "clientFileKey": "local-02",
      "fileName": "shot-final-b.mov",
      "fileSize": 12582912,
      "sortOrder": 1,
      "candidateNote": "表演更自然"
    }
  ],
  "changelog": "根据上一轮意见加快人物起身动作",
  "aiParams": null,
  "issueResponses": [
    {
      "issueId": 7101,
      "responseText": "已调整起身动作节奏，并在当前版本重新检查衔接。"
    }
  ]
}
```

`candidates` 初始配置为 `1..10` 项；每项 `fileSize` 大于 0 且不超过单文件上限，合计不超过批次上限，`clientFileKey` 与 `sortOrder` 均唯一且顺序连续。首版 `issueResponses=[]`；修订版必须恰好覆盖当前任务全部 open 问题。成功响应至少返回 `ready=true`、`taskId`、`taskKind`、`taskStatus`、规范化候选摘要、`maxCandidates/maxFileSize/maxBatchSize`、`openIssueSnapshotHash` 和 `allowedActions=["version.add"]`。预检是无锁、无写库、无文件副作用的尽早拒绝，只读取并验证当前用户就是任务当前委派的活动 `creator`、完整任务上下文、项目/目录就绪、open 问题集合与逐条处理说明、未解决提交、候选数量/顺序/扩展名/大小、业务文件名和目录快照可生成；预检不访问 NAS、不检查实际目标文件、不保留版本号、不创建提交或文件引用，也不承诺后续 create 必然成功。

预检失败、权限撤销、任务上下文切换或用户换文件时不得执行上传。预检只能校验文件名和声明大小；真实字节签名、容器品牌和摘要仍只能在上传后校验。上传已经成功但业务提交尚未建立引用即失败时，孤儿私有文件由平台保留、对账和回收机制治理，前端不得盲删。

```http
POST /shot-grid/tasks/{taskId}/version-submissions
Permission: shotgrid:version:add
Header: X-Idempotency-Key
```

请求：

```json
{
  "candidates": [
    {
      "clientFileKey": "local-01",
      "fileId": "5ed39e04-2f29-45ab-a58c-4f8168f5131a",
      "sortOrder": 0,
      "candidateNote": "动作节奏更快"
    },
    {
      "clientFileKey": "local-02",
      "fileId": "7bc27aa5-e61d-40a8-86fb-b3494fac65b0",
      "sortOrder": 1,
      "candidateNote": "表演更自然"
    }
  ],
  "changelog": "根据上一轮意见加快人物起身动作",
  "aiParams": null,
  "openIssueSnapshotHash": "8d5c...省略...e41a",
  "issueResponses": [
    {
      "issueId": 7101,
      "responseText": "已调整起身动作节奏，并在当前版本重新检查衔接。"
    }
  ]
}
```

提交前必须验证：

- 当前用户必须属于任务当前的制作人名单；不存在项目管理人、平台管理员、超级管理员或全项目范围代提交权限；
- 任务负责人仍是 `member_status='active' + project_role='creator'` 的项目成员，平台账号有效且用户昵称可用；若该持久状态在任务创建后失效，返回 `SG_TASK_ASSIGNEE_STATE_INVALID`/409，而不是把它当作新分配请求参数错误；
- 任务状态是 `in_progress` 或 `revision`；
- `in_progress` 首版不得携带问题处理说明；`revision` 必须存在 open 问题，且 `issueResponses` 与锁内重查的 open 问题集合完全一致；
- create 必须回传 preflight 返回的 `openIssueSnapshotHash`；后端按稳定 `issueId + originVersionId` 集合重新计算并比较，不一致返回 `SG_ISSUE_SNAPSHOT_CONFLICT`，随后仍逐项校验处理说明，不能只相信哈希；
- 每个 `fileId` 对应受保护、有效且当前用户有权使用的文件；候选 ID、文件 ID、排序均不得重复；
- 每个文件尚未被其他提交候选或正式候选引用，同一批次 SHA-256 重复内容拒绝；
- 项目存储、所属集/镜头目录或资产目录已经 `ready`；
- 任务必须具有完整稳定目录绑定；Worker/重试时重新计算的目标路径必须与暂存快照一致，否则以 `SG_VERSION_TARGET_PATH_CONFLICT`/409 失败，不能复用仅表示非法路径输入的 `SG_STORAGE_PATH_INVALID`；
- 当前任务不存在活动或待处理失败的版本提交；
- `shot_video` 只接受扩展名匹配且真实字节具有允许的 MP4/MOV 容器签名/品牌的文件；
- `asset_image` 只接受扩展名匹配且真实字节具有 JPEG/PNG 签名的文件；当前不探测 codec、视频轨、可解码性或转码结果，不能把容器/图片签名嗅探描述成完整媒体有效性验证；
- `asset_image` 任务所属制作分项必须已经填写且安全规范化后非空，否则返回 `SG_ASSET_PRODUCTION_ITEM_REQUIRED`，不得生成缺段文件名。

create 不能信任预检结果。后端必须在上传后重新锁定项目与任务，并在锁内重取当前委派人、活动 `creator` 成员状态、平台账号状态、任务状态、未解决提交和稳定目录上下文，再锁定并复核源文件授权、存储键、摘要与大小；该正式复检负责关闭 preflight 与 create 之间的 TOCTOU 窗口，且不允许 `director`、管理员或全项目范围代提交。

锁定任务行后，在一个短数据库事务中：

1. 分配任务范围内下一个保留版本号；
2. 生成一次 `generated_at_ms`，按稳定顺序分配连续候选号并生成每个候选不可变 `business_file_name`；
3. 计算并保存每个候选的 NAS 正式相对路径和同目录临时路径；
4. 创建一个 `sg_version_submission(status=pending)` 和全部 `sg_version_submission_file`；
5. 为每条 open 问题创建不可变 `sg_version_issue_response`；
6. 为全部源文件创建 `businessType=shotgrid_version_submission` 临时平台文件引用；
7. 提交事务并返回 HTTP 202。

初始响应至少返回：

```json
{
  "code": 202,
  "data": {
    "submissionId": 8004,
    "submissionStatus": "pending",
    "reservedVersionNumber": "V004",
    "candidateCount": 2,
    "candidates": [
      {
        "candidateNumber": "V004_01",
        "businessFileName": "WGZR_EP001_001_0001_YJF_V004_01.mp4"
      },
      {
        "candidateNumber": "V004_02",
        "businessFileName": "WGZR_EP001_001_0001_YJF_V004_02.mov"
      }
    ],
    "statusUrl": "/shot-grid/version-submissions/8004",
    "taskStatus": "revision"
  }
}
```

Worker 按第 7.4 节完成 NAS 发布后，在一个短数据库事务中：

1. 创建一个 `sg_version`；
2. 按冻结顺序创建全部 `sg_version_candidate` 和各候选主 `sg_version_file`；
3. 将全部源文件引用从 `shotgrid_version_submission` 切换为正式 `shotgrid_version_candidate` 引用；
4. 通过 `submission_id` 将本次逐条问题处理说明关联到新版本；
5. 创建 `review_mode=auto_single`、`review_status=active` 的审核单和版本关系；
6. 把任务改为 `pending_review`；
7. 把提交改为 `committed`；正式版本通过 `sg_version.submission_id` 反向关联，不在提交表重复保存 `version_id`；
8. 提交事务。

提交状态接口：

```http
GET  /shot-grid/tasks/{taskId}/version-submissions/current
GET  /shot-grid/version-submissions/{submissionId}
POST /shot-grid/version-submissions/{submissionId}/retry
Permissions:
  shotgrid:version:query
  shotgrid:version:retry
```

- `current` 使用 `shotgrid:version:query`，用于详情刷新后恢复当前未解决提交；没有未解决提交时返回 `data=null`。
- 只有任务当前委派的活动 `creator` 本人可以重试由本人创建的失败提交；项目管理人和管理员可以查询其数据范围内的提交，但不得代重试。
- `retry` 仅允许 `failed`，重新验证任务负责人、源文件、NAS 路径和项目状态，并复用原版本号、时间戳和业务文件名。
- `committed` 响应返回 `versionId`、`candidateCount`、候选摘要、`reviewListId`、`versionStatus=pending_review` 和 `taskStatus=pending_review`；单候选轮次返回系统自动设置的 `selectedCandidateId`，多候选轮次初始返回 `null`。
- 第一阶段文件上传已由基座独立提交，当前平台单文件上限为 100 MiB，`mov` 已加入上传白名单。暂存或发布失败不得谎报版本成功；已建立临时引用的源文件继续受删除保护，最终无引用文件才进入平台保留、对账和回收机制。
- 前端自动轮询单轮最多 30 次，连续错误 3 次暂停，并使用上限 30 秒的指数退避；401/403/404 立即停止自动轮询，终态允许手工刷新。`failed` 必须重试原行，不能新建第二条提交。
- create 返回结果未知时，前端复用内存中的原有序 `fileId` 列表和 `X-Idempotency-Key` 重放 create，并跳过 preflight 与上传；同键但候选文件、顺序、说明或问题响应不同仍返回 `SG_IDEMPOTENCY_CONFLICT`。任务、候选或操作 generation 已变化时，迟到响应不得刷新当前详情。

### 15.4 审核与循环修改

制作人任务页读取当前问题：

```http
GET /shot-grid/tasks/{taskId}/issues?status=open
Permission: shotgrid:note:list
```

响应按来源版本号、问题创建时间稳定排序，返回每条问题的 `issueId/originVersionId/originVersionNumber/originCandidateId/originCandidateNumber/content/mediaTimeMs/annotations/status/resolvedInVersionId`，以及已提交版本上的 `responses[]` 和包含 `checkedCandidateId` 的 `verifications[]`。制作人员只能读取有权访问任务的数据，不能在该接口回复、解决或确认问题。

审核页读取当前版本上下文：

```http
GET /shot-grid/versions/{versionId}/review-context
Permission: shotgrid:version:review
```

响应至少分为：

```json
{
  "currentVersion": {
    "versionId": 5002,
    "versionNumber": "V002",
    "selectedCandidateId": 6202,
    "candidates": [
      { "candidateId": 6201, "candidateNumber": "V002_01", "sortOrder": 0 },
      { "candidateId": 6202, "candidateNumber": "V002_02", "sortOrder": 1 }
    ]
  },
  "carriedIssues": [
    {
      "issueId": 7101,
      "originVersionId": 5001,
      "originVersionNumber": "V001",
      "content": "起身动作节奏过慢",
      "annotations": null,
      "currentVersionResponse": {
        "responseText": "已调整起身节奏并检查前后衔接。"
      }
    }
  ],
  "currentVersionIssues": []
}
```

`carriedIssues` 只包含来源版本早于当前版本、提交当前版本时仍 open 且具有本版处理说明的问题；`currentVersionIssues` 是审核人在当前版本新建的问题。接口必须同时验证同任务、同项目和当前版本状态，不能由前端拼接多个版本列表推断审核上下文。

审核人选择本轮最佳候选：

```http
PUT /shot-grid/review-lists/{reviewListId}/versions/{versionId}/selection
Permission: shotgrid:version:review
Header: X-Idempotency-Key
```

请求体为 `{ "candidateId": 6202, "lockVersion": 0 }`。后端锁定项目、自动审核单、版本与候选后，校验候选属于路径版本、版本仍为 `pending_review`、审核单仍为 `active`，写入 `sg_version_candidate_selection`、更新 `sg_version.selected_candidate_id/selected_by/selected_time` 并递增版本锁。当前版本存在任何问题草稿时禁止切换到其他候选，返回 `SG_CANDIDATE_SELECTION_LOCKED`。同一幂等键、同一请求直接重放首次结果；使用新幂等键再次选择当前候选会留下不改变版本锁的幂等记录，操作审计结果标记 `changed=false`，不会伪造一次候选切换。人工批量审核单只负责组织轮次，候选选择仍写回该轮次对应的 `auto_single` 审核上下文。

审核人在当前版本保存私有问题草稿：

```http
POST /shot-grid/versions/{versionId}/issues
Permission: shotgrid:note:add
```

该兼容路径不再直接创建正式 `sg_note`，而是写入当前活动 `auto_single` 审核单的 `sg_review_issue_draft`。请求必须携带当前 `candidateId`，且该值等于锁内 `sg_version.selected_candidate_id`；尚未选择候选或请求候选已过期时拒绝。请求可携带 `content`、`mediaTimeMs`、`annotations` 和 `referenceFileIds[]`，但 `content` 规范化后非空或 `annotations.items` 至少一项有效，二者必须满足其一；参考文件不能单独代替问题描述或画面标注。草稿固定绑定路径版本、当前最佳候选、当前审核单和创建审核人，仅通过审核上下文返回；制作人任务问题列表、版本正式问题列表和生产履历不得返回草稿。

`referenceFileIds[]` 最多 5 项且不可重复，每项必须是当前审核人上传、仍有效的本地受保护文件，单个不超过 20 MiB，扩展名限 BMP/GIF/JPG/PNG、PDF、Office、TXT、MP4/MOV。草稿引用使用 `sys_file_reference(businessType=shot_grid_review_issue_draft,businessId=draftId)`；`reject` 与问题发布处于同一事务，把引用迁移到 `businessType=shot_grid_review_issue,businessId=noteId` 后删除草稿引用。该能力复用平台引用表，不新增附件 JSON 列或平行文件表。

草稿编辑与删除：

```http
PUT    /shot-grid/versions/{versionId}/issue-drafts/{draftId}
DELETE /shot-grid/versions/{versionId}/issue-drafts/{draftId}
Permission: shotgrid:note:add
```

两条路径都要求当前版本和任务仍为 `pending_review`、自动审核单仍为 `active`，并携带当前 `lockVersion`。PUT 重新校验文字/标注和媒体时间；DELETE 不保留可恢复副本。审核草稿只在发布前可变，不能借这些接口修改或删除正式 `sg_note`。

最终审核动作：

```http
POST /shot-grid/versions/{versionId}/review-actions
Permission: shotgrid:version:review
Header: X-Idempotency-Key
```

V002 及后续版本请求体示例：

```json
{
  "actionType": "reject",
  "selectedCandidateId": 6202,
  "reason": "仍有一项需要继续修改",
  "lockVersion": 0,
  "issueVerifications": [
    {
      "issueId": 7101,
      "result": "still_present",
      "comment": "节奏仍偏慢，请继续压缩。"
    }
  ]
}
```

- 审核动作必须使用持久幂等键；同一审核人、版本和幂等键的同一规范请求重放首次结果，同键异请求返回 `SG_IDEMPOTENCY_CONFLICT`。
- `approve/reject/defer` 都必须回传锁内当前 `selectedCandidateId` 并纳入命令哈希；未选择、候选不属于版本、候选已被他人切换或版本锁过期均返回 409。审核动作、问题发布和历史问题确认都绑定该候选。
- 对 V002 及后续版本，`approve/reject` 的 `issueVerifications` 必须恰好覆盖 `review-context.carriedIssues`，不得遗漏、重复、夹带当前版本新问题或其他任务问题；V001 没有带入问题时必须为空。
- `reject`：逐条确认结果与审核动作在同一事务保存；`still_present` 必须填写未解决原因；至少一条结果为 `still_present`、当前版本已存在正式 open 问题或存在问题草稿。事务在状态转换前把当前审核单全部草稿批量写为绑定当前版本的不可变 `sg_note` 并删除草稿；随后版本变为 `rejected`，自动审核单完成，任务变为 `revision`，制作人此时首次看到本轮问题，全部未关闭问题在任务页归属当前被退回版本。任一步失败必须整体回滚。总述 `reason` 可空，不能替代修改问题。
- 制作人员收到全部 open 问题后在线下修改，再按 15.3 逐条填写 `issueResponses` 并提交；系统创建下一版本号和新的自动审核单。
- `approve`：所有带入问题的结果必须都是 `resolved`，并且当前版本不存在新建 open 问题或问题草稿；存在草稿时返回 `SG_REVIEW_DRAFTS_EXIST`，不允许静默丢弃草稿。同一事务关闭这些问题、记录 `resolvedInVersionId`、把版本改为 `final`、完成自动审核单和任务，并创建唯一 `sg_final_delivery(pending)`。响应的 `finalDelivery` 返回交付 ID、状态和 `FINAL/` 相对路径；它表示已入队，不表示 NAS 已发布。版本详情和 `review-context.currentVersion` 持续返回最新 `finalDelivery`，页面仅在 `deliveryStatus=published` 时显示最终文件已落 NAS。
- `defer`：保留待审核状态，只记录动作，私有问题草稿保持原状且仍不对制作人公开。
- 每个问题永久绑定来源版本并可跨多版保持 open；后续版本通过处理说明和确认记录与问题关联，不能迁移问题、复制问题或覆盖旧版本文件。任务页通过派生 `pendingVersion` 把当前待处理工作展示在最近被退回版本下，来源版本只展示历史结果。
- 旧的 `/notes/{noteId}/replies|reply|resolve` 已移除；问题只能通过后续版本审核动作中的逐条确认解决。

### 15.5 其余资源路径

以下路径继续冻结：

```text
/shot-grid/projects/{projectId}/assets
/shot-grid/projects/{projectId}/assets/{assetId}/production-history
/shot-grid/projects/{projectId}/shots/{shotId}/production-history
/shot-grid/projects/{projectId}/tasks
/shot-grid/projects/{projectId}/versions
/shot-grid/projects/{projectId}/review-actions
/shot-grid/projects/{projectId}/review-lists
/shot-grid/projects/{projectId}/files
/shot-grid/tasks/mine
/shot-grid/tasks/{taskId}
/shot-grid/tasks/{taskId}/issues
/shot-grid/tasks/{taskId}/versions
/shot-grid/tasks/{taskId}/version-submissions/preflight
/shot-grid/tasks/{taskId}/version-submissions
/shot-grid/tasks/{taskId}/version-submissions/current
/shot-grid/version-submissions/{submissionId}
/shot-grid/versions/{versionId}
/shot-grid/versions/{versionId}/review-context
/shot-grid/versions/{versionId}/issues
/shot-grid/versions/{versionId}/issue-drafts/{draftId}
/shot-grid/versions/{versionId}/review-actions
/shot-grid/versions/{versionId}/final-delivery/retry
/shot-grid/review-lists/{reviewListId}
```

动作接口：

```text
POST /shot-grid/tasks/{taskId}/start
POST /shot-grid/tasks/{taskId}/version-submissions/preflight
POST /shot-grid/tasks/{taskId}/version-submissions
POST /shot-grid/version-submissions/{submissionId}/retry
POST /shot-grid/versions/{versionId}/final-delivery/retry
POST /shot-grid/versions/{versionId}/issues
PUT  /shot-grid/versions/{versionId}/issue-drafts/{draftId}
DELETE /shot-grid/versions/{versionId}/issue-drafts/{draftId}
POST /shot-grid/versions/{versionId}/review-actions
POST /shot-grid/review-lists/{reviewListId}/versions
PUT  /shot-grid/review-lists/{reviewListId}/versions/order
```

旧 `/projects/{projectId}/notes`、`/versions/{versionId}/notes` 和 `/notes/{noteId}/replies|reply|resolve` 路径全部移除，不再提供兼容读取或写入动作。

### 15.6 资产 API

```http
GET  /shot-grid/projects/{projectId}/asset-assignee-options
GET  /shot-grid/projects/{projectId}/assets
POST /shot-grid/projects/{projectId}/assets
GET  /shot-grid/projects/{projectId}/assets/{assetId}
PUT  /shot-grid/projects/{projectId}/assets/{assetId}
POST /shot-grid/projects/{projectId}/assets/{assetId}/archive
GET  /shot-grid/projects/{projectId}/assets/{assetId}/items
POST /shot-grid/projects/{projectId}/assets/{assetId}/items
PUT  /shot-grid/projects/{projectId}/asset-items/{assetItemId}
POST /shot-grid/projects/{projectId}/asset-items/{assetItemId}/archive
POST /shot-grid/projects/{projectId}/asset-items/{assetItemId}/delete
Permissions:
  shotgrid:asset:list|add|query|edit|archive
```

`asset-assignee-options` 要求 `shotgrid:asset:list` 与项目访问，支持 `pageNum/pageSize/keyword`；只返回 `projectRole=creator` 的活动项目成员及有效未删除平台账号的 `userId/userName/nickName/avatar/deptId/deptName/projectRole/producerCode` 安全摘要，其中兼容字段 `producerCode` 由 `sys_user.nick_name` 派生。关键字只匹配账号和昵称；候选响应不是写入授权，创建、编辑、导入、首次分配和改派事务仍重新校验成员状态、项目角色和用户昵称。

列表支持 `assetType`、`assetStatus`、`assigneeUserId`、`keyword`、分页和白名单排序。资产列表、详情和制作分项响应分别包含：

- 资产 `allowedActions`：可选 `asset.edit`、`assetItem.add`、`asset.archive`；资产归档只在不存在活动制作分项和活动任务时返回。
- 制作分项 `allowedActions`：可选 `assetItem.edit`、`assetItem.archive`、`assetItem.delete`、`task.assign`；已有正式版本后不返回普通编辑，活动任务阻止归档，任务已开工（`preparing` 及后续状态）或存在任何非 `committed` 版本提交时不返回分配/改派。

- `assetItem.delete` 仅在任务未分配或仍为 `not_started`、没有正式版本且没有非 `committed` 版本提交时返回；`failed` 提交同样阻止删除。项目可写、NAS 就绪、父资产/分项活动状态、平台 `shotgrid:asset:archive` 权限及项目管理范围仍是共同前提。

- 制作分项 `thumbnail`：只来自当前最新版本首个缩略图文件；无缩略图返回 `null`，不回退旧版本。
- 父资产 `thumbnail`：按活动制作分项 `(sortOrder, assetItemId)` 升序选择第一张可用缩略图；前端不得根据视图或加载顺序重新计算。
- 缩略图 URL 只使用受保护相对路径 `/shot-grid/versions/{versionId}/files/{fileId}/download`，必须经统一鉴权请求层获取 Blob。

`POST /asset-items/{assetItemId}/delete` 使用上述完整项目路径，请求为 `{ "reason": "新增后不再需要", "lockVersion": 0 }`，原因去除首尾空白后必须为 1–500 字。成功返回 `{ projectId, assetId, deletedAssetItemId }`。Service 在锁内重新校验并将目标分项标记为 `lifecycle_status=archived, del_flag=2`，存在未开始任务时一并逻辑删除该任务；任务已开始返回 `SG_ASSET_TASK_ALREADY_STARTED`，已有版本返回 `SG_ASSET_HAS_VERSION`，未完成提交返回 `SG_ASSET_ITEM_SUBMISSION_IN_PROGRESS`，锁冲突返回 `SG_OPTIMISTIC_LOCK_CONFLICT`，均为 HTTP 409。删除原因与结果必须同事务写审计，任何失败整体回滚。父资产和其他分项不变，不删除 NAS 文件，也不创建清理任务；可以删掉最后一个未开始分项并保留空资产，后续重新新增。归档接口保持原语义，归档的历史分项继续展示。删除成功后前端刷新详情、资产列表、缩略图与履历，已删分项不再出现在标签和卡片中。

创建请求示例：

```json
{
  "assetType": "Environment",
  "assetName": "动力舱室内",
  "description": "低温休眠舱内部环境",
  "sortOrder": 10,
  "remark": "保持冷蓝色调",
  "items": [
    {
      "productionItem": "动力舱恐怖气氛主视角",
      "description": "恐怖气氛主视角",
      "sortOrder": 10
    }
  ]
}
```

创建资产的数据库事务必须：

1. 生成并冻结安全 `storageDirName` 和路径键；
2. 创建资产；
3. 创建一个或多个制作分项；制作分项名称允许为空；
4. 不创建 `ensure_asset_directory` Outbox，目录状态保持 `not_created`；
5. 所有制作分项保持 `unassigned`，创建接口不接收 `assigneeUserId/taskDescription`，也不创建任务；
6. 项目管理人后续通过第 15.1 节独立委派，第一次委派才创建 `not_started` 的唯一 `asset_image` 任务；制作人开始该资产任一制作分项任务时才异步确保共享资产目录。

资产详情返回制作分项列表、每个分项的唯一任务及最新/最终版本、后端动作集合、确定性缩略图、使用镜头数和 `directoryStatus`。资产类型和 `storageDirName/storagePathKey` 保持创建时的目录快照。普通 PUT 接受可选 `assetName`、描述、排序、备注和 `lockVersion`；名称省略保留，显式 null、空白或超过 200 字符拒绝。名称共用创建时的规范化与安全校验，在项目协调锁和资产乐观锁内查重（排除本资产），冲突返回 409 `SG_ASSET_NAME_CONFLICT`。改名在同一事务更新规范键及所有未删除分项任务标题，递增受影响任务锁号和资产锁号，并审计旧名与新名；不修改任务状态、分项内容、目录 Outbox、NAS 路径或既有版本文件名。后续版本提交按新资产名称生成文件名，仍写入原目录。描述、排序和备注仍是完整快照，省略描述或备注表示清空，省略排序表示归零。改类型或目录迁移仍须后续受控动作。制作分项仅在未分配或唯一任务仍为 `not_started` 且尚无版本时可补充或纠正主数据；任务进入 `preparing/in_progress/pending_review/revision/completed` 后，其名称、描述、排序和备注等主数据立即禁止普通修改。归档不能级联删除历史版本。资产和制作分项写接口均在锁内拒绝 `completed/archived` 项目；资产导入 preview 先普通读取拒绝，commit 再锁项目重检。

前端展示边界：资产列表、卡片和类型看板使用父资产 `thumbnail` 作为单张代表图；资产详情头部忽略父资产代表图，按活动 `items` 的 `(sortOrder, assetItemId)` 稳定顺序逐项展示 `item.thumbnail`、制作分项名称及 `latestVersion` 状态。任一分项 `thumbnail=null` 时保留该分项独立占位，禁止回退旧版本、父资产代表图、归档分项或其他分项图片。

资产描述字段冻结：详情额外返回必填只读布尔字段 `descriptionLocked`，通过当前资产全部未删除分项及其未删除任务派生，包含已归档分项。任一任务为 `preparing/in_progress/pending_review/revision/completed` 即为 `true`；没有任务或均为 `not_started` 则为 `false`。此标记不持久化，不替代平台权限、项目管理范围、项目/NAS 状态或资源生命周期门禁。

锁定后 `asset.edit` 仍用于修改排序和内部备注；PUT 必须带回原资产描述，不能修改或清空该字段。省略 `description` 仍表示清空，因此有非空锁定说明时会被拒绝，不改变原完整快照契约。后端取得与开工共用的项目协调锁及资产锁后重新检查；越界修改返回 HTTP 409 / `SG_ASSET_DESCRIPTION_LOCKED`，整次写入回滚，不更新排序、备注或成功审计。规范化后与原说明相同的文本允许保存元数据，但保留锁定说明的原始存储文本。开工只增加任务锁号，旧资产锁号不能替代这次状态复核。前端用 `ElInput readonly` 显示资产描述；旧弹窗收到上述冲突时恢复原说明并保留排序和备注草稿，后续保存仍使用打开时的锁版本。独立分项和删除规则不受此字段级限制变更影响。

### 15.7 任务查询与编辑 API

```http
GET /shot-grid/tasks/mine
GET /shot-grid/projects/{projectId}/tasks
GET /shot-grid/tasks/{taskId}
PUT /shot-grid/tasks/{taskId}
Permissions:
  shotgrid:task:list|query|edit
```

项目任务列表支持 `taskKind`、`taskStatus`、`assigneeUserId`、`dueDateFrom`、`dueDateTo`、`priority`、`scope=project|mine` 和分页。所属项目成员可以只读查看项目任务；工作台使用独立 `GET /shot-grid/tasks/mine` 跨项目查询，负责人范围由后端根据当前用户强制注入，不能相信前端筛选来判定写权限。任务列表与详情的 `assignee` 返回安全摘要 `{userId,userName?,nickName?,producerCode?,memberStatus?}`；业务页面统一优先展示 `userName`，`nickName` 仅作为缺失时回退。

任务详情审计字段不得暴露目录 Worker 的租约 owner。历史任务若曾把内部 owner 误写入 `updateBy`，服务端应从该镜头最近成功的目录操作回溯业务发起人；只有发起人证据缺失时才显示“系统目录服务”。

`PUT` 只允许项目管理人或管理员在任务仍为 `not_started` 时修改 `requirements`、`priority`、`dueDate` 和 `lockVersion`，不能直接修改状态或负责人。进入 `preparing/in_progress/pending_review/revision/completed` 后详情不再返回 `task.edit`，直接调用更新接口也必须在任务行锁内返回 HTTP 409 / `SG_INVALID_STATE_TRANSITION`。负责人变更必须使用 `assign` 动作；状态只通过开始、版本提交和审核动作改变。

独立业务前端工作台真实调用 `/tasks/mine`，支持任务类型、状态、优先级、截止区间、关键字、排序和服务端分页；行项进入 `/tasks/:taskId`。任务详情展示项目、归属对象、要求、负责人、锁版本及版本摘要，并仅在平台权限与 `allowedActions` 同时满足时开放编辑或版本提交；开工操作位于镜头/资产管理页，任务详情只等待管理人员放行。

镜头任务的 `GET /shot-grid/tasks/{taskId}` 额外返回详情专用 `shotProduction`：`durationMs/description/shotSize/cameraPosition/cameraMovement/focalLength/dialogue/soundEffect/colorReference/remark`。这些字段来自任务当前关联的 `sg_shot` 只读投影，供制作人在任务详情完整查看制作资料；任务列表及其中的 `target` 继续保持摘要结构，不返回该完整对象。分配和改派弹窗使用镜头详情中的同组字段只读展示；任务 `requirements` 与 `shotProduction.description` 不同时，前端把前者作为“任务补充要求”独立显示，相同时不重复。

### 15.7.1 项目排期、未排期池与改期历史 API

```http
GET /shot-grid/projects/{projectId}/schedule
Permission: shotgrid:task:list

GET /shot-grid/projects/{projectId}/schedule/unscheduled
Permission: shotgrid:task:list

GET /shot-grid/tasks/{taskId}/schedule-changes
Permission: shotgrid:task:query

PUT /shot-grid/tasks/{taskId}/schedule
Permission: shotgrid:task:schedule
Header: Idempotency-Key
```

#### 15.7.1.1 排期读取

`GET /projects/{projectId}/schedule` 接收：

```text
windowStart, windowEnd
targetKind=all|shot|asset_item
groupBy=assignee|task_kind|status|episode|scene|asset_type
assigneeUserIds, taskStatuses, priorities, keyword
episodeIds, sceneIds, assetTypes
pageNum, pageSize（最大 1000）
```

- `windowStart/windowEnd` 是必填秒级业务本地时间，不接受偏移时区或小数秒。
- 当前排期或首版基线与窗口相交的任务进入结果；按分组稳定键、目标业务排序键和 `taskId` 分页。
- `lanes[]` 返回 `laneId/laneType/name/sortOrder/taskCount/conflictCount`。
- `rows[]` 返回任务/目标/负责人安全摘要、状态、优先级、当前范围、基线范围、`lockVersion`、项目内同人冲突摘要和 `allowedActions`。
- 响应带 `serverTime`；正常、临期、逾期和基线偏差由前端根据原始时间本地重算，不保存为任务状态。
- 当前筛选不得缩小冲突事实。冲突始终基于当前项目内同一负责人、未完成、活动且有完整当前排期的全部任务计算。

`GET /schedule/unscheduled` 只返回已存在真实任务、负责人有效、未完成但当前排期为空的任务，支持相同领域筛选和服务端分页。未委派镜头或资产制作分项没有 `sg_task`，不得进入未排期池或由该接口生成虚拟任务。

`GET /tasks/{taskId}/schedule-changes` 按 `createTime DESC, scheduleChangeId DESC` 分页返回结构化历史。读取仍受任务所属项目和项目访问范围约束，不能因知道任务 ID 跨项目读取。

#### 15.7.1.2 排期写入

请求示例：

```json
{
  "lockVersion": 8,
  "expectedStartTime": "2026-09-01T09:00:00",
  "expectedEndTime": "2026-09-05T18:00:00",
  "operationSource": "gantt",
  "changeReason": "上游素材延迟交付",
  "overlapAcknowledged": false,
  "expectedConflictTaskIds": []
}
```

写入规则：

- 时间必须完整、秒级、无偏移且结束严格晚于开始；首版不接受两个时间同时为空来取消排期。
- 排期更新允许开始时间早于服务端当前时间，以表达既有计划或延期；时间经过不触发状态动作。
- 原因规范化后必须非空且不超过 500 字符。`operationSource` 只允许 `swimlane/gantt/dialog`；`changeType` 由后端根据前后范围推导。
- 写权限要求 `shotgrid:task:schedule`，且操作者是目标项目 `director` 或具备 `has_all_scope` 管理范围。制作人员、已完成任务、归档/完成项目、逻辑删除任务和失效目标均拒绝。
- Service 采用“项目协调锁 → 任务锁”顺序，锁内复核实时权限、数据范围、项目/目标/任务状态、负责人、`lockVersion`、时间、幂等键和冲突集合。
- 首次排期同事务把当前范围复制到基线；后续改期严禁修改基线。当前范围、`dueDate`、任务锁版本、`sg_task_schedule_change` 和 `SysOperLog` 同事务提交或回滚。
- 改期不修改负责人和任务状态，不创建目录 Outbox，不触发版本、审核、提交或 NAS/Redis/外部 I/O。

#### 15.7.1.3 冲突二次确认

- 2026-09-10 开工规则：镜头任务和资产制作分项任务在开工时建立首次排期，不因同一负责人其他任务的排期重叠而拒绝，也不要求先到排期页处理。仍须校验开工权限、项目范围、状态、乐观锁、负责人、时间范围及人工确认，并在同一事务保存首次排期基线、历史、目录 Outbox 和审计。排期 API 的冲突提示与二次确认规则保持不变。

同项目、同负责人、两个未完成活动任务的当前区间按 `[start,end)` 判断；前一任务结束等于后一任务开始不冲突。发现冲突且尚未确认时返回：

```text
HTTP 409 / SG_TASK_SCHEDULE_OVERLAP
data = { conflicts[], conflictTaskIds[] }
```

前端展示冲突后，以 `overlapAcknowledged=true` 和服务端上次返回的稳定有序 `expectedConflictTaskIds` 重试。后端在项目协调锁内复算：集合相同则允许保存并记录确认快照；集合变化继续返回同一错误并要求重新确认；任务锁版本变化返回 `SG_OPTIMISTIC_LOCK_CONFLICT`。

同一任务、操作人和 `Idempotency-Key` 重放返回首次成功结果，不重复写历史或递增版本；相同键绑定不同规范化命令返回 `SG_IDEMPOTENCY_CONFLICT`。

#### 15.7.1.4 开工兼容

- 任务已有当前排期：开工窗口只读展示该范围，开工命令省略时间并保留现值；计划开始已过去不构成拒绝开工理由。
- 任务尚无当前排期：开工继续要求完整范围并拒绝新的过去开始时间；开工 Service 复用排期领域逻辑冻结基线并写首次历史。
- 已有排期如需修改，必须先调用排期写接口；开工接口不得形成第二套改期规则。

### 15.8 版本与修改问题查询 API
```http
GET  /shot-grid/tasks/{taskId}/versions
GET  /shot-grid/versions/{versionId}
GET  /shot-grid/tasks/{taskId}/issues
GET  /shot-grid/versions/{versionId}/review-context
POST /shot-grid/versions/{versionId}/issues
Permissions:
  shotgrid:version:list|query
  shotgrid:note:list|add
```

- 版本和问题列表必须分页；版本默认按版本号倒序，open 问题按来源版本号和创建时间稳定排序。
- 版本列表和详情中的 `submitterName` 使用 `sys_user.user_name` 展示业务用户名；`sys_user.nick_name` 仅继续用于冻结的业务文件名制作人标识，展示规则不得触发历史文件重命名。
- `GET /shot-grid/versions/{versionId}` 额外返回非空只读 `productionTarget`，它与版本、任务、镜头或资产制作分项在同一次受保护查询中投影，不新增审核单重复事实。`targetType=shot` 时返回 `requirements + shot{durationMs,description,shotSize,cameraPosition,cameraMovement,focalLength,dialogue,soundEffect,colorReference,remark}`；`targetType=asset_item` 时返回 `requirements + asset{assetId,assetItemId,assetType,assetName,assetDescription,assetRemark,productionItem,itemDescription,itemRemark}`。两种目标只能返回对应的一个子对象；接口继续只要求 `shotgrid:version:query` 与项目访问，不额外要求 `shotgrid:task:query`。
- 任务详情内的版本历史和版本详情使用真实查询 API；`/versions/:versionId` 归属 `reviews` 路由范围。下载必须调用第 15.10 节专用授权接口，不得拼接平台存储地址。
- 所属项目成员可以只读访问版本、问题、处理说明和确认历史；制作人员只能随本人任务版本提交写入逐条处理说明，不能创建或确认问题。
- 保存问题草稿接受 `content/mediaTimeMs/annotations/referenceFileIds`，不接受 `isMandatory`；文字或标注必须至少一项有效，并按第 16 节校验。审核上下文额外返回 `currentVersionDrafts[]`，每项包含 `draftId/projectId/reviewListId/versionId/reviewerUserId/reviewerName/content/mediaTimeMs/annotations/referenceFiles/lockVersion/createTime/updateTime`。正式问题的 `referenceFiles[]` 同样返回 `fileId/originalName/contentType/fileSize/downloadUrl`。
- 草稿参考文件下载：`GET /shot-grid/issue-drafts/{draftId}/reference-files/{fileId}/download`；仅审核方在实时项目权限校验通过后访问。正式问题参考文件下载：`GET /shot-grid/issues/{issueId}/reference-files/{fileId}/download`；制作人与其他授权项目成员必须同时通过项目关系、问题引用和平台显式 deny 校验。
- 镜头视频草稿的 `mediaTimeMs` 不能超过媒体允许范围；资产图片草稿禁止携带 `mediaTimeMs`。草稿在审核待决期间可携带乐观锁编辑或删除；经 `reject` 发布为正式问题后不可覆盖，状态只由后续版本审核动作改变。
- 旧 `/versions/{versionId}/notes` 与 `/notes/{noteId}/replies|reply|resolve` 全部移除。


#### 退回后追加问题（2026-09-10）

2026-09-10：退回动作无论是否含新草稿都须二次提醒审核人检查是否还有遗漏或待补充问题，取消保留当前内容。最新退回版本在任务仍为 revision、制作人尚未受理下一版提交时，允许有 shotgrid:note:add 权限的项目管理人或全范围管理员追加正式问题（文字、画面标注、附件复用既有契约）；发送后立即进入制作人问题查询，已发送内容仍不可修改或删除。追加必须持有项目、任务、版本锁，复核最新版本和未解决提交；不重开审核单、不改变任务状态或候选，递增来源版本锁，同事务写 sg_note、文件引用和审计。下一版已受理（含发布中、失败待重试）或已生成时禁止追加旧版；追加先成功则原提交预检快照失效，制作人须刷新并补齐处理说明。

- 新增 `POST /shot-grid/versions/{versionId}/additional-issues`，要求 `shotgrid:note:add` 与项目审核管理范围；请求复用问题内容字段，增加必填 `lockVersion`（来源版本锁）。响应为 `ShotGridIssueDetailModel`，沿用标准响应 envelope。
- `GET /shot-grid/versions/{versionId}/review-context` 增加 `canAppendIssues`；前端须再与接口权限、当前选中候选相交。写入时始终在锁内复核，不以查询结果代替授权。
- 追加使用独立“追加并发送问题”按钮及二次确认；取消或失败保留输入和附件。正式问题继续绑定原版本、原选中候选，并进入既有跨版本处理与确认流程。
- 无数据库结构变更，不增加新意见表，不变更普通待审核草稿接口语义。



### 15.9 人工批量审核单 API

本节接口已转化为代码。`manual_batch` 使用现有主表与有序多版本关系，不新增重复事实表；写接口由平台权限、项目管理人角色、项目归属、状态机、乐观锁和同事务审计共同约束。

```http
GET  /shot-grid/projects/{projectId}/review-lists
POST /shot-grid/projects/{projectId}/review-lists
GET  /shot-grid/review-lists/{reviewListId}
PUT  /shot-grid/review-lists/{reviewListId}
POST /shot-grid/review-lists/{reviewListId}/versions
DELETE /shot-grid/review-lists/{reviewListId}/versions/{versionId}
PUT  /shot-grid/review-lists/{reviewListId}/versions/order
POST /shot-grid/review-lists/{reviewListId}/activate
POST /shot-grid/review-lists/{reviewListId}/complete
POST /shot-grid/review-lists/{reviewListId}/archive
Permissions:
  shotgrid:reviewList:list|add|query|edit|activate|complete|archive
```

- 人工创建时 `reviewMode=manual_batch`、`reviewStatus=draft`；自动单版本审核单不接受这些编辑接口。
- 只有草稿可以添加、移除或排序版本；激活后版本集合冻结。
- 加入的版本必须属于同一项目且为可审核版本，不能跨项目关联。
- 激活、完成、归档和排序请求均携带 `lockVersion`；排序提交完整 `{versionId, sortOrder}` 集合并在一个事务内校验唯一性。
- 完成人工审核单不批量修改版本状态；版本仍通过 `/versions/{versionId}/review-actions` 独立审核。
- 创建接口可在同一事务携带初始 `versionIds`，避免前端两步创建产生无版本孤立草稿；后续增删和排序仍只允许草稿。
- 激活时所有版本必须仍为 `pending_review`；完成时不得存在 `pending_review` 版本。

### 15.10 Shot Grid 文件下载与 NAS 路径 API

```http
GET /shot-grid/projects/{projectId}/files
GET /shot-grid/versions/{versionId}/files/{fileId}/download
GET /shot-grid/shots/{shotId}/nas-path
GET /shot-grid/assets/{assetId}/nas-path
Permission:
  shotgrid:file:download
  shotgrid:storage:path
```

- 项目文件分页使用 `shotgrid:storage:path` 与项目访问双门禁，只查询活动 `sg_version_file → sg_version → sg_task → sys_file_info` 正式关系。支持 `keyword`、`fileRole`、`versionStatus`、`taskKind`、分页及 `submittedTime|businessFileName|fileSize` 白名单排序；关键字只匹配业务文件名、原文件名和任务名。
- 文件项返回 `fileId/projectId/versionId/taskId/taskName/taskKind/versionNo/versionNumber/versionStatus/originalName/businessFileName/role/isPrimary/contentType/fileSize/nasRelativePath/publishedTime/submittedTime/downloadUrl/thumbnail`。`thumbnail` 只投影同一版本中活动的首个 `file_role=thumbnail` 文件，结构为 `{fileId,url}`；没有派生缩略图时返回 `null`，不得回退旧版本、原始大文件或公开地址。不得返回 `storedName`、`storageKey`、平台物理路径、文件哈希、NAS 凭据或内部路径键；镜头/资产归属继续通过任务详情推导，不在文件关系重复维护。
- 下载接口先执行版本、任务、项目角色、`sg_version_file` 与 `sys_file_reference(businessType=shotgrid_version)` 双重文件关系校验，再复用平台流式下载与 HTTP Range 能力，并以净化后的 `business_file_name` 设置安全下载名；平台显式 `deny` ACL 始终优先于业务成员授权。
- 原生视频播放器使用 `POST /shot-grid/versions/{versionId}/files/{fileId}/playback-ticket` 领取短期票据，再访问 `GET /shot-grid/playback/{ticket}/versions/{versionId}/files/{fileId}`。Redis 只保存票据哈希、用户/会话哈希和资源绑定，不保存明文登录 Token；播放请求每次校验登录会话仍有效，并从数据库重建用户权限后重新执行项目范围、文件关系与 ACL 决策。Redis 不可用时失败关闭，不回退为公开文件 URL。
- 路径接口只返回经权限校验的目录/文件路径快照和复制文本，不返回 NAS 凭据或平台 `storageKey`。
- 浏览器端未确认桌面协议处理器前，接口和页面都不承诺直接打开 UNC 路径。
- 用户通过 SMB 直接访问 NAS 时不经过平台权限；部署必须额外配置 NAS/AD/Windows 共享 ACL。

### 15.11 镜头与资产生产履历读取 API

生产履历是镜头或资产详情页的只读聚合读模型，用于一次返回来源对象、当前阶段、任务泳道、不可覆盖版本及其审核闭环。前端不得为每个制作分项、版本或问题分别串联现有详情接口形成 N+1 请求，也不得在浏览器中重新推断阶段、计数和证据等级。

```http
GET /shot-grid/projects/{projectId}/shots/{shotId}/production-history
Permissions (strict AND):
- shotgrid:shot:query
- shotgrid:version:query
- shotgrid:reviewList:query
- shotgrid:note:list

GET /shot-grid/projects/{projectId}/assets/{assetId}/production-history
Permissions (strict AND):
- shotgrid:asset:query
- shotgrid:version:query
- shotgrid:reviewList:query
- shotgrid:note:list
```

两个接口均要求有效登录态、上述四项平台权限的严格 AND 和 `ProjectAccess` 项目访问；资源必须属于路径中的项目。镜头接口以 `shotgrid:shot:query` 作为对象读取权限，资产接口以 `shotgrid:asset:query` 作为对象读取权限，两者都必须同时具备 `shotgrid:version:query`、`shotgrid:reviewList:query` 和 `shotgrid:note:list`，因为同一响应会完整聚合版本、审核单、审核动作和修改问题。任一权限缺失时必须按平台统一鉴权语义拒绝整个请求，不得只凭对象查询权限返回敏感子集，也不得静默删减字段形成含义不完整的履历。镜头不存在或不属于项目时返回 HTTP 404 / `SG_SHOT_NOT_FOUND`，资产不存在或不属于项目时返回 HTTP 404 / `SG_ASSET_NOT_FOUND`；认证和鉴权失败沿用平台统一语义。成功响应使用标准 envelope，`data` 固定为：

```json
{
  "subject": {},
  "summary": {},
  "lanes": [],
  "events": []
}
```

#### 15.11.1 `subject` 与 `summary`

`subject` 返回当前详情对象的安全摘要：

| 字段 | 类型 | 规则 |
| --- | --- | --- |
| `subjectType` | `shot\|asset` | 路径决定，不接受前端输入 |
| `subjectId/projectId` | `int` | 真实领域主键 |
| `projectCode/projectName` | `string` | 项目安全摘要 |
| `code` | `string?` | 镜头稳定代码；资产可为空 |
| `name` | `string` | 镜头或资产显示名称 |
| `description` | `string?` | 当前主数据说明 |
| `lifecycleStatus` | `active\|archived` | 业务生命周期，不使用 `delFlag` 代替 |
| `assetType` | `Character\|Environment\|Prop?` | 仅资产返回 |
| `thumbnailFileId` | `string?` | 后端只在 `lifecycleStatus=active` 的泳道中按排序选择代表缩略图文件 ID；没有活动泳道缩略图时返回 `null`，不得回退到归档泳道；不返回公开 URL、NAS 路径或物理存储键 |
| `createdAt` | `datetime` | 领域对象创建时间 |

`summary` 返回整个对象的聚合阶段与计数：

```text
currentStage, activeStep,
laneCount, taskCount, versionCount,
reviewActionCount, rejectionCount,
issueCount, openIssueCount, resolvedIssueCount,
finalVersionCount
```

所有计数为大于等于 0 的整数。`currentStage` 与 `activeStep` 的映射固定为：

| `currentStage` | `activeStep` | 含义 |
| --- | ---: | --- |
| `created` | 0 | 来源对象已经建立但尚无任务 |
| `assigned` | 1 | 已建立任务，尚未开始 |
| `production` | 2 | 任务正在制作 |
| `review` | 4 | 已提交不可变版本，当前版本待审核；步骤 3“提交版本”已完成 |
| `revision` | 4 | 审核退回后的制作—提交—审核循环；具体返修节点由版本时间线表达 |
| `final` | 5 | 已存在最终版本且任务已完成 |

镜头只有一个 `shot` 泳道。资产的每个未逻辑删除制作分项形成一个 `assetItem` 泳道，并通过 `lifecycleStatus=active|archived` 保留业务归档状态；资产汇总阶段只读取 `active` 泳道，归档泳道继续保留在 `lanes/events` 供追溯但不阻塞当前进度。无活动泳道时为 `created/0`，全部活动泳道完成时为 `final/5`，任一活动泳道返修时为 `revision/4`，其余情况取未完成活动泳道中最早的 `activeStep`。历史计数覆盖响应中全部未逻辑删除泳道及其任务、版本和审核记录，包括已经业务归档但仍需追溯的制作分项。前端六步展示文案固定为“创建/导入、委派、制作、提交版本、审核、完成”；`revision` 不是第七步，返修循环在版本时间线中展开。

#### 15.11.2 `lanes`

每个泳道返回：

```text
laneId, laneType, name, sortOrder, lifecycleStatus,
sourceImportBatchId, currentStage, activeStep,
task, latestVersion, finalVersion,
versionCount, reviewActionCount, rejectionCount,
issueCount, openIssueCount
```

- `laneType` 只允许 `shot|assetItem`；镜头泳道 `laneId` 为镜头 ID，资产泳道 `laneId` 为制作分项 ID。
- `sourceImportBatchId` 只有当前正式记录保存了明确来源批次时才返回；为空时不得推断为 Excel 导入。
- `task` 为空表示尚未建立任务；非空时返回 `taskId/taskName/taskKind/taskStatus/priority/dueDate/assignee/createTime/updateTime`。`taskKind` 只允许 `shot_video|asset_image`，`taskStatus` 只允许 `not_started|preparing|in_progress|pending_review|revision|completed`；`preparing` 用于镜头或资产任务等待各自目录 Outbox。
- `assignee` 与本节其他操作人统一使用安全摘要 `{userId?, userName?, nickName?}`；页面优先显示账号 `userName`，昵称仅为补充或历史回退。
- `latestVersion` 和 `finalVersion` 使用 `{versionId,versionNo,versionNumber,versionStatus,submittedTime}`；`versionStatus` 只允许 `pending_review|rejected|final`。

#### 15.11.3 `events` 与证据等级

`events` 按 `occurredAt,eventId` 时间正序返回。通用字段为：

```text
eventId, eventType, occurredAt, evidenceLevel,
title, description, laneIds[], actor?, resourceRef,
importBatch?, versionCycle?
```

`eventType`、证据和负载规则固定为：

| `eventType` | 证据 | 规则 |
| --- | --- | --- |
| `subject_created` | `confirmed` | 来自镜头或资产正式创建时间；`resourceRef` 指向 `shot|asset` |
| `subject_imported` | `confirmed` | 仅在资产制作分项保存明确 `sourceImportBatchId` 且批次有提交时间时返回；`laneIds` 表示该批次建立的分项 |
| `lane_created` | `confirmed` | 仅用于 `sourceImportBatchId` 为空的手工资产制作分项，来自分项自身 `createTime/createBy`；`resourceRef` 指向 `assetItem`，导入分项不得重复返回该事件 |
| `task_created` | `inferred` | 任务 `createTime` 只能证明任务记录建立，标题固定表达“制作任务已建立”，不得宣称该时刻已有可审计的首次委派命令、开始或改派 |
| `version_cycle` | `confirmed` | 来自不可覆盖的正式版本；一个事件完整携带本版 `versionCycle` |

`evidenceLevel` 只允许 `confirmed|inferred`。页面必须把 `inferred` 显示为“按现有记录推断”，不得与确认事实使用相同视觉和文案。当前表结构不能重建的旧改派、旧开始、暂停或恢复历史必须缺省；禁止使用当前负责人、任务更新时间或通用操作日志反推并伪造事件。镜头当前不保存可直接证明的来源批次，因此不得根据名称、时间或 Excel 业务习惯生成镜头导入事件。

`resourceRef={resourceType,resourceId}` 只提供稳定资源标识，不返回前端路由。`resourceType` 允许 `shot|asset|assetItem|importBatch|task|version|reviewList|issue`。`importBatch` 只随 `subject_imported` 返回，字段为：

```text
batchId, originalFileName, importType, batchStatus,
committedBy?, committedTime?
```

`importType` 只允许 `shot|asset`，`batchStatus` 只允许 `previewed|committing|committed|failed|expired`。第一版业务端没有导入批次详情深链，前端只展示来源摘要。

#### 15.11.4 `versionCycle`

每个 `version_cycle` 事件包含：

```text
versionId, versionNo, versionNumber, versionStatus,
changelog, submittedTime, submitter,
primaryFile?, thumbnailFile?, autoReviewList?,
reviewActions[], sourceIssues[], issueResponses[], issueVerifications[]
```

- `primaryFile/thumbnailFile` 使用安全摘要 `{fileId,businessFileName,fileRole,isPrimary,contentType?,fileSize}`，不返回 NAS 路径、平台物理文件名、存储键或摘要；
- `autoReviewList` 为空表示当前版本没有可用自动审核单，否则返回 `reviewListId/reviewListName/reviewStatus`；
- `reviewActions` 是对本版执行的审核动作，字段为 `actionId/actionType/fromStatus/toStatus/reason/reviewer/createTime`，`actionType` 只允许 `approve|reject|defer`；
- `sourceIssues` 只包含首次在本版提出的问题，字段为 `issueId/originVersionId/originVersionNumber/reviewer/content/mediaTimeMs/hasAnnotations/annotationCount/status/resolvedInVersionId/resolvedInVersionNumber/createTime/updateTime`。生产履历不返回原始 `annotations` 聚合载荷，具体结构化画面批注只通过受权限保护的审核详情接口读取；
- `issueResponses` 只包含提交本版时制作人对历史 open 问题保存的逐条处理说明，字段为 `responseId/issueId/originVersionId/originVersionNumber/responseText/responder/createTime`；
- `issueVerifications` 只包含审核本版时对历史问题保存的逐条确认，字段为 `verificationId/issueId/originVersionId/originVersionNumber/checkedVersionId/checkedVersionNumber/result/comment/reviewer/createTime`，`result` 只允许 `resolved|still_present`。

四个数组按“本版审核动作、本版来源问题、本版处理说明、本版审核确认”分开投影，不得把某个问题的全部跨版本记录嵌回 `sourceIssues`，也不得复制或迁移问题身份。字段语义继续服从第 15.4 节的跨版本问题闭环。

#### 15.11.5 前端跳转、错误与实现边界

前端根据稳定资源标识和 `versionCycle` 中的关联对象使用 Vue Router 导航：任务进入 `/tasks/:taskId`，版本进入 `/versions/:versionId`，自动审核单进入 `/reviews/:reviewListId`。问题的文字、时间点、标注数量和状态摘要在版本节点内展开，具体画面标注进入所属审核单后按审核详情权限读取；当前审核页尚未实现按 `issueId` 定位，因此不得生成带 `issueId` 的伪深链。导入批次没有独立业务端详情路由时不渲染跳转。

页面必须实现加载、空历史、请求失败、无权限、资源不存在和重试状态；5xx 不得伪装为 `events=[]`。对象、项目或制作分项切换时取消过期请求并隔离迟到响应。

第一版不新增数据库表和 Alembic 迁移，只从 `sg_shot/sg_asset/sg_asset_item/sg_task/sg_version/sg_version_file/sg_review_list/sg_review_action/sg_note/sg_version_issue_response/sg_issue_verification/sg_import_batch` 等既有正式记录批量聚合。六阶段是当前进度投影，不等于六条确认审计事件。未来如需从上线时刻开始完整记录委派、改派、开始、暂停和恢复命令，可以评审后增加 append-only 的 `sg_production_event`；该表是后续增强项，不是本版已实现能力，也不得宣称能自动补齐历史事件。

## 16. 批注数据契约

`sg_review_issue_draft.annotations` 与发布后的 `sg_note.annotations` 使用同一结构；发布事务原样复制规范化 JSON。顶层包含 `schemaVersion`：

```json
{
  "schemaVersion": 1,
  "sourceWidth": 1920,
  "sourceHeight": 1080,
  "items": [
    {
      "id": "annotation-client-uuid",
      "type": "circle",
      "color": "#ff3b30",
      "strokeWidth": 0.004,
      "points": [
        { "x": 0.25, "y": 0.30 },
        { "x": 0.42, "y": 0.58 }
      ],
      "text": null
    }
  ]
}
```

规则：

- `x`、`y`、`strokeWidth` 使用 `0..1` 归一化值。
- 每个坐标必须校验范围。
- 服务端最多接受 100 个批注 item、每个 item 512 个点、合计 4096 个点，批注 JSON UTF-8 大小不超过 64 KiB；批注类型是满足 `^[A-Za-z][A-Za-z0-9_-]{0,31}$` 的安全可扩展字符串，不限定为当前 UI 已知图形。
- `sourceWidth`、`sourceHeight` 只用于还原与诊断，不作为坐标事实。
- 视频批注时间使用非负整数 `mediaTimeMs`，并且不能超过镜头时长；资产图片意见禁止携带该字段。
- 文本经过长度限制和安全转义。
- 不接受图片 Data URL、Blob URL 或任意 HTML。
- 当前前端工具约定：`point` 使用 1 个坐标，`rectangle` 和 `arrow` 使用 2 个起止坐标，`freehand` 使用 1 至 512 个连续坐标及归一化 `strokeWidth`，`text` 使用 1 个锚点和非空 `text`；自由曲线在拖动中实时预览，并按最小距离采样控制载荷，箭头渲染按媒体画幅换算线段角度，文字只通过 Vue 文本插值渲染。

## 17. 文件访问与媒体设计

### 17.1 项目成员文件下载授权

已确认：

- `sys_file_reference` 只表达业务引用和删除保护。
- 它不会自动让项目成员获得下载权限。

冻结方案：提供 Shot Grid 专用授权下载/预览接口，并为平台文件访问服务增加仅适用于 `businessType=shotgrid_version` 的受控业务授权扩展，不为每个项目成员批量复制 `sys_file_acl` 行。

授权顺序：

1. 验证登录和 `shotgrid:file:download`；
2. 验证 `fileId` 确实通过 `sg_version_file` 和 `sys_file_reference` 绑定目标版本；
3. 验证版本 → 任务 → 项目资源链；
4. 验证项目成员或明确的全项目数据范围；
5. 调用平台文件访问决策，显式 `deny` 仍然优先；
6. 复用底层流式下载、Range、审计和内容类型能力；
7. 使用净化后的 `business_file_name` 设置响应下载名。

必须满足：

- 成员移除或任务改派后权限立即按实时成员/任务关系收回；
- 不覆盖手工 deny ACL；
- 多项目共享文件权限正确；
- 支持 Range；
- 不泄露 `storageKey`；
- 查询使用版本、任务、成员和文件关系索引，不扫描无界数据；
- 能覆盖访问审计。

`sys_file_reference` 本身仍不授予下载权限；只有专用接口完整通过上述决策才允许访问。通用 `/common/files/...` 不因为 Shot Grid 业务引用自动放行项目成员。

审核参考内容遵循相同原则：草稿和正式问题分别使用独立业务引用类型；页面返回的 `downloadUrl` 必须指向上述 Shot Grid 专用接口，不得返回通用私有文件下载 URL 冒充业务授权。

NAS/SMB 直接访问不经过上述接口。部署必须使用 NAS、Windows/AD 或等价共享 ACL 单独控制；若部门共享对全部项目开放，应在上线安全评审中明确接受该平台外访问边界。

### 17.2 媒体处理

待确认：

- 缩略图工具；
- 视频代理和转码工具；
- 任务队列与 Worker；
- 生产媒体最大体积是否需要高于当前平台私有上传的 100 MiB；
- 失败重试；
- 产物保留与清理；
- 多 Worker 去重。

当前主产出物格式已经冻结并按真实字节探测：镜头为 MP4/MOV 容器签名/品牌，资产为 JPEG/PNG 签名；`mov` 已加入平台上传白名单。当前不探测 codec、视频轨、可解码性或执行转码；100 MiB 是平台上传基座限制，不代表媒体代理、转码或真实 NAS 大文件性能已验收。

媒体状态至少需要：

```text
pending
processing
ready
failed
```

是否使用独立媒体任务表在阶段 5 设计前决定。

## 18. 事务边界

必须处于单一数据库事务：

| 动作 | 同事务内容 |
| --- | --- |
| 创建项目 | 项目、总监成员、初始成员、按固定映射增量维护的 `sys_user_role`、仅对 Shot Grid 新建关系写入的 `sg_managed_user_role`、项目存储绑定、初始化目录 Outbox、含 `platformRoleChanges` 的操作日志 |
| 新增/恢复成员 | 锁定目标用户与项目，新增或恢复项目成员，按全部活动成员关系增量维护平台角色与来源标记，写含 `platformRoleChanges` 的操作日志 |
| 修改成员角色 | 锁定目标用户与项目，在未提交事务中更新项目角色，再按最新全部活动成员关系先补所需映射、后释放或保留旧映射，写含 `platformRoleChanges` 的操作日志 |
| 移除成员 | 锁定目标用户与项目，软移除成员，按全部活动成员关系仅撤回 Shot Grid 有来源且无依赖的映射，写含 `platformRoleChanges` 的操作日志 |
| 创建集或资产 | 业务实体；集按集契约创建目录 Outbox，资产包含未分配制作分项和稳定目录快照但不创建对象目录 Outbox；均不得创建任务 |
| 创建镜头 | 未分配镜头、用户填写且场内唯一的 `shot_no`、镜头资产关系和操作审计；`storage_dir_name` 为空，不创建目录 Outbox 或任务 |
| 导入镜头 | 导入批次、集、场次、未分配且保留 Excel 原编号的镜头（可跳号、乱序）、已匹配资产关系、待匹配资产需求和操作审计；镜头目录 Outbox 与任务创建数均固定为 0 |
| 开始镜头任务 | 锁定项目/任务/镜头，冻结 `storage_dir_name`，任务进入 `preparing`，创建幂等目录 Outbox 并写操作审计；Worker 成功后单独回写 `in_progress` |
| 导入资产 | 导入批次、去重资产、逐行未分配制作分项、稳定目录快照、待匹配需求解析、镜头资产关系、操作审计；资产目录 Outbox 与任务创建数均固定为 0 |
| 确认资产分项开工 | 管理人员在项目/任务/父资产/分项锁内复核三版本及人工确认，只开始选中任务；创建或复用共享目录 Outbox，同事务审计，失败全回滚。目录未就绪进入 `preparing`，已成功则 `in_progress`；Worker 只推进已 `preparing` 分项 |
| 分配目标 | 锁定项目和目标；新建唯一任务，或携带任务锁版本改派 not_started 任务；已开工或存在任何非 committed 提交时整体拒绝，批量整批回滚 |
| 创建或调整任务排期 | 按项目协调锁、任务锁顺序复核权限/范围/状态/负责人/时间/锁版本/幂等键和最新冲突集合；首次冻结基线，更新当前范围、`dueDate`、任务版本，新增结构化历史并写 `SysOperLog`；不改变负责人或任务状态 |
| 暂存版本提交 | 锁定项目与任务、重查全部 open 问题、校验逐条处理说明覆盖、保留版本号、生成业务文件名和 NAS 目标、创建 `sg_version_submission` 与 `sg_version_issue_response`、建立 `shotgrid_version_submission` 临时文件引用 |
| 正式提交版本 | 版本、版本文件及 NAS 摘要、切换为 `shotgrid_version` 主文件引用、自动审核单、任务状态、提交状态；版本通过 `submission_id` 反向关联 |
| 保存/修改/删除问题草稿 | 当前待审核版本与活动自动审核单、草稿乐观锁、文字/标注至少一项门禁、操作审计；草稿不进入制作人问题查询 |
| 审核退回 | 带入问题逐条确认、草稿批量发布为正式问题并删除草稿、问题状态与解决版本、审核动作幂等记录/请求哈希/结果快照、版本状态、自动审核单状态、任务修改状态；全部同事务 |
| 审核通过 | 带入问题全部 `resolved` 且任务无 open 问题门禁、问题状态与解决版本、最终唯一性、审核动作幂等记录/请求哈希/结果快照、版本状态、自动审核单状态、任务完成状态、唯一最终交付 Outbox |
| 创建人工审核单 | 审核单、有序版本关系 |
| 修改业务附件 | 领域文件关系、平台业务引用 |

NAS I/O 不得在数据库事务内执行。`sg_storage_operation`、`sg_version_submission` 和 `sg_final_delivery` 负责跨资源编排：目录 Worker 已按“领取短事务 → 事务外路径校验/幂等建目录/写探针 → 结果短事务”实现；版本 Worker 已按“领取短事务 → 事务外唯一临时写入/真实摘要校验/无覆盖原子发布 → 正式版本或失败回写短事务”实现，并继续消费最终交付 Outbox，以硬链接或校验复制发布 `FINAL/` 文件和 `FINAL.json`。数据库事务失败时保留可校验的 NAS 文件并重试提交，不能重新分配版本号或盲目覆盖文件。目录 Worker 和版本 Worker 都默认关闭，真实 UNC E2E 是生产启用门禁。

平台权限缓存不属于数据库事务。项目创建在业务响应码 202、成员新增/恢复/改角/移除在业务成功码 200 后，由控制器统一清理 `ApiGroup.USER_PERMISSION_MUTATION`；失败响应和回滚事务不得清缓存。缓存失效不等于浏览器状态推送，目标用户已打开的 SPA 仍需刷新或重新登录。项目归档不调用平台角色同步，也不清理由角色变化触发的权限缓存。

目录 Worker 的软超时不会终止正在运行的 `asyncio.to_thread` 文件系统调用，只记录诊断并继续续租直至 I/O 退出；不得把该阈值描述为 SMB 硬超时。租约接管期间也不能宣称物理 I/O 绝不重叠，数据库 fencing 保证的是旧结果不能覆盖新终态。当前调度批内串行消费，不能描述为已经启用批内并发。

平台物理文件上传先于业务事务完成。创建版本暂存后必须以 `shotgrid_version_submission` 临时引用保护源文件；正式版本事务原子切换为 `shotgrid_version` 引用。若暂存事务尚未建立引用即失败，已上传但未引用的文件由平台保留、对账和回收流程处理，不能在异常处理中盲目永久删除。

## 19. 错误键

第一批稳定错误键。表中的 code 同时表示真实 HTTP 状态和响应体 `code`：

| errorKey | code | 场景 |
| --- | --- | --- |
| `SG_CURRENT_USER_INVALID` | 401 | 当前登录用户上下文缺少有效用户标识 |
| `SG_PROJECT_ID_INVALID` | 422 | 路径中的项目 ID 非法 |
| `SG_PROJECT_NOT_FOUND` | 404 | 项目不存在或不可见 |
| `SG_PROJECT_VERSIONED_METADATA_IMMUTABLE` | 409 | 项目已有正式版本，类型或画幅不能普通修改 |
| `SG_PROJECT_CODE_CONFLICT` | 409 | 项目编码重复 |
| `SG_PROJECT_CREATE_CONFLICT` | 409 | 并发创建项目发生不可重放冲突 |
| `SG_PROJECT_NOT_READY` | 409 | 项目 NAS 存储尚未就绪，禁止业务写入 |
| `SG_PROJECT_NOT_COMPLETABLE` | 409 | 仍有未完成镜头或资产制作分项，不能完成项目 |
| `SG_PROJECT_ACCESS_DENIED` | 403 | 非项目成员 |
| `SG_LAST_DIRECTOR_REQUIRED` | 409 | 尝试移除或降级最后一名项目管理人 |
| `SG_MEMBER_ALREADY_EXISTS` | 409 | 成员重复添加 |
| `SG_MEMBER_NOT_FOUND` | 404 | 项目成员不存在 |
| `SG_MEMBER_USER_INVALID` | 422 | 待添加用户不存在、已停用或不满足成员条件 |
| `SG_PLATFORM_ROLE_MISSING` | 503 | `shotgrid_admin` 或 `shotgrid_creator` 尚未配置 |
| `SG_PLATFORM_ROLE_DUPLICATE` | 503 | 固定角色键查询到多条平台角色，配置不唯一 |
| `SG_PLATFORM_ROLE_DISABLED` | 503 | 固定平台角色已停用或逻辑删除 |
| `SG_PLATFORM_ROLE_UNSAFE` | 503 | 固定角色复用超级管理员、缺少有效 `shotgrid:navigation:list`、含全局/非 Shot Grid/存储根写权限等不安全配置 |
| `SG_PLATFORM_ROLE_CONTRACT_PROTECTED` | 409 | 管理端尝试改名或删除固定平台角色键 |
| `SG_PROJECT_ROLE_BINDING_PROTECTED` | 409 | 管理端尝试移除活动成员所需或带来源标记的平台角色关系 |
| `SG_ACTIVE_PROJECT_MEMBER_USER_PROTECTED` | 409 | 管理端尝试删除仍有活动项目成员关系或来源标记的用户 |
| `SG_MEMBER_HAS_ACTIVE_TASKS` | 409 | 成员仍有活动任务 |
| `SG_PRODUCER_CODE_REQUIRED` | 422 | 被分配制作任务的成员缺少平台用户昵称（错误键为兼容保留） |
| `SG_PRODUCER_CODE_CONFLICT` | 409 | 历史兼容的项目制作人缩写重复 |
| `SG_EPISODE_NO_CONFLICT` | 409 | 项目内集号重复 |
| `SG_EPISODE_NOT_FOUND` | 404 | 集不存在、不属于目标项目或不可见 |
| `SG_EPISODE_HAS_ACTIVE_SCENES` | 409 | 集仍有活动场次，不能归档 |
| `SG_SHOT_TASK_ALREADY_STARTED` | 409 | 镜头任务已经开始，禁止单条或批量删除 |
| `SG_SHOT_EDIT_PRODUCTION_STARTED` | 409 | 镜头任务已经开始，禁止普通编辑制作字段 |
| `SG_STORAGE_ROOT_NOT_FOUND` | 404 | NAS 根目录配置不存在或不可见 |
| `SG_STORAGE_ROOT_DISABLED` | 409 | NAS 根目录已停用，不能创建新项目 |
| `SG_STORAGE_ROOT_UNAVAILABLE` | 503 | NAS 根目录不可达或不可写 |
| `SG_STORAGE_PATH_INVALID` | 422 | 路径片段非法、越界或使用保留名称 |
| `SG_STORAGE_PATH_CONFLICT` | 409 | 规范化 NAS 路径已被占用 |
| `SG_STORAGE_INITIALIZATION_FAILED` | 503 | 项目目录初始化失败 |
| `SG_STORAGE_OPERATION_NOT_FOUND` | 404 | 目录操作不存在、不属于目标项目或当前用户不可见 |
| `SG_STORAGE_OPERATION_NOT_RETRYABLE` | 409 | 当前目录操作状态不可重试 |
| `SG_SCENE_NO_CONFLICT` | 409 | 集内场次号重复 |
| `SG_SCENE_HAS_ACTIVE_SHOTS` | 409 | 场次仍有镜头 |
| `SG_SCENE_NOT_FOUND` | 404 | 场次不存在、不属于目标项目或不可见 |
| `SG_SCENE_PROLOGUE_INVALID` | 422 | 序场次与 `sceneNo=0/sceneName=序` 规则不一致 |
| `SG_SHOT_NO_CONFLICT` | 409 | 场内镜头号重复 |
| `SG_SHOT_NOT_FOUND` | 404 | 镜头不存在、不属于目标项目或不可见 |
| `SG_SHOT_SEQUENCE_POSITION_INVALID` | 409 | 场内镜头位置超出当前活动镜头范围，需刷新后重试 |
| `SG_SHOT_SEQUENCE_NOT_CONTIGUOUS` | 409 | 历史迁移的场内连续编号预检失败；Excel 导入自 2026-09-08 起不再返回此错误 |
| `SG_SHOT_START_CONFIRMATION_REQUIRED` | 422 | 镜头开工未确认资产齐备或缺少镜头锁版本 |
| `SG_ASSET_START_CONFIRMATION_REQUIRED` | 422 | 资产分项开工未人工确认条件齐备或缺少资产/分项锁版本 |
| `SG_ASSET_DESCRIPTION_LOCKED` | 409 | 任一分项已开工，资产描述不能修改或清空；排序和内部备注仍可按原权限编辑 |
| `SG_TASK_ASSIGNEE_INVALID` | 409 | 镜头或资产分项开工时当前负责人已不是有效制作人员，应重新分配 |
| `SG_SHOT_REORDER_PRODUCTION_STARTED` | 409 | 被移动区间内至少一个镜头已开始制作或已有版本/文件 |
| `SG_SHOT_DELETE_DIRECTORY_EXISTS` | 409 | 删除会让后续镜头前移，但受影响区间存在已冻结目录，禁止隐式改名 |
| `SG_SHOT_RENUMBER_EMPTY` | 409 | 目标场次没有可重编号的活动镜头 |
| `SG_SHOT_RENUMBER_LIMIT_EXCEEDED` | 409 | 单场活动镜头超过受控重编号上限 |
| `SG_SHOT_RENUMBER_HISTORY_EXISTS` | 409 | 兼容重编号动作遇到已开始任务、版本或文件 |
| `SG_SHOT_RENUMBER_DIRECTORY_NOT_READY` | 409 | 目标场次至少一个镜头目录尚未就绪 |
| `SG_SHOT_RENUMBER_TEMPORARY_NO_UNAVAILABLE` | 409 | 数据库无法分配安全的两阶段临时镜头号 |
| `SG_STORAGE_SOURCE_MISSING` | 409 | 受控目录迁移的源目录不存在或迁移状态不完整 |
| `SG_ASSET_NAME_REQUIRED` | 422 | 资产创建或导入时，名称规范化后为空或超长 |
| `SG_ASSET_NAME_CONFLICT` | 409 | 项目内同类型资产名称或目录冲突 |
| `SG_ASSET_NOT_FOUND` | 404 | 资产不存在、不属于目标项目或不可见 |
| `SG_ASSET_ITEM_NOT_FOUND` | 404 | 资产制作分项不存在、不属于目标项目或不可见 |
| `SG_ASSET_VERSIONED_METADATA_IMMUTABLE` | 409 | 资产制作分项已有版本，禁止普通修改其主数据 |
| `SG_ASSET_PRODUCTION_ITEM_INVALID` | 422 | 已填写的制作分项安全规范化后不可用 |
| `SG_ASSET_ITEM_PRODUCTION_STARTED` | 409 | 资产制作任务已经开始，禁止普通修改制作分项主数据 |
| `SG_ASSET_PRODUCTION_ITEM_CONFLICT` | 409 | 同一资产内非空制作分项名称重复 |
| `SG_ASSET_PRODUCTION_ITEM_REQUIRED` | 422 | 资产制作分项为空，禁止分配、改派、开始任务或提交版本 |
| `SG_TASK_ASSIGNEE_INVALID` | 422 | 普通创建任务时，制作人不是活动项目成员或平台账号已停用/删除 |
| `SG_TASK_ASSIGNEE_AMBIGUOUS` | 422 | 制作人字段包含多名候选，无法确定唯一主制作人 |
| `SG_TASK_ASSIGNEE_STATE_INVALID` | 409 | 已存在任务的当前负责人已被移除、停用或删除，版本提交前必须治理任务状态或改派 |
| `SG_TASK_NOT_FOUND` | 404 | 任务不存在、不属于可访问项目或不可见 |
| `SG_TASK_ACTION_DENIED` | 403 | 当前动作要求任务当前委派的活动 `creator` 本人执行，但当前用户不满足；`director`、管理员和全项目范围不构成代操作权限 |
| `SG_TASK_REASSIGN_SUBMISSION_CONFLICT` | 409 | 任务存在非 committed 版本提交（包括 failed），禁止改派 |
| `SG_TASK_SCHEDULE_INVALID` | 422 | 排期时间缺半、格式或精度错误、结束不晚于开始、原因无效，或请求尝试清空已有排期 |
| `SG_TASK_SCHEDULE_OVERLAP` | 409 | 同项目同负责人存在尚未确认的任务时间重叠，或二次提交时冲突集合发生变化 |
| `SG_TASK_SCHEDULE_READ_ONLY` | 409 | 项目、任务、负责人或目标当前不允许创建或调整排期 |
| `SG_CROSS_PROJECT_REFERENCE` | 409 | 跨项目关联 |
| `SG_RESOURCE_WRITE_CONFLICT` | 409 | 集、场次、镜头或资产写入遇到未归类的并发数据库约束冲突 |
| `SG_OPTIMISTIC_LOCK_CONFLICT` | 409 | 乐观锁冲突 |
| `SG_IDEMPOTENCY_KEY_INVALID` | 422 | 幂等键缺失、为空或超过长度限制 |
| `SG_IDEMPOTENCY_CONFLICT` | 409 | 同一幂等键绑定了不同规范化命令或选中行 |
| `SG_IMPORT_TOKEN_INVALID` | 400 | 导入 Token 不合法 |
| `SG_IMPORT_TOKEN_EXPIRED` | 410 | 导入 Token 过期 |
| `SG_IMPORT_TOKEN_CONFLICT` | 409 | Token 内容、哈希或持久化批次不一致 |
| `SG_IMPORT_TOKEN_FORBIDDEN` | 403 | 当前用户无权消费该预检 Token |
| `SG_IMPORT_HAS_ERRORS` | 422 | 选中行仍有错误 |
| `SG_IMPORT_BATCH_NOT_FOUND` | 404 | 导入批次不存在或不可见 |
| `SG_IMPORT_BATCH_STATE_CONFLICT` | 409 | 导入批次当前状态不可提交或重复消费 |
| `SG_IMPORT_FILE_HASH_MISMATCH` | 409 | Token 绑定的原文件摘要不一致 |
| `SG_IMPORT_FILE_TYPE_INVALID` | 422 | 上传文件不是允许的 `.xlsx` 类型 |
| `SG_IMPORT_FILE_NAME_INVALID` | 422 | 上传文件名为空或不符合安全限制 |
| `SG_IMPORT_FILE_EMPTY` | 422 | 上传文件为空 |
| `SG_IMPORT_FILE_TOO_LARGE` | 413 | 上传文件超过配置的大小上限 |
| `SG_IMPORT_FILE_INVALID` | 422 | 文件不是可解析的安全 XLSX 工作簿 |
| `SG_IMPORT_ARCHIVE_UNSAFE` | 422 | XLSX ZIP 条目、路径、压缩比或解压总量不安全 |
| `SG_IMPORT_WORKBOOK_TOO_COMPLEX` | 413 | OOXML 行、单元格、列、XML 元素、合并区域或总文本超过资源上限 |
| `SG_IMPORT_CELL_TEXT_TOO_LONG` | 422 | 单个 OOXML 单元格文本超过配置上限 |
| `SG_IMPORT_PREVIEW_TOO_LARGE` | 413 | Redis Token 载荷或 HTTP 预览 JSON 超过配置上限 |
| `SG_IMPORT_EXTERNAL_LINK_NOT_ALLOWED` | 422 | 工作簿包含外部链接 |
| `SG_IMPORT_WORKBOOK_EMPTY` | 422 | 工作簿没有可导入的可见业务 Sheet |
| `SG_IMPORT_SHEET_NAME_INVALID` | 422 | 镜头业务 Sheet 名不能解析为 `EPnnn` |
| `SG_IMPORT_EPISODE_DUPLICATE` | 422 | 多个 Sheet 规范化为同一集号 |
| `SG_IMPORT_TEMPLATE_INVALID` | 422 | 资产模板结构或合并区域不符合冻结规则 |
| `SG_IMPORT_TEMPLATE_VERSION_MISMATCH` | 409 | Token 或批次绑定的模板版本与当前实现不一致 |
| `SG_IMPORT_TEMPLATE_UNAVAILABLE` | 503 | 打包镜头模板缺失或 SHA-256 与冻结值不一致，拒绝返回未知内容 |
| `SG_IMPORT_HEADER_REQUIRED` | 422 | 缺少必需表头 |
| `SG_IMPORT_HEADER_INVALID` | 422 | 出现不允许的表头或表头结构 |
| `SG_IMPORT_HEADER_DUPLICATE` | 422 | 同一标准字段被多个表头重复映射 |
| `SG_IMPORT_HEADER_MISMATCH` | 422 | 镜头 A:O 固定表头顺序不匹配 |
| `SG_IMPORT_ROW_LIMIT_EXCEEDED` | 422 | 工作簿物理行或业务行超过配置上限 |
| `SG_IMPORT_SELECTED_ROW_INVALID` | 422 | 提交选择不存在、重复或不可导入的来源行 |
| `SG_IMPORT_PREVIEW_STORE_UNAVAILABLE` | 503 | Redis 预览存储当前不可用 |
| `SG_IMPORT_DATABASE_CONFLICT` | 409 | 预检后数据库状态变化导致正式提交冲突 |
| `SG_IMPORT_COMMIT_FAILED` | 500 | 正式提交事务失败且已回滚，响应只返回净化摘要 |
| `SG_ASSET_REQUIREMENT_NOT_FOUND` | 404 | 待匹配资产需求不存在或不可见 |
| `SG_ASSET_REQUIREMENT_CONFLICT` | 409 | 候选不唯一、类型不符或需求已被他人处理 |
| `SG_TASK_ALREADY_EXISTS` | 409 | 镜头或资产制作分项已经存在正式任务 |
| `SG_TASK_FILE_TYPE_INVALID` | 422 | 视频或图片任务上传了不允许的文件类型 |
| `SG_VERSION_FILE_ALREADY_BOUND` | 409 | 文件已经作为其他版本主产出物 |
| `SG_VERSION_SUBMISSION_ACTIVE` | 409 | 任务已有正在处理或待处理失败的提交 |
| `SG_VERSION_SUBMISSION_NOT_FOUND` | 404 | 版本提交不存在或不可见 |
| `SG_VERSION_SUBMISSION_FAILED` | 503 | NAS 发布失败，正式版本尚未创建 |
| `SG_VERSION_SUBMISSION_NOT_RETRYABLE` | 409 | 当前提交状态不可重试 |
| `SG_VERSION_SOURCE_FILE_UNAVAILABLE` | 503 | 平台源文件不存在或暂时不可读取 |
| `SG_VERSION_SOURCE_FILE_CHANGED` | 409 | 平台源文件的真实大小或 SHA-256 与暂存快照不一致 |
| `SG_VERSION_TARGET_PATH_CONFLICT` | 409 | 任务目录绑定不完整，或版本目标路径快照与当前稳定目录身份不一致 |
| `SG_VERSION_PUBLISH_LEASE_LOST` | 409 | 版本发布 owner + attempt 租约已经失效，迟到 Worker 不得回写 |
| `SG_NAS_TEMP_CONTENT_CONFLICT` | 409 | 当前 attempt 的唯一 NAS 临时文件名发生冲突 |
| `SG_NAS_TARGET_CONTENT_CONFLICT` | 409 | NAS 目标文件已存在但真实大小或摘要不一致，禁止覆盖 |
| `SG_VERSION_NUMBER_CONFLICT` | 409 | 并发版本号冲突 |
| `SG_VERSION_NOT_FOUND` | 404 | 正式版本不存在或不可见 |
| `SG_FINAL_VERSION_CONFLICT` | 409 | 已存在最终版本 |
| `SG_REVIEW_LIST_NOT_FOUND` | 404 | 自动单版本审核单不存在或不可见 |
| `SG_AUTO_REVIEW_LIST_INTEGRITY_CONFLICT` | 409 | 自动审核单与唯一版本关系不完整 |
| `SG_NOTE_NOT_FOUND` | 404 | 修改问题不存在或不可见（兼容错误键） |
| `SG_NOTE_MEDIA_TIME_INVALID` | 422 | 资产问题携带时间点，或视频时间点超过镜头时长（兼容错误键） |
| `SG_ISSUE_CONTENT_REQUIRED` | 422 | 修改问题的文字和画面标注同时为空 |
| `SG_REVIEW_ISSUE_DRAFT_NOT_FOUND` | 404 | 问题草稿不存在、已删除、已发布或不属于当前审核单 |
| `SG_REVIEW_DRAFTS_EXIST` | 409 | 当前审核单仍有未发布问题草稿，不能确认通过 |
| `SG_REVIEW_REFERENCE_FILE_LIMIT_EXCEEDED` | 400 | 单条问题引用超过 5 个参考文件 |
| `SG_REVIEW_REFERENCE_FILE_INVALID` | 400 | 参考文件不存在、已失效、不属于当前审核人或引用关系无效 |
| `SG_REVIEW_REFERENCE_FILE_TYPE_INVALID` | 400 | 参考文件扩展名不在业务白名单 |
| `SG_REVIEW_REFERENCE_FILE_TOO_LARGE` | 400 | 单个参考文件超过 20 MiB |
| `SG_ISSUE_RESPONSE_COVERAGE_INVALID` | 422 | 修订提交没有逐条覆盖全部 open 问题，或包含重复、已关闭、跨任务问题 |
| `SG_ISSUE_SNAPSHOT_CONFLICT` | 409 | preflight 后 open 问题集合变化，必须重新确认逐条处理说明 |
| `SG_ISSUE_VERIFICATION_COVERAGE_INVALID` | 422 | 审核动作没有逐条确认全部带入问题，或确认项重复、越界 |
| `SG_ISSUE_VERIFICATION_COMMENT_REQUIRED` | 422 | 问题确认选择 `still_present` 但未填写具体未解决原因 |
| `SG_REVIEW_OPEN_ISSUES_EXIST` | 409 | 仍有 open 修改问题，不能确认通过 |
| `SG_REVIEW_REJECT_ISSUE_REQUIRED` | 422 | 退回修改时不存在 `still_present` 历史问题或当前版本新问题 |
| `SG_INVALID_STATE_TRANSITION` | 409 | 非法状态流转 |
| `SG_FILE_ACCESS_DENIED` | 403 | 项目、任务或平台文件访问决策拒绝下载 |

前端根据 `errorKey` 选择交互文案，`msg` 用于兜底，不通过中文字符串比较业务分支。

### 19.1 预检 issue 键

预检接口成功解析工作簿时返回真实 HTTP 200。下列键位于工作簿或 `rows[].errors[]/warnings[]` 中，不是顶层 HTTP `code`；错误行不能正式提交，警告行可按规则提交。

| issueKey | severity | 载体 | 场景 |
| --- | --- | --- | --- |
| `SG_ASSET_NAME_REQUIRED` | error | 行 | 资产名称缺失 |
| `SG_ASSET_TYPE_INVALID` | error | 行 | 资产类型不是允许的三种类型 |
| `SG_IMPORT_DURATION_INVALID` | error | 行 | 镜头时长不能精确解析 |
| `SG_IMPORT_FIELD_TOO_LONG` | error | 行 | 单元格规范化后超过字段上限 |
| `SG_IMPORT_FORMULA_NOT_ALLOWED` | error | 行 | 可写业务列包含公式 |
| `SG_IMPORT_REQUIRED_FIELD_MISSING` | error | 行 | 镜头必填字段缺失 |
| `SG_IMPORT_SCENE_INVALID` | error | 行 | 场次文本不能规范化 |
| `SG_IMPORT_SHOT_NO_INVALID` | error | 行 | 镜头号不能规范化 |
| `SG_TASK_ASSIGNEE_INVALID` | error | 行 | 制作人不能唯一匹配为有效活动成员 |
| `SG_ASSET_PRODUCTION_ITEM_MISSING` | warning | 行 | 资产制作分项缺失，允许后续补充 |
| `SG_IMPORT_HIDDEN_SHEETS_IGNORED` | warning | 工作簿 | 隐藏辅助 Sheet 已忽略 |
| `SG_IMPORT_READONLY_COLUMNS_IGNORED` | warning | 工作簿 | 状态等只读列已忽略，不参与写入 |

## 20. 第一批验收用例

目录 Worker 与版本发布 Worker 本批均提供了 DAO、路径适配器、租约/心跳/重试服务、内部 Scheduler 任务和针对性测试入口；目录链另有管理 API。当前后端 Ruff check 通过，Ruff format `--check` 报告 161 files already formatted；完整 `tests/module_shot_grid` 为 499 passed、2 skipped，两个跳过项均因当前 Windows 环境不允许创建目录符号链接，preflight 相关 3 个定向测试文件为 43 passed。项目选项/成员候选、镜头/资产制作人选项和镜头模板路由已由 OpenAPI/路由测试确认。独立业务前端 lint、32 文件/148 单测和生产构建通过，构建处理 1796 个模块，仅保留既有 `@vueuse/core` PURE annotation 两条警告；测试覆盖任务工作台/详情、三步版本提交、current 恢复、轮询停止与重试、历史/详情/下载、权限双门禁、内存幂等重放、迟到结果/ABA 隔离和 Blob 错误保真。生产前端形态下，项目管理和任务工作台/版本上传子集已有隔离 PostgreSQL、Redis DB 15、真实 FastAPI/平台账号和 Chrome 旅程；2026-08-11 的镜头/资产旅程基于已废止的 v1 导入预分配规则，不能验收 v2“模板无制作人、导入后未分配且不建任务”的契约。任务/版本子集的 `published → committed` 使用显式 `allow_local_root=True` 的本地 TEMP 适配器，只证明两阶段发布算法与业务编排；自动化本地文件系统和逻辑目录夹具都不能证明真实 Windows/NAS 服务账号、UNC/SMB 或共享 ACL。静态门禁和当前子集证据不能替代两类 v2 模板/导入、首次委派唯一性、六阶段生产履历、完整系统 E2E、真实 UNC 版本发布、资产缩略图或真实 NAS 门禁。

### 20.0 已完成的项目管理子集旅程

验证环境使用当前 PostgreSQL 初始化基线创建的隔离数据库，Alembic head 为 `20260811_06`；Redis 使用隔离 DB 15；浏览器通过生产 Nginx 和真实平台管理员账号访问真实 FastAPI 后端。已走通：

```text
登录与六项导航
→ 健康根目录选项、路径预览
→ POST 创建项目，HTTP 202
→ 项目详情、真实概览与详情深链刷新
→ PUT 编辑项目，HTTP 200
→ 项目成员候选
→ POST 添加、PUT 修改、DELETE 软移除成员，均 HTTP 200
→ 存储操作详情
→ POST 归档，HTTP 200，并在归档列表回查
→ POST 退出，HTTP 200
→ 退出后访问详情深链，返回带 redirect 的登录页
```

数据库终态确认项目为 `archived`、`lockVersion=2`，管理员成员仍为 `active`，测试制作人员已软移除且最后缩写为 `NG2`；项目存储为 `initializing`，`initialize_project` 操作为 `pending`；项目与成员写入留下 6 条同事务审计。退出后 Redis 中 `access_token:*` 为 0。

测试根 `\\127.0.0.1\shot-grid-e2e` 只是隔离数据库中的逻辑 `healthy` 夹具，目录 Worker 明确关闭。该旅程没有连接真实 SMB 共享、没有以正式 Windows/NAS 服务账号执行目录创建，也没有验证 NAS/AD/共享 ACL、写探针、失败重试或 Leader 接管。因此它只能称为“项目管理子集浏览器旅程”，不能称为完整系统 E2E、真实 NAS E2E 或生产就绪。

### 20.0.1 历史 v1 镜头导入旅程（已被 v2 契约失效）

验证环境使用隔离 PostgreSQL、Redis DB 15、真实 FastAPI/平台账号、生产 Nginx 和 Chrome，并运行最终 `operationGeneration` 版本。已走通：

```text
下载旧 `shot-v1` 模板 11883 bytes，SHA-256 命中 F6370BBB...D96EE0
→ preview UI 为 24/24、warningRows=0、errorRows=0、2 集/8 场/24 镜头
→ EP001、EP002 各 12 行，选中全部 24 行
→ commit HTTP 200，首次结果 idempotentReplay=false
→ 按已经废弃的导入预分配规则创建 2 集、8 场、24 镜头、24 任务、24 待匹配需求和 26 条目录操作
→ 表格、卡片、故事板各显示 24 条；EP002 筛选显示 12 条
→ 场次筛选包含 000/001/002/003
→ 详情深链及刷新显示 EP002/000/S001 与“晓亮/XL”任务
→ 浏览器控制台 0 error/0 warning
→ 退出后访问详情深链，返回带 redirect 的登录页
```

commit 结果中的复用集/场均为 0、资产关系为 0。数据库终态确认 2 集、8 场、24 镜头、24 任务（三名制作人各 8）、24 待匹配需求、0 镜头资产关系、1 个 `committed` 导入批次、镜头时长合计 79000 ms；2 条集目录操作和 24 条镜头目录操作均为 `pending`。同事务审计恰 1 条且 `status=0`，`method` 字符串长度 79，未超过字段上限。Redis 预检键在提交后为 0。

该旅程只能证明旧 v1 实现曾经按当时契约运行；其中“模板含制作人、导入创建 24 个任务”的行为已被 v2 明确禁止，不能作为当前验收证据。当前必须重新验证 `shot-v3` 下载与摘要、15 列预检、24 个镜头未分配、任务创建数为 0，以及随后独立委派创建唯一任务。原旅程没有验证真实 UNC/NAS、Windows 服务账号、共享 ACL、写探针或故障恢复，也不是完整系统 E2E。

### 20.0.2 历史 v1 资产导入旅程（已被 v2 契约失效）

验证环境使用隔离 PostgreSQL、Redis DB 15、真实 FastAPI/平台账号、最终生产构建、生产 Nginx 和 Chrome；项目为逻辑 `storageStatus=ready` 夹具，目录 Worker 保持关闭。实际走通：

```text
登录并进入资产一级页
→ 上传旧 v1 资产样表
→ preview UI 为 total=20、valid=19、warningRows=3、errorRows=1
→ 按已经废弃的制作人预分配规则选中 19 行并提交
→ 创建 11 个活动资产、19 个制作分项、19 个任务和 1 个自动匹配
→ 表格、卡片、类型看板同源；Environment 筛选为 2，蒋浩筛选为 8
→ 创建临时 assetId=12/assetItemId=20，编辑父资产与分项，依次归档分项和父资产
→ taskId=3 从 userId=880103、lockVersion=0 改派到 userId=880102、lockVersion=1
→ 详情深链 /projects/880001/assets/2 与 reload 成功
→ 浏览器控制台 0 error/0 warning
→ 退出后访问详情深链，重定向到 /login?redirect=/projects/880001/assets/2
```

数据库终态为 11 个活动资产、19 个活动制作分项和 19 个任务；类型分布 Character 5、Environment 2、Prop 4。临时资产和分项最终均为 `archived/lockVersion=2`，临时分项 `taskCount=0`，因此活动数量保持 11/19/19。任务最终分布为蒋浩 8、嘉璋 3、占峰 8。自动匹配 1 条来自显式隔离资产需求夹具，不是镜头样表自然生成的需求。

`sys_oper_log` 共 7 条且全部成功，分别覆盖导入、资产创建/编辑、制作分项编辑/归档、父资产归档和任务改派。12 条 `ensure_asset_directory` Outbox 全部为 `pending`，符合 Worker 关闭预期。localStorage 为空，sessionStorage 仅有前端传输配置和 repeat-submit 元数据，不含认证、导入 Token 或幂等密钥；退出后 Redis `access_token:*` 为 0。

本旅程只能证明旧 v1 实现曾经按当时契约运行；其中“模板含制作人、复合制作人导致错误、导入创建 19 个任务”的行为已被 v2 明确禁止，不能作为当前验收证据。当前必须重新验证 `asset-v2` 下载与摘要、6 列预检、全部制作分项未分配、任务创建数为 0，以及随后独立委派创建唯一任务。原旅程只验证真实缩略图空态，逻辑 ready、Worker 关闭和 12 条 pending Outbox 也不证明真实 UNC/NAS I/O。

验收后已关闭 Playwright，停止后端 PID 29056/32996，删除唯一临时 Nginx 容器；复用的 `nginx:1.27-alpine` 镜像未由本批构建且保留。18081/19099 端口空闲，隔离 PostgreSQL 库存在数/连接数为 0/0，Redis DB 15 `DBSIZE=0` 且 owner 键为 0，54 项 TEMP 精确删除，backend `.venv` 不存在。原 9099 PID 4820 仍监听，基础 PostgreSQL/Redis 均为 healthy，无 E2E Git 残留。

### 20.0.3 已完成的任务工作台与版本上传子集旅程

验证环境使用 fresh PostgreSQL（Alembic head `20260811_06`、22 张 Shot Grid 表）、隔离 Redis DB 15、真实 FastAPI/平台账号登录、生产前端代理和 Chrome。版本物理发布显式使用 `allow_local_root=True` 的本地 TEMP 适配器；为版本目标补齐的目录只属于隔离夹具和逻辑路径预览，不是 NAS 目录创建证据。

实际走通：

```text
真实平台登录
→ /workbench 返回 21 条本人任务，分页 20 + 1，keyword 服务端过滤为 1 条
→ taskId=900001 开始任务 HTTP 200，lockVersion 0 → 1
→ 选择 logo.png（5663 bytes）
→ preflight HTTP 200
→ /common/files/upload 私有上传 HTTP 200
→ create HTTP 202，网络顺序确认无提前上传/创建
→ pending 状态刷新页面，current HTTP 200 恢复同一提交
→ 本地 TEMP 适配器两阶段发布 published → committed，attempt=1
→ 形成 V001/pending_review，任务 lockVersion=2、auto_single 审核单 1、正式文件引用 1
→ 版本详情与受保护下载 HTTP 200，下载 5663 bytes 且 SHA-256 与上传源一致
→ 控制台 0 error/0 warning；localStorage/sessionStorage 无认证 Token/fileId/幂等键/修改说明/AI 参数
→ 登录期间认证 Token 只存在 Admin-Token Cookie，logout HTTP 200 后 Cookie 清除，任务与版本深链均受登录守卫保护
```

隔离数据库、Redis DB 15、本地 TEMP 适配器目录及本批临时运行资源均已按清单精确清理。该结果可命名为“任务工作台与版本上传隔离子集 E2E PASS”，但本地 `allow_local_root` 只验证路径适配、文件摘要和两阶段发布算法，不是真实 Windows/NAS 服务账号、UNC/SMB 或共享 ACL 验收。审核前端、`manual_batch`、codec/媒体轨/可解码性/转码、媒体派生和完整系统 E2E 仍未验证。

### 20.1 正向闭环

```text
真实 RuoYi 登录
→ GET /getInfo
→ GET /shot-grid/navigation，只返回六项业务导航
→ 选择受控 NAS 根目录并预览项目路径
→ 创建项目，项目、总监成员、存储绑定和初始化 Outbox 同时入库
→ Worker 真实创建项目目录，项目存储变为 ready
→ 添加制作人员
→ 预检查并提交镜头 Excel，按去重键创建集、场次、镜头和资产待匹配需求
→ 预检查并提交资产 Excel，创建三类资产并自动解析唯一待匹配需求
→ 人工处理剩余冲突，镜头 001 关联场景和角色资产，NAS 目录为 EP01\S001
→ 分配杨景锋，创建唯一视频任务
→ 项目管理人线下确认资产齐备，在镜头管理确认开工
→ 等待目录就绪进入制作中，制作人员在线下完成视频
→ 上传 MP4，创建版本提交暂存，发布到 NAS
→ 发布成功后自动生成 V001、规范业务文件名和单版本审核单
→ 项目管理人退回并提交审核意见
→ 制作人员上传修改视频，自动生成 V002 和新审核单
→ 项目管理人确认通过，V002 成为最终版本且任务完成
→ 刷新后数据、文件、版本、审核意见和权限保持正确
```

### 20.2 必须覆盖的负向用例

- 未登录不能访问任何 `/shot-grid` 业务接口。
- 没有平台权限时返回无接口权限。
- 有平台权限但不是项目成员时不能读取项目资源。
- 制作人员不能管理项目成员。
- 不能创建没有项目管理人的项目。
- 不能移除最后一名项目管理人。
- 项目创建和成员新增/恢复、改角、移除的前端网络记录中不能出现任何 `/system/*` 请求，写请求只提交 `projectRole` 而不提交平台角色 ID、角色键或菜单 ID。
- 两条 role-options API 只在固定角色唯一、启用、未删除、至少含有效 `shotgrid:navigation:list` 且不含超级权限、跨项目范围、非 Shot Grid 权限或存储根写权限时返回完整两项；任一异常以对应稳定 503 失败关闭。
- 平台已有但无 `sg_managed_user_role` 来源标记的角色关系不得被 Shot Grid 撤回；同一角色仍被其他活动项目成员关系依赖时也不得撤回。
- 成员从 `creator` 改为 `director` 时，在同一事务内更新成员后先补齐 `shotgrid_admin`，再仅在满足来源和零依赖条件时撤回 `shotgrid_creator`；任一步失败，项目成员、平台角色、来源标记和审计全部回滚。
- 项目归档不触发受管平台角色同步；归档项目中的活动成员继续计入历史只读依赖。
- 成功写入后平台权限缓存命名空间被清理，但目标用户已打开的 SPA 不会自动更新；刷新或重新登录后才能以新 `/getInfo` 和 `/shot-grid/navigation` 结果验收导航与按钮。
- 项目编码大小写变体不能重复。
- 禁用、不可达或不可写的 NAS 根目录不能创建可用项目。
- 项目目录初始化失败时项目不能进入正常业务页面，重试不得重复创建项目或目录。
- 路径片段包含越界、Windows 保留名或非法字符时必须被拒绝。
- 路径链中存在符号链接或 Windows reparse point 时必须被拒绝，即使最终解析结果仍在根目录内。
- 项目初始化最终失败才允许把项目存储改为 `failed`；集、镜头或资产目录失败不能把已就绪的项目根存储降级为失败。
- 人工重试必须保留原失败操作并新建 `reconcile_directory`；同一幂等命令重放不能创建第二条操作，同键不同原因或 `lockVersion` 必须返回冲突。
- Worker 默认关闭，非 PostgreSQL、非 Leader 或开关未启用时不得消费目录操作；Leader 失锁后不能继续领取新操作。
- 同一项目内集号不能重复。
- 同一集内场次号不能重复。
- 同一场次内镜头号不能重复；不同场次可以分别从 `0001` 开始。
- 单场拖拽成功后必须自动保证“第 N 镜 = {N:04d}”；被移动区间任一镜头已开始制作或已有版本/文件时整体拒绝。无目录镜头在事务内直接改号；历史冻结目录只在 NAS 迁移成功后原子切换数据库编号。
- 单条或批量删除成功后必须自动保证剩余镜头仍为 `0001..NNNN`；从最早删除位置到场尾任一镜头已开始制作、已有版本/文件或冻结目录时整体拒绝，数据库和目录都不得出现半完成状态。
- 不能将其他项目的场次或资产关联到当前镜头。
- 相同 `lockVersion` 并发修改时只有一个成功。
- 同一镜头或资产制作分项不能创建第二个正式任务。
- 资产制作分项允许缺失名称并以未分配草稿导入，预检查产生警告；名称缺失时可后续编辑，但不能分配、改派、开始任务或提交图片版本。
- 镜头与资产分项均支持一次分配多名同权制作人。
- 镜头及资产分项开工必须拒绝制作人、缺少管理范围/权限、未人工确认、双/三版本过期、失效负责人或不合法状态请求；同分项并发只能成功一次，不同分项共用一个目录操作，未开工分项不能被 Worker 带动。版本 preflight/create 和失败提交重试必须拒绝非当前受派活动制作人，管理员不得代操作。
- 视频任务不能提交图片，图片任务不能提交视频。
- 同一任务存在活动或失败待处理提交时不能创建第二个提交。
- NAS 发布失败时不能生成正式版本、审核单或把任务改为待审核。
- NAS 目标文件摘要冲突时不能覆盖原文件。
- 正式版本事务失败时不能留下半成品版本或审核单，并必须复用原保留版本号重试。
- 新业务文件名必须使用保存的项目缩写、实际提交人的平台用户昵称、服务端版本号和候选号，不追加时间戳；资产文件名还必须使用制作分项中保存的名称。重试复用已冻结文件名及路径，NAS 禁止覆盖规则保持不变。
- 资产主产出物文件名各段顺序必须为“项目、`Asset`、类型、资产名称、制作分项、制作人、版本、候选号”，示例必须生成 `WGZR_Asset_Environment_动力舱室内_动力舱恐怖气氛主视角_YJF_V001_01.jpg`。
- 导入预览不能随机生成缺失镜头号。
- 导入预览后数据库被其他用户修改时，提交必须重新检查冲突。
- 镜头导入引用尚不存在的资产时只能生成待匹配需求，不能生成正式资产或资产任务。
- 资产导入只能自动匹配项目内同类型、同规范化名称的唯一候选，冲突必须进入人工处理。
- 导入批次任一选中行失败时，不能留下半成功集、场次、镜头、资产、任务、关系或目录操作。
- 隐藏 Sheet、伪造超大行列坐标、超量合并区域、共享字符串重复引用和超大预览 JSON 必须在 `openpyxl` 建立对象、Redis 写入或数据库提交之前被对应资源门禁拒绝。
- 重复幂等键不能重复创建项目、导入镜头、导入资产、待匹配需求或镜头资产关系。
- 原资产工作簿重新保存、移动行或更改 Sheet 后再次导入时，未命名制作分项不能被静默复制；该用例在稳定 `rowUid` 或人工去重治理落地前标记为未关闭门禁。

## 21. 评审后仍需关闭的部署与产品参数

完成本文评审后，按顺序继续：

1. 确认是否在 `ASSET`、`VIDEO` 之外增加 `DOC`、`AUDIO`、`DELIVERY`、`EXCHANGE`，并冻结各目录写入规则。
2. 冻结最大图片/视频大小、视频编码、分辨率、时长和超时参数。
3. 选择缩略图和视频代理 Worker 工具链；平台不承担正式图片或视频制作。
4. 确认公司是否存在统一 UNC 桌面协议处理器；未确认前只提供查看和复制路径。
5. 冻结 NAS/AD/Windows 共享 ACL 部署方案，明确网页权限之外的直接 SMB 访问边界。
6. 决定已完成任务是否需要“重新打开”；MVP 当前禁止，未来动作必须有原因和审计。
7. 两类样表、模板版本、默认最大行数、文件大小、预览 TTL 和资产名称规范化已冻结；当前服务只下载 `shot-v3.xlsx` 与 `asset-v2.xlsx`，冻结 SHA-256 分别为 `23FF46F60BD4E52A7C3B9350F89882BB18963C92823AC40AFE601AC1553204F8`、`B551AC1D1D5EDC20A025B0ED90157412E1365006108816F08CB2C59AE4301696`，两类模板均不含制作人。旧镜头 v1/v2、资产 v1 文件只保留为历史资源。上传原文件仅临时解析、不长期留存，确需留存时必须另走受保护文件引用。
8. 决定资产模板是否增加跨重新保存仍保留的稳定 `sourceRowId/rowUid`；未引入前需冻结人工去重治理流程。
9. 基础表、`20260810_01 → 20260814_10` 迁移链、种子、项目/成员/集/场次/镜头/资产/制作分项普通管理、两类导入、资产需求、独立任务、版本发布、跨版本修改问题闭环、人工批量审核，以及默认关闭的 NAS 目录和媒体派生 Worker 已转化为代码；独立业务前端也已实现制作人逐条处理说明、审核人逐条确认、审核缩略图、网页代理优先和原媒体降级。导入后未分配、首次委派创建唯一任务和六阶段生产履历已进入本轮重构，但既有 v1 浏览器旅程不能作为这些新规则的验收证据；真实 FFmpeg 视频派生、Range 真分段、审核/文件浏览器旅程、UNC/NAS 部署验收和完整系统 E2E 继续按本契约分批验收。

上述 1—8 是评审、部署或数据治理参数，不得由页面开发临时猜测。第 9 项只说明当前第一批实现边界，未落地的契约章节仍是设计，不是已实现能力。


### 2026-09-08 镜头文本扩容迁移

- 版本：`20260831_26 → 20260908_27`，仅 PostgreSQL；新库 SQL 已同步 head。
- 范围：`sg_shot.shot_size/camera_position/camera_movement/focal_length` 扩为 `VARCHAR(500)`，`remark` 扩为 `VARCHAR(2000)`。不回填或改写现有文本，不影响资产及平台表。
- 已有库：先备份，在后端目录执行 `.\.venv\Scripts\ruoyi.exe db upgrade --env dev --revision 20260908_27 --yes`。扩容使用同一事务；表锁获取失败时回滚后重试。
- 恢复：降级先取得排他表锁并检查所有记录。只有全部符合旧上限才能收缩；发现长文本则报 `SG_SHOT_TEXT_DOWNGRADE_BLOCKED`，须保留备份并经业务确认处理长文本后重试，不自动截断。


### 镜头分配与开工前置条件（2026-11-02）

镜头导入、新建和编辑允许制作信息留空；单条、批量分配及未开工改派不要求制作内容非空，允许先分配制作人和排期。镜头制作内容为可选字段，空值、空字符串或纯空白均不阻止确认开工；镜头列表、详情和任务的 `task.start` 不再受内容完整性限制，开工接口不再校验内容必填。保留权限、管理范围、任务状态、成员有效性、排期、NAS 就绪和乐观锁门禁。景别、机位、镜头运动、焦段、时长等不新增必填限制；资产制作分项规则不变。


### 镜头 Excel 缩略图忽略边界（2026-09-08）

镜头导入忽略内嵌缩略图及绘图，不解码图片、不生成业务附件；单元格、样式和合并结构继续按原有解析契约处理。原始文件先通过 ZIP/OOXML 安全检查并计算 SHA-256，解析时仅在内存副本中移除媒体和绘图关系、用空绘图替换绘图内容，不改动上传原文件或摘要。

镜头路径显式开启图片独立计数：`xl/media/` 直属的 png/jpg/jpeg/gif/bmp/tif/tiff/webp/emf/wmf/svg 文件不占用 `max_archive_entries`（默认 256）额度，图片数量上限复用 `max_rows_per_workbook`（默认 10,000）。非图片条目仍按原上限检查；所有原始条目仍受文件大小、总解压大小、压缩比、路径、重复条目、加密和 OOXML 复杂度门禁约束。此扩展不改变资产导入安全门禁。


### 镜头分页与显式排序模式（2026-09-09）

镜头列表默认保留分页，选择具体集和场次不再自动加载整场。具备编辑权限、选定集和场次且无附加筛选时，可主动进入“排序模式”，按原有 2000 镜上限加载整场；只有加载完整后才隐藏分页。镜头号连续性、冻结状态和服务端重排校验保持有效。退出排序、提交筛选、重置、切换项目或视图时恢复普通分页并回到第一页；整场加载失败保留错误提示和退出入口。


本期范围调整（2026-09-09）：暂不开放手动拖拽排序，隐藏排序模式入口及全部排序引导提示；保留实现供后续启用，当前统一使用普通分页。
# 审核期间追加候选契约（2026-09-23）

这是对既有一次提交创建一个轮次的兼容扩展。版本提交 preflight/create 请求增加可选 `targetVersionNo`（正整数）；省略表示新轮次，提供表示追加到该任务当前待审核轮次。正式写入时在项目和任务锁内再次验证状态及目标轮次，禁止退回后把过期追加请求解释成新轮次。`version.add` 可在 `pending_review` 向当前制作人开放；原权限码、响应 envelope、受保护文件上传和幂等机制保持不变。

`sg_version_submission.submission_mode` 为 `new_round/append`，默认 `new_round` 兼容历史数据。原任务与预留版本号唯一约束改为仅新轮次的部分唯一索引；追加批次有独立幂等键、发布状态和审计，关联相同任务及版本号。候选编号从已存在最大编号继续，每批排序仍从 0 开始，正式候选排序按轮次编号连续。状态查询在追加完成后返回原版本与原自动审核单。

正式追加事务合并完整文件引用、创建新增候选媒体派生任务并递增版本锁，不修改原轮次说明、问题处理说明、已选候选及原有媒体主文件。追加不重复创建版本或审核单。审核结论在同一锁内检查未完成提交，返回 `SG_VERSION_SUBMISSION_ACTIVE`；追加完成后旧审核锁版本失效，需刷新后确认。新增 PostgreSQL 迁移与初始化 SQL 同步；已有追加记录时禁止降级以免丢失业务记录。
# 逐文件 AI 生成提示词（2026-09-23）

兼容扩展：上传预检和正式提交的每个 `candidates[]` 增加可选 `generationPrompt`，最长 10,000 个字符，可包含换行和制表符；统一 CRLF/CR 为 LF、去除首尾空白，空值保存为 null，拒绝其他控制字符。提示词由 `sg_version_submission_file.generation_prompt`（TEXT）在正式发布事务复制到 `sg_version_candidate.generation_prompt`（TEXT），提交状态、版本详情和审核上下文按候选返回，幂等比较包含该字段。仅作为生成来源文本存储和纯文本展示，不执行提示词或调用 AI。历史 `candidateNote` 保持原义且不自动迁移成提示词。PostgreSQL 迁移 `20260923_29` 增加两列；存在提示词数据时拒绝降级，避免丢失来源信息。


### 已上传文件后补提示词（2026-09-23）

补充前述提示词契约：`PUT /shot-grid/versions/{versionId}/candidates/{candidateId}/generation-prompt` 接收必传的 `generationPrompt` 和 `previousGenerationPrompt`（均可 null），复用 10,000 字多行校验。接口复用 `shotgrid:version:add`，服务端在项目→任务→版本→候选锁内复核活动成员为当前受派制作人，管理员和审核人不得代填；归档项目禁止保存。待审核、退回及通过后的文件均可补录或编辑，原值不一致返回 `SG_PROMPT_CONFLICT`，避免覆盖并发修改。只更新正式候选提示词，不修改原提交快照、文件、轮次、审核状态或版本锁号；同事务审计操作者、候选、前后摘要及长度，不记录完整提示词。版本详情返回 `canEditGenerationPrompt` 供按钮显隐，前端通过 Element Plus Form 校验并显式保存，失败保留输入；切换候选隔离迟到响应。本段取代此前不支持提交后编辑提示词的说明。


## 统一 WebSocket 实时失效通知（2026-09-23）

- 新增 `module_realtime`，沿用 FastAPI/APIRouterPro 自动注册和平台 Redis；不新增数据库表、权限菜单或第三方依赖。该通道是可扩展的统一订阅入口，首批仅注册 `shot-grid.version` 资源主题，后续主题必须新增对应的服务端授权检查。
- `POST /realtime/ticket` 走现有登录与 Axios/传输加密链，返回 30 秒有效的一次性票据；每用户每分钟最多 30 次申请。`/realtime/ws` 在首帧接收 `{type:"auth",ticket}`，票据由 Redis 原子消费并绑定 Origin；禁止把 JWT 或票据放在 URL。WS Origin 同时受 APP_CORS_ALLOWED_ORIGINS 限制。HTTP 内网例外不扩大到其他环境。
- 客户端发送 `subscribe/unsubscribe`（topic + resourceId）和 `ping`；服务端回复 `ready/subscribed/pong/event`。每连接最多 20 个订阅，消息不超过 4096 字符，每 20 秒窗口最多 100 条，65 秒无心跳断开。每次订阅、事件发送和每 20 秒重新校验登录会话、活动账号、`shotgrid:version:query` 与版本所属项目范围；Redis/鉴权故障关闭连接，不降级放行。
- 初次正式提交、同轮追加及后补提示词在数据库提交成功后发布 `version.changed`，reason 为 `version.created/candidates.appended/prompt.updated`。Redis Pub/Sub 将事件传递给不同 Worker；事件只含事件 ID、主题、资源 ID、类型和原因，不含文件、路径、提示词或审核意见。
- Pub/Sub 是失效提示，不是可重放业务事件账本；发布超时或故障不反转已提交业务。订阅确认、重连、页面恢复可见均回源校验，前台每 30 秒额外补查；无需为通知新增迁移。若将来需要逐条必达的任务事件，必须另增事务 Outbox，不得把本通道声称为可靠消息队列。
- 前端 `useRealtimeStore` 为应用共用单连接，`useVersionRealtime` 管理页面订阅、合并刷新和销毁。登出清理连接和订阅，断线按上限 30 秒的退避重连。审核详情增量更新候选并提示新增数量，不调用清空草稿的整页加载；保留当前预览、问题、附件和确认意见。发现他人更换最佳候选或审核状态改变时保留输入并阻止误提交，提示人工核对。
- Vite `/dev-api` 启用 WS 代理；Shot Grid Nginx 明确转发 `/prod-api/realtime/ws` 的 Upgrade/Connection，关闭缓冲并设 90 秒超时。当前只在审核详情订阅版本，其他页面及业务事件尚未接入，不能描述成全站推送已完成。


### 逐文件审核与最终交付（2026-09-23）

审核期间不要求选择最佳候选。每条问题草稿、画面批注及退回后补充问题通过 candidateId 绑定当前版本的具体文件，服务端在项目、任务、版本锁内校验候选归属；编辑不得改绑，删除不受最终候选选择影响。退回一次发布本轮全部文件的问题，制作人按来源文件查看。通过时才必选最终交付文件，同一审核事务设置 selectedCandidateId 和主文件并进入现有 FINAL Outbox；未清理的新问题或未解决历史问题仍禁止通过。退回和暂缓属于轮次级动作，不要求最终候选；对应动作及历史问题确认的候选字段允许 null，表示轮次级确认。PostgreSQL 迁移 20260923_30 保留原有候选外键和全部历史数据，有轮次级记录时拒绝降级。本段替代此前先选最佳才能批注的规则。


### 审核意见简化（2026-09-23）

审核问题表单统一为一个“修改意见”多行输入，最长 10,000 字，与既有 content 接口上限一致；取消问题描述和修改目标两个独立输入。新内容直接保存到 content，不添加结构化前缀。编辑历史草稿时完整载入原 content（包括旧问题与修改目标），不丢失或自动改写历史文字。候选绑定、画面批注、参考附件和“文字或画面标注至少一项”的校验保持有效。


### 制作人逐文件修改工作区（2026-09-23）

版本历史以文件为入口展示修改意见：按 originVersionId + originCandidateId 归组，显示各文件待处理计数，左侧只显示当前所选版本文件，默认选中本轮首个有待处理意见的文件，否则选中本轮首个文件。中间播放选中文件，右侧待处理/历史页签只展示该文件对应意见。上一轮意见独立分区并显示待审核数量，通过抽屉回源加载原版本文件和标注，关闭后保留当前版本与文件选择；不得将旧文件混入本轮导航，也不得推断新旧候选的一一对应关系。跨版本遗留问题仍保留原始来源及当前待处理归属。顶部明确本轮提交文件数与版本状态，待审核时不得以零待处理数代替审核状态。版本元数据与完整文件列表折叠保留，复用现有鉴权版本详情、任务问题及媒体接口；加载失败不可视为无问题，任务切换和异步来源文件加载必须隔离迟到响应。


### 制作人版本与审核入口（2026-09-23）

工作台最近提交按版本展示提交时间、状态与对应审核入口；入口复用版本详情返回的 autoReviewList.reviewListId，不以 versionId 推断审核单编号。独立版本详情在播放器前展示本版审核摘要，审核动作复用版本审核历史，意见数仅统计 originVersionId 属于本版的正式任务问题；无意见查询权限时不请求、不展示零条，失败明确提示并允许重试。查看审核详情使用现有审核路由，审核页提供对应版本入口，权限与数据范围保持不变。


### 镜头详情关联抽屉（2026-09-23）

镜头列表的详情抽屉使用 85% 宽度并取消桌面固定最大宽度，窄屏沿用响应式规则。抽屉内生产履历的任务、版本与审核单入口在第二层 Element Plus Drawer 中复用现有详情页，使用显式实体 ID，不更改镜头列表路由；关闭保留外层镜头详情和滚动上下文，内部关联跳转复用第二层并可返回上一层详情。独立详情页继续保留原路由行为。抽屉执行已有查询权限门禁，数据仍由原鉴权 API 加载；关闭销毁详情实例并中止未完成请求，审核侧栏在抽屉内不使用窗口级 Affix。


### 我的完整提交记录（2026-09-23）

工作台“最近提交”改为“我的提交”，使用 Element Plus 表格、表单和服务端分页（默认每页 10 条，可选 20/50），按提交时间与版本 ID 倒序展示本人实际提交的全部可访问版本。按项目名称/编号、任务名称、审核状态和提交日期筛选，查询和重置回到第一页；表格显示项目、任务与提交说明、版本、候选文件数、提交时间、版本审核状态及版本/审核入口。

兼容沿用 `GET /shot-grid/versions/mine/recent` 地址和 `shotgrid:version:list`，其 recent 名称不代表时间或条数上限。查询扩展 `projectKeyword`（最多 200 字）、`taskKeyword`（最多 240 字）、`submittedFrom/submittedTo`（YYYY-MM-DD，包含两端日期，倒置返回参数错误），保留 `versionStatus/pageNum/pageSize`。列表模型兼容增加可空的 `projectName/projectCode/taskName/autoReviewListId`，本人提交接口实际通过任务、项目和自动审核单关联填充，避免前端逐行补查版本详情。审核入口必须使用返回的真实审核单 ID。

数据范围继续强制 `submitted_by = 当前用户`、活动项目成员关系、项目与任务未删除，不以当前任务受派人过滤；转交后本人历史提交仍可见，项目归档后在成员访问权限仍有效时保留历史查询，撤销成员权限后不可见。所有筛选在数据库计数与分页前完成，无数据库表变更或迁移。前端加载失败明确提示并支持重试，卸载/新请求中止旧请求，筛选草稿不污染当前已应用分页条件。


### 2026-09-23 退回修改交接与履历展示

- 普通待开工改派规则不变；已退回任务新增 `task.transfer`。仅具有 `shotgrid:task:assign` 且具备项目总监或全部数据范围的管理人员可转交，适用于镜头和资产制作分项。
- `POST /shot-grid/versions/{versionId}/transfer-revision` 接收 `{assigneeUserId, reason, handoffNote?, lockVersion, taskLockVersion}`；必须是最新 rejected 版本且任务 revision，无未完成或失败待重试提交。项目、目标和接手 creator 均须活动有效。沿用项目→任务→版本锁，锁内复核权限、状态与 CAS。
- 审核 reject 支持可选 `revisionTransfer: {assigneeUserId, reason, handoffNote?}`，与发布问题和审核结论处于同一事务；其他审核动作禁止该字段，默认不转交。保留原审核幂等语义。
- 仅更新当前任务负责人、审计字段和任务版本，任务保持 revision，不新建任务、不提前创建 V002，不重置目录、排期和历史版本提交人。新负责人逐条说明原问题处理结果后提交下一版，原负责人保留自己的提交记录。
- PostgreSQL 迁移 `20260923_31` 为 sg_task 增加只追加 JSONB `revision_transfers`（人员和时间快照、来源版本、原因、交接说明），作为业务历史随任务保留。已有转交记录时禁止降级丢失历史；该功能不承诺 MySQL。
- 制作履历返回 `task_transferred` 独立事件和版本 `files` 完整审核文件摘要。版本卡片去重展示版本、提交人、说明及查看作品/查看审核入口，文件列表折叠显示；处理说明数量不代表问题已解决。
- 审核页显示本版提交人、实际审核动作记录和当前查看文件；没有动作时显示等待审核，不把浏览者当作已审核人。当前负责人不同于提交人时单独显示。
- 任务详情额外返回 `latestHandoff` 类型化交接摘要，在制作要求上方展示最近交接的人员、时间、原因和交接说明；列表接口不携带交接历史。


### 2026-09-23 审核问题来源文件展示

问题详情兼容增加可空字段 `originCandidateNumber`，由问题绑定的 `originCandidateId` 联查来源版本下的候选编号，格式如 `V001_02`；不使用当前候选或数组顺序推断。复核卡片优先显示来源文件编号，缺失时明确提示来源文件待确认；历史对比标题显示实际加载的候选编号。沿用现有问题读取权限、数据范围和响应协议，无数据库结构变更。

### 2026-09-24 制作履历任务信息补充

履历 lanes[].task 兼容增加可空 expectedStartTime/expectedEndTime 与 baselineStartTime/baselineEndTime，分别读取现有 sg_task 当前计划与首次冻结排期。沿用现有履历权限、项目范围及响应协议，不新增数据库字段或迁移。任务建立节点显示任务创建人、创建时间、任务名称、当前制作人及当前计划制作时间；首次排期保留在数据契约中，不在该节点重复展示；当前负责人不代表最初受派人，首次排期也不等于创建时即已设置的时间。计划时间不代表实际开工或完成时间；未设置明确展示“未设置”。创建人不推断为审核人。
### 2026-09-24 镜头列表转交前制作人

镜头列表及详情兼容增加 previousAssigneeNames，读取任务 revision_transfers 的 fromUserId/fromName 快照，按最近转交优先并按用户去重，无记录返回空数组。不返回交接原因等完整记录，不增加逐行请求；沿用镜头读取权限与项目数据范围，无数据库迁移。列表制作人列区分当前制作人与转交前制作人；当前制作人筛选语义不变。

### 2026-09-24 追加问题实时同步

退回后的追加问题在事务成功提交后发布 shot-grid.version / version.changed（issue.appended），失败不发布。制作任务详情订阅最新返修版本并增量更新 openIssues，版本履历订阅当前查看版本并增量更新意见；保留制作人的处理说明、当前文件及预览状态，隔离切换任务或版本后的迟到响应。沿用现有订阅授权、跨 Worker Redis 广播和断线/可见性/定期回源补偿；不是离线消息或全站通知。
### 2026-09-24 镜头列表任务抽屉入口

镜头 allowedActions 兼容增加 task.work 与 task.review，仅作为详情导航入口，不替代写接口鉴权。活动且存储就绪的项目中，当前受派 creator 在 in_progress/revision/pending_review 且具备任务查询和版本提交权限时返回 task.work；项目 director 或 has_all_scope 管理人员在 pending_review 且具备版本审核、版本查询及审核单查询权限时返回 task.review。没有唯一任务审核人字段，不以登录人推断指定审核人。列表分别显示“去做任务”“去修改”“追加审核文件”“审核任务”；审核入口点击时通过最新版本详情的 autoReviewList.reviewListId 定位真实审核单，不用版本 ID 替代。复用 RelatedDetailDrawer，内部关联导航继续留在抽屉，关闭后刷新当前列表并保留筛选分页；接口权限和数据范围保持不变，无迁移。
### 2026-09-24 审核结果实时同步

审核动作事务提交成功后发布 version.changed（review.approve/reject/defer），回滚不发送。镜头列表复用统一 WS 连接，仅订阅当前页最新版本，合并事件后按当前筛选分页回源，切页取消旧订阅，写入或筛选草稿期间推迟刷新，并保留定期补查。任务详情订阅待审核及返修版本，增量回源任务状态、allowedActions 和问题，状态变化本身不清空上传表单。沿用既有版本订阅授权及所有业务接口鉴权，不新增主题或数据库字段。

### 2026-09-24 返修新版本实时同步

新轮次正式提交成功后，除向新版本发送 version.created 外，同时向同一任务上一轮版本发送 version.superseded 失效提示，便于仍订阅旧版本的镜头列表回源最新状态与审核入口，再切换新版本订阅。上一轮 ID 在任务锁内、创建新版本前读取；事务失败不通知；首版无上一轮时仅通知新版本；追加候选仍只发送 candidates.appended。沿用现有版本订阅鉴权和 Redis 通道，不传递新版本业务数据，不新增主题或数据库字段。

### 2026-09-24 返修期追加问题入口

镜头 allowedActions 增加 task.appendIssue：仅活动且存储就绪项目的 director 或全部范围管理人员，在任务 revision、最新版本 rejected、无未完成提交且具备版本审核/查询、审核单查询、问题新增权限时返回。列表显示“追加发送问题”，用真实自动审核单 ID 打开现有审核抽屉。追加提交仍由服务端锁内复核下一版是否已受理，成功后沿用 issue.appended 通知制作人增量回源；导航不替代写入鉴权。

### 2026-09-24 旧版追加入口实时失效

返修下一版提交事务受理成功即向上一版发送 submission.accepted；不等待 NAS 正式发布。旧版审核页收到事件或周期补查时重新读取审核上下文的 canAppendIssues，只更新追加权限，不整页重置候选和草稿。服务端继续在项目/任务锁内拒绝已有未完成提交或已有新版本时追加意见；WS 不替代该并发门禁。

### 2026-09-24 审核与本人提交按任务分组

项目审核单和本人提交查询兼容增加 groupByTask，默认 false 保持原有逐条分页；true 时在原权限与筛选范围内先按任务分组分页，total 表示分组数，rows 返回该页任务下全部匹配记录。人工批量审核单独立成组，不虚构任务归属。项目审核列表项兼容增加 taskName，沿用现有任务关联；无数据库迁移。我的提交始终受 submitted_by、有效项目成员及未删除项目/任务约束，转交后不扩大到他人提交。前端使用 Element Plus 树表，父任务默认折叠、子版本倒序、键包含项目和实体类型；父级状态表示筛选内最新匹配版本，不冒充任务当前状态。筛选先于分组，旧调用方不传 groupByTask 时响应与分页语义不变。

### 2026-09-24 工作台与审核默认镜头排序

我的制作任务、我的提交、版本审核前端默认请求 orderByColumn=shotNo、isAsc=ascending；我的制作任务重置筛选恢复该默认。三个列表的服务端查询兼容 shotNo，按项目 ID、数字集号、数字场次号、数字镜头号、任务 ID 稳定排序，无镜头号的资产任务/批量单排后。同任务版本保留新到旧。分组查询在分页前使用同一排序选取任务组，不能只对当前页排序。保留旧排序调用兼容及原权限、数据范围、筛选语义，无迁移。


### 本版整体反馈（2026-09-24）

审核意见支持 `issueScope=candidate|version`，默认 candidate 保持现有文件反馈契约；version 必须有文字、不得传候选、视频时间点或画面标注。整体反馈仍绑定具体版本，草稿 `candidateId`、正式问题 `originCandidateId` 为 null，不得回落到当前候选。沿用草稿发布、退回后追加、制作人逐条回复、下版逐条复核和实时同步权限/事务链。编辑草稿不可改变反馈范围。前端使用 `ElTabs type="border-card"` 展示“整体反馈意见 / 填写修改意见”，未保存或提交中禁止切换；整体反馈独立分组且不显示候选画面定位。PostgreSQL 迁移 `20260924_32` 放开两个候选字段空值并同步初始化 SQL；已有整体反馈时拒绝降级，避免错误绑定或数据丢失。


### 已发布意见编辑与删除（2026-09-24）

追加窗口内兼容开放 `PUT/DELETE /versions/{versionId}/additional-issues/{issueId}`，沿用 `shotgrid:note:add` 与项目审核管理权限，只允许操作本人在该版本提出且仍 open 的问题。PUT 沿用追加模型，DELETE 使用版本 `lockVersion`。追加、编辑、删除共同持有项目/任务/版本锁，并复核最新退回版本、任务 revision、版本锁、无已受理的下一版提交；制作人提交受理成功即关闭全部入口，不等待 NAS 发布。编辑不能改变整体/候选归属，保留原始提出人/时间；删除只清除该条意见及业务附件引用，不删除附件实体，关联历史由外键保护。编辑前后快照和删除前快照在同事务写平台审计，为避免 2000 字符截断按 auditId + part/parts 分片保存完整 JSON；恢复需管理员据快照核对版本边界处理，不开放用户直接恢复。成功后递增版本锁并发布 issue.updated / issue.deleted，制作人按版本实时回源刷新意见及数量。此条取代“已发布意见不可编辑/删除”的旧限制；下一版提交后的历史仍不可改。

### 2026-09-24 已发布问题禁止删除（替代前述删除契约）

退回前的问题草稿仍可删除；已发布问题禁止删除，包括追加窗口内本人提出的问题。前端移除删除操作，旧 DELETE additional-issues 接口保留鉴权并明确拒绝（SG_PUBLISHED_ISSUE_DELETE_FORBIDDEN），不修改问题、附件引用、版本或任务状态。下一版提交前仍可追加新问题、编辑本人未解决问题；下一版受理后禁止追加与编辑。删除草稿不自动改变任务状态，不开放退回版本直接通过。

### 2026-09-24 批量整体反馈并退回（旧接口兼容，后续新入口见文末）

镜头列表全部选中可审核任务时，可填写同一份整体文字反馈，点击“发送意见并退回修改”。POST /shot-grid/projects/{projectId}/review-overall-feedback/batch-reject 接收 versionIds（1..100，正整数且不重复）与 content（非空、最多 10000 字）。必须同时具备 shotgrid:note:add、shotgrid:version:review，并逐项复核项目审核管理范围、活动项目、最新待审核版本、任务待审核、自动审核单 active、无未完成文件提交。有已有草稿或上轮问题待复核时拒绝，必须进入任务逐个审核，不隐式发送原草稿或代替历史复核。同项目按任务 ID 固定顺序加锁，复用整体反馈草稿发布和审核退回逻辑；所有意见、任务 revision、版本 rejected、审核单 completed 及审计同一事务提交，失败整批回滚。成功后逐版本发布 review.reject 实时通知；不改变制作人。前端固定打开弹窗时的具体版本，不自动改投新版本。整体反馈发布后禁止删除，下一版提交前允许作者编辑。无数据库迁移。


### 2026-09-28 镜头列表批量开始任务

管理人员在镜头表格选中全部具备 `task.start` 的待开工镜头后，可一次确认批量开工。入口同时要求平台 `shotgrid:task:start`、`shotgrid:shot:query`、项目管理范围和可写项目；选中混合状态时不显示入口，不自动跳过不符合条件的镜头。弹窗逐项读取详情并核对打开时的任务和镜头锁号，展示负责人、完整制作信息和已有排期；统一优先级，仅未排期任务使用新填的未来完整时间，已有排期不覆盖。全部镜头资产线下齐备确认项默认选中，重置时恢复选中；手动取消勾选后校验阻止提交，仍须点击“确认批量开工”才发起请求。

这是现有 `POST /shot-grid/tasks/{taskId}/start` 的前端顺序编排，不新增批量后端事务、数据库字段或权限：每项携带 `{ lockVersion, shotLockVersion, assetsConfirmed: true, priority }`，未排期项另传 `expectedStartTime/expectedEndTime`。服务端仍在原事务内校验权限、项目范围、状态、负责人、双版本、排期并写审计与目录 Outbox。每项独立提交，成功项保留；409/422 显示原因并继续其他项，权限或不确定网络错误停止后续请求。显示逐项结果且不在原弹窗重试，关闭后刷新并重新选择。项目切换或卸载停止后续请求并隔离迟到结果，已发出的请求可能已生效，返回原项目需刷新核对。批量表单遵循 ElForm 校验、重置、禁用和防重复提交契约。


### 2026-09-28 镜头列表批量追加发送问题

待修改镜头可多选并一次填写适用于全部目标的整版文字问题（去除首尾空白后非空，最多 10000 字，一次最多 100 个目标）。入口要求可写项目、管理范围、平台 note:add / version:review / version:query / reviewList:query 权限及每行 task.appendIssue，版本必须为最新退回版本。混选不符合条件的镜头时不显示入口。使用现有 ElTable 选择与 ElForm 校验、重置、加载和防重复提交契约。

基座对齐：复用现有 GET /shot-grid/versions/{versionId}/review-context 的 canAppendIssues 和 currentVersion.lockVersion，以及 POST /shot-grid/versions/{versionId}/additional-issues；请求为 { issueScope: "version", content, referenceFileIds, lockVersion }，不新增表、迁移、权限或返回协议。打开弹窗时固定版本 ID，并在全部上下文核验后显示表单；保存核对时的锁号，提交时不自动更新锁号或改投新版本。每项独立事务，沿用服务端项目/任务/版本锁、有效权限、最新退回版本、下一版未受理门禁、审计和 issue.appended 实时通知。任务保持 revision，发送成功立即对制作人可见，问题仍不可删除。

本功能为前端顺序编排：409/422 单项失败后继续其他项；权限、不可见或网络不确定错误停止后续项；显示成功、失败与未执行结果，原弹窗不重试，已成功项不重复发送。未知结果必须刷新并核对已有问题后再决定是否重发。弹窗期间暂停列表轮询及实时回源，切换项目或卸载停止后续调用并隔离迟到结果；已发出的请求可能仍生效，返回原项目需刷新核对。此处支持共同文字与可选参考附件；候选和画面批注继续通过单任务追加入口处理。


### 2026-09-28 批量反馈与历史问题复核

镜头列表入口升级为“批量反馈与复核”。新接口 `POST /shot-grid/projects/{projectId}/review-overall-feedback/batch` 是兼容扩展，旧 `batch-reject` 接口保留原有保守限制。沿用登录认证、同时具备 `shotgrid:note:add` 与 `shotgrid:version:review`、项目 director 或全部范围管理人员、现有 camelCase/envelope、审核 Service/DAO 和同事务审计，无数据库迁移。

请求字段：`action: save_draft|reject`、`content`（最多 10000 字，保存草稿或附带参考内容时必须非空）、`referenceFileIds`（可省略，默认空，最多 5 个不重复 UUID）、`items`（1..100 个不重复版本）。每项携带 `versionId/lockVersion`、明确的 `drafts: [{draftId, lockVersion}]` 快照，以及 `issueVerifications: [{issueId, result, comment}]`。不支持批量通过或转交负责人。

- 弹窗使用“复核已有问题 → 补充反馈 → 确认发送”三步向导，只读取打开时选中的版本。第一步以镜头导航和单镜头问题表展示原问题、制作人处理说明和审核人结论；问题默认未复核，全部有结论且仍需修改的原因齐备后才能继续。导航显示待复核数量，支持定位首个漏项及下一个未复核镜头。批量标记只作用于当前镜头勾选的问题，切换镜头清除勾选但保留复核填写。第二步区分已有草稿与共同新增反馈，草稿须逐镜头显式确认发布，默认不勾选。第三步按镜头汇总已解决、仍需修改、待发布意见和本轮已发布问题，展开可核对详情。返回上一步保留本次填写。
- `save_draft` 只为每项保存新的整体反馈草稿，不发送、不改变任务或版本状态、不提交历史复核结果。复核选择仅留在当前弹窗，关闭后不保存。版本锁递增，重复提交相同快照被拒绝。 UI 仅在第二步提供“保存新增反馈草稿”，保存新增文字及参考内容；“清空新增反馈”重置本次文字和参考附件，不重置已完成的复核和草稿确认。步骤调整不改变 API、权限、锁号、事务或持久化语义。
- `reject` 必须完整复核每个版本全部带入问题，仍存在的问题必须填写原因；每个任务必须至少存在共同新反馈、已有草稿、当前新问题或仍未解决问题。所有历史问题均解决且没有新问题时，应从批量退回中取消选择，单独审核通过。
- 后端先锁项目并复核可写状态，再按任务 ID 固定顺序锁版本并重查管理范围、最新待审核状态、活动自动审核单和无未完成文件提交；已有草稿 ID 集合及各自锁号必须与请求精确一致。草稿新增、修改或删除都会导致冲突，绝不隐式发布审核人没看到的草稿。
- 新共同意见复用整体反馈草稿，历史复核复用现有审核动作：原问题不复制或迁移，制作人说明与逐版本确认保留。整批草稿、问题、复核、状态及审计一次提交，任何项失败整批回滚；仅提交成功后发布逐版本 `review.reject` 通知。
- 前端使用 ElForm 校验和显式按钮、ElTable 选择；加载/提交期间禁用，防重复请求。项目切换或卸载取消读取并隔离迟到结果，弹窗期间暂停列表自动刷新。冲突保留输入并要求重新核对；网络结果未知时不直接重试，需刷新确认。禁止自动换成更新版本后重发。

### 2026-09-28 批量反馈参考内容

- “批量反馈与复核”的补充反馈步骤与“批量追加发送问题”均提供“参考内容（可选）”，最多 5 个，每个不超过 20 MiB。支持 BMP/JPG/JPEG/PNG/GIF 图片、PDF/Office/TXT 文档及 MP4/MOV 短视频；沿用单条反馈规则，附件不能替代整体反馈文字。
- 前端复用 `ReviewReferenceInput` 与 `useReviewReferenceAttachments`，通过既有鉴权上传接口 `/common/files/upload` 上传一次，再将同一组文件 ID 用于全部目标。展示文件名、图片预览、移除和上传进度；上传期间禁用编辑；关闭或卸载取消未完成上传并隔离迟到结果。上传失败不提交业务反馈，已成功上传的文件保留 ID，重试仅上传剩余文件。
- 批量补充反馈的 `referenceFileIds` 是可选兼容扩展，旧请求仍可省略；`save_draft/reject` 都把这些文件交给现有 `add_issue_draft` 引用链路。校验当前审核人的所有权、上传人、私有本地存储、有效状态、类型及大小。文件引用与草稿、问题、复核和状态在同一事务提交或回滚；发布草稿时引用迁移到正式问题。同一文件可被多个问题引用，下载继续逐业务鉴权，无新增表或迁移。
- 批量追加复用 `additional-issues` 已有 `referenceFileIds` 字段，各项独立提交，成功项引用保留；不改变部分成功和未知结果停止的原有语义。通用上传成功不表示反馈已发送，未绑定的上传文件遵循既有文件生命周期，不直接删除共享文件。
- 第二步与最终汇总展示共同参考资料，前后切换保留本次文件；清空新增反馈同时移除本次文字和文件，不影响已有草稿、复核或草稿确认。保存新增反馈草稿会保存文字与参考内容，不提交复核结果。

### 2026-09-28 制作中镜头任务调整（兼容扩展）

新增 POST /shot-grid/projects/{projectId}/shots/production-adjustments，单条与批量共用（1..100 项），仅作用于活动项目中的 in_progress 镜头任务。保持普通编辑、待开工改派与返修交接原规则。请求包含 reason、items；每项有 shotId/taskId/lockVersion/shotLockVersion 及稀疏 changes，省略字段不修改，文本 null 明确清空。允许计划起止时间、负责人、优先级及镜头制作内容/时长/景别/机位/镜头运动/焦段/对白/音效/色调参考/备注；禁止更改镜头身份、目录和实际开工时间。

沿用登录认证、task:edit、项目 director/全部范围；按变更字段额外要求 task:assign、task:schedule 或 shot:edit。Service 持有项目协调锁，按 taskId 排序锁任务、镜头，校验双版本、目标活动性、有效制作人和无待完成/失败待重试的版本提交。最终负责人及排期用于重叠校验（包含批内目标），重叠需显式确认精确冲突快照。整批业务、只追加排期历史及完整前后审计同事务提交，失败整体回滚。沿用平台日志分片记录长文本，首次排期不覆盖；无新增数据库结构或迁移。前端 ElForm/ElTable 三步确认，仅勾选字段进入请求，支持统一和逐镜头值；未知提交结果不直接重试。

### 2026-09-28 制作任务参考内容（兼容扩展）

- 制作调整 `changes.referenceFileIds` 为可选追加列表（1..5 个规范 UUID），省略不修改。每个任务累计最多 5 个有效文件，同一文件去重；批量共享上传文件引用，任一项失败整批回滚。
- 复用平台私有文件上传与 `sys_file_reference`，业务类型 `shotgrid_task_reference`、业务 ID 为任务 ID，不新增数据表或迁移。仅接受当前操作者本人拥有且上传的活动本地私有文件，支持与反馈参考资料相同的图片、文档及 MP4/MOV，每个不超过 20 MiB。追加需要任务编辑及镜头编辑权限，沿用制作调整的管理范围、双锁和状态门禁。
- 任务详情返回 `referenceFiles`；`GET /shot-grid/tasks/{taskId}/reference-files/{fileId}/download` 复用任务查询权限、项目可见范围与平台文件鉴权下载（deny 优先、支持 Range），不得公开 URL 或绕过文件服务。项目永久删除纳入该类业务引用的解除与独占文件清理。
- 项目、项目内镜头、任务（含 `/project` 和 `/shot` 资料入口）、审核草稿与正式问题的 `reference-files/{fileId}/download` 精确 GET 按二进制下载处理，不使用应用层 JSON 加密信封；中间件仍将请求交给原路由鉴权。仅合法正整数实体 ID（不超过 SQL BIGINT）及 UUID 文件 ID 匹配，写操作、额外子路径和相邻 JSON 接口仍遵守原加密策略。此规则兼容前端 Blob 预览/下载，不授予公开访问权限。
镜头列表和镜头详情的 referenceFiles 与任务详情共用任务参考文件引用及鉴权下载地址；列表按当前页任务 ID 批量查询，未分配镜头返回空列表，不逐镜头请求。任务详情、镜头详情和列表展开制作要求统一显示参考内容，图片可预览，文件可下载。

### 2026-09-28 任务参考说明与列表列

制作调整中的参考内容排在字段末尾，支持纯文字或附件。changes.referenceDescription 为追加说明（单次及累计最多 10000 字），空值不清空旧内容；与 referenceFileIds 共用管理范围、双锁、镜头编辑权限及原子事务审计。sg_task 新增可空 Text reference_description，迁移 20260928_33；有文字时禁止降级丢失数据。任务、镜头详情及镜头列表返回 referenceDescription，制作要求与附加参考内容列同时展示文字和受保护附件。附件仍累计最多 5 个，每个 20 MiB。


### 2026-09-28 项目共享资料（兼容扩展）

- 创建、编辑项目支持可选 `referenceDescription`（最多 10000 字）和 `referenceFileIds`（最多 5 个不重复 UUID）；资料可为剧本、参考文档、图片或 MP4/MOV，每个不超过 20 MiB。编辑省略字段保留原值，说明 null/空白清空，文件空列表解除引用，不直接删除物理文件。
- 已核对 PostgreSQL 项目 DO、VO、项目管理权限/行锁/乐观锁、平台私有文件与事务：说明存入 `sg_project.reference_description`，迁移 `20260928_34` 接续 `20260928_33`，同步初始化 SQL；文件复用 `sys_file_reference`，类型 `shotgrid_project_reference`、业务 ID 为项目 ID。新增引用必须为操作者本人上传且拥有的有效本地私有文件，已绑定本项目的资料允许其他项目管理人保留；跨项目任意文件 ID 不构成授权。
- 资料随项目创建/编辑及审计同事务保存；继承既有创建权限、编辑 director/全部范围、项目可写状态和 lockVersion 门禁。任务详情（镜头及资产）实时投影 `projectReferenceDescription/projectReferenceFiles`，不复制到任务。项目详情返回 `referenceDescription/referenceFiles`。下载必须经过项目查询或任务查询的接口权限、项目成员/全部范围、精确业务引用及平台文件鉴权（deny 优先）；不返回公开链接。
- 前端复用 Element Plus Form、既有参考资料上传/预览组件和统一 Axios，上传失败不保存项目；保留已成功上传 ID 供重试，关闭/切换隔离迟到响应。项目永久删除解除本类引用，仍被其他业务引用的共享文件保留。资料说明按纯文本显示。归档只读。
- 验证范围：定向模型/服务/路由与表单测试、隔离 PostgreSQL 引用事务和迁移验证；这些证据不代表完整系统 E2E。


### 2026-09-28 可选预告片集 EP000

集号允许 0..2147483647，EP000 表示可选预告片，EP001 起为正片。Excel 可增加名为 EP000 的工作表（复制官方模板工作表并改名），与正片一起或单独导入；不需要预告片时无需添加。新建集可手动输入 0，默认仍建议下一正片集号。集号在项目内唯一，归档集继续占号，负数、越界与重复 Sheet 集号仍拒绝。

基座对齐：沿用 sg_episode 整数集号、原权限/项目锁/事务、导入预览与幂等提交、唯一索引及目录 Outbox；仅放宽 VO、解析与 PostgreSQL CHECK，迁移 20260928_35 接续 34，同步 PostgreSQL 初始化 SQL。展示统一三位 EP000；NAS 沿用至少两位目录快照约定（预告片 EP00，正片 EP01 等），不重命名任何已有目录，不改变镜头文件名规则。迁移不新增预告片数据，降级锁表且遇到任何集号 0（含删除/归档）拒绝，无数据截断或重编号。此兼容扩展仅承诺 PostgreSQL。


### 使用操作手册与项目角色口径

- 项目业务人员只有两类：制作人员（`creator`）与项目管理与审核人员（`director`）。界面中的“项目管理人”指后者；审核人是同一角色在审核环节的称谓，不是第三种项目角色。平台账号运维身份不扩展项目人员分类，既有平台权限与项目范围仍共同约束操作。
- 顶栏手册入口使用 `${BASE_URL}help/user-manual.html`，静态文件位于 `public/help/user-manual.html`；兼容部署子路径，不再用 `docs` 中文文件名的 `?url` 资源地址。手册是可独立阅读、打印的静态文档，无业务表单或数据请求。
- 正文与 `docs/Shot Grid使用操作手册.md` 同步维护，按通用操作流程编写，不混入开发版本、升级排障或单次需求背景。说明文件去向、两类角色职责和操作结果，保留必要的状态区别。

### 版本文件复制 NAS 路径（2026-09-28）

版本详情和审核上下文的文件模型兼容增加可空 `nasPath`，由项目冻结的 `project_path_snapshot` 与文件冻结的 `nas_relative_path` 拼接为完整 UNC 文件地址。沿用现有版本查询/审核权限和项目可见范围；不新增路由、权限或数据库迁移，不返回服务器挂载路径或凭据。路径缺失、非 UNC 或存在越界片段时返回 null。复制的是该版本文件原始 NAS 位置，不是另行发布的 FINAL 副本。版本文件行右侧仅在有路径时提供 Element Plus 复制按钮，复用支持内网 HTTP 的剪贴板工具，并提示成功或失败。


### 2026-09-29 制作人工作台任务与提交分层

工作台使用“我的任务 / 提交记录”标签页，任务默认未完成，提交记录按最近提交时间倒序并沿用按任务分组分页。替代 2026-09-24 对这两个工作台列表的默认镜头排序约定；版本审核列表不变。任务行使用 Element Plus Table，展示当前任务状态和最新版本摘要，详情复用 RelatedDetailDrawer，关闭刷新当前任务页，标签切换保留筛选和分页。已退回版本不代表当前任务待修改，历史查询继续按本人实际提交范围。

基座核对：沿用任务 Controller/Service/DAO/VO、当前用户强制受派与活动成员范围、ResponseUtil 分页 envelope、PostgreSQL 条件表达式。任务筛选兼容增加 unfinishedOnly（默认 false，与具体 taskStatus 取交集），排序增加 workbench：固定待修改、制作中、待审核、待开工、目录准备中、已完成，组内按 expectedEndTime（缺失回退 dueDate，空值末尾）、紧急优先级、任务 ID 升序。workbench 是固定优先顺序，不随 isAsc 反转；所有筛选与排序在计数和分页前执行，不扩大权限。不改表、事务、写操作或文件引用，无迁移；此扩展验证范围为 PostgreSQL。取消仅当前页的状态统计，不将其冒充全量统计。制作人不提供自行开工入口。


### 2026-09-29 提交记录筛选体验

提交记录默认全部状态、不限时间，按最近提交倒序。审核状态使用全部/已退回/待审核/最终版本快捷选项；项目使用可搜索且可清空的选择器；日期提供今天、近7天、近30天快捷项，包含今天和起止日。状态、项目、日期选择立即经过 ElForm 校验后查询，文字搜索按 Enter 或显式按钮执行；快速切换取消旧请求并拒绝迟到回写，加载保留列表，清空筛选回到第一页。状态提示明确只筛选历史版本，不推断当前任务状态。

基座对齐与兼容扩展：复用 review Controller → Service → DAO → VO、PreAuth/CurrentUser、shotgrid:version:list、ResponseUtil 和 SQLAlchemy PostgreSQL 条件表达式。新增 GET /shot-grid/versions/mine/projects，返回 data[{projectId, projectName, projectCode, projectStatus}]，按项目去重；严格以本人 submitted_by、当前活动项目成员、未删除项目/任务限定，允许仍可访问的归档项目与转交前历史提交，不要求 project:list，也不允许全部范围身份查看他人提交选项。原 mine/recent 增加可选 projectId 精确匹配，projectKeyword 保留兼容，均在计数和分组分页前应用；taskKeyword 仍仅匹配任务名称，前端提示不得宣称独立的镜头/资产字段搜索。项目选项失败独立提示并可重试，不影响其他筛选。无数据表、文件引用、写事务和迁移变更。


### 2026-09-29 工作台审核入口与角色呈现

- 同时具备 `shotgrid:reviewList:list` 与 `shotgrid:version:review` 时显示“待审核”标签并默认进入；具有 `shotgrid_creator` 角色的兼任制作人继续保留有权限的“我的任务”和“提交记录”。没有审核能力的用户沿用制作入口，仍分别校验任务/版本列表权限。角色判断仅决定页面呈现，不替代服务端权限与项目范围校验。
- 审核队列使用 `GET /shot-grid/review-lists/mine`，新增可选 `projectKeyword`（最多 200 字符，仅该队列使用），按项目名称或编号模糊匹配；现有 `keyword` 匹配审核单名称，`reviewMode` 区分自动单版和人工批量。所有条件在计数和分页前执行，固定按创建时间倒序。
- 沿用活动审核单、非归档且未删除项目、活动 director 成员范围或跨项目全部数据范围；不是个人独占指派。操作“进入审核”继续要求审核单详情权限。未修改状态流转、写入或数据库结构。
- 审核区采用独立标题、Element Plus Form 筛选、Table 和居中分页；项目/名称通过搜索或 Enter 查询，类型立即查询，每页 10/20/50 条，查询和修改条数回到第一页。保留加载、错误重试、空态、请求取消及迟到响应隔离。


### 2026-09-29 审核工作台抽屉与快捷筛选

- “进入审核”复用 `RelatedDetailDrawer`，不离开工作台；关闭后刷新审核队列和项目选项，保留已应用筛选、排序和页码，仅在记录减少导致页码越界时回退到最后有效页。
- 审核类型改为全部/自动单版/人工批量快捷切换；项目支持名称或编号搜索下拉选项，选择后按 `projectId` 精确过滤；名称 Enter 或搜索按钮查询，清空名称立即查询。切换类型、项目、排序可取消旧请求并隔离迟到响应。
- 新增 `GET /shot-grid/review-lists/mine/projects`：认证和 `shotgrid:reviewList:list` 权限与审核队列一致，DAO 共用活动审核单、非归档未删除项目及活动 director/全部范围约束，返回去重项目 `projectId/projectName/projectCode`；无额外项目列表权限依赖，不从当前页推导选项。
- `/review-lists/mine` 增加可选 `projectId`，保留旧 `projectKeyword` 兼容；`isAsc` 控制创建时间及同时间审核单 ID 的稳定排序。工作台默认最早创建优先，亦可选择最近创建优先；接口未传排序方向时保持原倒序默认。此条更新上一节的固定倒序说明。无数据库迁移。


### 2026-09-29 待审核按内容检索与镜头顺序

- 工作台 `/review-lists/mine` 使用独立 `ShotGridMineReviewQueryModel`，扩展 `taskKind`（shot_video/asset_image）、`submitterKeyword`（账号或姓名）、`submittedFrom/submittedTo`（含首尾日期）以及 `orderByColumn=submittedTime`；沿用原项目、审核方式及范围约束。`keyword` 匹配审核单名称、任务名称和镜头序号，组合条件通过同一版本的 EXISTS 判断；批量单任一成员版本满足全部条件即可命中，仍按审核单计数、分页。
- 镜头排序复用数值型集/场/镜头序号，按项目、镜头/资产/批量类别、集、场、镜头、任务、版本和审核单 ID 稳定排列；资产和批量单不虚构镜头号。提交时间排序使用单版版本提交时间，批量单使用创建时间，并由列表说明明确区分。工作台默认等待最久；项目审核列表契约不变。
- 列表新增可空 taskKind/submittedByName/submittedTime，单版标题优先 taskName；制作人显示实际提交人而非当前负责人；首版/后续版本只依据 versionNo，不推断所有后续版本都已退回。批量单保留原名称、版本数及明确的创建时间标签。
- 内容类型快捷筛选替代审核组织方式；项目、内容搜索、排序、审核方式、制作人、日期及操作按钮在桌面端常驻同一行，不使用折叠，窄屏自动换行。类型/项目/排序/日期选择立即查询，文本支持 Enter，清空恢复默认。主操作进入审核/批量审核使用实心主色，同色 plain 查看作品仅在单版存在 autoVersionId 且具备版本详情权限时显示；均使用已有详情抽屉。未增加“审核下一项”，未改写任何业务状态，无数据库迁移。


### 2026-09-29 审核制作人筛选使用项目成员

- 制作人改为可搜索、可清空的 Element Plus 下拉框，选择后通过 `submittedBy` 用户 ID 精确匹配版本提交人，不能按当前任务负责人替代。保留 `submitterKeyword` 查询兼容。
- 新增 `/review-lists/mine/producers?projectId=...`，继承认证及 `shotgrid:reviewList:list` 权限。选项来自审核范围内项目的活动 creator 成员和未删除用户，按用户 ID 去重；未选项目时聚合该范围全部项目，指定项目仍须通过相同的活动 director/全部数据范围约束，不能查询任意项目用户。项目范围与待审核项目下拉框一致，不依赖当前页提交记录推导。
- 展示姓名与账号，切换项目立即清空制作人并重载成员；请求可取消且隔离迟到结果，加载期间禁用，失败提供重试。单行筛选布局不变，无数据库迁移。


### 2026-09-29 审核详情版本记录

审核详情复用 VersionHistoryPanel 展示当前任务的版本、提交信息、文件和已发布反馈，以 currentReviewVersionId 标记当前审核版。历史抽屉独立浏览，不替换审核目标或重置未提交意见；批量单切换任务或审核版本时关闭历史抽屉。对比仅接受同任务、更早版本，沿用 ReviewMediaWorkspace 的鉴权加载与请求隔离。沿用版本列表、详情、文件下载和意见列表权限及原接口，不新增写操作或数据库迁移。审核方式显示为“单版本审核 / 批量审核”，auto_single/manual_batch 协议值不变；前者为提交后系统建单、人工审核，后者为管理人手动汇集版本。

### 2026-09-29 排期管理交互补齐

- 人员泳道与任务甘特独立展示当前可见窗口的筛选任务数量，镜头分页只用于镜头列表，不控制排期图。
- 窗口选项与状态统计通过现有 GET /shot-grid/projects/{projectId}/schedule 独立分页读取，沿用原接口权限和目标类型范围；以当前项目、目标类型及可见日期窗口为范围，不随任务筛选缩减。切换范围取消旧请求并隔离迟到响应；失败显示重试和未知统计，不伪装为零。
- 状态图例数字为窗口总数，不随其他筛选变化；今日到期、已逾期、本周交付只在当前窗口且符合已有筛选的任务内计算，排除已完成任务。以响应 serverTime 为基准，本周为周一至下一周一的半开区间，不等同于较首版延后。
- 详情上一项/下一项仅在当前可见筛选结果中切换，复用既有详情、历史、操作权限加载与迟到响应隔离。排期版本变化重载变更历史。
- 单任务编辑保留显式编辑模式、拖动草稿、ElForm 校验、原排期与拟修改范围对照、必填非空白原因、保存反馈及当前画布位置恢复；沿用 lockVersion、幂等键和重叠精确快照确认协议，不改派负责人、不改业务状态、不覆盖首版基线。未新增接口或数据库迁移。

### 2026-09-29 单任务排期允许重叠直接保存

单任务 `PUT /shot-grid/tasks/{taskId}/schedule` 允许同一制作人员排期重叠，不再返回重叠二次确认门禁；调整排期弹窗移除重叠清单与确认复选框，正常校验后一次保存。旧请求字段 overlapAcknowledged / expectedConflictTaskIds 兼容接收，但不作为保存条件，前端不自动代确认；仍记录实际重叠任务与原请求确认值。权限、项目范围、活动目标及负责人、只读状态、lockVersion、幂等、时间范围、原因、不可变基线和同事务历史审计规则保持不变。此变更仅覆盖单任务排期接口，不变更批量制作调整的独立确认协议，无数据库迁移。

### 2026-09-29 排期实际节点与日期提示

排期详情和编辑复用现有 production-history 鉴权接口，严格按当前 taskId 对应 lane 聚合创建、首次/最近提交、最近审核与审核通过时间；资产分项通过父资产请求，不能混入其他分项。当前履历无独立开工节点，明确显示未记录，不从基线推断。加载失败显示重试，不冒充无历史；切换任务中止请求并隔离迟到结果。计划早于创建、晚于首次提交、未开工计划已开始、未完成计划已结束为提示，不阻断补录；原时间与新时间并列展示。单任务排期保存仍先检查权限、版本和幂等，起止完全相同返回 SG_TASK_SCHEDULE_UNCHANGED，不递增版本、不新增历史。旧幂等命令回放不受影响。无需数据库迁移。

### 2026-09-30 先排期再确认开工

镜头任务与资产制作分项统一先通过既有 `PUT /shot-grid/tasks/{taskId}/schedule` 保存计划起止时间，再由管理人员确认开工。开工接口在原权限、项目协调锁、目标及任务版本检查后拒绝未排期任务（422 `SG_TASK_SCHEDULE_REQUIRED`）；已有排期只读沿用，不接受开工请求覆盖日期，不再在开工事务建立首次排期或基线。旧时间字段保留模型解析以返回明确错误；不改表，不需迁移，旧履历保留。

单项开工弹窗的设置/调整排期入口复用现有排期表单、权限、幂等键、必填原因及历史记录；保存后仅以该响应的新任务版本确认开工，父对象版本与原上下文校验保持不变。取消开工不撤销已经单独保存的排期，关闭后刷新父列表。批量开工可在当前弹窗对未排期项统一设置或逐项调整，调用既有单任务排期接口逐项保存原因、历史和幂等键，回写成功项的新任务锁号；保留选择、不自动开工。开工范围使用 ElTable 选择，只有用户明确选择“仅选择已排期项”才缩减范围；未排期或失败待核对的选中项阻断开工。部分失败不撤销已保存项，权限或网络错误停止后续保存，不自动重试。镜头列表另提供独立“批量设置排期”，面向有排期权限的待开工任务，不要求开工权限、不提供开工按钮。各展示入口统一称为“计划起止时间”。

### 2026-09-30 待排期派生阶段

工作流展示统一为待分配 → 待排期 → 待开工 → 制作中（目录准备中为中间阶段）→ 待审核 / 待修改 / 已完成。底层任务状态 `not_started` 保持不变；缺少完整 `expectedStartTime` / `expectedEndTime` 时派生 `pending_schedule`，完整排期后展示为待开工，排期保存不触发开工。任务和镜头响应保留原状态，前端统一使用任务及时间字段派生展示；不得把派生阶段写回任务状态机。

任务、镜头与排期查询接受 `pending_schedule`；筛选 `not_started` 只返回已有完整排期的未开工任务，判定在数据库分页前执行。资产父级和分项的 `assetStatus` 属于派生聚合，可返回 `pending_schedule`。`itemStatusCounts` 扩为八个固定非负整数键：`unassigned/pending_schedule/not_started/preparing/in_progress/reviewing/revision/completed`，覆盖旧七键约定。父级优先级为 revision → reviewing → in_progress → preparing → unassigned → pending_schedule → not_started；全部活动分项完成才为 completed。

镜头表格/卡片/故事板/详情、资产列表/分项/详情、工作台、任务详情、排期详情/未排期列表及制作履历当前阶段统一展示；制作履历阶段条增加排期与确认开工。历史原始 not_started 只称未开工，不以当前排期倒推历史事件，不虚构开工或排期时间。本次无表结构变更，无需数据库迁移。

### 2026-09-30 排期原因选填

单项首次排期、调整排期、批量排期及制作任务调整的原因统一选填，前端保留 500 字上限，日期和其他业务校验不变。后端接受省略、空字符串或纯空白原因，统一规范化为“未填写”后参与幂等、历史及审计，兼容历史表非空原因约束；非字符串或超长内容仍拒绝。不需数据库迁移。此约定替代此前必填原因要求。

### 2026-09-30 镜头批量分配草稿

批量分配弹窗使用 ElTable 展示镜头、内容摘要、当前制作人及拟分配制作人；表格选择仅控制“应用到勾选项”，确认提交覆盖弹窗全部镜头。ElForm 逐行校验活动制作人成员，汇总各制作人数量和未指定数量。操作仅维护草稿，取消不提交。确认后按制作人分组复用既有 batch-assign 接口，保留每项 taskLockVersion 与服务端权限、状态和事务检查。成功组立即生效，某组失败后停止后续组，显示已分配、失败待核对和未提交，禁止直接重复提交；关闭刷新后重新选择。切换项目隔离迟到响应，不对新项目执行后续分组。无接口或数据库结构变更。

### 批量排期行内编辑

独立批量设置排期（含单项设置入口）统一在原弹窗通过 ElForm + ElTable + ElDatePicker 编辑，不再打开二次排期弹窗。表格勾选只限定统一时间的应用范围，保存校验并提交表格内全部任务；行内可各自调整，原因选填。取消丢弃未保存草稿，未改动排期跳过写入。沿用单任务排期权限、版本、幂等和逐项结果处理；部分失败保留成功项并要求关闭刷新核对，排期不触发开工。批量确认开工模式保留既有流程。


### 2026-09-30 镜头待完善阶段

镜头无任务且制作内容为空白时派生 `pending_info`（待完善）；内容非空且无任务为 `unassigned`（待分配）。待完善镜头可先分配制作人；已有任务按任务状态及排期展示待排期/待开工，不退回待完善，同时提示内容待补充。列表在数据库分页前派生筛选，详情与制作履历保持一致；不新增持久状态或虚构历史事件。制作内容缺失仅作提示，不阻止确认开工；仅针对镜头，资产保持原规则，无数据库迁移。


### 2026-09-30 镜头编辑参考内容

镜头创建/未开工编辑增加可选 referenceDescription（10000 字）和 referenceFileIds（最多 5 个 UUID，单个 20 MiB），省略保留，说明 null/空白与文件空列表明确清空。说明存入 sg_shot.reference_description，PostgreSQL 迁移 20260930_36 接续 20260928_35；附件复用平台私有业务引用 shotgrid_shot_reference。新增附件必须本人上传并拥有，已绑定本镜头的附件可由其他项目管理人保留，沿用项目协调锁、任务状态、镜头乐观锁与同事务审计/回滚。仅扩展 PostgreSQL 基线。

镜头响应另含 shotReferenceDescription/shotReferenceFiles 供编辑，referenceDescription/referenceFiles 聚合镜头资料和原任务追加资料供查看；任务详情实时投影镜头参考内容，不复制、不覆盖任务追加内容。下载由镜头查询或任务查询权限、项目范围、精确镜头引用和平台 ACL 共同约束；任务入口只可下载其关联镜头资料。项目永久删除解除该类引用并沿用独占文件清理，软删除保留引用。标题显示集/场次/镜头完整编号。上传失败不保存，保存仍由 ElForm 校验，未保存关闭提醒包含附件草稿。

### 2026-09-30 制作任务编辑允许排期重叠

单项及批量制作任务编辑允许同一制作人员排期重叠，保存不再要求额外勾选或冲突快照确认，页面不展示内部任务 ID 清单。制作调整接口兼容接收 overlapAcknowledged / expectedConflicts，但不再作为保存门禁；不由前端代为确认，实际重叠任务及原请求确认值仍写入排期历史。权限、双版本锁、状态限制、原子事务和不可变基线保持不变。本规则替代此前制作调整重叠二次确认约定，无数据库迁移。


### 2026-10-08 资产分项独立排期与任务入口

资产列表树表和资产详情分项提供“设置排期／调整排期”，复用 ScheduleEditDialog 与 PUT /shot-grid/tasks/{taskId}/schedule；排期按制作分项任务执行，独立于 task.start。前端交集检查排期权限、项目管理范围、活动资产与分项以及后端现有可排期任务阶段，打开时重读项目与分项版本；服务端沿用已有范围、状态、锁版本及幂等校验。保存不确认开工，409 要求关闭刷新重开，跨项目或详情切换隔离迟到结果。“开始任务”统一显示“确认开工”，分配入口统一为“分配制作人／改派制作人”；有任务查询权限时提供“查看任务”抽屉。无接口、权限码或数据库结构新增。


### 2026-10-08 资产分项批量管理与制作调整

资产父行只用于圈定分组，批量工作区必须明确勾选实际制作分项，每次最多 100 项。分配支持统一制作人或逐项填写，按制作人分组复用原 batch-assign，每组原子提交；排期支持统一时间或逐项填写，逐项复用原任务排期接口，未改动项跳过。任一组或任务失败即停止后续写入，展示已保存、失败待核对和未执行项，禁止直接重复发送；关闭刷新后重新选择。不自动确认开工。

新增 POST /shot-grid/projects/{projectId}/asset-items/production-adjustments，复用平台响应、项目管理范围、任务编辑权限及受控调整事务。每项携带任务、父资产、分项三份乐观锁；仅活动父资产及有稳定名称的活动分项，在 not_started/in_progress/revision 且无未完成或失败待重试提交时允许调整。任务制作要求与优先级需 task:edit，分项说明/备注及追加参考资料另需 asset:edit。普通改派仅 not_started 允许；返修交接走既有独立接口。整批任一校验失败回滚，任务锁递增；说明/备注变更才递增分项锁，父资产锁及目录快照不变，全部调整留存同事务审计。参考文件复用 shotgrid_task_reference，必须本人上传并拥有，追加保留已有引用，每项最多 5 个、单个 20 MiB。无新增表或迁移。

批量反馈、复核和返修追加问题复用既有版本审核接口，目标始终是所选分项最新版本；父资产不能作为反馈目标。审核仍重读上下文并使用版本锁、草稿与携带问题门禁。人员泳道和任务甘特共用分项快捷入口：排期、确认开工、改派、制作要求及参考资料调整、反馈复核、返修追加问题、任务与分项详情。点击重读后端可操作项，跨项目或详情切换隔离迟到响应，写入成功刷新当前列表和排期图。


### 2026-10-08 资产状态与阶段操作对齐

兼容扩展：资产制作分项未建立任务且制作分项名称为空白时派生 `pending_info`（待完善）；名称齐备且未建立任务为 `unassigned`。沿用稳定名称校验，说明、备注、图片等可选内容不影响完整性，已有任务不退回待完善。SQL 分页筛选、列表、详情及父级汇总使用相同判定；`itemStatusCounts` 新增固定非负整数键 `pending_info`，共九键。聚合顺序为 revision → reviewing → in_progress → preparing → pending_info → unassigned → pending_schedule → not_started；全部活动分项完成才为 completed，无活动分项仍为 unassigned。只扩展读取派生状态，不修改任务状态、数据库表、权限和事务，无需迁移。

资产父行按汇总提供完善信息、分配制作人、设置排期及选择分项开工入口；父资产仅圈定分组，操作必须进入详情或工作区明确选择实际分项。分项操作列按当前阶段优先显示完善信息、分配制作人、设置排期、确认开工，保留有权使用的辅助操作。完善信息复用原分项编辑表单；按钮继续取 allowedActions 与平台权限交集，排期继续复用项目管理范围、活动目标和原任务排期 API。


### 2026-10-08 资产开工入口须先有完整排期

资产父级列表 SQL 的可开工分项统计、详情分项 allowedActions 与前端开工按钮均要求任务仍为 not_started 且 expectedStartTime/expectedEndTime 齐全；权限、有效制作人和稳定分项名称等原门禁保持不变。缺少任一时间时优先显示设置排期，不显示确认开工；完整排期后显示确认开工，可保留调整排期。父资产仅在有已排期可开工分项时显示选择分项开工；混合状态只允许选择其中合格分项。表格、卡片、类型看板、资产详情及排期快捷操作复用同一判定，不因当前日期到达而自动开工。读取派生条件与已有开工服务 SG_TASK_SCHEDULE_REQUIRED 门禁对齐，无数据库迁移。


### 2026-10-08 资产树表允许直接选择制作分项

按用户确认，替代此前“子分项不可选择”的前端限制。继续使用 Element Plus selection 列、稳定父子 row-key、tree-props.checkStrictly=true 和公开选择 API；父资产与制作分项独立勾选，表头全选覆盖当前页可操作父资产及已懒加载的可操作分项，不额外拉取未展开分支、不隐式勾选后来加载的分项。资产操作与分项操作分开计数，批量删除资产仅使用父资产 ID，不读取分项选择；仅选择分项时不显示整资产删除按钮。

分项可选性取项目管理范围、活动实体、分项 allowedActions 与各操作平台权限；可批量操作的分项可直接进入既有分项工作区，携带明确分项 ID 预选，抽屉重读详情并重新核对权限。筛选、分页、项目、视图切换清理分项选择；后台刷新保留仍有效分项，剔除移除、归档和失去操作权限的分项。无后端 API、表结构和批量写事务变更。


### 2026-10-08 资产分项批量操作交互

批量抽屉先选择操作，再勾选符合条件的制作分项，底部统一进入填写确认。操作类型显示符合条件的数量，默认隐藏不适用分项，可展开查看禁用原因。列表明确勾选分项时，抽屉只加载该选择范围；选择与操作均明确时直接进入填写，返回选择保留勾选。保存仍使用既有权限、锁版本与失败停止策略，最多 100 项，不自动开工。


### 2026-10-08 开工与制作资料快捷交互

父资产开工入口使用专用抽屉，重读当前资产与分项动作。仅一个合格分项时直接进入确认，多项不默认勾选；其他分项按需展示不可开工原因。管理人明确确认制作条件后，逐项调用原开工接口并携带任务、资产、分项三份锁；失败停止后续项并保留结果，不直接重发，不提供整资产开工。单项资料调整直接进入编辑抽屉，仅发送实际变更字段，清空非空内容需确认；参考资料仍追加，批量调整保留字段选择和核对步骤。按用户最新要求，列表分项全部可用操作直接显示为按钮，不收进“更多”菜单；保持阶段主操作优先、紧凑间距和自动换行。无新增后端接口或数据库迁移。


### 2026-10-08 制作分项参考资料回显

资产详情的分项卡片通过既有鉴权任务详情接口读取制作要求、referenceDescription 与 referenceFiles，按任务 ID 和锁版本刷新，切换任务或卸载时取消请求并隔离迟到响应。资产任务详情同步展示分项参考说明与附件；读取仅依赖 task:query 和服务端项目数据范围，不要求管理或编辑权限。预览下载复用 ReviewReferenceFiles 与任务参考附件鉴权下载，不增加公开文件地址或扩大权限。加载失败不显示为无资料，提供重试。


### 2026-10-08 资产制作人任务入口

资产分项 allowedActions 增加 task.work，与镜头制作人入口对齐：项目可写且存储就绪、资产和分项活动、分项名称齐备、当前用户为有效受派 creator，并有 task:query 与 version:add 权限，任务处于 in_progress/revision/pending_review 时返回。前端分别显示去做任务、去修改、追加审核文件，复用任务详情抽屉；人员泳道及甘特同步复用分项动作。此入口只导航，实际提交与失败重试仍由原任务和版本接口复核身份、状态及版本；不允许制作人自行开工，不扩大管理权限，无迁移。


### 2026-10-08 资产待审核入口

父资产存在 reviewing 分项时向具备审核与查询权限的管理人优先展示审核入口；点击重读活动分项 allowedActions，单个合格分项直达审核单，多个先选择。分项 task.review 对齐镜头 version:review、version:query、reviewList:query 交集，不把 note:add 作为查看审核入口的额外条件；实际反馈、审核写入仍由原接口独立授权。版本详情的 autoReviewList.reviewListId 为审核目标，必须核对版本 taskId，不以 versionId 替代审核单。待审核与待开工混合时，开工明确标注选择分项开工及数量，仅作用于合格待开工分项。无新接口或迁移。

### 2026-10-08 资产混合分项状态展示

- 制作分项状态取自身任务；审核退回只影响所审核任务，不向同资产其他分项传播。
- 父资产 `assetStatus` 保留服务端优先级聚合语义，树表及资产卡片不再单独展示聚合状态标签，仅保留完成进度和分项状态数量。列表、卡片和详情展示已完成数量及分项状态计数，子项仍显示自身状态。
- 状态筛选按活动且未删除分项的状态计数匹配，任一分项命中即返回父资产（包含已完成筛选）；无活动分项的资产仍可通过待分配筛选找到。筛选在数据库分页前执行，父资产只返回一次，计数与展开分项保持完整；分项操作继续由自身任务状态、权限和 `allowedActions` 门禁。

资产树表展开行遵循已应用的分项状态筛选，仅渲染匹配的活动分项；切换或清空筛选使旧缓存与迟到响应失效，隐藏分项不参与树表全选。父资产数量、完成进度和状态计数仍为资产整体汇总，资产详情保留完整分项；此规则替代之前展开始终展示全部分项的约定。

父资产阶段入口遵循已应用的分项状态筛选：完善信息对应 pending_info、分配对应 unassigned、设置排期对应 pending_schedule、开工对应 not_started、审核对应 reviewing；全部状态保留各合法入口，详情与编辑等资产操作不受此限制。父资产批量工作区按当前状态限定候选分项，“显示不可操作分项”也不得恢复被状态筛选排除的分项；有状态筛选的批量分配通过分项工作区明确选择后提交。


### 2026-10-09 NAS 项目目录冲突与人工重新检查

项目初始化及项目级 reconcile_directory 不再合并已有无主目录。Worker 在事务外 NAS I/O 中，为本次新建的项目目录独占写入 `.shot-grid-project-owner`；标记使用项目 ID、冻结路径及存储绑定创建时间的 SHA-256 作为归属身份，不随操作重试变化。已有目录仅在标记完全一致时允许修复初始目录树；缺失、空白或不同标记均以 `SG_STORAGE_PROJECT_DIRECTORY_CONFLICT` 终止，不自动重试、不覆盖、不清空、不自动接管空目录。检查与 mkdir 竞争失败时仍须验证归属。创建目录后、标记写入前进程中断会失败关闭，须人工处理，不按空目录推断归属。

项目存储面板展示冻结目标路径、复制路径、手动备份或重命名提示及“重新检查并初始化”。复用现有项目重试权限、原因、lockVersion、幂等与审计，新增 reconcile_directory 记录并由原 Leader Worker 执行；重新检查不代表即时成功，需刷新存储状态确认。数据库创建受理与 NAS 初始化成功须明确区分。历史未标记目录不自动补标记；已就绪项目的普通动态目录操作保持原行为，项目级重新初始化仍需人工核对旧目录。不增加 API、数据库表字段或迁移，不提供强制覆盖或自动备份。


### 2026-10-09 审核依据资料表格

审核详情按项目资料、资产或镜头信息、制作要求三组展示。资产或镜头依据沿用版本详情 productionTarget；项目资料和任务参考说明、附件复用具备 task:query 权限的任务详情接口及原鉴权下载，不扩大权限。请求核对 taskId/projectId，并在切换目标、权限变化和卸载时取消请求、隔离迟到响应。加载中、失败、无权限与空资料分别显示，失败可重试。资料反映当前项目与任务内容，不冒充版本提交时快照；本版变化继续以版本修改说明为准。


### 2026-10-09 制作分项停用入口

资产详情暂不展示分项归档/停用入口，同时隐藏整个“分项管理”区域；可删除分项仍沿用删除入口。保留后端归档 API、权限、版本锁、原因校验和历史数据，不改变后端生命周期语义。正常完成的分项无需停用。


### 2026-10-09 项目创建前 NAS 路径检查

扩展原 POST /shot-grid/storage-roots/{storageRootId}/project-path-preview，复用登录、project:add 权限及平台可选健康根目录契约，无新权限或迁移。请求增加 checkNas（默认 false）；响应保留 pathConflict 表示平台数据库占用，增加 nasPathStatus（not_checked/available/exists/unavailable）和安全 nasCheckMessage。普通输入预览仍只计算路径并查数据库，点击创建或重新检查才查真实 NAS。仅使用服务端已配置根目录与规范化项目名推导路径，释放只读数据库事务后在线程中读取；复用 UNC 映射、CIFS 校验、路径范围和符号链接/重解析点检查。超时停止等待，拒绝把无权限、网络故障或同名文件当成可用路径；不创建、覆盖、删除目录或写归属标记。

创建窗口每次提交均重新检查，不复用缓存的可用结果；检查通过才上传附件并提交创建。冲突或不可用时保留全部表单内容，展示完整路径、复制路径和重新检查入口；重新检查成功不自动创建，须继续点击创建。变更项目名或根目录使旧检查失效，关闭/卸载隔离迟到响应。预检查不预留目录，创建事务的数据库唯一性和后台 Worker 目录归属校验仍负责处理检查后的竞争；不自动覆盖既有目录。


### 2026-10-09 镜头导入错误行定位

镜头 Excel 预览在错误数量旁提供查看错误，并可切换只看错误行。诊断表使用 ElTable 跨工作表汇总不可导入行，展示工作表名称、原 Excel 行号及错误原因，方便回到源文件修正；Excel 行号仅用于诊断，不恢复主预览的物理行列。切换诊断视图保留原预览表和有效行选择，正式导入仍按 sheetName + rowNumber 提交已选有效行。重新预览或更换文件重置诊断视图，过期预览响应不得覆盖新文件结果。无接口或数据库变更。

### 2026-10-10 项目多管理人能力核对

同一项目允许多个活动 `director` 成员。创建项目通过 `directorUserIds` 指定，创建后沿用成员新增、编辑接口的 `projectRole: "director"` 设置，不增加接口或数据库迁移。各管理人的实际操作仍受平台接口权限、项目范围和资源状态约束。降级或移除最后一名管理人返回 `SG_LAST_DIRECTOR_REQUIRED`；仍负责活动任务的制作人员改为管理人返回 `SG_MEMBER_ROLE_TASK_CONFLICT`，须先完成改派。成员区域明确提示可设置多名管理人。


### 2026-10-12 项目成员多角色

- 同一成员可同时具有 `director` 与 `creator`；`sg_project_member_role(project_id, user_id, project_role)` 是唯一授权事实来源，`sg_project_member.project_role` 仅为兼容投影（director 优先），不得用于权限、制作人筛选或平台角色依赖判断。
- 新增、恢复、编辑和项目初始成员使用非空 `projectRoles` 数组；兼容旧 `projectRole` 单值请求，两者同时传入拒绝。响应增加 `projectRoles`，项目身份增加 `myProjectRoles`。筛选按“包含角色”处理，不能连接产生重复成员或分页总数膨胀。
- 增加管理身份不影响制作任务；仅撤销 creator 时检查活动任务。撤销 director 或移除成员必须在项目锁内至少保留一名活动管理人。平台受管角色按所有活动项目的角色并集增量同步，原有来源标记、数据范围、缓存失效与审计边界保持。
- 双角色同时有管理和制作能力，但提交版本/重试仍只能操作本人受派任务；拥有跨项目范围也必须保留真实活动成员角色，无成员身份不能伪造 creator。
- PostgreSQL 新迁移 `20261012_37` 接续 `20260930_36`，回填全部旧成员（含已移除）；存在多角色或缺失角色时禁止降级。发布须先备份、停止旧版写服务、升级数据库并同时更新前后端；不允许新旧写服务混跑。


### 2026-10-12 项目创建者保护

- `sg_project.creator_user_id` 固定保存创建者用户 ID；创建项目时自动加入创建者并授予 director，与请求指定的初始成员角色取并集。审计 create_by 保持原语义，运行时不按账号名称推断身份，不增加绕过权限或数据范围的通道。
- 成员响应增加 `isProjectCreator`；查询按创建者、管理人、加入时间及用户 ID 排序。概览和完整成员列表共用组件，创建者显示标识、隐藏移除，编辑时 director 不可取消，仍可增减 creator（撤销 creator 继续受活动任务约束）。
- 后端新增、恢复、编辑与移除均在原项目协调锁内检查；移除创建者或提交缺少 director 的角色集合返回 409 `SG_PROJECT_CREATOR_PROTECTED`，跨项目管理员也不能绕过。未提供转交接口；创建者身份不可由普通项目编辑修改。
- PostgreSQL 迁移 `20261012_38` 接续 37：按创建账号和创建时成员记录匹配唯一历史用户；无法确认则保留空值，不猜测或授予权限。已确认创建者若被移除或缺少 director 则拒绝迁移并回滚，需先核对。降级仅移除身份字段，保留成员及角色，降级后不再有创建者保护。


### 2026-10-13 镜头与资产强制永久删除

- 沿用 `shotgrid:shot:forceDelete`、`shotgrid:asset:forceDelete` 独立权限和原 batch-force-delete 接口，不新增使用者选项。列表当前行的普通删除之后显示强删，无需选择复选框；资产只删除父资产及其全部制作分项。弹窗使用 Element Plus Form 显式校验原因，保持 `lock-scroll=false`，避免本地 Chrome 滚动条引发布局抖动。
- 登录、动作权限、项目 director/全部范围、生命周期、目标归属、lockVersion 和项目协调锁仍生效；强删允许目录未就绪，禁止目录迁移。普通删除规则不变。
- 同一数据库事务冻结独占 NAS/平台文件清单、建立 `sg_target_purge` 与路径占用、物理删除目标业务图及历史、写独立操作审计。包括已归档或逻辑删除的资产分项；共享审核单只移除目标内容，空审核单删除；其他镜头的编号和文件不变。其他镜头的资产需求保留来源并解除匹配。仍被其他业务引用的文件保留，归属不明确或在保留期的文件拒绝清理。
- 目录、版本发布、媒体、最终交付有执行中的 I/O 时拒绝本次删除，租约过期也不代表 I/O 已停止。这四种 Worker 禁止自动接管过期执行态；需管理员确认旧进程与 I/O 全部退出后按精确任务人工恢复，不能仅按租约时间重置。
- Leader 目录调度链处理目标清理：短事务领取、事务外 NAS I/O、owner/attempt/有效租约门禁回写。失败保留路径占用；failed/retry_wait 可授权重试。processing 过期不自动接管，前端提示联系管理员处理。
- PostgreSQL `20261013_40` 接续 39，初始化 SQL 同步；身份写入触发器覆盖创建、导入、改名与重编号。原冻结目录及当前同号/同名身份一直占用到全部清理成功，届时允许新 ID 重建并重新上传同名文件。强删服务检查迁移门禁，未升级返回 `SG_TARGET_PURGE_UPGRADE_REQUIRED`。不承诺 MySQL 支持。
- 状态接口 GET `/shot-grid/projects/{projectId}/target-purges`，必填 `targetKind`，支持 `purgeId/unfinishedOnly/pageNum/pageSize`；POST `/{purgeId}/retry` 使用同项目、同实体强删权限。公开响应不含实际根路径/文件清单。列表加载、详情删除返回和刷新恢复清理状态；清理中同编号不可复用。
- 升级必须先停止并排空全部旧 Worker，再执行 40 并启动全部新 Worker；严禁旧版本与新版本混跑。升级不执行历史已逻辑删除目标的追溯物理清理。迁移回退不会恢复已删除业务，存在未完成清理时拒绝降级。
- 当前仅实现并执行定向测试；业务库尚未执行 40，真实 NAS 删除—同号重建—同名上传闭环未验收，不能视为生产启用完成。详见 `docs/superpowers/plans/2026-10-13-force-delete-permanent-verification.md`。


### 2026-10-13 Windows 永久清理修复

Windows 不得直接绕过 `rmtree.avoids_symlink_attacks` 检查。Windows 分支从卷/UNC共享根开始以 GENERIC_READ 和仅共享读锁住全部祖先目录，OPEN_REPARSE_POINT 打开并按句柄检查重解析点；递归期间持有父目录句柄，通过 SetFileInformationByHandle 标记精确句柄删除。无法获得句柄、文件被写入占用、重解析点或权限不足均失败，不降级无保护递归。Linux 沿用原安全 rmtree/CIFS 门禁。仅 FILE_READ_ATTRIBUTES 不足以阻止重命名，禁止替换 GENERIC_READ。

镜头、资产导入遇到 `ck_sg_target_purge_reserved` 应明确返回 `SG_TARGET_PURGE_PATH_RESERVED` 和清理后重新预览提示，不折叠为普通数据库冲突。真实项目16原失败队列1、2已恢复成功且占用为0；只验证这两个目录和独占文件清理，不代表同号重新上传完整E2E已完成。


### 2026-10-14 参考文件在线预览

项目资料、镜头与任务参考附件统一复用 ReviewReferenceFiles：点击图标或文件名按原鉴权下载接口读取后在浏览器内预览，保留下载。图片、MP4/MOV 使用带明确 MIME 的临时 Blob 地址，PDF 通过本地 PDF.js Worker 按页渲染到 canvas，避免内嵌浏览器缺少 PDF 插件时空白；DOCX 展示净化后的正文及内嵌图片（隔离 iframe、禁止脚本和外部资源），TXT 支持 UTF-8/GB18030，XLSX 使用 ElTable 展示工作表文字与已保存公式结果（每表最多 1000 行、100 列），PPTX 提供逐页文字预览。Office 内容预览不承诺原始分页、图表、动画或精确版式；旧 DOC/XLS/PPT 提示转换或下载，不调用外部在线 Office 服务。关闭、切换文件及卸载须取消请求、隔离迟到响应并释放对象 URL。

基座对齐：继续沿用已有项目/任务/镜头查询权限、项目数据范围、精确业务引用及平台文件 ACL；任务详情项目 ID 位于 detail.project.project_id，任务关联镜头附件下载必须按该嵌套结构访问。下载返回 JSON 错误时不得当作媒体 Blob 播放。无数据库字段、迁移、公开文件地址或权限扩展。


### 2026-10-26 重新审核（PostgreSQL 41，尚未部署）

- 镜头任务与资产制作分项共用 `POST /shot-grid/versions/{versionId}/reopen-review`；权限为 `shotgrid:version:reopen` 与 `shotgrid:version:review` 交集，并锁内复核有效 director/全部范围。权限种子不自动给角色授权。已完成/归档项目、非活动或删除目标、无效制作人、非最新最终版本、未决提交或正在执行的最终交付均拒绝。
- 命令携带版本 lockVersion、taskLockVersion、reviewCycle、必填原因与 X-Idempotency-Key；项目→任务→版本→审核单/交付短事务锁顺序，原 final/completed/completed 转 pending_review/pending_review/active。只操作目标任务；资产父状态仍派生聚合。事务写 reopen 审核历史、周期和审计，提交后实时通知。原通过与已解决问题不改写；新问题绑定新周期，正式退回才对制作人发布。
- sg_review_cycle 保存周期，sg_version.review_cycle 指向当前周期；版本创建建立周期1，通过/退回关闭周期，reopen追加新周期。草稿创建携带 reviewCycle（兼容默认1），旧周期请求拒绝。重新审核期间不允许追加候选，提交预检/受理/重试/落库共用校验，退回后提交下一版本。
- sg_final_delivery 同时承担 publish/revoke Outbox，按 version_id+review_cycle+operation 唯一；validity_status 与 delivery_status 分离。重开立即使原交付 revoked，pending 发布取消，历史 published/failed 保留；新增 revoke 事件异步同步。发布中一律拒绝重开，租约过期不接管。
- 每次通过写 `FINAL/T{taskId}-V{versionNo:03d}-R{cycle:03d}/` 不可变文件及 FINAL.json；任务级 `FINAL/CURRENT-{taskId}.json` 是可原子替换的有效清单，避免资产多个分项共享目录时互相覆盖。generation 使用交付事件ID，拒绝低代次覆盖，撤销写 valid=false。历史目录不是当前有效终稿依据。
- 同任务交付按事件顺序执行：前序有效发布或撤销处于 pending/publishing/failed 时后序不执行。失败撤销可从当前版本重试，跨版本展示未完成撤销状态。Worker保留短事务、事务外I/O、心跳、owner+attempt fencing及软超时收敛；后台清单同步不假装数据库与NAS原子一致。
- PostgreSQL 迁移 20261026_41 回填首周期、扩展约束和权限；新库初始化SQL同步。存在重新审核或新目录交付记录时拒绝降级。永久清理图包含审核周期。未改 MySQL 承诺，未在业务库执行迁移。


接口响应增加 reviewCycle、canReopenReview、reopenBlockedReason、taskLockVersion；版本详情和审核上下文增加 finalDeliveryHistory。交付响应包括 operation、validityStatus、revocationStatus；不得仅凭 deliveryStatus=published 显示当前终稿。历史动作增加 reopen；普通 review-actions 不接受 reopen，必须调用专用入口。

前端入口覆盖镜头列表/任务详情、资产分项列表/详情、版本详情和已完成审核详情。共享 ReopenReviewButton 使用 ElForm/ElFormItem 与显式按钮校验原因，冻结上下文锁号；禁止并发提交，未知结果同负载重用幂等键，409要求刷新。进入原审核单后沿用草稿、参考附件、批注和退回流程。权限不足不显示入口，最终资格以服务端为准。

上线需先备份并执行迁移，再发布应用，显式给受管管理角色配置重新审核权限；本次代码实施不包含授权、提交、推送或部署。历史NAS文件不搬移、不删除，外部复制文件无法自动召回。数据库撤销与清单同步存在时间差，使用者必须查看 CURRENT-{taskId}.json 和平台当前有效状态。

### 重新审核定向验证记录（2026-10-26）

- 后端：在后端目录设置 `SHOT_GRID_RUN_PG_TESTS=1`，使用 `.venv/Scripts/python.exe -m pytest -q` 运行 `tests/module_shot_grid/` 下的 `test_review_reopen_pg.py`、`test_review_service.py`、`test_review_dao.py`、`test_review_vo.py`、`test_review_router.py`、`test_final_delivery_path_adapter.py`、`test_final_delivery_worker_service.py`、`test_task_dao.py`、`test_task_service.py`、`test_review_all_candidates_pg.py`：**275 通过、12 跳过**。跳过为既有参数化测试中不适用的编辑/删除组合。
- 新增 PostgreSQL 集成用例共 9 项，使用自动创建并销毁的隔离数据库；覆盖镜头/资产分项、幂等与并发、权限及过期版本、执行中交付阻断、审核轮次与后续制作版本、事务回滚、旧轮次迟到草稿、迁移升降级保护。NAS 测试使用本地临时目录，不代表生产 SMB 验收。
- 前端：`node node_modules/vitest/vitest.mjs run` 运行 `reopenReview.spec.js`、`reviewViews.spec.js`、`versionReviewSummary.spec.js`、`versionHistoryPanel.spec.js`、`assetViews.spec.js`：**167 通过**；新增资产入口模式测试 2 项通过，既有 `assetReviewEntry.spec.js` 4 项通过，合计 **173 项通过**。
- 扩展运行 `taskViews.spec.js`：42 通过、4 失败。用原始 HEAD 任务页源码通过独立 Vite alias 再运行，仍为相同 4 项失败：工作台标签、制作人任务附件区、未排期开工、取消/失败排期。记录为既有基线问题，不声明该套件全部通过。
- 改动 Python 文件 Ruff 检查通过，前端改动文件 ESLint 检查通过；`npm.cmd run build:prod` 通过，仍有大于 500 kB 的既有分包警告。
- 未提交、未推送、未部署，未对业务数据库执行迁移。发布时需执行 PostgreSQL `20261026_41`，并由平台管理员显式配置 `shotgrid:version:reopen`；未默认扩大已有角色权限。
- 尚未执行真实登录全链路 E2E、生产 NAS 发布/撤销及多 Worker 现场验收；上述结果仅代表定向单元、组件、隔离 PostgreSQL 集成和构建验证。


### 重新审核二轮代码审查（2026-10-26）

- 修复：旧版撤销清单失败、当前版本发布仍为 pending 时，按钮虽然显示但处理函数提前返回。重试处理现同时接纳 deliveryStatus=failed 或 revocationStatus=failed，并复核重试权限。
- 修复：重新审核表单原先在异步 validate 完成后才置 busy，快速连续点击可进入两次提交；校验期间切换版本也可能使用失效上下文。现从校验开始防重复，并在校验后检查 generation 和权限，再使用校验前冻结的上下文。
- 定向前端验证：reopenReview.spec.js 与 reviewViews.spec.js 共 30 项通过，包括上述两个回归场景与旧版本迟到提交隔离；对应文件 ESLint 通过。
- 定向后端验证：SHOT_GRID_RUN_PG_TESTS=1，test_review_reopen_pg.py、test_final_delivery_path_adapter.py、test_final_delivery_worker_service.py 共 23 项通过。其中新增缺少任一权限的管理人拒绝、持两个权限的制作人拒绝、Worker 领取与重开并发测试。采用隔离 PostgreSQL 与本地临时目录；未访问业务数据库或真实 NAS。
- 复查确认：服务端权限交集与项目角色门禁、项目协调锁及状态复核、旧审批保留/新增轮次、旧交付失效/撤销顺序和失败重试已有定向证据。本轮未改后端业务逻辑和数据库迁移，也未重复全量构建；不代表真实登录 E2E 或生产 NAS 验收。
- 未提交、未推送、未部署。


### 2026-10-26 重新审核迁移兼容修复

应用启动的 Base.metadata.create_all 可能在 40 版数据库提前创建 sg_review_cycle。41 迁移在事务内锁表并核对字段类型、长度、时间精度、空值、默认值、主键、外键和检查约束；仅接纳结构一致的空表，保留该表并正常回填周期。不通过 DROP TABLE 或 stamp 绕过升级；已有历史数据或结构不一致时明确拒绝。新增隔离 PostgreSQL 用例覆盖启动预建空表、结构漂移和已有数据，加上迁移升降级保护共 4 项通过。用户本地业务库仅做只读核对，修复后仍需停止后端并手动重试升级；本次修复尚未提交或部署。

### 2026-10-26 旧最终交付重试兼容

旧资产分项曾共用 FINAL/FINAL.json。对仍有效但因 SG_FINAL_MANIFEST_CONFLICT 失败的旧 publish 记录，原重试 API 在锁内校验旧路径后转到任务、版本、审核周期独立目录，记录旧新路径审计；旧 NAS 文件和清单保持不变。已采用独立目录的冲突不自动覆盖，revoke 也不改路径。无新增 API 或数据库迁移。


### 2026-10-26 NAS 文件夹本机打开

镜头表格和资产制作分项共用 NasFolderMenu。先读取鉴权版本详情并核对项目/任务/版本，单目录直接申请短时签名凭证并唤起工具，多目录才弹出选择。正常发起打开后不显示浮动提示；右键“安装／打开帮助”提供安装/更新、重试和复制，失败时显示错误及帮助。网页不推断安装状态或打开成功。

- 新增 POST /shot-grid/versions/{version_id}/nas-open-ticket，body 为 {projectId, taskId, fileId}，不接受客户端 UNC。沿用登录认证、shotgrid:version:query 和版本详情项目/任务可见性；服务端再次确认文件归属与安全目录。响应 data 为 {folder, uri, expiresIn: 60}，Cache-Control: no-store。
- 新增 GET /shot-grid/nas-opener/public-key，同样鉴权及权限控制，只返回 publicKeyXml。网页将公钥绑定到静态安装模板后下载；直接下载未绑定模板不能安装。
- 独立 RSA 私钥由 SHOT_GRID_NAS_SIGNING_KEY_FILE 指定，缺失失败关闭，不使用 JWT/传输密钥，不自动生成。PKCS1v15 + SHA256 对固定用途 SGNAS1、签发/过期时间、随机 nonce、完整目录签名。协议为 shotgrid-nas://open-v1/<payload>.<signature>。工具只信任安装时公钥，拒绝旧无签名协议、篡改、过期、错误用途、危险路径；有效期60秒，最多容忍签发时间超前5秒。本机同一用户以原子文件创建阻止凭证重放。
- 工具只打开已存在的公司 NAS 目录，使用当前 Windows/NAS ACL；正常请求直接打开，不再弹出目录确认。公钥轮换后需升级工具；离线验签无法立即撤销已签发凭证，最长60秒有效窗口。无数据库迁移、无新增角色权限。
- 详见 docs/NAS文件夹本机打开.md；本地验收不等于生产后端部署验收。


### NAS 打开入口扩展（2026-10-26）

项目存储（含文件中心嵌入面板）、文件中心正式文件、自动审核单版本行，以及任务/审核/版本详情共用的 VersionDetailCard，在原复制路径或查看审核按钮后增加 NasOpenButton。项目目录打开自身，文件入口绑定 fileId，只打开该文件父目录；审核版本行无唯一目录时选择。人工批量审核单本身没有唯一版本，需进入详情选择具体版本文件。新建项目的预览路径尚未形成项目绑定，不提供打开入口。

新增 POST /shot-grid/projects/{projectId}/nas-open-ticket：登录 + shotgrid:storage:path + ProjectAccessDependency；重新读取数据库项目存储快照，仅 ready 状态可签发，拒绝客户端指定路径，返回原签名协议及 no-store。公钥接口允许 version:query 或 storage:path，业务签名接口仍分别校验原权限；版本文件入口不扩大文件/版本可见范围。沿用现有密钥、本机工具和协议，无迁移。新按钮只在使用时挂载帮助组件，切换目标取消旧请求；正常发起不弹浮动卡。尚未部署。

### 2026-10-30 镜头先分配后完善

首次分配的任务要求快照允许为空，改派不覆盖任务补充要求。任务详情继续以 `shotProduction` 展示镜头最新制作信息，补齐后刷新即可显示；不将补充后的镜头描述回填覆盖独立任务要求。单个、批量分配复用原事务和审计；分配不自动开工或创建 NAS 目录。

### 2026-10-27 项目工作区与侧边栏筛选

- 登录默认进入授权项目列表；所有项目仅指当前账号可访问的项目。选定项目后，镜头、资产、工作台、审核和文件页面固定该项目，切换统一返回项目列表。现有会话 Pinia 保存当前项目及筛选，导航携带 projectId；退出/切换项目清空筛选，旧请求取消或隔离，不回退其他项目。
- 镜头侧边栏按集展开场次，资产按 Character/Environment/Prop 分类；制作人与预期制作周期使用 Element Plus Form 按钮校验后应用，复用现有鉴权选项接口。失败与空选项分别展示，可重试。
- 新增可选 productionFrom/productionTo 日期筛选，含首尾日，以任务 expectedStartTime/expectedEndTime 与日期区间有交集为准；未排期任务不匹配，倒置日期返回校验错误。镜头、资产、本人任务、工作台审核/提交记录及排期查询在数据库分页前筛选。资产的负责人和周期必须由同一个活动未删除分项任务同时满足。
- 本人任务新增可选 projectId/assigneeUserId，均与服务端本人及活动成员范围取交集，绝不扩大为他人任务。审核、提交查询保留原范围与权限。复用原 Controller → Service → DAO、响应与参数绑定，无表结构、迁移或新权限。
- 本次只调整现有业务文件，不新增业务目录；运行数据目录允许生成。


本轮验证记录（2026-10-27）：

- 后端在项目 `.venv`、真实本地 PostgreSQL 下执行 `SHOT_GRID_RUN_PG_TESTS=1 python -m pytest -q`，指定 `test_task_dao.py`、`test_shot_crud_dao.py`、`test_asset_crud_dao.py`、`test_review_dao.py`、`test_task_vo.py`、`test_review_vo.py`、`test_task_schedule_dao.py`、`test_task_schedule_vo.py`、`test_project_access_dependency.py`、`test_project_access_service.py`，123 项通过。日期边界使用只读 VALUES 查询验证，未写业务测试数据。
- 前端执行 `vitest run`，指定 sessionStore、routerGuard、routeRegistry、fileCenterView、mySubmissionsPanel、reviewViews、scheduleStore、scheduleBoard 八个单元测试文件，76 项通过；镜头/资产侧边栏筛选参数和项目存储状态另有 3 项定向测试通过。
- 扩展执行 shotViews、assetViews、taskViews 时最初为 249 通过、9 失败。其中项目存储状态用例因当前项目详情被请求两次，已调整模拟响应并单独复测通过；剩余 8 项涉及开工表单、任务详情及标签断言，尚未通过，不能将本轮描述为全部回归通过。
- 改动范围 ESLint、Ruff check 通过；`vite build --mode production` 成功，仍有既有大包警告。后端重启后 OpenAPI 已包含 productionFrom/productionTo 与工作台 projectId/assigneeUserId，前端及验证码接口返回 200。
- 未执行完整浏览器 E2E；此前浏览器自动化访问被拒绝，本轮使用组件交互测试。当前工作目录缺少 `.git` 元数据，无法执行有效的 `git diff --check` 或提供 Git 差异结论。


### 2026-10-28 镜头表格逐列编辑

- 默认基础列固定为镜头预览、镜头号、场次、时长、制作内容、计划时间、制作人、镜头状态。表头“添加列”选择已有镜头参数、台词、音效、色调、参考内容及备注，不新增任意自定义字段。展示偏好继续按账号保存；业务值不存入浏览器缓存。
- 取消独立操作列。基础信息通过单元格锚定的 Element Plus Popover/Form 编辑，读取最新详情后保留完整字段、附件及资产快照并提交 lockVersion。制作人复用分配/改派，计划时间复用排期，制作中信息修改复用原制作调整事务；状态菜单只暴露原业务动作，不提供任意写状态接口。详情、履历及删除入口保留在预览与更多菜单中。
- 制作人与预期制作周期表头筛选和侧边栏共用会话 Store；镜头页面监听变更重新查询，不因同项目筛选而重建整页。状态多选新增兼容查询参数 shotStatuses（逗号分隔的既有状态）；未知状态拒绝，多个值取并集，与旧 shotStatus 及项目/场次/制作人/日期条件取交集，在数据库分页前生效。
- 兼容扩展原 PUT /shot-grid/projects/{projectId}/shots/{shotId}：允许无冻结目录、无任何目录操作记录、无已开工任务/版本/提交记录的镜头修改 sceneId/shotNo。锁内复核活动项目与目标场次、同项目范围、制作状态、lockVersion 和编号唯一性；更新 sceneId/episodeId/shotNo/sortOrder，保持 shotId、任务、附件和资产关联。只递增镜头锁版本，审计修改前后身份。不重排其他镜头，不迁移或改写已有 NAS 目录；目录冻结或已开工继续拒绝。
- 沿用登录、shotgrid:shot:edit、项目 director/全部范围、项目协调锁、统一异常和响应；增加 allowedActions 中的 shot.editIdentity 提示能力，不增加权限码或绕过服务端校验。无表结构和迁移变更，本次仅承诺 PostgreSQL。编号上限与创建一致，为 214748364，保证排序键乘 10 不溢出。


本轮验证记录（2026-10-28）：

- 前端定向 ESLint 通过：ShotListView、ShotFormDialog、BatchShotStartDialog、useShotTablePresentation、AppLayout 及对应变更测试。
- `node node_modules/vitest/vitest.mjs run tests/unit/shotViews.spec.js tests/unit/shotTablePresentation.spec.js tests/unit/shotApi.spec.js tests/unit/pendingShotInfo.spec.js tests/unit/formPolicy.spec.js tests/unit/sessionStore.spec.js --reporter=dot`：6 个文件、125 项通过。覆盖表头顺序、无操作列、字段校验与保存、失败保留输入、取消重开、错误归属隔离、制作人入口、筛选联动以及既有镜头工作流。旧操作栏断言已改为通过真实菜单/单元格入口测试。
- 后端变更文件及测试的 Ruff 检查、格式检查通过；`.venv/Scripts/python.exe -m pytest tests/module_shot_grid/test_shot_crud_service.py tests/module_shot_grid/test_shot_crud_vo.py tests/module_shot_grid/test_shot_crud_dao.py tests/module_shot_grid/test_shot_crud_router.py -q`：134 项通过。
- 当前环境没有可直接调用的 npm.cmd，使用等价入口 `node node_modules/vite/bin/vite.js build --mode production` 构建通过；仍存在超过 500 kB 的分包警告，没有提高告警阈值。
- 经 5174 前端代理登录，使用真实 PostgreSQL 演示项目验证改号、换场次、时长写入、同一 shotId/关联保留、旧 lockVersion 409、同场编号冲突 409、多状态分页筛选、非法状态 422 和已开工编辑 409。演示镜头已恢复原编号、场次、时长及其他字段；审计与递增锁版本保留。恢复前快照位于 output/local-runtime/shot-table-demo-before.json。
- 已有源码备份位于 output/local-runtime/shot-table-before-20261028.zip；未新增业务文件夹。当前目录无 .git，不能执行有效的 git diff --check 或生成 Git 提交。未执行完整浏览器 E2E，也未把本次结果扩展为全项目测试通过。


### 2026-10-29 镜头表格尺寸与连续浏览

- 取代此前镜头列表默认每页 10 条及分页控件的展示约定：表格和故事板连续浏览，后台仍使用原鉴权分页接口，单次请求 100 条，滚动继续追加；无用户可见的每页条数或翻页上限。追加失败保留已有行和选择，显示重试；筛选、项目切换及卸载取消请求并隔离迟到响应。后台状态刷新重新读取已加载范围，不将列表缩回首批。手动排序仍需显式进入排序模式并按原门禁加载完整场次。
- 表格使用 ElTable 的 border、fit=false、明确列宽、header-dragend 与 max-height；制作内容默认 300 像素，整体宽度随列宽之和收起，窄屏可横向滚动。最大高度仅约束长列表，少量镜头不强制填满屏幕。通过 Element Plus Slider 统一调节行高（72–240 像素，默认 88），列宽和行高沿用按账号隔离的展示偏好，不保存业务数据。
- 场次表头增加 Element Plus Popover/Form 筛选，先选集再选场次，选项可搜索、清除、失败重试；草稿仅在校验并应用后同步顶部和侧边栏，取消不影响列表。计划时间、制作人、状态及其他编辑契约不变。
- 基座对齐：只复用 GET shots 的 pageNum/pageSize/hasNext 和原项目/集/场次接口，不新增 API、业务目录、数据字段、权限或迁移。连续追加仅勾选已加载镜头，原批量操作数量及服务端权限门禁仍有效。

验证记录（2026-10-29）：使用本机 Node 运行 `node node_modules/eslint/bin/eslint.js src/views/shot/ShotListView.vue src/views/shot/useShotTablePresentation.js tests/unit/shotViews.spec.js tests/unit/shotTablePresentation.spec.js`，退出码 0；`node node_modules/vitest/vitest.mjs run tests/unit/shotViews.spec.js tests/unit/shotTablePresentation.spec.js --reporter=dot` 为 2 个文件、112 项通过。作用域内未发现原生 submit/form/table/input/select 依赖。本地 5174 页面及修改后 Vue 模块返回 HTTP 200，代理验证码接口 code=200。这些是静态、组件与服务检查证据；本次未执行完整浏览器 E2E、全项目测试或生产构建。当前目录没有 Git 元数据，无法使用 git diff --check；已在运行目录保留改动前 ZIP 并核对修改文件无新增行末空白。


### 2026-10-29 镜头成果区首版

- 镜头管理表格行空白与缩略图打开下方成果区，单元格编辑、勾选和原详情入口继续独立。ElSplitter/ElSplitterPanel 支持上下拖动调整高度；未选镜头或收起时仍保持紧凑表格。切换项目、筛选或视图关闭旧成果上下文，不新增业务目录。
- 成果区包含成果版本、审核反馈、制作参考。默认最新轮、已选最佳候选（未选最佳时仅以首个候选预览，不替用户选定）；候选缩略图可切换，版本列表按版本号倒序并可加载更早版本。预览复用 ProtectedVersionPreview 的鉴权下载/播放票据；反馈复用 VersionHistoryPanel，增加可选 initialVersionId 以定位当前历史版本，默认调用方行为不变。参考附件与候选提示词复用原组件。
- 提交入口重新读取 task 详情并核对项目、镜头、任务关联，仍由 allowedActions、平台权限及任务阶段共同控制。返修先读取 open 问题，再挂载原 VersionSubmissionPanel；保留预检、候选上传、幂等、未完成提交恢复、问题逐项处理、NAS 发布与正式版本生成契约。上传忙碌时不允许关闭，未提交草稿关闭须确认；已受理不冒充已生成版本。待审核只可按原规则追加本轮候选。
- 基座对齐：GET 镜头详情的 taskId/task.taskId、GET 任务详情的 project.projectId 与 target.shotId/targetId、GET 版本列表/详情的 projectId/taskId/versionId 均继续沿用。镜头/任务/版本/文件/审核/问题权限分别检查，不通过镜头查询权限扩大文件读取或替他人提交。旧请求取消、代次检查、媒体卸载释放和无权限/空态/失败重试独立处理。无后端 API、数据字段、迁移或权限包变更。

验证记录（2026-10-29，成果区首版）：

- 使用本机 Node 执行 `node node_modules/eslint/bin/eslint.js src/views/shot/ShotListView.vue src/views/shot/components/ShotResultsPanel.vue src/components/version/VersionHistoryPanel.vue src/components/version/VersionSubmissionPanel.vue tests/unit/shotViews.spec.js tests/unit/shotResultsPanel.spec.js tests/unit/versionHistoryPanel.spec.js tests/unit/versionSubmissionPanel.spec.js`，退出码 0。
- `node node_modules/vitest/vitest.mjs run tests/unit/shotResultsPanel.spec.js tests/unit/versionSubmissionPanel.spec.js tests/unit/versionHistoryPanel.spec.js --reporter=dot`：3 个文件 63 项通过。追加版本 A→B→A 的迟到实时响应回归用例后，单独重跑 shotResultsPanel.spec.js，14 项通过；其余两个文件未修改，保留 50 项通过证据。
- `node node_modules/vitest/vitest.mjs run tests/unit/shotViews.spec.js -t "镜头成果|连续加载|紧凑表格|只限制最大高度" --reporter=dot`：8 项通过，100 项未选中。此前列表与历史组件整文件回归为 124 项通过；不是全项目测试。
- `node node_modules/vite/bin/vite.js build --mode production` 成功，存在已有的大 chunk 提醒，未提高警告阈值。构建后补充的请求代次及草稿状态防护已通过上述定向测试和 ESLint。
- 本地 5174 首页、ShotListView 和 ShotResultsPanel 的 Vite 模块 HTTP 200。通过真实本地登录会话只读核对镜头、任务、版本归属；审核动作、问题接口 HTTP 200，播放票据的 Range 请求返回 206、16 字节；检查后退出该会话。没有创建或修改业务记录。
- 未执行浏览器自动化、完整 E2E、真实上传提交或全量后端测试；组件测试使用 API mock，不代表完整文件发布链路验收。当前目录没有 Git 元数据，git status / git diff --check 不可用；改动前文件已保存至运行目录 ZIP。未新增业务目录。

### 2026-10-29 紧凑成果预览与本地文件夹入口（本轮契约）

- 成果区保持下方，默认占可用工作区约 25%，仍可拖动；只保留成果版本与制作参考。审核反馈和提交说明使用可单独收起、无模态遮罩的窄右侧抽屉，按当前选中版本刷新。反馈复用 VersionHistoryPanel 的可选 compactFeedback 模式，不改审核数据和既有调用方行为。
- 文件位置复用版本候选原文件的 nasPath；该字段由后端冻结 UNC 投影，不能拿 proxy/thumbnail 路径代替原文件，也不能拼接服务器本地目录。缺失路径明确提示，禁止构造演示路径。
- 兼容扩展：网页通过 shotgrid-folder 自定义协议请求已安装的 Windows 当前用户打开器，仅支持固定 NAS 服务器 192.168.10.64 的绝对 UNC 文件夹。打开器独立校验协议、编码、路径片段与目录存在性，固定调用系统 Explorer，不执行命令、文件或映射盘，不提升权限，不保存登录凭据；NAS 访问仍由 Windows 身份与共享 ACL 控制。安装/卸载脚本放在既有 public/ 目录，不新增业务目录；仅安装产物进入用户本地应用数据目录。浏览器的外部应用确认仍由用户操作。未安装时提供安装入口与复制路径，不声称网页已检测或已打开 Explorer。
- 无后端 API、数据库或业务权限变更；打开、复制路径要求现有文件下载权限且存在合法原文件 nasPath。已获用户授权接入本地打开器。

本轮验证与使用边界：

- 最终执行 `node node_modules/eslint/bin/eslint.js src/views/shot/ShotListView.vue src/views/shot/components/ShotResultsPanel.vue src/components/version/VersionHistoryPanel.vue src/utils/folderOpener.js tests/unit/shotResultsPanel.spec.js tests/unit/versionHistoryPanel.spec.js tests/unit/folderOpener.spec.js tests/unit/shotViews.spec.js`，退出码 0。
- `node node_modules/vitest/vitest.mjs run tests/unit/shotResultsPanel.spec.js tests/unit/versionHistoryPanel.spec.js tests/unit/folderOpener.spec.js --reporter=dot`：47 项通过。`node node_modules/vitest/vitest.mjs run tests/unit/shotViews.spec.js -t "镜头成果" --reporter=dot`：1 项通过、107 项未选中。初轮曾因测试替身未声明 Boolean 类型把空属性识别为字符串而失败，改为显式布尔绑定后全部定向通过。
- `powershell.exe -NoProfile -ExecutionPolicy Bypass -File shot-grid-frontend/public/shot-grid-folder-opener.ps1 -Mode Test`：2 个合法路径通过，16 个非法协议/越界路径被拒绝，无 Explorer 启动。随后按用户授权执行 `-Mode Install`，仅安装到当前用户 LocalAppData/ShotGridFolderOpener 并注册 HKCU/Software/Classes/shotgrid-folder；读取注册命令、载入已安装 EXE 并验证解码结果均通过。该检查不代表真实 NAS 打开成功。
- 前端三个修改后的 Vue 模块及打开器脚本的本地 Vite 请求 HTTP 200。未执行浏览器自动化、真实 NAS Explorer 唤起、完整 E2E、后端测试或生产构建；本次没有依赖、API 和数据库变更。
- 小屏幕成果区最小 160px，可拖动放大；右侧反馈用 Element Plus 原生 modalPenetrable，不阻挡表格点击，切换镜头保持展开并重新绑定对应任务。无 Git 元数据，不能执行 git diff --check；修改前已在运行目录保留 ZIP。
- 打开器只读打开 UNC 目录，不创建、修改或删除业务文件。其他电脑可从“文件夹帮助”下载同一脚本安装；浏览器外部应用确认无法由网页绕过。卸载用同一脚本 `-Mode Uninstall`，只移除归属本安装的当前用户协议及固定 EXE，不删业务目录。

### 2026-10-30 镜头右侧栏与反馈评论（兼容扩展）

- 删除镜头管理下方成果面板，点击镜头只打开右侧栏；仅保留成果展示、反馈说明、制作参考三个页签。成果逐版本显示提交日期/说明/候选，媒体按需预览；制作参考仅显示镜头与任务已有参考文字/图片，不展示路径、提示词或其他操作。
- 已核实：20260814_10 曾删除旧 sg_note_reply，自由讨论不是现有处理说明能力。新建 PostgreSQL sg_issue_comment（迁移 20261030_41），评论只追加，归属已发布 sg_note，通过 note 的 version/project 保持归属；不修改问题状态、版本号、任务或锁版本，不替代正式返修处理说明与审核确认。
- GET/POST /shot-grid/versions/{versionId}/issues/{issueId}/comments；读取要求 note:list，写入额外要求 note:comment。项目访问和有效 director/creator/all-scope 通过既有项目访问服务验证；写入沿用项目→任务→版本→问题锁，锁后复核成员、目标和归档状态，同事务写评论与审计。查询按 commentId 倒序游标分页，每次最多 50 条。
- 写入 {content, requestId}，正文去首尾空白后 1–2000 字，允许换行，不接受其他控制字符；按 issue+author+requestId 唯一，同内容重试返回原结果，不同内容返回409。服务端生成作者及时间。客户端失败保留草稿和幂等键，成功后清空；跨镜头/版本迟到响应不得写入新上下文。
- 角色菜单增加独立 note:comment；仅给已有 note:list 的活动受管 shotgrid_admin/shotgrid_creator 角色补充，其他角色不自动授权。接口身份仍以原认证、平台权限及项目范围交集为准。同步 schema、PostgreSQL 初始化 SQL、清理依赖顺序及定向测试；不扩展 MySQL。已有库升级前备份，降级若已有评论则拒绝，避免丢失讨论记录。

### 2026-10-30 本轮验证记录

- 已在本地 PostgreSQL 升级至 20261030_41；升级前自定义格式整库备份位于 output/local-runtime/before-issue-comments-20261030.dump。应用重载后 OpenAPI 已注册评论 GET/POST，前端入口和新 Vue 模块 HTTP 200。权限 API 缓存使用既有 USER_PERMISSION_MUTATION namespace 失效，不清空 Redis；其他环境部署需升级迁移并刷新权限缓存/登录信息。
- 前端：`node node_modules/vitest/vitest.mjs run tests/unit/shotResultsPanel.spec.js tests/unit/issueCommentThread.spec.js tests/unit/shotFeedbackPanel.spec.js --reporter=dot`：15 项通过；`node node_modules/vitest/vitest.mjs run tests/unit/shotViews.spec.js -t "镜头成果" --reporter=dot`：1 项通过、107 项未选中。覆盖三个页签、媒体按需预览、版本反馈隔离、评论表单校验/保存/失败重试/加载状态、权限及迟到响应。
- 后端：设置 DB_ECHO=false、SHOT_GRID_LOCAL_COMMENT_TEST=1 后执行 `python -m pytest -q tests/module_shot_grid/test_issue_comments.py tests/module_shot_grid/test_issue_comments_postgres.py tests/module_shot_grid/test_review_router.py tests/module_shot_grid/test_migration_contract.py tests/module_shot_grid/test_project_purge_dao.py`：52 项通过；追加 `python -m pytest -q tests/module_shot_grid/test_migration_contract.py -k issue_comments_downgrade`：1 项通过。真实 PostgreSQL 测试覆盖保存/回读、同键重试、冲突、跨版本和非项目成员拒绝；测试业务记录全部回滚。该测试调用服务层，不是浏览器或 HTTP 全链路 E2E。
- 本轮修改的后端 Python 文件通过 `python -m ruff check <修改文件列表>`；执行 Ruff format 后格式检查通过。前端修改源文件与定向测试通过 `node node_modules/eslint/bin/eslint.js <修改文件列表> --max-warnings=0`。新评论表单与侧栏未依赖原生 submit。
- `node node_modules/vite/bin/vite.js build --mode production` 通过；仍有既有超过 500 kB 分包警告，未提高阈值。构建不代表完整 E2E 或生产发布。
- 未执行浏览器自动化、全量测试或生产部署；按照用户先前限制未操作浏览器。当前目录无 Git 元数据，git status / git diff --check 不可执行；源文件变更前备份位于 output/local-runtime/shot-sidebar-before-20261030.zip。未新增业务目录，已安装的本地打开器未卸载，仅移除本侧栏入口。

### 2026-10-30 镜头分配后直接制作（替代旧开工前置规则）

- 按用户最新决定，仅镜头取消“完善信息 → 排期 → 确认开工”门禁：未分配镜头统一为 unassigned，制作内容及参考参数可空；首次分配或历史 not_started 任务重新分配时，在原分配事务内自动冻结镜头目录并创建/复用目录 Outbox。目录成功直接 in_progress，否则 preparing，Worker 成功后进入 in_progress。排期保持可选；不伪造首次排期或实际制作日期。
- 不新增表/字段/API，不需要 Alembic 结构迁移。原镜头 start 兼容接口拒绝写入并提示自动制作，allowedActions 不再返回 task.start。资产任务仍需原开工确认与排期，版本提交仍限有效当前制作人且目录就绪；权限、项目范围、项目协调锁、乐观锁、事务审计和文件安全不放宽。
- 本条取代此前镜头待完善、待排期与管理人手动开工规定；资产规则、审核/返修、普通改派与删除的状态保护不变。前端保留可选排期编辑，但不将其作为镜头下一步；制作优先进入任务。
- 存量数据使用 scripts/activate_assigned_shots.py --project-id <ID> 先预览，备份后追加 --apply；只扫描指定项目未删除 shot_video/not_started 任务，复用原分配服务以同负责人转换，不直接 SQL 批量改状态。每镜头独立事务并同事务审计，失败即停，重跑只处理剩余待开工任务；未就绪存储、归档目标、失效制作人不强行放行。回退须先停 Worker 并评审数据库备份恢复，已创建目录不自动删除。

#### 验证与本机转换

- 后端：设置 DB_ECHO=false、SHOT_GRID_LOCAL_AUTO_START_TEST=1，执行 `python -m pytest -q tests/module_shot_grid/test_task_service.py tests/module_shot_grid/test_shot_crud_service.py tests/module_shot_grid/test_shot_crud_dao.py tests/module_shot_grid/test_storage_operation_dao.py tests/module_shot_grid/test_shot_auto_start_postgres.py --tb=short`，200 项通过；`python -m pytest -q tests/module_shot_grid/test_task_dao.py tests/module_shot_grid/test_task_schedule_dao.py tests/module_shot_grid/test_project_overview_service.py tests/module_shot_grid/test_production_history_service.py --tb=short`，29 项通过、1 项环境条件跳过。
- 真实 PostgreSQL 测试在外层事务回滚：空内容、无排期的新镜头分配成功，创建 preparing 任务及唯一目录 Outbox，使用 Worker 同一状态更新语句后提交前置校验通过。该测试没有执行 NAS I/O；真实本机历史 taskId=2 的目录由运行中的 Worker 处理，已核验 taskStatus=in_progress、version.add 可用、task.start 不可用。
- 前端：`node node_modules/vitest/vitest.mjs run tests/unit/shotViews.spec.js tests/unit/taskStage.spec.js --reporter=dot`，109 项通过；`node node_modules/vitest/vitest.mjs run tests/unit/productionHistoryPanel.spec.js --reporter=dot`，7 项通过。验证无人工开工入口、可选排期、空内容编辑、表格交互及镜头六步履历。旧人工开工/制作内容必填用例按新契约调整；既有履历索引测试与九步资产视图事实对齐。
- 本轮修改文件 Ruff check、Ruff format、ESLint 通过；`node node_modules/vite/bin/vite.js build --mode production` 通过，保留既有 >500 kB 分包警告。未执行全量测试、完整浏览器 E2E、真实新版本上传或生产部署。
- 代码备份 output/local-runtime/before-shot-auto-start-20261030.zip；本地数据库备份 output/local-runtime/before-shot-auto-start-20261030.dump（534960 bytes）。执行 `python scripts/activate_assigned_shots.py --project-id 1` 预览 1 项，随后加 --apply 转换 taskId=2，保持 assigneeUserId=1，其他任务未改写。后端重载、OpenAPI 与 Vite 页面模块 HTTP 200；所有镜头任务现为待审核或制作中，无遗留 not_started。数据库 head 仍为 20261030_41，未变更表结构。
- 仍无 Git 元数据，无法执行 git status / git diff --check；未新增业务目录。当前用户已授权修改镜头开工规则，此条优先于旧版本 AGENTS 与手册中的镜头人工开工规定。

### 2026-10-30 镜头任务直接反馈（兼容扩展）

- 镜头状态展示及筛选统一把 revision 标为“反馈”、completed 标为“通过”，保留原查询值和数据库状态，不新增状态或迁移。资产状态名称不变。
- 镜头列表状态菜单、任务详情与右侧反馈页签共用 ShotTaskFeedbackDialog；当前项目可跨场次多选 1–100 颗镜头。填写共同反馈、逐镜头补充及共用参考附件；只有最新 pending_review 或 rejected 版本可发送，不允许对无版本/已通过镜头伪造返修。
- 已核实并复用 getTaskDetail、版本 review-context、既有项目 batch feedback（每次一颗镜头）及 append issue API。pending_review 发送正式问题并退回 revision；rejected 仅追加正式问题。后端 task.allowedActions 增加 task.feedback 展示能力，要求活动镜头、活动项目、director/全部范围、无未完成提交，且具备 note:add、version:review、version:query、task:query。最终写权限、项目归属和版本状态仍由既有服务在锁内验证，不新增写接口或权限码。
- 读取时冻结项目、镜头、任务、最新版本和 lockVersion；旧问题必须逐条复核，仍需修改必须填原因，已有草稿明确确认后才一起发布。草稿/历史问题保留附件与画面查看入口，禁止默认批量判定已解决。评论继续是独立讨论记录，不改变审核状态。
- 混选待审核和已退回镜头时逐镜头独立事务，不承诺整批原子性。首个失败即停止，展示已发送、未执行或结果未知；结果未知要求刷新核对，不自动重放。附件上传失败保留输入，可重试；项目切换、卸载和迟到读取隔离，发送中禁止重复点击和关闭。无新增业务目录，无本次业务数据回填。

#### 本轮验证记录

- 后端 `DB_ECHO=false python -m pytest -q tests/module_shot_grid/test_task_service.py tests/module_shot_grid/test_review_service.py tests/module_shot_grid/test_review_router.py tests/module_shot_grid/test_review_vo.py`：254 passed、12 skipped。新增 task.feedback 的角色、权限缺失、归档/完成/未完成提交边界测试；初次权限测试误用 userId=1 超管，已改为普通用户并复测通过。
- 隔离 PostgreSQL：`SHOT_GRID_RUN_PG_TESTS=1 DB_ECHO=false python -m pytest -q tests/module_shot_grid/test_batch_feedback_pg.py`，18 passed。每例随机隔离库，测试后清理；覆盖反馈/附件、草稿快照、历史问题确认、整次请求回滚、并发重复提交和权限/范围，未改写演示镜头审核数据。多镜头混合请求的逐项停止行为另由前端组件测试覆盖。
- 前端 `node node_modules/vitest/vitest.mjs run tests/unit/shotTaskFeedback.spec.js`：最终 12 passed，含真实 ElForm 校验失败/成功、重置、提交加载/重复保护、共同与单镜头内容、附件上传失败重试、版本归属、跨项目与迟到读取。验证发现先设置发送状态会干扰动态表单校验展示，已改为独立校验锁、校验通过后才进入发送状态。
- `node node_modules/vitest/vitest.mjs run tests/unit/shotViews.spec.js`：修正本次入口名称和状态标签、任务详情夹具后 99 项通过、4 项失败；对这 4 项执行 `-t '只有可审核镜头|可将当前页|批量分配逐行'` 复测，4 passed。失败原因包括审核夹具缺少 taskId，以及该用例失败后未卸载弹窗对后续选择造成干扰，业务实现未因此更改分配逻辑。
- `tests/unit/shotResultsPanel.spec.js` 原有 8 项、`tests/unit/shotPresentation.spec.js` 9 项通过；新增侧栏与任务详情直接反馈入口执行 `node node_modules/vitest/vitest.mjs run tests/unit/taskViews.spec.js tests/unit/shotResultsPanel.spec.js -t '直接反馈'`，2 passed。
- 初次扩大运行还包含完整 taskViews.spec.js，该文件保留先排期/人工开工等旧流程断言，仍有失败；本次没有把它宣称为全部通过，也未顺带重写整套历史任务用例。完整 E2E、全量测试及真实浏览器手工/自动化旅程未执行。本轮证据是定向组件、服务、隔离数据库与 HTTP 验证。
- 修改源码及测试 ESLint、Ruff check、Ruff format 通过；`node node_modules/vite/bin/vite.js build --mode production` 通过，仍有既有大分包警告。没有新增依赖或业务目录，没有数据库结构迁移。
- 后端已重载。`output/local-runtime/check-direct-feedback.py` 只读核验实际 taskId=1/latestVersionId=2：pending_review 且 task.feedback 可用；业务数据保持原状态。反馈 Vue 模块 HTTP 200，前端代理 captchaImage code=200。代码备份为 output/local-runtime/before-shot-direct-feedback-20261030.zip。
- 工作目录无 .git，`git status --short` 不能执行，无法用 git diff --check 验证；本轮未提交、未推送。

### 2026-10-30 镜头多选与固定批量操作栏

- 表格上方固定展示已选数量、全选当前结果、清空选择、批量添加反馈、批量修改周期及批量分配制作人；未选择或不符合权限/状态时按钮禁用，并通过 Element Plus Tooltip 说明原因。表格保留原生 selection 列、selectable、selection-change、reserve-selection 与公开实例选择方法，不创建平行选择状态或自制复选框。
- 全选仅包含当前已加载筛选结果中仍可操作的镜头；可跨场次，单次业务操作上限仍为 100。项目/筛选切换沿用原清空规则，刷新后只保留仍可操作的选择；不悄悄忽略不符合某项动作的选中镜头。
- 周期复用既有批量排期抽屉及预期制作起止时间口径。未分配/待开工镜头复用原批量分配；全部为可调整的制作中镜头时，制作人按钮打开 ProductionAdjustmentDialog 并预选 assigneeUserIds。预选仍与权限交集过滤，沿用双版本锁、核对保存、事务与审计；不同分配流程混选时提示分别操作，待审核/反馈/通过的状态保护不放宽。
- 本轮仅调整既有前端文件与测试，不新增业务目录、API、权限码或数据库结构。正式契约以本条补充此前隐藏式批量入口的描述。

- 本轮验证：`node node_modules/vitest/vitest.mjs run tests/unit/shotViews.spec.js tests/unit/productionAdjustment.spec.js --reporter=json`，118 项通过；覆盖固定栏空选禁用、全选/清空、跨场次选择、改派预选与权限过滤、只提交负责人字段、既有反馈和周期入口、分配保存及失败处理。修改源码和测试的 `node node_modules/eslint/bin/eslint.js ... --max-warnings=0` 通过；Vite 镜头列表模块 HTTP 200 且包含新批量栏。
- 本轮为局部前端改动，未重复运行生产构建、后端全量测试或完整浏览器 E2E；未修改业务数据、服务配置或数据库。目录无 .git，git status 失败，无法执行 Git 差异检查。代码备份 output/local-runtime/before-shot-bulk-toolbar-20261030.zip。

### 2026-10-30 镜头流程收尾与文件夹演示入口

- 按用户最新决定，“打开所在文件夹”暂为显式演示：在成果展示的每个候选文件旁显示按钮，点击只打开 Element Plus 位置预览弹窗，不调用 shotgrid-folder 协议、不连接 NAS、不安装或修改本地打开器。只展示当前原文件 review_media 的合法 nasPath；缺失或不符合固定 NAS 规则时提示原因，不拼接演示业务路径。文件查看权限继续控制入口，项目/权限切换关闭预览。后续正式接入另行决定。
- 已核实并复用 review_service 的版本 projectId/taskId/candidates/files/nasPath 投影和 getTaskIssues 的 originVersionId/pendingVersionId/responses/verifications。侧栏在问题来源版、当前待处理版及有处理/复核记录的版本展示同一问题；处理状态由已有正式提交与复核记录派生为待修改、已提交修改待确认、已解决，不新增数据库状态。评论始终绑定问题来源版本，评论不改变审核结果。处理历史折叠展示。
- 批量反馈、周期和分配完成后只取消明确成功（或周期未变更）项的勾选；其余仍在筛选结果中且可操作的镜头保留选择，列表按已加载范围重新读取。结果未知必须人工核对，不自动重放。制作中任务调整沿用后端整批原子事务，失败保持选择，取消不清空选择；未分配镜头的分配仍按制作人分组事务，不冒充整批原子性。
- 列宽/行高沿用既有账号展示偏好。当前项目会话内通过原 session Pinia 记忆已应用查询、已加载批次数、表格滚动位置和当前镜头 ID；离开再返回重新鉴权加载数据后恢复，不缓存业务行、文件或批量选择；切项目/退出清空，不写浏览器持久存储。侧栏增加上一/下一镜头，非输入与弹窗场景支持上下键；继续尊重未发送评论离开确认。
- 成果预览增加较新/上一版本切换，保持单个受保护播放器，旧版媒体在切换时释放。此次不加入双播放器比较，不新增业务目录、API、权限码、依赖或数据库迁移。

#### 本轮验证（镜头流程收尾）

- `node node_modules/vitest/vitest.mjs run tests/unit/shotResultsPanel.spec.js tests/unit/batchShotStartDialog.spec.js tests/unit/shotTaskFeedback.spec.js tests/unit/shotViews.spec.js --reporter=dot`：148 项通过。随后补充“刷新失败仍取消成功项、保留未完成项”并加强输入/确认弹窗与未应用筛选保护，执行 `node node_modules/vitest/vitest.mjs run tests/unit/shotViews.spec.js -t '镜头浏览|批量结果|批量分配逐行' --reporter=dot`：5 项通过，103 项未选中；与前一次有重合，不累加为全量测试数。
- 首轮同时执行的 `shotFeedbackPanel.spec.js`、`productionAdjustment.spec.js`、`sessionStore.spec.js`、`folderOpener.spec.js` 均通过，之后这四组对应源码未再修改。初轮失败涉及排期测试固定日期已过期、旧文案/关闭事件断言和演示弹窗 Teleport 取值；固定测试时钟、按新契约更新断言并从真实挂载位置取值后，上述定向回归通过。未降低生产时间校验。
- `node node_modules/eslint/bin/eslint.js` 对本轮 7 个源码和 6 个测试文件执行 `--max-warnings=0`，通过；最后改动的列表与其测试再次通过。相邻组件未检出原生表单提交或原生通用控件替代。Vite 的 ShotListView、ShotResultsPanel、ShotFeedbackPanel 模块均 HTTP 200；此项只证明模块可编译，不代表浏览器交互验收。
- 未执行浏览器自动化、完整 E2E、真实 NAS/Explorer 打开、真实业务上传审核或生产构建；无后端、数据库、服务配置或业务数据写入。沿用既有目录，无新增业务目录。无 Git 元数据，git status 失败、git diff --check 不可用；已与运行目录备份逐文件比较并检查新增行尾空格，备份为 output/local-runtime/before-shot-polish-20261030-175803.zip。


### 2026-10-30 本地文件夹模拟（替代本机只读演示）

- 用户最新要求是在本机实际模拟。DEV 且页面位于 localhost、127.0.0.1 或 IPv6 回环地址时，成果文件旁显示“打开所在文件夹（本地模拟）”；其余环境保留只读位置弹窗。文件查看权限、当前版本和加载门禁不变。
- 复用已有 ShotGridFolderOpener 当前用户协议注册，新增 shotgrid-folder://demo/<projectId>/<shotId>/<versionId>/<candidateId>。编号为安全整数，前三项为正，最后一项允许 0 兼容旧版单文件。浏览器不接受/传入任意本地路径；只有显式配置 DemoRoot 的本机打开器可生成模拟文件。
- 本机安装命令：powershell.exe -NoProfile -ExecutionPolicy Bypass -File shot-grid-frontend/public/shot-grid-folder-opener.ps1 -Mode Install -DemoRoot D:\lqh\shot-grid-main\shot-grid\output\local-runtime\folder-preview。打开器和配置位于当前用户 LocalAppData/ShotGridFolderOpener，当前用户协议仍为 shotgrid-folder。
- 模拟根内按 project-ID/shot-ID/version-ID/candidate-ID 分目录。sample.mp4 来自已有本地演示彩条视频副本；各候选生成 LOCAL_DEMO_ONLY.mp4 和 LOCAL_DEMO_README.txt，明确不是所选镜头正式成果。不同版本和候选互不覆盖，重复打开不覆盖已有文件。目录为运行数据，不新增业务目录、接口、权限码、依赖或数据表。
- 安全边界：原 NAS open 路由不变；demo 仅允许数字编号，拒绝路径穿越和非规范根，根及祖先目录不得为 junction/symlink，示例源不得为 reparse point。此机制用于本机模拟，不授予 NAS 权限、不修改业务记录，也不把副本当作真实成果同步。
- 本轮验证：node node_modules/vitest/vitest.mjs run tests/unit/shotResultsPanel.spec.js tests/unit/folderOpener.spec.js --reporter=dot，27 passed；node node_modules/eslint/bin/eslint.js 对上述测试和 folderOpener.js、ShotResultsPanel.vue 执行 --max-warnings=0，通过。powershell.exe 执行打开器 -Mode Test，通过 2 个合法 NAS 路径、16 个非法请求、模拟编号映射和 5 个非法 demo 请求。
- 已安装并生成真实本地目录：直接调用安装后程序集 PrepareDemo，验证不同版本/候选目录隔离、视频 SHA256 与原副本一致、重复调用不覆盖、中文说明存在。系统注册协议启动请求已成功发出；读取 Explorer 窗口状态被自动审批以“策略阻止”拒绝，故未确认窗口可见。浏览器可能要求用户允许外部应用，不声称已通过浏览器全流程。
- Vite ShotResultsPanel 模块 HTTP 200。未运行浏览器自动化、完整 E2E 或真实 NAS 验收；未重复生产构建。仓库缺少 Git 元数据，git status/git diff --check 不可用。修改前备份 output/local-runtime/before-local-folder-demo-20261030-182338.zip。
### 2026-10-30 简化镜头制作任务编辑

- 单镜头使用 620px 响应式抽屉，直接编辑制作内容、制作人、时长和计划时间；制作参考展示已有文字及受保护附件，并可追加文字、选择/拖入资料、粘贴图片。其余镜头参数、优先级、备注和调整原因收进 Element Plus Collapse“更多信息”。快捷入口指定隐藏字段时自动展开；普通入口默认收起。
- 单镜头取消字段勾选、步骤条、重置及核对页，底部只保留取消和保存修改。自动比较权限允许范围内的实际变化，恢复原值后禁用保存；只提交变化字段，未改的空排期不要求补齐。已有参考仅展示，新资料仍按原接口追加；不允许通过此次调整覆盖/删除已有引用。
- 时长在单镜头界面以秒输入（最多三位小数），传输仍为整数 durationMs；制作人支持搜索。批量操作仍明确勾选字段、统一/逐镜头填写、预览核对和整批事务，按钮写明“应用到 N 个镜头”。不新增自动开工、状态修改或权限放宽。
- 已核对既有 ShotGridProductionChanges 稀疏变更契约：省略字段保留、文本 null 清空，制作人/时长/排期不可清空、时间成对且有序；继续复用原 production-adjustments API、任务和镜头双版本锁、权限与项目上下文校验、原附件上传/鉴权预览、未知结果禁止重发。调整原因仍选填，无后端/API/数据库变更。
- 表单使用 ElForm/ElFormItem 和显式按钮 validate；未修改不发请求、验证失败不提交、保存中禁用输入与重复提交，未保存离开需确认。拖入复用 ElUpload，粘贴仅在启用区域接收图片，禁用/只读时拒绝；类型、大小、数量继续由原附件逻辑检查。
本轮验证：执行 node node_modules/vitest/vitest.mjs run tests/unit/productionAdjustment.spec.js tests/unit/reviewReferenceInput.spec.js --reporter=dot，初轮 22 passed、1 failed；失败为校验错误提示异步渲染断言过早，改用 waitFor 后以 -t '非法时间' 定向复测通过。追加快捷入口展开与清空文本用例，以 -t '快捷编辑备注' 通过；共 24 个不同定向用例获得通过证据，不代表全量 E2E。修改的 3 个组件和 2 个测试文件 ESLint --max-warnings=0 通过，最后修改的弹窗及测试再次通过。三个 Vite 模块 HTTP 200，仅证明模块编译可用。未运行浏览器自动化、真实业务写入、全量测试或生产构建。无新增业务文件夹，原文件备份 output/local-runtime/before-simple-shot-edit-20261030-183811.zip；工作目录无 .git，git status 失败，git diff --check 不可用，已对备份逐文件比较并检查新增行无末尾空白。

### 2026-11-02 资产列表与新建流程简化（首轮）

- 本轮围绕找到资产、创建分项、分配制作人优化既有前端。新建默认一个可改名的“基础设定”分项，分类继承列表当前分类；角色/场景/道具分别提供常用名称快捷添加，重复项禁用。常用区域仅保留名称、分类、整体制作要求及分项名称/补充要求；排序与备注折叠，旧值和资产描述开工后锁定逻辑不变。
- 新建继续复用 createAsset，创建事务不分配任务。具备当前项目分配和查询权限时增加“创建并分配制作人”：创建成功后关闭表单、刷新并重读新资产，单分项复用 AssetItemOperationHost / AssetAssignDialog，多分项将明确的新建 ID 交给原批量工作区。继续分配要求分项名称完整且最多 100 项；只创建仍兼容未命名分项及原 200 项上限。取消后续分配不会删除已创建资产；后续读取失败明确提示资产已创建、无需重建，不自动重发创建。
- 已核对 AssetCrudService.create_asset 返回完整资产详情、现有任务分配使用 taskLockVersion，资产/分项操作通过 allowedActions 与平台权限交集验证。新流程始终沿用原 API、任务创建、项目/资源范围和锁版本；跨项目及新操作代次隔离迟到读取，项目切换（含切走再回来）递增操作代次。无新业务 API、数据库迁移、业务目录或依赖。
- 列表固定展示已选制作分项数量、批量分配制作人、修改周期、添加反馈、编辑制作要求及清空分项选择。父资产与子分项选择仍独立，清空通过原 props/watch 和 ElTable 公开选择方法生效。未选择、超过 100、权限或状态不适用时禁用并说明原因；反馈使用原 review/append 入口，同批混合不兼容反馈阶段时提示分别操作。明确 ID 打开批量工作区后重读发现任何一项失去动作资格，整次停下，不静默处理子集。
- 资产/分项名称可直接打开详情；制作人、计划时间、制作要求单元格提供原授权编辑入口。列表操作按钮保留，尚未开放制作中直接改派的状态不扩大权限。分配人下拉支持搜索，已有制作要求折叠；分配表单把 validate 纳入 loading 防重复提交，卸载隔离迟到保存结果。
- 资产仍沿用原完善信息、排期和确认开工规则；本轮不改后端状态机。成果版本/反馈/参考的统一右侧栏留待后续，不把本轮列表优化描述成整个资产模块验收完成。

本轮定向验证：node node_modules/vitest/vitest.mjs run tests/unit/assetViews.spec.js tests/unit/assetItemBatchWorkspace.spec.js -t '资产表单统一|资产创建后|资产分项快捷|只勾选分项|资产简化|树表分项|资产分项批量工作区' --reporter=dot，35 passed、2 failed、100 skipped。两项失败由折叠区备注改成单行输入导致原多行交互断言失配，恢复 textarea（保留多行备注能力）后，使用 -t '开工后共有说明|旧弹窗遇到共有说明|资产简化继续|资产创建后|同一项目切走再返回重开后' 复测及补测 5 passed、121 skipped，含重合用例，不累加为全量测试数。相关 ESLint --max-warnings=0 通过；5 个修改的 Vite 模块 HTTP 200。无原生表单提交或原生表格依赖。未执行浏览器自动化、真实业务创建/分配、全量测试、生产构建或完整 E2E。当前目录无 .git，git status 失败、git diff --check 不可用；备份 output/local-runtime/before-asset-simplify-20261102-095857.zip。


### 2026-11-02 资产分配即制作与分项成果侧栏（替代资产人工开工前置规则）

- 按用户最新授权，资产分项分配制作人后自动进入制作流程。单项/批量分配均在原项目协调锁、资产/分项/任务锁和分配事务内创建或复用 ensure_asset_directory Outbox；共享目录已成功则 in_progress，否则 preparing，由原 Worker 完成后转入 in_progress。只启动本次分配分项，不启动同资产未选分项。计划时间、制作说明均不作为分配门禁；分项名称仍为必要的制作对象标识。
- 已核对现有 assign_asset_item/batch_assign_asset_items、DAO 的目录状态读取、目录 Worker fencing 及正式任务模型。沿用 active creator、管理范围、taskLockVersion、事务回滚与审计，不新增表/字段/API、权限码、依赖或业务目录。分配不修改资产和分项元数据 lockVersion，不伪造排期/首版基线；制作中普通改派、审核和只允许当前活动制作人提交的限制保持。
- task/asset/item allowedActions 不再暴露 task.start。正常页面无需确认开工；原资产 start API 作为旧客户端兼容路径保留原锁和确认校验，不用于新流程。历史 not_started/pending_schedule 投影保留兼容，列表常用筛选增加 preparing 并去掉旧待开工/待排期入口；revision/completed 展示为“反馈/通过”。本条取代此前“资产仍需排期与确认开工”的说明。
- 资产列表点击制作分项行、名称或缩略图打开 440px（最多 92vw）的非遮罩右侧栏。复用现有 ShotResultsPanel，以 projectId+assetId+assetItemId 隔离，保留镜头模式。三页签为成果展示（提交日期/内容/候选图片及按需预览）、反馈说明（按版本的问题/评论与历史）、制作参考（父资产、分项、任务文字及图片）。提交成果进入原任务详情，添加反馈复用原审核/追加问题入口，旧版只读。评论沿用来源版本、幂等键及未发送离开门禁。
- 侧栏校验项目、父资产、分项、任务和版本归属；不匹配停止展示，跨分项/项目/权限切换取消旧请求、忽略迟到结果。文件与评论继续原鉴权。资产文件夹暂沿用只读位置演示，不借用镜头本地模拟目录身份、不接正式 NAS；镜头本地模拟入口保持。
- 历史转换复用 scripts/activate_assigned_shots.py，新增 --target-kind asset（默认仍 shot）。先 --project-id <ID> --target-kind asset 预览，备份后加 --apply。只处理指定项目未删除 asset_image/not_started 任务，逐项复用分配服务，同负责人、独立事务、失败即停。恢复需停 Worker 并评审备份，生成的目录不自动删除，不自动迁移其他项目。


本轮验证与本机应用记录：

- 后端 `python -m pytest -q tests/module_shot_grid/test_task_service.py tests/module_shot_grid/test_asset_crud_service.py --tb=short`：223 passed。
- 设置 `SHOT_GRID_RUN_PG_TESTS=1` 后执行 `test_asset_manager_start_pg.py -k 'auto_asset or batch_reassignment_rolls_back'`：初轮 3 passed、1 failed，失败为测试直接模拟 succeeded 时漏填终态字段；改为真实 Worker 执行（仅 NAS I/O 替身），`-k auto_asset_assignment_reuses_directory` 复测 1 passed。新增创建任务/无效负责人回滚测试 `-k auto_asset_new_task` 1 passed；`-k manual_start_actions_are_absent` 2 passed。共 7 个不同 PostgreSQL 用例通过，均随机隔离数据库，结束后清理；覆盖目录复用/Worker 回写/批量原子回滚/未选任务隔离/可选排期/权限，不代表真实 NAS 测试。
- 前端 `node node_modules/vitest/vitest.mjs run tests/unit/shotResultsPanel.spec.js tests/unit/shotFeedbackPanel.spec.js --reporter=dot` 初轮 21 passed、1 failed，归属异常提示检查促成侧栏失败关闭；修正后完整 shotResultsPanel 18 passed。列表/侧栏/批量 3 文件以 `-t '资产分项点击|资产分项复用|资产侧栏|切换资产分项|资产创建后|资产分项快捷|批量'` 定向 21 passed（与前项部分重叠）；assetPresentation 8 passed。验证分项选中/侧栏开关/切项目、版本和任务隔离、点击提交/反馈、批量入口及原镜头行为。
- 修改的 Python 文件 Ruff check/format 检查通过，前端修改文件及测试 ESLint --max-warnings=0 通过。作用域无原生表单 submit 入口；新增侧栏复用现有 Element Plus 组件与 Form 契约。Vite 三个修改页面模块 HTTP 200，仅代表模块编译可用。
- 代码备份 output/local-runtime/before-asset-complete-20261102-103218.zip、before-asset-followup-text-20261102.zip；数据库备份 before-asset-auto-start-20261102-104203.dump（pg_restore --list 可读）。仅本地项目 1 的 taskId 4/5 经服务转换，真实本机目录 Worker 后均为 in_progress，原排期保留。9099 后端已重启，5174 前端复用，数据库 SELECT 1 与验证码代理/Redis 检查成功。未连接正式 NAS。
- 工作目录无 .git，git status 失败，git diff --check 不可用；通过备份比对和新增行空白检查替代。未执行浏览器自动化、完整 E2E、全量测试、生产构建或正式发布；无推送/PR。


### 2026-11-02 资产表头筛选与列移动

- 资产树表名称列增加名称/分类筛选，制作人、计划时间、状态表头增加漏斗入口、已启用高亮及应用/清除/取消。复用 getAssetPage 的 keyword/assetType/assetStatus/assigneeUserId/productionFrom/productionTo，不新增 API 或状态；状态沿用后端单选契约，周期按预期起止时间与含首尾日的范围有交集匹配，未排期不匹配日期筛选。
- 表头/顶部/侧边栏共用现有 session.workspaceFilters 中的分类、制作人与周期。资产页面不再因同项目筛选变化整页卸载，而通过页面 watch 重新查询；项目切换仍重建上下文。本页关键字及状态保留，筛选后清理旧选择/子项缓存，迟到请求仍按 contextKey 隔离。展开资产时，活动分项同时按状态、制作人和周期过滤；资产总数/汇总仍是原后端父级口径，没有匹配子项明确提示，不伪造空资产。
- ElTable/ElTableColumn 继续承载真实两级树、选择、懒加载、列宽、加载/空态。名称/选择和操作固定两侧；信息列按响应式列顺序渲染，列宽明确固定并可通过 Element Plus header-dragend 调整。Element Plus 无内置表头排序，复用工程已有 Sortable 仅提供信息列拖动：读取新顺序后先恢复 DOM，再由 Vue 重排列。Alt+左右方向键提供等效移动入口；拖动不会调整资产/分项业务排序。定向测试验证表头/单元格同步、列宽、展开和勾选保留。
- 列顺序追加到原账号 v1 展示偏好，与列宽/显示列一起保存；隐藏列保留位置，旧偏好自动补全默认顺序，非法/重复键被过滤，恢复自动布局重置顺序。不新增业务目录、依赖、后端修改或数据库迁移。

验证：前端使用 node node_modules/vitest/vitest.mjs，assetViews/assetTablePresentation/sessionStore 定向首轮 `-t '资产表头|按账号|自动模式|列顺序|侧边栏场次'` 为 5 passed/1 failed（测试项目 ID 误断言字符串，修正为实际数字）；assetViews `-t '资产表头筛选|树表全选|树表刷新保留|树表切换项目|树表分项加载失败'` 为 4 passed/1 failed（旧断言“已完成”，更新为已上线文案“通过”）；`-t '资产表头制作人|树表刷新保留'` 为 2 passed；sessionStore/assetViews `-t '侧边栏场次|列设置隐藏'` 为 2 passed，包含筛选不重建资产页、切项目仍重建的验证。修改源码/测试 ESLint --max-warnings=0 通过；初次 lint 在仓库根运行缺配置，切到前端目录后通过。三个 Vite 模块 HTTP 200，仅代表模块编译可用；无原生 submit 入口。

代码备份 output/local-runtime/before-asset-headers-20261102-105205.zip，额外 AppLayout/sessionStore 文件保存在同一运行目录。工作目录仍无 .git，git status/diff 不可用；以 ZIP 比对和新增行空白检查替代。未执行浏览器自动化、完整 E2E、生产构建或全量测试；未修改业务数据，无远程推送。


### 2026-11-02 资产间关联（本轮对齐及实现契约）

已核实 sg_shot_asset 仅描述镜头→资产，不能复用来表达资产间关系。本轮兼容扩展 PostgreSQL sg_asset_relation，来源资产→引用资产的有向资料关系，同项目复合外键、禁止自关联/重复，最多 50 项。资产下所有制作分项共用；允许互相关联但不递归展开，不形成开工依赖。createAsset 可传 relatedAssetIds 与资产同事务保存；后续独立 GET/PUT /projects/{projectId}/assets/{assetId}/relations，写入沿用 asset:edit、director/all-scope、项目协调锁、来源资产 lockVersion、活动目标校验与审计；读取沿用 asset:query 和项目访问依赖。不改变开工状态、制作分配或排期。移除关联仅移除关系，不删除资产/文件；永久删除资产通过双向 FK CASCADE 删除关系，软删除目标不展示，已归档目标保留只读标记但不可新选。读取批量使用现有分项/任务/版本摘要，成果优先 finalVersion，否则 latestVersion 明确标注未通过。查看成果继续已有版本与文件鉴权，不通过关系绕过权限。新增 PostgreSQL Alembic 20261102_42 并同步初始化 SQL；不扩展 MySQL。前端继续 Element Plus，选择器可搜索/分页多选，任务与右侧栏复用关联区域。现有目录结构不变。


#### 资产关联交付与验证（2026-11-02）

- 已实现：新建资产可选 relatedAssetIds；资产详情、任务详情和资产任务右侧栏“关联资产”可查看；有管理权限可调整。关联挂在父资产，所有制作分项共用。每个引用资产显示分类、活动分项、制作人、状态和成果入口；优先通过版本，无通过版本时展示最新提交并明确标注“未通过，仅供参考”。不复制文件，不触发开工，不建立递归依赖。
- GET/PUT 完整入口为 `/shot-grid/projects/{projectId}/assets/{assetId}/relations`。PUT 请求 `{lockVersion, relatedAssetIds}`，成功返回标准 data envelope，包含 projectId、assetId、lockVersion、canEdit、relatedAssets；relatedAssets 的 items 包含 task/version 只读摘要。写入要求 asset:edit 与 asset:query，前端搜索另需 asset:list；沿用 ProjectRoleDependency、项目访问范围和现有文件权限。移除后原资产、任务及文件保持。
- 表单采用 Element Plus Form model/rules/validate；校验失败不请求，保存 loading/重复提交拦截，失败保留草稿，409 或网络结果未知必须刷新核对。读取支持取消、项目/资产归属核验和迟到响应隔离。选择器支持搜索、分页和最多 50 项；关联本身不可选当前资产。
- 已备份本地 PostgreSQL 为 `output/local-runtime/before-asset-relations-20261102-115629.dump`（pg_restore --list 验证可读），执行 `.venv/Scripts/python.exe -m alembic upgrade head`，实库版本 20261102_42。仅新增关系表，未回填任何业务关系。重启本仓库 9099 后端，5174 前端继续运行；数据库 SELECT 1、前端代理/Redis 验证通过，OpenAPI 可见新 GET/PUT。仅证明本地服务/接口注册就绪。
- 后端实际执行：`.venv/Scripts/python.exe -m pytest -q tests/module_shot_grid/test_asset_crud_service.py --tb=short` 原回归 118 passed；新增成果优先级测试用 `-k asset_relations` 为 2 passed。启用 `SHOT_GRID_RUN_PG_TESTS=1` 后执行 `pytest -q tests/module_shot_grid/test_asset_manager_start_pg.py -k asset_relations --tb=short` 为 9 passed，均使用独立临时 PostgreSQL 数据库。迁移精度同步后单独重跑 migration 用例 1 passed，增加新建失败整体回滚断言后 create/read 用例 1 passed。覆盖来源乐观锁、权限/管理范围、无效/归档目标、自关联、跨项目复合 FK、双向删除清理和有数据拒绝降级。
- 前端实际执行（前端目录，使用本机 Node）：`node node_modules/vitest/vitest.mjs run tests/unit/assetRelations.spec.js tests/unit/shotResultsPanel.spec.js --reporter=dot` 首轮 24 passed/1 failed（新建弹窗测试缺少异步挂载等待），补齐等待后 assetRelations 7 passed；shotResultsPanel 18 passed。`node node_modules/vitest/vitest.mjs run tests/unit/assetViews.spec.js --reporter=dot` 最终 130 passed；修正旧测试误选名称按钮/隐藏列占位内容、同步反馈/通过文案，并修复 AssetTreeTable 在卸载后延迟回调重复销毁 Sortable。已有删除状态组件测试产生未 Mock 网络警告，未出现未捕获错误，未将其作为真实网络验证。
- 修改范围 ESLint --max-warnings=0、Ruff check 和 format 定向检查通过。首轮 Ruff 的测试注解与 dict 写法已修正。执行 `node node_modules/vite/bin/vite.js build --mode production` 成功，仍有既有大包警告，未提高限制或新增依赖。修改表单未使用原生 submit。
- 代码备份 `output/local-runtime/before-asset-relations-20261102-114549.zip`，额外 AssetDetailView、AssetListView、AssetTreeTable 和 service 单测原件保存在同运行目录。无 .git 元数据，无法执行有效 git status/diff；使用备份比对与新增行空白检查。未新增业务目录、未推送远程、未接入正式 NAS、未执行浏览器自动化或完整 E2E。不能把定向测试或构建成功描述为发布验收通过。
- 回退边界：有关系数据时迁移拒绝 downgrade；需先停止应用/Worker、备份并评审恢复，不允许通过直接删除关系数据强行降级。


### 2026-11-02 制作人员简洁工作台

- 仅固定 shotgrid_creator 且无其他 Shot Grid 管理角色、通配或审核/管理权限的账号使用制作布局；平台权限和服务器 navigation 不改。默认进入已授权的我的任务，无项目时沿用 mine 接口的本人跨项目范围；选择项目后仍限制已选项目。管理账号仍先选项目。
- 制作导航提供我的任务、资产参考、提交记录（仍按服务器模块及权限显隐），保留切换项目入口。任务列表默认未完成和服务端 workbench 排序，反馈任务优先；高级筛选折叠。任务在紧凑右侧抽屉查看要求、参考和成果反馈。
- 已核对 getMineTaskPage、getRecentMineVersions、getTaskDetail、getVersionDetail 与原 VersionWorkspace 上传恢复链。沿用原 Axios、认证、范围、allowedActions、版本/文件引用和审核问题处理；不增加 API、表、迁移、依赖或业务目录。列表缩略图按已授权版本详情和受保护下载获取，异常与无成果区分，不缓存到持久存储。
- 制作端整体提交说明选填，空值发送中性系统文本“提交成果 / 提交修改成果 / 追加成果”；后端 changelog 必填及字符约束不变。不自动声称审核问题已解决，逐问题处理与未处理原因仍使用原门禁。上传预检、幂等、版本生成、发布失败恢复不改。
- 抽屉关闭/切换详情和离开路由时保护未提交草稿；上传请求进行时阻止离开。取消确认保留原表单。版本反馈和提交表单切换保留组件实例。正式发布成功仍由 committed 事件确认，接口受理不代表成功。


验证记录（2026-11-02）：
- 新增 12 个制作端用例通过：角色/路由分流、三项导航、高级筛选与行点击、详情分栏、空说明上传的默认值及失败保留、草稿关闭门禁、缩略图归属校验与迟到响应隔离。使用 `node node_modules/vitest/vitest.mjs run`，分别对 routerGuard/sessionStore/taskViews/versionWorkspace/versionSubmissionPanel 的新增用例定向执行，及 taskPreviewThumbnail/relatedDetailDrawer 两个文件执行。初轮有 3 条测试夹具/可见性断言问题，改为实际 v-show display 断言并给替身标识组件名后定向复测通过。
- 原有六文件回归为 95 passed / 10 failed。使用本轮修改前备份的 TaskDetailView/WorkbenchView 和独立 Vite alias 配置复核，10 个失败名称完全相同；主要是已废止的人工开工/排期预期、旧状态标签和缺失测试数据的项目资料断言。未将这次结果声称为全量通过，也未恢复旧流程。日志在 output/local-runtime/creator-workspace-tests.log 和 creator-baseline-tests.log。
- `node node_modules/eslint/bin/eslint.js <本次修改的源码与测试文件> --max-warnings=0` 通过；`node node_modules/vite/bin/vite.js build --mode production` 通过，保留现有大包警告。四个相关 Vite 模块 HTTP 200，只证明编译可用。
- 本轮 HTTP 登录复核因本地验证码开启而在登录前停止，没有降低认证或修改配置。沿用此前已创建的 creator_demo 演示账号和任务 15、16；本轮未写业务数据、未执行真实上传、浏览器自动化或完整 E2E。
- 最后补齐制作工作台/提交记录仅继承项目、忽略资产页制作人和周期筛选的隔离；管理端继续原共享筛选。相应 store、工作台、提交记录定向测试及 ESLint 再次验证，见 creator-scope-tests.log。
- 保留现有目录，新增 TaskPreviewThumbnail.vue 和其测试均位于已有目录。备份 output/local-runtime/before-creator-workspace-20261102-135433.zip。工作目录无 .git，git status 失败，不能执行有效 git diff --check；按备份比较新增行，未发现尾随空白。


### 2026-11-02 制作人同时承接镜头与资产

- 我的任务继续使用同一个 mine 接口，taskKind 省略时同时返回本人镜头视频与资产图片任务。仅制作布局把类型下拉改为 ElFormItem 内的 ElRadioGroup“全部任务 / 镜头制作 / 资产制作”；切换仍调用原表单校验和服务端筛选，并重置页码。行内增加类型标签，不新增任务来源、权限或数据范围。
- 本地 PostgreSQL 服务层只读核对：项目 1 LOCALDEMO、账号 creator_demo（userId=100）当前同时拥有任务 15（EP001-001-0003 镜头视频制作）和任务 16（演示场景 - 制作流程体验），均 in_progress。全部返回两项，两类分别筛选各返回一项。复用这组实际演示任务，不复制数据，不改派其他人任务，无新增业务目录或数据库变更。

验证：执行 `node node_modules/vitest/vitest.mjs run tests/unit/taskViews.spec.js -t '同一制作人默认|简洁制作工作台' --reporter=dot`，原简洁工作台用例通过；新用例初轮因 detached DOM 中 label click 未触发原生 radio 而失败，改用 Element Plus 实际 input change 后以 `-t '同一制作人默认'` 定向复测通过。覆盖默认混合展示、镜头/资产/全部筛选、重置和两个详情目标 ID。`node node_modules/eslint/bin/eslint.js src/views/workbench/WorkbenchView.vue tests/unit/taskViews.spec.js --max-warnings=0` 通过；Vite 工作台模块 HTTP 200。本地实际服务层查询证实两类任务属于同一制作人且可同时返回，仅为服务层与组件定向验证，未执行浏览器自动化、真实上传或完整 E2E。无数据写入、无新增文件夹；备份 before-mixed-creator-tasks-20261102-141634.zip，无 .git，按备份检查新增行无尾随空白。


### 2026-11-02 制作端反馈提醒与快捷提交

- 沿用 GET /shot-grid/tasks/{taskId}/issues?status=open 的真实未关闭问题列表和 note:list 权限，列表显示“待处理反馈 N 条”，不将 open 当成未读，也不虚构新反馈数。不新建已读表或接口。仅为当前页已有版本的制作任务按需读取；失败显示重试，不能当成零反馈；切换任务/权限/刷新时取消旧请求并隔离迟到响应。
- 行内快捷提交打开原 TaskDetailView，并定位 VersionWorkspace 上传区；待审核进入版本与反馈。列表仅按本人任务状态和平台权限提供导航提示，详情重读 allowedActions、当前状态与上传恢复信息后才展示提交表单，后端提交权限/幂等/文件引用保持。
- RelatedDetailDrawer 增加只允许 brief/submit/feedback 的任务展示选项，不新增路由和业务权限。反馈定位等待历史版本加载完成后使用原 focusIssue 入口；同任务面板切换保留草稿，跨任务仍走原离开门禁。复用现有文件结构，不新增业务目录、后端或数据库变更。

本轮验证：`node node_modules/vitest/vitest.mjs run tests/unit/taskFeedbackShortcut.spec.js tests/unit/versionWorkspace.spec.js tests/unit/relatedDetailDrawer.spec.js tests/unit/taskViews.spec.js -t '反馈快捷|制作快捷|简洁制作工作台|只统计|读取失败可重试|刷新取消|镜头关联详情抽屉|版本工作区提交入口' --reporter=dot` 为 20 passed / 49 skipped；追加 `relatedDetailDrawer/taskViews/versionHistoryPanel` 的 `-t '快捷面板|快捷反馈定位'` 为 3 passed / 75 skipped。覆盖反馈条数/权限/失败重试/迟到请求、任务快捷操作状态、详情传参、上传恢复与草稿离开门禁、异步版本加载后定位整体问题。TaskDetailView 直接挂载的测试夹具产生无 router-view 的守卫注册警告，未将其描述为路由端到端验证。
修改源码及测试的 ESLint --max-warnings=0 通过，六个相关 Vite 模块 HTTP 200；按备份检查新增行无尾随空白。无 .git，git status 失败，不能执行有效 git diff --check；备份 output/local-runtime/before-creator-shortcuts-20261102-142700.zip。没有改数据库、权限规则或实际演示反馈数据；未执行完整测试、生产构建、真实上传或浏览器自动化/E2E。保留目录架构，新组件与单测位于已有 task/components 和 tests/unit 目录。


### 2026-11-02 制作流程遗漏补齐

- 沿用 Vue Router 与现有组件 canLeave 契约：镜头/资产列表的侧栏、资产详情关联编辑、任务详情关联及上传草稿在跨页面和同页路由更新前确认；刷新/关页仅对有草稿或保存中的内容使用 beforeunload。镜头手动刷新、切视图也先检查，后台列表刷新不强制销毁有评论草稿的侧栏。资产详情抽屉关闭/切资产通过同一门禁。导航取消不得提前改变项目：router guard 的项目选择移至成功 afterEach，鉴权、路由权限和缺少项目时的重定向仍在 beforeEach 检查。
- 镜头制作参考及制作人员“参考与关联”复用 AssetRelationsPanel 的只读镜头模式。按原 getShotDetail.assets 读取关联，分批（最多 4 个并发）调用既有 getAssetDetail；逐项核对项目/实体归属，显示活动分项的 finalVersion 或 latestVersion，未通过成果明确标注；读取失败单独提示，不当空资产。保留鉴权、取消请求、迟到结果隔离，不新增关联编辑 API，不修改资产关联关系。
- Workbench 复用 useVersionCollectionRealtime：仅订阅当前页可查看的最新版本，事件合并、30 秒补查及回到可见页面补查沿用原实现。更新任务状态及反馈读取键，保留抽屉/上传实例；已有目录高频轮询时不竞争刷新，失败保留旧结果并提示。项目筛选上下文变化清空旧页、重新查询并取消旧请求。
- 常用镜头、资产、任务状态将旧 not_started/pending_schedule 显示为“历史任务待恢复”，不改写数据库状态、不伪造排期；旧客户端兼容开工 API/弹窗与历史事件语义保持。旧测试同步当前文案、当前审核方式及实际组件接口，继续验证锁版本、权限与失败保护。
- 本地文件夹模拟延伸到资产分项与制作任务版本文件列表。资产协议为 shotgrid-folder://demo-asset/<project>/<asset>/<item>/<version>/<candidate>，映射到原 DemoRoot 下 project-/asset-/item-/version-/candidate-；镜头原 demo 协议保持，两个入口相同对象使用同一路径。版本文件入口通过原任务详情复核项目/任务/目标，沿用文件与任务查看权限，切上下文中止旧请求。非本机 DEV 继续只读位置预览。
- 打开器沿用当前用户安装、整数编号、规范根路径、目录联接/符号链接拒绝及固定 Explorer 调用，不接收客户端磁盘路径。资产生成静态 SVG 演示图和说明，镜头继续演示视频副本，不替代正式成果；已存在文件不覆盖。此次更新本机已安装打开器，原 EXE/配置备份于 output/local-runtime/before-opener-gaps-20261102.zip；源码备份 before-workflow-gaps-20261102.zip。仅在已有目录中新增组件、组合函数和测试；无后端业务、数据库、权限码或依赖变更。

验证记录（本轮最终状态）：
- `node node_modules/vitest/vitest.mjs run` 执行 leaveProtection、assetRelations、routerGuard、versionCollectionRealtime、folderOpener、shotResultsPanel、taskViews、assetViews、shotViews、versionDetailCard、versionFolderButton、taskStage、taskPresentation、assetPresentation、versionWorkspace 共 15 个测试文件，384 passed。日志 output/local-runtime/workflow-gaps-regression-final.log。初轮失败包括旧标签/旧审核文案断言、缺少 Pinia 的测试夹具及异步组件 mock 的 ESM 标记；已修正并完成上述整体复测。旧开工弹窗测试仅覆盖保留兼容路径，不表示新流程仍需手动开工。
- 路由保护既有直接挂载夹具仍输出“无 router-view”警告；新增真实 router-view 的草稿与镜头侧栏用例验证取消切项目/模块/视图以及确认离开，不能替代浏览器 E2E。
- 修改源码/测试 ESLint --max-warnings=0 通过；`node node_modules/vite/bin/vite.js build --mode production` 通过，保留既有大包警告，没有提高警告阈值。7 个本地 Vite 页面/模块/打开器资源 HTTP 200，仅证明服务与编译可用。
- Windows PowerShell 打开器 `-Mode Test`：2 个合法 NAS 路径、16 个非法请求拒绝、镜头/资产映射与 8 个危险模拟请求拒绝通过。`output/local-runtime/verify-asset-demo-folder.ps1` 验证实际创建资产演示 SVG 和说明、重复请求不覆盖；未启动 Explorer，因此不声称已验证窗口可见。
- 本轮没有真实业务写入、后端业务变更、数据库迁移；未执行真实双账号上传→反馈→重提→通过的完整 E2E。无 .git，git status 失败，git diff --check 不可用；通过 zip 备份比较修改文件及新增行空白检查替代。

### 2026-11-02 制作人员浏览项目镜头与资产

- 制作人员侧边栏调整为“我的任务 / 镜头管理 / 资产库管理 / 提交记录”，取代此前“我的任务 / 资产参考 / 提交记录”的导航约定。各栏目仍按服务器 navigation 授权显示，不添加未授权模块。已选项目下沿用全部镜头、集/场次及全部资产、角色/场景/道具入口；没有项目时由原路由守卫要求选择项目。
- 已核对 ShotGridNavigationService、ProjectAccessDependency、镜头/资产列表 Controller、Service 及 DAO：列表读取以项目成员与平台 list 权限为范围，没有强制本人制作人条件；前端也不自动填入当前制作人。我的任务和提交记录继续使用原 mine 范围。制作布局加载原授权集/场次目录，但不请求隐藏的制作人筛选目录。
- 本次仅修改 AppLayout 导航与目录加载顺序，保留列表筛选、allowedActions、上传归属和管理权限校验；无后端、数据库、角色配置、依赖或业务目录变更。
- 验证：sessionStore.spec.js 与 routerGuard.spec.js 共 20 项通过，涵盖四项导航、无授权栏目隐藏、项目参数、场次/分类交互及原路由守卫。AppLayout.vue 和 sessionStore.spec.js 的 ESLint --max-warnings=0 通过。本地 PostgreSQL 服务层以 creator_demo 的真实角色菜单权限只读查询项目 1，返回 5 个镜头、6 个资产，包含其他制作人的 3 个镜头；他人镜头无 task.work、资产无管理动作。该检查不是 HTTP 登录或完整 E2E，未执行浏览器自动化、真实提交或全量构建。
- 修改前备份 output/local-runtime/before-creator-project-nav-20261102.zip。当前目录无 .git，git status 失败，不能执行有效 git diff --check；改用备份比对及新增行空白检查。

### 2026-11-02 制作任务关联资产快捷入口

- 我的任务的制作任务列增加“关联资产 N 项”；无关联明确显示“暂无关联资产”。按当前页任务复用 getShotDetail.assets（镜头）或 getAssetRelations.relatedAssets（资产父级）统计去重资产数，不把制作分项数当作资产数。仅具备任务、资产及对应镜头查看权限时读取；失败可重试、不冒充零项。请求取消和项目/目标归属校验隔离迟到响应，列表刷新沿用 refreshKey。
- 点击入口通过 RelatedDetailDrawer 的 reference 展示选项直接定位原任务详情“参考与关联”；同任务切页签保留原草稿组件，跨任务继续原 canLeave 门禁。左侧不新增栏目。任务详情已有 AssetRelationsPanel 同时覆盖镜头和资产任务，制作人仍只读关联。
- 关联分项额外显示“已通过可用 / 未通过，仅供参考 / 制作中 · 暂无成果 / 暂无成果”。成果仍优先 finalVersion，否则 latestVersion，状态只作资料提示、不新增开工门禁。只读空态提示联系项目管理人关联。
- “预览成果 / 文件夹”按需通过原 getVersionDetail 加载，核对项目、版本与分项任务，默认本轮最佳候选、否则第一候选；多候选可切换。使用既有 ProtectedVersionPreview 鉴权预览与 VersionFolderButton 文件夹入口，两者指向同一候选文件；文件夹继续本地模拟，不接正式 NAS。紧凑预览高度约 200px，放大沿用图片预览组件。权限变化、收起和切版本取消读取并清空旧成果。失败可重试，无下载权限不能预览或打开文件夹。
- 无后端、数据库、权限配置、依赖或业务目录变更；新组件与测试位于已有目录。已核对 task target、资产关系和版本详情 VO/Service 以及原鉴权文件组件，复用现有 API、项目范围、状态与文件协议。

验证：taskRelationsShortcut、assetRelations、relatedDetailDrawer、taskViews 四文件 72 项通过；随后补充关联状态用例定向 1 项通过（8 skipped），合计 73 个不同用例。修改源码和测试 ESLint --max-warnings=0 通过。既有任务直接挂载夹具仍有无 router-view 的守卫提示；不代表浏览器端到端验证。未执行真实上传、业务写入、完整 E2E 或生产构建。修改前备份 output/local-runtime/before-creator-relations-shortcut-20261102.zip；当前无 .git，git status 失败，使用备份比对与新增行空白检查代替 git diff --check。

### 2026-11-02 镜头连续提交与完成后直接反馈（替代旧限制）

- 镜头任务 pending_review 时，制作端默认提交下一轮版本，不再默认追加同轮候选；无需等待制片或总监审核。共用提交服务 targetVersionNo 省略表示 new_round，可在 in_progress/revision/pending_review 执行预检、受理、失败重试和发布；显式 targetVersionNo 的旧同轮追加契约继续兼容。资产前端仍保持既有同轮追加行为。服务端编号以实际保留序列为准，前端预计编号不作为路径或版本身份。
- 新版正式发布事务才将前一待审核版本的自动审核单归档、推进旧版本和旧审核单锁；旧文件、候选、意见草稿和审核记录保留，旧版状态仍记录其最后状态，不伪造退回或通过结论。任务保持 pending_review，新轮自动审核单 active。原最新版本校验及未完成提交门禁阻止旧审核操作污染新轮次；发布失败事务回滚，旧轮次不提前归档。新轮次提交若有未关闭历史问题必须逐条携带处理说明，继续反馈快照/幂等/锁版本校验；同轮追加不重复处理问题。
- 复用 POST /versions/{versionId}/additional-issues 支持最新 final/completed 镜头直接正式反馈，前端镜头任务反馈弹窗支持与待审核/返修镜头跨场次混选。服务端在原项目→任务→版本锁内复核 director/all-scope、额外 version:review 权限、当前项目/集/场/镜头活动状态、最新版本、lockVersion 和无正在受理提交；仅新增问题可触发，编辑历史问题不触发重新制作。写问题、附件引用、版本 final→rejected、任务 completed→revision、版本/任务锁及审计在同一事务提交；原制作人不变，原通过审核动作保留。普通评论接口不变，不改变状态。
- 完成后反馈保留已 published 的历史交付；pending/publishing 交付在同一事务置 failed（SG_FINAL_DELIVERY_REOPENED）、递增 attempt、清除租约，旧 Worker 无法以原 owner/attempt 回写。已经进行的 NAS I/O 不能硬中断，可能留下历史文件，不能把目录残留当作当前已通过结果。新轮再通过时，V002 及以后使用 FINAL/FINAL-Vnnn.json，V001 保留 FINAL.json；路径适配器只接受原 FINAL.json 或与当前版本号严格匹配的清单，不覆盖旧交付文件和清单。数据库指向当前审核版本；正式 NAS 操作仍走既有 Worker 和路径校验。
- 制作任务和列表提供“继续提交新版本”；不依赖选中最新历史版本才能看到镜头提交入口。未完成提交恢复和原草稿保护继续有效。已返修的历史交付显示为历史资料，不再提供旧最终版本重新发布按钮。
- 创建后直接分配沿用已实现的自动目录准备，不强制制作内容、时长、计划时间或参考资料，不新增确认开工步骤。目录由系统自动准备，未就绪时不伪造可提交；目录就绪即可由当前活动制作人本人提交，管理人不能代提交。已通过任务收到正式反馈前不允许绕过完成状态自行提交。
- 本次与现有 VO、Controller、Service、DAO、PG 状态约束、审核动作、文件引用及最终交付租约逐项对齐：无新 API、权限码、表字段、迁移或业务目录。新增隔离 PG 测试位于现有 tests/module_shot_grid。旧版回退代码前应停止新提交和 Worker 并备份；已发送正式反馈和历史记录不得通过回退代码删除。

本轮验证与交付记录：
- 后端：`.venv/Scripts/python.exe -m pytest -q tests/module_shot_grid/test_version_submission_service.py tests/module_shot_grid/test_review_service.py tests/module_shot_grid/test_shot_crud_service.py tests/module_shot_grid/test_task_service.py tests/module_shot_grid/test_final_delivery_path_adapter.py --tb=short`：383 passed、12 skipped（既有不适用参数组合）。首轮 3 失败为旧“待审核禁止新轮次”断言及旧夹具缺少版本状态字段，更新后通过；日志 continuous-shot-backend-tests.log。
- 隔离 PostgreSQL：设置 SHOT_GRID_RUN_PG_TESTS=1，运行 test_continuous_shot_pg.py 最初 5 passed；补充旧 Worker fencing、已交付保留、关闭项目/归档镜头保护后，用 `-k 'complete_feedback or project_closed or shot_archived'` 为 3 passed / 4 deselected（含 1 个加强后复测），共 7 个不同用例有通过证据。覆盖空制作说明/无排期直接分配、自动目录准备、本人连续 V001→V002、旧版审核拒绝、通过后并发反馈、返修 V003→待审核再交 V004、历史问题处理说明不遗漏、再通过与分版本交付清单；同时验证创作者/无审核权限/过期锁/坏附件失败不改变已通过状态。初轮夹具的空值持久化、目录适配器方法名和审核候选参数不完整已修正。随机测试库均由夹具清理，没有修改本地演示业务数据。NAS 检查和发布 I/O 使用测试替身，该链路不是实际上传或真实 NAS E2E。日志 continuous-shot-pg.log、continuous-shot-pg-extra.log。
- 前端：versionSubmissionPanel/versionWorkspace/shotTaskFeedback/taskViews/shotViews 五文件首轮 218 passed；新增快捷入口和交付历史提示定向首轮 4 passed / 1 failed（只读测试账号未带审核权限，交付提示位于审核区）；补齐测试权限后 reviewViews/shotViews 相关 3 passed / 132 skipped。补测有重叠，不累计为全量测试数。日志 continuous-shot-frontend.log、continuous-shot-extra-frontend.log、continuous-shot-feedback-frontend.log。已有直接挂载夹具仍提示无 router-view，不将组件验证当作浏览器 E2E。
- 修改范围 Ruff check、Ruff format --check（9 文件）、ESLint --max-warnings=0 通过；Vite production build 通过，保留既有大包警告。最终清单适配器另验证旧 FINAL.json 不变、新版本清单创建及错误版本编号拒绝。
- 已重启仅本工作区 9099 后端，复用原 PostgreSQL/Redis/5174 前端。重启前确认无 pending/publishing/committing 本地提交；启动脚本的数据库 SELECT 1、前端代理/后端/Redis 检查通过。未执行验证码登录或完整浏览器 E2E，未操作公司 NAS、远程部署或推送。
- 备份 output/local-runtime/before-continuous-shot-submit-20261102.zip，补充审核页面备份 before-continuous-shot-review-view-20261102.zip。无 Git 元数据，git status 失败；通过备份比对和新增行空白检查代替 git diff --check。无数据库迁移或业务目录新增。


### 2026-11-02 提交目录按分项与版本分层（替代平铺布局）

- 新轮次镜头文件路径为项目冻结目录下 `SHOT/EPxxx/场次号/镜头号/Vxxx/业务文件名`；场次至少三位、镜头至少四位。资产为 `ASSET/类型/资产冻结目录/分项名称__分项ID/Vxxx/业务文件名`。分项名称按既有 Windows 文件名规则清洗并截取 80 字符，稳定 ID 防止字符清洗、长名称或归档后复用名称导致不同分项混放。版本号仍以每任务的保留序列分配，不使用版本数据库 ID。
- 同轮全部候选同目录、不同轮次隔离。旧提交快照、旧版本、文件引用均不迁移、不删除；失败重试/正式提交只允许本任务精确匹配的新旧两种布局。旧版本显式追加读取该版本冻结原文件目录，不能把同一历史轮次拆到两个布局。新轮次一律新布局。
- 复用原提交 Outbox 和 Worker，不增加 API、表字段、迁移、权限或业务目录。版本受理冻结实际文件相对路径；事务外发布在既有项目根中逐段创建新目录，每段检查 reparse/symlink 与根目录约束。原 SHA-256、无覆盖、幂等、租约及 owner+attempt fencing 不变。原目录准备 Outbox 仍兼容 VIDEO 与父资产快照；不会为历史空目录自动执行删除。
- 最终交付由原文件父目录派生，因此新布局交付位于对应 `Vxxx/FINAL/`，旧布局仍按原位置；分版本交付清单策略保持。目标永久清理在原精确归属基础上同时核对该镜头 VIDEO 旧目录及 SHOT 四级新目录，不扩大到整场/整集；其他目标路径冲突仍失败关闭。这里只修改代码与隔离测试，不对本地演示或公司 NAS 执行实际删除。
- 版本文件 VO 增加可空 `folderRelativePath`，仅原始 review_media 投影冻结项目目录名与业务相对文件夹，拒绝异常路径，不暴露磁盘/容器绝对路径。原 nasPath、受保护下载与预览不变。镜头侧栏和版本文件入口在本机 DEV 优先使用该字段，通过 `demo-layout/<base64url相对目录>` 映射已配置的本地演示根；打开器再验证层级、目录段、磁盘根约束与链接。无字段旧响应继续兼容 ID 演示协议。非本机环境仍只预览 NAS 位置，不改变当前用户要求的本地模拟边界。
- 本次为兼容扩展；事实已核对 Submission/File DO、DAO 任务与文件归属、VO、审核交付适配器、目录和清理适配器、前端文件权限及现有打开器协议。无需数据库迁移；不搬移已有业务文件，回退代码前需停止提交/发布 Worker 并保留本次新布局的读取能力，不能以旧适配器继续消费新路径快照。


本轮验证与本地交付：
- 后端定向命令 `.venv/Scripts/python.exe -m pytest -q tests/module_shot_grid/test_version_submission_service.py tests/module_shot_grid/test_version_publish_path_adapter.py tests/module_shot_grid/test_final_delivery_path_adapter.py tests/module_shot_grid/test_target_purge_path_adapter.py tests/module_shot_grid/test_storage_path_adapter.py tests/module_shot_grid/test_version_nas_path.py --tb=short`：最终 152 passed / 2 skipped。初轮遗漏旧镜头目录快照必填校验已补回。随后新增版本内 FINAL 和精确镜头清理用例，对 final_delivery_path_adapter / target_purge_path_adapter 两文件定向复测 13 passed（与前一组重叠）。review_service / version_publish_worker_service 另 112 passed / 12 skipped。日志 version-folders-tests.log、version-folders-review-tests.log。
- 隔离 PostgreSQL（SHOT_GRID_RUN_PG_TESTS=1）：continuous_shot_pg / append_candidates_pg / target_purge_graph_pg 的 complete_feedback、real_append_preserves、exclusive_files 最终 3 passed / 14 deselected；新增 two_asset_items、legacy_pending 两例通过。共 5 个不同场景验证镜头连续轮次及新旧目录精确清理范围、两个资产分项各自 V001/V002、旧目录追加、引用与审核保护。初轮两个连接超时和补测夹具 task_id 名称错误分别经重跑/修正后通过；随机测试库均清理，未修改演示业务数据。日志 version-folders-pg-final.log、version-folders-assets-pg.log。PG 发布 I/O 为替身；临时本机文件适配器测试另验证真实字节复制、SHA-256、重入无覆盖和目录隔离，不是公司 NAS 验收。
- 前端 `node node_modules/vitest/vitest.mjs run tests/unit/folderOpener.spec.js tests/unit/versionFolderButton.spec.js --reporter=dot` 23 passed；更新入口字段断言后，versionFolderButton / shotResultsPanel 两文件 21 passed（重叠不累加）。修改范围 ESLint --max-warnings=0、17 个 Python 文件 Ruff check 和 format --check 通过。Vite production build 成功，保留既有大包警告。日志 version-folders-frontend.log、version-folders-entrances.log、version-folders-build.log。
- Windows 打开器 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File shot-grid-frontend/public/shot-grid-folder-opener.ps1 -Mode Test` 验证 3 个命名目录、5 个非法层级及旧协议/NAS 2 合法、24 非法请求。已备份旧 exe 并更新当前用户安装，保留原 DemoRoot。通过运行脚本 verify-version-folders-demo.ps1 真正在既有 folder-preview/目录分层演示 下创建镜头 V001/V002、资产正面 V001/V002 和侧面 V001 演示副本，没有打开 Explorer、连接公司 NAS 或写业务记录。此前直接在 PowerShell 7 编译演示源码因引用差异失败，改用 Windows PowerShell 5.1 脚本验证成功，不把失败输出当作目录创建证据。
- 本地重启前确认没有活动提交；仅重启本工作区 9099 后端。启动脚本使用 PowerShell 7（Windows PowerShell 5.1 不能解析其现有编码），最终数据库 SELECT 1、Redis、前端代理检查成功。运行中 OpenAPI 已包含 folderRelativePath，三个相关前端资源 HTTP 200。未执行浏览器自动化、真实 HTTP 上传或完整 E2E。
- 无 Git 元数据，git status 失败；代码备份 before-version-folders-20261102.zip，打开器备份 before-version-folders-opener-20261102.exe 均位于 output/local-runtime。按备份比对新增行无尾随空白，保留全部原目录与业务文件；无数据库迁移、远程发布或推送。


### 2026-11-02 交付清单默认隐藏（Windows）

- 最终交付保留原 FINAL.json / FINAL-Vxxx.json 名称、内容、数据库路径与校验规则；文件与清单发布并验证成功后，Windows 设置 FILE_ATTRIBUTE_HIDDEN，保留其他属性。重入复用与文件竞争恢复路径也设置隐藏。媒体成果不隐藏，隐藏失败仅记录通用警告，不把完整交付误报为失败。
- 该展示属性仅适用于 Windows 后端/本机示例；Linux/CIFS 不声称具有相同隐藏行为。资源管理器启用“隐藏的项目”时仍能看到记录。没有删除记录、改迁移、改变文件权限或新增业务目录。
- 已隐藏本地“目录分层演示”镜头及资产正面分项 V002/FINAL 中的两份清单，并验证隐藏标志和 SHA-256 未变。`python -m pytest -q tests/module_shot_grid/test_final_delivery_path_adapter.py --tb=short` 6 passed，覆盖新发布/重复发布隐藏、清单不变及媒体可见；修改两文件 Ruff check --fix 与 format 通过。确认无活动提交后仅重启本工作区后端，启动脚本数据库/Redis/代理检查通过。未进行正式 NAS 或浏览器完整 E2E。
- 代码和文档备份 output/local-runtime/before-hide-final-manifest-20261102.zip。无 Git 元数据，按备份比较新增行空白。


### 2026-11-03 故事板、人员任务与制作排期简化

- 镜头故事板按集/场次分组，可折叠；小/中/大图使用固定最小卡宽，制作内容最多两行，卡片显示时长、制作人、状态。现有任务问题接口按权限返回真实待处理反馈数，失败显示重试，不把失败当零。卡片 ElCheckboxGroup 复用列表的选择范围和批量反馈/周期/制作人动作，折叠场次不偷偷清除已选镜头；侧栏入口继续 canLeave 草稿保护。
- 资产卡片展开“制作分项”才调用现有 GET /projects/{projectId}/assets/{assetId}/items；核对响应项目和父资产，按当前状态、制作人、制作周期筛选活动分项。分项显示名称、制作人、状态，点击打开同一成果侧栏；刷新资产上下文、关闭、切项目取消旧读取，失败可重试。列表父资产统计与分页含义不变。
- “人员泳道”显示名改为“人员任务”，“任务甘特”改为“制作排期”，内部 mode=swimlane/gantt 与路由参数保持。人员行增加当前窗口、当前筛选下的状态数量，不当作完整个人工作量。默认日刻度为本周一零点至下周一零点，查询继续半开区间；明确传入的日期范围不变。镜头制作排期默认按场次分组；资产任务继续明确展示资产名与制作分项，支持原负责人/类型等分组。
- 关键字、制作人、状态常驻；优先级、集/场次、资产类型、重叠/延后及基线对比收进更多筛选，按目标类型显示适用项。只看我的、有反馈复用同一 ElForm 校验与原 assigneeUserIds/taskStatuses=revision；反馈/通过仅改显示标签，不修改状态码。制作人选项合并当前项目已有成员，不能仅因没有排期从筛选中消失。已逾期仍按服务端时间判断，延后仍比较首次基线，两者不混用。
- 未设周期任务直接显示在图表上方并按制作人分组，复用现有 schedule/unscheduled 查询，保留项目、类型、制作人、状态、业务周期等条件；此接口不受时间轴窗口、到期、重叠或延后显示筛选影响，页面明确提示。展示上限高度 250px，超过首批 100 项可继续加载；100 是网络批次，不限制可查看总量。无有效制作人/尚未创建任务/已完成项依照原后端范围不进入此列表。未设周期不构成提交门禁，目录准备与本人提交权限保持。
- 镜头/资产页面点击排期条或未设周期任务，使用已有成果、反馈、参考侧栏；独立项目排期页保留原排期详情。取消离开有草稿的侧栏时不切换选中高亮。排期修改继续 editableAllowed 与后端 allowedActions 双条件及原锁版本、原因、重叠确认，不增加开工步骤、不改派他人。
- 同页切回排期记录日期、分组、筛选和画布位置，按用户、权限、项目、目标类型和外部筛选匹配后恢复；不写浏览器持久化，不跨项目复用旧状态。故事板尺寸及折叠状态在当前列表实例内保留。
- 对齐依据：现有 schedule query/target VO、TaskSchedule DAO/Service 的未设周期条件和 target.name=资产名-分项、getAssetItems VO 与 AssetTreeTable 的状态/任务字段、现有列表 allowedActions、任务 issues 接口、ShotResultsPanel 离开保护。仅前端兼容调整，不新增 API、权限、数据库结构、依赖或业务文件夹。


本轮验证与交付记录：

- 在 shot-grid-frontend 执行 `node node_modules/vitest/vitest.mjs run tests/unit/alternateViews.spec.js tests/unit/scheduleBoard.spec.js tests/unit/scheduleWindow.spec.js tests/unit/schedulePresentation.spec.js tests/unit/personnelSwimlane.spec.js tests/unit/shotViews.spec.js tests/unit/assetViews.spec.js --reporter=dot`：7 文件 293 passed。覆盖故事板场次折叠、图大小、跨场次选择、成果侧栏、未设周期分页/失败重试/迟到响应、分项过滤/归属、表单校验/快捷筛选/重置、草稿取消不切高亮、同页排期状态恢复及原列表业务回归。日志 alternate-views-final.log。初轮失败为旧名称、旧日期窗口、旧提示及尚未同步的历史任务标签断言，已更新；没有恢复旧开工门禁。
- 最后补齐未排期制作人选项、资产刷新后重载分项及筛选加载保护后，执行 `node node_modules/vitest/vitest.mjs run tests/unit/alternateViews.spec.js tests/unit/scheduleBoard.spec.js --reporter=dot`：26 passed，与前组有重叠，不累计为 319 个用例。日志 alternate-views-followup.log。原直接挂载页面夹具仍有无 router-view 的守卫警告；超长关键字测试出现预期 async-validator 提示，不代表浏览器 E2E。
- 执行 `node node_modules/eslint/bin/eslint.js src/views/shot/ShotListView.vue src/views/asset/AssetListView.vue src/views/asset/components/AssetCardItems.vue src/views/schedule/ScheduleBoard.vue src/views/schedule/components/ScheduleToolbar.vue src/views/schedule/components/PersonnelSwimlane.vue src/views/schedule/components/UnscheduledTaskDrawer.vue src/views/schedule/scheduleWindow.js src/views/schedule/schedulePresentation.js tests/unit/alternateViews.spec.js tests/unit/scheduleBoard.spec.js tests/unit/scheduleWindow.spec.js tests/unit/personnelSwimlane.spec.js tests/unit/shotViews.spec.js tests/unit/assetViews.spec.js --max-warnings=0`：通过。检查新面板与排期工具栏不存在 @submit/native-type=submit 业务入口，实际组件测试验证按钮、校验、加载保护和重置。
- 执行 `node node_modules/vite/bin/vite.js build --mode production`：最终构建通过，日志 alternate-views-build-final.log；保留原有超过 500 kB 的构建警告，没有提高阈值。5174 上镜头、资产、排期及分项卡片模块 HTTP 200，仅表示本地编译服务可用。
- 未执行浏览器自动化、完整 E2E、真实上传/审核/NAS 写入、全量后端测试；本次不修改后端业务或数据库。保持现有文件架构，新文件仅为现有 components/AssetCardItems.vue 和 tests/unit/alternateViews.spec.js，没有新增业务目录。
- 当前工作区无 .git，`git status --short` 失败，不能有效执行 git diff --check。变更前备份 before-alternate-views-20261103.zip 与 before-alternate-views-docs-20261103.zip 位于 output/local-runtime；按备份对比确认 15 个源码/测试文件变化，新增行无尾随空白。没有提交、推送或远程部署。

### 2026-11-03 制作排期批量修改周期

- 人员任务与制作排期的共享工具栏增加“批量修改周期”。候选为当前时间轴可见任务与当前已加载的未设周期任务，按 taskId 去重并核对项目；不隐式扩展到其他项目、未加载页或其他时间窗口。未设周期列表仍遵循原接口过滤口径。
- ElDrawer 内使用 ElForm、ElTable 原生 selection/selectable/row-key 和公开选择方法；初始不勾选，支持统一周期应用到勾选项或逐项编辑，每次最多 100 项。仅校验和保存所选行，未变周期跳过；调整说明选填。无 schedule 动作、已通过、项目不匹配或锁版本无效的行不可选择。保存期间阻止重复提交、关闭和页面离开；草稿离开保留确认。
- 对齐现有 PUT /shot-grid/tasks/{taskId}/schedule、TaskSchedule VO/Controller/Service、Axios 与 createIdempotencyState。仍由后端检查登录、shotgrid:task:schedule 权限、director/全部范围、有效制作人、项目/任务可写状态和 lockVersion。逐项使用独立幂等键与打开时冻结的版本，修改不改变制作人或任务状态，不覆盖既有首次排期基线；未设周期首次保存仍按原服务冻结基线。无 API、数据库、依赖或业务目录新增。
- 批量由多个独立事务顺序组成，并非整批原子提交。任何请求失败或结果身份/版本/日期不符时立即停下，保留已成功项并显示未执行项；不自动重试、不自动替换锁号，关闭后刷新核对。项目、筛选、身份或权限变化后不再提交剩余项，已发出的请求仍依其服务端事务结果处理。
- 本次核对确认当前服务允许制作人排期重叠，仅记录实际重叠供查询和审计，不要求二次确认；更早文档的“重叠确认”不代表当前行为。本次不增加此门禁，也不恢复确认开工或排期必填步骤。
- 定向验证：Vitest scheduleBatch / scheduleBoard / scheduleMutation / alternateViews 共 37 个不同用例通过（首轮其他三文件 30 passed，新测试修正公开 expose 访问与校验提示延时后单独 7 passed）。后端 `.venv/Scripts/python.exe -m pytest tests/module_shot_grid/test_task_schedule_service.py -q` 为 14 passed，包含权限、锁冲突、幂等、首次基线、重叠和未变更校验。未写入演示业务数据。
- 本次 5 个 Vue 文件与 2 个测试文件 ESLint --max-warnings=0 通过；`node node_modules/vite/bin/vite.js build --mode production` 成功，保留既有大包警告。表单作用域没有原生 submit 入口。组件夹具的无 router-view 守卫提示和重复全局组件注册提示不作为运行失败或 E2E 证据。未执行浏览器自动化或完整 E2E。
- 工作区无 Git 元数据，无法执行有效 git diff --check；修改前备份 output/local-runtime/before-schedule-batch-20261103.zip。只在既有目录添加 ScheduleBatchDialog.vue 与 scheduleBatch.spec.js；未新增业务文件夹、推送或部署。验证日志为 schedule-batch-tests.log、schedule-batch-followup.log、schedule-batch-backend-tests.log、schedule-batch-build.log。

### 2026-11-03 镜头与资产定稿展示

- 兼容扩展现有列表查询/响应，不新增接口路径、业务目录、数据库表字段或迁移。镜头列表和资产分项新增可空 approvedVersion（versionId/versionNo/versionStatus/deliveryStatus/approvedTime）；来源为当前任务的 final 版本或 sg_final_delivery 已有通过记录，按版本号倒序取最近一次。退回反馈会改版本状态为 rejected，不能据此丢弃原通过记录。摘要不提供文件或磁盘路径，预览继续版本详情鉴权与受保护文件服务。
- 镜头/资产 GET 列表支持可空 hasFinal 布尔值，在服务端分页前筛选。true=存在通过记录（含历史），false=完全没有通过记录，省略=全部。资产以活动且未删除分项中是否存在记录匹配父资产，不把父级聚合状态等同于分项定稿；分项列表仍保留完整内容。新 approvedItemCount 为有通过记录的活动分项数；finalizedItemCount 只统计当前 completed 且版本 final、交付 published 的活动分项，前端父级显示“已定稿 x/y”。已有 completed 等状态计数语义不变。
- 列表缩略图/分项显示定稿标识与版本号，重新反馈时显示“修改中 · 上次定稿”。仅 published 显示绿色定稿；pending/publishing 显示整理中，failed 显示整理失败，没有交付记录显示归档待核对。列表缩略图继续绑定最新版本，历史定稿明确标注“上次”，点击缩略图后按权限打开定稿预览。
- 共用成果侧栏默认读取最近通过版本及其已确认候选，显示通过日期和提交内容；其余版本默认折叠，历史版本、各版本反馈、最新版本追加反馈及制作参考保持可访问。历史定稿在首批版本页之外时使用现有版本详情接口单独鉴权读取，检查 taskId/projectId/versionId；加载失败提供重试，不伪装为空成果。不自动播放；缩略图主动点击才弹出预览。切任务、切项目、权限变化及迟到预览响应继续隔离，离开评论草稿仍需确认。
- “打开定稿文件夹”仅在 published 且候选匹配时启用。依据既有交付契约，FINAL 位于该版本原文件目录的子目录；本地模拟通过现有 demo-layout 协议仅额外允许有效旧/新业务层级末尾一个 FINAL，保留根目录、设备名、路径穿越、reparse 校验。当前仍是本机模拟副本；非本机仍为只读位置演示，不连接公司 NAS。未新增发布/重试权限，不改 Worker、审计、文件引用、摘要、审核流程或原始文件。
- 对齐代码：Shot/Asset CRUD VO、DAO、Service，sg_version 与 sg_final_delivery DO，review_service._enqueue_final_delivery 的 source.parent/FINAL 规则、版本详情的 finalDelivery 和 folderRelativePath、现有 Axios/权限/本地打开器。PostgreSQL 只读查询在当前演示项目验证两种 hasFinal 结果数量之和等于完整列表、投影可校验、活动分项计数关系成立；事务只读并回滚，未修改业务数据。

验证记录：
- 后端首轮 Shot/Asset DAO、Service、VO 六文件 282 passed，1 个旧 lateral 数量断言失败；同步增加定稿投影的断言。随后 DAO、Asset Service、Shot/Asset Router 五文件 159 passed，1 个既有资产路由数量断言失败（关联接口早已存在但旧断言为 12）；补齐两个关联接口权限/范围断言后 Asset Router 16 passed。新增查询检查覆盖项目/任务隔离、历史通过记录、分页前过滤及活动分项范围。日志 final-display-backend.log、final-display-backend-focus.log、final-display-router.log；重叠用例不累加。
- 前端首轮 shotResultsPanel/shotViews/assetViews/folderOpener/alternateViews 为 283 passed，2 个旧 UI 数量/文案断言失败；同步后资产定向 3 passed。新增定稿展示与侧栏测试 27 passed，最后定稿/故事板回归 11 passed（含重叠），覆盖交付四态、历史定稿在分页外、详情失败、指定候选、筛选与重置、本地 FINAL 层级与越界拦截。版本展示文案测试同步为“定稿”。日志 final-display-frontend.log、final-display-focus.log、final-display-asset-focus.log、final-display-last-check.log、final-display-version-label.log。
- 修改作用域 ESLint --max-warnings=0、Python Ruff check/format 通过。Vite production build 成功，保留既有大包警告。无原生 submit 业务入口。组件测试存在原有非 router-view 守卫警告，不代表浏览器验证。
- Windows 打开器 -Mode Test：6 个有效命名层级（含 FINAL）、7 个非法层级、2 个合法 NAS 与 16 个非法请求、8 个非法旧模拟请求检查通过；未打开 Explorer。备份旧 exe 后更新本用户安装，保留 DemoRoot。确认无活动提交后仅重启本工作区 9099 后端，数据库 SELECT 1、Redis/前端代理通过；运行中 OpenAPI 已含 approvedVersion/finalizedItemCount，三个相关 Vite 资源 HTTP 200。
- 未执行浏览器自动化、完整 E2E、实际审核/上传/公司 NAS 写入。无 Git 元数据，git status 失败，无法执行有效 git diff --check；源码备份 before-final-display-20261103.zip、打开器 before-final-display-opener-20261103.exe 与验证日志均在原 output/local-runtime。未推送或部署到远程。


### 2026-11-11 每日多平台记录与产出统计（实施对齐）

- 兼容扩展：在现有 DO/VO/DAO/Service/Controller 及 Vue/Element Plus 目录增加每日记录，不新增业务目录。PostgreSQL 迁移 20261111_43，基于 20261102_42；初始化 SQL 同步。新增 sg_daily_record，task_id/project_id 复合 FK 与任务删除级联；平台积分 NUMERIC(16,4)，实际 0 不回退估算，日期用 DATE，时间沿用 TIMESTAMP(0)。
- 新权限 shotgrid:daily:write（本人记录读写）和 shotgrid:daily:stats（项目统计），迁移将已有任务列表角色授予本人记录、已有排期角色授予统计；仍由当前项目成员/管理范围及当前制作人校验，角色不跨项目扩大。菜单由既有导航查询返回。现有会话需刷新权限或重新登录。
- 一天/任务/本人/平台/账号/模型/类型一条累计记录；不同平台独立，单次保存最多 30 行原子事务，UUID 防重复、lockVersion 防覆盖；记录可补填、改正、作废，保留历史，不设日报审批。只关联已有任务，不产生任务/版本/文件。
- 明细与统计按项目和日期（含首尾，最大 366 天）查；积分按平台分组，不提供跨平台积分总数；生成图片和视频分开。提交轮次与通过任务数从版本/交付事实单独计算，不与记录 join，不归因到平台。通过统计表示期间曾通过的不同任务，不是当前完成数量。
- 截图上传不作为首版步骤，备注选填；不接外部平台自动扣费。仅支持 PostgreSQL；本轮验证结果在实施后追加。


实施与验证结果（2026-11-11）：
- 已新增每日记录 /daily-records 与产出统计 /production-statistics；菜单来自 sys_menu 和现有 navigation，工作台及本人任务有快捷入口。当前项目范围继承路由和会话。多平台行一次保存，实际积分/单次估算二选一，免费填 0；支持补填、修改、作废、修改历史和 Excel 导出，截图及审核不作为填写步骤。常用选择在当前用户/项目会话中保留。
- 统计包含按平台总量、平台/人员/图片视频类型分组；提交轮次按 submitted_time，期间曾通过任务按 approved_time 去重，与消耗记录不 join、不按平台归因；平台筛选不改变这两个任务指标，界面已注明。实际与估算分别标记；不同平台不合计。
- 新旧代码对比备份 before-daily-records-20261111.zip；数据库备份 before-daily-records-*.dump；已有本地演示库由 42 正常升级至 43，保留原业务数据。未对正式环境或 NAS 操作，未新增演示消耗数据。
- tests/module_shot_grid/test_daily_records.py：3 passed，含两个真实随机隔离 PostgreSQL 测试，覆盖精度/免费0、本人/他人/项目范围、伪造统计权限但无管理角色拒绝、UUID 并发重放、唯一键、乐观锁、历史、作废、整组失败回滚、日期过滤；临时库清理。导航 DAO/Service 6 passed；旧元数据测试的 35 表及“所有业务 FK 均 RESTRICT”断言已落后于评论/资产关联等扩展，补为38表并精确列举允许级联的关系后 metadata 15 passed。没有放宽业务写权限。
- 前端每日记录组件3例通过：Element Plus Form 必填失败不请求、多平台一次保存/实际0/失败保留/UUID稳定、统计首屏读取。routeRegistry 3例通过，覆盖新白名单。组件夹具有既有重复注册及非 router-view 守卫警告，不等同真实浏览器路由验收。
- 修改范围 ESLint、Ruff 检查通过；format 发现 schema.py 长行后已格式化。业务前端构建成功，保留既有大包警告；最后局部表单 prop 调整由组件测试验证。
- 本机服务重启后数据库/Redis/前端代理通过，运行中 OpenAPI 有3条新增路径（4个操作），新页面 Vite 模块 HTTP200。未登录请求按现有平台协议返回HTTP200、业务code401，并未获得记录。只读验证真实角色菜单：admin有记录/统计，creator_demo仅每日记录；本月示例源版本自动返回4次提交、2个曾通过任务。现有会话需重新登录刷新权限。
- 未运行全量E2E、人工浏览器验收、真实平台积分API或正式部署；没有读取真实平台账单，平台名称自由填写，大小写/多余空白规范化，同平台别名暂由团队约定。日期范围最多366天，明细50条一页，单次保存最多30行，导出最多10000条且逐页查询（导出期间有他人修改时不是数据库快照）。
- 2026-11-03交接压缩包仍为当时快照，不含本次功能；下次交接须重新打包当前代码及43迁移。

### 2026-11-18 多文件最终交付

审核通过接受非空、无重复的当前版本候选数组 `selectedCandidateIds`，旧客户端仍可提交 `selectedCandidateId`。首项供既有主文件、封面与单候选投影使用。一次审核只产生一条同周期 FINAL Outbox，其他文件快照记录在 `additional_files`，响应通过 `finalDelivery.additionalFiles` 返回。多文件历史清单使用 `files`，CURRENT 使用 `finalNasRelativePaths`；全部文件校验成功后才发布清单，重试复用匹配文件，撤销整批且保留历史。单文件沿用既有清单。迁移版本为 `20261118_45`。发布时须停旧 Worker、升级数据库并使用支持多文件的后端；已产生多文件历史时禁止降级到单文件 Worker。

## 制作人反馈消息

审核退回（含批量）按版本和接手制作人保存一次完整反馈，事件键为 reject:<actionId>。正式追加使用 append:<noteId>。数据库以收件人和事件键作唯一约束。消息正文保存发送时的问题、复核说明、时间点、标注和受保护附件引用。项目成员资格和制作人角色在读取时复核。

制作平台沿用 /realtime/ws。个人主题 shot-grid.inbox 只接受当前身份的 userId，事件只提示客户端重新查询。GET /shot-grid/my-messages/unread 返回未读数 count、最新未读消息 ID latestId 和包含已读记录的可见消息总数 total。GET /shot-grid/my-messages 接受 page、size 和可选 focus，按发送顺序倒序返回 rows、page、total。PUT /shot-grid/my-messages/{messageId}/read 只标记本人的该条记录，重复点击保留首次阅读时间。

制作人从“我的任务 → 我的消息”逐行查看全文及附件。同一窗口聚合未读提醒；断线期间发布的消息在重连后补查，查看消息不改变任务状态。迁移 20261118_46 从启用时起记录反馈，不回填历史审核。

资产成果通过版本 NAS 凭证打开。默认签发所选文件的源目录，传 location=final 时只签发该文件当前已发布且有效的定稿目录。服务端按候选及源文件编号匹配归档快照，版本文件的 finalNasPath 仅在匹配时返回；两类请求均不接受客户端路径。
