"""在隔离 PostgreSQL 验证清空镜头、删除场次、删除集及复用编号。"""

import os

import pytest

from module_shot_grid.entity.do.project_do import ShotGridShot
from module_shot_grid.entity.vo.episode_scene_vo import (
    ShotGridArchiveModel,
    ShotGridEpisodeCreateModel,
    ShotGridSceneCreateModel,
)
from module_shot_grid.entity.vo.shot_crud_vo import ShotGridShotArchiveModel
from module_shot_grid.exceptions import ShotGridDomainException
from module_shot_grid.service.episode_scene_service import ShotGridEpisodeSceneService as Service
from module_shot_grid.service.project_access_service import ShotGridProjectAccessService
from module_shot_grid.service.shot_crud_service import ShotGridShotCrudService
from tests.module_shot_grid.test_asset_manager_start_pg import (  # noqa: F401
    PROJECT_ID,
    SessionFactory,
    _user,
    isolated_pg_url,
    pg_sessions,
)


@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv('SHOT_GRID_RUN_PG_TESTS') != '1', reason='需要隔离 PostgreSQL')
async def test_release_numbers_only_after_children_removed(pg_sessions: SessionFactory) -> None:  # noqa: F811
    actor = _user()
    async with pg_sessions() as db:
        access = await ShotGridProjectAccessService.resolve_access(db, actor, PROJECT_ID)
        ep_command = ShotGridEpisodeCreateModel(episodeNo=2, episodeName='误建的集')
        sc_command = ShotGridSceneCreateModel(sceneNo=1, sceneName='误建的场次')
        episode = await Service.create_episode(db, PROJECT_ID, ep_command, actor, access)
        scene = await Service.create_scene(db, PROJECT_ID, episode.episode_id, sc_command, actor, access)
        shot = ShotGridShot(
            project_id=PROJECT_ID,
            episode_id=episode.episode_id,
            scene_id=scene.scene_id,
            shot_no=10,
            sort_order=100,
            description='测试镜头',
        )
        db.add(shot)
        await db.flush()
        shot_id = shot.shot_id
        await db.commit()

        async def remove(target: int, is_episode: bool, version: int = 0) -> None:
            await Service.delete_empty(
                db, PROJECT_ID, target, ShotGridArchiveModel(lockVersion=version), actor, access, episode=is_episode
            )

        with pytest.raises(ShotGridDomainException, match='集内还有场次'):
            await remove(episode.episode_id, True)
        with pytest.raises(ShotGridDomainException, match='场次内还有镜头'):
            await remove(scene.scene_id, False)
        await ShotGridShotCrudService.archive_shot(
            db, PROJECT_ID, shot_id, ShotGridShotArchiveModel(lockVersion=0), actor, access
        )
        with pytest.raises(ShotGridDomainException, match='已被其他用户修改'):
            await remove(scene.scene_id, False, 9)
        await remove(scene.scene_id, False)
        replacement = await Service.create_scene(db, PROJECT_ID, episode.episode_id, sc_command, actor, access)
        assert replacement.scene_id != scene.scene_id
        await remove(replacement.scene_id, False)
        await remove(episode.episode_id, True)
        new_episode = await Service.create_episode(db, PROJECT_ID, ep_command, actor, access)
        assert new_episode.episode_no == episode.episode_no and new_episode.episode_id != episode.episode_id
