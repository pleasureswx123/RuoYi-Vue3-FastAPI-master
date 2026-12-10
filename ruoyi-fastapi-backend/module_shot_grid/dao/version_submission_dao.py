import uuid
from datetime import datetime, timedelta
from pathlib import PureWindowsPath
from typing import Any

from sqlalchemy import String, and_, case, cast, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from module_admin.entity.do.file_do import SysFileInfo, SysFileReference
from module_admin.entity.do.user_do import SysUser
from module_shot_grid.entity.do.asset_do import ShotGridAsset, ShotGridAssetItem
from module_shot_grid.entity.do.project_do import (
    ShotGridEpisode,
    ShotGridProject,
    ShotGridProjectMember,
    ShotGridScene,
    ShotGridShot,
)
from module_shot_grid.entity.do.review_do import (
    ShotGridNote,
    ShotGridReviewCycle,
    ShotGridReviewList,
    ShotGridVersionIssueResponse,
)
from module_shot_grid.entity.do.storage_do import (
    ShotGridProjectStorage,
    ShotGridStorageOperation,
    ShotGridStorageRoot,
)
from module_shot_grid.entity.do.task_do import ShotGridTask
from module_shot_grid.entity.do.version_do import (
    ShotGridVersion,
    ShotGridVersionCandidate,
    ShotGridVersionFile,
    ShotGridVersionSubmission,
    ShotGridVersionSubmissionFile,
)

UNRESOLVED_SUBMISSION_STATUSES = ('pending', 'publishing', 'published', 'committing', 'failed')


class ShotGridVersionSubmissionDao:
    """版本暂存、NAS 发布和正式提交的数据访问层；所有方法均不提交事务。"""

    @staticmethod
    async def get_latest_version(db: AsyncSession, task_id: int, *, for_update: bool = False) -> ShotGridVersion | None:
        statement = (
            select(ShotGridVersion)
            .where(ShotGridVersion.task_id == task_id)
            .order_by(ShotGridVersion.version_no.desc())
            .limit(1)
        )
        if for_update:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        return (await db.execute(statement)).scalars().first()

    @staticmethod
    async def get_version_source_path(db: AsyncSession, version_id: int) -> str | None:
        return await db.scalar(
            select(ShotGridVersionFile.nas_relative_path)
            .where(
                ShotGridVersionFile.version_id == version_id,
                ShotGridVersionFile.file_role == 'review_media',
            )
            .order_by(ShotGridVersionFile.file_id)
            .limit(1)
        )

    @staticmethod
    async def get_last_candidate_no(db: AsyncSession, version_id: int) -> int:
        return int(
            (
                await db.execute(
                    select(func.max(ShotGridVersionCandidate.candidate_no)).where(
                        ShotGridVersionCandidate.version_id == version_id
                    )
                )
            ).scalar()
            or 0
        )

    @staticmethod
    async def get_version_file_ids(db: AsyncSession, version_id: int) -> list[str]:
        return list(
            (
                await db.execute(
                    select(ShotGridVersionFile.file_id).where(ShotGridVersionFile.version_id == version_id)
                )
            ).scalars()
        )

    @classmethod
    async def get_task_project_id(cls, db: AsyncSession, task_id: int) -> int | None:
        return await db.scalar(
            select(ShotGridTask.project_id).where(
                ShotGridTask.task_id == task_id,
                ShotGridTask.del_flag == '0',
            )
        )

    @classmethod
    async def lock_project(cls, db: AsyncSession, project_id: int) -> ShotGridProject | None:
        return await db.scalar(
            select(ShotGridProject)
            .where(ShotGridProject.project_id == project_id, ShotGridProject.del_flag == '0')
            .with_for_update()
        )

    @classmethod
    async def lock_task(cls, db: AsyncSession, project_id: int, task_id: int) -> ShotGridTask | None:
        return await db.scalar(
            select(ShotGridTask)
            .where(
                ShotGridTask.project_id == project_id,
                ShotGridTask.task_id == task_id,
                ShotGridTask.del_flag == '0',
            )
            .with_for_update()
        )

    @classmethod
    async def lock_actor_member(
        cls,
        db: AsyncSession,
        project_id: int,
        user_id: int,
    ) -> ShotGridProjectMember | None:
        """在项目锁之后重验当前操作者的活动成员与角色快照。"""

        return await db.scalar(
            select(ShotGridProjectMember)
            .where(
                ShotGridProjectMember.project_id == project_id,
                ShotGridProjectMember.user_id == user_id,
                ShotGridProjectMember.member_status == 'active',
            )
            .with_for_update()
        )

    @classmethod
    async def get_task_creation_context(
        cls, db: AsyncSession, task_id: int, actor_id: int | None = None
    ) -> dict[str, Any] | None:
        """读取命名、目录、负责人和源文件授权所需的任务上下文。"""

        producer_id = ShotGridTask.assignee_user_id if actor_id is None else actor_id
        target_aggregate_type = case(
            (ShotGridTask.task_kind == 'shot_video', 'shot'),
            else_='asset',
        )
        target_aggregate_id = case(
            (ShotGridTask.task_kind == 'shot_video', ShotGridTask.shot_id),
            else_=ShotGridAsset.asset_id,
        )
        latest_directory_status = (
            select(ShotGridStorageOperation.operation_status)
            .where(
                ShotGridStorageOperation.project_id == ShotGridTask.project_id,
                ShotGridStorageOperation.aggregate_type == target_aggregate_type,
                ShotGridStorageOperation.aggregate_id == target_aggregate_id,
            )
            .order_by(ShotGridStorageOperation.operation_id.desc())
            .limit(1)
            .correlate(ShotGridTask, ShotGridAsset)
            .scalar_subquery()
        )
        statement = (
            select(
                ShotGridTask.task_id,
                ShotGridTask.project_id,
                ShotGridTask.task_kind,
                ShotGridTask.task_name,
                ShotGridTask.task_status,
                ShotGridTask.assignee_user_id,
                ShotGridTask.additional_assignee_ids,
                ShotGridTask.shot_id,
                ShotGridTask.asset_item_id,
                ShotGridProject.project_code,
                ShotGridProject.project_status,
                ShotGridProjectMember.project_role.label('assignee_project_role'),
                ShotGridProjectMember.project_roles.label('assignee_project_roles'),
                func.upper(SysUser.nick_name).label('producer_code'),
                ShotGridProjectMember.member_status,
                SysUser.status.label('assignee_user_status'),
                SysUser.del_flag.label('assignee_user_del_flag'),
                ShotGridEpisode.episode_no,
                ShotGridEpisode.storage_dir_name.label('episode_storage_dir_name'),
                ShotGridEpisode.lifecycle_status.label('episode_lifecycle_status'),
                ShotGridEpisode.del_flag.label('episode_del_flag'),
                ShotGridScene.scene_no,
                ShotGridScene.lifecycle_status.label('scene_lifecycle_status'),
                ShotGridScene.del_flag.label('scene_del_flag'),
                ShotGridShot.shot_no,
                ShotGridShot.storage_dir_name.label('shot_storage_dir_name'),
                ShotGridShot.lifecycle_status.label('shot_lifecycle_status'),
                ShotGridShot.del_flag.label('shot_del_flag'),
                ShotGridAsset.asset_id,
                ShotGridAsset.asset_type,
                ShotGridAsset.asset_name,
                ShotGridAsset.storage_dir_name.label('asset_storage_dir_name'),
                ShotGridAsset.lifecycle_status.label('asset_lifecycle_status'),
                ShotGridAsset.del_flag.label('asset_del_flag'),
                ShotGridAssetItem.production_item,
                ShotGridAssetItem.lifecycle_status.label('asset_item_lifecycle_status'),
                ShotGridAssetItem.del_flag.label('asset_item_del_flag'),
                ShotGridProjectStorage.storage_status,
                ShotGridProjectStorage.root_path_snapshot,
                ShotGridProjectStorage.project_relative_path,
                ShotGridProjectStorage.project_path_snapshot,
                ShotGridStorageRoot.protocol,
                ShotGridStorageRoot.unc_root_path.label('configured_root_path'),
                ShotGridStorageRoot.root_status,
                ShotGridStorageRoot.del_flag.label('root_del_flag'),
                latest_directory_status.label('directory_operation_status'),
            )
            .join(ShotGridProject, ShotGridProject.project_id == ShotGridTask.project_id)
            .join(
                ShotGridProjectMember,
                and_(
                    ShotGridProjectMember.project_id == ShotGridTask.project_id,
                    ShotGridProjectMember.user_id == producer_id,
                ),
            )
            .join(SysUser, SysUser.user_id == producer_id)
            .outerjoin(
                ShotGridShot,
                and_(
                    ShotGridShot.shot_id == ShotGridTask.shot_id,
                    ShotGridShot.project_id == ShotGridTask.project_id,
                ),
            )
            .outerjoin(
                ShotGridEpisode,
                and_(
                    ShotGridEpisode.episode_id == ShotGridShot.episode_id,
                    ShotGridEpisode.project_id == ShotGridTask.project_id,
                ),
            )
            .outerjoin(
                ShotGridScene,
                and_(
                    ShotGridScene.scene_id == ShotGridShot.scene_id,
                    ShotGridScene.project_id == ShotGridTask.project_id,
                ),
            )
            .outerjoin(
                ShotGridAssetItem,
                and_(
                    ShotGridAssetItem.asset_item_id == ShotGridTask.asset_item_id,
                    ShotGridAssetItem.project_id == ShotGridTask.project_id,
                ),
            )
            .outerjoin(
                ShotGridAsset,
                and_(
                    ShotGridAsset.asset_id == ShotGridAssetItem.asset_id,
                    ShotGridAsset.project_id == ShotGridTask.project_id,
                ),
            )
            .join(ShotGridProjectStorage, ShotGridProjectStorage.project_id == ShotGridTask.project_id)
            .join(ShotGridStorageRoot, ShotGridStorageRoot.storage_root_id == ShotGridProjectStorage.storage_root_id)
            .where(ShotGridTask.task_id == task_id, ShotGridTask.del_flag == '0')
        )
        row = (await db.execute(statement)).mappings().first()
        return dict(row) if row else None

    @classmethod
    async def get_idempotent_submission_for_update(
        cls,
        db: AsyncSession,
        *,
        task_id: int,
        submitted_by: int,
        idempotency_key: str,
    ) -> ShotGridVersionSubmission | None:
        return await db.scalar(
            select(ShotGridVersionSubmission)
            .where(
                ShotGridVersionSubmission.task_id == task_id,
                ShotGridVersionSubmission.submitted_by == submitted_by,
                ShotGridVersionSubmission.idempotency_key == idempotency_key,
            )
            .with_for_update()
        )

    @classmethod
    async def get_unresolved_submission_for_update(
        cls,
        db: AsyncSession,
        task_id: int,
    ) -> ShotGridVersionSubmission | None:
        return await db.scalar(
            select(ShotGridVersionSubmission)
            .where(
                ShotGridVersionSubmission.task_id == task_id,
                ShotGridVersionSubmission.submission_status.in_(UNRESOLVED_SUBMISSION_STATUSES),
            )
            .with_for_update()
        )

    @classmethod
    async def has_unresolved_submission(cls, db: AsyncSession, task_id: int) -> bool:
        """只读判断任务是否已有未解决提交，不为上传前预检持有行锁。"""

        return bool(
            await db.scalar(
                select(
                    exists(
                        select(1).where(
                            ShotGridVersionSubmission.task_id == task_id,
                            ShotGridVersionSubmission.submission_status.in_(UNRESOLVED_SUBMISSION_STATUSES),
                        )
                    )
                )
            )
        )

    @classmethod
    async def next_reserved_version_no(cls, db: AsyncSession, task_id: int) -> int:
        value = await db.scalar(
            select(func.coalesce(func.max(ShotGridVersionSubmission.reserved_version_no), 0)).where(
                ShotGridVersionSubmission.task_id == task_id
            )
        )
        return int(value or 0) + 1

    @classmethod
    async def source_file_is_bound(
        cls,
        db: AsyncSession,
        file_id: str,
        *,
        exclude_submission_id: int | None = None,
    ) -> bool:
        submission_conditions = [ShotGridVersionSubmissionFile.source_file_id == file_id]
        if exclude_submission_id is not None:
            submission_conditions.append(ShotGridVersionSubmissionFile.submission_id != exclude_submission_id)
        statement = select(
            or_(
                exists(select(1).where(*submission_conditions)),
                exists(
                    select(1).where(
                        ShotGridVersionFile.file_id == file_id,
                    )
                ),
            )
        )
        return bool(await db.scalar(statement))

    @classmethod
    async def add_submission(
        cls,
        db: AsyncSession,
        submission: ShotGridVersionSubmission,
    ) -> ShotGridVersionSubmission:
        db.add(submission)
        await db.flush()
        return submission

    @staticmethod
    async def add_submission_files(
        db: AsyncSession,
        submission_files: list[ShotGridVersionSubmissionFile],
    ) -> list[ShotGridVersionSubmissionFile]:
        db.add_all(submission_files)
        await db.flush()
        return submission_files

    @classmethod
    async def get_submission_files(
        cls,
        db: AsyncSession,
        submission_id: int,
        *,
        for_update: bool = False,
    ) -> list[ShotGridVersionSubmissionFile]:
        statement = (
            select(ShotGridVersionSubmissionFile)
            .where(ShotGridVersionSubmissionFile.submission_id == submission_id)
            .order_by(ShotGridVersionSubmissionFile.sort_order, ShotGridVersionSubmissionFile.candidate_no)
        )
        if for_update:
            statement = statement.with_for_update()
        return list((await db.scalars(statement)).all())

    @classmethod
    async def get_open_issue_identities(
        cls,
        db: AsyncSession,
        task_id: int,
        *,
        for_update: bool = False,
    ) -> list[dict[str, int]]:
        """按稳定顺序读取任务当前全部未关闭问题；正式提交时锁定问题行。"""

        statement = (
            select(
                ShotGridNote.note_id.label('issue_id'),
                ShotGridNote.version_id.label('origin_version_id'),
            )
            .join(ShotGridVersion, ShotGridVersion.version_id == ShotGridNote.version_id)
            .where(ShotGridVersion.task_id == task_id, ShotGridNote.note_status == 'open')
            .order_by(ShotGridVersion.version_no, ShotGridNote.create_time, ShotGridNote.note_id)
        )
        if for_update:
            statement = statement.with_for_update(of=ShotGridNote)
        rows = (await db.execute(statement)).mappings()
        return [{'issue_id': int(row['issue_id']), 'origin_version_id': int(row['origin_version_id'])} for row in rows]

    @staticmethod
    async def add_issue_responses(
        db: AsyncSession,
        responses: list[ShotGridVersionIssueResponse],
    ) -> None:
        if not responses:
            return
        db.add_all(responses)
        await db.flush()

    @classmethod
    async def get_submission_issue_responses(
        cls,
        db: AsyncSession,
        submission_id: int,
    ) -> list[dict[str, Any]]:
        rows = (
            await db.execute(
                select(
                    ShotGridVersionIssueResponse.note_id.label('issue_id'),
                    ShotGridVersionIssueResponse.response_text,
                )
                .where(ShotGridVersionIssueResponse.submission_id == submission_id)
                .order_by(ShotGridVersionIssueResponse.note_id)
            )
        ).mappings()
        return [dict(row) for row in rows]

    @classmethod
    async def get_submission_file_rows(
        cls,
        db: AsyncSession,
        submission_id: int,
    ) -> list[dict[str, Any]]:
        rows = (
            await db.execute(
                select(
                    ShotGridVersionSubmissionFile.client_file_key,
                    ShotGridVersionSubmissionFile.candidate_no,
                    ShotGridVersionSubmissionFile.source_file_id,
                    ShotGridVersionSubmissionFile.business_file_name,
                    ShotGridVersionSubmissionFile.candidate_note,
                    ShotGridVersionSubmissionFile.generation_prompt,
                    ShotGridVersionSubmissionFile.sort_order,
                    ShotGridVersionSubmissionFile.publish_status,
                    ShotGridVersionSubmissionFile.last_error_key,
                    ShotGridVersionSubmissionFile.last_error_message,
                )
                .where(ShotGridVersionSubmissionFile.submission_id == submission_id)
                .order_by(ShotGridVersionSubmissionFile.sort_order, ShotGridVersionSubmissionFile.candidate_no)
            )
        ).mappings()
        return [dict(row) for row in rows]

    @staticmethod
    def _submission_status_statement() -> Any:
        return (
            select(
                ShotGridVersionSubmission.submission_id,
                ShotGridVersionSubmission.project_id,
                ShotGridVersionSubmission.task_id,
                ShotGridVersionSubmission.source_file_id,
                ShotGridVersionSubmission.submission_status,
                ShotGridVersionSubmission.reserved_version_no,
                ShotGridVersionSubmission.business_file_name,
                ShotGridVersionSubmission.attempt_count,
                ShotGridVersionSubmission.last_error_key,
                ShotGridVersionSubmission.last_error_message,
                ShotGridVersionSubmission.submitted_by,
                ShotGridVersionSubmission.create_time,
                ShotGridVersionSubmission.update_time,
                ShotGridTask.assignee_user_id,
                ShotGridTask.additional_assignee_ids,
                ShotGridTask.task_status,
                ShotGridVersion.version_id,
                ShotGridVersion.version_status,
                ShotGridReviewList.review_list_id,
            )
            .join(ShotGridTask, ShotGridTask.task_id == ShotGridVersionSubmission.task_id)
            .outerjoin(
                ShotGridVersion,
                and_(
                    ShotGridVersion.task_id == ShotGridVersionSubmission.task_id,
                    ShotGridVersion.version_no == ShotGridVersionSubmission.reserved_version_no,
                    ShotGridVersionSubmission.submission_status == 'committed',
                ),
            )
            .outerjoin(
                ShotGridReviewList,
                and_(
                    ShotGridReviewList.auto_version_id == ShotGridVersion.version_id,
                    ShotGridReviewList.review_mode == 'auto_single',
                    ShotGridReviewList.del_flag == '0',
                ),
            )
        )

    @classmethod
    async def get_submission_status_row(cls, db: AsyncSession, submission_id: int) -> dict[str, Any] | None:
        row = (
            (
                await db.execute(
                    cls._submission_status_statement().where(ShotGridVersionSubmission.submission_id == submission_id)
                )
            )
            .mappings()
            .first()
        )
        return dict(row) if row else None

    @classmethod
    async def get_current_submission_status_row(cls, db: AsyncSession, task_id: int) -> dict[str, Any] | None:
        """读取任务唯一的未解决版本提交，用于刷新后恢复状态跟踪。"""

        row = (
            (
                await db.execute(
                    cls._submission_status_statement().where(
                        ShotGridVersionSubmission.task_id == task_id,
                        ShotGridVersionSubmission.submission_status.in_(UNRESOLVED_SUBMISSION_STATUSES),
                    )
                )
            )
            .mappings()
            .first()
        )
        return dict(row) if row else None

    @classmethod
    async def lock_submission(
        cls,
        db: AsyncSession,
        project_id: int,
        task_id: int,
        submission_id: int,
    ) -> ShotGridVersionSubmission | None:
        return await db.scalar(
            select(ShotGridVersionSubmission)
            .where(
                ShotGridVersionSubmission.project_id == project_id,
                ShotGridVersionSubmission.task_id == task_id,
                ShotGridVersionSubmission.submission_id == submission_id,
            )
            .with_for_update()
        )

    @classmethod
    async def claim_next(
        cls,
        db: AsyncSession,
        *,
        worker_id: str,
        now: datetime,
        lease_seconds: int,
    ) -> ShotGridVersionSubmission | None:
        """按 project → task → submission 锁序领取一条到期工作。"""

        due_condition = or_(
            and_(
                ShotGridVersionSubmission.submission_status == 'pending',
                ShotGridVersionSubmission.update_time <= now,
            ),
            and_(
                ShotGridVersionSubmission.submission_status == 'published',
                ShotGridVersionSubmission.update_time <= now,
            ),
        )
        candidates = list(
            (
                await db.execute(
                    select(
                        ShotGridVersionSubmission.submission_id,
                        ShotGridVersionSubmission.project_id,
                        ShotGridVersionSubmission.task_id,
                    )
                    .where(due_condition)
                    .order_by(
                        ShotGridVersionSubmission.update_time,
                        ShotGridVersionSubmission.submission_id,
                    )
                    .limit(20)
                )
            ).all()
        )
        for submission_id, project_id, task_id in candidates:
            project = await cls.lock_project(db, project_id)
            task = await cls.lock_task(db, project_id, task_id)
            if project is None or task is None:
                continue
            submission = await db.scalar(
                select(ShotGridVersionSubmission)
                .where(
                    ShotGridVersionSubmission.submission_id == submission_id,
                    due_condition,
                )
                .with_for_update(skip_locked=True)
            )
            if submission is None:
                continue
            previous_status = submission.submission_status
            if previous_status in {'pending', 'publishing'}:
                submission.submission_status = 'publishing'
                submission.attempt_count += 1
                submission_files = await cls.get_submission_files(
                    db,
                    submission.submission_id,
                    for_update=True,
                )
                for submission_file in submission_files:
                    if submission_file.publish_status == 'published':
                        continue
                    submission_file.publish_status = 'publishing'
                    submission_file.temporary_relative_path = cls._new_submission_file_temporary_path(
                        submission_file,
                        submission.attempt_count,
                    )
                    submission_file.published_time = None
                    submission_file.last_error_key = None
                    submission_file.last_error_message = None
                    submission_file.update_time = now
                if submission_files:
                    submission.temporary_relative_path = submission_files[0].temporary_relative_path
            else:
                submission.submission_status = 'committing'
                if previous_status == 'committing':
                    # 租约过期后的接管必须提升 attempt，旧 owner+attempt 永远不能回写。
                    submission.attempt_count += 1
                    submission.temporary_relative_path = cls._new_temporary_path(submission)
            submission.lease_owner = worker_id
            submission.lease_until = now + timedelta(seconds=lease_seconds)
            submission.last_error_key = None
            submission.last_error_message = None
            submission.update_time = now
            await db.flush()
            return submission
        return None

    @classmethod
    async def get_publish_contexts(cls, db: AsyncSession, submission_id: int) -> list[dict[str, Any]]:
        rows = (
            await db.execute(
                select(
                    ShotGridVersionSubmission.submission_id,
                    ShotGridVersionSubmission.project_id,
                    ShotGridVersionSubmission.task_id,
                    ShotGridVersionSubmission.attempt_count,
                    ShotGridVersionSubmission.lease_owner,
                    ShotGridVersionSubmission.submission_status,
                    ShotGridVersionSubmissionFile.submission_file_id,
                    ShotGridVersionSubmissionFile.candidate_no,
                    ShotGridVersionSubmissionFile.source_file_id,
                    ShotGridVersionSubmissionFile.source_sha256,
                    ShotGridVersionSubmissionFile.source_file_size,
                    ShotGridVersionSubmissionFile.business_file_name,
                    ShotGridVersionSubmissionFile.target_relative_path,
                    ShotGridVersionSubmissionFile.temporary_relative_path,
                    ShotGridVersionSubmissionFile.publish_status,
                    ShotGridVersionSubmissionFile.sort_order,
                    ShotGridTask.task_kind,
                    SysFileInfo.storage_key.label('source_storage_key'),
                    SysFileInfo.storage_type.label('source_storage_type'),
                    SysFileInfo.access_type.label('source_access_type'),
                    SysFileInfo.status.label('source_status'),
                    SysFileInfo.del_flag.label('source_del_flag'),
                    SysFileInfo.file_hash.label('current_source_sha256'),
                    SysFileInfo.file_size.label('current_source_file_size'),
                    ShotGridProjectStorage.storage_status,
                    ShotGridProjectStorage.root_path_snapshot,
                    ShotGridProjectStorage.project_relative_path,
                    ShotGridProjectStorage.project_path_snapshot,
                    ShotGridStorageRoot.protocol,
                    ShotGridStorageRoot.unc_root_path.label('configured_root_path'),
                    ShotGridStorageRoot.del_flag.label('root_del_flag'),
                )
                .join(ShotGridTask, ShotGridTask.task_id == ShotGridVersionSubmission.task_id)
                .join(
                    ShotGridVersionSubmissionFile,
                    ShotGridVersionSubmissionFile.submission_id == ShotGridVersionSubmission.submission_id,
                )
                .join(SysFileInfo, SysFileInfo.file_id == ShotGridVersionSubmissionFile.source_file_id)
                .join(
                    ShotGridProjectStorage,
                    ShotGridProjectStorage.project_id == ShotGridVersionSubmission.project_id,
                )
                .join(
                    ShotGridStorageRoot,
                    ShotGridStorageRoot.storage_root_id == ShotGridProjectStorage.storage_root_id,
                )
                .where(ShotGridVersionSubmission.submission_id == submission_id)
                .order_by(ShotGridVersionSubmissionFile.sort_order, ShotGridVersionSubmissionFile.candidate_no)
            )
        ).mappings()
        return [dict(row) for row in rows]

    @classmethod
    async def renew_lease(
        cls,
        db: AsyncSession,
        *,
        submission_id: int,
        worker_id: str,
        attempt_count: int,
        status: str,
        lease_until: datetime,
        now: datetime,
    ) -> bool:
        result = await db.execute(
            update(ShotGridVersionSubmission)
            .where(
                ShotGridVersionSubmission.submission_id == submission_id,
                ShotGridVersionSubmission.submission_status == status,
                ShotGridVersionSubmission.lease_owner == worker_id,
                ShotGridVersionSubmission.attempt_count == attempt_count,
            )
            .values(lease_until=lease_until, update_time=now)
        )
        return bool(result.rowcount)

    @classmethod
    async def mark_published(
        cls,
        db: AsyncSession,
        *,
        submission_id: int,
        worker_id: str,
        attempt_count: int,
        now: datetime,
    ) -> bool:
        result = await db.execute(
            update(ShotGridVersionSubmission)
            .where(
                ShotGridVersionSubmission.submission_id == submission_id,
                ShotGridVersionSubmission.submission_status == 'publishing',
                ShotGridVersionSubmission.lease_owner == worker_id,
                ShotGridVersionSubmission.attempt_count == attempt_count,
                ~exists(
                    select(1).where(
                        ShotGridVersionSubmissionFile.submission_id == submission_id,
                        ShotGridVersionSubmissionFile.publish_status != 'published',
                    )
                ),
            )
            .values(
                submission_status='published',
                lease_owner=None,
                lease_until=None,
                last_error_key=None,
                last_error_message=None,
                update_time=now,
            )
        )
        return bool(result.rowcount)

    @classmethod
    async def mark_submission_file_published(
        cls,
        db: AsyncSession,
        *,
        submission_id: int,
        submission_file_id: int,
        worker_id: str,
        attempt_count: int,
        now: datetime,
    ) -> bool:
        fenced_parent = exists(
            select(1).where(
                ShotGridVersionSubmission.submission_id == submission_id,
                ShotGridVersionSubmission.submission_status == 'publishing',
                ShotGridVersionSubmission.lease_owner == worker_id,
                ShotGridVersionSubmission.attempt_count == attempt_count,
            )
        )
        result = await db.execute(
            update(ShotGridVersionSubmissionFile)
            .where(
                ShotGridVersionSubmissionFile.submission_file_id == submission_file_id,
                ShotGridVersionSubmissionFile.submission_id == submission_id,
                ShotGridVersionSubmissionFile.publish_status == 'publishing',
                fenced_parent,
            )
            .values(
                publish_status='published',
                published_time=now,
                last_error_key=None,
                last_error_message=None,
                update_time=now,
            )
        )
        return bool(result.rowcount)

    @classmethod
    async def mark_submission_file_failed(
        cls,
        db: AsyncSession,
        *,
        submission_id: int,
        submission_file_id: int,
        worker_id: str,
        attempt_count: int,
        error_key: str,
        error_message: str,
        now: datetime,
    ) -> bool:
        fenced_parent = exists(
            select(1).where(
                ShotGridVersionSubmission.submission_id == submission_id,
                ShotGridVersionSubmission.submission_status == 'publishing',
                ShotGridVersionSubmission.lease_owner == worker_id,
                ShotGridVersionSubmission.attempt_count == attempt_count,
            )
        )
        result = await db.execute(
            update(ShotGridVersionSubmissionFile)
            .where(
                ShotGridVersionSubmissionFile.submission_file_id == submission_file_id,
                ShotGridVersionSubmissionFile.submission_id == submission_id,
                ShotGridVersionSubmissionFile.publish_status == 'publishing',
                fenced_parent,
            )
            .values(
                publish_status='failed',
                published_time=None,
                last_error_key=error_key[:100],
                last_error_message=error_message[:500],
                update_time=now,
            )
        )
        return bool(result.rowcount)

    @classmethod
    async def mark_retry_pending(
        cls,
        db: AsyncSession,
        *,
        submission_id: int,
        worker_id: str,
        attempt_count: int,
        next_retry_time: datetime,
    ) -> bool:
        result = await db.execute(
            update(ShotGridVersionSubmission)
            .where(
                ShotGridVersionSubmission.submission_id == submission_id,
                ShotGridVersionSubmission.submission_status == 'publishing',
                ShotGridVersionSubmission.lease_owner == worker_id,
                ShotGridVersionSubmission.attempt_count == attempt_count,
            )
            .values(
                submission_status='pending',
                lease_owner=None,
                lease_until=None,
                last_error_key=None,
                last_error_message=None,
                update_time=next_retry_time,
            )
        )
        return bool(result.rowcount)

    @classmethod
    async def reset_failed_submission_files(cls, db: AsyncSession, submission_id: int, now: datetime) -> None:
        await db.execute(
            update(ShotGridVersionSubmissionFile)
            .where(
                ShotGridVersionSubmissionFile.submission_id == submission_id,
                ShotGridVersionSubmissionFile.publish_status == 'failed',
            )
            .values(
                publish_status='pending',
                published_time=None,
                last_error_key=None,
                last_error_message=None,
                update_time=now,
            )
        )

    @classmethod
    async def mark_failed(
        cls,
        db: AsyncSession,
        *,
        submission_id: int,
        worker_id: str,
        attempt_count: int,
        from_status: str,
        error_key: str,
        error_message: str,
        now: datetime,
    ) -> bool:
        result = await db.execute(
            update(ShotGridVersionSubmission)
            .where(
                ShotGridVersionSubmission.submission_id == submission_id,
                ShotGridVersionSubmission.submission_status == from_status,
                ShotGridVersionSubmission.lease_owner == worker_id,
                ShotGridVersionSubmission.attempt_count == attempt_count,
            )
            .values(
                submission_status='failed',
                lease_owner=None,
                lease_until=None,
                last_error_key=error_key[:100],
                last_error_message=error_message[:500],
                update_time=now,
            )
        )
        return bool(result.rowcount)

    @classmethod
    async def reset_committing_to_published(
        cls,
        db: AsyncSession,
        *,
        submission_id: int,
        worker_id: str,
        attempt_count: int,
        next_attempt_count: int,
        temporary_relative_path: str,
        next_retry_time: datetime,
    ) -> bool:
        result = await db.execute(
            update(ShotGridVersionSubmission)
            .where(
                ShotGridVersionSubmission.submission_id == submission_id,
                ShotGridVersionSubmission.submission_status == 'committing',
                ShotGridVersionSubmission.lease_owner == worker_id,
                ShotGridVersionSubmission.attempt_count == attempt_count,
            )
            .values(
                submission_status='published',
                attempt_count=next_attempt_count,
                temporary_relative_path=temporary_relative_path,
                lease_owner=None,
                lease_until=None,
                last_error_key=None,
                last_error_message=None,
                update_time=next_retry_time,
            )
        )
        return bool(result.rowcount)

    @classmethod
    async def get_version_file_access(
        cls,
        db: AsyncSession,
        *,
        version_id: int,
        file_id: str,
    ) -> dict[str, Any] | None:
        row = (
            (
                await db.execute(
                    select(
                        ShotGridVersion.project_id,
                        ShotGridVersion.version_id,
                        ShotGridVersionFile.file_id,
                        ShotGridVersionFile.business_file_name,
                    )
                    .join(ShotGridVersionFile, ShotGridVersionFile.version_id == ShotGridVersion.version_id)
                    .join(
                        SysFileReference,
                        and_(
                            SysFileReference.file_id == ShotGridVersionFile.file_id,
                            SysFileReference.business_type == 'shotgrid_version',
                            SysFileReference.business_id == cast(ShotGridVersion.version_id, String),
                        ),
                    )
                    .where(
                        ShotGridVersion.version_id == version_id,
                        ShotGridVersionFile.file_id == file_id,
                    )
                )
            )
            .mappings()
            .first()
        )
        return dict(row) if row else None

    @staticmethod
    async def add_version(db: AsyncSession, version: ShotGridVersion) -> ShotGridVersion:
        db.add(version)
        await db.flush()
        db.add(ShotGridReviewCycle(version_id=version.version_id, cycle_no=1, opened_time=version.submitted_time))
        await db.flush()
        return version

    @staticmethod
    async def add_version_candidates(
        db: AsyncSession,
        candidates: list[ShotGridVersionCandidate],
    ) -> list[ShotGridVersionCandidate]:
        db.add_all(candidates)
        await db.flush()
        return candidates

    @staticmethod
    async def add_version_file(db: AsyncSession, version_file: ShotGridVersionFile) -> None:
        db.add(version_file)
        await db.flush()

    @staticmethod
    def _new_temporary_path(submission: ShotGridVersionSubmission) -> str:
        target = PureWindowsPath(submission.target_relative_path)
        temp_name = f'.sgtmp-{submission.submission_id}-a{submission.attempt_count}-{uuid.uuid4().hex}.part'
        return str(target.parent / temp_name)

    @staticmethod
    def _new_submission_file_temporary_path(
        submission_file: ShotGridVersionSubmissionFile,
        attempt_count: int,
    ) -> str:
        target = PureWindowsPath(submission_file.target_relative_path)
        temp_name = (
            f'.sgtmp-{submission_file.submission_id}-{submission_file.candidate_no:02d}-'
            f'a{attempt_count}-{uuid.uuid4().hex}.part'
        )
        return str(target.parent / temp_name)
