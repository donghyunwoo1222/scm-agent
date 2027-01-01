"""모든 표. 여기에서 한 번에 불러와야 표 변경 이력 도구가 빠짐없이 본다."""

from app.models.account import (
    LoginSession,
    Membership,
    RequestKey,
    TermsAgreement,  # 약관 동의 기록
    User,
    Workspace,
)
from app.models.base import Owned
from app.models.catalog import Product, ProductGroup, Supplier, SupplierClosure  # 거래처와 상품 표
from app.models.learn import LearnedAnswer
from app.models.order import (
    OrderLineEvent,
    ProductHold,
    PurchaseOrder,
    PurchaseOrderLine,
    Receipt,
    ReceiptDraft,
    Suggestion,
)
from app.models.sales import CountDaySale, MallItem, SalesFile, SalesFileUndo, SalesLine
from app.models.sets import ProductSetRule  # 세트 답변 이력
from app.models.speed import SpeedProposal  # 판매 속도 질문 표
from app.models.stock import StockEvent

__all__ = [
    "CountDaySale",
    "LearnedAnswer",
    "LoginSession",
    "MallItem",
    "Membership",
    "OrderLineEvent",
    "Owned",
    "Product",
    "ProductGroup",
    "ProductHold",
    "ProductSetRule",  # 세트 답변 이력
    "PurchaseOrder",
    "PurchaseOrderLine",
    "Receipt",
    "ReceiptDraft",
    "RequestKey",
    "SalesFile",
    "SalesFileUndo",
    "SalesLine",
    "SpeedProposal",  # 판매 속도 질문 표
    "StockEvent",
    "Suggestion",
    "Supplier",
    "SupplierClosure",  # 거래처 쉬는 날 이력
    "TermsAgreement",  # 약관 동의 기록
    "User",
    "Workspace",
]
