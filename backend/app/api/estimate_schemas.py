from decimal import Decimal

from pydantic import BaseModel, ConfigDict, field_validator, Field
from app.tools.calculation import VALID_PART_TYPES, PartLine

MAX_PARTS = 30

class PartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(min_length=1, max_length=100)
    part_type: str
    cost: Decimal = Field(gt=0, max_digits=10,decimal_places=2)

    @field_validator("part_type")
    @classmethod
    def part_type_must_be_known(cls, value:str)-> str:
        if value not in VALID_PART_TYPES:
            raise ValueError(f"part_type must be one of {sorted(VALID_PART_TYPES)}")
        return value

class EstimateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parts: list[PartInput]= Field(min_length=1,max_length=MAX_PARTS)
    labour_cost : Decimal = Field(ge=0, max_digits=10,decimal_places=2)
    salvage_value: Decimal = Field(default=Decimal("0"), ge=0, max_digits=10, decimal_places=2)

    def to_part_lines(self) -> tuple[PartLine, ...]:
        return tuple(
            PartLine(part.description.strip(), part.part_type, part.cost) for part in self.parts
    )