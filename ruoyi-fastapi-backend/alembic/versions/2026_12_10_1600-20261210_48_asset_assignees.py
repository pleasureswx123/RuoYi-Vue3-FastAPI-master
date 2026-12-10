"""资产分项与镜头共用同权制作人名单。"""

from alembic import op

revision = '20261210_48'
down_revision = '20261210_47'
branch_labels = None
depends_on = None


def _replace_constraint(*, assets_allowed: bool) -> None:
    if op.get_context().dialect.name != 'postgresql':
        return
    # 两条 DDL 在同一事务中执行。旧约束无法容纳现有名单时，降级整体回滚。
    op.drop_constraint('ck_sg_task_additional_assignees', 'sg_task', type_='check')
    condition = (
        'array_position(additional_assignee_ids, assignee_user_id) IS NULL '
        'AND array_position(additional_assignee_ids, NULL) IS NULL'
    )
    if not assets_allowed:
        condition += " AND (task_kind = 'shot_video' OR cardinality(additional_assignee_ids) = 0)"
    op.create_check_constraint('ck_sg_task_additional_assignees', 'sg_task', condition)


def upgrade() -> None:
    _replace_constraint(assets_allowed=True)


def downgrade() -> None:
    _replace_constraint(assets_allowed=False)
