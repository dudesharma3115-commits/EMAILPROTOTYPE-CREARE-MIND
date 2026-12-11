from pydantic import BaseModel, Field


class TemplateCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    subject: str = Field(min_length=1, max_length=200)
    html_body: str = Field(min_length=1)
    text_body: str | None = None


class PreviewRequest(BaseModel):
    variables: dict[str, str] = Field(default_factory=dict)
