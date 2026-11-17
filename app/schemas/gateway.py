from pydantic import BaseModel, Field
from typing import Any

class GatewayRequest(BaseModel):
    action: str = Field(
        ...,
        min_length = 1,
        description = "Agent tarafinfan gerceklestirilmek istenen islem"
    )

    resource: str = Field(
        ...,
        min_length = 1,
        description = "Islemin uygulanacagi kaynak"
    )

    context: dict[str, Any] = Field(
        default_factory = dict,
        description = "Istekle ilgili ek baglam bilgileri"
    )

    session_id: str | None = None