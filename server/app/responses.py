"""接口响应模型。

目的有两个：
1. 让 /docs 与 /openapi.json 能直接看到 Item / Order / Comment / Bootstrap 的字段；
2. 把序列化层（serializers.py）的输出形状固定下来，防止路由改动时悄悄漂移。

所有模型都允许额外字段（extra="allow"），这样搜索时附加的 score / matchType
等可选字段不会被响应模型裁掉，也不会因为将来多一个字段就报 500。
"""
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class Envelope(BaseModel, Generic[T]):
    code: int = 0
    message: str = "ok"
    data: T


class _Base(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="allow")


# --------------------------------------------------------------------- 用户
class UserBrief(_Base):
    id: str | None = None
    name: str | None = None
    avatar: str | None = None


class UserOut(_Base):
    id: str
    name: str
    avatar: str | None = None
    credit: str | None = None
    campus: str | None = None
    joined_at: str | None = Field(default=None, alias="joinedAt")
    bio: str | None = None


class AccountOut(_Base):
    account: str
    name: str
    campus: str | None = None
    note: str


class LoginData(_Base):
    token: str
    user: UserOut


# --------------------------------------------------------------------- 商品
class ItemOut(_Base):
    id: str
    product_id: str = Field(alias="productId")
    seller_id: str = Field(alias="sellerId")
    seller_name: str | None = Field(default=None, alias="sellerName")
    title: str
    price: int
    original_price: int | None = Field(default=None, alias="originalPrice")
    mode: str
    category: str
    condition: str
    img: str | None = None
    image_url: str | None = Field(default=None, alias="imageUrl")
    desc: str | None = None
    location: str | None = None
    status: str
    created_at: str | None = Field(default=None, alias="createdAt")
    updated_at: str | None = Field(default=None, alias="updatedAt")


class OfferBriefOut(_Base):
    id: str
    seller_id: str = Field(alias="sellerId")
    seller_name: str | None = Field(default=None, alias="sellerName")
    price: int
    condition: str
    status: str
    location: str | None = None
    created_at: str | None = Field(default=None, alias="createdAt")


class ProductGroupOut(_Base):
    product_id: str = Field(alias="productId")
    title: str
    category: str
    mode: str
    img: str | None = None
    min_price: int | None = Field(default=None, alias="minPrice")
    seller_count: int = Field(alias="sellerCount")
    offer_count: int = Field(alias="offerCount")
    score: float | None = None
    match_type: str | None = Field(default=None, alias="matchType")
    created_at: str | None = Field(default=None, alias="createdAt")
    offers: list[OfferBriefOut] = Field(default_factory=list)


class SellerCard(_Base):
    id: str
    name: str
    credit: str | None = None
    campus: str | None = None
    on_sale_count: int = Field(alias="onSaleCount")


class ItemDetailOut(ItemOut):
    seller: SellerCard
    review_count: int = Field(alias="reviewCount")
    comment_count: int = Field(alias="commentCount")
    latest_order_status: str | None = Field(default=None, alias="latestOrderStatus")
    same_product_offers: list[OfferBriefOut] = Field(default_factory=list, alias="sameProductOffers")


class ItemPageOut(_Base):
    list: list[ProductGroupOut] | list[ItemOut]
    page: int
    page_size: int = Field(alias="pageSize")
    total: int
    has_more: bool = Field(alias="hasMore")


# --------------------------------------------------------------------- 评论 / 评价
class TagCount(_Base):
    name: str
    count: int


class ReviewBrief(_Base):
    id: str | None = None
    stars: int | None = None
    tags: list[str] = Field(default_factory=list)
    text: str | None = None
    created_at: str | None = Field(default=None, alias="createdAt")


class ReviewOut(ReviewBrief):
    order_id: str | None = Field(default=None, alias="orderId")
    buyer: UserBrief | None = None
    item: dict[str, Any] | None = None


class CommentOut(_Base):
    id: str
    item_id: str = Field(alias="itemId")
    user_id: str = Field(alias="userId")
    user: UserBrief
    parent_id: str | None = Field(default=None, alias="parentId")
    content: str
    created_at: str | None = Field(default=None, alias="createdAt")
    replies: list["CommentOut"] = Field(default_factory=list)


class CommentPageOut(_Base):
    list: list[CommentOut]
    page: int
    page_size: int = Field(alias="pageSize")
    total: int
    has_more: bool = Field(alias="hasMore")


class ReviewPageOut(_Base):
    list: list[ReviewOut]
    page: int
    page_size: int = Field(alias="pageSize")
    total: int
    has_more: bool = Field(alias="hasMore")


class DeletedOut(_Base):
    deleted: bool


# --------------------------------------------------------------------- 订单
class OrderItemSnapshot(_Base):
    id: str
    title: str | None = None
    img: str | None = None
    price: int | None = None
    condition: str | None = None


class OrderOut(_Base):
    id: str
    item_id: str = Field(alias="itemId")
    product_id: str = Field(alias="productId")
    mode: str
    buyer_id: str = Field(alias="buyerId")
    seller_id: str = Field(alias="sellerId")
    buyer_name: str | None = Field(default=None, alias="buyerName")
    seller_name: str | None = Field(default=None, alias="sellerName")
    buyer: UserBrief
    seller: UserBrief
    price: int
    item: OrderItemSnapshot
    trade_method: str = Field(alias="tradeMethod")
    message: str | None = None
    status: str
    reviewed: bool
    created_at: str = Field(alias="createdAt")
    confirmed_at: str | None = Field(default=None, alias="confirmedAt")
    completed_at: str | None = Field(default=None, alias="completedAt")
    cancelled_at: str | None = Field(default=None, alias="cancelledAt")
    review: ReviewBrief | None = None


# --------------------------------------------------------------------- 卖家
class SellerProfileOut(UserOut):
    on_sale: int = Field(alias="onSale")
    sold_count: int = Field(alias="soldCount")
    donated_count: int = Field(alias="donatedCount")
    sold_amount: int = Field(alias="soldAmount")
    review_count: int = Field(alias="reviewCount")
    avg_stars: float = Field(alias="avgStars")
    positive_rate: float = Field(alias="positiveRate")
    tags: list[TagCount] = Field(default_factory=list)


class SellerItemPageOut(_Base):
    list: list[ItemOut]
    page: int
    page_size: int = Field(alias="pageSize")
    total: int
    has_more: bool = Field(alias="hasMore")


class SoldOrderOut(_Base):
    order_id: str = Field(alias="orderId")
    item_id: str = Field(alias="itemId")
    item_title: str | None = Field(default=None, alias="itemTitle")
    item_img: str | None = Field(default=None, alias="itemImg")
    mode: str
    price: int
    completed_at: str | None = Field(default=None, alias="completedAt")
    buyer: UserBrief
    review: dict[str, Any] | None = None


class SoldPageOut(_Base):
    list: list[SoldOrderOut]
    page: int
    page_size: int = Field(alias="pageSize")
    total: int
    has_more: bool = Field(alias="hasMore")


class SellerReviewStats(_Base):
    review_count: int = Field(alias="reviewCount")
    avg_stars: float = Field(alias="avgStars")
    positive_rate: float = Field(alias="positiveRate")


class SellerReviewsPageOut(_Base):
    stats: SellerReviewStats
    tags: list[TagCount]
    list: list[ReviewOut]
    page: int
    page_size: int = Field(alias="pageSize")
    total: int
    has_more: bool = Field(alias="hasMore")


class SellerStatsOut(_Base):
    on_sale_count: int = Field(alias="onSaleCount")
    pending_order_count: int = Field(alias="pendingOrderCount")
    completed_amount: int = Field(alias="completedAmount")
    donated_count: int = Field(alias="donatedCount")
    sold_count: int = Field(alias="soldCount")
    review_count: int = Field(alias="reviewCount")
    avg_stars: float = Field(alias="avgStars")
    positive_rate: float = Field(alias="positiveRate")


# --------------------------------------------------------------------- 元数据
class ModeOption(_Base):
    key: str
    label: str


class CategoryMetaOut(_Base):
    categories: list[str]
    conditions: list[str]
    modes: list[ModeOption]


class ProductDetailOut(_Base):
    product_id: str = Field(alias="productId")
    title: str
    category: str
    mode: str
    offers: list[OfferBriefOut]
    min_price: int | None = Field(default=None, alias="minPrice")
    seller_count: int = Field(alias="sellerCount")


class BootstrapOut(_Base):
    user: UserOut
    users: list[UserOut]
    items: list[ItemOut]
    orders: list[OrderOut]
    comments: list[CommentOut]
    reviews: list[ReviewOut]
    categories: list[str]
    conditions: list[str]
    modes: list[ModeOption]
