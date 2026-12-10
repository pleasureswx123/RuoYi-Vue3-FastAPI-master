from datetime import date, datetime
from typing import Literal

from pydantic import ConfigDict, Field, StrictBool, field_validator, model_validator

from module_shot_grid.entity.vo.common_vo import (
    ShotGridApiModel,
    ShotGridLockVersionModel,
    ShotGridProductionQueryModel,
)
from module_shot_grid.entity.vo.project_reference_vo import ShotGridProjectReferenceFileModel

TaskKind = Literal['shot_video', 'asset_image']
TaskStatus = Literal['not_started', 'preparing', 'in_progress', 'pending_review', 'revision', 'completed']
TaskPriority = Literal['low', 'normal', 'high', 'urgent']
SQL_BIGINT_MAX = 9_223_372_036_854_775_807


def _normalize_optional_text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError('任务文本字段必须是字符串')
    normalized = value.strip()
    return normalized or None


class ShotGridTaskFilterModel(ShotGridProductionQueryModel):
    """任务列表共用筛选条件。"""

    task_kind: TaskKind | None = Field(default=None, description='任务类型')
    task_status: (
        Literal[
            'pending_schedule', 'not_started', 'preparing', 'in_progress', 'pending_review', 'revision', 'completed'
        ]
        | None
    ) = Field(default=None, description='任务状态')
    unfinished_only: bool = Field(default=False, description='仅查询未完成任务，与具体状态取交集')
    due_date_from: date | None = Field(default=None, description='截止日期下界')
    due_date_to: date | None = Field(default=None, description='截止日期上界')
    priority: TaskPriority | None = Field(default=None, description='任务优先级')
    order_by_column: Literal['taskId', 'dueDate', 'priority', 'createTime', 'updateTime', 'shotNo', 'workbench'] = (
        Field(
            default='updateTime',
            description='排序字段',
        )
    )

    @model_validator(mode='after')
    def validate_due_date_range(self) -> 'ShotGridTaskFilterModel':
        if self.due_date_from is not None and self.due_date_to is not None and self.due_date_from > self.due_date_to:
            raise ValueError('dueDateFrom 不能晚于 dueDateTo')
        return self


class ShotGridTaskListQueryModel(ShotGridTaskFilterModel):
    """项目内任务分页查询。"""

    assignee_user_id: int | None = Field(
        default=None,
        gt=0,
        le=SQL_BIGINT_MAX,
        description='负责人用户ID',
    )
    scope: Literal['project', 'mine'] = Field(default='project', description='项目范围或本人范围')


class ShotGridMineTaskListQueryModel(ShotGridTaskFilterModel):
    project_id: int | None = Field(default=None, gt=0, le=SQL_BIGINT_MAX)

    """工作台跨项目“我的任务”查询；负责人范围由服务端强制。"""


class ShotGridTaskUpdateModel(ShotGridLockVersionModel):
    """修改未开始任务的要求、优先级和截止日期的完整快照。"""

    model_config = ConfigDict(extra='forbid')

    requirements: str | None = Field(description='制作要求，显式 null 表示清空')
    priority: TaskPriority = Field(description='任务优先级')
    due_date: date | None = Field(description='截止日期，显式 null 表示清空')

    @field_validator('requirements', mode='before')
    @classmethod
    def normalize_requirements(cls, value: object) -> str | None:
        return _normalize_optional_text(value)


def validate_assignees(ids: list[int]) -> list[int]:
    if not ids or len(ids) != len(set(ids)) or any(i <= 0 or i > SQL_BIGINT_MAX for i in ids):
        raise ValueError('制作人必须是不重复的有效用户ID，且至少选择一人')
    return ids


class ShotGridAssignedUsersModel(ShotGridApiModel):
    assignee_user_id: int = Field(gt=0, le=SQL_BIGINT_MAX)
    assignee_user_ids: list[int] | None = None

    @model_validator(mode='before')
    @classmethod
    def normalize_assignees(cls, values: object) -> object:
        if isinstance(values, dict):
            ids = values.get('assigneeUserIds', values.get('assignee_user_ids'))
            if isinstance(ids, list) and ids and 'assigneeUserId' not in values and 'assignee_user_id' not in values:
                return {**values, 'assigneeUserId': ids[0]}
        return values

    @model_validator(mode='after')
    def check_assignees(self) -> 'ShotGridAssignedUsersModel':
        if (
            self.assignee_user_ids is not None
            and validate_assignees(self.assignee_user_ids)[0] != self.assignee_user_id
        ):
            raise ValueError('制作人字段不一致')
        return self


class ShotGridTaskAssignModel(ShotGridAssignedUsersModel):
    """首次分配或受控改派任务。"""

    model_config = ConfigDict(extra='forbid')

    task_description: str | None = Field(default=None, description='可选制作要求')
    priority: TaskPriority | None = Field(default=None, description='可选任务优先级；首次分配默认 normal')
    due_date: date | None = Field(default=None, description='可选截止日期')
    task_lock_version: int | None = Field(
        default=None,
        ge=0,
        description='已有任务改派时必填；首次分配时必须为空',
    )

    @field_validator('task_description', mode='before')
    @classmethod
    def normalize_task_description(cls, value: object) -> str | None:
        return _normalize_optional_text(value)

    @model_validator(mode='after')
    def reject_explicit_null_priority(self) -> 'ShotGridTaskAssignModel':
        if 'priority' in self.model_fields_set and self.priority is None:
            raise ValueError('priority 不能显式为空')
        return self


class ShotGridShotTaskBatchAssignItemModel(ShotGridApiModel):
    """批量分配中的镜头及其当前任务锁版本。"""

    model_config = ConfigDict(extra='forbid')

    shot_id: int = Field(gt=0, le=SQL_BIGINT_MAX)
    task_lock_version: int | None = Field(default=None, ge=0)


class ShotGridShotTaskBatchAssignModel(ShotGridAssignedUsersModel):
    """批量创建或改派镜头任务；整个请求在同一事务内完成。"""

    model_config = ConfigDict(extra='forbid')

    assignee_user_id: int = Field(gt=0, le=SQL_BIGINT_MAX)
    items: list[ShotGridShotTaskBatchAssignItemModel] = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def validate_unique_shots(self) -> 'ShotGridShotTaskBatchAssignModel':
        shot_ids = [item.shot_id for item in self.items]
        if len(shot_ids) != len(set(shot_ids)):
            raise ValueError('批量分配不能包含重复镜头')
        return self


class ShotGridShotTaskBatchAssignResultModel(ShotGridApiModel):
    """镜头任务批量分配结果。"""

    assigned_shot_ids: list[int]
    assigned_count: int = Field(ge=1)
    created_task_count: int = Field(ge=0)
    reassigned_task_count: int = Field(ge=0)


class ShotGridAssetItemTaskBatchAssignItemModel(ShotGridApiModel):
    """批量分配中的资产制作分项及其当前任务锁版本。"""

    model_config = ConfigDict(extra='forbid')

    asset_item_id: int = Field(gt=0, le=SQL_BIGINT_MAX)
    task_lock_version: int | None = Field(default=None, ge=0)


class ShotGridAssetItemTaskBatchAssignModel(ShotGridApiModel):
    """批量创建或改派资产制作分项任务；整个请求在同一事务内完成。"""

    model_config = ConfigDict(extra='forbid')

    assignee_user_id: int = Field(gt=0, le=SQL_BIGINT_MAX)
    items: list[ShotGridAssetItemTaskBatchAssignItemModel] = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def validate_unique_items(self) -> 'ShotGridAssetItemTaskBatchAssignModel':
        item_ids = [item.asset_item_id for item in self.items]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError('批量分配不能包含重复资产制作分项')
        return self


class ShotGridAssetItemTaskBatchAssignResultModel(ShotGridApiModel):
    """资产制作分项任务批量分配结果。"""

    assigned_asset_item_ids: list[int]
    assigned_count: int = Field(ge=1)
    created_task_count: int = Field(ge=0)
    reassigned_task_count: int = Field(ge=0)


class ShotGridTaskStartModel(ShotGridLockVersionModel):
    """管理人员针对镜头或资产制作分项确认开工。"""

    model_config = ConfigDict(extra='forbid')

    shot_lock_version: int | None = Field(default=None, ge=0)
    assets_confirmed: StrictBool = False
    asset_lock_version: int | None = Field(default=None, ge=0)
    asset_item_lock_version: int | None = Field(default=None, ge=0)
    start_confirmed: StrictBool = False
    priority: TaskPriority | None = Field(default=None, description='开工时确认的优先级，省略保留原值')
    expected_start_time: datetime | None = Field(
        default=None, description='旧客户端兼容字段；开工请求不得提交，须先单独保存排期'
    )
    expected_end_time: datetime | None = Field(default=None, description='旧客户端兼容字段；开工只读沿用已保存排期')

    @model_validator(mode='after')
    def validate_expected_times(self) -> 'ShotGridTaskStartModel':
        start, end = self.expected_start_time, self.expected_end_time
        if (start is None) != (end is None):
            raise ValueError('请同时选择预期开始时间与结束时间')
        if start is not None and end is not None:
            if start.tzinfo is not None or end.tzinfo is not None:
                raise ValueError('预期制作时间请使用业务本地时间，不附加时区')
            if start.microsecond or end.microsecond:
                raise ValueError('预期制作时间最多精确到秒')
            if end <= start:
                raise ValueError('预期结束时间必须晚于开始时间')
        if 'priority' in self.model_fields_set and self.priority is None:
            raise ValueError('priority 不能显式为空')
        return self


class ShotGridTaskProjectSummaryModel(ShotGridApiModel):
    """任务所属项目摘要。"""

    project_id: int
    project_code: str
    project_name: str
    project_status: Literal['preparing', 'active', 'completed', 'archived']


class ShotGridTaskAssigneeModel(ShotGridApiModel):
    """任务负责人摘要；历史任务的成员缩写允许为空。"""

    additional_user_ids: list[int] = Field(default_factory=list)
    additional_names: list[str] = Field(default_factory=list)

    user_id: int
    user_name: str | None = None
    nick_name: str | None = None
    producer_code: str | None = None
    member_status: Literal['active', 'removed'] | None = None


class ShotGridTaskTargetModel(ShotGridApiModel):
    """镜头或资产制作分项目标摘要。"""

    target_type: Literal['shot', 'asset_item']
    target_id: int
    target_name: str
    target_description: str | None = None
    lifecycle_status: Literal['active', 'archived'] | None = None
    episode_id: int | None = None
    episode_no: int | None = None
    episode_code: str | None = None
    scene_id: int | None = None
    scene_no: int | None = None
    scene_code: str | None = None
    scene_name: str | None = None
    shot_id: int | None = None
    shot_no: int | None = None
    shot_code: str | None = None
    asset_id: int | None = None
    asset_type: Literal['Character', 'Environment', 'Prop'] | None = None
    asset_name: str | None = None
    asset_item_id: int | None = None
    production_item: str | None = None


class ShotGridTaskVersionSummaryModel(ShotGridApiModel):
    """任务版本摘要。"""

    version_id: int
    version_no: int
    version_number: str
    version_status: Literal['pending_review', 'rejected', 'final']
    submitted_time: datetime


class ShotGridTaskListItemModel(ShotGridApiModel):
    """任务列表项。"""

    task_id: int
    task_name: str
    task_kind: TaskKind
    task_status: TaskStatus
    priority: TaskPriority
    due_date: date | None = None
    expected_start_time: datetime | None = None
    expected_end_time: datetime | None = None
    baseline_start_time: datetime | None = None
    baseline_end_time: datetime | None = None
    requirements: str | None = None
    project: ShotGridTaskProjectSummaryModel
    assignee: ShotGridTaskAssigneeModel
    target: ShotGridTaskTargetModel
    version_count: int = Field(default=0, ge=0)
    latest_version: ShotGridTaskVersionSummaryModel | None = None
    final_version: ShotGridTaskVersionSummaryModel | None = None
    lock_version: int = Field(ge=0)
    create_time: datetime
    update_time: datetime


class ShotGridTaskShotProductionModel(ShotGridApiModel):
    """镜头任务详情中的完整只读制作信息。"""

    duration_ms: int = Field(ge=0)
    description: str | None = None
    shot_size: str | None = None
    camera_position: str | None = None
    camera_movement: str | None = None
    focal_length: str | None = None
    dialogue: str | None = None
    sound_effect: str | None = None
    color_reference: str | None = None
    remark: str | None = None


class ShotGridTaskHandoffModel(ShotGridApiModel):
    """任务最近一次修改交接的不可变摘要。"""

    transfer_id: int
    version_id: int
    version_number: str
    from_user_id: int
    from_name: str
    to_user_id: int
    to_name: str
    operator_id: int
    operator_name: str
    occurred_at: datetime
    reason: str
    handoff_note: str | None = None


class ShotGridTaskReferenceFileModel(ShotGridApiModel):
    file_id: str
    original_name: str
    content_type: str | None = None
    file_size: int = Field(ge=0)
    download_url: str


class ShotGridTaskDetailModel(ShotGridTaskListItemModel):
    project_reference_description: str | None = None
    project_reference_files: list[ShotGridProjectReferenceFileModel] = Field(default_factory=list)
    reference_description: str | None = None
    reference_files: list[ShotGridTaskReferenceFileModel] = Field(default_factory=list)
    """任务详情；完整版本和意见继续走独立分页接口。"""

    shot_production: ShotGridTaskShotProductionModel | None = None
    remark: str | None = None
    create_by: str
    update_by: str
    latest_handoff: ShotGridTaskHandoffModel | None = None
    has_uncommitted_submission: bool = False
    allowed_actions: list[str] = Field(default_factory=list)
