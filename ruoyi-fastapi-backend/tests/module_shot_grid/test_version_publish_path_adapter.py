import asyncio
import hashlib
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from module_shot_grid.config import SHOT_GRID_MEDIA_WORKER_CONFIG
from module_shot_grid.service.media_derivation_service import ShotGridMediaDerivationService
from module_shot_grid.service.version_publish_path_adapter import (
    ShotGridVersionPublishPathAdapter,
    VersionPublishPathAdapterError,
    VersionPublishPathContext,
)

SUBMISSION_ID = 7
ATTEMPT_COUNT = 1


def _iso_bmff(brand: bytes, payload: bytes = b'video-payload') -> bytes:
    body = b'ftyp' + brand + b'\x00\x00\x02\x00' + brand + b'mp42'
    return (len(body) + 4).to_bytes(4, 'big') + body + payload


def _prepare_roots(
    tmp_path: Path, content: bytes, extension: str, shot_directory: str = '001_S001'
) -> tuple[Path, Path, str]:
    source_root = tmp_path / 'private'
    source_path = source_root / '2026' / '08' / f'upload.{extension}'
    source_path.parent.mkdir(parents=True)
    source_path.write_bytes(content)
    nas_root = tmp_path / 'nas'
    target_parent = nas_root / 'AI影视短片' / '罗刹夫人' / 'VIDEO' / 'EP01' / shot_directory
    target_parent.mkdir(parents=True)
    return source_root, nas_root, f'2026/08/upload.{extension}'


def _context(
    nas_root: Path,
    storage_key: str,
    content: bytes,
    shot_directory: str = '001_S001',
    filename_suffix: str = 'V001_1786094626499',
) -> VersionPublishPathContext:
    business_name = f'WGZR_EP001_{shot_directory}_YJF_{filename_suffix}.mp4'
    return VersionPublishPathContext(
        submission_id=SUBMISSION_ID,
        attempt_count=ATTEMPT_COUNT,
        task_kind='shot_video',
        source_storage_key=storage_key,
        source_sha256=hashlib.sha256(content).hexdigest(),
        source_file_size=len(content),
        business_file_name=business_name,
        target_relative_path=f'VIDEO\\EP01\\{shot_directory}\\{business_name}',
        temporary_relative_path=(f'VIDEO\\EP01\\{shot_directory}\\.sgtmp-{SUBMISSION_ID}-a{ATTEMPT_COUNT}-abc123.part'),
        storage_status='ready',
        protocol='smb_unc',
        configured_root_path=str(nas_root),
        root_path_snapshot=str(nas_root),
        project_relative_path='AI影视短片\\罗刹夫人',
        project_path_snapshot=str(nas_root / 'AI影视短片' / '罗刹夫人'),
        root_del_flag='0',
    )


@pytest.mark.asyncio
async def test_real_mp4_bytes_are_sniffed_and_hash_is_recomputed(tmp_path: Path) -> None:
    content = _iso_bmff(b'isom')
    source_root, _nas_root, storage_key = _prepare_roots(tmp_path, content, 'mp4')
    adapter = ShotGridVersionPublishPathAdapter(source_root=source_root, allow_local_root=True)

    result = await adapter.inspect_source(
        storage_key=storage_key,
        task_kind='shot_video',
        declared_extension='mp4',
        expected_sha256=hashlib.sha256(content).hexdigest(),
        expected_file_size=len(content),
    )

    assert result.extension == 'mp4'
    assert result.content_type == 'video/mp4'
    assert result.sha256 == hashlib.sha256(content).hexdigest()


@pytest.mark.asyncio
async def test_real_mov_container_brand_is_accepted_as_quicktime(tmp_path: Path) -> None:
    content = _iso_bmff(b'qt  ')
    source_root, _nas_root, storage_key = _prepare_roots(tmp_path, content, 'mov')
    adapter = ShotGridVersionPublishPathAdapter(source_root=source_root, allow_local_root=True)

    result = await adapter.inspect_source(
        storage_key=storage_key,
        task_kind='shot_video',
        declared_extension='mov',
        expected_sha256=hashlib.sha256(content).hexdigest(),
        expected_file_size=len(content),
    )

    assert result.extension == 'mov'
    assert result.content_type == 'video/quicktime'


@pytest.mark.asyncio
@pytest.mark.parametrize('unsupported_brand', [b'avif', b'3gp4'])
async def test_non_mp4_brand_is_not_misclassified_as_mp4(
    tmp_path: Path,
    unsupported_brand: bytes,
) -> None:
    content = _iso_bmff(unsupported_brand)
    source_root, _nas_root, storage_key = _prepare_roots(tmp_path, content, 'mp4')
    adapter = ShotGridVersionPublishPathAdapter(source_root=source_root, allow_local_root=True)

    with pytest.raises(VersionPublishPathAdapterError) as exc_info:
        await adapter.inspect_source(
            storage_key=storage_key,
            task_kind='shot_video',
            declared_extension='mp4',
        )

    assert exc_info.value.error_key == 'SG_TASK_FILE_TYPE_INVALID'
    assert not exc_info.value.retryable


@pytest.mark.asyncio
async def test_extension_must_match_sniffed_media_type(tmp_path: Path) -> None:
    content = b'\x89PNG\r\n\x1a\n' + b'png-payload'
    source_root, _nas_root, storage_key = _prepare_roots(tmp_path, content, 'jpg')
    adapter = ShotGridVersionPublishPathAdapter(source_root=source_root, allow_local_root=True)

    with pytest.raises(VersionPublishPathAdapterError) as exc_info:
        await adapter.inspect_source(
            storage_key=storage_key,
            task_kind='asset_image',
            declared_extension='jpg',
        )

    assert exc_info.value.error_key == 'SG_TASK_FILE_TYPE_INVALID'


@pytest.mark.asyncio
@pytest.mark.parametrize('shot_directory', ['001_S001', '001_0001', '000_0001', '1000_10000'])
@pytest.mark.parametrize('filename_suffix', ['V001_1786094626499', 'V001_01'])
async def test_publish_uses_unique_temp_and_never_overwrites_target(
    tmp_path: Path, shot_directory: str, filename_suffix: str
) -> None:
    content = _iso_bmff(b'mp42')
    source_root, nas_root, storage_key = _prepare_roots(tmp_path, content, 'mp4', shot_directory)
    adapter = ShotGridVersionPublishPathAdapter(source_root=source_root, allow_local_root=True)
    context = _context(nas_root, storage_key, content, shot_directory, filename_suffix)
    target = nas_root / 'AI影视短片' / '罗刹夫人' / Path(context.target_relative_path.replace('\\', '/'))
    temporary = nas_root / 'AI影视短片' / '罗刹夫人' / Path(context.temporary_relative_path.replace('\\', '/'))

    first = await adapter.publish(context)
    second = await adapter.publish(context)

    assert not first.reused_target
    assert second.reused_target
    assert target.read_bytes() == content
    assert not temporary.exists()

    target.write_bytes(b'different-content')
    with pytest.raises(VersionPublishPathAdapterError) as exc_info:
        await adapter.publish(context)
    assert exc_info.value.error_key == 'SG_NAS_TARGET_CONTENT_CONFLICT'
    assert target.read_bytes() == b'different-content'


@pytest.mark.asyncio
@pytest.mark.parametrize('shot_directory', ['001_S001', '000_0001'])
async def test_multi_candidate_temp_name_must_match_candidate_number(tmp_path: Path, shot_directory: str) -> None:
    content = _iso_bmff(b'mp42')
    source_root, nas_root, storage_key = _prepare_roots(tmp_path, content, 'mp4', shot_directory)
    adapter = ShotGridVersionPublishPathAdapter(source_root=source_root, allow_local_root=True)
    context = replace(
        _context(nas_root, storage_key, content, shot_directory),
        candidate_no=2,
        temporary_relative_path=(
            f'VIDEO\\EP01\\{shot_directory}\\.sgtmp-{SUBMISSION_ID}-02-a{ATTEMPT_COUNT}-abc123.part'
        ),
    )

    result = await adapter.publish(context)

    assert not result.reused_target

    with pytest.raises(VersionPublishPathAdapterError) as exc_info:
        await adapter.publish(
            replace(
                context,
                temporary_relative_path=(
                    f'VIDEO\\EP01\\{shot_directory}\\.sgtmp-{SUBMISSION_ID}-03-a{ATTEMPT_COUNT}-wrong.part'
                ),
            )
        )
    assert exc_info.value.error_key == 'SG_STORAGE_PATH_INVALID'


@pytest.mark.asyncio
@pytest.mark.parametrize('shot_directory', ['000_001', '000_A001', '000_0001_extra', '000_0001/..'])
async def test_invalid_shot_directory_is_still_rejected(tmp_path: Path, shot_directory: str) -> None:
    content = _iso_bmff(b'mp42')
    source_root, nas_root, storage_key = _prepare_roots(tmp_path, content, 'mp4')
    adapter = ShotGridVersionPublishPathAdapter(source_root=source_root, allow_local_root=True)
    context = _context(nas_root, storage_key, content)
    context = replace(
        context,
        target_relative_path=f'VIDEO\\EP01\\{shot_directory}\\{context.business_file_name}',
        temporary_relative_path=f'VIDEO\\EP01\\{shot_directory}\\.sgtmp-{SUBMISSION_ID}-a{ATTEMPT_COUNT}-abc123.part',
    )

    with pytest.raises(VersionPublishPathAdapterError) as exc_info:
        await adapter.publish(context)

    assert exc_info.value.error_key == 'SG_STORAGE_PATH_INVALID'
    assert not list(nas_root.rglob('*.mp4'))


@pytest.mark.asyncio
async def test_intermediate_source_symlink_is_rejected(tmp_path: Path) -> None:
    content = _iso_bmff(b'isom')
    source_root = tmp_path / 'private'
    real_directory = source_root / 'real'
    real_directory.mkdir(parents=True)
    (real_directory / 'upload.mp4').write_bytes(content)
    linked_directory = source_root / 'linked'
    try:
        await asyncio.to_thread(linked_directory.symlink_to, real_directory, target_is_directory=True)
    except OSError:
        pytest.skip('当前环境不允许创建目录符号链接')
    adapter = ShotGridVersionPublishPathAdapter(source_root=source_root, allow_local_root=True)

    with pytest.raises(VersionPublishPathAdapterError) as exc_info:
        await adapter.inspect_source(
            storage_key='linked/upload.mp4',
            task_kind='shot_video',
            declared_extension='mp4',
        )

    assert exc_info.value.error_key == 'SG_STORAGE_PATH_INVALID'


def test_each_attempt_requires_its_own_temporary_name(tmp_path: Path) -> None:
    content = _iso_bmff(b'isom')
    _source_root, nas_root, storage_key = _prepare_roots(tmp_path, content, 'mp4')
    first = _context(nas_root, storage_key, content)
    second = replace(
        first,
        attempt_count=2,
        temporary_relative_path='VIDEO\\EP01\\001_S001\\.sgtmp-7-a2-other.part',
    )

    assert first.temporary_relative_path != second.temporary_relative_path
    assert '.sgtmp-7-a1-' in first.temporary_relative_path
    assert '.sgtmp-7-a2-' in second.temporary_relative_path


def test_intermediate_reparse_point_is_rejected_without_relying_on_endpoint_flag(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    root = tmp_path / 'root'
    intermediate = root / 'project'
    target = intermediate / 'VIDEO'
    target.mkdir(parents=True)
    original_lstat = os.lstat
    reparse_flag = 1024

    def fake_lstat(path: object) -> object:
        if Path(path) == intermediate:
            return SimpleNamespace(st_file_attributes=reparse_flag)
        return original_lstat(path)

    monkeypatch.setattr('module_shot_grid.service.version_publish_path_adapter.os.lstat', fake_lstat)
    monkeypatch.setattr(
        'module_shot_grid.service.version_publish_path_adapter.stat.FILE_ATTRIBUTE_REPARSE_POINT',
        reparse_flag,
        raising=False,
    )
    monkeypatch.setattr(Path, 'is_symlink', lambda _path: False)

    with pytest.raises(VersionPublishPathAdapterError) as exc_info:
        ShotGridVersionPublishPathAdapter._reject_reparse_chain(root, target)

    assert exc_info.value.error_key == 'SG_STORAGE_PATH_INVALID'


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'kind,base',
    [
        ('shot_video', r'SHOT\EP01\001\0001'),
        ('asset_image', r'ASSET\Character\主角A\正面形象__7'),
    ],
)
async def test_version_folders_are_created_and_rounds_never_mix(tmp_path: Path, kind: str, base: str) -> None:
    content = _iso_bmff(b'isom')
    source, nas, key = _prepare_roots(tmp_path, content, 'mp4')
    adapter = ShotGridVersionPublishPathAdapter(source_root=source, allow_local_root=True)
    original = _context(nas, key, content)
    for number in (1, 2):
        for candidate in (1, 2):
            name = f'example_V{number:03d}_{candidate:02d}.mp4'
            folder = base + f'\\V{number:03d}'
            context = replace(
                original,
                task_kind=kind,
                business_file_name=name,
                target_relative_path=folder + '\\' + name,
                temporary_relative_path=folder + r'\.sgtmp-7-a1-test.part',
            )
            assert not (await adapter.publish(context)).reused_target
            assert (await adapter.publish(context)).reused_target
            assert nas.joinpath('AI影视短片', '罗刹夫人', *folder.split('\\'), name).read_bytes() == content
    for number in (1, 2):
        folder = nas.joinpath('AI影视短片', '罗刹夫人', *base.split('\\'), f'V{number:03d}')
        assert sorted(p.name for p in folder.iterdir()) == [
            f'example_V{number:03d}_01.mp4',
            f'example_V{number:03d}_02.mp4',
        ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'folder', [r'SHOT\EP01\001\0001\V002', r'SHOT\EP01\001\..\V001', r'ASSET\Character\主角A\无身份分项\V001']
)
async def test_bad_version_hierarchy_creates_no_directory(tmp_path: Path, folder: str) -> None:
    content = _iso_bmff(b'isom')
    source, nas, key = _prepare_roots(tmp_path, content, 'mp4')
    original = _context(nas, key, content)
    context = replace(
        original,
        business_file_name='example_V001_01.mp4',
        task_kind='asset_image' if folder.startswith('ASSET') else 'shot_video',
        target_relative_path=folder + r'\example_V001_01.mp4',
        temporary_relative_path=folder + r'\.sgtmp-7-a1-test.part',
    )
    before = set(nas.rglob('*'))
    with pytest.raises(VersionPublishPathAdapterError):
        await ShotGridVersionPublishPathAdapter(source_root=source, allow_local_root=True).publish(context)
    assert set(nas.rglob('*')) == before


@pytest.mark.asyncio
async def test_asset_psd_inspection_and_derivation(tmp_path: Path) -> None:
    # 1×1 RGB、无压缩的最小 PSD 样本，包含合成图。
    content = bytes.fromhex('38425053 0001 000000000000 0003 00000001 00000001 0008 0003') + bytes(14) + b'RGB'
    source_root, _, key = _prepare_roots(tmp_path, content, 'psd')
    adapter = ShotGridVersionPublishPathAdapter(source_root=source_root, allow_local_root=True)
    result = await adapter.inspect_source(storage_key=key, task_kind='asset_image', declared_extension='PSD')
    assert result.extension == 'psd'
    assert result.content_type == 'image/vnd.adobe.photoshop'
    assert result.sha256 == hashlib.sha256(content).hexdigest()
    outputs = ShotGridMediaDerivationService._derive_image(
        source_root / key, tmp_path, Path('preview'), SHOT_GRID_MEDIA_WORKER_CONFIG
    )
    assert {item.role for item in outputs} == {'thumbnail', 'proxy_media'}
    assert all(item.path.read_bytes().startswith(b'\xff\xd8\xff') for item in outputs)
    assert (source_root / key).read_bytes() == content
    with pytest.raises(VersionPublishPathAdapterError):
        await adapter.inspect_source(storage_key=key, task_kind='shot_video', declared_extension='psd')
    for invalid in (b'8BPS', b'8BPS\x00\x02' + content[6:], bytes(26), content[:12] + bytes(14)):
        assert not adapter.is_psd_header(invalid)
