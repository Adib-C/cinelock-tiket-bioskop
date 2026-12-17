from pydantic import BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=4, max_length=128)


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=6, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Format email tidak valid.")
        return v


class MovieCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    genre: str = Field(..., min_length=2, max_length=80)
    duration_minutes: int = Field(..., gt=0, le=500)
    rating: str = Field(default="PG-13", min_length=1, max_length=20)
    synopsis: str = Field(default="", max_length=1000)
    poster_color: str = Field(default="#1E3A5F", max_length=20)


class StudioCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    rows_count: int = Field(..., ge=1, le=12)
    cols_count: int = Field(..., ge=1, le=16)


class StudioUpdate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)


class ShowtimeCreate(BaseModel):
    movie_id: int = Field(..., gt=0)
    studio_id: int = Field(..., gt=0)
    start_time: str = Field(
        ...,
        description="ISO-8601 timestamp, e.g. 2026-12-20T19:00:00Z",
        min_length=10,
    )
    price: int = Field(..., gt=0, le=10_000_000)


class ShowtimeUpdate(BaseModel):
    start_time: str = Field(
        ...,
        description="ISO-8601 timestamp, e.g. 2026-12-20T19:00:00Z",
        min_length=10,
    )
    price: int = Field(..., gt=0, le=10_000_000)


class HoldSeatsRequest(BaseModel):
    showtime_id: int = Field(..., gt=0)
    seat_ids: list[int] = Field(..., min_length=1, max_length=6)

    @field_validator("seat_ids")
    @classmethod
    def unique_positive_seats(cls, v: list[int]) -> list[int]:
        if any(sid <= 0 for sid in v):
            raise ValueError("ID kursi harus bernilai positif.")
        unique_ids = sorted(set(v))
        if len(unique_ids) != len(v):
            raise ValueError("Terdapat duplikasi ID kursi dalam satu permintaan.")
        return unique_ids
