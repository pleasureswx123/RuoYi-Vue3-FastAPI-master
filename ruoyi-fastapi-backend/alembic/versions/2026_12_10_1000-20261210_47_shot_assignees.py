"""镜头任务多人分配，历史单人任务直接兼容。"""

from alembic import op

revision = '20261210_47'
down_revision = '20261118_46'
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_context().dialect.name == 'postgresql':
        op.execute(
            """ALTER TABLE sg_task ADD COLUMN IF NOT EXISTS additional_assignee_ids bigint[] NOT NULL DEFAULT '{}'"""
        )
        op.execute("""DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid = 'sg_task'::regclass
                   AND conname = 'ck_sg_task_additional_assignees') THEN
        ALTER TABLE sg_task ADD CONSTRAINT ck_sg_task_additional_assignees CHECK
  ((task_kind = 'shot_video' OR cardinality(additional_assignee_ids) = 0)
   AND array_position(additional_assignee_ids, assignee_user_id) IS NULL
   AND array_position(additional_assignee_ids, NULL) IS NULL);
    END IF;
END $$""")


def downgrade() -> None:
    if op.get_context().dialect.name == 'postgresql':
        op.execute("""DO $$ BEGIN
            LOCK TABLE sg_task IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT FROM sg_task WHERE cardinality(additional_assignee_ids) > 0) THEN
                RAISE EXCEPTION '已有多人任务，无法无损降级';
            END IF;
            ALTER TABLE sg_task DROP COLUMN additional_assignee_ids;
        END $$""")
