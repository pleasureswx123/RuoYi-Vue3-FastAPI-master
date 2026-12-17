from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock

import pytest
from fastapi import Request
from pydantic import ValidationError

from module_admin.entity.vo.user_vo import CurrentUserModel, UserInfoModel
from module_admin.service.common_service import CommonService
from module_shot_grid.config import ShotGridVersionSubmissionConfig
from module_shot_grid.controller.version_submission_controller import version_submission_controller
from module_shot_grid.dao.version_submission_dao import ShotGridVersionSubmissionDao
from module_shot_grid.entity.do.version_do import ShotGridVersionSubmission
from module_shot_grid.entity.vo.access_vo import ShotGridProjectAccessModel
from module_shot_grid.entity.vo.version_submission_vo import (
    ShotGridVersionSubmissionCreateModel,
    ShotGridVersionSubmissionPreflightModel,
)
from module_shot_grid.exceptions import ShotGridDomainException
from module_shot_grid.service.version_publish_path_adapter import VersionPublishPathAdapterError
from module_shot_grid.service.version_submission_service import ShotGridVersionSubmissionService

PROJECT_ID = 10
TASK_ID = 20
SUBMISSION_ID = 30
VERSION_ID = 40
REVIEW_LIST_ID = 50
USER_ID = 60
FILE_ID = '5ed39e04-2f29-45ab-a58c-4f8168f5131a'
SECOND_FILE_ID = '6ed39e04-2f29-45ab-a58c-4f8168f5131b'
FILE_HASH = 'a' * 64
SECOND_FILE_HASH = 'b' * 64
MAX_BUSINESS_FILENAME_LENGTH = 255
MAX_PLATFORM_AUDIT_METHOD_LENGTH = 100
PREFLIGHT_ROLLBACK_COUNT = 2
HTTP_UNAUTHORIZED = 401
HTTP_FORBIDDEN = 403
HTTP_NOT_FOUND = 404
HTTP_CONFLICT = 409
HTTP_UNPROCESSABLE_ENTITY = 422
HTTP_SERVICE_UNAVAILABLE = 503
EMPTY_ISSUE_SNAPSHOT_HASH = ShotGridVersionSubmissionService._issue_snapshot_hash([])
FIRST_CANDIDATE_ID = 401


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'task_status, version_status, target_no',
    [
        ('revision', 'rejected', 1),
        ('completed', 'final', 1),
        ('pending_review', 'pending_review', 2),
    ],
)
async def test_append_rejects_closed_or_stale_round(
    monkeypatch: pytest.MonkeyPatch,
    task_status: str,
    version_status: str,
    target_no: int,
) -> None:
    monkeypatch.setattr(
        ShotGridVersionSubmissionDao,
        'get_latest_version',
        AsyncMock(
            return_value=SimpleNamespace(
                version_id=VERSION_ID,
                version_no=1,
                version_status=version_status,
            )
        ),
    )
    with pytest.raises(ShotGridDomainException) as error:
        await ShotGridVersionSubmissionService._submission_target(AsyncMock(), TASK_ID, task_status, target_no, 1)
    assert error.value.error_key == 'SG_VERSION_APPEND_CLOSED'


@pytest.mark.asyncio
async def test_append_continues_candidate_numbers_and_enforces_round_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        ShotGridVersionSubmissionDao,
        'get_latest_version',
        AsyncMock(
            return_value=SimpleNamespace(
                version_id=VERSION_ID,
                version_no=3,
                version_status='pending_review',
            )
        ),
    )
    monkeypatch.setattr(ShotGridVersionSubmissionDao, 'get_last_candidate_no', AsyncMock(return_value=98))
    _, number, first = await ShotGridVersionSubmissionService._submission_target(
        AsyncMock(),
        TASK_ID,
        'pending_review',
        3,
        1,
        for_update=True,
    )
    assert (number, first) == (3, 99)
    with pytest.raises(ShotGridDomainException) as error:
        await ShotGridVersionSubmissionService._submission_target(AsyncMock(), TASK_ID, 'pending_review', 3, 2)
    assert error.value.error_key == 'SG_VERSION_CANDIDATE_LIMIT'


@pytest.mark.asyncio
async def test_pending_review_can_create_next_round(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ShotGridVersionSubmissionDao, 'next_reserved_version_no', AsyncMock(return_value=4))
    assert await ShotGridVersionSubmissionService._submission_target(
        AsyncMock(), TASK_ID, 'pending_review', None, 1
    ) == (None, 4, 1)


def test_single_candidate_is_initialized_as_system_selected_without_reviewer_audit() -> None:
    version = SimpleNamespace(selected_candidate_id=None, selected_by=None, selected_time=None)
    candidate = SimpleNamespace(candidate_id=FIRST_CANDIDATE_ID)

    selected_candidate_id = ShotGridVersionSubmissionService._initialize_single_candidate_selection(
        version,
        [candidate],
    )

    assert selected_candidate_id == FIRST_CANDIDATE_ID
    assert version.selected_candidate_id == FIRST_CANDIDATE_ID
    assert version.selected_by is None
    assert version.selected_time is None


def test_multiple_candidates_are_not_automatically_selected() -> None:
    version = SimpleNamespace(selected_candidate_id=None)

    selected_candidate_id = ShotGridVersionSubmissionService._initialize_single_candidate_selection(
        version,
        [SimpleNamespace(candidate_id=FIRST_CANDIDATE_ID), SimpleNamespace(candidate_id=402)],
    )

    assert selected_candidate_id is None
    assert version.selected_candidate_id is None


def _shot_context() -> dict[str, object]:
    return {
        'task_kind': 'shot_video',
        'project_code': 'WGZR',
        'producer_code': 'YJF',
        'episode_no': 1,
        'scene_no': 1,
        'shot_no': 1,
        'episode_storage_dir_name': 'EP01',
        'shot_storage_dir_name': '001_0001',
    }


def _ready_shot_context() -> dict[str, object]:
    return {
        **_shot_context(),
        'assignee_user_id': USER_ID,
        'project_status': 'active',
        'task_status': 'in_progress',
        'storage_status': 'ready',
        'directory_operation_status': 'succeeded',
        'member_status': 'active',
        'assignee_project_role': 'creator',
        'assignee_project_roles': ['creator'],
        'assignee_user_status': '0',
        'assignee_user_del_flag': '0',
        'episode_lifecycle_status': 'active',
        'scene_lifecycle_status': 'active',
        'shot_lifecycle_status': 'active',
    }


def _current_user() -> CurrentUserModel:
    return CurrentUserModel(
        permissions=['shotgrid:version:add'],
        roles=[],
        user=UserInfoModel(userId=USER_ID, userName='producer'),
    )


def _preflight_command(file_name: str = 'result.mov', file_size: int = 8) -> ShotGridVersionSubmissionPreflightModel:
    return ShotGridVersionSubmissionPreflightModel(
        candidates=[
            {
                'clientFileKey': 'candidate-1',
                'fileName': file_name,
                'fileSize': file_size,
                'sortOrder': 0,
            }
        ],
        changelog='完成首版',
    )


def _create_command(**overrides: object) -> ShotGridVersionSubmissionCreateModel:
    payload: dict[str, object] = {
        'candidates': [
            {
                'clientFileKey': 'candidate-1',
                'fileId': FILE_ID,
                'sortOrder': 0,
            }
        ],
        'changelog': '完成首版',
        'openIssueSnapshotHash': EMPTY_ISSUE_SNAPSHOT_HASH,
    }
    payload.update(overrides)
    return ShotGridVersionSubmissionCreateModel.model_validate(payload)


@pytest.mark.parametrize(
    'candidates, message',
    [
        (
            [
                {'clientFileKey': 'same-key', 'fileName': 'a.mov', 'fileSize': 1, 'sortOrder': 0},
                {'clientFileKey': 'same-key', 'fileName': 'b.mov', 'fileSize': 1, 'sortOrder': 1},
            ],
            '重复 clientFileKey',
        ),
        (
            [
                {'clientFileKey': 'candidate-a', 'fileName': 'a.mov', 'fileSize': 1, 'sortOrder': 0},
                {'clientFileKey': 'candidate-b', 'fileName': 'b.mov', 'fileSize': 1, 'sortOrder': 2},
            ],
            '从0开始连续排列',
        ),
    ],
)
def test_preflight_candidate_batch_rejects_ambiguous_order_or_identity(
    candidates: list[dict[str, object]],
    message: str,
) -> None:
    with pytest.raises(ValidationError) as exc_info:
        ShotGridVersionSubmissionPreflightModel.model_validate(
            {'candidates': candidates, 'changelog': '同轮候选'},
        )

    assert message in str(exc_info.value)


def _submission_file(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        'submission_file_id': 301,
        'submission_id': SUBMISSION_ID,
        'client_file_key': 'candidate-1',
        'candidate_no': 1,
        'source_file_id': FILE_ID,
        'business_file_name': 'WGZR_EP001_001_0001_YJF_V001_01_1786094626499.mp4',
        'target_relative_path': 'VIDEO\\EP01\\001_0001\\WGZR_EP001_001_0001_YJF_V001_01_1786094626499.mp4',
        'temporary_relative_path': 'VIDEO\\EP01\\001_0001\\.sgtmp-30-01-a1-temp.part',
        'source_sha256': FILE_HASH,
        'source_file_size': 123,
        'candidate_note': None,
        'generation_prompt': None,
        'sort_order': 0,
        'publish_status': 'published',
        'last_error_key': None,
        'last_error_message': None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _asset_context(*, production_item: str | None = '动力舱恐怖气氛主视角') -> dict[str, object]:
    return {
        'task_kind': 'asset_image',
        'project_code': 'WGZR',
        'producer_code': 'YJF',
        'asset_type': 'Environment',
        'asset_name': '动力舱室内',
        'asset_item_id': 77,
        'production_item': production_item,
        'asset_storage_dir_name': '动力舱室内',
    }


def _ready_asset_context(*, production_item: str | None = '动力舱恐怖气氛主视角') -> dict[str, object]:
    return {
        **_asset_context(production_item=production_item),
        'assignee_user_id': USER_ID,
        'project_status': 'active',
        'task_status': 'in_progress',
        'storage_status': 'ready',
        'directory_operation_status': 'succeeded',
        'member_status': 'active',
        'assignee_project_role': 'creator',
        'assignee_project_roles': ['creator'],
        'assignee_user_status': '0',
        'assignee_user_del_flag': '0',
        'asset_lifecycle_status': 'active',
        'asset_item_lifecycle_status': 'active',
    }


def test_submit_access_only_allows_current_assignee_creator() -> None:
    task = SimpleNamespace(assignee_user_id=USER_ID)
    owner_creator = ShotGridProjectAccessModel(
        projectId=PROJECT_ID,
        userId=USER_ID,
        projectRole='creator',
        hasAllScope=False,
    )
    ShotGridVersionSubmissionService._require_submit_access(owner_creator, task, USER_ID)

    denied = [
        ShotGridProjectAccessModel(
            projectId=PROJECT_ID,
            userId=USER_ID,
            projectRole='director',
            hasAllScope=False,
        ),
        ShotGridProjectAccessModel(
            projectId=PROJECT_ID,
            userId=USER_ID,
            projectRole=None,
            hasAllScope=True,
        ),
        ShotGridProjectAccessModel(
            projectId=PROJECT_ID,
            userId=USER_ID + 1,
            projectRole='creator',
            hasAllScope=False,
        ),
    ]
    for access in denied:
        with pytest.raises(ShotGridDomainException) as exc_info:
            ShotGridVersionSubmissionService._require_submit_access(access, task, access.user_id)
        assert exc_info.value.error_key == 'SG_PROJECT_ACCESS_DENIED'


def test_retry_access_only_allows_current_assignee_creator() -> None:
    row = {'assignee_user_id': USER_ID}
    owner_creator = ShotGridProjectAccessModel(
        projectId=PROJECT_ID,
        userId=USER_ID,
        projectRole='creator',
        hasAllScope=False,
    )
    ShotGridVersionSubmissionService._require_retry_access(owner_creator, row, USER_ID)

    manager_access = ShotGridProjectAccessModel(
        projectId=PROJECT_ID,
        userId=USER_ID + 1,
        projectRole='director',
        hasAllScope=True,
    )
    with pytest.raises(ShotGridDomainException) as exc_info:
        ShotGridVersionSubmissionService._require_retry_access(manager_access, row, manager_access.user_id)

    assert exc_info.value.error_key == 'SG_PROJECT_ACCESS_DENIED'


class _RollbackExpiringSource:
    """模拟 AsyncSession.rollback 后禁止同步读取的持久 ORM 文件对象。"""

    def __init__(self, storage_key: str) -> None:
        self.file_size = 8
        self._storage_key = storage_key
        self.expired = False

    @property
    def storage_key(self) -> str:
        if self.expired:
            raise AssertionError('rollback 后不得再次读取预检 ORM 对象')
        return self._storage_key


def _patch_submit_preflight(
    monkeypatch: pytest.MonkeyPatch,
    *,
    context: dict[str, object],
    access: ShotGridProjectAccessModel | None = None,
    unresolved: bool = False,
) -> None:
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_task_project_id',
        AsyncMock(return_value=PROJECT_ID),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridProjectAccessService.resolve_access',
        AsyncMock(
            return_value=access
            or ShotGridProjectAccessModel(
                projectId=PROJECT_ID,
                userId=USER_ID,
                projectRole='creator',
                hasAllScope=False,
            )
        ),
    )
    monkeypatch.setattr(
        ShotGridVersionSubmissionService,
        '_require_task_context',
        AsyncMock(return_value=context),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.has_unresolved_submission',
        AsyncMock(return_value=unresolved),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_open_issue_identities',
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.next_reserved_version_no',
        AsyncMock(return_value=2),
    )


@pytest.mark.asyncio
async def test_submit_preflight_returns_stable_ready_contract_without_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_submit_preflight(monkeypatch, context=_ready_shot_context())
    db = AsyncMock()

    result = await ShotGridVersionSubmissionService.preflight_submission(
        db,
        TASK_ID,
        _preflight_command('result.MOV'),
        _current_user(),
    )

    assert result.model_dump(by_alias=True) == {
        'ready': True,
        'taskId': TASK_ID,
        'taskKind': 'shot_video',
        'taskStatus': 'in_progress',
        'candidates': [
            {
                'clientFileKey': 'candidate-1',
                'candidateNo': 1,
                'candidateNumber': 'V002_01',
                'fileExtension': 'mov',
            }
        ],
        'maxCandidates': 10,
        'maxFileSizeBytes': 2 * 1024**3,
        'maxBatchSizeBytes': 5 * 1024**3,
        'openIssueSnapshotHash': EMPTY_ISSUE_SNAPSHOT_HASH,
        'allowedActions': ['version.add'],
    }
    db.commit.assert_not_awaited()
    db.rollback.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('asset_task', [False, True])
@pytest.mark.parametrize(
    'start,end',
    [
        ('2000-01-01T09:00:00', '2000-01-02T18:00:00'),
        ('2099-01-01T09:00:00', '2099-01-02T18:00:00'),
    ],
)
async def test_expected_times_never_block_producer_submission(
    monkeypatch: pytest.MonkeyPatch,
    asset_task: bool,
    start: str,
    end: str,
) -> None:
    context = _ready_asset_context() if asset_task else _ready_shot_context()
    context.update(expected_start_time=start, expected_end_time=end, due_date=end[:10])
    _patch_submit_preflight(monkeypatch, context=context)
    result = await ShotGridVersionSubmissionService.preflight_submission(
        AsyncMock(),
        TASK_ID,
        _preflight_command('result.png' if asset_task else 'result.mov'),
        _current_user(),
    )
    assert result.ready is True
    assert result.task_status == 'in_progress'
    assert 'version.add' in result.allowed_actions


@pytest.mark.asyncio
async def test_submit_preflight_numbers_multiple_candidates_inside_one_version_round(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_submit_preflight(monkeypatch, context=_ready_shot_context())
    command = ShotGridVersionSubmissionPreflightModel.model_validate(
        {
            'candidates': [
                {'clientFileKey': 'candidate-a', 'fileName': 'take-a.mp4', 'fileSize': 8, 'sortOrder': 0},
                {'clientFileKey': 'candidate-b', 'fileName': 'take-b.mov', 'fileSize': 9, 'sortOrder': 1},
            ],
            'changelog': '同轮两个备选',
        }
    )

    result = await ShotGridVersionSubmissionService.preflight_submission(
        AsyncMock(),
        TASK_ID,
        command,
        _current_user(),
    )

    assert [(item.client_file_key, item.candidate_number) for item in result.candidates] == [
        ('candidate-a', 'V002_01'),
        ('candidate-b', 'V002_02'),
    ]


@pytest.mark.asyncio
async def test_submit_preflight_returns_404_before_access_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    resolve_access = AsyncMock()
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_task_project_id',
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridProjectAccessService.resolve_access',
        resolve_access,
    )

    with pytest.raises(ShotGridDomainException) as exc_info:
        await ShotGridVersionSubmissionService.preflight_submission(
            AsyncMock(),
            TASK_ID,
            _preflight_command(),
            _current_user(),
        )

    assert exc_info.value.http_status == HTTP_NOT_FOUND
    assert exc_info.value.error_key == 'SG_TASK_NOT_FOUND'
    resolve_access.assert_not_awaited()


@pytest.mark.asyncio
async def test_submit_preflight_rejects_non_assignee_creator_with_403(monkeypatch: pytest.MonkeyPatch) -> None:
    context = {**_ready_shot_context(), 'assignee_user_id': USER_ID + 1}
    _patch_submit_preflight(monkeypatch, context=context)

    with pytest.raises(ShotGridDomainException) as exc_info:
        await ShotGridVersionSubmissionService.preflight_submission(
            AsyncMock(),
            TASK_ID,
            _preflight_command(),
            _current_user(),
        )

    assert exc_info.value.http_status == HTTP_FORBIDDEN
    assert exc_info.value.error_key == 'SG_PROJECT_ACCESS_DENIED'


@pytest.mark.asyncio
async def test_submit_preflight_rejects_unresolved_submission_with_409(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_submit_preflight(monkeypatch, context=_ready_shot_context(), unresolved=True)

    with pytest.raises(ShotGridDomainException) as exc_info:
        await ShotGridVersionSubmissionService.preflight_submission(
            AsyncMock(),
            TASK_ID,
            _preflight_command(),
            _current_user(),
        )

    assert exc_info.value.http_status == HTTP_CONFLICT
    assert exc_info.value.error_key == 'SG_VERSION_SUBMISSION_ACTIVE'


@pytest.mark.asyncio
async def test_submit_preflight_reuses_context_422_and_does_not_check_unresolved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_submit_preflight(monkeypatch, context=_ready_asset_context(production_item=None))

    with pytest.raises(ShotGridDomainException) as exc_info:
        await ShotGridVersionSubmissionService.preflight_submission(
            AsyncMock(),
            TASK_ID,
            _preflight_command('result.png'),
            _current_user(),
        )

    assert exc_info.value.http_status == HTTP_UNPROCESSABLE_ENTITY
    assert exc_info.value.error_key == 'SG_ASSET_PRODUCTION_ITEM_REQUIRED'
    ShotGridVersionSubmissionDao.has_unresolved_submission.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('context_patch', 'file_name', 'http_status', 'error_key'),
    [
        ({}, 'result.png', HTTP_UNPROCESSABLE_ENTITY, 'SG_TASK_FILE_TYPE_INVALID'),
        ({'task_status': 'not_started'}, 'result.mov', HTTP_CONFLICT, 'SG_INVALID_STATE_TRANSITION'),
        ({'task_status': 'preparing'}, 'result.mov', HTTP_CONFLICT, 'SG_INVALID_STATE_TRANSITION'),
        ({'shot_storage_dir_name': None}, 'result.mov', HTTP_CONFLICT, 'SG_VERSION_TARGET_PATH_CONFLICT'),
    ],
)
async def test_submit_preflight_validates_declared_extension_and_target_snapshot(
    monkeypatch: pytest.MonkeyPatch,
    context_patch: dict[str, object],
    file_name: str,
    http_status: int,
    error_key: str,
) -> None:
    _patch_submit_preflight(monkeypatch, context={**_ready_shot_context(), **context_patch})

    with pytest.raises(ShotGridDomainException) as exc_info:
        await ShotGridVersionSubmissionService.preflight_submission(
            AsyncMock(),
            TASK_ID,
            _preflight_command(file_name),
            _current_user(),
        )

    assert exc_info.value.http_status == http_status
    assert exc_info.value.error_key == error_key


@pytest.mark.parametrize(
    ('context', 'extension', 'prefix'),
    [
        (_shot_context(), 'mp4', 'WGZR_EP001_001_0001_YJF'),
        (_shot_context(), 'mov', 'WGZR_EP001_001_0001_YJF'),
        (_asset_context(), 'jpg', 'WGZR_Asset_Environment_动力舱室内_动力舱恐怖气氛主视角_YJF'),
        (_asset_context(), 'png', 'WGZR_Asset_Environment_动力舱室内_动力舱恐怖气氛主视角_YJF'),
    ],
)
@pytest.mark.parametrize(
    ('version_no', 'candidate_no', 'suffix'), [(1, 1, 'V001_01'), (1, 2, 'V001_02'), (2, 1, 'V002_01')]
)
def test_business_filename_uses_version_and_candidate_without_timestamp(
    context: dict[str, object], extension: str, prefix: str, version_no: int, candidate_no: int, suffix: str
) -> None:
    result = ShotGridVersionSubmissionService.build_business_file_name(
        context,
        version_no=version_no,
        candidate_no=candidate_no,
        extension=extension,
    )

    assert result == f'{prefix}_{suffix}.{extension}'


def test_asset_filename_contains_production_item_and_stably_shortens_long_values() -> None:
    context = _asset_context(production_item='主视角' * 100)
    context['asset_name'] = '动力舱室内' * 100

    first = ShotGridVersionSubmissionService.build_business_file_name(
        context,
        version_no=12,
        extension='png',
    )
    second = ShotGridVersionSubmissionService.build_business_file_name(
        context,
        version_no=12,
        extension='png',
    )

    assert first == second
    assert len(first) <= MAX_BUSINESS_FILENAME_LENGTH
    assert first.startswith('WGZR_Asset_Environment_')
    assert first.endswith('_YJF_V012_01.png')


def test_asset_filename_fails_closed_without_production_item() -> None:
    with pytest.raises(ShotGridDomainException) as exc_info:
        ShotGridVersionSubmissionService.build_business_file_name(
            _asset_context(production_item=None),
            version_no=1,
            extension='jpg',
        )

    assert exc_info.value.error_key == 'SG_ASSET_PRODUCTION_ITEM_REQUIRED'


def test_incomplete_target_directory_snapshot_uses_conflict_error() -> None:
    context = _shot_context()
    context['shot_storage_dir_name'] = None

    with pytest.raises(ShotGridDomainException) as exc_info:
        ShotGridVersionSubmissionService.build_target_relative_path(context, 'business.mp4')

    assert exc_info.value.http_status == HTTP_CONFLICT
    assert exc_info.value.error_key == 'SG_VERSION_TARGET_PATH_CONFLICT'


@pytest.mark.parametrize('value', [None, '', '   ', 'key\x00bad', 'x' * 101])
def test_idempotency_key_is_validated_by_service(value: str | None) -> None:
    with pytest.raises(ShotGridDomainException) as exc_info:
        ShotGridVersionSubmissionService._normalize_idempotency_key(value)

    assert exc_info.value.http_status == HTTP_UNPROCESSABLE_ENTITY
    assert exc_info.value.error_key == 'SG_IDEMPOTENCY_KEY_INVALID'


def test_actor_rejects_missing_or_empty_user_name() -> None:
    current_user = CurrentUserModel(
        permissions=[],
        roles=[],
        user=UserInfoModel(userId=USER_ID, userName=''),
    )

    with pytest.raises(ShotGridDomainException) as exc_info:
        ShotGridVersionSubmissionService._actor(current_user)

    assert exc_info.value.http_status == HTTP_UNAUTHORIZED
    assert exc_info.value.error_key == 'SG_CURRENT_USER_INVALID'


def test_create_controller_leaves_idempotency_validation_to_service() -> None:
    route = next(
        route
        for route in version_submission_controller.routes
        if route.path == '/shot-grid/tasks/{taskId}/version-submissions'
    )
    header = next(parameter for parameter in route.dependant.header_params if parameter.alias == 'X-Idempotency-Key')

    assert not header.field_info.is_required()
    assert header.default is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('error_key', 'expected_status'),
    [
        ('SG_TASK_FILE_TYPE_INVALID', 422),
        ('SG_STORAGE_PATH_INVALID', 422),
        ('SG_VERSION_SOURCE_FILE_CHANGED', 409),
        ('SG_NAS_TARGET_CONTENT_CONFLICT', 409),
        ('SG_VERSION_SOURCE_FILE_UNAVAILABLE', 503),
        ('SG_STORAGE_ROOT_UNAVAILABLE', 503),
    ],
)
async def test_source_adapter_errors_keep_their_contract_status(
    error_key: str,
    expected_status: int,
) -> None:
    adapter = SimpleNamespace(
        inspect_source=AsyncMock(
            side_effect=VersionPublishPathAdapterError(
                error_key=error_key,
                safe_message='安全错误',
                retryable=False,
            )
        )
    )
    file_info = SimpleNamespace(storage_key='2026/08/file.mp4', extension='mp4', file_hash=FILE_HASH, file_size=1)

    with pytest.raises(ShotGridDomainException) as exc_info:
        await ShotGridVersionSubmissionService._inspect_source(adapter, file_info, 'shot_video')

    assert exc_info.value.http_status == expected_status
    assert exc_info.value.error_key == error_key


@pytest.mark.asyncio
async def test_unknown_source_adapter_error_maps_to_internal_submission_failure() -> None:
    adapter = SimpleNamespace(
        inspect_source=AsyncMock(
            side_effect=VersionPublishPathAdapterError(
                error_key='SG_UNEXPECTED_ADAPTER_KEY',
                safe_message='不能透出的未知错误',
                retryable=False,
            )
        )
    )
    file_info = SimpleNamespace(storage_key='2026/08/file.mp4', extension='mp4', file_hash=FILE_HASH, file_size=1)

    with pytest.raises(ShotGridDomainException) as exc_info:
        await ShotGridVersionSubmissionService._inspect_source(adapter, file_info, 'shot_video')

    assert exc_info.value.http_status == HTTP_SERVICE_UNAVAILABLE
    assert exc_info.value.error_key == 'SG_VERSION_SUBMISSION_FAILED'


@pytest.mark.asyncio
@pytest.mark.parametrize('task_status', ['not_started', 'preparing'])
async def test_create_rejects_task_before_production_without_reading_source(
    monkeypatch: pytest.MonkeyPatch,
    task_status: str,
) -> None:
    _patch_submit_preflight(monkeypatch, context={**_ready_shot_context(), 'task_status': task_status})
    prefix = 'module_shot_grid.service.version_submission_service.'
    access = ShotGridProjectAccessModel(
        projectId=PROJECT_ID,
        userId=USER_ID,
        projectRole='creator',
        hasAllScope=False,
    )
    monkeypatch.setattr(
        prefix + 'ShotGridVersionSubmissionDao.lock_project',
        AsyncMock(return_value=SimpleNamespace(project_status='active')),
    )
    monkeypatch.setattr(ShotGridVersionSubmissionService, '_refresh_locked_access', AsyncMock(return_value=access))
    monkeypatch.setattr(
        prefix + 'ShotGridVersionSubmissionDao.lock_task',
        AsyncMock(return_value=SimpleNamespace(assignee_user_id=USER_ID, task_status=task_status)),
    )
    monkeypatch.setattr(
        prefix + 'ShotGridVersionSubmissionDao.get_idempotent_submission_for_update', AsyncMock(return_value=None)
    )
    source = AsyncMock()
    monkeypatch.setattr(prefix + 'FileInfoDao.get_file_info_by_id', source)
    db = AsyncMock()
    with pytest.raises(ShotGridDomainException) as exc_info:
        await ShotGridVersionSubmissionService.create_submission(
            db,
            TASK_ID,
            _create_command(),
            'manager-start-regression',
            _current_user(),
        )
    assert exc_info.value.error_key == 'SG_INVALID_STATE_TRANSITION'
    source.assert_not_awaited()
    db.commit.assert_not_awaited()
    db.rollback.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize('issues_changed', [False, True])
async def test_create_freezes_source_storage_key_before_preflight_rollback(
    monkeypatch: pytest.MonkeyPatch, issues_changed: bool
) -> None:
    source = _RollbackExpiringSource('2026/08/source.mp4')
    rollback_count = 0

    async def rollback() -> None:
        nonlocal rollback_count
        rollback_count += 1
        if rollback_count >= PREFLIGHT_ROLLBACK_COUNT:
            source.expired = True

    db = SimpleNamespace(rollback=AsyncMock(side_effect=rollback), commit=AsyncMock())
    access = ShotGridProjectAccessModel(
        projectId=PROJECT_ID,
        userId=USER_ID,
        projectRole='creator',
        hasAllScope=False,
    )
    project = SimpleNamespace(project_id=PROJECT_ID, project_status='active')
    task = SimpleNamespace(
        task_id=TASK_ID, assignee_user_id=USER_ID, task_status='revision' if issues_changed else 'in_progress'
    )
    inspection = SimpleNamespace(extension='mp4', sha256=FILE_HASH, file_size=10)
    locked_file = SimpleNamespace(
        file_id=FILE_ID,
        storage_key='2026/08/source.mp4',
        status='active',
        del_flag='0',
        storage_type='local',
        access_type='private',
        file_hash=FILE_HASH,
        file_size=10,
    )

    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_task_project_id',
        AsyncMock(return_value=PROJECT_ID),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridProjectAccessService.resolve_access',
        AsyncMock(return_value=access),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.lock_project',
        AsyncMock(return_value=project),
    )
    monkeypatch.setattr(
        ShotGridVersionSubmissionService,
        '_refresh_locked_access',
        AsyncMock(return_value=access),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.lock_task',
        AsyncMock(return_value=task),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_idempotent_submission_for_update',
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(ShotGridVersionSubmissionService, '_require_submit_access', lambda *_args: None)
    monkeypatch.setattr(ShotGridVersionSubmissionService, '_require_mutable_project_task', lambda *_args: None)
    monkeypatch.setattr(
        ShotGridVersionSubmissionService,
        '_require_task_context',
        AsyncMock(return_value=_shot_context()),
    )
    monkeypatch.setattr(ShotGridVersionSubmissionService, '_require_context_ready', lambda *_args: None)
    monkeypatch.setattr(ShotGridVersionSubmissionService, '_task_access_view', lambda _context: task)
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.FileInfoDao.get_file_info_by_id',
        AsyncMock(return_value=source),
    )
    monkeypatch.setattr(
        ShotGridVersionSubmissionService,
        '_require_source_file_access',
        AsyncMock(),
    )
    monkeypatch.setattr(ShotGridVersionSubmissionService, '_inspect_source', AsyncMock(return_value=inspection))
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_unresolved_submission_for_update',
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_open_issue_identities',
        AsyncMock(return_value=[{'issue_id': 3001, 'origin_version_id': 9001}] if issues_changed else []),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.FileInfoDao.get_file_info_by_id_for_update',
        AsyncMock(return_value=locked_file),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.CommonService.check_private_file_download_permission_services',
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.source_file_is_bound',
        AsyncMock(return_value=True),
    )

    command = _create_command()
    with pytest.raises(ShotGridDomainException) as exc_info:
        await ShotGridVersionSubmissionService.create_submission(
            db,
            TASK_ID,
            command,
            'create-freezes-source',
            _current_user(),
        )

    assert exc_info.value.error_key == (
        'SG_ISSUE_SNAPSHOT_CONFLICT' if issues_changed else 'SG_VERSION_FILE_ALREADY_BOUND'
    )
    assert source.expired
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_version_audit_method_names_fit_platform_column(monkeypatch: pytest.MonkeyPatch) -> None:
    add_log = AsyncMock()
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridProjectAuditDao.add_success_log',
        add_log,
    )

    await ShotGridVersionSubmissionService._audit(
        SimpleNamespace(),
        method='create_submission',
        business_type=1,
        request_method='POST',
        actor_name='producer',
        current_user=_current_user(),
        oper_url=f'/shot-grid/tasks/{TASK_ID}/version-submissions',
        payload={'taskId': TASK_ID},
        result={'submissionId': SUBMISSION_ID},
    )
    await ShotGridVersionSubmissionService._audit_worker_commit(
        SimpleNamespace(),
        submission=SimpleNamespace(submission_id=SUBMISSION_ID),
        version_id=VERSION_ID,
        review_list_id=REVIEW_LIST_ID,
        actor_name='producer',
    )

    methods = [call.kwargs['method'] for call in add_log.await_args_list]
    assert methods == [
        'ShotGridVersionSubmissionService.create_submission()',
        'ShotGridVersionSubmissionService.commit_published_submission()',
    ]
    assert all(len(method) <= MAX_PLATFORM_AUDIT_METHOD_LENGTH for method in methods)


@pytest.mark.asyncio
async def test_current_submission_status_restores_refreshable_unresolved_submission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    access = ShotGridProjectAccessModel(
        projectId=PROJECT_ID,
        userId=USER_ID,
        projectRole='creator',
        hasAllScope=False,
    )
    row = {
        'submission_id': SUBMISSION_ID,
        'project_id': PROJECT_ID,
        'task_id': TASK_ID,
        'source_file_id': FILE_ID,
        'submission_status': 'failed',
        'reserved_version_no': 1,
        'business_file_name': 'WGZR_EP001_001_0001_YJF_V001_1786094626499.mp4',
        'attempt_count': 2,
        'last_error_key': 'SG_VERSION_SUBMISSION_FAILED',
        'last_error_message': '发布失败',
        'submitted_by': USER_ID,
        'create_time': ShotGridVersionSubmissionService._now(),
        'update_time': ShotGridVersionSubmissionService._now(),
        'assignee_user_id': USER_ID,
        'task_status': 'in_progress',
        'version_id': None,
        'version_status': None,
        'review_list_id': None,
    }
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_task_project_id',
        AsyncMock(return_value=PROJECT_ID),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridProjectAccessService.resolve_access',
        AsyncMock(return_value=access),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_current_submission_status_row',
        AsyncMock(return_value=row),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_submission_files',
        AsyncMock(return_value=[_submission_file(publish_status='failed')]),
    )

    result = await ShotGridVersionSubmissionService.get_current_submission_status(
        AsyncMock(),
        TASK_ID,
        _current_user(),
    )

    assert result is not None
    assert result.submission_id == SUBMISSION_ID
    assert result.submission_status == 'failed'
    assert result.last_error_key == 'SG_VERSION_SUBMISSION_FAILED'


@pytest.mark.asyncio
async def test_current_submission_status_returns_none_after_worker_commits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_task_project_id',
        AsyncMock(return_value=PROJECT_ID),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridProjectAccessService.resolve_access',
        AsyncMock(
            return_value=ShotGridProjectAccessModel(
                projectId=PROJECT_ID,
                userId=USER_ID,
                projectRole='creator',
            )
        ),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_current_submission_status_row',
        AsyncMock(return_value=None),
    )

    result = await ShotGridVersionSubmissionService.get_current_submission_status(
        AsyncMock(),
        TASK_ID,
        _current_user(),
    )

    assert result is None


@pytest.mark.asyncio
async def test_current_submission_status_returns_task_not_found_before_access_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resolve_access = AsyncMock()
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_task_project_id',
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridProjectAccessService.resolve_access',
        resolve_access,
    )

    with pytest.raises(ShotGridDomainException) as exc_info:
        await ShotGridVersionSubmissionService.get_current_submission_status(
            AsyncMock(),
            TASK_ID,
            _current_user(),
        )

    assert exc_info.value.http_status == HTTP_NOT_FOUND
    assert exc_info.value.error_key == 'SG_TASK_NOT_FOUND'
    resolve_access.assert_not_awaited()


@pytest.mark.asyncio
async def test_current_submission_status_rejects_creator_who_is_not_submitter_and_assignee(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = {
        'submission_id': SUBMISSION_ID,
        'project_id': PROJECT_ID,
        'task_id': TASK_ID,
        'submitted_by': USER_ID + 1,
        'assignee_user_id': USER_ID + 2,
    }
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_task_project_id',
        AsyncMock(return_value=PROJECT_ID),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridProjectAccessService.resolve_access',
        AsyncMock(
            return_value=ShotGridProjectAccessModel(
                projectId=PROJECT_ID,
                userId=USER_ID,
                projectRole='creator',
            )
        ),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_current_submission_status_row',
        AsyncMock(return_value=row),
    )

    with pytest.raises(ShotGridDomainException) as exc_info:
        await ShotGridVersionSubmissionService.get_current_submission_status(
            AsyncMock(),
            TASK_ID,
            _current_user(),
        )

    assert exc_info.value.http_status == HTTP_FORBIDDEN
    assert exc_info.value.error_key == 'SG_PROJECT_ACCESS_DENIED'


def test_inactive_existing_assignee_is_state_conflict() -> None:
    context = {
        **_shot_context(),
        'project_status': 'active',
        'task_status': 'in_progress',
        'storage_status': 'ready',
        'directory_operation_status': 'succeeded',
        'member_status': 'removed',
        'assignee_user_status': '0',
        'assignee_user_del_flag': '0',
        'episode_lifecycle_status': 'active',
        'scene_lifecycle_status': 'active',
        'shot_lifecycle_status': 'active',
    }

    with pytest.raises(ShotGridDomainException) as exc_info:
        ShotGridVersionSubmissionService._require_context_ready(context)

    assert exc_info.value.http_status == HTTP_CONFLICT
    assert exc_info.value.error_key == 'SG_TASK_ASSIGNEE_STATE_INVALID'


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'business_file_name',
    ['WGZR_EP001_001_0001_YJF_V001_01_1786094626499.mp4', 'WGZR_EP001_001_0001_YJF_V001_01.mp4'],
)
async def test_concurrent_idempotency_unique_conflict_replays_same_command(
    monkeypatch: pytest.MonkeyPatch,
    business_file_name: str,
) -> None:
    db = AsyncMock()
    task = SimpleNamespace(task_status='in_progress', assignee_user_id=USER_ID)
    existing = SimpleNamespace(
        submission_id=SUBMISSION_ID,
        source_file_id=FILE_ID,
        changelog='修改完成',
        ai_params={'seed': 1},
        open_issue_snapshot_hash=EMPTY_ISSUE_SNAPSHOT_HASH,
        submission_status='pending',
        reserved_version_no=1,
        business_file_name=business_file_name,
    )
    command = _create_command(changelog='修改完成', aiParams={'seed': 1})
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_submission_issue_responses',
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_submission_files',
        AsyncMock(return_value=[_submission_file(business_file_name=business_file_name)]),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.lock_project',
        AsyncMock(return_value=SimpleNamespace(project_status='active')),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.lock_task',
        AsyncMock(return_value=task),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_idempotent_submission_for_update',
        AsyncMock(return_value=existing),
    )
    monkeypatch.setattr(
        ShotGridVersionSubmissionService,
        '_refresh_locked_access',
        AsyncMock(
            return_value=ShotGridProjectAccessModel(
                projectId=PROJECT_ID,
                userId=USER_ID,
                projectRole='creator',
            )
        ),
    )

    result = await ShotGridVersionSubmissionService._recover_idempotency_replay(
        db,
        project_id=PROJECT_ID,
        task_id=TASK_ID,
        actor_id=USER_ID,
        idempotency_key='same-key',
        command=command,
        current_user=_current_user(),
    )

    assert result.replayed
    assert result.submission_id == SUBMISSION_ID
    assert result.business_file_name == business_file_name
    assert result.candidates[0].business_file_name == business_file_name
    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()


def test_unknown_integrity_constraint_is_not_disguised_as_version_conflict() -> None:
    assert ShotGridVersionSubmissionService._map_integrity_error(None) is None
    assert ShotGridVersionSubmissionService._map_integrity_error('unknown_constraint') is None


@pytest.mark.asyncio
@pytest.mark.parametrize('append', [False, True])
@pytest.mark.parametrize('has_previous', [False, True])
@pytest.mark.parametrize('commit_fails', [False, True])
async def test_formal_commit_creates_all_candidates_and_commits_whole_review_chain(  # noqa: PLR0915
    monkeypatch: pytest.MonkeyPatch,
    append: bool,
    has_previous: bool,
    commit_fails: bool,
) -> None:
    db = AsyncMock()
    notifications = []

    async def publish(version_id: int, reason: str) -> None:
        db.commit.assert_awaited_once()
        notifications.append((version_id, reason))

    monkeypatch.setattr('module_shot_grid.service.version_submission_service.publish_version_changed', publish)
    monkeypatch.setattr(
        ShotGridVersionSubmissionDao,
        'get_latest_version',
        AsyncMock(
            return_value=SimpleNamespace(version_id=VERSION_ID - 1, version_status='rejected') if has_previous else None
        ),
    )
    task = SimpleNamespace(
        task_id=TASK_ID,
        task_name='镜头任务',
        task_status='revision',
        update_by='old',
        update_time=None,
        lock_version=2,
    )
    submission = ShotGridVersionSubmission(
        submission_id=SUBMISSION_ID,
        project_id=PROJECT_ID,
        task_id=TASK_ID,
        source_file_id=FILE_ID,
        reserved_version_no=3,
        generated_at_ms=1_786_094_626_499,
        business_file_name='WGZR_EP001_001_0001_YJF_V003_1786094626499.mp4',
        target_relative_path='VIDEO\\EP01\\001_0001\\WGZR_EP001_001_0001_YJF_V003_1786094626499.mp4',
        temporary_relative_path='VIDEO\\EP01\\001_0001\\.sgtmp-30-a1-temp.part',
        source_sha256=FILE_HASH,
        source_file_size=123,
        changelog='按意见修改',
        ai_params=None,
        submission_status='committing',
        submitted_by=USER_ID,
        idempotency_key='request-1',
        attempt_count=1,
        lease_owner='worker:claim',
        lease_until=None,
    )
    source_file = SimpleNamespace(
        status='active',
        del_flag='0',
        storage_type='local',
        access_type='private',
        file_hash=FILE_HASH,
        file_size=123,
        content_type='video/mp4',
    )
    second_source_file = SimpleNamespace(
        status='active',
        del_flag='0',
        storage_type='local',
        access_type='private',
        file_hash=SECOND_FILE_HASH,
        file_size=456,
        content_type='video/quicktime',
    )

    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_submission_status_row',
        AsyncMock(return_value={'project_id': PROJECT_ID, 'task_id': TASK_ID}),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.lock_project',
        AsyncMock(return_value=SimpleNamespace(project_status='active')),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.lock_task',
        AsyncMock(return_value=task),
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.lock_submission',
        AsyncMock(return_value=submission),
    )
    submission_file = _submission_file(
        business_file_name=submission.business_file_name,
        target_relative_path=submission.target_relative_path,
        source_file_size=123,
    )
    second_submission_file = _submission_file(
        submission_file_id=302,
        client_file_key='candidate-2',
        candidate_no=2,
        source_file_id=SECOND_FILE_ID,
        business_file_name='WGZR_EP001_001_0001_YJF_V003_02_1786094626499.mov',
        target_relative_path='VIDEO\\EP01\\001_0001\\WGZR_EP001_001_0001_YJF_V003_02_1786094626499.mov',
        temporary_relative_path='VIDEO\\EP01\\001_0001\\.sgtmp-30-02-a1-temp.part',
        source_sha256=SECOND_FILE_HASH,
        source_file_size=456,
        candidate_note='动作节奏更快',
        sort_order=1,
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.get_submission_files',
        AsyncMock(return_value=[submission_file, second_submission_file]),
    )
    monkeypatch.setattr(
        ShotGridVersionSubmissionService,
        '_require_task_context',
        AsyncMock(return_value=_shot_context()),
    )
    monkeypatch.setattr(ShotGridVersionSubmissionService, '_require_context_ready', lambda _context: None)
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.FileInfoDao.get_file_info_by_id_for_update',
        AsyncMock(side_effect=[source_file, second_source_file]),
    )

    async def add_version(_db: object, version: object) -> object:
        version.version_id = VERSION_ID
        return version

    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.add_version',
        AsyncMock(side_effect=add_version),
    )

    async def add_candidates(_db: object, candidates: list[object]) -> list[object]:
        for candidate_id, candidate in zip((401, 402), candidates, strict=True):
            candidate.candidate_id = candidate_id
        return candidates

    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.add_version_candidates',
        AsyncMock(side_effect=add_candidates),
    )
    add_version_file = AsyncMock()
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridVersionSubmissionDao.add_version_file',
        add_version_file,
    )
    add_media_task = AsyncMock()
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridMediaDerivationDao.add_task',
        add_media_task,
    )
    replace_reference = AsyncMock()
    remove_reference = AsyncMock()
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.FileReferenceService.replace_business_file_references_services',
        replace_reference,
    )
    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.FileReferenceService.remove_business_file_references_services',
        remove_reference,
    )

    async def add_review(_db: object, review_list: object, _relation: object) -> object:
        review_list.review_list_id = REVIEW_LIST_ID
        return review_list

    monkeypatch.setattr(
        'module_shot_grid.service.version_submission_service.ShotGridReviewDao.add_auto_review_list',
        AsyncMock(side_effect=add_review),
    )
    monkeypatch.setattr(ShotGridVersionSubmissionService, '_get_submitter_name', AsyncMock(return_value='producer'))
    audit = AsyncMock()
    monkeypatch.setattr(ShotGridVersionSubmissionService, '_audit_worker_commit', audit)

    if append:
        task.task_status = 'pending_review'
        submission.submission_mode = 'append'
        submission_file.candidate_no = 3
        second_submission_file.candidate_no = 4
        original = SimpleNamespace(
            version_id=VERSION_ID,
            version_no=3,
            version_status='pending_review',
            selected_candidate_id=400,
            lock_version=7,
            changelog='原说明',
        )
        monkeypatch.setattr(ShotGridVersionSubmissionDao, 'get_latest_version', AsyncMock(return_value=original))
        monkeypatch.setattr(ShotGridVersionSubmissionDao, 'get_last_candidate_no', AsyncMock(return_value=2))
        monkeypatch.setattr(
            ShotGridVersionSubmissionDao,
            'get_version_file_ids',
            AsyncMock(return_value=['original-file', FILE_ID, SECOND_FILE_ID]),
        )
        monkeypatch.setattr(
            'module_shot_grid.service.version_submission_service.ShotGridReviewDao.get_auto_review_list_for_update',
            AsyncMock(
                return_value=SimpleNamespace(review_list_id=REVIEW_LIST_ID, review_status='active', lock_version=0)
            ),
        )

    if commit_fails:
        db.commit.side_effect = RuntimeError('提交失败')
        with pytest.raises(RuntimeError, match='提交失败'):
            await ShotGridVersionSubmissionService.commit_published_submission(
                db,
                submission_id=SUBMISSION_ID,
                worker_id='worker:claim',
                attempt_count=1,
            )
        assert notifications == []
        db.rollback.assert_awaited_once()
        return

    result = await ShotGridVersionSubmissionService.commit_published_submission(
        db,
        submission_id=SUBMISSION_ID,
        worker_id='worker:claim',
        attempt_count=1,
        published_sha256=FILE_HASH,
        published_file_size=123,
    )

    assert result == (VERSION_ID, REVIEW_LIST_ID)
    expected_notifications = [(VERSION_ID, 'candidates.appended' if append else 'version.created')]
    if has_previous and not append:
        expected_notifications.append((VERSION_ID - 1, 'version.superseded'))
    assert notifications == expected_notifications
    assert task.task_status == 'pending_review'
    assert submission.submission_status == 'committed'
    replace_reference.assert_awaited_once()
    assert replace_reference.await_args.args[1:4] == (
        'shotgrid_version',
        str(VERSION_ID),
        ['original-file', FILE_ID, SECOND_FILE_ID] if append else [FILE_ID, SECOND_FILE_ID],
    )
    remove_reference.assert_awaited_once_with(
        db,
        'shotgrid_version_submission',
        str(SUBMISSION_ID),
    )
    expected_candidate_count = 2
    assert add_version_file.await_count == expected_candidate_count
    assert [call.args[1].candidate_id for call in add_version_file.await_args_list] == [401, 402]
    assert [call.args[1].is_primary for call in add_version_file.await_args_list] == ['0', '0']
    if append:
        ShotGridVersionSubmissionDao.add_version.assert_not_awaited()
        assert original.lock_version == 7 + 1
        assert original.selected_candidate_id == FIRST_CANDIDATE_ID - 1
        assert original.changelog == '原说明'
        assert [call.args[1].sort_order for call in add_version_file.await_args_list] == [2, 3]
    assert add_media_task.await_count == expected_candidate_count
    assert [item.kwargs | {'db': item.args[0]} for item in add_media_task.await_args_list] == [
        {
            'db': db,
            'candidate_id': 401,
            'version_id': VERSION_ID,
            'source_file_id': FILE_ID,
            'media_kind': 'video',
            'now': ANY,
        },
        {
            'db': db,
            'candidate_id': 402,
            'version_id': VERSION_ID,
            'source_file_id': SECOND_FILE_ID,
            'media_kind': 'video',
            'now': ANY,
        },
    ]
    audit.assert_awaited_once()
    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()


@pytest.fixture(autouse=True)
def mute_realtime_notifications(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr('module_shot_grid.service.version_submission_service.publish_version_changed', AsyncMock())
    monkeypatch.setattr('module_shot_grid.service.review_service.publish_version_changed', AsyncMock())


def test_named_version_layout_keeps_asset_items_and_rounds_separate() -> None:
    service = ShotGridVersionSubmissionService
    assert (
        service.build_target_relative_path(_shot_context(), 'demo_V001_01.mp4')
        == r'SHOT\EP01\001\0001\V001\demo_V001_01.mp4'
    )
    first = service.build_target_relative_path(_asset_context(production_item='正面形象'), 'demo_V001_01.png')
    second = service.build_target_relative_path(
        {**_asset_context(production_item='正面形象'), 'asset_item_id': 78}, 'demo_V001_01.png'
    )
    assert first == r'ASSET\Environment\动力舱室内\正面形象__77\V001\demo_V001_01.png'
    assert first != second
    assert service._matches_target_snapshot(_shot_context(), 'old.mp4', r'VIDEO\EP01\001_0001\old.mp4')
    assert not service._matches_target_snapshot(
        _shot_context(), 'demo_V001_01.mp4', r'SHOT\EP01\001\0002\V001\demo_V001_01.mp4'
    )


@pytest.mark.asyncio
@pytest.mark.parametrize('asset', [False, True])
async def test_candidate_size_boundary(monkeypatch: pytest.MonkeyPatch, asset: bool) -> None:
    _patch_submit_preflight(monkeypatch, context=_ready_asset_context() if asset else _ready_shot_context())
    limit = 500 * 1024**2 if asset else 2 * 1024**3
    name = 'result.png' if asset else 'result.mov'
    result = await ShotGridVersionSubmissionService.preflight_submission(
        AsyncMock(), TASK_ID, _preflight_command(name, limit), _current_user()
    )
    assert result.max_file_size_bytes == limit
    with pytest.raises(ShotGridDomainException if asset else ValidationError):
        await ShotGridVersionSubmissionService.preflight_submission(
            AsyncMock(), TASK_ID, _preflight_command(name, limit + 1), _current_user()
        )


def test_candidate_batch_boundary() -> None:
    candidates = [
        {'clientFileKey': str(i), 'fileName': f'{i}.mov', 'fileSize': size * 1024**3, 'sortOrder': i}
        for i, size in enumerate([2, 2, 1])
    ]
    ShotGridVersionSubmissionPreflightModel(candidates=candidates, changelog='上限')
    candidates[-1]['fileSize'] += 1
    with pytest.raises(ValidationError):
        ShotGridVersionSubmissionPreflightModel(candidates=candidates, changelog='超限')


@pytest.mark.asyncio
async def test_upload_candidate_private_file(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_submit_preflight(monkeypatch, context=_ready_shot_context())
    db = AsyncMock()
    body = (
        b'--test\r\nContent-Disposition: form-data; name="file"; filename="result.mov"\r\n\r\ncontent\r\n--test--\r\n'
    )

    async def receive() -> dict:
        db.rollback.assert_awaited_once()
        return {'type': 'http.request', 'body': body}

    request = Request({'type': 'http', 'headers': [(b'content-type', b'multipart/form-data; boundary=test')]}, receive)
    upload = AsyncMock()
    monkeypatch.setattr(CommonService, 'upload_service', upload)
    await ShotGridVersionSubmissionService.upload_candidate(request, db, TASK_ID, _current_user())
    upload.assert_awaited_once()
    assert upload.await_args.kwargs == {
        'access_type': 'private',
        'private_size_limit': 2 * 1024**3,
        'private_extra_types': None,
    }
    assert upload.await_args.args[3].size == len(b'content')


@pytest.mark.asyncio
async def test_upload_stops_oversized_stream_without_content_length(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_submit_preflight(monkeypatch, context=_ready_shot_context())
    monkeypatch.setattr(ShotGridVersionSubmissionConfig, 'file_limit', lambda self, kind: 8)
    chunk = bytes(1024**2 + 9)
    receive = AsyncMock(return_value={'type': 'http.request', 'body': chunk, 'more_body': True})
    request = Request({'type': 'http', 'headers': [(b'content-type', b'multipart/form-data; boundary=test')]}, receive)
    with pytest.raises(ShotGridDomainException) as error:
        await ShotGridVersionSubmissionService.upload_candidate(request, AsyncMock(), TASK_ID, _current_user())
    assert error.value.error_key == 'SG_VERSION_FILE_TOO_LARGE'


@pytest.mark.asyncio
async def test_psd_upload_only_for_assets(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_submit_preflight(monkeypatch, context=_ready_asset_context())
    data = bytes.fromhex('38425053 0001 000000000000 0003 00000001 00000001 0008 0003') + bytes(14) + b'RGB'
    result = await ShotGridVersionSubmissionService.preflight_submission(
        AsyncMock(), TASK_ID, _preflight_command('art.PSD', len(data)), _current_user()
    )
    assert result.candidates[0].file_extension == 'psd'
    upload = AsyncMock()
    monkeypatch.setattr(CommonService, 'upload_service', upload)

    async def submit(content: bytes) -> None:
        body = (
            b'--x\r\nContent-Disposition: form-data; name="file"; filename="art.PSD"\r\n\r\n'
            + content
            + b'\r\n--x--\r\n'
        )
        request = Request(
            {'type': 'http', 'headers': [(b'content-type', b'multipart/form-data; boundary=x')]},
            AsyncMock(return_value={'type': 'http.request', 'body': body}),
        )
        await ShotGridVersionSubmissionService.upload_candidate(request, AsyncMock(), TASK_ID, _current_user())

    await submit(data)
    assert upload.await_args.kwargs['private_extra_types'] == {'psd': 'image/vnd.adobe.photoshop'}
    with pytest.raises(ShotGridDomainException):
        await submit(b'fake')
    _patch_submit_preflight(monkeypatch, context=_ready_shot_context())
    with pytest.raises(ShotGridDomainException):
        await submit(data)
    upload.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize('asset', [False, True])
async def test_coproducer_can_submit_until_removed(monkeypatch: pytest.MonkeyPatch, asset: bool) -> None:
    context = _ready_asset_context() if asset else _ready_shot_context()
    context.update(assignee_user_id=USER_ID + 1, additional_assignee_ids=[USER_ID])
    _patch_submit_preflight(monkeypatch, context=context)
    command = _preflight_command('source.psd' if asset else 'source.mov')
    result = await ShotGridVersionSubmissionService.preflight_submission(AsyncMock(), TASK_ID, command, _current_user())
    assert result.ready
    context['additional_assignee_ids'] = []
    _patch_submit_preflight(monkeypatch, context=context)
    with pytest.raises(ShotGridDomainException) as error:
        await ShotGridVersionSubmissionService.preflight_submission(AsyncMock(), TASK_ID, command, _current_user())
    assert error.value.error_key == 'SG_PROJECT_ACCESS_DENIED'
