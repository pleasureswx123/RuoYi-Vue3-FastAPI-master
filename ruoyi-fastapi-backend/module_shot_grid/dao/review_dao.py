from datetime import datetime, time
from typing import Any

from sqlalchemy import Select, String, and_, asc, case, delete, desc, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from module_admin.entity.do.file_do import SysFileInfo, SysFileReference
from module_admin.entity.do.user_do import SysUser
from module_shot_grid.dao.schedule_phase import production_period_conditions
from module_shot_grid.entity.do.asset_do import ShotGridAsset, ShotGridAssetItem
from module_shot_grid.entity.do.project_do import (
    ShotGridEpisode,
    ShotGridProject,
    ShotGridProjectMember,
    ShotGridScene,
    ShotGridShot,
)
from module_shot_grid.entity.do.review_do import (
    ShotGridIssueComment,
    ShotGridIssueVerification,
    ShotGridNote,
    ShotGridReviewAction,
    ShotGridReviewIssueDraft,
    ShotGridReviewList,
    ShotGridReviewListVersion,
    ShotGridVersionCandidateSelection,
    ShotGridVersionIssueResponse,
)
from module_shot_grid.entity.do.storage_do import ShotGridProjectStorage
from module_shot_grid.entity.do.task_do import ShotGridTask, assigned_to
from module_shot_grid.entity.do.version_do import (
    ShotGridMediaDerivation,
    ShotGridVersion,
    ShotGridVersionCandidate,
    ShotGridVersionFile,
    ShotGridVersionSubmission,
)
from module_shot_grid.entity.vo.review_vo import (
    ShotGridMineReviewQueryModel,
    ShotGridMineVersionQueryModel,
    ShotGridReviewActionQueryModel,
    ShotGridReviewListQueryModel,
    ShotGridVersionListQueryModel,
)


class ShotGridReviewDao:
    """版本读取、意见和自动审核单数据访问。"""

    @staticmethod
    def _review_media_projection() -> tuple[Any, Any]:
        thumbnail_file_id = (
            select(ShotGridVersionFile.file_id)
            .where(
                ShotGridVersionFile.version_id == ShotGridVersion.version_id,
                ShotGridVersionFile.candidate_id == ShotGridVersion.selected_candidate_id,
                ShotGridVersionFile.file_role == 'thumbnail',
            )
            .order_by(ShotGridVersionFile.sort_order, ShotGridVersionFile.file_id)
            .limit(1)
            .correlate(ShotGridVersion)
            .scalar_subquery()
        )
        derivation_status = (
            select(ShotGridMediaDerivation.derivation_status)
            .where(
                ShotGridMediaDerivation.version_id == ShotGridVersion.version_id,
                ShotGridMediaDerivation.candidate_id == ShotGridVersion.selected_candidate_id,
            )
            .correlate(ShotGridVersion)
            .scalar_subquery()
        )
        return thumbnail_file_id, derivation_status

    @staticmethod
    def _candidate_count_projection() -> Any:
        return (
            select(func.count(ShotGridVersionCandidate.candidate_id))
            .where(ShotGridVersionCandidate.version_id == ShotGridVersion.version_id)
            .correlate(ShotGridVersion)
            .scalar_subquery()
        )

    @classmethod
    async def get_task_context(cls, db: AsyncSession, task_id: int) -> dict[str, Any] | None:
        row = (
            (
                await db.execute(
                    select(
                        ShotGridTask.task_id,
                        ShotGridTask.project_id,
                        ShotGridTask.task_kind,
                        ShotGridTask.task_status,
                        ShotGridTask.lock_version.label('task_lock_version'),
                        ShotGridTask.assignee_user_id,
                        ShotGridTask.additional_assignee_ids,
                        ShotGridTask.shot_id,
                        ShotGridTask.asset_item_id,
                        ShotGridTask.lock_version,
                    ).where(ShotGridTask.task_id == task_id, ShotGridTask.del_flag == '0')
                )
            )
            .mappings()
            .one_or_none()
        )
        return dict(row) if row is not None else None

    @staticmethod
    def _mine_review_scope(statement: Select, user_id: int, has_all_scope: bool) -> Select:
        """队列和项目选项共用审核范围，避免筛选入口扩大可见范围。"""
        statement = statement.where(
            ShotGridReviewList.del_flag == '0',
            ShotGridReviewList.review_status == 'active',
            ShotGridProject.del_flag == '0',
            ShotGridProject.project_status != 'archived',
        )
        if not has_all_scope:
            statement = statement.join(
                ShotGridProjectMember,
                (ShotGridProjectMember.project_id == ShotGridReviewList.project_id)
                & (ShotGridProjectMember.user_id == user_id)
                & (ShotGridProjectMember.has_role('director'))
                & (ShotGridProjectMember.member_status == 'active'),
            )
        return statement

    @classmethod
    async def get_mine_review_projects(
        cls, db: AsyncSession, user_id: int, has_all_scope: bool
    ) -> list[dict[str, Any]]:
        statement = select(ShotGridProject.project_id, ShotGridProject.project_name, ShotGridProject.project_code).join(
            ShotGridReviewList, ShotGridReviewList.project_id == ShotGridProject.project_id
        )
        statement = cls._mine_review_scope(statement, user_id, has_all_scope)
        rows = (
            await db.execute(statement.distinct().order_by(ShotGridProject.project_name, ShotGridProject.project_id))
        ).mappings()
        return [dict(row) for row in rows]

    @classmethod
    async def get_mine_review_producers(
        cls, db: AsyncSession, user_id: int, has_all_scope: bool, project_id: int | None
    ) -> list[dict[str, Any]]:
        projects = select(ShotGridProject.project_id).join(
            ShotGridReviewList, ShotGridReviewList.project_id == ShotGridProject.project_id
        )
        projects = cls._mine_review_scope(projects, user_id, has_all_scope)
        if project_id is not None:
            projects = projects.where(ShotGridProject.project_id == project_id)
        statement = (
            select(SysUser.user_id, SysUser.user_name, SysUser.nick_name)
            .join(ShotGridProjectMember, ShotGridProjectMember.user_id == SysUser.user_id)
            .where(
                ShotGridProjectMember.project_id.in_(projects.correlate(None)),
                ShotGridProjectMember.has_role('creator'),
                ShotGridProjectMember.member_status == 'active',
                SysUser.del_flag == '0',
            )
            .distinct()
            .order_by(SysUser.user_name, SysUser.user_id)
        )
        return [dict(row) for row in (await db.execute(statement)).mappings()]

    @staticmethod
    def _filter_mine_review_content(statement: Select, query: ShotGridMineReviewQueryModel) -> Select:
        """单版或批量单内的同一个版本满足组合条件，避免关联查询放大分页记录。"""
        version = aliased(ShotGridVersion)
        task = aliased(ShotGridTask)
        shot = aliased(ShotGridShot)
        user = aliased(SysUser)
        relation = aliased(ShotGridReviewListVersion)
        content = (
            select(version.version_id)
            .join(task, task.task_id == version.task_id)
            .outerjoin(shot, shot.shot_id == task.shot_id)
            .outerjoin(user, user.user_id == version.submitted_by)
            .where(
                task.del_flag == '0',
                version.project_id == ShotGridReviewList.project_id,
                or_(
                    version.version_id == ShotGridReviewList.auto_version_id,
                    exists(
                        select(relation.version_id).where(
                            relation.review_list_id == ShotGridReviewList.review_list_id,
                            relation.version_id == version.version_id,
                        )
                    ).correlate(ShotGridReviewList, version),
                ),
            )
        )
        if query.keyword and query.keyword.strip():
            keyword = f'%{query.keyword.strip()}%'
            content = content.where(
                or_(
                    ShotGridReviewList.review_list_name.ilike(keyword),
                    task.task_name.ilike(keyword),
                    shot.shot_no.cast(String).ilike(keyword),
                )
            )
        if query.task_kind:
            content = content.where(task.task_kind == query.task_kind)
        content = content.where(*production_period_conditions(task, query))
        if query.assignee_user_id is not None:
            content = content.where(assigned_to(task, query.assignee_user_id))
        if query.submitted_by is not None:
            content = content.where(version.submitted_by == query.submitted_by)
        if query.submitter_keyword and query.submitter_keyword.strip():
            keyword = f'%{query.submitter_keyword.strip()}%'
            content = content.where(or_(user.user_name.ilike(keyword), user.nick_name.ilike(keyword)))
        if query.submitted_from:
            content = content.where(version.submitted_time >= datetime.combine(query.submitted_from, time.min))
        if query.submitted_to:
            content = content.where(version.submitted_time <= datetime.combine(query.submitted_to, time.max))
        if any(
            (
                query.keyword,
                query.task_kind,
                query.submitted_by,
                query.submitter_keyword,
                query.production_from,
                query.production_to,
                query.assignee_user_id,
                query.submitted_from,
                query.submitted_to,
            )
        ):
            statement = statement.where(content.exists().correlate(ShotGridReviewList))
        return statement

    @classmethod
    async def get_mine_review_lists(
        cls, db: AsyncSession, user_id: int, query: ShotGridMineReviewQueryModel, has_all_scope: bool
    ) -> tuple[list[dict[str, Any]], int]:
        thumbnail_file_id, derivation_status = cls._review_media_projection()
        relation_count = (
            select(func.count(ShotGridReviewListVersion.version_id))
            .where(ShotGridReviewListVersion.review_list_id == ShotGridReviewList.review_list_id)
            .correlate(ShotGridReviewList)
            .scalar_subquery()
        )
        statement = (
            select(
                ShotGridReviewList.review_list_id,
                ShotGridReviewList.project_id,
                ShotGridProject.project_code,
                ShotGridProject.project_name,
                ShotGridReviewList.review_list_name,
                ShotGridReviewList.description,
                ShotGridReviewList.review_date,
                ShotGridReviewList.review_mode,
                ShotGridReviewList.review_status,
                ShotGridReviewList.auto_version_id,
                ShotGridVersion.task_id,
                ShotGridTask.task_name,
                ShotGridTask.task_kind,
                ShotGridVersion.submitted_time,
                SysUser.user_name.label('submitted_by_name'),
                ShotGridVersion.version_no,
                ShotGridVersion.version_status,
                ShotGridVersion.review_cycle,
                relation_count.label('version_count'),
                ShotGridReviewList.lock_version,
                thumbnail_file_id.label('thumbnail_file_id'),
                derivation_status.label('media_derivation_status'),
                ShotGridReviewList.create_time,
            )
            .join(ShotGridProject, ShotGridProject.project_id == ShotGridReviewList.project_id)
            .outerjoin(ShotGridVersion, ShotGridVersion.version_id == ShotGridReviewList.auto_version_id)
            .outerjoin(ShotGridTask, ShotGridTask.task_id == ShotGridVersion.task_id)
            .outerjoin(ShotGridShot, ShotGridShot.shot_id == ShotGridTask.shot_id)
            .outerjoin(ShotGridEpisode, ShotGridEpisode.episode_id == ShotGridShot.episode_id)
            .outerjoin(ShotGridScene, ShotGridScene.scene_id == ShotGridShot.scene_id)
            .outerjoin(SysUser, SysUser.user_id == ShotGridVersion.submitted_by)
        )
        statement = cls._mine_review_scope(statement, user_id, has_all_scope)
        if query.project_id is not None:
            statement = statement.where(ShotGridReviewList.project_id == query.project_id)
        if query.project_keyword and query.project_keyword.strip():
            project_keyword = f'%{query.project_keyword.strip()}%'
            statement = statement.where(
                or_(
                    ShotGridProject.project_name.ilike(project_keyword),
                    ShotGridProject.project_code.ilike(project_keyword),
                )
            )
        if query.review_mode:
            statement = statement.where(ShotGridReviewList.review_mode == query.review_mode)
        statement = cls._filter_mine_review_content(statement, query)
        order = asc if query.is_asc == 'ascending' else desc
        if query.order_by_column == 'shotNo':
            statement = statement.order_by(
                ShotGridProject.project_id.asc(),
                case(
                    (ShotGridTask.task_kind == 'shot_video', 0), (ShotGridTask.task_kind == 'asset_image', 1), else_=2
                ),
                *[
                    order(column).nulls_last()
                    for column in (ShotGridEpisode.episode_no, ShotGridScene.scene_no, ShotGridShot.shot_no)
                ],
                ShotGridTask.task_id.asc().nulls_last(),
                ShotGridVersion.version_no.desc().nulls_last(),
                ShotGridReviewList.review_list_id.asc(),
            )
        else:
            time_column = (
                func.coalesce(ShotGridVersion.submitted_time, ShotGridReviewList.create_time)
                if query.order_by_column == 'submittedTime'
                else ShotGridReviewList.create_time
            )
            statement = statement.order_by(order(time_column), order(ShotGridReviewList.review_list_id))
        total = int(
            (await db.execute(select(func.count()).select_from(statement.order_by(None).subquery()))).scalar_one()
        )
        rows = (
            await db.execute(statement.offset((query.page_num - 1) * query.page_size).limit(query.page_size))
        ).mappings()
        return [dict(row) for row in rows], total

    @classmethod
    async def get_mine_submission_projects(cls, db: AsyncSession, user_id: int) -> list[dict[str, Any]]:
        statement = (
            select(
                ShotGridProject.project_id,
                ShotGridProject.project_name,
                ShotGridProject.project_code,
                ShotGridProject.project_status,
            )
            .join(ShotGridVersion, ShotGridVersion.project_id == ShotGridProject.project_id)
            .join(ShotGridTask, ShotGridTask.task_id == ShotGridVersion.task_id)
            .join(
                ShotGridProjectMember,
                (ShotGridProjectMember.project_id == ShotGridProject.project_id)
                & (ShotGridProjectMember.user_id == user_id)
                & (ShotGridProjectMember.member_status == 'active'),
            )
            .where(
                ShotGridVersion.submitted_by == user_id,
                ShotGridProject.del_flag == '0',
                ShotGridTask.del_flag == '0',
            )
            .distinct()
            .order_by(ShotGridProject.project_name, ShotGridProject.project_id)
        )
        return [dict(row) for row in (await db.execute(statement)).mappings()]

    @classmethod
    async def get_recent_mine_versions(
        cls, db: AsyncSession, user_id: int, query: ShotGridMineVersionQueryModel
    ) -> tuple[list[dict[str, Any]], int]:
        candidate_count = cls._candidate_count_projection()
        statement = (
            select(
                ShotGridVersion.version_id,
                ShotGridVersion.project_id,
                ShotGridVersion.task_id,
                ShotGridTask.task_name,
                ShotGridProject.project_name,
                ShotGridProject.project_code,
                ShotGridReviewList.review_list_id.label('auto_review_list_id'),
                ShotGridVersion.version_no,
                ShotGridVersion.version_status,
                ShotGridVersion.review_cycle,
                ShotGridVersion.changelog,
                ShotGridVersion.submitted_by,
                SysUser.user_name.label('submitter_name'),
                ShotGridVersion.submitted_time,
                ShotGridVersion.generated_at_ms,
                candidate_count.label('candidate_count'),
                ShotGridVersion.selected_candidate_id,
                ShotGridVersion.lock_version,
            )
            .join(ShotGridTask, ShotGridTask.task_id == ShotGridVersion.task_id)
            .outerjoin(
                ShotGridReviewList,
                (ShotGridReviewList.auto_version_id == ShotGridVersion.version_id)
                & (ShotGridReviewList.del_flag == '0'),
            )
            .join(ShotGridProject, ShotGridProject.project_id == ShotGridVersion.project_id)
            .join(
                ShotGridProjectMember,
                (ShotGridProjectMember.project_id == ShotGridVersion.project_id)
                & (ShotGridProjectMember.user_id == user_id)
                & (ShotGridProjectMember.member_status == 'active'),
            )
            .outerjoin(SysUser, SysUser.user_id == ShotGridVersion.submitted_by)
            .where(
                ShotGridVersion.submitted_by == user_id,
                ShotGridProject.del_flag == '0',
                ShotGridTask.del_flag == '0',
            )
        )
        statement = statement.where(*production_period_conditions(ShotGridTask, query))
        if query.assignee_user_id is not None:
            statement = statement.where(assigned_to(ShotGridTask, query.assignee_user_id))
        if query.project_id is not None:
            statement = statement.where(ShotGridVersion.project_id == query.project_id)
        if query.project_keyword and query.project_keyword.strip():
            keyword = f'%{query.project_keyword.strip()}%'
            statement = statement.where(
                ShotGridProject.project_name.ilike(keyword) | ShotGridProject.project_code.ilike(keyword)
            )
        if query.task_keyword and query.task_keyword.strip():
            statement = statement.where(ShotGridTask.task_name.ilike(f'%{query.task_keyword.strip()}%'))
        if query.submitted_from:
            statement = statement.where(
                ShotGridVersion.submitted_time >= datetime.combine(query.submitted_from, time.min)
            )
        if query.submitted_to:
            statement = statement.where(
                ShotGridVersion.submitted_time <= datetime.combine(query.submitted_to, time.max)
            )
        if query.version_status:
            statement = statement.where(ShotGridVersion.version_status == query.version_status)
        statement = statement.order_by(ShotGridVersion.submitted_time.desc(), ShotGridVersion.version_id.desc())
        shot_columns = [
            ShotGridTask.project_id,
            ShotGridEpisode.episode_no,
            ShotGridScene.scene_no,
            ShotGridShot.shot_no,
        ]
        if query.order_by_column == 'shotNo':
            statement = (
                statement.outerjoin(ShotGridShot, ShotGridShot.shot_id == ShotGridTask.shot_id)
                .outerjoin(ShotGridEpisode, ShotGridEpisode.episode_id == ShotGridShot.episode_id)
                .outerjoin(ShotGridScene, ShotGridScene.scene_id == ShotGridShot.scene_id)
            )
            direction = asc if query.is_asc == 'ascending' else desc
            statement = statement.order_by(None).order_by(
                ShotGridTask.project_id.asc(),
                *[direction(column).nulls_last() for column in shot_columns[1:]],
                ShotGridTask.task_id.asc(),
                ShotGridVersion.version_no.desc(),
                ShotGridVersion.version_id.desc(),
            )
        if query.group_by_task:
            matched = (
                statement.with_only_columns(
                    ShotGridVersion.task_id,
                    ShotGridVersion.submitted_time,
                    *[column.label(f'shot_order_{i}') for i, column in enumerate(shot_columns)]
                    if query.order_by_column == 'shotNo'
                    else [],
                    maintain_column_froms=True,
                )
                .order_by(None)
                .subquery()
            )
            groups = select(matched.c.task_id).group_by(matched.c.task_id)
            total = int((await db.execute(select(func.count()).select_from(groups.subquery()))).scalar_one())
            group_orders = [func.max(matched.c.submitted_time).desc(), matched.c.task_id.desc()]
            if query.order_by_column == 'shotNo':
                group_orders = [
                    func.min(matched.c.shot_order_0).asc(),
                    *[direction(func.min(matched.c[f'shot_order_{i}'])).nulls_last() for i in range(1, 4)],
                    matched.c.task_id.asc(),
                ]
            page_groups = (
                groups.order_by(*group_orders).offset((query.page_num - 1) * query.page_size).limit(query.page_size)
            )
            rows = (await db.execute(statement.where(ShotGridVersion.task_id.in_(page_groups)))).mappings()
            return [dict(row) for row in rows], total
        total = int(
            (await db.execute(select(func.count()).select_from(statement.order_by(None).subquery()))).scalar_one()
        )
        rows = (
            await db.execute(statement.offset((query.page_num - 1) * query.page_size).limit(query.page_size))
        ).mappings()
        return [dict(row) for row in rows], total

    @classmethod
    async def get_version_context(cls, db: AsyncSession, version_id: int) -> dict[str, Any] | None:
        row = (
            (
                await db.execute(
                    select(
                        ShotGridVersion.version_id,
                        ShotGridProject.project_status,
                        ShotGridVersion.project_id,
                        ShotGridVersion.task_id,
                        ShotGridVersion.submission_id,
                        ShotGridVersion.version_no,
                        ShotGridVersion.version_status,
                        ShotGridVersion.review_cycle,
                        ShotGridVersion.selected_candidate_id,
                        ShotGridVersion.lock_version,
                        ShotGridTask.task_kind,
                        ShotGridTask.task_status,
                        ShotGridTask.lock_version.label('task_lock_version'),
                        ShotGridTask.assignee_user_id,
                        ShotGridTask.additional_assignee_ids,
                        ShotGridTask.shot_id,
                        ShotGridTask.asset_item_id,
                        ShotGridShot.duration_ms.label('shot_duration_ms'),
                    )
                    .join(ShotGridTask, ShotGridTask.task_id == ShotGridVersion.task_id)
                    .join(ShotGridProject, ShotGridProject.project_id == ShotGridVersion.project_id)
                    .outerjoin(ShotGridShot, ShotGridShot.shot_id == ShotGridTask.shot_id)
                    .where(ShotGridVersion.version_id == version_id, ShotGridTask.del_flag == '0')
                )
            )
            .mappings()
            .one_or_none()
        )
        return dict(row) if row is not None else None

    @classmethod
    async def get_issue_comments(
        cls, db: AsyncSession, project_id: int, note_id: int, before_id: int | None, limit: int
    ) -> list[ShotGridIssueComment]:
        statement = select(ShotGridIssueComment).where(
            ShotGridIssueComment.project_id == project_id, ShotGridIssueComment.note_id == note_id
        )
        if before_id is not None:
            statement = statement.where(ShotGridIssueComment.comment_id < before_id)
        return list((await db.scalars(statement.order_by(ShotGridIssueComment.comment_id.desc()).limit(limit))).all())

    @classmethod
    async def get_issue_comment_request(
        cls, db: AsyncSession, note_id: int, author_id: int, request_id: str
    ) -> ShotGridIssueComment | None:
        return await db.scalar(
            select(ShotGridIssueComment).where(
                ShotGridIssueComment.note_id == note_id,
                ShotGridIssueComment.author_id == author_id,
                ShotGridIssueComment.request_id == request_id,
            )
        )

    @classmethod
    async def add_issue_comment(cls, db: AsyncSession, comment: ShotGridIssueComment) -> ShotGridIssueComment:
        db.add(comment)
        await db.flush()
        return comment

    @classmethod
    async def get_note_context(cls, db: AsyncSession, note_id: int) -> dict[str, Any] | None:
        row = (
            (
                await db.execute(
                    select(
                        ShotGridNote.note_id,
                        ShotGridNote.review_cycle,
                        ShotGridNote.project_id,
                        ShotGridNote.version_id,
                        ShotGridNote.reviewer_user_id,
                        ShotGridNote.note_status,
                        ShotGridVersion.task_id,
                        ShotGridVersion.version_status,
                        ShotGridVersion.review_cycle,
                        ShotGridTask.task_kind,
                        ShotGridTask.task_status,
                        ShotGridTask.lock_version.label('task_lock_version'),
                        ShotGridTask.assignee_user_id,
                        ShotGridTask.additional_assignee_ids,
                        ShotGridTask.shot_id,
                        ShotGridTask.asset_item_id,
                    )
                    .join(ShotGridVersion, ShotGridVersion.version_id == ShotGridNote.version_id)
                    .join(ShotGridTask, ShotGridTask.task_id == ShotGridVersion.task_id)
                    .where(ShotGridNote.note_id == note_id, ShotGridTask.del_flag == '0')
                )
            )
            .mappings()
            .one_or_none()
        )
        return dict(row) if row is not None else None

    @classmethod
    async def get_review_list_context(cls, db: AsyncSession, review_list_id: int) -> dict[str, Any] | None:
        row = (
            (
                await db.execute(
                    select(
                        ShotGridReviewList.review_list_id,
                        ShotGridReviewList.project_id,
                        ShotGridReviewList.review_mode,
                        ShotGridReviewList.review_status,
                        ShotGridReviewList.auto_version_id,
                    ).where(
                        ShotGridReviewList.review_list_id == review_list_id,
                        ShotGridReviewList.del_flag == '0',
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        return dict(row) if row is not None else None

    @classmethod
    async def get_task_versions(
        cls,
        db: AsyncSession,
        project_id: int,
        task_id: int,
        query: ShotGridVersionListQueryModel,
    ) -> tuple[list[dict[str, Any]], int]:
        candidate_count = cls._candidate_count_projection()
        statement = (
            select(
                ShotGridVersion.version_id,
                ShotGridVersion.project_id,
                ShotGridVersion.task_id,
                ShotGridVersion.version_no,
                ShotGridVersion.version_status,
                ShotGridVersion.review_cycle,
                ShotGridVersion.changelog,
                ShotGridVersion.submitted_by,
                SysUser.user_name.label('submitter_name'),
                ShotGridVersion.submitted_time,
                ShotGridVersion.generated_at_ms,
                candidate_count.label('candidate_count'),
                ShotGridVersion.selected_candidate_id,
                ShotGridVersion.lock_version,
            )
            .outerjoin(SysUser, SysUser.user_id == ShotGridVersion.submitted_by)
            .where(ShotGridVersion.project_id == project_id, ShotGridVersion.task_id == task_id)
        )
        if query.version_status:
            statement = statement.where(ShotGridVersion.version_status == query.version_status)
        order_column = (
            ShotGridVersion.version_no if query.order_by_column == 'versionNo' else ShotGridVersion.submitted_time
        )
        statement = statement.order_by(
            asc(order_column) if query.is_asc == 'ascending' else desc(order_column),
            ShotGridVersion.version_id.desc(),
        )
        total = int(
            (await db.execute(select(func.count()).select_from(statement.order_by(None).subquery()))).scalar_one()
        )
        rows = (
            await db.execute(statement.offset((query.page_num - 1) * query.page_size).limit(query.page_size))
        ).mappings()
        return [dict(row) for row in rows], total

    @classmethod
    async def get_version_row(cls, db: AsyncSession, project_id: int, version_id: int) -> dict[str, Any] | None:
        media_derivation_status = (
            select(ShotGridMediaDerivation.derivation_status)
            .where(
                ShotGridMediaDerivation.version_id == ShotGridVersion.version_id,
                ShotGridMediaDerivation.candidate_id == ShotGridVersion.selected_candidate_id,
            )
            .correlate(ShotGridVersion)
            .scalar_subquery()
        )
        candidate_count = (
            select(func.count(ShotGridVersionCandidate.candidate_id))
            .where(ShotGridVersionCandidate.version_id == ShotGridVersion.version_id)
            .correlate(ShotGridVersion)
            .scalar_subquery()
        )
        row = (
            (
                await db.execute(
                    select(
                        ShotGridVersion.version_id,
                        ShotGridVersion.project_id,
                        ShotGridVersion.task_id,
                        ShotGridVersion.version_no,
                        ShotGridVersion.version_status,
                        ShotGridVersion.review_cycle,
                        ShotGridVersion.changelog,
                        ShotGridVersion.ai_params,
                        ShotGridVersion.submitted_by,
                        SysUser.user_name.label('submitter_name'),
                        ShotGridVersion.submitted_time,
                        ShotGridVersion.generated_at_ms,
                        ShotGridVersion.selected_candidate_id,
                        candidate_count.label('candidate_count'),
                        ShotGridVersion.lock_version,
                        ShotGridTask.task_name,
                        ShotGridTask.assignee_user_id,
                        ShotGridTask.additional_assignee_ids,
                        ShotGridTask.lock_version.label('task_lock_version'),
                        ShotGridTask.task_status,
                        select(SysUser.user_name)
                        .where(SysUser.user_id == ShotGridTask.assignee_user_id)
                        .correlate(ShotGridTask)
                        .scalar_subquery()
                        .label('assignee_name'),
                        ShotGridTask.task_kind,
                        ShotGridTask.requirements.label('task_requirements'),
                        ShotGridShot.duration_ms.label('shot_duration_ms'),
                        ShotGridShot.description.label('shot_description'),
                        ShotGridShot.shot_size,
                        ShotGridShot.camera_position,
                        ShotGridShot.camera_movement,
                        ShotGridShot.focal_length,
                        ShotGridShot.dialogue,
                        ShotGridShot.sound_effect,
                        ShotGridShot.color_reference,
                        ShotGridShot.remark.label('shot_remark'),
                        ShotGridAsset.asset_id,
                        ShotGridAsset.asset_type,
                        ShotGridAsset.asset_name,
                        ShotGridAsset.description.label('asset_description'),
                        ShotGridAsset.remark.label('asset_remark'),
                        ShotGridAssetItem.asset_item_id,
                        ShotGridAssetItem.production_item,
                        ShotGridAssetItem.description.label('asset_item_description'),
                        ShotGridAssetItem.remark.label('asset_item_remark'),
                        media_derivation_status.label('media_derivation_status'),
                    )
                    .join(ShotGridTask, ShotGridTask.task_id == ShotGridVersion.task_id)
                    .outerjoin(ShotGridShot, ShotGridShot.shot_id == ShotGridTask.shot_id)
                    .outerjoin(ShotGridAssetItem, ShotGridAssetItem.asset_item_id == ShotGridTask.asset_item_id)
                    .outerjoin(ShotGridAsset, ShotGridAsset.asset_id == ShotGridAssetItem.asset_id)
                    .outerjoin(SysUser, SysUser.user_id == ShotGridVersion.submitted_by)
                    .where(ShotGridVersion.project_id == project_id, ShotGridVersion.version_id == version_id)
                )
            )
            .mappings()
            .one_or_none()
        )
        return dict(row) if row is not None else None

    @classmethod
    async def get_version_files(cls, db: AsyncSession, version_id: int) -> list[dict[str, Any]]:
        rows = (
            await db.execute(
                select(
                    ShotGridVersionFile.candidate_id,
                    ShotGridVersionFile.file_id,
                    ShotGridVersionFile.nas_relative_path,
                    ShotGridProjectStorage.project_path_snapshot,
                    SysFileInfo.original_name,
                    ShotGridVersionFile.business_file_name,
                    ShotGridVersionFile.file_role.label('role'),
                    ShotGridVersionFile.is_primary,
                    ShotGridVersionFile.sort_order,
                    SysFileInfo.content_type,
                    SysFileInfo.file_size,
                )
                .join(SysFileInfo, SysFileInfo.file_id == ShotGridVersionFile.file_id)
                .join(ShotGridVersion, ShotGridVersion.version_id == ShotGridVersionFile.version_id)
                .outerjoin(ShotGridProjectStorage, ShotGridProjectStorage.project_id == ShotGridVersion.project_id)
                .where(
                    ShotGridVersionFile.version_id == version_id,
                    SysFileInfo.status == 'active',
                    SysFileInfo.del_flag == '0',
                )
                .order_by(ShotGridVersionFile.sort_order, ShotGridVersionFile.file_id, ShotGridVersionFile.file_role)
            )
        ).mappings()
        return [dict(row) for row in rows]

    @classmethod
    async def get_version_candidates(cls, db: AsyncSession, version_id: int) -> list[dict[str, Any]]:
        rows = (
            await db.execute(
                select(
                    ShotGridVersionCandidate.candidate_id,
                    ShotGridVersionCandidate.version_id,
                    ShotGridVersionCandidate.candidate_no,
                    ShotGridVersionCandidate.candidate_note,
                    ShotGridVersionCandidate.generation_prompt,
                    ShotGridVersionCandidate.sort_order,
                    ShotGridMediaDerivation.derivation_status.label('media_derivation_status'),
                )
                .outerjoin(
                    ShotGridMediaDerivation,
                    ShotGridMediaDerivation.candidate_id == ShotGridVersionCandidate.candidate_id,
                )
                .where(ShotGridVersionCandidate.version_id == version_id)
                .order_by(ShotGridVersionCandidate.sort_order, ShotGridVersionCandidate.candidate_no)
            )
        ).mappings()
        return [dict(row) for row in rows]

    @classmethod
    async def get_auto_review_summary(cls, db: AsyncSession, version_id: int) -> dict[str, Any] | None:
        row = (
            (
                await db.execute(
                    select(
                        ShotGridReviewList.review_list_id,
                        ShotGridReviewList.review_list_name,
                        ShotGridReviewList.review_status,
                        ShotGridReviewList.lock_version,
                    ).where(
                        ShotGridReviewList.auto_version_id == version_id,
                        ShotGridReviewList.review_mode == 'auto_single',
                        ShotGridReviewList.del_flag == '0',
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        return dict(row) if row is not None else None

    @classmethod
    async def get_auto_review_lists(
        cls,
        db: AsyncSession,
        project_id: int,
        query: ShotGridReviewListQueryModel,
    ) -> tuple[list[dict[str, Any]], int]:
        thumbnail_file_id, derivation_status = cls._review_media_projection()
        statement = (
            select(
                ShotGridReviewList.review_list_id,
                ShotGridReviewList.project_id,
                ShotGridReviewList.review_list_name,
                ShotGridReviewList.description,
                ShotGridReviewList.review_date,
                ShotGridReviewList.review_mode,
                ShotGridReviewList.review_status,
                ShotGridReviewList.auto_version_id,
                ShotGridVersion.task_id,
                ShotGridVersion.version_no,
                ShotGridVersion.version_status,
                ShotGridVersion.review_cycle,
                thumbnail_file_id.label('thumbnail_file_id'),
                derivation_status.label('media_derivation_status'),
                ShotGridReviewList.lock_version,
                ShotGridReviewList.create_time,
            )
            .join(ShotGridVersion, ShotGridVersion.version_id == ShotGridReviewList.auto_version_id)
            .where(
                ShotGridReviewList.project_id == project_id,
                ShotGridReviewList.review_mode == 'auto_single',
                ShotGridReviewList.del_flag == '0',
            )
        )
        if query.review_status:
            statement = statement.where(ShotGridReviewList.review_status == query.review_status)
        if query.task_id:
            statement = statement.where(ShotGridVersion.task_id == query.task_id)
        if query.version_id:
            statement = statement.where(ShotGridVersion.version_id == query.version_id)
        if query.keyword:
            statement = statement.where(ShotGridReviewList.review_list_name.ilike(f'%{query.keyword.strip()}%'))
        order_column = (
            ShotGridReviewList.create_time if query.order_by_column == 'createTime' else ShotGridReviewList.review_date
        )
        statement = statement.order_by(
            asc(order_column) if query.is_asc == 'ascending' else desc(order_column),
            ShotGridReviewList.review_list_id.desc(),
        )
        total = int(
            (await db.execute(select(func.count()).select_from(statement.order_by(None).subquery()))).scalar_one()
        )
        rows = (
            await db.execute(statement.offset((query.page_num - 1) * query.page_size).limit(query.page_size))
        ).mappings()
        return [dict(row) for row in rows], total

    @classmethod
    async def get_review_lists(
        cls,
        db: AsyncSession,
        project_id: int,
        query: ShotGridReviewListQueryModel,
    ) -> tuple[list[dict[str, Any]], int]:
        thumbnail_file_id, derivation_status = cls._review_media_projection()
        relation_count = (
            select(func.count(ShotGridReviewListVersion.version_id))
            .where(ShotGridReviewListVersion.review_list_id == ShotGridReviewList.review_list_id)
            .correlate(ShotGridReviewList)
            .scalar_subquery()
        )
        statement = (
            select(
                ShotGridReviewList.review_list_id,
                ShotGridReviewList.project_id,
                ShotGridReviewList.review_list_name,
                ShotGridReviewList.description,
                ShotGridReviewList.review_date,
                ShotGridReviewList.review_mode,
                ShotGridReviewList.review_status,
                ShotGridReviewList.auto_version_id,
                ShotGridVersion.task_id,
                ShotGridTask.task_name,
                ShotGridVersion.version_no,
                ShotGridVersion.version_status,
                ShotGridVersion.review_cycle,
                relation_count.label('version_count'),
                thumbnail_file_id.label('thumbnail_file_id'),
                derivation_status.label('media_derivation_status'),
                ShotGridReviewList.lock_version,
                ShotGridReviewList.create_time,
            )
            .outerjoin(ShotGridVersion, ShotGridVersion.version_id == ShotGridReviewList.auto_version_id)
            .outerjoin(ShotGridTask, ShotGridTask.task_id == ShotGridVersion.task_id)
            .where(ShotGridReviewList.project_id == project_id, ShotGridReviewList.del_flag == '0')
        )
        if query.review_mode:
            statement = statement.where(ShotGridReviewList.review_mode == query.review_mode)
        if query.review_status:
            statement = statement.where(ShotGridReviewList.review_status == query.review_status)
        if query.task_id:
            statement = statement.where(ShotGridVersion.task_id == query.task_id)
        if query.version_id:
            statement = statement.where(ShotGridVersion.version_id == query.version_id)
        if query.keyword:
            statement = statement.where(ShotGridReviewList.review_list_name.ilike(f'%{query.keyword.strip()}%'))
        order_column = (
            ShotGridReviewList.create_time if query.order_by_column == 'createTime' else ShotGridReviewList.review_date
        )
        statement = statement.order_by(
            asc(order_column) if query.is_asc == 'ascending' else desc(order_column),
            ShotGridReviewList.review_list_id.desc(),
        )
        shot_columns = [
            ShotGridTask.project_id,
            ShotGridEpisode.episode_no,
            ShotGridScene.scene_no,
            ShotGridShot.shot_no,
        ]
        if query.order_by_column == 'shotNo':
            statement = (
                statement.outerjoin(ShotGridShot, ShotGridShot.shot_id == ShotGridTask.shot_id)
                .outerjoin(ShotGridEpisode, ShotGridEpisode.episode_id == ShotGridShot.episode_id)
                .outerjoin(ShotGridScene, ShotGridScene.scene_id == ShotGridShot.scene_id)
            )
            direction = asc if query.is_asc == 'ascending' else desc
            statement = statement.order_by(None).order_by(
                ShotGridTask.project_id.asc(),
                *[direction(column).nulls_last() for column in shot_columns[1:]],
                ShotGridTask.task_id.asc(),
                ShotGridVersion.version_no.desc(),
                ShotGridReviewList.review_list_id.desc(),
            )
        if query.group_by_task:
            # 自动审核单按任务分页，人工批量单独成组；筛选先于分组。
            matched = (
                statement.with_only_columns(
                    ShotGridVersion.task_id,
                    ShotGridReviewList.review_list_id,
                    ShotGridReviewList.create_time,
                    ShotGridReviewList.review_date,
                    *[column.label(f'shot_order_{i}') for i, column in enumerate(shot_columns)]
                    if query.order_by_column == 'shotNo'
                    else [],
                    maintain_column_froms=True,
                )
                .order_by(None)
                .subquery()
            )
            group_key = func.coalesce(matched.c.task_id, -matched.c.review_list_id)
            group_order = func.max(
                matched.c.create_time if query.order_by_column == 'createTime' else matched.c.review_date
            )
            groups = select(group_key.label('group_key')).group_by(group_key)
            total = int((await db.execute(select(func.count()).select_from(groups.subquery()))).scalar_one())
            group_orders = [asc(group_order) if query.is_asc == 'ascending' else desc(group_order), group_key]
            if query.order_by_column == 'shotNo':
                group_orders = [
                    func.min(matched.c.shot_order_0).asc(),
                    *[direction(func.min(matched.c[f'shot_order_{i}'])).nulls_last() for i in range(1, 4)],
                    group_key,
                ]
            page_groups = (
                groups.order_by(*group_orders).offset((query.page_num - 1) * query.page_size).limit(query.page_size)
            )
            statement = statement.where(
                func.coalesce(ShotGridVersion.task_id, -ShotGridReviewList.review_list_id).in_(page_groups)
            )
            rows = (await db.execute(statement)).mappings()
            return [dict(row) for row in rows], total
        total = int(
            (await db.execute(select(func.count()).select_from(statement.order_by(None).subquery()))).scalar_one()
        )
        rows = (
            await db.execute(statement.offset((query.page_num - 1) * query.page_size).limit(query.page_size))
        ).mappings()
        return [dict(row) for row in rows], total

    @classmethod
    async def get_review_list_row(
        cls,
        db: AsyncSession,
        project_id: int,
        review_list_id: int,
    ) -> dict[str, Any] | None:
        thumbnail_file_id, derivation_status = cls._review_media_projection()
        relation_count = (
            select(func.count(ShotGridReviewListVersion.version_id))
            .where(ShotGridReviewListVersion.review_list_id == ShotGridReviewList.review_list_id)
            .correlate(ShotGridReviewList)
            .scalar_subquery()
        )
        row = (
            (
                await db.execute(
                    select(
                        ShotGridReviewList.review_list_id,
                        ShotGridReviewList.project_id,
                        ShotGridReviewList.review_list_name,
                        ShotGridReviewList.description,
                        ShotGridReviewList.review_date,
                        ShotGridReviewList.review_mode,
                        ShotGridReviewList.review_status,
                        ShotGridReviewList.auto_version_id,
                        ShotGridVersion.task_id,
                        ShotGridVersion.version_no,
                        ShotGridVersion.version_status,
                        ShotGridVersion.review_cycle,
                        relation_count.label('version_count'),
                        thumbnail_file_id.label('thumbnail_file_id'),
                        derivation_status.label('media_derivation_status'),
                        ShotGridReviewList.lock_version,
                        ShotGridReviewList.create_time,
                    )
                    .outerjoin(ShotGridVersion, ShotGridVersion.version_id == ShotGridReviewList.auto_version_id)
                    .where(
                        ShotGridReviewList.review_list_id == review_list_id,
                        ShotGridReviewList.project_id == project_id,
                        ShotGridReviewList.del_flag == '0',
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        return dict(row) if row is not None else None

    @classmethod
    async def get_manual_review_versions(
        cls, db: AsyncSession, project_id: int, review_list_id: int
    ) -> list[dict[str, Any]]:
        candidate_count = cls._candidate_count_projection()
        rows = (
            await db.execute(
                select(
                    ShotGridVersion.version_id,
                    ShotGridVersion.project_id,
                    ShotGridVersion.task_id,
                    ShotGridVersion.version_no,
                    ShotGridVersion.version_status,
                    ShotGridVersion.review_cycle,
                    ShotGridVersion.changelog,
                    ShotGridVersion.submitted_by,
                    SysUser.user_name.label('submitter_name'),
                    ShotGridVersion.submitted_time,
                    ShotGridVersion.generated_at_ms,
                    candidate_count.label('candidate_count'),
                    ShotGridVersion.selected_candidate_id,
                    ShotGridVersion.lock_version,
                )
                .join(ShotGridReviewListVersion, ShotGridReviewListVersion.version_id == ShotGridVersion.version_id)
                .outerjoin(SysUser, SysUser.user_id == ShotGridVersion.submitted_by)
                .where(
                    ShotGridReviewListVersion.review_list_id == review_list_id,
                    ShotGridVersion.project_id == project_id,
                )
                .order_by(ShotGridReviewListVersion.sort_order, ShotGridVersion.version_id)
            )
        ).mappings()
        return [dict(row) for row in rows]

    @classmethod
    async def get_versions_for_manual_review(
        cls, db: AsyncSession, project_id: int, version_ids: list[int]
    ) -> list[ShotGridVersion]:
        return list(
            (
                await db.execute(
                    select(ShotGridVersion)
                    .join(ShotGridTask, ShotGridTask.task_id == ShotGridVersion.task_id)
                    .where(
                        ShotGridVersion.project_id == project_id,
                        ShotGridTask.del_flag == '0',
                        ShotGridVersion.version_id.in_(version_ids),
                        ShotGridVersion.version_status == 'pending_review',
                    )
                    .with_for_update(of=ShotGridVersion)
                )
            ).scalars()
        )

    @classmethod
    async def get_review_list_for_update(
        cls, db: AsyncSession, project_id: int, review_list_id: int
    ) -> ShotGridReviewList | None:
        return (
            await db.execute(
                select(ShotGridReviewList)
                .where(
                    ShotGridReviewList.project_id == project_id,
                    ShotGridReviewList.review_list_id == review_list_id,
                    ShotGridReviewList.del_flag == '0',
                )
                .with_for_update()
            )
        ).scalar_one_or_none()

    @classmethod
    async def add_manual_review_list(cls, db: AsyncSession, review_list: ShotGridReviewList) -> ShotGridReviewList:
        db.add(review_list)
        await db.flush()
        return review_list

    @classmethod
    async def add_manual_review_versions(cls, db: AsyncSession, relations: list[ShotGridReviewListVersion]) -> None:
        db.add_all(relations)
        await db.flush()

    @classmethod
    async def remove_manual_review_version(cls, db: AsyncSession, review_list_id: int, version_id: int) -> int:
        result = await db.execute(
            delete(ShotGridReviewListVersion).where(
                ShotGridReviewListVersion.review_list_id == review_list_id,
                ShotGridReviewListVersion.version_id == version_id,
            )
        )
        return int(result.rowcount or 0)

    @classmethod
    async def reorder_manual_review_versions(
        cls, db: AsyncSession, review_list_id: int, orders: list[tuple[int, int]]
    ) -> None:
        # 契约要求最终顺序为 0..n-1；先移到 n..2n-1，避免交换时唯一索引瞬时冲突。
        temporary_offset = len(orders)
        for index, (version_id, _) in enumerate(orders):
            await db.execute(
                update(ShotGridReviewListVersion)
                .where(
                    ShotGridReviewListVersion.review_list_id == review_list_id,
                    ShotGridReviewListVersion.version_id == version_id,
                )
                .values(sort_order=temporary_offset + index)
            )
        await db.flush()
        for version_id, sort_order in orders:
            await db.execute(
                update(ShotGridReviewListVersion)
                .where(
                    ShotGridReviewListVersion.review_list_id == review_list_id,
                    ShotGridReviewListVersion.version_id == version_id,
                )
                .values(sort_order=sort_order)
            )
        await db.flush()

    @classmethod
    async def get_auto_review_list_detail(
        cls,
        db: AsyncSession,
        project_id: int,
        review_list_id: int,
    ) -> dict[str, Any] | None:
        row = (
            (
                await db.execute(
                    select(
                        ShotGridReviewList.review_list_id,
                        ShotGridReviewList.project_id,
                        ShotGridReviewList.review_list_name,
                        ShotGridReviewList.description,
                        ShotGridReviewList.review_date,
                        ShotGridReviewList.review_mode,
                        ShotGridReviewList.review_status,
                        ShotGridReviewList.auto_version_id,
                        ShotGridVersion.task_id,
                        ShotGridVersion.version_no,
                        ShotGridVersion.version_status,
                        ShotGridVersion.review_cycle,
                        ShotGridReviewList.lock_version,
                        ShotGridReviewList.create_time,
                    )
                    .join(ShotGridVersion, ShotGridVersion.version_id == ShotGridReviewList.auto_version_id)
                    .where(
                        ShotGridReviewList.review_list_id == review_list_id,
                        ShotGridReviewList.project_id == project_id,
                        ShotGridReviewList.review_mode == 'auto_single',
                        ShotGridReviewList.del_flag == '0',
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        return dict(row) if row is not None else None

    @classmethod
    async def get_task_issues(
        cls,
        db: AsyncSession,
        project_id: int,
        task_id: int,
        *,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """读取任务问题主记录；问题永久绑定来源版本。"""

        origin_version = aliased(ShotGridVersion)
        resolved_version = aliased(ShotGridVersion)
        statement = (
            select(
                ShotGridNote.note_id.label('issue_id'),
                ShotGridNote.review_cycle,
                ShotGridNote.project_id,
                ShotGridNote.version_id.label('origin_version_id'),
                ShotGridNote.origin_candidate_id,
                origin_version.version_no.label('origin_version_no'),
                ShotGridVersionCandidate.candidate_no.label('origin_candidate_no'),
                ShotGridNote.reviewer_user_id,
                SysUser.user_name.label('reviewer_name'),
                ShotGridNote.content,
                ShotGridNote.media_time_ms,
                ShotGridNote.annotations,
                ShotGridNote.note_status.label('status'),
                ShotGridNote.resolved_in_version_id,
                resolved_version.version_no.label('resolved_in_version_no'),
                ShotGridNote.create_time,
                ShotGridNote.update_time,
            )
            .join(origin_version, origin_version.version_id == ShotGridNote.version_id)
            .outerjoin(
                ShotGridVersionCandidate,
                and_(
                    ShotGridVersionCandidate.candidate_id == ShotGridNote.origin_candidate_id,
                    ShotGridVersionCandidate.version_id == origin_version.version_id,
                ),
            )
            .outerjoin(resolved_version, resolved_version.version_id == ShotGridNote.resolved_in_version_id)
            .outerjoin(SysUser, SysUser.user_id == ShotGridNote.reviewer_user_id)
            .where(
                ShotGridNote.project_id == project_id,
                origin_version.task_id == task_id,
            )
        )
        if status is not None:
            statement = statement.where(ShotGridNote.note_status == status)
        rows = (
            await db.execute(
                statement.order_by(origin_version.version_no, ShotGridNote.create_time, ShotGridNote.note_id)
            )
        ).mappings()
        return [dict(row) for row in rows]

    @classmethod
    async def get_issue_responses(
        cls,
        db: AsyncSession,
        issue_ids: list[int],
    ) -> list[dict[str, Any]]:
        if not issue_ids:
            return []
        responder = aliased(SysUser)
        rows = (
            await db.execute(
                select(
                    ShotGridVersionIssueResponse.note_id.label('issue_id'),
                    ShotGridVersionIssueResponse.response_id,
                    ShotGridVersionIssueResponse.submission_id,
                    ShotGridVersion.version_id,
                    ShotGridVersion.version_no,
                    ShotGridVersionIssueResponse.response_text,
                    ShotGridVersionIssueResponse.responded_by,
                    responder.nick_name.label('responder_name'),
                    ShotGridVersionIssueResponse.create_time,
                )
                .join(
                    ShotGridVersionSubmission,
                    ShotGridVersionSubmission.submission_id == ShotGridVersionIssueResponse.submission_id,
                )
                .outerjoin(ShotGridVersion, ShotGridVersion.submission_id == ShotGridVersionIssueResponse.submission_id)
                .outerjoin(responder, responder.user_id == ShotGridVersionIssueResponse.responded_by)
                .where(ShotGridVersionIssueResponse.note_id.in_(issue_ids))
                .order_by(
                    ShotGridVersionIssueResponse.note_id,
                    ShotGridVersionIssueResponse.create_time,
                    ShotGridVersionIssueResponse.response_id,
                )
            )
        ).mappings()
        return [dict(row) for row in rows]

    @classmethod
    async def get_issue_verifications(
        cls,
        db: AsyncSession,
        issue_ids: list[int],
    ) -> list[dict[str, Any]]:
        if not issue_ids:
            return []
        reviewer = aliased(SysUser)
        rows = (
            await db.execute(
                select(
                    ShotGridIssueVerification.note_id.label('issue_id'),
                    ShotGridIssueVerification.verification_id,
                    ShotGridIssueVerification.checked_version_id,
                    ShotGridIssueVerification.checked_candidate_id,
                    ShotGridVersion.version_no.label('checked_version_no'),
                    ShotGridIssueVerification.result,
                    ShotGridIssueVerification.comment,
                    ShotGridIssueVerification.reviewer_user_id,
                    reviewer.user_name.label('reviewer_name'),
                    ShotGridIssueVerification.create_time,
                )
                .join(ShotGridVersion, ShotGridVersion.version_id == ShotGridIssueVerification.checked_version_id)
                .outerjoin(reviewer, reviewer.user_id == ShotGridIssueVerification.reviewer_user_id)
                .where(ShotGridIssueVerification.note_id.in_(issue_ids))
                .order_by(
                    ShotGridIssueVerification.note_id,
                    ShotGridIssueVerification.create_time,
                    ShotGridIssueVerification.verification_id,
                )
            )
        ).mappings()
        return [dict(row) for row in rows]

    @classmethod
    async def get_issue_reference_files(
        cls,
        db: AsyncSession,
        *,
        business_type: str,
        business_ids: list[int],
    ) -> list[dict[str, Any]]:
        """批量读取审核问题或草稿关联的有效参考文件。"""

        if not business_ids:
            return []
        normalized_ids = [str(business_id) for business_id in business_ids]
        rows = (
            await db.execute(
                select(
                    SysFileReference.business_id,
                    SysFileInfo.file_id,
                    SysFileInfo.original_name,
                    SysFileInfo.content_type,
                    SysFileInfo.file_size,
                )
                .join(SysFileInfo, SysFileInfo.file_id == SysFileReference.file_id)
                .where(
                    SysFileReference.business_type == business_type,
                    SysFileReference.business_id.in_(normalized_ids),
                    SysFileInfo.status == 'active',
                    SysFileInfo.del_flag == '0',
                )
                .order_by(SysFileReference.business_id, SysFileReference.reference_id)
            )
        ).mappings()
        return [dict(row) for row in rows]

    @classmethod
    async def get_issue_reference_file_access(
        cls,
        db: AsyncSession,
        *,
        business_type: str,
        business_id: int,
        file_id: str,
    ) -> dict[str, Any] | None:
        """读取参考文件与草稿/正式问题的项目归属，用于业务授权下载。"""

        if business_type == 'shot_grid_review_issue_draft':
            statement = (
                select(
                    ShotGridReviewIssueDraft.project_id,
                    ShotGridReviewIssueDraft.reviewer_user_id,
                    SysFileInfo.original_name,
                )
                .join(
                    SysFileReference,
                    (SysFileReference.business_type == business_type)
                    & (SysFileReference.business_id == func.cast(ShotGridReviewIssueDraft.draft_id, String)),
                )
                .join(SysFileInfo, SysFileInfo.file_id == SysFileReference.file_id)
                .where(
                    ShotGridReviewIssueDraft.draft_id == business_id,
                    SysFileReference.file_id == file_id,
                    SysFileInfo.status == 'active',
                    SysFileInfo.del_flag == '0',
                )
            )
        else:
            statement = (
                select(
                    ShotGridNote.project_id,
                    ShotGridNote.reviewer_user_id,
                    SysFileInfo.original_name,
                )
                .join(
                    SysFileReference,
                    (SysFileReference.business_type == business_type)
                    & (SysFileReference.business_id == func.cast(ShotGridNote.note_id, String)),
                )
                .join(SysFileInfo, SysFileInfo.file_id == SysFileReference.file_id)
                .where(
                    ShotGridNote.note_id == business_id,
                    SysFileReference.file_id == file_id,
                    SysFileInfo.status == 'active',
                    SysFileInfo.del_flag == '0',
                )
            )
        row = (await db.execute(statement)).mappings().one_or_none()
        return dict(row) if row is not None else None

    @classmethod
    async def get_review_actions(
        cls,
        db: AsyncSession,
        project_id: int,
        version_id: int,
        query: ShotGridReviewActionQueryModel,
    ) -> tuple[list[dict[str, Any]], int]:
        statement = (
            select(
                ShotGridReviewAction.action_id,
                ShotGridReviewAction.review_cycle,
                ShotGridReviewAction.project_id,
                ShotGridReviewAction.version_id,
                ShotGridReviewAction.selected_candidate_id,
                ShotGridReviewAction.reviewer_user_id,
                SysUser.user_name.label('reviewer_name'),
                ShotGridReviewAction.action_type,
                ShotGridReviewAction.from_status,
                ShotGridReviewAction.to_status,
                ShotGridReviewAction.reason,
                ShotGridReviewAction.create_time,
            )
            .outerjoin(SysUser, SysUser.user_id == ShotGridReviewAction.reviewer_user_id)
            .where(
                ShotGridReviewAction.project_id == project_id,
                ShotGridReviewAction.version_id == version_id,
            )
        )
        if query.action_type:
            statement = statement.where(ShotGridReviewAction.action_type == query.action_type)
        statement = statement.order_by(
            ShotGridReviewAction.create_time.asc()
            if query.is_asc == 'ascending'
            else ShotGridReviewAction.create_time.desc(),
            ShotGridReviewAction.action_id.asc()
            if query.is_asc == 'ascending'
            else ShotGridReviewAction.action_id.desc(),
        )
        total = int(
            (await db.execute(select(func.count()).select_from(statement.order_by(None).subquery()))).scalar_one()
        )
        rows = (
            await db.execute(statement.offset((query.page_num - 1) * query.page_size).limit(query.page_size))
        ).mappings()
        return [dict(row) for row in rows], total

    @classmethod
    async def get_task_for_update(
        cls,
        db: AsyncSession,
        project_id: int,
        task_id: int,
    ) -> ShotGridTask | None:
        return (
            await db.execute(
                select(ShotGridTask)
                .where(
                    ShotGridTask.task_id == task_id,
                    ShotGridTask.project_id == project_id,
                    ShotGridTask.del_flag == '0',
                )
                .with_for_update()
            )
        ).scalar_one_or_none()

    @classmethod
    async def get_version_for_update(
        cls,
        db: AsyncSession,
        project_id: int,
        task_id: int,
        version_id: int,
    ) -> ShotGridVersion | None:
        return (
            await db.execute(
                select(ShotGridVersion)
                .where(
                    ShotGridVersion.version_id == version_id,
                    ShotGridVersion.project_id == project_id,
                    ShotGridVersion.task_id == task_id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()

    @classmethod
    async def get_candidate_for_update(
        cls,
        db: AsyncSession,
        *,
        project_id: int,
        version_id: int,
        candidate_id: int,
    ) -> ShotGridVersionCandidate | None:
        return await db.scalar(
            select(ShotGridVersionCandidate)
            .where(
                ShotGridVersionCandidate.project_id == project_id,
                ShotGridVersionCandidate.version_id == version_id,
                ShotGridVersionCandidate.candidate_id == candidate_id,
            )
            .with_for_update()
        )

    @classmethod
    async def has_version_issue_drafts(cls, db: AsyncSession, version_id: int) -> bool:
        return bool(await db.scalar(select(exists().where(ShotGridReviewIssueDraft.version_id == version_id))))

    @classmethod
    async def find_candidate_selection_by_idempotency(
        cls,
        db: AsyncSession,
        *,
        version_id: int,
        selected_by: int,
        idempotency_key: str,
    ) -> ShotGridVersionCandidateSelection | None:
        return await db.scalar(
            select(ShotGridVersionCandidateSelection).where(
                ShotGridVersionCandidateSelection.version_id == version_id,
                ShotGridVersionCandidateSelection.selected_by == selected_by,
                ShotGridVersionCandidateSelection.idempotency_key == idempotency_key,
            )
        )

    @classmethod
    async def add_candidate_selection(
        cls,
        db: AsyncSession,
        selection: ShotGridVersionCandidateSelection,
    ) -> ShotGridVersionCandidateSelection:
        db.add(selection)
        await db.flush()
        return selection

    @classmethod
    async def set_primary_candidate_file(
        cls,
        db: AsyncSession,
        *,
        version_id: int,
        candidate_id: int,
    ) -> None:
        await db.execute(
            update(ShotGridVersionFile).where(ShotGridVersionFile.version_id == version_id).values(is_primary='0')
        )
        await db.execute(
            update(ShotGridVersionFile)
            .where(
                ShotGridVersionFile.version_id == version_id,
                ShotGridVersionFile.candidate_id == candidate_id,
                ShotGridVersionFile.file_role == 'review_media',
            )
            .values(is_primary='1')
        )

    @classmethod
    async def get_auto_review_list_for_update(
        cls,
        db: AsyncSession,
        project_id: int,
        version_id: int,
    ) -> ShotGridReviewList | None:
        return (
            await db.execute(
                select(ShotGridReviewList)
                .where(
                    ShotGridReviewList.project_id == project_id,
                    ShotGridReviewList.auto_version_id == version_id,
                    ShotGridReviewList.review_mode == 'auto_single',
                    ShotGridReviewList.del_flag == '0',
                )
                .with_for_update()
            )
        ).scalar_one_or_none()

    @classmethod
    async def get_note_for_update(
        cls,
        db: AsyncSession,
        project_id: int,
        version_id: int,
        note_id: int,
    ) -> ShotGridNote | None:
        return (
            await db.execute(
                select(ShotGridNote)
                .where(
                    ShotGridNote.note_id == note_id,
                    ShotGridNote.project_id == project_id,
                    ShotGridNote.version_id == version_id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()

    @classmethod
    async def get_issue_drafts(
        cls,
        db: AsyncSession,
        *,
        project_id: int,
        version_id: int,
    ) -> list[dict[str, Any]]:
        rows = (
            await db.execute(
                select(
                    ShotGridReviewIssueDraft,
                    SysUser.user_name.label('reviewer_name'),
                )
                .join(SysUser, SysUser.user_id == ShotGridReviewIssueDraft.reviewer_user_id)
                .where(
                    ShotGridReviewIssueDraft.project_id == project_id,
                    ShotGridReviewIssueDraft.version_id == version_id,
                )
                .order_by(ShotGridReviewIssueDraft.create_time, ShotGridReviewIssueDraft.draft_id)
            )
        ).all()
        return [
            {
                **{column.name: getattr(draft, column.name) for column in ShotGridReviewIssueDraft.__table__.columns},
                'reviewer_name': reviewer_name,
            }
            for draft, reviewer_name in rows
        ]

    @classmethod
    async def get_issue_draft_for_update(
        cls,
        db: AsyncSession,
        *,
        project_id: int,
        review_list_id: int,
        version_id: int,
        draft_id: int,
    ) -> ShotGridReviewIssueDraft | None:
        return (
            await db.execute(
                select(ShotGridReviewIssueDraft)
                .where(
                    ShotGridReviewIssueDraft.draft_id == draft_id,
                    ShotGridReviewIssueDraft.project_id == project_id,
                    ShotGridReviewIssueDraft.review_list_id == review_list_id,
                    ShotGridReviewIssueDraft.version_id == version_id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()

    @classmethod
    async def get_issue_drafts_for_update(
        cls,
        db: AsyncSession,
        *,
        project_id: int,
        review_list_id: int,
        version_id: int,
    ) -> list[ShotGridReviewIssueDraft]:
        drafts = (
            await db.execute(
                select(ShotGridReviewIssueDraft)
                .where(
                    ShotGridReviewIssueDraft.project_id == project_id,
                    ShotGridReviewIssueDraft.review_list_id == review_list_id,
                    ShotGridReviewIssueDraft.version_id == version_id,
                )
                .order_by(ShotGridReviewIssueDraft.create_time, ShotGridReviewIssueDraft.draft_id)
                .with_for_update()
            )
        ).scalars()
        return list(drafts)

    @classmethod
    async def get_carried_issues_for_update(
        cls,
        db: AsyncSession,
        *,
        project_id: int,
        task_id: int,
        version_id: int,
        submission_id: int,
    ) -> list[ShotGridNote]:
        origin_version = aliased(ShotGridVersion)
        issues = (
            await db.execute(
                select(ShotGridNote)
                .join(origin_version, origin_version.version_id == ShotGridNote.version_id)
                .join(
                    ShotGridVersionIssueResponse,
                    (ShotGridVersionIssueResponse.note_id == ShotGridNote.note_id)
                    & (ShotGridVersionIssueResponse.submission_id == submission_id),
                )
                .where(
                    ShotGridNote.project_id == project_id,
                    origin_version.task_id == task_id,
                    ShotGridNote.version_id != version_id,
                    ShotGridNote.note_status == 'open',
                )
                .order_by(origin_version.version_no, ShotGridNote.create_time, ShotGridNote.note_id)
                .with_for_update(of=ShotGridNote)
            )
        ).scalars()
        return list(issues)

    @classmethod
    async def get_current_version_open_issues_for_update(
        cls,
        db: AsyncSession,
        *,
        project_id: int,
        version_id: int,
    ) -> list[ShotGridNote]:
        issues = (
            await db.execute(
                select(ShotGridNote)
                .where(
                    ShotGridNote.project_id == project_id,
                    ShotGridNote.version_id == version_id,
                    ShotGridNote.note_status == 'open',
                )
                .order_by(ShotGridNote.create_time, ShotGridNote.note_id)
                .with_for_update()
            )
        ).scalars()
        return list(issues)

    @classmethod
    async def get_latest_version_no(cls, db: AsyncSession, task_id: int) -> int | None:
        value = (
            await db.execute(select(func.max(ShotGridVersion.version_no)).where(ShotGridVersion.task_id == task_id))
        ).scalar_one()
        return int(value) if value is not None else None

    @classmethod
    async def has_open_task_issue(cls, db: AsyncSession, task_id: int) -> bool:
        return bool(
            (
                await db.execute(
                    select(
                        exists().where(
                            ShotGridNote.version_id == ShotGridVersion.version_id,
                            ShotGridVersion.task_id == task_id,
                            ShotGridNote.note_status == 'open',
                        )
                    )
                )
            ).scalar_one()
        )

    @classmethod
    async def has_other_final_version(cls, db: AsyncSession, task_id: int, version_id: int) -> bool:
        return bool(
            (
                await db.execute(
                    select(
                        exists().where(
                            ShotGridVersion.task_id == task_id,
                            ShotGridVersion.version_id != version_id,
                            ShotGridVersion.version_status == 'final',
                        )
                    )
                )
            ).scalar_one()
        )

    @classmethod
    async def get_auto_review_relation_version_ids(
        cls,
        db: AsyncSession,
        review_list_id: int,
    ) -> list[int]:
        values = (
            await db.execute(
                select(ShotGridReviewListVersion.version_id)
                .where(ShotGridReviewListVersion.review_list_id == review_list_id)
                .order_by(ShotGridReviewListVersion.sort_order, ShotGridReviewListVersion.version_id)
            )
        ).scalars()
        return [int(value) for value in values]

    @classmethod
    async def find_review_action_by_idempotency(
        cls,
        db: AsyncSession,
        version_id: int,
        reviewer_user_id: int,
        idempotency_key: str,
    ) -> ShotGridReviewAction | None:
        return (
            await db.execute(
                select(ShotGridReviewAction).where(
                    ShotGridReviewAction.version_id == version_id,
                    ShotGridReviewAction.reviewer_user_id == reviewer_user_id,
                    ShotGridReviewAction.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()

    @classmethod
    async def delete_note(cls, db: AsyncSession, note: ShotGridNote) -> None:
        await db.delete(note)
        await db.flush()

    @classmethod
    async def add_note(cls, db: AsyncSession, note: ShotGridNote) -> ShotGridNote:
        db.add(note)
        await db.flush()
        return note

    @classmethod
    async def add_issue_draft(
        cls,
        db: AsyncSession,
        draft: ShotGridReviewIssueDraft,
    ) -> ShotGridReviewIssueDraft:
        db.add(draft)
        await db.flush()
        return draft

    @classmethod
    async def delete_issue_draft(cls, db: AsyncSession, draft: ShotGridReviewIssueDraft) -> None:
        await db.delete(draft)
        await db.flush()

    @classmethod
    async def publish_issue_drafts(
        cls,
        db: AsyncSession,
        drafts: list[ShotGridReviewIssueDraft],
    ) -> list[ShotGridNote]:
        if not drafts:
            return []
        now = datetime.now()
        notes = [
            ShotGridNote(
                project_id=draft.project_id,
                version_id=draft.version_id,
                review_cycle=draft.review_cycle,
                origin_candidate_id=draft.candidate_id,
                reviewer_user_id=draft.reviewer_user_id,
                content=draft.content,
                media_time_ms=draft.media_time_ms,
                annotations=draft.annotations,
                note_status='open',
                resolved_in_version_id=None,
                create_time=draft.create_time,
                update_time=now,
            )
            for draft in drafts
        ]
        db.add_all(notes)
        await db.flush()
        for draft in drafts:
            await db.delete(draft)
        await db.flush()
        return notes

    @classmethod
    async def add_issue_verifications(
        cls,
        db: AsyncSession,
        verifications: list[ShotGridIssueVerification],
    ) -> None:
        if not verifications:
            return
        db.add_all(verifications)
        await db.flush()

    @classmethod
    async def add_review_action(cls, db: AsyncSession, action: ShotGridReviewAction) -> ShotGridReviewAction:
        db.add(action)
        await db.flush()
        return action

    @classmethod
    async def add_auto_review_list(
        cls,
        db: AsyncSession,
        review_list: ShotGridReviewList,
        relation: ShotGridReviewListVersion,
    ) -> ShotGridReviewList:
        """供正式版本事务复用；只 flush，不提交。"""
        db.add(review_list)
        await db.flush()
        relation.review_list_id = review_list.review_list_id
        db.add(relation)
        await db.flush()
        return review_list
