from pydantic import BaseModel, ConfigDict, Field, SecretStr

class Reauthentication(BaseModel):
    model_config = ConfigDict(extra='forbid')
    password: SecretStr = Field(min_length=1, max_length=256)

class DeleteAccount(Reauthentication):
    confirmation: str = Field(pattern='^DELETE MY DATA$')
