from dataclasses import dataclass, field


@dataclass
class Job:
    source: str
    external_id: str
    title: str
    url: str
    company: str = ""
    location: str = ""
    salary: str = ""
    # režim práce ze strukturovaných dat portálu (remote/hybrid/onsite); matcher doplní z textu
    work_mode: list[str] = field(default_factory=list)
    description: str = ""
    posted_at: str = ""
    skills: list[str] = field(default_factory=list)
    # vyplní matcher
    tags: list[str] = field(default_factory=list)
    role: str = ""
    score: int = 0
