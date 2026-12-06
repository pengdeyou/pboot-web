"""FastAPI 风格示例：类型校验、依赖注入与 Pydantic 模型。

运行:

    pboot --app app run
"""

from typing import Annotated

from pboot.validator import BaseModel, Field

from pboot import Depends, Pboot, Query

app = Pboot(title="示例 API", version="1.0.0")


class Item(BaseModel):
    name: str = Field(max_length=50)
    price: float = Field(gt=0)
    tags: list[str] = []


class ItemIn(Item):
    description: str | None = None


items: dict[int, Item] = {}


def get_item_id(
    q: Annotated[int | None, Query(description="可选的物品编号")] = None,
) -> int:
    """一个简单的依赖，用来演示依赖注入。"""
    return q or 1


@app.post("/items", status_code=201)
async def create_item(item: ItemIn) -> Item:
    """创建物品，返回值会按 Item 模型校验。"""
    item_id = len(items) + 1
    stored = Item(**item.model_dump(exclude={"description"}))
    items[item_id] = stored
    return stored


@app.get("/items/{item_id}")
async def read_item(item_id: int) -> Item:
    """按编号读取物品。"""
    if item_id not in items:
        from pboot import HTTPException

        raise HTTPException(status_code=404, detail="Item not found")
    return items[item_id]


@app.get("/items")
async def list_items(item_id: Annotated[int, Depends(get_item_id)]) -> list[Item]:
    """列出物品，item_id 来自依赖注入。"""
    return list(items.values())
