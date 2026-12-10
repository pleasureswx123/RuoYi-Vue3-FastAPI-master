from config.env import DataBaseConfig

if DataBaseConfig.db_type != 'postgresql':
    raise ImportError('Shot Grid 领域模型仅支持 PostgreSQL')

from module_shot_grid.entity.do.asset_do import (
    ShotGridAsset,
    ShotGridAssetItem,
    ShotGridShotAsset,
    ShotGridShotAssetRequirement,
)
from module_shot_grid.entity.do.daily_record_do import ShotGridDailyRecord
from module_shot_grid.entity.do.feedback_message_do import ShotGridFeedbackMessage
from module_shot_grid.entity.do.final_delivery_do import ShotGridFinalDelivery
from module_shot_grid.entity.do.import_do import ShotGridImportBatch
from module_shot_grid.entity.do.project_do import (
    ShotGridEpisode,
    ShotGridManagedUserRole,
    ShotGridProject,
    ShotGridProjectMember,
    ShotGridProjectMemberRole,
    ShotGridScene,
    ShotGridShot,
)
from module_shot_grid.entity.do.review_do import (
    ShotGridIssueComment,
    ShotGridIssueVerification,
    ShotGridNote,
    ShotGridReviewAction,
    ShotGridReviewCycle,
    ShotGridReviewIssueDraft,
    ShotGridReviewList,
    ShotGridReviewListVersion,
    ShotGridVersionCandidateSelection,
    ShotGridVersionIssueResponse,
)
from module_shot_grid.entity.do.storage_do import (
    ShotGridProjectStorage,
    ShotGridStorageOperation,
    ShotGridStorageRoot,
)
from module_shot_grid.entity.do.target_purge_do import ShotGridTargetPurge, ShotGridTargetPurgePath
from module_shot_grid.entity.do.task_do import ShotGridTask
from module_shot_grid.entity.do.task_schedule_change_do import ShotGridTaskScheduleChange
from module_shot_grid.entity.do.version_do import (
    ShotGridMediaDerivation,
    ShotGridVersion,
    ShotGridVersionCandidate,
    ShotGridVersionFile,
    ShotGridVersionSubmission,
    ShotGridVersionSubmissionFile,
)

__all__ = [
    'ShotGridAsset',
    'ShotGridAssetItem',
    'ShotGridDailyRecord',
    'ShotGridEpisode',
    'ShotGridFeedbackMessage',
    'ShotGridFinalDelivery',
    'ShotGridImportBatch',
    'ShotGridIssueComment',
    'ShotGridIssueVerification',
    'ShotGridManagedUserRole',
    'ShotGridMediaDerivation',
    'ShotGridNote',
    'ShotGridProject',
    'ShotGridProjectMember',
    'ShotGridProjectMemberRole',
    'ShotGridProjectStorage',
    'ShotGridReviewAction',
    'ShotGridReviewCycle',
    'ShotGridReviewIssueDraft',
    'ShotGridReviewList',
    'ShotGridReviewListVersion',
    'ShotGridScene',
    'ShotGridShot',
    'ShotGridShotAsset',
    'ShotGridShotAssetRequirement',
    'ShotGridStorageOperation',
    'ShotGridStorageRoot',
    'ShotGridTargetPurge',
    'ShotGridTargetPurgePath',
    'ShotGridTask',
    'ShotGridTaskScheduleChange',
    'ShotGridVersion',
    'ShotGridVersionCandidate',
    'ShotGridVersionCandidateSelection',
    'ShotGridVersionFile',
    'ShotGridVersionIssueResponse',
    'ShotGridVersionSubmission',
    'ShotGridVersionSubmissionFile',
]
