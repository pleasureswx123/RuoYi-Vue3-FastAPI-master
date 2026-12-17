"""任务分配约束与数据库错误的公开响应。"""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError, ProgrammingError

from exceptions.handle import handle_exception
from module_shot_grid.service.task_service import ShotGridTaskService


@pytest.mark.parametrize(
    ('state', 'expected'),
    [('23514', '无法保存制作人名单'), ('42703', '数据库结构不完整'), ('XX000', '数据操作失败')],
)
def test_database_error_hides_statements_and_parameters(state: str, expected: str) -> None:
    app = FastAPI()
    handle_exception(app)

    @app.get('/shot-grid/test')
    async def fail() -> None:
        original = SimpleNamespace(sqlstate=state, constraint_name='ck_sg_task_additional_assignees')
        if state == '23514':
            exc = IntegrityError('INSERT INTO sg_task', {'private': 'private-value'}, original)
            mapped = ShotGridTaskService._map_integrity_error(exc)
            assert mapped is not None
            raise mapped from exc
        raise ProgrammingError('SELECT sg_task', {'private': 'private-value'}, original)

    with TestClient(app) as client:
        response = client.get('/shot-grid/test')
    data = response.json()
    assert data['success'] is False
    assert expected in data['msg']
    assert all(value not in response.text for value in ('sg_task', 'INSERT', 'SELECT', 'private-value', 'sqlalchemy'))
