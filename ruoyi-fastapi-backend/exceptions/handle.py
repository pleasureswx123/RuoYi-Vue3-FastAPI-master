from datetime import datetime

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import HTTPException
from pydantic_validation_decorator import FieldValidationError
from sqlalchemy.exc import SQLAlchemyError

from exceptions.exception import (
    AuthException,
    FileRangeNotSatisfiableException,
    LoginException,
    ModelValidatorException,
    PermissionException,
    ServiceException,
    ServiceWarning,
)
from module_shot_grid.exceptions import ShotGridDomainException
from utils.log_util import logger
from utils.response_util import JSONResponse, ResponseUtil, jsonable_encoder


def handle_exception(app: FastAPI) -> None:
    """
    全局异常处理
    """

    # 自定义token检验异常
    @app.exception_handler(AuthException)
    async def auth_exception_handler(request: Request, exc: AuthException) -> Response:
        return ResponseUtil.unauthorized(data=exc.data, msg=exc.message)

    # 自定义登录检验异常
    @app.exception_handler(LoginException)
    async def login_exception_handler(request: Request, exc: LoginException) -> Response:
        return ResponseUtil.failure(data=exc.data, msg=exc.message)

    # 自定义模型检验异常
    @app.exception_handler(ModelValidatorException)
    async def model_validator_exception_handler(request: Request, exc: ModelValidatorException) -> Response:
        logger.warning(exc.message)
        return ResponseUtil.failure(data=exc.data, msg=exc.message)

    # 自定义字段检验异常
    @app.exception_handler(FieldValidationError)
    async def field_validation_error_handler(request: Request, exc: FieldValidationError) -> Response:
        logger.warning(exc.message)
        return ResponseUtil.failure(msg=exc.message)

    # 自定义权限检验异常
    @app.exception_handler(PermissionException)
    async def permission_exception_handler(request: Request, exc: PermissionException) -> Response:
        return ResponseUtil.forbidden(data=exc.data, msg=exc.message)

    # Shot Grid 领域异常：同时保持真实 HTTP 状态与稳定 errorKey。
    @app.exception_handler(ShotGridDomainException)
    async def shot_grid_domain_exception_handler(request: Request, exc: ShotGridDomainException) -> Response:
        error_data = {'errorKey': exc.error_key}
        if exc.details is not None:
            error_data['details'] = exc.details
        return JSONResponse(
            status_code=exc.http_status,
            content=jsonable_encoder(
                {
                    'code': exc.http_status,
                    'msg': exc.message,
                    'success': False,
                    'time': datetime.now(),
                    'data': error_data,
                }
            ),
        )

    # 自定义服务异常
    @app.exception_handler(ServiceException)
    async def service_exception_handler(request: Request, exc: ServiceException) -> Response:
        logger.error(exc.message)
        return ResponseUtil.error(data=exc.data, msg=exc.message)

    # 自定义服务警告
    @app.exception_handler(ServiceWarning)
    async def service_warning_handler(request: Request, exc: ServiceWarning) -> Response:
        logger.warning(exc.message)
        return ResponseUtil.failure(data=exc.data, msg=exc.message)

    # 文件Range范围不可满足异常
    @app.exception_handler(FileRangeNotSatisfiableException)
    async def file_range_not_satisfiable_exception_handler(
        request: Request,
        exc: FileRangeNotSatisfiableException,
    ) -> Response:
        return Response(
            status_code=416,
            headers={
                'Accept-Ranges': 'bytes',
                'Content-Range': f'bytes */{exc.file_size}',
                'Content-Length': '0',
            },
        )

    # 处理其他http请求异常
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> Response:
        return JSONResponse(
            content=jsonable_encoder({'code': exc.status_code, 'msg': exc.detail}), status_code=exc.status_code
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_exception_handler(request: Request, exc: SQLAlchemyError) -> Response:
        # 数据库原始异常可能含查询参数和业务行内容，仅记录诊断类型与路由模板。
        route = getattr(request.scope.get('route'), 'path', '')
        sqlstate = getattr(getattr(exc, 'orig', None), 'sqlstate', None)
        logger.error(f'数据库操作异常 {request.method} {route} {type(exc).__name__} SQLSTATE={sqlstate}')
        message = '数据操作失败，请刷新后核对结果。若问题持续，请联系管理员。'
        if sqlstate in {'42703', '42P01'}:
            message = '当前功能所需的数据库结构不完整，请联系管理员检查数据库升级。'
        return ResponseUtil.error(msg=message)

    # 处理其他异常
    @app.exception_handler(Exception)
    async def exception_handler(request: Request, exc: Exception) -> Response:
        logger.exception(exc)
        return ResponseUtil.error(msg=str(exc))
