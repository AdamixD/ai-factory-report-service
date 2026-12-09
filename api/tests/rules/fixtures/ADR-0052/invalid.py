from sqlmodel import SQLModel


class Item(SQLModel):
    name: str
