from __future__ import annotations

import html
import re
from dataclasses import asdict, dataclass, field


@dataclass
class Candidate:
    source: str            # adapter name, e.g. "met"
    source_id: str
    title: str
    creator: str
    date: str
    institution: str
    source_url: str        # human page for the object
    image_url: str
    rights: str            # the rights statement as the source gives it
    query: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"{self.source}:{self.source_id}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = self.id
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Candidate":
        keys = cls.__dataclass_fields__.keys()
        return cls(**{k: v for k, v in d.items() if k in keys})


def strip_html(s) -> str:
    if s is None:
        return ""
    if isinstance(s, list):
        s = "; ".join(str(x) for x in s if x)
    s = re.sub(r"<[^>]+>", "", str(s))
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def first(v, default=""):
    if isinstance(v, list):
        return v[0] if v else default
    return v if v is not None else default
