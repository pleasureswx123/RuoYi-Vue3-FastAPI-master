import hashlib
import json
import re
import time
import unicodedata
import uuid
from datetime import datetime
from pathlib import PureWindowsPath
from typing import Any

from fastapi import Request
from sqlalchemy import select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile
from starlette.types import Message

from common.enums import BusinessType
from common.vo import CrudResponseModel
from exceptions.exception import ServiceException
from module_admin.dao.file_info_dao import FileInfoDao
from module_admin.entity.do.file_do import SysFileInfo
from module_admin.entity.do.user_do import SysUser
from module_admin.entity.vo.user_vo import CurrentUserModel
from module_admin.service.common_service import CommonService
from module_admin.service.file_business_service import FileReferenceService
from module_realtime.service.realtime_publisher import publish_version_changed
from module_shot_grid.config import SHOT_GRID_PLAYBACK_CONFIG, SHOT_GRID_VERSION_SUBMISSION_CONFIG
from module_shot_grid.dao.media_derivation_dao import ShotGridMediaDerivationDao
from module_shot_grid.dao.project_audit_dao import ShotGridProjectAuditDao
from module_shot_grid.dao.review_dao import ShotGridReviewDao
from module_shot_grid.dao.version_submission_dao import ShotGridVersionSubmissionDao
from module_shot_grid.entity.do.review_do import (
    ShotGridReviewList,
    ShotGridReviewListVersion,
    ShotGridVersionIssueResponse,
)
from module_shot_grid.entity.do.task_do import ShotGridTask, task_assignee_ids
from module_shot_grid.entity.do.version_do import (
    ShotGridVersion,
    ShotGridVersionCandidate,
    ShotGridVersionFile,
    ShotGridVersionSubmission,
    ShotGridVersionSubmissionFile,
)
from module_shot_grid.entity.vo.access_vo import ShotGridProjectAccessModel
from module_shot_grid.entity.vo.version_submission_vo import (
    ShotGridPlaybackTicketModel,
    ShotGridVersionSubmissionAcceptedModel,
    ShotGridVersionSubmissionCandidateStatusModel,
    ShotGridVersionSubmissionCreateModel,
    ShotGridVersionSubmissionPreflightCandidateResultModel,
    ShotGridVersionSubmissionPreflightModel,
    ShotGridVersionSubmissionPreflightResultModel,
    ShotGridVersionSubmissionStatusModel,
)
from module_shot_grid.exceptions import ShotGridDomainException, shot_grid_error
from module_shot_grid.service.playback_ticket_service import ShotGridPlaybackTicketService
from module_shot_grid.service.project_access_service import ShotGridProjectAccessService
from module_shot_grid.service.version_publish_path_adapter import (
    PSD_CONTENT_TYPE,
    PSD_HEADER,
    ShotGridVersionPublishPathAdapter,
    VersionPublishPathAdapterError,
)
from module_shot_grid.shot_number import format_shot_code
from utils.file_util import FileDownloadResult

WINDOWS_FILENAME_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
WINDOWS_RESERVED_NAMES = {
    'CON',
    'PRN',
    'AUX',
    'NUL',
    *(f'COM{index}' for index in range(1, 10)),
    *(f'LPT{index}' for index in range(1, 10)),
}
MAX_BUSINESS_FILENAME_LENGTH = 255
MIN_SHORTENED_VARIABLE_LENGTH = 16
MAX_IDEMPOTENCY_KEY_LENGTH = 100
MAX_CANDIDATE_NUMBER = 99


class ShotGridVersionSubmissionService:
    """版本两步提交、状态重试、正式事务与授权下载服务。"""

    TEMP_REFERENCE_TYPE = 'shotgrid_version_submission'
    VERSION_REFERENCE_TYPE = 'shotgrid_version'

    @classmethod
    async def require_upload_context(
        cls, db: AsyncSession, task_id: int, current_user: CurrentUserModel
    ) -> dict[str, Any]:
        actor_id, _ = cls._actor(current_user)
        project_id = await ShotGridVersionSubmissionDao.get_task_project_id(db, task_id)
        if project_id is None:
            raise shot_grid_error(404, 'SG_TASK_NOT_FOUND', '任务不存在或不可见')
        access = await ShotGridProjectAccessService.resolve_access(db, current_user, project_id)
        task_context = await cls._require_task_context(db, task_id, actor_id)
        cls._require_submit_access(access, cls._task_access_view(task_context), actor_id)
        cls._require_context_ready(task_context)
        return task_context

    @classmethod
    async def upload_candidate(
        cls, request: Request, db: AsyncSession, task_id: int, current_user: CurrentUserModel
    ) -> CrudResponseModel:
        """读取大文件前校验项目及制作人，接收文件期间不占用数据库事务。"""
        context = await cls.require_upload_context(db, task_id, current_user)
        kind = context['task_kind']
        await db.rollback()
        limit = SHOT_GRID_VERSION_SUBMISSION_CONFIG.file_limit(kind)
        length = request.headers.get('content-length')
        body_limit = limit + 1024**2
        if length and length.isdecimal() and int(length) > body_limit:
            raise shot_grid_error(413, 'SG_VERSION_FILE_TOO_LARGE', '上传请求超过当前任务的单文件上限')

        # 分块请求可能没有 Content-Length，在解析表单的同时限制临时文件占用。
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await request.receive()
            received += len(message.get('body', b''))
            if received > body_limit:
                raise shot_grid_error(413, 'SG_VERSION_FILE_TOO_LARGE', '上传请求超过当前任务的单文件上限')
            return message

        bounded_request = Request(request.scope, limited_receive)
        async with bounded_request.form(max_files=1, max_fields=0) as form:
            file = form.get('file')
            if not isinstance(file, UploadFile) or not file.size:
                raise shot_grid_error(422, 'SG_VERSION_FILE_REQUIRED', '请选择非空的候选文件')
            extension = cls._preflight_file_extension(kind, file.filename or '')
            cls.check_candidate_size(kind, file.size)
            if extension == 'psd':
                if not ShotGridVersionPublishPathAdapter.is_psd_header(await file.read(PSD_HEADER.size)):
                    raise shot_grid_error(422, 'SG_TASK_FILE_TYPE_INVALID', '文件不是有效的 PSD，请检查文件格式')
                await file.seek(0)
            return await CommonService.upload_service(
                request,
                db,
                current_user,
                file,
                access_type='private',
                private_size_limit=limit,
                private_extra_types={'psd': PSD_CONTENT_TYPE} if extension == 'psd' else None,
            )

    @classmethod
    async def preflight_submission(
        cls,
        db: AsyncSession,
        task_id: int,
        command: ShotGridVersionSubmissionPreflightModel,
        current_user: CurrentUserModel,
    ) -> ShotGridVersionSubmissionPreflightResultModel:
        """在私有文件上传前只读校验所有无需读取文件即可确定的提交门禁。"""

        task_context = await cls.require_upload_context(db, task_id, current_user)
        open_issues = await ShotGridVersionSubmissionDao.get_open_issue_identities(db, task_id)
        issue_snapshot_hash = cls._validate_issue_responses(
            task_status=str(task_context['task_status']),
            open_issues=open_issues,
            issue_responses=command.issue_responses,
            target_version_no=command.target_version_no,
        )
        if await ShotGridVersionSubmissionDao.has_unresolved_submission(db, task_id):
            raise shot_grid_error(
                409,
                'SG_VERSION_SUBMISSION_ACTIVE',
                '任务已有正在处理或待处理失败的版本提交',
            )

        target_version, version_no, first_candidate_no = await cls._submission_target(
            db, task_id, task_context['task_status'], command.target_version_no, len(command.candidates)
        )
        await cls._append_directory(db, task_context, target_version.version_id if target_version else None)
        candidate_results: list[ShotGridVersionSubmissionPreflightCandidateResultModel] = []
        for candidate_no, candidate in enumerate(command.candidates, start=first_candidate_no):
            extension = cls._preflight_file_extension(task_context['task_kind'], candidate.file_name)
            cls.check_candidate_size(task_context['task_kind'], candidate.file_size)
            business_file_name = cls.build_business_file_name(
                task_context,
                version_no=version_no,
                candidate_no=candidate_no,
                extension=extension,
            )
            cls.build_target_relative_path(task_context, business_file_name)
            candidate_results.append(
                ShotGridVersionSubmissionPreflightCandidateResultModel(
                    clientFileKey=candidate.client_file_key,
                    candidateNo=candidate_no,
                    candidateNumber=f'V{version_no:03d}_{candidate_no:02d}',
                    fileExtension=extension,
                )
            )
        return ShotGridVersionSubmissionPreflightResultModel(
            ready=True,
            taskId=task_id,
            taskKind=task_context['task_kind'],
            taskStatus=task_context['task_status'],
            candidates=candidate_results,
            maxCandidates=SHOT_GRID_VERSION_SUBMISSION_CONFIG.max_candidates,
            maxFileSizeBytes=SHOT_GRID_VERSION_SUBMISSION_CONFIG.file_limit(task_context['task_kind']),
            maxBatchSizeBytes=SHOT_GRID_VERSION_SUBMISSION_CONFIG.max_batch_size_bytes,
            openIssueSnapshotHash=issue_snapshot_hash,
            allowedActions=['version.add'],
        )

    @classmethod
    async def create_submission(  # noqa: PLR0912, PLR0915
        cls,
        db: AsyncSession,
        task_id: int,
        command: ShotGridVersionSubmissionCreateModel,
        idempotency_key: str | None,
        current_user: CurrentUserModel,
        *,
        path_adapter: ShotGridVersionPublishPathAdapter | None = None,
    ) -> ShotGridVersionSubmissionAcceptedModel:
        """锁定任务并保留版本号；真实文件复制交给独立 Worker。"""

        actor_id, actor_name = cls._actor(current_user)
        normalized_key = cls._normalize_idempotency_key(idempotency_key)
        project_id = await ShotGridVersionSubmissionDao.get_task_project_id(db, task_id)
        if project_id is None:
            raise shot_grid_error(404, 'SG_TASK_NOT_FOUND', '任务不存在或不可见')
        access = await ShotGridProjectAccessService.resolve_access(db, current_user, project_id)

        # 幂等重放优先，不因源文件后续不可用而生成第二个版本号。
        try:
            project = await ShotGridVersionSubmissionDao.lock_project(db, project_id)
            locked_access = await cls._refresh_locked_access(db, current_user, project_id)
            task = await ShotGridVersionSubmissionDao.lock_task(db, project_id, task_id)
            if project is None or task is None:
                raise shot_grid_error(404, 'SG_TASK_NOT_FOUND', '任务不存在或不可见')
            cls._require_submit_access(locked_access, task, actor_id)
            existing = await ShotGridVersionSubmissionDao.get_idempotent_submission_for_update(
                db,
                task_id=task_id,
                submitted_by=actor_id,
                idempotency_key=normalized_key,
            )
            if existing is not None:
                await cls._require_same_command(db, existing, command)
                submission_files = await ShotGridVersionSubmissionDao.get_submission_files(
                    db,
                    existing.submission_id,
                )
                result = cls._accepted(existing, submission_files, task.task_status, replayed=True)
                await db.rollback()
                return result
            cls._require_mutable_project_task(project, task)
            await db.rollback()
        except Exception:
            await db.rollback()
            raise

        try:
            task_context = await cls._require_task_context(db, task_id, actor_id)
            cls._require_context_ready(task_context)
            cls._require_submit_access(access, cls._task_access_view(task_context), actor_id)
            adapter = path_adapter or ShotGridVersionPublishPathAdapter()
            source_snapshots: dict[str, dict[str, Any]] = {}
            for candidate in command.candidates:
                source_file = await FileInfoDao.get_file_info_by_id(db, candidate.file_id)
                await cls._require_source_file_access(db, current_user, source_file, candidate.file_id)
                cls.check_candidate_size(task_context['task_kind'], source_file.file_size)
                inspection = await cls._inspect_source(adapter, source_file, task_context['task_kind'])
                cls.check_candidate_size(task_context['task_kind'], inspection.file_size)
                source_snapshots[candidate.file_id] = {
                    'inspection': inspection,
                    'storage_key': str(source_file.storage_key),
                }
            total_file_size = sum(int(snapshot['inspection'].file_size) for snapshot in source_snapshots.values())
            if total_file_size > SHOT_GRID_VERSION_SUBMISSION_CONFIG.max_batch_size_bytes:
                raise shot_grid_error(422, 'SG_VERSION_BATCH_TOO_LARGE', '候选文件总大小超过批次上限')
            source_hashes = [str(snapshot['inspection'].sha256).casefold() for snapshot in source_snapshots.values()]
            if len(source_hashes) != len(set(source_hashes)):
                raise shot_grid_error(422, 'SG_VERSION_CANDIDATE_DUPLICATE', '同一批次不能重复提交相同内容')
            await db.rollback()
        except Exception:
            await db.rollback()
            raise

        try:
            project = await ShotGridVersionSubmissionDao.lock_project(db, project_id)
            locked_access = await cls._refresh_locked_access(db, current_user, project_id)
            task = await ShotGridVersionSubmissionDao.lock_task(db, project_id, task_id)
            if project is None or task is None:
                raise shot_grid_error(404, 'SG_TASK_NOT_FOUND', '任务不存在或不可见')
            cls._require_submit_access(locked_access, task, actor_id)
            existing = await ShotGridVersionSubmissionDao.get_idempotent_submission_for_update(
                db,
                task_id=task_id,
                submitted_by=actor_id,
                idempotency_key=normalized_key,
            )
            if existing is not None:
                await cls._require_same_command(db, existing, command)
                submission_files = await ShotGridVersionSubmissionDao.get_submission_files(
                    db,
                    existing.submission_id,
                )
                result = cls._accepted(existing, submission_files, task.task_status, replayed=True)
                await db.commit()
                return result
            cls._require_mutable_project_task(project, task)
            task_context = await cls._require_task_context(db, task_id, actor_id)
            cls._require_context_ready(task_context)
            if await ShotGridVersionSubmissionDao.get_unresolved_submission_for_update(db, task_id):
                raise shot_grid_error(
                    409,
                    'SG_VERSION_SUBMISSION_ACTIVE',
                    '任务已有正在处理或待处理失败的版本提交',
                )

            open_issues = await ShotGridVersionSubmissionDao.get_open_issue_identities(
                db,
                task_id,
                for_update=True,
            )
            issue_snapshot_hash = cls._issue_snapshot_hash(open_issues)
            if issue_snapshot_hash != command.open_issue_snapshot_hash:
                raise shot_grid_error(
                    409,
                    'SG_ISSUE_SNAPSHOT_CONFLICT',
                    '预检后的未关闭问题集合已经变化，请刷新任务后重新提交',
                )
            cls._validate_issue_responses(
                task_status=str(task.task_status),
                open_issues=open_issues,
                issue_responses=command.issue_responses,
                target_version_no=command.target_version_no,
            )

            for file_id in sorted(source_snapshots):
                snapshot = source_snapshots[file_id]
                locked_file = await FileInfoDao.get_file_info_by_id_for_update(db, file_id, true())
                await cls._require_locked_source_matches(
                    db,
                    current_user,
                    locked_file,
                    str(snapshot['storage_key']),
                    snapshot['inspection'],
                )
                if await ShotGridVersionSubmissionDao.source_file_is_bound(db, file_id):
                    raise shot_grid_error(409, 'SG_VERSION_FILE_ALREADY_BOUND', '文件已经绑定到其他版本提交')

            target_version, version_no, first_candidate_no = await cls._submission_target(
                db, task_id, task.task_status, command.target_version_no, len(command.candidates), for_update=True
            )
            append_directory = await cls._append_directory(
                db, task_context, target_version.version_id if target_version else None
            )
            # 批次生成时间仅作为元数据保存，不拼入业务文件名。
            generated_at_ms = int(time.time_ns() // 1_000_000)
            candidate_specs: list[dict[str, Any]] = []
            for candidate_no, candidate in enumerate(command.candidates, start=first_candidate_no):
                inspection = source_snapshots[candidate.file_id]['inspection']
                business_file_name = cls.build_business_file_name(
                    task_context,
                    version_no=version_no,
                    candidate_no=candidate_no,
                    extension=inspection.extension,
                )
                target_relative_path = (
                    str(PureWindowsPath(append_directory) / business_file_name)
                    if append_directory
                    else cls.build_target_relative_path(task_context, business_file_name)
                )
                candidate_specs.append(
                    {
                        'candidate': candidate,
                        'candidate_no': candidate_no,
                        'inspection': inspection,
                        'business_file_name': business_file_name,
                        'target_relative_path': target_relative_path,
                        'temporary_relative_path': str(
                            PureWindowsPath(target_relative_path).parent
                            / f'.sgtmp-pending-{candidate_no:02d}-{uuid.uuid4().hex}.part'
                        ),
                    }
                )
            primary_spec = candidate_specs[0]
            now = cls._now()
            submission = await ShotGridVersionSubmissionDao.add_submission(
                db,
                ShotGridVersionSubmission(
                    project_id=project_id,
                    task_id=task_id,
                    source_file_id=primary_spec['candidate'].file_id,
                    reserved_version_no=version_no,
                    submission_mode='append' if command.target_version_no is not None else 'new_round',
                    generated_at_ms=generated_at_ms,
                    business_file_name=primary_spec['business_file_name'],
                    target_relative_path=primary_spec['target_relative_path'],
                    temporary_relative_path=primary_spec['temporary_relative_path'],
                    source_sha256=primary_spec['inspection'].sha256,
                    source_file_size=primary_spec['inspection'].file_size,
                    changelog=command.changelog,
                    ai_params=command.ai_params,
                    open_issue_snapshot_hash=issue_snapshot_hash,
                    submission_status='pending',
                    submitted_by=actor_id,
                    idempotency_key=normalized_key,
                    attempt_count=0,
                    lease_owner=None,
                    lease_until=None,
                    last_error_key=None,
                    last_error_message=None,
                    create_time=now,
                    update_time=now,
                ),
            )
            submission_files = await ShotGridVersionSubmissionDao.add_submission_files(
                db,
                [
                    ShotGridVersionSubmissionFile(
                        submission_id=submission.submission_id,
                        client_file_key=spec['candidate'].client_file_key,
                        candidate_no=spec['candidate_no'],
                        source_file_id=spec['candidate'].file_id,
                        business_file_name=spec['business_file_name'],
                        target_relative_path=spec['target_relative_path'],
                        temporary_relative_path=spec['temporary_relative_path'],
                        source_sha256=spec['inspection'].sha256,
                        source_file_size=spec['inspection'].file_size,
                        candidate_note=spec['candidate'].candidate_note,
                        generation_prompt=spec['candidate'].generation_prompt,
                        sort_order=spec['candidate'].sort_order,
                        publish_status='pending',
                        published_time=None,
                        last_error_key=None,
                        last_error_message=None,
                        create_time=now,
                        update_time=now,
                    )
                    for spec in candidate_specs
                ],
            )
            now = cls._now()
            await ShotGridVersionSubmissionDao.add_issue_responses(
                db,
                [
                    ShotGridVersionIssueResponse(
                        project_id=project_id,
                        submission_id=submission.submission_id,
                        note_id=item.issue_id,
                        response_text=item.response_text,
                        responded_by=actor_id,
                        create_time=now,
                    )
                    for item in command.issue_responses
                ],
            )
            await FileReferenceService.replace_business_file_references_services(
                db,
                cls.TEMP_REFERENCE_TYPE,
                str(submission.submission_id),
                [candidate.file_id for candidate in command.candidates],
                actor_name,
                true(),
                business_name=f'V{version_no:03d} 候选文件',
            )
            await cls._audit(
                db,
                method='create_submission',
                business_type=BusinessType.INSERT.value,
                request_method='POST',
                actor_name=actor_name,
                current_user=current_user,
                oper_url=f'/shot-grid/tasks/{task_id}/version-submissions',
                payload={'taskId': task_id, 'candidateCount': len(command.candidates)},
                result={
                    'submissionId': submission.submission_id,
                    'submissionMode': submission.submission_mode,
                    'reservedVersionNo': version_no,
                    'submissionStatus': 'pending',
                },
            )
            result = cls._accepted(submission, submission_files, task.task_status, replayed=False)
            previous_version = (
                await ShotGridVersionSubmissionDao.get_latest_version(db, task_id)
                if task.task_status == 'revision'
                else None
            )
            previous_version_id = previous_version.version_id if previous_version else None
            await db.commit()
            if previous_version_id is not None:
                await publish_version_changed(previous_version_id, 'submission.accepted')
            return result
        except IntegrityError as exc:
            await db.rollback()
            constraint = cls._constraint_name(exc)
            if constraint == 'uk_sg_submission_task_user_idempotency':
                return await cls._recover_idempotency_replay(
                    db,
                    project_id=project_id,
                    task_id=task_id,
                    actor_id=actor_id,
                    idempotency_key=normalized_key,
                    command=command,
                    current_user=current_user,
                )
            mapped = cls._map_integrity_error(constraint)
            if mapped is not None:
                raise mapped from exc
            raise
        except Exception:
            await db.rollback()
            raise

    @classmethod
    async def get_submission_status(
        cls,
        db: AsyncSession,
        submission_id: int,
        current_user: CurrentUserModel,
    ) -> ShotGridVersionSubmissionStatusModel:
        actor_id, _ = cls._actor(current_user)
        row = await ShotGridVersionSubmissionDao.get_submission_status_row(db, submission_id)
        if row is None:
            raise shot_grid_error(404, 'SG_VERSION_SUBMISSION_NOT_FOUND', '版本提交不存在或不可见')
        access = await ShotGridProjectAccessService.resolve_access(db, current_user, row['project_id'])
        cls._require_submission_access(access, row, actor_id)
        submission_files = await ShotGridVersionSubmissionDao.get_submission_files(db, submission_id)
        return cls._status_model(row, submission_files)

    @classmethod
    async def get_current_submission_status(
        cls,
        db: AsyncSession,
        task_id: int,
        current_user: CurrentUserModel,
    ) -> ShotGridVersionSubmissionStatusModel | None:
        """读取任务当前未解决提交，供页面刷新后恢复轮询或人工重试。"""

        actor_id, _ = cls._actor(current_user)
        project_id = await ShotGridVersionSubmissionDao.get_task_project_id(db, task_id)
        if project_id is None:
            raise shot_grid_error(404, 'SG_TASK_NOT_FOUND', '任务不存在或不可见')
        access = await ShotGridProjectAccessService.resolve_access(db, current_user, project_id)
        row = await ShotGridVersionSubmissionDao.get_current_submission_status_row(db, task_id)
        if row is None:
            return None
        cls._require_submission_access(access, row, actor_id)
        submission_files = await ShotGridVersionSubmissionDao.get_submission_files(db, row['submission_id'])
        return cls._status_model(row, submission_files)

    @classmethod
    async def retry_submission(  # noqa: PLR0912, PLR0915 - 重试校验与租约恢复须保持同一事务
        cls,
        db: AsyncSession,
        submission_id: int,
        current_user: CurrentUserModel,
        *,
        path_adapter: ShotGridVersionPublishPathAdapter | None = None,
    ) -> ShotGridVersionSubmissionAcceptedModel:
        """人工重试失败提交，复用版本号、时间戳、业务名和目标路径。"""

        actor_id, actor_name = cls._actor(current_user)
        row = await ShotGridVersionSubmissionDao.get_submission_status_row(db, submission_id)
        if row is None:
            raise shot_grid_error(404, 'SG_VERSION_SUBMISSION_NOT_FOUND', '版本提交不存在或不可见')
        access = await ShotGridProjectAccessService.resolve_access(db, current_user, row['project_id'])
        cls._require_retry_access(access, row, actor_id)
        if row['submitted_by'] != actor_id:
            raise shot_grid_error(403, 'SG_PROJECT_ACCESS_DENIED', '仅原提交人可以重试本人提交')
        if row['submission_status'] != 'failed':
            raise shot_grid_error(409, 'SG_VERSION_SUBMISSION_NOT_RETRYABLE', '当前版本提交状态不可重试')

        try:
            task_context = await cls._require_task_context(db, row['task_id'], actor_id)
            cls._require_context_ready(task_context)
            adapter = path_adapter or ShotGridVersionPublishPathAdapter()
            submission_files = await ShotGridVersionSubmissionDao.get_submission_files(db, submission_id)
            source_snapshots: dict[str, dict[str, Any]] = {}
            for submission_file in submission_files:
                source_file = await FileInfoDao.get_file_info_by_id(db, submission_file.source_file_id)
                await cls._require_source_file_access(
                    db,
                    current_user,
                    source_file,
                    submission_file.source_file_id,
                )
                inspection = await cls._inspect_source(adapter, source_file, task_context['task_kind'])
                source_snapshots[submission_file.source_file_id] = {
                    'inspection': inspection,
                    'storage_key': str(source_file.storage_key),
                }
            await db.rollback()
        except Exception:
            await db.rollback()
            raise

        try:
            project = await ShotGridVersionSubmissionDao.lock_project(db, row['project_id'])
            locked_access = await cls._refresh_locked_access(db, current_user, row['project_id'])
            task = await ShotGridVersionSubmissionDao.lock_task(db, row['project_id'], row['task_id'])
            cls._require_mutable_project_task(project, task)
            cls._require_retry_access(locked_access, task, actor_id)
            submission = await ShotGridVersionSubmissionDao.lock_submission(
                db,
                row['project_id'],
                row['task_id'],
                submission_id,
            )
            if submission is None:
                raise shot_grid_error(404, 'SG_VERSION_SUBMISSION_NOT_FOUND', '版本提交不存在或不可见')
            if submission.submitted_by != actor_id:
                raise shot_grid_error(403, 'SG_PROJECT_ACCESS_DENIED', '仅原提交人可以重试本人提交')
            if submission.submission_status != 'failed':
                raise shot_grid_error(409, 'SG_VERSION_SUBMISSION_NOT_RETRYABLE', '当前版本提交状态不可重试')
            if getattr(submission, 'submission_mode', 'new_round') == 'append':
                await cls._submission_target(
                    db, task.task_id, task.task_status, submission.reserved_version_no, 0, for_update=True
                )
            elif task.task_status not in {'in_progress', 'revision', 'pending_review'}:
                raise shot_grid_error(409, 'SG_INVALID_STATE_TRANSITION', '任务当前状态不能重试新轮次')
            task_context = await cls._require_task_context(db, row['task_id'], actor_id)
            cls._require_context_ready(task_context)
            submission_files = await ShotGridVersionSubmissionDao.get_submission_files(
                db,
                submission_id,
                for_update=True,
            )
            for file_id in sorted(source_snapshots):
                snapshot = source_snapshots[file_id]
                locked_file = await FileInfoDao.get_file_info_by_id_for_update(db, file_id, true())
                await cls._require_locked_source_matches(
                    db,
                    current_user,
                    locked_file,
                    str(snapshot['storage_key']),
                    snapshot['inspection'],
                )
            for submission_file in submission_files:
                inspection = source_snapshots[submission_file.source_file_id]['inspection']
                if (
                    inspection.sha256.casefold() != submission_file.source_sha256.casefold()
                    or inspection.file_size != submission_file.source_file_size
                ):
                    raise shot_grid_error(
                        409,
                        'SG_VERSION_SOURCE_FILE_CHANGED',
                        '平台源文件摘要或大小已发生变化',
                    )
                if not cls._matches_target_snapshot(
                    task_context, submission_file.business_file_name, submission_file.target_relative_path
                ):
                    raise shot_grid_error(
                        409,
                        'SG_VERSION_TARGET_PATH_CONFLICT',
                        '版本发布路径快照与当前任务不一致',
                    )

            submission.submission_status = 'pending'
            submission.attempt_count = 0
            submission.lease_owner = None
            submission.lease_until = None
            submission.last_error_key = None
            submission.last_error_message = None
            now = cls._now()
            submission.update_time = now
            await ShotGridVersionSubmissionDao.reset_failed_submission_files(db, submission_id, now)
            await cls._audit(
                db,
                method='retry_submission',
                business_type=BusinessType.UPDATE.value,
                request_method='POST',
                actor_name=actor_name,
                current_user=current_user,
                oper_url=f'/shot-grid/version-submissions/{submission_id}/retry',
                payload={'submissionId': submission_id},
                result={'submissionStatus': 'pending'},
            )
            submission_files = await ShotGridVersionSubmissionDao.get_submission_files(
                db,
                submission.submission_id,
            )
            result = cls._accepted(submission, submission_files, task.task_status, replayed=False)
            await db.commit()
            return result
        except Exception:
            await db.rollback()
            raise

    @classmethod
    async def commit_published_submission(  # noqa: PLR0912, PLR0915 - 轮次和追加的正式入库保持原子事务
        cls,
        db: AsyncSession,
        *,
        submission_id: int,
        worker_id: str,
        attempt_count: int,
        published_sha256: str | None = None,
        published_file_size: int | None = None,
    ) -> tuple[int, int]:
        """带 fencing 的正式短事务；返回版本ID和自动审核单ID。"""

        status_row = await ShotGridVersionSubmissionDao.get_submission_status_row(db, submission_id)
        if status_row is None:
            raise shot_grid_error(404, 'SG_VERSION_SUBMISSION_NOT_FOUND', '版本提交不存在')
        try:
            project = await ShotGridVersionSubmissionDao.lock_project(db, status_row['project_id'])
            task = await ShotGridVersionSubmissionDao.lock_task(
                db,
                status_row['project_id'],
                status_row['task_id'],
            )
            cls._require_mutable_project_task(project, task)
            submission = await ShotGridVersionSubmissionDao.lock_submission(
                db,
                status_row['project_id'],
                status_row['task_id'],
                submission_id,
            )
            if (
                submission is None
                or submission.submission_status != 'committing'
                or submission.lease_owner != worker_id
                or submission.attempt_count != attempt_count
            ):
                raise shot_grid_error(409, 'SG_VERSION_PUBLISH_LEASE_LOST', '版本发布租约已经失效')
            is_append = getattr(submission, 'submission_mode', 'new_round') == 'append'
            if is_append:
                version, _, _ = await cls._submission_target(
                    db,
                    task.task_id,
                    task.task_status,
                    submission.reserved_version_no,
                    0,
                    for_update=True,
                )
            elif task.task_status not in {'in_progress', 'revision', 'pending_review'}:
                raise shot_grid_error(409, 'SG_INVALID_STATE_TRANSITION', '任务当前状态不能提交新版本')
            task_context = await cls._require_task_context(db, submission.task_id, submission.submitted_by)
            cls._require_context_ready(task_context)
            submission_files = await ShotGridVersionSubmissionDao.get_submission_files(
                db,
                submission_id,
                for_update=True,
            )
            if not submission_files or any(item.publish_status != 'published' for item in submission_files):
                raise shot_grid_error(409, 'SG_VERSION_CANDIDATES_NOT_PUBLISHED', '候选文件尚未全部发布完成')
            primary_submission_file = submission_files[0]
            if (
                published_sha256 is not None
                and published_sha256.casefold() != primary_submission_file.source_sha256.casefold()
            ) or (published_file_size is not None and published_file_size != primary_submission_file.source_file_size):
                raise shot_grid_error(409, 'SG_VERSION_SOURCE_FILE_CHANGED', '发布文件摘要或大小校验失败')
            source_files: dict[str, SysFileInfo] = {}
            for file_id in sorted(item.source_file_id for item in submission_files):
                source_file = await FileInfoDao.get_file_info_by_id_for_update(db, file_id, true())
                source_files[file_id] = source_file
            for submission_file in submission_files:
                if not cls._matches_target_snapshot(
                    task_context, submission_file.business_file_name, submission_file.target_relative_path
                ):
                    raise shot_grid_error(
                        409,
                        'SG_VERSION_TARGET_PATH_CONFLICT',
                        '版本发布路径快照与当前任务不一致',
                    )
                cls._require_formal_source_file(source_files[submission_file.source_file_id], submission_file)
            actor_name = await cls._get_submitter_name(db, submission.submitted_by)
            now = cls._now()
            previous_version_id = None
            if not is_append:
                previous_version = await ShotGridVersionSubmissionDao.get_latest_version(db, task.task_id)
                previous_version_id = previous_version.version_id if previous_version else None
                if previous_version is not None and previous_version.version_status == 'pending_review':
                    # 新版发布成功才收起旧轮次；文件、意见草稿及审核历史仍保留。
                    previous_review = await ShotGridReviewDao.get_auto_review_list_for_update(
                        db, submission.project_id, previous_version.version_id
                    )
                    if previous_review is None or previous_review.review_status != 'active':
                        raise shot_grid_error(409, 'SG_REVIEW_STATE_CHANGED', '上一轮审核状态已变化，请刷新')
                    previous_review.review_status = 'archived'
                    previous_review.lock_version += 1
                    previous_review.update_by = actor_name
                    previous_review.update_time = now
                    previous_version.lock_version += 1
                version = await ShotGridVersionSubmissionDao.add_version(
                    db,
                    ShotGridVersion(
                        project_id=submission.project_id,
                        task_id=submission.task_id,
                        submission_id=submission.submission_id,
                        version_no=submission.reserved_version_no,
                        version_status='pending_review',
                        changelog=submission.changelog,
                        ai_params=submission.ai_params,
                        submitted_by=submission.submitted_by,
                        submitted_time=now,
                        generated_at_ms=submission.generated_at_ms,
                        selected_candidate_id=None,
                        selected_by=None,
                        selected_time=None,
                        lock_version=0,
                    ),
                )
            candidates = await ShotGridVersionSubmissionDao.add_version_candidates(
                db,
                [
                    ShotGridVersionCandidate(
                        project_id=submission.project_id,
                        version_id=version.version_id,
                        submission_file_id=submission_file.submission_file_id,
                        candidate_no=submission_file.candidate_no,
                        candidate_note=submission_file.candidate_note,
                        generation_prompt=submission_file.generation_prompt,
                        sort_order=submission_file.candidate_no - 1,
                        create_by=actor_name,
                        create_time=now,
                    )
                    for submission_file in submission_files
                ],
            )
            selected_candidate_id = (
                version.selected_candidate_id
                if is_append
                else cls._initialize_single_candidate_selection(version, candidates)
            )
            if is_append:
                version.lock_version += 1
            media_kind = {'shot_video': 'video', 'asset_image': 'image'}.get(str(task_context['task_kind']))
            for candidate, submission_file in zip(candidates, submission_files, strict=True):
                await ShotGridVersionSubmissionDao.add_version_file(
                    db,
                    ShotGridVersionFile(
                        version_id=version.version_id,
                        candidate_id=candidate.candidate_id,
                        file_id=submission_file.source_file_id,
                        file_role='review_media',
                        business_file_name=submission_file.business_file_name,
                        nas_relative_path=submission_file.target_relative_path,
                        nas_sha256=submission_file.source_sha256,
                        nas_file_size=submission_file.source_file_size,
                        published_time=now,
                        is_primary='1' if candidate.candidate_id == selected_candidate_id else '0',
                        sort_order=submission_file.candidate_no - 1,
                        create_by=actor_name,
                        create_time=now,
                    ),
                )
                if media_kind is not None:
                    await ShotGridMediaDerivationDao.add_task(
                        db,
                        candidate_id=candidate.candidate_id,
                        version_id=version.version_id,
                        source_file_id=submission_file.source_file_id,
                        media_kind=media_kind,
                        now=now,
                    )
            await FileReferenceService.replace_business_file_references_services(
                db,
                cls.VERSION_REFERENCE_TYPE,
                str(version.version_id),
                (
                    await ShotGridVersionSubmissionDao.get_version_file_ids(db, version.version_id)
                    if is_append
                    else [submission_file.source_file_id for submission_file in submission_files]
                ),
                actor_name,
                true(),
                business_name=f'V{submission.reserved_version_no:03d} 候选文件',
            )
            await FileReferenceService.remove_business_file_references_services(
                db,
                cls.TEMP_REFERENCE_TYPE,
                str(submission.submission_id),
            )

            if is_append:
                review_list = await ShotGridReviewDao.get_auto_review_list_for_update(
                    db, submission.project_id, version.version_id
                )
                if review_list is None or review_list.review_status != 'active':
                    raise shot_grid_error(409, 'SG_VERSION_APPEND_CLOSED', '当前轮次审核单已关闭')
                review_list.lock_version += 1
                review_list.update_time = now
            else:
                review_list = await ShotGridReviewDao.add_auto_review_list(
                    db,
                    ShotGridReviewList(
                        project_id=submission.project_id,
                        auto_version_id=version.version_id,
                        review_list_name=cls._review_list_name(task.task_name, submission.reserved_version_no),
                        description=None,
                        review_date=None,
                        review_mode='auto_single',
                        review_status='active',
                        create_by=actor_name,
                        create_time=now,
                        update_by=actor_name,
                        update_time=now,
                        remark=None,
                        lock_version=0,
                        del_flag='0',
                    ),
                    ShotGridReviewListVersion(
                        version_id=version.version_id,
                        sort_order=0,
                        create_by=actor_name,
                        create_time=now,
                    ),
                )
            task.task_status = 'pending_review'
            task.update_by = actor_name
            task.update_time = now
            task.lock_version += 1
            submission.submission_status = 'committed'
            submission.lease_owner = None
            submission.lease_until = None
            submission.last_error_key = None
            submission.last_error_message = None
            submission.update_time = now
            await cls._audit_worker_commit(
                db,
                submission=submission,
                version_id=version.version_id,
                review_list_id=review_list.review_list_id,
                actor_name=actor_name,
            )
            result_ids = (version.version_id, review_list.review_list_id)
            await db.commit()
            await publish_version_changed(result_ids[0], 'candidates.appended' if is_append else 'version.created')
            # 列表仍订阅上一轮版本，通知其回源后切换到新版本订阅。
            if previous_version_id is not None:
                await publish_version_changed(previous_version_id, 'version.superseded')
            return result_ids
        except Exception:
            await db.rollback()
            raise

    @staticmethod
    def _initialize_single_candidate_selection(
        version: ShotGridVersion,
        candidates: list[ShotGridVersionCandidate],
    ) -> int | None:
        """单候选无需人工比较，系统直接将其设为本轮最佳。"""

        if len(candidates) != 1:
            return None
        candidate_id = int(candidates[0].candidate_id)
        version.selected_candidate_id = candidate_id
        return candidate_id

    @classmethod
    async def download_version_file(
        cls,
        request: Request,
        db: AsyncSession,
        current_user: CurrentUserModel,
        *,
        version_id: int,
        file_id: str,
        range_header: str | None,
    ) -> FileDownloadResult:
        """基于版本文件关系授权，并复用平台私有文件流式下载与显式 deny。"""

        row = await ShotGridVersionSubmissionDao.get_version_file_access(
            db,
            version_id=version_id,
            file_id=file_id,
        )
        if row is None:
            raise shot_grid_error(403, 'SG_FILE_ACCESS_DENIED', '文件不存在或无权访问')
        await ShotGridProjectAccessService.resolve_access(db, current_user, row['project_id'])
        try:
            return await CommonService.download_managed_file_services(
                request,
                db,
                current_user,
                file_id,
                business_access_granted=True,
                download_filename=row['business_file_name'],
                range_header=range_header,
            )
        except ServiceException as exc:
            raise shot_grid_error(403, 'SG_FILE_ACCESS_DENIED', '文件不存在或无权访问') from exc

    @classmethod
    async def create_playback_ticket(
        cls,
        request: Request,
        db: AsyncSession,
        current_user: CurrentUserModel,
        *,
        version_id: int,
        file_id: str,
    ) -> ShotGridPlaybackTicketModel:
        """在完整文件授权通过后签发资源绑定的短期播放票据。"""

        row = await ShotGridVersionSubmissionDao.get_version_file_access(db, version_id=version_id, file_id=file_id)
        if row is None:
            raise shot_grid_error(403, 'SG_FILE_ACCESS_DENIED', '文件不存在或无权访问')
        await ShotGridProjectAccessService.resolve_access(db, current_user, row['project_id'])
        file_info = await FileInfoDao.get_file_info_by_id(db, file_id)
        if file_info is None or file_info.status != 'active' or file_info.del_flag != '0':
            raise shot_grid_error(403, 'SG_FILE_ACCESS_DENIED', '文件不存在或无权访问')
        allowed = await CommonService.check_private_file_download_permission_services(
            db,
            current_user,
            file_info,
            file_id,
            business_access_granted=True,
        )
        if not allowed:
            raise shot_grid_error(403, 'SG_FILE_ACCESS_DENIED', '文件不存在或无权访问')
        token = await ShotGridPlaybackTicketService.create(
            request.app.state.redis,
            request,
            version_id=version_id,
            file_id=file_id,
            current_user=current_user,
        )
        return ShotGridPlaybackTicketModel(
            playbackUrl=f'/shot-grid/playback/{token}/versions/{version_id}/files/{file_id}',
            expiresInSeconds=SHOT_GRID_PLAYBACK_CONFIG.ticket_ttl_seconds,
        )

    @classmethod
    def build_business_file_name(
        cls,
        context: dict[str, Any],
        *,
        version_no: int,
        candidate_no: int = 1,
        extension: str,
    ) -> str:
        """新文件名以版本及候选号结尾；长资产名采用稳定摘要缩短。"""

        project_code = context['project_code']
        producer_code = context.get('producer_code')
        if not producer_code:
            raise shot_grid_error(422, 'SG_PRODUCER_CODE_REQUIRED', '任务制作人尚未设置用户昵称')
        if candidate_no <= 0 or candidate_no > MAX_CANDIDATE_NUMBER:
            raise shot_grid_error(422, 'SG_VERSION_CANDIDATE_NUMBER_INVALID', '候选小编号超出允许范围')
        version_segment = f'V{version_no:03d}_{candidate_no:02d}'
        if context['task_kind'] == 'shot_video':
            if extension not in {'mp4', 'mov'}:
                raise shot_grid_error(422, 'SG_TASK_FILE_TYPE_INVALID', '镜头任务只允许MP4或MOV')
            filename = (
                f'{project_code}_EP{int(context["episode_no"]):03d}_{int(context["scene_no"]):03d}_'
                f'{format_shot_code(int(context["shot_no"]))}_{producer_code}_{version_segment}.{extension}'
            )
        elif context['task_kind'] == 'asset_image':
            if extension not in {'jpg', 'png', 'psd'}:
                raise shot_grid_error(422, 'SG_TASK_FILE_TYPE_INVALID', '资产任务只允许 JPG、PNG 或 PSD')
            production_item = cls._normalize_filename_segment(context.get('production_item'))
            if not production_item:
                raise shot_grid_error(
                    422,
                    'SG_ASSET_PRODUCTION_ITEM_REQUIRED',
                    '资产制作分项尚未填写，不能生成版本文件名',
                )
            asset_name = cls._normalize_filename_segment(context.get('asset_name'))
            if not asset_name:
                raise shot_grid_error(422, 'SG_STORAGE_PATH_INVALID', '资产名称无法生成安全文件名')
            fixed_prefix = f'{project_code}_Asset_{context["asset_type"]}_'
            fixed_suffix = f'_{producer_code}_{version_segment}.{extension}'
            variable = f'{asset_name}_{production_item}'
            max_variable_length = MAX_BUSINESS_FILENAME_LENGTH - len(fixed_prefix) - len(fixed_suffix)
            if max_variable_length < MIN_SHORTENED_VARIABLE_LENGTH:
                raise shot_grid_error(422, 'SG_STORAGE_PATH_INVALID', '业务文件名固定字段过长')
            if len(variable) > max_variable_length:
                digest = hashlib.sha256(variable.encode('utf-8')).hexdigest()[:10]
                available = max_variable_length - len(digest) - 2
                asset_budget = max(1, available // 2)
                item_budget = max(1, available - asset_budget)
                variable = f'{asset_name[:asset_budget]}_{production_item[:item_budget]}_{digest}'
            filename = f'{fixed_prefix}{variable}{fixed_suffix}'
        else:
            raise shot_grid_error(422, 'SG_TASK_FILE_TYPE_INVALID', '任务类型不支持版本文件')
        if len(filename) > MAX_BUSINESS_FILENAME_LENGTH or WINDOWS_FILENAME_FORBIDDEN.search(filename):
            raise shot_grid_error(422, 'SG_STORAGE_PATH_INVALID', '生成的业务文件名不安全')
        return filename

    @classmethod
    def build_target_relative_path(
        cls, context: dict[str, Any], business_file_name: str, *, legacy: bool = False
    ) -> str:
        """新提交按版本隔离；旧快照仅供原批次重试或同轮追加。"""
        if context['task_kind'] == 'shot_video':
            if not context.get('shot_storage_dir_name'):
                raise shot_grid_error(409, 'SG_VERSION_TARGET_PATH_CONFLICT', '镜头目录快照不完整')
            parts = ('VIDEO', context.get('episode_storage_dir_name'), context.get('shot_storage_dir_name'))
            if not legacy:
                parts = (
                    'SHOT',
                    context.get('episode_storage_dir_name'),
                    f'{int(context["scene_no"]):03d}',
                    format_shot_code(int(context['shot_no'])),
                )
        else:
            parts = ('ASSET', context.get('asset_type'), context.get('asset_storage_dir_name'))
            if not legacy:
                # 名称便于找文件，稳定分项 ID 防止清洗重名及归档后同名分项混用目录。
                label = cls._normalize_filename_segment(context.get('production_item'))
                item_id = context.get('asset_item_id')
                if not label or not isinstance(item_id, int) or item_id <= 0:
                    raise shot_grid_error(409, 'SG_VERSION_TARGET_PATH_CONFLICT', '制作分项目录身份不完整')
                parts += (f'{label[:80]}__{item_id}',)
        if not legacy:
            match = re.search(r'_(V[0-9]{3,})_[0-9]+\.[a-z0-9]+$', business_file_name)
            if not match:
                raise shot_grid_error(409, 'SG_VERSION_TARGET_PATH_CONFLICT', '版本文件名缺少版本编号')
            parts += (match.group(1),)
        parts += (business_file_name,)
        if any(not isinstance(part, str) or not part for part in parts):
            raise shot_grid_error(409, 'SG_VERSION_TARGET_PATH_CONFLICT', '任务目录快照不完整')
        path = str(PureWindowsPath(*parts))
        ShotGridVersionPublishPathAdapter._relative_parts_for_publish(path)
        return path

    @classmethod
    def _matches_target_snapshot(cls, context: dict[str, Any], name: str, path: str) -> bool:
        # 历史批次不换目录、不迁移；只接受当前任务精确匹配的新旧两种布局。
        if path == cls.build_target_relative_path(context, name, legacy=True):
            return True
        return path == cls.build_target_relative_path(context, name)

    @classmethod
    async def _append_directory(cls, db: AsyncSession, context: dict[str, Any], version_id: int | None) -> str | None:
        if version_id is None:
            return None
        path = await ShotGridVersionSubmissionDao.get_version_source_path(db, version_id)
        if not path or not cls._matches_target_snapshot(context, PureWindowsPath(path).name, path):
            raise shot_grid_error(409, 'SG_VERSION_TARGET_PATH_CONFLICT', '原版本目录无法核对，请刷新后重试')
        return str(PureWindowsPath(path).parent)

    @staticmethod
    def check_candidate_size(task_kind: str, size: int) -> None:
        limit = SHOT_GRID_VERSION_SUBMISSION_CONFIG.file_limit(task_kind)
        if size > limit:
            raise shot_grid_error(422, 'SG_VERSION_FILE_TOO_LARGE', f'候选文件不能超过 {limit // 1024**2} MiB')

    @staticmethod
    def _preflight_file_extension(task_kind: str, file_name: str) -> str:
        extension = file_name.rsplit('.', 1)[-1].casefold() if '.' in file_name else ''
        allowed = {'mp4', 'mov'} if task_kind == 'shot_video' else {'jpg', 'png', 'psd'}
        if extension not in allowed:
            message = '镜头任务只允许MP4或MOV' if task_kind == 'shot_video' else '资产任务只允许 JPG、PNG 或 PSD'
            raise shot_grid_error(422, 'SG_TASK_FILE_TYPE_INVALID', message)
        return extension

    @classmethod
    def _require_context_ready(cls, context: dict[str, Any]) -> None:
        if context['project_status'] in {'completed', 'archived'}:
            raise shot_grid_error(409, 'SG_INVALID_STATE_TRANSITION', '已完成或归档项目不能提交版本')
        if context['task_status'] not in {'in_progress', 'revision', 'pending_review'}:
            raise shot_grid_error(409, 'SG_INVALID_STATE_TRANSITION', '任务当前状态不能提交版本')
        if context['storage_status'] != 'ready' or context['directory_operation_status'] != 'succeeded':
            raise shot_grid_error(409, 'SG_PROJECT_NOT_READY', '项目或任务目标 NAS 目录尚未就绪')
        if (
            context['member_status'] != 'active'
            or 'creator' not in (context.get('assignee_project_roles') or [])
            or context['assignee_user_status'] != '0'
        ):
            raise shot_grid_error(409, 'SG_TASK_ASSIGNEE_STATE_INVALID', '任务制作人当前不是有效制作人员')
        if context.get('assignee_user_del_flag') != '0' or not context.get('producer_code'):
            raise shot_grid_error(422, 'SG_PRODUCER_CODE_REQUIRED', '任务制作人尚未设置用户昵称')
        if context['task_kind'] == 'shot_video':
            statuses = (
                context.get('episode_lifecycle_status'),
                context.get('scene_lifecycle_status'),
                context.get('shot_lifecycle_status'),
            )
        else:
            statuses = (
                context.get('asset_lifecycle_status'),
                context.get('asset_item_lifecycle_status'),
            )
            if not cls._normalize_filename_segment(context.get('production_item')):
                raise shot_grid_error(
                    422,
                    'SG_ASSET_PRODUCTION_ITEM_REQUIRED',
                    '资产制作分项尚未填写，不能提交版本',
                )
        if any(status != 'active' for status in statuses):
            raise shot_grid_error(409, 'SG_INVALID_STATE_TRANSITION', '任务目标已归档，不能提交版本')

    @staticmethod
    def _require_mutable_project_task(project: Any, task: ShotGridTask | None) -> None:
        if project is None or task is None:
            raise shot_grid_error(404, 'SG_TASK_NOT_FOUND', '任务不存在或不可见')
        if project.project_status in {'completed', 'archived'}:
            raise shot_grid_error(409, 'SG_INVALID_STATE_TRANSITION', '已完成或归档项目不能提交版本')
        if task.task_status not in {'in_progress', 'revision', 'pending_review'}:
            raise shot_grid_error(409, 'SG_INVALID_STATE_TRANSITION', '任务当前状态不能提交版本')

    @classmethod
    async def _submission_target(
        cls,
        db: AsyncSession,
        task_id: int,
        task_status: str,
        target_version_no: int | None,
        candidate_count: int,
        *,
        for_update: bool = False,
    ) -> tuple[Any, int, int]:
        """明确区分新轮次与追加，禁止过期追加请求转换成返修提交。"""
        if target_version_no is None:
            if task_status not in {'in_progress', 'revision', 'pending_review'}:
                raise shot_grid_error(409, 'SG_INVALID_STATE_TRANSITION', '当前任务不能提交新版本')
            return None, await ShotGridVersionSubmissionDao.next_reserved_version_no(db, task_id), 1
        version = await ShotGridVersionSubmissionDao.get_latest_version(db, task_id, for_update=for_update)
        if (
            task_status != 'pending_review'
            or version is None
            or version.version_no != target_version_no
            or version.version_status != 'pending_review'
        ):
            raise shot_grid_error(409, 'SG_VERSION_APPEND_CLOSED', '该轮次已不能追加候选，请刷新任务')
        if int(getattr(version, 'review_cycle', 1) or 1) > 1:
            raise shot_grid_error(409, 'SG_REVIEW_REOPEN_FROZEN', '重新审核期间不能追加候选，请等待退回后提交下一版')
        last_no = await ShotGridVersionSubmissionDao.get_last_candidate_no(db, version.version_id)
        if last_no + candidate_count > MAX_CANDIDATE_NUMBER:
            raise shot_grid_error(422, 'SG_VERSION_CANDIDATE_LIMIT', '单轮候选总数不能超过99个')
        return version, target_version_no, last_no + 1

    @staticmethod
    def _require_submit_access(
        access: ShotGridProjectAccessModel,
        task: Any,
        actor_id: int,
    ) -> None:
        if not access.has_role('creator') or access.user_id != actor_id or actor_id not in task_assignee_ids(task):
            raise shot_grid_error(
                403,
                'SG_PROJECT_ACCESS_DENIED',
                '只有当前任务负责制作人员可以提交新版本',
            )

    @classmethod
    def _require_retry_access(
        cls,
        access: ShotGridProjectAccessModel,
        task: Any,
        actor_id: int,
    ) -> None:
        """重试仍属于制作人提交链，管理人员不能代替负责人重试。"""

        cls._require_submit_access(access, task, actor_id)

    @staticmethod
    def _require_submission_access(
        access: ShotGridProjectAccessModel,
        row: dict[str, Any],
        actor_id: int,
    ) -> None:
        if access.has_all_scope or access.has_role('director'):
            return
        if not access.has_role('creator') or row['submitted_by'] != actor_id or actor_id not in task_assignee_ids(row):
            raise shot_grid_error(403, 'SG_PROJECT_ACCESS_DENIED', '无权访问该版本提交')

    @staticmethod
    async def _require_source_file_access(
        db: AsyncSession,
        current_user: CurrentUserModel,
        file_info: SysFileInfo | None,
        file_id: str,
    ) -> None:
        if (
            file_info is None
            or file_info.status != 'active'
            or file_info.del_flag != '0'
            or file_info.storage_type != 'local'
            or file_info.access_type != 'private'
        ):
            raise shot_grid_error(403, 'SG_FILE_ACCESS_DENIED', '源文件不存在或无权使用')
        allowed = await CommonService.check_private_file_download_permission_services(
            db,
            current_user,
            file_info,
            file_id,
        )
        if not allowed:
            raise shot_grid_error(403, 'SG_FILE_ACCESS_DENIED', '源文件不存在或无权使用')

    @staticmethod
    async def _inspect_source(
        adapter: ShotGridVersionPublishPathAdapter,
        file_info: SysFileInfo,
        task_kind: str,
    ) -> Any:
        try:
            return await adapter.inspect_source(
                storage_key=file_info.storage_key,
                task_kind=task_kind,
                declared_extension=file_info.extension,
                expected_sha256=file_info.file_hash,
                expected_file_size=file_info.file_size,
            )
        except VersionPublishPathAdapterError as exc:
            http_status_by_key = {
                'SG_TASK_FILE_TYPE_INVALID': 422,
                'SG_STORAGE_PATH_INVALID': 422,
                'SG_VERSION_SOURCE_FILE_CHANGED': 409,
                'SG_NAS_TEMP_CONTENT_CONFLICT': 409,
                'SG_NAS_TARGET_CONTENT_CONFLICT': 409,
                'SG_VERSION_SOURCE_FILE_UNAVAILABLE': 503,
                'SG_STORAGE_ROOT_UNAVAILABLE': 503,
            }
            http_status = http_status_by_key.get(exc.error_key)
            if http_status is None:
                raise shot_grid_error(503, 'SG_VERSION_SUBMISSION_FAILED', '源文件校验执行失败') from exc
            raise shot_grid_error(http_status, exc.error_key, exc.safe_message) from exc

    @staticmethod
    async def _require_locked_source_matches(
        db: AsyncSession,
        current_user: CurrentUserModel,
        locked_file: SysFileInfo | None,
        source_storage_key_snapshot: str,
        inspection: Any,
    ) -> None:
        if (
            locked_file is None
            or locked_file.status != 'active'
            or locked_file.del_flag != '0'
            or locked_file.storage_type != 'local'
            or locked_file.access_type != 'private'
            or locked_file.storage_key != source_storage_key_snapshot
            or locked_file.file_hash.casefold() != inspection.sha256.casefold()
            or locked_file.file_size != inspection.file_size
        ):
            raise shot_grid_error(409, 'SG_VERSION_SOURCE_FILE_CHANGED', '平台源文件在提交期间发生变化')
        allowed = await CommonService.check_private_file_download_permission_services(
            db,
            current_user,
            locked_file,
            locked_file.file_id,
        )
        if not allowed:
            raise shot_grid_error(403, 'SG_FILE_ACCESS_DENIED', '源文件授权在提交期间发生变化')

    @staticmethod
    def _require_formal_source_file(
        source_file: SysFileInfo | None,
        submission: ShotGridVersionSubmission | ShotGridVersionSubmissionFile,
    ) -> None:
        if (
            source_file is None
            or source_file.status != 'active'
            or source_file.del_flag != '0'
            or source_file.storage_type != 'local'
            or source_file.access_type != 'private'
            or source_file.file_hash.casefold() != submission.source_sha256.casefold()
            or source_file.file_size != submission.source_file_size
        ):
            raise shot_grid_error(409, 'SG_VERSION_SOURCE_FILE_CHANGED', '平台源文件摘要或大小已发生变化')

    @classmethod
    async def _require_task_context(cls, db: AsyncSession, task_id: int, actor_id: int) -> dict[str, Any]:
        context = await ShotGridVersionSubmissionDao.get_task_creation_context(db, task_id, actor_id)
        if context is None:
            raise shot_grid_error(404, 'SG_TASK_NOT_FOUND', '任务不存在或目录绑定不完整')
        return context

    @staticmethod
    def _task_access_view(context: dict[str, Any]) -> Any:
        return context

    @staticmethod
    async def _require_same_command(
        db: AsyncSession,
        submission: ShotGridVersionSubmission,
        command: ShotGridVersionSubmissionCreateModel,
    ) -> None:
        stored_responses = await ShotGridVersionSubmissionDao.get_submission_issue_responses(
            db,
            int(submission.submission_id),
        )
        stored_files = await ShotGridVersionSubmissionDao.get_submission_files(
            db,
            int(submission.submission_id),
        )
        stored_candidates = [
            {
                'client_file_key': item.client_file_key,
                'file_id': item.source_file_id,
                'sort_order': item.sort_order,
                'candidate_note': item.candidate_note,
                'generation_prompt': item.generation_prompt,
            }
            for item in stored_files
        ]
        requested_candidates = [
            {
                'client_file_key': item.client_file_key,
                'file_id': item.file_id,
                'sort_order': item.sort_order,
                'candidate_note': item.candidate_note,
                'generation_prompt': item.generation_prompt,
            }
            for item in command.candidates
        ]
        requested_responses = sorted(
            ({'issue_id': item.issue_id, 'response_text': item.response_text} for item in command.issue_responses),
            key=lambda item: item['issue_id'],
        )
        if (
            stored_candidates != requested_candidates
            or (getattr(submission, 'submission_mode', 'new_round') == 'append')
            != (command.target_version_no is not None)
            or (command.target_version_no is not None and submission.reserved_version_no != command.target_version_no)
            or submission.changelog != command.changelog
            or submission.ai_params != command.ai_params
            or submission.open_issue_snapshot_hash != command.open_issue_snapshot_hash
            or stored_responses != requested_responses
        ):
            raise shot_grid_error(409, 'SG_IDEMPOTENCY_CONFLICT', '同一幂等键已用于不同版本提交请求')

    @staticmethod
    def _issue_snapshot_hash(open_issues: list[dict[str, int]]) -> str:
        canonical = json.dumps(
            [
                {
                    'issueId': int(item['issue_id']),
                    'originVersionId': int(item['origin_version_id']),
                }
                for item in open_issues
            ],
            ensure_ascii=False,
            sort_keys=True,
            separators=(',', ':'),
        ).encode('utf-8')
        return hashlib.sha256(canonical).hexdigest()

    @classmethod
    def _validate_issue_responses(
        cls,
        *,
        task_status: str,
        open_issues: list[dict[str, int]],
        issue_responses: list[Any],
        target_version_no: int | None = None,
    ) -> str:
        expected_ids = {int(item['issue_id']) for item in open_issues}
        provided_ids = {int(item.issue_id) for item in issue_responses}
        if task_status == 'in_progress':
            if expected_ids or provided_ids:
                raise shot_grid_error(422, 'SG_ISSUE_RESPONSES_NOT_ALLOWED', '首次制作版本不能携带问题处理说明')
        elif task_status == 'pending_review' and target_version_no is not None:
            if provided_ids:
                raise shot_grid_error(422, 'SG_ISSUE_RESPONSES_NOT_ALLOWED', '追加候选沿用本轮已有问题处理说明')
        elif task_status in {'revision', 'pending_review'}:
            if task_status == 'revision' and not expected_ids:
                raise shot_grid_error(409, 'SG_REVISION_ISSUES_REQUIRED', '修订任务没有待处理问题，请刷新任务状态')
            if provided_ids != expected_ids:
                raise shot_grid_error(
                    422,
                    'SG_ISSUE_RESPONSES_INCOMPLETE',
                    '必须逐条填写当前全部未关闭问题的处理说明',
                    details={
                        'missingIssueIds': sorted(expected_ids - provided_ids),
                        'unexpectedIssueIds': sorted(provided_ids - expected_ids),
                    },
                )
        return cls._issue_snapshot_hash(open_issues)

    @staticmethod
    def _accepted(
        submission: ShotGridVersionSubmission,
        submission_files: list[ShotGridVersionSubmissionFile],
        task_status: str,
        *,
        replayed: bool,
    ) -> ShotGridVersionSubmissionAcceptedModel:
        return ShotGridVersionSubmissionAcceptedModel(
            submissionId=submission.submission_id,
            submissionStatus=submission.submission_status,
            reservedVersionNumber=f'V{submission.reserved_version_no:03d}',
            candidateCount=len(submission_files),
            candidates=[
                ShotGridVersionSubmissionService._candidate_status_model(
                    submission.reserved_version_no,
                    submission_file,
                )
                for submission_file in submission_files
            ],
            businessFileName=submission.business_file_name,
            statusUrl=f'/shot-grid/version-submissions/{submission.submission_id}',
            taskStatus=task_status,
            replayed=replayed,
        )

    @staticmethod
    def _status_model(
        row: dict[str, Any],
        submission_files: list[ShotGridVersionSubmissionFile],
    ) -> ShotGridVersionSubmissionStatusModel:
        return ShotGridVersionSubmissionStatusModel(
            submissionId=row['submission_id'],
            projectId=row['project_id'],
            taskId=row['task_id'],
            candidateCount=len(submission_files),
            candidates=[
                ShotGridVersionSubmissionService._candidate_status_model(
                    row['reserved_version_no'],
                    submission_file,
                )
                for submission_file in submission_files
            ],
            sourceFileId=row['source_file_id'],
            submissionStatus=row['submission_status'],
            reservedVersionNo=row['reserved_version_no'],
            reservedVersionNumber=f'V{row["reserved_version_no"]:03d}',
            businessFileName=row['business_file_name'],
            attemptCount=row['attempt_count'],
            lastErrorKey=row['last_error_key'],
            lastErrorMessage=row['last_error_message'],
            versionId=row['version_id'],
            reviewListId=row['review_list_id'],
            versionStatus=row['version_status'],
            taskStatus=row['task_status'],
            createTime=row['create_time'],
            updateTime=row['update_time'],
        )

    @staticmethod
    def _candidate_status_model(
        version_no: int,
        submission_file: ShotGridVersionSubmissionFile,
    ) -> ShotGridVersionSubmissionCandidateStatusModel:
        return ShotGridVersionSubmissionCandidateStatusModel(
            clientFileKey=submission_file.client_file_key,
            candidateNo=submission_file.candidate_no,
            candidateNumber=f'V{version_no:03d}_{submission_file.candidate_no:02d}',
            sourceFileId=submission_file.source_file_id,
            businessFileName=submission_file.business_file_name,
            candidateNote=submission_file.candidate_note,
            generationPrompt=submission_file.generation_prompt,
            sortOrder=submission_file.sort_order,
            publishStatus=submission_file.publish_status,
            lastErrorKey=submission_file.last_error_key,
            lastErrorMessage=submission_file.last_error_message,
        )

    @staticmethod
    def _normalize_idempotency_key(value: str | None) -> str:
        if not isinstance(value, str):
            raise shot_grid_error(422, 'SG_IDEMPOTENCY_KEY_INVALID', 'X-Idempotency-Key 格式不正确')
        normalized = value.strip()
        if not normalized or len(normalized) > MAX_IDEMPOTENCY_KEY_LENGTH or not normalized.isprintable():
            raise shot_grid_error(422, 'SG_IDEMPOTENCY_KEY_INVALID', 'X-Idempotency-Key 长度必须为1到100个字符')
        return normalized

    @staticmethod
    def _normalize_filename_segment(value: Any) -> str:
        if not isinstance(value, str):
            return ''
        normalized = unicodedata.normalize('NFC', value).strip()
        normalized = WINDOWS_FILENAME_FORBIDDEN.sub('_', normalized)
        normalized = re.sub(r'\s+', '_', normalized)
        normalized = re.sub(r'_+', '_', normalized).strip(' ._')
        if normalized.split('.', 1)[0].upper() in WINDOWS_RESERVED_NAMES:
            normalized = f'_{normalized}'
        return normalized

    @staticmethod
    def _review_list_name(task_name: str, version_no: int) -> str:
        suffix = f' V{version_no:03d} 自动审核单'
        return f'{task_name[: 240 - len(suffix)]}{suffix}'

    @staticmethod
    async def _get_submitter_name(db: AsyncSession, user_id: int) -> str:
        user_name = await db.scalar(select(SysUser.user_name).where(SysUser.user_id == user_id))
        return user_name or str(user_id)

    @classmethod
    async def _audit(
        cls,
        db: AsyncSession,
        *,
        method: str,
        business_type: int,
        request_method: str,
        actor_name: str,
        current_user: CurrentUserModel,
        oper_url: str,
        payload: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        dept = current_user.user.dept if current_user.user else None
        await ShotGridProjectAuditDao.add_success_log(
            db,
            title='Shot Grid 版本提交',
            business_type=business_type,
            method=f'{cls.__name__}.{method}()',
            request_method=request_method,
            oper_name=actor_name,
            dept_name=getattr(dept, 'dept_name', None),
            oper_url=oper_url,
            oper_param=payload,
            result=result,
        )

    @classmethod
    async def _audit_worker_commit(
        cls,
        db: AsyncSession,
        *,
        submission: ShotGridVersionSubmission,
        version_id: int,
        review_list_id: int,
        actor_name: str,
    ) -> None:
        await ShotGridProjectAuditDao.add_success_log(
            db,
            title='Shot Grid 版本提交',
            business_type=BusinessType.INSERT.value,
            method=f'{cls.__name__}.commit_published_submission()',
            request_method='WORKER',
            oper_name=actor_name,
            dept_name=None,
            oper_url=f'/internal/shot-grid/version-submissions/{submission.submission_id}/commit',
            oper_param={'submissionId': submission.submission_id},
            result={
                'versionId': version_id,
                'submissionMode': getattr(submission, 'submission_mode', None) or 'new_round',
                'reviewListId': review_list_id,
                'taskStatus': 'pending_review',
                'submissionStatus': 'committed',
            },
        )

    @classmethod
    async def _refresh_locked_access(
        cls,
        db: AsyncSession,
        current_user: CurrentUserModel,
        project_id: int,
    ) -> ShotGridProjectAccessModel:
        """在项目锁内重验管理员范围或活动成员角色，拒绝沿用预检快照。"""

        actor_id, _ = cls._actor(current_user)
        user = current_user.user
        has_all_scope = bool(
            user
            and (
                user.admin or '*:*:*' in current_user.permissions or 'shotgrid:project:all' in current_user.permissions
            )
        )
        member = await ShotGridVersionSubmissionDao.lock_actor_member(db, project_id, actor_id)
        if member is None and not has_all_scope:
            raise shot_grid_error(403, 'SG_PROJECT_ACCESS_DENIED', '当前用户已不是活动项目成员')
        return ShotGridProjectAccessModel(
            projectId=project_id,
            userId=actor_id,
            projectRole=member.project_role if member is not None else None,
            projectRoles=(member.project_roles or []) if member is not None else [],
            hasAllScope=has_all_scope,
        )

    @classmethod
    async def _recover_idempotency_replay(
        cls,
        db: AsyncSession,
        *,
        project_id: int,
        task_id: int,
        actor_id: int,
        idempotency_key: str,
        command: ShotGridVersionSubmissionCreateModel,
        current_user: CurrentUserModel,
    ) -> ShotGridVersionSubmissionAcceptedModel:
        """并发唯一冲突后重读首次请求；同命令回放，不同命令稳定返回409。"""

        try:
            project = await ShotGridVersionSubmissionDao.lock_project(db, project_id)
            access = await cls._refresh_locked_access(db, current_user, project_id)
            task = await ShotGridVersionSubmissionDao.lock_task(db, project_id, task_id)
            if project is None or task is None:
                raise shot_grid_error(404, 'SG_TASK_NOT_FOUND', '任务不存在或不可见')
            cls._require_submit_access(access, task, actor_id)
            existing = await ShotGridVersionSubmissionDao.get_idempotent_submission_for_update(
                db,
                task_id=task_id,
                submitted_by=actor_id,
                idempotency_key=idempotency_key,
            )
            if existing is None:
                raise shot_grid_error(409, 'SG_IDEMPOTENCY_CONFLICT', '版本提交并发写入发生冲突')
            await cls._require_same_command(db, existing, command)
            submission_files = await ShotGridVersionSubmissionDao.get_submission_files(
                db,
                existing.submission_id,
            )
            result = cls._accepted(existing, submission_files, task.task_status, replayed=True)
            await db.commit()
            return result
        except Exception:
            await db.rollback()
            raise

    @staticmethod
    def _actor(current_user: CurrentUserModel) -> tuple[int, str]:
        user = current_user.user
        if (
            user is None
            or user.user_id is None
            or not isinstance(user.user_name, str)
            or not user.user_name.strip()
            or not user.user_name.isprintable()
        ):
            raise shot_grid_error(401, 'SG_CURRENT_USER_INVALID', '无法识别当前登录用户')
        return user.user_id, user.user_name.strip()

    @staticmethod
    def _now() -> datetime:
        return datetime.now().replace(microsecond=0)

    @staticmethod
    def _map_integrity_error(constraint: str | None) -> ShotGridDomainException | None:
        if constraint in {
            'uk_sg_version_submission_active',
            'uk_sg_submission_task_version',
        }:
            return shot_grid_error(409, 'SG_VERSION_SUBMISSION_ACTIVE', '任务已有待处理版本提交')
        if constraint == 'uk_sg_version_submission_source_file':
            return shot_grid_error(409, 'SG_VERSION_FILE_ALREADY_BOUND', '文件已经绑定到其他版本提交')
        return None

    @staticmethod
    def _constraint_name(exc: IntegrityError) -> str | None:
        candidates = (exc.orig, getattr(exc.orig, '__cause__', None), getattr(exc.orig, '__context__', None))
        for candidate in candidates:
            if candidate is None:
                continue
            direct_name = getattr(candidate, 'constraint_name', None)
            if direct_name:
                return str(direct_name)
            diag = getattr(candidate, 'diag', None)
            if diag is not None and getattr(diag, 'constraint_name', None):
                return str(diag.constraint_name)
        message = str(exc)
        for known in (
            'uk_sg_submission_task_user_idempotency',
            'uk_sg_version_submission_source_file',
            'uk_sg_version_submission_active',
            'uk_sg_submission_task_version',
        ):
            if known in message:
                return known
        return None
