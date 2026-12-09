from dataclasses import dataclass, field


@dataclass
class AppError(Exception):
    """业务异常：由全局异常处理转成统一错误响应。"""

    code: str
    message: str
    status_code: int = 400
    details: dict | None = None

    def __post_init__(self) -> None:
        super().__init__(self.message)


@dataclass
class ErrorResponse:
    code: str
    message: str
    details: dict = field(default_factory=dict)
    request_id: str = ""
